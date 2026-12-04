"""Credential-free, fixed-target TLS probe for an isolated Vercel preview."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
import json
import poplib
import smtplib
import ssl
import time


def probe(protocol):
    host='mail.alu.uns.edu.ar';port=110 if protocol=='pop' else 587
    client=None;started=time.monotonic()
    result={'protocol':protocol,'port':port,'tls':False,'authenticated':False,'mail_sent':False}
    try:
        ctx=ssl.create_default_context()
        if protocol=='pop':
            client=poplib.POP3(host,port,timeout=12);client.stls(context=ctx)
        else:
            client=smtplib.SMTP(host,port,timeout=12);client.ehlo();client.starttls(context=ctx);client.ehlo()
            result['auth_advertised']=client.has_extn('auth')
        result.update(tls=True,tls_version=client.sock.version(),certificate_verified=True)
    except Exception as exc:
        # No server response, credentials, or environment values in diagnostics.
        result['error_type']=type(exc).__name__
    finally:
        if client:client.close()
    result['elapsed_seconds']=round(time.monotonic()-started,2)
    return result


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(probe,('pop','smtp')))
        data=json.dumps({'purpose':'TLS connectivity only; no credentials or mail','results':results}).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def log_message(self,*args):pass
