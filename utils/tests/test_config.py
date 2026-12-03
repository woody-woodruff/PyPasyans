"""
utils.tests.test_config -- tests for the optional TOML config layer.

Covers :mod:`pasyans.config` and the two-pass ``parse_args`` precedence
(built-in defaults < config file < explicit CLI flags).  Headless: writes TOML
fixtures under ``tmp_path`` and parses with the real engine parser.
"""

from __future__ import annotations

import logging

import pytest

from pasyans.cli import build_parser, parse_args
from pasyans.config import apply_config_defaults, find_config, load_config
from pasyans.log import level_from_name


def test_load_config_flat(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text("port = 8080\nseed = 42\nmatch-once = true\n", encoding="utf-8")
	data = load_config(cfg)
	assert data["port"] == 8080
	assert data["seed"] == 42
	assert data["match-once"] is True


def test_load_config_pasyans_table(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text("[pasyans]\nport = 9000\n", encoding="utf-8")
	assert load_config(cfg) == {"port": 9000}


def test_load_config_missing_is_empty(tmp_path):
	assert load_config(tmp_path / "nope.toml") == {}


def test_load_config_malformed_is_empty(tmp_path):
	cfg = tmp_path / "bad.toml"
	cfg.write_text("this is = = not toml", encoding="utf-8")
	assert load_config(cfg) == {}


def test_apply_known_keys_and_ignore_unknown():
	parser = build_parser()
	applied = apply_config_defaults(parser, {"port": 7000, "nonsense": 1})
	assert applied == {"port": 7000}
	assert parser.get_default("port") == 7000


def test_apply_normalises_dashes():
	parser = build_parser()
	apply_config_defaults(parser, {"edge-range": 12})
	assert parser.get_default("edge_range") == 12


def test_apply_grid_key_expands_to_rows_cols():
	# Dedicated `grid = [rows, cols]` key expands to both dests as plain ints.
	parser = build_parser()
	applied = apply_config_defaults(parser, {"grid": [4, 6]})
	assert applied["rows"] == 4 and applied["cols"] == 6
	assert parser.get_default("rows") == 4 and parser.get_default("cols") == 6


def test_apply_plain_rows_cols_ints():
	# rows/cols are ordinary int dests now (matching --rows/--cols flags).
	parser = build_parser()
	apply_config_defaults(parser, {"rows": 4, "cols": 6})
	assert parser.get_default("rows") == 4 and parser.get_default("cols") == 6


def test_apply_bad_grid_is_skipped():
	# A malformed grid (not a [r, c] int pair) is skipped, not applied.
	parser = build_parser()
	applied = apply_config_defaults(parser, {"grid": "10x6"})
	assert "rows" not in applied and "cols" not in applied


def test_apply_does_not_override_config_dest():
	parser = build_parser()
	applied = apply_config_defaults(parser, {"config": "/somewhere"})
	assert "config" not in applied


def test_precedence_builtin_then_config_then_cli(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text("port = 8080\nseed = 7\n", encoding="utf-8")

	# Built-in default (no config, no flag).
	assert parse_args(build_parser(), []).port is None

	# Config fills the default.
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.port == 8080 and ns.seed == 7

	# Explicit CLI flag beats the config value.
	ns = parse_args(build_parser(), ["--config", str(cfg), "--port", "9999"])
	assert ns.port == 9999 and ns.seed == 7


def test_no_config_is_plain_parse():
	ns = parse_args(build_parser(), ["--port", "1234", "--seed", "5"])
	assert ns.port == 1234 and ns.seed == 5


def test_bool_flag_from_config(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text("match-once = true\nidle-safe = true\n", encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.match_once is True and ns.idle_safe is True


def test_bad_config_path_degrades_to_cli_only(tmp_path):
	# A missing --config path must not crash; CLI still works.
	ns = parse_args(build_parser(), ["--config", str(tmp_path / "missing.toml"), "--port", "5"])
	assert ns.port == 5


@pytest.mark.parametrize("key", ["port", "seed", "edge-range"])
def test_scalar_types_line_up(tmp_path, key):
	cfg = tmp_path / "p.toml"
	cfg.write_text(f"{key} = 3\n", encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	dest = key.replace("-", "_")
	assert getattr(ns, dest) == 3


# --- logging wiring (config 'log'=file path / 'log-level'; --log alias) -----


def test_log_defaults():
	ns = parse_args(build_parser(), [])
	assert ns.log_level == "info"
	assert ns.log_file is None


def test_log_key_is_the_rotating_file_path(tmp_path):
	# Repurposed: config 'log' names the log FILE (matches pasyans.toml.example).
	cfg = tmp_path / "p.toml"
	cfg.write_text('log = "/var/log/pasyans.log"\n', encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.log_file == "/var/log/pasyans.log"


def test_empty_log_key_leaves_file_off(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text('log = ""\n', encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.log_file is None


def test_log_level_from_config(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text('log-level = "debug"\n', encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.log_level == "debug"


def test_legacy_log_alias_still_sets_level():
	# '--log' is kept as a back-compat alias for '--log-level'.
	ns = parse_args(build_parser(), ["--log", "warning"])
	assert ns.log_level == "warning"


def test_log_level_cli_beats_config(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text('log-level = "debug"\n', encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg), "--log-level", "error"])
	assert ns.log_level == "error"


def test_log_file_cli_beats_config(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text('log = "from-config.log"\n', encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg), "--log-file", "from-cli.log"])
	assert ns.log_file == "from-cli.log"


def test_log_caps_from_config(tmp_path):
	cfg = tmp_path / "p.toml"
	cfg.write_text("log-max-bytes = 4096\nlog-backup-count = 7\n", encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.log_max_bytes == 4096
	assert ns.log_backup_count == 7


@pytest.mark.parametrize(
	("name", "expected"),
	[
		("debug", logging.DEBUG),
		("info", logging.INFO),
		("warning", logging.WARNING),
		("error", logging.ERROR),
		("DEBUG", logging.DEBUG),  # case-insensitive
		("  Info  ", logging.INFO),  # whitespace-tolerant
	],
)
def test_level_from_name_known(name, expected):
	assert level_from_name(name) == expected


@pytest.mark.parametrize("name", [None, "", "verbose", "trace", 123])
def test_level_from_name_falls_back(name):
	# Unknown / empty / non-string names degrade to the default (INFO), so a
	# bad config value can't crash startup.
	assert level_from_name(name) == logging.INFO
	assert level_from_name(name, default=logging.ERROR) == logging.ERROR


# --- find_config auto-discovery (./pasyans.toml when no --config) ---


def test_find_config_finds_pasyans_toml(tmp_path):
	cfg = tmp_path / "pasyans.toml"
	cfg.write_text("seed = 7\n", encoding="utf-8")
	assert find_config(tmp_path) == cfg


def test_find_config_none_when_absent(tmp_path):
	assert find_config(tmp_path) is None


def test_parse_args_discovers_config(tmp_path, monkeypatch):
	# No --config passed; a pasyans.toml in the CWD is picked up automatically.
	(tmp_path / "pasyans.toml").write_text("seed = 7\nmatch-once = true\n", encoding="utf-8")
	monkeypatch.chdir(tmp_path)
	ns = parse_args(build_parser(), [])
	assert ns.seed == 7 and ns.match_once is True


def test_discovered_config_loses_to_explicit_flag(tmp_path, monkeypatch):
	# A discovered pasyans.toml sets the default, but an explicit flag still wins.
	(tmp_path / "pasyans.toml").write_text("seed = 7\n", encoding="utf-8")
	monkeypatch.chdir(tmp_path)
	ns = parse_args(build_parser(), ["--seed", "999"])
	assert ns.seed == 999


def test_explicit_config_skips_discovery(tmp_path, monkeypatch):
	# When --config is given, CWD discovery is skipped entirely (the stray
	# pasyans.toml with seed=7 must NOT be read).
	(tmp_path / "pasyans.toml").write_text("seed = 7\n", encoding="utf-8")
	other = tmp_path / "other.toml"
	other.write_text("seed = 9\n", encoding="utf-8")
	monkeypatch.chdir(tmp_path)
	ns = parse_args(build_parser(), ["--config", str(other)])
	assert ns.seed == 9


def test_no_config_and_no_discovery_uses_builtins(tmp_path, monkeypatch):
	# Empty CWD, no --config: built-in defaults only.
	monkeypatch.chdir(tmp_path)
	ns = parse_args(build_parser(), [])
	assert ns.seed is None and ns.match_once is False


# --- dedicated `grid` key, end-to-end through parse_args ---


def test_grid_key_end_to_end(tmp_path):
	# A config `grid = [rows, cols]` reaches the GUI's rows/cols as plain ints.
	cfg = tmp_path / "p.toml"
	cfg.write_text("grid = [4, 6]\n", encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg)])
	assert ns.rows == 4 and ns.cols == 6


def test_grid_key_flag_overrides(tmp_path):
	# An explicit --rows flag still beats a config grid.
	cfg = tmp_path / "p.toml"
	cfg.write_text("grid = [4, 6]\n", encoding="utf-8")
	ns = parse_args(build_parser(), ["--config", str(cfg), "--rows", "9"])
	assert ns.rows == 9 and ns.cols == 6
