import ast
import contextlib
import glob
import io
import os
import nbformat
import pandas as pd

pd.set_option("display.max_columns", 20)
pd.set_option("display.width", 140)

os.chdir("notebooks")

# Rebuild 03_weighted_quarantine_cost_optimizer.ipynb cleanly via nbformat
nb3 = nbformat.v4.new_notebook()
nb3.cells = [
    nbformat.v4.new_markdown_cell(
        "# Strategy 3: Min-Max Normalized, Policy-Weighted & Cost-Calibrated Quarantine Switch\n"
        "**SettleHold - Pre-Settlement Payout Quarantine Switch (Razorpay Track 02: AI Risk)**\n\n"
        "### Business & Risk Economics Objective\n"
        "1. **Min-Max Normalization (`0.0 to 1.0`)** across 5 financial & graph risk signals, using **Inverse Normalization (`1.0 - normalized`)** on `merchant_discount_rate` so high-margin partner merchants are protected against false holds.\n"
        "2. **Business Risk Weights** (`0.30 Ring Contagion + 0.25 Velocity Burst + 0.20 Drift Ratio + 0.15 Tamper Score + 0.10 Inverse MDR`).\n"
        "3. **C++17 Vendor Policy Tier Cutoffs** (`HIGH_RISK = 48.0`, `STANDARD = 62.0`, `FESTIVE_RETAIL = 74.0`) + **Calibrated GradientBoosting ML Brain (`risk_model.joblib`)**.\n"
        "4. **Net Rupee Saved Pareto Table** (`Fraud Volume Quarantined - False Positive MDR Margin Lost`)."
    ),
    nbformat.v4.new_code_cell(
        "import ctypes\n"
        "import os\n"
        "import joblib\n"
        "import numpy as np\n"
        "import pandas as pd\n\n"
        "BASE_DIR = os.path.abspath('..')\n"
        "DLL_PATH = os.path.join(BASE_DIR, 'cpp_core', 'risk_core.dll')\n"
        "CSV_PATH = os.path.join(BASE_DIR, 'dataset', 'india_merchant_risk_2000.csv')\n"
        "MODEL_PATH = os.path.join(BASE_DIR, 'ml_brain', 'risk_model.joblib')\n\n"
        "lib = ctypes.CDLL(DLL_PATH)\n"
        "lib.compute_drift_ratio.argtypes = [ctypes.c_double, ctypes.c_double]\n"
        "lib.compute_drift_ratio.restype = ctypes.c_double\n"
        "lib.compute_deviation_score.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]\n"
        "lib.compute_deviation_score.restype = ctypes.c_double\n"
        "lib.compute_final_risk_score.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.c_double]\n"
        "lib.compute_final_risk_score.restype = ctypes.c_double\n"
        "lib.cpp_get_policy_cutoff.argtypes = [ctypes.c_char_p]\n"
        "lib.cpp_get_policy_cutoff.restype = ctypes.c_double\n\n"
        "df = pd.read_csv(CSV_PATH)\n"
        "ml_bundle = joblib.load(MODEL_PATH)\n"
        "print('Loaded C++17 DLL & Calibrated ML Bundle:', ml_bundle['feature_cols'])"
    ),
    nbformat.v4.new_markdown_cell(
        "### Step 1: Compute Raw Signals & Apply Min-Max Normalization (`0 to 1` Scale)"
    ),
    nbformat.v4.new_code_cell(
        "df['drift_ratio'] = df.apply(lambda r: lib.compute_drift_ratio(float(r['current_transaction_amount']), float(r['verified_average_ticket_size'])), axis=1)\n"
        "df['deviation_score'] = df.apply(lambda r: lib.compute_deviation_score(float(r['current_transaction_amount']), float(r['verified_average_ticket_size']), float(r['historical_standard_deviation'])), axis=1)\n"
        "df['velocity_burst_ratio'] = (df['transactions_in_window'] / 2.0) / df['baseline_transactions_per_minute'].clip(lower=0.1)\n"
        "df['fraud_ring_contagion_score'] = df.apply(lambda r: 0.0 if r['connected_ring_size'] <= 1 else float(r['maximum_linked_account_risk']) * (1.0 - (1.0 / float(r['connected_ring_size']))), axis=1)\n"
        "df['cpp_final_risk_score'] = df.apply(lambda r: lib.compute_final_risk_score(float(r['document_tamper_score']), float(r['fraud_ring_contagion_score']), min(float(r['velocity_burst_ratio']) * 12.0, 100.0)), axis=1)\n"
        "df['odd_hour_flag'] = df['ist_hour'].apply(lambda h: 1.0 if 1 <= int(h) <= 4 else 0.0)\n\n"
        "norm_cols = ['fraud_ring_contagion_score', 'velocity_burst_ratio', 'drift_ratio', 'document_tamper_score', 'merchant_discount_rate']\n"
        "for col in norm_cols:\n"
        "    col_min, col_max = df[col].min(), df[col].max()\n"
        "    scaled = (df[col] - col_min) / max(col_max - col_min, 1e-9)\n"
        "    df[f'{col}_norm'] = (1.0 - scaled).round(4) if col == 'merchant_discount_rate' else scaled.round(4)\n\n"
        "df[['event_id', 'merchant_id'] + [f'{c}_norm' for c in norm_cols]].head(10)"
    ),
    nbformat.v4.new_markdown_cell(
        "### Step 2: Weighted Economic Risk Score + C++17 Vendor Policy Tier Cutoffs"
    ),
    nbformat.v4.new_code_cell(
        "weights = {\n"
        "    'fraud_ring_contagion_score_norm': 0.30,\n"
        "    'velocity_burst_ratio_norm': 0.25,\n"
        "    'drift_ratio_norm': 0.20,\n"
        "    'document_tamper_score_norm': 0.15,\n"
        "    'merchant_discount_rate_norm': 0.10,\n"
        "}\n\n"
        "df['weighted_economic_risk'] = sum(df[col] * w for col, w in weights.items()).round(4)\n"
        "df['policy_cutoff_score'] = df['category_policy'].apply(lambda c: lib.cpp_get_policy_cutoff(str(c).encode()))\n\n"
        "X_features = df[ml_bundle['feature_cols']]\n"
        "df['ml_fraud_probability'] = ml_bundle['calibrated_gb'].predict_proba(X_features)[:, 1].round(4)\n"
        "df['blended_risk_100'] = ((0.60 * df['ml_fraud_probability'] * 100.0) + (0.40 * df['weighted_economic_risk'] * 100.0)).round(2)\n"
        "df['final_switch_action'] = df.apply(lambda r: 'SHADOW_QUARANTINE' if r['blended_risk_100'] >= r['policy_cutoff_score'] else 'CLEARED_FOR_SETTLEMENT', axis=1)\n\n"
        "df[['event_id', 'merchant_id', 'category_policy', 'policy_cutoff_score', 'current_transaction_amount', 'ml_fraud_probability', 'blended_risk_100', 'attack_pattern', 'final_switch_action']].head(15)"
    ),
    nbformat.v4.new_markdown_cell(
        "### Step 3: Net Rupee Saved vs. False-Positive MDR Cost Summary Across Policy Tiers"
    ),
    nbformat.v4.new_code_cell(
        "summary_rows = []\n"
        "for policy_tier, grp in df.groupby('category_policy'):\n"
        "    tp = grp[(grp['final_switch_action'] == 'SHADOW_QUARANTINE') & (grp['is_fraud'] == 1)]\n"
        "    fp = grp[(grp['final_switch_action'] == 'SHADOW_QUARANTINE') & (grp['is_fraud'] == 0)]\n"
        "    fraud_saved = tp['current_transaction_amount'].sum()\n"
        "    fp_mdr_loss = (fp['current_transaction_amount'] * fp['merchant_discount_rate']).sum()\n"
        "    summary_rows.append({\n"
        "        'Vendor Policy Tier': policy_tier,\n"
        "        'C++17 Cutoff': grp['policy_cutoff_score'].iloc[0],\n"
        "        'Total Payouts': len(grp),\n"
        "        'Fraud Quarantined (TP)': len(tp),\n"
        "        'False Holds (FP)': len(fp),\n"
        "        'Fraud Volume Saved (INR)': round(fraud_saved, 2),\n"
        "        'FP MDR Margin Lost (INR)': round(fp_mdr_loss, 2),\n"
        "        'Net Rupee Saved (INR)': round(fraud_saved - fp_mdr_loss, 2),\n"
        "    })\n"
        "pd.DataFrame(summary_rows)"
    )
]
nbformat.write(nb3, "03_weighted_quarantine_cost_optimizer.ipynb")

# Now execute all 3 notebooks and save inline HTML & text outputs
for filename in sorted(glob.glob("*.ipynb")):
    nb = nbformat.read(filename, as_version=4)
    namespace = {}
    for idx, cell in enumerate(nb.cells):
        if cell.cell_type != "code":
            continue
        buf = io.StringIO()
        tree = ast.parse(cell.source, mode="exec")
        result = None
        with contextlib.redirect_stdout(buf):
            if tree.body and isinstance(tree.body[-1], ast.Expr):
                last_expr = ast.Expression(tree.body.pop().value)
                exec(compile(tree, filename, "exec"), namespace)
                result = eval(compile(last_expr, filename, "eval"), namespace)
            else:
                exec(compile(tree, filename, "exec"), namespace)

        outputs = []
        if buf.getvalue():
            outputs.append(nbformat.v4.new_output("stream", name="stdout", text=buf.getvalue()))
        if result is not None:
            data = {"text/plain": repr(result)}
            if hasattr(result, "_repr_html_"):
                data["text/html"] = result._repr_html_()
            outputs.append(nbformat.v4.new_output("execute_result", execution_count=idx + 1, data=data))

        cell.outputs = outputs
        cell.execution_count = idx + 1

    nbformat.write(nb, filename)
    print(f"Executed & saved: {filename}")
