#!/bin/bash
# Installs the pinned Syft into DIR (default ~/.local/bin) on a Linux runner,
# checking the download against the digest of the upstream release.
set -euo pipefail
version=1.57.2
case "$(uname -m)" in
  x86_64) arch=amd64 sum=ad92bd3ec1b94a3df01d4d0aec199afa9c42b72e86da436ff5f837914d32706b ;;
  aarch64 | arm64) arch=arm64 sum=8efe605309c98798e1ee0cffdcf8c05ca26819b4cd44c0b03650f1e963e9bdb6 ;;
  *) echo "no pinned Syft for $(uname -m)" >&2; exit 1 ;;
esac
dir=${1:-$HOME/.local/bin}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 3 -o "$tmp/syft.tar.gz" "https://github.com/anchore/syft/releases/download/v$version/syft_${version}_linux_$arch.tar.gz"
echo "$sum  $tmp/syft.tar.gz" | sha256sum --check --quiet
mkdir -p "$dir"
tar -xzf "$tmp/syft.tar.gz" -C "$dir" syft
"$dir/syft" version | grep -F "$version" > /dev/null
