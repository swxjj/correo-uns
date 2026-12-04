"""Tenant/draft-bound encrypted attachment chunks below serverless body limits.

Callers hold the account operation lock for each mutation and atomically include
the upload ID in the saved draft's top-level ``cloud_upload_ids`` before calling
complete(). That durable marker closes the save/complete interruption window.
"""
import hashlib
import json
import math
import time
import uuid

from .mime import content, safe_name
from .service import UserError

CHUNK_SIZE=2*1024**2
MAX_ATTACHMENT_BYTES=25*1024**2
UPLOAD_TTL=30*60
MAX_ACTIVE_UPLOADS=4


class UploadAlreadyComplete(UserError):
    def __init__(self):super().__init__('Este adjunto ya está guardado en el borrador.')


class CloudUploads:
    def __init__(self,store,clock=time.time):
        self.store,self.clock=store,clock
        self.database,self.objects,self.cipher,self.tenant=store.database,store.objects,store.cipher,store.tenant

    def initialize(self):
        with self.database.transaction() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS correo_uploads (
                tenant TEXT NOT NULL,id TEXT NOT NULL,draft_id TEXT NOT NULL,
                payload BYTEA NOT NULL,expires_at BIGINT NOT NULL,
                PRIMARY KEY(tenant,id))''')
            conn.execute('''CREATE TABLE IF NOT EXISTS correo_upload_chunks (
                tenant TEXT NOT NULL,upload_id TEXT NOT NULL,chunk_index INTEGER NOT NULL,
                object_key TEXT NOT NULL,payload BYTEA NOT NULL,
                PRIMARY KEY(tenant,upload_id,chunk_index))''')

    def _context(self,draft_id,upload_id):return 'upload:'+self.tenant+':'+draft_id+':'+upload_id

    def _pack(self,data,context):
        return self.cipher.encrypt(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode(),context)

    def _unpack(self,data,context):return json.loads(self.cipher.decrypt(data,context).decode())

    def _draft(self,draft_id):
        self.store.validate_id(draft_id)
        info=self.store.info(draft_id)
        if info.get('folder')!='drafts':raise UserError('Solo se pueden adjuntar archivos a borradores.')
        return info

    def _upload(self,conn,draft_id,upload_id,*,locked=False,allow_complete=False):
        self.store.validate_id(upload_id)
        row=conn.execute('SELECT draft_id,payload,expires_at FROM correo_uploads WHERE tenant=%s AND id=%s'+(' FOR UPDATE' if locked else ''),(self.tenant,upload_id)).fetchone()
        if not row or row[0]!=draft_id:raise FileNotFoundError('Carga no disponible para este borrador.')
        value=self._unpack(row[1],self._context(draft_id,upload_id))
        if value.get('expires_at')!=row[2]:raise ValueError('Metadatos de vencimiento inconsistentes.')
        if value.get('state')=='complete' and not allow_complete:raise UploadAlreadyComplete()
        if value.get('state') not in ('pending','complete'):raise UserError('La carga fue cancelada.')
        if row[2]<=self.clock() and not (allow_complete and value.get('state')=='complete'):
            raise UserError('La carga venció. Volvé a seleccionar el archivo.')
        return value,row[2]

    def _write(self,conn,draft_id,upload_id,value):
        conn.execute('UPDATE correo_uploads SET payload=%s WHERE tenant=%s AND id=%s',
                     (self._pack(value,self._context(draft_id,upload_id)),self.tenant,upload_id))

    def begin(self,draft_id,name,size):
        self._draft(draft_id)
        if isinstance(size,bool) or not isinstance(size,int) or size<0 or size>MAX_ATTACHMENT_BYTES:
            raise UserError('Los adjuntos del borrador admiten hasta 25 MB en total.')
        if not isinstance(name,str) or len(name)>1000:raise ValueError('Nombre de archivo inválido.')
        attached=sum(a['size'] for a in content(self.store.raw(draft_id))[3])
        upload_id=uuid.uuid4().hex
        expires=int(self.clock()+UPLOAD_TTL)
        value={'name':safe_name(name),'size':size,'state':'pending','expires_at':expires}
        with self.database.transaction() as conn:
            rows=conn.execute('SELECT id,draft_id,payload FROM correo_uploads WHERE tenant=%s AND expires_at>%s',(self.tenant,int(self.clock()))).fetchall()
            active=0;reserved=0
            for ident,other_draft,payload in rows:
                pending=self._unpack(payload,self._context(other_draft,ident))
                if pending.get('state')!='pending':continue
                # A request interrupted after its draft commit must not reserve
                # space twice when complete() has not yet run.
                if ident in self.store.info(other_draft).get('cloud_upload_ids',[]):continue
                active+=1
                if other_draft==draft_id:reserved+=pending['size']
            if active>=MAX_ACTIVE_UPLOADS:raise UserError('Ya hay cuatro cargas en curso. Terminá una antes de agregar otra.')
            if attached+reserved+size>MAX_ATTACHMENT_BYTES:
                raise UserError('Los adjuntos del borrador admiten hasta 25 MB en total.')
            conn.execute('INSERT INTO correo_uploads(tenant,id,draft_id,payload,expires_at) VALUES (%s,%s,%s,%s,%s)',
                         (self.tenant,upload_id,draft_id,self._pack(value,self._context(draft_id,upload_id)),expires))
        return {'id':upload_id,'chunk_size':CHUNK_SIZE,'chunks':math.ceil(size/CHUNK_SIZE),'expires_at':expires}

    def put(self,draft_id,upload_id,index,data):
        self._draft(draft_id)
        if isinstance(index,bool) or not isinstance(index,int) or index<0:raise ValueError('Número de fragmento inválido.')
        if not isinstance(data,(bytes,bytearray,memoryview)) or len(data)>CHUNK_SIZE:
            raise UserError('El fragmento supera el límite de 2 MB.')
        data=bytes(data)
        with self.database.transaction() as conn:
            value,_=self._upload(conn,draft_id,upload_id,locked=True)
            total=math.ceil(value['size']/CHUNK_SIZE)
            expected=min(CHUNK_SIZE,value['size']-index*CHUNK_SIZE)
            if index>=total or len(data)!=expected:raise UserError('El fragmento no coincide con el tamaño declarado.')
            digest=hashlib.sha256(data).hexdigest()
            rows=conn.execute('SELECT chunk_index,payload FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s ORDER BY chunk_index',(self.tenant,upload_id)).fetchall()
            previous=next((payload for old_index,payload in rows if old_index==index),None)
            context=self._context(draft_id,upload_id)+':chunk:'+str(index)
            if previous is not None:
                recorded=self._unpack(previous,context)
                if recorded['size']!=len(data) or recorded['sha256']!=digest:raise UserError('El fragmento ya existe con otro contenido.')
                return {'index':index,'received':sum(self._unpack(p,self._context(draft_id,upload_id)+':chunk:'+str(i))['size'] for i,p in rows)}
            if index!=len(rows):raise UserError('Los fragmentos deben cargarse en orden.')
            key=self.tenant+'/uploads/'+upload_id+'/'+str(index)+'/'+uuid.uuid4().hex
            self.objects.put(key,self.cipher.encrypt(data,context+':'+key))
            conn.execute('INSERT INTO correo_upload_chunks(tenant,upload_id,chunk_index,object_key,payload) VALUES (%s,%s,%s,%s,%s)',
                         (self.tenant,upload_id,index,key,self._pack({'size':len(data),'sha256':digest},context)))
        return {'index':index,'received':min(value['size'],(index+1)*CHUNK_SIZE)}

    def finish(self,draft_id,upload_id):
        info=self._draft(draft_id)
        if upload_id in info.get('cloud_upload_ids',[]):raise UploadAlreadyComplete()
        with self.database.transaction() as conn:
            value,_=self._upload(conn,draft_id,upload_id,locked=True)
            rows=conn.execute('SELECT chunk_index,object_key,payload FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s ORDER BY chunk_index',(self.tenant,upload_id)).fetchall()
            if len(rows)!=math.ceil(value['size']/CHUNK_SIZE):raise UserError('Faltan fragmentos del archivo. Continuá la carga.')
            parts=[];size=0
            for expected,(index,key,payload) in enumerate(rows):
                if index!=expected or not key.startswith(self.tenant+'/uploads/'+upload_id+'/'+str(index)+'/'):
                    raise ValueError('La referencia del fragmento no pertenece a esta carga.')
                context=self._context(draft_id,upload_id)+':chunk:'+str(index)
                recorded=self._unpack(payload,context)
                raw=self.cipher.decrypt(self.objects.get(key),context+':'+key)
                size+=len(raw)
                if len(raw)!=recorded['size'] or hashlib.sha256(raw).hexdigest()!=recorded['sha256'] or size>value['size']:
                    raise ValueError('No se pudo verificar la integridad del archivo.')
                parts.append(raw)
            if size!=value['size']:raise UserError('El archivo está incompleto.')
        return value['name'],b''.join(parts)

    def complete(self,draft_id,upload_id):
        info=self._draft(draft_id)
        if upload_id not in info.get('cloud_upload_ids',[]):
            raise UserError('Primero hay que guardar el adjunto en el borrador.')
        with self.database.transaction() as conn:
            value,_=self._upload(conn,draft_id,upload_id,locked=True,allow_complete=True)
            value['state']='complete';self._write(conn,draft_id,upload_id,value)

    def cancel(self,draft_id,upload_id):
        self._draft(draft_id)
        with self.database.transaction() as conn:
            value,_=self._upload(conn,draft_id,upload_id,locked=True,allow_complete=True)
            if value.get('state')=='complete':raise UploadAlreadyComplete()
            value['state']='cancelled';self._write(conn,draft_id,upload_id,value)
