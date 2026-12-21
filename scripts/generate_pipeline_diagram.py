"""Generate a crisp official AWS-style architecture diagram using 90-degree elbow connectors."""

from __future__ import annotations

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch, Polygon

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "assets", "system_architecture.png")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

# Official AWS Architecture Colors
INK = "#232f3e"
MUTED = "#545b64"
AWS_ORANGE = "#ed7100"
AWS_GREEN = "#3f8624"
AWS_PINK = "#e7157b"
AWS_RED = "#dd344c"
AWS_PURPLE = "#8c4fff"
RZP_BLUE = "#072654"
RZP_CYAN = "#3395ff"
GEM_BLUE = "#1a73e8"
STEP_BLUE = "#0073bb"
LINE = "#545b64"


def badge_num(ax, x, y, n):
    b = FancyBboxPatch((x - 0.19, y - 0.19), 0.38, 0.38,
                       boxstyle="round,pad=0.02,rounding_size=0.07",
                       facecolor=STEP_BLUE, edgecolor="#ffffff", lw=1.2, zorder=10)
    ax.add_patch(b)
    ax.text(x, y, str(n), ha="center", va="center", color="#ffffff",
            fontsize=9.5, fontweight="bold", zorder=11)


def elbow(ax, pts, color=LINE, lw=1.8, start_arrow=False, end_arrow=True):
    """Draw a crisp 90-degree orthogonal elbow polyline with clean arrowheads."""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", solid_joinstyle="round", zorder=3)
    if end_arrow and len(pts) >= 2:
        ax.annotate("", xy=pts[-1], xytext=pts[-2],
                    arrowprops=dict(arrowstyle="-|>,head_width=0.25,head_length=0.36", lw=lw, color=color),
                    zorder=4)
    if start_arrow and len(pts) >= 2:
        ax.annotate("", xy=pts[0], xytext=pts[1],
                    arrowprops=dict(arrowstyle="-|>,head_width=0.25,head_length=0.36", lw=lw, color=color),
                    zorder=4)


def aws_icon(ax, cx, cy, color, label, sub="", kind="lambda"):
    s = 0.88
    x0, y0 = cx - s / 2, cy - s / 2
    ax.add_patch(patches.Rectangle((x0, y0), s, s, facecolor=color, edgecolor="none", zorder=5))

    if kind == "lambda":
        ax.plot([cx - 0.20, cx + 0.03], [cy + 0.25, cy - 0.22], color="#fff", lw=2.9, zorder=6)
        ax.plot([cx - 0.08, cx - 0.23], [cy - 0.02, cy - 0.22], color="#fff", lw=2.4, zorder=6)
        ax.plot([cx + 0.03, cx + 0.23], [cy - 0.22, cy - 0.22], color="#fff", lw=2.4, zorder=6)
    elif kind == "s3":
        bucket = Polygon([[cx - 0.22, cy + 0.15], [cx + 0.22, cy + 0.15],
                          [cx + 0.16, cy - 0.22], [cx - 0.16, cy - 0.22]],
                         closed=True, facecolor="none", edgecolor="#fff", lw=2.1, zorder=6)
        ax.add_patch(bucket)
        ax.add_patch(patches.Ellipse((cx, cy + 0.15), 0.44, 0.13, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
    elif kind == "sns":
        ax.add_patch(patches.Circle((cx - 0.17, cy), 0.085, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
        for dy in (0.20, 0.0, -0.20):
            ax.plot([cx - 0.08, cx + 0.15], [cy, cy + dy], color="#fff", lw=1.8, zorder=6)
            ax.add_patch(patches.Circle((cx + 0.20, cy + dy), 0.05, facecolor="#fff", zorder=6))
    elif kind == "cloudwatch":
        for dx, bh in [(-0.20, 0.20), (-0.06, 0.34), (0.08, 0.26), (0.22, 0.42)]:
            ax.add_patch(patches.Rectangle((cx + dx - 0.04, cy - 0.21), 0.08, bh, facecolor="#fff", zorder=6))
    elif kind == "iam":
        sh = Polygon([[cx, cy + 0.26], [cx + 0.22, cy + 0.16], [cx + 0.19, cy - 0.08],
                      [cx, cy - 0.25], [cx - 0.19, cy - 0.08], [cx - 0.22, cy + 0.16]],
                     closed=True, facecolor="none", edgecolor="#fff", lw=2.1, zorder=6)
        ax.add_patch(sh)
        ax.add_patch(patches.Circle((cx, cy + 0.03), 0.065, facecolor="#fff", zorder=6))
    elif kind == "db":
        ax.add_patch(patches.Ellipse((cx, cy + 0.18), 0.46, 0.15, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
        ax.plot([cx - 0.23, cx - 0.23], [cy + 0.18, cy - 0.18], color="#fff", lw=1.9, zorder=6)
        ax.plot([cx + 0.23, cx + 0.23], [cy + 0.18, cy - 0.18], color="#fff", lw=1.9, zorder=6)
        ax.add_patch(patches.Arc((cx, cy - 0.18), 0.46, 0.15, theta1=180, theta2=360, color="#fff", lw=1.9, zorder=6))
        ax.add_patch(patches.Arc((cx, cy), 0.46, 0.15, theta1=180, theta2=360, color="#fff", lw=1.5, zorder=6))
    elif kind == "razorpay":
        slash = Polygon([[cx - 0.17, cy - 0.24], [cx + 0.04, cy + 0.26],
                         [cx + 0.22, cy + 0.26], [cx + 0.01, cy - 0.24]],
                        closed=True, facecolor=RZP_CYAN, edgecolor="none", zorder=6)
        ax.add_patch(slash)
        notch = Polygon([[cx - 0.20, cy - 0.02], [cx + 0.02, cy + 0.05],
                         [cx - 0.06, cy - 0.11]],
                        closed=True, facecolor="#ffffff", edgecolor="none", zorder=7)
        ax.add_patch(notch)
    elif kind == "gemini":
        star = Polygon([[cx, cy + 0.28], [cx + 0.075, cy + 0.075], [cx + 0.28, cy],
                        [cx + 0.075, cy - 0.075], [cx, cy - 0.28], [cx - 0.075, cy - 0.075],
                        [cx - 0.28, cy], [cx - 0.075, cy + 0.075]],
                       closed=True, facecolor="#fff", edgecolor="none", zorder=6)
        ax.add_patch(star)
    elif kind == "bank":
        roof = Polygon([[cx - 0.26, cy + 0.09], [cx, cy + 0.26], [cx + 0.26, cy + 0.09]],
                       closed=True, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6)
        ax.add_patch(roof)
        for dx in (-0.15, 0.0, 0.15):
            ax.plot([cx + dx, cx + dx], [cy + 0.07, cy - 0.17], color="#fff", lw=2.0, zorder=6)
        ax.plot([cx - 0.26, cx + 0.26], [cy - 0.19, cy - 0.19], color="#fff", lw=2.0, zorder=6)
    elif kind == "browser":
        ax.add_patch(patches.Rectangle((cx - 0.26, cy - 0.20), 0.52, 0.40, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
        ax.plot([cx - 0.26, cx + 0.26], [cy + 0.07, cy + 0.07], color="#fff", lw=1.7, zorder=6)
    elif kind == "camera":
        ax.add_patch(patches.Rectangle((cx - 0.25, cy - 0.17), 0.50, 0.34, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
        ax.add_patch(patches.Circle((cx, cy), 0.10, facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
    elif kind == "mic":
        ax.add_patch(FancyBboxPatch((cx - 0.085, cy - 0.02), 0.17, 0.25, boxstyle="round,pad=0.01,rounding_size=0.07",
                                    facecolor="none", edgecolor="#fff", lw=1.9, zorder=6))
        ax.add_patch(patches.Arc((cx, cy + 0.02), 0.32, 0.28, theta1=180, theta2=360, color="#fff", lw=1.9, zorder=6))
        ax.plot([cx, cx], [cy - 0.12, cy - 0.24], color="#fff", lw=1.9, zorder=6)

    ax.text(cx, y0 - 0.14, label, ha="center", va="top", fontsize=9.6, fontweight="bold", color=INK, zorder=6)
    if sub:
        ax.text(cx, y0 - 0.38, sub, ha="center", va="top", fontsize=7.9, color=MUTED, zorder=6)


def main() -> None:
    fig, ax = plt.subplots(figsize=(17.5, 10.2), dpi=170)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 17.5)
    ax.set_ylim(0, 10.2)
    ax.axis("off")

    # ── LEFT: College / User Edge ──────────────────────────────────────────────
    ax.add_patch(patches.Rectangle((0.35, 0.55), 3.30, 9.10, lw=1.8, edgecolor=INK, facecolor="#f9fafb", zorder=1))
    ax.add_patch(patches.Rectangle((0.35, 9.10), 0.56, 0.55, facecolor=INK, zorder=2))
    ax.text(0.63, 9.375, "UI", ha="center", va="center", color="#fff", fontsize=9.5, fontweight="bold", zorder=3)
    ax.text(1.06, 9.375, "College / User Edge", va="center", fontsize=11.2, fontweight="bold", color=INK, zorder=3)

    aws_icon(ax, 2.00, 7.65, "#334155", "Web Portal & MV3", "Chrome ERP Overlay", kind="browser")

    # Dashed inner box with plenty of bottom padding
    ax.add_patch(patches.Rectangle((0.65, 1.00), 2.70, 4.70, lw=1.3, ls="--", edgecolor=MUTED, facecolor="none", zorder=2))
    ax.text(2.00, 5.42, "Autonomous Edge Agents", ha="center", fontsize=8.8, fontweight="bold", color=MUTED, zorder=3)
    aws_icon(ax, 2.00, 4.35, "#0d9488", "Camera Agent", "5s ID + 5s Slip (0-byte wipe)", kind="camera")
    aws_icon(ax, 2.00, 2.25, "#2484c6", "Voice Agent", "One-Way IAM + Anti-Spoof", kind="mic")

    # ── CENTER: AWS Cloud ──────────────────────────────────────────────────────
    ax.add_patch(patches.Rectangle((4.55, 0.55), 8.25, 9.10, lw=2.0, edgecolor=INK, facecolor="#ffffff", zorder=1))
    ax.add_patch(patches.Rectangle((4.55, 9.10), 0.72, 0.55, facecolor=INK, zorder=2))
    ax.text(4.91, 9.375, "aws", ha="center", va="center", color="#fff", fontsize=10.5, fontweight="bold", family="monospace", zorder=3)
    ax.text(5.43, 9.375, "AWS Cloud  (us-east-1  ·  Serverless Free Tier)", va="center", fontsize=11.8, fontweight="bold", color=INK, zorder=3)

    # Inner pink account box with generous bottom margin so NO text ever touches the border
    ax.add_patch(patches.Rectangle((4.90, 0.90), 7.55, 7.80, lw=1.7, edgecolor=AWS_PINK, facecolor="#ffffff", zorder=2))
    ax.text(5.12, 8.38, "Payment Helper Account", fontsize=10.2, fontweight="bold", color=AWS_PINK, zorder=3)

    # Dashed purple Compute & Ledger box
    ax.add_patch(patches.Rectangle((5.25, 3.05), 3.65, 4.95, lw=1.4, ls="--", edgecolor=AWS_PURPLE, facecolor="#faf8ff", zorder=2))
    ax.text(5.42, 7.72, "Serverless Compute & Ledger", fontsize=9.0, fontweight="bold", color=AWS_PURPLE, zorder=3)

    # Icons strictly aligned on clean rows & columns
    aws_icon(ax, 7.08, 6.60, AWS_ORANGE, "AWS Lambda", "payment-helper · Function URL", kind="lambda")
    aws_icon(ax, 7.08, 4.25, "#334155", "SQLite WAL Ledger", "SHA-256 Hash Chain", kind="db")
    aws_icon(ax, 7.08, 2.05, AWS_RED, "AWS IAM", "Least-Privilege Role", kind="iam")

    aws_icon(ax, 10.95, 6.90, AWS_GREEN, "Amazon S3", "payment-helper-audit", kind="s3")
    aws_icon(ax, 10.95, 4.65, AWS_PINK, "Amazon SNS", "payment-helper-alerts", kind="sns")
    aws_icon(ax, 10.95, 2.40, AWS_PINK, "CloudWatch", "Logs & Live Latency", kind="cloudwatch")

    # ── RIGHT: External APIs & Banks ───────────────────────────────────────────
    ax.add_patch(patches.Rectangle((13.70, 0.55), 3.45, 9.10, lw=1.6, ls="--", edgecolor=MUTED, facecolor="#f9fafb", zorder=1))
    ax.text(15.42, 9.33, "External APIs & Banks", ha="center", fontsize=11.0, fontweight="bold", color=INK, zorder=3)

    aws_icon(ax, 15.42, 7.65, RZP_BLUE, "Razorpay Test Mode", "Live Payments & Orders API", kind="razorpay")
    aws_icon(ax, 15.42, 4.85, GEM_BLUE, "Gemini Vision AI", "gemini-flash-lite-latest", kind="gemini")
    aws_icon(ax, 15.42, 2.25, "#1f2937", "Banks & Gmail", "SBI · HDFC · ICICI · BOB", kind="bank")

    # ── CLEAN 90-DEGREE ORTHOGONAL ELBOW CONNECTORS ────────────────────────────
    # 1. Web Portal & MV3 <-> AWS Lambda (top horizontal gutter y=7.65 -> drop to 6.80)
    elbow(ax, [(2.50, 7.65), (4.10, 7.65), (4.10, 6.80), (6.58, 6.80)], color=INK, start_arrow=True, end_arrow=True)
    badge_num(ax, 4.10, 7.22, 1)

    # 2. Camera Agent -> AWS Lambda (mid-left gutter x=3.95)
    elbow(ax, [(2.50, 4.35), (3.95, 4.35), (3.95, 6.60), (6.58, 6.60)], color="#0d9488", end_arrow=True)
    badge_num(ax, 3.95, 5.45, 2)

    # 3. Voice Agent -> AWS Lambda (outer-left gutter x=4.28)
    elbow(ax, [(2.50, 2.25), (4.28, 2.25), (4.28, 6.40), (6.58, 6.40)], color="#2484c6", end_arrow=True)
    badge_num(ax, 4.28, 3.25, 3)

    # 4. AWS Lambda <-> SQLite WAL Ledger (clean vertical spine)
    elbow(ax, [(7.08, 5.82), (7.08, 4.78)], color=INK, start_arrow=True, end_arrow=True)
    badge_num(ax, 6.60, 5.30, 4)

    # AWS IAM -> SQLite / Compute (clean short vertical line)
    elbow(ax, [(7.08, 2.58), (7.08, 3.05)], color=AWS_RED, end_arrow=True)

    # 5. AWS Lambda -> Amazon S3 (clean elbow right-up-right)
    elbow(ax, [(7.58, 6.60), (9.45, 6.60), (9.45, 6.90), (10.45, 6.90)], color=AWS_GREEN, end_arrow=True)
    badge_num(ax, 9.45, 7.22, 5)

    # 6. AWS Lambda -> Amazon SNS (clean elbow in x=9.30 gutter)
    elbow(ax, [(7.58, 6.38), (9.30, 6.38), (9.30, 4.65), (10.45, 4.65)], color=AWS_PINK, end_arrow=True)
    badge_num(ax, 9.30, 5.52, 6)

    # AWS Lambda -> CloudWatch (clean elbow in x=9.10 gutter, below SNS)
    elbow(ax, [(7.58, 6.18), (9.10, 6.18), (9.10, 2.40), (10.45, 2.40)], color=AWS_PINK, end_arrow=True)

    # 7. AWS Lambda <-> Razorpay Test Mode (routed cleanly ABOVE Amazon S3 at y=8.05!)
    elbow(ax, [(7.08, 7.12), (7.08, 8.05), (13.25, 8.05), (13.25, 7.65), (14.92, 7.65)], color=RZP_CYAN, start_arrow=True, end_arrow=True)
    badge_num(ax, 13.25, 8.05, 7)

    # 8. AWS Lambda <-> Gemini Vision AI (routed cleanly in horizontal gutter y=5.72 between S3 & SNS!)
    elbow(ax, [(7.58, 5.72), (13.25, 5.72), (13.25, 4.85), (14.92, 4.85)], color=GEM_BLUE, start_arrow=True, end_arrow=True)
    badge_num(ax, 13.25, 5.28, 8)

    # 9. Amazon SNS -> Banks & Gmail (routed cleanly in horizontal gutter y=3.55 between SNS & CloudWatch!)
    elbow(ax, [(11.45, 4.65), (13.25, 4.65), (13.25, 2.25), (14.92, 2.25)], color=AWS_PINK, end_arrow=True)
    badge_num(ax, 13.25, 3.45, 9)

    plt.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(OUT, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print("Saved orthogonal elbow AWS architecture diagram ->", OUT)


if __name__ == "__main__":
    main()
