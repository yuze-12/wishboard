# 愿成板（WishBoard）· 一句话到可制造 PCB 的闭环电路 Agent

> **许愿即出板**（工程名 `lceda-sim-agent`）：输入一句话电路需求 → AI 自由设计任意模拟电路 → 在嘉立创EDA 专业版真实建图 → ngspice 仿真迭代到达标 → 技术报告 → 用户确认可用即存为模板 → 回写复验 → 自动配封装 / 布局 / 板框 / 布线 / DRC → 打包制造包（Gerber / BOM / 贴片坐标 / 网表 / 原理图 / 报告）。
> 给嘉立创EDA 专业版工程（`.eprj3`）做“仿真验证 → 自动调参 → 回写复验 → 改版回归”的 AI Agent：
> 工程师只说要什么指标，Agent 负责跑通仿真、找出不达标器件、优化到标准值、写回工程并给出前后对比报告。

**GitHub 仓库**：[yuze-12/wishboard](https://github.com/yuze-12/wishboard) ｜ **参赛话题：`#嘉立创EDA AI生态热身赛`** ｜ 赛道：**AI Agent 赛道** ｜ 周期：2026-12-25 ~ 2027-02-12

> 当前状态：**v0.9.4（2026-12-30）** —— **需求细化链条（v0.9.4）**：自然语言模糊需求（如“我想要一个交通灯模块”）→ AI 产出规格卡（功能/供电/拓扑/关键参数/默认假设/待确认问题）→ 用户直接确认或写修改意见多轮重整理 → 确认后的完整需求接入现有自由设计→仿真→报告→确认→PCB→制造包；新增 `POST /api/clarify`、`GET /api/clarify/<id>`、Web「需求细化」卡片；**W1–W6 仿真闭环基线**（3 个 `.eprj3` 案例：网表→IR→ngspice→优化/蒙特卡洛→回写复验/回滚→YAML 流程→一键复现 19/19）；**Agent 层**：`AGENTS.md` + `mcp_server.py`（16 工具）+ WorkBuddy 插件；**PCB**：C1 30×20 mm DRC 0 + 任意 `.eprj3` 自动配封装/布局/板框/布线/DRC/Gerber（`pcb-project` / `pcb_project` / Web 卡片）；**Web Agent**：需求 → 自由设计/模板缓存 → 仿真迭代 → 技术报告 → 用户确认 → 回写复验 → PCB → **制造包**（v0.9.0）；**可制造性（v0.9.1–0.9.2）**：下单前 18 项 DFM 自检、BOM/LCSC 校验、规则布局（去耦电容/连接器靠边/NPTH 安装孔/布局锁定）、布线重试矩阵、设计层面积/耐压降额、6 条需求回归 6/6、多模型对比脚手架。
> **下单前 DFM 自检（v0.9.3）**：出板后自动做 18 项确定性检查（Gerber 层完整性、BOM 逐行料号、贴片坐标与 BOM 位号一致、网表、板框尺寸、最小线宽、过孔孔径/环宽、铜皮到板边距离、贴片角度、GND 铺铜、安装孔、丝印说明等），结果写入 `fab/dfm_report.{json,md}`、技术报告第 9 节与 Web「下单前自检」卡片；布局阶段自动把去耦/旁路电容移到对应 IC 电源脚旁、连接器移到最近板边、在空闲板角加 NPTH 安装孔（DRC 失败回滚），并支持复用已验证布局（`cases/<case>/layout.json` 锁定坐标）；布线失败按 `spread × {1, 1.35}` + 无规则兜底重试并保留 DRC 最优；设计层硬约束含封装/料号/器件数/面积预算与电容耐压降额提醒；`scripts/regression.py` 对 6 条需求语料跑制造包回归统计，`scripts/model_compare.py` 可做多模型同题对比（配置见 `config.models.example.json`）。
> 进度与周报见 [`docs/PROGRESS.md`](docs/PROGRESS.md)，**需求细化链条（v0.9.4）**见下节 [需求细化链条](#需求细化链条模糊需求--规格卡--确认--设计2026-12-30)，可制造性提升路线图 [`docs/IMPROVEMENTS.md`](docs/IMPROVEMENTS.md)（分步调研见 [`docs/RESEARCH_STEPS.md`](docs/RESEARCH_STEPS.md)），**交接材料（新 AI 必读）见 [`docs/handover/README.md`](docs/handover/README.md)**（赛题说明 / 总架构框图 / 模块架构框图 / 协作记忆 / 开发指南），目标验收表见 [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)，复现说明 [`docs/REPRODUCE.md`](docs/REPRODUCE.md)，多模型矩阵 [`docs/MODEL_MATRIX.md`](docs/MODEL_MATRIX.md)，架构 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)，完整任务书 [`docs/TASK.md`](docs/TASK.md)，AI 使用契约 [`AGENTS.md`](AGENTS.md)。

## 目录

1. [它解决什么问题](#它解决什么问题) / [架构与流程](#架构与流程) / [目标验收表](#目标验收表摘要详细证据见-docsacceptancemd)
2. [三个测试案例（`.eprj3` 真实工程）](#三个测试案例eprj3-真实工程)
3. [W1–W6 仿真闭环基线（摘要）](#w1w6-仿真闭环基线摘要2026-12-25)
4. [需求 → 技术报告 → PCB：Web Agent](#需求--技术报告--pcbweb-agent2026-12-28)
5. [AI 自由设计：任意模拟电路需求 → 报告 → PCB](#ai-自由设计任意模拟电路需求--报告--pcb2026-12-28)
6. [需求细化链条：模糊需求 → 规格卡 → 确认 → 设计](#需求细化链条模糊需求--规格卡--确认--设计2026-12-30)
7. [任意工程自动出板](#任意工程自动出板2026-12-28)
8. [PCB 出板（C1 固定布局）](#pcb-出板2026-12-28)
9. [Agent 封装：对话驱动](#agent-封装对话驱动2026-12-26)
10. [已知限制](#已知限制v094)
11. [交接材料](#交接材料新-ai-必读) / [许可](#许可)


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
| A1 | CLI 桥接（open/save/网表/BOM/ERC/DRC） | **通过** | W1：3 个案例工程（ERC 1 条预期警告：`IN` 单引脚）；2026-12-28：C1 PCB 同步/布局/自动布线/DRC 0 违规/Gerber 导出（`cases/c1_ne5532_amp/pcb.json`、`fab/`、`tests/test_pcb.py`） |
| A2 | 网表解析与模型映射 | **通过** | 3 案例 `circuit_ir.json` / `mapping.json`；未映射显式告警 |
| A3 | 仿真与指标 | **通过** | C1 增益 3.981（偏差 0.47%）、带宽 2.69 MHz、输出 7.963 V、失调 −3.49 mV、削顶 0 |
| A4 | 优化（E96） | **通过** | C2 → R5=75k/R7=357/R6=169k：f0 +0.46%、Q −0.15%、增益 −0.24%，3/3 约束 |
| A5 | 容差 MC | **通过** | C3 基线 86.67%（52/60），最敏感 `C2`；±2% C0G 复验 100% |
| A6 | 回写与复验 | **通过** | 回写后重新导网表+仿真：最大偏差 0.00e+00，3/3 约束 |
| A7 | 门禁与回滚 | **通过** | 改坏 R5 → `gain_20k`=0.100 → 自动回滚，`checksum_match=true` |
| A8 | 三案例可复现 | **通过** | `scripts/reproduce.py --tests` → **19/19** |
| A9 | 多模型兼容 | **通过**（4 家厂商设计层实测，2026-12-29） | Kimi 3/4、DeepSeek 2/4、MiniMax 2/4、混元 1/4（合计 8/16 一次仿真通过；JSON/Schema 16/16）；W6 工具矩阵 DeepSeek 2 API 模型 + WorkBuddy 宿主 6/6；原始输出见 `docs/a9_results/20261229/` |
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

**环境要求**（Windows 10/11；完整依赖、验证版本与可选组件见 [`docs/DEPENDENCIES.md`](docs/DEPENDENCIES.md)）：

- **Python 3.10+**（实测 3.10.11）：`pip install -r requirements.txt`（`numpy`、`scipy`、`matplotlib`、`PyYAML`、`requests`、`shapely`；纯离线复现需要 `numpy` + `PyYAML` + `matplotlib`，`scipy` 缺失时优化器自动退回模式搜索）；
- **ngspice**（仿真必需）：把路径写入环境变量 `NGSPICE`，或在本目录建 `config.local.json`：
  `{"ngspice": "C:/path/to/ngspice.exe"}`（该文件已 git 忽略）；
- **嘉立创EDA 专业版桌面客户端**（建工程 / 流程回写 / PCB / Web Agent 必需；内置 `lceda-pro` CLI，本机实测 **JLCEDA Pro 4.1.140**）：不在默认位置时设置 `LCEDA_CLI` 指向 `lceda-pro.exe`；
- **LLM API Key（仅 AI 自由设计与多厂商对比需要，可不配）**：写入 `config.local.json` 的 `llm` 段（`provider` / `api_key` / `model`）或环境变量（默认 `DEEPSEEK_API_KEY`）；离线复现与 `tests/` 不需要任何 Key。多厂商模板见 `config.models.example.json`，实测说明见 `docs/MODEL_MATRIX.md`；
- **可选增强**：豆包桌面端 / MCP 客户端连接 `mcp_server.py`（16 个立创EDA工具）；`scripts/mcp_http.py` 若检测到仓库外的 `../multism新工作室/mcp_server.py`，会额外合并 27 个 KiCad/工作室工具（缺失时只提供 16 个立创工具，属正常降级）。

### 桌面版双击启动（推荐，不打开浏览器）

仓库根目录的 **`WishBoard.exe`** 是独立桌面窗口启动器（内嵌 WebView2，不启动 Edge/Chrome，不弹浏览器标签页）：

```powershell
# 直接双击 WishBoard.exe，或从命令行启动：
.\WishBoard.exe
```

- 行为：检测 `127.0.0.1:8765` 是否已有 WishBoard 后端；没有则以隐藏进程启动 `web/server.py`，等待就绪后打开「愿成板 WishBoard」桌面窗口；若后端已经运行（例如开机自启的 `web/start_services_silent.vbs`）则直接复用；关闭窗口时会停止由本次启动器拉起的后端。
- 首次/干净启动约 3–8 秒，启动期间显示深色加载画面；失败时窗口内显示错误原因与日志路径（`runs/desktop/server.log`）。
- 本机已在桌面创建快捷方式「愿成板 WishBoard」（指向仓库根目录的 `WishBoard.exe`）；可用 `powershell -ExecutionPolicy Bypass -File scripts\install_desktop_shortcut.ps1` 重建。
- **注意**：`WishBoard.exe` 是桌面壳（约 34 MB），仍需要仓库目录、Python 3.10+ 及 `requirements.txt` 依赖、ngspice / 嘉立创EDA 专业版；请保留整个项目目录，不要只单独移动 exe。它已加入 `.gitignore`（体积原因不入库），发布包见 [GitHub Release v0.9.3-desktop](https://github.com/yuze-12/wishboard/releases/tag/v0.9.3-desktop)。
- 重新构建：先 `pip install -r requirements-desktop.txt`，再执行 `powershell -ExecutionPolicy Bypass -File scripts\build_desktop.ps1`（PyInstaller onefile/windowed，图标在 `web/assets/wishboard.ico`，构建后复制到仓库根目录与 `dist\WishBoard.exe`）。
- 旧的浏览器启动方式仍保留作为备选：`web\start.bat` 或 `python web\server.py --open`。
- **v0.9.4 需求细化 UI 无需重打包 exe**：`WishBoard.exe` 只是窗口壳，页面/接口从仓库实时加载；重启 8765 后端（或重新打开桌面窗口）即可看到「细化需求」按钮和规格确认卡。

**命令行 / 开发方式**：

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
├── mcp_server.py             # MCP stdio 服务（16 个工具，包一层 CLI）
├── LICENSE                   # MIT
├── docs/
│   ├── TASK.md               # 参赛任务书（立项基线 v1.0）
│   ├── ACCEPTANCE.md         # 目标验收表 A1–A10
│   ├── PROGRESS.md           # 周报与进度记录
│   ├── ARCHITECTURE.md       # 架构图/流程图（mermaid + PNG）
│   ├── REPRODUCE.md          # 复现说明（命令 + 预期）
│   ├── MODEL_MATRIX.md       # 多模型兼容矩阵（A9 工具矩阵 + M9 设计层对比）
│   ├── IMPROVEMENTS.md       # 可制造性提升路线图（G1–G8 / M1–M9 / 实施进展）
│   ├── RESEARCH_STEPS.md     # 分步调研（开源/成熟理论/前沿论文）
│   ├── BASELINE_W1_W6.md     # W1–W6 详细验证记录（从 README 移出）
│   ├── handover/             # 交接材料（README/赛题/总架构/模块框图/协作记忆/开发指南）
│   ├── architecture.png      # 架构总览图（旧版，最新流程见 docs/handover/02_ARCHITECTURE.md）
│   └── flow.png              # C2 闭环流程图
├── config.models.example.json # 多模型对比配置模板（config.models.json 已 gitignore）
├── scripts/
│   ├── reproduce.py          # 一键复现（管线 + 对比已提交产物 + 可选 tests）
│   ├── model_matrix.py       # 多模型矩阵 harness（OpenAI 兼容 API + function calling）
│   ├── model_compare.py      # 设计层多模型对比（M9）
│   ├── regression.py         # 6 条需求全链路回归（M8）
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
│   ├── designflow.py         # AI 自由设计：LLM 设计 → 料号解析/校验 → 快速仿真迭代 → LCEDA 建图 → 真实网表复验
│   ├── template_cache.py     # 模板缓存：用户确认的设计 → 模板（需求/关键词/数字/设计 JSON）→ 相似匹配/复用/改写种子
│   ├── reqlab.py             # 需求细化：模糊需求 → LLM 规格卡/默认假设/待确认问题 → 多轮修订/确认 → refined_requirement
│   ├── dfm.py                # 下单前 DFM 自检（Gerber/BOM/坐标/几何 18 项规则与报告）
│   ├── flow.py               # YAML 流程引擎：模板/审批/门禁/回滚/事件日志
│   ├── util.py               # 小工具（JSON 写出、时间戳）
│   ├── cli.py                # 命令行：doctor/search/build/inspect/ir/map/spice/sim/optimize/montecarlo/pcb/agent/flow
│   └── js/                   # 注入编辑器执行的 JS 片段
│       ├── pcb_prep.js           # 打开 PCB 页、画板框（边框层）、导入原理图变更
│       ├── pcb_place.js          # 按布局坐标摆放器件
│       ├── pcb_route.js          # 极速自动布线 + DRC（check + 明细）
│       ├── pcb_export.js         # 导出 Gerber/BOM/坐标/3D/板图截图
│       ├── sch_footprint.js      # 自动配封装：无封装器件按位号/值/封装匹配立创器件并替换（保留位号+校验网表）
│       ├── pcb_auto.js           # 任意工程：同步 → 自动布局 → 扩散 → 锁定位置 → 规则布局（去耦电容/连接器靠边）→ 自动板框
│       ├── pcb_inspect.js        # 只读 PCB 几何导出（板框/器件/焊盘/过孔/走线/铺铜）供 DFM 自检
│       ├── pcb_mounting_holes.js # 空闲板角自动加 NPTH 安装孔（DRC 失败回滚）
│       ├── probe_lcsc.js         # 校验 LLM 给定的立创编号（存在性+封装）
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
│       ├── save.js               # 保存原理图并等待持久化（sch_Document.save + waitForAllDocsConsistent）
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

## W1–W6 仿真闭环基线（摘要，2026-12-25）

> 详细验证表已移至 [`docs/BASELINE_W1_W6.md`](docs/BASELINE_W1_W6.md)；验收证据见 [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)；周报见 [`docs/PROGRESS.md`](docs/PROGRESS.md)。

| 阶段 | 内容 | 结果 |
|---|---|---|
| W1 桥接与建工程 | `lceda-pro` headless open/invoke/close；C1/C2/C3 三个 `.eprj3` 工程（放置/连线/NC/ERC/网表/BOM），工程镜像到 `cases/<id>/project/` | 3 案例通过；ERC 各 1 条预期警告（`IN` 单引脚） |
| W2 网表→IR→模型→SPICE | `netlist.py` / `models.py` / `spice.py`；C1 9 器件/9 网络、C2 8/7、C3 7/7；未映射显式告警 | 全部映射成功；`test_w2` 12 项通过 |
| W3 仿真与约束 | ngspice AC/TRAN + 指标函数 + 约束门禁 | C1 5/5、C3 2/2 通过；C2 基线 0/3（W4 优化目标） |
| W4 优化与容差 | C2 优化到 R5=75k/R7=357/R6=169k（f0 +0.46%、Q −0.15%、gain −0.24%）；C3 MC 86.67%（最敏感 C2），±2% C0G 复验 100% | 3/3 约束通过；`test_w4` 7 项通过 |
| W5 回写/复验/回滚 | 审批 → 回写 Value → 重导网表复验偏差 0.00e+00；故意改坏 R5 自动回滚（checksum 一致）；YAML 流程 4 条 | `test_w5` 9 项通过 |
| W6 一键复现与多模型 | `scripts/reproduce.py --tests` 19/19；A9 工具调用矩阵 DeepSeek 2 个 API 模型 + WorkBuddy 宿主 6/6；M9 设计层 4 家厂商 8/16（2026-12-29） | 复现通过；A9 设计层 4 家已实测，归档见 `docs/a9_results/` |

## 需求 → 技术报告 → PCB：Web Agent（2026-12-28）

**一句话**：输入一句需求 → AI 提炼技术指标 → 基线仿真 → 不达标自动优化（E96）→ 生成技术报告（指标表、Bode/瞬态/前后对比/优化轨迹图、原理图、BOM、实物注意事项）→ 你确认 → 回写原理图 → 重导网表复验 → PCB 布局/自动布线/DRC → Gerber/BOM/坐标/板图。

**启动**：

```bash
cd lceda-sim-agent
web\start.bat                                  # 或: python web\server.py --open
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
| `reqspec.py` | 需求 → 电路模板（C1 放大 / C2 带通 / C3 低通）+ 参数（**仅 `--design off` 兼容旧脚本/测试**；默认 `auto` 走自由设计+模板缓存）；LLM 走 OpenAI 兼容接口（DeepSeek/Qwen/GLM/Kimi/OpenAI，key 优先 `config.local.json` 的 `llm` 段、其次环境变量，默认模型 `deepseek-chat`，失败自动退回规则解析）；渲染 `spec.json` / `opt_spec.json` |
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

**限制**：模板库只有 3 个预置电路，但**默认 `--design auto` 不再依赖模板**——模板缓存未命中时直接走「AI 自由设计」（见下节），只有 `--design off`（旧兼容模式）才会在无匹配时抛 `NoTemplateError`；Web 已移除模板下拉框，只保留「忽略模板缓存，重新自由设计」勾选框（强制走 `--design force`）；`--case` 仅 CLI `off` 模式兼容用；C1 未加连接器。

## AI 自由设计：任意模拟电路需求 → 报告 → PCB（2026-12-28）

**一句话**：输入一句自然语言（不属于 3 个模板也行）→ LLM 自由设计电路（器件 + 网络 + 电源 + 指标 + 约束，无拓扑白名单）→ 自动解析立创料号 → 合成网表快速 ngspice 仿真 → 不达标把指标/错误反馈给 LLM 改（值/拓扑/模型）→ 达标后用立创EDA 真实建图（放器件 + 连线 + NC + ERC + 导出网表/BOM）并在真实网表上复验 → 直接接既有循环：技术报告 → 用户确认 → 复验 → PCB（自动布局/板框/布线/DRC/Gerber）→ 终版报告。

**流程**：

| 阶段 | 做什么 | 关键实现 |
|---|---|---|
| design | LLM 输出 `{parts, nets, sources, analyses, measures, constraints, cautions}`；R/C/L 按值+封装搜立创料号（`probe_search.js`），NE5532/TL072/OP07 用已知料号，任意其它器件由 LLM 给 `search` 词 + 内联 SPICE `.subckt`（`spec.device_models`，`models.map_ir`→`spice` 支持 `subckt` X 实例）；`spec.sources` / `ac_cmd` / `tran_cmd` 可选 | `designflow.py`、`models.py`、`spice.py`、`simrun.py` |
| 快速验证 | 由 parts+nets 合成 Protel 网表 → `run_sim_case(netlist_text=...)` 跑 ngspice（约 1–2 s/轮），未通过把实测指标/失败约束/错误 + 结构化诊断提示反馈给 LLM 迭代（默认 `max_iter=5`；`_diagnose_hints` + `_netlist_hints`） | `designflow.synthetic_netlist` |
| 真实建图 | 达标后 `build_case_project`：`create_project`/`clear_schematic` → `place_components`（双运放自动展开 unit 1/2）→ `wire_nets` → `nc_pins` → `save` → ERC → 导出 `netlist.net`/`bom.csv` → 镜像 `cases/<id>/project`；再在真实网表上复验一次，不通过继续反馈迭代 | `designflow.build_case_project` |
| 交接 | 写入普通案例 `cases/auto_<slug>/`，后续 `spec`（跳过模板渲染）→ `sim_base` → `report` → 审批 → `apply/verify` → `pcb` → `final_report` 全部复用原流程；`pcb` 对无 board 的案例自动走 `pcb_from_project`（DRC 失败按重试矩阵重试：`spread×1.35` 带规则 → `spread×1.6` 关规则兜底） | `agentflow.run_agent(design=...)` |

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

**限制**：① 器件模型：R/C/L、NE5532/TL072/OP07 有内置模型，其它器件需 LLM 写内联 `.subckt`（行为级，可能不准，仿真报错会反馈重试）；② 约束由 LLM 生成，可能写错（如 `gain_at` 返回正幅度、Sallen-Key 的 `C1≈2·C2`、`vout_pp` 在截止频率处应约 0.707 倍），已加诊断提示但仍需人工核对报告；③ 不保证 `max_iter=5` 内收敛：自由设计偶发失败，失败时如实报错并清理本次新建案例目录；④ 缓存相似度阈值 0.55 + 数字目标一致才秒级复用，表述差异很大时走自由设计/改写；⑤ 首次自由设计约 35–90 s（LLM + 立创搜索/校验 + 建图），命中缓存 ~0.3 s；⑥ 默认模型 `deepseek-chat`（新 key 下 `deepseek-flash` 是长推理模型，6k token 全耗在 reasoning 导致空回复）；API key 放 `config.local.json` 的 `llm` 段（优先）或环境变量；⑦ 6 条语料回归 6/6 通过，但 LLM 有随机性，不保证每次都不超过 5 轮。

## 需求细化链条：模糊需求 → 规格卡 → 确认 → 设计（2026-12-30）

**一句话**：用户只说“我想要一个交通灯模块”也能开始：AI 先给出完整默认规格（功能 / 供电 / 拓扑 / 关键参数 / 默认假设 / 待确认问题 / 超出范围），用户可直接确认，也可写修改意见多轮重整理；确认后的 `refined_requirement` 直接进入原有自由设计→建图仿真→技术报告→确认→回写→PCB→制造包。

**交互流程（Web / 桌面版）**：
1. 顶部需求框输入任意自然语言（示例 chip 第一条新增“我想要一个交通灯模块”），点 **「细化需求 →」**（Ctrl+Enter 同效，不直接触发设计）。
2. `POST /api/clarify {requirement}` 调当前配置的 LLM（`config.local.json` 的 `llm` 段，DeepSeek 等）生成结构化 `proposal`，保存到 `runs/clarify/clarify_<时间>.json`；页面展示「01b 需求细化」卡：方案标题/摘要、功能/供电/拓扑/接口四格、关键参数表（含取值依据）、默认假设、本次不包含、1–3 个带选项的待确认问题、可编辑的「确认后的完整设计需求」。
3. 点问题选项可自动追加到「修改意见」；写修改意见后点 **「按我的修改重新整理」** → `POST /api/clarify {clarify_id, feedback}` 进入下一轮（最多 8 轮，历史留在会话 JSON 的 `history`）；点 **「规格可以，开始设计 →」** → `POST /api/run {requirement: 编辑后的完整需求, clarify_id}`，后端 `mark_accepted` 后走原 run 流程；「取消」关闭卡片，不改需求。
4. 错误（无 LLM key、网络、空需求）在卡内红条提示，不丢当前提案；提交失败仍保留卡片可重试。

**后端接口/模块**：`src/lceda_sim_agent/reqlab.py`（`SYSTEM_PROMPT` 强约束：先给完整默认方案；输出 {title, clarity, summary, spec, questions, refined_requirement}；清洗非法结构、问题≤3、参数≤16；会话原子写入/路径校验；`mark_accepted`）、`web/server.py` 新增 `POST /api/clarify`、`GET /api/clarify/<id>`，`/api/run` 支持可选 `clarify_id`。单元/API 测试 `tests/test_reqlab.py` 7 项（清洗容错、修订/接受生命周期、非法 id、HTTP 往返，mock LLM 不耗 Key）；离线全套通过。

**实测（2026-12-30）**：
- 真实 LLM 对“我想要一个交通灯模块”：5.2 s 返回 555 + CD4017 演示方案（功能/供电/拓扑/接口 + 5 个关键参数 + 6 条假设 + 3 个问题 + 完整 refined_requirement）；
- 无头 Edge CDP 端到端：首轮 5.8 s 渲染规格卡 → 点击问题选项自动填入修改意见 → 反馈“单方向三灯 3s/1s/2s、5V”后 3.5 s 生成第 2 轮（`第 2 轮` 标题、问题清零、`refined_requirement` 完整）→ 拦截 `/api/run` 验证提交体包含 `clarify_id` 与编辑后的需求 → 失败提示/取消关闭正常、无 JS 报错；截图存于本地 `runs/_probe/clarify_ui_round{1,2}.png`（runs 已 gitignore）。

**限制**：① 链条目前只在 Web/桌面端 UI 提供，CLI/MCP 尚未加 `clarify` 子命令；② 规格的合理性取决于 LLM（已限制 `out_of_scope` 不得排除 PCB/制造包等后续交付），生成的数字/时序需用户确认；③ 下游对数字/时序电路（如 CD4017 计数器）的仿真仍依赖 LLM 写内联 SPICE 模型，可能迭代失败，规格确认≠设计必达；④ 会话历史目前保存在本机 `runs/clarify/`，不随仓库提交。

## 任意工程自动出板（2026-12-28）

**一句话**：给任意嘉立创EDA 工程（`.eprj3`）→ **自动配封装**（原理图里没有封装的符号器件自动匹配立创器件并替换）→ 自动同步到 PCB → **自动布局** → **自动决定板框尺寸** → 自动布线 → DRC → Gerber/BOM/坐标/板图/制造包 zip。不需要 `case.json`，不需要手写坐标，也不需要器件预先绑定封装。

**入口**：
- CLI：`python -m lceda_sim_agent pcb-project <路径/工程目录/工程名>`（`--width-mm/--height-mm` 强制板框、`--spread` 扩散系数默认 1.35、`--no-layout` 保留现有布局、`--margin-mm` 边距、`--no-auto-footprint` 关闭自动配封装、`--default-package` 无封装线索时 R/C/L/LED 的默认封装（默认 0603）、`--footprint-map R7=C25804,U9=C7426` 给配不上的位号手动指定立创编号、`--no-layout-rules` 关闭规则布局、`--no-mounting-holes` 关闭安装孔、`--mounting-hole-mm` 孔径默认 3.0、`--mounting-inset-mm` 内缩默认 2.5）
- MCP：`pcb_project(project=..., width_mm=..., height_mm=..., spread=..., auto_footprint=true, footprint_map=..., layout_rules=true, mounting_holes=true)`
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

**限制**：自动配封装只处理“没有绑定封装”的器件，不替换已有封装；值/封装/焊盘数对不上时不猜（列入 `unresolved`）；默认 R/C/L/LED 用 0603，其它类别（二极管 SOD-123、三极管 SOT-23、≤8 脚 IC SOIC-8、排针 2.54）为经验默认；关键词搜索通常命中扩展库器件（基础库在结果里会优先，但不是每次都有）；多单元器件按位号整体替换；自动配封装会改原理图（先备份到 `<out_dir>/project_backup`）；自动布局偏紧凑（`spread` 调大可加间距）；丝印位号可能压焊盘（DFM 提示人工复核）；已支持规则布局（去耦电容/连接器靠边/布局锁定）、NPTH 安装孔（空闲板角，DRC 失败回滚）与布线重试；**铺铜默认不启用**（平台 headless 铜区不重建，DFM 以 ⚠️ 提示）；连接器不强制旋转朝外；无机械/电流约束；多页原理图、电源/差分/高速等复杂板仍需人工复核；会修改该工程的 PCB（建议先复制工程或备份）。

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

**限制**：C1 尚未加输入/输出/电源连接器（J1/J2/J3 不在原理图里）；C2/C3 还没定义 `board` 布局；固定布局板 `pcb_build`（模板流程）不走规则布局/安装孔；仅顶层走线（2 层板）；丝印只检测不自动挪位。任意工程走 `pcb-project`/`pcb_project` 时已默认带 GND 铺铜、安装孔、连接器靠边朝外、电源网加粗、电阻降额/成本估算（M4–M7，12-29 补齐）。

## Agent 封装：对话驱动（2026-12-26）

**WorkBuddy 插件**（已注册到本地市场 `workbuddy-plugins-local`）：
`C:\Users\yuze\.workbuddy-ai\plugins\marketplaces\workbuddy-plugins-local\lceda-sim-agent\`
展示名「**嘉立创EDA 电路仿真验证 Agent**」；组成：技能 `lceda-sim`（何时用/规则/汇报格式）+ 连接器 `sim`（本地 stdio MCP，16 个工具）+ `server/mcp_server.py`（仓库 `mcp_server.py` 的副本）。

**MCP 工具（16 个）**：`sim_guide`、`list_cases`、`case_info`、`sim_run`、`sim_optimize`、`sim_montecarlo`、`sim_flow_list`、`sim_flow_run`、`sim_flow_status`、`sim_flow_resume`、`lceda_doctor`、`lceda_search`、`lceda_build`、`lceda_inspect`、`pcb_build`、`pcb_project`。

**交互约定**：先 `sim_guide` 读手册 → 按需调用工具 → 遇到 `waiting_approval` 先把“将回写哪些位号、原值→新值、复验判据”告诉用户，同意后 `sim_flow_resume`；门禁失败如实报告；默认 `save=false` 不覆盖基线产物。

| 用户说 | 调用 | 结果 |
|---|---|---|
| “C1 增益/带宽/失调达标吗？” | `sim_run(case="c1_ne5532_amp")` | 5/5 通过：增益 3.981、带宽 2.69 MHz、失调 −3.49 mV、无削顶 |
| “C2 带通优化到 20 kHz、Q=10、增益 1” | `sim_optimize(case="c2_bpf_20k")` | R5/R7/R6 = 75k/357/169k；f0 +0.46%、Q −0.15%、gain −0.24%；3/3 |
| “写回原理图并复验” | `sim_flow_run(flow="c2_optimize_apply")` → 确认 → `sim_flow_resume(run_id)` | 回写 3 个值、复验偏差 0、报告 `cases/c2_bpf_20k/reports/` |
| “C3 容差良率多少？” | `sim_montecarlo(case="c3_sk_lpf_1k")` | 86.67%（52/60），最敏感 C2；换 ±2% C0G 复验 100% |
| “验证门禁回滚” | `sim_flow_run(flow="c2_corrupt_rollback")` | `status=blocked`、`rollback_ok=true`、校验和一致 |
| “搜 NE5532DR / 重建 C1 工程” | `lceda_search` / `lceda_build(case=..., rebuild=True)` | 料号列表 / 放置 10、连线 24、ERC 1 警告 |

**验证**：`python scripts/smoke_mcp.py` → `SMOKE: PASS`（initialize `lceda-sim-agent 0.9.2`、16 工具、`sim_guide` 4 流程 / 18 配方（案例列表随本机 `cases/` 目录：3 预置 + `auto_*` 自由设计案例）、`list_cases`、`case_info`、`sim_run c1`、`flow dry-run`）；`tests/test_agent.py` 8 项 OK；插件副本用 WorkBuddy 自带 Python 3.13 实测 initialize / tools/list / `sim_guide` / `list_cases` 正常。

**非 stdio 客户端（豆包等）：HTTP MCP 桥接（立创EDA + KiCad 工作室 合并）**：

```bash
web\start_mcp_http.bat                         # 可见窗口启动（或: python scripts/mcp_http.py --port 8766）
web\start_services_silent.vbs                  # 静默启动 MCP 桥接(:8766) + Web UI(:8765)，可放 shell:startup 开机自启
# 健康检查: http://127.0.0.1:8766/health  → 16 个立创工具 + 27 个 KiCad/工作室工具 = 43 个
# 合并端点: http://127.0.0.1:8766/mcp         （立创 EDA + KiCad/Studio 全部 43 工具）
# 单独端点: http://127.0.0.1:8766/mcp/lceda   （仅 16 个立创工具）
#           http://127.0.0.1:8766/mcp/kicad   （仅 27 个 KiCad/工作室工具）
# 注意：WorkBuddy 的后台任务在会话/应用重启后可能被清理（表现为豆包报 10061 拒绝连接），
#       长期使用请用上面的 bat/vbs 以独立进程启动（不依赖 WorkBuddy 会话）。
```

- **立创 EDA 工具（16）**：`sim_guide/list_cases/case_info/sim_run/sim_optimize/sim_montecarlo/sim_flow_*/lceda_*/pcb_build/pcb_project`（复用 `mcp_server.py`）。
- **KiCad / 工作室工具（27）**：来自 `multism新工作室/mcp_server.py`（`studio_doctor/studio_list/studio_run/studio_sweep/studio_optimize/studio_guide`、`kicad_info/kicad_erc/kicad_netlist/kicad_import/kicad_set/kicad_apply/kicad_export/kicad_pcb`、`kicad_mcp_status/kicad_mcp_tools/kicad_mcp_call/kicad_mcp_freerouting`、`flow_*/project_*`）；桥接脚本自动从工作区同级目录 `multism新工作室/` 加载，找不到时只暴露立创 16 工具。
- 豆包桌面端：左侧「插件·技能」→「连接器」→「新建自定义连接器」→ 服务器名称 `wishboard-eda`（或 `lceda-sim-agent`）、传输类型 **HTTP**、服务器 URL `http://127.0.0.1:8766/mcp`（或 `/mcp/kicad` 只接 KiCad）、自定义 Headers 留空 → 保存并启用开关 → 新建任务验证（如“调用 list_cases 看看有哪些电路案例”“用 kicad_info 读一下 `projects/auto_inv_lpf_1k_draw/ne5532_inv_lpf.kicad_sch`”）。日志在 `runs/mcp_http.log`；若豆包要求 HTTPS 或拒绝 localhost，需要用内网穿透/HTTPS 隧道把 `127.0.0.1:8766` 映射成 `https://.../mcp`。

**桥加固（v0.9.3）**：不再返回 `Access-Control-Allow-Origin: *`（本机 127.0.0.1:8766 只给桌面连接器用，防任意网页跨域调用）；`tools/call` 按 server 模块（lceda / kicad）各一把串行锁，避免客户端并行调用撞同一个 LCEDA 桌面会话；慢调用（>5 s 或排队 >1 s）把耗时写进 `runs/mcp_http.log`。

**顺带修复**：回滚原先用 `shutil.rmtree(工程目录)` 再拷贝，在 MCP 子进程环境下会被回收站钩子拦截导致回滚失败并留下损坏工程 → 改为**原地覆盖同步**（逐文件覆盖 + 逐文件删除多余项，不整目录删除）；`_do_rollback` 捕获异常写入 `rollback_error`，流程始终保存状态。

## 已知限制（v0.9.4）

- **设计层**：默认 `--design auto` 为**全自由设计 + 模板缓存**（无拓扑白名单；LLM 自由输出 parts/nets/sources/measures/constraints，任意器件可内联 `.subckt`）；旧 3 个内置模板（C1/C2/C3）仅在 `--design off` 下作为兼容路径保留；自由设计依赖 LLM API key，LLM 可能需多轮迭代（`max_iter=5`，6 条语料回归 6/6 通过，但不保证任意新需求一次成功；失败会如实报错并清理本次新建案例目录）；模板缓存是加速器不是枷锁（`--design force`/勾选忽略缓存可随时从零设计，也可删 `designs_cache/` 重置）。
- **仿真模型**：R/C/L、NE5532/TL072/OP07 为行为级模型（NE5532 GBW 10 MHz、SR 9 V/µs、Vos 0.5 mV；OP07 Vos 25 µV；TL072 Vos 3 mV），不等同厂商官方 SPICE 模型；其它器件需 LLM 写内联 `.subckt`（行为级，可能不准，仿真报错会反馈重试）。
- **PCB（任意工程）**：`pcb-project` / `pcb_project` / Web 卡片支持自动配封装（只处理无封装器件、不猜、不匹配则阻塞并点名，改原理图前先备份）→ 同步 → 自动布局 + 规则布局（去耦/旁路电容靠近 IC 电源脚、连接器移到最近板边、支持 `layout.json` 锁定布局）→ 自动板框（包围盒+边距，最小 20×15 mm）→ 空闲板角 NPTH 安装孔（默认 3.0 mm/内缩 2.5 mm，DRC 失败回滚）→ 布线重试矩阵（`spread×1.35` 带规则 → `spread×1.6` 关规则解锁定兜底）→ DRC → Gerber/BOM/坐标/板图/制造包；自动布局偏紧凑（`spread` 可调）；**默认 GND 铺铜**（`pcb_PrimitiveFill` 实心铜皮 + 缝合过孔，`--no-pour` 可关，DRC 失败自动回滚）；连接器移到最近板边并尽量旋转朝外（12-29 实机验证：带 J1/J2 排针案例两边对齐，rotation 180/270，DRC 0；该案例两连接器在 LCEDA 自动布局后即已朝外，`rotated=true` 分支仍只经代码路径审查）；安装孔角落被占时先缩进/沿边滑动再缩孔径（3.0→2.5→2.2 mm，预算内补位，全失败记 skipped）；电源网（VCC/VDD/VEE/VBUS/±12V 等，不含 GND）线宽：设计流程按 `estimate.rail_currents_a`（运放静态电流 + 接轨电阻支路，×1.5 余量）用 IPC-2221（ΔT=10°C、1 oz 外层）计算，12–100 mil 钳位、细颈 10 mil，无估算时回退 24 mil（也可 `pcb-project --power-currents VCC=0.5` 手填）；丝印位号可能压焊盘（只检测不自动挪位，人工复核）；案例固定布局板 `pcb_build` 目前仅 C1 已通（C2/C3 未定义 `board`），C1 还没有加输入/输出/电源连接器（J1/J2/J3）。
- **下单前 DFM 自检**：18 项确定性规则（默认嘉立创 1–2 层标准 + IPC-2221/2222 基线）：Gerber 层齐全、BOM 逐行位号/封装/料号、positions.csv、BOM↔坐标位号一致、netlist、板框尺寸、最小线宽、过孔孔径/环宽、插件孔径、铜皮/焊盘到板边距离、贴片角度、GND 铺铜、安装孔、丝印说明、工艺假设；**丝印压焊盘用 Gerber 重叠检测**（`silkcheck.py` 解析 GTO/GBO vs GTS/GBS 开窗，容差 `silk_tol_mm`，超阈值 warn/fail 由 `silk_overlap_fail` 定；位号文字仍无法通过 API 自动挪位，需人工复核）；铜皮到板边距离按矩形板框近似；未做阻焊桥/阻抗/层叠/拼板检查；规则阈值可在 `dfm.DEFAULT_RULES` 调整。
- **设计层硬约束**：封装优先 0603/0805（非常用封装提醒）、器件数 >25 提醒、面积预算（默认 300 mm²，可解析「面积不超过 N mm²」）、电源轨电容耐压 ≥2×供电电压（依赖 LLM 填 `rating`，缺省/不足提醒）、custom 必须给可搜索料号；BOM 成本：设计完成后经 JLCPCB 公共件价接口查立创实时单价（1–999 档，USD×7.2 折算；缓存 `runs/cache/lcsc_prices.json` 7 天，失败/离线回退经验单价表；部分料号未命中时混算并注明；不查库存/替代料，基础库判断依赖 `JLCPCB Part Class`）；电阻按封装额定功耗（0603 0.1 W / 0805 0.125 W / 1206 0.25 W…，可用 `rating` 覆盖）按 V²/R 做 50% 降额提醒（按整轨电压保守估）；支持“成本≤N元”预算提示。
- **Web Agent**：需本机运行（`lceda-pro` + `ngspice`）；LLM key 放 `config.local.json` 的 `llm` 段（优先）或环境变量（`DEEPSEEK_API_KEY` 等）；未配置 key 时自由设计与需求细化会报错（仅 `--design off` 规则解析不依赖 LLM）；`web/server.py` 只监听 `127.0.0.1`；Web 历史默认只展开最新版，旧版在下方「历史版本」组两级展开，**无滚轮切换**；需求细化链条（v0.9.4）先由 AI 给规格卡，用户确认/修订后才进入设计，CLI/MCP 暂未提供该前置层，且其时序类方案的下游仿真仍受内联 SPICE 模型能力限制。
- **多模型（A9/M9）**：**设计层多厂商实测已完成 4 家**（2026-12-29：Kimi `kimi-k3.1-pro` 3/4、DeepSeek `deepseek-v4-pro` 2/4、MiniMax `MiniMax-M4` 2/4、腾讯混元 `hy4` 1/4；同一版本、同一组 4 条自由设计需求，合计 8/16，JSON/Schema 16/16），方法与阻塞厂商见 `docs/MODEL_MATRIX.md`，原始响应归档 `docs/a9_results/20261229/`。A9 工具调用矩阵另有 DeepSeek 2 个 API 模型 + WorkBuddy 宿主 6/6；千问/智谱/火山/百度/阶跃/LongCat 因账号权限、余额或无 Key 未计入成绩。
- **回写只改器件 `Value`**（原理图/仿真值），BOM 里的 `Supplier Part`（立创料号）仍是原器件料号；真实下单前需把料号也换成同阻值的 E96 料号——列为后续改进。
- **C3 复验用的 ±2% C0G 为建议规格**（库里 C6476431 为 ±2% 1 nF，C3 现用 C17428932 为 ±5% 10 nF，采购时需换 ±2% 10 nF 或按实测容差）。
- `sim_ac.cir` / `sim_tran.cir` 里的 `.include` 是生成时的绝对路径，换机器/换目录后需重新执行 `spice` / `sim` 生成；仓库里的 `cases/<id>/project/` 是基线镜像，回写后的工程在 LCEDA 项目目录（`~/Documents/LCEDA-Pro/projects/`），需要基线时用 `build --rebuild <case>` 重建。
- **依赖与复现**：完整依赖清单、实测版本与可选组件见 [`docs/DEPENDENCIES.md`](docs/DEPENDENCIES.md)；Python 依赖一键安装 `pip install -r requirements.txt`（`numpy` / `scipy` / `matplotlib` / `PyYAML` / `requests` / `shapely`）。离线复现与 `tests/` 只需 Python + ngspice，不需要 LCEDA、不需要联网、不需要任何 API Key；`scripts/model_matrix.py` / `model_compare.py` 与 Web Agent 自由设计才需要厂商 API key（OpenAI 兼容接口，DeepSeek 等）。`scripts/mcp_http.py` 的 27 个 KiCad/工作室工具来自仓库外的 `../multism新工作室/mcp_server.py`（可选，缺失时只提供仓库自带的 16 个立创EDA工具）。
- **比赛待办**：A10 演示视频与最终提交（README/验收表/架构图/复现说明/矩阵已完成）。

## 交接材料（新 AI 必读）

- [`docs/handover/README.md`](docs/handover/README.md)：交接索引与 30 秒上手
- [`docs/handover/01_BRIEF.md`](docs/handover/01_BRIEF.md)：赛题要求与项目介绍说明报告
- [`docs/handover/02_ARCHITECTURE.md`](docs/handover/02_ARCHITECTURE.md)：总架构流程图（Mermaid）、状态机、进程拓扑、阶段 I/O 契约
- [`docs/handover/03_MODULES.md`](docs/handover/03_MODULES.md)：11 个功能模块逐一架构框图与接口
- [`docs/handover/04_CHAT_MEMORY.md`](docs/handover/04_CHAT_MEMORY.md)：本次协作结构化记忆（偏好/决策/数据/踩坑/遗留）
- [`docs/handover/05_DEV_GUIDE.md`](docs/handover/05_DEV_GUIDE.md)：环境/测试矩阵/扩展点/红线/排障

## 许可

MIT，见 [`LICENSE`](LICENSE)。第三方依赖（嘉立创EDA 专业版、ngspice）按其自身许可使用，不修改其源码。
