#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
: "${VENTRY_BOOTSTRAP_DIR:?Directory of verified custom bootstraps}"
: "${VENTRY_KEYSTORE:?Private signing keystore path outside Git}"
: "${VENTRY_STORE_PASSWORD:?Signing password}"
: "${VENTRY_KEY_ALIAS:?Signing key alias}"
: "${VENTRY_KEY_PASSWORD:?Signing key password}"
: "${VENTRY_SIGNER_SHA256:?Expected APK signer certificate SHA256}"
: "${ANDROID_HOME:?Android SDK path}"
export VENTRY_BOOTSTRAP_DIR
VENTRY_BOOTSTRAP_DIR=$(realpath "$VENTRY_BOOTSTRAP_DIR")
(
    cd "$VENTRY_BOOTSTRAP_DIR"
    sha256sum --check --strict SHA256SUMS
)
for arch in aarch64 arm i686 x86_64; do
    hash=$(sha256sum "$VENTRY_BOOTSTRAP_DIR/bootstrap-$arch.zip" | cut -d' ' -f1)
    var="VENTRY_BOOTSTRAP_SHA256_${arch^^}"
    export "$var=$hash"
done
# Remove stale APK outputs before building and verifying this revision.
./gradlew --no-daemon clean
# Explicitly stage the archives before native compilation.
./gradlew --no-daemon :app:downloadBootstraps
./gradlew --no-daemon test :app:assembleRelease
: "${VENTRY_BUILD_TOOLS:?SDK build-tools version containing apksigner and aapt}"
tools="$ANDROID_HOME/build-tools/$VENTRY_BUILD_TOOLS"
expected=$(printf '%s' "$VENTRY_SIGNER_SHA256" | tr -d ':' | tr '[:upper:]' '[:lower:]')
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] || exit 1
shopt -s nullglob
apks=(app/build/outputs/apk/release/*.apk)
(("${#apks[@]}" > 0)) || exit 1
for apk in "${apks[@]}"; do
    report=$("$tools/apksigner" verify --verbose --print-certs "$apk")
    actual=$(printf '%s\n' "$report" | sed -n 's/^Signer #1 certificate SHA-256 digest: //p' | tr '[:upper:]' '[:lower:]')
    [[ "$actual" == "$expected" ]] || { echo "APK signer mismatch" >&2; exit 1; }
    badging=$("$tools/aapt" dump badging "$apk")
    [[ "$badging" == "package: name='dev.ventry.terminal'"* ]] || exit 1
    sha256sum "$apk"
done
echo "APK_BUILD_AND_SIGNATURE_VERIFIED (physical device test still required)"
