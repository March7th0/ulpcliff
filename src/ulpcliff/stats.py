"""Exact statistical helpers: clamped Wilson CI, McNemar, block-permutation, Fisher, Holm."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

_Z_95 = 1.959963984540054


@dataclass(frozen=True)
class WilsonCI:
    successes: int
    total: int
    proportion: float
    low: float
    high: float

    def as_dict(self) -> dict[str, int | float]:
        return {
            "successes": self.successes,
            "total": self.total,
            "proportion": self.proportion,
            "low": self.low,
            "high": self.high,
        }


def wilson_interval(successes: int, total: int, z: float = _Z_95) -> WilsonCI:
    """Clamped Wilson score interval (exact 0.0 / 1.0 bounds at extremes)."""
    if total < 0 or successes < 0 or successes > total:
        raise ValueError(f"invalid counts: {successes}/{total}")
    if total == 0:
        return WilsonCI(0, 0, 0.0, 0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt(max(0.0, (p * (1.0 - p) + z2 / (4.0 * total)) / total))) / denom
    lo = 0.0 if successes == 0 else max(0.0, center - half)
    hi = 1.0 if successes == total else min(1.0, center + half)
    return WilsonCI(successes, total, p, lo, hi)


def fisher_exact_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Descriptive two-sided Fisher exact test for 2x2 table [[a, b], [c, d]]."""
    if min(a, b, c, d) < 0:
        raise ValueError("negative cell count")
    n1, n2, k, n = a + b, c + d, a + c, a + b + c + d
    if n == 0:
        return 1.0

    def _hg(x: int) -> float:
        return math.exp(
            math.lgamma(n1 + 1)
            - math.lgamma(x + 1)
            - math.lgamma(n1 - x + 1)
            + math.lgamma(n2 + 1)
            - math.lgamma(k - x + 1)
            - math.lgamma(n2 - (k - x) + 1)
            - (math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1))
        )

    p0 = _hg(a)
    lo, hi = max(0, k - n2), min(n1, k)
    total = math.fsum(_hg(x) for x in range(lo, hi + 1) if _hg(x) <= p0 * (1.0 + 1e-12))
    return min(1.0, total)


def mcnemar_exact(b: int, c: int) -> float:
    """Exact two-sided McNemar binomial test on discordant pairs (b, c)."""
    if b < 0 or c < 0:
        raise ValueError("negative discordant count")
    n = b + c
    if n == 0:
        return 1.0
    m = min(b, c)
    log2 = math.log(2.0)
    log_terms = [
        math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) - n * log2
        for k in range(m + 1)
    ]
    p = 2.0 * math.fsum(math.exp(lt) for lt in log_terms)
    return min(1.0, p)


def paired_block_permutation_p(
    diffs: list[float],
    *,
    n_perm: int = 10000,
    seed: int = 20270101,
) -> float:
    """Two-sided sign-flip permutation test over paired cluster/block mean differences."""
    if not diffs:
        return 1.0
    obs = abs(math.fsum(diffs) / len(diffs))
    if obs == 0.0:
        return 1.0
    rng = random.Random(seed)
    n = len(diffs)
    ge = 0
    for _ in range(n_perm):
        s = math.fsum(d if rng.random() < 0.5 else -d for d in diffs) / n
        if abs(s) >= obs - 1e-15:
            ge += 1
    return (ge + 1) / (n_perm + 1)


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values."""
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda pair: pair[1])
    adj = [0.0] * m
    running = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        val = min(1.0, (m - rank) * p)
        running = max(running, val)
        adj[orig_idx] = running
    return adj
