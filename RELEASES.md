# Skiff releases

The [Release workflow](.github/workflows/release.yml) builds complete installers
on GitHub-hosted runners. A version tag creates a **draft** GitHub release only
after every platform, update feed, checksum, and source archive passes validation.
Publishing the draft is a separate maintainer action. No production release has
been published yet.

## Downloads

| Platform | Architectures | Artifacts |
| --- | --- | --- |
| macOS | Apple Silicon, Intel | Developer ID signed, notarized DMG; stapled app archive; update feed |
| Windows | x64, ARM64 | MSI, portable bundle, update feed |
| Linux | x64, ARM64 | Desktop and engine-only DEB/RPM packages |
| Source | Both guest kernels | Patched corresponding kernel source, build recipes, license notices |

Windows artifacts are currently **unsigned**: an Authenticode certificate has
not been configured. The build manifest and draft release notes state this.
macOS release jobs require Developer ID and notarization; they never fall back
to an ad hoc signature. Linux desktop packages include the native window on
both architectures and are tested for installation, container execution, and removal.

Every release includes `SHA256SUMS` and `release-manifest.json`, with the exact
source commit, file sizes, hashes, and signing status. Update feeds point at
immutable version-tag URLs and are checked against the actual downloads.
Signed macOS releases are built with their update feed. The release workflow
sets `SKIFF_UPDATE_REPO` on version tags to this repository, and the job fails
if the packaged app does not report the address it should (`skiff update
--feed`).

- A release (`0.1.0`) reads `latest-mac-<arch>.json` from
  `releases/latest/download`. GitHub's "latest" never names a pre-release;
  until a release exists that file is absent, which the app reads as "up to
  date".
- A pre-release (`0.1.0-rc.3`) reads the list of published releases from
  GitHub's API and takes the newest, pre-releases included, then that
  release's own feed file. A release candidate is therefore offered the next
  candidate and, in time, the release. Drafts are not listed, so nothing is
  offered before a release is published.
- `SKIFF_UPDATE_URL` overrides either at run time.
- Windows and Linux builds, test builds and builds from source have no built-in
  feed: the MSI is unsigned, so a download there could only be checked against
  the feed's own hash, and Linux packages update through the package manager.

Either way the download is checked against the feed's SHA-256, the installed
app's signing identity and notarization before it is installed.

### Builds from before the built-in feed (0.1.0-rc.2 and earlier)

These have no feed and cannot be told about a release, but their `skiff update`
reads `SKIFF_UPDATE_URL`, so one command in a terminal updates them, with the
same checks. Each signed release's notes carry it:

```sh
SKIFF_UPDATE_URL=https://github.com/shebashio/skiff/releases/download/v<version>/latest-mac-$(uname -m).json ~/.skiff/bin/skiff update
```

It works for a pre-release only because the app's Info.plist now carries the
whole version (`0.1.0-rc.3`) as `CFBundleShortVersionString`: the updater
compares that with the version the feed promised, and through 0.1.0-rc.2 it
was written as `0.1.0` for every candidate, so no candidate could install over
another. `CFBundleVersion` stays numeric.

Those builds also order versions without regard to pre-releases, and take
`0.1.0` to be no newer than `0.1.0-rc.2`. The first release after rc.2 must
therefore be one they see as newer (`0.1.0-rc.3`, or `0.1.1`), or the command
answers "up to date". From that release on, updates are offered in the window.

## One-time GitHub signing setup

Local signing remains available through [the Keychain helper](docs/macos-signing.md).
Unattended GitHub releases need an explicitly exported copy of the Developer ID
identity and notarization credentials in the repository's `release` environment.
The signing private key is never committed or included in build artifacts.

1. Create an Actions environment named `release`. Under deployment branches and
   tags, choose **Selected branches and tags**, add the **tag** pattern `v*`, and
   allow no branches. Pull requests and test builds cannot use this environment.
   Under **Required reviewers**, add the release maintainers and tick
   **Prevent self-review**. Untick **Allow administrators to bypass configured
   protection rules**: it is on by default, and then any admin can start a
   signing job with no review.
2. Under **Settings → Rules → Rulesets**, add an active **tag** ruleset that
   targets `refs/tags/v*` with **Restrict creations**, **Restrict updates** and
   **Restrict deletions**, and only the release maintainers in its bypass list:
   the Admin or Maintain role, organization admins, or named teams, people or
   apps. Never the Write role, a custom role, or deploy keys.

   Both are required. The workflow's "tag must be on main" check runs from the
   tagged commit, so it can't stop someone who can push a tag from also
   changing that check. Only these settings decide who can start a signing job.
   `python3 scripts/release/configure-secrets.py --check` checks both, and the
   helper below refuses to upload secrets until they pass. It can't protect
   secrets uploaded before: they are open to anyone who could start a signing
   job until both settings are in place. Add the settings first, and consider
   replacing secrets that were uploaded without them.
3. In Keychain Access, find **Developer ID Application: SHE BASH LLC** under
   **My Certificates**. Export only that identity and its private key as an
   encrypted `.p12`, protected by a strong export password. Keep it outside
   the repository.
4. In App Store Connect, under **Users and Access → Integrations → App Store
   Connect API → Team Keys**, create a key with the **Developer** role for
   notarization. Download its `AuthKey_<key id>.p8` once, keep it outside the
   repository, and note the key ID and the issuer ID shown on that page.
   Notarization uses this key instead of an Apple Account and app-specific
   password, so there is no password to expire.
5. From your own terminal, run:

   ```sh
   python3 scripts/release/configure-secrets.py /absolute/path/Skiff-Developer-ID.p12 /absolute/path/AuthKey_KEYID.p8
   ```

   The helper prompts privately for the P12 password, asks for the key ID and
   issuer ID, then uploads five environment secrets through `gh` stdin:
   `APPLE_CERTIFICATE_P12_BASE64`, `APPLE_CERTIFICATE_PASSWORD`,
   `APPLE_API_KEY_P8_BASE64`, `APPLE_API_KEY_ID`, and `APPLE_API_ISSUER_ID`. It
   checks the certificate type and environment policy first. Never paste
   credentials into chat.
6. Each macOS signing job first compiles, downloads and installs everything the
   release needs (`cargo xtask release-prep`), then imports the identity into a
   temporary Keychain with a non-exportable private key that `codesign` and
   Apple's own tools may use, and validates the notarization profile. dmgbuild and its
   dependencies are installed from hash-pinned wheels
   (`scripts/dmgbuild-requirements.txt`). The Keychain and certificate file are
   removed at job completion, including failure. Secrets are never provided to
   unsigned test jobs. No self-hosted runner is needed on a developer's Mac.

Apple can take longer to process a new notarization submission. A signing job
waits up to the GitHub-hosted job limit; no release is created if it cannot
validate the final notarization tickets. Read the submission ID in the job log
and check its status before retrying a timed-out run.

## Test the pipeline

Run **Actions → Release → Run workflow** on the branch you want to test. Changes
to release tooling on `build/**` branches also run it automatically. These runs
use `0.0.0-ci.<run-number>`, have no signing credentials, and produce an Actions
artifact named `skiff-release-<version>`. They do not create tags or releases.
The macOS test installers are ad hoc signed, and the manifest says they are
not notarized. All packaging, source, feed, and checksum checks still run.

The workflow must be present on the default branch before GitHub exposes its
manual **Run workflow** button. Branch pushes exercise it before that merge.

## Create a release candidate

1. Merge and validate the intended source on `main`, including the release
   workflow and signing setup. Choose a new SemVer tag, such as `v0.1.0` or
   `v0.1.0-rc.1`; versions must fit Windows Installer's `255.255.65535` limit.
   The release needs its notes on `main` first: `docs/release-notes/<version>.md`,
   written for the people who use Skiff
   ([how](docs/release-notes/README.md)). The workflow stops at its first job
   without them. A candidate uses the notes of the release it leads to.
2. Tag that exact commit and push the tag:

   ```sh
   git tag -a v0.1.0 <validated-main-commit> -m 'Skiff 0.1.0'
   git push origin v0.1.0
   ```

3. The workflow rejects tags outside `main` history, stamps both Cargo manifests
   and lockfile without updating dependency versions, builds each architecture
   natively, notarizes macOS, and uploads all downloads to a draft. Prerelease
   tags mark the draft as a prerelease. A failed platform blocks the draft.
4. Download and validate installation, upgrades, and uninstall on supported
   operating systems. Verify `SHA256SUMS`, then publish the draft in GitHub.
   Every download also has a build provenance attestation and an attestation
   of each SBOM, which the draft job verified before uploading. See
   [Verifying a download](#verifying-a-download).

Re-running an interrupted draft upload replaces its assets; the pipeline refuses
to modify an already published release. Windows Installer and the macOS bundle
use the numeric version core, so test prereleases with the same core in clean
test environments rather than treating them as distinct installer upgrades.

Guest payloads are built on Linux and transferred as sparse archives; macOS
runners do not need Docker, and Windows runners do not need WSL. Windows bundle
hashes are embedded after all payload files have been assembled.

Never use Kiri's feeds, signing identity, installer identity, or domain for a
Skiff release. See [UPSTREAM.md](UPSTREAM.md) for the hosting-control decision
behind the fork. Preserve all license notices and the matching kernel source.

## What a release page says

`scripts/release/notes.py` builds the page from four things, in this order:

1. **What's new**: `docs/release-notes/<version>.md` as written. The same
   file goes into the macOS and Windows update feeds, where the app shows it
   as What's new before an update.
2. **Every change** since the previous release: each commit's subject line,
   escaped, with its pull request linked, and a link to the comparison.
3. **Downloads and updating**: each installer and how it is signed.
4. **Verifying a download**: checksums, build provenance and the SBOMs, with
   the commands filled in for that release.

Nothing else is taken from pull requests, issues or commit bodies, so what
the page says has always been through review. Read the draft before
publishing it all the same.

## Verifying a download

Every file of a release is covered three ways, all signed through Sigstore
with the release workflow's own identity (no long-lived key) and recorded in
GitHub's attestations API:

- **Build provenance** (SLSA v1): which workflow, tag and commit built it.
- **CycloneDX SBOM** and **SPDX SBOM**: what it was built from. The same two
  files are release downloads, `Skiff-<version>.cdx.json` and
  `Skiff-<version>.spdx.json`.

Check one with the GitHub CLI. Name the release workflow and the tag, or an
attestation from any workflow or branch of the repository would pass:

```sh
# Provenance (the default predicate type)
gh attestation verify <file> --repo shebashio/skiff --limit 1000 \
  --signer-workflow shebashio/skiff/.github/workflows/release.yml \
  --source-ref refs/tags/v<version>

# The SBOMs: add one of these (the SPDX type carries the document's
# version, the `spdxVersion` in the .spdx.json file)
  --predicate-type https://cyclonedx.org/bom
  --predicate-type https://spdx.dev/Document/v2.3
```

Add `--format json` to read the attested SBOM or provenance itself.

The SBOMs and their attestations start with the release after 0.1.1; earlier
releases have build provenance only.

The SBOM lists every crate in `Cargo.lock` (the dependencies of all
platforms, so more than any one build links; the guest's initramfs holds one
of them, `skiff-init`, and nothing else) and what
[Syft](https://github.com/anchore/syft) finds inside the packaged builds: the
bundled Docker Compose and Buildx with their Go modules. From 0.1.3 it also
lists the guest Linux kernel and the bundled Docker CLI with their versions,
declared from the files that pin them because Syft cannot identify either. It
does not list tools Skiff downloads on first use instead of shipping.
`scripts/release/sbom.sh` writes both files.

Test builds are attested the same way, so the pipeline is exercised before a
release depends on it: the release workflow's runs on `build/**` branches, and
the native builds of pushed branches (`native-builds.yml`, whose SBOMs are the
`skiff-native-sbom` artifact). Their attestations name their own workflow and
branch, which is why the commands above pin the release workflow and the tag.
For the same reason a test build started by hand on a release tag is not
attested, and test builds do not attest `LICENSE` and `NOTICE`, which are the
same bytes in every run.
Pull-request builds are not attested: a fork's run has no signing identity,
and a pull request's code has not been reviewed yet.
