"""NeoPod's own card tools, copied unchanged from tools/ (GPL-3.0, commit 783d749).

They import each other by bare name, so this folder goes on sys.path. Keeping the
files byte-identical to upstream is what guarantees the output matches the firmware.
"""
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
