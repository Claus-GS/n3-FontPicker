#!/usr/bin/env python3
"""Runs the real ARM code of DJI's libraries and of mod_n3_font.so on a PC, in an emulator (pip install unicorn):
   EwLoadResource -> new ResourcesBitmap -> EwLoadBitmap -> LZW, for all four OSD font sheets, with and without the font.
   emulate.py <folder with libew_gls.so and libewrte_gfx_soft.11.00.so> <text.dpf> [<icons.dpf>] [--out <png folder>]
No screen, radio, SELinux or Android linker: those need the goggles."""
import re, struct, sys, tempfile, time
from pathlib import Path
from unicorn import Uc, UcError, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_INVALID
from unicorn.arm64_const import *
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R/"tools"))
import n3font
from gen_dpf import SHEETS
from dpf_read import sheet as dpf_sheet
args = [Path(a) for a in sys.argv[1:]]; OUT = None
if Path("--out") in args: i = args.index(Path("--out")); OUT = args[i+1]; del args[i:i+2]
LIBS, TEXT, ICONS = args[0], args[1], (args[2:] or [None])[0]
FONT = Path(tempfile.mkdtemp())
(FONT/"text.dpf").write_bytes(TEXT.read_bytes()); ICONS and (FONT/"icons.dpf").write_bytes(ICONS.read_bytes())

u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
X = [UC_ARM64_REG_X0+i for i in range(29)]
STUB, HEAP, STACK, RET = 0x7000_0000, 0x8000_0000, 0x6000_0000, 0x7000_0000
u.mem_map(STUB, 0x10000); u.mem_map(HEAP, 0x2000_0000); u.mem_map(STACK, 0x100000); u.mem_map(0x5000_0000, 0x1000)
u.reg_write(UC_ARM64_REG_TPIDR_EL0, 0x5000_0100); u.reg_write(UC_ARM64_REG_CPACR_EL1, 3 << 20)
g = lambda i: u.reg_read(X[i])
def s32(v): v &= 0xffffffff; return v-(1 << 32) if v >> 31 else v
def cstr(p):
    b = b""
    while b"\0" not in b: b += bytes(u.mem_read(p+len(b), 16 if p % 4096 < 4080 else 1))
    return b[:b.index(b"\0")]
class So:
    """One loaded library."""
    def __init__(s, path, base):
        s.name, s.base, d = path.name, base, path.read_bytes(); s.lib = n3font.Lib(d)
        top = max(p[3]+p[6] for p in s.lib.loads); u.mem_map(base, (top+0xffff) & ~0xffff)
        for p in s.lib.loads: u.mem_write(base+p[3], d[p[2]:p[2]+p[5]])
    def sym(s, n): v = s.lib.syms.get(n); return s.base+v[0] if v else None
    def link(s):
        out = bytearray(8)
        for off, info, add in s.lib._relocs():
            t, i = info & 0xffffffff, info >> 32
            v = s.base+add if t == 1027 else (find(s.lib.index[i]) or 0)+add
            struct.pack_into("<Q", out, 0, v & (1 << 64)-1); u.mem_write(s.base+off, bytes(out))
font, gls, rte = [So(p, b) for p, b in ((R/"device/mod_n3_font.so", 0x1_0000_0000), (LIBS/"libew_gls.so", 0x2_0000_0000), (LIBS/"libewrte_gfx_soft.11.00.so", 0x3_0000_0000))]
stubs, missing = {}, set()
def find(n, after=None):
    """The Android linker's order: the preloaded library, then the others, then libc (the functions below)."""
    order = [font, gls, rte] if USE_FONT else [gls, rte]
    for l in order[1+order.index(after) if after else 0:]:
        if l.sym(n): return l.sym(n)
    if after: return None
    if n.startswith((b"Mx", b"Du", b"_ZT")): return 0
    return stubs.setdefault(n, STUB+16*(len(stubs)+1))
# ---- libc
heap, sizes, files = [HEAP+16], {}, {}
def malloc(n):
    p = heap[0]; heap[0] += (n+31) & ~15; sizes[p] = n; assert heap[0] < HEAP+0x2000_0000, "out of memory"; return p
def fmt(f, nxt):
    def one(m):
        c, v = m[2], nxt()
        if c == "s": return cstr(v).decode("latin1")
        return hex(v) if c in "xp" else str(v if m[1] else s32(v))
    return re.sub(r"%[-0-9.]*(ll|l|z)?([a-z])", one, f.decode())
def regs(first):
    i = [first-1]
    def nxt(): i[0] += 1; return g(i[0])
    return nxt
def valist(p):
    top, = struct.unpack("<Q", u.mem_read(p+8, 8)); offs, = struct.unpack("<i", u.mem_read(p+24, 4)); st, = struct.unpack("<Q", u.mem_read(p, 8)); o = [offs, st]
    def nxt():
        a = top+o[0] if o[0] < 0 else o[1]
        if o[0] < 0: o[0] += 8
        else: o[1] += 8
        return struct.unpack("<Q", u.mem_read(a, 8))[0]
    return nxt
def put(p, n, t): b = t.encode("latin1"); n and u.mem_write(p, b[:n-1]+b"\0"); return len(b)
def host(p):
    p = cstr(p).decode(); assert p.startswith("/data/dji/osdfont"), p; return FONT/p[18:]
def do_open(p, mode):
    try: files[k := 100+len(files)] = open(host(p), mode); return k
    except OSError: return -1
def fopen(p, m): m = cstr(m).decode().replace("e", "")+"b"; k = do_open(p, m); return 0 if k < 0 else k
def stat(p, st):
    try: s = host(p).stat()
    except OSError: return -1
    b = bytearray(128); struct.pack_into("<I", b, 16, s.st_mode); struct.pack_into("<Q", b, 8, s.st_ino); struct.pack_into("<Q", b, 48, s.st_size)
    struct.pack_into("<QQ", b, 88, s.st_mtime_ns//10**9, s.st_mtime_ns % 10**9); u.mem_write(st, bytes(b)); return 0
def fscanf(f, _): v = files[f].read(); m = re.match(rb"\s*(\d+)", v); m and u.mem_write(g(2), struct.pack("<i", int(m[1]))); return 1 if m else 0
def cp(d, s, n): n and u.mem_write(d, bytes(u.mem_read(s, n))); return d
def cmp(a, b): return (a > b)-(a < b)
def dlsym(h, n): return find(cstr(n), font) if s32(h) == -1 else (find(cstr(n)) if any(l.sym(cstr(n)) for l in (gls, rte)) else 0)
def dladdr(a, info):
    l = [x for x in (font, gls, rte) if x.base <= a < x.base+0x1_0000_0000]; l and u.mem_write(info, struct.pack("<QQQQ", 0, l[0].base, 0, 0)); return len(l)
def realloc(p, n): q = malloc(n); p and cp(q, p, min(n, sizes[p])); return q
def rd(f, p, n): b = files[f].read(n); b and u.mem_write(p, b); return len(b)
def zero(p, n): n and u.mem_write(p, bytes(n)); return p
def die(what): raise SystemExit(f"FAIL {what}")
LIBC = {b"malloc": lambda: malloc(g(0)), b"calloc": lambda: zero(malloc(g(0)*g(1)), g(0)*g(1)), b"realloc": lambda: realloc(g(0), g(1)), b"free": lambda: 0,
    b"memcpy": lambda: cp(g(0), g(1), g(2)), b"memmove": lambda: cp(g(0), g(1), g(2)), b"memset": lambda: (g(2) and u.mem_write(g(0), bytes([g(1) & 255])*g(2)), g(0))[1],
    b"memcmp": lambda: cmp(bytes(u.mem_read(g(0), g(2))), bytes(u.mem_read(g(1), g(2)))), b"strlen": lambda: len(cstr(g(0))), b"strcmp": lambda: cmp(cstr(g(0)), cstr(g(1))),
    b"strstr": lambda: (lambda k: g(0)+k if k >= 0 else 0)(cstr(g(0)).find(cstr(g(1)))),
    b"open": lambda: do_open(g(0), "ab" if g(1) & 3 else "rb"), b"read": lambda: rd(g(0), g(1), g(2)), b"write": lambda: files[g(0)].write(bytes(u.mem_read(g(1), g(2)))),
    b"close": lambda: files[g(0)].close() or 0, b"fclose": lambda: files[g(0)].close() or 0, b"fopen": lambda: fopen(g(0), g(1)), b"fflush": lambda: files[g(0)].flush() or 0, b"fileno": lambda: g(0), b"fsync": lambda: 0,
    b"fscanf": lambda: fscanf(g(0), g(1)), b"fprintf": lambda: files[g(0)].write(fmt(cstr(g(1)), regs(2)).encode()), b"snprintf": lambda: put(g(0), g(1), fmt(cstr(g(2)), regs(3))), b"vsnprintf": lambda: put(g(0), g(1), fmt(cstr(g(2)), valist(g(3)))),
    b"vprintf": lambda: print("      DJI's code says:", fmt(cstr(g(0)), valist(g(1))).strip()) or 0, b"putchar": lambda: 0, b"access": lambda: 0 if host(g(0)).exists() else -1, b"stat": lambda: stat(g(0), g(1)),
    b"time": lambda: int(time.time()), b"getpid": lambda: 1, b"pthread_create": lambda: 0, b"pthread_detach": lambda: 0, b"pthread_mutex_lock": lambda: 0, b"pthread_mutex_unlock": lambda: 0,
    b"dlsym": lambda: dlsym(g(0), g(1)), b"dladdr": lambda: dladdr(g(0), g(1)), b"__stack_chk_fail": lambda: die("stack smashed"), b"setjmp": lambda: 0}
def on_stub(uc, a, _n, _d):
    if a == RET: u.emu_stop(); return
    n = names[a]
    if n not in LIBC: missing.add(n); r = 0
    else: r = LIBC[n]()
    u.reg_write(X[0], (r or 0) & (1 << 64)-1); u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))
def bad(uc, acc, a, n, v, _d):
    pc = u.reg_read(UC_ARM64_REG_PC); l = [x for x in (font, gls, rte) if x.base <= pc < x.base+0x1_0000_0000]; print(f"FAIL memory access {a:#x} at {l[0].name if l else ''}+{pc-l[0].base if l else pc:#x}"); return False
u.hook_add(UC_HOOK_CODE, on_stub, begin=STUB, end=STUB+0xffff); u.hook_add(UC_HOOK_MEM_INVALID, bad)
def call(f, *a):
    for i in range(8): u.reg_write(X[i], a[i] if i < len(a) else 0)
    u.reg_write(UC_ARM64_REG_SP, STACK+0xf0000); u.reg_write(UC_ARM64_REG_LR, RET); u.emu_start(f, RET); return g(0)
q = lambda p: struct.unpack("<Q", u.mem_read(p, 8))[0]
def sheet(name):
    """What the screen gets for this sheet: through libew_gls.so's own import slot, as its widgets do."""
    load = q(slot); vmt = gls.sym(b"__vmt_ResourcesBitmap")
    obj = call(load, gls.sym(name.encode()), vmt); assert obj, "no object"
    bmp = q(obj+0x28); assert bmp, "EwLoadBitmap refused the sheet"
    res = q(bmp+0x20); w, h = struct.unpack("<ii", u.mem_read(res+8, 8))
    d = malloc(w*h*4); lock = malloc(64); u.mem_write(lock, struct.pack("<Qii", d, 4, w*4)+bytes(48)); r = call(rte.sym(b"EwBmpLoadFrame"), res, 0, lock); assert r & 0xffffffff, "DJI's decoder refused the sheet"
    return obj, load, (w, h), bytes(u.mem_read(d, w*h*4))
got = {}
for USE_FONT in (False, True):
    for l in (rte, gls, font): l.link()
    slot = gls.base+next(o for o, i, _a in gls.lib._relocs() if i & 0xffffffff in (1025, 1026) and gls.lib.index[i >> 32] == b"EwLoadResource")
    names = {v: k for k, v in stubs.items()}
    for n in SHEETS:
        obj, load, size, px = sheet(n); got[USE_FONT, n] = size, px
        assert (load == font.sym(b"EwLoadResource")) == USE_FONT
        assert sheet(n)[0] != 0
def loaded(px):
    """What EwBmpLoadFrame makes of straight RGBA: colours times alpha, red and blue swapped."""
    b = bytearray(px); mul = [bytes(c*(a+1) >> 8 for c in range(256)) for a in range(256)]
    for i in range(0, len(b), 4): m = mul[b[i+3]]; b[i], b[i+1], b[i+2] = m[b[i+2]], m[b[i+1]], m[b[i]]
    return bytes(b)
for n, (cw, ch, _c, rows) in SHEETS.items():
    (size, dji), (size2, ours) = got[False, n], got[True, n]; w, h = cw*16, ch*rows; assert size == size2 == (w, h), (n, size, size2)
    b = gls.lib.ptr(gls.lib.ptr(gls.lib.syms[n.encode()][0])+8); o = gls.lib.off(gls.lib.ptr(b+40)+gls.lib.u32(gls.lib.ptr(b+32)+16))
    assert dji == loaded(n3font.lzw_decode(gls.lib.d[o:o+w*h*4], w*h*4)), f"{n}: emulated DJI sheet differs from the file"
    cell = lambda px, c: b"".join(px[((c//16*ch+y)*w+c % 16*cw)*4:][:cw*4] for y in range(ch))
    diff = {c for c in range(16*rows) if cell(dji, c) != cell(ours, c)}
    th, tx = dpf_sheet(TEXT, "MxDisplayPortBF"+n.split("BF")[-1].split("INAV")[-1]); tx = loaded(tx); ih, ix = dpf_sheet(ICONS, n) if ICONS else (None, None); ix = loaded(ix) if ICONS else dji
    for c in range(16*rows): assert cell(ours, c) == (cell(tx, c-0x20) if 0x20 <= c < 0x60 else cell(ix, c)), f"{n}: cell {c:#x} is not the font's"
    assert diff and (ICONS or diff <= set(range(0x20, 0x60))), diff
    print(f"ok  {n}: DJI's code shows exactly our sheet, {len(diff)} of {16*rows} cells changed")
    if OUT:
        from PIL import Image
        OUT.mkdir(exist_ok=True); im = Image.new("RGBA", (w, h), (70, 95, 80, 255)); im.paste(Image.frombytes("RGB", (w, h), ours, "raw", "BGRX"), mask=Image.frombytes("RGBA", (w, h), ours).getchannel("A")); im.convert("RGB").save(OUT/f"{n}.png")
if missing: print("not provided:", sorted(missing))
print((FONT/"font.log").read_text() if (FONT/"font.log").exists() else "no log")
