import unittest
from inventory import Inventory, InsufficientStock


class T(unittest.TestCase):
    def test_remove(self):
        inv = Inventory()
        inv.add("a", 5)
        inv.remove("a", 2)
        self.assertEqual(inv.stock("a"), 3)

    def test_remove_all(self):
        inv = Inventory()
        inv.add("a", 2)
        inv.remove("a", 2)
        self.assertEqual(inv.stock("a"), 0)

    def test_too_much_changes_nothing(self):
        inv = Inventory()
        inv.add("a", 2)
        with self.assertRaises(InsufficientStock):
            inv.remove("a", 3)
        self.assertEqual(inv.stock("a"), 2)

    def test_unknown_sku(self):
        with self.assertRaises(InsufficientStock):
            Inventory().remove("zzz", 1)

    def test_bad_qty(self):
        inv = Inventory()
        inv.add("a", 1)
        for q in (0, -1):
            with self.assertRaises(ValueError):
                inv.remove("a", q)

    def test_is_exception_subclass(self):
        self.assertTrue(issubclass(InsufficientStock, Exception))
