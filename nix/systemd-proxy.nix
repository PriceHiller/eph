{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.services.eph.systemdProxy;
  manager = "org.freedesktop.systemd1";
  path = "/org/freedesktop/systemd1";
  proxy = lib.meta.getExe' pkgs.xdg-dbus-proxy "xdg-dbus-proxy";
  calls = [
    "${manager}.Manager.ListUnits@${path}"
    "${manager}.Manager.ListUnitsFiltered@${path}"
    "${manager}.Manager.ListUnitsByPatterns@${path}"
    "${manager}.Manager.GetUnit@${path}"
    "${manager}.Manager.GetUnitFileState@${path}"
    "org.freedesktop.DBus.Properties.Get@${path}/unit/*"
    "org.freedesktop.DBus.Properties.GetAll@${path}/unit/*"
  ];
in
{
  options.services.eph.systemdProxy = {
    enable = lib.options.mkEnableOption "filtered systemd queries from Eph";
    clientUser = lib.options.mkOption {
      type = lib.types.str;
      description = "Unprivileged local user allowed to inspect system units.";
    };
  };

  config = lib.modules.mkIf cfg.enable {
    systemd.services.eph-systemd-proxy = {
      description = "Filtered systemd queries for Eph";
      wantedBy = [ "multi-user.target" ];
      after = [ "dbus.socket" ];
      serviceConfig = {
        ExecStart = lib.strings.concatStringsSep " " (
          [
            proxy
            "unix:path=/run/dbus/system_bus_socket"
            "/run/eph-systemd-proxy/bus"
            "--filter"
          ]
          ++ map (call: "--call=${manager}=${call}") calls
        );
        User = cfg.clientUser;
        RuntimeDirectory = "eph-systemd-proxy";
        RuntimeDirectoryMode = "0700";
        Restart = "on-failure";
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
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
