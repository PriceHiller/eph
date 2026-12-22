{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.services.eph.telemetry;
  nvidia = cfg.nvidia.enable && config.hardware.nvidia.enabled;
  smi = lib.meta.getExe' config.hardware.nvidia.package "nvidia-smi";
in
{
  options.services.eph.telemetry = {
    enable = lib.options.mkEnableOption "on-demand host telemetry for Eph";
    clientUser = lib.options.mkOption {
      type = lib.types.str;
      description = "Unprivileged user who owns the socket and runs the collector.";
    };
    nvidia.enable = lib.options.mkEnableOption "querying active GPUs with nvidia-smi";
  };

  config = lib.modules.mkIf cfg.enable {
    assertions = [
      {
        assertion = config.users.users.${cfg.clientUser}.isNormalUser or false;
        message = "services.eph.telemetry.clientUser must name a normal NixOS user.";
      }
    ];
    systemd.sockets.eph-telemetry = {
      wantedBy = [ "sockets.target" ];
      listenStreams = [ "/run/eph-telemetry/socket" ];
      socketConfig = {
        Accept = true;
        SocketUser = cfg.clientUser;
        SocketMode = "0600";
        MaxConnections = 4;
        RemoveOnStop = true;
      };
    };

    # Each connection gets one snapshot. No requests, paths or arguments
    # from the client are interpreted by the host.
    systemd.services."eph-telemetry@" = {
      description = "Eph host telemetry snapshot";
      serviceConfig = {
        ExecStart =
          "${lib.meta.getExe pkgs.python3} -I ${../src/telemetry.py}"
          + lib.strings.optionalString nvidia " ${smi}";
        User = cfg.clientUser;
        StandardInput = "socket";
        StandardOutput = "socket";
        StandardError = "journal";
        RuntimeMaxSec = "6s";
        TimeoutStopSec = "1s";
        MemoryMax = "128M";
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        PrivateDevices = !nvidia;
        PrivateTmp = true;
        ProtectHome = true;
        ProtectSystem = "strict";
        # /proc/net/dev needs the host network namespace.
        RestrictAddressFamilies = [ "AF_UNIX" ];
      };
    };
  };
}
