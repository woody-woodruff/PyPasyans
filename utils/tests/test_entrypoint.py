"""
utils.tests.test_entrypoint -- smoke test for the shipped console entry point.

The packaged script is ``pypasyans = "pasyans4:main"`` (pyproject [project.scripts]).
``pasyans4.py`` is excluded from mypy, and the linters only *parse* imports rather
than execute them, so an import-time break in the GUI module would otherwise only
surface at launch.  Importing the module headlessly is safe: Tk is instantiated
only inside ``run(args)``, never at import time.
"""

from __future__ import annotations

import signal
from tkinter import StringVar
from typing import cast

import pytest

import pasyans4  # host module for these tests; main() is never called here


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


def test_arm_signal_handlers_routes_both_signals_to_quit(monkeypatch):
	class _FakeSignalModule:
		SIGINT = signal.SIGINT
		SIGTERM = signal.SIGTERM

		handlers = {}

		def signal(self, signum, handler):
			self.handlers[signum] = handler

	fake = _FakeSignalModule()
	monkeypatch.setattr(pasyans4, "signal", fake)

	fired = []
	pasyans4._arm_signal_handlers(lambda: fired.append("quit"))

	assert set(fake.handlers) == {fake.SIGINT, fake.SIGTERM}
	for signum in (fake.SIGINT, fake.SIGTERM):
		fake.handlers[signum](signum, None)
	assert fired == ["quit", "quit"]


def test_shutdown_bridge_stops_the_server_once_and_latches():
	calls = []

	class _FakeServer:
		def shutdown(self):
			calls.append("shutdown")

		def server_close(self):
			calls.append("server_close")

	st = _teardown_state(server=_FakeServer())

	pasyans4._shutdown_bridge(st)
	pasyans4._shutdown_bridge(st)  # idempotent: the GuiState latch blocks the second pass

	assert calls == ["shutdown", "server_close"]
	assert st.bridge_stopped.is_set()


def test_shutdown_bridge_without_a_server_is_a_noop():
	st = _teardown_state()
	pasyans4._shutdown_bridge(st)  # must not raise
	assert st.bridge_stopped.is_set() is False  # nothing was ever started


def test_quit_clicked_stops_the_bridge_before_destroying_the_window(monkeypatch):
	"""Order matters: closing the window while the web server still holds its port makes
	the next launch die with "Address already in use"."""
	events = []

	class _FakeServer:
		def shutdown(self):
			events.append("shutdown")

		def server_close(self):
			events.append("server_close")

	class _FakeRoot:
		def destroy(self):
			events.append("destroy")

	st = _teardown_state(root=_FakeRoot(), server=_FakeServer())

	def _exit(code):
		raise SystemExit(code)

	monkeypatch.setattr(pasyans4.sys, "exit", _exit)

	with pytest.raises(SystemExit) as excinfo:
		pasyans4.quit_clicked(st)

	assert excinfo.value.code == 69
	assert events == ["shutdown", "server_close", "destroy"]


class _TeardownRoot:
	def destroy(self):
		pass


class _TeardownVar:
	def set(self, value: str) -> None:  # pragma: no cover - teardown never writes
		raise AssertionError("teardown must not touch the status vars")


def _teardown_state(root=None, server=None):
	"""A GuiState carrying just what the teardown path touches."""
	from pasyans.app import GuiState

	return GuiState(
		model=None,  # type: ignore[arg-type]
		faces=None,  # type: ignore[arg-type]
		pimages=[],
		slot_images={},
		card_size=10,
		mat_border=1,
		nat_border=1,
		seed_var=cast("StringVar", _TeardownVar()),
		status_msg=cast("StringVar", _TeardownVar()),
		status_revealed=cast("StringVar", _TeardownVar()),
		status_matches=cast("StringVar", _TeardownVar()),
		sessions_dir=None,  # type: ignore[arg-type]
		web_server=server,
		root=root if root is not None else _TeardownRoot(),
	)


def _run_main(monkeypatch, *argv):
	import logging

	import pytest

	import pasyans4

	# main()'s module import configures logging process-wide; hand the process back
	# as we found it so later suites see their own handlers only.
	root = logging.getLogger()
	flagged = logging.getLogger("pasyans")
	saved_handlers, saved_prop = root.handlers[:], flagged.handlers[:]
	saved_flag = getattr(flagged, "_pasyans_configured", False)
	monkeypatch.setattr("sys.argv", ["pasyans4", *argv])
	try:
		with pytest.raises(SystemExit) as excinfo:
			pasyans4.main()
	finally:
		for handler in list(root.handlers):
			if handler not in saved_handlers:
				root.removeHandler(handler)
				handler.close()
		root.handlers[:] = saved_handlers
		flagged.handlers[:] = saved_prop
		flagged._pasyans_configured = saved_flag  # type: ignore[attr-defined]
	return excinfo.value.code or 0


def test_dry_run_exits_zero_before_any_window(capsys, monkeypatch):
	code = _run_main(monkeypatch, "--dry-run", "--seed", "1")
	out = capsys.readouterr().out
	assert code == 0
	assert "dry run:" in out


def test_self_test_passes_on_a_fresh_boot(capsys, monkeypatch):
	code = _run_main(monkeypatch, "--self-test")
	out = capsys.readouterr().out
	assert code == 0
	assert "self-test:" in out and "FAILED" not in out


def test_list_sources_without_sources_is_exit_two(capsys, monkeypatch):
	code = _run_main(monkeypatch, "--list-sources")
	err = capsys.readouterr().err
	assert code == 2
	assert "--list-sources needs --sources" in err


def test_dump_cards_without_sources_is_exit_two(tmp_path, capsys, monkeypatch):
	code = _run_main(monkeypatch, "--dump-cards", str(tmp_path / "faces"))
	err = capsys.readouterr().err
	assert code == 2
	assert "--dump-cards needs --sources" in err


def test_list_sources_counts_the_fixture_pool(capsys, monkeypatch):
	from pathlib import Path as _Path

	root = _Path(__file__).resolve().parents[2]
	code = _run_main(monkeypatch, "--list-sources", "--sources", str(root / "LoremIpsoCards"))
	out = capsys.readouterr().out
	assert code == 0
	assert "sources accepted" in out


def test_main_parses_argv_and_delegates_to_run(monkeypatch):
	"""``main()`` must be argv parsing plus one hand-off to ``run(args)``.

	The modular refactor's endpoint: everything after argument parsing lives in ``run``, so an
	embedded launcher can build its own namespace without faking ``sys.argv``. This pins that
	contract -- ``main`` receives nothing itself, and what it forwards is exactly what
	``parse_args`` makes of argv.
	"""
	import argparse
	import sys

	import pasyans4
	from pasyans.cli import build_parser, parse_args

	captured: list[argparse.Namespace] = []
	monkeypatch.setattr(pasyans4, "run", captured.append)
	monkeypatch.setattr(sys, "argv", ["pypasyans", "--size", "120"])

	pasyans4.main()

	assert len(captured) == 1, f"main() called run {len(captured)} times; expected exactly once"
	expected = parse_args(build_parser())
	got = captured[0]
	assert got.size == expected.size == 120
	assert got.rows == expected.rows and got.cols == expected.cols


class _LoopRoot:
	"""Stand-in for Tk's root: records the ORDER of schedules vs entering the loop."""

	def __init__(self, loop_error=None):
		self.events = []
		self.mainloop_calls = 0
		self._error = loop_error

	def after(self, delay, func=None):
		self.events.append(("after", delay, func))
		return f"job-{len(self.events)}"

	def mainloop(self):
		self.mainloop_calls += 1
		self.events.append(("mainloop",))
		if self._error is not None:
			raise self._error


def _quiet_signals(monkeypatch) -> None:
	"""Keep the process' signal table out of it; test_arm_signal_handlers covers the handlers."""
	monkeypatch.setattr(pasyans4, "_arm_signal_handlers", lambda *_a: None)


def test_run_gui_loop_arms_every_pump_before_entering_the_loop(monkeypatch) -> None:
	"""A timer scheduled AFTER ``mainloop()`` would never fire: face loading, the clock and
	the event pump all depend on timers armed BEFORE the loop starts."""
	_quiet_signals(monkeypatch)
	root = _LoopRoot()
	pumped = []
	pumps = [(50, lambda: pumped.append("faces")), (1000, lambda: pumped.append("clock"))]

	try:
		run_gui_loop_with_stub_mainloop(root, pumps)
	except Exception:  # noqa: BLE001 - stub mainloop returns immediately; teardown may run
		pass

	kinds = [e[0] for e in root.events]
	first_loop = kinds.index("mainloop")
	armed = root.events[:first_loop]
	assert [e[0] for e in armed] == ["after", "after"], "both pumps must be scheduled before mainloop"
	assert all(e[1] > 0 for e in armed), "every schedule needs a positive delay"


def test_run_gui_loop_runs_the_shutdown_fallback_when_mainloop_raises(monkeypatch) -> None:
	"""Whatever ends the loop -- a raised error or a normal close -- the web layer must still
	be torn down, because the ``finally`` in ``run_gui_loop`` owns that when the close box did
	not get there first."""
	_quiet_signals(monkeypatch)
	root = _LoopRoot(loop_error=RuntimeError("mainloop interrupted"))
	shutdowns = []

	with pytest.raises(RuntimeError):
		pasyans4.run_gui_loop(
			root,
			[(50, lambda: None)],
			on_quit=lambda: None,
			on_shutdown=lambda: shutdowns.append("down"),
		)

	assert shutdowns == ["down"], "on_shutdown must run even when mainloop raises"


def run_gui_loop_with_stub_mainloop(root, pumps) -> None:
	"""Drive the real scheduler path but let mainloop return cleanly (no error)."""
	pasyans4.run_gui_loop(root, pumps, on_quit=lambda: None, on_shutdown=lambda: None)
