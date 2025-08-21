from typing import Dict, List, Tuple
from rapidfuzz import fuzz

# Canonical columns used in the final Excel
CANONICAL_COLUMNS = [
    "txn_date", "value_date", "description", "cheque_no",
    "ref_no", "debit", "credit", "amount", "balance", "source_file", "page"
]

# Synonym dictionary for mapping bank-specific headers -> canonical
SYNONYMS: Dict[str, List[str]] = {
    "txn_date": ["date", "transaction date", "txn date", "posting date", "trans date", "dt"],
    "value_date": ["value date", "val date", "v date"],
    "description": ["description", "narration", "particulars", "details", "remarks"],
    "cheque_no": ["cheque no", "cheque number", "chq no", "inst no", "instrument no"],
    "ref_no": ["ref no", "reference no", "utr", "rrn", "transaction id", "txn id", "ref"],
    "debit": ["debit", "withdrawal", "dr", "wdl", "debits"],
    "credit": ["credit", "deposit", "cr", "credits"],
    "amount": ["amount", "amt", "transaction amount", "value"],
    "balance": ["balance", "bal", "running balance", "closing balance"],
}

def normalize_header(h: str) -> str:
    return " ".join(h.strip().lower().replace("\n", " ").split())

def best_match(header: str) -> Tuple[str, int]:
    header_n = normalize_header(header)
    best_key, best_score = None, -1
    for k, syns in SYNONYMS.items():
        # compare to key and all synonyms
        candidates = [k] + syns
        for cand in candidates:
            score = fuzz.token_set_ratio(header_n, cand)
            if score > best_score:
                best_score, best_key = score, k
    return best_key or header_n, best_score

def map_headers(headers: List[str]) -> Dict[int, str]:
    mapping: Dict[int, str] = {}
    used = set()
    for idx, h in enumerate(headers):
        key, score = best_match(h or "")
        # If score is low, keep original normalized text to avoid mis-mapping
        mapped = key if score >= 60 and key not in used else normalize_header(h or f"col{idx}")
        mapping[idx] = mapped
        used.add(mapped)
    return mapping
