# Bank Statement Extractor (Web)

A production-ready starter that lets users upload **multiple bank statement PDFs**, choose **account type** (Savings / OD / Current), and generates a **single Excel workbook** with:
- `Combined_Transactions` (standard schema across banks)
- `Per_File_Summary`
- `Anomalies_Report` (confidence, duplicates, running-balance issues, date parsing issues)
- `Metadata` (pipeline stats, OCR usage, versions)

## Why this works well
- **Hybrid extraction**: pdfplumber (stream + lattice passes) + **OCR fallback** (PyMuPDF render + Tesseract).
- **Schema unification**: robust column mapper with fuzzy synonyms (Date, Narration/Description, Debit/Credit/Amount/Balance etc.).
- **Safety nets**: duplicate detection, running-balance continuity checks, page coverage counters.
- **Deterministic**: no cloud APIs; runs fully offline (optional: plug your preferred cloud OCR later).

## Quick Start (Windows-friendly)

1. Install **Python 3.10+** and **Tesseract**:
   - Windows Tesseract: https://github.com/UB-Mannheim/tesseract/wiki
   - After install, add its path (e.g., `C:\Program Files\Tesseract-OCR`) to the `PATH` env var.
2. (Optional but helpful for scanned PDFs) Install **Poppler** for Windows and add to PATH (for pdf2image workflows). This project does **not** require poppler, it renders via PyMuPDF.
3. Create and activate a virtualenv:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate
   ```
4. Install deps:
   ```powershell
   pip install -r requirements.txt
   ```
5. Run the app:
   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```
6. Open http://127.0.0.1:8000 and upload PDFs.

> If Tesseract isn't found, scanned pages will be skipped and reported in `Anomalies_Report`. Install Tesseract to get full coverage.

## Output
- An `.xlsx` file saved under `output/` with timestamp.
- You can also download it via the browser response after processing.

## Project Layout
```
app/
  main.py               # FastAPI app & routes
  schemas.py            # Pydantic models
  mapping.py            # Column synonyms & mapper
  utils.py              # Helpers (dates, amounts, hashing, etc.)
  parsing/
    pdf_pipeline.py     # Orchestrates PDF -> rows (pdfplumber + heuristics)
    ocr_pipeline.py     # OCR-based table reconstruction for scanned pages
    normalizer.py       # Unify columns, sanitize, dedupe, balance checks
  templates/
    index.html          # Simple upload UI
  static/
    style.css
output/                 # Generated Excel files
tests/                  # Room for your future tests
```

## Notes on Accuracy
- The pipeline runs **two table extraction strategies** on selectable pages:
  - **Stream mode** for text-based tables without ruling lines.
  - **Lattice mode** for table borders.
- When both disagree, it merges with precedence rules and confidence scores.
- OCR fallback reconstructs tables from bounding boxes in a header-driven manner.
- No parser is perfect for *every* bank template. This provides a safe, modular base.
  - Add bank-specific mappers by extending `mapping.py` if needed.
  - Add page-specific rules in `pdf_pipeline.py` using `KNOWN_PATTERNS` list.

## Extending
- Add **bank-specific profiles** to boost precision per bank.
- Plug **cloud OCR** (AWS Textract / Google DocAI) behind `ocr_pipeline.py` if desired.
- Add **unit tests** in `tests/` to lock behavior for your sample PDFs.

## License
MIT
