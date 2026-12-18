"""Optional second-stage visual retry for validation/development rows."""
import argparse
import base64
import io
import json
import os
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageOps
from strata.config import OUT, ROOT
from strata.ingest import manifest, source
from strata.validate.sequence import choose


def key():
    value=os.environ.get("DEEPSEEK_API_KEY")
    if value:
        return value
    if os.name=="nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,"Environment") as reg:
            return winreg.QueryValueEx(reg,"DEEPSEEK_API_KEY")[0]
    raise ValueError("请在本机配置 DEEPSEEK_API_KEY")


def local_reader():
    import torch
    from transformers import AutoProcessor, AutoModelForImageTextToText
    torch.set_num_threads(4)
    model_name="unsloth/Qwen3.5-0.8B"
    processor=AutoProcessor.from_pretrained(model_name,local_files_only=True)
    model=AutoModelForImageTextToText.from_pretrained(model_name,local_files_only=True,dtype=torch.float32).eval()
    def read(crop):
        messages=[{"role":"user","content":[{"type":"image","image":crop},
            {"type":"text","text":"读取图片中从左到右的两个数字，只回复 JSON 数组 [数字, 数字]，不清楚则用 null。"}]}]
        inputs=processor.apply_chat_template(messages,add_generation_prompt=True,tokenize=True,
            return_dict=True,return_tensors="pt",enable_thinking=False)
        with torch.inference_mode():
            ids=model.generate(**inputs,max_new_tokens=48,do_sample=False)
        result=processor.batch_decode(ids[:,inputs["input_ids"].shape[1]:],skip_special_tokens=True)[0].strip()
        return result,model_name
    return read


def run(sample, limit, provider, blind=False):
    if OUT==ROOT/"s4":
        raise ValueError("请指定实验输出目录")
    f=manifest()[sample]
    if blind:
        if f['split']!='test' or not f.get('blind'):
            raise ValueError('不是新冻结盲测样本')
        if (OUT/(sample+'-vision.json')).exists():
            raise ValueError('盲测视觉结果已生成，禁止覆盖')
    elif f["split"] not in ("dev","val"):
        raise ValueError("仅允许开发和验证样本")
    path=OUT/(sample+".json")
    payload=json.loads(path.read_text("utf8"))
    if payload["sha"]!=f["sha256"]:
        raise ValueError("预测来源指纹不一致")
    if provider=="local":
        read_local=local_reader()
    else:
        from openai import OpenAI
        client=OpenAI(api_key=key(),base_url="https://api.deepseek.com",max_retries=0,timeout=60)
    calls,reused=0,0
    checkpoint=OUT/(sample+"-vision-checkpoint.json")
    progress={"sha":payload["sha"],"algorithm":payload["algorithm"],"provider":provider,"rows":{}}
    if checkpoint.exists():
        progress=json.loads(checkpoint.read_text("utf8"))
        if (progress["sha"],progress["algorithm"],progress["provider"])!=(payload["sha"],payload["algorithm"],provider):
            raise ValueError("视觉补救检查点版本不符")
    Image.MAX_IMAGE_PIXELS=200_000_000
    combined=sorted(payload["rows"]+payload.get("meta",{}).get("supplementary",[]),key=lambda row:row["box"][1])
    with Image.open(source(f)) as picture:
        image=ImageOps.exif_transpose(picture)
        if payload.get('meta',{}).get('rotation') == 180:
            image=image.transpose(Image.Transpose.ROTATE_180)
        for row in combined:
            if not row.get("issue"):
                continue
            token=",".join(map(str,row["box"]))
            cached=progress["rows"].get(token)
            if cached and "values" in cached:
                row["vision"]=cached
                reused+=1
                continue
            if calls>=limit:
                continue
            a,y,c,z=row["box"]
            crop=image.crop((a+3,max(0,y-3),c-3,z+3)).convert("RGB")
            crop=crop.resize((crop.width*2,crop.height*2))
            buf=io.BytesIO()
            crop.save(buf,format="PNG")
            content=[{"type":"text","text":"读从左到右的两个数字，单位米。保留图中小数点。只输出 JSON 数组 [数字, 数字]，不要推算，无法读出用 null。"},
                {"type":"image_url","image_url":{"url":"data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()}}]
            calls+=1
            failure=None
            try:
                if provider=="local":
                    raw,model_name=read_local(crop)
                else:
                    reply=client.chat.completions.create(model="deepseek-flash",messages=[{"role":"user","content":content}],temperature=0,max_tokens=80,extra_body={"thinking":{"type":"disabled"}})
                    raw,model_name=(reply.choices[0].message.content or "").strip(),reply.model
                row["vision"]={"raw":raw,"model":model_name}
                cleaned=raw
                fence=chr(96)*3
                if cleaned.startswith(fence) and cleaned.endswith(fence):
                    cleaned="".join(cleaned.splitlines()[1:-1]).strip()
                predicted=json.loads(cleaned)
                if not (isinstance(predicted,list) and len(predicted)==2 and all(type(v) in (int,float) or v is None for v in predicted)):
                    raise ValueError("非数字对")
                row["vision"]["values"]=predicted
            except (json.JSONDecodeError,ValueError) as exc:
                row.setdefault("vision",{})["error"]=type(exc).__name__
            except Exception as exc:
                row.setdefault("vision",{})["error"]=type(exc).__name__
                failure=exc
            progress["rows"][token]=row["vision"]
            temp=checkpoint.with_suffix(".tmp")
            temp.write_text(json.dumps(progress,ensure_ascii=False),encoding="utf8")
            temp.replace(checkpoint)
            print(sample,calls,row["vision"].get("error","已读"),flush=True)
            if failure:
                break
    selected=choose(combined,visual=True)
    payload['rows']=[]
    unresolved=[]
    for row,pair in zip(combined,selected):
        if pair is None:
            unresolved.append(row)
            continue
        row['vision_values']=list(pair)
        if row.get('vision') and list(pair)!=row['values']:
            row['vision']['accepted']=True
        payload['rows'].append(row)
    payload.setdefault('meta',{})['supplementary']=unresolved
    dest=OUT/(sample+"-vision.json")
    dest.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
    print(sample,"vision requests",calls,"cached",reused,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("sample")
    parser.add_argument("--limit",type=int,default=20)
    parser.add_argument("--provider",choices=("local","deepseek"),default="local")
    parser.add_argument("--blind",action="store_true")
    args=parser.parse_args()
    run(args.sample,args.limit,args.provider,args.blind)
