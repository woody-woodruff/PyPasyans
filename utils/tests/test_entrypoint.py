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


def test_no_definitions_after_the_main_guard():
	"""Every top-level def/class must precede the ``if __name__`` entry point.

	Under ``__main__``, ``pasyans4`` calls ``main()`` straight from that guard, so
	any function defined *below* it does not exist yet when ``main()`` runs -- a
	latent ``NameError``. The import-based test above cannot see this (import skips
	the guard but still binds every name), so we check the structure directly.
	Regression guard for refactor Phase 3, where helpers were appended past the
	guard and broke launch while staying green in the suite.
	"""
	import ast
	from pathlib import Path

	src = (Path(__file__).resolve().parents[2] / "pasyans4.py").read_text(encoding="utf-8")
	tree = ast.parse(src)
	guard = next(
		(n.lineno for n in tree.body if isinstance(n, ast.If) and getattr(getattr(n.test, "left", None), "id", "") == "__name__"),
		None,
	)
	assert guard is not None, "no __main__ entry-point guard found"
	last_def = max(
		(n.lineno for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))),
		default=0,
	)
	assert last_def < guard, f"a top-level definition sits at line {last_def}, after the entry-point guard at {guard}; move it above the guard"
