#!/usr/bin/env python3
"""Discover runtime inputs for the web-paper reading & translation skill.

Reads  /input/case.json + task.md + any snapshot HTML/XML under /input
Writes <work>/input_manifest.json, <work>/sources.json, <work>/case_notes.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import (contract_target, find_key, normalise_contract, read_json, read_text, write_json)  # noqa: E402

HTML_EXT = {".html", ".htm", ".xhtml", ".mhtml", ".mht"}
XML_EXT = {".xml", ".jats", ".nxml"}
URL_RE = re.compile(r"^https?://", re.I)


def looks_url(s):
    return bool(isinstance(s, str) and URL_RE.match(s.strip()))


def absolute_input_path(p, input_dir):
    if not p:
        return None
    p = str(p)
    if p.startswith("file://"):
        p = p[7:]
    pp = Path(p)
    if pp.is_absolute() and pp.exists():
        return str(pp)
    cand = Path(input_dir) / p
    if cand.exists():
        return str(cand)
    # basename match anywhere under input
    for f in Path(input_dir).rglob(Path(p).name):
        if f.is_file():
            return str(f)
    return None


def source_from_item(item, idx, input_dir):
    sid = "S%d" % idx
    src = {"id": sid, "url": None, "path": None, "title": None, "notes": None, "origin": None}
    if isinstance(item, str):
        if looks_url(item):
            src["url"] = item.strip()
            src["origin"] = "case-string-url"
        else:
            ap = absolute_input_path(item, input_dir)
            src["path"] = ap or item
            src["origin"] = "case-string-path"
        return src
    if isinstance(item, dict):
        src["id"] = str(item.get("id") or item.get("source_id") or item.get("name") or sid)
        for k in ("url", "href", "page_url", "link", "source_url", "doi_url"):
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                if looks_url(v):
                    src["url"] = v.strip()
                elif v.strip().lower().startswith("doi:"):
                    src["url"] = "https://doi.org/" + v.strip()[4:]
                break
        for k in ("path", "html", "html_path", "snapshot", "snapshot_path", "file", "local_path", "saved_html", "mhtml"):
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                ap = absolute_input_path(v, input_dir)
                if ap:
                    src["path"] = ap
                    src["origin"] = "case." + k
                    break
        for k in ("title", "name"):
            if isinstance(item.get(k), str):
                src["title"] = item[k]
        if isinstance(item.get("notes"), str):
            src["notes"] = item["notes"]
        if not src["url"] and not src["path"]:
            # maybe nested source dict
            for k in ("source", "page", "document", "snapshot"):
                sub = item.get(k)
                if isinstance(sub, str):
                    if looks_url(sub):
                        src["url"] = sub.strip()
                        src["origin"] = "case." + k
                    else:
                        ap = absolute_input_path(sub, input_dir)
                        if ap:
                            src["path"] = ap
                            src["origin"] = "case." + k
                    break
                if isinstance(sub, dict):
                    s2 = source_from_item(sub, idx, input_dir)
                    src.update({kk: vv for kk, vv in s2.items() if vv not in (None, "")})
                    src["id"] = sid
                    break
        return src
    return src


def collect_sources(case_obj, input_dir):
    items = []
    if isinstance(case_obj, dict):
        for k in ("sources", "pages", "articles", "documents", "inputs", "urls", "pages_html"):
            v = case_obj.get(k)
            if isinstance(v, list):
                items = v
                break
            if isinstance(v, dict):
                if any(isinstance(x, dict) for x in v.values()) or any(isinstance(x, str) for x in v.values()):
                    tmp = []
                    for kk, vv in v.items():
                        if isinstance(vv, dict):
                            d = dict(vv)
                            d.setdefault("id", kk)
                            tmp.append(d)
                        elif isinstance(vv, str):
                            tmp.append({"id": kk, "url" if looks_url(vv) else "path": vv})
                    items = tmp
                    break
        if not items:
            for k in ("source", "page", "article", "document", "input", "url", "page_url", "html_path", "snapshot", "path"):
                v = case_obj.get(k)
                if isinstance(v, (str, dict)) and v:
                    items = [v]
                    break
    sources = []
    for i, it in enumerate(items, start=1):
        sources.append(source_from_item(it, i, input_dir))
    # fallback: HTML/XML files found in the input directory
    if not sources and Path(input_dir).is_dir():
        found = sorted([p for p in Path(input_dir).rglob("*") if p.is_file() and p.suffix.lower() in (HTML_EXT | XML_EXT)])
        for i, p in enumerate(found, start=1):
            sources.append({"id": "S%d" % i, "url": None, "path": str(p), "title": None, "notes": None,
                            "origin": "scanned-input-html"})
    return sources


def collect_glossary(case_obj):
    out = []
    if isinstance(case_obj, dict):
        for k in ("glossary", "terms", "terminology", "termbase", "lexicon", "term_glossary"):
            v = case_obj.get(k)
            if not v:
                continue
            if isinstance(v, dict):
                for a, b in v.items():
                    if isinstance(b, dict):
                        rec = dict(b)
                        rec.setdefault("source", a)
                        out.append(rec)
                    elif isinstance(b, list):
                        out.append({"source": a, "target": str(b[0]) if b else "", "variants": [str(x) for x in b[1:]],
                                    "required": True})
                    else:
                        out.append({"source": a, "target": str(b), "required": True})
            elif isinstance(v, list):
                for it in v:
                    if isinstance(it, dict):
                        rec = dict(it)
                        if "source" not in rec:
                            for kk in ("term", "en", "original", "src", "name"):
                                if rec.get(kk):
                                    rec["source"] = rec[kk]
                                    break
                        if "target" not in rec:
                            for kk in ("translation", "zh", "cn", "dst", "translated"):
                                if rec.get(kk):
                                    rec["target"] = rec[kk]
                                    break
                        out.append(rec)
                    elif isinstance(it, str) and ":" in it:
                        a, b = it.split(":", 1)
                        out.append({"source": a.strip(), "target": b.strip(), "required": True})
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    inp = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    case_path = inp / "case.json" if inp.is_dir() else inp
    case_obj = read_json(case_path, {}) or {}
    task_path = inp / "task.md" if inp.is_dir() else inp.with_name("task.md")
    task_text = read_text(task_path) if task_path.exists() else ""

    case_id = find_key(case_obj, ["case_id", "caseId", "case_name", "case"])
    if not case_id and inp.is_dir():
        case_id = inp.name
    case_id = str(case_id or "unknown-case")

    contract_raw = None
    if isinstance(case_obj, dict):
        for k in ("output_contract", "outputs", "output_files", "required_outputs", "deliverables"):
            if case_obj.get(k) is not None:
                contract_raw = case_obj.get(k)
                break
    if contract_raw is None:
        contract_raw = find_key(case_obj, ["output_contract", "output_files", "required_outputs"])
    contract = normalise_contract(contract_raw)
    mapped = {}
    for field, spec in contract.items():
        kind, fname = contract_target(field, spec)
        mapped[field] = {"kind": kind, "filename": fname, "spec": spec}

    target_lang = "zh-CN"
    for k in ("target_language", "target_lang", "translate_to", "output_language", "language"):
        v = case_obj.get(k) if isinstance(case_obj, dict) else None
        if isinstance(v, str) and v.strip():
            target_lang = v.strip()
            break
    else:
        if isinstance(case_obj, dict):
            sub = case_obj.get("translation") or case_obj.get("config") or {}
            if isinstance(sub, dict):
                for k in ("target_language", "target_lang", "language", "to"):
                    if isinstance(sub.get(k), str):
                        target_lang = sub[k]
                        break

    sources = collect_sources(case_obj, inp)
    glossary = collect_glossary(case_obj)
    snapshot_only = bool(find_key(case_obj, ["snapshot_only", "offline", "offline_only", "no_live_fetch"], False))
    instructions = []
    for k in ("instructions", "requirements", "task", "user_request", "output_requirements"):
        v = case_obj.get(k) if isinstance(case_obj, dict) else None
        if isinstance(v, str):
            instructions.append(v)
        elif isinstance(v, list):
            instructions.extend(str(x) for x in v)

    manifest = {
        "input_dir": str(inp),
        "case_json": str(case_path) if case_path.exists() else None,
        "case_id": case_id,
        "task_md": str(task_path) if task_path.exists() else None,
        "task_chars": len(task_text),
        "output_contract_raw": contract_raw if isinstance(contract_raw, (dict, list, str)) else None,
        "output_contract": mapped,
        "target_language": target_lang,
        "sources": sources,
        "snapshot_only": snapshot_only,
        "glossary_count": len(glossary),
        "instructions": instructions,
        "case_keys": sorted(case_obj.keys()) if isinstance(case_obj, dict) else [],
    }
    write_json(work / "input_manifest.json", manifest)
    write_json(work / "sources.json", {"case_id": case_id, "sources": sources})
    write_json(work / "case_notes.json", {"case_id": case_id, "case": case_obj, "glossary": glossary,
                                          "task_md": task_text[:50000], "instructions": instructions,
                                          "target_language": target_lang})
    print("CASE_ID:", case_id)
    print("TASK_MD_CHARS:", len(task_text))
    print("TARGET_LANGUAGE:", target_lang, "| snapshot_only:", snapshot_only)
    print("SOURCES (%d):" % len(sources))
    for s in sources:
        print("  - %s url=%s path=%s origin=%s" % (s.get("id"), s.get("url"), s.get("path"), s.get("origin")))
    if mapped:
        print("OUTPUT_CONTRACT:")
        for field, info in mapped.items():
            spec_txt = info["spec"] if isinstance(info["spec"], str) else json.dumps(info["spec"], ensure_ascii=False)
            print("  - %s -> %s [%s] spec=%s" % (field, info["filename"], info["kind"], str(spec_txt)[:140]))
    else:
        print("OUTPUT_CONTRACT: (none; defaults clean_article.md/translation.md/bilingual.md/terminology.json/article_structure.json/trace.jsonl/reading_report.md/result.json)")
    print("GLOSSARY:", len(glossary), "entries")
    if instructions:
        print("INSTRUCTIONS:", ("; ".join(instructions))[:400])
    print("WROTE:", work / "input_manifest.json", work / "sources.json", work / "case_notes.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
