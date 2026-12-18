"""Local review of development samples only. Audit entries are append-only."""
import io
import json
import time
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, ValidationError
from PIL import Image, ImageOps, ImageDraw
from strata.store import database
from strata.ingest import manifest, source
from strata.validate import Layer

router = APIRouter(prefix='/api/extract')
DEV = " FROM candidates c JOIN jobs j USING(k,version) WHERE j.split='dev' AND j.state='ready' "


def record(db, row_id):
    row = db.execute('SELECT c.*,j.mine,j.sha,j.algorithm'+DEV+'AND c.id=?',(row_id,)).fetchone()
    if not row:
        raise HTTPException(404,'没有这条开发记录')
    return dict(row)


@router.get('')
def queue(k:str='IMG01', state:str='待复核', kind:str='', q:str='', offset:int=0, version:str=''):
    with database() as db:
        versions=[dict(r) for r in db.execute("SELECT version,algorithm FROM jobs WHERE k=? AND split='dev' AND state='ready' ORDER BY rowid DESC",(k,))]
        active=version or (versions[0]['version'] if versions else '')
        args = (k,active,state,state,kind,kind,q,q)
        where = DEV+"""AND k=? AND c.version=? AND (?='' OR c.state=?) AND (?='' OR kind=?)
           AND (instr(loc,?) OR instr(raw,?))"""
        rows = db.execute('SELECT id,loc,kind,substr(raw,1,60) raw,issue,c.state'+where+
                          " ORDER BY (issue!='') DESC,id LIMIT 40 OFFSET ?",(*args,max(0,offset)))
        return dict(rows=list(map(dict,rows)),total=db.execute('SELECT count(*)'+where,args).fetchone()[0],
                    files=[r[0] for r in db.execute("SELECT DISTINCT k FROM jobs WHERE split='dev' AND state='ready' ORDER BY k")],
                    kinds=[r[0] for r in db.execute('SELECT DISTINCT kind'+DEV+'AND k=? AND c.version=?',(k,active))],versions=versions,version=active)


@router.get('/{row_id}')
def detail(row_id:int):
    with database() as db:
        row = record(db,row_id)
        meta = json.loads(row['evidence'])
        row['meta'] = meta
        result = db.execute('SELECT * FROM decisions WHERE id=?',(row_id,)).fetchone()
        row['review'] = dict(result) if result else None
        if 'xy' in meta:
            x,y = meta['xy']
            # Local DXF coordinates, never a conversion to survey coordinates.
            items = db.execute("""SELECT id,loc,raw,evidence,
              (json_extract(evidence,'$.xy[0]')-?)*(json_extract(evidence,'$.xy[0]')-?)+
              (json_extract(evidence,'$.xy[1]')-?)*(json_extract(evidence,'$.xy[1]')-?) dist
              FROM candidates WHERE k=? AND version=? AND json_type(evidence,'$.xy')='array' ORDER BY dist LIMIT 55""",(x,x,y,y,row['k'],row['version']))
            row['scene'] = [dict(id=r['id'],loc=r['loc'],raw=r['raw'],**json.loads(r['evidence'])) for r in items]
        return row


@router.get('/{row_id}/image')
def crop(row_id:int):
    with database() as db:
        row = record(db,row_id)
    if row['kind'] not in ('分层','疑似漏层'): raise HTTPException(404)
    f = manifest()[row['k']]
    if f['sha256']!=row['sha']: raise HTTPException(409,'版本变化')
    evidence = json.loads(row['evidence'])
    a,b,c,d = evidence['box']
    with Image.open(source(f)) as im:
        pic = ImageOps.exif_transpose(im).crop((a-210,b-155,c+210,d+155)).convert('RGB')
    if evidence.get('rotation') == 180:
        pic = pic.transpose(Image.Transpose.ROTATE_180)
    ImageDraw.Draw(pic).rectangle((206,151,214+c-a,159+d-b),outline='#cb3416',width=3)
    buf = io.BytesIO()
    pic.save(buf,'PNG')
    return Response(buf.getvalue(),media_type='image/png',headers={'Cache-Control':'no-store'})


class Decision(BaseModel):
    accept: bool
    value: str = Field(max_length=16000)
    note: str = Field(min_length=2,max_length=600)
    checked: bool


def apply_review(db,row_id,decision,reviewer):
    if not decision.checked or len(decision.note.strip())<2:
        raise HTTPException(422,'请回查证据并填写理由')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = record(db,row_id)
        if row['state']!='待复核': raise HTTPException(409,'该记录已处理')
        value = decision.value.strip()
        if decision.accept:
            if not value: raise HTTPException(422,'不能采纳空值')
            if row['kind']=='分层':
                try:
                    layer = Layer.model_validate_json(value)
                except ValidationError:
                    raise HTTPException(422,'累深与层厚都应为正数，最多两位小数')
                i = int(row['loc'][1:])
                prev = Decimal(0)
                if i>1:
                    r = db.execute('SELECT corrected FROM accepted WHERE k=? AND version=? AND loc=?',(row['k'],row['version'],f'L{i-1}')).fetchone()
                    if not r: raise HTTPException(409,'先核准上一层，再校验连续性')
                    prev = Layer.model_validate_json(r[0]).depth
                if abs(layer.depth-prev-layer.thickness)>Decimal('.01'):
                    raise HTTPException(422,'累深差和层厚相差超过 0.01 m')
                value = layer.model_dump_json()
            elif row['issue'] or row['k'].startswith('CAD'):
                raise HTTPException(409,'关键冲突须另行核定，只能退回')
            elif value!=row['raw'].strip():
                raise HTTPException(422,'原文与台账仅可原样采纳，差异请退回')
        db.execute('INSERT INTO decisions VALUES(?,?,?,?,?)',(row_id,value,decision.note,reviewer,time.time()))
        db.execute('UPDATE candidates SET state=? WHERE id=?',('已采纳' if decision.accept else '已退回',row_id))
    return dict(ok=True)


@router.post('/{row_id}')
def review(row_id:int,decision:Decision):
    with database() as db:
        return apply_review(db,row_id,decision,'本机用户')
