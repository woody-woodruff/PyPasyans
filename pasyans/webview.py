"""
pasyans.webview -- web-bridge view helpers.

The embedded REST + SSE server itself lives in :mod:`pasyans.webserver`.  This
module holds the small *view-side* helpers the Tk app hands to that server, so
that web-specific code lives in the package rather than in the Tk script
(``pasyans4.py``).

It imports only the standard library and **never** imports ``pasyans4``: the app
injects what the server needs as plain callables.  That keeps this module import-safe
off the GUI thread and keeps the HTTP surface free of any knowledge of the compositor
or the face cache -- the browser asks for a card, the app decides how to make its face.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # documentation only; the provider is duck-typed
	from .faces import FaceStore


def make_card_png_provider(
	faces: FaceStore,
) -> Callable[[int, int], bytes | None]:
	"""Return a ``card_png(card)`` provider backed by *faces*.

	Answers with the native-resolution PNG bytes of the card's face, or ``None``
	when the face has not been generated yet (the card has never been revealed)
	or the index is out of range -- both of which make the route answer 404.

	**Blocking while a face is being composed is deliberate.**  A face exists
	exactly once, inside the Tk process, and the browser cannot display what does
	not exist yet -- so a request for a face still under composition must wait for
	it rather than receive a 404 that would leave a permanently broken image tag.
	:class:`~pasyans.faces.FaceStore` serialises composition on one lock shared
	with the Tk thread, which gives that waiting without letting two threads
	compose the same face.

	Results are cached per ``(card, rot)`` so repeat requests skip PIL entirely.
	The cache holds encoded PNG bytes -- immutable, safe to serve to many browsers
	at once -- whereas the source face is a mutable Tk object.

	Args:
		faces: the app's face store, holding each card's native-resolution face
			or ``None`` until it has been revealed for the first time.
	"""
	cache: dict[tuple[int, int], bytes] = {}

	def card_png(card: int, rot: int = 0) -> bytes | None:
		rot %= 4
		key = (card, rot)
		cached = cache.get(key)
		if cached is not None:
			return cached
		img = faces.get(card)
		if img is None:
			return None
		face = img if rot == 0 else img.rotate(rot * 90)
		buf = io.BytesIO()
		face.save(buf, format="PNG")
		data = buf.getvalue()
		cache[key] = data
		return data

	return card_png
