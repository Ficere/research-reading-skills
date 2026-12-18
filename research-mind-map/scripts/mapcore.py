#!/usr/bin/env python3
"""mapcore.py — source indexing, mind-map validation and deterministic rendering.

Stdlib only. Shared by read_case.py, validate_map.py, render_map.py, finalize.py, selfcheck.py.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

# ----------------------------------------------------------------------------- basics
def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def norm_quote(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").replace("\u00a0", " ").replace("\u00ad", "")
    return norm_ws(t)


def quote_in_text(quote: str, text: str) -> bool:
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


def word_count(text):
    return len(re.findall(r"[A-Za-z0-9]+", text or "")) + len(re.findall(r"[\u4e00-\u9fff]", text or ""))


# ----------------------------------------------------------------------------- extraction
def _html_to_text(raw):
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<h([1-6])[^>]*>", lambda m: "\n" + "#" * int(m.group(1)) + " ", raw)
    raw = re.sub(r"(?i)</h[1-6]>", "\n", raw)
    raw = re.sub(r"(?i)<(br|/p|/div|/li|/tr)[^>]*>", "\n", raw)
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

    def ptext(p):
        return "".join(t.text or "" for t in p.iter(f"{ns}t")).strip()

    for p in body.iter(f"{ns}p"):
        txt = ptext(p)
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


def pdf_to_pages(path):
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
    return pages, (engine or "none")


def extract_document(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        text = _docx_to_text(path)
        return {"format": "docx", "pages": [text], "engine": "zip+xml", "no_text_layer": not text.strip()}
    if ext == ".pdf":
        pages, engine = pdf_to_pages(path)
        total = sum(len(norm_ws(p)) for p in pages)
        return {"format": "pdf", "pages": pages or [], "engine": engine, "no_text_layer": total < 20}
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raw = ""
    if ext in (".html", ".htm"):
        raw = _html_to_text(raw)
    if ext == ".json":
        try:
            obj = json.loads(raw)
            lines = []

            def walk(o, key=""):
                if isinstance(o, dict):
                    for k, v in o.items():
                        walk(v, k)
                elif isinstance(o, list):
                    for v in o:
                        walk(v, key)
                elif o is not None:
                    lines.append(f"{key}: {o}" if key else str(o))
            walk(obj)
            if lines:
                raw = "\n".join(lines)
        except ValueError:
            pass
    return {"format": ext.lstrip(".") or "txt", "pages": [raw], "engine": "builtin", "no_text_layer": not raw.strip()}


# ----------------------------------------------------------------------------- block model
HEAD_MD = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
HEAD_NUM = re.compile(r"^(\d+(?:\.\d+)*\.?|Abstract|Introduction|Methods?|Materials and Methods|Results?|Discussion|Conclusions?|Limitations?|References|Acknowledg(?:e)?ments?|Appendix)\s*[:.]?\s+\S.{0,80}$", re.I)
LIST_LINE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")


def _para_blocks(text, section_path):
    """Split a chunk of prose into paragraph blocks; detect heading-like single lines."""
    lines = [ln.rstrip() for ln in (text or "").replace("\r\n", "\n").split("\n")]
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


def parse_source_pages(pages, source, role, prefix, page_numbers=None):
    """Turn extracted page texts into ordered blocks with locators.

    Markdown headings are honored. For plain text / PDF pages, a single-line chunk that looks
    like a numbered or named section heading becomes a heading block.
    """
    blocks = []
    section_path = []
    counter = 0

    def add(kind, body, page, level=0):
        nonlocal counter
        counter += 1
        body = body.strip()
        if not body:
            return
        blocks.append({
            "block_id": f"{prefix}{counter:04d}",
            "kind": kind,
            "level": level,
            "order": counter,
            "source": source,
            "role": role,
            "page": page,
            "section": section_path[-1] if section_path else "",
            "section_path": list(section_path),
            "text": body,
            "text_sha256": sha256_text(body),
            "chars": len(body),
            "words": word_count(body),
        })

    for pi, page_text in enumerate(pages):
        page_no = page_numbers[pi] if page_numbers else (pi + 1)
        if not page_text or not page_text.strip():
            continue
        chunks = _para_blocks(page_text, section_path)
        for lines in chunks:
            raw = "\n".join(lines).strip()
            hm = HEAD_MD.match(lines[0]) if len(lines) == 1 else None
            if hm:
                level = len(hm.group(1))
                title = hm.group(2).strip()
                section_path = section_path[: max(0, level - 1)] + [title]
                add("heading", title, page_no, level=level)
                continue
            if len(lines) == 1 and len(raw) <= 110 and HEAD_NUM.match(raw):
                title = raw.strip()
                section_path = [title]
                add("heading", title, page_no, level=1)
                continue
            if all(LIST_LINE.match(x) for x in lines if x.strip()):
                add("list", raw, page_no)
            elif lines and lines[0].lstrip().startswith("|") and any("|" in x for x in lines):
                add("table", raw, page_no)
            else:
                add("paragraph", raw, page_no)
    return blocks


def build_task_blocks(task_text, prefix="T"):
    return parse_source_pages([task_text], "task.md", "task", prefix)


def build_case_blocks(case, prefix="CASE-"):
    lines = []
    if case.get("task_instruction"):
        lines.append(str(case["task_instruction"]))
    src = case.get("source") or {}
    for k in ("title", "doi", "source_url"):
        if src.get(k):
            lines.append(f"{k}: {src[k]}")
    if case.get("topic_title"):
        lines.append(f"topic_title: {case['topic_title']}")
    blocks = []
    for i, ln in enumerate(lines, 1):
        blocks.append({
            "block_id": f"{prefix}{i:03d}", "kind": "case_field", "level": 0, "order": i,
            "source": "case.json", "role": "case", "page": None, "section": "case.json",
            "section_path": ["case.json"], "text": ln, "text_sha256": sha256_text(ln),
            "chars": len(ln), "words": word_count(ln),
        })
    return blocks


def source_blocks_map(blocks):
    return {b["block_id"]: b for b in blocks}


def locator(block):
    return {"block_id": block["block_id"], "source": block.get("source"), "role": block.get("role"),
            "page": block.get("page"), "section": block.get("section"), "order": block.get("order")}


# ----------------------------------------------------------------------------- validation
ALLOWED_KINDS = {
    "root", "question", "hypothesis", "concept", "topic", "method", "material", "variable",
    "metric", "evidence", "result", "finding", "conclusion", "limitation", "gap", "task",
    "decision", "risk", "deliverable", "milestone", "person", "note",
}
ALLOWED_STATUS = {"fact", "summary", "inference", "gap"}
ALLOWED_RELATIONS = {
    "supports", "depends_on", "contrasts", "causes", "precedes", "part_of", "cites",
    "conflicts", "derived_from", "answers", "addresses", "extends", "limits",
}
REL_COLORS = {
    "supports": "#2f8f46", "depends_on": "#2b6cb0", "contrasts": "#c05621", "causes": "#b83232",
    "precedes": "#6b46c1", "part_of": "#7b8794", "cites": "#64748b", "conflicts": "#a61b29",
    "derived_from": "#0f766e", "answers": "#2563eb", "addresses": "#1d4ed8", "extends": "#4c51bf",
    "limits": "#92400e",
}
KIND_COLORS = {
    "root": "#1f3a5f", "question": "#3b82f6", "hypothesis": "#6366f1", "method": "#0d9488",
    "material": "#14b8a6", "variable": "#0891b2", "metric": "#0e7490", "evidence": "#7c3aed",
    "result": "#9333ea", "finding": "#a855f7", "conclusion": "#c026d3", "limitation": "#b45309",
    "gap": "#d97706", "task": "#2563eb", "decision": "#047857", "risk": "#b91c1c",
    "deliverable": "#4b5563", "milestone": "#6b7280", "person": "#6b7280", "concept": "#475569",
    "topic": "#334155", "note": "#64748b",
}


def required_topics_from(facts):
    """Read required coverage topics from case facts; supports string or object entries."""
    raw = facts.get("required_topics") or facts.get("coverage_topics") or facts.get("must_cover") or []
    out = []
    for item in raw:
        if isinstance(item, str):
            out.append({"topic": item, "keywords": [item]})
        elif isinstance(item, dict):
            topic = str(item.get("topic") or item.get("name") or item.get("id") or "").strip()
            kws = item.get("keywords") or item.get("terms") or []
            if isinstance(kws, str):
                kws = [kws]
            if topic:
                out.append({"topic": topic, "keywords": [str(x) for x in (kws or [topic])]})
        elif isinstance(item, list):
            out.append({"topic": " ".join(map(str, item)), "keywords": [str(x) for x in item]})
    return out


def _text_of_node(n):
    return " ".join(str(x) for x in [n.get("label", ""), n.get("summary", ""), n.get("note", ""), n.get("basis", "")])


def validate_map(map_obj, blocks, facts=None):
    """Validate structure, source-grounding, relations and coverage. Returns {ok, errors, warnings, stats}."""
    facts = facts or {}
    errors, warnings = [], []

    def err(code, detail="", **extra):
        errors.append({"code": code, "severity": "error", "detail": detail, **extra})

    def warn(code, detail="", **extra):
        warnings.append({"code": code, "severity": "warning", "detail": detail, **extra})

    bmap = blocks if isinstance(blocks, dict) else {b["block_id"]: b for b in blocks}
    if not isinstance(map_obj, dict):
        return {"ok": False, "errors": [{"code": "E_MAP_NOT_OBJECT", "severity": "error", "detail": "mindmap.json must be a JSON object"}], "warnings": [], "stats": {}}
    nodes = map_obj.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        err("E_NO_NODES", "nodes must be a non-empty list")
        nodes = []
    nby = {}
    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            err("E_NODE_NOT_OBJECT", f"node index {i} is not an object")
            continue
        nid = str(n.get("id", "")).strip()
        if not nid:
            err("E_NODE_MISSING_ID", f"node index {i} has no id")
            continue
        if nid in nby:
            err("E_DUPLICATE_NODE_ID", f"duplicate node id {nid}")
        nby[nid] = n
        label = str(n.get("label", "")).strip()
        if not label:
            err("E_MISSING_LABEL", f"node {nid} has no label", node_id=nid)
        elif len(label) > 160:
            err("E_LABEL_TOO_LONG", f"node {nid} label length {len(label)} > 160", node_id=nid)
        elif len(label) > 96:
            warn("W_LONG_LABEL", f"node {nid} label is long ({len(label)} chars); consider a shorter label + summary", node_id=nid)
        kind = n.get("kind", "note")
        if kind not in ALLOWED_KINDS:
            err("E_BAD_KIND", f"node {nid} kind '{kind}' not in allowed set", node_id=nid)
        status = n.get("status", "fact")
        if status not in ALLOWED_STATUS:
            err("E_BAD_STATUS", f"node {nid} status '{status}' not in {sorted(ALLOWED_STATUS)}", node_id=nid)
        if status == "inference" and not str(n.get("basis", "")).strip():
            err("E_INFERENCE_WITHOUT_BASIS", f"node {nid} is marked inference but has no basis", node_id=nid)
        if status == "gap" and not str(n.get("note", "")).strip():
            err("E_GAP_WITHOUT_NOTE", f"node {nid} is marked gap but has no note explaining what is not reported", node_id=nid)
        ev = n.get("evidence")
        if ev is None:
            ev = []
        if not isinstance(ev, list):
            err("E_BAD_EVIDENCE_LIST", f"node {nid} evidence must be a list", node_id=nid)
            ev = []
        n["_evidence"] = ev

    root_id = str(map_obj.get("root", "")).strip()
    if not root_id:
        # tolerate: unique parentless node
        roots = [nid for nid, n in nby.items() if not str(n.get("parent", "") or "").strip()]
        if len(roots) == 1:
            root_id = roots[0]
            warn("W_ROOT_INFERRED", f"root field missing; inferred unique parentless node {root_id}")
        else:
            err("E_NO_ROOT", "root field missing and parentless nodes != 1")
    if root_id and root_id not in nby:
        err("E_ROOT_NOT_FOUND", f"root {root_id} is not a node")

    # parent links, cycles, reachability
    children = {nid: [] for nid in nby}
    for nid, n in nby.items():
        parent = str(n.get("parent", "") or "").strip()
        if nid == root_id:
            if parent:
                if parent != nid:
                    err("E_ROOT_HAS_PARENT", f"root {nid} has parent {parent}", node_id=nid)
                else:
                    n["parent"] = ""
            continue
        if not parent:
            err("E_ORPHAN_NODE", f"node {nid} has no parent and is not the root", node_id=nid)
            continue
        if parent not in nby:
            err("E_PARENT_NOT_FOUND", f"node {nid} parent {parent} does not exist", node_id=nid)
            continue
        if parent == nid:
            err("E_PARENT_SELF", f"node {nid} is its own parent", node_id=nid)
            continue
        children[parent].append(nid)

    def walk_down(nid, stack, depth):
        if len(stack) > 12:
            return
        for c in children.get(nid, []):
            if c in stack:
                err("E_PARENT_CYCLE", f"cycle via {c} in {stack + [c]}")
                continue
            yield c, depth + 1
            yield from walk_down(c, stack + [c], depth + 1)

    # independent parent-chain cycle detection (covers components disconnected from the root)
    cycle_reported = set()
    for start in nby:
        chain, cur = [], start
        while cur in nby:
            parent = str(nby[cur].get("parent", "") or "").strip()
            if not parent or parent == cur or parent not in nby:
                break
            if parent in chain or parent == start:
                cyc = chain[chain.index(parent):] + [parent] if parent in chain else [cur, parent]
                key = tuple(sorted(set(cyc)))
                if key not in cycle_reported:
                    cycle_reported.add(key)
                    err("E_PARENT_CYCLE", "cycle via " + " -> ".join(cyc))
                break
            chain.append(cur)
            cur = parent

    reachable, depths = set(), {}
    if root_id in nby:
        reachable.add(root_id)
        depths[root_id] = 0
        for c, d in walk_down(root_id, [root_id], 0):
            reachable.add(c)
            depths[c] = min(depths.get(c, d), d)
    for nid in nby:
        if nid not in reachable and nid != root_id:
            if not any(e.get("code") == "E_PARENT_CYCLE" and nid in str(e.get("detail")) for e in errors):
                err("E_ORPHAN_NODE", f"node {nid} is not reachable from root", node_id=nid)
    for nid, d in depths.items():
        if d > 5:
            warn("W_DEEP_HIERARCHY", f"node {nid} depth {d} > 5; check whether the hierarchy is too deep", node_id=nid)

    # evidence verification for nodes
    ev_total, ev_ok = 0, 0
    for nid, n in nby.items():
        ev = n.get("_evidence", [])
        if nid != root_id and not ev and n.get("status") != "gap":
            err("E_EVIDENCE_REQUIRED", f"node {nid} has no source evidence", node_id=nid)
        if nid == root_id and not ev:
            warn("W_ROOT_NO_EVIDENCE", "root has no source evidence; cite the task/source scope if possible", node_id=nid)
        for j, e in enumerate(ev):
            ev_total += 1
            if not isinstance(e, dict):
                err("E_BAD_EVIDENCE", f"node {nid} evidence[{j}] is not an object", node_id=nid)
                continue
            bid, quote = str(e.get("block_id", "")).strip(), str(e.get("quote", "")).strip()
            if bid not in bmap:
                err("E_EVIDENCE_BLOCK_NOT_FOUND", f"node {nid} evidence block {bid} not found", node_id=nid, block_id=bid)
                continue
            if not quote:
                err("E_EVIDENCE_QUOTE_EMPTY", f"node {nid} evidence quote on {bid} is empty", node_id=nid, block_id=bid)
                continue
            if not quote_in_text(quote, bmap[bid]["text"]):
                err("E_EVIDENCE_QUOTE_NOT_FOUND", f"node {nid} quote is not an exact substring of {bid}: {quote[:100]}", node_id=nid, block_id=bid)
                continue
            ev_ok += 1
            e["_verified"] = True
        # task-only evidence warning
        if ev and all(str(bmap.get(str(e.get("block_id", "")), {}).get("role", "")) in ("task", "case") for e in ev if isinstance(e, dict)):
            if nid != root_id:
                warn("W_TASK_ONLY_EVIDENCE", f"node {nid} is grounded only in task/case text, not scientific material", node_id=nid)

    # relations
    rels = map_obj.get("relations")
    if rels is None:
        rels = []
    if not isinstance(rels, list):
        err("E_BAD_RELATIONS", "relations must be a list")
        rels = []
    seen_rel = set()
    rel_ok = 0
    for i, r in enumerate(rels):
        if not isinstance(r, dict):
            err("E_RELATION_NOT_OBJECT", f"relation index {i} is not an object")
            continue
        rid = str(r.get("id") or f"R{i + 1}")
        r["id"] = rid
        s, t = str(r.get("source", "")).strip(), str(r.get("target", "")).strip()
        typ = str(r.get("type", "")).strip()
        if s not in nby:
            err("E_RELATION_SOURCE_NOT_FOUND", f"relation {rid} source {s} not found", relation_id=rid)
        if t not in nby:
            err("E_RELATION_TARGET_NOT_FOUND", f"relation {rid} target {t} not found", relation_id=rid)
        if s and s == t:
            err("E_RELATION_SELF_LOOP", f"relation {rid} connects {s} to itself", relation_id=rid)
        if typ not in ALLOWED_RELATIONS:
            err("E_BAD_RELATION_TYPE", f"relation {rid} type '{typ}' not allowed", relation_id=rid)
        key = (s, t, typ)
        if key in seen_rel:
            warn("W_DUPLICATE_RELATION", f"relation {rid} duplicates {s}->{t} ({typ})", relation_id=rid)
        seen_rel.add(key)
        ev = r.get("evidence")
        if not isinstance(ev, list) or not ev:
            err("E_RELATION_EVIDENCE_REQUIRED", f"relation {rid} has no source evidence", relation_id=rid)
            ev = []
        r["_evidence"] = ev
        all_ok = True
        for j, e in enumerate(ev):
            ev_total += 1
            if not isinstance(e, dict):
                err("E_BAD_EVIDENCE", f"relation {rid} evidence[{j}] is not an object", relation_id=rid)
                all_ok = False
                continue
            bid, quote = str(e.get("block_id", "")).strip(), str(e.get("quote", "")).strip()
            if bid not in bmap:
                err("E_EVIDENCE_BLOCK_NOT_FOUND", f"relation {rid} evidence block {bid} not found", relation_id=rid, block_id=bid)
                all_ok = False
                continue
            if not quote or not quote_in_text(quote, bmap[bid]["text"]):
                err("E_EVIDENCE_QUOTE_NOT_FOUND", f"relation {rid} quote is not an exact substring of {bid}: {quote[:100]}", relation_id=rid, block_id=bid)
                all_ok = False
                continue
            ev_ok += 1
            e["_verified"] = True
        if all_ok and ev:
            rel_ok += 1

    # duplicate labels / branching
    label_map = {}
    for nid, n in nby.items():
        key = re.sub(r"[\s\-_/]+", "", str(n.get("label", "")).lower())
        if key:
            label_map.setdefault(key, []).append(nid)
    for key, ids in label_map.items():
        if len(ids) > 1:
            warn("W_DUPLICATE_LABEL", f"nodes {ids} share the same label '{key}'; merge or differentiate", node_ids=ids)
    for parent, kids in children.items():
        if len(kids) > 9:
            warn("W_HIGH_BRANCHING", f"node {parent} has {len(kids)} children; consider grouping for readability", node_id=parent)
    inference_ids = [nid for nid, n in nby.items() if n.get("status") == "inference"]
    if nby and len(inference_ids) / len(nby) > 0.4:
        warn("W_TOO_MANY_INFERENCES", f"{len(inference_ids)}/{len(nby)} nodes are inference; make sure fact nodes carry the main claims", node_ids=inference_ids)

    # coverage
    req_topics = required_topics_from(facts)
    coverage = map_obj.get("coverage") if isinstance(map_obj.get("coverage"), list) else []
    cov_report = []
    all_node_text = {nid: (_text_of_node(n) + " " + " ".join(str(e.get("quote", "")) for e in n.get("_evidence", []) if isinstance(e, dict))).lower() for nid, n in nby.items()}
    for req in req_topics:
        topic = req["topic"]
        kws = [str(k).lower() for k in (req.get("keywords") or [topic])]
        entry = None
        for c in coverage:
            if isinstance(c, dict) and (norm_ws(str(c.get("topic", ""))).lower() == norm_ws(topic).lower()
                                        or topic.lower() in str(c.get("topic", "")).lower() or str(c.get("topic", "")).lower() in topic.lower()):
                entry = c
                break
        matching_nodes = [nid for nid, text in all_node_text.items() if any(k in text for k in kws)]
        if entry:
            status = str(entry.get("status", "")).strip().lower()
            nids = [str(x) for x in (entry.get("node_ids") or []) if str(x) in nby]
            if status in ("covered", "partial") and nids:
                cov_report.append({"topic": topic, "status": status, "node_ids": nids, "source": "coverage"})
            elif status in ("covered", "partial") and not nids:
                err("E_COVERAGE_NO_NODES", f"coverage entry '{topic}' is {status} but lists no valid node_ids")
                cov_report.append({"topic": topic, "status": "broken", "node_ids": [], "source": "coverage"})
            else:
                if matching_nodes:
                    warn("W_COVERAGE_UNLISTED", f"required topic '{topic}' is marked {status or 'missing'} but nodes {matching_nodes[:4]} mention it; update coverage")
                    cov_report.append({"topic": topic, "status": "covered_auto", "node_ids": matching_nodes[:4], "source": "auto"})
                else:
                    err("E_REQUIRED_TOPIC_UNCOVERED", f"required topic '{topic}' is not covered (coverage status={status or 'missing'}, no matching node text)")
                    cov_report.append({"topic": topic, "status": "missing", "node_ids": [], "source": "coverage"})
        else:
            if matching_nodes:
                warn("W_COVERAGE_UNLISTED", f"required topic '{topic}' has no coverage entry but nodes {matching_nodes[:4]} mention it; add it to coverage")
                cov_report.append({"topic": topic, "status": "covered_auto", "node_ids": matching_nodes[:4], "source": "auto"})
            else:
                err("E_REQUIRED_TOPIC_UNCOVERED", f"required topic '{topic}' has no coverage entry and no node text mentions it")
                cov_report.append({"topic": topic, "status": "missing", "node_ids": [], "source": "none"})

    # material usage audit (informational)
    cited = {str(e.get("block_id")) for n in nby.values() for e in n.get("_evidence", []) if isinstance(e, dict)}
    cited |= {str(e.get("block_id")) for r in rels if isinstance(r, dict) for e in r.get("_evidence", []) if isinstance(e, dict)}
    heading_blocks = [b for b in bmap.values() if b.get("kind") == "heading" and b.get("role") == "material"]
    unused_headings = [b["block_id"] for b in heading_blocks if b["block_id"] not in cited]
    material_cited = [cid for cid in cited if cid in bmap and bmap[cid].get("role") == "material"]
    if not material_cited and len(bmap) > 0:
        warn("W_NO_MATERIAL_EVIDENCE", "no material block is cited; nodes may be grounded only in task/case text")

    stats = {
        "nodes": len(nby), "relations": len([r for r in rels if isinstance(r, dict)]),
        "max_depth": max(depths.values()) if depths else 0,
        "evidence_total": ev_total, "evidence_verified": ev_ok,
        "inference_nodes": len(inference_ids), "gap_nodes": sum(1 for n in nby.values() if n.get("status") == "gap"),
        "coverage": cov_report, "required_topics": [r["topic"] for r in req_topics],
        "cited_blocks": len(cited), "source_blocks": len(bmap),
        "unused_material_headings": unused_headings[:20],
        "root": root_id, "depth": depths,
    }
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}


# ----------------------------------------------------------------------------- rendering helpers
def _esc(s):
    return html.escape(str(s), quote=True)


def wrap_label(label, max_chars=24):
    label = re.sub(r"\s+", " ", str(label or "")).strip()
    if not label:
        return [""]
    lines, cur, cur_len = [], "", 0.0
    tokens = re.findall(r"[\u4e00-\u9fff]|[^\s\u4e00-\u9fff]+|\s+", label)
    for tok in tokens:
        if tok.isspace():
            if cur and not cur.endswith(" "):
                cur += " "
                cur_len += 0.4
            continue
        tlen = 2.0 if re.match(r"[\u4e00-\u9fff]", tok) else len(tok) * 0.58
        if cur.strip() and cur_len + tlen > max_chars:
            lines.append(cur.rstrip())
            cur, cur_len = "", 0.0
        cur += tok
        cur_len += tlen
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [""]


def node_box(n):
    lines = wrap_label(n.get("label", ""))
    maxw = max((sum(2.0 if re.match(r"[\u4e00-\u9fff]", ch) else 0.58 for ch in ln) for ln in lines), default=4)
    w = int(max(132, min(290, maxw * 14 + 30)))
    h = 24 + len(lines) * 19 + 12
    return {"lines": lines, "w": w, "h": h}


def _svg_node_path(x, y, w, h):
    r = 8
    return f"M{x+r},{y} H{x+w-r} Q{x+w},{y} {x+w},{y+r} V{y+h-r} Q{x+w},{y+h} {x+w-r},{y+h} H{x+r} Q{x},{y+h} {x},{y+h-r} V{y+r} Q{x},{y} {x+r},{y} Z"


def layout_map(map_obj, nby):
    """Right-oriented tidy tree layout with deterministic order."""
    root_id = map_obj.get("root")
    children = {nid: [] for nid in nby}
    for nid in nby:
        parent = str(nby[nid].get("parent", "") or "").strip()
        if parent and parent in nby and nid != root_id:
            children[parent].append(nid)
    order = {nid: i for i, nid in enumerate(nby)}

    leaf_idx = {}
    sub_leaf = {}

    def assign(nid, depth, seen):
        kids = [c for c in children.get(nid, []) if c not in seen]
        if not kids:
            leaf_idx[nid] = len(leaf_idx)
            sub_leaf[nid] = 1
        else:
            total = 0
            for c in kids:
                assign(c, depth + 1, seen | {nid})
                total += sub_leaf.get(c, 1)
            sub_leaf[nid] = total or 1
        return sub_leaf[nid]

    if root_id in nby:
        assign(root_id, 0, set())
    # disconnected nodes (should not happen after validation): place as extra leaves
    for nid in nby:
        if nid not in leaf_idx and nid not in sub_leaf:
            leaf_idx[nid] = len(leaf_idx)
            sub_leaf[nid] = 1

    depth = {}

    def mark(nid, d, seen):
        depth[nid] = min(depth.get(nid, d), d)
        for c in children.get(nid, []):
            if c not in seen:
                mark(c, d + 1, seen | {nid})

    if root_id in nby:
        mark(root_id, 0, set())
    for nid in nby:
        depth.setdefault(nid, 1 if nid != root_id else 0)

    boxes = {nid: node_box(n) for nid, n in nby.items()}
    col_w = {}
    for nid, d in depth.items():
        col_w[d] = max(col_w.get(d, 0), boxes[nid]["w"])
    x0, gap = 44, 56
    xcol = {}
    x = x0
    for d in sorted(col_w):
        xcol[d] = x
        x += col_w[d] + gap
    width = max(x + 40, 860)
    row_h = 62
    y0 = 104
    leaf_count = max(1, len(leaf_idx))
    height = max(y0 + leaf_count * row_h + 150, 560)
    yc = {}

    def place(nid, seen):
        kids = [c for c in children.get(nid, []) if c not in seen]
        if not kids:
            yc[nid] = y0 + leaf_idx.get(nid, 0) * row_h
        else:
            ys = []
            for c in kids:
                place(c, seen | {nid})
                ys.append(yc[c])
            yc[nid] = (min(ys) + max(ys)) / 2
        return yc[nid]

    if root_id in nby:
        place(root_id, set())
    for nid in nby:
        if nid not in yc:
            yc[nid] = y0 + leaf_idx.get(nid, 0) * row_h

    pos = {}
    for nid in nby:
        b = boxes[nid]
        d = depth[nid]
        pos[nid] = {"x": xcol.get(d, x0), "y": yc[nid] - b["h"] / 2, "w": b["w"], "h": b["h"],
                    "cx": xcol.get(d, x0) + b["w"] / 2, "cy": yc[nid], "depth": d}
    return {"pos": pos, "boxes": boxes, "children": children, "depth": depth, "width": width,
            "height": height, "root": root_id, "order": order, "leaf_count": leaf_count}


def render_svg(map_obj, blocks, val=None, layout=None):
    nodes = map_obj.get("nodes") or []
    nby = {str(n.get("id")): n for n in nodes if isinstance(n, dict) and n.get("id")}
    lay = layout or layout_map(map_obj, nby)
    pos, boxes = lay["pos"], lay["boxes"]
    W, H = lay["width"], lay["height"]
    title = str(map_obj.get("title") or map_obj.get("case_id") or "Research mind map")
    out = []
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{_esc(title)}" font-family="system-ui, -apple-system, \'Segoe UI\', \'Noto Sans CJK SC\', \'PingFang SC\', sans-serif">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')
    # markers
    out.append('<defs>')
    for typ, color in REL_COLORS.items():
        out.append(f'<marker id="arrow-{typ}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>')
    out.append('</defs>')
    out.append(f'<text x="{44}" y="42" font-size="22" font-weight="700" fill="#14213d">{_esc(title)}</text>')
    subtitle = f"{map_obj.get('case_id', '')} · purpose: {map_obj.get('purpose', 'not specified')} · source scope: {map_obj.get('source_scope', 'supplied materials')}"
    out.append(f'<text x="{44}" y="66" font-size="12.5" fill="#5b6570">{_esc(subtitle)}</text>')

    # hierarchy edges first
    out.append('<g id="hierarchy-edges" fill="none" stroke="#a7b3c2" stroke-width="1.6">')
    for nid, n in nby.items():
        parent = str(n.get("parent", "") or "").strip()
        if not parent or parent not in pos or nid == lay["root"]:
            continue
        p, c = pos[parent], pos[nid]
        x1, y1 = p["x"] + p["w"], p["cy"]
        x2, y2 = c["x"], c["cy"]
        dx = max(28, (x2 - x1) * 0.45)
        out.append(f'<path d="M{x1:.1f},{y1:.1f} C{x1 + dx:.1f},{y1:.1f} {x2 - dx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"/>')
    out.append('</g>')

    # cross relations
    rels = [r for r in (map_obj.get("relations") or []) if isinstance(r, dict)]
    out.append('<g id="relation-edges" fill="none" stroke-width="1.7">')
    label_parts = []
    for i, r in enumerate(rels):
        s, t = str(r.get("source", "")), str(r.get("target", ""))
        if s not in pos or t not in pos:
            continue
        typ = str(r.get("type", "depends_on"))
        color = REL_COLORS.get(typ, "#64748b")
        a, b = pos[s], pos[t]
        dx = b["x"] - a["x"]
        if abs(dx) < 1:
            x1, y1 = a["cx"], a["y"] + a["h"]
            x2, y2 = b["cx"], b["y"]
            off = 30 + (i % 3) * 16
            d = f"M{x1:.1f},{y1:.1f} C{x1 + off:.1f},{y1 + 34:.1f} {x2 + off:.1f},{y2 - 34:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = (x1 + x2) / 2 + off * 0.55, (y1 + y2) / 2
        elif dx > 0:
            x1, y1 = a["x"] + a["w"], a["cy"]
            x2, y2 = b["x"], b["cy"]
            d = f"M{x1:.1f},{y1:.1f} C{x1 + 46:.1f},{y1:.1f} {x2 - 46:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 7
        else:
            x1, y1 = a["x"], a["cy"]
            x2, y2 = b["x"] + b["w"], b["cy"]
            d = f"M{x1:.1f},{y1:.1f} C{x1 - 46:.1f},{y1:.1f} {x2 + 46:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 7
        out.append(f'<path d="{d}" stroke="{color}" stroke-dasharray="6 4" marker-end="url(#arrow-{typ})" data-relation="{_esc(r.get("id", ""))}" data-source="{_esc(s)}" data-target="{_esc(t)}" data-type="{_esc(typ)}"/>')
        label = str(r.get("label") or typ).strip().replace("_", " ")
        label_parts.append((lx, ly, label, color))
    out.append('</g>')
    for lx, ly, label, color in label_parts:
        tw = max(34, len(label) * 6.4 + 12)
        out.append(f'<g class="rel-label"><rect x="{lx - tw / 2:.1f}" y="{ly - 9:.1f}" width="{tw:.1f}" height="17" rx="4" fill="#ffffff" stroke="{color}" stroke-opacity="0.55"/><text x="{lx:.1f}" y="{ly + 3.5:.1f}" text-anchor="middle" font-size="10.5" fill="{color}">{_esc(label)}</text></g>')

    # nodes
    out.append('<g id="nodes">')
    for nid, n in nby.items():
        p = pos[nid]
        b = boxes[nid]
        kind = n.get("kind", "note")
        status = n.get("status", "fact")
        fill = KIND_COLORS.get(kind, "#64748b")
        # pastel fill from kind color
        stroke = fill
        dash = ' stroke-dasharray="5 3"' if status == "inference" else (' stroke-dasharray="2 3"' if status == "gap" else "")
        ev_count = len([e for e in n.get("_evidence", []) if isinstance(e, dict)])
        out.append(f'<g class="node" data-node-id="{_esc(nid)}" data-kind="{_esc(kind)}" data-status="{_esc(status)}">')
        out.append(f'<path d="{_svg_node_path(p["x"], p["y"], p["w"], p["h"])}" fill="{fill}" fill-opacity="0.10" stroke="{stroke}" stroke-width="1.7"{dash}/>')
        text_y = p["y"] + 22
        for k, ln in enumerate(b["lines"]):
            weight = "700" if nid == lay["root"] else "600"
            out.append(f'<text x="{p["x"] + p["w"] / 2:.1f}" y="{text_y + k * 19:.1f}" text-anchor="middle" font-size="14" font-weight="{weight}" fill="#14213d">{_esc(ln)}</text>')
        badge = f"{kind} · {status}"
        if ev_count:
            badge += f" · E{ev_count}"
        out.append(f'<text x="{p["x"] + 10:.1f}" y="{p["y"] + p["h"] - 6:.1f}" font-size="9.5" fill="#5b6570">{_esc(badge)}</text>')
        out.append('</g>')
    out.append('</g>')

    # legend
    ly = H - 106
    out.append(f'<g id="legend" font-size="11" fill="#475569">')
    kinds_present = sorted({n.get("kind", "note") for n in nby.values()})
    x = 44
    out.append(f'<text x="{x}" y="{ly}" font-weight="700" fill="#334155">Node kind</text>')
    x += 66
    for kind in kinds_present:
        color = KIND_COLORS.get(kind, "#64748b")
        out.append(f'<rect x="{x}" y="{ly - 10}" width="11" height="11" rx="3" fill="{color}" fill-opacity="0.18" stroke="{color}"/>')
        out.append(f'<text x="{x + 16}" y="{ly}">{_esc(kind)}</text>')
        x += 24 + len(kind) * 6.6
    out.append(f'<text x="44" y="{ly + 24}" fill="#64748b">Status: solid = fact/summary · dashed = inference (basis required) · dotted = gap (not reported). Badge E# = verified source quotes. Relationships: dashed coloured arrows, label = relation type; every relation carries source evidence.</text>')
    rel_types = sorted({str(r.get("type", "")) for r in rels if isinstance(r, dict)})
    x = 44
    if rel_types:
        out.append(f'<text x="{x}" y="{ly + 46}" font-weight="700" fill="#334155">Relations</text>')
        x += 70
        for typ in rel_types:
            color = REL_COLORS.get(typ, "#64748b")
            out.append(f'<path d="M{x},{ly + 42} H{x + 26}" stroke="{color}" stroke-width="1.8" stroke-dasharray="6 4" marker-end="url(#arrow-{typ})"/>')
            out.append(f'<text x="{x + 34}" y="{ly + 46}">{_esc(typ)}</text>')
            x += 46 + len(typ) * 6.4
    stats = f"{len(nby)} nodes · {len(rels)} relations · depth {max(lay['depth'].values()) if lay['depth'] else 0} · source blocks {len(blocks)}"
    out.append(f'<text x="{W - 44}" y="{H - 16}" text-anchor="end" font-size="11" fill="#7b8794">{_esc(stats)}</text>')
    out.append('</g>')
    out.append('</svg>')
    return "\n".join(out) + "\n"


def _node_sort_key(nby, lay):
    return lambda nid: lay["order"].get(nid, 0)


def render_html(map_obj, svg, blocks, val=None):
    nodes = [n for n in (map_obj.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    nby = {str(n["id"]): n for n in nodes}
    lay = layout_map(map_obj, nby)
    root = lay["root"]
    children = lay["children"]
    bmap = blocks if isinstance(blocks, dict) else {b["block_id"]: b for b in blocks}

    def li(nid):
        n = nby[nid]
        kind, status = n.get("kind", "note"), n.get("status", "fact")
        evs = []
        for e in n.get("_evidence", []):
            if isinstance(e, dict) and e.get("block_id") in bmap:
                blk = bmap[e["block_id"]]
                evs.append(f'<li><code>{_esc(e["block_id"])}</code> · {_esc(blk.get("source", ""))}'
                           f'{(" p." + str(blk.get("page"))) if blk.get("page") else ""}'
                           f'{(" §" + _esc(blk.get("section", ""))) if blk.get("section") else ""} — “{_esc(e.get("quote", ""))}”</li>')
        summary = f'<div class="summary">{_esc(n.get("summary"))}</div>' if n.get("summary") else ""
        basis = f'<div class="basis">Basis (inference): {_esc(n.get("basis"))}</div>' if n.get("basis") else ""
        note = f'<div class="basis">Gap note: {_esc(n.get("note"))}</div>' if n.get("note") else ""
        kids = "".join(li(c) for c in children.get(nid, []))
        return (f'<li class="node k-{_esc(kind)} s-{_esc(status)}"><div class="row"><span class="label">{_esc(n.get("label", ""))}</span>'
                f'<span class="badge">{_esc(kind)} · {_esc(status)}</span></div>{summary}{basis}{note}'
                f'{"<ul class=ev>" + "".join(evs) + "</ul>" if evs else ""}{"<ul class=children>" + kids + "</ul>" if kids else ""}</li>')

    outline = li(root) if root in nby else ""
    rel_rows = []
    for r in map_obj.get("relations") or []:
        if not isinstance(r, dict):
            continue
        s, t = str(r.get("source", "")), str(r.get("target", ""))
        slabel = nby.get(s, {}).get("label", s)
        tlabel = nby.get(t, {}).get("label", t)
        ev = "<br/>".join(f'<code>{_esc(e.get("block_id", ""))}</code> — “{_esc(e.get("quote", ""))}”' for e in r.get("_evidence", []) if isinstance(e, dict))
        rel_rows.append(f'<tr><td><span class="rel" style="color:{REL_COLORS.get(str(r.get("type")), "#64748b")}">{_esc(r.get("type", ""))}</span></td>'
                        f'<td>{_esc(slabel)}</td><td>{_esc(tlabel)}</td><td>{_esc(r.get("label", "") or "")}</td><td class="evcell">{ev}</td></tr>')
    stats = (val or {}).get("stats", {})
    cov_rows = "".join(f'<tr><td>{_esc(c.get("topic", ""))}</td><td>{_esc(c.get("status", ""))}</td><td>{_esc(", ".join(map(str, c.get("node_ids", []))))}</td></tr>'
                       for c in stats.get("coverage", []))
    unc = "".join(f"<li>{_esc(u)}</li>" for u in (map_obj.get("uncertainties") or []))
    oq = "".join(f"<li>{_esc(u)}</li>" for u in (map_obj.get("open_questions") or []))
    title = str(map_obj.get("title") or map_obj.get("case_id") or "Research mind map")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_esc(title)} — research mind map</title>
<style>
:root{{--ink:#14213d;--muted:#5b6570;--line:#dbe2ea;--bg:#f5f7fa}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI","Noto Sans CJK SC","PingFang SC",sans-serif}}
header{{padding:22px 4vw 14px;background:#fff;border-bottom:1px solid var(--line)}} header h1{{margin:0 0 4px;font-size:22px}} .meta{{font-size:12.5px;color:var(--muted)}}
.wrap{{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(320px,1fr);gap:18px;max-width:1500px;margin:0 auto;padding:18px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:10px;overflow:auto}} .svg-wrap{{padding:10px;min-width:860px}} svg{{max-width:100%;height:auto;display:block}}
.side{{display:flex;flex-direction:column;gap:16px}} .side .card{{padding:14px 18px}} h2{{font-size:14px;letter-spacing:.02em;margin:0 0 10px;color:var(--ink)}}
ul{{margin:0;padding-left:18px}} li{{margin:4px 0}} .row{{display:flex;gap:8px;align-items:baseline;justify-content:space-between}} .label{{font-weight:600}}
.badge{{font-size:10.5px;color:#475569;background:#eef2f7;border-radius:999px;padding:1px 7px;white-space:nowrap}} .summary{{font-size:12.5px;color:var(--muted);margin:3px 0}}
.basis{{font-size:12px;color:#7a4b00;margin:3px 0}} ul.ev{{font-size:11.5px;color:#475569;margin:4px 0 6px}} ul.children{{margin-top:6px;border-left:1px dashed #cbd5e1;padding-left:12px}}
table{{width:100%;border-collapse:collapse;font-size:12px}} td,th{{border-top:1px solid var(--line);padding:6px 8px;vertical-align:top;text-align:left}} th{{border-top:0;color:var(--muted);font-weight:600}}
.evcell{{max-width:260px;color:#475569;font-size:11px}} .rel{{font-weight:700}} .note{{font-size:12px;color:var(--muted)}}
@media (max-width:1050px){{.wrap{{grid-template-columns:1fr}}}} @media print{{body{{background:#fff}} .wrap{{display:block}} .side{{margin-top:14px}}}}
</style></head><body>
<header><h1>{_esc(title)}</h1><div class="meta">case_id: {_esc(map_obj.get("case_id", ""))} · purpose: {_esc(map_obj.get("purpose", "not specified"))} · source scope: {_esc(map_obj.get("source_scope", "supplied materials"))} · nodes: {stats.get("nodes", 0)} · relations: {stats.get("relations", 0)} · evidence verified: {stats.get("evidence_verified", 0)}/{stats.get("evidence_total", 0)}</div></header>
<div class="wrap"><section class="card svg-wrap">{svg}</section>
<aside class="side">
<section class="card"><h2>Outline with evidence</h2><ul class="tree">{outline}</ul></section>
<section class="card"><h2>Cross-relations</h2><table><thead><tr><th>type</th><th>source</th><th>target</th><th>label</th><th>evidence</th></tr></thead><tbody>{"".join(rel_rows) or '<tr><td colspan=5 class=note>No cross-relations.</td></tr>'}</tbody></table></section>
<section class="card"><h2>Coverage</h2><table><thead><tr><th>required topic</th><th>status</th><th>nodes</th></tr></thead><tbody>{cov_rows or '<tr><td colspan=3 class=note>No required-topic checklist supplied with this case.</td></tr>'}</tbody></table></section>
<section class="card"><h2>Open questions & uncertainties</h2><ul>{oq}{unc}{'<li>None recorded.</li>' if not (oq or unc) else ''}</ul></section>
</aside></div></body></html>
"""


def render_markdown(map_obj, blocks, val=None):
    nodes = [n for n in (map_obj.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    nby = {str(n["id"]): n for n in nodes}
    lay = layout_map(map_obj, nby)
    bmap = blocks if isinstance(blocks, dict) else {b["block_id"]: b for b in blocks}
    out = [f"# {map_obj.get('title') or map_obj.get('case_id') or 'Research mind map'}", ""]
    out.append(f"- case_id: `{map_obj.get('case_id', '')}`")
    out.append(f"- purpose: {map_obj.get('purpose', 'not specified')}")
    out.append(f"- source scope: {map_obj.get('source_scope', 'supplied materials')}")
    out.append(f"- version: {map_obj.get('version', 'v1')}")
    out.append("")
    out.append("> Editable outline: node hierarchy = Markdown indentation; `[kind · status]` tag; `E:` = verified evidence locators; cross-relations listed separately. Inference nodes state their basis; gap nodes state what is not reported.")
    out.append("")

    def emit(nid, depth):
        n = nby[nid]
        indent = "  " * depth
        out.append(f"{indent}- **{n.get('label', '')}** `[{n.get('kind', 'note')} · {n.get('status', 'fact')}]`")
        if n.get("summary"):
            out.append(f"{indent}  - summary: {n['summary']}")
        if n.get("basis"):
            out.append(f"{indent}  - basis (inference): {n['basis']}")
        if n.get("note"):
            out.append(f"{indent}  - gap note: {n['note']}")
        for e in n.get("_evidence", []):
            if not isinstance(e, dict):
                continue
            blk = bmap.get(str(e.get("block_id", "")), {})
            loc = f"`{e.get('block_id')}`"
            if blk.get("source"):
                loc += f" {blk.get('source')}"
            if blk.get("page"):
                loc += f" p.{blk.get('page')}"
            if blk.get("section"):
                loc += f" §{blk.get('section')}"
            out.append(f"{indent}  - E: {loc} — \"{e.get('quote', '')}\"")
        for c in lay["children"].get(nid, []):
            emit(c, depth + 1)

    if lay["root"] in nby:
        emit(lay["root"], 0)
    else:
        for nid in nby:
            out.append(f"- **{nby[nid].get('label', '')}** (root missing)")
    out.append("")
    out.append("## Cross-relations")
    out.append("")
    for r in map_obj.get("relations") or []:
        if not isinstance(r, dict):
            continue
        s = nby.get(str(r.get("source", "")), {}).get("label", r.get("source"))
        t = nby.get(str(r.get("target", "")), {}).get("label", r.get("target"))
        out.append(f"- **{r.get('type', '')}** — {s} → {t}" + (f" ({r.get('label')})" if r.get("label") else ""))
        for e in r.get("_evidence", []):
            if isinstance(e, dict):
                blk = bmap.get(str(e.get("block_id", "")), {})
                out.append(f"  - E: `{e.get('block_id')}` {blk.get('source', '')}{(' p.' + str(blk.get('page'))) if blk.get('page') else ''} — \"{e.get('quote', '')}\"")
    out.append("")
    stats = (val or {}).get("stats", {})
    if stats.get("coverage"):
        out.append("## Coverage")
        out.append("")
        out.append("| required topic | status | nodes |")
        out.append("|---|---|---|")
        for c in stats["coverage"]:
            out.append(f"| {c.get('topic', '')} | {c.get('status', '')} | {', '.join(map(str, c.get('node_ids', [])))} |")
        out.append("")
    if map_obj.get("open_questions") or map_obj.get("uncertainties"):
        out.append("## Open questions & uncertainties")
        out.append("")
        for x in map_obj.get("open_questions") or []:
            out.append(f"- [ ] {x}")
        for x in map_obj.get("uncertainties") or []:
            out.append(f"- [uncertain] {x}")
        out.append("")
    return "\n".join(out) + "\n"


def render_mermaid(map_obj):
    nodes = [n for n in (map_obj.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    nby = {str(n["id"]): n for n in nodes}
    ids = {nid: "n" + re.sub(r"[^A-Za-z0-9_]", "_", nid) for nid in nby}
    out = ["flowchart LR", "%% Editable Mermaid view. Hierarchy uses parent links; dashed labelled arrows are cross-relations."]
    for nid, n in nby.items():
        label = str(n.get("label", "")).replace('"', "'").replace("\n", " ")
        kind = n.get("kind", "note")
        out.append(f'  {ids[nid]}["{label}<br/><small>{kind} · {n.get("status", "fact")}</small>"]')
    for nid, n in nby.items():
        parent = str(n.get("parent", "") or "").strip()
        if parent in ids and nid != map_obj.get("root"):
            out.append(f"  {ids[parent]} --> {ids[nid]}")
    for r in map_obj.get("relations") or []:
        if not isinstance(r, dict):
            continue
        s, t = str(r.get("source", "")), str(r.get("target", ""))
        if s in ids and t in ids:
            typ = str(r.get("type", "depends_on"))
            out.append(f'  {ids[s]} -. "{typ}" .-> {ids[t]}')
    out.append("  classDef inference stroke-dasharray: 5 3;")
    return "\n".join(out) + "\n"


def render_opml(map_obj):
    nodes = [n for n in (map_obj.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    nby = {str(n["id"]): n for n in nodes}
    lay = layout_map(map_obj, nby)

    def attr(s):
        return html.escape(str(s), quote=True)

    def outline(nid, indent):
        n = nby[nid]
        ev = "; ".join(f"{e.get('block_id')}: {e.get('quote', '')[:120]}" for e in n.get("_evidence", []) if isinstance(e, dict))
        attrs = f'text="{attr(n.get("label", ""))}" _id="{attr(nid)}" _kind="{attr(n.get("kind", "note"))}" _status="{attr(n.get("status", "fact"))}" _evidence="{attr(ev)}"'
        if n.get("summary"):
            attrs += f' _summary="{attr(n.get("summary"))}"'
        kids = lay["children"].get(nid, [])
        if not kids:
            return [f"{indent}<outline {attrs}/>"]
        lines = [f"{indent}<outline {attrs}>"]
        for c in kids:
            lines.extend(outline(c, indent + "  "))
        lines.append(f"{indent}</outline>")
        return lines

    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<opml version="2.0">', "  <head>", f"    <title>{html.escape(str(map_obj.get('title') or 'Research mind map'))}</title>", "  </head>", "  <body>"]
    if lay["root"] in nby:
        lines.extend(outline(lay["root"], "    "))
    rels = map_obj.get("relations") or []
    if rels:
        lines.append('    <outline text="Cross-relations (type: source -&gt; target)" _kind="relations">')
        for r in rels:
            if isinstance(r, dict):
                s = nby.get(str(r.get("source", "")), {}).get("label", r.get("source"))
                t = nby.get(str(r.get("target", "")), {}).get("label", r.get("target"))
                lines.append(f'      <outline text="{attr(str(r.get("type", "")) + ": " + str(s) + " -> " + str(t))}" _type="{attr(r.get("type", ""))}" _source="{attr(str(r.get("source", "")))}" _target="{attr(str(r.get("target", "")))}"/>')
        lines.append("    </outline>")
    lines += ["  </body>", "</opml>"]
    return "\n".join(lines) + "\n"


def build_evidence_map(map_obj, blocks, val):
    bmap = blocks if isinstance(blocks, dict) else {b["block_id"]: b for b in blocks}
    nodes = [n for n in (map_obj.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    out_nodes = []
    for n in nodes:
        evs = []
        for e in n.get("_evidence", []):
            if not isinstance(e, dict):
                continue
            blk = bmap.get(str(e.get("block_id", "")), {})
            evs.append({
                "block_id": e.get("block_id"), "quote": e.get("quote", ""),
                "kind": e.get("kind") or n.get("status", "fact"),
                "verified": bool(e.get("block_id") in bmap and quote_in_text(str(e.get("quote", "")), bmap[e["block_id"]]["text"])),
                "locator": locator(blk) if blk else None,
                "source_sha256": blk.get("text_sha256") if blk else None,
            })
        out_nodes.append({
            "node_id": n["id"], "label": n.get("label", ""), "kind": n.get("kind", "note"),
            "status": n.get("status", "fact"), "parent": n.get("parent", ""),
            "summary": n.get("summary", ""), "basis": n.get("basis", ""), "note": n.get("note", ""),
            "evidence": evs,
            "evidence_ok": (bool(evs) and all(x["verified"] for x in evs)) if n.get("status") != "gap" else (all(x["verified"] for x in evs) if evs else True),
        })
    out_rels = []
    for r in map_obj.get("relations") or []:
        if not isinstance(r, dict):
            continue
        evs = []
        for e in r.get("_evidence", []):
            if not isinstance(e, dict):
                continue
            blk = bmap.get(str(e.get("block_id", "")), {})
            evs.append({
                "block_id": e.get("block_id"), "quote": e.get("quote", ""), "kind": e.get("kind") or "fact",
                "verified": bool(e.get("block_id") in bmap and quote_in_text(str(e.get("quote", "")), bmap[e["block_id"]]["text"])),
                "locator": locator(blk) if blk else None,
                "source_sha256": blk.get("text_sha256") if blk else None,
            })
        out_rels.append({
            "relation_id": r.get("id"), "source": r.get("source"), "target": r.get("target"),
            "type": r.get("type"), "label": r.get("label", ""), "confidence": r.get("confidence", ""),
            "evidence": evs, "evidence_ok": bool(evs) and all(x["verified"] for x in evs),
        })
    stats = val.get("stats", {})
    return {
        "case_id": map_obj.get("case_id", ""),
        "map_version": map_obj.get("version", "v1"),
        "policy": "Every node (except gap nodes with an explicit note) and every cross-relation cites at least one exact quotation from supplied source blocks. Inference nodes additionally state their basis. No external facts are added.",
        "all_evidence_verified": bool(stats.get("evidence_total", 0) == stats.get("evidence_verified", 0)),
        "evidence_total": stats.get("evidence_total", 0),
        "evidence_verified": stats.get("evidence_verified", 0),
        "nodes": out_nodes,
        "relations": out_rels,
    }


def build_audit_report(map_obj, val, blocks):
    stats = val.get("stats", {})
    lines = [f"# Mind-map audit report — {map_obj.get('case_id', '')}", ""]
    lines.append(f"- nodes: {stats.get('nodes', 0)} · relations: {stats.get('relations', 0)} · depth: {stats.get('max_depth', 0)}")
    lines.append(f"- evidence: {stats.get('evidence_verified', 0)}/{stats.get('evidence_total', 0)} verified exact quotes")
    lines.append(f"- inference nodes: {stats.get('inference_nodes', 0)} · gap nodes: {stats.get('gap_nodes', 0)}")
    lines.append(f"- source blocks available: {stats.get('source_blocks', 0)} · blocks cited: {stats.get('cited_blocks', 0)}")
    lines.append(f"- validation: {'PASS' if val.get('ok') else 'FAIL'}")
    lines.append("")
    lines.append("## Errors")
    if val.get("errors"):
        for e in val["errors"]:
            lines.append(f"- `{e.get('code')}` {e.get('detail', '')}")
    else:
        lines.append("- None. Every quote matched its source block; graph structure and required coverage passed.")
    lines.append("")
    lines.append("## Warnings / quality suggestions")
    if val.get("warnings"):
        for w in val["warnings"]:
            lines.append(f"- `{w.get('code')}` {w.get('detail', '')}")
    else:
        lines.append("- None.")
    lines.append("")
    cov = stats.get("coverage") or []
    if cov:
        lines.append("## Required-topic coverage")
        lines.append("")
        lines.append("| topic | status | nodes | source |")
        lines.append("|---|---|---|---|")
        for c in cov:
            lines.append(f"| {c.get('topic', '')} | {c.get('status', '')} | {', '.join(map(str, c.get('node_ids', [])))} | {c.get('source', '')} |")
        lines.append("")
    if stats.get("unused_material_headings"):
        lines.append(f"- Section headings not directly cited (check for missing coverage): {', '.join(stats['unused_material_headings'])}")
        lines.append("")
    lines.append("## Reading notes")
    lines.append("- Validation is structural and evidence-based; it does not replace domain judgement. Confirm each relation direction and the scope of each claim against the cited block before sharing the map.")
    lines.append("- Inference nodes are allowed only with an explicit basis; gaps must say what is not reported rather than asserting a negative finding.")
    lines.append("")
    return "\n".join(lines) + "\n"
