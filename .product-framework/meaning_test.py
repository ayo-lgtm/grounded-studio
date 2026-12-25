import runpy
from pathlib import Path
import json
m=runpy.run_path(str(Path(__file__).with_name('loop.py')))
for phrase,actual,fail in [
    ('always returns null',False,True),('never returns false',False,True),
    ('ALWAYS OUTPUTS TRUE',1,True),('always produces 6',6,False),
    ('always returns "Yes"','yes',True),('never returns null',0,False),
    ('always returns 0',False,True),('never returns 0',0,True),
    ('never returns 0',None,False),('always returns true',True,False)]:
    assert bool(list(m['contradictions'](phrase,{'case':actual})))==fail
try: json.loads('{"case":false,"case":true}',object_pairs_hook=m['strict_object'])
except ValueError: pass
else: raise AssertionError('duplicate result accepted')
print('PASS 10 controlled phrases and duplicate case rejection')
