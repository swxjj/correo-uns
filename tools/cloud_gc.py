"""Review encrypted cloud garbage by default; deletion requires --apply.

Only canonical objects belonging to the configured account allowlist are ever
considered. The account operation lock spans reference discovery, listing and
deletion. Objects newer than 24 hours remain untouched, including uploads whose
SQL commit was interrupted. This command does not authenticate mail accounts.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import re
import time
from types import SimpleNamespace

from correo.cloud_service import PostgresOperationLock
from correo.service import UserError

GRACE_SECONDS=24*60*60
IDENT=re.compile(r'^[0-9a-f]{32}$')


def _canonical(tenant,key):
    if not isinstance(key,str):return False
    return bool(re.fullmatch(re.escape(tenant)+r'/(?:messages/[0-9a-f]{32}/[0-9a-f]{32}|uploads/[0-9a-f]{32}/(?:[0-9]|1[0-2])/[0-9a-f]{32})',key))


def _modified(value):
    if not isinstance(value,datetime) or value.tzinfo is None:return None
    return value.timestamp()


def _references(resources,tenant,cutoff):
    with resources.database.transaction() as db:
        messages=db.execute('SELECT object_key FROM correo_messages WHERE tenant=%s',(tenant,)).fetchall()
        chunks=db.execute('SELECT upload_id,chunk_index,object_key FROM correo_upload_chunks WHERE tenant=%s',(tenant,)).fetchall()
        uploads=db.execute('SELECT id,draft_id,payload,expires_at FROM correo_uploads WHERE tenant=%s',(tenant,)).fetchall()
    expired=[]
    for upload_id,draft_id,payload,expires_at in uploads:
        if not isinstance(upload_id,str) or not IDENT.fullmatch(upload_id) or not isinstance(draft_id,str) or not IDENT.fullmatch(draft_id):continue
        if not isinstance(expires_at,(int,float)) or expires_at>cutoff:continue
        try:
            value=json.loads(resources.cipher.decrypt(payload,'upload:'+tenant+':'+draft_id+':'+upload_id).decode('utf-8'))
        except (ValueError,UnicodeError,TypeError):continue
        if value.get('expires_at')!=expires_at or value.get('state') not in ('pending','complete','cancelled'):continue
        expired.append(upload_id)
    expired_set=set(expired)
    referenced={row[0] for row in messages}
    referenced.update(key for upload_id,index,key in chunks if upload_id not in expired_set)
    return referenced,expired


def _objects(resources,tenant,operation):
    token=None;pages=0
    while True:
        operation.assert_held()
        params={'Bucket':resources.objects.bucket,'Prefix':tenant+'/','MaxKeys':1000}
        if token:params['ContinuationToken']=token
        response=resources.objects.client.list_objects_v2(**params)
        for obj in response.get('Contents',[]):yield obj
        pages+=1
        if not response.get('IsTruncated'):return
        next_token=response.get('NextContinuationToken')
        if not next_token or next_token==token or pages>=10000:
            raise UserError('No se pudo recorrer el almacenamiento completo. No se continúa la limpieza.')
        token=next_token


def collect_garbage(resources,*,apply=False,now=None,grace_seconds=GRACE_SECONDS,lock_factory=PostgresOperationLock):
    """Return aggregate counts without object names, addresses or credentials.

    ``resources`` exposes settings.addresses, database, objects and cipher, as
    CloudAccounts does. Tests can inject local SQL, fake S3 and a memory lock.
    Grace cannot be reduced below 24h, including through the Python API.
    """
    if grace_seconds<GRACE_SECONDS:raise ValueError('La limpieza requiere al menos 24 horas de antigüedad.')
    now=time.time() if now is None else float(now)
    cutoff=now-grace_seconds
    result={'mode':'apply' if apply else 'dry-run','accounts':0,'scanned':0,
            'candidates':0,'candidate_bytes':0,'deleted':0,
            'expired_uploads':0,'expired_uploads_removed':0,'skipped':0}
    for address in resources.settings.addresses:
        tenant=hashlib.sha256(address.encode('utf-8')).hexdigest()
        operation=lock_factory(resources.database,tenant)
        if not operation.acquire(blocking=False):raise UserError('Hay una operación de correo en curso. Intentá la limpieza más tarde.')
        try:
            referenced,expired=_references(resources,tenant,cutoff)
            candidates=[]
            # Finish the entire listing before modifying SQL or S3. A failed
            # paginator cannot leave an incomplete reference-driven sweep.
            for obj in _objects(resources,tenant,operation):
                result['scanned']+=1
                key=obj.get('Key');modified=_modified(obj.get('LastModified'))
                if not _canonical(tenant,key) or key in referenced or modified is None or modified>cutoff:
                    result['skipped']+=1;continue
                candidates.append(key)
                result['candidate_bytes']+=max(0,int(obj.get('Size',0)))
            result['accounts']+=1;result['expired_uploads']+=len(expired);result['candidates']+=len(candidates)
            if not apply:continue
            operation.assert_held()
            if expired:
                with resources.database.transaction() as db:
                    for upload_id in expired:
                        operation.assert_held()
                        db.execute('DELETE FROM correo_upload_chunks WHERE tenant=%s AND upload_id=%s',(tenant,upload_id))
                        db.execute('DELETE FROM correo_uploads WHERE tenant=%s AND id=%s',(tenant,upload_id))
                result['expired_uploads_removed']+=len(expired)
            for key in candidates:
                operation.assert_held()
                resources.objects.client.delete_object(Bucket=resources.objects.bucket,Key=key)
                result['deleted']+=1
        finally:operation.release()
    return result


def resources_from_env():
    from correo.cloud import CloudSettings
    from correo.cloud_crypto import CloudCipher
    from correo.cloud_store import CloudDatabase,S3Objects
    settings=CloudSettings.from_env()
    return SimpleNamespace(settings=settings,database=CloudDatabase(settings.database_url),
                           objects=S3Objects.from_env(),cipher=CloudCipher(settings.encryption_key))


def main():
    parser=argparse.ArgumentParser(description='Revisar objetos cifrados huérfanos con antigüedad mínima de 24 horas.')
    parser.add_argument('--apply',action='store_true',help='Eliminar los objetos y registros vencidos revisados; sin este indicador solo informa conteos.')
    args=parser.parse_args()
    print(json.dumps(collect_garbage(resources_from_env(),apply=args.apply),ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except Exception:
        raise SystemExit('No se completó la limpieza. Revisá la configuración privada, la conexión y que no haya operaciones en curso. Ejecutá primero sin --apply para revisar los conteos.') from None
