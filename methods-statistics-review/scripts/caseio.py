"""caseio.py -- tolerant reader for the hidden methods/statistics-review case package.

The hidden `/input/case.json` is produced by the organiser.  Field names can
vary slightly between case packs, so this module discovers the paragraph and
question lists structurally instead of hard-coding one schema.  It only uses
the Python standard library.

Public API (import):
    case = load_case(path)
    case = {
      "path": str,
      "meta": {"case_id","paper_id","material_version", ...},
      "paragraphs": [{"id": "P12", "text": "...", "section": "...", "kind": "..."}],
      "questions":  [{"id": "Q1", "text": "...", "sub_parts": ["..."]}],
      "raw_keys": [...], "warnings": [...]
    }
CLI:
    python3 caseio.py --case /input/case.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys


TEXT_KEYS = ("text", "content", "paragraph", "body", "sentence", "paragraph_text",
             "passage", "value")
ID_KEYS = ("paragraph_id", "para_id", "id", "pid", "p_id", "label", "number",
           "index", "paragraph_number")
QUESTION_TEXT_KEYS = ("question", "question_text", "text", "query", "prompt",
                      "content")
QUESTION_ID_KEYS = ("question_id", "qid", "id", "label", "number", "index")
SECTION_KEYS = ("section", "section_title", "heading", "section_name", "chapter")
KIND_KEYS = ("kind", "type", "role", "category", "content_type")


def _norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _walk(node, path=""):
    """Yield (path, value) for every node in a JSON-ish tree."""
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")


def _first_key(d: dict, keys):
    for k in keys:
        if k in d and d[k] is not None:
            return k, d[k]
    return None, None


def _looks_like_paragraph_list(lst) -> bool:
    if not isinstance(lst, list) or not lst:
        return False
    dicts = [x for x in lst if isinstance(x, dict)]
    if len(dicts) < max(1, int(0.8 * len(lst))):
        return False
    hits = 0
    for x in dicts:
        has_id = _first_key(x, ID_KEYS)[0] is not None or "paragraph_id" in x
        has_text = any(isinstance(x.get(k), str) and len(x.get(k, "")) >= 20
                       for k in TEXT_KEYS)
        if has_text and (has_id or len(dicts) > 3):
            hits += 1
    return hits >= max(1, int(0.7 * len(dicts)))


def _looks_like_question_list(lst) -> bool:
    if not isinstance(lst, list) or not lst:
        return False
    dicts = [x for x in lst if isinstance(x, dict)]
    if not dicts:
        # list of plain strings can be questions too, but only if not paragraph-like
        return all(isinstance(x, str) and 5 <= len(x) <= 2000 for x in lst)
    hits = 0
    for x in dicts:
        qt = _first_key(x, QUESTION_TEXT_KEYS)[1]
        qi = _first_key(x, QUESTION_ID_KEYS)[1]
        if isinstance(qt, str) and qt.strip() and (qi is not None or any(
                k in x for k in ("sub_questions", "subparts", "parts", "sub_parts"))):
            hits += 1
    return hits >= max(1, int(0.7 * len(dicts)))


def _para_from(d: dict, idx: int) -> dict:
    _, pid = _first_key(d, ID_KEYS)
    if pid is None:
        pid = f"P{idx + 1}"
    if not isinstance(pid, str):
        pid = str(pid)
    _, text = _first_key(d, TEXT_KEYS)
    if text is None:
        # join any string fields that look like text
        text = " ".join(v for k, v in d.items()
                        if isinstance(v, str) and k not in ID_KEYS)
    _, sec = _first_key(d, SECTION_KEYS)
    _, kind = _first_key(d, KIND_KEYS)
    out = {"id": pid.strip(), "text": str(text).strip()}
    if sec:
        out["section"] = _norm_space(str(sec))
    if kind:
        out["kind"] = str(kind)
    return out


def _question_from(d, idx: int) -> dict:
    if isinstance(d, str):
        return {"id": f"Q{idx + 1}", "text": str(d).strip(), "sub_parts": []}
    _, qid = _first_key(d, QUESTION_ID_KEYS)
    if qid is None:
        qid = f"Q{idx + 1}"
    _, text = _first_key(d, QUESTION_TEXT_KEYS)
    if text is None:
        text = ""
    subs = []
    for k in ("sub_questions", "subparts", "sub_parts", "parts", "items"):
        v = d.get(k)
        if isinstance(v, list):
            for s in v:
                if isinstance(s, str):
                    subs.append(_norm_space(s))
                elif isinstance(s, dict):
                    _, st = _first_key(s, QUESTION_TEXT_KEYS + ("part", "label"))
                    if st:
                        subs.append(_norm_space(str(st)))
            if subs:
                break
    out = {"id": str(qid).strip(), "text": str(text).strip(),
           "sub_parts": subs}
    return out


def _meta_of(raw: dict) -> dict:
    meta = {}
    for k in ("case_id", "paper_id", "material_version", "task_id", "paper_title",
              "title", "version", "difficulty", "domain", "task"):
        if k in raw:
            meta[k] = raw[k]
    # nested identifiers
    for path, node in _walk(raw):
        if not isinstance(node, dict):
            continue
        for k in ("case_id", "paper_id", "material_version"):
            if k in node and isinstance(node[k], (str, int)) and k not in meta:
                meta[k] = node[k]
    return meta



CONTRACT_FIELD_HINTS = ("required_fields", "fields", "required", "properties",
                        "output_fields", "deliverables", "artifacts")


def contract_fields(raw: dict) -> tuple[list[str], object]:
    """Discover field names named by `output_contract` (heuristic, non-fatal).

    Recognises: list of names, {"fields": {...}}, {"required_fields": [...]},
    JSON-schema-like {"properties": {...}}, nested under the contract key.
    Free text is scanned for backticked identifiers.
    """
    contract = None
    for path, node in _walk(raw):
        leaf = path.split(".")[-1].split("[")[0].lower()
        if leaf in ("output_contract", "outputcontract", "contract") and contract is None:
            contract = node
            break
    if contract is None:
        return [], None
    names: list[str] = []

    def add(n):
        if isinstance(n, str) and n and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n) and n not in names:
            names.append(n)

    def walk_contract(node, depth=0):
        if depth > 6:
            return
        if isinstance(node, str):
            for m in re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", node):
                add(m)
            return
        if isinstance(node, list):
            if all(isinstance(x, str) for x in node):
                for x in node:
                    add(x)
            else:
                for x in node:
                    walk_contract(x, depth + 1)
            return
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).lower()
                if kl.endswith("_fields") and kl not in ("required_fields", "result_fields", "output_fields"):
                    continue  # per-item field lists (findings_fields, item_fields, ...)
                if kl in CONTRACT_FIELD_HINTS:
                    if isinstance(v, list):
                        for x in v:
                            if isinstance(x, str):
                                add(x)
                            elif isinstance(x, dict):
                                for kk in x:
                                    add(kk)
                    elif isinstance(v, dict):
                        for kk in v:
                            add(kk)
                    elif isinstance(v, str):
                        walk_contract(v, depth + 1)
                elif kl in ("fields_required", "required_output_fields", "result_fields"):
                    walk_contract(v, depth + 1)
                else:
                    walk_contract(v, depth + 1)
    walk_contract(contract)
    return names, contract


def _split_long_text(text: str, target: int = 900) -> list[str]:
    text = text.strip()
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    out = []
    for b in blocks:
        if len(b) <= 1400:
            out.append(b)
            continue
        # split long block on sentence boundaries into ~target-char chunks
        sents = re.split(r"(?<=[.!?。！？；;])\s+", b)
        cur = ""
        for sent in sents:
            if cur and len(cur) + len(sent) + 1 > 1400:
                out.append(cur.strip())
                cur = sent
            else:
                cur = (cur + " " + sent).strip()
        if cur.strip():
            out.append(cur.strip())
    return out

def load_case(path: str) -> dict:
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = json.load(f)
    warnings = []
    if not isinstance(raw, dict):
        raise ValueError("case.json must be a JSON object")

    paragraphs = None
    questions = None
    # Prefer explicit keys first
    for path, node in _walk(raw):
        if not isinstance(node, list):
            continue
        leaf = path.split(".")[-1].split("[")[0].lower()
        if paragraphs is None and any(w in leaf for w in
                                      ("paragraph", "passage", "sentence", "chunk", "material", "segment")):
            if _looks_like_paragraph_list(node):
                paragraphs = node
        if questions is None and "question" in leaf:
            if _looks_like_question_list(node):
                questions = node
    # Fallback: any list that fits the shape
    if paragraphs is None:
        best = None
        for path, node in _walk(raw):
            if isinstance(node, list) and _looks_like_paragraph_list(node):
                if best is None or len(node) > len(best[1]):
                    # avoid question list being mistaken for paragraphs
                    if _looks_like_question_list(node) and len(node) <= 20:
                        continue
                    best = (path, node)
        if best:
            paragraphs = best[1]
            warnings.append(f"paragraphs discovered structurally at {best[0]}")
    if questions is None:
        best = None
        for path, node in _walk(raw):
            if isinstance(node, list) and _looks_like_question_list(node):
                if "question" in path.lower() or best is None:
                    best = (path, node)
        if best:
            questions = best[1]
            warnings.append(f"questions discovered structurally at {best[0]}")

    if paragraphs is None:
        # Fallback: a single long text blob (manuscript) -> split into stable pseudo-paragraphs
        blob = None
        for path, node in _walk(raw):
            if isinstance(node, str) and len(node) >= 400 and any(
                    w in path.lower() for w in ("text", "manuscript", "paper", "content", "material", "article")):
                if blob is None or len(node) > len(blob[1]):
                    blob = (path, node)
        if blob:
            pieces = _split_long_text(blob[1])
            paragraphs = [{"paragraph_id": f"P{i + 1}", "text": t} for i, t in enumerate(pieces)]
            warnings.append(f"paragraphs synthesised from long text at {blob[0]} "
                            f"({len(pieces)} blocks, ids P1..P{len(pieces)})")
        else:
            paragraphs = []
            warnings.append("no paragraph list found in case.json")
    if questions is None:
        questions = []
        warnings.append("no question list found in case.json")

    paras = [_para_from(p, i) if isinstance(p, dict) else
             {"id": f"P{i + 1}", "text": str(p).strip()}
             for i, p in enumerate(paragraphs)]
    qs = [_question_from(q, i) for i, q in enumerate(questions)]

    # De-duplicate paragraph ids while keeping order
    seen = {}
    for p in paras:
        if p["id"] in seen:
            seen[p["id"]] += 1
            p["id"] = f"{p['id']}#{seen[p['id']]}"
            warnings.append(f"duplicate paragraph id renamed to {p['id']}")
        else:
            seen[p["id"]] = 1

    meta = _meta_of(raw)
    if "case_id" not in meta:
        meta["case_id"] = raw.get("case_id", "")
    cf, contract = contract_fields(raw)
    task_text = ""
    for path, node in _walk(raw):
        leaf = path.split(".")[-1].split("[")[0].lower()
        if leaf in ("task", "task_description", "instructions", "brief") and isinstance(node, str):
            if len(node) > len(task_text):
                task_text = node
    return {
        "path": path,
        "meta": meta,
        "paragraphs": paras,
        "questions": qs,
        "raw_keys": sorted(raw.keys()),
        "warnings": warnings,
        "contract_fields": cf,
        "output_contract": contract,
        "task_text": task_text,
    }


def norm_ws(s: str) -> str:
    return _norm_space(s)


def paragraph_text(case: dict, pid: str) -> str:
    for p in case["paragraphs"]:
        if p["id"] == pid:
            return p["text"]
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="inspect a literature-QA case package")
    ap.add_argument("--case", required=True)
    args = ap.parse_args(argv)
    case = load_case(args.case)
    print(json.dumps({
        "meta": case["meta"],
        "raw_keys": case["raw_keys"],
        "n_paragraphs": len(case["paragraphs"]),
        "n_questions": len(case["questions"]),
        "question_ids": [q["id"] for q in case["questions"]],
        "warnings": case["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
