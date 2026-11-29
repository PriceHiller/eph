{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.eph;
  integration = "${cfg.package}/share/eph";
in
{
  options.programs.eph = {
    enable = lib.options.mkEnableOption "the Eph command runner";
    package = lib.options.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ./package.nix { };
      description = "The Eph package to install.";
    };
    opencode.enable = lib.options.mkEnableOption "the Eph OpenCode plugin, skill, and instruction file";
  };

  config = lib.modules.mkIf cfg.enable {
    home.packages = [ cfg.package ];
    xdg.configFile = lib.modules.mkIf cfg.opencode.enable {
      "opencode/plugins/eph".source = "${integration}/plugins/eph";
      "opencode/eph-launcher".source = "${integration}/eph-launcher";
      "opencode/skills/sandboxed-run".source = "${integration}/skills/sandboxed-run";
      "opencode/instructions/eph.md".source = "${integration}/AGENTS.md";
    };
  };
}
