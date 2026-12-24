"""Rebuild the synthetic corpus in a fresh data directory. No real identities."""

from pathlib import Path
import csv, random, io, hashlib, datetime as dt
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from PIL import Image, ImageFilter
import pypdfium2 as pdf

ROOT = Path(__file__).resolve().parent
KEYS = "supplier number invoice_date due_date subtotal tax total".split()
# Each layout defines its own sequence, x offsets, vertical spacing, labels and font.
LAYOUT = [
    (
        "Helvetica",
        [0, 1, 2, 3, 4, 5, 6],
        [48, 48, 48, 48, 250, 250, 250],
        [115, 173, 207, 241, 480, 516, 562],
        "Supplier|Invoice No|Invoice Date|Due Date|Subtotal|Tax|Grand Total",
    ),
    (
        "Times-Roman",
        [0, 2, 3, 1, 4, 5, 6],
        [65, 225, 225, 225, 65, 65, 65],
        [102, 161, 191, 221, 410, 455, 510],
        "Vendor|Bill No|Date|Payment Due|Sub Total|SST|Total",
    ),
    (
        "Helvetica",
        [1, 0, 3, 2, 4, 5, 6],
        [215, 55, 55, 55, 190, 190, 190],
        [95, 151, 205, 239, 513, 546, 579],
        "From|Invoice #|Issue Date|Due Date|Subtotal|VAT|Amount Due",
    ),
    (
        "Courier",
        [0, 1, 2, 3, 4, 5, 6],
        [48, 150, 150, 150, 48, 48, 48],
        [108, 170, 210, 250, 435, 470, 515],
        "Supplier|Invoice ID|Date|Pay By|Net Amount|GST|Total Due",
    ),
    (
        "Times-Roman",
        [2, 1, 0, 3, 4, 5, 6],
        [240, 240, 44, 240, 95, 95, 95],
        [99, 132, 177, 225, 485, 530, 575],
        "Seller|Invoice Number|Invoice Date|Due Date|Sub-total|Tax|Grand Total",
    ),
    (
        "Helvetica",
        [0, 1, 3, 2, 4, 5, 6],
        [110, 48, 240, 240, 210, 210, 210],
        [94, 140, 191, 225, 425, 456, 495],
        "Supplier Name|Bill No.|Date|Due On|Subtotal|SST|Balance Due",
    ),
    (
        "Times-Roman",
        [1, 2, 0, 3, 4, 5, 6],
        [45, 45, 100, 45, 255, 255, 255],
        [111, 145, 203, 263, 475, 505, 551],
        "Vendor|Invoice No.|Issue Date|Payment Due|Net Amount|Sales Tax|Total Amount",
    ),
    (
        "Courier",
        [0, 2, 3, 1, 4, 5, 6],
        [42, 170, 170, 42, 120, 120, 120],
        [110, 185, 222, 277, 460, 500, 555],
        "Billed By|Invoice #|Date|Pay By|Sub Total|VAT|Amount Due",
    ),
]
# dpi, rotation in degrees, blur radius in pixels, extension
CASES = [
    (180, 0, 0, "pdf"),
    (150, 0, 0, "png"),
    (110, 0, 0, "jpg"),
    (130, 1, 0, "png"),
    (145, -2, 0.55, "jpg"),
    (105, 0, 0.8, "pdf"),
    (125, 3, 0.5, "png"),
    (96, -3, 0.65, "jpg"),
    (170, -1, 0.7, "pdf"),
    (90, 2, 0.9, "png"),
]


def render(raw, scale):
    with pdf.PdfDocument(raw) as doc:
        page = doc[0]
        try:
            return page.render(scale=scale).to_pil().convert("RGB")
        finally:
            page.close()


def draw(t, k, fields, rng):
    font, order, xs, ys, aliases = LAYOUT[t - 1]
    labels = aliases.split("|")
    vals = list(fields.values())
    for j in (2, 3):
        vals[j] = dt.date.fromisoformat(vals[j]).strftime(
            ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"][k % 4]
        )
    for j in (4, 5, 6):
        vals[j] = ("RM " if k % 2 == 0 else "RM") + format(float(vals[j]), ",.2f")
    mem = io.BytesIO()
    c = Canvas(mem, pagesize=(595, 760), invariant=1)
    c.setFillColorRGB(0.08, 0.22, 0.32)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(45 if t % 2 else 390, 710, "INVOICE")
    c.setLineWidth(1.4)
    c.setStrokeColorRGB(0.1, 0.45, 0.46)
    for y in (690, 435, 117):
        c.line(42, y, 551, y)
    c.setFillColorRGB(0.07, 0.09, 0.12)
    for j, x, y in zip(order, xs, ys):
        size = 12 if font == "Courier" else 14
        c.setFont(font, size)
        label = labels[j] + ":"
        x += rng.randint(-4, 4)
        y = 760 - y
        c.drawString(x, y, label)
        offset = max(113 if j else 0, c.stringWidth(label, font, size) + 12)
        if t in (3, 6, 8) and j == 0:
            c.drawString(x, y - 21, vals[j])
        else:
            c.drawString(x + offset, y, vals[j])
    c.setFont("Helvetica", 11)
    c.drawString(46, 397, "DESCRIPTION")
    c.drawString(46, 369, "Office supplies     /     Single delivery")
    c.drawString(46, 83, "SYNTHETIC SAMPLE     /     FOR CLASSROOM USE ONLY")
    c.save()
    return mem.getvalue()


def make(folder, templates):
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    for t in templates:
        for k, (dpi, angle, blur, ext) in enumerate(CASES):
            seed = 2026122400 + t * 10 + k
            rng = random.Random(seed)
            doc_id = f"T{t:02d}-{k+1:02d}"
            name = doc_id + "." + ext
            supplier = (
                "Demo "
                + rng.choice(["Zelvi", "Orluna", "Vexel", "Nuvora", "Paviko"])
                + " "
                + rng.choice(["Works", "Supply", "Paper", "Labs"])
                + " "
                + str(10 * t + k)
            )
            date = dt.date(2026, 1, 1) + dt.timedelta(days=rng.randint(0, 310))
            sub = rng.randint(1500, 348000)
            tax = (sub * rng.choice([6, 8]) + 50) // 100
            fields = dict(
                zip(
                    KEYS,
                    [
                        supplier,
                        f"INV-{rng.randint(10000,99999)}-{t}{k}",
                        date.isoformat(),
                        (date + dt.timedelta(days=rng.choice([14, 30, 45]))).isoformat(),
                        *[f"{v//100}.{v%100:02d}" for v in [sub, tax, sub + tax]],
                    ],
                )
            )
            raw = draw(t, k, fields, rng)
            if k != 0:
                im = render(raw, dpi / 72)
                im = im.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor="white")
                if blur:
                    im = im.filter(ImageFilter.GaussianBlur(blur))
                mem = io.BytesIO()
                if ext == "pdf":
                    c = Canvas(mem, pagesize=(595, 760), invariant=1)
                    c.drawImage(ImageReader(im), 0, 0, 595, 760)
                    c.save()
                else:
                    im.save(mem, "JPEG" if ext == "jpg" else "PNG", quality=82)
                raw = mem.getvalue()
            (folder / name).write_bytes(raw)
            rows.append(
                dict(
                    file=name,
                    template=t,
                    **fields,
                    seed=seed,
                    dpi="vector" if k == 0 else dpi,
                    angle=angle,
                    blur=blur,
                    sha256=hashlib.sha256(raw).hexdigest(),
                )
            )
    with (folder / "truth.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(folder.name, len(rows), "invoices + truth.csv")


if __name__ == "__main__":
    if (ROOT / "data").exists():
        raise SystemExit(
            "Data already present. Rebuild only in a fresh project copy without data."
        )
    make(ROOT / "data/dev", range(1, 7))
    make(ROOT / "data/heldout", range(7, 9))
