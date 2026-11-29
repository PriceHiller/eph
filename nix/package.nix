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
      ../opencode/AGENTS.md
      ../opencode/plugins/eph/index.js
      ../opencode/plugins/eph/package.json
      ../opencode/plugins/eph/run.js
      ../opencode/skills
    ];
  };

  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 src/allow-nix-relay.c -o allow-nix-relay
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall

    mkdir -p "$out/bin" "$out/share"
    install -Dm755 allow-nix-relay "$out/libexec/allow-nix-relay"
    substitute src/eph "$out/bin/eph" \
      --replace-fail '@python@' '${lib.meta.getExe python3}' \
      --replace-fail '@bwrap@' '${lib.meta.getExe bubblewrap}' \
      --replace-fail '@allowNixRelay@' "$out/libexec/allow-nix-relay"
    chmod +x "$out/bin/eph"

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
