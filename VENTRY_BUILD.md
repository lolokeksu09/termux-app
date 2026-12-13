# Ventry Terminal build — V03

Development candidate. App base: Termux v0.118.3 (5b657c6adf4304e5198951ce815fe0205dcac29c).
Package recipe base: Termux bootstrap-2025.03.28-r1+apt-android-7
(5a6d1c1eb868795dce83a6c269387b9f82d21805).

Application ID and shared UID: dev.ventry.terminal. Java namespace: com.termux.
PREFIX: /data/data/dev.ventry.terminal/files/usr.
APT, dpkg, pkg, upstream build scripts and package recipes remain the foundation.
Original prebuilt Termux binaries cannot be installed into this prefix.

## 1. Separate keys

On a trusted build machine, create or reuse an independently backed-up APK signing key.
For a NEW key only, with Java keytool installed (interactive password prompts):

    umask 077
    keytool -genkeypair -keystore "$HOME/ventry-terminal.p12" -storetype PKCS12 \
      -alias ventry-terminal -keyalg RSA -keysize 3072 -validity 10000 \
      -dname "CN=Ventry Terminal"

Keep the private key outside the repo. Do not overwrite or regenerate an existing release key.
Record its SHA256 certificate fingerprint using keytool -list -v.

Create a separate GPG archive signing key for APT on the same trusted host or import an existing one:

    gpg --full-generate-key
    gpg --list-secret-keys --with-colons

Store the full fingerprint (not the short key ID) and maintain an offline backup.
Never use either secret key as a GitHub file, artifact, or shared chat attachment.

## 2. Build packages and bootstrap

Use a dedicated Linux build host with Docker, git, Python 3, GnuPG, dpkg-dev,
apt-utils, curl, zip, xz, and sufficient CPU/RAM/storage. The original 2025
package recipes require a matching upstream builder image/NDK; select and verify
its digest before building. Do not run this on a production host.
The pinned recipe snapshot is for development compatibility, not a claim of
current security patch coverage.

    git clone https://github.com/termux/termux-packages.git
    git -C termux-packages checkout --detach 5a6d1c1eb868795dce83a6c269387b9f82d21805

Set VENTRY_PACKAGE_SOURCE (absolute checkout path), VENTRY_PACKAGE_OUTPUT
(new directory outside checkout), VENTRY_APT_URL (dedicated HTTPS repository
base), VENTRY_APT_FINGERPRINT, and VENTRY_BUILDER_IMAGE
(ghcr.io/termux/package-builder@sha256:<verified digest>).
Then run:

    bash scripts/ventry/build-package-repo.sh

The overlay retains the bundled ncurses foot terminfo rather than refreshing it from the historical external archive (whose SHA256 no longer matches). All remaining archive checks stay enabled.

The overlay changes the package prefix, apt sources, archive trust key and mirror
configuration only; it retains the upstream Java namespace and prevents
downloading original binary dependencies. Builds the bootstrap package set plus
openssh/git and dependencies across four ABIs. This is a starter repository,
NOT the entire Termux package catalog. Additional packages require local
recompilation; original root/x11 repositories and plugin APKs are not supported
by the clone as-is.

Publish the resulting apt/ directory to the exact VENTRY_APT_URL, using the
signed Release metadata. The deployment is separate and not performed by the script.
A custom key/prefix alone does not establish a working package service.

## 3. Build and verify APK

Use JDK 11, Gradle wrapper 7.2, AGP 4.2.2, SDK 30, NDK 22.1.7171670
(the pinned app toolchain). Install suitable Android SDK build-tools.
Set VENTRY_BOOTSTRAP_DIR to the generated bootstrap/ directory, ANDROID_HOME,
VENTRY_BUILD_TOOLS, VENTRY_KEYSTORE, VENTRY_STORE_PASSWORD,
VENTRY_KEY_ALIAS, VENTRY_KEY_PASSWORD, VENTRY_SIGNER_SHA256.
Use a trusted local shell or secret store for passwords; never commit them.

    bash scripts/ventry/build-apk.sh

Script validates bootstrap digests, runs upstream tests and assembles release,
then verifies the actual APK signer and app ID and prints SHA256 digests.
It assumes SHA256SUMS originates from the trusted local build, not a random
download. No binary or private key is checked in.

## 4. Acceptance gates

- Actual package and bootstrap builds for supported ABIs.
- Successful upstream unit tests and APK build.
- Confirm own signer and distinct package ID in output APK.
- Install alongside original Termux; never uninstall or overwrite original.
- Validate independent HOME, PREFIX, app data, first launch and two sessions.
- Verify pkg update, pkg install openssh/git, shell commands and repository trust.
- Audit preference intents, shortcut extras, locale resources, native paths,
  plugin identity and signature classification.
- Review security updates of the 2025 source snapshot before general distribution.

V03 adds build tooling and CI checks. A successful static pipeline is not
evidence of a compiled bootstrap, working package server, or accepted APK.
