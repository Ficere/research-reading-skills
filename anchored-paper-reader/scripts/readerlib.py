#!/usr/bin/env python3
"""readerlib.py — evidence-anchored research reading core (stdlib only).

Document model: pages → paragraph blocks with stable block ids, physical page, printed page
label, section path and text hashes. Reading state (JSON): documents, selections, pending
questions, Q&A with claim-level evidence anchors, annotations, reading positions, events.

Every write validates first; a validation error raises OpError and leaves the state file
byte-identical. No LLM is called by this library: the reading Agent supplies answers and
this library verifies that every claim quote exists in the actual document.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCHEMA = "paper-reader/v1"
ALLOWED_QA_STATUS = {"answered", "partial", "insufficient_evidence", "input_error"}
QA_STATUS_LABELS = {
    "answered": "answered from supplied context",
    "partial": "partially answered; limits stated",
    "insufficient_evidence": "insufficient evidence in supplied context",
    "input_error": "input could not be read / question out of scope",
}


class OpError(Exception):
    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


def fail(code, message, detail=None):
    raise OpError(code, message, detail)


# ----------------------------------------------------------------------------- basics
def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(text):
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def norm_quote(text):
    t = unicodedata.normalize("NFC", text or "").replace("\u00a0", " ").replace("\u00ad", "")
    return norm_ws(t)


def quote_in_text(quote, text):
    return bool(norm_quote(quote)) and norm_quote(quote) in norm_quote(text)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_text(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def now_iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def word_count(text):
    return len(re.findall(r"[A-Za-z0-9]+", text or "")) + len(re.findall(r"[\u4e00-\u9fff]", text or ""))


# ----------------------------------------------------------------------------- extraction
def _html_to_text(raw):
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<h([1-6])[^>]*>", lambda m: "\n" + "#" * int(m.group(1)) + " ", raw)
    raw = re.sub(r"(?i)</h[1-6]>", "\n", raw)
    raw = re.sub(r"(?i)<(br|/p|/div|/li|/tr|/section|/article)[^>]*>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return html.unescape(raw)


def _docx_to_text(path):
    out = []
    with zipfile.ZipFile(path) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = root.find(f"{ns}body")
    if body is None:
        return ""
    for p in body.iter(f"{ns}p"):
        txt = "".join(t.text or "" for t in p.iter(f"{ns}t")).strip()
        if not txt:
            continue
        ps = p.find(f"{ns}pPr/{ns}pStyle")
        style = (ps.get(f"{ns}val", "") if ps is not None else "").lower()
        m = re.search(r"heading\s*([1-6])", style)
        out.append(("#" * int(m.group(1)) + " " if m else "") + txt)
    return "\n\n".join(out)


def _run(cmd, timeout=180):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        if r.returncode == 0:
            return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def _pdf_pages(path):
    path = str(path)
    pages, engine = [], ""
    exe = shutil.which("pdftotext")
    if exe:
        raw = _run([exe, "-layout", "-enc", "UTF-8", path, "-"])
        if raw:
            pages = raw.split("\f")
            if pages and not pages[-1].strip():
                pages.pop()
            engine = "pdftotext"
    if not pages:
        try:
            import fitz  # type: ignore
            d = fitz.open(path)
            pages = [p.get_text("text") for p in d]
            engine = "pymupdf"
        except Exception:
            pass
    if not pages:
        try:
            from pypdf import PdfReader  # type: ignore
            pages = [(p.extract_text() or "") for p in PdfReader(path).pages]
            engine = "pypdf"
        except Exception:
            pass
    if not pages:
        try:
            import pdfplumber  # type: ignore
            with pdfplumber.open(path) as pdf:
                pages = [(p.extract_text() or "") for p in pdf.pages]
            engine = "pdfplumber"
        except Exception:
            pass
    return pages or [], (engine or "none")


def extract_pages(path):
    """Return {"format","pages","engine","no_text_layer"}.

    Plain text/Markdown may contain form-feed characters to delimit physical pages (used by
    the synthetic self-check and by tools that pre-split pages).
    """
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        text = _docx_to_text(path)
        return {"format": "docx", "pages": [text], "engine": "zip+xml", "no_text_layer": not text.strip()}
    if ext == ".pdf":
        pages, engine = _pdf_pages(path)
        total = sum(len(norm_ws(p)) for p in pages)
        return {"format": "pdf", "pages": pages, "engine": engine, "no_text_layer": total < 20}
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raw = ""
    if ext in (".html", ".htm"):
        raw = _html_to_text(raw)
    if ext == ".json":
        try:
            obj = json.loads(raw)

            def walk(o, key=""):
                if isinstance(o, dict):
                    for k, v in o.items():
                        walk(v, k)
                elif isinstance(o, list):
                    for v in o:
                        walk(v, key)
                elif o is not None:
                    yield f"{key}: {o}" if key else str(o)
            raw = "\n".join(walk(obj))
        except ValueError:
            pass
    pages = raw.split("\f") if "\f" in raw else [raw]
    total = sum(len(norm_ws(p)) for p in pages)
    return {"format": ext.lstrip(".") or "txt", "pages": pages, "engine": "builtin", "no_text_layer": total < 20}


# ----------------------------------------------------------------------------- document model
PAGE_NUM_LINE = re.compile(r"^\s*(?:page\s*)?(\d{1,4})(?:\s*(?:of|/)\s*\d{1,4})?\s*$", re.I)
HEAD_MD = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
HEAD_NUM = re.compile(r"^(\d+(?:\.\d+)*\.?|Abstract|Introduction|Methods?|Materials and Methods|Results?|Discussion|Conclusions?|Limitations?|References|Acknowledg(?:e)?ments?|Appendix)\s*[:.]?\s+\S.{0,80}$", re.I)
LIST_LINE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")


def _page_lines_without_marker(page_text):
    lines = [ln.rstrip() for ln in (page_text or "").replace("\r\n", "\n").split("\n")]
    label = None
    nonempty = [i for i, ln in enumerate(lines) if ln.strip()]
    for idx in (nonempty[-1:] + nonempty[:1] if nonempty else []):
        m = PAGE_NUM_LINE.match(lines[idx])
        if m and len(lines[idx].strip()) <= 24:
            label = m.group(1)
            marks = set(nonempty[-2:]) | set(nonempty[:2])
            for j in list(marks):
                if PAGE_NUM_LINE.match(lines[j]) and len(lines[j].strip()) <= 24:
                    lines[j] = ""
            break
    return lines, label


def detect_printed_labels(pages):
    labels = []
    for p in pages:
        _, label = _page_lines_without_marker(p)
        labels.append(label)
    return labels


def _chunks(lines):
    chunks, cur = [], []
    for ln in lines:
        if not ln.strip():
            if cur:
                chunks.append(cur)
                cur = []
        else:
            cur.append(ln)
    if cur:
        chunks.append(cur)
    return chunks


def parse_doc_pages(pages, doc_id, source, labels=None, title=None):
    blocks, pages_meta = [], []
    section_path = []
    order = 0
    pbi = 0
    for pi, page_text in enumerate(pages):
        page_no = pi + 1
        printed = labels[pi] if labels and pi < len(labels) else None
        lines, detected = _page_lines_without_marker(page_text)
        if printed is None and detected:
            printed = detected
        page_blocks = []
        for chunk in _chunks(lines):
            raw = "\n".join(chunk).strip()
            if not raw:
                continue
            hm = HEAD_MD.match(chunk[0]) if len(chunk) == 1 else None
            kind = "paragraph"
            level = 0
            if hm:
                kind, level = "heading", len(hm.group(1))
                raw = hm.group(2).strip()
                section_path = section_path[: max(0, level - 1)] + [raw]
            elif len(chunk) == 1 and len(raw) <= 110 and HEAD_NUM.match(raw):
                kind, level = "heading", 1
                section_path = [raw]
            elif all(LIST_LINE.match(x) for x in chunk if x.strip()):
                kind = "list"
            elif chunk and chunk[0].lstrip().startswith("|"):
                kind = "table"
            order += 1
            pbi += 1
            b = {
                "block_id": f"{doc_id}-B{order:04d}",
                "doc_id": doc_id,
                "page": page_no,
                "printed_page": printed,
                "page_block_index": pbi,
                "kind": kind,
                "level": level,
                "order": order,
                "section": section_path[-1] if section_path else "",
                "section_path": list(section_path),
                "text": raw,
                "text_sha256": sha256_text(raw),
                "chars": len(raw),
                "words": word_count(raw),
                "source": source,
            }
            blocks.append(b)
            page_blocks.append(b["block_id"])
        pages_meta.append({"page": page_no, "printed_label": printed, "block_ids": page_blocks,
                           "chars": len(page_text or ""), "page_text_sha256": sha256_text(page_text or "")})
        pbi = 0
    if title is None:
        heads = [b["text"] for b in blocks if b["kind"] == "heading"]
        title = heads[0] if heads else (blocks[0]["text"][:100] if blocks else source)
    return {
        "doc_id": doc_id,
        "title": title,
        "source": source,
        "format": None,
        "engine": None,
        "no_text_layer": not blocks,
        "pages": pages_meta,
        "blocks": blocks,
        "stats": {"pages": len(pages), "blocks": len(blocks), "chars": sum(b["chars"] for b in blocks),
                  "words": sum(b["words"] for b in blocks)},
    }


def block_by_id(doc, block_id):
    for b in doc.get("blocks", []):
        if b["block_id"] == block_id:
            return b
    return None


def _page_blocks(doc, page=None, printed_page=None):
    blocks = doc.get("blocks", [])
    if page is not None:
        return [b for b in blocks if b["page"] == int(page)]
    if printed_page is not None:
        return [b for b in blocks if str(b.get("printed_page") or "") == str(printed_page)]
    return blocks


def find_quote(doc, quote, block_id=None, page=None, printed_page=None):
    """Locate a quote in the document model; returns an anchor dict or None."""
    nq = norm_quote(quote)
    if not nq:
        return None
    blocks = doc.get("blocks", [])
    if block_id:
        b = block_by_id(doc, block_id)
        if not b or nq not in norm_quote(b["text"]):
            return None
        matched = [b]
    else:
        candidates = _page_blocks(doc, page, printed_page) if (page is not None or printed_page is not None) else blocks
        matched = None
        for b in candidates:
            if nq in norm_quote(b["text"]):
                matched = [b]
                break
        if matched is None:
            for i in range(len(candidates)):
                acc = ""
                for j in range(i, min(i + 8, len(candidates))):
                    acc = (acc + " " + norm_quote(candidates[j]["text"])).strip()
                    if nq in acc:
                        matched = candidates[i:j + 1]
                        break
                if matched:
                    break
        if matched is None:
            return None
    first = matched[0]
    return {
        "block_ids": [b["block_id"] for b in matched],
        "page": first["page"],
        "printed_page": first.get("printed_page"),
        "section": first.get("section", ""),
        "kind": first.get("kind", "paragraph"),
        "quote": quote,
        "quote_sha256": sha256_text(nq),
        "verified": True,
        "match_type": "single_block" if len(matched) == 1 else "multi_block",
        "match_block_count": len(matched),
    }


# ----------------------------------------------------------------------------- state
def state_path(work):
    return Path(work) / "reading" / "state.json"


def init_state(case_id, docs):
    return {
        "schema": SCHEMA,
        "case_id": case_id,
        "created_at": now_iso(),
        "documents": {d["doc_id"]: d for d in docs},
        "selections": [],
        "questions": [],
        "qas": [],
        "annotations": [],
        "positions": {},
        "events": [{"at": now_iso(), "op": "open", "detail": {"documents": [d["doc_id"] for d in docs]}}],
        "counters": {"selection": 0, "qa": 0, "annotation": 0, "question": 0, "claim": 0},
    }


def load_state(work):
    st = read_json(state_path(work))
    if not isinstance(st, dict) or st.get("schema") != SCHEMA:
        fail("E_NO_WORKSPACE", "No reading workspace found; run read_case.py first.", {"path": str(state_path(work))})
    return st


def save_state(work, state):
    path = state_path(work)
    tmp = path.with_suffix(".json.tmp")
    write_json(tmp, state)
    os.replace(tmp, path)


def _count(state, key):
    c = state.setdefault("counters", {"selection": 0, "qa": 0, "annotation": 0, "question": 0, "claim": 0})
    c[key] = int(c.get(key, 0)) + 1
    return c[key]


def _doc(state, doc_id):
    docs = state.get("documents", {})
    if doc_id not in docs:
        fail("E_DOC_NOT_FOUND", f"Document {doc_id} not found.", {"doc_id": doc_id, "available": list(docs)})
    return docs[doc_id]


def _event(state, op, detail=None):
    state.setdefault("events", []).append({"at": now_iso(), "op": op, "detail": detail or {}})


def locate(doc, page=None, printed_page=None, section=None, keyword=None, block=None, max_results=40):
    results = []
    blocks = doc.get("blocks", [])
    if block:
        b = block_by_id(doc, block)
        if not b:
            return {"doc_id": doc["doc_id"], "query": {"block": block}, "count": 0, "results": []}
        results = [{"block_id": b["block_id"], "page": b["page"], "printed_page": b.get("printed_page"),
                    "section": b.get("section", ""), "kind": b["kind"], "snippet": b["text"][:240]}]
        return {"doc_id": doc["doc_id"], "query": {"block": block}, "count": len(results), "results": results}
    if page is not None or printed_page is not None:
        blocks = _page_blocks(doc, page, printed_page)
    if section:
        sec_l = str(section).lower()
        blocks = [b for b in blocks if sec_l in str(b.get("section", "")).lower() or sec_l in "\n".join(b.get("section_path", [])).lower()]
    if keyword:
        pat = re.compile(re.escape(str(keyword)), re.I)
        for b in blocks:
            for m in pat.finditer(b["text"]):
                s, e = max(0, m.start() - 70), min(len(b["text"]), m.end() + 70)
                snip = ("…" if s > 0 else "") + b["text"][s:e].replace("\n", " ") + ("…" if e < len(b["text"]) else "")
                results.append({"block_id": b["block_id"], "page": b["page"], "printed_page": b.get("printed_page"),
                                "section": b.get("section", ""), "kind": b["kind"],
                                "snippet": snip, "match": m.group(0), "char_start": m.start(), "char_end": m.end()})
                if len(results) >= max_results:
                    break
            if len(results) >= max_results:
                break
    elif page is not None or printed_page is not None or section:
        for b in blocks[:max_results]:
            results.append({"block_id": b["block_id"], "page": b["page"], "printed_page": b.get("printed_page"),
                            "section": b.get("section", ""), "kind": b["kind"], "snippet": b["text"][:240]})
    return {"doc_id": doc["doc_id"], "query": {"page": page, "printed_page": printed_page, "section": section,
                                               "keyword": keyword, "block": block}, "count": len(results), "results": results}


def resolve_anchor(state, doc_id, spec, selection_id=None):
    """Resolve one evidence spec into a verified anchor. spec may reference a selection or give quote/block."""
    doc = _doc(state, doc_id)
    if not isinstance(spec, dict):
        fail("E_BAD_EVIDENCE", "Evidence item must be an object.")
    sel_ref = spec.get("selection") or spec.get("selection_id") or spec.get("anchor")
    if sel_ref:
        for s in state.get("selections", []):
            if s["selection_id"] == sel_ref:
                sd = _doc(state, s["doc_id"])
                return {
                    "anchor_type": "selection", "selection_id": sel_ref, "doc_id": s["doc_id"],
                    "block_ids": s["block_ids"], "page": s["page"], "printed_page": s.get("printed_page"),
                    "section": s.get("section", ""), "quote": s["quote"], "quote_sha256": s["quote_sha256"],
                    "verified": True,
                }
        fail("E_SELECTION_NOT_FOUND", f"Referenced selection {sel_ref} does not exist.", {"selection_id": sel_ref})
    quote = str(spec.get("quote", "") or "")
    block_id = str(spec.get("block_id", "") or "") or None
    page = spec.get("page")
    printed_page = spec.get("printed_page")
    if not quote and block_id:
        b = block_by_id(doc, block_id)
        if not b:
            fail("E_EVIDENCE_BLOCK_NOT_FOUND", f"Block {block_id} not found.", {"block_id": block_id})
        quote = b["text"]
    if not quote:
        fail("E_EVIDENCE_QUOTE_EMPTY", "Evidence item needs a quote or a selection/block reference.", {"spec": spec})
    anchor = find_quote(doc, quote, block_id=block_id, page=page, printed_page=printed_page)
    if not anchor:
        fail("E_EVIDENCE_QUOTE_NOT_FOUND", "The evidence quote is not an exact substring of the cited document text.",
             {"doc_id": doc_id, "block_id": block_id, "quote": quote[:200]})
    anchor["anchor_type"] = "quote" if block_id else "quote_global"
    anchor["doc_id"] = doc_id
    return anchor


def create_selection(state, doc_id, quote=None, block_id=None, start=None, end=None, label=None):
    doc = _doc(state, doc_id)
    if quote:
        anchor = find_quote(doc, quote, block_id=block_id)
        if not anchor:
            fail("E_SELECTION_QUOTE_NOT_FOUND", "Selected text is not an exact substring of the document.", {"doc_id": doc_id, "quote": quote[:200]})
        selected_quote = quote
    elif block_id:
        b = block_by_id(doc, block_id)
        if not b:
            fail("E_BLOCK_NOT_FOUND", f"Block {block_id} not found.", {"doc_id": doc_id, "block_id": block_id})
        text = b["text"]
        if start is not None or end is not None:
            s = int(start or 0)
            e = int(end) if end is not None else len(text)
            if s < 0 or e > len(text) or s >= e:
                fail("E_SELECTION_RANGE", "Selection range is out of bounds.", {"block_id": block_id, "chars": len(text), "start": start, "end": end})
            selected_quote = text[s:e]
        else:
            selected_quote = text
        anchor = find_quote(doc, selected_quote, block_id=block_id)
        if not anchor:
            fail("E_SELECTION_QUOTE_NOT_FOUND", "Selected slice is not found in the block.", {"block_id": block_id})
    else:
        fail("E_SELECTION_REQUIRED", "Provide --quote or --block (+ optional --start/--end).")
    if not norm_quote(selected_quote):
        fail("E_SELECTION_EMPTY", "Selected text is empty after whitespace normalization.")
    n = _count(state, "selection")
    sid = f"SEL-{n:03d}"
    sel = {
        "selection_id": sid,
        "doc_id": doc_id,
        "page": anchor["page"],
        "printed_page": anchor.get("printed_page"),
        "section": anchor.get("section", ""),
        "block_ids": anchor["block_ids"],
        "quote": selected_quote,
        "quote_sha256": sha256_text(norm_quote(selected_quote)),
        "label": (label or "").strip() or None,
        "created_at": now_iso(),
    }
    state.setdefault("selections", []).append(sel)
    _event(state, "select", {"selection_id": sid, "doc_id": doc_id, "page": sel["page"], "block_ids": sel["block_ids"]})
    return sel


def selection_context(state, selection_id, window=1):
    sel = next((s for s in state.get("selections", []) if s["selection_id"] == selection_id), None)
    if not sel:
        fail("E_SELECTION_NOT_FOUND", f"Selection {selection_id} does not exist.", {"selection_id": selection_id})
    doc = _doc(state, sel["doc_id"])
    blocks = doc["blocks"]
    idxs = [i for i, b in enumerate(blocks) if b["block_id"] in sel["block_ids"]]
    if not idxs:
        fail("E_ANCHOR_STALE", f"Selection {selection_id} no longer matches the document blocks.")
    lo, hi = max(0, min(idxs) - int(window)), min(len(blocks) - 1, max(idxs) + int(window))
    ctx = []
    for i in range(lo, hi + 1):
        b = blocks[i]
        ctx.append({
            "block_id": b["block_id"], "page": b["page"], "printed_page": b.get("printed_page"),
            "section": b.get("section", ""), "kind": b["kind"], "text": b["text"],
            "is_selected": b["block_id"] in sel["block_ids"],
            "page_block_index": b.get("page_block_index"),
        })
    return {
        "selection": sel,
        "doc_id": doc["doc_id"],
        "title": doc.get("title", ""),
        "context_blocks": ctx,
        "page_label": f"physical {sel['page']}" + (f" / printed {sel['printed_page']}" if sel.get("printed_page") else ""),
        "instructions": [
            "Answer only from the selected text and the context blocks shown here (plus other verified anchors in this document).",
            "Every claim must cite at least one evidence item: {\"selection\": \"SEL-xxx\"} or {\"block_id\": \"...\", \"quote\": \"exact substring\"}.",
            "If the context does not support an answer, use status=insufficient_evidence and state what is missing.",
            "Do not add facts, numbers or citations that are not in the document.",
        ],
    }


def add_question(state, selection_id, question):
    sel = next((s for s in state.get("selections", []) if s["selection_id"] == selection_id), None)
    if not sel:
        fail("E_SELECTION_NOT_FOUND", f"Selection {selection_id} does not exist.", {"selection_id": selection_id})
    q = (question or "").strip()
    if not q:
        fail("E_EMPTY_QUESTION", "Question is empty.")
    n = _count(state, "question")
    qid = f"Q-{n:03d}"
    item = {"question_id": qid, "selection_id": selection_id, "doc_id": sel["doc_id"],
            "question": q, "status": "open", "qa_id": None, "created_at": now_iso()}
    state.setdefault("questions", []).append(item)
    _event(state, "question", {"question_id": qid, "selection_id": selection_id})
    return item


def record_qa(state, selection_id, question, answer_obj, question_id=None):
    sel = next((s for s in state.get("selections", []) if s["selection_id"] == selection_id), None)
    if not sel:
        fail("E_SELECTION_NOT_FOUND", f"Selection {selection_id} does not exist.", {"selection_id": selection_id})
    doc_id = sel["doc_id"]
    _doc(state, doc_id)
    q = (question or "").strip()
    q_item = None
    if question_id:
        q_item = next((x for x in state.get("questions", []) if x["question_id"] == question_id), None)
        if not q_item:
            fail("E_QUESTION_NOT_FOUND", f"Pending question {question_id} does not exist.", {"question_id": question_id})
        q = q_item["question"]
        if q_item.get("selection_id") != selection_id:
            fail("E_QUESTION_SELECTION_MISMATCH", f"Question {question_id} belongs to selection {q_item.get('selection_id')}.",
                 {"question_id": question_id, "selection_id": selection_id})
    if not q:
        fail("E_EMPTY_QUESTION", "Question is empty (use --question-file/--question or --question-id).")
    if not isinstance(answer_obj, dict):
        fail("E_BAD_ANSWER", "Answer must be a JSON object {status, answer, claims, uncertainties}.")
    status = str(answer_obj.get("status", "")).strip()
    if status not in ALLOWED_QA_STATUS:
        fail("E_BAD_STATUS", f"status must be one of {sorted(ALLOWED_QA_STATUS)}.", {"status": status})
    answer_text = str(answer_obj.get("answer", "") or "").strip()
    if not answer_text:
        fail("E_EMPTY_ANSWER", "answer text is empty.")
    claims_raw = answer_obj.get("claims")
    if claims_raw is None:
        claims_raw = []
    if not isinstance(claims_raw, list):
        fail("E_BAD_CLAIMS", "claims must be a list.")
    if status == "answered" and not claims_raw:
        fail("E_CLAIM_WITHOUT_EVIDENCE", "status=answered requires at least one claim with evidence; use partial/insufficient_evidence when there is no support.")
    if status == "insufficient_evidence" and not str(answer_obj.get("uncertainties") or answer_text).strip():
        fail("E_MISSING_LIMIT", "insufficient_evidence answers must explain what is missing.")
    resolved_claims = []
    for i, c in enumerate(claims_raw, 1):
        if not isinstance(c, dict):
            fail("E_BAD_CLAIMS", f"claim {i} must be an object.")
        text = str(c.get("text", "") or "").strip()
        if not text:
            fail("E_CLAIM_TEXT_EMPTY", f"claim {i} has no text.")
        evs = c.get("evidence")
        if not isinstance(evs, list) or not evs:
            fail("E_CLAIM_WITHOUT_EVIDENCE", f"claim {i} has no evidence; every claim must cite a verified anchor.", {"claim": i})
        anchors = []
        for spec in evs:
            if isinstance(spec, str):
                spec = {"selection": spec} if spec.startswith("SEL-") else {"quote": spec}
            anchors.append(resolve_anchor(state, doc_id, spec, selection_id=selection_id))
        n = _count(state, "claim")
        loc = [{"block_ids": a["block_ids"], "page": a["page"], "printed_page": a.get("printed_page"),
                "section": a.get("section", ""), "source_id": a.get("doc_id", doc_id)} for a in anchors]
        resolved_claims.append({
            "claim_id": f"C-{n:03d}", "kind": "qa_answer", "text": text, "source_id": doc_id,
            "evidence": anchors, "location": loc[0], "locations": loc,
        })
    uncertainties = answer_obj.get("uncertainties") or []
    if isinstance(uncertainties, str):
        uncertainties = [uncertainties]
    if status == "insufficient_evidence" and not uncertainties:
        uncertainties = [answer_text]
    if status == "partial" and not uncertainties:
        uncertainties = ["Partial answer: see claims and context limits."]
    qa_n = _count(state, "qa")
    qa_id = f"QA-{qa_n:03d}"
    qa = {
        "qa_id": qa_id,
        "question_id": question_id,
        "selection_id": selection_id,
        "doc_id": doc_id,
        "question": q,
        "answer": answer_text,
        "status": status,
        "status_label": QA_STATUS_LABELS.get(status, status),
        "claims": resolved_claims,
        "uncertainties": uncertainties,
        "created_at": now_iso(),
    }
    state.setdefault("qas", []).append(qa)
    if q_item is not None:
        q_item["status"] = "answered"
        q_item["qa_id"] = qa_id
        q_item["answered_at"] = now_iso()
    _event(state, "qa", {"qa_id": qa_id, "selection_id": selection_id, "status": status,
                         "claims": len(resolved_claims)})
    return qa


def add_annotation(state, note, selection_id=None, block_id=None, quote=None, tags=None, page=None, printed_page=None):
    note = (note or "").strip()
    if not note:
        fail("E_EMPTY_ANNOTATION", "Annotation note is empty.")
    if selection_id:
        sel = next((s for s in state.get("selections", []) if s["selection_id"] == selection_id), None)
        if not sel:
            fail("E_SELECTION_NOT_FOUND", f"Selection {selection_id} does not exist.", {"selection_id": selection_id})
        doc_id = sel["doc_id"]
        anchor = {"block_ids": sel["block_ids"], "page": sel["page"], "printed_page": sel.get("printed_page"),
                  "section": sel.get("section", ""), "quote": sel["quote"], "quote_sha256": sel["quote_sha256"],
                  "anchor_type": "selection", "doc_id": doc_id}
        # re-verify
        doc = _doc(state, doc_id)
        if not find_quote(doc, sel["quote"], block_id=sel["block_ids"][0] if len(sel["block_ids"]) == 1 else None):
            fail("E_ANCHOR_STALE", "Selection quote no longer matches the document.")
    else:
        if not block_id and not quote:
            fail("E_ANCHOR_REQUIRED", "Annotation needs --selection, or --block/--quote.")
        doc_ids = list(state.get("documents", {}).keys())
        if not doc_ids:
            fail("E_DOC_NOT_FOUND", "No documents in workspace.")
        doc_id = doc_ids[0]
        doc = _doc(state, doc_id)
        if block_id:
            b = block_by_id(doc, block_id)
            if not b:
                fail("E_BLOCK_NOT_FOUND", f"Block {block_id} not found.", {"block_id": block_id})
            if not quote:
                quote = b["text"]
        anchor = find_quote(doc, quote, block_id=block_id, page=page, printed_page=printed_page)
        if not anchor:
            fail("E_EVIDENCE_QUOTE_NOT_FOUND", "Annotation quote is not an exact substring of the document.", {"quote": (quote or "")[:200]})
        anchor["anchor_type"] = "quote"
        anchor["doc_id"] = doc_id
    n = _count(state, "annotation")
    aid = f"ANN-{n:03d}"
    ann = {
        "annotation_id": aid,
        "selection_id": selection_id,
        "doc_id": doc_id,
        "page": anchor["page"],
        "printed_page": anchor.get("printed_page"),
        "section": anchor.get("section", ""),
        "block_ids": anchor["block_ids"],
        "quote": anchor["quote"],
        "quote_sha256": anchor["quote_sha256"],
        "note": note,
        "tags": [str(t) for t in (tags or [])],
        "created_at": now_iso(),
    }
    state.setdefault("annotations", []).append(ann)
    _event(state, "annotate", {"annotation_id": aid, "selection_id": selection_id, "page": ann["page"]})
    return ann


def set_position(state, doc_id, page=None, block_id=None):
    doc = _doc(state, doc_id)
    if block_id:
        b = block_by_id(doc, block_id)
        if not b:
            fail("E_BLOCK_NOT_FOUND", f"Block {block_id} not found.", {"block_id": block_id})
        page = b["page"]
    if page is None:
        fail("E_POSITION_REQUIRED", "Provide --page or --block.")
    page = int(page)
    n_pages = len(doc.get("pages", []))
    if page < 1 or page > max(1, n_pages):
        fail("E_PAGE_OUT_OF_RANGE", f"Page {page} is outside 1..{n_pages}.", {"page": page, "pages": n_pages})
    pm = next((p for p in doc.get("pages", []) if p["page"] == page), None)
    pos = {"doc_id": doc_id, "page": page, "printed_page": pm.get("printed_label") if pm else None,
           "block_ids": pm.get("block_ids", []) if pm else [], "updated_at": now_iso()}
    state.setdefault("positions", {})[doc_id] = pos
    _event(state, "position", {"doc_id": doc_id, "page": page})
    return pos


def quote_verified_in_doc(doc, quote):
    if not doc:
        return False
    nq = norm_quote(quote)
    if not nq:
        return False
    blocks = doc.get("blocks", [])
    for b in blocks:
        if nq in norm_quote(b["text"]):
            return True
    for i in range(len(blocks)):
        acc = ""
        for j in range(i, min(i + 8, len(blocks))):
            acc = (acc + " " + norm_quote(blocks[j]["text"])).strip()
            if nq in acc:
                return True
    return False


def verify_state(state):
    problems = []
    docs = state.get("documents", {})
    for s in state.get("selections", []):
        doc = docs.get(s.get("doc_id"))
        if not doc:
            problems.append({"type": "selection_missing_doc", "selection_id": s.get("selection_id")})
        elif not quote_verified_in_doc(doc, s.get("quote", "")):
            problems.append({"type": "selection_quote_unverified", "selection_id": s.get("selection_id")})
    for qa in state.get("qas", []):
        doc = docs.get(qa.get("doc_id"))
        for c in qa.get("claims", []):
            for e in c.get("evidence", []):
                if not quote_verified_in_doc(doc, e.get("quote", "")):
                    problems.append({"type": "qa_evidence_unverified", "qa_id": qa.get("qa_id"), "claim_id": c.get("claim_id")})
    for ann in state.get("annotations", []):
        doc = docs.get(ann.get("doc_id"))
        if not quote_verified_in_doc(doc, ann.get("quote", "")):
            problems.append({"type": "annotation_quote_unverified", "annotation_id": ann.get("annotation_id")})
    return {"ok": not problems, "problems": problems, "documents": len(docs),
            "selections": len(state.get("selections", [])), "qas": len(state.get("qas", [])),
            "annotations": len(state.get("annotations", [])),
            "open_questions": len([q for q in state.get("questions", []) if q.get("status") == "open"])}
