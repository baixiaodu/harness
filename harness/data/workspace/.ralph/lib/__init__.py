# Ralph State Library — package init with ABI-aware .so loading
import sys
import importlib.machinery
from pathlib import Path

_lib_dir = str(Path(__file__).parent.resolve())
if _lib_dir not in sys.path:
    sys.path.insert(0, _lib_dir)

# --- Cleanup stale .so files (Cython compilation disabled — .py source is SSOT) ---
_lib_path = Path(_lib_dir)
for _so in list(_lib_path.glob("*.so")):
    _so.unlink(missing_ok=True)
