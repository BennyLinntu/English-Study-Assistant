/* macOS 应用的启动器：换成自带的 Python 运行 desktop.py。
   desktop.py 把服务放到后台后就退出，所以每次双击图标都会重新打开网页。 */
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char *argv[]) {
    char raw[PATH_MAX], self[PATH_MAX], python[PATH_MAX + 64], script[PATH_MAX + 64];
    uint32_t size = sizeof raw;
    if (_NSGetExecutablePath(raw, &size) != 0 || !realpath(raw, self)) return 1;
    char *cut = strstr(self, "/MacOS/EnglishStudy");
    if (!cut) return 1;
    *cut = 0;
    snprintf(python, sizeof python, "%s/Resources/runtime/bin/python3", self);
    snprintf(script, sizeof script, "%s/Resources/app/desktop.py", self);

    char **args = calloc((size_t)argc + 6, sizeof *args);
    int n = 0;
    args[n++] = python; args[n++] = "-I"; args[n++] = "-B"; args[n++] = "-X"; args[n++] = "utf8"; args[n++] = script;
    for (int i = 1; i < argc; i++)
        if (strncmp(argv[i], "-psn_", 5) != 0) args[n++] = argv[i];
    args[n] = NULL;
    execv(python, args);
    perror(python);
    return 1;
}
