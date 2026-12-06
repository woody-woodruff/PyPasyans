"""
utils.tests.test_webview -- tests for the web-bridge view helpers.

they exercise the provider directly against a face store pre-populated with fake
images, mirroring how the Tk app builds it in ``main()``.

"""

from __future__ import annotations

import io
from typing import Any

from PIL import Image

from pasyans.faces import FaceStore
from pasyans.webview import make_card_png_provider


def _image(w: int = 6, h: int = 8) -> Image.Image:
	"""A small distinguishable in-memory face image."""
	img = Image.new("RGB", (w, h))
	for x in range(w):
		for y in range(h):
			img.putpixel((x, y), (x * 10 % 256, y * 10 % 256, 40))
	return img


def _provider(images: list[Any]):
	"""Build the provider over a pre-populated ``images`` list.

	The store stands in for the app's: faces are already composed, so no
	compositor is needed and none is ever called.
	"""
	return make_card_png_provider(FaceStore(len(images), None, initial=list(images)))


_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class _CountingImage:
	"""Minimal duck-typed image that counts ``rotate``/``save`` calls.

	Used to prove the per-(card, rot) cache means a repeat request skips PIL
	entirely (no re-rotate, no re-encode).
	"""

	def __init__(self) -> None:
		self.rotate_calls = 0
		self.save_calls = 0

	def rotate(self, deg: int) -> _CountingImage:
		self.rotate_calls += 1
		return self

	def save(self, buf, format: str | None = None) -> None:
		self.save_calls += 1
		buf.write(_PNG_MAGIC + b"fake")


def test_unbuilt_face_returns_none():
	# A face that hasn't been revealed yet (None) answers None so the route 404s.
	provider = _provider([None, None])
	assert provider(0, 0) is None


def test_out_of_range_card_returns_none():
	provider = _provider([None])
	assert provider(99, 0) is None
	assert provider(-1, 0) is None


def test_built_face_returns_valid_png():
	img = Image.new("RGB", (4, 4), "red")
	provider = _provider([img])
	data = provider(0, 0)
	assert data is not None
	assert data.startswith(_PNG_MAGIC)
	# Decodes back to the same size — proves it's a real PNG, not garbage.
	decoded = Image.open(io.BytesIO(data))
	assert decoded.size == (4, 4)


def test_rotation_is_applied():
	# Non-uniform art so a quarter-turn changes pixels.  PIL rotate() keeps the
	# canvas size (expand=False, as production uses), so we assert the encoded
	# bytes differ between upright and turned rather than a dimension swap.
	img = Image.new("RGB", (4, 4))
	for x in range(4):
		for y in range(4):
			img.putpixel((x, y), (x * 60, y * 60, 0))
	provider = _provider([img])
	upright = provider(0, 0)
	turned = provider(0, 1)  # 90 CCW
	assert upright is not None and turned is not None
	assert upright != turned


def test_rotation_normalised_mod_4():
	# rot wraps: 4 == 0, -1 == 3.  Same key -> identical cached bytes.
	img = Image.new("RGB", (4, 3), "green")
	provider = _provider([img])
	assert provider(0, 4) == provider(0, 0)
	assert provider(0, -1) == provider(0, 3)


def test_cache_encodes_once_per_card_rot():
	img = _CountingImage()
	provider = _provider([img])
	first = provider(0, 0)
	second = provider(0, 0)
	assert first == second
	# rot == 0 path encodes the face once; the repeat is served from cache.
	assert img.save_calls == 1
	assert img.rotate_calls == 0


def test_cache_keyed_by_rotation():
	img = _CountingImage()
	provider = _provider([img])
	provider(0, 0)  # save once (no rotate)
	provider(0, 1)  # different key -> rotate + save again
	assert img.save_calls == 2
	assert img.rotate_calls == 1


def test_each_card_has_its_own_slot():
	a = _CountingImage()
	b = _CountingImage()
	provider = _provider([a, b])
	provider(1, 0)
	assert a.save_calls == 0
	assert b.save_calls == 1


def test_send_favicon_serves_icon():
	"""Any favicon request returns the bundled icon (200, image/x-icon, bytes)."""
	import types

	from pasyans import webserver

	# The factory hands back a Handler subclass; its private helpers are invisible
	# through the declared return type, so this stays Any.
	handler_cls: Any = webserver._make_handler(webserver.PairingStore())

	class _W:
		def __init__(self):
			self.buf = bytearray()

		def write(self, b):
			self.buf.extend(b)

	w = _W()
	status: dict[str, int] = {}
	headers: dict[str, str] = {}
	fake = types.SimpleNamespace(
		wfile=w,
		send_response=lambda c: status.__setitem__("code", c),
		send_header=lambda k, v: headers.__setitem__(k.lower(), v),
		end_headers=lambda: None,
	)
	handler_cls._send_favicon(fake)
	assert status.get("code") == 200
	assert headers.get("content-type") == "image/x-icon"
	assert len(w.buf) > 0
