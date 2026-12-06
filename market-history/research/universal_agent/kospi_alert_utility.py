"""Deterministic alert-utility follow-up for the KOSPI decline study.

The module consumes the sealed parent report and the same hashed price snapshot.
It does not create a new holdout, tune a predictive model, or promote PIT status.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from collections import Counter
from pathlib import Path

from .engine import canonical


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def _load_parent(contract: dict) -> tuple[dict, dict]:
    spec = contract["experiment"]
    raw_path = Path(spec["parent_report_path"])
    if raw_path.is_symlink():
        raise ValueError("Parent report may not be a symlink")
    path = raw_path.resolve(strict=True)
    if str(path) not in contract["permissions"]["read_paths"]:
        raise ValueError("Parent report is outside the sealed read allowlist")
    digest = _sha256(path)
    if digest != spec["parent_report_sha256"]:
        raise ValueError("Parent report SHA-256 differs from the contract")
    report = json.loads(path.read_text())
    if report.get("contract_sha256") != spec["parent_contract_sha256"]:
        raise ValueError("Parent contract SHA-256 differs from the contract")
    if report.get("input", {}).get("sha256") != contract["input_data"]["sha256"]:
        raise ValueError("Parent input SHA-256 differs from the new contract")
    result = report.get("result", {})
    unhashed = dict(result)
    stored = unhashed.pop("calculation_sha256", None)
    if stored != hashlib.sha256(canonical(unhashed)).hexdigest():
        raise ValueError("Parent calculation artifact SHA-256 is invalid")
    if result.get("experiment_kind") != "kospi_decline_walk_forward_v1":
        raise ValueError("Unexpected parent experiment kind")
    return report, result


def _validate_records(rows: list[dict], records: list[dict], spec: dict) -> None:
    if not records or records != sorted(records, key=lambda item: item["origin_index"]):
        raise ValueError("Parent predictions are missing or not time ordered")
    closes = [row["close"] for row in rows]
    dates = [row["date"] for row in rows]
    seen = set()
    for item in records:
        index = item["origin_index"]
        endpoint = index + spec["horizon_sessions"]
        if (item["date"] in seen or index < 0 or endpoint >= len(rows)
                or dates[index] != item["date"] or dates[endpoint] != item["end_date"]):
            raise ValueError(f"Parent prediction identity mismatch at {item.get('date')}")
        seen.add(item["date"])
        label = int(closes[endpoint] / closes[index] - 1 <= spec["decline_threshold"])
        if label != item["label"]:
            raise ValueError(f"Parent prediction label mismatch at {item['date']}")


def _top(records: list[dict], score_name: str, fraction: float) -> tuple[list[dict], dict]:
    count = max(1, math.ceil(len(records) * fraction))
    ranked = sorted(records, key=lambda item: (-item["scores"][score_name], item["date"]))
    selected = ranked[:count]
    boundary = selected[-1]["scores"][score_name]
    tied = sum(item["scores"][score_name] == boundary for item in records)
    selected_tied = sum(item["scores"][score_name] == boundary for item in selected)
    return selected, {"fraction": fraction, "count": count, "score_boundary": boundary,
                      "boundary_tie_count": tied, "selected_boundary_ties": selected_tied,
                      "tie_policy": "score descending, then date ascending; tie diagnostics retained"}


def _event_clusters(records: list[dict], horizon: int) -> tuple[dict[int, int], list[list[int]]]:
    positive = sorted(item["origin_index"] for item in records if item["label"])
    clusters: list[list[int]] = []
    for index in positive:
        if not clusters or index - clusters[-1][-1] > horizon:
            clusters.append([index])
        else:
            clusters[-1].append(index)
    mapping = {index: cluster for cluster, values in enumerate(clusters) for index in values}
    return mapping, clusters


def _month_concentration(selected: list[dict]) -> dict:
    counts = Counter(item["date"][:7] for item in selected)
    total = len(selected)
    shares = [count / total for count in counts.values()]
    return {"active_months": len(counts), "max_month": max(counts, key=counts.get),
            "max_month_alerts": max(counts.values()), "max_month_share": max(shares),
            "hhi": sum(share * share for share in shares),
            "monthly_alerts": dict(sorted(counts.items()))}


def _lead_times(rows: list[dict], selected: list[dict], spec: dict) -> dict:
    closes = [row["close"] for row in rows]
    leads = []
    for item in selected:
        if not item["label"]:
            continue
        origin = item["origin_index"]
        lead = next((step for step in range(1, spec["horizon_sessions"] + 1)
                     if closes[origin + step] / closes[origin] - 1
                     <= spec["decline_threshold"]), spec["horizon_sessions"])
        leads.append(lead)
    return {"definition": "first <= -3% close relative to origin within the fixed five-session endpoint-positive label",
            "endpoint_label_horizon_sessions": spec["horizon_sessions"],
            "positive_alerts": len(leads), "earliest_crossing_sessions": leads,
            "median_earliest_crossing": statistics.median(leads) if leads else None,
            "mean_earliest_crossing": statistics.fmean(leads) if leads else None}


def _selection_metrics(rows: list[dict], all_records: list[dict], selected: list[dict],
                       cluster_map: dict[int, int], clusters: list[list[int]], spec: dict) -> dict:
    events = sum(item["label"] for item in selected)
    captured = {cluster_map[item["origin_index"]] for item in selected if item["label"]}
    return {"alerts": len(selected), "true_positive_labels": events,
            "false_alerts": len(selected) - events,
            "precision": events / len(selected) if selected else None,
            "label_recall": events / sum(item["label"] for item in all_records),
            "unique_event_clusters_captured": len(captured),
            "total_event_clusters": len(clusters),
            "event_cluster_recall": len(captured) / len(clusters) if clusters else None,
            "duplicate_positive_labels": events - len(captured),
            "monthly_concentration": _month_concentration(selected),
            "lead_time": _lead_times(rows, selected, spec)}


def _cooldown(selected: list[dict], sessions: int) -> list[dict]:
    accepted = []
    for item in sorted(selected, key=lambda value: value["origin_index"]):
        if not accepted or item["origin_index"] - accepted[-1]["origin_index"] > sessions:
            accepted.append(item)
    return accepted


def _block_ci(records: list[dict], selected: list[dict], spec: dict) -> dict:
    selected_indexes = {item["origin_index"] for item in selected}
    labels = [item["label"] for item in records]
    flags = [item["origin_index"] in selected_indexes for item in records]
    n, block = len(records), spec["bootstrap_block_sessions"]
    rng = random.Random(spec["bootstrap_seed"] + len(selected))
    values = []
    for _ in range(spec["bootstrap_replicates"]):
        sampled = []
        while len(sampled) < n:
            start = rng.randrange(0, max(1, n - block + 1))
            sampled.extend(range(start, min(start + block, n)))
        sampled = sampled[:n]
        alert_labels = [labels[index] for index in sampled if flags[index]]
        if alert_labels:
            values.append(statistics.fmean(alert_labels)
                          - statistics.fmean(labels[index] for index in sampled))
    return {"estimand": "alert precision minus overall event rate",
            "moving_block_sessions": block, "replicates": len(values),
            "difference": statistics.fmean(item["label"] for item in selected)
                          - statistics.fmean(labels),
            "moving_block_95ci": [_quantile(values, 0.025), _quantile(values, 0.975)]}


def _yearly(records: list[dict], score_name: str, fraction: float) -> list[dict]:
    output = []
    for year in sorted({item["fold"] for item in records}):
        fold = [item for item in records if item["fold"] == year]
        selected, rank = _top(fold, score_name, fraction)
        events = sum(item["label"] for item in fold)
        hits = sum(item["label"] for item in selected)
        output.append({"year": year, "n": len(fold), "events": events,
                       "event_rate": events / len(fold), "alerts": len(selected),
                       "alert_events": hits, "precision": hits / len(selected),
                       "lift": (hits / len(selected)) / (events / len(fold)) if events else None,
                       "score_boundary": rank["score_boundary"]})
    return output


def calculate(contract: dict, rows: list[dict]) -> dict:
    spec = contract["experiment"]
    parent_report, parent = _load_parent(contract)
    records = parent["prediction_records"]
    _validate_records(rows, records, spec)
    if parent["evaluation_period"] != ["2013", "2018"]:
        raise ValueError("Parent evaluation period is not the sealed exploratory interval")
    score_name = spec["primary_score"]
    cluster_map, clusters = _event_clusters(records, spec["horizon_sessions"])
    base_rate = statistics.fmean(item["label"] for item in records)
    top_results = {}
    selected_by_fraction = {}
    for fraction in spec["utility_quantiles"]:
        selected, rank = _top(records, score_name, fraction)
        selected_by_fraction[fraction] = selected
        metrics = _selection_metrics(rows, records, selected, cluster_map, clusters, spec)
        metrics.update(rank)
        metrics["event_rate_lift"] = metrics["precision"] / base_rate
        metrics["rate_difference_uncertainty"] = _block_ci(records, selected, spec)
        top_results[str(fraction)] = metrics
    primary_fraction = max(spec["utility_quantiles"])
    primary_selected = selected_by_fraction[primary_fraction]
    primary_metrics = top_results[str(primary_fraction)]
    duplicate_fraction = (primary_metrics["duplicate_positive_labels"]
                          / primary_metrics["true_positive_labels"]
                          if primary_metrics["true_positive_labels"] else 0.0)
    run_cooldown = duplicate_fraction >= spec["duplicate_fraction_trigger"]
    cooldown_result = {"selected": run_cooldown,
                       "selection_rule": "run when duplicate positive-label fraction meets contract trigger",
                       "observed_duplicate_fraction": duplicate_fraction,
                       "trigger": spec["duplicate_fraction_trigger"]}
    if run_cooldown:
        cooled = _cooldown(primary_selected, spec["cooldown_sessions"])
        cooldown_result.update(_selection_metrics(
            rows, records, cooled, cluster_map, clusters, spec))
        cooldown_result["cooldown_sessions"] = spec["cooldown_sessions"]
        cooldown_result["alerts_removed"] = len(primary_selected) - len(cooled)
    parent_metric = parent["metrics"][score_name]
    rank_supported = parent_metric["auprc"] > base_rate
    lower = primary_metrics["rate_difference_uncertainty"]["moving_block_95ci"][0]
    sufficient = rank_supported and lower > 0
    result = {"experiment_kind": "kospi_decline_alert_utility_v1",
              "parent_job_id": parent_report["job_id"],
              "parent_report_sha256": spec["parent_report_sha256"],
              "parent_contract_sha256": spec["parent_contract_sha256"],
              "input_sha256": contract["input_data"]["sha256"],
              "evaluation_period": parent["evaluation_period"], "n": len(records),
              "events": sum(item["label"] for item in records), "event_rate": base_rate,
              "primary_score": score_name,
              "baseline": {"constant_event_rate_auprc": base_rate,
                           "constant_event_rate_brier": base_rate * (1 - base_rate),
                           "parent_fold_prior_brier": parent["metrics"]["fold_prior"]["brier"]},
              "parent_metrics": {name: {key: value[key] for key in ("brier", "auprc", "auroc")}
                                 for name, value in parent["metrics"].items()},
              "top_score_utility": top_results,
              "overlap": {"label_horizon_sessions": spec["horizon_sessions"],
                          "positive_labels": sum(item["label"] for item in records),
                          "event_clusters": len(clusters),
                          "cluster_sizes": [len(cluster) for cluster in clusters],
                          "policy": "positive origins separated by no more than five sessions form one event cluster"},
              "time_stability_top_10pct": _yearly(records, score_name, primary_fraction),
              "autonomous_followup": {"hypothesis": "A five-session alert cooldown may reduce redundant alerts while preserving unique event-cluster coverage.",
                                      "experiment": cooldown_result},
              "ai_collaboration": {"approved_model_calls": contract["budgets"]["max_model_calls"],
                                   "actual_model_calls": 0,
                                   "decision": "No model budget was approved; deterministic research continued."},
              "evidence_sufficient": sufficient,
              "conclusion": "ALERT_UTILITY_SUPPORTED" if sufficient else "INCONCLUSIVE",
              "limitations": ["The 2013-2018 interval is reused exploratory evidence, not a new holdout.",
                              "Top-tail ranking is retrospective and does not approve a deployment threshold.",
                              "Observation-level publication times and revision vintages remain unavailable.",
                              "Multiple follow-up research choices can overfit; only the contract-triggered cooldown was run."]}
    result["calculation_sha256"] = hashlib.sha256(canonical(result)).hexdigest()
    return result
