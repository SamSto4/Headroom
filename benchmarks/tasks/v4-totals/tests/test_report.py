import unittest
from report import totals_by_category


class T(unittest.TestCase):
    def test_sums(self):
        rows = [{"category": "food", "amount": 3}, {"category": "food", "amount": "4.5"}]
        self.assertEqual(totals_by_category(rows), {"food": 7.5})

    def test_float_noise_removed(self):
        rows = [{"category": "a", "amount": "0.1"}, {"category": "a", "amount": "0.2"}]
        self.assertEqual(totals_by_category(rows), {"a": 0.3})

    def test_blank_and_missing_category(self):
        rows = [{"category": " ", "amount": 1}, {"amount": 2}]
        self.assertEqual(totals_by_category(rows), {"uncategorised": 3.0})

    def test_empty(self):
        self.assertEqual(totals_by_category([]), {})
