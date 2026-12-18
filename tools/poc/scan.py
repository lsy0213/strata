from tools.poc.inputs import *
import cv2,numpy as np,time
from rapidocr_onnxruntime import RapidOCR
ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
for idx in range(1,6):
    key=f'IMG{idx:02}'
    im=cv2.imdecode(np.fromfile(source(key),np.uint8),1)
    def score(pic):
        r,_=ocr(cv2.resize(pic[:500],(1654,250)),use_cls=False)
        return sum(sum(c in '钻孔综合柱状图' for c in s)*q for _,s,q in r or [])
    scores=[score(im),score(im[::-1,::-1])]
    rot=scores[1]>scores[0]
    if rot: im=cv2.rotate(im,cv2.ROTATE_180)
    cv2.imwrite(str(out/f'{key}-head.jpg'),cv2.resize(im[:1750],(1654,875)))
    print(key,scores,rot,flush=True)
    rows=[]
    for y in range(0,len(im),1850):
        if y and len(im)-y<120:break
        tile=im[y:y+2050]
        start=time.perf_counter()
        r,_=ocr(tile,use_cls=False)
        rows.append(dict(y=y,height=len(tile),seconds=time.perf_counter()-start,boxes=r or []))
        save(key+'.json',dict(scores=scores,rotate=rot,tiles=rows))
