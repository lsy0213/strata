import json
import time
import argparse
from strata.ingest import manifest
from strata.parse import parse
from strata.store import database


def ingest(db,f,interrupt=False):
    k = f['id']
    old = db.execute('SELECT * FROM jobs WHERE k=?',(k,)).fetchone()
    if old:
        if old['sha']!=f['sha256']: raise ValueError('换版需要新批次')
        if old['state']=='ready': return 0
    started = time.monotonic()
    with db:
        db.execute("""INSERT INTO jobs VALUES(?,?,?,?,'running',1,0,'')
          ON CONFLICT(k) DO UPDATE SET state='running',attempts=attempts+1""",
          (k,f['mine'],f['split'],f['sha256']))
    try:
        with db:
            count = 0
            for loc,kind,raw,v,meta,issue in parse(f):
                db.execute('INSERT INTO candidates(k,loc,kind,raw,value,evidence,issue) VALUES(?,?,?,?,?,?,?)',
                           (k,loc,kind,raw,json.dumps(v,ensure_ascii=False,default=str),json.dumps(meta,ensure_ascii=False),issue))
                count += 1
                if interrupt: raise InterruptedError(k)
            if not count: raise ValueError('空结果')
            db.execute("UPDATE jobs SET state='ready',seconds=?,error='' WHERE k=?",(time.monotonic()-started,k))
            return count
    except Exception as exc:
        with db:
            db.execute("UPDATE jobs SET state='failed',error=? WHERE k=?",(type(exc).__name__,k))
        raise



def main():
    parser = argparse.ArgumentParser(description="导入白名单资料")
    parser.add_argument("splits", choices=["dev", "val", "test"], nargs="+")
    parser.add_argument('--samples', nargs='+', help='仅导入指定白名单编号')
    args = parser.parse_args()
    with database() as db:
        for k, f in manifest().items():
            if f["split"] in args.splits and (not args.samples or k in args.samples):
                print(k, ingest(db, f), flush=True)
