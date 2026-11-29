# Running commands

- Use the dedicated `eph` tool by default for local checks, tests, builds, and
  formatting previews. Pass an argument array; don't invoke `eph` through the
  host shell.
- Use the normal edit tools for intentional changes. If a command needs direct
  network access or persistent host writes, request approval through the host
  shell. Never retry outside `eph` automatically.
