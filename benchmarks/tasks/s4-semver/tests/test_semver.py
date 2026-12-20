import unittest
from semver import compare_versions as cv


class T(unittest.TestCase):
    def test_numeric_not_text(self):
        self.assertEqual(cv("1.10.0", "1.9.0"), 1)
        self.assertEqual(cv("1.2.3", "1.2.3"), 0)
        self.assertEqual(cv("0.9.0", "1.0.0"), -1)

    def test_prerelease_is_lower(self):
        self.assertEqual(cv("1.0.0-alpha", "1.0.0"), -1)
        self.assertEqual(cv("1.0.0", "1.0.0-rc.1"), 1)

    def test_prerelease_order(self):
        self.assertEqual(cv("1.0.0-alpha", "1.0.0-alpha.1"), -1)
        self.assertEqual(cv("1.0.0-alpha.2", "1.0.0-alpha.10"), -1)
        self.assertEqual(cv("1.0.0-alpha.1", "1.0.0-alpha.beta"), -1)
        self.assertEqual(cv("1.0.0-beta", "1.0.0-alpha"), 1)

    def test_build_ignored(self):
        self.assertEqual(cv("1.0.0+a", "1.0.0+b"), 0)

    def test_invalid(self):
        for bad in ["1.0", "x.y.z", "", "1.0.0.0", "v1.0.0"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    cv(bad, "1.0.0")
