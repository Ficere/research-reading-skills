#!/usr/bin/env python3
"""Shared stdlib helpers for the research-file-semantic-search skill.

No third-party dependencies. Works on Python 3.8+.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
import unicodedata
from pathlib import Path

# --------------------------------------------------------------------------- #
# text normalisation (for matching; stored quotes are verified against this)
# --------------------------------------------------------------------------- #

_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_QUOTES = {
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2032": "'", "\u2033": '"',
    "\u00a0": " ", "\u2009": " ", "\u202f": " ", "\ufeff": "",
}


def norm_text(s) -> str:
    """Normalise text for matching: NFKC, curly quotes, dashes, whitespace."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    for k, v in _QUOTES.items():
        s = s.replace(k, v)
    for d in _DASHES:
        s = s.replace(d, "-")
    s = s.replace("\u00ad", "")
    s = s.replace("\xad", "")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def norm_key(s) -> str:
    s = norm_text(s).lower()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff%.+\- ]+", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def norm_with_map(s: str):
    """Return (normalised_text, map) where map[i] is the original char index."""
    out = []
    idx = []
    last_space = False
    for i, ch in enumerate(s):
        c = unicodedata.normalize("NFKC", ch)
        for cc in c:
            if cc in _QUOTES:
                cc = _QUOTES[cc]
            elif cc in _DASHES:
                cc = "-"
            elif cc == "\u00ad":
                continue
            if cc.isspace() or cc == "\ufeff":
                if last_space or not out:
                    last_space = True
                    continue
                cc = " "
                last_space = True
            else:
                last_space = False
            out.append(cc)
            idx.append(i)
    # drop trailing space
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def find_quote_span(text: str, quote: str):
    """Locate a quote in text after normalisation. Returns (start, end) or None."""
    if not text or not quote:
        return None
    nt, mp = norm_with_map(text)
    nq, _ = norm_with_map(quote)
    if not nq:
        return None
    pos = nt.find(nq)
    if pos < 0:
        pos = nt.lower().find(nq.lower())
    if pos < 0:
        return None
    end_norm = pos + len(nq) - 1
    if end_norm >= len(mp):
        return None
    return mp[pos], mp[end_norm] + 1


def contains_quote(text: str, quote: str) -> bool:
    if not quote:
        return False
    return find_quote_span(text, quote) is not None


def truncate(s, n=240):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: max(0, n - 1)].rstrip() + "…"


def split_sentences(text: str):
    """Light sentence splitter (English + CJK), abbreviation-safe enough."""
    text = norm_text(text)
    if not text:
        return []
    saved = {}

    def _save(m):
        key = "\u0001%d\u0001" % len(saved)
        saved[key] = m.group(0)
        return key

    tmp = re.sub(r"\b(?:[A-Za-z]\.){2,}", _save, text)
    tmp = re.sub(r"\b(?:e\.g|i\.e|et al|Fig|Figs|Eq|Ref|vs|No|Dr|Prof|approx|ca|cf|etc)\.", _save, tmp, flags=re.I)
    tmp = re.sub(r"\b\d+\.\d+", _save, tmp)
    tmp = re.sub(r"(?<=[。！？；])", "\u0002", tmp)
    parts, buf = [], ""
    for ch in tmp:
        buf += ch
        if ch == "\u0002":
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    out = []
    for part in parts:
        out.extend(re.split(r"(?<=[.!?])\s+(?=[\"'(\[A-Z0-9\u4e00-\u9fff])", part))
    res = []
    for s in out:
        for k, v in saved.items():
            s = s.replace(k, v)
        s = re.sub(r"\s+", " ", s).strip()
        if s:
            res.append(s)
    return res


def first_sentence(text: str, n=240) -> str:
    ss = split_sentences(text)
    return truncate(ss[0], n) if ss else truncate(text, n)


# --------------------------------------------------------------------------- #
# hashing / IO
# --------------------------------------------------------------------------- #

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def utcnow() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    try:
        with p.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        try:
            return json.loads(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            return default


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return p


def write_jsonl(path, rows):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return p


def read_jsonl(path):
    p = Path(path)
    rows = []
    if not p.exists():
        return rows
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def read_text(path, errors="replace") -> str:
    raw = Path(path).read_bytes()
    for enc in ("utf-8", "utf-8-sig", "utf-16", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors)


def append_op(work, step, action, target="", status="ok", detail=""):
    """Append one operation-log entry to <work>/operations.jsonl."""
    rec = {
        "ts": utcnow(),
        "step": step,
        "action": action,
        "target": str(target),
        "status": status,
        "detail": str(detail),
    }
    p = Path(work) / "operations.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


# --------------------------------------------------------------------------- #
# tokenisation
# --------------------------------------------------------------------------- #

STOPWORDS = set("""
a an the and or of in on at to for from by with without within into onto over under between among
is are was were be been being am do does did done has have had having will would shall should can could
may might must this that these those it its it's their they them he she his her we our ours you your
as if then than so such not no nor but also more most less least very only just about above below
what which who whom whose when where why how there here all any each every both few many much some
into through during before after while against because until unless per via etc et al fig figure table
section chapter page pages vol volume no number doi http https www org com pdf
"""
      .split()) | set("的了是在和与及或在为对从到把被以及等中上下来去有这那其之也能就而但不或如果因为所以进行可以一个一种这些本文我们他们以及关于对于由将并还更最非常".split())


def _word_tokens(text):
    toks = []
    for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9_\-]*", text or ""):
        w = m.group(0).lower().strip("-_")
        if len(w) >= 2 and w not in STOPWORDS:
            toks.append(w)
            if w.endswith("ies") and len(w) > 4:
                toks.append(w[:-3] + "y")
            elif w.endswith("s") and len(w) > 3 and not w.endswith("ss"):
                toks.append(w[:-1])
    return toks


def _cjk_tokens(text):
    toks = []
    for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+", text or ""):
        if len(seg) == 1:
            toks.append(seg)
        for i in range(len(seg) - 1):
            toks.append(seg[i:i + 2])
        # keep single chars for short queries/recall
        if len(seg) <= 4:
            toks.extend(list(seg))
    return toks


def tokens(text):
    return _word_tokens(text) + _cjk_tokens(text)


def term_tokens(term):
    """Tokens for a concept term/variant: include the phrase as one token."""
    term = norm_text(term)
    out = []
    if not term:
        return out
    phrase = norm_key(term)
    if phrase and (" " in phrase or re.search(r"[\u4e00-\u9fff]", phrase)):
        out.append("phrase:" + phrase)
    if re.search(r"[\u4e00-\u9fff]", term) and " " not in phrase:
        out.append("phrase:" + phrase)
    out.extend(tokens(term))
    # stable unique
    seen, res = set(), []
    for t in out:
        if t and t not in seen:
            seen.add(t)
            res.append(t)
    return res


# --------------------------------------------------------------------------- #
# output contract mapping
# --------------------------------------------------------------------------- #

CONTRACT_HINTS = [
    ("clean", "clean_article"), ("source_article", "clean_article"), ("source_text", "clean_article"),
    ("extract", "clean_article"), ("原文", "clean_article"),
    ("bilingual", "bilingual"), ("alignment", "bilingual"), ("parallel", "bilingual"), ("对照", "bilingual"), ("双语", "bilingual"),
    ("terminolog", "terminology"), ("glossary", "terminology"), ("词汇", "terminology"), ("术语", "terminology"),
    ("translat", "translation"), ("译文", "translation"), ("翻译", "translation"),
    ("struct", "article_structure"), ("blocks", "article_structure"), ("schema", "article_structure"),
    ("block", "article_structure"), ("anchor", "article_structure"),
    ("trace", "trace"), ("trajectory", "trace"), ("log", "trace"), ("operations", "trace"), ("audit", "trace"),
    ("report", "report"), ("summary", "report"), ("reading", "report"),
    ("issue", "issues"), ("problem", "issues"), ("failure", "issues"), ("recovery", "issues"),
    ("capture", "capture"), ("meta", "capture"), ("source", "capture"),
    ("result", "result"),
]

DEFAULT_NAME = {
    "clean_article": "clean_article.md",
    "translation": "translation.md",
    "bilingual": "bilingual.md",
    "terminology": "terminology.json",
    "article_structure": "article_structure.json",
    "trace": "trace.jsonl",
    "report": "reading_report.md",
    "issues": "issues.json",
    "capture": "capture_meta.json",
    "result": "result.json",
}


def normalise_contract(raw):
    """Return {field_name: spec} for dict / list / str shapes."""
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            out[str(k)] = v if isinstance(v, (str, dict, list)) else str(v)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                out[item] = item
            elif isinstance(item, dict):
                name = item.get("field") or item.get("key") or item.get("name") or item.get("file")
                if name:
                    out[str(name)] = item
    elif isinstance(raw, str):
        for tok in re.split(r"[,\s]+", raw):
            if tok:
                out[tok] = tok
    return out


def find_key(obj, names, default=None):
    """Recursively find the first dict key matching any of names."""
    if isinstance(obj, dict):
        for n in names:
            for k, v in obj.items():
                if str(k).lower() == n.lower():
                    return v
        for v in obj.values():
            got = find_key(v, names)
            if got is not None:
                return got
    elif isinstance(obj, list):
        for v in obj:
            got = find_key(v, names)
            if got is not None:
                return got
    return default


def contract_target(field, spec):
    """Map a contract field -> (kind, filename). Conservative, deterministic."""
    s = f"{field} {spec if isinstance(spec, str) else json.dumps(spec, ensure_ascii=False)}"
    low = s.lower()
    m = re.search(r"([A-Za-z0-9_\-]+\.(?:md|json|txt|csv|jsonl))", s)
    hint = None
    fl = field.lower()
    for kw, kind in CONTRACT_HINTS:
        if kw in fl:
            hint = kind
            break
    if hint is None:
        for kw, kind in CONTRACT_HINTS:
            if kw in low:
                hint = kind
                break
    if hint == "result" or (m and m.group(1) == "result.json"):
        return "result", "result.json"
    if m:
        fname = m.group(1)
        if hint is None:
            ext = fname.rsplit(".", 1)[-1].lower()
            hint = "library_index" if ext == "json" and "index" in fname.lower() else (
                "operations" if ext in ("jsonl", "log") else "answers" if ext == "json" else "report")
        return hint, fname
    kind = hint or "answers"
    return kind, DEFAULT_NAME.get(kind, "output_" + re.sub(r"\W+", "_", field) + ".md")


def load_manifest(work):
    return read_json(Path(work) / "input_manifest.json", {}) or {}
