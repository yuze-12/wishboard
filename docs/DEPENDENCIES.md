# 作品依赖与运行环境

> 最近更新：2026-12-30。本文说明运行「愿成板 WishBoard / lceda-sim-agent」需要什么、哪些是必需的、哪些是可选增强，以及如何确认环境已经装对。  
> 所有版本号均为本仓库实际验证过的版本，不是“建议最新版”。

## 1. 依赖总表

| 依赖 | 是否必需 | 本文验证版本 | 用途 |
|---|---|---|---|
| Windows 10/11 x64 | 完整流程必需 | Windows 11（本机） | 嘉立创EDA专业版桌面端与 `lceda-pro` CLI 只支持 Windows；纯离线仿真管线在其它系统可自行改路径，但未验证 |
| Python 3.10+ | 必需 | Python 3.10.11 | 运行 CLI、流程、脚本、测试 |
| `numpy` | 必需 | 2.2.6 | 波形指标、蒙特卡洛、优化 |
| `scipy` | 推荐（可降级） | 1.15.3 | C2 优化器优先用 Nelder-Mead；缺失时自动退回模式搜索 |
| `matplotlib` | 报告/图表需要 | 3.10.9 | 生成仿真曲线与报告图表 |
| `PyYAML` | 流程需要 | 6.0.3 | `flow run` 的 YAML 流程定义 |
| `requests` | 在线功能需要 | 2.34.2 | 立创商城实时价格等在线查询；离线复现不调用 |
| `shapely` | PCB/DFM 需要 | 2.1.2 | 几何/间距/DFM 检查；纯仿真不需要 |
| ngspice | 仿真/优化/容差必需 | Spice64（本机绿色版） | 执行 AC/TRAN 仿真；路径写入 `NGSPICE` 或 `config.local.json` |
| 嘉立创EDA专业版（含 `lceda-pro` CLI） | 建工程/体检/流程回写/PCB/Web Agent 必需 | **JLCEDA Pro 4.1.140** | 打开/修改 `.eprj3`、ERC、导出网表、自动布局布线、DRC |
| LLM API Key（OpenAI 兼容 `/chat/completions`） | 可选（仅 AI 设计/需求细化/多模型对比需要） | DeepSeek 等，见 `docs/MODEL_MATRIX.md` | Web Agent 自由设计、Web 需求细化（`POST /api/clarify`，v0.9.4，复用同一 `llm` 配置）、MCP 的 `sim_embed`/`pcb_project` 设计建议、多模型对比；**离线复现不需要任何 Key** |
| 豆包桌面端 / 支持 MCP 的客户端 | 可选 | 豆包桌面端 | 通过连接器调用 `mcp_server.py` / HTTP 桥；CLI 与 Web 可脱离客户端独立运行 |
| `../multism新工作室/mcp_server.py`（仓库外） | 可选 | 本机存在时启用 | 仅用于给 HTTP 桥额外挂载 27 个 KiCad/工作室工具；**仓库自带 16 个立创EDA工具，缺它不影响核心功能** |

## 2. Python 环境

在仓库根目录执行（PowerShell）：

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
python -m lceda_sim_agent doctor
```

本机验证命令（不需要激活虚拟环境时）：

```powershell
$env:PYTHONPATH = "src"
E:\python\python.exe -m lceda_sim_agent doctor
```

`doctor` 会检查 Python / ngspice / `lceda-pro` 并打印各自状态。若 `ngspice` 或 `lceda-pro` 显示缺失，按下节配置。

## 3. 外部程序配置

### 3.1 ngspice（必需，仿真用）

方式 A：环境变量

```powershell
$env:NGSPICE = "C:/path/to/Spice64/bin/ngspice.exe"
```

方式 B：仓库根目录 `config.local.json`（已 git 忽略，不会提交）

```json
{
  "ngspice": "C:/path/to/Spice64/bin/ngspice.exe"
}
```

### 3.2 嘉立创EDA专业版（建工程/PCB/Web Agent 必需）

- 安装并登录 **嘉立创EDA专业版**，确认 `lceda-pro.exe` 可用；
- 不在默认位置时设置环境变量 `LCEDA_CLI` 指向 `lceda-pro.exe`，例如：

```powershell
$env:LCEDA_CLI = "E:/lceda-pro/lceda-pro.exe"
```

- 本机实测版本：`4.1.140`；`build`、`flow`、`pcb_project` 需要 GUI 会话（可无弹窗 headless，但不能在无桌面的纯服务环境运行）。

## 4. 配置文件与密钥

| 文件/变量 | 是否入库 | 说明 |
|---|---|---|
| `config.local.json` | 否（git 忽略） | 本机路径与 LLM 配置；可含 `ngspice` 路径与 `llm` 段；`lceda-pro` 路径只走环境变量 `LCEDA_CLI` |
| `config.models.json` | 否（git 忽略） | A9 多模型实测厂商清单与 API Key；从 `config.models.example.json` 复制 |
| `config.models.example.json` | 是 | 模板（10 家厂商占位 key、`base_url`、`model`、`temperature`、`extra`、`timeout`），复制后填入密钥 |
| 环境变量 `DEEPSEEK_API_KEY` / `DASHSCOPE_API_KEY` / `MOONSHOT_API_KEY` / … | — | `config.models.json` 中各厂商 `api_key_env` 指定；PowerShell：`$env:MOONSHOT_API_KEY="..."` |

**Web Agent 的 LLM 配置**（`config.local.json`，优先于环境变量）：

```json
{
  "ngspice": "C:/path/to/ngspice.exe",
  "llm": {
    "provider": "deepseek",
    "model": "deepseek-v4-pro",
    "api_key": "sk-你的key"
  }
}
```

若不配置任何 LLM，Web Agent 仍可启动并使用 `--design off` 的固定流程；自由设计会明确报错。**不要把真实 Key 写进 README、示例配置、日志或提交记录。**

## 5. 可选组件

- **桌面版（推荐双击启动）**：仓库根目录 `WishBoard.exe`（PyInstaller 打包的独立窗口启动器，约 34 MB，不入库；GitHub Releases 可下载）。它内嵌 **WebView2** 桌面窗口，不打开浏览器；需要系统已安装 Microsoft Edge WebView2 Runtime（Windows 11 一般自带，本机版本 143.0.3650.96）。桌面壳仍调用仓库里的 `web/server.py`，因此需要保留整个仓库、Python 3.10+ 与 `requirements.txt` 依赖；丢失 `WishBoard.exe` 时可用 `scripts\build_desktop.ps1` 重建（构建依赖 `requirements-desktop.txt`：`pywebview` / `pyinstaller` / `Pillow`）。桌面快捷方式可用 `scripts\install_desktop_shortcut.ps1` 创建，详见 README「桌面版双击启动」。
- **MCP stdio**：`mcp_server.py`，16 个立创EDA工具（`sim_guide/list_cases/case_info/sim_run/sim_optimize/sim_montecarlo/sim_flow_*/lceda_*/pcb_build/pcb_project`）。
- **MCP HTTP 桥**：`python scripts/mcp_http.py --port 8766`，仅标准库。`../multism新工作室/mcp_server.py` 存在时自动合并其 27 个 KiCad/工作室工具（共 43 个）；不存在时只提供 16 个立创EDA工具，`/mcp/kicad` 返回空列表，属正常降级。
- **Web UI**：`web\start.bat`（或 `python web\server.py --open`），默认 `http://127.0.0.1:8765`，无额外 Python 依赖；`web\start_services_silent.vbs` 可放 `shell:startup` 同时静默启动 8765/8766。
- **开机自启**：依赖 Windows 的 `wscript.exe`（系统自带），可选。

## 6. 无网络 / 无 Key 快速验证

离线复现只需要 Python 依赖 + ngspice，**不需要 LCEDA、不需要 API Key、不联网**：

```powershell
$env:PYTHONPATH = "src"
python scripts/reproduce.py --tests
```

预期（`runs/reproduce/<时间戳>/summary.json`）：C1 通过、C2 基线失败/优化后通过、C3 通过、C3 容差产率 86.67%、`test_w1..w5` 全部 OK，与 `cases/` 已提交产物 `max_dev_vs_committed <= 1e-6`，约 70 秒。

只检查环境：

```powershell
python -m lceda_sim_agent doctor
```

浏览器 UI / 完整出板闭环额外需要：嘉立创EDA专业版运行并可登录、本机端口 `8765`/`8766` 未被占用、需要 AI 设计时配置上述 LLM Key。

## 7. 与赛事要求的对应

- 仓库自带的 3 个真实工程案例：`cases/c1_ne5532_amp`、`cases/c2_bpf_20k`、`cases/c3_sk_lpf_1k` 下均有 `.eprj3`，不依赖外部案例文件；
- 所有公开可复现材料见 `README.md` 与 `docs/REPRODUCE.md`；
- 多厂商实测的原始输出与汇总见 `docs/a9_results/20261229/`，方法与环境差异见 `docs/MODEL_MATRIX.md`。