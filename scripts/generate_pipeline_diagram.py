"""Generate vertical flowchart system design diagram matching clean single-spine pipeline style."""

from __future__ import annotations

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "assets", "system_architecture.png")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

# Distinct color palette: Slate + Steel Blue + Warm Amber
INK = "#111827"
SUB = "#4b5563"
ARROW = "#64748b"

NEUTRAL_BG = "#f8fafc"
NEUTRAL_BD = "#94a3b8"

BLUE_BG = "#eff6fc"
BLUE_BD = "#2484c6"
BLUE_TXT = "#164e78"

AMBER_BG = "#fff7ed"
AMBER_BD = "#d97706"
AMBER_TXT = "#92400e"

TEAL_BG = "#f0fdfa"
TEAL_BD = "#0d9488"
TEAL_TXT = "#115e59"


def rbox(ax, cx, cy, w, h, title, subtitle="", bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=12.5, sub_fs=9.6, lines=None):
    box = FancyBboxPatch(
        (cx - w / 2, cy - h / 2), w, h,
        boxstyle="round,pad=0.04,rounding_size=0.14",
        linewidth=1.5, edgecolor=bd, facecolor=bg, zorder=3,
    )
    ax.add_patch(box)
    if lines:
        ax.text(cx, cy + h / 2 - 0.36, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tcol, zorder=4)
        body = "\n".join(lines)
        ax.text(cx, cy - 0.16, body, ha="center", va="center", fontsize=sub_fs, color=scol, linespacing=1.55, zorder=4)
    elif subtitle:
        ax.text(cx, cy + 0.16, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tcol, zorder=4)
        ax.text(cx, cy - 0.22, subtitle, ha="center", va="center", fontsize=sub_fs, color=scol, zorder=4)
    else:
        ax.text(cx, cy, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tcol, zorder=4)


def down_arrow(ax, x, y1, y2):
    ax.annotate("", xy=(x, y2), xytext=(x, y1),
                arrowprops=dict(arrowstyle="-|>,head_width=0.22,head_length=0.32", lw=1.4, color=ARROW), zorder=2)


def side_line(ax, x1, y1, x2, y2):
    ax.plot([x1, x2], [y1, y2], lw=1.3, color=ARROW, zorder=2)


def main() -> None:
    fig, ax = plt.subplots(figsize=(11.5, 13.8), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 14.2)
    ax.axis("off")

    cx = 6.0
    mw = 4.6

    # Top Input
    rbox(ax, cx, 13.15, 3.8, 0.95, "Payment Input", "Razorpay Test Mode · CSV · Manual",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB)
    down_arrow(ax, cx, 12.63, 12.02)

    # Stage 1 (with left side box)
    rbox(ax, cx, 11.45, mw, 1.05, "Stage 1 · Score & Triage", "Calibrated GBDT → P(safe_to_close)",
         bg=BLUE_BG, bd=BLUE_BD, tcol=BLUE_TXT, scol=BLUE_TXT)
    rbox(ax, 1.95, 11.45, 2.8, 1.05, "Edge Agents", "Camera (0-byte wipe) · Voice IAM",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=11.2, sub_fs=8.5)
    side_line(ax, 3.39, 11.45, cx - mw / 2 - 0.04, 11.45)
    down_arrow(ax, cx, 10.88, 10.28)

    # Stage 2 (with right side box)
    rbox(ax, cx, 9.70, mw, 1.05, "Stage 2 · Retrieve Rules", "Lookup discrepancy code (no LLM)",
         bg=AMBER_BG, bd=AMBER_BD, tcol=AMBER_TXT, scol=AMBER_TXT)
    rbox(ax, 10.05, 9.70, 2.8, 1.05, "Rulebook", "RBI/2019-20/67 · T+5 Rules",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=11.2, sub_fs=8.8)
    side_line(ax, cx + mw / 2 + 0.04, 9.70, 8.61, 9.70)
    down_arrow(ax, cx, 9.13, 8.53)

    # Stage 3 (with right side box)
    rbox(ax, cx, 7.95, mw, 1.05, "Stage 3 · Extract & Draft", "Structured claims from source records",
         bg=BLUE_BG, bd=BLUE_BD, tcol=BLUE_TXT, scol=BLUE_TXT)
    rbox(ax, 10.05, 7.95, 2.8, 1.05, "Gemini Vision", "2-Shot ID + Slip OCR",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=11.2, sub_fs=8.8)
    side_line(ax, cx + mw / 2 + 0.04, 7.95, 8.61, 7.95)
    down_arrow(ax, cx, 7.38, 6.78)

    # Stage 4 (tall verifier box)
    rbox(ax, cx, 5.50, mw, 2.40, "Stage 4 · 5-Check Verifier",
         bg=TEAL_BG, bd=TEAL_BD, tcol=TEAL_TXT, scol=TEAL_TXT,
         lines=[
             "1. Artifact exists in source",
             "2. Kind matches claim assertion",
             "3. Timestamp predates cutoff",
             "4. Copied value matches exactly",
             "5. Survivors cover rule requirement",
         ], sub_fs=9.8)
    down_arrow(ax, cx, 4.26, 3.68)

    # Stage 5 (decision box)
    rbox(ax, cx, 3.10, mw, 1.05, "Stage 5 · Bayes EV Decision", "LLM-free math · HMAC mandate",
         bg=AMBER_BG, bd=AMBER_BD, tcol=AMBER_TXT, scol=AMBER_TXT)

    # Branch to 3 action boxes
    y_branch_top = 2.28
    y_act = 1.65
    ax.plot([cx, cx], [2.53, y_branch_top], lw=1.4, color=ARROW, zorder=2)
    ax.plot([2.25, 9.75], [y_branch_top, y_branch_top], lw=1.4, color=ARROW, zorder=2)
    down_arrow(ax, 2.25, y_branch_top, y_act + 0.45)
    down_arrow(ax, cx, y_branch_top, y_act + 0.45)
    down_arrow(ax, 9.75, y_branch_top, y_act + 0.45)

    rbox(ax, 2.25, y_act, 2.9, 0.85, "AUTO_CLOSE", "Verified safe",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=11.0, sub_fs=9.0)
    rbox(ax, cx, y_act, 2.9, 0.85, "REVIEW → BANK", "Forward via AWS SNS",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=11.0, sub_fs=9.0)
    rbox(ax, 9.75, y_act, 2.9, 0.85, "DEFER", "Negative EV",
         bg=NEUTRAL_BG, bd=NEUTRAL_BD, tcol=INK, scol=SUB, title_fs=11.0, sub_fs=9.0)

    # Merge back into Stage 6
    y_merge = 0.98
    ax.plot([2.25, 2.25], [y_act - 0.45, y_merge], lw=1.4, color=ARROW, zorder=2)
    ax.plot([cx, cx], [y_act - 0.45, y_merge], lw=1.4, color=ARROW, zorder=2)
    ax.plot([9.75, 9.75], [y_act - 0.45, y_merge], lw=1.4, color=ARROW, zorder=2)
    ax.plot([2.25, 9.75], [y_merge, y_merge], lw=1.4, color=ARROW, zorder=2)
    down_arrow(ax, cx, y_merge, 0.72)

    # Stage 6 (bottom)
    rbox(ax, cx, 0.25, mw, 0.82, "Stage 6 · Audit Ledger & AWS", "SQLite SHA-256 · S3 · CloudWatch",
         bg=TEAL_BG, bd=TEAL_BD, tcol=TEAL_TXT, scol=TEAL_TXT, title_fs=11.8, sub_fs=9.2)

    plt.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.03)
    ax.set_ylim(-0.3, 13.85)
    fig.savefig(OUT, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print("Saved vertical pipeline diagram ->", OUT)


if __name__ == "__main__":
    main()
