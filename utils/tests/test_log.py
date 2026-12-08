"""Tests for structured logging configuration (pasyans/log.py)."""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

import pytest

from pasyans import log as L


@pytest.fixture(autouse=True)
def _isolate_root_logger():
	"""Reset the shared ``pasyans`` logger around each test, then restore defaults."""
	root = logging.getLogger("pasyans")
	saved_handlers = root.handlers[:]
	saved_level = root.level
	saved_propagate = root.propagate
	saved_configured = getattr(root, "_pasyans_configured", False)
	# Clear the idempotence flag too: importing an entry point (or calling main())
	# in another test configures logging process-wide, and without this reset
	# configure_logging() below would silently short-circuit.
	root._pasyans_configured = False  # type: ignore[attr-defined]
	for handler in list(root.handlers):
		root.removeHandler(handler)
	yield
	for handler in list(root.handlers):
		root.removeHandler(handler)
		handler.close()
	for handler in saved_handlers:
		root.addHandler(handler)
	root.setLevel(saved_level)
	root.propagate = saved_propagate
	root._pasyans_configured = saved_configured  # type: ignore[attr-defined]


def _rotating_handlers():
	root = logging.getLogger("pasyans")
	return [h for h in root.handlers if isinstance(h, RotatingFileHandler)]


def test_no_file_handler_by_default():
	L.configure_logging(level=logging.INFO)
	assert _rotating_handlers() == []


def test_log_file_attaches_rotating_handler(tmp_path):
	path = tmp_path / "app.log"
	L.configure_logging(level=logging.INFO, log_file=path, max_bytes=2048, backup_count=5)
	handlers = _rotating_handlers()
	assert len(handlers) == 1
	handler = handlers[0]
	assert os.path.realpath(handler.baseFilename) == os.path.realpath(path)
	assert handler.maxBytes == 2048
	assert handler.backupCount == 5


def test_records_written_to_log_file(tmp_path):
	path = tmp_path / "app.log"
	L.configure_logging(level=logging.INFO, log_file=path)
	L.get_logger("deck").info("hello from the deck")
	assert "[INFO] hello from the deck" in path.read_text(encoding="utf-8")


def test_rotation_keeps_active_file_bounded(tmp_path):
	path = tmp_path / "app.log"
	L.configure_logging(level=logging.DEBUG, log_file=path, max_bytes=200, backup_count=2)
	logger = L.get_logger("webserver")
	for i in range(200):
		logger.info("line %d %s", i, "x" * 40)
	assert path.stat().st_size <= 300  # active file stays near max_bytes
	assert any(tmp_path.glob("app.log.*"))  # rotated backups were produced
