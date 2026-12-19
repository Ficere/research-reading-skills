#!/usr/bin/env python3
"""Small dependency-free PDF reader: text lines (with page/y/x), metadata and annotations.

It is a fallback for environments without pypdf/PyMuPDF. It handles:
  * classic indirect objects, object streams, FlateDecode streams
  * page tree traversal (nested /Pages)
  * simple fonts (WinAnsi/latin-1) and /ToUnicode CMaps (including Type0 2-byte codes)
  * text-showing operators Tj/TJ/'/" with approximate x/y layout
  * annotation dictionaries (Highlight/Underline/Squiggly/StrikeOut/Text/FreeText/Ink/...)

It is NOT a full PDF implementation: encrypted PDFs, custom encodings without ToUnicode,
weird content streams or image-only scans may yield low or no text. Callers must treat
`errors`/empty text as reasons for an OCR or runtime-tool fallback, never as "no content".
"""
from __future__ import annotations

import re
import zlib

WS = b"\x00\t\n\x0c\r "
DELIM = b"()<>[]{}/%"


class Name(str):
    pass


class Op(str):
    pass


class Ref:
    __slots__ = ("num", "gen")

    def __init__(self, num, gen=0):
        self.num = int(num)
        self.gen = int(gen)

    def __repr__(self):
        return "Ref(%d,%d)" % (self.num, self.gen)


def _skip_ws(b, i):
    n = len(b)
    while i < n:
        c = b[i]
        if c in WS:
            i += 1
        elif c == 0x25:  # % comment
            j = b.find(b"\n", i)
            i = n if j < 0 else j + 1
        else:
            break
    return i


def _read_word(b, i):
    n = len(b)
    j = i
    while j < n and b[j] not in WS and b[j] not in DELIM:
        j += 1
    return b[i:j], j


def _parse_literal_string(b, i):
    # b[i] == '('
    n = len(b)
    i += 1
    depth = 1
    out = bytearray()
    while i < n:
        c = b[i]
        if c == 0x5C:  # backslash
            i += 1
            if i >= n:
                break
            e = b[i]
            if e in b"nrtbf":
                out.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}[e])
                i += 1
            elif 48 <= e <= 55:
                j = i
                while j < n and j < i + 3 and 48 <= b[j] <= 55:
                    j += 1
                out.append(int(b[i:j], 8) & 0xFF)
                i = j
            elif e == 0x0D:  # line continuation
                i += 1
                if i < n and b[i] == 0x0A:
                    i += 1
            elif e == 0x0A:
                i += 1
            else:
                out.append(e)
                i += 1
        elif c == 0x28:
            depth += 1
            out.append(c)
            i += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                i += 1
                break
            out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return bytes(out), i


def _parse_hex_string(b, i):
    # b[i] == '<' and next != '<'
    j = b.find(b">", i + 1)
    if j < 0:
        j = len(b)
    hx = re.sub(rb"[^0-9A-Fa-f]", b"", b[i + 1:j])
    if len(hx) % 2:
        hx += b"0"
    try:
        raw = bytes.fromhex(hx.decode("ascii"))
    except Exception:
        raw = b""
    return raw, j + 1


def parse_obj(b, i, depth=0):
    """Parse one PDF object at b[i:]. Returns (value, next_index)."""
    if depth > 60:
        raise ValueError("nesting too deep")
    i = _skip_ws(b, i)
    n = len(b)
    if i >= n:
        return None, i
    c = b[i]
    if c == 0x2F:  # /Name
        w, j = _read_word(b, i + 1)
        name = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), w)
        return Name(name.decode("latin-1")), j
    if c == 0x28:
        raw, j = _parse_literal_string(b, i)
        return raw, j
    if c == 0x3C:
        if i + 1 < n and b[i + 1] == 0x3C:
            d = {}
            j = i + 2
            while True:
                j = _skip_ws(b, j)
                if j >= n:
                    break
                if b[j:j + 2] == b">>":
                    j += 2
                    break
                key, j = parse_obj(b, j, depth + 1)
                if not isinstance(key, Name):
                    # malformed: skip a token
                    if j <= i:
                        break
                    continue
                val, j = parse_obj(b, j, depth + 1)
                d[str(key)] = val
            return d, j
        raw, j = _parse_hex_string(b, i)
        return raw, j
    if c == 0x5B:  # [
        arr = []
        j = i + 1
        while True:
            j = _skip_ws(b, j)
            if j >= n:
                break
            if b[j] == 0x5D:
                j += 1
                break
            before = j
            val, j = parse_obj(b, j, depth + 1)
            if j == before:
                break
            arr.append(val)
        return arr, j
    if c in b"+-.0123456789":
        m = re.match(rb"[+-]?(?:\d+\.?\d*|\.\d+)", b[i:])
        if not m:
            return None, i + 1
        numtxt = m.group(0)
        j = i + len(numtxt)
        num = float(numtxt) if b"." in numtxt else int(numtxt)
        # lookahead for an indirect reference: "num gen R"
        k = _skip_ws(b, j)
        m2 = re.match(rb"(\d+)\s+R(?![A-Za-z0-9])", b[k:k + 24])
        if m2 and isinstance(num, int):
            return Ref(num, int(m2.group(1))), k + m2.end()
        return num, j
    if c in b"({})]>)":
        return None, i + 1
    w, j = _read_word(b, i)
    if w == b"true":
        return True, j
    if w == b"false":
        return False, j
    if w == b"null":
        return None, j
    return Op(w.decode("latin-1")), j


def _decode_stream(stream, dct):
    if stream is None:
        return b""
    filt = dct.get("Filter") if isinstance(dct, dict) else None
    if filt is None:
        return stream
    names = []
    if isinstance(filt, Name):
        names = [str(filt)]
    elif isinstance(filt, list):
        names = [str(x) for x in filt if isinstance(x, Name)]
    data = stream
    try:
        for f in names:
            if f in ("FlateDecode", "Fl"):
                try:
                    data = zlib.decompress(data)
                except Exception:
                    data = zlib.decompressobj().decompress(data)
            elif f in ("ASCIIHexDecode", "AHx"):
                hx = re.sub(rb"[^0-9A-Fa-f]", b"", data)
                if len(hx) % 2:
                    hx += b"0"
                data = bytes.fromhex(hx.decode("ascii"))
            else:
                # images/DCT/JPX/JBIG2/LZW cannot be decoded to text here
                if f in ("DCTDecode", "JPXDecode", "JBIG2Decode", "CCITTFaxDecode"):
                    return b""
    except Exception:
        return b""
    return data


def _parse_objects(data):
    objs = {}
    pos = 0
    pat = re.compile(rb"(?:^|[^0-9])(\d+)\s+(\d+)\s+obj\b")
    for m in pat.finditer(data):
        start = m.start(1)
        if start < pos:
            continue
        num, gen = int(m.group(1)), int(m.group(2))
        i = m.end()
        try:
            val, j = parse_obj(data, i)
        except Exception:
            continue
        stream = None
        k = _skip_ws(data, j)
        if data[k:k + 6] == b"stream":
            k += 6
            if data[k:k + 2] == b"\r\n":
                k += 2
            elif data[k:k + 1] in (b"\n", b"\r"):
                k += 1
            e = data.find(b"endstream", k)
            if e < 0:
                e = len(data)
            raw = data[k:e]
            if raw.endswith(b"\r\n"):
                raw = raw[:-2]
            elif raw.endswith(b"\n") or raw.endswith(b"\r"):
                raw = raw[:-1]
            stream = raw
            eo = data.find(b"endobj", e)
            nxt = eo + 6 if eo >= 0 else e + 9
        else:
            eo = data.find(b"endobj", j)
            nxt = eo + 6 if eo >= 0 else j
        objs[(num, gen)] = {"value": val, "stream": stream}
        pos = max(pos, nxt)
    return objs


def _expand_object_streams(objs):
    extra = {}
    for key, obj in list(objs.items()):
        val = obj["value"]
        if not (isinstance(val, dict) and str(val.get("Type", "")) == "ObjStm"):
            continue
        raw = _decode_stream(obj["stream"], val)
        n = val.get("N")
        first = val.get("First")
        if not isinstance(n, int) or not isinstance(first, int):
            continue
        header = raw[:first].split()
        pairs = []
        try:
            for i in range(0, min(len(header), 2 * n), 2):
                pairs.append((int(header[i]), int(header[i + 1])))
        except Exception:
            continue
        for num, off in pairs:
            try:
                v, _ = parse_obj(raw, first + off)
            except Exception:
                continue
            if (num, 0) not in objs and (num, 0) not in extra:
                extra[(num, 0)] = {"value": v, "stream": None}
    objs.update(extra)
    return objs


def _resolve(v, objs, depth=0):
    if depth > 20:
        return v
    if isinstance(v, Ref):
        o = objs.get((v.num, v.gen)) or objs.get((v.num, 0))
        return _resolve(o["value"], objs, depth + 1) if o else None
    return v


def _resolve_stream(v, objs):
    if isinstance(v, Ref):
        o = objs.get((v.num, v.gen)) or objs.get((v.num, 0))
        if not o:
            return b""
        return _decode_stream(o["stream"], o["value"])
    return b""


def _parse_cmap(raw):
    mapping = {}
    text = raw.decode("latin-1", "replace")
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            mapping[bytes.fromhex(src)] = _hex_to_text(dst)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        # ranges with arrays
        for m in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", block, re.S):
            lo, hi, arr = m.group(1), m.group(2), m.group(3)
            dsts = re.findall(r"<([0-9A-Fa-f]+)>", arr)
            try:
                a, b = int(lo, 16), int(hi, 16)
                width = len(lo) // 2
                for k, code in enumerate(range(a, min(b, a + len(dsts) - 1) + 1)):
                    mapping[code.to_bytes(width, "big")] = _hex_to_text(dsts[k])
            except Exception:
                continue
        for m in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            lo, hi, dst = m.group(1), m.group(2), m.group(3)
            try:
                a, b = int(lo, 16), int(hi, 16)
                width = len(lo) // 2
                dv = int(dst, 16)
                dw = len(dst) // 2
                for code in range(a, min(b, a + 512) + 1):
                    mapping[code.to_bytes(width, "big")] = dv.to_bytes(dw, "big").decode("utf-16-be", "replace")
            except Exception:
                continue
    return mapping


def _hex_to_text(hx):
    try:
        b = bytes.fromhex(hx)
        if len(b) % 2:
            b = b + b"\x00"
        return b.decode("utf-16-be", "replace")
    except Exception:
        return ""


def _decode_pdf_string(raw):
    if not raw:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", "replace")
    try:
        return raw.decode("cp1252")
    except Exception:
        return raw.decode("latin-1", "replace")


def _color_name(rgb):
    if not rgb:
        return ""
    try:
        r, g, b = [float(x) for x in rgb[:3]]
    except Exception:
        return ""
    table = {
        "yellow": (1, 1, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "red": (1, 0, 0),
        "magenta": (1, 0, 1), "cyan": (0, 1, 1), "orange": (1, 0.5, 0),
        "purple": (0.5, 0, 0.5), "gray": (0.5, 0.5, 0.5), "black": (0, 0, 0), "white": (1, 1, 1),
    }
    best, dist = "", 9e9
    for name, (R, G, B) in table.items():
        d = (r - R) ** 2 + (g - G) ** 2 + (b - B) ** 2
        if d < dist:
            best, dist = name, d
    return best


def _content_tokens(data):
    b = data
    i, n = 0, len(b)
    while i < n:
        i = _skip_ws(b, i)
        if i >= n:
            break
        c = b[i]
        if c in b"([<" or c == 0x2F:
            try:
                val, j = parse_obj(b, i)
                i = j
                yield val
                continue
            except Exception:
                i += 1
                continue
        if c in b"+-.0123456789":
            m = re.match(rb"[+-]?(?:\d+\.?\d*|\.\d+)", b[i:])
            if m:
                i += m.end()
                yield float(m.group(0)) if b"." in m.group(0) else int(m.group(0))
                continue
        w, j = _read_word(b, i)
        if j == i:
            i += 1
            continue
        i = j
        if w == b"BI":  # inline image: skip to EI
            e = b.find(b"EI", i)
            i = len(b) if e < 0 else e + 2
            continue
        yield Op(w.decode("latin-1"))


def _decode_text(raw, font):
    if not raw:
        return ""
    cmap = font.get("cmap") if font else None
    if cmap:
        # decide code width from mapping keys
        width = len(next(iter(cmap))) if cmap else 1
        out = []
        step = max(1, width)
        for k in range(0, len(raw) - step + 1, step):
            chunk = raw[k:k + step]
            if chunk in cmap:
                out.append(cmap[chunk])
            else:
                out.append("")
        return "".join(out)
    if font and font.get("two_byte"):
        try:
            return raw.decode("utf-16-be", "replace")
        except Exception:
            return ""
    try:
        return raw.decode("cp1252")
    except Exception:
        return raw.decode("latin-1", "replace")


def _font_table(page, objs):
    fonts = {}
    res = _resolve(page.get("Resources"), objs) or {}
    fdict = _resolve(res.get("Font"), objs) or {}
    if not isinstance(fdict, dict):
        return fonts
    for name, ref in fdict.items():
        fobj = objs.get((ref.num, ref.gen)) if isinstance(ref, Ref) else None
        fd = _resolve(ref, objs) or {}
        if not isinstance(fd, dict):
            continue
        info = {"cmap": None, "two_byte": False}
        if str(fd.get("Subtype", "")) == "Type0" or str(fd.get("Encoding", "")) in ("Identity-H", "Identity-V"):
            info["two_byte"] = True
        tu = fd.get("ToUnicode")
        if isinstance(tu, Ref):
            raw = _resolve_stream(tu, objs)
            if raw:
                try:
                    cm = _parse_cmap(raw)
                    if cm:
                        info["cmap"] = cm
                except Exception:
                    pass
        fonts[str(name)] = info
    return fonts


def _page_text(page, objs):
    fonts = _font_table(page, objs)
    contents = page.get("Contents")
    refs = contents if isinstance(contents, list) else [contents]
    data = b""
    for r in refs:
        data += _resolve_stream(r, objs) + b"\n"
    # stateful pass with an operand stack
    pieces = []
    stack = []
    x = y = 0.0
    leading = 0.0
    size = 12.0
    font = None
    for tok in _content_tokens(data):
        if isinstance(tok, Op):
            op = str(tok)
            if op == "BT":
                x = y = 0.0
                leading = 0.0
            elif op == "Tf":
                if len(stack) >= 2 and isinstance(stack[-2], Name):
                    font = fonts.get(str(stack[-2]))
                    try:
                        size = float(stack[-1])
                    except Exception:
                        pass
            elif op in ("Td", "TD"):
                if len(stack) >= 2:
                    try:
                        dx, dy = float(stack[-2]), float(stack[-1])
                        x += dx
                        y += dy
                        if op == "TD":
                            leading = -dy
                    except Exception:
                        pass
            elif op == "Tm":
                if len(stack) >= 6:
                    try:
                        x, y = float(stack[-2]), float(stack[-1])
                    except Exception:
                        pass
            elif op == "T*":
                y -= leading
            elif op in ("Tj", "TJ", "'", '"'):
                if op in ("'", '"'):
                    y -= leading
                raw = stack[-1] if stack else None
                chunks = []
                if op == "TJ" and isinstance(raw, list):
                    for it in raw:
                        if isinstance(it, (bytes, bytearray)):
                            chunks.append(_decode_text(bytes(it), font))
                        elif isinstance(it, (int, float)):
                            x += (-float(it) / 1000.0) * size
                elif isinstance(raw, (bytes, bytearray)):
                    chunks.append(_decode_text(bytes(raw), font))
                text = "".join(chunks)
                if text:
                    pieces.append({"text": text, "x": x, "y": y, "size": size or 12.0})
                    x += len(text) * (size or 12.0) * 0.5
            stack = []
        else:
            stack.append(tok)
    # group into lines
    pieces.sort(key=lambda p: (-round(p["y"], 1), p["x"]))
    lines = []
    for p in pieces:
        placed = False
        for ln in reversed(lines[-3:] if len(lines) > 3 else lines):
            if abs(ln["y"] - p["y"]) <= max(2.0, 0.4 * p["size"]):
                sep = ""
                gap = p["x"] - ln["x1"]
                if gap > p["size"] * 0.18:
                    sep = " "
                ln["text"] += sep + p["text"]
                ln["x1"] = max(ln["x1"], p["x"] + len(p["text"]) * p["size"] * 0.5)
                ln["x0"] = min(ln["x0"], p["x"])
                ln["y0"] = min(ln["y0"], p["y"] - p["size"] * 0.25)
                ln["y1"] = max(ln["y1"], p["y"] + p["size"] * 0.85)
                placed = True
                break
        if not placed:
            s = p["size"]
            lines.append({
                "text": p["text"], "x0": p["x"], "x1": p["x"] + len(p["text"]) * s * 0.5,
                "y": p["y"], "y0": p["y"] - s * 0.25, "y1": p["y"] + s * 0.85, "size": s,
            })
    lines.sort(key=lambda l: (-l["y"], l["x0"]))
    return [{"text": l["text"], "x0": round(l["x0"], 1), "x1": round(l["x1"], 1),
             "y0": round(l["y0"], 1), "y1": round(l["y1"], 1)} for l in lines if l["text"].strip()]


def _annot_quote(annot, lines):
    rect = annot.get("rect") or []
    quads = annot.get("quadpoints") or []
    pts = []
    if len(rect) >= 4:
        pts += [(rect[0], rect[1]), (rect[2], rect[3])]
    for i in range(0, len(quads) - 1, 2):
        pts.append((quads[i], quads[i + 1]))
    if not pts:
        return "", ""
    ax0 = min(p[0] for p in pts)
    ax1 = max(p[0] for p in pts)
    ay0 = min(p[1] for p in pts)
    ay1 = max(p[1] for p in pts)
    hits = []
    for ln in lines:
        overlap_y = min(ln["y1"], ay1) - max(ln["y0"], ay0)
        overlap_x = min(ln["x1"], ax1) - max(ln["x0"], ax0)
        if overlap_y > 2 and overlap_x > 2:
            hits.append(ln)
    if not hits:
        return "", "no_text_overlap"
    hits.sort(key=lambda l: (-l["y0"], l["x0"]))
    quote = " ".join(h["text"] for h in hits)
    # if the rect covers only part of a line, trim by approximate character widths
    if len(hits) == 1 and ax0 > hits[0]["x0"] + 4:
        h = hits[0]
        cw = max(1.0, (h["x1"] - h["x0"]) / max(1, len(h["text"])))
        a = max(0, int((ax0 - h["x0"]) / cw))
        b = min(len(h["text"]), int((ax1 - h["x0"]) / cw) + 1)
        if b > a:
            quote = h["text"][a:b]
            return quote, "partial_line_approx"
    return quote, "line"


def _annotation_dict(annot, objs, page_no, lines):
    sub = str(annot.get("Subtype", ""))
    typemap = {
        "Highlight": "highlight", "Underline": "underline", "Squiggly": "squiggle",
        "StrikeOut": "strikeout", "Text": "sticky_note", "FreeText": "marginal_note",
        "Ink": "ink", "Square": "region", "Circle": "region", "Polygon": "region",
        "Stamp": "stamp", "Caret": "caret",
    }
    if sub in ("Popup", "Link", "Widget", "PrinterMark", "TrapNet", "Watermark", "3D"):
        return None
    c = annot.get("C")
    rgb = []
    if isinstance(c, list):
        rgb = [float(x) for x in c if isinstance(x, (int, float))]
    elif isinstance(c, (int, float)):
        rgb = [float(c)] * 3
    elif isinstance(c, Name):
        rgb = [{"G": 0.5, "RGB": 0}.get(str(c), 0)]
    a = annot.get("A") or {}
    contents = annot.get("Contents")
    if isinstance(contents, (bytes, bytearray)):
        content_text = _decode_pdf_string(bytes(contents))
    elif isinstance(contents, str):
        content_text = contents
    else:
        content_text = ""
    rc = annot.get("RC")
    if isinstance(rc, (bytes, bytearray)):
        rc_text = _decode_pdf_string(bytes(rc))
        rc_text = re.sub(r"<[^>]+>", "", rc_text)
    else:
        rc_text = ""
    rect = annot.get("Rect")
    quads = annot.get("QuadPoints")
    annot_rect = list(rect) if isinstance(rect, list) else []
    annot_quads = [float(x) for x in quads] if isinstance(quads, list) else []
    quote, how = ("", "")
    if sub in ("Highlight", "Underline", "Squiggly", "StrikeOut"):
        quote, how = _annot_quote({"rect": annot_rect, "quadpoints": annot_quads}, lines)
    created = annot.get("M")
    return {
        "page": page_no,
        "subtype": sub,
        "type": typemap.get(sub, "other"),
        "color_rgb": rgb,
        "color": _color_name(rgb),
        "rect": annot_rect,
        "quadpoints": annot_quads,
        "contents": content_text or rc_text,
        "quote": quote,
        "quote_method": how,
        "author": _decode_pdf_string(annot.get("T")) if isinstance(annot.get("T"), (bytes, bytearray)) else str(annot.get("T") or ""),
        "created": _decode_pdf_string(created) if isinstance(created, (bytes, bytearray)) else str(created or ""),
        "subject": _decode_pdf_string(annot.get("Subj")) if isinstance(annot.get("Subj"), (bytes, bytearray)) else str(annot.get("Subj") or ""),
        "opacity": annot.get("CA"),
    }


def _meta_from_info(info):
    meta = {}
    if not isinstance(info, dict):
        return meta
    for k in ("Title", "Author", "Subject", "Keywords", "Creator", "Producer", "CreationDate", "ModDate"):
        v = info.get(k)
        if isinstance(v, (bytes, bytearray)):
            v = _decode_pdf_string(bytes(v))
        if isinstance(v, str) and v.strip():
            meta[k] = v.strip()
    return meta


def _meta_from_xmp(raw):
    meta = {}
    try:
        t = raw.decode("utf-8", "replace")
    except Exception:
        return meta
    for key, tag in (("Title", "dc:title"), ("Author", "dc:creator"), ("Subject", "dc:description"),
                     ("CreationDate", "xmp:CreateDate"), ("ModDate", "xmp:ModifyDate"),
                     ("Keywords", "pdf:Keywords")):
        m = re.search(r"<%s[^>]*>(.*?)</%s>" % (re.escape(tag), re.escape(tag)), t, re.S)
        if m:
            val = re.sub(r"<[^>]+>", " ", m.group(1))
            val = re.sub(r"\s+", " ", val).strip()
            if val:
                meta.setdefault(key, val)
    return meta


def extract_pdf(path):
    """Return {'pages': [...], 'annotations': [...], 'metadata': {...}, 'errors': [...]}."""
    result = {"pages": [], "annotations": [], "metadata": {}, "errors": [], "encrypted": False,
              "page_count": 0, "text_chars": 0}
    try:
        data = open(path, "rb").read()
    except Exception as e:
        result["errors"].append("read_failed: %s" % e)
        return result
    if b"%PDF" not in data[:1024]:
        result["errors"].append("not_pdf: missing %PDF header")
        return result
    try:
        objs = _parse_objects(data)
        objs = _expand_object_streams(objs)
    except Exception as e:
        result["errors"].append("parse_objects_failed: %s" % e)
        return result
    if not objs:
        result["errors"].append("no_indirect_objects")
        return result
    # encryption marker
    if re.search(rb"/Encrypt\s+\d+\s+\d+\s+R", data) or b"/Encrypted" in data:
        result["encrypted"] = True
    # catalog / page tree
    catalog = None
    for obj in objs.values():
        v = obj["value"]
        if isinstance(v, dict) and str(v.get("Type", "")) == "Catalog":
            catalog = v
            break
    pages = []
    if catalog and catalog.get("Pages") is not None:
        def walk(ref, depth=0):
            if depth > 40:
                return
            o = objs.get((ref.num, ref.gen)) if isinstance(ref, Ref) else None
            v = o["value"] if o else _resolve(ref, objs)
            if not isinstance(v, dict):
                return
            t = str(v.get("Type", ""))
            if t == "Page":
                pages.append((ref, v))
            elif t == "Pages" or "Kids" in v:
                for kid in v.get("Kids") or []:
                    walk(kid, depth + 1)
        walk(catalog.get("Pages"))
    if not pages:
        # fallback: any /Type /Page object in object order
        for (num, gen), o in sorted(objs.items()):
            v = o["value"]
            if isinstance(v, dict) and str(v.get("Type", "")) == "Page":
                pages.append((Ref(num, gen), v))
    result["page_count"] = len(pages)
    all_lines = []
    seen_annot_objs = set()
    for idx, (pref, page) in enumerate(pages, start=1):
        lines = []
        try:
            lines = _page_text(page, objs)
        except Exception as e:
            result["errors"].append("page_%d_text_failed: %s" % (idx, e))
        all_lines.append((idx, lines))
        # annotations referenced from the page
        annots = page.get("Annots")
        if isinstance(annots, list):
            for aref in annots:
                ao = objs.get((aref.num, aref.gen)) if isinstance(aref, Ref) else None
                av = _resolve(aref, objs)
                if not isinstance(av, dict):
                    continue
                if isinstance(aref, Ref):
                    seen_annot_objs.add((aref.num, aref.gen))
                try:
                    rec = _annotation_dict(av, objs, idx, lines)
                except Exception as e:
                    result["errors"].append("page_%d_annot_failed: %s" % (idx, e))
                    continue
                if rec:
                    result["annotations"].append(rec)
        result["pages"].append({"page": idx, "lines": lines, "text": "\n".join(l["text"] for l in lines)})
        result["text_chars"] += sum(len(l["text"]) for l in lines)
    # orphan annotations (no /Annots but /Type /Annot objects with /P)
    seen = {(a["page"], a["subtype"], tuple(a.get("rect") or []), a.get("contents")) for a in result["annotations"]}
    for (num, gen), o in sorted(objs.items()):
        v = o["value"]
        if not (isinstance(v, dict) and str(v.get("Type", "")) == "Annot"):
            continue
        if (num, gen) in seen_annot_objs:
            continue
        pno = 1
        try:
            pref = v.get("P")
            for i, (p, _) in enumerate(pages, start=1):
                if pref is not None and getattr(pref, "num", None) == p.num:
                    pno = i
                    break
        except Exception:
            pno = 1
        lines = all_lines[pno - 1][1] if 0 < pno <= len(all_lines) else []
        try:
            rec = _annotation_dict(v, objs, pno, lines)
        except Exception:
            continue
        if rec:
            key = (rec["page"], rec["subtype"], tuple(rec.get("rect") or []), rec.get("contents"))
            if key not in seen:
                result["annotations"].append(rec)
                seen.add(key)
    # metadata from /Info + XMP
    for obj in objs.values():
        v = obj["value"]
        if isinstance(v, dict):
            if v.get("Info") is not None:
                result["metadata"].update(_meta_from_info(_resolve(v["Info"], objs)))
            if str(v.get("Type", "")) == "Metadata" or (v.get("Subtype") == "XML" and obj.get("stream")):
                raw = _decode_stream(obj["stream"], v)
                if raw:
                    result["metadata"].update(_meta_from_xmp(raw))
    # fallback for trailer info: find "Info N G R" in raw bytes
    if not result["metadata"]:
        m = re.search(rb"/Info\s+(\d+)\s+(\d+)\s+R", data)
        if m:
            result["metadata"].update(_meta_from_info(_resolve(Ref(int(m.group(1)), int(m.group(2))), objs)))
    if result["encrypted"] and result["text_chars"] == 0:
        result["errors"].append("encrypted_no_text")
    return result


if __name__ == "__main__":
    import json
    import sys
    res = extract_pdf(sys.argv[1])
    res["pages"] = [{"page": p["page"], "text": p["text"][:400], "lines": len(p["lines"])} for p in res["pages"]]
    print(json.dumps(res, ensure_ascii=False, indent=1))
