import unittest
from intervals import merge_intervals


class T(unittest.TestCase):
    def test_overlap(self):
        self.assertEqual(merge_intervals([(5, 8), (1, 3), (2, 4)]), [(1, 4), (5, 8)])

    def test_touching_merges(self):
        self.assertEqual(merge_intervals([(1, 2), (2, 3)]), [(1, 3)])

    def test_contained(self):
        self.assertEqual(merge_intervals([(1, 10), (2, 3)]), [(1, 10)])

    def test_empty(self):
        self.assertEqual(merge_intervals([]), [])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            merge_intervals([(3, 1)])

    def test_input_not_changed(self):
        data = [(5, 8), (1, 3)]
        merge_intervals(data)
        self.assertEqual(data, [(5, 8), (1, 3)])
