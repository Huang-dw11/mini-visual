from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Tests must never talk to a live root supervisor or mutate data/lab_state.json.
_TEST_DIR = Path(tempfile.mkdtemp(prefix="mini-visual-tests-"))
os.environ.setdefault("MINIVISUAL_SOCKET", str(_TEST_DIR / "supervisor.sock"))
os.environ.setdefault("MINIVISUAL_STATE", str(_TEST_DIR / "lab_state.json"))
