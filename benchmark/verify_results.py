#!/usr/bin/env python3
"""Hardened verifier for ULPCliff (checks raw parity, turn provenance, full mpmath recompute, HTML & leaks)."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ulpcliff.benchmark import ARMS, CONFIGS, MAX_TURNS, make_trial_id, summarize  # noqa: E402
from ulpcliff.oracle import evaluate_code  # noqa: E402
from ulpcliff.problems import PROBLEMS  # noqa: E402

LEAK_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/]|\\Users\\[^\\]+|/Users/[^/]+|/home/[^/]+|AppData|\.minimax|sk-[A-Za-z0-9_-]{12,}",
    re.IGNORECASE,
)


def _iter_strings(obj: object):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for x in obj:
            yield from _iter_strings(x)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _iter_strings(v)


def _parse_expected_errors(args: list[str]) -> int:
    if "--expected-errors" in args:
        idx = args.index("--expected-errors")
        if idx + 1 < len(args):
            return int(args[idx + 1])
    for a in args:
        if a.startswith("--expected-errors="):
            return int(a.split("=", 1)[1])
    return 0


def _parse_allowed_legacy_fma(args: list[str]) -> set[str]:
    allowed: set[str] = set()
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--allow-legacy-fma-mismatch" and i + 1 < len(args):
            allowed.add(args[i + 1])
            i += 2
        elif a.startswith("--allow-legacy-fma-mismatch="):
            allowed.add(a.split("=", 1)[1])
            i += 1
        else:
            i += 1
    return allowed


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    ci_mode = "--ci" in args
    recompute = "--recompute" in args
    expected_errors = _parse_expected_errors(args)
    allowed_legacy = _parse_allowed_legacy_fma(args)
    if allowed_legacy and hasattr(math, "fma"):
        print("ERROR: --allow-legacy-fma-mismatch is only permitted on Python builds without math.fma", file=sys.stderr)
        return 1
    res_path = ROOT / "benchmark" / "results" / "results.json"
    raw_dir = ROOT / "benchmark" / "results" / "raw"
    if not res_path.is_file():
        print("ERROR: missing results.json", file=sys.stderr)
        return 1
    data = json.loads(res_path.read_text(encoding="utf-8"))
    trials = list(data.get("trials") or [])
    repeats = int(data.get("repeats") or 0)
    expected = {
        make_trial_id(cfg.name, p.problem_id, arm, r)
        for p in PROBLEMS
        for cfg in CONFIGS
        for arm in ARMS
        for r in range(1, repeats + 1)
    }
    problems: list[str] = []
    if len(trials) != len(expected):
        problems.append(f"grid size {len(trials)} != {len(expected)}")
    got_ids = [str(t.get("trial_id")) for t in trials]
    if set(got_ids) != expected or len(got_ids) != len(set(got_ids)):
        problems.append("trial_id grid mismatch or duplicates")
    actual_errors = int((data.get("summary") or {}).get("error_count") or 0)
    if actual_errors != expected_errors:
        problems.append(f"error_count={actual_errors} != expected_errors={expected_errors}")
    if not ci_mode:
        if not raw_dir.is_dir():
            problems.append("missing benchmark/results/raw directory in non-CI mode")
        else:
            for t in trials:
                rp = raw_dir / f"{t['trial_id']}.json"
                if not rp.is_file():
                    problems.append(f"missing raw file for {t['trial_id']}")
                elif json.loads(rp.read_text(encoding="utf-8")) != t:
                    problems.append(f"raw != results for {t['trial_id']}")

    pmap = {p.problem_id: p for p in PROBLEMS}
    cmap = {c.name: c for c in CONFIGS}
    recomputed_count = 0
    seen_legacy_mismatches: set[str] = set()
    for t in trials:
        tid = t["trial_id"]
        cfg = cmap[t["config"]]
        if t.get("error") is not None:
            continue
        if not t.get("turn_models") or t["turn_models"] != t["turn_actual_models"] or any(
            m != cfg.model for m in t["turn_models"]
        ):
            problems.append(f"{tid}: model provenance mismatch")
        if t["arm"] == "one-shot" and t["turns_used"] != 1:
            problems.append(f"{tid}: one-shot must use 1 turn")
        elif not (1 <= t["turns_used"] <= MAX_TURNS[t["arm"]]):
            problems.append(f"{tid}: invalid turns_used={t['turns_used']}")
        if t["input_tokens"] + t["output_tokens"] + t["cache_read_tokens"] != t["total_tokens"]:
            problems.append(f"{tid}: token sum mismatch")
        if sum(int(tr.get("total_tokens", 0)) for tr in (t.get("turns") or [])) != t["total_tokens"]:
            problems.append(f"{tid}: turn total_tokens sum mismatch")
        if t["illusion"] != (bool(t["unit_tests_pass"]) and not bool(t["cliff_oracle_pass"])):
            problems.append(f"{tid}: illusion boolean mismatch")
        if t["all_passed"] != (bool(t["audit_ok"]) and bool(t["unit_tests_pass"]) and bool(t["cliff_oracle_pass"])):
            problems.append(f"{tid}: all_passed boolean mismatch")
        if recompute:
            ev = evaluate_code(t.get("final_code", ""), pmap[t["problem_id"]], timeout_s=5.0)
            recomputed_count += 1
            if (
                ev["audit_ok"] != t["audit_ok"]
                or ev["unit_tests_pass"] != t["unit_tests_pass"]
                or ev["cliff_oracle_pass"] != t["cliff_oracle_pass"]
            ):
                if tid in allowed_legacy and not hasattr(math, "fma"):
                    seen_legacy_mismatches.add(tid)
                else:
                    problems.append(f"{tid}: live mpmath recompute mismatch")

    if recompute and allowed_legacy and seen_legacy_mismatches != allowed_legacy:
        missing = sorted(allowed_legacy - seen_legacy_mismatches)
        problems.append(f"expected legacy math.fma mismatch(es) did not trigger: {missing}")

    if summarize(trials) != data.get("summary"):
        problems.append("summary mismatch vs recomputed")

    for s in _iter_strings(data):
        if LEAK_RE.search(s):
            problems.append("leak pattern matched in results.json (value redacted)")
            break

    for html_path in (ROOT / "benchmark" / "results" / "report.html", ROOT / "docs" / "index.html"):
        if html_path.is_file():
            txt = html_path.read_text(encoding="utf-8")
            if LEAK_RE.search(txt):
                problems.append(f"leak pattern matched in {html_path.name}")
            scrubbed = txt.replace("http://www.w3.org/2000/svg", "")
            if "cdn." in scrubbed.lower() or "http://" in scrubbed.lower() or "https://" in scrubbed.lower():
                problems.append(f"external URL/CDN found in {html_path.name}")

    if problems:
        print("VERIFY_ULPCLIFF_FAIL:", len(problems), file=sys.stderr)
        for p in problems[:20]:
            print(" -", p, file=sys.stderr)
        return 1
    print(
        f"VERIFY_ULPCLIFF_OK trials={len(trials)} errors={actual_errors} "
        f"recomputed={recomputed_count} tokens={data['summary']['total_tokens']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
