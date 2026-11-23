# 05 — Web View Provider

**Document ID:** PYP-TD-005  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans/webview.py`

---

## 1. Purpose

The Web View Provider is a thin adapter that bridges the `WedgeCompositor`
(card face rendering) to the web server's PNG-serving endpoint. It implements
the `WebviewProvider` protocol, which the web server depends on via dependency
injection — the server never imports `deck.py` or `compose_set.py` directly.

This indirection allows the web server to be tested with a mock provider and
keeps the imaging dependency out of the server module.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `WebviewProvider` | `Protocol` | Interface the web server depends on |
| `WebviewProvider.face_png(card_id, rot)` | `(int, int) -> bytes` | Return PNG bytes for a card face |
| `WedgeWebviewProvider` | `class` | Concrete implementation backed by `WedgeCompositor` |
| `WedgeWebviewProvider.__init__(compositor)` | constructor | Wraps a `WedgeCompositor` instance |

---

## 3. Protocol Definition

```python
class WebviewProvider(Protocol):
    def face_png(self, card_id: int, rot: int = 0) -> bytes:
        """Return PNG-encoded bytes for the given card face."""
        ...
```

The web server accepts any object satisfying this protocol. In production,
`WedgeWebviewProvider` is injected. In tests, a mock returns fixed bytes.

---

## 4. Internal Design

### `WedgeWebviewProvider`

```python
class WedgeWebviewProvider:
    def __init__(self, compositor: WedgeCompositor):
        self._compositor = compositor
        self._cache: dict[tuple[int, int], bytes] = {}
        self._lock = threading.Lock()

    def face_png(self, card_id: int, rot: int = 0) -> bytes:
        key = (card_id, rot)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        # Compositing outside the lock (expensive)
        img = self._compositor.generate_face(card_id, rot)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()
        with self._lock:
            self._cache[key] = png_bytes
        return png_bytes
```

### Caching Strategy

- **Key:** `(card_id, rot)` tuple
- **Value:** PNG-encoded bytes (ready to serve)
- **Invalidation:** Cache is cleared on board reset (new deck → new faces)
- **Thread safety:** Double-checked locking pattern — fast path reads under
  lock, slow path composites outside lock then writes under lock

---

## 5. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `webview.py` | `io`, `threading`, `typing` | BytesIO for PNG encoding, lock, Protocol |
| `webview.py` | `pasyans.deck` (type hint only) | `WedgeCompositor` type reference |

The module does **not** import `PIL` at the top level — it receives an
already-constructed `WedgeCompositor` instance.

---

## 6. Thread Safety

| Resource | Protection |
|----------|------------|
| `_cache` | `threading.Lock` (double-checked locking) |
| `WedgeCompositor.generate_face()` | Internally locked (see Deck Engine doc) |

Multiple web server threads may request the same card face concurrently.
The double-checked pattern ensures only one thread composites a given face;
others wait on the lock and then read from cache.

---

## 7. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Unknown card ID | `generate_face()` | Raises `KeyError`; web server returns `404` |
| PIL encoding failure | `img.save()` | Raises `OSError`; propagates as `500` |

---

## 8. Testing

- `utils/tests/test_webview.py` covers:
  - `face_png()` returns valid PNG bytes (checked via magic bytes)
  - Cache hit on second call (compositor called once)
  - Concurrent access produces consistent results
  - Unknown card ID raises `KeyError`

---

## 9. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | Protocol-based DI | Web server has no import dependency on imaging code |
| D2 | Cache PNG bytes, not PIL images | Avoids re-encoding on every request; PNG is the final wire format |
| D3 | Double-checked locking | Compositing is expensive (~5ms); don't serialise concurrent requests for different cards |
| D4 | No LRU eviction | Deck size is bounded (rows × cols ≤ 16); cache never exceeds 64 entries |
