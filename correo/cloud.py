"""Explicit cloud boot; never falls back to local mail files or OS credentials."""
from dataclasses import dataclass,field
import os
from urllib.parse import urlsplit,parse_qs
from .accounts import Account,normalize_address
from .auth import OverlayVault,WebSettings
from .accounts import EmptyVault
from .store import DEFAULT,secret_key


@dataclass(frozen=True)
class CloudSettings:
    origin: str
    addresses: tuple
    database_url: str=field(repr=False)
    endpoint: str
    bucket: str
    access_key: str=field(repr=False)
    secret_key: str=field(repr=False)
    encryption_key: str=field(repr=False)

    @classmethod
    def from_env(cls,env=None):
        env=os.environ if env is None else env
        keys=('CORREO_ORIGIN','CORREO_ALLOWED_ACCOUNTS','DATABASE_URL','S3_ENDPOINT_URL',
              'S3_BUCKET','S3_ACCESS_KEY_ID','S3_SECRET_ACCESS_KEY','CORREO_ENCRYPTION_KEY')
        if any(not env.get(key,'').strip() for key in keys):
            raise ValueError('La configuración privada de la nube está incompleta.')
        origin=env['CORREO_ORIGIN'].strip();web=WebSettings(origin)
        if not web.secure:raise ValueError('El despliegue requiere HTTPS.')
        addresses=tuple(sorted(set(normalize_address(a) for a in env['CORREO_ALLOWED_ACCOUNTS'].split(',') if a.strip())))
        if len(addresses)!=2:raise ValueError('Esta beta requiere exactamente dos cuentas autorizadas.')
        endpoint=env['S3_ENDPOINT_URL'].strip();url=urlsplit(endpoint)
        if url.scheme!='https' or not url.hostname or url.username or url.password or url.path not in ('','/') or url.query or url.fragment:
            raise ValueError('El almacenamiento requiere un origen HTTPS válido.')
        dburl=env['DATABASE_URL'].strip();db=urlsplit(dburl)
        if db.scheme not in ('postgres','postgresql') or not db.hostname:
            raise ValueError('Configuración PostgreSQL inválida.')
        if parse_qs(db.query).get('sslmode',['verify-full'])[0] not in ('require','verify-full','verify-ca'):
            raise ValueError('La base de datos requiere TLS.')
        return cls(origin,addresses,dburl,endpoint,env['S3_BUCKET'].strip(),env['S3_ACCESS_KEY_ID'],env['S3_SECRET_ACCESS_KEY'],env['CORREO_ENCRYPTION_KEY'])


class CloudAccounts:
    """Fresh per-request service/vault; all durable data belongs to remote stores."""
    def __init__(self,settings,database,objects,cipher,service_factory=None):
        from .cloud_store import CloudStore
        from .cloud_service import CloudService
        self.settings,self.database,self.objects,self.cipher=settings,database,objects,cipher
        self.store_factory=CloudStore;self.service_factory=service_factory or CloudService
        self.owner=self.existing(settings.addresses[0])

    def allowed(self,address):return address in self.settings.addresses

    def _store(self,address):
        if not self.allowed(address):raise PermissionError('Cuenta no habilitada.')
        defaults={**DEFAULT,'address':address,'pop_user':address,'smtp_user':address,'smtp_port':587}
        return self.store_factory(self.database,self.objects,self.cipher,address,defaults=defaults)

    def config_for(self,address):
        if not self.allowed(address):return None
        return self._store(address).config()

    def existing(self,address,password=None):
        if not self.allowed(address):return None
        store=self._store(address);vault=OverlayVault(EmptyVault())
        if password:
            cfg=store.config()
            for protocol in ('pop','smtp'):vault.put(secret_key(cfg,protocol),password,False)
        return Account(address,store,vault,self.service_factory(store,vault),guest=True)

    def ensure(self,address):
        item=self.existing(address)
        if item is None:raise PermissionError('Cuenta no habilitada.')
        item.store.save_config(item.store.config())
        return item

    def login_operation(self,address):return self.existing(address).service.operation
    def clear_inactive(self,active):pass  # Credentials are held by encrypted, expiring sessions only.
    def start(self):pass
    def stop(self):pass


def create_cloud_app(settings=None):
    from .cloud_crypto import CloudCipher
    from .cloud_store import CloudDatabase,S3Objects
    from .cloud_service import PostgresServiceRepository
    from .cloud_uploads import CloudUploads
    from .web import create_app
    import boto3
    from botocore.config import Config
    settings=settings or CloudSettings.from_env()
    cipher=CloudCipher(settings.encryption_key)
    database=CloudDatabase(settings.database_url)
    database.initialize()
    PostgresServiceRepository(database).initialize()
    # Upload schema is initialized by its adapter (private chunks, no public URLs).
    client=boto3.client('s3',endpoint_url=settings.endpoint,aws_access_key_id=settings.access_key,
                        aws_secret_access_key=settings.secret_key,region_name='auto',
                        config=Config(connect_timeout=8,read_timeout=25,retries={'max_attempts':2},request_checksum_calculation='when_required',response_checksum_validation='when_required'))
    accounts=CloudAccounts(settings,database,S3Objects(client,settings.bucket),cipher)
    CloudUploads(accounts.owner.store).initialize()
    return create_app(start_worker=False,web=WebSettings(settings.origin),cloud=accounts)


def deployment_app():
    """A missing provider configuration exposes no login, mail or local fallback."""
    try:return create_cloud_app()
    except Exception as exc:
        # Trace locations and exception types help diagnose a private deployment
        # without logging exception messages (which can contain connection URLs).
        import logging
        import traceback
        frames=traceback.extract_tb(exc.__traceback__)
        locations=' > '.join(frame.name+':'+str(frame.lineno) for frame in frames[-4:])
        logging.getLogger('correo.cloud').error('cloud_startup_failed type=%s locations=%s',type(exc).__name__,locations)
        from fastapi import FastAPI
        from fastapi.responses import HTMLResponse,JSONResponse
        app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
        @app.get('/')
        def unavailable():
            return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Correo UNS</title><h1>Correo UNS</h1><p>El servicio privado está en preparación. Todavía no se habilitó el ingreso.</p>',status_code=503,headers={'Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'"})
        @app.api_route('/{path:path}',methods=['GET','POST','PUT','PATCH','DELETE'])
        def denied(path:str):return JSONResponse({'detail':'Servicio privado todavía no disponible.'},status_code=503,headers={'Cache-Control':'no-store'})
        return app
