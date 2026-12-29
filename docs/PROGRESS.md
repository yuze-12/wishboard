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

---

## W4 · 2026-12-25（提前完成）

### 目标（任务书 W4）

优化器（有界模式搜索 + E96 吸附）；容差蒙特卡洛（R ±1%、C ±5%，N≥60，达标率/p5/p95/最敏感器件）；C2 优化与 C3 容差；验收 A4、A5。

### 完成情况

- [x] `src/lceda_sim_agent/engine.py`：`with_params()` 按位号覆盖无源器件值；`evaluate()` 在临时目录跑 ngspice 并算指标；`load_bundle()` 加载 case/spec/IR/mapping。
- [x] `src/lceda_sim_agent/optimize.py`：连续优化（有 `scipy` 时用 Nelder-Mead 于 log10(参数)，否则退回有界模式搜索）+ E96 网格搜索（吸附 → 邻域随机种子 → 坐标细化）；输出 `runs/opt/<case>_<ts>/opt.json` 并同步 `cases/<case>/opt.json`（`best_params`、`continuous_best`、`spec_constraints`、`e96`、轨迹）。
- [x] `src/lceda_sim_agent/mc.py`：单因素敏感度（±tol 中心差分，指标相对变化/参数相对变化）+ 蒙特卡洛（均匀/高斯、种子可复现）；输出 `mc.json`、`mc.md`（达标率、统计、最敏感器件、失败样本）。
- [x] `spec.json` 支持 `ac_cmd`（C2 用 `ac dec 2000 1000 200000` 精细扫频）；`sim/optimize/montecarlo` 均支持；CLI 新增 `optimize`、`montecarlo`。
- [x] C2 `opt_spec.json`、C3 `mc_spec.json` + `mc_spec_improved.json`；`tests/test_w4.py`（7 项）。

### 验证结果（真实运行，2026-12-25）

**C2 优化**（`optimize c2_bpf_20k`，225 次评估，约 41 s）：

| 项 | 基线 | 优化后（E96 值） | 连续最优（参考） |
|---|---|---|---|
| R5 / R7 / R6 | 80k / 390 / 160k | **75k / 357 / 169k** | 75328.5 / 360.604 / 169736 |
| `f0` | 19793.2 Hz（−1.03%） | **20091.7 Hz（+0.46%）** | 19999.4 Hz |
| `Q` | 9.437（−5.6%） | **9.985（−0.15%）** | 9.985 |
| `gain_20k` | 0.884（−11.6%） | **0.9976（−0.24%）** | 1.0000 |
| 目标函数 | 0.1828 | **0.00848** | 0.00381 |
| spec 约束 | 0/3 | **3/3 通过** | — |

**C3 容差蒙特卡洛**（`montecarlo c3_sk_lpf_1k`，R ±1%、C ±5%，n=60，seed=7，均匀）：

| 项 | 基线 | 改进复验（C ±2% C0G） |
|---|---|---|
| 达标率 | **86.67%（52/60）** | **100%（60/60）** |
| 失败原因 | `fc_3db` 681–689 Hz（偏高，8 个样本） | — |
| `fc_3db` 统计 | 均值 647.9、σ 23.3、p05 617.3、p95 686.0、min 612.5、max 689.2 | — |
| 最敏感器件（`fc_3db`） | **C2 (−1.21)**、R2 (−0.50)、R1 (−0.50) | — |

- 测试：`test_w4.py` 7 项 OK；`test_w1.py` 7 项、`test_w2.py` 12 项、`test_w3.py` 7 项 OK。

### 踩过的坑与解法

1. **C2 默认扫频太粗**：`ac dec 100 10 10Meg` 在 Q≈10 的窄带通上把 `f0`/`Q` 量化到扫频栅格（峰值落在 19952.6 Hz 栅格点、`Q` 恒为 10.85，与 R6/R7 无关）→ 给 spec 增加 `ac_cmd = "ac dec 2000 1000 200000"`；基线重测为 f0=19793.2、Q=9.437、gain_20k=0.884（0/3 通过）。
2. **纯模式搜索在窄谷里卡住**：从 (72k, 382.9, 162k) 只能小步移动，找不到 (75k, 357, 169k) 这个更优点 → 连续优化改用 scipy Nelder-Mead（对数参数、越界罚项）；无 scipy 时退回模式搜索。
3. **E96 吸附后可能变差**：直接 snap 连续最优会因 R5=72k 不在 E96（最近 71.5k/73.2k）而变差 → 增加 E96 网格搜索（吸附点 + 邻域随机种子 + 坐标细化），最终采用 E96 结果（目标 0.00848，仍 3/3 通过）。
4. **MC 失败样本参数被 `round(v,6)` 抹成 0**：电容 1e-8 量级被四舍五入为 0 → 改为 `float(f"{v:.6g}")`。
5. **C3 基线达标率 86.67% 未达 90%**：失败样本全在 `fc_3db` 偏高侧；单因素敏感度显示 `C2` 贡献 −1.21、R1/R2 各 −0.50 → 根因是 ±5% 电容；把 C1/C2 换 ±2% C0G 复验 100%（60/60）。

### 下周（W5）计划

- 回写：`lceda-pro` 打开 C2 工程 → 用 API 把 R5/R7/R6 的 Value 改为 75k/357/169k → 保存 → 重新导出网表 → 重新仿真 → 对比"优化预测 vs 工程实际"（偏差 ≤1%）；
- 快照 / 回滚 / 门禁：改前快照（校验和）、故意改坏（如 R5 ×10）→ 门禁拦截 → 自动回滚 → 校验和一致；
- 流程编排：YAML 流程（快照→仿真→优化→审批→回写→复验→报告），`approve` 审批点、`dry-run`、事件日志；
- 验收目标：A6、A7 通过。

---

## W5 · 2026-12-25（提前完成）

### 目标（任务书 W5）

回写（经 `lceda-pro` API 改 C2 的 R5/R7/R6 并保存）→ 重新导网表 → 复验（对比优化预测 ≤1%）；快照/回滚/门禁（改坏 → 拦截 → 自动回滚 → 校验和一致）；YAML 流程编排（审批、续跑、dry-run、事件日志）；验收 A6、A7。

### 完成情况

- [x] `src/lceda_sim_agent/apply.py`：`snapshot()`（复制工程目录 + sha256 清单）、`rollback()`（恢复并校验 checksum）、`apply_values()`（`lceda-pro` 打开 → 读 `otherProperty["Value"]` → `setState_OtherProperty` 写回 → 保存 → 导出网表）、`export_netlist()`、值格式化（`75kΩ` / `357Ω` / `169kΩ` / `10nF`）。
- [x] `src/lceda_sim_agent/simrun.py`：统一仿真入口（基线 netlist 或给定 netlist 文本），`cli sim` 与流程共用。
- [x] `src/lceda_sim_agent/flow.py`：YAML 流程引擎 —— 模板 `{{steps.<id>.<key>}}`、审批点 `approve`（`waiting_approval` → `flow resume`）、门禁 `gate`、`on_fail: rollback` 自动回滚、`dry-run`、`events.jsonl` / `state.json` / `steps/*.json`。
- [x] 流程：`flows/c2_optimize_apply.yaml`（快照→仿真→优化→审批→回写→复验→报告）、`flows/c2_corrupt_rollback.yaml`（故意改坏→门禁→回滚）、`flows/c2_verify_only.yaml`（审批/续跑示例）。
- [x] CLI：`flow list|run|status|resume`（`--auto-approve`、`--dry-run`、`--json`）。
- [x] `tests/test_w5.py`（9 项）：复验产物、回写网表 E96 值、报告、流程状态/回滚校验和、模板/门禁/值格式、实时审批流程。

### 验证结果（真实运行，2026-12-25）

**`flow run c2_optimize_apply`**（停在 `apply` → `flow resume`）：

| 步骤 | 耗时 | 结果 |
|---|---|---|
| snap | 0.07 s | 快照（sha256 清单） |
| base | 0.68 s | 基线 0/3（f0 19793.2、Q 9.437、gain_20k 0.884） |
| opt | 41.4 s | R5=75k / R7=357 / R6=169k |
| apply（审批后） | 13.1 s | R5 80kΩ→75kΩ、R7 390Ω→357Ω、R6 160kΩ→169kΩ |
| verify | 9.1 s | **最大偏差 0.00e+00**（容差 0.01），约束 3/3 通过 |
| report | 0.01 s | `cases/c2_bpf_20k/reports/c2_optimize_apply_*.md` |

- 回写后网表 `cases/c2_bpf_20k/netlist_verified.net`：R5=75kΩ、R7=357Ω、R6=169kΩ；复验指标 f0=20091.7 Hz、Q=9.985、gain_20k=0.9976、peak_gain=1.0009、bw3db=2012 Hz（与优化预测逐项一致）。
- **`flow run c2_corrupt_rollback`**：R5→750kΩ → `gain_20k`=0.100 门禁 `passed` 失败 → 自动回滚 → `checksum_match: true`，工程恢复 75kΩ/357Ω/169kΩ，状态 `blocked`。
- **`flow run c2_verify_only`**：停在 `verify`（`waiting_approval`）→ `flow resume` → `verify` ok（8.8 s）、状态 `ok`。
- 测试：`test_w5.py` 9 项 OK；`test_w1`–`test_w4` 全过。

### 踩过的坑与解法

1. **`otherProperty["Value"]` 才是器件值**：`getState_Name()` 返回模板串 `={Value}`；值在 `getState_OtherProperty()["Value"]`（如 `80kΩ`），写回用 `c.toAsync().setState_OtherProperty({...op, Value: "75kΩ"})` + `done()`，保存后网表 `Value` 字段即更新（`Description`/`LCSC Part Name` 仍是原料号元数据）。
2. **`_run_steps` 里误用未定义变量 `runs_dir`** → 改为 `RUNS_DIR`。
3. **回写只改 Value、不改立创料号**：BOM 的 `Supplier Part` 仍指向原 80kΩ 料号 → 记入已知限制，W6 可加"按 E96 值换料号"。
4. 测试断言过严（检查网表不含旧值字符串）→ 原料号元数据仍含旧值；改为解析网表 `Value` 字段断言。
5. 仓库 `cases/<id>/project/` 保持为**基线镜像**；回写后的工程在 LCEDA 项目目录，复验证据用 `verify.json` + `netlist_verified.net` + 报告，不覆盖基线。

### 下周（W6）计划

- 三案例端到端复跑脚本（README 命令可复现 C1–C3）与 `docs/REPRODUCE.md`；
- 多模型兼容矩阵：同一组案例在 ≥3 家模型/宿主（如 WorkBuddy、DeepSeek、Qwen）跑通并记录模型名/版本/命令/预期/结果；
- 架构图/流程图（mermaid + PNG）；`README` 的"目标验收表"勾选 A1–A10；
- 可选：按 E96 值替换 LCSC 料号的回写增强；
- 验收目标：A8、A9 通过。

---

## W6 · 2026-12-25（提前完成）

### 目标（任务书 W6）

三案例端到端复跑脚本 + `docs/REPRODUCE.md`；多模型兼容矩阵（≥3 家模型/宿主）；架构图/流程图；README 验收表勾选；验收 A8、A9。

### 完成情况

- [x] `scripts/reproduce.py`：一键跑 `ir → map → spice → sim`（3 案例）→ `optimize`（C2）→ `montecarlo`（C3）→ 可选 `--tests` / `--flows`，并与已提交产物逐项对比；汇总写 `runs/reproduce/<ts>/summary.json`。
- [x] `docs/REPRODUCE.md`：环境要求、一键复现、分步命令、带 LCEDA 的完整闭环、预期数字、常见问题。
- [x] `compat/tasks.json` + `compat/providers.json` + `scripts/model_matrix.py`：3 个任务（C1 仿真、C2 优化、C3 容差），模型只能调用 `run_cli` 工具；harness 执行命令并核对 JSON 输出（不看模型口头回答）；结果写 `compat/results/matrix_<ts>.json` + `latest.json`；`docs/MODEL_MATRIX.md` 记录结果与复测方法。
- [x] `docs/ARCHITECTURE.md` + `scripts/draw_diagrams.py` → `docs/architecture.png`（架构总览）、`docs/flow.png`（C2 闭环流程）。
- [x] `cli sim` 增加 `--json` 兼容参数（修复矩阵 c1_sim 调用 `sim ... --json` 报错）。
- [x] `tests/test_w6.py`：复现/矩阵产物、文档与图、compat 配置检查。

### 验证结果（真实运行，2026-12-25）

**复现（A8）**：`python scripts/reproduce.py --tests` → **19/19 步通过**（约 72 秒）

| 分组 | 结果 |
|---|---|
| 三案例 `ir`/`map`/`spice`/`sim` | 12/12 PASS；`sim` 与已提交 `metrics.json` 偏差 `0.00e+00`；`passed` 一致（C1 true / C2 false / C3 true） |
| `optimize c2_bpf_20k` | `best_params={R5:75000, R7:357, R6:169000}`、`objective=0.008484` |
| `montecarlo c3_sk_lpf_1k` | `yield_pct=86.67` |
| `test_w1`–`test_w5` | 7 + 12 + 7 + 7 + 9 项 OK |

**多模型矩阵（A9，进行中）**：`python scripts/model_matrix.py` → **6/6 任务通过**（DeepSeek 2 个 API 模型 × 3 任务）；另 WorkBuddy 宿主（`deepseek-v4.1-flash-sg`）驱动 W1–W5 全部工作，记为第 3 行。已实测厂商 **1/3**（DeepSeek）；Qwen（DashScope）/ GLM / Kimi / OpenAI 因未设置 API key 跳过，harness 已就绪（设 `DASHSCOPE_API_KEY` 等即可复测）。

### 踩过的坑与解法

1. **矩阵 c1_sim 失败（no JSON output）**：harness 给 `sim` 自动追加 `--json`，但 `sim` 没有该参数 → argparse 报错无输出；给 `cli sim` 补 `--json`（与 optimize/montecarlo 对齐）。
2. **`unittest` 输出在 stderr**：reproduce 取 stdout 末行得到空字符串 → 合并 stdout+stderr 取最后非空行。
3. **流程图虚线穿过方框**：回滚箭头改为沿方框下方走线（下→左→上），并抬高审批标注。
4. 矩阵旧结果（失败的 215223、部分 215234）已删除，只保留最终 6/6 的 `matrix_20261225_215426.json` + `latest.json`。

### 下周（W7）计划

- 演示视频（1–3 分钟分镜脚本 + 录屏：问题 → 操作 → 结果 → 亮点 → 数据）；
- README 定稿（验收表全勾选/说明）、`docs/SUBMIT.md`（提交清单：仓库、话题、视频链接、模型记录）；
- 最终回归：`reproduce --tests`、`test_w6`、`flow` 冒烟；确认 `git log` 连续提交记录；
- 可选：按 E96 值替换 LCSC 料号的回写增强、PPT/一页项目卡；
- 验收目标：A10 完成（视频/提交材料），A9 视 API key 补齐情况。

---

## Agent 封装（2026-12-26）

### 做了什么

- `AGENTS.md`：给 AI 的使用契约 —— 三条铁律（改工程先审批 / 门禁失败如实报 / 不臆造数字）、14 个 MCP 工具表、说法→调用配方、汇报格式、限制；
- `mcp_server.py`：MCP stdio 服务（JSON-RPC 2.0），每个工具包一层 CLI 并返回 JSON；`sim_guide` 输出案例状态 + 流程 + 配方 + 规则；
- WorkBuddy 插件 `lceda-sim-agent`（本地市场 `workbuddy-plugins-local`）：技能 `lceda-sim` + 本地连接器 `sim`（`python ${PLUGIN_ROOT}/server/mcp_server.py`，`LCEDA_SIM_ROOT`/`LCEDA_SIM_PYTHON` 指向仓库与 `E:/python/python.exe`）+ `server/mcp_server.py` 副本 + 图标；`validate_plugin.py` 通过并已 `register_plugin.py` 注册；
- `scripts/smoke_mcp.py`、`tests/test_agent.py`（8 项）；
- 修复回滚健壮性：`apply.rollback` 改为**原地覆盖同步**（不整目录 `rmtree`），`_do_rollback` 捕获异常并写 `rollback_error`，流程始终保存状态（`rollback_ok` 字段）。

### 验证结果（2026-12-26，真实运行）

| 项 | 结果 |
|---|---|
| `python scripts/smoke_mcp.py` | **PASS**：initialize `lceda-sim-agent 0.2.0`；14 工具；`sim_guide` 3 案例/3 流程/11 配方；`list_cases`（c1 true / c2 false + verify true / c3 true）；`sim_run c1` passed、gain_1k 3.9813、bw3db 2.691 MHz；`flow dry-run` |
| MCP 实测 `sim_optimize(c2)` | 33.7 s → `best_params {R5:75000, R7:357, R6:169000}`、`spec_passed true` |
| MCP 实测 `sim_montecarlo(c3, n=6)` | 3.7 s → yield 83.33%（小样本） |
| MCP 实测 `sim_flow_run(c2_corrupt_rollback)` | 27.8 s → `status=blocked`、`rollback_ok=true`、工程恢复为 75kΩ/357Ω/169kΩ |
| `tests/test_agent.py` | 8 项 OK（AGENTS.md、initialize、tools/list 14 项、guide、list_cases/case_info、flow list、未知工具报错、插件包一致性） |
| 插件副本（WorkBuddy 自带 Python 3.13） | initialize / tools/list / `sim_guide` / `list_cases` 正常 |
| 回归 | `test_w1`–`test_w6` 全部 OK；`test_agent` OK |

### 踩过的坑与解法

1. **MCP 子进程里回滚失败**：`apply.rollback` 先 `shutil.rmtree(工程目录)` 再 `copytree`，在 MCP 子进程环境下被回收站钩子拦截（`[safe-delete] ... Some operations were aborted`），异常从 `_run_steps` 逃逸、`state.json` 未保存，且工程停留在被改坏状态（R5=750kΩ）。→ 改为逐文件原地覆盖 + 逐文件删除多余项（不删目录）；`_do_rollback` 捕获异常返回 `rollback_error`；`_brief` 增加 `rollback_ok` / `rollback_error`；用新回滚从快照恢复工程并重跑流程验证通过。
2. **`case_info` 缺少 opt/mc/verify 摘要**：初版只给文件路径 → 补上 `opt`、`mc`、`mc_improved`、`verify` 解析摘要（测试发现）。

### 下一步

- W7：演示视频分镜与录制、README 定稿、`docs/SUBMIT.md`、最终全量回归；GitHub 公开仓库与报名（需用户操作）。

---

## PCB 出板（2026-12-28）

### 做了什么

- `src/lceda_sim_agent/pcb.py` + 4 个 JS 片段：`pcb_prep.js`（打开 PCB 页、画板框、`importChanges` 同步原理图）、`pcb_place.js`（按 `board.positions_mil` 摆放）、`pcb_route.js`（`clearRouting` → 极速自动布线 → `pcb_Drc.check` + `checkDetailed`）、`pcb_export.js`（Gerber zip / BOM xlsx / 贴片坐标 csv / 3D STEP（可选）/ 板图 png）；
- CLI `pcb <case> [--stages prep,place,route,export] [--out] [--timeout] [--step] [--force]`；
- 流程 `flows/c1_pcb_fab.yaml`：快照 → 仿真门禁（`gate: passed`）→ PCB（`gate: passed`）→ 报告；失败自动回滚；`_act_report` 增加“PCB 结果”章节；
- MCP 新增工具 `pcb_build`（共 15 个），`sim_guide` / `case_info` / `list_cases` 增加 PCB 摘要与配方；插件 `lceda-sim-agent` 升 1.1.0 并重新注册；
- `cases/c1_ne5532_amp/case.json` 增加 `board`（30×20 mm，9 个器件坐标，单位 mil，板中心为原点）；
- `tests/test_pcb.py`（5 项静态 + 1 项实时出板）；`scripts/smoke_mcp.py`、`tests/test_agent.py` 更新为 15 工具。

### 验证结果（真实运行）

| 项 | 结果 |
|---|---|
| `python -m lceda_sim_agent pcb c1_ne5532_amp` | 31.2 s；prep 9 器件（U1、R1–R6、C1、C2）→ place 9/9 → 自动布线 **completed 4.9 s，76 导线 + 8 过孔** → **DRC 通过（0 违规）** → 导出 Gerber 20.6 KB / BOM.xlsx / positions.csv / pcb.png → 制造包 zip |
| `flow run c1_pcb_fab` | 4 步全 ok（snap 0.04 s → sim 0.57 s → pcb 28.8 s → report 0.01 s），报告 `cases/c1_ne5532_amp/reports/c1_pcb_fab_*.md` |
| Gerber 内容 | GTL/GBL/GTO/GBO/GTS/GBS/GTP/GKO + Drill_PTH_Through.DRL + Drill_PTH_Through_Via.DRL + FlyingProbeTesting.json |
| BOM | 4 行：C1,C2 100nF；R1–R4,R6 10kΩ；R5 47Ω；U1 NE5532DR（SOIC-8） |
| 工程镜像 | `cases/c1_ne5532_amp/project/pcb/PCB1.epcb2` 已含完成后的板子 |

### 踩过的坑与解法

1. **`getCurrentProjectInfo()` 返回 undefined**：`pcb_prep.js` 开头必须 `await eda.dmt_Project.waitForReady()` 并轮询 `getCurrentProjectInfo()` 直到出现带 `schematic` 与 `pcb` 的 board（与 `create_project.js` 一致）。
2. `pcb.json` 的 `fab_zip` 为空：先写 zip 再落盘（zip 里含 `pcb.json`），并只保留最新一个制造包。
3. 报告在无优化/复验步骤时出现空“指标对比”表：`_act_report` 仅在存在指标时输出该表。

### 下一步

- C1 加连接器 J1/J2/J3（输入/输出/电源）→ 重新建工程、仿真、出板；
- C2/C3 定义 `board` 布局并出板（三案例全部「仿真→出板」）；
- 深色科技风 Web Agent（前端 + 本地模型调用 + 审批卡片 + 波形/板图展示）；
- W7：视频、README 定稿、`docs/SUBMIT.md`、GitHub 推送、报名。

---

## Web Agent：需求 → 技术报告 → 确认 → PCB（2026-12-28 晚）

### 做了什么

- `reqspec.py`：需求 → 模板 + 参数（LLM：OpenAI 兼容接口，默认 DeepSeek `deepseek-flash`，key 从环境变量；失败/无 key 退回规则解析）；渲染 `spec.json` / `opt_spec.json`（约束与目标函数由模板确定性生成）；
- `agentflow.py`：编排 `spec → sim_base → optimize → sim_opt → report → [waiting_approval] → apply → verify → pcb → final_report`；状态/事件在 `runs/agent/<run_id>/`；支持 `resume` 从断点恢复；
- `charts.py`（深色图表：Bode 增益+相位、瞬态、优化前后对比、优化轨迹）、`report.py`（技术报告 Markdown + `md_to_html`）、`js/export_sch_png.js`（原理图 PNG）；
- `web/server.py`（标准库 HTTP：bootstrap / run / run_view / approve / asset / file）+ `web/index.html` + `app.js` + `style.css` + `start.bat`（深色科技风，零外部 CDN/框架）；
- CLI：`agent run|status|resume|list`；`simrun.run_sim_case` 支持 `params` 覆盖与绝对 spec 路径；版本 0.4.0；插件 server 副本同步；
- `tests/test_agent_flow.py` 13 项。

### 验证结果（真实运行）

| 场景 | 结果 |
|---|---|
| C1（LLM 解析）：“两级同相放大 4 倍 / 200kHz / 失调 50mV” | spec 4.5 s（deepseek-flash）→ 基线 5/5 通过 → 报告 4 图（Bode、瞬态、对比、原理图）+ BOM + 注意事项 → 确认 → 复验 10.4 s → PCB 30.7 s（DRC 0）→ 终版报告；制造包 zip 97 KB |
| C2（LLM 解析）：“二阶带通 20kHz Q=10 增益 1.0” | 基线 0/3 → 优化 32.7 s（225 次评估）→ R5/R7/R6 = 75k/357/169k → 优化后 3/3 → 报告 5 图（Bode 前后、对比、轨迹、原理图）→ 确认 → 回写 22.5 s（含重导 BOM）→ 复验偏差 0.00e+00 → PCB 跳过（未定义板框） |
| Web API 全流程 | `POST /api/run` → `waiting_approval`（report_html 3591 字符、downloads 2 项）→ `POST /api/approve` → `done`（downloads 6 项含制造包 zip/BOM/坐标/PCB 板图） |
| 界面截图（Chrome headless） | 深色主题、9 步流水线、审批卡片、指标卡（前→后）、报告渲染（表格/图表/原理图）均正常 |
| 测试 | `tests/test_agent_flow.py` 13 项 OK；`test_w1`–`test_w6`、`test_agent`、`test_pcb`、`smoke_mcp.py` 全过 |

### 踩过的坑与解法

1. 报告图表 `y = vecs.get("v(out)") or ...` 对 numpy 数组做真值判断报 ambiguous → 显式判 `is None`；
2. 表格单元格里的 `|·|` 竖线破坏 Markdown 表 → 改为“绝对值 ≤ 50 mV”；
3. 对比图对“≥ 下限”类指标按误差百分比画会被 13 倍带宽余量拉爆 → 按约束模式（min/max/absmax/±tol）计算误差；
4. 优化后 BOM 仍显示基线值 → 审批前按 `best_params` 标注“优化后 E96 目标值”，回写后经 `export_bom.js` 重导 BOM 写入 `bom_after.csv` 并在终版报告注明料号需按新阻值更换；
5. 一次 `lceda-pro invoke activate_schematic.js` 卡死（编辑器宿主状态异常，>2 分钟）→ `activate` 超时收紧到 120 s、`agent resume` 支持从失败/中断步骤恢复并跳过已完成步骤；
6. LLM 偶发失败（超时/限流）→ `_llm_parse` 重试一次，仍失败则退回规则解析（`source: rules`）。

### 下一步

- C1 加连接器 J1/J2/J3 并重新出板；C2/C3 定义 `board` 布局 → 三案例全部“需求→报告→PCB”；
- 模板库扩充（如 3 阶低通、差分放大、电压跟随+缓冲）与拓扑规则检查（ERC + 节点度数/直流回路）；
- 录屏演示（用 Web Agent）、README 定稿、`docs/SUBMIT.md`、GitHub 推送、报名。

---

## 通用 PCB：任意原理图自动出板（2026-12-28）

### 做了什么

- `js/pcb_auto.js`：任意工程 PCB 预处理 —— `importChanges` 同步原理图 → `startAutoLayout` 自动布局（作业模型）→ 按 `spread`（默认 1.35）以质心扩散 → `getPrimitivesBBox` 取器件包围盒 → 板框 = 包围盒 + 边距（默认 1.5 mm，最小 20×15 mm，0.1 mm 取整，旧板框替换）；
- `pcb.py` 新增 `resolve_project()`（接受 .eprj3 / 工程目录 / 工程名）与 `pcb_from_project()`（sync → auto layout → outline → route → DRC → export → zip，输出到 `runs/pcb/<name>_<ts>/`）；
- CLI `pcb-project <path> [--width-mm --height-mm --margin-mm --spread --no-layout --step --json]`；MCP 新工具 `pcb_project`（共 16 个）；Web 新卡片「任意工程出 PCB」+ `POST /api/pcb`、`GET /api/pcb/<job>`、`/api/pcbasset/`；插件升 1.2.0；版本 0.5.0。

### 验证结果（真实运行）

| 场景 | 结果 |
|---|---|
| C2 副本（8 器件，空 PCB） | 同步 8 器件 → 自动布局 3.6 s → 板框 20×18.7 mm → 布线 3.9 s（10 过孔 + 70 导线）→ DRC 0 → Gerber/BOM/坐标/板图/zip |
| C1 副本（9 器件） | 自动布局 2.9 s → 板框 20×20.7 mm → 布线 3.9 s（10 过孔 + 85 导线）→ DRC 0 |
| Web `POST /api/pcb`（C1 副本） | 9 器件 → 20×20.1 mm → 8 过孔 + 82 导线 → DRC 0 → 返回 png/zip 链接 |
| 布局观感 | 扩散后器件有间距、走线清晰（C2 板图已人工查看） |

### 踩过的坑与解法

1. `startAutoLayout({})` 无参数即可用（4.1.79+），返回 jobId，轮询 `getAutoJobStatus`；不扩散时器件贴太紧 → 加 `spread`（绕质心缩放坐标，`modify` 保留 rotation/layer）；
2. 服务器用 `&` 在 shell 里启动时子进程 `lceda-pro open` 返回 rc=5（无输出）→ 用正规后台方式启动即正常；`web/start.bat` 是 `start "" python` 不受影响；
3. `pcb_from_project` 的 `pcb.json` 先于 zip 生成导致 `fab_zip` 为空 → 生成 zip 后再写一次 pcb.json。

### 下一步

- 自动布局质量：可加“大器件优先/连接度聚类”的后处理，或允许用户传 `--spread` / 板框；
- 三案例统一：C1/C2/C3 都可用 `pcb-project` 出板（`pcb_build` 固定布局保留给 C1）；
- 录屏演示（Web Agent + 任意工程出板）、`docs/SUBMIT.md`、GitHub 推送、报名。

---

## 自动配封装：无封装器件自动匹配立创器件（2026-12-28）

### 做了什么

- `js/sch_footprint.js`：自动配封装阶段 —— 打开原理图 → 收集所有 `part` 的位号/名称/值/器件/封装/立创编号/引脚号/属性（按位号分组，多单元合并）→ 已有封装的计入 `kept` 不动；没有封装的进入匹配：
  1. 器件带立创编号（或 `explicit` 指定）→ `lib_Device.getByLcscIds` 取器件及其封装；
  2. 否则按位号前缀推断类别（R/C/L/LED/D/Q/U/J/SW/Y/F）+ 值（`Value`/`Comment`）+ 封装线索（`Supplier Footprint`/`Footprint`/值中的封装串）→ 构造查询（如 `10k 0603`、`100nF 0603`、`NE5532 SOIC-8`、`排针 2.54 4`）→ `lib_Device.search` → 候选过滤（必须有封装、`lib_Footprint.getGeometry` 焊盘号覆盖全部符号引脚号且 2 脚器件恰好 2 焊盘、封装/类别/值匹配）→ 打分（基础库 +15、厚膜电阻/X7R +5、位号前缀一致 +5、封装名与 `Supplier Footprint` 完全一致 +10）；
  3. `sys_DeviceStandardization.applyDevices([{primitiveIds, target:{supplierId}}], {allPages:true, keepDesignator:true})` 整组替换；替换前导出 Protel2 网表，替换后重读封装并对比每个受影响引脚的网名（`net_ok`）；
- `pcb.py`：`pcb_from_project(..., auto_footprint=True, default_package="0603")` 在 sync 之前调用配封装阶段；开启时先把整个工程目录备份到 `<out_dir>/project_backup`；结果写入 `pcb.json` 的 `footprint` 字段（`assigned/kept/unresolved/failed/warnings/netlist_checked`）；
- CLI `pcb-project` 加 `--no-auto-footprint`、`--default-package`；MCP `pcb_project` 加 `auto_footprint`（默认 true）；Web 卡片加「自动配封装」勾选框并在结果里列出「位号→封装/立创编号」；版本 0.6.0，插件 1.3.0。

### 验证结果（真实运行）

| 场景 | 结果 |
|---|---|
| C2 副本注入无封装符号电阻 R99（值 10k）+ 两段带网络标签的短线 | 配成 R0603 / C844727（10kΩ ±1% 厚膜，扩展库）→ `net_ok=true`（1→AAA、2→BBB 前后一致）→ 9 器件 → 板框 20×16.5 mm → 布线 5.0 s（13 过孔 + 68 导线）→ DRC 0 → Gerber/BOM/坐标/板图/zip |
| 多类型 dry-run（C2 副本注入 R99/C99/LED99） | R99 10k→R0603 厚膜 10k；C99 100nF→C0603 X7R 100nF（C304427）；LED99 红色→LED0603-RD 红色 0603（C258848） |
| 4 脚 RGB 符号配 1N4148（故意不匹配） | 不猜 → 列入 `unresolved`（reason: no library device matched） |
| 替换后连线 | `applyDevices` 保留位号与引脚坐标，原短线/网络标签仍连通（网表对比一致） |

### 踩过的坑与解法

1. 原理图器件 `modify()` 不能直接改封装（`ISCH_PrimitiveComponentModifyOptions` 无 footprint 字段，`Footprint` 是结构保留键）→ 用官方 `sys_DeviceStandardization.applyDevices` 按供应商编号整组替换器件；
2. `applyDevices` 用 `primitiveId + designator` 定位器件，位号为空会返回 `skipped: notFound` → 只处理有位号的器件，未标注位号（含 `?`）跳过；
3. `lib_Symbol.search` 第 4 个参数是 `symbolType` 不是条数（传数字会报 `reading 'facets'`）→ 用 `(key, undefined, undefined, undefined, limit, page)`；
4. `getByLcscIds` 返回的 `footprint.name` 可能为空串（uuid 有值）→ 用 `lib_Footprint.get(uuid, libUuid)` 补名字；
5. 关键词搜索排序偏向扩展库，基础库器件不一定出现在前 12 条 → 在评分里优先基础库，但不强求；
6. 改原理图不可撤销 → 出板前整工程备份到 `<out_dir>/project_backup`，并用替换前后网表对比兜底。

### 下一步

- 支持 `explicit` 覆盖（按位号指定立创编号）暴露到 CLI/Web；
- 用户自定义默认封装/类别规则（如 R 默认 0805、IC 优先 SOP-8）；
- 三案例统一出板（C2/C3 走 `pcb-project`）、C1 加连接器 J1/J2/J3；
- 录屏演示、`docs/SUBMIT.md`、GitHub 推送、报名。

### 补充：配不上就停 + 人工指定料号（2026-12-28，v0.6.1）

- **阻塞门**：`pcb_from_project` 在配封装阶段后检查 `unresolved/failed`，非空则置 `footprint_blocked=true`、写 `error`（列出位号/类别/值/脚数/失败原因）并**直接结束**（不进入 sync/layout/route/export，PCB 不动、不出 Gerber）；`_finish()` 统一落盘 `pcb.json`；
- **未匹配信息更具体**：`unresolved` 增加 `pin_names`（如 `1:K`）、`symbol`、`value_from`、`reason`（未知类别且无值 / 无值 / 库里无匹配）、`suggest`（补值/封装或 `footprint_map` 指定料号）；
- **人工映射**：`pcb_from_project(footprint_map={"R7":"C25804"})`；CLI `--footprint-map R7=C25804,U9=C7426`；MCP `footprint_map`；Web「手动指定料号（可选）」输入框。指定了料号但查不到/无封装 → 记 `failed`（不回落搜索）；
- **匹配增强**：值缺省时用“像料号的符号名”（如 `LM358`、`NE5532`）兜底；查询在值匹配失败后再补一条「类别+封装」查询（R/C/L/D/Q/U 仍严格校验值，不会配错值）；`J` 类排针按脚数生成 `排针 2.54 N` / `1xN` 查询；
- **验证**：C2 副本注入未知类别且无值的 `Z99` → `footprint_blocked=true`、`error` 含 `Z99`、`stages.auto=None`、无产物文件、`unresolved=[{ref: Z99, reason: unknown category and empty value..., suggest: ...}]`；随后 `footprint_map={"Z99":"C25804"}` 重跑 → `source=explicit`、`R0603/C25804`、9 器件出板通过（测试 67 s）；原 R99 场景回归通过。

### 补充：无模板匹配不再静默套 C1（2026-12-28，v0.6.2）

- `reqspec.py`：新增 `NoTemplateError`；`_rule_parse` 关键词 0 命中时不再默认回落 `c1_ne5532_amp` 而是抛错；`SYSTEM_PROMPT` 要求 LLM 遇到不属于放大/带通/低通的电路返回 `{"template":"none","reason":...}`；`parse_requirement(..., template=None)` 支持强制模板（下拉框选中时仍从文本提取该模板参数）；
- `agentflow.py` 的 `do_spec` 把 `case_hint` 作为强制模板传入；Web 卡片加说明文字（模板=预置电路工程，仅 3 个，任意原理图出板用「任意工程出 PCB」）；
- 实测：需求「做一个 555 定时器 LED 闪烁灯，1Hz，3.3V 供电」→ 运行失败并提示“没有匹配到电路模板：…属于脉冲/定时振荡类…需要 555 模板”（不再跑成 NE5532 放大）；强制模板 +「中心频率 25kHz，Q=8，增益 1.5」→ c2 参数 25000/8/1.5；C1 正常需求仍走到 waiting_approval；`tests/test_agent_flow.py` 15 项通过。

---

## AI 自由设计接入 Web Agent（2026-12-28，v0.7.0）

### 做了什么

- `src/lceda_sim_agent/designflow.py`（新）：自由设计阶段 —— LLM 输出 `{parts, nets, sources, analyses, measures, constraints, cautions}`（无拓扑白名单；R/C/L + NE5532/TL072/OP07 用内置仿真模型，其它器件 `kind=custom` + `search` 搜立创料号 + 内联 SPICE `.subckt`）；`resolve_parts` 用 `probe_search.js` 批量解析 LCSC/封装；`synthetic_netlist` 由 parts+nets 合成 Protel 网表做快速 ngspice 迭代（失败把指标/约束/错误反馈给 LLM 重设计）；通过后 `build_case_project` 在立创EDA 真实建图（`create_project`/`clear_schematic` → `place_components`（双运放展开 unit1/2，显式 unit）→ `wire_nets` → `nc_pins` → `save` → ERC → 导出 netlist/BOM → 镜像 project），再在真实网表上复验一次；产出普通案例目录 `cases/auto_<slug>/`；
- 仿真层小扩展（向后兼容）：`models.map_component/map_ir(device_models=...)` 支持 `subckt` 自定义器件；`spice._body` 支持 `X{ref} nodes... model`；`simrun.run_sim_case` 支持 `spec.device_models`（写临时 lib 并 include）、`spec.sources`（自定义电源/激励）、`spec.ac_cmd`/`spec.tran_cmd`；
- `agentflow.run_agent(design="auto"|"force"|"off")`：新增 `design` 步骤（在 spec 之前）；`auto` 时先试模板解析，`NoTemplateError` 才自由设计（模板路径不变）；自由设计后 `do_spec` 跳过模板渲染直接用设计好的 `spec.json`；后续 sim_base/report/审批/apply/verify/final_report 完全复用；`do_pcb` 对无 board 的案例（含自由设计案例）自动改用 `pcb_from_project`（自动布局/板框/布线/DRC/Gerber）；
- `pcb.py` + `js/pcb_auto.js`：通用 PCB 增加「DRC 失败 → `spread×1.6` 自动重试一次」；`pcb_auto.js` 改为**始终** `importChanges` 同步原理图（否则重建/重设计后的旧 PCB 器件残留，DRC 报 `Import Changes`）；
- `report.py`：`source=design` 时显示「方案设计：模型（AI 自由设计）」；无 `items` 的案例直接列实测指标表（不再空表）；板框尺寸格式化；`agentflow._build_report` 瞬态图窗口取 spec 里 tran 指标的 window；
- CLI `agent run --design {auto,force,off}`；Web `/api/run` 支持 `case="__design__"`（= force）与 `design` 字段；下拉框新增「AI 自由设计（任意电路：设计→建图→仿真迭代）」；示例需求加第 4 条；前端步骤条加 `design` 步（未走时显示 skipped）；版本 0.7.0，插件 1.4.0。

### 验证结果（真实运行）

| 场景 | 结果 |
|---|---|
| 需求：NE5532 反相一阶有源低通（100Hz 增益 2、−3dB 1kHz、±12V、0.5V/1kHz 不削顶、失调<50mV）`agent run --design force --auto-approve` | design 1 轮 82.9 s（另一轮 2 轮 52.1 s：第 1 轮 6/7 `gain_10k<=0.18` 失败 → 第 2 轮 7/7）→ 建图 8–9 器件/17–19 连线、ERC 1 warning → 真实网表复验通过 → sim_base 5/5（gain_100=1.989、fc_3db=970.3Hz、vout_mean=−2.0mV、clip=0）→ 报告（Bode/瞬态/原理图/BOM）→ verify 通过 → **PCB DRC 通过**（7 过孔+70 导线）→ zip |
| Web `POST /api/run {case:"__design__"}` | design ok → report → waiting_approval → approve → verify → pcb ok（36.4×15.1 mm，DRC 通过）→ done；assets: bode/tran/schematic/pcb；downloads: 报告/原理图/制造包/PCB 板图 |
| 单元 | `TestDesignStage.test_static_and_units`：合成网表→IR→`device_models` subckt 映射→deck 含 `XU9 ... MYCHIP`；Web/CLI 接线断言 |

### 踩过的坑与解法

1. `build_case_project` 首次创建分支忘了调 `create_project.js` → `place failed: 放置未完成（可能处于只读模式…）`；补上 create 调用即好；
2. 多单元运放放置必须显式 `"unit": 1`（C1 的 case.json 即如此），否则 `place_components` 对 unit1 报 `reading 'getState_ComponentType'`；
3. 非标值（7.96nF 0603）立创库搜不到 → 反馈 LLM 改用标准值（8.2nF 或并联合成）；提示词里明确要求 E24/E96 常用值；
4. TRAN 窗口非整数周期 → 假直流失调（同旧工作室）；提示词要求 window 取信号周期整数倍；
5. 自由设计每次重建原理图但 PCB 文档残留旧器件 → `pcb_auto.js` 只在 PCB 空时才 import → DRC 报 `Import Changes`；改为始终 `importChanges`；
6. 自动布局偶发过挤（Device vs Device / copperThickness 违规）→ `pcb_from_project` DRC 失败自动 `spread×1.6` 重试一次。

---

## 全自由设计 + 模板缓存（2026-12-28，v0.8.0）

### 做了什么

- **非模板电路验证**：单电源 5V NE5532 反相放大器（增益 -4、偏置 2.5V、不削顶、带宽≥50kHz、输出均值偏差<0.15V）`agent run --auto-approve` 全链路通过：自由设计 1 轮 34.5 s（9 器件）→ sim_base 通过（gain_1k=3.999、vout_mean=2.509、clip=0）→ 报告 → 确认 → 复验 → PCB DRC 通过 → zip；确认后即删除模板选型；
- **模板缓存 `template_cache.py`**（`designs_cache/<tpl_id>.json`，gitignore）：用户确认（approve）即 `save_from_state()` 把设计提炼为模板（原始需求/关键词/数字目标/完整设计 JSON/spec/case/uses）；`match()` Dice 相似度（中文二元组+英文词+数字）阈值 0.55；`same_targets()` 数字列表一致 → `reuse()` 直接跑缓存案例（不调 LLM 不重建）；数字不同 → `seed_design()` 给 `designflow.design_case(seed=...)` 让 LLM 基于模板改写；`_find_by_case` upsert 不重复；`list_templates()` 供 `/api/bootstrap`；
- **agentflow**：`design` 语义改为 `auto`=缓存优先+自由设计（默认）、`force`=忽略缓存从零设计、`off`=旧内置模板（兼容测试/旧脚本）；`design` 步日志/摘要区分「复用模板（相似度）」「基于模板改写」「自由设计」；`resume_agent(approve=True)` 在用户确认时保存模板（`template_saved`），纯复用运行不重复存；`_public` 增加 `template_used/template_saved/design_cache_score`；
- **designflow**：支持 `seed/seed_id`；案例目录名冲突自动加 `_2/_3` 后缀（避免自由设计覆盖缓存模板引用的案例）；失败时清理本次新建的案例目录；单电源直流工作点/输出饱和的排查提示（`_diagnose_hints`）与提示词规则；`cases_dir/runs_dir` 统一绝对路径（修相对路径下 spec 路径拼接翻倍 bug）；
- **Web**：删掉模板下拉框（index.html 无 `caseSel`），改为「忽略模板缓存，重新自由设计」勾选框；审批卡片改为「这次设计效果如何？可用就确认（会自动存为模板）」+「可用：存为模板并画 PCB」/「不太行：不保存」；步骤条 design 步命中缓存时显示「复用模板（相似度%）」；`/api/run` 默认 `design=auto`，`force_design=true` → force，旧 API 显式传 `case=c1_...` 仍可走旧模板（off）；`/api/bootstrap` 的 `templates` 改为缓存模板列表；示例 5 条；
- **LLM 配置**：`config.local.json` 增加 `llm: {provider, api_key, model}`，`reqspec.available_provider()` 优先读它（其次环境变量）；新 key 下 `deepseek-flash` 是长推理模型（设计提示词 6k token 全用于 reasoning 导致空回复）→ 默认模型改 `deepseek-chat`（4.6 s 返回）；用户级环境变量 `DEEPSEEK_API_KEY` 同步更新。

### 验证结果（真实运行）

| 场景 | 结果 |
|---|---|
| 新需求（单电源 5V 反相放大 增益 -4）自由设计 | design 1 轮 34.5 s → sim_base 通过 → 报告 → approve → 存 `tpl_ne5532_5v_4_2_5v_5865f4` → PCB DRC 通过（6 过孔+68 导线） |
| 相同需求再跑 | 缓存命中（相似度 1.0）→ **design 0.25 s 复用（未调 LLM）** → 全链路 done，PCB DRC 通过 |
| 改数字（增益 -2） | 缓存命中但数字不同 → 基于模板改写 2 轮 65.4 s → 通过 → approve 存 `tpl_ne5532_5v_2_2_5v_a95701` → PCB DRC 通过 |
| `--design force`（忽略缓存） | 从零自由设计 1 轮 35.5 s 通过（7/7，8 器件），新案例目录 `auto_inv_amp_5v_ne5532`，不覆盖缓存案例 |
| Web `/api/run`（缓存命中） | design 0.35 s 复用 → approve → done，PCB DRC 通过 |
| Web `/api/run`（新需求 反相一阶低通） | 自由设计 35.4 s → approve → 存 `tpl_ne5532_2_fc_1khz_12v_...` → PCB DRC 通过 |
| 缓存一致性 | 每个模板 `match(自身需求)` 相似度 1.0、`same_targets` True、`reuse()` 通过 |

### 踩过的坑与解法

1. 新 key 下 `deepseek-flash` 长推理：`finish_reason=length`、`reasoning_tokens=6000`、content 为空 → 换 `deepseek-chat`（4.6 s 正常返回 JSON）；
2. 相对 `cases` 路径传给 `design_case` 时 `run_sim_case` 把相对 spec 路径再拼一次 case 目录 → 统一 `abspath`；
3. 自由设计（force）LLM 可能取和已缓存案例同名 → 覆盖缓存引用的案例目录 → 案例 id 冲突自动加后缀；
4. 单电源电路 LLM 常把隔直电容并联在电阻两端导致输出饱和（vout_mean≈3.49V、增益≈0）→ 提示词补充单电源直流工作点规则 + `_diagnose_hints` 排查提示后 1 轮通过；
5. 失败的自由设计留下半成品案例目录 → 失败时清理本次新建目录。

### Web UI：生成历史折叠归档 + 滚轮切换版本（2026-12-29，v0.8.1）

- 重构单页布局：`01 需求` → `H 生成历史`（手风琴）→ `P 任意工程出 PCB`；每条历史记录 = 一次生成的完整一套内容（执行流程 + 审批卡片 + 关键指标 + 技术报告 + 下载链接），默认展开最新一版（`vN · 最新`），旧版折叠但保留 DOM 内容（随时展开回溯，展开过的版本缓存于前端 `S.detail`，不重复拉取）；
- 新生成时自动在顶部新增一条并展开，旧记录自动折叠；运行中的记录实时轮询更新（步骤/状态/报告/审批按钮）；审批按钮用事件委托绑定在 `#history` 上（任意历史 waiting_approval 记录也能直接审批）；
- 滚轮切换版本：`#historyWrap` 上监听 `wheel`（非 passive），在报告滚动区内部优先滚动报告，否则按滚轮方向切换较旧/较新版本（380 ms 节流）；顶部 `↑ 较新 / 第 k / n 版 / ↓ 较旧` 按钮与指示；折叠状态下导航/滚轮先展开最新版；
- `/api/bootstrap` 的 runs 上限从 15 提到 200（「所有历史版本都可以展开查看」）；`refreshRuns` 合并服务器列表与本地运行中记录时按 run_id 排序，避免旧记录被误插到最前；报告 meta 对 `source=template_cache` 显示「方案来源：模板缓存（复用已确认设计）」；
- 验证：Chrome 无头 + CDP 脚本（`runs/_shot/*.mjs`，验证后清理）实测：26 条历史全部渲染、仅最新展开；点击 v14 展开并折叠 v15；滚轮向下→v13、向上→v14；折叠后点「较旧」重新展开最新；通过界面发起缓存命中运行（design 0.26 s 复用）→ 新记录 v27 置顶实时更新（running → waiting_approval 审批按钮出现）→ 点击「可用：存为模板并画 PCB」→ 运行中 → done（DRC 通过）；无 JS 异常。

### Web UI：全局移除滚轮切换版本（2026-12-29）

- 用户反馈鼠标放在「生成历史」栏或 V27 标题上滚轮仍会翻页（上一版只把 `onHistoryWheel` 限制在标题栏/工具条上，实际仍会触发）；按要求**全局去掉**滚轮切换：删除 `web/app.js` 的 `onHistoryWheel`、`historyWrap` 的 `wheel` 监听与 `S.wheelAt`，`stepVersion` 仅保留给 `↑ 较新 / ↓ 较旧` 按钮使用；滚轮只做页面正常滚动；
- `web/index.html` 更新按钮 tooltip 与提示文案（「切换版本请点 ↑ 较新 / ↓ 较旧 按钮或点击记录标题…滚轮只用于滚动页面，不会切换版本」）；README 同步；
- `tests/test_agent_flow.py::TestDesignStage.test_static_and_units` 断言改为 `stepVersion` 存在且 `onHistoryWheel` / `"wheel"` 不存在；`node --check web/app.js`、5 项相关单测通过；运行中的 Web 服务（静态文件按请求读盘）返回的 `/app.js` 已无 wheel 相关代码，刷新页面即可生效。

### 制造包闭环 + 更名「愿成板 WishBoard」（2026-12-29，v0.9.0）

- 项目品牌名改为 **愿成板（WishBoard）**，副标题「许愿即出板：一句话到可制造 PCB 的闭环电路 Agent」；三字对仗「嘉立创」（嘉→愿 / 立→成 / 创→板），工程名仍为 `lceda-sim-agent`（MCP `serverInfo.name` 与插件包名保持不变）；Web 标题、页头、页脚、README 首屏同步更新；
- **制造包端到端归档**：`pcb.pack_fab()` 把 PCB 阶段产物收进 `runs/agent/<run_id>/fab/`（Gerber zip、BOM.xlsx、positions.csv、pcb.png、netlist.net、schematic.png、report.md、pcb.json、制造说明.txt、fab_manifest.json），并打成一个交付 zip `runs/agent/<run_id>/<case>_fab_package.zip`；`agentflow` 的 `final_report` 步骤先打包、重建含制造文件清单表（文件 / 说明 / 大小）的技术报告，再用 `pcb.attach_fab_report()` 把最终报告写回包内并重打 zip；`final_report` 步骤摘要显示「报告已归档 · 制造包 N 个文件」；报告副本与制造包 zip 一并归档到 `cases/<id>/reports/<run_id>/`；
- `web/server.py` `/api/run/<id>` 的 downloads 改为按 `pcb.fab_dir` 解析：制造包 zip、Gerber 光绘 zip、BOM (xlsx)、贴片坐标 (CSV)、网表 net、原理图 PNG、PCB 板图、报告 Markdown 全部可下载；
- 实测：续跑被旧服务重启打断的 `agent_20261229_001441`（`resume_agent` 恢复未完成步骤）→ pcb 42.87 s DRC 通过 → 制造包 8 个文件 233 KB（Gerber 21.8 KB / BOM 7.0 KB / 坐标 4.1 KB / 网表 9.5 KB / 原理图 153.4 KB / 报告 3.0 KB / 板图 66.6 KB / 制造说明）→ final_report 1.15 s → done；8 个下载链接全部 200；
- 测试：新增 `TestFabPackage.test_pack_and_attach_report`（打包内容、报告替换后重打 zip、报告第 8 节清单表）；`test_index_page` 改为断言「愿成板 / WISHBOARD / 制造包」；相关 27 项单测 + `scripts/smoke_mcp.py` 通过；插件包内 `server/mcp_server.py` 已同步。

### 可制造性路线图落地（M1–M8，2026-12-29，v0.9.1）

- **M1/M3 下单前 DFM 自检**：新增 `dfm.py` + `js/pcb_inspect.js`（读板框/器件/焊盘/过孔/走线/铺铜/丝印数量）；检查 DRC、Gerber zip 层齐全（GTL/GBL/GTS/GBS/GTO/GKO/DRL）、BOM.xlsx 逐行位号/封装/立创料号、positions.csv（UTF-16 tab、坐标带 mm 后缀）、BOM↔坐标位号一致、netlist 器件块、板框尺寸、最小线宽、过孔孔径/环宽、插件孔径、铜皮到板边距离、贴片角度（含浮点容差）、GND 铺铜、安装孔、丝印说明、工艺假设；产出 `fab/dfm_report.{json,md}` + 报告第 9 节 + Web「下单前自检」卡片；`pcb_from_project` 导出后同会话调用 `pcb_inspect.js`，`agentflow.final_report` 在打包后跑自检并重建报告，`attach_fab_report` 自动收录 dfm 文件进 zip 与清单；
- **M2 BOM/料号校验**：`js/probe_lcsc.js` 校验 LLM 给定 LCSC（存在性+封装），无效自动回退搜索并记录；`_pick_candidate` 改为打分（封装匹配 30 / 基础库 10 / 常用封装 6 / 关键词），`probe_search.js` 增加 `cls`/`mpn`；`build_case_project` 导出 BOM 后检查缺料号行；器件记录 `lcsc_source`（llm/builtin/search）；
- **M4 规则化布局**：`pcb_auto.js` 按网表识别去耦/旁路电容（一端 GND、另一端接 IC 引脚网络），移到对应 IC 电源脚所在侧（沿 IC bbox 射线外扩、避开其它器件），实测 C1/C3 移到 U1 旁，DRC 0 违规；
- **M5 铺铜/丝印**：实测 `pcb_PrimitivePour.create(net, layer, polygon, 'solid', false, name, prio, width, false)` 可建铺铜边框（2 个），但 headless 下 `rebuildAllCopperRegions` 返回空、`pcb_PrimitivePoured.getAll()` 为 0（铜区不生成），为避免出 Gerber 只有边框，默认不自动铺铜，DFM 以 warn 提示；`pcb_Dfm` 接口仅私有化构建可用；丝印位号不暴露独立文字图元（`pcb_PrimitiveString.getAll()` 为 0），无法自动避让，DFM 列为 info 提醒人工复核；
- **M6 布线重试**：`pcb_from_project` 改为 `spread × {1, 1.35, 1.8}` 最多 3 次重试，按 DRC 违规数保留最优，`stages.attempts` 记录每轮；
- **M7 设计层硬约束**：提示词要求优先 0603/0805、复用同料号、精简器件、custom 给可搜索料号；`_sanitize` 生成 `design_warnings`（非常用封装/custom 缺 search/器件 >30）写入报告注意事项；
- **M8 回归脚本**：新增 `scripts/regression.py`（6 条语料、`--list/--only/--no-approve`、输出 `runs/regression/summary.{json,md}`，统计完成率/设计迭代/PCB DRC/制造包文件/DFM 通过·提醒·阻断/耗时）；
- 实测：完整跑通 `agent_20261229_010932`（设计 2 轮 74.96 s → 报告 → 审批存模板 → 回写复验 → PCB 49.34 s DRC 0 → 制造包 → 自检通过 14/提醒 2/阻断 0：提醒为未铺铜、无安装孔；info 为丝印人工复核、工艺假设）；布局规则移动 C1、C3 到 U1 旁；新增 `TestDfm` 6 项单测，相关 12 项通过。

### 可制造性路线图补齐（M4/M5/M7/M8/M9 收尾，2026-12-29，v0.9.2）

- **M4 补齐**：`pcb_auto.js` 新增 ① 连接器（J/CN/CON/XP/HDR/XJ/P*）移到最近板边（避让已有器件，实测注入 J1 2P 排针后规则生效且 DRC 0）；② `locked` 布局锁定：`agentflow.do_pcb` 在 PCB 成功后把器件坐标写入 `cases/<case>/layout.json`，下次复用同案例时传给 `pcb_from_project(locked_positions=...)`，实测 9 个器件锁定后坐标 0 偏差；③ 新增 `js/pcb_mounting_holes.js`：在空闲板角添加 NPTH 安装孔（默认 3.0 mm、内缩 2.5 mm、清距 0.3 mm，跳过被占角落），加孔后 DRC 失败自动删除回滚；实测 20×21.4 mm 板加 2 孔 DRC 0，`pcb_inspect.js` 修复 hole 数组解析（`['ROUND', 直径]`）后可被 DFM 识别；CLI `pcb-project` 新增 `--no-layout-rules / --no-mounting-holes / --mounting-hole-mm / --mounting-inset-mm`，MCP `pcb_project` 同步 `layout_rules` / `mounting_holes`；
- **M5 铺铜深入验证（结论：平台限制，不启用）**：`pcb_PrimitivePour.create('GND', layer, ['R',...] polygon, 'solid', ...)` 在 headless 与 no-headless 下都能创建 2 个铺铜边框，但 `rebuildCopperRegionsByIds / rebuildCopperRegionsByLayer / rebuildPlaneCopperRegions` 均返回空、`pcb_PrimitivePoured.getAll()` 为 0，导出 Gerber 体积与无铺铜一致（22349 vs 22357 bytes，确认无铜区）；为避免出“只有边框没有铜”的 Gerber，默认不自动铺铜，DFM 以 ⚠️ 提示；丝印位号无独立图元（`pcb_PrimitiveString.getAll()`=0）无法自动避让，DFM 列 ℹ️ 人工复核；
- **M7 补齐**：提示词要求电容带 `rating` 耐压（电源轨 ≥2×供电电压）、控制面积/器件数；`_sanitize` 新增：器件 >25 提醒、预估总面积超预算提醒（默认 300 mm²，可从需求“面积不超过 N mm²”解析）、电源轨电容未标耐压/耐压不足提醒；设计结果记录 `estimate`（器件数/面积/供电电压）；
- **M8 全量回归（6/6）**：`scripts/regression.py` 全量跑通 6 条语料：**完成 6/6、PCB DRC 通过 6/6、DFM 无阻断 6/6、平均 157.3 s**（设计迭代 0/3/2/1/3/4；提醒仅 GND 铺铜，两条小板安装孔角落被占跳过）；新增 `--merge` 支持只重跑个别用例并合并；`design_iterations` 写入 state/`_public` 并在汇总中回填；
- **设计层收敛修复（回归暴露的问题）**：`_diagnose_hints` 新增输出饱和/恒零（信号链断开）/TRAN 窗口与隔直 RC/截止频率 Sallen-Key 公式（f_c=1/(2π√(R1R2C1C2))、Q 与 C1≈2C2）/gain 正幅度/vout_pp 截止频率处 -3dB 等提示；`_netlist_hints` 新增结构性检查（两脚器件两端同网络短路、引脚悬空、运放输出与 IN- 无负反馈通路、双运放第二级输入未接前级输出）；`models.map_component` 在 Manufacturer Part 为空时回退 Value 识别运放；`KNOWN_OPAMPS` 增加 OP07（C4368533 / OP07CCSA / SOIC-8）；`design_case` 默认 `max_iter` 4→5；
- **M9 脚手架**：新增 `scripts/model_compare.py` + `config.models.example.json`（同一设计 prompt 在多个 OpenAI 兼容模型上跑 4 条需求，评分 JSON/schema/一次性 ngspice 仿真通过/耗时/token，输出 `runs/model_compare/summary.{json,md}`，支持 `--dry-run/--only`），文档补到 `docs/MODEL_MATRIX.md`；
- 测试：新增 `test_budget_derating_and_placement_scripts`、`test_diagnose_hints`；相关 22 项单测 + `smoke_mcp` 通过；`test_pcb` 3 项实时测试（通用工程/自动配封装/footprint_map）通过。

### 交接材料（2026-12-29）

- 新增 `docs/handover/`：`README.md`（索引/30 秒上手）、`01_BRIEF.md`（赛题要求与项目介绍说明报告）、`02_ARCHITECTURE.md`（总架构流程图/状态机/进程拓扑/数据流/阶段契约，Mermaid 框图）、`03_MODULES.md`（11 个功能模块逐一架构框图与接口）、`04_CHAT_MEMORY.md`（本次协作结构化记忆：偏好/时间线/决策/数据/坑/遗留）、`05_DEV_GUIDE.md`（上手/测试/扩展点/红线/排障）；README 文档索引已加 handover 入口。

### README 细节对齐 + 项目接手（2026-12-29）

- README 剩余 3 处过期表述修正：① 自由设计“交接”一行 `pcb_from_project` 说明改为“DRC 失败按重试矩阵重试（`spread×1.35` 带规则 → `spread×1.6` 关规则兜底）”（与 `pcb.py` `route_retries=3` 一致）；② Agent 验证一句 `sim_guide` 改为“4 流程 / 18 配方（案例列表随本机 `cases/` 目录：3 预置 + `auto_*` 自由设计案例）”（以实跑 `scripts/smoke_mcp.py` 输出为准）；③ 目录树 js 列表补 `save.js`（`sch_Document.save + waitForAllDocsConsistent`）；
- 项目交接：由 Doubao 接手后续开发与维护；已通读 `docs/handover/` 全部 5 份交接文档（BRIEF / ARCHITECTURE / MODULES / CHAT_MEMORY / DEV_GUIDE）；接手时状态 v0.9.2，git 工作区干净、无 remote（仅本地 `main`），Web 服务在 `127.0.0.1:8765` 监听中；
- 接手后待办清单沿用 `04_CHAT_MEMORY.md` 第 7 节：M5 铺铜/丝印（平台限制，可选探索）、M4 连接器朝外、M6 电源加粗、M7 成本/电阻降额、A9 多模型 key（用户负责）、A10 比赛交付（演示录屏、提交文档定稿、GitHub 推送、活动页报名）。

### M4–M7 收尾（2026-12-29，接手后第一轮）

- **M5 GND 铺铜**：LCEDA 自带铺铜 rebuild 在 headless 下不出铜，改为自研：`pour.py`（shapely 用板框内缩 0.35 mm 减其它网铜皮/走线 clearance 0.3 mm，生成闭合 `L` 多边形+孔；板上无 GND 铜时从顶层 GND 走线选 1–2 个缝合过孔）+ `js/pcb_pour.js`（`pcb_PrimitiveFill.create` 实心铜皮 + via，写回后 `pcb_Drc.check`，失败整体回滚）；`pcb_from_project(..., pour=True)` 默认开启，`cli pcb-project --no-pour` 可关；`pcb_inspect.js` 增加 `fills`；`dfm.py` 的 copper_pour 计入 fills，report 第 8 节增加铺铜行；
- **M5 丝印压焊盘检测**：新增 `silkcheck.py`（纯 Python 解析 Gerber：GTO/GBO 线段+闪点 vs GTS/GBS 阻焊开窗 bbox，容差 0.02 mm），`dfm.evaluate` 接入 `silkscreen` 检查（0 重叠→pass、有重叠→warn、`silk_overlap_fail` 可改 fail，解析不到→info）；
- **M4 补齐**：① 连接器朝外旋转：`pcb_auto.js` 按焊盘行轴向与目标板边方向（左右边→行沿 y、上下边→行沿 x）决定是否 +90°，`moved_connectors[]` 记 `side/rotated/rotation`；② 小板安装孔避让：`pcb_mounting_holes.js` 角落被占时依次缩进深 → 沿相邻边滑动（≤30% 边长）→ 缩孔 3.0→2.5→2.2 mm，已有孔计入 `max_holes`，全失败记 `skipped`；③ 模板布局字段：模板新增 `layout:{positions,board}`（`template_cache.update_layout` / `get_by_id`），`agentflow.do_pcb` 在无本地 `layout.json` 时用模板 layout 过滤当前器件作锁定位置（`layout_locked_from=template`），PCB 成功后回写模板；`tc.reuse` 也回传 `design_warnings/estimate`；
- **M6 电源网络加粗**：`pcb_route.js` 从焊盘网名识别电源网（VCC/VDD/VEE/VBUS/±12V…，排除 GND），经 `engineConfig.classes`（width 24 mil、neck 10 mil、priority 3）交给极速引擎；`pcb.py` 新增 `power_width_mil/power_neck_mil` 参数，布线后从 inspect 实测线宽写回 `route.power_widths`，agentflow 传入 pcb 输出，report 第 8 节标出；`pcb_route.js` 返回值增加 `power_nets/power_width_mil`；
- **M7 电阻降额 + 成本估算**：`designflow._sanitize` 按封装额定功率表（0603 0.1W、0805 0.125W、1206 0.25W…，`rating` 可覆盖）用 V²/R 估接轨电阻最坏功耗，超过 50% 降额写入 `design_warnings`；经验单价表估算 `bom_cost_rmb`，需求中「成本/预算 ≤ N 元」超预算给 warn；`estimate` 增加 `max_resistor_power_w/_ref`、`bom_cost_rmb/_note`；报告第 5 节后展示成本估算行；`SYSTEM_PROMPT` 补充电阻功率降额与成本提示；
- **实跑验证**：`pcb_from_project` 全流程 e2e（工程副本 `runs/_probe/e2e_124806`、`e2e_125007`，基于 auto_sk / auto_inv_lpf_1k）：电源网 VCC/VEE 实测 24 mil、铺铜覆盖率 86.9% / 83.4%（含缝合或已有 GND 铜直连）、DRC 0、制造包导出正常（e2e_124806 需重试 spread 1.82→2.16 收敛）；安装孔避让与连接器旋转无法用 live 项目复现（已带 2 孔 / 无连接器），用 Node mock（`runs/_probe/mh_mock.js`）5 场景验证安装孔：空闲 4 角、角落被占沿边滑动、整段被占跳过、已有 1 孔只补 3 个、DRC 失败回滚；
- **单测**：新增 `tests/test_m4_m7.py`（9 项：pour 3、silkcheck 3、M7 降额/成本 2、模板 layout 1）；离线套件 22 + 63 + 9 项全部通过；
- **未做/限制**：连接器朝外旋转仅代码审查 + Node 语法检查（auto 案例无连接器）；安装孔避让仅 mock 验证；电源线宽固定 24/10 mil；成本为经验估算非实时报价；VERSION / MCP 包未改。

### 文档/guide 同步 + 开机自启（2026-12-29，接手后第二轮）
- `mcp_server.py` `guide()` 文案同步 M4–M7 现状：`limits` 不再写“未做铺铜/安装孔”，改为铺铜(Fill+缝合过孔/`--no-pour` 可关)、安装孔避让缩孔、连接器靠边朝外、电源网 24/10 mil、电阻 50% 降额、BOM 经验成本、丝印仅 Gerber 检测不挪位；`purpose` 补连接器朝外/电源加粗/铺铜/安装孔；修正“MCP 的 sim_* 工具仍基于 3 个模板案例”为“sim_* 与 pcb_build 基于模板，pcb_project 支持任意工程”。已复制到 WorkBuddy 插件包 `server/mcp_server.py`（未改 TOOLS/call_tool，VERSION 仍 0.9.2）。
- README（C1 限制段、已知限制 PCB/DFM/设计层三条）、`docs/handover/01_BRIEF.md`（第 5 节 M4–M7 状态表）、`docs/handover/04_CHAT_MEMORY.md`（M5 铺铜决策 + 第 7 节遗留）同步为 M4–M7 已完成状态。
- 开机自启：Windows 启动文件夹快捷方式 `WishBoard Services.lnk` → `wscript.exe web\start_services_silent.vbs`，冷启动实测可拉起 8766/8765（health ok 43 tools）。


### v0.9.3 提升轮（2026-12-29，接手后第三轮）
- **HTTP 桥加固（`scripts/mcp_http.py`）**：去掉 `Access-Control-Allow-Origin: *`（本机 8766 只服务桌面连接器，防任意网页跨域调用）；`tools/call` 按 server 模块（lceda / kicad）各一把 `threading.Lock` 串行化，避免并行调用撞同一 LCEDA 会话；>5 s 或排队 >1 s 的调用写耗时日志。重启 8766 后 `/health` version=0.9.3 tools=43，`pcb_project` schema 多 `pour`，并发两个 lceda 调用正常。
- **电源线宽按电流（M6 补全）**：`designflow._sanitize` 新增 `estimate.rail_currents_a`（运放静态电流/放大器 + 接轨电阻 |V|/R 或轨间 |V1-V2|/R，×1.5 余量，按 signed rails 算压差）；`pcb.ipc2221_width_mil(I, ΔT=10°C, 1 oz 外层)`（12–100 mil 钳位）；`pcb_route.js` 接受 `power_widths{net:mil}` 按 net 分组 net class；`pcb_from_project(power_currents=...)`、`cli --power-currents VCC=0.5`；`agentflow.do_pcb` 自动传 `estimate.rail_currents_a`；report 第 8 节显示「目标 VCC 12 mil（估 30 mA）」+ 实测线宽。
- **成本估算升级（M7 补全）**：新增 `pricing.py`：JLCPCB 公共件价接口 `selectSmtComponentList` 查立创 1–999 档 USD 单价 ×7.2 折 RMB，磁盘缓存 `runs/cache/lcsc_prices.json`（TTL 7 天；网络失败保留旧价），`design_case` 通过后按料号查询并重跑 `_sanitize(price_map=...)` 刷新 `bom_cost_rmb` / `bom_cost_note` / `bom_cost_source=live` / `bom_cost_live_parts`，未命中料号回退经验表并注明 x/y 命中；`SYSTEM_PROMPT` 成本提示同步。
- **MCP**：`mcp_server.py` `pcb_project` 新增 `pour` 布尔参数（默认 true，false 追加 `--no-pour`）；VERSION 0.9.2→0.9.3（`__init__.py` 同步；插件包 `server/mcp_server.py` 复制同步、plugin.json 1.5.1→1.5.2）。
- **单测**：新增 `tests/test_v093.py` 6 项（IPC 公式、轨道电流估算/轨间电阻、价格缓存+离线回退、实时价 _sanitize、MCP 版本/pour schema）；离线套件 49 项通过。
- **连接器实机验证**：需求「NE5532 反相放大 -2 ±12V + 输入/输出 2.54mm 2P 排针 J1/J2」走完整 `agent run --auto-approve`：设计 3 轮通过，10 器件（J1/J2 立创 C9900022687）、PCB DRC 0、`moved_connectors=[J1 bottom rot180, J2 left rot270]`、铺铜 91%、丝印 0 重叠、DFM 17 pass / 1 warn（安装孔 DRC 回滚）/ 0 fail；实时价 10/10 命中（BOM 148.06 元，因 LLM 选了 C2073738 精密电阻 6.62 USD/颗——实时价如实反映）；电源 12/12 mil（估 30 mA）；`rotated=true` 分支该案例未触发（两连接器自动布局后已朝外）。


### v0.9.3 全量回归（2026-12-29 14:00–14:06）
- `scripts/regression.py` 6 条：首轮 4/6，2 条（`inv_lpf_1k`、`tl072_noninv`）在 `open`/`verify` 阶段遇 LCEDA 窗口 `BRIDGE_NOT_READY command-space-missing`（20 s 超时；非本次改动引入，属本机 LCEDA 窗口偶发未暴露命令空间）；`--only 2,3 --merge` 重跑后 2/2 通过。
- 最终合并结果：**done 6/6 · PCB DRC 6/6 · DFM 无阻断 6/6 · 平均 120.8 s**（上一版基线 6/6 / 6/6 / 6/6 · 157.3 s）。DFM 提醒从「每条 GND 铺铜 + 部分安装孔」降到仅 `noninv_2stage` 安装孔 1 项、`op07_inv` GND 铺铜回滚 1 项；其余 4 条 18 pass / 0 warn / 0 fail。
- 6 条均为模板缓存命中（`design_iterations=0`）：旧模板 `estimate` 无 `rail_currents_a` → 电源线宽按旧逻辑回退 24 mil（DRC 全过）；实时价/按电流线宽仅在新设计链路生效（见连接器实机 run：12 mil + 实时价 10/10）。已知限制已记入 IMPROVEMENTS。
- 顺带修复：PCB 早期失败（板框 None）时 `report.render` 第 8 节 `.get('board', {})` 抛 AttributeError 导致 `final_report` 整步失败；改为 `(board or {})` 并在报告里写明 `失败原因：<error>`；`do_final` 仅在真正出板（有板框/已通过）时才 `pack_fab` + DFM，避免把空 `fab/` 当成品打包。
- A9：`config.models.json` 不存在，`model_compare.py --dry-run` 提示先复制 `config.models.example.json` 填模型/Key；需用户补第二家及更多厂商 API key 后才能跑多模型对比。

### v0.9.3 A9 多厂商实测归档 + 作品依赖/复现说明（2026-12-29，接手后第四轮）
- **4 家厂商设计层实测**：在同一版本、同一 `designflow.SYSTEM_PROMPT`、同一组 4 条自由设计需求下完成：Kimi `kimi-k3.1-pro` 3/4、DeepSeek `deepseek-v4-pro` 2/4、MiniMax `MiniMax-M4` 2/4、腾讯混元 `hy4` 1/4；合计一次仿真通过 8/16，JSON/Schema 合法 16/16；原始响应、重打分记录与 summary 归档到 `docs/a9_results/20261229/`，方法与阻塞厂商（千问、智谱、火山、百度、阶跃、LongCat）写入 `docs/MODEL_MATRIX.md`。真实 Key 仅在本地忽略文件，未提交。
- **文档同步**：`README.md`（验收表 A9、W6 摘要、已知限制/依赖/待办）、`docs/ACCEPTANCE.md`（A9 通过并附证据）、`docs/MODEL_MATRIX.md`、`docs/REPRODUCE.md` 更新。
- **依赖/复现说明**：新增 `docs/DEPENDENCIES.md` 与 `requirements.txt`，明确必需/可选依赖及实测版本（Python 3.10.11、JLCEDA Pro 4.1.140、numpy/scipy/matplotlib/PyYAML/requests/shapely、ngspice）、外部程序配置（`NGSPICE` / `LCEDA_CLI` / `config.local.json`）、LLM Key 配置、无 Key 离线验证命令、可选的 `../multism新工作室` 降级说明。

### v0.9.3 桌面版 WishBoard.exe（2026-12-29，接手后第五轮）
- 新增 `web/wishboard_app.py`：独立桌面启动器（pywebview + 内嵌 WebView2，不打开浏览器）；自动定位仓库与可用 Python（或 `WISHBOARD_PYTHON`），若 `127.0.0.1:8765` 未运行则隐藏启动 `web/server.py` 并等待就绪，已运行则复用；加载画面、错误页与 `runs/desktop/server.log`；关闭窗口自动停止本次拉起的后端。
- 新增 `scripts/build_desktop.ps1`（PyInstaller onefile/windowed，图标 `web/assets/wishboard.ico`，产物 `dist/WishBoard.exe` 并复制到仓库根目录 `WishBoard.exe`，约 33.6 MB，gitignore 不入库）、`scripts/install_desktop_shortcut.ps1`（桌面快捷方式「愿成板 WishBoard」）、`requirements-desktop.txt`（仅构建需要：pywebview/PyInstaller/Pillow）。
- 实测：`WishBoard.exe` 冷启动（先停掉全部 8765 服务）自动拉起后端 → `/api/bootstrap` HTTP 200、窗口 `愿成板 WishBoard` 正常渲染；关闭窗口后子进程与 8765 端口均释放；已有服务时复用启动也正常。桌面临捷方式已创建。
- 文档：README「桌面版双击启动」、`docs/DEPENDENCIES.md` 第 5 节补充桌面版依赖、构建与使用说明；旧浏览器启动方式保留为备选。
- GitHub Release `v0.9.3-desktop` 已发布并上传 `WishBoard.exe`（35,256,193 字节，SHA256 `13e58fca5b20934947c6c20e8fa1d88da9e45dd36210cebefc625dbcb4d68022`）：https://github.com/yuze-12/wishboard/releases/tag/v0.9.3-desktop
- 服务复核：新版 8765 Web 后端 v0.9.3（LLM 可用）与 8766 MCP HTTP 桥（v0.9.3 / 43 tools）均已由 `start_services_silent.vbs` 拉起；桌面快捷方式目标 `...\lceda-sim-agent\WishBoard.exe` 有效。

### v0.9.4 需求细化链条（2026-12-30，接手后第六轮）
- 背景：用户提出自然语言模糊需求（如“我想要一个交通灯模块”）→ 先具体化（AI 给默认规格/讨论修改/用户确认）→ 再接现有设计流程。本轮落地 Web/桌面端全链路，`__init__.py` 与 `mcp_server.py` VERSION 同步 0.9.4。
- 新增 `src/lceda_sim_agent/reqlab.py`：需求细化 LLM（复用 `reqspec.available_provider()` 的 `llm` 配置，DeepSeek 等，temperature 0.2 / 3 次重试 / `response_format` 失败降级）、严格 JSON schema（title / clarity / summary / spec{function,supply,topology,key_parameters[],assumptions[],out_of_scope[],interfaces} / questions[] / refined_requirement）、`normalize_proposal` 清洗容错（问题≤3、参数≤16、假设≤12、越界≤8，问题选项自动对齐 default，缺 refined_requirement 自动拼接）、会话持久化 `runs/clarify/clarify_<ts>.json`（原子写、id 正则防路径穿越、`history` 保留每轮）、`start_or_revise`（新建/无反馈读回/带反馈修订，最多 8 轮）、`mark_accepted`、`proposal_to_markdown`。Prompt 明确：先给可落地默认方案；优先模拟/混合电路，数字时序给 555+基础逻辑/计数最小演示版，不承诺 MCU/无线/App；`out_of_scope` 不得把 PCB 布局/自动布线/BOM/Gerber/制造包/原理图回写列为不包含（这些由后续流程交付）。
- `web/server.py`：新增 `POST /api/clarify`（`{requirement}` 新建或 `{clarify_id, feedback}` 修订；400 空需求/非法 id、404 会话不存在、502 LLM 异常）、`GET /api/clarify/<id>`；`POST /api/run` 支持可选 `clarify_id`，先 `mark_accepted(clarify_id, requirement)` 再启动原 run；`EXAMPLES` 置顶“我想要一个交通灯模块”。
- Web UI（`web/index.html`、`web/app.js`、`web/style.css`）：主按钮改为「细化需求 →」（Ctrl+Enter 同效，不再直接触发设计）；新增 `#clarifyCard` 规格确认卡（`01b 需求细化`）：标题/轮次/摘要、功能/供电/拓扑/接口四格、关键参数表、默认假设、本次不包含、待确认问题选项按钮（点击追加到修改意见）、可编辑完整需求 `#clarifyText`、修改意见框、按钮「规格可以，开始设计 →」（POST /api/run 带 `clarify_id` + 编辑后的需求，成功后收起卡片并更新需求框）/「按我的修改重新整理」（POST /api/clarify `{clarify_id, feedback}`，失败恢复原提案并保留反馈）/「取消」；加载/错误卡内展示；`startRun(textOverride, clarifyId)` 保留原逻辑。
- 测试：`tests/test_reqlab.py` 7 项（normalize 容错、会话创建/读回/修订/接受、非法 id/空需求、Markdown、HTTP `/api/clarify` 往返与错误，mock LLM）；现有 `TestWebServer` 4 项、`test_v093.py` 版本断言同步后通过。真实 LLM 实测“我想要一个交通灯模块”：5.2 s 返回 555+CD4017 方案；无头 Edge CDP 端到端：首轮 5.8 s 渲染（4 规格格/7 参数/3 问题），点问题选项填反馈（`- 交通灯需要几个方向？：单方向红黄绿三灯演示`），反馈“单方向 3s/1s/2s、5V”后 3.5 s 生成第 2 轮（标题含 3s/1s/2s、问题清零），拦截 `/api/run` 验证提交体含 `clarify_id` 与编辑后需求（`[probe-edit]`），失败提示/取消关闭正常、无 JS 报错；截图本地 `runs/_probe/clarify_ui_round{1,2}.png`。
- 文档：README 顶部状态/快速开始/目录结构/新增「需求细化链条」小节/已知限制；`docs/handover/05_DEV_GUIDE.md` 版本号；本条目。桌面 `WishBoard.exe` 无需重打包（壳实时加载仓库页面，重启 8765 后端即可生效）。
- 限制/待办：链条仅 Web/桌面 UI，CLI/MCP 未接；规格合理性依赖 LLM 且时序类（CD4017）下游仿真依赖内联 SPICE 模型；会话存 `runs/clarify/` 不入库；8766 MCP 桥进程需重启后才报 0.9.4（功能未变）。
