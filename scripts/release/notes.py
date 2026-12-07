#!/usr/bin/env python3
"""Release notes (standard library only).

What a release says about itself is written by a person, for the people who
use Skiff, in docs/release-notes/<version>.md, and reviewed like any other
change. The same file is the "What's new" the app shows before an update and
the top of the GitHub release page. Nothing is copied from pull requests or
issues: the only text taken from history is each commit's one-line subject,
escaped, in a list of every change.

    notes.py path VERSION                the notes file for a release, or an error
    notes.py latest                      the newest release's notes file
    notes.py check [FILE...]             validate notes files (all of them by default)
    notes.py commits VERSION REPOSITORY  "Every change", from git history
"""
import argparse
import html
import re
import subprocess
import sys
from pathlib import Path

from artifacts import version_of

ROOT = Path(__file__).resolve().parents[2]
NOTES = ROOT / "docs" / "release-notes"
# The headings the app's What's new knows, in the order they are shown.
HEADINGS = ("New", "Better", "Fixed")
LIMIT = 6000
LINE = 400


def order(version):
    """A version's place among others, as SemVer orders them."""
    core, _, pre = version.partition("-")
    parts = [(0, int(p)) if p.isdigit() else (1, p) for p in pre.split(".")] if pre else []
    return tuple(map(int, core.split("."))), not pre, parts


def previous_tag(tags, version):
    """The release "Every change" compares with: the newest earlier one. A
    final release compares with the final release before it when there is
    one, so the list covers what its candidates brought."""
    earlier = []
    for tag in tags:
        try:
            v = version_of(tag)
        except ValueError:
            continue
        if order(v) < order(version):
            earlier.append(v)
    if "-" not in version and any("-" not in v for v in earlier):
        earlier = [v for v in earlier if "-" not in v]
    return "v" + max(earlier, key=order) if earlier else None


def notes_path(version, directory=NOTES):
    """The notes for `version`. A candidate without its own uses the notes of
    the release it leads to, which are written as the candidates go."""
    version_of("v" + version)
    for name in (version, version.partition("-")[0]):
        path = directory / f"{name}.md"
        if path.is_file():
            return path
    raise ValueError(f"no release notes for {version}: write docs/release-notes/{version.partition('-')[0]}.md (docs/release-notes/README.md says how)")


def problems(text):
    """Why `text` cannot be a release's notes; empty when it can. The format
    is what both the app and the release page show the same way: "## New",
    "## Better" and "## Fixed", each with "- " lines that use **bold** and
    `code` and nothing else."""
    found = []
    if len(text) > LIMIT:
        found.append(f"longer than {LIMIT} characters")
    seen, items = [], 0
    for number, line in enumerate(text.splitlines(), 1):
        where = f"line {number}"
        if not line.strip():
            continue
        if heading := re.fullmatch(r"## (.+)", line):
            if heading[1] not in HEADINGS:
                found.append(f"{where}: the headings are {', '.join('## ' + h for h in HEADINGS)}")
            elif heading[1] in seen:
                found.append(f"{where}: ## {heading[1]} twice")
            elif seen and HEADINGS.index(heading[1]) < HEADINGS.index(seen[-1]):
                found.append(f"{where}: ## {heading[1]} comes before ## {seen[-1]}")
            seen.append(heading[1])
            continue
        if not line.startswith("- ") or not seen:
            found.append(f"{where}: every line is a heading or a \"- \" line under one")
            continue
        items += 1
        if len(line) > LINE:
            found.append(f"{where}: longer than {LINE} characters")
        # Neither renderer should be handed markup, links, pictures or
        # mentions (which notify the person named).
        for what, pattern in (("HTML", r"[<>]"), ("a link or picture", r"\]\(|\]\[|!\[|https?://|www\."), ("an @mention", r"(?<![A-Za-z0-9`])@[A-Za-z0-9]"), ("a control character", r"[\x00-\x08\x0b-\x1f\x7f]")):
            if re.search(pattern, line):
                found.append(f"{where}: {what} is not allowed in release notes")
        if line.count("**") % 2 or line.count("`") % 2:
            found.append(f"{where}: an unclosed ** or `")
    if not items:
        found.append("no \"- \" lines: say what the release brings")
    return found


def subject_line(subject, repository):
    """One commit's subject as a list item: its pull request linked, and the
    text shown as text whatever it contains."""
    number = None
    if found := re.search(r"\s*\(#(\d+)\)$", subject):
        number, subject = int(found[1]), subject[:found.start()]
    subject = subject[:160]
    text = html.escape(subject, quote=False).replace("\\", "\\\\")
    for mark in "[]*_`|~":
        text = text.replace(mark, "\\" + mark)
    text = text.replace("@", "&#64;")
    return f"- {text}" + (f" ([#{number}](https://github.com/{repository}/pull/{number}))" if number else "")


def every_change(subjects, repository, previous, tag):
    if not previous:
        return ""
    lines = [subject_line(s, repository) for s in subjects] or ["- No changes to Skiff itself."]
    return (f"## Every change since {previous}\n\n" + "\n".join(lines) +
            f"\n\nCompare: [{previous}…{tag}](https://github.com/{repository}/compare/{previous}...{tag})\n")


def render(version, repository, commit, signed, written="", changed="", sbom=True):
    """The whole of a release page: what's new as written, every change,
    the downloads, how to update and how to verify. `sbom` is false only for
    the pages of releases from before there was one (0.1.1 and earlier)."""
    base = f"https://github.com/{repository}/releases/download/v{version}"
    workflow = f"{repository}/.github/workflows/release.yml"
    mac = "Developer ID signed and notarized by Apple" if signed else "ad hoc signed; a test build, not for installing"
    parts = [f"Skiff {version}, built from [`{commit[:12]}`](https://github.com/{repository}/commit/{commit}).\n"]
    if written.strip():
        parts.append("## What's new\n\n" + re.sub(r"^## ", "### ", written.strip(), flags=re.M) + "\n")
    if changed.strip():
        parts.append(changed.strip() + "\n")
    parts.append(
        "## Downloads\n\n"
        "| System | File | Signing |\n|---|---|---|\n"
        f"| macOS, Apple Silicon | `Skiff-{version}-arm64.dmg` | {mac} |\n"
        f"| macOS, Intel | `Skiff-{version}-x86_64.dmg` | {mac} |\n"
        f"| Windows, x64 | `Skiff-{version}-x86_64.msi` | Not signed: no Authenticode certificate is configured, so Windows warns before installing |\n"
        f"| Windows, ARM64 | `Skiff-{version}-arm64.msi` | Not signed, as above |\n"
        f"| Debian and Ubuntu | `skiff_{version}_amd64.deb`, `skiff_{version}_arm64.deb` | Not signed; verify as below |\n"
        f"| Fedora and RHEL | `skiff-{version}-1.x86_64.rpm`, `skiff-{version}-1.aarch64.rpm` | Not signed; verify as below |\n\n"
        "The `skiff-lite` packages are the engine and command line without the window. "
        f"`Skiff-{version}-windows-<arch>.zip` is a portable Windows bundle, and `Skiff-{version}-<arch>.tar.gz` is the archive macOS updates install from. "
        f"`Skiff-{version}-kernel-source.tar.xz` is the source of the guest Linux kernel; `LICENSE` and `NOTICE` cover Skiff and what it bundles.\n")
    if signed:
        parts.append(
            "## Updating\n\n"
            "A signed macOS install of 0.1.0-rc.3 or later finds this release by itself: Skiff offers it in the window, or run `skiff update`. "
            "The download's hash, signature and notarization are checked before it is installed. "
            "Installing restarts the engine, which stops running containers.\n\n"
            "An earlier build has no update feed of its own. Point it at this release once:\n\n"
            f"```sh\nSKIFF_UPDATE_URL={base}/latest-mac-$(uname -m).json ~/.skiff/bin/skiff update\n```\n\n"
            "If that answers \"up to date\", install the DMG from this page. On Windows and Linux, install the new package over the old one.\n")
    parts.append(
        "## Verifying a download\n\n"
        "**Checksums.** `SHA256SUMS` lists every file of this release; `release-manifest.json` has the same hashes with sizes and the commit.\n\n"
        "```sh\nsha256sum --check --ignore-missing SHA256SUMS      # macOS: shasum -a 256 --check --ignore-missing SHA256SUMS\n```\n\n"
        "**Build provenance.** Every file has a [Sigstore](https://www.sigstore.dev)-signed SLSA provenance attestation saying which workflow, tag and commit built it. "
        "Check one with the [GitHub CLI](https://cli.github.com). Name the release workflow and this tag, or an attestation from any branch of the repository would pass:\n\n"
        f"```sh\ngh attestation verify <file> --repo {repository} --limit 1000 \\\n"
        f"  --signer-workflow {workflow} \\\n"
        f"  --source-ref refs/tags/v{version}\n```\n\n"
        f"It ends with `Verification succeeded!`. Add `--format json` to read the attestation, which names commit `{commit}`.\n\n")
    if sbom:
        parts.append(
        f"**Software bill of materials.** `Skiff-{version}.cdx.json` (CycloneDX) and `Skiff-{version}.spdx.json` (SPDX) list what this release was built from. "
        "Each is attested for every file too. Add one of these to the command above:\n\n"
        "```sh\n  --predicate-type https://cyclonedx.org/bom\n  --predicate-type https://spdx.dev/Document/v2.3\n```\n\n"
        f"[Verifying a download](https://github.com/{repository}/blob/v{version}/RELEASES.md#verifying-a-download) says what the SBOM lists and what it does not.\n")
    if signed:
        parts.append(
            "**macOS signature.** After installing:\n\n"
            "```sh\nspctl --assess -vv /Applications/Skiff.app      # accepted, source=Notarized Developer ID\n```\n")
    return "\n".join(parts)


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, cwd=ROOT).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("path").add_argument("version")
    sub.add_parser("latest")
    sub.add_parser("check").add_argument("files", nargs="*", type=Path)
    listing = sub.add_parser("commits")
    listing.add_argument("version")
    listing.add_argument("repository")
    listing.add_argument("--head", default="HEAD", help="the release's commit (default: what is checked out)")
    args = parser.parse_args()
    if args.command == "path":
        path = notes_path(args.version)
        if found := problems(path.read_text()):
            sys.exit(f"{path.relative_to(ROOT)}: " + "; ".join(found))
        print(path.relative_to(ROOT))
    elif args.command == "latest":
        # The newest release's notes, for a test build to carry.
        versions = [p.stem for p in NOTES.glob("*.md") if p.name != "README.md"]
        print(notes_path(max(versions, key=order)).relative_to(ROOT))
    elif args.command == "check":
        bad = 0
        for path in args.files or sorted(p for p in NOTES.glob("*.md") if p.name != "README.md"):
            try:
                version_of("v" + path.stem)
                found = problems(path.read_text())
            except ValueError as e:
                found = [f"the file is named for a version, such as 0.1.3.md ({e})"]
            for problem in found:
                bad += 1
                print(f"{path}: {problem}", file=sys.stderr)
        sys.exit(1 if bad else 0)
    else:
        # Tags that are part of this commit's history. A test build
        # (0.0.0-ci.N) sorts before every release: it compares with the newest.
        tags = git("tag", "--merged", args.head, "--list", "v*").split()
        tags = [t for t in tags if t != f"v{args.version}"]
        previous = previous_tag(tags, args.version) or previous_tag(tags, "255.255.65535")
        subjects = git("log", "--first-parent", "--reverse", "--format=%s", f"{previous}..{args.head}").splitlines() if previous else []
        print(every_change(subjects, args.repository, previous, f"v{args.version}"))


if __name__ == "__main__":
    try:
        main()
    except ValueError as e:
        sys.exit(f"notes.py: {e}")
