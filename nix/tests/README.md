# Eph NixOS VM tests

The `eph-vm` flake check boots a NixOS guest and runs the packaged Eph
launcher as an ordinary user, through the same launcher symlink the
OpenCode plugin uses. It checks isolated home and workspace writes, a
fresh `/tmp`, workspace-scoped session reuse and cleanup, read-only paths
outside the overlays, environment inheritance
without overriding the packaged Bubblewrap, visible PIDs, scoped signals, private IPC,
read-only host `/proc`, nested user namespaces, socket
isolation with the Nix relay disabled, and rejection of an unsafe workspace
before the command starts. The VM uses the latest kernel in the pinned
package set to exercise Landlock's Unix socket restrictions. It tests
systemd queries through the proxy, blocked operations and offline inspection
after the proxy stops. It also compares host network counters with the
private network inside Eph, checks telemetry socket activation and removal,
and uses fixtures for DRM client accounting and NVIDIA power state checks.

## Run the tests

From the Eph repository root, run the check for your system. KVM is optional;
QEMU can fall back to software emulation.

```sh
nix build --no-link -L .#checks.x86_64-linux.eph-vm
# On an ARM64 Linux builder:
nix build --no-link -L .#checks.aarch64-linux.eph-vm
```

The check does not activate any configuration on your machine. Local
Git-backed flakes only see tracked files. If you're working on new test
files that haven't been added to Git yet, use an explicit path reference:

```sh
nix build --no-link -L "path:$PWD#checks.x86_64-linux.eph-vm"
```

## How the test is organized

- [`../vm-test.nix`](../vm-test.nix) configures the VM, makes the guest
  scripts available in its Nix store, and passes the packaged launcher path
  to the Python test driver.
- [`vm.py`](vm.py) orchestrates the subtests. The VM driver accepts shell
  command strings, so this file uses `shlex.join` to quote arguments at
  that boundary rather than embedding the test bodies in those strings.
- [`guest/`](guest/) contains the scripts that run inside the VM, both
  outside and inside Eph. Most Python tests take the launcher path and
  can run independently as a regular user on a compatible NixOS system,
  for example `python3 nix/tests/guest/namespaces.py /path/to/bin/eph`.
  The socket test assumes the optional Nix relay is disabled. Run the
  systemd proxy test only in the disposable VM: it checks that service
  management requests are denied. Tests that
  need files create and clean up their own fixtures.

## Set up Python editor support

With `nix`, `jq`, and `uv` on `PATH`, run this from the Eph repository root:

```sh
sh nix/tests/setup-typing.sh
```

Select `.venv/bin/python` as the Python interpreter for the Eph workspace
in your language server. The setup script:

1. Uses `nix flake archive` to locate the nixpkgs source pinned by
   `flake.lock`, without updating the lock file.
2. Creates a local `.venv` with `uv` if one doesn't already exist.
3. Writes a `.pth` file into the environment's `site-packages` pointing to
   the NixOS test driver's typed Python source.

There is no separate stub package to download. `vm.py` imports the driver's
real type under `TYPE_CHECKING`; the NixOS runner supplies the actual driver
objects at runtime. The virtual environment is only for editor support:
it does not install the driver's runtime dependencies, and it is not
needed to run the VM check.

Rerun the setup after updating `flake.lock` or if the referenced nixpkgs
source is removed by Nix garbage collection.
