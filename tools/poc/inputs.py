from pathlib import Path
import hashlib,json
from strata.config import ROOT
config=ROOT/'s0/samples.json'
cfg=json.loads(config.read_text('utf8'))
root=Path(cfg['source_root']).resolve()
out=(config.parent/cfg['output_dir']).resolve()
if out.parent!=config.parent or out.is_relative_to(root): raise ValueError(out)

def source(key):
    item=next(i for i in cfg['samples'] if i['id']==key)
    p=(root/item['path']).resolve()
    if not p.is_relative_to(root) or hashlib.sha256(p.read_bytes()).hexdigest()!=item['sha256']:
        raise ValueError(key)
    return p

def save(name,data):
    (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=1),'utf8')
