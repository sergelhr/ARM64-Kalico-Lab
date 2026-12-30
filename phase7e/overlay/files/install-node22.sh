#!/usr/bin/env bash
# Official ARM64 archive; isolated from existing Debian Node installation.
set -Eeuo pipefail
[[ $EUID -eq 0 && "$(dpkg --print-architecture)" == arm64 ]]
version=22.24.0
prefix=/opt/ratos-kalico-node-v22.24.0
sha=2c80687029b236cb3db838be270e061391b6cee0bf32ac9aa303a3f15c405152
if [[ -d "$prefix" && ! -L "$prefix" ]]; then
    [[ "$("$prefix/bin/node" --version)" == "v$version" && "$(PATH="$prefix/bin:/usr/bin:/bin" "$prefix/bin/pnpm" --version)" == 9.14.2 ]]
    exit 0
fi
[[ ! -e "$prefix" && ! -L "$prefix" ]]
work=$(mktemp -d /opt/.ratos-node22.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
curl -fL --retry 3 --max-time 300 "https://nodejs.org/dist/v$version/node-v$version-linux-arm64.tar.xz" -o "$work/node.tar.xz"
printf '%s  %s\n' "$sha" "$work/node.tar.xz" | sha256sum -c -
mkdir "$work/node"
tar -xJf "$work/node.tar.xz" -C "$work/node" --strip-components=1 --no-same-owner
# Use the downloaded Node, not the Debian version.
export PATH="$work/node/bin:/usr/local/bin:/usr/bin:/bin"
[[ "$(node --version)" == "v$version" ]]
npm install --global --prefix "$work/node" --ignore-scripts pnpm@9.14.2
[[ "$(pnpm --version)" == 9.14.2 ]]
chown -R root:root "$work/node"
chmod -R go-w "$work/node"
mv -T "$work/node" "$prefix"
echo "Installed Node v$version for RatOS Configurator only"
