#!/usr/bin/env python3
"""Adds to a pair of SBOMs what Skiff ships but Syft cannot read from the
builds: the guest Linux kernel, and the version of the bundled Docker CLI
(whose binary carries no module version). Both come from the files that pin
them, so the SBOM cannot drift from what is built (standard library only).

    sbom_declared.py ROOT CYCLONEDX.json SPDX.json
"""
import json
import re
import sys
from pathlib import Path


def declared(root):
    """What to add, read from the repository at `root`."""
    kernel = re.search(r'^KVER="\$\{KVER:-([0-9][0-9.]*)\}"', (root / "guest/kernel/build.sh").read_text(), flags=re.M)
    docker = re.search(r'^pub const DOCKER_CLI: \(&str, &str\) = \("([0-9][0-9.]*)"', (root / "crates/skiff/src/cli_pins.rs").read_text(), flags=re.M)
    if not kernel or not docker:
        raise ValueError("the kernel or Docker CLI version is no longer where sbom_declared.py reads it")
    return [
        {"id": "linux-kernel", "name": "linux", "version": kernel[1], "type": "operating-system", "license": "GPL-2.0-only",
         "purl": f"pkg:generic/linux@{kernel[1]}", "cpe": f"cpe:2.3:o:linux:linux_kernel:{kernel[1]}:*:*:*:*:*:*:*",
         "url": f"https://cdn.kernel.org/pub/linux/kernel/v{kernel[1].split('.')[0]}.x/linux-{kernel[1]}.tar.xz", "from": "guest/kernel/build.sh",
         "about": "The guest kernel, built with Skiff's configuration and patches (guest/kernel)."},
        {"id": "docker-cli", "name": "docker-cli", "version": docker[1], "type": "application", "license": "Apache-2.0",
         "purl": f"pkg:golang/github.com/docker/cli@v{docker[1]}", "cpe": "",
         "url": f"https://github.com/docker/cli/tree/v{docker[1]}", "from": "crates/skiff/src/cli_pins.rs",
         "about": "The bundled docker command, an upstream build checked against a pinned SHA-256."},
    ]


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
    root, cdx, spdx = map(Path, sys.argv[1:4])
    items = declared(root)
    for path, add in ((cdx, add_cyclonedx), (spdx, add_spdx)):
        path.write_text(json.dumps(add(json.loads(path.read_text()), items), indent=1) + "\n")
    print("declared: " + ", ".join(f"{i['name']} {i['version']}" for i in items))


if __name__ == "__main__":
    main()
