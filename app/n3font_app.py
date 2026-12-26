"""N3 Font: pick the Betaflight OSD font of a DJI Goggles N3.
SPDX-License-Identifier: AGPL-3.0-or-later"""
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, font as tkfont

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
if not hasattr(sys, "_MEIPASS"):
    sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "app"), os.environ.get("OPENN3DISPLAY_SRC", "")]

import fonts as F  # noqa: E402
import widgets as W  # noqa: E402
from PIL import ImageTk  # noqa: E402

ART = ROOT / "assets" / "fonts"
DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "N3Font"
MINE = DATA / "imported"
VERSION = "1.0"
OUTLINES = {"None": 0, "Thin": 1, "Normal": 2, "Thick": 3}
SCENES = {"Close-up": F.CLOSE_UP, "Full screen": F.FULL_SCREEN}
SHOW = {"All": None, "Betaflight": "Betaflight", "Free": "Free fonts", "This PC": "On this PC", "Imported": "Imported"}


def make_goggles(say):
    """The real goggles, through OpenN3Display's own code."""
    from goggles import Goggles
    from openn3display.analog import AnalogController
    from openn3display.config import load_settings
    cfg = load_settings(on_warn=say)
    bundled = ROOT / "bin"
    if (bundled / "adb.exe").exists() and not (cfg.adb_path and Path(cfg.adb_path).is_file()):
        # adb keeps running after the app closes, so it must not run from the app's temporary folder
        home = DATA / "bin"
        home.mkdir(parents=True, exist_ok=True)
        for f in bundled.iterdir():
            if not (home / f.name).exists() or (home / f.name).stat().st_size != f.stat().st_size:
                shutil.copyfile(f, home / f.name)
        cfg.adb_path = str(home / "adb.exe")
    return Goggles(AnalogController(cfg, on_log=lambda m: log(m)), ROOT / "device" / "mod_n3_font.so", DATA / "work", say)


def log(text):
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / "app.log"
    if f.exists() and f.stat().st_size > 1_000_000:
        f.unlink()
    with f.open("a", encoding="utf-8") as h:
        h.write(f"{text}\n")


class App(tk.Tk):
    def __init__(self, goggles_factory=make_goggles, pc_fonts=True, scale=None):
        if sys.platform == "win32":
            sharp_windows()
        super().__init__()
        self.withdraw()
        W.forget_images()
        self.scale = scale or max(1.0, self.winfo_fpixels("1i") / 96)
        face = "Segoe UI" if sys.platform == "win32" else "Inter"

        def font(size, weight="normal"):
            return tkfont.Font(self, family=face, size=-self.px(size), weight=weight)
        self.font, self.bold, self.small = font(14), font(14, "bold"), font(12)
        self.small_bold, self.big = font(11, "bold"), font(22, "bold")
        self.title("N3 Font")
        self.configure(bg=W.BG)
        w, h = (min(self.px(a), int(b * .94)) for a, b in ((1200, self.winfo_screenwidth()), (780, self.winfo_screenheight())))
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth() - w) // 2}+{max(0, (self.winfo_screenheight() - h) // 3)}")
        self.minsize(min(w, self.px(1080)), min(h, self.px(660)))
        self.badge = [ImageTk.PhotoImage(W.icon(n), master=self) for n in (64, 32, 16)]
        self.iconphoto(True, *self.badge)

        self.todo, self.busy, self.goggles, self.state_ = queue.Queue(), False, None, None
        self.chosen, self.drawn, self.good, self.asking = None, None, False, None
        self.factory, self.pc, self.shown = goggles_factory, [], 0
        self.wanted = queue.LifoQueue()
        self.saved = load_choices()
        self.outline = self.saved.get("outline") if self.saved.get("outline") in OUTLINES else "Normal"
        self.symbols, self.scene, self.group = self.saved.get("symbols", F.BETAFLIGHT), "Close-up", "All"
        self._build()
        self.reload()
        self.after(40, self._pump)
        self.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self._draw_samples, daemon=True).start()
        if pc_fonts:
            threading.Thread(target=lambda: self.todo.put(("pc", F.on_this_pc())), daemon=True).start()
        self.deiconify()
        if sys.platform == "win32":
            dark_title_bar(self)

    def px(self, n):
        """Sizes are written for a 96 dpi screen."""
        return round(n * self.scale)

    # ---- the window ------------------------------------------------------------------------

    def _label(self, parent, text="", color=W.FG, font=None, **k):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=font or self.font, bd=0, **k)

    def _build(self):
        px = self.px
        pad = px(24)
        top = tk.Frame(self, bg=W.BG)
        top.pack(fill="x", padx=pad, pady=(px(16), px(16)))
        self.logo = ImageTk.PhotoImage(W.icon(px(34)), master=self)
        tk.Label(top, image=self.logo, bg=W.BG, bd=0).pack(side="left", padx=(0, px(12)))
        self._label(top, "N3 Font", font=self.big).pack(side="left")
        self.b_connect = W.Button(top, self, "Connect goggles", self.connect, "go")
        self.b_connect.pack(side="right")
        self.conn = self._label(top, "Goggles not connected", W.DIM)
        self.conn.pack(side="right", padx=(px(8), px(18)))
        self.lamp = tk.Canvas(top, width=px(10), height=px(10), bg=W.BG, highlightthickness=0, bd=0)
        self.lamp.pack(side="right")
        self.lamp.create_oval(1, 1, px(10) - 1, px(10) - 1, outline="", tags="lamp")

        tk.Frame(self, bg=W.LINE, height=1).pack(side="bottom", fill="x", before=top)
        foot = tk.Frame(self, bg=W.PANEL)
        foot.pack(side="bottom", fill="x", before=top)
        self.track = tk.Canvas(foot, height=px(3), bg=W.PANEL, highlightthickness=0, bd=0)
        self.track.pack(fill="x")
        row = tk.Frame(foot, bg=W.PANEL)
        row.pack(fill="x", padx=pad, pady=(px(12), px(16)))
        self.b_put = W.Button(row, self, "Put on goggles", self.put, "go", W.PANEL)
        self.b_put.pack(side="right")
        self.b_restore = W.Button(row, self, "Restore DJI's font", self.restore, "quiet", W.PANEL)
        self.b_restore.pack(side="right", padx=px(12))
        self.status = self._label(row, "Turn the goggles on, plug them into this PC and press Connect goggles.", W.DIM,
                                  anchor="w", justify="left")
        self.status.pack(side="left", fill="x", expand=True)
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(100, e.width - px(8))))

        body = self.body = tk.Frame(self, bg=W.BG)
        body.pack(fill="both", expand=True, padx=pad, pady=(0, px(20)))
        left = tk.Frame(body, bg=W.BG)
        left.pack(side="left", fill="y", padx=(0, pad))
        self.query = tk.StringVar(self)
        W.Search(left, self, self.query, "Search fonts").pack(fill="x")
        self.query.trace_add("write", lambda *_: self.fill())
        self.s_group = W.Segments(left, self, self.pick_group)
        self.s_group.pack(anchor="w", pady=px(12))
        self.b_import = W.Button(left, self, "Import a font", self.import_font)
        self.b_import.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.list = W.FontList(left, self, self.pick, self.wanted.put)
        self.list.pack(fill="both", expand=True)

        right = self.right = tk.Frame(body, bg=W.BG)
        right.pack(side="left", fill="both", expand=True)
        head = tk.Frame(right, bg=W.BG)
        head.pack(fill="x", pady=(0, px(12)))
        self.title_ = self._label(head, font=self.big, anchor="w")
        self.title_.pack(side="left")
        self.s_scene = W.Segments(head, self, self.pick_scene)
        self.s_scene.pack(side="right")
        self.s_scene.show(SCENES, self.scene)

        self.note = self._label(right, color=W.DIM, font=self.small, anchor="w", justify="left")
        self.note.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.note.bind("<Configure>", lambda e: self.note.configure(wraplength=max(100, e.width - px(8))))
        opts = tk.Frame(right, bg=W.BG)
        opts.pack(side="bottom", fill="x", pady=(px(14), 0))
        self._label(opts, "Outline", W.DIM).pack(side="left", padx=(0, px(10)))
        self.s_outline = W.Segments(opts, self, self.pick_outline)
        self.s_outline.pack(side="left")
        self.s_symbols = W.Segments(opts, self, self.pick_symbols)
        self.s_symbols.pack(side="right")
        self._label(opts, "Symbols", W.DIM).pack(side="right", padx=(px(16), px(10)))
        self.canvas = tk.Canvas(right, bg=W.BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._resized)
        self.buttons()

    # ---- questions, inside the window ----------------------------------------------------------

    def ask(self, title, text, yes, no=None, then=lambda _yes: None):
        """Shows a card in place of the preview; `then(True or False)` runs once it is answered."""
        self.answer(False)
        px = self.px
        cover = tk.Frame(self.right, bg=W.BG)
        cover.place(relwidth=1, relheight=1)
        w = px(520)
        body = tk.Label(cover, text=text, wraplength=w - px(56), font=self.font)
        head = tk.Label(cover, text=title, wraplength=w - px(56), font=self.big)
        h = head.winfo_reqheight() + body.winfo_reqheight() + px(140)
        head.destroy()
        body.destroy()
        card = tk.Canvas(cover, width=w, height=h, bg=W.BG, highlightthickness=0, bd=0)
        card.place(relx=.5, rely=.44, anchor="center")
        card.create_image(0, 0, anchor="nw", image=W.rounded(w, h, px(16), W.PANEL, W.BG, W.LINE))
        t = card.create_text(px(28), px(26), anchor="nw", text=title, fill=W.FG, font=self.big, width=w - px(56))
        card.create_text(px(28), card.bbox(t)[3] + px(12), anchor="nw", text=text, fill=W.DIM, font=self.font, width=w - px(56))
        self.asking = (cover, then, no is not None)
        b = W.Button(card, self, yes, lambda: self.answer(True), "go", W.PANEL)
        card.create_window(w - px(28), h - px(26), anchor="se", window=b)
        if no:
            n = W.Button(card, self, no, lambda: self.answer(False), "plain", W.PANEL)
            card.create_window(w - px(40) - b.winfo_reqwidth(), h - px(26), anchor="se", window=n)
        self.question = title
        b.focus_set()
        cover.grab_set()

    def answer(self, yes):
        if self.asking:
            cover, then, _two = self.asking
            self.asking = None
            cover.grab_release()
            cover.destroy()
            then(yes)

    # ---- font list -----------------------------------------------------------------------------

    def reload(self, select=None):
        MINE.mkdir(parents=True, exist_ok=True)
        self.all = F.imported(MINE) + F.bundled(ART) + self.pc
        want = select or self.chosen
        if want not in self.all:
            want = next((f for f in self.all if [f.group, f.name] == self.saved.get("font")), None)
            want = want or next(f for f in self.all if f.group != "Imported")
        self.fill()
        self.pick(want)

    def fill(self):
        q, only = self.query.get().lower().strip(), SHOW[self.group]
        groups = {}
        for f in self.all:
            if q in f.name.lower() and only in (None, f.group):
                groups.setdefault(f.group, []).append(f)
        empty = ("No font has that name." if q else "Fonts you import show up here: .ttf, .otf, Betaflight .mcm or an HD font "
                 "picture (.png)." if self.group == "Imported" else "Nothing here.")
        self.list.show([(f"{g}  {len(fs)}", fs) for g, fs in groups.items()], only is None, empty)
        self.s_group.show(SHOW, self.group)

    def pick_group(self, name):
        self.group = name
        self.list.top = 0
        self.fill()

    def _draw_samples(self):
        while True:
            f = self.wanted.get()
            self.todo.put(("sample", f, F.sample(f, self.px(19), ART)))

    def pick(self, f):
        self.list.choose(f)
        if f == self.drawn:
            return
        before, self.chosen = self.chosen, f
        if self.symbols not in f.symbol_choices or (before and f.kind != "ttf" and before.kind == "ttf"):
            self.symbols = f.symbol_choices[0]
        self.draw()

    def pick_outline(self, v):
        self.outline = v
        self.draw()

    def pick_symbols(self, v):
        self.symbols = v
        self.draw()

    def pick_scene(self, v):
        self.scene = v
        self.s_scene.show(SCENES, v)
        self.draw()

    # ---- preview -------------------------------------------------------------------------------

    def _size(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return (w, h) if min(w, h) > 50 else None

    def _resized(self, _e):
        if self._size() != getattr(self, "fitted", None):
            if getattr(self, "later", None):
                self.after_cancel(self.later)
            self.later = self.after(80, self.draw)

    def draw(self):
        f, size = self.chosen, self._size()
        if f is None or size is None:
            return
        self.drawn, self.fitted = f, size
        self.title_["text"] = f.name if len(f.name) < 34 else f.name[:32] + "..."
        self.s_outline.enable(f.kind in ("ttf", "mcm"))
        self.s_outline.show(OUTLINES, self.outline)
        self.s_symbols.show(f.symbol_choices, self.symbols)
        self.shown += 1
        turn, outline, symbols, scene = self.shown, OUTLINES[self.outline], self.symbols, SCENES[self.scene]
        radius = self.px(14)

        def work():
            try:
                img = F.preview(F.full_sheet(f, F.HD, outline, symbols, ART), size, scene, W.flight_picture(*size))
                img, why = W.round_corners(img, radius, W.BG), None
            except Exception as e:                       # noqa: BLE001 - a font file can be broken in any way
                img, why = None, str(e) or type(e).__name__
            self.todo.put(("preview", turn, img, why))
        threading.Thread(target=work, daemon=True).start()

    def import_font(self):
        path = filedialog.askopenfilename(parent=self, title="Import a font", filetypes=[
            ("Fonts", "*.ttf *.otf *.mcm *.png"), ("Computer font", "*.ttf *.otf"),
            ("Betaflight font", "*.mcm"), ("HD font picture", "*.png")])
        if path:
            self.add(Path(path))

    def add(self, path):
        kind = F.KINDS.get(path.suffix.lower())
        try:
            if not kind:
                raise ValueError("Pick a .ttf, .otf, .mcm or .png file.")
            F.font_sheet(F.Font(path.stem, "Imported", kind, path), F.HD, 0, ART)
        except Exception as e:                           # noqa: BLE001
            self.ask("That font can't be used", f"{path.name}: {e}", "OK")
            return
        to = MINE / path.name
        if path.resolve() != to.resolve():
            shutil.copyfile(path, to)
        F.font_sheet.cache_clear()
        new = F.Font(to.stem, "Imported", kind, to)
        self.list.pictures.pop(new, None)
        self.drawn, self.group = None, "All"
        self.query.set("")
        self.reload(new)

    # ---- goggles -------------------------------------------------------------------------------

    def run(self, work, then):
        """`work` off the UI thread, then `then(result)` on it. One at a time."""
        self.busy = True
        self.buttons()
        self._slide(0)

        def go():
            try:
                if self.goggles is None:
                    self.goggles = self.factory(self.say)
                r = (then, work(self.goggles), None)
            except Exception as e:                       # noqa: BLE001 - shown to the user, details in the log
                log(traceback.format_exc())
                r = (then, None, str(e) or type(e).__name__)
            self.todo.put(("done", *r))
        threading.Thread(target=go, daemon=True).start()

    def _slide(self, step):
        """The moving line above the buttons while something runs."""
        self.track.delete("all")
        if self.busy and not self.asking:
            w = self.track.winfo_width()
            x = (step * w // 70) % int(w * 1.3) - w * .3
            self.track.create_rectangle(x, 0, x + w * .3, self.px(3), fill=W.ACCENT, outline="")
            self.after(25, self._slide, step + 1)

    def say(self, text):
        log(text)
        self.todo.put(("say", text))

    def tell(self, text, color=W.DIM):
        self.status.configure(text=text, fg=color)

    def connect(self):
        self.tell("Looking for the goggles...")
        self.run(lambda g: g.connect(), self.connected)

    def connected(self, st):
        self.state_ = st
        self.conn["text"] = "Connected: " + (st["font"] or "a font without a name" if st["installed"] else "DJI's own font")
        self.list.worn = next((f for f in self.all if st["installed"] and f.name == st["font"]), None)
        self.list.paint()
        if not st["menu"]:
            self.tell("These goggles need OpenN3Display with its Settings > Analog menu first.", W.WARN)
        elif st["tripped"]:
            self.tell("The goggles' screen failed twice with this font, so DJI's font is showing. Put a font on again or restore.", W.WARN)
        elif st["installed"] and not st["kept"]:
            self.tell("The font isn't set to stay after a restart. Press Put on goggles to set it again.", W.WARN)
        else:
            self.tell("Pick a font and press Put on goggles.")

    def put(self):
        f, outline, symbols = self.chosen, OUTLINES[self.outline], self.symbols

        def work(g):
            self.say("Preparing the font...")
            with tempfile.TemporaryDirectory() as t:
                return g.put(F.write(f, outline, symbols, ART, Path(t)), f.name)

        def go(yes):
            if yes:
                save_choices(f, self.outline, symbols)
                self.run(work, self.was_put)
        if self.state_["installed"] and self.state_["kept"]:
            go(True)
        else:
            self.ask(f"Put {f.name} on the goggles?", "Their screen restarts once. Leave the cable in and the goggles on until "
                     "this app says it's done. The battery needs at least 40%.", "Put it on", "Cancel", go)

    def was_put(self, swapped):
        if swapped:
            self.refresh("Done. Turn the drone off and on to see the new font.")
        else:
            self.ask("Do the goggles' menus work?", "Look into the goggles and open Settings > Analog. The menus keep DJI's own "
                     "font: yours only shows in the OSD of a DJI digital drone.\n\nIf the screen is black or something is wrong, "
                     "choose No and everything is put back.", "Yes, keep the font", "No, undo it", self.judged)

    def judged(self, works):
        if works:
            self.run(lambda g: g.keep(), lambda _r: self.refresh("Done. Turn on a DJI digital drone to see the font in its OSD."))
        else:
            self.run(lambda g: g.restore(), lambda _r: self.refresh("DJI's own font is back."))

    def restore(self):
        def go(yes):
            if yes:
                self.run(lambda g: g.restore(), lambda _r: self.refresh("DJI's own font is back."))
        self.ask("Put DJI's own font back?", "This removes everything the app added to the goggles. Your analog mod stays. The "
                 "goggles' screen restarts once, so leave the cable in.", "Restore", "Cancel", go)

    def refresh(self, text):
        self.run(lambda g: g.status(), lambda st: (self.connected(st), self.tell(text, W.GOOD)))

    def buttons(self):
        ready = self.state_ is not None
        self.b_connect.look = "plain" if ready else "go"
        self.b_connect.label("Check again" if ready else "Connect goggles")
        self.b_connect.enable(not self.busy)
        self.b_put.enable(bool(not self.busy and ready and self.state_["menu"] and self.chosen and self.good))
        self.b_restore.enable(ready and not self.busy)
        self.b_connect.paint()
        self.lamp.itemconfigure("lamp", fill=W.GOOD if ready else W.FAINT)

    def _pump(self):
        while True:
            try:
                what, *a = self.todo.get_nowait()
            except queue.Empty:
                break
            if what == "say":
                self.tell(a[0])
            elif what == "sample":
                self.list.picture(*a)
            elif what == "pc":
                self.pc = a[0]
                self.reload()
            elif what == "preview" and a[0] == self.shown:
                self.good = a[2] is None
                self.canvas.delete("all")
                if a[1]:
                    self.photo = ImageTk.PhotoImage(a[1])
                    self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
                self.note["text"] = (f"This font can't be used: {a[2]}" if a[2] else
                                     "The symbols will be DJI's own. The preview shows Betaflight's in their place."
                                     if self.symbols == F.DJI else
                                     "For the OSD of DJI digital drones. On analog drones the font is set in Betaflight.")
                self.buttons()
            elif what == "done":
                then, result, why = a
                self.busy = False
                if why is None:
                    then(result)
                else:
                    first = why.split("\n")[0]
                    self.tell(first if self.state_ else "Not connected. " + first, W.WARN)
                    self.ask("That didn't work", why, "OK")
                self.buttons()
        self.after(40, self._pump)

    def close(self):
        if self.busy:
            self.ask("Close while it's working?", "The app is still working on the goggles. Closing now can leave the job half done.",
                     "Keep it open", "Close anyway", lambda stay: None if stay else self.destroy())
        elif self.asking and self.asking[2]:
            self.bell()                                  # a question about the goggles needs its answer first
        else:
            self.destroy()


# ---- small things ------------------------------------------------------------------------------

def load_choices():
    try:
        d = json.loads((DATA / "choices.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_choices(font, outline, symbols):
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "choices.json").write_text(json.dumps({"font": [font.group, font.name], "outline": outline, "symbols": symbols}),
                                       encoding="utf-8")


def sharp_windows():
    """Without this Windows draws the window small and stretches it, which looks blurry on most laptops."""
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("N3Font")
    except (AttributeError, OSError):
        pass


def dark_title_bar(window):
    import ctypes
    try:
        window.update_idletasks()
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.windll.user32.GetParent(window.winfo_id()), 20, ctypes.byref(on), 4)
    except (AttributeError, OSError):
        pass


def selftest(out):
    """Everything that can be checked without goggles; for the packaged app."""
    import faulthandler
    crash = open(out + ".crash", "w", encoding="utf-8")
    faulthandler.enable(crash)
    lines = []
    try:
        for f in F.bundled(ART):
            F.full_sheet(f, F.HD, 2, f.symbol_choices[0], ART)
        lines.append(f"fonts {len(F.bundled(ART))} ok")
        with tempfile.TemporaryDirectory() as t:
            lines.append(f"write {[p.stat().st_size for p in F.write(F.bundled(ART)[0], 1, F.OWN, ART, Path(t))]}")
        g = make_goggles(lines.append)
        lines.append(f"library {g.so.stat().st_size} adb {g.dev.adb_exe}")
        from openn3display.paths import find_opendji_root
        root = Path(find_opendji_root(""))
        sys.path.insert(0, str(root / "tools" / "root"))
        import libusb_package
        import usb.core  # noqa: F401
        import vendor_push  # noqa: F401
        lines.append(f"usb {libusb_package.get_libusb1_backend() is not None}")
        lines.append(f"pc fonts {len(F.on_this_pc())}")
        a = App(pc_fonts=False)
        a.update()
        a.destroy()
        lines.append("window ok")
        lines.append("PASSED")
    except BaseException:                                # noqa: BLE001
        lines.append(traceback.format_exc())
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    faulthandler.disable()
    crash.close()
    Path(out + ".crash").unlink()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2])
    else:
        App().mainloop()
