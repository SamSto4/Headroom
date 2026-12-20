from functools import wraps


def memoize(maxsize=128):
    def decorate(fn):
        store = {}
        stats = {"hits": 0, "misses": 0}

        @wraps(fn)
        def wrapper(*args):
            if args in store:
                stats["hits"] += 1
                return store[args]
            stats["misses"] += 1
            value = fn(*args)
            store[args] = value
            if len(store) > maxsize:
                store.pop(next(iter(store)))
            return value

        wrapper.cache_info = lambda: dict(stats)
        return wrapper

    return decorate
