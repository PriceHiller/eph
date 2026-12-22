{
  description = "Disposable offline command runner for NixOS and OpenCode";

  inputs = {
    nixpkgs.url = "https://channels.nixos.org/nixos-unstable/nixexprs.tar.zst";
    treefmt-nix.url = "github:numtide/treefmt-nix";
  };

  outputs =
    {
      self,
      nixpkgs,
      treefmt-nix,
    }:
    let
      forEachSystem =
        f:
        nixpkgs.lib.attrsets.genAttrs
          [
            "aarch64-linux"
            "x86_64-linux"
          ]
          (
            system:
            f {
              inherit system;
              pkgs = nixpkgs.legacyPackages.${system};
            }
          );
      treefmtEval = forEachSystem ({ pkgs, ... }: treefmt-nix.lib.evalModule pkgs ./treefmt.nix);
    in
    {
      packages = forEachSystem (
        { pkgs, ... }:
        let
          eph = pkgs.callPackage ./nix/package.nix { };
        in
        {
          inherit eph;
          default = eph;
        }
      );
      checks = forEachSystem (
        { system, pkgs }: {
          eph-vm = pkgs.testers.runNixOSTest (
            import ./nix/vm-test.nix { inherit (self.packages.${system}) eph; }
          );
          formatting = treefmtEval.${system}.config.build.check self;
        }
      );
      overlays.default = final: _prev: { eph = final.callPackage ./nix/package.nix { }; };
      homeManagerModules.default = import ./nix/home-manager.nix;
      nixosModules.default = {
        imports = [
          ./nix/daemon-relay.nix
          ./nix/systemd-proxy.nix
          ./nix/telemetry.nix
        ];
      };
      formatter = forEachSystem ({ system, ... }: treefmtEval.${system}.config.build.wrapper);
    };
}
