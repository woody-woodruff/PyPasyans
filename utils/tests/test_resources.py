"""Tests for :mod:`pasyans.resources`.

The resolver has to do two things correctly: resolve the bundle root across the
three layouts PyInstaller produces (onefile ``sys._MEIPASS``, onedir beside
``sys.executable``, plain source checkout), and *stay out of the way* in a
normal source run -- auto-loading is gated behind frozen builds or an explicit
env flag so it never surprises a developer running from a checkout.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pasyans import resources

ASSETS = "LoremIpsoCards"


def _make_assets(root: Path) -> Path:
	asset_dir = root / ASSETS
	asset_dir.mkdir(parents=True, exist_ok=True)
	(asset_dir / "01-SunsEye.png").write_bytes(b"\x89PNG\r\n")
	return asset_dir


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
	"""Start every test as a plain, non-frozen run with no opt-in env."""
	monkeypatch.delattr(sys, "frozen", raising=False)
	monkeypatch.delattr(sys, "_MEIPASS", raising=False)
	monkeypatch.delenv("PASYANS_BUNDLE_ASSETS", raising=False)


# --- bundle_root -----------------------------------------------------------


def test_bundle_root_onefile_uses_meipass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	meipass = tmp_path / "_meipass"
	monkeypatch.setattr(sys, "frozen", True, raising=False)
	monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
	assert resources.bundle_root() == meipass


def test_bundle_root_onedir_uses_executable_sibling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	exe = tmp_path / "PyPasyans.bin"
	exe.write_text("")
	monkeypatch.setattr(sys, "frozen", True, raising=False)
	monkeypatch.setattr(sys, "executable", str(exe), raising=False)
	assert resources.bundle_root() == exe.resolve().parent


def test_bundle_root_source_checkout_is_package_parent() -> None:
	expected = Path(resources.__file__).resolve().parent.parent
	assert resources.bundle_root() == expected


# --- _bundle_enabled -------------------------------------------------------


def test_disabled_in_plain_source_run() -> None:
	assert resources._bundle_enabled() is False


def test_enabled_by_env_flag(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.setenv("PASYANS_BUNDLE_ASSETS", "1")
	assert resources._bundle_enabled() is True


def test_enabled_when_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.setattr(sys, "frozen", True, raising=False)
	assert resources._bundle_enabled() is True


# --- bundled_sources_dir ---------------------------------------------------


def test_none_in_plain_source_run_even_if_assets_exist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	# Assets are present, but nothing opts in -> must stay None by design.
	_make_assets(tmp_path)
	monkeypatch.setattr(resources, "bundle_root", lambda: tmp_path)
	assert resources.bundled_sources_dir() is None


def test_returns_bundled_dir_when_opted_in_and_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	expected = _make_assets(tmp_path)
	monkeypatch.setenv("PASYANS_BUNDLE_ASSETS", "1")
	monkeypatch.setattr(resources, "bundle_root", lambda: tmp_path)
	assert resources.bundled_sources_dir() == expected


def test_none_when_opted_in_but_assets_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.setenv("PASYANS_BUNDLE_ASSETS", "1")
	monkeypatch.setattr(resources, "bundle_root", lambda: tmp_path)
	assert resources.bundled_sources_dir() is None
