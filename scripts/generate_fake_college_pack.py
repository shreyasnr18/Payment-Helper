"""Generate a complete fictional college test pack for Payment Helper testing.

Outputs under fake_college_test_pack/:
  - college_students.csv (20 fake students with USN, branch, admission year, academic year, semester, fees, UTR)
  - id_cards/id_card_01.png .. id_card_06.png (high-contrast mobile-friendly student ID cards)
  - college_letterhead.pdf (colorful 3D-styled header & footer A4 PDF)
"""

from __future__ import annotations

import csv
import os
from PIL import Image, ImageDraw, ImageFont, ImageOps
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.pdfgen import canvas

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "fake_college_test_pack")
ID_DIR = os.path.join(OUT_DIR, "id_cards")

COLLEGE_NAME = "APEX INSTITUTE OF TECHNOLOGY & MANAGEMENT"
COLLEGE_SHORT = "AITM BENGALURU"
COLLEGE_CODE = "E999"
COLLEGE_ADDR = "124 Innovation Corridor, Electronic City Phase 2, Bengaluru - 560100"
COLLEGE_CONTACT = "accounts@aitm-demo.edu.in  |  +91-80-4000-9900  |  www.aitm-demo.edu.in"

STUDENTS = [
    ("INV-1001", "1AP22CS001", "Aarav Sharma", "Computer Science & Engg", 2022, "3rd Year", "6th Sem", 45000, "421900112201", "RAZORPAY", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1002", "1AP22CS014", "Diya Nair", "Computer Science & Engg", 2022, "3rd Year", "6th Sem", 45000, "421900112202", "RAZORPAY", "RCN_02_PANIC_DUPLICATE"),
    ("INV-1003", "1AP23EC008", "Rohan Kulkarni", "Electronics & Comm", 2023, "2nd Year", "4th Sem", 38500, "421900112203", "BANK_DIRECT", "RCN_03_SETTLEMENT_FEE_TAX_NET"),
    ("INV-1004", "1AP21IS022", "Ananya Iyer", "Information Science", 2021, "4th Year", "8th Sem", 52000, "421900112204", "RAZORPAY", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1005", "1AP23AI005", "Kabir Verma", "AI & Machine Learning", 2023, "2nd Year", "4th Sem", 48000, "421900112205", "STRIPE", "RCN_07_ORPHAN_ISSUER_DEBIT"),
    ("INV-1006", "1AP24ME019", "Meera Reddy", "Mechanical Engg", 2024, "1st Year", "2nd Sem", 34000, "421900112206", "BANK_DIRECT", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1007", "1AP22CS031", "Vikram Desai", "Computer Science & Engg", 2022, "3rd Year", "6th Sem", 45000, "421900112207", "RAZORPAY", "RCN_03_SETTLEMENT_FEE_TAX_NET"),
    ("INV-1008", "1AP23EC042", "Sneha Joshi", "Electronics & Comm", 2023, "2nd Year", "4th Sem", 38500, "421900112208", "PAYPAL", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1009", "1AP21CV011", "Arjun Menon", "Civil Engineering", 2021, "4th Year", "8th Sem", 36000, "421900112209", "BANK_DIRECT", "RCN_02_PANIC_DUPLICATE"),
    ("INV-1010", "1AP24CS055", "Ishita Bose", "Computer Science & Engg", 2024, "1st Year", "2nd Sem", 46000, "421900112210", "RAZORPAY", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1011", "1AP22IS017", "Siddharth Rao", "Information Science", 2022, "3rd Year", "6th Sem", 44000, "421900112211", "RAZORPAY", "RCN_07_ORPHAN_ISSUER_DEBIT"),
    ("INV-1012", "1AP23AI029", "Tanvi Hegde", "AI & Machine Learning", 2023, "2nd Year", "4th Sem", 48000, "421900112212", "BANK_DIRECT", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1013", "1AP21EC003", "Nikhil Gowda", "Electronics & Comm", 2021, "4th Year", "8th Sem", 39000, "421900112213", "RAZORPAY", "RCN_03_SETTLEMENT_FEE_TAX_NET"),
    ("INV-1014", "1AP24AI012", "Priya Shetty", "AI & Machine Learning", 2024, "1st Year", "2nd Sem", 49500, "421900112214", "RAZORPAY", "RCN_02_PANIC_DUPLICATE"),
    ("INV-1015", "1AP22ME044", "Karan Malhotra", "Mechanical Engg", 2022, "3rd Year", "6th Sem", 35000, "421900112215", "BANK_DIRECT", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1016", "1AP23CS063", "Nandini Das", "Computer Science & Engg", 2023, "2nd Year", "4th Sem", 45000, "421900112216", "STRIPE", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1017", "1AP21CS071", "Rahul Bhat", "Computer Science & Engg", 2021, "4th Year", "8th Sem", 52000, "421900112217", "RAZORPAY", "RCN_07_ORPHAN_ISSUER_DEBIT"),
    ("INV-1018", "1AP24EC028", "Kavya Pillai", "Electronics & Comm", 2024, "1st Year", "2nd Sem", 37500, "421900112218", "BANK_DIRECT", "RCN_01_DROPPED_WEBHOOK"),
    ("INV-1019", "1AP22AI036", "Varun Patil", "AI & Machine Learning", 2022, "3rd Year", "6th Sem", 48000, "421900112219", "RAZORPAY", "RCN_03_SETTLEMENT_FEE_TAX_NET"),
    ("INV-1020", "1AP23IS051", "Pooja Kamath", "Information Science", 2023, "2nd Year", "4th Sem", 43000, "421900112220", "RAZORPAY", "RCN_01_DROPPED_WEBHOOK"),
]


def _load_font(size: int, bold: bool = False):
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def generate_csv() -> str:
    path = os.path.join(OUT_DIR, "college_students.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "case_id", "student_id", "fee_amount_inr", "utr", "rail", "discrepancy_code",
            "student_name", "branch", "admission_year", "academic_year", "semester",
        ])
        for row in STUDENTS:
            case_id, sid, name, branch, adm, acad, sem, amt, utr, rail, code = row
            w.writerow([case_id, sid, amt, utr, rail, code, name, branch, adm, acad, sem])
    return path


def generate_id_cards() -> list[str]:
    os.makedirs(ID_DIR, exist_ok=True)
    photo_dir = os.path.join(OUT_DIR, "id card photos")
    paths = []
    f_title = _load_font(31, bold=True)
    f_label = _load_font(20, bold=True)
    f_val = _load_font(30, bold=True)
    f_branch = _load_font(25, bold=True)

    blue = (36, 132, 198)
    for idx, row in enumerate(STUDENTS[:6], start=1):
        _case_id, sid, name, branch, _adm, _acad, _sem, _amt, _utr, _rail, _code = row
        img = Image.new("RGB", (1020, 640), (255, 255, 255))
        d = ImageDraw.Draw(img)

        # Crisp border & same blue header bar (College Name ONLY)
        d.rectangle([12, 12, 1008, 628], outline=(17, 19, 24), width=4)
        d.rectangle([12, 12, 1008, 126], fill=blue)
        d.rectangle([12, 126, 1008, 136], fill=(17, 19, 24))
        d.text((42, 52), COLLEGE_NAME, fill=(255, 255, 255), font=f_title)

        # Real student photo pasted & center-cropped cleanly
        photo_box = (48, 186, 308, 516)
        pw, ph = photo_box[2] - photo_box[0], photo_box[3] - photo_box[1]
        photo_path = os.path.join(photo_dir, f"{name}.jpg")
        if os.path.isfile(photo_path):
            pimg = Image.open(photo_path).convert("RGB")
            pimg = ImageOps.fit(pimg, (pw, ph), method=Image.Resampling.LANCZOS)
            img.paste(pimg, (photo_box[0], photo_box[1]))
        else:
            d.rectangle(photo_box, fill=(242, 244, 247))
        d.rectangle(photo_box, outline=(17, 19, 24), width=3)

        # ONLY Name, Branch, USN beside photo
        x0 = 360
        d.text((x0, 215), "NAME", fill=blue, font=f_label)
        d.text((x0, 244), name, fill=(17, 19, 24), font=f_val)

        d.text((x0, 325), "BRANCH", fill=blue, font=f_label)
        d.text((x0, 354), branch, fill=(17, 19, 24), font=f_branch)

        d.text((x0, 430), "USN NO.", fill=blue, font=f_label)
        d.text((x0, 459), sid, fill=(17, 19, 24), font=f_val)

        # Wide horizontal dummy (non-scannable) barcode below USN NO.
        bx = 48
        by = 536
        bw = 924
        bh = 44
        pattern = [3, 2, 5, 1, 2, 4, 2, 1, 6, 2, 3, 1, 4, 2, 2, 5, 1, 3, 2, 4, 1, 2]
        cur_x = bx
        draw_bar = True
        p_idx = 0
        while cur_x < bx + bw:
            w_bar = pattern[(p_idx + idx) % len(pattern)] * 2
            if cur_x + w_bar > bx + bw:
                w_bar = (bx + bw) - cur_x
            if draw_bar:
                d.rectangle([cur_x, by, cur_x + w_bar, by + bh], fill=(17, 19, 24))
            cur_x += w_bar + 2
            draw_bar = not draw_bar
            p_idx += 1

        # Validity line centered below barcode
        validity_txt = "Valid for Academic Year - 2023-2027"
        bbox = d.textbbox((0, 0), validity_txt, font=f_label)
        tw = bbox[2] - bbox[0]
        d.text(((1020 - tw) // 2, 590), validity_txt, fill=(55, 65, 81), font=f_label)

        out_path = os.path.join(ID_DIR, f"id_card_{idx:02d}_{sid}.png")
        img.save(out_path, "PNG")
        paths.append(out_path)
    return paths


def generate_letterhead_pdf() -> str:
    path = os.path.join(OUT_DIR, "college_letterhead_3d.pdf")
    c = canvas.Canvas(path, pagesize=A4)
    w, h = A4

    # Colorful 3D-layered geometric header
    c.setFillColor(colors.HexColor("#0f2b46"))
    c.rect(0, h - 118, w, 118, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#2484c6"))
    p1 = c.beginPath()
    p1.moveTo(0, h - 118); p1.lineTo(w * 0.72, h - 118); p1.lineTo(w * 0.56, h); p1.lineTo(0, h); p1.close()
    c.drawPath(p1, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#1d9a6c"))
    p2 = c.beginPath()
    p2.moveTo(w * 0.62, h - 118); p2.lineTo(w, h - 118); p2.lineTo(w, h - 52); p2.close()
    c.drawPath(p2, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#f59e0b"))
    c.rect(0, h - 124, w, 6, fill=1, stroke=0)

    # 3D emblem box
    c.setFillColor(colors.HexColor("#111318"))
    c.rect(36, h - 94, 58, 58, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.rect(32, h - 90, 58, 58, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#2484c6"))
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(61, h - 68, "AT")

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(108, h - 54, COLLEGE_NAME)
    c.setFont("Helvetica", 10.5)
    c.drawString(108, h - 74, f"Autonomous Institution  |  NAAC 'A+' Accredited  |  Institution Code: {COLLEGE_CODE}")
    c.drawString(108, h - 90, COLLEGE_ADDR)

    # Sample body guide box
    c.setStrokeColor(colors.HexColor("#cfd5df"))
    c.setDash(5, 4)
    c.rect(36, 92, w - 72, h - 245, fill=0, stroke=1)
    c.setDash()
    c.setFillColor(colors.HexColor("#6b7280"))
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(w / 2, h / 2 + 12, "OFFICIAL PRINTABLE A4 LETTERHEAD AREA")
    c.setFont("Helvetica", 10)
    c.drawCentredString(w / 2, h / 2 - 8, "Use this header & footer format inside Payment Helper -> Export -> Print A4")

    # Colorful 3D-layered footer
    c.setFillColor(colors.HexColor("#f59e0b"))
    c.rect(0, 58, w, 4, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0f2b46"))
    c.rect(0, 0, w, 58, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#2484c6"))
    p3 = c.beginPath()
    p3.moveTo(w * 0.68, 0); p3.lineTo(w, 0); p3.lineTo(w, 58); p3.lineTo(w * 0.78, 58); p3.close()
    c.drawPath(p3, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(36, 33, f"{COLLEGE_SHORT} — Finance & Accounts Office")
    c.setFont("Helvetica", 9)
    c.drawString(36, 17, COLLEGE_CONTACT)
    c.save()
    return path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    csv_p = generate_csv()
    id_ps = generate_id_cards()
    pdf_p = generate_letterhead_pdf()
    print(f"CSV: {csv_p}")
    print(f"Letterhead PDF: {pdf_p}")
    print(f"ID Cards ({len(id_ps)}):")
    for p in id_ps:
        print(f"  - {p}")


if __name__ == "__main__":
    main()
