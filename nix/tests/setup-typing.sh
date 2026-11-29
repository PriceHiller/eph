#!/bin/sh
set -eu

cd "$(dirname "$0")/../.."

archive=$(nix flake archive --no-update-lock-file --json .)
nixpkgs=$(printf '%s\n' "$archive" | jq -er '.inputs.nixpkgs.path')
driver="$nixpkgs/nixos/lib/test-driver/src/test_driver"
test -f "$driver/py.typed"

if [ ! -x .venv/bin/python ]; then
    uv venv .venv
fi
site_packages=$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
printf '%s\n' "$(dirname "$driver")" >"$site_packages/nixos-test-driver.pth"
printf '%s\n' 'Select .venv/bin/python in your Python language server.'
