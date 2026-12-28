import time

from fastapi.testclient import TestClient

from deploy import public_demo as demo

ORIGIN = "https://demo.example"


def test_public_workflow_and_isolation():
    app = demo.PublicDemo(ORIGIN)
    with TestClient(app, base_url=ORIGIN) as a:
        b = TestClient(app, base_url=ORIGIN)
        assert a.get("/").status_code == 200
        assert a.get("/health").json()["mode"] == "isolated-synthetic-demo"
        initial = a.get("/api/state")
        assert initial.status_code == 200
        assert "HttpOnly" in initial.headers["set-cookie"]
        assert "Secure" in initial.headers["set-cookie"]
        assert initial.headers["cache-control"] == "no-store"
        other = b.get("/api/state").json()
        assert initial.json()["agents"][0]["public_key"] != other["agents"][0]["public_key"]
        assert all(s.app.state.mesh.db_path == ":memory:" for s in app.sessions.values())
        assert a.post("/api/tasks", json={}).status_code == 403
        h = {"Origin": ORIGIN}
        assert a.post("/api/agents/register", headers=h, json={}).status_code == 404
        assert a.post("/api/reviews", headers=h, json={}).status_code == 404
        assert a.post("/api/tasks", headers=h, json={"dataset": {"invoices": []}}).status_code == 400
        time.sleep(0.5)
        t = a.post("/api/tasks", headers=h, json={})
        assert t.status_code == 201, t.text
        task_id = t.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            task = a.get(f"/api/tasks/{task_id}").json()
            if task["status"] == "completed":
                break
            time.sleep(0.4)
        assert task["status"] == "completed", task
        assert task["verification"]["valid"]
        assert task["result"]["totals"]["invoiced_cents"] == 31500
        assert a.get(f"/api/receipts/{task_id}/verify").json()["valid"]
        assert b.get(f"/api/tasks/{task_id}").status_code == 404
        assert b.get("/api/state").json()["tasks"] == []
        for kind in ("impersonation", "fake-reviews", "bad-work"):
            time.sleep(0.35)
            r = a.post(f"/api/attacks/{kind}", headers=h)
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "blocked"
        time.sleep(0.5)
        t2 = a.post("/api/tasks", headers=h, json={})
        assert t2.status_code == 201, t2.text
        assert a.post("/api/emergency-stop", headers=h).status_code == 200
        assert a.get("/api/tasks/" + t2.json()["id"]).json()["status"] == "cancelled"
        assert b.get("/api/state").json()["emergency_stop"] is False
        time.sleep(0.5)
        assert a.post("/api/resume", headers=h).status_code == 200
        assert a.post("/api/reset", headers=h).status_code == 200
        assert a.get("/api/state").json()["tasks"] == []
        assert b.get("/api/state").json()["attacks"] == []
        b.close()


def test_public_bounds(monkeypatch):
    monkeypatch.setattr(demo, "MAX_SESSIONS", 1)
    monkeypatch.setattr(demo, "MAX_MUTATIONS", 1)
    app = demo.PublicDemo(ORIGIN)
    with TestClient(app, base_url=ORIGIN) as a:
        b = TestClient(app, base_url=ORIGIN)
        assert a.get("/api/state").status_code == 200
        assert b.get("/api/state").status_code == 503
        assert b.post("/api/reset", headers={"Origin": ORIGIN}).status_code == 401
        assert a.get("/api/state", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert a.post("/api/tasks", headers={"Origin": ORIGIN}, content=b"x"*1025).status_code == 413
        assert a.post("/api/emergency-stop", headers={"Origin": ORIGIN}).status_code == 200
        assert a.post("/api/resume", headers={"Origin": ORIGIN}).status_code == 429
        assert a.get("/docs").status_code == 404
        assert a.get("/backend/agentmesh.sqlite.key").status_code == 404
        b.close()
