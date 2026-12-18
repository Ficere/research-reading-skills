#!/usr/bin/env python3
"""Deterministic, rule-numbered cleaning & standardization of paper-extraction records.

Usage:
  python3 scripts/clean_table.py --input /input --work /app/work --output /app/output \
          [--config /app/work/cleaning_config.json]

Reads <work>/input_model.json (from read_inputs.py) + optional cleaning_config.json (from the
agent; auto-inferred when absent) and writes:
  <output>/cleaned.csv, cleaned.json     tidy, statistical-ready table (one record per measurement)
  <output>/changes.jsonl                 every change: row_id, rule_id, before, after, formula, source_ref
  <output>/pending_confirmation.json     unknown/incompatible units, unmapped names, conflicts, dup suggestions
  <output>/anomalies.json                missing values, out-of-range, unit problems, parse failures
  <output>/dedupe_suggestions.json       exact / identity duplicate groups (suggestions, never silent merge)
  <output>/rules_applied.json            rule catalogue + counts
  <output>/cleaning_report.md            human-readable ledger
  <output>/result.json                   case_id + output_contract keys + summary + records + validation
Rules (R01..R20) are listed in RULES below and in reference/rules_catalog.md.
Invariants: raw values are never mutated; rows are never dropped; different conditions/sources are
never merged; unit conversion never resolves a scientific (value) conflict; every change is
traceable to row_id + rule_id + before/after.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

RULES = OrderedDict([
    ("R01", "Preserve row identity, source id and source locator on every record (provenance propagation)."),
    ("R02", "Normalize missing tokens (NA / N.R. / — / empty / ND ...) to null; flag missing_value; never impute or write 0."),
    ("R03", "Parse literal numbers: thousands separators, decimal comma, scientific notation (1.2e3, 1.2 × 10^3), ± error, ranges, bounds."),
    ("R04", "Extract unit embedded in the value cell when the unit column is empty (e.g. '12.3 mg/dL')."),
    ("R05", "Normalize unit spelling/prefix aliases (KG → kg, µg → ug, mM → mM, °C ...) when no conversion is needed."),
    ("R06", "Convert units by exact dimension arithmetic with Decimal (mass/volume/amount/count/time/energy/pressure/temperature); record raw unit, target unit and formula."),
    ("R07", "Round converted values to the significant figures of the input (ROUND_HALF_EVEN) and keep value_exact unrounded."),
    ("R08", "Map field/metric names and categorical synonyms only through the explicit config map; record before/after."),
    ("R09", "Unmapped category / unmapped field names are never invented: keep raw, flag, and list in pending_confirmation."),
    ("R10", "Unknown or dimension-incompatible units (e.g. mg/dL → mmol/L needs molar mass): no conversion, keep raw value+unit, standardized=false, list in pending_confirmation."),
    ("R11", "Exact duplicate records (same row content) are flagged duplicate_of and left in the table; merge is only a suggestion."),
    ("R12", "Identity duplicates (same source + field + condition + value/unit) are flagged duplicate_of with a merge suggestion."),
    ("R13", "Same field/condition but conflicting values across rows or sources: flag conflict_group, keep every candidate, list in pending_confirmation; conversion never resolves a value conflict."),
    ("R14", "Out-of-range check against config bounds: flag + anomaly only, never drop or clamp."),
    ("R15", "Never merge across different condition/source contexts: condition columns are part of identity/conflict keys."),
    ("R16", "Ranges, bounds and ± errors are converted element-wise; operator and range shape are preserved."),
    ("R17", "Numeric value with a missing unit: keep raw, do not convert, flag unit_missing and list in pending_confirmation."),
    ("R18", "Record significant figures and rounding change for every converted value."),
    ("R19", "Every change record carries row_id + rule_id + before + after (+ formula / source_ref); no untraceable edits."),
    ("R20", "Deterministic ordering and idempotence: the same input+config yields byte-identical outputs."),
])

MISSING_TOKENS = {"", "na", "n/a", "n.a.", "nan", "none", "null", "nr", "n.r.", "not reported",
                  "not available", "nd", "n.d.", "not determined", "not detected", "-", "--", "—",
                  "–", "?", "missing", "未报告", "无", "缺", "未测", "未检出", "未提供", "\\", "..",
                  "no data", "n.d", "n/a)"}

# --------------------------------------------------------------------------- units
def D(x) -> Decimal:
    return Decimal(str(x))


PREFIX = {"da": D("1e1"), "Y": D("1e24"), "Z": D("1e21"), "E": D("1e18"), "P": D("1e15"),
          "T": D("1e12"), "G": D("1e9"), "M": D("1e6"), "k": D("1e3"), "h": D("1e2"),
          "d": D("1e-1"), "c": D("1e-2"), "m": D("1e-3"), "u": D("1e-6"), "n": D("1e-9"),
          "p": D("1e-12"), "f": D("1e-15"), "a": D("1e-18")}

# atom -> (dims dict, factor to base, affine_to_kelvin or None)
ATOMS: dict[str, tuple[dict, Decimal, tuple | None]] = {}
ATOMS_LOWER: dict[str, tuple[dict, Decimal, tuple | None]] = {}


def _atom(names, dims, factor, affine=None, lower=True):
    for n in names:
        ATOMS[n] = (dims, D(factor), affine)
        if lower:
            ATOMS_LOWER[n.lower()] = (dims, D(factor), affine)


_atom(["g", "G"], {"mass": 1}, "1")
_atom(["kg"], {"mass": 1}, "1e3")
_atom(["mg"], {"mass": 1}, "1e-3")
_atom(["ug", "µg", "μg"], {"mass": 1}, "1e-6")
_atom(["ng"], {"mass": 1}, "1e-9")
_atom(["pg"], {"mass": 1}, "1e-12")
_atom(["dg"], {"mass": 1}, "1e-1")
_atom(["cg"], {"mass": 1}, "1e-2")
_atom(["t", "tonne", "tonnes", "mt"], {"mass": 1}, "1e6")
_atom(["lb", "lbs", "pound"], {"mass": 1}, "453.59237")
_atom(["oz"], {"mass": 1}, "28.349523125")
_atom(["l", "L", "liter", "litre", "liters", "litres"], {"volume": 1}, "1")
_atom(["ml", "mL"], {"volume": 1}, "1e-3")
_atom(["ul", "uL", "µl", "µL"], {"volume": 1}, "1e-6")
_atom(["nl", "nL"], {"volume": 1}, "1e-9")
_atom(["pl", "pL"], {"volume": 1}, "1e-12")
_atom(["dl", "dL"], {"volume": 1}, "1e-1")
_atom(["cl", "cL"], {"volume": 1}, "1e-2")
_atom(["m3", "m^3"], {"volume": 1}, "1e3")
_atom(["cm3", "cm^3", "cc"], {"volume": 1}, "1e-3")
_atom(["mm3", "mm^3"], {"volume": 1}, "1e-6")
_atom(["m"], {"length": 1}, "1")
_atom(["km"], {"length": 1}, "1e3")
_atom(["dm"], {"length": 1}, "1e-1")
_atom(["cm"], {"length": 1}, "1e-2")
_atom(["mm"], {"length": 1}, "1e-3")
_atom(["um", "µm", "μm"], {"length": 1}, "1e-6")
_atom(["nm"], {"length": 1}, "1e-9")
_atom(["pm"], {"length": 1}, "1e-12")
_atom(["m2", "m^2"], {"length": 2}, "1")
_atom(["cm2", "cm^2"], {"length": 2}, "1e-4")
_atom(["mm2", "mm^2"], {"length": 2}, "1e-6")
_atom(["in", "inch", "inches"], {"length": 1}, "0.0254")
_atom(["ft", "foot", "feet"], {"length": 1}, "0.3048")
_atom(["s", "sec", "second", "seconds"], {"time": 1}, "1")
_atom(["ms"], {"time": 1}, "1e-3")
_atom(["min", "mins", "minute", "minutes"], {"time": 1}, "60")
_atom(["h", "hr", "hrs", "hour", "hours"], {"time": 1}, "3600")
_atom(["d", "day", "days"], {"time": 1}, "86400")
_atom(["wk", "week", "weeks"], {"time": 1}, "604800")
_atom(["y", "yr", "year", "years"], {"time": 1}, "31557600")
_atom(["mol", "mole", "moles"], {"amount": 1}, "1")
_atom(["mmol"], {"amount": 1}, "1e-3")
_atom(["umol", "µmol", "μmol"], {"amount": 1}, "1e-6")
_atom(["nmol"], {"amount": 1}, "1e-9")
_atom(["pmol"], {"amount": 1}, "1e-12")
_atom(["kmol"], {"amount": 1}, "1e3")
_atom(["M"], {"amount": 1, "volume": -1}, "1")
_atom(["mM"], {"amount": 1, "volume": -1}, "1e-3")
_atom(["uM", "µM", "μM"], {"amount": 1, "volume": -1}, "1e-6")
_atom(["nM"], {"amount": 1, "volume": -1}, "1e-9")
_atom(["pM"], {"amount": 1, "volume": -1}, "1e-12")
_atom(["cells", "cell", "copies", "copy", "cfu", "pfu", "particles", "particle", "events",
       "event", "reads", "read", "counts", "count", "objects", "object", "spots", "spot",
       "items", "item", "focus", "foci", "colonies", "colony"], {"count": 1}, "1")
_atom(["j", "J", "joule", "joules"], {"energy": 1}, "1")
_atom(["kj", "kJ"], {"energy": 1}, "1e3")
_atom(["mj", "mJ"], {"energy": 1}, "1e-3")
_atom(["cal", "calorie", "calories"], {"energy": 1}, "4.184")
_atom(["kcal"], {"energy": 1}, "4184")
_atom(["ev", "eV"], {"energy": 1}, "1.602176634e-19")
_atom(["kev", "keV"], {"energy": 1}, "1.602176634e-16")
_atom(["mev", "MeV"], {"energy": 1}, "1.602176634e-13")
_atom(["pa", "Pa"], {"pressure": 1}, "1")
_atom(["kpa", "kPa"], {"pressure": 1}, "1e3")
_atom(["mpa", "MPa"], {"pressure": 1}, "1e6")
_atom(["gpa", "GPa"], {"pressure": 1}, "1e9")
_atom(["hpa", "hPa"], {"pressure": 1}, "1e2")
_atom(["bar"], {"pressure": 1}, "1e5")
_atom(["mbar"], {"pressure": 1}, "1e2")
_atom(["ubar", "µbar"], {"pressure": 1}, "1e-1")
_atom(["atm"], {"pressure": 1}, "101325")
_atom(["mmhg"], {"pressure": 1}, "133.322387415")
_atom(["torr"], {"pressure": 1}, "133.322368421")
_atom(["psi"], {"pressure": 1}, "6894.757")
_atom(["K", "k", "kelvin"], {"temp": 1}, "1", affine=(D("1"), D("0")))
_atom(["°c", "°C", "degc", "celsius"], {"temp": 1}, "1", affine=(D("1"), D("273.15")))
_atom(["°f", "°F", "degf", "fahrenheit"], {"temp": 1}, "1", affine=(D("5") / D("9"), D("273.15") - D("32") * D("5") / D("9")))
_atom(["ppm"], {}, "1e-6")
_atom(["ppb"], {}, "1e-9")
_atom(["ppt"], {}, "1e-12")
_atom(["%", "percent", "pct"], {}, "1e-2")
_atom(["ratio"], {}, "1")
_atom(["fold", "x"], {}, "1")
_atom(["rpm"], {"arb_rpm": 1}, "1")
_atom(["u", "iu", "U", "IU", "unit", "units"], {"arb_unit": 1}, "1")
_atom(["da", "kda", "kDa", "Da"], {"arb_da": 1}, "1")
_atom(["1", "fraction"], {}, "1")

# display forms for common normalized spellings (key = lower(u->u, l->L etc.))
UNIT_DISPLAY = {
    "g": "g", "kg": "kg", "mg": "mg", "ug": "ug", "ng": "ng", "pg": "pg", "dg": "dg", "cg": "cg",
    "l": "L", "ml": "mL", "ul": "uL", "nl": "nL", "pl": "pL", "dl": "dL", "cl": "cL",
    "m3": "m3", "cm3": "cm3", "mm3": "mm3", "cc": "cm3",
    "m": "m", "km": "km", "cm": "cm", "mm": "mm", "um": "um", "nm": "nm", "pm": "pm",
    "s": "s", "ms": "ms", "min": "min", "h": "h", "d": "d", "wk": "wk", "y": "y",
    "mol": "mol", "mmol": "mmol", "umol": "umol", "nmol": "nmol", "pmol": "pmol", "kmol": "kmol",
    "j": "J", "kj": "kJ", "mj": "mJ", "cal": "cal", "kcal": "kcal", "ev": "eV",
    "pa": "Pa", "kpa": "kPa", "mpa": "MPa", "gpa": "GPa", "hpa": "hPa", "bar": "bar",
    "mbar": "mbar", "ubar": "ubar", "atm": "atm", "mmhg": "mmHg", "torr": "torr", "psi": "psi",
    "k": "K", "°c": "°C", "°f": "°F", "ppm": "ppm", "ppb": "ppb", "ppt": "ppt", "%": "%",
    "rpm": "rpm", "cells": "cells", "copies": "copies", "cfu": "CFU", "pfu": "PFU",
    "cells/ml": "cells/mL", "cells/ul": "cells/uL", "copies/ml": "copies/mL", "copies/ul": "copies/uL",
    "cfu/ml": "CFU/mL", "cfu/g": "CFU/g", "pfu/ml": "PFU/mL", "pfu/g": "PFU/g",
    "ng/ml": "ng/mL", "ug/ml": "ug/mL", "mg/ml": "mg/mL", "pg/ml": "pg/mL",
    "mg/l": "mg/L", "ug/l": "ug/L", "ng/l": "ng/L", "g/l": "g/L", "pg/l": "pg/L",
    "mg/dl": "mg/dL", "ug/dl": "ug/dL", "ng/dl": "ng/dL", "g/dl": "g/dL",
    "mmol/l": "mmol/L", "umol/l": "umol/L", "nmol/l": "nmol/L", "pmol/l": "pmol/L", "mol/l": "mol/L",
    "mg/kg": "mg/kg", "ug/g": "ug/g", "ng/g": "ng/g", "mg/g": "mg/g", "g/kg": "g/kg",
    "g/g": "g/g", "ug/kg": "ug/kg", "ng/kg": "ng/kg", "ug/mg": "ug/mg", "ng/mg": "ng/mg",
    "mg/mg": "mg/mg", "mg/m2": "mg/m2", "g/m2": "g/m2", "mg/kg/day": "mg/kg/day",
    "ug/ml": "ug/mL", "u/ml": "U/mL", "iu/ml": "IU/mL", "u/l": "U/L", "iu/l": "IU/L",
    "m": "m", "m^2": "m2", "m^3": "m3", "fold": "fold", "ratio": "ratio",
}


class UnitError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _norm_unit_text(u: str) -> str:
    s = (u or "").strip()
    s = s.replace("μ", "u").replace("µ", "u").replace("−", "-").replace("–", "-")
    s = s.replace("×", "x").replace("·", "*").replace("⋅", "*")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\bper\b", "/", s, flags=re.I)
    s = re.sub(r"^per\b", "/", s, flags=re.I)
    s = s.replace(" ", "")
    if s.lower() in ("%", "%w/w", "%v/v", "%wt/wt", "%vol/vol"):
        return "%"
    return s


def display_unit(u: str) -> str:
    raw = (u or "").strip()
    if not raw:
        return ""
    n = _norm_unit_text(raw)
    key = n.lower().replace("l", "l")
    if key in UNIT_DISPLAY:
        # molarity keys were overwritten in dict literal (mM/uM/nM); handle explicitly below
        pass
    low = n.lower()
    # case-sensitive molarity spellings (must be checked before the lower-case table)
    mol_map = {"M": "M", "mM": "mM", "uM": "uM", "nM": "nM", "pM": "pM"}
    if n in mol_map:
        return mol_map[n]
    if low in UNIT_DISPLAY:
        return UNIT_DISPLAY[low]
    return raw


def _parse_atom(tok: str):
    if tok in ATOMS:
        return ATOMS[tok]
    low = tok.lower()
    if low in ATOMS_LOWER:
        return ATOMS_LOWER[low]
    m = re.match(r"^([A-Za-z°%]+?)(?:\^(-?\d+)|-(\d+))$", tok)
    exp = 1
    base = tok
    if m:
        base = m.group(1)
        exp = int(m.group(2) or ("-" + m.group(3)) if (m.group(2) or m.group(3)) else "1")
    if base != tok or exp != 1:
        a = ATOMS.get(base) or ATOMS_LOWER.get(base.lower())
        if not a:
            # prefix + exponent base
            for p in sorted(PREFIX, key=len, reverse=True):
                if base.startswith(p) and len(base) > len(p):
                    rest = base[len(p):]
                    r = ATOMS.get(rest) or ATOMS_LOWER.get(rest.lower())
                    if r:
                        a = (r[0], r[1] * PREFIX[p], r[2])
                        break
        if a:
            return (a[0], a[1] ** exp, a[2])
        return None
    # prefix fallback
    for p in sorted(PREFIX, key=len, reverse=True):
        if tok.startswith(p) and len(tok) > len(p):
            rest = tok[len(p):]
            r = ATOMS.get(rest) or ATOMS_LOWER.get(rest.lower())
            if r:
                return (r[0], r[1] * PREFIX[p], r[2])
    return None


def parse_unit(u: str):
    """Return dict(ok, dims, factor, temp, raw) or raise UnitError."""
    raw = (u or "").strip()
    if not raw:
        raise UnitError("unit_empty", "unit is empty")
    s = _norm_unit_text(raw)
    if not s:
        raise UnitError("unit_unknown", f"cannot parse unit {raw!r}")
    if s.startswith("%"):
        s = "%" + s[1:]
    # leading numeric multiplier: 10^6 cells/mL, x10^6, 1e6
    factor = D(1)
    m = re.match(r"^(?:x|\*)?(10\^(-?\d+)|10\^?(\d+)|1e(-?\d+))([A-Za-z°%].*)$", s, re.I)
    if m:
        if m.group(2):
            factor = D(10) ** int(m.group(2))
        elif m.group(3):
            factor = D(10) ** int(m.group(3))
        else:
            factor = D(10) ** int(m.group(4))
        s = m.group(5)
    # temperature single token
    if s in ATOMS or s in ATOMS_LOWER:
        a = ATOMS.get(s) or ATOMS_LOWER[s.lower()]
        if a[2] is not None:
            return {"ok": True, "dims": tuple(sorted(a[0].items())), "factor": a[1], "temp": a[2], "raw": raw}
    dims: dict[str, int] = {}
    total = factor
    side = 1
    tokens = re.split(r"(/|\*)", s)
    seen_atom = False
    for tok in tokens:
        if tok == "/":
            side = -1
            continue
        if tok == "*":
            side = 1
            continue
        if not tok:
            continue
        a = _parse_atom(tok)
        if a is None:
            raise UnitError("unit_unknown", f"unknown unit token {tok!r} in {raw!r}")
        seen_atom = True
        for k, v in a[0].items():
            dims[k] = dims.get(k, 0) + side * v
        if side == 1:
            total = total * a[1]
        else:
            total = total / a[1]
    if not seen_atom:
        raise UnitError("unit_unknown", f"cannot parse unit {raw!r}")
    dims = {k: v for k, v in dims.items() if v != 0}
    temp = None
    if dims == {"temp": 1}:
        # temperature combined only if single token handled above; fallback factor only
        temp = None
    return {"ok": True, "dims": tuple(sorted(dims.items())), "factor": total, "temp": temp, "raw": raw}


def convert_numbers(nums: dict, src_unit: str, dst_unit: str, affine: bool = True) -> dict:
    """Convert each Decimal in `nums` from src_unit to dst_unit; raises UnitError."""
    ps, pd = parse_unit(src_unit), parse_unit(dst_unit)
    if ps["dims"] != pd["dims"]:
        raise UnitError("unit_incompatible",
                        f"unit {src_unit!r} (dim {dict(ps['dims'])}) is not convertible to {dst_unit!r} (dim {dict(pd['dims'])}) without extra information (e.g. molar mass)")
    out = {}
    if ps.get("temp") and pd.get("temp") and affine:
        a1, b1 = ps["temp"]  # K = x*a1 + b1
        a2, b2 = pd["temp"]  # target = (K - b2) / a2
        for k, v in nums.items():
            if v is None:
                continue
            kel = v * a1 + b1
            out[k] = (kel - b2) / a2
    else:
        with localcontext() as ctx:
            ctx.prec = 34
            ratio = ps["factor"] / pd["factor"]
            for k, v in nums.items():
                out[k] = None if v is None else v * ratio
    return out


# --------------------------------------------------------------------------- value parsing
def normalize_numeric_text(s: str) -> str:
    s = (s or "").strip().replace("−", "-").replace("–", "-").replace("—", "-")
    s = s.replace("\u00a0", " ").replace("\u202f", " ")
    # a × 10^n / a x 10^n / a·10^n
    def _sci(m):
        mant = m.group(1).replace(",", "")
        exp = int(m.group(2))
        return f"{mant}e{exp}"
    s = re.sub(r"([-+]?\d+(?:[.,]\d+)?)\s*[x×*·]\s*10\s*\^?\s*([-+]?\d+)", _sci, s)
    # thousands separators: 1,234.5 / 1 234.5
    s = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", s)
    s = re.sub(r"(?<=\d) (?=\d{3}(?:\D|$))", "", s)
    # decimal comma: 1,23 -> 1.23 (single comma, not thousands)
    if re.match(r"^[-+]?\d+,\d+$", s.strip()):
        s = s.replace(",", ".")
    return s.strip()


NUM = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
RANGE_SEP = r"(?:-|–|—|~|\.\.|\bto\b)"


def parse_value(raw: Any) -> dict:
    s0 = "" if raw is None else str(raw)
    s = s0.strip()
    if s.lower() in MISSING_TOKENS or re.fullmatch(r"[\s\-–—_.]+", s):
        return {"kind": "missing", "raw": s0}
    s = normalize_numeric_text(s)
    # bound / approximation operator
    op = ""
    m = re.match(r"^(<=|>=|≤|≥|<|>|~|≈|ca\.?|approx\.?)\s*(.+)$", s)
    if m:
        op = {"<=": "≤", ">=": "≥", "≤": "≤", "≥": "≥", "<": "<", ">": ">",
              "~": "~", "≈": "~", "ca.": "~", "ca": "~", "approx.": "~", "approx": "~"}[m.group(1)]
        s = m.group(2).strip()
    # ± error
    m = re.match(rf"^({NUM})\s*(?:±|\+/-|\+-)\s*({NUM})\s*(.*)$", s)
    if m:
        try:
            val, err = D(m.group(1)), D(m.group(2))
        except InvalidOperation:
            return {"kind": "text", "text": s0, "raw": s0}
        return {"kind": "pm", "value": val, "error": err, "operator": op or "", "unit": m.group(3).strip(), "raw": s0}
    # explicit range
    m = re.match(rf"^({NUM})\s*{RANGE_SEP}\s*({NUM})\s*(.*)$", s)
    if not m:
        m = re.match(rf"^({NUM})\s*-\s*({NUM})\s*(.*)$", s)
    if m:
        try:
            lo, hi = D(m.group(1)), D(m.group(2))
        except InvalidOperation:
            return {"kind": "text", "text": s0, "raw": s0}
        return {"kind": "range", "low": lo, "high": hi, "operator": op or "", "unit": m.group(3).strip(), "raw": s0}
    # single number
    m = re.match(rf"^({NUM})\s*(.*)$", s)
    if not m:
        return {"kind": "text", "text": s0, "raw": s0}
    try:
        val = D(m.group(1))
    except InvalidOperation:
        return {"kind": "text", "text": s0, "raw": s0}
    rest = m.group(2).strip()
    unit = rest
    if rest.startswith("%"):
        unit = "%"
    return {"kind": "number", "value": val, "operator": op or "", "unit": unit, "raw": s0}


def sig_figs(d: Decimal) -> int:
    t = d.copy_abs().as_tuple()
    digits = list(t.digits)
    if not any(digits):
        return 1
    # drop leading zeros
    while len(digits) > 1 and digits[0] == 0:
        digits.pop(0)
    return max(1, len(digits))


def round_sig(d: Decimal, n: int) -> Decimal:
    if d == 0:
        return D(0)
    with localcontext() as ctx:
        ctx.prec = 60
        exp = d.copy_abs().adjusted()
        q = D(1).scaleb(exp - n + 1)
        return d.quantize(q, rounding=ROUND_HALF_EVEN)


def dec_str(d: Decimal | None) -> str:
    if d is None:
        return ""
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def jnum(d: Decimal | None):
    if d is None:
        return None
    if d == d.to_integral_value():
        return int(d)
    return float(d)


def shape_of(parsed: dict) -> dict:
    """Numeric sub-values by shape."""
    k = parsed.get("kind")
    if k == "number":
        return {"value": parsed["value"]}
    if k == "pm":
        return {"value": parsed["value"], "error": parsed["error"]}
    if k == "range":
        return {"low": parsed["low"], "high": parsed["high"]}
    return {}


# --------------------------------------------------------------------------- config / records
def _norm_key(s: str) -> str:
    return re.sub(r"[\s_\-/]+", "", (s or "").strip().lower())


def _resolve_metric(raw: str, config: dict, fields: dict) -> tuple[str, str | None, bool]:
    raw_s = (raw or "").strip()
    cnames = config.get("canonical_names") or {}
    for k, v in cnames.items():
        if _norm_key(k) == _norm_key(raw_s):
            return v, k, True
    if raw_s in fields:
        return raw_s, None, True
    nr = _norm_key(raw_s)
    for fc in fields:
        if _norm_key(fc) == nr:
            return fc, raw_s, True
    # reverse from source_columns of configured fields
    for fc, spec in fields.items():
        for c in spec.get("source_columns") or []:
            if _norm_key(c) == nr:
                return fc, c, True
    safe = re.sub(r"[^0-9a-zA-Z_]+", "_", raw_s.strip().lower()).strip("_") or "unmapped_metric"
    return safe, None, False


def normalize_config(config: dict, model: dict) -> dict:
    sug = model.get("suggested") or {}
    cfg = dict(config or {})
    fmt = cfg.get("format") or sug.get("format") or "long"
    fields_raw = cfg.get("fields")
    fields: dict[str, dict] = OrderedDict()
    if isinstance(fields_raw, list):
        for f in fields_raw:
            if not isinstance(f, dict):
                continue
            spec = dict(f)
            canon = spec.get("canonical") or spec.get("field") or spec.get("name") or spec.get("field_id")
            if not canon:
                continue
            fields[str(canon)] = spec
    elif isinstance(fields_raw, dict):
        for k, v in fields_raw.items():
            spec = dict(v) if isinstance(v, dict) else {"target_unit": v}
            spec.setdefault("canonical", k)
            fields[str(k)] = spec
    for k, u in (cfg.get("target_units") or {}).items():
        fields.setdefault(k, {"canonical": k})
        fields[k].setdefault("target_unit", u)
    # normalize field spec keys
    for k, spec in fields.items():
        spec.setdefault("canonical", k)
        spec.setdefault("source_columns", [k])
        if isinstance(spec.get("source_columns"), str):
            spec["source_columns"] = [spec["source_columns"]]
        spec.setdefault("type", "number")
        for alias in ("unit", "units"):
            if spec.get(alias) and not spec.get("target_unit"):
                spec["target_unit"] = spec[alias]
        if isinstance(spec.get("synonyms"), list):
            spec["synonyms"] = {str(x): str(x) for x in spec["synonyms"]}
        if spec.get("allowed_values") is None and spec.get("allowed") is not None:
            spec["allowed_values"] = spec["allowed"]
    cfg["fields_resolved"] = fields
    cfg["format"] = fmt
    cfg["row_id_column"] = cfg.get("row_id_column") or model.get("row_id_column") or "row_id"
    cfg["source_id_column"] = cfg.get("source_id_column") or model.get("source_id_column") or "source_id"
    cfg["metric_column"] = cfg.get("metric_column") or sug.get("metric_column") or "metric"
    cfg["value_column"] = cfg.get("value_column") or sug.get("value_column") or "value"
    cfg["unit_column"] = cfg.get("unit_column") or sug.get("unit_column") or "unit"
    cfg["condition_columns"] = cfg.get("condition_columns") if cfg.get("condition_columns") is not None \
        else (sug.get("condition_columns") or [])
    cfg["locator_columns"] = cfg.get("locator_columns") if cfg.get("locator_columns") is not None \
        else (sug.get("locator_columns") or [])
    cols = model.get("columns") or []
    cfg["statistic_column"] = cfg.get("statistic_column") or next(
        (c for c in cols if c.lower() in ("statistic", "stat", "statistics", "estimate_type")), None)
    cfg["comparator_column"] = cfg.get("comparator_column") or next(
        (c for c in cols if c.lower() in ("comparator", "comparison", "vs", "compared_to", "reference")), None)
    cfg["conflict_key"] = cfg.get("conflict_key") or cfg.get("identity_columns") or ["field", "condition"]
    if isinstance(cfg["conflict_key"], str):
        cfg["conflict_key"] = [cfg["conflict_key"]]
    cfg["affine_temperature"] = cfg.get("affine_temperature", cfg.get("temperature", "affine") != "difference")
    cfg["normalize_unit_aliases"] = cfg.get("normalize_unit_aliases", True)
    return cfg


def _get_unit_col_row(row: dict, spec: dict, cfg: dict):
    for uc in (spec.get("unit_columns") or ([spec.get("unit_column")] if spec.get("unit_column") else [])):
        if uc and row.get(uc) not in (None, ""):
            return str(row[uc])
    return None


def _cond_str(row: dict, cfg: dict) -> str:
    parts = []
    for c in cfg["condition_columns"]:
        v = row.get(c)
        if v not in (None, ""):
            parts.append(f"{c}={v}")
    return "; ".join(parts)


def _src_ref(row: dict, cfg: dict) -> str:
    parts = []
    for c in cfg["locator_columns"]:
        v = row.get(c)
        if v not in (None, ""):
            parts.append(f"{c}={v}")
    return "; ".join(parts)


def _register(ctx, row_id, rule_id, action, before, after, field="", formula="", source_ref=""):
    ctx["rule_counts"][rule_id] += 1
    change = {"change_id": f"CH{len(ctx['changes']) + 1:04d}", "row_id": row_id, "field": field,
              "rule_id": rule_id, "action": action, "before": before, "after": after}
    if formula:
        change["formula"] = formula
    if source_ref:
        change["source_ref"] = source_ref
    ctx["changes"].append(change)


def _anomaly(ctx, typ, row_id, field, detail, value=None, rule_id="", source_ref=""):
    ctx["anomalies"].append({"anomaly_id": f"A{len(ctx['anomalies']) + 1:04d}", "type": typ,
                             "row_id": row_id, "field": field, "detail": detail,
                             "value": value, "rule_id": rule_id, "source_ref": source_ref})


def _pending(ctx, typ, row_ids, field, detail, candidates=None, rule_id="", suggested_action=""):
    item = {"pending_id": f"P{len(ctx['pending']) + 1:04d}", "type": typ,
            "row_ids": row_ids if isinstance(row_ids, list) else [row_ids],
            "field": field, "detail": detail, "candidates": candidates or [],
            "rule_id": rule_id, "suggested_action": suggested_action}
    ctx["pending"].append(item)
    return item["pending_id"]


def _canonical_display_unit(u: str, cfg: dict) -> str:
    if not cfg.get("normalize_unit_aliases", True):
        return (u or "").strip()
    return display_unit(u)


def _apply_synonym(field: str, raw: str, spec: dict, cfg: dict, row_id: str, source_ref: str, ctx):
    """Categorical/string normalization. Returns (value, mapped_bool, ok, allowed_display)."""
    allowed = spec.get("allowed_values")
    syn = dict(spec.get("synonyms") or {})
    syn.update((cfg.get("synonyms") or {}).get(field, {}) if isinstance(cfg.get("synonyms"), dict) else {})
    key = raw.strip()
    nk = _norm_key(key)
    mapped = None
    for k, v in syn.items():
        if _norm_key(k) == nk:
            mapped = v
            break
    if mapped is not None:
        if allowed and not any(_norm_key(mapped) == _norm_key(a) for a in allowed):
            return key, False, False, None
        if str(mapped) != key:
            _register(ctx, row_id, "R08", "category_mapped", key, str(mapped), field=field, source_ref=source_ref)
        return str(mapped), True, True, None
    if allowed:
        for a in allowed:
            if _norm_key(a) == nk:
                return str(a), True, True, None
        return key, False, False, None
    return key, False, True, None


def _measurement(record: dict, canonical: str, raw_val: Any, raw_unit_from_row: str | None,
                 spec: dict, cfg: dict, row_id: str, source_id: str, row: dict, ctx,
                 unmapped_field: bool, metric_raw: str, source_ref: str) -> dict:
    flags: list[str] = []
    applied: set[str] = set()
    cond = _cond_str(row, cfg)
    stat = row.get(cfg["statistic_column"]) if cfg.get("statistic_column") else None
    comp = row.get(cfg["comparator_column"]) if cfg.get("comparator_column") else None
    base = {"row_id": row_id, "source_id": source_id, "field": canonical, "condition": cond,
            "statistic": None if stat in (None, "") else stat,
            "comparator": None if comp in (None, "") else comp,
            "source_ref": source_ref,
            "raw_value": "" if raw_val is None else str(raw_val),
            "raw_unit": (raw_unit_from_row or "").strip()}
    applied.add("R01")
    flags.append("row_identity_preserved")
    ctx["rule_counts"]["R01"] += 0
    if unmapped_field:
        flags.append("unmapped_field")
        applied.add("R09")
        _pending(ctx, "unmapped_field", row_id, canonical,
                 f"metric {metric_raw!r} is not in canonical_names/fields; kept as {canonical!r}",
                 rule_id="R09", suggested_action="confirm canonical field name")
        _anomaly(ctx, "unmapped_field", row_id, canonical, f"unmapped metric {metric_raw!r}",
                 value=metric_raw, rule_id="R09", source_ref=source_ref)

    raw_str = "" if raw_val is None else str(raw_val)
    parsed = parse_value(raw_str)
    kind = parsed["kind"]

    # ---------------- missing
    if kind == "missing":
        flags.append("missing_value")
        applied.add("R02")
        if raw_str.strip() != "":
            _register(ctx, row_id, "R02", "missing_normalized", raw_str, None, field=canonical, source_ref=source_ref)
        else:
            _register(ctx, row_id, "R02", "missing_value", "", None, field=canonical, source_ref=source_ref)
        _anomaly(ctx, "missing_value", row_id, canonical, f"value {raw_str!r} is a missing marker",
                 value=raw_str, rule_id="R02", source_ref=source_ref)
        rec = dict(base, value=None, unit=None, value_exact="", value_low=None, value_high=None,
                   operator="", error=None, standardized=False, flags=flags,
                   rules_applied=sorted(applied), duplicate_of=None, parsed_kind="missing",
                   significant_figures=None, extra={})
        return rec

    ftype = (spec.get("type") or "number").lower()

    # ---------------- text / categorical
    if kind == "text" or ftype in ("category", "string", "text"):
        if kind != "text" and ftype in ("category", "string", "text"):
            text_val = parsed.get("unit") and raw_str or raw_str  # keep raw text for categorical
            text_val = raw_str.strip()
        else:
            text_val = parsed.get("text", raw_str).strip()
            if ftype == "number":
                flags.append("unparsed_number")
                applied.add("R03")
                _anomaly(ctx, "unparsed_value", row_id, canonical,
                         f"value {raw_str!r} is not a number; kept as text", value=raw_str,
                         rule_id="R03", source_ref=source_ref)
        mapped_val, mapped, ok, _ = _apply_synonym(canonical, text_val, spec, cfg, row_id, source_ref, ctx)
        if not ok:
            flags.append("unmapped_category")
            applied.add("R09")
            _pending(ctx, "unmapped_category", row_id, canonical,
                     f"value {text_val!r} is not in allowed_values/synonyms for field {canonical!r}",
                     candidates=[{"raw": text_val}], rule_id="R09",
                     suggested_action="confirm mapping with a domain rule; do not invent a category")
            _anomaly(ctx, "unmapped_category", row_id, canonical, f"unmapped value {text_val!r}",
                     value=text_val, rule_id="R09", source_ref=source_ref)
            rec_value, standardized = text_val, False
        else:
            rec_value, standardized = mapped_val, bool(mapped) if mapped is not None else False
            if mapped and rec_value != text_val:
                applied.add("R08")
        rec = dict(base, value=rec_value, unit=None, value_exact=str(rec_value), value_low=None,
                   value_high=None, operator="", error=None, standardized=standardized,
                   flags=flags, rules_applied=sorted(applied), duplicate_of=None,
                   parsed_kind="text", significant_figures=None, extra={})
        return rec

    # ---------------- numeric
    applied.add("R03")
    unit_from_cell = parsed.get("unit") or ""
    if unit_from_cell and raw_unit_from_row in (None, ""):
        raw_unit = unit_from_cell
        applied.add("R04")
        flags.append("unit_extracted_from_value")
    else:
        raw_unit = (raw_unit_from_row or "").strip()
        if unit_from_cell and raw_unit_from_row and _norm_unit_text(unit_from_cell) != _norm_unit_text(raw_unit_from_row):
            flags.append("unit_cell_column_conflict")
            _pending(ctx, "unit_source_conflict", row_id, canonical,
                     f"unit in value cell {unit_from_cell!r} differs from unit column {raw_unit_from_row!r}",
                     candidates=[{"unit": unit_from_cell, "where": "value_cell"},
                                 {"unit": raw_unit_from_row, "where": "unit_column"}],
                     rule_id="R04", suggested_action="confirm which unit applies")
    target = (spec.get("target_unit") or "").strip() or None

    nums = shape_of(parsed)
    converted = False
    unit_out = raw_unit
    exact_str = ""
    formula = ""

    if not raw_unit:
        if target and any(v is not None for v in nums.values()):
            flags.append("unit_missing")
            applied.add("R17")
            _pending(ctx, "unit_missing", row_id, canonical,
                     f"numeric value {raw_str!r} has no unit; target unit {target!r} cannot be verified",
                     candidates=[{"value": raw_str, "unit": None}], rule_id="R17",
                     suggested_action="confirm the unit from the source row; do not assume the target unit")
            _anomaly(ctx, "unit_missing", row_id, canonical, "numeric value without unit",
                     value=raw_str, rule_id="R17", source_ref=source_ref)
        unit_out = ""
        exact_str = _shape_str(parsed)
        standardized = False
    else:
        # normalize spelling if no conversion is needed / possible
        try:
            ps = parse_unit(raw_unit)
        except UnitError as exc:
            flags.append("unknown_unit")
            applied.add("R10")
            _pending(ctx, "unknown_unit", row_id, canonical,
                     f"unit {raw_unit!r} cannot be parsed: {exc.message}",
                     candidates=[{"value": raw_str, "unit": raw_unit}], rule_id="R10",
                     suggested_action="add an explicit conversion rule for this unit or confirm it manually")
            _anomaly(ctx, "unknown_unit", row_id, canonical, f"unknown unit {raw_unit!r}",
                     value=raw_str, rule_id="R10", source_ref=source_ref)
            unit_out = raw_unit
            exact_str = _shape_str(parsed)
            standardized = False
        else:
            if target:
                try:
                    pt = parse_unit(target)
                except UnitError as exc:
                    flags.append("invalid_target_unit")
                    applied.add("R10")
                    _pending(ctx, "invalid_target_unit", row_id, canonical,
                             f"configured target unit {target!r} is not parseable: {exc.message}",
                             rule_id="R10", suggested_action="fix the unit in cleaning_config.json")
                    unit_out = raw_unit
                    exact_str = _shape_str(parsed)
                    standardized = False
                    pt = None
                if pt is not None:
                    if ps["dims"] != pt["dims"]:
                        flags.append("unit_incompatible")
                        applied.add("R10")
                        _pending(ctx, "unit_incompatible", row_id, canonical,
                                 f"unit {raw_unit!r} is not dimensionally convertible to {target!r}; "
                                 "the raw value and unit are kept unchanged",
                                 candidates=[{"value": raw_str, "unit": raw_unit}], rule_id="R10",
                                 suggested_action="provide a conversion factor/molar mass rule or confirm manually")
                        _anomaly(ctx, "unit_incompatible", row_id, canonical,
                                 f"cannot convert {raw_unit!r} to {target!r}", value=raw_str,
                                 rule_id="R10", source_ref=source_ref)
                        unit_out = raw_unit
                        exact_str = _shape_str(parsed)
                        standardized = False
                        ftemp = False
                    else:
                        ftemp = True
                else:
                    ftemp = False
            else:
                ftemp = True
            if ftemp:
                if target:
                    try:
                        conv = convert_numbers(nums, raw_unit, target, affine=cfg["affine_temperature"])
                    except UnitError as exc:
                        flags.append("unit_incompatible")
                        applied.add("R10")
                        _pending(ctx, "unit_incompatible", row_id, canonical, exc.message,
                                 candidates=[{"value": raw_str, "unit": raw_unit}], rule_id="R10",
                                 suggested_action="confirm the unit rule manually")
                        _anomaly(ctx, "unit_incompatible", row_id, canonical, exc.message,
                                 value=raw_str, rule_id="R10", source_ref=source_ref)
                        unit_out = raw_unit
                        exact_str = _shape_str(parsed)
                        standardized = False
                    else:
                        unit_changed = _norm_unit_text(raw_unit).lower() != _norm_unit_text(target).lower()
                        temp_conv = ps.get("temp") != pt.get("temp")
                        factor_changed = ps.get("factor") != pt.get("factor")
                        did_convert = unit_changed or temp_conv or factor_changed
                        unit_out = target
                        if did_convert:
                            converted = True
                            exact_str = _converted_exact_str(parsed, conv)
                            formula = _formula(parsed, raw_unit, target, conv)
                            applied.add("R06")
                            _register(ctx, row_id, "R06", "unit_converted", f"{raw_str}",
                                      f"{exact_str} {target}", field=canonical, formula=formula,
                                      source_ref=source_ref)
                            if kind != "number" and parsed.get("operator"):
                                applied.add("R16")
                            applied.add("R07")
                            applied.add("R18")
                        else:
                            exact_str = _shape_str(parsed)
                            if raw_unit != target:
                                applied.add("R05")
                                _register(ctx, row_id, "R05", "unit_normalized", raw_unit, target,
                                          field=canonical, source_ref=source_ref)
                                flags.append("unit_normalized")
                        standardized = True
                else:
                    # no target unit: normalize spelling only
                    disp = _canonical_display_unit(raw_unit, cfg)
                    if disp != raw_unit:
                        applied.add("R05")
                        _register(ctx, row_id, "R05", "unit_normalized", raw_unit, disp,
                                  field=canonical, source_ref=source_ref)
                        flags.append("unit_normalized")
                    unit_out = disp
                    exact_str = _shape_str(parsed)
                    standardized = True
    # ---------------- build value fields from converted/exact numbers
    if converted:
        conv_vals = convert_numbers(nums, raw_unit, target, affine=cfg["affine_temperature"])
        nums_out = conv_vals
    else:
        nums_out = nums
    sig = None
    rec = dict(base)
    rec.update({"unit": unit_out, "standardized": standardized, "flags": flags,
                "rules_applied": sorted(applied), "duplicate_of": None,
                "parsed_kind": kind, "extra": {}})
    # significant figures: each component keeps the input's own precision
    main_sig = err_sig = high_sig = None
    if converted:
        if kind == "pm":
            main_sig = sig_figs(nums["value"])
            err_sig = sig_figs(nums["error"])
        elif kind == "range":
            main_sig = sig_figs(nums["low"])
            high_sig = sig_figs(nums["high"])
        elif kind == "number":
            main_sig = sig_figs(nums["value"])
    sig = main_sig

    def _red(v, n=None):
        if v is None:
            return None
        if converted:
            return round_sig(v, n or main_sig)
        return v

    op = parsed.get("operator") or ""
    if kind == "number":
        rv = _red(nums_out.get("value"))
        ex = nums_out.get("value")
        rec.update({"value": jnum(rv), "value_exact": dec_str(ex), "value_low": None,
                    "value_high": None, "operator": op, "error": None,
                    "significant_figures": sig})
    elif kind == "pm":
        rv = _red(nums_out.get("value"), main_sig)
        re_ = _red(nums_out.get("error"), err_sig)
        rec.update({"value": jnum(rv),
                    "value_exact": f"{dec_str(nums_out.get('value'))} ± {dec_str(nums_out.get('error'))}",
                    "value_low": None, "value_high": None, "operator": op,
                    "error": jnum(re_), "error_exact": dec_str(nums_out.get("error")),
                    "significant_figures": sig})
    elif kind == "range":
        rl = _red(nums_out.get("low"), main_sig)
        rh = _red(nums_out.get("high"), high_sig)
        rec.update({"value": f"{dec_str(rl)}–{dec_str(rh)}",
                    "value_exact": f"{dec_str(nums_out.get('low'))}–{dec_str(nums_out.get('high'))}",
                    "value_low": jnum(rl), "value_high": jnum(rh), "operator": op,
                    "error": None, "significant_figures": sig})
    else:
        rec.update({"value": None, "value_exact": "", "value_low": None, "value_high": None,
                    "operator": op, "error": None, "significant_figures": sig})

    # rounding change record
    if converted and main_sig is not None:
        pairs = []
        if kind == "number":
            pairs = [(nums_out.get("value"), main_sig)]
        elif kind == "pm":
            pairs = [(nums_out.get("value"), main_sig), (nums_out.get("error"), err_sig)]
        elif kind == "range":
            pairs = [(nums_out.get("low"), main_sig), (nums_out.get("high"), high_sig)]
        changed = any(v is not None and dec_str(round_sig(v, n)) != dec_str(v) for v, n in pairs)
        if changed:
            applied.add("R07")
            _register(ctx, row_id, "R07", "value_rounded", rec["value_exact"],
                      str(rec.get("value")), field=canonical,
                      formula=f"{main_sig} significant figures, ROUND_HALF_EVEN", source_ref=source_ref)
            flags.append("rounded_to_input_significant_figures")
    if converted and kind != "number":
        applied.add("R16")
    if converted:
        flags.append("unit_converted")

    # out-of-range
    bounds = spec.get("bounds") or spec.get("range") or {}
    if isinstance(bounds, dict):
        lo_b = bounds.get("min", bounds.get("low"))
        hi_b = bounds.get("max", bounds.get("high"))
        vals = []
        if kind == "range":
            vals = [rec.get("value_low"), rec.get("value_high")]
        elif kind in ("number", "pm"):
            vals = [rec.get("value")]
        vals = [v for v in vals if isinstance(v, (int, float))]
        bad = False
        if lo_b is not None and any(v < float(lo_b) for v in vals):
            bad = True
        if hi_b is not None and any(v > float(hi_b) for v in vals):
            bad = True
        if bad:
            applied.add("R14")
            flags.append("out_of_range")
            _register(ctx, row_id, "R14", "out_of_range_flagged",
                      f"{rec.get('value')} {unit_out}".strip(), "flagged (value kept unchanged)",
                      field=canonical, formula=f"bounds [{lo_b}, {hi_b}]", source_ref=source_ref)
            _anomaly(ctx, "out_of_range", row_id, canonical,
                     f"value {rec.get('value')} {unit_out} outside bounds [{lo_b}, {hi_b}]",
                     value=rec.get("value"), rule_id="R14", source_ref=source_ref)
    rec["rules_applied"] = sorted(applied)
    rec["flags"] = flags
    return rec


def _shape_str(parsed: dict) -> str:
    k = parsed["kind"]
    if k == "number":
        return dec_str(parsed["value"])
    if k == "pm":
        return f"{dec_str(parsed['value'])} ± {dec_str(parsed['error'])}"
    if k == "range":
        return f"{dec_str(parsed['low'])}–{dec_str(parsed['high'])}"
    return ""


def _converted_exact_str(parsed: dict, conv: dict) -> str:
    k = parsed["kind"]
    if k == "number":
        return dec_str(conv.get("value"))
    if k == "pm":
        return f"{dec_str(conv.get('value'))} ± {dec_str(conv.get('error'))}"
    if k == "range":
        return f"{dec_str(conv.get('low'))}–{dec_str(conv.get('high'))}"
    return ""


def _formula(parsed: dict, src: str, dst: str, conv: dict) -> str:
    try:
        ps, pd = parse_unit(src), parse_unit(dst)
        ratio = ps["factor"] / pd["factor"]
        if ps.get("temp") and pd.get("temp"):
            return f"T({dst}) = (T({src}) - {pd['temp'][1]} + {ps['temp'][1]}) / {pd['temp'][0]} (affine); K-based"
        return f"value({dst}) = value({src}) × ({ps['factor']} / {pd['factor']}) = value({src}) × {ratio}"
    except Exception:  # noqa: BLE001
        return f"convert {src} -> {dst}"


# --------------------------------------------------------------------------- clean run
def clean(model: dict, cfg: dict) -> dict:
    ctx = {"changes": [], "anomalies": [], "pending": [], "rule_counts": Counter()}
    fields = cfg["fields_resolved"]
    rows = model.get("records") or []
    records = []
    if cfg["format"] == "wide" and not fields:
        # auto fields from columns
        skip = {cfg["row_id_column"], cfg["source_id_column"]}
        skip |= set(cfg["condition_columns"]) | set(cfg["locator_columns"])
        for c in model.get("columns") or []:
            if c in skip or c.lower() in ("unit", "units", "statistic", "stat", "comparator", "comparison"):
                continue
            fields[c] = {"canonical": c, "source_columns": [c], "type": "number"}
        cfg["fields_resolved"] = fields
    for ci, row in enumerate(rows):
        row_id = str(row.get("row_id") or row.get(cfg["row_id_column"]) or f"R{ci + 1:04d}")
        source_id = str(row.get("source_id") or row.get(cfg["source_id_column"]) or "S1")
        source_ref = _src_ref(row, cfg)
        if cfg["format"] == "long":
            metric_raw = row.get(cfg["metric_column"])
            if metric_raw in (None, ""):
                metric_raw = ""
            canonical, mapped_from, mapped_ok = _resolve_metric(str(metric_raw), cfg, fields)
            metric_mapped = bool(mapped_ok and mapped_from and str(mapped_from) != canonical)
            if metric_mapped:
                _register(ctx, row_id, "R08", "field_name_mapped", str(mapped_from), canonical,
                          field=canonical, source_ref=source_ref)
            spec = fields.get(canonical) or {}
            raw_val = row.get(cfg["value_column"])
            raw_unit_row = row.get(cfg["unit_column"]) if cfg.get("unit_column") else None
            rec = _measurement(row, canonical, raw_val, None if raw_unit_row in (None, "") else str(raw_unit_row),
                               spec, cfg, row_id, source_id, row, ctx, not mapped_ok,
                               str(metric_raw), source_ref)
            if metric_mapped:
                rec["rules_applied"] = sorted(set(rec["rules_applied"]) | {"R08"})
            rec["row_index"] = ci + 1
            rec["extra"] = {c: row.get(c) for c in cfg["conflict_key"]
                            if c not in ("field", "condition") and c in row}
            records.append(rec)
        else:  # wide
            for field, spec in fields.items():
                cols = spec.get("source_columns") or [field]
                present = [c for c in cols if c in row]
                if not present:
                    continue
                col = present[0]
                raw_val = row.get(col)
                if raw_val is None or (isinstance(raw_val, str) and raw_val.strip() == ""):
                    if col not in row:
                        continue
                raw_unit_row = _get_unit_col_row(row, spec, cfg)
                if raw_unit_row is None:
                    for c in present[1:]:
                        if "unit" in c.lower():
                            raw_unit_row = row.get(c)
                if raw_unit_row is None and spec.get("unit_column"):
                    raw_unit_row = row.get(spec["unit_column"])
                rec = _measurement(row, field, raw_val,
                                   None if raw_unit_row in (None, "") else str(raw_unit_row),
                                   spec, cfg, row_id, source_id, row, ctx, False, col, source_ref)
                rec["row_index"] = ci + 1
                rec["extra"] = {c: row.get(c) for c in cfg["conflict_key"]
                                if c not in ("field", "condition") and c in row}
                records.append(rec)

    # ---------------- exact duplicates on original rows
    hashes: dict[str, str] = {}
    row_dup: dict[str, str] = {}
    for ci, row in enumerate(rows):
        row_id = str(row.get("row_id") or row.get(cfg["row_id_column"]) or f"R{ci + 1:04d}")
        content = {k: v for k, v in row.items() if k not in ("row_id",) and not str(k).startswith("__")}
        h = hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        if h in hashes:
            row_dup[row_id] = hashes[h]
        else:
            hashes[h] = row_id
    for rec in records:
        rd = row_dup.get(rec["row_id"])
        if rd and rec.get("duplicate_of") is None:
            rec["duplicate_of"] = rd
            rec["flags"].append(f"exact_duplicate_of:{rd}")
            rec["rules_applied"] = sorted(set(rec["rules_applied"]) | {"R11"})
            _register(ctx, rec["row_id"], "R11", "duplicate_marked", rec["row_id"], f"duplicate_of={rd}",
                      field=rec["field"], source_ref=rec["source_ref"])

    # ---------------- identity duplicates + conflicts
    def val_repr(rec):
        if rec.get("parsed_kind") == "missing" or rec.get("value") is None:
            return None
        v = rec.get("value_exact") if rec.get("standardized") else (
            f"{rec.get('raw_value')} {rec.get('raw_unit')}".strip())
        if rec.get("parsed_kind") == "range":
            v = f"{rec.get('value_exact')} {rec.get('unit') or ''}".strip()
        else:
            v = f"{v} {rec.get('unit') or ''}".strip()
        return re.sub(r"\s+", " ", v).strip().lower()

    id_groups: dict[tuple, list] = {}
    conflict_groups: dict[tuple, list] = {}
    for rec in records:
        vr = val_repr(rec)
        if vr is None:
            continue
        idk = (rec["source_id"], rec["field"], rec["condition"], vr)
        id_groups.setdefault(idk, []).append(rec)
        if rec.get("parsed_kind") not in ("number", "pm", "range") or not rec.get("standardized"):
            continue
        ck_parts = []
        complete = True
        for k in cfg["conflict_key"]:
            if k == "field":
                v = rec["field"]
            elif k == "condition":
                v = rec["condition"]
            elif k == "source_id":
                v = rec["source_id"]
            else:
                v = (rec.get("extra") or {}).get(k)
            if v in (None, ""):
                complete = False
            ck_parts.append(str(v))
        if complete:
            conflict_groups.setdefault(tuple(ck_parts), []).append(rec)
        else:
            if "condition" in cfg["conflict_key"] and not rec["condition"]:
                rec["flags"].append("identity_incomplete")
                rec["rules_applied"] = sorted(set(rec["rules_applied"]) | {"R15"})

    dup_groups = []
    for idk, recs in id_groups.items():
        if len(recs) < 2:
            continue
        first = recs[0]
        for r in recs[1:]:
            if r.get("duplicate_of") is None and r["row_id"] != first["row_id"]:
                r["duplicate_of"] = first["row_id"]
                r["flags"].append(f"identity_duplicate_of:{first['row_id']}")
                r["rules_applied"] = sorted(set(r["rules_applied"]) | {"R12"})
                _register(ctx, r["row_id"], "R12", "identity_duplicate_marked", r["row_id"],
                          f"duplicate_of={first['row_id']}", field=r["field"], source_ref=r["source_ref"])
        dup_groups.append({"type": "identity_duplicate", "rows": [r["row_id"] for r in recs],
                           "field": first["field"], "value_repr": idk[3],
                           "suggestion": f"merge {len(recs)} identical measurements (same source/field/condition/value); keep all rows with duplicate_of flags until confirmed"})
    seen_dup_rows = {tuple(sorted(g["rows"])) for g in dup_groups}
    for rd, orig in row_dup.items():
        if not any(rd in g["rows"] and orig in g["rows"] for g in dup_groups):
            dup_groups.append({"type": "exact_duplicate", "rows": [orig, rd],
                               "suggestion": "identical row content; keep one copy after confirmation"})

    # conflicts
    for ck, recs in conflict_groups.items():
        vals = {val_repr(r) for r in recs if val_repr(r) is not None}
        if len(vals) <= 1:
            continue
        sources = {r["source_id"] for r in recs}
        ctype = "source_conflict" if len(sources) > 1 else "same_source_conflict"
        pid = _pending(ctx, ctype, [r["row_id"] for r in recs], recs[0]["field"],
                       f"{ctype} on {list(ck)}: {len(vals)} distinct values from {len(sources)} source(s); "
                       "no value chosen, conversion does not resolve value conflicts",
                       candidates=[{"row_id": r["row_id"], "source_id": r["source_id"],
                                    "value": r.get("value"), "unit": r.get("unit"),
                                    "raw_value": r.get("raw_value"), "raw_unit": r.get("raw_unit"),
                                    "condition": r.get("condition"), "source_ref": r.get("source_ref")}
                                   for r in recs],
                       rule_id="R13",
                       suggested_action="review the source contexts; keep the conflict open until a human/scientific ruling")
        for r in recs:
            r["flags"].append(f"conflict_group:{pid}")
            r["rules_applied"] = sorted(set(r["rules_applied"]) | {"R13"})
        _register(ctx, recs[0]["row_id"], "R13", "conflict_flagged", f"{len(vals)} values", f"{pid} ({ctype})",
                  field=recs[0]["field"], source_ref=recs[0]["source_ref"])

    # ---------------- finalize records: stable flag order
    for rec in records:
        f = []
        for x in rec["flags"]:
            if x not in f:
                f.append(x)
        rec["flags"] = ";".join(f)
        rec["duplicate_of"] = rec.get("duplicate_of") or ""
        rec.setdefault("error_exact", "")
        rec.setdefault("value_low", None)
        rec.setdefault("value_high", None)
        rec.setdefault("operator", "")
        rec.setdefault("significant_figures", None)
        rec.setdefault("extra", {})

    # rule counts: union of rules applied on records + trace/derived invariants
    counts = Counter()
    for rec in records:
        for rid in rec["rules_applied"]:
            counts[rid] += 1
    counts["R19"] = len(ctx["changes"])
    counts["R20"] = 1
    return {"records": records, "changes": ctx["changes"], "pending": ctx["pending"],
            "anomalies": ctx["anomalies"], "rule_counts": dict(counts),
            "dedupe_suggestions": dup_groups}


CSV_COLUMNS = ["row_id", "source_id", "field", "raw_value", "raw_unit", "value", "unit",
               "value_exact", "value_low", "value_high", "operator", "error", "statistic",
               "condition", "comparator", "standardized", "flags", "duplicate_of",
               "rules_applied", "source_ref", "significant_figures", "parsed_kind"]


def csv_val(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def json_record(rec: dict) -> dict:
    r = dict(rec)
    r["rules_applied"] = ";".join(rec.get("rules_applied") or []) if isinstance(rec.get("rules_applied"), list) else rec.get("rules_applied", "")
    return r


def write_outputs(out_dir: Path, model: dict, cfg: dict, result: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    records = result["records"]
    # cleaned.csv
    with open(out_dir / "cleaned.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_COLUMNS)
        for rec in records:
            w.writerow([csv_val(rec.get(c)) for c in CSV_COLUMNS])
    # cleaned.json
    cleaned_json = {"schema_version": "cleaned-table/v1", "case_id": model.get("case_id"),
                    "config_summary": {"format": cfg["format"], "fields": list(cfg["fields_resolved"].keys()),
                                       "conflict_key": cfg["conflict_key"],
                                       "condition_columns": cfg["condition_columns"]},
                    "summary": _summary(result),
                    "records": [json_record(r) for r in records]}
    (out_dir / "cleaned.json").write_text(json.dumps(cleaned_json, ensure_ascii=False, indent=2), encoding="utf-8")
    # changes.jsonl
    (out_dir / "changes.jsonl").write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in result["changes"]) + ("\n" if result["changes"] else ""),
        encoding="utf-8")
    (out_dir / "pending_confirmation.json").write_text(
        json.dumps({"schema_version": "pending-confirmation/v1", "count": len(result["pending"]),
                    "items": result["pending"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "anomalies.json").write_text(
        json.dumps({"schema_version": "anomalies/v1", "count": len(result["anomalies"]),
                    "items": result["anomalies"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "dedupe_suggestions.json").write_text(
        json.dumps({"schema_version": "dedupe-suggestions/v1", "groups": result["dedupe_suggestions"]},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    rules_applied = {"schema_version": "rules-applied/v1",
                     "rules": [{"rule_id": rid, "description": desc,
                                "count": int(result["rule_counts"].get(rid, 0))} for rid, desc in RULES.items()]}
    (out_dir / "rules_applied.json").write_text(json.dumps(rules_applied, ensure_ascii=False, indent=2), encoding="utf-8")
    # report
    lines = [f"# Cleaning report — {model.get('case_id')}", "",
             f"- input records: **{len(model.get('records') or [])}**; cleaned measurement records: **{len(records)}**",
             f"- format: `{cfg['format']}`; fields: {', '.join(cfg['fields_resolved'].keys()) or '(none)'}",
             f"- condition/identity columns: {', '.join(cfg['condition_columns']) or '(none)'}; conflict key: {cfg['conflict_key']}",
             f"- changes: **{len(result['changes'])}**; pending confirmations: **{len(result['pending'])}**; "
             f"anomalies: **{len(result['anomalies'])}**; duplicate groups: **{len(result['dedupe_suggestions'])}**", ""]
    lines += ["## Rule counts", "", "| rule | count | description |", "|---|---:|---|"]
    for rid, desc in RULES.items():
        lines.append(f"| {rid} | {int(result['rule_counts'].get(rid, 0))} | {desc} |")
    lines += ["", "## Pending confirmation", ""]
    if result["pending"]:
        for p in result["pending"]:
            lines.append(f"- **{p['pending_id']}** `{p['type']}` rows {p['row_ids']} field `{p['field']}` "
                         f"({p['rule_id']}): {p['detail']}")
    else:
        lines.append("- none")
    lines += ["", "## Anomalies", ""]
    if result["anomalies"]:
        for a in result["anomalies"]:
            lines.append(f"- `{a['type']}` row `{a['row_id']}` field `{a['field']}` ({a['rule_id']}): {a['detail']}")
    else:
        lines.append("- none")
    lines += ["", "## Duplicate suggestions", ""]
    if result["dedupe_suggestions"]:
        for g in result["dedupe_suggestions"]:
            lines.append(f"- {g['type']}: rows {g['rows']} — {g['suggestion']}")
    else:
        lines.append("- none")
    lines += ["", "## Changes (first 60)", "", "| change | row | rule | action | before | after |", "|---|---|---|---|---|---|"]
    for c in result["changes"][:60]:
        b = str(c.get("before", "")).replace("|", "\\|")[:60]
        a = str(c.get("after", "")).replace("|", "\\|")[:60]
        lines.append(f"| {c['change_id']} | {c['row_id']} | {c['rule_id']} | {c['action']} | {b} | {a} |")
    (out_dir / "cleaning_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"outputs": {"cleaned_csv": "cleaned.csv", "cleaned_json": "cleaned.json",
                        "changes": "changes.jsonl", "pending_confirmation": "pending_confirmation.json",
                        "anomalies": "anomalies.json", "dedupe_suggestions": "dedupe_suggestions.json",
                        "rules_applied": "rules_applied.json", "report": "cleaning_report.md",
                        "result": "result.json"}}


def _summary(result: dict) -> dict:
    records = result["records"]
    standardized = sum(1 for r in records if r.get("standardized"))
    missing = sum(1 for r in records if r.get("parsed_kind") == "missing")
    return {
        "input_rows": None,
        "measurement_records": len(records),
        "standardized_records": standardized,
        "missing_records": missing,
        "converted_records": sum(1 for r in records if "unit_converted" in str(r.get("flags", ""))),
        "duplicate_records": sum(1 for r in records if r.get("duplicate_of")),
        "pending_items": len(result["pending"]),
        "anomalies": len(result["anomalies"]),
        "changes": len(result["changes"]),
        "rule_counts": {k: int(v) for k, v in result["rule_counts"].items()},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--config", default=None)
    a = ap.parse_args(argv)
    work, out = Path(a.work), Path(a.output)
    model_path = work / "input_model.json"
    if not model_path.is_file():
        print(f"ERROR: {model_path} missing; run read_inputs.py first", file=sys.stderr)
        return 2
    model = json.loads(model_path.read_text(encoding="utf-8"))
    cfg_path = Path(a.config) if a.config else work / "cleaning_config.json"
    raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    cfg = normalize_config(raw_cfg, model)
    result = clean(model, cfg)
    result["summary"] = _summary(result)
    result["summary"]["input_rows"] = len(model.get("records") or [])
    meta = write_outputs(out, model, cfg, result)

    # --- result.json (case_id + output_contract + full records)
    contract = model.get("output_contract")
    if not isinstance(contract, dict) or not contract:
        contract = {"case_id": "", "status": "", "result": ""}
    extra = {}
    ex_path = work / "extra_contract.json"
    if ex_path.is_file():
        try:
            extra = json.loads(ex_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            extra = {}
    status = "input_error" if not model.get("records") else ("partial" if result["pending"] else "completed")
    result_obj = {"summary": result["summary"], "outputs": meta["outputs"],
                  "records": [json_record(r) for r in result["records"]]}
    payload = {}
    for key in contract:
        if key == "case_id":
            payload[key] = model.get("case_id")
        elif key == "status":
            payload[key] = status
        elif key in ("result", "results", "table", "cleaned"):
            payload[key] = result_obj
        elif key in ("changes", "change_log", "change_records"):
            payload[key] = result["changes"]
        elif key in ("pending", "pending_confirmation", "pending_items"):
            payload[key] = result["pending"]
        elif key in ("anomalies", "anomaly_report"):
            payload[key] = result["anomalies"]
        elif key in ("dedupe", "dedupe_suggestions", "duplicates"):
            payload[key] = result["dedupe_suggestions"]
        elif key in ("rules", "rules_applied"):
            payload[key] = {"rules": [{"rule_id": rid, "description": desc,
                                       "count": int(result["rule_counts"].get(rid, 0))} for rid, desc in RULES.items()]}
        elif key in extra:
            payload[key] = extra[key]
        elif key in model:
            payload[key] = model[key]
        else:
            payload[key] = None
    payload.setdefault("case_id", model.get("case_id"))
    payload["status"] = payload.get("status", status)
    payload["status_reason"] = ("no input records" if status == "input_error" else
                                ("open pending confirmations (unknown/incompatible units, unmapped names, conflicts or duplicates)"
                                 if status == "partial" else "all records cleaned; no open pending items"))
    payload["result"] = result_obj
    payload["changes"] = result["changes"]
    payload["pending_confirmation"] = result["pending"]
    payload["anomalies"] = result["anomalies"]
    payload["dedupe_suggestions"] = result["dedupe_suggestions"]
    payload["rules_applied"] = {"rules": [{"rule_id": rid, "description": desc,
                                           "count": int(result["rule_counts"].get(rid, 0))} for rid, desc in RULES.items()]}
    payload["source"] = model.get("source") or {}
    payload["run"] = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "cleaner": "clean_table.py/v1", "skill": "data-cleaning-standardization",
                      "config_path": str(cfg_path) if cfg_path.is_file() else None,
                      "config_sha256": hashlib.sha256(cfg_path.read_bytes()).hexdigest() if cfg_path.is_file() else None}
    (out / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- validate
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import validate_outputs as VO  # noqa: E402
    report = VO.validate(model, cfg, out)
    payload["validation"] = {"ok": report["ok"], "errors": report["errors"],
                             "checks": report.get("checks", {})}
    (out / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"case_id": model.get("case_id"), "status": status,
                      "summary": result["summary"],
                      "validation_ok": report["ok"], "errors": report["errors"][:10]},
                     ensure_ascii=False, indent=2))
    print("RESULT:", "PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
