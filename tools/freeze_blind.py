"""Select a new independent whole-image test cohort by filenames and hashes only."""
import hashlib
import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from strata.config import ROOT,S1
from strata.ingest import load,digest


def freeze(cohort):
    old=load(S1/'manifest.json')
    for prior in ROOT.glob('s1-blind-*/manifest.json'):
        old.extend(load(prior))
    known_paths={Path(r['path']).resolve() for r in old}
    known_hashes={r['sha256'] for r in old}
    dawan=Path(next(r['path'] for r in old if r['id']=='B1')).parent
    huayang=Path(next(r['path'] for r in old if r['id']=='H1')).parents[1]
    dp=sorted(f for f in dawan.iterdir() if f.suffix.lower()=='.jpg')
    stems={f.stem.lower() for f in dp}
    dp=[f for f in dp if re.fullmatch(r'P\d+_\d+',f.stem,re.I) and
        not any(s.startswith(f.stem.lower()+'_') for s in stems)]
    hp=sorted(f for f in huayang.rglob('*') if f.suffix.lower()=='.jpg'
              and re.fullmatch(r'[A-Z]+\d+(?:-\d+)?号钻孔柱状图',f.stem,re.I))
    targets=[]
    for mine,pool,count,prefix in [('大湾',dp,3,'BD'),('华阳',hp,2,'BH')]:
        eligible=sorted((f for f in pool if f.resolve() not in known_paths),
                        key=lambda f:hashlib.sha256(('strata-blind-'+cohort+'-2026-12-18:'+f.name).encode()).hexdigest())
        for f in eligible:
            sha=digest(f)
            if sha in known_hashes:
                continue
            known_hashes.add(sha)
            i=sum(r['mine']==mine for r in targets)+1
            targets.append(dict(id=f'{prefix}{i:02}',mine=mine,path=str(f),sha256=sha,
                split='test',group=f.stem,blind=True))
            if i==count:
                break
        if sum(r['mine']==mine for r in targets)!=count:
            raise ValueError(f'{mine} 独立样本不足')
    folder=ROOT/('s1-blind-'+cohort)
    folder.mkdir(exist_ok=True)
    file=folder/'manifest.json'
    if file.exists():
        raise ValueError('盲测已经冻结，禁止覆盖')
    file.write_text(json.dumps(targets,ensure_ascii=False,indent=2),encoding='utf8')
    seal=dict(manifest_sha256=digest(file),date=datetime.now().isoformat(),selection='固定种子排序；排除已登记原件与大湾续页；3 大湾、2 华阳')
    (folder/'freeze.json').write_text(json.dumps(seal,ensure_ascii=False,indent=2),encoding='utf8')
    print('冻结',len(targets),[(r['id'],r['mine']) for r in targets],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--cohort',default='v2')
    freeze(parser.parse_args().cohort)
