from types import SimpleNamespace
import json
import threading
import zipfile
import pytest
from correo.store import Store,account
from correo.accounts import lock_archive
from tools.cloud_migrate import archive_entries,import_archive
from tools.cloud_deployment import deployment_files
from test_cloud_store import cloud,message


def migration_target(cloud,address):
    make,*_=cloud;target=make(address)
    operation=threading.Lock()
    return target,SimpleNamespace(allowed=lambda a:a==address,existing=lambda a:SimpleNamespace(store=target,service=SimpleNamespace(operation=operation)))


def test_import_preserves_bytes_flags_uidl_and_is_idempotent(tmp_path,cloud):
    address='perez.123456@alu.uns.edu.ar'
    local=Store(tmp_path/'local');cfg={**local.config(),'address':address,'pop_user':address,'smtp_user':address,'auto':True,'unexpected_secret':'DO-NOT-COPY'};local.save_config(cfg)
    raw=message();saved=local.save(raw,account=account(cfg),uidl='stable',unread=0,starred=1,archived=1)
    target,accounts=migration_target(cloud,address)
    first=import_archive(local.root,accounts,tmp_path/'backups')
    assert first['imported']==1 and target.raw(saved['id'])==raw
    assert target.info(saved['id'])['starred'] and target.info(saved['id'])['archived'] and not target.info(saved['id'])['unread']
    assert target.known(account(cfg))=={'stable'} and not target.config()['auto']
    assert local.raw(saved['id'])==raw and local.config()==cfg
    second=import_archive(local.root,accounts,tmp_path/'backups')
    assert second['already_present']==1 and len(target.listing('archive'))==1
    with zipfile.ZipFile(first['backup']) as z:
        assert z.read('messages/'+saved['id']+'.eml')==raw
        assert 'unexpected_secret' not in json.loads(z.read('config.json'))
    restored=Store(tmp_path/'restore');restored.restore(open(first['backup'],'rb').read())
    assert restored.raw(saved['id'])==raw


def test_import_refuses_live_archive_and_other_account(tmp_path,cloud):
    address='perez.123456@alu.uns.edu.ar';local=Store(tmp_path/'local');local.save_config({**local.config(),'address':address})
    target,accounts=migration_target(cloud,address)
    handle=lock_archive(local.root)
    try:
        with pytest.raises(Exception):import_archive(local.root,accounts,tmp_path/'backups')
    finally:handle.close()
    accounts.allowed=lambda a:False
    with pytest.raises(ValueError):import_archive(local.root,accounts,tmp_path/'backups')
    assert not target.listing('inbox')


def test_import_stops_before_writing_when_remote_lock_is_lost(tmp_path,cloud):
    address='perez.123456@alu.uns.edu.ar';local=Store(tmp_path/'local')
    local.save_config({**local.config(),'address':address})
    local.save(message('Local'))
    target,accounts=migration_target(cloud,address)
    item=accounts.existing(address);released=[]
    def lost():raise RuntimeError('synthetic lost transaction lock')
    item.service.operation=SimpleNamespace(acquire=lambda **kwargs:True,assert_held=lost,release=lambda:released.append(True))
    accounts.existing=lambda address:item
    with pytest.raises(RuntimeError):import_archive(local.root,accounts,tmp_path/'backups')
    assert released==[True] and not target.listing('inbox')


def test_migration_does_not_overwrite_remote_original(tmp_path,cloud):
    address='perez.123456@alu.uns.edu.ar';local=Store(tmp_path/'local');local.save_config({**local.config(),'address':address})
    original=local.save(message('Local'),id='a'*32)
    target,accounts=migration_target(cloud,address);remote=message('Remote');target.save(remote,id=original['id'])
    with pytest.raises(ValueError):import_archive(local.root,accounts,tmp_path/'backups')
    assert target.raw(original['id'])==remote


def test_cloud_manifest_is_source_only_and_has_no_probe_or_private_files():
    files=deployment_files();names={f['file'] for f in files}
    assert 'app.py' in names and 'correo/cloud.py' in names and 'correo/static/reader.css' in names
    assert not any(n.endswith(('.eml','.sqlite3','.env','.zip')) or 'output/' in n or 'probe' in n for n in names)
    assert 'psycopg' in next(f['data'] for f in files if f['file']=='requirements.txt')
    config=json.loads(next(f['data'] for f in files if f['file']=='vercel.json'))
    assert config['framework']=='fastapi' and not config.get('rewrites')
