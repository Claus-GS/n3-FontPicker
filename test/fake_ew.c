/* Host stand-in for libew_gls.so: stock sheets in EW's layout, and an EwLoadResource that
 * decodes what it is handed. Uses dpf.h's codec to make the stock streams. */
#include "../device/dpf.h"
typedef struct { int a,b,c,d; unsigned p1,p2; } F;
typedef struct { unsigned magic; int fmt,w,h,delay,frames; const unsigned short*map; const F*fr; const void*p1,*p2; const unsigned*clut; int comp; const char*name; } B;
typedef struct { int l,s; const void*b; int r; } E;
typedef struct { const void*e; long n,r; } V;
#define X __attribute__((visibility("default")))
#define SHEET(N) static F N##_f; static B N##_b; static E N##_e={0,0,&N##_b,0}; X V N={&N##_e,1,0};
SHEET(MxDisplayPortBFHDFont) SHEET(MxDisplayPortBFAutoFont) SHEET(MxDisplayPortINAVHDFont) SHEET(MxDisplayPortINAVAutoFont)
X V SomeOtherBitmap={0,0,0};
static void mk(B*b,F*f,int w,int h,const char*n){ size_t z=(size_t)w*h*4,l; unsigned char*p=malloc(z); for(size_t i=0;i<z;i++)p[i]=(i&3)==3?77:239;
 *b=(B){getenv("BADMAGIC")?1:0x626D7064u,1,w,h,0,1,0,f,ew_pack(p,z,&l),0,0,1,n}; free(p);}
X void fake_init(void){ mk(&MxDisplayPortBFHDFont_b,&MxDisplayPortBFHDFont_f,576,540,"bfhd"); mk(&MxDisplayPortBFAutoFont_b,&MxDisplayPortBFAutoFont_f,704,660,"bfauto");
 mk(&MxDisplayPortINAVHDFont_b,&MxDisplayPortINAVHDFont_f,576,1728,"ihd"); mk(&MxDisplayPortINAVAutoFont_b,&MxDisplayPortINAVAutoFont_f,704,2112,"iauto"); }
X void *EwLoadResource(const void*r,const void*vmt){ (void)vmt; return (void*)r; }
/* what the UI does: calls it through the PLT; returns decoded RGBA */
X unsigned char *ui_load(const void*r,int*w,int*h,int*same){ const V*v=EwLoadResource(r,0); *same=v==r; if(!v||!v->e)return 0; const B*b=((const E*)v->e)->b;
 *w=b->w;*h=b->h; size_t z=(size_t)b->w*b->h*4; unsigned char*p=malloc(z); if(ew_unpack((const unsigned char*)b->p1+b->fr[0].p1,z,p,z)){free(p);return 0;} return p;}
