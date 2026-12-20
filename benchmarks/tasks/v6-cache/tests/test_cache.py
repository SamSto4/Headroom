import unittest
from cache import memoize


class T(unittest.TestCase):
    def test_caches(self):
        calls = []

        @memoize()
        def f(x):
            calls.append(x)
            return x * 2

        self.assertEqual((f(2), f(2)), (4, 4))
        self.assertEqual(calls, [2])
        self.assertEqual(f.cache_info(), {"hits": 1, "misses": 1})

    def test_evicts_least_recently_used(self):
        calls = []

        @memoize(maxsize=2)
        def f(x):
            calls.append(x)
            return x

        f(1); f(2); f(1); f(3)   # 2 is the least recently used and is dropped
        f(1)                      # still cached
        self.assertEqual(calls, [1, 2, 3])
        f(2)                      # was dropped, so computed again
        self.assertEqual(calls, [1, 2, 3, 2])
