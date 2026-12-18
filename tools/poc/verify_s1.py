"""Read-only S1 snapshot and evidence checks. Run from agent-lab with python -B."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re

import docx
import ezdxf
import openpyxl
import pymupdf

root = Path(__file__).resolve().parents[2]
from strata.config import S1 as local


def read(path):
    return path.read_text(encoding='utf8')


def load(name):
    return json.loads(read(local / name))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def samples():
    for f,v in load('freeze.json').items():
        check(digest(local/f)==v, f)
    files = load('manifest.json')
    paths = {r['id']: Path(r['path']) for r in files}
    splits = {r['id']:r['split'] for r in files}
    check(len(paths)==len(files)==len({r['sha256'] for r in files})==28,'duplicates')
    check(Counter(splits.values())==dict(dev=11,val=6,test=10,excluded=1),'splits')
    groups = {}
    for f in files:
        k=f['id']
        check(digest(paths[k])==f['sha256'],k)
        if splits[k]!='excluded':
            check(groups.setdefault((f['mine'],f['group']),splits[k])==splits[k],k)
    texts={}
    for k in ['C1','C2','K3','K4','Z1','Z2']:
        drawing=ezdxf.readfile(local/(k+'.dxf'))
        texts[k]={e.dxf.handle:e.plain_text().strip()
                  for e in drawing.modelspace().query('TEXT MTEXT')}
    for k in ('K3','K4'):
        base=json.loads(read(local.parent/'s0/output/CAD02.json'))
        check(not set(texts[k].items()).intersection((r[0],r[3].strip()) for r in base),k)
    books={k:openpyxl.load_workbook(paths[k],data_only=True) for k in ['TAB01','X2']}
    docs={k:docx.Document(local/'W2.docx' if k=='W2' else paths[k]) for k in ['D1','D2','W2']}
    refs={}
    for r in load('reference.json'):
        k,loc=r['id'],r['locator']
        check(splits[k]==r['split'] and splits[k] in ('val','test'),k)
        check((k,loc) not in refs,loc)
        refs[k,loc]=r
        if k.startswith('B'):
            sh,area=loc.split('/')[1].split('!')
            check(sh==paths[k].stem,loc)
            val=[round(c.value,2) for c in books['TAB01'][sh][area][0]]
        elif k.startswith('H'):
            z,pair=loc.split('#')
            check(splits[z]==splits[k] and z[1:]==k[1:],loc)
            val=[float(texts[z][h]) for h in pair.split('+')]
        elif k in texts:
            val=texts[k][loc[1:]]
        elif k in docs:
            t,i,j=[int(n)-1 for n in re.findall(r'\d+',loc)]
            val=docs[k].tables[t].cell(i,j).text.strip()
        elif k=='X2':
            sheet,cell=loc.split('!')
            val=books[k][sheet][cell].value
        else:
            check(k=='F2' and loc=='PDF/pages',k)
            with pymupdf.open(paths[k]) as pdf:
                val=len(pdf)
        check(val==r['value'],(k,loc))
    check(Counter(r['status'] for r in refs.values())==dict(visual=14,proxy=294,source=77),'refs')
    questions=load('questions.json')
    check(len(set(q['id'] for q in questions))==len(questions)==16,'questions')
    for q in questions:
        check(q['evidence'] and q['expected'],q['id'])
        for k,loc in q['evidence']:
            check(refs[k,loc]['status']!='proxy' and q['split']==splits[k],q['id'])
    flags=load('disputes.json')
    check(len(flags)==9 and all(a['id'] in paths and a['action'] for a in flags),'disputes')
    print('Evidence OK: 28 hashes, 385 references, 16 question links, 9 disputes')


if __name__=='__main__':
    samples()
