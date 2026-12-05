#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/landlock.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    long abi = syscall(SYS_landlock_create_ruleset, NULL, 0,
                       LANDLOCK_CREATE_RULESET_VERSION);
    if (argc == 2 && strcmp(argv[1], "--supported") == 0) {
        if (abi >= 0)
            return abi >= 9 ? 0 : 1;
        if (errno == ENOSYS || errno == EOPNOTSUPP)
            return 1;
        perror("eph: cannot query Landlock ABI");
        return 125;
    }
    if (argc < 3)
        return 125;

    if (abi < 9) {
        fputs("eph: Nix relay access requires Landlock ABI 9 or newer\n", stderr);
        return 125;
    }

    struct landlock_ruleset_attr ruleset = {
        .handled_access_fs = LANDLOCK_ACCESS_FS_RESOLVE_UNIX |
                             LANDLOCK_ACCESS_FS_REFER,
        .scoped = LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET,
    };
    int rule_fd = (int)syscall(SYS_landlock_create_ruleset, &ruleset,
                                sizeof(ruleset), 0);
    int root_fd = open("/", O_PATH | O_DIRECTORY | O_CLOEXEC);
    int socket_fd = open(argv[1], O_PATH | O_CLOEXEC | O_NOFOLLOW);
    struct stat socket_stat;
    if (rule_fd < 0 || root_fd < 0 || socket_fd < 0 ||
        fstat(socket_fd, &socket_stat) < 0 || !S_ISSOCK(socket_stat.st_mode)) {
        fputs("eph: cannot initialize the Nix relay socket policy\n", stderr);
        return 125;
    }

    /* Landlock denies cross-directory renames and hard links by default.
       Leave filesystem write isolation to Bubblewrap's mounts. */
    struct landlock_path_beneath_attr allow_refer = {
        .allowed_access = LANDLOCK_ACCESS_FS_REFER,
        .parent_fd = root_fd,
    };
    struct landlock_path_beneath_attr allow_relay = {
        .allowed_access = LANDLOCK_ACCESS_FS_RESOLVE_UNIX,
        .parent_fd = socket_fd,
    };
    if (syscall(SYS_landlock_add_rule, rule_fd, LANDLOCK_RULE_PATH_BENEATH,
                &allow_refer, 0) < 0 ||
        syscall(SYS_landlock_add_rule, rule_fd, LANDLOCK_RULE_PATH_BENEATH,
                &allow_relay, 0) < 0 ||
        prctl(PR_SET_NO_NEW_PRIVS, 1L, 0L, 0L, 0L) < 0 ||
        syscall(SYS_landlock_restrict_self, rule_fd, 0) < 0) {
        perror("eph: cannot enforce the Nix relay socket policy");
        return 125;
    }
    close(socket_fd);
    close(root_fd);
    close(rule_fd);

    execvp(argv[2], &argv[2]);
    perror("eph: cannot start command");
    return 126;
}
