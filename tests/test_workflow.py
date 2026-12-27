"""End-to-end tests use the API and actual persisted agent state."""

import time

from conftest import TERMINAL, agent, completed, json_response, start, state, wait_for
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi.testclient import TestClient

from backend.identity import canonical, digest
from backend.main import create_app

SEED_AGENTS = {
    "coordinator",
    "analyst",
    "verifier",
    "scout",
    "impersonator",
    "review-bot-a",
    "review-bot-b",
    "bad-worker",
}


def test_health(client):
    assert client.get("/health").status_code == 200


def test_registered_agent_profiles_have_distinct_keys_and_no_private_material(client):
    agents = state(client)["agents"]
    assert SEED_AGENTS <= {item["id"] for item in agents}
    assert len({item["public_key"] for item in agents}) == len(agents)
    assert len({item["fingerprint"] for item in agents}) == len(agents)
    for item in agents:
        for field in (
            "id",
            "name",
            "owner",
            "capabilities",
            "permissions",
            "status",
            "reputation",
            "created_at",
        ):
            assert field in item
        assert not any("private" in key.lower() for key in item)


def test_discovery_rejects_mismatched_capabilities_and_is_deterministic(client, mesh):
    first = mesh.discover("reconcile", "analyze")
    second = mesh.discover("reconcile", "analyze")
    assert first == second
    assert (
        json_response(client.get("/api/discovery?capability=reconcile&permission=analyze")) == first
    )
    chosen = [candidate for candidate in first if candidate["selected"]]
    assert len(chosen) == 1
    assert chosen[0]["agent_id"] == "analyst"
    assert chosen[0]["eligible"]
    assert any(not candidate["eligible"] for candidate in first)
    assert all(candidate["reasons"] for candidate in first)


def test_real_collaboration_has_three_agents_and_evidence(client):
    before = state(client)
    task = completed(client)
    team = task["team"]
    assert len(set(team.values())) == 3
    assert set(team.values()) == {"coordinator", "analyst", "verifier"}
    assert task["discovery"]
    assert task["timeline"]
    assert task["result"]
    assert task["verification"]
    assert task["receipt_id"]
    after = state(client)
    old_scores = {item["id"]: item["reputation"] for item in before["agents"]}
    for agent_id in team.values():
        assert agent(client, agent_id)["reputation"] > old_scores[agent_id]
    events = [e for e in after["reputation_events"] if e["task_id"] == task["id"]]
    assert {event["agent_id"] for event in events} == set(team.values())
    assert all(event["after"] > event["before"] for event in events)
    assert len({event["id"] for event in events}) == len(events)
    receipts = [item for item in after["receipts"] if item["id"] == task["receipt_id"]]
    assert len(receipts) == 1
    assert receipts[0]["task_id"] == task["id"]


def test_cancelled_task_never_rewards_agents(client):
    task = start(client)
    response = client.post(f"/api/tasks/{task['id']}/cancel")
    assert response.status_code < 300, response.text
    finished = wait_for(client, task["id"], lambda item: item["status"] in TERMINAL)
    assert finished["status"] == "cancelled"
    # Let a full normal run duration pass; a cancelled task must remain terminal.
    time.sleep(0.18)
    later = json_response(client.get(f"/api/tasks/{task['id']}"))
    assert later["status"] == "cancelled"
    assert later["timeline"] == finished["timeline"]
    assert not any(
        event["task_id"] == task["id"] and event["after"] > event["before"]
        for event in state(client)["reputation_events"]
    )


def test_stop_agent_changes_discovery_and_resume_restores(client, mesh):
    json_response(client.post("/api/agents/analyst/stop"))
    candidates = mesh.discover("reconcile", "analyze")
    assert not next(item for item in candidates if item["agent_id"] == "analyst")["eligible"]
    json_response(client.post("/api/agents/analyst/resume"))
    candidates = mesh.discover("reconcile", "analyze")
    assert next(item for item in candidates if item["agent_id"] == "analyst")["eligible"]


def test_emergency_stop_cancels_active_task_and_blocks_new_work(client):
    task = start(client)
    json_response(client.post("/api/emergency-stop"))
    assert state(client)["emergency_stop"] is True
    finished = wait_for(client, task["id"], lambda item: item["status"] in TERMINAL)
    assert finished["status"] == "cancelled"
    assert client.post("/api/tasks", json={}).status_code >= 400
    assert not any(
        e["task_id"] == task["id"] and e["after"] > e["before"]
        for e in state(client)["reputation_events"]
    )
    json_response(client.post("/api/resume"))
    assert state(client)["emergency_stop"] is False
    completed(client)
    assert json_response(client.get(f"/api/tasks/{task['id']}"))["status"] == "cancelled"
    assert not any(event["task_id"] == task["id"] for event in state(client)["reputation_events"])


def test_database_persists_verified_tasks_scores_and_receipts(tmp_path):
    database = str(tmp_path / "restart.sqlite3")
    with TestClient(create_app(db_path=database, delay=0.025)) as first:
        task = completed(first)
        before = state(first)
    with TestClient(create_app(db_path=database, delay=0.025)) as second:
        after = state(second)
        recovered = json_response(second.get(f"/api/tasks/{task['id']}"))
        assert recovered["status"] == "completed"
        assert recovered["receipt_id"] == task["receipt_id"]
        assert {item["id"]: item["reputation"] for item in before["agents"]} == {
            item["id"]: item["reputation"] for item in after["agents"]
        }
        assert before["receipts"] == after["receipts"]
        assert before["reputation_events"] == after["reputation_events"]


def test_public_reset_returns_to_clean_seed(client):
    completed(client)
    json_response(client.post("/api/reset"))
    initial = state(client)
    assert not initial["tasks"]
    assert not initial["receipts"]
    assert not initial["reputation_events"]
    assert initial["emergency_stop"] is False
    assert SEED_AGENTS <= {item["id"] for item in initial["agents"]}


def test_receipt_signatures_can_be_independently_checked(client, completed_task):
    task = completed_task
    snapshot = state(client)
    receipt = next(item for item in snapshot["receipts"] if item["id"] == task["receipt_id"])
    assert receipt["input_hash"] == digest(task["dataset"])
    assert receipt["output_hash"] == digest(task["result"])
    assert receipt["receipt_hash"] == digest(
        {key: value for key, value in receipt.items() if key != "receipt_hash"}
    )
    registered_keys = {item["id"]: item["public_key"] for item in snapshot["agents"]}
    envelopes = receipt["signatures"]
    if isinstance(envelopes, dict):
        envelopes = list(envelopes.values())
    signers = set()
    for envelope in envelopes:
        body = {key: value for key, value in envelope.items() if key != "signature"}
        public_key = Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(registered_keys[body["agent_id"]])
        )
        public_key.verify(bytes.fromhex(envelope["signature"]), canonical(body))
        signers.add(body["agent_id"])
        assert body["payload"]["task_id"] == task["id"]
        assert body["payload"]["input_hash"] == receipt["input_hash"]
        if body["agent_id"] in {"analyst", "verifier"}:
            assert body["payload"]["output_hash"] == receipt["output_hash"]
    assert signers == set(task["team"].values())


def test_api_rejects_invalid_input_before_task_creation(client):
    invalid = {"dataset": {"invoices": [{"id": "A", "amount_cents": -100}], "transactions": []}}
    response = client.post("/api/tasks", json=invalid)
    assert response.status_code >= 400
    assert not state(client)["tasks"]


def test_individual_agent_stop_cancels_assigned_task(tmp_path):
    app = create_app(db_path=str(tmp_path / "control.sqlite3"), delay=0.1)
    with TestClient(app) as client:
        task = start(client)
        assigned = wait_for(
            client, task["id"], lambda item: item["status"] in {"assigned", "executing"}
        )
        assert assigned["team"]["analyst"] == "analyst"
        json_response(client.post("/api/agents/analyst/stop"))
        final = wait_for(client, task["id"], lambda item: item["status"] in TERMINAL)
        assert final["status"] == "cancelled"
        assert not any(
            event["task_id"] == task["id"] for event in state(client)["reputation_events"]
        )


def test_discovery_ranking_reacts_to_verified_reputation(mesh):
    before = mesh.discover("reconcile", "analyze")
    assert next(item for item in before if item["selected"])["agent_id"] == "analyst"
    mesh.settle("bad-worker", 1, "Test-only ranking input", "ranking-test")
    after = mesh.discover("reconcile", "analyze")
    assert next(item for item in after if item["selected"])["agent_id"] == "bad-worker"


def test_receipt_validation_api_checks_signatures_even_after_rehash(client, mesh, completed_task):
    task_id = completed_task["id"]
    receipt_id = completed_task["receipt_id"]
    endpoint = f"/api/receipts/{receipt_id}/verify"
    first = json_response(client.get(endpoint))
    assert first["valid"] is True
    assert first["status"] == "completed"
    # Rehash a modified signature so a checksum-only implementation would pass.
    with mesh.lock, mesh.store.transaction():
        receipt = mesh.store.get("receipts", receipt_id)
        receipt["signatures"][1]["signature"] = "00" * 64
        receipt["receipt_hash"] = digest(
            {key: value for key, value in receipt.items() if key != "receipt_hash"}
        )
        mesh.store.put("receipts", receipt)
    rejected = json_response(client.get(endpoint))
    assert rejected["valid"] is False
    assert rejected["reasons"]
    assert completed_task["id"] == task_id


def test_receipt_validation_detects_missing_settlement_events(client, mesh, completed_task):
    receipt_id = completed_task["receipt_id"]
    with mesh.lock, mesh.store.transaction():
        receipt = mesh.store.get("receipts", receipt_id)
        receipt["reputation_events"] = []
        receipt["receipt_hash"] = digest(
            {key: value for key, value in receipt.items() if key != "receipt_hash"}
        )
        mesh.store.put("receipts", receipt)
    assert json_response(client.get(f"/api/receipts/{receipt_id}/verify"))["valid"] is False


def test_custom_dataset_is_processed_end_to_end(client):
    body = {
        "dataset": {
            "invoices": [
                {"id": "I-101", "amount_cents": 1234},
                {"id": "I-102", "amount_cents": 3600},
            ],
            "transactions": [
                {"id": "T-101", "invoice_id": "I-101", "amount_cents": 1234},
                {"id": "T-102", "invoice_id": "I-102", "amount_cents": 1200},
            ],
        }
    }
    task = start(client, body)
    result = wait_for(client, task["id"], lambda item: item["status"] in TERMINAL)
    assert result["status"] == "completed"
    assert result["dataset"] == body["dataset"]
    assert result["result"]["totals"] == {
        "invoiced_cents": 4834,
        "paid_cents": 2434,
        "difference_cents": -2400,
        "orphan_cents": 0,
    }
    assert len(result["result"]["matched"]) == 1
    assert len(result["result"]["mismatches"]) == 1
    assert result["verification"]["valid"] is True


def test_reexecuting_terminal_task_does_not_settle_again(client, mesh, completed_task):
    original = state(client)
    mesh.run_task(completed_task["id"])
    repeated = state(client)
    assert original["reputation_events"] == repeated["reputation_events"]
    assert original["receipts"] == repeated["receipts"]
    assert {
        item["id"]: (item["reputation"], item["completed_tasks"]) for item in original["agents"]
    } == {item["id"]: (item["reputation"], item["completed_tasks"]) for item in repeated["agents"]}
