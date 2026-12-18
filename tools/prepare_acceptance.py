"""Private acceptance checklists for CAD and scanned PDF; no predictions are signed."""
import csv
import json
from pathlib import Path
import ezdxf
import pymupdf
from strata.config import ROOT,S1
from strata.ingest import load,manifest,source,converted


def write_csv(path,header,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def prepare():
    folder=ROOT/'s1-blind-v2/acceptance'
    folder.mkdir(exist_ok=True)
    files=manifest()
    refs=load(S1/'reference.json')
    entries=[]
    links=[]
    for k in ('C2','K4'):
        path=converted(files[k],'.dxf')
        doc=ezdxf.readfile(path)
        links.append(f"- [{k} 原始 DXF]({path.as_uri()})")
        for r in refs:
            if r['id']!=k:
                continue
            e=doc.entitydb[r['locator'][1:]]
            x,y=e.dxf.insert.x,e.dxf.insert.y
            entries.append([k,r['locator'],r['value'],x,y,doc.units,'','','','',''])
    write_csv(folder/'CAD-36项签认.csv',['样本','句柄','参考原文','原图X','原图Y','INSUNITS','人工核定类别','实际单位','状态','复核人','备注'],entries)
    write_csv(folder/'CAD-独立图框.csv',['样本','手工选取图框及范围','图框真实标注数','正确命中数','误报数','孔位/巷道几何是否核定','复核人','备注'],[[k,'','','','','','',''] for k in ('C2','K4')])
    pdf=source(files['F2'])
    first=load(ROOT/'s4/F2.json')
    checks=[]
    with pymupdf.open(pdf) as doc:
        pages=[0,len(doc)//2,len(doc)-1]
        for n in pages:
            pix=doc[n].get_pixmap(matrix=pymupdf.Matrix(1.5,1.5),alpha=False)
            pix.save(folder/f'F2-p{n+1}.png')
            blocks=first['rows'][n]
            (folder/f'F2-p{n+1}-OCR.txt').write_text('\n'.join(f'{i+1} · {b[0]} · {b[1]}' for i,b in enumerate(blocks)),encoding='utf8')
            checks.extend([[n+1,i,'','','','',''] for i in range(1,6)])
    write_csv(folder/'PDF-15点签认.csv',['页码','检查序号','原图位置','人工读数','历史OCR读数','是否正确','复核人'],checks)
    guide="# S4 人工签认\n\n- 新柱状图签认使用 [五图离线复核包](../annotation/index.html)。\n- CAD 对照填 [36 项签认](CAD-36项签认.csv)，单位确认后填写 [独立图框](CAD-独立图框.csv)。\n"+'\n'.join(links)+"\n- PDF 首中尾各选五处，包括手写文字和表格，填写 [15 点签认](PDF-15点签认.csv)。\n"
    for n in pages:
        guide+=f"- 第 {n+1} 页：[原图](F2-p{n+1}.png) · [历史 OCR](F2-p{n+1}-OCR.txt)\n"
    (folder/'README.md').write_text(guide,encoding='utf8')
    print('CAD',len(entries),'PDF',len(checks),flush=True)


if __name__=='__main__':
    prepare()
