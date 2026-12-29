# W1–W6 仿真闭环基线验证记录（2026-12-25）

> 本文件是从原 README 移出的 W1–W6 详细验证表，供复现与验收核对；摘要见 README「W1–W6 仿真闭环基线（摘要）」。
> 对应验收表：`docs/ACCEPTANCE.md`（A1–A8）；周报：`docs/PROGRESS.md`；复现：`docs/REPRODUCE.md`。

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
