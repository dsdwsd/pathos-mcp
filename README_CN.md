# pathos-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](pyproject.toml)
[![.NET 10 Windows](https://img.shields.io/badge/.NET-10.0--windows-512bd4.svg)](AgentBridge/AgentBridge.csproj)
[![MCP Tools](https://img.shields.io/badge/MCP%20Tools-11-00a86b.svg)](pathos_mcp/server.py)

[English](README.md) | 中文说明

面向 *Pathos: Nethack Codex* 桌面版的 MCP（Model Context Protocol）服务器与 .NET 扩展桥接器，支持 AI Agent 实时观察战局、推导战斗数学与熟练度收益、检索离线全量图鉴与实战机制，并在局后自动审计探索覆盖率。

> [!NOTE]
> 离线百科检索（649 物品 / 691 怪物 / 23 魔像配方 / 61 法术）、技能熟练度 6 阶查表、部分自动化测试以及 `.Adventure` 局后审计均可在**无游戏客户端**环境下独立运行。
> 若需实时观测与操控游戏，须自备 Windows 独立桌面版 Pathos（包含 `PathosGame.exe`），并编译安装本仓库的 `AgentBridge` 扩展插件（**本仓库不包含游戏本体**）。

---

## 核心亮点

- **11 个专精 MCP 工具**：涵盖游戏健康检查、增量状态读取、WPF 界面按钮识别、单步/批量安全执行、自动避障寻路、思维链看板推送、实时战局技巧、战斗数学计算、全量离线图鉴与局后审计。
- **状态增量去重省 Token**：`_state_deduper` 对背包、装备、属性与战斗评估字段进行哈希比对，未变化字段自动折叠为 `"_unchanged": true`（仅在调用 `pathos_get_state` 时刷新基线），大幅降低多回合长对局的上下文消耗。
- **1:1 复刻 `PathosEngine` 战斗公式与 6 阶熟练度**：内置 `Unskilled -> Basic -> Skilled -> Expert -> Master -> Champion` 六阶技能/法术熟练度成长表，结合实时攻防面板精确计算命中率、暴击率、期望伤害与击杀回合数（TTK），以及双持命中/暴击/格挡惩罚与重甲施法成功率。
- **122 条场景触发实战技巧**：基于源码验证的隐性机制库（含**可变形吃装永久加属性清单**、**祝福灭绝计算器**、矿镇/推箱子/神龛/工作台策略、陷阱与怪物危害预警等），可按当前局面自动触发并支持全库关键词检索。
- **全量离线图鉴数据**：随包附带从游戏源码提取的离线知识库，涵盖 **649 种物品**、**691 种怪物实体**、**23 个魔像合成配方**、**61 个法术**以及内置 Wiki、职业、种族、属性、特性与商店购买评级。
- **局后探索率对比审计**：对比 `.Adventure` 存档与 `run_*.jsonl` 轨迹日志，逐层核对真实探索率，定位遗漏的矿镇、推箱子、神龛、商店、工作台与未拾取的高价值装备。

---

## 目录结构

```text
pathos-mcp/
├── mcp_server.py                 # 零配置根目录入口脚本（stdio MCP）
├── pyproject.toml                # 包配置与 pathos-mcp CLI 入口定义
├── requirements.txt              # Python 运行依赖（mcp>=1.2.0）
├── AgentBridge/                  # C# (.NET 10 Windows) 游戏内扩展桥接插件
│   ├── AgentBridge.csproj        # 扩展工程配置（自动复制 DLL 到 Expansions 目录）
│   ├── AgentBridgeExpansion.cs   # Pathos 游戏扩展生命周期挂载入口
│   ├── BridgeServer.cs           # 本地 HTTP 服务（/health /state /ui /action）
│   └── Refl.cs                   # 游戏内部状态与动作反射辅助类
├── pathos_mcp/                   # Python MCP 核心包
│   ├── server.py                 # FastMCP 服务定义与 11 个 MCP 工具实现
│   ├── proficiency_combat.py     # 6 阶熟练度表、武器/法术解析与战斗期望计算
│   ├── game_tips.py              # 122 条场景触发实战技巧引擎
│   ├── item_knowledge.py         # 离线图鉴检索（物品/怪物/Wiki/配方/购买评级）
│   ├── audit_run.py              # .Adventure 存档与 run_*.jsonl 局后对比审计器
│   └── data/                     # 离线 JSON 数据目录
│       ├── item_catalog.json     # 649 物品及装备/卷轴/药水/神器数据
│       ├── entity_catalog.json   # 691 怪物属性、抗性、威胁与可变形吃装数据
│       ├── spells_progression.json # 61 个法术与熟练度 6 阶详情
│       └── wiki_catalog.json     # 游戏内置 Wiki、属性、职业、种族、配方等
├── integrations/
│   └── pi/                       # Pi Coding Agent 集成插件与玩家提示词模板
│       ├── pathos-mcp.ts         # Pi 扩展（懒加载长连接 MCP 子进程 + /pathos 命令）
│       └── pathos-player.md      # Agent 自主游玩指南与策略模板
├── scripts/
│   └── launch_game.cmd           # 启动 Pathos 桌面版并开启桥接端口
├── examples/
│   ├── auto_explore.py           # 自主探索示例脚本
│   └── test_play.py              # 基础 HTTP 桥接操控演示脚本
└── tests/
    └── test_game_tips.py         # 离线技巧引擎、战斗数学、图鉴与审计自动化测试
```

---

## MCP 工具清单 (11 个)

| 工具名称 | 核心作用 | 关键参数 |
| :--- | :--- | :--- |
| `pathos_health` | 检查游戏 HTTP Bridge 连通性、扩展版本及当前所处界面 | 无 |
| `pathos_get_state` | 获取结构化当前战局（人物属性、ASCII 地图、可见怪物/物品/地形、背包、装备、法术、日志与弹窗），并重置增量去重基线 | `radius` (默认 `15`), `full` (默认 `false`), `after_log_id` |
| `pathos_get_ui` | 读取当前可见的 WPF 界面按钮（索引、文本、坐标框）与可见文本 | 无 |
| `pathos_act` | 执行单个游戏动作并返回动作结果与增量刷新状态（支持移动、攻击、开关踢门、拾取、穿脱、使用、上下楼、祈祷、UI 点击等） | `action_json`, `thought` |
| `pathos_act_batch` | 安全顺序执行一串动作，遇到敌对目标、弹窗遮挡、受困、掉血或动作失败时自动提前中断 | `actions_json`, `thought`, `stop_on_hostile`, `stop_on_modal`, `stop_on_damage` |
| `pathos_navigate` | 基于已探索可通行地块与已开启/破损门，自动避障寻路至目标坐标；临近敌怪、遇门或触发异常时暂停回报 | `target_x`, `target_y`, `thought`, `max_steps`, `stop_on_hostile`, `allow_traps`, `avoid_hazards` |
| `pathos_think` | 将当前推理与行动计划推送到外部低频预览看板（需配合 `PATHOS_THOUGHT_URL`）并同步保存会话状态 | `thought` |
| `pathos_get_tips` | 获取基于当前战局自动触发的源码级实战技巧，或检索全库 122 条隐性机制（如吃装、灭绝、工作台等） | `query`, `category`, `current_scene_only` (默认 `true`) |
| `pathos_combat_and_proficiency` | 查询指定技能/法术的 6 阶熟练度面板，或结合实时 `/state` 评估全身装备/法术熟练度及对所有可见敌对目标的命中/暴击/期望伤害/TTK | `spell_or_skill`, `include_formulas` (默认 `true`) |
| `pathos_item_guide` | 离线检索 649 物品、691 怪物、23 魔像配方、商店购买评级（`shop_buy_ranking`）、内置 Wiki 与职业种族属性 | `category`, `query` |
| `pathos_postgame_audit` | 读取 `.Adventure` 存档与 `run_*.jsonl` 轨迹日志，生成每层真实探索率、遗漏要素与高价值掉落审计报告 | `hero`, `run_log_path`, `raw_json`, `adventures_dir` |

---

## 快速开始

### 1. 安装 Python 依赖

需要 Python `3.10+`，克隆仓库后任选一种方式安装：

```bash
# 方式 A：仅安装依赖（适合直接通过 mcp_server.py 运行）
pip install -r requirements.txt

# 方式 B：以可编辑模式安装包（同时注册 pathos-mcp 命令）
pip install -e .
```

### 2. 编译并安装游戏桥接插件（仅实时游玩需要）

需要安装 **.NET 10 SDK**（Windows 目标框架 `net10.0-windows`）以及 Windows 桌面版 Pathos：

```powershell
dotnet build AgentBridge/AgentBridge.csproj -c Release -p:PathosGameDir="你的Pathos桌面版目录"
```

构建说明：
- 默认会自动将编译产物（`*.AgentBridgeExpansion.dll`）复制到 `"你的Pathos桌面版目录\Expansions"` 文件夹中；如需禁用自动复制，可附加参数 `-p:CopyToGame=false`。
- 程序集版本前缀由 `-p:PathosVersionPrefix` 控制，默认为 `w2026.0806.1358`（需与你的 Pathos 客户端主版本匹配，可在编译时按需覆盖）。
- 也可以先设置环境变量 `PATHOS_GAME_DIR`，再直接执行 `dotnet build AgentBridge/AgentBridge.csproj -c Release`。

使用仓库自带脚本启动游戏（默认监听 `http://127.0.0.1:18765`）：

```cmd
set PATHOS_GAME_DIR=你的Pathos桌面版目录
scripts\launch_game.cmd
```

启动后可先调用 `pathos_health` 或访问 `http://127.0.0.1:18765/health` 确认扩展加载成功。

### 3. 配置 MCP 客户端

在 Claude Desktop、Cursor 或 Windsurf 的 MCP 配置文件中添加如下服务条目（任选直接执行 `mcp_server.py` 或使用 `pip install -e .` 注册的 `pathos-mcp` 命令）：

**方式 A：使用 `python` 运行根目录脚本**

```json
{
  "mcpServers": {
    "pathos-mcp": {
      "command": "python",
      "args": ["/path/to/pathos-mcp/mcp_server.py"],
      "env": {
        "PATHOS_BRIDGE_URL": "http://127.0.0.1:18765"
      }
    }
  }
}
```

**方式 B：使用已安装的 `pathos-mcp` 命令**

```json
{
  "mcpServers": {
    "pathos-mcp": {
      "command": "pathos-mcp",
      "env": {
        "PATHOS_BRIDGE_URL": "http://127.0.0.1:18765"
      }
    }
  }
}
```

### 4. 环境变量说明

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `PATHOS_BRIDGE_URL` | `http://127.0.0.1:18765` | `AgentBridge` 游戏内 HTTP 服务监听地址 |
| `PATHOS_LOG_DIR` | 仓库 `logs/` 或系统临时目录 | 会话状态与行动轨迹的根目录 |
| `PATHOS_RUNS_DIR` | `<PATHOS_LOG_DIR>/runs` | 每局动作轨迹日志 `run_*.jsonl` 的保存与读取目录 |
| `PATHOS_STATUS_FILE` | `<PATHOS_LOG_DIR>/session_status.json` | 当前对局思考摘要与状态快照写入路径 |
| `PATHOS_ADVENTURES_DIR` | 自动探测系统常见 Pathos 存档路径 | `.Adventure` 存档目录，供局后审计自动匹配最新存档 |
| `PATHOS_GAME_DIR` | 未设置 | Pathos 桌面版目录（包含 `PathosGame.exe`），供构建与 `launch_game.cmd` 使用 |
| `PATHOS_THOUGHT_URL` | 空（禁用） | 可选 Webhook 地址，接收 `pathos_think` 推送的实时思考文本 |

### 5. Pi 扩展集成

仓库 `integrations/pi/` 提供了面向 Pi Coding Agent 的即用扩展：

- `integrations/pi/pathos-mcp.ts`：以懒加载长连接 stdio 子进程方式托管 `mcp_server.py`（支持代码热重载检测），向 Pi 注册统一的 `pathos_mcp` 工具，并提供 `/pathos status`、`/pathos restart`、`/pathos stop` 斜杠命令。
  - 若复制到 Pi 扩展目录（如 `~/.pi/agent/extensions/pathos-mcp.ts`），请设置环境变量 `PATHOS_MCP_DIR=/path/to/pathos-mcp`（可选 `PATHOS_PYTHON` 指定 Python 解释器）。
- `integrations/pi/pathos-player.md`：配套的实战操作规范与自主游玩提示词参考。

---

## 验证与测试

无需启动游戏客户端，即可在离线环境下运行完整单元测试与审计 CLI 校验：

```bash
# 运行离线技巧引擎、战斗数学、图鉴、MCP 工具链路与局后审计测试
python tests/test_game_tips.py

# 查看局后审计工具命令行参数说明
python pathos_mcp/audit_run.py --help
```
