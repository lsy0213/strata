import json
import time
import argparse
from strata.ingest import manifest
from strata.parse import parse, revision
from strata.store import database


def ingest(db,f,interrupt=False):
    k=f['id']
    version,algorithm=revision(f)
    started=time.monotonic()
    db.execute("BEGIN IMMEDIATE")
    try:
        with db:
            old=db.execute('SELECT state FROM jobs WHERE k=? AND version=?',(k,version)).fetchone()
            if old and old['state']=='ready':
                return 0
            db.execute("""INSERT INTO jobs(k,version,algorithm,mine,split,sha,state,attempts,seconds,error)
                VALUES(?,?,?,?,?,?,'running',1,0,'')
                ON CONFLICT(k,version) DO UPDATE SET state='running',attempts=attempts+1""",
                (k,version,algorithm,f['mine'],f['split'],f['sha256']))
            count=0
            for loc,kind,raw,value,meta,issue in parse(f):
                db.execute('INSERT INTO candidates(k,version,loc,kind,raw,value,evidence,issue) VALUES(?,?,?,?,?,?,?,?)',
                           (k,version,loc,kind,raw,json.dumps(value,ensure_ascii=False,default=str),json.dumps(meta,ensure_ascii=False),issue))
                count+=1
                if interrupt: raise InterruptedError(k)
            if not count: raise ValueError('空结果')
            db.execute("UPDATE jobs SET state='ready',seconds=?,error='' WHERE k=? AND version=?",
                       (time.monotonic()-started,k,version))
            return count
    except Exception as exc:
        with db:
            db.execute("""INSERT INTO jobs(k,version,algorithm,mine,split,sha,state,attempts,seconds,error)
                VALUES(?,?,?,?,?,?,'failed',1,?,?)
                ON CONFLICT(k,version) DO UPDATE SET state='failed',attempts=attempts+1,
                    seconds=excluded.seconds,error=excluded.error""",
                (k,version,algorithm,f['mine'],f['split'],f['sha256'],time.monotonic()-started,type(exc).__name__))
        raise


def main():
    parser=argparse.ArgumentParser(description="导入白名单资料")
    parser.add_argument("splits",choices=["dev","val","test"],nargs="+")
    parser.add_argument('--samples',nargs='+',help='仅导入指定白名单编号')
    args=parser.parse_args()
    failures=[]
    with database() as db:
        for k,f in manifest().items():
            if f["split"] in args.splits and (not args.samples or k in args.samples):
                try:
                    print(k,ingest(db,f),flush=True)
                except Exception as error:
                    print(k,type(error).__name__,str(error),flush=True)
                    failures.append(k)
    if failures:
        raise SystemExit(f"导入失败: {', '.join(failures)}")
