# AGENTS.md — lceda-sim-agent 给 AI 的使用契约

> 你是被用户通过对话驱动的 AI。本文件告诉你这个仓库能做什么、怎么调、必须遵守什么。
> 工具入口：MCP 服务 `mcp_server.py`（16 个工具，见 §3）；没有 MCP 时直接跑 §2 的命令行，输出都是 JSON。
> 完整背景见 `README.md`、`docs/TASK.md`；验收状态见 `docs/ACCEPTANCE.md`。

## 0. 一句话

给嘉立创EDA 专业版（`.eprj3`）工程做 **SPICE 仿真验证 → 约束门禁 → 参数优化（E96）→ 容差蒙特卡洛 → 回写原理图 → 重导网表复验 → 失败回滚**，以及 **原理图 → PCB 同步 → 布局 → 自动布线 → DRC → Gerber/BOM/坐标**（PCB 目前 C1 已通）。

## 1. 三条铁律

1. **改工程前必须得到用户明确同意。** 流程里 `apply` 步骤带 `approve: true`，`sim_flow_run` 会停在 `waiting_approval`。此时先把“将回写哪些位号、从什么值改成什么值、复验判据是什么”告诉用户，用户同意后才 `sim_flow_resume(run_id)`。除非用户明确说“不用问我”。**PCB 操作（`pcb_build` / `c1_pcb_fab`）同样会改工程**：优先走 `c1_pcb_fab` 流程（快照 + 仿真门禁 + DRC 门禁 + 失败回滚）；直接 `pcb_build` 前先告知用户。
2. **门禁失败如实报告，不得绕过、不得把 `blocked` 说成 `ok`。** 门禁失败时说明是哪条约束、实际值 vs 目标值、是否已自动回滚（`rolled_back_to`）。
3. **不臆造数字。** 所有指标、通过与否、文件路径都来自工具返回；工具失败就报错误原文。

## 2. 环境与命令行

```bash
cd "C:/Users/yuze/WorkBuddy AI/2026-12-19-22-33-02/lceda-sim-agent"
export PYTHONPATH=src
"E:/python/python.exe" -m lceda_sim_agent <cmd> ...
```

- Python：`E:/python/python.exe`（numpy / scipy / PyYAML 已装）。
- ngspice：路径在 `config.local.json`（或环境变量 `NGSPICE`）。**纯仿真/优化/容差不需要 lceda-pro。**
- 嘉立创EDA 专业版：`E:/LCEDA-Pro/lceda-pro.exe`（4.1.140），仅 `build / inspect / search / apply / verify / flow` 需要；headless 运行、不弹窗；同一时刻只开一个 session，脚本结束即关。
- 子命令：`doctor`、`search`、`build`、`inspect`、`ir`、`map`、`spice`、`sim`、`optimize`、`montecarlo`、`pcb`、`agent`（`run|status|resume|list`）、`flow`（`list|run|status|resume`）。
- **Web Agent（需求 → 报告 → PCB 全链路）**：`web\start.bat` 或 `python web/server.py --open` → `http://127.0.0.1:8765`。等价 CLI：`python -m lceda_sim_agent agent run "<需求>"`（停在 `waiting_approval`）→ `agent resume <run_id>`（回写 → 复验 → PCB → 终版报告）；`--design auto|force|off`（默认 auto：模板缓存优先——相同目标直接复用缓存案例（~0.4 s 不调 LLM）、相似需求基于模板改写、否则自由设计；force 忽略缓存从零设计；off 旧内置模板模式仅兼容旧脚本/测试）、`--no-llm` 规则解析（仅 off）、`--case` 旧模板（仅 off）、`--auto-approve` 跳过审批并保存模板。Web 已去掉模板下拉框：默认全自由设计，确认报告（“可用”）即自动存为模板缓存 `designs_cache/<tpl_id>.json`，下次同类需求复用/改写；勾选「忽略模板缓存，重新自由设计」= force。AI 自由设计阶段 `designflow.py`：LLM 输出 parts/nets/sources/measures/constraints（可内联 SPICE 子电路）→ 立创料号解析 → 合成网表快速仿真迭代 → 建真实 LCEDA 原理图并复验 → 写入 `cases/auto_<slug>/` 后交原流程；无 board 案例的 PCB 步骤自动走 `pcb_from_project`。产物在 `runs/agent/<run_id>/`（`report.md`、`report.html`、`assets/*.png`、`spec.json`、`opt.json`、`verify.json`、`pcb.json`、`state.json`）。
- 永远不要直接读写 `~/Documents/LCEDA-Pro/projects/**` 或 `.eprj3` 磁盘文件；只走 `lceda-pro` API（`lceda.py` 已封装）。

## 3. MCP 工具（`mcp_server.py`，14 个）

| 工具 | 作用 | 关键参数 | 返回 |
|---|---|---|---|
| `sim_guide` | 对话手册：案例、流程、说法配方、规则 | 无 | 结构化 JSON（先读它） |
| `list_cases` | 列出 3 个案例及状态 | 无 | 每个案例的标题、约束、`metrics.passed`、`opt/mc/verify` 摘要 |
| `case_info` | 读单个案例的完整信息 | `case` | `case.json`、`spec.json`、`metrics`、`opt/mc/verify` 摘要、相关流程 |
| `sim_run` | 跑 AC/TRAN 仿真 + 指标 + 约束门禁 | `case`, `analyses`(如 `"ac"`/`"ac,tran"`), `save`(默认 false=不覆盖基线) | 指标、逐条约束、`passed`、`run_dir` |
| `sim_optimize` | 优化（Nelder-Mead + E96 网格） | `case`, `spec`(默认 `opt_spec.json`), `max_iter`, `save` | `best_params`、`best_metrics`、`objective`、`spec_passed`、`e96`、`dir` |
| `sim_montecarlo` | 容差蒙特卡洛 + 敏感度 | `case`, `spec`, `n`, `seed`, `save` | `yield_pct`、`passed/failed`、`stats`、`most_sensitive`、`report` |
| `sim_flow_list` | 列出流程 | 无 | 流程名、标题、案例、步骤 |
| `sim_flow_run` | 运行流程 | `flow`, `dry_run`, `auto_approve` | 状态、每步结果、`pending`（待审批）、`gate_failures`、`rolled_back_to` |
| `sim_flow_status` | 查流程状态 | `run_id` | 同上 |
| `sim_flow_resume` | 批准待审批步骤并继续 | `run_id`, `auto_approve` | 续跑后的状态与结果 |
| `lceda_doctor` | 检查 lceda-pro 与桥接 | 无 | 版本、`connected`、`versionMatch` |
| `lceda_search` | 搜立创商城器件 | `queries`(列表), `limit` | 每个词的 `lcsc/name/footprint/description` |
| `lceda_build` | 按 `case.json` 新建/重建 `.eprj3` 并导出网表/BOM | `case`, `rebuild` | 放置数、连线数、ERC、网表字符数、BOM 行数 |
| `lceda_inspect` | 打开已有工程做 ERC + 导出网表 | `case` | ERC 计数、网表长度 |
| `pcb_build` | 案例 PCB：开 PCB 页 → 板框 → 导入变更 → 按 `board.positions_mil` 布局 → 自动布线 → DRC → 导出 Gerber/BOM/坐标/板图 → 打包 zip（约 30 s，需要 lceda-pro） | `case`（目前 `c1_ne5532_amp`），`stages`（可选 `prep,place,route,export`），`step`，`force` | `passed`、`drc_passed`、`board`、`files`、`fab_zip` |
| `pcb_project` | **任意 `.eprj3` 工程**自动出板：自动配封装（无封装器件按立创编号/位号+值+封装匹配立创器件并替换，先备份工程）→ 同步原理图 → LCEDA 自动布局 + 扩散 → 按器件包围盒自动定板框 → 自动布线 → DRC → Gerber/BOM/坐标/板图 → zip（约 45–60 s；会改该工程原理图封装与 PCB） | `project`（.eprj3 路径 / 工程目录 / 工程名），`width_mm`，`height_mm`，`spread`（默认 1.35），`auto_footprint`（默认 true），`footprint_map`（如 `{"R7": "C25804"}` 给配不上的位号指定料号），`step` | `passed`、`board`、`drc_passed`、`writeback`、`files`、`fab_zip`、`out_dir`、`footprint`（assigned/kept/unresolved/failed，含 net_ok）、`footprint_blocked`（有配不上的器件时为 true，已停止出板、未改 PCB） |

> `save` 默认 false：`sim_run / sim_optimize / sim_montecarlo` 不会覆盖 `cases/<id>/` 下已提交的基线产物（`metrics.json / opt.json / mc.json`），结果仍在 `runs/**` 和返回值里。用户明确要求“更新基线”时才传 `save=true`。

## 4. 案例与产物

| 案例 | 内容 | 基线仿真 | 闭环结果 |
|---|---|---|---|
| `c1_ne5532_amp` | NE5532 两级同相 4× 放大（±12 V，47 Ω+10 kΩ 输出） | 5/5 通过：增益 3.981、带宽 2.69 MHz、Vpp 7.963 V、失调 −3.49 mV、无削顶 | **PCB 已通**：30×20 mm、9 器件、自动布线 76 导线 + 8 过孔、DRC 0 违规、Gerber/BOM/坐标/板图打包 `cases/c1_ne5532_amp/fab/` |
| `c2_bpf_20k` | NE5532 MFB 二阶带通 20 kHz | 0/3：f0 19793.2 Hz、Q 9.437、gain_20k 0.884 | 优化 R5/R7/R6 = 75k/357/169k → f0 20091.7 Hz、Q 9.985、gain_20k 0.9976；回写后复验偏差 0 |
| `c3_sk_lpf_1k` | NE5532 Sallen-Key 低通 1 kHz | 2/2 通过（fc_3db 648.4 Hz） | 容差 MC 86.67%（52/60，最敏感 C2）；换 ±2% C0G 复验 100% |

产物位置：`cases/<id>/`（`case.json`、`netlist.net`、`circuit_ir.json`、`mapping.json`、`sim_ac.cir`、`spec.json`、`metrics.json`、`opt.json`、`mc.json/mc.md`、`verify.json`、`reports/*.md`）；运行记录在 `runs/{sim,opt,mc,flows,snapshots}/`。

## 5. 说法 → 调用（配方）

| 用户说 | 你做 | 汇报 |
|---|---|---|
| “C1 增益/带宽/失调达标吗？” | `sim_run(case="c1_ne5532_amp")` | 一句结论 + 关键指标 + 5/5 通过 + `metrics.json` 路径 |
| “C2 带通优化到 20 kHz、Q=10、增益 1” | `sim_optimize(case="c2_bpf_20k")` | `best_params`（E96 值）+ 优化前后 f0/Q/gain_20k + 是否 3/3 |
| “把优化结果写回原理图并复验” | `sim_flow_run(flow="c2_optimize_apply")` → 停下时汇报将改值并等确认 → `sim_flow_resume(run_id)` | 改了哪些位号、复验偏差、`passed`、报告路径 |
| “C3 在 1% 电阻/5% 电容下良率多少？” | `sim_montecarlo(case="c3_sk_lpf_1k")` | `yield_pct`、最敏感器件、p05/p95、是否 ≥90% |
| “换 ±2% C0G 电容再验一次” | `sim_montecarlo(case="c3_sk_lpf_1k", spec="cases/c3_sk_lpf_1k/mc_spec_improved.json")` | 新达标率与对比 |
| “故意改坏 R5 验证门禁回滚” | `sim_flow_run(flow="c2_corrupt_rollback")` | 哪条约束失败、实际值、`rolled_back_to`、校验和是否一致 |
| “刚才那次流程怎样了 / 继续” | `sim_flow_status(run_id)` / `sim_flow_resume(run_id)` | 状态、每步摘要、待审批/错误 |
| “这个案例有哪些约束/测量项？” | `case_info(case=...)` | 约束表达式列表 + 当前值 |
| “搜一下 NE5532DR / 0603 10k” | `lceda_search(queries=["NE5532DR"])` | 编号、名称、封装、描述 |
| “重建 C1 工程并导出网表” | `lceda_build(case="c1_ne5532_amp", rebuild=True)` | 放置数、连线数、ERC 计数 |
| “给 C1 画 PCB 并出 Gerber” | `sim_flow_run(flow="c1_pcb_fab")`（推荐，带仿真门禁 + 回滚）或 `pcb_build(case="c1_ne5532_amp")` | 板框尺寸、器件数、布线写回（过孔/导线）、DRC 是否通过、制造包 zip 路径 |
| “只同步 PCB 检查布局布线” | `pcb_build(case="c1_ne5532_amp", stages="prep,place,route")` | DRC 结果与违规明细 |
| “用户只给了一句需求，要完整报告并确认后出板” | Web UI（`web\start.bat`）或 CLI `agent run "<需求>"` → 用户确认 → `agent resume <run_id>` | 报告（指标表/图表/原理图/BOM/注意事项）+ 回写复验 + PCB/制造包 |
| “随便一个模拟电路需求（不是 3 个模板），也要设计→仿真→报告→PCB” | Web 直接输入需求（默认全自由设计）或 CLI `agent run "<需求>"` | 自由设计迭代了几轮/每轮指标、是否复用缓存模板（template_used/相似度）、最终器件清单与约束、报告、PCB DRC 与制造包 |
| “这次设计不错，下次类似的直接用” | 在审批时确认（Web「可用：存为模板并画 PCB」/ `agent resume <run_id>`） | 自动存模板（template_saved），下次同类需求复用 ~0.4 s；改需求数字会基于模板改写；`--design force`/勾选忽略缓存可重新设计 |
| “给任意一个嘉立创EDA 工程出 PCB（不用 case.json）” | `pcb_project(project="C:/path/xxx.eprj3")` 或 Web 卡片 / `pcb-project <path>` | 自动配封装（位号→封装/立创编号、net_ok）、板框尺寸、器件数、自动布局/布线耗时、DRC、制造包路径 |
| “原理图里有没有封装的器件，能自动配封装吗” | `pcb_project(project="...")`（默认自动配封装；不想改原理图传 `auto_footprint=false`） | 已配几个/保留几个/未匹配哪些（原因）、每个的封装与立创编号、替换前后网表是否一致 |
| 自动配封装有几个配不上 / 用户给了某位号的料号 | 看 `footprint.unresolved`（ref/category/value/pins/reason/suggest）原样告诉用户；用户给料号后 `pcb_project(project="...", footprint_map={"R7": "C25804"})` 重跑 | 哪些位号没配上、为什么、需要用户补什么；指定料号后是否配上并出板 |

## 6. 汇报格式

- 先一句结论（达标 / 未达标 / 已回写 / 已回滚）；
- 再列关键数字：指标名 实测值（目标范围）→ 通过/不通过；优化给“前 → 后”；容差给达标率与最敏感器件；
- 最后给产物路径（`cases/<id>/metrics.json`、`opt.json`、`mc.md`、`reports/*.md`、`runs/flows/<run_id>/`）；
- 失败时给原始错误信息与下一步建议，不猜。

## 7. 限制（必须如实告诉用户）

- **PCB**：任意 `.eprj3` 工程可用 `pcb_project`（自动配封装 + 自动布局 + 自动板框 + 布线 + DRC + Gerber，实测 C1/C2 副本与注入无封装 R99 的 C2 副本 DRC 0）；自动配封装只处理无封装器件（已有封装不动）、值/封装/焊盘数不匹配不猜（列 `unresolved`）、默认 R/C/L/LED 0603、关键词搜索多命中扩展库、改原理图前备份到 `<out_dir>/project_backup`；自动布局偏紧凑（`spread` 可调大）、丝印可能压焊盘、无铺铜/安装孔/机械约束、复杂板需人工复核；案例板 `pcb_build` 仅 C1 已通（C2/C3 未定义 `board`），C1 还没加连接器 J1/J2/J3。
- **NE5532 是行为级模型**（GBW 10 MHz、SR 9 V/µs、Vos 0.5 mV、Rin 30 kΩ、Rout 30 Ω），不是 TI 官方 SPICE 模型。
- **器件映射是白名单**：R/C/L、NE5532（LCSC `C7426`）、二极管、三极管；其他器件 `map` 会报 `unmapped`，需先在 `src/lceda_sim_agent/models.py` 加映射。
- **只支持 3 个已建好的案例**；新电路需要先在嘉立创EDA 画原理图（或写 `case.json` 用 `build` 生成），再写 `spec.json` / `opt_spec.json` / `mc_spec.json`，流程 yaml 里 `case:` 是写死的，新案例要复制一份改。Web Agent 的需求解析只在这 3 个模板里选（LLM 提炼参数 + 写方案描述/注意事项，约束表达式由模板确定性渲染），不会发明新拓扑。
- **回写只改器件 `Value`**，不改立创料号（BOM `Supplier Part` 仍是旧料号）；仓库 `cases/<id>/project/` 是基线镜像，回写后的工程在 `~/Documents/LCEDA-Pro/projects/<工程名>/`。
- **分析类型**：AC、TRAN；无 DC 工作点、噪声、温度扫描、FFT、参数扫描网格。优化只改无源器件值，不改拓扑。
- **耗时**：单次仿真约 0.2–1 s；C2 优化约 40 s；MC 60 样本数十秒。长任务告知用户“正在跑”，不要卡住对话。
- **确定性**：MC 由 `seed` 决定；优化受 scipy 版本与初值影响。
- 不要同时跑两个流程改同一个工程；`resume` 依赖 `run_id`。
