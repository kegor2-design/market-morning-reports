"""Independent raw-input and arithmetic verifier for adaptive research output."""
from __future__ import annotations

import csv
import hashlib
import math
import statistics
from pathlib import Path

from sklearn.metrics import average_precision_score

from .engine import canonical


def _prices(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return [{"date": row["date"], "close": float(row["close"])}
                for row in csv.DictReader(stream)]


def _clusters(records: list[dict]) -> list[list[int]]:
    groups = []
    for index, item in enumerate(records):
        if not item["label"]:
            continue
        if not groups or item["origin_index"] > records[groups[-1][-1]]["origin_index"] + 5:
            groups.append([index])
        else:
            groups[-1].append(index)
    return groups


def _metric(records: list[dict], name: str) -> dict:
    scores = [row[name] for row in records]
    labels = [row["label"] for row in records]
    alerts = [score >= row[f"{name}_threshold"] for score, row in zip(scores, records)]
    tp = sum(alert and label for alert, label in zip(alerts, labels))
    fp = sum(alert and not label for alert, label in zip(alerts, labels))
    fn = sum(not alert and label for alert, label in zip(alerts, labels))
    clusters = _clusters(records)
    captured = sum(any(alerts[index] for index in group) for group in clusters)
    return {"brier": statistics.fmean((score-label)**2 for score, label in zip(scores, labels)),
            "auprc": float(average_precision_score(labels, scores)),
            "tp": tp, "fp": fp, "fn": fn, "tn": len(labels)-tp-fp-fn,
            "events": sum(labels), "event_clusters": len(clusters),
            "event_clusters_captured": captured}


def verify(result: dict, kospi_path: Path, kosdaq_path: Path) -> dict:
    kospi, kosdaq = _prices(kospi_path), _prices(kosdaq_path)
    kd = {row["date"]: row["close"] for row in kosdaq}
    close = [row["close"] for row in kospi]
    returns = [b/a-1 for a, b in zip(close, close[1:])]
    errors = []
    records = result["prediction_records"]
    for item in records:
        i = item["origin_index"]
        if (kospi[i]["date"] != item["date"] or kospi[i+5]["date"] != item["end_date"]):
            errors.append(f"date endpoint mismatch at {item['date']}")
            break
        label = int(close[i+5]/close[i]-1 <= -0.03)
        prior = returns[i-21:i-1]
        return20 = close[i-1]/close[i-21]-1
        expected = {"volatility20": statistics.pstdev(prior), "return20": return20,
                    "drawdown60": close[i-1]/max(close[i-60:i])-1,
                    "relative_kosdaq20": (kd[kospi[i-1]["date"]]
                        / kd[kospi[i-21]["date"]] - 1 - return20)}
        if label != item["label"] or any(abs(expected[name]-item["features"][name]) > 1e-14
                                          for name in expected):
            errors.append(f"label or prior-close feature mismatch at {item['date']}")
            break
    recomputed = {}
    for fold in (1, 2):
        sample = [row for row in records if row["fold"] == fold]
        recomputed[str(fold)] = {name: _metric(sample, name)
                                 for name in ("baseline", "candidate")}
        reported = next(value for value in result["folds"] if value["fold"] == fold)
        if not reported["train_last_label_endpoint"] < reported["validation_start"]:
            errors.append(f"five-session purge failed for fold {fold}")
        for name in ("baseline", "candidate"):
            for key, value in recomputed[str(fold)][name].items():
                if key in reported["metrics"][name] and abs(value-reported["metrics"][name][key]) > 1e-14:
                    errors.append(f"fold {fold} {name} {key} mismatch")
    pooled = {name: _metric(records, name) for name in ("baseline", "candidate")}
    for name in pooled:
        for key, value in pooled[name].items():
            if key in result["metrics"][name] and abs(value-result["metrics"][name][key]) > 1e-14:
                errors.append(f"pooled {name} {key} mismatch")
    unhashed = dict(result)
    stored = unhashed.pop("calculation_sha256")
    digest = hashlib.sha256(canonical(unhashed)).hexdigest()
    if stored != digest:
        errors.append("calculation SHA mismatch")
    return {"ok": not errors, "errors": errors, "prediction_rows": len(records),
            "events": sum(row["label"] for row in records), "fold_metrics": recomputed,
            "pooled_metrics": pooled, "calculation_sha256": digest,
            "input_sha256": {"kospi": hashlib.sha256(kospi_path.read_bytes()).hexdigest(),
                              "kosdaq": hashlib.sha256(kosdaq_path.read_bytes()).hexdigest()}}
