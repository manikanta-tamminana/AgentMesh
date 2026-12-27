"""Isolated ASGI clients and deterministic polling helpers for integration tests."""

import os
import time
from importlib import import_module

import pytest
from fastapi.testclient import TestClient

# Avoid eagerly seeding the standard demonstration database on module import.
os.environ["AGENTMESH_DB"] = ":memory:"
create_app = import_module("backend.main").create_app

TERMINAL = {"completed", "failed", "cancelled"}


@pytest.fixture
def client(tmp_path):
    """Never mutate the reviewer's default demonstration database."""
    app = create_app(db_path=str(tmp_path / "agentmesh.sqlite3"), delay=0.025)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def mesh(client):
    return client.app.state.mesh


def json_response(response):
    assert 200 <= response.status_code < 300, response.text
    return response.json()


def state(client):
    return json_response(client.get("/api/state"))


def agent(client, agent_id):
    return next(item for item in state(client)["agents"] if item["id"] == agent_id)


def start(client, body=None):
    return json_response(client.post("/api/tasks", json=body or {}))


def wait_for(client, task_id, predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = json_response(client.get(f"/api/tasks/{task_id}"))
        if predicate(task):
            return task
        time.sleep(0.01)
    pytest.fail(f"Task {task_id} did not reach expected state, last result: {task}")


def completed(client):
    task = start(client)
    finished = wait_for(client, task["id"], lambda item: item["status"] in TERMINAL)
    assert finished["status"] == "completed", finished
    return finished


@pytest.fixture
def completed_task(client):
    return completed(client)
