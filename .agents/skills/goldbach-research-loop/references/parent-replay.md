# 从总定理反向拆题，逐项试代入

把最后一步先写成 Lean 定理。缺证明的地方用命名参数。开题时就可以检查“如果这些前提都对，结论是否真的成立”。每次有新证据，再让同一份代码尝试撤掉相应的参数。此功能在本地运行，默认关闭。

## 先看一条真正的调用链

[圆法计划](../examples/arc-route.json)固定 `B = 98` 和 `c = 1/144`。用 [EffectiveArcEndpointBridge](https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/7c28f91e9fd23359f8bbc30804926fdcdaae5e42/lean/Conjectures/Goldbach/EffectiveArcEndpointBridge.lean) 把三个前提转成正权重和，再用 [strongGoldbach_iff_primeMass](https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/7c28f91e9fd23359f8bbc30804926fdcdaae5e42/research/strong-goldbach.lean) 得到强哥德巴赫。这里选 98 是为了测试有限段边界，并未断言解析估计从 100 起成立。

| 参数 | 精确范围 | 试代入 |
|---|---|---|
| `hf` | 每个偶数 4 ≤ n ≤ 98 的素数对数加权和为正 | [有限覆盖证明](https://www.goldbach.tech/api/v1/tasks/L-goldbach-finite-witness-translate-through-98)给出素数对，再用 `LogCorrelationIff`。成功后移除此参数 |
| `ha` | 每个偶数 n > 98，主弧实部 ≥ n/144 | [MajorFixed144](https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/7c28f91e9fd23359f8bbc30804926fdcdaae5e42/lean/Conjectures/Goldbach/MajorFixed144.lean#L5555-L5557) 仅给出某个足够大的起点 N。要给出有效起点并衔接有限段，或补足中间区间 |
| `hi` | 同一弧划分、同一权重及范围，次弧实部 ≥ −n/288 | 保留为参数 |

只接入 `hf` 时，Lean 检查的是 `Major98 → Minor98 → StrongGoldbach`。两项剩余参数不代表还剩三分之二的工作。另一个[有限目标](../examples/finite-route.json)可用同一份证明完全关闭。将有限目标上界单独改为 100，原推导在 `n < 100` 处失败。失败只说明这一份代入不够。

## 离线运行

使用可信的 [goldbach-proofs 检出](https://github.com/CGandGameEngineLearner/goldbach-proofs/tree/7c28f91e9fd23359f8bbc30804926fdcdaae5e42) 和建好 Mathlib 的 Lean 工程。样例使用 Lean 4.36.0 与 Mathlib `fc4f59e577feb1a4956671bc04ac18aaaf8cd842`。从 CLI 仓根目录执行，以下假定两个仓库同级。若 lean 不在 PATH，另设 `GOLDBACH_LEAN` 为匹配版本的可执行文件绝对路径。

```powershell
$env:GOLDBACH_LEAN_REPO = (Resolve-Path ../goldbach-proofs/lean).Path
$s = '.agents/skills/goldbach-research-loop'
python -B "$s/scripts/watch_desks.py" --config "$s/examples/finite-watch.json" --replay
python -B "$s/scripts/watch_desks.py" --config "$s/examples/arc-watch.json" --replay
```

`--replay` 不访问研究台或写巡检文件。优先读配置同目录的 `watch-state.json`，没有该台记录时用 `baseline_snapshot`。样例用一条精简的[历史记录](../examples/arc-tasks.json)，与实时状态隔离。使用样例时保持该目录没有巡检状态。JSON 输出中的 `order` 从所需前提到总定理，`bindings` 给出绑定声明、题面哈希和观测到的证据版本，`remaining` 与 `blocked` 给出未消除项及理由。

| 状态 | 含义 |
|---|---|
| `conditional` | 生成的证明通过，仍有显式参数 |
| `closed_local` | 生成的证明通过，计划没有外加参数。若目标本身带假设，结论仍然带有这些假设 |
| `failed` | 证明、调用或公理检查失败。看 `diagnostic` 和 `attempted`，本轮不记已用输入 |

前两种均返回 0，要求母题闭合的下游必须检查 JSON 的 `status` **并复核原题**。配置错误、Lean 报错、300 秒超时或没有唯一的公理回执均返回非零。对单条路线，`elapsed_s` 包含读本地证明、加载依赖、编译和检查的时间，`checked_utc` 为结束时刻。另记输入首次可用时间及最终独立审计时间，勿把本地耗时当作完整证明周期。

## 接到自己的任务

1. 在巡检用的私有工作目录创建计划，参考 `arc-route.json`。一个 `desk` 可有多个不同名的 `route`。每条路线只设一个 `root`。同一前提用同一节点名，不同路线不混算。节点名使用简单的 Lean 英文标识符。固定母题的原文和定义。若配置了 `parent_target`，根 `goal` 的 UTF-8 原文必须和被监控题面完全一致。
2. 从根往回列出 `needs`。每个节点的 `goal` 是能在公共环境下独立成立的命题表达式。内部节点的 `proof` 是把所列参数代入真实声明的 Lean 项。没有 `proof` 的叶子保留为参数。已有的固定本地引理可以写入 `proof`。先用缺少成果的快照检查整条推导，避免在 `setup` 或 `imports` 中引入已经完成的母题或绕过待检输入。
3. 需要跟踪的叶子另写 `task`。用 `id`、`statement_sha256`、`path`、`declaration` 指定题号、题面、相对路径和全名，`proof` 必须引用这个声明。若证据已由人核对，可钉住 `sha256`。开题时未知就省略这个字段，等待已有台账中相同题面与证据的非作者 `verified` 或 `reintegrated` 记录，运行时重核原复核文件。已标 `not_applicable` 的输入不接。只有题面匹配、状态为 `proved`、`resolved_sha256` 与可信本地文件匹配的证明才能加入。脚本不下载证明，不代替独立核验。
4. 在[巡检配置](../examples/arc-watch.json)对应的 desk 增加 `parent_replays`，每项含计划的 `path` 和原始字节 `sha256`。改计划要重新核对并更新该哈希。可用 `(Get-FileHash -Algorithm SHA256 .\route.json).Hash.ToLowerInvariant()`。仅 Lean 源文件在计算哈希前把 CRLF 归一成 LF。检查实际适用范围、常数和定义后，用 `--replay` 检验。
5. 按原有授权在正常巡检或 `--reintegrate review.json` 后追加 `--with-replay`。现有工作台首次启用计划时，已有成果也会进入原有待复核流程。常规巡检输出报告、历史及状态。本地复核随原操作更新台账并在标准输出附带结果。Lean 失败时仍需查看已保存的巡检或复核结果，避免重复操作。缺少授权时只做离线回放。此功能不设定时任务、不向平台写入、不自动计功或结案。

同一计划与上次成功结果相比，`discharged` 是消掉的项，`reopened` 是重新出现的项。首轮或换版没有可比基线。重放失败保留比较基线，下次巡检会重试。

仅在例行巡检中，有任务绑定的计划会检查计划内容、生成源码、任务版本和阻塞原因。与上次成功运行相同时，返回 `unchanged` 和上次检查时间，跳过 Lean，不提供新结论或公理回执。这个比较不覆盖工具链和预编译依赖。更换环境、独立验收或需要新回执时，用 `--replay` 强制检查。显式本地复核也总是运行 Lean。

## 信任边界和复测

计划、`setup`、Lean 文件、工具链和导入的模块都是可执行的本地代码。仅运行已审查的材料。哈希只能检查版本。脚本为 Lean 子进程筛选环境变量，仍无操作系统级隔离。简单单文件的 `sources` 及任务源码从 `GOLDBACH_LEAN_REPO` 的父目录读取，去掉独立的 `import` 行后按顺序拼接。用计划的 `imports` 提供所有依赖。复杂多模块项目用自己已构建且核过版本的模块，不要把带有模块指令、宏或特殊导入的文件当简单源码拼接。

脚本逐步检查证明项是否引用了各自的参数和指定的任务声明。引用只能说明这次构造用到了该名字，不能证明某前提不可替代或路线最优。最终对组装声明做 [Lean 公理检查](https://lean-lang.org/doc/reference/latest/ValidatingProofs/)，仅接受 `propext`、`Classical.choice`、`Quot.sound` 的子集。核对定义语义、独立重建、平台裁决仍按[社区回接](community-reintegration.md)执行。

```powershell
$env:GOLDBACH_TEST_REPLAY = '1'
python -B -m unittest discover -s "$s/scripts" -p test_parent_replay.py -v
```

未设此变量时默认运行离线单元测试。开启后另跑有限段成功、上界失配、圆法有输入和无输入四种真实 Lean 检查。
