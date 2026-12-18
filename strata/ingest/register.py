"""Register new local inputs separately from the sealed S1 manifest."""
import argparse
import json
from pathlib import Path
from strata.config import EXTRA_MANIFEST
from strata.ingest import digest,load,manifest


def register(sample,mine,path):
    if EXTRA_MANIFEST is None:
        raise ValueError('请设置 STRATA_EXTRA_MANIFEST 为项目外扩展清单')
    path=Path(path).resolve(strict=True)
    if path.suffix.lower() not in ('.xls','.xlsx','.docx','.pdf','.jpg','.jpeg','.dxf'):
        raise ValueError('此类型需先按流程完成转档')
    files=manifest()
    sha=digest(path)
    if sample in files or any(f['sha256']==sha for f in files.values()):
        raise ValueError('原件或编号已登记')
    rows=load(EXTRA_MANIFEST) if EXTRA_MANIFEST.exists() else []
    if any(f['split']=='test' for f in rows):
        raise ValueError('不能向冻结盲测清单追加开发资料')
    rows.append(dict(id=sample,mine=mine,path=str(path),sha256=sha,split='dev',group='新登记开发'))
    EXTRA_MANIFEST.parent.mkdir(parents=True,exist_ok=True)
    tmp=EXTRA_MANIFEST.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(EXTRA_MANIFEST)
    print(sample,'已登记',path.suffix.lower(),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('sample')
    parser.add_argument('mine')
    parser.add_argument('path')
    args=parser.parse_args()
    register(args.sample,args.mine,args.path)
