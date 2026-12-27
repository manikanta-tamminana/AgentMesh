"""Integer-cent reconciliation and independent, complete evidence validation."""

from collections import Counter, defaultdict
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .identity import canonical


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    amount_cents: int = Field(strict=True, ge=0, le=100_000_000)


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    invoice_id: str = Field(min_length=1, max_length=100)
    amount_cents: int = Field(strict=True, ge=0, le=100_000_000)


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoices: list[Invoice] = Field(min_length=1, max_length=1000)
    transactions: list[Transaction] = Field(max_length=1000)


DEFAULT_DATASET = {
    "invoices": [
        {"id": "INV-1001", "amount_cents": 12000},
        {"id": "INV-1002", "amount_cents": 9500},
        {"id": "INV-1003", "amount_cents": 6000},
        {"id": "INV-1004", "amount_cents": 4000},
    ],
    "transactions": [
        {"id": "TX-01", "invoice_id": "INV-1001", "amount_cents": 7000},
        {"id": "TX-02", "invoice_id": "INV-1001", "amount_cents": 5000},
        {"id": "TX-03", "invoice_id": "INV-1002", "amount_cents": 9000},
        {"id": "TX-03", "invoice_id": "INV-1002", "amount_cents": 9000},
        {"id": "TX-04", "invoice_id": "INV-1004", "amount_cents": 4000},
        {"id": "TX-05", "invoice_id": "INV-9999", "amount_cents": 1500},
    ],
}


def validated(dataset: dict) -> dict:
    return Dataset.model_validate(dataset).model_dump()


def reconcile(dataset: dict) -> dict:
    """Analyst: index documents then accumulate unique payment evidence."""
    dataset = validated(dataset)
    invoices: dict[str, int] = {}
    payments: dict[str, list[dict]] = defaultdict(list)
    seen_transactions: set[str] = set()
    duplicate_invoices = set()
    duplicate_transactions = set()
    orphans = []
    for row in dataset["invoices"]:
        if row["id"] in invoices:
            duplicate_invoices.add(row["id"])
        else:
            invoices[row["id"]] = row["amount_cents"]
    for row in dataset["transactions"]:
        if row["id"] in seen_transactions:
            duplicate_transactions.add(row["id"])
            continue
        seen_transactions.add(row["id"])
        if row["invoice_id"] not in invoices:
            orphans.append(row)
        else:
            payments[row["invoice_id"]].append(row)
    matched, missing, mismatches = [], [], []
    for invoice_id, amount in sorted(invoices.items()):
        records = payments[invoice_id]
        total = sum(row["amount_cents"] for row in records)
        entry = {
            "invoice_id": invoice_id,
            "expected_cents": amount,
            "paid_cents": total,
            "difference_cents": total - amount,
            "transaction_ids": sorted(row["id"] for row in records),
        }
        (missing if not records else matched if amount == total else mismatches).append(entry)
    billed = sum(invoices.values())
    paid = sum(row["amount_cents"] for records in payments.values() for row in records)
    return {
        "matched": matched,
        "missing": missing,
        "mismatches": mismatches,
        "duplicate_invoices": sorted(duplicate_invoices),
        "duplicate_transactions": sorted(duplicate_transactions),
        "orphan_transactions": sorted(orphans, key=lambda row: row["id"]),
        "totals": {
            "invoiced_cents": billed,
            "paid_cents": paid,
            "difference_cents": paid - billed,
            "orphan_cents": sum(row["amount_cents"] for row in orphans),
        },
    }


def verify(dataset: dict, result: Any) -> dict:
    """Verifier: recompute by first-occurrence filtering and per-invoice scanning.

    This deliberately does not invoke reconcile or trust worker totals.
    """
    dataset = validated(dataset)
    invoices = dataset["invoices"]
    transactions = dataset["transactions"]
    inv_ids = [row["id"] for row in invoices]
    tx_ids = [row["id"] for row in transactions]
    first_invoices = [row for i, row in enumerate(invoices) if inv_ids.index(row["id"]) == i]
    first_transactions = [row for i, row in enumerate(transactions) if tx_ids.index(row["id"]) == i]
    groups: dict[str, list] = {"matched": [], "missing": [], "mismatches": []}
    for invoice in sorted(first_invoices, key=lambda row: row["id"]):
        references = [row for row in first_transactions if row["invoice_id"] == invoice["id"]]
        cents = sum(row["amount_cents"] for row in references)
        difference = cents - invoice["amount_cents"]
        key = "missing" if not references else "mismatches" if difference else "matched"
        groups[key].append(
            {
                "invoice_id": invoice["id"],
                "expected_cents": invoice["amount_cents"],
                "paid_cents": cents,
                "difference_cents": difference,
                "transaction_ids": sorted(row["id"] for row in references),
            }
        )
    orphan = sorted(
        [row for row in first_transactions if row["invoice_id"] not in inv_ids],
        key=lambda row: row["id"],
    )
    invoiced = sum(row["amount_cents"] for row in first_invoices)
    paid = sum(row["amount_cents"] for row in first_transactions if row["invoice_id"] in inv_ids)
    expected = {
        **groups,
        "duplicate_invoices": sorted(key for key, count in Counter(inv_ids).items() if count > 1),
        "duplicate_transactions": sorted(
            key for key, count in Counter(tx_ids).items() if count > 1
        ),
        "orphan_transactions": orphan,
        "totals": {
            "invoiced_cents": invoiced,
            "paid_cents": paid,
            "difference_cents": paid - invoiced,
            "orphan_cents": sum(row["amount_cents"] for row in orphan),
        },
    }
    reasons = []
    if not isinstance(result, dict):
        reasons.append("Result is not a structured object")
    else:
        for key, expected_value in expected.items():
            try:
                equivalent = canonical(result.get(key)) == canonical(expected_value)
            except (TypeError, ValueError):
                equivalent = False
            if not equivalent:
                reasons.append(f"{key}: inconsistent with independently recomputed evidence")
        if set(result) - set(expected):
            reasons.append("Unexpected result fields")
    return {
        "valid": not reasons,
        "reasons": reasons or ["All evidence and totals independently recomputed"],
        "expected": expected,
    }
