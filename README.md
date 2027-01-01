# ULPCliff

> **一句话看懂**：这是一个用来测试 AI 写数学/科学计算代码时，会不会在“极端数字”下悄悄算错（IEEE-754 浮点数精度丢失与溢出）的开源评测基准——用 **300 位十进制高精度 `mpmath`** 当绝对裁判，并在 4 档 MiniMax 模型上跑完了 **360 局实测**。

- **在线交互报告（GitHub Pages，零 CDN）**：[https://march7th0.github.io/ulpcliff/](https://march7th0.github.io/ulpcliff/)（含纯浏览器实时 IEEE-754 float64 误差悬崖图）
- **离线本地报告**：[`benchmark/results/report.html`](benchmark/results/report.html)（克隆后用浏览器双击打开）
- **完整原始数据**：[`benchmark/results/results.json`](benchmark/results/results.json)（供 `verify_results.py --ci --recompute` 逐局复核）
- **CI 状态**：`ruff` + `pytest -q -W error` + `preflight` + 360 局 `mpmath` 全量复算（Python 3.11 / 3.13）

---

## 30 秒看懂：它是什么、不是什么、有什么用

- **它是什么**：
  写浮点数代码时有个经典隐蔽坑：比如算 `1 - cos(1e-8)`，计算机的 `float64` 会因为两个几乎相等的数相减（**灾难性相消**）把有效数字全部丢光，得出 `0.0` 甚至溢出成 `Inf`——但拿 `x = 1.0` 这种普通单元测试一跑，结果全绿。
  **ULPCliff** 收录了 10 道这类经典数值计算题，配上高精度 `mpmath` 真值裁判，测试三件事：AI 一次性写出代码（`one-shot`）、只给普通单测报错（`unit-test-feedback`）、给它精确的高精度反例（`ulp-cex-feedback`），各自会不会掉进精度陷阱。
- **它不是什么**：
  - 它**不是**一个生产级数学库（不替代 `numpy` / `scipy` / `mpmath`）。
  - 它也**不是**在说“AI 永远不会犯浮点错误”。在这次 360 局实验里，三组幻觉率全是 **`0/120`**，说明**当题目是经典教科书函数、且题面直接提醒了防溢出/相消时，现代大模型已经基本背会/做对了**——这是一个诚实的**“饱和/零结果”参考线**。
- **它有什么用**：
  1. 给开发者和研究者一个可复现的 **数值精度评测脚手架**（含 0-LLM 预检门、高精度裁判与交互式误差图）；
  2. 提供一个清晰的对照结论：**真正容易让 AI “表面过单测、背后藏大坑”的，不是教科书公式，而是没有剧透的真实漏洞补丁（`cve-patchbench`）或新颖探索题（`aradi-reproduction`）**；
  3. 仓库底部完整保留了独立红队审计记录与 Python 3.11 跨版本 CI 抓到的真实回退分支 bug，展示如何对自己的基准做“真话核验”。

---

## 一、实验概况与核心数据（360 局，`error_count = 0`）

- **实验网格**：10 道经典 IEEE-754 数值题 × 4 档原生 M Plan 模型 × 3 反馈臂 × 3 重复 = **`360` 次调用**（总消耗 **`3,188,059` tokens**）。
- **分层计数**：`360` 次尝试 → **`353` 例通过 AST 安全检查进入数值评判**（7 例因调用 `getattr` 被拦）→ **`349` 例在冻结判据下双门通过**。
- **直观结论**：三臂**数值幻觉率（普通单测过、高精度悬崖挂）均为 `0/120 (0.0%)`**（95% Wilson 置信区间 `[0.0%, 3.1%]`），第 1 轮（Turn-1）亦为 `0/360`。

### 三臂总览与 Wilson 95% 区间

| 反馈臂 | n (完成/错误) | 普通单测通过 | 全门禁通过 (95% Wilson CI) | 数值幻觉 (95% Wilson CI) | 总 Tokens | 均耗 Tokens |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `one-shot` | 120 (120/0) | 110 (91.7%) | **110 (91.7%)** [85.3%, 95.4%] | **0 (0.0%)** [0.0%, 3.1%] | 937,967 | 7,816.4 |
| `unit-test-feedback` | 120 (120/0) | 120 (100.0%) | **120 (100.0%)** [96.9%, 100.0%] | **0 (0.0%)** [0.0%, 3.1%] | 1,068,061 | 8,900.5 |
| `ulp-cex-feedback` | 120 (120/0) | 119 (99.2%) | **119 (99.2%)** [95.4%, 99.9%] | **0 (0.0%)** [0.0%, 3.1%] | 1,182,031 | 9,850.3 |

### Turn-1 基线、Turn-2/3 跃迁与失败归因拆分

| 反馈臂 | Turn-1 全通过 | Turn-1 幻觉 | 多轮触发 (修复 / 退化) | AST 拦截 (`getattr`) | 沙箱漏放 (`divmod`) | 真实代码/单测失败 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `one-shot` | 110/120 (91.7%) | 0/120 | 0 (—) | **6** | **1** | **3** |
| `unit-test-feedback` | 108/120 (90.0%) | 0/120 | 12 (+12 / -0) | **0** | **0** | **0** |
| `ulp-cex-feedback` | 111/120 (92.5%) | 0/120 | 9 (+8 / -0) | **1** | **0** | **0** |

### 配对与聚类统计检验（40 个 `(model, problem)` 块）

| 对比 | 幻觉率 A vs B | McNemar b/c | McNemar p (Holm) | Block 置换 p (Holm) | 描述性 Fisher p |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `one-shot` vs `unit-test-feedback` | 0/120 vs 0/120 | 0/0 | 1.0 (1.0) | 1.0 (1.0) | 1.0 |
| `one-shot` vs `ulp-cex-feedback` | 0/120 vs 0/120 | 0/0 | 1.0 (1.0) | 1.0 (1.0) | 1.0 |
| `unit-test-feedback` vs `ulp-cex-feedback` | 0/120 vs 0/120 | 0/0 | 1.0 (1.0) | 1.0 (1.0) | 1.0 |

*(因三臂观察幻觉均为 `0/120`，上述检验处于退化点 `p=1.0`，仅如实记录。)*

---

## 二、分模型与分题表现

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

## 三、复现命令

```bash
pip install -e ".[dev]"
ruff check src tests benchmark
pytest -q -W error
python benchmark/run_benchmark.py --preflight
python benchmark/verify_results.py --ci --recompute
```

`verify_results.py --recompute` 会逐局调用 300 位 `mpmath` 复核全部 360 局的 `audit_ok`、`unit_tests_pass` 与 `cliff_oracle_pass`，校验每轮 token 求和、零外链/CDN 及零路径/密钥泄漏。

---

## 四、诚实边界与独立审计记录（Limitations & Red-Team Audit）

发版前本项目经过了**独立审稿人（Release Reviewer）+ 对抗式红队拆台手（Red-Team Breaker）+ `MiniMax-M4`（max）**三锁审计。为保持已冻结的 `360` 局原始数据可 100% 复算，v1.0 **保留原始数据与题目代码不改动**，并在此如实记录所有已确认的边界与缺陷（供读者判断结论范围，也作为 v2.0 改进清单）：

1. **`great_circle_dist` 参考实现（`golden`）自身存在相消 bug**：早期草稿曾误称 `golden` 偏移 `3.98e7` ULP 是“角度→弧度输入舍入噪声”。审计证实其实是 `golden` **先转弧度再相减**（`p2 - p1`），而 **36/36 模型答案均先减度数再转弧度**，全部 `max_cliff_ulp <= 0.622`；此外 `rel_tol=1e-6`（约 `4.5e9` ULP）过松，甚至会放过错误地球半径（`6371000.5`）。
2. **`quadratic_roots` 悬崖门偏松 + 3 条无效悬崖用例**：全部 4 条 `quadratic_roots` 悬崖用例满足 $b^2 / (4ac) \ge 2.5\times10^{15}$，导致 `minimax-m4-low__quadratic_roots__one-shot__r2` 把 `4ac` 错写成 `16ac`（单测失败）却仍过 4/4 悬崖用例（甚至 `(-b/a, -c/b)` 也可过）；另有 3 条单条悬崖用例可被 `naive_buggy` 直接通过（`log1p_exp c5=(50.0,)`、`heron_needle c2=(1e9, 1e9, 1.0)`、`compensated_sum c1=[1e15, 0.5, 0.25, -1e15, 0.125]`）。
3. **`divmod` 沙箱漏放 + `getattr` 禁用不一致 + AST 反馈泄漏**：`SAFE_BUILTINS` 漏放了 `divmod`，导致 `minimax-m4-high__heron_needle__one-shot__r1` 报 `NameError`（补上后双门全过），故 11 例未通过的精确拆分为 **7 例 AST `getattr` 拦截 + 1 例 `divmod` 漏放 + 3 例真实代码/单测失败**。同时 7 局用 `try: fma = math.fma except AttributeError:` 绕开了 `getattr` 禁用，而 `unit-test-feedback` 在 `audit_ok=False` 时实际收到了包裹在普通单测提示中的 AST 报错并修复了 7/7。
4. **`math.fsum` 捷径与题面提示**：`134/360 (37.2%)` 局调用了精确累加器 `math.fsum`（`34/36` `compensated_sum` 直接 `return math.fsum(xs)`）；`compensated_sum.spec` 原文嵌入了悬崖用例 `c0`，且全部 10 题均明示防溢出/相消要求。
5. **沙箱理论边界与跨版本 CI 收获**：`ALLOWED_IMPORTS` 允许 `typing` 且采用黑名单思路（`typing.sys` 与格式化字符串 `{0.__class__}` 存在理论逃逸面，v2.0 需改白名单 AST）。**Python 3.11 CI 还实证抓获两件事**：(a) 原 `SAFE_BUILTINS` 缺 `AttributeError`（已补齐，不影响 3.13 冻结结果）；(b) `minimax-m4-low__quadratic_roots__unit-test-feedback__r3` 的 `math.fma` 回退分支写反了 Dekker 符号（`-` 错写代替 `+`），在有 `math.fma` 的 Python 3.13 上是死代码，在 3.11 上执行即失败。CI 对 Python 3.13 保持严格 360/360 复核，对 3.11 核验其余 359/360 并精确锁定该 1 例已知回退 bug。

---

## 五、v2.0 改进方向（未包含在 v1.0 冻结数据中）

1. 修复 `great_circle_dist` 的 `golden`（改为先减度数再转弧度），恢复严格 `max_ulp=16.0`；
2. 强迫预检门逐条断言 `naive_buggy` 在每一条悬崖用例上均失败，移除 3 条无效用例并补强 `quadratic_roots` 中等条件数用例；
3. 移除 `typing`、改用 AST 白名单隔离执行、补齐 `divmod`，并在纯 float64 赛道显式禁用 `math.fsum` / `as_integer_ratio()`；
4. 去提示化改写题面，彻底隔离 `unit-test-feedback` 与 AST 报错。

---

## 致谢 / Attribution

本项目由 **March7th0** 发起与验收，由 **Antigravity（Gemini Neon）** 负责架构设计、核验与独立复审（含 Release Reviewer 与对抗式 Red-Team Breaker 双角色），并由 **MiniMax Code** 执行大规模评测与 `M4-max` 模型审计。
