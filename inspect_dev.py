"""Inspect intermediate results for one development invoice, without writing to SQLite."""

from pathlib import Path
import argparse, json, csv
from PIL import Image
from ocr import decode, preprocess, recognize
from extract import extract, line_text
from fields import NAMES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", default="T01-01.pdf")
    name = parser.parse_args().name
    root = Path(__file__).resolve().parent
    folder = root / "data/dev"
    with (folder / "truth.csv").open(encoding="utf8", newline="") as f:
        truth = next((r for r in csv.DictReader(f) if r["file"] == name), None)
    if truth is None:
        raise SystemExit("Use only a filename listed in data/dev/truth.csv.")
    out = root / "inspection" / name
    out.mkdir(parents=True, exist_ok=True)
    im = decode(name, (folder / name).read_bytes())
    gray, angle = preprocess(im)
    Image.fromarray(gray).save(out / "preprocessed.png")
    print(
        "Original pixels",
        im.size,
        "Grayscale pixels",
        gray.shape[::-1],
        "Rotation correction",
        round(angle, 3),
    )
    lines = recognize(gray)
    (out / "words.json").write_text(json.dumps(lines, indent=2), encoding="utf8")
    for i, row in enumerate(lines, 1):
        print(i, line_text(row))
    fields = extract(lines, gray.shape[0])
    (out / "fields.json").write_text(json.dumps(fields, indent=2), encoding="utf8")
    print()
    for k, v in fields.items():
        print(
            NAMES[k],
            repr(v["raw"]),
            "->",
            repr(v["normalized"]),
            "expected",
            repr(truth[k]),
            f"{v['confidence']:.1%}",
            v["reason"],
        )
    print("Inspect files in", out)


if __name__ == "__main__":
    main()
