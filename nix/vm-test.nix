{ eph }:
{
  name = "eph";

  # The Forgejo runner can use QEMU software emulation without KVM.
  requiredFeatures.kvm = false;

  nodes.machine =
    { pkgs, ... }:
    {
      imports = [
        ./systemd-proxy.nix
        ./telemetry.nix
      ];
      # Exercise Landlock ABI 9+ instead of skipping the Unix socket checks.
      boot.kernelPackages = pkgs.linuxPackages_latest;
      services.eph.systemdProxy = {
        enable = true;
        clientUser = "eph-test";
      };
      services.eph.telemetry = {
        enable = true;
        clientUser = "eph-test";
      };
      virtualisation.additionalPaths = [ ./tests/guest ];
      environment.systemPackages = [
        eph
        pkgs.python3
        pkgs.util-linux
      ];
      users.users.eph-test = {
        isNormalUser = true;
        home = "/home/eph-test";
      };
    };

  testScript = builtins.readFile ./tests/vm.py + ''

    check_eph(machine, subtest, "${eph}/share/eph/eph-launcher", "${./tests/guest}")
    with subtest("telemetry collector fixtures"):
        machine.succeed("runuser -u eph-test -- python3 ${./tests/guest}/metrics.py ${../src/telemetry.py}")
  '';
}
