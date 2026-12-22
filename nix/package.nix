{
  bubblewrap,
  lib,
  python3,
  stdenv,
}:

stdenv.mkDerivation {
  pname = "eph";
  version = "0.1.0";
  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../src
      ../opencode/plugins/eph/index.ts
      ../opencode/plugins/eph/package.json
      ../opencode/plugins/eph/run.ts
      ../opencode/plugins/eph/tui.tsx
      ../opencode/skills
    ];
  };

  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 src/restrict.c -o restrict
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall

    mkdir -p "$out/bin" "$out/share"
    install -Dm755 restrict "$out/libexec/restrict"
    ln -s '${lib.meta.getExe bubblewrap}' "$out/libexec/bwrap"
    {
      printf '%s\n' '#!${lib.meta.getExe python3} -I'
      cat src/eph.py
    } > "$out/bin/eph"
    chmod +x "$out/bin/eph"
    {
      printf '%s\n' '#!${lib.meta.getExe python3} -I'
      cat src/telemetry-client.py
    } > "$out/bin/eph-telemetry"
    chmod +x "$out/bin/eph-telemetry"

    cp -r opencode "$out/share/eph"
    ln -s "$out/bin/eph" "$out/share/eph/eph-launcher"

    runHook postInstall
  '';

  meta = {
    description = "Run commands in a disposable, offline workspace on NixOS";
    mainProgram = "eph";
    platforms = [
      "aarch64-linux"
      "x86_64-linux"
    ];
  };
}
