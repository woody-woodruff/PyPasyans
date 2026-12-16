# Outstanding Work — PyPasyans

**Version:** 0.11.0 · **Last updated:** 2026-12-16

Working list of what remains. Historical narratives live in git history and
`docs/archive/`; this file only tracks *open* work. Full backlog with evidence
per item: [`TODO-Backlog.md`](./TODO-Backlog.md).

---

## Release state

- `v0.11.0` released from `main` (`98c0de9`); artifacts built by
  `release-artifacts.yml`. Tag signing per ADR-0002 — see
  [`RELEASING.md`](./RELEASING.md) for the process.
- PyPI publish stays skipped until `PYPI_API_TOKEN` + `PUBLISH_PYPI=true` are
  configured (intentional; workflow skips cleanly).

## Quality gates (as of v0.11.0)

| Gate | Status |
|------|--------|
| `make test` | ✅ 614 passed, 1 skipped |
| Package coverage | ✅ 88% (floor 80%) |
| mypy | ✅ clean across package |
| `make lint` | ✅ clean (ruff + pyflakes + mypy 69 files + JS) |
| GUI smoke | ✅ `utils/gui_smoke.sh` on CI |

The modular event-loop refactor is **complete**: cadence in
`pasyans/pump.py`, per-tick logic in `pasyans/app.py::AppController.step()`,
composition root `pasyans4.py`. The Tk tail (`T1–T5`) landed; no known gaps.

## Open work

| Item | Where tracked | Notes |
|------|---------------|-------|
| Board accessibility polish (E10) | `TODO-Backlog.md` | first pass shipped with `/metrics` round; remaining: focus order audit |
| Async web server (P6) | `TODO-Backlog.md` | future; stdlib threading model is fine today (ADR-0001) |
| Docker image (E7) | deferred | decision recorded in `adr/0003-docker-image-deferred.md` |
| Animated-back perf on low-end hosts | untracked | profiled once; revisit if reported |

## Docs map

- Tech design index: [`TechDesign/README.md`](./TechDesign/README.md)
- Flow/use-case catalog: [`FlowUseCase/`](./FlowUseCase/) (UC-001…UC-020)
- Operations: [`RUNBOOK.md`](./RUNBOOK.md) · Releasing: [`RELEASING.md`](./RELEASING.md)
- Decisions: [`adr/`](./adr/) (0001 stdlib web server, 0002 signed tags, 0003 Docker deferral)
