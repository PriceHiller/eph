{ config, lib, ... }:
let
  cfg = config.services.eph.nixRelay;
  name = "nix-daemon-relay";
  socket = "/run/${name}/socket";
  daemonSocket = "/nix/var/nix/daemon-socket/socket";
in
{
  options.services.eph.nixRelay = {
    enable = lib.options.mkEnableOption "the local Nix daemon relay for Eph";
    clientUser = lib.options.mkOption {
      type = lib.types.str;
      description = "Local user allowed to connect to the Eph relay socket.";
    };
  };

  config = lib.modules.mkIf cfg.enable {
    users.groups.${name} = { };
    users.users.${name} = {
      isSystemUser = true;
      group = name;
    };
    nix.settings.allowed-users = [ name ];

    systemd.sockets.${name} = {
      description = "Nix daemon relay socket for Eph";
      wantedBy = [ "sockets.target" ];
      listenStreams = [ socket ];
      socketConfig = {
        Accept = false;
        DirectoryMode = "0755";
        SocketUser = cfg.clientUser;
        SocketGroup = "root";
        SocketMode = "0600";
        RemoveOnStop = true;
      };
    };

    systemd.services.${name} = {
      description = "Relay to the Nix daemon as an untrusted user";
      requires = [ "nix-daemon.socket" ];
      after = [ "nix-daemon.socket" ];
      serviceConfig = {
        # Each new upstream connection uses this account, not the client's UID.
        ExecStart = "${config.systemd.package}/lib/systemd/systemd-socket-proxyd --exit-idle-time=5min ${daemonSocket}";
        User = name;
        Group = name;
        CapabilityBoundingSet = "";
        NoNewPrivileges = true;
        PrivateDevices = true;
        PrivateNetwork = true;
        PrivateTmp = true;
        ProtectHome = true;
        ProtectSystem = "strict";
        RestrictAddressFamilies = [ "AF_UNIX" ];
      };
    };
  };
}
