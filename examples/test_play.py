import json
import os
import sys
import time
import urllib.request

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


def step_log(label, r):
    st = r["state"]
    p = st["player"]
    print(f"[{label}] ok={r['ok']} res={r['action_result']} | pos=({p['x']},{p['y']}) turn={st['turn']} hp={p['hp']}/{p['hp_max']}")
    ents = [(e["name"], e["x"], e["y"], e["hp"], e["hostile"]) for e in st["map_view"]["visible_entities"]]
    items = [(it["x"], it["y"], [i["name"] for i in it["items"]]) for it in st["map_view"]["visible_items"]]
    print("   entities:", ents, "items:", items)
    print("   logs:", [l["message"] for l in st["logs"][-3:]])


if __name__ == "__main__":
    steps = [
        {"type": "move", "dir": "North", "wait_until_idle": True},
        {"type": "move", "dir": "West", "wait_until_idle": True},
        {"type": "move", "dir": "West", "wait_until_idle": True},
        {"type": "move", "dir": "South", "wait_until_idle": True},
    ]
    for i, s in enumerate(steps, 1):
        r = act(s)
        step_log(f"step{i}", r)

    st = get("/state")
    print("\nASCII AFTER 4 STEPS:\n" + st["map_view"]["ascii"])
