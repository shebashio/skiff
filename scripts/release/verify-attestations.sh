#!/bin/bash
# Checks that every file in DIST has, from this workflow run's own workflow,
# ref and commit: a build provenance attestation, and an attestation of each
# SBOM (CycloneDX and SPDX).
#
#     verify-attestations.sh DIST WORKFLOW_FILE
#
# Needs GH_TOKEN, GITHUB_REPOSITORY, GITHUB_REF and GITHUB_SHA.
set -euo pipefail
dist=${1:?usage: verify-attestations.sh DIST WORKFLOW_FILE}
workflow=${2:?usage: verify-attestations.sh DIST WORKFLOW_FILE}
# The SPDX attestation's type carries the document's version, as
# actions/attest derives it: SPDX-2.3 -> https://spdx.dev/Document/v2.3.
spdx=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["spdxVersion"].split("-", 1)[1])' "$dist"/*.spdx.json)
for file in "$dist"/*; do
  for predicate in https://slsa.dev/provenance/v1 https://cyclonedx.org/bom "https://spdx.dev/Document/v$spdx"; do
    # --limit: LICENSE and NOTICE have the same digest every release, and gh
    # fetches 30 attestations by default, oldest ones too. Each run adds
    # three for them (provenance and two SBOMs).
    gh attestation verify "$file" --repo "$GITHUB_REPOSITORY" --limit 1000 \
      --predicate-type "$predicate" \
      --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/$workflow" \
      --source-ref "$GITHUB_REF" --source-digest "$GITHUB_SHA" \
      --deny-self-hosted-runners > /dev/null || { echo "no $predicate attestation for $file" >&2; exit 1; }
  done
done
echo "verified provenance and both SBOM attestations for $(find "$dist" -maxdepth 1 -type f | wc -l | tr -d ' ') files"
