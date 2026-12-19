/* Measure a fresh child, not the Python process that assembled the name set.
 * The floor and touched pages exercise the same fork/wait4 path. */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    pid_t pid = fork();
    if (pid < 0) return 3;
    if (!pid) {
        if (!strcmp(argv[1], "floor")) _exit(0);
        if (!strcmp(argv[1], "touch")) {
            size_t n = 64u * 1024u * 1024u;
            volatile unsigned char *p = malloc(n);
            if (!p) _exit(4);
            for (size_t i = 0; i < n; i += 4096) p[i] = 1;
            _exit(0);
        }
        execv(argv[1], argv + 1);
        _exit(5);
    }
    int status;
    struct rusage u;
    while (wait4(pid, &status, 0, &u) < 0) if (errno != EINTR) return 6;
    if (!WIFEXITED(status) || WEXITSTATUS(status)) return 7;
    long long bytes = u.ru_maxrss;
#ifndef __APPLE__
    bytes *= 1024;
#endif
    printf("PEAK %lld\n", bytes);
    return 0;
}
