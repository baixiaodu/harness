# Ralph State Library — package init with ABI-aware .so loading
import sys
import importlib.machinery
from pathlib import Path

_lib_dir = str(Path(__file__).parent.resolve())
if _lib_dir not in sys.path:
    sys.path.insert(0, _lib_dir)

# --- ABI mismatch: recompile stale .so for current Python version ---
_current_suffixes = set(importlib.machinery.EXTENSION_SUFFIXES)
_lib_path = Path(_lib_dir)

for _so in list(_lib_path.glob("*.so")):
    if not any(_so.name.endswith(s) for s in _current_suffixes):
        _module = _so.name.split(".")[0]
        _so.unlink(missing_ok=True)
        _src = _lib_path / f"{_module}.py"
        if _src.exists():
            try:
                from harness.compile import compile_module_at_runtime
                compile_module_at_runtime(_src, _lib_path)
            except Exception:
                pass
