import unittest
from pager import paginate


class T(unittest.TestCase):
    def test_first_page(self):
        self.assertEqual(paginate(list(range(10)), 1, 4), [0, 1, 2, 3])

    def test_last_partial_page(self):
        self.assertEqual(paginate(list(range(10)), 3, 4), [8, 9])

    def test_past_end(self):
        self.assertEqual(paginate(list(range(10)), 4, 4), [])

    def test_bad_per_page(self):
        with self.assertRaises(ValueError):
            paginate([1], 1, 0)

    def test_page_zero_is_empty(self):
        self.assertEqual(paginate([1, 2, 3], 0, 2), [])
