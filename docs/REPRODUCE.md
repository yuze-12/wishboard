# 复现说明（A8）

> 从干净环境按本文命令可复现 C1–C3 的全部数字。最近更新：2026-12-29（补齐依赖清单与版本）。完整依赖说明见 [`DEPENDENCIES.md`](DEPENDENCIES.md)。

## 1. 环境要求

| 项 | 要求 |
|---|---|
| 系统 | Windows 10/11（Linux/macOS 需自行改路径与 `lceda-pro` 安装位置） |
| Python | 3.10+（实测 3.10.11）；`pip install -r requirements.txt`：`numpy`（必）、`scipy`（推荐，缺失退回模式搜索）、`matplotlib`（报告图表）、`PyYAML`（流程）、`requests`（在线价格）、`shapely`（PCB/DFM）。本机验证版本：numpy 2.2.6 / scipy 1.15.3 / matplotlib 3.10.9 / PyYAML 6.0.3 / requests 2.34.2 / shapely 2.1.2 |
| ngspice | 路径写入环境变量 `NGSPICE`，或在本目录建 `config.local.json`：`{"ngspice": "C:/path/to/ngspice.exe"}` |
| 嘉立创EDA 专业版 | 仅 W1 建工程、W5 流程与 PCB 出板需要（内置 `lceda-pro` CLI，实测 **4.1.140**）；不在默认位置时设 `LCEDA_CLI`。纯仿真/优化/容差不需要 |
| LLM API Key | **可选**：仅 Web Agent 自由设计与 `model_compare.py`/`model_matrix.py` 多模型对比需要；离线复现与 `tests/` 不需要任何 Key。配置方式与多厂商模板见 [`DEPENDENCIES.md`](DEPENDENCIES.md) 第 4 节 |

```bash
cd lceda-sim-agent
export PYTHONPATH=src          # PowerShell: $env:PYTHONPATH="src"
python -m lceda_sim_agent doctor
```

## 2. 一键复现（离线管线，约 60 秒）

```bash
python scripts/reproduce.py            # 跑 ir/map/spice/sim/optimize/montecarlo 并与已提交产物对比
python scripts/reproduce.py --tests    # 追加运行 tests/test_w1..w5
```

预期（与 `cases/` 下已提交产物逐项一致，`max_dev_vs_committed <= 1e-6`）：

| 步骤 | 预期结果 |
|---|---|
| C1 sim | `passed=true`：`gain_1k`=3.981、`bw3db`=2.69 MHz、`vout_pp`=7.963 V、`vout_offset`=−3.49 mV、`vout_clip`=0（5/5 约束） |
| C2 sim（基线） | `passed=false`：`f0`=19793.2 Hz、`q`=9.437、`gain_20k`=0.884（0/3 约束） |
| C3 sim | `passed=true`：`fc_3db`=648.4 Hz、`gain_100`=0.990（2/2 约束） |
| C2 optimize | `best_params={R5:75000, R7:357, R6:169000}`、`objective`=0.00848、`spec_passed=true` |
| C3 montecarlo | `yield_pct`=86.67（52/60）、`fc_3db` 最敏感 `C2`（−1.21） |
| tests | `test_w1` 7 项、`test_w2` 12 项、`test_w3` 7 项、`test_w4` 7 项、`test_w5` 9 项全部 OK |

汇总写到 `runs/reproduce/<ts>/summary.json`。

## 3. 分步命令（与上面等价）

```bash
# C1：体检（AC+TRAN）
python -m lceda_sim_agent sim c1_ne5532_amp

# C2：基线 → 优化（E96）
python -m lceda_sim_agent sim c2_bpf_20k
python -m lceda_sim_agent optimize c2_bpf_20k

# C3：基线 → 容差蒙特卡洛（含 ±2% 电容改进复验）
python -m lceda_sim_agent sim c3_sk_lpf_1k
python -m lceda_sim_agent montecarlo c3_sk_lpf_1k
python -m lceda_sim_agent montecarlo c3_sk_lpf_1k --spec cases/c3_sk_lpf_1k/mc_spec_improved.json --no-save
```

## 4. 带 LCEDA 的完整闭环（W5 流程，需要 `lceda-pro`）

```bash
# 可选：从零重建 3 个 .eprj3 案例工程（headless，不弹窗；约 25–35 秒/个）
python -m lceda_sim_agent build c1_ne5532_amp
python -m lceda_sim_agent build c2_bpf_20k
python -m lceda_sim_agent build c3_sk_lpf_1k

# 只读复验（不改工程；会自动停在 verify 等审批，或加 --auto-approve）
python -m lceda_sim_agent flow run c2_verify_only --auto-approve

# 完整闭环：快照 → 仿真 → 优化 → 审批 → 回写 → 复验 → 报告（约 65 秒 + 2 次打开编辑器）
python -m lceda_sim_agent flow run c2_optimize_apply        # 停在 apply
python -m lceda_sim_agent flow resume <run_id>              # 批准后继续
# 预期：verify 最大偏差 0.00e+00、约束 3/3；cases/c2_bpf_20k/reports/ 生成报告

# 门禁与回滚（故意把 R5 改成 750kΩ → 门禁失败 → 自动回滚，checksum_match=true）
python -m lceda_sim_agent flow run c2_corrupt_rollback
```

说明：

- 仓库里的 `cases/<id>/project/` 与 `netlist.net` 是**基线**；`flow run c2_optimize_apply` 回写的是 LCEDA 项目目录里的工程，复验证据写入 `cases/c2_bpf_20k/verify.json`、`netlist_verified.net`、`reports/`；
- 需要恢复基线工程时：`python -m lceda_sim_agent build c2_bpf_20k --rebuild`；
- 回写只改器件 `Value`（不改立创料号），见 README「已知限制」。

## 5. 多模型兼容矩阵

```bash
python scripts/model_matrix.py        # 需要至少一个厂商的 API key（见 docs/MODEL_MATRIX.md）
```

## 6. 常见问题

| 现象 | 处理 |
|---|---|
| `ngspice not found` | 设置 `NGSPICE` 环境变量或 `config.local.json` |
| `lceda-pro not found` | 设置 `LCEDA_CLI` 指向 `lceda-pro.exe`（仅 build / flow 需要） |
| `flow` 停在 `waiting_approval` | 这是审批点：`python -m lceda_sim_agent flow resume <run_id>` |
| `project already exists` | `build <case> --rebuild` 清空图页后就地重建 |
| 优化器报 scipy 缺失 | 可运行但退回模式搜索，结果略差；`pip install scipy` |
