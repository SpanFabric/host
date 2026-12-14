#define _GNU_SOURCE
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <dlfcn.h>
#include "virglrenderer.h"
int main(int argc,char **argv) {
 if(argc!=2)return 2;
 void *h=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);
 if(!h){fprintf(stderr,"%s\n",dlerror());return 3;}
 int (*init)(void*,int,struct virgl_renderer_callbacks*)=dlsym(h,"virgl_renderer_init");
 void (*cleanup)(void*)=dlsym(h,"virgl_renderer_cleanup");
 void (*caps)(uint32_t,uint32_t*,uint32_t*)=dlsym(h,"virgl_renderer_get_cap_set");
 if(!init||!cleanup||!caps)return 4;
 Dl_info info;if(!dladdr(init,&info))return 5;
 printf("loaded=%s\n",info.dli_fname);
 uint32_t v=123,s=123;caps(UINT32_MAX,&v,&s);if(v||s)return 6;
 struct virgl_renderer_callbacks cb={.version=1};
 for(int n=0;n<2;n++){int rc=init((void*)1,VIRGL_RENDERER_NO_VIRGL,&cb);printf("no_gpu_init[%d]=%d\n",n,rc);if(rc)return 7;cleanup((void*)1);}
 dlclose(h);puts("PASS: artifact loaded, exports resolved, caps called, CPU-only init/cleanup twice");return 0;
}