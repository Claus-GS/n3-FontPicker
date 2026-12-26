#!/bin/sh
# Builds device/mod_n3_font.so with clang and an NDK r26b sysroot: SYSROOT=<...>/sysroot RT=<libclang_rt.builtins-aarch64-android.a> ./build.sh
set -e
cd "$(dirname "$0")"
L="$SYSROOT/usr/lib/aarch64-linux-android/28"
${CC:-clang} --target=aarch64-linux-android28 --sysroot="$SYSROOT" -std=gnu11 -O2 -fPIC -fvisibility=hidden \
  -fstack-protector-strong -Wall -Wextra -Wno-unused-function -ffile-prefix-map="$PWD"=. -c -o mod_n3_font.o device/mod_n3_font.c
ld.lld -shared -soname mod_n3_font.so -z now -z relro -z noexecstack -z max-page-size=4096 --hash-style=both --build-id=sha1 -s \
  --no-undefined --exclude-libs ALL -o device/mod_n3_font.so "$L/crtbegin_so.o" mod_n3_font.o "$RT" -L"$L" -lc -ldl "$L/crtend_so.o"
rm -f mod_n3_font.o
