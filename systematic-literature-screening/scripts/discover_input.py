#!/usr/bin/env python3
"""Step 1: scan /input, normalise records/criteria/queries/contract into work/.

Usage: python3 discover_input.py --input /input --work /app/work
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from sclib import (
    author_list, find_key, flatten_leaves, load_json, norm_arxiv, norm_doi, norm_pmid,
    norm_title, now_iso, save_json, sha256_text, _s,
)

REC_ALIASES = {
    "title": ["title", "article_title", "article title", "title_text"],
    "abstract": ["abstract", "summary", "abstract_text", "abstracttext"],
    "authors": ["authors", "author", "authorships", "creator", "creators", "author_list"],
    "year": ["year", "pub_year", "publication_year", "pubdate", "date", "published", "publication_date"],
    "venue": ["venue", "journal", "container_title", "journal_title", "publication", "source_name", "source", "journal_name"],
    "doi": ["doi", "digital_object_identifier"],
    "pmid": ["pmid", "pubmed_id", "pm_id"],
    "arxiv": ["arxiv", "arxiv_id", "eprint", "eprint_id"],
    "language": ["language", "lang", "language_code"],
    "url": ["url", "link", "href", "doi_url"],
    "type": ["type", "publication_type", "pub_type", "study_type", "article_type", "record_type"],
    "id": ["id", "record_id", "rec_id", "uid", "key", "citation_id", "paper_id", "record_key"],
    "tags": ["tags", "keywords", "mesh", "labels", "concepts"],
}

EXPORT_KEYS = {"records", "items", "hits", "papers", "articles", "results", "entries", "exports", "rows", "docs", "documents"}
GROUP_LABEL_KEYS = ["source", "database", "name", "label", "export", "provider", "platform"]


def canon_keys(d):
    out = {}
    if not isinstance(d, dict):
        return out
    low = {}
    for k in d:
        low.setdefault(str(k).strip().lower(), k)
    for field, aliases in REC_ALIASES.items():
        for a in aliases:
            if a in low:
                out[field] = d[low[a]]
                break
    return out


def looks_like_records(lst):
    if not isinstance(lst, list) or not lst:
        return False
    dicts = [x for x in lst if isinstance(x, dict)]
    if not dicts or len(dicts) < max(1, int(0.6 * len(lst))):
        return False
    with_title = sum(1 for d in dicts if canon_keys(d).get("title"))
    with_abs = sum(1 for d in dicts if canon_keys(d).get("abstract") and (canon_keys(d).get("authors") or canon_keys(d).get("doi") or canon_keys(d).get("year")))
    if with_title >= 1 and with_title >= 0.5 * len(dicts):
        return True
    return with_abs >= 2


def label_for(parent, path):
    if isinstance(parent, dict):
        for k in GROUP_LABEL_KEYS:
            for pk in parent:
                if str(pk).lower() == k and isinstance(parent[pk], str) and parent[pk].strip():
                    return parent[pk].strip()
    return path


def collect_record_lists(obj, path="case", parent=None, out=None):
    out = [] if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if isinstance(v, list) and looks_like_records(v):
                out.append((v, label_for(obj, p), p))
            collect_record_lists(v, p, obj, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            collect_record_lists(v, f"{path}[{i}]", parent, out)
    return out


def normalize_record(raw, rid, source, path):
    c = canon_keys(raw)
    doi = norm_doi(c.get("doi"))
    pmid = norm_pmid(c.get("pmid"))
    arxiv = norm_arxiv(c.get("arxiv"))
    title = _s(c.get("title")).strip()
    abstract = _s(c.get("abstract")).strip()
    authors = author_list(c.get("authors"))
    year = None
    m = re.search(r"(19|20)\d{2}", _s(c.get("year")))
    if m:
        year = int(m.group(0))
    venue = _s(c.get("venue")).strip()
    language = _s(c.get("language")).strip()
    typ = _s(c.get("type")).strip()
    url = _s(c.get("url")).strip()
    tags = c.get("tags")
    if isinstance(tags, list):
        tags = [_s(t) for t in tags]
    elif tags:
        tags = [_s(tags)]
    else:
        tags = []
    # keep scalar raw fields for evidence and provenance
    raw_scalars = {}
    for k, v in (raw.items() if isinstance(raw, dict) else []):
        if isinstance(v, (str, int, float, bool)) or v is None:
            raw_scalars[str(k)] = _s(v)
    rec = {
        "id": rid,
        "source_exports": [source],
        "source_refs": [path],
        "title": title,
        "abstract": abstract,
        "authors": authors,
        "year": year,
        "venue": venue,
        "doi": doi,
        "pmid": pmid,
        "arxiv": arxiv,
        "language": language,
        "type": typ,
        "url": url,
        "tags": tags,
        "raw": raw_scalars,
    }
    if not any(rec[k] for k in ("title", "abstract", "doi", "pmid", "arxiv")):
        rec["_not_a_record"] = True
    return rec


def assign_ids(records):
    seen = {}
    used = set()
    for rec in records:
        base = _s(rec.get("raw", {}).get("id") or rec.get("raw", {}).get("record_id") or "").strip()
        if not base or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,40}$", base):
            base = f"R{len(used) + 1:03d}"
        base = base[:48]
        if base in used:
            # identical identifier in a second export: keep deterministic suffix
            local = rec.get("_export_label") or "x"
            cand = f"{base}@{re.sub(r'[^A-Za-z0-9]+', '-', local)[:16]}"
            n = 2
            while cand in used:
                cand = f"{base}@{re.sub(r'[^A-Za-z0-9]+', '-', local)[:16]}-{n}"
                n += 1
            base = cand
        used.add(base)
        rec["id"] = base
        seen[base] = rec
    return records


def parse_list_of_criteria(raw, ctype, prefix, start_index=1):
    items = []
    if raw is None:
        return items, start_index
    if isinstance(raw, str):
        raw = [ln.strip(" -•\t") for ln in raw.splitlines() if ln.strip()]
    if isinstance(raw, dict):
        # {"E1": "text"} or {"id":..., "text":...}
        if any(k in raw for k in ("text", "criterion", "description", "label", "statement")):
            raw = [raw]
        else:
            raw = [{"id": k, "text": _s(v)} for k, v in raw.items()]
    if not isinstance(raw, list):
        raw = [raw]
    idx = start_index
    for it in raw:
        if isinstance(it, dict):
            cid = _s(it.get("id") or it.get("code") or it.get("key")).strip()
            text = _s(it.get("text") or it.get("criterion") or it.get("description") or it.get("statement") or it.get("label")).strip()
            if not text:
                text = _s({k: v for k, v in it.items() if k not in ("id", "code", "key")})
        else:
            cid, text = "", _s(it).strip()
        if not text:
            continue
        if not cid or not re.match(r"^[A-Za-z][A-Za-z0-9_\-]{0,11}$", cid):
            cid = f"{prefix}{idx}"
        idx += 1
        items.append({"id": cid.upper(), "text": text, "type": ctype})
    # de-duplicate ids
    used = set()
    out = []
    for it in items:
        cid = it["id"]
        n = 2
        while cid in used:
            cid = f"{it['id']}_{n}"
            n += 1
        used.add(cid)
        it["id"] = cid
        out.append(it)
    return out, idx


def find_with_path(obj, names, path="", depth=0):
    if depth > 8:
        return None, None
    if isinstance(obj, dict):
        low = {str(k).lower(): k for k in obj}
        for n in names:
            if n.lower() in low:
                k = low[n.lower()]
                return obj[k], f"{path}.{k}" if path else str(k)
        for k, v in obj.items():
            got, gp = find_with_path(v, names, f"{path}.{k}" if path else str(k), depth + 1)
            if got is not None:
                return got, gp
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            got, gp = find_with_path(v, names, f"{path}[{i}]", depth + 1)
            if got is not None:
                return got, gp
    return None, None


def parse_criteria(case):
    raw, raw_path = find_with_path(case, ["screening_criteria", "eligibility_criteria", "inclusion_exclusion_criteria", "selection_criteria", "criteria", "inclusion_exclusion", "pico_criteria"])
    inc_raw = exc_raw = None
    version = None
    source_ref = raw_path
    if isinstance(raw, dict):
        for k in raw:
            lk = str(k).lower()
            if inc_raw is None and ("includ" in lk or lk in ("include", "in")):
                inc_raw = raw[k]
            if exc_raw is None and ("exclud" in lk or lk in ("exclude", "ex")):
                exc_raw = raw[k]
            if lk in ("version", "criteria_version") and isinstance(raw[k], (str, int, float)):
                version = _s(raw[k])
        if inc_raw is None:
            inc_raw = raw if isinstance(raw, list) else None
    else:
        inc_raw = raw
    if inc_raw is None:
        got, gp = find_with_path(case, ["inclusion_criteria", "inclusion"])
        if got is not None:
            inc_raw, source_ref = got, gp
    if exc_raw is None:
        got, gp = find_with_path(case, ["exclusion_criteria", "exclusion"])
        if got is not None:
            exc_raw = got
            source_ref = source_ref or gp
    if version is None:
        got, _ = find_with_path(case, ["criteria_version"])
        if got is not None:
            version = _s(got)
    inclusion, _ = parse_list_of_criteria(inc_raw, "include", "I")
    exclusion, _ = parse_list_of_criteria(exc_raw, "exclude", "E")
    fallback = False
    if not inclusion and not exclusion:
        fallback = True
        inclusion = [
            {"id": "I1", "text": "Studies directly addressing the stated research question (population, exposure/intervention, outcome).", "type": "include", "origin": "skill_default"},
        ]
        exclusion = [
            {"id": "E1", "text": "Wrong population or non-clinical/animal/in-vitro model when the question concerns human participants.", "type": "exclude", "origin": "skill_default"},
            {"id": "E2", "text": "Wrong intervention/exposure or comparator not addressing the research question.", "type": "exclude", "origin": "skill_default"},
            {"id": "E3", "text": "No outcome of interest reported.", "type": "exclude", "origin": "skill_default"},
            {"id": "E4", "text": "Not a primary study design eligible for the question (e.g. editorial, commentary, protocol without results).", "type": "exclude", "origin": "skill_default"},
            {"id": "E5", "text": "Language not eligible under the stated protocol.", "type": "exclude", "origin": "skill_default"},
            {"id": "E6", "text": "No abstract and title/metadata insufficient to judge eligibility.", "type": "exclude", "origin": "skill_default"},
        ]
    allc = [dict(c) for c in inclusion + exclusion]
    version = version or "v1"
    criteria = {
        "version": version,
        "source_ref": source_ref or "skill_default",
        "fallback_defaults": fallback,
        "inclusion": inclusion,
        "exclusion": exclusion,
        "all": allc,
        "reason_codes": {
            "INC": "Record meets every inclusion criterion listed in criteria_met.",
            "REFER": "Information insufficient or conflicting; send to human adjudication, do not force include/exclude.",
            **{e["id"]: e["text"] for e in exclusion},
        },
        "note": "Exclusion decisions must cite one exclusion criterion id as reason_code; inclusion decisions use reason_code=INC plus criteria_met listing inclusion ids.",
    }
    criteria["hash"] = sha256_text(json.dumps(allc, ensure_ascii=False, sort_keys=True))
    return criteria


def parse_queries(case):
    raw, path = find_with_path(case, ["database_queries", "search_queries", "queries_run", "search_strategy", "queries", "search_plan", "search_protocol"])
    items = []
    if raw is None:
        return []
    if isinstance(raw, dict):
        # dict of database -> query or query record
        if any(k in raw for k in ("query", "string", "search_string", "terms")):
            raw = [raw]
        else:
            tmp = []
            for k, v in raw.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("source", k)
                    tmp.append(d)
                else:
                    tmp.append({"source": k, "query": _s(v)})
            raw = tmp
    if isinstance(raw, str):
        raw = [ln.strip(" -•\t") for ln in raw.splitlines() if ln.strip()]
        raw = [{"query": ln} for ln in raw]
    if not isinstance(raw, list):
        raw = [raw]
    for i, it in enumerate(raw):
        if isinstance(it, str):
            it = {"query": it}
        if not isinstance(it, dict):
            continue
        q = _s(it.get("query") or it.get("string") or it.get("search_string") or it.get("terms") or it.get("query_string")).strip()
        if not q and len(it) == 1:
            q = _s(list(it.values())[0])
        item = {"id": _s(it.get("id") or f"Q{i + 1}"), "query": q}
        if path:
            item["source_ref"] = path
        for k in ("source", "database", "platform", "fields", "date_range", "languages", "language", "executed", "executed_at", "search_date", "hits", "n_hits", "filters", "limits", "notes"):
            if k in it and it[k] not in (None, ""):
                item[k] = it[k]
        items.append(item)
    return items


def parse_contract(case):
    raw, path = find_with_path(case, ["output_contract", "outputs_contract", "deliverable_contract"])
    if raw is None:
        return {}, None
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            out[str(k)] = v
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, str):
                out[it] = it
            elif isinstance(it, dict):
                name = it.get("field") or it.get("key") or it.get("name") or it.get("file")
                if name:
                    out[str(name)] = it
    elif isinstance(raw, str):
        for tok in re.split(r"[,\s]+", raw):
            if tok:
                out[tok] = tok
    return out, path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    inp, work = Path(args.input), Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    files = []
    for p in sorted(inp.rglob("*")):
        if p.is_file() and ".git" not in p.parts and p.name != "task.md":
            files.append(p)
    case_path = None
    for p in files:
        if p.name.lower() == "case.json":
            case_path = p
            break
    case = load_json(case_path) if case_path else {}
    if not isinstance(case, dict):
        case = {"_raw_root": case}
    case_id = _s(find_key(case, ["case_id", "id", "task_id"]) or (case_path.parent.name if case_path else inp.name))

    # ---- records
    found = []  # (list, label, path)
    if case_path:
        found.extend(collect_record_lists(case, "case.json"))
    for p in files:
        if p == case_path:
            continue
        rel = str(p.relative_to(inp))
        if p.suffix.lower() == ".json":
            obj = load_json(p)
            if isinstance(obj, list) and looks_like_records(obj):
                found.append((obj, p.stem, rel))
            elif isinstance(obj, dict):
                found.extend(collect_record_lists(obj, p.name))
        elif p.suffix.lower() in (".jsonl", ".ndjson"):
            rows = []
            try:
                for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(row, dict):
                        rows.append(row)
            except Exception:
                pass
            if looks_like_records(rows):
                found.append((rows, p.stem, rel))
        elif p.suffix.lower() in (".csv", ".tsv"):
            try:
                with open(p, "r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                    dialect = "excel-tab" if p.suffix.lower() == ".tsv" else "excel"
                    rows = list(csv.DictReader(fh, dialect=dialect))
            except Exception:
                rows = []
            if looks_like_records(rows):
                found.append((rows, p.stem, rel))

    records = []
    record_sources = []
    for lst, label, path in found:
        recs = [r for r in lst if isinstance(r, dict)]
        recs = [r for r in recs if not normalize_record(r, "_tmp", label, path).get("_not_a_record")]
        if not recs:
            continue
        record_sources.append({"label": label, "path": path, "count": len(recs)})
        for r in recs:
            rec = normalize_record(r, "_tmp", label, path)
            rec["_export_label"] = label
            records.append(rec)
    # assign ids (keep original id when it is a clean identifier, else R###)
    records = assign_ids(records)
    for rec in records:
        rec.pop("_export_label", None)
        rec.pop("_not_a_record", None)

    rq = find_key(case, ["research_question", "question", "objective", "research_objective", "rq", "aim", "pico_question"])
    if isinstance(rq, dict):
        rq = " | ".join(f"{k}: {_s(v)}" for k, v in rq.items())
    rq = _s(rq).strip()

    criteria = parse_criteria(case) if case else parse_criteria({})
    queries = parse_queries(case) if case else []
    contract, contract_path = parse_contract(case)

    protocol_scope = {}
    for key in ("databases", "date_range", "search_date", "search_dates", "languages", "language", "inclusion_window", "pubmed_query", "search_limit", "coverage", "snapshot"):
        got, gp = find_with_path(case, [key])
        if got is not None and not isinstance(got, (dict, list)):
            protocol_scope[key] = _s(got)
        elif got is not None and isinstance(got, (list, dict)):
            protocol_scope[key] = got
    # do not mistake the record arrays for protocol scope

    norm = {
        "case_id": case_id,
        "generated_at": now_iso(),
        "input_dir": str(inp),
        "research_question": rq,
        "record_sources": record_sources,
        "count": len(records),
        "records": records,
        "protocol_scope": protocol_scope,
        "snapshot_note": "Finite snapshot supplied by the organizer; no live database search or global recall is claimed.",
    }
    save_json(work / "records_norm.json", norm)
    save_json(work / "criteria.json", criteria)
    save_json(work / "queries.json", {"queries": queries, "protocol_scope": protocol_scope})
    save_json(work / "output_contract.json", {"fields": contract, "source_path": contract_path})
    input_map = {
        "case_id": case_id,
        "input_dir": str(inp),
        "files": [{"path": str(p.relative_to(inp)), "bytes": p.stat().st_size} for p in files],
        "case_path": str(case_path.relative_to(inp)) if case_path else None,
        "top_level_keys": sorted(case.keys()) if isinstance(case, dict) else [],
        "research_question": rq,
        "record_sources": record_sources,
        "record_count": len(records),
        "criteria_version": criteria["version"],
        "criteria_source": criteria["source_ref"],
        "criteria_fallback_defaults": criteria["fallback_defaults"],
        "inclusion_count": len(criteria["inclusion"]),
        "exclusion_count": len(criteria["exclusion"]),
        "queries": queries,
        "protocol_scope": protocol_scope,
        "output_contract_fields": list(contract.keys()),
        "generated_at": norm["generated_at"],
    }
    save_json(work / "input_map.json", input_map)

    print(f"CASE_ID: {case_id}")
    print(f"INPUT_FILES: {len(files)} (case.json={'yes' if case_path else 'no'})")
    print(f"RESEARCH_QUESTION: {rq[:200] or '(not found; read task.md and record it in screening protocol)'}")
    print(f"RECORD_SOURCES: {len(record_sources)}")
    for s in record_sources:
        print(f"  - {s['label']}: {s['count']} records  [{s['path']}]")
    print(f"RECORDS_TOTAL: {len(records)}")
    print(f"CRITERIA: version={criteria['version']} source={criteria['source_ref']} inclusion={len(criteria['inclusion'])} exclusion={len(criteria['exclusion'])} fallback_defaults={criteria['fallback_defaults']}")
    for c in criteria["all"]:
        print(f"  {c['id']}: [{c['type']}] {c['text'][:140]}")
    print(f"QUERIES: {len(queries)}")
    for q in queries:
        print(f"  - {q['id']} {q.get('source', q.get('database', ''))}: {q['query'][:120]}")
    print(f"OUTPUT_CONTRACT: {list(contract.keys()) or '(none found; use default deliverables)'}")
    print(f"WROTE: {work}/input_map.json records_norm.json criteria.json queries.json output_contract.json")
    if not records:
        print("WARNING: no bibliographic record list was detected. Inspect input_map.json and write records_norm.json manually from the actual input files.")


if __name__ == "__main__":
    main()
