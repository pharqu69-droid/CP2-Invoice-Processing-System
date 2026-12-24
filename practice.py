"""Two extra practice documents outside the experiment."""

from pathlib import Path
from reportlab.pdfgen.canvas import Canvas


def make():
    folder = Path(__file__).resolve().parent / "practice"
    folder.mkdir(exist_ok=True)
    for file, label, amount in [
        ("review", "Document reference", "108.00"),
        ("reject", "Invoice No", "118.00"),
    ]:
        c = Canvas(str(folder / (file + ".pdf")), pagesize=(595, 760), invariant=1)
        c.setFont("Helvetica-Bold", 21)
        c.drawString(50, 690, "INVOICE")
        c.setFont("Helvetica", 15)
        for i, (key, value) in enumerate(
            [
                ("Supplier", "Demo Zelvi Works"),
                (label, "INV-9021"),
                ("Invoice Date", "2026-11-01"),
                ("Due Date", "2026-12-01"),
                ("Subtotal", "RM 100.00"),
                ("Tax", "RM 8.00"),
                ("Total", "RM " + amount),
            ]
        ):
            y = 620 - 48 * i - (100 if i >= 4 else 0)
            c.drawString(50, y, key + ":")
            c.drawString(255, y, value)
        c.setFont("Helvetica", 11)
        c.drawString(50, 80, "PRACTICE ONLY   /   EXCLUDE FROM SCORES")
        c.save()


if __name__ == "__main__":
    make()
