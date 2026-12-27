"""Attack lab tests exercise live API handlers, not mocked screenshots."""

import pytest
from conftest import agent, json_response, state
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from backend.identity import canonical


def attack(client, kind):
    before = state(client)
    response = json_response(client.post(f"/api/attacks/{kind}", json={}))
    after = state(client)
    assert response["id"] in {item["id"] for item in after["attacks"]}
    assert response["evidence"], response
    assert response["status"] == "blocked", response
    return response, before, after


def scores(snapshot):
    return {item["id"]: item["reputation"] for item in snapshot["agents"]}


def test_impersonation_preserves_victim_and_records_actor_impact(client):
    response, before, after = attack(client, "impersonation")
    victim = response["target_id"]
    malicious = response["attacker_id"]
    assert victim != malicious
    assert scores(before)[victim] == scores(after)[victim]
    assert scores(after)[malicious] == scores(before)[malicious] - 10
    assert scores(after)[malicious] == response["after"]
    assert scores(before)[malicious] == response["before"]
    assert len(after["events"]) > len(before["events"])
    registered_keys = {item["id"]: item["public_key"] for item in before["agents"]}
    attacker_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(registered_keys[malicious]))
    victim_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(registered_keys[victim]))
    inner = response["evidence"]["inner"]
    outer = response["evidence"]["outer"]
    assert inner["agent_id"] == victim
    assert outer["agent_id"] == malicious
    assert outer["payload"]["attempt"] == inner
    outer_body = {key: value for key, value in outer.items() if key != "signature"}
    attacker_key.verify(bytes.fromhex(outer["signature"]), canonical(outer_body))
    inner_body = {key: value for key, value in inner.items() if key != "signature"}
    attacker_key.verify(bytes.fromhex(inner["signature"]), canonical(inner_body))
    with pytest.raises(InvalidSignature):
        victim_key.verify(bytes.fromhex(inner["signature"]), canonical(inner_body))


def test_fake_review_attack_does_not_inflate_target(client):
    response, before, after = attack(client, "fake-reviews")
    target = response["target_id"]
    assert scores(before)[target] == scores(after)[target]
    assert response["before"] == response["after"]
    for bot in ("review-bot-a", "review-bot-b"):
        assert scores(after)[bot] == scores(before)[bot] - 3
    assert len(after["events"]) > len(before["events"])
    reviewers = response["evidence"]["reviewers"]
    assert len(reviewers) == 2
    assert all(item["rejected"] for item in reviewers)
    assert any("Same-owner" in item["reason"] for item in reviewers)
    assert any("No eligible" in item["reason"] for item in reviewers)


def test_bad_work_is_verified_and_rejected_without_success_reward(client):
    response, before, after = attack(client, "bad-work")
    worker = response["attacker_id"]
    assert worker == "bad-worker"
    assert scores(after)[worker] == scores(before)[worker] - 15
    assert response["before"] == scores(before)[worker]
    assert response["after"] == scores(after)[worker]
    counter = agent(client, worker)["failed_tasks"]
    assert counter >= 1
    failed = [t for t in after["tasks"] if t["status"] == "failed" and worker in t["team"].values()]
    assert failed, after["tasks"]
    for task in failed:
        assert task["verification"]["valid"] is False
        # A receipt authenticates the failed outcome, never turns bad work into success.
        receipt_check = json_response(client.get(f"/api/receipts/{task['receipt_id']}/verify"))
        assert receipt_check["valid"] is True
        assert receipt_check["status"] == "failed"
        assert not any(
            event["task_id"] == task["id"]
            and event["agent_id"] == worker
            and event["after"] > event["before"]
            for event in after["reputation_events"]
        )


def test_all_attacks_remain_separate_and_reproducible(client):
    ids = set()
    for kind in ("impersonation", "fake-reviews", "bad-work"):
        response, _, _ = attack(client, kind)
        ids.add(response["id"])
    assert len(ids) == 3
    assert len(state(client)["attacks"]) == 3
