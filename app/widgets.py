"""The app's own controls: tkinter's look dated, so these are drawn with Pillow.
SPDX-License-Identifier: AGPL-3.0-or-later"""
import tkinter as tk
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

BG, PANEL, RAISED, HOVER, LINE = "#1a0d22", "#26142f", "#382044", "#4c2d5b", "#4a2c57"
FG, DIM, FAINT = "#fdf1f9", "#c3a5ce", "#8a6b96"
ACCENT, ACCENT_HI, ON_ACCENT, SELECTED = "#ff4fa0", "#ff7dba", "#2c0419", "#521c47"
GOOD, GOOD_BACK, WARN, PICKED = "#53e6c8", "#124a4b", "#ffdc5e", "#7046c9"


@lru_cache(maxsize=256)
def _rounded(w, h, r, fill, bg, line):
    k = 4
    img = Image.new("RGB", (w * k, h * k), bg)
    d = ImageDraw.Draw(img)
    if line:
        d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=line)
        d.rounded_rectangle((k, k, w * k - 1 - k, h * k - 1 - k), (r - 1) * k, fill=fill)
    else:
        d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=fill)
    return ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))


def rounded(w, h, r, fill, bg, line=None):
    return _rounded(max(4, int(w)), max(4, int(h)), int(r), fill, bg, line)


def forget_images():
    """Pictures belong to one window; a second one needs its own."""
    _rounded.cache_clear()


def round_corners(img, r, bg):
    """A picture with rounded corners on a plain background."""
    k = 3
    mask = Image.new("L", (img.width * k, img.height * k), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), r * k, fill=255)
    out = Image.new("RGB", img.size, bg)
    out.paste(img, mask=mask.resize(img.size, Image.LANCZOS))
    return out


def icon(size):
    """The app's icon: a pair of goggles with an A on the screen."""
    k = 256
    img = Image.new("RGBA", (k, k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, 247, 247), 58, fill=ACCENT)
    d.rounded_rectangle((36, 74, 219, 186), 34, fill=ON_ACCENT)
    d.polygon([(108, 187), (128, 164), (148, 187)], fill=ACCENT)
    d.line([(100, 158), (128, 92), (156, 158)], fill="white", width=17, joint="curve")
    d.line([(112, 138), (144, 138)], fill="white", width=14)
    return img.resize((size, size), Image.LANCZOS)


class Control(tk.Canvas):
    """A drawn control that takes the mouse, Tab, Space and Enter."""

    def __init__(self, parent, ui, w, h, bg):
        super().__init__(parent, width=w, height=h, bg=bg, highlightthickness=0, bd=0, takefocus=1)
        self.ui, self.back, self.enabled, self.hover = ui, bg, True, False
        for event in ("<Configure>", "<FocusIn>", "<FocusOut>"):
            self.bind(event, lambda _e: self.paint())

    def enable(self, yes):
        if yes != self.enabled:
            self.enabled = yes
            self.configure(takefocus=int(yes), cursor="hand2" if yes else "")
            self.paint()

    def paint(self):
        raise NotImplementedError

    def focused(self):
        return self.enabled and self.focus_displayof() == self


class Button(Control):
    LOOK = {"go": (ACCENT, ACCENT_HI, ON_ACCENT, None), "plain": (RAISED, HOVER, FG, None), "quiet": (None, RAISED, DIM, LINE)}

    def __init__(self, parent, ui, text, command, look="plain", bg=BG, width=0):
        self.text, self.command, self.look = text, command, look
        w = width or ui.bold.measure(text) + ui.px(36)
        super().__init__(parent, ui, w, ui.px(40), bg)
        self.configure(cursor="hand2")
        self.bind("<Enter>", lambda _e: self._over(True))
        self.bind("<Leave>", lambda _e: self._over(False))
        self.bind("<ButtonRelease-1>", lambda e: self.press() if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height() else None)
        self.bind("<space>", lambda _e: self.press())
        self.bind("<Return>", lambda _e: self.press())

    def _over(self, yes):
        self.hover = yes
        self.paint()

    def press(self):
        if self.enabled:
            self.command()

    def label(self, text):
        if text != self.text:
            self.text = text
            self.configure(width=self.ui.bold.measure(text) + self.ui.px(36))
            self.paint()

    def paint(self):
        w, h = self.winfo_width(), self.winfo_height()
        fill, over, ink, line = self.LOOK[self.look]
        fill = (over if self.hover else fill) or self.back
        if not self.enabled:
            fill, ink, line = PANEL if self.look != "quiet" else self.back, FAINT, LINE
        if self.focused():
            line = FG
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=rounded(w, h, self.ui.px(9), fill, self.back, line))
        self.create_text(w // 2, h // 2, text=self.text, fill=ink, font=self.ui.bold)


class Segments(Control):
    """One choice out of a few, side by side."""

    def __init__(self, parent, ui, command, bg=BG):
        self.values, self.value, self.command, self.spots = (), None, command, []
        super().__init__(parent, ui, 10, ui.px(34), bg)
        self.configure(cursor="hand2")
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<Left>", lambda _e: self._step(-1))
        self.bind("<Right>", lambda _e: self._step(1))

    def show(self, values, value):
        self.values, self.value = tuple(values), value
        self.spots, x = [], self.ui.px(3)
        for v in self.values:
            w = self.ui.font.measure(v) + self.ui.px(24)
            self.spots.append((v, x, w))
            x += w
        self.configure(width=x + self.ui.px(3))
        self.paint()

    def choose(self, value):
        if self.enabled and value != self.value:
            self.value = value
            self.paint()
            self.command(value)

    def _click(self, e):
        self.focus_set()
        for v, x, w in self.spots:
            if x <= e.x < x + w:
                self.choose(v)

    def _step(self, by):
        i = self.values.index(self.value) + by
        if 0 <= i < len(self.values):
            self.choose(self.values[i])

    def paint(self):
        w, h, p = self.winfo_width(), self.winfo_height(), self.ui.px(3)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=rounded(w, h, self.ui.px(9), PANEL, self.back, FG if self.focused() else LINE))
        for v, x, sw in self.spots:
            on = v == self.value
            if on:
                self.create_image(x, p, anchor="nw", image=rounded(sw, h - 2 * p, self.ui.px(7), PICKED if self.enabled else RAISED, PANEL))
            self.create_text(x + sw // 2, h // 2, text=v, font=self.ui.font, fill=(FG if on else DIM) if self.enabled else FAINT)


class Search(tk.Frame):
    def __init__(self, parent, ui, var, hint):
        super().__init__(parent, bg=BG, height=ui.px(40))
        self.ui, self.var = ui, var
        self.pack_propagate(False)
        self.back = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.back.place(relwidth=1, relheight=1)
        self.entry = tk.Entry(self, textvariable=var, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", bd=0,
                              highlightthickness=0, font=ui.font)
        self.entry.place(x=ui.px(38), rely=.5, anchor="w", relwidth=1, width=-ui.px(50))
        self.hint = tk.Label(self, text=hint, bg=PANEL, fg=FAINT, font=ui.font, cursor="xterm")
        self.hint.bind("<Button-1>", lambda _e: self.entry.focus_set())
        for w in (self.entry, self.back):
            for event in ("<FocusIn>", "<FocusOut>", "<Configure>"):
                w.bind(event, lambda _e: self.paint())
        self.back.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self.entry.bind("<Escape>", lambda _e: var.set(""))
        var.trace_add("write", lambda *_: self.paint())

    def paint(self):
        c, u = self.back, self.ui
        on = self.focus_displayof() == self.entry
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=rounded(c.winfo_width(), c.winfo_height(), u.px(9), PANEL, BG, ACCENT if on else LINE))
        x, y, r = u.px(19), u.px(19), u.px(5)
        c.create_oval(x - r, y - r, x + r, y + r, outline=DIM, width=u.px(2))
        c.create_line(x + r * .8, y + r * .8, x + r * 1.8, y + r * 1.8, fill=DIM, width=u.px(2), capstyle="round")
        if self.var.get():
            self.hint.place_forget()
        else:
            self.hint.place(x=u.px(39), rely=.5, anchor="w")


class FontList(tk.Frame):
    """The fonts, each drawn in itself. Only the rows in view exist, so hundreds are no trouble."""

    def __init__(self, parent, ui, picked, sample):
        super().__init__(parent, bg=PANEL)
        self.ui, self.picked, self.sample = ui, picked, sample
        self.rows, self.top, self.chosen, self.worn, self.over, self.pictures, self.empty = [], 0, None, None, None, {}, ""
        self.c = tk.Canvas(self, bg=PANEL, highlightthickness=0, bd=0, takefocus=1, width=ui.px(330))
        self.c.pack(fill="both", expand=True)
        self.grip = None
        c = self.c
        c.bind("<Configure>", self._resized)
        c.bind("<Button-1>", self._press)
        c.bind("<B1-Motion>", self._drag)
        c.bind("<ButtonRelease-1>", lambda _e: setattr(self, "grip", None))
        c.bind("<Motion>", lambda e: self._hover(self._at(e.y)))
        c.bind("<Leave>", lambda _e: self._hover(None))
        c.bind("<MouseWheel>", lambda e: self.scroll(-e.delta / 120 * ui.px(66)))
        c.bind("<Button-4>", lambda _e: self.scroll(-ui.px(66)))
        c.bind("<Button-5>", lambda _e: self.scroll(ui.px(66)))
        for key, by in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -6), ("<Next>", 6), ("<Home>", -10**6), ("<End>", 10**6)):
            c.bind(key, lambda _e, n=by: self._step(n))
        for event in ("<FocusIn>", "<FocusOut>"):
            c.bind(event, lambda _e: self.paint())

    def _resized(self, _e):
        if self.top:
            self.scroll(0)
        else:                                            # the window opens with the chosen font in view
            self.choose(self.chosen)

    def show(self, groups, headings, empty):
        """groups: [(title, [font, ...])]"""
        self.rows, y = [], self.ui.px(6)
        for title, fonts in groups:
            if headings and fonts:
                self.rows.append((y, self.ui.px(34), title, None))
                y += self.ui.px(34)
            for f in fonts:
                self.rows.append((y, self.ui.px(62), None, f))
                y += self.ui.px(62)
        self.total, self.empty = y + self.ui.px(6), empty
        self.scroll(0)

    @property
    def fonts(self):
        return [f for _y, _h, _t, f in self.rows if f]

    def choose(self, font, see=True):
        self.chosen = font
        if see:
            for y, h, _t, f in self.rows:
                if f == font:
                    view = max(self.c.winfo_height(), self.ui.px(110))
                    if y < self.top + self.ui.px(40):
                        self.top = y - self.ui.px(40)
                    elif y + h > self.top + view:
                        self.top = y + h - view + self.ui.px(6)
        self.scroll(0)

    def scroll(self, by):
        self.top = max(0, min(self.top + by, getattr(self, "total", 0) - self.c.winfo_height()))
        self.paint()

    def picture(self, font, img):
        self.pictures[font] = ImageTk.PhotoImage(img) if img else None
        self.paint()

    def paint(self):
        c, u = self.c, self.ui
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("all")
        if not self.rows:
            c.create_text(w // 2, u.px(60), text=self.empty, fill=DIM, font=u.font, width=w - u.px(60), justify="center")
            return
        for y, rh, title, f in self.rows:
            y -= self.top
            if y + rh < 0 or y > h:
                continue
            if title:
                c.create_text(u.px(16), y + rh - u.px(10), anchor="sw", text=title, fill=DIM, font=u.small_bold)
                continue
            on, bg = f == self.chosen, PANEL
            if on or f == self.over:
                bg = SELECTED if on else RAISED
                c.create_image(u.px(6), y + u.px(2), anchor="nw", image=rounded(w - u.px(22), rh - u.px(4), u.px(9), bg, PANEL,
                                                                             ACCENT if on else None))
            c.create_text(u.px(18), y + u.px(17), anchor="w", text=f.name, fill=FG if on else DIM, font=u.small)
            if f == self.worn:
                tw = u.small_bold.measure("On goggles") + u.px(14)
                c.create_image(w - u.px(26) - tw, y + u.px(8), anchor="nw", image=rounded(tw, u.px(19), u.px(9), GOOD_BACK, bg))
                c.create_text(w - u.px(26) - tw / 2, y + u.px(17), text="On goggles", fill=GOOD, font=u.small_bold)
            if f not in self.pictures:
                self.pictures[f] = None
                self.sample(f)
            if self.pictures[f]:
                c.create_image(u.px(18), y + u.px(41), anchor="w", image=self.pictures[f])
        if self.total > h:
            s, t = self._thumb()
            c.create_image(w - u.px(10), t, anchor="nw", image=rounded(u.px(6), s, u.px(3), HOVER if self.grip is None else DIM, PANEL))

    def _thumb(self):
        h = self.c.winfo_height()
        size = max(self.ui.px(36), int(h * h / self.total))
        return size, int((h - size) * self.top / (self.total - h))

    def _at(self, y):
        return next((f for ry, rh, _t, f in self.rows if ry <= y + self.top < ry + rh), None)

    def _hover(self, f):
        if f != self.over:
            self.over = f
            self.paint()

    def _press(self, e):
        self.c.focus_set()
        if self.rows and self.total > self.c.winfo_height() and e.x > self.c.winfo_width() - self.ui.px(16):
            size, top = self._thumb()
            self.grip = e.y - top if top <= e.y <= top + size else size / 2
            self._drag(e)
        elif self._at(e.y):
            self.picked(self._at(e.y))

    def _drag(self, e):
        if self.grip is not None:
            h, size = self.c.winfo_height(), self._thumb()[0]
            self.top = (e.y - self.grip) / (h - size) * (self.total - h)
            self.scroll(0)

    def _step(self, by):
        fonts = self.fonts
        if fonts:
            i = fonts.index(self.chosen) + by if self.chosen in fonts else 0
            self.picked(fonts[max(0, min(i, len(fonts) - 1))])
        return "break"


@lru_cache(maxsize=4)
def flight_picture(w, h):
    """Something to fly over: dusk, hills and a few race gates."""
    k = Image.linear_gradient("L").resize((w, h))
    horizon = int(h * .56)

    def fade(size, top, bottom):
        g = k.resize(size)
        return Image.merge("RGB", [g.point([int(a + (b - a) * v / 255) for v in range(256)]) for a, b in zip(top, bottom)])
    img = Image.new("RGB", (w, h))
    img.paste(fade((w, horizon), (44, 28, 92), (255, 128, 170)), (0, 0))
    img.paste(fade((w, h - horizon), (34, 78, 88), (14, 28, 44)), (0, horizon))
    glow = Image.new("L", (w // 4, h // 4), 0)
    x, y, r = int(w * .67 / 4), int(horizon / 4 * .93), h // 9
    ImageDraw.Draw(glow).ellipse((x - r, y - r, x + r, y + r), fill=105)
    ImageDraw.Draw(glow).ellipse((x - r // 3, y - r // 3, x + r // 3, y + r // 3), fill=215)
    glow = glow.filter(ImageFilter.GaussianBlur(h // 28)).resize((w, h), Image.BICUBIC)
    glow.paste(0, (0, horizon, w, h))
    img.paste((255, 226, 214), mask=glow)
    d = ImageDraw.Draw(img)
    for color, base, points in (
            ((126, 72, 138), .56, (.48, .43, .47, .39, .45, .42, .49, .45, .50, .44, .47)),
            ((66, 44, 100), .565, (.53, .50, .54, .51, .47, .53, .55, .52, .54, .50, .53))):
        top = [(w * i / (len(points) - 1), h * p) for i, p in enumerate(points)]
        d.polygon([(0, h * base), *top, (w, h * base)], fill=color)
    for i in range(1, 9):                                 # rows in the field, closer together further away
        yy = horizon + (h - horizon) * (i / 9) ** 2
        d.line((0, yy, w, yy), fill=(44, 104, 112), width=max(1, i // 3))
    for i in range(-8, 9):
        d.line((w / 2 + i * w * .035, horizon, w / 2 + i * w * .32, h), fill=(44, 104, 112), width=1)
    lights = Image.new("RGB", (w, h))
    ld = ImageDraw.Draw(lights)
    for cx, size, color in ((.40, .09, (83, 230, 200)), (.69, .24, (255, 79, 160))):
        s, floor = h * size, horizon + h * size * .42
        ld.rounded_rectangle((w * cx - s * .62, floor - s, w * cx + s * .62, floor), s * .16, outline=color, width=max(2, int(s * .07)))
    halo = lights.resize((w // 3, h // 3)).filter(ImageFilter.GaussianBlur(h // 70)).resize((w, h), Image.BICUBIC)
    return ImageChops.screen(ImageChops.screen(img, halo), lights)
