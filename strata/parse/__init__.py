import math
import re
import json
import hashlib
from pathlib import Path
from decimal import Decimal
from strata.config import S0, OUT
from strata.ingest import load, manifest, source, converted, digest
from strata.validate import Layer


def revision(f):
    ext=Path(f['path']).suffix.lower()
    k=f['id']
    sha=f['sha256']
    payload_path=OUT/(k+'.json')
    if ext in ('.jpg','.jpeg','.pdf'):
        payload=load(payload_path) if payload_path.exists() else {}
        algorithm=payload.get('algorithm')
        if not algorithm:
            return 'legacy:'+sha[:16],'legacy-v1'
        visual_path=OUT/(k+'-vision.json')
        rows=[payload.get('rows',[]),payload.get('meta',{}).get('supplementary',[])]
        if visual_path.exists():
            visual=load(visual_path)
            rows.append(visual.get('rows',[]))
            rows.append(visual.get('meta',{}).get('supplementary',[]))
            rows.append(visual.get('meta',{}).get('dismissed',[]))
            algorithm+='-vision'
        fingerprint=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:16]
    else:
        algorithm='cad-v5' if ext in ('.dwg','.dxf') else 'office-v3'
        fingerprint=sha[:16]
        if ext in ('.dwg','.doc'):
            fingerprint=digest(converted(f,'.dxf' if ext=='.dwg' else '.docx'))[:16]
    return f"{algorithm}:{sha[:16]}:{fingerprint}",algorithm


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


def excel_sheets(path):
    from openpyxl.utils import get_column_letter
    if path.suffix.lower()=='.xls':
        import xlrd
        book=xlrd.open_workbook(str(path),formatting_info=True)
        try:
            for sheet in book.sheets():
                def value(i,j):
                    cell=sheet.cell(i-1,j-1)
                    if cell.ctype in (xlrd.XL_CELL_EMPTY,xlrd.XL_CELL_BLANK):
                        return None
                    if cell.ctype==xlrd.XL_CELL_DATE:
                        return xlrd.xldate_as_datetime(cell.value,book.datemode)
                    if cell.ctype==xlrd.XL_CELL_BOOLEAN:
                        return bool(cell.value)
                    if cell.ctype==xlrd.XL_CELL_ERROR:
                        return xlrd.error_text_from_code.get(cell.value,str(cell.value))
                    return cell.value
                spans=[(r0+1,r1,c0+1,c1) for r0,r1,c0,c1 in sheet.merged_cells]
                rows=([value(i,j) for j in range(1,sheet.ncols+1)] for i in range(1,sheet.nrows+1))
                yield sheet.name,rows,spans,value
        finally:
            book.release_resources()
    else:
        import openpyxl
        book=openpyxl.load_workbook(path,data_only=True)
        try:
            for sheet in book:
                spans=[(r.min_row,r.max_row,r.min_col,r.max_col) for r in sheet.merged_cells.ranges]
                yield sheet.title,sheet.values,spans,lambda i,j:sheet.cell(i,j).value
        finally:
            book.close()


def excel(path,k):
    from openpyxl.utils import get_column_letter
    allowed={source(f).stem for f in manifest().values() if f['id'].startswith('IMG')} if k=='TAB01' else None
    for title,rows,spans,cell in excel_sheets(path):
        if allowed is not None and title not in allowed:
            continue
        merged=[f'{get_column_letter(c0)}{r0}:{get_column_letter(c1)}{r1}' for r0,r1,c0,c1 in spans]
        headers=[]
        seen=set()
        for i,row in enumerate(rows,1):
            vals=[str(v) if v is not None else '' for v in row]
            problem=''
            if i<=2:
                headers.append(vals.copy())
                for r0,r1,c0,c1 in spans:
                    if r0<=i<=r1:
                        for col in range(c0,c1+1):
                            origin=cell(r0,c0)
                            headers[-1][col-1]=str(origin) if origin is not None else ''
            if k=='TAB02' and i>2:
                points=tuple(x.strip() for x in vals[2:8])
                if points in seen:
                    problem+='重复端点，'
                seen.add(points)
                if any(re.fullmatch(r'0+(\.0+)?',v) for v in points[2::3]):
                    problem+='零高程，'
                problem+='坐标系及轴序待核'
            for j,v in enumerate(row,1):
                if v is None: continue
                loc=f'{title}!{get_column_letter(j)}{i}'
                yield loc,'台账',str(v),v,dict(row=vals,col=j,merged=merged,header=[h[j-1] for h in headers]),problem


def cad_entities(layout):
    def walk(entity,loc,seen):
        if entity.dxftype()!='INSERT':
            yield loc,entity,''
            return
        name=entity.dxf.name
        if name in seen:
            yield loc,entity,'块引用循环，展开中止'
            return
        yield loc,entity,'块引用，子实体单独记录'
        copies=entity.multi_insert() if entity.mcount>1 else (entity,)
        for index,copy in enumerate(copies):
            prefix=f'{loc}/{index}' if entity.mcount>1 else loc
            for i,attr in enumerate(copy.attribs):
                yield f'{prefix}/ATTRIB:{attr.dxf.handle or i}',attr,''
            skipped=[]
            def skip(child,reason):
                skipped.append((child,reason))
            for i,child in enumerate(copy.virtual_entities(skipped_entity_callback=skip)):
                yield from walk(child,f'{prefix}/{child.dxftype()}:{i}',seen+(name,))
            for i,(child,reason) in enumerate(skipped):
                yield f'{prefix}/SKIP:{i}',child,'无法展开:'+reason
    for entity in layout:
        yield from walk(entity,'#'+entity.dxf.handle,())


def cad(path):
    import ezdxf
    from ezdxf import units
    doc=ezdxf.readfile(path)
    factor=units.conversion_factor(doc.units,units.M) if units.decode(doc.units) else None
    texts=[]
    circles=[]
    lines=[]
    def spatial(meta):
        meta['unit_source']='INSUNITS'
        meta['unit_status']='图纸声明单位，实际测量单位及坐标系待核'
        if factor is not None:
            if 'xy' in meta:
                meta['xy_m']=[v*factor for v in meta['xy']]
            if 'radius' in meta:
                meta['radius_m']=meta['radius']*factor
            if 'points' in meta:
                meta['points_m']=[[v*factor for v in pt[:2]]+pt[2:] for pt in meta['points']]
        return meta
    for loc,e,problem in cad_entities(doc.modelspace()):
        d,t=e.dxf,e.dxftype()
        meta=dict(layer=d.layer,entity=t,units=doc.units)
        if t=='LINE':
            lines.append((list(d.start)[:2],list(d.end)[:2]))
        if problem.startswith('无法展开') or problem.startswith('块引用循环'):
            yield loc,'块展开异常',t,t,meta,problem
            continue
        if t=='INSERT':
            yield loc,'块引用',d.name,d.name,spatial(dict(meta,xy=list(d.insert)[:2])),problem
        elif t in ('TEXT','MTEXT','ATTRIB'):
            text=e.plain_text().strip()
            if not text: continue
            angle=e.get_rotation() if t=='MTEXT' else d.rotation
            height=d.char_height if t=='MTEXT' else d.height
            texts.append((loc,text,spatial(dict(meta,xy=list(d.insert)[:2],angle=angle,height=height))))
        elif t=='CIRCLE':
            circles.append((loc,spatial(dict(meta,xy=list(d.center)[:2],radius=d.radius))))
        elif t in ('LINE','LWPOLYLINE','POLYLINE') and '巷' in d.layer:
            if t=='LINE':
                points=[list(d.start)[:2],list(d.end)[:2]]
            elif t=='LWPOLYLINE':
                points=[list(pt) for pt in e.get_points('xyb')]
            else:
                points=[list(v.dxf.location)[:2]+[v.dxf.bulge] for v in e.vertices]
            if points:
                yield loc,'巷道线',t,t,spatial(dict(meta,xy=points[0][:2],points=points)),'边界、单位与图框待核'
    # Concentric circles form one physical center; repeated labels are kept as evidence.
    centers={}
    for loc,meta in circles:
        xy=tuple(round(v,5) for v in meta['xy'])
        centers.setdefault(xy,[]).append((loc,meta))
    labels={}
    for loc,label,meta in texts:
        if re.fullmatch(r'[A-Za-z]+\d+[-_]\d+',label):
            key=(label.upper(),tuple(round(v,5) for v in meta['xy']))
            labels.setdefault(key,[]).append((loc,label,meta))
    possible={}
    for (name,xy),group in labels.items():
        meta=group[0][2]
        hits=[]
        for center,items in centers.items():
            eligible=[(loc,m) for loc,m in items if ('钻孔' in m['layer'] or m['layer']==meta['layer']) and 0<m['radius']<=3*meta['height']]
            if not eligible:
                continue
            radius=max(m['radius'] for _,m in eligible)
            distance=math.dist(xy,center)
            if distance<=max(6*radius,4*meta['height']):
                hits.append((distance,center,radius,eligible))
        hits.sort(key=lambda item:item[0])
        if hits:
            distance,center,radius,eligible=hits[0]
            if len(hits)==1 or hits[1][0]>max(distance*1.25,distance+radius):
                possible.setdefault(center,[]).append((name,group,distance,eligible))
    paired={}
    for center,matches in possible.items():
        if len({m[0] for m in matches})!=1:
            continue
        label_locs=sorted({loc for _,group,_,_ in matches for loc,_,_ in group})
        circle_locs=sorted({loc for _,_,_,eligible in matches for loc,_ in eligible})
        for name,group,distance,eligible in matches:
            for loc,label,meta in group:
                meta['pair']=dict(loc=circle_locs[0],locs=circle_locs,label=label,distance=distance,status='待核',center=list(center))
            for loc,cmeta in eligible:
                paired[loc]=dict(loc=label_locs[0],locs=label_locs,label=name,distance=distance,status='待核')
    for loc,cmeta in circles:
        if '钻孔' in cmeta['layer'] or loc in paired:
            if loc in paired:
                cmeta['pair']=paired[loc]
            yield loc,'孔位圆','CIRCLE',cmeta['radius'],cmeta,'孔号与圆心待人工配对'
    # Sketch table dimensions follow the actual labeled rows and horizontal rules.
    field_names={'层序':'序号','岩层名称':'岩性','水平':'平厚','水平累计':'累计',
                 '真厚':'真厚','真厚累计':'真厚累计','倾向':'方位','倾角':'倾角','岩性特征简述':'描述'}
    for handle,label,head in texts:
        if label!='岩层名称': continue
        theta=math.radians(head['angle'])
        cos,sin=math.cos(theta),math.sin(theta)
        scale=head['height']
        def project(xy):
            x,y=[a-b for a,b in zip(xy,head['xy'])]
            return x*cos+y*sin,y*cos-x*sin
        headers={}
        rendered=[]
        for loc,text,meta in texts:
            u,v=project(meta['xy'])
            rendered.append((loc,text,meta,u,v))
            name=re.sub(r'\s+','',text)
            if name in field_names and abs(u)<=4*scale and -30*scale<=v<=4*scale:
                field=field_names[name]
                if field not in headers or abs(u)<abs(headers[field][0]):
                    headers[field]=(u,v)
        if not all(field in headers for field in ('平厚','累计','真厚','真厚累计','倾角')):
            continue
        # The four thickness fields are equally spaced; use the measured drawing pitch.
        pitch=abs(headers['累计'][1]-headers['平厚'][1])
        if pitch<=0:
            continue
        start=max(u for u,_ in headers.values())+pitch*.5
        top=max(v for _,v in headers.values())+pitch
        bottom=min(v for _,v in headers.values())-pitch*3
        endpoints=[]
        for left,right in lines:
            u1,v1=project(left)
            u2,v2=project(right)
            if abs(v1-v2)<=pitch*.12 and bottom<=v1<=top and -pitch*6<=min(u1,u2)<=start and max(u1,u2)>start+pitch*8:
                endpoints.append(max(u1,u2))
        if not endpoints:
            continue
        end=max(endpoints)
        for loc,text,meta,u,v in rendered:
            if not start<u<=end or not bottom<=v<=top:
                continue
            fields=[(abs(v-yy),name) for name,(_,yy) in headers.items() if name!='描述']
            error,name=min(fields)
            if error<=pitch*.42:
                meta.update(header=handle,u=u,field=name)
            elif '描述' in headers and headers['倾角'][1]-pitch*.5>v>=bottom and len(text)>4:
                meta.update(header=handle,u=u,field='描述')
    for loc,text,meta in texts:
        kind,issue='图签文字',''
        fault=re.search(r'H\s*=\s*([\d.]+|[?？])\s*([m米])?(?:\s*∠\s*([\d.]+))?',text,re.I)
        if fault:
            kind='断层'
            meta.update(throw=None if fault[1] in '?？' else fault[1],throw_unit='m' if fault[2] else None,dip=fault[3])
            if not meta['throw']: issue='落差未知，禁止填零'
            elif not fault[3]: issue='倾角待核'
        elif re.fullmatch(r'[+\-]?[\d.]+°\s*走向\s*[\d.]+°',text):
            kind,issue='产状标注','角度及断层关联待核'
        elif re.search('巷|联络道|石门',text):
            kind,issue='巷道','须核对巷道几何'
        elif re.fullmatch(r'[A-Za-z]+\d+[-_]\d+',text):
            kind,issue='钻孔','孔号与圆心待核'
        elif 'field' in meta:
            kind,issue='素描'+meta['field'],'表头与列归属待核'
        yield loc,kind,text,text,meta,issue
def source_box(box, metadata):
    if box is None or metadata.get('rotation') != 180:
        return box
    a,b,c,d = box
    width,height = metadata['image_size']
    return [width-c,height-d,width-a,height-b]


def layers(f,path):
    k = f['id']
    payload_path = OUT/(k+'.json')
    payload = load(payload_path) if payload_path.exists() else None
    algorithm = payload.get('algorithm') if payload else None
    visual=None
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
            visual=load(vision_path)
            if visual['sha']!=payload['sha'] or visual['algorithm']!=algorithm:
                raise ValueError('视觉补救和识图版本不一致')
            primary_boxes={tuple(r['box']) for r in data}
            allowed=primary_boxes|{tuple(r['box']) for r in payload.get('meta',{}).get('supplementary',[])}
            selected={tuple(r['box']) for r in visual['rows']}
            dismissed={tuple(r['box']) for r in visual.get('meta',{}).get('dismissed',[])}
            if not primary_boxes<=selected|dismissed<=allowed or len(selected)!=len(visual['rows']):
                raise ValueError('视觉补救和原始识图位置不一致')
            data=visual['rows']
    metadata = (visual or payload or {}).get('meta',{})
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
        evidence = dict(box=source_box(r['box'],metadata),confidence=r['q'],hole=path.stem,unit='m')
        if algorithm:
            evidence.update(algorithm=algorithm,initial=r.get('initial'),retry=r.get('retry'),alternate=r.get('alternate'),vision=r.get('vision'),local_refine=r.get('local_refine'),refine_box=source_box(r.get('refine_box'),metadata))
            if metadata.get('rotation'):
                evidence['rotation']=metadata['rotation']
            issue += ' '+r.get('gap_warning','')
        yield f'L{i}','分层',str(r['raw']),value,evidence,issue.strip()
    if algorithm:
        unresolved=metadata.get('supplementary',[])+metadata.get('dismissed',[])
        for i,r in enumerate(unresolved,1):
            meta=dict(box=source_box(r['box'],metadata),confidence=r['q'],hole=path.stem,unit='m',algorithm=algorithm,initial=r.get('initial'),vision=r.get('vision'))
            if metadata.get('rotation'):
                meta['rotation']=metadata['rotation']
            yield f'S{i}','疑似漏层',str(r['raw']),dict(zip(('depth','thickness'),r['values'])),meta,r.get('dismissed_reason','横向分隔线提示可能漏层，待人工复核')



def parse(f):
    k = f['id']
    path = source(f)
    ext = path.suffix.lower()
    if ext in ('.jpg','.jpeg'): yield from layers(f,path)
    elif ext in ('.dwg','.dxf'): yield from cad(path if ext=='.dxf' else converted(f,'.dxf'))
    elif ext in ('.docx','.doc'): yield from word(path if ext=='.docx' else converted(f,'.docx'))
    elif ext in ('.xlsx','.xls'): yield from excel(path,k)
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


