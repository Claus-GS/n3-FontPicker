#!/usr/bin/env python3
"""The window, driven with stand-in goggles. Needs a display (xvfb-run) and OPENN3DISPLAY_SRC. Saves pictures to argv[1]."""
import os, subprocess, sys, tempfile, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent; OUT = Path(sys.argv[1]); os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
sys.path[:0] = [str(R/"app"), str(R/"tools")]
import n3font_app as A
class G:
    def __init__(s, say): s.say, s.f, s.kept, s.calls = say, "", False, []
    def status(s): return {"menu": True, "installed": bool(s.f), "kept": s.kept, "tripped": False, "font": s.f}
    def connect(s):
        if s.calls == ["fail"]: s.calls = []; raise RuntimeError("The app couldn't reach the goggles over USB")
        return s.status()
    def put(s, files, name): s.calls.append(("put", [f.name for f in files], name)); sw = s.kept; s.f = name; return sw
    def keep(s): s.kept = True
    def restore(s): s.f, s.kept = "", False; s.calls.append("restore")
g = G(None); g.calls = ["fail"]; asked = []; answer = [True]
class App(A.App):
    """Answers its questions itself: `answer`, or the next entry of `script`."""
    script = []
    def ask(s, title, text, yes, no=None, then=lambda _y: None):
        super().ask(title, text, yes, no, then); asked.append(f"{title}: {text}"); s.update()
        if s.hold: return
        s.answer(s.script.pop(0) if s.script else True)
    hold = False
a = App(lambda say: (setattr(g, "say", say), g)[1], pc_fonts=False, scale=float(os.environ.get("SCALE", 1)))
def settle(t=20):
    end = time.time() + t; time.sleep(.05)
    while time.time() < end:
        a.update(); time.sleep(.02)
        if not a.busy and a.todo.empty() and a.wanted.empty() and a.canvas.find_all(): break
    for _ in range(40): a.update(); time.sleep(.01)
    assert not a.busy
off = lambda b: not b.enabled
def snap(n): a.update(); subprocess.check_call(["import", "-window", str(a.winfo_id()), OUT/n])
def select(name): a.canvas.delete("all"); a.pick(next(f for f in a.all if f.name == name)); settle()
a.geometry("+0+0"); settle(); assert off(a.b_put) and off(a.b_restore); snap("1-start.png")
a.connect(); settle(); assert "USB" in asked[-1] and off(a.b_put); print("ok  no goggles: says so, nothing to press")
a.connect(); settle(); assert not off(a.b_put)
select("Orbitron"); a.hold = True; a.put(); a.update(); snap("2-ask.png"); a.hold = False; a.answer(True); settle()
assert g.calls[-1] == ("put", ["text.dpf", "icons.dpf"], "Orbitron") and g.kept and "Orbitron" in a.conn["text"] and a.list.worn.name == "Orbitron"; snap("3-done.png"); print("ok  first font: asked, put, kept")
a.pick_symbols(A.F.DJI); select("Teko"); n = len(asked); a.put(); settle(); assert g.calls[-1] == ("put", ["text.dpf"], "Teko") and len(asked) == n; print("ok  second font: no questions")
a.close(); a = App(lambda say: (setattr(g, "say", say), g)[1], pc_fonts=False, scale=float(os.environ.get("SCALE", 1))); a.geometry("+0+0"); settle()
assert a.chosen.name == "Teko" and a.symbols == A.F.DJI and a.outline == "Normal"; print("ok  the last choice is remembered"); a.connect(); settle()
a.restore(); settle(); assert g.calls[-1] == "restore" and not g.f and "DJI's own font" in a.conn["text"] and a.list.worn is None; print("ok  restore")
n = len(g.calls); a.script = [False]; a.put(); settle(); assert len(g.calls) == n; print("ok  cancel does nothing")
a.script = [True, False]; a.put(); settle(); assert g.calls[-1] == "restore" and not g.f; print("ok  menus don't work: restored")
bad = Path(tempfile.mkdtemp())/"broken.ttf"; bad.write_bytes(b"x" * 99); a.add(bad); assert "can't be used" in asked[-1]
png = bad.with_name("odd.png"); A.F.Image.new("RGBA", (10, 10)).save(png); a.add(png); assert "10x10" in asked[-1]; print("ok  broken imports are refused")
src = R/"assets/fonts/betaflight/large.mcm"; my = bad.with_name("My Font.mcm"); my.write_bytes(src.read_bytes()); a.add(my); settle(); assert a.chosen.name == "My Font" and a.chosen.group == "Imported" and a.symbols == A.F.OWN; print("ok  import")
a.query.set("mono"); settle(); assert a.list.fonts and all("mono" in f.name.lower() for f in a.list.fonts); snap("4-search.png"); a.query.set("zzz"); settle(); assert not a.list.fonts; a.query.set("")
a.pick_group("Imported"); assert [f.name for f in a.list.fonts] == ["My Font"]; a.pick_group("Free"); assert len(a.list.fonts) == 49; print("ok  search and groups")
f0 = a.chosen; a.list.choose(a.list.fonts[0]); a.list._step(1); settle(); assert a.chosen == a.list.fonts[1]; print("ok  arrow keys")
select("Audiowide"); a.pick_symbols(A.F.BETAFLIGHT); a.pick_scene("Full screen"); settle(); snap("5-full.png")
a.hold = True; a.was_put(False); a.close(); a.update(); assert a.winfo_exists() and a.asking; snap("6-works.png"); print("ok  can't close with the goggles' question open")
a.hold = False; a.answer(False); settle(); a.close()
