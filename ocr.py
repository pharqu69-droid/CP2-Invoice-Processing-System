"""Accept one bounded document, render it locally and retain OCR word evidence."""

from pathlib import Path
import os, io, shutil
from PIL import Image, ImageOps
import cv2
import numpy as np
import pypdfium2 as pdf
import pytesseract as tess

LIMIT = 10 * 1024 * 1024
PIXELS = 14_000_000
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
cv2.setNumThreads(1)


def engine():
    paths = [
        os.getenv("TESSERACT_CMD"),
        shutil.which("tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        str(Path(os.getenv("LOCALAPPDATA", "")) / "Programs/Tesseract-OCR/tesseract.exe"),
    ]
    for path in paths:
        if path and Path(path).is_file():
            tess.pytesseract.tesseract_cmd = path
            return path
    raise ValueError("Install Tesseract with English data. See guide page 2.")


def check_size(w, h):
    if min(w, h) < 30 or max(w, h) > 9000 or w * h > PIXELS:
        raise ValueError(
            "Page dimensions outside the supported range (up to 14 MP, 9000 px per side)."
        )


def decode(name, raw):
    ext = Path(name).suffix.lower()
    types = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".pdf": "PDF"}
    if ext not in types:
        raise ValueError("Choose a PDF, JPG or PNG invoice.")
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("Use a nonempty file up to 10 MiB.")
    try:
        if ext == ".pdf":
            if not raw.startswith(b"%PDF-"):
                raise ValueError("File content does not match PDF.")
            with pdf.PdfDocument(raw) as doc:
                if len(doc) != 1:
                    raise ValueError("Use a single-page invoice for this prototype.")
                page = doc[0]
                try:
                    w, h = page.get_size()
                    check_size(int(w * 2.5) + 1, int(h * 2.5) + 1)
                    return page.render(scale=2.5).to_pil().convert("RGB")
                finally:
                    page.close()
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as im:
            if im.format != types[ext]:
                raise ValueError("File type and extension disagree.")
            check_size(*im.size)
            if getattr(im, "n_frames", 1) != 1:
                raise ValueError("Use a single still image.")
            im.load()
            return ImageOps.exif_transpose(im).convert("RGB")
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Unreadable or damaged document. Choose another file.") from e


def preprocess(im):
    gray = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    scale = min(1600 / w, 2400 / h, 2.2)
    gray = cv2.resize(
        gray,
        None,
        fx=scale,
        fy=scale,
        interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA,
    )
    h, w = gray.shape
    edges = cv2.Canny(gray, 80, 180)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 720,
        threshold=max(35, w // 8),
        minLineLength=max(30, w // 3),
        maxLineGap=15,
    )
    slopes = []
    if lines is not None:
        for x, y, u, v in lines.reshape(-1, 4):
            angle = np.degrees(np.arctan2(float(v - y), float(u - x)))
            if abs(angle) <= 4:
                slopes.append(angle)
    correction = float(np.median(slopes)) if slopes else 0.0
    if abs(correction) > 0.12:
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), correction, 1.0)
        gray = cv2.warpAffine(gray, matrix, (w, h), borderValue=255)
    return gray, correction


def recognize(gray):
    engine()
    try:
        data = tess.image_to_data(
            gray, lang="eng", config="--psm 6", output_type=tess.Output.DICT, timeout=30
        )
    except Exception as e:
        raise ValueError(
            "OCR failed or timed out. Check English data with check.py, then try a clearer scan."
        ) from e
    lines = {}
    for i, text in enumerate(data["text"]):
        if not text.strip():
            continue
        key = tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))
        x, y, w, h = [int(data[k][i]) for k in ("left", "top", "width", "height")]
        lines.setdefault(key, []).append(
            dict(text=text.strip(), x=x, y=y, w=w, h=h, conf=float(data["conf"][i]))
        )
    if not lines:
        raise ValueError("No text detected. Select a readable printed invoice.")
    return sorted(lines.values(), key=lambda row: min(w["y"] for w in row))
