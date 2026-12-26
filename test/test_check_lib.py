#!/usr/bin/env python3
"""check-lib's EwLoadResource rules, on small AArch64 files made here (clang, ld.lld). The sheets are not part of this."""
import subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"tools"))
import n3font
T = Path(tempfile.mkdtemp()); X = '__attribute__((visibility("default"))) '
DEF, USE = X+"void *EwLoadResource(void *r){return r;}", X+"void *ui(void *r){extern void *EwLoadResource(void*); return (char*)EwLoadResource(r)+1;}"
def so(name, code, *ld, prog=False):
    (T/"a.c").write_text(code)
    subprocess.check_call(["clang", "--target=aarch64-linux-android28", "-O1", "-fPIC", "-fsemantic-interposition", "-c", "-o", T/"a.o", T/"a.c"])
    subprocess.check_call(["ld.lld", *(["-pie", "-dynamic-linker", "/system/bin/linker64", "-e", "_start", "--export-dynamic"] if prog else ["-shared", "-soname", name]), "-o", T/name, T/"a.o", *ld])
    return T/name
def problems(lib, *others): return [b for b in n3font.check_lib(lib, others, say=lambda m: None) if "MxDisplay" not in b]
prov = so("libewrte.so", DEF); START = X+"void _start(void){}"
main, bad_main = so("dji_glasses", START, prog=True), so("dji_glasses_own", START+DEF, prog=True)
gls = so("libew_gls.so", USE, prov); alone = so("libew_one.so", DEF+USE); sym = so("libew_sym.so", DEF+USE, "-Bsymbolic")
assert problems(gls, main, prov) == []; print("ok  in a library it links to (as on the N3)")
assert problems(alone, main) == []; print("ok  in the same library")
assert problems(gls, main); print("ok  refused: nowhere to be found")
assert problems(gls, bad_main, prov); print("ok  refused: the program has its own")
assert problems(sym, main); print("ok  refused: -Bsymbolic")
assert problems(so("libew_none.so", X+"int x;", prov), main, prov); print("ok  refused: never called")
