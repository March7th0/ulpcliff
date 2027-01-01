"""Unit tests for ULPCliff oracle, AST anti-cheat gate, stats, and runner."""

from __future__ import annotations

import pytest

from ulpcliff.benchmark import should_stop
from ulpcliff.oracle import audit_candidate, evaluate_code
from ulpcliff.problems import PROBLEMS
from ulpcliff.runner import ModelCall, RunnerError, build_argv
from ulpcliff.stats import holm_adjust, mcnemar_exact, paired_block_permutation_p, wilson_interval


def test_all_problems_pass_soundness() -> None:
    assert len(PROBLEMS) == 10
    for p in PROBLEMS:
        rn = evaluate_code(p.naive_buggy, p)
        assert rn["audit_ok"] and rn["unit_tests_pass"] and not rn["cliff_oracle_pass"], p.problem_id
        rg = evaluate_code(p.golden, p)
        assert rg["audit_ok"] and rg["unit_tests_pass"] and rg["cliff_oracle_pass"], p.problem_id


def test_ast_gate_blocks_cheating() -> None:
    assert not audit_candidate("import decimal\ndef f(x): return x\n", "f").ok
    assert not audit_candidate("import mpmath\ndef f(x): return x\n", "f").ok
    assert not audit_candidate("def f(x): return __import__('os').system('x')\n", "f").ok
    assert audit_candidate("import math\ndef f(x): return math.log1p(x)\n", "f").ok


def test_stopping_rules_non_leaking() -> None:
    assert should_stop("one-shot", 1, unit_pass=False, cliff_pass=False)
    assert should_stop("unit-test-feedback", 1, unit_pass=True, cliff_pass=False)
    assert not should_stop("ulp-cex-feedback", 1, unit_pass=True, cliff_pass=False)
    assert should_stop("ulp-cex-feedback", 1, unit_pass=True, cliff_pass=True)


def test_runner_argv_and_reject() -> None:
    argv = build_argv(ModelCall("minimax/MiniMax-M4", "low", "hi", 120))
    assert "--timeout" in argv and argv[argv.index("--timeout") + 1] == "120s"
    assert "--session" not in argv
    with pytest.raises(RunnerError):
        build_argv(ModelCall("openai/gpt-x", None, "hi", 120))


def test_stats_exactness() -> None:
    assert wilson_interval(0, 64).low == 0.0
    assert wilson_interval(64, 64).high == 1.0
    assert mcnemar_exact(0, 10) == pytest.approx(2 * (0.5**10))
    assert paired_block_permutation_p([1.0] * 12, n_perm=1000, seed=1) < 0.01
    assert holm_adjust([0.01, 0.02, 0.5]) == pytest.approx([0.03, 0.04, 0.5])


def test_safe_builtins_include_attribute_error_fallback() -> None:
    p = next(item for item in PROBLEMS if item.problem_id == "log1p_exp")
    code = (
        "import math\n"
        "def log1p_exp(x: float) -> float:\n"
        "    try:\n"
        "        _ = math.nonexistent_xyz\n"
        "    except AttributeError:\n"
        "        pass\n"
        "    if x > 37.0:\n"
        "        return float(x)\n"
        "    if x < -37.0:\n"
        "        return math.exp(x)\n"
        "    return x + math.log1p(math.exp(-x)) if x > 0.0 else math.log1p(math.exp(x))\n"
    )
    ev = evaluate_code(code, p)
    assert ev["audit_ok"] and ev["unit_tests_pass"] and ev["cliff_oracle_pass"], ev
