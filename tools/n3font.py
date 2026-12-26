#!/usr/bin/env python3
"""Make a Betaflight OSD font for the Goggles N3, and check the goggles' UI library fits mod_n3_font.so.

  n3font.py make --ttf MyFont.ttf [--outline 2] --out myfont        letters and digits; symbols from --icons
  n3font.py make --mcm betaflight.mcm [--outline 1] --out myfont    a Betaflight analog font, with its symbols
  n3font.py make --png font_hd.png --out myfont                     an HD font picture (msp-osd / Walksnail
                                                                    layout: 256 glyphs in a column, 24x36 or 36x54)
  n3font.py check-lib libew_gls.so dji_glasses libewrte_*.so         reads the files, changes nothing

`make` writes <out>/text.dpf, <out>/icons.dpf (mcm, png) and <out>/preview.png.
SPDX-License-Identifier: AGPL-3.0-or-later
"""
import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_dpf import BASELINE, CAPS, SHEETS, TEXT, TEXT_LO, Bf, lzw_decode, lzw_encode, place  # noqa: E402

BF = [n for n in SHEETS if "BF" in n]


class Mcm(Bf):
    """Betaflight's 12x18 art; with an outline, its black pixels are kept."""

    def __init__(self, path, outline):
        super().__init__(path)
        self.outline = outline

    def glyph(self, code):
        img = super().glyph(code)
        if img is None or not self.outline:
            return img
        from PIL import Image
        cw, ch, _ = self.cell
        levels = []
        for line in self.lines[code * self.LINES: code * self.LINES + self.BYTES]:
            v = int(line, 2)
            levels += [(v >> (6 - 2 * i)) & 3 for i in range(4)]
        out = Image.new("RGBA", (cw, ch))
        out.putdata([{2: (255, 255, 255, 255), 0: (0, 0, 0, 255)}.get(v, (0, 0, 0, 0)) for v in levels])
        return out


def sheet_from_mcm(src, name):
    from PIL import Image
    cw, ch, cols, rows = SHEETS[name]
    sheet = Image.new("RGBA", (cw * cols, ch * rows), (255, 255, 255, 0))
    for code in range(1, cols * rows):
        if code != 0x20:
            place(sheet, src.glyph(code), code, cw, ch, src, CAPS["BF"][ch])
    return sheet


def sheet_from_png(path, name):
    from PIL import Image
    img = Image.open(path).convert("RGBA")
    if img.height % 256 or (img.height // 256) not in (36, 54):
        raise SystemExit(f"{path}: {img.width}x{img.height}; need 256 glyphs of 24x36 or 36x54 in a column")
    gh = img.height // 256
    gw = gh * 2 // 3
    if img.width % gw:
        raise SystemExit(f"{path}: width {img.width} is not a multiple of {gw}")
    cw, ch, cols, rows = SHEETS[name]
    sheet = Image.new("RGBA", (cw * cols, ch * rows), (255, 255, 255, 0))
    for code in range(1, cols * rows):
        if code == 0x20:
            continue
        g = img.crop((0, code * gh, gw, (code + 1) * gh))
        if g.size != (cw, ch):                      # premultiplied while scaling: no dark fringes
            g = g.convert("RGBa").resize((cw, ch), Image.LANCZOS).convert("RGBA")
        sheet.paste(g, (code % 16 * cw, code // 16 * ch))
    return sheet


def sheet_from_ttf(path, name, outline):
    from PIL import Image, ImageDraw, ImageFont
    cw, ch, cols, rows = SHEETS[name]
    stroke = round(outline * cw / 36)
    chars = [chr(c) for c in sorted(TEXT) if c != 0x20]
    cap = CAPS["BF"][ch]
    px = cap * 2
    while px > 6:
        f = ImageFont.truetype(str(path), px)
        boxes = [f.getbbox(c, anchor="ls") for c in chars]
        if (-f.getbbox("H", anchor="ls")[1] <= cap and max(b[2] - b[0] for b in boxes) + 2 * stroke <= cw
                and max(b[3] for b in boxes) + stroke <= ch - BASELINE[ch] - 1):
            break
        px -= 1
    sheet = Image.new("RGBA", (cw * cols, ch * rows), (255, 255, 255, 0))
    for c, b in zip(chars, boxes):
        cell = Image.new("RGBA", (cw, ch), (0, 0, 0, 0) if stroke else (255, 255, 255, 0))
        x = (cw - (b[2] - b[0])) // 2 - b[0]
        ImageDraw.Draw(cell).text((x, BASELINE[ch] + 1), c, font=f, anchor="ls", fill=(255, 255, 255, 255),
                                  stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        sheet.paste(cell, (ord(c) % 16 * cw, ord(c) // 16 * ch))
    return sheet


def write_dpf(path, sheets):
    head, body = bytearray(b"DPF1" + struct.pack("<HH", 1, len(sheets))), bytearray()
    off = 8 + 64 * len(sheets)
    for name, img in sheets.items():
        cw, ch = SHEETS[name][:2]
        px = bytearray(img.tobytes())
        for i in range(0, len(px), 4):
            if not px[i + 3]:
                px[i:i + 3] = b"\xff\xff\xff"
        stream = lzw_encode(bytes(px))
        assert lzw_decode(stream, len(px)) == bytes(px), name
        head += struct.pack("<32sHHHHHHI16x", name.encode(), cw, ch, img.width, img.height, 16, img.height // ch, off)
        body += stream
        off += len(stream)
    path.write_bytes(bytes(head + body))


def make(a):
    from PIL import Image
    a.out.mkdir(parents=True, exist_ok=True)
    src = Mcm(a.mcm, a.outline) if a.mcm else None
    full = {n: sheet_from_mcm(src, n) if a.mcm else sheet_from_png(a.png, n) if a.png
            else sheet_from_ttf(a.ttf, n, a.outline) for n in BF}
    text = {n: s.crop((0, TEXT_LO // 16 * SHEETS[n][1], s.width, (TEXT_LO // 16 + 4) * SHEETS[n][1]))
            for n, s in full.items()}
    write_dpf(a.out / "text.dpf", text)
    if a.mcm or a.png:
        write_dpf(a.out / "icons.dpf", full)
    s = full[BF[0]]
    prev = Image.new("RGBA", s.size, (70, 95, 80, 255))
    prev.alpha_composite(s)
    prev.convert("RGB").save(a.out / "preview.png")


# ---- check-lib ------------------------------------------------------------------------

class Lib:
    """Just enough of an AArch64 ELF: segments, dynamic symbols, relocations (plain, RELR, Android packed)."""

    def __init__(self, data):
        self.d = data
        if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", data, 18)[0] != 183:
            raise SystemExit("not an AArch64 ELF file")
        phoff, = struct.unpack_from("<Q", data, 32)
        phsz, phn = struct.unpack_from("<HH", data, 54)
        ph = [struct.unpack_from("<IIQQQQQQ", data, phoff + i * phsz) for i in range(phn)]
        self.loads = [p for p in ph if p[0] == 1]
        self.interp = any(p[0] == 3 for p in ph)                         # a program, not a library
        dyn = next(p for p in ph if p[0] == 2)
        self.dyn, needed = {}, []
        for o in range(dyn[2], dyn[2] + dyn[5], 16):
            t, v = struct.unpack_from("<QQ", data, o)
            if not t:
                break
            self.dyn.setdefault(t, v)
            if t == 1:
                needed.append(v)
        self.symoff, self.stroff = self.off(self.dyn[6]), self.off(self.dyn[5])
        self.needed = [data[self.stroff + v:data.index(b"\0", self.stroff + v)].decode() for v in needed]
        shoff, = struct.unpack_from("<Q", data, 40)
        shsz, shn = struct.unpack_from("<HH", data, 58)
        sh = [struct.unpack_from("<IIQQQQ", data, shoff + i * shsz) for i in range(shn)]
        n = next(s[5] for s in sh if s[1] == 11) // 24                   # SHT_DYNSYM
        self.syms, self.index = {}, {}
        for i in range(n):
            name, info, _o, shndx, val, _size = struct.unpack_from("<IBBHQQ", data, self.symoff + i * 24)
            s = data[self.stroff + name:data.index(b"\0", self.stroff + name)]
            self.index[i] = s
            if shndx:
                self.syms[s] = (val, info >> 4)
        self.rel, self.symrefs = {}, {}
        for off, info, add in self._relocs():
            t, si = info & 0xffffffff, info >> 32
            if t == 1027:
                self.rel[off] = add
            elif si:
                nm = self.index.get(si)
                self.symrefs.setdefault(nm, []).append(t)
                if t == 257 and nm in self.syms:
                    self.rel[off] = self.syms[nm][0] + add

    def off(self, va):
        for p in self.loads:
            if p[3] <= va < p[3] + p[5]:
                return va - p[3] + p[2]
        raise ValueError(hex(va))

    def u32(self, va):
        return struct.unpack_from("<I", self.d, self.off(va))[0]

    def ptr(self, va):
        return self.rel.get(va) or struct.unpack_from("<Q", self.d, self.off(va))[0]

    def _relocs(self):
        g = self.dyn.get
        for tab, size in ((7, 8), (23, 2)):
            if g(tab):
                o = self.off(g(tab))
                yield from struct.iter_unpack("<QQq", self.d[o:o + g(size)])
        for tab, size in ((36, 35), (0x6fffe000, 0x6fffe001)):          # RELR
            if g(tab):
                o, base = self.off(g(tab)), 0
                for (e,) in struct.iter_unpack("<Q", self.d[o:o + g(size)]):
                    if not e & 1:
                        yield e, 1027, struct.unpack_from("<q", self.d, self.off(e))[0]
                        base = e + 8
                    else:
                        for i in range(63):
                            if e >> (i + 1) & 1:
                                a = base + 8 * i
                                yield a, 1027, struct.unpack_from("<q", self.d, self.off(a))[0]
                        base += 63 * 8
        if g(0x60000011):                                                # DT_ANDROID_RELA, "APS2"
            p = self.off(g(0x60000011))
            assert self.d[p:p + 4] == b"APS2"
            p += 4

            def leb():
                nonlocal p
                v = s = 0
                while True:
                    b = self.d[p]
                    p += 1
                    v |= (b & 127) << s
                    s += 7
                    if not b & 128:
                        return v - (1 << s) if b & 64 else v
            left, off, add = leb(), leb(), 0
            while left > 0:
                n, flags = leb(), leb()
                delta = leb() if flags & 2 else 0
                info = leb() if flags & 1 else 0
                if flags & 12 == 12:
                    add += leb()
                elif not flags & 8:
                    add = 0
                for _ in range(n):
                    off += delta if flags & 2 else leb()
                    if not flags & 1:
                        info = leb()
                    if flags & 8 and not flags & 4:
                        add += leb()
                    yield off, info, add if flags & 8 else 0
                left -= n


def check_lib(path, others=(), sheets=None, say=print):
    """The list of reasons why mod_n3_font.so does not fit this libew_gls.so; empty if it does.
    others: dji_glasses and the libraries that may hold EwLoadResource when libew_gls.so doesn't."""
    lib, bad = Lib(path.read_bytes()), []

    def want(ok, what):
        say(("ok   " if ok else "FAIL ") + what)
        if not ok:
            bad.append(what)
    dims = {n: (cw * 16, ch * rows) for n, (cw, ch, _c, rows) in SHEETS.items()}
    for n, (w, h) in dims.items():
        s = lib.syms.get(n.encode())
        if not s:
            want(False, f"{n} exported")
            continue
        b = lib.ptr(lib.ptr(s[0]) + 8)
        magic, fmt, fw, fh, _delay, frames = (lib.u32(b + 4 * i) for i in range(6))
        want((magic, fmt, fw, fh, frames, lib.u32(b + 64)) == (0x626D7064, 1, w, h, 1, 1),
             f"{n}: magic {magic:#x} format {fmt} {fw}x{fh} frames {frames} compressed {lib.u32(b + 64)}")
        try:
            o = lib.off(lib.ptr(b + 40) + lib.u32(lib.ptr(b + 32) + 16))
            px = lzw_decode(lib.d[o:o + (w * h * 4 + 3) // 4 * 4], w * h * 4)
            want(len(px) == w * h * 4, f"{n}: DJI's own sheet decodes ({len(px)} bytes)")
            if sheets:
                from PIL import Image
                sheets.mkdir(parents=True, exist_ok=True)
                Image.frombytes("RGBA", (w, h), px).save(sheets / f"{n}.png")
        except Exception as e:                                          # noqa: BLE001
            want(False, f"{n}: DJI's own sheet does not decode ({e})")
    want(any(t in (1025, 1026, 257) for t in lib.symrefs.get(b"EwLoadResource", [])),
         "the library calls EwLoadResource through its symbol table, so a preload can replace it")
    hook = lib.syms.get(b"EwLoadResource")
    if hook:
        direct = 0
        for p in lib.loads:
            if p[1] & 1:
                code = lib.d[p[2]:p[2] + p[5] // 4 * 4]
                for i, (op,) in enumerate(struct.iter_unpack("<I", code)):
                    if op >> 26 in (0x25, 0x05):
                        rel = (op & 0x3FFFFFF) - ((op & 0x2000000) << 1)
                        direct += p[3] + 4 * i + 4 * rel == hook[0]
        want(direct == 0, f"no direct calls that would skip the replacement ({direct} found)")
    has = {}
    for o in others:
        other = Lib(o.read_bytes())
        has[o.name] = b"EwLoadResource" in other.syms
        # the program's own symbols come before a preloaded library's
        if other.interp:
            want(not has[o.name], f"{o.name} has no EwLoadResource of its own that would win over ours")
    want(hook or any(v and n in lib.needed for n, v in has.items()),
         "EwLoadResource comes from " + ("this library" if hook else ", ".join(n for n, v in has.items() if v) or "a file not found"))
    want(16 not in lib.dyn and not lib.dyn.get(30, 0) & 2, "not linked -Bsymbolic")
    say("RESULT: fits" if not bad else f"RESULT: does not fit, {len(bad)} problem(s)")
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    g = m.add_mutually_exclusive_group(required=True)
    for k in ("--ttf", "--mcm", "--png"):
        g.add_argument(k, type=Path)
    m.add_argument("--outline", type=int, default=0, help="black outline: pixels for a TTF, 1 = keep it for an .mcm")
    m.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("check-lib")
    c.add_argument("lib", type=Path)
    c.add_argument("others", type=Path, nargs="*")
    c.add_argument("--sheets", type=Path, help="also save DJI's sheets there as PNG")
    a = ap.parse_args()
    return make(a) if a.cmd == "make" else bool(check_lib(a.lib, a.others, a.sheets))


if __name__ == "__main__":
    sys.exit(main())
