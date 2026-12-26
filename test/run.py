#!/usr/bin/env python3
"""Runs mod_n3_font.c preloaded into a process that loads a fake libew_gls.so RTLD_LOCAL, as the N3's UI does."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parent.parent
from dpf_read import sheet
CHILD = r'''
import ctypes, os, sys, time, hashlib
l = ctypes.CDLL(sys.argv[1], mode=0)          # RTLD_LOCAL
l.fake_init(); l.ui_load.restype = ctypes.c_void_p
def load(n):
    w, h, s = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
    p = l.ui_load(ctypes.byref(ctypes.c_char.in_dll(l, n)), ctypes.byref(w), ctypes.byref(h), ctypes.byref(s))
    return (s.value, ctypes.string_at(p, w.value * h.value * 4) if p else None)
for n in sys.argv[2].split(","):
    s, px = load(n); open(f"{sys.argv[3]}/{n}.raw", "wb").write(px or b""); print(n, "stock" if s else "ours", flush=True)
time.sleep(float(sys.argv[4]))
'''
ALL = ["MxDisplayPortBFHDFont", "MxDisplayPortBFAutoFont", "MxDisplayPortINAVHDFont", "MxDisplayPortINAVAutoFont"]
def cell(px, fw, cw, ch, idx):
    x, y = idx % 16 * cw, idx // 16 * ch
    return b"".join(px[((y+k)*fw+x)*4:((y+k)*fw+x+cw)*4] for k in range(ch))
with tempfile.TemporaryDirectory() as t:
    t = Path(t); d = t / "font"; out = t / "out"
    san = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"] if "--san" in sys.argv else []
    subprocess.check_call(["clang", "-shared", "-fPIC", "-fsemantic-interposition", "-O1", "-w", "-o", t/"libfake.so", R/"test/fake_ew.c"])
    subprocess.check_call(["gcc" if san else "clang", "-std=gnu11", "-shared", "-fPIC", "-g", "-O1", "-Wall", "-Wextra", "-Wno-unused-function", "-fvisibility=hidden", *san,
        f'-DFONT_DIR="{d}"', "-DGUARD_SECONDS=2", "-o", t/"font.so", R/"device/mod_n3_font.c", "-ldl", "-lpthread"])
    asan = subprocess.check_output(["gcc", "-print-file-name=libasan.so"], text=True).strip() if san else ""
    def run(names=ALL, wait=0, **env):
        out.mkdir(exist_ok=True)
        r = subprocess.run([sys.executable, "-c", CHILD, t/"libfake.so", ",".join(names), out, str(wait)], text=True, capture_output=True,
            env={**os.environ, "LD_PRELOAD": f"{asan}:{t/'font.so'}".strip(":"), "ASAN_OPTIONS": "detect_leaks=0", **env})
        assert r.returncode == 0, r.stderr
        if "-v" in sys.argv: print(r.stdout, (d/"font.log").read_text() if (d/"font.log").exists() else "no log")
        return dict(l.split() for l in r.stdout.splitlines())
    def fresh(text=None, icons=None):
        shutil.rmtree(d, ignore_errors=True); d.mkdir()
        for f, n in ((text, "text.dpf"), (icons, "icons.dpf")):
            if f: shutil.copy(R/"test/fonts"/f, d/n)
    stock, ours = {n: "stock" for n in ALL}, {n: "ours" for n in ALL}
    fresh(); assert run() == stock; print("ok  no files: DJI's")
    fresh("text-bold.dpf", "icons-betaflight.dpf"); assert run() == ours
    for n in ALL:
        (h, ic), px = sheet(R/"test/fonts/icons-betaflight.dpf", n), (out/f"{n}.raw").read_bytes()
        th, tx = sheet(R/"test/fonts/text-bold.dpf", ALL[1] if "Auto" in n else ALL[0])
        for c in range(16*h[6]):
            want = cell(tx, th[3], h[1], h[2], c-0x20) if 0x20 <= c <= 0x5F else cell(ic, h[3], h[1], h[2], c)
            assert cell(px, h[3], h[1], h[2], c) == want, (n, c)
    print("ok  text + symbols: every cell of all four sheets is the right one")
    fresh("text-vision.dpf"); assert run() == ours
    px = (out/f"{ALL[0]}.raw").read_bytes(); assert set(cell(px, 576, 36, 54, 0x90)[3::4]) == {77}; print("ok  text only: symbols stay DJI's")
    fresh("text-bold.dpf"); (d/"off").touch(); assert run() == stock; print("ok  off file")
    fresh("text-bold.dpf"); assert run(BADMAGIC="1") == stock; print("ok  unexpected firmware layout: DJI's")
    for k, cut in enumerate((0, 50, 3000, -1)):
        fresh("text-bold.dpf"); b = bytearray((d/"text.dpf").read_bytes())
        b = b[:cut] if cut >= 0 else b[:140] + bytes(x ^ 0x5A for x in b[140:4000]) + b[4000:]
        (d/"text.dpf").write_bytes(b); r = run([ALL[0]]); assert r[ALL[0]] == "stock", (cut, r)
    print("ok  damaged files: DJI's")
    fresh("text-bold.dpf"); assert [run([ALL[0]])[ALL[0]] for _ in range(3)] == ["ours", "ours", "stock"]; print("ok  two short starts, then DJI's")
    fresh("text-bold.dpf"); run([ALL[0]]); run([ALL[0]], wait=3); assert not (d/"attempts").exists(); assert run([ALL[0]])[ALL[0]] == "ours"; print("ok  a start that lives resets the guard")
    assert run(["SomeOtherBitmap"])["SomeOtherBitmap"] == "stock"; print("ok  other pictures pass through")
