def memoize(maxsize=128):
    """Decorator factory: remember results of a function by its positional args.

    Keeps at most maxsize results and drops the least recently used one when
    full (a cache hit counts as a use). The wrapped function gets a
    cache_info() method returning {"hits": int, "misses": int}.
    """
    raise NotImplementedError
