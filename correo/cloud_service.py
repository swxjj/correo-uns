"""Bounded, request-scoped mail work with PostgreSQL coordination.

The cloud service never relies on a worker surviving an HTTP response. An
advisory transaction lock pins its database connection for the whole operation,
including with a transaction-mode pooler. No expiry can let a second live
operation steal the lock; PostgreSQL releases it when the connection ends.
"""
from collections.abc import MutableMapping
import hashlib
import json
import logging
import smtplib
import time
import traceback

from .mime import addresses, build_message, content
from .service import Service, UserError, close_client, explain
from .store import account, now


DEFAULT_STATUS = dict(running=False, progress='', last_update=None, error='',
                      uidl=None, downloaded=0, next_attempt=None, remaining=0,
                      failures=0)


class LostOperation(UserError):
    def __init__(self):
        super().__init__('Se perdió el bloqueo de la operación. Revisá su estado antes de volver a intentar.')


class PostgresOperationLock:
    """One transaction-scoped lock per account, never a process-local mutex."""
    def __init__(self, database, tenant, on_acquired=None):
        self.database, self.tenant, self.on_acquired = database, tenant, on_acquired
        self.context = self.connection = None
        self.key = int.from_bytes(hashlib.sha256(('correo-operation:'+tenant).encode()).digest()[:8], 'big', signed=True)

    def acquire(self, blocking=False):
        # Blocking requests can exhaust a serverless worker; callers must retry.
        if self.context is not None:return False
        context = self.database.transaction()
        connection = context.__enter__()
        try:
            # Longer than the deployment's 300-second request ceiling. A dead
            # worker cannot hold a transaction indefinitely on the pooler.
            connection.execute("SET LOCAL idle_in_transaction_session_timeout = '330s'")
            row = connection.execute('SELECT pg_try_advisory_xact_lock(%s)', (self.key,)).fetchone()
            held = next(iter(row.values())) if isinstance(row, dict) else row[0]
            if not held:
                context.__exit__(None,None,None)
                return False
            self.context,self.connection=context,connection
            if self.on_acquired:self.on_acquired()
            return True
        except BaseException as exc:
            if self.context is context:self.context=self.connection=None
            context.__exit__(type(exc),exc,exc.__traceback__)
            raise

    def assert_held(self):
        if self.connection is None:raise LostOperation()
        try:self.connection.execute('SELECT 1')
        except Exception:raise LostOperation() from None

    def release(self):
        context,self.context=self.context,None
        self.connection=None
        if context is not None:
            try:context.__exit__(None,None,None)
            except Exception:
                # A failed close must not replace the SMTP result. A connection
                # that died has already lost its PostgreSQL transaction lock.
                pass


class PostgresServiceRepository:
    def __init__(self,database):self.database=database

    def initialize(self):
        with self.database.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS correo_service_status (tenant TEXT PRIMARY KEY, status JSONB NOT NULL)')

    def load_status(self,tenant):
        with self.database.transaction() as db:
            row=db.execute('SELECT status FROM correo_service_status WHERE tenant=%s',(tenant,)).fetchone()
            if not row:return {}
            value=row['status'] if isinstance(row,dict) else row[0]
            return json.loads(value) if isinstance(value,str) else value

    def patch_status(self,tenant,changes):
        with self.database.transaction() as db:
            db.execute('INSERT INTO correo_service_status (tenant,status) VALUES (%s,%s::jsonb) ON CONFLICT (tenant) DO UPDATE SET status=correo_service_status.status || EXCLUDED.status',(tenant,json.dumps(changes)))

    def operation(self,tenant,on_acquired=None):
        return PostgresOperationLock(self.database,tenant,on_acquired)


class DurableStatus(MutableMapping):
    def __init__(self,repository,tenant):
        self.repository,self.tenant=repository,tenant
        self.guard=None
    def snapshot(self):return {**DEFAULT_STATUS,**self.repository.load_status(self.tenant)}
    def __getitem__(self,key):return self.snapshot()[key]
    def __iter__(self):return iter(self.snapshot())
    def __len__(self):return len(self.snapshot())
    def __setitem__(self,key,value):self.update({key:value})
    def __delitem__(self,key):raise TypeError('El estado usa campos explícitos.')
    def update(self,*args,**kwargs):
        changes=dict(*args,**kwargs)
        if any(k not in DEFAULT_STATUS for k in changes):raise ValueError('Campo de estado inválido.')
        if self.guard:self.guard()
        self.repository.patch_status(self.tenant,changes)


class CloudService(Service):
    """POP batches and SMTP actions finish before returning their HTTP response."""
    def __init__(self,store,secrets,repository=None,*,batch_size=20,budget_seconds=35,max_message_bytes=25*1024**2,clock=time.monotonic,wall_clock=time.time):
        super().__init__(store,secrets)
        self.repository=repository or PostgresServiceRepository(store.database)
        self.tenant=store.tenant
        self.status=DurableStatus(self.repository,self.tenant)
        self.operation=self.repository.operation(self.tenant,self._recover_interrupted)
        self.status.guard=self.operation.assert_held
        self.batch_size=max(1,min(int(batch_size),50))
        self.budget_seconds=max(1,min(float(budget_seconds),120))
        self.max_message_bytes=max_message_bytes
        self.clock,self.wall_clock=clock,wall_clock

    def _recover_interrupted(self):
        # A constructor or GET must never mark another worker's active send as
        # uncertain. Reconciliation is allowed only after acquiring the lock.
        for row in self.store.listing('outbox'):
            info=self.store.info(row['id'])
            if info.get('state') in ('sending','preparing'):
                self.store.update(row['id'],state='uncertain' if info['state']=='sending' else 'failed')
        if self.status['running']:
            self.status.update(running=False,progress='La actualización anterior se interrumpió. Se conservaron los mensajes confirmados.')

    def start(self,enabled=None):
        # Browser polling or an authenticated scheduler explicitly invokes work.
        # Creating a background thread here would lose work after HTTP return.
        return None

    def start_sync(self):
        return self.sync()

    def _message(self,client,number):
        # Refuse a declared oversized message before RETR. A conforming UNS
        # server reports octets through LIST; no DELE is ever performed.
        if callable(getattr(client,'list',None)):
            # poplib returns one bytes line for LIST <number>, unlike LIST
            # without an argument (which returns a multiline tuple).
            response=client.list(number)
            fields=response.split() if isinstance(response,bytes) else []
            if len(fields)<3 or fields[0]!=b'+OK' or fields[1]!=str(number).encode('ascii') or not fields[2].isdigit():
                raise UserError('No se pudo comprobar el tamaño del mensaje en el servidor. No se descargó ni borró.')
            size=int(fields[2])
            if size>self.max_message_bytes:
                raise UserError('Un mensaje supera el límite de 25 MB de esta beta. No se borró del servidor; consultalo con otro cliente.')
        lines=client.retr(number)[1]
        if sum(len(line)+2 for line in lines)>self.max_message_bytes:
            raise UserError('Un mensaje supera el límite de 25 MB de esta beta. No se borró del servidor.')
        return b'\r\n'.join(lines)+b'\r\n'

    def sync(self,already_acquired=False):
        if not already_acquired and not self.operation.acquire(blocking=False):
            raise UserError('Hay otra operación de esta cuenta en curso. Esperá a que termine.')
        client=None
        started=self.clock()
        failures=0
        try:
            previous=self.status.snapshot();failures=previous['failures']
            self.status.update(running=True,error='',downloaded=0,remaining=0,progress='Conectando de forma segura…')
            cfg=self.store.config();client=self.pop(cfg)
            listing=self.uidls(client);known=self.store.known(account(cfg))
            pending=[(n,u) for n,u in listing if u not in known]
            downloaded=0
            for number,uid in pending:
                if downloaded>=self.batch_size or self.clock()-started>=self.budget_seconds:break
                self.operation.assert_held()
                self.status.update(progress=f'Descargando {downloaded+1} de {len(pending)} mensajes nuevos…')
                raw=self._message(client,number)
                self.operation.assert_held()
                ident=hashlib.sha256((account(cfg)+'\0'+uid).encode()).hexdigest()[:32]
                self.store.save(raw,id=ident,account=account(cfg),uidl=uid)
                downloaded+=1
                self.status.update(downloaded=downloaded)
            remaining=len(pending)-downloaded
            # Only a fully completed mailbox check updates last_update.
            changes=dict(progress=f'Guardados {downloaded} mensajes. '+(f'Quedan {remaining}; continuá la actualización.' if remaining else 'Actualizado.'),error='',remaining=remaining,failures=0)
            if not remaining:changes['last_update']=now()
            self.status.update(changes);failures=0
        except Exception as exc:
            locations=' > '.join(frame.name+':'+str(frame.lineno) for frame in traceback.extract_tb(exc.__traceback__)[-4:])
            response=getattr(exc,'response',None)
            code=response.get('Error',{}).get('Code') if isinstance(response,dict) else None
            safe_codes={'InvalidArgument','InvalidAccessKeyId','AccessDenied','SignatureDoesNotMatch','NoSuchBucket','RequestTimeout'}
            logging.getLogger('correo.cloud_service').error('sync_failed type=%s provider=%s locations=%s',type(exc).__name__,code if code in safe_codes else 'unspecified',locations)
            failures+=1
            try:self.status.update(error=explain(exc),failures=failures)
            except LostOperation:pass  # A new owner may already be updating.
        finally:
            if client:close_client(client)
            try:
                self.operation.assert_held()
                delay=max(self.store.config()['interval']*60,min(3600,60*2**min(failures,6)))
                if self.status['remaining'] and not failures:delay=1
                self.next_due=self.clock()+delay
                self.status.update(running=False,next_attempt=self.wall_clock()+delay)
            except LostOperation:pass
            finally:self.operation.release()
        return self.status.snapshot()

    def send(self,draft_id):
        if not self.operation.acquire(blocking=False):raise UserError('Hay otra operación de esta cuenta en curso. Esperá a que termine.')
        client=attempt=None
        data_started=accepted=False
        try:
            info=self.store.info(draft_id)
            if info['folder']!='drafts':raise UserError('Solo se pueden enviar borradores.')
            for row in self.store.listing('outbox')+self.store.listing('sent'):
                other=self.store.info(row['id'])
                if other.get('draft_id')==draft_id and other.get('state') in ('sending','uncertain','accepted'):
                    raise UserError('Este borrador ya tiene un envío aceptado o incierto. No se reenviará automáticamente.')
            draft=info['draft']
            recipients=list(dict.fromkeys(addresses(draft.get('to',''))+addresses(draft.get('cc',''))+addresses(draft.get('bcc',''))))
            if not recipients:raise UserError('Agregá al menos un destinatario.')
            cfg=self.store.config()
            attachments=[(a['name'],a['data']) for a in content(self.store.raw(draft_id))[3]]
            raw=build_message(cfg,draft,attachments)
            self.operation.assert_held()
            attempt=self.store.save(raw,folder='outbox',state='preparing',unread=0,draft_id=draft_id,bcc=draft.get('bcc',''))
            client=self.smtp(cfg)
            self.operation.assert_held()
            code,_=client.mail(cfg['address'])
            if code!=250:raise UserError('SMTP rechazó el remitente. No se envió el mensaje.')
            for recipient in recipients:
                code,_=client.rcpt(recipient)
                if code not in (250,251):raise UserError('SMTP rechazó un destinatario. Se canceló el envío antes de transmitir el mensaje.')
            self.store.update(attempt['id'],state='sending')
            self.operation.assert_held()
            data_started=True
            code,_=client.data(raw)
            if code!=250:
                data_started=False
                raise UserError('SMTP no aceptó el mensaje. Podés corregir el borrador y volver a intentar.')
            accepted=True
            self.operation.assert_held()
            self.store.update(attempt['id'],folder='sent',state='accepted')
            return dict(message='El servidor SMTP aceptó el mensaje. Esto no confirma su entrega final.',id=attempt['id'],state='accepted')
        except Exception as exc:
            if isinstance(exc,smtplib.SMTPDataError):data_started=False
            uncertain=accepted or data_started or isinstance(exc,LostOperation)
            state='uncertain' if uncertain else 'failed'
            if attempt:
                try:
                    self.operation.assert_held()
                    current=self.store.info(attempt['id'])
                    if current.get('state')=='accepted':
                        return dict(message='El servidor SMTP aceptó el mensaje. Esto no confirma su entrega final.',id=attempt['id'],state='accepted')
                    self.store.update(attempt['id'],state=state)
                except Exception:
                    # Durable 'sending' still prevents a resend and is recovered
                    # as uncertain on the next successful lock acquisition.
                    uncertain=accepted or data_started or uncertain
            if uncertain:
                return dict(message='Resultado incierto: el servidor podría haber aceptado el mensaje. Verificá con el destinatario antes de volver a enviar. No hay reintentos automáticos.',state='uncertain',id=attempt['id'] if attempt else None)
            raise UserError(explain(exc)) from None
        finally:
            if client:close_client(client)
            self.operation.release()
