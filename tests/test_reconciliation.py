"""Known ground-truth test fixtures independent of the demonstration dataset."""

import copy

from backend.reconciliation import reconcile, verify

DATASET = {
    "invoices": [
        {"id": "A", "amount_cents": 10000},
        {"id": "B", "amount_cents": 20000},
        {"id": "C", "amount_cents": 30000},
    ],
    "transactions": [
        {"id": "T1", "invoice_id": "A", "amount_cents": 10000},
        {"id": "T2", "invoice_id": "B", "amount_cents": 15000},
    ],
}


def test_known_match_discrepancy_and_missing_payment():
    result = reconcile(DATASET)
    assert len(result["matched"]) == 1
    assert len(result["mismatches"]) == 1
    assert len(result["missing"]) == 1
    assert "A" in str(result["matched"])
    assert "B" in str(result["mismatches"])
    assert "C" in str(result["missing"])
    assert result["duplicate_transactions"] == []
    assert result["duplicate_invoices"] == []
    assert result["orphan_transactions"] == []
    assert result["totals"] == {
        "invoiced_cents": 60000,
        "paid_cents": 25000,
        "difference_cents": -35000,
        "orphan_cents": 0,
    }
    assert result["matched"][0]["difference_cents"] == 0
    assert result["mismatches"][0]["difference_cents"] == -5000
    assert result["missing"][0]["difference_cents"] == -30000
    assert verify(DATASET, result)["valid"] is True


def test_duplicates_and_orphan_are_detected():
    extra = copy.deepcopy(DATASET)
    extra["invoices"].append({"id": "A", "amount_cents": 10000})
    extra["transactions"].append({"id": "T1", "invoice_id": "A", "amount_cents": 10000})
    extra["transactions"].append({"id": "T3", "invoice_id": "UNKNOWN", "amount_cents": 900})
    result = reconcile(extra)
    assert "A" in str(result["duplicate_invoices"])
    assert "T1" in str(result["duplicate_transactions"])
    assert "T3" in str(result["orphan_transactions"])
    assert verify(extra, result)["valid"] is True


def test_verifier_rejects_incomplete_output_and_fabricated_numbers():
    genuine = reconcile(DATASET)
    omitted = copy.deepcopy(genuine)
    omitted["mismatches"] = []
    assert verify(DATASET, omitted)["valid"] is False
    fabricated = copy.deepcopy(genuine)
    fabricated["matched"].append({"invoice_id": "NOT-PRESENT", "amount_cents": 1000000})
    assert verify(DATASET, fabricated)["valid"] is False
    incorrect = copy.deepcopy(genuine)
    incorrect["totals"] = {}
    rejected = verify(DATASET, incorrect)
    assert rejected["valid"] is False
    assert rejected["reasons"]


def test_input_not_mutated_by_worker_or_verifier():
    dataset = copy.deepcopy(DATASET)
    result = reconcile(dataset)
    assert dataset == DATASET
    original_output = copy.deepcopy(result)
    verify(dataset, result)
    assert DATASET == dataset
    assert result == original_output


def test_verifier_rejects_malformed_types_even_when_python_values_equal():
    genuine = reconcile(DATASET)
    malformed = copy.deepcopy(genuine)
    malformed["matched"][0]["difference_cents"] = False
    assert verify(DATASET, malformed)["valid"] is False
    malformed = copy.deepcopy(genuine)
    malformed["matched"][0]["paid_cents"] = 10000.0
    assert verify(DATASET, malformed)["valid"] is False
    assert verify(DATASET, ["not a result object"])["valid"] is False


def test_verifier_does_not_call_analyst_implementation(monkeypatch):
    genuine = reconcile(DATASET)

    def forbidden(*args):
        raise AssertionError("Verifier must independently recompute")

    monkeypatch.setattr("backend.reconciliation.reconcile", forbidden)
    assert verify(DATASET, genuine)["valid"] is True
