#define UNICODE
#include <windows.h>
#include <wchar.h>
#include <shellapi.h>

typedef int (__cdecl *PyMain)(int, wchar_t **);

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR cmd, int show) {
    static WCHAR exe[32768], folder[32768], dll[32768];
    DWORD count = GetModuleFileNameW(NULL, exe, 32768);
    if (!count || count > 32700) return 1;
    wcscpy(folder, exe);
    WCHAR *slash = wcsrchr(folder, L'\\');
    if (!slash) return 1;
    wcscpy(slash, L"\\app");
    wcscpy(dll, folder);
    wcscat(dll, L"\\python311.dll");
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    AddDllDirectory(folder);
    if (!SetCurrentDirectoryW(folder)) goto error;
    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    PyMain run = py ? (PyMain)GetProcAddress(py, "Py_Main") : NULL;
    if (!run) goto error;
    wchar_t *args[] = {exe, L"-I", L"-B", L"-X", L"utf8", L"-m", L"studio.portable", L"--verify", NULL};
    int verify = wcscmp(cmd, L"--verify") == 0;
    int result = run(verify ? 8 : 7, args);
    if (!result || verify) return result;
error:
    MessageBoxW(NULL, L"启动失败。请完整解压到可写目录，保留 app 文件夹，并查看启动日志。", L"BobCam", MB_ICONERROR);
    return 1;
}
