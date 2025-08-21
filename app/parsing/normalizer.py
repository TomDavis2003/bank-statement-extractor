from __future__ import annotations
from typing import List, Dict, Any, Tuple
import pandas as pd
from ..mapping import CANONICAL_COLUMNS
from ..utils import reorder_columns, hash_row, running_balance_check

def unify_columns(dfs: List[pd.DataFrame]) -> pd.DataFrame:
    if not dfs:
        return pd.DataFrame(columns=CANONICAL_COLUMNS)
    df = pd.concat(dfs, ignore_index=True)
    # Make sure canonical columns exist
    for c in CANONICAL_COLUMNS:
        if c not in df.columns:
            df[c] = None
    # Prefer debit/credit over amount if both exist (keep amount as-is)
    # Reorder
    df = reorder_columns(df)
    return df

def drop_empty_rows(df: pd.DataFrame) -> pd.DataFrame:
    # Consider rows with at least date & (debit/credit/amount) or description
    def keep(row):
        has_date = bool(row.get("txn_date")) or bool(row.get("value_date"))
        has_money = any(bool(row.get(col)) for col in ["debit","credit","amount"])
        has_desc = bool(str(row.get("description") or "").strip())
        return has_date or has_money or has_desc
    mask = df.apply(keep, axis=1)
    return df[mask].reset_index(drop=True)

def dedupe(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[Dict[str,Any]]]:
    # Drop exact duplicates by key hash
    if df.empty:
        return df, []
    df["_sig"] = df.apply(lambda r: hash_row(r), axis=1)
    before = len(df)
    df = df.drop_duplicates(subset=["_sig"]).reset_index(drop=True)
    after = len(df)
    anomalies = []
    if after < before:
        anomalies.append({"type":"duplicates_removed","count": before-after})
    df = df.drop(columns=["_sig"])
    return df, anomalies

def summarize_by_file(df: pd.DataFrame) -> List[Dict[str,Any]]:
    if df.empty:
        return []
    grp = df.groupby("source_file").agg(
        rows=("source_file","count"),
        pages=("page","nunique"),
        earliest_txn=("txn_date","min"),
        latest_txn=("txn_date","max")
    ).reset_index()
    return grp.to_dict(orient="records")

def quality_report(df: pd.DataFrame, anomalies: List[Dict[str,Any]]) -> List[Dict[str,Any]]:
    # Running-balance anomalies
    rb = running_balance_check(df)
    if rb.get("issues"):
        for issue in rb["issues"]:
            anomalies.append({"type":"running_balance_mismatch", **issue})
    return anomalies
