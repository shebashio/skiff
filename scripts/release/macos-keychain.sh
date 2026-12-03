#!/bin/bash
# Only run on an ephemeral GitHub-hosted runner. Never source local credentials.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
keychain="$RUNNER_TEMP/skiff-signing.keychain-db"
certificate="$RUNNER_TEMP/skiff-signing.p12"
api_key="$RUNNER_TEMP/skiff-notary-key.p8"
if [[ ${1:-} == cleanup ]]; then
  [[ ! -f "$keychain" ]] || security delete-keychain "$keychain"
  rm -f "$certificate" "$api_key"
  exit 0
fi
for name in APPLE_CERTIFICATE_P12_BASE64 APPLE_CERTIFICATE_PASSWORD APPLE_API_KEY_P8_BASE64 APPLE_API_KEY_ID APPLE_API_ISSUER_ID; do
  [[ -n ${!name:-} ]] || { echo "Missing release environment secret: $name" >&2; exit 1; }
done
umask 077
printf '%s' "$APPLE_CERTIFICATE_P12_BASE64" | base64 --decode > "$certificate"
keychain_password=$(openssl rand -hex 32)
echo "::add-mask::$keychain_password"
security create-keychain -p "$keychain_password" "$keychain"
security set-keychain-settings -lut 21600 "$keychain"
security unlock-keychain -p "$keychain_password" "$keychain"
# -x: the private key can sign but can never be exported again, even by a
# process that runs while this keychain is unlocked. Build steps run before
# this script (`cargo xtask release-prep`), so little else runs meanwhile.
security import "$certificate" -k "$keychain" -P "$APPLE_CERTIFICATE_PASSWORD" -x -T /usr/bin/codesign
rm -f "$certificate"
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$keychain_password" "$keychain" >/dev/null
security list-keychains -d user -s "$keychain"
security default-keychain -d user -s "$keychain"
# An App Store Connect API key, not an Apple Account password: it has no
# account and team pairing to get wrong. notarytool checks it with Apple and
# copies it into the keychain, so the file is removed straight away.
printf '%s' "$APPLE_API_KEY_P8_BASE64" | base64 --decode > "$api_key"
stored=0
xcrun notarytool store-credentials skiff-release --key "$api_key" --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER_ID" --keychain "$keychain" || stored=$?
rm -f "$api_key"
[[ $stored -eq 0 ]] || exit "$stored"
echo 'SKIFF_NOTARY_PROFILE=skiff-release' >> "$GITHUB_ENV"
