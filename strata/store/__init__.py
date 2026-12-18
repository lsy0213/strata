import sqlite3
from contextlib import contextmanager
from strata.config import OUT,DB_PATH


TABLES = """
CREATE TABLE IF NOT EXISTS jobs (
  k TEXT, version TEXT, algorithm TEXT, mine TEXT, split TEXT, sha TEXT,
  state TEXT, attempts INTEGER, seconds REAL, error TEXT,
  PRIMARY KEY(k,version));
CREATE TABLE IF NOT EXISTS candidates (
  id INTEGER PRIMARY KEY, k TEXT, version TEXT, loc TEXT, kind TEXT, raw TEXT,
  value TEXT, evidence TEXT, issue TEXT, state TEXT DEFAULT '待复核',
  UNIQUE(k,version,loc));
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY, corrected TEXT, note TEXT, reviewer TEXT, stamp REAL);
"""

VIEWS = """
CREATE VIEW IF NOT EXISTS latest_jobs AS
  SELECT j.* FROM jobs j WHERE j.state='ready' AND j.rowid=(
      SELECT max(t.rowid) FROM jobs t WHERE t.k=j.k AND t.state='ready');
CREATE VIEW IF NOT EXISTS latest_candidates AS
  SELECT c.* FROM candidates c JOIN latest_jobs j USING(k,version);
CREATE VIEW IF NOT EXISTS accepted AS
  SELECT c.id,j.mine,j.sha,c.k,c.version,j.algorithm,c.loc,c.kind,c.raw,d.corrected,c.evidence,
         d.note,d.reviewer,d.stamp FROM candidates c JOIN decisions d USING(id)
         JOIN jobs j USING(k,version) WHERE c.state='已采纳' AND j.state='ready';
CREATE VIEW IF NOT EXISTS review_feedback AS
  SELECT c.k,c.version,j.algorithm,j.sha,j.mine,c.loc,c.kind,c.raw,c.value,c.evidence,c.state,d.*
  FROM candidates c JOIN jobs j USING(k,version) JOIN decisions d ON d.id=c.id WHERE j.split='dev';
CREATE VIEW IF NOT EXISTS stratum AS
  SELECT id,mine,sha,k,version,loc,json_extract(evidence,'$.hole') hole,
    CAST(substr(loc,2) AS INTEGER) seq,
    CAST(json_extract(corrected,'$.depth') AS REAL) bottom_m,
    CAST(json_extract(corrected,'$.thickness') AS REAL) thickness_m,
    evidence,stamp FROM accepted WHERE kind='分层';
CREATE VIEW IF NOT EXISTS layer_candidates AS
  SELECT c.id,j.mine,j.sha,c.k,c.version,c.loc,json_extract(c.evidence,'$.hole') hole,
    CAST(json_extract(c.value,'$.depth') AS REAL) bottom_m,
    CAST(json_extract(c.value,'$.thickness') AS REAL) thickness_m,
    c.state,c.issue,c.evidence FROM candidates c JOIN jobs j USING(k,version) WHERE c.kind='分层';
CREATE VIEW IF NOT EXISTS drawing_candidates AS
  SELECT c.id,j.mine,j.sha,c.k,c.version,c.loc,c.raw,c.kind,c.issue,c.evidence
  FROM candidates c JOIN jobs j USING(k,version)
  WHERE j.split='dev' AND c.k LIKE 'CAD%' AND c.kind!='图签文字';
CREATE VIEW IF NOT EXISTS borehole_candidates AS
  SELECT c.id,j.mine,j.sha,c.k,c.version,c.loc,c.raw,
    json_extract(c.evidence,'$.xy_m') xy_m,json_extract(c.evidence,'$.pair') pair,
    c.kind,c.state,c.issue,c.evidence FROM candidates c JOIN jobs j USING(k,version)
  WHERE c.kind IN ('钻孔','孔位圆');
CREATE VIEW IF NOT EXISTS fault_candidates AS
  SELECT c.id,j.mine,j.sha,c.k,c.version,c.loc,c.raw,
    CASE WHEN json_extract(c.evidence,'$.throw_unit')='m' THEN CAST(json_extract(c.evidence,'$.throw') AS REAL) END throw_m,
    CAST(json_extract(c.evidence,'$.dip') AS REAL) dip_deg,
    c.state,c.issue,c.evidence FROM candidates c JOIN jobs j USING(k,version) WHERE c.kind='断层';
CREATE VIEW IF NOT EXISTS roadway_candidates AS
  SELECT c.id,j.mine,j.sha,c.k,c.version,c.loc,c.raw,
    json_extract(c.evidence,'$.points_m') points_m,c.kind,c.state,c.issue,c.evidence
  FROM candidates c JOIN jobs j USING(k,version) WHERE c.kind IN ('巷道','巷道线');
"""


def initialize(db):
    columns={r[1] for r in db.execute("PRAGMA table_info(jobs)")}
    if columns and 'version' not in columns:
        # IDs are preserved so decisions and cross_check keep referring to the same records.
        db.executescript("""
        BEGIN IMMEDIATE;
        DROP VIEW IF EXISTS accepted;
        DROP VIEW IF EXISTS review_feedback;
        DROP VIEW IF EXISTS stratum;
        DROP VIEW IF EXISTS drawing_candidates;
        ALTER TABLE jobs RENAME TO jobs_v1;
        ALTER TABLE candidates RENAME TO candidates_v1;
        """+TABLES+"""
        INSERT INTO jobs(k,version,algorithm,mine,split,sha,state,attempts,seconds,error)
          SELECT j.k,'legacy:'+substr(j.sha,1,16),
                 coalesce((SELECT json_extract(c.evidence,'$.algorithm')
                           FROM candidates_v1 c WHERE c.k=j.k LIMIT 1),'legacy-v1'),
                 j.mine,j.split,j.sha,j.state,j.attempts,j.seconds,j.error FROM jobs_v1 j;
        INSERT INTO candidates(id,k,version,loc,kind,raw,value,evidence,issue,state)
          SELECT c.id,c.k,'legacy:'+substr(j.sha,1,16),c.loc,c.kind,c.raw,
                 c.value,c.evidence,c.issue,c.state FROM candidates_v1 c JOIN jobs_v1 j USING(k);
        DROP TABLE candidates_v1;
        DROP TABLE jobs_v1;
        """+VIEWS+"COMMIT;")
    else:
        db.executescript(TABLES+VIEWS)


@contextmanager
def database(path=None):
    OUT.mkdir(parents=True, exist_ok=True)
    location=path or DB_PATH
    if path is None:
        DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    db = sqlite3.connect(location,timeout=20)
    db.row_factory = sqlite3.Row
    try:
        initialize(db)
        yield db
    finally:
        db.close()
