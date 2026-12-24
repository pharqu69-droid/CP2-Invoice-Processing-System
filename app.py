"""Start with python -m streamlit run app.py from this folder."""

import streamlit as st
import records as store
from fields import NAMES
from ocr import decode
from extract import line_text

st.set_page_config(page_title="Invoice review", layout="wide")
store.init()
st.title("Invoice review")
st.caption("Capstone Project 2  /  Local prototype  /  Synthetic invoices only")
docs = store.list_docs()
with st.sidebar:
    st.header("Records")
    st.caption("Select a saved invoice to inspect its source and decision history.")
    options = {
        r["document_id"]: f"#{r['document_id']}  {r['original_filename']} · {r['status']}"
        for r in docs
    }
    if "next_doc" in st.session_state:
        st.session_state["record"] = st.session_state.pop("next_doc")
    selected = (
        st.selectbox("Saved invoices", list(options), format_func=options.get, key="record")
        if docs
        else None
    )
    st.divider()
    st.metric("Needs review", sum(r["status"] == store.REVIEW for r in docs))
    st.metric("Approved", sum(r["status"] == "Approved" for r in docs))
    st.download_button(
        "Download approved CSV",
        store.export(),
        "approved.csv",
        "text/csv",
        disabled=not any(r["status"] == "Approved" for r in docs),
    )
    st.caption(
        "Originals, decisions and corrections stay in local/records.sqlite3. Times are UTC."
    )

with st.expander("Add an invoice", expanded=not docs):
    upload = st.file_uploader(
        "One printed English page · PDF, JPG or PNG · up to 10 MiB",
        type=["pdf", "jpg", "jpeg", "png"],
    )
    if st.button("Process invoice", type="primary", disabled=upload is None):
        try:
            with st.spinner("Reading text and checking seven fields…"):
                st.session_state.next_doc = store.ingest(upload.name, upload.getvalue())
            st.rerun()
        except ValueError as e:
            st.error(str(e))

if selected is None:
    st.info(
        "Start with data/dev/T01-01.pdf. Then try practice/review.pdf to learn manual correction."
    )
    st.stop()

doc = store.get(selected)
ev = doc["evidence"]
status = doc["status"]
locked = status in ("Approved", "Rejected")
st.subheader(f"Record #{selected}  ·  {status}")
st.text(doc["original_filename"])
if "error" in ev:
    st.warning(ev["error"])
if status == store.REVIEW:
    st.warning(
        "Check the flagged fields against the source. You can reject an inconsistent invoice."
    )
if status == store.READY:
    st.info(
        "Check the saved values and make a human decision. An invoice is never approved automatically."
    )
if locked:
    st.success("Decision recorded. This record is read-only.")
a, b = st.columns([1.08, 1], gap="large")
with a:
    st.markdown("#### Original invoice")
    st.image(decode(doc["safe_filename"], doc["original"]), width="stretch")
    with st.expander("OCR text and coordinates"):
        st.text("\n".join(f"{i}. {line_text(line)}" for i, line in enumerate(ev["lines"], 1)))
        st.json({k: v for k, v in ev.items() if k != "fields"}, expanded=False)
with b:
    st.markdown("#### Review fields")
    st.caption(
        "Scores and flags refer to the original extraction. Edits appear in the history below."
    )
    values = {}
    for k, label in NAMES.items():
        f = ev["fields"][k]
        values[k] = st.text_input(
            label,
            value=doc["values"][k],
            disabled=locked,
            key=f'{selected}-{len(doc["events"])}-{k}',
        )
        st.caption(f"{f['confidence']:.1%}  ·  {f['reason']}")
    if not locked:
        st.caption(
            "Use YYYY-MM-DD for dates and two decimal places for RM amounts. Press Enter after typing."
        )
        if st.checkbox(
            "I checked all seven values against the original.",
            key=f'check-{selected}-{len(doc["events"])}',
        ):
            if st.button("Save verified values", type="primary"):
                try:
                    store.verify(selected, values, True)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        if values != doc["values"]:
            st.warning("Save your changes before approval. Rejecting discards unsaved changes.")
        st.divider()
        reason = st.text_input("Decision note (optional)", key=f"note-{selected}")
        yes, no = st.columns(2)
        if yes.button("Approve", disabled=status != store.READY or values != doc["values"]):
            store.decide(selected, "Approved", reason)
            st.rerun()
        if no.button("Reject"):
            store.decide(selected, "Rejected", reason)
            st.rerun()
st.markdown("#### Original extraction")
st.caption(
    "Score = 40% OCR + 30% proximity + 20% format + 10% consistency. Any mandatory failure triggers review."
)
st.dataframe(
    [
        dict(
            Field=NAMES[k],
            Raw=v["raw"],
            Normalized=v["normalized"],
            OCR=round(v["ocr"], 3),
            Proximity=v["proximity"],
            Format=v["valid"],
            Consistency=v["cross"],
            Score=f"{v['confidence']:.1%}",
            Check=v["reason"],
            Line=v["line"],
        )
        for k, v in ev["fields"].items()
    ],
    hide_index=True,
)
st.markdown("#### Workflow history")
st.dataframe(doc["events"], hide_index=True)
