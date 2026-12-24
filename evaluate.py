"""Run on dev, freeze code and inputs, then score held-out originals once."""

import argparse, csv, hashlib, json, statistics, time, shutil
from datetime import datetime, timezone
from pathlib import Path
from check import environment
from extract import pipeline
from fields import NAMES, assess, THRESHOLD, WEIGHTS
from records import csv_safe

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "results"


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf8")


def table(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for row in rows:
            w.writerow({k: csv_safe(v) if isinstance(v, str) else v for k, v in row.items()})


def ratio(a, b):
    return a / b if b else "N/A"


def metrics(rows):
    n = len(rows)
    tp = sum(r["correct"] for r in rows)
    fn = n - tp
    fp = sum(r["present"] and not r["correct"] for r in rows)
    routed = sum(r["review"] for r in rows)
    caught = sum(r["review"] and not r["correct"] for r in rows)
    return dict(
        cases=n,
        TP=tp,
        FP=fp,
        FN=fn,
        accuracy=ratio(tp, n),
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, n),
        F1=ratio(2 * tp, 2 * tp + fp + fn),
        reviewed=routed,
        review_rate=ratio(routed, n),
        errors_caught=caught,
        errors_missed=fn - caught,
        routing_recall=ratio(caught, fn),
    )


def snapshot():
    paths = sorted(
        [
            *ROOT.glob("*.py"),
            ROOT / "requirements.txt",
            ROOT / ".streamlit/config.toml",
            *DATA.glob("*/*"),
        ]
    )
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in paths
        if p.is_file()
    }


def load(split):
    folder = DATA / split
    with (folder / "truth.csv").open(encoding="utf-8-sig", newline="") as f:
        truth = list(csv.DictReader(f))
    expected = range(1, 7) if split == "dev" else range(7, 9)
    ids = {f"T{t:02d}-{i:02d}" for t in expected for i in range(1, 11)}
    if len(truth) != len(ids) or {Path(r["file"]).stem for r in truth} != ids:
        raise SystemExit("Dataset count or split differs from design.")
    for r in truth:
        p = folder / r["file"]
        if p.parent != folder or hashlib.sha256(p.read_bytes()).hexdigest() != r["sha256"]:
            raise SystemExit("Source file changed. Restore the original dataset.")
    return truth


def run(split, truth, dest, repeats):
    # One practice run on dev outside the measured sample.
    warm = DATA / "dev/T01-01.pdf"
    pipeline(warm.name, warm.read_bytes())
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "evidence").mkdir()
    write_json(dest / "environment.json", environment())
    write_json(dest / "files.json", snapshot())
    cases, times = [], []
    for i, r in enumerate(truth, 1):
        name = r["file"]
        raw = (DATA / split / name).read_bytes()
        print(f"{i}/{len(truth)}  {name}", flush=True)
        for trial in range(1, repeats + 1):
            start = time.perf_counter()
            try:
                result = pipeline(name, raw)
                error = ""
            except Exception as e:
                error = type(e).__name__ + " " + str(e)
                result = dict(fields=assess({}), lines=[], error=error)
                print("Failed attempt:", error)
            ms = (time.perf_counter() - start) * 1000
            values = {k: v["normalized"] for k, v in result["fields"].items()}
            if trial == 1:
                first = values
                write_json(dest / "evidence" / (name + ".json"), result)
                for k, v in result["fields"].items():
                    cases.append(
                        dict(
                            file=name,
                            template=r["template"],
                            dpi=r["dpi"],
                            angle=int(r["angle"]),
                            blur=r["blur"],
                            field=k,
                            expected=r[k],
                            raw=v["raw"],
                            prediction=values[k],
                            present=int(bool(v["raw"])),
                            correct=int(values[k] == r[k]),
                            confidence=v["confidence"],
                            review=int(v["review"]),
                            reason=v["reason"],
                            line=v["line"],
                            failure=error,
                        )
                    )
            times.append(
                dict(
                    file=name,
                    trial=trial,
                    ms=round(ms, 4),
                    failed=int(bool(error)),
                    error=error,
                    differs_from_first=int(first != values),
                )
            )
    groups = [dict(group="Overall", **metrics(cases))]
    for k in NAMES:
        groups.append(dict(group=k, **metrics([r for r in cases if r["field"] == k])))
    for t in sorted(set(r["template"] for r in cases)):
        groups.append(
            dict(group="Layout " + t, **metrics([r for r in cases if r["template"] == t]))
        )
    table(dest / "metrics.csv", groups)
    table(dest / "fields.csv", cases)
    table(dest / "times.csv", times)
    durations = [r["ms"] for r in times]
    means = [statistics.mean(a["ms"] for a in times if a["file"] == r["file"]) for r in truth]
    timing = dict(
        documents=len(truth),
        attempts=len(times),
        failed_attempts=sum(r["failed"] for r in times),
        mean_ms=statistics.mean(durations),
        sample_sd_ms=statistics.stdev(durations),
        sd_of_invoice_means_ms=statistics.stdev(means),
        different_repeats=sum(r["differs_from_first"] for r in times),
        scope="Decode through routing, including failures. File reads, warm-up, SQLite and human time excluded.",
    )
    write_json(dest / "timing.json", timing)
    print(groups[0], timing, sep="\n")
    print("Saved to", dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["dev", "freeze", "test"])
    stage = parser.parse_args().stage
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    freeze = OUT / "freeze.json"
    if stage == "dev":
        run("dev", load("dev"), OUT / ("dev-" + stamp), 1)
    elif stage == "freeze":
        if freeze.exists() or (OUT / "test").exists():
            raise SystemExit("A freeze already exists. Keep the original evaluation intact.")
        runs = sorted(OUT.glob("dev-*/metrics.csv"))
        if not runs:
            raise SystemExit("Run python evaluate.py dev first.")
        last = runs[-1].parent
        files = snapshot()
        if json.loads((last / "files.json").read_text(encoding="utf8")) != files:
            raise SystemExit("Files changed. Repeat the dev evaluation before freezing.")
        if json.loads((last / "environment.json").read_text(encoding="utf8")) != environment():
            raise SystemExit("Use the environment from your latest dev evaluation.")
        shutil.make_archive(str(OUT / "frozen_source"), "zip", root_dir=ROOT, base_dir="data")
        import zipfile

        with zipfile.ZipFile(OUT / "frozen_source.zip", "a") as archive:
            for path in files:
                if not path.startswith("data/"):
                    archive.write(ROOT / path, path)
        write_json(
            freeze,
            dict(
                utc=stamp,
                dev=last.name,
                threshold=THRESHOLD,
                weights=WEIGHTS,
                files=files,
                environment=environment(),
            ),
        )
        print("Frozen. Keep results/freeze.json and frozen_source.zip unchanged.")
    else:
        if not freeze.exists():
            raise SystemExit("Finish development and run python evaluate.py freeze first.")
        if (OUT / "test").exists():
            raise SystemExit(
                "Test folder already exists. Keep the original run and document any interruption."
            )
        saved = json.loads(freeze.read_text(encoding="utf8"))
        if saved["files"] != snapshot() or saved["environment"] != environment():
            raise SystemExit(
                "Files or environment differ from freeze. Restore the frozen version first."
            )
        run("heldout", load("heldout"), OUT / "test", 3)


if __name__ == "__main__":
    main()
