"""
pasyans.webview -- web-bridge view helpers.

The embedded REST + SSE server itself lives in :mod:`pasyans.webserver`.  This
module holds the small *view-side* helpers the Tk app hands to that server, so
that web-specific code lives in the package rather than in the Tk script
(``pasyans4.py``).

It imports only the standard library and **never** imports ``pasyans4``: the app
injects its own state (the lazily-built PIL face cache and the lock that guards
it) as arguments, keeping the dependency direction one-way (app -> package).

Security note (Walled Garden): like the rest of the web layer this assumes a
trusted, loopback-only operator network; no sanitization/TLS/rate-limiting is
applied here.  The provider only ever encodes faces the app has already built.
"""

from __future__ import annotations

import io
import threading
from collections.abc import Callable, Sequence


def make_card_png_provider(
	images: Sequence[object],
	images_lock: threading.Lock,
) -> Callable[[int, int], bytes | None]:
	"""Build the native-resolution PNG face provider for ``start_server``.

	Returns a ``card_png(card, rot)`` callable suitable for the
	``card_png=`` argument of :func:`pasyans.webserver.start_server`.  It is the
	single source of truth for the web bridge's face imagery:

	* Reads the lazily-built ``images`` cache (a list of ``PIL.Image`` or
	  ``None``, written on the Tk main thread) under ``images_lock`` so a worker
	  thread never serialises a half-built face.
	* Applies the same ``(rot * 90)`` counter-clockwise quarter-turn the Tk
	  display uses, so a remote friend sees exactly the local rotation.
	* Memoises the PNG encoding per ``(card, rot)`` so repeat requests skip PIL
	  entirely (D11: native resolution, cached by card+rot).
	* Returns ``None`` when the face isn't built yet (card not revealed) so the
	  route answers 404 and the browser retries on the next SSE tick.

	``images`` is captured by reference: the app mutates the list in place
	(``images[card] = face``), never rebinds it, so the provider always sees the
	currently-built faces.  The cache is owned by the returned closure.

	Args:
		images: Per-card list of built ``PIL.Image`` faces (``None`` until a
			card is first revealed).  Index = card number.
		images_lock: Lock shared with the writer that builds ``images`` entries.

	Returns:
		A ``(card, rot) -> PNG bytes | None`` provider.
	"""
	cache: dict[tuple[int, int], bytes] = {}

	def card_png(card: int, rot: int) -> bytes | None:
		rot %= 4
		key = (card, rot)
		cached = cache.get(key)
		if cached is not None:
			return cached
		with images_lock:
			img = images[card] if 0 <= card < len(images) else None
			if img is None:
				return None
			face = img if rot == 0 else img.rotate(rot * 90)  # type: ignore[attr-defined]
			buf = io.BytesIO()
			face.save(buf, format="PNG")  # type: ignore[attr-defined]
		data = buf.getvalue()
		cache[key] = data
		return data

	return card_png
