"""Short-lived exact-query embedding cache isolated by conversation."""
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from time import monotonic


class ExactEmbeddingCache:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = Lock()
        self.entries = OrderedDict()

    def embed(self, *, scope, model, query, compute, capacity, ttl):
        if not scope or capacity <= 0:
            return compute(query)
        # Never store the raw question or share a result between chats.
        key = (scope, model, sha256(query.encode("utf-8")).digest())
        with self.lock:
            now = self.clock()
            for expired in [k for k, (deadline, _) in self.entries.items() if deadline <= now]:
                self.entries.pop(expired)
            if key in self.entries:
                deadline, vector = self.entries.pop(key)
                self.entries[key] = (deadline, vector)
                return list(vector)
        # Provider calls do not run under a shared lock. Concurrent misses
        # may compute the same vector twice without blocking unrelated users.
        vector = tuple(compute(query))
        with self.lock:
            self.entries[key] = (self.clock() + ttl, vector)
            self.entries.move_to_end(key)
            while len(self.entries) > capacity:
                self.entries.popitem(last=False)
        return list(vector)
