"""Tests for :func:`pasyans4.save_session` after its GuiState migration (T3).

The session document is the contract between Save and Open; these exercise the
real writer against a real ``BoardModel`` and a tmp_path sessions directory --
no Tk, no dialogs, nothing written into the repo's own ``sessions/`` folder.
"""

from __future__ import annotations

import json
import pathlib
from tkinter import StringVar
from typing import cast

import pasyans4  # host module for save_session; main() is never called
from pasyans.app import GuiState
from pasyans.faces import FaceStore
from pasyans.model import BoardModel


class _Var:
	"""Enough of ``tk.StringVar`` for the status bar writes."""

	def __init__(self) -> None:
		self.value = ""

	def set(self, value: str) -> None:
		self.value = value


def _state(model: BoardModel, sessions_dir: pathlib.Path, msg: _Var) -> GuiState:
	return GuiState(
		model=model,
		faces=cast(FaceStore, None),
		pimages=[],
		slot_images={},
		card_size=10,
		mat_border=1,
		nat_border=1,
		seed_var=cast("StringVar", _Var()),
		status_msg=cast("StringVar", msg),
		status_revealed=cast("StringVar", _Var()),
		status_matches=cast("StringVar", _Var()),
		sessions_dir=sessions_dir,
	)


def test_save_session_writes_readable_document(deck_full, tmp_path):
	msg = _Var()
	st = _state(deck_full, tmp_path, msg)

	pasyans4.save_session(st)

	written = list(tmp_path.glob("pasyans_*.json"))
	assert len(written) == 1
	doc = json.loads(written[0].read_text())
	assert doc["grid_rows"] == 5 and doc["grid_cols"] == 5
	assert doc["deck_size"] == deck_full.deck_size
	assert len(doc["board"]) == 25
	assert doc["card_list"] == deck_full.card_list.tolist()
	assert doc["saved_at"] and doc["stamp"]
	assert msg.value.startswith("Session saved")


def test_save_session_creates_missing_directory(deck_full, tmp_path):
	target = tmp_path / "deeper"
	pasyans4.save_session(_state(deck_full, target, _Var()))
	assert list(target.glob("pasyans_*.json"))
