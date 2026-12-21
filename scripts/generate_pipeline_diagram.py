"""Generate an official AWS-style architecture diagram with vector service icons and numbered flow steps."""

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

# Official AWS Architecture Icon Colors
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
    b = FancyBboxPatch((x - 0.21, y - 0.21), 0.42, 0.42,
                       boxstyle="round,pad=0.02,rounding_size=0.08",
                       facecolor=STEP_BLUE, edgecolor="none", zorder=10)
    ax.add_patch(b)
    ax.text(x, y, str(n), ha="center", va="center", color="#ffffff",
            fontsize=10.5, fontweight="bold", zorder=11)


def aws_icon(ax, cx, cy, color, label, sub="", kind="lambda"):
    s = 0.92
    x0, y0 = cx - s / 2, cy - s / 2
    ax.add_patch(patches.Rectangle((x0, y0), s, s, facecolor=color, edgecolor="none", zorder=4))

    if kind == "lambda":
        # Stylized λ glyph
        ax.plot([cx - 0.22, cx + 0.03], [cy + 0.26, cy - 0.24], color="#fff", lw=3.0, solid_capstyle="butt", zorder=5)
        ax.plot([cx - 0.09, cx - 0.25], [cy - 0.02, cy - 0.24], color="#fff", lw=2.6, solid_capstyle="butt", zorder=5)
        ax.plot([cx + 0.03, cx + 0.24], [cy - 0.24, cy - 0.24], color="#fff", lw=2.6, solid_capstyle="butt", zorder=5)
    elif kind == "s3":
        # Bucket silhouette
        bucket = Polygon([[cx - 0.24, cy + 0.16], [cx + 0.24, cy + 0.16],
                          [cx + 0.17, cy - 0.24], [cx - 0.17, cy - 0.24]],
                         closed=True, facecolor="none", edgecolor="#fff", lw=2.2, zorder=5)
        ax.add_patch(bucket)
        ax.add_patch(patches.Ellipse((cx, cy + 0.16), 0.48, 0.14, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
    elif kind == "sns":
        # Broadcast / fan-out node
        ax.add_patch(patches.Circle((cx - 0.18, cy), 0.09, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
        for dy in (0.22, 0.0, -0.22):
            ax.plot([cx - 0.09, cx + 0.17], [cy, cy + dy], color="#fff", lw=1.8, zorder=5)
            ax.add_patch(patches.Circle((cx + 0.22, cy + dy), 0.055, facecolor="#fff", zorder=5))
    elif kind == "cloudwatch":
        # Magnifying glass / pulse bars
        for dx, bh in [(-0.22, 0.22), (-0.07, 0.36), (0.08, 0.28), (0.23, 0.44)]:
            ax.add_patch(patches.Rectangle((cx + dx - 0.04, cy - 0.22), 0.08, bh, facecolor="#fff", zorder=5))
    elif kind == "iam":
        # Shield
        sh = Polygon([[cx, cy + 0.28], [cx + 0.24, cy + 0.18], [cx + 0.20, cy - 0.08],
                      [cx, cy - 0.27], [cx - 0.20, cy - 0.08], [cx - 0.24, cy + 0.18]],
                     closed=True, facecolor="none", edgecolor="#fff", lw=2.2, zorder=5)
        ax.add_patch(sh)
        ax.add_patch(patches.Circle((cx, cy + 0.03), 0.07, facecolor="#fff", zorder=5))
    elif kind == "db":
        # Database cylinder
        ax.add_patch(patches.Ellipse((cx, cy + 0.20), 0.50, 0.16, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
        ax.plot([cx - 0.25, cx - 0.25], [cy + 0.20, cy - 0.20], color="#fff", lw=2.0, zorder=5)
        ax.plot([cx + 0.25, cx + 0.25], [cy + 0.20, cy - 0.20], color="#fff", lw=2.0, zorder=5)
        ax.add_patch(patches.Arc((cx, cy - 0.20), 0.50, 0.16, theta1=180, theta2=360, color="#fff", lw=2.0, zorder=5))
        ax.add_patch(patches.Arc((cx, cy), 0.50, 0.16, theta1=180, theta2=360, color="#fff", lw=1.6, zorder=5))
    elif kind == "razorpay":
        # Authentic Razorpay angled slash emblem
        slash = Polygon([[cx - 0.18, cy - 0.26], [cx + 0.04, cy + 0.28],
                         [cx + 0.24, cy + 0.28], [cx + 0.02, cy - 0.26]],
                        closed=True, facecolor=RZP_CYAN, edgecolor="none", zorder=5)
        ax.add_patch(slash)
        notch = Polygon([[cx - 0.22, cy - 0.02], [cx + 0.02, cy + 0.06],
                         [cx - 0.06, cy - 0.12]],
                        closed=True, facecolor="#ffffff", edgecolor="none", zorder=6)
        ax.add_patch(notch)
    elif kind == "gemini":
        # 4-point star
        star = Polygon([[cx, cy + 0.30], [cx + 0.08, cy + 0.08], [cx + 0.30, cy],
                        [cx + 0.08, cy - 0.08], [cx, cy - 0.30], [cx - 0.08, cy - 0.08],
                        [cx - 0.30, cy], [cx - 0.08, cy + 0.08]],
                       closed=True, facecolor="#fff", edgecolor="none", zorder=5)
        ax.add_patch(star)
    elif kind == "bank":
        # Pillar bank icon
        roof = Polygon([[cx - 0.28, cy + 0.10], [cx, cy + 0.28], [cx + 0.28, cy + 0.10]],
                       closed=True, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5)
        ax.add_patch(roof)
        for dx in (-0.16, 0.0, 0.16):
            ax.plot([cx + dx, cx + dx], [cy + 0.08, cy - 0.18], color="#fff", lw=2.2, zorder=5)
        ax.plot([cx - 0.28, cx + 0.28], [cy - 0.20, cy - 0.20], color="#fff", lw=2.2, zorder=5)
    elif kind == "browser":
        ax.add_patch(patches.Rectangle((cx - 0.28, cy - 0.22), 0.56, 0.44, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
        ax.plot([cx - 0.28, cx + 0.28], [cy + 0.08, cy + 0.08], color="#fff", lw=1.8, zorder=5)
    elif kind == "camera":
        ax.add_patch(patches.Rectangle((cx - 0.27, cy - 0.18), 0.54, 0.36, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
        ax.add_patch(patches.Circle((cx, cy), 0.11, facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
    elif kind == "mic":
        ax.add_patch(FancyBboxPatch((cx - 0.09, cy - 0.02), 0.18, 0.26, boxstyle="round,pad=0.01,rounding_size=0.08",
                                    facecolor="none", edgecolor="#fff", lw=2.0, zorder=5))
        ax.add_patch(patches.Arc((cx, cy + 0.02), 0.34, 0.30, theta1=180, theta2=360, color="#fff", lw=2.0, zorder=5))
        ax.plot([cx, cx], [cy - 0.13, cy - 0.26], color="#fff", lw=2.0, zorder=5)

    ax.text(cx, y0 - 0.20, label, ha="center", va="top", fontsize=9.8, fontweight="bold", color=INK, zorder=5)
    if sub:
        ax.text(cx, y0 - 0.45, sub, ha="center", va="top", fontsize=8.0, color=MUTED, zorder=5)


def arrow(ax, x1, y1, x2, y2, color=LINE, lw=1.7, both=False):
    style = "<|-|>,head_width=0.26,head_length=0.38" if both else "-|>,head_width=0.26,head_length=0.38"
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle=style, lw=lw, color=color), zorder=3)


def main() -> None:
    fig, ax = plt.subplots(figsize=(16.5, 9.2), dpi=170)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 16.5)
    ax.set_ylim(0, 9.2)
    ax.axis("off")

    # Left Boundary: College / Client Edge
    edge_box = patches.Rectangle((0.35, 0.55), 3.15, 8.15, lw=1.8, edgecolor=INK, facecolor="#f9fafb", zorder=1)
    ax.add_patch(edge_box)
    ax.add_patch(patches.Rectangle((0.35, 8.18), 0.52, 0.52, facecolor=INK, zorder=2))
    ax.text(0.61, 8.44, "UI", ha="center", va="center", color="#fff", fontsize=9.5, fontweight="bold", zorder=3)
    ax.text(1.02, 8.44, "College / User Edge", va="center", fontsize=11.5, fontweight="bold", color=INK, zorder=3)

    # Dashed inner box: Edge Agents
    ag_box = patches.Rectangle((0.62, 0.90), 2.61, 4.10, lw=1.3, ls="--", edgecolor=MUTED, facecolor="none", zorder=2)
    ax.add_patch(ag_box)
    ax.text(1.92, 4.74, "Autonomous Edge Agents", ha="center", fontsize=9.0, fontweight="bold", color=MUTED)

    aws_icon(ax, 1.92, 6.75, "#334155", "Web Portal & MV3", "Chrome ERP Overlay", kind="browser")
    aws_icon(ax, 1.92, 3.65, "#0d9488", "Camera Agent", "5s ID + 5s Slip (0-byte wipe)", kind="camera")
    aws_icon(ax, 1.92, 1.95, "#2484c6", "Voice Agent", "One-Way IAM + Anti-Spoof", kind="mic")

    # Center Big Boundary: AWS Cloud
    cloud_box = patches.Rectangle((4.15, 0.55), 8.20, 8.15, lw=2.0, edgecolor=INK, facecolor="#ffffff", zorder=1)
    ax.add_patch(cloud_box)
    ax.add_patch(patches.Rectangle((4.15, 8.18), 0.72, 0.52, facecolor=INK, zorder=2))
    ax.text(4.51, 8.44, "aws", ha="center", va="center", color="#fff", fontsize=10.5, fontweight="bold", family="monospace", zorder=3)
    ax.text(5.04, 8.44, "AWS Cloud  (us-east-1  ·  Serverless Free Tier)", va="center", fontsize=11.8, fontweight="bold", color=INK, zorder=3)

    # Inner Pink Account Frame (just like AWS reference architecture)
    acct_box = patches.Rectangle((4.45, 0.85), 7.60, 7.05, lw=1.6, edgecolor=AWS_PINK, facecolor="#fff", zorder=2)
    ax.add_patch(acct_box)
    ax.text(4.65, 7.62, "Payment Helper Account", fontsize=10.0, fontweight="bold", color=AWS_PINK, zorder=3)

    # Dashed Serverless Compute Zone
    comp_box = patches.Rectangle((4.75, 2.50), 4.20, 4.75, lw=1.4, ls="--", edgecolor=AWS_PURPLE, facecolor="#faf8ff", zorder=2)
    ax.add_patch(comp_box)
    ax.text(4.92, 6.98, "Serverless Compute & Ledger", fontsize=9.2, fontweight="bold", color=AWS_PURPLE, zorder=3)

    # Core AWS Icons inside Cloud
    aws_icon(ax, 6.85, 5.85, AWS_ORANGE, "AWS Lambda", "payment-helper · Function URL", kind="lambda")
    aws_icon(ax, 6.85, 3.65, "#334155", "SQLite WAL Ledger", "SHA-256 Hash Chain", kind="db")

    aws_icon(ax, 10.55, 6.20, AWS_GREEN, "Amazon S3", "payment-helper-audit", kind="s3")
    aws_icon(ax, 10.55, 4.30, AWS_PINK, "Amazon SNS", "payment-helper-alerts", kind="sns")
    aws_icon(ax, 10.55, 2.40, AWS_PINK, "CloudWatch", "Logs & Live Latency", kind="cloudwatch")
    aws_icon(ax, 6.85, 1.75, AWS_RED, "AWS IAM", "Least-Privilege Role", kind="iam")

    # Right Column: External Integrations
    ext_box = patches.Rectangle((12.95, 0.55), 3.20, 8.15, lw=1.5, ls="--", edgecolor=MUTED, facecolor="#f9fafb", zorder=1)
    ax.add_patch(ext_box)
    ax.text(14.55, 8.38, "External APIs & Banks", ha="center", fontsize=11.0, fontweight="bold", color=INK)

    aws_icon(ax, 14.55, 6.45, RZP_BLUE, "Razorpay Test Mode", "Live Payments & Orders API", kind="razorpay")
    aws_icon(ax, 14.55, 4.25, GEM_BLUE, "Gemini Vision AI", "gemini-flash-lite-latest", kind="gemini")
    aws_icon(ax, 14.55, 2.05, "#1f2937", "Banks & Gmail", "SBI · HDFC · ICICI · BOB", kind="bank")

    # Arrows + Numbered Badges
    arrow(ax, 2.45, 6.75, 6.32, 6.02, both=True)
    badge_num(ax, 3.82, 6.55, 1)

    arrow(ax, 2.45, 3.65, 6.32, 5.58, color="#0d9488")
    badge_num(ax, 3.82, 4.55, 2)

    arrow(ax, 2.45, 1.95, 6.32, 5.38, color="#2484c6")
    badge_num(ax, 3.82, 3.15, 3)

    arrow(ax, 6.85, 5.10, 6.85, 4.18, color=INK, both=True)
    badge_num(ax, 6.35, 4.65, 4)

    arrow(ax, 7.38, 6.05, 10.02, 6.20, color=AWS_GREEN)
    badge_num(ax, 8.70, 6.40, 5)

    arrow(ax, 7.38, 5.60, 10.02, 4.35, color=AWS_PINK)
    badge_num(ax, 8.70, 5.18, 6)

    arrow(ax, 7.38, 5.20, 10.02, 2.55, color=AWS_PINK)
    arrow(ax, 6.85, 2.28, 6.85, 3.12, color=AWS_RED)

    # Lambda <-> Razorpay & Gemini, SNS -> Banks
    arrow(ax, 7.38, 6.30, 14.02, 6.50, color=RZP_CYAN, both=True)
    badge_num(ax, 12.60, 6.75, 7)

    arrow(ax, 7.38, 5.75, 14.02, 4.30, color=GEM_BLUE, both=True)
    badge_num(ax, 12.60, 4.95, 8)

    arrow(ax, 11.08, 4.10, 14.02, 2.15, color=AWS_PINK)
    badge_num(ax, 12.60, 3.15, 9)

    plt.tight_layout(pad=0.25)
    fig.savefig(OUT, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print("Saved AWS-style architecture diagram ->", OUT)


if __name__ == "__main__":
    main()
