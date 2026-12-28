# Interactive observability enhancement

The verified baseline remains recoverable at `049c882dd1d4eebc9b18f6b9268a1e9566455c81`. The enhancement is frontend-only: existing API routes, backend security policies, task execution, receipt verification and dependencies remain unchanged.

## Demo journey

1. Open Overview, select an identity, inspect the fingerprint, zoom or pan, and use the list alternative or full profile.
2. Open Task workspace and launch invoice reconciliation. Watch the recorded execution stages; expand a stage and its event evidence. Open Overview while the task is active to see observed communication pathways.
3. Open Attack laboratory and run identity impersonation, fake reviews and fabricated work. Each result comes from the actual attack API; the expected defense is explicitly separate from the observed checks. The previous recorded result remains labeled while another request is pending.
4. Open Trust center and inspect actual reputation transitions, filter agents, select an event, expand receipt signatures and reputation events, verify the receipt against the backend and export JSON.
5. Launch another collaboration and open Audit & controls. Cancel the emergency-stop confirmation first, then confirm it; verify cancellation, blocking of new work, and explicit resume.

## Verification

Local production bundle served in real Chromium using the local ASGI TestClient bridge (no mocked API responses). The browser journey exercised graph node selection via keyboard, zoom/reset, graph/list switching and detail navigation; completed reconciliation with backend verification; active network pathways; expandable timeline and attack evidence; three attack runs; chart event selection and filters; receipt integrity check; cancelled confirmation and real emergency-stop cancellation/resume. No console errors were observed. Four viewport widths (1440, 1024, 768, 390 px) were checked for horizontal page overflow across Overview, Task workspace, Attack laboratory and Trust center. Reduced-motion media preference was enabled in the browser; the animated pathways are disabled by the corresponding CSS rule.

| Check | Local result |
|---|---|
| Backend pytest | 60 passed |
| Backend Ruff | Passed |
| Frontend unit tests | 6 passed (2 existing, 4 new) |
| TypeScript lint | Passed |
| Vite production build | Passed |
| Browser collaboration | Completed and verified |
| Identity impersonation | Blocked; attacker 50 → 40, victim 55 → 55 |
| Fake reviews | Blocked; target 50 → 50; both reviewers 50 → 47 |
| Fabricated work | Blocked; worker 50 → 35; independent verifier rejected altered totals and discrepancies |
| Emergency stop | Cancelled active task, then resumed network |
| Responsive & browser console | Passed all 4 sizes; no console errors |

Scores above are from the fresh browser-run sandbox and are not predetermined UI values. They can differ after repeated runs. The backend one-time pytest dependency deprecation warning is pre-existing. Graph edges summarize actual discovery, assignment, signed-result and verdict events; this is a polling-based view, not a packet-capture or streaming transport. At narrow viewports, use List view or zoom to inspect individual nodes comfortably. Demo data is synthetic.

## Screenshots

Actual Chromium captures (not mockups): [enhanced screenshots](../demo/screenshots-enhanced/). The original baseline captures are unchanged in [demo/screenshots](../demo/screenshots/).

## Commands

Run `python3 -m pytest -q`, `python3 -m ruff check backend tests scripts` in the repository and `npm run test`, `npm run lint`, `npm run build` in `frontend`. To reproduce the interactive journey, start the existing local application as documented in the README and follow the steps above.
