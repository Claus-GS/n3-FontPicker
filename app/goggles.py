"""Putting an OSD font on a Goggles N3 that has OpenN3Display's Analog menu, and taking it off again.

What it changes on the goggles:
  /vendor/mod_n3_font.so      the font library (one new file)
  /data/dji/osdfont/          the font, its name and a log (new folder)
  two start scripts of OpenN3Display in /data/dji/analog: the line that starts the screen also loads the font
                              library, if that exists. Only after keep(); restore() puts the line back.
None of DJI's files change. SPDX-License-Identifier: AGPL-3.0-or-later
"""
import hashlib
import tempfile
import time
from pathlib import Path

import n3font
from openn3display import analog

LIB = "/system/lib64/libew_gls.so"
MAIN = "/system/bin/dji_glasses"
D = "/data/dji/osdfont"
V = "/vendor/mod_n3_font.so"
TRIAL_SCRIPT = f"{D}/n3_menu_supervisor.sh"
SCRIPTS = (analog.DEVICE_MENU_SUPERVISOR, analog.DEVICE_LAUNCHER)
OLD = "LD_PRELOAD=/vendor/mod_n3_menu.so /system/bin/dji_glasses"
NEW = (f'n3fp=/vendor/mod_n3_menu.so; [ ! -f {V} ] || n3fp="$n3fp:{V}"; '
       'LD_PRELOAD="$n3fp" /system/bin/dji_glasses')

WAIT = 1.0
STARTING = 20                                          # tries, 2 s apart, while the goggles start


class Stop(Exception):
    """A step that could not be done; the text is for the user."""


def need(ok, why):
    if not ok:
        raise Stop(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def with_font(script):
    """The script with the font library in its start line, or None if it isn't the script this was written for."""
    lines = script.split("\n")
    hits = [i for i, ln in enumerate(lines) if ln.lstrip().startswith(OLD)]
    if len(hits) != 1:
        return None
    lines[hits[0]] = lines[hits[0]].replace(OLD, NEW)
    return "\n".join(lines)


class Goggles:
    def __init__(self, ctl, so, work, say):
        self.ctl, self.dev, self.so, self.work, self.say = ctl, ctl.dev, so, work, say
        self.steps = 0
        work.mkdir(parents=True, exist_ok=True)

    # ---- small steps --------------------------------------------------------------------

    def sh(self, cmd, why=None, timeout=20.0):
        r = self.dev.shell(cmd, timeout=timeout)
        need(why is None or r.returncode == 0, f"{why}: {(r.stderr or r.stdout or '').strip()}")
        return (r.stdout or "").strip()

    def as_ui(self, cmd, why):
        """Run in the context DJI's screen runs in, once, and fail unless it succeeds.

        That way into the goggles cuts commands off after about 250 characters, may run them twice, and only says that
        they arrived. So the command goes there as a file, the first run of it wins, and it leaves its result behind.
        """
        self.steps += 1
        step = f"{D}/step{time.time_ns()}.{self.steps}"
        local = self.work / "step.sh"
        local.write_bytes(f"mkdir {step} || exit 0\n(\n{cmd}\n) >{step}/out 2>&1\n"
                          f"echo $? >{step}/rc.new\nmv {step}/rc.new {step}/rc\n".encode())
        self.sh(f"mkdir -p {D} && chmod 777 {D}", "Making the font folder failed")
        self.push(local, f"{step}.sh")
        call = f"/system/bin/sh {step}.sh"
        assert len(call) < 200, call
        rc, err = self.dev.run_in_dji_services(call, timeout=45.0)
        need(rc == 0, f"{why}: {err or f'code {rc}'}")
        out = ""
        for _ in range(5):                               # adb has just been restarted, so it may not answer at once
            r = self.dev.shell(f"i=0; while [ ! -e {step}/rc ] && [ $i -lt 8 ]; do sleep 1; i=$((i+1)); done; "
                               f"echo RC=$(cat {step}/rc 2>/dev/null); cat {step}/out 2>/dev/null", timeout=20.0)
            out = r.stdout or ""
            if r.returncode == 0 and out.startswith("RC=") and out.split("\n")[0].strip() != "RC=":
                break
            time.sleep(WAIT)
        self.dev.shell(f"rm -rf {step} {step}.sh")
        code, _, text = out.partition("\n")
        code = code.strip()[3:]
        need(code == "0", f"{why}: {text.strip() or (f'code {code}' if code else 'the goggles did not run it')}")

    def push(self, src, dst):
        """Arrives whole or not at all."""
        r = self.dev.adb("push", str(src), f"{dst}.new", timeout=60.0)
        need(r.returncode == 0, f"Copying {src.name} failed: {(r.stderr or r.stdout or '').strip()}")
        need(self.sha_of(f"{dst}.new") == sha(src.read_bytes()), f"{src.name} did not arrive intact.")
        self.sh(f"chmod 644 {dst}.new && mv -f {dst}.new {dst}", f"Saving {src.name} failed")

    def sha_of(self, path):
        return self.sh(f"sha256sum {path} 2>/dev/null", timeout=60.0).split(" ")[0]

    def read(self, path):
        r = self.dev.shell(f"cat {path}")
        need(r.returncode == 0, f"Could not read {path}.")
        return (r.stdout or "").replace("\r\n", "\n")

    def vendor(self, cmd, why):
        need(self.ctl._vendor_is_ro(), "The goggles' system folder is not write-protected as expected. Restart them.")
        try:
            ok, msg = self.ctl._open_vendor_window()
            need(ok, msg)
            self.as_ui(cmd, why)
        finally:
            closed = self.ctl._close_vendor_window()
        need(closed, "The goggles' system folder could not be write-protected again. Restart the goggles.")

    # ---- what the app calls ----------------------------------------------------------------

    def connect(self):
        ok, msg = self.ctl._ensure_adb()
        need(ok, msg)
        for left in range(STARTING, -1, -1):             # goggles that are still starting can't name their firmware yet
            compat = analog.check_device_compatibility(self.dev, allow_unknown_firmware=False)
            if compat.ok or "Unsupported" in compat.reason or not left:
                break
            if left == STARTING:
                self.say("Waiting for the goggles to finish starting...")
            time.sleep(2 * WAIT)
        need(compat.ok, compat.reason)
        return self.status()

    def status(self):
        out = self.sh(
            f"[ -f {analog.DEVICE_MENU_SO} ] && echo MENU=1; [ -f {V} ] && echo LIB=1; "
            f"echo KEPT=$(cat {SCRIPTS[0]} {SCRIPTS[1]} 2>/dev/null | grep -cF 'LD_PRELOAD=\"$n3fp\"'); "
            f"echo TRIES=$(cat {D}/attempts 2>/dev/null); echo NAME=$(cat {D}/name.txt 2>/dev/null); echo READ=1")
        v = dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)
        need("READ" in v, "The goggles stopped answering.")
        return {"menu": "MENU" in v, "installed": "LIB" in v, "kept": v.get("KEPT") == "2",
                "tripped": v.get("TRIES", "").isdigit() and int(v["TRIES"]) >= 2, "font": v.get("NAME", "")}

    def check(self):
        """Does the font library fit the goggles' own UI library? Reads only; remembered per library."""
        out = self.sh(f"sha256sum {MAIN} /system/lib64/libew*.so 2>/dev/null", timeout=90.0)
        have = {ln.split()[1]: ln.split()[0] for ln in out.splitlines() if len(ln.split()) == 2}
        need(LIB in have and MAIN in have, "Could not read the goggles' screen software.")
        done = self.work / "fits.txt"
        mine = "\n".join([sha(self.so.read_bytes()), *(f"{h} {p}" for p, h in sorted(have.items()))])
        if done.exists() and done.read_text() == mine:
            return
        self.say("Checking that the font fits your goggles' software (first time only)...")
        with tempfile.TemporaryDirectory() as t:
            files = {p: Path(t) / p.rsplit("/", 1)[1] for p in have}
            for p, f in files.items():
                r = self.dev.adb("pull", p, str(f), timeout=240.0)
                need(r.returncode == 0 and sha(f.read_bytes()) == have[p], "Copying the goggles' screen software failed.")
            lib = files.pop(LIB)
            lines = []
            try:
                bad = n3font.check_lib(lib, list(files.values()), say=lines.append)
            except (Exception, SystemExit) as e:        # noqa: BLE001 - unreadable means it does not fit
                bad = [f"it could not be read ({type(e).__name__}: {e})"]
        (self.work / "check.log").write_text("\n".join([mine, *lines, *bad]), encoding="utf-8")
        need(not bad, "The font can't be used with this goggles software, so nothing was changed: " + "; ".join(bad))
        done.write_text(mine)

    def _copy_font(self, files, name):
        for f in files:
            self.push(f, f"{D}/{f.name}")
        if not any(f.name == "icons.dpf" for f in files):
            self.sh(f"rm -f {D}/icons.dpf", "Removing the old symbols failed")
        label = self.work / "name.txt"
        label.write_bytes("".join(c for c in name if c.isalnum() or c in " .-_()").encode("ascii", "ignore"))
        self.push(label, f"{D}/name.txt")
        self.sh(f"rm -f {D}/attempts")

    def put(self, files, name):
        """Put a font on. True: it was only swapped. False: newly installed until the next restart; keep() makes it stay."""
        st = self.status()
        need(st["menu"], "The goggles need OpenN3Display with its Settings > Analog menu. Install that first.")
        if st["installed"] and st["kept"] and self.sha_of(V) == sha(self.so.read_bytes()):
            self.say("Copying the font...")
            self._copy_font(files, name)
            return True
        self.check()
        ok, msg = self.ctl.menu_preflight()
        need(ok, msg)
        script = with_font(self.read(SCRIPTS[0]))
        if st["kept"]:
            script = self.read(SCRIPTS[0])
        need(script and (st["kept"] or with_font(self.read(SCRIPTS[1]))),
             "This version of OpenN3Display starts the screen in a way this app doesn't know. Nothing was changed.")

        normal = analog.DEVICE_MENU_SUPERVISOR
        self.say("Copying the font...")
        try:
            self.sh(f"mkdir -p {D} && chmod 777 {D}", "Making the font folder failed")
            self._copy_font(files, name)
            self.push(self.so, f"{D}/{self.so.name}")
            local = self.work / "n3_menu_supervisor.sh"
            local.write_bytes(script.encode())
            self.push(local, TRIAL_SCRIPT)
            self.as_ui(f"cat {D}/*.dpf >/dev/null && echo 0 > {D}/probe && rm -f {D}/probe",
                       "DJI's screen can't use the font folder")
            self.say("Restarting the goggles' screen with the font. Leave the cable in...")
            self.ctl._stop_glasses_clean()
            h = sha(self.so.read_bytes())
            self.vendor(f'cp {D}/{self.so.name} {V}.new && chmod 755 {V}.new && '
                        f'[ "$(sha256sum {V}.new | cut -d " " -f1)" = {h} ] && mv -f {V}.new {V} && sync',
                        "Installing the font library failed")
            need(self.sha_of(V) == h, "The font library did not arrive intact.")
            analog.DEVICE_MENU_SUPERVISOR = TRIAL_SCRIPT
            self.ctl._start_single_menu_ui()
            # An empty answer means the goggles hide it; then only the user can tell.
            self.as_ui(f'm=$(cat /proc/$(pidof dji_glasses)/maps 2>/dev/null); [ -z "$m" ] || echo "$m" | grep -q {V}',
                       "The screen started without the font")
        except Exception as e:
            analog.DEVICE_MENU_SUPERVISOR = normal
            self.say("That didn't work. Putting everything back...")
            try:
                self.restore()
            except Exception as e2:                      # noqa: BLE001 - both reasons matter
                raise Stop(f"{e}\n\nPutting everything back also failed: {e2}\nRestart the goggles, then press "
                           "Restore original.") from e
            raise Stop(f"{e}\n\nEverything was put back.") from e
        finally:
            analog.DEVICE_MENU_SUPERVISOR = normal
        return False

    def _edit_scripts(self, change):
        """Rewrite both start scripts, keeping owner, mode and label. `change` returns None to leave one alone."""
        for path in SCRIPTS:
            r = self.dev.shell(f"cat {path}")
            if r.returncode:
                continue                                 # OpenN3Display was removed
            text = change((r.stdout or "").replace("\r\n", "\n"))
            if text is None:
                continue
            local = self.work / "script.sh"
            local.write_bytes(text.encode())
            r = self.dev.adb("push", str(local), f"{path}.n3font", timeout=30.0)
            need(r.returncode == 0 and self.sha_of(f"{path}.n3font") == sha(local.read_bytes()),
                 "Changing the start script failed; it is as it was.")
            self.sh(f"cp -p {path} {path}.n3font2 && cat {path}.n3font > {path}.n3font2 && rm -f {path}.n3font && sync && "
                    f"mv -f {path}.n3font2 {path} && sync", "Changing the start script failed")
            need(self.sha_of(path) == sha(local.read_bytes()), "The start script is not what was written.")

    def keep(self):
        self.say("Making it stay after a restart...")
        self._edit_scripts(lambda t: None if NEW in t else with_font(t))
        need(self.status()["kept"], "The font could not be made to stay. It is gone after the next restart.")

    def restore(self):
        """Back to DJI's font: undo everything put() and keep() did."""
        need(self.ctl.is_idle(), "Stop Analog on the goggles first.")
        self.say("Putting DJI's own font back. Leave the cable in...")
        self._edit_scripts(lambda t: t.replace(NEW, OLD) if NEW in t else None)
        if self.sh(f"ls {V} {V}.new 2>/dev/null; ls -d {D} 2>/dev/null"):
            self.ctl._stop_glasses_clean()
            try:
                self.vendor(f"rm -f {V} {V}.new; sync; [ ! -e {V} ]", "Removing the font library failed")
                self.sh(f"rm -rf {D}", "Removing the font folder failed")
            finally:
                try:
                    self.ctl._start_single_menu_ui()     # with Settings > Analog
                except Exception:                        # noqa: BLE001
                    ok, msg = self.dev.restore_stock_ui()
                    need(ok, f"The screen did not come back: {msg}. Restart the goggles.")
        st = self.status()
        need(not st["installed"] and not st["font"], "Some font files are still on the goggles. Try again.")

    def log(self):
        return self.sh(f"tail -n 40 {D}/font.log 2>/dev/null")
