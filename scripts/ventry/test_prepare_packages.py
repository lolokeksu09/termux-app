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

    def test_foot_mirror_preserves_digest(self):
        original = ('TERMUX_PKG_VERSION="1.21.0"\n'
                    'TERMUX_PKG_SRCURL=https://codeberg.org/dnkl/foot/archive/${TERMUX_PKG_VERSION}.tar.gz\n'
                    'TERMUX_PKG_SHA256=b93b196a3fbab86678c54be627557bdc7b1fc8042d99b14c4a74b149f60bcd52\n')
        updated = prepare.fix_foot_source(original)
        self.assertIn("mirrors.edge.kernel.org/gentoo/distfiles/1e/foot-", updated)
        self.assertEqual(original.splitlines()[-1], updated.splitlines()[-1])
        with self.assertRaises(ValueError):
            prepare.fix_foot_source(original.replace("1.21.0", "1.22.0"))


if __name__ == "__main__":
    unittest.main()
