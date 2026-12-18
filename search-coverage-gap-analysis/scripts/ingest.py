#!/usr/bin/env python3
"""Discover and normalise a search-coverage case from /input.

Reads /input (JSON/JSONL/CSV/MD/TXT) and writes:
  work/inputs.json        normalised references, queries, records, states, research question
  work/ingest_report.json what was detected where, warnings, file hashes
  work/graph_nodes.json   retained reference-graph nodes if present (for manual selection)

Auto-detection is heuristic. If roles are wrong, write work/mapping.json and rerun:
  {"reference_lists": [{"file": "refs.json", "path": ["known_relevant"]}],
   "queries": [{"file": "log.json", "path": ["queries"]}],
   "records": [{"file": "export.json", "path": ["records"]}],
   "states":  [{"file": "states.json", "path": ["states"]}]}

Usage: python3 ingest.py --input /input --work /app/work [--mapping work/mapping.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q

REF_KEYS = {"reference_set", "known_relevant", "known_set", "gold_set", "known_references",
            "included_references", "reference_papers", "gold_standard", "reference_list",
            "review_references", "core_references", "references"}
QUERY_KEYS = {"queries", "query_log", "search_queries", "query_history", "search_log",
              "search_queries_log", "strategies", "query_plan", "query_logs", "searches"}
RECORD_KEYS = {"records", "results", "hits", "works", "items", "candidates", "retrieved",
               "documents", "papers", "response", "data", "search_results", "retrieved_records",
               "imported_records", "added_records", "records_list", "matched_records"}
STATE_KEYS = {"states", "import_states", "snapshots", "iterations", "imports", "incremental_states"}


def get_str(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if v is not None and not isinstance(v, (dict, list)):
            return str(v).strip()
    return ""


def gather(d, keys, fn=None):
    vals = []
    for k in keys:
        if k in d and d[k] is not None:
            v = fn(d[k]) if fn else d[k]
            if isinstance(v, list):
                vals.extend(v)
            elif v:
                vals.append(v)
    return vals


def flatten_strings(v, out=None):
    out = [] if out is None else out
    if isinstance(v, str):
        out.append(v)
    elif isinstance(v, list):
        for x in v:
            flatten_strings(x, out)
    elif isinstance(v, dict):
        for k, x in v.items():
            if isinstance(x, (str, list, dict)):
                flatten_strings(x, out)
    return out


def normalize_identifiers(d):
    ids = {}
    raw_id_maps = []
    for key in ("identifiers", "ids", "externalIds", "external_ids", "id_map", "ids_map"):
        if isinstance(d.get(key), dict):
            raw_id_maps.append(d[key])
    for m in raw_id_maps:
        for k, v in m.items():
            kl = k.lower()
            if "doi" in kl and "doi" not in ids:
                ids["doi"] = Q.norm_doi(v)
            elif "pmid" in kl or "pubmed" in kl:
                ids.setdefault("pmid", Q.norm_pmid(v))
            elif "pmcid" in kl:
                ids.setdefault("pmcid", Q.norm_pmcid(v))
            elif "arxiv" in kl:
                ids.setdefault("arxiv", Q.norm_arxiv(v))
            elif "openalex" in kl:
                ids.setdefault("openalex", str(v).lower() if v else None)
            elif "corpus" in kl or kl in ("s2", "semantic_scholar", "semantic_scholar_id"):
                ids.setdefault("s2", str(v) if v else None)

    doi_raw = get_str(d, ["doi", "DOI", "paper_doi", "doi_url", "DOIURL"])
    if doi_raw:
        ids.setdefault("doi", Q.norm_doi(doi_raw))
        if not ids.get("doi") and "doi" in doi_raw.lower():
            ids["invalid_doi"] = doi_raw
    for key in ("pmid", "PMID", "pubmed", "pubmed_id", "PubMed", "pm_id"):
        if d.get(key) is not None and "pmid" not in ids:
            ids["pmid"] = Q.norm_pmid(d[key])
    for key in ("pmcid", "PMCID", "pmc_id"):
        if d.get(key) is not None:
            ids.setdefault("pmcid", Q.norm_pmcid(d[key]))
    for key in ("arxiv", "arXiv", "arxiv_id", "eprint"):
        if d.get(key) is not None:
            ids.setdefault("arxiv", Q.norm_arxiv(str(d[key])))
    for key in ("openalex", "openalex_id", "OpenAlex", "openalexId"):
        if d.get(key) is not None:
            ids.setdefault("openalex", str(d[key]).lower())
    for key in ("corpusId", "corpus_id", "s2", "s2_id", "semantic_scholar_id"):
        if d.get(key) is not None:
            ids.setdefault("s2", str(d[key]))
    # generic identifier string(s): "doi:10.xxxx", "pmid:123", urls
    for raw in gather(d, ["identifier", "identifiers", "ids", "externalId", "id"]):
        if isinstance(raw, str):
            s = raw.strip()
            if Q.norm_doi(s):
                ids.setdefault("doi", Q.norm_doi(s))
            if Q.norm_pmid(s):
                ids.setdefault("pmid", Q.norm_pmid(s))
            if Q.norm_arxiv(s):
                ids.setdefault("arxiv", Q.norm_arxiv(s))
    for key in ("url", "URL", "link", "landing_page", "doi_url"):
        u = d.get(key)
        if isinstance(u, str):
            ids.setdefault("url", u)
            if "doi.org/" in u:
                ids.setdefault("doi", Q.norm_doi(u.split("doi.org/")[-1]))
            m = re.search(r"pubmed/(\d+)", u)
            if m:
                ids.setdefault("pmid", m.group(1))
    ids = {k: v for k, v in ids.items() if v}
    return ids


def paper_view(item):
    v = dict(item)
    for k in ("metadata", "biblio", "work", "paper", "bibliographic", "record", "document"):
        if isinstance(item.get(k), dict):
            for kk, vv in item[k].items():
                v.setdefault(kk, vv)
    if isinstance(item.get("source"), dict):
        for kk, vv in item["source"].items():
            v.setdefault(kk, vv)
    return v


def looks_like_paper(d):
    if not isinstance(d, dict):
        return False
    v = paper_view(d)
    keys = {k.lower() for k in v}
    if keys & {"title", "display_name", "paper_title"}:
        return True
    ids = normalize_identifiers(v)
    return bool(ids) and (keys & {"year", "authors", "author", "venue", "journal", "abstract", "id"})


def looks_like_query(d):
    if not isinstance(d, dict):
        return False
    keys = {k.lower() for k in d}
    return bool(keys & {"query", "q", "expression", "query_string", "search_query", "query_text",
                        "search", "terms", "keywords", "strategy", "query_expression"})


def normalize_paper(item, rid, origin_file, origin_path):
    v = paper_view(item)
    ids = normalize_identifiers(v)
    title = get_str(v, ["title", "Title", "ti", "display_name", "paper_title", "article_title"])
    authors = Q.norm_authors(v.get("author") or v.get("authors") or v.get("author_list")
                             or v.get("authorList") or v.get("creators") or v.get("byline"))
    year = Q.norm_year(v.get("year") or v.get("publication_year") or v.get("pub_year")
                       or v.get("issued") or v.get("published") or v.get("published_print")
                       or v.get("published_online") or v.get("pubdate") or v.get("date"))
    venue = get_str(v, ["venue", "journal", "container_title", "container-title", "host_venue",
                        "journal_title", "source_title", "publication", "journal_name"])
    abstract = get_str(v, ["abstract", "abstractText", "abstract_text", "summary", "description"])
    status = get_str(v, ["status", "record_status", "availability", "state"]).lower()
    unavail = bool(v.get("withdrawn") or v.get("retracted") or v.get("unavailable") or v.get("available") is False
                   or status in ("withdrawn", "retracted", "unavailable", "no_fulltext"))
    return {
        "ref_id": rid,
        "title": title,
        "authors": authors,
        "year": year,
        "venue": venue,
        "identifiers": ids,
        "abstract": abstract,
        "inclusion_basis": get_str(v, ["inclusion_basis", "reason", "known_relevant_reason", "inclusion_reason",
                                       "relevance_basis", "why_included"]) or "provided known-relevant set item",
        "unavailable": unavail,
        "unavailable_reason": get_str(v, ["unavailable_reason", "status_note", "withdrawn_reason", "note"])
        if unavail else "",
        "origin_file": origin_file,
        "origin_path": origin_path,
        "raw": item,
    }


def normalize_query(item, qid, origin_file, origin_path, state_id=None):
    expr_parts = []
    for k in ("query", "q", "expression", "query_string", "search_query", "query_text", "search",
              "terms", "keywords", "strategy", "query_expression", "term"):
        if k in item and item[k] is not None:
            if k in ("terms", "keywords") and isinstance(item[k], list) and len(item[k]) > 1:
                expr_parts.append(" OR ".join(f'"{x}"' if " " in str(x) else str(x) for x in item[k]))
            else:
                expr_parts.extend(flatten_strings(item[k]))
    expression = " ".join(x.strip() for x in expr_parts if str(x).strip())
    # fields
    fields_raw = None
    for k in ("fields", "field", "search_fields", "field_list", "fieldnames", "scope"):
        if k in item and item[k] is not None:
            fields_raw = item[k]
            break
    fields = []
    if isinstance(fields_raw, str):
        fl = fields_raw.lower()
        if any(x in fl for x in ("all", "any", "every", "*", "full")):
            fields = ["all"]
        else:
            fields = [x.strip() for x in re.split(r"[,;|/+ ]+", fl) if x.strip()]
    elif isinstance(fields_raw, list):
        for x in fields_raw:
            if isinstance(x, str):
                xl = x.lower().strip()
                if any(y in xl for y in ("all", "any", "full", "*")):
                    fields.append("all")
                else:
                    fields.append(xl)
    elif isinstance(fields_raw, dict):
        fields = [k.lower() for k, v in fields_raw.items() if v]
    fields = sorted(set(fields)) or ["unspecified"]
    if "title" in fields and any(f in fields for f in ("abstract", "abstracttext", "summary")):
        fields = ["title", "abstract"] + [f for f in fields if f not in ("title", "abstract")]

    def _yearize(v):
        if v is None:
            return None
        if isinstance(v, (int, float)):
            return int(v) if 1500 <= int(v) <= 2100 else None
        m = re.search(r"(1[5-9]\d{2}|20\d{2})", str(v))
        return int(m.group(1)) if m else None

    dfrom = dto = None
    for k in ("date_from", "from", "start_date", "from_year", "year_from", "start", "begin", "since"):
        if item.get(k) is not None:
            dfrom = _yearize(item[k]); break
    for k in ("date_to", "to", "end_date", "to_year", "year_to", "end", "until"):
        if item.get(k) is not None:
            dto = _yearize(item[k]); break
    if dfrom is None and dto is None:
        for k in ("date_range", "date_window", "window", "date", "publication_date", "year_range", "years"):
            if item.get(k) is not None:
                ys = re.findall(r"(1[5-9]\d{2}|20\d{2})", str(item[k]))
                if ys:
                    dfrom, dto = int(ys[0]), int(ys[-1])
                    break
    if isinstance(item.get("filters"), dict):
        f = item["filters"]
        if dfrom is None:
            dfrom = _yearize(f.get("date_from") or f.get("from") or f.get("year_from") or f.get("start_date"))
        if dto is None:
            dto = _yearize(f.get("date_to") or f.get("to") or f.get("year_to") or f.get("end_date"))
        if not fields or fields == ["unspecified"]:
            fl = f.get("fields") or f.get("search_fields")
            if isinstance(fl, str):
                fields = ["all"] if any(x in fl.lower() for x in ("all", "any", "*")) else \
                    [x.strip().lower() for x in re.split(r"[,;| ]+", fl) if x.strip()] or ["unspecified"]
    source = ""
    for k in ("source", "database", "db", "provider", "source_name", "platform", "endpoint", "source_db"):
        if item.get(k) is not None:
            v = item[k]
            if isinstance(v, dict):
                v = v.get("name") or v.get("id") or v.get("source") or ""
            source = str(v).strip()
            if source:
                break
    top_k = None
    for k in ("top_k", "topk", "limit", "max_results", "top", "n_results", "max_records", "page_size"):
        if item.get(k) is not None:
            try:
                top_k = int(item[k])
                break
            except Exception:
                pass
    return {
        "query_id": qid,
        "expression": expression,
        "source": source or "unspecified",
        "fields": fields,
        "date_from": dfrom,
        "date_to": dto,
        "top_k": top_k,
        "state_id": state_id,
        "executed_at": get_str(item, ["executed_at", "timestamp", "date", "run_at", "time"]),
        "origin_file": origin_file,
        "origin_path": origin_path,
        "raw": item,
    }


def normalize_record(item, rid, origin_file, origin_path, state_id, default_query=None):
    v = paper_view(item)
    base = normalize_paper(item, rid, origin_file, origin_path)
    rec = {
        "record_id": rid,
        "title": base["title"],
        "authors": base["authors"],
        "year": base["year"],
        "venue": base["venue"],
        "identifiers": base["identifiers"],
        "abstract": base["abstract"],
        "source": get_str(v, ["source", "database", "db", "provider", "source_name", "platform"]) or "unspecified",
        "query_id": get_str(v, ["query_id", "queryId", "qid", "query", "query_ref"]) or default_query or "",
        "rank": None,
        "score": None,
        "state_id": state_id or get_str(v, ["state_id", "import_state", "state", "import", "snapshot", "iteration"]) or None,
        "origin_file": origin_file,
        "origin_path": origin_path,
        "raw": item,
    }
    for k in ("rank", "position", "order", "hit_rank"):
        if v.get(k) is not None:
            try:
                rec["rank"] = int(v[k]); break
            except Exception:
                pass
    for k in ("score", "relevance", "relevance_score", "similarity", "weight", "rank_score"):
        if isinstance(v.get(k), (int, float)):
            rec["score"] = float(v[k]); break
    return rec


def find_lists(obj, path=()):
    """Yield (path, key, list) for lists of dicts (recursively)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:5]):
                yield (list(path) + [k], k, v)
            if isinstance(v, (dict, list)):
                yield from find_lists(v, list(path) + [k])
    elif isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj[:5]):
        yield (list(path), "", obj)


def classify_list(path, key, items, filename):
    kl = key.lower()
    stem = Path(filename).stem.lower()
    if any(x in kl for x in ("reference_graph", "citation_graph", "graph")) or "graph" in path:
        return "graph"
    if kl in STATE_KEYS:
        return "states"
    if kl in REF_KEYS or (("reference" in kl or "known" in kl) and "reference" not in path and "graph" not in kl):
        if all(looks_like_paper(x) for x in items[:5]) and not looks_like_query(items[0]):
            return "reference"
    if kl in QUERY_KEYS or "quer" in kl or (kl in ("search",) and looks_like_query(items[0])):
        return "query"
    if kl in RECORD_KEYS or ("record" in kl or "result" in kl or "hit" in kl):
        if all(looks_like_paper(x) for x in items[:5]):
            return "record"
    # file-name hints
    if any(s in stem for s in ("reference_set", "known_relevant", "gold_set", "known_references", "review_references")):
        if all(looks_like_paper(x) for x in items[:5]):
            return "reference"
    if "quer" in stem and all(looks_like_query(x) or isinstance(x, dict) for x in items[:5]):
        return "query"
    if any(s in stem for s in ("record", "result", "export", "hit", "import", "snapshot")) and all(looks_like_paper(x) for x in items[:5]):
        return "record"
    return None


def load_docs(input_dir: Path, files):
    docs = []
    for p in files:
        r = Q.rel(p, input_dir)
        name = p.name.lower()
        if name in ("task.md", "config.json", "challenge.json"):
            continue
        ext = p.suffix.lower()
        try:
            if ext == ".json":
                obj = json.loads(Q.read_text(p))
                docs.append({"file": r, "kind": "json", "obj": obj})
            elif ext in (".jsonl", ".ndjson"):
                items = []
                for line in Q.read_text(p).splitlines():
                    line = line.strip()
                    if line:
                        try:
                            items.append(json.loads(line))
                        except Exception:
                            pass
                docs.append({"file": r, "kind": "jsonl", "obj": items})
            elif ext in (".csv", ".tsv"):
                delim = "\t" if ext == ".tsv" else ","
                with open(p, newline="", encoding="utf-8", errors="replace") as f:
                    rows = list(csv.DictReader(f, delimiter=delim))
                docs.append({"file": r, "kind": "csv", "obj": rows})
        except Exception as e:
            docs.append({"file": r, "kind": "error", "error": str(e)})
    return docs


def extract_states_from_docs(docs):
    """Return (states, queries, records) aggregated over all explicit state containers."""
    states, queries, records = [], [], []
    rec_auto = 0
    found = False
    for doc in docs:
        if doc.get("kind") != "json":
            continue
        obj = doc["obj"]
        if not isinstance(obj, dict):
            continue
        for key in STATE_KEYS:
            val = obj.get(key)
            if not (isinstance(val, list) and val and all(isinstance(x, dict) for x in val)):
                continue
            if not any(any(k in st for k in ("records", "results", "hits", "works", "items", "queries", "imported"))
                       for st in val):
                continue
            for idx, st in enumerate(val):
                found = True
                sid = str(st.get("state_id") or st.get("id") or st.get("import_id") or st.get("snapshot_id")
                          or st.get("iteration") or st.get("name") or f"state-{len(states) + 1}")
                order = st.get("order") or st.get("sequence") or st.get("index")
                if order is None:
                    nums = re.findall(r"(\d+)", sid)
                    order = int(nums[-1]) if nums else (len(states) + 1)
                try:
                    order = int(order)
                except Exception:
                    order = len(states) + 1
                st_queries, qkey = [], None
                for qk in ("queries", "query_log", "searches", "query_plan", "search_queries", "query_logs"):
                    if isinstance(st.get(qk), list):
                        st_queries, qkey = st[qk], qk
                        break
                st_records, rkey = [], None
                for rk in ("records", "results", "hits", "works", "items", "imported_records",
                           "added_records", "retrieved", "papers"):
                    if isinstance(st.get(rk), list):
                        st_records, rkey = st[rk], rk
                        break
                qids = []
                for qi, q in enumerate(st_queries):
                    if not isinstance(q, dict):
                        continue
                    qid = str(q.get("query_id") or q.get("id") or q.get("qid") or q.get("name") or f"{sid}-Q{qi + 1}")
                    nq = normalize_query(q, qid, doc["file"],
                                         Q.jpath([key, idx, qkey, qi]) if qkey else Q.jpath([key, idx, qi]), sid)
                    nq["query_id"] = qid
                    queries.append(nq)
                    qids.append(qid)
                default_q = qids[0] if len(qids) == 1 else None
                st_rec_ids = []
                for ri, rec in enumerate(st_records):
                    if not isinstance(rec, dict) or not looks_like_paper(rec):
                        continue
                    rec_auto += 1
                    rid = str(rec.get("record_id") or rec.get("id") or f"D{rec_auto:04d}")
                    nr = normalize_record(rec, rid, doc["file"],
                                          Q.jpath([key, idx, rkey, ri]) if rkey else Q.jpath([key, idx, ri]),
                                          sid, default_q)
                    nr["state_id"] = sid
                    records.append(nr)
                    st_rec_ids.append(rid)
                states.append({
                    "state_id": sid,
                    "label": str(st.get("label") or st.get("name") or st.get("description") or sid),
                    "order": order,
                    "query_ids": list(dict.fromkeys(qids + [str(x) for x in (st.get("query_ids") or [])])),
                    "record_ids": st_rec_ids,
                    "description": str(st.get("description") or st.get("note") or st.get("notes") or ""),
                })
    if not found:
        return None
    # de-duplicate states by state_id (keep first) and re-index queries/records already attached
    seen, uniq = set(), []
    for st in states:
        if st["state_id"] in seen:
            continue
        seen.add(st["state_id"])
        uniq.append(st)
    return uniq, queries, records, docs[0]["file"] if docs else None, "states"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--mapping", default="")
    args = ap.parse_args()
    input_dir, work = Path(args.input), Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    if not input_dir.exists():
        Q.die(f"input directory not found: {input_dir}")
    files = Q.list_input_files(input_dir)
    docs = load_docs(input_dir, files)
    report = {"files": [{"path": Q.rel(p, input_dir), "size": p.stat().st_size,
                         "sha256": Q.sha256_bytes(p.read_bytes())} for p in files],
              "detected": {}, "warnings": [], "notes": []}

    case = {}
    case_file = None
    for d in docs:
        if d["file"] == "case.json" and d.get("kind") == "json" and isinstance(d["obj"], dict):
            case = d["obj"]; case_file = d["file"]; break
    if not case:
        for d in docs:
            if d.get("kind") == "json" and isinstance(d["obj"], dict) and ("case_id" in d["obj"] or "output_contract" in d["obj"]):
                case = d["obj"]; case_file = d["file"]; break

    mapping = {}
    mp = args.mapping or (work / "mapping.json")
    if Path(mp).exists():
        mapping = Q.read_json(mp) or {}

    def explicit_lists(key):
        out = []
        for spec in mapping.get(key) or []:
            f, path = spec.get("file"), spec.get("path")
            for d in docs:
                if d["file"] == f:
                    try:
                        val = Q.get_path(d["obj"], path) if path else d["obj"]
                    except Exception:
                        continue
                    if isinstance(val, list):
                        out.append((d["file"], path or [], val))
        return out

    ref_lists, query_lists, record_lists, state_lists, graph_lists = [], [], [], [], {}
    states_mode = None
    if explicit_lists("states"):
        spec = mapping["states"][0]
        for d in docs:
            if d["file"] == spec.get("file") and d.get("kind") == "json":
                try:
                    val = Q.get_path(d["obj"], spec.get("path")) if spec.get("path") else d["obj"]
                except Exception:
                    val = None
                if isinstance(val, list):
                    keyname = spec["path"][-1] if spec.get("path") else "states"
                    states_mode = extract_states_from_docs([{"file": d["file"], "kind": "json", "obj": {keyname: val}}])
                break
    if states_mode is None:
        states_mode = extract_states_from_docs(docs)

    if mapping.get("references") or mapping.get("reference_lists"):
        ref_lists = explicit_lists("references") or explicit_lists("reference_lists")
    if mapping.get("queries"):
        query_lists = explicit_lists("queries")
    if mapping.get("records"):
        record_lists = explicit_lists("records")

    if states_mode is not None:
        states, queries_state, records_state, sfile, skey = states_mode
    else:
        states, queries_state, records_state, sfile, skey = [], [], [], None, None

    # Generic discovery for references/graph (+ queries/records when no state containers and no mapping)
    for d in docs:
        if d.get("kind") not in ("json", "jsonl", "csv"):
            continue
        obj = d["obj"]
        if d.get("kind") == "jsonl":
            lists = [([], "", obj)] if obj and all(isinstance(x, dict) for x in obj[:5]) else []
        else:
            lists = list(find_lists(obj, [])) if d.get("kind") == "json" else [([], "", obj)]
        for path, key, items in lists:
            if not items:
                continue
            role = classify_list(path, key, items, d["file"])
            if role == "graph":
                nodes = []
                for container_key in ("nodes", "papers", "references", "items", "works"):
                    for subpath, subkey, sub in find_lists(obj, []):
                        if subkey == container_key and all(isinstance(x, dict) for x in sub[:5]):
                            nodes.extend(sub)
                            break
                    if nodes:
                        break
                if not nodes:
                    nodes = [x for x in items if looks_like_paper(x)]
                graph_lists[d["file"]] = nodes
                continue
            if role == "reference":
                if not (mapping.get("references") or mapping.get("reference_lists")):
                    ref_lists.append((d["file"], path, items))
            elif role == "query" and states_mode is None and not mapping.get("queries"):
                query_lists.append((d["file"], path, items))
            elif role == "record" and states_mode is None and not mapping.get("records"):
                record_lists.append((d["file"], path, items))

    # de-duplicate lists by (file, path)
    def uniq(lst):
        seen, out = set(), []
        for f, path, items in lst:
            k = (f, tuple(path))
            if k in seen:
                continue
            seen.add(k)
            out.append((f, path, items))
        return out

    ref_lists, query_lists, record_lists = uniq(ref_lists), uniq(query_lists), uniq(record_lists)

    # normalise reference candidates
    ref_candidates, ref_origin_files = [], []
    for f, path, items in ref_lists:
        base = len(ref_candidates)
        for i, item in enumerate(items):
            if not isinstance(item, dict) or not looks_like_paper(item):
                continue
            rid = f"R{base + i + 1:03d}"
            ref_candidates.append(normalize_paper(item, rid, f, Q.jpath(path) + f"[{i}]"))
        ref_origin_files.append(f)

    # normalise queries/records (state mode or generic)
    queries, records = [], []
    if states_mode is not None:
        queries, records = queries_state, records_state
        # global queries outside states that belong to states via query_ids (rare)
        states_by_id = {s["state_id"]: s for s in states}
        q_by_id = {q["query_id"]: q for q in queries}
        for s in states:
            for qid in s["query_ids"]:
                if qid not in q_by_id:
                    report["warnings"].append(f"state {s['state_id']} references unknown query {qid}")
        # assign queries without state via state query_ids
        for q in queries:
            if not q.get("state_id"):
                for s in states:
                    if q["query_id"] in s["query_ids"]:
                        q["state_id"] = s["state_id"]; break
        # assign records without state via query_ids or single state
        for r in records:
            if not r.get("state_id"):
                if r.get("query_id"):
                    for s in states:
                        if r["query_id"] in s["query_ids"]:
                            r["state_id"] = s["state_id"]; break
            if not r.get("state_id"):
                r["state_id"] = states[-1]["state_id"] if len(states) > 1 else states[0]["state_id"]
    else:
        qseen, rseen = 0, 0
        for f, path, items in query_lists:
            for i, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                qseen += 1
                qid = str(item.get("query_id") or item.get("id") or item.get("qid") or item.get("name") or f"Q{qseen:03d}")
                q = normalize_query(item, qid, f, Q.jpath(path) + f"[{i}]")
                q["state_id"] = q.get("state_id") or str(item.get("state") or item.get("import_state")) if (item.get("state") or item.get("import_state")) else q.get("state_id")
                queries.append(q)
        for f, path, items in record_lists:
            for i, item in enumerate(items):
                if not isinstance(item, dict) or not looks_like_paper(item):
                    continue
                rseen += 1
                rid = str(item.get("record_id") or item.get("id") or f"D{rseen:04d}")
                records.append(normalize_record(item, rid, f, Q.jpath(path) + f"[{i}]", None))
        if not states:
            state_ids = []
            for q in queries:
                if q.get("state_id") and q["state_id"] not in state_ids:
                    state_ids.append(q["state_id"])
            for r in records:
                if r.get("state_id") and r["state_id"] not in state_ids:
                    state_ids.append(r["state_id"])
            if not state_ids:
                states = [{"state_id": "all", "label": "all supplied records", "order": 1,
                           "query_ids": [q["query_id"] for q in queries], "record_ids": [r["record_id"] for r in records],
                           "description": "single state built from all supplied records"}]
                for q in queries:
                    q["state_id"] = "all"
                for r in records:
                    r["state_id"] = "all"
            else:
                states = [{"state_id": sid, "label": sid, "order": i + 1,
                           "query_ids": [q["query_id"] for q in queries if q["state_id"] == sid],
                           "record_ids": [r["record_id"] for r in records if r["state_id"] == sid],
                           "description": ""} for i, sid in enumerate(state_ids)]

    # research question / scope
    rq = ""
    for k in ("research_question", "question", "research_topic", "topic"):
        if isinstance(case.get(k), str) and case[k].strip():
            rq = case[k].strip(); break
    if not rq:
        for p in input_dir.rglob("*"):
            if p.is_file() and "research" in p.name.lower() and p.suffix.lower() in (".md", ".txt") and "question" in p.name.lower():
                rq = Q.read_text(p).strip(); break
    if not rq:
        rq = str(case.get("task_instruction") or "")[:600]

    inputs = {
        "schema": "search-coverage-inputs/v1",
        "case_id": case.get("case_id") or case.get("id") or "unknown-case",
        "generated_at": Q.now(),
        "input_dir": str(input_dir),
        "task_instruction": case.get("task_instruction", ""),
        "output_contract": case.get("output_contract", {}) or {},
        "research_question": rq,
        "scope": case.get("scope") or case.get("inclusion_criteria") or {},
        "reference_candidates": ref_candidates,
        "reference_origin": {"files": list(dict.fromkeys(ref_origin_files)), "from_results": False,
                             "role": "reference_set_or_known_relevant"},
        "queries": queries,
        "records": records,
        "states": states,
        "quality_workflow": case.get("quality_workflow") or case.get("quality") or {},
        "budget": case.get("budget") or case.get("query_budget") or case.get("resource_budget") or {},
    }
    Q.write_json(work / "inputs.json", inputs)
    if graph_lists:
        Q.write_json(work / "graph_nodes.json", {"files": list(graph_lists), "nodes": graph_lists})
    report["detected"] = {
        "case_file": case_file,
        "references": {"files": sorted(set(ref_origin_files)), "count": len(ref_candidates)},
        "queries": {"count": len(queries), "files": sorted({q["origin_file"] for q in queries})},
        "records": {"count": len(records), "files": sorted({r["origin_file"] for r in records})},
        "states": [{"state_id": s["state_id"], "order": s["order"], "queries": len(s["query_ids"]),
                    "records": len(s["record_ids"])} for s in states],
        "graph_nodes": sum(len(v) for v in graph_lists.values()),
        "mapping_used": bool(mapping),
    }
    Q.write_json(work / "ingest_report.json", report)

    print(f"INGEST OK: case={inputs['case_id']} references={len(ref_candidates)} queries={len(queries)} "
          f"records={len(records)} states={len(states)} graph_nodes={report['detected']['graph_nodes']}")
    print("  reference files: " + ", ".join(inputs["reference_origin"]["files"]))
    print("  states: " + ", ".join(f"{s['state_id']}(Q={len(s['query_ids'])},R={len(s['record_ids'])})" for s in states))
    if not ref_candidates:
        print("  WARN: no reference set auto-detected. Write work/reference_candidates.json (known-relevant "
              "papers with inclusion_basis + source_locator) and rerun refset.py; never build the denominator "
              "from the search results.")
    for w in report["warnings"]:
        print("  WARN:", w)


if __name__ == "__main__":
    main()
