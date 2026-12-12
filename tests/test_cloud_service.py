"""No credentials, external services or real mail are used here."""
import copy
import threading
import pytest

from correo.cloud_service import CloudService, LostOperation, PostgresOperationLock
from correo.mime import build_message
from correo.service import UserError
from conftest import FakePOP,FakeSMTP


class MemoryOperation:
    def __init__(self,lock,callback):self.lock,self.callback,self.held,self.lost=lock,callback,False,False
    def acquire(self,blocking=False):
        if self.held:return False
        self.held=self.lock.acquire(blocking=False)
        if self.held:self.callback()
        return self.held
    def assert_held(self):
        if not self.held or self.lost:raise LostOperation()
    def release(self):
        if self.held:self.held=False;self.lock.release()


class MemoryRepository:
    def __init__(self):self.statuses={};self.locks={}
    def load_status(self,tenant):return copy.deepcopy(self.statuses.get(tenant,{}))
    def patch_status(self,tenant,changes):self.statuses.setdefault(tenant,{}).update(copy.deepcopy(changes))
    def operation(self,tenant,callback=None):
        return MemoryOperation(self.locks.setdefault(tenant,threading.Lock()),callback or (lambda:None))


@pytest.fixture
def cloud(store,vault):
    store.tenant='synthetic-owner'
    repo=MemoryRepository()
    return CloudService(store,vault,repo),repo


def draft(store):
    d=dict(to='recipient@example.test',cc='',bcc='private@example.test',subject='Ficticio',body='Prueba',in_reply_to='',references='')
    return store.save(build_message(store.config(),d,[]),folder='drafts',draft=d)


def test_incremental_batches_finish_before_return_and_resume_without_duplicates(cloud,sample):
    service,repo=cloud;client=FakePOP([(str(i),sample) for i in range(5)])
    service.pop=lambda cfg:client;service.batch_size=2
    first=service.start_sync()
    assert first['downloaded']==2 and first['remaining']==3 and not first['running']
    assert first['last_update'] is None
    assert len(service.store.listing('inbox'))==2 and service.thread is None
    second=CloudService(service.store,service.secrets,repo,batch_size=2)
    second.pop=lambda cfg:client
    assert second.start_sync()['remaining']==1
    assert second.start_sync()['remaining']==0
    assert second.status['last_update']
    assert second.start_sync()['downloaded']==0
    assert client.downloads==5 and len(service.store.listing('inbox'))==5


def test_interrupted_download_preserves_only_committed_uidls(cloud,sample):
    service,repo=cloud;client=FakePOP([('a',sample),('b',sample)],fail_at=2)
    service.pop=lambda cfg:client
    service.start_sync()
    assert len(service.store.listing('inbox'))==1 and service.status['error']
    client.fail_at=None
    other=CloudService(service.store,service.secrets,repo);other.pop=lambda cfg:client
    other.start_sync()
    assert len(service.store.listing('inbox'))==2 and client.downloads==3


def test_two_instances_share_account_operation_lock_and_status(cloud):
    service,repo=cloud;other=CloudService(service.store,service.secrets,repo)
    assert service.operation.acquire(False)
    try:
        with pytest.raises(UserError):other.start_sync()
        service.status.update(progress='Descargando lote',downloaded=2)
        assert other.status['progress']=='Descargando lote' and other.status['downloaded']==2
    finally:service.operation.release()
    assert other.operation.acquire(False);other.operation.release()


def test_status_writes_require_live_operation_ownership(cloud):
    service,_=cloud
    with pytest.raises(LostOperation):service.status.update(running=True)
    assert service.operation.acquire(False)
    service.operation.lost=True
    with pytest.raises(LostOperation):service.status.update(progress='stale worker')
    service.operation.release()


def test_status_storage_failure_does_not_leave_operation_locked(cloud,monkeypatch):
    service,repo=cloud
    original=repo.patch_status
    monkeypatch.setattr(repo,'patch_status',lambda *args:(_ for _ in ()).throw(OSError('synthetic storage failure')))
    with pytest.raises(OSError):service.sync()
    monkeypatch.setattr(repo,'patch_status',original)
    assert service.operation.acquire(False)
    service.operation.release()


def test_missing_uidl_stops_before_retr(cloud,sample):
    service,_=cloud;client=FakePOP([('a',sample)],uidl=False);service.pop=lambda cfg:client
    service.start_sync()
    assert service.status['uidl'] is False and client.downloads==0


def test_declared_large_message_is_not_downloaded(cloud,sample):
    service,_=cloud;client=FakePOP([('a',sample)])
    client.list=lambda number:b'+OK 1 999999999'
    service.pop=lambda cfg:client
    service.start_sync()
    assert client.downloads==0 and '25 MB' in service.status['error']
    assert not service.store.listing('inbox')


@pytest.mark.parametrize('reply',(b'+OK 1 invalid',b'+OK 2 100',b'-ERR unavailable',(b'+OK',b'1 100')))
def test_invalid_list_reply_stops_before_retr(cloud,sample,reply):
    service,_=cloud;client=FakePOP([('a',sample)])
    client.list=lambda number:reply
    service.pop=lambda cfg:client
    service.start_sync()
    assert client.downloads==0 and 'tamaño' in service.status['error']
    assert not service.store.listing('inbox')


def test_start_never_creates_background_thread(cloud):
    service,_=cloud;service.start()
    assert service.thread is None


def test_diagnostic_uses_lock_and_does_not_send(cloud):
    service,_=cloud;client=FakeSMTP();service.smtp=lambda cfg:client
    assert 'No se envió' in service.diagnostic('smtp')
    assert client.calls==[('CLOSE',None)]


def test_recovery_waits_for_lock_and_blocks_old_uncertain_draft(cloud):
    service,repo=cloud;d=draft(service.store)
    attempt=service.store.save(b'Subject: fake\r\n\r\n',folder='outbox',state='sending',draft_id=d['id'])
    other=CloudService(service.store,service.secrets,repo)
    assert service.store.info(attempt['id'])['state']=='sending'
    # Constructor and status reads cannot reconcile another live worker.
    assert service.operation.lock.acquire(False)
    with pytest.raises(UserError):other.send(d['id'])
    assert service.store.info(attempt['id'])['state']=='sending'
    service.operation.lock.release()
    with pytest.raises(UserError):other.send(d['id'])
    assert service.store.info(attempt['id'])['state']=='uncertain'


def test_smtp_disconnect_is_uncertain_and_never_auto_resent(cloud):
    service,repo=cloud;d=draft(service.store);client=FakeSMTP('uncertain');service.smtp=lambda cfg:client
    result=service.send(d['id'])
    assert result['state']=='uncertain' and service.store.info(result['id'])['state']=='uncertain'
    other=CloudService(service.store,service.secrets,repo);other.smtp=lambda cfg:pytest.fail('must not reconnect')
    with pytest.raises(UserError):other.send(d['id'])
    assert [c[0] for c in client.calls].count('DATA')==1


def test_smtp_acceptance_is_archived_without_bcc_header(cloud):
    service,_=cloud;d=draft(service.store);client=FakeSMTP();service.smtp=lambda cfg:client
    result=service.send(d['id'])
    assert result['state']=='accepted'
    assert service.store.info(result['id'])['folder']=='sent'
    assert b'Bcc:' not in client.data_bytes
    assert ('RCPT','private@example.test') in client.calls


def test_failed_acceptance_persistence_stays_uncertain(cloud,monkeypatch):
    service,repo=cloud;d=draft(service.store);client=FakeSMTP();service.smtp=lambda cfg:client
    original=service.store.update
    def fail_acceptance(ident,**changes):
        if changes.get('state')=='accepted':raise OSError('simulated storage failure')
        return original(ident,**changes)
    monkeypatch.setattr(service.store,'update',fail_acceptance)
    result=service.send(d['id'])
    assert result['state']=='uncertain' and service.store.info(result['id'])['state']=='uncertain'
    with pytest.raises(UserError):service.send(d['id'])
    assert [x[0] for x in client.calls].count('DATA')==1


def test_definitive_data_rejection_allows_explicit_retry(cloud):
    service,_=cloud;d=draft(service.store);client=FakeSMTP('data_rejected');service.smtp=lambda cfg:client
    with pytest.raises(UserError):service.send(d['id'])
    assert service.store.listing('outbox')[0]['state']=='failed'
    client.outcome='accepted'
    assert service.send(d['id'])['state']=='accepted'


def test_lock_loss_during_smtp_data_never_records_failed_or_retries(cloud):
    service,repo=cloud;d=draft(service.store);client=FakeSMTP()
    original=client.data
    def lost(raw):
        result=original(raw);service.operation.lost=True;return result
    client.data=lost;service.smtp=lambda cfg:client
    result=service.send(d['id'])
    assert result['state']=='uncertain' and service.store.info(result['id'])['state']=='sending'
    other=CloudService(service.store,service.secrets,repo)
    with pytest.raises(UserError):other.send(d['id'])
    assert service.store.info(result['id'])['state']=='uncertain'


def test_postgres_lock_uses_pinned_transaction_and_closes_on_contention():
    class Cursor:
        def __init__(self,value):self.value=value
        def fetchone(self):return (self.value,)
    class DB:
        def __init__(self):self.queries=[];self.exits=0;self.ok=True
        def execute(self,sql,args=None):self.queries.append(sql);return Cursor(self.ok)
        def transaction(self):return self
        def __enter__(self):return self
        def __exit__(self,*args):self.exits+=1
    db=DB();lock=PostgresOperationLock(db,'synthetic')
    assert lock.acquire(False) and db.exits==0
    lock.assert_held();lock.release()
    assert db.exits==1 and any('pg_try_advisory_xact_lock' in q for q in db.queries)
    db.ok=False
    assert not lock.acquire(False) and db.exits==2
