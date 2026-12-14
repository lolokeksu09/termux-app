#!/usr/bin/env python3
"""Apply a small, checked overlay to the pinned upstream Termux package sources."""
import argparse
import pathlib
import re
import subprocess
from urllib.parse import urlsplit

PIN = "5a6d1c1eb868795dce83a6c269387b9f82d21805"
PACKAGE = "dev.ventry.terminal"
UPSTREAM = "com.termux"


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected exactly one upstream anchor: {old!r}")
    return text.replace(old, new, 1)


def validate_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or
            parsed.password or parsed.query or parsed.fragment or
            not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/[A-Za-z0-9._/-]+", url)):
        raise ValueError("Provide the dedicated HTTPS APT repository URL")
    if parsed.hostname.endswith(".termux.dev") or parsed.hostname == "termux.dev":
        raise ValueError("Original Termux repositories contain incompatible packages")
    return url.rstrip("/")


def transform(properties, apt, keyring, tools, url):
    url = validate_url(url)
    properties = replace_once(
        properties, 'TERMUX_APP__PACKAGE_NAME="com.termux"',
        'TERMUX_APP__PACKAGE_NAME="dev.ventry.terminal"')
    # Deliberately leave TERMUX_REPO_APP__PACKAGE_NAME=com.termux.
    # Upstream build-package.sh consequently rejects downloading original binary deps.
    if 'TERMUX_APP__NAMESPACE="com.termux"' not in properties:
        raise ValueError("Java namespace must stay com.termux")
    if 'TERMUX_REPO_APP__PACKAGE_NAME="com.termux"' not in properties:
        raise ValueError("Original binary dependency guard missing")

    apt = replace_once(apt, 'echo "deb https://packages-cf.termux.dev/apt/termux-main/ stable main"',
                       'echo "deb ' + url + '/ stable main"')
    apt = replace_once(apt, 'echo "# deb https://packages.termux.dev/apt/termux-main/ stable main"',
                       'echo "# Ventry prefix; do not enable upstream binary repositories"')
    apt = replace_once(apt, 'echo "# The main termux repository, with cloudflare cache"',
                       'echo "# Ventry Terminal main repository"')
    apt = replace_once(apt, 'echo "# The main termux repository, without cloudflare cache"',
                       'echo "# Packages rebuilt for dev.ventry.terminal"')

    start = keyring.index("\t# Maintainer-specific keys.")
    end = keyring.index("\t# Create symlinks under all GPG_DIRs", start)
    keyring = keyring[:start] + (
        '\t# Only the dedicated Ventry public repository key is trusted.\n'
        '\tinstall -Dm600 "$TERMUX_PKG_BUILDER_DIR/ventry-archive.gpg" "$GPG_SHARE_DIR"\n\n'
    ) + keyring[end:]
    keyring = replace_once(keyring,
        'TERMUX_PKG_DESCRIPTION="GPG public keys for the official Termux repositories"',
        'TERMUX_PKG_DESCRIPTION="Ventry Terminal archive public key"')

    # Preserve pkg's mirror selection mechanism, but no mirror may point to upstream.
    tools = replace_once(tools, 'termux_step_post_make_install() {\n',
        'termux_step_post_make_install() {\n'
        '\tlocal mirror_dir="$TERMUX_PREFIX/etc/termux/mirrors"\n'
        '\t[[ -f "$mirror_dir/default" ]] || termux_error_exit "Missing mirror defaults"\n'
        '\twhile IFS= read -r -d "" mirror; do\n'
        '\t\tprintf \'MAIN="%s"\\nWEIGHT=1\\n\' "' + url + '/" > "$mirror"\n'
        '\tdone < <(find "$mirror_dir" -type f -print0)\n')
    return properties, apt, keyring, tools


def retain_bundled_foot_terminfo(recipe):
    """Keep the pinned ncurses foot entries; remove only the optional refresh."""
    if 'cp "$TERMUX_PKG_TMPDIR"/full-terminfo/f/foot{,+base,-direct} "$TI/f/"' not in recipe:
        raise ValueError("Pinned ncurses recipe does not retain bundled foot entries")
    for field in ("TERMUX_PKG_VERSION", "TERMUX_PKG_SRCURL", "TERMUX_PKG_SHA256"):
        old = '                   "$(. "$TERMUX_SCRIPTDIR/x11-packages/foot/build.sh"; echo "$' + field + '")")'
        # Version array has one extra indentation space.
        if field == "TERMUX_PKG_VERSION":
            old = " " + old
        previous = recipe.index(old)
        if recipe.count(old) != 1 or recipe[previous-1] != "\n":
            raise ValueError("Unexpected foot array entry: " + field)
        # Close the preceding array entry instead of leaving a dangling element.
        if not recipe[:previous].endswith(')"\n'):
            raise ValueError("Unexpected preceding array item")
        recipe = recipe[:previous-1] + ")" + recipe[previous+len(old):]
    refresh = (
        "\t# Upstream instructions for building foot's terminfo\n"
        "\t# See: https://codeberg.org/dnkl/foot/src/branch/master/INSTALL.md#terminfo\n"
        "\tsed 's/@default_terminfo@/foot/g' \"$TERMUX_PKG_SRCDIR/foot/foot.info\" | \\\n"
        "\ttic -x -e foot,foot-direct -o \"$TI\" -\n"
    )
    recipe = replace_once(recipe, refresh,
        "\t# Ventry: retain bundled foot terminfo; no external archive refresh.\n")
    if "x11-packages/foot/build.sh" in recipe or "/foot/foot.info" in recipe:
        raise ValueError("Unexpected remaining external foot source")
    return recipe


def fix_docbook_sources(recipe):
    """Backport upstream's archive host migration, preserving every checksum."""
    old = 'termux_download "https://docbook.org/xml/'
    new = 'termux_download "https://archive.docbook.org/xml/'
    if recipe.count(old) != 5:
        raise ValueError("Unexpected DocBook download declarations")
    return recipe.replace(old, new)


def fix_debianutils_source(recipe):
    """Use Debian's timestamped archive without changing the source bytes."""
    version = 'TERMUX_PKG_VERSION="5.21"'
    checksum = 'TERMUX_PKG_SHA256=0053dcfd89e5c7dbfb2632450c00af6b8a646eeaaf185bbc8f2915488f994fe5'
    if not {version, checksum}.issubset(recipe.splitlines()):
        raise ValueError("Unexpected debianutils source version or checksum")
    path = "/pool/main/d/debianutils/debianutils_${TERMUX_PKG_VERSION}.tar.xz"
    old = "TERMUX_PKG_SRCURL=https://deb.debian.org/debian" + path
    new = "TERMUX_PKG_SRCURL=https://snapshot.debian.org/archive/debian/20241115T204403Z" + path
    return replace_once(recipe, old + "\n", new + "\n")


def fix_dos2unix_source(recipe):
    """Use the maintainer's SourceForge release with the original SHA-256."""
    version = "TERMUX_PKG_VERSION=7.5.2"
    checksum = "TERMUX_PKG_SHA256=264742446608442eb48f96c20af6da303cb3a92b364e72cb7e24f88239c4bf3a"
    if not {version, checksum}.issubset(recipe.splitlines()):
        raise ValueError("Unexpected dos2unix source version or checksum")
    old = "TERMUX_PKG_SRCURL=https://waterlan.home.xs4all.nl/dos2unix/dos2unix-${TERMUX_PKG_VERSION}.tar.gz\n"
    new = "TERMUX_PKG_SRCURL=https://downloads.sourceforge.net/dos2unix/dos2unix-${TERMUX_PKG_VERSION}.tar.gz\n"
    return replace_once(recipe, old, new)


def fix_nano_source(recipe):
    """Use the versioned maintainer archive with the original SHA-256."""
    version = 'TERMUX_PKG_VERSION="8.3"'
    checksum = "TERMUX_PKG_SHA256=551b717b2e28f7e90f749323686a1b5bbbd84cfa1390604d854a3ca3778f111e"
    if not {version, checksum}.issubset(recipe.splitlines()):
        raise ValueError("Unexpected nano source version or checksum")
    old = "TERMUX_PKG_SRCURL=https://nano-editor.org/dist/latest/nano-$TERMUX_PKG_VERSION.tar.xz\n"
    new = "TERMUX_PKG_SRCURL=https://nano-editor.org/dist/v8/nano-$TERMUX_PKG_VERSION.tar.xz\n"
    return replace_once(recipe, old, new)


def fix_termux_am_repositories(recipe):
    """Select a working Central mirror before Gradle resolves dependencies."""
    if "TERMUX_PKG_VERSION=0.8.0\n" not in recipe:
        raise ValueError("Unexpected termux-am recipe version")
    anchor = "termux_step_post_get_source() {\n"
    if "maven_central_probe" in recipe:
        raise ValueError("Unexpected existing Maven Central selector")
    patch = r'''    local gradle_file="$TERMUX_PKG_SRCDIR/build.gradle"
    local maven_central_probe=org/jetbrains/kotlin/kotlin-stdlib-jdk8/1.7.10/kotlin-stdlib-jdk8-1.7.10.pom
    local maven_central_url
    [[ $(grep -c '^[[:space:]]*mavenCentral()[[:space:]]*$' "$gradle_file") -eq 2 ]] || { termux_error_exit "Unexpected Maven Central declarations"; return 1; }
    # Do not leave a rate-limited repo in Gradle's lookup chain. Probe inside
    # the same builder, then use exactly one Maven Central URL in both scopes.
    for maven_central_url in \
        https://maven-central.storage-download.googleapis.com/maven2 \
        https://repo.maven.apache.org/maven2 \
        https://repo1.maven.org/maven2; do
        printf 'Maven Central probe: %s\n' "$maven_central_url"
        if curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
            --connect-timeout 10 --max-time 45 --output /dev/null --write-out 'HTTP %{http_code}\n' \
            "$maven_central_url/$maven_central_probe"; then
            sed -i -E 's|^([[:space:]]*)mavenCentral\(\)[[:space:]]*$|\1maven { url "'"${maven_central_url}"'" }|' "$gradle_file"
            printf 'Maven Central selected: %s\n' "$maven_central_url"
            break
        fi
    done
    if grep -Eq '^[[:space:]]*mavenCentral\(\)[[:space:]]*$' "$gradle_file"; then
        termux_error_exit "No approved Maven Central endpoint is reachable from the builder"
        return 1
    fi
'''
    return replace_once(recipe, anchor, anchor + patch)


def prepare(root, url, key, fingerprint):
    root, key = pathlib.Path(root).resolve(), pathlib.Path(key).resolve()
    if run("git", "rev-parse", "HEAD", cwd=root) != PIN:
        raise ValueError(f"Use pinned package source revision {PIN}")
    if run("git", "status", "--porcelain", cwd=root):
        raise ValueError("Use a fresh, clean package source checkout")
    if not re.fullmatch(r"[A-Fa-f0-9]{40,64}", fingerprint):
        raise ValueError("An explicit archive signing fingerprint is required")
    blob = key.read_bytes()
    if not blob or blob.startswith(b"-----BEGIN"):
        raise ValueError("Use a binary public key exported via gpg --export")
    listing = run("gpg", "--batch", "--with-colons", "--show-keys", str(key))
    rows = [line.split(":") for line in listing.splitlines()]
    primary = [r for r in rows if r[0] == "pub"]
    fingerprints = [r[9].upper() for r in rows if r[0] == "fpr"]
    if len(primary) != 1 or not fingerprints or fingerprints[0] != fingerprint.upper():
        raise ValueError("Public key does not match the requested archive signer")
    paths = [root / p for p in ("scripts/properties.sh", "packages/apt/build.sh",
             "packages/termux-keyring/build.sh", "packages/termux-tools/build.sh")]
    outputs = transform(*(p.read_text() for p in paths), url)
    ncurses = root / "packages/ncurses/build.sh"
    ncurses_recipe = retain_bundled_foot_terminfo(ncurses.read_text())
    docbook = root / "packages/docbook-xml/build.sh"
    docbook_recipe = fix_docbook_sources(docbook.read_text())
    debianutils = root / "packages/debianutils/build.sh"
    debianutils_recipe = fix_debianutils_source(debianutils.read_text())
    dos2unix = root / "packages/dos2unix/build.sh"
    dos2unix_recipe = fix_dos2unix_source(dos2unix.read_text())
    nano = root / "packages/nano/build.sh"
    nano_recipe = fix_nano_source(nano.read_text())
    termux_am = root / "packages/termux-am/build.sh"
    termux_am_recipe = fix_termux_am_repositories(termux_am.read_text())
    target = root / "packages/termux-keyring/ventry-archive.gpg"
    if target.exists():
        raise ValueError("Unexpected archive key file in clean source")
    for p, content in zip(paths, outputs):
        p.write_text(content)
    ncurses.write_text(ncurses_recipe)
    docbook.write_text(docbook_recipe)
    debianutils.write_text(debianutils_recipe)
    dos2unix.write_text(dos2unix_recipe)
    nano.write_text(nano_recipe)
    termux_am.write_text(termux_am_recipe)
    target.write_bytes(blob)
    print("PACKAGE_OVERLAY_PREPARED", PIN, PACKAGE, url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=pathlib.Path)
    parser.add_argument("--repo-url", required=True)
    parser.add_argument("--public-key", type=pathlib.Path, required=True)
    parser.add_argument("--fingerprint", required=True)
    args = parser.parse_args()
    prepare(args.source, args.repo_url, args.public_key, args.fingerprint)
