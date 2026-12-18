import hashlib
import json
from pathlib import Path
from strata.config import ROOT, S0, S1, OUT, EXTRA_MANIFEST


def load(path):
    return json.loads(path.read_text('utf-8-sig'))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def manifest():
    path = S1/'manifest.json'
    if digest(path)!=load(S1/'freeze.json')['manifest.json']:
        raise ValueError('清单已变化')
    rows=load(path)
    if EXTRA_MANIFEST and EXTRA_MANIFEST.exists():
        extra=load(EXTRA_MANIFEST)
        if any(f['split']=='test' for f in extra):
            seal=EXTRA_MANIFEST.parent/'freeze.json'
            if not seal.exists() or load(seal).get('manifest_sha256')!=digest(EXTRA_MANIFEST):
                raise ValueError('新盲测清单未冻结或已变化')
        ids={r['id'] for r in rows}
        hashes={r['sha256'] for r in rows}
        for f in extra:
            if f['id'] in ids or f['sha256'] in hashes:
                raise ValueError('扩展清单与已登记原件重复')
            if f['split'] not in ('dev','val','test'):
                raise ValueError('无效扩展清单分组')
            ids.add(f['id']); hashes.add(f['sha256']); rows.append(f)
    return {f['id']:f for f in rows if f['split']!='excluded' and f['id'] not in ('Z1','Z2')}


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
        audit_path=OUT/(k+'-audit.json')
        if not audit_path.exists():
            audit_path=ROOT/'s4'/(k+'-audit.json')
        audit = load(audit_path)
        if audit['before']!=audit['after'] or audit['sha']!=digest(p):
            raise ValueError('请重新校验转档')
    return p


