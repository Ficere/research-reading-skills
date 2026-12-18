#!/usr/bin/env python3
"""reader_server.py — local reading-client MVP (stdlib http.server, no external assets).

Usage:
  python3 reader_server.py --work /app/work [--host 127.0.0.1] [--port 8765]

The single-page UI lets a reader open a document, click a paragraph (or select text inside
one) to create an anchored selection, see the selected quote with its page/section and
neighbouring context, save a question, and review saved Q&A / annotations / reading position.
AI answers are produced by the reading Agent (`reader_cli.py record-qa`) and stored in the
same state; the UI never fabricates an answer. All data stays in $W/reading/state.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import readerlib  # noqa: E402
from readerlib import OpError  # noqa: E402

LOCK = threading.RLock()
WORK = None


def summary(state):
    return {
        "case_id": state.get("case_id"),
        "documents": [{"doc_id": d["doc_id"], "title": d.get("title", ""), "pages": len(d.get("pages", [])),
                       "blocks": len(d.get("blocks", [])), "no_text_layer": d.get("no_text_layer", False)}
                      for d in state.get("documents", {}).values()],
        "selections": state.get("selections", []),
        "questions": state.get("questions", []),
        "qas": state.get("qas", []),
        "annotations": state.get("annotations", []),
        "positions": state.get("positions", {}),
        "events_tail": (state.get("events") or [])[-10:],
    }


def _doc_view(state, doc_id):
    doc = state.get("documents", {}).get(doc_id)
    if not doc:
        raise OpError("E_DOC_NOT_FOUND", f"Document {doc_id} not found.", {"available": list(state.get("documents", {}))})
    return {
        "doc_id": doc["doc_id"], "title": doc.get("title", ""), "source": doc.get("source", ""),
        "pages": doc.get("pages", []), "blocks": doc.get("blocks", []),
        "no_text_layer": doc.get("no_text_layer", False), "format": doc.get("format"),
    }


UI = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Anchored Paper Reader</title>
<style>
:root{--ink:#14213d;--muted:#5b6570;--line:#dbe2ea;--accent:#1d4ed8;--soft:#eef4ff;--ann:#fff8e1;--ok:#176c2d}
*{box-sizing:border-box} body{margin:0;background:#f4f6f9;color:var(--ink);font:15px/1.6 system-ui,-apple-system,"Segoe UI","Noto Sans CJK SC","PingFang SC",sans-serif}
header{display:flex;align-items:center;gap:12px;padding:12px 18px;background:#fff;border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
header h1{font-size:17px;margin:0;flex:0 0 auto} select,button,textarea,input{font:inherit} select{padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:#fff}
button{padding:6px 12px;border:1px solid var(--accent);background:var(--accent);color:#fff;border-radius:6px;cursor:pointer} button.ghost{background:#fff;color:var(--accent)} button:disabled{opacity:.5;cursor:default}
.layout{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(340px,1fr);gap:16px;max-width:1500px;margin:0 auto;padding:16px}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px 20px} .doc{max-height:calc(100vh - 130px);overflow:auto;line-height:1.75}
.doc h2{font-size:17px;margin:18px 0 8px} .doc h1{font-size:21px;margin:8px 0} .page-sep{border-top:2px dashed #cbd5e1;margin:22px 0 8px;padding-top:6px;font-size:11px;color:var(--muted);letter-spacing:.04em}
.block{padding:4px 8px;border-radius:6px;cursor:pointer} .block:hover{background:#f1f5fb} .block.selected{background:var(--soft);outline:2px solid #93c5fd} .block .loc{font-size:10px;color:#8a96a3;display:block}
.side{display:flex;flex-direction:column;gap:14px;max-height:calc(100vh - 100px);overflow:auto} .side h2{font-size:14px;margin:0 0 8px}
.quote{background:#f8fafc;border-left:3px solid var(--accent);padding:8px 10px;border-radius:0 6px 6px 0;font-size:13.5px;white-space:pre-wrap} .meta{font-size:11.5px;color:var(--muted);margin:4px 0}
textarea{width:100%;min-height:62px;border:1px solid var(--line);border-radius:6px;padding:8px} .row{display:flex;gap:8px;align-items:center;margin-top:8px}
.item{border-top:1px solid var(--line);padding:9px 0;font-size:13px} .item:first-child{border-top:0} .item .q{font-weight:600} .item .a{white-space:pre-wrap;margin:4px 0} .tag{display:inline-block;font-size:10.5px;background:#eef2f7;border-radius:999px;padding:1px 7px;margin-right:5px;color:#475569}
.claim{font-size:12px;margin:3px 0 3px 10px;color:#334155} .ev{font-size:11px;color:#5b6570;margin-left:18px} .open{color:#9a5b00} .answered{color:var(--ok)} .empty{color:var(--muted);font-size:13px}
.flag{font-size:12px;color:#9a5b00;background:var(--ann);border:1px solid #f0d58a;padding:8px 10px;border-radius:6px}
@media (max-width:1050px){.layout{grid-template-columns:1fr}.doc,.side{max-height:none}}
</style></head><body>
<header><h1>Anchored Paper Reader</h1><select id="docSel"></select><button class="ghost" onclick="refresh()">refresh</button><span id="docMeta" class="meta"></span></header>
<div class="layout">
  <section class="card doc" id="docBody"></section>
  <aside class="side">
    <section class="card"><h2>Selection</h2><div id="selBox" class="empty">Click a paragraph (or select text inside it) to anchor a question or annotation.</div>
      <div id="selActions" style="display:none"><div class="row"><textarea id="question" placeholder="Question about this passage…"></textarea></div>
      <div class="row"><button onclick="saveQuestion()">Save question</button><button class="ghost" onclick="saveAnnotation()">Save annotation</button></div>
      <div class="row"><input id="note" placeholder="Annotation note (optional)" style="flex:1;border:1px solid var(--line);border-radius:6px;padding:6px 8px"/></div></div>
    </section>
    <section class="card"><h2>Reading log</h2><div id="log" class="empty">No saved items yet.</div></section>
  </aside>
</div>
<script>
let CUR_DOC=null, CUR_SEL=null, STATE=null;
const $=id=>document.getElementById(id);
async function api(path, body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});const j=await r.json();if(!r.ok||j.ok===false){throw new Error(JSON.stringify(j.error||j));}return j;}
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
async function boot(){const s=await api('/api/state');STATE=s;const sel=$('docSel');sel.innerHTML='';for(const d of s.documents){const o=document.createElement('option');o.value=d.doc_id;o.textContent=d.doc_id+' · '+d.title.slice(0,70);sel.appendChild(o);}if(s.documents.length){sel.value=s.documents[0].doc_id;await loadDoc(sel.value);}renderLog();sel.onchange=()=>loadDoc(sel.value);}
async function loadDoc(id){const d=await api('/api/doc?doc='+encodeURIComponent(id));CUR_DOC=d;CUR_SEL=null;$('docMeta').textContent=d.format+' · '+d.pages.length+' pages · '+d.blocks.length+' blocks'+(d.no_text_layer?' · NO TEXT LAYER (OCR needed)':'');const box=$('docBody');box.innerHTML='';if(d.no_text_layer){box.innerHTML='<div class="flag">This document has no extractable text layer (scanned PDF?). Use OCR before asking questions; the reader will not invent text.</div>';return;}
let lastPage=-1;
for(const b of d.blocks){if(b.page!==lastPage){const sep=document.createElement('div');sep.className='page-sep';const pm=(d.pages||[]).find(p=>p.page===b.page)||{};sep.textContent='Physical page '+b.page+(pm.printed_label?' · printed '+pm.printed_label:'');box.appendChild(sep);lastPage=b.page;}
  const el=document.createElement(b.kind==='heading'?'h2':'div');el.className='block';el.dataset.block=b.block_id;const loc=document.createElement('span');loc.className='loc';loc.textContent=b.block_id+' · p.'+b.page+(b.printed_page?' / printed '+b.printed_page:'')+' · §'+(b.section||'—');el.appendChild(loc);const tx=document.createElement('span');tx.textContent=b.text;el.appendChild(tx);
  el.addEventListener('click',()=>selectBlock(b.block_id, el));box.appendChild(el);}
$('selBox').className='empty';$('selBox').textContent='Click a paragraph (or select text inside it) to anchor a question or annotation.';$('selActions').style.display='none';}
async function selectBlock(blockId, el, quote){document.querySelectorAll('.block.selected').forEach(x=>x.classList.remove('selected'));el.classList.add('selected');try{CUR_SEL=await api('/api/select',{doc_id:CUR_DOC.doc_id,block_id:blockId,quote:quote||undefined});renderSel();}catch(e){alert('Selection failed: '+e.message);}}
function renderSel(){if(!CUR_SEL)return;const s=CUR_SEL.selection;const c=CUR_SEL.context_blocks||[];let h='<div class="quote">'+esc(s.quote)+'</div><div class="meta">'+esc(s.selection_id)+' · '+esc(CUR_SEL.page_label||('p.'+s.page))+' · §'+esc(s.section||'—')+'</div>';h+='<details class="meta"><summary>Context ('+c.length+' blocks)</summary>';for(const b of c){h+='<div class="item"><span class="tag">'+esc(b.block_id)+'</span>'+esc(b.text)+'</div>';}h+='</details>';$('selBox').className='';$('selBox').innerHTML=h;$('selActions').style.display='block';}
async function saveQuestion(){if(!CUR_SEL)return;const q=$('question').value.trim();if(!q){alert('Write a question first.');return;}try{await api('/api/question',{selection_id:CUR_SEL.selection.selection_id,question:q});$('question').value='';await refresh();}catch(e){alert('Save failed: '+e.message);}}
async function saveAnnotation(){if(!CUR_SEL)return;const n=$('note').value.trim();if(!n){alert('Write a note first.');return;}try{await api('/api/annotate',{selection_id:CUR_SEL.selection.selection_id,note:n});$('note').value='';await refresh();}catch(e){alert('Save failed: '+e.message);}}
function renderLog(){const s=STATE;let h='';const qs=s.questions||[], qas=s.qas||[], anns=s.annotations||[];const qaBySel={};for(const qa of qas){(qaBySel[qa.selection_id]=qaBySel[qa.selection_id]||[]).push(qa);}
h+='<div class="meta">'+qs.length+' questions · '+qas.length+' answers · '+anns.length+' annotations · position: '+esc(JSON.stringify(s.positions||{}))+'</div>';
for(const q of qs){h+='<div class="item"><div class="q"><span class="tag '+(q.status==='open'?'open':'answered')+'">'+esc(q.question_id)+' '+esc(q.status)+'</span>'+esc(q.question)+'</div>';const qas2=qaBySel[q.selection_id]||[];for(const qa of qas2){h+='<div class="a">'+esc(qa.answer)+'</div>';h+='<div class="meta">'+esc(qa.qa_id)+' · '+esc(qa.status)+' · selection '+esc(qa.selection_id)+'</div>';for(const c of qa.claims||[]){h+='<div class="claim">• '+esc(c.text)+'</div>';for(const e of c.evidence||[]){h+='<div class="ev">↳ '+esc(e.block_ids.join(','))+' p.'+esc(e.page)+' — “'+esc(e.quote.slice(0,180))+'”</div>';}}}
if(q.status==='open'){h+='<div class="meta">Waiting for the reading Agent to record an evidence-backed answer (CLI record-qa --question-id '+esc(q.question_id)+').</div>';}h+='</div>';}
for(const a of anns){h+='<div class="item"><div class="q"><span class="tag">'+esc(a.annotation_id)+'</span>'+esc(a.note)+'</div><div class="ev">'+esc(a.block_ids.join(','))+' p.'+esc(a.page)+' — “'+esc(a.quote.slice(0,160))+'”</div></div>';}
$('log').className=h?'':'empty';$('log').innerHTML=h||'No saved items yet.';}
async function refresh(){STATE=await api('/api/state');renderLog();}
boot().catch(e=>{document.getElementById('docBody').innerHTML='<div class="flag">Failed to load: '+esc(e.message)+'</div>';});
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "AnchoredReader/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[reader] " + (fmt % args) + "\n")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                self._send(200, UI, "text/html; charset=utf-8")
                return
            with LOCK:
                state = readerlib.load_state(WORK)
                if path == "/api/state":
                    self._json(200, {"ok": True, **summary(state)})
                elif path == "/api/doc":
                    doc_id = (parse_qs(parsed.query).get("doc") or [""])[0]
                    self._json(200, {"ok": True, **_doc_view(state, doc_id)})
                elif path == "/api/health":
                    self._json(200, {"ok": True, "service": "anchored-reader", "docs": len(state.get("documents", {}))})
                else:
                    self._json(404, {"ok": False, "error": {"code": "E_NOT_FOUND", "message": path}})
        except OpError as e:
            self._json(400, {"ok": False, "error": {"code": e.code, "message": e.message, "detail": e.detail}})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"ok": False, "error": {"code": "E_SERVER", "message": str(e)}})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 2_000_000)) if length else b"{}"
            body = json.loads(raw.decode("utf-8") or "{}")
            parsed = urlparse(self.path)
            path = parsed.path
            with LOCK:
                state = readerlib.load_state(WORK)
                if path == "/api/select":
                    doc_id = str(body.get("doc_id", ""))
                    quote = body.get("quote")
                    block_id = body.get("block_id") or None
                    sel = readerlib.create_selection(state, doc_id, quote=quote, block_id=block_id)
                    ctx = readerlib.selection_context(state, sel["selection_id"])
                    readerlib.save_state(WORK, state)
                    self._json(200, {"ok": True, **ctx})
                elif path == "/api/question":
                    q = readerlib.add_question(state, str(body.get("selection_id", "")), str(body.get("question", "")))
                    readerlib.save_state(WORK, state)
                    self._json(200, {"ok": True, "question": q})
                elif path == "/api/annotate":
                    ann = readerlib.add_annotation(state, str(body.get("note", "")), selection_id=str(body.get("selection_id", "")))
                    readerlib.save_state(WORK, state)
                    self._json(200, {"ok": True, "annotation": ann})
                elif path == "/api/position":
                    pos = readerlib.set_position(state, str(body.get("doc_id", "")), page=body.get("page"))
                    readerlib.save_state(WORK, state)
                    self._json(200, {"ok": True, "position": pos})
                else:
                    self._json(404, {"ok": False, "error": {"code": "E_NOT_FOUND", "message": path}})
        except OpError as e:
            self._json(400, {"ok": False, "error": {"code": e.code, "message": e.message, "detail": e.detail}})
        except (ValueError, json.JSONDecodeError) as e:
            self._json(400, {"ok": False, "error": {"code": "E_BAD_JSON", "message": str(e)}})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"ok": False, "error": {"code": "E_SERVER", "message": str(e)}})


def main():
    global WORK
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    WORK = Path(a.work)
    readerlib.load_state(WORK)  # fail fast if no workspace
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    port = srv.server_address[1]
    print(f"READER_SERVER http://{a.host}:{port}  (work={WORK})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
