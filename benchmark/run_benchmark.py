#!/usr/bin/env python3
"""Run ULPCliff pre-flight check or live 360-trial benchmark."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ulpcliff.benchmark import atomic_write_json, run_grid, summarize  # noqa: E402
from ulpcliff.oracle import evaluate_code  # noqa: E402
from ulpcliff.problems import PROBLEMS  # noqa: E402
from ulpcliff.report import write_report  # noqa: E402


def preflight() -> int:
    ok_all = True
    for p in PROBLEMS:
        rn = evaluate_code(p.naive_buggy, p)
        rg = evaluate_code(p.golden, p)
        good = (
            rn["audit_ok"]
            and rn["unit_tests_pass"]
            and not rn["cliff_oracle_pass"]
            and rg["audit_ok"]
            and rg["unit_tests_pass"]
            and rg["cliff_oracle_pass"]
        )
        print(
            f"[preflight] {p.problem_id:20s} naive(u={rn['unit_tests_pass']},c={rn['cliff_oracle_pass']},ulp={rn['max_cliff_ulp']}) "
            f"golden(u={rg['unit_tests_pass']},c={rg['cliff_oracle_pass']},ulp={rg['max_cliff_ulp']}) ok={good}"
        )
        ok_all = ok_all and good
    return 0 if ok_all else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--llm-concurrency", type=int, default=4)
    ap.add_argument("--timeout-s", type=int, default=300)
    ap.add_argument("--no-resume", action="store_true")
    args = ap.parse_args()
    if args.preflight:
        return preflight()
    res_dir = ROOT / "benchmark" / "results"
    trials = run_grid(
        PROBLEMS,
        raw_dir=res_dir / "raw",
        repeats=args.repeats,
        llm_concurrency=args.llm_concurrency,
        timeout_s=args.timeout_s,
        resume=not args.no_resume,
    )
    bundle = {
        "schema": "ulpcliff/results/1",
        "repeats": args.repeats,
        "problems": [p.problem_id for p in PROBLEMS],
        "summary": summarize(trials),
        "trials": trials,
    }
    atomic_write_json(res_dir / "results.json", bundle)
    rep = write_report(bundle, res_dir / "report.html")
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    shutil.copyfile(rep, docs / "index.html")
    (docs / ".nojekyll").write_text("", encoding="utf-8")
    print(f"[ulpcliff] DONE n={bundle['summary']['n_trials']} errors={bundle['summary']['error_count']} tokens={bundle['summary']['total_tokens']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
