"""Field normalization, mandatory checks and CP1 section 3.8 scoring."""

import re
from datetime import date
from decimal import Decimal

NAMES = dict(
    supplier="Supplier name",
    number="Invoice number",
    invoice_date="Invoice date",
    due_date="Due date",
    subtotal="Subtotal",
    tax="Tax",
    total="Total amount",
)
MONEY = ("subtotal", "tax", "total")
WEIGHTS = (0.40, 0.30, 0.20, 0.10)
THRESHOLD = 0.70
TOLERANCE = Decimal("0.05")


def normalize(key, value):
    s = " ".join(str(value or "").split())
    if key == "supplier":
        return s if 2 <= len(s) <= 100 and re.search("[A-Za-z]", s) else ""
    if key == "number":
        # Rejoin digits split by OCR inside an otherwise continuous identifier.
        s = re.sub(r"(?<=\d) +(?=\d)", "", s)
        return (
            s.upper()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./_-]{1,49}", s) and re.search(r"\d", s)
            else ""
        )
    if key in MONEY:
        s = re.sub(r"^(?:RM|MYR)\s*", "", s.upper())
        s = re.sub(r" *([,.]) *", r"\1", s)
        if not re.fullmatch(r"(?:\d{1,10}|\d{1,3}(?:,\d{3}){1,2})(?:\.\d{1,2})?", s):
            return ""
        return f"{Decimal(s.replace(',','')):.2f}"
    try:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
            return date.fromisoformat(s).isoformat()
        day, month, year = re.split(r"[/ .-]", s)
        if len(year) != 4 or not day.isdigit() or len(day) > 2:
            return ""
        if not month.isdigit():
            month = (
                "jan feb mar apr may jun jul aug sep oct nov dec".split().index(month.lower()) + 1
            )
        return date(int(year), int(month), int(day)).isoformat()
    except (ValueError, OverflowError):
        return ""


def validate(values):
    norm = {k: normalize(k, values.get(k)) for k in NAMES}
    issues = {k: "Missing or invalid format" for k, v in norm.items() if not v}
    if norm["invoice_date"] and norm["due_date"] and norm["due_date"] < norm["invoice_date"]:
        for k in ("invoice_date", "due_date"):
            issues[k] = "Due date precedes invoice date"
    consistent = False
    if all(norm[k] for k in MONEY):
        a, b, c = [Decimal(norm[k]) for k in MONEY]
        consistent = abs(a + b - c) <= TOLERANCE
        if not consistent:
            for k in MONEY:
                issues[k] = "Subtotal + tax differs from total by more than RM0.05"
    return norm, issues, consistent


def score(ocr, proximity, valid, cross):
    return round(sum(a * b for a, b in zip(WEIGHTS, (ocr, proximity, valid, cross))), 10)


def assess(candidates):
    norm, issues, consistent = validate({k: v["raw"] for k, v in candidates.items()})
    out = {}
    for k in NAMES:
        c = candidates.get(k, dict(raw="", ocr=0.0, proximity=0.0, line=None))
        cross = float(consistent) if k in MONEY else 0.5
        value = score(c["ocr"], c["proximity"], int(bool(norm[k])), cross)
        reason = issues.get(k, "Below 70%" if value < THRESHOLD else "Pass")
        out[k] = dict(
            **c,
            normalized=norm[k],
            confidence=value,
            cross=cross,
            valid=int(bool(norm[k])),
            reason=reason,
            review=reason != "Pass",
        )
    return out
