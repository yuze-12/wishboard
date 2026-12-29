# 多模型兼容矩阵（A9）

> 目标：同一作品版本、同一组案例，在多家模型/宿主上实测并记录模型名称与版本、命令、预期结果与实际通过情况。  
> 最近更新：2026-12-29（新增 4 家厂商设计层实测与归档）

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

**汇总（W6 工具调用矩阵）**：已实测 **1 家厂商**（DeepSeek，2 个 API 模型 + WorkBuddy 宿主），**6/6 任务通过**；此矩阵仍需补齐 ≥3 家厂商。2026-12-29 另以 **设计层自由设计对比** 完成 4 家厂商实测（见文末「2026-12-29 多厂商设计层实测」）。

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

### 2026-12-29 多厂商设计层实测（v0.9.3，4 家可用厂商）

**方法**：同一版本（`26baad5` 之后含 harness 改进的 `scripts/model_compare.py`）、同一 `designflow.SYSTEM_PROMPT`、同一组 4 条自由设计需求：`inv_amp_5v`（单电源 5 V 反相放大）、`inv_lpf_1k`（反相一阶低通）、`tl072_noninv`（TL072 同相放大）、`sk_lpf_650`（Sallen-Key 二阶低通）。每家只测 1 个模型，单轮设计（模型无多轮自修复；仅网络/429/5xx 传输层重试）；JSON 合法、Schema 合法、**ngspice 合成网表一次性仿真通过**均记录。原始响应与重打分明细归档在 [`docs/a9_results/20261229/`](a9_results/20261229/)。

| 厂商 | 模型（`config.models.json` 中的 id） | 一次仿真通过 | JSON 合法 | Schema 合法 | 输出 tokens* | 失败项（约束通过/总数） |
|---|---|---|---|---|---|---|
| Moonshot Kimi | `kimi-k3.1-pro` | **3/4（第 1）** | 4/4 | 4/4 | 12,698 | `inv_amp_5v`（3/6） |
| DeepSeek | `deepseek-v4-pro` | **2/4** | 4/4 | 4/4 | 33,680 | `inv_amp_5v`（3/5）、`inv_lpf_1k`（4/5） |
| MiniMax | `minimax-m4`（配置 id `MiniMax-M4`） | **2/4** | 4/4 | 4/4 | 18,526 | `inv_amp_5v`（6/9）、`sk_lpf_650`（5/8） |
| 腾讯混元（TokenHub） | `hunyuan-hy4`（配置 id `hy4`） | **1/4** | 4/4 | 4/4 | 4,584 | `inv_amp_5v`（7/8）、`inv_lpf_1k`（6/8）、`sk_lpf_650`（3/7） |

\* 输出 tokens 取自重打分明细；`summary` 中耗时为 `—`（原始输出重打分未保留单条耗时，属已知记录缺口）。**合计：4 家厂商、16 条设计、一次仿真通过 8/16（50%）；16/16 条均为合法 JSON 且通过 Schema。**

各厂商接入差异（已写入 `config.models.example.json`）：

| 厂商 | `base_url` | 必要设置 |
|---|---|---|
| DeepSeek | `https://api.deepseek.com` | `max_tokens=32768`（推理 token 会占满 8192 导致输出截断） |
| Kimi | `https://api.moonshot.cn/v1` | **`temperature=1.0`**（传 0 会 400）；`extra={"reasoning_effort":"high"}` |
| MiniMax | `https://api.minimaxi.com/v1`（**国内站**；`api.minimax.io` 会 401） | `extra={"reasoning_effort":"high"}`；批量时偶发 HTTP 529，harness 自动重试 |
| 腾讯混元 | `https://tokenhub.tencentmaas.com/v1` | `extra={"thinking":{"type":"disabled"}}`（默认思考在长 prompt 下超 240 s）；`timeout=300` |

**其他已配置但本次未能实测的厂商（阻塞原因，均未计入成绩）**：

| 厂商 | 模型 | 状态与原因 |
|---|---|---|
| 阿里云百炼（千问） | `qwen4-max` 等 7 个候选 | Key 鉴权通过，但全部 `403 AccessDenied.Unpurchased`；需在百炼控制台开通模型/领额度 |
| 智谱 | `glm-5.4` | `401 令牌已过期或验证不正确`（两个域名均同）；需重新生成 Key |
| 火山方舟 | `doubao-seed-2-2-turbo-261215` 等 | 鉴权通过，但 `404 ModelNotOpen`；需在方舟控制台开通模型服务 |
| 百度千帆 | `ernie-5.1` | 探活成功 1 次后 `403 account_overdue`；仅保存 `inv_amp_5v` 原始输出，需充值 |
| 阶跃星辰 | `step-5` | 无 Key（401） |
| 美团 LongCat | `LongCat-2.5` | 无 Key（401） |

> 说明：真实 API Key 只存在本机 `config.models.json`（gitignored），未写入本文、示例配置或任何提交。各厂商原始响应与重打分记录均为实测产物，未做人工修改。

**复现命令**（填入自己的 Key 后；PowerShell）：

```powershell
$env:PYTHONPATH = "src"
Copy-Item config.models.example.json config.models.json   # 若尚无本地配置
# 编辑 config.models.json，只保留/填写你要测的厂商 api_key（或设置对应 api_key_env 环境变量）
python scripts/model_compare.py --config config.models.json --workers 4
# 只测单家：python scripts/model_compare.py --config config.models.json --only MiniMax-M4
# 汇总重算：读取 runs/model_compare/raw/<模型>/<case>.json 重打分（见 docs/a9_results/20261229/rescore_rows.json 的字段）
```

由于各厂商限流与超时不同，并发数与 `timeout` 可按实际调整；已归档的 16 条原始响应可直接离线重打分，无需再次调用 API。
