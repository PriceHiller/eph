{
  description = "Disposable offline command runner for NixOS and OpenCode";

  inputs.nixpkgs.url = "https://channels.nixos.org/nixos-unstable/nixexprs.tar.zst";

  outputs =
    { nixpkgs, ... }:
    {
      packages = nixpkgs.lib.attrsets.genAttrs [ "aarch64-linux" "x86_64-linux" ] (
        system:
        let
          eph = nixpkgs.legacyPackages.${system}.callPackage ./nix/package.nix { };
        in
        {
          inherit eph;
          default = eph;
        }
      );
      overlays.default = final: _prev: { eph = final.callPackage ./nix/package.nix { }; };
      homeManagerModules.default = import ./nix/home-manager.nix;
      nixosModules.default = import ./nix/daemon-relay.nix;
    };
}
