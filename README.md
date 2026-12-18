# Eph

Run commands on NixOS with your usual tools and no direct external network
access. Each invocation has its own IPv4 and IPv6 loopback interface.
On Landlock ABI 9+, commands can also connect to Unix sockets created
within the same invocation. The optional Nix relay is the only host socket
allowed. On older kernels, Eph blocks Unix socket creation.

Every command runs in a named session. Writes to `$HOME` and the workspace
persist in that session. Each call gets a fresh `/tmp`.
Each invocation also gets a private `$XDG_RUNTIME_DIR` at `/run/user/<uid>`.
Other host paths are generally read-only. **Eph is not a confidentiality
boundary:** commands can read visible host files and inherit your environment.

## Try it

From an Eph checkout on NixOS with unprivileged user namespaces enabled:

```sh
nix run .#eph -- session use demo -- python3 --version
```

## Filesystem sessions

Use the same ID to keep home and workspace changes across commands:

```sh
eph session use experiment -- cmake -S . -B build
eph session use experiment -- cmake --build build
eph session use experiment -- ctest --test-dir build
eph session list
eph session reset experiment
eph session destroy experiment
```

`use` creates the session on first use. Changes persist even when a command
fails. Each call starts fresh processes with a new `/tmp`, runtime directory
and network namespace. Only one command can use a given session at a time.

Sessions belong to the current user and workspace (the nearest Git root
below home or `/`, otherwise the current directory). IDs start with an ASCII
letter or digit and may contain letters, digits, `.`, `_` and `-` (64 characters
maximum).

Session files live under `/var/tmp/eph-<uid>` and are subject to system
temporary-file cleanup. Files changed or deleted in a session can hide later
host edits. `reset` discards those changes and keeps the ID; `destroy` removes
the session. Neither operation writes changes back to the host checkout.

## Install with Home Manager

Add `eph` to your flake, then add this to your Home Manager user configuration:

```nix
{
  imports = [ inputs.eph.homeManagerModules.default ];
  programs.eph.enable = true;
  programs.eph.opencode.enable = true; # optional
}
```

Run `eph session use check -- git status --short` from your project.
In OpenCode, call `eph` with
`{"action":"use","id":"check","argv":["git","status","--short"]}`.
Allow the `eph` action in OpenCode to run it without approval.

For Nix builds inside Eph, the optional NixOS relay requires Landlock ABI 9+.
Import `inputs.eph.nixosModules.default` and set `services.eph.nixRelay.enable`
and `services.eph.nixRelay.clientUser`. Relay writes to the host store persist.

[VM tests](nix/tests/README.md) · [OpenCode plugin](opencode/plugins/eph/README.md)
