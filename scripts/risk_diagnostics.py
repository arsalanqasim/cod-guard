"""Offline policy diagnostics. Never change the deployed model or threshold."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/app"))
from train_model import THRESHOLDS, evaluate, feature_frame, fit_and_evaluate, policy_flags, split_benchmark


def calibration(y, p):
    bins = []
    for i in range(10):
        mask = np.minimum(9, np.floor(p * 10)) == i
        if mask.any():
            bins.append({"decile": i, "orders": int(mask.sum()), "mean_score": float(p[mask].mean()),
                         "observed": float(y[mask].mean())})
    return bins


def select(rows, fp, fn):
    return min(rows, key=lambda r: (fp*r["fp"] + fn*r["fn"], r["fp_rate"] + r["fn_rate"]))


def analyze(df):
    bundle, report = fit_and_evaluate(df)
    _, validation, test, _ = split_benchmark(df)

    def predict(frame):
        return bundle["model"].predict_proba(feature_frame(frame, bundle["columns"]))[:, 1]

    def score(frame, prob, threshold):
        return evaluate(frame.label_failed, policy_flags(frame.to_dict("records"), prob, threshold))

    vp = predict(validation)
    grid = [dict(threshold=t, **score(validation, vp, t)) for t in THRESHOLDS]
    policies = [(fp, fn, select(grid, fp, fn)["threshold"])
                for fp, fn in [(900, 325), (450, 650), (225, 1300)]]
    p = predict(test)
    y = test.label_failed.to_numpy()
    precision, recall, thresholds = precision_recall_curve(y, p)
    profiles = []
    for fp, fn, t in policies:
        metrics = score(test, p, t)
        profiles.append(dict(fp_cost=fp, fn_cost=fn, threshold=t, precision=metrics["precision"],
                             recall=metrics["recall"], fp=metrics["fp"], fn=metrics["fn"],
                             scenario_cost=metrics["fp"]*fp + metrics["fn"]*fn))
    shifted = test.copy()
    shifted["address_has_landmark"] = 0
    shifted["address_words"] = shifted.address_words.clip(upper=3)
    perturbed = predict(shifted)
    return dict(model=bundle["model_name"], test_ids_sha256=report["split"]["test_ids_sha256"],
                profiles=profiles, rules=report["baselines"]["rules_only_two_signal_policy"],
                brier=brier_score_loss(y, p), calibration=calibration(y, p),
                average_precision=average_precision_score(y, p),
                pr_curve=[dict(threshold=float(t), precision=float(a), recall=float(b))
                          for t, a, b in zip(thresholds, precision, recall)],
                missing_address_detail=score(shifted, perturbed, bundle["threshold"]))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        result = analyze(pd.read_csv(ROOT / "data/benchmark_orders.csv"))
    path = ROOT / "reports/commercial-readiness/risk_diagnostics.json"
    path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print({k: v for k, v in result.items() if k not in {"calibration", "pr_curve"}})
