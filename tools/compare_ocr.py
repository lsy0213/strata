"""Compare raw OCR, local retry and optional visual retry on validation references."""
import argparse
import json
from strata.config import OUT, S1
from strata.ingest import manifest
from strata.eval.s4 import score


def run(samples):
    refs=json.loads((S1/"reference.json").read_text("utf8"))
    for k in samples:
        if manifest()[k]["split"]!="val":
            raise ValueError("比较仅接受验证组")
        data=json.loads((OUT/(k+".json")).read_text("utf8"))
        refs_for_sample=[r["value"] for r in refs if r["id"]==k]
        rows=data["rows"]
        methods={"OCR":[r["initial"]["values"] for r in rows],
                 "局部重识别":[r["values"] for r in rows]}
        visual=OUT/(k+"-vision.json")
        if visual.exists():
            v=json.loads(visual.read_text("utf8"))
            if v["sha"]==data["sha"] and v["algorithm"]==data["algorithm"] and any(r.get("vision",{}).get("values") for r in v["rows"]):
                methods["视觉补救"]=[r.get("vision_values",r["values"]) for r in v["rows"]]
        for name,pred in methods.items():
            summary,_=score(pred,refs_for_sample)
            f1=2*summary["tp"]/(2*summary["ref"]+summary["pred"])
            print(k,name,round(f1*100,2),dict(summary))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("samples",nargs="+")
    run(parser.parse_args().samples)
