#!/usr/bin/env python3
"""Shared helpers for the search-coverage & gap-analysis skill (stdlib only)."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

STOPWORDS = set("""
a an and are as at be been being by can could did do does done for from had has have how in into is it its
of on or our over per such than that the their them then there these they this those to under use used using
was we were what when where which while who will with within without study studies paper papers result results
method methods approach approaches analysis using via based new novel review article journal
""".split())

MISS_CATEGORIES = [
    "synonym_or_term_gap", "field_restriction", "time_window_cutoff", "source_not_indexed",
    "record_identifier_anomaly", "record_unavailable", "not_retrieved_unknown",
]
CATEGORY_LABELS = {
    "synonym_or_term_gap": "查询词未覆盖同义/术语表达",
    "field_restriction": "检索字段限制过窄",
    "time_window_cutoff": "时间窗截断",
    "source_not_indexed": "来源库未收录/未检索该来源",
    "record_identifier_anomaly": "记录本身标识异常",
    "record_unavailable": "记录不可用（撤稿/无法获取）",
    "not_retrieved_unknown": "证据不足，需人工复核",
}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}


# ------------------------------------------------------------------ basic utils
def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_text(t: str) -> str:
    return sha256_bytes(t.encode("utf-8", "replace"))


def read_text(p) -> str:
    b = Path(p).read_bytes()
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("utf-8", "replace")


def read_json(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(p, t):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(t, encoding="utf-8")


def die(msg, code=2):
    import sys
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rel(p, base):
    try:
        return str(Path(p).resolve().relative_to(Path(base).resolve()))
    except ValueError:
        return str(p)


def list_input_files(input_dir):
    out = []
    root = Path(input_dir)
    for p in sorted(root.rglob("*")):
        if p.is_file() and not any(part in SKIP_DIRS for part in p.parts):
            out.append(p)
    return out


def get_path(obj, path):
    cur = obj
    for key in path or []:
        if isinstance(cur, list):
            cur = cur[int(key)]
        else:
            cur = cur[key]
    return cur


def jpath(path):
    s = "$"
    for k in path:
        s += f"[{k}]" if isinstance(k, int) else f".{k}"
    return s


# ------------------------------------------------------------------ normalizers
def norm_doi(v):
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    s = s.strip().rstrip(".")
    m = re.match(r"^(10\.\d{4,9}/[^\s]+)$", s)
    return m.group(1) if m else None


def norm_pmid(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(int(v))
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    s = re.sub(r"^https?://(www\.)?ncbi\.nlm\.nih\.gov/pubmed/", "", s)
    s = re.sub(r"^pmid:\s*", "", s)
    m = re.match(r"^(\d{4,9})$", s)
    return m.group(1) if m else None


def norm_pmcid(v):
    if not isinstance(v, str):
        return None
    s = v.strip().upper().replace("PMCID:", "").replace("PMC", "")
    return "PMC" + s if re.match(r"^\d{4,9}$", s) else None


def norm_arxiv(v):
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    s = re.sub(r"^https?://arxiv\.org/(abs|pdf)/", "", s)
    s = re.sub(r"^arxiv:\s*", "", s)
    s = re.sub(r"v\d+$", "", s)
    return s if re.match(r"^[a-z\-]+(\.[a-z]{2})?/\d{7}$|^\d{4}\.\d{4,5}$", s) else None


def _strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_title(s):
    if not isinstance(s, str):
        return ""
    s = _strip_accents(s).lower()
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(a|an|the)\s+", "", s)
    return s


def _sing(t):
    if len(t) > 3 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def tokens(s):
    if not isinstance(s, str):
        return []
    s = _strip_accents(s).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    out = []
    for t in s.split():
        if len(t) >= 3 and t not in STOPWORDS and not t.isdigit():
            t = _sing(t)
            if t not in out:
                out.append(t)
    return out


def title_tokens(s):
    return tokens(s)


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def seq_ratio(a, b):
    import difflib
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def norm_year(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        y = int(v)
        return y if 1500 <= y <= 2100 else None
    if isinstance(v, dict):
        for k in ("year", "date-parts", "value", "published-print", "published-online"):
            if k in v:
                y = norm_year(v[k])
                if y:
                    return y
        return None
    if isinstance(v, list):
        for x in v:
            y = norm_year(x)
            if y:
                return y
        return None
    if isinstance(v, str):
        m = re.search(r"(1[5-9]\d{2}|20\d{2}|2100)", v)
        return int(m.group(1)) if m else None
    return None


def norm_authors(v):
    names = []
    if isinstance(v, str):
        for p in re.split(r";|,|\band\b|&", v):
            p = p.strip()
            if p:
                names.append(p)
    elif isinstance(v, list):
        for a in v:
            if isinstance(a, str):
                names.append(a.strip())
            elif isinstance(a, dict):
                nm = a.get("name") or a.get("display_name") or a.get("full_name")
                if not nm and (a.get("family") or a.get("last")):
                    nm = " ".join(x for x in [a.get("given") or a.get("first") or "", a.get("family") or a.get("last") or ""] if x).strip()
                if nm:
                    names.append(nm)
    elif isinstance(v, dict):
        return norm_authors([v])
    return [n for n in names if n]


def first_surname(authors):
    if not authors:
        return ""
    a = authors[0]
    if "," in a:
        a = a.split(",")[0]
    parts = a.split()
    return _sing(parts[-1].lower()) if parts else ""


def year_compatible(y1, y2, tol=0):
    if y1 is None or y2 is None:
        return True
    return abs(int(y1) - int(y2)) <= tol


# ------------------------------------------------------------------ matching
ID_KEYS = ("doi", "pmid", "pmcid", "arxiv", "openalex", "s2")


def match_ref_record(ref, rec):
    """Return (method, confidence, detail) or None."""
    ri, ci = ref.get("identifiers", {}), rec.get("identifiers", {})
    for k in ID_KEYS:
        a, b = ri.get(k), ci.get(k)
        if a and b and a == b:
            return ("identifier", "high", f"{k}={a}")
    rt, ct = norm_title(ref.get("title", "")), norm_title(rec.get("title", ""))
    if not rt or not ct:
        return None
    if rt == ct:
        ryear, cyear = ref.get("year"), rec.get("year")
        if year_compatible(ryear, cyear, tol=1):
            return ("title_exact", "high", "normalized titles identical")
    j = jaccard(title_tokens(ref.get("title", "")), title_tokens(rec.get("title", "")))
    r = seq_ratio(rt, ct)
    if not year_compatible(ref.get("year"), rec.get("year"), tol=0):
        return None
    rf, cf = first_surname(ref.get("authors")), first_surname(rec.get("authors"))
    author_ok = (not rf or not cf or rf == cf)
    if author_ok and (r >= 0.92 or (j >= 0.8 and r >= 0.65)):
        return ("title_fuzzy", "medium" if j >= 0.8 else "low",
                f"title similarity {r:.2f}, token jaccard {j:.2f}")
    return None


# ------------------------------------------------------------------ states
def ordered_states(inputs):
    states = list(inputs.get("states") or [])
    if not states:
        states = [{"state_id": "all", "label": "all supplied records", "order": 1,
                   "query_ids": [q["query_id"] for q in inputs.get("queries", [])],
                   "description": "single state built from all supplied records"}]
    states.sort(key=lambda s: (s.get("order", 0), str(s.get("state_id"))))
    return states


def state_order_map(inputs):
    return {s["state_id"]: (s.get("order", i + 1), i) for i, s in enumerate(ordered_states(inputs))}


def records_available(inputs, state_id):
    """Cumulative: records whose state order <= the given state's order."""
    smap = state_order_map(inputs)
    if state_id not in smap:
        return []
    lim = smap[state_id]
    out = []
    for r in inputs.get("records", []):
        sid = r.get("state_id")
        if sid in smap and smap[sid] <= lim:
            out.append(r)
    return out


def queries_available(inputs, state_id):
    smap = state_order_map(inputs)
    lim = smap[state_id]
    out = []
    for q in inputs.get("queries", []):
        sid = q.get("state_id")
        if sid in smap and smap[sid] <= lim:
            out.append(q)
    return out


def queries_at_state(inputs, state_id):
    return [q for q in inputs.get("queries", []) if q.get("state_id") == state_id]
