"""Demo protocol: canonical UTF-8 JSON, Ed25519, signed context and nonce."""

import hashlib
import json
import os
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def timestamp():
    return int(time.time())


def load_keys(path: Path, ids: list[str]) -> dict[str, Ed25519PrivateKey]:
    """Create runtime test identities, preserving private enrollment keys across restart."""
    if path.exists():
        keys = json.loads(path.read_text())
        if set(keys) != set(ids):
            raise RuntimeError("Seed identity keystore differs from configuration")
        return {
            key: Ed25519PrivateKey.from_private_bytes(bytes.fromhex(value))
            for key, value in keys.items()
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = {key: Ed25519PrivateKey.generate() for key in ids}
    # Exclusive creation and owner-only access; never expose through REST.
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        json.dump({key: value.private_bytes_raw().hex() for key, value in keys.items()}, file)
    return keys


def signed(key, agent_id, action, payload, nonce=None, timestamp_value=None):
    body = {
        "agent_id": agent_id,
        "action": action,
        "payload": payload,
        "nonce": nonce or uuid.uuid4().hex,
        "timestamp": timestamp() if timestamp_value is None else timestamp_value,
    }
    return {**body, "signature": key.sign(canonical(body)).hex()}
