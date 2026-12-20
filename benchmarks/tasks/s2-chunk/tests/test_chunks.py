import unittest
from chunks import chunk


class T(unittest.TestCase):
    def test_even(self):
        self.assertEqual(chunk([1, 2, 3, 4], 2), [[1, 2], [3, 4]])

    def test_remainder_kept(self):
        self.assertEqual(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])

    def test_bigger_than_seq(self):
        self.assertEqual(chunk([1, 2], 5), [[1, 2]])

    def test_empty(self):
        self.assertEqual(chunk([], 3), [])

    def test_bad_size(self):
        for size in (0, -1):
            with self.assertRaises(ValueError):
                chunk([1], size)

    def test_string_input(self):
        self.assertEqual(chunk("abcde", 2), [["a", "b"], ["c", "d"], ["e"]])
