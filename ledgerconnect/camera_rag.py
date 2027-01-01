"""Camera RAG: 1-shot ID card layout template store and OCR field normalization."""

from __future__ import annotations

import re
from typing import Any

# Common OCR confusions when reading printed college ID numbers (e.g., 1MS22CS001)
_DIGIT_MAP = str.maketrans({"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "B": "8"})

DEFAULT_ID_TEMPLATE: dict[str, Any] = {
    "college_code": "",
    "regions": {
        "student_id": {"x": 0.30, "y": 0.48, "w": 0.65, "h": 0.14},
        "student_name": {"x": 0.30, "y": 0.28, "w": 0.65, "h": 0.16},
        "year_dept": {"x": 0.30, "y": 0.65, "w": 0.65, "h": 0.16},
        "photo": {"x": 0.04, "y": 0.24, "w": 0.22, "h": 0.50},
    },
    "id_pattern": r"\b[1-9][A-Z]{2}\d{2}[A-Z]{2,3}\d{3}\b",
}


def normalize_student_id(raw: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]", "", (raw or "").upper())
    if len(s) >= 8 and s[0].isdigit():
        # Preserve department letter block while normalizing numeric positions
        return s[:1] + s[1:3] + s[3:5].translate(_DIGIT_MAP) + s[5:-3] + s[-3:].translate(_DIGIT_MAP)
    return s


def normalize_student_name(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z\s\.]", " ", raw or "")
    cleaned = re.sub(r"\b(NAME|STUDENT|COLLEGE|ID|CARD|USN|DEPT|YEAR)\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.title()


def extract_fields_with_rag(lines: list[str], template: dict[str, Any] | None = None) -> dict[str, Any]:
    """Use calibrated 1-shot template context + OCR rules to pull clean ID card fields."""
    tpl = template or DEFAULT_ID_TEMPLATE
    id_pat = tpl.get("id_pattern") or DEFAULT_ID_TEMPLATE["id_pattern"]
    joined = "\n".join(lines)

    student_id = ""
    m = re.search(id_pat, joined.upper())
    if m:
        student_id = normalize_student_id(m.group(0))
    else:
        for line in lines:
            stripped = re.sub(r"(?i)^\s*(?:USN|STUDENT\s*ID|ID\s*NO|ROLL\s*NO)\s*[:\-]?\s*", "", line)
            tok = normalize_student_id(stripped)
            if 6 <= len(tok) <= 14 and any(ch.isdigit() for ch in tok):
                student_id = tok
                break

    student_name = ""
    for i, line in enumerate(lines):
        if re.search(r"\bNAME\b", line, re.IGNORECASE):
            after = re.sub(r"(?i).*name\s*[:\-]?\s*", "", line).strip()
            student_name = normalize_student_name(after or (lines[i + 1] if i + 1 < len(lines) else ""))
            break
    if not student_name:
        for line in lines:
            cand = normalize_student_name(line)
            if len(cand) >= 4 and len(cand.split()) <= 4 and not any(ch.isdigit() for ch in line):
                student_name = cand
                break

    year_dept = ""
    for line in lines:
        if re.search(r"\b(CSE|ECE|ISE|ME|CV|EEE|AI|ML|MBA|MCA|B\.?E|B\.?TECH|SEM|YEAR|202\d)\b", line, re.IGNORECASE):
            year_dept = re.sub(r"\s+", " ", line).strip()
            break

    # Auto-route financial slip / receipt fields too
    utr = ""
    m_utr = re.search(r"\b(\d{12})\b", joined)
    if m_utr:
        utr = m_utr.group(1)

    amount = ""
    for line in lines:
        m_amt = re.search(r"(?:₹|RS\.?|INR|AMOUNT|TOTAL|PAID)\s*[:\-]?\s*([\d,]+(?:\.\d{1,2})?)", line, re.IGNORECASE)
        if m_amt:
            amount = m_amt.group(1).replace(",", "")
            break

    case_id = ""
    for line in lines:
        m_case = re.search(r"(?:RECEIPT|BILL|INVOICE|ORDER|REF)\s*(?:NO|ID|#)?\s*[:\-]?\s*([A-Z0-9\-_]{4,20})", line, re.IGNORECASE)
        if m_case:
            case_id = m_case.group(1).upper()
            break

    return {
        "student_id": student_id,
        "student_name": student_name,
        "year_dept": year_dept,
        "utr": utr,
        "amount": amount,
        "case_id": case_id,
        "raw_lines": lines[:20],
    }
