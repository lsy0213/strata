"""Offline recognizer. Only opens manifest sources, never comparison tables."""
import hashlib, json, sys, time, re
from pathlib import Path
import cv2
import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR

from strata.config import ROOT as root, OUT as out
out.mkdir(exist_ok=True)
files = {f['id']: f for f in json.loads((root/'s1/manifest.json').read_text('utf-8-sig'))}
ocr = RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1)


def pdf_pages(path):
    with pymupdf.open(path) as doc:
        for page in doc:
            words = page.get_text('words')
            if len(words) > 12 and '�' not in page.get_text() and not page.get_images():
                yield [[list(w[:4]), w[4], 1] for w in words]
                continue
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
            result, _ = ocr(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3))
            yield [[[min(x)/2, min(y)/2, max(x)/2, max(y)/2], s, q]
                   for b, s, q in result or [] for x, y in [list(zip(*b))]]


def grid(pic, huayang, prior):
    """Find three vertical rules around the numeric pair, tracking lateral drift."""
    widths = (177,118) if huayang else (120,82)
    band = pic[:, prior-340:prior+430]
    norm = cv2.divide(band, cv2.blur(band,(25,25)), scale=235)
    scores = (235.-norm).clip(0).mean(axis=0)
    peaks = [i for i,v in enumerate(scores) if 5<i<len(scores)-5 and v>6
             and scores[i-5:i+6].max()==v]
    choices = [(abs(a-340)*.16 + abs(b-a-widths[0])+abs(c-b-widths[1]),a,b,c)
               for a in peaks for b in peaks if abs(b-a-widths[0])<15
               for c in peaks if abs(c-b-widths[1])<15]
    if not choices or min(choices)[0]>30:
        return [prior,prior+widths[0],prior+sum(widths)]
    return [x+prior-340 for x in min(choices)[1:]]


def read_rows(im, huayang, start):
    h,w = im.shape
    # Approximate column starts registered visually from the header, in EXIF-corrected pixels.
    rows = []
    for y in range(0,h-250,1850):
        tile = im[y:y+2050]
        rules = []
        for i in range(0,len(tile),410):
            a,b,c = grid(tile[i:i+410],huayang,start)
            rules.append((a,b,c))
            start = a
        # Rectify each pair locally before line detection.
        strip = np.full((len(tile),306),255,np.uint8)
        for i,(a,b,c) in enumerate(rules):
            j = i*410
            for x,z,l,r in [(a,b,0,178),(b,c,182,306)]:
                col = tile[j:j+410,x+4:z-4]
                strip[j:j+len(col),l:r] = cv2.resize(col,(r-l,len(col)))
        norm = cv2.divide(strip,cv2.blur(strip,(21,21)),scale=230)
        ink = (norm < (160 if huayang else 202)).astype(np.uint8)
        ink[ink.sum(axis=1)>112] = 0
        clean = ink-cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((50,1),np.uint8))
        lines = np.uint8((clean[:,:178].sum(axis=1)>7)[:,None])
        spans = cv2.boundingRect
        for cnt in cv2.findContours(cv2.dilate(lines,np.ones((7,1),np.uint8)),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            _,top,_,height = spans(cnt)
            mid = top+height//2
            if not (16<=height<=66 and (1250 if huayang else 735)<y+mid<h-250): continue
            if mid<100 and y or mid>=1950 and y+2050<h: continue
            values,raw,conf = [],[],[]
            for x,z in [(0,178),(182,306)]:
                piece = norm[max(0,top-2):top+height+2,x:z]
                pic = np.clip((piece.astype(float)-230)*2.5+255,0,255).astype('uint8')
                res,_ = ocr(cv2.cvtColor(pic,cv2.COLOR_GRAY2BGR), use_det=False,use_cls=False)
                s,q = res[0] if res else ('',0)
                raw.append(s)
                conf.append(float(q))
                digits = re.sub(r'[ .。·,，¥￥]','',s)
                values.append(int(digits)/100 if re.fullmatch(r'\d{3,5}',digits) else None)
            if not any(values): continue
            a,b,c = rules[mid//410]
            rows.append(dict(box=[a,y+top,c,y+top+height],raw=raw,values=values,q=min(conf)))
    return sorted(rows,key=lambda r:r['box'][1])


for key in sys.argv[1:]:
    f = files[key]
    assert key.startswith('IMG') or key in ('B1','H1','B2','B3','H2','F2')
    path = Path(f['path'])
    assert hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256']
    dest = out/(key+'.json')
    if dest.exists() and f['split']=='test': continue
    t = time.time()
    if key=='F2':
        data = list(pdf_pages(path))
    else:
        im = cv2.imdecode(np.fromfile(path,np.uint8),0)
        anchors = dict(B1=1775,B2=1760,B3=1670,H1=3505,H2=3485,
                       IMG01=1800,IMG02=1645,IMG03=1740,IMG04=1620,IMG05=1780)
        data = read_rows(im,key.startswith('H'),anchors[key])
    temp = dest.with_suffix('.tmp')
    temp.write_text(json.dumps(dict(sha=f['sha256'],rows=data,seconds=time.time()-t),ensure_ascii=False),encoding='utf8')
    temp.replace(dest)
    print(key,len(data),time.time()-t,flush=True)
