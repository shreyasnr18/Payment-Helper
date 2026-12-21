"""Generate a clean, flat, large-text pipeline system design diagram (zero 3D effects)."""

from __future__ import annotations

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "assets", "system_architecture.png")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

INK = "#111318"
INK2 = "#374151"
MUTED = "#6b7280"
LINE = "#cbd5e1"
BLUE = "#1d6fa5"
BLUE_BG = "#eff6fc"
SAGE = "#157a55"
SAGE_BG = "#edf8f3"
AMBER = "#b45309"
AMBER_BG = "#fff7ed"
ALT = "#f8fafc"


def draw_box(ax, x, y, w, h, step, title, body, edge=INK, fill="#ffffff", tag_color=BLUE):
    rect = patches.Rectangle((x, y), w, h, linewidth=2.2, edgecolor=edge, facecolor=fill, zorder=2)
    ax.add_patch(rect)
    ax.text(x + 0.25, y + h - 0.36, step, fontsize=11, fontweight="bold", color=tag_color, family="monospace", zorder=3)
    ax.text(x + 0.25, y + h - 0.82, title, fontsize=15.5, fontweight="bold", color=INK, va="center", zorder=3)
    ax.text(x + 0.25, y + 0.25, body, fontsize=11.5, color=INK2, va="bottom", linespacing=1.42, zorder=3)


def draw_arrow(ax, x1, y1, x2, y2, color=INK):
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>,head_width=0.42,head_length=0.6", lw=2.6, color=color),
        zorder=4,
    )


def main() -> None:
    fig, ax = plt.subplots(figsize=(18, 9.6), dpi=160)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 18)
    ax.set_ylim(0, 9.6)
    ax.axis("off")

    # Title
    ax.text(0.5, 9.0, "Payment Helper — System Design Pipeline", fontsize=22, fontweight="bold", color=INK)
    ax.text(0.5, 8.48, "Flat end-to-end architecture across AWS Lambda, S3, SNS, Razorpay Test Mode, Gemini Vision, and Chrome MV3",
            fontsize=12.5, color=MUTED)

    # Row 1: Main Reconciliation Pipeline (left -> right)
    ax.text(0.5, 7.65, "MAIN RECONCILIATION PIPELINE", fontsize=11.5, fontweight="bold", color=BLUE, family="monospace")

    y1, h1, w1, gap = 4.95, 2.45, 3.85, 0.55
    x1 = 0.5
    draw_box(ax, x1, y1, w1, h1, "STAGE 1  ·  INPUT", "Client & Rails",
             "• Web UI / Chrome MV3\n• Razorpay Test Mode\n• CSV / Manual Entry\n• IST Date & Time", edge=INK, fill=ALT, tag_color=INK)

    x2 = x1 + w1 + gap
    draw_box(ax, x2, y1, w1, h1, "STAGE 2  ·  AWS LAMBDA", "Score & Verify",
             "• Calibrated GBDT\n• P(safe_to_close)\n• 5-Check Verifier\n• Exact Field Match", edge=AMBER, fill=AMBER_BG, tag_color=AMBER)

    x3 = x2 + w1 + gap
    draw_box(ax, x3, y1, w1, h1, "STAGE 3  ·  POLICY", "Bayes EV Decision",
             "• LLM-Free Math\n• HMAC Mandate\n• AUTO_CLOSE\n• REVIEW or DEFER", edge=BLUE, fill=BLUE_BG, tag_color=BLUE)

    x4 = x3 + w1 + gap
    draw_box(ax, x4, y1, w1, h1, "STAGE 4  ·  OUTBOX", "Ledger & AWS S3",
             "• Two-Phase Outbox\n• SQLite WAL Chain\n• SHA-256 Triggers\n• S3 Audit Bundles", edge=SAGE, fill=SAGE_BG, tag_color=SAGE)

    draw_arrow(ax, x1 + w1, y1 + h1 / 2, x2, y1 + h1 / 2, INK)
    draw_arrow(ax, x2 + w1, y1 + h1 / 2, x3, y1 + h1 / 2, AMBER)
    draw_arrow(ax, x3 + w1, y1 + h1 / 2, x4, y1 + h1 / 2, BLUE)

    # Row 2: Two Edge Agents + Bank Escalation
    ax.text(0.5, 3.85, "AUTONOMOUS AGENTS  &  BANK ESCALATION FLOW", fontsize=11.5, fontweight="bold", color=SAGE, family="monospace")

    y2, h2 = 1.25, 2.35
    draw_box(ax, x1, y2, w1, h2, "CAMERA AGENT", "2-Shot Vision OCR",
             "• 5s ID + 5s Slip\n• Gemini Flash Lite\n• Ephemeral Wipe\n• 0 Bytes Retained", edge=SAGE, fill=SAGE_BG, tag_color=SAGE)

    draw_box(ax, x2, y2, w1, h2, "VOICE AGENT", "One-Way Voice IAM",
             "• Speaker Print Lock\n• Anti-Spoof Gate\n• Sick-Voice Grace\n• Voice RAG Routing", edge=BLUE, fill=BLUE_BG, tag_color=BLUE)

    draw_box(ax, x3, y2, w1, h2, "REVIEW TAB", "Bank Receipt Check",
             "• Reached Bank?\n• Not Reached Flag\n• Forward → Button\n• Zero Guesswork", edge=INK, fill=ALT, tag_color=INK)

    draw_box(ax, x4, y2, w1, h2, "BANK + AWS SNS", "Nodal Escalation",
             "• Auto-Typed Form\n• RBI T+5 Notice\n• SNS Email Alert\n• CloudWatch Logs", edge=AMBER, fill=AMBER_BG, tag_color=AMBER)

    # Vertical connections from agents up into Stage 1/2, and Stage 4 down into Review -> Bank
    draw_arrow(ax, x1 + w1 / 2, y2 + h2, x1 + w1 / 2, y1, SAGE)
    draw_arrow(ax, x2 + w1 / 2, y2 + h2, x2 + w1 / 2, y1, BLUE)
    draw_arrow(ax, x4 + w1 / 2, y1, x3 + w1 / 2, y2 + h2, INK)
    draw_arrow(ax, x3 + w1, y2 + h2 / 2, x4, y2 + h2 / 2, AMBER)

    # Footer bar
    foot = patches.Rectangle((0.5, 0.32), 17.0, 0.56, linewidth=1.4, edgecolor=LINE, facecolor=ALT, zorder=2)
    ax.add_patch(foot)
    ax.text(9.0, 0.60, "AWS Region: us-east-1  |  Lambda (Python 3.12)  ·  Amazon S3 (payment-helper-audit)  ·  Amazon SNS (payment-helper-alerts)  ·  CloudWatch Logs",
            fontsize=11, fontweight="bold", color=INK2, ha="center", va="center", family="monospace", zorder=3)

    plt.tight_layout(pad=0.25)
    fig.savefig(OUT, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print("Saved flat pipeline diagram ->", OUT)


if __name__ == "__main__":
    main()
