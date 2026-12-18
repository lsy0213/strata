from tools.poc.inputs import *
import ezdxf,re,cmath,math

def drawing(key):
    source(key)
    return ezdxf.readfile(out/(key+'.dxf')).modelspace()

groups={k:{} for k in ('road','fault','hole','outline','rock','thickness','dip')}
for e in drawing('CAD01'):
    d=e.dxf
    layer=d.layer
    t=e.dxftype()
    if t in ('TEXT','MTEXT'):
        s=e.plain_text().strip()
        rec=dict(label=s,xy=list(d.insert)[:2],layer=layer)
        if layer=='采掘工程平面图' and re.search(r'巷$',s):
            groups['road'][d.handle]=rec
        m=re.fullmatch(r'([a-zA-Z0-9逆正]*)\s*H\s*=\s*(\d+(?:\.\d+)?)\s*m\s*∠\s*(\d+(?:\.\d+)?)°',s)
        if m:
            groups['fault'][d.handle]=dict(rec,code=m[1] or None,throw=float(m[2]),dip=float(m[3]))
        if re.fullmatch(r'P\d+[-_]\d+',s):
            groups['hole'][d.handle]=rec
    elif t=='CIRCLE' and layer=='钻孔':
        groups['hole'][d.handle]=dict(center=list(d.center)[:2],radius=d.radius)
    elif '巷' in layer and t in ('LINE','LWPOLYLINE'):
        groups['outline'][d.handle]=dict(layer=layer,points=[list(d.start),list(d.end)] if t=='LINE' else list(e.get_points('xyb')))
m=drawing('CAD02')
texts=[(e.dxf.handle,complex(*list(e.dxf.insert)[:2]),e.plain_text().strip()) for e in m.query('TEXT MTEXT')]
tables=[]
for e in m.query('TEXT MTEXT'):
    if e.plain_text()!='岩层名称':continue
    a=e.dxf
    angle=a.rotation if e.dxftype()=='TEXT' else e.get_rotation()
    origin=complex(*list(a.insert)[:2])
    local=[]
    for h,p,s in texts:
        v=(p-origin)*cmath.exp(-1j*math.radians(angle))
        if 3<v.real<(1650 if abs(angle)>1 else 165):local.append((h,v.real,v.imag,s))
    for h,x,y,s in local:
        if abs(y)>.46 or not re.search('岩|煤|泥|砂|矸',s) or len(s)>45:continue
        row=dict(header=a.handle,rock=[h,s])
        for name,dy in [('seq',1.12),('horizontal',-1.3),('total',-2.5),('thickness',-3.7),('true_total',-4.9),('strike_dip_dir',-6.1),('dip',-7.3),('description',-8.9)]:
            candidates=[(abs(xx-x),hh,val) for hh,xx,yy,val in local if abs(yy-dy)<.46 and abs(xx-x)<(6 if name=='description' else 4.5)]
            if candidates:row[name]=list(min(candidates)[1:])
        if 'seq' in row and row['seq'][1].isdigit():
            tables.append(row)
            for field in ('rock','thickness','dip'):
                if field in row:groups[field][row[field][0]]=row[field][1]
save('sketch-rows.json',tables)
save('plan-extraction.json',groups)
# Manually reviewed DXF handles, fixed independently of matching patterns.
gold={'road':'D5E76 D622E D62CD D62D3 D62E5','fault':'D5EEF D5EF3 D5EF5 D5EFB D5F39 D5F9F D64B9',
      'hole':'D6385 F817F F27E2 F27E3 F27E4 F27E5','rock':'53991 38065 3806D 3811A 381C4 381FC',
      'thickness':'53995','dip':'53996'}
stats={}
for k,ids in gold.items():
    miss=sorted(set(ids.split())-groups[k].keys())
    stats[k]=dict(total=len(ids.split()),miss=miss,reference=ids.split(),candidates=len(groups[k]))
print(stats,len(groups['outline']),len(tables),tables[:1])
save('cad-recall.json',stats)
