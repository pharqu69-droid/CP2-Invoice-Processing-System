"""Locate a label, rank nearby values, then keep the winning evidence."""

import re
from statistics import mean
from fields import normalize, assess, MONEY
from ocr import decode, preprocess, recognize

LABELS = {
    "supplier": r"supplier(?: name)?|vendor|from|seller|billed by",
    "number": r"(?:invoice|bill)\s*(?:number|no\.?|id|#)",
    "invoice_date": r"invoice date|issue date|date",
    "due_date": r"due date|payment due|due on|pay by",
    "subtotal": r"sub[ -]?total|net amount",
    "tax": r"(?:sales )?tax|vat|gst|sst",
    "total": r"grand total|total amount|amount due|balance due|total due|total",
}
PATTERNS = {
    k: re.compile(r"^\s*(?:" + s + r")(?=\s|:|$)\s*[:#|]?\s*", re.I) for k, s in LABELS.items()
}


def line_text(row):
    return " ".join(w["text"] for w in row)


def extract(rows, height):
    best = {}

    def offer(key, words, proximity, index):
        if not words:
            return
        raw = line_text(words).strip(" :|")
        if not raw:
            return
        conf = [min(w["conf"], 100) / 100 for w in words if w["conf"] >= 0]
        ocr = mean(conf) if conf else 0.0
        region = words[0]["y"] / height
        position = region if key in MONEY else 1 - region
        # Labels are exact aliases. Validity, distance, OCR and region break ties.
        rank = 0.4 * bool(normalize(key, raw)) + 0.3 * proximity + 0.2 * ocr + 0.1 * position
        if key not in best or rank > best[key][0]:
            best[key] = (rank, dict(raw=raw, ocr=ocr, proximity=proximity, line=index + 1))

    for i, row in enumerate(rows):
        text = line_text(row)
        for k, pattern in PATTERNS.items():
            match = pattern.match(text)
            if not match:
                continue
            rest = text[match.end() :]
            if rest:
                words = [dict(w) for w in row[-len(rest.split()) :]]
                words[0]["text"] = rest.split()[0]
                offer(k, words, 1.0, i)
            if i + 1 < len(rows) and (not rest or not normalize(k, rest)):
                nxt = rows[i + 1]
                if nxt[0]["y"] - row[0]["y"] < 0.065 * height and not any(
                    p.match(line_text(nxt)) for p in PATTERNS.values()
                ):
                    offer(k, nxt, 0.7, i + 1)
        if row[0]["y"] < height * 0.32 and re.search(
            r"\b(?:ltd|sdn bhd|inc|llc)\.?$", text, re.I
        ):
            offer("supplier", row, 0.0, i)
    return assess({k: pair[1] for k, pair in best.items()})


def process(im):
    gray, angle = preprocess(im)
    rows = recognize(gray)
    return dict(
        fields=extract(rows, gray.shape[0]),
        lines=rows,
        angle=angle,
        height=gray.shape[0],
        width=gray.shape[1],
    )


def pipeline(name, raw):
    return process(decode(name, raw))
