# Eph

Run commands on NixOS with your usual tools and no direct external network
access. Each invocation has its own IPv4 and IPv6 loopback interface.
Netlink sockets are allowed, so tools such as `ip link` can inspect the
invocation's network namespace.
On Landlock ABI 9+, commands can also connect to Unix sockets created
within the same invocation. The optional Nix relay, filtered systemd proxy
and telemetry service are the only allowed host sockets. On older kernels,
Eph blocks Unix socket creation.

Every command runs in a named session. Writes to `$HOME` and the workspace
persist in that session. Each call gets a fresh `/tmp`.
Each invocation also gets a private `$XDG_RUNTIME_DIR` at `/run/user/<uid>`.
Commands see the host hostname and generally read-only host paths, including
`/sys` and `/run`. If the user's runtime directory is missing, Eph creates
it under a private `/run/user`. `/proc` shows host processes, and
`/dev` provides a minimal set of devices. Visible host sockets still
follow the connection rules above.

**Use Eph to prevent mistakes with trusted commands.** Commands inherit your
environment and can read host files and process information. Each invocation
has a private IPC namespace. Landlock confines process signals to the
invocation and its descendants. Eph requires Landlock ABI 6+ (Linux 6.12+
with Landlock enabled) and refuses to run without signal isolation.

## Try it

From an Eph checkout on NixOS with unprivileged user namespaces enabled:

```sh
nix run .#eph -- session use demo -- python3 --version
```

## Inspect the host

Run ordinary commands through `eph session use check -- …`. The following
distinctions matter when interpreting diagnostics:

- `ps` and `/proc/<pid>/stat` include host processes. Access checks prevent
  following their `root` and `fd` links or reading their `fdinfo`.
- `/sys/class/power_supply` and `/sys/class/drm` expose live host counters
  subject to normal permissions. Eph's private `/dev` lacks the GPU devices
  needed by `nvidia-smi`.
- `ip link` and `/proc/net/dev` describe the invocation's loopback network.
- `journalctl` can inspect journal files the caller can read.
- `systemctl --root=/ is-enabled UNIT` inspects unit files without a bus.

The optional [systemd proxy](#install-with-home-manager) supports
`systemctl list-units`, `is-active`, `is-enabled`, `show` and `status` for
system units. User sessions and the unfiltered host bus remain private.
Without the proxy, tools that query the live manager can misreport a service
as disabled. Check enablement with `--root=/` and distinguish it from
whether a unit is currently running.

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
fails. Each call gets a new `/tmp`, runtime directory and network namespace.
Only one invocation can use a given session at a time. Background processes
can outlive the invocation, so stop them before reusing or removing a session.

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

For system unit inspection on Landlock ABI 9+, import the same NixOS module
and set `services.eph.systemdProxy.enable = true;` and
`services.eph.systemdProxy.clientUser` to your username. This optional
proxy runs as that user. It permits unit listings, lookups, file state and
unit property reads. Properties can include environment values and command
lines. The proxy filters methods and passes replies through unchanged.
`xdg-dbus-proxy` also permits its standard bus operations, including
discovery of visible names.

## Optional host telemetry

Enable the socket in your NixOS configuration and install the updated Eph
package for the same user:

```nix
{
  imports = [ inputs.eph.nixosModules.default ];
  services.eph.telemetry = {
    enable = true;
    clientUser = "alice";
    # nvidia.enable = true; # Optional, see below.
  };
}
```

Run `eph session use check -- eph-telemetry` on Landlock ABI 9+. Each
connection starts an unprivileged collector as `clientUser`. It sends one
JSON object and exits. Clients supply no commands, filenames or options.

- `network` reports cumulative host RX/TX bytes per interface.
- `drm_clients` groups readable GPU descriptors for this user by PCI
  address and client ID. Shared descriptors list multiple PIDs. Engine
  counters (`engine_ns`) are cumulative; compare two snapshots using
  `monotonic_ns` to estimate utilization. Missing or inaccessible devices
  may yield an empty list. `drm_scan_limited` indicates a collection limit.
- `nvidia` is `null` unless explicitly enabled and available. The collector
  skips `nvidia-smi` unless every bound NVIDIA GPU reports `active`. A
  state change during collection can still wake a GPU. Leave this off for
  battery measurements where keeping the GPU asleep matters.

[VM tests](nix/tests/README.md) · [OpenCode plugin](opencode/plugins/eph/README.md)
