/*
 * mod_n3_font — the Betaflight/INAV OSD of the DJI Goggles N3 (fw 01.00.0900) in another font.
 *
 * Ported from tinkerglass' osd_fonts mod (AGPL-3.0-or-later, Goggles 3 fw 01.00.1600) into a
 * library that needs no tinkerglass runtime, so it can be preloaded next to OpenN3Display's
 * menu: LD_PRELOAD=/vendor/mod_n3_menu.so:/vendor/mod_n3_font.so.
 *
 * It interposes one function, EwLoadResource. For the four MxDisplayPort* font sheets it hands
 * the engine a sheet of ours; everything else passes through. Files, all in /data/dji/osdfont:
 *   text.dpf    the ASCII cells      (missing or unusable: DJI's)
 *   icons.dpf   all other cells      (missing or unusable: DJI's)
 *   off         if it exists, nothing is replaced
 *   attempts    crash guard: starts that served a font and did not live 15 s after it
 *   font.log    what happened
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <pthread.h>
#include <stdarg.h>
#include <time.h>

#include "dpf.h"
#include "tg_sym.h"

#ifndef FONT_DIR
#define FONT_DIR "/data/dji/osdfont"
#endif
#ifndef GUARD_SECONDS
#define GUARD_SECONDS 15
#endif
enum { MAX_ATTEMPTS = 2, LOG_MAX = 256 * 1024 };

static void logf_(const char *fmt, ...) {
    struct stat st;
    int trunc = stat(FONT_DIR "/font.log", &st) == 0 && st.st_size > LOG_MAX ? O_TRUNC : 0;
    int fd = open(FONT_DIR "/font.log", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC | trunc, 0644);
    if (fd < 0) return;
    char b[512];
    int n = snprintf(b, sizeof b, "%lld [%d] ", (long long)time(NULL), (int)getpid());
    va_list ap;
    va_start(ap, fmt);
    int m = vsnprintf(b + n, sizeof b - (size_t)n - 1, fmt, ap);
    va_end(ap);
    n += m < 0 ? 0 : m;
    if (n > (int)sizeof b - 2) n = (int)sizeof b - 2;
    b[n++] = '\n';
    if (write(fd, b, (size_t)n) < 0) { /* nothing useful to do */ }
    close(fd);
}

/* ---- Embedded Wizard's resource layout ------------------------------------------ */

typedef struct { int opq_x, opq_y, opq_w, opq_h; unsigned int pixel1, pixel2; } ew_frame;

typedef struct {
    unsigned int magic;                 /* "bmpd" */
    int format;                         /* 1 = RGBA8888, straight alpha */
    int frame_w, frame_h;
    int delay, frames;
    const unsigned short *mapping;
    const ew_frame *frame_res;
    const void *pixel1, *pixel2;
    const unsigned int *clut;
    int compressed;
    const char *name;
} ew_bmp;

typedef struct { const void *entries; long count; long reserved; } ew_variant;
typedef struct { int lang, style; const void *block; int reserved; } ew_entry;

_Static_assert(sizeof(ew_frame) == 24 && sizeof(ew_bmp) == 80 && sizeof(ew_variant) == 24, "EW layout");

enum { BMP_MAGIC = 0x626D7064, ATLASES = 4 };
static const struct { const char *name; int w, h, rows; } ATLAS[ATLASES] = {
    { "MxDisplayPortBFHDFont", 576, 540, 10 },
    { "MxDisplayPortBFAutoFont", 704, 660, 10 },
    { "MxDisplayPortINAVHDFont", 576, 1728, 32 },
    { "MxDisplayPortINAVAutoFont", 704, 2112, 32 },
};

typedef struct {
    ew_entry entry;
    ew_variant variant;
    ew_bmp bmp;
    ew_frame frame;
    unsigned short mapping[2];
    unsigned int clut[1];
    const dpack *text, *icons;          /* what it was composed from */
} atlas;

/* EwLoadResource only ever runs on the UI thread, so none of this needs a lock. */
static const void *g_stock[ATLASES];
static atlas *g_built[ATLASES];         /* a replaced one stays allocated: it may still be drawn */
static int g_bad[ATLASES];              /* the stock sheet is not what we expect: never touched */

/* The stock sheet, only if it is exactly what this code was written against. */
static const ew_bmp *stock_bmp(int i) {
    const ew_variant *v = g_stock[i];
    if (!v || !v->entries || v->count < 1 || v->count > 16) return NULL;
    const ew_bmp *b = ((const ew_entry *)v->entries)->block;
    if (!b || b->magic != BMP_MAGIC || b->format != 1 || b->frame_w != ATLAS[i].w ||
        b->frame_h != ATLAS[i].h || b->frames != 1 || !b->frame_res || !b->pixel1 || b->compressed != 1)
        return NULL;
    return b;
}

static unsigned char *stock_pixels(int i, dsheet *s) {
    const ew_bmp *b = stock_bmp(i);
    memset(s, 0, sizeof *s);
    s->cols = 16;
    s->rows = (unsigned short)ATLAS[i].rows;
    s->frame_w = (unsigned short)b->frame_w;
    s->frame_h = (unsigned short)b->frame_h;
    s->cell_w = (unsigned short)(b->frame_w / 16);
    s->cell_h = (unsigned short)(b->frame_h / ATLAS[i].rows);
    size_t bytes = (size_t)b->frame_w * (size_t)b->frame_h * 4;
    unsigned char *px = malloc(bytes);
    if (px && ew_unpack((const unsigned char *)b->pixel1 + b->frame_res[0].pixel1, bytes, px, bytes) != 0) {
        free(px);
        px = NULL;
    }
    return px;
}

static atlas *compose_atlas(int i, dpack *text_pack, dpack *icon_pack) {
    dsheet *ts = NULL, *s = NULL, text_shape, icon_shape;
    unsigned char *text, *icons, *rgba = NULL, *stream = NULL;
    size_t stream_len = 0;
    atlas *a = NULL;

    if (text_pack) text = sheet_pixels(text_pack, ATLAS[i].name, &ts, 1);
    else { text = stock_pixels(i, &text_shape); ts = &text_shape; }
    if (icon_pack) icons = sheet_pixels(icon_pack, ATLAS[i].name, &s, 0);
    else { icons = stock_pixels(i, &icon_shape); s = &icon_shape; }

    const char *why = NULL;
    if (!text) why = "no usable text cells";
    else if (!icons) why = "no usable symbol cells";
    else if (s->frame_w != ATLAS[i].w || s->frame_h != ATLAS[i].h) why = "wrong sheet size";
    else if (!text_fits(ts, s)) why = "text and symbol cells differ in size";
    else if (!(rgba = malloc((size_t)s->frame_w * s->frame_h * 4))) why = "out of memory";
    if (!why) {
        compose(rgba, text, ts, icons, s);
        stream = ew_pack(rgba, (size_t)s->frame_w * s->frame_h * 4, &stream_len);
        a = stream ? calloc(1, sizeof *a) : NULL;
        if (!a) { free(stream); why = "out of memory"; }
    }
    if (a) {
        a->mapping[0] = a->mapping[1] = 0xFFFF;
        a->bmp = (ew_bmp){ .magic = BMP_MAGIC, .format = 1, .frame_w = ATLAS[i].w, .frame_h = ATLAS[i].h,
                           .frames = 1, .mapping = a->mapping, .frame_res = &a->frame, .pixel1 = stream,
                           .pixel2 = stream, .clut = a->clut, .compressed = 1, .name = ATLAS[i].name };
        a->entry.block = &a->bmp;
        a->variant.entries = &a->entry;
        a->variant.count = 1;
        a->text = text_pack;
        a->icons = icon_pack;
        logf_("%s: text %s, symbols %s, %u bytes", ATLAS[i].name, text_pack ? "yours" : "DJI's",
              icon_pack ? "yours" : "DJI's", (unsigned)stream_len);
    } else {
        logf_("%s: %s; DJI's font stays", ATLAS[i].name, why);
    }
    free(rgba);
    free(text);
    free(icons);
    return a;
}

/* ---- crash guard ------------------------------------------------------------------ */

static void *survived(void *arg) {
    (void)arg;
    sleep(GUARD_SECONDS);
    unlink(FONT_DIR "/attempts");
    return NULL;
}

/* 1 if fonts may be served in this process. Counts the start before the first font is served. */
static int guard_ok(void) {
    static int state;                   /* 0 not asked, 1 yes, -1 no */
    if (state) return state > 0;
    state = -1;
    int n = 0;
    FILE *f = fopen(FONT_DIR "/attempts", "re");
    if (f) { if (fscanf(f, "%d", &n) != 1) n = 0; fclose(f); }
    if (n >= MAX_ATTEMPTS) {
        logf_("off: the screen ended within %d s of showing the font %d times in a row", GUARD_SECONDS, n);
        return 0;
    }
    f = fopen(FONT_DIR "/attempts", "we");
    if (!f) { logf_("off: cannot write the crash guard file"); return 0; }
    int bad = fprintf(f, "%d\n", n + 1) < 0;
    bad |= fflush(f) != 0 || fsync(fileno(f)) != 0;
    bad |= fclose(f) != 0;
    pthread_t t;
    if (bad || pthread_create(&t, NULL, survived, NULL) != 0) {
        logf_("off: cannot set up the crash guard");
        return 0;
    }
    pthread_detach(t);
    state = 1;
    return 1;
}

/* ---- the hook ---------------------------------------------------------------------- */

typedef void *(*load_fn)(const void *, const void *);

static const void *ours_for(const void *res) {
    static int resolved;                /* once: the caller lives in the library that has them */
    int i = 0;
    if (!resolved) {
        resolved = 1;
        for (int k = 0; k < ATLASES; k++)
            if (!(g_stock[k] = tg_sym(ATLAS[k].name))) logf_("%s not found; it stays DJI's", ATLAS[k].name);
    }
    while (i < ATLASES && g_stock[i] != res) i++;
    if (i == ATLASES || g_bad[i] || access(FONT_DIR "/off", F_OK) == 0) return NULL;

    dpack *text = pack_load(FONT_DIR "/text.dpf", NULL);
    dpack *icons = pack_load(FONT_DIR "/icons.dpf", NULL);
    if (!text && !icons) return NULL;
    if (!stock_bmp(i)) {
        g_bad[i] = 1;
        logf_("%s: this firmware's sheet is not the expected one; DJI's font stays", ATLAS[i].name);
        return NULL;
    }
    if (!guard_ok()) return NULL;
    if (!g_built[i] || g_built[i]->text != text || g_built[i]->icons != icons) {
        atlas *a = compose_atlas(i, text, icons);
        if (!a) return NULL;
        g_built[i] = a;
    }
    return &g_built[i]->variant;
}

__attribute__((visibility("default"))) void *EwLoadResource(const void *res, const void *vmt) {
    static load_fn real;
    if (!real) real = (load_fn)tg_sym_next("EwLoadResource", (const void *)EwLoadResource);
    if (!real) return NULL;
    const void *ours = res ? ours_for(res) : NULL;
    return real(ours ? ours : res, vmt);
}
