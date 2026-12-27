"""Security properties at the signed-message and HTTP trust boundaries."""

import copy
import time

import pytest
from conftest import agent, json_response, state
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from backend.identity import signed
from backend.main import create_app
from backend.mesh import MeshError


def sign_result(mesh):
    return mesh.sign("analyst", "result", {"task_id": "synthetic-test", "subtotal": 12500})


def authenticate_result(mesh, envelope):
    return mesh.authenticate(envelope, "analyze", expected_action="result")


def test_valid_signature_identifies_exact_signer(mesh):
    envelope = sign_result(mesh)
    authenticated = authenticate_result(mesh, envelope)
    assert authenticated["id"] == "analyst"


def test_identity_is_not_authorized_by_claimed_id(mesh):
    forged = mesh.sign("impersonator", "result", {"task_id": "test"}, claimed_id="analyst")
    with pytest.raises(MeshError):
        authenticate_result(mesh, forged)


def test_signature_binds_payload_and_failed_attempt_does_not_spend_nonce(mesh):
    original = sign_result(mesh)
    altered = copy.deepcopy(original)
    altered["payload"]["subtotal"] = 999999
    with pytest.raises(MeshError):
        authenticate_result(mesh, altered)
    assert authenticate_result(mesh, original)["id"] == "analyst"


@pytest.mark.parametrize(
    "field,value", [("nonce", "changed"), ("action", "register"), ("timestamp", 1)]
)
def test_signature_binds_context_metadata(mesh, field, value):
    original = sign_result(mesh)
    original[field] = value
    with pytest.raises(MeshError):
        authenticate_result(mesh, original)


def test_replay_is_rejected(mesh):
    envelope = sign_result(mesh)
    authenticate_result(mesh, envelope)
    with pytest.raises(MeshError):
        authenticate_result(mesh, envelope)


@pytest.mark.parametrize("offset", [-120, 120])
def test_cryptographically_valid_stale_or_future_messages_rejected(mesh, offset):
    envelope = mesh.sign(
        "analyst", "result", {"task_id": "test"}, timestamp=int(time.time()) + offset
    )
    with pytest.raises(MeshError):
        authenticate_result(mesh, envelope)


def test_permission_enforced_even_with_valid_signature(mesh):
    signed = mesh.sign("scout", "result", {"task_id": "test"})
    with pytest.raises(MeshError):
        authenticate_result(mesh, signed)


def test_action_not_confused_with_another_validly_signed_action(mesh):
    signed = mesh.sign("analyst", "review", {"task_id": "test"})
    with pytest.raises(MeshError):
        authenticate_result(mesh, signed)


def test_malformed_signatures_do_not_crash_authenticator(mesh):
    invalid = sign_result(mesh)
    invalid["signature"] = "not-validly-encoded-!!!"
    with pytest.raises(MeshError):
        authenticate_result(mesh, invalid)


def registration_payload(agent_id, private_key):
    return {
        "id": agent_id,
        "name": "Synthetic enrolled test agent",
        "description": "A synthetic registration used by automated tests",
        "owner": "Test organization",
        "capabilities": ["search"],
        "permissions": ["search"],
        "public_key": private_key.public_key().public_bytes_raw().hex(),
    }


def test_enrollment_requires_authority_and_binds_new_public_key(client, mesh):
    key = Ed25519PrivateKey.generate()
    profile = registration_payload("enrollment-test", key)
    unauthorized = mesh.sign("analyst", "register", profile)
    assert client.post("/api/agents/register", json=unauthorized).status_code >= 400
    authorized = mesh.sign("coordinator", "register", profile)
    json_response(client.post("/api/agents/register", json=authorized))
    stored = agent(client, "enrollment-test")
    assert stored["owner"] == profile["owner"]
    assert stored["public_key"] == profile["public_key"]
    assert "private_key" not in stored
    external = signed(key, "enrollment-test", "search", {"query": "synthetic"})
    assert (
        mesh.authenticate(external, "search", expected_action="search")["id"] == "enrollment-test"
    )
    duplicate = mesh.sign("coordinator", "register", profile)
    assert client.post("/api/agents/register", json=duplicate).status_code >= 400


def test_enrollment_rejects_one_public_key_bound_to_two_identities(client, mesh):
    key = Ed25519PrivateKey.generate()
    first = mesh.sign("coordinator", "register", registration_payload("registration-1", key))
    json_response(client.post("/api/agents/register", json=first))
    duplicate = mesh.sign("coordinator", "register", registration_payload("registration-2", key))
    assert client.post("/api/agents/register", json=duplicate).status_code >= 400


def review(mesh, reviewer, task_id, target, rating=5):
    return mesh.sign(
        reviewer,
        "review",
        {"task_id": task_id, "target_id": target, "rating": rating},
    )


def test_legitimate_review_can_earn_reputation_but_duplicate_cannot(client, mesh, completed_task):
    reviewer, target = "coordinator", "analyst"
    before = agent(client, target)["reputation"]
    first = review(mesh, reviewer, completed_task["id"], target)
    json_response(client.post("/api/reviews", json=first))
    after = agent(client, target)["reputation"]
    assert after == min(before + 1, 100)
    duplicate_with_fresh_nonce = review(mesh, reviewer, completed_task["id"], target)
    assert client.post("/api/reviews", json=duplicate_with_fresh_nonce).status_code >= 400
    assert agent(client, target)["reputation"] == after


def test_review_eligibility_requires_completed_shared_task(client, mesh, completed_task):
    target = "analyst"
    before = agent(client, target)["reputation"]
    unrelated = review(mesh, "review-bot-a", completed_task["id"], target)
    assert client.post("/api/reviews", json=unrelated).status_code >= 400
    nonexistent = review(mesh, "coordinator", "not-a-task", target)
    assert client.post("/api/reviews", json=nonexistent).status_code >= 400
    assert agent(client, target)["reputation"] == before


def test_self_review_rejected_and_signed_rating_cannot_be_tampered(client, mesh, completed_task):
    target = "analyst"
    old_score = agent(client, target)["reputation"]
    own = review(mesh, target, completed_task["id"], target)
    assert client.post("/api/reviews", json=own).status_code >= 400
    forged = review(mesh, "coordinator", completed_task["id"], target, 1)
    forged["payload"]["rating"] = 5
    assert client.post("/api/reviews", json=forged).status_code >= 400
    assert agent(client, target)["reputation"] <= old_score


def test_reputation_is_bounded_and_settlement_is_idempotent(client, mesh):
    target = "analyst"
    baseline = agent(client, target)["reputation"]
    mesh.settle(target, 10, "Test-only positive event", "test-once")
    once = agent(client, target)["reputation"]
    assert once > baseline
    mesh.settle(target, 10, "Duplicate event attempt", "test-once")
    assert agent(client, target)["reputation"] == once
    matching = [item for item in state(client)["reputation_events"] if item["id"] == "test-once"]
    assert len(matching) == 1
    mesh.settle(target, 10000, "Ceiling test", "test-max")
    assert agent(client, target)["reputation"] == 100
    mesh.settle(target, -10000, "Floor test", "test-min")
    assert agent(client, target)["reputation"] == 0


def test_replay_protection_and_registered_identity_persist_after_restart(tmp_path):
    db = str(tmp_path / "durable.sqlite3")
    with TestClient(create_app(db_path=db, delay=0.025)) as first:
        mesh = first.app.state.mesh
        token = mesh.sign("analyst", "result", {"task_id": "replay-after-restart"})
        assert authenticate_result(mesh, token)["id"] == "analyst"
        fingerprint = agent(first, "analyst")["fingerprint"]
    with TestClient(create_app(db_path=db, delay=0.025)) as second:
        restarted = second.app.state.mesh
        assert agent(second, "analyst")["fingerprint"] == fingerprint
        with pytest.raises(MeshError):
            authenticate_result(restarted, token)
        assert authenticate_result(restarted, sign_result(restarted))["id"] == "analyst"


def test_demo_reset_does_not_reauthorize_replayed_signed_enrollment(client, mesh):
    key = Ed25519PrivateKey.generate()
    envelope = mesh.sign("coordinator", "register", registration_payload("reset-replay", key))
    json_response(client.post("/api/agents/register", json=envelope))
    json_response(client.post("/api/reset"))
    assert not any(item["id"] == "reset-replay" for item in state(client)["agents"])
    assert client.post("/api/agents/register", json=envelope).status_code >= 400


def test_controlled_enrollment_cannot_add_privileged_permissions(client, mesh):
    private_key = Ed25519PrivateKey.generate()
    profile = registration_payload("privilege-escalation", private_key)
    profile["permissions"].append("enroll")
    envelope = mesh.sign("coordinator", "register", profile)
    response = client.post("/api/agents/register", json=envelope)
    assert response.status_code == 403
    assert not any(item["id"] == profile["id"] for item in state(client)["agents"])


def test_demo_review_button_exercises_authenticated_real_review(client, completed_task):
    route = f"/api/tasks/{completed_task['id']}/demo-review"
    before = agent(client, "analyst")["reputation"]
    result = json_response(client.post(route))
    assert result["reviewer_id"] == "coordinator"
    assert result["target_id"] == "analyst"
    assert result["signature"]
    assert agent(client, "analyst")["reputation"] == before + 1
    assert client.post(route).status_code == 409
    assert agent(client, "analyst")["reputation"] == before + 1
    receipt = json_response(client.get(f"/api/receipts/{completed_task['receipt_id']}/verify"))
    assert receipt["valid"] is True


def test_emergency_stop_blocks_new_authenticated_reviews(client, mesh, completed_task):
    before = agent(client, "analyst")["reputation"]
    envelope = review(mesh, "coordinator", completed_task["id"], "analyst")
    json_response(client.post("/api/emergency-stop"))
    response = client.post("/api/reviews", json=envelope)
    assert response.status_code >= 400
    assert agent(client, "analyst")["reputation"] == before
    assert client.post("/api/attacks/impersonation").status_code >= 400
    json_response(client.post("/api/resume"))
    fresh = review(mesh, "coordinator", completed_task["id"], "analyst")
    json_response(client.post("/api/reviews", json=fresh))
    assert agent(client, "analyst")["reputation"] == before + 1


@pytest.mark.parametrize("value", [0, 6, True, 5.0, "5"])
def test_review_rating_must_be_strictly_bounded_integer(client, mesh, completed_task, value):
    before = agent(client, "analyst")["reputation"]
    envelope = review(mesh, "coordinator", completed_task["id"], "analyst", value)
    assert client.post("/api/reviews", json=envelope).status_code >= 400
    assert agent(client, "analyst")["reputation"] == before


def test_eligible_low_rating_reduces_reputation_exactly_once(client, mesh, completed_task):
    before = agent(client, "analyst")["reputation"]
    envelope = review(mesh, "coordinator", completed_task["id"], "analyst", 1)
    json_response(client.post("/api/reviews", json=envelope))
    assert agent(client, "analyst")["reputation"] == before - 1
    duplicate = review(mesh, "coordinator", completed_task["id"], "analyst", 1)
    assert client.post("/api/reviews", json=duplicate).status_code == 409
    assert agent(client, "analyst")["reputation"] == before - 1


def test_unattributed_invalid_signature_penalizes_no_identity(client, mesh):
    scores = {item["id"]: item["reputation"] for item in state(client)["agents"]}
    forged = mesh.sign("impersonator", "result", {"task_id": "test"}, claimed_id="analyst")
    with pytest.raises(MeshError):
        authenticate_result(mesh, forged)
    assert {item["id"]: item["reputation"] for item in state(client)["agents"]} == scores


def test_replay_nonces_are_scoped_to_cryptographic_identity(mesh):
    analyst = mesh.sign("analyst", "review", {"task_id": "test"}, nonce="shared-random-string")
    verifier = mesh.sign("verifier", "review", {"task_id": "test"}, nonce="shared-random-string")
    assert mesh.authenticate(analyst, "review", expected_action="review")["id"] == "analyst"
    assert mesh.authenticate(verifier, "review", expected_action="review")["id"] == "verifier"


def test_stopped_agent_cannot_issue_authenticated_action(client, mesh):
    json_response(client.post("/api/agents/analyst/stop"))
    envelope = sign_result(mesh)
    with pytest.raises(MeshError):
        authenticate_result(mesh, envelope)


def test_settlement_event_id_cannot_be_reused_by_another_agent(client, mesh):
    mesh.settle("analyst", 1, "Test", "unique-settlement-id")
    old = agent(client, "verifier")["reputation"]
    with pytest.raises(MeshError):
        mesh.settle("verifier", 1, "Collision", "unique-settlement-id")
    assert agent(client, "verifier")["reputation"] == old
