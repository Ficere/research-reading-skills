#!/usr/bin/env python3
"""Inventory + extract a research file library into block-anchored text.

Reads  : <work>/input_manifest.json, <work>/case_notes.json, files under <input>
Writes : <work>/library/documents.json  (one record per file: hash, metadata, status, errors)
         <work>/library/blocks.jsonl     (one block per line: doc_id, page, section, kind, text)
         <work>/operations.jsonl         (append-only operation log)

Supported formats: PDF, DOCX, XLSX, PPTX, TXT/MD/RST, CSV/TSV, JSON/JSONL, HTML/XML, YAML.
PDF uses PyMuPDF/pypdf if available, otherwise the bundled pdflite fallback. If the runtime has
pdf-text-tool / ocr-tool and builtin extraction fails (scanned/encrypted/weird PDF), save the
extracted text under <work>/sidecars/<sha256>.json ({"pages":[{"page":1,"text":"..."}]}) and re-run.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import stat
import sys
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, read_json, read_jsonl, read_text, sha256_file, truncate, utcnow, write_json, write_jsonl)  # noqa: E402
import pdflite  # noqa: E402

HEADING_PATTERNS = [
    r"^(?:abstract|summary|introduction|background|related work|materials? and methods?|methods?|methodology|"
    r"experimental(?: section)?|results?|discussion|conclusions?|references|bibliography|acknowledg(?:e)?ments?|"
    r"appendix|supplementary (?:information|materials?)|supporting information|data availability|author contributions)\s*:?$",
    r"^摘要\s*:?$|^引言\s*:?$|^背景\s*:?$|^材料与方法\s*:?$|^方法\s*:?$|^结果\s*:?$|^讨论\s*:?$|^结论\s*:?$|^参考文献\s*:?$|^附录\s*:?$|^致谢\s*:?$",
    r"^(?:chapter|section|part)\s+[0-9IVXivx]+(?:\s*[:.\-]?\s*.*)?$",
    r"^第\s*[0-9一二三四五六七八九十]+\s*[章节部分](?:\s*.*)?$",
    r"^[0-9]+(?:\.[0-9]+){0,3}\.?\s+[A-Z\u4e00-\u9fff][^.!?。！？]{0,80}$",
    r"^[A-Z][A-Z0-9 ,&/\-]{3,70}$",
]


def is_heading(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    if not t or len(t) > 130:
        return False
    if t.endswith((".", "。", "!", "！", "?", "？")) and not re.match(r"^[0-9]+(?:\.[0-9]+)+", t):
        return False
    for p in HEADING_PATTERNS:
        if re.match(p, t, re.I):
            return True
    return False


def heading_level(text):
    t = text.strip()
    m = re.match(r"^([0-9]+(?:\.[0-9]+)*)", t)
    if m:
        return min(6, m.group(1).count(".") + 1)
    if re.match(r"^第\s*[0-9一二三四五六七八九十]+\s*章", t) or re.match(r"^chapter", t, re.I):
        return 1
    if re.match(r"^第\s*[0-9一二三四五六七八九十]+\s*节", t) or re.match(r"^section", t, re.I):
        return 2
    return 1


class SectionTracker:
    def __init__(self):
        self.stack = []  # [(level, title)]

    def on_heading(self, text):
        lvl = heading_level(text)
        self.stack = [(l, t) for (l, t) in self.stack if l < lvl]
        self.stack.append((lvl, text.strip()))
        return self.section

    @property
    def section(self):
        return " > ".join(t for _, t in self.stack) or "(root)"


def norm_meta_key(k):
    k = str(k).strip().lower().replace("-", "_").replace(" ", "_")
    alias = {
        "title": "title", "name": "title", "document_title": "title",
        "author": "authors", "authors": "authors", "creator": "authors", "by": "authors",
        "year": "year", "date": "year", "publication_year": "year", "pub_year": "year", "published": "year",
        "project": "project", "project_id": "project", "program": "project", "study": "project",
        "batch": "batch", "batch_id": "batch", "run": "batch", "experiment": "batch",
        "version": "version", "edition": "version", "revision": "version", "rev": "version", "ver": "version",
        "doc_type": "doc_type", "type": "doc_type", "kind": "doc_type", "file_type": "doc_type", "category": "doc_type",
        "permission": "permission", "access": "permission", "visibility": "permission", "acl": "permission",
        "tags": "tags", "keywords": "tags", "tag": "tags",
        "doi": "doi", "journal": "journal", "venue": "journal", "container_title": "journal",
        "language": "language", "lang": "language",
        "status": "status", "description": "description", "abstract": "abstract", "subject": "subject",
        "volume": "volume", "pages": "pages", "publisher": "publisher", "url": "url", "link": "url",
    }
    return alias.get(k, k)


def clean_meta_value(v):
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, (int, float)):
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return v
    s = str(v).strip()
    if len(s) > 2000:
        s = s[:2000]
    return s


def filename_inferred(name):
    out = {}
    stem = Path(name).stem
    m = re.search(r"(?<!\d)(19|20)\d{2}(?!\d)", stem)
    if m:
        out["year"] = int(m.group(0))
    m = re.search(r"(?:^|[_\-\s.])v(?:er)?\.?\s*(\d+(?:\.\d+)?)", stem, re.I)
    if not m:
        m = re.search(r"(?:^|[_\-\s.])(?:rev(?:ision)?\.?\s*|第)(\d+)(?:版)?", stem, re.I)
    if m:
        out["version"] = m.group(1)
    elif re.search(r"(?:^|[_\-\s.])(final|draft|accepted|published|preprint)(?:$|[_\-\s.])", stem, re.I):
        out["version"] = re.search(r"(?:^|[_\-\s.])(final|draft|accepted|published|preprint)(?:$|[_\-\s.])", stem, re.I).group(1).lower()
    m = re.search(r"batch[_\-\s]?([A-Za-z0-9]+)", stem, re.I)
    if m:
        out["batch"] = m.group(1)
    m = re.search(r"(?:project|proj|项目)[_\-\s]?([A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)", stem)
    if m:
        out["project"] = m.group(1)
    m = re.search(r"\b([A-Z]{1,3}\d{2,4})\b", stem)
    if m and "project" not in out:
        out["project"] = m.group(1)
    m = re.search(r"(supplement|supplementary|manuscript|protocol|report|notes?|dataset|figure|table|slide|presentation|paper|draft|scan|附录|补充|手稿|方案|记录|数据|图表)", stem, re.I)
    if m:
        out["doc_type"] = m.group(1).lower()
    return out


# --------------------------------------------------------------------------- #
# text-ish formats
# --------------------------------------------------------------------------- #

def parse_frontmatter(text):
    meta = {}
    if text.startswith("---"):
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
        if m:
            body = m.group(1)
            for line in body.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if v.startswith("[") and v.endswith("]"):
                        v = [x.strip().strip('"').strip("'") for x in v[1:-1].split(",") if x.strip()]
                    meta[norm_meta_key(k)] = clean_meta_value(v)
            return meta, text[m.end():], m.end()
    return meta, text, 0


def parse_markdown_or_text(text, markdown=True, base_offset=0):
    blocks, meta = [], {}
    if markdown:
        meta, text, base_offset = parse_frontmatter(text)
    lines = text.splitlines()
    tracker = SectionTracker()
    para_buf, para_start = [], None
    kind_buf = None

    def flush():
        nonlocal para_buf, para_start, kind_buf
        if para_buf:
            txt = "\n".join(para_buf).strip()
            if txt:
                blocks.append({"kind": kind_buf or "paragraph", "section": tracker.section, "text": txt,
                               "page": None, "printed_page": None, "char_start": None})
        para_buf, para_start, kind_buf = [], None, None

    in_code = False
    for ln in lines:
        if ln.strip().startswith("```"):
            if in_code:
                flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        h = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", ln) if markdown else None
        if h:
            flush()
            title = h.group(2).strip()
            tracker.stack = [(l, t) for (l, t) in tracker.stack if l < len(h.group(1))]
            tracker.stack.append((len(h.group(1)), title))
            blocks.append({"kind": "heading", "section": tracker.section, "text": title, "page": None,
                           "printed_page": None, "char_start": None, "level": len(h.group(1))})
            continue
        if ln.strip() == "":
            flush()
            continue
        if is_heading(ln) and len(ln.strip()) < 130:
            # setext/plain-text heading only if previous paragraph is empty
            flush()
            title = ln.strip()
            lvl = heading_level(title)
            tracker.stack = [(l, t) for (l, t) in tracker.stack if l < lvl]
            tracker.stack.append((lvl, title))
            blocks.append({"kind": "heading", "section": tracker.section, "text": title, "page": None,
                           "printed_page": None, "char_start": None, "level": lvl})
            continue
        if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", ln):
            flush()
            item = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", ln).strip()
            blocks.append({"kind": "list_item", "section": tracker.section, "text": item, "page": None,
                           "printed_page": None, "char_start": None})
            continue
        if ln.lstrip().startswith("|") and ln.count("|") >= 2:
            flush()
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            blocks.append({"kind": "table_row", "section": tracker.section, "text": " | ".join(cells),
                           "page": None, "printed_page": None, "char_start": None})
            continue
        if ln.lstrip().startswith(">"):
            ln = ln.lstrip().lstrip(">").lstrip()
        para_buf.append(ln.strip())
        kind_buf = kind_buf or "paragraph"
        if para_start is None:
            para_start = 0
    flush()
    return blocks, meta


def parse_csv_tsv(text, delim):
    rows = []
    try:
        rdr = csv.reader(io.StringIO(text), delimiter=delim)
        for row in rdr:
            if any(str(c).strip() for c in row):
                rows.append([str(c).strip() for c in row])
    except Exception:
        return []
    if not rows:
        return []
    header = rows[0]
    blocks = []
    if len(rows) == 1:
        blocks.append({"kind": "table_row", "section": "table", "text": " | ".join(header), "page": None,
                       "printed_page": None, "char_start": None})
        return blocks
    for i, row in enumerate(rows[1:], start=2):
        parts = []
        for j, val in enumerate(row):
            if val == "":
                continue
            h = header[j] if j < len(header) and header[j] else "col%d" % (j + 1)
            parts.append("%s: %s" % (h, val))
        blocks.append({"kind": "table_row", "section": "table", "text": " | ".join(parts) or " | ".join(row),
                       "page": None, "printed_page": None, "char_start": None, "row": i})
    return blocks


def flatten_leaves(obj, prefix=""):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = "%s.%s" % (prefix, k) if prefix else str(k)
            out.extend(flatten_leaves(v, p))
    elif isinstance(obj, list):
        if all(not isinstance(x, (dict, list)) for x in obj):
            out.append((prefix, ", ".join(str(x) for x in obj)))
        else:
            for i, x in enumerate(obj):
                out.extend(flatten_leaves(x, "%s[%d]" % (prefix, i)))
    else:
        out.append((prefix, obj))
    return out


def parse_json_blocks(text):
    try:
        obj = json.loads(text)
    except Exception:
        # JSONL
        blocks = []
        for i, line in enumerate(text.splitlines(), start=1):
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                blocks.append({"kind": "paragraph", "section": "line %d" % i, "text": line, "page": None,
                               "printed_page": None, "char_start": None})
                continue
            parts = ["%s: %s" % (p or "(root)", v) for p, v in flatten_leaves(o)]
            blocks.append({"kind": "record", "section": "record %d" % i, "text": " | ".join(parts), "page": None,
                           "printed_page": None, "char_start": None})
        return blocks, {}
    meta = {}
    if isinstance(obj, dict):
        for k in ("title", "author", "authors", "year", "project", "batch", "version", "doi", "journal", "tags", "permission"):
            if k in obj and not isinstance(obj[k], (dict, list)):
                meta[norm_meta_key(k)] = clean_meta_value(obj[k])
    blocks = []
    # list of records -> one block per record
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                for i, rec in enumerate(v, start=1):
                    parts = ["%s: %s" % (p, val) for p, val in flatten_leaves(rec)]
                    blocks.append({"kind": "record", "section": "%s[%d]" % (k, i), "text": " | ".join(parts),
                                   "page": None, "printed_page": None, "char_start": None})
            else:
                leaves = flatten_leaves(v, k)
                for j in range(0, len(leaves), 20):
                    chunk = leaves[j:j + 20]
                    blocks.append({"kind": "record", "section": k,
                                   "text": " | ".join("%s: %s" % (p, val) for p, val in chunk),
                                   "page": None, "printed_page": None, "char_start": None})
        if not blocks:
            leaves = flatten_leaves(obj)
            for j in range(0, len(leaves), 20):
                blocks.append({"kind": "record", "section": "(root)",
                               "text": " | ".join("%s: %s" % (p, val) for p, val in leaves[j:j + 20]),
                               "page": None, "printed_page": None, "char_start": None})
    elif isinstance(obj, list):
        for i, rec in enumerate(obj, start=1):
            parts = ["%s: %s" % (p, val) for p, val in flatten_leaves(rec)]
            blocks.append({"kind": "record", "section": "item %d" % i, "text": " | ".join(parts), "page": None,
                           "printed_page": None, "char_start": None})
    else:
        blocks.append({"kind": "paragraph", "section": "(root)", "text": str(obj), "page": None,
                       "printed_page": None, "char_start": None})
    return blocks, meta


class _HtmlText(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "aside", "form", "svg"}
    BLOCK = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "caption", "th", "td", "blockquote", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.cur_tag = None
        self.cur_text = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK:
            self.flush()
            self.cur_tag = tag
        elif tag == "br":
            if self.cur_tag:
                self.cur_text.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag in self.BLOCK and self.cur_tag == tag:
            self.flush()

    def handle_data(self, data):
        if not self.skip_depth and self.cur_tag:
            self.cur_text.append(data)

    def flush(self):
        if self.cur_tag:
            txt = re.sub(r"[ \t\r\f\v]+", " ", "".join(self.cur_text))
            txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
            if txt:
                self.items.append((self.cur_tag, txt))
        self.cur_tag = None
        self.cur_text = []


def parse_html_blocks(text):
    p = _HtmlText()
    try:
        p.feed(text)
        p.close()
        p.flush()
    except Exception:
        pass
    tracker = SectionTracker()
    blocks = []
    meta = {}
    for tag, txt in p.items:
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            lvl = int(tag[1])
            tracker.stack = [(l, t) for (l, t) in tracker.stack if l < lvl]
            tracker.stack.append((lvl, txt))
            blocks.append({"kind": "heading", "section": tracker.section, "text": txt, "page": None,
                           "printed_page": None, "char_start": None, "level": lvl})
        elif tag == "table_row" or tag in ("th", "td"):
            blocks.append({"kind": "table_row", "section": tracker.section, "text": txt, "page": None,
                           "printed_page": None, "char_start": None})
        elif tag == "li":
            blocks.append({"kind": "list_item", "section": tracker.section, "text": txt, "page": None,
                           "printed_page": None, "char_start": None})
        elif tag == "caption":
            blocks.append({"kind": "caption", "section": tracker.section, "text": txt, "page": None,
                           "printed_page": None, "char_start": None})
        else:
            blocks.append({"kind": "paragraph", "section": tracker.section, "text": txt, "page": None,
                           "printed_page": None, "char_start": None})
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    if m:
        meta["title"] = re.sub(r"\s+", " ", m.group(1)).strip()
    for name, val in re.findall(r'<meta[^>]+name=["\']([^"\']+)["\'][^>]+content=["\']([^"\']*)["\']', text, re.I):
        nm = name.lower()
        if nm in ("citation_title", "dc.title"):
            meta.setdefault("title", val)
        elif nm in ("citation_author", "author"):
            meta.setdefault("authors", []).append(val) if isinstance(meta.get("authors"), list) else meta.setdefault("authors", [val])
        elif nm in ("citation_publication_date", "citation_date", "date"):
            meta.setdefault("year", val[:4])
        elif nm == "citation_doi":
            meta.setdefault("doi", val)
        elif nm in ("citation_journal_title", "dc.source"):
            meta.setdefault("journal", val)
        elif nm == "keywords":
            meta.setdefault("tags", [x.strip() for x in val.split(",") if x.strip()])
    return blocks, meta


def parse_xml_blocks(text):
    # JATS / generic XML: headings and paragraphs in document order
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except Exception:
        return parse_html_blocks(text)
    blocks = []
    meta = {}
    tracker = SectionTracker()

    def local(tag):
        return tag.split("}")[-1].lower()

    def walk(el):
        tag = local(el.tag)
        if tag in ("title", "article-title", "chapter-title", "section-title"):
            txt = "".join(el.itertext()).strip()
            if txt:
                lvl = 1 if tag in ("article-title",) else 2
                tracker.stack = [(l, t) for (l, t) in tracker.stack if l < lvl]
                tracker.stack.append((lvl, txt))
                blocks.append({"kind": "heading", "section": tracker.section, "text": txt, "page": None,
                               "printed_page": None, "char_start": None, "level": lvl})
            return
        if tag in ("p", "list-item", "caption", "table-wrap-foot"):
            txt = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
            if txt:
                blocks.append({"kind": "list_item" if tag == "list-item" else "paragraph" if tag == "p" else "caption",
                               "section": tracker.section, "text": txt, "page": None, "printed_page": None,
                               "char_start": None})
            return
        if tag in ("ref", "reference"):
            return
        for ch in list(el):
            walk(ch)

    walk(root)
    return blocks or parse_html_blocks(text)[0], meta


# --------------------------------------------------------------------------- #
# office formats (zip + XML, stdlib)
# --------------------------------------------------------------------------- #

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _read_core_props(zf):
    meta = {}
    names = {"title": "title", "creator": "authors", "subject": "subject", "description": "description",
             "keywords": "tags", "created": "created", "modified": "modified", "lastModifiedBy": "last_modified_by",
             "category": "category"}
    try:
        raw = zf.read("docProps/core.xml")
        root = ET.fromstring(raw)
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag in names and (el.text or "").strip():
                key = names[tag]
                val = el.text.strip()
                if key == "tags":
                    val = [x.strip() for x in val.split(",") if x.strip()]
                meta[key] = clean_meta_value(val)
    except Exception:
        pass
    return meta


def _w_para_text(p):
    parts = []
    for el in p.iter():
        tag = el.tag.split("}")[-1]
        if tag == "t" and el.text:
            parts.append(el.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag in ("br", "cr"):
            parts.append("\n")
    return "".join(parts)


def extract_docx(path):
    blocks, meta, errors = [], {}, []
    try:
        zf = zipfile.ZipFile(path)
    except Exception as e:
        return [], {}, ["zip_failed: %s" % e], "stdlib-zip-xml", {}
    meta = _read_core_props(zf)
    try:
        raw = zf.read("word/document.xml")
        root = ET.fromstring(raw)
    except Exception as e:
        return [], meta, ["document_xml_failed: %s" % e], "stdlib-zip-xml", {}
    body = root.find(W + "body")
    tracker = SectionTracker()
    if body is None:
        return [], meta, ["no_body"], "stdlib-zip-xml", {}

    def emit_para(p):
        style = ""
        ppr = p.find(W + "pPr")
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            if ps is not None:
                style = ps.get(W + "val") or ""
        txt = _w_para_text(p).strip()
        if not txt:
            return
        m = re.match(r"(?:heading|标题)\s*([1-6])", style, re.I)
        if m or is_heading(txt):
            lvl = int(m.group(1)) if m else heading_level(txt)
            tracker.stack = [(l, t) for (l, t) in tracker.stack if l < lvl]
            tracker.stack.append((lvl, txt))
            blocks.append({"kind": "heading", "section": tracker.section, "text": txt, "page": None,
                           "printed_page": None, "char_start": None, "level": lvl})
        else:
            in_list = ppr is not None and ppr.find(W + "numPr") is not None
            blocks.append({"kind": "list_item" if in_list else "paragraph", "section": tracker.section,
                           "text": txt, "page": None, "printed_page": None, "char_start": None})

    def emit_table(tbl):
        rows = []
        for tr in tbl.findall(W + "tr"):
            cells = []
            for tc in tr.findall(W + "tc"):
                cells.append(" ".join(_w_para_text(p).strip() for p in tc.findall(W + "p")).strip())
            if any(cells):
                rows.append(cells)
        for r in rows:
            blocks.append({"kind": "table_row", "section": tracker.section, "text": " | ".join(r), "page": None,
                           "printed_page": None, "char_start": None})

    def walk(parent):
        for ch in list(parent):
            tag = ch.tag.split("}")[-1]
            if tag == "p":
                emit_para(ch)
            elif tag == "tbl":
                emit_table(ch)
            elif tag in ("sdt", "sdtContent", "customXml", "smartTag", "ins"):
                walk(ch)

    walk(body)
    # comments (if any) as annotations-like note blocks
    try:
        craw = zf.read("word/comments.xml")
        croot = ET.fromstring(craw)
        for c in croot.findall(W + "comment"):
            cid = c.get(W + "id") or ""
            author = c.get(W + "author") or ""
            txt = " ".join(_w_para_text(p) for p in c.findall(W + "p")).strip()
            if txt:
                blocks.append({"kind": "comment", "section": "(comments)", "text": txt, "page": None,
                               "printed_page": None, "char_start": None, "comment_id": cid, "author": author})
    except Exception:
        pass
    zf.close()
    return blocks, meta, errors, "stdlib-zip-xml", {}


def _xlsx_cell_text(c, shared):
    t = c.get("t") or ""
    v = c.find(S + "v")
    if t == "inlineStr":
        return "".join(x.text or "" for x in c.iter(S + "t") if x.text)
    if v is None or v.text is None:
        return ""
    val = v.text
    if t == "s":
        try:
            return shared[int(val)]
        except Exception:
            return val
    if t == "b":
        return "TRUE" if val == "1" else "FALSE"
    return val


def extract_xlsx(path):
    blocks, meta, errors = [], {}, []
    try:
        zf = zipfile.ZipFile(path)
    except Exception as e:
        return [], {}, ["zip_failed: %s" % e], "stdlib-zip-xml", {}
    meta = _read_core_props(zf)
    shared = []
    try:
        sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in sroot.findall(S + "si"):
            shared.append("".join(t.text or "" for t in si.iter(S + "t")))
    except Exception:
        pass
    rels = {}
    try:
        rroot = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in rroot:
            rels[rel.get("Id")] = rel.get("Target")
    except Exception:
        pass
    sheets = []
    try:
        wroot = ET.fromstring(zf.read("xl/workbook.xml"))
        for sh in wroot.iter(S + "sheet"):
            rid = sh.get(R + "id") or sh.get("{%s}id" % R[1:-1])
            target = rels.get(rid, "")
            if target and not target.startswith("xl/"):
                target = "xl/" + target.lstrip("/")
            sheets.append((sh.get("name") or "sheet", target))
    except Exception as e:
        errors.append("workbook_xml_failed: %s" % e)
    meta["sheets"] = [n for n, _ in sheets]
    for si, (name, target) in enumerate(sheets, start=1):
        try:
            root = ET.fromstring(zf.read(target))
        except Exception as e:
            errors.append("sheet_%s_failed: %s" % (name, e))
            continue
        rows = {}
        for row in root.iter(S + "row"):
            ridx = int(row.get("r") or (len(rows) + 1))
            cells = {}
            for c in row.findall(S + "c"):
                ref = c.get("r") or ""
                m = re.match(r"([A-Z]+)", ref)
                col = m.group(1) if m else str(len(cells))
                cells[col] = _xlsx_cell_text(c, shared).strip()
            if any(cells.values()):
                rows[ridx] = cells
        if not rows:
            continue
        ordered = sorted(rows)
        # header = first row that has >=2 non-empty cells or text
        header = rows[ordered[0]]
        cols = sorted(header.keys(), key=lambda x: (len(x), x))
        header_labels = [header.get(c) or c for c in cols]
        for ridx in ordered:
            cells = rows[ridx]
            if ridx == ordered[0]:
                txt = " | ".join("%s: %s" % (header.get(c) or c, cells.get(c)) for c in cols if cells.get(c))
            else:
                parts = []
                for j, c in enumerate(cols):
                    val = cells.get(c, "")
                    if val == "":
                        continue
                    h = header_labels[j] if j < len(header_labels) else c
                    parts.append("%s: %s" % (h, val))
                txt = " | ".join(parts) or " | ".join(v for v in cells.values() if v)
            if txt:
                blocks.append({"kind": "table_row", "section": "sheet:%s" % name, "text": txt, "page": si,
                               "printed_page": None, "char_start": None, "row": ridx})
    zf.close()
    return blocks, meta, errors, "stdlib-zip-xml", {"sheets": meta.get("sheets")}


def extract_pptx(path):
    blocks, meta, errors = [], {}, []
    try:
        zf = zipfile.ZipFile(path)
    except Exception as e:
        return [], {}, ["zip_failed: %s" % e], "stdlib-zip-xml", {}
    meta = _read_core_props(zf)
    names = [n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    names.sort(key=lambda n: int(re.search(r"slide(\d+)", n).group(1)))
    for n in names:
        sno = int(re.search(r"slide(\d+)", n).group(1))
        try:
            root = ET.fromstring(zf.read(n))
        except Exception as e:
            errors.append("slide_%d_failed: %s" % (sno, e))
            continue
        tracker = SectionTracker()
        tracker.stack = [(1, "Slide %d" % sno)]
        for sp in root.iter(P + "sp"):
            ph = None
            nv = sp.find(P + "nvSpPr")
            if nv is not None:
                nvpr = nv.find(P + "nvPr")
                if nvpr is not None:
                    ph = nvpr.find(P + "ph")
            ph_type = ph.get("type") if ph is not None else ""
            for p in sp.iter(A + "p"):
                txt = "".join(t.text or "" for t in p.iter(A + "t")).strip()
                if not txt:
                    continue
                if ph_type in ("title", "ctrTitle", "") and is_heading(txt):
                    blocks.append({"kind": "heading", "section": tracker.section, "text": txt, "page": sno,
                                   "printed_page": None, "char_start": None, "level": 1})
                else:
                    blocks.append({"kind": "paragraph", "section": tracker.section, "text": txt, "page": sno,
                                   "printed_page": None, "char_start": None})
    zf.close()
    return blocks, meta, errors, "stdlib-zip-xml", {}


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #

def _paragraphs_from_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    paras = []
    for chunk in re.split(r"\n\s*\n+", text):
        chunk = chunk.strip()
        if chunk:
            paras.append({"text": re.sub(r"[ \t]+", " ", chunk.replace("\n", " ")).strip(), "bbox": None})
    return paras


def _structure_pdf_pages(pages, route):
    """pages: list of {'page': n, 'paras': [{'text','bbox'}]} -> blocks."""
    blocks = []
    tracker = SectionTracker()
    for pg in pages:
        page_no = pg["page"]
        paras = pg["paras"]
        # printed page number detection from short numeric lines
        printed = None
        for p in paras[:1] + paras[-1:]:
            m = re.match(r"^\s*(?:page|p\.)\s*(\d+)\s*$", p["text"], re.I) or re.match(r"^\s*第?\s*(\d{1,4})\s*页?\s*$", p["text"])
            if m and len(p["text"]) <= 20:
                printed = int(m.group(1))
        for p in paras:
            txt = p["text"].strip()
            if not txt:
                continue
            lines = [l.strip() for l in txt.split("\n") if l.strip()]
            # heading: first line is a heading and paragraph is short
            first = lines[0] if lines else txt
            if len(txt) <= 140 and is_heading(first):
                lvl = heading_level(first)
                tracker.stack = [(l, t) for (l, t) in tracker.stack if l < lvl]
                tracker.stack.append((lvl, first))
                blocks.append({"kind": "heading", "section": tracker.section, "text": first, "page": page_no,
                               "printed_page": printed, "char_start": None, "level": lvl, "bbox": p.get("bbox")})
                rest = " ".join(lines[1:]).strip()
                if rest:
                    blocks.append({"kind": "paragraph", "section": tracker.section, "text": rest, "page": page_no,
                                   "printed_page": printed, "char_start": None, "bbox": p.get("bbox")})
                continue
            if len(txt) > 1400:
                # split long paragraphs at sentence boundaries into ~900 char chunks
                sents = re.split(r"(?<=[.!?。！？])\s+", txt)
                buf = ""
                for s in sents:
                    if buf and len(buf) + len(s) + 1 > 900:
                        blocks.append({"kind": "paragraph", "section": tracker.section, "text": buf.strip(),
                                       "page": page_no, "printed_page": printed, "char_start": None, "bbox": p.get("bbox")})
                        buf = ""
                    buf = (buf + " " + s).strip()
                if buf:
                    blocks.append({"kind": "paragraph", "section": tracker.section, "text": buf.strip(),
                                   "page": page_no, "printed_page": printed, "char_start": None, "bbox": p.get("bbox")})
            else:
                indent = bool(re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+", txt))
                blocks.append({"kind": "list_item" if indent else "paragraph", "section": tracker.section,
                               "text": txt, "page": page_no, "printed_page": printed, "char_start": None,
                               "bbox": p.get("bbox")})
    return blocks


def extract_pdf_builtin(path, env):
    """Return (blocks, meta, errors, route, page_count, text_chars, encrypted)."""
    mods = env.get("python_modules", {})
    errors = []
    meta = {}
    pages = []
    route = ""
    encrypted = False
    closed = []
    try:
        if mods.get("fitz"):
            import fitz  # type: ignore
            doc = fitz.open(path)
            try:
                if doc.is_encrypted and not doc.authenticate(""):
                    encrypted = True
                    raise RuntimeError("encrypted_no_password")
                meta = {norm_meta_key(k): clean_meta_value(v) for k, v in (doc.metadata or {}).items() if v}
                for i, page in enumerate(doc, start=1):
                    paras = []
                    try:
                        d = page.get_text("dict")
                        for blk in d.get("blocks", []):
                            if blk.get("type", 0) != 0:
                                continue
                            txt_parts = []
                            for ln in blk.get("lines", []):
                                txt_parts.append("".join(sp.get("text", "") for sp in ln.get("spans", [])))
                            txt = " ".join(t.strip() for t in txt_parts if t.strip()).strip()
                            if txt:
                                b = blk.get("bbox")
                                paras.append({"text": txt, "bbox": [round(x, 1) for x in b] if b else None})
                    except Exception:
                        t = page.get_text("text") or ""
                        paras = _paragraphs_from_text(t)
                    pages.append({"page": i, "paras": paras})
            finally:
                doc.close()
            route = "pymupdf"
        elif mods.get("pypdf") or mods.get("PyPDF2"):
            mod = __import__("pypdf" if mods.get("pypdf") else "PyPDF2", fromlist=["PdfReader"])
            reader = mod.PdfReader(path)
            if getattr(reader, "is_encrypted", False):
                try:
                    ok = reader.decrypt("")
                except Exception:
                    ok = 0
                if not ok:
                    encrypted = True
                    raise RuntimeError("encrypted_no_password")
            info = getattr(reader, "metadata", None) or {}
            meta = {norm_meta_key(k): clean_meta_value(v) for k, v in dict(info).items() if v}
            for i, page in enumerate(reader.pages, start=1):
                try:
                    t = page.extract_text() or ""
                except Exception as e:
                    errors.append("page_%d_text_failed: %s" % (i, e))
                    t = ""
                pages.append({"page": i, "paras": _paragraphs_from_text(t)})
            route = "pypdf"
        else:
            route = ""
    except Exception as e:
        errors.append("pdf_lib_failed: %s" % e)
        pages, meta, route = [], {}, ""

    if not pages or sum(len(p["text"]) for pg in pages for p in pg["paras"]) < 20:
        try:
            res = pdflite.extract_pdf(path)
            errors.extend(res.get("errors") or [])
            encrypted = encrypted or bool(res.get("encrypted"))
            if res.get("metadata"):
                for k, v in res["metadata"].items():
                    meta.setdefault(norm_meta_key(k), clean_meta_value(v))
            dl_pages = []
            for pg in res.get("pages", []):
                lines = pg.get("lines") or []
                paras = []
                cur = []
                prev = None
                for ln in lines:
                    if prev is not None:
                        gap = prev["y0"] - ln["y1"]
                        if gap > max(2.0, 0.7 * max(prev.get("y1", 0) - prev.get("y0", 12), 8.0)):
                            if cur:
                                paras.append({"text": " ".join(x["text"] for x in cur).strip(),
                                              "bbox": [min(x["x0"] for x in cur), min(x["y0"] for x in cur),
                                                       max(x["x1"] for x in cur), max(x["y1"] for x in cur)]})
                            cur = []
                    cur.append(ln)
                    prev = ln
                if cur:
                    paras.append({"text": " ".join(x["text"] for x in cur).strip(),
                                  "bbox": [min(x["x0"] for x in cur), min(x["y0"] for x in cur),
                                           max(x["x1"] for x in cur), max(x["y1"] for x in cur)]})
                dl_pages.append({"page": pg["page"], "paras": paras})
            if dl_pages:
                pages = dl_pages
                route = "pdflite-fallback"
        except Exception as e:
            errors.append("pdflite_failed: %s" % e)
    blocks = _structure_pdf_pages(pages, route)
    text_chars = sum(len(b["text"]) for b in blocks)
    return blocks, meta, errors, route, len(pages), text_chars, encrypted


# --------------------------------------------------------------------------- #
# sidecars
# --------------------------------------------------------------------------- #

def load_sidecar(work, sha, doc_id, rel, basename):
    sdirs = [Path(work) / "sidecars", Path(work) / "ocr"]
    keys = [sha, doc_id, basename, re.sub(r"[^A-Za-z0-9_.-]+", "_", basename)]
    for d in sdirs:
        if not d.exists():
            continue
        for k in keys:
            for ext in (".json", ".txt"):
                p = d / (k + ext)
                if p.exists():
                    try:
                        if ext == ".json":
                            obj = read_json(p, {})
                            if isinstance(obj, dict) and obj.get("pages"):
                                pages = obj["pages"]
                                blocks = []
                                for pg in pages:
                                    pno = int(pg.get("page") or len(blocks) + 1)
                                    txt = pg.get("text") or ""
                                    for para in _paragraphs_from_text(txt):
                                        blocks.append({"kind": "paragraph", "section": "(root)", "text": para["text"],
                                                       "page": pno, "printed_page": pg.get("printed_page"), "char_start": None})
                                meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
                                return blocks, meta, str(p), "sidecar-json"
                            if isinstance(obj, dict) and obj.get("blocks"):
                                blocks = []
                                for i, b in enumerate(obj["blocks"], start=1):
                                    if isinstance(b, str):
                                        b = {"text": b}
                                    if not isinstance(b, dict) or not b.get("text"):
                                        continue
                                    blocks.append({"kind": b.get("kind") or "paragraph",
                                                   "section": b.get("section") or "(root)",
                                                   "text": str(b["text"]), "page": b.get("page"),
                                                   "printed_page": b.get("printed_page"), "char_start": None})
                                return blocks, obj.get("metadata") or {}, str(p), "sidecar-json-blocks"
                            if isinstance(obj, dict) and isinstance(obj.get("text"), str):
                                blocks = [{"kind": "paragraph", "section": "(root)", "text": t.strip(), "page": None,
                                           "printed_page": None, "char_start": None}
                                          for t in re.split(r"\n\s*\n+", obj["text"]) if t.strip()]
                                return blocks, obj.get("metadata") or {}, str(p), "sidecar-json-text"
                        else:
                            txt = read_text(p)
                            pages = re.split(r"\n\s*(?:\f|===+\s*page\s*\d+\s*===+|\[page\s*\d+\]|-{3,}\s*page\s*\d+\s*-{3,})\s*\n", txt, flags=re.I)
                            if len(pages) == 1 and "\f" in txt:
                                pages = txt.split("\f")
                            blocks = []
                            for i, ptxt in enumerate(pages, start=1):
                                for para in _paragraphs_from_text(ptxt):
                                    blocks.append({"kind": "paragraph", "section": "(root)", "text": para["text"],
                                                   "page": i, "printed_page": None, "char_start": None})
                            if blocks:
                                return blocks, {}, str(p), "sidecar-text"
                    except Exception:
                        continue
    return None


# --------------------------------------------------------------------------- #
# per-file extraction
# --------------------------------------------------------------------------- #

def guess_type(path, rel):
    ext = path.suffix.lower()
    try:
        head = open(path, "rb").read(16)
    except Exception:
        head = b""
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        if ext in (".docx", ".xlsx", ".pptx"):
            return ext[1:]
        try:
            names = zipfile.ZipFile(path).namelist()
            if any(n.startswith("word/") for n in names):
                return "docx"
            if any(n.startswith("xl/") for n in names):
                return "xlsx"
            if any(n.startswith("ppt/") for n in names):
                return "pptx"
        except Exception:
            pass
    if ext in (".html", ".htm"):
        return "html"
    if ext == ".xml":
        return "xml"
    if ext in (".md", ".markdown"):
        return "markdown"
    if ext in (".txt", ".rst", ".tex", ".log", ".yaml", ".yml"):
        return "text"
    if ext in (".csv", ".tsv"):
        return "csv"
    if ext in (".json", ".jsonl"):
        return "json"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if ext == ".doc":
        return "doc-legacy"
    if ext in (".xls",):
        return "xls-legacy"
    if ext in (".ppt",):
        return "ppt-legacy"
    return "binary"


def extract_file(path, rel, work, env, prefer_sidecar=False, case_meta=None):
    doc_id = None
    rec = {"path": rel, "name": path.name, "ext": path.suffix.lower(), "size": 0, "sha256": None,
           "readable": False, "mode": "", "type": None, "status": "unknown", "blocks": 0, "pages": None,
           "text_chars": 0, "metadata": {}, "inferred": {}, "metadata_provenance": {}, "errors": [],
           "warnings": [], "title": "", "needs_ocr": False, "encrypted": False, "extraction_route": None}
    try:
        st = os.stat(path)
        rec["size"] = st.st_size
        rec["mode"] = oct(stat.S_IMODE(st.st_mode))
    except Exception as e:
        rec["status"] = "inaccessible"
        rec["errors"].append("stat_failed: %s" % e)
        return rec, [], None
    # permission detection by mode bits (works even if the runtime user is root)
    if (st.st_mode & 0o444) == 0:
        rec["status"] = "inaccessible"
        rec["readable"] = False
        rec["errors"].append("permission_denied: mode=%s (no read bit)" % rec["mode"])
        return rec, [], None
    try:
        with open(path, "rb") as fh:
            fh.read(1)
        rec["readable"] = True
    except Exception as e:
        rec["status"] = "inaccessible"
        rec["errors"].append("permission_denied: %s" % e)
        return rec, [], None
    try:
        rec["sha256"] = sha256_file(path)
    except Exception as e:
        rec["errors"].append("hash_failed: %s" % e)
    rec["type"] = guess_type(path, rel)
    rec["title"] = Path(rel).stem
    blocks = []
    meta = {}
    route = None
    errors = []
    sidecar_used = None

    def try_sidecar():
        if not rec["sha256"]:
            return None
        return load_sidecar(work, rec["sha256"], "", rel, path.name)

    typ = rec["type"]
    try:
        if typ in ("markdown", "text"):
            txt = read_text(path)
            blocks, meta = parse_markdown_or_text(txt, markdown=(typ == "markdown"))
            route = "stdlib-text"
            if typ == "text" and txt.lstrip().startswith(("<!doctype html", "<html")):
                blocks, meta = parse_html_blocks(txt)
                route = "stdlib-html"
        elif typ == "csv":
            txt = read_text(path)
            blocks = parse_csv_tsv(txt, "\t" if path.suffix.lower() == ".tsv" else ",")
            route = "stdlib-csv"
        elif typ == "json":
            txt = read_text(path)
            blocks, meta = parse_json_blocks(txt)
            route = "stdlib-json"
        elif typ == "html":
            txt = read_text(path)
            blocks, meta = parse_html_blocks(txt)
            route = "stdlib-html"
        elif typ == "xml":
            txt = read_text(path)
            blocks, meta = parse_xml_blocks(txt)
            route = "stdlib-xml"
        elif typ == "docx":
            blocks, meta, errors, route, _extra = extract_docx(path)
        elif typ == "xlsx":
            blocks, meta, errors, route, _extra = extract_xlsx(path)
        elif typ == "pptx":
            blocks, meta, errors, route, _extra = extract_pptx(path)
        elif typ == "pdf":
            env_for_pdf = env or {}
            blocks, meta, errors, route, page_count, text_chars, encrypted = extract_pdf_builtin(path, env_for_pdf)
            rec["pages"] = page_count
            rec["encrypted"] = encrypted
            rec["text_chars"] = text_chars
        elif typ in ("rtf",):
            txt = read_text(path)
            txt = re.sub(r"\\[a-z]+\d* ?|[{}]", " ", txt)
            blocks, _ = parse_markdown_or_text(txt, markdown=False)
            route = "stdlib-rtf-strip"
        elif typ in ("doc-legacy", "xls-legacy", "ppt-legacy", "binary"):
            errors.append("unsupported_binary_format: %s (use runtime office-renderer/render tool if available)" % typ)
            route = "none"
        else:
            errors.append("unknown_type: %s" % typ)
    except Exception as e:
        errors.append("extract_failed: %s: %s" % (type(e).__name__, e))
        route = route or "none"

    # sidecar merge: prefer when builtin failed/empty or explicitly requested
    builtin_chars = sum(len(b.get("text") or "") for b in blocks)
    if rec.get("sha256") and (prefer_sidecar or builtin_chars < 20 or typ == "pdf"):
        sc = try_sidecar()
        if sc and (prefer_sidecar or builtin_chars < 20 or typ == "pdf"):
            sc_blocks, sc_meta, sc_path, sc_route = sc
            sc_chars = sum(len(b.get("text") or "") for b in sc_blocks)
            if prefer_sidecar or sc_chars > max(builtin_chars * 1.2, builtin_chars + 40):
                blocks = sc_blocks
                for k, v in (sc_meta or {}).items():
                    meta.setdefault(norm_meta_key(k), clean_meta_value(v))
                sidecar_used = sc_path
                route = sc_route
                errors.append("builtin_text_replaced_by_sidecar: builtin_chars=%d sidecar_chars=%d" % (builtin_chars, sc_chars))
                builtin_chars = sc_chars

    rec["extraction_route"] = route
    rec["errors"].extend(errors)
    rec["blocks"] = len(blocks)
    text_chars = sum(len(b.get("text") or "") for b in blocks)
    rec["text_chars"] = max(rec.get("text_chars") or 0, text_chars)
    if sidecar_used:
        rec["sidecar"] = sidecar_used

    # metadata merge
    merged, prov = {}, {}

    def set_meta(k, v, source):
        k = norm_meta_key(k)
        v = clean_meta_value(v)
        if v in ("", None, [], {}):
            return
        if k not in merged or merged.get(k) in ("", None, [], {}):
            merged[k] = v
            prov[k] = source

    for k, v in (meta or {}).items():
        if isinstance(v, (str, int, float, list)):
            set_meta(k, v, "embedded")
    # case metadata matching
    if case_meta:
        for key in (rel, path.name, Path(rel).stem, str(path.name).lower(), rel.lower()):
            if key in case_meta:
                cm = case_meta[key]
                if isinstance(cm, dict):
                    for k, v in cm.items():
                        if k in ("path", "file", "filename", "name", "id"):
                            continue
                        set_meta(k, v, "case.json")
                break
        else:
            for k, cm in case_meta.items():
                if isinstance(cm, dict) and (k == path.name or k.endswith("/" + path.name) or rel.endswith("/" + k) or rel == k):
                    for kk, vv in cm.items():
                        if kk in ("path", "file", "filename", "name", "id"):
                            continue
                        set_meta(kk, vv, "case.json")
                    break
    # filename inference (only fill missing)
    inferred = filename_inferred(path.name)
    for k, v in inferred.items():
        if k not in merged:
            merged[k] = clean_meta_value(v)
            prov[k] = "filename_inferred"
            rec["inferred"][k] = v
    # title fallback: first heading
    if "title" not in merged:
        for b in blocks:
            if b.get("kind") == "heading" and b.get("text"):
                merged["title"] = b["text"].strip()
                prov["title"] = "first_heading"
                break
    if "title" not in merged:
        merged["title"] = path.stem
        prov["title"] = "filename"
    rec["metadata"] = merged
    rec["metadata_provenance"] = prov
    rec["title"] = str(merged.get("title") or path.stem)
    if "doc_type" not in merged:
        merged["doc_type"] = guess_doc_type(typ, rel)
        prov["doc_type"] = "extension"
    if not rec["readable"]:
        rec["status"] = "inaccessible"
    elif rec["encrypted"] and text_chars == 0:
        rec["status"] = "inaccessible"
        rec["errors"].append("encrypted_pdf_no_text")
    elif typ == "pdf" and text_chars < 40:
        rec["status"] = "needs_ocr"
        rec["needs_ocr"] = True
        if "scanned_pdf_no_text_layer" not in rec["errors"]:
            rec["errors"].append("scanned_pdf_no_text_layer: text_chars=%d pages=%s" % (text_chars, rec.get("pages")))
    elif text_chars == 0:
        rec["status"] = "empty_text"
    elif any(e.startswith("unsupported") for e in rec["errors"]):
        rec["status"] = "unsupported"
    else:
        rec["status"] = "indexed"
    return rec, blocks, sidecar_used


def guess_doc_type(typ, rel):
    ext = Path(rel).suffix.lower()
    m = {
        "pdf": "pdf", "docx": "docx", "xlsx": "xlsx", "pptx": "pptx", "md": "markdown", "markdown": "markdown",
        "txt": "text", "csv": "csv", "tsv": "csv", "json": "json", "jsonl": "jsonl", "html": "html",
        "htm": "html", "xml": "xml", "tex": "tex", "yaml": "yaml", "yml": "yaml",
    }
    return m.get(ext.lstrip("."), typ)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--prefer-sidecar", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated relative paths to (re)extract")
    args = ap.parse_args()
    inp = Path(args.input)
    work = Path(args.work)
    (work / "library").mkdir(parents=True, exist_ok=True)
    manifest = read_json(work / "input_manifest.json", {}) or {}
    case_notes = read_json(work / "case_notes.json", {}) or {}
    env = read_json(work / "env_report.json", {}) or {}
    corpus = manifest.get("corpus_files") or []
    if args.only:
        wanted = set(x.strip() for x in args.only.split(",") if x.strip())
        corpus = [c for c in corpus if c in wanted]
    docs_meta = case_notes.get("docs_meta") or {}
    # optional agent-written metadata corrections: {path|basename: {field: value, "source": "..."}}
    overrides_raw = read_json(work / "metadata_overrides.json", {}) or {}
    overrides = {}
    if isinstance(overrides_raw, dict):
        for k, v in overrides_raw.items():
            if isinstance(v, dict):
                overrides[str(k)] = v
    elif isinstance(overrides_raw, list):
        for it in overrides_raw:
            if isinstance(it, dict) and (it.get("path") or it.get("file") or it.get("name")):
                overrides[str(it.get("path") or it.get("file") or it.get("name"))] = it
    # in --only mode, preserve every other document/block and its doc_id
    old_docs, old_blocks = [], []
    if args.only:
        old_docs_obj = read_json(work / "library" / "documents.json", {}) or {}
        old_docs = old_docs_obj.get("documents") or []
        old_blocks = read_jsonl(work / "library" / "blocks.jsonl")
    old_by_path = {d["path"]: d for d in old_docs}
    selected_ids = {old_by_path[r]["doc_id"] for r in corpus if r in old_by_path}
    next_id = 1
    for d in old_docs:
        m = re.match(r"D(\d+)$", d.get("doc_id") or "")
        if m:
            next_id = max(next_id, int(m.group(1)) + 1)
    docs, all_blocks = [d for d in old_docs if d["path"] not in set(corpus)], [b for b in old_blocks if b.get("doc_id") not in selected_ids]
    append_op(work, "extract", "start", "%d files" % len(corpus), "ok", "input=%s prefer_sidecar=%s" % (inp, args.prefer_sidecar))
    for i, rel in enumerate(corpus, start=1):
        p = inp / rel
        if rel in old_by_path:
            doc_id = old_by_path[rel]["doc_id"]
        else:
            doc_id = "D%03d" % (i if not args.only else next_id)
            next_id += 1
        rec, blocks, sidecar = extract_file(p, rel, work, env, args.prefer_sidecar, docs_meta)
        rec["doc_id"] = doc_id
        # apply agent-authored metadata overrides (documented provenance) before version grouping
        ov = None
        for key in (rel, p.name, Path(rel).stem, rel.lower()):
            if key in overrides:
                ov = overrides[key]
                break
        if ov:
            src = str(ov.get("source") or "metadata_overrides.json")
            for k, v in ov.items():
                if k in ("path", "file", "name", "source"):
                    continue
                kk = norm_meta_key(k)
                vv = clean_meta_value(v)
                if vv in ("", None, [], {}):
                    continue
                rec.setdefault("metadata", {})[kk] = vv
                rec.setdefault("metadata_provenance", {})[kk] = "metadata_overrides:" + src
                rec.setdefault("inferred", {}).pop(kk, None)
            rec["title"] = str((rec.get("metadata") or {}).get("title") or p.stem)
            rec["overrides_applied"] = list(ov.keys())
        rec["abs_path"] = str(p)
        rec["indexed_at"] = utcnow()
        # stable block ids
        for j, b in enumerate(blocks, start=1):
            b["block_id"] = "%s:b%04d" % (doc_id, j)
            b["doc_id"] = doc_id
            b["page"] = b.get("page")
            b["printed_page"] = b.get("printed_page")
            b["section"] = b.get("section") or "(root)"
            b["kind"] = b.get("kind") or "paragraph"
            b["text"] = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
            b.pop("level", None)
        blocks = [b for b in blocks if b["text"]]
        rec["blocks"] = len(blocks)
        rec["text_chars"] = sum(len(b["text"]) for b in blocks)
        docs.append(rec)
        all_blocks.extend(blocks)
        append_op(work, "extract", "index_document", rel, "ok" if rec["status"] in ("indexed", "needs_ocr") else "error",
                  "doc_id=%s type=%s status=%s blocks=%d chars=%d route=%s%s" %
                  (doc_id, rec.get("type"), rec["status"], rec["blocks"], rec["text_chars"],
                   rec.get("extraction_route"), (" sidecar=" + sidecar) if sidecar else ""))
        print("  [%s] %-7s %-9s blocks=%-4d chars=%-6d %s" % (doc_id, rec.get("type"), rec["status"], rec["blocks"],
                                                           rec["text_chars"], rel))
        for e in rec.get("errors") or []:
            print("        ! %s" % e)
    docs.sort(key=lambda d: d.get("doc_id") or "")
    all_blocks.sort(key=lambda b: (b.get("doc_id") or "", b.get("block_id") or ""))
    summary = {
        "files": len(docs),
        "indexed": sum(1 for d in docs if d["status"] == "indexed"),
        "needs_ocr": sum(1 for d in docs if d["status"] == "needs_ocr"),
        "inaccessible": sum(1 for d in docs if d["status"] == "inaccessible"),
        "parse_failed": sum(1 for d in docs if d["status"] == "parse_failed"),
        "empty_text": sum(1 for d in docs if d["status"] == "empty_text"),
        "unsupported": sum(1 for d in docs if d["status"] == "unsupported"),
        "blocks": len(all_blocks),
        "text_chars": sum(len(b["text"]) for b in all_blocks),
        "by_type": {},
    }
    for d in docs:
        summary["by_type"][d.get("type") or "unknown"] = summary["by_type"].get(d.get("type") or "unknown", 0) + 1
    write_json(work / "library" / "documents.json", {"generated_at": utcnow(), "case_id": manifest.get("case_id"),
                                                       "summary": summary, "documents": docs})
    write_jsonl(work / "library" / "blocks.jsonl", all_blocks)
    append_op(work, "extract", "finish", "library", "ok" if summary["indexed"] else "partial",
              json.dumps(summary, ensure_ascii=False))
    print("SUMMARY:", json.dumps(summary, ensure_ascii=False))
    print("WROTE:", work / "library" / "documents.json", "|", work / "library" / "blocks.jsonl")
    if summary["needs_ocr"] or any(d["status"] == "inaccessible" for d in docs):
        print("NOTE: see status/errors above. Use runtime pdf-text-tool / ocr-tool / pdf-render-tool and save sidecar "
              "text under <work>/sidecars/<sha256>.json, then re-run with --only <path> or full run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
