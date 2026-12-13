#!/usr/bin/env bash
# Run only on a dedicated Linux build host, never in the Android app or production container.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
: "${VENTRY_PACKAGE_SOURCE:?Path to a fresh checkout of termux-packages}"
: "${VENTRY_PACKAGE_OUTPUT:?Path to a new output directory outside the source checkout}"
: "${VENTRY_APT_URL:?Dedicated HTTPS URL for the published APT repository}"
: "${VENTRY_APT_FINGERPRINT:?Fingerprint of the dedicated GPG archive signing key}"
: "${VENTRY_BUILDER_IMAGE:?Compatible upstream builder image pinned by sha256 digest}"
[[ "$VENTRY_BUILDER_IMAGE" =~ ^ghcr\.io/termux/package-builder@sha256:[a-f0-9]{64}$ ]] || {
    echo "Use a digest-pinned upstream builder image" >&2; exit 1;
}
for cmd in git docker python3 gpg gpgv dpkg-deb dpkg-scanpackages apt-ftparchive gzip sha256sum curl zip ar; do
    command -v "$cmd" >/dev/null
done
src=$(realpath "$VENTRY_PACKAGE_SOURCE")
out=$(realpath -m "$VENTRY_PACKAGE_OUTPUT")
[[ "$out" != "$src" && "$out" != "$src/"* && "$src" != "$out/"* ]] || exit 1
[[ ! -e "$out" ]] || { echo "Output path must not exist" >&2; exit 1; }
[[ "$(git -C "$src" rev-parse HEAD)" == 5a6d1c1eb868795dce83a6c269387b9f82d21805 ]] || exit 1
[[ -z "$(git -C "$src" status --porcelain)" ]] || exit 1
gpg --batch --list-secret-keys "$VENTRY_APT_FINGERPRINT" >/dev/null
mkdir -p "$out/apt/pool/main" "$out/bootstrap"
key="$out/ventry-archive.gpg"
gpg --batch --export "$VENTRY_APT_FINGERPRINT" > "$key"
python3 "$here/prepare-packages.py" "$src" --repo-url "$VENTRY_APT_URL" --public-key "$key" --fingerprint "$VENTRY_APT_FINGERPRINT"

# Exact package set used by the pinned Android 7 APT bootstrap, plus common SSH/Git tools.
packages=(apt bash bzip2 command-not-found coreutils curl dash diffutils findutils gawk grep gzip less procps psmisc sed tar termux-core termux-exec termux-keyring termux-tools util-linux xz-utils ed debianutils dos2unix inetutils lsof nano net-tools patch unzip openssh git)
arches=(aarch64 arm i686 x86_64)
export TERMUX_BUILDER_IMAGE_NAME="$VENTRY_BUILDER_IMAGE"
for arch in "${arches[@]}"; do
    export CONTAINER_NAME="ventry-package-builder-$arch-$$"
    (
        cd "$src"
        # Do not pass -i/-I or reuse original Termux binary dependencies.
        ./scripts/run-docker.sh ./build-package.sh -a "$arch" \
            -o "/home/builder/termux-packages/output/ventry-$arch" "${packages[@]}"
    )
    # Each architecture uses a fresh container; no cross-ABI build cache contamination.
    docker rm -f "$CONTAINER_NAME"
    python3 "$here/collect-debs.py" "$src/output/ventry-$arch" "$out/apt/pool/main" "$arch"
done

(
    cd "$out/apt"
    for arch in all "${arches[@]}"; do
        directory="dists/stable/main/binary-$arch"
        mkdir -p "$directory"
        dpkg-scanpackages --multiversion --arch "$arch" pool /dev/null > "$directory/Packages"
        gzip -n -c "$directory/Packages" > "$directory/Packages.gz"
    done
    apt-ftparchive \
        -o APT::FTPArchive::Release::Origin=Ventry \
        -o APT::FTPArchive::Release::Label=Ventry-Terminal \
        -o APT::FTPArchive::Release::Suite=stable \
        -o APT::FTPArchive::Release::Codename=stable \
        -o 'APT::FTPArchive::Release::Architectures=aarch64 arm i686 x86_64 all' \
        -o APT::FTPArchive::Release::Components=main \
        release dists/stable > "$out/Release"
    mv "$out/Release" dists/stable/Release
    gpg --batch --local-user "$VENTRY_APT_FINGERPRINT" --clearsign --output dists/stable/InRelease dists/stable/Release
    gpg --batch --local-user "$VENTRY_APT_FINGERPRINT" --armor --detach-sign --output dists/stable/Release.gpg dists/stable/Release
    gpgv --keyring "$key" dists/stable/InRelease
    gpgv --keyring "$key" dists/stable/Release.gpg dists/stable/Release
)
(
    cd "$out/bootstrap"
    repo_uri=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).as_uri())' "$out/apt")
    "$src/scripts/generate-bootstraps.sh" --pm apt --repository "$repo_uri"
    for arch in "${arches[@]}"; do test -s "bootstrap-$arch.zip"; done
    sha256sum bootstrap-{aarch64,arm,i686,x86_64}.zip > SHA256SUMS
)
echo "PACKAGE_REPO_AND_BOOTSTRAPS_BUILT: $out"
echo "Publish only $out/apt to $VENTRY_APT_URL; keep the secret keys off the public server."
