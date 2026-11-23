"""
utils.tests.test_entrypoint -- smoke test for the shipped console entry point.

The packaged script is ``pypasyans = "pasyans4:main"`` (pyproject [project.scripts]).
``pasyans4.py`` is excluded from mypy, and the linters only *parse* imports rather
than execute them, so an import-time break in the GUI module would otherwise only
surface at launch.  Importing the module headlessly is safe: Tk is instantiated
only inside ``main()``, never at import time.
"""

from __future__ import annotations


def test_pasyans4_imports_headlessly_and_exposes_main():
	# Importing must not require a display (no Tk() at module scope) and the
	# console-script target ``main`` must be a callable.
	import pasyans4

	assert callable(pasyans4.main)
