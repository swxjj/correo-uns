"""Tenant-scoped PostgreSQL index and encrypted immutable S3 originals.

Only scratch data belongs to /tmp. PostgreSQL references are the commit marker:
an interrupted upload/transaction may leave an unreferenced encrypted object,
never a completed UIDL whose original has not first been uploaded successfully.
"""
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import uuid
import zipfile

from .cloud_crypto import CloudCipher
from .mime import metadata
from .store import DEFAULT, now


class CloudDatabase:
    def __init__(self,url,connect=None):
        if not url:raise ValueError('Falta DATABASE_URL.')
        self._url,self._connect=url,connect

    def connect(self):
        if self._connect is not None:return self._connect()
        import certifi
        import psycopg
        # Verify the certificate chain and hostname, not merely encryption.
        return psycopg.connect(self._url,sslmode='verify-full',sslrootcert=certifi.where(),
                               connect_timeout=10)

    @contextmanager
    def transaction(self):
        conn=self.connect()
        try:
            with conn.transaction():
                # Neon/PgBouncer rejects startup options; set the timeout within
                # each transaction so it also survives transaction pooling.
                conn.execute('SET LOCAL statement_timeout = 15000')
                yield conn
        finally:conn.close()

    def initialize(self):
        with self.transaction() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS correo_configs (
                tenant TEXT PRIMARY KEY, payload BYTEA NOT NULL)''')
            conn.execute('''CREATE TABLE IF NOT EXISTS correo_messages (
                tenant TEXT NOT NULL, id TEXT NOT NULL, account TEXT NOT NULL,
                uidl TEXT, object_key TEXT NOT NULL, payload BYTEA NOT NULL,
                created TEXT NOT NULL, PRIMARY KEY(tenant,id),
                UNIQUE(tenant,account,uidl))''')


class S3Objects:
    def __init__(self,client,bucket):
        if not bucket:raise ValueError('Falta S3_BUCKET.')
        self.client,self.bucket=client,bucket

    @classmethod
    def from_env(cls,env=None):
        env=os.environ if env is None else env
        required=('S3_ENDPOINT_URL','S3_BUCKET','S3_ACCESS_KEY_ID','S3_SECRET_ACCESS_KEY')
        if any(not env.get(key) for key in required):raise ValueError('Falta configurar el almacenamiento privado S3.')
        from urllib.parse import urlsplit
        endpoint=urlsplit(env['S3_ENDPOINT_URL'])
        if endpoint.scheme!='https' or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
            raise ValueError('S3_ENDPOINT_URL debe ser un origen HTTPS válido.')
        import boto3
        from botocore.config import Config
        client=boto3.client('s3',endpoint_url=env['S3_ENDPOINT_URL'],region_name=env.get('S3_REGION','auto'),
                            aws_access_key_id=env['S3_ACCESS_KEY_ID'],aws_secret_access_key=env['S3_SECRET_ACCESS_KEY'],
                            config=Config(connect_timeout=10,read_timeout=30,retries={'max_attempts':3,'mode':'standard'},request_checksum_calculation='when_required',response_checksum_validation='when_required'))
        return cls(client,env['S3_BUCKET'])

    def put(self,key,value):
        # No ACL/public URL; the bucket must remain private.
        self.client.put_object(Bucket=self.bucket,Key=key,Body=value,ContentType='application/octet-stream',
                               CacheControl='no-store',IfNoneMatch='*')

    def get(self,key):
        response=self.client.get_object(Bucket=self.bucket,Key=key)
        body=response['Body']
        try:return body.read()
        finally:body.close()


class CloudStore:
    def __init__(self,database,objects,cipher,address,defaults=None,root=None):
        if not re.fullmatch(r'[a-z][a-z-]{0,79}\.\d{1,12}@alu\.uns\.edu\.ar',address):
            raise ValueError('La cuenta institucional no es válida.')
        self.database,self.objects,self.cipher,self.address=database,objects,cipher,address
        self.tenant=hashlib.sha256(address.encode('utf-8')).hexdigest()
        self.root=Path(root) if root else Path(tempfile.gettempdir())/'correo-cloud'/self.tenant
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.lock=threading.RLock()
        self.defaults={**DEFAULT,**(defaults or {}),'address':address,'pop_user':address,'smtp_user':address}

    @staticmethod
    def validate_id(ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[0-9a-f]{32}',ident):
            raise ValueError('Identificador de mensaje inválido.')

    def _encrypt(self,value,context):
        return self.cipher.encrypt(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8'),context)

    def _decrypt(self,value,context):
        return json.loads(self.cipher.decrypt(value,context).decode('utf-8'))

    def _context(self,ident):return 'message:'+self.tenant+':'+ident

    def config(self):
        with self.database.transaction() as conn:
            row=conn.execute('SELECT payload FROM correo_configs WHERE tenant=%s',(self.tenant,)).fetchone()
        saved=self._decrypt(row[0],'config:'+self.tenant) if row else {}
        # Identity can never be switched via configuration stored by another caller.
        return {**self.defaults,**saved,'address':self.address,'pop_user':self.address,'smtp_user':self.address}

    def save_config(self,config):
        clean={key:config[key] for key in DEFAULT if key in config}
        if any(clean.get(key,self.address)!=self.address for key in ('address','pop_user','smtp_user')):
            raise ValueError('No se puede cambiar la identidad del archivo.')
        payload=self._encrypt(clean,'config:'+self.tenant)
        with self.database.transaction() as conn:
            conn.execute('INSERT INTO correo_configs(tenant,payload) VALUES (%s,%s) ON CONFLICT(tenant) DO UPDATE SET payload=excluded.payload',(self.tenant,payload))

    def _row(self,conn,ident,locked=False):
        self.validate_id(ident)
        row=conn.execute('SELECT object_key,payload FROM correo_messages WHERE tenant=%s AND id=%s'+(' FOR UPDATE' if locked else ''),(self.tenant,ident)).fetchone()
        if not row:raise FileNotFoundError('Mensaje no disponible.')
        if not row[0].startswith(self.tenant+'/messages/'+ident+'/'):
            raise ValueError('La referencia del original no pertenece al archivo.')
        value=self._decrypt(row[1],self._context(ident))
        if value['info'].get('id')!=ident:raise ValueError('Metadatos de mensaje inconsistentes.')
        return row[0],value

    def info(self,ident):
        with self.database.transaction() as conn:return self._row(conn,ident)[1]['info']

    def _raw(self,ident,key):
        return self.cipher.decrypt(self.objects.get(key),'original:'+self.tenant+':'+ident+':'+key)

    def raw(self,ident):
        with self.database.transaction() as conn:key,_=self._row(conn,ident)
        return self._raw(ident,key)

    def save(self,raw,**incoming):
        raw=bytes(raw)
        ident=incoming.get('id',uuid.uuid4().hex);self.validate_id(ident)
        uidl=incoming.get('uidl');acct=incoming.get('account','')
        uid_hash=hashlib.sha256(uidl.encode('utf-8')).hexdigest() if uidl is not None else None
        with self.lock,self.database.transaction() as conn:
            if uidl is not None:
                row=conn.execute('SELECT id,payload FROM correo_messages WHERE tenant=%s AND account=%s AND uidl=%s',(self.tenant,acct,uid_hash)).fetchone()
                if row:return self._decrypt(row[1],self._context(row[0]))['info']
            existing=conn.execute('SELECT payload FROM correo_messages WHERE tenant=%s AND id=%s FOR UPDATE',(self.tenant,ident)).fetchone()
            previous=self._decrypt(existing[0],self._context(ident))['info'] if existing else {}
            info={**dict(id=ident,account='',uidl=None,folder='inbox',unread=1,starred=0,archived=0,state='',created=now()),**previous,**incoming,'id':ident}
            if existing and (previous.get('uidl') is not None or uidl is not None):
                raise ValueError('No se puede reemplazar un original recibido con otros identificadores.')
            value={'info':info,'index':metadata(raw)}
            key=self.tenant+'/messages/'+ident+'/'+uuid.uuid4().hex
            self.objects.put(key,self.cipher.encrypt(raw,'original:'+self.tenant+':'+ident+':'+key))
            payload=self._encrypt(value,self._context(ident))
            if existing:
                conn.execute('UPDATE correo_messages SET object_key=%s,payload=%s WHERE tenant=%s AND id=%s',(key,payload,self.tenant,ident))
                return info
            row=conn.execute('INSERT INTO correo_messages(tenant,id,account,uidl,object_key,payload,created) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id',(self.tenant,ident,acct,uid_hash,key,payload,info['created'])).fetchone()
            if row:return info
            # Another invocation won the race. Its committed metadata stays authoritative.
            if uidl is not None:
                winner=conn.execute('SELECT id,payload FROM correo_messages WHERE tenant=%s AND account=%s AND uidl=%s',(self.tenant,acct,uid_hash)).fetchone()
                if winner:return self._decrypt(winner[1],self._context(winner[0]))['info']
            raise ValueError('El mensaje cambió mientras se guardaba; volvé a cargarlo.')

    def update(self,ident,**changes):
        with self.lock,self.database.transaction() as conn:
            key,value=self._row(conn,ident,locked=True)
            info=value['info']
            if any(key in changes and changes[key]!=info.get(key) for key in ('id','account','uidl','created')):
                raise ValueError('No se pueden cambiar los identificadores de un mensaje.')
            info.update(changes)
            conn.execute('UPDATE correo_messages SET payload=%s WHERE tenant=%s AND id=%s',(self._encrypt(value,self._context(ident)),self.tenant,ident))
            return info

    def known(self,acct):
        with self.database.transaction() as conn:
            rows=conn.execute('SELECT id,payload FROM correo_messages WHERE tenant=%s AND account=%s AND uidl IS NOT NULL',(self.tenant,acct)).fetchall()
        return {self._decrypt(payload,self._context(ident))['info']['uidl'] for ident,payload in rows}

    def listing(self,folder,query=''):
        if folder not in ('inbox','archive','drafts','sent','outbox'):raise ValueError('Carpeta inválida.')
        with self.database.transaction() as conn:
            rows=conn.execute('SELECT id,payload FROM correo_messages WHERE tenant=%s ORDER BY created DESC,id',(self.tenant,)).fetchall()
        result=[];query=query.casefold()
        for ident,payload in rows:
            value=self._decrypt(payload,self._context(ident));info,meta=value['info'],value['index']
            if folder=='archive':match=info['folder']=='inbox' and info['archived']
            elif folder=='inbox':match=info['folder']=='inbox' and not info['archived']
            else:match=info['folder']==folder
            if not match:continue
            if query and not any(query in str(meta.get(key,'')).casefold() for key in ('subject','sender','body')):continue
            result.append({**{key:(meta if key in meta else info).get(key) for key in ('id','subject','sender','recipients','date','unread','starred','archived','state','created')},'preview':str(meta.get('body',''))[:180]})
        return result

    def backup(self):
        # SHARE locks block concurrent metadata edits; immutable objects keep each
        # selected version readable throughout this consistent database snapshot.
        with self.lock,self.database.transaction() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            row=conn.execute('SELECT payload FROM correo_configs WHERE tenant=%s FOR SHARE',(self.tenant,)).fetchone()
            config={**self.defaults,**(self._decrypt(row[0],'config:'+self.tenant) if row else {})}
            rows=conn.execute('SELECT id,object_key,payload FROM correo_messages WHERE tenant=%s ORDER BY created,id FOR SHARE',(self.tenant,)).fetchall()
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as archive:
                archive.writestr('manifest.json',json.dumps({'format':'correo-uns-v1','created':now()}))
                archive.writestr('config.json',json.dumps({key:config[key] for key in DEFAULT},ensure_ascii=False))
                for ident,key,payload in rows:
                    self.validate_id(ident)
                    if not key.startswith(self.tenant+'/messages/'+ident+'/'):raise ValueError('Referencia de respaldo inválida.')
                    value=self._decrypt(payload,self._context(ident))
                    archive.writestr('messages/'+ident+'.json',json.dumps(value['info'],ensure_ascii=False))
                    archive.writestr('messages/'+ident+'.eml',self._raw(ident,key))
            return buf.getvalue()

    def restore(self,data):
        raise ValueError('La restauración en la nube se realiza mediante la herramienta administrativa de migración.')
