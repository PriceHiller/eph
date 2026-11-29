# Eph NixOS VM tests

The `eph-vm` flake check boots a NixOS guest and runs the packaged Eph
launcher as an ordinary user, through the same launcher symlink the
OpenCode plugin uses. It checks disposable home and workspace writes, a
fresh `/tmp`, read-only paths outside the overlays, environment inheritance
without overriding the packaged Bubblewrap, nested user namespaces, socket
isolation with the Nix relay disabled, and rejection of an unsafe workspace
before the command starts.

## Run the tests

From the Eph repository root, run the check for your system on a Nix builder
with KVM support:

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
  outside and inside Eph. Each Python test takes the launcher path and
  can run independently as a regular user on a compatible NixOS system,
  for example `python3 nix/tests/guest/namespaces.py /path/to/bin/eph`.
  The socket test assumes the optional Nix relay is disabled. Tests that
  need files create and clean up their own fixtures.
