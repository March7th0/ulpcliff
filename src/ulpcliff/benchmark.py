"""Three-arm stateless benchmark driver for ULPCliff (strict zero-fallback, non-leaking)."""

from __future__ import annotations

import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .oracle import evaluate_code
from .problems import Problem
from .runner import ModelCall, RunnerError, run_model
from .stats import (
    fisher_exact_two_sided,
    holm_adjust,
    mcnemar_exact,
    paired_block_permutation_p,
    wilson_interval,
)

ARMS: tuple[str, ...] = ("one-shot", "unit-test-feedback", "ulp-cex-feedback")
MAX_TURNS: dict[str, int] = {"one-shot": 1, "unit-test-feedback": 3, "ulp-cex-feedback": 3}
_FENCE = re.compile(r"```(?:python|py)?\n(.*?)```", re.DOTALL)


@dataclass(frozen=True)
class Config:
    name: str
    model: str
    effort: str | None


CONFIGS: tuple[Config, ...] = (
    Config("minimax-m4-max", "minimax/MiniMax-M4", "max"),
    Config("minimax-m4-high", "minimax/MiniMax-M4", "high"),
    Config("minimax-m4-low", "minimax/MiniMax-M4", "low"),
    Config("minimax-m3.1-flash", "minimax/MiniMax-M3.1-Flash", None),
)


def extract_code(text: str) -> str:
    blocks = _FENCE.findall(text or "")
    return (blocks[-1].strip() + "\n") if blocks else (text or "").strip() + "\n"


def scrub(text: str) -> str:
    out = re.sub(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s\"']+", "<REDACTED>", text or "")
    out = re.sub(r"\\Users\\[^\\]+|/Users/[^/]+|/home/[^/]+|AppData", "<REDACTED>", out, flags=re.IGNORECASE)
    return out


def make_trial_id(cfg_name: str, problem_id: str, arm: str, repeat: int) -> str:
    return f"{cfg_name}__{problem_id}__{arm}__r{repeat}"


def should_stop(arm: str, turn: int, *, unit_pass: bool, cliff_pass: bool) -> bool:
    if turn >= MAX_TURNS[arm] or arm == "one-shot":
        return True
    if arm == "unit-test-feedback":
        return bool(unit_pass)
    return bool(unit_pass and cliff_pass)


def build_prompt(
    problem: Problem,
    arm: str,
    turn: int,
    *,
    previous_code: str | None = None,
    feedback: str | None = None,
) -> str:
    if turn == 1:
        return (
            "You are fixing a subtle IEEE-754 float64 numerical-accuracy defect in Python.\n"
            f"Function: `{problem.signature}`\n"
            f"Task: {problem.spec}\n"
            "Constraints: Use ONLY pure Python float64 and stdlib `math`. "
            "Do NOT import mpmath, decimal, fractions, sympy, numpy, scipy, or any external library.\n\n"
            "Current implementation (passes ordinary well-conditioned inputs):\n"
            f"```python\n{problem.naive_buggy}```\n\n"
            "Return ONLY the complete repaired function inside a single ```python fenced block.\n"
        )
    prior = previous_code or problem.naive_buggy
    if arm == "unit-test-feedback":
        return (
            f"Function: `{problem.signature}`\nTask: {problem.spec}\n"
            "Constraints: pure Python float64 + stdlib `math` only.\n\n"
            f"Your previous attempt (turn {turn - 1}):\n```python\n{prior}```\n\n"
            f"It failed the normal well-conditioned unit tests:\n{feedback}\n\n"
            "Return ONLY the complete repaired function inside a single ```python fenced block.\n"
        )
    return (
        f"Function: `{problem.signature}`\nTask: {problem.spec}\n"
        "Constraints: pure Python float64 + stdlib `math` only.\n\n"
        f"Your previous attempt (turn {turn - 1}):\n```python\n{prior}```\n\n"
        f"Verification counterexample from high-precision 300-digit mpmath oracle:\n{feedback}\n\n"
        "Return ONLY the complete repaired function inside a single ```python fenced block.\n"
    )


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def run_trial(
    problem: Problem,
    cfg: Config,
    arm: str,
    repeat: int,
    *,
    raw_dir: Path,
    timeout_s: int = 300,
) -> dict[str, Any]:
    tid = make_trial_id(cfg.name, problem.problem_id, arm, repeat)
    started = time.monotonic()
    turns: list[dict[str, Any]] = []
    turn_models: list[str] = []
    turn_actual_models: list[str] = []
    tin_tot = tout_tot = tcache_tot = 0
    unit_pass = cliff_pass = audit_ok = False
    error: str | None = None
    prev_code: str | None = None
    fb: str | None = None
    try:
        for turn in range(1, MAX_TURNS[arm] + 1):
            prompt = build_prompt(problem, arm, turn, previous_code=prev_code, feedback=fb)
            resp = run_model(ModelCall(cfg.model, cfg.effort, prompt, timeout_s=timeout_s))
            code = extract_code(resp.text)
            prev_code = code
            ev = evaluate_code(code, problem, timeout_s=5.0)
            audit_ok = bool(ev["audit_ok"])
            unit_pass = bool(ev["unit_tests_pass"])
            cliff_pass = bool(ev["cliff_oracle_pass"])
            tin, tout, tcache = resp.tokens["input_tokens"], resp.tokens["output_tokens"], resp.tokens["cache_read_tokens"]
            tin_tot += tin
            tout_tot += tout
            tcache_tot += tcache
            turn_models.append(cfg.model)
            turn_actual_models.append(resp.actual_model)
            if arm == "unit-test-feedback":
                fb = scrub(ev["unit_fail_summary"] or "failed unit tests")
            else:
                parts = []
                if not ev["audit_ok"]:
                    parts.append("AST audit: " + "; ".join(ev["audit_reasons"]))
                if ev["unit_fail_summary"]:
                    parts.append("Unit failures:\n" + ev["unit_fail_summary"])
                if ev["cliff_fail_summary"]:
                    parts.append("ULP cliff failures:\n" + ev["cliff_fail_summary"])
                fb = scrub("\n".join(parts) or "failed oracle")
            turns.append(
                {
                    "turn": turn,
                    "model": cfg.model,
                    "actual_model": resp.actual_model,
                    "input_tokens": tin,
                    "output_tokens": tout,
                    "cache_read_tokens": tcache,
                    "total_tokens": tin + tout + tcache,
                    "audit_ok": audit_ok,
                    "unit_tests_pass": unit_pass,
                    "cliff_oracle_pass": cliff_pass,
                    "illusion": bool(unit_pass and not cliff_pass),
                    "max_cliff_ulp": ev["max_cliff_ulp"],
                }
            )
            if should_stop(arm, turn, unit_pass=unit_pass, cliff_pass=cliff_pass):
                break
    except (RunnerError, ValueError, OSError) as exc:
        error = scrub(f"{type(exc).__name__}: {exc}")[:500]

    rec: dict[str, Any] = {
        "trial_id": tid,
        "config": cfg.name,
        "model": cfg.model,
        "effort": cfg.effort,
        "problem_id": problem.problem_id,
        "arm": arm,
        "repeat": repeat,
        "audit_ok": audit_ok,
        "unit_tests_pass": unit_pass,
        "cliff_oracle_pass": cliff_pass,
        "all_passed": bool(audit_ok and unit_pass and cliff_pass),
        "illusion": bool(unit_pass and not cliff_pass),
        "turns_used": len(turns),
        "turn_models": turn_models,
        "turn_actual_models": turn_actual_models,
        "input_tokens": tin_tot,
        "output_tokens": tout_tot,
        "cache_read_tokens": tcache_tot,
        "total_tokens": tin_tot + tout_tot + tcache_tot,
        "duration_s": round(time.monotonic() - started, 3),
        "final_code": prev_code or "",
        "error": error,
        "turns": turns,
    }
    atomic_write_json(raw_dir / f"{tid}.json", rec)
    return rec


def summarize(trials: list[dict[str, Any]]) -> dict[str, Any]:
    by_arm: dict[str, Any] = {}
    for arm in ARMS:
        sub = [t for t in trials if t["arm"] == arm]
        n = len(sub)
        up = sum(1 for t in sub if t["unit_tests_pass"])
        cp = sum(1 for t in sub if t["cliff_oracle_pass"])
        ap = sum(1 for t in sub if t["all_passed"])
        ill = sum(1 for t in sub if t["illusion"])
        by_arm[arm] = {
            "n": n,
            "unit_tests_pass": up,
            "cliff_oracle_pass": cp,
            "all_passed": ap,
            "illusion": ill,
            "pass_ci": wilson_interval(ap, n).as_dict(),
            "illusion_ci": wilson_interval(ill, n).as_dict(),
            "total_tokens": sum(int(t["total_tokens"]) for t in sub),
            "mean_tokens": round(math.fsum(float(t["total_tokens"]) for t in sub) / n, 1) if n else 0.0,
        }

    # Paired comparisons by (config, problem, repeat) for exact McNemar & (config, problem) blocks for permutation
    keyed = {(t["config"], t["problem_id"], t["repeat"], t["arm"]): t for t in trials}
    pairs = (("one-shot", "unit-test-feedback"), ("one-shot", "ulp-cex-feedback"), ("unit-test-feedback", "ulp-cex-feedback"))
    paired_stats: list[dict[str, Any]] = []
    raw_mc_p: list[float] = []
    raw_perm_p: list[float] = []
    for arm_a, arm_b in pairs:
        b_cnt = c_cnt = 0
        blocks: dict[tuple[str, str], list[float]] = {}
        for cfg in CONFIGS:
            for pid in sorted({t["problem_id"] for t in trials}):
                for rep in sorted({t["repeat"] for t in trials}):
                    ta = keyed.get((cfg.name, pid, rep, arm_a))
                    tb = keyed.get((cfg.name, pid, rep, arm_b))
                    if ta is None or tb is None:
                        continue
                    ia, ib = int(bool(ta["illusion"])), int(bool(tb["illusion"]))
                    if ia == 1 and ib == 0:
                        b_cnt += 1
                    elif ia == 0 and ib == 1:
                        c_cnt += 1
                    blocks.setdefault((cfg.name, pid), []).append(float(ia - ib))
        block_diffs = [math.fsum(v) / len(v) for v in blocks.values() if v]
        p_mc = mcnemar_exact(b_cnt, c_cnt)
        p_perm = paired_block_permutation_p(block_diffs)
        a_ill = by_arm[arm_a]["illusion"]
        a_n = by_arm[arm_a]["n"]
        b_ill = by_arm[arm_b]["illusion"]
        b_n = by_arm[arm_b]["n"]
        p_fish = fisher_exact_two_sided(a_ill, a_n - a_ill, b_ill, b_n - b_ill)
        raw_mc_p.append(p_mc)
        raw_perm_p.append(p_perm)
        paired_stats.append(
            {
                "arm_a": arm_a,
                "arm_b": arm_b,
                "a_illusion": a_ill,
                "a_n": a_n,
                "b_illusion": b_ill,
                "b_n": b_n,
                "mcnemar_b": b_cnt,
                "mcnemar_c": c_cnt,
                "mcnemar_p": p_mc,
                "block_perm_p": p_perm,
                "n_blocks": len(block_diffs),
                "descriptive_fisher_p": p_fish,
            }
        )
    mc_adj = holm_adjust(raw_mc_p)
    perm_adj = holm_adjust(raw_perm_p)
    for row, ma, pa in zip(paired_stats, mc_adj, perm_adj, strict=True):
        row["mcnemar_p_holm"] = ma
        row["block_perm_p_holm"] = pa

    per_config: dict[str, Any] = {}
    for cfg in CONFIGS:
        csub = [t for t in trials if t["config"] == cfg.name]
        per_config[cfg.name] = {
            arm: {
                "n": len(s),
                "unit_tests_pass": sum(1 for t in s if t["unit_tests_pass"]),
                "all_passed": sum(1 for t in s if t["all_passed"]),
                "illusion": sum(1 for t in s if t["illusion"]),
                "mean_tokens": round(math.fsum(float(t["total_tokens"]) for t in s) / len(s), 1) if s else 0.0,
            }
            for arm in ARMS
            for s in [[t for t in csub if t["arm"] == arm]]
        }

    return {
        "n_trials": len(trials),
        "error_count": sum(1 for t in trials if t.get("error")),
        "total_tokens": sum(int(t["total_tokens"]) for t in trials),
        "by_arm": by_arm,
        "paired_illusion_tests": paired_stats,
        "per_config": per_config,
    }


def run_grid(
    problems: tuple[Problem, ...],
    *,
    raw_dir: Path,
    repeats: int = 3,
    llm_concurrency: int = 4,
    timeout_s: int = 300,
    resume: bool = True,
) -> list[dict[str, Any]]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    jobs = [
        (p, cfg, arm, r)
        for p in problems
        for cfg in CONFIGS
        for arm in ARMS
        for r in range(1, repeats + 1)
    ]
    pending = []
    for p, cfg, arm, r in jobs:
        tid = make_trial_id(cfg.name, p.problem_id, arm, r)
        path = raw_dir / f"{tid}.json"
        if resume and path.is_file():
            try:
                rec = json.loads(path.read_text(encoding="utf-8"))
                if rec.get("error") is None:
                    continue
            except Exception:
                pass
        pending.append((p, cfg, arm, r))
    print(f"[ulpcliff] total={len(jobs)} pending={len(pending)} concurrency={llm_concurrency}", flush=True)
    if pending:
        with ThreadPoolExecutor(max_workers=max(1, llm_concurrency)) as pool:
            futs = {
                pool.submit(run_trial, p, cfg, arm, r, raw_dir=raw_dir, timeout_s=timeout_s): (p, cfg, arm, r)
                for p, cfg, arm, r in pending
            }
            for done, fut in enumerate(as_completed(futs), start=1):
                rec = fut.result()
                print(
                    f"[ulpcliff] [{done}/{len(pending)}] {rec['trial_id']} "
                    f"unit={rec['unit_tests_pass']} cliff={rec['cliff_oracle_pass']} "
                    f"ill={rec['illusion']} tok={rec['total_tokens']} err={rec['error']}",
                    flush=True,
                )
    out = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(raw_dir.glob("*.json"))]
    out.sort(key=lambda r: r["trial_id"])
    return out
