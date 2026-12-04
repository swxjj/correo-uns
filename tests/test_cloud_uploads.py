"""Encrypted chunk persistence uses local SQL/fake objects, never real mail."""
import json
import pytest

from correo.cloud_uploads import CloudUploads,UploadAlreadyComplete,CHUNK_SIZE,MAX_ATTACHMENT_BYTES
from correo.mime import build_message
from correo.service import UserError
from test_cloud_store import cloud,SQLConnection


def draft(store):
    value={'to':'fixture@example.test','cc':'','bcc':'','subject':'Fixture','body':'Solo pruebas'}
    return store.save(build_message(store.config(),value,[]),folder='drafts',draft=value)['id']


@pytest.fixture
def uploads(cloud):
    make,objects,database,cipher=cloud
    store=make();clock=[1000.0];manager=CloudUploads(store,clock=lambda:clock[0]);manager.initialize()
    return manager,draft(store),clock,make


def test_chunks_survive_new_instance_and_repeated_puts(uploads):
    manager,ident,clock,make=uploads
    raw=b'A'*CHUNK_SIZE+b'END'
    opened=manager.begin(ident,'../archivo.txt',len(raw));uid=opened['id']
    assert opened['chunks']==2 and opened['chunk_size']==CHUNK_SIZE
    assert manager.put(ident,uid,0,raw[:CHUNK_SIZE])['received']==CHUNK_SIZE
    restarted=CloudUploads(make(),clock=lambda:clock[0])
    assert restarted.put(ident,uid,0,raw[:CHUNK_SIZE])['received']==CHUNK_SIZE
    assert restarted.put(ident,uid,1,b'END')['received']==len(raw)
    assert restarted.finish(ident,uid)==('_archivo.txt',raw)
    assert len(manager.objects.values)==3  # Original draft and two encrypted chunks.


def test_order_size_and_mismatching_retry_are_rejected(uploads):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'fixture.bin',CHUNK_SIZE+1)['id']
    with pytest.raises(UserError):manager.put(ident,uid,1,b'Z')
    with pytest.raises(UserError):manager.put(ident,uid,0,b'short')
    manager.put(ident,uid,0,b'A'*CHUNK_SIZE)
    with pytest.raises(UserError):manager.put(ident,uid,0,b'B'*CHUNK_SIZE)
    with pytest.raises(UserError):manager.finish(ident,uid)
    with pytest.raises(UserError):manager.put(ident,uid,1,b'ZZ')
    with pytest.raises(ValueError):manager.put(ident,uid,-1,b'')


def test_account_and_draft_binding_prevents_access(uploads):
    manager,ident,clock,make=uploads
    uid=manager.begin(ident,'private.txt',3)['id'];manager.put(ident,uid,0,b'ABC')
    other_draft=draft(manager.store)
    with pytest.raises(FileNotFoundError):manager.finish(other_draft,uid)
    other_store=make('gomez.234567@alu.uns.edu.ar');other_ident=draft(other_store)
    other=CloudUploads(other_store,clock=lambda:clock[0])
    with pytest.raises(FileNotFoundError):other.finish(other_ident,uid)
    with pytest.raises(FileNotFoundError):other.put(other_ident,uid,0,b'ABC')


def test_payloads_names_and_chunks_are_not_plaintext(uploads):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'PRIVATE-NAME.txt',len(b'PRIVATE-CONTENT'))['id']
    manager.put(ident,uid,0,b'PRIVATE-CONTENT')
    with manager.database.transaction() as db:
        payload=db.execute('SELECT payload FROM correo_uploads WHERE tenant=%s AND id=%s',(manager.tenant,uid)).fetchone()[0]
        chunk=db.execute('SELECT payload,object_key FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s',(manager.tenant,uid)).fetchone()
    assert b'PRIVATE-NAME' not in payload and b'PRIVATE-CONTENT' not in chunk[0]
    assert b'PRIVATE-CONTENT' not in manager.objects.get(chunk[1])


def test_expiry_rejects_put_and_finish(uploads):
    manager,ident,clock,_=uploads
    uid=manager.begin(ident,'fixture.txt',1)['id'];manager.put(ident,uid,0,b'Z')
    clock[0]+=1801
    with pytest.raises(UserError,match='venció'):manager.finish(ident,uid)
    with pytest.raises(UserError,match='venció'):manager.put(ident,uid,0,b'Z')


def test_tampering_is_rejected_before_attachment_commit(uploads):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'fixture.txt',3)['id'];manager.put(ident,uid,0,b'ABC')
    with manager.database.transaction() as db:
        key=db.execute('SELECT object_key FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s',(manager.tenant,uid)).fetchone()[0]
    value=manager.objects.values[key];manager.objects.values[key]=value[:-1]+bytes([value[-1]^1])
    with pytest.raises(ValueError):manager.finish(ident,uid)


def test_save_complete_interruption_cannot_duplicate_attachment(uploads):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'fixture.txt',3)['id'];manager.put(ident,uid,0,b'ABC')
    name,data=manager.finish(ident,uid)
    with pytest.raises(UserError):manager.complete(ident,uid)
    info=manager.store.info(ident)
    raw=build_message(manager.store.config(),info['draft'],[(name,data)])
    manager.store.save(raw,**{**info,'cloud_upload_ids':[uid]})
    # Simulate a crash before complete(). The marker is in the draft commit.
    with pytest.raises(UploadAlreadyComplete):manager.finish(ident,uid)
    manager.complete(ident,uid);manager.complete(ident,uid)
    with pytest.raises(UploadAlreadyComplete):manager.put(ident,uid,0,b'ABC')


def test_size_reservations_and_active_upload_limit(uploads):
    manager,ident,_,_=uploads
    with pytest.raises(UserError):manager.begin(ident,'huge.bin',MAX_ATTACHMENT_BYTES+1)
    with pytest.raises(UserError):manager.begin(ident,'bad.bin',True)
    with pytest.raises(UserError):manager.begin(ident,'bad.bin',-1)
    uid=manager.begin(ident,'reserved.bin',MAX_ATTACHMENT_BYTES)['id']
    with pytest.raises(UserError):manager.begin(ident,'over.bin',1)
    manager.cancel(ident,uid)
    for i in range(4):manager.begin(ident,str(i),0)
    with pytest.raises(UserError,match='cuatro'):manager.begin(ident,'extra',0)


def test_zero_byte_attachment_needs_no_chunks(uploads):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'empty.txt',0)['id']
    assert manager.finish(ident,uid)==('empty.txt',b'')
    with pytest.raises(UserError):manager.put(ident,uid,0,b'')


def test_chunk_upload_failure_leaves_no_committed_piece(uploads):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'fixture.txt',3)['id'];manager.objects.fail=True
    with pytest.raises(OSError):manager.put(ident,uid,0,b'ABC')
    manager.objects.fail=False
    with pytest.raises(UserError):manager.finish(ident,uid)
    manager.put(ident,uid,0,b'ABC')
    assert manager.finish(ident,uid)==('fixture.txt',b'ABC')


def test_database_interruption_after_object_upload_retries_without_corruption(uploads,monkeypatch):
    manager,ident,_,_=uploads
    uid=manager.begin(ident,'fixture.txt',3)['id']
    original=SQLConnection.execute
    def fail(conn,sql,args=()):
        if sql.startswith('INSERT INTO correo_upload_chunks'):raise OSError('simulated transaction failure')
        return original(conn,sql,args)
    monkeypatch.setattr(SQLConnection,'execute',fail)
    with pytest.raises(OSError):manager.put(ident,uid,0,b'ABC')
    monkeypatch.setattr(SQLConnection,'execute',original)
    manager.put(ident,uid,0,b'ABC')
    assert manager.finish(ident,uid)==('fixture.txt',b'ABC')
