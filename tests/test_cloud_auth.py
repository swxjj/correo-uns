"""Shared auth semantics with fake accounts/credentials only; never contacts UNS."""
from contextlib import contextmanager
from copy import deepcopy
import threading

import pytest

from correo.auth import IDLE_SECONDS, MAX_SECONDS, WebSettings
from correo.cloud_auth import CloudAuth
from correo.store import DEFAULT

OWNER='perez.123456@alu.uns.edu.ar'
GUEST='gomez.234567@alu.uns.edu.ar'
PASSWORD='only-a-fictitious-password'


class Repository:
    def __init__(self):
        self.pre={};self.sessions={};self.attempts=[];self.guard=threading.RLock();self.logins={}
    def clean(self,now):
        with self.guard:
            self.pre={k:v for k,v in self.pre.items() if v['created']>now-600}
            self.sessions={k:v for k,v in self.sessions.items() if v['seen']>now-IDLE_SECONDS and v['created']>now-MAX_SECONDS}
            self.attempts=[(a,t) for a,t in self.attempts if t>now-300]
    def bootstrap(self,digest,csrf,now):
        with self.guard:
            self.clean(now)
            if len(self.pre)>=256:self.pre.pop(next(iter(self.pre)))
            self.pre[digest]={'csrf':csrf,'created':now}
    def pre_csrf(self,digest,now):
        self.clean(now);return self.pre.get(digest,{}).get('csrf')
    def delete_pre(self,digest):self.pre.pop(digest,None)
    def consume_attempt(self,account,now):
        with self.guard:
            self.clean(now)
            if len(self.attempts)>=30 or sum(a==account for a,t in self.attempts)>=5:return False
            self.attempts.append((account,now));return True
    @contextmanager
    def login_guard(self,account):
        with self.guard:lock=self.logins.setdefault(account,threading.Lock())
        acquired=lock.acquire(blocking=False)
        try:yield acquired
        finally:
            if acquired:lock.release()
    def create_session(self,digest,entry,old_digest,now):
        with self.guard:
            self.clean(now);self.sessions.pop(old_digest,None)
            own=[k for k,v in self.sessions.items() if v['account']==entry['account']]
            while len(own)>=16:self.sessions.pop(own.pop(0))
            self.sessions[digest]=deepcopy(entry)
    def session(self,digest,now,touch):
        with self.guard:
            self.clean(now);entry=self.sessions.get(digest)
            if entry and touch:entry['seen']=now
            return deepcopy(entry)
    def delete_session(self,digest):self.sessions.pop(digest,None)


class Accounts:
    def __init__(self):self.allowed_set={OWNER,GUEST};self.created=[];self.operations={}
    def allowed(self,address):return address in self.allowed_set
    def config_for(self,address):return {**DEFAULT,'address':address,'pop_user':address,'smtp_user':address,'smtp_port':587}
    def ensure(self,address):self.created.append(address)
    def login_operation(self,address):return self.operations.setdefault(address,threading.Lock())


@pytest.fixture
def cloud_auth():
    from correo.cloud_crypto import CloudCipher
    import base64
    cipher=CloudCipher(base64.urlsafe_b64encode(b'k'*32).decode())
    repo=Repository();accounts=Accounts();clock=[1000.0]
    def make():
        auth=CloudAuth(None,cipher,WebSettings('https://beta.example.test'),accounts,clock=lambda:clock[0],repository=repo)
        auth.probe=lambda protocol,cfg,password:(password==PASSWORD,'')
        return auth
    return make,repo,accounts,clock


def login(auth,guest=False,password=PASSWORD,old_cookie=''):
    return auth.login('gomez' if guest else 'perez','234567' if guest else '123456',password,old_cookie)


def test_bootstrap_shared_expiration_and_consumption(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a,b=make(),make()
    raw,entry=a.bootstrap()
    assert b.login_csrf(raw,entry['csrf']) and raw not in repo.pre
    assert not b.login_csrf(raw,'wrong') and not b.login_csrf(raw,'á')
    b.pre.pop(b.digest(raw),None)
    assert not a.login_csrf(raw,entry['csrf'])
    raw,entry=a.bootstrap();clock[0]+=600
    assert not b.login_csrf(raw,entry['csrf'])


def test_session_survives_new_instance_and_never_persists_plaintext(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make()
    result,status,_=login(a);raw,entry=result
    assert status==200 and 'credential' not in entry
    assert PASSWORD not in repr(repo.sessions) and raw not in repo.sessions
    second=make().session(raw)
    assert second['credential']==PASSWORD and second['account']==OWNER
    assert 'encrypted_credential' not in second


def test_pop_failure_does_not_create_archive_or_session(cloud_auth):
    make,repo,accounts,clock=cloud_auth
    result,status,_=login(make(),password='bad')
    assert status==401 and result is None and not accounts.created and not repo.sessions


def test_unknown_account_is_not_probed(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make()
    def unexpected(*args):raise AssertionError('An unknown user must not reach UNS')
    a.probe=unexpected
    assert a.login('unknown','999',PASSWORD)[1]==401
    assert not accounts.created


def test_smtp_failure_creates_read_only_session(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();a.probe=lambda p,c,w:(p=='pop','')
    result,status,_=login(a);raw,entry=result
    assert status==200 and not entry['smtp'] and entry['warning']
    assert make().session(raw)['credential']==PASSWORD


def test_password_ciphertext_bound_to_session_and_account(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make()
    owner,_,_=login(a);guest,_,_=login(a,True)
    owner_key=a.digest(owner[0]);guest_key=a.digest(guest[0])
    repo.sessions[guest_key]['encrypted_credential']=repo.sessions[owner_key]['encrypted_credential']
    assert make().session(guest[0]) is None
    assert make().session(owner[0]) is not None


def test_idle_expiry_poll_does_not_keep_session_alive(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();result,_,_=login(a);raw=result[0]
    clock[0]+=IDLE_SECONDS-1
    assert make().session(raw,touch=False)
    clock[0]+=1
    assert make().session(raw,touch=False) is None
    assert not repo.sessions


def test_absolute_expiry_even_with_activity(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();result,_,_=login(a);raw=result[0]
    for _ in range(MAX_SECONDS//600-1):
        clock[0]+=600;assert make().session(raw)
    clock[0]+=600
    assert make().session(raw) is None


def test_logout_and_allowlist_revocation_are_shared(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make()
    owner,_,_=login(a);guest,_,_=login(a,True)
    make().logout(owner[0]);assert a.session(owner[0]) is None
    assert a.session(guest[0])
    accounts.allowed_set.remove(GUEST)
    assert make().session(guest[0]) is None and not repo.sessions


def test_rate_limit_is_shared_and_account_isolated(cloud_auth):
    make,repo,accounts,clock=cloud_auth
    for _ in range(5):assert login(make(),password='bad')[1]==401
    assert login(make())[1]==429
    assert login(make(),True)[1]==200
    clock[0]+=300
    assert login(make())[1]==200


def test_global_rate_limit_cannot_be_reset_with_new_bootstrap(cloud_auth):
    make,repo,accounts,clock=cloud_auth
    for i in range(30):assert make().login('unknown',str(i),PASSWORD)[1]==401
    a=make();a.bootstrap()
    assert login(a)[1]==429


def test_account_session_cap_does_not_evict_other_account(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();guest,_,_=login(a,True)
    owner_tokens=[]
    for i in range(17):
        clock[0]+=65;result,status,_=login(make());assert status==200;owner_tokens.append(result[0])
    assert make().session(owner_tokens[0]) is None
    assert make().session(owner_tokens[-1])
    assert make().session(guest[0])
    assert len(repo.sessions)==17


def test_busy_mail_operation_prevents_authentication(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();lock=accounts.login_operation(OWNER);lock.acquire()
    try:assert login(a)[1]==429
    finally:lock.release()
    assert not accounts.created


def test_probes_run_in_parallel_and_lock_releases_after_failure(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();barrier=threading.Barrier(2)
    def probe(protocol,cfg,password):
        barrier.wait(timeout=2)
        return False,''
    a.probe=probe
    assert login(a)[1]==401
    assert accounts.login_operation(OWNER).acquire(blocking=False)
    accounts.login_operation(OWNER).release()


def test_old_cookie_is_revoked_during_session_rotation(cloud_auth):
    make,repo,accounts,clock=cloud_auth;a=make();first,_,_=login(a)
    second,_,_=login(make(),old_cookie=first[0])
    assert a.session(first[0]) is None and a.session(second[0])


@pytest.mark.parametrize('protocol',['pop','smtp'])
def test_protocol_probe_requires_tls_before_auth_and_never_transmits_mail(cloud_auth,monkeypatch,protocol):
    import correo.cloud_auth as mod
    make,repo,accounts,clock=cloud_auth;auth=make();events=[];trusted_context=object()
    monkeypatch.setattr(mod,'tls_context',lambda:trusted_context)
    class POP:
        def __init__(self,host,port,timeout):events.append('connect')
        def stls(self,context):assert context is trusted_context;events.append('tls')
        def user(self,user):assert events[-1]=='tls';assert user==OWNER;events.append('user')
        def pass_(self,password):assert password==PASSWORD;events.append('password')
        def close(self):events.append('close')
    class SMTP:
        def __init__(self,host,port,timeout):events.append('connect')
        def ehlo(self):events.append('ehlo')
        def starttls(self,context):assert context is trusted_context;events.append('tls')
        def login(self,user,password):assert 'tls' in events;assert user==OWNER and password==PASSWORD;events.append('login')
        def close(self):events.append('close')
        def mail(self,*args):raise AssertionError('Diagnostics must not send')
        def data(self,*args):raise AssertionError('Diagnostics must not send')
    monkeypatch.setattr(mod.poplib,'POP3',POP);monkeypatch.setattr(mod.smtplib,'SMTP',SMTP)
    assert auth.check_protocol(protocol,accounts.config_for(OWNER),PASSWORD)==(True,'')
    assert events[-1]=='close' and ('password' if protocol=='pop' else 'login') in events


def test_tls_failure_never_reaches_auth_or_exposes_server_reply(cloud_auth,monkeypatch):
    import correo.cloud_auth as mod
    import ssl
    make,repo,accounts,clock=cloud_auth;auth=make();events=[]
    class POP:
        def __init__(self,*args,**kwargs):pass
        def stls(self,context):raise ssl.SSLCertVerificationError('PRIVATE-CERT-DETAIL')
        def user(self,*args):raise AssertionError('Credentials before TLS')
        def pass_(self,*args):raise AssertionError('Credentials before TLS')
        def close(self):events.append('close')
    monkeypatch.setattr(mod.poplib,'POP3',POP)
    ok,error=auth.check_protocol('pop',accounts.config_for(OWNER),PASSWORD)
    assert not ok and 'PRIVATE-CERT-DETAIL' not in error and 'certificado' in error
    assert events==['close']
