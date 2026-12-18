"""Derive development comparisons after extraction. Never update first predictions."""
from pathlib import Path
import json, sys
from decimal import Decimal, InvalidOperation
from strata.config import OUT
from strata.store import database


def reconcile(db):
    db.executescript("""
    CREATE VIEW IF NOT EXISTS review_feedback AS
      SELECT c.k,j.sha,j.mine,c.loc,c.kind,c.raw,c.value,c.evidence,c.state,d.*
      FROM candidates c JOIN jobs j USING(k) JOIN decisions d ON d.id=c.id
      WHERE j.split='dev';
    CREATE VIEW IF NOT EXISTS stratum AS
      SELECT id,mine,sha,k,loc,json_extract(evidence,'$.hole') hole,
        CAST(substr(loc,2) AS INTEGER) seq,
        CAST(json_extract(corrected,'$.depth') AS REAL) bottom_m,
        CAST(json_extract(corrected,'$.thickness') AS REAL) thickness_m,
        evidence,stamp FROM accepted WHERE kind='分层';
    CREATE VIEW IF NOT EXISTS drawing_candidates AS
      SELECT c.id,j.mine,j.sha,c.k,c.loc,c.raw,c.kind,c.issue,c.evidence
      FROM candidates c JOIN jobs j USING(k)
      WHERE j.split='dev' AND c.k LIKE 'CAD%' AND c.kind!='图签文字';
    CREATE TABLE IF NOT EXISTS cross_check(
      id INTEGER PRIMARY KEY, depth_loc TEXT, thick_loc TEXT, reason TEXT);
    """)
    cells = dict(db.execute("SELECT loc,raw FROM candidates WHERE k='TAB01'"))
    if not cells:
        raise ValueError('需先导入开发孔台账')
    count = bad = 0
    with db:
        for row in db.execute("SELECT id,loc,value,evidence FROM candidates WHERE k LIKE 'IMG%' AND kind='分层'"):
            # Row position can diverge after a miss. Treat the link only as a lead.
            i = int(row['loc'][1:])+1
            hole = json.loads(row['evidence'])['hole']
            locs = [f'{hole}!{col}{i}' for col in 'CD']
            vals = json.loads(row['value'])
            try:
                reason = '' if all(abs(Decimal(str(vals[field]))-Decimal(cells[loc]))<=Decimal('.01')
                                   for field,loc in zip(('depth','thickness'),locs)) else '同序行数值差异'
            except (KeyError,InvalidOperation):
                reason = '缺格或空值'
            db.execute('INSERT OR REPLACE INTO cross_check VALUES(?,?,?,?)',(row['id'],*locs,reason))
            if reason:
                bad += 1
                db.execute("""UPDATE candidates SET issue=trim(issue||' 跨表待核 '||?)
                    WHERE id=? AND instr(issue,'跨表待核')=0 AND state='待复核'""",(' / '.join(locs),row['id']))
            count += 1
    print('dev comparisons and flags',count,bad)
    feedback = list(map(dict,db.execute('SELECT * FROM review_feedback')))
    (OUT/'feedback-dev.json').write_text(json.dumps(feedback,ensure_ascii=False),encoding='utf8')
    print('human feedback',len(feedback))


if __name__=='__main__':
    with database() as db: reconcile(db)
