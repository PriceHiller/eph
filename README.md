# Eph

Run a command on NixOS with the host toolchain and no direct network access.
Eph presents the host filesystem read-only, with disposable copy-on-write
overlays for `$HOME` and for the workspace if it is outside `$HOME`. It gives
each invocation a fresh `/tmp`; a workspace under host `/tmp` is overlaid at
its original path inside that fresh directory. If an overlay fails, Eph
does not run the command.

Eph protects against accidental writes, not disclosure. Commands can read
host files the user can read, including files outside the workspace. Writes
outside the overlays and `/tmp` generally fail; copy inputs into `/tmp` if a
test needs a writable copy. Commands inherit the caller's environment (the
OpenCode server's environment when invoked through the plugin), including
any secrets it contains. Eph sets `HOME`, `USER`, `LOGNAME`, and `TMPDIR`
for the sandbox and sets `NIX_REMOTE=daemon` when the optional relay is in
use. It replaces `/proc`, `/dev`, `/sys`, and `/run` with
sandbox-local views and recreates the NixOS `/run/current-system` link.

```sh
nix build .#eph
cd ~/Projects/Git/Eph
./result/bin/eph python3 -c 'print("Hello from eph")'
```

## Install from a NixOS flake

Add Eph as an input. The local path works on machines that can read this
checkout; use a Git flake URL when sharing the configuration across machines.
After changing the URL or refreshing the checkout, update the `eph` input
in the consuming flake's lock file.

```nix
inputs.eph = {
  url = "path:/home/price/Projects/Git/Eph";
  inputs.nixpkgs.follows = "nixpkgs";
};
```

Add the Home Manager module to the user's imports:

```nix
home-manager.users.price = {
  imports = [ inputs.eph.homeManagerModules.default ];
  programs.eph = {
    enable = true;
    opencode.enable = true;
  };
};
```

This installs the launcher and, when enabled, the OpenCode plugin and
`sandboxed-run` skill. It also installs `~/.config/opencode/instructions/eph.md`.
Add that file to the `instructions` array in your global OpenCode config:

```jsonc
{
  "instructions": ["~/.config/opencode/instructions/eph.md"]
}
```

Merge this into your existing config. The module does not replace
`opencode.json`, `AGENTS.md`, or any permission rules. To make Eph the
no-prompt path, allow the `eph` action and keep direct host shell and edit
actions approval-gated.

### Optional Nix relay

Import the NixOS module at the system level:

```nix
{
  imports = [ inputs.eph.nixosModules.default ];
  services.eph.nixRelay = {
    enable = true;
    clientUser = "price";
  };
}
```

The relay connects to the daemon as a dedicated account in `allowed-users`,
not `trusted-users`. It does not change daemon build hooks or cache policy.
Eph uses it automatically on Landlock ABI 9 or newer when the socket exists.
From a workspace, `eph nix --extra-experimental-features nix-command store info`
should report `Trusted: 0`. Eph does not override the caller's `NIX_CONFIG`.
On older kernels or without the relay, Eph keeps socket creation blocked.
Host store writes and any daemon-side uploads are not disposable.

Eph allows nested user namespaces so commands can run tools that create
their own namespaces. The host still needs to permit unprivileged user
namespaces.

### Migrating Orion

Remove the old local `pkgs.eph` definition, Orion-specific relay module and
enable setting, and the Home Manager `opencode/eph-launcher` declaration after
adding their replacements. The new relay keeps the same account, unit names,
and socket path. Before activating Home Manager, back up the existing manual
`plugins/eph` and `skills/sandboxed-run` directories so they don't conflict with
the managed links. Once the new instruction file is in use, remove the old
Eph guidance from the global `AGENTS.md` to avoid duplicate instructions.

## Test

Run the integration test with an unwrapped Node executable that supports
TypeScript type stripping, so that Bubblewrap can create its namespaces.

```sh
node --test opencode/plugins/eph/run.test.ts
EPH_TEST_LAUNCHER="$PWD/result/bin/eph" node --test opencode/plugins/eph/run.test.ts
```
