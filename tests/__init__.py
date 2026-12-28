"""测试包：把 src 加入 sys.path，使 unittest discover 无需 PYTHONPATH。"""

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent.parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
