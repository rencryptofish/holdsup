"""Use the exact standalone checker sent to the authors.

Load it by path so the earlier experiment's transfer.py cannot shadow the
directory with the same name when running all research tests together.
"""

from pathlib import Path
from runpy import run_path

_checker = run_path(str(Path(__file__).resolve().parent / "transfer" / "build.py"))
build = _checker["build"]
unique = _checker["unique"]
