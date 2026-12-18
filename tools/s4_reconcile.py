"""Derive development comparisons after extraction. Never update first predictions."""
from pathlib import Path
import json, sys
from decimal import Decimal, InvalidOperation
from strata.config import OUT
from strata.store import database
from strata.eval.s4 import align


def reconcile(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS cross_check(
      id INTEGER PRIMARY KEY, depth_loc TEXT, thick_loc TEXT, reason TEXT);
    """)
    cells = dict(db.execute("SELECT loc,raw FROM latest_candidates WHERE k='TAB01'"))
    if not cells:
        raise ValueError('需先导入开发孔台账')
    count=bad=0
    missing=[]
    with db:
        keys=db.execute("SELECT DISTINCT k FROM latest_candidates WHERE k LIKE 'IMG%' AND kind='分层'").fetchall()
        for key, in keys:
            rows=db.execute("SELECT id,loc,value,evidence FROM latest_candidates WHERE k=? AND kind='分层' ORDER BY id",(key,)).fetchall()
            hole=json.loads(rows[0]['evidence'])['hole']
            ref=[]
            locs=[]
            for loc,raw in cells.items():
                if not loc.startswith(hole+'!C'):
                    continue
                thick=loc.replace('!C','!D')
                try:
                    pair=[float(Decimal(raw)),float(Decimal(cells[thick]))]
                except (KeyError,InvalidOperation):
                    continue
                ref.append(pair);locs.append((loc,thick))
            order=sorted(range(len(locs)),key=lambda i:int(locs[i][0].rsplit('!C',1)[1]))
            ref=[ref[i] for i in order];locs=[locs[i] for i in order]
            pred=[[v.get('depth'),v.get('thickness')] for v in (json.loads(r['value']) for r in rows)]
            for i,j,hits in align(pred,ref):
                if i is None:
                    missing.append(dict(k=key,depth_loc=locs[j][0],thick_loc=locs[j][1]))
                    continue
                row=rows[i]
                links=locs[j] if j is not None else ('','')
                reason='' if hits==2 else ('辅助台账未匹配' if j is None else '对照数值差异')
                db.execute('INSERT OR REPLACE INTO cross_check VALUES(?,?,?,?)',(row['id'],*links,reason))
                if reason:
                    bad+=1
                    db.execute("""UPDATE candidates SET issue=trim(issue||' 跨表待核 '||?)
                      WHERE id=? AND instr(issue,'跨表待核')=0 AND state='待复核'""",(' / '.join(links),row['id']))
                count+=1
    (OUT/'dev-comparison-missing.json').write_text(json.dumps(missing,ensure_ascii=False),encoding='utf8')
    print('unmatched reference rows',len(missing))
    print('dev comparisons and flags',count,bad)
    feedback = list(map(dict,db.execute('SELECT * FROM review_feedback')))
    (OUT/'feedback-dev.json').write_text(json.dumps(feedback,ensure_ascii=False),encoding='utf8')
    print('human feedback',len(feedback))


if __name__=='__main__':
    with database() as db: reconcile(db)
