#!/usr/bin/env python3
"""Reads the connected goggles and says whether N3 Font fits them. Nothing on them is written, started or stopped:
every call that could do so is refused below.
   check_goggles.py <unpacked OpenN3Display portable v0.6.2> <folder for the results>
SPDX-License-Identifier: AGPL-3.0-or-later"""
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for sub in ("tools", "app", "."):
    if (HERE.parent / sub / "goggles.py").exists() or sub == "tools":
        sys.path.insert(0, str(HERE.parent / sub))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_only(dev, analog):
    """Only `get-state`, `devices`, `start-server`, `pull` and shell commands that don't write get through."""
    adb = dev.adb

    def guarded(*a, **k):
        words = " ".join(a[1:]).replace("2>/dev/null", "").replace("2>&1", "").replace("/dev/null", "")
        if a[0] not in ("get-state", "devices", "start-server", "pull", "shell") or (a[0] == "shell" and (
                ">" in words or any(f" {w} " in f" {words} " for w in (
                    "rm", "mv", "cp", "dd", "chmod", "mkdir", "touch", "tee", "mount -o", "setprop", "kill", "killall",
                    "start", "stop", "reboot", "nohup", "sync")))):
            raise RuntimeError(f"refused, not read-only: {a}")
        return adb(*a, **k)

    def refused(*_a, **_k):
        raise RuntimeError("refused, not read-only")
    dev.adb = guarded
    idle = analog.MENU_IDLE_CHECK                        # reads only, although it has a ">"
    shell = dev.shell
    dev.shell = lambda c, **k: adb("shell", c, **k) if c == idle else shell(c, **k)
    dev.run_in_dji_services = dev.enable_adb_session = refused


def main(app, out):
    from goggles import SCRIPTS, D, Goggles, with_font
    from openn3display import analog
    bad = []

    def say(ok, what):
        print(("ok    " if ok else "FAIL  ") + what, flush=True)
        if not ok:
            bad.append(what)

    from openn3display.config import load_settings
    cfg = load_settings(on_warn=print)
    cfg.auto_enable_adb = False
    if not (cfg.adb_path and Path(cfg.adb_path).is_file()):
        cfg.adb_path = str(app / "bin" / "adb.exe")
    ctl = analog.AnalogController(cfg)
    read_only(ctl.dev, analog)
    out.mkdir(parents=True, exist_ok=True)
    g = Goggles(ctl, HERE.parent / "device" / "mod_n3_font.so", out, print)

    print(ctl.dev.adb("devices").stdout.strip())
    ok, msg = ctl._ensure_adb()
    say(ok, f"goggles answer over adb: {msg}")
    if not ok:
        return bad
    c = analog.check_device_compatibility(ctl.dev, allow_unknown_firmware=False)
    say(c.ok, f"model and firmware: {c.reason}")
    print("      status:", g.status())

    ours = app / "source" / "device" / "prebuilt" / "analog"
    for path in (analog.DEVICE_MENU_SO, *SCRIPTS):
        here, there = sha((ours / path.rsplit("/", 1)[1]).read_bytes()), g.sha_of(path)
        say(here == there, f"{path} is the one of official OpenN3Display v0.6.2 ({there[:12]}, expected {here[:12]})")
    for path in SCRIPTS:
        say(with_font(g.read(path)) is not None, f"{path}: the start line is the one the font app knows")

    try:
        g.check()
        say(True, "the font library fits DJI's real screen software")
    except Exception as e:                               # noqa: BLE001
        say(False, str(e))
    if (out / "check.log").exists():
        print("      " + (out / "check.log").read_text(encoding="utf-8").replace("\n", "\n      "))

    try:
        ok, msg = ctl.menu_preflight()
        say(ok, f"battery, backups, write protection, nothing running: {msg or 'fine'}")
    except Exception as e:                               # noqa: BLE001
        say(False, f"preflight: {e}")
    print("      battery %:", ctl.dev.query_status().battery_percent)
    for title, cmd in (
            ("screen program", "for p in $(pidof dji_glasses); do echo pid $p; tr '\\0' '\\n' < /proc/$p/environ | grep LD_PRELOAD; "
                               "cat /proc/$p/attr/current; echo; grep -E 'mod_|libew_gls' /proc/$p/maps; done"),
            ("SELinux", "getenforce; ls -lZ /vendor/mod_*.so"),
            ("space", "df -k /vendor /data"),
            ("folders", f"ls -laZ /data/dji/analog; ls -ldZ /data/dji {D}"),
            ("commands", "ls /system/bin | grep -E '^(sha256sum|cut|cp|mv|sync|pidof|grep|tail|chmod)$'")):
        r = ctl.dev.shell(cmd)
        print(f"--- {title}\n{(r.stdout or '').strip()}\n{(r.stderr or '').strip()}")
    return bad


if __name__ == "__main__":
    APP = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(APP / "source" / "src"))
    problems = main(APP, Path(sys.argv[2]).resolve())
    print("\nRESULT:", "all fits" if not problems else f"{len(problems)} problem(s):\n  " + "\n  ".join(problems))
    sys.exit(bool(problems))
