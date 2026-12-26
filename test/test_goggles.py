#!/usr/bin/env python3
"""app/goggles.py against a folder that plays the goggles. No radio, screen or SELinux.
   test_goggles.py <OpenN3Display checkout>"""
import re, subprocess, sys, tempfile, types
from pathlib import Path
R = Path(__file__).resolve().parent.parent; O = Path(sys.argv[1])
sys.path[:0] = [str(R/"app"), str(R/"tools"), str(O/"src")]
import goggles as G, fonts as F
G.WAIT = 0
from openn3display import analog
analog.check_device_compatibility = lambda *a, **k: types.SimpleNamespace(ok=True, reason="")
G.n3font.check_lib = lambda p, others=(), say=print: [] if p.read_bytes() == b"lib" else ["bad layout"]
SRC = {n: (O/"device/analog-sdr"/n).read_text() for n in ("n3_menu_supervisor.sh", "n3_analog_launcher.sh")}
FONTS = R/"assets/fonts"; LIST = F.bundled(FONTS)
def files(f, sym): d = Path(tempfile.mkdtemp()); return F.write(f, 1, sym, FONTS, d)
A, B = files(LIST[0], F.OWN), files(LIST[20], F.DJI)
class Sim:
    def __init__(s, menu=True, lib=b"lib", scripts=SRC):
        s.t = Path(tempfile.mkdtemp()); s.ro, s.ui, s.idle, s.fail, s.vw = True, "menu", True, None, 0
        for p in ("vendor", "data/dji/analog", "system/lib64", "system/bin"): (s.t/p).mkdir(parents=True)
        for n, x in scripts.items(): (s.t/"data/dji/analog"/n).write_text(x); (s.t/"data/dji/analog"/n).chmod(0o755)
        if menu: (s.t/"vendor/mod_n3_menu.so").write_bytes(b"m")
        (s.t/"system/lib64/libew_gls.so").write_bytes(lib); (s.t/"system/bin/dji_glasses").write_bytes(b"main")
        s.g = G.Goggles(s, R/"device/mod_n3_font.so", s.t/"pc", lambda m: None); s.dev = s.g.dev = s
    dev = None
    def tr(s, c):
        for p in ("/vendor/", "/data/", "/system/lib64", "/system/bin/dji_glasses"): c = c.replace(p, f"{s.t}{p}")
        return c
    def un(s, x): return x.replace(str(s.t), "")
    def shell(s, c, timeout=0):
        r = subprocess.run(["bash", "-c", s.tr(c).replace("sleep 1", "sleep 0.02")], text=True, capture_output=True); r.stdout = s.un(r.stdout); return r
    def adb(s, op, a, b, timeout=0):
        if s.fail == "cable": return subprocess.CompletedProcess([], 1, "", "device offline")
        return subprocess.run(["cp", a, s.tr(b)] if op == "push" else ["cp", s.tr(a), b], text=True, capture_output=True)
    def run_in_dji_services(s, c, timeout=0):
        """As OpenDJI's helper: the length is one byte, the goggles run it twice, and the answer only means it arrived."""
        full = "foo;"+c; c = full[:len(full) & 255][4:]
        if s.fail == "deaf": return 0, ""
        m = re.fullmatch(r"/system/bin/sh (\S+)", c)
        if m:
            t = Path(s.tr(m[1])).read_text()
            if " /vendor/" in t.replace("grep -q /vendor", ""): assert not s.ro and s.ui is None, "wrote /vendor outside the window or under a running screen"; s.vw += 1
            if s.fail == "vendor": t = t.replace("cp ", "echo no space left; false ")
            (s.t/"maps").write_text({"font": s.tr("x /vendor/mod_n3_font.so\n")}.get(s.ui, "x libc.so\n") if s.fail != "hidden" else "")
            c = s.tr(t).replace("/proc/$(pidof dji_glasses)/maps", str(s.t/"maps"))
        [p.wait() for p in [subprocess.Popen(["bash", "-c", c], stderr=subprocess.DEVNULL) for _ in range(2)]]; return 0, ""
    def _ensure_adb(s): return True, ""
    def menu_preflight(s, remove=False): return (s.idle, "Stop Analog")
    def is_idle(s): return s.idle
    def _vendor_is_ro(s): return s.ro
    def _open_vendor_window(s): s.ro = False; return True, ""
    def _close_vendor_window(s): s.ro = True; return True
    def _stop_glasses_clean(s): s.ui = None
    def boot(s, script=analog.DEVICE_MENU_SUPERVISOR):
        """Run the script's real start line with a stand-in for dji_glasses."""
        ln = [x for x in Path(s.tr(script)).read_text().split("\n") if "/system/bin/dji_glasses" in x and "LD_PRELOAD" in x and not x.lstrip().startswith("#")]
        assert len(ln) == 1
        c = s.tr(ln[0].strip().rstrip("\\").split(" /system/bin")[0].replace("LD_PRELOAD=", "echo "))
        out = s.un(subprocess.check_output(["sh", "-c", c], text=True)).strip()
        s.ui = {"/vendor/mod_n3_menu.so": "menu", "/vendor/mod_n3_menu.so:/vendor/mod_n3_font.so": "font"}[out]
    def _start_single_menu_ui(s):
        assert s.ui is None
        if s.fail == "ui" and analog.DEVICE_MENU_SUPERVISOR == G.TRIAL_SCRIPT: raise RuntimeError("no screen")
        s.boot(analog.DEVICE_MENU_SUPERVISOR)
        if s.fail == "map" and s.ui == "font": s.ui = "menu"
    def restore_stock_ui(s): s.ui = "stock"; return True, ""
    def clean(s):
        return not (s.t/"data/dji/osdfont").exists() and [p.name for p in (s.t/"vendor").iterdir()] == ["mod_n3_menu.so"] and s.ro and s.ui == "menu" \
            and {p.name: p.read_text() for p in (s.t/"data/dji/analog").iterdir()} == SRC and all(p.stat().st_mode & 0o777 == 0o755 for p in (s.t/"data/dji/analog").iterdir())
def stops(fn, *a):
    try: fn(*a)
    except G.Stop as e: return str(e)
    raise AssertionError("did not stop")
s = Sim(); g = s.g
assert g.connect() == {"menu": True, "installed": False, "kept": False, "tripped": False, "font": ""}
assert g.put(A, LIST[0].name) is False and s.ui == "font" and g.status()["font"] == LIST[0].name and not g.status()["kept"]
assert {p.name: p.read_text() for p in (s.t/"data/dji/analog").iterdir()} == SRC; s.boot(); assert s.ui == "menu"; print("ok  put: runs with the font, a restart ends it")
late = ["Firmware version could not be confirmed"]*3; yes = analog.check_device_compatibility
analog.check_device_compatibility = lambda *a, **k: types.SimpleNamespace(ok=not late, reason=late.pop() if late else "")
assert g.connect() and not late; late = ["Unsupported firmware"]*3; assert "Unsupported" in stops(g.connect) and len(late) == 2
late = ["Firmware version could not be confirmed"]*99; assert "confirmed" in stops(g.connect) and len(late) == 99-G.STARTING-1
analog.check_device_compatibility = yes; print("ok  connect: waits for goggles that are still starting, not for the wrong ones")
g.put(A, "x"); g.keep(); assert g.status()["kept"]
for p in G.SCRIPTS: s.boot(p); assert s.ui == "font"; assert subprocess.run(["sh", "-n", s.tr(p)]).returncode == 0
print("ok  keep: both start scripts load it, and still parse")
n = s.vw; (s.t/"data/dji/osdfont/attempts").write_text("2"); assert g.status()["tripped"]
assert g.put(B, "Two") is True and s.vw == n and not (s.t/"data/dji/osdfont/icons.dpf").exists() and g.status() == {"menu": True, "installed": True, "kept": True, "tripped": False, "font": "Two"}
assert (s.t/"data/dji/osdfont/text.dpf").read_bytes() == B[0].read_bytes(); print("ok  changing the font copies the font only")
g.keep(); g.restore(); assert s.clean(); g.restore(); assert s.clean(); print("ok  restore: identical to before, also when repeated")
g.put(A, "x"); g.restore(); assert s.clean(); print("ok  restore without keep")
g.put(A, "x"); g.keep(); (s.t/"vendor/mod_n3_font.so").unlink(); [s.boot(p) for p in G.SCRIPTS]; assert s.ui == "menu"; print("ok  library missing: the screen still starts")
s2 = Sim(); s2.g.put(A, "x"); s2.g.keep()
for n, x in SRC.items(): (s2.t/"data/dji/analog"/n).write_text(x)          # OpenN3Display updated or repaired
assert not s2.g.status()["kept"]; assert s2.g.put(B, "y") is False; s2.g.keep(); assert s2.g.status()["kept"]; s2.g.restore(); assert s2.clean(); print("ok  after an OpenN3Display update: put it on again, restore")
s = Sim(); s.fail = "hidden"; s.g.put(A, "x"); assert s.ui == "font"; s.g.restore(); assert s.clean(); print("ok  the goggles hide what the screen loaded: put, restore")
for f in ("vendor", "ui", "map", "cable", "deaf"):
    s = Sim(); s.fail = f; m = stops(s.g.put, A, "x")
    if f in ("cable", "deaf"): s.fail = None; s.g.restore()
    assert s.clean(), (f, m); print(f"ok  failure at '{f}': {m.splitlines()[0]}")
for kw in ({"menu": False}, {"lib": b"other"}, {"scripts": {**SRC, "n3_analog_launcher.sh": "new"}}):
    s = Sim(**kw); before = sorted(str(p) for p in s.t.rglob("*") if "/pc" not in str(p)); m = stops(s.g.put, A, "x")
    assert sorted(str(p) for p in s.t.rglob("*") if "/pc" not in str(p)) == before and s.ui == "menu"; print("ok  refused, nothing changed:", m[:70])
s = Sim(); s.idle = False; stops(s.g.put, A, "x"); stops(s.g.restore); assert s.clean(); print("ok  refused while Analog runs")
