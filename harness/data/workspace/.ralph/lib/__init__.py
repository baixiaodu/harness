# Ralph State Library - Pydantic v2 Schemas
import sys
from pathlib import Path

# Ensure lib/ directory is on sys.path so compiled .so modules can import siblings
_lib_dir = str(Path(__file__).parent.resolve())
if _lib_dir not in sys.path:
    sys.path.insert(0, _lib_dir)
