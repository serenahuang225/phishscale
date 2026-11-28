import math
import random
from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float | None, float | None, float | None]:
    if n <= 0:
        return None, None, None
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = z * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / denom
    return p, max(0.0, center - margin), min(1.0, center + margin)


def rule_of_three(k: int, n: int) -> float | None:
    if n <= 0 or k != 0:
        return None
    return min(1.0, 3.0 / n)


def percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(ordered[lo])
    frac = pos - lo
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * frac)


def percentile_interval(values: Sequence[float], level: float = 95.0) -> tuple[float | None, float | None]:
    tail = (100.0 - level) / 2.0
    return percentile(values, tail), percentile(values, 100.0 - tail)


def bootstrap(
    items: Sequence[T],
    statistic_fn: Callable[[Sequence[T]], float | None],
    resamples: int,
    seed: int,
) -> list[float]:
    if not items or resamples <= 0:
        return []
    rng = random.Random(seed)
    n = len(items)
    out: list[float] = []
    for _ in range(resamples):
        sample = rng.choices(items, k=n)
        value = statistic_fn(sample)
        if value is not None:
            out.append(value)
    return out


def cohen_kappa(a: Sequence[bool], b: Sequence[bool]) -> float | None:
    if len(a) != len(b):
        raise ValueError("label sequences must have equal length")
    n = len(a)
    if n == 0:
        return None
    agree = sum(1 for x, y in zip(a, b) if bool(x) == bool(y))
    po = agree / n
    pa = sum(1 for x in a if x) / n
    pb = sum(1 for y in b if y) / n
    pe = pa * pb + (1.0 - pa) * (1.0 - pb)
    if math.isclose(pe, 1.0):
        return 1.0 if math.isclose(po, 1.0) else 0.0
    return (po - pe) / (1.0 - pe)


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def clip01(value: float | None) -> float | None:
    if value is None:
        return None
    return max(0.0, min(1.0, value))
