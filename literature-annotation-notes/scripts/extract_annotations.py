#!/usr/bin/env python3
"""Extract reading annotations from a library (PDF / DOCX / HTML / sidecar exports) and anchor them.

Reads  <work>/library/documents.json, blocks.jsonl, versions.json, <work>/case_notes.json
Writes <work>/annotations.json (+ <work>/annotations.jsonl), appends <work>/operations.jsonl

Sources:
  * embedded PDF annotations (pdflite: Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink):
    page, type, color, rect, quote (text under the annotation), comment, author, created;
  * DOCX highlights (w:highlight) and comments (word/comments.xml + commentRangeStart/End);
  * HTML clippings (<mark>, highlight/comment classes, data-color/data-comment/notes);
  * sidecar exports (JSON/CSV files named *annotation*/*highlight*/*zotero*/*批注* or shaped like
    annotation records) — normalised into the same schema;
  * agent-written sidecars in <work>/annotation_sidecars/ (e.g. manual/OCR transcription of handwritten
    marks with the actual quote/comment seen) — marked method=agent-sidecar, ocr_derived as declared.

Every annotation is anchored to a document block when possible (block_id, section, page, quote span);
duplicates / old-version annotations are merged so copies are not counted twice (also_in, independent).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, find_quote_span, norm_key, norm_text, read_json, read_jsonl, read_text,
                      sha256_file, tokens, truncate, utcnow, write_json, write_jsonl)  # noqa: E402
import pdflite  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ANN_HINT_RE = re.compile(r"(annotation|highlight|zotero|hypothesis|mendeley|readcube|批注|标注|划线|高亮|笔记)", re.I)
COLOR_MAP = {
    "yellow": "yellow", "green": "green", "cyan": "cyan", "magenta": "magenta", "blue": "blue", "red": "red",
    "darkyellow": "yellow", "darkyellow1": "yellow", "lightyellow": "yellow", "yellowgreen": "green",
    "darkgreen": "green", "lightgreen": "green", "darkblue": "blue", "lightblue": "blue", "darkred": "red",
    "lightred": "red", "pink": "pink", "orange": "orange", "purple": "purple", "gray": "gray", "grey": "gray",
    "lightgray": "gray", "darkgray": "gray", "black": "black", "white": "white", "lime": "green",
    "darkmagenta": "magenta", "darkcyan": "cyan", "teal": "cyan", "yellow1": "yellow",
    "黄": "yellow", "黄色": "yellow", "绿": "green", "绿色": "green", "蓝": "blue", "蓝色": "blue",
    "红": "red", "红色": "red", "粉": "pink", "粉色": "pink", "橙": "orange", "橙色": "orange",
    "紫": "purple", "紫色": "purple", "青": "cyan", "青色": "cyan", "灰": "gray", "灰色": "gray",
}
TYPE_MAP = {
    "highlight": "highlight", "underline": "underline", "squiggly": "squiggle", "squiggle": "squiggle",
    "strikeout": "strikeout", "strikethrough": "strikeout", "strike": "strikeout", "text": "sticky_note",
    "sticky_note": "sticky_note", "sticky": "sticky_note", "freetext": "marginal_note", "free_text": "marginal_note",
    "marginal_note": "marginal_note", "margin_note": "marginal_note", "note": "marginal_note", "comment": "comment",
    "ink": "ink", "handwritten": "handwritten", "handwriting": "handwritten", "clip": "clip", "clipping": "clip",
    "region": "region", "stamp": "stamp", "caret": "caret", "unknown": "unknown",
}


def norm_color(c):
    if c is None:
        return ""
    if isinstance(c, (list, tuple)):
        txt = ",".join(str(x) for x in c)
    else:
        txt = str(c).strip().lower()
    if txt in COLOR_MAP:
        return COLOR_MAP[txt]
    for k, v in COLOR_MAP.items():
        if k in txt:
            return v
    # hex / rgb approximations
    m = re.search(r"#([0-9a-f]{6})", txt)
    if m:
        h = m.group(1)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        if r > 180 and g > 180 and b < 140:
            return "yellow"
        if r > 180 and g < 140 and b < 140:
            return "red"
        if g > 150 and r < 150 and b < 150:
            return "green"
        if b > 150 and r < 150 and g < 150:
            return "blue"
    m = re.search(r"rgb\((\d+)\s*,\s*(\d+)\s*,\s*(\d+)\)", txt)
    if m:
        r, g, b = [int(x) for x in m.groups()]
        if r > 180 and g > 180 and b < 150:
            return "yellow"
        if g >= r and g >= b:
            return "green"
        if b >= r and b >= g:
            return "blue"
        return "red"
    return txt[:20]


def norm_type(t):
    if t is None:
        return "unknown"
    s = str(t).strip().lower().replace(" ", "_").replace("-", "_")
    return TYPE_MAP.get(s, TYPE_MAP.get(s.replace("_", ""), s[:30] or "unknown"))


class MiniDom(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "#doc", "attrs": {}, "children": [], "parent": None}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        node = {"tag": tag, "attrs": {k.lower(): (v or "") for k, v in attrs}, "children": [], "parent": self.stack[-1]}
        self.stack[-1]["children"].append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        node = {"tag": tag, "attrs": {k.lower(): (v or "") for k, v in attrs}, "children": [], "parent": self.stack[-1]}
        self.stack[-1]["children"].append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1]["children"].append(data)


def node_text(n):
    if isinstance(n, str):
        return n
    if n["tag"] in ("script", "style", "noscript", "template"):
        return ""
    return "".join(node_text(c) for c in n["children"])


def iter_nodes(n):
    if isinstance(n, str):
        return
    yield n
    for c in n["children"]:
        if not isinstance(c, str):
            yield from iter_nodes(c)


def block_anchor(blocks, quote, page=None, doc_id=None, min_overlap=0.5):
    """Find the block that contains the quote (same page if page given) else best token overlap."""
    q = (quote or "").strip()
    if not q:
        return None
    cands = [b for b in blocks if page is None or b.get("page") in (page, None)]
    if page is not None:
        same = [b for b in cands if b.get("page") == page]
        if same:
            cands = same
    for b in cands:
        span = find_quote_span(b.get("text") or "", q)
        if span:
            return {"block_id": b["block_id"], "section": b.get("section"), "page": b.get("page"),
                    "char_start": span[0], "char_end": span[1], "match": "verbatim"}
    qt = set(tokens(q))
    if not qt:
        return None
    best, best_score = None, 0.0
    for b in cands:
        bt = set(tokens(b.get("text") or ""))
        if not bt:
            continue
        ov = len(qt & bt) / len(qt)
        if ov > best_score:
            best, best_score = b, ov
    if best is not None and best_score >= min_overlap:
        text = best.get("text") or ""
        span = find_quote_span(text, q)
        return {"block_id": best["block_id"], "section": best.get("section"), "page": best.get("page"),
                "char_start": span[0] if span else None, "char_end": span[1] if span else None,
                "match": "token_overlap", "overlap": round(best_score, 2)}
    return None


def infer_color_from_style(style):
    m = re.search(r"background(?:-color)?\s*:\s*([^;]+)", style or "", re.I)
    if m:
        return norm_color(m.group(1))
    return ""


def html_annotations(path, blocks):
    txt = read_text(path)
    d = MiniDom()
    try:
        d.feed(txt)
        d.close()
    except Exception:
        return []
    out = []
    accepted = set()

    def walk(node, skip=False):
        if isinstance(node, str):
            return
        if skip:
            return
        if node["tag"] in ("script", "style", "noscript", "template"):
            return
        toks = ((node["attrs"].get("class") or "") + " " + (node["attrs"].get("id") or "") + " " +
                (node["attrs"].get("data-annotation-type") or "") + " " + (node["attrs"].get("role") or "")).lower()
        is_mark = node["tag"] == "mark"
        is_hl = bool(re.search(r"(?:^|[\s_\-])(?:highlight|hl|marked|annotation|highlighted)(?:$|[\s_\-])", toks))
        is_note = bool(re.search(r"(?:^|[\s_\-])(?:note|comment|margin-note|marginal_note|clip|clipping|excerpt|quote)(?:$|[\s_\-])", toks))
        if is_mark or is_hl or is_note:
            attrs = node["attrs"]
            text = re.sub(r"\s+", " ", node_text(node)).strip()
            comment = attrs.get("data-comment") or attrs.get("data-note") or attrs.get("title") or attrs.get("aria-label") or ""
            quote = attrs.get("data-quote") or attrs.get("data-highlight") or ""
            if not quote:
                quote = text
            if is_note and node["tag"] != "mark" and not is_hl and not attrs.get("data-quote"):
                # note-only nodes: quote may be empty, comment = text
                if not comment:
                    comment = text
            color = norm_color(attrs.get("data-color") or attrs.get("data-colour") or attrs.get("color") or
                               infer_color_from_style(attrs.get("style") or ""))
            typ = "highlight" if (is_mark or is_hl) else ("comment" if "comment" in toks else "marginal_note")
            if quote or comment:
                out.append({"type": typ, "color": color, "quote": quote, "comment": comment,
                            "author": attrs.get("data-author") or attrs.get("author") or "",
                            "created": attrs.get("data-created") or attrs.get("data-date") or "",
                            "page": None, "tags": [x.strip() for x in (attrs.get("data-tags") or "").split(",") if x.strip()],
                            "extraction_method": "html-markup", "confidence": "medium" if quote else "low"})
            accepted.add(id(node))
            # do not descend: avoid duplicate nested highlights
            return
        for c in node["children"]:
            walk(c)

    walk(d.root)
    return out


def parse_docx_annotations(path, blocks):
    out = []
    try:
        zf = zipfile.ZipFile(path)
    except Exception:
        return out
    comments = {}
    try:
        croot = ET.fromstring(zf.read("word/comments.xml"))
        for c in croot.findall(W + "comment"):
            cid = c.get(W + "id") or ""
            text = " ".join("".join(t.text or "" for t in p.findall(".//" + W + "t")) for p in c.findall(W + "p")).strip()
            comments[cid] = {"text": text, "author": c.get(W + "author") or "", "date": c.get(W + "date") or ""}
    except Exception:
        pass
    try:
        root = ET.fromstring(zf.read("word/document.xml"))
    except Exception:
        zf.close()
        return out
    body = root.find(W + "body")
    if body is None:
        zf.close()
        return out

    active = {}  # comment id -> list of text
    started = {}  # comment id -> first paragraph text
    hl_color, hl_buf = None, []
    para_no = 0
    pending_hl = {}

    def flush_hl():
        nonlocal hl_color, hl_buf
        if hl_buf:
            q = " ".join("".join(hl_buf).split()).strip()
            if q:
                out.append({"type": "highlight", "color": hl_color or "", "quote": q, "comment": "",
                            "author": "", "created": "", "page": None, "extraction_method": "docx-xml",
                            "confidence": "high", "tags": [], "_para": para_no})
        hl_color, hl_buf = None, []

    for p in body.iter(W + "p"):
        para_no += 1
        ptext_parts = []
        for el in p.iter():
            tag = el.tag
            if tag == W + "commentRangeStart":
                cid = el.get(W + "id") or ""
                active[cid] = []
                started[cid] = para_no
            elif tag == W + "commentRangeEnd":
                cid = el.get(W + "id") or ""
                if cid in active:
                    q = " ".join("".join(active.pop(cid)).split()).strip()
                    started.pop(cid, None)
                    if q:
                        out.append({"type": "comment", "color": "", "quote": q, "comment": "",
                                    "author": "", "created": "", "page": None, "extraction_method": "docx-xml",
                                    "confidence": "high", "tags": [], "_para": para_no, "_comment_id": cid})
            elif tag == W + "r":
                # run text
                rtxt = "".join(t.text or "" for t in el.iter(W + "t"))
                if rtxt:
                    ptext_parts.append(rtxt)
                    for cid in active:
                        active[cid].append(rtxt)
                rpr = el.find(W + "rPr")
                hcol = ""
                if rpr is not None:
                    h = rpr.find(W + "highlight")
                    if h is not None:
                        hcol = norm_color(h.get(W + "val"))
                    shd = rpr.find(W + "shd")
                    if not hcol and shd is not None:
                        fill = shd.get(W + "fill") or ""
                        if fill and fill.lower() not in ("auto", "ffffff", "none"):
                            hcol = norm_color(fill)
                if hcol and rtxt:
                    if hl_color == hcol:
                        hl_buf.append(rtxt)
                    else:
                        flush_hl()
                        hl_color = hcol
                        hl_buf = [rtxt]
                elif rtxt:
                    flush_hl()
        flush_hl()
    # comments still active at end
    for cid, buf in list(active.items()):
        q = " ".join("".join(buf).split()).strip()
        if q:
            out.append({"type": "comment", "color": "", "quote": q, "comment": "", "author": "", "created": "",
                        "page": None, "extraction_method": "docx-xml", "confidence": "high", "tags": [],
                        "_para": para_no, "_comment_id": cid})
    # attach comments metadata
    for a in out:
        cid = a.pop("_comment_id", None)
        if cid and cid in comments:
            a["comment"] = comments[cid]["text"]
            a["author"] = comments[cid]["author"]
            a["created"] = comments[cid]["date"]
    zf.close()
    return out


def parse_annotation_export(path, docs, blocks_by_doc, manifest):
    """Normalise a JSON/CSV sidecar export of annotations. Returns [] if the file is not annotation-like."""
    name = path.name.lower()
    content_hint = bool(ANN_HINT_RE.search(name))
    records = []
    if path.suffix.lower() == ".json":
        obj = read_json(path, None)
        if obj is None:
            return []
        raw_items = None
        if isinstance(obj, list):
            raw_items = obj
        elif isinstance(obj, dict):
            for k in ("annotations", "highlights", "items", "records", "notes", "data"):
                if isinstance(obj.get(k), list):
                    raw_items = obj[k]
                    break
            if raw_items is None and isinstance(obj.get("annotations"), dict):
                raw_items = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "quote": str(v)}
                             for k, v in obj["annotations"].items()]
        if raw_items is None:
            return []
        for it in raw_items:
            if isinstance(it, dict):
                records.append(it)
    elif path.suffix.lower() == ".csv":
        try:
            rdr = csv.DictReader(io.StringIO(read_text(path)))
            rows = [dict(r) for r in rdr]
        except Exception:
            return []
        header = " ".join((rdr.fieldnames or [])).lower() if 'rdr' in locals() else ""
        if not content_hint and not any(k in header for k in ("quote", "excerpt", "highlight", "comment", "annotation")):
            return []
        records = rows
    elif path.suffix.lower() in (".jsonl", ".ndjson"):
        try:
            records = [json.loads(l) for l in read_text(path).splitlines() if l.strip()]
        except Exception:
            return []
    else:
        return []
    # shape check: at least one record with a quote/text/excerpt/comment field
    shaped = [r for r in records if isinstance(r, dict) and any(str(r.get(k) or "").strip() for k in
              ("quote", "text", "excerpt", "highlight", "selected_text", "comment", "note", "annotation", "body"))]
    if not shaped or (not content_hint and len(shaped) < 1):
        return []
    out = []
    for r in shaped:
        quote = r.get("quote") or r.get("text") or r.get("excerpt") or r.get("highlight") or r.get("selected_text") or ""
        comment = r.get("comment") or r.get("note") or r.get("annotation") or r.get("body") or r.get("content") or ""
        if not quote and comment and not (r.get("type") or "").lower().startswith(("note", "comment")):
            # note-only record: keep comment as comment, quote empty
            pass
        typ = norm_type(r.get("type") or r.get("annotation_type") or r.get("kind") or ("highlight" if quote else "marginal_note"))
        color = norm_color(r.get("color") or r.get("colour") or r.get("colorHex") or r.get("color_hex"))
        page = r.get("page") or r.get("pageNumber") or r.get("page_number")
        try:
            page = int(page) if page not in (None, "") else None
        except Exception:
            page = None
        tags = r.get("tags") or r.get("label") or r.get("labels") or []
        if isinstance(tags, str):
            tags = [x.strip() for x in re.split(r"[,;|]", tags) if x.strip()]
        out.append({"type": typ, "color": color, "quote": str(quote or "").strip(),
                    "comment": str(comment or "").strip(), "page": page,
                    "author": str(r.get("author") or r.get("creator") or r.get("user") or ""),
                    "created": str(r.get("created") or r.get("date") or r.get("createdAt") or r.get("timestamp") or ""),
                    "tags": [str(x) for x in (tags if isinstance(tags, list) else [])],
                    "rect": r.get("rect") or r.get("position") or r.get("bbox"),
                    "extraction_method": "sidecar-export", "confidence": r.get("confidence") or ("high" if quote else "low"),
                    "ocr_derived": bool(r.get("ocr_derived") or r.get("ocr")),
                    "_target": r.get("document") or r.get("doc") or r.get("doc_id") or r.get("source_file") or r.get("file")
                    or r.get("filename") or r.get("pdf") or r.get("attachment") or r.get("title") or r.get("doi") or "",
                    "_record_id": r.get("id") or r.get("annotation_id") or r.get("uuid")})
    return out


def resolve_target(target, docs, blocks_by_doc, quote):
    if target:
        t = str(target).strip()
        tl = t.lower()
        for d in docs:
            names = [d.get("path", ""), Path(d.get("path", "")).name, Path(d.get("path", "")).stem,
                     (d.get("metadata") or {}).get("title") or "", (d.get("metadata") or {}).get("doi") or ""]
            if any(n and (n == t or n.lower() == tl or n.lower().endswith("/" + tl) or tl in n.lower()) for n in names):
                return d["doc_id"], "field:" + t[:60]
    # fallback: find the doc containing the quote verbatim / best overlap
    q = norm_key(quote or "")
    if not q:
        return None, ""
    best, best_span = None, 0
    for d in docs:
        if d.get("status") not in ("indexed", "needs_ocr", "empty_text"):
            continue
        # annotation export files are not evidence documents: never resolve quotes into them
        if ANN_HINT_RE.search(Path(d.get("path", "")).name):
            continue
        for b in blocks_by_doc.get(d["doc_id"], []):
            nt = norm_key(b.get("text") or "")
            if not nt:
                continue
            if q in nt:
                return d["doc_id"], "quote_search"
            ov = len(set(tokens(quote)) & set(tokens(b.get("text") or "")))
            if ov > best_span:
                best, best_span = d["doc_id"], ov
    if best and best_span >= max(3, int(0.5 * len(set(tokens(quote or ""))))):
        return best, "token_search"
    return None, ""


def load_agent_sidecars(work, docs):
    """<work>/annotation_sidecars/<doc_id|sha|basename>.json = [annotation,...] or {"annotations":[...]}."""
    d = Path(work) / "annotation_sidecars"
    out = {}
    if not d.exists():
        return out
    files = sorted([p for p in d.iterdir() if p.is_file() and p.suffix.lower() in (".json", ".jsonl")])
    by_key = {}
    for doc in docs:
        for k in (doc["doc_id"], doc.get("sha256"), Path(doc["path"]).name, Path(doc["path"]).stem):
            if k:
                by_key[str(k)] = doc["doc_id"]
    for p in files:
        key = p.stem
        rows = []
        if p.suffix.lower() == ".jsonl":
            rows = read_jsonl(p)
        else:
            obj = read_json(p, None)
            if isinstance(obj, list):
                rows = obj
            elif isinstance(obj, dict):
                rows = obj.get("annotations") or obj.get("items") or []
                if isinstance(rows, dict):
                    rows = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "quote": str(v)} for k, v in rows.items()]
        did = by_key.get(key)
        if not did:
            # try case-insensitive / contained match
            for k, v in by_key.items():
                if k.lower() == key.lower() or key.lower() in k.lower():
                    did = v
                    break
        norm = []
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict):
                continue
            typ = norm_type(r.get("type") or r.get("kind") or "unknown")
            norm.append({
                "type": typ, "color": norm_color(r.get("color") or r.get("colour")),
                "quote": str(r.get("quote") or r.get("text") or r.get("excerpt") or "").strip(),
                "comment": str(r.get("comment") or r.get("note") or "").strip(),
                "page": (int(r["page"]) if str(r.get("page") or "").isdigit() else None),
                "rect": r.get("rect") or r.get("bbox"), "author": str(r.get("author") or "agent-sidecar"),
                "created": str(r.get("created") or ""), "tags": r.get("tags") if isinstance(r.get("tags"), list) else [],
                "extraction_method": "agent-sidecar",
                "confidence": r.get("confidence") or ("low" if r.get("ocr_derived") or r.get("ocr") else "medium"),
                "ocr_derived": bool(r.get("ocr_derived") or r.get("ocr")), "_sidecar": p.name,
                "_source_note": r.get("source_note") or r.get("notes") or "",
            })
        out[did] = out.get(did, []) + norm
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="/input")
    args = ap.parse_args()
    work = Path(args.work)
    inp = Path(args.input)
    manifest = read_json(work / "input_manifest.json", {}) or {}
    notes = read_json(work / "case_notes.json", {}) or {}
    docobj = read_json(work / "library" / "documents.json", {}) or {}
    docs = docobj.get("documents") or []
    blocks = read_jsonl(work / "library" / "blocks.jsonl")
    versions = read_json(work / "library" / "versions.json", {}) or {}
    membership = versions.get("doc_membership") or {}
    legend = notes.get("color_legend") or {}
    blocks_by_doc = {}
    for b in blocks:
        blocks_by_doc.setdefault(b["doc_id"], []).append(b)
    by_id = {d["doc_id"]: d for d in docs}
    sidecar_manual = load_agent_sidecars(work, docs)

    raw_by_doc = {d["doc_id"]: [] for d in docs}
    export_files = []

    def add(doc_id, a, source_file=""):
        if doc_id is None:
            return
        b = dict(a)
        b["_source_file"] = source_file
        raw_by_doc.setdefault(doc_id, []).append(b)

    # ---------------- per document extraction ----------------
    for d in docs:
        did = d["doc_id"]
        path = Path(d.get("abs_path") or (inp / d["path"]))
        typ = d.get("type") or ""
        if d.get("status") in ("inaccessible", "unsupported", "parse_failed"):
            append_op(work, "annotate", "skip_document", d["path"], "skipped", "status=%s (%s)" % (d.get("status"), "; ".join(d.get("errors") or [])))
            continue
        dblocks = blocks_by_doc.get(did, [])
        if typ == "pdf":
            try:
                res = pdflite.extract_pdf(str(path))
                for a in res.get("annotations") or []:
                    quote = a.get("quote") or ""
                    comment = a.get("contents") or ""
                    if not quote and not comment:
                        continue
                    # scanned / no text layer: use OCR sidecar single block on page if available
                    ocr_derived = False
                    if not quote and a.get("page"):
                        page_blocks = [b for b in dblocks if b.get("page") == a.get("page")]
                        if len(page_blocks) == 1 and (d.get("extraction_route") or "").startswith("sidecar"):
                            quote = page_blocks[0]["text"][:400]
                            ocr_derived = True
                    add(did, {"type": norm_type(a.get("type") or a.get("subtype")), "color": norm_color(a.get("color")),
                              "quote": quote, "comment": comment, "page": a.get("page"), "rect": a.get("rect") or a.get("quadpoints"),
                              "author": a.get("author") or "", "created": a.get("created") or "", "tags": [],
                              "extraction_method": "pdflite-annot", "confidence":
                              ("high" if a.get("quote_method") == "line" else "medium" if a.get("quote_method") == "partial_line_approx" else "low"),
                              "ocr_derived": ocr_derived}, d["path"])
            except Exception as e:
                append_op(work, "annotate", "pdf_annotations_failed", d["path"], "error", str(e)[:200])
        elif typ == "docx":
            try:
                for a in parse_docx_annotations(str(path), dblocks):
                    add(did, a, d["path"])
            except Exception as e:
                append_op(work, "annotate", "docx_annotations_failed", d["path"], "error", str(e)[:200])
        elif typ in ("html", "htm"):
            try:
                for a in html_annotations(str(path), dblocks):
                    add(did, a, d["path"])
            except Exception as e:
                append_op(work, "annotate", "html_annotations_failed", d["path"], "error", str(e)[:200])
        # agent/manual sidecars
        for a in sidecar_manual.get(did, []):
            add(did, a, "annotation_sidecars/" + str(a.get("_sidecar") or ""))
        # sidecar exports (JSON/CSV) are processed once below
    # ---------------- sidecar export files ----------------
    for rel in manifest.get("corpus_files") or []:
        p = inp / rel
        if p.suffix.lower() not in (".json", ".jsonl", ".ndjson", ".csv"):
            continue
        if p.name.lower() in ("case.json",):
            continue
        # skip the same files already treated as annotation sidecars? they are exports, separate
        recs = parse_annotation_export(p, docs, blocks_by_doc, manifest)
        if not recs:
            continue
        export_files.append({"path": rel, "records": len(recs)})
        for a in recs:
            target = a.pop("_target", "")
            rid = a.pop("_record_id", "")
            did, how = resolve_target(target, docs, blocks_by_doc, a.get("quote") or "")
            if did:
                a["_resolved_by"] = how
                if rid:
                    a["_record_id"] = rid
                add(did, a, rel)
            else:
                # unresolved export record: attach to a pseudo doc so it is not lost
                pid = "UNRESOLVED"
                raw_by_doc.setdefault(pid, []).append(dict(a, _source_file=rel, _target=str(target), _unresolved=True))
    append_op(work, "annotate", "exports", "sidecar-exports", "ok",
              "files=%d records=%d" % (len(export_files), sum(e["records"] for e in export_files)))

    # ---------------- dedupe within doc, assign IDs ----------------
    annotations = []
    doc_summary = []
    seq = 0
    for d in docs + ([{"doc_id": "UNRESOLVED", "path": "(unresolved export)", "sha256": None, "status": "export"}] if "UNRESOLVED" in raw_by_doc and raw_by_doc["UNRESOLVED"] else []):
        did = d["doc_id"]
        items = raw_by_doc.get(did) or []
        seen = {}
        kept = []
        for a in items:
            a = dict(a)
            page = a.get("page")
            key = (a.get("type"), a.get("color"), page,
                   norm_key(a.get("quote") or "")[:200], norm_key(a.get("comment") or "")[:120])
            if key in seen:
                prev = seen[key]
                prev.setdefault("merged_sources", []).append(a.get("_source_file") or "")
                continue
            seen[key] = a
            kept.append(a)
        for a in kept:
            seq += 1
            aid = "A%03d" % seq
            m = membership.get(did) or {}
            quote = a.get("quote") or ""
            anchor = block_anchor(blocks_by_doc.get(did, []), quote, page=a.get("page")) if quote else None
            anchor_obj = {
                "block_id": anchor.get("block_id") if anchor else None,
                "section": anchor.get("section") if anchor else None,
                "page": a.get("page"),
                "char_start": anchor.get("char_start") if anchor else None,
                "char_end": anchor.get("char_end") if anchor else None,
                "match": anchor.get("match") if anchor else ("comment_only" if a.get("comment") else "unanchored"),
                "overlap": anchor.get("overlap") if anchor else None,
                "rect": a.get("rect"),
            }
            color = a.get("color") or ""
            ann = {
                "annotation_id": aid,
                "doc_id": did, "path": d.get("path"), "title": d.get("title") or (d.get("metadata") or {}).get("title"),
                "sha256": d.get("sha256"), "work_id": m.get("work_id"), "canonical_doc_id": m.get("canonical_doc_id"),
                "version": m.get("version") or (d.get("metadata") or {}).get("version"),
                "role": m.get("role"), "independent": bool(m.get("independent", True)) if d.get("status") != "export" else False,
                "type": a.get("type") or "unknown", "color": color, "color_meaning": legend.get(color) or legend.get(norm_color(color)) or "",
                "legend_explained": bool(legend.get(color) or legend.get(norm_color(color))),
                "quote": quote, "comment": a.get("comment") or "",
                "quote_sha256": (__import__("hashlib").sha256(norm_text(quote).encode("utf-8")).hexdigest() if quote else None),
                "page": a.get("page"), "rect": a.get("rect"), "author": a.get("author") or "", "created": a.get("created") or "",
                "tags": a.get("tags") or [],
                "anchor": anchor_obj,
                "extraction": {"method": a.get("extraction_method") or "unknown", "confidence": a.get("confidence") or "medium",
                               "ocr_derived": bool(a.get("ocr_derived")), "resolved_by": a.get("_resolved_by"),
                               "sidecar_note": a.get("_source_note") or ""},
                "provenance": {"source_file": a.get("_source_file") or d.get("path"), "merged_sources": a.get("merged_sources") or [],
                               "record_id": a.get("_record_id")},
                "unresolved_target": bool(a.get("_unresolved")),
                "also_in": [], "superseded_by": None,
            }
            annotations.append(ann)
        doc_summary.append({"doc_id": did, "path": d.get("path"), "type": d.get("type"), "status": d.get("status"),
                            "annotations": len(kept), "by_type": _count_by(kept, "type"), "by_color": _count_by(kept, "color")})

    # ---------------- merge duplicates / old versions into canonical ----------------
    by_doc = {}
    for a in annotations:
        by_doc.setdefault(a["doc_id"], []).append(a)
    removed = set()
    for a in annotations:
        if a["doc_id"] in by_doc and a.get("role") and a.get("role") != "canonical" and not a.get("independent"):
            canon_doc = a.get("canonical_doc_id")
            if not canon_doc or canon_doc == a["doc_id"]:
                continue
            key = (a["type"], a["color"], norm_key(a["quote"])[:200], norm_key(a["comment"])[:120])
            match = None
            for b in by_doc.get(canon_doc, []):
                kb = (b["type"], b["color"], norm_key(b["quote"])[:200], norm_key(b["comment"])[:120])
                if kb == key:
                    match = b
                    break
            if match:
                match["also_in"].append({"annotation_id": a["annotation_id"], "doc_id": a["doc_id"], "path": a["path"],
                                         "version": a.get("version"), "role": a.get("role"),
                                         "independent": False, "sha256": a.get("sha256")})
                removed.add(a["annotation_id"])
            else:
                a["version_specific"] = True
                a["superseded_by"] = None
    annotations = [a for a in annotations if a["annotation_id"] not in removed]

    counts = {}
    for a in annotations:
        counts[a["type"]] = counts.get(a["type"], 0) + 1
    out = {
        "case_id": manifest.get("case_id"), "generated_at": utcnow(),
        "color_legend": legend, "legend_explained": sum(1 for a in annotations if a.get("legend_explained")),
        "counts": {"annotations": len(annotations), "by_type": counts,
                   "by_color": _count_by(annotations, "color"),
                   "unanchored": sum(1 for a in annotations if not a["anchor"].get("block_id")),
                   "ocr_derived": sum(1 for a in annotations if a["extraction"].get("ocr_derived")),
                   "low_confidence": sum(1 for a in annotations if a["extraction"].get("confidence") == "low"),
                   "merged_version_duplicates": len(removed),
                   "unresolved_exports": sum(1 for a in annotations if a.get("unresolved_target"))},
        "documents": doc_summary, "export_files": export_files,
        "annotations": annotations,
    }
    write_json(work / "annotations.json", out)
    write_jsonl(work / "annotations.jsonl", annotations)
    for ds in doc_summary:
        append_op(work, "annotate", "document", ds["path"], "ok" if ds["annotations"] else "no_annotations",
                  "annotations=%d by_type=%s by_color=%s" % (ds["annotations"], json.dumps(ds["by_type"], ensure_ascii=False),
                                                             json.dumps(ds["by_color"], ensure_ascii=False)))
    append_op(work, "annotate", "finish", "annotations", "ok", json.dumps(out["counts"], ensure_ascii=False))
    print("ANNOTATIONS:", len(annotations), "| by_type:", counts, "| by_color:", out["counts"]["by_color"])
    print("UNANCHORED:", out["counts"]["unanchored"], "| OCR_DERIVED:", out["counts"]["ocr_derived"],
          "| LOW_CONF:", out["counts"]["low_confidence"], "| MERGED_DUP:", len(removed),
          "| UNRESOLVED_EXPORTS:", out["counts"]["unresolved_exports"])
    print("LEGEND:", json.dumps(legend, ensure_ascii=False)[:200], "| exports:", export_files)
    for ds in doc_summary:
        print("  %s %-8s %-10s annotations=%-3d %s" % (ds["doc_id"], ds["type"], ds["status"], ds["annotations"], ds["path"]))
    print("WROTE:", work / "annotations.json", "|", work / "annotations.jsonl")
    return 0


def _count_by(items, key):
    out = {}
    for x in items:
        k = x.get(key) or "(none)"
        out[k] = out.get(k, 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
