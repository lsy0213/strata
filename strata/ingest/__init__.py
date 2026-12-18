import hashlib
import json
from pathlib import Path
from strata.config import ROOT, S0, S1, OUT


def load(path):
    return json.loads(path.read_text('utf-8-sig'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    path = S1/'manifest.json'
    if digest(path)!=load(S1/'freeze.json')['manifest.json']:
        raise ValueError('清单已变化')
    return {f['id']:f for f in load(path) if f['split']!='excluded' and f['id'] not in ('Z1','Z2')}


def source(f):
    p = Path(f['path'])
    if digest(p)!=f['sha256']:
        raise ValueError('原件已变化')
    return p


def converted(f, suffix):
    k = f['id']
    p = (S0 if f['split']=='dev' else S1)/(k+suffix)
    if f['split']!='dev' and digest(p)!=load(S1/'freeze.json')[p.name]:
        raise ValueError('转换件已变化')
    if suffix=='.docx':
        audit = load(OUT/(k+'-audit.json'))
        if audit['before']!=audit['after'] or audit['sha']!=digest(p):
            raise ValueError('请重新校验转档')
    return p


