"""
utils.tests.test_entrypoint -- smoke test for the shipped console entry point.

The packaged script is ``pypasyans = "pasyans4:main"`` (pyproject [project.scripts]).
``pasyans4.py`` is excluded from mypy, and the linters only *parse* imports rather
than execute them, so an import-time break in the GUI module would otherwise only
surface at launch.  Importing the module headlessly is safe: Tk is instantiated
only inside ``main()``, never at import time.
"""

from __future__ import annotations

from collections.abc import Callable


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


def test_arm_signal_handlers_routes_both_signals_to_quit_clicked(monkeypatch):
	"""Ctrl-C must take the quit-button path, not a raw process kill."""
	import signal as real_signal

	import pasyans4

	registered: dict[int, Callable[[int, object], object]] = {}

	class _FakeSignal:
		SIGINT = real_signal.SIGINT
		SIGTERM = real_signal.SIGTERM

		@staticmethod
		def signal(signum, handler):
			registered[signum] = handler

	monkeypatch.setattr(pasyans4, "signal", _FakeSignal)
	calls: list[int] = []
	monkeypatch.setattr(pasyans4, "quit_clicked", lambda: calls.append(1))

	pasyans4._arm_signal_handlers()

	assert set(registered) == {real_signal.SIGINT, real_signal.SIGTERM}
	for handler in registered.values():
		handler(real_signal.SIGINT, None)
	assert len(calls) == 2, "both handlers must funnel into quit_clicked()"


def test_shutdown_bridge_stops_the_server_and_clears_the_global(monkeypatch):
	import pasyans4

	order: list[str] = []

	class _FakeServer:
		def shutdown(self) -> None:
			order.append("shutdown")

		def server_close(self) -> None:
			order.append("server_close")

	monkeypatch.setattr(pasyans4, "_web_server", _FakeServer())
	pasyans4._shutdown_bridge()
	assert order == ["shutdown", "server_close"], "must drain workers before closing the socket"
	assert pasyans4._web_server is None


def test_shutdown_bridge_without_a_bridge_is_a_noop(monkeypatch):
	import pasyans4

	monkeypatch.setattr(pasyans4, "_web_server", None)
	pasyans4._shutdown_bridge()  # must not raise
	assert pasyans4._web_server is None
