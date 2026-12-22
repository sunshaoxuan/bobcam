/* Keep the NSBundle executable as the process that requests camera/mic access. */
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#include <unistd.h>
#include <dlfcn.h>

extern int _NSGetExecutablePath(char *, uint32_t *);

int main(int argc, char **argv) {
    char executable[4096], resources[4096];
    uint32_t capacity = sizeof(executable);
    if (_NSGetExecutablePath(executable, &capacity)) return 1;
    char *slash = strrchr(executable, '/');
    if (!slash) return 1;
    *slash = 0;
    if (chdir(executable) || chdir("../Resources") || !getcwd(resources, sizeof(resources))) return 1;
    void *py = dlopen("./python/lib/libpython3.11.dylib", RTLD_NOW | RTLD_GLOBAL);
    if (!py) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    wchar_t *(*decode)(const char *, size_t *) = dlsym(py, "Py_DecodeLocale");
    void (*home)(const wchar_t *) = dlsym(py, "Py_SetPythonHome");
    int (*run)(int, char **) = dlsym(py, "Py_BytesMain");
    if (!decode || !home || !run) return 1;
    char runtime[4200];
    snprintf(runtime, sizeof(runtime), "%s/python", resources);
    wchar_t *wide = decode(runtime, NULL);
    if (!wide) return 1;
    home(wide);
    char *args[] = {argv[0], "-I", "-S", "-B", "-X", "utf8", "-c",
        "import os,sys,runpy; root=os.getcwd(); "
        "sys.path[:0]=[root,root+'/packages']; "
        "runpy.run_module('studio.portable',run_name='__main__')",
        "--verify", NULL};
    return run(argc == 2 && !strcmp(argv[1], "--verify") ? 9 : 8, args);
}
