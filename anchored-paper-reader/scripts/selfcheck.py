#!/usr/bin/env python3
"""selfcheck.py — end-to-end synthetic self-check for the anchored paper-reader Skill.

Self-authored synthetic paper (NOT a platform case):
  read_case → locate → select → context → question → record-qa (with evidence verification)
  → annotate → position → local reader server round-trip → finalize → determinism,
  plus negative cases (bad quote/claim without evidence/bad status/unknown selection) and
  a scanned-PDF input_error path.

Usage: python3 selfcheck.py [--work DIR]  → prints `RESULT: PASS (n/n checks)`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
import readerlib  # noqa: E402

CHECKS, FAILS = [], []


def check(name, cond, detail=""):
    CHECKS.append(name)
    if cond:
        print(f"  ok  {name}")
    else:
        FAILS.append(name)
        print(f"FAIL  {name} {detail}")


def run(args, expect=0):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, env=env)
    if r.returncode != expect:
        print("CMD:", " ".join(args))
        print("STDOUT:", r.stdout[-2500:])
        print("STDERR:", r.stderr[-2500:])
        raise AssertionError(f"exit {r.returncode} != {expect}")
    return r.stdout.strip()


def parse(out):
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
        if " " in line and line.split(" ", 1)[1].startswith("{"):
            return json.loads(line.split(" ", 1)[1])
    return {}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def http_get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def http_post(url, obj, timeout=5):
    data = json.dumps(obj).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8", "replace"))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=str(SKILL.parent / "work"))
    a = ap.parse_args()
    work = Path(a.work) / "_selfcheck"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    inp = SKILL / "examples" / "synthetic_case" / "input"
    scripts = HERE
    state_path = work / "reading" / "state.json"

    run([str(scripts / "probe_env.py"), "--work", str(work)])
    run([str(scripts / "read_case.py"), "--input", str(inp), "--work", str(work)])
    facts = readerlib.read_json(work / "case_facts.json")
    state = readerlib.read_json(state_path)
    doc = state["documents"]["D1"]
    check("read_case: case_id", facts["case_id"] == "SYN-READ-01")
    check("read_case: one document, 2 pages, >=15 blocks", len(facts["documents"]) == 1 and doc["pages"][0]["page"] == 1 and len(doc["pages"]) == 2 and len(doc["blocks"]) >= 15, len(doc["blocks"]))
    check("read_case: page labels [None,'1']", [p["printed_label"] for p in doc["pages"]] == [None, "1"], [p["printed_label"] for p in doc["pages"]])
    check("read_case: text layer present", doc["no_text_layer"] is False and facts["scanned_documents"] == [])

    # locate
    j = parse(run([str(scripts / "reader_cli.py"), "locate", "--work", str(work), "--doc", "D1", "--keyword", "3.2 ± 0.4"]))
    hits_page2 = [r for r in j["results"] if r["page"] == 2 and r["printed_page"] == "1" and r["section"] == "3. Results"]
    check("locate keyword hits include Results page 2 / printed 1", j["count"] >= 2 and bool(hits_page2), j.get("results", [])[:2])
    j = parse(run([str(scripts / "reader_cli.py"), "locate", "--work", str(work), "--doc", "D1", "--section", "Results"]))
    check("locate section returns only Results", j["count"] >= 2 and all("Results" in r["section"] for r in j["results"]), j["count"])
    j = parse(run([str(scripts / "reader_cli.py"), "locate", "--work", str(work), "--doc", "D1", "--printed-page", "1"]))
    check("locate printed page 1 maps to physical page 2", j["count"] >= 5 and all(r["page"] == 2 and r["printed_page"] == "1" for r in j["results"]), j["count"])
    j = parse(run([str(scripts / "reader_cli.py"), "locate", "--work", str(work), "--doc", "D1", "--block", "D1-B0009"]))
    check("locate block returns exact block", j["count"] == 1 and j["results"][0]["block_id"] == "D1-B0009")
    b9 = doc["blocks"][8]
    disc_block = next(b["block_id"] for b in doc["blocks"] if "radiotracer assay measures sulfate reduction" in b["text"])

    # selection
    quote1 = "Oxygen penetrated 3.2 ± 0.4 mm in low-organic-carbon cores and 1.1 ± 0.2 mm in high-organic-carbon cores (p = 0.003)."
    j = parse(run([str(scripts / "reader_cli.py"), "select", "--work", str(work), "--doc", "D1", "--quote", quote1, "--label", "main result"]))
    sel1 = j["selection"]
    check("select creates SEL-001 on page 2 / printed 1", sel1["selection_id"] == "SEL-001" and sel1["page"] == 2 and sel1["printed_page"] == "1" and sel1["section"] == "3. Results" and sel1["block_ids"] == ["D1-B0009"], sel1)
    h0 = sha(state_path)
    r = run([str(scripts / "reader_cli.py"), "select", "--work", str(work), "--doc", "D1", "--quote", "This sentence is not in the paper."], expect=2)
    check("select rejects quote not in document", parse(r)["error"]["code"] == "E_SELECTION_QUOTE_NOT_FOUND")
    check("failed select leaves state unchanged", sha(state_path) == h0)

    # context
    ctx = json.loads(run([str(scripts / "reader_cli.py"), "context", "--work", str(work), "--selection", "SEL-001"]))
    check("context includes selection + neighbours", any(b["is_selected"] for b in ctx["context_blocks"]) and len(ctx["context_blocks"]) >= 3 and "printed 1" in ctx["page_label"], len(ctx["context_blocks"]))
    txt = run([str(scripts / "reader_cli.py"), "context", "--work", str(work), "--selection", "SEL-001", "--text"])
    check("context --text shows selected marker and guidance", "SELECTED" in txt and "Guidance:" in txt and "Every claim must cite" in txt)

    # question + pending
    q = parse(run([str(scripts / "reader_cli.py"), "question", "--work", str(work), "--selection", "SEL-001",
                   "--question", "What is the relationship between organic carbon and oxygen penetration in these cores?"]))["question"]
    check("question stored as Q-001 open", q["question_id"] == "Q-001" and q["status"] == "open")
    pend = json.loads(run([str(scripts / "reader_cli.py"), "pending", "--work", str(work)]))
    check("pending lists Q-001", pend["count"] == 1 and pend["questions"][0]["question_id"] == "Q-001")

    # answer 1 (valid)
    good = {
        "status": "answered",
        "answer": "High organic carbon is associated with reduced oxygen penetration (1.1 ± 0.2 mm vs 3.2 ± 0.4 mm; p = 0.003) and with higher sulfate reduction (2.4-fold; 0.48 vs 0.20 µmol cm⁻³ d⁻¹) in the supplied cores.",
        "claims": [
            {"text": "Oxygen penetration was shorter in high-organic-carbon cores (1.1 ± 0.2 mm) than in low-organic-carbon cores (3.2 ± 0.4 mm), with p = 0.003.",
             "evidence": [{"selection": "SEL-001"}]},
            {"text": "Sulfate reduction was 2.4-fold higher in high-organic-carbon cores (0.48 vs 0.20 µmol cm⁻³ d⁻¹).",
             "evidence": [{"block_id": "D1-B0009", "quote": "Sulfate reduction was 2.4-fold higher in high-organic-carbon cores (0.48 versus 0.20 µmol cm⁻³ d⁻¹)."}]},
        ],
        "uncertainties": ["The Discussion states the experiment cannot separate respiration from chemical oxygen demand."],
    }
    (work / "ans1.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")

    # negative QAs
    bad = json.loads(json.dumps(good)); bad["claims"][0]["evidence"] = [{"quote": "an invented claim with no source sentence"}]
    (work / "bad_quote.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    h0 = sha(state_path)
    r = run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-001", "--question-id", "Q-001", "--answer-file", str(work / "bad_quote.json")], expect=2)
    check("invented quote rejected", parse(r)["error"]["code"] == "E_EVIDENCE_QUOTE_NOT_FOUND")
    bad = json.loads(json.dumps(good)); bad["claims"][0]["evidence"] = []
    (work / "bad_ev.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-001", "--question-id", "Q-001", "--answer-file", str(work / "bad_ev.json")], expect=2)
    check("claim without evidence rejected", parse(r)["error"]["code"] == "E_CLAIM_WITHOUT_EVIDENCE")
    bad = json.loads(json.dumps(good)); bad["claims"] = []
    (work / "bad_claims.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-001", "--question-id", "Q-001", "--answer-file", str(work / "bad_claims.json")], expect=2)
    check("answered with no claims rejected", parse(r)["error"]["code"] == "E_CLAIM_WITHOUT_EVIDENCE")
    r = run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-999", "--question-id", "Q-001", "--answer-file", str(work / "ans1.json")], expect=2)
    check("unknown selection rejected", parse(r)["error"]["code"] == "E_SELECTION_NOT_FOUND")
    bad = json.loads(json.dumps(good)); bad["status"] = "maybe"
    (work / "bad_status.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-001", "--question-id", "Q-001", "--answer-file", str(work / "bad_status.json")], expect=2)
    check("bad status rejected", parse(r)["error"]["code"] == "E_BAD_STATUS")
    check("invalid QAs leave state unchanged", sha(state_path) == h0)

    j = parse(run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-001", "--question-id", "Q-001", "--answer-file", str(work / "ans1.json")]))
    qa1 = j["qa"]
    check("QA-001 recorded as answered with 2 claims", qa1["qa_id"] == "QA-001" and qa1["status"] == "answered" and len(qa1["claims"]) == 2, qa1.get("qa_id"))
    check("QA claims carry locators", all(c["location"]["page"] == 2 and c["location"]["printed_page"] == "1" and c["location"]["section"] == "3. Results" and c["location"]["source_id"] == "D1" for c in qa1["claims"]), [c["location"] for c in qa1["claims"]])
    check("QA evidence verified", all(e["verified"] for c in qa1["claims"] for e in c["evidence"]))

    # selection 2 + insufficient evidence answer
    disc_quote = "The radiotracer assay measures sulfate reduction, not total carbon mineralization."
    sel2 = parse(run([str(scripts / "reader_cli.py"), "select", "--work", str(work), "--doc", "D1", "--quote", disc_quote]))["selection"]
    check("SEL-002 in Discussion", sel2["selection_id"] == "SEL-002" and sel2["section"] == "4. Discussion" and sel2["page"] == 2)
    q2 = parse(run([str(scripts / "reader_cli.py"), "question", "--work", str(work), "--selection", "SEL-002",
                    "--question", "What fraction of carbon mineralization is due to sulfate reduction?"]))["question"]
    ans2 = {"status": "insufficient_evidence", "answer": "The supplied text states that the radiotracer assay measures sulfate reduction, not total carbon mineralization; no fraction of total carbon mineralization is reported.", "claims": [], "uncertainties": ["No total carbon mineralization measurement is reported in the supplied paper."]}
    (work / "ans2.json").write_text(json.dumps(ans2, ensure_ascii=False), encoding="utf-8")
    qa2 = parse(run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-002", "--question-id", q2["question_id"], "--answer-file", str(work / "ans2.json")]))["qa"]
    check("QA-002 recorded as insufficient_evidence with 0 claims", qa2["qa_id"] == "QA-002" and qa2["status"] == "insufficient_evidence" and qa2["claims"] == [], qa2.get("qa_id"))

    # annotation + position
    ann1 = parse(run([str(scripts / "reader_cli.py"), "annotate", "--work", str(work), "--selection", "SEL-001", "--tag", "finding",
                      "--note", "Main quantitative result for oxygen penetration; note printed page 1 corresponds to physical page 2."]))["annotation"]
    check("annotation ANN-001 anchored on SEL-001", ann1["annotation_id"] == "ANN-001" and ann1["page"] == 2 and ann1["printed_page"] == "1" and ann1["section"] == "3. Results")
    pos = parse(run([str(scripts / "reader_cli.py"), "position", "--work", str(work), "--doc", "D1", "--page", "2"]))["position"]
    check("reading position persisted page 2", pos["page"] == 2 and pos["printed_page"] == "1")
    v = parse(run([str(scripts / "reader_cli.py"), "verify", "--work", str(work)]))
    check("verify ok before server test", v["ok"] is True and v["qas"] == 2 and v["annotations"] == 1, v)

    # local reader server round-trip
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, str(scripts / "reader_server.py"), "--work", str(work), "--port", str(port)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    try:
        ready = False
        for _ in range(80):
            if proc.poll() is not None:
                break
            try:
                st, body = http_get(base + "/api/health", timeout=1)
                if st == 200:
                    ready = True
                    break
            except Exception:
                time.sleep(0.15)
        check("reader server starts and /api/health ok", ready, "server failed to start")
        if ready:
            st, html = http_get(base + "/")
            check("server serves reader UI", st == 200 and "Anchored Paper Reader" in html and "Save question" in html)
            st, body = http_get(base + "/api/state")
            srv_state = json.loads(body)
            check("server /api/state shows workspaces", st == 200 and len(srv_state["documents"]) == 1 and len(srv_state["selections"]) == 2)
            st, body = http_get(base + "/api/doc?doc=D1")
            dv = json.loads(body)
            check("server /api/doc returns blocks", st == 200 and len(dv["blocks"]) >= 15 and dv["blocks"][0]["block_id"] == "D1-B0001")
            st, body = http_post(base + "/api/select", {"doc_id": "D1", "block_id": disc_block})
            sel3 = body["selection"]
            check("server selection creates SEL-003 with context", st == 200 and sel3["selection_id"] == "SEL-003" and "radiotracer assay" in sel3["quote"] and len(body.get("context_blocks", [])) >= 2, body.get("selection", {}).get("selection_id"))
            st, body = http_post(base + "/api/question", {"selection_id": "SEL-003", "question": "What does the radiotracer assay measure, and what does it not measure?"})
            check("server question creates Q-003 open", st == 200 and body["question"]["question_id"] == "Q-003" and body["question"]["status"] == "open")
            st, body = http_post(base + "/api/annotate", {"selection_id": "SEL-003", "note": "Assay-scope limitation: reports sulfate reduction only, not total carbon mineralization."})
            check("server annotation creates ANN-002", st == 200 and body["annotation"]["annotation_id"] == "ANN-002")
            st, body = http_post(base + "/api/position", {"doc_id": "D1", "page": 1})
            check("server position updates reading position", st == 200 and body["position"]["page"] == 1)
            st, body = http_post(base + "/api/question", {"selection_id": "SEL-999", "question": "bad"})
            check("server rejects invalid selection with JSON error", st == 400 and body.get("error", {}).get("code") == "E_SELECTION_NOT_FOUND", body)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    pend = json.loads(run([str(scripts / "reader_cli.py"), "pending", "--work", str(work)]))
    check("pending after server shows Q-003", pend["count"] == 1 and pend["questions"][0]["question_id"] == "Q-003" and pend["questions"][0]["selection_id"] == "SEL-003", pend)
    ans3 = {"status": "answered", "answer": "The radiotracer assay measures sulfate reduction; the text explicitly says it does not measure total carbon mineralization.",
            "claims": [{"text": "The radiotracer assay measures sulfate reduction, not total carbon mineralization.",
                        "evidence": [{"selection": "SEL-003"}]}],
            "uncertainties": ["This is about the assay scope only; no total carbon mineralization rate is reported."]}
    (work / "ans3.json").write_text(json.dumps(ans3, ensure_ascii=False), encoding="utf-8")
    qa3 = parse(run([str(scripts / "reader_cli.py"), "record-qa", "--work", str(work), "--selection", "SEL-003", "--question-id", "Q-003", "--answer-file", str(work / "ans3.json")]))["qa"]
    check("QA-003 recorded from UI-saved question", qa3["qa_id"] == "QA-003" and qa3["question_id"] == "Q-003" and qa3["status"] == "answered" and len(qa3["claims"]) == 1)
    v = parse(run([str(scripts / "reader_cli.py"), "verify", "--work", str(work)]))
    check("verify ok after full loop", v["ok"] is True and v["selections"] == 3 and v["qas"] == 3 and v["annotations"] == 2 and v["open_questions"] == 0, v)
    st = json.loads(run([str(scripts / "reader_cli.py"), "status", "--work", str(work), "--json"]))
    check("status summary", st["selections"] == 3 and st["qas"] == 3 and st["qa_status"]["answered"] == 2 and st["qa_status"]["insufficient_evidence"] == 1 and st["annotations"] == 2 and st["questions_open"] == 0, st)

    # finalize
    out_dir = work / "_out"
    r = run([str(scripts / "finalize.py"), "--work", str(work), "--input", str(inp), "--out", str(out_dir), "--strict"])
    fj = parse(r)
    check("finalize strict ok (answered)", fj.get("ok") is True and fj.get("status") == "answered" and fj.get("run_status") == "ok", fj)
    expected = ["reading_record.md", "reading_record.json", "evidence_map.json", "annotations.json", "qa.json",
                "doc_index.json", "preserved_facts.json", "change_log.json", "uncertainties.json",
                "deliverable_manifest.json", "result.json"]
    for fn in expected:
        check(f"output exists: {fn}", (out_dir / fn).exists() and (out_dir / fn).stat().st_size > 0)
    rec_md = (out_dir / "reading_record.md").read_text(encoding="utf-8")
    check("record md has loop, selection, QA, evidence, annotation", "## Reading loop" in rec_md and "SEL-001" in rec_md and "QA-003" in rec_md
          and "Oxygen penetrated 3.2 ± 0.4 mm" in rec_md and "printed 1" in rec_md and "ANN-002" in rec_md and "insufficient_evidence" in rec_md)
    rec = readerlib.read_json(out_dir / "reading_record.json")
    check("record json: 3 qas / 3 selections / 2 annotations / 5 claims", len(rec["qas"]) == 3 and len(rec["selections"]) == 3 and len(rec["annotations"]) == 2 and len(rec["claims"]) == 5, (len(rec["qas"]), len(rec["claims"])))
    check("record actions all true", all(rec["actions"][k] for k in ("open", "locate", "select", "ask", "answer", "annotate", "save", "review", "export")), rec["actions"])
    check("record integrity pass", rec["integrity"]["ok"] is True)
    evm = readerlib.read_json(out_dir / "evidence_map.json")
    check("evidence map: all claims verified", evm["all_claims_verified"] is True and len(evm["claims"]) == 5)
    check("evidence locations carry page/section/source", all(e["location"]["page"] in (1, 2) and e["location"]["source_id"] == "D1" for c in evm["claims"] for e in c["evidence"]))
    pres = readerlib.read_json(out_dir / "preserved_facts.json")
    check("preserved facts: source not modified", pres["source_text_modified"] is False and pres["all_claims_verified"] is True and len(pres["documents"]) == 1)
    result = readerlib.read_json(out_dir / "result.json")
    contract = readerlib.read_json(inp / "case.json")["output_contract"]
    check("result.json case_id", result["case_id"] == "SYN-READ-01")
    check("result.json covers every output_contract key", all(k in result for k in contract), [k for k in contract if k not in result])
    check("result.json status answered / run_status ok", result["status"] == "answered" and result["run_status"] == "ok")
    check("result.claims: 5 claims each with kind/evidence/source/location", len(result["claims"]) == 5 and all(
        c.get("kind") in ("qa_answer", "annotation") and c.get("evidence") and c.get("source_id") == "D1" and c.get("location") and c.get("verified") for c in result["claims"]))
    check("result.result has primary answer and actions", result["result"]["primary_answer"] is not None and result["result"]["primary_answer"]["qa_id"] == "QA-003"
          and result["result"]["actions"]["export"] is True and len(result["result"]["qas"]) == 3)
    check("result.uncertainties lists QA limits", any(u.get("type") == "qa_uncertainty" for u in result["uncertainties"]))
    check("qa.json / annotations.json exported", len(readerlib.read_json(out_dir / "qa.json")["qas"]) == 3 and len(readerlib.read_json(out_dir / "annotations.json")["annotations"]) == 2)
    check("doc_index blocks match", len(readerlib.read_json(out_dir / "doc_index.json")["documents"][0]["blocks"]) == len(doc["blocks"]))

    before = {p.name: sha(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
    run([str(scripts / "finalize.py"), "--work", str(work), "--input", str(inp), "--out", str(out_dir), "--strict"])
    after = {p.name: sha(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
    check("finalize deterministic (same bytes)", before == after, [k for k in before if before.get(k) != after.get(k)])

    # scanned input → input_error
    sc_in = work / "_scanned_in"
    sc_in.mkdir(parents=True)
    shutil.copy2(inp / "case.json", sc_in / "case.json")
    shutil.copy2(inp / "task.md", sc_in / "task.md")
    (sc_in / "paper.pdf").write_bytes(b"%PDF-1.4\n% synthetic empty/scanned-like pdf with no text layer\n%%EOF\n")
    sc_work = work / "_scanned"
    run([str(scripts / "read_case.py"), "--input", str(sc_in), "--work", str(sc_work)])
    sc_facts = readerlib.read_json(sc_work / "case_facts.json")
    check("scanned input flagged no text layer", sc_facts["documents"] and sc_facts["documents"][0]["no_text_layer"] is True and sc_facts["scanned_documents"] == ["D1"], sc_facts.get("documents"))
    sc_out = sc_work / "out"
    r = subprocess.run([sys.executable, str(scripts / "finalize.py"), "--work", str(sc_work), "--input", str(sc_in), "--out", str(sc_out), "--strict"],
                       capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    check("scanned input finalize exits 2 (input_error)", r.returncode == 2)
    sc_res = readerlib.read_json(sc_out / "result.json")
    check("scanned result honest input_error", sc_res and sc_res["status"] == "input_error" and sc_res["run_status"] == "partial"
          and any(u.get("type") == "no_text_layer" for u in sc_res["uncertainties"]))

    text_ext = {".md", ".json", ".py", ".txt", ".html", ".svg", ".csv", ".opml", ".mmd", ".yaml", ".yml", ".xml"}
    bad_files = [p.name for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() not in text_ext]
    check("outputs are text-only", not bad_files, bad_files)

    ex_out = SKILL / "examples" / "example_output"
    ex_out.mkdir(parents=True, exist_ok=True)
    for fn in expected:
        if (out_dir / fn).exists():
            shutil.copy2(out_dir / fn, ex_out / fn)
    print()
    if FAILS:
        print(f"RESULT: FAIL ({len(CHECKS) - len(FAILS)}/{len(CHECKS)} checks) failed={FAILS}")
        return 1
    print(f"RESULT: PASS ({len(CHECKS)}/{len(CHECKS)} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
