# Validation log

Verified using Python 3.13, Node 26 and the dependencies pinned in this repository on the development host.

- `python3 -m pytest -q`: 60 tests; one installed dependency deprecation warning (AnyIO pytest plugin).
- `python3 -m ruff check backend tests scripts`: pass.
- `npm run lint`: TypeScript check pass.
- `npm test`: 2 passing unit tests.
- `npm run build`: production build pass.
- Clean offline npm lockfile install passed using cached artifacts; no runtime external services required.
- `docker compose config --quiet`: pass; Docker daemon unavailable, image build unverified.
- `python3 scripts/reproduce_attacks.py --in-process --attack all --summary`: all attacks blocked; actual scores in the attack report and evidence.
- Built application browser journey: real frontend fetch calls routed through ASGI TestClient on the actual backend, no mocked responses or test-mode data. Desktop 1440 x 900; mobile 390 x 844. Verified agent search, successful task, all attacks, emergency stop/resume, no console errors and no page-level horizontal overflow at mobile width.

The restricted environment denied a normal local TCP listener and GitHub network resolution. Thus the socket-free integration test distinguishes tested application behavior from unverified TCP serving and hosted CI. No Docker build, hosted CI, external dependency vulnerability service or public repository link is claimed.

The automated suite includes malformed values, Ed25519 envelope verification, replay protection including demo reset, permission failure, enrollment, deterministic discovery, custom data, bad-work verification, authorized and ineligible reviews, duplicate settlement protection, score bounds, durable persistence, cancellation/stops, receipt-signature and settlement integrity.
