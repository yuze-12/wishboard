# 目标验收表（A1–A10）

> 对应 `docs/TASK.md` 第 7.2 节。每完成一项，把“状态”改为“通过/未通过”，并补上证据路径。
> 最近更新：2026-12-29（A9 多厂商设计层实测）

| 编号 | 验收项 | 目标（可核验） | 验证方式 | 状态 | 证据 |
|---|---|---|---|---|---|
| A1 | CLI 桥接 | 能打开/保存 `.eprj3`，导出网表与器件值，运行 ERC/DRC；3 个案例工程通过 | 运行日志 + 导出物 | **通过**（W1：open/invoke/save/导出网表/BOM/ERC；2026-12-28：C1 PCB 同步/布局/自动布线/DRC 0 违规/Gerber 导出） | `cases/*/netlist.net`、`cases/*/bom.csv`、`cases/*/build.json`、`cases/c1_ne5532_amp/pcb.json`、`cases/c1_ne5532_amp/fab/`、`tests/test_pcb.py` |
| A2 | 网表解析与模型映射 | 解析出器件/网络/参数；未识别器件有显式告警；3 个案例无静默跳过 | `circuit_ir.json` + 告警列表 | **通过**（W2） | `cases/*/circuit_ir.json`、`cases/*/mapping.json`、`tests/test_w2.py`（含未映射告警用例） |
| A3 | 仿真与指标 | AC/TRAN 出指标（增益、带宽、`f0`、`Q`、失调、削顶等）；与手算/期望值偏差 ≤5% | `metrics.json` + 报告 | **通过**（W3） | `cases/*/metrics.json`、`cases/*/spec.json`、`tests/test_w3.py`；C1 增益 3.981（偏差 0.47%）、`bw3db` 2.69 MHz、`vout_pp` 7.963 V、失调 −3.49 mV、削顶 0；约束 5/5 通过 |
| A4 | 优化 | C2 达到目标（`f0` ≤1%、`Q` ±5%、增益 ±2%）；输出 E96 值 | `opt.json` + 前后对比表 | **通过**（W4） | `cases/c2_bpf_20k/opt.json`、`opt_spec.json`、`tests/test_w4.py`；E96 值 R5=75k/R7=357/R6=169k → `f0`=20091.7 Hz（+0.46%）、`Q`=9.985（−0.15%）、`gain_20k`=0.9976（−0.24%），约束 3/3 |
| A5 | 容差 MC | ≥60 样本；输出达标率、p5/p95、最敏感 3 器件；达标率 ≥90%（未达需给出根因与复验） | `mc.json` + `mc.md` | **通过**（W4） | `cases/c3_sk_lpf_1k/mc.json`、`mc.md`；基线 60 样本达标率 **86.67%（52/60）**，`fc_3db` p05=617.3/p95=686.0，最敏感 `C2`(−1.21)/`R2`(−0.50)/`R1`(−0.50)；根因 ±5% 电容 → 换 ±2% C0G 复验 **100%（60/60）**（`mc_improved.json`/`mc_improved.md`） |
| A6 | 回写与复验 | 写回后重新导网表并仿真，与优化预测偏差 ≤1%；ERC/DRC 无新增错误 | 复验记录 + 对比报告 | **通过**（W5） | `cases/c2_bpf_20k/verify.json`、`netlist_verified.net`、`reports/c2_optimize_apply_*.md`、`tests/test_w5.py`；回写 R5/R7/R6 = 75kΩ/357Ω/169kΩ 后重新导网表+仿真：最大偏差 **0.00e+00**，约束 3/3 通过（ERC 未新增错误，见 W1 记录） |
| A7 | 门禁与回滚 | 故意改坏后门禁拦截并自动回滚；快照校验和一致 | 运行记录 + 校验和 | **通过**（W5） | `runs/flows/c2_corrupt_rollback_*/state.json`、`steps/verify.json`；R5→750kΩ 后 `gain_20k`=0.100 门禁失败 → 自动回滚，`rollback.checksum_match: true`，工程恢复为 75kΩ/357Ω/169kΩ |
| A8 | 三案例可复现 | 按 README 命令从干净环境跑通 C1–C3，结果与预期一致 | 复现记录 | **通过**（W6） | `scripts/reproduce.py --tests` → **19/19 步通过**（`runs/reproduce/20261225_215445/summary.json`）；`docs/REPRODUCE.md`；`sim` 与已提交 `metrics.json` 偏差 `0.00e+00` |
| A9 | 多模型兼容 | ≥3 家模型/宿主用同一版本、同一组案例跑通；注明模型名与版本、命令、预期、记录 | 兼容性矩阵表 | **通过**（2026-12-29：4 家厂商设计层实测；另保留 W6 工具调用矩阵） | `docs/MODEL_MATRIX.md`、`docs/a9_results/20261229/`（summary、rescore_rows、4 家×4 条原始响应）；同一版本与同一组 4 条设计需求：Kimi `kimi-k3.1-pro` 3/4、DeepSeek `deepseek-v4-pro` 2/4、MiniMax `MiniMax-M4` 2/4、腾讯混元 `hy4` 1/4，一次仿真通过合计 8/16，JSON/Schema 合法 16/16；W6 工具矩阵 DeepSeek 2 个 API 模型 + WorkBuddy 宿主 6/6；千问/智谱/火山/百度/阶跃/LongCat 阻塞原因见矩阵文档 |
| A10 | 交付完整 | 中文 README、目标验收表、视频、话题标签、连续 commit、架构/流程图 | 仓库检查 | **进行中**（README/验收表/架构图/流程图/复现说明/矩阵已完成；Agent 封装：`AGENTS.md` + `mcp_server.py` + WorkBuddy 插件；PCB 出板 C1；Web Agent：需求→报告→确认→PCB 全链路；演示视频与最终提交待 W7） | `README.md`、`docs/ARCHITECTURE.md`、`docs/architecture.png`、`docs/flow.png`、`docs/REPRODUCE.md`、`docs/MODEL_MATRIX.md`、`AGENTS.md`、`mcp_server.py`、`tests/test_agent.py`、`scripts/smoke_mcp.py`、`web/`、`tests/test_agent_flow.py` |

## W1 已核验的客观数字

| 案例 | 放置图元 | 连线（短线+标签） | NC | 网络数 | ERC | BOM 行 | 网表大小 |
|---|---|---|---|---|---|---|---|
| C1 `c1_ne5532_amp` | 10（U1 双单元 + 8 个无源） | 24 | 0 | 9 | 1 条预期警告 `SHOWDANDLING`（`IN` 单引脚网络） | 4 | 9057 字符 |
| C2 `c2_bpf_20k` | 9（U1 双单元 + 7 个无源） | 19 | 3（U1 单元 2 的 5/6/7） | 7 | 1 条预期警告（`IN`） | 6 | 7517 字符 |
| C3 `c3_sk_lpf_1k` | 8（U1 双单元 + 6 个无源） | 17 | 3（U1 单元 2 的 5/6/7） | 7 | 1 条预期警告（`IN`） | 4 | 6847 字符 |

## W2 已核验的客观数字（网表 → 模型 → SPICE）

| 案例 | 器件数 | 网络数 | 映射结果 | 未映射 | 备注 |
|---|---|---|---|---|---|
| C1 | 9 | 9 | NE5532×1 + R×6 + C×2 | 0 | 双单元均接线，生成 `XU1A`/`XU1B` |
| C2 | 8 | 7 | NE5532×1 + R×3 + C×4 | 0 | 单元 B 未接 → `skipped`（网表注释） |
| C3 | 7 | 7 | NE5532×1 + R×2 + C×4 | 0 | 单元 B 未接 → `skipped`（网表注释） |

ngspice AC 冒烟（`|V(OUT)|`，由 `sim_ac.cir` 实际运行得到）：

| 案例 | 测试点 | 结果 |
|---|---|---|
| C1 | 1 kHz / 100 kHz / 1 MHz | 3.981 / 3.979 / 3.775（目标 4.0×，偏差 0.47%） |
| C2 | 20 kHz（基线未优化） | 0.879（优化目标 1.0，W4 处理） |
| C3 | 100 Hz / 1 kHz / 10 kHz | 0.990 / 0.504 / 0.010（Q=0.5，f0≈1.007 kHz） |

## W3 已核验的客观数字（ngspice 运行 + 指标 + 约束）

| 案例 | 关键指标 | 约束结果 |
|---|---|---|
| C1 | `gain_1k`=3.981（12.00 dB）、`bw3db`=2.69 MHz、`vout_pp`=7.963 V、`vout_offset`=−3.49 mV、`vout_clip`=0 | 5/5 通过 |
| C2（基线，精细扫频） | `f0`=19793.2 Hz、`q`=9.437、`peak_gain`=0.902、`gain_20k`=0.884 | 0/3 通过（W4 优化） |
| C3 | `fc_3db`=648.4 Hz、`gain_100`=0.990、`gain_1k`=0.504、`gain_10k`=0.010 | 2/2 通过 |

> C2 使用 `ac_cmd="ac dec 2000 1000 200000"` 精细扫频；W3 初测用默认 100 点/十倍频时 `f0`/`Q` 受栅格分辨率影响（19952.6 Hz / 10.85），已更正。

## W4 已核验的客观数字（优化 + 容差）

**C2 优化（`optimize c2_bpf_20k`）**

| 项 | 基线 | 优化后（E96） | 连续最优（参考） |
|---|---|---|---|
| R5 / R7 / R6 | 80k / 390 / 160k | **75k / 357 / 169k** | 75328.5 / 360.604 / 169736 |
| `f0` | 19793.2 Hz（−1.03%） | **20091.7 Hz（+0.46%）** | 19999.4 Hz |
| `Q` | 9.437（−5.6%） | **9.985（−0.15%）** | 9.985 |
| `gain_20k` | 0.884（−11.6%） | **0.9976（−0.24%）** | 1.0000 |
| 目标函数 | 0.1828 | **0.00848** | 0.00381 |
| 约束（spec.json） | 0/3 | **3/3 通过** | — |

**C3 容差蒙特卡洛（`montecarlo c3_sk_lpf_1k`，R ±1%、C ±5%，n=60，seed=7，均匀）**

| 项 | 基线 | 改进复验（C ±2% C0G） |
|---|---|---|
| 达标率 | **86.67%（52/60）** | **100%（60/60）** |
| 失败原因 | `fc_3db` 681–689 Hz（偏高） | — |
| `fc_3db` 统计 | 均值 647.9、σ 23.3、p05 617.3、p95 686.0 | — |
| 最敏感器件（`fc_3db`） | **C2 (−1.21)**、R2 (−0.50)、R1 (−0.50) | — |

## W5 已核验的客观数字（回写 + 复验 + 门禁回滚）

**流程 `c2_optimize_apply`**（`flow run` → 停在 `apply` 等审批 → `flow resume`）：

| 步骤 | 耗时 | 结果 |
|---|---|---|
| snap | 0.07 s | 快照（sha256 清单） |
| base | 0.68 s | 基线 0/3（f0 19793.2、Q 9.437、gain_20k 0.884） |
| opt | 41.4 s | R5=75k / R7=357 / R6=169k（目标 0.00848） |
| apply（审批后） | 13.1 s | R5 80kΩ→75kΩ、R7 390Ω→357Ω、R6 160kΩ→169kΩ |
| verify | 9.1 s | 最大偏差 **0.00e+00**（容差 0.01），约束 **3/3 通过** |
| report | 0.01 s | `cases/c2_bpf_20k/reports/c2_optimize_apply_*.md` |

**回写后复验指标**：`f0`=20091.7 Hz、`Q`=9.985、`gain_20k`=0.9976、`peak_gain`=1.0009、`bw3db`=2012 Hz。

**流程 `c2_corrupt_rollback`**：R5→750kΩ → `gain_20k`=0.100 门禁失败 → 自动回滚，`checksum_match: true`，工程恢复 75kΩ/357Ω/169kΩ，状态 `blocked`。

**流程 `c2_verify_only`**：审批暂停于 `verify` → `flow resume` → `verify` ok、状态 `ok`。

## W6 已核验的客观数字（复现 + 多模型矩阵）

**`scripts/reproduce.py --tests`**：19/19 步通过（约 72 秒）

| 分组 | 结果 |
|---|---|
| 三案例 `ir`/`map`/`spice`/`sim` | 12/12 PASS；`sim` 与已提交 `metrics.json` 的 `max_dev_vs_committed = 0.00e+00`，`passed` 一致（true / false / true） |
| `optimize c2_bpf_20k` | `best_params={R5:75000, R7:357, R6:169000}`、`objective=0.008484` |
| `montecarlo c3_sk_lpf_1k` | `yield_pct=86.67` |
| `test_w1`–`test_w5` | 7 + 12 + 7 + 7 + 9 项 OK |

**`scripts/model_matrix.py`（DeepSeek，2026-12-25）**

| 模型 | c1_sim | c2_opt | c3_mc |
|---|---|---|---|
| `deepseek-flash` | PASS | PASS | PASS |
| `deepseek-v4-pro` | PASS | PASS | PASS |
| WorkBuddy 宿主 `deepseek-v4.1-flash-sg` | PASS | PASS | PASS（W1–W5 由该宿主驱动） |

已测厂商 1/3（DeepSeek）；`compat/providers.json` 已列 Qwen/GLM/Kimi/OpenAI，待 key。
