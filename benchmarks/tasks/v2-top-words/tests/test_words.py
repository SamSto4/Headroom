import unittest
from words import top_words


class T(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(top_words("the cat the dog the end", 1), [("the", 3)])

    def test_ties_alphabetical(self):
        self.assertEqual(top_words("b a b a c", 3), [("a", 2), ("b", 2), ("c", 1)])

    def test_case_and_punctuation(self):
        self.assertEqual(top_words("Don't stop. DON'T go!", 2), [("don't", 2), ("go", 1)])

    def test_limit_and_empty(self):
        self.assertEqual(top_words("x y z", 2), [("x", 1), ("y", 1)])
        self.assertEqual(top_words("", 5), [])
