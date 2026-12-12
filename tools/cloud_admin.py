"""Interactive or private-JSON administration; provider secrets are never echoed."""
import argparse
import getpass
import json
import os
import secrets
import sys
from pathlib import Path
from correo.cloud import CloudSettings,create_cloud_app
from correo.accounts import read_allowlist,normalize_address
from correo.paths import data_root

SECRET_KEYS=('DATABASE_URL','S3_ACCESS_KEY_ID','S3_SECRET_ACCESS_KEY','CORREO_ENCRYPTION_KEY')


def load_private_json(path):
    """Load only known configuration keys; never echo values or parser errors."""
    try:
        values=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        allowed={'CORREO_ORIGIN','CORREO_ALLOWED_ACCOUNTS','S3_ENDPOINT_URL','S3_BUCKET',*SECRET_KEYS}
        if not isinstance(values,dict) or set(values)-allowed:
            raise ValueError()
        if any(not isinstance(value,str) or not value.strip() for value in values.values()):
            raise ValueError()
    except Exception:
        raise ValueError('JSON privado inválido: revisá nombres y valores de texto no vacíos.') from None
    os.environ.update({key:value.strip() for key,value in values.items()})


def configure(prompt=True):
    os.environ.setdefault('CORREO_ORIGIN','https://correo-uns-beta.vercel.app')
    if not os.environ.get('CORREO_ALLOWED_ACCOUNTS'):
        path=data_root()/'config.json'
        if path.exists():
            owner=normalize_address(json.loads(path.read_text('utf-8'))['address'])
            os.environ['CORREO_ALLOWED_ACCOUNTS']=','.join(sorted(set([owner,*read_allowlist(data_root())])))
    for key in ('S3_ENDPOINT_URL','S3_BUCKET',*SECRET_KEYS):
        if os.environ.get(key):continue
        if not prompt:raise ValueError('Falta configuración privada.')
        value=getpass.getpass(key+': ') if key in SECRET_KEYS else input(key+': ')
        os.environ[key]=value.strip()
    return CloudSettings.from_env()


def check(settings):
    app=create_cloud_app(settings);accounts=app.state.accounts
    client=accounts.objects.client;bucket=accounts.objects.bucket
    key=accounts.owner.store.tenant+'/health/'+secrets.token_hex(16)
    context='storage-health:'+key
    raw=b'correo-uns-synthetic-health-check'
    try:
        accounts.objects.put(key,accounts.cipher.encrypt(raw,context))
        if accounts.cipher.decrypt(accounts.objects.get(key),context)!=raw:raise ValueError('Falló la verificación de integridad.')
    finally:client.delete_object(Bucket=bucket,Key=key)
    return {'database':'TLS y esquema correctos','private_storage':'escritura, lectura e integridad comprobadas; objeto ficticio eliminado','mail_authentication':False,'mail_sent':False}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--secrets-json',type=Path);parser.add_argument('--no-prompt',action='store_true');parser.add_argument('command',choices=('check','migrate','gc'));parser.add_argument('args',nargs=argparse.REMAINDER);args=parser.parse_args()
    if args.secrets_json:load_private_json(args.secrets_json)
    settings=configure(not args.no_prompt)
    if args.command=='check':print(json.dumps(check(settings),ensure_ascii=False));return
    import runpy
    sys.argv=['cloud_'+args.command,*args.args]
    runpy.run_module('tools.cloud_migrate' if args.command=='migrate' else 'tools.cloud_gc',run_name='__main__')


if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('No se completó el mantenimiento. Revisá los valores privados y las conexiones. No pegues credenciales en el chat.') from None
