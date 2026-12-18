"""Refine uncertain development rows locally, without network or new reference values."""
import argparse
import json
import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from strata.config import OUT
from strata.ingest import manifest,source
from strata.parse.ocr import read_cell,contrast
from strata.validate.sequence import choose,dismiss_no_gap


def refine(sample,blind=False):
    f=manifest()[sample]
    if blind:
        if f['split']!='test' or not f.get('blind'):
            raise ValueError('不是新冻结盲测样本')
        marker=OUT/(sample+'-local-refine.done')
        if marker.exists():
            raise ValueError('本次正式本地增强已经完成')
    elif f['split'] not in ('dev','val'):
        raise ValueError('仅开发验证图')
    prediction=OUT/(sample+'.json')
    vision=OUT/(sample+'-vision.json')
    payload=json.loads((vision if vision.exists() else prediction).read_text('utf8'))
    if blind and vision.exists():
        backup=OUT/(sample+'-vision-before-refine.json')
        if not backup.exists():
            backup.write_bytes(vision.read_bytes())
    combined=sorted(payload['rows']+payload['meta'].get('supplementary',[]),key=lambda r:r['box'][1])
    image=cv2.imdecode(np.fromfile(source(f),np.uint8),0)
    if payload['meta'].get('rotation') == 180:
        image=cv2.rotate(image,cv2.ROTATE_180)
    ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
    for row in combined:
        row['ocr_before_refine']=row['values']
        row['values']=row.get('vision_values',row['values'])
        if not row.get('supplementary'):
            continue
        a,y,c,z=row['box']
        b=row.get('columns',[a,(a+c)//2,c])[1]
        nearby=[q for q in combined if not q.get('supplementary') and abs(q['box'][1]-y)<280]
        rules=[q.get('columns',[q['box'][0],(q['box'][0]+q['box'][2])//2,q['box'][2]]) for q in nearby]
        if rules:
            a=min([a]+[r[0] for r in rules if abs(r[0]-a)<35])
            b=int(np.median([b]+[r[1] for r in rules if abs(r[1]-b)<35]))
            c=min([c]+[r[2] for r in rules if abs(r[2]-c)<35])
        top=max([max(0,y-15)]+[q['box'][3]+2 for q in nearby if q['box'][3]<=y])
        bottom=min([z+15]+[q['box'][1]-2 for q in nearby if q['box'][1]>=z])
        if not a<b<c or bottom-top<12:
            continue
        attempts=[]
        for mode in (0,1,2):
            pair=[]
            for left,right in ((a,b),(b,c)):
                cell=image[top:bottom,left+2:right-2]
                norm=cv2.divide(cell,cv2.blur(cell,(21,21)),scale=230)
                if mode==2:
                    cell=contrast(cell)
                    norm=cv2.copyMakeBorder(cell,3,3,5,5,cv2.BORDER_CONSTANT,value=255)
                pair.append(read_cell(norm,ocr,mode))
            attempts.append(pair)
        row['local_refine']=attempts
        row['refine_box']=[a,top,c,bottom]
    selected=dismiss_no_gap(combined,choose(combined,visual=True))
    payload['rows']=[]
    unresolved=[]
    dismissed=list(payload['meta'].get('dismissed',[]))
    for row,pair in zip(combined,selected):
        if pair is None:
            if row.get('dismissed_reason'):
                dismissed.append(row)
            else:
                unresolved.append(row)
            continue
        row['vision_values']=list(pair)
        payload['rows'].append(row)
    payload['meta']['supplementary']=unresolved
    payload['meta']['dismissed']=dismissed
    vision.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf8')
    if blind:
        marker.write_text(payload['sha'],encoding='utf8')
    print(sample,len(payload['rows']),'疑似',len(unresolved),'误检待核',len(dismissed),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('samples',nargs='+')
    parser.add_argument('--blind',action='store_true')
    args=parser.parse_args()
    for k in args.samples:
        refine(k,args.blind)
