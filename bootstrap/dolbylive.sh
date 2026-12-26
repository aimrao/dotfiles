#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
release=DolbyLive-1.0.0-linux-x86_64
digest=73d7ce1eb88dc1b48134d0bfb379ff9b1a8aeb38e31624c2098b0c58ffc9ff2c
cfg="${XDG_CONFIG_HOME:-$HOME/.config}"
config="$cfg/dolbylive/config"
bin="$HOME/.local/bin/dolbylive"

[[ $(uname -m) == x86_64 ]] || { echo "Skipping DolbyLive (x86_64 only)"; exit 0; }
systemctl --user show-environment >/dev/null
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

if [[ ! -x "$bin" || ! -f "$cfg/systemd/user/dolbylive.service" ]]; then
    curl -fsSL --retry 3 "https://github.com/aimrao/DolbyLive/releases/download/v1.0.0/$release.tar.gz" -o "$tmp/release.tar.gz"
    printf '%s  %s\n' "$digest" "$tmp/release.tar.gz" | sha256sum --check
    tar -xzf "$tmp/release.tar.gz" -C "$tmp"
fi

# DolbyLive rewrites its settings. Keep the tracked template independent.
if [[ ! -e "$config" ]]; then
    install -Dm644 "$root/dolbylive/config" "$config"
fi
if [[ -d "$tmp/$release" ]]; then
    BIN_DIR="$HOME/.local/bin" bash "$tmp/$release/install.sh"
else
    systemctl --user enable --now dolbylive.service
fi
