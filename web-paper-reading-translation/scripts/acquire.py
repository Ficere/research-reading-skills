#!/usr/bin/env python3
"""Acquire the source article(s): prefer provided HTML snapshots, otherwise fetch live.

Reads  <work>/sources.json, <work>/env_report.json
Writes <work>/sources/<id>.html, <work>/sources/<id>.capture.json, <work>/capture_meta.json

Rules:
  * a provided snapshot is read byte-for-byte, never modified (sha256 recorded);
  * live fetch only when no snapshot exists and snapshot_only is false;
  * browser route (Playwright) is tried first for live pages, then urllib fallback;
  * never bypass paywall/login/captcha; detect and record access hints honestly.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import html as _html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skilllib import append_op, read_json, read_text, sha256_bytes, utcnow, write_json  # noqa: E402

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/141.0.0.0 Safari/537.36 ArenaWebPaperReader/1.0")

PAYWALL_HINTS = [
    "subscribe to continue", "subscribe to read", "subscribe now to read", "purchase this article",
    "purchase access", "buy article", "buy this article", "buy access", "access options", "get access",
    "rent this article", "subscription required", "institutional access", "purchase pdf", "subscribe now",
    "订阅后阅读", "购买全文", "订阅后继续", "付费阅读", "开通会员",
]
LOGIN_HINTS = ["sign in to continue", "log in to continue", "login required", "please sign in", "sign in to read",
               "登录后继续", "请先登录", "登录以阅读"]
BLOCK_HINTS = ["captcha", "verify you are human", "are you a robot", "access denied", "403 forbidden",
               "too many requests", "checking your browser", "请完成验证", "访问被拒绝"]
EMPTY_HINTS = ["enable javascript", "javascript is required", "please enable js", "需要启用 javascript"]


def now_iso():
    return utcnow()


def decode_html(raw, content_type=""):
    charset = None
    m = re.search(r"charset=([\w\-]+)", content_type or "", re.I)
    if m:
        charset = m.group(1)
    if not charset:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", raw[:6000], re.I)
        if m:
            charset = m.group(1).decode("ascii", "ignore")
    for enc in [charset] if charset else []:
        try:
            return raw.decode(enc)
        except Exception:
            pass
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def detect_hints(text):
    low = (text or "").lower()
    hints = {"paywall": [], "login": [], "blocked": [], "empty": []}
    for m in PAYWALL_HINTS:
        if m in low:
            hints["paywall"].append(m)
    for m in LOGIN_HINTS:
        if m in low:
            hints["login"].append(m)
    for m in BLOCK_HINTS:
        if m in low:
            hints["blocked"].append(m)
    for m in EMPTY_HINTS:
        if m in low:
            hints["empty"].append(m)
    return {k: v for k, v in hints.items() if v}


def title_of(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.S | re.I)
    if m:
        return _html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:300]
    return ""


def fetch_urllib(url, timeout=30, max_bytes=8_000_000):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raw = raw[:max_bytes]
        status = getattr(resp, "status", 200)
        ctype = resp.headers.get("Content-Type", "")
        final_url = resp.geturl()
    return status, ctype, raw, final_url


def fetch_playwright(url, timeout_ms=45000, wait_ms=2500):
    from playwright.sync_api import sync_playwright  # type: ignore
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        ctx = browser.new_context(user_agent=UA, locale="en-US", viewport={"width": 1280, "height": 1800})
        page = ctx.new_page()
        resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 20000))
        except Exception:
            pass
        # nudge lazy content
        try:
            for _ in range(3):
                page.mouse.wheel(0, 1400)
                page.wait_for_timeout(400)
            page.wait_for_timeout(wait_ms)
        except Exception:
            pass
        html_text = page.content()
        final_url = page.url
        status = resp.status if resp is not None else 0
        browser.close()
    return status, html_text, final_url


def acquire_one(src, work, env, force=False, snapshot_only=False, import_path=None):
    sid = src.get("id") or "S1"
    sdir = work / "sources"
    sdir.mkdir(parents=True, exist_ok=True)
    html_path = sdir / (re.sub(r"[^A-Za-z0-9_.-]+", "_", sid) + ".html")
    cap_path = sdir / (re.sub(r"[^A-Za-z0-9_.-]+", "_", sid) + ".capture.json")
    if html_path.exists() and cap_path.exists() and not force and not import_path:
        cap = read_json(cap_path, {}) or {}
        if cap.get("html_sha256") and html_path.exists():
            print("  %s: already acquired (%s) -> %s" % (sid, cap.get("route"), html_path.name))
            return cap
    cap = {
        "source_id": sid, "requested_url": src.get("url"), "final_url": None, "route": None,
        "http_status": None, "fetched_at": None, "html_file": str(html_path), "html_sha256": None,
        "html_bytes": 0, "title": "", "access_hints": {}, "snapshot": None, "snapshot_unchanged": None,
        "errors": [], "notes": [], "browser": None,
    }
    html_text = None
    raw = None
    if import_path:
        try:
            raw = Path(import_path).read_bytes()
            cap["route"] = "runtime-tool-snapshot"
            cap["snapshot"] = str(import_path)
            cap["snapshot_unchanged"] = True
            cap["final_url"] = src.get("url") or ("file://" + str(import_path))
            cap["fetched_at"] = now_iso()
            cap["notes"].append("HTML imported from a runtime tool output (browser-automation / pdf-text-tool / manual save); bytes unchanged")
        except Exception as e:
            cap["errors"].append("import_html_failed: %s" % e)
            raw = None
    if raw is None and html_text is None and src.get("path"):
        p = Path(src["path"])
        try:
            raw = p.read_bytes()
            html_text = None
            cap["route"] = "snapshot-file"
            cap["snapshot"] = str(p)
            cap["snapshot_unchanged"] = True
            cap["final_url"] = src.get("url") or ("file://" + str(p))
            cap["fetched_at"] = now_iso()
            if p.suffix.lower() in (".mhtml", ".mht"):
                html_text = None
                cap["notes"].append("mhtml/mht snapshot; extractor will read quoted-printable content if possible")
        except Exception as e:
            cap["errors"].append("snapshot_read_failed: %s" % e)
    if raw is None and html_text is None and src.get("url") and not snapshot_only:
        url = src["url"]
        route = env.get("browser_route") or "none"
        if route in ("playwright", "chrome-binary") and env.get("python_modules", {}).get("playwright"):
            try:
                status, html_text, final_url = fetch_playwright(url)
                cap["route"] = "playwright-chromium"
                cap["http_status"] = status
                cap["final_url"] = final_url
                cap["browser"] = {"engine": "chromium", "headless": True, "user_agent": UA}
                cap["fetched_at"] = now_iso()
            except Exception as e:
                cap["errors"].append("playwright_failed: %s: %s" % (type(e).__name__, e))
        if html_text is None and cap["route"] is None:
            try:
                status, ctype, raw, final_url = fetch_urllib(url)
                cap["route"] = "urllib-http"
                cap["http_status"] = status
                cap["final_url"] = final_url
                cap["fetched_at"] = now_iso()
                html_text = decode_html(raw, ctype)
            except urllib.error.HTTPError as e:
                cap["route"] = "urllib-http"
                cap["http_status"] = e.code
                cap["errors"].append("http_error: %s %s" % (e.code, e.reason))
                try:
                    raw = e.read(200000)
                    html_text = decode_html(raw)
                except Exception:
                    raw = None
            except Exception as e:
                cap["route"] = cap["route"] or "urllib-http"
                cap["errors"].append("fetch_failed: %s: %s" % (type(e).__name__, e))
    elif raw is None and html_text is None:
        if src.get("url") and snapshot_only:
            cap["errors"].append("live_fetch_disabled_by_case (snapshot_only=true) and no snapshot path was provided")
        elif not src.get("url") and not src.get("path"):
            cap["errors"].append("no url or snapshot path for source")

    if raw is not None:
        # keep snapshot bytes unchanged
        html_path.write_bytes(raw)
        cap["html_bytes"] = len(raw)
        cap["html_sha256"] = sha256_bytes(raw)
        text_for_meta = decode_html(raw)
    elif html_text is not None:
        # normalise line endings only; keep the fetched DOM text as-is
        html_path.write_text(html_text, encoding="utf-8")
        data = html_text.encode("utf-8")
        cap["html_bytes"] = len(data)
        cap["html_sha256"] = sha256_bytes(data)
        cap["snapshot_unchanged"] = False
        text_for_meta = html_text
    else:
        text_for_meta = ""
        cap["html_sha256"] = None
    cap["title"] = title_of(text_for_meta)
    cap["access_hints"] = detect_hints(text_for_meta)
    if cap["errors"] and text_for_meta == "":
        cap["route"] = cap["route"] or "failed"
    write_json(cap_path, cap)
    print("  %s: route=%s status=%s bytes=%s hints=%s title=%s errors=%s" % (
        sid, cap.get("route"), cap.get("http_status"), cap.get("html_bytes"),
        json.dumps(cap.get("access_hints"), ensure_ascii=False),
        (cap.get("title") or "")[:60], cap.get("errors")))
    return cap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated source ids")
    ap.add_argument("--import-html", action="append", default=[], metavar="SID=PATH",
                    help="import HTML saved by a runtime tool (browser-automation etc.) as the source snapshot; "
                         "use SID=PATH or just PATH for the first source")
    args = ap.parse_args()
    work = Path(args.work)
    manifest = read_json(work / "input_manifest.json", {}) or {}
    sources = manifest.get("sources") or (read_json(work / "sources.json", {}) or {}).get("sources") or []
    env = read_json(work / "env_report.json", {}) or {}
    if not sources:
        print("ERROR: no sources found. Check /input/case.json (url/path/sources) or snapshot files under /input.")
        return 2
    imports = {}
    for spec in args.import_html:
        if "=" in spec:
            sid_i, path_i = spec.split("=", 1)
            imports[sid_i.strip()] = path_i.strip()
        elif sources:
            imports[str(sources[0].get("id") or "S1")] = spec
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    append_op(work, "acquire", "start", "%d source(s)" % len(sources), "ok",
              "snapshot_only=%s browser_route=%s" % (manifest.get("snapshot_only"), env.get("browser_route")))
    caps = []
    for src in sources:
        if only and src.get("id") not in only:
            continue
        cap = acquire_one(src, work, env, force=args.force, snapshot_only=bool(manifest.get("snapshot_only")),
                          import_path=imports.get(src.get("id") or "S1"))
        caps.append(cap)
        append_op(work, "acquire", "source", src.get("id") or "", "ok" if cap.get("html_sha256") else "error",
                  "route=%s status=%s bytes=%s hints=%s errors=%s" % (
                      cap.get("route"), cap.get("http_status"), cap.get("html_bytes"),
                      json.dumps(cap.get("access_hints"), ensure_ascii=False), cap.get("errors")))
    out = {"case_id": manifest.get("case_id"), "generated_at": now_iso(), "sources": caps}
    write_json(work / "capture_meta.json", out)
    print("CAPTURED:", len(caps), "| WROTE:", work / "capture_meta.json")
    failed = [c["source_id"] for c in caps if not c.get("html_sha256")]
    if failed:
        print("FAILED_SOURCES:", failed)
    return 0 if caps else 2


if __name__ == "__main__":
    sys.exit(main())
