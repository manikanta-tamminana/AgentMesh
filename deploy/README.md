# AgentMesh public hackathon demo (deployment overlay)

**Base:** exact Git commit `049c882dd1d4eebc9b18f6b9268a1e9566455c81`.
Do not merge into or reset the verified main branch. Apply these additional files
on a separate branch rooted at the base commit. No original app files change.

## Provider

Render free Docker web service, one instance, Singapore region if available, no
paid disk, database, AI service or payment method. HTTPS is provided by Render.
Render Free sleeps after 15 minutes without incoming traffic; wake-up may take
about one minute. It has 512 MB RAM and shared monthly quotas. The dashboard
polls, so close inactive tabs. The URL and build are not guaranteed until tested.

## Deployment steps (only after owner approval)

1. Publish a separate Git branch `deploy/public-demo` at the base plus this overlay.
   Review the exact tracked diff and scan for credentials before publishing.
   Keep `main` and the verified baseline untouched.
2. Sign in at https://dashboard.render.com using your own account. Authorize
   Render to read only the AgentMesh GitHub repository if prompted.
3. New > Web Service; select AgentMesh, branch `deploy/public-demo`, Docker,
   Free instance, Singapore if available. Set Dockerfile path to
   `./deploy/Dockerfile` and Docker context to repository root. Disable
   auto-deploy; health check path `/health`. Alternatively import the
   `render.yaml` Blueprint from the deployment branch only.
4. Render provides PORT and RENDER_EXTERNAL_URL. No keystore, token, AI key
   or database credentials are needed. If the external URL is absent, set
   DEMO_ORIGIN to the exact HTTPS origin (no path).
5. Check build logs and /health; run the core workflow in a browser and a
   separate browser session. Confirm all three attacks, completed receipt,
   cancellation, session isolation, direct custom-data rejection, and no private
   keys or arbitrary enrollment endpoints. Check startup after inactivity.
6. Report the actual HTTPS URL, deployment revision and verification results.
   Do not submit to Dumroo or enter paid billing information.

## Security boundaries

A visitor's random secure HttpOnly SameSite cookie selects a separate in-memory
SQLite database and fresh server-only Ed25519 runtime keys. No existing SQLite,
keystore or user data is copied. Each session has a 10-minute inactivity
and 45-minute absolute limit; up to eight concurrent sessions, 48 mutation
attempts, request sizes <= 1 KiB, bounded requests and one active reconciliation.
Only default synthetic dataset and built-in simulation/control actions are
accepted. Raw signed review/enrollment and arbitrary datasets are disabled.
Mutations must be same-origin. No application access logs are enabled.
The hosting provider may still process IP addresses and service metadata.

Sessions are intentionally disposable: sleep, restart or expiration resets
history/identities. Do not upload real data. This is not production IAM, a
distributed trust system, or a DoS-proof public service. Capacity may be exhausted
by many concurrent visitors. The core deterministic threat model is unchanged.
The public link requires no login; users control only their session.

## Local checks

From the overlay-added branch with frontend dependencies and Python deps installed:

```sh
(cd frontend && npm ci && npm run build)
DEMO_ORIGIN=https://demo.example python -m pytest -q deploy/public_demo_checks.py
AGENTMESH_DB=:memory: python -m pytest -q tests
```

Actual container build and internet deployment must be verified separately.
