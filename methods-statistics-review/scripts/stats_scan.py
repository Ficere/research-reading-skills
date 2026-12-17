#!/usr/bin/env python3
"""stats_scan.py -- deterministic scan for statistical / design statements.

Splits every paragraph into sentences and tags those that carry checkable
statements (p-values, confidence intervals, sample sizes, percentages,
mean±SD, test statistics, effect sizes, significance claims, design terms,
multiplicity / power / missing-data terms).  It builds a ledger for the
"results reporting" and "statistical methods" facets: e.g. compare a text
percentage with the matching table row, check whether "significant" agrees
with the reported p, see whether a power calculation exists at all.

It does NOT judge; the reviewer decides.  Sentences are printed with their
paragraph id so they can be read in full before any quote is written.

Examples:
  python3 stats_scan.py --case /input/case.json
  python3 stats_scan.py --case /input/case.json --tag p --tag ci
  python3 stats_scan.py --case /input/case.json --tag n --json
  python3 stats_scan.py --case /input/case.json --numbers
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caseio  # noqa: E402

PATTERNS = {
    "p": r"\bp\s*[=<>≤≥]\s*0?\.\d+|\bP\s*[=<>≤≥]\s*0?\.\d+|p-value|\bp\s*value",
    "ci": r"95\s*%\s*CI|confidence interval|CI\s*[:=]",
    "n": r"\bn\s*=\s*\d+|\bN\s*=\s*\d+|\b\d[\d,]*\s+(patients|participants|subjects|samples|specimens|mice|rats|animals|cells|volunteers|records|studies)\b",
    "pct": r"\b\d+(\.\d+)?\s*%",
    "mean_sd": r"±\s*\d|mean\s*±|SD\b|SE\b|standard deviation|standard error",
    "test_stat": r"\bt\s*=\s*-?\d|\bF\s*=\s*\d|χ2\s*=|\bchi[- ]?square\s*=|r\s*=\s*-?\d|z\s*=\s*-?\d|U\s*=\s*\d|H\s*=\s*\d",
    "effect": r"\bOR\b|\bHR\b|\bRR\b|odds ratio|hazard ratio|risk ratio|relative risk|mean difference|effect size|Cohen",
    "signif": r"significan|not significant|no (statistically )?significant|n\.s\.|trend toward",
    "design": r"randomi[sz]|randomly (assigned|allocated)|blind|masked|placebo|sham|controlled trial|prospective|retrospective|cohort|case[- ]control|cross[- ]sectional",
    "multiplicity": r"multiple compar|multiplicity|Bonferroni|Benjamini|false discovery|FDR|corrected for multiple|Tukey|Dunnett",
    "power": r"power (calculation|analysis)|sample size (calculation|estimate)|statistical power|80\s*%\s*power|90\s*%\s*power|underpowered",
    "missing": r"missing data|missing values|imputation|complete[- ]case|lost to follow-up|attrition|withdraw|excluded",
    "regression": r"regression|logistic|linear mixed|Cox proportional|hazard model|multivariable|multivariate",
    "correlation": r"correlation|Pearson|Spearman|correlated",
    "repeat": r"paired|repeated measure|within[- ]subject|longitudinal|time[- ]point|baseline|follow[- ]up",
    "assumption": r"normali|Shapiro|Gaussian|Levene|homogeneity of variance|equal variance|skew|log[- ]transform",
    "guideline": r"CONSORT|STROBE|PRISMA|STARD|TRIPOD|reporting guideline|registered|registration",
}

TAGS = list(PATTERNS.keys())
COMPILED = {k: re.compile(v, re.I) for k, v in PATTERNS.items()}


def sentences(text: str):
    parts = re.split(r"(?<=[.!?;:。！？；])\s+|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def tag_sentence(s: str):
    return [k for k, rx in COMPILED.items() if rx.search(s)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--tag", action="append", default=[], choices=TAGS + ["all"])
    ap.add_argument("--paragraph", action="append", default=[], help="restrict to paragraph ids")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--numbers", action="store_true", help="print every number with unit/context")
    ap.add_argument("--max-chars", type=int, default=320)
    args = ap.parse_args(argv)

    case = caseio.load_case(args.case)
    wanted = set(args.tag)
    only_p = set(args.paragraph)
    rows = []
    for p in case["paragraphs"]:
        if only_p and p["id"] not in only_p:
            continue
        if args.numbers:
            for m in re.finditer(r"(?<![\w.])-?\d+(?:[.,]\d+)*\s*(?:%|°C|mg|mL|µg|μg|ng|g|kg|mM|µM|μM|nM|h|min|s|days?|weeks?|months?|years?|Hz|kHz|MHz|nm|µm|μm|mm|cm|m|mL/min|Pa|kPa|MPa|Gy|mSv|-fold|x)?", p["text"]):
                s = max(0, m.start() - 60)
                e = min(len(p["text"]), m.end() + 60)
                rows.append({"paragraph_id": p["id"], "value": m.group(0).strip(),
                             "context": p["text"][s:e].replace("\n", " ")})
            continue
        for sent in sentences(p["text"]):
            tags = tag_sentence(sent)
            if not tags:
                continue
            if wanted and "all" not in wanted and not (set(tags) & wanted):
                continue
            rows.append({"paragraph_id": p["id"], "section": p.get("section", ""),
                         "tags": tags, "sentence": sent})

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("No tagged statements found (try --tag all, or read the full manuscript).")
        return 1
    for r in rows:
        if args.numbers:
            print(f"{r['paragraph_id']}  {r['value']!r:14}  …{r['context'].strip()}…")
        else:
            sent = r["sentence"]
            if len(sent) > args.max_chars:
                sent = sent[:args.max_chars] + "…"
            print(f"{r['paragraph_id']}  [{'|'.join(r['tags'])}]  {sent}")
    print(f"({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
