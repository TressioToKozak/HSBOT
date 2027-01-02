"""Bounded reuse of deterministic recognition on identical image inputs."""
from collections import OrderedDict
from copy import deepcopy
from hashlib import sha256
from threading import Lock


class PixelCache:
    def __init__(self, capacity=128):
        self.capacity = capacity
        self.entries = OrderedDict()
        self.lock = Lock()
        self.hits = 0
        self.misses = 0

    def read(self, image, options, compute):
        key = (image.shape, image.dtype.str, sha256(memoryview(image) if image.flags.c_contiguous else image.tobytes()).digest(), options)
        with self.lock:
            if key in self.entries:
                self.hits += 1
                self.entries.move_to_end(key)
                return deepcopy(self.entries[key])
            self.misses += 1
        result = compute()
        with self.lock:
            self.entries[key] = deepcopy(result)
            self.entries.move_to_end(key)
            if len(self.entries) > self.capacity:
                self.entries.popitem(last=False)
        return result

    def stats(self):
        with self.lock:
            return dict(hits=self.hits, misses=self.misses, entries=len(self.entries))
