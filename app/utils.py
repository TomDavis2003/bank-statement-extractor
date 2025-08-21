from __future__ import annotations
import re, hashlib
from typing import Optional, Dict, Any
from dateutil import parser as dateparser
import pandas as pd
import numpy as np

DATE_PAT = re.compile(r"""
    (\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4})|
    (\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2})
""", re.VERBOSE)

CURRENCY_JUNK = re.compile(r"[\s,₹$€£()]")  # parentheses for negatives

def parse_date(s: Any) -> Optional[pd.Timestamp]:
    if s is None:
        return None
    if isinstance(s, (pd.Timestamp,)):
        return s
    s = str(s).strip()
    if not s:
        return None
    # Convert like 01-Jan-24 etc.
    try:
        dt = dateparser.parse(s, dayfirst=True, fuzzy=True)
        return pd.Timestamp(dt.date())
    except Exception:
        # Try to fish a date-like substring
        m = DATE_PAT.search(s)
        if m:
            try:
                dt = dateparser.parse(m.group(0), dayfirst=True, fuzzy=True)
                return pd.Timestamp(dt.date())
            except Exception:
                return None
        return None

def parse_amount(x: Any) -> Optional[float]:
    if x is None:
        return None
    s = str(x).strip()
    if not s:
        return None
    neg = False
    if s.startswith('(') and s.endswith(')'):
        neg = True
    s = CURRENCY_JUNK.sub('', s)
    try:
        val = float(s) if s else None
        if val is None:
            return None
        return -val if neg else val
    except Exception:
        # Handle suffix Dr/Cr
        s2 = s.lower()
        if s2.endswith('dr'):
            try: return float(s2[:-2]) * -1
            except: return None
        if s2.endswith('cr'):
            try: return float(s2[:-2])
            except: return None
        return None

def hash_row(d: Dict[str, Any]) -> str:
    # A stable hash for dedupe
    sig = "|".join([str(d.get(k, '')).strip().lower() for k in ["txn_date","value_date","description","debit","credit","amount","balance"]])
    return hashlib.sha1(sig.encode('utf-8')).hexdigest()

def coalesce_amounts(row: Dict[str, Any]) -> Dict[str, Any]:
    # If only 'amount' exists, split into debit/credit by sign
    amt = row.get("amount")
    if amt is not None and not (row.get("debit") or row.get("credit")):
        try:
            f = float(amt)
            if f < 0:
                row["debit"] = abs(f)
            elif f > 0:
                row["credit"] = f
        except Exception:
            pass
    return row

def normalize_numbers(df: pd.DataFrame) -> pd.DataFrame:
    for col in ["debit","credit","amount","balance"]:
        if col in df.columns:
            df[col] = df[col].apply(parse_amount)
    return df

def normalize_dates(df: pd.DataFrame) -> pd.DataFrame:
    for col in ["txn_date","value_date"]:
        if col in df.columns:
            df[col] = df[col].apply(parse_date)
    return df

def reorder_columns(df: pd.DataFrame) -> pd.DataFrame:
    cols = ["txn_date","value_date","description","cheque_no","ref_no","debit","credit","amount","balance","source_file","page"]
    present = [c for c in cols if c in df.columns]
    remaining = [c for c in df.columns if c not in present]
    return df[present + remaining]

def running_balance_check(df: pd.DataFrame) -> Dict[str, Any]:
    # Best-effort: if balance present, verify progression using debit/credit/amount
    issues = []
    if "balance" not in df.columns:
        return {"checked": False, "issues": issues}
    df2 = df.sort_values(["source_file","page","txn_date","value_date"], na_position="last").reset_index(drop=True)
    prev_bal = None
    for i, row in df2.iterrows():
        bal = row.get("balance")
        if prev_bal is not None and bal is not None:
            delta = None
            if "debit" in df2.columns or "credit" in df2.columns:
                debit = row.get("debit") or 0.0
                credit = row.get("credit") or 0.0
                delta = credit - debit
            elif "amount" in df2.columns and row.get("amount") is not None:
                delta = row.get("amount")
            if delta is not None:
                expected = round(prev_bal + delta, 2)
                if bal is not None and round(bal,2) != expected:
                    issues.append({
                        "index": int(i),
                        "prev_balance": prev_bal,
                        "delta": delta,
                        "expected_balance": expected,
                        "actual_balance": bal,
                        "row_preview": {k: row.get(k) for k in ["txn_date","description","debit","credit","amount"]}
                    })
        if bal is not None:
            prev_bal = bal
    return {"checked": True, "issues": issues}

def safe_int(x, default=0):
    try:
        return int(x)
    except Exception:
        return default
