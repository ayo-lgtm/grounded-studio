import os,runpy,tempfile,json
from pathlib import Path as P
from unittest.mock import patch
m=runpy.run_path(str(P(__file__).with_name('loop.py')))
root=P.cwd()
with tempfile.TemporaryDirectory() as d:
    os.chdir(d)
    try:
        files={'src/a.ts':'export function book() {}','src/b.ts':"import {book} from './a';",'tests/b.test.ts':"import '@/b';",'app.py':'import service','service.py':'def pay(): pass'}
        for path,body in files.items():
            p=P(path);p.parent.mkdir(exist_ok=True);p.write_text(body)
        g=m['graph'](files)
        assert g['symbols']['src/a.ts']==[['book',1]]
        assert g['imports']['app.py']==['service.py']
        rs=[dict(id='REQ-1',intent='Booking',sources=['src/b.ts'],tests=['driver.py'],manual='Try booking',depends=[])]
        ids,text=m['impact'](g,['src/a.ts'],rs)
        assert ids=={'REQ-1'} and 'tests/b.test.ts' in text and 'driver.py' in text
        P('src/b.ts').write_text('export const b=2')
        assert not m['impact'](m['graph'](files),['src/a.ts'],rs)[0]
        with patch.dict(os.environ,{'FOUNDER_SPANNERCG':'demo/app'}),patch('shutil.which',return_value='spannercg'),patch('subprocess.run') as run:
            for op in ['impact','callers','affected']:
                m['spanner'](['demo/app',op,'book'])
                assert run.call_args.args[0]==['spannercg',op,'--repo','demo/app','book']
            try: m['spanner'](['other/app','impact','book'])
            except ValueError: pass
            else: raise AssertionError('repo isolation failed')
    finally: os.chdir(root)
print('PASS imports, definitions, impact, affected tests, graph refresh and simulated SpannerCG CLI')
