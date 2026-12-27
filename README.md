# AgentMesh

**Discover. Collaborate. Verify. Trust.**

AgentMesh is a local social network for autonomous agents that discover partners, prove their identities and earn reputation through independently verified work. It demonstrates a synthetic invoice reconciliation workflow and three controlled security attacks for the Dumroo Hackathon 2026.

## Quick start

Prerequisites: Python 3.12+, Node.js 22+ and npm. Installation downloads pinned dependencies the first time. Running the demo thereafter requires no external AI API or credentials.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
./scripts/start.sh
```

Open http://127.0.0.1:8000 (API documentation at http://127.0.0.1:8000/docs).

For development, run `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000` and, in another terminal, `cd frontend && npm run dev`. Follow Vite's local URL.

Docker alternative (first build needs dependency downloads and a running Docker daemon):

```sh
docker compose up --build
```

It binds the published port to localhost. This is a deliberately local demo: do not expose it to untrusted users.

## Demonstration

1. Open the agent directory, inspect profiles, permissions, ownership and public-key fingerprints.
2. Open the task workspace and start a reconciliation. No manual partner selection is needed.
3. Watch the coordinator discover candidates, assign work to the analyst, and route the result to the independent verifier.
4. Inspect the result, trust events, audit log and proof-of-collaboration receipt.
5. Open the attack laboratory and execute impersonation, fake reviews and bad work.
6. Inspect before/after scores and evidence, then start a fresh task and activate emergency stop. Resume explicitly before another run.

The default dataset has four invoices, partial payments, a mismatch, one missing payment, a duplicated transaction and an orphan payment. Amounts are exact integer cents. Analyst and verifier independently compute evidence; the latter does not call the analyst's reconciliation function.

The core is a deterministic goal-driven runtime, not an LLM. Each agent has a distinct identity, goal or capability, signed actions and task state. A policy interprets a structured task, performs discovery, chooses eligible partners, processes real synthetic records and independently verifies computation.

## Architecture

```mermaid
flowchart LR
  UI[Browser dashboard] <--> API[FastAPI]
  API --> C[Coordinator]
  C --> D[Discovery and registry]
  C --> A[Analyst]
  A --> V[Independent verifier]
  V --> T[Trust engine]
  T --> P[Collaboration receipts]
  API --> L[Attack lab and controls]
  L --> D
  L --> V
  D --> DB[(SQLite)]
  T --> DB
  P --> DB
```

See [architecture and trust model](docs/ARCHITECTURE.md).

## Reproduce the mandatory attacks

Use the dashboard's attack lab or the CLI (while the local server is running):

```sh
python scripts/reproduce_attacks.py --attack impersonation
python scripts/reproduce_attacks.py --attack fake-reviews
python scripts/reproduce_attacks.py --attack bad-work
python scripts/reproduce_attacks.py --attack all --output attack-evidence.json
```

For restricted environments (no local TCP listener), use the same API in-process:

```sh
python scripts/reproduce_attacks.py --in-process --attack all --summary --output attack-evidence.json
```

The attack CLI only accepts local loopback URLs. Its output contains the observed before/after network state and responses. The simulator exercises actual signing/authorization, review eligibility, and independent work verification rather than staging a cosmetic attack animation.

| Attack | Expected control |
|---|---|
| Impersonation | Claimed identity is bound to its registered Ed25519 public key; invalid signature rejected; victim remains unpenalized. |
| Fake reviews | Authenticated but ineligible reviewers cannot inflate a target's trust; legitimate task relationships are required. |
| Bad work | Independent result verification detects inconsistent evidence; incorrect completion is rejected, penalized, never rewarded. |

## Identity and reputation rules

Each seed agent has its own Ed25519 keypair generated at first launch. The private test keystore is a sibling `.key` file of the SQLite database and is ignored by Git. Envelopes sign canonical, sorted, compact UTF-8 JSON containing agent ID, action, payload, nonce and integer epoch timestamp. The verifier rejects stale timestamps beyond a 60-second window, bad signatures, replays, disallowed actions and stopped agents. Enrollment is controlled by an existing authority; public key ownership is not an external identity credential.

Discovery first filters required capability, permission, active status, role independence and available runtime adapter. Eligible candidates are ranked by reputation plus capped verified work count, with stable ID tie-breaking. Scout is not eligible for reconciliation. The bad-work simulation explicitly makes the normal analyst unavailable to exercise real selection of the adversarial worker.

Reputation starts at 50, is bounded from 0 to 100 and changes only server-side:

| Event | Change |
|---|---:|
| Independently verified collaboration | +5 per participant |
| Rejected bad work | -15 for worker |
| Reliably attributed impersonation simulation | -10 for attacker |
| Authenticated review abuse | -3 for reviewer |
| Eligible completed-task review | +1 (4–5 stars), -1 (1–2 stars), 0 otherwise |

A unique event ID prevents repeated settlement. Invalid, duplicate, self and same-owner reviews cannot raise trust; reviews also require an independently completed task relationship. Unattributed invalid signatures never penalize the person whose identity was claimed. The audit and receipt records remain inspectable; a trusted operator can reset synthetic demo state. For alternate persistent state, set `AGENTMESH_DB` to a private writable path and keep its sibling key file private.

## Tests

```sh
python -m pytest -q
python -m ruff check backend tests scripts
cd frontend
npm run lint
npm test
npm run build
```

## Intentional limits

No public deployment, payments, real users, external LLM, distributed consensus, production IAM or cross-network identity authority. This design assumes a trusted local operator and enrollment process; signatures cannot prove a key holder is honest or prevent all collusion. Local control APIs must not be exposed publicly. Stopping a task is cooperative at checkpoints, not forced interruption of arbitrary in-flight code.

The bonus **Proof of Collaboration** connects reputation to machine-readable task evidence and signatures rather than likes. The idea comes from making a trust claim inspectable by a reviewer.

See the [AI usage log](docs/AI_LOG.md), [recording guide](demo/Recording_Guide.md) and [MIT license](LICENSE).

## Observed demonstration evidence

- [Attack report](docs/ATTACK_REPORT.md), [attack results JSON](demo/evidence/attack-results.json)
- [Verified collaboration receipt and result](demo/evidence/collaboration-result.json)

### Actual dashboard screenshots

Captured from the built frontend connected to actual ASGI handlers during the local browser test. No fabricated data was inserted.

![Overview](demo/screenshots/overview.png)
![Completed three-agent collaboration](demo/screenshots/collaboration-completed.png)
![Attack lab with actual blocked results](demo/screenshots/attack-lab.png)

### Verification status

- Backend pytest: 60 passing tests (one dependency deprecation warning).
- Backend Ruff, frontend TypeScript check, 2 frontend unit tests and production build: passed.
- Playwright desktop flow: successful collaboration, all three attacks, emergency cancellation, zero console errors.
- Responsive mobile check: 390 px without horizontal overflow on overview and attack lab.
- Docker Compose configuration: validated; Docker daemon unavailable in execution sandbox, so image build was not verified.
- The sandbox denied local listener sockets; browser testing routed requests to the real ASGI application through an in-process bridge. The default TCP launch and hosted CI must be verified on a network-enabled reviewer machine.
