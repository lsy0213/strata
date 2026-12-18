"""Validate a separately reviewed packet, then rescore the preserved first predictions."""
import json, sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from collections import Counter,defaultdict
from strata.eval.s4 import database, load, score, S1, OUT, manifest
from strata.ingest import digest, source
from strata.validate import Layer
from PIL import Image


def checked(packet):
    if packet['key']!='audit-'+digest(S1/'reference.json'):
        raise ValueError('复核包版本不符')
    rows = defaultdict(list)
    for r in load(S1/'reference.json'):
        if r['status'] in ('visual','proxy'): rows[r['id']].append(r)
    saved = packet['saved']
    missing = [f'{k}-{i}' for k,refs in rows.items() for i in range(len(refs))
               if saved.get(f'{k}-{i}',{}).get('status')!='确认']
    if missing: raise ValueError(f'未确认 {len(missing)} 条，首条 {missing[0]}')
    if any(r['status']!='确认' for r in saved.values()): raise ValueError('仍有疑点')
    files = manifest()
    result = {}
    for k,refs in rows.items():
        f = files[k]
        with Image.open(source(f)) as im:
            w,h = im.size
            if im.getexif().get(274) in (5,6,7,8): w,h=h,w
        seq = []
        for token,r in saved.items():
            if r['k']!=k: continue
            i = r['i']
            if i<0 or token!=f'{k}-{i}' or r['sha']!=f['sha256'] or not r['person'].strip():
                raise ValueError(token)
            datetime.fromisoformat(r['time'])
            if r['locator']!=(refs[i]['locator'] if i<len(refs) else '新增'):
                raise ValueError(token)
            a,b,c,d = r['box']
            if not (0<=a<c<=w and 0<=b<d<=h): raise ValueError(token)
            row = Layer(depth=r['depth'],thickness=r['thick'])
            seq.append(((b+d)/2,row.depth,row.thickness))
        seq.sort()
        if len(set(y for y,_,_ in seq))!=len(seq): raise ValueError('重复框 '+k)
        previous = Decimal(0)
        for y,depth,thick in seq:
            if abs(depth-previous-thick)>Decimal('.01'):
                print('原图数值需另核',k,y)
            previous=depth
        result[k]=[[float(d),float(t)] for _,d,t in seq]
    if any(r['k'] not in result for r in saved.values()): raise ValueError('未知样本')
    return result


def evaluate(packet):
    refs = checked(packet)
    total = defaultdict(Counter)
    with database() as db:
        for k,rows in refs.items():
            f = manifest()[k]
            data = db.execute("SELECT c.value FROM candidates c JOIN latest_jobs j USING(k,version) WHERE k=? AND j.sha=? AND c.kind='分层' ORDER BY c.id",(k,f['sha256']))
            pred = [[v['depth'],v['thickness']] for v in (json.loads(x[0]) for x in data)]
            counts,errors = score(pred,rows)
            total[k].update(counts)
            if f['split']=='test':
                for group in ('test',f['mine']): total[group].update(counts)
            (OUT/(k+'-checked-errors.json')).write_text(json.dumps(errors))
    f1 = lambda c: 2*c['tp']/(c['pred']+2*c['ref'])
    for k,c in total.items(): print(k,dict(c),f1(c))
    c = total['test']
    print('整图数值门槛',f1(c)>=.9 and all(f1(total[k])>=.8 for k in ('B2','B3','H2'))
          and c['missing']/c['ref']<=.02 and c['duplicate']/c['ref']<=.01)


if __name__=='__main__':
    evaluate(load(Path(sys.argv[1])))
