# 01 · 赛题要求与项目介绍说明报告

> 项目：**愿成板（WishBoard）** ｜ 工程名 `lceda-sim-agent` ｜ 版本 v0.9.2（2026-12-29）
> 参赛：嘉立创EDA「AI 驱动硬件开发工具生态」热身赛 ｜ 主赛道：**AI Agent 赛道**

---

## 1. 赛题背景与要求（来自活动页）

**活动名称**：嘉立创EDA「AI 驱动硬件开发工具生态」热身赛
**两个赛道**：

| 赛道 | 官方描述 | 本项目对应 |
|---|---|---|
| **AI Agent 赛道**（主报） | 独立 Agent / Agent Skill / Workflow，鼓励多模型验证 | 独立 Agent + 完整 Workflow：自然语言 → 自由设计 → 仿真迭代 → 真实建图 → 审批 → 回写复验 → PCB → 制造包 → 下单前 DFM 自检 |
| 工具生态赛道 | EDA 插件 / CLI / SDK / MCP / CLI 脚本 / 转换器 | 项目同时提供 16 工具 MCP server、CLI、自动配封装 JS 注入脚本、回归脚本（作为加分佐证，不单独报名） |

**选题：许愿式硬件开发**
挑战目标（原文要点）：
1. 一句话构想 → 自动拆解功能指标、器件选型、成本与结构约束；
2. 端到端生成可编辑原理图、PCB、BOM 与全套制造文件；
3. 用户追加或变更需求后，在原工程上精准完成增量改版，保留已锁定的设计约束；
4. 闭环复验电气规则、可制造性与受影响的关键指标。

**本项目逐条对应**：

| 挑战目标 | 本项目实现 |
|---|---|
| 一句话 → 指标/选型/约束 | LLM 自由设计输出 `parts/nets/sources/analyses/measures/constraints`（无拓扑白名单），器件经立创库搜索/校验；约束表达式直接来自需求 |
| 端到端可编辑原理图/PCB/BOM/制造文件 | 立创EDA 专业版真实建图（可编辑 `.eprj3`）→ 自动配封装/布局/板框/安装孔/布线/DRC → Gerber/BOM/坐标/网表/原理图/报告打包 zip |
| 变更需求后增量改版、保留约束 | 模板缓存：同需求直接复用；数字变化基于缓存模板改写；`--design force`/勾选忽略缓存从零重设计；`layout.json` 锁定已验证布局；审批门保留用户确认 |
| 闭环复验电气/可制造性/指标 | 合成网表迭代达标 → 真实建图后真实网表复验 → ERC/DRC → 18 项下单前 DFM 自检（报告第 9 节 + Web 卡片） |

**已知赛道提醒**：赛道标签写了「多模型验证」。A9 工具调用矩阵已有 DeepSeek 两个模型记录（`docs/MODEL_MATRIX.md`）；M9 设计层多模型对比脚本已提供（`scripts/model_compare.py`），**尚需用户填入 ≥3 家模型 key 并执行**。

---

## 2. 项目定位与命名

- **项目名**：愿成板（WishBoard）——「嘉→愿、立→成、创→板」，许愿即出板。
- **副标题**：许愿即出板：一句话到可制造 PCB 的闭环电路 Agent。
- **工程名**：`lceda-sim-agent`（包名、MCP `serverInfo.name`、插件包名保持兼容，未改）。
- **解决的问题**：嘉立创EDA 专业版有 CLI/`.eprj3`/PCB 自动化能力，但没有 SPICE 仿真闭环，且「自然语言 → 设计 → 仿真 → 出板」之间全是手工断点。本项目把这些断点接成一条可复现、可审批、可回归的闭环。

---

## 3. 能力全景（v0.9.2）

### 3.1 已打通主链路

```
自然语言需求
 → 自由设计（LLM，或模板缓存复用/改写）
 → 合成网表 ngspice 迭代（AC/TRAN，约束门禁，最多 5 轮）
 → 真实建图（立创EDA：放置/连线/NC/ERC/导出网表与 BOM）并真实网表复验
 → 技术报告（图表/原理图/BOM/注意事项）→ 等待用户确认
 → 用户确认可用：自动提炼模板缓存 → 回写器件值 → 重导网表复验
 → PCB：自动配封装（配不上就停并点名）→ 自动布局 + 规则布局（去耦电容靠近 IC、连接器靠边）
        → 板框 → NPTH 安装孔（DRC 回滚保护）→ 布线（多档重试）→ DRC
        → 制造包归档（Gerber/BOM/坐标/网表/原理图/报告/说明/DFM）
 → 下单前 DFM 自检（18 项）→ 报告第 9 节 + Web 卡片 + 制造包内 dfm_report
```

### 3.2 功能清单

| 能力 | 说明 |
|---|---|
| 全自由设计 | 任意模拟电路（阻容感/运放/自定义内联 `.subckt`）；无拓扑白名单；约束来自需求；失败带诊断提示重试 |
| 模板缓存 | `designs_cache/*.json`；Dice 相似度匹配（阈值 0.55）；同目标直接复用（~0.3 s，不调 LLM）；数字变化基于模板改写；可强制重设计 |
| 仿真闭环 | ngspice AC/TRAN；指标函数：gain/db/phase/peak/fc_3db/bw3db/value_at/mean/rms/pp/amplitude/min/max/clip_frac；约束 Python 表达式 |
| 真实建图 | 立创EDA 专业版 API 注入（`lceda-pro invoke`）：建工程/清图/放置（多单元运放显式 unit）/连线/NC/ERC/导出网表与 BOM/原理图 PNG |
| 审批门 | 报告后 `waiting_approval`；Web/CLI/MCP 确认才回写与出板；拒绝不保存 |
| 自动配封装 | 无封装器件按位号类别+值+封装+引脚数匹配立创器件并整组替换；校验焊盘号覆盖；**配不上即停止出板并点名**；`footprint_map` 人工指定料号；改图前备份工程 |
| 规则化布局 | 去耦/旁路电容移到对应 IC 电源脚旁；连接器移到最近板边；`layout.json` 锁定已验证布局（复用同案例） |
| 板框与安装孔 | 器件包围盒 + 边距（最小 20×15 mm，可强制宽高）；空闲板角自动加 NPTH 安装孔（默认 3 mm/内缩 2.5 mm，DRC 失败自动回滚） |
| 布线重试 | `spread×1.35`（带布局规则）→ `spread×1.6`（关规则、解锁定兜底）；按 DRC 违规数保留最优 |
| 制造包 | `runs/agent/<run_id>/fab/` + `<case>_fab_package.zip`：Gerber zip、BOM.xlsx、positions.csv、pcb.png、netlist.net、schematic.png、report.md、pcb.json、制造说明.txt、fab_manifest.json、dfm_report.{json,md} |
| 下单前 DFM 自检 | 18 项：DRC、Gerber 层齐全、BOM 逐行料号、贴片坐标、BOM↔坐标一致、网表、板框尺寸、最小线宽、过孔孔径/环宽、插件孔径、铜皮到板边距离、贴片角度、GND 铺铜、安装孔、丝印说明、工艺假设等；输出 pass/warn/fail/info |
| 设计层硬约束 | 优先 0603/0805、复用料号、精简器件（>25 提醒）、面积预算（默认 300 mm²，可解析「面积不超过 N mm²」）、电容耐压 ≥2×电源轨、custom 必须给可搜索料号 |
| 多入口 | Web UI（历史手风琴、审批、DFM 卡片、制造包下载）、CLI、MCP（16 工具）、YAML flow（C1/C2/C3 固定案例） |
| 回归与度量 | 6 条需求语料全链路回归；`summary.json/md`：完成率、设计迭代、PCB DRC、制造包文件数、DFM 通过/提醒/阻断、耗时 |
| 多模型对比（M9） | `scripts/model_compare.py`：同一设计 prompt 多模型对比 JSON/schema/一次性 ngspice 仿真/耗时/token |

### 3.3 当前实测基线（2026-12-29）

- 完整单次：`agent_20261229_010932` → done，设计 2 轮 74.96 s，PCB 49.34 s DRC 0，制造包 10 文件，DFM 通过 14 / 提醒 2 / 阻断 0。
- 全量回归（`runs/regression/summary.md`）：**完成 6/6、PCB DRC 通过 6/6、DFM 无阻断 6/6、平均 157.3 s**；设计迭代 0/3/2/1/3/4；提醒项仅「GND 铺铜」，两条小板安装孔因角落被占跳过。
- 单元测试：`TestDfm` 等 23 项通过；`scripts/smoke_mcp.py` 通过；`test_pcb` 3 项实时测试（通用工程/自动配封装/footprint_map）通过。
- 旧固定案例 C1：30×20 mm、9 器件、DRC 0、Gerber/BOM/坐标/板图齐全（W1–W6 基线保留）。

---

## 4. 创新点（评审可讲）

1. **仿真闭环内嵌**：立创EDA 无 SPICE 接口，本项目用「导出网表 → IR → 模型映射 → ngspice → 约束表达式」补齐，且自由设计先用合成网表快速迭代，再真实建图复验（双保险）。
2. **失败可诊断**：LLM 迭代不是简单重试，而是带结构化诊断——输出饱和/恒零（信号链断开）/TRAN 窗口与隔直 RC/截止频率公式/vout_pp -3dB 误判/短路/悬空/无负反馈/级间未连等，实测把 6 条语料从 3/6 提到 6/6。
3. **模板缓存 + 可编辑工程**：用户确认即提炼模板；同需求 0.3 s 复用；数字变化基于模板改写；缓存与自由设计可切换（防止被模板锁死）。
4. **自动配封装阻塞门**：不猜封装；配不上就停止并列出位号/类别/值/引脚/原因，支持人工 `footprint_map` 后重跑；改原理图前备份工程。
5. **下单前 DFM 自检 + 制造包**：DRC 0 之外再做 18 项确定性检查（Gerber 层、BOM↔坐标、线宽/孔径/板边/角度/铺铜/安装孔），结果进报告/UI/制造包。
6. **可制造性工程化**：布局规则（去耦电容/连接器/安装孔）、布线重试矩阵、布局锁定、设计层降额/面积预算。

---

## 5. 已知边界与未完成事项（如实交接）

| 项 | 状态 | 说明 |
|---|---|---|
| M5 铺铜自动填充 | ✅ 已完成（12-29） | 改用 `pcb_PrimitiveFill.create` 写 GND 实心铜皮（`pour.py` shapely 规划多边形+孔，`js/pcb_pour.js` 写铜皮+缝合过孔，DRC 失败回滚），`pcb_project` 默认开、`--no-pour` 可关；DFM `copper_pour` 计入 fills |
| M5 丝印压焊盘 | ✅ 检测完成（不自动挪位） | `silkcheck.py` 用纯 py 解析 Gerber GTO/GBO vs GTS/GBS 开窗重叠，DFM `silkscreen` 检查（`silk_tol_mm` / `silk_overlap_fail`）；位号文字无坐标 API 自动挪位，仍人工复核 |
| M4 连接器朝向 | ✅ 已完成（未实机验证） | 连接器移到最近板边并尽量旋转朝外（+90°，记录 `rotated/rotation`）；带连接器案例尚未实机验证 |
| M4 安装孔/布局模板 | ✅ 已完成 | 角落被占→缩进→沿边滑动→缩孔径 3.0→2.5→2.2 mm，已有孔计入预算；模板缓存存 `layout{positions,board}`，模板 layout 可作锁定布局 |
| M6 电源加粗 | ✅ 已完成 | 识别电源网（VCC/VDD/VEE/VBUS/±12V 等，不含 GND）经 `engineConfig.classes` 24 mil / 细颈 10 mil；未按电流计算 |
| M7 成本/电阻降额 | ✅ 已完成（估算） | 电阻按封装额定功耗 50% 降额 warn（V²/R 保守估）；BOM 经验单价 `bom_cost_rmb` + “成本≤N元”预算提示；仍无实时价格/库存 |
| M9 多模型矩阵 | ⏳ 待用户 | 脚本已就绪，需填 ≥3 家模型 key 运行；A9 工具矩阵已有 DeepSeek 两个模型 |
| 比赛交付 | ⏳ 待办 | 演示录屏、README/提交文档定稿、GitHub 推送、活动页报名、多模型矩阵补齐（详见 `docs/PROGRESS.md` 与 04 记忆文件） |

---

## 6. 关键文件地图（详细见 03/05）

```
lceda-sim-agent/
├─ src/lceda_sim_agent/
│  ├─ agentflow.py      流程编排（design→…→final_report，state/events）
│  ├─ designflow.py     自由设计（LLM/校验/合成网表迭代/真实建图/诊断）
│  ├─ template_cache.py 模板缓存（匹配/复用/改写种子/保存）
│  ├─ reqspec.py        旧内置模板解析（--design off 兼容）+ LLM provider 配置
│  ├─ netlist.py        网表→IR；models.py 器件→SPICE 模型；spice.py 生成 deck
│  ├─ runner.py/engine.py/measure.py/simrun.py   ngspice 执行/指标/约束
│  ├─ optimize.py/mc.py 参数优化 / 蒙特卡洛（固定案例用）
│  ├─ apply.py          回写器件值 / 导出网表
│  ├─ pcb.py            任意工程出板、重试矩阵、制造包打包/DFM 挂接
│  ├─ dfm.py            下单前 DFM 自检规则与报告
│  ├─ report.py/charts.py 技术报告 Markdown/HTML 与图表
│  ├─ lceda.py          lceda-pro CLI 桥接（open/invoke/close）
│  ├─ cli.py            命令行；web/server.py Web 服务；mcp_server.py MCP 服务
│  └─ js/*.js           注入立创EDA 的脚本（建图/配封装/PCB/探测/检查）
├─ web/                 单页前端（index.html/app.js/style.css）
├─ scripts/             regression.py / model_compare.py / smoke_mcp.py / model_matrix.py 等
├─ tests/               单元与实时测试
├─ docs/                PROGRESS / IMPROVEMENTS / RESEARCH_STEPS / MODEL_MATRIX / handover/
└─ config.local.json    本地配置（gitignore）
```
