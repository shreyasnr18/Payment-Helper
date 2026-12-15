import ctypes
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier, IsolationForest
from sklearn.metrics import average_precision_score, precision_score, recall_score
from sklearn.model_selection import train_test_split

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "dataset", "india_merchant_risk_2000.csv")
DLL_PATH = os.path.join(BASE_DIR, "cpp_core", "risk_core.dll")
MODEL_OUT = os.path.join(BASE_DIR, "ml_brain", "risk_model.joblib")

def load_cpp_features(df: pd.DataFrame) -> pd.DataFrame:
    lib = ctypes.CDLL(DLL_PATH)
    lib.compute_drift_ratio.argtypes = [ctypes.c_double, ctypes.c_double]
    lib.compute_drift_ratio.restype = ctypes.c_double
    lib.compute_deviation_score.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.compute_deviation_score.restype = ctypes.c_double
    lib.compute_final_risk_score.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.compute_final_risk_score.restype = ctypes.c_double

    drifts, devs, ring_scores, vel_ratios, rule_scores = [], [], [], [], []
    for _, r in df.iterrows():
        amt = float(r["current_transaction_amount"])
        avg = float(r["verified_average_ticket_size"])
        std = float(r["historical_standard_deviation"])
        base_tpm = float(r["baseline_transactions_per_minute"])
        txns = float(r["transactions_in_window"])
        ring_sz = int(r["connected_ring_size"])
        ring_max = float(r["maximum_linked_account_risk"])
        tamper = float(r["document_tamper_score"])

        d = lib.compute_drift_ratio(amt, avg)
        z = lib.compute_deviation_score(amt, avg, std)
        vel = (txns / 2.0) / max(base_tpm, 0.1)
        ring = 0.0 if ring_sz <= 1 else ring_max * (1.0 - (1.0 / ring_sz))
        vel_score = min(vel * 12.0, 100.0)
        final_rule = lib.compute_final_risk_score(tamper, ring, vel_score)

        drifts.append(d)
        devs.append(z)
        vel_ratios.append(vel)
        ring_scores.append(ring)
        rule_scores.append(final_rule)

    feat_df = pd.DataFrame({
        "drift_ratio": drifts,
        "deviation_score": devs,
        "velocity_burst_ratio": vel_ratios,
        "fraud_ring_contagion_score": ring_scores,
        "document_tamper_score": df["document_tamper_score"].astype(float),
        "cpp_final_risk_score": rule_scores,
        "odd_hour_flag": df["ist_hour"].apply(lambda h: 1.0 if 1 <= int(h) <= 4 else 0.0),
    })
    return feat_df

def train():
    df = pd.read_csv(CSV_PATH)
    X = load_cpp_features(df)
    y = df["is_fraud"].astype(int).values

    X_train, X_test, y_train, y_test, df_train, df_test = train_test_split(
        X, y, df, test_size=0.25, random_state=42, stratify=y
    )

    base_gb = GradientBoostingClassifier(n_estimators=120, max_depth=3, learning_rate=0.06, random_state=42)
    calibrated_gb = CalibratedClassifierCV(base_gb, method="isotonic", cv=3)
    calibrated_gb.fit(X_train, y_train)

    iso_forest = IsolationForest(n_estimators=120, contamination=0.065, random_state=42)
    iso_forest.fit(X_train[y_train == 0])

    probs = calibrated_gb.predict_proba(X_test)[:, 1]
    pr_auc = average_precision_score(y_test, probs)

    print("\n==========================================================================================")
    print(f" HELD-OUT ML EVALUATION (N = {len(y_test)} UNSEEN PAYOUTS | PR-AUC = {pr_auc:.4f})")
    print("==========================================================================================")
    print(f"{'Cutoff':>6} | {'Precision':>9} | {'Recall':>8} | {'FPR':>7} | {'Fraud Saved':>13} | {'FP MDR Cost':>12} | {'Net Saved':>13}")
    print("-" * 90)

    for cutoff in [0.25, 0.35, 0.50, 0.65]:
        preds = (probs >= cutoff).astype(int)
        prec = precision_score(y_test, preds, zero_division=0) * 100.0
        rec = recall_score(y_test, preds, zero_division=0) * 100.0
        fp_mask = (preds == 1) & (y_test == 0)
        tn_mask = (preds == 0) & (y_test == 0)
        tp_mask = (preds == 1) & (y_test == 1)
        fpr = (fp_mask.sum() / max((fp_mask.sum() + tn_mask.sum()), 1)) * 100.0

        fraud_saved = df_test.loc[tp_mask, "current_transaction_amount"].sum()
        fp_mdr_cost = (df_test.loc[fp_mask, "current_transaction_amount"] * df_test.loc[fp_mask, "merchant_discount_rate"]).sum()
        net_saved = fraud_saved - fp_mdr_cost
        print(f"{cutoff:>6.2f} | {prec:>8.1f}% | {rec:>7.1f}% | {fpr:>6.2f}% | Rs.{fraud_saved:>10,.0f} | Rs.{fp_mdr_cost:>9,.0f} | Rs.{net_saved:>10,.0f}")

    print("==========================================================================================\n")

    bundle = {
        "calibrated_gb": calibrated_gb,
        "iso_forest": iso_forest,
        "feature_cols": list(X.columns),
        "recommended_cutoff": 0.35,
    }
    joblib.dump(bundle, MODEL_OUT)
    print(f"Saved calibrated ML Brain -> {MODEL_OUT}")

if __name__ == "__main__":
    train()
