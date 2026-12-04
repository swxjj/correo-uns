"""Opt-in genuine PostgreSQL contract tests, using a disposable loopback cluster.

Set CORREO_TEST_PG_BIN to a verified portable PostgreSQL bin directory. No
installed service, cloud account, real mail or existing database is accessed.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email.message import EmailMessage
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
import uuid

import pytest

from correo.cloud_crypto import CloudCipher
from correo.cloud_store import CloudDatabase,CloudStore


@pytest.fixture(scope='module')
def postgres_cluster(tmp_path_factory):
    supplied=os.environ.get('CORREO_TEST_PG_BIN')
    if not supplied:pytest.skip('Opt-in: provide a verified portable PostgreSQL bin directory.')
    psycopg=pytest.importorskip('psycopg')
    binaries=Path(supplied).resolve()
    suffix='.exe' if os.name=='nt' else ''
    initdb=binaries/('initdb'+suffix);pg_ctl=binaries/('pg_ctl'+suffix)
    if not initdb.is_file() or not pg_ctl.is_file():pytest.skip('Portable PostgreSQL executables unavailable.')
    root=tmp_path_factory.mktemp('correo-postgres-fixture');data=root/'cluster';log=root/'server.log'
    with socket.socket() as available:
        available.bind(('127.0.0.1',0));port=available.getsockname()[1]
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    def command(arguments):
        # PostgreSQL's Windows subprocess can inherit a PIPE handle even after
        # pg_ctl exits. A real file avoids communicate() waiting for server exit.
        output=root/('command-'+uuid.uuid4().hex+'.log')
        with output.open('wb') as stream:
            result=subprocess.run([str(x) for x in arguments],stdout=stream,stderr=subprocess.STDOUT,creationflags=flags,timeout=60)
        if result.returncode:raise RuntimeError('Disposable PostgreSQL command failed: '+output.read_text('utf-8',errors='replace')[-3000:])
    command([initdb,'-D',data,'--no-locale','--encoding=UTF8','--auth=trust','--username=correo_fixture'])
    options=f'-h 127.0.0.1 -p {port} -c max_connections=30 -c fsync=on -c ssl=off'
    command([pg_ctl,'-D',data,'-l',log,'-o',options,'-w','start'])
    # TLS is intentionally not used for this synthetic, loopback-only fixture.
    dsn=f'host=127.0.0.1 port={port} user=correo_fixture password=synthetic-loopback dbname=postgres sslmode=disable connect_timeout=5'
    try:yield psycopg,dsn
    finally:command([pg_ctl,'-D',data,'-m','immediate','-w','stop'])


@pytest.fixture
def pg_database(postgres_cluster):
    psycopg,dsn=postgres_cluster;schema='fixture_'+uuid.uuid4().hex
    with psycopg.connect(dsn) as conn:conn.execute('CREATE SCHEMA '+schema)
    database=CloudDatabase('synthetic-loopback-only',connect=lambda:psycopg.connect(dsn,options='-c statement_timeout=15000 -c search_path='+schema))
    database.initialize()
    try:yield database
    finally:
        with psycopg.connect(dsn) as conn:conn.execute('DROP SCHEMA '+schema+' CASCADE')


class MemoryObjects:
    def __init__(self):self.items={};self.lock=threading.Lock()
    def put(self,key,value):
        with self.lock:
            assert key not in self.items;self.items[key]=value
    def get(self,key):return self.items[key]


def raw(subject='Ficticio'):
    message=EmailMessage();message['From']='fixture@example.test';message['To']='fixture@example.test';message['Subject']=subject
    message.set_content('Correo completamente ficticio con tildes: evaluación.')
    return message.as_bytes()


def test_real_pg_storage_uidl_race_and_backup(pg_database,tmp_path):
    from correo.store import Store
    cipher=CloudCipher(base64.urlsafe_b64encode(b'F'*32));objects=MemoryObjects()
    address='perez.123456@alu.uns.edu.ar'
    def make():return CloudStore(pg_database,objects,cipher,address,defaults={'smtp_port':587},root=tmp_path/'scratch')
    stores=[make(),make()];barrier=threading.Barrier(2)
    def save(i):
        barrier.wait();return stores[i].save(raw(),account='test-account',uidl='same-uidl')
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(save,(0,1)))
    assert results[0]['id']==results[1]['id']
    store=make();ident=results[0]['id'];store.save_config(store.config());store.update(ident,starred=True,unread=False)
    assert len(store.listing('inbox','evaluación'))==1 and store.known('test-account')=={'same-uidl'}
    other=CloudStore(pg_database,objects,cipher,'gomez.234567@alu.uns.edu.ar',root=tmp_path/'other')
    with pytest.raises(FileNotFoundError):other.raw(ident)
    local=Store(tmp_path/'restored');local.restore(store.backup())
    assert local.raw(ident)==raw() and local.info(ident)['starred'] and not local.info(ident)['unread']


def test_real_pg_distributed_operation_locks_and_status(pg_database):
    from correo.cloud_service import PostgresServiceRepository,LostOperation
    a=PostgresServiceRepository(pg_database);a.initialize();b=PostgresServiceRepository(pg_database)
    first=a.operation('tenant-one');second=b.operation('tenant-one');other=b.operation('tenant-two')
    assert first.acquire() and not second.acquire() and other.acquire()
    try:
        a.patch_status('tenant-one',{'running':True,'downloaded':1})
        b.patch_status('tenant-one',{'downloaded':2})
        assert b.load_status('tenant-one')=={'running':True,'downloaded':2}
        assert b.load_status('tenant-two')=={}
        first.assert_held()
        first.connection.close()
        with pytest.raises(LostOperation):first.assert_held()
        assert second.acquire()
    finally:
        for lock in (first,second,other):lock.release()


def test_real_pg_auth_bootstrap_session_expiry_and_locks(pg_database):
    from correo.cloud_auth import PostgresAuthRepository
    from correo.auth import IDLE_SECONDS
    a=PostgresAuthRepository(pg_database);b=PostgresAuthRepository(pg_database);now=time.time()
    a.bootstrap('hash-one','csrf-fixture',now)
    assert b.pre_csrf('hash-one',now)=='csrf-fixture'
    a.delete_pre('hash-one');assert b.pre_csrf('hash-one',now) is None
    with a.login_guard('account-a') as acquired:
        assert acquired
        with b.login_guard('account-a') as duplicate:assert not duplicate
        with b.login_guard('account-b') as separate:assert separate
    cipher=CloudCipher(base64.urlsafe_b64encode(b'F'*32));encrypted=cipher.encrypt(b'fake-password','test')
    entry={'account':'perez.123456@alu.uns.edu.ar','csrf':'csrf-fixture','created':now,'seen':now,'smtp':True,'warning':'','encrypted_credential':encrypted}
    a.create_session('session-one',entry,None,now)
    session=b.session('session-one',now+1,False)
    assert session['smtp'] and session['account']==entry['account'] and bytes(session['encrypted_credential'])==encrypted
    assert b.session('session-one',now+IDLE_SECONDS+1,False) is None


def test_real_pg_auth_attempt_limits_are_shared_and_atomic(pg_database):
    from correo.cloud_auth import PostgresAuthRepository
    a=PostgresAuthRepository(pg_database);b=PostgresAuthRepository(pg_database);now=time.time()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda i:(a if i%2 else b).consume_attempt('same-account',now),range(12)))
    assert sum(results)==5
    assert b.consume_attempt('different-account',now)
    assert a.consume_attempt('same-account',now+301)


def test_real_pg_cloud_service_restart_preserves_uncertain_send(pg_database,tmp_path):
    from correo.cloud_service import CloudService,PostgresServiceRepository
    from correo.service import UserError
    from correo.mime import build_message
    cipher=CloudCipher(base64.urlsafe_b64encode(b'F'*32));objects=MemoryObjects()
    store=CloudStore(pg_database,objects,cipher,'perez.123456@alu.uns.edu.ar',root=tmp_path/'scratch')
    repository=PostgresServiceRepository(pg_database);repository.initialize()
    draft={'to':'fixture@example.test','cc':'','bcc':'hidden@example.test','subject':'Synthetic only','body':'Synthetic message','in_reply_to':'','references':''}
    saved=store.save(build_message(store.config(),draft,[]),folder='drafts',draft=draft)
    class Vault:
        def get(self,key):return 'fake-password'
    class SMTP:
        calls=0
        def mail(self,address):return 250,b'OK'
        def rcpt(self,address):return 250,b'OK'
        def data(self,value):
            self.calls+=1
            assert b'Bcc:' not in value
            raise ConnectionResetError('synthetic disconnection')
        def close(self):pass
    client=SMTP();first=CloudService(store,Vault(),repository);first.smtp=lambda cfg:client
    result=first.send(saved['id'])
    assert result['state']=='uncertain' and client.calls==1
    restarted=CloudService(store,Vault(),repository);restarted.smtp=lambda cfg:client
    with pytest.raises(UserError):restarted.send(saved['id'])
    assert client.calls==1 and store.info(result['id'])['state']=='uncertain'
