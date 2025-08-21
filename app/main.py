from __future__ import annotations
import io, os, time, uuid
from typing import List, Dict, Any
from fastapi import FastAPI, UploadFile, Form, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import pandas as pd
from loguru import logger
import fitz

from .schemas import ExtractionReport
from .parsing.pdf_pipeline import extract_pdf_text_mode, render_page_image
from .parsing.ocr_pipeline import ocr_page_to_df
from .parsing.normalizer import unify_columns, drop_empty_rows, dedupe, summarize_by_file, quality_report

APP_DIR = os.path.dirname(__file__)
OUTPUT_DIR = os.path.join(os.path.dirname(APP_DIR), "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

app = FastAPI(title="Bank Statement Extractor")
app.mount("/static", StaticFiles(directory=os.path.join(APP_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(APP_DIR, "templates"))

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/process")
async def process(files: List[UploadFile], account_type: str = Form(...)):
    assert account_type.lower() in {"savings","current","od"}, "Invalid account type"
    # Save uploaded files to tmp dir
    tmp_dir = os.path.join(OUTPUT_DIR, f"session_{uuid.uuid4().hex}")
    os.makedirs(tmp_dir, exist_ok=True)
    saved_paths = []
    for f in files:
        raw = await f.read()
        path = os.path.join(tmp_dir, f.filename)
        with open(path, "wb") as out:
            out.write(raw)
        saved_paths.append((path, f.filename))

    all_dfs = []
    anomalies: List[Dict[str,Any]] = []
    text_rows_total = 0
    ocr_rows_total = 0

    # Pass 1: pdfplumber text extraction
    for path, fname in saved_paths:
        df_text, an_text = extract_pdf_text_mode(path, fname)
        anomalies.extend(an_text)
        if not df_text.empty:
            all_dfs.append(df_text)
            text_rows_total += len(df_text)

        # Identify pages likely scanned that need OCR
        # We'll open via PyMuPDF and OCR those pages
        doc = fitz.open(path)
        pages_to_ocr = sorted({a["page"] for a in an_text if a.get("type") == "likely_scanned_page"})
        if not pages_to_ocr:
            # No text found anywhere? OCR all pages as fallback
            if df_text.empty:
                pages_to_ocr = list(range(1, doc.page_count+1))
        for pnum in pages_to_ocr:
            try:
                df_ocr, an_ocr = ocr_page_to_df(doc, pnum-1, fname, pnum)
                anomalies.extend(an_ocr)
                if not df_ocr.empty:
                    all_dfs.append(df_ocr)
                    ocr_rows_total += len(df_ocr)
            except Exception as e:
                anomalies.append({"type":"ocr_exception","file":fname,"page":pnum,"error":str(e)})
        doc.close()

    # Consolidate
    combined = unify_columns(all_dfs)
    combined = drop_empty_rows(combined)
    combined, dedupe_anoms = dedupe(combined)
    anomalies.extend(dedupe_anoms)

    # Add account_type column for downstream use
    combined["account_type"] = account_type.lower()

    # Quality report
    anomalies = quality_report(combined, anomalies)
    per_file = summarize_by_file(combined)

    # Write Excel
    ts = time.strftime("%Y%m%d-%H%M%S")
    out_path = os.path.join(OUTPUT_DIR, f"extracted-{ts}.xlsx")
    with pd.ExcelWriter(out_path, engine="xlsxwriter", datetime_format="yyyy-mm-dd") as writer:
        combined.to_excel(writer, index=False, sheet_name="Combined_Transactions")
        pd.DataFrame(per_file).to_excel(writer, index=False, sheet_name="Per_File_Summary")
        pd.DataFrame(anomalies).to_excel(writer, index=False, sheet_name="Anomalies_Report")
        meta = pd.DataFrame([{
            "text_rows": text_rows_total,
            "ocr_rows": ocr_rows_total,
            "files_count": len(saved_paths),
            "account_type": account_type.lower()
        }])
        meta.to_excel(writer, index=False, sheet_name="Metadata")

        # Auto-adjust column widths
        for sheet in ["Combined_Transactions","Per_File_Summary","Anomalies_Report","Metadata"]:
            try:
                ws = writer.sheets[sheet]
                df = combined if sheet=="Combined_Transactions" else (pd.DataFrame(per_file) if sheet=="Per_File_Summary" else (pd.DataFrame(anomalies) if sheet=="Anomalies_Report" else meta))
                for i, c in enumerate(df.columns):
                    width = max(10, min(60, int(df[c].astype(str).map(len).max() + 2)))
                    ws.set_column(i, i, width)
            except Exception:
                pass

    report = {
        "excel_path": out_path,
        "total_transactions": int(len(combined)),
        "files_summary": per_file,
        "anomalies": anomalies,
        "meta": {"text_rows": text_rows_total, "ocr_rows": ocr_rows_total}
    }
    return JSONResponse(report)

@app.get("/download")
async def download(path: str):
    # security: constrain to OUTPUT_DIR
    abspath = os.path.abspath(path)
    if not abspath.startswith(os.path.abspath(OUTPUT_DIR)):
        return JSONResponse({"error":"invalid path"}, status_code=400)
    if not os.path.exists(abspath):
        return JSONResponse({"error":"file not found"}, status_code=404)
    fname = os.path.basename(abspath)
    return FileResponse(abspath, filename=fname, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
