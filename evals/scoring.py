"""Shared scoring. "Suspicious" is the positive class."""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

RESULTS = Path("backend/results/metrics.json")


def interval(hits: int, total: int) -> list[float] | None:
    """95% Wilson interval: how far the true rate could be, given how few cases we tested."""
    if not total:
        return None
    z, p = 1.96, hits / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total**2)) / (1 + z * z / total)
    return [round(max(0, middle - spread), 3), round(min(1, middle + spread), 3)]


def score(pairs: list[tuple[bool, bool]]) -> dict:
    """pairs of (really suspicious, escalated)"""
    tp = sum(truth and guess for truth, guess in pairs)
    fp = sum(not truth and guess for truth, guess in pairs)
    fn = sum(truth and not guess for truth, guess in pairs)
    tn = len(pairs) - tp - fp - fn

    def rate(hits: int, total: int) -> float | None:
        return round(hits / total, 3) if total else None

    return {
        "alerts": len(pairs),
        "correctly_escalated": tp,
        "false_alarms": fp,
        "missed_suspicious": fn,
        "correctly_closed": tn,
        "accuracy": rate(tp + tn, len(pairs)),
        "accuracy_95": interval(tp + tn, len(pairs)),
        "precision": rate(tp, tp + fp),
        "recall": rate(tp, tp + fn),
        "recall_95": interval(tp, tp + fn),
        "false_alarm_rate": rate(fp, fp + tn),
        "false_alarm_rate_95": interval(fp, fp + tn),
    }


def save(section: str, data: dict) -> None:
    results = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    results[section] = {"measured_at": datetime.now(UTC).isoformat(timespec="seconds"), **data}
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
