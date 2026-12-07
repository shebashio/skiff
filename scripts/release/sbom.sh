#!/bin/bash
# Writes a software bill of materials for the builds in DIST, in CycloneDX
# and SPDX (both JSON):
#
#     sbom.sh DIST VERSION [NAME]     ->  DIST/NAME.cdx.json, DIST/NAME.spdx.json
#
# NAME defaults to Skiff-VERSION. Run from the repository root, with Cargo.lock
# stamped with VERSION if the builds were.
#
# What is listed: every crate in Cargo.lock (all platforms' dependencies, so
# a superset of any one build's; the guest's initramfs is one of them,
# skiff-init, and nothing else); what Syft finds inside the packaged builds,
# which is the bundled Compose and Buildx with their Go modules; and, from
# the files that pin them (sbom_declared.py), the guest Linux kernel and the
# bundled Docker CLI, which Syft cannot identify. DEB, macOS and Windows
# archives are unpacked for the scan; RPM, DMG and MSI carry the same files.
# What is not listed: anything Skiff downloads when it is first used rather
# than ships.
set -euo pipefail
dist=${1:?usage: sbom.sh DIST VERSION [NAME]}
version=${2:?usage: sbom.sh DIST VERSION [NAME]}
name=${3:-Skiff-$version}
test -f Cargo.lock
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp Cargo.lock "$stage/"
shopt -s nullglob
for f in "$dist"/*.deb; do
  dpkg-deb -x "$f" "$stage/$(basename "$f")"
done
for f in "$dist"/*.tar.gz; do
  mkdir "$stage/$(basename "$f")"
  tar -xzf "$f" -C "$stage/$(basename "$f")"
done
for f in "$dist"/*.zip; do
  unzip -q "$f" -d "$stage/$(basename "$f")"
done
syft scan "dir:$stage" --quiet --source-name skiff --source-version "$version" \
  -o "cyclonedx-json=$dist/$name.cdx.json" -o "spdx-json=$dist/$name.spdx.json"
# What Syft cannot read from the builds: the guest kernel, and the Docker
# CLI's version. Each is declared only when these builds ship it: the native
# test archives hold neither.
declare=()
if find "$stage" -type f \( -path '*/guest/Image' -o -path '*/guest/bzImage' \) -print -quit | grep -q .; then declare+=(--kernel); fi
if find "$stage" -type f \( -name docker -o -name docker.exe \) -print -quit | grep -q .; then declare+=(--docker-cli); fi
python3 "$(dirname "$0")/sbom_declared.py" ${declare[@]+"${declare[@]}"} . "$dist/$name.cdx.json" "$dist/$name.spdx.json"
# Both must hold the lockfile's crates, or the scan read nothing.
python3 - "$dist/$name.cdx.json" "$dist/$name.spdx.json" <<'PY'
import json, sys
cdx, spdx = (json.load(open(p)) for p in sys.argv[1:3])
crates = sum(1 for line in open("Cargo.lock") if line.startswith("name = "))
assert cdx["bomFormat"] == "CycloneDX" and len(cdx.get("components", [])) >= crates, "CycloneDX SBOM is missing crates"
assert spdx["spdxVersion"].startswith("SPDX-") and len(spdx.get("packages", [])) >= crates, "SPDX SBOM is missing crates"
print(f"SBOM: {len(cdx['components'])} components (CycloneDX {cdx['specVersion']}), {len(spdx['packages'])} packages ({spdx['spdxVersion']})")
PY
