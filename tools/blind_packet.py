"""Prepare private offline references. No predicted numbers are used."""
import json
import argparse
import shutil
from pathlib import Path
from PIL import Image
from openpyxl import load_workbook
from strata.config import ROOT,S1
from strata.ingest import load,digest


def prepare(cohort):
    folder=ROOT/('s1-blind-'+cohort)
    manifest=folder/'manifest.json'
    sha=digest(manifest)
    if load(folder/'freeze.json')['manifest_sha256']!=sha:
        raise ValueError('盲测清单变化')
    sources=load(manifest)
    dest=folder/'annotation'
    dest.mkdir(exist_ok=True)
    # Existing workbook is a comparison source for the independent reviewer only.
    tab=next(r for r in load(S1/'manifest.json') if r['id']=='TAB01')
    book=load_workbook(tab['path'],read_only=True,data_only=True)
    data={}
    try:
        for f in sources:
            path=Path(f['path'])
            if digest(path)!=f['sha256']:
                raise ValueError(f['id'])
            target=dest/(f['id']+'.jpg')
            if not target.exists():
                shutil.copyfile(path,target)
            elif digest(target)!=f['sha256']:
                raise ValueError('复核图片与冻结原件不符')
            with Image.open(path) as im:
                w,h=im.size
                if im.getexif().get(274) in (5,6,7,8): w,h=h,w
            proxies=[]
            if f['mine']=='大湾' and path.stem in book.sheetnames:
                for row in list(book[path.stem].values)[1:]:
                    if len(row)>=4 and all(isinstance(v,(int,float)) for v in row[2:4]):
                        proxies.append([round(float(v),2) for v in row[2:4]])
            data[f['id']]=dict(sha=f['sha256'],mine=f['mine'],name=path.stem,w=w,h=h,proxy=proxies)
    finally:
        book.close()
    template=Path(__file__).with_suffix('.html').read_text('utf8')
    page=template.replace('/*DATA*/',json.dumps(data,ensure_ascii=False)).replace('/*SHA*/',sha)
    (dest/'index.html').write_text(page.replace('/*COHORT*/',cohort),encoding='utf8')
    print('独立复核包',len(data),'份',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--cohort',default='v2')
    prepare(parser.parse_args().cohort)
