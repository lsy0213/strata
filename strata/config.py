import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("STRATA_DATA_DIR", PROJECT.parent/"agent-lab-local")).resolve()
S0, S1 = ROOT/"s0/output", ROOT/"s1"
OUT = Path(os.environ.get("STRATA_OUTPUT_DIR", ROOT/"s4")).resolve()
EXTRA_MANIFEST = Path(os.environ['STRATA_EXTRA_MANIFEST']).resolve() if 'STRATA_EXTRA_MANIFEST' in os.environ else None
DB_PATH = Path(os.environ.get('STRATA_DB_PATH', OUT/'mine.sqlite')).resolve()
