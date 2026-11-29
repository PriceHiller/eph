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
`sandboxed-run` skill. The plugin's tool description tells agents when to
prefer Eph; no separate instruction file is required. The module does not replace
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
the managed links. If your OpenCode config lists
`~/.config/opencode/instructions/eph.md` in `instructions`, remove that entry.
The plugin now provides the guidance previously in that file.

## Test

Run the packaged launcher in a NixOS VM (choose the host's system):

```sh
nix build .#checks.x86_64-linux.eph-vm -L
```

The VM checks disposable home and workspace writes, a fresh `/tmp`,
read-only system paths, `PATH` handling, nested user namespaces, and socket
isolation with the Nix relay disabled.

See the [VM test README](nix/tests/README.md) for the test layout,
troubleshooting, and Python language-server setup with `uv`.

Run the integration test with an unwrapped Node executable that supports
TypeScript type stripping, so that Bubblewrap can create its namespaces.

```sh
node --test opencode/plugins/eph/run.test.ts
EPH_TEST_LAUNCHER="$PWD/result/bin/eph" node --test opencode/plugins/eph/run.test.ts
```

### Prototype: whole-filesystem overlays

The launcher uses a read-only root. To check whether the host can
support a disposable overlay of `/` and its ordinary child mounts, run this
from a normal NixOS terminal, **not** from inside Eph:

```sh
python3 -I tests/probe-root-overlay.py "$(command -v bwrap)"
```

Add `--minimal` to test the root overlay and just the child mounts needed for
Python and the home marker, independently of the rest of the mount tree.

The probe runs a fixed check against a throwaway home file and verifies that
its modification and deletion did not reach the host. It does not enable the
Nix relay or a persistent cache. It stops at unsupported mounts rather than
falling back to writable host binds. File mounts, stacked mounts, and
ordinary `noexec` mounts are known limitations of this first probe. It
also rejects automounts without probing their contents.

On Orion, Bubblewrap 0.13.1 mounts a home-directory overlay but fails when
using `/` as the lower layer (`failed to clone lowerpath` in the kernel
log). Linux refuses to clone a lower layer that has locked child mounts.
Mounting the child overlays separately does not remove that restriction
from the original lower layer.

To try a userspace root instead, run the FUSE probe from the host with
`fuse-overlayfs` 1.18 and `fusermount3` available:

```sh
python3 -I tests/probe-fuse-root.py \
  "$(command -v bwrap)" "$(command -v fuse-overlayfs)" "$(command -v fusermount3)"
```

On Orion this reads the host's `/etc/machine-id` file mount, finds tools
through `/run/current-system`, and discards home writes and deletions. It
does not faithfully reproduce the host's synthetic `/bin/sh` entry point.
It is a fixed feasibility check, not a launcher for arbitrary commands.
