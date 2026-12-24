"""SQLite persistence. Each change and its event commit together."""

from contextlib import contextmanager
import sqlite3, csv, io, hashlib, uuid, json, time
from pathlib import Path
from fields import NAMES, validate, assess
from ocr import decode
from extract import process

DB = Path(__file__).resolve().parent / "local" / "records.sqlite3"
REVIEW = "Needs Review"
READY = "Ready for Approval"
ALLOWED = {
    "New": {"Processing"},
    "Processing": {REVIEW, READY},
    REVIEW: {READY, "Rejected"},
    READY: {READY, "Approved", "Rejected"},
}


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def init():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS documents(
            document_id INTEGER PRIMARY KEY, original_filename TEXT, safe_filename TEXT,
            file_hash TEXT UNIQUE, upload_time TEXT DEFAULT CURRENT_TIMESTAMP,
            status TEXT, processing_time_ms REAL, original BLOB, evidence TEXT);
        CREATE TABLE IF NOT EXISTS invoice_fields(
            field_id INTEGER PRIMARY KEY, document_id INTEGER REFERENCES documents,
            field_name TEXT, raw_value TEXT, normalized_value TEXT, corrected_value TEXT,
            confidence REAL, validation_status TEXT, UNIQUE(document_id,field_name));
        CREATE TABLE IF NOT EXISTS workflow_events(
            event_id INTEGER PRIMARY KEY, document_id INTEGER REFERENCES documents,
            previous_status TEXT, new_status TEXT, event_time TEXT DEFAULT CURRENT_TIMESTAMP, note TEXT);
        """)


def move(db, i, new, note):
    old = db.execute("SELECT status FROM documents WHERE document_id=?", (i,)).fetchone()[0]
    if new not in ALLOWED.get(old, set()):
        raise ValueError(f"Cannot move from {old} to {new}.")
    db.execute("UPDATE documents SET status=? WHERE document_id=?", (new, i))
    db.execute(
        "INSERT INTO workflow_events(document_id,previous_status,new_status,note) VALUES(?,?,?,?)",
        (i, old, new, note),
    )


def ingest(name, raw):
    start = time.perf_counter()
    image = decode(name, raw)
    digest = hashlib.sha256(raw).hexdigest()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        prev = db.execute(
            "SELECT document_id FROM documents WHERE file_hash=?", (digest,)
        ).fetchone()
        if prev:
            raise ValueError(f"Already saved as record #{prev[0]}. Open it under Records.")
        safe = uuid.uuid4().hex + Path(name).suffix.lower()
        i = db.execute(
            "INSERT INTO documents(original_filename,safe_filename,file_hash,status,original) VALUES(?,?,?,'New',?)",
            (Path(name).name, safe, digest, raw),
        ).lastrowid
        db.execute(
            "INSERT INTO workflow_events(document_id,new_status,note) VALUES(?,'New','File accepted')",
            (i,),
        )
        move(db, i, "Processing", "Started local OCR")
        try:
            result = process(image)
        except ValueError as e:
            result = dict(fields=assess({}), lines=[], error=str(e))
        for k, f in result["fields"].items():
            db.execute(
                "INSERT INTO invoice_fields(document_id,field_name,raw_value,normalized_value,confidence,validation_status) VALUES(?,?,?,?,?,?)",
                (i, k, f["raw"], f["normalized"], f["confidence"], f["reason"]),
            )
        db.execute(
            "UPDATE documents SET evidence=?,processing_time_ms=? WHERE document_id=?",
            (json.dumps(result), (time.perf_counter() - start) * 1000, i),
        )
        flagged = [k for k, f in result["fields"].items() if f["review"]]
        move(
            db,
            i,
            REVIEW if flagged else READY,
            result.get("error")
            or ("Check " + ", ".join(flagged) if flagged else "Initial checks passed"),
        )
    return i


def list_docs():
    with connect() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT document_id,original_filename,status,upload_time FROM documents ORDER BY document_id DESC"
            )
        ]


def get(i):
    with connect() as db:
        doc = dict(db.execute("SELECT * FROM documents WHERE document_id=?", (i,)).fetchone())
        doc["evidence"] = json.loads(doc["evidence"])
        doc["values"] = {
            r[0]: r[1] or r[2]
            for r in db.execute(
                "SELECT field_name,corrected_value,normalized_value FROM invoice_fields WHERE document_id=?",
                (i,),
            )
        }
        doc["events"] = [
            dict(r)
            for r in db.execute(
                "SELECT event_time,previous_status,new_status,note FROM workflow_events WHERE document_id=? ORDER BY event_id",
                (i,),
            )
        ]
        return doc


def verify(i, values, confirmed):
    if not confirmed:
        raise ValueError("Compare every field with the source, then confirm.")
    norm, issues, _ = validate(values)
    if issues:
        raise ValueError(" | ".join(NAMES[k] + " - " + v for k, v in issues.items()))
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        edits = {}
        for k, original, prior in db.execute(
            "SELECT field_name,normalized_value,corrected_value FROM invoice_fields WHERE document_id=?",
            (i,),
        ).fetchall():
            if norm[k] != (prior or original):
                edits[k] = [prior or original, norm[k]]
                db.execute(
                    "UPDATE invoice_fields SET corrected_value=? WHERE document_id=? AND field_name=?",
                    (norm[k], i, k),
                )
        move(db, i, READY, "Reviewer verified all fields. Changes " + json.dumps(edits))


def decide(i, choice, reason=""):
    if choice not in ("Approved", "Rejected"):
        raise ValueError("Choose a decision.")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        move(db, i, choice, reason.strip() or "Reviewer decision")


def csv_safe(s):
    return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s


def export():
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(["document_id", *NAMES])
    for item in list_docs()[::-1]:
        if item["status"] == "Approved":
            i = item["document_id"]
            values = get(i)["values"]
            writer.writerow([i, *[csv_safe(values[k]) for k in NAMES]])
    return text.getvalue().encode("utf-8-sig")
