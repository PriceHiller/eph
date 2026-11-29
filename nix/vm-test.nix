{ eph }:
{
  name = "eph";

  nodes.machine =
    { pkgs, ... }:
    {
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
  '';
}
