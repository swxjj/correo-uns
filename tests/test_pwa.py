import base64
import json
import struct
from fastapi.testclient import TestClient
from correo.auth import WebSettings
from correo.web import create_app
from correo.store import Store
from tools.cloud_deployment import deployment_files


def test_pwa_public_assets_never_require_or_expose_a_mail_session(tmp_path,vault):
    store=Store(tmp_path/'archive');address='perez.123456@alu.uns.edu.ar'
    store.save_config({**store.config(),'address':address,'pop_user':address,'smtp_user':address})
    app=create_app(tmp_path/'archive',start_worker=False,vault=vault,web=WebSettings('https://mail.example.test'))
    with TestClient(app,base_url='https://mail.example.test') as client:
        manifest=client.get('/manifest.webmanifest')
        assert manifest.status_code==200 and manifest.headers['content-type'].startswith('application/manifest+json')
        data=manifest.json()
        assert data['start_url']=='/' and data['scope']=='/' and data['display']=='standalone'
        for icon in data['icons']:
            response=client.get(icon['src'])
            assert response.status_code==200 and response.content.startswith(b'\x89PNG\r\n\x1a\n')
            width,height=struct.unpack('!II',response.content[16:24])
            assert icon['sizes']==f'{width}x{height}'
        worker=client.get('/sw.js')
        assert worker.status_code==200 and '__ASSET_VERSION__' not in worker.text
        assert worker.headers['service-worker-allowed']=='/'
        assert 'no-store' in worker.headers['cache-control']
        assert "manifest-src 'self'" in worker.headers['content-security-policy']
        assert client.get('/offline.html').status_code==200
        assert client.get('/pwa.js').status_code==200
        assert client.get('/api/messages').status_code==401
        assert client.get('/api/config').status_code==401
        assert client.get('/icons/../config.json').status_code==404


def test_cloud_manifest_packages_binary_icons_without_mail_or_secrets():
    files={entry['file']:entry for entry in deployment_files()}
    assert 'correo/static/sw.js' in files and 'correo/static/manifest.webmanifest' in files
    for name in ('icon-192.png','icon-512.png','apple-touch-icon.png'):
        icon=files['correo/static/icons/'+name]
        assert icon['encoding']=='base64'
        assert base64.b64decode(icon['data']).startswith(b'\x89PNG')
