import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from mcp.server.fastmcp import FastMCP

try:
    from .audit_run import audit_adventure, format_report
    from .game_tips import ContextualTipEngine
    from .item_knowledge import query_item_guide
    from .proficiency_combat import (
        COMBAT_FORMULAS,
        QUAL_META,
        ProficiencyBriefThrottler,
        build_loadout_proficiency,
        evaluate_combat_matchups,
        lookup_spell_progression,
        skill_tier_summary,
    )
except ImportError:
    from audit_run import audit_adventure, format_report
    from game_tips import ContextualTipEngine
    from item_knowledge import query_item_guide
    from proficiency_combat import (
        COMBAT_FORMULAS,
        QUAL_META,
        ProficiencyBriefThrottler,
        build_loadout_proficiency,
        evaluate_combat_matchups,
        lookup_spell_progression,
        skill_tier_summary,
    )


def _resolve_log_dir() -> str:
    env_log = (os.environ.get("PATHOS_LOG_DIR") or "").strip()
    if env_log:
        return os.path.abspath(os.path.expanduser(env_log))
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    repo_logs = os.path.join(repo_root, "logs")
    norm_root = repo_root.replace("\\", "/").lower()
    fallback_logs = os.path.join(os.path.expanduser("~"), ".pathos-mcp", "logs")
    if os.path.isdir(repo_logs):
        return repo_logs if os.access(repo_logs, os.W_OK) else fallback_logs
    if (
        os.path.isdir(repo_root)
        and os.access(repo_root, os.W_OK)
        and "site-packages" not in norm_root
        and "dist-packages" not in norm_root
    ):
        return repo_logs
    return fallback_logs


BASE_URL = os.environ.get("PATHOS_BRIDGE_URL", "http://127.0.0.1:18765").rstrip("/")
THOUGHT_WEBHOOK_URL = (
    os.environ.get("PATHOS_THOUGHT_URL")
    or os.environ.get("PILOT_GUARD_URL")
    or ""
).strip().rstrip("/")
LOG_DIR = _resolve_log_dir()
STATUS_FILE = os.environ.get("PATHOS_STATUS_FILE") or os.path.join(LOG_DIR, "session_status.json")
RUNS_DIR = os.environ.get("PATHOS_RUNS_DIR") or os.path.join(LOG_DIR, "runs")
ADVENTURES_DIR = os.environ.get("PATHOS_ADVENTURES_DIR", "")

_last_traj_key: tuple | None = None

mcp = FastMCP("pathos-mcp")
_tip_engine = ContextualTipEngine()
_prof_throttler = ProficiencyBriefThrottler()


def _record_step(st: dict, action_desc: str = "") -> None:
    global _last_traj_key
    try:
        if not st or not st.get("arena_running"):
            return
        p = st.get("player") or {}
        px, py = p.get("x"), p.get("y")
        if (
            not isinstance(px, (int, float))
            or isinstance(px, bool)
            or not isinstance(py, (int, float))
            or isinstance(py, bool)
        ):
            return
        seed = str(st.get("seed_code") or st.get("seed") or "noseed").replace("#", "0x")
        hero = re.sub(r"[^A-Za-z0-9_\u4e00-\u9fff-]+", "_", str(p.get("name") or "hero"))
        lvl = st.get("level") or {}
        lvl_key = f"{lvl.get('branch') or ''}:{lvl.get('name') or ''}:{lvl.get('index')}"
        turn = st.get("turn")
        traj_key = (seed, hero, lvl_key, px, py, turn, action_desc)
        if traj_key == _last_traj_key:
            return
        _last_traj_key = traj_key

        os.makedirs(RUNS_DIR, exist_ok=True)
        run_path = os.path.join(RUNS_DIR, f"run_{seed}_{hero}.jsonl")
        now_iso = datetime.now().isoformat()
        rec = {
            "ts": now_iso,
            "turn": turn,
            "seed": seed,
            "hero": hero,
            "level_name": lvl.get("name"),
            "branch": lvl.get("branch"),
            "depth": lvl.get("index"),
            "level_key": lvl_key,
            "x": px,
            "y": py,
            "hp": p.get("hp"),
            "hp_max": p.get("hp_max"),
            "mp": p.get("mp"),
            "mp_max": p.get("mp_max"),
            "karma": p.get("karma"),
            "gold": p.get("gold") if p.get("gold") is not None else st.get("gold"),
            "action": action_desc,
        }
        with open(run_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        latest_path = os.path.join(RUNS_DIR, "latest_run.json")
        with open(latest_path, "w", encoding="utf-8") as f:
            json.dump(
                {"seed": seed, "hero": hero, "path": run_path, "updated_at": now_iso},
                f,
                ensure_ascii=False,
                indent=2,
            )
    except Exception:
        pass


class StateDeduplicator:
    """Keeps MCP state responses minimal by stripping redundant static fields and omitting unchanged sections."""

    def __init__(self):
        self._last_inv_sig: str | None = None
        self._last_eq_sig: str | None = None
        self._last_sp_sig: str | None = None
        self._last_attr_sig: str | None = None
        self._last_combat_sig: str | None = None
        self._last_res_sig: str | None = None
        self._last_level_sig: str | None = None
        self._last_log_id: int = -1

    def reset(self) -> None:
        self._last_inv_sig = None
        self._last_eq_sig = None
        self._last_sp_sig = None
        self._last_attr_sig = None
        self._last_combat_sig = None
        self._last_res_sig = None
        self._last_level_sig = None
        self._last_log_id = -1

    @staticmethod
    def _compact_item(it: dict) -> dict:
        out: dict = {}
        for k in ("index", "slot", "name", "item_key", "type", "item_type", "quantity", "sanctity", "enchantment", "charges", "corpse_key", "uses"):
            v = it.get(k)
            if v is not None and v != [] and not (k == "quantity" and v == 1):
                out[k] = v
        if it.get("is_corpse"):
            out["is_corpse"] = True
        if it.get("is_container"):
            out["is_container"] = True
            if it.get("contents"):
                out["contents"] = it["contents"]
        return out

    @staticmethod
    def _compact_entity(e: dict) -> dict:
        out: dict = {}
        for k in ("name", "entity_key", "kind", "x", "y", "dist", "dir", "hp", "hp_max", "defence", "attack_class", "damage_class", "speed"):
            v = e.get(k)
            if v is not None:
                out[k] = v
        for flag in ("hostile", "allied", "neutral", "is_unique", "is_domestic"):
            if e.get(flag):
                out[flag] = True
        if e.get("hazards"):
            out["hazards"] = e["hazards"]
        return out

    @staticmethod
    def _compact_player(p: dict, attr_sig_prev: str | None, combat_sig_prev: str | None, res_sig_prev: str | None):
        out: dict = {}
        for k in ("name", "cls", "level", "xp", "hp", "hp_max", "mp", "mp_max", "nutrition", "appetite", "karma", "x", "y"):
            v = p.get(k)
            if v is not None:
                out[k] = v
        if p.get("encumbrance") and p.get("encumbrance") != "unencumbered":
            out["encumbrance"] = p["encumbrance"]
        for opt in ("offbalanced", "stuck", "deceased", "wanted", "is_polymorphed", "polymorph_entity", "affliction", "punishment", "steed"):
            v = p.get(opt)
            if v:
                out[opt] = v
        if p.get("stuck") and p.get("stuck_tries"):
            out["stuck_tries"] = p["stuck_tries"]
        if p.get("effects"):
            out["effects"] = p["effects"]
        if p.get("properties"):
            out["properties"] = p["properties"]

        attr_sig = json.dumps(p.get("attributes"), ensure_ascii=False, sort_keys=True)
        if attr_sig != attr_sig_prev and p.get("attributes") is not None:
            out["attributes"] = p["attributes"]

        combat_sig = json.dumps(p.get("combat"), ensure_ascii=False, sort_keys=True)
        if combat_sig != combat_sig_prev and p.get("combat") is not None:
            out["combat"] = p["combat"]

        res_sig = json.dumps(p.get("resistances"), ensure_ascii=False, sort_keys=True)
        if res_sig != res_sig_prev and p.get("resistances"):
            out["resistances"] = p["resistances"]

        return out, attr_sig, combat_sig, res_sig


_state_deduper = StateDeduplicator()


def _http_get(path: str, timeout: float = 8.0) -> dict:
    with urllib.request.urlopen(BASE_URL + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _http_post(path: str, body: dict, timeout: float = 15.0) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + path,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _push_thought(text: str) -> bool:
    if not text or not THOUGHT_WEBHOOK_URL:
        return False
    try:
        data = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            THOUGHT_WEBHOOK_URL + "/preview/thought",
            data=data,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.6):
            return True
    except Exception:
        return False


def _save_status(st: dict, thought: str = "", objective: str = "", action_desc: str = "") -> None:
    try:
        status_dir = os.path.dirname(STATUS_FILE)
        if status_dir:
            os.makedirs(status_dir, exist_ok=True)
        payload = {
            "updated_at": datetime.now().isoformat(),
            "controller": "LLM-MCP-Agent",
            "level": st.get("level"),
            "turn": st.get("turn"),
            "player": st.get("player"),
            "inventory_count": len(st.get("inventory") or []),
            "thought": {
                "objective": objective or thought,
                "reason": thought,
                "action": action_desc,
            },
        }
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _format_annotated_ascii(mv: dict) -> str:
    raw = mv.get("ascii") or ""
    if not raw:
        return ""
    ox = mv.get("ascii_origin_x", 0)
    oy = mv.get("ascii_origin_y", 0)
    lines = raw.splitlines()
    width = max((len(l) for l in lines), default=0)
    tens = "     " + "".join(str((ox + i) // 10) if (ox + i) % 5 == 0 else " " for i in range(width))
    ones = "     " + "".join(str((ox + i) % 10) for i in range(width))
    out = [tens, ones]
    for idx, line in enumerate(lines):
        out.append(f"y={oy + idx:2d} {line}")
    return "\n".join(out)


def _summarize_state(
    st: dict,
    include_full_tiles: bool = False,
    include_all_tips: bool = False,
    force_proficiency: bool = False,
    delta: bool = True,
) -> dict:
    if not st.get("arena_running"):
        _tip_engine.reset()
        _prof_throttler.reset()
        _state_deduper.reset()
        out = {
            "screen": st.get("screen"),
            "arena_running": False,
            "heroes": st.get("heroes"),
            "ui": st.get("ui"),
        }
        if st.get("seed") is not None:
            out["seed"] = st.get("seed")
        if st.get("seed_code") is not None:
            out["seed_code"] = st.get("seed_code")
        return out

    mv = st.get("map_view") or {}
    feats = mv.get("visible_features") or []

    def _feat_keep(f: dict) -> bool:
        if not delta:
            return True
        kind = f.get("kind")
        if kind in ("passage", "fixture"):
            return True
        if kind == "door" and f.get("state") in ("Closed", "Locked"):
            return True
        return bool(f.get("visible")) or int(f.get("dist") or 99) <= 4

    doors = [f for f in feats if f.get("kind") == "door" and _feat_keep(f)]
    passages = [f for f in feats if f.get("kind") == "passage" and _feat_keep(f)]
    fixtures = [f for f in feats if f.get("kind") == "fixture" and _feat_keep(f)]
    traps = [f for f in feats if f.get("kind") == "trap" and _feat_keep(f)]
    boulders = [f for f in feats if f.get("kind") == "boulder" and _feat_keep(f)]

    ov = st.get("overlays") or {}
    raw_player = st.get("player") or {}
    if delta:
        player_out, attr_sig, combat_sig, res_sig = _state_deduper._compact_player(
            raw_player,
            _state_deduper._last_attr_sig,
            _state_deduper._last_combat_sig,
            _state_deduper._last_res_sig,
        )
        _state_deduper._last_attr_sig = attr_sig
        _state_deduper._last_combat_sig = combat_sig
        _state_deduper._last_res_sig = res_sig
    else:
        player_out = raw_player

    summary: dict = {
        "screen": st.get("screen"),
        "arena_running": True,
        "turn": st.get("turn"),
    }
    if st.get("seed") is not None:
        summary["seed"] = st.get("seed")
    if st.get("seed_code") is not None:
        summary["seed_code"] = st.get("seed_code")
    if st.get("busy"):
        summary["busy"] = True

    lvl = st.get("level")
    lvl_sig = json.dumps(lvl, ensure_ascii=False, sort_keys=True)
    if not delta or lvl_sig != _state_deduper._last_level_sig:
        summary["level"] = lvl
        _state_deduper._last_level_sig = lvl_sig

    summary["player"] = player_out
    if st.get("interactables"):
        summary["interactables"] = st.get("interactables")
    summary["ascii_map"] = _format_annotated_ascii(mv)

    raw_entities = mv.get("visible_entities") or []
    if raw_entities:
        summary["visible_entities"] = [_state_deduper._compact_entity(e) for e in raw_entities] if delta else raw_entities

    lvl_dict = lvl or {}
    lvl_idx = lvl_dict.get("index")
    exploration_summary: dict = {
        "explored_tiles_count": lvl_dict.get("explored_tiles_count"),
        "explored_walkable_count": lvl_dict.get("explored_walkable_count"),
        "closed_or_locked_doors": [[d["x"], d["y"], d.get("state")] for d in doors if d.get("state") in ("Closed", "Locked")],
        "known_passages": [[p["x"], p["y"], p.get("name")] for p in passages],
        "known_fixtures": [[fx["x"], fx["y"], fx.get("name")] for fx in fixtures],
        "shrine_npcs": [[e["x"], e["y"], e.get("shrine_name") or e.get("name")] for e in raw_entities if e.get("shrine_name")],
    }
    if (
        (lvl_dict.get("branch") or "").lower() in ("dungeon", "地牢", "")
        and lvl_idx in (2, 3, 4)
        and not any("clay" in (p.get("name") or "").lower() or "黏土" in (p.get("name") or "") for p in passages)
    ):
        exploration_summary["branch_alert"] = "主地牢2~4层尚未发现矿镇黏土梯(clay staircase down)，下石梯前务必探清未开门与空白象限！"
    elif (
        isinstance(lvl_idx, int)
        and 3 <= lvl_idx <= 8
        and any("jade" in (p.get("name") or "").lower() or "玉梯" in (p.get("name") or "") for p in passages)
    ):
        exploration_summary["branch_alert"] = "本层已发现玉梯(jade ladder up → 推箱子 Sokoban)，建议优先进入拿保命神器！"
    summary["exploration_summary"] = exploration_summary

    vitems = mv.get("visible_items") or []
    if vitems:
        summary["visible_items"] = [
            {
                "x": vi["x"],
                "y": vi["y"],
                "dist": vi.get("dist"),
                "dir": vi.get("dir"),
                "items": [_state_deduper._compact_item(it) for it in (vi.get("items") or [])],
            }
            for vi in vitems
        ] if delta else vitems

    if doors or not delta:
        summary["doors"] = doors
    if passages or not delta:
        summary["passages"] = passages
    if fixtures or not delta:
        summary["fixtures"] = fixtures
    if traps or not delta:
        summary["traps"] = traps
    if boulders or not delta:
        summary["boulders"] = boulders

    inv_raw = st.get("inventory") or []
    inv_compact = [_state_deduper._compact_item(i) for i in inv_raw] if delta else inv_raw
    inv_sig = json.dumps(inv_compact, ensure_ascii=False, sort_keys=True)
    if not delta or inv_sig != _state_deduper._last_inv_sig:
        summary["inventory"] = inv_compact
        _state_deduper._last_inv_sig = inv_sig

    eq_raw = st.get("equipment") or []
    eq_compact = [_state_deduper._compact_item(e) for e in eq_raw] if delta else eq_raw
    eq_sig = json.dumps(eq_compact, ensure_ascii=False, sort_keys=True)
    if not delta or eq_sig != _state_deduper._last_eq_sig:
        summary["equipment"] = eq_compact
        _state_deduper._last_eq_sig = eq_sig

    sp_raw = st.get("spells") or []
    sp_sig = json.dumps(sp_raw, ensure_ascii=False, sort_keys=True)
    if (not delta and sp_raw) or (delta and sp_raw and sp_sig != _state_deduper._last_sp_sig):
        summary["spells"] = sp_raw
        _state_deduper._last_sp_sig = sp_sig
    elif not delta:
        summary["spells"] = sp_raw

    all_logs = st.get("logs") or []
    if delta:
        new_logs = [lg for lg in all_logs if int(lg.get("id", -1)) > _state_deduper._last_log_id]
        if new_logs:
            summary["logs"] = new_logs[-12:]
            _state_deduper._last_log_id = max(int(lg.get("id", -1)) for lg in new_logs)
    else:
        summary["logs"] = all_logs[-12:]

    if delta:
        ov_out: dict = {}
        if ov.get("is_modal_blocked"):
            ov_out["is_modal_blocked"] = True
        if ov.get("active_queries"):
            ov_out["active_queries"] = ov["active_queries"]
        open_panels = {k: v for k, v in (ov.get("panels") or {}).items() if v}
        if open_panels:
            ov_out["open_panels"] = open_panels
        if ov_out:
            summary["overlays"] = ov_out
    else:
        summary["overlays"] = ov

    combat_eval = evaluate_combat_matchups(st)
    if combat_eval:
        summary["combat_assessment"] = combat_eval
    prof_brief = _prof_throttler.emit_if_changed(st, force=force_proficiency)
    if prof_brief:
        summary["proficiency_brief"] = prof_brief
    tip_pack = _tip_engine.inject_for_state(st, include_all=include_all_tips)
    if tip_pack["contextual_tips"]:
        summary["contextual_tips"] = tip_pack["contextual_tips"]
    if tip_pack["active_tip_ids"]:
        summary["active_tip_ids"] = tip_pack["active_tip_ids"]
    if ov.get("is_modal_blocked"):
        summary["ui"] = st.get("ui")
    if include_full_tiles:
        summary["explored_tiles"] = mv.get("explored_tiles") or []
    return summary


def _dir_from_delta(dx: int, dy: int) -> str:
    return {
        (0, -1): "North",
        (0, 1): "South",
        (-1, 0): "West",
        (1, 0): "East",
        (-1, -1): "NorthWest",
        (1, -1): "NorthEast",
        (-1, 1): "SouthWest",
        (1, 1): "SouthEast",
        (0, 0): "Self",
    }[(dx, dy)]


@mcp.tool()
def pathos_health() -> str:
    """Check Pathos game HTTP Bridge health, version, and active screen."""
    try:
        res = _http_get("/health", timeout=4.0)
        return json.dumps(res, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


@mcp.tool()
def pathos_get_ui() -> str:
    """Get all currently visible WPF buttons (index, text, bounds) and visible texts."""
    res = _http_get("/ui", timeout=5.0)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def pathos_think(thought: str) -> str:
    """Update the live low-frequency preview window bottom caption with your current reasoning/plan."""
    ok = _push_thought(thought)
    try:
        st = _http_get("/state?radius=8", timeout=4.0)
        _save_status(st, thought=thought, action_desc="think")
    except Exception:
        pass
    return json.dumps({"ok": True, "preview_updated": ok, "thought": thought}, ensure_ascii=False)


@mcp.tool()
def pathos_get_tips(query: str = "", category: str = "", current_scene_only: bool = True) -> str:
    """Query code-verified Pathos hidden mechanics and tips.
    - When current_scene_only=True and query/category are empty, fetches live /state and returns ALL tips matching the current scene (without throttling).
    - When query or category is provided (or current_scene_only=False), searches the full catalog of code-verified Pathos mechanics."""
    if current_scene_only and not query and not category:
        try:
            st = _http_get("/state?radius=15", timeout=6.0)
            matched = _tip_engine.match_all(st)
            return json.dumps({
                "mode": "current_scene",
                "count": len(matched),
                "tips": matched,
            }, ensure_ascii=False, indent=2)
        except Exception as e:
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
    tips = _tip_engine.search(query=query, category=category)
    return json.dumps({
        "mode": "catalog_search",
        "query": query,
        "category": category,
        "count": len(tips),
        "tips": tips,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def pathos_item_guide(category: str = "", query: str = "") -> str:
    """Query exact Pathos Wiki, item, monster & recipe data extracted from HelpContext.cs, PathosItems.cs, PathosEntities.cs, PathosAttributes/Properties/Classes/Races.
    - category: 'shop_buy_ranking' | 'wiki' | 'attribute' | 'property' | 'element' | 'punishment' | 'affliction' | 'class' | 'skill' | 'race' | 'trap' | 'shrine' | 'diet' | 'polymorph' | 'material' | 'evolution' | 'shop' | 'weapon' | 'melee' | 'reach' | 'ranged' | 'thrown' | 'scroll' | 'potion' | 'wand' | 'ring' | 'book' | 'food' | 'boots' | 'gloves' | 'cloak' | 'amulet' | 'helmet' | 'shield' | 'eyewear' | 'instrument' | 'key' | 'artifact' | 'recipe' | 'entity'.
    - query: search items, monsters & built-in Wiki entries by keyword (e.g. '沙漠之鹰', '巨人杀手', '力量', 'reflection', 'DamageBoost').
    """
    return json.dumps(query_item_guide(category=category, query=query), ensure_ascii=False, indent=2)


@mcp.tool()
def pathos_combat_and_proficiency(spell_or_skill: str = "", include_formulas: bool = True) -> str:
    """Inspect exact Pathos combat math & proficiency (Unskilled -> Champion) progression.
    - If spell_or_skill is provided (e.g. 'polymorph', 'heavy armour', 'dual wielding', 'identify', '火球'), returns its exact 6-tier progression (Unskilled->Champion) plus combat formulas.
    - Otherwise fetches live /state and returns: full loadout proficiency (all equipped items, carried skill items/spellbooks, learned spells from Unskilled to Champion), real-time hit%/crit%/expected-dmg/TTK combat assessment against all visible hostiles, and exact game formulas."""
    if spell_or_skill:
        q = spell_or_skill.strip()
        out: dict = {"query": q, "qualification_tiers": QUAL_META}
        sp = lookup_spell_progression(q)
        if sp:
            out["spell_progression"] = sp
        else:
            out["skill_progression"] = skill_tier_summary(q, "unskilled", skill_bonus=1)
            out["all_tiers"] = {
                tier: skill_tier_summary(q, tier, skill_bonus=1)["current_effect"]
                for tier in ["unskilled", "proficient", "specialist", "expert", "master", "champion"]
            }
        if include_formulas:
            out["formulas"] = COMBAT_FORMULAS
        return json.dumps(out, ensure_ascii=False, indent=2)

    try:
        st = _http_get("/state?radius=15", timeout=6.0)
    except Exception as e:
        return json.dumps({
            "ok": False,
            "error": str(e),
            "qualification_tiers": QUAL_META,
            "formulas": COMBAT_FORMULAS if include_formulas else None,
        }, ensure_ascii=False, indent=2)

    out = {
        "arena_running": bool(st.get("arena_running")),
        "player_combat": (st.get("player") or {}).get("combat"),
        "player_attributes": (st.get("player") or {}).get("attributes"),
        "proficiency_brief": build_loadout_proficiency(st, include_full_spell_tiers=True),
        "combat_assessment": evaluate_combat_matchups(st),
        "qualification_tiers": QUAL_META,
    }
    if include_formulas:
        out["formulas"] = COMBAT_FORMULAS
    return json.dumps(out, ensure_ascii=False, indent=2)


@mcp.tool()
def pathos_get_state(radius: int = 15, full: bool = False, after_log_id: int | None = None) -> str:
    """Get structured Pathos game state: player stats, annotated ASCII map, visible entities/items/features, inventory, equipment, spells, logs, and overlays.
    Calling pathos_get_state resets delta tracking so a fresh snapshot of inventory/equipment/attributes/combat is returned cleanly."""
    q = f"/state?radius={radius}&full={1 if full else 0}"
    if after_log_id is not None:
        q += f"&after_log_id={after_log_id}"
    st = _http_get(q, timeout=8.0)
    _record_step(st, "get_state")
    if after_log_id is None:
        _state_deduper.reset()
    return json.dumps(_summarize_state(st, include_full_tiles=full, delta=True), ensure_ascii=False, separators=(",", ":"))


@mcp.tool()
def pathos_act(action_json: str, thought: str = "") -> str:
    """Execute one action in Pathos via POST /action and return result + refreshed game state.
    Examples of action_json:
      {"type": "move", "dir": "East"}
      {"type": "attack", "dir": "North"}
      {"type": "open_door", "dir": "West"} / {"type": "kick_door", "dir": "West"}
      {"type": "struggle"} / {"type": "untrap", "dir": "Self"} / {"type": "push_boulder", "dir": "East"}
      {"type": "pickup", "index": 0} / {"type": "equip", "index": 1} / {"type": "drop", "index": 0}
      {"type": "use", "index": 0, "on_floor": true}
      {"type": "traverse"} / {"type": "rest", "turns": 5} / {"type": "search", "turns": 5} / {"type": "pray"}
      {"type": "select_square", "x": 14, "y": 23} / {"type": "operate_square", "x": 14, "y": 23}
      {"type": "operate_fixture", "x": 10, "y": 8} / {"type": "operate_asset", "index": 0, "on_floor": true}
      {"type": "ui_click", "text": "结束这次冒险"} / {"type": "ui_dismiss"}
      {"type": "direct_choose", "dir": "North"} / {"type": "target_choose", "x": 10, "y": 12} / {"type": "quantity_choose", "amount": 1}
      {"type": "start_new_game", "hero": "valkyrie"} / {"type": "continue_game"}
    """
    body = json.loads(action_json) if isinstance(action_json, str) else dict(action_json)
    body.setdefault("wait_until_idle", True)
    body.setdefault("wait_ms", 120)
    if thought:
        _push_thought(thought)
    res = _http_post("/action", body, timeout=20.0)
    st = res.get("state") or _http_get("/state?radius=15", timeout=8.0)
    _record_step(st, str(body.get("type") or ""))
    if thought:
        _save_status(st, thought=thought, action_desc=res.get("action_result", str(body.get("type"))))
    out = {
        "ok": res.get("ok", True),
        "action_result": res.get("action_result"),
        "state": _summarize_state(st, include_full_tiles=False, delta=True),
    }
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


@mcp.tool()
def pathos_act_batch(
    actions_json: str,
    thought: str = "",
    stop_on_hostile: bool = True,
    stop_on_modal: bool = True,
    stop_on_damage: bool = True,
) -> str:
    """Execute a sequence of actions safely, auto-stopping early on combat/hostiles, modal overlays, traps (stuck), damage taken, or action failure."""
    actions = json.loads(actions_json) if isinstance(actions_json, str) else list(actions_json)
    if thought:
        _push_thought(thought)

    prev_st = _http_get("/state?radius=15", timeout=8.0)
    prev_p = prev_st.get("player") or {}
    prev_hp = prev_p.get("hp") or 0
    prev_effects = {e.get("name") for e in (prev_p.get("effects") or []) if e.get("name")}
    prev_affliction = prev_p.get("affliction")
    results = []
    stopped_reason = None
    last_st = prev_st

    for idx, act_body in enumerate(actions):
        body = dict(act_body)
        body.setdefault("wait_until_idle", True)
        body.setdefault("wait_ms", 100)
        res = _http_post("/action", body, timeout=20.0)
        last_st = res.get("state") or _http_get("/state?radius=15", timeout=8.0)
        _record_step(last_st, str(body.get("type") or ""))
        results.append({"step": idx, "type": body.get("type"), "ok": res.get("ok"), "result": res.get("action_result")})

        if not res.get("ok", True):
            stopped_reason = f"action_failed: {res.get('action_result')}"
            break
        if not last_st.get("arena_running"):
            stopped_reason = f"left_arena: {last_st.get('screen')}"
            break
        p = last_st.get("player") or {}
        if p.get("deceased"):
            stopped_reason = "player_deceased"
            break
        if p.get("stuck"):
            stopped_reason = f"player_stuck (tries={p.get('stuck_tries')})"
            break
        if stop_on_modal and ((last_st.get("overlays") or {}).get("is_modal_blocked")):
            stopped_reason = f"modal_blocked: {(last_st.get('overlays') or {}).get('active_queries')}"
            break
        cur_affliction = p.get("affliction")
        if cur_affliction and cur_affliction != prev_affliction:
            stopped_reason = f"new_affliction: {cur_affliction}"
            break
        cur_effects = {e.get("name") for e in (p.get("effects") or []) if e.get("name")}
        new_effects = cur_effects - prev_effects
        if new_effects and body.get("type") not in ("use", "rest", "wait"):
            stopped_reason = f"new_effect: {', '.join(sorted(new_effects))}"
            break
        prev_effects = cur_effects
        prev_affliction = cur_affliction
        cur_hp = p.get("hp") or 0
        if stop_on_damage and cur_hp < prev_hp:
            stopped_reason = f"took_damage ({prev_hp} -> {cur_hp})"
            break
        prev_hp = cur_hp
        if stop_on_hostile:
            near_hostiles = [e for e in ((last_st.get("map_view") or {}).get("visible_entities") or []) if e.get("hostile") and e.get("dist", 99) <= 3]
            if near_hostiles and body.get("type") not in ("attack", "cast"):
                stopped_reason = f"nearby_hostile: {near_hostiles[0].get('name')} at dist={near_hostiles[0].get('dist')}"
                break

    if thought:
        _save_status(last_st, thought=thought, action_desc=f"batch({len(results)}) {stopped_reason or 'completed'}")

    return json.dumps({
        "executed": len(results),
        "stopped_reason": stopped_reason or "completed",
        "results": results,
        "state": _summarize_state(last_st, include_full_tiles=False, delta=True),
    }, ensure_ascii=False, separators=(",", ":"))


@mcp.tool()
def pathos_navigate(
    target_x: int,
    target_y: int,
    thought: str = "",
    max_steps: int = 15,
    stop_on_hostile: bool = True,
    allow_traps: bool = False,
    avoid_hazards: bool = True,
) -> str:
    """Safely navigate toward (target_x, target_y) using explored walkable tiles & Open/Broken doors.
    Automatically pauses and reports back if a hostile appears nearby, a modal opens, you get stuck, you take damage, a closed door blocks the next step, or you reach the target."""
    if thought:
        _push_thought(thought)

    goal = (target_x, target_y)
    steps_taken = []
    stopped_reason = None
    st = _http_get("/state?full=1&radius=15", timeout=8.0)

    for _ in range(max(1, min(max_steps, 40))):
        if not st.get("arena_running"):
            stopped_reason = f"not_in_arena: {st.get('screen')}"
            break
        p = st.get("player") or {}
        if p.get("deceased"):
            stopped_reason = "player_deceased"
            break
        if p.get("stuck"):
            stopped_reason = f"player_stuck (tries={p.get('stuck_tries')})"
            break
        if (st.get("overlays") or {}).get("is_modal_blocked"):
            stopped_reason = f"modal_blocked: {(st.get('overlays') or {}).get('active_queries')}"
            break

        cur = (p.get("x"), p.get("y"))
        if cur == goal:
            stopped_reason = "reached_goal"
            break

        mv = st.get("map_view") or {}
        if stop_on_hostile:
            near_hostiles = [e for e in (mv.get("visible_entities") or []) if e.get("hostile") and e.get("dist", 99) <= 3]
            if near_hostiles:
                stopped_reason = f"nearby_hostile: {near_hostiles[0].get('name')} at ({near_hostiles[0].get('x')},{near_hostiles[0].get('y')}) dist={near_hostiles[0].get('dist')}"
                break

        walkable = set()
        doors = {}
        traps = set()
        for t in mv.get("explored_tiles") or []:
            xy = (t["x"], t["y"])
            if t.get("f") and not t.get("w") and not t.get("b"):
                walkable.add(xy)
        for feat in mv.get("visible_features") or []:
            xy = (feat["x"], feat["y"])
            k = feat.get("kind")
            if k == "boulder":
                walkable.discard(xy)
            elif k == "door":
                doors[xy] = feat.get("state", "Closed")
                walkable.add(xy)
            elif k in ("passage", "fixture"):
                walkable.add(xy)
            elif k == "trap":
                traps.add(xy)
        walkable.add(cur)

        closed_doors = {xy for xy, s in doors.items() if s not in ("Open", "Broken")}
        blocked_entities = {(e["x"], e["y"]) for e in (mv.get("visible_entities") or []) if e.get("hostile")}
        hazard_zones = set()
        if avoid_hazards:
            for e in mv.get("visible_entities") or []:
                if not e.get("hostile"):
                    continue
                hz = e.get("hazards") or []
                if any(
                    "degrade" in h or "Acid" in h or "explosion" in h or "paralys" in h.lower() or "麻痹" in h
                    for h in hz
                ):
                    ex, ey = e["x"], e["y"]
                    for ox in (-1, 0, 1):
                        for oy in (-1, 0, 1):
                            pt = (ex + ox, ey + oy)
                            if pt != cur and pt != goal:
                                hazard_zones.add(pt)

        # BFS to goal
        q = deque([cur])
        parent = {cur: None}
        found = False
        while q:
            u = q.popleft()
            if u == goal:
                found = True
                break
            u_is_cd = u in closed_doors
            for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)]:
                v = (u[0] + dx, u[1] + dy)
                if v in parent or v in blocked_entities or v in hazard_zones:
                    continue
                if v not in walkable and v != goal:
                    continue
                if not allow_traps and v in traps and v != goal:
                    continue
                if v in closed_doors and v != goal:
                    continue
                if dx != 0 and dy != 0:
                    if u_is_cd or v in closed_doors:
                        continue
                    c1 = (u[0] + dx, u[1])
                    c2 = (u[0], u[1] + dy)
                    if c1 not in walkable or c2 not in walkable or c1 in closed_doors or c2 in closed_doors:
                        continue
                parent[v] = u
                q.append(v)

        if not found:
            stopped_reason = f"no_clear_path_to_{goal}"
            break

        nxt = goal
        while parent[nxt] != cur:
            nxt = parent[nxt]

        if nxt in closed_doors:
            stopped_reason = f"closed_door_ahead_at_{nxt}"
            break

        d = _dir_from_delta(nxt[0] - cur[0], nxt[1] - cur[1])
        prev_hp = p.get("hp") or 0
        res = _http_post("/action", {"type": "move", "dir": d, "wait_until_idle": True, "wait_ms": 90}, timeout=15.0)
        st = _http_get("/state?full=1&radius=15", timeout=8.0)
        _record_step(st, "navigate")
        new_p = st.get("player") or {}
        new_pos = (new_p.get("x"), new_p.get("y"))
        steps_taken.append({"to": nxt, "dir": d, "pos": new_pos, "res": res.get("action_result")})

        if (new_p.get("hp") or 0) < prev_hp:
            stopped_reason = f"took_damage ({prev_hp} -> {new_p.get('hp')})"
            break
        if new_pos == cur:
            stopped_reason = f"blocked_moving_to_{nxt}"
            break
    else:
        stopped_reason = "max_steps_reached"

    if thought:
        _save_status(st, thought=thought, action_desc=f"navigate({goal}) -> {stopped_reason}")

    return json.dumps({
        "goal": list(goal),
        "steps_taken": len(steps_taken),
        "stopped_reason": stopped_reason,
        "trace": steps_taken,
        "state": _summarize_state(st, include_full_tiles=False, delta=True),
    }, ensure_ascii=False, separators=(",", ":"))


@mcp.tool()
def pathos_postgame_audit(
    hero: str = "",
    run_log_path: str = "",
    raw_json: bool = False,
    adventures_dir: str = "",
) -> str:
    """局后离线对比审计：读取 .Adventure 存档与运行轨迹日志 (*.jsonl)，输出每层真实探索率、漏掉的矿镇/推箱子/神龛/商店/工作台/高价值装备及优化建议。"""
    try:
        rep = audit_adventure(
            hero=hero,
            run_log_path=run_log_path,
            adventures_dir=adventures_dir or ADVENTURES_DIR,
            runs_dir=RUNS_DIR,
        )
        if raw_json:
            return json.dumps(rep, ensure_ascii=False, indent=2)
        return format_report(rep)
    except Exception as e:
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
