#!/usr/bin/env python3
"""search_evidence.py -- locate candidate evidence blocks in the manuscript.

Works on the paragraph/section list discovered by caseio.  English papers are
queried with Chinese or English terms; a glossary of methodology / statistics
terms expands Chinese queries.  The result is a *locator*: always read the
whole block before citing it.

Examples:
  python3 search_evidence.py --case /input/case.json --query "随机 盲法 对照"
  python3 search_evidence.py --case /input/case.json --query "样本量 效能" --context 1
  python3 search_evidence.py --case /input/case.json --regex "p\\s*[<=]\\s*0?\\.0\\d+"
  python3 search_evidence.py --case /input/case.json --list-sections
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402

GLOSSARY = {
    "研究设计": ["study design", "randomi", "prospective", "retrospective", "cohort",
             "case-control", "cross-sectional", "trial", "experiment"],
    "随机": ["random", "randomi", "randomly assigned", "randomly allocated"],
    "对照": ["control", "placebo", "sham", "comparison group", "reference group"],
    "盲法": ["blind", "masked", "double-blind", "single-blind", "open-label"],
    "分配隐藏": ["allocation concealment", "sequestered", "central randomi"],
    "分组": ["group", "arm", "allocat", "assign"],
    "入选": ["inclusion", "eligib", "enrol", "recruit", "participants were"],
    "排除标准": ["exclusion", "excluded", "dropout", "withdrew"],
    "主要终点": ["primary outcome", "primary endpoint", "primary end point"],
    "次要终点": ["secondary outcome", "secondary endpoint"],
    "终点": ["outcome", "endpoint", "end point"],
    "预先设定": ["pre-specified", "prespecified", "a priori", "registered", "protocol"],
    "偏倚": ["bias", "confound", "selection bias", "detection bias"],
    "混杂": ["confound", "adjusted for", "covariate"],
    "变量": ["variable", "exposure", "predictor", "covariate", "outcome measure"],
    "定义": ["defined as", "definition", "criteria"],
    "测量": ["measured", "assessed", "assay", "instrument", "scale", "score"],
    "单位": ["unit", "mg/mL", "mmol", "°C", "kg", "cm", "mm"],
    "切点": ["cut-off", "cutoff", "threshold", "dichotom", "tertile", "quartile"],
    "缺失": ["missing", "not available", "complete case", "imputation", "attrition"],
    "统计": ["statistic", "statistical", "analysis"],
    "检验": ["test", "t-test", "ANOVA", "chi-square", "χ2", "Mann-Whitney",
             "Wilcoxon", "Kruskal-Wallis", "log-rank", "Fisher"],
    "正态": ["normal", "normality", "Shapiro", "Gaussian", "non-normal"],
    "方差": ["variance", "homogeneity", "Levene", "equal variance"],
    "独立": ["independent", "paired", "repeated measure", "within-subject", "matched"],
    "重复测量": ["repeated measure", "longitudinal", "mixed model", "GEE"],
    "多重比较": ["multiple comparison", "multiplicity", "Bonferroni", "Benjamini",
             "false discovery", "FDR", "corrected for multiple"],
    "交互": ["interaction", "effect modification", "subgroup", "stratified"],
    "敏感性": ["sensitivity analysis", "robustness"],
    "回归": ["regression", "logistic", "linear model", "Cox", "hazard", "odds ratio"],
    "相关": ["correlation", "correlated", "Pearson", "Spearman"],
    "效应量": ["effect size", "odds ratio", "hazard ratio", "risk ratio",
             "relative risk", "mean difference", "Cohen"],
    "置信区间": ["confidence interval", "CI", "95% CI"],
    "p值": ["p =", "p <", "p=", "p<", "p-value", "P value", "p value"],
    "显著性": ["significan", "statistically significant", "n.s."],
    "样本量": ["sample size", "n =", "participants", "patients", "subjects",
             "power calculation", "power analysis", "effect size"],
    "效能": ["power", "80%", "90%", "1-β", "beta"],
    "失访": ["lost to follow-up", "attrition", "withdraw", "dropout", "excluded"],
    "流程图": ["flow diagram", "CONSORT flow", "participant flow"],
    "结果": ["result", "finding", "observed", "showed", "increased", "decreased"],
    "表格": ["Table", "table"],
    "图": ["Figure", "Fig."],
    "显著性水平": ["alpha", "α", "0.05", "two-sided", "one-sided"],
    "报告规范": ["CONSORT", "STROBE", "PRISMA", "reporting guideline",
             "checklist", "STARD", "TRIPOD"],
    "引用": ["et al.", "ref", "reference", "citation", "(20"],
    "结论": ["conclusion", "conclude", "in summary"],
    "局限": ["limitation", "weakness", "future work"],
    "事实": ["we report", "previously", "known", "established"],
    "样本": ["sample", "cohort", "specimen", "replicate", "n="],
    "误差": ["error", "SD", "SE", "standard deviation", "standard error", "±"],
}


def expand_query(q: str):
    terms = [q]
    zh = re.findall(r"[\u4e00-\u9fff]+", q)
    for chunk in zh:
        for key, vals in GLOSSARY.items():
            if key in chunk or chunk in key:
                terms.extend(vals)
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9.+%/-]{1,}", q):
        terms.append(tok)
    seen, out = set(), []
    for t in terms:
        tl = t.lower()
        if tl and tl not in seen:
            seen.add(tl)
            out.append(t)
    return out


def snippet(text: str, terms, width: int = 160) -> str:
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
    ap.add_argument("--query", action="append", default=[])
    ap.add_argument("--regex", action="append", default=[])
    ap.add_argument("--context", type=int, default=0)
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--list-sections", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--full", action="store_true", help="print full text of matches")
    args = ap.parse_args(argv)

    case = caseio.load_case(args.case)
    paras = case["paragraphs"]
    if args.list_sections:
        from collections import OrderedDict
        c = OrderedDict()
        for p in paras:
            key = p.get("section", "?")
            c[key] = c.get(key, 0) + 1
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
        rhits = sum(len(rx.findall(p["text"])) for rx in regexes)
        if hits or rhits:
            score = len(hits) + 2 * rhits + (1 if re.search(r"\d", p["text"]) else 0)
            scored.append((score, i, p, hits, rhits))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if args.json:
        out = [{"paragraph_id": p["id"], "section": p.get("section", ""), "score": s,
                "hits": h, "regex_hits": r, "text": p["text"]}
               for s, i, p, h, r in scored[: args.limit]]
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if not scored:
        print("NO MATCH. Try English synonyms, a regex, or --list-sections then read the section.")
        return 1
    for score, i, p, hits, rhits in scored[: args.limit]:
        print(f"=== {p['id']}  [section: {p.get('section', '?')}]  score={score}  "
              f"hits={hits[:8]}  regex={rhits}  ({len(p['text'])} chars)")
        t = p["text"]
        print(t if (args.full or len(t) <= 1800) else snippet(t, query_terms, 1200))
        for j in range(1, args.context + 1):
            for k in (i - j, i + j):
                if 0 <= k < len(paras):
                    nb = paras[k]
                    print(f"  --- {nb['id']} (neighbour) ---")
                    nt = nb["text"]
                    print("  " + (nt if len(nt) <= 700 else snippet(nt, query_terms, 600)))
        print()
    print(f"({len(scored)} matching blocks, showing {min(args.limit, len(scored))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
