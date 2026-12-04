"""Durable web sessions for stateless runtimes; credentials are encrypted until expiry."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import poplib
import secrets
import smtplib
import threading
import time

from .auth import IDLE_SECONDS, MAX_SECONDS, login_address
from .service import close_client, explain
from .tls import context as tls_context


def _lock_key(value):
    return int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], 'big', signed=True)


def _entry(row):
    if row is None:return None
    if isinstance(row,dict):return dict(row)
    return dict(zip(('account','csrf','created','seen','smtp','warning','encrypted_credential'),row))


class PostgresAuthRepository:
    """All coordination is transaction-backed, including limits across instances."""
    def __init__(self, database):
        self.database=database
        with database.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS correo_auth_pre (token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, created DOUBLE PRECISION NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS correo_auth_sessions (token_hash TEXT PRIMARY KEY, account TEXT NOT NULL, csrf TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, seen DOUBLE PRECISION NOT NULL, smtp BOOLEAN NOT NULL, warning TEXT NOT NULL, encrypted_credential BYTEA NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS correo_auth_attempts (account_key TEXT NOT NULL, attempted DOUBLE PRECISION NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS correo_auth_sessions_account ON correo_auth_sessions(account)')
            db.execute('CREATE INDEX IF NOT EXISTS correo_auth_attempts_time ON correo_auth_attempts(attempted)')

    def clean(self,now):
        with self.database.transaction() as db:
            self._clean(db,now)

    @staticmethod
    def _clean(db,now):
        db.execute('DELETE FROM correo_auth_pre WHERE created<=%s',(now-600,))
        db.execute('DELETE FROM correo_auth_sessions WHERE seen<=%s OR created<=%s',(now-IDLE_SECONDS,now-MAX_SECONDS))
        db.execute('DELETE FROM correo_auth_attempts WHERE attempted<=%s',(now-300,))

    def bootstrap(self,digest,csrf,now):
        with self.database.transaction() as db:
            db.execute('SELECT pg_advisory_xact_lock(%s)',(_lock_key('correo-bootstrap'),))
            self._clean(db,now)
            # Bound anonymous state even when attackers create many bootstrap cookies.
            db.execute('DELETE FROM correo_auth_pre WHERE token_hash IN (SELECT token_hash FROM correo_auth_pre ORDER BY created DESC OFFSET 255)')
            db.execute('INSERT INTO correo_auth_pre(token_hash,csrf,created) VALUES(%s,%s,%s)',(digest,csrf,now))

    def pre_csrf(self,digest,now):
        with self.database.transaction() as db:
            row=db.execute('SELECT csrf FROM correo_auth_pre WHERE token_hash=%s AND created>%s',(digest,now-600)).fetchone()
        return (row.get('csrf') if isinstance(row,dict) else row[0]) if row else None

    def delete_pre(self,digest):
        with self.database.transaction() as db:db.execute('DELETE FROM correo_auth_pre WHERE token_hash=%s',(digest,))

    def consume_attempt(self,account,now):
        with self.database.transaction() as db:
            db.execute('SELECT pg_advisory_xact_lock(%s)',(_lock_key('correo-auth-rate'),))
            self._clean(db,now)
            row=db.execute('SELECT count(*) AS total, count(*) FILTER (WHERE account_key=%s) AS own FROM correo_auth_attempts',(account,)).fetchone()
            total,own=(row['total'],row['own']) if isinstance(row,dict) else row
            if total>=30 or own>=5:return False
            db.execute('INSERT INTO correo_auth_attempts(account_key,attempted) VALUES(%s,%s)',(account,now))
            return True

    @contextmanager
    def login_guard(self,account):
        # A transaction-scoped advisory lock is released even if this process dies.
        with self.database.transaction() as db:
            row=db.execute('SELECT pg_try_advisory_xact_lock(%s) AS acquired',(_lock_key('correo-login:'+account),)).fetchone()
            yield row['acquired'] if isinstance(row,dict) else row[0]

    def create_session(self,digest,entry,old_digest,now):
        with self.database.transaction() as db:
            self._clean(db,now)
            if old_digest:db.execute('DELETE FROM correo_auth_sessions WHERE token_hash=%s',(old_digest,))
            db.execute('DELETE FROM correo_auth_sessions WHERE token_hash IN (SELECT token_hash FROM correo_auth_sessions WHERE account=%s ORDER BY created DESC,token_hash DESC OFFSET 15)',(entry['account'],))
            db.execute('INSERT INTO correo_auth_sessions(token_hash,account,csrf,created,seen,smtp,warning,encrypted_credential) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(digest,entry['account'],entry['csrf'],entry['created'],entry['seen'],entry['smtp'],entry['warning'],entry['encrypted_credential']))

    def session(self,digest,now,touch):
        with self.database.transaction() as db:
            self._clean(db,now)
            if touch:
                row=db.execute('UPDATE correo_auth_sessions SET seen=%s WHERE token_hash=%s AND seen>%s AND created>%s RETURNING account,csrf,created,seen,smtp,warning,encrypted_credential',(now,digest,now-IDLE_SECONDS,now-MAX_SECONDS)).fetchone()
            else:
                row=db.execute('SELECT account,csrf,created,seen,smtp,warning,encrypted_credential FROM correo_auth_sessions WHERE token_hash=%s AND seen>%s AND created>%s',(digest,now-IDLE_SECONDS,now-MAX_SECONDS)).fetchone()
        return _entry(row)

    def delete_session(self,digest):
        with self.database.transaction() as db:db.execute('DELETE FROM correo_auth_sessions WHERE token_hash=%s',(digest,))


class _BootstrapCompatibility:
    def __init__(self,repository):self.repository=repository
    def pop(self,digest,default=None):
        self.repository.delete_pre(digest)
        return default


class CloudAuth:
    def __init__(self,database,cipher,settings,accounts,clock=time.time,repository=None):
        self.database,self.cipher,self.settings,self.accounts,self.clock=database,cipher,settings,accounts,clock
        self.repository=repository if repository is not None else PostgresAuthRepository(database)
        self.lock=threading.RLock()
        self.pre=_BootstrapCompatibility(self.repository)
        self.probe=self.check_protocol

    @staticmethod
    def digest(value):return hashlib.sha256(value.encode()).hexdigest()

    def clean(self):self.repository.clean(self.clock())

    def bootstrap(self):
        now=self.clock();raw=secrets.token_urlsafe(32);entry={'csrf':secrets.token_urlsafe(32),'created':now}
        self.repository.bootstrap(self.digest(raw),entry['csrf'],now)
        return raw,entry

    def login_csrf(self,raw,token):
        if not raw or not isinstance(token,str) or not token.isascii():return False
        csrf=self.repository.pre_csrf(self.digest(raw),self.clock())
        return bool(csrf and secrets.compare_digest(csrf,token))

    def session(self,raw,touch=True):
        digest=self.digest(raw or '')
        entry=self.repository.session(digest,self.clock(),touch)
        if not entry:return None
        if not self.accounts.allowed(entry['account']):
            self.repository.delete_session(digest);return None
        try:
            credential=self.cipher.decrypt(bytes(entry.pop('encrypted_credential')),'session:'+digest+':'+entry['account']).decode('utf-8')
        except Exception:
            # Key rotation or corrupted ciphertext revokes the session, never falls back.
            self.repository.delete_session(digest);return None
        return {**entry,'credential':credential}

    def check_protocol(self,protocol,cfg,password):
        client=None
        try:
            ctx=tls_context();host=cfg[protocol+'_host'];port=cfg[protocol+'_port']
            if protocol=='pop':
                if cfg['pop_tls']=='ssl':client=poplib.POP3_SSL(host,port,timeout=12,context=ctx)
                else:
                    client=poplib.POP3(host,port,timeout=12);client.stls(context=ctx)
                client.user(cfg['pop_user']);client.pass_(password)
            else:
                if cfg['smtp_tls']=='ssl':client=smtplib.SMTP_SSL(host,port,timeout=12,context=ctx)
                else:
                    client=smtplib.SMTP(host,port,timeout=12);client.ehlo();client.starttls(context=ctx)
                client.ehlo();client.login(cfg['smtp_user'],password)
            return True,''
        except Exception as exc:return False,explain(exc)
        finally:
            if client:close_client(client)

    def login(self,surname,lu,password,old_cookie=''):
        try:address=login_address(surname,lu)
        except ValueError:address=None
        now=self.clock()
        account_key=self.digest(address or '<invalid>')
        if not self.repository.consume_attempt(account_key,now):
            return None,429,'Demasiados intentos. Esperá cinco minutos antes de volver a probar.'
        if not address or not self.accounts.allowed(address):
            return None,401,'No se pudo validar el acceso. Revisá apellido, LU y contraseña.'
        cfg=self.accounts.config_for(address)
        if not cfg or not secrets.compare_digest(address,cfg.get('address','').lower()):
            return None,401,'No se pudo validar el acceso. Revisá apellido, LU y contraseña.'
        with self._operation(address) as available:
            if not available:return None,429,'Hay una operación de correo en curso para esta cuenta. Esperá antes de ingresar.'
            return self._login_locked(address,cfg,password,old_cookie)

    @contextmanager
    def _operation(self,address):
        operation=self.accounts.login_operation(address) if hasattr(self.accounts,'login_operation') else None
        acquired=operation is None or operation.acquire(blocking=False)
        try:yield acquired
        finally:
            if operation is not None and acquired:operation.release()

    def _login_locked(self,address,cfg,password,old_cookie):
        with self.repository.login_guard(address) as acquired:
            if not acquired:return None,429,'Ya hay una validación en curso para esta cuenta. Esperá antes de volver a intentar.'
            cfg={**cfg,'pop_user':address,'smtp_user':address}
            with ThreadPoolExecutor(max_workers=2) as pool:
                pop=pool.submit(self.probe,'pop',cfg,password)
                smtp=pool.submit(self.probe,'smtp',cfg,password)
                pop_ok,_=pop.result();smtp_ok,_=smtp.result()
            if not pop_ok:
                return None,401,'No se pudo validar el acceso POP3. Revisá la contraseña o intentá más tarde si el servicio de la UNS no está disponible.'
            # Do not create an archive for an unauthenticated institutional identity.
            self.accounts.ensure(address)
            now=self.clock();raw=secrets.token_urlsafe(32);digest=self.digest(raw)
            warning='' if smtp_ok else 'Ingresaste con POP3. SMTP no pudo autenticarse; podés leer y guardar borradores, pero el envío está deshabilitado. Volvé a iniciar sesión para probarlo nuevamente.'
            entry={'account':address,'csrf':secrets.token_urlsafe(32),'created':now,'seen':now,'smtp':smtp_ok,'warning':warning}
            encrypted=self.cipher.encrypt(password.encode('utf-8'),'session:'+digest+':'+address)
            self.repository.create_session(digest,{**entry,'encrypted_credential':encrypted},self.digest(old_cookie) if old_cookie else None,now)
            return (raw,entry),200,''

    def logout(self,raw):
        self.repository.delete_session(self.digest(raw or ''))
        self.clean()
