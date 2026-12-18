"""Separate evaluation process. Never import these references into the website."""
from pathlib import Path
import json, sys, tempfile, collections
from decimal import Decimal
from strata.config import OUT, S1
from strata.store import database
from strata.ingest import load, manifest
from strata.extract import ingest
from strata.review import apply_review, Decision, HTTPException


def close(a,b):
    return a is not None and b is not None and abs(Decimal(str(a))-Decimal(str(b)))<=Decimal('.01')


def score(pred,ref):
    # Global monotone alignment. Prefer two hits, then one, then substitution.
    dp = {(0,0):(0,None)}
    for i in range(len(pred)+1):
        for j in range(len(ref)+1):
            if not i+j: continue
            options = []
            if i: options.append((dp[i-1,j][0]+2,(i-1,j)))
            if j: options.append((dp[i,j-1][0]+2,(i,j-1)))
            if i*j:
                hits = sum(map(close,pred[i-1],ref[j-1]))
                options.append((dp[i-1,j-1][0]+[3,1,0][hits],(i-1,j-1)))
            dp[i,j] = min(options)
    summary = collections.Counter(ref=len(ref),pred=sum(v is not None for pair in pred for v in pair),
                                  tp=0,missing=0,duplicate=0,extra=0)
    errors = []
    while i+j:
        a,b = dp[i,j][1]
        hits = 0
        if a==i: summary['missing']+=1
        elif b==j:
            summary['extra']+=1
            if any(close(pred[a][0],r[0]) for r in ref): summary['duplicate']+=1
        else:
            hits = sum(map(close,pred[a],ref[b]))
            summary['tp']+=hits
        if hits<2: errors.append(dict(pred=i if i>a else None,ref=j if j>b else None,hits=hits))
        i,j=a,b
    return summary,errors[::-1]


def report(db):
    refs = load(S1/'reference.json')
    totals = collections.defaultdict(collections.Counter)
    for k in ('B1','H1','B2','B3','H2'):
        f = manifest()[k]
        rows = [list(json.loads(r[0]).values()) for r in db.execute('SELECT value FROM candidates WHERE k=? ORDER BY id',(k,))]
        target = [r for r in refs if r['id']==k]
        summary,errors = score(rows,[r['value'] for r in target])
        totals[k].update(summary)
        if f['split']=='test':
            for name in ('test',f['mine']): totals[name].update(summary)
        (OUT/(k+'-proxy-errors.json')).write_text(json.dumps(errors))
    for k,c in totals.items():
        print('PROXY',k,dict(c),round(2*c['tp']/(2*c['ref']+c['pred']),4))
    for k in ('C2','K4','D2','W2','X2','F2'):
        target = [r for r in refs if r['id']==k]
        kinds = collections.Counter()
        for r in target:
            x = db.execute('SELECT kind,value FROM candidates WHERE k=? AND loc=?',(k,r['locator'])).fetchone()
            if x and json.loads(x[1])==r['value']: kinds[x[0]]+=1
        print(k,sum(kinds.values()),len(target),dict(kinds))
        assert sum(kinds.values())==len(target)
    assert db.execute("SELECT count(*) FROM candidates WHERE k='TAB01' AND loc LIKE 'INFO!%'").fetchone()[0]==0
    assert db.execute("SELECT count(*) FROM candidates WHERE k='TAB02' AND issue LIKE '%重复端点%'").fetchone()[0]
    assert db.execute("SELECT issue FROM candidates WHERE k='C2' AND loc='#D7C12'").fetchone()[0]
    assert not db.execute("SELECT k,loc FROM candidates GROUP BY k,loc HAVING count(*)>1").fetchall()
    print('jobs, rows, accepted',*[db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ['jobs','candidates','accepted']])


def recovery():
    files = manifest()
    with tempfile.TemporaryDirectory(dir=OUT) as td, database(Path(td)/'test.db') as db:
        try: ingest(db,files['IMG01'],interrupt=True)
        except InterruptedError: pass
        assert db.execute('SELECT state FROM jobs').fetchone()[0]=='failed'
        assert not db.execute('SELECT * FROM candidates').fetchall()
        for k in ('IMG01','TAB02','DOC01','CAD01'):
            assert ingest(db,files[k])>0
            assert ingest(db,files[k])==0
        def decide(row,value):
            apply_review(db,row,Decision(accept=True,value=value,note='自动化事务测试',checked=True),'test')
        for row,val in [(2,'{"depth":13,"thickness":6.2}'),(1,'{"depth":6.8,"thickness":6.78}'),
                        (db.execute("SELECT id FROM candidates WHERE k='TAB02' AND issue!=''").fetchone()[0],'0')]:
            try: decide(row,val)
            except HTTPException as e: assert e.status_code in (409,422)
            else: raise AssertionError(row)
        decide(1,'{"depth":6.8,"thickness":6.8}')
        decide(2,'{"depth":13,"thickness":6.2}')
        assert db.execute("SELECT count(*) FROM accepted WHERE loc!='' AND sha!='' AND json_extract(evidence,'$.box') IS NOT NULL").fetchone()[0]==2
        print('Atomic retry, repeat import, conflict gates, 2/2 evidence OK')


if __name__=='__main__':
    with database() as db: report(db)
    recovery()
