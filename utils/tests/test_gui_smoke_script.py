#!/usr/bin/env python3
"""Tests for utils/gui_smoke.sh -- the only thing in this repo that runs main() end to end.

Booting Tk here would tie the suite to a window server, so these check the invariants that break
silently: the port really coming from the OS, the health poll having a deadline, the quit-path exit
code still being asserted as a pair, the probe staying read-only, and the gate staying out of
`make check` (it opens a real window, so CI cannot own it).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "utils" / "gui_smoke.sh"
MAKEFILE = ROOT / "Makefile"


def _body() -> str:
	return SCRIPT.read_text(encoding="utf-8")


def test_script_parses():
	assert SCRIPT.is_file(), f"{SCRIPT} missing"
	if shutil.which("sh"):
		out = subprocess.run(["sh", "-n", str(SCRIPT)], capture_output=True, text=True)
		assert out.returncode == 0, f"gui_smoke.sh does not parse:\n{out.stderr}"


def test_port_is_probed_not_assumed():
	body = _body()
	assert 's.bind(("127.0.0.1",0))' in body, "port must come from the OS, not a constant"
	assert not re.search(r"--port\s+[0-9]{4}", body), "hard-coded port found"


def test_health_poll_is_bounded_and_survives_a_dead_process():
	body = _body()
	m = re.search(r"while \[ \"\$i\" -lt (\d+) \](.*?)^done", body, re.S | re.M)
	assert m, "no bounded health poll"
	attempts = int(m.group(1))
	sleep = re.search(r"sleep ([\d.]+)", m.group(2))
	assert sleep, "poll needs a sleep between attempts"
	budget = attempts * float(sleep.group(1))
	assert 15 <= budget <= 60, f"health budget of {budget:.0f}s is either too tight or will hang CI"
	assert 'kill -0 "$APP_PID"' in m.group(2), "poll must notice a process that dies during startup"


def test_quit_path_exit_code_is_asserted_as_a_pair():
	"""quit_clicked() ends in sys.exit(69); asserting 0|69 catches that function ceasing to be itself."""
	body = _body()
	assert re.search(r"\$\(wait \"\$APP_PID\"\)|wait \"\$APP_PID\"", body), "must reap the app to learn its exit code"
	assert re.search(r"case \"\$RC\" in\s*\n\s*0 \| 69", body), "exit code must stay asserted as the pair 0|69"
	assert "kill -TERM" in body, "must close via SIGTERM rather than kill -9, or the quit path is never exercised"


def test_probe_is_read_only():
	"""A POST would mutate a board or leave an approval behind; the gate must stay observation-only."""
	body = _body()
	# NB `\s`, not [[:space:]] -- POSIX classes are not a thing inside a Python character class.
	assert not re.search(r"-X\s*(POST|PUT|PATCH|DELETE)", body), "smoke probe must not write"
	for route in ("/health", "/operator/pending"):
		assert route in body, f"gate no longer exercises {route}"


def test_version_comes_from_the_package_not_a_literal():
	"""Hard-coding the expected version would make every release bump fail the gate."""
	body = _body()
	assert "from pasyans import __version__" in body, "expected version must be read from the package"
	assert not re.search(r"EXPECTED_VERSION=\"?0\.\d", body), "expected version hard-coded"


def test_failures_are_visible():
	body = _body()
	assert "Traceback (most recent call last)" in body, "a swallowed traceback would pass the gate"
	assert re.search(r"tail -40 \"\$LOG\"", body), "fail() must dump the app log"


def test_skips_loudly_without_a_window_server():
	body = _body()
	skip = re.search(r"if ! python3 -c 'import tkinter.*?\nfi", body, re.S)
	assert skip, "no window-server preflight"
	assert re.search(r"SKIP:", skip.group(0)) and re.search(r"exit 0", skip.group(0)), "skip must announce itself and exit 0"


def test_gate_stays_out_of_make_check():
	"""Documented decision: it opens a real window, so `check` (and thus CI) must not depend on it."""
	make = MAKEFILE.read_text(encoding="utf-8")
	check = re.search(r"^check:[^\n]*", make, re.M)
	assert check, "no `check` target in Makefile"
	assert "gui-smoke" not in check.group(0), "gui-smoke belongs in its own target, not check"
	assert re.search(r"^gui-smoke:", make, re.M), "gui-smoke target missing"
