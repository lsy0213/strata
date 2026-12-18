"""Compare frozen Word conversion with a read-only copy of its input."""
import json, hashlib, shutil, tempfile
from pathlib import Path
import win32com.client

from strata.config import ROOT as root
s1 = root/'s1'
files = json.loads((s1/'manifest.json').read_text('utf-8-sig'))
sha = lambda b: hashlib.sha256(b).hexdigest()
word = win32com.client.DispatchEx('Word.Application')


def audit(path):
    doc = word.Documents.Open(str(path), ReadOnly=True, AddToRecentFiles=False)
    try:
        return dict(body=sha(doc.Content.Text.encode()), count=doc.Tables.Count,
                    tables=[(t.Range.Cells.Count,sha(t.Range.Text.encode())) for t in doc.Tables])
    finally:
        doc.Close(False)


try:
    word.Visible = False
    word.AutomationSecurity = 3
    word.DisplayAlerts = 0
    for key, target in [('DOC01',root/'s0/output/DOC01.docx'),('W2',s1/'W2.docx')]:
        src = next(x for x in files if x['id']==key)
        with tempfile.TemporaryDirectory(dir=root/'s4') as folder:
            old = Path(folder)/(key+'.doc')
            shutil.copyfile(src['path'],old)
            assert sha(old.read_bytes())==src['sha256']
            before,after = audit(old),audit(target)
            assert before==after,key
            (root/'s4'/(key+'-audit.json')).write_text(json.dumps(
                dict(before=before,after=after,sha=sha(target.read_bytes()))))
            print(key,before['count'],'tables OK')
finally:
    word.Quit(False)
