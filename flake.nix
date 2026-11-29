{
  description = "Disposable offline command runner for NixOS and OpenCode";

  inputs.nixpkgs.url = "https://channels.nixos.org/nixos-unstable/nixexprs.tar.zst";

  outputs =
    { self, nixpkgs }:
    let
      forEachSystem = nixpkgs.lib.attrsets.genAttrs [
        "aarch64-linux"
        "x86_64-linux"
      ];
    in
    {
      packages = forEachSystem (
        system:
        let
          eph = nixpkgs.legacyPackages.${system}.callPackage ./nix/package.nix { };
        in
        {
          inherit eph;
          default = eph;
        }
      );
      checks = forEachSystem (system: {
        eph-vm = nixpkgs.legacyPackages.${system}.testers.runNixOSTest (
          import ./nix/vm-test.nix { inherit (self.packages.${system}) eph; }
        );
      });
      overlays.default = final: _prev: { eph = final.callPackage ./nix/package.nix { }; };
      homeManagerModules.default = import ./nix/home-manager.nix;
      nixosModules.default = import ./nix/daemon-relay.nix;
    };
}
