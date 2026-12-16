# PyPasyans — Technical Design Documents

**Status:** living document · **Version:** 0.11.0 · **Last updated:** 2026-12-16

---

## Document Index

| # | Document | Module(s) | Status |
|---|----------|-----------|--------|
| 0 | [Architecture Overview](./00-Architecture-Overview.md) | All | ✅ implemented |
| 1 | [CLI and Configuration](./01-CLI-and-Configuration.md) | `pasyans/cli.py`, `pasyans/config.py` | ✅ implemented |
| 2 | [Deck Engine](./02-Deck-Engine.md) | `pasyans/deck.py`, `pasyans/compose.py` | ✅ implemented |
| 3 | [Board Model](./03-Board-Model.md) | `pasyans/model.py` | ✅ implemented |
| 4 | [Web Bridge Server](./04-Web-Bridge-Server.md) | `pasyans/webserver.py`, `pasyans/session_store.py` | ✅ implemented |
| 5 | [Web View Provider](./05-Web-View-Provider.md) | `pasyans/webview.py`, `pasyans/static/index.html` | ✅ implemented |
| 6 | [GUI Controller](./06-GUI-Controller.md) | `pasyans4.py`, `pasyans/app.py`, `pasyans/pump.py` | ✅ implemented |
| 7 | [GUI Dialogs](./07-GUI-Dialogs.md) | `pasyans/gui_dialogs.py` | ✅ implemented |
| 8 | [GUI Data](./08-GUI-Data.md) | `pasyans/gui_data.py` | ✅ implemented |
| 9 | [Structured Logging](./09-Structured-Logging.md) | `pasyans/log.py` | ✅ implemented |
| 10 | [Card Set Authoring](./10-Card-Set-Authoring.md) | `utils/make_set.py`, `utils/export_set.py`, `pasyans-wizard.py`, shared lib `pasyans/compose.py` | ✅ implemented |
| 11 | [Card Backs and Void](./11-Card-Backs-and-Void.md) | `pasyans/backs.py`; void: `cli.py`, `model.py`, `app.py`, `webserver.py` | ✅ implemented |

---

## Architecture Principles

| ID | Principle | Enforcement |
|----|-----------|-------------|
| P1 | Package modules are Tk-free | `pasyans/` modules never import `tkinter` at top level (`test_layering`) |
| P2 | Single authoritative model | All views read/write the same `BoardModel` instance |
| P3 | Stdlib-only HTTP | No web framework; `ThreadingHTTPServer` only |
| P4 | In-memory composition | No pre-built asset pipeline; faces composited at startup |
| P5 | Operator-gated access | No viewer access without explicit operator approval |
| P6 | Structured logging opt-in | JSONL log only when `--log-file` is supplied; console level via `--log-level` |
| P7 | Config precedence | Built-in defaults < TOML config file (`--config`, auto-discovered `pasyans.toml`) < explicit CLI flags |

---

## Related Documents

| Doc | Topic | Status |
|-----|-------|--------|
| [ADR-0001](../adr/0001-stdlib-only-web-server.md) | Stdlib-only web server | Accepted |
| [ADR-0002](../adr/0002-signed-tags-as-release-anchor.md) | Signed tags as release anchor | Accepted |
| [ADR-0003](../adr/0003-docker-image-deferred.md) | Docker image deferred | Accepted |
| [RELEASING.md](../RELEASING.md) | Release procedure (signing, workflow, gotchas) | current |
| [RUNBOOK.md](../RUNBOOK.md) | Operational runbook | current |
| [SECURITY.md](../../SECURITY.md) | Security model summary | current |
