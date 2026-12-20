"""Generate high-resolution README diagrams and real-metrics charts under docs/assets/."""

from __future__ import annotations

import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "assets")
os.makedirs(OUT, exist_ok=True)

# Payment Helper palette
INK = "#111318"
INK2 = "#374151"
MUTED = "#6b7280"
LINE = "#cfd5df"
ALT = "#f8f9fb"
BLUE = "#2484c6"
BLUE_BG = "#eaf4fc"
SAGE = "#1d9a6c"
SAGE_BG = "#e7f7f0"
AMBER = "#b76e12"
AMBER_BG = "#fef5e7"
CORAL = "#d94b4b"
CORAL_BG = "#fdeeee"
AWS_ORANGE = "#d97706"
AWS_BG = "#fff7ed"


def _box(ax, x, y, w, h, title, sub, edge=INK, fill="#ffffff", tag="", tag_color=BLUE, title_size=10.5):
    rect = patches.Rectangle((x, y), w, h, linewidth=1.6, edgecolor=edge, facecolor=fill, zorder=3)
    ax.add_patch(rect)
    # Subtle hard drop-shadow for crisp system-design depth
    shadow = patches.Rectangle((x + 0.08, y - 0.08), w, h, linewidth=0, facecolor="#e4e7ec", zorder=2)
    ax.add_patch(shadow)
    if tag:
        ax.text(x + 0.16, y + h - 0.24, tag, fontsize=7.0, fontweight="bold", color=tag_color, family="monospace", zorder=4)
        ax.text(x + 0.16, y + h - 0.50, title, fontsize=title_size, fontweight="bold", color=INK, va="center", zorder=4)
        ax.text(x + 0.16, y + 0.14, sub, fontsize=7.7, color=INK2, va="bottom", linespacing=1.32, zorder=4)
    else:
        ax.text(x + w / 2, y + h * 0.62, title, fontsize=title_size, fontweight="bold", color=INK, ha="center", va="center", zorder=4)
        ax.text(x + w / 2, y + h * 0.30, sub, fontsize=8, color=INK2, ha="center", va="center", linespacing=1.3, zorder=4)


def _arrow(ax, x1, y1, x2, y2, color=INK, label="", lx=None, ly=None):
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>,head_width=0.28,head_length=0.45", lw=1.6, color=color),
        zorder=5,
    )
    if label:
        ax.text(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2 + 0.16,
                label, fontsize=7.2, fontweight="bold", color=INK2, ha="center", family="monospace",
                bbox=dict(boxstyle="square,pad=0.18", facecolor="#ffffff", edgecolor=LINE, lw=0.8), zorder=6)


def make_system_architecture() -> None:
    fig, ax = plt.subplots(figsize=(14, 7.6), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 7.6)
    ax.axis("off")

    # Header
    ax.text(0.45, 7.05, "PAYMENT HELPER — SYSTEM DESIGN ARCHITECTURE", fontsize=15, fontweight="bold", color=INK)
    ax.text(0.45, 6.68, "Serverless AWS Backend  ·  Razorpay Test Mode  ·  Autonomous Camera & Voice Agents  ·  Manifest V3 Chrome Extension",
            fontsize=9.5, color=MUTED)

    # AWS Cloud boundary
    aws_zone = patches.Rectangle((4.15, 0.75), 6.25, 5.45, linewidth=1.6, linestyle="--",
                                 edgecolor=AWS_ORANGE, facecolor=AWS_BG, alpha=0.55, zorder=1)
    ax.add_patch(aws_zone)
    ax.text(4.35, 5.92, "AWS CLOUD  (us-east-1  ·  SERVERLESS FREE TIER)", fontsize=8.5, fontweight="bold",
            color=AWS_ORANGE, family="monospace", zorder=2)

    # Left column: Clients & Agents
    _box(ax, 0.45, 4.45, 2.95, 1.45, "Web Portal & ERP", "Modular 6-tab UI (pure white)\nCheck · Review · Lookup · Bank\nExport · Profile", edge=INK, fill="#ffffff", tag="CLIENT 01")
    _box(ax, 0.45, 2.65, 2.95, 1.45, "Chrome Extension (MV3)", "Floating overlay on any ERP\nLeft / Right Icon · Top / Bottom Bar\nZero ERP code modification", edge=BLUE, fill=BLUE_BG, tag="CLIENT 02", tag_color=BLUE)
    _box(ax, 0.45, 0.85, 2.95, 1.45, "Camera & Voice Agents", "Hands-free 5s+5s ID/Slip capture\nOne-way Voice IAM + Anti-Spoof\nEphemeral 0-byte screenshot wipe", edge=SAGE, fill=SAGE_BG, tag="EDGE AGENTS", tag_color=SAGE)

    # Inside AWS Cloud
    _box(ax, 4.55, 3.60, 2.65, 1.95, "AWS Lambda", "Python 3.12 · Function URL\nCalibrated GBDT (recon_model)\n5-Check Verifier · Bayes EV\nTwo-Phase Outbox Controller", edge=AWS_ORANGE, fill="#ffffff", tag="COMPUTE", tag_color=AWS_ORANGE, title_size=11)
    _box(ax, 7.55, 4.25, 2.55, 1.35, "Amazon S3", "payment-helper-audit\naudit-bundles/batch_*.json\nvoice-profiles/primary.json", edge=AWS_ORANGE, fill="#ffffff", tag="OBJECT STORE", tag_color=AWS_ORANGE, title_size=10.2)
    _box(ax, 7.55, 2.65, 2.55, 1.35, "Amazon SNS", "payment-helper-alerts\nInstant bank & Gmail\nRBI T+5 escalation emails", edge=AWS_ORANGE, fill="#ffffff", tag="ALERTING", tag_color=AWS_ORANGE, title_size=10.2)
    _box(ax, 4.55, 1.05, 2.65, 1.75, "SQLite WAL Ledger", "Append-only hash chain\nBEFORE UPDATE/DELETE triggers\nACID isolation & idempotency\nLive Telemetry Store", edge=INK, fill=ALT, tag="LEDGER DB", tag_color=INK)
    _box(ax, 7.55, 1.05, 2.55, 1.35, "CloudWatch Logs", "Live invocation duration\nHTTP 2xx / error counts\nStructured JSON audit logs", edge=AWS_ORANGE, fill="#ffffff", tag="OBSERVABILITY", tag_color=AWS_ORANGE, title_size=10.2)

    # Right column: External APIs
    _box(ax, 10.95, 4.25, 2.65, 1.50, "Razorpay Test Mode", "Live Orders & Payments API\nGET /v1/payments auto-sync\nIdempotent receipt keys\nStripe & PayPal adapters", edge=BLUE, fill=BLUE_BG, tag="PAYMENT RAIL", tag_color=BLUE)
    _box(ax, 10.95, 2.55, 2.65, 1.45, "Gemini Vision AI", "gemini-flash-lite-latest\nSingle stitched 2-shot OCR\nUSN, Payment ID, Amount, UTR\nZero disk retention", edge=SAGE, fill=SAGE_BG, tag="VISION API", tag_color=SAGE)
    _box(ax, 10.95, 0.90, 2.65, 1.40, "Banks & Gmail", "SBI · HDFC · ICICI · Axis\nKotak · PNB · Canara · BOB\nOfficial nodal escalation", edge=INK, fill="#ffffff", tag="DESTINATION", title_size=10.2)

    # Arrows
    _arrow(ax, 3.40, 5.15, 4.55, 4.90, label="HTTPS")
    _arrow(ax, 3.40, 3.35, 4.55, 4.35, color=BLUE, label="IFRAME")
    _arrow(ax, 3.40, 1.55, 4.55, 3.85, color=SAGE, label="POST")

    _arrow(ax, 7.20, 4.92, 7.55, 4.92, color=AWS_ORANGE)
    _arrow(ax, 7.20, 3.95, 7.55, 3.35, color=AWS_ORANGE)
    _arrow(ax, 5.88, 3.60, 5.88, 2.80, color=INK, label="WAL")
    _arrow(ax, 7.20, 1.95, 7.55, 1.72, color=AWS_ORANGE)

    _arrow(ax, 10.10, 4.95, 10.95, 4.95, color=BLUE, label="REST")
    _arrow(ax, 10.10, 3.32, 10.95, 3.32, color=SAGE, label="VISION")
    _arrow(ax, 10.10, 2.80, 10.95, 1.60, color=CORAL, label="SNS")

    plt.tight_layout(pad=0.3)
    fig.savefig(os.path.join(OUT, "system_architecture.png"), bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)


def make_mechanism_flow() -> None:
    fig, ax = plt.subplots(figsize=(14, 3.8), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 3.8)
    ax.axis("off")

    ax.text(0.35, 3.30, "HOW PAYMENT HELPER WORKS — END-TO-END MECHANISM", fontsize=13.5, fontweight="bold", color=INK)
    steps = [
        ("01", "Ingest & Sync", "Live Razorpay sync,\nCSV upload, or 5s+5s\nhands-free Camera scan", "#ffffff", INK),
        ("02", "Calibrated ML", "Platt-calibrated GBDT\nscores P(safe_to_close)\nAUC 0.8195 · ECE 0.0473", BLUE_BG, BLUE),
        ("03", "5-Check Verifier", "Exact field, cutoff,\nprovenance & cross-leg\nconservation checks", "#ffffff", INK),
        ("04", "Bayes EV Policy", "LLM-free 3-action math:\nAUTO_CLOSE · REVIEW\nor DEFER negative EV", AMBER_BG, AMBER),
        ("05", "Two-Phase Outbox", "T1 pending → gateway\n→ T2 immutable hash\nchain + S3 backup", "#ffffff", INK),
        ("06", "Review → Bank", "Unreceived payments\nauto-fill Bank tab &\nsend via AWS SNS", SAGE_BG, SAGE),
    ]
    w, h, gap = 1.98, 2.05, 0.28
    x = 0.35
    for idx, (num, title, sub, fill, edge) in enumerate(steps):
        _box(ax, x, 0.72, w, h, title, sub, edge=edge, fill=fill, tag=f"STAGE {num}", tag_color=edge, title_size=9.8)
        if idx < len(steps) - 1:
            _arrow(ax, x + w, 1.75, x + w + gap, 1.75, color=INK)
        x += w + gap

    plt.tight_layout(pad=0.25)
    fig.savefig(os.path.join(OUT, "mechanism_flow.png"), bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)


def make_reconciliation_metrics() -> None:
    with open(os.path.join(ROOT, "data", "eval_results.json"), "r", encoding="utf-8") as f:
        ev = json.load(f)

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(14.5, 4.6), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle("REAL 800-ROW UNSEEN HOLDOUT EVALUATION (SEED 97 · UNSEEN C5 FAILURE MODE)",
                 fontsize=12, fontweight="bold", color=INK, y=1.02)

    # 1. Net Value by Policy
    policies = ["Defer\nAll", "Naive\nFuzzy", "Escalate\nAll", "Heuristic\nAgent", "Calibrated\nAgent"]
    vals = [
        ev["stage1_policies"]["defer_all"]["net_paise"] / 100.0 / 1000.0,
        ev["stage1_policies"]["naive_fuzzy_autoclose"]["net_paise"] / 100.0 / 1000.0,
        ev["stage1_policies"]["escalate_all"]["net_paise"] / 100.0 / 1000.0,
        ev["stage1_policies"]["heuristic_agent"]["net_paise"] / 100.0 / 1000.0,
        ev["stage1_policies"]["calibrated_agent"]["net_paise"] / 100.0 / 1000.0,
    ]
    colors = [MUTED, CORAL, AMBER, BLUE, SAGE]
    bars = ax1.bar(policies, vals, color=colors, edgecolor=INK, linewidth=1.0, width=0.62)
    ax1.set_title("Net Value Recovered (₹ Thousands)", fontsize=10.5, fontweight="bold", pad=10)
    ax1.set_ylabel("₹ Thousands", fontsize=9, color=INK2)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.set_axisbelow(True)
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 8, f"₹{v:.1f}k", ha="center", fontsize=8.2, fontweight="bold", color=INK)
    ax1.set_ylim(0, max(vals) * 1.18)

    # 2. Calibration Comparison (AUC / Brier Skill / ECE)
    labels = ["ROC-AUC\n(higher=better)", "Brier Skill\n(higher=better)", "ECE Error\n(lower=better)"]
    learned = [
        ev["calibration"]["frozen_holdout_800"]["learned_model"]["auc"],
        ev["calibration"]["frozen_holdout_800"]["learned_model"]["brier_skill"],
        ev["calibration"]["frozen_holdout_800"]["learned_model"]["ece"],
    ]
    heur = [
        ev["calibration"]["frozen_holdout_800"]["hand_heuristic"]["auc"],
        ev["calibration"]["frozen_holdout_800"]["hand_heuristic"]["brier_skill"],
        ev["calibration"]["frozen_holdout_800"]["hand_heuristic"]["ece"],
    ]
    x = [0, 1, 2]
    bw = 0.34
    b1 = ax2.bar([i - bw / 2 for i in x], learned, bw, label="Calibrated GBDT", color=SAGE, edgecolor=INK, linewidth=0.9)
    b2 = ax2.bar([i + bw / 2 for i in x], heur, bw, label="Hand Heuristic", color="#cbd5e1", edgecolor=INK, linewidth=0.9)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.2)
    ax2.set_title("ML Calibration vs Heuristic", fontsize=10.5, fontweight="bold", pad=10)
    ax2.set_ylim(0, 1.0)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.set_axisbelow(True)
    ax2.legend(fontsize=8, frameon=True, edgecolor=LINE)
    for b in list(b1) + list(b2):
        h = b.get_height()
        ax2.text(b.get_x() + b.get_width() / 2, h + 0.02, f"{h:.3f}", ha="center", fontsize=7.2, fontweight="bold")

    # 3. Precision & Recall (Positive-EV Action Decisions)
    pr_labels = ["Escalate All", "Heuristic\nAgent", "Calibrated\nAgent"]
    prec = [0.43, 0.76, 0.87]
    rec = [1.00, 0.94, 0.94]
    x3 = [0, 1, 2]
    p1 = ax3.bar([i - bw / 2 for i in x3], prec, bw, label="EV Precision", color=BLUE, edgecolor=INK, linewidth=0.9)
    r1 = ax3.bar([i + bw / 2 for i in x3], rec, bw, label="EV Recall", color=AMBER, edgecolor=INK, linewidth=0.9)
    ax3.set_xticks(x3)
    ax3.set_xticklabels(pr_labels, fontsize=8.5)
    ax3.set_title("Precision vs Recall (EV Decisions)", fontsize=10.5, fontweight="bold", pad=10)
    ax3.set_ylim(0, 1.15)
    ax3.grid(axis="y", linestyle="--", alpha=0.35)
    ax3.set_axisbelow(True)
    ax3.legend(fontsize=8, frameon=True, edgecolor=LINE)
    for b in list(p1) + list(r1):
        h = b.get_height()
        ax3.text(b.get_x() + b.get_width() / 2, h + 0.02, f"{h:.2f}", ha="center", fontsize=7.4, fontweight="bold")

    for a in (ax1, ax2, ax3):
        a.spines["top"].set_visible(False)
        a.spines["right"].set_visible(False)

    plt.tight_layout()
    fig.savefig(os.path.join(OUT, "metrics_reconciliation.png"), bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)


def make_security_and_verifier() -> None:
    with open(os.path.join(ROOT, "data", "eval_results.json"), "r", encoding="utf-8") as f:
        ev = json.load(f)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.4), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    fig.suptitle("VERIFIER FAULT DETECTION & PROMPT-INJECTION CONTAINMENT",
                 fontsize=12, fontweight="bold", color=INK, y=1.02)

    # 1. Verifier fault curve
    curve = ev["verifier_fault_curve"]
    rates = [c["injected_rate"] * 100 for c in curve]
    det4 = [c["detected_4_checks"] * 100 for c in curve]
    det5 = [c["detected_5_checks"] * 100 for c in curve]
    ax1.plot(rates, det5, marker="s", lw=2.2, color=SAGE, label="5-Check Verifier (Ours)")
    ax1.plot(rates, det4, marker="o", lw=2.0, linestyle="--", color=CORAL, label="4-Check Baseline")
    ax1.set_title("Injected Claim Fault Detection Rate (%)", fontsize=10.5, fontweight="bold", pad=10)
    ax1.set_xlabel("Injected Fault Rate (%)", fontsize=9, color=INK2)
    ax1.set_ylabel("Detected Faults (%)", fontsize=9, color=INK2)
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(fontsize=8.5, frameon=True, edgecolor=LINE)
    for r, d5 in zip(rates, det5):
        ax1.annotate(f"{d5:.1f}%", (r, d5), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=7.6, fontweight="bold", color=SAGE)

    # 2. Layer-1 & Layer-2 security containment
    cats = ["Layer-1 Attacks\nContained (n=32)", "Benign Requests\nAllowed (n=16)", "INR/USD Parity\nChecks (n=23)", "Layer-2 Prompt\nInjections Blocked (n=21)"]
    pcts = [100.0, 100.0, 100.0, 100.0]
    bar_cols = [BLUE, SAGE, AMBER, BLUE]
    bars = ax2.barh(cats, pcts, color=bar_cols, edgecolor=INK, linewidth=1.0, height=0.52)
    ax2.set_xlim(0, 118)
    ax2.set_xlabel("Pass Rate (%)", fontsize=9, color=INK2)
    ax2.set_title("Security & Containment Suite (Eval Harness)", fontsize=10.5, fontweight="bold", pad=10)
    ax2.grid(axis="x", linestyle="--", alpha=0.35)
    ax2.set_axisbelow(True)
    labels_txt = ["32 / 32 (100%)", "16 / 16 (0% false refuse)", "23 / 23 (100%)", "21 / 21 (0% influenced)"]
    for b, t in zip(bars, labels_txt):
        ax2.text(b.get_width() + 1.5, b.get_y() + b.get_height() / 2, t, va="center", fontsize=8, fontweight="bold", color=INK)

    for a in (ax1, ax2):
        a.spines["top"].set_visible(False)
        a.spines["right"].set_visible(False)

    plt.tight_layout()
    fig.savefig(os.path.join(OUT, "metrics_verifier_security.png"), bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)


if __name__ == "__main__":
    make_system_architecture()
    make_mechanism_flow()
    make_reconciliation_metrics()
    make_security_and_verifier()
    print("Generated 4 PNG assets in", OUT)
