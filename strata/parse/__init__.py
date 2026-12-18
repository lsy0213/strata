import math
import re
from decimal import Decimal
from strata.config import S0, OUT
from strata.ingest import load, manifest, source, converted
from strata.validate import Layer


def word(path):
    from docx import Document
    doc = Document(path)
    for i,p in enumerate(doc.paragraphs,1):
        if p.text.strip():
            yield f'P{i}','正文',p.text,p.text,dict(paragraph=i),''
    for t,table in enumerate(doc.tables,1):
        for i,row in enumerate(table.rows,1):
            cells = [c.text.strip() for c in row.cells]
            for j,v in enumerate(cells,1):
                if v:
                    yield f'T{t}R{i}C{j}','报告表格',v,v,dict(row=cells,col=j),''


def excel(path,k):
    import openpyxl
    book = openpyxl.load_workbook(path,data_only=True)
    allowed = {source(f).stem for f in manifest().values() if f['id'].startswith('IMG')} if k=='TAB01' else None
    for sh in book:
        if allowed is not None and sh.title not in allowed:
            continue
        merged = [str(r) for r in sh.merged_cells.ranges]
        headers = []
        seen = set()
        for i,row in enumerate(sh.values,1):
            vals = [str(v) if v is not None else '' for v in row]
            problem = ''
            if i<=2:
                headers.append(vals.copy())
                for r in sh.merged_cells.ranges:
                    if r.min_row<=i<=r.max_row:
                        for col in range(r.min_col,r.max_col+1):
                            headers[-1][col-1] = str(sh.cell(r.min_row,r.min_col).value or '')
            if k=='TAB02' and i>2:
                points = tuple(x.strip() for x in vals[2:8])
                if points in seen:
                    problem += '重复端点，'
                seen.add(points)
                if any(re.fullmatch(r'0+(\.0+)?',v) for v in points[2::3]):
                    problem += '零高程，'
                problem += '坐标系及轴序待核'
            for j,v in enumerate(row,1):
                if v is None: continue
                pos = sh.cell(i,j).coordinate
                yield sh.title+'!'+pos,'台账',str(v),v,dict(row=vals,col=j,
                    merged=merged,header=[h[j-1] for h in headers]),problem


def cad(path):
    import ezdxf
    doc = ezdxf.readfile(path)
    texts = []
    for e in doc.modelspace():
        d,t = e.dxf,e.dxftype()
        meta = dict(layer=d.layer,entity=t,units=doc.units)
        if t in ('TEXT','MTEXT'):
            s = e.plain_text().strip()
            if not s: continue
            x,y = d.insert[:2] if isinstance(d.insert,tuple) else (d.insert.x,d.insert.y)
            texts.append((d.handle,s,dict(meta,xy=[x,y],angle=e.get_rotation() if t=='MTEXT' else d.rotation)))
        elif t=='CIRCLE' and '钻孔' in d.layer:
            yield '#'+d.handle,'孔位圆','CIRCLE',d.radius,dict(meta,xy=list(d.center)[:2],radius=d.radius),'孔号与圆心待配对'
        elif t in ('LINE','LWPOLYLINE') and '巷' in d.layer:
            points = [list(d.start)[:2],list(d.end)[:2]] if t=='LINE' else [list(pt) for pt in e.get_points('xyb')]
            if points:
                yield '#'+d.handle,'巷道线',t,t,dict(meta,xy=points[0][:2],points=points),'边界、单位与图框待核'
    # Project text to rotated sketch header axes. Keep every handle independent.
    for handle,label,head in texts:
        if label!='岩层名称': continue
        theta = math.radians(head['angle'])
        for _,s,m in texts:
            x,y = [a-b for a,b in zip(m['xy'],head['xy'])]
            u,v = x*math.cos(theta)+y*math.sin(theta),y*math.cos(theta)-x*math.sin(theta)
            if 3<u<(1650 if abs(theta)>.018 else 165) and abs(v)<10:
                for dy,name in [(1.12,'序号'),(0,'岩性'),(-1.3,'平厚'),(-2.5,'累计'),(-3.7,'真厚'),(-4.9,'真厚累计'),(-6.1,'方位'),(-7.3,'倾角'),(-8.9,'描述')]:
                    if abs(v-dy)<.46 and u<m.get('u',math.inf):
                        m.update(header=handle,u=u,field=name)
    for handle,s,m in texts:
        kind,issue = '图签文字',''
        fault = re.search(r'H\s*=\s*([\d.]+|[?？])\s*[m米]?\s*∠\s*([\d.]+)',s,re.I)
        if fault:
            kind = '断层'
            m.update(throw=None if fault[1] in '?？' else fault[1],dip=fault[2])
            if not m['throw']: issue = '落差未知，禁止填零'
        elif re.search('巷|联络道|石门',s):
            kind,issue = '巷道','须核对巷道几何'
        elif re.fullmatch(r'[A-Za-z]+\d+[-_]\d+',s):
            kind,issue = '钻孔','须核对孔位圆心'
        elif 'field' in m:
            kind,issue = '素描'+m['field'],'表头与列归属待核'
        yield '#'+handle,kind,s,s,m,issue


def layers(f,path):
    k = f['id']
    payload_path = OUT/(k+'.json')
    payload = load(payload_path) if payload_path.exists() else None
    algorithm = payload.get('algorithm') if payload else None
    if (OUT/(k+'-failed.json')).exists():
        raise ValueError('本次自动识图失败，请先核查表头')
    if k.startswith('IMG') and not algorithm:
        data = []
        for r in load(S0/('enhanced-'+k+'-layers.json')):
            x,y = zip(*r['box'])
            data.append(dict(raw=r['text'],values=[r['depth'],r['thickness']],q=r['confidence'],
                box=[int(min(x)),int(min(y))+r['tile'],int(max(x)),int(max(y))+r['tile']]))
    else:
        if payload is None:
            raise ValueError('缺少本次识图输出')
        if payload['sha']!=f['sha256']: raise ValueError(k)
        data = payload['rows']
        vision_path=OUT/(k+'-vision.json')
        if algorithm and vision_path.exists():
            vision=load(vision_path)
            if vision['sha']!=payload['sha'] or vision['algorithm']!=algorithm:
                raise ValueError('视觉补救和识图版本不一致')
            if [r['box'] for r in vision['rows']]!=[r['box'] for r in data]:
                raise ValueError('视觉补救和原始识图位置不一致')
            data=vision['rows']
    previous = Decimal(0)
    for i,r in enumerate(data,1):
        value = dict(zip(('depth','thickness'),r.get('vision_values',r['values'])))
        issue = ''
        try:
            row = Layer(**value)
            if previous is None or abs(row.depth-previous-row.thickness)>Decimal('.01'):
                issue = '累深差与厚度不符'
            previous = row.depth
        except ValueError:
            previous = None
            issue = '缺值或数值异常'
        if r['q']<.9 or k=='IMG03':
            issue += ' 低置信度或浅色格'
        evidence = dict(box=r['box'],confidence=r['q'],hole=path.stem,unit='m')
        if algorithm:
            evidence.update(algorithm=algorithm,initial=r.get('initial'),retry=r.get('retry'),vision=r.get('vision'))
            issue += ' '+r.get('gap_warning','')
        yield f'L{i}','分层',str(r['raw']),value,evidence,issue.strip()


def parse(f):
    k = f['id']
    path = source(f)
    ext = path.suffix.lower()
    if ext=='.jpg': yield from layers(f,path)
    elif ext=='.dwg': yield from cad(converted(f,'.dxf'))
    elif ext in ('.docx','.doc'): yield from word(path if ext=='.docx' else converted(f,'.docx'))
    elif ext=='.xlsx': yield from excel(path,k)
    elif ext=='.pdf':
        import pymupdf
        payload = load(OUT/(k+'.json'))
        with pymupdf.open(path) as pdf:
            assert payload['sha']==f['sha256'] and len(pdf)==len(payload['rows'])
            yield 'PDF/pages','页数',str(len(pdf)),len(pdf),dict(page=1),''
            for i,page in enumerate(payload['rows'],1):
                for j,(box,s,q) in enumerate(page,1):
                    yield f'P{i}B{j}','PDF',s,s,dict(page=i,box=box,confidence=q),'扫描文字待核'
    else: raise ValueError(ext)


