"""HTTP integration of cloud adapters across two independent app instances.

Storage SQL is exercised through a local SQLite protocol adapter and immutable
memory objects. Auth/service coordination is shared in-memory for this suite;
the PostgreSQL-specific suite validates the real shared repository separately.
Every account, password and message below is fictitious.
"""
import base64
from contextlib import ExitStack
from email.message import EmailMessage
from email import policy
import io
import re
import zipfile

from fastapi.testclient import TestClient
import pytest

from correo.auth import COOKIE, WebSettings
from correo.cloud import CloudAccounts, CloudSettings, deployment_app
from correo.cloud_crypto import CloudCipher
from correo.cloud_service import CloudService
from correo.cloud_service import PostgresServiceRepository
from correo.cloud_store import CloudDatabase
from correo.cloud_uploads import CloudUploads, CHUNK_SIZE
from correo.web import create_app
from correo.mime import build_message
from test_cloud_auth import Repository
from test_cloud_service import MemoryRepository
from test_cloud_store import SQLConnection, Objects
from test_cloud_postgres import pg_database, postgres_cluster
from conftest import FakePOP, FakeSMTP

ORIGIN='https://private.example.test'
OWNER='perez.123456@alu.uns.edu.ar'
GUEST='gomez.234567@alu.uns.edu.ar'
PASSWORD='fictional-cloud-password'


def message(subject):
    msg=EmailMessage(policy=policy.SMTP);msg['From']='fixture@example.test';msg['To']='student@example.test';msg['Subject']=subject
    msg.set_content('Texto ficticio de '+subject)
    msg.add_alternative('<p>Contenido ficticio</p><a href="https://example.test/verify?t=FAKE">Verificar</a>',subtype='html')
    msg.add_attachment(b'FICTITIOUS-ATTACHMENT',maintype='application',subtype='octet-stream',filename='fixture.txt')
    return msg.as_bytes()


def token(client):
    return re.search(r'name="csrf-token" content="([^"]+)"',client.get('/').text).group(1)


def headers(client):return {'Origin':ORIGIN,'X-CSRF-Token':token(client)}


def login(client,guest=False):
    return client.post('/api/auth/login',headers=headers(client),json={'surname':'gomez' if guest else 'perez','lu':'234567' if guest else '123456','password':PASSWORD})


@pytest.fixture(params=('sqlite','postgres'))
def apps(request,tmp_path,monkeypatch):
    import correo.cloud_auth as auth_mod
    import correo.web as web_mod
    real=request.param=='postgres'
    database=request.getfixturevalue('pg_database') if real else CloudDatabase('fake',connect=lambda:SQLConnection(tmp_path/'remote-database.sqlite'))
    database.initialize();objects=Objects();cipher=CloudCipher(base64.urlsafe_b64encode(b'I'*32))
    settings=CloudSettings(ORIGIN,(OWNER,GUEST),'postgresql://fake','https://objects.example.test','private','fake','fake',base64.urlsafe_b64encode(b'I'*32).decode())
    auth_repo=auth_mod.PostgresAuthRepository(database) if real else Repository()
    services=PostgresServiceRepository(database) if real else MemoryRepository();smtp=[]
    if real:services.initialize()
    monkeypatch.setattr(auth_mod,'PostgresAuthRepository',lambda database:auth_repo)
    def fake_service(store,vault):
        service=CloudService(store,vault,repository=services)
        def pop(cfg):
            assert vault.get(__import__('correo.store',fromlist=['secret_key']).secret_key(cfg,'pop'))==PASSWORD
            return FakePOP([('same-uidl',message('OwnerOnly' if cfg['address']==OWNER else 'GuestOnly'))])
        def outgoing(cfg):
            client=FakeSMTP();smtp.append((cfg,client));return client
        service.pop=pop;service.smtp=outgoing
        return service
    # Prove cloud startup and every route do not instantiate the local archive
    # or consult Windows credentials, even when two app objects are created.
    def forbidden(*args,**kwargs):raise AssertionError('Local fallback is forbidden in cloud mode')
    monkeypatch.setattr(web_mod,'Store',forbidden);monkeypatch.setattr(web_mod,'Secrets',forbidden)
    managers=[CloudAccounts(settings,database,objects,cipher,service_factory=fake_service) for _ in range(2)]
    CloudUploads(managers[0].owner.store).initialize()
    applications=[create_app(start_worker=False,web=WebSettings(ORIGIN),cloud=manager) for manager in managers]
    for app in applications:
        app.state.auth.probe=lambda protocol,cfg,password:(password==PASSWORD,'')
    with ExitStack() as stack:
        clients=[stack.enter_context(TestClient(app,base_url=ORIGIN,raise_server_exceptions=False)) for app in applications]
        guest=stack.enter_context(TestClient(applications[1],base_url=ORIGIN,raise_server_exceptions=False))
        yield applications,managers,clients,guest,auth_repo,services,objects,smtp


def test_cloud_session_survives_worker_change_and_no_credentials_leak(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    response=login(first);assert response.status_code==200
    second.cookies.update(first.cookies)
    assert second.get('/api/auth/me',headers=headers(second)).json()['address']==OWNER
    for path in ('/','/api/auth/me','/api/config','/api/status','/api/messages'):
        response=second.get(path,headers=headers(second))
        assert response.status_code==200 and PASSWORD not in response.text
        assert response.headers['cache-control']=='no-store, private'
    cookie=next(c for c in first.cookies.jar if c.name==COOKIE)
    stored=repo.session(applications[0].state.auth.digest(cookie.value),applications[0].state.auth.clock(),False)
    assert PASSWORD.encode() not in bytes(stored['encrypted_credential'])
    assert cookie.secure and cookie.has_nonstandard_attr('HttpOnly')
    assert managers[0] is not managers[1] and applications[0] is not applications[1]


def test_shared_login_bootstrap_consumed_and_logout_revokes_other_worker(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    csrf=token(first);pre=first.cookies.get('correo_pre')
    response=first.post('/api/auth/login',headers={'Origin':ORIGIN,'X-CSRF-Token':csrf},json={'surname':'perez','lu':'123456','password':PASSWORD})
    assert response.status_code==200
    second.cookies.update(first.cookies)
    assert not applications[1].state.auth.login_csrf(pre,csrf)
    assert second.post('/api/auth/logout',headers=headers(second)).status_code==200
    assert first.get('/api/messages',headers={'Origin':ORIGIN,'X-CSRF-Token':csrf}).status_code==401


def test_download_search_originals_and_backup_remain_tenant_isolated(apps):
    applications,managers,(owner,other_worker),guest,repo,services,objects,smtp=apps
    assert login(owner).status_code==200 and login(guest,True).status_code==200
    oh,gh=headers(owner),headers(guest)
    assert owner.post('/api/sync',headers=oh).status_code==200
    assert guest.post('/api/sync',headers=gh).status_code==200
    other_worker.cookies.update(owner.cookies)
    assert other_worker.post('/api/sync',headers=headers(other_worker)).status_code==200
    owner_rows=owner.get('/api/messages',headers=oh).json();guest_rows=guest.get('/api/messages',headers=gh).json()
    assert len(owner_rows)==len(guest_rows)==1
    assert owner_rows[0]['subject']=='OwnerOnly' and guest_rows[0]['subject']=='GuestOnly'
    assert owner.get('/api/messages?q=GuestOnly',headers=oh).json()==[]
    ident=owner_rows[0]['id']
    for suffix in ('','/eml','/html','/attachment/0'):
        assert guest.get('/api/messages/'+ident+suffix,headers=gh).status_code==404
    assert guest.patch('/api/messages/'+ident,headers=gh,json={'starred':True}).status_code==404
    data=owner.post('/api/backup',headers=oh).content
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        originals=[z.read(name) for name in z.namelist() if name.endswith('.eml')]
    assert len(originals)==1 and b'OwnerOnly' in originals[0] and b'GuestOnly' not in originals[0]
    assert all(PASSWORD.encode() not in value and b'OwnerOnly' not in value for value in objects.values.values())


def test_ports_persist_across_workers_with_credentials_and_fixed_servers(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    assert login(first).status_code==200
    h=headers(first);cfg=first.get('/api/config',headers=h).json()['config']
    response=first.put('/api/config',headers=h,json={**cfg,'smtp_port':1587})
    assert response.status_code==200
    second.cookies.update(first.cookies);sh=headers(second)
    config=second.get('/api/config',headers=sh).json()
    assert config['config']['smtp_port']==1587 and config['credentials']['smtp']
    assert second.post('/api/test/smtp',headers=sh).status_code==200
    assert smtp[-1][0]['smtp_port']==1587 and smtp[-1][0]['address']==OWNER
    assert second.put('/api/config',headers=sh,json={**cfg,'smtp_host':'evil.example.test'}).status_code==400
    assert second.put('/api/credentials/smtp',headers=sh,json={'password':'forbidden'}).status_code==403


def test_draft_cannot_send_or_edit_while_other_worker_has_mail_lock(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    assert login(first).status_code==200;h=headers(first)
    draft=first.post('/api/drafts',headers=h,json={'to':'dest@example.test','subject':'Ficticio','body':'Ficticio'}).json()
    second.cookies.update(first.cookies);sh=headers(second)
    operation=managers[0].existing(OWNER,password=PASSWORD).service.operation
    assert operation.acquire(False)
    try:
        assert second.put('/api/drafts/'+draft['id'],headers=sh,json={'body':'overlap'}).status_code==400
        assert second.post('/api/drafts/'+draft['id']+'/send',headers=sh).status_code==400
        assert not smtp
    finally:operation.release()
    accepted=second.post('/api/drafts/'+draft['id']+'/send',headers=sh).json()
    assert accepted['state']=='accepted'
    assert first.post('/api/drafts/'+draft['id']+'/send',headers=h).status_code==400
    assert len(smtp)==1


def test_attachment_edit_reads_latest_draft_inside_shared_operation(apps,monkeypatch):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    assert login(first).status_code==200;h=headers(first)
    draft=first.post('/api/drafts',headers=h,json={'to':'dest@example.test','subject':'Ficticio','body':'Old body'}).json()
    target=managers[0]._store(OWNER);original_operation=services.operation;changed=[False]
    def operation(tenant,callback=None):
        def acquired():
            if callback:callback()
            if tenant==target.tenant and not changed[0]:
                changed[0]=True
                latest=target.info(draft['id']);latest['draft']['body']='Newer body saved before attachment lock'
                target.save(build_message(target.config(),latest['draft'],[]),**latest)
        return original_operation(tenant,acquired)
    monkeypatch.setattr(services,'operation',operation)
    response=first.post('/api/drafts/'+draft['id']+'/attachments',headers=h,files=[('files',('fixture.txt',b'fake','text/plain'))])
    assert response.status_code==200
    result=first.get('/api/messages/'+draft['id'],headers=h).json()
    assert result['info']['draft']['body']=='Newer body saved before attachment lock'
    assert result['attachments'][0]['name']=='fixture.txt'


def test_chunk_upload_cross_worker_tenant_checks_and_idempotent_completion(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    assert login(first).status_code==200 and login(guest,True).status_code==200
    h,gh=headers(first),headers(guest)
    draft=first.post('/api/drafts',headers=h,json={'to':'dest@example.test','subject':'Chunks','body':'Preserved body'}).json()
    payload=b'X'*CHUNK_SIZE+b'last chunk'
    started=first.post('/api/drafts/'+draft['id']+'/uploads',headers=h,json={'name':'../fixture.bin','size':len(payload)})
    assert started.status_code==200
    upload=started.json();second.cookies.update(first.cookies);sh=headers(second)
    path='/api/drafts/'+draft['id']+'/uploads/'+upload['id']
    assert guest.put(path+'/0',headers=gh,content=payload[:CHUNK_SIZE]).status_code==404
    assert second.put(path+'/0',headers=sh,content=payload[:CHUNK_SIZE]).status_code==200
    assert first.put(path+'/0',headers=h,content=payload[:CHUNK_SIZE]).status_code==200
    assert second.put(path+'/1',headers=sh,content=payload[CHUNK_SIZE:]).status_code==200
    assert first.post(path+'/complete',headers=h).status_code==200
    assert second.post(path+'/complete',headers=sh).status_code==200
    result=first.get('/api/messages/'+draft['id'],headers=h).json()
    assert len(result['attachments'])==1 and result['attachments'][0]['size']==len(payload)
    assert result['info']['draft']['body']=='Preserved body'
    response=second.get('/api/messages/'+draft['id']+'/attachment/0',headers=sh)
    assert response.content==payload and 'content-length' not in response.headers
    assert all(PASSWORD.encode() not in value for value in objects.values.values())


def test_automatic_sync_and_poll_do_not_extend_idle_session(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    clock=[1000.0]
    for app in applications:app.state.auth.clock=lambda:clock[0]
    assert login(first).status_code==200;h=headers(first)
    cookie=first.cookies.get(COOKIE);digest=applications[0].state.auth.digest(cookie)
    clock[0]+=1700
    assert first.post('/api/sync?automatic=true',headers=h).status_code==200
    assert first.get('/api/status',headers=h).status_code==200
    assert first.get('/api/auth/me',headers=h).status_code==200
    stored=repo.session(digest,clock[0],False)
    assert stored['seen']==1000.0
    clock[0]+=100
    assert first.get('/api/status',headers=h).status_code==401


def test_large_original_download_is_streamed_and_keeps_private_headers(apps):
    applications,managers,(first,second),guest,repo,services,objects,smtp=apps
    assert login(first).status_code==200;h=headers(first)
    original=message('Large original')+b'\r\n'+bytes(range(256))*20000
    saved=managers[0]._store(OWNER).save(original)
    response=first.get('/api/messages/'+saved['id']+'/eml',headers=h)
    assert response.status_code==200 and response.content==original
    assert len(response.content)>4.5*1024*1024 and 'content-length' not in response.headers
    assert response.headers['cache-control']=='no-store, private'
    assert PASSWORD.encode() not in first.get('/api/status',headers=h).content
    backup=first.post('/api/backup',headers=h)
    assert backup.status_code==200 and 'content-length' not in backup.headers
    assert PASSWORD.encode() not in backup.content


def test_config_missing_provider_values_is_rejected_before_network():
    with pytest.raises(ValueError):CloudSettings.from_env({})
    env={'CORREO_ORIGIN':ORIGIN,'CORREO_ALLOWED_ACCOUNTS':OWNER+','+GUEST,'DATABASE_URL':'postgresql://user:fake@db.example.test/mail?sslmode=require','S3_ENDPOINT_URL':'https://objects.example.test','S3_BUCKET':'private','S3_ACCESS_KEY_ID':'fake','S3_SECRET_ACCESS_KEY':'fake','CORREO_ENCRYPTION_KEY':base64.urlsafe_b64encode(b'I'*32).decode()}
    assert CloudSettings.from_env(env).addresses==tuple(sorted((OWNER,GUEST)))
    for changed in ({'CORREO_ALLOWED_ACCOUNTS':OWNER},{'CORREO_ORIGIN':'http://127.0.0.1:8765'},{'S3_ENDPOINT_URL':'http://objects.example.test'},{'DATABASE_URL':'postgresql://user:fake@db.example.test/mail?sslmode=disable'}):
        with pytest.raises(ValueError):CloudSettings.from_env({**env,**changed})


@pytest.mark.parametrize('provider_error',(False,True))
def test_storage_failure_logs_no_secret_or_message_content(apps,monkeypatch,caplog,provider_error):
    applications,managers,(owner,other_worker),guest,repo,services,objects,smtp=apps
    assert login(owner).status_code==200
    saved=managers[0]._store(OWNER).save(message('Synthetic'))
    def fail(key):
        if provider_error:
            from botocore.exceptions import ClientError
            raise ClientError({'Error':{'Code':'InvalidArgument','Message':'PRIVATE-BODY-AND-CREDENTIAL'}},'GetObject')
        raise RuntimeError('PRIVATE-BODY-AND-CREDENTIAL')
    monkeypatch.setattr(objects,'get',fail)
    response=owner.get('/api/messages/'+saved['id'],headers=headers(owner))
    assert response.status_code==400
    assert 'PRIVATE-BODY-AND-CREDENTIAL' not in response.text+caplog.text
    assert 'request_failed type='+('ClientError' if provider_error else 'RuntimeError') in caplog.text
    if provider_error:
        assert 'nube' in response.json()['detail'] and 'disco' not in response.json()['detail']


def test_unconfigured_deployment_exposes_no_login_or_local_fallback(monkeypatch,caplog):
    import correo.cloud as mod
    monkeypatch.setattr(mod,'create_cloud_app',lambda:(_ for _ in ()).throw(ValueError('PRIVATE-CONFIG-DETAIL')))
    with TestClient(deployment_app(),base_url=ORIGIN) as client:
        response=client.get('/')
        assert response.status_code==503 and 'login-form' not in response.text and 'PRIVATE-CONFIG-DETAIL' not in response.text
        assert client.get('/api/messages').status_code==503
    assert 'cloud_startup_failed type=ValueError' in caplog.text
    assert 'PRIVATE-CONFIG-DETAIL' not in caplog.text
