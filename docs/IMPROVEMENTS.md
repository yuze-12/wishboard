# 可制造性提升报告与分步路线图

> 项目：愿成板（WishBoard，工程名 `lceda-sim-agent`） ｜ 版本基线：v0.9.0（2026-12-29）
> 范围：从「自然语言 → 可制造 PCB 制造包」全链路中，**下单前**还能提升可制造性（DFM）、可装配性（DFA）、物料可采购性（BOM）与交付可信度的全部改进点。
> 结论先行：**模型只决定设计层上限；可制造性的大头在确定性规则、布局布线策略与下单前检查器**，下面按 P0 / P1 / P2 分步落地。

---

## 1. 现状基线（已打通并实测）

| 环节 | 现状 | 关键实现 |
|---|---|---|
| 自然语言 → 设计 | LLM 自由设计任意模拟电路（无拓扑白名单），可内联 SPICE `.subckt`；命中模板缓存 0.3 s 复用 / 基于模板改写 | `designflow.py`、`template_cache.py` |
| 仿真迭代 | 合成网表上 ngspice AC/TRAN 迭代（`max_iter=4`），不达标带诊断提示反馈给 LLM | `designflow.py`、`simrun.py`、`models.py` |
| 真实建图 | 立创EDA 放置器件、连线、NC、ERC、导出网表/BOM，并在真实网表上复验 | `designflow.build_case_project`、`js/place_components.js`、`wire_nets.js`、`check_erc.js` |
| 审批门 | 用户确认设计可用 → 自动提炼模板缓存 → 回写/复验/PCB | `agentflow.run_agent / resume_agent` |
| 自动配封装 | 无封装器件按位号+值+封装线索匹配立创器件，校验焊盘号覆盖引脚号；配不上**停止出板并点名**，支持 `footprint_map` 人工指定料号；改图前备份工程 | `js/sch_footprint.js`、`pcb.pcb_from_project` |
| PCB 出板 | 同步原理图 → LCEDA 自动布局 → 质心扩散（`spread`）→ 器件包围盒定板框 → 自动布线（clearance/padClearance 10、edge 12 mil）→ DRC；DRC 失败自动 `spread×1.6` 重试一次 | `js/pcb_auto.js`、`js/pcb_route.js` |
| 制造包 | 归档 `runs/agent/<run_id>/fab/` 并打 zip：Gerber zip、BOM.xlsx、positions.csv、pcb.png、netlist.net、schematic.png、report.md、pcb.json、制造说明.txt、fab_manifest.json；报告第 8 节列清单表；Web 8 个下载链接 | `pcb.pack_fab / attach_fab_report`、`report.py`、`web/server.py` |

**已实测样例**（`agent_20261229_001441`，单电源 5V NE5532 反相放大 -4）：9 器件、24.2×15.1 mm、DRC 0 违规、制造包 8 文件 233 KB、BOM 6 行全部带立创料号、8 个下载链接 200。

---

## 2. 差距分析（按层）

| 层 | 现在做到 | 缺口 / 风险 | 靠模型能解决吗 |
|---|---|---|---|
| **G1 下单前 DFM 预检** | 只有 LCEDA DRC（0 违规） | 无丝印压焊盘/板边间距/线宽线距/孔径/阻焊桥/铺铜/安装孔/拼板检查；DRC 通过 ≠ 下单页 DFM 通过 | ❌ 无关 |
| **G2 BOM 与料号** | BOM 从 PCB 导出，行内有立创编号 | LLM 直接给的 `lcsc` 不校验是否存在/封装是否一致；不区分基础库/扩展库、不查库存与替代料；`_pick_candidate` 只取第一个「带封装」候选；BOM 与设计 parts、贴片坐标未交叉校验 | 部分（选料偏好），校验靠规则 |
| **G3 布局** | LCEDA 自动布局 + 质心均匀扩散 | 无规则布局：去耦电容不保证靠近 IC 电源脚、连接器不保证靠板边、无安装孔/测试点、器件旋转不面向贴片、间距靠 DRC 事后发现 | ❌ 基本无关 |
| **G4 布线** | 自动布线 + 默认规则 + 一次 `spread×1.6` 重试 | 线宽统一（电源/地未加粗）、无 GND 铺铜、无按违规类型修复、无关键网络优先、过孔尺寸/数量未约束、无泪滴 | ❌ 基本无关 |
| **G5 制造文件一致性** | 导出并打包 | 不检查 Gerber 层是否齐全/非空、钻孔文件是否存在、贴片坐标与 BOM 位号是否一致、坐标单位/原点、贴片方向；默认不导 3D STEP | ❌ 无关 |
| **G6 设计层约束** | 仿真指标约束 + 常用值提示词 | 无成本/面积预算、无「优先基础库/常用封装（0603/0805）」硬约束、custom 内联模型器件可能无真实立创料号、无降额/功耗/热检查、仅 AC/TRAN | ✅ 影响最大 |
| **G7 回归与度量** | 流程单测 + 个别实时用例 | 没有「多电路制造包回归集」与一次通过率/DFM 通过率指标，无法量化提升 | ❌ 无关 |
| **G8 界面与门禁** | 审批门、历史、下载 | 无「下单前自检」徽标与清单卡片；无 BOM/坐标预览；无版本间差异对比 | ❌ 无关 |

---

## 3. 提升项清单（按优先级）

### P0 —— 下单前就能堵住的坑（纯确定性，建议先做）

**M1 下单前 DFM 自检清单**（预计改动：`pcb.py` 新增 `dfm.py`、`report.py`、`web/app.js`、`web/index.html`）
- 检查项（先做能从现有数据/API 拿到的）：
  1. 板框存在且闭合、板框尺寸 ≥ 工艺下限（默认 20×15 mm，可配置）；
  2. 器件/焊盘到板边最小距离（现有 `pcb_auto` 的 bbox + `margin_mil` 可算；更精确需探测焊盘 API）；
  3. 线宽/线距/过孔孔径/环宽与目标工艺能力对比（探测 `pcb_Primitive` 导线/过孔读取 API，读不到时降级为 DRC 结果）；
  4. Gerber zip 完整性：必需层（顶/底铜、阻焊、丝印、板框、钻孔）是否齐全且非空；
  5. 贴片坐标 vs BOM 位号一一对应、数量一致、单位/原点标注；
  6. BOM 每行必须有位号/值/封装/立创料号；
  7. 未铺铜、无安装孔、单/双面、板厚等「工艺假设」显式写入风险项。
- 产出：`runs/agent/<run_id>/fab/dfm_report.json` + 报告新增「## 9. 下单前自检」表（✅通过 / ⚠️提醒 / ❌阻断）+ 制造包内 `dfm_report.md`；Web 步骤/指标区显示「下单前自检：N 通过 / M 提醒 / K 阻断」。
- 验收：对 `agent_20261229_001441` 重跑生成自检报告，至少能正确报出 Gerber 层齐全、BOM 完整、贴片坐标一致，并对未铺铜/无安装孔给出提醒；新增单测覆盖通过/提醒/阻断三种情况。

**M2 BOM 与立创料号校验**（`designflow.py`、`pcb.py`、`report.py`）
- LLM 直接给出的 `lcsc` 必须经 `lib_Device.getByLcscIds` 校验存在、封装匹配、有型号；不存在则回退搜索并记录替换；
- 候选打分加入「基础库优先 / 常用封装优先（0603/0805）/ 有库存优先（API 可取时）」；
- 记录每个器件的料号来源（LLM 给定 / 搜索匹配 / 内置），BOM 导出后与设计 parts 交叉校验，缺料号或缺失行标为阻断项；
- 验收：故意给一个不存在的 LCSC 编号，流程能自动回退搜索并标注替换；BOM 校验 0 缺失。

**M3 制造文件一致性校验**（`pcb.py::pack_fab`）
- 解压检查 Gerber zip 条目；BOM 行位号集合 == positions.csv 位号集合；netlist.net 非空且与设计器件数一致；文件大小非 0；
- 结果写入 `fab_manifest.json` 的 `checks` 字段与 `dfm_report.json`；
- 验收：单测构造缺层/位号不一致的假数据能报错；真实样例全部通过。

### P1 —— 布局、丝印、铺铜、布线策略（1 周量级）

**M4 规则化布局**（`js/pcb_auto.js` 扩展或新增 `js/pcb_layout_rules.js`）
- 去耦电容按网表识别（跨接 VCC-GND 的 C）靠近对应 IC 电源脚；
- 连接器（J1/J2…）靠板边并朝外；预留安装孔（可选参数 `mounting_holes`）；
- 布局后统一器件旋转到 0°/90° 便于贴片；可选锁定位置（模板复用）；
- 验收：样例板上去耦电容到 IC 电源脚距离 < 阈值；连接器到板边距离 < 2 mm；DRC 仍为 0。

**M5 铺铜与丝印**（探测 LCEDA API：铺铜、丝印位号移动）
- GND 网络铺铜 + 热焊盘；丝印位号自动避让焊盘/板边（或在 DRC 报丝印违规时自动挪位）；
- 验收：铺铜后 DRC 0 违规、GND 连通；丝印不再压焊盘。

**M6 布线规则与重试策略**（`js/pcb_route.js`、`pcb.py`）
- 网络分类：电源/地加粗（如 20–30 mil），信号默认 10 mil；过孔统一规格；
- 多次尝试矩阵：`spread ∈ {1.2, 1.6, 2.0}` × 布局/布线参数，按 DRC 违规数取最优并保留；
- 按违规类型局部修复（如板边间距不足 → 移器件/改板框；线距不足 → 提高 clearance 重布）；
- 验收：样例板在固定随机性下 DRC 0 违规；对一个人为制造 DRC 失败的场景，重试矩阵能收敛到 0 或明确报告剩余违规。

### P2 —— 设计层、体系与度量

**M7 设计层硬约束**（`designflow.py` 提示词 + `resolve_parts` + `_sanitize`）
- 默认只用基础库/常用封装（0603/0805），用户明确要求才用 0402；成本/面积预算作为约束；
- custom 内联模型器件必须同时给出可购买的立创料号，否则在设计阶段提示；
- 可选扩展分析（DC 工作点/噪声/温度/功耗估算）；功率降额检查；
- 验收：同一需求下设计输出 100% 使用基础库或明确标注扩展库；无料号器件在报告中标红。

**M8 制造包回归集与指标看板**（`tests/`、`scripts/`）
- 准备 8–10 个不同电路需求（放大/滤波/单电源/比较器/电源等），脚本一键跑全链路并统计：
  - 设计一次通过率、迭代轮数、仿真耗时；
  - PCB DRC 0 违规率、下单前自检通过率、制造包完整率、端到端耗时；
- 结果输出 `runs/regression/summary.json` + 简单 Markdown 表；
- 验收：至少 5 条需求跑通并产出指标表。

**M9 多模型矩阵**（用户负责，本报告只列接口）
- 在 `docs/MODEL_MATRIX.md` 中按「设计一次通过率 / 迭代轮数 / 器件规范性 / 成本」评估不同模型，只影响 G6 设计层。

---

## 4. 推荐分步实施顺序

| 步骤 | 内容 | 依赖 | 预计工作量 |
|---|---|---|---|
| 第 1 步 | **M1 下单前 DFM 自检清单** + **M3 制造文件一致性校验**（先做可确定判定的项） | 无 | 小–中 |
| 第 2 步 | **M2 BOM/料号校验**（含 LCSC 存在性/封装匹配/候选打分） | 无 | 小 |
| 第 3 步 | **M4 规则化布局** + **M6 布线重试矩阵** | 需先探测布局/布线 API 可用字段 | 中 |
| 第 4 步 | **M5 铺铜 + 丝印避让** | 探测铺铜/丝印 API | 中 |
| 第 5 步 | **M7 设计层硬约束** | 可并行，用户侧多模型一起做 | 中 |
| 第 6 步 | **M8 回归集与指标看板** | 前面几项落地后才有意义 | 中 |

**每一步的完成标准**：代码 + 单测 + 对真实样例重跑验证 + 更新 `docs/PROGRESS.md` 与制造包/报告输出。

---

## 5. 度量指标（建议固定下来）

- 设计一次通过率（不迭代或 ≤1 轮达标占比）
- PCB DRC 0 违规率
- 下单前自检通过率（阻断项为 0 的占比；提醒项平均数量）
- BOM 料号完整率（每行都有有效立创料号）
- 制造包完整率（Gerber 层齐全、BOM/坐标/网表/报告齐全且一致）
- 端到端耗时（需求 → 制造包）
- 目标：回归集上「自检阻断项为 0」达到 100%，提醒项逐步清零。

---

## 6. 下一步

从 **第 1 步：M1 下单前 DFM 自检 + M3 制造文件一致性校验** 开始：
- 先探测 LCEDA API 能读取到的 PCB 几何数据（导线线宽、过孔孔径、焊盘/丝印位置），把可确定判定的检查项做成 `dfm.py`；
- 输出 `dfm_report.json`、报告第 9 节与 Web 徽标；
- 用 `agent_20261229_001441` 真实样例验证，再补单测。

---

## 7. 实施进展（2026-12-29，v0.9.1）

| 项 | 状态 | 落地内容 | 限制 / 说明 |
|---|---|---|---|
| M1 下单前 DFM 自检 | ✅ 已完成 | `dfm.py` + `js/pcb_inspect.js`：DRC、板框尺寸、最小线宽、过孔孔径/环宽、插件孔径、铜皮/焊盘到板边距离、贴片角度、GND 铺铜、安装孔、丝印说明、工艺假设；输出 `fab/dfm_report.{json,md}`、报告第 9 节、Web「下单前自检」卡片、制造包内同步 | 丝印位号由封装库随器件绘制，API 不暴露独立文字图元，无法自动检测压焊盘（列为 info 提醒人工复核）；LCEDA `pcb_Dfm` 接口仅私有化构建可用，故采用自研确定性规则 |
| M3 制造文件一致性校验 | ✅ 已完成 | Gerber zip 层完整性（GTL/GBL/GTS/GBS/GTO/GKO/DRL）、BOM.xlsx 逐行位号/封装/立创料号、positions.csv（UTF-16 tab）坐标数值、BOM↔坐标位号一一对应、netlist 器件块数 | — |
| M2 BOM/料号校验 | ✅ 已完成 | `js/probe_lcsc.js` 校验 LLM 给定 LCSC 存在性与封装（无效自动回退搜索并记录）；候选打分加入封装匹配/基础库/常用封装/关键词；`build_case_project` 导出 BOM 后校验缺料号行；器件记录 `lcsc_source` | 库存/价格未查（LCEDA 库搜索未返回库存字段），基础库标记依赖 `JLCPCB Part Class` |
| M4 规则化布局 | ✅ 已完成（12-29 补齐） | `js/pcb_auto.js`：① 去耦/旁路电容按网表识别（GND + 电源/偏置网络）并移到对应 IC 电源脚所在侧、避开其它器件与 IC 本体（实测 C1/C3 移到 U1 旁）；② 连接器（J/CN/CON/XP/HDR/XJ/P*）移到最近的板边并避让；③ `locked` 支持复用已验证布局（`cases/<case>/layout.json`）；④ `js/pcb_mounting_holes.js` 空闲板角加 NPTH 安装孔（3.0 mm、内缩 2.5 mm），DRC 失败回滚；⑤ **连接器朝外旋转**：按焊盘行轴向（spanX/spanY）与目标板边方向（左右边→行沿 y、上下边→行沿 x）决定是否 +90°，`moved_connectors[]` 记录 `side/rotated/rotation`；⑥ **小板安装孔避让**：角落被占时依次缩进深 → 沿相邻边滑动（≤30% 边长）→ 缩孔 3.0→2.5→2.2 mm，已有孔计入 `max_holes`，全失败记 `skipped`（Node mock 5 场景验证：空闲 4 角 / 角落被占滑动 / 整段被占跳过 / 已有 1 孔只补 3 个 / DRC 失败回滚）；⑦ **模板布局字段**：模板保存 `layout:{positions,board}`（`template_cache.update_layout`），`agentflow.do_pcb` 在本地无 `layout.json` 时用模板 layout 过滤当前器件作锁定位置（`layout_locked_from=template`），PCB 成功后回写模板 | 连接器旋转只做了代码审查 + Node 语法检查，auto 案例都没有连接器，未实机回归；安装孔避让分支为 Node mock 验证（live 项目都已带 2 孔，进入“已存在”分支） |
| M5 铺铜 / 丝印 | ✅ 已完成（12-29） | **铺铜**：LCEDA 自带 rebuild 在 headless 下不出铜 → 自研 `pour.py`（shapely 用板框减其它网铜皮/走线 clearance 0.3mm、板边 0.35mm，产出闭合 'L' 多边形+孔；无 GND 铜时从顶层 GND 走线选 1–2 个缝合过孔）+ `js/pcb_pour.js`（`pcb_PrimitiveFill.create` 实心铜皮 + via，写回后 `pcb_Drc.check`，失败整体回滚）；`pcb_from_project(..., pour=True)` 默认开启，`cli pcb-project --no-pour` 可关；`pcb_inspect.js` 增加 fills；e2e 实测 2 个自动案例：覆盖率 83.4% / 86.9%，DRC 0 违规，Gerber GBL 含铺铜区域 | **丝印**：`silkcheck.py` 纯 Python 解析 Gerber（GTO/GBO 线段+闪点 vs GTS/GBS 阻焊开窗 bbox 容差 0.02mm），`dfm.evaluate` 接入 silkscreen 检查（0 重叠→pass，有重叠→warn，`silk_overlap_fail` 可改 fail）；真实 clean Gerber 0 重叠已验证。丝印仍不自动挪位（封装内图元无坐标 API） |
| M6 布线重试矩阵 | ✅ 已完成（12-29 补电源加粗） | `pcb_from_project` 重试矩阵：`spread×1.35`（带布局规则）→ `spread×1.6`（关闭规则并解除锁定兜底），按 DRC 违规数保留最优；`stages.attempts` 记录每次结果；**电源网络加粗**：`pcb_route.js` 从焊盘网名识别电源网（VCC/VDD/VEE/VBUS/±12V…，排除 GND）并经 `engineConfig.classes`（width 24 mil、neck 10 mil、priority 3）交给极速布线引擎；`pcb.py` 布线后从 inspect 实测线宽写回 `route.power_widths` 并在报告第 8 节标出；e2e 实测 VCC/VEE 实测 24 mil，DRC 0（其中一个案例需重试到 spread 2.16 才收敛） | 设计流程按估算电流（`estimate.rail_currents_a`：运放静态+接轨电阻×1.5）用 IPC-2221 算线宽（ΔT=10°C、1 oz 外层，12–100 mil 钳位）；无估算时回退 24/10 mil（模板缓存复用的旧模板无 `rail_currents_a`，回退 24 mil）；未按瞬态/仿真波形电流算；多层/plane 层未使用 |
| M7 设计层硬约束 | ✅ 已完成（12-29 补降额/成本） | 提示词：优先 0603/0805、复用同料号、精简器件数、custom 必须给可搜索料号、电容带 `rating` 耐压且电源轨电容 ≥2×供电电压；**电阻功率降额**：按封装额定功率表（0603 0.1W、0805 0.125W、1206 0.25W…，`rating` 可覆盖）用 V²/R 估接电源轨电阻的最坏功耗，超过 50% 降额即写入 `design_warnings`，`estimate` 记录 `max_resistor_power_w/_ref`；**BOM 成本估算**：经验单价表（0603 电阻 ~0.01、电容 ~0.02、运放 ~0.5–0.8 元，25V+ 电容 ×1.4）给出 `bom_cost_rmb`，需求中「成本/预算 ≤ N 元」超预算给 warn，报告第 5 节后展示成本估算行；模板复用路径同样带 `estimate`/`design_warnings` | 设计完成后查 JLCPCB/立创实时单价（1–999 档，USD×7.2，缓存 `runs/cache/lcsc_prices.json` 7 天，离线回退经验表），部分料号未命中时混算并注明；不查库存/替代料；模板缓存复用旧模板时沿用旧 estimate 不重查（重新设计时生效）；最坏功耗未考虑分压/限流后真实节点电压（按接轨全电压保守估） |
| M8 回归集与度量 | ✅ 已完成 | `scripts/regression.py`：6 条需求语料，跑全链路统计完成率、设计迭代、PCB DRC、制造包文件数、DFM 通过/提醒/阻断、耗时，输出 `runs/regression/summary.{json,md}`；**全量 6 条已跑通：完成 6/6、PCB DRC 通过 6/6、DFM 无阻断 6/6、平均 157.3 s**（设计迭代 0/3/2/1/3/4；提醒项仅剩 GND 铺铜，两条小板的安装孔因角落被占跳过） | 全量耗时较长，按需 `--only` 分批跑；`--merge` 可只重跑个别用例并合并结果 |
| M9 多模型矩阵 | ✅ 脚手架完成（执行由用户） | 新增 `scripts/model_compare.py` + `config.models.example.json`：同一设计 prompt 在多个 OpenAI 兼容模型上跑 4 条需求，评分 JSON 合法 / schema 合法 / 一次性 ngspice 仿真通过 / 耗时 / token，输出 `runs/model_compare/summary.{json,md}`；`--dry-run` 可先看配置与语料 | 需要你填各模型 key 后运行 |
