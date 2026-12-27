# AI usage log

Development uses ChatGPT/Codex with parallel backend, frontend, and QA workstreams. The user approved ordinary implementation choices and provided the problem statement, master requirements and project name. No claim is made that the user personally authored AI-generated code.

| Phase | AI assistance | Independent check / correction |
|---|---|---|
| 1 | Read master brief; selected modular local application and initialized repository. | Checked installed Python/Node packages, Git configuration, DNS, Docker, browser tooling. |
| 1 | Created dependency pins, CI, Docker configuration and local start script. | `docker compose config` passed; Docker daemon unavailable. Hosted CI not yet run. |
| 1 | Parallel planning for backend, frontend and security tests; agreed API contract. | Contract sent to independent agents; integration verification pending. |
| 1 | Tried installing Playwright offline; npm cache metadata lookup failed. | Retrieved cached package tarballs; normal Chromium launch failed due to sandbox Mach rendezvous, but single-process launch succeeded. Loopback server bind was denied. |
| 2–3 | Backend agent implemented signed envelopes, SQLite, enrollment, ranking, three-agent runtime, verifier, trust and synthetic attacks. | QA agent independently tested real API routes and flagged malformed verification values, replay/reset concerns and omitted settlement entries in receipts. Back end corrected type-exact verification, retained nonces across reset, enforced complete settlement facts and validated receipt signatures, hashes and trust ledger consistency. |
| 4 | Frontend agent implemented React/TypeScript dashboard with six views. | Actual browser requests were fulfilled using the real ASGI app (no fake responses), because loopback bind was forbidden. A desktop journey verified task completion, all three blocked attacks and emergency cancellation; mobile width 390 px, no horizontal overflow or console errors. Frontend corrected sort order and ambiguous reputation labels based on API contract. |
| 5 | QA agent expanded tests and added a loopback-only/in-process attack CLI. | 60 automated tests passed, with one installed-dependency deprecation warning. Ruff, TypeScript lint, frontend unit tests and production build passed. |
| 6 | Prepared one-page proposal, source report, recording and reviewer rehearsal materials. | Proposal rendered to PNG and inspected; actual recorded results are separate from source claims. GitHub publication is blocked by DNS/network and unverified authentication. |

No user-supplied personal experience or résumé details were invented. The local project is intentionally deterministic and no external AI model was called by the application. No attack traffic leaves the local synthetic application.
