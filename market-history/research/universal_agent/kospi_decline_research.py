"""Fixed walk-forward diagnostics for the first autonomous KOSPI study.

This is an experiment implementation used by the existing M1 Coordinator.  It
does not own job state, transitions, repair, or completion.  All model and
threshold choices are contract-bound and all features end at the prior close.
"""
from __future__ import annotations

import hashlib
import math
import random
import statistics
from collections import Counter

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.preprocessing import StandardScaler

from .engine import canonical


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def _observations(rows: list[dict], spec: dict) -> list[dict]:
    closes = [row["close"] for row in rows]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    horizon = spec["horizon_sessions"]
    longest = max(spec["feature_windows"])
    observations = []
    for i in range(longest + 1, len(rows) - horizon):
        prior_returns = returns[i - 21:i - 1]
        negative = [min(value, 0.0) for value in prior_returns]
        features = [
            statistics.pstdev(prior_returns),
            closes[i - 1] / closes[i - 6] - 1,
            closes[i - 1] / closes[i - 21] - 1,
            closes[i - 1] / max(closes[i - 60:i]) - 1,
            math.sqrt(statistics.fmean(value * value for value in negative)),
        ]
        observations.append({
            "origin_index": i,
            "date": rows[i]["date"],
            "end_date": rows[i + horizon]["date"],
            "features": features,
            "volatility": features[0],
            "label": int(closes[i + horizon] / closes[i] - 1
                         <= spec["decline_threshold"]),
        })
    return observations


def _legacy_observations(rows: list[dict], spec: dict) -> list[dict]:
    """Reproduce the M1.1 20-session population without the new 60-day warmup."""
    closes = [row["close"] for row in rows]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    horizon = spec["horizon_sessions"]
    observations = []
    for i in range(21, len(rows) - horizon):
        volatility = statistics.pstdev(returns[i - 21:i - 1])
        observations.append({
            "origin_index": i, "date": rows[i]["date"],
            "end_date": rows[i + horizon]["date"], "volatility": volatility,
            "label": int(closes[i + horizon] / closes[i] - 1
                         <= spec["decline_threshold"]),
        })
    return observations


def _fit_logistic(train: list[dict], *, balanced: bool) -> tuple[StandardScaler, LogisticRegression]:
    x = np.asarray([item["features"] for item in train], dtype=float)
    y = np.asarray([item["label"] for item in train], dtype=int)
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(
        C=1.0, class_weight="balanced" if balanced else None,
        max_iter=2000, random_state=0, solver="liblinear",
    ).fit(scaler.transform(x), y)
    return scaler, model


def _predict(fitted: tuple[StandardScaler, LogisticRegression], sample: list[dict]) -> list[float]:
    scaler, model = fitted
    x = np.asarray([item["features"] for item in sample], dtype=float)
    return model.predict_proba(scaler.transform(x))[:, 1].tolist()


def _inner_oof(train: list[dict], spec: dict, *, balanced: bool) -> tuple[list[float], list[int]]:
    years = sorted({int(item["date"][:4]) for item in train})
    scores, labels = [], []
    for year in years[spec["inner_min_train_years"]:]:
        validation = [item for item in train if int(item["date"][:4]) == year]
        if not validation:
            continue
        boundary = validation[0]["origin_index"]
        fit = [item for item in train
               if item["origin_index"] + spec["horizon_sessions"] < boundary]
        if len(fit) < 252 or len({item["label"] for item in fit}) < 2:
            continue
        scores.extend(_predict(_fit_logistic(fit, balanced=balanced), validation))
        labels.extend(item["label"] for item in validation)
    return scores, labels


def _platt_fit(scores: list[float], labels: list[int]) -> LogisticRegression:
    clipped = np.clip(np.asarray(scores, dtype=float), 1e-6, 1 - 1e-6)
    logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
    return LogisticRegression(C=1e6, max_iter=2000, random_state=0,
                              solver="liblinear").fit(logits, labels)


def _platt_apply(model: LogisticRegression, scores: list[float]) -> list[float]:
    clipped = np.clip(np.asarray(scores, dtype=float), 1e-6, 1 - 1e-6)
    logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
    return model.predict_proba(logits)[:, 1].tolist()


def _volatility_model(train: list[dict], sample: list[dict], quantile: float) -> tuple[list[float], dict]:
    threshold = _quantile([item["volatility"] for item in train], quantile)
    prior = (1 + sum(item["label"] for item in train)) / (2 + len(train))
    low = [item["label"] for item in train if item["volatility"] < threshold]
    high = [item["label"] for item in train if item["volatility"] >= threshold]
    probabilities = {
        False: (sum(low) + 2 * prior) / (len(low) + 2),
        True: (sum(high) + 2 * prior) / (len(high) + 2),
    }
    return ([probabilities[item["volatility"] >= threshold] for item in sample],
            {"threshold": threshold, "low_probability": probabilities[False],
             "high_probability": probabilities[True], "prior": prior})


def _confusion(scores: list[float], labels: list[int], threshold: float) -> dict:
    predicted = [value >= threshold for value in scores]
    tp = sum(p and y for p, y in zip(predicted, labels))
    fp = sum(p and not y for p, y in zip(predicted, labels))
    fn = sum(not p and y for p, y in zip(predicted, labels))
    tn = len(labels) - tp - fp - fn
    return {
        "threshold": threshold, "alerts": tp + fp, "tp": tp, "fp": fp,
        "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "false_alarm_rate": fp / (fp + tn) if fp + tn else None,
    }


def _calibration(scores: list[float], labels: list[int]) -> dict:
    bins = []
    ece = 0.0
    for index in range(10):
        lo, hi = index / 10, (index + 1) / 10
        members = [(p, y) for p, y in zip(scores, labels)
                   if lo <= p <= hi and (index == 9 or p < hi)]
        if members:
            mean_p = statistics.fmean(p for p, _ in members)
            rate = statistics.fmean(y for _, y in members)
            ece += len(members) / len(labels) * abs(mean_p - rate)
            bins.append({"lower": lo, "upper": hi, "n": len(members),
                         "mean_probability": mean_p, "event_rate": rate})
    return {"ece_10bin": ece, "mean_probability": statistics.fmean(scores),
            "event_rate": statistics.fmean(labels), "bins": bins}


def _metrics(scores: list[float], labels: list[int], budget_thresholds: list[float]) -> dict:
    brier = statistics.fmean((p - y) ** 2 for p, y in zip(scores, labels))
    return {
        "n": len(labels), "events": sum(labels), "brier": brier,
        "auprc": float(average_precision_score(labels, scores)),
        "auroc": float(roc_auc_score(labels, scores)),
        "probability_distribution": {
            "min": min(scores), "p25": _quantile(scores, 0.25),
            "median": _quantile(scores, 0.5), "p75": _quantile(scores, 0.75),
            "p90": _quantile(scores, 0.9), "p95": _quantile(scores, 0.95),
            "max": max(scores),
        },
        "at_0_5": _confusion(scores, labels, 0.5),
        "at_training_10pct_budget": _confusion_by_fold(scores, labels, budget_thresholds),
        "calibration": _calibration(scores, labels),
    }


def _confusion_by_fold(scores: list[float], labels: list[int], thresholds: list[float]) -> dict:
    # The caller repeats each fold threshold once per validation observation.
    predicted = [score >= threshold for score, threshold in zip(scores, thresholds)]
    tp = sum(p and y for p, y in zip(predicted, labels))
    fp = sum(p and not y for p, y in zip(predicted, labels))
    fn = sum(not p and y for p, y in zip(predicted, labels))
    tn = len(labels) - tp - fp - fn
    return {
        "threshold_rule": "per-fold 0.90 quantile of training-only temporal OOF scores",
        "alerts": tp + fp, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "false_alarm_rate": fp / (fp + tn) if fp + tn else None,
    }


def _block_bootstrap(labels: list[int], baseline: list[float], models: dict[str, list[float]],
                     spec: dict) -> dict:
    block = spec["bootstrap_block_sessions"]
    count = spec["bootstrap_replicates"]
    output = {}
    n = len(labels)
    for name, scores in models.items():
        losses = [((b - y) ** 2 - (p - y) ** 2)
                  for b, p, y in zip(baseline, scores, labels)]
        rng = random.Random(spec["bootstrap_seed"] + sum(name.encode()))
        estimates = []
        for _ in range(count):
            sampled = []
            while len(sampled) < n:
                start = rng.randrange(0, max(1, n - block + 1))
                sampled.extend(losses[start:start + block])
            estimates.append(statistics.fmean(sampled[:n]))
        output[name] = {
            "brier_improvement_vs_fold_prior": statistics.fmean(losses),
            "moving_block_95ci": [_quantile(estimates, 0.025),
                                  _quantile(estimates, 0.975)],
            "block_sessions": block, "replicates": count,
        }
    return output


def _legacy_diagnosis(observations: list[dict], spec: dict) -> dict:
    train = [item for item in observations if item["end_date"] <= "2018-12-31"]
    valid = [item for item in observations if "2019-01-01" <= item["date"]
             and item["end_date"] <= "2025-12-31"]
    scores, fitted = _volatility_model(train, valid, spec["signal_quantile"])
    labels = [item["label"] for item in valid]
    high = [item["volatility"] >= fitted["threshold"] for item in valid]
    high_events = sum(y for y, flag in zip(labels, high) if flag)
    low_events = sum(y for y, flag in zip(labels, high) if not flag)
    return {
        "role": "diagnostic reproduction only; excluded from model and threshold selection",
        "period": ["2019-01-01", "2025-12-31"], "n": len(valid),
        "events": sum(labels), "training_n": len(train),
        "training_event_prior": fitted["prior"],
        "volatility_threshold": fitted["threshold"],
        "low_probability": fitted["low_probability"],
        "high_probability": fitted["high_probability"],
        "probability_distribution": _metrics(scores, labels, [1.0] * len(labels))[
            "probability_distribution"],
        "at_0_5": _confusion(scores, labels, 0.5),
        "high_volatility_regime_count": sum(high),
        "high_volatility_event_count": high_events,
        "high_volatility_event_rate": high_events / sum(high),
        "low_volatility_event_count": low_events,
        "low_volatility_event_rate": low_events / (len(high) - sum(high)),
        "auprc": float(average_precision_score(labels, scores)),
        "auroc": float(roc_auc_score(labels, scores)),
        "brier": statistics.fmean((p - y) ** 2 for p, y in zip(scores, labels)),
        "calibration": _calibration(scores, labels),
        "direct_zero_alert_cause": (
            "The frozen maximum probability is below the fixed 0.5 classification cutoff; "
            "the high-volatility regime is an input bin, not an alert."),
        "cause_classification": {
            "model": "Two score levels provide only coarse, modest rank separation.",
            "threshold": "The 0.5 cutoff is far above both frozen probabilities.",
            "postprocessing": "No additional filter suppresses alerts; probability cutoff alone does.",
            "data": "Validation event rate shifted above the frozen training prior and PIT vintages are unavailable.",
        },
    }


def calculate(contract: dict, rows: list[dict]) -> dict:
    spec = contract["experiment"]
    observations = _observations(rows, spec)
    validation_years = spec["validation_years"]
    labels: list[int] = []
    dates: list[str] = []
    scores = {name: [] for name in
              ("fold_prior", "legacy_volatility", "logistic_unweighted",
               "logistic_balanced", "logistic_platt")}
    thresholds = {name: [] for name in scores}
    folds = []
    prediction_records = []
    for year in validation_years:
        valid = [item for item in observations if int(item["date"][:4]) == year]
        boundary = valid[0]["origin_index"]
        train = [item for item in observations
                 if item["origin_index"] + spec["horizon_sessions"] < boundary]
        if len(train) < 252 or len({item["label"] for item in train}) < 2:
            raise ValueError(f"Insufficient purged training sample for {year}")
        prior = (1 + sum(item["label"] for item in train)) / (2 + len(train))
        vol_valid, vol_fit = _volatility_model(train, valid, spec["signal_quantile"])
        vol_oof, _ = _volatility_model(train, train, spec["signal_quantile"])
        raw_fit = _fit_logistic(train, balanced=False)
        balanced_fit = _fit_logistic(train, balanced=True)
        raw_valid = _predict(raw_fit, valid)
        balanced_valid = _predict(balanced_fit, valid)
        raw_oof, raw_oof_labels = _inner_oof(train, spec, balanced=False)
        balanced_oof, balanced_oof_labels = _inner_oof(train, spec, balanced=True)
        if len(balanced_oof) < 100 or len(set(balanced_oof_labels)) < 2:
            raise ValueError(f"Insufficient temporal OOF calibration sample for {year}")
        platt = _platt_fit(balanced_oof, balanced_oof_labels)
        platt_valid = _platt_apply(platt, balanced_valid)
        platt_oof = _platt_apply(platt, balanced_oof)
        fold_scores = {
            "fold_prior": [prior] * len(valid),
            "legacy_volatility": vol_valid,
            "logistic_unweighted": raw_valid,
            "logistic_balanced": balanced_valid,
            "logistic_platt": platt_valid,
        }
        fold_thresholds = {
            "fold_prior": 1.0,
            "legacy_volatility": _quantile(vol_oof, spec["alert_budget_quantile"]),
            "logistic_unweighted": _quantile(raw_oof, spec["alert_budget_quantile"]),
            "logistic_balanced": _quantile(balanced_oof, spec["alert_budget_quantile"]),
            "logistic_platt": _quantile(platt_oof, spec["alert_budget_quantile"]),
        }
        labels.extend(item["label"] for item in valid)
        dates.extend(item["date"] for item in valid)
        for name in scores:
            scores[name].extend(fold_scores[name])
            thresholds[name].extend([fold_thresholds[name]] * len(valid))
        for index, item in enumerate(valid):
            prediction_records.append({
                "date": item["date"], "end_date": item["end_date"],
                "origin_index": item["origin_index"], "fold": year,
                "label": item["label"], "features": item["features"],
                "scores": {name: fold_scores[name][index] for name in scores},
                "training_thresholds": fold_thresholds,
            })
        folds.append({
            "validation_year": year, "train_n": len(train),
            "train_start": train[0]["date"], "train_last_origin": train[-1]["date"],
            "train_last_label_endpoint": train[-1]["end_date"],
            "validation_start": valid[0]["date"], "validation_end": valid[-1]["date"],
            "validation_n": len(valid), "validation_events": sum(x["label"] for x in valid),
            "purged_origin_sessions": spec["horizon_sessions"],
            "inner_oof_n_unweighted": len(raw_oof),
            "inner_oof_n_balanced": len(balanced_oof),
            "training_thresholds": fold_thresholds,
            "legacy_mapping": vol_fit,
        })
    metrics = {name: _metrics(value, labels, thresholds[name])
               for name, value in scores.items()}
    uncertainty = _block_bootstrap(labels, scores["fold_prior"], {
        name: value for name, value in scores.items() if name != "fold_prior"
    }, spec)
    best = "logistic_platt"
    improvement = uncertainty[best]["brier_improvement_vs_fold_prior"]
    lower = uncertainty[best]["moving_block_95ci"][0]
    rank_better = metrics[best]["auprc"] > metrics["fold_prior"]["auprc"]
    supported = improvement > 0 and lower > 0 and rank_better
    conclusion = "EXPLORATORY_IMPROVEMENT_SUPPORTED" if supported else "INCONCLUSIVE"
    result = {
        "experiment_kind": "kospi_decline_walk_forward_v1",
        "research_period": [rows[0]["date"], rows[-1]["date"]],
        "evaluation_period": [str(validation_years[0]), str(validation_years[-1])],
        "feature_names": spec["feature_names"],
        "timing": {
            "features": "all features end at close t-1",
            "decision": "after close t-1",
            "label": "close t to close t+5 return <= -3%",
            "purge": "training origin + five sessions must be strictly before validation origin",
            "calendar": "ordered observed provider sessions; no imputation",
        },
        "folds": folds, "n": len(labels), "events": sum(labels),
        "event_rate": statistics.fmean(labels), "metrics": metrics,
        "prediction_records": prediction_records,
        "paired_uncertainty": uncertainty,
        "hypotheses": {
            "H1_threshold": {
                "finding": "0.5 is incompatible with the score scale; training-only budget thresholds create alerts.",
                "budget_point_lift_above_event_rate": (
                    metrics["legacy_volatility"]["at_training_10pct_budget"]["precision"]
                    > statistics.fmean(labels)),
                "guardrail": "Alert count alone is not treated as improvement.",
            },
            "H2_rank_or_calibration": {
                "finding": "Compare AUPRC, Brier, calibration, and fixed-budget confusion matrices.",
                "selected_model_fixed_before_evaluation": best,
                "supported": supported,
            },
        },
        "legacy_2019_2025_diagnosis": _legacy_diagnosis(
            _legacy_observations(rows, spec), spec),
        "conclusion": conclusion, "hypothesis_supported": supported,
        "uncertainty": {
            "historical_revision_risk": "UNRESOLVED",
            "pit_verified": False, "strategy_performance_claim": False,
            "overlapping_labels": "Addressed with 20-session moving-block bootstrap; residual dependence remains.",
            "multiple_hypothesis_policy": "Two predeclared hypotheses; all model results retained.",
        },
    }
    result["calculation_sha256"] = hashlib.sha256(canonical(result)).hexdigest()
    return result
