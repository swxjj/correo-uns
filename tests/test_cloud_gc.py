"""Administrative cleanup runs only against fake S3 and local SQL in tests."""
from datetime import datetime,timezone
import hashlib
from types import SimpleNamespace
import pytest

from correo.cloud_service import LostOperation
from correo.cloud_uploads import CloudUploads
from correo.mime import build_message
from tools.cloud_gc import collect_garbage
from test_cloud_store import cloud,message

NOW=2000000000
ADDRESSES=('perez.123456@alu.uns.edu.ar','gomez.234567@alu.uns.edu.ar')


class FakeLock:
    def __init__(self,owner,tenant):self.owner,self.tenant,self.held,self.lost=owner,tenant,False,False
    def acquire(self,blocking=False):
        assert not blocking
        if self.owner.busy:return False
        self.held=True;self.owner.active=self;return True
    def assert_held(self):
        if not self.held or self.lost:raise LostOperation()
    def release(self):self.held=False;self.owner.active=None


class Locks:
    def __init__(self):self.active=None;self.busy=False
    def __call__(self,database,tenant):return FakeLock(self,tenant)


class FakeS3:
    def __init__(self,objects,locks):
        self.objects,self.locks=objects,locks
        self.times={};self.deleted=[];self.rogue=[];self.lose_after_listing=False
    def list_objects_v2(self,**kwargs):
        self.locks.active.assert_held()
        values=[]
        for key,data in self.objects.values.items():
            if key.startswith(kwargs['Prefix']):
                values.append({'Key':key,'Size':len(data),'LastModified':datetime.fromtimestamp(self.times.get(key,NOW-2*86400),timezone.utc)})
        values+=self.rogue
        if self.lose_after_listing:self.locks.active.lost=True
        return {'Contents':values,'IsTruncated':False}
    def delete_object(self,**kwargs):
        self.locks.active.assert_held()
        self.deleted.append(kwargs['Key']);self.objects.values.pop(kwargs['Key'],None)
        return {}


@pytest.fixture
def resources(cloud):
    make,objects,database,cipher=cloud
    store=make();CloudUploads(store).initialize()
    locks=Locks();client=FakeS3(objects,locks);objects.client=client;objects.bucket='fake-private-bucket'
    value=SimpleNamespace(settings=SimpleNamespace(addresses=ADDRESSES),database=database,objects=objects,cipher=cipher)
    return value,make,locks,client


def test_dry_run_is_pure_and_only_targets_old_unreferenced_canonical_keys(resources):
    value,make,locks,client=resources;store=make()
    first=store.save(message('Draft one'),folder='drafts',draft={'body':'one'})
    first_key=next(iter(value.objects.values))
    store.save(message('Draft two'),id=first['id'],folder='drafts',draft={'body':'two'})
    live_key=next(key for key in value.objects.values if key!=first_key)
    recent=store.tenant+'/messages/'+'a'*32+'/'+'b'*32
    malformed=store.tenant+'/messages/invalid/path'
    value.objects.values[recent]=b'new';value.objects.values[malformed]=b'never-delete'
    client.times[recent]=NOW-600
    foreign='f'*64+'/messages/'+'a'*32+'/'+'c'*32
    client.rogue=[{'Key':foreign,'Size':10,'LastModified':datetime.fromtimestamp(NOW-2*86400,timezone.utc)}]
    before=dict(value.objects.values)
    result=collect_garbage(value,now=NOW,lock_factory=locks)
    assert result['mode']=='dry-run' and result['candidates']==1 and result['deleted']==0
    assert value.objects.values==before and not client.deleted
    assert first_key in value.objects.values and live_key in value.objects.values
    assert all(not isinstance(v,str) or ('messages/' not in v and '@' not in v) for v in result.values())
    applied=collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    assert applied['deleted']==1 and client.deleted==[first_key]
    assert live_key in value.objects.values and recent in value.objects.values and malformed in value.objects.values


def draft(store):
    data={'to':'fixture@example.test','cc':'','bcc':'','subject':'Ficticio','body':'Prueba'}
    return store.save(build_message(store.config(),data,[]),folder='drafts',draft=data)['id']


def test_expired_chunks_are_removed_after_grace_live_chunks_preserved(resources):
    value,make,locks,client=resources;store=make();ident=draft(store)
    expired=CloudUploads(store,clock=lambda:NOW-26*3600)
    uid=expired.begin(ident,'expired.txt',3)['id'];expired.put(ident,uid,0,b'OLD')
    live=CloudUploads(store,clock=lambda:NOW)
    live_uid=live.begin(ident,'live.txt',3)['id'];live.put(ident,live_uid,0,b'NEW')
    with value.database.transaction() as db:
        expired_key=db.execute('SELECT object_key FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s',(store.tenant,uid)).fetchone()[0]
        live_key=db.execute('SELECT object_key FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s',(store.tenant,live_uid)).fetchone()[0]
    dry=collect_garbage(value,now=NOW,lock_factory=locks)
    assert dry['expired_uploads']==1 and dry['candidates']==1
    with value.database.transaction() as db:
        assert db.execute('SELECT count(*) FROM correo_uploads').fetchone()[0]==2
    applied=collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    assert applied['expired_uploads_removed']==1 and applied['deleted']==1
    assert expired_key not in value.objects.values and live_key in value.objects.values
    with value.database.transaction() as db:
        assert db.execute('SELECT count(*) FROM correo_uploads').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM correo_upload_chunks').fetchone()[0]==1


def test_recent_expired_chunk_objects_keep_24_hour_grace(resources):
    value,make,locks,client=resources;store=make();ident=draft(store)
    expired=CloudUploads(store,clock=lambda:NOW-26*3600)
    uid=expired.begin(ident,'expired.txt',1)['id'];expired.put(ident,uid,0,b'X')
    key=next(key for key in value.objects.values if '/uploads/' in key);client.times[key]=NOW-10
    result=collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    assert result['expired_uploads_removed']==1 and result['deleted']==0
    assert key in value.objects.values
    assert collect_garbage(value,apply=True,now=NOW+86401,lock_factory=locks)['deleted']==1


def test_inconsistent_expiry_metadata_is_never_cleaned(resources):
    value,make,locks,client=resources;store=make();ident=draft(store)
    manager=CloudUploads(store,clock=lambda:NOW)
    uid=manager.begin(ident,'protected.txt',1)['id'];manager.put(ident,uid,0,b'X')
    with value.database.transaction() as db:
        db.execute('UPDATE correo_uploads SET expires_at=%s WHERE tenant=%s AND id=%s',(NOW-2*86400,store.tenant,uid))
    result=collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    assert result['expired_uploads_removed']==0 and result['deleted']==0


def test_lock_contention_and_lost_lock_cannot_delete(resources):
    value,make,locks,client=resources;store=make()
    key=store.tenant+'/messages/'+'a'*32+'/'+'b'*32;value.objects.values[key]=b'orphan'
    locks.busy=True
    with pytest.raises(Exception):collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    locks.busy=False;client.lose_after_listing=True
    with pytest.raises(LostOperation):collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    assert key in value.objects.values and not client.deleted and locks.active is None


def test_grace_cannot_be_reduced(resources):
    value,make,locks,client=resources
    with pytest.raises(ValueError):collect_garbage(value,apply=True,now=NOW,grace_seconds=0,lock_factory=locks)


def test_invalid_pagination_aborts_before_any_deletions(resources):
    value,make,locks,client=resources;store=make()
    key=store.tenant+'/messages/'+'a'*32+'/'+'b'*32;value.objects.values[key]=b'orphan'
    original=client.list_objects_v2
    def broken(**kwargs):return {**original(**kwargs),'IsTruncated':True}
    client.list_objects_v2=broken
    with pytest.raises(Exception):collect_garbage(value,apply=True,now=NOW,lock_factory=locks)
    assert key in value.objects.values and not client.deleted
