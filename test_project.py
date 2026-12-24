"""Synthetic unit, negative and integration tests. No held-out documents are used."""

import unittest, io, tempfile, csv
from pathlib import Path
from PIL import Image
from fields import normalize, score, validate, assess, THRESHOLD
from extract import pipeline
from ocr import decode, LIMIT
import records as db
from evaluate import metrics
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent
GOOD = dict(
    supplier="Demo Goods",
    number="INV-100",
    invoice_date="2026-01-01",
    due_date="2026-01-30",
    subtotal="100.00",
    tax="8",
    total="108.00",
)


class Rules(unittest.TestCase):
    def test_date(self):
        self.assertEqual(normalize("due_date", "14/03/2026"), "2026-03-14")
        self.assertEqual(normalize("due_date", "29 Feb 2024"), "2024-02-29")
        self.assertEqual(normalize("due_date", "31/02/2026"), "")

    def test_money(self):
        self.assertEqual(normalize("tax", "RM 1,234.5"), "1234.50")
        self.assertEqual(normalize("tax", "RM3 , 343.75"), "3343.75")
        self.assertEqual(normalize("tax", "RM1,23.90"), "")
        self.assertEqual(normalize("tax", "RMS53.12"), "")

    def test_split_identifier(self):
        self.assertEqual(normalize("number", "inv-69679-1 1"), "INV-69679-11")

    def test_boundary(self):
        self.assertEqual(score(0.375, 1.0, 1, 0.5), THRESHOLD)
        for ocr, review in [(0.375, False), (0.374, True)]:
            f = assess({"supplier": dict(raw="Demo Goods", ocr=ocr, proximity=1.0)})
            self.assertEqual(f["supplier"]["review"], review)

    def test_validation_overrides_confidence(self):
        f = assess(
            {k: dict(raw=v, ocr=0.98, proximity=1.0) for k, v in dict(GOOD, total="118").items()}
        )
        self.assertTrue(f["total"]["review"])
        self.assertGreater(f["total"]["confidence"], THRESHOLD)

    def test_tolerance(self):
        self.assertFalse(validate(dict(GOOD, total="108.05"))[1])
        self.assertIn("total", validate(dict(GOOD, total="108.06"))[1])

    def test_missing_and_date_order(self):
        self.assertTrue(assess({})["number"]["review"])
        self.assertIn("due_date", validate(dict(GOOD, due_date="2025-12-30"))[1])

    def test_metrics(self):
        m = metrics(
            [
                dict(correct=c, present=p, review=r)
                for c, p, r in [(1, 1, 0), (0, 1, 0), (0, 0, 1)]
            ]
        )
        self.assertEqual((m["TP"], m["FP"], m["FN"]), (1, 1, 2))
        self.assertEqual(m["routing_recall"], 0.5)
        self.assertEqual(m["F1"], 0.4)
        self.assertEqual(metrics([dict(correct=1, present=1, review=0)])["routing_recall"], "N/A")


class Inputs(unittest.TestCase):
    def test_unsupported(self):
        with self.assertRaises(ValueError):
            decode("x.txt", b"abc")

    def test_corrupt(self):
        with self.assertRaises(ValueError):
            decode("x.png", b"bad")

    def test_too_big(self):
        with self.assertRaises(ValueError):
            decode("x.png", bytes(LIMIT + 1))

    def test_wrong_type(self):
        with self.assertRaises(ValueError):
            decode("x.jpg", (ROOT / "data/dev/T01-02.png").read_bytes())

    def test_empty_ocr(self):
        b = io.BytesIO()
        Image.new("RGB", (400, 420), "white").save(b, format="PNG")
        with self.assertRaisesRegex(ValueError, "No text"):
            pipeline("blank.png", b.getvalue())

    def test_multiple_pages(self):
        b = io.BytesIO()
        c = Canvas(b)
        c.showPage()
        c.showPage()
        c.save()
        with self.assertRaisesRegex(ValueError, "single-page"):
            decode("two.pdf", b.getvalue())

    def test_image_formats(self):
        for name in ["T01-02.png", "T01-03.jpg"]:
            self.assertTrue(pipeline(name, (ROOT / "data/dev" / name).read_bytes())["lines"])


class Workflow(unittest.TestCase):
    def setUp(self):
        old = db.DB
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, db, "DB", old)
        db.DB = Path(tmp.name) / "sample.db"
        db.init()

    def test_full_path(self):
        raw = (ROOT / "practice/review.pdf").read_bytes()
        i = db.ingest("one.pdf", raw)
        with self.assertRaisesRegex(ValueError, "Already saved"):
            db.ingest("renamed.pdf", raw)
        self.assertEqual(db.get(i)["status"], db.REVIEW)
        with self.assertRaises(ValueError):
            db.decide(i, "Approved")
        with self.assertRaises(ValueError):
            db.verify(i, GOOD, False)
        with self.assertRaises(ValueError):
            db.verify(i, dict(GOOD, tax=""), True)
        corrected = dict(
            GOOD,
            supplier="Demo Zelvi Works",
            number="INV-9021",
            invoice_date="2026-11-01",
            due_date="2026-12-01",
        )
        db.verify(i, corrected, True)
        self.assertEqual(db.get(i)["status"], db.READY)
        db.decide(i, "Approved")
        with self.assertRaises(ValueError):
            db.decide(i, "Rejected")
        j = db.ingest("two.pdf", (ROOT / "practice/reject.pdf").read_bytes())
        db.decide(j, "Rejected", "Inconsistent source")
        out = list(csv.DictReader(io.StringIO(db.export().decode("utf-8-sig"))))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["number"], "INV-9021")
        self.assertEqual(db.get(i)["evidence"]["fields"]["number"]["normalized"], "")
        self.assertEqual(
            [e["new_status"] for e in db.get(i)["events"]],
            ["New", "Processing", db.REVIEW, db.READY, "Approved"],
        )

    def test_interface(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=45).run()

        def click(label):
            button = next(b for b in app.button if b.label == label)
            self.assertFalse(button.disabled)
            button.click().run()
            self.assertFalse(app.exception)

        def upload(name):
            app.get("file_uploader")[0].upload(
                name, (ROOT / "practice" / name).read_bytes(), "application/pdf"
            ).run()
            click("Process invoice")

        upload("review.pdf")
        self.assertTrue(next(b for b in app.button if b.label == "Approve").disabled)
        for widget, val in zip(
            app.text_input,
            [
                "Demo Zelvi Works",
                "INV-9021",
                "2026-11-01",
                "2026-12-01",
                "100.00",
                "8.00",
                "108.00",
            ],
        ):
            widget.set_value(val)
        app.checkbox[0].check().run()
        click("Save verified values")
        click("Approve")
        upload("reject.pdf")
        click("Reject")
        self.assertEqual([r["status"] for r in db.list_docs()], ["Rejected", "Approved"])


if __name__ == "__main__":
    unittest.main()
