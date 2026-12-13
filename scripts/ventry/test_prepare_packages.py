import importlib.util
import pathlib
import unittest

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


if __name__ == "__main__":
    unittest.main()
