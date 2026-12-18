from tools.poc.inputs import *
import time,sys,os,io,base64,re
mode=sys.argv[1]
start=time.perf_counter()
if mode=='api':
    import winreg
    from openai import OpenAI
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,'Environment') as reg:
        secret=winreg.QueryValueEx(reg,'DEEPSEEK_API_KEY')[0]
    client=OpenAI(api_key=secret,base_url='https://api.deepseek.com',max_retries=0,timeout=80)
    model='deepseek-flash'
elif mode=='text':
    import torch,transformers
    torch.set_num_threads(4)
    model='unsloth/Qwen3.5-0.8B'
    tok=transformers.AutoTokenizer.from_pretrained(model,local_files_only=True)
    lm=transformers.AutoModelForCausalLM.from_pretrained(model,local_files_only=True,dtype=torch.float32).eval()
else:
    from rapidocr_onnxruntime import RapidOCR
    import numpy as np
    model='rapidocr-onnxruntime 1.4.4'
    ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
from PIL import Image,ImageOps
im=ImageOps.exif_transpose(Image.open(source('IMG01')))
tests=[]
from openpyxl import load_workbook
sheet = load_workbook(source("TAB01"), read_only=True, data_only=True)[source("IMG01").stem]
proxy_values = [str(round(float(row[2]),2)) for row in list(sheet.values)[1:4]]
for y,ans in zip((810,936,1056),proxy_values):
    tests.append(('vision','读出此图的累深数值，只输出一个数字，保留两位小数。',ans,im.crop((1805,y-34,1922,y+25))))
for label in ['F01 H=3.5m∠45°','F02 H=6.2m∠55°','F03 H=1.2m∠30°']:
    tests.append(('extract',f'断层标注 {label}。只输出断层落差的数字，不带单位。',label.split('=')[1].split('m')[0],None))
for question,ans in [('第二层岩石名称是什么','细砂岩'),('第三层累深多少米','23.50'),('第四层岩石名称是什么','资料不足')]:
    tests.append(('qa','仅据片段回答，直接输出名称或数字，不带单位。无证据只输出资料不足。片段：示例孔 第一层表土，第二层细砂岩，第三层粉砂岩累深23.50米。问题：'+question,ans,None))
result=dict(model=model,load=time.perf_counter()-start,items=[])
for i,(task,prompt,gold,image) in enumerate(tests):
    if mode!='api' and (mode=='ocr')!=(image is not None):continue
    t=time.perf_counter()
    usage=None
    if mode=='api':
        content=prompt
        if image:
            buf=io.BytesIO()
            image.save(buf,format='PNG')
            content=[dict(type='text',text=prompt),dict(type='image_url',image_url=dict(url='data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()))]
        resp=client.chat.completions.create(model=model,messages=[dict(role='user',content=content)],temperature=0,max_tokens=512,extra_body={'thinking':{'type':'disabled'}})
        usage=resp.usage.model_dump()
        pred=resp.choices[0].message.content or ''
        result['resolved']=resp.model
    elif mode=='ocr':
        pred=ocr(np.asarray(image.convert('RGB')),use_det=False,use_cls=False)[0][0][0]
    else:
        s=tok.apply_chat_template([dict(role='user',content=prompt)],tokenize=False,add_generation_prompt=True,enable_thinking=False)
        x=tok(s,return_tensors='pt')
        with torch.inference_mode(): y=lm.generate(**x,max_new_tokens=24,do_sample=False)
        pred=tok.decode(y[0,x.input_ids.shape[1]:],skip_special_tokens=True)
    pred=pred.strip()
    ok=pred==gold or (bool(re.fullmatch(r'\d+(?:\.\d+)?',pred)) and gold[0].isdigit() and float(pred)==float(gold))
    result['items'].append(dict(i=i,task=task,answer=pred,expected=gold,ok=ok,seconds=time.perf_counter()-t,usage=usage))
    print(i,pred[:35],ok,flush=True)
    save('bench-'+mode+'.json',result)
