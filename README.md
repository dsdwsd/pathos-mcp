# pathos-mcp

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP stdio](https://img.shields.io/badge/MCP-stdio-10A37F)](https://modelcontextprotocol.io/)
[![.NET 10 WPF Bridge](https://img.shields.io/badge/.NET%2010-WPF%20Bridge-512BD4?logo=dotnet&logoColor=white)](https://dotnet.microsoft.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

English | [中文说明](README_CN.md)

An MCP (`stdio`) server and `.NET 10` `Pathos.Expansion` HTTP Bridge for the standalone Windows desktop edition of *Pathos: Nethack Codex* (`https://github.com/dsdwsd/pathos-mcp`). It exposes live gameplay observation, safe batch execution, shortest-path navigation, real-time combat math, contextual tactical tips, an offline Wiki/item/entity/recipe encyclopedia, and postgame `.Adventure` + JSONL run audits.

> [!NOTE]
> Offline knowledge, combat/proficiency math, catalog tip search, and postgame audit tools work standalone with zero game installation.

> [!WARNING]
> Live gameplay tools require the standalone Windows desktop edition of Pathos (`PathosGame.exe`) with the compiled `AgentBridge` expansion placed in its `Expansions/` folder. Pathos game binaries are **not** bundled in this repository.

## Highlights

- **11 MCP Tools (`FastMCP`, `stdio`)**: Full coverage of live game observation and control, safe multi-step action batching, explored-tile BFS navigation (avoiding hazards, traps, and closed doors), real-time hit/crit/TTK combat math and 6-tier proficiency (`Unskilled` → `Champion`), 122 context-aware gameplay tip rules (including edible-item polymorph guide and blessed genocide calculator), an offline Wiki/item/monster/golem-recipe encyclopedia (649 items, 691 entities, 61 spells), and postgame `.Adventure` + JSONL run auditing.
- **Delta State Deduplication**: `StateDeduplicator` strips redundant static metadata and omits unchanged inventory, equipment, spell, attribute, combat, resistance, level, and log sections across consecutive turns to minimize LLM token overhead.
- **Clean Process Decoupling**: The `.NET 10` WPF `Pathos.Expansion` plugin (`AgentBridge/`) runs in-process inside `PathosGame.exe` and serves a local HTTP Bridge (`127.0.0.1:18765`), while the Python MCP server (`mcp_server.py` / `pathos_mcp/server.py`) communicates over `stdio` with any MCP-compatible client.

## Project Structure

```text
pathos-mcp/
├── mcp_server.py                 # Zero-config stdio MCP entry point
├── pathos_mcp/
│   ├── server.py                 # FastMCP server (11 tools, StateDeduplicator, trajectory logger)
│   ├── game_tips.py              # 122 contextual tip rules, polymorph & genocide calculators
│   ├── item_knowledge.py         # Offline Wiki, item, entity, recipe & shop-ranking queries
│   ├── proficiency_combat.py     # 6-tier skill/spell progression & live combat math engine
│   ├── audit_run.py              # Postgame .Adventure vs JSONL trajectory auditor
│   └── data/                     # Offline JSON catalogs (649 items, 691 entities, 61 spells, Wiki)
├── AgentBridge/
│   ├── AgentBridge.csproj        # .NET 10 Windows WPF Expansion project
│   ├── AgentBridgeExpansion.cs   # Pathos.Expansion entry & game-loop hooks
│   ├── BridgeServer.cs           # Local HTTP server (/health, /ui, /state, /action)
│   └── Refl.cs                   # Reflection helpers for Pathos internals
├── scripts/
│   └── launch_game.cmd           # Windows launcher for PathosGame.exe with PATHOS_BRIDGE_PORT
├── examples/
│   ├── auto_explore.py           # Example HTTP bridge auto-exploration script
│   └── test_play.py              # Example HTTP bridge smoke script
├── integrations/
│   └── pi/
│       ├── pathos-mcp.ts         # Pi extension wrapper (lazy stdio MCP subprocess)
│       └── pathos-player.md      # Pi subagent prompt template
└── tests/
    └── test_game_tips.py         # Contextual tip engine unit tests
```

## MCP Tools (11)

| Tool | Parameters | Purpose |
| :--- | :--- | :--- |
| `pathos_health` | *(none)* | Check HTTP Bridge health, version, and active screen (`MainMenu`, `Arena`, etc.). |
| `pathos_get_ui` | *(none)* | List currently visible WPF buttons (`index`, `text`, `bounds`) and UI text elements. |
| `pathos_think` | `thought: str` | Push current reasoning to the optional preview webhook (`PATHOS_THOUGHT_URL`) and save status JSON. |
| `pathos_get_tips` | `query: str = ""`, `category: str = ""`, `current_scene_only: bool = True` | Return all code-verified tips matching live `/state` (unthrottled) or search the full 122-rule catalog offline. |
| `pathos_item_guide` | `category: str = ""`, `query: str = ""` | Query offline Wiki, shop buy rankings, items, monsters, traits, shrines, diets, polymorph targets, and golem recipes. |
| `pathos_combat_and_proficiency` | `spell_or_skill: str = ""`, `include_formulas: bool = True` | Inspect 6-tier skill/spell progression offline, or compute live loadout proficiency and hit%/crit%/dmg/TTK vs visible hostiles. |
| `pathos_get_state` | `radius: int = 15`, `full: bool = False`, `after_log_id: int \| None = None` | Fetch structured game state (annotated ASCII map, entities, items, player, overlays) and reset delta tracking on full snapshots. |
| `pathos_act` | `action_json: str`, `thought: str = ""` | Execute a single game or UI action (`move`, `attack`, `open_door`, `pickup`, `equip`, `use`, `traverse`, `ui_click`, etc.) and return delta state. |
| `pathos_act_batch` | `actions_json: str`, `thought: str = ""`, `stop_on_hostile: bool = True`, `stop_on_modal: bool = True`, `stop_on_damage: bool = True` | Execute a sequence of actions safely, stopping early on nearby hostiles, modal overlays, stuck/traps, new afflictions, damage, or action failure. |
| `pathos_navigate` | `target_x: int`, `target_y: int`, `thought: str = ""`, `max_steps: int = 15`, `stop_on_hostile: bool = True`, `allow_traps: bool = False`, `avoid_hazards: bool = True` | Navigate toward `(target_x, target_y)` over explored walkable tiles, auto-pausing on closed doors, hostiles, modals, traps, or damage. |
| `pathos_postgame_audit` | `hero: str = ""`, `run_log_path: str = ""`, `raw_json: bool = False`, `adventures_dir: str = ""` | Audit a `.Adventure` save against its JSONL trajectory log for per-floor exploration %, missed branches/shrines/shops/workbenches, and high-value loot. |

## Quick Start

### 1. Install Python Dependencies

```bash
git clone https://github.com/dsdwsd/pathos-mcp.git
cd pathos-mcp
pip install -r requirements.txt
# Or install as an editable package (exposes the `pathos-mcp` console script):
pip install -e .
```

### 2. Build & Install `AgentBridge` (Live Gameplay)

Requires the [.NET 10 SDK](https://dotnet.microsoft.com/download) on Windows and an existing standalone desktop installation of Pathos (`PathosGame.exe`).

```powershell
dotnet build AgentBridge/AgentBridge.csproj -c Release -p:PathosGameDir="C:\Path\To\Pathos"
```

Useful MSBuild properties:
- `-p:PathosVersionPrefix=...` — Match the assembly version prefix expected by your Pathos `Expansions/` folder (default: `w2026.0806.1358`).
- `-p:CopyToGame=false` — Skip automatic copying of `*.AgentBridgeExpansion.dll` into `<PathosGameDir>\Expansions`.

Launch Pathos with the bridge enabled:

```cmd
set PATHOS_GAME_DIR=C:\Path\To\Pathos
set PATHOS_BRIDGE_PORT=18765
scripts\launch_game.cmd
```

### 3. Configure Your MCP Client

For **Claude Desktop**, **Cursor**, or **Windsurf**, add the stdio server to your MCP JSON config:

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

If you installed via `pip install -e .`, you can also use `"command": "pathos-mcp"` with `"args": []`.

### 4. Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `PATHOS_BRIDGE_URL` | `http://127.0.0.1:18765` | HTTP endpoint exposed by `AgentBridge` inside `PathosGame.exe`. |
| `PATHOS_LOG_DIR` | `./logs` (or `~/.pathos-mcp/logs`) | Base directory for status files and trajectory logs. |
| `PATHOS_RUNS_DIR` | `<PATHOS_LOG_DIR>/runs` | Directory where `run_<seed>_<hero>.jsonl` and `latest_run.json` are written. |
| `PATHOS_STATUS_FILE` | `<PATHOS_LOG_DIR>/session_status.json` | Output path for the latest agent thought/status snapshot. |
| `PATHOS_ADVENTURES_DIR` | *(auto-detected)* | Override directory containing Pathos `.Adventure` save files for `pathos_postgame_audit`. |
| `PATHOS_GAME_DIR` | *(unset)* | Path to standalone Pathos directory containing `PathosGame.exe` (used by `AgentBridge.csproj` and `scripts/launch_game.cmd`). |
| `PATHOS_THOUGHT_URL` | *(unset)* | Optional HTTP webhook receiving `POST /preview/thought` updates from `pathos_think`. |

### 5. Optional Pi Integration

`integrations/pi/pathos-mcp.ts` wraps `mcp_server.py` as a lazy-loaded `stdio` subprocess for the Pi coding agent, and `integrations/pi/pathos-player.md` provides a ready-to-use subagent prompt. Point `PATHOS_MCP_DIR` to your clone if you copy `pathos-mcp.ts` into `~/.pi/agent/extensions/`.

## Verification

Run the offline contextual tips test suite and CLI audit help check:

```bash
python tests/test_game_tips.py
python pathos_mcp/audit_run.py --help
```
