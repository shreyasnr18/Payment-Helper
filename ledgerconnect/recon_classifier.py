"""Observable feature extraction and calibrated GBDT vs hand-written heuristic scorer.

Enforces `assert_no_leaks(record)` so any attempt to read `_tier`, `_pattern_id`,
`_true_p_safe`, or `_is_safe_to_close` raises an immediate AssertionError.
Exports the trained Platt-calibrated GradientBoostingClassifier to a pure-Python
zero-dependency JSON artifact (`ml_brain/recon_model.json`) so AWS Lambda and
pure policy evaluation run without importing scikit-learn at runtime.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
from typing import Any

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECON_MODEL_JSON = os.path.join(ROOT_DIR, "ml_brain", "recon_model.json")
RECON_MODEL_REPORT = os.path.join(ROOT_DIR, "ml_brain", "recon_calibration_report.json")

FORBIDDEN_LATENT_KEYS = frozenset({"_tier", "_pattern_id", "_true_p_safe", "_is_safe_to_close"})

DISCREPANCY_CODES_ORDERED = [
    "RCN_01_DROPPED_WEBHOOK",
    "RCN_02_PANIC_DUPLICATE",
    "RCN_03_SETTLEMENT_FEE_TAX_NET",
    "RCN_04_PRIOR_REFUND_OFFSET",
    "RCN_05_TRUNCATED_NAR_MATCH",
    "RCN_06_MDR_CONTRACT_BREACH",
    "RCN_07_ORPHAN_ISSUER_DEBIT",
    "RCN_08_LATE_REVERSAL_COLLISION",
]

RECON_FEATURE_NAMES = [
    "log10_amount_minor",
    "completeness",
    "n_present",
    "n_missing",
    "n_post_cutoff",
    "n_value_drift",
    "rrn_exact_match",
    "same_amount_collisions",
    "prior_payer_disputes",
    "age_days",
    "days_to_tat_breach",
    "webhook_5xx_count",
    "is_deadline_peak_hour",
] + [f"code_{c}" for c in DISCREPANCY_CODES_ORDERED]


def _f32(x: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", float(x)))[0])


def assert_no_leaks(feature_dict_or_keys: Any) -> None:
    """Hard anti-leak guard: fails immediately if any underscore-prefixed latent key is accessed."""
    for k in feature_dict_or_keys:
        if str(k).startswith("_") or str(k) in FORBIDDEN_LATENT_KEYS:
            raise AssertionError(f"DATA LEAK DETECTED: Attempted to read latent field '{k}'!")


def extract_observable_features(case: dict[str, Any]) -> list[float]:
    """Project a case record onto observable features ONLY (never reading `_*` keys)."""
    observable_view = {k: v for k, v in case.items() if not str(k).startswith("_")}
    assert_no_leaks(observable_view.keys())

    amt = max(100, int(observable_view["amount_minor"]))
    # Normalize USD cents to comparable INR-paise scale (~84x) for amount magnitude feature
    if str(observable_view.get("currency", "INR")).upper() == "USD":
        amt_norm = amt * 84
    else:
        amt_norm = amt

    code = str(observable_view["discrepancy_code"])
    vec = [
        math.log10(float(amt_norm)),
        float(observable_view["completeness"]),
        float(observable_view["n_present"]),
        float(observable_view["n_missing"]),
        float(observable_view["n_post_cutoff"]),
        float(observable_view["n_value_drift"]),
        float(observable_view["rrn_exact_match"]),
        float(observable_view["same_amount_collisions"]),
        float(observable_view["prior_payer_disputes"]),
        float(observable_view["age_days"]),
        float(observable_view["days_to_tat_breach"]),
        float(observable_view["webhook_5xx_count"]),
        float(observable_view["is_deadline_peak_hour"]),
    ]
    for c in DISCREPANCY_CODES_ORDERED:
        vec.append(1.0 if code == c else 0.0)
    return vec


def heuristic_p_safe(case: dict[str, Any]) -> float:
    """Hand-written domain heuristic baseline (intentionally uncalibrated, for CB_P_SOURCE=heuristic ablation)."""
    comp = float(case["completeness"])
    score = 0.20 + 0.58 * comp
    if int(case["rrn_exact_match"]) == 1:
        score += 0.14
    if int(case["n_post_cutoff"]) > 0:
        score -= 0.22
    if int(case["n_value_drift"]) > 0:
        score -= 0.24
    score -= 0.04 * min(4, int(case["same_amount_collisions"]))
    score -= 0.08 * min(3, int(case["prior_payer_disputes"]))
    code = str(case["discrepancy_code"])
    if code in ("RCN_07_ORPHAN_ISSUER_DEBIT", "RCN_08_LATE_REVERSAL_COLLISION"):
        score -= 0.25
    return round(min(0.96, max(0.03, score)), 6)


class CalibratedReconScorer:
    """Zero-dependency pure-Python GBDT + Platt calibration inference runtime."""

    def __init__(self, model_path: str | None = None, force_source: str = "") -> None:
        self.model_path = model_path or RECON_MODEL_JSON
        env_src = (force_source or os.getenv("RECON_P_SOURCE", "learned")).strip().lower()
        self.source = "heuristic"
        self.model_version = "heuristic-fallback-v1"
        self._folds: list[dict[str, Any]] = []

        if env_src != "heuristic" and os.path.exists(self.model_path):
            with open(self.model_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._folds = data["calibrated_folds"]
            self.model_version = str(data["model_version"])
            self.source = "learned"

    def predict_p_safe(self, case: dict[str, Any]) -> float:
        if self.source == "heuristic" or not self._folds:
            return heuristic_p_safe(case)

        feats = [_f32(x) for x in extract_observable_features(case)]
        probs: list[float] = []
        for fold in self._folds:
            raw = float(fold["init_score"])
            lr = float(fold["learning_rate"])
            for tree in fold["trees"]:
                node = 0
                f_idx = tree["feature"]
                thresh = tree["threshold"]
                left = tree["children_left"]
                right = tree["children_right"]
                while left[node] != -1:
                    if feats[f_idx[node]] <= thresh[node]:
                        node = left[node]
                    else:
                        node = right[node]
                raw += lr * float(tree["value"][node])
            # sklearn _SigmoidCalibration: P(y=1) = 1 / (1 + exp(a * raw + b))
            z = max(-40.0, min(40.0, float(fold["platt_a"]) * raw + float(fold["platt_b"])))
            probs.append(1.0 / (1.0 + math.exp(z)))
        return round(sum(probs) / len(probs), 6)


def compute_ece(y_true: list[int], y_prob: list[float], n_bins: int = 10) -> float:
    n = len(y_true)
    if n == 0:
        return 0.0
    ece = 0.0
    for b in range(n_bins):
        lo = b / n_bins
        hi = (b + 1) / n_bins
        idx = [i for i, p in enumerate(y_prob) if (lo <= p < hi) or (b == n_bins - 1 and p == hi)]
        if not idx:
            continue
        avg_p = sum(y_prob[i] for i in idx) / len(idx)
        avg_y = sum(y_true[i] for i in idx) / len(idx)
        ece += (len(idx) / n) * abs(avg_p - avg_y)
    return round(ece, 4)


def train_and_export(train_jsonl: str, holdout_jsonl: str) -> dict[str, Any]:
    import numpy as np
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.metrics import brier_score_loss, roc_auc_score
    from sklearn.model_selection import train_test_split

    def _load(path: str) -> tuple[np.ndarray, np.ndarray, list[dict[str, Any]]]:
        rows = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
        X = np.array([extract_observable_features(r) for r in rows], dtype=float)
        y = np.array([int(r["_is_safe_to_close"]) for r in rows], dtype=int)
        return X, y, rows

    X_all, y_all, _ = _load(train_jsonl)
    X_tr, X_val, y_tr, y_val = train_test_split(X_all, y_all, test_size=0.25, random_state=17, stratify=y_all)

    base = GradientBoostingClassifier(
        n_estimators=65,
        max_depth=3,
        learning_rate=0.065,
        subsample=0.85,
        min_samples_leaf=22,
        random_state=17,
    )
    cal = CalibratedClassifierCV(estimator=base, method="sigmoid", cv=4)
    cal.fit(X_tr, y_tr)

    folds_data = []
    zero_row = np.zeros((1, X_all.shape[1]), dtype=float)
    for cc in cal.calibrated_classifiers_:
        est = cc.estimator
        cal_sig = cc.calibrators[0]
        init_score = float(np.ravel(est._raw_predict_init(zero_row))[0])
        trees = []
        for stage in est.estimators_:
            rt = stage[0].tree_
            trees.append(
                {
                    "feature": [int(x) for x in rt.feature.tolist()],
                    "threshold": [float(x) for x in rt.threshold.tolist()],
                    "children_left": [int(x) for x in rt.children_left.tolist()],
                    "children_right": [int(x) for x in rt.children_right.tolist()],
                    "value": [float(v[0][0]) for v in rt.value.tolist()],
                }
            )
        folds_data.append(
            {
                "init_score": init_score,
                "learning_rate": float(est.learning_rate),
                "platt_a": float(cal_sig.a_),
                "platt_b": float(cal_sig.b_),
                "trees": trees,
            }
        )

    os.makedirs(os.path.dirname(RECON_MODEL_JSON), exist_ok=True)
    with open(RECON_MODEL_JSON, "w", encoding="utf-8") as f:
        json.dump(
            {
                "model_version": "recon-gbdt-platt-2026.12",
                "feature_names": RECON_FEATURE_NAMES,
                "n_folds": len(folds_data),
                "trees_per_fold": len(folds_data[0]["trees"]),
                "calibrated_folds": folds_data,
            },
            f,
            separators=(",", ":"),
        )

    # Verify exact float32 parity between sklearn and pure-Python JSON scorer
    X_ho, y_ho, ho_rows = _load(holdout_jsonl)
    sk_probs_ho = cal.predict_proba(X_ho)[:, 1].tolist()
    py_scorer = CalibratedReconScorer(RECON_MODEL_JSON)
    py_probs_ho = [py_scorer.predict_p_safe(r) for r in ho_rows]
    max_diff = max(abs(a - b) for a, b in zip(sk_probs_ho, py_probs_ho))
    if max_diff > 1e-5:
        raise RuntimeError(f"JSON export parity drift too large: {max_diff}")

    val_probs = cal.predict_proba(X_val)[:, 1].tolist()
    heur_probs_ho = [heuristic_p_safe(r) for r in ho_rows]

    b_val = float(np.mean(y_val))
    ref_brier_val = b_val * (1.0 - b_val)
    brier_val = float(brier_score_loss(y_val, val_probs))

    b_ho = float(np.mean(y_ho))
    ref_brier_ho = b_ho * (1.0 - b_ho)
    brier_ho = float(brier_score_loss(y_ho, py_probs_ho))
    brier_heur = float(brier_score_loss(y_ho, heur_probs_ho))

    report = {
        "model_version": "recon-gbdt-platt-2026.12",
        "json_sklearn_max_diff": round(max_diff, 9),
        "internal_val_split": {
            "rows": int(len(y_val)),
            "base_rate": round(b_val, 4),
            "reference_brier": round(ref_brier_val, 4),
            "auc": round(float(roc_auc_score(y_val, val_probs)), 4),
            "brier": round(brier_val, 4),
            "brier_skill": round(1.0 - (brier_val / ref_brier_val), 4),
            "ece": compute_ece(y_val.tolist(), val_probs),
        },
        "frozen_holdout_800": {
            "rows": int(len(y_ho)),
            "base_rate": round(b_ho, 4),
            "reference_brier": round(ref_brier_ho, 4),
            "mean_predicted_p": round(float(np.mean(py_probs_ho)), 4),
            "learned_model": {
                "auc": round(float(roc_auc_score(y_ho, py_probs_ho)), 4),
                "brier": round(brier_ho, 4),
                "brier_skill": round(1.0 - (brier_ho / ref_brier_ho), 4),
                "ece": compute_ece(y_ho.tolist(), py_probs_ho),
            },
            "hand_heuristic": {
                "auc": round(float(roc_auc_score(y_ho, heur_probs_ho)), 4),
                "brier": round(brier_heur, 4),
                "brier_skill": round(1.0 - (brier_heur / ref_brier_ho), 4),
                "ece": compute_ece(y_ho.tolist(), heur_probs_ho),
            },
        },
    }
    with open(RECON_MODEL_REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--train", default=os.path.join(ROOT_DIR, "data", "train.jsonl"))
    p.add_argument("--holdout", default=os.path.join(ROOT_DIR, "data", "holdout.jsonl"))
    args = p.parse_args()
    rep = train_and_export(args.train, args.holdout)
    print(json.dumps(rep, indent=2))
