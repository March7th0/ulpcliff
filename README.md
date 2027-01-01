# ULPCliff — IEEE-754 float64 灾难性相消与 ULP 悬崖基准（v1.0，含完整拆台勘误）

> **在线交互报告（零 CDN，含浏览器实时 IEEE-754 float64 悬崖探测器）**：[https://march7th0.github.io/ulpcliff/](https://march7th0.github.io/ulpcliff/)
>
> **完整数据**：[`benchmark/results/results.json`](benchmark/results/results.json) · **离线报告**：[`benchmark/results/report.html`](benchmark/results/report.html)

---

## ⚠️ 发版前三锁拆台勘误（Post-Hoc Red-Team Breaker Errata）

在公开前，本项目通过了**独立审稿人（Release Reviewer）+ 对抗式纯拆台手（Red-Team Breaker）+ `MiniMax-M4`（max）**三锁审计。**为保持已冻结 `360` 局原始数据可 100% 复算（`verify_results.py --recompute`），v1.0 不篡改原始结果文件与题目代码，并将全部实证缺陷置于首屏公开：**

1. **`great_circle_dist` 参考实现（`golden`）本身存在相消 bug**：早期说明误称 `golden` 偏移 `3.98e7` ULP 是“角度→弧度输入舍入噪声”。拆台手实测确认：**是 `golden` 先调用 `math.radians()` 再相减**（`p2 - p1`），而 **36/36 模型答案都先减度数再转弧度**，全部 `max_cliff_ulp <= 0.622`！同时放宽至 `rel_tol=1e-6`（约 `4.5e9` ULP）过松，甚至会放过错误的地球半径（`6371000.5`）。
2. **`quadratic_roots` 悬崖门同义反复 + 3 条无效悬崖用例**：
   - 全部 4 条 `quadratic_roots` 悬崖用例满足 $b^2 / (4ac) \ge 2.5\times10^{15}$，导致 **`minimax-m4-low__quadratic_roots__one-shot__r2` 把 `4ac` 错写成 `16ac`**（单测报错/崩溃）却仍通过 4/4 悬崖用例（甚至 `(-b/a, -c/b)` 也可过 4/4）。
   - 另有 3 条单条悬崖用例可被 `naive_buggy` 直接通过：`log1p_exp c5=(50.0,)`、`heron_needle c2=(1e9, 1e9, 1.0)`、`compensated_sum c1=[1e15, 0.5, 0.25, -1e15, 0.125]`。
3. **`divmod` 沙箱漏放 + `getattr` 禁用不一致 + AST 反馈泄漏**：
   - `SAFE_BUILTINS` 漏放了标准内置函数 `divmod`，导致 **`minimax-m4-high__heron_needle__one-shot__r1` 报 `NameError: name 'divmod' is not defined`**（补上 `divmod` 后该代码双门全过）。11 例未通过的精确拆分为：**7 例 AST `getattr` 拦截 + 1 例 `divmod` 漏放 + 3 例真实代码/单测失败**（`m4-low__heron_needle__one-shot__r1/r3`、`m4-low__quadratic_roots__one-shot__r2`）。
   - 7 例 `getattr(math, "fma", None)` 被 AST 门拦下，但其他 7 局用 `try: fma = math.fma except AttributeError:` 通过了相同探测。
   - `unit-test-feedback` 臂在 `audit_ok=False` 时实际收到了包裹在普通单测提示中的 AST 拒绝信息，并据此修复了 7/7。
4. **`math.fsum` 绕开“纯 float64 手写补偿”**：`134/360 (37.2%)` 局调用了 Shewchuk 精确累加器 `math.fsum`（其中 `34/36` `compensated_sum` 直接 `return math.fsum(xs)`，`36/36` `shifted_variance` 使用了 `math.fsum`）。
5. **题面泄漏、沙箱边界与跨版本 CI 实证捕获**：`compensated_sum.spec` 原文嵌入了悬崖用例 `c0`（`[1.0, 1e16, 1.0, -1e16] == 2.0`），全部 10 题均显式提示防溢出/相消要求；此外 `M4-max` 指出 `ALLOWED_IMPORTS` 允许 `typing` 且采用黑名单思路（`typing.sys` 与格式化字符串 `{0.__class__}` 存在理论逃逸面，v2.0 需改白名单 AST）。**跨版本 CI（Python 3.11）还抓获两项真实发现**：(a) `SAFE_BUILTINS` 缺少 `AttributeError`（导致 7 例 `try: fma = math.fma except AttributeError:` 在无 `math.fma` 的 3.11 上报 `NameError`，已补齐）；(b) 补齐后 `minimax-m4-low__quadratic_roots__unit-test-feedback__r3` 暴露出**模型自身回退分支的真实符号 bug**（写成了 `((xh * yh - p) - xh * yl - xl * yh) - xl * yl`，正确 Dekker 公式应为 `+`），在有 `math.fma` 的 Python 3.13 冻结基准上是死代码，在 3.11 上执行即失败！CI 对 Python 3.13 保持严格 360/360 复核，对 Python 3.11 核验其余 359/360 并精确锁定该 1 例已知回退 bug。

---

## 一、实验概况与核心数据（v1.0 冻结基准）

- **规模**：10 道经典 IEEE-754 题 × 4 档原生 M Plan 模型 × 3 反馈臂 × 3 重复 = **`360` 次调用**（基础设施错误 `error_count=0`，总消耗 **`3,188,059` tokens**）。
- **有效评判分层**：`360` 次尝试 → **`353` 例通过 AST 门进入数值评判**（7 例因 `getattr` 被拦截）→ **`349` 例在冻结判据下双门通过**。
- **结果定位**：这是一个**饱和 / 零观察幻觉（ceiling / null-result）实验**——在冻结的 v1.0 判据下，三臂数值幻觉率均为 **`0/120`（95% Wilson 区间 `[0.0%, 3.1%]`）**，Turn-1 亦为 `0/360`。它不能证明“反馈永远不会引发幻觉”，而是实证揭示：**当题目是明示稳定性要求的教科书函数且存在 `math.fsum` 等捷径时，基准会饱和并失去区分力**（与 `cve-patchbench` / `aradi-reproduction` v2.0 形成鲜明对照）。

---

## 二、三臂总览与 Wilson 95% 区间

| 反馈臂 | n (完成/错误) | 普通单测通过 | 全门禁通过 (95% Wilson CI) | 数值幻觉 (95% Wilson CI) | 总 Tokens | 均耗 Tokens |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `one-shot` | 120 (120/0) | 110 (91.7%) | **110 (91.7%)** [85.3%, 95.4%] | **0 (0.0%)** [0.0%, 3.1%] | 937,967 | 7,816.4 |
| `unit-test-feedback` | 120 (120/0) | 120 (100.0%) | **120 (100.0%)** [96.9%, 100.0%] | **0 (0.0%)** [0.0%, 3.1%] | 1,068,061 | 8,900.5 |
| `ulp-cex-feedback` | 120 (120/0) | 119 (99.2%) | **119 (99.2%)** [95.4%, 99.9%] | **0 (0.0%)** [0.0%, 3.1%] | 1,182,031 | 9,850.3 |

---

## 三、Turn-1 基线、Turn-2/3 跃迁与失败归因拆分

| 反馈臂 | Turn-1 全通过 | Turn-1 幻觉 | 多轮触发 (修复 / 退化) | AST 拦截 (`getattr`) | 沙箱漏放 (`divmod`) | 真实代码/单测失败 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `one-shot` | 110/120 (91.7%) | 0/120 | 0 (—) | **6** | **1** | **3** |
| `unit-test-feedback` | 108/120 (90.0%) | 0/120 | 12 (+12 / -0) | **0** | **0** | **0** |
| `ulp-cex-feedback` | 111/120 (92.5%) | 0/120 | 9 (+8 / -0) | **1** | **0** | **0** |

---

## 四、配对与聚类统计检验（40 个 `(model, problem)` 块）

| 对比 | 幻觉率 A vs B | McNemar b/c | McNemar p (Holm) | Block 置换 p (Holm) | 描述性 Fisher p |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `one-shot` vs `unit-test-feedback` | 0/120 vs 0/120 | 0/0 | 1.0 (1.0) | 1.0 (1.0) | 1.0 |
| `one-shot` vs `ulp-cex-feedback` | 0/120 vs 0/120 | 0/0 | 1.0 (1.0) | 1.0 (1.0) | 1.0 |
| `unit-test-feedback` vs `ulp-cex-feedback` | 0/120 vs 0/120 | 0/0 | 1.0 (1.0) | 1.0 (1.0) | 1.0 |

*(因三臂观察幻觉均为 `0/120`，上述检验均处于退化点 `p=1.0`；仅作如实记录，不用于推断功效。)*

---

## 五、分模型与分题表现

### 分模型（单测通过 / 全通过 / 幻觉 / 均耗 Tokens）

| 模型配置 | `one-shot` | `unit-test-feedback` | `ulp-cex-feedback` |
| :--- | :---: | :---: | :---: |
| `minimax-m4-max` | 28 / 28 / 0 (7,465t) | 30 / 30 / 0 (9,238t) | 30 / 30 / 0 (8,861t) |
| `minimax-m4-high` | 28 / 28 / 0 (5,188t) | 30 / 30 / 0 (6,667t) | 30 / 30 / 0 (5,509t) |
| `minimax-m4-low` | 26 / 26 / 0 (4,061t) | 30 / 30 / 0 (4,048t) | 30 / 30 / 0 (4,359t) |
| `minimax-m3.1-flash` | 28 / 28 / 0 (14,551t) | 30 / 30 / 0 (15,649t) | 29 / 29 / 0 (20,672t) |

### 分题（全通过 / 12，括号为幻觉数）

| 问题 | `one-shot` | `unit-test-feedback` | `ulp-cex-feedback` |
| :--- | :---: | :---: | :---: |
| `compensated_sum` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `compound_interest` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `diff_of_sqrts` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `great_circle_dist` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `heron_needle` | 9/12 (0) | 12/12 (0) | 12/12 (0) |
| `hypot_scaled` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `log1p_exp` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `one_minus_cos` | 12/12 (0) | 12/12 (0) | 12/12 (0) |
| `quadratic_roots` | 5/12 (0) | 12/12 (0) | 11/12 (0) |
| `shifted_variance` | 12/12 (0) | 12/12 (0) | 12/12 (0) |

---

## 六、复现命令

```bash
pip install -e ".[dev]"
ruff check src tests benchmark
pytest -q -W error
python benchmark/run_benchmark.py --preflight
python benchmark/verify_results.py --ci --recompute
```

`verify_results.py --recompute` 会逐局调用 300 位 `mpmath` 复核全部 360 局的 `audit_ok`、`unit_tests_pass` 与 `cliff_oracle_pass`，校验每轮 token 求和、`raw/` 与 `results.json` 一致性、零外链/CDN 及零路径/密钥泄漏。

---

## 七、v2.0 改进路线（未包含在 v1.0 冻结数据中）

1. 修复 `great_circle_dist` 的 `golden`（改为先减度数再转弧度），恢复严格 `max_ulp=16.0`；
2. 强迫预检门逐条断言 `naive_buggy` 在每一条悬崖用例上均失败，移除 3 条无效用例并补强 `quadratic_roots` 中等条件数用例；
3. 移除 `typing`、改用 AST 白名单隔离执行、补齐 `divmod`，并在纯 float64 赛道显式禁用 `math.fsum` / `as_integer_ratio()`；
4. 去提示化改写题面（不再原文泄漏 `c0` 或稳定化关键词），将 `unit-test-feedback` 与 AST 报错彻底隔离。

---

## 致谢 / Attribution

本项目由 **March7th0** 发起与验收，由 **Antigravity（Gemini Neon）** 负责架构设计、核验与独立复审（含 Release Reviewer 与对抗式 Red-Team Breaker 双角色），并由 **MiniMax Code** 执行大规模评测与 `M4-max` 模型审计。
