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


def fix_termux_am_repositories(recipe):
    """Use both official Maven Central HTTPS endpoints without changing versions."""
    if "TERMUX_PKG_VERSION=0.8.0\n" not in recipe:
        raise ValueError("Unexpected termux-am recipe version")
    anchor = "termux_step_post_get_source() {\n"
    patch = (
        "\tlocal gradle_file=\"$TERMUX_PKG_SRCDIR/build.gradle\"\n"
        "\t[[ $(grep -c '^[[:space:]]*mavenCentral()[[:space:]]*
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
    target = root / "packages/termux-keyring/ventry-archive.gpg"
    if target.exists():
        raise ValueError("Unexpected archive key file in clean source")
    for p, content in zip(paths, outputs):
        p.write_text(content)
    ncurses.write_text(ncurses_recipe)
    docbook.write_text(docbook_recipe)
    termux_am = root / "packages/termux-am/build.sh"
    termux_am.write_text(fix_termux_am_repositories(termux_am.read_text()))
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
 \"$gradle_file\") -eq 2 ]] || termux_error_exit \"Unexpected Maven Central declarations\"\n"
        "\tsed -i '/^[[:space:]]*mavenCentral()[[:space:]]*$/i\\        maven { url \"https://repo1.maven.org/maven2\" }' \"$gradle_file\"\n"
    )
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
    target = root / "packages/termux-keyring/ventry-archive.gpg"
    if target.exists():
        raise ValueError("Unexpected archive key file in clean source")
    for p, content in zip(paths, outputs):
        p.write_text(content)
    ncurses.write_text(ncurses_recipe)
    docbook.write_text(docbook_recipe)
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
