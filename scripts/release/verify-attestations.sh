#!/bin/bash
# Checks that every file in DIST has, from this workflow run's own workflow,
# ref and commit: a build provenance attestation, and an attestation of each
# SBOM (CycloneDX and SPDX).
#
#     verify-attestations.sh DIST WORKFLOW_FILE [SUBJECTS]
#
# SUBJECTS is a sha256sum-format list naming the files of DIST to check, when
# not all of them were attested (a test build leaves out LICENSE and NOTICE).
#
# Needs GH_TOKEN, GITHUB_REPOSITORY, GITHUB_REF and GITHUB_SHA.
set -euo pipefail
dist=${1:?usage: verify-attestations.sh DIST WORKFLOW_FILE [SUBJECTS]}
workflow=${2:?usage: verify-attestations.sh DIST WORKFLOW_FILE [SUBJECTS]}
files=()
if [[ -n "${3:-}" ]]; then
  while read -r _ name; do files+=("$dist/${name#\*}"); done < "$3"
else
  files=("$dist"/*)
fi
test "${#files[@]}" -gt 0
# The SPDX attestation's type carries the document's version, as
# actions/attest derives it: SPDX-2.3 -> https://spdx.dev/Document/v2.3.
spdx=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["spdxVersion"].split("-", 1)[1])' "$dist"/*.spdx.json)
for file in "${files[@]}"; do
  test -f "$file"
  for predicate in https://slsa.dev/provenance/v1 https://cyclonedx.org/bom "https://spdx.dev/Document/v$spdx"; do
    # --limit: LICENSE and NOTICE have the same digest every release, and gh
    # fetches 30 attestations by default, oldest ones too. Each release adds
    # three for them (provenance and two SBOMs); test builds attest neither.
    gh attestation verify "$file" --repo "$GITHUB_REPOSITORY" --limit 1000 \
      --predicate-type "$predicate" \
      --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/$workflow" \
      --source-ref "$GITHUB_REF" --source-digest "$GITHUB_SHA" \
      --deny-self-hosted-runners > /dev/null || { echo "no $predicate attestation for $file" >&2; exit 1; }
  done
done
echo "verified provenance and both SBOM attestations for ${#files[@]} files"
