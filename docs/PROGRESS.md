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
