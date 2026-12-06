#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
struct buf {
    unsigned char *data;
    size_t len, cap;
};

static int buf_add(struct buf *b, const void *p, size_t n) {
    unsigned char *grown;
    size_t cap = b->cap ? b->cap : 4096;
    if (n == 0) return 0;
    if (b->len + n > b->cap) {
        while (cap < b->len + n) cap *= 2;
        grown = realloc(b->data, cap);
        if (grown == NULL) return -1;
        b->data = grown;
        b->cap = cap;
    }
    memcpy(b->data + b->len, p, n);
    b->len += n;
    return 0;
}

static int write_all(int fd, const void *p, size_t n) {
    const unsigned char *c = p;
    while (n > 0) {
        ssize_t w = write(fd, c, n);
        if (w < 0 && errno == EINTR) continue;
        if (w < 0) return -1;
        c += w;
        n -= (size_t)w;
    }
    return 0;
}

static int read_all(int fd, struct buf *b) {
    unsigned char chunk[65536];
    for (;;) {
        ssize_t got = read(fd, chunk, sizeof chunk);
        if (got < 0 && errno == EINTR) continue;
        if (got < 0) return -1;
        if (got == 0) return 0;
        if (buf_add(b, chunk, (size_t)got) != 0) return -1;
    }
}

static int close_fd(int fd) { return close(fd) == 0 ? 0 : -1; }

static int send_section(int fd, const void *data, size_t size) {
    unsigned char head[4];
    if (size > 0xFFFFFFFFu) return -1;
    head[0] = (unsigned char)((size >> 24) & 0xFFu);
    head[1] = (unsigned char)((size >> 16) & 0xFFu);
    head[2] = (unsigned char)((size >> 8) & 0xFFu);
    head[3] = (unsigned char)(size & 0xFFu);
    if (write_all(fd, head, sizeof head) != 0) return -1;
    return write_all(fd, data, size);
}

static int environment_block(struct buf *b) {
    for (size_t i = 0; environ != NULL && environ[i] != NULL; i++) {
        if (i > 0 && buf_add(b, "", 1) != 0) return -1;
        if (buf_add(b, environ[i], strlen(environ[i])) != 0) return -1;
    }
    return 0;
}

static int connect_socket(const char *path) {
    struct sockaddr_un addr;
    int fd;
    if (strlen(path) >= sizeof addr.sun_path) return -1;
    fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    memset(&addr, 0, sizeof addr);
    addr.sun_family = AF_UNIX;
    memcpy(addr.sun_path, path, strlen(path));
    if (connect(fd, (struct sockaddr *)&addr, sizeof addr) != 0) {
        close_fd(fd); return -1;
    }
    return fd;
}

static int exchange(const char *path, const char *event, const struct buf *in, struct buf *reply) {
    char cwd[4096];
    struct buf env = {NULL, 0, 0};
    int fd = connect_socket(path);
    int ok = -1;
    if (fd < 0) return -1;
    if (getcwd(cwd, sizeof cwd) != NULL && environment_block(&env) == 0
        && send_section(fd, event, strlen(event)) == 0
        && send_section(fd, cwd, strlen(cwd)) == 0
        && send_section(fd, env.data, env.len) == 0
        && send_section(fd, in->data, in->len) == 0
        && shutdown(fd, SHUT_WR) == 0 && read_all(fd, reply) == 0) {
        ok = 0;
    }
    free(env.data);
    return close_fd(fd) == 0 ? ok : -1;
}

static int run_fallback(char **argv, const struct buf *in) {
    int fds[2], status = 0;
    struct sigaction ignore;
    pid_t pid;
    if (pipe(fds) != 0) return 1;
    pid = fork();
    if (pid < 0) {
        close_fd(fds[0]); close_fd(fds[1]);
        return 1;
    }
    if (pid == 0) {
        if (dup2(fds[0], STDIN_FILENO) < 0 || close_fd(fds[0]) != 0 || close_fd(fds[1]) != 0
            || signal(SIGPIPE, SIG_DFL) == SIG_ERR) _exit(127);
        execvp(argv[0], argv);
        _exit(127);
    }
    if (close_fd(fds[0]) != 0) return 1;
    memset(&ignore, 0, sizeof ignore);
    ignore.sa_handler = SIG_IGN;
    if (sigaction(SIGPIPE, &ignore, NULL) != 0) return 1;
    (void)write_all(fds[1], in->data, in->len);
    if (close_fd(fds[1]) != 0) return 1;
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR) return 1;
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

static int frame_body(const struct buf *reply, size_t *body_len) {
    if (reply->len < 5) return -1;
    *body_len = ((size_t)reply->data[1] << 24) | ((size_t)reply->data[2] << 16)
              | ((size_t)reply->data[3] << 8) | (size_t)reply->data[4];
    return reply->len - 5 == *body_len ? 0 : -1;
}

int main(int argc, char **argv) {
    struct buf in = {NULL, 0, 0}, reply = {NULL, 0, 0};
    size_t body_len = 0;
    int code;
    if (signal(SIGPIPE, SIG_IGN) == SIG_ERR) return 1;
    if (argc < 5 || strcmp(argv[3], "--") != 0) {
        if (fputs("usage: qg-client <socket> <event> -- <fallback argv...>\n", stderr) == EOF) return 1;
        return 2;
    }
    if (read_all(STDIN_FILENO, &in) != 0) {
        free(in.data);
        return 1;
    }
    if (exchange(argv[1], argv[2], &in, &reply) == 0 && frame_body(&reply, &body_len) == 0) {
        code = write_all(STDOUT_FILENO, reply.data + 5, body_len) == 0 ? reply.data[0] : 1;
    } else {
        code = run_fallback(argv + 4, &in);
    }
    free(in.data);
    free(reply.data);
    return code;
}
