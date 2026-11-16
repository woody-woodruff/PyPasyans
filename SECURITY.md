# Security Policy

## Reporting a vulnerability

If you discover a security issue in PyPasyans, please report it privately rather
than in a public issue. Open a private security advisory through GitHub's
["Report a vulnerability"](https://github.com/woody-woodruff/PyPasyans/security/advisories/new)
flow, or contact the maintainers directly. We aim to acknowledge reports within
a few business days.

## Scope and threat model

PyPasyans is a desktop application. Its web bridge (`pasyans/webserver.py`) is a
**collaborative viewing/mutation layer intended for a trusted, local network** —
a "walled garden" of friends pairing in on the same LAN. It is not designed to
be exposed to the public internet, and that assumption is reflected in its
design. The points below are deliberate properties of that model, not oversights.

### What the web bridge does

- **Pairing + operator approval.** Clients `POST /pair` to mint a *pending*
  token; an operator (localhost-only approve/deny routes) must approve it before
  any data route is served. Unapproved tokens receive `401` on `/board`,
  `/events`, `/card/*`, and `/slot/*`.
- **Session gate.** Data routes return `423` unless the operator has explicitly
  opened the session.
- **Least-privilege mutation.** Read-only friends may watch the board and view
  card/slot images but cannot mutate. The single mutation (`POST /op`
  `rotate_ccw`) requires an edit-capable token.

### Known, accepted limitations of the walled-garden model

- **No transport encryption.** The bridge speaks plain HTTP. On a trusted LAN
  this is an accepted trade-off; do not place it on an untrusted network.
- **Operator-supplied asset paths are served as-is.** Slot background images
  (`--slot-img-file`) are read from paths the *operator* lists in a local JSON
  file and served to approved clients. A client can only request a slot by
  integer `(x, y)` coordinate — never an arbitrary path — so this does not
  introduce a client-side path-traversal, but it does mean any file the operator
  chooses to reference becomes readable to approved LAN peers. Operators should
  only reference assets they intend to share.
- **Localhost-only operator controls.** Approving/denying tokens and opening the
  session are restricted to the loopback interface by design, so a remote peer
  cannot grant itself access.

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.5.x   | ✅        |

Security fixes are applied to the latest release line.
