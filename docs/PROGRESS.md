# 进度记录（周报）

## W1 · 2026-12-25 ~ 2026-12-31

### 目标（任务书 W1）

立项；新建 GitHub 公开仓库（中文 README 骨架、验收表、话题标签）；`lceda-pro` 桥接打通（open / invoke / 网表导出 / 保存）；建立 3 个 `.eprj3` 案例工程。

### 完成情况

- [x] 项目目录 `lceda-sim-agent/`，`git init`，初始提交（README、LICENSE、.gitignore、docs/TASK.md、docs/ACCEPTANCE.md、docs/PROGRESS.md）。
- [x] `lceda-pro` 桥接 `src/lceda_sim_agent/lceda.py`：
  - 定位 CLI（环境变量 `LCEDA_CLI` → PATH → 常见安装目录）；
  - `open`（headless 默认，不弹窗）、`invoke`（`--code-file` / `--args` / `--timeout`）、`session close --destroy`；
  - 子进程隐藏控制台（`CREATE_NO_WINDOW`），stdout 过滤 Electron `NODE_OPTIONS` 噪音并从首个 `{` 解析 JSON；
  - 高层封装：`activate`（激活原理图页）、`save`、`check`（ERC）、`netlist_text`。
- [x] 编辑器 JS 片段 `src/lceda_sim_agent/js/`：建工程、激活页、放器件（支持多单元）、引脚画短线+网络标签、未用脚 NC、清空图页、ERC、导出网表/BOM、器件搜索（冷启动重试）。
- [x] CLI `python -m lceda_sim_agent doctor | search | build | inspect`。
- [x] 3 个 `.eprj3` 案例工程（真实嘉立创EDA 工程，含原理图、ERC、网表、BOM、工程镜像）：
  - C1 NE5532 两级同相放大（增益 4×，±12 V，47 Ω 隔离 + 10 kΩ 负载）；
  - C2 NE5532 二阶 MFB 带通（f0≈20 kHz、Q≈10、增益≈1）；
  - C3 NE5532 Sallen-Key 二阶低通（fc≈1 kHz，单位增益，容差案例）。
- [x] 冒烟测试 `tests/test_w1.py`（离线校验网表网络/引脚、构建记录、BOM、工程镜像；在线探测 CLI 版本）。

### 验证结果（真实运行，2026-12-25）

| 项 | 结果 |
|---|---|
| CLI 版本 | `JLCEDA Pro 4.1.140.8cc86230` |
| `doctor` | `connected:false`（当前无编辑器窗口，正常） |
| 建工程耗时 | C1 25.3 s（重建）/ 26.6 s（首次）；C2 33.1 s；C3 26.1 s（均含启动 headless 编辑器） |
| C1 | 10 图元、24 连线、网表 9 网络（IN/A1/O1/A2/O2/OUT/VCC/VEE/GND）、ERC 1 条预期警告、BOM 4 行 |
| C2 | 9 图元、19 连线、NC 3、网表 7 网络（IN/A/INV/OUT/VCC/VEE/GND）、ERC 1 条预期警告、BOM 6 行 |
| C3 | 8 图元、17 连线、NC 3、网表 7 网络（IN/N1/N2/OUT/VCC/VEE/GND）、ERC 1 条预期警告、BOM 4 行 |
| 工程镜像 | `cases/<id>/project/` 各 6 个条目（`.eprj3` + `sch/` + `pcb/` + `panel/` + `eprj3-intro.md`），各约 300 KB |

### 踩过的坑与解法（W2 可直接复用）

1. **器件库冷启动未就绪**：`open` 后立即 `lib_Device.search` 报“库列表尚未初始化完成” → `probe_search.js` 内置重试（每次间隔 1.2 s，最多 8 次）。
2. **多单元运放的第二个单元**：NE5532DR 的 `subPartNames = ["NE5532DR.2", "NE5532DR.3"]`，**默认放置的是 `.2`（引脚 1/2/3/8/4）**，第二个单元要传 `subPartName = names[unit-1]`（即 `.3`，引脚 5/6/7）；最初用 `unit-2` 导致放成了两个单元 1（网表出现重复 `U2-1`）。
3. **`createNetLabel` 返回 void**：不能按返回值判断成败；网表里能看到标签已生效。
4. **打开已有工程后必须激活原理图页**：否则 `sch_PrimitiveComponent.getAll()` 报 `DOCUMENT_NOT_ACTIVE`；先 `dmt_Project.waitForReady()` + `dmt_Schematic.getAllSchematicPagesInfo()` + `dmt_EditorControl.openDocument(pageUuid)`。
5. **同名工程无法再次 `createProject`**：`build --rebuild` 改为打开已有工程 → `clear_schematic.js`（删网络标签/导线/器件）→ 重新放置与连线；`dmt_Project.deleteProject` 在 headless 裸会话返回 false，未采用。
6. **单引脚网络 ERC 警告**：`IN` 只有 1 个引脚（外部输入）→ `SHOWDANDLING` 属预期；后续由仿真 spec 的激励源驱动。

### 下周（W2）计划

- 网表解析：Protel2 → 内部电路 IR（器件、引脚、网络、参数值），落 `circuit_ir.json`；
- SPICE 模型库：电阻/电容/电感、独立源（VDC/VSIN）、NE5532 行为级运放（双单元）、二极管/三极管；LCSC 料号 → 模型映射；
- 未识别器件显式告警；C1 网表 → ngspice 网表生成；
- 验收目标：A2（并开始 A3 的仿真运行）。

---

## W2 · 2026-12-25（提前完成）

### 目标（任务书 W2）

网表解析 → 电路 IR；SPICE 模型库与映射；未识别器件告警；C1 网表 → ngspice 网表生成。

### 完成情况

- [x] `src/lceda_sim_agent/netlist.py`：解析 `lceda-pro` 导出的 Protel 2.0 网表（器件块 + 网络段），阻容值解析（`10kΩ→10000`、`100nF→1e-7`、`15.8kΩ→15800`、`10nF→1e-8`）；输出 `circuit_ir.json`。
- [x] `models/opamp.lib`（行为级 `OPAMP_CORE`：单极点 + tanh 压摆 + 摆幅钳位 + 输出电阻 + 失调；`NE5532/TL072/OP07/OPAMP_IDEAL`）与 `models/discrete.lib`（`DIDEAL`、`QNPN`）。
- [x] `src/lceda_sim_agent/models.py`：LCSC / MPN / 封装映射；`C7426`（NE5532DR）→ 双运放（A：1/2/3，B：5/6/7，VCC 8，VEE 4）；未识别器件进 `unmapped` 列表；未接线的单元 B 记 `notes` 并在网表注释说明。
- [x] `src/lceda_sim_agent/spice.py`：IR → ngspice 网表（`GND→0`、VCC/VEE/IN 源、双单元展开 `XU1A`/`XU1B`、R/C 工程记法、AC/TRAN 分析卡、`.include` 模型库）；有未映射器件时抛 `SpiceError`，不静默生成。
- [x] CLI：`ir` / `map` / `spice --analysis ac|tran|--all`；3 个案例生成 `circuit_ir.json`、`mapping.json`、`sim_ac.cir`、`sim_tran.cir`。
- [x] `tests/test_w2.py`（12 项）：值解析、IR 结构、映射计数、未映射告警、C1/C2/C3 网表关键行、生成文件存在。

### 验证结果（真实运行，2026-12-25）

| 项 | 结果 |
|---|---|
| C1 IR / 映射 | 9 器件 / 9 网络；NE5532×1 + R×6 + C×2；未映射 0；生成 `XU1A IN A1 VCC VEE O1 NE5532` 与 `XU1B O1 A2 VCC VEE O2 NE5532` |
| C2 IR / 映射 | 8 器件 / 7 网络；NE5532×1 + R×3 + C×4；未映射 0；单元 B 未接 → `skipped` |
| C3 IR / 映射 | 7 器件 / 7 网络；NE5532×1 + R×2 + C×4；未映射 0；单元 B 未接 → `skipped` |
| ngspice AC 冒烟（C1） | `\|V(OUT)\|` = 3.981 @1 kHz、3.979 @100 kHz、3.775 @1 MHz（手算 4.0×，偏差 0.47%） |
| ngspice AC 冒烟（C2） | 0.879 @20 kHz（基线；W4 优化目标 1.0） |
| ngspice AC 冒烟（C3） | 0.990 @100 Hz、0.504 @1 kHz、0.010 @10 kHz（Q=0.5，f0≈1.007 kHz） |
| 测试 | `tests/test_w2.py` 12 项 OK；`tests/test_w1.py` 7 项 OK |

### 踩过的坑与解法

1. **器件块里 `Relevance` 的值是 `[]`**：按 `[` 切分会把块截断（U1 丢失 `Supplier Part`）→ 改为“整行等于 `[` / `]`”的状态机切块。
2. **最后一个器件块丢失**（C1 的 C2、C2/C3 的 C4）：`text[:text.rfind("]")]` 把最后一个块自己的结束 `]` 切掉了 → 改为 `text[: idx + 1]`。
3. **C3 的 `-3 dB` 不是 `f0`**：单位增益等元件 Sallen-Key 的 Q=0.5，`-3 dB` 在 `0.6436·f0 ≈ 648 Hz`；已在 `case.json` 的 targets 与 README 中改正（自然频率 f0≈1.007 kHz）。
4. **`.include` 为绝对路径**：换机器/目录后需重新执行 `spice` 生成（已记入 README 已知限制）。

### 下周（W3）计划

- ngspice 批处理运行器（`-b -o log`，`wrdata` 输出 CSV，隐藏窗口）与波形解析；
- 指标函数库：`gain_at`、`db_at`、`fc_3db`、`bw3db`、`f0`、`Q`、`mean/offset`、`pp`、`clip_frac`；
- 验证 spec（指标 + 约束门禁表达式）与 `sim` 命令：C1 AC/TRAN、C2/C3 基线指标；
- 验收目标：A3 通过（指标与手算/期望偏差 ≤5%）。

---

## W3 · 2026-12-25（提前完成）

### 目标（任务书 W3）

ngspice 批处理运行；AC/TRAN；指标函数库；spec 与门禁；C1 跑通。

### 完成情况

- [x] `src/lceda_sim_agent/runner.py`：ngspice 定位（`NGSPICE` 环境变量 → `config.local.json` → PATH）；`run_deck()` 写 `netlist.cir`、`-b -o ngspice.log` 批处理（隐藏窗口、`stdin=DEVNULL`、超时）、日志错误检测；`parse_wrdata()` 解析 `wrdata` CSV（复向量两列合并）。
- [x] `spice.py` 重构：抽出公共 `_body()`；新增 `generate_deck()`（`.control` 块：`set wr_singlescale` / `set wr_vecnames` / 分析命令 / `wrdata ac.csv v(out)`）。
- [x] `src/lceda_sim_agent/measure.py`：AC 指标 `gain_at / db_at / phase_at / peak_gain / peak_db / peak_freq(f0) / bw3db / q / fc_3db`；TRAN 指标 `mean / rms / pp / amplitude / min / max / clip_frac / value_at`；`compute_metrics()`。
- [x] 三个案例的 `spec.json`（测量项 + 约束表达式）与 `sim` 命令：运行、算指标、按约束求值（`eval` 无 builtins）、写 `runs/sim/<case>_<ts>/` 与 `cases/<id>/metrics.json`。
- [x] `tests/test_w3.py`（7 项）：合成低通/正弦验证指标函数；三案例真实 ngspice 仿真；基线 `metrics.json` 的约束标记（C1 通过、C2 未过、C3 通过）。

### 验证结果（真实运行，2026-12-25）

| 案例 | 指标（实测） | 约束判定 |
|---|---|---|
| C1 | `gain_1k`=3.981（12.00 dB）、`bw3db`=2.69 MHz、`vout_pp`=7.963 V、`vout_offset`=−3.49 mV、`vout_clip`=0 | **5/5 通过** |
| C2（基线） | `f0`=19952.6 Hz、`q`=10.85、`peak_gain`=0.891、`gain_20k`=0.874、`gain_2k`=0.00985、`gain_200k`=0.00964 | **1/3 通过**：`f0` 过；`q`（10.85>10.5）、`gain_20k`（0.874<0.98）未过 → W4 优化目标 |
| C3 | `fc_3db`=648.4 Hz、`gain_100`=0.990、`gain_1k`=0.504、`gain_10k`=0.0100 | **2/2 通过** |

- ngspice 单次 AC/TRAN 约 0.2 s；运行目录 `runs/sim/<case>_<ts>/` 留 `netlist.cir`、`ngspice.log`、`ac.csv`、`tran.csv`、`metrics.json`。
- 测试：`test_w3.py` 7 项 OK；`test_w1.py` 7 项、`test_w2.py` 12 项 OK。

### 踩过的坑与解法

1. **wrdata 向量键是 `v(out)`**：spec 里写 `vector: "out"` → `eval_metric` 兼容两种键（`out` 或 `v(out)`）。
2. **`_ac_interp` 用 `math.log10(f)` 对数组报错**（“only length-1 arrays…”）：改为 `np.log10(f)` 为轴、对标量频率插值。
3. **`config.local.json`** 存放本机 ngspice 路径并加入 `.gitignore`（README 说明可用 `NGSPICE` 环境变量替代）。
4. C2 基线 Q=10.85 略高于目标 10.5：是有限 GBW 带来的 Q 增强（理想 10.13），W4 优化时一并考虑。

### 下周（W4）计划

- 优化器：有界模式搜索 + 步长收缩 + E96 吸附；目标函数（`f0`/`Q`/增益误差加权）+ 约束惩罚；输出 `opt.json`（best/effective params、轨迹、evaluations）；
- 容差蒙特卡洛：参数容差（R ±1%、C ±5%）、N≥60 样本、达标率/p5/p95/最敏感器件；
- C2 优化（目标 `f0` 20 kHz ±1%、`Q` 10 ±5%、`gain_20k` 1.0 ±2%）与 C3 容差分析；
- 验收目标：A4、A5 通过。
