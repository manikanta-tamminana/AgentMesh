"""Public hackathon demo adapter; baseline agent engine remains unchanged."""
import asyncio
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

# Never use a workspace database or persisted signing keys in a public demo.
os.environ["AGENTMESH_DB"] = ":memory:"
from backend.main import app as unused_local_app  # noqa: E402
from backend.main import create_app

unused_local_app.state.mesh.close()
ROOT = Path(__file__).resolve().parent.parent
COOKIE = "agentmesh_demo"
MAX_SESSIONS = 8
IDLE_SECONDS = 600
LIFETIME_SECONDS = 2700
MAX_MUTATIONS = 48
MAX_BODY = 1024
MAX_INFLIGHT = 3

READ = re.compile(
    r"/api/(?:state|agents(?:/[a-z0-9-]{1,64})?|tasks(?:/[a-f0-9]{32})?"
    r"|events|reputation|receipts(?:/[a-f0-9]{32}(?:/verify)?)?|reviews|attacks)"
)
WRITE = re.compile(
    r"/api/(?:tasks(?:/[a-f0-9]{32}/(?:cancel|demo-review))?"
    r"|agents/[a-z0-9-]{1,64}/(?:stop|resume)|emergency-stop|resume|reset"
    r"|attacks/(?:impersonation|fake-reviews|bad-work))"
)


@dataclass
class Session:
    app: object
    created: float
    touched: float
    tokens: float = 8.0
    token_time: float = 0.0
    mutations: int = 0
    inflight: int = 0
    writing: bool = False


class PublicDemo:
    def __init__(self, origin, *, secure=True):
        parsed = urlsplit(origin)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
            raise RuntimeError("DEMO_ORIGIN must be the exact external origin without a trailing slash")
        if secure and parsed.scheme != "https":
            raise RuntimeError("Public demo requires HTTPS")
        self.origin = origin
        self.secure = secure
        self.sessions = {}

        @asynccontextmanager
        async def lifespan(_):
            try:
                yield
            finally:
                for session in self.sessions.values():
                    session.app.state.mesh.close()
                self.sessions.clear()

        self.static = Starlette(
            routes=[
                Route("/health", lambda _: JSONResponse({"status": "ok", "mode": "isolated-synthetic-demo"})),
                Mount("/", app=StaticFiles(directory=ROOT / "frontend" / "dist", html=True)),
            ],
            lifespan=lifespan,
        )

    async def reject(self, scope, receive, send, status, detail):
        response = JSONResponse({"detail": detail}, status_code=status, headers={"Cache-Control": "no-store"})
        await response(scope, receive, send)

    def reclaim(self, now):
        for key, s in list(self.sessions.items()):
            if not s.inflight and (now - s.touched > IDLE_SECONDS or now - s.created > LIFETIME_SECONDS):
                self.sessions.pop(key).app.state.mesh.close()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.static(scope, receive, send)
        path = scope["path"]
        method = scope["method"]
        if not path.startswith("/api"):
            if method not in {"GET", "HEAD"}:
                return await self.reject(scope, receive, send, 405, "Method not allowed")
            return await self.static(scope, receive, send)
        allowed = READ.fullmatch(path) if method == "GET" else WRITE.fullmatch(path) if method == "POST" else False
        if not allowed:
            return await self.reject(scope, receive, send, 404, "Not available in the public synthetic demo")
        request = Request(scope, receive=receive)
        if scope.get("query_string"):
            return await self.reject(scope, receive, send, 400, "Query parameters are disabled")
        if request.headers.get("sec-fetch-site") == "cross-site":
            return await self.reject(scope, receive, send, 403, "Cross-site requests are disabled")
        if method == "POST" and request.headers.get("origin") != self.origin:
            return await self.reject(scope, receive, send, 403, "Same-origin requests required")
        now = time.monotonic()
        self.reclaim(now)
        key = request.cookies.get(COOKIE)
        session = self.sessions.get(key)
        new = False
        if session is None:
            if method != "GET" or path != "/api/state":
                return await self.reject(scope, receive, send, 401, "Open the dashboard to start a demo session")
            if len(self.sessions) >= MAX_SESSIONS:
                return await self.reject(scope, receive, send, 503, "Demo capacity reached; try again after inactive sessions expire")
            key = secrets.token_urlsafe(32)
            session = self.sessions[key] = Session(create_app(db_path=":memory:"), now, now, token_time=now)
            new = True
        if now - session.created > LIFETIME_SECONDS:
            return await self.reject(scope, receive, send, 503, "Demo session expired; reload the dashboard")
        session.tokens = min(8.0, session.tokens + (now - session.token_time) * 4)
        session.token_time = now
        if session.tokens < 1 or session.inflight >= MAX_INFLIGHT:
            return await self.reject(scope, receive, send, 429, "Too many requests; wait a moment")
        if method == "POST" and (session.writing or session.mutations >= MAX_MUTATIONS):
            return await self.reject(scope, receive, send, 429, "Demo action limit reached or an action is in progress")
        session.tokens -= 1
        session.touched = now
        session.inflight += 1
        if method == "POST":
            session.writing = True
        try:
            body = b""
            if method == "POST":
                try:
                    async with asyncio.timeout(3):
                        async for chunk in request.stream():
                            body += chunk
                            if len(body) > MAX_BODY:
                                return await self.reject(scope, receive, send, 413, "Request too large")
                except (TimeoutError, RuntimeError):
                    return await self.reject(scope, receive, send, 400, "Invalid or slow request")
                if body.strip() not in {b"", b"{}"}:
                    return await self.reject(scope, receive, send, 400, "Only built-in synthetic data is allowed")
                session.mutations += 1
                if path in {"/api/tasks", "/api/attacks/bad-work"}:
                    mesh = session.app.state.mesh
                    if any(t["status"] in {"queued", "discovery", "assigned", "executing", "verifying"} for t in mesh.state()["tasks"]):
                        return await self.reject(scope, receive, send, 409, "Finish or cancel the current task first")

            sent_body = False

            async def replay():
                nonlocal sent_body
                if not sent_body:
                    sent_body = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            async def secured_send(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers", []))
                    headers.append((b"cache-control", b"no-store"))
                    headers.append((b"x-content-type-options", b"nosniff"))
                    if new:
                        cookie = f"{COOKIE}={key}; Path=/; HttpOnly; SameSite=Strict; Max-Age={LIFETIME_SECONDS}"
                        if self.secure:
                            cookie += "; Secure"
                        headers.append((b"set-cookie", cookie.encode("ascii")))
                    message = {**message, "headers": headers}
                await send(message)

            await session.app(scope, replay if method == "POST" else receive, secured_send)
        finally:
            session.inflight -= 1
            if method == "POST":
                session.writing = False


# Render injects RENDER_EXTERNAL_URL; local tests explicitly specify a local origin.
def make_app():
    origin = os.getenv("DEMO_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL")
    if not origin:
        raise RuntimeError("Set DEMO_ORIGIN to the exact HTTPS URL")
    return PublicDemo(origin.rstrip("/"), secure=os.getenv("DEMO_LOCAL_TEST") != "1")


app = make_app()
