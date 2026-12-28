# 可制造性路线图 · 分步调研报告（开源 / 成熟理论 / 前沿论文）

> 对应 `docs/IMPROVEMENTS.md` 的实施步骤；调研顺序：**① 现成开源方案 → ② 成熟理论/标准 → ③ 前沿论文**。
> 结论标注：**可直接采用** / **需适配后采用** / **仅参考**。调研日期：2026-12-29。

---

## 总览

| 步骤 | 对应提升项 | 首选来源类型 | 代表方案 | 采用结论 |
|---|---|---|---|---|
| 第 1 步 | M1 下单前 DFM 自检 | 开源 + 成熟标准 | KiCad 自定义 DRC 规则集（JLCPCB/PCBWay 能力）、tracespace、gerbv、IPC-2221/2222/A-600 | **规则与文件检查可直接采用**；无 LCEDA 现成 DFM 器，需自写 `dfm.py` 适配 |
| 第 1 步 | M3 制造文件一致性校验 | 开源 + 标准 | tracespace、gerbv、Gerber X2/X3、`.gbrjob` 清单 | **可直接采用**解析器思路，自写 zip/BOM/CPL 交叉检查 |
| 第 2 步 | M2 BOM/料号校验 | 开源 + 成熟实践 | kicad-jlcpcb-tools（LCSC API/校验）、yaqwsx/jlcparts（本地件库）、AVL/候选打分 | **需适配后采用**（逻辑与数据源可借用，调用仍走 LCEDA `lib_Device`） |
| 第 3 步 | M4 规则化布局 | 成熟理论/工程规则 | 约束驱动布局 + 模拟退火/力导向；IPC-2221/2222 布局规范；ALIGN/DREAMPlace 仅参考 | **成熟方法可直接采用**（规则化 + LCEDA 自动布局） |
| 第 3 步 | M6 布线重试 | 开源 + 成熟理论 | freerouting（net class/规则/rip-up）、PathFinder 协商拥塞/拆线重布、IPC-2152 | **理论可直接采用**；freerouting 需适配（LCEDA 格式不同） |
| 第 4 步 | M5 铺铜/丝印 | 成熟理论 + 开源几何库 | KiCad ZONE_FILLER/泪滴/丝印裁剪（参考）、Clipper2 多边形布尔、IPC-2221 热焊盘 | **理论可直接采用**；依赖探测 LCEDA 铺铜/丝印 API |
| 第 5 步 | M7 设计层硬约束 | 开源 + 成熟理论 | AnalogCoder（AAAI 2025，开源）、gm/ID 方法学、降额/基础库优先、LLM+BO sizing 论文 | **AnalogCoder 可参考/部分采用**；gm/ID 与降额规则可直接采用；论文仅参考 |
| 第 6 步 | M8 回归与度量 | 成熟方法 + 开源 | pytest/CI、固定回归集与一次通过率指标；AICircuit/OCB/AnalogPortBench 仅参考 | **方法可直接采用**，领域 benchmark 仅参考任务设计 |
| 第 6 步 | M9 多模型矩阵 | 开源 + 成熟方法 | promptfoo（多模型同 prompt 对比）、lm-evaluation-harness、配对检验 | **promptfoo 可直接采用**；lm-eval-harness 仅参考 |

---

## 第 1 步：M1 下单前 DFM 自检 + M3 制造文件一致性校验

### M1 下单前 DFM 自检

**① 开源方案（有，但都不是 LCEDA 原生）**
- **KiCad 8 自定义设计规则 + `kicad-cli pcb drc`**：KiCad 8 支持 `.kicad_dru` 自定义规则并无头运行 DRC；社区仓库 **Cimos/KiCad-CustomDesignRules**（<https://github.com/Cimos/KiCad-CustomDesignRules>）已把 **JLCPCB / PCBWay 的工艺能力**写成可直接加载的规则集（线宽线距、孔径、板边间距等）。
  - 采用结论：**规则阈值与检查项可直接采用（需适配）**——不能直接跑在 LCEDA `.eprj3` 上，但把规则集翻译成我们 `dfm.py` 的 JSON 规则即可。
- **tracespace**（<https://github.com/tracespace/tracespace>）：开源 Gerber/钻孔解析 + SVG 渲染（JS），可用于解析 Gerber zip 验证层完整性与内容；**可直接采用/参考**。
- **gerbv**（<http://gerbv.geda-project.org/>）：开源 Gerber（RS-274X）/Excellon 钻孔/CSV 拾放查看器；适合人工抽检或命令行批处理核对，**参考/可直接采用**。
- **InteractiveHtmlBom**（<https://github.com/openscopeproject/InteractiveHtmlBom/wiki>）：通过 pcbnew 绑定读焊盘/丝印/封装几何做交互式装配图——其「从 PCB 几何读焊盘与丝印关系」的思路可参考，不能直接用于 LCEDA。
- 商用参照：PentaLogix Smart DFM（非开源）——说明「DFM 检查」是成熟产品形态，但无可直接嵌入的开源全功能 DFM 引擎；**结论：需要自写 `dfm.py`，但检查项与阈值全部有现成来源**。

**② 成熟理论/标准（有，且是规则的主要依据）**
- **IPC-2221**（通用印制板设计）、**IPC-2222**（刚性有机印制板详细设计：导体/孔/焊盘尺寸关系）、**IPC-A-600**（印制板可接受性）、**IPC-6012**（刚性板鉴定）、**IPC-7351**（焊盘/封装图形）、**IPC-2152**（载流与线宽）；
- 板厂工艺能力表（嘉立创/PCBWay 的最小线宽线距、最小孔径、板边间距、板厚/层数）作为可配置阈值；
- **可直接采用**：把这些标准与板厂能力表映射成 `dfm.py` 规则（如 6/6 mil 线宽线距、0.3 mm 最小钻孔、板边 0.3–0.5 mm 器件/铜皮间距、丝印不压焊盘、GND 铺铜/热焊盘等）。

**③ 前沿论文（有，但当前阶段收益低）**
- DFM 驱动的布线/良率优化、可制造性机器学习预测等方向存在，但对当前 1–2 层小板、以规则检查为主的场景**仅参考**，不必等待论文落地。

**M1 结论**：来源 = **开源（KiCad 自定义规则集 / tracespace / gerbv）+ 成熟标准（IPC 系列 + 板厂能力）**；规则与文件层检查**可直接采用**，几何层优先继续用 LCEDA 原生 DRC，缺口项（丝印、板边、线宽、孔径）通过探测 LCEDA API + 规则阈值补齐。

### M3 制造文件一致性校验

**① 开源方案（有）**
- **tracespace** / **gerbv**：解析 Gerber/Excellon/拾放文件，做层存在性、非空、可解析校验；
- **KiCad Gerber Job 文件（`.gbrjob`）**：记录层叠与输出文件清单的结构可借鉴为 `fab_manifest.json` 的校验清单；
- **kicad-jlcpcb-tools**（<https://github.com/Bouni/kicad-jlcpcb-tools>）：生成 JLCPCB BOM + CPL 并按平台要求校验字段（位号、封装、料号）——流程与字段规则**可直接参考**。
- 采用结论：**解析器与清单结构可直接采用/参考**；BOM↔CPL 位号集合比对、netlist 与设计器件数比对是纯确定性代码，自写即可。

**② 成熟理论/标准**
- **Gerber X2/X3**（Ucamco：X2 带层属性、X3 带组装信息）、**IPC-2581** / **ODB++**（制造数据交换标准）——层语义与文件组织依据，**可直接采用**（至少按层类型清单校验）。

**③ 前沿论文**：无必要，属工程校验问题。

**M3 结论**：来源 = **开源（tracespace/gerbv/kicad-jlcpcb-tools）+ 标准（Gerber X2/X3、IPC-2581）**；**可直接采用**。

---

## 第 2 步：M2 BOM 与立创料号校验

**① 开源方案（有，需适配）**
- **Bouni/kicad-jlcpcb-tools**（<https://github.com/Bouni/kicad-jlcpcb-tools>）：KiCad 插件，支持从插件直接分配 LCSC 料号、查询 JLCPCB 元件库、生成 BOM+CPL；内含 `lcsc_api.py`、`lcsc.py`、`jlcpcb` DRC 等模块。**校验逻辑、字段映射、LCSC 查询方式可直接参考/适配**（KiCad 插件不能直接调用，但数据源与流程可移植）。
- **yaqwsx/jlcparts**（<https://github.com/yaqwsx/jlcparts>，搜索结果指向 gitcode 镜像）：抓取 JLCPCB/LCSC 数据构建本地 SQLite 元件库（含库存、价格、基础库标记等），可离线查询与筛选；**需适配后采用**（可作为本地件库/兜底校验，避免每次依赖 LCEDA 搜索）。
- **LCEDA 原生 API**：`lib_Device.getByLcscIds / search`（项目已用）——首选校验源：验证 LLM 直接给出的 `lcsc` 是否存在、封装是否匹配、型号/描述是否完整。**可直接采用**。
- 采用结论：**以 LCEDA 原生 API 为主校验 + kicad-jlcpcb-tools 的字段/流程参考 + jlcparts 作离线库存/基础库数据源**。

**② 成熟理论/实践（有）**
- **AVL（Approved Vendor List）/ 替代料管理**、**基础库优先与 SMT 换料成本模型**、**首件检验 FAI** 等制造物料管理实践；
- 候选打分可用多目标加权/词典序（封装匹配 > 基础库/库存 > 价格 > 生命周期），属于成熟工程方法，**可直接采用**。

**③ 前沿论文**：LLM 器件推荐/检索增强选料有研究，但当前校验只需「存在性 + 封装匹配 + 库存/基础库」，**无需论文**。

**M2 结论**：来源 = **开源（kicad-jlcpcb-tools / jlcparts）+ 成熟实践（AVL、打分）**；**需适配后采用**，核心校验调用 LCEDA API。

---

## 第 3 步：M4 规则化布局 + M6 布线重试

### M4 规则化布局

**① 开源方案（有，但多为 IC 版图/数字布局，PCB 级可直接用的少）**
- **ALIGN**（<https://github.com/ALIGN-analoglayout/ALIGN-public>，DARPA IDEA 资助，UMN/TAMU/Intel）：开源模拟电路自动版图生成器（SPICE 网表 → GDSII），强项是模拟 IC 的对称/匹配约束驱动布局；面向 IC 版图而非 PCB，**仅参考**（其约束驱动/对称约束思想可借鉴）。
- **DREAMPlace**（<https://github.com/limbo018/DREAMPlace>，GPU 加速 VLSI 布局，PyTorch）、**RePlAce**（OpenROAD 生态）：解析式布局 + 密度惩罚，面向数字芯片宏单元，**仅参考**（尺度、约束、输出格式均不匹配 PCB）。
- **freerouting**（<https://github.com/freerouting/freerouting>）：开源 PCB 自动布线器（DSN/SES，支持 net class/规则），只管布线不管布局；布线部分见 M6。
- **InteractiveHtmlBom**：可读取封装/焊盘几何，参考其数据读取思路。
- 结论：**没有可直接用于 LCEDA 的规则化 PCB 布局开源器**；需在现有 `pcb_auto.js`（LCEDA 自动布局 + spread）之上写规则约束层。

**② 成熟理论/工程规则（有，可直接采用）**
- **约束驱动布局（constraint-driven placement）**：先固定关键器件（连接器靠板边、去耦电容靠近 IC 电源脚、晶振靠近芯片、测试点可及），再对剩余器件做自动布局/模拟退火/力导向微调；
- **模拟退火（Simulated Annealing）**、**力导向/二次布局**是 PCB 布局经典方法（Kirkpatrick 1983 起），在小规模板上足够；
- **IPC-2221/2222** 的布局与孔连接规范（去耦、热设计、器件间距）、DFA 可装配性规则（器件间距、极性方向一致、连接器朝向、留安装孔）；
- **可直接采用**：按网表识别跨接 VCC–GND 的电容 → 约束到对应 IC 电源脚邻域；连接器靠边；布局后统一旋转 0°/90°；可选锁定关键器件位置（模板复用）。

**③ 前沿论文（仅参考）**
- 模拟版图自动化：ALIGN、MAGICAL、LAYGO2/BAG2 等；RL/学习型 PCB 布局（Cadence 等研究报道）；对当前 1–2 层小板，**落地成本高，仅参考**。

**M4 结论**：来源 = **成熟理论/工程规则（约束驱动 + 经典布局 + IPC/DFA 规则）**；**可直接采用**（实现为布局后处理规则，不必引入重型布局器）。

### M6 布线规则与重试策略

**① 开源方案（有）**
- **freerouting**（<https://github.com/freerouting/freerouting>）：成熟开源 PCB 自动布线器，支持 `.rules`/net classes（clearance classes、trace width、via diameter）、45° 走线、拆线重布（rip-up & reroute）；通过 DSN/SES 与其他工具交换。**需适配**：LCEDA 工程格式不同，不能直接替换现有 `startAutoRouting`，但可借鉴其 net class/规则模型；若未来支持 KiCad 工程可直接采用。
- **OpenROAD TritonRoute**（<https://github.com/The-OpenROAD-Project/TritonRoute>，UCSD 详细布线器）、**CUGR**（ISPD 2019 全局布线器）：数字 IC 布线算法，**仅参考**（思想：协商拥塞、拆线重布、层分配）。
- 结论：**PCB 级可直接采用的现成开源布线器只有 freerouting，且需格式适配**；当前优先扩展 LCEDA 原生 `startAutoRouting` 的规则与重试策略。

**② 成熟理论（有，可直接采用）**
- **Rip-up and Retry / 协商拥塞布线（PathFinder，McMurchie & Ebeling，FPGA 1995）**：多轮拆线重布 + 对拥塞/违规网络加权惩罚，是「DRC 违规驱动重试」的理论依据；
- **迷宫布线（Lee/A*）、Steiner 树、网络排序（net ordering）**：电源/关键网络先布、短网络优先等；
- **IPC-2152** 载流线宽、**IPC-2221** 间距、板厂最小线宽/线距/孔径规则；
- **可直接采用**：net class（电源/地加粗、信号默认）、过孔统一规格、`spread × 布线参数` 多组尝试、按 DRC 违规类型局部修复（板边不足→移器件/扩板框；线距不足→提高 clearance 重布）、按违规数保留最优结果。

**③ 前沿论文（仅参考）**
- RL/世界模型 + freerouting 的 PCB 自动布线（2025–2026 预印本）、**CADET**（<https://arxiv.org/abs/2611.16913>，PCB 布线实例与可执行演示数据集）——当前规模下规则+多试更稳定，**仅参考**。

**M6 结论**：来源 = **成熟理论（拆线重布/协商拥塞/net class/IPC-2152）+ 开源（freerouting 参考/未来适配）**；**理论可直接采用**。

---

## 第 4 步：M5 铺铜 + 丝印避让

**① 开源方案（有，但针对 KiCad，不能直接调 LCEDA）**
- **KiCad**（GPL 开源）：`ZONE_FILLER` 铺铜、泪滴（teardrop）、丝印被阻焊裁剪（remove silkscreen clipped by solder mask）等均为成熟实现；**仅参考其规则与行为**（如热焊盘连接、孤岛移除、丝印裁剪策略）。
- **kicad_scripts/teardrops**（<https://github.com/NilujePerchut/kicad_scripts/tree/master/teardrops>）：基于 zone 实现泪滴，**参考**。
- **Clipper2** 等开源多边形布尔/偏移库：若需在 Python 侧做铺铜/避让/泪滴几何计算，**可直接采用**。
- 关键前提：LCEDA 铺铜、丝印位号移动/裁剪 API 需先探测（`pcb_Primitive*` / 铺铜相关接口），再决定「调用 LCEDA 原生」还是「Python 侧几何计算 + 回写」。

**② 成熟理论/规范（有，可直接采用）**
- **IPC-2221** 热 relief（热焊盘）与铺铜设计、**IPC-2152** 载流；
- 丝印规则：位号不压焊盘/过孔、距板边 ≥0.3 mm、字高/线宽下限、方向一致（板厂规范）；
- 铺铜规则：GND 铺铜、孤岛移除、热焊盘连接、铜皮距板边/走线间距；
- **可直接采用**为规则清单。

**③ 前沿论文**：铺铜/泪滴属成熟计算几何与 EDA 功能，无必要追论文。

**M5 结论**：来源 = **成熟理论/规范（IPC 热焊盘/丝印规则）+ 开源几何库（Clipper2）**；**可直接采用**，KiCad 实现仅参考，落地依赖 LCEDA API 探测。

---

## 第 5 步：M7 设计层硬约束

**① 开源方案（有，高度相关）**
- **AnalogCoder**（<https://github.com/laiyao1/AnalogCoder>，AAAI 2025 Oral，论文 <https://arxiv.org/pdf/2405.14918v2>）：training-free LLM agent 通过生成 Python 代码设计模拟电路，包含 **feedback-enhanced design flow（仿真反馈自纠正）+ 领域提示工程 + 可复用电路库**——与我们「LLM 设计 → ngspice 迭代 → 达标」高度同构，**可直接参考其反馈流程、提示结构与电路库组织（需适配到我们的 spec 格式）**。
- **AnalogCoder-Pro**（<https://arxiv.org/pdf/2508.02518>）：多模态 LLM 端到端模拟电路生成与优化，**仅参考**。
- **ngspice**（已用）、**SciPy/Optuna**（参数优化，已有 optimize.py）、**gm/ID 查表/设计辅助工具**（如 ADT，<https://adt.master-micro.com/>，需核实许可）——参数整定与选型可参考。
- 结论：**AnalogCoder 可直接参考/部分采用**；其余为已有或参考。

**② 成熟理论（有，可直接采用）**
- **gm/ID 设计方法学**（Silveira 等 1996；《Systematic Design of Analog CMOS Circuits》2017）：用 gm/ID 查表做尺寸/功耗/带宽折衷——可作为 LLM 提示与约束校验的理论依据；
- **器件降额（derating）**、**基础库/常用封装优先**、**成本与面积预算**、**多目标优化（Pareto）**、**AVL/替代料**——成熟工程规则，直接写进提示词与 `_sanitize` 校验。

**③ 前沿论文（仅参考）**
- LLM + 贝叶斯优化做模拟电路 sizing（<https://arxiv.org/pdf/2612.19229>，用 gm/ID 一阶公式估范围再 BO）；
- LLM-based agent 做 AMS sizing（<https://arxiv.org/abs/2509.25510>）；
- AnalogTester（ISEDA 2025，LLM 生成模拟 testbench）——后续扩展自动 testbench/多目标 sizing 时**仅参考**。

**M7 结论**：来源 = **开源（AnalogCoder）+ 成熟理论（gm/ID、降额、基础库优先、成本模型）**；规则可直接采用，AnalogCoder 参考其反馈流程；论文仅参考。

---

## 第 6 步：M8 回归集与指标看板 + M9 多模型矩阵

### M8 制造包回归集与指标看板

**① 开源方案（有）**
- **pytest / pytest-html**、**GitHub Actions**：回归执行与报告（项目现用 unittest，可共存/迁移）；**可直接采用**。
- 实验/指标跟踪：**MLflow / W&B** 对本地小项目偏重，**参考**（自写 `runs/regression/summary.json` + Markdown 表更轻）。
- 领域 benchmark 开源：**AICircuit**（可复用电路模板生成数据）、**Open Circuit Benchmark (OCB)**（1000+ OPA/LNA 网表与仿真）、**CIRCUIT benchmark**（500+ 模拟设计问题）、**AnalogPortBench**（<https://arxiv.org/abs/2610.33088>，54 个跨工艺 porting 任务）——面向网表/设计问答或 IC porting，**仅参考其任务设计与指标**；我们的回归集应面向「自然语言 → 可制造制造包」，需自建 8–10 条需求。
- 结论：**pytest + CI 可直接采用；领域 benchmark 仅参考**。

**② 成熟理论（有，可直接采用）**
- 基准测试方法学（固定语料、可复现环境、pass@k/一次通过率、失败分类）、统计过程控制/良率统计、回归测试 golden set；
- **可直接采用**为指标定义（一次通过率、DRC 0 违规率、自检通过率、BOM 完整率、端到端耗时）。

**③ 前沿论文**：如 AnalogPortBench 等仅参考任务设计，不必直接复用。

**M8 结论**：来源 = **成熟方法 + 开源（pytest/CI）**；**可直接采用**，自建回归集。

### M9 多模型矩阵（用户负责）

**① 开源方案（有）**
- **promptfoo**：多 provider 同 prompt 对比、YAML 配置、断言与报告——**可直接采用**（最适合评估同一需求下不同模型的设计一次通过率/输出规范性）。
- **EleutherAI/lm-evaluation-harness**（<https://github.com/EleutherAI/lm-evaluation-harness>）、**HELM**、**OpenCompass**：偏学术基准，需自定义任务适配，**仅参考**。
- 结论：**promptfoo 可直接采用**。

**② 成熟理论**：A/B 配对对比、显著性检验、固定 rubric/盲评——**可直接采用**。

**M9 结论**：来源 = **开源（promptfoo）+ 成熟评测方法**；**可直接采用**。

---

## 落地建议（与路线图对齐）

1. **第 1 步**：自写 `dfm.py`，规则阈值直接移植 **KiCad-CustomDesignRules（JLCPCB/PCBWay）+ IPC-2221/2222 + 嘉立创能力表**；Gerber 检查用 **tracespace/gerbv** 思路（或纯 Python zip 解析）；M3 做 BOM↔CPL↔netlist 集合校验。
2. **第 2 步**：LCEDA `getByLcscIds` 校验 LLM 料号 + 参考 **kicad-jlcpcb-tools** 的字段/流程；可选接入 **jlcparts** 本地库做库存/基础库标记。
3. **第 3 步**：**约束驱动布局规则 + 经典退火/力导向**；布线采用 **PathFinder 式拆线重布 + net class + 违规驱动重试**；**freerouting** 留作未来适配选项。
4. **第 4 步**：按 IPC 热焊盘/丝印规则 + **Clipper2** 几何库实现，先探测 LCEDA 铺铜/丝印 API。
5. **第 5 步**：把 **gm/ID、降额、基础库优先、成本/面积预算** 写成硬约束；参考 **AnalogCoder** 的反馈设计流程；论文仅作扩展。
6. **第 6 步**：**pytest + CI** 建 8–10 条需求回归集与指标表；多模型用 **promptfoo** 做同题对比。
