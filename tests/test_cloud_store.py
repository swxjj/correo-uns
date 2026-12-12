"""Cloud persistence contracts use local SQL and memory objects; never real accounts."""
import base64
from contextlib import contextmanager
from email.message import EmailMessage
import io
import sqlite3
import threading
import zipfile

import pytest

from correo.cloud_crypto import CloudCipher
from correo.cloud_store import CloudDatabase,CloudStore,S3Objects
from correo.store import Store,account


class SQLConnection:
    def __init__(self,path):self.conn=sqlite3.connect(path,timeout=5)
    @contextmanager
    def transaction(self):
        with self.conn:yield self
    def execute(self,sql,args=()):
        if sql.startswith(('SET TRANSACTION','SET LOCAL statement_timeout')):return None
        sql=sql.replace('%s','?').replace(' FOR UPDATE','').replace(' FOR SHARE','')
        return self.conn.execute(sql,args)
    def close(self):self.conn.close()


def test_connection_uses_transaction_timeout_without_pooler_startup_options(monkeypatch):
    import psycopg
    calls=[]
    class Connection:
        @contextmanager
        def transaction(self):
            calls.append('begin');yield self
        def execute(self,sql):calls.append(sql)
        def close(self):calls.append('close')
    def connect(url,**kwargs):
        assert 'options' not in kwargs
        assert kwargs['sslmode']=='verify-full'
        assert kwargs['sslrootcert']
        return Connection()
    monkeypatch.setattr(psycopg,'connect',connect)
    with CloudDatabase('postgresql://synthetic').transaction() as conn:
        conn.execute('SELECT 1')
    assert calls==['begin','SET LOCAL statement_timeout = 15000','SELECT 1','close']


class Objects:
    def __init__(self):self.values={};self.fail=False
    def put(self,key,value):
        if self.fail:raise OSError('simulated upload interruption')
        assert key not in self.values
        self.values[key]=value
    def get(self,key):return self.values[key]


@pytest.fixture
def cloud(tmp_path):
    database=CloudDatabase('fake',connect=lambda:SQLConnection(tmp_path/'fake-cloud.sqlite'))
    database.initialize()
    objects=Objects();cipher=CloudCipher(base64.urlsafe_b64encode(b'F'*32))
    def make(address='perez.123456@alu.uns.edu.ar'):
        return CloudStore(database,objects,cipher,address,defaults={'smtp_port':587},root=tmp_path/address.split('@')[0])
    return make,objects,database,cipher


def message(subject='Inscripción',body='Álvaro, evaluación el miércoles.'):
    m=EmailMessage();m['From']='Cátedra <materia@example.test>';m['To']='fixture@example.test';m['Subject']=subject;m.set_content(body)
    m.add_attachment(b'FAKE-ATTACHMENT',maintype='application',subtype='octet-stream',filename='programa.txt')
    return m.as_bytes()


def test_cloud_cipher_authenticates_tenant_context_and_tampering():
    cipher=CloudCipher(base64.urlsafe_b64encode(b'F'*32));value=cipher.encrypt(b'private','tenant-a')
    assert b'private' not in value and cipher.decrypt(value,'tenant-a')==b'private'
    with pytest.raises(ValueError):cipher.decrypt(value,'tenant-b')
    with pytest.raises(ValueError):cipher.decrypt(value[:-1]+bytes([value[-1]^1]),'tenant-a')
    with pytest.raises(ValueError):cipher.decrypt(b'private','tenant-a')
    with pytest.raises(ValueError):CloudCipher('not-a-key')


def test_originals_index_and_configuration_are_encrypted(cloud):
    make,objects,database,cipher=cloud;s=make();raw=message();cfg=s.config();cfg['display_name']='Private name';s.save_config(cfg)
    info=s.save(raw,account='acct',uidl='uidl-private')
    assert s.raw(info['id'])==raw
    assert s.config()['display_name']=='Private name'
    assert objects.values and all(raw not in value for value in objects.values.values())
    with database.transaction() as conn:
        stored=conn.execute('SELECT payload FROM correo_messages WHERE tenant=%s',(s.tenant,)).fetchone()[0]
        config=conn.execute('SELECT payload FROM correo_configs WHERE tenant=%s',(s.tenant,)).fetchone()[0]
    assert b'Private name' not in config and b'Inscripci' not in stored and b'uidl-private' not in stored
    assert s.known('acct')=={'uidl-private'}


def test_tenant_isolation_with_same_ids_and_uidls(cloud):
    make,objects,database,cipher=cloud;a=make();b=make('gomez.234567@alu.uns.edu.ar');ident='a'*32
    a.save(message('OwnerOnly'),id=ident,account='same-account',uidl='same-uidl')
    assert b.listing('inbox')==[] and b.known('same-account')==set()
    with pytest.raises(FileNotFoundError):b.raw(ident)
    with pytest.raises(FileNotFoundError):b.update(ident,starred=True)
    b.save(message('GuestOnly'),id=ident,account='same-account',uidl='same-uidl')
    assert a.listing('inbox')[0]['subject']=='OwnerOnly'
    assert b.listing('inbox')[0]['subject']=='GuestOnly'
    assert a.listing('inbox','guestonly')==[]
    assert b.listing('inbox','álVARO')
    with pytest.raises(ValueError):b.save_config({**b.config(),'address':a.address})


def test_uidl_repeated_keeps_flags_and_restarts_without_duplicate(cloud):
    make,objects,database,cipher=cloud;s=make();raw=message();info=s.save(raw,account='acct',uidl='stable')
    s.update(info['id'],unread=False,starred=True,archived=True)
    restarted=make();again=restarted.save(raw,id='b'*32,account='acct',uidl='stable')
    assert again['id']==info['id'] and again['starred'] and again['archived'] and not again['unread']
    assert len(objects.values)==1 and len(restarted.listing('archive'))==1


def test_upload_failure_does_not_commit_uidl(cloud):
    make,objects,database,cipher=cloud;s=make();objects.fail=True
    with pytest.raises(OSError):s.save(message(),account='acct',uidl='interrupted')
    assert s.known('acct')==set() and s.listing('inbox')==[]
    objects.fail=False;s.save(message(),account='acct',uidl='interrupted')
    assert len(s.listing('inbox'))==1


def test_database_failure_after_upload_is_recoverable(cloud,monkeypatch):
    make,objects,database,cipher=cloud;s=make();original=SQLConnection.execute;failed=[False]
    def interrupt(conn,sql,args=()):
        if sql.startswith('INSERT INTO correo_messages') and not failed[0]:
            failed[0]=True;raise OSError('simulated metadata transaction interruption')
        return original(conn,sql,args)
    monkeypatch.setattr(SQLConnection,'execute',interrupt)
    with pytest.raises(OSError):s.save(message(),account='acct',uidl='interrupted')
    assert len(objects.values)==1 and not s.known('acct')
    info=s.save(message(),account='acct',uidl='interrupted')
    assert s.raw(info['id']).startswith(b'From:') and len(s.listing('inbox'))==1
    # Unreferenced encrypted uploads are harmless and never treated as completed.
    assert len(objects.values)==2


def test_draft_versions_are_immutable_and_keep_created_flags(cloud):
    make,objects,database,cipher=cloud;s=make();info=s.save(message('Draft one'),folder='drafts',unread=False,draft={'body':'one'})
    old_keys=set(objects.values)
    again=s.save(message('Draft two'),id=info['id'],folder='drafts',draft={'body':'two'})
    assert again['created']==info['created'] and not again['unread']
    assert len(objects.values)==2 and old_keys<=objects.values.keys()
    assert s.listing('drafts')[0]['subject']=='Draft two'


def test_constructor_does_not_reclassify_active_send(cloud):
    make,objects,database,cipher=cloud;s=make();info=s.save(message(),folder='outbox',state='sending')
    assert make().info(info['id'])['state']=='sending'


def test_backup_round_trip_into_local_store_and_no_other_tenant(cloud,tmp_path):
    make,objects,database,cipher=cloud;s=make();other=make('gomez.234567@alu.uns.edu.ar')
    s.save_config(s.config());raw=message('OwnerOnly');info=s.save(raw,uidl='stable',account=account(s.config()))
    s.update(info['id'],starred=True,unread=False)
    other.save(message('GuestOnly'))
    backup=s.backup()
    with zipfile.ZipFile(io.BytesIO(backup)) as archive:
        assert archive.testzip() is None
        assert archive.read('messages/'+info['id']+'.eml')==raw
        assert len([name for name in archive.namelist() if name.endswith('.eml')])==1
    local=Store(tmp_path/'restored');local.restore(backup)
    assert local.raw(info['id'])==raw and local.info(info['id'])['starred']
    assert local.listing('inbox')[0]['subject']=='OwnerOnly'


def test_swapped_object_cannot_decrypt_in_another_tenant(cloud):
    make,objects,database,cipher=cloud;a=make();b=make('gomez.234567@alu.uns.edu.ar');ident='a'*32
    a.save(message('A'),id=ident);b.save(message('B'),id=ident)
    keys=list(objects.values);objects.values[keys[1]]=objects.values[keys[0]]
    with pytest.raises(ValueError):b.raw(ident)


def test_s3_wrapper_never_uses_public_acl_and_closes_stream():
    class Client:
        def put_object(self,**kwargs):self.put=kwargs
        def get_object(self,**kwargs):self.stream=io.BytesIO(b'ciphertext');return {'Body':self.stream}
    client=Client();objects=S3Objects(client,'private-fixture')
    objects.put('tenant/key',b'ciphertext')
    assert client.put['IfNoneMatch']=='*' and 'ACL' not in client.put
    assert objects.get('tenant/key')==b'ciphertext' and client.stream.closed
