# Eph

Run commands on NixOS with your usual tools and no direct external network
access. Each invocation has its own IPv4 and IPv6 loopback interface.
On Landlock ABI 9+, commands can also connect to Unix sockets created
within the same invocation. The optional Nix relay is the only host socket
allowed. On older kernels, Eph blocks Unix socket creation.

Writes to `$HOME`, the current workspace, and a fresh `/tmp` are discarded.
Each invocation also gets a private `$XDG_RUNTIME_DIR` at `/run/user/<uid>`.
Other host paths are generally read-only. **Eph is not a confidentiality
boundary:** commands can read visible host files and inherit your environment.

## Try it

From an Eph checkout on NixOS with unprivileged user namespaces enabled:

```sh
nix run .#eph -- python3 --version
```

## Install with Home Manager

Add `eph` to your flake, then add this to your Home Manager user configuration:

```nix
{
  imports = [ inputs.eph.homeManagerModules.default ];
  programs.eph.enable = true;
  programs.eph.opencode.enable = true; # optional
}
```

Run `eph <command> [args...]` from your project. In OpenCode, use the `eph`
tool with an argument array, e.g. `{"argv":["git","status","--short"]}`.
Allow the `eph` action in OpenCode to run it without approval.

For Nix builds inside Eph, the optional NixOS relay requires Landlock ABI 9+.
Import `inputs.eph.nixosModules.default` and set `services.eph.nixRelay.enable`
and `services.eph.nixRelay.clientUser`. Relay writes to the host store persist.

[VM tests](nix/tests/README.md) · [OpenCode plugin](opencode/plugins/eph/README.md)
