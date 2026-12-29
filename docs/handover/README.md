# 交接材料索引 · 愿成板（WishBoard）

> 项目：**愿成板（WishBoard）** ｜ 工程名：`lceda-sim-agent` ｜ 当前版本：**v0.9.2**（提交 `812b601`）
> 工作区：`C:/Users/yuze/WorkBuddy AI/2026-12-19-22-33-02/lceda-sim-agent`
> 面向对象：接手本项目的下一个 AI / 工程师。目标：读完本目录后，能准确理解现有能力边界、数据契约和模块接口，在新增功能时不破坏已调好的闭环。

## 阅读顺序

| 顺序 | 文件 | 内容 | 什么时候看 |
|---|---|---|---|
| 1 | [`01_BRIEF.md`](01_BRIEF.md) | 赛题要求、项目定位、能力清单、当前达成与未完成项 | 先看，建立全局认识 |
| 2 | [`02_ARCHITECTURE.md`](02_ARCHITECTURE.md) | Agent 总架构流程图、状态机、数据流、目录与进程拓扑、阶段 I/O 契约 | 动手前必读 |
| 3 | [`03_MODULES.md`](03_MODULES.md) | 11 个功能模块逐一说明 + 每个模块的架构框图（职责/内部组成/上下游/接口/注意事项） | 改哪个模块看哪一节 |
| 4 | [`04_CHAT_MEMORY.md`](04_CHAT_MEMORY.md) | 本次协作的结构化记忆：用户偏好、历次需求、关键决策、踩坑与修复、遗留事项 | 了解“为什么是这样” |
| 5 | [`05_DEV_GUIDE.md`](05_DEV_GUIDE.md) | 新 AI 上手手册：环境/命令/测试矩阵/扩展点/红线与常见坑 | 每次开发前对照 |

## 30 秒上手

```bash
cd "C:/Users/yuze/WorkBuddy AI/2026-12-19-22-33-02/lceda-sim-agent"
export PYTHONPATH=src
E:/python/python.exe -m lceda_sim_agent doctor                 # 检查 lceda-pro CLI
E:/python/python.exe -m lceda_sim_agent agent run "<需求>"      # 全链路：设计→仿真→报告（等待审批）
E:/python/python.exe -m lceda_sim_agent agent resume <run_id>   # 审批通过：回写→复验→PCB→制造包→DFM
E:/python/python.exe web/server.py --port 8765                  # Web UI（默认 127.0.0.1:8765）
E:/python/python.exe -m unittest tests.test_agent_flow.TestDfm  # 快速单测（无 LCEDA / 无 LLM）
E:/python/python.exe scripts/regression.py --list               # 回归语料
E:/python/python.exe scripts/regression.py --only 0             # 跑一条完整回归
E:/python/python.exe scripts/model_compare.py --dry-run         # 多模型对比（M9）预演
```

- 配置：`config.local.json`（**已 gitignore**，含 ngspice 路径与 LLM key：`provider/api_key/model`，默认 `deepseek-chat`）。
- 运行产物：`runs/agent/<run_id>/`（状态、报告、制造包归档）、`runs/sim/`（仿真原始数据）、`runs/pcb/`（PCB 构建输出）、`designs_cache/`（模板缓存）、`cases/auto_*/`（自由设计案例，均已 gitignore）。
- 本地 Web 服务当前由后台任务运行（`127.0.0.1:8765`）；重启方式见 `05_DEV_GUIDE.md`。

## 一句话架构

```
自然语言需求
  → [design] LLM 自由设计 / 模板缓存复用或改写（designflow + template_cache）
  → [spec] 指标与约束（spec.json）
  → [sim_base] ngspice 合成网表仿真（simrun/engine/measure）
  → [report] 技术报告 + 图表 + 原理图 + BOM（report/charts）→ waiting_approval
  → 用户确认（Web/CLI/MCP）→ 存模板缓存
  → [apply] 回写器件值 → [verify] 重导真实网表复验
  → [pcb] 自动配封装 → 自动布局（去耦电容/连接器规则）→ 板框 → 安装孔 → 布线重试 → DRC → Gerber/BOM/坐标
  → [final_report] 制造包归档（zip）→ 下单前 DFM 自检（dfm.py）→ 报告第 9 节 + Web 卡片
```

更详细的框图见 [`02_ARCHITECTURE.md`](02_ARCHITECTURE.md)。
