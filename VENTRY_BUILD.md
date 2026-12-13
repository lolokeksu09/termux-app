# Ventry Terminal V01–V02 (development candidate)

Base: Termux v0.118.3, 5b657c6adf4304e5198951ce815fe0205dcac29c.
Android application ID and shared UID: dev.ventry.terminal. Java namespace remains com.termux.
APT/pkg and original package recipes are retained. The official Termux binary packages are not compatible with this prefix.

Build prerequisites:
- Private Ventry keystore outside Git, provided via VENTRY_KEYSTORE, VENTRY_STORE_PASSWORD, VENTRY_KEY_ALIAS, VENTRY_KEY_PASSWORD.
- Trusted rebuilt bootstrap archives for aarch64, arm, i686, x86_64, provided via VENTRY_BOOTSTRAP_DIR and VENTRY_BOOTSTRAP_SHA256_AARCH64, VENTRY_BOOTSTRAP_SHA256_ARM, VENTRY_BOOTSTRAP_SHA256_I686, VENTRY_BOOTSTRAP_SHA256_X86_64.
- A compatible signed APT repository for the custom prefix; upstream binary repository must not be used.
- Audit preference intents, shortcut extras, localized resources, native hardcoded paths, plugin identity, signature classification, and runtime isolation before release.
- Run unit tests, assembleRelease, inspect APK manifest and signing certificate, then install alongside original Termux on a test device. Verify pkg install, upgrade, session switching, background commands, and data separation.

No APK has been built or accepted yet.
