"""Allow running as ``python -m pasyans``.

Delegates to the top-level ``pasyans4.py`` script, which is the composition
root and GUI controller.  This indirection exists because pasyans4.py imports
FROM this package; importing it back into the package would create a circular
dependency.  ``runpy`` executes it exactly as ``python pasyans4.py`` would.
"""

import pathlib
import runpy
import sys

# Python version guard -- mirrors the check in pasyans4.py so that launching
# via ``python -m pasyans`` fails cleanly on an interpreter older than the
# project targets (see ``requires-python`` in pyproject.toml).
if sys.version_info < (3, 12):  # noqa: UP036 -- guard is intentional; catches direct .py runs on old interpreters  # pragma: no cover
	sys.exit(f"PyPasyans requires Python 3.12 or newer (found {sys.version.split()[0]}). Please install Python 3.12+ and re-run.")

# Locate pasyans4.py relative to this file (repo root = parent of pasyans/).
_root = pathlib.Path(__file__).resolve().parent.parent
_script = _root / "pasyans4.py"

if not _script.is_file():
	sys.exit(f"error: cannot locate entry-point script at {_script}")

runpy.run_path(str(_script), run_name="__main__")
