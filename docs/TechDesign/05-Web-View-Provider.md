# 05 — Web View Provider

**Document ID:** PYP-TD-005
**Version:** 1.1
**Status:** Current
**Date:** 2026-11-24
**Depends on:** Compositor module (`compositor.py`)

---

## Purpose

Provide PNG card faces to the web bridge without duplicating the
compositor logic that Tkinter uses. The web server receives a callable
that returns PNG bytes for a given card and rotation, using the same
compositor pipeline as the Tkinter canvas.

## Design Decision

**Dependency injection over direct import.** The web server never
imports `compositor.py` directly. Instead, the app builds a provider
closure at startup and passes it into `start_server(card_png=...)`.
This keeps `webserver.py` testable without the compositor and keeps one
compositor pipeline for both presentation layers.

## API

```python
def make_card_png_provider(
    images: dict,          # the app's live {(card_id, rot): Image} cache
    images_lock,           # its lock (may be None)
) -> Callable[[int, int], bytes | None]:
    """Return a card_png(card, rot) callable for the web server."""
```

The returned closure:

1. Looks up `(card, rot)` in the **live** app cache — a face the app has
   already composited is served instantly, with no re-render.
2. On a miss, composites the face once (native resolution, no
   downscale) via `compositor.get_card_pil` / `build_slot_image`,
   converts to PNG bytes, and memoises them.
3. Returns `None` on any failure (e.g. compositor assets not yet
   available). The web server turns `None` into a 404, and the browser
   retries when the next pushed frame still promises the face.

```python
def card_png(card: int, rot: int) -> bytes | None:
    key = (card, rot)
    cached = _lookup_live_cache(key)      # under images_lock if given
    if cached is not None:
        return _to_png_bytes(cached)
    with _cache_lock:                     # double-checked, provider-local
        if key in _png_cache:
            return _png_cache[key]
        png = _composite_native(card, rot)
        _png_cache[key] = png
        return png
```

## Wiring (pasyans4.py)

```python
card_png_provider = make_card_png_provider(images, _images_lock)
start_server(store, port, model=model, card_png=card_png_provider, ...)
```

The provider shares the app's `images` cache, so a face composited for
the Tk canvas is served to browsers for free, and vice versa.

## Caching

| Layer        | Key            | Contents                       |
|--------------|----------------|--------------------------------|
| App cache    | `(card, rot)`  | PIL images (shared with Tk)    |
| Provider     | `(card, rot)`  | PNG bytes (web-only memo)      |

Faces are deterministic, so entries never expire.

## Testing

`utils/tests/test_webview.py` covers the provider: unbuilt faces return
`None`, built faces return valid PNGs, rotation is applied and
normalised mod 4, PNG bytes are encoded once per `(card, rot)`, and each
card gets its own slot face.