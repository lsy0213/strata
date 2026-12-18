import sqlite3
from contextlib import contextmanager
from strata.config import OUT


@contextmanager
def database(path=None):
    OUT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path or OUT/'mine.sqlite',timeout=20)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
          k TEXT PRIMARY KEY, mine TEXT, split TEXT, sha TEXT, state TEXT,
          attempts INTEGER, seconds REAL, error TEXT);
        CREATE TABLE IF NOT EXISTS candidates (
          id INTEGER PRIMARY KEY, k TEXT, loc TEXT, kind TEXT, raw TEXT,
          value TEXT, evidence TEXT, issue TEXT, state TEXT DEFAULT '待复核',
          UNIQUE(k,loc));
        CREATE TABLE IF NOT EXISTS decisions (
          id INTEGER PRIMARY KEY, corrected TEXT, note TEXT, reviewer TEXT, stamp REAL);
        CREATE VIEW IF NOT EXISTS accepted AS
          SELECT c.id,j.mine,j.sha,c.k,c.loc,c.kind,c.raw,d.corrected,c.evidence,
                 d.note,d.reviewer,d.stamp FROM candidates c JOIN decisions d USING(id)
                 JOIN jobs j USING(k) WHERE c.state='已采纳' AND j.state='ready';
        """)
        yield db
    finally:
        db.close()


