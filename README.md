# N3 Font: Betaflight OSD fonts for the DJI Goggles N3

A Windows app that shows the Betaflight (and INAV) OSD of a DJI digital drone (O3, O4) in a font of your choice.

[![A flight with the Betaflight font in the OSD, recorded in the goggles](docs/flight.webp)](docs/flight.mp4)

*The "Betaflight" font with a DJI O4, recorded in the goggles. [Video in full quality](docs/flight.mp4)*

![The app](docs/app.png)

**It changes files on your goggles, and it is new. Use it at your own risk.** It is not made or approved by DJI, Betaflight,
OpenN3Display or tinkerglass.

- Only for the **Goggles N3 with firmware 01.00.0900** and the Analog menu of **[OpenN3Display](https://github.com/nitinbngowda/openn3display) v0.6.2**.
- Analog video is not affected: there the font lives on the drone.
- Tried on one pair of goggles so far: the font went on, DJI's menus and the Analog menu kept working, and restoring worked.

## Use
1. Install [Python 3.12](https://www.python.org/downloads/release/python-31210/), and unpack the OpenN3Display v0.6.2 portable. Close OpenN3Display.
2. [Download N3 Font](https://github.com/Claus-GS/n3-FontPicker/archive/refs/heads/main.zip), unpack it, open `N3 Font.cmd`.
   The first time it asks for the OpenN3Display folder and sets itself up.
3. Turn the goggles on with a well charged battery, plug them in by USB, press **Connect goggles**.
4. Pick a font (60 included, plus the ones on your PC), or **Import a font** (.ttf, .otf, Betaflight .mcm, HD font .png).
5. **Put on goggles**. The first time, the app reads the goggles' software and changes nothing if the font doesn't fit it.
   The screen restarts once. Answer whether the menus work: Yes makes the font stay after a restart, No undoes it.
6. **Restore DJI's font** removes everything the app added.

If the screen stays black, restart the goggles: until you have answered Yes, a restart brings DJI's font back.
After installing or updating OpenN3Display, put the font on again. Log: `%LOCALAPPDATA%\N3Font\app.log`.

## How it works
DJI's screen program draws that OSD from four pictures of characters. `device/mod_n3_font.so` is loaded with it, next to
the Analog menu, and hands it your picture instead. DJI's files are not changed. A missing or damaged font, or pictures
in the firmware that are not what was expected, leave DJI's font. If the screen ends within 15 s of showing the font
twice in a row, the font switches itself off. What is written where: see the top of `app/goggles.py`.

## Build
    ./build.sh                                      # the goggles library; needs clang, lld and an NDK sysroot
    python build_exe.py <OpenN3Display portable>    # dist/N3Font.exe; Windows Python 3.12 with pillow, pyusb,
                                                    # libusb-package, pyinstaller

Windows Defender blocked the packed `N3Font.exe` (Bearfoos.A!ml, a machine-learning detection), so no .exe is offered here.

## Tests
    python test/run.py [--san]                      # the library, against a stand-in for DJI's (Linux, clang)
    python test/test_goggles.py <OpenN3Display>     # put, keep, restore and every failure, in a folder
    python test/test_check_lib.py                   # the fit check's rules, on small ARM files
    python test/emulate.py <folder> <text.dpf> [<icons.dpf>]   # DJI's real libraries with the font, in an emulator
    python tools/check_goggles.py <OpenN3Display portable> <folder>   # reads real goggles, writes nothing on them
    OPENN3DISPLAY_SRC=<OpenN3Display>/src xvfb-run python test/test_app.py <existing picture folder>
    N3Font.exe --selftest <file>                    # the packed app; the file ends with PASSED

`tools/n3font.py` makes fonts and checks a goggles library from the command line.

## Sources and licences
AGPL-3.0-or-later. Ported from tinkerglass' `osd_fonts` mod (commit 965db8e, for the Goggles 3): `dpf.h`, `tg_sym.h`,
`gen_dpf.py`, `test_dpf.py`, `assets/fonts/inav` and `test/fonts` are its files, unchanged. The app uses OpenN3Display
v0.6.2's own code, adb and OpenDJI helper to talk to the goggles. Font art: see `licenses/FONTS.md`.
