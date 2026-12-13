#!/usr/bin/env bash
# Validation build only: ephemeral APT key, no public repository, no release APK.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
src=$(realpath "$1")
out=$(realpath -m "$2")
image="$3"
[[ "$image" == ventry-ci-builder:5a6d1c1 ]] || exit 1
[[ "$(git -C "$src" rev-parse HEAD)" == 5a6d1c1eb868795dce83a6c269387b9f82d21805 ]] || exit 1
[[ -z "$(git -C "$src" status --porcelain)" ]] || exit 1
# build-package.sh accepts source recipe names, not generated binary subpackages.
packages=(termux-am apt bash libbz2 command-not-found coreutils libcurl dash diffutils findutils gawk grep gzip less procps psmisc sed tar termux-core termux-exec termux-keyring termux-tools util-linux liblzma ed debianutils dos2unix inetutils lsof nano net-tools patch unzip openssh git)
# Fail before creating the signing key or starting the expensive native build.
for package in "${packages[@]}"; do
    [[ -f "$src/packages/$package/build.sh" ]] || { echo "Missing source recipe: $package" >&2; exit 1; }
done
for mapping in libbz2:bzip2 libcurl:curl liblzma:xz-utils; do
    parent="${mapping%%:*}"
    child="${mapping#*:}"
    [[ -f "$src/packages/$parent/$child.subpackage.sh" ]] || { echo "Missing binary subpackage recipe: $mapping" >&2; exit 1; }
done
echo "NATIVE_PACKAGE_RECIPE_PREFLIGHT_OK (${#packages[@]} source recipes)"
[[ ! -e "$out" ]] || exit 1
mkdir -p "$out/evidence" "$out/apt/pool/main" "$out/bootstrap"
export GNUPGHOME
GNUPGHOME=$(mktemp -d)
export TERMUX_BUILDER_IMAGE_NAME="$image"
export CONTAINER_NAME="ventry-native-ci-$$"
cleanup() {
    docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
    gpgconf --kill all >/dev/null 2>&1 || true
    rm -rf "$GNUPGHOME"
}
trap cleanup EXIT
gpg --batch --passphrase '' --quick-generate-key 'Ventry CI validation only' rsa2048 sign 1d
fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" {print $10; exit}')
gpg --batch --export "$fingerprint" > "$out/validation-public.gpg"
python3 "$here/prepare-packages.py" "$src" --repo-url https://ventry-build.invalid/apt/main \
    --public-key "$out/validation-public.gpg" --fingerprint "$fingerprint"
git -C "$src" diff --stat > "$out/evidence/package-overlay-stat.txt"
docker image inspect "$image" --format '{{.Id}}' > "$out/evidence/builder-image-id.txt"
(
    cd "$src"
    ./scripts/run-docker.sh sudo mkdir -p /data/data/dev.ventry.terminal/files/usr
    ./scripts/run-docker.sh sudo chown -R "$(id -u):$(id -g)" /data/data/dev.ventry.terminal
    ./scripts/run-docker.sh sudo ln -sfn /data/data/dev.ventry.terminal/files/usr/opt/aosp /system
    # Resolve the previously failing Java dependency graph before compiling C/C++.
    ./scripts/run-docker.sh bash -c '
        set -eu
        path=org/jetbrains/kotlin/kotlin-stdlib-jdk8/1.7.10/kotlin-stdlib-jdk8-1.7.10.pom
        ok=0
        for repo in https://repo.maven.apache.org/maven2 https://repo1.maven.org/maven2; do
            printf "Maven Central probe: %s\n" "$repo"
            if curl --fail --silent --show-error --location --connect-timeout 10 --max-time 45 --output /dev/null --write-out "HTTP %{http_code}\n" "$repo/$path"; then
                ok=1
            fi
        done
        [[ "$ok" == 1 ]] || { echo "Both official Maven Central endpoints unavailable" >&2; exit 1; }
    '
    # Keep one upstream build invocation so built-dependency markers remain valid.
    ./scripts/run-docker.sh ./build-package.sh -a aarch64 \
        -o /home/builder/termux-packages/output/ventry-ci-aarch64 "${packages[@]}"
) 2>&1 | tee "$out/evidence/package-build.log"
python3 "$here/collect-debs.py" "$src/output/ventry-ci-aarch64" "$out/apt/pool/main" aarch64
(
    cd "$out/apt"
    for arch in all aarch64; do
        directory="dists/stable/main/binary-$arch"
        mkdir -p "$directory"
        dpkg-scanpackages --multiversion --arch "$arch" pool /dev/null > "$directory/Packages"
        gzip -n -c "$directory/Packages" > "$directory/Packages.gz"
    done
    apt-ftparchive -o APT::FTPArchive::Release::Suite=stable \
        -o APT::FTPArchive::Release::Codename=stable \
        -o 'APT::FTPArchive::Release::Architectures=aarch64 all' \
        -o APT::FTPArchive::Release::Components=main release dists/stable > "$out/Release"
    mv "$out/Release" dists/stable/Release
    gpg --batch --local-user "$fingerprint" --clearsign --output dists/stable/InRelease dists/stable/Release
    gpgv --keyring "$out/validation-public.gpg" dists/stable/InRelease
    find pool -type f -name '*.deb' -print | sort | xargs -r sha256sum > "$out/evidence/package-sha256.txt"
)
(
    cd "$out/bootstrap"
    repo_uri=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).as_uri())' "$out/apt")
    "$src/scripts/generate-bootstraps.sh" --pm apt --architectures aarch64 --repository "$repo_uri"
    unzip -t bootstrap-aarch64.zip
    sha256sum bootstrap-aarch64.zip > "$out/evidence/bootstrap-sha256.txt"
    unzip -p bootstrap-aarch64.zip etc/apt/sources.list > "$out/evidence/apt-sources.txt"
    grep -Fx 'deb https://ventry-build.invalid/apt/main/ stable main' "$out/evidence/apt-sources.txt"
)
echo "NATIVE_AARCH64_VALIDATION_OK (ephemeral key, no release artifact)"
