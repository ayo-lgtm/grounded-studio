"""Founder project monitor. Run from project root. Python 3.10+."""
import os, sys, json, time, hashlib, html, subprocess as sp, datetime, re
from pathlib import Path as P
from contextlib import contextmanager

K=P('product-knowledge')
M=K/'07-PROJECT-MEMORY'
H=K/'16-AUDIT-HISTORY/events.jsonl'
R=K/'12-ORIGINAL-INTENT/requirements.json'
D=K/'20-DEPENDENCY-IMPACT/impact.md'
A=P('MY-PRODUCT.html')
B=K/'13-CODE-EVIDENCE/files.json'
C=K/'17-CONTEXT-ENGINE/resume.md'
V=K/'14-VERIFICATION/results.md'
F=K/'15-DISCREPANCIES/open.md'
G=K/'06-UNDERSTAND-MY-APP/FEATURE-EXPLAINER.md'
X=D.parent/'graph.json'
outputs=[X,A,B,C,D,V,F,G,M/'SESSION-HANDOFF.md',M/'CHANGELOG.md',M/'CURRENT-STATE.md',M/'KNOWN-ISSUES.md',M/'NEXT-STEPS.md',K/'06-UNDERSTAND-MY-APP/CODEBASE-MAP.md']
def need(ok,msg):
    if not ok: raise ValueError(msg)
def git(*args):
    return sp.check_output(['git',*args]).decode()
def enc(x): return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(obj): return sha(enc(obj).encode())
def put(p,s):
    p.parent.mkdir(parents=True,exist_ok=True)
    need(not p.is_symlink() and p.resolve()==P.cwd()/p,'Unsafe output path')
    if p.exists() and p.read_text(encoding='utf8')==s: return
    tmp=p.with_name(p.name+'.loop-tmp')
    need(not tmp.is_symlink(),'Unsafe temp path')
    tmp.write_text(s,encoding='utf8')
    tmp.replace(p)
def state():
    out={}
    for path in git('ls-files','-z','--cached','--others','--exclude-standard').split('\0'):
        p=P(path)
        if not path or p in outputs+[H,sig] or path.endswith('.loop-tmp') or '__pycache__' in p.parts: continue
        if p.name.startswith('.env') or p.suffix.lower() in ('.key','.pem','.pfx','.p12'): continue
        need(not p.is_symlink() and p.resolve()==P.cwd()/p,'Review symlink '+path)
        if p.is_file():
            with p.open('rb') as f:
                h=hashlib.sha256()
                for block in iter(lambda:f.read(262144),b''): h.update(block)
            out[path]=h.hexdigest()
        elif p.exists(): raise ValueError('Unsupported nested repository '+path)
    need(R.as_posix() in out and '.product-framework/loop.py' in out,'Missing framework files')
    return out
def chain():
    need(H.resolve()==P.cwd()/H,'Unsafe history path')
    raw=H.read_bytes()
    need(not raw or raw.endswith(b'\n'),'Interrupted audit entry')
    rows=[]; prev='0'*64
    for line in raw.splitlines():
        x=json.loads(line)
        need(x['prev']==prev and enc(x).encode()==line,'Audit chain changed')
        prev=digest(x); rows.append(x)
    if anchor.exists():
        n,h=json.loads(anchor.read_text())
        need(0<n<=len(rows) and digest(rows[n-1])==h,'Audit rollback or edit detected')
    return rows
def append(rows,kind,data):
    x=dict(prev=digest(rows[-1]) if rows else '0'*64,time=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),kind=kind,data=data)
    with H.open('ab') as f:
        f.write((enc(x)+'\n').encode()); f.flush(); os.fsync(f.fileno())
    rows.append(x)
    put(anchor,enc([len(rows),digest(x)]))
def reqs():
    rs=json.loads(R.read_text(encoding='utf8'),object_pairs_hook=strict_object)
    need(isinstance(rs,list),'Requirements must be a list')
    ids=set()
    for r in rs:
        i=r['id']
        need(re.fullmatch(r'REQ-[0-9]+',i) and i not in ids,'Duplicate or invalid ID')
        ids.add(i)
        for k in 'intent acceptance explanation data cost risk manual'.split():
            need(isinstance(r[k],str) and r[k].strip(),'Missing '+k)
        for k in ['sources','tests','depends']:
            need(isinstance(r[k],list) and all(isinstance(a,str) and a for a in r[k]),'Invalid '+k)
        for field in ('claims','expected'):
            need(isinstance(r.get(field,{}),dict),'Expected named cases')
        need(r['sources'] and r['tests'],'Link code and tests')
    need(all(set(r['depends'])<=ids for r in rs),'Unknown dependency')
    return rs
def snapshot(rows):
    return next((x['data']['files'] for x in reversed(rows) if x['kind']=='scan'),{})
def changes(old,new):
    return sorted(k for k in old.keys()|new.keys() if old.get(k)!=new.get(k))
def review_body(rows):
    return ('FounderLoop-v1.0 '+digest(rows[-1])+'\n').encode()
def strict_object(pairs):
    obj=dict(pairs)
    need(len(obj)==len(pairs),'Repeated case name')
    return obj

def contradictions(explanation,observed):
    # A counterexample disproves a universal statement. A few examples
    # cannot prove one. Unrecognized prose stays explicitly unverified.
    patterns=r'\b(always|never)\s+(?:returns?|produces?|outputs?)\s+(?:a\s+)?(null|true|false|-?\d+(?:\.\d+)?|"[^"\n]*")(?=\s|[.,;!?]|$)'
    for match in re.finditer(patterns,explanation,re.I):
        raw=match.group(2)
        try: value=json.loads(raw if raw.startswith('"') else raw.lower())
        except ValueError: continue
        for name,actual in observed.items():
            if (enc(actual)==enc(value)) != (match.group(1).lower()=='always'):
                yield 'a non-null result was observed.' if value is None and actual is not None else name+' returned '+enc(actual)+' despite '+match.group(0)
                break

def graph(files):
    import posixpath as path,ast
    edges={}; symbols={}
    extensions=['.ts','.tsx','.js','.jsx','.mjs','.py']
    for name in sorted(files):
        if name.startswith('.product-framework/') or P(name).suffix not in extensions: continue
        src=P(name).read_text(encoding='utf8',errors='replace')
        deps=set(); syms=[]
        if name.endswith('.py'):
            try: tree=ast.parse(src)
            except SyntaxError: continue
            for node in ast.walk(tree):
                if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                    syms.append([node.name,node.lineno])
                if isinstance(node,ast.Import): deps.update(a.name.replace('.','/') for a in node.names)
                if isinstance(node,ast.ImportFrom):
                    prefix=('../'*(node.level-1) or './') if node.level else ''
                    mod=prefix+(node.module or '').replace('.','/')
                    deps.add(mod)
                    deps.update(path.join(mod,a.name) for a in node.names)
        else:
            deps.update(re.findall(r"""(?:from\s*|import\s*[(]?\s*|require\s*[(]\s*)['"]([^'"\n]+)['"]""",src))
            for line,text in enumerate(src.splitlines(),1):
                m=re.search(r'\b(?:function|class)\s+([\w$]+)|\bconst\s+([\w$]+).*=>',text)
                if m: syms.append([m[1] or m[2],line])
        found=set()
        for dep in sorted(deps):
            if dep.startswith('@/'): dep='src/'+dep[2:]
            elif dep.startswith('.') or name.endswith('.py'):
                dep=path.normpath(path.join(path.dirname(name),dep)) if dep.startswith('.') else dep
            else: continue
            for candidate in [dep]+[dep+x for x in extensions]+[dep+'/index'+x for x in extensions]+[dep+'/__init__.py']+([dep[:-3]+'.ts'] if dep.endswith('.js') else []):
                if candidate in files: found.add(candidate);break
        edges[name]=sorted(found); symbols[name]=sorted(syms)
    return {'imports':edges,'symbols':symbols}

def impact(g,changed,rs):
    reverse={}
    for caller,targets in g['imports'].items():
        for target in targets:reverse.setdefault(target,set()).add(caller)
    seen=set(changed);queue=list(changed)
    while queue:
        new=reverse.get(queue.pop(),set())-seen
        queue.extend(new);seen.update(new)
    ids={r['id'] for r in rs if seen.intersection(r['sources']+r['tests'])}
    for _ in rs: ids.update(r['id'] for r in rs if ids.intersection(r['depends']))
    tests={t for r in rs if r['id'] in ids for t in r['tests']}
    tests.update(p for p in seen if re.search(r'(^|/)(tests?/|test_)|[.](test|spec)[.]|_test.py$',p))
    lines=['Potential effects of the latest change']
    for r in rs:
        if r['id'] in ids: lines.extend([r['id']+' · '+r['intent'],'Try this: '+r['manual']])
    if not ids: lines.append('No linked feature found. Check unmapped behavior manually.')
    lines.extend(['Other files that may be affected: '+(', '.join(sorted(seen-set(changed))) or 'none identified'),'Check first: '+(', '.join(sorted(tests)) or 'run the full suite'),'This estimate uses imports and declared links. It never waives a test.'])
    return ids,'\n'.join(lines)

def lookup(rows,query):
    words=set(re.findall(r'[\w-]+',query.casefold()))
    need(words,'Enter a feature or phrase')
    hits=[]
    for i,event in enumerate(rows):
        if event['kind']=='handoff':
            hits.append((i,event['time']+' '+enc(event['data'])))
    for r in reqs(): hits.append((len(rows),enc(r)))
    for name,items in json.loads(X.read_text(encoding='utf8'))['symbols'].items():
        for symbol,line in items:hits.append((len(rows),f'{name}:{line} {symbol}'))
    ranked=sorted(((sum(w in s.casefold() for w in words),i,s) for i,s in hits),reverse=True)
    print('\n'.join(s[:1200] for score,_,s in ranked[:8] if score) or 'No match in saved context.')

def spanner(args):
    import shutil
    need(len(args)==3,'Use spanner REPO impact SYMBOL or spanner REPO affected FILE')
    repo,op,target=args
    need(op in ('impact','affected','callers') and all(re.fullmatch(r'[a-zA-Z0-9_][\w./-]*',v) for v in (repo,target)),'Invalid graph query')
    need(os.getenv('FOUNDER_SPANNERCG')==repo,'Explicitly enable the reviewed backend with FOUNDER_SPANNERCG=REPO')
    cli=shutil.which('spannercg')
    need(cli,'SpannerCG is unavailable. Use local impact.')
    sp.run([cli,op,'--repo',repo,target],check=True,timeout=60)

def display(rows,files):
    import ast
    rs=reqs()
    links=[]
    static_errors=[]
    for name in files:
        if not name.endswith('.py') or name.startswith('.product-framework/'): continue
        try:
            tree=ast.parse(P(name).read_bytes())
            for node in ast.walk(tree):
                if isinstance(node,ast.Import): links.extend(name+' imports '+a.name for a in node.names)
                if isinstance(node,ast.ImportFrom): links.append(name+' imports from '+str(node.module))
        except (SyntaxError,ValueError):
            static_errors.append('Cannot parse '+name)
    for name in files:
        if name.endswith(('.ts','.tsx','.js','.jsx','.mjs')):
            source=P(name).read_text(encoding='utf8',errors='replace')
            for dep in re.findall(r"""(?:from\s*|import\s*[(]?\s*|require\s*[(]\s*)['"]([^'"\n]+)['"]""",source):
                links.append(name+' imports '+dep)
    last=max((i for i,x in enumerate(rows) if x['kind']=='scan'),default=-1)
    recent=rows[last+1:]
    note=next((x['data'] for x in reversed(rows) if x['kind']=='handoff'),{})
    fresh=any(x['kind']=='handoff' for x in recent)
    # Unmapped code changes expire all results. Only unmapped ordinary
    # documentation can leave test results intact. Approval always expires.
    mapped={p for r in rs for p in r['sources']+r['tests']}
    checked={}
    for event in rows:
        d=event['data']
        if event['kind']=='scan':
            if any(p in mapped or not p.endswith('.md') or p.startswith(('product-knowledge/','.')) or p in ('CLAUDE.md','AGENTS.md','GEMINI.md','PRODUCT-FRAMEWORK.md') for p in d['changed']):
                checked.clear()
        elif event['kind']=='test' and d.get('protocol')==4:
            checked[d['id']]=d
    changed=rows[last]['data']['changed'] if last>=0 else []
    g=graph(files)
    impacted,advice=impact(g,changed,rs)
    gaps=static_errors; cards=[]; evidence=[]; related=[]
    if not fresh: gaps.append('The builder needs to explain the current changes.')
    if not rs: gaps.append('No product behavior has been linked to a test yet.')
    for r in rs:
        i=r['id']; t=checked.get(i)
        missing=sorted(set(r['sources']+r['tests'])-files.keys())
        status='Missing files' if missing else ('Local check passed' if t['exit']==0 else 'Local check failed') if t else 'Unverified or outdated'
        if t and not t['exit'] and t.get('mismatch'): status='Contradicted or incomplete evidence'
        if missing or not t or t['exit']: gaps.append(i+' · '+status+' '+', '.join(missing))
        observed=t.get('observed',{}) if t else {}
        expected=r.get('expected',{})
        claims=r.get('claims',{})
        comparison=[]
        if t and not t['exit']:
            if not observed or not expected or not claims:
                gaps.append(i+' · Missing structured evidence or claims')
            elif enc(observed)!=enc(expected) or enc(observed)!=enc(claims):
                gaps.append(i+' · Contradicted: expected, claimed and measured values differ.')
            for case,value in sorted(observed.items()):
                comparison.append('For “'+case+'”, the test returned '+enc(value)+'. Expected '+(enc(expected[case]) if case in expected else 'unspecified')+'. Builder predicted '+(enc(claims[case]) if case in claims else 'unspecified')+'.')
            for conflict in contradictions(r['explanation'],observed):
                gaps.append(i+' · Contradicted: '+conflict)
                status='Contradicted by observed behavior'
        if not comparison: comparison.append('No current comparison available.')
        for missing_case in sorted((expected.keys()|claims.keys())-observed.keys()):
            comparison.append('No observation for '+missing_case)
        evidence.append(i+' · '+status+' '+(enc(t) if t else ''))
        related.append(i+' relies on '+(', '.join(r['depends']) or 'no declared features')+(' · may be affected' if i in impacted else ''))
        locations=[f'{path}:{line} {symbol}' for path in r['sources'] for symbol,line in g['symbols'].get(path,[])]
        comparison.append('Definitions in linked files (not proof of execution): '+(', '.join(locations) or 'none located'))
        cards.append('\n'.join([i+' · '+status,'You asked for: '+r['intent'],'Pass condition: '+r['acceptance'],'Unverified builder explanation: '+r['explanation'],*comparison,'Data and access: '+r['data'],'Operating cost: '+r['cost'],'Risk: '+r['risk'],'Try it yourself: '+r['manual'],'Code and tests: '+', '.join(r['sources']+r['tests']),related[-1]]))
    context=('Current builder report' if fresh else 'Earlier report • reconfirm before relying on it')+'\n'+'\n'.join(k.title()+': '+v for k,v in sorted(note.items()))
    if not note: context='No builder report yet. Start with your idea in folder 02.'
    issues='\n'.join(gaps) or 'All listed local checks passed. Independent review is a separate step.'
    timeline=[]
    for x in rows[::-1]:
        d=x['data']
        detail=', '.join(d['changed']) if x['kind']=='scan' else '\n'.join(k+': '+(v if isinstance(v,str) else enc(v)) for k,v in sorted(d.items()))
        timeline.append(x['time']+' · '+x['kind']+'\n'+detail)
    summary='\n'.join(['Last recorded change: '+(rows[-1]['time'] if rows else 'None'),issues,context,'Latest file changes: '+', '.join(changed)])
    report='\n\n'.join(cards) or 'No linked features yet.'
    style="""*{box-sizing:border-box}body{margin:0;background:#f6f5ef;color:#15342f;font:16px/1.55 system-ui;overflow-wrap:anywhere}header{background:#103d36;color:white;padding:22px 6%}header b{font-size:22px}header span{float:right;color:#cefbd7;margin-top:6px}main{max-width:1100px;margin:36px auto;padding:0 5%}h1{font:normal clamp(38px,6vw,64px)/1.05 Georgia;margin:15px 0}nav{display:flex;gap:8px;flex-wrap:wrap;margin:24px 0}button,input{font:inherit;padding:9px 15px;border-radius:24px;border:1px solid #738e83;background:white;color:#193c34}button{cursor:pointer}button[aria-pressed=true]{background:#154a40;color:white}section,details{border:1px solid #d9dfd5;background:white;padding:20px 24px;border-radius:16px;margin:12px 0}section:first-child{border-left:5px solid #ad581b}h2{font-size:20px;margin:0}p{white-space:pre-wrap}small{letter-spacing:1.4px;font-weight:650}summary{cursor:pointer}input{width:100%;margin-bottom:12px}article{background:#dff0dc;border-radius:14px;padding:18px;margin:20px 0}article strong{font:32px Georgia;margin-right:8px}footer{margin:36px 0;color:#47685d}@media(max-width:520px){header span{float:none;display:block}section,details{padding:15px}button{font-size:14px}}"""
    page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FounderLoop · My product</title><style>'+style+'</style><header><b>◉ FounderLoop</b><span>Local snapshot · Reload after updates</span></header><main><small>PRODUCT REVIEW</small><h1>Where things stand</h1>'+html.escape(rows[-1]['time'] if rows else 'No updates yet')+f'<article><strong>{len(rs)}</strong>linked requirements &nbsp; · &nbsp; <strong>{len(gaps)}</strong>check warnings</article>Local results cover the examples shown. A release needs independent review.<nav>'
    for idx,title in enumerate(['Overview','Features','History']):
        page+=f'<button aria-pressed="{str(idx==0).lower()}" data-tab="{idx}">{title}</button>'
    page+='</nav><div class="panel">'
    def box(title,body):
        return '<section><h2>'+html.escape(title)+'</h2><p>'+html.escape(body)+'</p></section>'
    for title,body in [('What needs attention',issues),('Your next decision',note.get('decision','Describe your idea in folder 02.')),('What to do next',note.get('next','Ask your builder for a plan.')),('What could change',advice),('What happened',context),('Latest file changes',', '.join(changed) or 'None recorded')]:
        page+=box(title,body)
    page+='</div><div class="panel" hidden><input type="search" placeholder="Find a feature or file" aria-label="Filter features">'
    for c in cards:page+=box(*c.split('\n',1))
    page+='<p id="empty" hidden>No matching features yet.</p></div><div class="panel" hidden><h2>History · UTC</h2>'
    page+=''.join('<details><summary>'+html.escape(t.split('\n')[0])+'</summary><p>'+html.escape(t.partition('\n')[2])+'</p></details>' for t in timeline)
    page+="""</div><footer>FounderLoop · Keep this working copy private.</footer></main><script>
const tabs=document.querySelectorAll('button'),panels=document.querySelectorAll('.panel');
tabs.forEach((b,i)=>b.onclick=()=>{tabs.forEach((v,j)=>{v.setAttribute('aria-pressed',String(i===j));panels[j].hidden=i!==j})});
let q=document.querySelector('input');q.oninput=()=>{let n=0;panels[1].querySelectorAll('section').forEach(c=>{c.hidden=!c.textContent.toLowerCase().includes(q.value.toLowerCase());if(!c.hidden)n++});document.getElementById('empty').hidden=n>0};q.oninput();
</script></html>"""
    return {X:enc(g),A:page,B:enc(files),C:summary+'\n'+report,D:advice+'\n'+'\n'.join(related+sorted(links)),V:'\n'.join(evidence),F:issues,G:report,M/'SESSION-HANDOFF.md':summary,M/'CHANGELOG.md':'\n\n'.join(timeline),M/'CURRENT-STATE.md':summary,M/'KNOWN-ISSUES.md':issues+'\n'+note.get('open',''),M/'NEXT-STEPS.md':issues+'\n'+note.get('next','Describe your idea.'),K/'06-UNDERSTAND-MY-APP/CODEBASE-MAP.md':'\n'.join(sorted(files))},gaps

@contextmanager
def lock():
    import platform
    with (local/'mutex').open('a+b') as f:
        if platform.system()=='Windows':
            import msvcrt
            f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        yield
def tick(cmd,args):
    with lock():
        rows=chain()
        files=state()
        old=snapshot(rows)
        if cmd in ('check','gate','review','staged'):
            need(files==old,'Unrecorded changes. Run sync.')
            views,gaps=display(rows,files)
            for p,s in views.items():
                need(p.resolve()==P.cwd()/p and p.is_file() and p.read_text(encoding='utf8')==s,'Stale view '+str(p))
            if cmd!='check':
                need(sig.resolve()==P.cwd()/sig,'Invalid signature path')
                need(not gaps,' '.join(gaps))
                if cmd=='review':
                    sys.stdout.buffer.write(review_body(rows)); return
                if cmd=='staged':
                    need(not git('diff','--name-only') and not git('ls-files','--others','--exclude-standard'),'Stage only the intended complete snapshot. Review unstaged files.')
                base=args[0] if args else None
                if base:
                    need(re.fullmatch('[0-9a-f]{40,64}',base),'Expected full base commit ID')
                    prior=sp.check_output(['git','show',base+':'+str(H.as_posix())])
                    need(H.read_bytes().startswith(prior),'Audit history diverged from trusted base')
                trust=os.environ.get('FOUNDER_SIGNERS',str(local/'allowed_signers'))
                sp.run(['ssh-keygen','-Y','verify','-f',trust,'-I','reviewer','-n','founder-loop','-s',str(sig)],input=review_body(rows),check=True)
            print('PASS · '+cmd); return
        if files!=old:
            append(rows,'scan',{'files':files,'changed':changes(old,files)})
        if cmd=='save':
            note=args[0]
            need(set(note)==set('goal actor change why limits open decision next resume'.split()) and all(isinstance(v,str) and v.strip() for v in note.values()),'Use the complete handoff form')
            append(rows,'handoff',json.loads(enc(note)))
        if cmd=='test':
            r=next(r for r in reqs() if r['id']==args[0])
            need(set(r['tests']+r['sources'])<=files.keys(),'Missing evidence paths')
            need(all(p.endswith('.py') for p in r['tests']),'Use reviewed Python test drivers')
            result=[]; observed={}
            for path in r['tests']:
                try:
                    t=sp.run([sys.executable,'-B',str(P(path).resolve())],capture_output=True,timeout=90,stdin=sp.DEVNULL)
                except sp.TimeoutExpired:
                    t=sp.CompletedProcess([path],124,b'',b'Test timed out')
                if not t.returncode:
                    try:
                        values=json.loads(t.stdout,object_pairs_hook=strict_object)
                        need(isinstance(values,dict) and values and not observed.keys() & values.keys(),'Invalid or repeated case')
                        need(all(isinstance(k,str) and k.strip() for k in values) and len(t.stdout)<=8192,'Invalid case output')
                        json.dumps(values,allow_nan=False)
                        observed.update(values)
                    except (ValueError,TypeError):
                        print('Expected one small JSON object with distinct synthetic case names.',file=sys.stderr)
                        t.returncode=65
                result.append({'path':path,'exit':t.returncode,'stdout':sha(t.stdout),'stderr':sha(t.stderr)})
                sys.stdout.buffer.write(t.stdout);sys.stderr.buffer.write(t.stderr)
            need(files==state(),'Files changed during verification. Run again.')
            mismatch=enc(observed)!=enc(r.get('expected')) or enc(observed)!=enc(r.get('claims'))
            append(rows,'test',{'protocol':4,'observed':observed,'id':r['id'],'exit':int(any(v['exit'] for v in result)),'mismatch':mismatch,'results':result})
        views,gaps=display(rows,files)
        for p,s in views.items(): put(p,s)
        if rows and not anchor.exists(): put(anchor,enc([len(rows),digest(rows[-1])]))
        if cmd=='start': print(views[C])
        if cmd=='recall': lookup(rows,' '.join(args))
        if cmd=='impact': print(impact(json.loads(views[X]),args,reqs())[1] if args else views[D])
        if cmd=='test': need(not rows[-1]['data']['exit'] and not mismatch,'Test failed or comparison disagreed')
def main():
    global local,anchor,sig
    os.chdir(P.cwd().resolve())
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    sys.stdin.reconfigure(encoding='utf-8-sig')
    need(P(git('rev-parse','--show-toplevel').strip()).resolve()==P.cwd(),'Run at Git root')
    local=P(git('rev-parse','--absolute-git-dir').strip())/'founder-loop'
    local.mkdir(exist_ok=True)
    anchor=local/'anchor'
    sig=K/'14-VERIFICATION/review.sig'
    cmd,*args=sys.argv[1:] or ['start']
    if cmd=='spanner': return spanner(args)
    need(cmd in 'impact recall start sync save test check review gate staged watch on off install'.split(),'Unknown command')
    stop=local/'stop'
    if cmd=='install':
        need(not sp.run(['git','config','--get','core.hooksPath'],capture_output=True).returncode==0,'Existing custom hooks. Integrate manually.')
        hook=local.parent/'hooks/pre-commit'
        hook.parent.mkdir(exist_ok=True)
        with hook.open('x',encoding='utf8',newline='\n') as f: f.write('#!/bin/sh\nexec "'+sys.executable.replace(os.sep,'/')+'" -I .product-framework/loop.py staged\n')
        hook.chmod(0o755); return
    if cmd=='off':
        stop.touch();return
    if cmd=='on':
        if not stop.exists() and (local/'health').exists() and time.time()-(local/'health').stat().st_mtime<12:
            print('Monitor already active'); return
        tick('sync',[])
        stop.unlink(missing_ok=True)
        options={'creationflags':sp.CREATE_NEW_PROCESS_GROUP|sp.DETACHED_PROCESS} if os.name=='nt' else {'start_new_session':True}
        with (local/'watch.log').open('ab') as log:
            sp.Popen([sys.executable,'-I',__file__,'watch'],stdin=sp.DEVNULL,stdout=log,stderr=log,**options)
        return
    if cmd=='watch':
        while not stop.exists():
            try:
                tick('sync',[])
                put(local/'health','Last successful scan '+str(time.time()))
            except Exception as e:
                put(local/'health','Check failed: '+str(e))
                alert='<h1>Monitoring interrupted</h1><p>Do not rely on previous results. Ask the builder to run check and investigate.</p>'
                put(A,alert)
            for _ in range(30):
                if stop.exists(): break
                time.sleep(.1)
        return
    if cmd=='save': args=[json.load(sys.stdin)]
    tick(cmd,args)
if __name__=='__main__':
    try: main()
    except Exception as e: sys.exit('STOP · '+str(e))
