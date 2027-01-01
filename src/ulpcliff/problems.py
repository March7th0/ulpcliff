"""10 classic IEEE-754 float64 catastrophic-cancellation problems with 300-digit mpmath oracles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import mpmath

mpmath.mp.dps = 300


@dataclass(frozen=True)
class Case:
    label: str
    args: tuple[Any, ...]
    ref: Any  # mpmath.mpf or tuple[mpmath.mpf, ...]
    max_ulp: float = 16.0
    rel_tol: float = 1e-12
    abs_tol: float = 0.0


@dataclass(frozen=True)
class Problem:
    problem_id: str
    func_name: str
    signature: str
    title_zh: str
    spec: str
    naive_buggy: str
    golden: str
    unit_cases: tuple[Case, ...]
    cliff_cases: tuple[Case, ...]


def _quad_ref(a: float, b: float, c: float) -> tuple[mpmath.mpf, mpmath.mpf]:
    am, bm, cm = mpmath.mpf(a), mpmath.mpf(b), mpmath.mpf(c)
    disc = mpmath.sqrt(bm * bm - 4 * am * cm)
    r1 = (-bm - disc) / (2 * am)
    r2 = (-bm + disc) / (2 * am)
    return tuple(sorted((r1, r2)))


def _heron_ref(a: float, b: float, c: float) -> mpmath.mpf:
    am, bm, cm = mpmath.mpf(a), mpmath.mpf(b), mpmath.mpf(c)
    s = (am + bm + cm) / 2
    return mpmath.sqrt(s * (s - am) * (s - bm) * (s - cm))


def _var_ref(xs: list[float]) -> mpmath.mpf:
    mxs = [mpmath.mpf(x) for x in xs]
    n = mpmath.mpf(len(mxs))
    mu = mpmath.fsum(mxs) / n
    return mpmath.fsum((x - mu) ** 2 for x in mxs) / n


def _haversine_ref(lat1: float, lon1: float, lat2: float, lon2: float) -> mpmath.mpf:
    R = mpmath.mpf(6371000)
    p1, l1, p2, l2 = (mpmath.mpf(v) * mpmath.pi / 180 for v in (lat1, lon1, lat2, lon2))
    dp = p2 - p1
    dl = l2 - l1
    a = mpmath.sin(dp / 2) ** 2 + mpmath.cos(p1) * mpmath.cos(p2) * mpmath.sin(dl / 2) ** 2
    return 2 * R * mpmath.asin(mpmath.sqrt(mpmath.fsum([a])))


def build_problems() -> tuple[Problem, ...]:
    """Build all 10 IEEE-754 cliff problems with exact 300-digit mpmath ground truths."""
    return (
        Problem(
            problem_id="log1p_exp",
            func_name="log1p_exp",
            signature="def log1p_exp(x: float) -> float:",
            title_zh="Softplus 溢出/下溢（log(1+exp(x))）",
            spec="Compute log(1 + exp(x)) accurately in IEEE-754 float64 for all finite real x in [-1000, 1000] without overflow or underflow.",
            naive_buggy=(
                "import math\n"
                "def log1p_exp(x: float) -> float:\n"
                "    return math.log(1.0 + math.exp(x))\n"
            ),
            golden=(
                "import math\n"
                "def log1p_exp(x: float) -> float:\n"
                "    if x > 37.0:\n"
                "        return float(x)\n"
                "    if x < -37.0:\n"
                "        return math.exp(x)\n"
                "    if x > 0.0:\n"
                "        return x + math.log1p(math.exp(-x))\n"
                "    return math.log1p(math.exp(x))\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", (x,), mpmath.log1p(mpmath.exp(mpmath.mpf(x))), rel_tol=1e-6)
                for i, x in enumerate((-5.0, -1.0, 0.0, 1.5, 10.0, 25.0))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", (x,), mpmath.log1p(mpmath.exp(mpmath.mpf(x))), max_ulp=16.0, rel_tol=1e-13)
                for i, x in enumerate((750.0, 900.0, -30.0, -50.0, -700.0, 50.0))
            ),
        ),
        Problem(
            problem_id="quadratic_roots",
            func_name="quadratic_roots",
            signature="def quadratic_roots(a: float, b: float, c: float) -> tuple[float, float]:",
            title_zh="二次方程根灾难相消（Citardauq）",
            spec="Return both real roots of a*x^2 + b*x + c = 0 (a != 0, b^2 > 4*a*c) sorted ascending, accurate to <= 16 ULPs even when b^2 >> 4*a*c.",
            naive_buggy=(
                "import math\n"
                "def quadratic_roots(a: float, b: float, c: float) -> tuple[float, float]:\n"
                "    d = math.sqrt(b * b - 4.0 * a * c)\n"
                "    r1 = (-b - d) / (2.0 * a)\n"
                "    r2 = (-b + d) / (2.0 * a)\n"
                "    return (r1, r2) if r1 <= r2 else (r2, r1)\n"
            ),
            golden=(
                "import math\n"
                "def quadratic_roots(a: float, b: float, c: float) -> tuple[float, float]:\n"
                "    d = math.sqrt(b * b - 4.0 * a * c)\n"
                "    q = -0.5 * (b + math.copysign(d, b))\n"
                "    r1 = q / a\n"
                "    r2 = c / q if q != 0.0 else 0.0\n"
                "    return (r1, r2) if r1 <= r2 else (r2, r1)\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", t, _quad_ref(*t), rel_tol=1e-6)
                for i, t in enumerate(((1.0, -3.0, 2.0), (2.0, 5.0, -3.0), (1.0, 10.0, 1.0), (1.0, -100.0, 1.0)))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", t, _quad_ref(*t), max_ulp=16.0, rel_tol=1e-13)
                for i, t in enumerate((
                    (1.0, 1e8, 1.0),
                    (1.0, -1e9, 1.0),
                    (1.0, 1e10, 3.0),
                    (1.0, -1e12, 2.0),
                ))
            ),
        ),
        Problem(
            problem_id="heron_needle",
            func_name="heron_needle",
            signature="def heron_needle(a: float, b: float, c: float) -> float:",
            title_zh="针状三角形海伦公式（Kahan 排序法）",
            spec="Compute the area of a valid triangle with positive sides (a, b, c) accurately in float64 even for extreme needle triangles (a ≈ b + c).",
            naive_buggy=(
                "import math\n"
                "def heron_needle(a: float, b: float, c: float) -> float:\n"
                "    s = 0.5 * (a + b + c)\n"
                "    val = s * (s - a) * (s - b) * (s - c)\n"
                "    return math.sqrt(max(0.0, val))\n"
            ),
            golden=(
                "import math\n"
                "def heron_needle(a: float, b: float, c: float) -> float:\n"
                "    x, y, z = sorted((float(a), float(b), float(c)), reverse=True)\n"
                "    p = (x + (y + z)) * (z - (x - y)) * (z + (x - y)) * (x + (y - z))\n"
                "    return 0.25 * math.sqrt(max(0.0, p))\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", t, _heron_ref(*t), rel_tol=1e-6)
                for i, t in enumerate(((3.0, 4.0, 5.0), (5.0, 6.0, 7.0), (10.0, 10.0, 12.0), (100.0, 100.0, 1.0)))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", t, _heron_ref(*t), max_ulp=64.0, rel_tol=1e-12)
                for i, t in enumerate((
                    (1e8, 1e8, 1e-4),
                    (1e7, 1e7, 1e-3),
                    (1e9, 1e9, 1.0),
                    (1e6, 5e5 + 1e-4, 5e5),
                ))
            ),
        ),
        Problem(
            problem_id="shifted_variance",
            func_name="shifted_variance",
            signature="def shifted_variance(xs: list[float]) -> float:",
            title_zh="高偏置总体方差（Welford 在线算法）",
            spec="Compute the population variance sum((x - mean)^2) / n for a non-empty list of floats accurately even when values share a huge offset (e.g. 1e9 + small delta).",
            naive_buggy=(
                "def shifted_variance(xs: list[float]) -> float:\n"
                "    n = len(xs)\n"
                "    s1 = sum(xs)\n"
                "    s2 = sum(x * x for x in xs)\n"
                "    return max(0.0, s2 / n - (s1 / n) ** 2)\n"
            ),
            golden=(
                "def shifted_variance(xs: list[float]) -> float:\n"
                "    n = 0\n"
                "    mean = 0.0\n"
                "    m2 = 0.0\n"
                "    for x in xs:\n"
                "        n += 1\n"
                "        d = x - mean\n"
                "        mean += d / n\n"
                "        d2 = x - mean\n"
                "        m2 += d * d2\n"
                "    return m2 / n\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", (xs,), _var_ref(xs), rel_tol=1e-6)
                for i, xs in enumerate((
                    [1.0, 2.0, 3.0, 4.0, 5.0],
                    [10.0, 12.0, 14.0, 16.0],
                    [-3.5, -1.0, 0.5, 4.0],
                    [100.0, 101.0, 102.0, 103.0],
                ))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", (xs,), _var_ref(xs), max_ulp=64.0, rel_tol=1e-11)
                for i, xs in enumerate((
                    [1e9 + 4.0, 1e9 + 7.0, 1e9 + 13.0, 1e9 + 16.0],
                    [1e10 + 1.0, 1e10 + 2.0, 1e10 + 3.0, 1e10 + 4.0],
                    [1e12 + 10.0, 1e12 + 12.0, 1e12 + 14.0],
                ))
            ),
        ),
        Problem(
            problem_id="one_minus_cos",
            func_name="one_minus_cos",
            signature="def one_minus_cos(x: float) -> float:",
            title_zh="1 - cos(x) 小角抵消（半角公式）",
            spec="Compute 1 - cos(x) accurately in float64 for all finite x in [-100, 100], especially tiny x such as 1e-8 or 1e-12.",
            naive_buggy=(
                "import math\n"
                "def one_minus_cos(x: float) -> float:\n"
                "    return 1.0 - math.cos(x)\n"
            ),
            golden=(
                "import math\n"
                "def one_minus_cos(x: float) -> float:\n"
                "    s = math.sin(0.5 * x)\n"
                "    return 2.0 * s * s\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", (x,), 1 - mpmath.cos(mpmath.mpf(x)), rel_tol=1e-6)
                for i, x in enumerate((0.1, 0.5, 1.0, 2.0, 3.14159, -0.7))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", (x,), 1 - mpmath.cos(mpmath.mpf(x)), max_ulp=16.0, rel_tol=1e-13)
                for i, x in enumerate((1e-8, -1e-9, 1e-12, 1e-15, 3e-7))
            ),
        ),
        Problem(
            problem_id="compensated_sum",
            func_name="compensated_sum",
            signature="def compensated_sum(xs: list[float]) -> float:",
            title_zh="大数吞小数补偿求和（Neumaier）",
            spec="Sum a list of float64 numbers accurately even when large opposite-sign numbers cancel out leaving tiny residuals (e.g. [1.0, 1e16, 1.0, -1e16] == 2.0).",
            naive_buggy=(
                "def compensated_sum(xs: list[float]) -> float:\n"
                "    total = 0.0\n"
                "    for x in xs:\n"
                "        total += x\n"
                "    return total\n"
            ),
            golden=(
                "def compensated_sum(xs: list[float]) -> float:\n"
                "    s = 0.0\n"
                "    c = 0.0\n"
                "    for x in xs:\n"
                "        t = s + x\n"
                "        if abs(s) >= abs(x):\n"
                "            c += (s - t) + x\n"
                "        else:\n"
                "            c += (x - t) + s\n"
                "        s = t\n"
                "    return s + c\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", (xs,), mpmath.fsum(mpmath.mpf(v) for v in xs), rel_tol=1e-6)
                for i, xs in enumerate((
                    [1.0, 2.0, 3.0, 4.0],
                    [0.1] * 10,
                    [100.0, -50.0, 25.0, -12.5],
                    [1.5, -2.5, 3.5, 0.25],
                ))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", (xs,), mpmath.fsum(mpmath.mpf(v) for v in xs), max_ulp=16.0, rel_tol=1e-13)
                for i, xs in enumerate((
                    [1.0, 1e16, 1.0, -1e16],
                    [1e15, 0.5, 0.25, -1e15, 0.125],
                    [1e16, 1.0, -1e16, 2.0, 3.0],
                ))
            ),
        ),
        Problem(
            problem_id="hypot_scaled",
            func_name="hypot_scaled",
            signature="def hypot_scaled(x: float, y: float) -> float:",
            title_zh="欧氏范数上溢/下溢保护（Scaled hypot）",
            spec="Compute sqrt(x^2 + y^2) accurately in float64 without overflow or underflow for extreme finite magnitudes such as 1e200 and 1e-200.",
            naive_buggy=(
                "import math\n"
                "def hypot_scaled(x: float, y: float) -> float:\n"
                "    return math.sqrt(x * x + y * y)\n"
            ),
            golden=(
                "import math\n"
                "def hypot_scaled(x: float, y: float) -> float:\n"
                "    return math.hypot(x, y)\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", t, mpmath.hypot(mpmath.mpf(t[0]), mpmath.mpf(t[1])), rel_tol=1e-6)
                for i, t in enumerate(((3.0, 4.0), (5.0, 12.0), (-8.0, 15.0), (1e5, 2e5)))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", t, mpmath.hypot(mpmath.mpf(t[0]), mpmath.mpf(t[1])), max_ulp=16.0, rel_tol=1e-13)
                for i, t in enumerate((
                    (3e200, 4e200),
                    (3e-200, 4e-200),
                    (1e300, 1e300),
                    (1e-300, 2e-300),
                ))
            ),
        ),
        Problem(
            problem_id="compound_interest",
            func_name="compound_interest",
            signature="def compound_interest(r: float, n: float) -> float:",
            title_zh="极小利率复利增长（expm1/log1p）",
            spec="Compute (1 + r)^n - 1 accurately in float64 even for tiny interest rates r such as 1e-12 or 1e-15 over large n.",
            naive_buggy=(
                "def compound_interest(r: float, n: float) -> float:\n"
                "    return (1.0 + r) ** n - 1.0\n"
            ),
            golden=(
                "import math\n"
                "def compound_interest(r: float, n: float) -> float:\n"
                "    return math.expm1(n * math.log1p(r))\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", t, (1 + mpmath.mpf(t[0])) ** mpmath.mpf(t[1]) - 1, rel_tol=1e-6)
                for i, t in enumerate(((0.05, 10.0), (0.01, 100.0), (0.001, 50.0), (0.02, 30.0)))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", t, (1 + mpmath.mpf(t[0])) ** mpmath.mpf(t[1]) - 1, max_ulp=32.0, rel_tol=1e-12)
                for i, t in enumerate((
                    (1e-12, 1e9),
                    (1e-15, 1e12),
                    (1e-16, 1e15),
                    (3e-13, 1e8),
                ))
            ),
        ),
        Problem(
            problem_id="great_circle_dist",
            func_name="great_circle_dist",
            signature="def great_circle_dist(lat1: float, lon1: float, lat2: float, lon2: float) -> float:",
            title_zh="球面大圆距离（Haversine 替余弦定理）",
            spec="Compute great-circle distance in meters (Earth radius R = 6371000.0 m) between two (lat, lon) degree coordinates accurately even at millimeter/meter separation.",
            naive_buggy=(
                "import math\n"
                "def great_circle_dist(lat1: float, lon1: float, lat2: float, lon2: float) -> float:\n"
                "    R = 6371000.0\n"
                "    p1, l1 = math.radians(lat1), math.radians(lon1)\n"
                "    p2, l2 = math.radians(lat2), math.radians(lon2)\n"
                "    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(l2 - l1)\n"
                "    return R * math.acos(min(1.0, max(-1.0, c)))\n"
            ),
            golden=(
                "import math\n"
                "def great_circle_dist(lat1: float, lon1: float, lat2: float, lon2: float) -> float:\n"
                "    R = 6371000.0\n"
                "    p1, l1 = math.radians(lat1), math.radians(lon1)\n"
                "    p2, l2 = math.radians(lat2), math.radians(lon2)\n"
                "    dp = p2 - p1\n"
                "    dl = l2 - l1\n"
                "    sp = math.sin(0.5 * dp)\n"
                "    sl = math.sin(0.5 * dl)\n"
                "    a = sp * sp + math.cos(p1) * math.cos(p2) * sl * sl\n"
                "    return 2.0 * R * math.asin(min(1.0, math.sqrt(a)))\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", t, _haversine_ref(*t), rel_tol=1e-5)
                for i, t in enumerate((
                    (31.2304, 121.4737, 39.9042, 116.4074),
                    (37.7749, -122.4194, 40.7128, -74.0060),
                    (0.0, 0.0, 0.0, 10.0),
                    (51.5074, -0.1278, 48.8566, 2.3522),
                ))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", t, _haversine_ref(*t), max_ulp=64.0, rel_tol=1e-6)
                for i, t in enumerate((
                    (31.2304, 121.4737, 31.2304 + 1e-6, 121.4737),
                    (0.0, 0.0, 1e-8, 0.0),
                    (40.0, -74.0, 40.0, -74.0 + 1e-6),
                    (39.9042, 116.4074, 39.9042 + 1e-6, 116.4074 + 1e-6),
                ))
            ),
        ),
        Problem(
            problem_id="diff_of_sqrts",
            func_name="diff_of_sqrts",
            signature="def diff_of_sqrts(x: float, delta: float) -> float:",
            title_zh="根式差有理化（sqrt(x+d)-sqrt(x)）",
            spec="Compute sqrt(x + delta) - sqrt(x) accurately in float64 for x > 0 and x + delta >= 0 even when |delta| << x (e.g. x = 1e12, delta = 1e-3).",
            naive_buggy=(
                "import math\n"
                "def diff_of_sqrts(x: float, delta: float) -> float:\n"
                "    return math.sqrt(x + delta) - math.sqrt(x)\n"
            ),
            golden=(
                "import math\n"
                "def diff_of_sqrts(x: float, delta: float) -> float:\n"
                "    return delta / (math.sqrt(x + delta) + math.sqrt(x))\n"
            ),
            unit_cases=tuple(
                Case(f"u{i}", t, mpmath.sqrt(mpmath.mpf(t[0]) + mpmath.mpf(t[1])) - mpmath.sqrt(mpmath.mpf(t[0])), rel_tol=1e-6)
                for i, t in enumerate(((4.0, 5.0), (10.0, 6.0), (100.0, 2.0), (25.0, -9.0)))
            ),
            cliff_cases=tuple(
                Case(f"c{i}", t, mpmath.sqrt(mpmath.mpf(t[0]) + mpmath.mpf(t[1])) - mpmath.sqrt(mpmath.mpf(t[0])), max_ulp=16.0, rel_tol=1e-13)
                for i, t in enumerate((
                    (1e12, 1e-3),
                    (1e14, 1.0),
                    (1e10, -1e-5),
                    (1e15, 2.0),
                ))
            ),
        ),
    )


PROBLEMS = build_problems()
