from __future__ import annotations
from typing import List, Dict, Any, Tuple
import pandas as pd
from PIL import Image
import numpy as np
import pytesseract
import fitz
from loguru import logger
from ..mapping import map_headers
from ..utils import normalize_numbers, normalize_dates, coalesce_amounts

def _group_by_lines(tsv_df: pd.DataFrame, y_tol: int = 8) -> List[pd.DataFrame]:
    # Group OCR tokens into lines by 'line_num' already provided; fallback to y coordinate proximity
    if {"page_num","block_num","par_num","line_num"}.issubset(tsv_df.columns):
        groups = tsv_df.groupby(["page_num","block_num","par_num","line_num"])
        return [g for _, g in groups]
    # fallback simple y-based clustering
    tsv_df = tsv_df.sort_values("top")
    lines = []
    current = []
    prev_top = None
    for _, row in tsv_df.iterrows():
        if prev_top is None or abs(row["top"] - prev_top) <= y_tol:
            current.append(row)
        else:
            if current:
                lines.append(pd.DataFrame(current))
            current = [row]
        prev_top = row["top"]
    if current:
        lines.append(pd.DataFrame(current))
    return lines

def _detect_headers(lines: List[pd.DataFrame]) -> Tuple[List[str], Dict[int, str], int]:
    # Find the first line that looks like headers (contains synonyms like date/description/etc.)
    best_idx, best_score, best_headers = -1, -1, []
    for idx, line in enumerate(lines[:50]):  # look only at first 50 lines
        txts = [str(t).strip() for t in line["text"].tolist() if str(t).strip()]
        if not txts:
            continue
        joined = " ".join(txts)
        headers = txts  # keep tokens separate
        # crude heuristic: if includes 2+ typical header tokens
        heads_lower = [h.lower() for h in headers]
        score = sum(int(any(k in h for k in ["date","desc","narra","debit","credit","amount","balance","chq","ref"])) for h in heads_lower)
        if score > best_score:
            best_idx, best_score, best_headers = idx, score, headers
    if best_idx >= 0:
        mapping = map_headers(best_headers)
        return best_headers, mapping, best_idx
    return [], {}, -1

def _line_to_cells(line: pd.DataFrame) -> List[Tuple[str, Tuple[int,int,int,int]]]:
    cells = []
    for _, r in line.iterrows():
        text = str(r.get("text") or "").strip()
        if not text:
            continue
        left = int(r.get("left") or 0)
        top = int(r.get("top") or 0)
        width = int(r.get("width") or 0)
        height = int(r.get("height") or 0)
        cells.append((text, (left, top, width, height)))
    # sort by x
    cells.sort(key=lambda x: x[1][0])
    return cells

def _assign_to_columns(cells: List[Tuple[str, Tuple[int,int,int,int]]], header_cells: List[Tuple[str, Tuple[int,int,int,int]]], mapping: Dict[int,str]) -> Dict[str, str]:
    # Build x anchors from headers
    anchors = []
    for i, (h, bbox) in enumerate(header_cells):
        x = bbox[0]
        anchors.append((x, mapping.get(i, f"col{i}")))
    anchors.sort(key=lambda x: x[0])
    out: Dict[str,str] = {}
    for text, bbox in cells:
        x = bbox[0]
        # nearest anchor by x
        best = min(anchors, key=lambda a: abs(a[0]-x)) if anchors else None
        key = best[1] if best else "col"
        out[key] = (out.get(key,"") + " " + text).strip()
    return out

def ocr_page_to_df(doc, page_index: int, filename: str, page_num_display: int) -> Tuple[pd.DataFrame, List[Dict[str,Any]]]:
    anomalies = []
    page = doc.load_page(page_index)
    pix = page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False)  # 2x zoom
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    # OCR to TSV
    try:
        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DATAFRAME)
    except Exception as e:
        anomalies.append({"type":"tesseract_error","file":filename,"page":page_num_display,"error":str(e)})
        return pd.DataFrame(), anomalies
    data = data.dropna(subset=["text"]).reset_index(drop=True)
    if data.empty:
        anomalies.append({"type":"ocr_no_text","file":filename,"page":page_num_display})
        return pd.DataFrame(), anomalies
    lines = _group_by_lines(data)
    headers_tokens, header_map, header_idx = _detect_headers(lines)
    if header_idx < 0:
        anomalies.append({"type":"ocr_no_header_detected","file":filename,"page":page_num_display})
        return pd.DataFrame(), anomalies
    header_cells = _line_to_cells(lines[header_idx])
    rows = []
    for j in range(header_idx+1, len(lines)):
        cells = _line_to_cells(lines[j])
        if not cells:
            continue
        mapped = _assign_to_columns(cells, header_cells, header_map)
        mapped["source_file"] = filename
        mapped["page"] = page_num_display
        mapped = coalesce_amounts(mapped)
        rows.append(mapped)
    if not rows:
        anomalies.append({"type":"ocr_no_rows_after_header","file":filename,"page":page_num_display})
        return pd.DataFrame(), anomalies
    df = pd.DataFrame(rows)
    df = normalize_numbers(df)
    df = normalize_dates(df)
    return df, anomalies
