"""Read-back checks on S0 evidence. No API calls or conversions."""
from tools.poc.inputs import *
from tools.poc.evaluate import data
from collections import Counter
for item in cfg['samples']:
    source(item['id'])
for prefix in ('','enhanced-'):
    stats=data(prefix+'scan-results')
    assert len(stats)==5
    for s in stats:
        k=prefix+s['key']
        assert len(data(k+'-layers'))==s['rows']
        assert s['rows']+s['missing']-s['extra']==s['ref']
        assert sum(e['issue']=='漏层' for e in data(k+'-errors'))==s['missing']
    sums=Counter()
    for s in stats:
        sums.update({k:v for k,v in s.items() if type(v)==int})
    print(prefix,sums,2*sums['tp']/(2*sums['ref']+sums['pred']))
a,b=data('word')
assert a==b and (out/'DOC01.docx').is_file()
print('word',a['tables'],sum(a['cells']))
assert len(data('excel')['TAB02']['rows'])==24
g=data('plan-extraction')
for k,s in data('cad-recall').items():
    assert sorted(set(s['reference'])-g[k].keys())==s['miss']
print('CAD',len(data('sketch-rows')),len({tuple(x['center']) for x in g['hole'].values() if 'center' in x}))
local=data('bench-ocr')['items']+data('bench-text')['items']
api=data('bench-api')['items']
assert len(local)==len(api)==9
assert [(x['i'],x['expected']) for x in local]==[(x['i'],x['expected']) for x in api]
print('local/API',sum(x['ok'] for x in local),sum(x['ok'] for x in api))
print('S0 evidence OK')
