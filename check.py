from importlib.metadata import version
from ocr import engine
from pathlib import Path
import pytesseract as tess
import platform, sqlite3, sys, json
from extract import pipeline

ROOT = Path(__file__).resolve().parent


def environment():
    path = engine()
    langs = tess.get_languages(config="")
    if "eng" not in langs:
        raise ValueError("English OCR data (eng) missing. Install it with Tesseract.")
    return dict(
        OS=platform.platform(),
        CPU=platform.processor(),
        Python=platform.python_version(),
        SQLite=sqlite3.sqlite_version,
        Tesseract=str(tess.get_tesseract_version()).splitlines()[0],
        languages=langs,
        packages={
            r.split("==")[0]: version(r.split("==")[0])
            for r in (ROOT / "requirements.txt").read_text().splitlines()
            if r
        },
    )


if __name__ == "__main__":
    print("Interpreter", sys.executable)
    print(json.dumps(environment(), indent=2))
    p = ROOT / "data/dev/T01-01.pdf"
    r = pipeline(p.name, p.read_bytes())
    for k, f in r["fields"].items():
        print(k, f["normalized"], f["reason"])
    print("OCR ran successfully. Compare the values above with the sample PDF.")
