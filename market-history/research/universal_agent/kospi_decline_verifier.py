"""Independent arithmetic and timing verifier for KOSPI walk-forward output."""
from __future__ import annotations

import hashlib
import math
import statistics

from sklearn.metrics import average_precision_score, roc_auc_score

from .engine import canonical


def verify(contract: dict, rows: list[dict], result: dict) -> dict:
    spec = contract["experiment"]
    records = result["prediction_records"]
    errors = []
    row_by_date = {row["date"]: index for index, row in enumerate(rows)}
    closes = [row["close"] for row in rows]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    expected_years = set(spec["validation_years"])
    if {item["fold"] for item in records} != expected_years:
        errors.append("validation fold years differ from contract")
    for item in records:
        i = row_by_date.get(item["date"])
        if i is None or i != item["origin_index"]:
            errors.append(f"origin index mismatch at {item['date']}")
            break
        endpoint = i + spec["horizon_sessions"]
        if endpoint >= len(rows) or rows[endpoint]["date"] != item["end_date"]:
            errors.append(f"label endpoint mismatch at {item['date']}")
            break
        label = int(closes[endpoint] / closes[i] - 1 <= spec["decline_threshold"])
        prior = returns[i - 21:i - 1]
        features = [
            statistics.pstdev(prior), closes[i - 1] / closes[i - 6] - 1,
            closes[i - 1] / closes[i - 21] - 1,
            closes[i - 1] / max(closes[i - 60:i]) - 1,
            math.sqrt(statistics.fmean(min(value, 0.0) ** 2 for value in prior)),
        ]
        if label != item["label"] or any(abs(a - b) > 1e-14
                                          for a, b in zip(features, item["features"])):
            errors.append(f"label or prior-close feature mismatch at {item['date']}")
            break
    fold_map = {item["validation_year"]: item for item in result["folds"]}
    for year in expected_years:
        fold = fold_map.get(year)
        if not fold or not (fold["train_last_label_endpoint"] < fold["validation_start"]):
            errors.append(f"purge boundary failed for {year}")
    labels = [item["label"] for item in records]
    recomputed = {}
    for name, reported in result["metrics"].items():
        scores = [item["scores"][name] for item in records]
        brier = statistics.fmean((p - y) ** 2 for p, y in zip(scores, labels))
        auprc = float(average_precision_score(labels, scores))
        auroc = float(roc_auc_score(labels, scores))
        predicted = [p >= 0.5 for p in scores]
        tp = sum(p and y for p, y in zip(predicted, labels))
        fp = sum(p and not y for p, y in zip(predicted, labels))
        fn = sum(not p and y for p, y in zip(predicted, labels))
        tn = len(labels) - tp - fp - fn
        budget_predicted = [p >= item["training_thresholds"][name]
                            for p, item in zip(scores, records)]
        budget_confusion = {
            "tp": sum(p and y for p, y in zip(budget_predicted, labels)),
            "fp": sum(p and not y for p, y in zip(budget_predicted, labels)),
            "fn": sum(not p and y for p, y in zip(budget_predicted, labels)),
        }
        budget_confusion["tn"] = len(labels) - sum(budget_confusion.values())
        recomputed[name] = {"brier": brier, "auprc": auprc, "auroc": auroc,
                            "at_0_5": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
                            "at_training_10pct_budget": budget_confusion}
        if any(abs(recomputed[name][key] - reported[key]) > 1e-14
               for key in ("brier", "auprc", "auroc")):
            errors.append(f"metric mismatch for {name}")
        for key in ("tp", "fp", "fn", "tn"):
            if reported["at_0_5"][key] != recomputed[name]["at_0_5"][key]:
                errors.append(f"0.5 confusion mismatch for {name}")
            if (reported["at_training_10pct_budget"][key]
                    != recomputed[name]["at_training_10pct_budget"][key]):
                errors.append(f"budget confusion mismatch for {name}")
    unhashed = dict(result)
    stored_calculation_sha = unhashed.pop("calculation_sha256")
    calculation_sha = hashlib.sha256(canonical(unhashed)).hexdigest()
    if stored_calculation_sha != calculation_sha:
        errors.append("calculation artifact SHA mismatch")
    return {
        "ok": not errors, "errors": errors,
        "input_rows_used": len(rows), "prediction_rows": len(records),
        "events": sum(labels), "folds": sorted(expected_years),
        "label_and_prior_close_feature_recalculation": "PASS" if not errors else "FAIL",
        "metric_recalculation": recomputed,
        "calculation_sha256": calculation_sha,
    }
