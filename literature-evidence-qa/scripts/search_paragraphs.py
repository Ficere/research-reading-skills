#!/usr/bin/env python3
"""search_paragraphs.py -- keyword / regex search over the case paragraphs.

The hidden papers are in English while the questions are in Chinese, so the
script ships a small domain glossary (zh -> en) and expands each query term.
It is only a *locator*: always read the full matched paragraph (and its
neighbours) before quoting.

Examples:
  python3 search_paragraphs.py --case /input/case.json --query "样品 温度" --query "efficiency"
  python3 search_paragraphs.py --case /input/case.json --query "Table 2" --context 1
  python3 search_paragraphs.py --case /input/case.json --regex "\\b\\d+(\\.\\d+)?\\s*(wt|at)%"
  python3 search_paragraphs.py --case /input/case.json --list-sections
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402

# Small zh -> en glossary for common empirical-paper question terms.
GLOSSARY = {
    "方法": ["method", "methodology", "approach", "procedure", "protocol"],
    "材料": ["material", "sample", "specimen", "substrate"],
    "样品": ["sample", "specimen"],
    "样本": ["sample", "specimen", "cohort"],
    "制备": ["prepar", "synth", "fabricat", "synthes"],
    "合成": ["synthesis", "synthesi"],
    "工艺": ["process", "fabrication", "synthesis", "route"],
    "参数": ["parameter", "condition", "setting"],
    "条件": ["condition", "environment", "atmosphere"],
    "温度": ["temperature", "°C", "K"],
    "压力": ["pressure", "MPa", "Pa"],
    "时间": ["time", "duration", "hour", "min"],
    "剂量": ["dose", "dosage", "loading", "concentration"],
    "浓度": ["concentration", "mM", "mg/L", "%"],
    "速率": ["rate", "kinetic", "speed"],
    "效率": ["efficiency", "yield", "performance"],
    "光催化": ["photocatal", "photodegrad", "light irradiation", "visible light"],
    "降解": ["degradation", "degrad", "mineralization"],
    "催化": ["cataly", "catalyst"],
    "产率": ["yield", "conversion"],
    "选择性": ["selectivity", "selective"],
    "强度": ["strength", "hardness", "tensile", "MPa"],
    "硬度": ["hardness", "HV", "HRC"],
    "塑性": ["ductility", "elongation", "plastic"],
    "韧性": ["toughness", "ductility"],
    "合金": ["alloy", "composition"],
    "晶粒": ["grain", "grain size"],
    "显微": ["microscopy", "SEM", "TEM", "microstructure"],
    "性能": ["performance", "property", "properties"],
    "准确率": ["accuracy", "acc", "correct"],
    "精确率": ["precision"],
    "召回率": ["recall"],
    "误差": ["error", "MAE", "RMSE", "deviation"],
    "标准差": ["standard deviation", "SD", "±"],
    "置信区间": ["confidence interval", "CI"],
    "显著性": ["significance", "p-value", "p <", "statistically"],
    "数据集": ["dataset", "benchmark", "corpus"],
    "基线": ["baseline", "compared with", "comparison"],
    "消融": ["ablation", "ablate"],
    "模型": ["model", "network", "architecture"],
    "训练": ["train", "training", "fine-tun"],
    "超参数": ["hyperparameter", "learning rate", "batch size", "epoch"],
    "评估": ["evaluat", "metric", "measure"],
    "指标": ["metric", "measure", "score"],
    "对比": ["compar", "versus", "vs."],
    "重复": ["repeat", "replicate", "triplicate", "cycle"],
    "稳定性": ["stability", "stable", "durab", "cycle"],
    "循环": ["cycle", "cyclic", "reusab"],
    "机理": ["mechanism", "mechanistic", "pathway"],
    "结论": ["conclusion", "conclude", "in summary"],
    "局限": ["limitation", "future work", "drawback"],
    "实验": ["experiment", "experimental", "test"],
    "结果": ["result", "finding", "observation"],
    "样品量": ["sample size", "n =", "replicates"],
    "对照": ["control", "reference", "blank"],
    "去除": ["removal", "remov"],
    "吸附": ["adsorption", "adsorb"],
    "表面": ["surface", "interface"],
    "结构": ["structure", "phase", "lattice"],
    "组成": ["composition", "stoichiometr"],
    "粒径": ["particle size", "diameter", "nm"],
    "比表面积": ["surface area", "BET"],
    "pH": ["pH"],
    "温度范围": ["temperature range"],
    "寿命": ["lifetime", "longev", "durab"],
    "成本": ["cost", "econom"],
    "效率提升": ["improvement", "enhance", "increase"],
}


def expand_query(q: str):
    """Return (must_terms, extra_terms): snippet must contain a glossary term
    or any raw token of the query."""
    terms = [q]
    zh = re.findall(r"[\u4e00-\u9fff]+", q)
    for chunk in zh:
        for key, vals in GLOSSARY.items():
            if key in chunk:
                terms.extend(vals)
    # raw latin tokens as-is
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9.+%/-]{1,}", q):
        terms.append(tok)
    seen, out = set(), []
    for t in terms:
        tl = t.lower()
        if tl and tl not in seen:
            seen.add(tl)
            out.append(t)
    return out


def snippet(text: str, terms, width: int = 140) -> str:
    low = text.lower()
    pos = -1
    for t in terms:
        pos = low.find(t.lower())
        if pos >= 0:
            break
    if pos < 0:
        return text[:width]
    start = max(0, pos - width // 3)
    end = min(len(text), pos + width)
    return ("…" if start else "") + text[start:end].replace("\n", " ") + ("…" if end < len(text) else "")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--query", action="append", default=[], help="repeatable; any match scores")
    ap.add_argument("--regex", action="append", default=[], help="repeatable regular expressions")
    ap.add_argument("--context", type=int, default=0, help="also print N neighbouring paragraphs")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--case-insensitive", action="store_true", default=True)
    ap.add_argument("--list-sections", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    case = caseio.load_case(args.case)
    paras = case["paragraphs"]

    if args.list_sections:
        from collections import Counter, OrderedDict
        c = OrderedDict()
        for p in paras:
            c[p.get("section", "?")] = c.get(p.get("section", "?"), 0) + 1
        for k, v in c.items():
            print(f"{k}\t{v}")
        return 0

    query_terms = []
    for q in args.query:
        query_terms.extend(expand_query(q))
    regexes = [re.compile(r, re.I) for r in args.regex]

    scored = []
    for i, p in enumerate(paras):
        low = p["text"].lower()
        hits = [t for t in query_terms if t.lower() in low]
        rhits = 0
        for rx in regexes:
            rhits += len(rx.findall(p["text"]))
        if hits or rhits:
            # prefer more distinct hits and number-bearing paragraphs
            score = len(hits) + 2 * rhits + (1 if re.search(r"\d", p["text"]) else 0)
            scored.append((score, i, p, hits))
    scored.sort(key=lambda x: (-x[0], x[1]))

    if args.json:
        out = []
        for score, i, p, hits in scored[: args.limit]:
            out.append({"paragraph_id": p["id"], "section": p.get("section", ""),
                        "score": score, "hits": hits, "text": p["text"]})
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if not scored:
        print("NO MATCH. Try --query with English synonyms or --regex, or read case_digest.md.")
        return 1
    for score, i, p, hits in scored[: args.limit]:
        print(f"=== {p['id']}  [section: {p.get('section', '?')}]  score={score}  "
              f"hits={hits[:8]}  ({len(p['text'])} chars)")
        print(p["text"] if len(p["text"]) <= 2500 else snippet(p["text"], query_terms, 1200))
        for j in range(1, args.context + 1):
            for k in (i - j, i + j):
                if 0 <= k < len(paras):
                    nb = paras[k]
                    t = nb["text"]
                    print(f"  --- {nb['id']} (neighbour) ---")
                    print("  " + (t if len(t) <= 800 else snippet(t, query_terms, 700)))
        print()
    print(f"({len(scored)} matching paragraphs, showing {min(args.limit, len(scored))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
