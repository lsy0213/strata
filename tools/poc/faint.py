"""Second pass on the low contrast IMG03 numeric columns."""
from tools.poc.inputs import *
import cv2,numpy as np,time
from rapidocr_onnxruntime import RapidOCR
ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
im=cv2.imdecode(np.fromfile(source('IMG03'),np.uint8),0)
tiles=[]
for y in range(0,len(im),1850):
    a=im[y:y+2050,1670:2020]
    t=time.perf_counter()
    norm=cv2.divide(a,cv2.GaussianBlur(a,(0,0),9),scale=245)
    norm=np.clip((norm.astype(float)-245)*3+250,0,255).astype('uint8')
    boxes,_=ocr(cv2.cvtColor(norm,cv2.COLOR_GRAY2BGR),use_cls=False)
    for b,s,q in boxes or []:
        for p in b:p[0]+=1670
    tiles.append(dict(y=y,boxes=boxes or [],seconds=time.perf_counter()-t))
save('faint.json',dict(tiles=tiles))
