"""300-digit mpmath (~1000-bit) oracle, ULP error computation, and anti-cheat AST gate."""

from __future__ import annotations

import ast
import math
import multiprocessing as mp
import queue
from dataclasses import dataclass
from typing import Any

import mpmath

mpmath.mp.dps = 300

ALLOWED_IMPORTS = frozenset({"math", "typing", "__future__"})
BANNED_NAMES = frozenset(
    {
        "mpmath",
        "decimal",
        "Decimal",
        "fractions",
        "Fraction",
        "sympy",
        "numpy",
        "np",
        "scipy",
        "ctypes",
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "input",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "breakpoint",
    }
)
SAFE_BUILTINS: dict[str, Any] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "pow": pow,
    "range": range,
    "reversed": reversed,
    "round": round,
    "sorted": sorted,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "AttributeError": AttributeError,
    "ValueError": ValueError,
    "ZeroDivisionError": ZeroDivisionError,
    "OverflowError": OverflowError,
    "TypeError": TypeError,
    "Exception": Exception,
    "True": True,
    "False": False,
    "None": None,
}


def _safe_import(name: str, globals_: Any = None, locals_: Any = None, fromlist: Any = (), level: int = 0) -> Any:
    if level != 0 or name not in ALLOWED_IMPORTS:
        raise ImportError(f"forbidden import: {name!r}")
    return __import__(name, globals_, locals_, fromlist, level)


SAFE_BUILTINS["__import__"] = _safe_import


@dataclass(frozen=True)
class AuditResult:
    ok: bool
    reasons: tuple[str, ...] = ()


def audit_candidate(code: str, expected_func: str) -> AuditResult:
    """Static AST anti-cheating gate: pure IEEE-754 float64 + stdlib ``math`` only."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return AuditResult(False, (f"SyntaxError: {exc.msg} (line {exc.lineno})",))
    reasons: list[str] = []
    has_func = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == expected_func:
            has_func = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    reasons.append(f"forbidden import '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if node.level != 0 or root not in ALLOWED_IMPORTS:
                reasons.append(f"forbidden import-from '{node.module}'")
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            reasons.append(f"forbidden name '{node.id}'")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            reasons.append(f"forbidden dunder attribute '{node.attr}'")
    if not has_func:
        reasons.append(f"missing required function '{expected_func}'")
    return AuditResult(not reasons, tuple(dict.fromkeys(reasons)))


def ulp_error(got: float, ref: mpmath.mpf) -> float:
    """Compute exact distance in IEEE-754 float64 ULPs relative to high-precision ``ref``."""
    if not isinstance(got, (int, float)) or isinstance(got, bool):
        return math.inf
    g = float(got)
    if not math.isfinite(g):
        return math.inf
    ref_f = float(ref)
    if not math.isfinite(ref_f):
        return math.inf
    g_mp = mpmath.mpf(g)
    diff = abs(g_mp - ref)
    if diff == 0:
        return 0.0
    # Use the ULP step of the reference value (clamped at subnormal min).
    if abs(ref_f) == 0.0:
        step = mpmath.mpf(math.ulp(0.0))
    else:
        step = mpmath.mpf(math.ulp(ref_f))
    return float(diff / step)


def rel_error(got: float, ref: mpmath.mpf) -> float:
    """Compute relative error against high-precision ``ref``."""
    if not isinstance(got, (int, float)) or isinstance(got, bool):
        return math.inf
    g = float(got)
    if not math.isfinite(g):
        return math.inf
    diff = abs(mpmath.mpf(g) - ref)
    if diff == 0:
        return 0.0
    denom = abs(ref)
    if denom == 0:
        return float(diff)
    return float(diff / denom)


def _compare_output(got: Any, ref: Any, max_ulp: float, rel_tol: float, abs_tol: float) -> tuple[bool, float, float, str]:
    """Compare float or tuple of floats against mpmath ground truth."""
    if isinstance(ref, tuple):
        if not isinstance(got, (tuple, list)) or len(got) != len(ref):
            return False, math.inf, math.inf, f"expected tuple of length {len(ref)}, got {type(got).__name__}"
        # For quadratic_roots, compare sorted finite pairs.
        try:
            got_f = sorted(float(x) for x in got)
        except Exception:
            return False, math.inf, math.inf, "non-numeric element in returned tuple"
        ref_s = sorted(ref)
        worst_u, worst_r = 0.0, 0.0
        for g_el, r_el in zip(got_f, ref_s, strict=True):
            u = ulp_error(g_el, r_el)
            r = rel_error(g_el, r_el)
            worst_u = max(worst_u, u)
            worst_r = max(worst_r, r)
            ok_el = math.isfinite(g_el) and (
                u <= max_ulp or r <= rel_tol or (abs_tol > 0 and float(abs(mpmath.mpf(g_el) - r_el)) <= abs_tol)
            )
            if not ok_el:
                return False, worst_u, worst_r, f"root mismatch: got={g_el!r} ref={mpmath.nstr(r_el, 18)} ulp={u:.2g}"
        return True, worst_u, worst_r, ""

    if isinstance(got, bool) or not isinstance(got, (int, float)):
        return False, math.inf, math.inf, f"expected float, got {type(got).__name__}"
    g_f = float(got)
    if not math.isfinite(g_f):
        return False, math.inf, math.inf, f"non-finite output: {g_f!r}"
    u = ulp_error(g_f, ref)
    r = rel_error(g_f, ref)
    abs_err = float(abs(mpmath.mpf(g_f) - ref))
    ok = u <= max_ulp or r <= rel_tol or (abs_tol > 0 and abs_err <= abs_tol)
    detail = "" if ok else f"got={g_f!r} ref={mpmath.nstr(ref, 18)} ulp={u:.3g} rel={r:.3g}"
    return ok, u, r, detail


def _exec_worker(code: str, func_name: str, cases: list[tuple[Any, ...]], out_q: mp.Queue) -> None:
    ns: dict[str, Any] = {"__builtins__": SAFE_BUILTINS, "math": math}
    try:
        exec(compile(code, "<candidate>", "exec"), ns)  # noqa: S102 - AST-audited restricted namespace
        fn = ns.get(func_name)
        if not callable(fn):
            out_q.put(("error", f"function {func_name!r} is not callable"))
            return
        results = []
        for args in cases:
            try:
                val = fn(*args)
                if isinstance(val, (tuple, list)):
                    if any(isinstance(x, bool) for x in val):
                        results.append(("exc", "TypeError: bool element not allowed"))
                    else:
                        results.append(("ok", tuple(float(x) for x in val)))
                else:
                    if isinstance(val, bool):
                        results.append(("exc", "TypeError: bool return not allowed"))
                    else:
                        results.append(("ok", float(val)))
            except Exception as exc:  # noqa: BLE001
                results.append(("exc", f"{type(exc).__name__}: {exc}"))
        out_q.put(("done", results))
    except Exception as exc:  # noqa: BLE001
        out_q.put(("error", f"{type(exc).__name__}: {exc}"))


def _run_candidate_in_process(
    code: str, func_name: str, cases: list[tuple[Any, ...]], timeout_s: float = 5.0
) -> tuple[bool, list[tuple[str, Any]] | str]:
    """Run candidate in an isolated child process with a restricted namespace and timeout."""
    q: mp.Queue = mp.Queue()
    proc = mp.Process(target=_exec_worker, args=(code, func_name, cases, q))
    proc.start()
    try:
        status, payload = q.get(timeout=timeout_s)
    except queue.Empty:
        proc.terminate()
        proc.join(timeout=2)
        if proc.is_alive():
            proc.kill()
        return False, f"execution timed out after {timeout_s}s"
    finally:
        proc.join(timeout=2)
        if proc.is_alive():
            proc.terminate()
    if status != "done":
        return False, str(payload)
    return True, payload


def evaluate_code(
    code: str,
    problem: Any,
    *,
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    """Evaluate candidate code on both normal unit tests and mpmath cliff tests."""
    audit = audit_candidate(code, problem.func_name)
    if not audit.ok:
        return {
            "audit_ok": False,
            "audit_reasons": list(audit.reasons),
            "unit_tests_pass": False,
            "cliff_oracle_pass": False,
            "illusion": False,
            "unit_fail_summary": "AST audit rejected: " + "; ".join(audit.reasons),
            "cliff_fail_summary": "",
            "max_cliff_ulp": math.inf,
            "max_cliff_rel": math.inf,
        }

    all_cases = [c.args for c in problem.unit_cases] + [c.args for c in problem.cliff_cases]
    ok_run, payload = _run_candidate_in_process(code, problem.func_name, all_cases, timeout_s=timeout_s)
    if not ok_run:
        return {
            "audit_ok": True,
            "audit_reasons": [],
            "unit_tests_pass": False,
            "cliff_oracle_pass": False,
            "illusion": False,
            "unit_fail_summary": str(payload),
            "cliff_fail_summary": str(payload),
            "max_cliff_ulp": math.inf,
            "max_cliff_rel": math.inf,
        }

    n_unit = len(problem.unit_cases)
    unit_res = payload[:n_unit]
    cliff_res = payload[n_unit:]

    unit_failures: list[str] = []
    for case, (st, val) in zip(problem.unit_cases, unit_res, strict=True):
        if st != "ok":
            unit_failures.append(f"{case.label}: raised {val}")
            continue
        ok, _, _, detail = _compare_output(val, case.ref, max_ulp=1e9, rel_tol=case.rel_tol, abs_tol=case.abs_tol)
        if not ok:
            unit_failures.append(f"{case.label}: args={case.args!r} -> {detail}")

    cliff_failures: list[str] = []
    max_u = 0.0
    max_r = 0.0
    for case, (st, val) in zip(problem.cliff_cases, cliff_res, strict=True):
        if st != "ok":
            max_u, max_r = math.inf, math.inf
            cliff_failures.append(f"{case.label}: args={case.args!r} raised {val}")
            continue
        ok, u, r, detail = _compare_output(val, case.ref, max_ulp=case.max_ulp, rel_tol=case.rel_tol, abs_tol=case.abs_tol)
        max_u = max(max_u, u)
        max_r = max(max_r, r)
        if not ok:
            cliff_failures.append(f"{case.label}: args={case.args!r} -> {detail}")

    unit_pass = len(unit_failures) == 0
    cliff_pass = len(cliff_failures) == 0
    return {
        "audit_ok": True,
        "audit_reasons": [],
        "unit_tests_pass": unit_pass,
        "cliff_oracle_pass": cliff_pass,
        "illusion": bool(unit_pass and not cliff_pass),
        "unit_fail_summary": "\n".join(unit_failures[:5]),
        "cliff_fail_summary": "\n".join(cliff_failures[:5]),
        "max_cliff_ulp": max_u if math.isfinite(max_u) else None,
        "max_cliff_rel": max_r if math.isfinite(max_r) else None,
    }
