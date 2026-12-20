import unittest
from slugify import slugify


class T(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello, World!"), "hello-world")

    def test_accents(self):
        self.assertEqual(slugify("  Caf\u00e9  au lait "), "cafe-au-lait")
        self.assertEqual(slugify("\u00dcn\u00ef"), "uni")

    def test_runs_collapse(self):
        self.assertEqual(slugify("a--b__c"), "a-b-c")

    def test_empty(self):
        self.assertEqual(slugify("---"), "")
        self.assertEqual(slugify(""), "")

    def test_digits(self):
        self.assertEqual(slugify("Top 10 tips"), "top-10-tips")
