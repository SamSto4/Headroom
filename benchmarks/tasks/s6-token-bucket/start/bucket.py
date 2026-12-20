import time


class TokenBucket:
    def __init__(self, capacity, refill_per_sec, clock=time.monotonic):
        raise NotImplementedError

    def allow(self, n=1):
        raise NotImplementedError
