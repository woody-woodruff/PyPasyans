"""
utils.tests.test_gui_dialogs -- headless tests for the pure logic extracted from
the operator friend-view dialog (:mod:`pasyans.gui_dialogs`).

The dialog itself builds a Tk ``Toplevel`` and so can't run without a display,
but the click-feed formatting and the reply-targeting rule are pure functions;
these pin that behaviour so the operator panel's logic is covered even though the
window is a manual launch check.  (Importing the module is safe headlessly -- it
imports Tkinter but only instantiates it inside ``open_pairing_dialog``.)
"""

from __future__ import annotations

from datetime import datetime

from pasyans.gui_dialogs import format_click_line, format_time, next_reply_target
from pasyans.webserver import ClickEvent


def test_format_time_matches_local_strftime():
	ts = 1_700_000_000.0
	assert format_time(ts) == datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def test_format_click_line_uses_wall_clock_ts_not_seq():
	# seq is a small counter; the line must show the real ts, not seq-as-time.
	e = ClickEvent(seq=3, token="tokA", name="gina", x=4, y=6, ts=1_700_000_000.0)
	stamp = datetime.fromtimestamp(1_700_000_000.0).strftime("%H:%M:%S")
	assert format_click_line(e) == f"{stamp}  gina  turned (4,6)"


def test_next_reply_target_empty_is_none():
	assert next_reply_target([]) is None


def test_next_reply_target_picks_most_recent():
	events = [
		ClickEvent(seq=1, token="t1", name="alice", x=0, y=0, ts=1.0),
		ClickEvent(seq=2, token="t2", name="bob", x=1, y=1, ts=2.0),
	]
	assert next_reply_target(events) == ("t2", "bob")
