import importlib.util
import pathlib
import unittest
import subprocess
import tempfile

spec = importlib.util.spec_from_file_location("prepare", pathlib.Path(__file__).with_name("prepare-packages.py"))
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class TestOverlay(unittest.TestCase):
    def test_exact_anchor(self):
        self.assertEqual(prepare.replace_once("abc", "b", "B"), "aBc")
        for text in ("ac", "abbc"):
            with self.assertRaises(ValueError):
                prepare.replace_once(text, "b", "B")

    def test_repository_url(self):
        self.assertEqual(prepare.validate_url("https://example.org/apt/main/"),
                         "https://example.org/apt/main")
        for url in ("http://example.org/apt", "https://packages.termux.dev/apt",
                    "https://x.org/a;echo", "https://u:p@x.org/a", "https://x.org/a?b=c"):
            with self.assertRaises(ValueError):
                prepare.validate_url(url)

    def test_overlay(self):
        properties = ('TERMUX_APP__PACKAGE_NAME="com.termux"\n'
                      'TERMUX_APP__NAMESPACE="com.termux"\n'
                      'TERMUX_REPO_APP__PACKAGE_NAME="com.termux"\n')
        apt = ('echo "# The main termux repository, with cloudflare cache"\n'
               'echo "deb https://packages-cf.termux.dev/apt/termux-main/ stable main"\n'
               'echo "# The main termux repository, without cloudflare cache"\n'
               'echo "# deb https://packages.termux.dev/apt/termux-main/ stable main"\n')
        keys = ('TERMUX_PKG_DESCRIPTION="GPG public keys for the official Termux repositories"\n'
                '\t# Maintainer-specific keys.\n\tinstall upstream.gpg\n'
                '\t# Create symlinks under all GPG_DIRs\n')
        tools = 'termux_step_post_make_install() {\n}\n'
        p, a, k, t = prepare.transform(properties, apt, keys, tools, "https://example.org/apt")
        self.assertIn('TERMUX_APP__PACKAGE_NAME="dev.ventry.terminal"', p)
        self.assertIn('TERMUX_APP__NAMESPACE="com.termux"', p)
        self.assertIn('TERMUX_REPO_APP__PACKAGE_NAME="com.termux"', p)
        self.assertNotIn("packages.termux.dev", a)
        self.assertNotIn("upstream.gpg", k)
        self.assertIn("ventry-archive.gpg", k)
        self.assertIn("https://example.org/apt/", t)
        with self.assertRaises(ValueError):
            prepare.transform(p, apt, keys, tools, "https://example.org/apt")

    def test_bundled_foot_terminfo(self):
        parts = []
        for field in ("TERMUX_PKG_VERSION", "TERMUX_PKG_SRCURL", "TERMUX_PKG_SHA256"):
            indent = " " * (20 if field == "TERMUX_PKG_VERSION" else 19)
            parts.append(field + '=("keep"\n' + indent +
                         '"$(. "$TERMUX_SCRIPTDIR/x11-packages/alacritty/build.sh"; echo "$' + field + '")"\n' +
                         indent + '"$(. "$TERMUX_SCRIPTDIR/x11-packages/foot/build.sh"; echo "$' + field + '")")\n')
        recipe = "".join(parts) + (
            '\tcp "$TERMUX_PKG_TMPDIR"/full-terminfo/f/foot{,+base,-direct} "$TI/f/"\n'
            "\t# Upstream instructions for building foot's terminfo\n"
            "\t# See: https://codeberg.org/dnkl/foot/src/branch/master/INSTALL.md#terminfo\n"
            "\tsed 's/@default_terminfo@/foot/g' \"$TERMUX_PKG_SRCDIR/foot/foot.info\" | \\\n"
            "\ttic -x -e foot,foot-direct -o \"$TI\" -\n")
        updated = prepare.retain_bundled_foot_terminfo(recipe)
        self.assertNotIn("x11-packages/foot/build.sh", updated)
        self.assertNotIn("/foot/foot.info", updated)
        self.assertEqual(updated.count("x11-packages/alacritty/build.sh"), 3)
        self.assertIn('full-terminfo/f/foot{,+base,-direct}', updated)
        with self.assertRaises(ValueError):
            prepare.retain_bundled_foot_terminfo(recipe.replace("full-terminfo/f/", "missing/"))

    def test_docbook_archive_migration_preserves_hashes(self):
        old = 'termux_download "https://docbook.org/xml/'
        original = "".join(old + str(i) + '.zip" \\\n' + "a" * 64 + "\n"
                           for i in range(5))
        updated = prepare.fix_docbook_sources(original)
        self.assertEqual(updated.count("https://archive.docbook.org/xml/"), 5)
        self.assertEqual(updated.replace("archive.docbook.org", "docbook.org"), original)
        with self.assertRaises(ValueError):
            prepare.fix_docbook_sources(original + original)


    def test_debianutils_snapshot_preserves_version_checksum_and_filename(self):
        prefix = "https://deb.debian.org/debian"
        snapshot = "https://snapshot.debian.org/archive/debian/20241115T204403Z"
        checksum = "0053dcfd89e5c7dbfb2632450c00af6b8a646eeaaf185bbc8f2915488f994fe5"
        recipe = ('TERMUX_PKG_VERSION="5.21"\n'
                  f'TERMUX_PKG_SRCURL={prefix}/pool/main/d/debianutils/debianutils_${{TERMUX_PKG_VERSION}}.tar.xz\n'
                  f'TERMUX_PKG_SHA256={checksum}\n')
        updated = prepare.fix_debianutils_source(recipe)
        self.assertEqual(updated.replace(snapshot, prefix), recipe)
        result = subprocess.run(
            ["bash", "-ec", updated + '\nprintf "%s\\n" "$TERMUX_PKG_SRCURL"'],
            check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(),
                         snapshot + "/pool/main/d/debianutils/debianutils_5.21.tar.xz")
        for invalid in (recipe.replace("5.21", "5.22"), recipe.replace(checksum, "0" * 64),
                        recipe.replace(prefix, "https://example.org"), recipe + recipe, updated):
            with self.assertRaises(ValueError):
                prepare.fix_debianutils_source(invalid)

    def test_dos2unix_migration_preserves_version_checksum_and_filename(self):
        old = "https://waterlan.home.xs4all.nl/dos2unix"
        new = "https://downloads.sourceforge.net/dos2unix"
        checksum = "264742446608442eb48f96c20af6da303cb3a92b364e72cb7e24f88239c4bf3a"
        recipe = ('TERMUX_PKG_VERSION=7.5.2\n'
                  f'TERMUX_PKG_SRCURL={old}/dos2unix-${{TERMUX_PKG_VERSION}}.tar.gz\n'
                  f'TERMUX_PKG_SHA256={checksum}\n')
        updated = prepare.fix_dos2unix_source(recipe)
        self.assertEqual(updated.replace(new, old), recipe)
        result = subprocess.run(
            ["bash", "-ec", updated + '\nprintf "%s\\n" "$TERMUX_PKG_SRCURL"'],
            check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), new + "/dos2unix-7.5.2.tar.gz")
        for invalid in (recipe.replace("7.5.2", "7.5.3"),
                        recipe.replace(checksum, "0" * 64),
                        recipe.replace(old, "https://example.org"), recipe + recipe, updated):
            with self.assertRaises(ValueError):
                prepare.fix_dos2unix_source(invalid)

    def test_nano_versioned_archive_preserves_pin_and_filename(self):
        old = "https://nano-editor.org/dist/latest"
        new = "https://nano-editor.org/dist/v8"
        checksum = "551b717b2e28f7e90f749323686a1b5bbbd84cfa1390604d854a3ca3778f111e"
        recipe = ('TERMUX_PKG_VERSION="8.3"\n'
                  f'TERMUX_PKG_SRCURL={old}/nano-$TERMUX_PKG_VERSION.tar.xz\n'
                  f'TERMUX_PKG_SHA256={checksum}\n')
        updated = prepare.fix_nano_source(recipe)
        self.assertEqual(updated.replace(new, old), recipe)
        output = subprocess.check_output(
            ["bash", "-ec", updated + '\nprintf "%s\\n" "$TERMUX_PKG_SRCURL"'],
            text=True)
        self.assertEqual(output.strip(), new + "/nano-8.3.tar.xz")
        for invalid in (recipe.replace("8.3", "8.4"),
                        recipe.replace(checksum, "0" * 64),
                        recipe + recipe, updated):
            with self.assertRaises(ValueError):
                prepare.fix_nano_source(invalid)

    def test_termux_am_selects_reachable_maven_endpoint(self):
        recipe = 'TERMUX_PKG_VERSION=0.8.0\ntermux_step_post_get_source() {\n}\n'
        updated = prepare.fix_termux_am_repositories(recipe)
        subprocess.run(["bash", "-n"], input=updated, text=True, check=True)
        original = ("buildscript {\n    repositories {\n        google()\n"
                    "        mavenCentral()\n    }\n}\nallprojects {\n"
                    "    repositories {\n        google()\n        mavenCentral()\n    }\n}\n")
        mirror = "https://maven-central.storage-download.googleapis.com/maven2"
        central = "https://repo.maven.apache.org/maven2"
        alternate = "https://repo1.maven.org/maven2"
        script = ('set -e\nTERMUX_PKG_SRCDIR="$1"\n'
                  'termux_error_exit() { echo "$*" >&2; return 1; }\n'
                  'curl() {\n'
                  '    [[ "${!#}" == */kotlin-stdlib-jdk8-1.7.10.pom ]] || return 2\n'
                  '    printf "%s\\n" "${!#}" >> "$TERMUX_PKG_SRCDIR/probes"\n'
                  '    [[ "${!#}" == "$MAVEN_TEST_ENDPOINT/"* ]]\n'
                  '}\n'
                  'MAVEN_TEST_ENDPOINT="$2"\n'
                  + updated + '\ntermux_step_post_get_source\n')
        with tempfile.TemporaryDirectory() as directory:
            gradle = pathlib.Path(directory) / "build.gradle"
            probes = gradle.with_name("probes")
            cmd = ["bash", "-c", script, "test", directory]
            for endpoint, attempted in ((mirror, [mirror]), (alternate, [mirror, central, alternate])):
                with self.subTest(endpoint=endpoint):
                    gradle.write_text(original)
                    probes.write_text("")
                    subprocess.run([*cmd, endpoint], check=True, capture_output=True, text=True)
                    self.assertEqual(gradle.read_text(), original.replace(
                        "mavenCentral()", f'maven {{ url "{endpoint}" }}'))
                    self.assertEqual(
                        [line.partition("/maven2/")[0] + "/maven2"
                         for line in probes.read_text().splitlines()], attempted)
            expected = gradle.read_text()
            result = subprocess.run([*cmd, mirror], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(gradle.read_text(), expected)
            gradle.write_text("mavenCentral()\n")
            result = subprocess.run([*cmd, mirror], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(gradle.read_text(), "mavenCentral()\n")
            gradle.write_text(original)
            result = subprocess.run([*cmd, ""], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No approved Maven Central endpoint", result.stderr)
            self.assertEqual(gradle.read_text(), original)
        for changed in (recipe.replace("0.8.0", "0.9.0"), updated,
                        recipe.replace("termux_step_post_get_source", "unexpected")):
            with self.assertRaises(ValueError):
                prepare.fix_termux_am_repositories(changed)


if __name__ == "__main__":
    unittest.main()
