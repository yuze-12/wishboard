# 多模型兼容矩阵（A9）

> 目标：同一作品版本、同一组 3 个任务，在多家模型/宿主上实测并记录模型名称与版本、命令、预期结果与实际通过情况。
> 最近更新：2026-12-25（W6）

## 测试方法

- 任务定义：`compat/tasks.json`（3 个任务：C1 仿真体检、C2 优化、C3 容差蒙特卡洛）。
- 模型只能调用**一个工具** `run_cli`（参数为 `python -m lceda_sim_agent` 之后的 CLI 参数）；harness 执行该命令（白名单：`sim / optimize / montecarlo / ir / map / spice`，自动补 `--no-save --json`），并**核对命令返回的 JSON**（不是核对模型的口头回答）：
  - `c1_sim`：`passed == true`；
  - `c2_opt`：`best_params == {R5: 75000, R7: 357, R6: 169000}`；
  - `c3_mc`：`yield_pct == 86.67` 且 `fc_3db` 最敏感器件为 `C2`。
- 运行：`python scripts/model_matrix.py`（只跑已设置 API key 的厂商；结果写 `compat/results/matrix_<ts>.json` 与 `latest.json`）。

## 实测结果（2026-12-25）

| 厂商 | 模型 / 宿主 | c1_sim | c2_opt | c3_mc | 证据 |
|---|---|---|---|---|---|
| DeepSeek | `deepseek-flash`（API） | PASS | PASS | PASS | `compat/results/matrix_20261225_215426.json` |
| DeepSeek | `deepseek-v4-pro`（API） | PASS | PASS | PASS | 同上 |
| DeepSeek（WorkBuddy 宿主） | `deepseek-v4.1-flash-sg` | PASS | PASS | PASS | 本仓库 W1–W5 全部由该宿主会话驱动完成（`git log`：f90f61b、c8b37b7、5c86f9e、ffc7a34、7b22355） |
| 阿里云通义千问（DashScope） | `qwen-plus` | — | — | — | 未设置 `DASHSCOPE_API_KEY` |
| 智谱 GLM | `glm-4-flash` | — | — | — | 未设置 `ZHIPUAI_API_KEY` |
| Moonshot Kimi | `moonshot-v1-8k` | — | — | — | 未设置 `MOONSHOT_API_KEY` |
| OpenAI | `gpt-4o-mini` | — | — | — | 未设置 `OPENAI_API_KEY` |

**汇总**：已实测 **1 家厂商**（DeepSeek，2 个 API 模型 + WorkBuddy 宿主），**6/6 任务通过**；距离 A9 目标（≥3 家）还差 2 家，harness 已就绪，补上对应 API key 后一条命令即可复测。

## 复现命令与预期

| 任务 | 模型应发出的工具调用 | 预期结果（由 harness 核对） |
|---|---|---|
| c1_sim | `run_cli(["sim","c1_ne5532_amp","--no-save","--json"])` | `passed=true`；`gain_1k=3.981`、`bw3db=2.69 MHz`、`vout_pp=7.963 V` |
| c2_opt | `run_cli(["optimize","c2_bpf_20k","--no-save","--json"])` | `best_params={R5:75000, R7:357, R6:169000}`，`objective=0.00848` |
| c3_mc | `run_cli(["montecarlo","c3_sk_lpf_1k","--no-save","--json"])` | `yield_pct=86.67`，`fc_3db` 最敏感器件 `C2` |

## 补测其他厂商

```bash
# 例：阿里云百炼（通义千问）
export DASHSCOPE_API_KEY="sk-..."      # PowerShell: $env:DASHSCOPE_API_KEY="sk-..."
python scripts/model_matrix.py --vendor dashscope

# 或一次跑全部已配置厂商
python scripts/model_matrix.py
```

厂商清单与模型名在 `compat/providers.json`（OpenAI 兼容 chat completions + function calling 接口即可）。

## 设计层多模型对比（M9，2026-12-29）

除上面的工具调用矩阵（A9）外，新增 `scripts/model_compare.py` 用于对比各模型在**自由设计**步骤的能力：
- 同一份 `designflow.SYSTEM_PROMPT` + 4 条需求语料（单电源反相放大、反相一阶低通、TL072 同相放大、Sallen-Key 二阶低通）；
- 单轮设计（无重试），评分：JSON 合法 / schema 合法 / **ngspice 合成网表一次性仿真通过** / 耗时 / token 用量；不需要 LCEDA；
- 配置：`cp config.models.example.json config.models.json` 后填入各厂商 OpenAI 兼容 `base_url` / `model` / `api_key_env`（`config.models.json` 已 gitignore）；
- 运行：`python scripts/model_compare.py --config config.models.json --dry-run` 先核对配置，再去掉 `--dry-run` 执行；
- 结果：`runs/model_compare/summary.{json,md}`（按一次仿真通过率排序）。
