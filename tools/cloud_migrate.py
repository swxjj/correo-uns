"""Read-only inventory by default; explicit import preserves originals and local states."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import zipfile
from correo.accounts import lock_archive,normalize_address
from correo.store import DEFAULT


def archive_entries(root):
    root=Path(root)
    cfg=json.loads((root/'config.json').read_text('utf-8'))
    address=normalize_address(cfg['address'])
    entries=[]
    for path in sorted((root/'messages').glob('*.json')):
        ident=path.stem
        if len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident):raise ValueError('Identificador inválido en el archivo local.')
        info=json.loads(path.read_text('utf-8'))
        if info.get('id')!=ident:raise ValueError('Metadatos locales inconsistentes.')
        raw=path.with_suffix('.eml').read_bytes()
        entries.append((info,raw))
    return address,cfg,entries


def import_archive(root,accounts,backup_dir):
    # Refuse a live local archive; never copy SQLite while another app writes it.
    handle=lock_archive(root)
    try:
        address,cfg,entries=archive_entries(root)
        if not accounts.allowed(address):raise ValueError('La cuenta del archivo no está autorizada en la nube.')
        item=accounts.existing(address)
        if not item.service.operation.acquire(blocking=False):raise ValueError('Hay otra operación remota de esta cuenta en curso.')
        try:
            backup_dir=Path(backup_dir);backup_dir.mkdir(parents=True,exist_ok=True)
            digest=hashlib.sha256(address.encode()).hexdigest()[:12]
            backup=backup_dir/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+digest+'.zip')
            with zipfile.ZipFile(backup,'x',zipfile.ZIP_DEFLATED) as z:
                z.writestr('manifest.json',json.dumps({'format':'correo-uns-v1','created':datetime.now(timezone.utc).isoformat()}))
                z.writestr('config.json',json.dumps({key:cfg.get(key,default) for key,default in DEFAULT.items()},ensure_ascii=False))
                for info,raw in entries:
                    z.writestr('messages/'+info['id']+'.json',json.dumps(info,ensure_ascii=False))
                    z.writestr('messages/'+info['id']+'.eml',raw)
            copied=skipped=0
            for info,raw in entries:
                # Long archives must keep the transaction lock alive while S3
                # requests and other database connections do the actual work.
                if hasattr(item.service.operation,'assert_held'):
                    item.service.operation.assert_held()
                try:
                    existing=item.store.raw(info['id'])
                except FileNotFoundError:existing=None
                if existing is not None:
                    if hashlib.sha256(existing).digest()!=hashlib.sha256(raw).digest():raise ValueError('Un identificador remoto tiene otro original; no se reemplazó.')
                    skipped+=1;continue
                saved={**info}
                if saved.get('state')=='sending':saved['state']='uncertain'
                elif saved.get('state')=='preparing':saved['state']='failed'
                item.store.save(raw,**saved);copied+=1
            # Preserve safe user preferences, not transport/credentials from a backup.
            current=item.store.config()
            current.update(display_name=cfg.get('display_name',''),interval=max(1,int(cfg.get('interval',5))),auto=False)
            item.store.save_config(current)
            return {'imported':copied,'already_present':skipped,'backup':str(backup)}
        finally:item.service.operation.release()
    finally:handle.close()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--archive',type=Path,required=True);parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-dir',type=Path,default=Path('output/pre-cloud-backups'));args=parser.parse_args()
    if not args.apply:
        _,_,entries=archive_entries(args.archive)
        print(json.dumps({'messages':len(entries),'bytes':sum(len(raw) for _,raw in entries),'mode':'solo inventario; no se modificó ni subió correo'}));return
    from correo.cloud import create_cloud_app
    app=create_cloud_app()
    result=import_archive(args.archive,app.state.accounts,args.backup_dir)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except Exception:
        raise SystemExit('No se completó la migración. Revisá la configuración privada, la conexión y que el archivo local esté cerrado. Los originales locales se conservan.') from None
