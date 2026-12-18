"""Identify the depth and thickness columns from the scanned header."""
import argparse
import json
import re
import time
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR

from strata.config import ROOT, OUT
from strata.ingest import manifest, source


def pdf_pages(path, ocr):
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


def number(text):
    text = text.strip().replace("。", ".").replace("·", ".").replace("．", ".")
    text = re.sub(r"\s+", "", text)
    if re.fullmatch(r"\d+\.\d{1,2}", text):
        return float(text)
    if re.fullmatch(r"\d{1,5}", text):
        return int(text) / 100
    return None


def peaks(pic, left, right):
    left, right = max(0, int(left)), min(pic.shape[1], int(right))
    band = pic[:, left:right]
    if band.size == 0:
        return []
    norm = cv2.divide(band, cv2.blur(band, (25, 25)), scale=235)
    scores = (235. - norm).clip(0).mean(axis=0)
    result = []
    for i in range(5, len(scores)-5):
        if scores[i] >= 5 and scores[i-5:i+6].max() == scores[i]:
            result.append((i+left, float(scores[i])))
    return result


def header(im, ocr):
    h, w = im.shape
    area = im[:min(h, int(w*.34))]
    matches = []
    for offset in range(0, w, 1200):
        piece = area[:, offset:offset+1500]
        found, _ = ocr(cv2.cvtColor(piece, cv2.COLOR_GRAY2BGR))
        for box, raw, confidence in found or []:
            text = re.sub(r"\s+", "", raw)
            match = re.search(r"(累深|深度|深)(层厚|厚度|厚)", text)
            if not match:
                continue
            points = np.asarray(box)
            left, top = points.min(axis=0)
            right, bottom = points.max(axis=0)
            width = (right-left)/len(text)
            x1 = offset + left + width*(match.start()+len(match[1])/2)
            x2 = x1 + width*(len(match[1])+len(match[2]))/2
            y = int((top+bottom)/2)
            if x2-x1 < 25:
                continue
            # The header strip includes the long table rules as well as the labels.
            p = peaks(im[max(0,y-30):min(h,y+650)], x1-2*(x2-x1), x2+2*(x2-x1))
            if not p:
                continue
            p = [(x,q) for x,q in p if q >= max(v for _,v in p)*.42]
            before = [x for x,_ in p if x<x1]
            middle = [x for x,_ in p if x1<x<x2]
            after = [x for x,_ in p if x>x2]
            if not before or not middle or not after:
                continue
            a,b,c = max(before), min(middle,key=lambda x:abs(x-(x1+x2)/2)), min(after)
            if min(b-a,c-b)<(x2-x1)*.5 or max(b-a,c-b)>2*(x2-x1):
                continue
            # Find the first horizontal table rule underneath the header.
            lo = int(bottom + (bottom-top)*.6)
            hi = min(h, lo + int(w*.09))
            band = im[lo:hi,a+3:c-3]
            norm = cv2.divide(band,cv2.blur(band,(25,25)),scale=235)
            dark = (norm<170).mean(axis=1)
            cuts = np.flatnonzero(dark>.48)
            start = int(lo+cuts[0]+3) if len(cuts) else int(bottom+(bottom-top)*2.5)
            matches.append((match[1]=="累深", float(confidence), (a,b,c), start, text))
    if not matches:
        raise ValueError("未识别出累深/层厚表头，需人工复核")
    _,_,rules,start,text = max(matches, key=lambda row:(row[0],row[1]))
    return rules,start,text


def grid(pic, base, prior):
    widths = (base[1]-base[0],base[2]-base[1])
    tolerance = max(9, min(widths)*.15)
    for anchor, radius in ((prior, max(widths)*.55),(base,max(widths)*1.8)):
        left, right = anchor[0]-radius, anchor[2]+radius
        p = peaks(pic,left,right)
        if not p:
            continue
        cutoff = max(5,max(s for _,s in p)*.17)
        p = [(x,s) for x,s in p if s>=cutoff]
        choices = []
        for a,sa in p:
            if abs(a-anchor[0])>radius:
                continue
            for b,sb in p:
                if abs(b-a-widths[0])>tolerance:
                    continue
                for c,sc in p:
                    if abs(c-b-widths[1])>tolerance:
                        continue
                    cost = abs(a-anchor[0])*.25+abs(b-a-widths[0])+abs(c-b-widths[1])
                    cost -= (sa+sb+sc)*.045
                    choices.append((cost,a,b,c))
        if choices:
            return tuple(min(choices)[1:])
    return None


def read_cell(piece, ocr, enlarge=False):
    if enlarge:
        piece = cv2.resize(piece,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        piece = cv2.createCLAHE(clipLimit=2.2,tileGridSize=(4,4)).apply(piece)
    else:
        piece = np.clip((piece.astype(float)-230)*2.5+255,0,255).astype("uint8")
    result,_ = ocr(cv2.cvtColor(piece,cv2.COLOR_GRAY2BGR),use_det=False,use_cls=False)
    text,confidence = result[0] if result else ("",0)
    return text,number(text),float(confidence)


def consistent(pair, previous):
    depth,thickness = pair
    if previous is None or depth is None or thickness is None or thickness<=0:
        return False
    return abs(Decimal(str(depth))-Decimal(str(previous))-Decimal(str(thickness)))<=Decimal(".01")


def read_rows(im, ocr, retry=True):
    h,w = im.shape
    base,start,label = header(im,ocr)
    rows,missing_bands = [],[]
    prior = base
    previous = 0
    for y in range(max(0,start-100),h-80,1850):
        tile = im[y:y+2050]
        rules = []
        for i in range(0,len(tile),410):
            rule = grid(tile[i:i+410],base,prior)
            rules.append(rule)
            if rule is None:
                missing_bands.append([y+i,y+min(i+410,len(tile))])
                prior=base
            else:
                prior=rule
        strip = np.full((len(tile),306),255,np.uint8)
        for i,rule in enumerate(rules):
            if rule is None:
                continue
            a,b,c=rule
            j=i*410
            for x,z,l,r in [(a,b,0,178),(b,c,182,306)]:
                col=tile[j:j+410,x+4:z-4]
                strip[j:j+len(col),l:r]=cv2.resize(col,(r-l,len(col)))
        norm=cv2.divide(strip,cv2.blur(strip,(21,21)),scale=230)
        ink=(norm<195).astype(np.uint8)
        ink[ink.sum(axis=1)>112]=0
        clean=ink-cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((50,1),np.uint8))
        lines=np.uint8((clean[:,:178].sum(axis=1)>7)[:,None])
        contours=cv2.findContours(cv2.dilate(lines,np.ones((7,1),np.uint8)),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
        spans=sorted((cv2.boundingRect(cnt) for cnt in contours),key=lambda box:box[1])
        for _,top,_,height in spans:
            mid=top+height//2
            if not (16<=height<=85 and start<y+mid<h-60):
                continue
            if (mid<100 and y>max(0,start-100)) or (mid>=1950 and y+2050<h):
                continue
            rule=rules[mid//410]
            if rule is None:
                continue
            a,b,c=rule
            parts=[norm[max(0,top-2):top+height+2,x:z] for x,z in [(0,178),(182,306)]]
            initial=[read_cell(piece,ocr) for piece in parts]
            if not any(v is not None for _,v,_ in initial):
                continue
            raw,values,conf=map(list,zip(*initial))
            first=dict(raw=raw.copy(),values=values.copy(),q=min(conf))
            attempts=[]
            if retry and not consistent(values,previous):
                attempts=[read_cell(piece,ocr,True) for piece in parts]
                # Select only an independently recognized pair that satisfies continuity.
                options=[]
                for left in [initial[0],attempts[0]]:
                    for right in [initial[1],attempts[1]]:
                        if consistent([left[1],right[1]],previous):
                            options.append((left,right))
                if options:
                    chosen=max(options,key=lambda pair:min(v[2] for v in pair))
                    raw,values,conf=map(list,zip(*chosen))
            issue="" if consistent(values,previous) else "累深差与层厚不符，待复核"
            rows.append(dict(box=[a,y+top,c,y+top+height],raw=raw,values=values,q=min(conf),
                             columns=rule,initial=first,retry=attempts,issue=issue))
            previous=values[0]
    rows.sort(key=lambda row:row["box"][1])
    gaps=[rows[i]["box"][1]-rows[i-1]["box"][1] for i in range(1,len(rows))]
    if gaps:
        median=float(np.median(gaps))
        for i,gap in enumerate(gaps,1):
            if gap>median*4:
                rows[i]["gap_warning"]="行距明显大于中位数，检查是否漏层"
    return rows,dict(columns=base,start=start,header=label,unlocated_bands=missing_bands)


def main():
    parser=argparse.ArgumentParser(description="自动识图；使用独立输出目录保留首轮结果")
    parser.add_argument("samples",nargs="+")
    parser.add_argument("--no-retry",action="store_true")
    args=parser.parse_args()
    if OUT == ROOT/"s4":
        parser.error("请设置 STRATA_OUTPUT_DIR 为实验目录，保留首轮结果")
    OUT.mkdir(parents=True,exist_ok=True)
    files=manifest()
    ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
    failures=[]
    for key in args.samples:
        f=files[key]
        if f["split"] not in ("dev","val"):
            parser.error(f"{key} 不在开发或验证组")
        path=source(f)
        t=time.time()
        if path.suffix.lower()==".pdf":
            data,meta=list(pdf_pages(path,ocr)),{}
        elif path.suffix.lower() in (".jpg",".jpeg"):
            im=cv2.imdecode(np.fromfile(path,np.uint8),0)
            try:
                data,meta=read_rows(im,ocr,not args.no_retry)
            except ValueError as exc:
                failures.append(key)
                (OUT/(key+'-failed.json')).write_text(json.dumps(dict(error=str(exc),algorithm='auto-header-v4',sha=f['sha256']),ensure_ascii=False),encoding='utf8')
                print(key,str(exc),flush=True)
                continue
        else:
            parser.error(f"{key} 不是支持的图像或 PDF")
        dest=OUT/(key+".json")
        temp=dest.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(sha=f["sha256"],rows=data,algorithm="auto-header-v4",
            meta=meta,seconds=time.time()-t),ensure_ascii=False),encoding="utf8")
        temp.replace(dest)
        failed=OUT/(key+'-failed.json')
        if failed.exists():
            failed.unlink()
        print(key,len(data),meta,time.time()-t,flush=True)

    if failures:
        raise SystemExit(1)

if __name__=="__main__":
    main()
