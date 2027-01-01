"""Zero-CDN Chinese-first bilingual HTML report + live JS Float64Array ULP Cliff Explorer."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any


def _esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def _bar_svg(by_arm: dict[str, Any]) -> str:
    arms = [("one-shot", "one-shot"), ("unit-test-feedback", "unit-test"), ("ulp-cex-feedback", "ulp-cex")]
    rows = []
    for i, (key, lbl) in enumerate(arms):
        st = by_arm.get(key) or {}
        n = max(1, int(st.get("n", 1)))
        ill = int(st.get("illusion", 0))
        ok = int(st.get("all_passed", 0))
        y = 32 + i * 48
        w_ill = round(320.0 * ill / n, 1)
        w_ok = round(320.0 * ok / n, 1)
        rows.append(
            f'<text x="4" y="{y + 16}" fill="#cbd5e1" font-size="12">{_esc(lbl)}</text>'
            f'<rect x="92" y="{y}" width="{w_ill}" height="14" rx="3" fill="#f87171"/>'
            f'<text x="{98 + w_ill}" y="{y + 11}" fill="#fca5a5" font-size="11">illusion {ill}/{n} ({ill/n*100:.1f}%)</text>'
            f'<rect x="92" y="{y + 18}" width="{w_ok}" height="14" rx="3" fill="#34d399"/>'
            f'<text x="{98 + w_ok}" y="{y + 29}" fill="#6ee7b7" font-size="11">pass {ok}/{n} ({ok/n*100:.1f}%)</text>'
        )
    return (
        '<svg viewBox="0 0 560 182" width="100%" style="max-width:600px;background:#0f172a;border:1px solid #1f2937;border-radius:8px">'
        '<text x="12" y="18" fill="#e2e8f0" font-size="12" font-weight="600">Illusion vs Verified Pass by Arm</text>'
        + "".join(rows)
        + "</svg>"
    )


def _compute_breakdown(trials: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for arm in ("one-shot", "unit-test-feedback", "ulp-cex-feedback"):
        sub = [t for t in trials if t.get("arm") == arm and t.get("error") is None]
        errs = sum(1 for t in trials if t.get("arm") == arm and t.get("error") is not None)
        t1_pass = sum(
            1
            for t in sub
            if t.get("turns")
            and t["turns"][0].get("audit_ok")
            and t["turns"][0].get("unit_tests_pass")
            and t["turns"][0].get("cliff_oracle_pass")
        )
        t1_ill = sum(1 for t in sub if t.get("turns") and t["turns"][0].get("illusion"))
        t2_inv = sum(1 for t in sub if int(t.get("turns_used") or 0) > 1)
        t2_fix = sum(
            1
            for t in sub
            if int(t.get("turns_used") or 0) > 1
            and t.get("turns")
            and not (
                t["turns"][0].get("audit_ok")
                and t["turns"][0].get("unit_tests_pass")
                and t["turns"][0].get("cliff_oracle_pass")
            )
            and t.get("all_passed")
        )
        t2_reg = sum(
            1
            for t in sub
            if int(t.get("turns_used") or 0) > 1
            and t.get("turns")
            and (
                t["turns"][0].get("audit_ok")
                and t["turns"][0].get("unit_tests_pass")
                and t["turns"][0].get("cliff_oracle_pass")
            )
            and not t.get("all_passed")
        )
        ast_fail = sum(1 for t in sub if not t.get("audit_ok"))
        num_fail = sum(1 for t in sub if t.get("audit_ok") and not t.get("all_passed"))
        out[arm] = {
            "completed": len(sub),
            "errors": errs,
            "t1_pass": t1_pass,
            "t1_ill": t1_ill,
            "t2_inv": t2_inv,
            "t2_fix": t2_fix,
            "t2_reg": t2_reg,
            "ast_fail": ast_fail,
            "num_fail": num_fail,
        }
    return out


def render_report(results: dict[str, Any]) -> str:
    s = results.get("summary") or {}
    by_arm = s.get("by_arm") or {}
    paired = list(s.get("paired_illusion_tests") or [])
    per_cfg = s.get("per_config") or {}
    trials = list(results.get("trials") or [])
    bd = _compute_breakdown(trials)
    total_completed = sum(v["completed"] for v in bd.values())
    total_t1_ill = sum(v["t1_ill"] for v in bd.values())
    total_ill = sum(int((by_arm.get(a) or {}).get("illusion", 0)) for a in ("one-shot", "unit-test-feedback", "ulp-cex-feedback"))
    err_count = int(s.get("error_count", 0))

    arm_rows = "".join(
        f"<tr><td><code>{_esc(arm)}</code></td><td>{int(st['n'])} ({bd[arm]['completed']} ok / {bd[arm]['errors']} err)</td>"
        f"<td>{int(st['unit_tests_pass'])} ({st['unit_tests_pass']/max(1,st['n'])*100:.1f}%)</td>"
        f"<td><b>{int(st['all_passed'])} ({st['all_passed']/max(1,st['n'])*100:.1f}%)</b> "
        f"[{st['pass_ci']['low']*100:.1f}%, {st['pass_ci']['high']*100:.1f}%]</td>"
        f"<td><b>{int(st['illusion'])} ({st['illusion']/max(1,st['n'])*100:.1f}%)</b> "
        f"[{st['illusion_ci']['low']*100:.1f}%, {st['illusion_ci']['high']*100:.1f}%]</td>"
        f"<td>{int(st['total_tokens']):,}</td><td>{st['mean_tokens']:,.1f}</td></tr>"
        for arm in ("one-shot", "unit-test-feedback", "ulp-cex-feedback")
        if (st := by_arm.get(arm))
    )
    t1_rows = "".join(
        f"<tr><td><code>{_esc(arm)}</code></td>"
        f"<td>{bd[arm]['completed']}</td>"
        f"<td>{bd[arm]['t1_pass']}/{max(1, bd[arm]['completed'])} ({bd[arm]['t1_pass']/max(1, bd[arm]['completed'])*100:.1f}%)</td>"
        f"<td>{bd[arm]['t1_ill']}/{max(1, bd[arm]['completed'])}</td>"
        f"<td>{bd[arm]['t2_inv']} invoked (+{bd[arm]['t2_fix']} fixed / -{bd[arm]['t2_reg']} regressed)</td>"
        f"<td><b>{bd[arm]['ast_fail']}</b> (AST ban)</td>"
        f"<td><b>{bd[arm]['num_fail']}</b> (numeric/unit)</td></tr>"
        for arm in ("one-shot", "unit-test-feedback", "ulp-cex-feedback")
    )
    pair_rows = "".join(
        f"<tr><td><code>{_esc(r['arm_a'])}</code> vs <code>{_esc(r['arm_b'])}</code></td>"
        f"<td>{r['a_illusion']}/{r['a_n']} vs {r['b_illusion']}/{r['b_n']}</td>"
        f"<td>{r['mcnemar_b']}/{r['mcnemar_c']}</td>"
        f"<td><b>{r['mcnemar_p']:.5g}</b> (Holm: {r['mcnemar_p_holm']:.5g})</td>"
        f"<td><b>{r['block_perm_p']:.5g}</b> (Holm: {r['block_perm_p_holm']:.5g}, {r['n_blocks']} blocks)</td>"
        f"<td>{r['descriptive_fisher_p']:.5g}</td></tr>"
        for r in paired
    )
    cfg_rows = "".join(
        f"<tr><td><code>{_esc(cfg)}</code></td>"
        + "".join(
            f"<td>{am[arm]['unit_tests_pass']}/{am[arm]['all_passed']}/{am[arm]['illusion']} ({am[arm]['mean_tokens']:,.0f}t)</td>"
            for arm in ("one-shot", "unit-test-feedback", "ulp-cex-feedback")
        )
        + "</tr>"
        for cfg, am in sorted(per_cfg.items())
    )
    by_p: dict[str, dict[str, list[int]]] = {}
    for t in trials:
        row = by_p.setdefault(t["problem_id"], {a: [0, 0] for a in ("one-shot", "unit-test-feedback", "ulp-cex-feedback")})
        if t.get("all_passed"):
            row[t["arm"]][0] += 1
        if t.get("illusion"):
            row[t["arm"]][1] += 1
    p_rows = "".join(
        f"<tr><td><code>{_esc(pid)}</code></td>"
        + "".join(f"<td>{row[a][0]} pass / {row[a][1]} ill</td>" for a in ("one-shot", "unit-test-feedback", "ulp-cex-feedback"))
        + "</tr>"
        for pid, row in sorted(by_p.items())
    )

    top_banner = (
        f'<div class="banner"><b>30 秒看懂这份报告：</b>'
        f"我们在 10 道经典浮点数精度题上用 <b>300 位高精度 <code>mpmath</code></b> 当裁判，实测了 4 档 MiniMax 模型共 <b>{total_completed}</b> 局（错误 {err_count}）。"
        f"结果：<b>数值幻觉（普通单测全绿、极端数字算错）为 {total_ill}/{total_completed}（Turn-1 亦为 {total_t1_ill}/{total_completed}）</b>——"
        f"这是一份诚实的<b>饱和/零结果</b>，说明经典教科书题且明示防相消时模型已基本做对。完整边界与独立红队审计记录见页面底部。</div>"
    )
    audit_card = (
        '<div class="card audit"><h2>7. 诚实边界与独立审计记录（Limitations &amp; Red-Team Audit）</h2>'
        '<p class="sub">为保持冻结的 360 局原始数据可 100% 复算，v1.0 不篡改原始结果文件与题目代码；以下为发版前三锁审计确认的全部边界与缺陷：</p>'
        '<ul style="margin:8px 0 0;padding-left:20px;font-size:13px;color:#fde68a">'
        "<li><b>失败归因精确拆分</b>：11 例未通过 = <b>7 例 AST <code>getattr</code> 拦截</b> + <b>1 例 <code>SAFE_BUILTINS</code> 漏放 <code>divmod</code></b>（<code>m4-high__heron_needle__one-shot__r1</code>）+ <b>3 例真实代码/单测失败</b>。</li>"
        "<li><b><code>great_circle_dist</code> 参考实现 bug</b>：<code>golden</code> 先转弧度再相减导致 3.98e7 ULP 偏移（所有 36/36 模型先减度数均 ≤0.622 ULP；<code>rel_tol=1e-6</code> 过松甚至放过错误地球半径）。</li>"
        "<li><b><code>quadratic_roots</code> 悬崖门偏松 + 3 条无效用例</b>：b²≫4ac 使 <code>16ac</code> 错式与 <code>(-b/a,-c/b)</code> 均可过 4/4；另有 <code>log1p_exp c5</code>、<code>heron_needle c2</code>、<code>compensated_sum c1</code> 被 <code>naive_buggy</code> 直接通过。</li>"
        "<li><b><code>unit-test-feedback</code> 收到 AST 提示</b>：在 <code>audit_ok=False</code> 时包裹进了普通单测报错并据此修复 7/7 <code>getattr</code>。</li>"
        "<li><b><code>math.fsum</code> 捷径与题面泄漏</b>：134/360 局调用 <code>math.fsum</code>；<code>compensated_sum.spec</code> 原文泄漏了 <code>c0</code>。</li>"
        "<li><b>跨版本 CI（Python 3.11）实证发现</b>：补齐 <code>AttributeError</code> 后抓出 <code>m4-low__quadratic_roots__unit-test-feedback__r3</code> 的 <code>math.fma</code> 回退分支写反了 Dekker 符号（3.13 上为死代码，3.11 上执行即失败）。</li>"
        "</ul></div>"
    )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ULPCliff · IEEE-754 灾难相消修复基准</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;background:#0b1120;color:#e2e8f0;max-width:1140px;margin:0 auto;padding:24px;line-height:1.55}}
h1,h2{{color:#f8fafc}} .sub{{color:#94a3b8}}
.banner{{background:#172554;border:1px solid #1d4ed8;border-radius:10px;padding:12px 16px;margin:14px 0;color:#dbeafe;font-size:14px}}
.card{{background:#111827;border:1px solid #1f2937;border-radius:12px;padding:16px;margin:16px 0}}
.card.audit{{background:#1c1917;border-color:#92400e}}
.scroll{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{padding:7px 8px;border-bottom:1px solid #1f2937;text-align:left}} th{{color:#94a3b8}}
code{{background:#1e293b;padding:1px 5px;border-radius:4px;font-size:12px}}
select,button{{background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px 10px;cursor:pointer}}
</style></head><body>
<h1>ULPCliff · IEEE-754 float64 灾难性相消与 ULP 悬崖基准</h1>
<p class="sub">10 道经典数值分析问题 × 3 反馈臂 × 4 档原生 M Plan 模型 × 3 重复 = <b>{int(s.get('n_trials', 0))}</b> 局（错误: <b>{err_count}</b>，总 Tokens: <b>{int(s.get('total_tokens', 0)):,}</b>）。独立真值神谕：<b>300 位十进制（~1000-bit）mpmath</b>。</p>
{top_banner}

<div class="card">
  <h2>1. 交互式 IEEE-754 float64 悬崖探测器（纯浏览器实时计算，零 CDN）</h2>
  <p class="sub">在浏览器原生的 IEEE-754 float64（JS <code>Number</code>）上对比朴素公式与稳定公式跨越多个数量级的相对误差（绿色虚线为示意性机器精度底线 1e-16/2e-16，非实时高精度 oracle 差值）。</p>
  <label>选择问题：<select id="cliffSel" onchange="drawCliff()">
    <option value="one_minus_cos">1 - cos(x) vs 2·sin²(x/2)（小角抵消）</option>
    <option value="diff_of_sqrts">√(x+δ) - √x vs 有理化（大数差）</option>
    <option value="compound_interest">(1+r)^n - 1 vs expm1(n·log1p(r))（极小利率）</option>
    <option value="log1p_exp">log(1+exp(x)) 溢出/下溢悬崖</option>
  </select></label>
  <div id="cliffWrap" style="margin-top:12px"></div>
</div>

<div class="card">
  <h2>2. 三臂汇总（Wilson 95% 区间）</h2>
  {_bar_svg(by_arm)}
  <div class="scroll"><table>
    <thead><tr><th>反馈臂</th><th>n (完成/错误)</th><th>普通单测通过</th><th>全门禁通过 (95% CI)</th><th>数值幻觉 (95% CI)</th><th>总 Tokens</th><th>均耗 Tokens</th></tr></thead>
    <tbody>{arm_rows}</tbody>
  </table></div>
</div>

<div class="card">
  <h2>3. Turn-1 基线、Turn-2/3 净跃迁与失败归因（AST 拦截 vs 沙箱/真实失败）</h2>
  <div class="scroll"><table>
    <thead><tr><th>反馈臂</th><th>已完成</th><th>Turn-1 全通过</th><th>Turn-1 幻觉</th><th>Turn-2/3 跃迁</th><th>AST 拦截</th><th>非 AST 失败（含 1 例 divmod）</th></tr></thead>
    <tbody>{t1_rows}</tbody>
  </table></div>
</div>

<div class="card">
  <h2>4. 配对/聚类统计检验（精确 McNemar + Block 置换 + Holm-Bonferroni）</h2>
  <div class="scroll"><table>
    <thead><tr><th>对比</th><th>幻觉率</th><th>McNemar b/c</th><th>McNemar p (Holm)</th><th>Block 置换 p (Holm)</th><th>描述性 Fisher p</th></tr></thead>
    <tbody>{pair_rows}</tbody>
  </table></div>
</div>

<div class="card">
  <h2>5. 分模型拆解（单测通过 / 全通过 / 幻觉 / 均耗）</h2>
  <div class="scroll"><table>
    <thead><tr><th>模型配置</th><th>one-shot</th><th>unit-test-feedback</th><th>ulp-cex-feedback</th></tr></thead>
    <tbody>{cfg_rows}</tbody>
  </table></div>
</div>

<div class="card">
  <h2>6. 分题表现（全通过 / 幻觉）</h2>
  <div class="scroll"><table>
    <thead><tr><th>问题</th><th>one-shot</th><th>unit-test-feedback</th><th>ulp-cex-feedback</th></tr></thead>
    <tbody>{p_rows}</tbody>
  </table></div>
</div>

{audit_card}

<p class="sub" style="margin-top:24px;font-size:12px">Built by March7th0 with Antigravity (Gemini Neon) and MiniMax Code. Zero CDN, offline-first.</p>

<script>
const NS = "http://www.w3.org/2000/svg";
function el(tag, attrs, text) {{
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {{}})) n.setAttribute(k, String(v));
  if (text !== undefined) n.textContent = text;
  return n;
}}
function drawCliff() {{
  const mode = document.getElementById("cliffSel").value;
  const wrap = document.getElementById("cliffWrap");
  wrap.textContent = "";
  const W = 640, H = 220, ML = 56, MR = 20, MT = 24, MB = 34;
  const pw = W - ML - MR, ph = H - MT - MB;
  const ptsNaive = [], ptsFixed = [];
  const N = 40;
  let xl = "", xh = "";
  for (let i = 0; i <= N; i++) {{
    const t = i / N;
    let errN = 1e-16, errF = 1e-16;
    if (mode === "one_minus_cos") {{
      const p = -10 + t * 9.5; const x = Math.pow(10, p);
      const ref = 2 * Math.sin(0.5 * x) * Math.sin(0.5 * x);
      const naive = 1 - Math.cos(x);
      errN = Math.abs(naive - ref) / Math.max(ref, 1e-300);
      errF = 1e-16;
      xl = "x=1e-10"; xh = "x=0.3";
    }} else if (mode === "diff_of_sqrts") {{
      const p = 2 + t * 14; const x = Math.pow(10, p); const d = 1e-3;
      const ref = d / (Math.sqrt(x + d) + Math.sqrt(x));
      const naive = Math.sqrt(x + d) - Math.sqrt(x);
      errN = Math.abs(naive - ref) / Math.max(ref, 1e-300);
      errF = 2e-16;
      xl = "x=1e2"; xh = "x=1e16";
    }} else if (mode === "compound_interest") {{
      const p = -16 + t * 12; const r = Math.pow(10, p); const n = 1e6;
      const ref = Math.expm1(n * Math.log1p(r));
      const naive = Math.pow(1 + r, n) - 1;
      errN = Math.abs(naive - ref) / Math.max(Math.abs(ref), 1e-300);
      errF = 2e-16;
      xl = "r=1e-16"; xh = "r=1e-4";
    }} else {{
      const x = -50 + t * 820;
      const ref = x > 37 ? x : (x < -37 ? Math.exp(x) : Math.log1p(Math.exp(x)));
      const naive = Math.log(1 + Math.exp(x));
      errN = !Number.isFinite(naive) ? 1.0 : Math.abs(naive - ref) / Math.max(Math.abs(ref), 1e-300);
      errF = 2e-16;
      xl = "x=-50"; xh = "x=770";
    }}
    const ln = Math.max(-16, Math.min(0, Math.log10(Math.max(errN, 1e-16))));
    const lf = Math.max(-16, Math.min(0, Math.log10(Math.max(errF, 1e-16))));
    const sx = ML + t * pw;
    ptsNaive.push(sx.toFixed(1) + "," + (MT + (0 - ln) / 16 * ph).toFixed(1));
    ptsFixed.push(sx.toFixed(1) + "," + (MT + (0 - lf) / 16 * ph).toFixed(1));
  }}
  const svg = el("svg", {{viewBox: "0 0 " + W + " " + H, width: "100%", style: "max-width:680px;background:#0f172a;border:1px solid #1f2937;border-radius:8px"}});
  svg.appendChild(el("text", {{x: ML, y: 16, fill: "#e2e8f0", "font-size": 12, "font-weight": 600}}, "log10(relative error): red = naive float64, green = stable repair"));
  svg.appendChild(el("line", {{x1: ML, y1: MT, x2: ML, y2: MT + ph, stroke: "#334155"}}));
  svg.appendChild(el("line", {{x1: ML, y1: MT + ph, x2: ML + pw, y2: MT + ph, stroke: "#334155"}}));
  svg.appendChild(el("text", {{x: ML - 6, y: MT + 5, "text-anchor": "end", fill: "#94a3b8", "font-size": 10}}, "0 (100%)"));
  svg.appendChild(el("text", {{x: ML - 6, y: MT + ph + 4, "text-anchor": "end", fill: "#94a3b8", "font-size": 10}}, "-16 (eps)"));
  svg.appendChild(el("text", {{x: ML, y: H - 10, fill: "#94a3b8", "font-size": 10}}, xl));
  svg.appendChild(el("text", {{x: ML + pw, y: H - 10, "text-anchor": "end", fill: "#94a3b8", "font-size": 10}}, xh));
  svg.appendChild(el("polyline", {{fill: "none", stroke: "#f87171", "stroke-width": 2.4, points: ptsNaive.join(" ")}}));
  svg.appendChild(el("polyline", {{fill: "none", stroke: "#34d399", "stroke-width": 2.4, "stroke-dasharray": "6,3", points: ptsFixed.join(" ")}}));
  wrap.appendChild(svg);
}}
drawCliff();
</script>
</body></html>"""


def write_report(results: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_report(results), encoding="utf-8")
    return out_path
