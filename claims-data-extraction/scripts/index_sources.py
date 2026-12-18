#!/usr/bin/env python3
"""Build a citable evidence index from the case materials and search it.

The index is the single place where a result's `paragraph_id`/`quote` is resolved:
every indexed record has a stable `record_id` (used as paragraph_id), a `source_id`,
a `kind` (paragraph | table_row | table_cell | caption | text) and a `locator`.

Usable as a module (build_index / search_index / find_quote / loose_contains) and as CLI:

  python3 scripts/index_sources.py --input /input --work /app/work
  python3 scripts/index_sources.py --work /app/work --search "body weight 12.3 mg" -k 5
  python3 scripts/index_sources.py --work /app/work --exact "the quoted sentence"

Structured inputs (JSON with paragraphs/tables/blocks/sections) keep their own
paragraph_id/table_id/row. PDF text needs one of pdftotext / pypdf / PyMuPDF /
pdfminer; when none is present the source is marked `pdf_text_unavailable` and the
SKILL instructs the agent to convert the PDF with the runtime pdf-text-tool into
`<work>/sources/<source_id>.txt` and re-run (such files are indexed too).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

CONTRACT_FILES = {"case.json", "task.md", "target-fields.json", "target_fields.json",
                  "resources.yaml", "README.md", "readme.md"}
MATERIAL_EXT = {".txt", ".md", ".text", ".csv", ".tsv", ".json", ".jsonl", ".html", ".htm",
                ".pdf", ".yaml", ".yml", ".xml"}
PAGE_MARK = re.compile(r"^\s*(?:\[\[?\s*page\s*[:=]?\s*(\d+)\s*\]?\]?|---+\s*page\s+(\d+)\s*---+|<<<PAGE:(\d+)>>>)\s*$",
                       re.IGNORECASE | re.MULTILINE)


# --------------------------------------------------------------------------- text helpers
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _norm_with_map(s: str):
    """Lower-free whitespace-normalized string + map back to original offsets."""
    out, pos = [], []
    prev_space = True
    for i, ch in enumerate(s):
        if ch.isspace():
            if not prev_space and out:
                out.append(" ")
                pos.append(i)
            prev_space = True
        else:
            out.append(ch)
            pos.append(i)
            prev_space = False
        # leading/trailing spaces are trimmed afterwards
    while out and out[-1] == " ":
        out.pop()
        pos.pop()
    while out and out[0] == " ":
        out.pop(0)
        pos.pop(0)
    return "".join(out), pos


def _loose(s: str) -> str:
    """Remove whitespace and table separators (used for quotes spanning table cells)."""
    return re.sub(r"[\s|]+", "", s or "").lower()


def find_quote(entry: dict, quote: str):
    """Return (start, end, mode) of `quote` inside the entry text, or None.

    Tries exact substring -> whitespace-normalized -> loose (table rows only).
    """
    q = (quote or "").strip()
    text = entry.get("text") or ""
    if not q or not text:
        return None
    i = text.find(q)
    if i >= 0:
        return (i, i + len(q), "exact")
    nt, _ = _norm_with_map(text)
    nq = norm_ws(q)
    j = nt.find(nq)
    if j >= 0:
        # map normalized offsets back to original text
        _, pos = _norm_with_map(text)
        if j < len(pos):
            start = pos[j]
            end = pos[min(j + len(nq) - 1, len(pos) - 1)] + 1
            return (start, end, "normalized")
    if entry.get("kind", "").startswith("table") or entry.get("kind") == "caption":
        lt, lq = _loose(text), _loose(q)
        if lq and lq in lt:
            return (None, None, "loose")
    return None


def quote_in_entry(entry: dict, quote: str) -> bool:
    return find_quote(entry, quote) is not None


def _mk(entries: list, source_id: str, kind: str, text: str, locator: dict) -> dict:
    locator = {k: v for k, v in locator.items() if v not in (None, "", [])}
    rid = (locator.get("paragraph_id") or locator.get("table_id") and locator.get("row")
           and f"{locator.get('table_id')}#r{locator.get('row')}" or locator.get("record_id")
           or f"{source_id}#r{len(entries) + 1:04d}")
    # ensure unique record ids
    base, n = rid, 2
    seen = {e["record_id"] for e in entries}
    while rid in seen:
        rid = f"{base}#{n}"
        n += 1
    rec = {"record_id": rid, "source_id": source_id, "kind": kind,
           "text": text, "locator": dict(locator)}
    entries.append(rec)
    return rec


# --------------------------------------------------------------------------- per-format loaders
def entries_from_text(source_id: str, text: str, source_path: str = "") -> list:
    entries = []
    # split into pages using form feed or explicit page markers
    parts, page = [], 1
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if "\f" in text:
        chunks = text.split("\f")
    else:
        chunks = [text]
    for raw in chunks:
        cur_page = page
        # explicit page markers inside the chunk
        segs, last = [], 0
        for m in PAGE_MARK.finditer(raw):
            segs.append((cur_page, raw[last:m.start()]))
            cur_page = int(next(g for g in m.groups() if g))
            last = m.end()
        segs.append((cur_page, raw[last:]))
        for pg, seg in segs:
            parts.append((pg, seg))
        page = cur_page + 1
    multi = len(parts) > 1
    for pg, seg in parts:
        blocks = [b.strip() for b in re.split(r"\n\s*\n+", seg) if b.strip()]
        for i, b in enumerate(blocks):
            loc = {"paragraph_id": f"{source_id}#p{pg}-{i + 1}",
                   "page": pg if multi else loc_default_page(source_path)}
            if source_path:
                loc["file"] = source_path
            _mk(entries, source_id, "paragraph", b, loc)
    return entries


def loc_default_page(source_path: str):
    return None


def _numeric_like(s: str) -> bool:
    return bool(re.match(r"^\s*[-+<>≤≥~]?\s*[\d.,]+\s*(?:[eE][-+]?\d+)?\s*%?\s*$", s or ""))


def _table_entries(entries, source_id, table: dict, path: str, default_tid: str):
    tid = table.get("table_id") or table.get("id") or default_tid
    caption = table.get("caption") or table.get("title")
    rows = table.get("rows") or table.get("data") or []
    if caption:
        _mk(entries, source_id, "caption", str(caption), {"paragraph_id": f"{tid}#caption", "table_id": tid, "json_path": path + ".caption"})
    header = None
    for ri, row in enumerate(rows):
        if isinstance(row, dict):
            cells = [(str(k), "" if v is None else str(v)) for k, v in row.items()]
        elif isinstance(row, (list, tuple)):
            cells = [(f"col{j + 1}", "" if c is None else str(c)) for j, c in enumerate(row)]
            if header is None and ri == 0 and cells and not any(_numeric_like(c[1]) for c in cells):
                header = [c[1] for c in cells]
                continue
        else:
            cells = [("col1", str(row))]
        if header and len(header) == len(cells):
            cells = [(header[j], cells[j][1]) for j in range(len(cells))]
        row_text = " | ".join(v for _, v in cells)
        row_loc = {"table_id": tid, "row": ri + 1, "json_path": f"{path}.rows[{ri}]"}
        if caption:
            row_loc["caption"] = str(caption)
        row_rec = _mk(entries, source_id, "table_row", row_text, row_loc)
        for col, val in cells:
            if val.strip():
                _mk(entries, source_id, "table_cell", val.strip(),
                    {"table_id": tid, "row": ri + 1, "column": col,
                     "paragraph_id": f"{tid}#r{ri + 1}#c{col}",
                     "json_path": f"{path}.rows[{ri}].{col}"})


def _is_para_dict(node: dict) -> bool:
    keys = set(node)
    text_keys = keys & {"text", "content", "paragraph", "body", "sentence"}
    if not text_keys:
        return False
    for k in text_keys:
        if isinstance(node.get(k), str):
            return True
    return False


def entries_from_json(source_id: str, obj, path: str = "$") -> list:
    entries: list = []

    def walk(node, p):
        if isinstance(node, dict):
            # table container
            if isinstance(node.get("rows") or node.get("data"), list) and (
                    "table_id" in node or "caption" in node or "table" in str(p).lower()):
                _table_entries(entries, source_id, node, p, f"{source_id}#table{len(entries)}")
                return
            if _is_para_dict(node):
                txt = next((node[k] for k in ("text", "content", "paragraph", "body", "sentence")
                            if isinstance(node.get(k), str)), "")
                if txt.strip():
                    loc = {"paragraph_id": node.get("paragraph_id") or node.get("pid") or node.get("id"),
                           "page": node.get("page") or node.get("page_number"),
                           "section": node.get("section") or node.get("heading"),
                           "json_path": p}
                    if loc.get("paragraph_id"):
                        loc["paragraph_id"] = str(loc["paragraph_id"])
                    _mk(entries, source_id, "paragraph", txt.strip(), loc)
                return
            # containers with explicit kind
            k = str(node.get("type") or node.get("kind") or "").lower()
            if k in ("table",) and isinstance(node.get("rows"), list):
                _table_entries(entries, source_id, node, p, f"{source_id}#table{len(entries)}")
                return
            for key, val in node.items():
                walk(val, f"{p}.{key}")
        elif isinstance(node, list):
            for i, val in enumerate(node):
                walk(val, f"{p}[{i}]")
        elif isinstance(node, str):
            if len(node.strip()) >= 2:
                loc = {"json_path": p}
                low = p.lower()
                kind = "caption" if ("caption" in low or "figure" in low or "fig." in low) else "text"
                _mk(entries, source_id, kind, node.strip(), loc)

    walk(obj, path)
    return entries


def entries_from_csv(source_id: str, text: str, source_path: str = "") -> list:
    entries: list = []
    delim = "\t" if source_path.lower().endswith(".tsv") else ","
    reader = csv.reader(text.splitlines(), delimiter=delim)
    rows = list(reader)
    if not rows:
        return entries
    header = rows[0]
    tid = source_id
    for ri, row in enumerate(rows[1:], start=2):
        row_text = " | ".join(row)
        _mk(entries, source_id, "table_row", row_text, {"table_id": tid, "row": ri})
        for ci, val in enumerate(row):
            if val.strip():
                col = header[ci] if ci < len(header) else f"col{ci + 1}"
                _mk(entries, source_id, "table_cell", val.strip(),
                    {"table_id": tid, "row": ri, "column": col,
                     "paragraph_id": f"{tid}#r{ri}#c{col}"})
    return entries


def pdf_to_text(path: Path):
    """Return (text, backend) or (None, reason)."""
    exe = shutil.which("pdftotext")
    if exe:
        try:
            r = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, timeout=180)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", "replace"), "pdftotext"
        except Exception:  # noqa: BLE001
            pass
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        return "\f".join(page.get_text() for page in doc), "pymupdf"
    except Exception:  # noqa: BLE001
        pass
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(path))
        return "\f".join((p.extract_text() or "") for p in reader.pages), "pypdf"
    except Exception:  # noqa: BLE001
        pass
    try:
        from PyPDF2 import PdfReader  # type: ignore
        reader = PdfReader(str(path))
        return "\f".join((p.extract_text() or "") for p in reader.pages), "PyPDF2"
    except Exception:  # noqa: BLE001
        pass
    return None, "no_pdf_text_backend"


# --------------------------------------------------------------------------- build / load / search
def input_material_files(input_dir: Path) -> list:
    files = []
    if not input_dir.is_dir():
        return files
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if any(part.startswith(".") for part in p.relative_to(input_dir).parts):
            continue
        rel = str(p.relative_to(input_dir))
        if p.name in CONTRACT_FILES and p.parent == input_dir:
            continue
        if p.suffix.lower() in MATERIAL_EXT:
            files.append(p)
    return files


def build_index(input_dir: str | Path = "/input", work_dir: str | Path = "/app/work") -> dict:
    input_dir, work_dir = Path(input_dir), Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    entries: list = []
    sources: list = []
    # extra text files the agent produced (e.g. from pdf-text-tool): <work>/sources/<source_id>.txt
    extra: dict[str, Path] = {}
    extra_dir = work_dir / "sources"
    if extra_dir.is_dir():
        for p in sorted(extra_dir.glob("*.txt")):
            extra[p.stem] = p

    for p in input_material_files(input_dir):
        rel = str(p.relative_to(input_dir))
        sid = p.stem
        ext = p.suffix.lower()
        info = {"source_id": sid, "file": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size,
                "kind": ext.lstrip("."), "chars": 0, "text_status": "ok"}
        n0 = len(entries)
        try:
            if ext in (".pdf",):
                if sid in extra:
                    txt = extra[sid].read_text(encoding="utf-8", errors="replace")
                    entries += entries_from_text(sid, txt, rel)
                    info["text_status"] = "ok (agent-provided text)"
                    info["text_file"] = str(extra[sid])
                else:
                    txt, backend = pdf_to_text(p)
                    if txt is None:
                        info["text_status"] = "pdf_text_unavailable: " + backend
                    else:
                        entries += entries_from_text(sid, txt, rel)
                        info["text_status"] = "ok (" + backend + ")"
            elif ext in (".txt", ".md", ".text", ".html", ".htm", ".xml", ".yaml", ".yml"):
                txt = p.read_text(encoding="utf-8", errors="replace")
                if ext in (".html", ".htm"):
                    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", txt, flags=re.S | re.I)
                    txt = re.sub(r"<[^>]+>", " ", txt)
                entries += entries_from_text(sid, txt, rel)
            elif ext in (".csv", ".tsv"):
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                entries += entries_from_csv(sid, txt, rel)
            elif ext == ".json":
                obj = json.loads(p.read_text(encoding="utf-8-sig"))
                entries += entries_from_json(sid, obj)
            elif ext == ".jsonl":
                for li, line in enumerate(p.read_text(encoding="utf-8").splitlines()):
                    if line.strip():
                        entries += entries_from_json(sid, json.loads(line), f"$[{li}]")
            info["chars"] = sum(len(e["text"]) for e in entries[n0:])
            info["records"] = len(entries) - n0
        except Exception as exc:  # noqa: BLE001
            info["text_status"] = f"error: {type(exc).__name__}: {exc}"
            info["records"] = len(entries) - n0
        sources.append(info)

    # extra text files with no matching input file (e.g. OCR output named by source id)
    known = {s["source_id"] for s in sources}
    for sid, p in extra.items():
        if sid in known:
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        n0 = len(entries)
        entries += entries_from_text(sid, txt, str(p))
        sources.append({"source_id": sid, "file": str(p), "sha256": sha256_file(p),
                        "bytes": p.stat().st_size, "kind": "txt", "chars": sum(len(e["text"]) for e in entries[n0:]),
                        "records": len(entries) - n0, "text_status": "ok (agent-provided text)"})

    index = {
        "schema_version": "evidence-index/v1",
        "input_dir": str(input_dir),
        "record_count": len(entries),
        "sources": sources,
        "entries": entries,
    }
    out = work_dir / "evidence_index.json"
    out.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


def load_index(work_dir: str | Path = "/app/work") -> dict:
    p = Path(work_dir) / "evidence_index.json"
    if not p.is_file():
        raise FileNotFoundError(f"{p} not found: run index_sources.py first")
    return json.loads(p.read_text(encoding="utf-8"))


def _tokens(s: str) -> list:
    s = s.lower()
    toks = re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*", s)
    cjk = re.findall(r"[\u4e00-\u9fff]+", s)
    for run in cjk:
        if len(run) == 1:
            toks.append(run)
        else:
            toks += [run[i:i + 2] for i in range(len(run) - 1)]
    return toks


def search_index(index: dict, query: str, k: int = 5) -> list:
    toks = _tokens(query)
    nq = norm_ws(query).lower()
    scored = []
    for order, e in enumerate(index.get("entries", [])):
        text = e.get("text") or ""
        low = text.lower()
        score = 0.0
        for t in toks:
            c = low.count(t)
            if c:
                score += 1.0 + min(c, 5) * 0.2
        if nq and len(nq) >= 4 and nq in norm_ws(low):
            score += 5.0
        if score <= 0:
            continue
        # snippet around first matched token
        pos = len(text)
        for t in toks:
            i = low.find(t)
            if i >= 0:
                pos = min(pos, i)
        start = max(0, pos - 120)
        snippet = text[start:start + 320].replace("\n", " ")
        scored.append({"record_id": e["record_id"], "source_id": e["source_id"],
                       "kind": e["kind"], "locator": e.get("locator", {}),
                       "score": round(score, 3), "snippet": snippet,
                       "_order": order})
    scored.sort(key=lambda r: (-r["score"], r["_order"]))
    for r in scored:
        r.pop("_order", None)
    return scored[:k]


def locate_quote(index: dict, quote: str) -> list:
    hits = []
    for e in index.get("entries", []):
        m = find_quote(e, quote)
        if m:
            hits.append({"record_id": e["record_id"], "source_id": e["source_id"],
                         "kind": e["kind"], "locator": e.get("locator", {}),
                         "match": {"start": m[0], "end": m[1], "mode": m[2]}})
    return hits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--search", default=None, help="keyword query over indexed records")
    ap.add_argument("--exact", default=None, help="verify an exact quote and list its locations")
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args(argv)
    idx_path = Path(a.work) / "evidence_index.json"
    if a.search is not None or a.exact is not None:
        if not idx_path.is_file():
            print(f"ERROR: {idx_path} not found; run without --search/--exact first", file=sys.stderr)
            return 2
        index = load_index(a.work)
        if a.exact is not None:
            out = {"quote": a.exact, "hits": locate_quote(index, a.exact)}
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0 if out["hits"] else 1
        out = {"query": a.search, "hits": search_index(index, a.search, a.k)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    index = build_index(a.input, a.work)
    print(json.dumps({"index": str(idx_path), "records": index["record_count"],
                      "sources": [{k: s.get(k) for k in ("source_id", "kind", "records", "text_status")}
                                  for s in index["sources"]]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
