---
name: goldbach-research-loop
description: Goldbach 社区科研闭环。用通用数学研究尺子从母题剩余义务发现缺口、比较路线、预览依赖、双轨拆题，并根据社区成果实代决定下一题。用于外部发现、四源查重、难度评分、锁版 Lean 验题、授权分组发布与回读、只读巡检和回接、历史走查及研究台、路线与题卡管理。
---

# Goldbach 社区科研闭环（拆题、发布、巡检与回接）

**发现缺口就先讲，整波复核后再制卡。** 收到母题、补题或持续研究任务时，用[通用数学研究尺子](references/research-ruler.md)在原规划表写清当前卡点、最小检验、结果会改变的决定和下一步。先给用户看有依据的候选，再按[整波规划](references/decomposition-deliverables.md#社区开工与整波规划)从终点倒推义务、从已核验输入正推可并行任务。题数由实质工作决定，不设配额。限定单项、只读或暂停时沿用原范围。

**先画出子题、路线母题和总母题的关系。** 每条独立路线都要说清它最终交付什么、怎样接回总题。发题前逐题演示肯定、否定和只排除一个样本各能改变哪条路线。用户要求先看关系时，先交[路线预览](references/decomposition-deliverables.md#路线母题与结果回接)，不先冻结题面或发布。执行公开攻关时，核实总题和获准的路线母题都能直接交卷。已有等价题号先复用，缺口按授权补齐。详见[母题交卷入口](references/decomposition-deliverables.md#母题交卷入口)。

`statement`、`module`、`file` 发布即冻结，错题只能发新题再关旧题，流程顺序因此固定。

## 运行模式与 3 秒查读导航

先按本次任务类型直达对应参考（**无需一次通读全部文件**）：

| 你现在要做什么 | 必读参考（仅读这 2–3 份即可开工） |
|---|---|
| **母题诊断、整波规划与双轨拆题** | [研究尺子与选题](references/research-ruler.md) ＋ [拆题产出规范](references/decomposition-deliverables.md) ＋ 制卡时读[题面与文本规则](references/statement-and-text-rules.md) |
| **难度审查、四源查重、试算、Lean 批检与评分** | [拆题与复核指南](references/difficulty-and-review-guide.md) ＋ [评分说明](references/task-scoring-rubric.md) ＋ [本机 Lean 配置](references/lean-local-setup.md) |
| **授权建路线、预演、分批发布与回读** | [接口契约](references/desk-api-contract.md) ＋ [正式站补充记录](references/local-desk-notes.md) ＋ [令牌与保密](references/auth-and-secrets.md)（新台加读 [动态研究台](references/dynamic-desks.md)，断点续查用 [离线续查清单](references/approved-queue.md)） |
| **只读回接社区/外部成果或历史桌面走查** | [只读回接](references/community-reintegration.md) ＋ [交卷后独立核验](references/difficulty-and-review-guide.md#46-用户交卷后的独立核验) ＋ [按结果重算](references/research-ruler.md#有一份回流就重算) |
| **定时只读巡检、多席团队与跨宿主续接** | [定时巡检与自动闭环](references/desk-watch-and-loop.md) ＋ [执行与协调](references/execution-and-coordination.md)（按需选读 [Gemini](references/gemini-execution.md) / [DOT](references/dot-execution.md) / [MOLS](references/mols-execution.md)） |

- **只读回接硬红线**：进入只读回接 / 历史走查模式时，**严禁派题、发题、建台、写站或修改平台状态/积分/署名，研究暂停时严禁启动证明或代理**。
- **切片入口**：只查覆盖做第 7 步（`collision_check.py --corpus <语料> --sweep-only`）；只评分做第 8a 步；只发布从第 10 步起（须沿用同一最终版本的有效前置审查）；只回读做第 13 步。切片不豁免双轨、授权、冻结题面或回读门禁。

## 九条硬规矩（细节见各唯一权威出处）

1. **社区制卡先做纸面推导**。先完成整波复核、非作者纸审与反例筛查，再用锁版 Lean 的 `sorry` stub 核题面类型与字节数。拟发题的完整形式化留给社区。另获授权的关键推导试验、私有证明、交卷和验收回放按各自流程执行。暂停指令优先。
2. **发布须覆盖本批授权**：提交、建/覆路线、PATCH、关闭均需用户对本批明确授权；预演仍遵守联网与写探测限制。
3. **令牌与探测**。Windows 用 DPAPI 将 `GOLDBACH_TOKEN` 只加载到目标进程，用后即清，不落盘不打印。未设探测题时 `desk_api.py` 只读 whoami 核权限。显式设置 `GOLDBACH_PROBE_TASK` 后，写命令包括预演会先对获准自有题做真实 PATCH。`desk_auth.py --check` 和 `preflight.py --probe` 也会写入。拒绝时停止该操作，详见[令牌与保密](references/auth-and-secrets.md)。
4. **双轨准入、垂直拆题与 99+1 风险检查**。Track A（`lemma / endpoint / conditional`）须有完整证明依据，死题数为 0。Track B（`role: target`、`tier: research`、`status_kind: open_conjecture`）须经实质化简，单列 `research_open`，不混入常规池。存量开放目标优先垂直拆解，遵守[分支推进三问与“赚来的否定”红线](references/decomposition-deliverables.md#分支推进门禁三问防-991)。仍有一个难点时复查整批净收益。能改变研究选择的局部推进可保留，不能据此宣称完整拆解。
5. **两次复用检查**：派工前先比同假设最强适用基线（[派工前比较与范围检查](references/decomposition-deliverables.md#派工前比较与范围检查)），发题前完成全状态四源语义查重（[逐题语义查重与复用](references/difficulty-and-review-guide.md#32-逐题语义查重与复用)）；关键覆盖待核则阻断发布。
6. **每批全局复盘与持续外部发现**：扩大投入、每批结束、成果回接或重要外部输入到来时，将正确性与续投价值分开判断，零增量同机制停枝但不宣称母题耗尽；持续增量查论文/勘误、GitHub 证明仓库及 AI 方法并做最小适配检验（见 [全局复盘与续投判断](references/decomposition-deliverables.md#全局复盘与续投判断) 与 [持续向外探索](references/decomposition-deliverables.md#持续向外探索)）。
7. **公开可开工与固定来源**：非作者仅凭公开双语卡和可访问依赖即可开工；`source` 必须是已解析公开固定链接，私有仓库与未公开稿只在本机使用（见 [题面与文本规则](references/statement-and-text-rules.md)）。
8. **发布前逐题签核与分流验收**：提交前绑定最终版本与全套必需门（任一非 PASS 阻断该题）；B 的文档分类与平台真实推荐/领取分流分别验收（见 [发布签核与回读](references/difficulty-and-review-guide.md#43-发布)）。
9. **自主选题、核验与回接分离**：不自动派题、不代领；发布、领取、独立核验、平台裁决、积分/署名和主攻同样本实代分开留证（见 [社区成果回接](references/community-reintegration.md)）。

## 配置

环境变量不跨命令保留，每个命令块开头重设；运行 `python scripts/preflight.py` 做只读自检，缺项读 [首次运行清单](references/first-run-setup.md)。

| 变量 | 用途 | 本项目的值 |
|---|---|---|
| `GOLDBACH_BASE` | 便携接口脚本基址（`publish_tasks.py` 另用内置正式站或 `--staging`） | 正式站 `https://www.goldbach.tech`，预发站 `https://staging.goldbach.tech` |
| `GOLDBACH_TOKEN` | 写操作及 `whoami` | 从用户 DPAPI 密文加载到该进程 |
| `GOLDBACH_PROBE_TASK` | 写探测目标 | 自有已发布题号 |
| `GOLDBACH_LEAN_REPO` | 第 6 步批检 | 锁定工具链对应、已构 Mathlib 的 Lean 工程 |
| `GOLDBACH_LEAN` | 第 6 步可执行文件 | 默认 `lean` |

## 四阶段闭环总览

每个母题由一名总协调维护统一记录，每题指定主作者，每批指定唯一发布写入者；作者与非作者审查实际分开。职责不绑定特定模型或固定人数，研究与辅助维护分开核算（见 [执行与协调](references/execution-and-coordination.md)）。

| 阶段 | 核心动作 | 必交产物与权威细则 |
|---|---|---|
| **① 回收与发现（Harvest）** | 读实时台面回收旧题/反例/卡点；按周期与事件做增量外部发现 | 反馈表、活分支与避让范围、已核来源表（[产出规范](references/decomposition-deliverables.md)） |
| **② 构思、反测与复盘（Conjecture & Gate）** | 主攻与内部鬼脑（先封盲稿）提出不同机制；红队反测/改题；先过全局续投判断，缺接口则限额内测 | 候选机制与最小反测证据、续投判断结论（[全局复盘](references/decomposition-deliverables.md#全局复盘与续投判断)） |
| **③ 制卡与独审（Decompose & Verify）** | 整波规划、双轨规格与目标卡、全量试算、锁版 Lean 批检、四源语义查重、双语与五档评分、双非作者复核 | 0 死题 A + 完整目标卡 B、全绿门禁审阅页（[复核指南](references/difficulty-and-review-guide.md)、[评分细则](references/task-scoring-rubric.md)） |
| **④ 发布、巡检与回接（Publish, Watch & Loop）** | 授权预演/分批提交/0 差异回读入池；社区自主攻关；定时只读巡检 + 内部检验 + 外部发现三线并行；单题有实质输入即核验实代并回全局复盘 | 发布回执与回读快照、巡检基线、实代回接台账（[定时巡检](references/desk-watch-and-loop.md)、[只读回接](references/community-reintegration.md)） |

## 操作步骤

每组按依赖和门禁顺序执行。早期缺口和候选图是研究预览，标清待核项。独立组过审即可在本批授权内分批提交。任何实质回流都及时走第 16–17 步，重查受影响的候选与下游。

1. **回收反馈与定范围**：用 `desk_api.py routes` / `catalogue` / `search` 回收实时台面成果、反例与卡点，合并外部发现；定下母题版本、本波里程碑与避让范围，已证旧模块直接复用。
2. **诊断、垂直拆解与整波规划**。按[整波规划](references/decomposition-deliverables.md#社区开工与整波规划)与[垂直拆解与 99+1 风险检查](references/decomposition-deliverables.md#分支推进门禁三问防-991)从各活路线/存量开放目标 `T` 倒推、从已证输入正推。**在写第一张卡或第一道 Lean stub 前**，先完成纯纸面盲探、小规模反测与近期防过时查新，再过非作者**两刀否决门**（第一刀核纸证、签名与无协同试拼；第二刀核假拆陷阱、“赚来的否定”与非空见证），按[整批试拼五问](references/research-ruler.md#把变化变成候选)检查首题速解、关键题卡住或被否、整批完成时的预计净变化，在原表记录结论与改动。
3. **来源解析**：DOI 走两步（OpenAlex 检索 → Crossref `works/<DOI>`），逐行保留已解析公开 URL；仅靠未解析引用的题撤出（细则见 [复核指南 §2](references/difficulty-and-review-guide.md#2-文献检索与题录核验)）。
4. **逐题规格与目标卡**：按 [产出规范](references/decomposition-deliverables.md) 写 A 完整证明路线（`conditional` 显式写开放前提）与 B 目标卡，非作者复核两轨归类、分支推进与逻辑衔接。
5. **全量试算**：按 [复核指南 §4.1](references/difficulty-and-review-guide.md#41-试算反例扫雷与有效性检查) 覆盖全部题号（结构题写替代检查），修掉反例或一步平凡题，记录失败捷径。
6. **锁版 Lean 批检**。每题一个 `sorry` stub，前一行写 `-- @@ <题号>`。按[本机 Lean 配置](references/lean-local-setup.md)运行 `lean_elab.py --batch`，要求退出码为 0，每题恰有一条占位警告且无其他警告。把原文件和带 `LEAN_STUB_OK` 的完整日志附入同一份审阅页的 `gates.lean.evidence`。核对顶层 `→`/`↔` 优先级、**UTF-8 ≤ 8,000 字节**及完整 `statement` 与任务记录逐字节一致。
7. **四源语义查重**：按 [复核指南 §3.2](references/difficulty-and-review-guide.md#32-逐题语义查重与复用) 覆盖社区全状态（含跨台）、锁版 Mathlib/本地成果、文献与批内候选。`desk_api.py tasks --status all` 退出 0 且日志含 `complete=True` 才送 `collision_check.py`，并逐关键词 `desk_api.py search` 实读题面；429/缺页/待核阻断相关候选。
8. **双语文本**：按 [题面与文本规则](references/statement-and-text-rules.md) 写四字段，运行 `check_texts.py` 至 0 硬问题并完成人工语义复核。
   - **8a. 起评分**：跑 `python scripts/score_tasks.py --tasks prepared.json --format report`（另存 `json`/`md`），A/B 分表统计，Q0 或箭头警报必须先修；仅在定稿过审后生成 API payload（细则见 [评分说明](references/task-scoring-rubric.md)）。
9. **交付审阅页**。按 [产出规范 §交付报告](references/decomposition-deliverables.md#步骤) 成文，先列母题交卷链接或待发题号、未解决义务和各路线如何回到同一个解，再列整波覆盖、可开工项、A/B 评分、非作者结论与接续判据。已有覆盖本批授权不重复索要。
10. **路线创建/更新**：新路线用 `desk_api.py route <body.json>`，确保新 `id` 未出现在 `/api/v1/routes` 也未被任何题引用；覆盖旧路线须用户同意，完成后回读核对。
11. **按实际请求逐组预演**。按[发布前签核](references/difficulty-and-review-guide.md#43-发布)把审阅页绑定到实际请求，先离线检查 `preview`。批准范围内先填[续查清单](references/approved-queue.md)，再用 `desk_api.py post <body.json>` 预演。保存原回执，异步只续查原作业，详见[回执判读](references/local-desk-notes.md)。
12. **按依赖顺序提交**：核对 [发布前逐题签核](references/difficulty-and-review-guide.md#43-发布) 全部必需门 PASS 后，前置题优先执行 `desk_api.py post <body.json> --commit`，轮询至每条 job 终态 `verdict=accepted`；被拒读 `result.diagnostic` 修正并重核受影响前置门。
13. **逐字段回读与巡检登记**：用 `publish_tasks.py read <题号> --expect <最终请求.json>` 核对对应站点，其他部署用 `desk_api.py task <题号>` 保留完整读回并逐项比对，按 [复核指南 §4.4](references/difficulty-and-review-guide.md#44-回读校验) 核对 `points_base`、`role`、`module`、`file`、`route_id`、`program`、`source`、`depends_on`、双语四字段及 `statement_sha256` 至 **0 差异**；保存接续表，并按[跨组定位](references/desk-watch-and-loop.md#跨组定位回接计划)登记快照、路线与回接计划。
14. **发布后纠错**：一般字段用 `desk_api.py patch`；冻结题面有错则发新题号更正版，再 `desk_api.py close <旧题号> <原因>`（注明缺陷与替代题号），保留旧记录。
15. **社区自主选题与三线并行**：上架后仅交付冻结题卡、路线与依赖，不派题不代领。按 [定时巡检与自动闭环](references/desk-watch-and-loop.md) 协同社区回流（不重做社区在研同题）、内部按需新机制小测与持续外部发现三线，受 `max_waves_per_run`、授权与 4 种停止边界约束。
16. **交卷后独立核验**：按 [复核指南 §4.6](references/difficulty-and-review-guide.md#46-用户交卷后的独立核验) 对照真实版本、范围与锁定工具链，区分通过、部分有效、待补证、被覆盖或无效。
17. **主攻回接与下一题**。按[只读回接](references/community-reintegration.md)逐项核验实代。用[研究尺子](references/research-ruler.md)对照预计收益和实代净变化，指出保留、撤下或新提的候选及原因。输入不兼容时优先查共同见证。回[全局复盘](references/decomposition-deliverables.md#全局复盘与续投判断)决定制卡、内测、换机制、复用或停枝。母题结案须原量词下全部义务与组合证明独立终审。

## 出问题时

| 现象 | 处理 |
|---|---|
| 503 或 429 | GET 尊重 Retry-After 并有限退避。写入不自动重发，先核原作业、回执和题号。确需另发时至少间隔 5 分钟并遵守更长的服务端等待时间 |
| 权限核对或指定 PATCH 失败 | 保留只读入口，核实站点、目标和权限。禁止换用他人题目或凭据 |
| 题面不能 elaborate 或超 8,000 字节 | 修到类型检查通过且 ≤ 8,000 UTF-8 字节，或撤下该题 |
| job 被拒 | 读 `result.diagnostic` 修题面并重跑受影响门禁；原样重发不会通过 |
| 查到撞车 | 已有同题直接复用或等其验收，不改名重发；需新题则另选有实质推进的缺口 |
| 发布后发现题面错 | 走第 14 步：新题号更正 + 关闭旧题 |
| 接口字段/行为存疑 | 查 [接口契约](references/desk-api-contract.md) 与 [正式站补充记录](references/local-desk-notes.md) |

## 参考文件（各规则的唯一权威出处）

- **核心科研闭环**：[研究尺子与选题](references/research-ruler.md)｜[执行与协调](references/execution-and-coordination.md)｜[拆题产出规范](references/decomposition-deliverables.md)（双轨、三问、整波规划、派工前比较、全局复盘、持续外部发现）｜[拆题与复核指南](references/difficulty-and-review-guide.md)（四档难度、文献、四源查重、试算、签核、回读、交卷核验）｜[题面与文本规则](references/statement-and-text-rules.md)（Lean 语法/字节/优先级、双语卡、三类标注）｜[评分说明](references/task-scoring-rubric.md)｜[定时巡检与自动闭环](references/desk-watch-and-loop.md)｜[社区与外部成果回接（只读模式）](references/community-reintegration.md)
- **接口、环境与安全**：[研究台接口契约](references/desk-api-contract.md)｜[动态研究台](references/dynamic-desks.md)｜[离线续查清单](references/approved-queue.md)｜[本机 Lean 配置](references/lean-local-setup.md)｜[令牌与保密](references/auth-and-secrets.md)｜[首次运行清单](references/first-run-setup.md)
- **按需加载的宿主与本机适配**：[DOT 适配](references/dot-execution.md)｜[Gemini 适配](references/gemini-execution.md)｜[MOLS 本机检查](references/mols-execution.md)｜[正式站补充记录](references/local-desk-notes.md)
- **黄金样板与示例**：[双轨黄金样板](references/exemplars/two-track-wave-exemplar.md)｜[50 题评分样例](references/exemplars/goldbach_algebraic_rings_50_tasks_scoring_example.md)｜[五流 A/B 离线示例](examples/sample-batch.json)（历史题面，只演示评分与导出，禁止重发）

## 来历

2026-12-11 并入便携包 `goldbach-desk-publish`；2026-12-12 并入离线五档起评分与 50 题校准样例；2026-12-14 集成 `scripts/watch_desks.py` 定时巡检与跨宿主执行契约；2026-12-15 合并 `goldbach-publish-tasks` 与 `goldbach-community-reintegration` 为统一闭环 Skill `goldbach-research-loop`，归档 3 份过期旧单轨样板与 round-19 历史名录，新增现代双轨黄金样板并完成跨文档去重与正面实操重构，同日增补存量开放目标垂直拆解、“赚来的否定”红线与写 stub 前两刀非作者否决门（全量备份位于 `D:\AIForMath\backups\skill-merge-goldbach-research-loop-20261215`、`skill-slim-pre-20261215`、`skill-legacy-exemplars-20261215` 与 `skill-vertical-dissection-pre-20261215`）。
