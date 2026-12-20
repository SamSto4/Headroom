import unittest
from bucket import TokenBucket


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class T(unittest.TestCase):
    def test_starts_full_then_empties(self):
        b = TokenBucket(3, 1, clock=Clock())
        self.assertEqual([b.allow() for _ in range(4)], [True, True, True, False])

    def test_refills_over_time(self):
        c = Clock()
        b = TokenBucket(2, 1, clock=c)
        b.allow(2)
        self.assertFalse(b.allow())
        c.t = 1.0
        self.assertTrue(b.allow())
        self.assertFalse(b.allow())

    def test_never_above_capacity(self):
        c = Clock()
        b = TokenBucket(2, 1, clock=c)
        c.t = 100.0
        self.assertEqual([b.allow() for _ in range(3)], [True, True, False])

    def test_multi_token_request(self):
        b = TokenBucket(5, 1, clock=Clock())
        self.assertTrue(b.allow(5))
        self.assertFalse(b.allow(1))

    def test_refusal_keeps_tokens(self):
        b = TokenBucket(2, 1, clock=Clock())
        self.assertFalse(b.allow(3))
        self.assertTrue(b.allow(2))
