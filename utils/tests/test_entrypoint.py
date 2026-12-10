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


def test_quit_clicked_stops_the_bridge_before_destroying_the_window(monkeypatch):
	"""quit_clicked() owns shutdown, so it has to stop the web layer itself.

	The close box (WM_DELETE_WINDOW), the Quit button and SIGINT/SIGTERM all route through it,
	and each ends in sys.exit -- so nothing below ``mainloop`` can run afterwards. Before this,
	``_shutdown_bridge()`` sat unreachable at the end of ``main()`` and every real quit left
	the HTTP thread stopping only because the process went down with it.
	"""
	import pytest

	import pasyans4

	events: list[str] = []

	class _FakeServer:
		def shutdown(self) -> None:
			events.append("shutdown")

		def server_close(self) -> None:
			events.append("close")

	class _FakeRoot:
		def destroy(self) -> None:
			events.append("destroy")

	monkeypatch.setattr(pasyans4, "_web_server", _FakeServer())
	# `root` exists only once main() has built the window, so it may be absent here.
	monkeypatch.setattr(pasyans4, "root", _FakeRoot(), raising=False)
	with pytest.raises(SystemExit) as excinfo:
		pasyans4.quit_clicked()
	assert excinfo.value.code == 69, "exit 69 is what `make gui-smoke` asserts on"
	assert events == ["shutdown", "close", "destroy"], f"wrong teardown order: {events}"


# ---------------------------------------------------------------------------
# Pre-flight flags must exit from main() itself, before any Tk window exists.
# ---------------------------------------------------------------------------
# These call main() IN-process (the flags return before build_shell), which
# both pins the CLI contract and lifts entry-point coverage.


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
