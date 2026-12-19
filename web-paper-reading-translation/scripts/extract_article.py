#!/usr/bin/env python3
"""Extract a clean, sectioned, block-anchored article from captured HTML / JATS XML.

Reads  <work>/sources/<id>.html (+ capture_meta.json, input_manifest.json, case_notes.json)
Writes <work>/document.json, <work>/sources/<id>.blocks.json, <work>/clean_article.md,
       <work>/translation_template.jsonl, <work>/terminology_candidates.json
       (appends <work>/operations.jsonl)

Guarantees:
  * body only: nav/footer/related/ads/scripts/forms removed; reference lists extracted as
    kind=reference (translatable=false) and excluded from translation;
  * headings build a section path; figure/table captions, footnotes, equations and lists kept;
  * inline sub/sup -> ~{...}~ / ^{...}^, math -> $...$, images -> [image: alt];
  * per-block DOM locator + text sha256; source HTML sha256 preserved;
  * honest page_state: complete / partial / abstract_only / paywall / login_required / blocked / empty.
"""
from __future__ import annotations

import argparse
import hashlib
import html as _html
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (append_op, norm_text, read_json, read_text, sha256_bytes, sha256_file, truncate, utcnow,
                      write_json, write_jsonl)  # noqa: E402

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
             "track", "wbr", "command", "keygen"}
REMOVE_TAGS = {"script", "style", "noscript", "template", "iframe", "svg", "canvas", "object", "embed",
               "form", "button", "select", "textarea", "input", "dialog", "nav", "footer"}
BAD_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "menubar", "menu"}
BAD_TOKEN_RE = re.compile(
    r"(?:^|[\s_\-])(?:site-header|site-footer|global-nav|main-nav|navbar|nav-?bar|menu|breadcrumb|related|"
    r"recommend|recommended|share|sharing|social|advert|advertisement|ads|ad-?slot|promo|newsletter|subscribe|"
    r"signin|login|cookie|consent|sidebar|widget|popup|modal|citation-tools|article-tools|toolbar|"
    r"right-rail|left-rail|toc|table-of-contents|paywall|access-options)(?:$|[\s_\-])", re.I)
REF_TOKEN_RE = re.compile(r"(?:^|[\s_\-])(?:references?|ref-?list|bibliography|works-cited|citation-list|"
                          r"article-references|reference-list|参考文献)(?:$|[\s_\-])", re.I)
FOOTNOTE_TOKEN_RE = re.compile(r"(?:^|[\s_\-])(?:footnotes?|endnotes?|notes?|fn)(?:$|[\s_\-])", re.I)
ABSTRACT_TOKEN_RE = re.compile(r"(?:^|[\s_\-])(?:abstract|summary|摘要)(?:$|[\s_\-])", re.I)
MATH_TOKEN_RE = re.compile(r"(?:^|[\s_\-])(?:math|equation|formula|katex|mathjax)(?:$|[\s_\-])", re.I)
CAPTION_TOKEN_RE = re.compile(r"(?:^|[\s_\-])(?:figcaption|figure-caption|fig-caption|table-caption|tablecap|caption|图注|表注)(?:$|[\s_\-])", re.I)
CONTENT_HINT_RE = re.compile(r"(?:article-?body|article-?content|article-?text|full-?text|fulltext|post-?content|"
                             r"entry-?content|content-?body|main-?content|articleContent|body-?text|paper-?body|"
                             r"jats-?body|文章正文)", re.I)

LEVEL_PREFIX = {"heading": "h", "paragraph": "p", "figure_caption": "fig", "table_caption": "tab", "table": "tbl",
                "equation": "eq", "list_item": "li", "footnote": "fn", "reference": "ref", "quote": "q"}


def sha_text(s):
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.parent = parent

    def get(self, k, default=""):
        return self.attrs.get(k, default) or default

    def tokens(self):
        s = (self.get("class") + " " + self.get("id") + " " + self.get("role") + " " + self.get("itemtype") + " " +
             self.get("itemprop") + " " + self.get("aria-label"))
        s = urllib.parse.unquote(s).lower()
        return re.sub(r"\s+", " ", s).strip()

    def text_content(self):
        out = []

        def walk(n):
            if isinstance(n, str):
                out.append(n)
            else:
                if n.tag in ("script", "style", "noscript", "template"):
                    return
                for c in n.children:
                    walk(c)
        walk(self)
        return "".join(out)


class DomBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        node = Node(tag, {str(k).lower(): (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        node = Node(tag, {str(k).lower(): (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def parse_html_tree(html_text):
    b = DomBuilder()
    try:
        b.feed(html_text)
        b.close()
    except Exception:
        pass
    return b.root


def iter_nodes(node):
    yield node
    for c in node.children:
        if isinstance(c, Node):
            yield from iter_nodes(c)


def find_first(root, tag):
    for n in iter_nodes(root):
        if n.tag == tag:
            return n
    return None


def find_all(root, tag):
    return [n for n in iter_nodes(root) if n.tag == tag]


def attr_str(n):
    return n.tokens()


def is_hidden_node(n):
    if n.tag in REMOVE_TAGS:
        return True
    toks = attr_str(n)
    if n.get("role").lower() in BAD_ROLES:
        return True
    if n.get("aria-hidden", "").lower() == "true":
        return True
    if n.get("hidden") is not None and n.attrs.get("hidden") in ("", "hidden", "true"):
        return True
    if n.get("style", "").replace(" ", "").lower() in ("display:none", "visibility:hidden", "display:none;"):
        return True
    if BAD_TOKEN_RE.search(toks):
        return True
    if n.tag == "aside" and not FOOTNOTE_TOKEN_RE.search(toks):
        return True
    return False


def sanitize(node):
    """Recursively drop hidden/nav/advert/related nodes from the DOM."""
    kept = []
    for c in node.children:
        if isinstance(c, Node):
            if is_hidden_node(c):
                continue
            sanitize(c)
            kept.append(c)
        else:
            kept.append(c)
    node.children = kept
    return node


def math_to_text(node, display=False):
    alt = (node.get("alttext") or node.get("alt") or "").strip()
    tex = ""
    if not alt:
        for n in iter_nodes(node):
            if n.tag == "annotation":
                enc = n.get("encoding").lower()
                if "tex" in enc:
                    tex = n.text_content().strip()
                    break
    if not tex and not alt:
        # MathML text content (concatenate tokens, keep spaces around operators)
        parts = []

        def walk(n, depth=0):
            if isinstance(n, str):
                t = re.sub(r"\s+", " ", n).strip()
                if t:
                    parts.append(t)
            else:
                for c in n.children:
                    walk(c, depth + 1)
        for c in node.children:
            walk(c)
        tex = " ".join(parts)
        tex = re.sub(r"\s+", " ", tex).strip()
    body = alt or tex
    body = body.strip()
    if display:
        return "$$" + body + "$$"
    return "$" + body + "$"


def inline_text(node, _depth=0):
    """Serialize inline content: sub/sup markers, math $...$, image alt, link text."""
    if isinstance(node, str):
        return node
    if _depth > 40:
        return ""
    out = []

    def walk(n):
        if isinstance(n, str):
            out.append(n)
            return
        tag = n.tag
        if tag in ("script", "style", "noscript", "template", "svg", "button", "nav"):
            return
        if tag == "math":
            out.append(math_to_text(n))
            return
        if tag in ("sub", "sup"):
            inner = "".join(inline_text(c, _depth + 1) for c in n.children if not isinstance(c, str) or True)
            inner = re.sub(r"\s+", " ", inner).strip()
            if inner:
                out.append(("~{%s}~" if tag == "sub" else "^{%s}^") % inner)
            return
        if tag == "br":
            out.append(" ")
            return
        if tag == "img":
            alt = (n.get("alt") or n.get("title") or "").strip()
            if alt:
                out.append("[image: %s]" % re.sub(r"\s+", " ", alt))
            return
        if tag == "a":
            inner = "".join(inline_text(c, _depth + 1) for c in n.children)
            out.append(inner)
            return
        out.append("".join(inline_text(c, _depth + 1) for c in n.children))

    for c in node.children:
        walk(c)
    text = "".join(out)
    text = re.sub(r"[ \t\r\n\f\v]+", " ", text)
    text = re.sub(r"\s+([,.;:!?%)\]])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    return text.strip()


def has_block_child(node):
    for n in iter_nodes(node):
        if n is node:
            continue
        if n.tag in ("p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "figure", "figcaption",
                     "blockquote", "section", "article", "div"):
            return True
    return False


def node_score(node):
    ps = [p for p in iter_nodes(node) if p.tag == "p"]
    if not ps:
        return 0.0
    ptext = sum(len(p.text_content()) for p in ps)
    link_text = sum(len(a.text_content()) for a in iter_nodes(node) if a.tag == "a")
    tags = set(n.tag for n in iter_nodes(node))
    bonus = 0.0
    toks = attr_str(node)
    if node.tag == "article":
        bonus += 500
    if node.tag == "main":
        bonus += 300
    if node.get("role").lower() == "main":
        bonus += 300
    if "scholarlyarticle" in node.get("itemtype").lower():
        bonus += 400
    if CONTENT_HINT_RE.search(toks):
        bonus += 300
    return ptext - 0.7 * link_text + bonus + (60 if "h1" in tags else 0)


def choose_root(doc_root):
    body = find_first(doc_root, "body") or doc_root
    # explicit candidates
    best, best_score = body, -1.0
    for n in iter_nodes(body):
        if n.tag in ("article", "main", "div", "section", "td") or n.get("role").lower() == "main" \
                or "scholarlyarticle" in n.get("itemtype").lower():
            sc = node_score(n)
            if sc > best_score:
                best, best_score = n, sc
    if best_score < 120:
        # fall back to body but try to strip nav-ish children already sanitized
        best = body
    return best


# --------------------------------------------------------------------------- #
# section tracking
# --------------------------------------------------------------------------- #

class Sections:
    def __init__(self, initial="(root)"):
        self.stack = []
        self.initial = initial

    def heading(self, text, level=1):
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return self.path
        level = max(1, min(6, int(level or 1)))
        self.stack = [(l, t) for (l, t) in self.stack if l < level]
        self.stack.append((level, text))
        return self.path

    @property
    def path(self):
        return " > ".join(t for _, t in self.stack) or self.initial


def dom_path(node, root):
    parts = []
    n = node
    while n is not None and n is not root:
        parent = n.parent
        if parent is None:
            break
        same = [c for c in parent.children if isinstance(c, Node) and c.tag == n.tag]
        idx = same.index(n) + 1 if n in same else 1
        parts.append("%s[%d]" % (n.tag, idx))
        n = parent
    parts.reverse()
    return (root.tag + " > " if root.tag not in ("#document",) else "") + " > ".join(parts)


def locator(node, root, source_html_sha):
    return {
        "dom_path": dom_path(node, root) if node is not None else "",
        "tag": node.tag if node is not None else "",
        "element_id": (node.get("id") if node is not None else "")[:80],
        "element_class": (node.get("class") if node is not None else "")[:160],
        "html_sha256": source_html_sha,
    }


def collect_blocks(root, source_id, source_html_sha, section_initial="(root)"):
    blocks = []
    counters = {}
    sec = Sections(section_initial)
    src_prefix = source_id + "-"

    def add(kind, text, node, translatable=True, level=None, extra=None):
        if kind == "table":
            text = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in str(text or "").splitlines() if ln.strip())
        else:
            text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return None
        counters[kind] = counters.get(kind, 0) + 1
        prefix = LEVEL_PREFIX.get(kind, "b")
        b = {
            "block_id": "%s%s%03d" % (src_prefix, prefix, counters[kind]),
            "source_id": source_id, "order": len(blocks) + 1, "kind": kind, "text": text,
            "section": sec.path, "translatable": bool(translatable),
            "level": level, "text_sha256": sha_text(text),
            "locator": locator(node, root, source_html_sha),
        }
        if extra:
            b.update(extra)
        blocks.append(b)
        return b

    def caption_kind(node):
        # figcaption or caption; caption inside table -> table_caption
        n = node
        while n is not None:
            if n.tag == "figcaption":
                return "figure_caption"
            if n.tag == "caption":
                return "table_caption"
            if n.tag == "figure":
                return "figure_caption"
            if n.tag == "table":
                return "table_caption"
            n = n.parent
        return "figure_caption"

    def table_text(tbl):
        rows = []
        for tr in iter_nodes(tbl):
            if tr.tag == "tr":
                cells = []
                for td in tr.children:
                    if isinstance(td, Node) and td.tag in ("td", "th"):
                        cells.append(re.sub(r"\s+", " ", inline_text(td)).strip())
                if any(cells):
                    rows.append(" | ".join(cells))
        return "\n".join(rows)

    def is_ref_section(node):
        return bool(REF_TOKEN_RE.search(attr_str(node)))

    def walk(el, in_ref=False):
        for ch in list(el.children):
            if not isinstance(ch, Node):
                continue
            if is_hidden_node(ch):
                continue
            tag = ch.tag
            if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                text = inline_text(ch)
                if not text:
                    continue
                lvl = int(tag[1])
                if in_ref or is_ref_section(ch):
                    sec.heading(text, lvl)
                    add("reference", text, ch, translatable=False)
                    continue
                sec.heading(text, lvl)
                add("heading", text, ch, translatable=True, level=lvl)
            elif tag == "p":
                text = inline_text(ch)
                if not text:
                    continue
                if in_ref:
                    add("reference", text, ch, translatable=False)
                else:
                    kind = "footnote" if any(FOOTNOTE_TOKEN_RE.search(attr_str(a)) for a in ancestors(ch, root)) else "paragraph"
                    add(kind, text, ch, translatable=True)
            elif tag in ("figcaption", "caption"):
                add(caption_kind(ch), inline_text(ch), ch, translatable=True)
            elif tag == "table":
                caps = [c for c in iter_nodes(ch) if c.tag == "caption"]
                for capnode in caps[:1]:
                    capt = inline_text(capnode)
                    if capt:
                        add("table_caption", capt, capnode, translatable=True)
                txt = table_text(ch)
                if txt:
                    add("table", txt, ch, translatable=False, extra={"rows": len(txt.splitlines())})
            elif tag in ("ul", "ol"):
                for li in ch.children:
                    if not isinstance(li, Node) or li.tag != "li":
                        continue
                    # text excluding nested lists
                    nested = [c for c in li.children if isinstance(c, Node) and c.tag in ("ul", "ol")]
                    if nested:
                        clone = Node("li", {}, li)
                        clone.children = [c for c in li.children if c not in nested]
                        text = inline_text(clone)
                    else:
                        text = inline_text(li)
                    if in_ref or is_ref_section(ch):
                        if text:
                            add("reference", text, li, translatable=False)
                    elif text:
                        add("list_item", text, li, translatable=True)
                    for nl in nested:
                        walk(nl, in_ref)
            elif tag == "blockquote":
                add("quote", inline_text(ch), ch, translatable=True)
            elif tag == "pre":
                add("paragraph", inline_text(ch), ch, translatable=True)
            elif tag == "figure":
                walk(ch, in_ref)
            elif tag == "math":
                # display math at block level
                add("equation", math_to_text(ch, display=True), ch, translatable=False)
            elif tag in ("div", "section", "main", "article", "body", "header", "span", "td", "center"):
                toks = attr_str(ch)
                # display math container
                math_children = [c for c in ch.children if isinstance(c, Node) and c.tag == "math"]
                if MATH_TOKEN_RE.search(toks) and math_children and len(ch.text_content()) < 500:
                    for mc in math_children:
                        add("equation", math_to_text(mc, display=True), ch, translatable=False)
                    continue
                ref_here = in_ref or is_ref_section(ch)
                # abstract section heading marker: if class abstract and has no heading, set section
                if ABSTRACT_TOKEN_RE.search(toks) and not any(isinstance(c, Node) and c.tag in ("h1", "h2", "h3", "h4", "h5", "h6") for c in ch.children):
                    save = list(sec.stack)
                    sec.heading("Abstract", max(1, (sec.stack[-1][0] + 1) if sec.stack else 1))
                    walk(ch, ref_here)
                    sec.stack = save
                    continue
                walk(ch, ref_here)
            elif tag == "dl":
                for c in ch.children:
                    if isinstance(c, Node) and c.tag in ("dt", "dd"):
                        txt = inline_text(c)
                        if txt:
                            add("list_item", txt, c, translatable=True)
            elif tag in ("br", "hr", "img", "source", "picture"):
                continue
            elif tag in ("summary", "details", "title"):
                continue
            else:
                if has_block_child(ch):
                    walk(ch, in_ref)
                else:
                    text = inline_text(ch)
                    if text:
                        add("footnote" if FOOTNOTE_TOKEN_RE.search(attr_str(ch)) else "paragraph", text, ch, translatable=True)

    walk(root, False)
    return blocks


def ancestors(node, root):
    out = []
    n = node
    while n is not None and n is not root:
        out.append(n)
        n = n.parent
    return out


# --------------------------------------------------------------------------- #
# metadata
# --------------------------------------------------------------------------- #


def parse_json_ld(html_text):
    out = {}
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html_text, re.S | re.I):
        raw = m.group(1).strip()
        try:
            obj = json.loads(raw)
        except Exception:
            try:
                obj = json.loads(raw.replace("&quot;", '"'))
            except Exception:
                continue
        items = obj if isinstance(obj, list) else [obj]
        for it in items:
            if isinstance(it, dict) and "@graph" in it and isinstance(it["@graph"], list):
                items.extend(it["@graph"])
        for it in items:
            if not isinstance(it, dict):
                continue
            typ = it.get("@type")
            types = typ if isinstance(typ, list) else [typ]
            types = [str(t).lower() for t in types]
            if any(t in ("scholarlyarticle", "article", "newsarticle", "medicalwebpage", "report") for t in types):
                for k, v in it.items():
                    out.setdefault(k, v)
    return out


def extract_metadata(html_text, root, blocks):
    meta = {}

    def put(k, v):
        if v in (None, "", [], {}):
            return
        if k not in meta or meta.get(k) in (None, "", [], {}):
            meta[k] = v

    # meta tags
    for tag in find_all(root, "meta") + find_all(root, "META"):
        name = (tag.get("name") or tag.get("property") or tag.get("itemprop") or "").lower()
        content = (tag.get("content") or "").strip()
        if not content:
            continue
        if name in ("citation_title", "dc.title", "og:title", "twitter:title"):
            put("title", content)
        elif name in ("citation_author", "author", "dc.creator", "article:author"):
            if "authors" not in meta:
                meta["authors"] = []
            if content not in meta["authors"]:
                meta["authors"].append(content)
        elif name in ("citation_journal_title", "citation_journal_abbrev", "dc.source", "og:site_name"):
            if name != "og:site_name":
                put("journal", content)
        elif name in ("citation_publication_date", "citation_date", "dc.date", "article:published_time",
                      "prism.publicationDate", "citation_online_date"):
            m = re.search(r"(19|20)\d{2}", content)
            if m:
                put("year", m.group(0))
                put("published_date", content)
        elif name in ("citation_doi", "dc.identifier", "prism.doi"):
            m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", content)
            if m:
                put("doi", m.group(0).rstrip(".,;"))
        elif name in ("citation_volume", "prism.volume"):
            put("volume", content)
        elif name in ("citation_firstpage", "citation_lastpage", "citation_pages"):
            put("pages", content if "pages" not in meta else str(meta.get("pages")) + "-" + content)
        elif name in ("citation_license", "dc.rights", "license"):
            put("license", content)
        elif name in ("citation_pdf_url", "citation_fulltext_html_url"):
            put("fulltext_url", content)
        elif name in ("description", "dc.description", "og:description", "twitter:description"):
            put("abstract_meta", content)
    for link in find_all(root, "link"):
        rel = link.get("rel").lower()
        if rel == "canonical" and link.get("href"):
            put("url", link.get("href"))
        elif "license" in rel and link.get("href"):
            put("license_url", link.get("href"))
    # JSON-LD
    ld = parse_json_ld(html_text)
    if ld:
        put("title_ld", ld.get("headline") or ld.get("name"))
        auth = ld.get("author")
        if isinstance(auth, dict):
            auth = [auth]
        if isinstance(auth, list):
            names = []
            for a in auth:
                if isinstance(a, dict) and a.get("name"):
                    names.append(str(a["name"]))
                elif isinstance(a, str):
                    names.append(a)
            if names and "authors_ld" not in meta:
                meta["authors_ld"] = names
        dp = ld.get("datePublished") or ld.get("dateCreated")
        if isinstance(dp, str):
            m = re.search(r"(19|20)\d{2}", dp)
            if m:
                put("year_ld", m.group(0))
                put("published_date", dp)
        ip = ld.get("isPartOf")
        if isinstance(ip, dict) and ip.get("name"):
            put("journal_ld", ip.get("name"))
        elif isinstance(ip, list) and ip and isinstance(ip[0], dict):
            put("journal_ld", ip[0].get("name"))
        doi = ld.get("doi") or ld.get("identifier")
        if isinstance(doi, str):
            m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", doi)
            if m:
                put("doi_ld", m.group(0).rstrip(".,;"))
        desc = ld.get("description")
        if isinstance(desc, str):
            put("abstract_ld", desc)
    # h1
    h1s = [b["text"] for b in blocks if b["kind"] == "heading" and b.get("level") == 1]
    if h1s:
        put("h1", h1s[0])
    # title element
    t = find_first(root, "title")
    if t is not None:
        put("title_tag", re.sub(r"\s+", " ", t.text_content()).strip())
    # time element
    tm = find_first(root, "time")
    if tm is not None:
        dt = tm.get("datetime") or tm.text_content()
        m = re.search(r"(19|20)\d{2}", dt or "")
        if m:
            put("year_time", m.group(0))
            put("published_date_alt", dt.strip()[:40])
    # abstract blocks
    abs_text = " ".join(b["text"] for b in blocks if "abstract" in (b.get("section") or "").lower() and b["kind"] == "paragraph")
    if abs_text:
        put("abstract", abs_text[:4000])
    # canonical title decision
    title = meta.get("title") or meta.get("title_ld") or meta.get("h1") or meta.get("title_tag") or ""
    # strip site suffix from <title>
    if title and meta.get("title") is None and meta.get("title_tag"):
        title = re.split(r"\s[|\-–—]\s", title)[0].strip()
    authors = meta.get("authors") or meta.get("authors_ld") or []
    result = {
        "title": title,
        "authors": authors,
        "journal": meta.get("journal") or meta.get("journal_ld") or "",
        "year": meta.get("year") or meta.get("year_ld") or meta.get("year_time") or "",
        "doi": meta.get("doi") or meta.get("doi_ld") or "",
        "volume": meta.get("volume") or "",
        "pages": meta.get("pages") or "",
        "license": meta.get("license") or meta.get("license_url") or "",
        "url": meta.get("url") or "",
        "abstract": meta.get("abstract") or meta.get("abstract_meta") or meta.get("abstract_ld") or "",
        "published_date": meta.get("published_date") or meta.get("published_date_alt") or "",
        "raw": meta,
    }
    # conflicts
    conflicts = []
    for a, b, label in ((meta.get("title"), meta.get("title_ld"), "title(meta vs json-ld)"),
                        (meta.get("title_ld"), meta.get("h1"), "title(json-ld vs h1)"),
                        (meta.get("year"), meta.get("year_ld"), "year(meta vs json-ld)"),
                        (meta.get("journal"), meta.get("journal_ld"), "journal(meta vs json-ld)"),
                        (meta.get("doi"), meta.get("doi_ld"), "doi(meta vs json-ld)")):
        if a and b and norm_text(str(a)).lower() != norm_text(str(b)).lower():
            conflicts.append({"field": label, "values": [str(a)[:200], str(b)[:200]]})
    return result, conflicts


# --------------------------------------------------------------------------- #
# JATS XML
# --------------------------------------------------------------------------- #


def local(tag):
    return tag.split("}")[-1].lower() if isinstance(tag, str) else ""


def jats_inline(el):
    """Serialize a JATS element's inline content (text + sub/sup/math/xref)."""
    out = []

    def formula_tex(e):
        for d in e.iter():
            if local(d.tag) == "tex-math" and (d.text or "").strip():
                return d.text.strip()
        for d in e.iter():
            if local(d.tag) == "math":
                return "".join(d.itertext()).strip()
        return ""

    def walk(e, top=False):
        if e.text:
            out.append(e.text)
        for c in list(e):
            tag = local(c.tag)
            tail = c.tail or ""
            if tag == "sub":
                out.append("~{%s}~" % "".join(c.itertext()).strip())
                out.append(tail)
                continue
            if tag == "sup":
                out.append("^{%s}^" % "".join(c.itertext()).strip())
                out.append(tail)
                continue
            if tag in ("inline-formula", "disp-formula"):
                tex = formula_tex(c)
                if tex:
                    out.append("$" + tex + "$")
                else:
                    walk(c)
                out.append(tail)
                continue
            if tag in ("xref", "ext-link", "uri", "email"):
                txt = "".join(c.itertext()).strip()
                if txt:
                    out.append(txt)
                out.append(tail)
                continue
            if tag == "break":
                out.append(" ")
                out.append(tail)
                continue
            walk(c)
            out.append(tail)

    walk(el)
    text = "".join(out)
    text = re.sub(r"[ \t\r\n\f\v]+", " ", text)
    text = re.sub(r"\s+([,.;:!?%)\]])", r"\1", text)
    return text.strip()


def extract_jats(xml_text, source_id, source_html_sha):
    blocks = []
    counters = {}
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))
    except Exception as e:
        return None, None, [], ["jats_parse_failed: %s" % e]
    meta = {}
    title_el = next((e for e in root.iter() if local(e.tag) == "article-title"), None)
    if title_el is not None:
        meta["title"] = "".join(title_el.itertext()).strip()
    authors = []
    for c in root.iter():
        if local(c.tag) == "contrib" and (c.get("contrib-type") or "author") == "author":
            surname = next((e for e in c.iter() if local(e.tag) == "surname"), None)
            given = next((e for e in c.iter() if local(e.tag) == "given-names"), None)
            nm = " ".join(x for x in [(given.text if given is not None else ""), (surname.text if surname is not None else "")] if x).strip()
            if nm:
                authors.append(nm)
    if authors:
        meta["authors"] = authors
    jt = next((e for e in root.iter() if local(e.tag) == "journal-title"), None)
    if jt is not None:
        meta["journal"] = "".join(jt.itertext()).strip()
    for e in root.iter():
        t = local(e.tag)
        if t == "pub-date" and "year" not in meta:
            y = next((x for x in e.iter() if local(x.tag) == "year"), None)
            if y is not None and (y.text or "").strip():
                meta["year"] = y.text.strip()
        elif t == "article-id" and (e.get("pub-id-type") or "") == "doi":
            meta["doi"] = (e.text or "").strip()
    sec = Sections("(root)")

    def add(kind, text, node=None, translatable=True, level=None):
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return
        counters[kind] = counters.get(kind, 0) + 1
        blocks.append({
            "block_id": "%s-%s%03d" % (source_id, LEVEL_PREFIX.get(kind, "b"), counters[kind]),
            "source_id": source_id, "order": len(blocks) + 1, "kind": kind, "text": text,
            "section": sec.path, "translatable": bool(translatable), "level": level, "text_sha256": sha_text(text),
            "locator": {"dom_path": "jats:" + (node.tag if node is not None else ""), "tag": local(node.tag) if node is not None else "",
                        "html_sha256": source_html_sha},
        })

    body = next((e for e in root.iter() if local(e.tag) == "body"), None)
    back = next((e for e in root.iter() if local(e.tag) == "back"), None)

    def walk(e, depth=0, in_ref=False):
        for c in list(e):
            t = local(c.tag)
            if t == "sec":
                title = next((x for x in c if local(x.tag) == "title"), None)
                if title is not None:
                    txt = jats_inline(title)
                    sec.heading(txt, 2 + depth)
                    add("heading", txt, title, True, 2 + depth)
                for ch in list(c):
                    if local(ch.tag) == "title":
                        continue
                    walk_one(ch, depth + 1, in_ref, c)
            elif t == "ref-list":
                for ref in c.iter():
                    if local(ref.tag) == "ref":
                        txt = jats_inline(ref)
                        if txt:
                            add("reference", txt, ref, False)
            elif t == "title":
                continue
            else:
                walk_one(c, depth, in_ref, e)

    def walk_one(el, depth, in_ref, parent):
        t = local(el.tag)
        if t == "p":
            add("reference" if in_ref else "paragraph", jats_inline(el), el, not in_ref)
        elif t in ("fig",):
            label = next((x for x in el if local(x.tag) == "label"), None)
            cap = next((x for x in el if local(x.tag) == "caption"), None)
            txt = " ".join(x for x in [("".join(label.itertext()).strip() if label is not None else ""),
                                        jats_inline(cap) if cap is not None else ""] if x).strip()
            if txt:
                add("figure_caption", txt, el, True)
        elif t in ("table-wrap",):
            label = next((x for x in el if local(x.tag) == "label"), None)
            cap = next((x for x in el if local(x.tag) == "caption"), None)
            txt = " ".join(x for x in [("".join(label.itertext()).strip() if label is not None else ""),
                                        jats_inline(cap) if cap is not None else ""] if x).strip()
            if txt:
                add("table_caption", txt, el, True)
            rows = []
            for tr in el.iter():
                if local(tr.tag) == "tr":
                    cells = [" ".join("".join(td.itertext()).split()) for td in tr if local(td.tag) in ("td", "th")]
                    if any(cells):
                        rows.append(" | ".join(cells))
            if rows:
                add("table", "\n".join(rows), el, False)
        elif t in ("disp-formula",):
            tex = ""
            for d in el.iter():
                if local(d.tag) == "tex-math" and (d.text or "").strip():
                    tex = d.text.strip()
                    break
            if not tex:
                mm = next((d for d in el.iter() if local(d.tag) == "math"), None)
                if mm is not None:
                    tex = "".join(mm.itertext()).strip()
            if not tex:
                tex = "".join(el.itertext()).strip()
            add("equation", "$$" + tex + "$$", el, False)
        elif t == "list":
            for li in el:
                if local(li.tag) == "list-item":
                    add("list_item", jats_inline(li), li, True)
        elif t in ("sec", "body", "back", "fig-group", "app-group", "supplementary-material"):
            walk(el, depth, in_ref)
        elif t == "notes":
            for c in list(el):
                add("footnote", jats_inline(c), c, True)
        elif t == "title":
            return
        else:
            if any(local(c.tag) in ("sec", "p", "fig", "table-wrap", "list", "disp-formula") for c in list(el)):
                walk(el, depth, in_ref)

    if body is not None:
        walk(body, 0, False)
    ref_count = 0
    if back is not None:
        for c in list(back):
            if local(c.tag) == "ref-list":
                for ref in c.iter():
                    if local(ref.tag) == "ref":
                        txt = jats_inline(ref)
                        if txt:
                            add("reference", txt, ref, False)
                            ref_count += 1
            elif local(c.tag) == "sec":
                walk(back, 0, True)
    return blocks, meta, [], []


# --------------------------------------------------------------------------- #
# page state + assembly
# --------------------------------------------------------------------------- #


def page_state_from(capture, blocks, meta):
    hints = capture.get("access_hints") or {}
    translatable = [b for b in blocks if b.get("translatable")]
    pblocks = [b for b in translatable if b["kind"] in ("paragraph", "list_item", "quote")]
    chars = sum(len(b["text"]) for b in translatable)
    abs_blocks = [p for p in pblocks if "abstract" in (p.get("section") or "").lower() or "摘要" in (p.get("section") or "")]
    non_abs = [p for p in pblocks if p not in abs_blocks]
    if capture.get("http_status") in (401, 403, 451):
        return "login_required" if capture.get("http_status") == 401 else "blocked", "http_%s" % capture.get("http_status")
    if hints.get("blocked") and chars < 400:
        return "blocked", "block_hints:" + ",".join(hints["blocked"][:3])
    if hints.get("login") and chars < 1500:
        return "login_required", "login_hints:" + ",".join(hints["login"][:3])
    if hints.get("paywall") and chars < 2500:
        if abs_blocks and len(non_abs) <= 1:
            return "abstract_only", "paywall_hints_with_abstract:" + ",".join(hints["paywall"][:3])
        return "paywall", "paywall_hints:" + ",".join(hints["paywall"][:3])
    if abs_blocks and len(non_abs) == 0 and chars < 2500:
        return "abstract_only", "only_abstract_section_present"
    if chars < 200 or len(pblocks) == 0:
        if hints.get("empty"):
            return "empty", "js_required_hint"
        return "empty", "too_little_text_after_cleaning"
    if len(pblocks) < 2:
        return "partial", "few_paragraphs"
    return "complete", "ok"


def auto_terminology(blocks, case_glossary):
    entries = []
    seen = set()
    for g in case_glossary or []:
        src = str(g.get("source") or "").strip()
        tgt = str(g.get("target") or "").strip()
        if not src:
            continue
        key = src.lower()
        if key in seen:
            continue
        seen.add(key)
        first = next((b["block_id"] for b in blocks if b.get("translatable") and src.lower() in b["text"].lower()), None)
        entries.append({"source": src, "target": tgt, "required": bool(g.get("required", True)),
                        "aliases": g.get("aliases") if isinstance(g.get("aliases"), list) else [],
                        "category": g.get("category") or "case-glossary", "first_block": first,
                        "definition_block": g.get("definition_block"), "notes": g.get("notes")})
    text_all = "\n".join(b["text"] for b in blocks if b.get("translatable"))
    # abbreviations: "Full Name (ABC)" within a single block (capitalised words only)
    for b in blocks:
        if not b.get("translatable"):
            continue
        for m in re.finditer(r"([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,4})\s*\(([A-Z][A-Z0-9\-]{1,9})\)", b["text"]):
            full, abbr = m.group(1).strip(), m.group(2).strip()
            if len(full) < 3:
                continue
            for src, kind in ((full, "full-name"), (abbr, "abbreviation")):
                if src.lower() in seen:
                    continue
                seen.add(src.lower())
                first = next((x["block_id"] for x in blocks if x.get("translatable") and src in x["text"]), None)
                entries.append({"source": src, "target": "", "required": kind == "abbreviation",
                                "aliases": [abbr] if kind == "full-name" else [full], "category": kind,
                                "first_block": first, "count": text_all.count(src)})
    # frequent capitalized multiword phrases
    counts = {}
    for m in re.finditer(r"\b([A-Z][a-zA-Z\-]+(?:\s+[A-Z][a-zA-Z\-]+){1,3})\b", text_all):
        p = m.group(1)
        counts[p] = counts.get(p, 0) + 1
    for p, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:30]:
        if c < 2 or p.lower() in seen or len(p) > 60:
            continue
        seen.add(p.lower())
        first = next((b["block_id"] for b in blocks if b.get("translatable") and p in b["text"]), None)
        entries.append({"source": p, "target": "", "required": False, "aliases": [], "category": "term",
                        "first_block": first, "count": c})
    # defined terms
    for m in re.finditer(r"(?:called|termed|referred to as|known as)\s+(?:the\s+)?[\"“]?([A-Za-z][A-Za-z0-9\- ]{2,50})[\"”]", text_all):
        p = m.group(1).strip()
        if p.lower() in seen:
            continue
        seen.add(p.lower())
        first = next((b["block_id"] for b in blocks if b.get("translatable") and p in b["text"]), None)
        entries.append({"source": p, "target": "", "required": False, "aliases": [], "category": "defined-term",
                        "first_block": first, "count": text_all.count(p)})
    return entries


def clean_markdown(source_id, blocks, meta):
    L = []
    add = L.append
    add("# " + (meta.get("title") or ("Source " + source_id)))
    add("")
    if meta.get("authors"):
        add("- **Authors**: " + "; ".join(meta["authors"]))
    if meta.get("journal"):
        add("- **Journal**: " + str(meta["journal"]))
    if meta.get("year"):
        add("- **Year**: " + str(meta["year"]))
    if meta.get("doi"):
        add("- **DOI**: " + str(meta["doi"]))
    if meta.get("url"):
        add("- **URL**: " + str(meta["url"]))
    add("")
    for b in blocks:
        k = b["kind"]
        if k == "heading":
            lvl = max(1, min(6, int(b.get("level") or 2)))
            add("#" * min(6, lvl + 1) + " " + b["text"])
            add("")
        elif k in ("figure_caption", "table_caption"):
            add("**%s** `[%s]`" % (b["text"], b["block_id"]))
            add("")
        elif k == "table":
            add("```text")
            add(b["text"])
            add("```")
            add("")
        elif k == "equation":
            add(b["text"])
            add("")
        elif k == "reference":
            add("- " + b["text"])
        elif k == "list_item":
            add("- " + b["text"])
        elif k == "footnote":
            add("> [footnote] " + b["text"])
            add("")
        elif k == "quote":
            add("> " + b["text"])
            add("")
        else:
            add(b["text"])
            add("")
    return "\n".join(L).strip() + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = Path(args.work)
    manifest = read_json(work / "input_manifest.json", {}) or {}
    capture = read_json(work / "capture_meta.json", {}) or {}
    notes = read_json(work / "case_notes.json", {}) or {}
    caps = {c["source_id"]: c for c in capture.get("sources") or []}
    sources = manifest.get("sources") or []
    if not sources:
        print("ERROR: no sources in input_manifest.json")
        return 2
    all_blocks, src_records, warnings, metadata_conflicts = [], [], [], []
    primary_meta = None
    for src in sources:
        sid = src.get("id") or "S1"
        cap = caps.get(sid) or {}
        if not cap.get("html_sha256"):
            warnings.append("source %s has no captured HTML: %s" % (sid, cap.get("errors")))
            src_records.append({"source_id": sid, "capture": cap, "status": "no_html", "blocks": 0})
            continue
        html_path = Path(cap.get("html_file") or (work / "sources" / (sid + ".html")))
        if not html_path.exists():
            warnings.append("source %s html file missing: %s" % (sid, html_path))
            continue
        raw_bytes = html_path.read_bytes()
        html_text = None
        for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
            try:
                html_text = raw_bytes.decode(enc)
                break
            except Exception:
                continue
        if html_text is None:
            html_text = raw_bytes.decode("utf-8", "replace")
        src_sha = sha256_bytes(raw_bytes)
        is_xml = html_text.lstrip().startswith("<?xml") or re.match(r"\s*<(article|jats:article|pmc-articleset)\b", html_text[:3000]) is not None
        blocks, meta, conf, errs = [], {}, [], []
        if is_xml:
            blocks, meta, conf, errs = extract_jats(html_text, sid, src_sha)
            if blocks is None:
                errs = errs or ["jats_parse_failed"]
                blocks = []
            if not meta:
                meta = {}
        if not blocks:
            root = sanitize(parse_html_tree(html_text))
            chosen = choose_root(root)
            blocks = collect_blocks(chosen, sid, src_sha)
            meta, conf = extract_metadata(html_text, root, blocks)
        else:
            meta = meta or {}
            conf = conf or []
        warnings.extend(errs)
        state, why = page_state_from(cap, blocks, meta or {})
        src_records.append({"source_id": sid, "capture": cap, "status": "extracted", "blocks": len(blocks),
                            "page_state": state, "page_state_reason": why, "metadata": meta,
                            "html_sha256": src_sha, "is_xml": is_xml})
        all_blocks.extend(blocks)
        metadata_conflicts.extend([dict(c, source_id=sid) for c in conf])
        if primary_meta is None:
            primary_meta = meta or {}
        # per-source outputs
        write_json(work / "sources" / (sid + ".blocks.json"), {"source_id": sid, "blocks": blocks, "metadata": meta,
                                                               "page_state": state, "page_state_reason": why,
                                                               "html_sha256": src_sha})
        (work / "sources" / (sid + ".clean.md")).write_text(clean_markdown(sid, blocks, meta or {}), encoding="utf-8")
        append_op(work, "extract", "source", sid, "ok",
                  "blocks=%d translatable=%d html_sha=%s page_state=%s" % (
                      len(blocks), sum(1 for b in blocks if b.get("translatable")), src_sha[:12], state))

    # combined document
    counters = {}
    for b in all_blocks:
        counters[b["kind"]] = counters.get(b["kind"], 0) + 1
    primary_state = None
    why = ""
    for s in src_records:
        if s.get("status") == "extracted":
            primary_state = s.get("page_state")
            why = s.get("page_state_reason")
            break
    if primary_state is None:
        primary_state, why = "empty", "no_html_or_extraction_failed"
    title = (primary_meta or {}).get("title") or (src_records[0].get("metadata") or {}).get("title") if src_records else ""
    document = {
        "case_id": manifest.get("case_id"), "generated_at": utcnow(),
        "target_language": manifest.get("target_language") or "zh-CN",
        "title": title or "",
        "metadata": primary_meta or {},
        "metadata_conflicts": metadata_conflicts,
        "sources": src_records,
        "page_state": primary_state, "page_state_reason": why,
        "blocks": all_blocks,
        "counts": {
            "blocks": len(all_blocks), "translatable": sum(1 for b in all_blocks if b.get("translatable")),
            "headings": counters.get("heading", 0), "paragraphs": counters.get("paragraph", 0),
            "figure_captions": counters.get("figure_caption", 0), "table_captions": counters.get("table_caption", 0),
            "tables": counters.get("table", 0), "equations": counters.get("equation", 0),
            "list_items": counters.get("list_item", 0), "footnotes": counters.get("footnote", 0),
            "references": counters.get("reference", 0), "quotes": counters.get("quote", 0),
        },
        "warnings": warnings,
    }
    write_json(work / "document.json", document)
    # clean article (primary/all sources)
    md_parts = []
    for rec in src_records:
        sid = rec["source_id"]
        p = work / "sources" / (sid + ".clean.md")
        if p.exists():
            md_parts.append(p.read_text(encoding="utf-8"))
    (work / "clean_article.md").write_text("\n\n".join(md_parts), encoding="utf-8")
    # translation template + terminology candidates
    template = [{"block_id": b["block_id"], "kind": b["kind"], "section": b["section"],
                 "source_text": b["text"], "source_sha256": b["text_sha256"]}
                for b in all_blocks if b.get("translatable")]
    write_jsonl(work / "translation_template.jsonl", template)
    glossary = notes.get("glossary") or []
    terms = auto_terminology(all_blocks, glossary)
    write_json(work / "terminology_candidates.json", {
        "case_id": manifest.get("case_id"), "target_language": manifest.get("target_language") or "zh-CN",
        "entries": terms, "glossary_count": len(glossary),
        "note": "Copy to terminology.json, fill target translations, keep required flags. The validator enforces every required entry that appears in source blocks.",
    })
    append_op(work, "extract", "finish", "document", "ok" if all_blocks else "error",
              "blocks=%d translatable=%d page_state=%s" % (len(all_blocks), document["counts"]["translatable"], primary_state))
    print("SOURCES:", ", ".join("%s:%s" % (s["source_id"], s.get("page_state", s.get("status"))) for s in src_records))
    print("TITLE:", (title or "")[:100])
    print("BLOCKS:", document["counts"])
    print("PAGE_STATE:", primary_state, "|", why)
    if metadata_conflicts:
        print("METADATA_CONFLICTS:", json.dumps(metadata_conflicts, ensure_ascii=False)[:400])
    if warnings:
        print("WARNINGS:", warnings[:6])
    print("WROTE:", work / "document.json", "|", work / "translation_template.jsonl", "|", work / "terminology_candidates.json")
    return 0 if all_blocks else 1


if __name__ == "__main__":
    sys.exit(main())
