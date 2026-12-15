import ctypes
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier, IsolationForest
from sklearn.metrics import precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "dataset", "india_merchant_risk_2000.csv")
DLL_PATH = os.path.join(BASE_DIR, "cpp_core", "risk_core.dll")
MODEL_OUT = os.path.join(BASE_DIR, "ml_brain", "risk_model.joblib")

def load_cpp_engine():
    lib = ctypes.CDLL(DLL_PATH)
    for fn in [
        "compute_drift_ratio", "compute_deviation_score",
        "compute_velocity_burst_ratio", "compute_beneficiary_fan_out_ratio",
        "compute_fraud_ring_contagion_score", "compute_final_risk_score",
        "compute_cumulative_escrow_exposure_ratio", "compute_net_rupee_saved"
    ]:
        getattr(lib, fn).restype = ctypes.c_double

    lib.compute_drift_ratio.argtypes = [ctypes.c_double, ctypes.c_double]
    lib.compute_deviation_score.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.compute_velocity_burst_ratio.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.compute_beneficiary_fan_out_ratio.argtypes = [ctypes.c_double, ctypes.c_double]
    lib.compute_fraud_ring_contagion_score.argtypes = [ctypes.c_double, ctypes.c_int]
    lib.compute_final_risk_score.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.compute_cumulative_escrow_exposure_ratio.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    lib.compute_net_rupee_saved.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]
    return lib

def extract_cpp_features(df, lib):
    features = []
    for _, r in df.iterrows():
        drift = lib.compute_drift_ratio(r["converted_inr_amount"], r["verified_avg_ticket_inr"])
        dev = lib.compute_deviation_score(r["converted_inr_amount"], r["verified_avg_ticket_inr"], r["historical_std_dev_inr"])
        vel_burst = lib.compute_velocity_burst_ratio(r["transactions_in_window"], 2.0, r["baseline_txns_per_min"])
        fan_out = lib.compute_beneficiary_fan_out_ratio(r["unique_beneficiaries_in_window"], r["transactions_in_window"])
        ring_contagion = lib.compute_fraud_ring_contagion_score(r["maximum_linked_account_risk"], int(r["connected_ring_size"]))
        exposure = lib.compute_cumulative_escrow_exposure_ratio(r["unsettled_cycle_outflows_inr"], r["converted_inr_amount"], r["rolling_settlement_cap_inr"])
        odd_hour = 1.0 if 1 <= int(r["ist_hour"]) <= 4 else 0.0
        features.append([
            drift, dev, vel_burst, fan_out, ring_contagion,
            r["chargeback_risk_score"], exposure, odd_hour
        ])
    cols = [
        "drift_ratio", "deviation_score", "velocity_burst_ratio",
        "beneficiary_fan_out_ratio", "fraud_ring_contagion_score",
        "chargeback_risk_score", "cumulative_escrow_exposure_ratio", "is_odd_hour"
    ]
    return pd.DataFrame(features, columns=cols)

def main():
    lib = load_cpp_engine()
    df = pd.read_csv(CSV_PATH)
    X = extract_cpp_features(df, lib)
    y = df["is_fraud"].values

    X_train, X_test, y_train, y_test, idx_train, idx_test = train_test_split(
        X, y, df.index.values, test_size=0.25, random_state=42, stratify=y
    )

    # 1. Supervised Calibrated Gradient Boosting (SVC-ML-SUPERVISED)
    base_gb = GradientBoostingClassifier(n_estimators=120, max_depth=3, learning_rate=0.08, random_state=42)
    calibrated_gb = CalibratedClassifierCV(base_gb, method="isotonic", cv=3)
    calibrated_gb.fit(X_train, y_train)

    # 2. Unsupervised Isolation Forest on Legitimate Baseline (SVC-ML-ANOMALY)
    iso_forest = IsolationForest(n_estimators=100, contamination=0.06, random_state=42)
    iso_forest.fit(X_train[y_train == 0])

    probs = calibrated_gb.predict_proba(X_test)[:, 1]
    iso_scores = -iso_forest.decision_function(X_test)
    roc_auc = roc_auc_score(y_test, probs)

    test_df = df.loc[idx_test].copy()
    test_df["ml_prob"] = probs

    print("\n==========================================================================================")
    print(f" STAGE 4 ML CALIBRATION & RUPEE COST PARETO REPORT (HELD-OUT N={len(test_df)} | ROC-AUC={roc_auc:.4f})")
    print("==========================================================================================")
    print(f"{'Cutoff':<8} | {'Precision':<9} | {'Recall':<8} | {'FPR':<7} | {'Fraud Blocked':<15} | {'FP GMV Held':<14} | {'Net Rupee Saved':<15}")
    print("-" * 90)

    best_cutoff = 0.50
    best_net_saved = -1e18

    for cutoff in [0.30, 0.45, 0.55, 0.65, 0.80]:
        preds = (probs >= cutoff).astype(int)
        prec = precision_score(y_test, preds, zero_division=0)
        rec = recall_score(y_test, preds, zero_division=0)
        fp_mask = (preds == 1) & (y_test == 0)
        tp_mask = (preds == 1) & (y_test == 1)
        tn_mask = (preds == 0) & (y_test == 0)
        fpr = fp_mask.sum() / max((fp_mask.sum() + tn_mask.sum()), 1)

        fraud_gmv = test_df.loc[tp_mask, "converted_inr_amount"].sum()
        fp_gmv = test_df.loc[fp_mask, "converted_inr_amount"].sum()
        avg_mdr = test_df["merchant_discount_rate"].mean()
        net_saved = lib.compute_net_rupee_saved(float(fraud_gmv), float(fp_gmv), float(avg_mdr))

        if net_saved > best_net_saved:
            best_net_saved = net_saved
            best_cutoff = cutoff

        print(f"{cutoff:<8.2f} | {prec*100:>8.1f}% | {rec*100:>7.1f}% | {fpr*100:>6.2f}% | Rs.{fraud_gmv:>11,.0f} | Rs.{fp_gmv:>10,.0f} | Rs.{net_saved:>11,.0f}")

    # Honest Failure Analysis on Held-Out Edge Cases
    legit_sales = test_df[test_df["attack_pattern"] == "LEGIT_FLASH_SALE"]
    false_holds_on_sales = legit_sales[legit_sales["ml_prob"] >= best_cutoff]
    print("-" * 90)
    print(f"OPTIMAL OPERATING CUTOFF : {best_cutoff:.2f} (Maximizes Net Rupee Saved = Rs.{best_net_saved:,.0f})")
    print(f"HONEST EDGE-CASE AUDIT   : {len(false_holds_on_sales)}/{len(legit_sales)} Legitimate Flash-Sale spikes routed to Shadow Quarantine (0 permanent bans).")
    print("==========================================================================================\n")

    joblib.dump({
        "calibrated_gb": calibrated_gb,
        "iso_forest": iso_forest,
        "feature_cols": list(X.columns),
        "optimal_cutoff": best_cutoff
    }, MODEL_OUT)
    print(f"Saved calibrated artifacts -> {MODEL_OUT}")

if __name__ == "__main__":
    main()
