"""Shared helpers for the systematic-literature-screening skill.

Standard library only. No network access. All state is passed through JSON files
under the work directory so every step is auditable and re-runnable.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import os
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

# ---------------------------------------------------------------- basic I/O


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"ERROR: cannot parse JSON {path}: {exc}")


def save_json(path, obj, indent=2):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent, sort_keys=False)
        fh.write("\n")


def save_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
            return fh.read()
    except FileNotFoundError:
        return ""


def now_iso():
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- normalisation


def _s(val):
    if val is None:
        return ""
    if isinstance(val, (list, tuple)):
        return " ; ".join(_s(v) for v in val if v is not None)
    if isinstance(val, dict):
        for key in ("value", "name", "title", "family", "text"):
            if key in val:
                return _s(val[key])
        return "; ".join(f"{k}={_s(v)}" for k, v in val.items())
    return str(val)


def norm_doi(val):
    s = _s(val).strip().lower()
    if not s:
        return ""
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s.strip().strip(".")


def norm_pmid(val):
    s = _s(val).strip().lower()
    s = re.sub(r"^pmid:\s*", "", s)
    s = re.sub(r"[^0-9]", "", s)
    return s


def norm_arxiv(val):
    s = _s(val).strip().lower()
    s = re.sub(r"^arxiv:\s*", "", s)
    s = re.sub(r"^https?://arxiv\.org/(abs|pdf)/", "", s)
    return s.strip().strip(".")


def norm_title(val):
    s = _s(val)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"^(preprint|arxiv|biorxiv|medrxiv)\s*[:\-]?\s*", "", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def title_tokens(norm_t):
    return {t for t in norm_t.split() if len(t) > 1}


def title_similarity(a, b):
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    seq = SequenceMatcher(None, na, nb).ratio()
    ta, tb = title_tokens(na), title_tokens(nb)
    jac = len(ta & tb) / max(1, len(ta | tb))
    return max(seq, jac)


def norm_name(val):
    s = unicodedata.normalize("NFKD", _s(val))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[^a-z\u4e00-\u9fff ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def author_list(val):
    """Best-effort list of author strings from many common shapes."""
    out = []
    if isinstance(val, str):
        parts = re.split(r"\s*(?:;|\band\b|,)\s*", val)
        # 'Family, Given' pairs get split; keep non-empty tokens length > 1
        out = [p.strip() for p in parts if p and len(p.strip()) > 1]
    elif isinstance(val, list):
        for a in val:
            if isinstance(a, str):
                out.append(a.strip())
            elif isinstance(a, dict):
                for k in ("family", "last", "surname", "name", "value", "literal"):
                    if a.get(k):
                        out.append(_s(a[k]))
                        break
    elif isinstance(val, dict):
        out = author_list([val])
    return [a for a in out if a]


def author_keys(authors):
    keys = set()
    for a in authors:
        n = norm_name(a)
        if not n:
            continue
        keys.add(n)
        # family name: last token for "Given Family", first for "Family, Given"
        toks = n.split()
        if toks:
            keys.add(toks[-1])
            if len(toks) > 1:
                keys.add(toks[0])
    return {k for k in keys if len(k) > 1}


def year_of(rec):
    for key in ("year", "pub_year", "publication_year", "date", "pubdate", "published"):
        if key in rec and rec[key] not in (None, ""):
            m = re.search(r"(19|20)\d{2}", _s(rec[key]))
            if m:
                return int(m.group(0))
    return None


def norm_text(s):
    s = unicodedata.normalize("NFKC", _s(s))
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def quote_in_source(quote, source_text):
    """Return (ok, mode). Exact first, then whitespace-normalised match."""
    q = _s(quote)
    if not q:
        return False, "empty"
    if q in _s(source_text):
        return True, "exact"
    if norm_text(q) and norm_text(q) in norm_text(source_text):
        return True, "whitespace_normalised"
    return False, "not_found"


def flatten_leaves(obj, prefix="", out=None):
    out = {} if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            flatten_leaves(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            flatten_leaves(v, f"{prefix}[{i}]", out)
    else:
        out[prefix] = obj
    return out


def get_path(obj, path):
    """Resolve 'a.b[0].c' against obj; returns (found, value)."""
    cur = obj
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    for tok in tokens:
        if tok.startswith("["):
            idx = int(tok[1:-1])
            if not isinstance(cur, list) or idx >= len(cur):
                return False, None
            cur = cur[idx]
        else:
            if not isinstance(cur, dict) or tok not in cur:
                return False, None
            cur = cur[tok]
    return True, cur


def find_key(obj, names, default=None, depth=0):
    """Recursively find the first dict key matching any of names (case-insensitive)."""
    if depth > 8:
        return default
    if isinstance(obj, dict):
        low = {str(k).lower(): k for k in obj}
        for n in names:
            if n.lower() in low:
                return obj[low[n.lower()]]
        for v in obj.values():
            got = find_key(v, names, None, depth + 1)
            if got is not None:
                return got
    elif isinstance(obj, list):
        for v in obj:
            got = find_key(v, names, None, depth + 1)
            if got is not None:
                return got
    return default


def write_csv(path, rows, columns):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(columns)
        for r in rows:
            w.writerow([r.get(c, "") if not isinstance(r.get(c), (list, dict)) else json.dumps(r.get(c), ensure_ascii=False) for c in columns])
