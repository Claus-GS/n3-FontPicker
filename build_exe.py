#!/usr/bin/env python3
"""Packs the app into dist/N3Font.exe. Run with a Windows Python 3.12 that has pillow, pyusb, libusb-package and pyinstaller.
   build_exe.py <unpacked OpenN3Display portable v0.6.2>   (its adb, OpenDJI helper and source are used)"""
import sys
from pathlib import Path

import PyInstaller.__main__

R = Path(__file__).resolve().parent
P = Path(sys.argv[1]).resolve()
data = [(R / "assets" / "fonts", "assets/fonts"), (R / "device" / "mod_n3_font.so", "device"), (R / "licenses", "licenses"),
        (P / "source" / "device" / "compatibility.json", "device"), (P / "opendji", "opendji"), (P / "licenses", "licenses/OpenN3Display")]
binaries = [(P / "bin" / n, "bin") for n in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll")]
hidden = ["openn3display.analog", "openn3display.mod_manager", "goggles", "usb.core", "usb.util", "usb.backend.libusb1",
          "libusb_package", "argparse", "PIL._tkinter_finder"]
PyInstaller.__main__.run([
    "--noconfirm", "--clean", "--onefile", "--windowed", "--name", "N3Font", "--noupx",
    "--distpath", str(R / "dist"), "--workpath", str(R / "build"), "--specpath", str(R / "build"),
    *[x for a in (R / "tools", R / "app", P / "source" / "src") for x in ("--paths", str(a))],
    *[x for s, d in data for x in ("--add-data", f"{s};{d}")],
    *[x for s, d in binaries for x in ("--add-data", f"{s};{d}")],
    *[x for h in hidden for x in ("--hidden-import", h)],
    "--collect-all", "libusb_package", "--exclude-module", "numpy", str(R / "app" / "n3font_app.py")])
