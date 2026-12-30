"""Small rolling latency helper used by the receiver comparison."""

from __future__ import annotations

import math
from collections import deque
from typing import Deque, Dict, Optional

import numpy as np


class TimingStats:
    """Rolling mean/median/p95 over the most recent ``window`` samples."""

    def __init__(self, window: int = 64) -> None:
        if int(window) < 1:
            raise ValueError("window must be >= 1")
        self.window = int(window)
        self._values: Deque[float] = deque(maxlen=self.window)

    def add(self, value_ms: Optional[float]) -> None:
        if value_ms is None:
            return
        try:
            value = float(value_ms)
        except (TypeError, ValueError):
            return
        if math.isfinite(value) and value >= 0.0:
            self._values.append(value)

    def clear(self) -> None:
        self._values.clear()

    def __len__(self) -> int:
        return len(self._values)

    @property
    def last(self) -> Optional[float]:
        return self._values[-1] if self._values else None

    def summary(self) -> Dict[str, Optional[float]]:
        """Return ``count`` plus mean/median/p95 in milliseconds."""
        count = len(self._values)
        if count == 0:
            return {
                "count": 0,
                "mean_ms": None,
                "median_ms": None,
                "p95_ms": None,
            }
        values = np.asarray(tuple(self._values), dtype=np.float64)
        return {
            "count": count,
            "mean_ms": float(np.mean(values)),
            "median_ms": float(np.median(values)),
            "p95_ms": float(np.percentile(values, 95.0)),
        }
