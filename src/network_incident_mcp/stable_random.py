"""A random number generator that gives the same numbers on every Python version.

Python only promises that random.Random(seed).random() keeps producing the same
sequence in future versions. Methods such as randint() and choice() may change
how they use that sequence. To keep the simulated database identical everywhere,
this class builds randint() and choice() on top of random() only.
"""

import random
from collections.abc import Sequence
from typing import TypeVar

T = TypeVar("T")


class StableRandom:
    def __init__(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def randint(self, low: int, high: int) -> int:
        """Return a whole number from low to high, both included."""
        return low + int(self._rng.random() * (high - low + 1))

    def choice(self, items: Sequence[T]) -> T:
        """Return one item from a non-empty sequence."""
        if not items:
            raise ValueError("choice() needs at least one item")
        return items[int(self._rng.random() * len(items))]
