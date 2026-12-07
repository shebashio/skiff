#!/usr/bin/env python3
"""Adds to a pair of SBOMs what Skiff ships but Syft cannot read from the
builds: the guest Linux kernel, and the version of the bundled Docker CLI
(whose binary carries no module version). Both come from the files that pin
them, so the SBOM cannot drift from what is built (standard library only).

    sbom_declared.py [--kernel] [--docker-cli] ROOT CYCLONEDX.json SPDX.json

Each flag says the builds the SBOM describes ship that component.
"""
import json
import re
import sys
from pathlib import Path


def docker_versions(pins):
    """Every Docker CLI version pinned, oldest first: each platform has its
    own pin (Apple Silicon, Intel Mac, Linux, Windows, and the source that
    Windows on ARM builds from), and they need not move together."""
    found = set(re.findall(r'^pub const (?:[A-Z0-9_]+_)?DOCKER_CLI: \(&str, &str\) = \("([0-9][0-9.]*)"', pins, flags=re.M))
    if source := re.search(r'^pub const WIN_ARM64_DOCKER_SRC: DockerSource = DockerSource \{\s*version: "([0-9][0-9.]*)"', pins, flags=re.M):
        found.add(source[1])
    return sorted(found, key=lambda v: tuple(map(int, v.split("."))))


def declared(root, kernel=True, docker=True):
    """What to add, read from the repository at `root`: the kernel and the
    Docker CLI, each only when the builds ship it."""
    items = []
    if kernel:
        found = re.search(r'^KVER="\$\{KVER:-([0-9][0-9.]*)\}"', (root / "guest/kernel/build.sh").read_text(), flags=re.M)
        if not found:
            raise ValueError("the kernel version is no longer where sbom_declared.py reads it")
        v = found[1]
        items.append(
            {"id": "linux-kernel", "name": "linux", "version": v, "type": "operating-system", "license": "GPL-2.0-only",
             "purl": f"pkg:generic/linux@{v}", "cpe": f"cpe:2.3:o:linux:linux_kernel:{v}:*:*:*:*:*:*:*",
             "url": f"https://cdn.kernel.org/pub/linux/kernel/v{v.split('.')[0]}.x/linux-{v}.tar.xz", "from": "guest/kernel/build.sh",
             "about": "The guest kernel, built with Skiff's configuration and patches (guest/kernel)."})
    if docker:
        versions = docker_versions((root / "crates/skiff/src/cli_pins.rs").read_text())
        if not versions:
            raise ValueError("the Docker CLI versions are no longer where sbom_declared.py reads them")
        for v in versions:
            # One version: the plain id. Platforms that differ each get theirs.
            items.append(
                {"id": "docker-cli" if len(versions) == 1 else f"docker-cli-{v}", "name": "docker-cli", "version": v, "type": "application", "license": "Apache-2.0",
                 "purl": f"pkg:golang/github.com/docker/cli@v{v}", "cpe": "",
                 "url": f"https://github.com/docker/cli/tree/v{v}", "from": "crates/skiff/src/cli_pins.rs",
                 "about": "The bundled docker command, an upstream build checked against a pinned SHA-256."})
    return items


def add_cyclonedx(bom, items):
    components = bom.setdefault("components", [])
    have = {c.get("bom-ref") for c in components}
    for item in items:
        ref = f"skiff-declared-{item['id']}"
        if ref in have:
            continue
        component = {"bom-ref": ref, "type": item["type"], "name": item["name"], "version": item["version"], "description": item["about"],
                     "licenses": [{"license": {"id": item["license"]}}], "purl": item["purl"],
                     "externalReferences": [{"type": "distribution", "url": item["url"]}],
                     "properties": [{"name": "skiff:declared-in", "value": item["from"]}]}
        if item["cpe"]:
            component["cpe"] = item["cpe"]
        components.append(component)
    return bom


def add_spdx(doc, items):
    packages = doc.setdefault("packages", [])
    relationships = doc.setdefault("relationships", [])
    have = {p.get("SPDXID") for p in packages}
    # What the document describes (Syft's root package) contains these too.
    root = next((r["relatedSpdxElement"] for r in relationships if r.get("relationshipType") == "DESCRIBES"), "SPDXRef-DOCUMENT")
    for item in items:
        ref = f"SPDXRef-Package-skiff-declared-{item['id']}"
        if ref in have:
            continue
        refs = [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl", "referenceLocator": item["purl"]}]
        if item["cpe"]:
            refs.append({"referenceCategory": "SECURITY", "referenceType": "cpe23Type", "referenceLocator": item["cpe"]})
        packages.append({"name": item["name"], "SPDXID": ref, "versionInfo": item["version"], "supplier": "NOASSERTION", "downloadLocation": item["url"],
                         "filesAnalyzed": False, "licenseConcluded": item["license"], "licenseDeclared": item["license"], "copyrightText": "NOASSERTION",
                         "comment": f"{item['about']} Declared from {item['from']}.", "externalRefs": refs})
        relationships.append({"spdxElementId": root, "relatedSpdxElement": ref, "relationshipType": "CONTAINS" if root != "SPDXRef-DOCUMENT" else "DESCRIBES"})
    return doc


def main():
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    root, cdx, spdx = (Path(a) for a in sys.argv[1:] if not a.startswith("--"))
    items = declared(root, kernel="--kernel" in flags, docker="--docker-cli" in flags)
    for path, add in ((cdx, add_cyclonedx), (spdx, add_spdx)):
        path.write_text(json.dumps(add(json.loads(path.read_text()), items), indent=1) + "\n")
    print("declared: " + (", ".join(f"{i['name']} {i['version']}" for i in items) or "nothing (these builds ship neither)"))


if __name__ == "__main__":
    main()
