# 愿成板（WishBoard）· 一句话到可制造 PCB 的闭环电路 Agent

> **许愿即出板**（工程名 `lceda-sim-agent`）：输入一句话电路需求 → AI 自由设计任意模拟电路 → 在嘉立创EDA 专业版真实建图 → ngspice 仿真迭代到达标 → 技术报告 → 用户确认可用即存为模板 → 回写复验 → 自动配封装 / 布局 / 板框 / 布线 / DRC → 打包制造包（Gerber / BOM / 贴片坐标 / 网表 / 原理图 / 报告）。
> 给嘉立创EDA 专业版工程（`.eprj3`）做“仿真验证 → 自动调参 → 回写复验 → 改版回归”的 AI Agent：
> 工程师只说要什么指标，Agent 负责跑通仿真、找出不达标器件、优化到标准值、写回工程并给出前后对比报告。

**参赛话题：`#嘉立创EDA AI生态热身赛`** ｜ 赛道：**AI Agent 赛道** ｜ 周期：2026-12-25 ~ 2027-02-12

> 当前状态：**W6 完成（2026-12-25）+ Agent 封装（2026-12-26）+ PCB 出板（2026-12-28）+ Web Agent（2026-12-28）+ 通用 PCB（2026-12-28）** —— W1 桥接/3 个 `.eprj3` 案例；W2 网表→IR→模型→ngspice；W3 仿真+指标+约束门禁；W4 优化（C2 → 75k/357/169k）+ 容差蒙特卡洛（C3）；W5 回写+复验（偏差 0）+ 门禁回滚（校验和一致）+ YAML 流程；W6 一键复现（19/19）+ 多模型矩阵（DeepSeek 2 模型 6/6）+ 架构/流程图；**Agent 层**：`AGENTS.md` + `mcp_server.py`（16 工具）+ WorkBuddy 插件；**PCB**：C1 原理图 → 30×20 mm 板 → 自动布线 → DRC 0 违规 → Gerber/BOM/坐标/板图；**Web Agent**：输入需求 → AI 提炼指标 → 仿真/优化循环 → 技术报告（图表/原理图/BOM/注意事项）→ 用户确认 → 回写复验 → PCB → 制造包（深色科技风界面 `web/start.bat`）；**通用 PCB**：任意 `.eprj3` → 自动配封装（无封装器件自动匹配立创器件）→ 自动布局 → 自动板框 → 自动布线 → DRC → Gerber（`pcb-project` / `pcb_project` / Web 卡片）。**AI 自由设计（默认）**：Web Agent 已去掉模板选型，任意模拟电路需求 → LLM 自由设计（无拓扑白名单，可内联 SPICE 模型）→ 立创EDA 建图 → ngspice 仿真迭代到达标 → 技术报告 → 用户确认可用即自动存为模板缓存（`designs_cache/`）→ PCB；下次同类需求从缓存复用（~0.4 s，不调 LLM）或基于模板改写；勾选「忽略模板缓存」/`--design force` 可随时从零重新设计。
> **下单前 DFM 自检（v0.9.2）**：出板后自动做 18 项确定性检查（Gerber 层完整性、BOM 逐行料号、贴片坐标与 BOM 位号一致、网表、板框尺寸、最小线宽、过孔孔径/环宽、铜皮到板边距离、贴片角度、GND 铺铜、安装孔、丝印说明等），结果写入 `fab/dfm_report.{json,md}`、技术报告第 9 节与 Web「下单前自检」卡片；布局阶段自动把去耦/旁路电容移到对应 IC 电源脚旁、连接器移到最近板边、在空闲板角加 NPTH 安装孔（DRC 失败回滚），并支持复用已验证布局（`cases/<case>/layout.json` 锁定坐标）；布线失败按 `spread × {1, 1.35}` + 无规则兜底重试并保留 DRC 最优；设计层硬约束含封装/料号/器件数/面积预算与电容耐压降额提醒；`scripts/regression.py` 对 6 条需求语料跑制造包回归统计，`scripts/model_compare.py` 可做多模型同题对比（配置见 `config.models.example.json`）。
> 进度与周报见 [`docs/PROGRESS.md`](docs/PROGRESS.md)，可制造性提升路线图 [`docs/IMPROVEMENTS.md`](docs/IMPROVEMENTS.md)（分步调研见 [`docs/RESEARCH_STEPS.md`](docs/RESEARCH_STEPS.md)），**交接材料（新 AI 必读）见 [`docs/handover/README.md`](docs/handover/README.md)**（赛题说明 / 总架构框图 / 模块架构框图 / 协作记忆 / 开发指南），目标验收表见 [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)，复现说明 [`docs/REPRODUCE.md`](docs/REPRODUCE.md)，多模型矩阵 [`docs/MODEL_MATRIX.md`](docs/MODEL_MATRIX.md)，架构 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)，完整任务书 [`docs/TASK.md`](docs/TASK.md)，AI 使用契约 [`AGENTS.md`](AGENTS.md)。

## 它解决什么问题

嘉立创EDA 专业版已开放 `lceda-pro` 命令行与 `.eprj3` 工程文件入口，AI 可以脚本化地建工程、画原理图、同步 PCB、自动布线、DRC、导出 Gerber/BOM/坐标。但 **CLI 没有 SPICE 仿真接口**（仿真需在 GUI 里装 NGspice 插件、手工设激励与测量），于是：

- 改一个反馈电阻 / 电容，指标（增益、带宽、`f0`、`Q`、失调、削顶）变没变，只能手工重跑；
- 换器件 / 改版后没有自动回归，指标退化靠人记得去查；
- 1% 容差下多少比例能达标、最敏感的是哪个器件，通常没有数据；
- 优化后的值写回 `.eprj3`、再确认 ERC/DRC 与仿真都没坏，仍是手工步骤。

`lceda-sim-agent` 把这几个断点接成一条可复现的闭环：

```
打开 .eprj3 → 导出网表/器件 → 补全并校验 SPICE 模型 → AC/TRAN 仿真 + 约束门禁
→ 不达标：自动扫参/优化（E96 标准值）→ 经 lceda-pro 回写器件值
→ ERC/DRC + 仿真复验 → 前后对比报告 + 可回滚快照
```

## 架构与流程

![架构总览](docs/architecture.png)

![C2 闭环流程](docs/flow.png)

## 目标验收表（摘要，详细证据见 [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)）

| 编号 | 验收项 | 状态 | 关键证据 |
|---|---|---|---|
| A1 | CLI 桥接（open/save/网表/BOM/ERC；DRC 未纳入本版） | 部分通过 | W1：3 个案例工程；ERC 1 条预期警告（`IN` 单引脚） |
| A2 | 网表解析与模型映射 | **通过** | 3 案例 `circuit_ir.json` / `mapping.json`；未映射显式告警 |
| A3 | 仿真与指标 | **通过** | C1 增益 3.981（偏差 0.47%）、带宽 2.69 MHz、输出 7.963 V、失调 −3.49 mV、削顶 0 |
| A4 | 优化（E96） | **通过** | C2 → R5=75k/R7=357/R6=169k：f0 +0.46%、Q −0.15%、增益 −0.24%，3/3 约束 |
| A5 | 容差 MC | **通过** | C3 基线 86.67%（52/60），最敏感 `C2`；±2% C0G 复验 100% |
| A6 | 回写与复验 | **通过** | 回写后重新导网表+仿真：最大偏差 0.00e+00，3/3 约束 |
| A7 | 门禁与回滚 | **通过** | 改坏 R5 → `gain_20k`=0.100 → 自动回滚，`checksum_match=true` |
| A8 | 三案例可复现 | **通过** | `scripts/reproduce.py --tests` → **19/19** |
| A9 | 多模型兼容 | 进行中 | DeepSeek `deepseek-flash` / `deepseek-v4-pro` / WorkBuddy 宿主 3 行 9/9 通过；**1/3 家厂商**，待补 2 家 key |
| A10 | 交付完整 | 进行中 | README/验收表/架构图/流程图/复现说明/矩阵已完成；演示视频与提交待 W7 |

## 三个测试案例（`.eprj3` 真实工程）

| 案例 | 电路 | 验证目标 | 状态 |
|---|---|---|---|
| **C1** `c1_ne5532_amp` | NE5532 两级同相放大（每级 2×，总 4×），±12 V，47 Ω 输出隔离 + 10 kΩ 负载 | 增益 4.0 V/V ±5%、带宽 ≥200 kHz、失调 ≤50 mV、无削顶 | 原理图已建，ERC 1 条预期警告（单引脚 `IN` 网络） |
| **C2** `c2_bpf_20k` | NE5532 二阶 MFB 带通（R5=80k、R7=390、R6=160k、C1=C2=1 nF） | `f0` 20 kHz ±1%、`Q` 10 ±5%、增益 ≈1，输出 E96 标准值 | 原理图已建，ERC 1 条预期警告（`IN`） |
| **C3** `c3_sk_lpf_1k` | NE5532 Sallen-Key 二阶低通（R=15.8k、C=10 nF，单位增益） | 自然频率 `f0` 1 kHz ±5%（Q=0.5，-3 dB ≈ 648 Hz）；1% 容差蒙特卡洛达标率 ≥90% | 原理图已建，ERC 1 条预期警告（`IN`） |

每个案例目录（`cases/<id>/`）包含：

- `case.json`：器件清单（位号 / 立创编号 / 坐标 / 单元）、网络表（引脚 → 网络）、验证目标；
- `netlist.net`：由 `lceda-pro` 导出的 Protel 2.0 网表（真实运行产物）；
- `bom.csv`：由 `lceda-pro` 导出的 BOM；
- `build.json`：建工程全过程原始返回（放置、连线、NC、ERC 计数、耗时）；
- `circuit_ir.json`：网表解析后的电路 IR（器件、位号、参数值、引脚→网络）；
- `mapping.json`：器件 → SPICE 模型映射结果（含未映射告警与说明）；
- `sim_ac.cir` / `sim_tran.cir`：生成的 ngspice 网表（AC 扫频 / TRAN 瞬态）；
- `spec.json`：验证目标（测量项 + 约束表达式，可选 `ac_cmd` 覆盖扫频命令）；
- `metrics.json`：最近一次 `sim` 的结果（指标、约束判定、运行信息）；
- `opt_spec.json` / `opt.json`：C2 的优化配置与结果（E96 值、连续最优、轨迹、约束判定）；
- `mc_spec.json` / `mc.json` / `mc.md`：C3 的容差蒙特卡洛配置与结果（达标率、统计、最敏感器件）；`mc_spec_improved.json` / `mc_improved.*` 为根因改进后的复验；
- `verify.json` / `netlist_verified.net`：C2 回写后重新导出网表并复验的结果（与优化预测偏差、约束判定）；
- `reports/`：流程生成的 Markdown 报告（基线 → 优化预测 → 复验对比表）；
- `project/`：**基线**工程镜像（`.eprj3` 及 `sch/`、`pcb/`、`panel/`），可直接用嘉立创EDA 专业版打开；回写后的工程在 LCEDA 项目目录，基线可用 `build --rebuild <case>` 重建。

## 快速开始

**环境要求**（Windows 10/11）：

- 嘉立创EDA 专业版桌面客户端（内置 `lceda-pro` CLI，本机实测 **JLCEDA Pro 4.1.140**）；
- Python 3.10+（W1–W2 仅标准库；W3 起需要 `numpy`；W4 优化器优先用 `scipy` 的 Nelder-Mead，没有 scipy 时自动退回模式搜索）：`pip install numpy scipy`；
- ngspice（W3 仿真需要）：把路径写入环境变量 `NGSPICE`，或在本目录建 `config.local.json`：
  `{"ngspice": "C:/path/to/ngspice.exe"}`（该文件已 git 忽略）。

```bash
cd lceda-sim-agent
export PYTHONPATH=src            # PowerShell: $env:PYTHONPATH="src"

# 1) 检查 CLI 与桥接
python -m lceda_sim_agent doctor

# 2) 搜索立创商城器件（返回编号/封装/描述）
python -m lceda_sim_agent search "NE5532DR" "0603 10k"

# 3) 从 case.json 重建一个案例工程（headless，不弹窗）
python -m lceda_sim_agent build c1_ne5532_amp
python -m lceda_sim_agent build c2_bpf_20k
python -m lceda_sim_agent build c3_sk_lpf_1k

# 4) 打开已有案例工程做体检（ERC + 导出网表）
python -m lceda_sim_agent inspect c1_ne5532_amp

# 5) W2：网表 → 电路 IR → 模型映射 → ngspice 网表
python -m lceda_sim_agent ir c1_ne5532_amp          # cases/<id>/circuit_ir.json
python -m lceda_sim_agent map c1_ne5532_amp         # cases/<id>/mapping.json
python -m lceda_sim_agent spice c1_ne5532_amp --all # sim_ac.cir + sim_tran.cir

# 6) W3：跑 ngspice + 指标 + 约束门禁（写 cases/<id>/metrics.json 与 runs/sim/<id>_<ts>/）
python -m lceda_sim_agent sim c1_ne5532_amp
python -m lceda_sim_agent sim c2_bpf_20k
python -m lceda_sim_agent sim c3_sk_lpf_1k

# 7) W4：优化（C2，E96 标准值）与容差蒙特卡洛（C3）
python -m lceda_sim_agent optimize c2_bpf_20k        # cases/c2_bpf_20k/opt.json
python -m lceda_sim_agent montecarlo c3_sk_lpf_1k    # cases/c3_sk_lpf_1k/mc.json + mc.md
python -m lceda_sim_agent montecarlo c3_sk_lpf_1k --spec cases/c3_sk_lpf_1k/mc_spec_improved.json --no-save

# 8) W5：YAML 流程（快照 → 仿真 → 优化 → 审批 → 回写 → 复验 → 报告）
python -m lceda_sim_agent flow list
python -m lceda_sim_agent flow run c2_optimize_apply --dry-run
python -m lceda_sim_agent flow run c2_optimize_apply        # 停在 apply（等待审批）
python -m lceda_sim_agent flow resume <run_id>              # 批准后继续：回写 → 复验 → 报告
python -m lceda_sim_agent flow run c2_corrupt_rollback      # 故意改坏 → 门禁拦截 → 自动回滚
python -m lceda_sim_agent flow status <run_id>

# 9) W6：一键复现 + 多模型兼容矩阵
python scripts/reproduce.py --tests          # 19 步：ir/map/spice/sim/optimize/montecarlo + tests（约 70 秒）
python scripts/model_matrix.py               # 已配置 API key 的厂商/模型 × 3 任务（见 docs/MODEL_MATRIX.md）

# 10) 测试（W1–W6）
python tests/test_w1.py
python tests/test_w2.py
python tests/test_w3.py
python tests/test_w4.py
python tests/test_w5.py
python tests/test_w6.py
```

说明：

- `lceda-pro` 不在默认位置时，用环境变量 `LCEDA_CLI` 指向 `lceda-pro.exe`；
- 新建工程默认落在嘉立创EDA 项目目录（`~/Documents/LCEDA-Pro/projects/<案例名>/`），`build` 结束会把工程目录镜像到 `cases/<id>/project/`；
- 同名工程已存在时，`build --rebuild <case>` 会打开工程、清空当前图页（网络标签/导线/器件）后按 `case.json` 重建；
- 所有编辑器操作都走 `lceda-pro invoke`（`open / invoke / session close --destroy`），**不直接读写磁盘上的 `.eprj3`**；会话结束即关闭，不残留进程。

## 目录结构

```
lceda-sim-agent/
├── README.md                 # 本文件
├── AGENTS.md                 # 给 AI 的使用契约（工具、配方、铁律、限制）
├── mcp_server.py             # MCP stdio 服务（15 个工具，包一层 CLI）
├── LICENSE                   # MIT
├── docs/
│   ├── TASK.md               # 参赛任务书（立项基线 v1.0）
│   ├── ACCEPTANCE.md         # 目标验收表 A1–A10
│   ├── PROGRESS.md           # 周报与进度记录
│   ├── ARCHITECTURE.md       # 架构图/流程图（mermaid + PNG）
│   ├── REPRODUCE.md          # 复现说明（命令 + 预期）
│   ├── MODEL_MATRIX.md       # 多模型兼容矩阵
│   ├── architecture.png      # 架构总览图
│   └── flow.png              # C2 闭环流程图
├── scripts/
│   ├── reproduce.py          # 一键复现（管线 + 对比已提交产物 + 可选 tests）
│   ├── model_matrix.py       # 多模型矩阵 harness（OpenAI 兼容 API + function calling）
│   ├── smoke_mcp.py          # MCP 服务冒烟测试（initialize / tools/list / 工具调用）
│   └── draw_diagrams.py      # 生成 docs/architecture.png、docs/flow.png
├── compat/
│   ├── providers.json        # 厂商/模型清单（key 从环境变量读取）
│   ├── tasks.json            # 3 个矩阵任务与判定规则
│   └── results/              # matrix_<ts>.json + latest.json
├── models/
│   ├── opamp.lib             # 行为级运放（NE5532/TL072/OP07：单极点+压摆+摆幅+失调）
│   └── discrete.lib          # 通用二极管/三极管模型
├── src/lceda_sim_agent/
│   ├── lceda.py              # lceda-pro CLI 桥接（open/invoke/close/ERC/网表/BOM）
│   ├── netlist.py            # Protel 2.0 网表解析 → 电路 IR；阻容值解析
│   ├── models.py             # 器件 → SPICE 模型映射（LCSC/MPN/封装），未映射显式告警
│   ├── spice.py              # 电路 IR → ngspice 网表（AC/TRAN，多单元运放处理，wrdata 控制块）
│   ├── runner.py             # ngspice 批处理运行（隐藏窗口）、wrdata CSV 解析
│   ├── measure.py            # 指标函数（增益/dB/带宽/f0/Q/失调/峰峰值/削顶…）
│   ├── engine.py             # 评估封装：按位号覆盖参数值 → 临时目录跑 ngspice → 指标
│   ├── optimize.py           # 优化器：Nelder-Mead/模式搜索 + E96 网格搜索；opt.json
│   ├── mc.py                 # 容差蒙特卡洛 + 单因素敏感度；mc.json / mc.md
│   ├── simrun.py             # 跑一个案例的仿真（基线 netlist 或给定 netlist 文本）
│   ├── apply.py              # 快照/回滚（sha256 校验）、经 API 回写器件 Value、导出网表
│   ├── pcb.py                # 原理图→PCB：板框/同步/布局/自动布线/DRC/Gerber/BOM/坐标/板图 打包
│   ├── reqspec.py            # 需求 → 模板/参数 → spec.json / opt_spec.json（LLM + 规则回退）
│   ├── agentflow.py          # 需求→仿真→优化→报告→审批→回写→复验→PCB→终版报告 编排
│   ├── charts.py             # 深色图表：Bode / 瞬态 / 前后对比 / 优化轨迹
│   ├── report.py             # 技术报告 Markdown + md_to_html
│   ├── designflow.py         # AI 自由设计：LLM 设计 → 料号解析 → 快速仿真迭代 → LCEDA 建图 → 真实网表复验
│   ├── template_cache.py     # 模板缓存：用户确认的设计 → 模板（需求/关键词/数字/设计 JSON）→ 相似匹配/复用/改写种子
│   ├── flow.py               # YAML 流程引擎：模板/审批/门禁/回滚/事件日志
│   ├── util.py               # 小工具（JSON 写出、时间戳）
│   ├── cli.py                # 命令行：doctor/search/build/inspect/ir/map/spice/sim/optimize/montecarlo/pcb/agent/flow
│   └── js/                   # 注入编辑器执行的 JS 片段
│       ├── pcb_prep.js           # 打开 PCB 页、画板框（边框层）、导入原理图变更
│       ├── pcb_place.js          # 按布局坐标摆放器件
│       ├── pcb_route.js          # 极速自动布线 + DRC（check + 明细）
│       ├── pcb_export.js         # 导出 Gerber/BOM/坐标/3D/板图截图
│       ├── sch_footprint.js      # 自动配封装：无封装器件按位号/值/封装匹配立创器件并替换（保留位号+校验网表）
│       ├── pcb_auto.js           # 任意工程：同步 → 自动布局 → 扩散 → 自动板框
│       ├── export_sch_png.js     # 导出原理图 PNG（报告用）
│       ├── create_project.js     # 新建 .eprj3 工程并打开原理图页
│       ├── activate_schematic.js # 打开已有工程时激活原理图页
│       ├── place_components.js   # 按立创编号放置器件（支持多单元，如 NE5532 两个 unit）
│       ├── wire_nets.js          # 引脚画短线 + 网络标签（同名相连）
│       ├── nc_pins.js            # 未用引脚打 NC
│       ├── clear_schematic.js    # 清空图页（重建用）
│       ├── check_erc.js          # 原理图 ERC
│       ├── export_netlist.js     # 导出 Protel2 网表
│       ├── export_bom.js         # 导出 BOM CSV
│       ├── probe_search.js       # 器件库搜索（含冷启动重试）
│       └── delete_project.js     # 删除工程（备用）
├── flows/                    # YAML 流程：c1_pcb_fab / c2_optimize_apply / c2_corrupt_rollback / c2_verify_only
├── cases/                    # 三个案例：case.json + 网表/BOM/IR/映射/SPICE + spec/metrics/opt/mc + verify/报告 + 工程镜像
├── tests/test_w1.py          # W1 冒烟测试（案例产物、网络引脚、ERC、单元映射、CLI）
├── tests/test_w2.py          # W2 测试（网表解析、模型映射、ngspice 网表生成、未映射告警）
├── tests/test_w3.py          # W3 测试（指标函数合成用例、三案例真实仿真、约束判定）
├── tests/test_w4.py          # W4 测试（E96 工具、参数覆盖、C2 优化结果、C3 蒙特卡洛结果、实时小样本 MC）
├── tests/test_w5.py          # W5 测试（复验产物、回写网表、报告、流程状态/回滚校验和、实时审批流程）
├── tests/test_w6.py          # W6 测试（复现脚本、矩阵结果、文档/图、compat 配置）
├── web/                      # Web Agent：server.py + index.html + app.js + style.css + start.bat
├── tests/test_agent.py       # Agent 层测试（AGENTS.md、MCP 协议/工具、插件包一致性）
├── tests/test_pcb.py         # PCB 测试（板布局、pcb.json、Gerber/BOM/坐标/zip、工程镜像、实时出板）
├── tests/test_agent_flow.py  # 需求→报告→审批链路测试（解析/spec/图表/Web API/实时规则模式）
└── runs/                     # 运行产物（git 忽略）
```

## W1 验证结果（2026-12-25，真实运行）

| 项 | 结果 |
|---|---|
| `lceda-pro` 版本 | `JLCEDA Pro 4.1.140.8cc86230`（`E:/LCEDA-Pro/lceda-pro.exe`） |
| 桥接（headless） | `open → invoke → session close --destroy` 全通，单次建工程约 25–33 秒，退出无残留会话 |
| C1 建工程 | 放置 10 个图元（NE5532 双单元 + 5×10k + 47Ω + 2×100nF），24 根短线+网络标签，网表 9 个网络（`IN/A1/O1/A2/O2/OUT/VCC/VEE/GND`），ERC 1 条预期警告（`IN` 单引脚网络） |
| C2 建工程 | 放置 9 个图元（NE5532 双单元 + 80k/390/160k + 2×1nF + 2×100nF），19 根短线+标签，未用单元 3 个引脚打 NC，网表 7 个网络（`IN/A/INV/OUT/VCC/VEE/GND`），ERC 1 条预期警告 |
| C3 建工程 | 放置 8 个图元（NE5532 双单元 + 2×15.8k + 2×10nF + 2×100nF），17 根短线+标签，未用单元 3 个引脚打 NC，网表 7 个网络（`IN/N1/N2/OUT/VCC/VEE/GND`），ERC 1 条预期警告 |
| 工程镜像 | 3 个工程目录（各约 300 KB）已镜像到 `cases/<id>/project/`，可被嘉立创EDA 专业版直接打开 |

> 为什么 ERC 有 1 条 `SHOWDANDLING` 警告：`IN` 是外部输入网络，原理图上只有 1 个引脚（运放同相端 / 输入电阻），属于单引脚网络的正常提示；后续在仿真 spec 中由激励源驱动。

## W2 验证结果（2026-12-25，真实运行）

| 项 | 结果 |
|---|---|
| 网表解析 | 3 个案例的 `netlist.net` 全部解析为 `circuit_ir.json`：C1 9 器件 / 9 网络、C2 8 器件 / 7 网络、C3 7 器件 / 7 网络；阻容值解析正确（10kΩ→10000、100nF→1e-7、15.8kΩ→15800、10nF→1e-8） |
| 模型映射 | 全部器件映射成功（`unmapped: []`）：C1 = NE5532 双运放×1 + R×6 + C×2；C2 = NE5532×1 + R×3 + C×4；C3 = NE5532×1 + R×2 + C×4；C2/C3 的未用单元 B 记为 `skipped` 并在网表注释中说明 |
| 未映射告警 | 构造未知器件 → `unmapped` 列表含该位号，`generate()` 抛 `SpiceError`，不会静默跳过（`tests/test_w2.py` 覆盖） |
| ngspice 网表 | 生成 `sim_ac.cir`（`.ac dec 100 10 10Meg`）与 `sim_tran.cir`（`.tran 1u 3m`，`SIN(0 1 1k)`）；C1 双单元展开为 `XU1A`/`XU1B` 两个实例并共享 VCC/VEE |
| ngspice 冒烟（AC） | C1：`\|V(OUT)\|` = 3.981 @1 kHz、3.979 @100 kHz、3.775 @1 MHz（与手算 4.0× 及前期设计一致）；C2：0.879 @20 kHz（峰在 20 kHz 附近，对应待优化基线）；C3：0.990 @100 Hz、0.504 @1 kHz（Q=0.5）、0.010 @10 kHz |
| 测试 | `tests/test_w2.py` 12 项全过；`tests/test_w1.py` 7 项全过 |

> 说明：C3 为单位增益等元件 Sallen-Key，Q=0.5，`-3 dB` 在 0.6436·f0 ≈ 648 Hz（不是 f0 本身），已在 `case.json` 的 targets 中写明。

## W3 验证结果（2026-12-25，真实运行）

`sim <case>` = ngspice 批处理（`-b -o ngspice.log`，隐藏窗口）+ `wrdata` CSV + 指标函数 + 约束门禁。

| 案例 | 指标（实测） | 约束判定 |
|---|---|---|
| **C1** `c1_ne5532_amp` | `gain_1k` = 3.981（12.00 dB）、`bw3db` = 2.69 MHz、`vout_pp` = 7.963 V、`vout_offset` = −3.49 mV、`vout_clip` = 0 | **5/5 通过**（增益 3.8–4.2、带宽 ≥200 kHz、输出 7.6–8.4 V、失调 ≤50 mV、无削顶） |
| **C2** `c2_bpf_20k`（基线） | `f0` = 19793.2 Hz、`q` = 9.437、`peak_gain` = 0.902、`gain_20k` = 0.884、`gain_2k` = 0.00985、`gain_200k` = 0.00964 | **0/3 通过**（f0 < 19.8 kHz、q < 9.5、gain_20k < 0.98）→ W4 优化目标 |
| **C3** `c3_sk_lpf_1k` | `fc_3db` = 648.4 Hz、`gain_100` = 0.990、`gain_1k` = 0.504、`gain_10k` = 0.0100 | **2/2 通过**（fc 615–680 Hz、通带 0.95–1.05） |

> C2 用 `ac_cmd = "ac dec 2000 1000 200000"` 精细扫频（默认 100 点/十倍频在 Q≈10 的窄带通上会把 `f0`/`Q` 量化到扫频栅格，初测得到 19952.6 Hz / 10.85 的栅格伪值）；C1/C3 用默认扫频。

- 每次运行在 `runs/sim/<case>_<ts>/` 留证：`netlist.cir`、`ngspice.log`、`ac.csv`、`tran.csv`、`metrics.json`；基线结果同步到 `cases/<id>/metrics.json`。
- 指标函数单元测试：用合成低通/正弦验证 `gain_at`、`db_at`、`fc_3db`、`pp`、`mean`、`clip_frac` 的数值正确性。
- 测试：`tests/test_w3.py` 7 项全过；`test_w1.py` 7 项、`test_w2.py` 12 项全过。

## W4 验证结果（2026-12-25，真实运行）

**C2 优化**（`optimize c2_bpf_20k`：Nelder-Mead 连续寻优 → E96 吸附 + E96 网格坐标细化；目标 `|f0−20k|/20k + |Q−10|/10 + |gain_20k−1|`）：

| 项 | 基线 | 优化后（E96 值） |
|---|---|---|
| R5 / R7 / R6 | 80 kΩ / 390 Ω / 160 kΩ | **75 kΩ / 357 Ω / 169 kΩ** |
| `f0` | 19793.2 Hz（−1.03%） | **20091.7 Hz（+0.46%）** |
| `Q` | 9.437（−5.6%） | **9.985（−0.15%）** |
| `gain_20k` | 0.884（−11.6%） | **0.9976（−0.24%）** |
| `peak_gain` / `bw3db` | 0.902 / 2097 Hz | **1.0009 / 2012 Hz** |
| 目标函数 / 约束 | 0.183 / 0/3 | **0.00848 / 3/3 通过** |

连续最优为 R5=75328.5、R7=360.604、R6=169736（目标 0.00381）；最终采用 E96 标准值，目标 0.00848，评估 225 次（约 41 s）。`opt.json` 记录 `best_params`、`continuous_best`、`spec_constraints`、轨迹。

**C3 容差蒙特卡洛**（`montecarlo c3_sk_lpf_1k`：R ±1%、C ±5%，60 样本，种子 7，均匀分布）：

| 项 | 结果 |
|---|---|
| 基线达标率 | **86.67%（52/60）**，未达 90% 目标；8 个失败样本 `fc_3db` 681–689 Hz（偏高） |
| `fc_3db` 统计 | 均值 647.9 Hz、σ 23.3 Hz、p05 617.3、p95 686.0、min 612.5、max 689.2 |
| 最敏感器件（`fc_3db`） | **`C2`（−1.21）**、`R2`（−0.50）、`R1`（−0.50）→ 根因是 ±5% 电容，尤其 C2 |
| 根因改进复验 | 把 C1/C2 换成 **±2% C0G**（`mc_spec_improved.json`）→ 同 60 样本 **达标率 100%（60/60）** |

- 产物：`cases/c3_sk_lpf_1k/mc.json`、`mc.md`（基线）、`mc_improved.json`、`mc_improved.md`（复验）；`runs/mc/<case>_<ts>/` 留原始结果。
- 测试：`tests/test_w4.py` 7 项全过；`test_w1.py` 7 项、`test_w2.py` 12 项、`test_w3.py` 7 项全过。

## W5 验证结果（2026-12-25，真实运行）

**流程 `c2_optimize_apply`**（`flow run` 停在 `apply` 等审批 → `flow resume` 继续）：

| 步骤 | 动作 | 结果 |
|---|---|---|
| snap | 快照工程目录（sha256 清单） | ok，0.07 s |
| base | 基线仿真（`cases/c2/netlist.net`） | ok，0.68 s（f0 19793.2、Q 9.437、gain_20k 0.884，0/3） |
| opt | 优化（Nelder-Mead + E96） | ok，41.4 s（R5=75k / R7=357 / R6=169k） |
| apply | **审批点** → 经 `lceda-pro` API 写回 `Value` 并保存 | 停在 `waiting_approval`；`resume` 后 ok，13.1 s（R5 80kΩ→75kΩ、R7 390Ω→357Ω、R6 160kΩ→169kΩ） |
| verify | 重新打开工程 → 导出网表 → 重新仿真 → 与优化预测对比 | ok，9.1 s：**最大偏差 0.00e+00**（容差 0.01），约束 **3/3 通过** |
| report | 生成对比报告 | `cases/c2_bpf_20k/reports/c2_optimize_apply_*.md` |

**回写后工程实际指标**（由回写后的网表 `cases/c2_bpf_20k/netlist_verified.net` 复验）：`f0` = 20091.7 Hz、`Q` = 9.985、`gain_20k` = 0.9976、`peak_gain` = 1.0009、`bw3db` = 2012 Hz —— 与优化预测逐项一致。

**流程 `c2_corrupt_rollback`**（故意把 R5 改成 750 kΩ）：

| 步骤 | 结果 |
|---|---|
| snap | 快照（当时工程为 75k/357/169k） |
| apply | R5 → 750kΩ，13.3 s |
| verify | 门禁 `passed` 失败：`gain_20k` = 0.100（< 0.98） |
| rollback | **自动回滚到快照，`checksum_match: true`**；工程文件恢复为 75kΩ/357Ω/169kΩ，流程状态 `blocked` |

**流程 `c2_verify_only`**：验证审批与续跑 —— 首次运行停在 `verify`（`waiting_approval`），`flow resume` 后 `verify` ok、状态 `ok`。

- 产物：`cases/c2_bpf_20k/verify.json`、`netlist_verified.net`、`reports/*.md`；运行记录 `runs/flows/<run_id>/`（`state.json`、`events.jsonl`、`steps/*.json`、`report.md`）；快照 `runs/snapshots/`。
- 测试：`tests/test_w5.py` 9 项全过（含实时审批流程）；`test_w1`–`test_w4` 全过。

## W6 验证结果（2026-12-25，真实运行）

**一键复现（A8）**：`python scripts/reproduce.py --tests` → **19/19 步通过**（约 72 秒）

| 分组 | 步骤 | 结果 |
|---|---|---|
| 三案例管线 | 每案例 `ir` / `map` / `spice` / `sim` | 3×4 步全部 PASS；`sim` 与已提交 `metrics.json` 的 `max_dev_vs_committed = 0.00e+00`，`passed` 标记一致（C1 true / C2 false / C3 true） |
| 优化 | `optimize c2_bpf_20k --no-save --json` | `best_params = {R5: 75000, R7: 357, R6: 169000}`、`objective = 0.008484`（与 `opt.json` 一致） |
| 容差 | `montecarlo c3_sk_lpf_1k --no-save --json` | `yield_pct = 86.67`（与 `mc.json` 一致） |
| 测试 | `test_w1`–`test_w5` | 7 + 12 + 7 + 7 + 9 项全部 OK |

汇总：`runs/reproduce/<ts>/summary.json`（本次 `20261225_215445`）。

**多模型兼容矩阵（A9，部分完成）**：`python scripts/model_matrix.py`

| 厂商 | 模型 / 宿主 | c1_sim | c2_opt | c3_mc | 证据 |
|---|---|---|---|---|---|
| DeepSeek | `deepseek-flash`（API） | PASS | PASS | PASS | `compat/results/matrix_20261225_215426.json` |
| DeepSeek | `deepseek-v4-pro`（API） | PASS | PASS | PASS | 同上 |
| DeepSeek（WorkBuddy 宿主） | `deepseek-v4.1-flash-sg` | PASS | PASS | PASS | 本仓库 W1–W5 由该宿主会话驱动完成（`git log`） |
| 阿里云通义千问 / 智谱 GLM / Kimi / OpenAI | — | — | — | — | 未设置对应 API key（harness 已就绪，见 `docs/MODEL_MATRIX.md`） |

**汇总**：已实测 1 家厂商（DeepSeek：2 个 API 模型 + 宿主，6/6 API 任务通过）；距 A9 目标（≥3 家）还差 2 家，补上 `DASHSCOPE_API_KEY` 等即可一条命令复测。

**文档与图**：`docs/ARCHITECTURE.md` + `docs/architecture.png` + `docs/flow.png`（`scripts/draw_diagrams.py` 生成）；`docs/REPRODUCE.md`；`docs/MODEL_MATRIX.md`。

## 需求 → 技术报告 → PCB：Web Agent（2026-12-28）

**一句话**：输入一句需求 → AI 提炼技术指标 → 基线仿真 → 不达标自动优化（E96）→ 生成技术报告（指标表、Bode/瞬态/前后对比/优化轨迹图、原理图、BOM、实物注意事项）→ 你确认 → 回写原理图 → 重导网表复验 → PCB 布局/自动布线/DRC → Gerber/BOM/坐标/板图。

**启动**：

```bash
cd lceda-sim-agent
web\start.bat                                  # 或: E:\python\python.exe web\server.py --open
# 浏览器打开 http://127.0.0.1:8765
```

界面（深色科技风，零外部 CDN/框架）：顶部「01 描述需求 + 示例 + 忽略模板缓存勾选」→「H 生成历史」（每次生成一条折叠记录：展开后左侧执行流程 + 审批卡片 + 关键指标，右侧技术报告与下载；默认展开最新一版，旧版自动折叠保留；点击标题展开/折叠；↑较新/↓较旧按钮与「第 k / n 版」指示切换版本（不使用滚轮切换，滚轮只滚动页面）；全部历史版本保留在 DOM 中可随时回溯）→「P 任意工程出 PCB」。

**命令行等价**：

```bash
python -m lceda_sim_agent agent run "<需求>"        # 全自由设计 → 报告（waiting_approval）
python -m lceda_sim_agent agent run "<需求>" --design force   # 忽略模板缓存，从零重新设计
python -m lceda_sim_agent agent resume <run_id>     # 确认可用：存为模板 → 复验 → PCB → 终版报告
python -m lceda_sim_agent agent status <run_id>     # 查状态 / 事件
python -m lceda_sim_agent agent list
```

`--design auto|force|off`（默认 `auto`：模板缓存优先——相同目标直接复用缓存案例、相似需求基于模板改写，否则自由设计；`force` 忽略缓存从零设计；`off` 旧的内置模板模式，仅兼容旧脚本/测试）；`--no-llm` 规则解析（仅 `off` 模式）；`--case c1_ne5532_amp` 旧模板（仅 `off` 模式）；`--auto-approve` 跳过审批（等同于用户说“可用”，会保存模板）；`--reject` 拒绝（不保存）。Web 已去掉模板下拉框，改为「忽略模板缓存，重新自由设计」勾选框。

**模块**：

| 模块 | 作用 |
|---|---|
| `reqspec.py` | 需求 → 电路模板（C1 放大 / C2 带通 / C3 低通）+ 参数；LLM 走 OpenAI 兼容接口（DeepSeek/Qwen/GLM/Kimi/OpenAI，key 从环境变量，默认 `deepseek-flash`，失败自动退回规则解析）；渲染 `spec.json` / `opt_spec.json` |
| `template_cache.py` | **模板缓存**：`designs_cache/<tpl_id>.json` 保存用户确认过的设计（原始需求、关键词、数字目标、完整设计 JSON、spec、case）；`match()` 按 Dice 相似度（中文二元组 + 英文词 + 数字）找最相近模板；`same_targets()` 数字完全一致 → `reuse()` 直接跑缓存案例（不调 LLM、不重建）；数字不同 → `seed_design()` 交给 LLM 改写；`save_from_state()` 在用户确认时落盘（同案例 upsert 不重复） |
| `designflow.py` | **AI 自由设计阶段**：LLM 自由设计（parts/nets/sources/measures/constraints，无拓扑白名单，自定义器件可内联 `.subckt`）→ 立创料号解析（`probe_search.js`）→ 合成网表快速 ngspice 迭代 → 通过后 `build` 真实 LCEDA 原理图 + 真实网表复验；产出普通案例目录 `cases/auto_<slug>/`（case.json/spec.json/netlist.net/bom.csv/project） |
| `agentflow.py` | 编排：design（可选）→ spec → sim_base → optimize → sim_opt → report → [审批] → apply → verify → pcb → final_report；状态/事件在 `runs/agent/<run_id>/`；中断可从断点恢复；无 board 的案例（含自由设计案例）PCB 步骤自动改用 `pcb_from_project`（自动布局/板框/布线/DRC/Gerber） |
| `charts.py` | 深色图表：Bode（增益+相位）、瞬态、前后对比（相对目标误差）、优化轨迹 |
| `report.py` | 技术报告 Markdown + 小型 `md_to_html` |
| `js/export_sch_png.js` | 经 lceda-pro 导出原理图 PNG |
| `web/server.py` | 标准库 HTTP：`/api/bootstrap`、`/api/run`、`/api/run/<id>`、`/api/approve`、`/api/asset/<id>/...`、`/api/file` |
| `web/index.html` + `app.js` + `style.css` | 深色科技风单页 |

**实测（2026-12-28）**：

- **C1（放大）**：“用 NE5532 做两级同相放大…4 倍 / 200kHz / 失调 50mV” → LLM 提炼 5 项指标 → 基线 5/5 通过 → 报告（Bode、瞬态、对比、原理图、BOM、注意事项）→ 确认 → 复验 → PCB DRC 0 违规 → 制造包 zip。
- **C2（带通）**：“二阶带通 20kHz、Q=10、增益 1.0” → 基线 0/3 → 优化 R5/R7/R6 80k/390/160k → **75k/357/169k**（32.7 s，225 次评估）→ 优化后 3/3 → 报告（+优化轨迹、前后对比、优化后 Bode）→ 确认 → 回写 → 复验偏差 **0.00e+00** → PCB（该案例未定义板框，跳过）。
- **Web API 全流程**：`POST /api/run` → `waiting_approval`（report_html + downloads）→ `POST /api/approve` → `done`。
- **测试**：`tests/test_agent_flow.py` 13 项（规则解析、spec 渲染、md/html、图表、Web API、规则模式实时运行）。

**限制**：模板库目前只有 3 个预置电路；需求不匹配模板时 `--design auto` 会自动转「AI 自由设计」（见下节），`--design off` 时才报 `NoTemplateError`；左侧下拉框可手动强制选模板（仍从文本提取该模板参数）；C1 未加连接器。

## AI 自由设计：任意模拟电路需求 → 报告 → PCB（2026-12-28）

**一句话**：输入一句自然语言（不属于 3 个模板也行）→ LLM 自由设计电路（器件 + 网络 + 电源 + 指标 + 约束，无拓扑白名单）→ 自动解析立创料号 → 合成网表快速 ngspice 仿真 → 不达标把指标/错误反馈给 LLM 改（值/拓扑/模型）→ 达标后用立创EDA 真实建图（放器件 + 连线 + NC + ERC + 导出网表/BOM）并在真实网表上复验 → 直接接既有循环：技术报告 → 用户确认 → 复验 → PCB（自动布局/板框/布线/DRC/Gerber）→ 终版报告。

**流程**：

| 阶段 | 做什么 | 关键实现 |
|---|---|---|
| design | LLM 输出 `{parts, nets, sources, analyses, measures, constraints, cautions}`；R/C/L 按值+封装搜立创料号（`probe_search.js`），NE5532/TL072/OP07 用已知料号，任意其它器件由 LLM 给 `search` 词 + 内联 SPICE `.subckt`（`spec.device_models`，`models.map_ir`→`spice` 支持 `subckt` X 实例）；`spec.sources` / `ac_cmd` / `tran_cmd` 可选 | `designflow.py`、`models.py`、`spice.py`、`simrun.py` |
| 快速验证 | 由 parts+nets 合成 Protel 网表 → `run_sim_case(netlist_text=...)` 跑 ngspice（约 1–2 s/轮），未通过把实测指标/失败约束/错误反馈给 LLM 迭代（默认 `max_iter=4`） | `designflow.synthetic_netlist` |
| 真实建图 | 达标后 `build_case_project`：`create_project`/`clear_schematic` → `place_components`（双运放自动展开 unit 1/2）→ `wire_nets` → `nc_pins` → `save` → ERC → 导出 `netlist.net`/`bom.csv` → 镜像 `cases/<id>/project`；再在真实网表上复验一次，不通过继续反馈迭代 | `designflow.build_case_project` |
| 交接 | 写入普通案例 `cases/auto_<slug>/`，后续 `spec`（跳过模板渲染）→ `sim_base` → `report` → 审批 → `apply/verify` → `pcb` → `final_report` 全部复用原流程；`pcb` 对无 board 的案例自动走 `pcb_from_project`（DRC 失败自动加大 `spread` 重试一次） | `agentflow.run_agent(design=...)` |

**实测（2026-12-28）**：

- 需求「用 NE5532 设计反相一阶有源低通：通带 100Hz 增益 2、−3dB 截止 1kHz、±12V、0.5V/1kHz 不削顶、失调 <50mV」：
  - 第 1 次跑：第 1 轮 6/7（`gain_10k <= 0.18` 未过）→ 第 2 轮 7/7 → 建图 8 器件/17 连线 → 真实网表复验通过（design 52.1 s）；
  - 最终全链路（`agent run ... --design force --auto-approve`）：design 1 轮 82.9 s → sim_base 5/5 通过（gain_100=1.989、fc_3db=970.3Hz、vout_mean=−2.0mV、clip=0）→ 报告（Bode/瞬态/原理图/BOM/注意事项）→ 确认 → 复验通过 → **PCB DRC 通过**（7 过孔 + 70 导线）→ 制造包 zip；
  - Web `POST /api/run {case: "__design__"}`：design→report→waiting_approval→approve→verify→PCB（36.4×15.1 mm，DRC 通过）→ done，下载含报告/原理图/制造包/PCB 板图。
- 测试：`tests/test_agent_flow.py` 新增 `TestDesignStage`（合成网表/内联 subckt 映射/Web+CLI 接线 + 实时自由设计用例）。

**模板缓存（用户确认 → 自动提炼 → 下次快速复用）**：

- 用户确认报告（Web「可用：存为模板并画 PCB」/ `agent resume` 不带 `--reject`）即视为“可用”：`template_cache.save_from_state()` 把本次设计提炼成模板存入 `designs_cache/<tpl_id>.json`（原始需求、关键词、数字目标、完整设计 JSON、spec、案例 id）；拒绝则不保存；
- 下次输入需求：`match()` 按相似度（阈值 0.55）找缓存模板——
  - 相似且**数字目标完全一致** → `reuse()` 直接跑缓存案例：实测 design 步 **0.25–0.4 s、不调 LLM、不重建**，之后照常 sim_base/report/审批/PCB；
  - 相似但**数字不同**（如增益 -4 → -2）→ 把缓存设计作为 seed 交给 LLM 改写（沿用拓扑改参数），实测 1–2 轮迭代 45–65 s 完成并复验、出板，确认后存为新模板；
  - 勾选「忽略模板缓存，重新自由设计」/ `--design force` → 跳过缓存从零设计（实测 35 s 1 轮通过）；新设计案例目录若与已有重名会自动加 `_2` 后缀，不会覆盖缓存引用的案例；
- 缓存是加速器不是枷锁：随时可以改需求重新设计（走改写或强制新设计），也可以直接删 `designs_cache/` 重置。

**实测（2026-12-28，v0.8.0）**：

- 非模板电路「NE5532 单电源 5V 反相放大器，增益 -4，静态 2.5V，不削顶，带宽≥50kHz，输出均值偏差<0.15V」：自由设计 1 轮 34.5 s（9 器件、ERC 1 warning）→ sim_base 通过（gain_1k=3.999、vout_mean=2.509、clip=0）→ 报告 → 确认（自动存 `tpl_ne5532_5v_4_2_5v_5865f4`）→ 复验 → **PCB DRC 通过**（6 过孔 + 68 导线）→ zip；
- 同一需求再次运行：命中缓存（相似度 1.0）→ **design 0.25 s 复用**，全链路 done，PCB DRC 通过；
- 改成增益 -2：命中缓存但数字不同 → 基于模板改写 2 轮 65.4 s → sim_base 通过（gain=2）→ 确认存新模板 `tpl_ne5532_5v_2_2_5v_a95701` → PCB DRC 通过；
- 强制 `--design force`（忽略缓存）：从零自由设计 1 轮 35.5 s 通过（7/7，8 器件）；
- Web `/api/run`：缓存命中需求 design 0.35 s 复用 → approve → done；新需求（反相一阶低通）自由设计 35.4 s → approve → 存模板 → PCB DRC 通过。

**限制**：① 器件模型：R/C/L、NE5532/TL072/OP07 有内置模型，其它器件需 LLM 写内联 `.subckt`（行为级，可能不准，仿真报错会反馈重试）；② 约束由 LLM 生成，可能修正自己写错的约束，最终约束以报告为准需人工核对；③ 不保证 `max_iter` 内收敛：自由设计偶发失败（例如单电源电路把隔直电容并联到电阻两端导致输出饱和——已加“直流工作点/饱和”排查提示，但 LLM 仍可能反复犯错，失败时如实报错并清理新建的失败案例目录）；④ 缓存相似度阈值 0.55 + 数字一致才秒级复用，表述差异很大时会走自由设计；⑤ 首次自由设计 ~35–65 s（LLM + 立创搜索 + 建图），命中缓存 ~0.3 s；⑥ 默认模型改为 `deepseek-chat`（新 key 下 `deepseek-flash` 是长推理模型，设计提示词会把 6k token 全花在 reasoning 上导致空回复）；API key 可放 `config.local.json` 的 `llm` 段（优先）或环境变量。

## 任意工程自动出板（2026-12-28）

**一句话**：给任意嘉立创EDA 工程（`.eprj3`）→ **自动配封装**（原理图里没有封装的符号器件自动匹配立创器件并替换）→ 自动同步到 PCB → **自动布局** → **自动决定板框尺寸** → 自动布线 → DRC → Gerber/BOM/坐标/板图/制造包 zip。不需要 `case.json`，不需要手写坐标，也不需要器件预先绑定封装。

**入口**：
- CLI：`python -m lceda_sim_agent pcb-project <路径/工程目录/工程名>`（`--width-mm/--height-mm` 强制板框、`--spread` 扩散系数默认 1.35、`--no-layout` 保留现有布局、`--margin-mm` 边距、`--no-auto-footprint` 关闭自动配封装、`--default-package` 无封装线索时 R/C/L/LED 的默认封装（默认 0603）、`--footprint-map R7=C25804,U9=C7426` 给配不上的位号手动指定立创编号）
- MCP：`pcb_project(project=..., width_mm=..., height_mm=..., spread=..., auto_footprint=true)`
- Web：左下「任意工程出 PCB」卡片（默认勾选「自动配封装」），或 `POST /api/pcb {project, auto_footprint}` → `GET /api/pcb/<job_id>`

**流程**（约 45 秒，全在 LCEDA 里完成）：

| 阶段 | 做什么 | 关键 API |
|---|---|---|
| footprint | **自动配封装**：只处理没有绑定封装的器件（已有封装一律不动）。优先级：① 器件自带立创编号 → 按编号取器件；② 否则按位号类别（R/C/L/LED/D/Q/U/J…）+ 值 + 封装线索（`Supplier Footprint` 属性或值里的 0603/0805/SOD-123/SOT-23/SOIC-8…）搜索立创器件库 → 过滤：必须有封装、封装焊盘号覆盖符号全部引脚号（2 脚器件要求恰好 2 焊盘）、封装与类别匹配、值匹配（R/C/L/D/Q/U 严格）→ 打分（基础库 +15、厚膜电阻/X7R +5、位号前缀一致 +5）→ 用 `applyDevices` 替换（保留位号、全部图页）→ 校验替换后封装非空、对比替换前后网表该器件每个引脚的网络一致。改原理图前整个工程备份到 `<out_dir>/project_backup`；匹配不到的列进 `footprint.unresolved`，不瞎猜 | `sch_PrimitiveComponent.getAll/getState_Footprint/getState_OtherProperty` + `lib_Device.search/getByLcscIds` + `lib_Footprint.getGeometry` + `sys_DeviceStandardization.applyDevices` |
| sync | 把原理图器件/封装/网络同步到 PCB | `pcb_Document.importChanges(undefined, true)` |
| layout | LCEDA 自动布局（作业模型）→ 按 `spread` 以质心为中心扩散，留出布线/焊接间距 | `startAutoLayout` + `getAutoJobStatus` + `pcb_PrimitiveComponent.modify` |
| outline | 取所有器件包围盒 → 板框 = 包围盒 + 边距（默认 1.5 mm），最小 20×15 mm，按 0.1 mm 取整；旧板框替换 | `pcb_Primitive.getPrimitivesBBox` + `pcb_MathPolygon.createPolygon` + `pcb_PrimitivePolyline.create` |
| route | 清空旧走线 → 极速自动布线 → DRC（布尔 + 明细） | `clearRouting` + `startAutoRouting` + `pcb_Drc.check/checkDetailed` |
| export | Gerber zip / BOM xlsx / 贴片坐标 csv / 板图 png / 可选 STEP → `runs/pcb/<name>_<ts>/` + 制造包 zip + `pcb.json` | `pcb_ManufactureData.*` |

**实测（真实运行）**：
- C2 副本（8 器件、空 PCB）：自动布局 3.6 s → 板框 **20×18.7 mm** → 布线 3.9 s（10 过孔 + 70 导线）→ **DRC 0 违规** → Gerber/BOM/坐标/板图/zip；
- C1 副本（9 器件）：自动布局 2.9 s → 板框 **20×20.7 mm** → 布线 3.9 s（10 过孔 + 85 导线）→ **DRC 0 违规**；
- Web `POST /api/pcb`（C1 副本）：9 器件 → 20×20.1 mm → 8 过孔 + 82 导线 → DRC 0 → 返回 png/zip 链接；
- 自动配封装实测（C2 副本注入无封装符号电阻 R99，值 10k）：配成 **R0603 / C844727（10kΩ ±1% 厚膜）**，`net_ok=true`（引脚 1→AAA、2→BBB 替换前后一致）→ 9 器件 → 板框 **20×16.5 mm** → 布线 5.0 s（13 过孔 + 68 导线）→ **DRC 0** → 制造包 zip；另有 100nF→C0603/100nF X7R、LED→LED0603-RD 红色 0603 的匹配验证（dry-run）。

**失败即停**：只要还有配不上的器件（`unresolved` 或替换失败 `failed`），出板会在配封装阶段直接停止（`footprint_blocked=true`，**不改 PCB、不出 Gerber**），并在 `error` 和 `footprint.unresolved` 里逐个列出位号、类别、值、引脚号、原因与建议；用户补值/封装后重跑，或传 `footprint_map`（`{"R7": "C25804"}` / CLI `--footprint-map R7=C25804` / Web「手动指定料号」）指定料号即可继续。

**限制**：自动配封装只处理“没有绑定封装”的器件，不替换已有封装；值/封装/焊盘数对不上时不猜（列入 `unresolved`）；默认 R/C/L/LED 用 0603，其它类别（二极管 SOD-123、三极管 SOT-23、≤8 脚 IC SOIC-8、排针 2.54）为经验默认；关键词搜索通常命中扩展库器件（基础库在结果里会优先，但不是每次都有）；多单元器件按位号整体替换；自动配封装会改原理图（先备份到 `<out_dir>/project_backup`）；自动布局偏紧凑（`spread` 调大可加间距）；丝印位号可能压焊盘；无铺铜、无安装孔、无机械/电流约束；多页原理图、电源/差分/高速等复杂板仍需人工复核；会修改该工程的 PCB（建议先复制工程或备份）。

## PCB 出板（2026-12-28）

**命令**：`python -m lceda_sim_agent pcb c1_ne5532_amp`（或流程 `flow run c1_pcb_fab`：快照 → 仿真门禁 → PCB → 报告，失败自动回滚；MCP 工具 `pcb_build`）。

**流程**（全部走 `lceda-pro invoke`，headless 不弹窗，约 30 秒）：

| 阶段 | 做什么 | 实测（C1） |
|---|---|---|
| prep | 打开 PCB 页 → 画板框（边框层）→ `importChanges` 同步原理图 | 9 个器件：U1、R1–R6、C1、C2 |
| place | 按 `case.json` 的 `board.positions_mil` 摆放（板中心为原点，单位 mil） | 9/9 摆放 |
| route | 清空旧布线 → 极速引擎自动布线 → `pcb_Drc.check` + 明细 | **completed，4.9 s，76 根导线 + 8 个过孔，DRC 0 违规** |
| export | Gerber zip、BOM xlsx、贴片坐标 csv、板图 png、可选 3D STEP → 打包 zip | 20.6 KB Gerber；`cases/c1_ne5532_amp/fab/` |

**产物**：`cases/c1_ne5532_amp/fab/`（`gerber/c1_ne5532_amp-Gerber.zip`：GTL/GBL/GTO/GBO/GTS/GBS/GTP/GKO + 钻孔；`BOM.xlsx`；`positions.csv`；`pcb.png`；`pcb.json`；`c1_ne5532_amp_pcb_fab_*.zip` 制造包）；`cases/c1_ne5532_amp/pcb.json`；报告 `cases/c1_ne5532_amp/reports/c1_pcb_fab_*.md`；工程镜像 `cases/c1_ne5532_amp/project/` 含完成后的 `pcb/PCB1.epcb2`。

**板子**：30 × 20 mm，2 层（仅顶层走线 + 底层少量跳线过孔），U1 居中，R1/R2 与 R3/R4 分列输入/输出级两侧，C1/C2 贴近 U1 的 8/4 脚去耦。

**限制**：C1 尚未加输入/输出/电源连接器（J1/J2/J3 不在原理图里）；C2/C3 还没定义 `board` 布局；无铺铜、无丝印整理、仅顶层 SMD。

## Agent 封装：对话驱动（2026-12-26）

**WorkBuddy 插件**（已注册到本地市场 `workbuddy-plugins-local`）：
`C:\Users\yuze\.workbuddy-ai\plugins\marketplaces\workbuddy-plugins-local\lceda-sim-agent\`
展示名「**嘉立创EDA 电路仿真验证 Agent**」；组成：技能 `lceda-sim`（何时用/规则/汇报格式）+ 连接器 `sim`（本地 stdio MCP，14 个工具）+ `server/mcp_server.py`（仓库 `mcp_server.py` 的副本）。

**MCP 工具（15 个）**：`sim_guide`、`list_cases`、`case_info`、`sim_run`、`sim_optimize`、`sim_montecarlo`、`sim_flow_list`、`sim_flow_run`、`sim_flow_status`、`sim_flow_resume`、`lceda_doctor`、`lceda_search`、`lceda_build`、`lceda_inspect`、`pcb_build`。

**交互约定**：先 `sim_guide` 读手册 → 按需调用工具 → 遇到 `waiting_approval` 先把“将回写哪些位号、原值→新值、复验判据”告诉用户，同意后 `sim_flow_resume`；门禁失败如实报告；默认 `save=false` 不覆盖基线产物。

| 用户说 | 调用 | 结果 |
|---|---|---|
| “C1 增益/带宽/失调达标吗？” | `sim_run(case="c1_ne5532_amp")` | 5/5 通过：增益 3.981、带宽 2.69 MHz、失调 −3.49 mV、无削顶 |
| “C2 带通优化到 20 kHz、Q=10、增益 1” | `sim_optimize(case="c2_bpf_20k")` | R5/R7/R6 = 75k/357/169k；f0 +0.46%、Q −0.15%、gain −0.24%；3/3 |
| “写回原理图并复验” | `sim_flow_run(flow="c2_optimize_apply")` → 确认 → `sim_flow_resume(run_id)` | 回写 3 个值、复验偏差 0、报告 `cases/c2_bpf_20k/reports/` |
| “C3 容差良率多少？” | `sim_montecarlo(case="c3_sk_lpf_1k")` | 86.67%（52/60），最敏感 C2；换 ±2% C0G 复验 100% |
| “验证门禁回滚” | `sim_flow_run(flow="c2_corrupt_rollback")` | `status=blocked`、`rollback_ok=true`、校验和一致 |
| “搜 NE5532DR / 重建 C1 工程” | `lceda_search` / `lceda_build(case=..., rebuild=True)` | 料号列表 / 放置 10、连线 24、ERC 1 警告 |

**验证**：`python scripts/smoke_mcp.py` → `SMOKE: PASS`（initialize `lceda-sim-agent 0.2.0`、14 工具、`sim_guide` 3 案例 3 流程 11 配方、`list_cases`、`case_info`、`sim_run c1`、`flow dry-run`）；`tests/test_agent.py` 8 项 OK；插件副本用 WorkBuddy 自带 Python 3.13 实测 initialize / tools/list / `sim_guide` / `list_cases` 正常。

**顺带修复**：回滚原先用 `shutil.rmtree(工程目录)` 再拷贝，在 MCP 子进程环境下会被回收站钩子拦截导致回滚失败并留下损坏工程 → 改为**原地覆盖同步**（逐文件覆盖 + 逐文件删除多余项，不整目录删除）；`_do_rollback` 捕获异常写入 `rollback_error`，流程始终保存状态。

## 已知限制（W6 + Agent + PCB + Web 阶段）

- **需求解析只支持 3 个模板电路**（C1 放大 / C2 带通 / C3 低通），不会自动发明新拓扑；新电路需先加模板与 `case.json`；
- **PCB**：任意 `.eprj3` 工程可用 `pcb-project` / `pcb_project` 自动出板（自动配封装 + 自动布局 + 自动板框 + 布线 + DRC + Gerber）；自动配封装只处理无封装器件、按位号+值+封装匹配立创器件（不匹配不猜），会改原理图（先备份）；自动布局偏紧凑（`spread` 可调）、丝印可能压焊盘、无铺铜/安装孔；案例固定布局板 `pcb_build` 目前仅 C1 已通（C2/C3 未定义 `board`），C1 还没有加输入/输出/电源连接器（J1/J2/J3）；
- **Web Agent 需本机运行**（lceda-pro + ngspice）；LLM 需要环境变量 key（`DEEPSEEK_API_KEY` 等，未设置时自动退回规则解析）；`web/server.py` 只监听 `127.0.0.1`；
- **A9 多模型兼容仅 1/3 家厂商**（DeepSeek）；需要其他厂商 API key 才能补齐矩阵；
- **回写只改器件的 `Value` 字段**（原理图/仿真值），BOM 里的 `Supplier Part`（立创料号）仍是原器件料号；真实下单前需要把料号也换成同阻值的 E96 料号——列为后续改进；
- 案例里的 NE5532 用行为级模型（GBW 10 MHz、SR 9 V/µs、Vos 0.5 mV、Rin 30 kΩ、Rout 30 Ω、摆幅裕量 1.5 V），不等同于厂商 SPICE 模型；
- C3 复验用的 ±2% C0G 为建议规格（库里 C6476431 为 ±2% 1 nF，C3 现用 C17428932 为 ±5% 10 nF，采购时需换 ±2% 10 nF 或按实测容差）；
- `sim_ac.cir` / `sim_tran.cir` 里的 `.include` 是生成时的绝对路径，换机器/换目录后需重新执行 `spice` / `sim` 生成；
- 仓库里的 `cases/<id>/project/` 是基线镜像；回写后的工程在 LCEDA 项目目录（`~/Documents/LCEDA-Pro/projects/`），需要基线时用 `build --rebuild <case>` 重建；
- W3 起依赖 `numpy`；W4 优化器优先用 `scipy`（缺失时退回模式搜索）；W5 流程依赖 `PyYAML`；`scripts/model_matrix.py` 需要厂商 API key（OpenAI 兼容接口）。

## 许可

MIT，见 [`LICENSE`](LICENSE)。第三方依赖（嘉立创EDA 专业版、ngspice）按其自身许可使用，不修改其源码。
