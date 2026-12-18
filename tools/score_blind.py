"""Score a sealed whole-image cohort only after independent reference sign-off."""
import argparse
import json
from collections import Counter,defaultdict
from pathlib import Path
from PIL import Image
from strata.config import ROOT,OUT
from strata.ingest import load,digest
from strata.eval.s4 import score
from strata.validate import Layer


def references(packet):
    folder=ROOT/'s1-blind-v2'
    manifest=folder/'manifest.json'
    seal=digest(manifest)
    if seal!=load(folder/'freeze.json')['manifest_sha256'] or packet.get('manifest_sha256')!=seal:
        raise ValueError('签认包与冻结清单不一致')
    files=load(manifest)
    result={}
    for f in files:
        saved=packet.get('files',{}).get(f['id'],{})
        if not saved.get('complete') or not saved.get('reviewer','').strip():
            raise ValueError(f"{f['id']} 尚未整图签认")
        source=Path(f['path'])
        if digest(source)!=f['sha256']:
            raise ValueError('原件已变化')
        with Image.open(source) as im:
            w,h=im.size
            if im.getexif().get(274) in (5,6,7,8):w,h=h,w
        seq=[]
        for r in saved.get('rows',[]):
            if r.get('status')=='排除':
                if not r.get('reviewer') or not r.get('note'):
                    raise ValueError('排除项须记录依据')
                continue
            if r.get('status')!='确认' or not r.get('reviewer') or r.get('sha')!=f['sha256']:
                raise ValueError(f"{f['id']} 有未完成记录")
            a,b,c,d=r['box']
            if not (0<=a<c<=w and 0<=b<d<=h):
                raise ValueError('原框无效')
            layer=Layer(depth=r['depth'],thickness=r['thickness'])
            seq.append(((b+d)/2,layer.depth,layer.thickness,r.get('note','')))
        if not seq or len({r[0] for r in seq})!=len(seq):
            raise ValueError(f"{f['id']} 空签认或重复框")
        seq.sort()
        result[f['id']]=[[float(r[1]),float(r[2])] for r in seq]
    return files,result


def evaluate(path):
    packet=load(Path(path))
    files,refs=references(packet)
    totals=defaultdict(Counter)
    per={}
    for f in files:
        k=f['id']
        raw=OUT/(k+'.json')
        visual=OUT/(k+'-vision.json')
        rows=[]
        if raw.exists() and not (OUT/(k+'-failed.json')).exists():
            data=load(raw)
            if data['sha']!=f['sha256']:
                raise ValueError('预测原件版本不一致')
            if visual.exists():
                cooked=load(visual)
                if (cooked['sha'],cooked['algorithm'])!=(data['sha'],data['algorithm']):
                    raise ValueError('视觉结果版本不一致')
                data=cooked
            rows=[r.get('vision_values',r['values']) for r in data['rows']]
        counts,errors=score(rows,refs[k])
        totals[f['mine']].update(counts)
        totals['全部'].update(counts)
        per[k]=dict(counts)
        (OUT/(k+'-checked-errors.json')).write_text(json.dumps(errors),encoding='utf8')
    def metrics(c):
        return dict(c,f1=round(2*c['tp']/(2*c['ref']+c['pred']),6),missing_rate=round(c['missing']/c['ref'],6),duplicate_rate=round(c['duplicate']/c['ref'],6))
    summary=dict(samples={k:metrics(Counter(c)) for k,c in per.items()},groups={k:metrics(c) for k,c in totals.items()})
    overall=summary['groups']['全部']
    summary['image_pass']=(overall['f1']>=.9 and overall['missing_rate']<=.02 and overall['duplicate_rate']<=.01 and all(c['f1']>=.8 for c in summary['samples'].values()))
    (OUT/'blind-v2-score.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('review')
    args=parser.parse_args()
    evaluate(args.review)
