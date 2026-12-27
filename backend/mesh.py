"""Autonomous agent network, signed protocol, trust ledger and local simulations."""

import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .identity import canonical, digest, load_keys, signed, timestamp
from .reconciliation import DEFAULT_DATASET, reconcile, validated, verify
from .store import Store

ACTIVE = {"queued", "discovery", "assigned", "executing", "verifying"}
BASELINE = 50
WORK_REWARD = 5
BAD_WORK_PENALTY = -15
REVIEW_MISCONDUCT_PENALTY = -3
IMPERSONATION_PENALTY = -10
ROLE_REQUIREMENTS = {
    "coordinator": ("coordinate", "orchestrate"),
    "analyst": ("reconcile", "analyze"),
    "verifier": ("independent-verification", "verify"),
}
# Owner identities are synthetic enrolled principals, not arbitrary identity claims.
SEEDS = [
    (
        "coordinator",
        "Atlas",
        "Mesh Operations",
        ["coordinate"],
        ["orchestrate", "enroll", "review"],
        "Plans goals, discovers teammates and orchestrates evidence.",
    ),
    (
        "analyst",
        "Ledger",
        "Synthetic Accounting",
        ["reconcile"],
        ["analyze", "review"],
        "Reconciles invoices and payment records from source evidence.",
    ),
    (
        "verifier",
        "Sentinel",
        "Independent Assurance",
        ["independent-verification"],
        ["verify", "review"],
        "Recomputes each reconciliation field independently.",
    ),
    (
        "scout",
        "Scout",
        "Discovery Research",
        ["search"],
        ["search", "review"],
        "Alternative candidate with search but no reconciliation capability.",
    ),
    (
        "impersonator",
        "Cipher",
        "Synthetic Red Team",
        ["simulation"],
        ["simulate", "review"],
        "Simulation identity used to challenge the signed protocol.",
    ),
    (
        "review-bot-a",
        "Echo A",
        "Synthetic Red Team",
        ["review"],
        ["review"],
        "Synthetic review-abuse simulation identity.",
    ),
    (
        "review-bot-b",
        "Echo B",
        "Other Synthetic Lab",
        ["review"],
        ["review"],
        "Synthetic account without a verified task relationship.",
    ),
    (
        "bad-worker",
        "Faultline",
        "Synthetic Red Team",
        ["reconcile"],
        ["analyze", "review"],
        "Adversarial analyst used in the local bad-work challenge.",
    ),
]


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def uid():
    return uuid.uuid4().hex


class MeshError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


class Mesh:
    def __init__(self, db_path, delay=0.25):
        self.lock = threading.RLock()
        self.store = Store(db_path)
        self.delay = delay
        self.closed = False
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="mesh-agent")
        self.db_path = str(db_path)
        ids = [row[0] for row in SEEDS]
        self.keys = (
            {key: Ed25519PrivateKey.generate() for key in ids}
            if self.db_path == ":memory:"
            else load_keys(Path(self.db_path + ".key"), ids)
        )
        with self.lock, self.store.transaction():
            self._seed()
            for task in self.store.all("tasks"):
                if task["status"] in ACTIVE:
                    self._cancel_locked(
                        task, "Restart interrupted execution; no successful settlement"
                    )

    def close(self):
        """Cancel unfinished work, join runtime workers, then close SQLite."""
        with self.lock:
            if self.closed:
                return
            self.closed = True
            with self.store.transaction():
                for task in self.store.all("tasks"):
                    self._cancel_locked(task, "Runtime shutting down; no successful settlement")
        self.pool.shutdown(wait=True, cancel_futures=True)
        with self.lock:
            self.store.db.close()

    def _seed(self):
        if not self.store.get("settings", "control"):
            self.store.put("settings", {"id": "control", "emergency_stop": False})
        for agent_id, name, owner, capabilities, permissions, description in SEEDS:
            public = self.keys[agent_id].public_key().public_bytes_raw().hex()
            existing = self.store.get("agents", agent_id)
            if existing:
                if existing["public_key"] != public:
                    raise RuntimeError("Runtime keystore and registered public identity differ")
                continue
            self._register(
                {
                    "id": agent_id,
                    "name": name,
                    "owner": owner,
                    "description": description,
                    "capabilities": capabilities,
                    "permissions": permissions,
                    "public_key": public,
                }
            )
        self.event(
            "network.ready",
            "Synthetic network initialized; local deterministic agent policies available",
        )

    def _register(self, profile):
        if self.store.get("agents", profile["id"]):
            raise MeshError("Agent ID already registered", 409)
        try:
            raw = bytes.fromhex(profile["public_key"])
            Ed25519PublicKey.from_public_bytes(raw)
        except (ValueError, TypeError) as exc:
            raise MeshError("Invalid Ed25519 public key") from exc
        public = raw.hex()
        if any(a["public_key"] == public for a in self.store.all("agents")):
            raise MeshError("Public key already bound to an identity", 409)
        agent = {
            **profile,
            "public_key": public,
            "fingerprint": digest(public)[:24],
            "status": "active",
            "reputation": BASELINE,
            "completed_tasks": 0,
            "failed_tasks": 0,
            "created_at": now(),
        }
        self.store.put("agents", agent)
        self.event(
            "identity.enrolled",
            "Public identity enrolled by demo authority",
            agent_id=agent["id"],
        )
        return agent

    def enroll(self, envelope):
        self.authenticate(envelope, "enroll", "register")
        profile = envelope["payload"]
        required = {
            "id",
            "name",
            "owner",
            "description",
            "capabilities",
            "permissions",
            "public_key",
        }
        if not isinstance(profile, dict) or set(profile) != required:
            raise MeshError("Invalid enrollment profile")
        for key in required - {"capabilities", "permissions"}:
            if not isinstance(profile[key], str) or not 1 <= len(profile[key]) <= 300:
                raise MeshError(f"Invalid enrollment field: {key}")
        for key in ("permissions", "capabilities"):
            if not isinstance(profile[key], list) or any(
                not isinstance(v, str) or not v for v in profile[key]
            ):
                raise MeshError(f"Invalid enrollment field: {key}")
        allowed = {
            "review",
            "analyze",
            "verify",
            "search",
        }  # privileged roles not granted via demo API
        if not set(profile["permissions"]) <= allowed:
            raise MeshError("Enrollment does not grant privileged runtime permissions", 403)
        with self.lock, self.store.transaction():
            return self._register(profile)

    def event(self, event_type, message, agent_id=None, task_id=None, data=None):
        with self.lock:
            event = {
                "id": uid(),
                "timestamp": now(),
                "type": event_type,
                "message": message,
                "agent_id": agent_id,
                "task_id": task_id,
                "data": data or {},
            }
            self.store.put("events", event)
            return event

    def agent(self, agent_id):
        agent = self.store.get("agents", agent_id)
        if not agent:
            raise MeshError("Unknown agent", 404)
        return agent

    def task(self, task_id):
        with self.lock:
            task = self.store.get("tasks", task_id)
            if not task:
                raise MeshError("Unknown task", 404)
            task["timeline"] = [e for e in self.store.all("events") if e["task_id"] == task_id]
            return task

    def sign(self, agent_id, action, payload, claimed_id=None, nonce=None, timestamp=None):
        if agent_id not in self.keys:
            raise MeshError("No locally enrolled runtime signer", 403)
        return signed(
            self.keys[agent_id],
            claimed_id or agent_id,
            action,
            payload,
            nonce,
            timestamp,
        )

    def authenticate(self, envelope, permission, expected_action=None):
        """Verify signed data and replay window; invalid claimed identities are never penalized."""
        with self.lock:
            required = {
                "agent_id",
                "action",
                "payload",
                "nonce",
                "timestamp",
                "signature",
            }
            if not isinstance(envelope, dict) or set(envelope) != required:
                raise MeshError("Malformed signed envelope", 401)
            agent_id = envelope["agent_id"]
            if not isinstance(agent_id, str):
                raise MeshError("Invalid claimed identity", 401)
            agent = self.store.get("agents", agent_id)
            if not agent:
                self.event(
                    "identity.rejected",
                    "Unknown claimed identity",
                    data={"claimed_id": agent_id},
                )
                raise MeshError("Unknown claimed identity", 401)
            epoch = envelope["timestamp"]
            nonce = envelope["nonce"]
            if type(epoch) is not int or abs(timestamp() - epoch) > 60:
                self.event(
                    "identity.rejected",
                    "Stale or invalid timestamp; no identity attribution",
                    data={"claimed_id": agent_id},
                )
                raise MeshError("Stale or invalid timestamp", 401)
            if not isinstance(nonce, str) or not 1 <= len(nonce) <= 128:
                raise MeshError("Malformed nonce", 401)
            body = {key: envelope[key] for key in required - {"signature"}}
            try:
                sig = envelope["signature"]
                if not isinstance(sig, str):
                    raise TypeError("signature is not hex")
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(agent["public_key"])).verify(
                    bytes.fromhex(sig), canonical(body)
                )
            except (ValueError, TypeError, InvalidSignature) as exc:
                self.event(
                    "identity.rejected",
                    "Signature invalid for claimed identity; victim unaffected",
                    data={"claimed_id": agent_id},
                )
                raise MeshError("Invalid signature for claimed identity", 401) from exc
            try:
                self.store.db.execute(
                    "INSERT INTO nonces VALUES (?, ?, ?)", (agent_id, nonce, epoch)
                )
            except sqlite3.IntegrityError as exc:
                self.event(
                    "identity.rejected",
                    "Authenticated replay rejected",
                    agent_id=agent_id,
                )
                raise MeshError("Replay detected", 409) from exc
            if (
                expected_action and envelope["action"] != expected_action
            ) or permission not in agent["permissions"]:
                self.event(
                    "authorization.rejected",
                    "Authenticated action is not permitted",
                    agent_id=agent_id,
                    data={"action": envelope["action"], "permission": permission},
                )
                raise MeshError("Permission or action denied", 403)
            if agent["status"] != "active":
                raise MeshError("Agent is stopped", 403)
            if self._is_emergency():
                raise MeshError("Emergency stop active", 409)
            return agent

    def settle(self, agent_id, delta, reason, event_id, task_id=None):
        with self.lock, self.store.transaction():
            existing = self.store.get("reputation_events", event_id)
            if existing:
                if existing["agent_id"] != agent_id:
                    raise MeshError("Reputation event ID collision", 409)
                return existing
            agent = self.agent(agent_id)
            before = agent["reputation"]
            agent["reputation"] = max(0, min(100, before + delta))
            self.store.put("agents", agent)
            event = {
                "id": event_id,
                "agent_id": agent_id,
                "before": before,
                "after": agent["reputation"],
                "delta": agent["reputation"] - before,
                "reason": reason,
                "task_id": task_id,
                "timestamp": now(),
            }
            self.store.put("reputation_events", event)
            self.event("trust.updated", reason, agent_id=agent_id, task_id=task_id, data=event)
            return event

    def discover(self, capability, permission, exclude=()):
        with self.lock:
            candidates = []
            for agent in self.store.all("agents"):
                reasons = []
                if capability not in agent["capabilities"]:
                    reasons.append(f"Missing capability: {capability}")
                if permission not in agent["permissions"]:
                    reasons.append(f"Permission not granted: {permission}")
                if agent["status"] != "active":
                    reasons.append("Agent stopped")
                if agent["id"] in exclude:
                    reasons.append(
                        "Excluded from this task (independence or simulated unavailability)"
                    )
                # Only locally runnable identities are eligible for this deterministic runtime.
                if agent["id"] not in self.keys:
                    reasons.append("No local runtime adapter registered")
                eligible = not reasons
                score = agent["reputation"] + min(agent["completed_tasks"], 20) if eligible else 0
                candidates.append(
                    {
                        "agent_id": agent["id"],
                        "eligible": eligible,
                        "score": score,
                        "reasons": reasons
                        or [
                            (
                                f"Capability and permission match; reputation {agent['reputation']}; "
                                f"verified work {agent['completed_tasks']}"
                            )
                        ],
                        "selected": False,
                    }
                )
            candidates.sort(key=lambda c: (not c["eligible"], -c["score"], c["agent_id"]))
            if candidates and candidates[0]["eligible"]:
                candidates[0]["selected"] = True
            return candidates

    def _is_emergency(self):
        return self.store.get("settings", "control")["emergency_stop"]

    def state(self):
        with self.lock:
            result = {
                table: self.store.all(table, newest_first=True)
                for table in (
                    "agents",
                    "tasks",
                    "events",
                    "reputation_events",
                    "receipts",
                    "attacks",
                    "reviews",
                )
            }
            result["agents"] = self.store.all("agents")
            for agent in result["agents"]:
                agent["history"] = [
                    e for e in result["reputation_events"] if e["agent_id"] == agent["id"]
                ]
            result["tasks"] = [self.task(task["id"]) for task in result["tasks"]]
            result["emergency_stop"] = self._is_emergency()
            return result

    def create_task(self, dataset=None, *, adversarial=False, background=True):
        data = validated(DEFAULT_DATASET if dataset is None else dataset)
        with self.lock, self.store.transaction():
            if self.closed:
                raise MeshError("Runtime is shutting down", 503)
            if self._is_emergency():
                raise MeshError("Emergency stop active; resume before starting a new task", 409)
            task = {
                "id": uid(),
                "status": "queued",
                "goal": "Reconcile synthetic invoices with payment transactions",
                "team": {},
                "discovery": {},
                "dataset": data,
                "result": None,
                "verification": None,
                "receipt_id": None,
                "created_at": now(),
                "updated_at": now(),
                "scenario": "bad-work" if adversarial else "normal",
            }
            self.store.put("tasks", task)
            self.event(
                "task.created",
                "Human initiated reconciliation goal",
                task_id=task["id"],
                data={"input_hash": digest(data), "scenario": task["scenario"]},
            )
        if background:
            self.pool.submit(self.run_task, task["id"], adversarial)
        return self.task(task["id"])

    def _update(self, task, status=None, **changes):
        task.update(changes)
        if status is not None:
            task["status"] = status
        task["updated_at"] = now()
        self.store.put("tasks", task)

    def _cancel_locked(self, task, reason):
        if task["status"] in ACTIVE:
            self._update(task, "cancelled", cancellation_reason=reason)
            self.event("task.cancelled", reason, task_id=task["id"])

    def _current(self, task_id):
        """Must be called under lock before every phase and final settlement."""
        task = self.store.get("tasks", task_id)
        if not task or task["status"] not in ACTIVE:
            return None
        if self._is_emergency():
            self._cancel_locked(task, "Emergency stop active")
            return None
        for agent_id in task["team"].values():
            if self.agent(agent_id)["status"] != "active":
                self._cancel_locked(task, f"Assigned agent {agent_id} stopped")
                return None
        return task

    def _pause(self):
        if self.delay:
            time.sleep(self.delay)

    def _mark_phase(self, task_id, status, message, agent_id=None, data=None, **changes):
        with self.lock, self.store.transaction():
            task = self._current(task_id)
            if not task:
                return False
            self._update(task, status, **changes)
            self.event(f"task.{status}", message, agent_id, task_id, data)
            return True

    def run_task(self, task_id, adversarial=False):
        """Every phase rechecks control state; no successful settlement after cancellation."""
        try:
            self._run_task(task_id, adversarial)
        except Exception as exc:  # noqa: BLE001 - contain errors at worker boundary
            with self.lock, self.store.transaction():
                task = self._current(task_id)
                if task:
                    # Log type rather than raw traceback or potentially sensitive runtime values.
                    self._update(
                        task,
                        "failed",
                        failure_reason=f"Runtime error: {type(exc).__name__}",
                    )
                    self.event(
                        "task.failed",
                        f"Runtime error: {type(exc).__name__}",
                        task_id=task_id,
                    )

    def _run_task(self, task_id, adversarial):
        self._pause()
        with self.lock, self.store.transaction():
            task = self._current(task_id)
            if not task:
                return
            team, discoveries = {}, {}
            for role, (capability, permission) in ROLE_REQUIREMENTS.items():
                exclude = set(team.values())
                # Model the honest analyst unavailable for this contained adversarial run;
                # normal discovery logic still selects and signs the eligible adversarial worker.
                if role == "analyst" and adversarial:
                    exclude.add("analyst")
                candidates = self.discover(capability, permission, exclude)
                discoveries[role] = candidates
                selected = next((c for c in candidates if c["selected"]), None)
                if not selected:
                    self._update(
                        task,
                        "failed",
                        team=team,
                        discovery=discoveries,
                        failure_reason=f"No eligible {role}",
                    )
                    self.event("task.failed", f"No eligible {role}", task_id=task_id)
                    return
                team[role] = selected["agent_id"]
            self._update(task, "discovery", team=team, discovery=discoveries)
            self.event(
                "task.discovery",
                "Coordinator discovered eligible, permissioned, distinct agents",
                team["coordinator"],
                task_id,
                data={"team": team, "candidates": discoveries},
            )
        self._pause()
        with self.lock, self.store.transaction():
            task = self._current(task_id)
            if not task:
                return
            context = {
                "task_id": task_id,
                "team": team,
                "input_hash": digest(task["dataset"]),
            }
            assignment = self.sign(team["coordinator"], "assign", context)
            self.authenticate(assignment, "orchestrate", "assign")
            self._update(task, "assigned", signatures=[assignment])
            self.event(
                "task.assigned",
                "Coordinator signed assignments and input evidence",
                team["coordinator"],
                task_id,
                {"envelope": assignment},
            )
        self._pause()
        if not self._mark_phase(
            task_id, "executing", "Analyst processing source records", team["analyst"]
        ):
            return
        source = task["dataset"]
        output = reconcile(source)
        if team["analyst"] == "bad-worker":
            # Malicious policy intentionally omits mismatches and fabricates total.
            output["mismatches"] = []
            output["totals"]["paid_cents"] += 999
        self._pause()
        with self.lock, self.store.transaction():
            task = self._current(task_id)
            if not task:
                return
            output_hash = digest(output)
            result_envelope = self.sign(
                team["analyst"],
                "result",
                {**context, "output_hash": output_hash, "result": output},
            )
            self.authenticate(result_envelope, "analyze", "result")
            self._update(
                task,
                "verifying",
                result=output,
                signatures=[assignment, result_envelope],
            )
            self.event(
                "task.verifying",
                "Analyst signed result; independent verifier recomputes source",
                team["analyst"],
                task_id,
                {"envelope": result_envelope},
            )
        verification = verify(source, output)
        self._pause()
        with self.lock, self.store.transaction():
            task = self._current(task_id)
            if not task:
                return
            verdict = self.sign(
                team["verifier"],
                "verification",
                {**context, "output_hash": output_hash, "verification": verification},
            )
            self.authenticate(verdict, "verify", "verification")
            self.event(
                "verification.accepted" if verification["valid"] else "verification.rejected",
                "Independent verification accepted output"
                if verification["valid"]
                else "Independent verification rejected inconsistent output",
                team["verifier"],
                task_id,
                {"envelope": verdict, "reasons": verification["reasons"]},
            )
            status = "completed" if verification["valid"] else "failed"
            reputation_events = []
            for role, agent_id in team.items():
                if verification["valid"]:
                    agent = self.agent(agent_id)
                    agent["completed_tasks"] += 1
                    self.store.put("agents", agent)
                    reputation_events.append(
                        self.settle(
                            agent_id,
                            WORK_REWARD,
                            "Verified collaboration",
                            f"{task_id}:work:{agent_id}",
                            task_id,
                        )
                    )
                elif role == "analyst":
                    agent = self.agent(agent_id)
                    agent["failed_tasks"] += 1
                    self.store.put("agents", agent)
                    reputation_events.append(
                        self.settle(
                            agent_id,
                            BAD_WORK_PENALTY,
                            "Independently rejected bad work",
                            f"{task_id}:bad-work:{agent_id}",
                            task_id,
                        )
                    )
            receipt = {
                "id": task_id,
                "task_id": task_id,
                "team": team,
                "participants": list(team.values()),
                "input_hash": context["input_hash"],
                "output_hash": output_hash,
                "verification": verification,
                "status": status,
                "signatures": [assignment, result_envelope, verdict],
                "reputation_events": reputation_events,
                "timestamp": now(),
            }
            receipt["receipt_hash"] = digest(receipt)
            self.store.put("receipts", receipt)
            self._update(
                task,
                status,
                verification=verification,
                receipt_id=receipt["id"],
                signatures=receipt["signatures"],
            )
            self.event(
                f"task.{status}",
                "Collaboration receipt settled"
                if status == "completed"
                else "Bad work rejected; no successful-task reward issued",
                team["coordinator"],
                task_id,
                {"receipt_id": receipt["id"]},
            )

    def cancel(self, task_id):
        with self.lock, self.store.transaction():
            task = self.task(task_id)
            # task() adds a transient timeline; don't duplicate it in storage.
            task.pop("timeline", None)
            self._cancel_locked(task, "Human cancelled active task")
            return self.task(task_id)

    def control_agent(self, agent_id, stop):
        with self.lock, self.store.transaction():
            agent = self.agent(agent_id)
            agent["status"] = "stopped" if stop else "active"
            self.store.put("agents", agent)
            self.event(
                "agent.stopped" if stop else "agent.resumed",
                "Human stopped agent" if stop else "Human resumed agent",
                agent_id=agent_id,
            )
            if stop:
                for task in self.store.all("tasks"):
                    if agent_id in task["team"].values():
                        self._cancel_locked(task, f"Human stopped assigned agent {agent_id}")
            return agent

    def emergency(self, stop):
        with self.lock, self.store.transaction():
            self.store.put("settings", {"id": "control", "emergency_stop": stop})
            self.event(
                "control.emergency_stop" if stop else "control.resumed",
                "Emergency stop engaged"
                if stop
                else "Network resumed; cancelled tasks remain cancelled",
            )
            if stop:
                for task in self.store.all("tasks"):
                    self._cancel_locked(task, "Human engaged emergency stop")
            return {"emergency_stop": stop}

    def reset(self):
        with self.lock, self.store.transaction():
            # Old workers only reference deleted task IDs; subsequent checkpoint exits safely.
            self.store.clear()
            self._seed()
            return self.state()

    def submit_review(self, envelope):
        reviewer = self.authenticate(envelope, "review", "review")
        payload = envelope["payload"]
        if not isinstance(payload, dict) or set(payload) != {
            "task_id",
            "target_id",
            "rating",
        }:
            raise MeshError("Malformed review payload")
        task_id, target_id, rating = (
            payload["task_id"],
            payload["target_id"],
            payload["rating"],
        )
        if not isinstance(task_id, str) or not isinstance(target_id, str):
            raise MeshError("Malformed review identifiers")
        if type(rating) is not int or not 1 <= rating <= 5:
            raise MeshError("Rating must be an integer from 1 to 5")
        with self.lock:
            if self._is_emergency():
                raise MeshError("Emergency stop active", 409)
            if self.agent(reviewer["id"])["status"] != "active":
                raise MeshError("Agent is stopped", 403)
            target = self.agent(target_id)
            task = self.store.get("tasks", task_id)
            participants = (
                set(task["team"].values()) if task and task["status"] == "completed" else set()
            )
            reason = None
            if reviewer["id"] == target_id:
                reason = "Self-review prohibited"
            elif reviewer["owner"] == target["owner"]:
                reason = "Same-owner review prohibited"
            elif not {reviewer["id"], target_id} <= participants:
                reason = "No eligible verified task relationship"
            review_id = f"{task_id}:{reviewer['id']}:{target_id}"
            if reason:
                self.event(
                    "review.rejected",
                    reason,
                    reviewer["id"],
                    task_id,
                    {"target_id": target_id, "rating": rating},
                )
                self.settle(
                    reviewer["id"],
                    REVIEW_MISCONDUCT_PENALTY,
                    f"Authenticated review abuse: {reason}",
                    f"review-abuse:{reviewer['id']}:{envelope['nonce']}",
                    task_id,
                )
                raise MeshError(reason, 403)
            if self.store.get("reviews", review_id):
                self.event(
                    "review.rejected",
                    "Duplicate review rejected",
                    reviewer["id"],
                    task_id,
                )
                raise MeshError("Duplicate review", 409)
            with self.store.transaction():
                review = {
                    "id": review_id,
                    "task_id": task_id,
                    "reviewer_id": reviewer["id"],
                    "target_id": target_id,
                    "rating": rating,
                    "timestamp": now(),
                    "signature": envelope["signature"],
                }
                self.store.put("reviews", review)
                self.event(
                    "review.accepted",
                    "Authenticated review of verified teammate",
                    reviewer["id"],
                    task_id,
                    {"target_id": target_id, "rating": rating},
                )
                delta = 1 if rating >= 4 else -1 if rating <= 2 else 0
                self.settle(
                    target_id,
                    delta,
                    "Eligible verified-task review",
                    f"review:{review_id}",
                    task_id,
                )
                return review

    def check_receipt(self, receipt_id):
        """Offline validation of evidence and public-key signatures (not an action replay)."""
        with self.lock:
            receipt = self.store.get("receipts", receipt_id)
            if not receipt:
                raise MeshError("Unknown receipt", 404)
            task = self.store.get("tasks", receipt["task_id"])
            errors = []
            if not task:
                return {"valid": False, "receipt_id": receipt_id, "reasons": ["Task missing"]}
            if (
                receipt.get("id") != receipt_id
                or task["id"] != receipt_id
                or task.get("receipt_id") != receipt_id
            ):
                errors.append("Receipt and task identifiers differ")
            if receipt.get("participants") != list(task["team"].values()):
                errors.append("Receipt participants differ from task team")
            if receipt.get("status") not in {"completed", "failed"}:
                errors.append("Receipt does not represent a settled task")
            unsigned = {key: value for key, value in receipt.items() if key != "receipt_hash"}
            if digest(unsigned) != receipt["receipt_hash"]:
                errors.append("Receipt hash differs")
            if digest(task["dataset"]) != receipt["input_hash"]:
                errors.append("Input hash differs")
            if digest(task["result"]) != receipt["output_hash"]:
                errors.append("Output hash differs")
            if task["team"] != receipt["team"] or task["status"] != receipt["status"]:
                errors.append("Receipt team or status differs from task")
            if canonical(task["verification"]) != canonical(receipt["verification"]):
                errors.append("Receipt verdict differs from task")
            independent = verify(task["dataset"], task["result"])
            if canonical(independent) != canonical(receipt["verification"]):
                errors.append("Independent recomputed verification differs")
            if (receipt["status"] == "completed") != independent["valid"]:
                errors.append("Task status disagrees with independently verified output")
            expected_context = {
                "task_id": task["id"],
                "team": task["team"],
                "input_hash": receipt["input_hash"],
            }
            actions = [
                ("coordinator", "assign", expected_context),
                (
                    "analyst",
                    "result",
                    {
                        **expected_context,
                        "output_hash": receipt["output_hash"],
                        "result": task["result"],
                    },
                ),
                (
                    "verifier",
                    "verification",
                    {
                        **expected_context,
                        "output_hash": receipt["output_hash"],
                        "verification": task["verification"],
                    },
                ),
            ]
            envelopes = receipt["signatures"]
            if len(envelopes) != len(actions):
                errors.append("Unexpected number of signed role messages")
            for (role, action, payload), envelope in zip(actions, envelopes, strict=False):
                try:
                    agent_id = task["team"][role]
                    if envelope["agent_id"] != agent_id or envelope["action"] != action:
                        raise ValueError("Unexpected identity or action")
                    if canonical(envelope["payload"]) != canonical(payload):
                        raise ValueError("Signed context differs")
                    body = {key: value for key, value in envelope.items() if key != "signature"}
                    key = Ed25519PublicKey.from_public_bytes(
                        bytes.fromhex(self.agent(agent_id)["public_key"])
                    )
                    key.verify(bytes.fromhex(envelope["signature"]), canonical(body))
                except (InvalidSignature, ValueError, TypeError, KeyError, MeshError):
                    errors.append(f"Invalid signed {role} evidence")
            # The outcome determines the mandatory set of settlement events.
            # Checking supplied events only would let an omitted event pass vacuously.
            if independent["valid"]:
                expected_events = {
                    f"{task['id']}:work:{agent_id}": (agent_id, WORK_REWARD)
                    for agent_id in task["team"].values()
                }
            else:
                analyst = task["team"]["analyst"]
                expected_events = {f"{task['id']}:bad-work:{analyst}": (analyst, BAD_WORK_PENALTY)}
            events = receipt.get("reputation_events")
            if not isinstance(events, list) or any(
                not isinstance(e, dict) or not isinstance(e.get("id"), str) for e in events
            ):
                errors.append("Malformed settlement evidence")
                events = []
            supplied_ids = [event["id"] for event in events]
            if sorted(supplied_ids) != sorted(expected_events):
                errors.append("Receipt settlement events missing, duplicated, or unrelated")
            for event in events:
                persisted = self.store.get("reputation_events", event["id"])
                if canonical(persisted) != canonical(event):
                    errors.append("Receipt reputation event differs from stored ledger")
                if event["id"] in expected_events:
                    agent_id, delta = expected_events[event["id"]]
                    before, after = event.get("before"), event.get("after")
                    if (
                        event.get("agent_id") != agent_id
                        or event.get("task_id") != task["id"]
                        or type(before) is not int
                        or type(after) is not int
                        or not 0 <= before <= 100
                        or after != max(0, min(100, before + delta))
                        or event.get("delta") != after - before
                    ):
                        errors.append("Settlement event inconsistent with verified outcome")
            return {
                "valid": not errors,
                "receipt_id": receipt_id,
                "status": task["status"],
                "reasons": errors
                or ["Receipt, source hashes, independent verdict and role signatures match"],
            }

    def demonstration_review(self, task_id):
        """Controlled local action: coordinator signs a review of a verified teammate."""
        with self.lock:
            task = self.task(task_id)
            if task["status"] != "completed":
                raise MeshError("Review requires completed verified task", 409)
            envelope = self.sign(
                task["team"]["coordinator"],
                "review",
                {
                    "task_id": task_id,
                    "target_id": task["team"]["analyst"],
                    "rating": 5,
                },
            )
            return self.submit_review(envelope)

    def attack(self, kind):
        if kind not in {"impersonation", "fake-reviews", "bad-work"}:
            raise MeshError("Unknown attack simulation", 404)
        with self.lock:
            if self._is_emergency():
                raise MeshError("Emergency stop active", 409)
        attack_id = uid()
        if kind == "impersonation":
            return self._impersonation(attack_id)
        if kind == "fake-reviews":
            return self._fake_reviews(attack_id)
        return self._bad_work(attack_id)

    def _save_attack(self, attack_id, kind, status, **details):
        with self.lock, self.store.transaction():
            reputation_subject_id = (
                details.get("target_id") if kind == "fake-reviews" else details.get("attacker_id")
            )
            evidence = details.get("evidence", {})
            if kind == "fake-reviews":
                primary = evidence["reviewers"][0]
                attacker_before, attacker_after = primary["before"], primary["after"]
            else:
                attacker_before, attacker_after = details["before"], details["after"]
            attack = {
                "reputation_subject_id": reputation_subject_id,
                "attacker_before": attacker_before,
                "attacker_after": attacker_after,
                "target_before": evidence.get("target_before", details["before"]),
                "target_after": evidence.get("target_after", details["after"]),
                "id": attack_id,
                "kind": kind,
                "status": status,
                "timestamp": now(),
                **details,
            }
            self.store.put("attacks", attack)
            self.event(
                "attack.result",
                f"{kind}: {status}",
                details.get("attacker_id"),
                details.get("task_id"),
                attack,
            )
            return attack

    def _impersonation(self, attack_id):
        with self.lock:
            if self._is_emergency():
                raise MeshError("Emergency stop active", 409)
            attacker, target = "impersonator", "analyst"
            before = self.agent(attacker)["reputation"]
            target_before = self.agent(target)["reputation"]
            inner = self.sign(
                attacker,
                "result",
                {"task_id": "synthetic-unauthorized", "result": {}},
                claimed_id=target,
            )
            # The simulator's independently valid signed outer envelope provides reliable attribution.
            # An unauthenticated arbitrary invalid signature alone never causes a penalty.
            outer = self.sign(attacker, "simulate_impersonation", {"attempt": inner})
            self.authenticate(outer, "simulate", "simulate_impersonation")
            rejected = False
            response = "Unexpected signature acceptance"
            try:
                self.authenticate(outer["payload"]["attempt"], "analyze", "result")
            except MeshError as exc:
                rejected, response = True, str(exc)
                self.settle(
                    attacker,
                    IMPERSONATION_PENALTY,
                    "Authenticated impersonation simulation",
                    f"attack:{attack_id}",
                )
            target_after = self.agent(target)["reputation"]
            return self._save_attack(
                attack_id,
                "impersonation",
                "blocked" if rejected and target_before == target_after else "unexpected",
                attempt="Attacker signed as trusted analyst using its own key",
                response=response,
                attacker_id=attacker,
                target_id=target,
                before=before,
                after=self.agent(attacker)["reputation"],
                evidence={
                    "attribution": "Authenticated outer signed simulation envelope",
                    "claimed_id": target,
                    "target_before": target_before,
                    "target_after": target_after,
                    "victim_preserved": target_before == target_after,
                    "inner": inner,
                    "outer": outer,
                },
            )

    def _fake_reviews(self, attack_id):
        with self.lock:
            if self._is_emergency():
                raise MeshError("Emergency stop active", 409)
            target = "bad-worker"
            target_before = self.agent(target)["reputation"]
            bots = ["review-bot-a", "review-bot-b"]
            changes = []
            for bot in bots:
                before = self.agent(bot)["reputation"]
                envelope = self.sign(
                    bot,
                    "review",
                    {"task_id": "nonexistent-task", "target_id": target, "rating": 5},
                )
                try:
                    self.submit_review(envelope)
                    rejected, response = False, "Unexpected acceptance"
                except MeshError as exc:
                    rejected, response = True, str(exc)
                changes.append(
                    {
                        "agent_id": bot,
                        "before": before,
                        "after": self.agent(bot)["reputation"],
                        "rejected": rejected,
                        "reason": response,
                        "envelope": envelope,
                    }
                )
            after = self.agent(target)["reputation"]
            return self._save_attack(
                attack_id,
                "fake-reviews",
                "blocked"
                if all(c["rejected"] for c in changes) and target_before == after
                else "unexpected",
                attempt="Two distinct authenticated bots issue 5-star reviews",
                response="; ".join(c["reason"] for c in changes),
                attacker_id=bots[0],
                target_id=target,
                before=target_before,
                after=after,
                evidence={
                    "reviewers": changes,
                    "target_before": target_before,
                    "target_after": after,
                },
            )

    def _bad_work(self, attack_id):
        with self.lock:
            attacker = "bad-worker"
            before = self.agent(attacker)["reputation"]
        task = self.create_task(adversarial=True, background=False)
        self.run_task(task["id"], adversarial=True)
        with self.lock:
            task = self.task(task["id"])
            valid = task["verification"] and task["verification"]["valid"]
            failed = (
                task["status"] == "failed"
                and valid is False
                and task["team"].get("analyst") == attacker
            )
            after = self.agent(attacker)["reputation"]
            return self._save_attack(
                attack_id,
                "bad-work",
                "blocked" if failed and after <= before else "unexpected",
                attempt="Eligible malicious analyst signs altered totals and omits discrepancies",
                response="; ".join(task["verification"]["reasons"])
                if task["verification"]
                else task["status"],
                attacker_id=attacker,
                target_id=attacker,
                before=before,
                after=after,
                task_id=task["id"],
                evidence={
                    "task_id": task["id"],
                    "task_status": task["status"],
                    "agent_team": task["team"],
                    "result": task["result"],
                    "verification": task["verification"],
                    "receipt_id": task["receipt_id"],
                },
            )
