"""Run in a blank distribution. All writes occur in a temporary Git project."""
from pathlib import Path as P
import shutil,tempfile,subprocess as s,sys,json,time,os
import atexit
from contextlib import contextmanager
@contextmanager
def workspace():
    initial=P.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        try: yield tmp
        finally: os.chdir(initial)
with workspace() as tmp:
    d=P(tmp).resolve()/'project'
    shutil.copytree('.',d,ignore=shutil.ignore_patterns('.git','__pycache__'))
    os.chdir(d)
    def call(*a,stdin=None,ok=True):
        t=s.run(a,input=stdin,capture_output=True)
        assert (t.returncode==0)==ok,(a,t.stdout,t.stderr)
        return t.stdout
    def loop(*args,**kw):return call(sys.executable,'-I','.product-framework/loop.py',*args,**kw)
    def waitfor(p,word):
        for _ in range(400):
            if word in p.read_text(encoding='utf8'):return
            time.sleep(.2)
        raise AssertionError(word)
    call('git','init','-q')
    call('git','config','user.email','test@example.invalid')
    call('git','config','user.name','Sample')
    call('git','config','commit.gpgsign','false')
    k=P('product-knowledge')
    h=k/'16-AUDIT-HISTORY/events.jsonl'
    r=k/'12-ORIGINAL-INTENT/requirements.json'
    a=P('MY-PRODUCT.html')
    code=P('access.py')
    loop('start');loop('check')
    loop('install');loop('install',ok=False)
    watcher=s.Popen([sys.executable,'-I','.product-framework/loop.py','watch'])
    try:
        time.sleep(.5)
        code.write_text('def allowed(paid): return True\n')
        waitfor(a,'access.py')
    finally:
        loop('off');watcher.wait(timeout=90)
    print('PASS background detection and safe hook install')
    P('probe.py').write_text('import json\nfrom access import allowed\nassert allowed(True) and not allowed(False)\nprint(json.dumps(dict(paid=allowed(True),free=allowed(False))))\n')
    r.write_text(json.dumps([dict(id='REQ-1',intent='Paid downloads only',acceptance='Reject free users',explanation='Checks paid flag',data='Paid flag',cost='Unknown',risk='Bypass',manual='Try free account',sources=['access.py'],tests=['probe.py'],depends=[],expected=dict(paid=True,free=False),claims=dict(paid=True,free=False))]))
    loop('test','REQ-1',ok=False)
    assert 'Local check failed' in a.read_text(encoding='utf8')
    loop('review',ok=False)
    code.write_text('def allowed(paid): return paid\n')
    loop('test','REQ-1')
    loop('check')
    note=dict(actor='A',goal='Paid downloads',change='Denied free accounts <example>',why='Privacy',limits='Only local',open='Mobile',decision='None',next='Test mobile',resume='See probe.py')
    loop('save',stdin=json.dumps(note).encode())
    assert b'Mobile' in loop('start') and '&lt;example&gt;' in a.read_text(encoding='utf8')
    print('PASS failed and successful runtime checks, handoff and escaped text')
    call('git','add','-A')
    call('git','commit','-m','unsigned',ok=False)
    loop('gate',ok=False)
    key=P(tmp)/'key'
    call('ssh-keygen','-q','-t','ed25519','-N','','-f',str(key))
    signers=P(tmp)/'allowed'
    signers.write_text('reviewer '+key.with_suffix('.pub').read_text())
    os.environ['FOUNDER_SIGNERS']=str(signers)
    signature=k/'14-VERIFICATION/review.sig'
    def sign():
        signature.write_bytes(call('ssh-keygen','-Y','sign','-f',str(key),'-n','founder-loop',stdin=loop('review')))
    sign();loop('gate')
    call('git','add','-A');call('git','commit','-m','approved')
    base=call('git','rev-parse','HEAD').decode().strip()
    loop('gate',base)
    clone=P(tmp)/'clone'
    call('git','clone','-q',str(d),str(clone))
    os.chdir(clone)
    call(sys.executable,'-I',str(d/'.product-framework/loop.py'),'gate',base)
    os.chdir(d)
    print('PASS fresh clone external gate')
    print('PASS unsigned commit blocked and signed commit accepted')
    code.write_text(code.read_text()+'# change\n')
    loop('check',ok=False);loop('sync')
    assert 'outdated' in a.read_text(encoding='utf8')
    loop('gate',ok=False)
    loop('test','REQ-1');loop('save',stdin=json.dumps(note).encode())
    loop('gate',ok=False);sign();loop('gate',base)
    print('PASS stale evidence and stale signature rejected')
    orig=h.read_bytes()
    h.write_bytes(orig.replace(b'Mobile',b'Edited',1))
    loop('sync',ok=False)
    h.write_bytes(orig[:orig.index(b'\n')+1])
    loop('check',ok=False)
    h.write_bytes(orig)
    a.write_text('old')
    loop('check',ok=False);loop('sync');loop('check')
    print('PASS audit edits, rollback, stale pages and recovery')
    os.chdir(tmp)
