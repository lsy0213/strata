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


def key():
    value=os.environ.get("DEEPSEEK_API_KEY")
    if value:
        return value
    if os.name=="nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,"Environment") as reg:
            return winreg.QueryValueEx(reg,"DEEPSEEK_API_KEY")[0]
    raise ValueError("请在本机配置 DEEPSEEK_API_KEY")


def compatible(pair, previous):
    a,b=pair
    return previous is not None and a is not None and b is not None and b>0 and abs(Decimal(str(a))-Decimal(str(previous))-Decimal(str(b)))<=Decimal(".01")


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


def run(sample, limit, provider):
    if OUT==ROOT/"s4":
        raise ValueError("请指定实验输出目录")
    f=manifest()[sample]
    if f["split"] not in ("dev","val"):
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
    previous=0
    calls=0
    Image.MAX_IMAGE_PIXELS=200_000_000
    with Image.open(source(f)) as picture:
        image=ImageOps.exif_transpose(picture)
        for row in payload["rows"]:
            values=row["values"]
            if row.get("issue") and calls<limit:
                a,y,c,z=row["box"]
                crop=image.crop((a+3,max(0,y-3),c-3,z+3)).convert("RGB")
                crop=crop.resize((crop.width*2,crop.height*2))
                buf=io.BytesIO()
                crop.save(buf,format="PNG")
                content=[{"type":"text","text":"从左到右读出这两个地质柱状图数值（累深、层厚，米），只输出 JSON 数组 [数字, 数字]，无法读出用 null，不推算。"},
                    {"type":"image_url","image_url":{"url":"data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()}}]
                calls+=1
                try:
                    if provider=="local":
                        raw,model_name=read_local(crop)
                    else:
                        reply=client.chat.completions.create(model="deepseek-flash",messages=[{"role":"user","content":content}],temperature=0,max_tokens=80,extra_body={"thinking":{"type":"disabled"}})
                        raw,model_name=(reply.choices[0].message.content or "").strip(),reply.model
                    row["vision"]={"raw":raw,"model":model_name}
                    predicted=json.loads(raw)
                    if isinstance(predicted,list) and len(predicted)==2 and all(isinstance(v,(int,float)) or v is None for v in predicted):
                        row["vision"]["values"]=predicted
                        if compatible(predicted,previous):
                            values=predicted
                            row["vision"]["accepted"]=True
                except Exception as exc:
                    row.setdefault("vision",{})["error"]=type(exc).__name__
                    print(sample,calls,type(exc).__name__,flush=True)
                    if not isinstance(exc,json.JSONDecodeError):
                        break
                print(sample,calls,row.get("vision",{}).get("accepted",False),flush=True)
            row["vision_values"]=values
            previous=values[0]
    dest=OUT/(sample+"-vision.json")
    dest.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
    print(sample,"vision requests",calls,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("sample")
    parser.add_argument("--limit",type=int,default=20)
    parser.add_argument("--provider",choices=("local","deepseek"),default="local")
    args=parser.parse_args()
    run(args.sample,args.limit,args.provider)
