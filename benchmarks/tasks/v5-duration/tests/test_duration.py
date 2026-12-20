import unittest
from duration import parse_duration


class T(unittest.TestCase):
    def test_single(self):
        self.assertEqual(parse_duration("45s"), 45)
        self.assertEqual(parse_duration("2d"), 172800)

    def test_combined(self):
        self.assertEqual(parse_duration("1h30m"), 5400)
        self.assertEqual(parse_duration("2d 4h"), 187200)
        self.assertEqual(parse_duration("1m 1s"), 61)

    def test_invalid(self):
        for bad in ["", "   ", "10", "abc", "5x", "1h 30", "h"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_duration(bad)
