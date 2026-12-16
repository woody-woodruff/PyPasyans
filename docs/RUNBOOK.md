# Runbook

Operational guide for a running PyPasyans session (desktop app + optional
phone bridge). Design rationale lives in `docs/TechDesign/`; this page is
for whoever is at the keyboard.

## Starting

```sh
python3 pasyans4.py                 # plain desktop game
python3 pasyans4.py --port 8765     # + phone bridge on :8765
python3 pasyans-wizard.py           # guided launcher (mirrors every flag below)
```

Flags worth knowing (full list: `--help`):

| Flag | Meaning |
|------|---------|
| `--config PATH` | read/write persisted settings here (default `~/.pasyans/config.toml`) |
| `--seed`, `--back-seed` | pin deck order / card-back picks for reproducible sessions |
| `--rows N --cols M` | board geometry |
| `--port N` | start the web bridge; **omitted means no network layer at all** |
| `--session-ttl SECONDS` | how long the pairing window stays open before auto-close |
| `--log-file`, `--log-level`, `--log-max-bytes`, `--log-backup-count` | rotating log setup |
| `--idle-safe` | mask faces while the bridge is idle |
| `--debug` | verbose engine logging to the console |

## Phone bridge

1. Start with `--port`. Phones join `http://<this machine>:<port>/` and give a
   name → they appear as *pending*.
2. Approve or deny each client from the desktop control bar, or locally:
   `curl 'http://127.0.0.1:<port>/operator/pending'` then
   `curl -X POST 'http://127.0.0.1:<port>/operator/approve' -d 'token=…'`.
   `/operator/*` answers **localhost only** — that is the whole auth story.
3. Open/close the pairing window any time (`/operator/open`, `/operator/close`).

Endpoint reference: `docs/TechDesign/04-Web-Bridge-Server.md` §4.

## Watching it

- Liveness: `GET /health` (JSON, unauthenticated).
- Metrics: `GET /metrics` (Prometheus text format, localhost-only, never rate
  limited). Gauges: uptime, session state, approved/pending clients, live SSE
  streams; counters: pair requests, recorded clicks.
- Logs: if `--log-file` was given, rotation keeps size bounded automatically.

## Troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| `TclError: no display name` | Headless box. GUI tests skip automatically; run the engine CLI instead, or use `xvfb-run` for GUI tests. |
| Port already in use | Another instance or stale listener: `lsof -i :<port>`, kill or pick another `--port`. |
| Phone gets `429` | Rate limiter tripped (sliding window per token/IP). Legit clients back off; persistent 429s mean something is hammering the API — block it via `/operator/block`. |
| Phone gets `423` | Pairing/session window closed — reopen from the desktop or `/operator/open`. |
| Board frozen on phone | SSE stream died; the page reconnects automatically — hard-refresh if it lags > a few seconds. |

## Releasing

1. Bump `pasyans/_version.py`, update `CHANGELOG.md`, land the PR.
2. `git tag -s vX.Y.Z -m "release X.Y.Z" && git push --follow-tags`
   (tags are signed with SSH: `gpg.format=ssh`,
   `user.signingkey=~/.ssh/id_ed25519.pub` — full setup and gotchas in
   [`RELEASING.md`](./RELEASING.md)).
3. `.github/workflows/release-artifacts.yml` verifies the tag matches the
   source version, builds sdist+wheel, generates a CycloneDX SBOM, attests
   build provenance, and opens the GitHub Release with release notes.
4. PyPI publishing runs only when `PUBLISH_PYPI=true`, `PYPI_API_TOKEN`
   exist, and the `pypi` environment approval is granted; until then it skips cleanly.