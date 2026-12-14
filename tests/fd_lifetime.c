/* Linux-only observation process. Never create a logical device or close driver FDs. */
#define _GNU_SOURCE
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <dirent.h>
#include <link.h>

static int module(struct dl_phdr_info *i, size_t n, void *data) {
    (void)n;
    (void)data;
    const char *path = i->dlpi_name;
    if (*path == '/' && (strstr(path,"dxcore") || strstr(path,"d3d12") ||
        strstr(path,"libvulkan") || strstr(path,"libnvwg")))
        printf("lib\t%s\n",path);
    return 0;
}

static void snapshot(int cycle, const char *phase) {
    printf("step\t%d\t%s\n",cycle,phase);
    dl_iterate_phdr(module,NULL);
    DIR *dir=opendir("/proc/self/fd");
    if (!dir) exit(11);
    int own=dirfd(dir);
    printf("observer\t%d\n",own);
    for (;;) {
        errno=0;
        struct dirent *entry=readdir(dir);
        if (!entry) {
            if (errno) exit(12);
            break;
        }
        if (entry->d_name[0]=='.') continue;
        int fd=atoi(entry->d_name);
        if (fd==own) continue;
        char target[PATH_MAX];
        struct stat st;
        ssize_t size=readlinkat(own,entry->d_name,target,sizeof(target));
        int flags=fcntl(fd,F_GETFL), descriptor=fcntl(fd,F_GETFD);
        if (size<0 || size>=(ssize_t)sizeof(target) || fstat(fd,&st) || flags<0 || descriptor<0)
            exit(13);
        target[size]=0;
        printf("fd\t%d\t%lu\t%lu\t%lu\t%d\t%d\t%s\n",fd,(unsigned long)st.st_dev,
               (unsigned long)st.st_ino,(unsigned long)st.st_rdev,flags,descriptor,target);
    }
    if (closedir(dir)) exit(14);
}

static int cycle(void *loader, int n) {
    PFN_vkCreateInstance create=dlsym(loader,"vkCreateInstance");
    PFN_vkDestroyInstance destroy=dlsym(loader,"vkDestroyInstance");
    PFN_vkEnumeratePhysicalDevices enumerate=dlsym(loader,"vkEnumeratePhysicalDevices");
    PFN_vkGetPhysicalDeviceProperties properties=dlsym(loader,"vkGetPhysicalDeviceProperties");
    if (!create || !destroy || !enumerate || !properties) return 20;
    VkInstance instance=VK_NULL_HANDLE;
    VkInstanceCreateInfo ci={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    VkResult result=create(&ci,NULL,&instance);
    if (result!=VK_SUCCESS) {
        fprintf(stderr,"vkCreateInstance %d\n",result);
        return 21;
    }
    snapshot(n,"instance");
    uint32_t count=0;
    int error=22;
    result=enumerate(instance,&count,NULL);
    snapshot(n,"count");
    if (result==VK_SUCCESS && count==1) {
        VkPhysicalDevice physical=VK_NULL_HANDLE;
        result=enumerate(instance,&count,&physical);
        snapshot(n,"enumerate");
        if (result==VK_SUCCESS && count==1 && physical) {
            VkPhysicalDeviceProperties p;
            properties(physical,&p);
            printf("device\t%u\t%u\t%u\t%u\t%u\t%s\n",p.deviceType,p.vendorID,
                   p.deviceID,p.apiVersion,p.driverVersion,p.deviceName);
            snapshot(n,"properties");
            error=0;
        }
    }
    /* No owned children. Physical device handles are borrowed from the instance. */
    destroy(instance,NULL);
    snapshot(n,"destroy");
    return error;
}

int main(int argc,char **argv) {
    setbuf(stdout,NULL);
    if (argc!=3) return 2;
    int rounds=atoi(argv[2]);
    if (rounds<1 || rounds>16) return 2;
    printf("pid\t%ld\n",(long)getpid());
    int reload=!strcmp(argv[1],"reload");
    int vk=reload || !strcmp(argv[1],"vulkan");
    int idle=!strcmp(argv[1],"idle");
    const char *name=vk ? "libvulkan.so.1" : argv[1];
    if (!vk && !idle && strcmp(name,"/usr/lib/wsl/lib/libdxcore.so") &&
        strcmp(name,"/usr/lib/wsl/lib/libd3d12.so")) return 2;
    snapshot(0,"initial");
    void *lib=NULL;
    for (int n=1;n<=rounds;n++) {
        if (!idle && !lib) {
            lib=dlopen(name,RTLD_NOW|RTLD_LOCAL);
            if (!lib) {fprintf(stderr,"%s\n",dlerror());return 3;}
        }
        snapshot(n,"loaded");
        if (vk) {
            int error=cycle(lib,n);
            if (error) return error;
        }
        if (lib && (!vk || reload || n==rounds)) {
            if (dlclose(lib)) return 4;
            lib=NULL;
            snapshot(n,"dlclose");
        }
        snapshot(n,"end");
    }
    usleep(100000);
    snapshot(rounds,"settled");
    return 0;
}
