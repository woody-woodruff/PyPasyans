# 0002 — Signed tags as the release trust anchor

Date: 2026-12-14 · Status: Accepted

## Context
Release automation can range from "human uploads files" to a fully automated
tag→PyPI pipeline with machine identities. Each step trades human control for
convenience; the project has no org, no rotation story, and one maintainer.

## Options considered
- Fully automated release bot (tag → build → PyPI, unattended): fastest, but a
  stolen token publishes malware under our name with no human in the loop.
- Manual everything: safest, most tedious; invites version/artifact drift.
- Middle ground: the *signed tag* is the human act; CI reproducibly builds,
  SBOMs, attests provenance, and opens the GitHub Release; PyPI publish exists
  but sits behind a repo variable, a secret, *and* a protected-environment
  approval.

## Decision
Signed tags are the trust anchor. `.github/workflows/release-artifacts.yml`
automates artifacts + provenance + notes; publishing to PyPI requires opting in
(`PUBLISH_PYPI=true`, `PYPI_API_TOKEN`, environment approval) rather than being
on by default.

## Consequences
A bad tag still builds -- but it builds visibly, with provenance pointing at the
exact commit, and stops before PyPI unless a human approves the environment.
Cost: two settings must exist before first PyPI use; the workflow skips cleanly
until then.
