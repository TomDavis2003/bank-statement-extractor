from __future__ import annotations
from typing import List, Dict, Any, Tuple
import pdfplumber, fitz
import pandas as pd
from loguru import logger
from ..mapping import map_headers, CANONICAL_COLUMNS
from ..utils import normalize_numbers, normalize_dates, coalesce_amounts

DEFAULT_TABLE_SETTINGS_STREAM = {
    "vertical_strategy": "text",
    "horizontal_strategy": "text",
    "snap_tolerance": 3,
    "snap_y_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 50,
    "min_words_vertical": 3,
    "min_words_horizontal": 1,
}

DEFAULT_TABLE_SETTINGS_LINES = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "intersection_x_tolerance": 5,
    "intersection_y_tolerance": 5,
    "min_words_vertical": 1,
    "min_words_horizontal": 1,
    "snap_tolerance": 3,
}

def extract_tables_pdfplumber(page) -> List[List[List[str]]]:
    # Try stream strategy
    tables = page.extract_tables(table_settings=DEFAULT_TABLE_SETTINGS_STREAM) or []
    # Try lattice-like lines strategy and merge if new
    lattice = page.extract_tables(table_settings=DEFAULT_TABLE_SETTINGS_LINES) or []
    # Merge with dedupe by length
    out = tables[:]
    for t in lattice:
        if t and t not in out:
            out.append(t)
    return out

def table_to_df(table: List[List[str]], source_file: str, page_num: int) -> pd.DataFrame:
    if not table or len(table) < 2:
        return pd.DataFrame()
    headers = [str(x or "").strip() for x in table[0]]
    mapping = map_headers(headers)
    rows = []
    for r in table[1:]:
        row = {}
        for i, cell in enumerate(r):
            key = mapping.get(i, f"col{i}")
            row[key] = (cell or "").strip()
        row["source_file"] = source_file
        row["page"] = page_num
        row = coalesce_amounts(row)
        rows.append(row)
    df = pd.DataFrame(rows)
    # Attempt normalization after mapping
    df = normalize_numbers(df)
    df = normalize_dates(df)
    return df

def has_text(page) -> bool:
    try:
        txt = page.extract_text() or ""
        return len(txt.strip()) > 0
    except Exception:
        return False

def render_page_image(doc, page_num: int, zoom: float = 2.0):
    page = doc.load_page(page_num-1)
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    return pix

def extract_pdf_text_mode(pdf_path: str, filename: str) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    anomalies = []
    collected = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            try:
                tables = extract_tables_pdfplumber(page)
                page_rows = 0
                for t in tables:
                    df = table_to_df(t, filename, i)
                    if not df.empty:
                        collected.append(df)
                        page_rows += len(df)
                if page_rows == 0 and has_text(page):
                    anomalies.append({"type": "no_table_in_text_page", "file": filename, "page": i})
                if not has_text(page):
                    anomalies.append({"type": "likely_scanned_page", "file": filename, "page": i})
            except Exception as e:
                anomalies.append({"type": "pdfplumber_error", "file": filename, "page": i, "error": str(e)})
    if collected:
        return pd.concat(collected, ignore_index=True), anomalies
    return pd.DataFrame(), anomalies

