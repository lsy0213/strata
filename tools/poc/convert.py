from tools.poc.inputs import *
import shutil,subprocess
import win32com.client
work=out/'convert'
work.mkdir(exist_ok=True)
for key in ('CAD01','CAD02','DOC01'):
    f=source(key)
    shutil.copyfile(f,work/(key+f.suffix))
subprocess.run([cfg['oda'],str(work),str(out),'ACAD2018','DXF','0','0','*.dwg'],timeout=150,check=True)
import ezdxf,collections
for path in out.glob('CAD*.dxf'):
    m=ezdxf.readfile(path).modelspace()
    print(path,len(m),flush=True)
    rows=[]
    for e in m:
        d=e.dxf
        t=e.dxftype()
        if t not in ('TEXT','MTEXT','LINE','LWPOLYLINE','INSERT','CIRCLE','POLYLINE'):continue
        label=e.plain_text() if t in ('TEXT','MTEXT') else d.name if t=='INSERT' else ''
        pos=list(d.start if t=='LINE' else d.center if t=='CIRCLE' else e[0][:2] if t=='LWPOLYLINE' and len(e) else d.insert if t in ('INSERT','TEXT','MTEXT') else (0,0))
        rows.append([d.handle,t,d.layer,label,*pos[:2]])
    save(path.stem+'.json',rows)
    print(collections.Counter(e[2] for e in rows).most_common(18),flush=True)
w=win32com.client.DispatchEx('Word.Application')
try:
    w.Visible=False
    w.AutomationSecurity=3
    w.DisplayAlerts=0

    def audit(doc):
        return dict(paragraphs=doc.Paragraphs.Count,tables=doc.Tables.Count,
                    chars=len(doc.Content.Text),sha=hashlib.sha256(doc.Content.Text.encode('utf8')).hexdigest(),
                    cells=[t.Range.Cells.Count for t in doc.Tables],
                    table_hash=[hashlib.sha256(t.Range.Text.encode('utf8')).hexdigest() for t in doc.Tables])
    d=w.Documents.Open(str(work/'DOC01.doc'),ReadOnly=True,AddToRecentFiles=False)
    before=audit(d)
    d.SaveAs2(str(out/'DOC01.docx'),FileFormat=16,AddToRecentFiles=False)
    d.Close(False)
    d=w.Documents.Open(str(out/'DOC01.docx'),ReadOnly=True,AddToRecentFiles=False)
    after=audit(d)
    d.Close(False)
    save('word.json',[before,after])
    print(before,after==before)
finally:
    w.Quit(False)
