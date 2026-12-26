"""The app's font list, and turning any entry into the OSD's character sheets.
SPDX-License-Identifier: AGPL-3.0-or-later"""
import os
import struct
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import n3font
from gen_dpf import BASELINE, CAPS, SHEETS, TEXT, TEXT_LO, lzw_decode

HD, AUTO = "MxDisplayPortBFHDFont", "MxDisplayPortBFAutoFont"
OWN, BETAFLIGHT, INAV, DJI = "Same as the font", "Betaflight", "INAV", "DJI's own"
MAX_SYMBOL = 0x24          # Betaflight sends "$" for its small "MAX" sign
KINDS = {".ttf": "ttf", ".otf": "ttf", ".mcm": "mcm", ".png": "png"}


@dataclass(frozen=True)
class Font:
    name: str
    group: str
    kind: str              # ttf, mcm, png, dpf
    path: Path

    @property
    def symbol_choices(self):
        return ([OWN] if self.kind != "ttf" else []) + [BETAFLIGHT, INAV, DJI]


def bundled(root):
    out = [Font(p.stem.replace("_", " ").title(), "Betaflight", "mcm", p) for p in sorted((root / "betaflight").glob("*.mcm"))]
    out.append(Font("INAV", "Betaflight", "dpf", root / "inav" / "text-inav.dpf"))
    free = []
    for p in (root / "free").glob("*.ttf"):
        free.append(Font(ImageFont.truetype(str(p), 10).getname()[0], "Free fonts", "ttf", p))
    return out + sorted(free, key=lambda f: f.name.lower())


def imported(folder):
    return [Font(p.stem, "Imported", KINDS[p.suffix.lower()], p)
            for p in sorted(folder.glob("*")) if p.suffix.lower() in KINDS]


def on_this_pc():
    dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"]
    seen = {}
    for d in dirs:
        for p in d.glob("*") if d.is_dir() else ():
            if p.suffix.lower() in (".ttf", ".otf"):
                try:
                    f = ImageFont.truetype(str(p), 24)
                    if f.getmask("A").getbbox() and bytes(f.getmask("A")) != bytes(f.getmask("B")):
                        fam, style = f.getname()
                        seen.setdefault(f"{fam} {style}".replace(" Regular", ""), p)
                except Exception:              # noqa: BLE001 - a font Windows has but Pillow can't read
                    pass
    return [Font(n, "On this PC", "ttf", p) for n, p in sorted(seen.items(), key=lambda x: x[0].lower())]


# ---- sheets ------------------------------------------------------------------------------

def _truetype(path, px):
    f = ImageFont.truetype(str(path), px)
    try:                                        # variable fonts: bold, everything else as designed
        axes = f.get_variation_axes()
        f.set_variation_by_axes([min(700, a["maximum"]) if a["name"] in (b"Weight", "Weight") else a["default"]
                                 for a in axes])
    except OSError:
        pass
    return f


def _ttf_sheet(path, fallback, name, outline):
    cw, ch, cols, rows = SHEETS[name]
    stroke = round(outline * cw / 36)
    cap, chars = CAPS["BF"][ch], [chr(c) for c in sorted(TEXT) if c not in (0x20, MAX_SYMBOL)]
    probe = _truetype(path, 40)
    none = bytes(probe.getmask("\uffff"))

    def missing(c):
        m = probe.getmask(c)
        return not m.getbbox() or (none and bytes(m) == none)
    lost = {c for c in chars if missing(c)}
    if len(lost) > 20:
        raise ValueError("This font has no normal letters and digits.")
    letters = [c for c in chars if c.isalnum() and c not in lost]

    def fit(file, sample):
        for px in range(cap * 2, 6, -1):
            f = _truetype(file, px)
            boxes = {c: f.getbbox(c, anchor="ls") for c in chars}
            widest = max(boxes[c][2] - boxes[c][0] for c in sample)
            if -f.getbbox("H", anchor="ls")[1] <= cap and widest + 2 * stroke <= cw:
                break
        return f, boxes
    main = fit(path, letters)
    spare = fit(fallback, chars) if lost else main
    sheet = Image.new("RGBA", (cw * cols, ch * rows), (255, 255, 255, 0))
    for c in chars:
        f, boxes = spare if c in lost else main
        cell = _draw(f, c, boxes[c], cw, ch, stroke)
        sheet.paste(cell, (ord(c) % 16 * cw, ord(c) // 16 * ch))
    return sheet


def _draw(f, c, b, cw, ch, stroke):
    """One character on the baseline; one too big for its cell (@, brackets) is shrunk to fit."""
    w, h = b[2] - b[0] + 2 * stroke, b[3] - b[1] + 2 * stroke
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0) if stroke else (255, 255, 255, 0))
    ImageDraw.Draw(img).text((stroke - b[0], stroke - b[1]), c, font=f, anchor="ls", fill=(255, 255, 255, 255),
                             stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    y = BASELINE[ch] + 1 + b[1] - stroke
    if w > cw or h > ch:
        k = min(cw / w, ch / h)
        img = img.convert("RGBa").resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS).convert("RGBA")
        y += (h - img.height) // 2
    cell = Image.new("RGBA", (cw, ch), (0, 0, 0, 0) if stroke else (255, 255, 255, 0))
    cell.paste(img, ((cw - img.width) // 2, min(max(0, y), ch - img.height)))
    return cell


def _dpf_sheet(path, name):
    d = path.read_bytes()
    n = struct.unpack_from("<H", d, 6)[0]
    heads = [(d[8 + 64 * i:40 + 64 * i].rstrip(b"\0").decode(), *struct.unpack_from("<HHHHHHI", d, 40 + 64 * i))
             for i in range(n)]
    for i, h in enumerate(heads):
        if h[0] == name:
            end = heads[i + 1][7] if i + 1 < n else len(d)
            return Image.frombytes("RGBA", (h[3], h[4]), lzw_decode(d[h[7]:end], h[3] * h[4] * 4))
    raise ValueError(name)


@lru_cache(maxsize=24)
def font_sheet(font, name, outline, root):
    """The font alone as a whole sheet: with its symbols if it has them, else only the text rows."""
    try:
        if font.kind == "mcm":
            return n3font.sheet_from_mcm(n3font.Mcm(font.path, bool(outline)), name)
        if font.kind == "png":
            return n3font.sheet_from_png(font.path, name)
    except SystemExit as e:                     # how the command-line tools report a bad file
        raise ValueError(str(e)) from None
    if font.kind == "dpf":
        sheet = _dpf_sheet(font.path.with_name("icons-inav.dpf"), name)
        sheet.paste(_dpf_sheet(font.path, name), (0, TEXT_LO // 16 * SHEETS[name][1]))
        return sheet
    return _ttf_sheet(font.path, root / "free" / "AtkinsonHyperlegible-Bold.ttf", name, outline)


def symbols_sheet(symbols, name, outline, root):
    if symbols == INAV:
        return font_sheet(Font("INAV", "", "dpf", root / "inav" / "text-inav.dpf"), name, 0, root)
    return font_sheet(Font("Betaflight", "", "mcm", root / "betaflight" / "betaflight.mcm"), name, outline, root)


def full_sheet(font, name, outline, symbols, root):
    """Text from the font, every other cell from the chosen symbols (Betaflight's stand in for DJI's here)."""
    text = font_sheet(font, name, outline, root)
    if symbols == OWN:
        return text
    cw, ch = SHEETS[name][:2]
    sheet = symbols_sheet(symbols, name, outline, root).copy()
    rows = (0, TEXT_LO // 16 * ch, text.width, (TEXT_LO // 16 + 4) * ch)
    max_box = (MAX_SYMBOL % 16 * cw, MAX_SYMBOL // 16 * ch, (MAX_SYMBOL % 16 + 1) * cw, (MAX_SYMBOL // 16 + 1) * ch)
    source = text if font.kind != "ttf" else symbols_sheet(BETAFLIGHT, name, outline, root)
    keep = source.crop(max_box)
    sheet.paste(text.crop(rows), rows[:2])
    sheet.paste(keep, max_box[:2])
    return sheet


def write(font, outline, symbols, root, out):
    """text.dpf, and icons.dpf unless the symbols stay DJI's, into the folder `out`. Returns the files."""
    full = {n: full_sheet(font, n, outline, symbols, root) for n in (HD, AUTO)}
    text = {n: s.crop((0, TEXT_LO // 16 * SHEETS[n][1], s.width, (TEXT_LO // 16 + 4) * SHEETS[n][1]))
            for n, s in full.items()}
    files = [out / "text.dpf"]
    n3font.write_dpf(files[0], text)
    if symbols != DJI:
        files.append(out / "icons.dpf")
        n3font.write_dpf(files[1], full)
    return files


# ---- preview -------------------------------------------------------------------------------

# (row, column, text). Close-up: fewer, larger cells than the goggles have, so the letters can be judged.
CLOSE_UP = (32, 12, [
    (0, 1, "\x01" "99"), (0, 14, "ACRO"), (0, 25, "\x11" "42M"),
    (1, 1, "\x7f" "128M"), (1, 25, "87KM/H"),
    (5, 9, "\x84\x83\x82"), (5, 15, "\x72\x73\x74"), (5, 21, "\x82\x83\x84"),
    (8, 10, "LOW BATTERY"),
    (10, 1, "\x91" "15.8\x06"), (10, 12, "24.6\x9a"), (10, 24, "\x9c" "03:27"),
    (11, 1, "\x92" "3.95\x06"), (11, 10, "CRAFT NAME"), (11, 24, "842\x07"),
])
# Betaflight's whole HD screen, 53 x 20 characters
FULL_SCREEN = (53, 20, [
    (1, 2, "\x01" "99"), (1, 24, "ACRO"), (1, 44, "\x11" "42M"),
    (2, 2, "\x7f" "128M"), (2, 44, "87KM/H"),
    (9, 15, "\x84\x83\x82\x81"), (9, 25, "\x72\x73\x74"), (9, 34, "\x81\x82\x83\x84"),
    (14, 21, "LOW BATTERY"),
    (17, 2, "\x91" "15.8\x06"), (17, 23, "24.6\x9a"), (17, 43, "\x9c" "03:27"),
    (18, 2, "\x92" "3.95\x06"), (18, 21, "CRAFT NAME"), (18, 43, "842\x07"),
])


def preview(sheet, size, scene, backdrop):
    """The HD sheet over a flight picture of `size`."""
    cw, ch = SHEETS[HD][:2]
    cols, rows, texts = scene
    osd = Image.new("RGBA", (cols * cw, rows * ch))
    for row, col, text in texts:
        for i, c in enumerate(text):
            x, y = ord(c) % 16 * cw, ord(c) // 16 * ch
            osd.paste(sheet.crop((x, y, x + cw, y + ch)), ((col + i) * cw, row * ch))
    k = .94 * min(size[0] / osd.width, size[1] / osd.height)
    osd = osd.convert("RGBa").resize((int(osd.width * k), int(osd.height * k)), Image.LANCZOS).convert("RGBA")
    img = backdrop.copy()
    img.paste(osd, ((size[0] - osd.width) // 2, (size[1] - osd.height) // 2), osd.getchannel("A"))
    return img


def sample(font, height, root, text="ACRO 15.8 03:27"):
    """A line of text in the font for the list, white on nothing, as high as asked. None if it can't be drawn."""
    try:
        if font.kind == "ttf":
            f = _truetype(font.path, height * 2)
            box = f.getbbox(text)
            img = Image.new("L", (box[2] - box[0] + 4, box[3] - box[1] + 4), 0)
            ImageDraw.Draw(img).text((2 - box[0], 2 - box[1]), text, font=f, fill=255)
        else:
            cw, ch = SHEETS[HD][:2]
            sheet = font_sheet(font, HD, 0, root)
            img, x = Image.new("L", (len(text) * cw, ch), 0), 0
            for c in text:
                at = ord(c) % 16 * cw, ord(c) // 16 * ch
                cell = sheet.crop((*at, at[0] + cw, at[1] + ch)).getchannel("A")
                box = cell.getbbox()
                if box:
                    img.paste(cell.crop((box[0], 0, box[2], ch)), (x, 0))
                    x += box[2] - box[0] + 5
                else:
                    x += cw // 2
        img = img.crop(img.getbbox())
        img = img.resize((max(1, img.width * height // img.height), height), Image.LANCZOS)
        out = Image.new("RGBA", img.size, (232, 237, 243, 255))
        out.putalpha(img)
        return out
    except Exception:                           # noqa: BLE001 - the list then shows the name only
        return None
