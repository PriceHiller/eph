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

static int allow_relay(int rule_fd, const char *path) {
  int fd = open(path, O_PATH | O_CLOEXEC | O_NOFOLLOW);
  struct stat metadata;
  if (fd < 0 || fstat(fd, &metadata) < 0 || !S_ISSOCK(metadata.st_mode))
    return -1;
  struct landlock_path_beneath_attr relay = {
      .allowed_access = LANDLOCK_ACCESS_FS_RESOLVE_UNIX,
      .parent_fd = fd,
  };
  int result = syscall(SYS_landlock_add_rule, rule_fd,
                       LANDLOCK_RULE_PATH_BENEATH, &relay, 0);
  close(fd);
  return result;
}

int main(int argc, char **argv) {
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
  int command = 1;
  while (command < argc && strcmp(argv[command], "--") != 0)
    ++command;
  if (command + 1 >= argc)
    return 125;

  if (abi < 6) {
    fputs("eph: signal isolation requires Landlock ABI 6 or newer\n", stderr);
    return 125;
  }
  if (abi < 9 && command > 1) {
    fputs("eph: Unix socket isolation requires Landlock ABI 9 or newer\n",
          stderr);
    return 125;
  }

  /* Sockets created within this domain remain accessible without a rule. */
  struct landlock_ruleset_attr ruleset = {
      .handled_access_fs = LANDLOCK_ACCESS_FS_REFER,
      .scoped = LANDLOCK_SCOPE_SIGNAL,
  };
  if (abi >= 9) {
    ruleset.handled_access_fs |= LANDLOCK_ACCESS_FS_RESOLVE_UNIX;
    ruleset.scoped |= LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET;
  }
  int rule_fd =
      (int)syscall(SYS_landlock_create_ruleset, &ruleset, sizeof(ruleset), 0);
  int root_fd = open("/", O_PATH | O_DIRECTORY | O_CLOEXEC);
  if (rule_fd < 0 || root_fd < 0) {
    fputs("eph: cannot initialize the Landlock policy\n", stderr);
    return 125;
  }
  for (int i = 1; i < command; ++i) {
    if (allow_relay(rule_fd, argv[i]) < 0) {
      fprintf(stderr, "eph: cannot allow socket %s\n", argv[i]);
      return 125;
    }
  }

  /* Landlock denies cross-directory renames and hard links by default.
     Leave filesystem write isolation to Bubblewrap's mounts. */
  struct landlock_path_beneath_attr allow_refer = {
      .allowed_access = LANDLOCK_ACCESS_FS_REFER,
      .parent_fd = root_fd,
  };
  if (syscall(SYS_landlock_add_rule, rule_fd, LANDLOCK_RULE_PATH_BENEATH,
              &allow_refer, 0) < 0 ||
      prctl(PR_SET_NO_NEW_PRIVS, 1L, 0L, 0L, 0L) < 0 ||
      syscall(SYS_landlock_restrict_self, rule_fd, 0) < 0) {
    perror("eph: cannot enforce the Landlock policy");
    return 125;
  }
  close(root_fd);
  close(rule_fd);

  execvp(argv[command + 1], &argv[command + 1]);
  perror("eph: cannot start command");
  return 126;
}
