"""Thread-safe complex sample ring buffer.

The buffer tracks an absolute sample counter in addition to the ring index,
so the receiver can map a detected frame start back to the absolute stream
position used for alignment and duplicate-window detection.
"""

from __future__ import annotations

import threading

import numpy as np


class ComplexRingBuffer:
    """Single-writer / multi-reader ring of complex64 samples."""

    def __init__(self, capacity: int) -> None:
        if int(capacity) <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = int(capacity)
        self._buffer = np.zeros(self.capacity, dtype=np.complex64)
        self._write = 0
        self._size = 0
        self._total = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return self._size

    @property
    def size(self) -> int:
        return len(self)

    def write(self, samples: np.ndarray) -> None:
        """Append samples, overwriting the oldest data when full."""
        data = np.asarray(samples, dtype=np.complex64).reshape(-1)
        n = int(data.size)
        if n == 0:
            return

        with self._lock:
            self._total += n
            if n >= self.capacity:
                self._buffer[:] = data[-self.capacity:]
                self._write = 0
                self._size = self.capacity
                return

            end = self._write + n
            if end <= self.capacity:
                self._buffer[self._write:end] = data
            else:
                first = self.capacity - self._write
                self._buffer[self._write:] = data[:first]
                self._buffer[:end - self.capacity] = data[first:]
            self._write = end % self.capacity
            self._size = min(self.capacity, self._size + n)

    def latest_with_index(self, n: int):
        """Return ``(copy, absolute_start)`` for the newest ``n`` samples."""
        with self._lock:
            count = min(max(int(n), 0), self._size)
            if count == 0:
                return np.empty(0, dtype=np.complex64), self._total
            start = (self._write - count) % self.capacity
            if start + count <= self.capacity:
                out = self._buffer[start:start + count].copy()
            else:
                first = self.capacity - start
                out = np.concatenate([
                    self._buffer[start:],
                    self._buffer[:count - first],
                ]).astype(np.complex64)
            abs_start = self._total - count
            return out, abs_start

    def latest(self, n: int) -> np.ndarray:
        return self.latest_with_index(n)[0]

    def clear(self) -> None:
        with self._lock:
            self._write = 0
            self._size = 0
            self._total = 0

    @property
    def total_written(self) -> int:
        with self._lock:
            return self._total
