#!/usr/bin/env python3
"""Paragraph-level translation gate for the web-paper reading & translation skill.

Reads  <work>/document.json, <work>/translations.jsonl (or .json), <work>/terminology.json
       (falls back to terminology_candidates.json with a warning)
Writes <work>/validation.json; prints ERROR/WARN/TRANSLATION: PASS|FAIL

Checks:
  T1 coverage: every translatable block has exactly one non-empty translation; unknown/duplicate ids
  T2 real translation: not identical to source; target-language scripts present (default zh)
  T3 source binding: optional source_sha256 must equal the block text sha256
  T4 protected tokens: math ($...$ / $$...$$), sub/sup (~{...}~ / ^{...}^), numbers, bracketed citations,
     URLs and DOIs must be preserved as multisets (nothing dropped, nothing invented)
  T5 terminology consistency: for each required glossary entry whose source term occurs in a block, the
     translation must use its target; required entries must have a target; forbidden variants rejected
  T6 length sanity (warnings); T7 non-translatable blocks should not be translated
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import norm_text, read_json, read_jsonl, read_text, write_json  # noqa: E402

MATH_RE = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$|~\{[^{}]*\}~|\^\{[^{}]*\}\^", re.S)
CITE_RE = re.compile(r"\[(?:\d+(?:\s*[,\-–]\s*\d+)*)\]")
NUM_RE = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?")
URL_RE = re.compile(r"https?://[^\s)\]）>\"']+")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s)\]）>\"']+")


def sha_text(s):
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


def norm_token(s):
    return re.sub(r"\s+", " ", s or "").strip()


def math_tokens(text):
    out = []
    for m in MATH_RE.finditer(text or ""):
        t = norm_token(m.group(0))
        if m.group(0).startswith("$$"):
            t = "$$" + re.sub(r"\s+", " ", m.group(0)[2:-2]).strip() + "$$"
        elif m.group(0).startswith("$"):
            t = "$" + re.sub(r"\s+", " ", m.group(0)[1:-1]).strip() + "$"
        out.append(t)
    return out


def number_tokens(text):
    out = []
    for m in NUM_RE.finditer(unicodedata.normalize("NFKC", text or "")):
        s = m.group(0)
        if s.endswith("."):
            s = s[:-1]
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
            s = s.replace(",", "")
        out.append(s)
    return out


def cite_tokens(text):
    out = []
    for m in CITE_RE.finditer(text or ""):
        s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", m.group(0)))
        out.append(s.replace("–", "-"))
    return out


def url_tokens(text):
    out = []
    for m in URL_RE.finditer(text or ""):
        out.append(m.group(0).rstrip(".,;:"))
    for m in DOI_RE.finditer(text or ""):
        out.append("doi:" + m.group(0).rstrip(".,;:").lower())
    return out


def script_ratio(text, cjk=True):
    s = unicodedata.normalize("NFKC", text or "")
    cjk_n = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", s))
    letters = len(re.findall(r"[A-Za-z]", s))
    if cjk:
        total = cjk_n + letters
        return (cjk_n / total) if total else 0.0
    return 0.0


def load_translations(work):
    """Return (entries_by_id, raw_count, source_file, errors)."""
    errors = []
    jl = work / "translations.jsonl"
    js = work / "translations.json"
    items = []
    src = None
    if jl.exists():
        src = str(jl)
        try:
            for line in jl.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except Exception as e:
                    errors.append("bad_jsonl_line: %s" % e)
        except Exception as e:
            errors.append("translations_read_failed: %s" % e)
    elif js.exists():
        src = str(js)
        obj = read_json(js, None)
        if isinstance(obj, list):
            items = obj
        elif isinstance(obj, dict):
            for k in ("translations", "entries", "items"):
                if isinstance(obj.get(k), list):
                    items = obj[k]
                    break
            if not items:
                for k, v in obj.items():
                    if isinstance(v, str):
                        items.append({"block_id": k, "translation": v})
                    elif isinstance(v, dict):
                        d = dict(v)
                        d.setdefault("block_id", k)
                        items.append(d)
        else:
            errors.append("translations_json_shape_unknown")
    out = {}
    duplicates = []
    for it in items:
        if isinstance(it, str):
            continue
        if not isinstance(it, dict):
            continue
        bid = str(it.get("block_id") or it.get("blockId") or it.get("id") or "")
        if not bid:
            continue
        text = None
        for k in ("translation", "translated", "target", "text", "output", "zh"):
            if isinstance(it.get(k), str):
                text = it[k]
                break
        rec = {"block_id": bid, "translation": text or "", "source_sha256": it.get("source_sha256"),
               "terms": it.get("terms"), "notes": it.get("notes")}
        if bid in out:
            duplicates.append(bid)
        out[bid] = rec
    return out, len(items), src, errors, duplicates


def norm_terminology(work):
    js = work / "terminology.json"
    jc = work / "terminology_candidates.json"
    warning = None
    if js.exists():
        obj = read_json(js, {}) or {}
    elif jc.exists():
        obj = read_json(jc, {}) or {}
        warning = "terminology.json missing; using terminology_candidates.json"
    else:
        return [], "no terminology.json / terminology_candidates.json", []
    entries = []
    if isinstance(obj, dict):
        if isinstance(obj.get("entries"), list):
            entries = obj["entries"]
        elif isinstance(obj.get("terms"), list):
            entries = obj["terms"]
        else:
            entries = []
            for k, v in obj.items():
                if k.startswith("_") or k in ("case_id", "target_language", "note", "glossary_count"):
                    continue
                if isinstance(v, str):
                    entries.append({"source": k, "target": v, "required": True})
                elif isinstance(v, list):
                    entries.append({"source": k, "target": str(v[0]) if v else "", "required": True})
                elif isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("source", k)
                    entries.append(d)
    elif isinstance(obj, list):
        entries = obj
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        src = str(e.get("source") or e.get("term") or "").strip()
        tgt = str(e.get("target") or e.get("translation") or "").strip()
        if not src:
            continue
        rec = {
            "source": src, "target": tgt, "required": bool(e.get("required", True)),
            "aliases": [str(x) for x in (e.get("aliases") or []) if str(x).strip()],
            "category": e.get("category") or "term", "first_block": e.get("first_block"),
            "definition_block": e.get("definition_block"),
            "forbidden": [str(x) for x in (e.get("forbidden") or []) if str(x).strip()],
            "targets": [str(x) for x in (e.get("targets") or []) if str(x).strip()],
        }
        out.append(rec)
    return out, warning, []


def term_occurs(term, text):
    if not term or not text:
        return False
    if re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", term):
        return term in text
    pat = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
    return re.search(pat, text, re.I) is not None


def target_ok(target, translation, aliases=None):
    if not target:
        return False
    if target in translation:
        return True
    # allow explicit alternatives separated by ; ； or ／ or |
    for part in re.split(r"\s*[;；|｜]\s*", target):
        if part and part in translation:
            return True
    return False


def validate(work, verbose=True):
    work = Path(work)
    errors, warnings, checks = [], [], []

    def err(code, msg):
        errors.append({"code": code, "message": msg})

    def warn(code, msg):
        warnings.append({"code": code, "message": msg})

    doc = read_json(work / "document.json", {}) or {}
    blocks = doc.get("blocks") or []
    bmap = {b["block_id"]: b for b in blocks}
    translatable = [b for b in blocks if b.get("translatable")]
    target_lang = doc.get("target_language") or "zh-CN"
    cjk_target = bool(re.search(r"zh|cn|chinese|中文|汉语", str(target_lang), re.I))

    trans, raw_count, src_file, load_errors, duplicates = load_translations(work)
    for e in load_errors:
        err("T1_translation_file", e)
    if not src_file:
        err("T1_missing_translations_file", "translations.jsonl / translations.json not found in %s" % work)
    if duplicates:
        err("T1_duplicate_translation", "duplicate block ids: %s" % sorted(set(duplicates))[:20])
    terms, term_warning, term_errors = norm_terminology(work)
    if term_warning:
        warn("T5_terminology_file", term_warning)
    for e in term_errors:
        warn("T5_terminology_file", e)

    # T1 coverage
    missing = [b["block_id"] for b in translatable if b["block_id"] not in trans]
    if missing:
        err("T1_missing_translation", "missing translations for %d block(s): %s" % (len(missing), missing[:20]))
    unknown = [bid for bid in trans if bid not in bmap]
    if unknown:
        err("T1_unknown_block", "translation ids not found in document blocks: %s" % unknown[:20])
    non_trans = [bid for bid in trans if bid in bmap and not bmap[bid].get("translatable")]
    if non_trans:
        warn("T7_translated_non_translatable", "translation provided for non-translatable block(s): %s" % non_trans[:20])
    extra_ids = [bid for bid in trans if bid in bmap and bmap[bid].get("translatable")]
    translated_n = len(extra_ids)

    counts = {"math": 0, "numbers": 0, "citations": 0, "urls": 0, "terms_required": 0, "terms_missing_target": 0,
              "term_occurrences": 0, "term_violations": 0}
    term_stats = []

    # terminology pre-check
    for t in terms:
        if t["required"] and not t["target"] and not t["targets"]:
            counts["terms_missing_target"] += 1
            err("T5_terminology_missing_target", "required term %r has no target translation" % t["source"])

    for b in translatable:
        bid = b["block_id"]
        src = b.get("text") or ""
        rec = trans.get(bid)
        if not rec:
            continue
        tr = rec.get("translation") or ""
        tr = tr.strip()
        if not tr:
            err("T2_empty_translation", "%s: empty translation" % bid)
            continue
        # T2
        if norm_text(tr) == norm_text(src):
            err("T2_untranslated", "%s: translation is identical to source" % bid)
        if cjk_target:
            srcl = re.sub(r"[\W\d_]+", "", src)
            if len(srcl) > 30:
                ratio = script_ratio(tr, cjk=True)
                if ratio == 0.0:
                    err("T2_no_target_language", "%s: translation has no CJK characters (target=%s)" % (bid, target_lang))
                elif ratio < 0.08:
                    warn("T2_low_target_language", "%s: only %.1f%% CJK characters" % (bid, ratio * 100))
        # T3
        if rec.get("source_sha256") and rec["source_sha256"] != b.get("text_sha256"):
            err("T3_source_sha_mismatch", "%s: translation source_sha256 does not match block text sha256" % bid)
        # T4 math
        sm, tm = Counter(math_tokens(src)), Counter(math_tokens(tr))
        if sm != tm:
            counts["math"] += sum((sm - tm).values()) + sum((tm - sm).values())
            err("T4_math_preserved", "%s: math/sub/sup tokens differ; missing=%s extra=%s" % (
                bid, list((sm - tm).elements())[:6], list((tm - sm).elements())[:6]))
        sn, tn = Counter(number_tokens(src)), Counter(number_tokens(tr))
        if sn != tn:
            counts["numbers"] += sum((sn - tn).values()) + sum((tn - sn).values())
            err("T4_numbers_preserved", "%s: numeric tokens differ; missing=%s extra=%s" % (
                bid, list((sn - tn).elements())[:8], list((tn - sn).elements())[:8]))
        sc, tc = Counter(cite_tokens(src)), Counter(cite_tokens(tr))
        if sc != tc:
            counts["citations"] += sum((sc - tc).values()) + sum((tc - sc).values())
            err("T4_citations_preserved", "%s: bracketed citations differ; missing=%s extra=%s" % (
                bid, list((sc - tc).elements())[:6], list((tc - sc).elements())[:6]))
        su, tu = Counter(url_tokens(src)), Counter(url_tokens(tr))
        if su != tu:
            counts["urls"] += sum((su - tu).values()) + sum((tu - su).values())
            err("T4_identifiers_preserved", "%s: URLs/DOIs differ; missing=%s extra=%s" % (
                bid, list((su - tu).elements())[:4], list((tu - su).elements())[:4]))
        # T5 terminology
        for t in terms:
            # enforce required target on the primary source form; aliases are alternative spellings
            # (create a separate entry with the alias as source if it must be enforced too)
            occ_sources = [t["source"]]
            if not any(term_occurs(s, src) for s in occ_sources):
                continue
            if not t["target"] and not t["targets"]:
                continue  # already reported if required
            counts["term_occurrences"] += 1
            targets = ([t["target"]] if t["target"] else []) + list(t.get("targets") or [])
            ok = any(target_ok(tg or "", tr) for tg in targets)
            if not ok:
                counts["term_violations"] += 1
                err("T5_term_missing", "%s: source term %r must be translated as %r (or one of %s)" % (
                    bid, t["source"], t["target"] or targets[0], targets))
            for forb in t.get("forbidden") or []:
                if forb and forb in tr:
                    err("T5_forbidden_variant", "%s: forbidden variant %r used for term %r" % (bid, forb, t["source"]))
            term_stats.append({"block_id": bid, "term": t["source"], "ok": ok})
        # T6 length
        if len(src) >= 40:
            ratio = len(tr) / max(1, len(src))
            if ratio < 0.15 or ratio > 4.0:
                warn("T6_length_ratio", "%s: translation/source length ratio %.2f" % (bid, ratio))

    # required terminology usage summary
    for t in terms:
        if not t["required"]:
            continue
        if not (t["target"] or t["targets"]):
            continue
        occ_blocks = [b["block_id"] for b in translatable if any(term_occurs(s, b.get("text") or "")
                                                                  for s in [t["source"]])]
        counts["terms_required"] += 1

    # T0 document sanity
    if not blocks:
        err("T0_no_blocks", "document.json has no blocks (extraction failed?)")
    if not translatable:
        err("T0_no_translatable_blocks", "no translatable blocks in document.json")
    for b in blocks[:1]:
        if not b.get("locator"):
            warn("T0_no_locator", "blocks lack locator info")

    checks.extend([
        "blocks: %d total / %d translatable / %d translated" % (len(blocks), len(translatable), translated_n),
        "terminology: %d entries (%d required with target), %d occurrences checked, %d violations" % (
            len(terms), counts["terms_required"], counts["term_occurrences"], counts["term_violations"]),
        "protected tokens: math %d, numbers %d, citations %d, URLs/DOIs %d mismatches" % (
            counts["math"], counts["numbers"], counts["citations"], counts["urls"]),
        "target_language: %s (cjk_target=%s)" % (target_lang, cjk_target),
        "page_state: %s" % doc.get("page_state"),
    ])
    out = {
        "errors": errors, "warnings": warnings, "checks": checks,
        "blocks_total": len(blocks), "translatable": len(translatable), "translated": translated_n,
        "page_state": doc.get("page_state"), "target_language": target_lang,
        "terminology_entries": len(terms), "counts": counts,
        "source_file": src_file,
    }
    write_json(work / "validation.json", out)
    if verbose:
        for e in errors:
            print("ERROR [%s] %s" % (e["code"], e["message"]))
        for w in warnings:
            print("WARN  [%s] %s" % (w["code"], w["message"]))
        for c in checks:
            print("CHECK:", c)
        print("TRANSLATION:", "PASS" if not errors else "FAIL", "(%d errors, %d warnings)" % (len(errors), len(warnings)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    res = validate(args.work)
    return 0 if not res["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
