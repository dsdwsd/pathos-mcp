import json
import os
import sys
import time
import urllib.request
from collections import deque

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("PATHOS_BRIDGE_URL", "http://127.0.0.1:18765").rstrip("/")


def get(path):
    with urllib.request.urlopen(f"{BASE}{path}", timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def act(payload):
    req = urllib.request.Request(
        f"{BASE}/action",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_grid(st):
    mv = st["map_view"]
    lines = mv["ascii"].split("\n")
    ox = mv["ascii_origin_x"]
    oy = mv["ascii_origin_y"]
    grid = {}
    for dy, line in enumerate(lines):
        for dx, ch in enumerate(line):
            grid[(ox + dx, oy + dy)] = ch
    return grid


def dir_from_delta(dx, dy):
    return {
        (0, -1): "North",
        (0, 1): "South",
        (1, 0): "East",
        (-1, 0): "West",
        (1, -1): "NorthEast",
        (-1, -1): "NorthWest",
        (1, 1): "SouthEast",
        (-1, 1): "SouthWest",
    }[(dx, dy)]


def bfs_next_step(grid, start, targets):
    q = deque([start])
    parent = {start: None}
    passable = set("./>+<_$0@")
    doors = set("+")
    while q:
        cur = q.popleft()
        if cur in targets and cur != start:
            node = cur
            while parent[node] != start:
                node = parent[node]
            return node, cur
        # Prefer cardinal directions first; disallow diagonal corner-cutting through walls/doors
        cur_ch = grid.get(cur, " ")
        for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)]:
            nx, ny = cur[0] + dx, cur[1] + dy
            nxt = (nx, ny)
            if nxt in parent:
                continue
            ch = grid.get(nxt, " ")
            if dx != 0 and dy != 0:
                if cur_ch in doors or ch in doors:
                    continue
                c1 = grid.get((cur[0] + dx, cur[1]), " ")
                c2 = grid.get((cur[0], cur[1] + dy), " ")
                if c1 not in passable or c2 not in passable:
                    continue
            if ch in passable or nxt in targets:
                parent[nxt] = cur
                q.append(nxt)
    return None, None


def run_demo(steps=25):
    # 1. Test UI toggle commands first
    print("--- UI Panel Toggle Test ---")
    st0 = get("/state")
    if not st0["overlays"]["panels"].get("inventory", False):
        r = act({"type": "command", "command": "Inventory", "wait_ms": 250})
        print("Opened Inventory:", r["state"]["overlays"]["panels"])
    r = act({"type": "command", "command": "Inventory", "wait_ms": 250})
    print("Closed Inventory:", r["state"]["overlays"]["panels"])

    visited = set()
    for step in range(1, steps + 1):
        st = get("/state")
        if not st.get("arena_running"):
            print("Arena stopped:", st.get("screen"))
            break
        p = st["player"]
        if p["deceased"]:
            print("Player died at turn", st["turn"])
            break

        pos = (p["x"], p["y"])
        visited.add(pos)
        mv = st["map_view"]
        ents = [e for e in mv["visible_entities"] if e["hostile"]]
        feats = mv["visible_features"]
        items = mv["visible_items"]

        # Handle modal overlays if any
        if st["overlays"]["is_modal_blocked"]:
            print(f"[{step}] Modal overlay active: {st['overlays']}, dismissing")
            act({"type": "ui_dismiss", "wait_ms": 200})
            continue

        # 1. Adjacent hostile -> attack
        adj_hostile = [e for e in ents if e["dist"] == 1]
        if adj_hostile:
            t = adj_hostile[0]
            r = act({"type": "attack", "dir": t["dir"], "wait_until_idle": True})
            print(f"[{step}] Attack {t['name']} -> {r['action_result']} hp={r['state']['player']['hp']}/{r['state']['player']['hp_max']}")
            continue

        # 2. Pickup non-corpse items on current square
        here_items = [it for it in items if it["x"] == pos[0] and it["y"] == pos[1]]
        if here_items:
            pickable = [i for i in here_items[0]["items"] if "尸体" not in i["name"] and "corpse" not in i["name"].lower()]
            if pickable:
                r = act({"type": "pickup", "index": pickable[0]["index"], "wait_until_idle": True})
                print(f"[{step}] Pickup {pickable[0]['name']} -> {r['action_result']}")
                continue

        # 3. Low HP -> rest if no hostiles visible
        if p["hp"] < p["hp_max"] * 0.6 and not ents:
            r = act({"type": "rest", "turns": 5, "wait_until_idle": True})
            print(f"[{step}] Rest -> hp={r['state']['player']['hp']}/{r['state']['player']['hp_max']}")
            continue

        grid = parse_grid(st)

        # 4. Walk toward visible hostile
        if ents:
            t = min(ents, key=lambda e: e["dist"])
            nxt, goal = bfs_next_step(grid, pos, {(t["x"], t["y"])})
            if nxt:
                d = dir_from_delta(nxt[0] - pos[0], nxt[1] - pos[1])
                r = act({"type": "move", "dir": d, "wait_until_idle": True})
                print(f"[{step}] Chase {t['name']} ({d}) -> pos=({r['state']['player']['x']},{r['state']['player']['y']})")
                continue

        # 5. Walk toward closed doors or unexplored frontier
        closed_doors = {(f["x"], f["y"]) for f in feats if f["kind"] == "door" and f["state"] == "Closed"}
        frontier = set()
        for (gx, gy), gch in grid.items():
            if gch in "./>+_<":
                # check if adjacent to unknown ' '
                for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0)]:
                    if grid.get((gx + dx, gy + dy), " ") == " ":
                        frontier.add((gx, gy))
                        break
        targets = frontier | closed_doors
        # prefer targets not yet visited
        unvisited_targets = {t for t in targets if t not in visited} or targets

        nxt, goal = bfs_next_step(grid, pos, unvisited_targets)
        if nxt:
            # Check if nxt is a locked door
            door_here = [f for f in feats if f["kind"] == "door" and (f["x"], f["y"]) == nxt]
            d = dir_from_delta(nxt[0] - pos[0], nxt[1] - pos[1])
            if door_here and door_here[0]["state"] == "Locked":
                r = act({"type": "kick_door", "dir": d, "wait_until_idle": True})
                print(f"[{step}] Kick locked door {d} -> {r['action_result']}")
            else:
                r = act({"type": "move", "dir": d, "wait_until_idle": True})
                np = r["state"]["player"]
                print(f"[{step}] Explore {d} (goal={goal}) -> pos=({np['x']},{np['y']}) turn={r['state']['turn']}")
        else:
            r = act({"type": "search", "turns": 3, "wait_until_idle": True})
            print(f"[{step}] Search -> {r['action_result']}")

    st = get("/state")
    print("\nFINAL STATE:")
    print("player:", st["player"])
    print("turn:", st["turn"])
    print("ascii:\n" + st["map_view"]["ascii"])
    print("logs:", [l["message"] for l in st["logs"][-6:]])


if __name__ == "__main__":
    run_demo(25)
