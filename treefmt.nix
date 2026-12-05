# treefmt.nix
{ pkgs, ... }:
{
  projectRootFile = "flake.nix";
  programs.nixfmt.enable = true;
  programs.black.enable = true;
  programs.ruff-format.enable = true;
  programs.clang-format.enable = true;
  programs.prettier.enable = true;
}
