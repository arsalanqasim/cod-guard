"""Pure NumPy/stdlib COD risk model drift and settled-outcome health monitor.

Reference baseline matches the published SYNTHETIC benchmark in docs/BENCHMARK.md
(never presented as real merchant savings or production lift).
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

_EPS = 1e-6
_SETTLED_OUTCOMES = frozenset({"delivered", "returned", "refused"})
_MAJOR_CITIES = ("Karachi", "Lahore", "Islamabad", "Rawalpindi", "Faisalabad")
_RISK_BANDS = ("GREEN", "AMBER", "RED")
_KEY_RISK_FIELDS = ("amount_pkr", "city", "phone_valid")

# Published synthetic benchmark profile (docs/BENCHMARK.md + data/benchmark_orders.csv).
DEFAULT_REFERENCE: dict[str, Any] = {
    "model_id": "cg-0328b4106253",
    "version": 1,
    "source": "SYNTHETIC",
    "benchmark_metrics": {
        "precision": 0.7185,
        "recall": 0.4077,
        "fpr": 0.1647,
        "tp": 245,
        "fp": 96,
        "fn": 356,
        "tn": 487,
        "holdout_orders": 1184,
        "dataset_orders": 6000,
    },
    "amount_pkr_edges": [
        500.0,
        1218.8,
        1645.0,
        2053.0,
        2490.6,
        2984.5,
        3549.0,
        4353.0,
        5406.0,
        7413.6,
        34919.0,
    ],
    "amount_pkr_expected": [0.1] * 10,
    "city_shares": {
        "Karachi": 0.0960,
        "Lahore": 0.1075,
        "Islamabad": 0.0982,
        "Rawalpindi": 0.0982,
        "Faisalabad": 0.1035,
        "other": 0.4966,
    },
    "risk_band_shares": {
        "GREEN": 0.7132,
        "AMBER": 0.1812,
        "RED": 0.1056,
    },
}

_PSI_WARN = 0.10
_PSI_ALERT = 0.25
_JSD_WARN = 0.08
_JSD_ALERT = 0.15
_MISSING_WARN = 0.20
_MISSING_ALERT = 0.40


def _normalize_dist(values: Sequence[float]) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    arr = np.clip(arr, 0.0, None)
    total = float(arr.sum())
    if total <= 0.0:
        return np.full(len(arr), 1.0 / len(arr), dtype=float)
    return arr / total


def population_stability_index(expected: Sequence[float], actual: Sequence[float], eps: float = _EPS) -> float:
    """Compute PSI between expected and actual bin proportions with eps smoothing."""
    p = np.asarray(expected, dtype=float) + eps
    q = np.asarray(actual, dtype=float) + eps
    p = p / p.sum()
    q = q / q.sum()
    return float(np.sum((q - p) * np.log(q / p)))


def jensen_shannon_divergence(expected: Sequence[float], actual: Sequence[float], eps: float = _EPS) -> float:
    """Compute base-2 Jensen-Shannon divergence bounded in [0, 1]."""
    p = np.asarray(expected, dtype=float) + eps
    q = np.asarray(actual, dtype=float) + eps
    p = p / p.sum()
    q = q / q.sum()
    m = 0.5 * (p + q)
    kl_pm = float(np.sum(p * np.log2(p / m)))
    kl_qm = float(np.sum(q * np.log2(q / m)))
    jsd = 0.5 * (kl_pm + kl_qm)
    return max(0.0, min(1.0, jsd))


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and not value.strip():
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _canonical_city(city: Any) -> str:
    if _is_missing(city):
        return "other"
    text = str(city).strip().lower()
    for major in _MAJOR_CITIES:
        if text == major.lower():
            return major
    return "other"


def _compute_amount_psi(orders_df: pd.DataFrame, ref: Mapping[str, Any]) -> float | None:
    if orders_df.empty or "amount_pkr" not in orders_df.columns:
        return None
    numeric = pd.to_numeric(orders_df["amount_pkr"], errors="coerce").dropna().to_numpy(dtype=float)
    numeric = numeric[np.isfinite(numeric)]
    if numeric.size == 0:
        return None
    edges = np.asarray(ref["amount_pkr_edges"], dtype=float)
    internal_edges = edges[1:-1]
    bins = np.concatenate(([-np.inf], internal_edges, [np.inf]))
    counts, _ = np.histogram(numeric, bins=bins)
    actual_dist = _normalize_dist(counts)
    expected_dist = _normalize_dist(ref["amount_pkr_expected"])
    return round(population_stability_index(expected_dist, actual_dist), 6)


def _compute_city_jsd(orders_df: pd.DataFrame, ref: Mapping[str, Any]) -> float | None:
    if orders_df.empty or "city" not in orders_df.columns:
        return None
    cities = orders_df["city"].dropna()
    valid = [_canonical_city(c) for c in cities if not _is_missing(c)]
    if not valid:
        return None
    categories = (*_MAJOR_CITIES, "other")
    counts = [sum(1 for c in valid if c == cat) for cat in categories]
    actual_dist = _normalize_dist(counts)
    ref_shares = ref["city_shares"]
    expected_dist = _normalize_dist([float(ref_shares.get(cat, 0.0)) for cat in categories])
    return round(jensen_shannon_divergence(expected_dist, actual_dist), 6)


def _compute_risk_band_jsd(assessments: Sequence[Mapping[str, Any]], ref: Mapping[str, Any]) -> float | None:
    bands = [str(a.get("zone", "")).upper().strip() for a in assessments if a.get("zone")]
    bands = [b for b in bands if b in _RISK_BANDS]
    if not bands:
        return None
    counts = [sum(1 for b in bands if b == band) for band in _RISK_BANDS]
    actual_dist = _normalize_dist(counts)
    ref_shares = ref["risk_band_shares"]
    expected_dist = _normalize_dist([float(ref_shares.get(band, 0.0)) for band in _RISK_BANDS])
    return round(jensen_shannon_divergence(expected_dist, actual_dist), 6)


def _compute_missing_feature_rate(orders_df: pd.DataFrame) -> float:
    if orders_df.empty:
        return 0.0
    missing_rows = 0
    total = len(orders_df)
    for row in orders_df.to_dict(orient="records"):
        if any(_is_missing(row.get(field)) for field in _KEY_RISK_FIELDS):
            missing_rows += 1
    return round(missing_rows / total, 6)


def _normalize_outcomes(outcomes_df: Any) -> list[dict[str, Any]]:
    if outcomes_df is None:
        return []
    if isinstance(outcomes_df, pd.DataFrame):
        if outcomes_df.empty:
            return []
        return outcomes_df.to_dict(orient="records")
    if isinstance(outcomes_df, Mapping):
        return [{"order_id": k, "outcome": v} for k, v in outcomes_df.items()]
    if isinstance(outcomes_df, Sequence) and not isinstance(outcomes_df, (str, bytes)):
        return [dict(item) for item in outcomes_df if isinstance(item, Mapping)]
    return []


def _compute_outcome_metrics(
    assessments: Sequence[Mapping[str, Any]],
    outcomes_df: Any,
) -> dict[str, Any]:
    rows = _normalize_outcomes(outcomes_df)
    if not rows:
        return {
            "source": "no_settled_outcomes",
            "sample_size": 0,
            "tp": 0,
            "fp": 0,
            "fn": 0,
            "tn": 0,
            "precision": None,
            "recall": None,
            "fpr": None,
        }

    zone_by_id = {
        str(a["order_id"]): str(a.get("zone", "")).upper().strip()
        for a in assessments
        if a.get("order_id") is not None
    }

    tp = fp = fn = tn = 0
    for row in rows:
        outcome = str(row.get("outcome", "")).lower().strip()
        if outcome not in _SETTLED_OUTCOMES:
            continue

        pred_positive: bool | None = None
        if row.get("predicted_positive") is not None and not _is_missing(row.get("predicted_positive")):
            pred_positive = bool(row["predicted_positive"])
        elif row.get("decision") is not None and not _is_missing(row.get("decision")):
            pred_positive = str(row["decision"]).upper().strip() != "SHIP"
        elif row.get("zone") is not None and not _is_missing(row.get("zone")):
            pred_positive = str(row["zone"]).upper().strip() in ("AMBER", "RED")
        elif row.get("order_id") is not None and str(row["order_id"]) in zone_by_id:
            pred_positive = zone_by_id[str(row["order_id"])] in ("AMBER", "RED")

        if pred_positive is None:
            continue

        failed = outcome != "delivered"
        if pred_positive and failed:
            tp += 1
        elif pred_positive and not failed:
            fp += 1
        elif not pred_positive and failed:
            fn += 1
        else:
            tn += 1

    sample_size = tp + fp + fn + tn
    if sample_size == 0:
        return {
            "source": "no_settled_outcomes",
            "sample_size": 0,
            "tp": 0,
            "fp": 0,
            "fn": 0,
            "tn": 0,
            "precision": None,
            "recall": None,
            "fpr": None,
        }

    return {
        "source": "settled_outcomes",
        "sample_size": sample_size,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(tp / (tp + fp), 4) if (tp + fp) > 0 else None,
        "recall": round(tp / (tp + fn), 4) if (tp + fn) > 0 else None,
        "fpr": round(fp / (fp + tn), 4) if (fp + tn) > 0 else None,
    }


def _bump_status(current: str, candidate: str) -> str:
    rank = {"ok": 0, "warn": 1, "alert": 2}
    return candidate if rank[candidate] > rank[current] else current


def evaluate_model_health(
    orders_df: pd.DataFrame | None,
    assessments: Sequence[Mapping[str, Any]] | None,
    outcomes_df: Any = None,
    reference: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate feature/prediction drift and settled-outcome performance against a reference profile."""
    ref = dict(DEFAULT_REFERENCE)
    if reference:
        ref.update(reference)

    df = orders_df if isinstance(orders_df, pd.DataFrame) else pd.DataFrame()
    assessed = list(assessments or [])

    amount_psi = _compute_amount_psi(df, ref)
    city_jsd = _compute_city_jsd(df, ref)
    risk_band_jsd = _compute_risk_band_jsd(assessed, ref)
    missing_rate = _compute_missing_feature_rate(df)
    outcome_metrics = _compute_outcome_metrics(assessed, outcomes_df)

    status = "ok"
    alerts: list[str] = []

    if amount_psi is not None:
        if amount_psi >= _PSI_ALERT:
            status = _bump_status(status, "alert")
            alerts.append(f"amount_pkr PSI {amount_psi:.4f} >= {_PSI_ALERT:.2f} (alert)")
        elif amount_psi >= _PSI_WARN:
            status = _bump_status(status, "warn")
            alerts.append(f"amount_pkr PSI {amount_psi:.4f} >= {_PSI_WARN:.2f} (warn)")

    if city_jsd is not None:
        if city_jsd >= _JSD_ALERT:
            status = _bump_status(status, "alert")
            alerts.append(f"city JSD {city_jsd:.4f} >= {_JSD_ALERT:.2f} (alert)")
        elif city_jsd >= _JSD_WARN:
            status = _bump_status(status, "warn")
            alerts.append(f"city JSD {city_jsd:.4f} >= {_JSD_WARN:.2f} (warn)")

    if risk_band_jsd is not None:
        if risk_band_jsd >= _JSD_ALERT:
            status = _bump_status(status, "alert")
            alerts.append(f"risk_band JSD {risk_band_jsd:.4f} >= {_JSD_ALERT:.2f} (alert)")
        elif risk_band_jsd >= _JSD_WARN:
            status = _bump_status(status, "warn")
            alerts.append(f"risk_band JSD {risk_band_jsd:.4f} >= {_JSD_WARN:.2f} (warn)")

    if missing_rate >= _MISSING_ALERT:
        status = _bump_status(status, "alert")
        alerts.append(f"missing_feature_rate {missing_rate:.4f} >= {_MISSING_ALERT:.2f} (alert)")
    elif missing_rate >= _MISSING_WARN:
        status = _bump_status(status, "warn")
        alerts.append(f"missing_feature_rate {missing_rate:.4f} >= {_MISSING_WARN:.2f} (warn)")

    return {
        "status": status,
        "sample_size": int(len(df)),
        "drift": {
            "amount_pkr_psi": amount_psi,
            "city_jsd": city_jsd,
            "risk_band_jsd": risk_band_jsd,
            "missing_feature_rate": missing_rate,
        },
        "reference_benchmark": {
            "model_id": ref["model_id"],
            "version": ref["version"],
            "source": ref["source"],
            **ref["benchmark_metrics"],
        },
        "outcome_metrics": outcome_metrics,
        "alerts": alerts,
    }
