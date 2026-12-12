"""Create an explicit cloud upload manifest containing source, never mail or secrets."""
import argparse
import json
import base64
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent


def deployment_files(root=ROOT):
    root=Path(root)
    requirements=[]
    for name in ('requirements.txt','requirements-cloud.txt'):
        requirements.extend(line for line in (root/name).read_text('utf-8').splitlines() if line.strip() and not line.startswith('-r '))
    files=[{'file':'app.py','data':'from correo.cloud import deployment_app\napp = deployment_app()\n','encoding':'utf-8'},
           {'file':'requirements.txt','data':'\n'.join(requirements)+'\n','encoding':'utf-8'},
           {'file':'vercel.json','data':json.dumps({'$schema':'https://openapi.vercel.sh/vercel.json','framework':'fastapi','functions':{'app.py':{'maxDuration':300}},'headers':[{'source':'/(.*)','headers':[{'key':'Cache-Control','value':'no-store, private'},{'key':'X-Robots-Tag','value':'noindex, nofollow'}]}]}),'encoding':'utf-8'}]
    for path in sorted((root/'correo').rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts:continue
        if path.suffix not in ('.py','.html','.js','.css','.webmanifest','.png'):continue
        binary=path.suffix=='.png'
        files.append({'file':path.relative_to(root).as_posix(),'data':base64.b64encode(path.read_bytes()).decode('ascii') if binary else path.read_text('utf-8'),'encoding':'base64' if binary else 'utf-8'})
    config_file=next(item for item in files if item['file']=='vercel.json')
    config=json.loads(config_file['data'])
    config['redirects']=[{'source':'/(.*)','has':[{'type':'host','value':'correo-uns-beta.vercel.app'}],
                          'destination':'https://correouns.vercel.app/$1','permanent':True}]
    config_file['data']=json.dumps(config)
    return files


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'output/cloud-files.json');args=parser.parse_args()
    files=deployment_files();args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(files,ensure_ascii=False),encoding='utf-8')
    directory=args.out.parent/'vercel-cloud'
    for file in files:
        path=directory/file['file'];path.parent.mkdir(parents=True,exist_ok=True)
        if file['encoding']=='base64':path.write_bytes(base64.b64decode(file['data']))
        else:path.write_text(file['data'],encoding='utf-8')
    print(f'Preparado: {len(files)} archivos de código y dependencias. No contiene datos, cuentas ni secretos.')


if __name__=='__main__':main()
