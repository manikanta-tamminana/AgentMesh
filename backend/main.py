"""HTTP surface for the single-process, localhost-only demo."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .mesh import Mesh, MeshError
from .reconciliation import Dataset

ROOT = Path(__file__).resolve().parent.parent


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: Dataset | None = None


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str = Field(min_length=1, max_length=300)
    action: str = Field(min_length=1, max_length=100)
    payload: dict
    nonce: str = Field(min_length=1, max_length=128)
    timestamp: int = Field(strict=True)
    signature: str = Field(max_length=256)


def create_app(db_path=None, delay=0.25):
    path = db_path or os.environ.get("AGENTMESH_DB", str(ROOT / "backend" / "agentmesh.sqlite"))
    mesh = Mesh(path, delay=delay)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            mesh.close()

    app = FastAPI(
        title="AgentMesh",
        description="Local synthetic agent collaboration and trust lab",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.mesh = mesh

    @app.exception_handler(MeshError)
    async def handle_mesh_error(request: Request, error: MeshError):
        return JSONResponse(status_code=error.status_code, content={"detail": str(error)})

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "AgentMesh", "mode": "local-synthetic"}

    @app.get("/api/state")
    def state():
        return mesh.state()

    @app.get("/api/agents")
    def agents():
        return mesh.state()["agents"]

    @app.get("/api/agents/{agent_id}")
    def agent(agent_id: str):
        for profile in mesh.state()["agents"]:
            if profile["id"] == agent_id:
                return profile
        raise MeshError("Unknown agent", 404)

    @app.post("/api/agents/register", status_code=201)
    def enroll(envelope: Envelope):
        return mesh.enroll(envelope.model_dump())

    @app.get("/api/discovery")
    def discovery(
        capability: Annotated[str, Query(min_length=1)] = "reconcile",
        permission: Annotated[str, Query(min_length=1)] = "analyze",
    ):
        return mesh.discover(capability, permission)

    @app.post("/api/tasks", status_code=201)
    def create_task(body: TaskRequest | None = None):
        return mesh.create_task(body.dataset.model_dump() if body and body.dataset else None)

    @app.get("/api/tasks")
    def tasks():
        return mesh.state()["tasks"]

    @app.get("/api/tasks/{task_id}")
    def task(task_id: str):
        return mesh.task(task_id)

    @app.post("/api/tasks/{task_id}/demo-review", status_code=201)
    def demonstration_review(task_id: str):
        return mesh.demonstration_review(task_id)

    @app.post("/api/tasks/{task_id}/cancel")
    def cancel(task_id: str):
        return mesh.cancel(task_id)

    @app.post("/api/agents/{agent_id}/stop")
    def stop_agent(agent_id: str):
        return mesh.control_agent(agent_id, True)

    @app.post("/api/agents/{agent_id}/resume")
    def resume_agent(agent_id: str):
        return mesh.control_agent(agent_id, False)

    @app.post("/api/emergency-stop")
    def emergency_stop():
        return mesh.emergency(True)

    @app.post("/api/resume")
    def resume():
        return mesh.emergency(False)

    @app.post("/api/reset")
    def reset():
        return mesh.reset()

    @app.get("/api/events")
    def events():
        return mesh.state()["events"]

    @app.get("/api/reputation")
    def reputation():
        return mesh.state()["reputation_events"]

    @app.get("/api/receipts")
    def receipts():
        return mesh.state()["receipts"]

    @app.get("/api/receipts/{receipt_id}")
    def receipt(receipt_id: str):
        for item in mesh.state()["receipts"]:
            if item["id"] == receipt_id:
                return item
        raise MeshError("Unknown receipt", 404)

    @app.get("/api/receipts/{receipt_id}/verify")
    def verify_receipt(receipt_id: str):
        return mesh.check_receipt(receipt_id)

    @app.get("/api/reviews")
    def reviews():
        return mesh.state()["reviews"]

    @app.post("/api/reviews", status_code=201)
    def review(envelope: Envelope):
        return mesh.submit_review(envelope.model_dump())

    @app.get("/api/attacks")
    def attacks():
        return mesh.state()["attacks"]

    @app.post("/api/attacks/{kind}")
    def attack(kind: str):
        return mesh.attack(kind)

    frontend = ROOT / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
