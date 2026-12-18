from tools.poc.inputs import *
import re,openpyxl,csv
from PIL import Image

def data(k):
    return json.loads((out/(k+'.json')).read_text('utf8'))

def align(rows,ref):
    # Global sequence alignment. Reference data is used for scoring only.
    dp={(0,0):(0,None)}
    for i in range(len(rows)+1):
        for j in range(len(ref)+1):
            if not i+j:continue
            ways=[]
            if i: ways.append((dp[i-1,j][0]+1,(i-1,j)))
            if j: ways.append((dp[i,j-1][0]+1,(i,j-1)))
            if i*j:
                x=rows[i-1]['depth']
                cost=0 if x==ref[j-1][0] else 1.4
                ways.append((dp[i-1,j-1][0]+cost,(i-1,j-1)))
            dp[i,j]=min(ways)
    pairs=[]
    while i+j:
        a,b=dp[i,j][1]
        pairs.append((a if a<i else None,b if b<j else None))
        i,j=a,b
    return pairs[::-1]

def fields(s):
    s=s.replace('·','.').replace('。','.').replace(' ','')
    m=re.match(r'(\d{1,3}\.\d\d)(\d{1,2}\.\d\d)?',s)
    if not m:return None,None
    return float(m[1]),float(m[2]) if m[2] else None

def scans(enhanced=False):
    w=openpyxl.load_workbook(source('TAB01'),read_only=True,data_only=True)
    stats=[]
    # Expected x-coordinate of depth column at first and last rows (manual template).
    for n,(x0,x1) in enumerate([(1810,1820),(1655,1775),(1750,1720),(1630,1790),(1790,1630)],1):
        key=f'IMG{n:02}'
        d=data('faint' if enhanced and n==3 else key)
        prefix='enhanced-' if enhanced else ''
        src=source(key)
        h=Image.open(src).height
        raw=[]
        for t in d['tiles']:
            for box,s,q in t['boxes']:
                x=box[0][0]
                y=t['y']+sum(p[1] for p in box)/4
                if not 710<y<h-400 or abs(x-(x0+(x1-x0)*y/h))>72:continue
                if sum(c.isdigit() for c in s)<3:continue
                depth,thick=fields(s)
                raw.append(dict(y=round(y),tile=t['y'],box=box,text=s,confidence=q,depth=depth,thickness=thick))
        rows=[]
        for r in sorted(raw,key=lambda r:r['y']):
            if rows and r['y']-rows[-1]['y']<29 and rows[-1]['tile']!=r['tile']:
                rows[-1]=max((r,rows[-1]),key=lambda z:(z['depth'] is not None,z['confidence']))
            else: rows.append(r)
        save(prefix+key+'-layers.json',rows)
        ref=[(round(float(r[2]),2),round(float(r[3]),2)) for r in list(w[src.stem].values)[1:] if all(isinstance(v,(int,float)) for v in r[2:4])]
        pairs=align(rows,ref)
        errors=[]
        tp=0
        pred=sum(r[k]!=None for r in rows for k in ('depth','thickness'))
        for i,j in pairs:
            actual=[rows[i][k] for k in ('depth','thickness')] if i!=None else [None,None]
            want=ref[j] if j!=None else (None,None)
            hits=sum(a is not None and a==b for a,b in zip(actual,want))
            tp+=hits
            if hits!=2:
                errors.append(dict(candidate=i,reference=j,actual=actual,expected=want,
                    issue='漏层' if i==None else '疑似重层' if j==None and actual[0] in [x[0] for x in ref] else '额外行' if j==None else '字段不符或缺失'))
        save(prefix+key+'-errors.json',errors)
        rec=dict(key=key,tiles=len(d['tiles']),exif=Image.open(src).getexif().get(274),ref=len(ref),rows=len(rows),merged=len(raw)-len(rows),missing=sum(i==None for i,j in pairs),extra=sum(j==None for i,j in pairs),duplicates=sum(e['issue']=='疑似重层' for e in errors),tp=tp,pred=pred,f1=round(2*tp/(pred+2*len(ref)),4))
        print(rec)
        stats.append(rec)
    save(prefix+'scan-results.json',stats)

def excel():
    results={}
    for key in ('TAB02','TAB03'):
        book=openpyxl.load_workbook(source(key),data_only=True)
        s=book.active
        for rg in list(s.merged_cells.ranges):
            if rg.max_row<=2:
                value=s.cell(rg.min_row,rg.min_col).value
                s.unmerge_cells(str(rg))
                for r,c in rg.cells:s.cell(r,c).value=value
        a,b,*rows=list(s.values)
        cols=['/'.join(dict.fromkeys(str(z).strip().replace('\n','') for z in x if z!=None)) for x in zip(a,b)]
        results[key]=dict(headers=cols,rows=rows)
        print(key,cols,rows[0])
        if key=='TAB02':
            print('same',rows[0][1],rows[1][1],rows[0][2:8]==rows[1][2:8],'z',set(float(r[k]) for r in rows for k in [4,7]))
    info=list(openpyxl.load_workbook(source('TAB01'),read_only=True,data_only=True)['INFO'].values)
    print([r[1:4] for r in info[1:]])
    results['INFO']=info
    save('excel.json',results)

if __name__=='__main__':
    scans()
    if (out/'faint.json').is_file():
        scans(True)
    excel()
