from collections import OrderedDict
from functools import wraps


def memoize(maxsize=128):
    """Decorator factory: remember results of a function by its positional args.

    Keeps at most maxsize results and drops the least recently used one when
    full (a cache hit counts as a use). The wrapped function gets a
    cache_info() method returning {"hits": int, "misses": int}.
    """
    def decorate(fn):
        store = OrderedDict()
        stats = {"hits": 0, "misses": 0}

        @wraps(fn)
        def wrapper(*args):
            if args in store:
                store.move_to_end(args)
                stats["hits"] += 1
                return store[args]
            stats["misses"] += 1
            value = fn(*args)
            store[args] = value
            if len(store) > maxsize:
                store.popitem(last=False)
            return value

        wrapper.cache_info = lambda: dict(stats)
        return wrapper

    return decorate
