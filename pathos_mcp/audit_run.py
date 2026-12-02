"""Post-game Pathos .Adventure + run trajectory JSONL audit tool."""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from typing import Any

def _repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def resolve_runs_dir(runs_dir: str = "") -> str:
    if runs_dir and runs_dir.strip():
        return os.path.abspath(os.path.expanduser(runs_dir.strip()))
    env_runs = (os.environ.get("PATHOS_RUNS_DIR") or "").strip()
    if env_runs:
        return os.path.abspath(os.path.expanduser(env_runs))
    env_log = (os.environ.get("PATHOS_LOG_DIR") or "").strip()
    if env_log:
        return os.path.join(os.path.abspath(os.path.expanduser(env_log)), "runs")
    repo_root = _repo_root()
    repo_logs = os.path.join(repo_root, "logs")
    repo_runs = os.path.join(repo_logs, "runs")
    norm_root = repo_root.replace("\\", "/").lower()
    if os.path.isdir(repo_runs) or os.path.isdir(repo_logs):
        return repo_runs
    if (
        os.path.isdir(repo_root)
        and os.access(repo_root, os.W_OK)
        and "site-packages" not in norm_root
        and "dist-packages" not in norm_root
    ):
        return repo_runs
    return os.path.join(os.path.expanduser("~"), ".pathos-mcp", "logs", "runs")


def resolve_adventures_dir(adventures_dir: str = "") -> str:
    if adventures_dir and adventures_dir.strip():
        return os.path.abspath(os.path.expanduser(adventures_dir.strip()))
    env_adv = (os.environ.get("PATHOS_ADVENTURES_DIR") or "").strip()
    if env_adv:
        return os.path.abspath(os.path.expanduser(env_adv))
    env_game = (os.environ.get("PATHOS_GAME_DIR") or "").strip()
    if env_game:
        return os.path.join(os.path.abspath(os.path.expanduser(env_game)), "Adventures")
    candidates = [
        os.path.join(_repo_root(), "Game", "Adventures"),
        os.path.join(os.getcwd(), "Game", "Adventures"),
        os.path.join(os.path.expanduser("~"), "Pathos", "Adventures"),
    ]
    for cand in candidates:
        if os.path.isdir(cand):
            return os.path.abspath(cand)
    return ""

HIGH_VALUE_LOOT_KW = (
    "scroll of enchantment", "scroll of identify", "scroll of teleportation",
    "scroll of genocide", "scroll of replication", "scroll of charging",
    "cloak of", "plate mail", "dragon scale", "ring of", "amulet of",
    "wand of", "greatsword", "bag of", "magic lamp", "magic marker",
    "potion of gain", "potion of divinity", "unicorn horn", "blessed",
    "强化卷轴", "鉴定卷轴", "灭绝卷轴", "复制卷轴", "充能卷轴",
    "斗篷", "板甲", "龙鳞", "戒指", "护符", "魔杖", "收纳之袋", "独角兽角",
)

SHRINE_NPC_KW = ("dryad", "dark_cleric", "holy_cleric", "artisan", "witch", "shrine")
SHOPKEEPER_KW = ("shopkeeper", "merchant")


def _depth_sort_key(name: str) -> tuple[int, int, str]:
    m = re.match(r"^_level//depth_\s*(\d+)$", name)
    if m:
        return (0, int(m.group(1)), name)
    return (1, 0, name)


def _is_walkable_desc(desc: str) -> bool:
    for blk in ("[stone wall]", "[earth]", "[iron bars]", "[rock]"):
        if blk in desc:
            return False
    return True


def _find_adventure(hero: str, adventures_dir: str) -> str:
    files = glob.glob(os.path.join(adventures_dir, "*.Adventure"))
    if not files:
        raise FileNotFoundError(f"No .Adventure files in {adventures_dir}")
    if hero:
        target = hero.strip().lower()
        for f in files:
            base = os.path.splitext(os.path.basename(f))[0].lower()
            if base == target or target in base:
                return f
        raise FileNotFoundError(f"No .Adventure matching hero={hero!r}")
    files.sort(key=os.path.getmtime, reverse=True)
    return files[0]


def _load_run_trajectory(
    seed_hex: str,
    hero: str,
    run_log_path: str,
    runs_dir: str,
    seed_code: int | None = None,
) -> tuple[str | None, list[dict]]:
    cand: str | None = None
    if run_log_path and os.path.isfile(run_log_path):
        cand = run_log_path
    elif os.path.isdir(runs_dir):
        seed_candidates: list[str] = []
        if seed_code is not None:
            seed_candidates.append(str(seed_code))
        if seed_hex:
            seed_candidates.append(seed_hex)
            hex_no_prefix = seed_hex[2:] if seed_hex.lower().startswith("0x") else seed_hex
            if re.fullmatch(r"[0-9a-fA-F]+", hex_no_prefix):
                seed_dec = int(hex_no_prefix, 16)
                seed_candidates.append(str(seed_dec))
                padded = hex_no_prefix if len(hex_no_prefix) % 2 == 0 else "0" + hex_no_prefix
                rev_dec = int.from_bytes(bytes.fromhex(padded), "little")
                seed_candidates.append(str(rev_dec))

        seen_seeds: set[str] = set()
        uniq_seeds: list[str] = []
        for s in seed_candidates:
            if s and s not in seen_seeds:
                seen_seeds.add(s)
                uniq_seeds.append(s)

        pattern_tiers: list[list[str]] = []
        if uniq_seeds and hero:
            pattern_tiers.append([os.path.join(runs_dir, f"run_{s}_{hero}*.jsonl") for s in uniq_seeds])
        if uniq_seeds:
            pattern_tiers.append([os.path.join(runs_dir, f"run_{s}_*.jsonl") for s in uniq_seeds])
        if hero:
            pattern_tiers.append([os.path.join(runs_dir, f"run_*_{hero}*.jsonl")])

        for tier in pattern_tiers:
            matches: list[str] = []
            for pat in tier:
                matches.extend(glob.glob(pat))
            if matches:
                matches.sort(key=os.path.getmtime, reverse=True)
                cand = matches[0]
                break

        if not cand:
            latest_meta = os.path.join(runs_dir, "latest_run.json")
            if os.path.isfile(latest_meta):
                try:
                    with open(latest_meta, "r", encoding="utf-8") as mf:
                        meta = json.load(mf)
                    meta_hero = str(meta.get("hero") or "").strip().lower()
                    meta_path = str(meta.get("path") or "").strip()
                    if meta_path and os.path.isfile(meta_path):
                        if not hero or meta_hero == hero.strip().lower():
                            cand = meta_path
                except Exception:
                    pass

    events: list[dict] = []
    if cand:
        with open(cand, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except Exception:
                    pass
    return cand, events


def parse_adventure(adv_path: str) -> dict[str, Any]:
    with open(adv_path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()

    seed = ""
    seed_code: int | None = None
    clock = 0
    for ln in lines[:80]:
        ms_q = re.match(r'^\s*seed\s+"(#?[0-9a-fA-F]+)"\s+(0x[0-9a-fA-F]+);', ln)
        ms_h = re.match(r"^\s*seed\s+(0x[0-9a-fA-F]+);", ln)
        if ms_q:
            seed_code = int(ms_q.group(1).lstrip("#"), 16)
            seed = ms_q.group(2)
        elif ms_h:
            seed = ms_h.group(1)
            seed_code = int(seed, 16)
        mc = re.match(r"^\s*clock\s+(\d+);", ln)
        if mc:
            clock = int(mc.group(1))

    # Parse characters for shrine keepers / shopkeepers
    char_info: dict[str, dict[str, Any]] = {}
    cur_cid: str | None = None
    cur_map = ""
    maps: dict[str, dict[str, Any]] = {}
    memories: dict[str, set[tuple[int, int]]] = {}

    # Find player section offset so we only treat memories under player/final section
    in_player_mem = False
    cur_mem_map: str | None = None

    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        # Character block
        mc = re.match(r"^\s*character\s+@(\w+)\s*$", ln)
        if mc:
            cur_cid = mc.group(1)
            char_info[cur_cid] = {"id": cur_cid, "entity": "", "shrine": "", "name": "", "dead": False}
            i += 1
            while i < n:
                sub = lines[i]
                if sub.startswith("\t\t") or sub.startswith("        "):
                    pass
                elif re.match(r"^\s*(character|map|player|memory)\b", sub) or sub.strip() == "}":
                    break
                s = sub.strip()
                if s.startswith("entity ["):
                    m_e = re.search(r"entity \[([^\]]+)\]", s)
                    if m_e:
                        char_info[cur_cid]["entity"] = m_e.group(1)
                elif s.startswith("shrine ["):
                    m_s = re.search(r"shrine \[([^\]]+)\]", s)
                    if m_s:
                        char_info[cur_cid]["shrine"] = m_s.group(1)
                elif s.startswith("name ["):
                    m_n = re.search(r"name \[([^\]]+)\]", s)
                    if m_n:
                        char_info[cur_cid]["name"] = m_n.group(1)
                elif s.startswith("deceased;"):
                    char_info[cur_cid]["dead"] = True
                i += 1
            continue

        # Map block
        mm = re.match(r"^\s*map\s+\[([^\]]+)\]\s+atmosphere\s+\[([^\]]+)\]\s+difficulty\s+(\d+)\s+(\d+)\s+x\s+(\d+)", ln)
        if mm:
            mname = mm.group(1)
            maps[mname] = {
                "name": mname,
                "atmosphere": mm.group(2),
                "difficulty": int(mm.group(3)),
                "width": int(mm.group(4)),
                "height": int(mm.group(5)),
                "tiles": {},
                "char_refs": {},
            }
            cur_map = mname
            i += 1
            while i < n:
                sub = lines[i]
                mt = re.match(r"^\s*\((\d+),(\d+)\)\s*(.*)$", sub)
                if mt:
                    xy = (int(mt.group(1)), int(mt.group(2)))
                    desc = mt.group(3)
                    maps[cur_map]["tiles"][xy] = desc
                    for ref in re.findall(r"@(\w+)", desc):
                        maps[cur_map]["char_refs"][ref] = xy
                    i += 1
                    continue
                if sub.strip().startswith("}") or re.match(r"^\s*map\s+\[", sub) or re.match(r"^\s*player\b", sub):
                    break
                i += 1
            continue

        if re.match(r"^\s*player\s+@\w+", ln) or re.match(r'^\s*player\s+"[^"]+"~', ln):
            in_player_mem = True

        if in_player_mem:
            mmem = re.match(r"^\s*memory\s+\[([^\]]+)\]", ln)
            if mmem:
                cur_mem_map = mmem.group(1)
                memories.setdefault(cur_mem_map, set())
                saw_brace = "{" in ln
                i += 1
                while i < n:
                    sub = lines[i]
                    stripped = sub.strip()
                    if stripped == "{" and not saw_brace:
                        saw_brace = True
                        i += 1
                        continue
                    if stripped.startswith("}"):
                        break
                    if not stripped and not saw_brace:
                        break
                    if re.match(r"^\s*(memory\s+\[|shuffle\b|player\b|map\b|event\b)", sub):
                        break
                    for mx, my in re.findall(r"\((\d+),(\d+)\)", sub):
                        memories[cur_mem_map].add((int(mx), int(my)))
                    i += 1
                continue

        i += 1

    return {
        "seed": seed,
        "seed_code": seed_code,
        "clock": clock,
        "maps": maps,
        "memories": memories,
        "characters": char_info,
    }


def audit_adventure(
    hero: str = "",
    run_log_path: str = "",
    adventures_dir: str = "",
    runs_dir: str = "",
) -> dict[str, Any]:
    resolved_adv_dir = resolve_adventures_dir(adventures_dir)
    resolved_runs_dir = resolve_runs_dir(runs_dir)
    if not resolved_adv_dir or not os.path.isdir(resolved_adv_dir):
        loc_hint = f" ({resolved_adv_dir})" if resolved_adv_dir else ""
        return {
            "ok": False,
            "adventures_dir": resolved_adv_dir,
            "runs_dir": resolved_runs_dir,
            "error": (
                f"未找到 Pathos Adventures 存档目录{loc_hint}。"
                "请设置环境变量 PATHOS_ADVENTURES_DIR（指向 Adventures 目录）或 PATHOS_GAME_DIR（指向游戏根目录），"
                "或通过参数 adventures_dir / --adventures-dir 传入。 / "
                "Pathos Adventures directory not found. Please set PATHOS_ADVENTURES_DIR or PATHOS_GAME_DIR "
                "environment variable, or pass adventures_dir / --adventures-dir explicitly."
            ),
        }

    adv_path = _find_adventure(hero, resolved_adv_dir)
    hero_name = os.path.splitext(os.path.basename(adv_path))[0]
    parsed = parse_adventure(adv_path)
    seed = parsed["seed"]
    seed_code = parsed.get("seed_code")
    maps = parsed["maps"]
    memories = parsed["memories"]
    chars = parsed["characters"]

    traj_path, traj_events = _load_run_trajectory(seed, hero_name, run_log_path, resolved_runs_dir, seed_code=seed_code)

    # Index trajectory per level
    traj_by_level: dict[str, list[dict]] = {}
    karma_trace: list[int] = []
    for ev in traj_events:
        lname = ev.get("level_key") or ev.get("level_name") or ""
        traj_by_level.setdefault(lname, []).append(ev)
        if ev.get("karma") is not None:
            try:
                karma_trace.append(int(ev["karma"]))
            except Exception:
                pass

    # Determine max main-dungeon depth touched
    max_depth = 0
    for mname, mem in memories.items():
        if mem:
            dm = re.match(r"^_level//depth_\s*(\d+)$", mname)
            if dm:
                max_depth = max(max_depth, int(dm.group(1)))

    # Inspect all visited maps + skipped depths up to max_depth
    target_maps = set()
    for mname, mem in memories.items():
        if mem:
            target_maps.add(mname)
    for d in range(1, max_depth + 1):
        k = f"_level//depth_ {d}"
        if k in maps:
            target_maps.add(k)

    levels_report: list[dict[str, Any]] = []
    recommendations: list[str] = []

    for mname in sorted(target_maps, key=_depth_sort_key):
        m = maps.get(mname)
        if not m:
            continue
        tiles = m["tiles"]
        mem = memories.get(mname, set())
        total_tiles = m["width"] * m["height"]
        explored_tiles = len(mem)

        walkable_coords = [xy for xy, d in tiles.items() if _is_walkable_desc(d)]
        walkable_count = len(walkable_coords)
        explored_walkable = sum(1 for xy in walkable_coords if xy in mem)
        walkable_pct = round(100.0 * explored_walkable / walkable_count, 1) if walkable_count else 0.0
        tile_pct = round(100.0 * explored_tiles / total_tiles, 1) if total_tiles else 0.0

        passages = []
        fixtures = []
        missed_loot = []
        shrines = []
        shops = []

        for xy, desc in sorted(tiles.items()):
            seen = xy in mem
            low = desc.lower()
            if any(k in low for k in ("staircase", "ladder", "transportal", "rift", "portal")):
                is_branch = any(b in low for b in ("clay", "jade", "wooden", "transportal"))
                passages.append({"xy": list(xy), "seen": seen, "is_branch": is_branch, "desc": desc[:120]})
                if is_branch and not seen:
                    recommendations.append(f"[{mname}] 漏掉关键支线入口 {list(xy)}: {desc[:80]}")

            if any(k in low for k in ("[altar]", "[workbench]", "[fountain]", "[grave]", "[pentagram]", "[stall]", "[throne]")):
                fixtures.append({"xy": list(xy), "seen": seen, "desc": desc[:120]})
                if "[workbench]" in low and not seen:
                    recommendations.append(f"[{mname}] 漏掉工作台 {list(xy)}")
                if "[stall]" in low and not seen:
                    recommendations.append(f"[{mname}] 漏掉商店货摊 {list(xy)}")

            if "{" in desc and not seen:
                if any(kw in low for kw in HIGH_VALUE_LOOT_KW):
                    missed_loot.append({"xy": list(xy), "desc": desc[:120]})

        for ref_id, xy in m["char_refs"].items():
            ci = chars.get(ref_id)
            if not ci:
                continue
            ent = (ci.get("entity") or "").lower()
            sh = ci.get("shrine") or ""
            seen = xy in mem
            if sh or any(k in ent for k in SHRINE_NPC_KW):
                shrines.append({"xy": list(xy), "seen": seen, "entity": ci["entity"], "shrine": sh, "name": ci["name"]})
                if not seen:
                    recommendations.append(f"[{mname}] 漏掉神龛NPC {sh or ci['entity']} at {list(xy)}")
            elif any(k in ent for k in SHOPKEEPER_KW):
                shops.append({"xy": list(xy), "seen": seen, "entity": ci["entity"], "name": ci["name"]})

        if explored_tiles == 0:
            recommendations.append(f"[{mname}] 整层探索率为 0%（可能被陷阱门跳过），需补探。")
        elif walkable_pct < 80.0:
            recommendations.append(f"[{mname}] 可通行区域探索仅 {walkable_pct}% ({explored_walkable}/{walkable_count})，未按九宫格探满。")

        # Match JSONL steps for this level (check both internal name and display hint)
        depth_m = re.match(r"^_level//depth_\s*(\d+)$", mname)
        lvl_steps = traj_by_level.get(mname, [])
        if not lvl_steps and depth_m:
            dnum = int(depth_m.group(1))
            for k, evs in traj_by_level.items():
                if f"dungeon {dnum}" in k.lower() or f"depth_{dnum}" in k.lower() or k == str(dnum):
                    lvl_steps = evs
                    break
        unique_visited = len({(e.get("x"), e.get("y")) for e in lvl_steps if e.get("x") is not None})

        levels_report.append({
            "map": mname,
            "total_tiles": total_tiles,
            "explored_tiles": explored_tiles,
            "tile_explore_pct": tile_pct,
            "walkable_tiles": walkable_count,
            "explored_walkable": explored_walkable,
            "walkable_explore_pct": walkable_pct,
            "logged_steps": len(lvl_steps),
            "logged_unique_coords": unique_visited,
            "passages": passages,
            "fixtures": fixtures,
            "shrine_npcs": shrines,
            "shopkeepers": shops,
            "missed_high_value_loot": missed_loot[:12],
        })

    if karma_trace and min(karma_trace) >= 0 and max(karma_trace) >= 200:
        recommendations.append(f"整局最低业力为 {min(karma_trace)}（最高 {max(karma_trace)}），从未利用正业力首次跌破0零惩罚机制去神龛消费！")

    return {
        "hero": hero_name,
        "adventure_file": adv_path,
        "seed": seed,
        "clock": parsed["clock"],
        "trajectory_file": traj_path,
        "trajectory_total_events": len(traj_events),
        "karma_summary": {
            "min": min(karma_trace) if karma_trace else None,
            "max": max(karma_trace) if karma_trace else None,
            "final": karma_trace[-1] if karma_trace else None,
        },
        "levels": levels_report,
        "recommendations": recommendations,
    }


def format_report(rep: dict[str, Any]) -> str:
    if rep.get("ok") is False or ("error" in rep and "levels" not in rep):
        return str(rep.get("error") or "Audit failed.")
    lines = [
        f"# Pathos 局后探索与路线审计: {rep['hero']} (seed={rep['seed']}, clock={rep['clock']})",
        f"- 存档: `{rep['adventure_file']}`",
        f"- 坐标轨迹日志: `{rep['trajectory_file'] or '无'}` (事件数: {rep['trajectory_total_events']})",
    ]
    ks = rep.get("karma_summary") or {}
    if ks.get("final") is not None:
        lines.append(f"- 业力区间: min={ks['min']} / max={ks['max']} / final={ks['final']}")
    lines.append("")
    lines.append("## 各层探索率与遗漏清单")
    for lv in rep["levels"]:
        lines.append(
            f"### {lv['map']} — 格探索 {lv['explored_tiles']}/{lv['total_tiles']} ({lv['tile_explore_pct']}%), "
            f"可行走 {lv['explored_walkable']}/{lv['walkable_tiles']} ({lv['walkable_explore_pct']}%)"
            + (f", 轨迹独立坐标 {lv['logged_unique_coords']} ({lv['logged_steps']}步)" if lv["logged_steps"] else "")
        )
        if lv["passages"]:
            p_str = "; ".join(f"{'✓' if p['seen'] else '✗漏'} {p['xy']} {p['desc'][:55]}" for p in lv["passages"])
            lines.append(f"  - 出入口: {p_str}")
        if lv["shrine_npcs"]:
            s_str = "; ".join(f"{'✓' if s['seen'] else '✗漏'} {s['xy']} {s['shrine'] or s['entity']}" for s in lv["shrine_npcs"])
            lines.append(f"  - 神龛NPC: {s_str}")
        if lv["fixtures"]:
            f_str = "; ".join(f"{'✓' if f['seen'] else '✗漏'} {f['xy']} {f['desc'][:45]}" for f in lv["fixtures"])
            lines.append(f"  - 设施: {f_str}")
        if lv["missed_high_value_loot"]:
            l_str = "; ".join(f"{x['xy']} {x['desc'][:45]}" for x in lv["missed_high_value_loot"][:5])
            lines.append(f"  - 漏掉高价值掉落: {l_str}")
    if rep["recommendations"]:
        lines.append("\n## 关键复盘建议")
        for r in rep["recommendations"]:
            lines.append(f"- {r}")
    return "\n".join(lines)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Pathos post-game exploration & trajectory audit")
    ap.add_argument("--hero", default="", help="Hero name (default: latest .Adventure)")
    ap.add_argument("--run-log", default="", help="Optional trajectory JSONL path")
    ap.add_argument("--adventures-dir", default="", help="Path to Adventures directory (overrides PATHOS_ADVENTURES_DIR)")
    ap.add_argument("--runs-dir", default="", help="Path to runs log directory (overrides PATHOS_RUNS_DIR)")
    ap.add_argument("--json", action="store_true", help="Output raw JSON")
    args = ap.parse_args()
    data = audit_adventure(
        hero=args.hero,
        run_log_path=args.run_log,
        adventures_dir=args.adventures_dir,
        runs_dir=args.runs_dir,
    )
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else format_report(data))
