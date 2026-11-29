# Eph

Run a command against a disposable copy-on-write view of a workspace on
NixOS. Eph uses the host toolchain without giving the command direct network
access. Workspace writes are discarded when the command exits.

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
From a workspace, `eph nix store info` should report `Trusted: 0`.
On older kernels or without the relay, Eph keeps socket creation blocked.
Host store writes and any daemon-side uploads are not disposable.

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
