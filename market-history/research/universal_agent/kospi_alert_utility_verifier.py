"""Independent recomputation for the KOSPI alert-utility follow-up."""
from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from collections import Counter
from pathlib import Path

from .engine import canonical


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _q(values: list[float], quantile: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, max(0, math.ceil(quantile * len(values)) - 1))]


def _rank(records: list[dict], score: str, fraction: float) -> list[dict]:
    count = max(1, math.ceil(fraction * len(records)))
    return sorted(records, key=lambda item: (-item["scores"][score], item["date"]))[:count]


def _cluster_map(records: list[dict], horizon: int) -> tuple[dict[int, int], int]:
    groups = []
    for index in sorted(item["origin_index"] for item in records if item["label"]):
        if not groups or index - groups[-1][-1] > horizon:
            groups.append([index])
        else:
            groups[-1].append(index)
    return ({index: number for number, group in enumerate(groups) for index in group}, len(groups))


def _basic(selected: list[dict], records: list[dict], mapping: dict[int, int],
           total_clusters: int) -> dict:
    positives = [item for item in selected if item["label"]]
    clusters = {mapping[item["origin_index"]] for item in positives}
    months = Counter(item["date"][:7] for item in selected)
    shares = [count / len(selected) for count in months.values()]
    return {"alerts": len(selected), "true_positive_labels": len(positives),
            "false_alerts": len(selected) - len(positives),
            "precision": len(positives) / len(selected),
            "label_recall": len(positives) / sum(item["label"] for item in records),
            "unique_event_clusters_captured": len(clusters),
            "total_event_clusters": total_clusters,
            "event_cluster_recall": len(clusters) / total_clusters,
            "duplicate_positive_labels": len(positives) - len(clusters),
            "active_months": len(months), "max_month_alerts": max(months.values()),
            "max_month_share": max(shares), "hhi": sum(value * value for value in shares)}


def _ci(records: list[dict], selected: list[dict], spec: dict) -> tuple[float, list[float]]:
    chosen = {item["origin_index"] for item in selected}
    labels = [item["label"] for item in records]
    flags = [item["origin_index"] in chosen for item in records]
    rng = random.Random(spec["bootstrap_seed"] + len(selected))
    n, block = len(records), spec["bootstrap_block_sessions"]
    estimates = []
    for _ in range(spec["bootstrap_replicates"]):
        indexes = []
        while len(indexes) < n:
            start = rng.randrange(0, max(1, n - block + 1))
            indexes.extend(range(start, min(n, start + block)))
        indexes = indexes[:n]
        alert = [labels[index] for index in indexes if flags[index]]
        estimates.append(statistics.fmean(alert)
                         - statistics.fmean(labels[index] for index in indexes))
    point = statistics.fmean(item["label"] for item in selected) - statistics.fmean(labels)
    return point, [_q(estimates, 0.025), _q(estimates, 0.975)]


def verify(contract: dict, rows: list[dict], result: dict) -> dict:
    errors = []
    spec = contract["experiment"]
    path = Path(spec["parent_report_path"]).resolve()
    if _digest(path) != spec["parent_report_sha256"]:
        errors.append("parent report hash mismatch")
        return {"ok": False, "errors": errors}
    parent_report = json.loads(path.read_text())
    parent = parent_report["result"]
    parent_unhashed = dict(parent)
    parent_sha = parent_unhashed.pop("calculation_sha256", None)
    if parent_sha != hashlib.sha256(canonical(parent_unhashed)).hexdigest():
        errors.append("parent calculation hash mismatch")
    records = parent["prediction_records"]
    closes = [row["close"] for row in rows]
    dates = [row["date"] for row in rows]
    for item in records:
        origin = item["origin_index"]
        endpoint = origin + spec["horizon_sessions"]
        label = int(closes[endpoint] / closes[origin] - 1 <= spec["decline_threshold"])
        if dates[origin] != item["date"] or dates[endpoint] != item["end_date"] or label != item["label"]:
            errors.append(f"source/label mismatch at {item['date']}")
            break
    if (len(records) != result["n"] or sum(item["label"] for item in records) != result["events"]
            or parent_report["contract_sha256"] != result["parent_contract_sha256"]):
        errors.append("parent identity or population mismatch")
    mapping, total_clusters = _cluster_map(records, spec["horizon_sessions"])
    score = spec["primary_score"]
    recomputed = {}
    for fraction in spec["utility_quantiles"]:
        selected = _rank(records, score, fraction)
        basic = _basic(selected, records, mapping, total_clusters)
        point, interval = _ci(records, selected, spec)
        reported = result["top_score_utility"][str(fraction)]
        for key in ("alerts", "true_positive_labels", "false_alerts", "precision",
                    "label_recall", "unique_event_clusters_captured", "event_cluster_recall",
                    "duplicate_positive_labels"):
            if abs(basic[key] - reported[key]) > 1e-14:
                errors.append(f"top-tail mismatch for {fraction}: {key}")
        uncertainty = reported["rate_difference_uncertainty"]
        if (abs(point - uncertainty["difference"]) > 1e-14
                or any(abs(left - right) > 1e-14
                       for left, right in zip(interval, uncertainty["moving_block_95ci"]))):
            errors.append(f"block uncertainty mismatch for {fraction}")
        recomputed[str(fraction)] = {**basic, "rate_difference": point,
                                    "moving_block_95ci": interval}
    primary = _rank(records, score, max(spec["utility_quantiles"]))
    accepted = []
    for item in sorted(primary, key=lambda value: value["origin_index"]):
        if not accepted or item["origin_index"] - accepted[-1]["origin_index"] > spec["cooldown_sessions"]:
            accepted.append(item)
    cooldown = result["autonomous_followup"]["experiment"]
    duplicate_fraction = (recomputed[str(max(spec["utility_quantiles"]))]["duplicate_positive_labels"]
                          / recomputed[str(max(spec["utility_quantiles"]))]["true_positive_labels"])
    expected_selected = duplicate_fraction >= spec["duplicate_fraction_trigger"]
    if cooldown["selected"] != expected_selected:
        errors.append("autonomous cooldown selection mismatch")
    if expected_selected:
        cooled = _basic(accepted, records, mapping, total_clusters)
        for key in ("alerts", "true_positive_labels", "false_alerts", "precision",
                    "unique_event_clusters_captured", "event_cluster_recall"):
            if abs(cooled[key] - cooldown[key]) > 1e-14:
                errors.append(f"cooldown mismatch: {key}")
    unhashed = dict(result)
    stored = unhashed.pop("calculation_sha256", None)
    calculation_sha = hashlib.sha256(canonical(unhashed)).hexdigest()
    if stored != calculation_sha:
        errors.append("calculation artifact hash mismatch")
    return {"ok": not errors, "errors": errors, "parent_report_sha256": _digest(path),
            "prediction_rows": len(records), "events": sum(item["label"] for item in records),
            "event_clusters": total_clusters, "top_score_recalculation": recomputed,
            "cooldown_alerts": len(accepted) if expected_selected else None,
            "calculation_sha256": calculation_sha}
