# Releasing PyPasyans

**Status:** living document · **Last updated:** 2026-12-16  
Companion to `RUNBOOK.md` §Releasing; decision context in `adr/0002-signed-tags-as-release-anchor.md`.

---

## One-time machine setup (tag signing with SSH)

We sign tags with the local SSH key rather than GPG:

```bash
git config gpg.format ssh
git config user.signingkey ~/.ssh/id_ed25519.pub
```

Requires Git ≥ 2.34. Verify a signature with:

```bash
git tag -v vX.Y.Z
# good signature from "...ssh-ed25519:AA..." => OK
```

GitHub accepts SSH-signed tags as *verified* when the same public key is
registered on the account.

## Release checklist

1. **Green gates on `main`:** `make test`, `make lint`, mypy clean.
   (CI must be passing for the release commit itself.)
2. **Version bump:** edit `pasyans/_version.py` — single source of truth;
   `pyproject.toml` reads it dynamically (`attr: pasyans._version.__version__`).
3. **Changelog:** move `## [Unreleased]` entries into a dated
   `## [X.Y.Z] - YYYY-MM-DD` section in `CHANGELOG.md`.
4. Commit, push, wait for CI green.
5. **Tag (annotated + signed):**
   ```bash
   git tag -s vX.Y.Z -m "release X.Y.Z"
   git push origin vX.Y.Z        # or --follow-tags with the commit push
   ```
6. Watch `release-artifacts.yml` (triggers on any `v*.*.*` tag push).

## What the workflow does

`.github/workflows/release-artifacts.yml`:

- builds sdist + wheel;
- generates a CycloneDX SBOM (`cyclonedx-bom<10`);
- attests build provenance (Sigstore; needs the workflow's
  `id-token: write` / `attestations: write` permissions);
- opens the GitHub Release with notes + artifacts attached;
- publishes to PyPI **only** when repo variable `PUBLISH_PYPI=true` **and**
  secret `PYPI_API_TOKEN` exist **and** the `pypi` environment approval is
  granted. Without them the job skips cleanly — this is expected until the
  token is configured.

## Gotchas

- **Re-tagging after a mistake:** delete locally and remotely, then re-push —
  `git tag -d vX.Y.Z && git push --force origin :refs/tags/vX.Y.Z` followed by
  a fresh `git tag -s` + push. The workflow re-triggers on the new tag push.
- **Unsigned tags still produce artifacts**, but they violate ADR-0002; if a
  tag lands unsigned, re-sign and force-replace it promptly.
- **Signing silently falling back:** if `gpg.format`/`user.signingkey` are not
  set in the repo or global config, `git tag -s` errors instead of producing a
  lightweight tag — check both configs before batch operations.
- The version inside `_version.py` at the tagged commit is what ships; never
  bump versions directly on a tag.
