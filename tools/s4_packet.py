"""Build a private, standalone annotation packet, outside the served site."""
import sys, json
from pathlib import Path
from PIL import Image, ImageOps
from strata.config import OUT, S1
from strata.ingest import manifest, source, load, digest

dest = OUT/'annotation'
dest.mkdir(exist_ok=True,parents=True)
files = manifest()
refs = load(S1/'reference.json')
data = {}
for k in ['B1','H1','B2','B3','H2']:
    with Image.open(source(files[k])) as pic:
        im = ImageOps.exif_transpose(pic)
        left = int(im.width*(.45 if k.startswith('H') else .40))
        right = int(im.width*(.6 if k.startswith('H') else .68))
        im.crop((left,0,right,im.height)).save(dest/(k+'.png'))
        data[k] = dict(left=left,sha=files[k]['sha256'],rows=[r for r in refs if r['id']==k])
html = Path(__file__).with_suffix('.html').read_text('utf-8-sig')
(dest/'index.html').write_text(html.replace('/*records*/',json.dumps(data,ensure_ascii=False))
    .replace('/*version*/',digest(S1/'reference.json')),encoding='utf8')
print('Independent packet',sum(len(x['rows']) for x in data.values()),'reference rows')
