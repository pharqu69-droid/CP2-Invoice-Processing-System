# Invoice review | Capstone Project 2

Read CP2_Windows_Guide.pdf first. This is a working reference implementation for a single local reviewer and synthetic printed English invoices. Use it to learn the code, verify the methods, and record your own work. Disclose assistance in line with your course rules.

## First run on 64-bit Windows

Install Python 3.12 and Tesseract 5 with English data. Use VS Code to open the extracted CP2 folder. Open a **Command Prompt** terminal, not the Python prompt. Run each command separately.

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python check.py
python -m streamlit run app.py
```

Open http://127.0.0.1:8501 and upload data/dev/T01-01.pdf. Then try practice/review.pdf and practice/reject.pdf. Ctrl+C ends the server. Activate the environment again in every new Command Prompt session.

## Study and test

```bat
python inspect_dev.py T02-04.png
python -m unittest -v
python evaluate.py dev
```

Keep data/heldout closed during development. The invoices and truth files are already included. To reproduce the generator, copy the Python scripts and requirements to a fresh folder with no data directory and run python generate.py there using your environment. Never overwrite the evaluated data. The 2 extra practice files come from practice.py. No internet or external OCR service is used during processing.

After final development, review the outputs and tests before running these commands once, separately.

```bat
python evaluate.py freeze
python evaluate.py test
```

Retain results/test, results/frozen_source.zip and results/freeze.json. Use your own measurements for the report. All development and final measurements exclude the interactive database. Example results from a Linux development check are in reference_dev only. No held-out results are supplied.

## Limits

Use synthetic data only. Files stay in the local SQLite database, with an internal name. No login, payment, remote deployment, handwriting, multi-page import or line-item accounting is included. OCR assumes upright pages with modest skew. The synthetic designs use shared vocabulary. Holdout performance is evidence about these layouts only.
