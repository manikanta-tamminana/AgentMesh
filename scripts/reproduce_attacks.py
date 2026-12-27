#!/usr/bin/env python3
"""Reproduce AgentMesh's three in-process synthetic attacks via its actual API.

Start the API first, then run from the project root:
    python scripts/reproduce_attacks.py --attack all
    python scripts/reproduce_attacks.py --attack impersonation
    python scripts/reproduce_attacks.py --attack fake-reviews
    python scripts/reproduce_attacks.py --attack bad-work

For a fresh isolated database without a listening TCP server:
    python scripts/reproduce_attacks.py --in-process --attack all

The report contains the actual observed API responses and network state, never
precomputed results. HTTP mode intentionally refuses non-loopback targets.
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ATTACKS = ("impersonation", "fake-reviews", "bad-work")


class NoRedirects(HTTPRedirectHandler):
    """Refuse a local endpoint that tries to redirect us to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirects())


def request(url: str, method: str = "GET", payload=None):
    """Execute one request, raising if the application rejects the API call."""
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=body,
        method=method,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with OPENER.open(req, timeout=30) as response:
            return json.loads(response.read())
    except HTTPError as error:
        raise RuntimeError(
            f"{method} {url}: HTTP {error.code}: {error.read().decode(errors='replace')}"
        ) from error
    except URLError as error:
        raise RuntimeError(
            f"{method} {url}: {error.reason}. Is the local backend running?"
        ) from error


def collect(call, attack_names, mode):
    """Collect actual evidence identically in HTTP or in-process ASGI mode."""
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "attacks": [],
    }
    report["before"] = call("/api/state")
    for name in attack_names:
        result = call(f"/api/attacks/{name}", "POST", {})
        report["attacks"].append({"name": name, "response": result})
    report["after"] = call("/api/state")
    return report


def local_asgi(attack_names):
    """Execute the same actual FastAPI routes through ASGI, not mocked methods."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from fastapi.testclient import TestClient

    from backend.main import create_app

    with TemporaryDirectory(prefix="agentmesh-replay-") as directory:
        app = create_app(db_path=str(Path(directory) / "isolated.sqlite3"), delay=0.025)
        with TestClient(app) as client:

            def call(path, method="GET", payload=None):
                response = client.request(method, path, json=payload)
                if not response.is_success:
                    raise RuntimeError(
                        f"ASGI {method} {path}: HTTP {response.status_code}: {response.text}"
                    )
                return response.json()

            return collect(call, attack_names, "isolated ASGI")


def print_summary(report):
    """Summarize observed attack and reputation evidence with no assumed outcome."""
    print(f"Mode: {report['mode']}")
    for attack in report["attacks"]:
        result = attack["response"]
        print(f"{attack['name']}: {result['status']}")
        print(f"  {result['response']}")
        print(f"  Reputation: {result['before']} -> {result['after']}")
    initial = {item["id"]: item["reputation"] for item in report["before"]["agents"]}
    final = {item["id"]: item["reputation"] for item in report["after"]["agents"]}
    print("Network reputation changes:")
    for agent_id in sorted(initial.keys() & final.keys()):
        if initial[agent_id] != final[agent_id]:
            print(f"  {agent_id}: {initial[agent_id]} -> {final[agent_id]}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--base-url", default="http://127.0.0.1:8000")
    mode.add_argument(
        "--in-process",
        action="store_true",
        help="Use an isolated, temporary database and call real ASGI routes",
    )
    parser.add_argument("--attack", choices=("all", *ATTACKS), default="all")
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print a concise summary rather than full JSON",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional destination for full machine-readable observed evidence",
    )
    args = parser.parse_args(argv)
    attack_names = ATTACKS if args.attack == "all" else (args.attack,)
    try:
        if args.in_process:
            report = local_asgi(attack_names)
        else:
            url = urlparse(args.base_url)
            if (
                url.scheme != "http"
                or url.hostname not in ("127.0.0.1", "::1", "localhost")
                or url.username
                or url.password
                or url.query
                or url.fragment
                or url.path not in ("", "/")
            ):
                parser.error("--base-url must be a plain local loopback HTTP origin")
            root = args.base_url.rstrip("/")

            def call(path, method="GET", payload=None):
                return request(f"{root}{path}", method, payload)

            report = collect(call, attack_names, "local HTTP")
    except (RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    output = json.dumps(report, indent=2, ensure_ascii=False)
    if args.summary:
        print_summary(report)
    else:
        print(output)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
        print(f"Observed evidence written to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
