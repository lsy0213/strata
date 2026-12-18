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
from strata.validate.sequence import consistent,choose


ALGORITHM = 'auto-header-v12'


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


def header(im, ocr, tiled=False):
    h, w = im.shape
    matches = []
    if tiled:
        # With a wide crop the detector rescales faint characters below a readable size.
        regions = ((x,y,950,480) for y in range(0,min(h,int(w*.4)),300)
                   for x in range(0,w,650))
    else:
        regions = ((x,0,1500,min(h,int(w*.34))) for x in range(0,w,1200))
    for offset,vertical,width_limit,height_limit in regions:
        piece = im[vertical:vertical+height_limit,offset:offset+width_limit]
        found, _ = ocr(cv2.cvtColor(piece, cv2.COLOR_GRAY2BGR))
        for box, raw, confidence in found or []:
            text = re.sub(r"\s+", "", raw)
            match = re.search(r"(累深|深度|深)(层厚|厚度|厚)", text)
            if not match:
                continue
            points = np.asarray(box)
            left, top = points.min(axis=0)
            right, bottom = points.max(axis=0)
            top += vertical
            bottom += vertical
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
            strength=max(q for _,q in p)
            d=x2-x1
            viable=[(x,q) for x,q in p if q>=strength*.16]
            best=[]
            for a,sa in viable:
                if not x1-d*1.3<a<x1:
                    continue
                for b,sb in viable:
                    if not x1<b<x2 or not .75*d<b-a<1.95*d:
                        continue
                    for c,sc in viable:
                        if not x2<c<x2+d*1.3 or not .5*d<c-b<1.5*d:
                            continue
                        ratio=(b-a)/(c-b)
                        if not .85<=ratio<=1.85:
                            continue
                        cost=(abs((a+b)/2-x1)+abs((b+c)/2-x2))/d
                        cost+=abs(ratio-1.45)*.18
                        cost-=.45*(sa+sb+sc)/strength
                        best.append((cost,a,b,c))
            if not best:
                continue
            _,a,b,c=min(best)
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
    return rules,start,'局部表头:'+text if tiled else text


def stacked_header(im, ocr):
    """Find two adjacent labels whose first and last characters occupy separate rows."""
    h, w = im.shape
    matches = []
    for y in range(0, min(h, int(w*.34)), 500):
        area = im[y:y+800]
        for x in range(0, w, 900):
            piece = area[:, x:x+1200]
            found, _ = ocr(cv2.cvtColor(piece, cv2.COLOR_GRAY2BGR), use_cls=False)
            labels = []
            for box, raw, confidence in found or []:
                label = re.sub(r"\s+", "", raw)
                if label not in ('深厚', '度度') or confidence < .65:
                    continue
                left, top = np.min(box, axis=0)
                right, bottom = np.max(box, axis=0)
                pitch = (right-left)/2
                labels.append((label, x+left, x+right,
                               y+(top+bottom)/2, y+bottom, pitch))
            for label, left, right, y1, _, _ in labels:
                if label != '深厚':
                    continue
                for suffix, lower_left, lower_right, y2, bottom, pitch in labels:
                    if (suffix != '度度' or pitch < 25 or not .4*pitch < y2-y1 < 3*pitch
                            or abs(left-lower_left) > pitch*.5 or right < lower_right-pitch*.5):
                        continue
                    # The first OCR box can include ink from the adjacent column.
                    # The two suffix glyphs usually have clear space on either side.
                    x1,x2 = lower_left+pitch/2,lower_right-pitch/2
                    lines = peaks(im[int(y1):min(h, int(bottom+pitch*4))],
                                  x1-pitch*1.5, x2+pitch*1.5)
                    # A real rule persists through both label rows and the body.
                    # Glyph strokes can form peaks too, especially on clean digital exports.
                    floor = max((strength for _,strength in lines),default=0)*.45
                    boundaries = [z for z,strength in lines if strength>=floor]
                    left = [z for z in boundaries if z < x1-pitch*.1]
                    middle = [z for z in boundaries if x1+pitch*.1 < z < x2-pitch*.1]
                    right = [z for z in boundaries if z > x2+pitch*.1]
                    if not (left and middle and right):
                        continue
                    a,b,c = max(left), min(middle, key=lambda z: abs(z-(x1+x2)/2)), min(right)
                    lo,hi = int(bottom),min(h,int(bottom+pitch*3))
                    band = im[lo:hi,a+3:c-3]
                    norm = cv2.divide(band, cv2.blur(band, (25,25)), scale=235)
                    cuts = np.flatnonzero((norm<170).mean(axis=1) > .65)
                    if len(cuts):
                        start = lo+int(cuts[0])+3
                        rules = grid(im[start:start+410],(a,b,c),(a,b,c))
                        if rules is not None:
                            matches.append((start,rules))
        if matches:
            start,rules = min(matches)
            return rules,start,'深度 / 厚度（分行）'
    raise ValueError('未找到分行的深度与厚度表头')


def locate_header(im, ocr, templates):
    try:
        return im,header(im,ocr),0
    except ValueError:
        pass
    if templates is not None:
        try:
            return im,template_header(im,ocr,templates()),0
        except ValueError:
            pass
    turned = cv2.rotate(im, cv2.ROTATE_180)
    try:
        return turned,header(turned,ocr),180
    except ValueError:
        pass
    for image, rotation in ((im,0),(turned,180)):
        try:
            return image,stacked_header(image,ocr),rotation
        except ValueError:
            pass
        try:
            return image,header(image,ocr,tiled=True),rotation
        except ValueError:
            pass
    raise ValueError('无法定位累深与层厚表头，需人工复核')


def header_features(im):
    ratio = 1600/im.shape[1]
    image = cv2.resize(im[:int(im.shape[1]*.35)], None, fx=ratio, fy=ratio)
    image = cv2.createCLAHE(clipLimit=3,tileGridSize=(8,8)).apply(image)
    points, desc = cv2.SIFT_create(nfeatures=5000,contrastThreshold=.015).detectAndCompute(image,None)
    return ratio,points,desc


def template_header(im, ocr, templates):
    ratio,points,desc=header_features(im)
    candidates=[]
    if desc is None:
        raise ValueError("表头太模糊，缺少可配准特征")
    matcher=cv2.BFMatcher()
    for key,image,base,start in templates:
        factor,old_points,old_desc=header_features(image)
        if old_desc is None:
            continue
        pairs=[a for a,b in matcher.knnMatch(old_desc,desc,k=2) if a.distance<b.distance*.72]
        if len(pairs)<12:
            continue
        x=np.float32([old_points[a.queryIdx].pt for a in pairs])
        y=np.float32([points[a.trainIdx].pt for a in pairs])
        mat,mask=cv2.estimateAffine2D(x,y,method=cv2.RANSAC,ransacReprojThreshold=3,maxIters=5000)
        if mat is None or mask.sum()<12:
            continue
        inliers=x[mask.ravel()==1]
        if np.ptp(inliers[:,0])<480:
            continue
        inferred=cv2.transform(np.float32([[[z*factor,start*factor] for z in base]]),mat)[0]/ratio
        rules=tuple(int(v) for v in inferred[:,0])
        start_y=int(np.median(inferred[:,1]))
        if not (0<rules[0]<rules[1]<rules[2]<im.shape[1] and 0<start_y<im.shape[0]):
            continue
        widths=np.diff(rules)
        if not 1.1<widths[0]/widths[1]<1.85:
            continue
        snap=grid(im[start_y+150:start_y+1000],rules,rules)
        if snap is None:
            continue
        # Verify the transferred template on actual pixels. No answer table is involved.
        patch=im[start_y:start_y+1600,snap[0]:snap[2]]
        enhanced=contrast(patch)
        found,_=ocr(cv2.cvtColor(enhanced,cv2.COLOR_GRAY2BGR))
        numeric=sum(bool(re.search(r"\d",text)) for _,text,_ in found or [])
        candidates.append((numeric,int(mask.sum()),snap,start_y,key))
    if not candidates:
        raise ValueError("未识别出表头，且本地开发模板无法配准")
    count,_,rules,start,key=max(candidates)
    if count<3:
        raise ValueError("表头模板配准后缺少数值证据，需人工复核")
    return rules,start,"开发模板:"+key


def contrast(piece):
    norm=cv2.divide(piece,cv2.GaussianBlur(piece,(0,0),9),scale=245)
    return np.clip((norm.astype(float)-245)*4+250,0,255).astype("uint8")


def grid(pic, base, prior):
    widths = (base[1]-base[0],base[2]-base[1])
    tolerance = max(9, min(widths)*.15)
    for anchor, radius in ((prior, max(widths)*.45),(base,max(widths)*.9)):
        left, right = anchor[0]-radius, anchor[2]+radius
        p = peaks(pic,left,right)
        if not p:
            continue
        cutoff = max(5,max(s for _,s in p)*.17)
        p = [(x,s) for x,s in p if s>=cutoff]
        choices = []
        for a,sa in p:
            if abs(a-anchor[0])>radius or abs(a-prior[0])>max(widths)*.75:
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
    if enlarge==2:
        piece=cv2.resize(np.clip((piece.astype(float)-230)*4+255,0,255).astype('uint8'),None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        piece=cv2.copyMakeBorder(piece,5,5,8,8,cv2.BORDER_CONSTANT,value=255)
    elif enlarge:
        piece = cv2.resize(piece,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        piece = cv2.createCLAHE(clipLimit=2.2,tileGridSize=(4,4)).apply(piece)
    else:
        piece = np.clip((piece.astype(float)-230)*2.5+255,0,255).astype("uint8")
    result,_ = ocr(cv2.cvtColor(piece,cv2.COLOR_GRAY2BGR),use_det=False,use_cls=False)
    text,confidence = result[0] if result else ("",0)
    return text,number(text),float(confidence)


def read_rows(im, ocr, retry=True, templates=None):
    im,(base,start,label),rotation = locate_header(im,ocr,templates)
    h,w = im.shape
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
        strong,weak=[],[]
        for threshold in (195,215):
            ink=(norm<threshold).astype(np.uint8)
            ink[ink.sum(axis=1)>112]=0
            clean=ink-cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((50,1),np.uint8))
            left,right=clean[:,:178].sum(axis=1),clean[:,182:].sum(axis=1)
            signal=left>7 if threshold==195 else (left>5)&(right>4)
            lines=np.uint8(signal[:,None])
            contours=cv2.findContours(cv2.dilate(lines,np.ones((7,1),np.uint8)),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
            found=[cv2.boundingRect(cnt) for cnt in contours]
            if threshold==195:
                strong=[(b[1],b[3],0) for b in found if 16<=b[3]<=85]
            else:
                weak=[(b[1],b[3],1) for b in found if 12<=b[3]<=85
                      and not any(abs(b[1]+b[3]/2-y-h/2)<max(h,b[3])*.6 for y,h,_ in strong)]
        spans=strong+weak
        # Very faint numbers may disappear while their layer separator remains visible.
        horizontal=cv2.morphologyEx(np.uint8(norm<226),cv2.MORPH_OPEN,np.ones((1,35),np.uint8))
        strength=horizontal.sum(axis=1)
        ys=np.flatnonzero(strength>70)
        groups=np.split(ys,np.where(np.diff(ys)>2)[0]+1)
        for group in groups:
            if not len(group):
                continue
            bottom=int(group[np.argmax(strength[group])])
            if bottom<36:
                continue
            top=bottom-36
            if any(abs(top+17-y0-h0/2)<max(18,h0*.65) for y0,h0,_ in spans):
                continue
            if not (start<y+top and y+bottom<h-60):
                continue
            spans.append((top,34,2))
        spans.sort()
        for top,height,is_weak in spans:
            mid=top+height//2
            if not (start<y+mid<h-60):
                continue
            if (mid<100 and y>max(0,start-100)) or (mid>=1950 and y+2050<h):
                continue
            rule=rules[mid//410]
            if rule is None:
                continue
            a,b,c=rule
            parts=[norm[max(0,top-2):top+height+2,x:z] for x,z in [(0,178),(182,306)]]
            initial=[read_cell(piece,ocr,2 if is_weak else False) for piece in parts]
            if not any(v is not None for _,v,_ in initial):
                is_weak=2
            raw,values,conf=map(list,zip(*initial))
            first=dict(raw=raw.copy(),values=values.copy(),q=min(conf))
            attempts=[]
            extra=[]
            if retry and not consistent(values,previous):
                attempts=[read_cell(piece,ocr,True) for piece in parts]
                extra=[read_cell(piece,ocr,2) for piece in parts]
                # Select only an independently recognized pair that satisfies continuity.
                options=[]
                for left in [initial[0],attempts[0],extra[0]]:
                    for right in [initial[1],attempts[1],extra[1]]:
                        if consistent([left[1],right[1]],previous):
                            options.append((left,right))
                if options:
                    chosen=max(options,key=lambda pair:min(v[2] for v in pair))
                    raw,values,conf=map(list,zip(*chosen))
            if is_weak==1 and not all(v is not None for v in values):
                is_weak=2
            issue="" if consistent(values,previous) else "累深差与层厚不符，待复核"
            rows.append(dict(box=[a,y+top,c,y+top+height],raw=raw,values=values,q=min(conf),
                             columns=rule,initial=first,retry=attempts,alternate=extra,weak=is_weak,issue=issue))
            previous=values[0]
    rows.sort(key=lambda row:row["box"][1])
    primary=[r for r in rows if r['weak']!=2]
    potential=[]
    for r in rows:
        if r['weak']!=2:
            continue
        y=r['box'][1]
        before=[x for x in primary if x['box'][1]<y]
        after=[x for x in primary if x['box'][1]>y]
        previous=before[-1]['values'][0] if before else 0
        if not after or previous is None:
            continue
        depth,thickness=after[0]['values']
        if depth is None or thickness is None or depth-previous-thickness<=.011:
            continue
        r['supplementary']=True
        r['issue']="相邻累深提示可能漏层，待补读"
        potential.append(r)
    ordered=sorted(primary+potential,key=lambda row:row['box'][1])
    selected=choose(ordered)
    rows=[]
    unresolved=[]
    previous=0
    for row,pair in zip(ordered,selected):
        if pair is None:
            unresolved.append(row)
            continue
        row['values']=list(pair)
        if row.get('supplementary'):
            row['recovered_from_rule']=True
            row['supplementary']=False
        row['issue']='' if consistent(pair,previous) else '累深差与层厚不符，待复核'
        previous=pair[0]
        rows.append(row)
    gaps=[rows[i]["box"][1]-rows[i-1]["box"][1] for i in range(1,len(rows))]
    if gaps:
        median=float(np.median(gaps))
        for i,gap in enumerate(gaps,1):
            if gap>median*4:
                rows[i]["gap_warning"]="行距明显大于中位数，检查是否漏层"
    if not rows:
        raise ValueError('找到表头但未获得分层数值，需人工复核')
    return rows,dict(columns=base,start=start,header=label,rotation=rotation,
                     image_size=[w,h],unlocated_bands=missing_bands,supplementary=unresolved)


def main():
    parser=argparse.ArgumentParser(description="自动识图；使用独立输出目录保留首轮结果")
    parser.add_argument("samples",nargs="+")
    parser.add_argument("--no-retry",action="store_true")
    parser.add_argument("--blind",action="store_true",help="仅运行已冻结的新盲测编号，一次性输出")
    args=parser.parse_args()
    if OUT == ROOT/"s4":
        parser.error("请设置 STRATA_OUTPUT_DIR 为实验目录，保留首轮结果")
    OUT.mkdir(parents=True,exist_ok=True)
    files=manifest()
    ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
    failures=[]
    for key in args.samples:
        f=files[key]
        if args.blind:
            if f['split']!='test' or not f.get('blind'):
                parser.error(f"{key} 不是新冻结盲测样本")
            if (OUT/(key+'.json')).exists() or (OUT/(key+'-failed.json')).exists():
                parser.error(f"{key} 已有首次盲测输出，禁止覆盖")
        elif f["split"] not in ("dev","val"):
            parser.error(f"{key} 不在开发或验证组")
        path=source(f)
        def templates():
            result=[]
            for other,desc in files.items():
                if other==key or desc['split']!='dev' or Path(desc['path']).suffix.lower() not in ('.jpg','.jpeg'):
                    continue
                image=cv2.imdecode(np.fromfile(source(desc),np.uint8),0)
                try:
                    base,start,_=header(image,ocr)
                except ValueError:
                    continue
                result.append((other,image,base,start))
            return result
        t=time.time()
        if path.suffix.lower()==".pdf":
            data,meta=list(pdf_pages(path,ocr)),{}
        elif path.suffix.lower() in (".jpg",".jpeg"):
            im=cv2.imdecode(np.fromfile(path,np.uint8),0)
            try:
                if im is None:
                    raise ValueError('无法解码柱状图原件')
                data,meta=read_rows(im,ocr,not args.no_retry,templates)
            except ValueError as exc:
                failures.append(key)
                (OUT/(key+'-failed.json')).write_text(json.dumps(dict(error=str(exc),algorithm=ALGORITHM,sha=f['sha256']),ensure_ascii=False),encoding='utf8')
                print(key,str(exc),flush=True)
                continue
        else:
            parser.error(f"{key} 不是支持的图像或 PDF")
        dest=OUT/(key+".json")
        temp=dest.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(sha=f["sha256"],rows=data,algorithm=ALGORITHM,
            meta=meta,seconds=time.time()-t),ensure_ascii=False),encoding="utf8")
        temp.replace(dest)
        failed=OUT/(key+'-failed.json')
        if failed.exists():
            failed.unlink()
        print(key,len(data),{k:(len(v) if k=='supplementary' else v) for k,v in meta.items()},time.time()-t,flush=True)

    if failures:
        raise SystemExit(1)

if __name__=="__main__":
    main()
