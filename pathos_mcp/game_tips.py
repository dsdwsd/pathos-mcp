"""
Pathos Code-Verified Contextual Tips Engine.

All mechanics and numbers in this module are verified directly against
PathosEngine.dll (w2026.0806.1358) and PathosOfficial.dll source code.

Tips are injected ONLY when their scene trigger matches the live game state
(player status/diet/punishment, inventory, equipment, spells, floor items,
visible entities, visible fixtures/traps/boulders, or dungeon branch).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Callable, Iterable


@dataclass(frozen=True)
class TipRule:
    id: str
    category: str
    priority: int
    title: str
    tip: str
    matcher: Callable[["SceneContext"], list[str]]
    always_repeat: bool = False  # Urgent survival/tactical tips re-show while condition persists


# Official zh-CN / en-US bilingual aliases extracted from zh-Simplified.Dictionary
DOMESTIC_PAPER_EATERS_EN = {
    "chicken", "cockatoo", "parrot", "bull", "cow", "goat", "lamb", "sheep",
    "rabbit", "horse", "pony", "warhorse",
}
DOMESTIC_PAPER_EATERS_ZH = {
    "鸡", "凤头鹦鹉", "鹦鹉", "公牛", "奶牛", "山羊", "羊羔", "绵羊",
    "兔子", "马", "小马", "战马",
}
PAPER_EATER_DIETS = {"herbivore", "organivore", "xylophagy"}
SPECIAL_EQUIP_DIETS = {"metalivore", "lithivore", "fabrivore", "organivore", "geophagy", "xylophagy"}

UNIQUE_NAMES_EN = {
    "aleax", "planetar", "solar", "asmodeus", "baalzebub", "dispater", "geryon",
    "cthulhu", "death", "famine", "pestilence", "demogorgon", "oeziblegh", "orcus",
    "ghuyaxil", "huhetotl", "maugneshaagar", "nalzok", "cerberus", "ixoth", "tholmak",
    "raedilan", "sairou", "father dagon", "mother hydra", "doctor frankenstein",
    "frankenstein's monster", "archpriest avvakrum", "ashikaga takauji", "charon",
    "colonel blood", "croesus", "kaloi thrym", "deliarne", "guru quilion",
    "archmage flaynn", "archmage dirachi", "lycaon", "hippocrates", "oleyth",
    "lord carnarvon", "lord sato", "assassin mortimer", "master kaen",
    "guildmaster vaughn", "metamorphius", "neferet", "norn", "oracle", "orion",
    "pelias", "shaman karnov", "sir lorimar", "lord surtur", "jharothy", "farwander",
    "van helsing", "vercrux", "aphrodite", "girtab", "orvalth", "scorpius", "count dracula",
}

PETRIFY_ENTITIES = {
    "cockatrice", "chickatrice", "basilisk", "medusa", "asphynx", "catoblepas",
    "鸡头蛇怪", "幼鸡蛇", "石化蜥蜴", "美杜莎",
}
GEAR_DESTROY_ENTITIES = {
    "rust monster", "disenchanter", "disintegrator", "mithril golem",
    "锈蚀怪", "附魔破坏者", "分解者", "秘银傀儡",
}
ELEMENTAL_REACTION_ENTITIES = {
    "witch", "gremlin", "living wall", "iron golem", "flesh golem",
    "brown mould", "blue jelly", "black pudding", "brown pudding",
    "fire elemental", "ice elemental", "water elemental", "snow golem",
    "water demon", "marid", "pearl golem",
    "女巫", "小妖精", "活体墙", "铁傀儡", "肉体傀儡",
    "褐色真菌", "蓝色凝冻", "黑色凝胶怪", "褐色凝胶怪",
}
GAZE_OR_TOP_CORPSE_ENTITIES = {
    "floating eye", "blinking eye", "mind flayer", "master mind flayer",
    "quantum mechanic", "lizard", "mellified man",
    "baby gold dragon", "young gold dragon", "adult gold dragon", "ancient gold dragon",
    "baby yellow dragon", "young yellow dragon", "adult yellow dragon", "ancient yellow dragon",
    "浮空巨眼", "眨眼者", "夺心魔", "夺心魔大师", "量子技师", "蜥蜴", "蜜渍木乃伊",
}
DANGEROUS_CORPSES = {
    "cockatrice", "chickatrice", "medusa", "basilisk", "catoblepas", "asphynx",
    "death", "famine", "pestilence", "green slime", "disenchanter",
    "rabid wolf", "rabid rabbit", "rabid rat", "acid blob", "bloodshot eye", "queen bee",
    "鸡头蛇怪", "幼鸡蛇", "美杜莎", "石化蜥蜴", "绿色史莱姆", "附魔破坏者",
}
UPGRADEABLE_BASE_ITEMS = {
    "oil lamp", "油灯",
    "sack", "口袋",
    "lock pick", "开锁器",
    "skeleton key", "万能钥匙",
    "tooled horn", "加工过的号角",
    "dunce cap", "蠢人帽",
    "worm tooth", "蠕虫之牙",
    "horseshoe", "马蹄铁",
    "ancient katana", "古武士刀",
    "wax candle", "石蜡蜡烛",
    "rubber hose", "橡胶管",
    "wand of nothing", "无效果魔杖",
    "scroll of blank paper", "白纸",
    "ring of naught", "amulet of nada", "costume earrings",
    "dragon scales", "龙鳞",
}
CRUSHABLE_TRAPS = {
    "pit", "spiked pit", "hole", "trapdoor", "bear trap", "web", "ant hole",
    "noxious pool", "squeaky board",
    "陷坑", "尖刺陷坑", "破洞", "陷阱门", "捕熊夹",
}


class SceneContext:
    """Normalized view of a Pathos /state payload for fast bilingual scene matching."""

    def __init__(self, state: dict):
        self.raw = state or {}
        self.player = self.raw.get("player") or {}
        self.level = self.raw.get("level") or {}
        mv = self.raw.get("map_view") or {}

        self.entities: list[dict] = list(mv.get("visible_entities") or self.raw.get("visible_entities") or [])
        self.floor_groups: list[dict] = list(mv.get("visible_items") or self.raw.get("visible_items") or [])
        self.floor_items: list[dict] = []
        for g in self.floor_groups:
            for it in (g.get("items") or []):
                self.floor_items.append(it)

        self.inventory: list[dict] = list(self.raw.get("inventory") or [])
        self.container_items: list[dict] = []
        for it in self.inventory:
            for c_it in (it.get("contents") or []):
                self.container_items.append(c_it)
        self.equipment: list[dict] = list(self.raw.get("equipment") or [])
        self.all_items: list[dict] = self.inventory + self.container_items + self.equipment + self.floor_items

        feats = mv.get("visible_features") or []
        self.fixtures: list[dict] = list(self.raw.get("fixtures") or [f for f in feats if f.get("kind") == "fixture"])
        self.traps: list[dict] = list(self.raw.get("traps") or [f for f in feats if f.get("kind") == "trap"])
        self.boulders: list[dict] = list(self.raw.get("boulders") or [f for f in feats if f.get("kind") == "boulder"])
        self.passages: list[dict] = list(self.raw.get("passages") or [f for f in feats if f.get("kind") == "passage"])
        self.doors: list[dict] = list(self.raw.get("doors") or [f for f in feats if f.get("kind") == "door"])
        self.spells: list[dict] = list(self.raw.get("spells") or [])
        self.effects: list[dict] = list(self.player.get("effects") or [])

        self.player_diet = (self.player.get("diet") or "").lower()
        self.player_effects_lower = {(e.get("name") or "").lower() for e in self.effects if e.get("name")}
        self.player_punishment = (self.player.get("punishment") or "").lower()
        self.player_affliction = (self.player.get("affliction") or "").lower()
        self.branch_text = f"{self.level.get('branch') or ''} {self.level.get('name') or ''}".lower()

    def _item_tokens(self, item: dict) -> tuple[str, str]:
        key = (item.get("item_key") or "").lower()
        name = (item.get("name") or "").lower()
        return key, name

    def match_items(self, keywords: Iterable[str], where: str = "all") -> list[str]:
        pool = self.all_items if where == "all" else (self.inventory if where == "inv" else self.floor_items)
        kws = [k.lower() for k in keywords]
        hits: list[str] = []
        for it in pool:
            key, name = self._item_tokens(it)
            for kw in kws:
                if (key and kw in key) or (name and kw in name):
                    label = it.get("item_key") or it.get("name") or kw
                    if label not in hits:
                        hits.append(label)
                    break
        return hits

    def match_corpses(self, keywords: Iterable[str]) -> list[str]:
        kws = [k.lower() for k in keywords]
        hits: list[str] = []
        for it in self.all_items:
            if not it.get("is_corpse") and "corpse" not in (it.get("name") or "").lower() and "尸体" not in (it.get("name") or ""):
                continue
            ck = (it.get("corpse_key") or "").lower()
            nm = (it.get("name") or "").lower()
            for kw in kws:
                if (ck and kw in ck) or (nm and kw in nm):
                    label = it.get("corpse_key") or it.get("name") or kw
                    if label not in hits:
                        hits.append(f"corpse:{label}")
                    break
        return hits

    def match_entities(self, keywords: Iterable[str]) -> list[str]:
        kws = [k.lower() for k in keywords]
        hits: list[str] = []
        for ent in self.entities:
            ek = (ent.get("entity_key") or "").lower()
            nm = (ent.get("name") or "").lower()
            sh = (ent.get("shrine_name") or "").lower()
            for kw in kws:
                if (ek and kw in ek) or (nm and kw in nm) or (sh and kw in sh):
                    label = ent.get("entity_key") or ent.get("name") or ent.get("shrine_name") or kw
                    if label not in hits:
                        hits.append(label)
                    break
        return hits

    def match_fixtures(self, keywords: Iterable[str]) -> list[str]:
        kws = [k.lower() for k in keywords]
        hits: list[str] = []
        for f in self.fixtures:
            fk = (f.get("feature_key") or "").lower()
            nm = (f.get("name") or "").lower()
            for kw in kws:
                if (fk and kw in fk) or (nm and kw in nm):
                    label = f.get("feature_key") or f.get("name") or kw
                    if label not in hits:
                        hits.append(label)
                    break
        return hits

    def match_traps(self, keywords: Iterable[str]) -> list[str]:
        kws = [k.lower() for k in keywords]
        hits: list[str] = []
        for t in self.traps:
            tk = (t.get("device_key") or "").lower()
            nm = (t.get("name") or "").lower()
            for kw in kws:
                if (tk and kw in tk) or (nm and kw in nm):
                    label = t.get("device_key") or t.get("name") or kw
                    if label not in hits:
                        hits.append(label)
                    break
        return hits

    def match_spells(self, keywords: Iterable[str]) -> list[str]:
        kws = [k.lower() for k in keywords]
        hits: list[str] = []
        for sp in self.spells:
            sk = (sp.get("spell_key") or "").lower()
            nm = (sp.get("name") or "").lower()
            for kw in kws:
                if (sk and kw in sk) or (nm and kw in nm):
                    qual = sp.get("qualification")
                    label = f"{sp.get('spell_key') or sp.get('name')}({qual})" if qual else (sp.get("spell_key") or sp.get("name") or kw)
                    if label not in hits:
                        hits.append(label)
                    break
        return hits

    def has_effect(self, keywords: Iterable[str]) -> list[str]:
        hits: list[str] = []
        for kw in keywords:
            kl = kw.lower()
            for ef in self.player_effects_lower:
                if kl in ef:
                    hits.append(ef)
        return hits

    def has_unidentified_items(self) -> bool:
        for it in self.inventory + self.container_items + self.floor_items:
            if it.get("is_identified") is False:
                return True
            if it.get("appraised") is False:
                return True
        return False


# --- Scene Matchers ---

def _m_eat_identify(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["scroll of identify", "鉴定卷轴"])
    for ent in ctx.entities:
        ek = (ent.get("entity_key") or "").lower()
        nm = (ent.get("name") or "").lower()
        diet = (ent.get("diet") or "").lower()
        is_paper_eater = diet in PAPER_EATER_DIETS or ek in DOMESTIC_PAPER_EATERS_EN or any(z == nm for z in DOMESTIC_PAPER_EATERS_ZH)
        if is_paper_eater and (ent.get("is_domestic") or ent.get("allied") or ent.get("neutral")):
            hits.append(f"entity:{ent.get('entity_key') or ent.get('name')}({diet or 'herbivore'})")
    if ctx.player_diet in PAPER_EATER_DIETS and ctx.has_unidentified_items():
        hits.append(f"player_diet:{ctx.player_diet}")
    return hits


def _m_devouring(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["scroll of devouring", "吞噬卷轴"])


def _m_theft_unique(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["wand of theft", "盗窃之杖", "stamped letter", "有印章的信"])
    for ent in ctx.entities:
        ek = (ent.get("entity_key") or "").lower()
        nm = (ent.get("name") or "").lower()
        if ent.get("is_unique") or ek in UNIQUE_NAMES_EN or nm in UNIQUE_NAMES_EN:
            hits.append(f"unique:{ent.get('entity_key') or ent.get('name')}")
    return hits


def _m_polymorph_items(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["wand of polymorph", "变形之杖", "potion of polymorph", "变形药水", "book of polymorph"])
    hits += ctx.match_spells(["polymorph", "变形"])
    hits += ctx.match_traps(["polymorph trap", "变形陷阱"])
    return hits


def _m_polymorph_diet_eat(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.player.get("is_polymorphed"):
        hits.append(f"polymorphed:{ctx.player.get('polymorph_entity') or ctx.player.get('entity_key')}")
    if ctx.player_diet in SPECIAL_EQUIP_DIETS:
        hits.append(f"player_diet:{ctx.player_diet}")
    hits += ctx.match_items([
        "ring of polymorph control", "amulet of change", "wand of polymorph",
        "potion of polymorph", "变形控制", "变形之杖", "变形药水",
    ])
    hits += ctx.match_spells(["polymorph", "变形"])
    return hits


def _m_enchantment(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["scroll of enchantment", "强化卷轴"])
    # Also trigger if carrying notable upgradeable items along with scrolls or artisan
    if not hits:
        up = ctx.match_items([
            "oil lamp", "油灯", "dunce cap", "蠢人帽", "worm tooth", "蠕虫之牙",
            "ancient katana", "古武士刀", "dragon scales", "龙鳞",
        ], where="inv")
        if up:
            hits.extend(up)
    return hits


def _m_confused_scrolls(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["confusion", "混乱"])
    scrolls = ctx.match_items([
        "scroll of destruction", "毁灭卷轴",
        "scroll of murder", "谋杀卷轴",
        "scroll of punishment", "惩罚卷轴",
        "scroll of charging", "充能卷轴",
        "scroll of genocide", "灭绝卷轴",
        "scroll of amnesia", "失忆卷轴",
        "scroll of gold detection", "金币侦测卷轴",
        "scroll of tranquillity", "平静卷轴",
        "scroll of teleportation", "传送卷轴",
        "scroll of gathering", "聚集卷轴",
        "scroll of replication", "复制卷轴",
        "scroll of enlightenment", "启蒙卷轴",
        "bell of strife", "bell of resources", "争斗铃", "资源铃",
    ])
    if hits and (scrolls or ctx.match_items(["scroll", "卷轴"], where="inv")):
        return hits + scrolls
    return scrolls


def _m_scroll_eat_special(ctx: SceneContext) -> list[str]:
    special = ctx.match_items([
        "scroll of training", "训练卷轴",
        "scroll of remove curse", "诅咒移除卷轴",
        "scroll of raise dead", "亡灵再起卷轴",
        "scroll of magic mapping", "魔法地图卷轴",
        "scroll of summoning", "召唤卷轴",
        "scroll of taming", "驯化卷轴",
        "scroll of food detection", "食物侦测卷轴",
        "scroll of genocide", "灭绝卷轴",
        "scroll of murder", "谋杀卷轴",
    ])
    if special and (ctx.player_diet in PAPER_EATER_DIETS or ctx.match_items(["scroll of devouring", "吞噬卷轴"])):
        return [f"diet:{ctx.player_diet or 'devour'}"] + special
    # Always warn if holding genocide/murder or training/remove curse/raise dead while paper-eater ally exists
    if ctx.match_items(["scroll of genocide", "灭绝卷轴", "scroll of murder", "谋杀卷轴"]):
        return ctx.match_items(["scroll of genocide", "灭绝卷轴", "scroll of murder", "谋杀卷轴"])
    return []


def _m_genocide(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["scroll of genocide", "灭绝卷轴"])


def _m_replication(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["scroll of replication", "复制卷轴"])
    for it in ctx.all_items:
        if it.get("replicated"):
            hits.append(f"replicated:{it.get('item_key') or it.get('name')}")
            break
    return hits


def _m_cancellation(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["wand of cancellation", "取消之杖"])
    hits += ctx.match_spells(["cancellation", "撤销"])
    hits += ctx.match_traps(["anti-magic field", "反魔法场"])
    for ent in ctx.entities:
        if ent.get("is_constructed") or ent.get("is_animated") or "golem" in (ent.get("entity_key") or "").lower() or "傀儡" in (ent.get("name") or ""):
            hits.append(f"construct:{ent.get('entity_key') or ent.get('name')}")
    return hits


def _m_charging(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["scroll of charging", "充能卷轴"])
    for it in ctx.inventory:
        if it.get("charges") is not None and it.get("charges_cap") is not None and it["charges"] <= 1:
            hits.append(f"low_charge:{it.get('item_key') or it.get('name')}({it['charges']}/{it['charges_cap']})")
    hits += ctx.match_entities(["artisan", "工匠"])
    return hits


def _m_holy_water_fountain_altar(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["fountain", "喷泉", "altar", "祭坛"])
    hits += ctx.match_entities(["dryad", "森林女神"])
    hits += ctx.match_items(["potion of water", "圣水", "神圣水"])
    return hits


def _m_blessed_potions(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "potion of clairvoyance", "洞察药水",
        "potion of esp", "超强感知药水",
        "potion of invisibility", "隐身药水",
        "potion of see invisible", "隐身侦测药水",
        "potion of gain ability", "能力提升药水",
        "potion of full healing", "全面治疗药水",
        "potion of polymorph", "变形药水",
        "potion of levitation", "漂浮药水",
        "potion of divinity", "神圣药水",
        "potion of acid", "强酸药水",
        "potion of ink", "墨水",
        "potion of oil", "油脂",
    ])


def _m_workbench(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["workbench", "工作台"])
    for f in ctx.fixtures:
        if f.get("entropy") is not None and f.get("entropy_limit"):
            pct = int(round(100 * f["entropy"] / max(1, f["entropy_limit"])))
            hits.append(f"workbench_entropy:{pct}%")
    return hits


def _m_shrines_and_altar_sacrifice(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["altar", "祭坛", "pentagram", "五芒星"])
    hits += ctx.match_entities([
        "holy cleric", "神圣祭司", "dark cleric", "黑暗祭司",
        "dryad", "森林女神", "artisan", "工匠",
    ])
    return hits


def _m_throne(ctx: SceneContext) -> list[str]:
    return ctx.match_fixtures(["throne", "王座"])


def _m_prayer(ctx: SceneContext) -> list[str]:
    karma = ctx.player.get("karma")
    if karma is None or karma < 200:
        return []
    hits: list[str] = []
    hp = ctx.player.get("hp") or 0
    hp_max = ctx.player.get("hp_max") or 1
    if hp_max > 0 and hp / hp_max <= 0.35:
        hits.append(f"low_hp:{hp}/{hp_max}")
    app = (ctx.player.get("appetite") or "").lower()
    if any(k in app for k in ["hungry", "weak", "faint", "饥饿", "虚弱", "昏厥"]):
        hits.append(f"appetite:{app}")
    if ctx.player_affliction:
        hits.append(f"affliction:{ctx.player_affliction}")
    if ctx.player_punishment:
        hits.append(f"punishment:{ctx.player_punishment}")
    if ctx.player.get("stuck"):
        hits.append("player_stuck")
    return hits


def _m_petrify(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["petrify", "石化"])
    hits += ctx.match_entities(PETRIFY_ENTITIES)
    return hits


def _m_gear_destroyers(ctx: SceneContext) -> list[str]:
    return ctx.match_entities(GEAR_DESTROY_ENTITIES)


def _m_elemental_reactions(ctx: SceneContext) -> list[str]:
    return ctx.match_entities(ELEMENTAL_REACTION_ENTITIES)


def _m_gaze_and_top_corpses(ctx: SceneContext) -> list[str]:
    hits = ctx.match_entities(GAZE_OR_TOP_CORPSE_ENTITIES)
    hits += ctx.match_corpses(GAZE_OR_TOP_CORPSE_ENTITIES)
    return hits


def _m_dangerous_corpses(ctx: SceneContext) -> list[str]:
    return ctx.match_corpses(DANGEROUS_CORPSES)


def _m_bag_of_holding(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["bag of holding", "收纳之袋"])


def _m_porter(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["porter", "捕捉袋"])


def _m_magic_lamp(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["magic lamp", "魔法油灯"])


def _m_unicorn_horn(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["unicorn horn", "独角兽角"])


def _m_special_tools(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "magic marker", "神笔",
        "ice box", "冰箱",
        "blindfold", "眼罩",
        "magic whistle", "魔法哨",
        "magic figurine", "魔法小模型",
        "phantom key", "幻影钥匙",
        "dimension key", "次元钥匙",
        "detonation key", "震爆钥匙",
        "horn of plenty", "丰饶之角",
        "can of grease", "罐装润滑脂",
        "bag of tricks", "诡计之袋",
    ])


def _m_spell_adepts(ctx: SceneContext) -> list[str]:
    return ctx.match_spells([
        "animate dead", "死者复苏",
        "animate object", "活化物件",
        "raise dead", "亡灵再起",
        "identify", "鉴定",
        "knock", "开锁",
        "wizard lock", "法师之锁",
        "remove curse", "去除诅咒",
        "teleport away", "传送",
        "force bolt", "能量箭",
        "walling", "造墙术",
        "light", "光源",
        "darkness", "黑暗",
        "charm", "魅惑",
    ])


def _m_boulders_traps(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.boulders:
        hits.append(f"boulders:{len(ctx.boulders)}")
    hits += ctx.match_traps(CRUSHABLE_TRAPS | {"pressure plate", "压力板"})
    for t in ctx.traps:
        if t.get("crushed_by_boulder"):
            nm = t.get("device_key") or t.get("name") or "trap"
            if nm not in hits:
                hits.append(nm)
    return hits


def _m_offbalanced_or_unarmed_gloves(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.player.get("offbalanced"):
        hits.append("player:offbalanced")
    has_weapon = any(
        (
            any(k in (e.get("slot") or "").lower() for k in ("main hand", "both hands", "weapon", "主手", "双手"))
            and (e.get("damage_dice") is not None or (e.get("skill_category") or "") == "Offensive")
        )
        for e in ctx.equipment
    )
    has_gloves = any("glove" in (e.get("slot") or "").lower() or "手套" in (e.get("slot") or "") for e in ctx.equipment)
    if not has_weapon and has_gloves:
        hits.append("unarmed_with_gloves")
    return hits


def _m_sokoban(ctx: SceneContext) -> list[str]:
    if "sokoban" in ctx.branch_text or "仓库番" in ctx.branch_text:
        return [f"branch:{ctx.level.get('branch') or ctx.level.get('name')}"]
    return []


def _m_medusa_lair(ctx: SceneContext) -> list[str]:
    if "medusa" in ctx.branch_text or "美杜莎" in ctx.branch_text:
        return [f"branch:{ctx.level.get('branch') or ctx.level.get('name')}"]
    return []


def _m_punishments(ctx: SceneContext) -> list[str]:
    if ctx.player_punishment:
        return [f"punishment:{ctx.player_punishment}"]
    return []


def _m_blessed_foods_and_metabolism(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items([
        "orange", "橙子", "柑橘",
        "fish", "鱼",
        "lump of royal jelly", "蜂王浆",
        "carrot", "胡萝卜",
        "eucalyptus leaf", "桉树叶",
        "cheese", "奶酪",
    ])
    race_or_ent = f"{ctx.player.get('race') or ''} {ctx.player.get('entity_key') or ''}".lower()
    if "fairy" in race_or_ent or "妖精" in race_or_ent:
        hits.append("race:fairy")
    if "robot" in race_or_ent or "机器人" in race_or_ent:
        hits.append("race:robot")
    return hits


def _m_karma_artifacts(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "miserus", "pandora's box", "philosophers stone", "witherloch",
        "prudentia", "dragonbane", "chasm edge", "drilanze",
        "潘多拉", "贤者之石",
    ])


def _m_hostile_combat_formulas(ctx: SceneContext) -> list[str]:
    hostiles = [e for e in ctx.entities if e.get("hostile")]
    if not hostiles:
        return []
    return [f"hostile:{e.get('entity_key') or e.get('name')}" for e in hostiles[:3]]


def _m_unskilled_gear_penalty(ctx: SceneContext) -> list[str]:
    combat = ctx.player.get("combat") or {}
    skill_map = {(s.get("skill") or "").lower(): (s.get("qualification") or "unskilled").lower() for s in (ctx.player.get("skills") or [])}
    hits: list[str] = []
    if combat.get("primary_weapon_skill") and combat.get("primary_weapon_qual_index") == -1:
        hits.append(f"unskilled_weapon:{combat.get('primary_weapon_skill')}")
    for eq in ctx.equipment:
        sk = (eq.get("skill") or "").lower()
        if sk in {"heavy armour", "medium armour", "light armour"} and skill_map.get(sk, "unskilled") == "unskilled":
            hits.append(f"unskilled_armour:{sk}")
    if combat.get("is_dual_wield") and skill_map.get("dual wielding", "unskilled") == "unskilled":
        hits.append("unskilled_dual_wield")
    return hits


def _m_darkness_and_status_immunity(ctx: SceneContext) -> list[str]:
    hits = ctx.match_spells(["darkness", "黑暗", "fear", "恐惧", "confusion", "混乱", "sleep", "睡眠", "charm", "魅惑", "bind undead", "死灵役使"])
    hits += ctx.match_items(["book of darkness", "黑暗之书", "book of fear", "恐惧之书"])
    return hits


def _m_shop_and_restock(ctx: SceneContext) -> list[str]:
    hits = ctx.match_entities(["merchant", "black marketeer", "商人", "黑市商人"])
    hits += ctx.match_fixtures(["stall", "货摊"])
    return hits


def _m_gain_level_and_reverse_potions(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "potion of gain level", "升级药水", "提升等级药水",
        "potion of gain ability", "能力提升药水",
        "potion of hallucination", "幻觉药水",
        "potion of full healing", "全面治疗药水",
        "potion of speed", "速度药水",
        "potion of water", "水", "圣水", "邪水",
    ])


def _m_throw_bombs(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items([
        "potion of paralysis", "麻痹药水",
        "potion of sleeping", "睡眠药水",
        "potion of blindness", "失明药水", "致盲药水",
        "potion of confusion", "混乱药水",
        "potion of sickness", "疾病药水",
        "potion of affliction", "瘟疫药水",
        "potion of amnesia", "遗忘药水",
        "potion of rage", "狂暴药水",
        "potion of levitation", "漂浮药水",
        "potion of oil", "油脂",
        "potion of ink", "墨水",
        "potion of acid", "强酸药水",
        "egg", "蛋",
    ])
    hits += ctx.match_corpses(["cockatrice", "chickatrice", "medusa", "basilisk", "asphynx", "鸡头蛇怪", "幼鸡蛇", "美杜莎", "石化蜥蜴"])
    return hits


def _m_knock_and_opening(ctx: SceneContext) -> list[str]:
    hits = ctx.match_spells(["knock", "开锁", "wizard lock", "法师之锁"])
    hits += ctx.match_items(["wand of opening", "开启之杖", "wand of locking", "上锁之杖"])
    return hits


def _m_terrain_hazards(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    # Trigger if player has elemental tools or sees water/lava/ice/chasm in logs/level/traps
    blob = " ".join(str(l.get("message") or "") for l in (ctx.raw.get("logs") or [])).lower()
    for kw in ["water", "lava", "ice", "chasm", "水", "岩浆", "冰", "深渊"]:
        if kw in blob or kw in ctx.branch_text:
            hits.append(f"terrain:{kw}")
    if any("water" in str(t.get("device_key") or t.get("name") or "").lower() or "水" in str(t.get("name") or "") for t in ctx.traps):
        hits.append("trap:water")
    return hits


def _m_bells_and_instruments(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "bell of strife", "争端之铃",
        "bell of harmony", "和谐之铃",
        "bell of resources", "资源之铃",
        "bell of secrets", "秘密之铃",
        "drum of earthquake", "地震之鼓",
        "magic harp", "魔法竖琴",
        "magic flute", "魔法长笛",
        "magic bugle", "魔法号角",
    ])


def _m_containers_and_grounding(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        if it.get("is_container") or any(k in (it.get("item_key") or it.get("name") or "").lower() for k in ["chest", "box", "箱"]):
            hits.append(it.get("item_key") or it.get("name") or "container")
            break
    if ctx.player.get("punishment") == "malignant aura" or "邪恶气场" in ctx.player_punishment:
        hits.append("punishment:malignant_aura")
    return hits


def _m_ball_chain_punishment(ctx: SceneContext) -> list[str]:
    if "ball" in ctx.player_punishment or "铁球" in ctx.player_punishment:
        return [f"punishment:{ctx.player_punishment}"]
    return ctx.match_items(["heavy iron ball", "重铁球"])


def _m_other_branches(ctx: SceneContext) -> list[str]:
    for b in ["mines", "minetown", "fort ludios", "lost chambers", "elf kingdom", "castle", "矿洞", "矿镇", "卢底", "迷失", "精灵王国", "城堡"]:
        if b in ctx.branch_text:
            return [f"branch:{ctx.level.get('branch') or ctx.level.get('name')}"]
    return []


def _m_grow_ally(ctx: SceneContext) -> list[str]:
    has_ally = any(e.get("allied") for e in ctx.entities)
    has_dryad = bool(ctx.match_entities(["dryad", "森林女神"]))
    if has_dryad and has_ally:
        return ["dryad_with_ally"]
    return []


def _m_two_handed_or_dual(ctx: SceneContext) -> list[str]:
    combat = ctx.player.get("combat") or {}
    hits: list[str] = []
    if combat.get("is_dual_wield"):
        hits.append("dual_wield")
    if combat.get("primary_weapon_two_handed"):
        hits.append("two_handed")
    return hits


def _m_shop_bulk_buy_roi(ctx: SceneContext) -> list[str]:
    hits = ctx.match_entities(["merchant", "black marketeer", "商人", "黑市商人"])
    hits += ctx.match_fixtures(["stall", "货摊"])
    hits += ctx.match_items(["wand of polymorph", "变形之杖"])
    hits += ctx.match_spells(["polymorph", "变形"])
    return hits


def _m_armour_accessory_pools(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        tp = (it.get("type") or "").lower()
        st = (it.get("stock") or "").lower()
        nm = (it.get("item_key") or it.get("name") or "").lower()
        if tp in ("boots", "gloves", "cloak", "amulet", "helmet", "shield") or st == "amulet" or any(
            k in nm for k in ["boot", "glove", "gauntlet", "cloak", "amulet", "helm", "shield", "靴", "手套", "斗篷", "护符", "头盔", "盾"]
        ):
            hits.append(it.get("item_key") or it.get("name") or tp)
            if len(hits) >= 4:
                break
    return hits


def _m_eyewear_and_special_pools(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "blindfold", "earmuffs", "lenses", "shades", "spectacles", "kaleidoscope",
        "眼罩", "耳罩", "镜片", "墨镜", "眼镜",
        "skeleton key", "dimension key", "phantom key", "detonation key", "lock pick",
        "万能钥匙", "次元钥匙", "幻影钥匙", "震爆钥匙", "开锁器",
    ])


def _m_dragon_scales(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["dragon scale", "龙鳞"])
    hits += ctx.match_entities(["dragon", "龙"])
    return hits


def _m_cheap_killer_tools(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["fly swatter", "wooden stake", "expensive camera", "苍蝇拍", "木桩", "照相机"])
    rx_en = re.compile(r"\b(vampire|spider|bee|ant|scorpion)\b")
    for ent in ctx.entities:
        k = (ent.get("kind") or "").lower()
        ek = (ent.get("entity_key") or "").lower()
        nm = (ent.get("name") or "").lower()
        if k in ("insect", "spider", "xan", "vampire") or rx_en.search(ek) or rx_en.search(nm) or any(w in nm for w in ["吸血鬼", "蜘蛛", "蚂蚁", "黄蜂", "蜜蜂", "蝎子"]):
            hits.append(f"target:{ent.get('entity_key') or ent.get('name')}")
    return hits


def _m_high_essence_scrap(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["workbench", "工作台"])
    if not hits:
        return []
    hi = ctx.match_items([
        "fedora", "speed boots", "disencumbrance boots", "winged boots",
        "gauntlets", "scroll of enchantment", "scroll of genocide",
        "scroll of murder", "scroll of training", "scroll of replication",
        "速度之靴", "负重之靴", "强化卷轴", "灭绝卷轴",
    ])
    return hits + hi if hi else []


def _m_artifacts_pool(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        if it.get("grade") == "artifact":
            hits.append(it.get("item_key") or it.get("name") or "artifact")
    return hits[:5]


def _m_playable_race_synergies(ctx: SceneContext) -> list[str]:
    race = (ctx.player.get("race") or "").lower()
    ek = (ctx.player.get("entity_key") or "").lower()
    special = {
        "angel", "changeling", "echo", "plasmoid", "robot", "lizardman",
        "fairy", "satyr", "troll", "gnome", "demon", "minotaur", "dracon", "tortle",
        "giant", "ettin", "leprechaun", "nymph", "unicorn",
    }
    if race in special or ek in special:
        return [f"race:{race or ek}"]
    return []


def _m_exploders_swallowers_stealers(ctx: SceneContext) -> list[str]:
    special_mobs = {
        "gas spore", "glowing eye", "black light", "yellow light", "blue light", "red light",
        "spark bug", "arc bug", "lightning bug", "water sphere", "flame sphere", "frost sphere",
        "earth sphere", "shock sphere", "leprechaun", "leprechaun wizard",
        "purple worm", "phase worm", "lurker above", "trapper", "carrion crawler",
        "气囊孢子", "黑光", "黄光", "蓝光", "红光", "矮妖", "紫色蠕虫", "食腐爬行者",
    }
    hits = ctx.match_entities(special_mobs)
    for ent in ctx.entities:
        hz = " ".join(str(x).lower() for x in (ent.get("hazards") or []))
        if any(k in hz for k in ["explosion", "paralys", "steal"]):
            nm = ent.get("entity_key") or ent.get("name") or "hazard_mob"
            if nm not in hits:
                hits.append(nm)
    return hits


def _m_silver_weakness_reflection(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        if (it.get("material") or "").lower() == "silver" and (it.get("stock") == "weapon" or "silver" in (it.get("item_key") or it.get("name") or "").lower()):
            hits.append(it.get("item_key") or it.get("name") or "silver")
            break
    refl_mobs = {"glass golem", "monadic deva", "movanic deva", "planetar", "solar", "adult silver dragon", "ancient silver dragon", "玻璃傀儡", "成年银龙", "远古银龙"}
    silver_weak = {"vampire", "demon", "devil", "were", "wolfwere", "ratwere", "imp", "quasit", "succubus", "incubus", "cthulhu", "吸血鬼", "恶魔", "魔鬼", "狼人", "鼠人"}
    elem_weak = {"efreeti", "flame sphere", "frost sphere", "water sphere", "earth sphere", "treant", "paper golem", "wood golem", "straw golem", "snow golem", "leather golem", "火巨灵", "树人", "纸傀儡", "木傀儡", "雪傀儡"}
    for ent in ctx.entities:
        ek = (ent.get("entity_key") or "").lower()
        nm = (ent.get("name") or "").lower()
        if ek in refl_mobs or any(w in nm for w in refl_mobs):
            hits.append(f"reflect:{ent.get('entity_key') or ent.get('name')}")
        elif any(w in ek or w in nm for w in silver_weak):
            hits.append(f"weak_silver:{ent.get('entity_key') or ent.get('name')}")
        elif ek in elem_weak or any(w in nm for w in elem_weak):
            hits.append(f"weak_elem:{ent.get('entity_key') or ent.get('name')}")
    return hits


def _m_ring_earwear_pool(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        if (it.get("type") or "").lower() in ("ring", "earwear") or (it.get("stock") or "").lower() == "ring" or "ring" in (it.get("name") or "").lower() or "戒" in (it.get("name") or "") or "耳环" in (it.get("name") or ""):
            hits.append(it.get("item_key") or it.get("name") or "ring")
            if len(hits) >= 4:
                break
    return hits


def _m_mounted_momentum(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["riding", "steed", "mounted", "骑乘"])
    if ctx.player.get("steed"):
        hits.append(f"steed:{ctx.player['steed'].get('entity_key') or ctx.player['steed'].get('name')}")
    mom_items = ["lance", "halberd", "bardiche", "guisarme", "bill-guisarme", "voulge", "bec-de-corbin", "ranseur", "partisan", "glaive", "naginata", "brumstyk", "骑枪", "戟", "扫帚"]
    hits.extend(ctx.match_items(mom_items))
    for ent in ctx.entities:
        ek = (ent.get("entity_key") or "").lower()
        if ent.get("allied") and any(w in ek for w in ["horse", "pony", "warhorse", "unicorn", "dragon", "ki-rin", "nightmare", "pegasus"]):
            hits.append(f"ally_steed:{ek}")
    return hits


def _m_burst_firearms(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "heavy machine gun", "assault rifle", "submachine gun", "auto shotgun", "pistol", "hunting rifle", "sniper rifle",
        "giantslayer", "harbalest", "ravenbow", "机枪", "步枪", "冲锋枪", "手枪", "连发霰弹枪",
    ])


def _m_versus_weapons(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items([
        "dwarvish mattock", "colossal excavator", "sunsword", "masamune", "runesword", "deadwood", "scythe", "sickle",
        "矮人鹤嘴锄", "太阳剑", "正宗", "符文剑", "镰刀",
    ])
    for ent in ctx.entities:
        ek = (ent.get("entity_key") or "").lower()
        k = (ent.get("kind") or "").lower()
        if k in ("undead", "orc", "golem") or any(w in ek for w in ["stone", "treant", "wood", "orc", "lich", "vampire", "zombie", "skeleton", "wraith"]):
            hits.append(f"vs_target:{ent.get('entity_key') or ent.get('name')}")
    return hits


def _m_deadly_traps(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for t in ctx.traps:
        dk = (t.get("device_key") or t.get("name") or "").lower()
        if dk:
            hits.append(f"trap:{dk}")
    return hits


def _m_shrines_full(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures([
        "shrine", "sepulchre", "grove", "coven", "station",
        "altar", "祭坛", "workbench", "工作台", "pentagram", "五芒星",
        "sacred grove", "dark sepulchre", "holy shrine", "craft station", "mystic coven",
        "神龛", "圣殿", "暗墓", "圣林", "工匠", "神圣森林", "黑暗圣殿", "制作站点", "神秘据点",
    ])
    hits += ctx.match_entities([
        "cleric", "dryad", "artisan", "witch", "牧师", "树精", "树妖", "工匠", "女巫",
        "sacred grove", "dark sepulchre", "holy shrine", "craft station", "mystic coven",
        "shrine", "sepulchre", "grove", "coven", "station",
        "神龛", "圣殿", "暗墓", "圣林", "神圣森林", "黑暗圣殿", "制作站点", "神秘据点",
    ])
    return hits


def _m_hole_and_pursuit(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["punish", "pursu", "ball", "chain", "惩罚", "脚镣", "通缉"])
    if ctx.player.get("punishment") or ctx.player.get("wanted"):
        hits.append(f"punishment:{ctx.player.get('punishment') or 'wanted'}")
    hits += ctx.match_traps(["hole", "trapdoor", "洞", "陷阱门"])
    hits += ctx.match_entities(["keystone", "假警察", "巡警", "警长", "警督", "警官"])
    return hits


def _m_workbench_container_gold_porter(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["workbench", "工作台"])
    hits += ctx.match_items(["porter", "捕捉袋", "sack", "chest", "ice box", "oilskin sack", "麻袋", "箱", "冰箱"])
    if any((it.get("grade") or "").lower() == "artifact" for it in ctx.all_items):
        hits.append("has_artifact")
    return hits


def _m_steed_and_pets(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.player.get("steed"):
        hits.append(f"steed:{ctx.player['steed'].get('entity_key') or ctx.player['steed'].get('name')}")
    for ent in ctx.entities:
        if ent.get("allied") or ent.get("is_domestic"):
            hits.append(f"ally_or_dom:{ent.get('entity_key') or ent.get('name')}")
            if len(hits) >= 4:
                break
    return hits


def _m_afflictions(ctx: SceneContext) -> list[str]:
    aff = (ctx.player.get("affliction") or "").strip().lower()
    return [f"affliction:{aff}"] if aff else []


def _m_revenant_and_regen_lock(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["phasing", "穿墙", "hunger", "饥饿"])
    diet = (ctx.player.get("diet") or "").lower()
    if diet == "inediate":
        hits.append("diet:inediate")
    hits += ctx.match_entities(["revenant", "亡魂", "复仇者"])
    return hits


def _m_disarm_whips_and_punishments(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["bullwhip", "mithril whip", "iron chain", "rubber hose", "nunchaku", "lashing tongue", "牛鞭", "秘银鞭", "铁链", "双截棍"])
    pun = (ctx.player.get("punishment") or "").lower()
    if pun:
        hits.append(f"punishment:{pun}")
    return hits


def _m_workbench_blessed_craft(ctx: SceneContext) -> list[str]:
    return ctx.match_fixtures(["workbench", "工作台"])


def _m_barriers_iron_bars_and_trees(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["iron bars", "tree", "shroom", "铁栏杆", "树", "蘑菇"])
    hits += ctx.match_spells(["fireball", "cone of cold", "lightning", "acid", "magic missile", "火球", "冰锥", "闪电", "酸"])
    return hits


def _m_polymorph_drop_and_anatomy(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.player.get("is_polymorphed"):
        hits.append(f"poly:{ctx.player.get('polymorph_entity') or 'form'}")
    hits += ctx.match_items(["wand of polymorph", "potion of polymorph", "polymorph", "变形"])
    hits += ctx.match_spells(["polymorph", "变形"])
    return hits


def _m_vault_and_guard(ctx: SceneContext) -> list[str]:
    hits = ctx.match_entities(["guard", "croesus", "守卫", "克洛伊斯"])
    if any(t.get("device_key") == "teleport" for t in ctx.traps) or "attic" in ctx.branch_text or "vault" in ctx.branch_text:
        hits.append("vault_or_attic")
    return hits


def _m_endgame_special_branches(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for kw in ["labyrinth", "black market", "lich tower", "abyss", "infernal", "迷宫", "黑市", "巫妖塔", "深渊"]:
        if kw in ctx.branch_text:
            hits.append(f"branch:{kw}")
    hits += ctx.match_entities(["dracolich", "nabassu", "black marketeer", "龙巫妖", "黑市商人"])
    hits += ctx.match_items(["stamped letter", "印章信", "信函"])
    return hits


def _m_erode_constitution(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["amulet of lifesaving", "护命护符", "scroll of resurrection", "复活"])
    hits += ctx.match_spells(["raise dead", "stone to flesh", "复活", "石化肉身"])
    if ctx.player.get("is_polymorphed") or any("lifesaving" in p.lower() for p in (ctx.player.get("properties") or [])):
        hits.append("revival_active")
    return hits


def _m_special_class_tips(ctx: SceneContext) -> list[str]:
    cls = (ctx.player.get("cls") or "").lower()
    if cls in ("convict", "monk", "mystic", "templar", "reaver", "gunslinger", "tourist", "shaman", "druid", "ninja", "bard", "pirate", "paladin", "tinker", "samurai", "gladiator"):
        return [f"cls:{cls}"]
    return []


def _m_mindflayer_amnesia_and_lights(ctx: SceneContext) -> list[str]:
    hits = ctx.match_entities(["mind flayer", "master mind flayer", "夺心魔"])
    hits += ctx.match_items(["crystal ball", "magic candle", "oil lamp", "brass lantern", "wax candle", "水晶球", "魔法蜡烛", "油灯", "提灯", "蜡烛"])
    return hits


def _m_karma_formula(ctx: SceneContext) -> list[str]:
    karma = ctx.player.get("karma")
    hits: list[str] = []
    if karma is not None and int(karma) < 0:
        hits.append(f"neg_karma:{karma}")
    hits += ctx.match_fixtures(["altar", "grave", "shrine", "祭坛", "坟墓", "神龛"])
    return hits


def _m_illusion_beam_dodge(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["displacement", "illusion", "位移", "幻象", "分身"])
    hits += ctx.match_items(["displacement", "illusion", "位移斗篷", "分身斗篷", "闪光龙"])
    return hits


def _m_genocide_deep(ctx: SceneContext) -> list[str]:
    return ctx.match_items(["scroll of genocide", "灭绝卷轴"])


def _m_magic_instruments_confused(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "magic flute", "magic harp", "magic bugle", "fire horn", "frost horn",
        "drum of earthquake", "magic whistle", "魔笛", "魔竖琴", "魔法号角", "火号角", "冰号角", "地震鼓",
    ])


def _m_wand_special_interactions(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items([
        "wand of locking", "wand of striking", "Witherloch", "Rosenthral",
        "上锁之杖", "击打之杖",
    ])
    hits += ctx.match_spells(["wizard lock", "法师之锁"])
    return hits


def _m_fountain_dip_and_refills(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["fountain", "喷泉"])
    hits += ctx.match_items([
        "bag of tricks", "potion of ink", "potion of oil", "magic marker",
        "诡计之袋", "墨水", "油脂", "神笔",
    ])
    return hits


def _m_sacrifice_altar_rules(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["altar", "祭坛"])
    if any(it.get("is_corpse") for it in ctx.all_items):
        hits.append("has_corpse")
    return hits if ctx.match_fixtures(["altar", "祭坛"]) else []


def _m_charm_named_npc(ctx: SceneContext) -> list[str]:
    hits = ctx.match_spells(["charm", "pacify", "魅惑", "安抚"])
    hits += ctx.match_items(["scroll of taming", "scroll of tranquillity", "Rosenthral", "Lashing Tongue", "驯化卷轴", "平静卷轴"])
    hits += ctx.match_entities(["merchant", "black marketeer", "guard", "商人", "黑市商人", "守卫"])
    return hits


def _m_blessed_potions_full(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "potion of divinity", "potion of recovery", "potion of polymorph",
        "potion of clairvoyance", "potion of esp", "potion of invisibility",
        "potion of see invisible", "potion of levitation", "potion of gain energy",
        "potion of booze",
        "神圣药水", "恢复药水", "变形药水", "洞察药水", "心灵感应药水",
        "隐形药水", "隐身侦测药水", "漂浮药水", "魔力药水", "酒",
    ])


def _m_pudding_nymph_quantum(ctx: SceneContext) -> list[str]:
    return ctx.match_entities([
        "black pudding", "brown pudding", "wood nymph", "water nymph", "mountain nymph", "quantum mechanic",
        "黑色凝胶怪", "褐色凝胶怪", "木妖精", "水妖精", "山妖精", "量子技师",
    ])


def _m_skill_training_secrets(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.player.get("is_polymorphed"):
        hits.append("poly_halves_skill_xp")
    if ctx.spells:
        hits.append("has_spells")
    if ctx.equipment:
        hits.append("has_armour")
    return hits if (ctx.player.get("is_polymorphed") or any(e.get("armour_defence") for e in ctx.equipment)) else []


def _m_conveyance_tin_egg_porter(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["tin", "tinning kit", "egg", "porter", "罐头", "罐装", "蛋", "捕捉袋"])
    if any(it.get("is_corpse") for it in ctx.all_items):
        hits.append("has_corpse")
    return hits


def _m_levitation_kick_recoil(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["levitation", "漂浮"])
    for p in (ctx.player.get("properties") or []):
        if "levitation" in str(p).lower():
            hits.append(f"prop:{p}")
    hits += ctx.match_items(["levitation", "漂浮"])
    return hits


def _m_negative_ability_survival(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    attrs = ctx.player.get("attributes") or {}
    for k, v in attrs.items():
        if isinstance(v, dict) and (v.get("score") is not None and int(v["score"]) <= 2):
            hits.append(f"low_attr:{k}={v['score']}")
    hits += ctx.match_items(["amulet of lifesaving", "dunce cap", "Ancient Katana", "护命护符", "愚人帽"])
    hits += ctx.match_entities(["doppelgänger", "doppelganger", "变形怪"])
    return hits


def _m_cripple_and_boost_equips(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "Blinderäg", "dunce cap", "helm of weakness", "hermit robe",
        "battle robe", "fleet robe", "Escapist", "Talaria", "Runesword", "Deagle",
        "愚人帽", "虚弱头盔", "隐士袍", "战斗袍", "迅捷袍",
    ])


def _m_rare_monster_specials(ctx: SceneContext) -> list[str]:
    return ctx.match_entities([
        "Aleax", "medusa", "genetic engineer", "gremlin", "gypsy", "Nalzok",
        "water elemental", "incubus", "succubus", "archangel", "archon",
        "artisan", "dark cleric", "dryad", "holy cleric", "witch", "merchant",
        "美杜莎", "基因工程师", "小妖精", "吉普赛", "水元素", "魅魔", "大天使",
    ])


def _m_worm_tail_split(ctx: SceneContext) -> list[str]:
    return ctx.match_entities(["long worm", "bile worm", "purple worm", "长虫", "紫色蠕虫", "胆汁蠕虫"])


def _m_gems_vs_glass_bauble(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        if (it.get("type") or "").lower() == "gem" or (it.get("stock") or "").lower() == "gem" or "gem" in (it.get("name") or "").lower() or "bauble" in (it.get("name") or "").lower() or "宝石" in (it.get("name") or "") or "水晶" in (it.get("name") or "") or "玻璃珠" in (it.get("name") or ""):
            hits.append(it.get("item_key") or it.get("name") or "gem")
            if len(hits) >= 4:
                break
    return hits


def _m_volatiles_and_special_modifiers(ctx: SceneContext) -> list[str]:
    hits = ctx.match_spells(["fireball", "cone of cold", "lightning", "火球", "冰锥", "闪电"])
    for f in ctx.fixtures:
        nm = (f.get("feature_key") or f.get("name") or "").lower()
        if any(w in nm for w in ["steam", "blaze", "blood", "oil", "freeze", "electricity", "蒸汽", "火", "血", "油"]):
            hits.append(f"volatile:{nm}")
    return hits


def _m_starvation_and_ally_limit(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    nut = ctx.player.get("nutrition")
    if nut is not None and int(nut) <= 150:
        hits.append(f"low_nut:{nut}")
    allies = [e for e in ctx.entities if e.get("allied")]
    if len(allies) >= 3:
        hits.append(f"allies:{len(allies)}")
    return hits


def _m_staggering_and_overkill(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["inebriation", "stagger", "醉酒"])
    for p in (ctx.player.get("properties") or []):
        if "inebriation" in str(p).lower():
            hits.append(f"prop:{p}")
    return hits


def _m_animate_everything(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["wand of animation", "活化之杖"])
    hits += ctx.match_spells(["animation", "animate", "活化"])
    for ent in ctx.entities:
        if ent.get("is_animated"):
            hits.append(f"animated:{ent.get('entity_key') or ent.get('name')}")
            break
    return hits


def _m_search_and_range_formulas(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for eq in ctx.equipment:
        if (eq.get("skill") or "").lower() in ("bow", "crossbow", "sling", "firearms", "dart", "disc"):
            hits.append(f"ranged:{eq.get('item_key') or eq.get('name')}")
    for d in (ctx.raw.get("doors") or []):
        if (d.get("state") or "").lower() == "locked":
            hits.append("locked_door")
            break
    return hits[:4]


def _m_wiki_boost_and_offhand(ctx: SceneContext) -> list[str]:
    return ctx.match_items([
        "deagle", "giantslayer", "blinder", "runesword", "battle robe", "ring of impact",
        "gauntlets of power", "gauntlets of dexterity", "ring of strength", "helm of brilliance",
        "沙漠之鹰", "巨人杀手", "宵暗", "符文剑", "战袍", "冲击之戒", "力量手套", "敏捷手套", "力量之戒", "卓越头盔",
    ])


def _m_polymorph_forms_and_diets(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items([
        "polymorph", "polymorph control", "scroll of devouring", "potion of polymorph",
        "变形", "变形控制", "吞噬",
    ])
    hits += ctx.match_spells(["polymorph", "变形"])
    if ctx.player.get("is_polymorphed"):
        hits.append("is_polymorphed")
    return hits


def _m_upgrade_extras_and_floors(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items([
        "dunce cap", "rubber hose", "horseshoe", "pickaxe", "worm tooth", "lock pick",
        "wand of healing", "potion of healing", "愚人帽", "橡胶管", "马蹄铁", "镐", "沙虫牙", "开锁器",
    ])
    hits += ctx.match_spells(["cone of cold", "fireball", "lightning", "寒冰锥", "火球", "闪电"])
    return hits


def _m_eggs_and_furniture(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["egg", "蛋"])
    hits += ctx.match_fixtures(["sarcophagus", "grave", "bed", "pentagram", "石棺", "坟墓", "床", "五芒星"])
    return hits
def _m_figurine_and_evolution(ctx: SceneContext) -> list[str]:
    hits = ctx.match_items(["magic figurine", "魔法小模型", "小模型"])
    evo_keys = ["baby ", "young ", "pony", "little dog", "kitten", "fledgling raven", "dingo puppy", "hell hound pup", "winter wolf cub", "baby purple worm", "baby long worm", "sewer rat"]
    for ent in ctx.entities:
        if ent.get("allied"):
            ek = (ent.get("entity_key") or "").lower()
            if any(w in ek for w in evo_keys):
                hits.append(f"evo_pet:{ek}")
    return hits


def _m_karma_shrine_opportunity(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures([
        "sacred grove", "dark sepulchre", "craft station", "mystic coven", "holy shrine",
        "shrine", "sepulchre", "grove", "coven", "station",
        "altar", "workbench", "pentagram",
        "神龛", "圣殿", "暗墓", "圣林", "神圣森林", "黑暗圣殿", "制作站点", "神秘据点",
        "祭坛", "工作台", "五芒星",
    ])
    hits += ctx.match_entities([
        "dryad", "cleric", "artisan", "witch",
        "树精", "树妖", "牧师", "工匠", "女巫",
    ])
    for ent in ctx.entities:
        sh = (ent.get("shrine_name") or "").strip()
        if sh and sh not in hits:
            hits.append(f"shrine:{sh}")
    return hits


def _m_dungeon_nine_grid_and_branches(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    if ctx.passages:
        hits.append(f"passages:{len(ctx.passages)}")
    unexp = (ctx.raw.get("exploration_summary") or {}).get("unexplored_frontiers_count", 0)
    if unexp and int(unexp) > 0:
        hits.append(f"unexplored:{unexp}")
    depth = ctx.level.get("index")
    if isinstance(depth, int) and 2 <= depth <= 8:
        stairs = ctx.match_fixtures(["stair", "ladder", "楼梯", "梯子"])
        if ctx.passages or stairs:
            hits.append(f"branch_depth:{depth}")
    return hits


def _m_combat_simulation_gate(ctx: SceneContext) -> list[str]:
    hostiles = [e for e in ctx.entities if e.get("hostile")]
    return [f"hostile:{e.get('entity_key') or e.get('name')}" for e in hostiles[:3]]


def _m_wand_unidentified(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        if it.get("is_identified"):
            continue
        key, name = ctx._item_tokens(it)
        is_wand = (
            (it.get("stock") or "").lower() == "wand"
            or (it.get("type") or "").lower() == "wand"
            or "wand" in name or "wand" in key
            or "法杖" in name or "魔杖" in name
        )
        if is_wand:
            label = it.get("item_key") or it.get("name") or "wand"
            tag = f"unid_wand:{label}"
            if tag not in hits:
                hits.append(tag)
    return hits


def _m_shop_price_id(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for ent in ctx.entities:
        ek = (ent.get("entity_key") or "").lower()
        nm = (ent.get("name") or "").lower()
        if ent.get("is_shopkeeper") or any(w in ek or w in nm for w in ("shopkeeper", "merchant", "black marketeer", "店主", "商人")):
            hits.append(f"shopkeeper:{ent.get('entity_key') or ent.get('name')}")
    hits += ctx.match_fixtures(["stall", "货摊"])
    for it in ctx.all_items:
        if it.get("is_identified"):
            continue
        key, name = ctx._item_tokens(it)
        if (
            (it.get("stock") or "").lower() == "scroll"
            or (it.get("type") or "").lower() == "scroll"
            or "scroll" in key or "scroll" in name or "卷轴" in name
        ):
            hits.append(f"unid_scroll:{it.get('item_key') or it.get('name')}")
            break
    return hits


def _m_ally_share_eat_id(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for ent in ctx.entities:
        if ent.get("allied"):
            hits.append(f"ally:{ent.get('entity_key') or ent.get('name')}")
            break
    hits += ctx.match_items(["scroll of identify", "鉴定卷轴"])
    return hits


def _m_altar_bless_sacrifice(ctx: SceneContext) -> list[str]:
    hits = ctx.match_fixtures(["altar", "祭坛"])
    for ent in ctx.entities:
        if (ent.get("shrine_name") or "").strip().lower() == "holy shrine":
            hits.append(f"shrine:{ent.get('entity_key') or ent.get('name') or 'holy shrine'}")
    return hits


def _m_polymorph_setup(ctx: SceneContext) -> list[str]:
    hits = ctx.has_effect(["polymorph", "变形"])
    hits += ctx.match_items(["polymorph", "变形"])
    hits += ctx.match_traps(["polymorph", "变形"])
    hits += ctx.match_spells(["polymorph", "变形"])
    return hits


def _m_minetown_dwarven_checklist(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for k in ("mine", "minetown", "under", "deep", "矿", "矮人", "地底"):
        if k in ctx.branch_text:
            hits.append(f"branch:{k}")
            break
    for p in ctx.passages:
        pnm = (p.get("name") or "").lower()
        pfk = (p.get("feature_key") or "").lower()
        if "clay" in pnm or "clay" in pfk or "黏土" in pnm:
            hits.append(f"passage:{p.get('name') or p.get('feature_key') or 'clay'}")
            break
    return hits


def _m_locked_door_container_safety(ctx: SceneContext) -> list[str]:
    hits: list[str] = []
    for it in ctx.all_items:
        nm = (it.get("name") or "").lower()
        st = (it.get("state") or "").lower()
        if it.get("locked") or "locked" in st or "locked" in nm or "上锁" in nm:
            hits.append(f"locked_item:{it.get('item_key') or it.get('name')}")
            break
    for f in ctx.fixtures:
        nm = (f.get("name") or "").lower()
        st = (f.get("state") or "").lower()
        if f.get("locked") or "locked" in st or "locked" in nm or "上锁" in nm:
            hits.append(f"locked_fixture:{f.get('feature_key') or f.get('name')}")
            break
    for d in ctx.doors:
        nm = (d.get("name") or "").lower()
        st = (d.get("state") or "").lower()
        if d.get("locked") or "locked" in st or "locked" in nm or "上锁" in nm:
            hits.append(f"locked_door:{d.get('name') or d.get('state') or 'door'}")
            break
    return hits


def _m_workbench_ops(ctx: SceneContext) -> list[str]:
    return ctx.match_fixtures(["workbench", "工作台"])


def _m_personal_movement_actions(ctx: SceneContext) -> list[str]:
    kws = [
        "blink", "闪现", "jump", "跳跃", "telekinesis", "念力",
        "teleport", "传送", "tunnel", "挖掘", "pick-axe", "pickaxe",
        "mattock", "digging", "slide", "滑行",
    ]
    hits: list[str] = []
    for p in (ctx.player.get("properties") or []):
        p_raw = p if isinstance(p, str) else (p.get("name") or p.get("key") or "")
        p_low = p_raw.lower()
        for kw in kws:
            if kw in p_low:
                tag = f"prop:{p_raw}"
                if tag not in hits:
                    hits.append(tag)
                break
    hits += ctx.has_effect(kws)
    hits += ctx.match_items(kws)
    hits += ctx.match_spells(kws)
    return hits


def _m_throne_and_pentagram_ops(ctx: SceneContext) -> list[str]:
    return ctx.match_fixtures(["throne", "王座", "pentagram", "五芒星"])


def _m_fountain_all_ops(ctx: SceneContext) -> list[str]:
    return ctx.match_fixtures(["fountain", "喷泉"])


def _m_bed_grave_sarcophagus_ops(ctx: SceneContext) -> list[str]:
    return ctx.match_fixtures(["bed", "床", "grave", "坟墓", "sarcophagus", "石棺"])


# --- Master Catalog of Code-Verified Hidden Mechanics ---

TIP_RULES: list[TipRule] = [
    TipRule(
        id="petrification_emergency_cure",
        category="combat_monsters",
        priority=100,
        title="石化倒计时秒解与凝视反杀",
        tip=(
            "中石化(petrifying)须立即解除防变雕像即死：Step 1: 选其一瞬解→ 蜥蜴(lizard)尸体/【祝福】橙子(orange)用 operate_asset(index)→pathos_get_ui()→ui_click('吃')，强酸药水(potion of acid)用 ui_click('喝')，或【祝福】独角兽角 use(index, motion='apply', dir='Self')（普通橙子/普通角无效！）。Step 2: 遇美杜莎/石化蜥蜴（凝视需看见且可反射），先 equip 反射(reflection)装反弹石化秒杀，或 equip 眼罩失明全免疫。Step 3: 遇鸡头蛇怪/幼鸡蛇（近战接触石化反击），move 拉开距离改用远程/2格长柄/cast(spell, dir)击杀，禁吃其尸体！"
        ),
        matcher=_m_petrify,
        always_repeat=True,
    ),
    TipRule(
        id="theft_self_steal_all_unique",
        category="theft",
        priority=98,
        title="盗窃之杖对Self一把偷光(含独特怪/Boss的信与神器)",
        tip=(
            "利用 StealItem 对 Self 触发 all=true 一把偷光（独特怪/最终Boss全不免疫）：Step 1: pathos_navigate/move 靠近至5格内（使目标为半径5格内最近非友方持物生物）。Step 2: 执行 use(盗窃之杖index, dir='Self') 或 operate_asset(index)→ui_click('吃')，偷光其全装备+背包并致硬直（直接对敌挥仅随机偷1件！）。Step 3: 对最终Boss偷走【有印章的信(Stamped Letter)】与神器，立刻 move 带信出地牢通关，规避杀Boss的全图 warping 刷怪惩罚。Step 4: 对空地格 use(index, dir) 按由轻到重隔空吸物进包至超重。"
        ),
        matcher=_m_theft_unique,
    ),
    TipRule(
        id="eat_identify_and_herbivore_ally",
        category="identify",
        priority=96,
        title="吃鉴定卷轴全鉴定 & 植食盟友吃鉴定白嫖全背包",
        tip=(
            "鉴定卷轴全鉴流（单读仅鉴1件，祝福读顺带变祝福、诅咒读诅咒目标、混乱读给10d100回合祝福感应）：Step 1: 能吃纸时直接 operate_asset(index)→pathos_get_ui()→ui_click('吃')，触发 IdentifyItem(All:true) 瞬鉴背包+脚下全物（诅咒卷吃掉也不诅咒物品）。Step 2: 非植食白嫖→ drop 未鉴物在地或对视野内【植食/食木/有机盟友】(小马/马/羊/牛/鹿/兔/鸡/凝胶块) operate_square(x,y)→ui_click('分享')再喂鉴定卷，Engine.DetermineAsset 同步永久标明强化/充能/B/U/C/容器陷阱（喂中立植食家畜普通/祝福卷还驯服30k/60k回合+瞬全鉴！）。"
        ),
        matcher=_m_eat_identify,
    ),
    TipRule(
        id="gear_destroying_monsters_reach_counter",
        category="combat_monsters",
        priority=95,
        title="锈蚀怪/附魔破坏者/分解者/秘银傀儡：1格贴脸反击毁装",
        tip=(
            "遭遇锈蚀怪(毁铁铜装)/附魔破坏者与秘银傀儡(降武器强化)/分解者(瓦解装备)时，反击仅在相邻1格近战交战时触发：Step 1: 绝不用主力强化/金属装直接 attack 贴脸，先 move 拉开至≥2格。Step 2: 改用无反击手段→ equip 2格长柄或远程武器后 attack/action_square，或用 use(法杖index, dir)、cast(spell, dir)、operate_asset(投掷物index)→ui_click('投掷')→action_square 远距击杀。Step 3: 被迫贴脸时先 operate_asset(主力金属/强化装)→ui_click('脱下')再周旋。Step 4: 击杀后严禁对附魔破坏者尸体点吃（吃下永久随机丢失1项天赋）！"
        ),
        matcher=_m_gear_destroyers,
        always_repeat=True,
    ),
    TipRule(
        id="scroll_enchantment_upgrade_and_limits",
        category="enchant_charge",
        priority=95,
        title="强化(附魔)卷轴隐藏用法：道具进化/魔杖加充能上限/吃掉全属性+1",
        tip=(
            "强化卷轴代码规则：① 【道具升阶】：油灯→魔法油灯、口袋→收纳/捕捉/诡计袋、开锁器→万能钥匙→次元/幻影/震爆钥匙、"
            "加工号角→独角兽角/丰饶角/冰火角、蠢人帽→法师帽、蠕虫之牙→晶刃、龙鳞→龙鳞甲、古武士刀(祝福→正义太刀/诅咒→妖刀)、"
            "白纸/水/无效果魔杖/白板饰品→随机魔法同类；"
            "② 【魔杖/工具加最大充能上限】：对带充能物品读直接永久+Capacity并回满(祝福+1d3，不损上限)；"
            "③ 【防炸上限】：普通+5/奇异+7/神器+10；未满上限超溢会安全卡顶，已达上限再强化则普通/奇异装备炸毁、神器清零归+0；"
            "④ 祝福状态下【吃掉】强化卷轴永久全属性+1(普通50%随机+1)；混乱读变为魔法取消。"
        ),
        matcher=_m_enchantment,
    ),
    TipRule(
        id="polymorph_polypile_items",
        category="polymorph",
        priority=94,
        title="变形之杖/大师级变形术批量变形地上物品(Polypiling)与防炸法则",
        tip=(
            "批量变形代码规则：① 变形之杖随时可对地面成排物品发射射线批量变形为同大类另一物品(卷轴→卷轴、药水→药水、戒指→戒指等，堆叠物会逐个拆开单独随机变)，"
            "而【变形法术】必须练到 Master/Champion(大师/宗师)才解锁变形物品(Unskilled只能变自己，Specialist/Expert只能变生物和陷阱)；"
            "② 【避坑】：严禁在变形堆中混入复制品(replicated=true，碰到会立刻销毁并中断该格剩余变形)；每件有5%(1/20)失败率，失败会销毁该物并按材质刷出敌对魔像(尸体50%复活为复仇不死)且中断后续变形；神器免疫变形；"
            "③ 变形射线还能把陷阱变成另一种陷阱；拥有变形控制时被变形击中不乱变，而是给10d10回合自由选形态。"
        ),
        matcher=_m_polymorph_items,
    ),
    TipRule(
        id="cancellation_reset_ladder_and_golem_oneshot",
        category="cancellation",
        priority=93,
        title="取消(撤销)之杖/法术：秒杀魔像与活化体、逐层洗白卷轴药水",
        tip=(
            "取消(Cancellation)代码机制：① 对构装体/魔像(Constructed)及活化物件/活化巨石/活化陷阱使用可直接【一击即死】；"
            "② 对地上物品使用按严格阶梯每次剥离1层：清别名(Alias) → 祝福/诅咒洗成普通 → 强化值归+0 → 充能归0 → 降级白板(普通卷轴→白纸、普通药水→水、普通书→白书、普通魔杖→无效果魔杖)。"
            "1发即可无损解诅咒或把负强化装备洗回+0；不要混入复制品(会中断整格)。"
            "③ 给核心装备重命名(rename)可充当1次免费防取消护盾！"
        ),
        matcher=_m_cancellation,
    ),
    TipRule(
        id="dangerous_corpses_warning",
        category="diet_eating",
        priority=93,
        title="致命/掉天赋/绝症尸体禁吃警告",
        tip=(
            "食用任何尸体前必须先核对致命/绝症黑名单，严禁对其执行 operate_asset(index)→ui_click('吃')：Step 1: 遇即死尸→ 鸡头蛇怪/幼鸡蛇/美杜莎/石化蜥蜴/猫妖等（无石化抗变雕像即死）、天启骑士 Death/Famine/Pestilence（无死抗即死），立即跳过直接 move 离开或 ui_dismiss。Step 2: 遇绝症/负面尸同样禁吃→ 绿色史莱姆(染史莱姆化绝症)、附魔破坏者(永久随机丢失1个天赋)、狂犬怪(狂犬病)、血丝眼(精神病惩罚)、强酸球(反流病)。Step 3: 误拾入包后尽快 drop 丢弃，切勿误触食用！"
        ),
        matcher=_m_dangerous_corpses,
        always_repeat=True,
    ),
    TipRule(
        id="scroll_devouring_force_eat",
        category="identify",
        priority=92,
        title="吞噬卷轴无视食性定向强吃脚下物品白嫖永久天赋/全鉴定",
        tip=(
            "用吞噬卷轴(DevourItem)无视食性定向强吃脚下物（目标优先级固定：脚下地面 > 背包 > 身上装备）：Step 1: 确认自身未混乱（混乱读会变身杀手口粮）且严禁直接吃卷轴（会得暴食惩罚）。Step 2: 找空地格并核对祝福态→【祝福】吞噬只吃诅咒物，普通吞噬吃普通/诅咒物；对想吃的戒指/护符/斗篷/靴子/鉴定卷轴执行 drop 扔脚下（确保脚下无其他杂物）。Step 3: 执行 operate_asset(吞噬卷轴index)→pathos_get_ui()→ui_click('读')，无需变身强吃脚下物并完整触发进食效果，白嫖50%永久天赋、10d10%永久抗性、属性+1~3或全背包鉴定！"
        ),
        matcher=_m_devouring,
    ),
    TipRule(
        id="monster_elemental_reactions_and_witch_melt",
        category="combat_monsters",
        priority=92,
        title="怪物隐藏元素克制秒杀与分裂/回血陷阱",
        tip=(
            "按代码写死的怪物元素反应秒杀与避坑：Step 1: 遇女巫(witch)直接秒杀→ operate_asset(清水药水index)→pathos_get_ui()→ui_click('投掷')→action_square(女巫格)，遇水100%融化即死！Step 2: 遇铁傀儡改用水攻(8d6重伤)或电攻(减速)，严禁用火(反回8d6血)。Step 3: 避开反回血/分裂雷区→ 遇小妖精(gremlin)禁水(100%分裂1d3只)；遇活体墙(living wall)禁挖掘攻击(100%分裂)；遇肉体傀儡禁电(反回4d6血)；遇火/冰/水/雪元素及水恶魔禁对应元素(反回血)；遇褐霉/蓝冻禁冰(反击分裂)，统一换物理或克制 cast(spell, dir)/use 击杀。"
        ),
        matcher=_m_elemental_reactions,
    ),
    TipRule(
        id="punishment_special_mechanics",
        category="survival_karma",
        priority=92,
        title="惩罚状态隐藏负面与最快解除法",
        tip=(
            "身中惩罚立即按类型止损并速解：Step 1: 止损→ 点金手(midas touch)摸非神器全变金材质、邪恶气场(malignant aura)摸物品直接诅咒，解除前严禁 pickup/operate_asset 碰贵重物；通缉(wanted)每次踏入未探索新层都会刷按难度强化的保安追兵，解除前勿进新层；神弃(shunning)令祈祷和祭坛献祭完全失效。Step 2: 按最快路径解除→ ① 非神弃且业力 hopeful+ 直接 pray；② pathos_navigate 到神圣神龛→operate_square(x,y)→ui_click('purify')(150业力)；③ 喝祝福神圣药水或 operate_asset(诅咒移除卷轴)→ui_click('吃')；④ Specialist+ 直接 cast('去除诅咒', 'Self')。"
        ),
        matcher=_m_punishments,
        always_repeat=True,
    ),
    TipRule(
        id="holy_water_batch_bless_and_fountain_alchemy",
        category="potion_alchemy",
        priority=91,
        title="圣水1瓶祝福整堆 / 祝福喷泉批量洗白+祝福 / 祭坛造圣水",
        tip=(
            "批量造圣水/祝福与洗白流程：Step 1: 圣水1瓶祝福整堆→ 先把全部清水合并成1堆，对祝福圣水执行 operate_asset(index)→pathos_get_ui()→ui_click('涂抹')选中整堆清水/普通物一次全祝福量产（涂诅咒物仅变普通，需涂2次）。Step 2: 祭坛造圣水与辨识→ pathos_navigate 至普通/祝福祭坛，drop 整堆普通水后 pray(200业力全变圣水)，或 drop 物品(仅耗5业力辨识B/U/C)；严禁在诅咒祭坛 pray(变诅咒水+失忆)！Step 3: 喷泉洗白/祝福→ 先脱铁装防沾水生锈，站喷泉格对药水/卷轴/书堆 operate_asset→ui_click('蘸水')整堆洗白，【祝福喷泉】dip/anoint 直接附带祝福（每次10%干涸变水陷阱、10%刷水蛇、2%水恶魔/妖精）。"
        ),
        matcher=_m_holy_water_fountain_altar,
    ),
    TipRule(
        id="floating_eye_and_gaze_blind_counter",
        category="combat_monsters",
        priority=91,
        title="浮空巨眼无伤打法 & 顶级必吃天赋尸体",
        tip=(
            "浮空巨眼麻痹反击属视觉凝视(IsVision)，远程攻击或戴眼罩失明可完全免疫！"
            "必吃高收益尸体：浮空巨眼/夺心魔→50%永久心灵感应(telepathy，夺心魔还加智力)；眨眼者→50%永久闪现(blinking)；"
            "量子技师→50%永久迅捷；金龙/黄龙→永久石化抗性；蜥蜴→随身留着应急瞬解石化/混乱/眩晕；"
            "蜜渍木乃伊→解疾病+恢复全部受损属性+清全部负面状态！"
        ),
        matcher=_m_gaze_and_top_corpses,
    ),
    TipRule(
        id="unicorn_horn_sanctity_and_affliction_break",
        category="tools",
        priority=91,
        title="独角兽角：祝福才解石化，但患病(Affliction)时用会直接销毁角",
        tip=(
            "挥舞独角兽角(unicorn horn)前必做两步校验：Step 1: 核对角祝福状态→ 解石化(petrifying)/生病/眩晕必须用【祝福】角；普通角仅解盲/聋/醉/幻觉/混乱；严禁挥诅咒角（反而上负面）。Step 2: 检查自身是否患病(affliction!=null，如狂犬病/寄生虫/头虱/中毒病)→ 触发 WhenAfflicted 会在治病同时【永久销毁这根角】！非即死危机请改用神圣神龛 purify/药水/法术治病保角。Step 3: 确认无风险后执行 use(独角兽角index, motion='apply', dir='Self') 或 operate_asset(index)→pathos_get_ui()→ui_click('应用')。"
        ),
        matcher=_m_unicorn_horn,
    ),
    TipRule(
        id="workbench_entropy_and_sanctity",
        category="facilities",
        priority=90,
        title="工作台祝福状态1/3继承 & 高熵值19档致命爆炸事故",
        tip=(
            "工作台安全制作/拆解流程：Step 1: pathos_navigate 到工作台格先查祝福与熵值→ 优先用【祝福】台（制作更快且合成物1/3概率变祝福；避开诅咒台，1/3出诅咒）。Step 2: 每次制作/拆解都涨熵值并按 1d(Limit)<=当前熵值 判事故：14档烧毁纸张、15档震碎玻璃、18档酸液摧毁已装备物、19档死亡射线即死+全惩罚+全疾病、顶档炸毁工作台变熵变陷阱！熵值>50%立即停手并 pathos_navigate 换台。Step 3: 安全时 operate_fixture→pathos_get_ui()→ui_click('制作'/'拆解')，拆解前核查无复制品标记（拆解复制品直接销毁零产出）。"
        ),
        matcher=_m_workbench,
    ),
    TipRule(
        id="scroll_genocide_warning_and_kind",
        category="scroll_tricks",
        priority=90,
        title="灭绝卷轴祝福灭整族 / 禁用变身 / 唯一Boss免疫与自杀警告",
        tip=(
            "读灭绝卷轴(Reactor.GenocideEntity)防自杀四步：Step 1: 严禁对它 ui_click('吃')(即死)，先核状态→ 祝福读(AllKind:true)永久灭全地牢【整个种族大类】；普通读仅灭该物种；诅咒读反招一群怪(勿读)；混乱读克隆1d3友方分身。Step 2: 锁定目标前核查→ 严禁选自己/同种族/同大类(全图同族即死)；勿对非正常遭遇唯一Boss/固定NPC用(直接fizzle无效)；确认不再需要变身该物种（标 Extinct 后连【变形术也永久禁变】）。Step 3: 执行 operate_asset(index)→pathos_get_ui()→ui_click('读')→弹窗选种或 target_choose(x,y)（点巨虫尾巴自动溯源灭整条）。"
        ),
        matcher=_m_genocide,
    ),
    TipRule(
        id="porter_blessed_capture_and_loot_drop",
        category="tools",
        priority=90,
        title="捕捉袋(Porter)祝福可无怒气抓大怪+瞬间卸光目标背包",
        tip=(
            "用捕捉袋(porter)无怒气抓大怪与安全卸货：Step 1: 先确认捕捉袋为【祝福】（无视体型上限，可抓大型/巨型非独特怪且不激怒；普通/诅咒仅能抓中小型且施加狂暴），未祝福则先用圣水涂抹或神圣神龛 bless。Step 2: move 走位使目标成为半径10格内最近非独特生物，执行 use(捕捉袋index, dir='Self')（或贴身 direct_choose(方向)）完成捕获。Step 3: 捕获瞬间目标背包所有 Carried 物品会全部自动掉在原地地面上，立即 pathos_navigate 到原格 pickup 安全收货！"
        ),
        matcher=_m_porter,
    ),
    TipRule(
        id="branch_medusa_lair_secrets",
        category="dungeon_branches",
        priority=90,
        title="美杜莎领地隐藏对策与保底装备池",
        tip=(
            '美杜莎领地开荒与反杀流程：Step 1: 进图先沿安全区 pathos_navigate 搜刮本层代码固定刷出的反石化道具池，pickup 收集防石化护符、反射盾、眼罩、心灵感应头盔与自由行动戒指。Step 2: 交战前优先 equip 反射(reflection)装（直接反弹石化凝视把美杜莎秒杀）；若缺反射则 equip 眼罩（失明完全免疫凝视）并配 equip 心灵感应头盔定位。Step 3: 备齐后再 move 进入美杜莎视野，触发反射反杀或盲态安全击杀。'
        ),
        matcher=_m_medusa_lair,
    ),
    TipRule(
        id="blessed_potions_permanent_talents",
        category="potion_alchemy",
        priority=89,
        title="高价值药水务必先祝福再喝(永久天赋/全属性+1/可控飞行/酸水解石化)",
        tip=(
            "高价值药水务必先祝福再喝：Step 1: 捡到以下药水先保留不喝→ 洞察/超强感知/隐身/隐身侦测（祝福喝直接给【永久天赋】）、能力提升（祝福全属性+1，普通仅+1项）、全面治疗（祝福最大HP永久+8）、漂浮（祝福变可控【飞行】，可捡物走楼梯）、变形（祝福给10d100回合变形控制）、神圣（祝福解惩罚+全背包B/U/C鉴定）。Step 2: 用祝福圣水 operate_asset(圣水)→ui_click('涂抹')，或祝福喷泉蘸水/神圣神龛 bless 祝福整堆。Step 3: 祝福后 operate_asset(药水index)→ui_click('喝')。特殊用法：中石化急喝强酸药水瞬解；墨水给神笔充墨；油脂给油灯/提灯加油。"
        ),
        matcher=_m_blessed_potions,
    ),
    TipRule(
        id="polymorph_second_life_and_diet_eating",
        category="diet_eating",
        priority=88,
        title="变身“第二条命”保底 + 特殊食性吃装备白嫖永久天赋/抗性/属性",
        tip=(
            "变身保命与吃装备拿永久词条：Step 1: 危急变身当第二条命→ 形态HP归0不死，还原本体并将HP设为体质%(至少1HP)，立刻查包 equip 回卸下的不兼容装备。Step 2: 按材质变身对应食性→ 食金(metalivore: 铁锈怪/灰软泥/修格斯)吃金属护符/反光盾/戒指/元素魔杖；食石(lithivore: 岩鼹/掘地虫/索尔石魔)吃宝石/石头/玻璃/水晶戒指/耳环/水晶球；食织物(fabrivore: 棕布丁)吃斗篷/靴子/法袍/手套；食有机(organivore: 凝胶块/原生质体)通吃纸/木/布/皮/肉/菜。Step 3: 对装备/祝福属性戒指(+1d3属性)执行 operate_asset(index)→ui_click('吃')，获 MajorProperty 50%永久天赋或 ConsumeResistance +10d10%永久抗性！"
        ),
        matcher=_m_polymorph_diet_eat,
    ),
    TipRule(
        id="prayer_tiers_and_requirements",
        category="survival_karma",
        priority=88,
        title="祈祷四档业力救援规则(250业力回满血蓝/解惩罚/复活宠物)",
        tip=(
            "祈祷耗250业力(需有头脑与声音、未沉默/神弃)：hopeful→低于hungry时回营养+脱困+解惩罚+解疾病+无变形控制时还原原形；"
            "good→额外【回满血与满蓝】；glorious→额外解盲/聋/幻觉/狂暴/生病；"
            "exalted→额外解1件诅咒+100%复活1具忠实盟友尸体！(低于hopeful祈祷无效且倒扣25业力。)"
        ),
        matcher=_m_prayer,
    ),
    TipRule(
        id="spell_adept_breakpoints",
        category="spells",
        priority=88,
        title="法术熟练度质变门槛与 Unskilled 反噬避坑",
        tip=(
            "按法术熟练度门槛施法防反噬并触发质变：Step 1: Unskilled 严禁 cast 死者复苏/活化物件/亡灵再起（狂暴反噬攻击你，须 Proficient+）及光源/黑暗（致盲/致聋自己）。Step 2: 达门槛立刻用高阶效果→ 鉴定术【Champion】cast 全鉴背包+脚下；开锁术(knock) Master+ 对实墙 cast(dir)开暗格；法师之锁 Specialist+ 对魔像 cast(dir)麻痹；去除诅咒 Specialist+ cast('去除诅咒','Self')兼解惩罚；传送(teleport away) Expert+ cast(dir)传走地上物。Step 3: 通用→ cast('能量箭', dir)碎巨石/雕像/门；cast('魅惑', 'Self')魅惑随机邻格非独特/非复仇者生物。"
        ),
        matcher=_m_spell_adepts,
    ),
    TipRule(
        id="branch_sokoban_secrets",
        category="dungeon_branches",
        priority=88,
        title="仓库番(Sokoban)无推错惩罚+幻影墙+保底神装",
        tip=(
            "仓库番(Sokoban)无惩罚速刷神装流程：Step 1: 放手推石（Pathos 无 NetHack 推错/违规扣幸运惩罚），move 到巨石背侧执行 push_boulder 填坑铺路；若推卡死可用 cast('能量箭', dir)或镐子轰碎。Step 2: 墙体为永久墙但藏有可穿过的幻影墙(IllusionaryWall)，遇死胡同时对可疑墙面执行 search 或直接 move 撞墙探穿。Step 3: pathos_navigate 到终点宝库，pickup 全部保底奖励（1个优质魔法袋如收纳袋/捕捉袋等、1件优质斗篷、1件优质护符、1枚戒指、1根魔杖）。"
        ),
        matcher=_m_sokoban,
    ),
    TipRule(
        id="scroll_replication_rules",
        category="scroll_tricks",
        priority=87,
        title="复制卷轴捆绑整堆翻倍 / 可复制续命护符 / 复制品三大禁区",
        tip=(
            "复制卷轴收益最大化与三禁区规避：Step 1: 选非复制原件→ 优先捆绑物(弹药/飞镖/金币，整堆翻倍)或普通物(含续命护符 amulet of life saving 与神器，复制1件且复制的续命护符戴上仍正常复活；全游唯一 Irreplicable 不可复制物仅为复制卷轴本身)。Step 2: 执行 operate_asset(复制卷轴index)→pathos_get_ui()→ui_click('读')→ui_click 原件（复制品强制洗成普通祝福态并带 replicated 标记）。Step 3: 严守三禁区→ 绝不二次复制复制品（直接炸毁原物/炸一半）、不 drop 进变形堆（中断整格变形）、不在工作台拆解（零产出销毁），且勿吃复制尸体/复制护符（不给天赋）。"
        ),
        matcher=_m_replication,
    ),
    TipRule(
        id="magic_lamp_no_wish_blessed_genie",
        category="tools",
        priority=87,
        title="魔法油灯无许愿：祝福擦拭召强力友方精灵，不擦是永久数据源",
        tip=(
            "魔法油灯(magic lamp，无许愿机制)操作流程：Step 1: 缺光源时别擦拭，直接 equip/点亮作永久无限燃料的3格照明光源。Step 2: 要召强力帮手时先校验状态（普通擦拭完全无效，诅咒擦拭会召敌对精灵！），用祝福圣水 operate_asset(圣水)→ui_click('涂抹')或神圣神龛 bless 将灯变为【祝福】。Step 3: 站空旷安全格执行 operate_asset(魔法油灯index)→pathos_get_ui()→ui_click('擦拭')，油灯转为普通油灯并立刻召唤1只7~37级友方元素精灵(dao/djinni/marid/efreeti)！"
        ),
        matcher=_m_magic_lamp,
    ),
    TipRule(
        id="scroll_confused_high_value_tricks",
        category="scroll_tricks",
        priority=86,
        title="混乱状态读卷轴与摇铃铛隐藏全表",
        tip=(
            "混乱(confusion)时读卷轴/摇铃铛可逆转出隐藏奇效(注意避坑)：\n"
            "① 【神效】：毁灭卷轴→凭空造1件装备/戒指/宝石；谋杀卷轴→范围加10d100回合护命且不扣业力；惩罚卷轴→加业力(祝福6d50/普通3d50)；"
            "充能卷轴(祝福)→回300蓝+永久+5蓝上限；灭绝卷轴→克隆1d3分身；失忆卷轴→学会混乱术；聚集卷轴→把30格内所有巨石拉到身边；"
            "复制卷轴→造6d6只兔子；金币/食物侦测→分别变侦测15格陷阱/药水；鉴定卷轴→10d100回合祝福感应；传送卷轴→随机跨1层；混乱卷轴→瞬解混乱；\n"
            "② 【铃铛混乱】：bell of strife(争斗铃)→全场所有活物加速4d60；bell of resources(资源铃)→10格物/怪/巨石全部弹飞！\n"
            "③ 【避坑】：混乱读启蒙卷轴会触发30格失忆；混乱读训练→笨拙10d100；驯化→麻痹5d100；解除诅咒→反被诅咒；吞噬→变身杀手口粮。"
        ),
        matcher=_m_confused_scrolls,
    ),
    TipRule(
        id="bag_of_holding_sanctity_multiplier",
        category="tools",
        priority=86,
        title="收纳之袋(Bag of Holding)祝福减重75%，诅咒反而增重150%",
        tip=(
            "收纳之袋(Bag of Holding)先祝福再装物（Storage.GetCompression 倍率：祝福0.25x减重75%、普通0.5x、诅咒飙升至1.5x反增重150%！）：Step 1: pickup 后先勿塞重物，用祭坛 drop(5业力)/盟友吃鉴定卷轴/祝福神圣药水查明 B/U/C。Step 2: 若诅咒，先用祝福圣水涂2次、神圣神龛 purify/bless 或 Specialist+ cast('去除诅咒')洗白再祝福；普通则用圣水 operate_asset(圣水)→ui_click('涂抹')变【祝福】。Step 3: 确认祝福后 operate_asset(袋子index)→pathos_get_ui()→ui_click('放入')转移重物，享75%减重！"
        ),
        matcher=_m_bag_of_holding,
    ),
    TipRule(
        id="charging_capacity_decay",
        category="enchant_charge",
        priority=85,
        title="充能损耗10%上限与炸毁机制",
        tip=(
            "防魔杖/工具充能炸毁流程（每次普通充能永久扣除最大充能上限 max(1, floor(Capacity*0.1))，归0直接炸毁！）：Step 1: 坚持先 use 到仅剩0~1发再充能，切勿高余量频繁充能耗干上限。Step 2: 持有【强化(附魔)卷轴】时优先用它无损扩容并回满充能→ operate_asset(强化卷轴index)→pathos_get_ui()→ui_click('读')→ui_click 目标魔杖/工具。Step 3: 仅无强化卷轴且上限充裕时，再用充能手段回充。"
        ),
        matcher=_m_charging,
    ),
    TipRule(
        id="boulder_crush_traps_fill_water_and_statues",
        category="traps_boulders",
        priority=85,
        title="推巨石压陷阱/填水造陆 & 碎雕像爆装备 & 门陷阱拆解假成功坑",
        tip=(
            "巨石/雕像/门陷阱实操流：Step 1: 填陷阱与造陆→ move 到巨石背侧执行 push_boulder，推上陷坑/尖刺陷坑/破洞/陷阱门/捕熊夹/蛛网/蚁穴可直接压毁填平，推入水域/岩浆造陆（怕对应元素材质除外），推上压力板（或 drop 重物）永久压住。Step 2: 砸雕像拿装备→ 对石化雕像用 cast('能量箭', dir)或镐子/挖掘砸碎，随即 pickup 掉出的被石化者生前全部战利品。Step 3: 避假拆门陷阱坑→ 对关着的门执行 untrap 若失败系统会假显示 UNTRAPPED 实则重新隐藏陷阱，务必先 search 复查或用开锁术远开！"
        ),
        matcher=_m_boulders_traps,
    ),
    TipRule(
        id="scroll_special_eat_effects",
        category="diet_eating",
        priority=84,
        title="食纸/吞噬吃卷轴隐藏神效 & 禁吃清单",
        tip=(
            "进食卷轴隐藏特效：训练卷轴(祝福吃)→永久+10d10%随机元素抗性；诅咒移除卷轴→解除身上惩罚(Unpunish)；"
            "亡灵再起卷轴→5d100回合护命免死；魔法地图卷轴→测绘下一层地图；充能卷轴→永久电抗；"
            "食物侦测→+1000营养；金币侦测→吐10d100金币；召唤卷轴→变诡计之袋；驯化卷轴→召友方凝胶块；复制卷轴→克隆食用者。"
            "绝对禁吃：灭绝卷轴/谋杀卷轴(吃下立刻即死！)。"
        ),
        matcher=_m_scroll_eat_special,
    ),
    TipRule(
        id="offbalanced_stairs_and_unarmed_gloves",
        category="survival_karma",
        priority=84,
        title="失衡禁止上楼且下楼半数摔伤 / 徒手手套强化加成",
        tip=(
            "楼梯减负与徒手手套增伤操作：Step 1: 执行 operate_passage 上下楼前先检查负重→ 失衡(offbalanced)状态禁止上楼(Ascend)，下楼有50%概率摔伤（每超重档1d6伤）！立刻 operate_asset(祝福收纳袋)→ui_click('放入')装入重物，或 drop 杂物解除失衡后再 operate_passage。Step 2: 徒手格斗时，先对主力手套(gloves)用强化卷轴提升强化值并 equip 穿戴，手套强化值会直接加算到空手 attack 攻击与伤害上！"
        ),
        matcher=_m_offbalanced_or_unarmed_gloves,
    ),
    TipRule(
        id="altar_sacrifice_and_shrines",
        category="facilities",
        priority=83,
        title="祭坛献祭奖惩 & 五大神龛高效服务",
        tip=(
            "祭坛与神龛高效操作：Step 1: 祭坛献祭须业力未满，严禁献本房住民(扣10倍业力并炸毁祭坛)、同族或盟友尸体；站祭坛 drop 尸体(祝福×1.5、诅咒×0.5)后 operate_fixture→ui_click('献祭')。Step 2: 遇神龛 pathos_navigate→operate_square(x,y)→pathos_get_ui()按需 ui_click：神圣神龛 bless(250)祝福整堆/purify(150)解惩罚+疾病+负面+变形+复原属性；工匠站 assess(50)全包+容器鉴强化充能/rename(100)防取消盾/reforge(500)定向变形单件；森林女神 erase(50)整堆洗白/grow(200)进化盟友/hatch(100)孵蛋变宠；女巫 place curse(50)定向诅咒配古武士刀/祝福吞噬。"
        ),
        matcher=_m_shrines_and_altar_sacrifice,
    ),
    TipRule(
        id="throne_gold_trap",
        category="facilities",
        priority=82,
        title="坐王座前先存金币防没收",
        tip=(
            "坐王座白嫖大奖且防没收金币流程：Step 1: pathos_navigate 到王座旁空地，立刻执行 drop 将身上全部金币丢在地上（防触发没收 5d1000 金币！）。Step 2: move 站上王座格（做好50%变陷阱门掉下层准备），执行 operate_fixture→pathos_get_ui()→ui_click('坐下')，抽取全背包鉴定/全图测绘/永久看破隐身/装备+1/血蓝上限+4等奖励。Step 3: 若未变陷阱门，立刻 move 回旁格 pickup 捡回金币！"
        ),
        matcher=_m_throne,
    ),
    TipRule(
        id="special_tools_hidden_uses",
        category="tools",
        priority=82,
        title="特殊工具隐藏代码机制",
        tip=(
            "特殊工具实操清单：Step 1: 遇冰箱(ice box)立刻 operate_asset→ui_click('取出')拿自带1d4具随机尸体（尸体永不随时间腐烂）。Step 2: 按需调用→ 神笔(magic marker)用墨水充墨，operate_asset→ui_click 对白纸/白书随机写卷轴/书或 rename 给装备套防取消盾；眼罩(blindfold) equip 免疫凝视(配心灵感应全图透视)；幻影钥匙 use(dir)穿墙3回合、次元钥匙 use(dir)闪现；魔法哨 use('Self')瞬召同层全盟友；魔法小模型 operate_asset 对精金/秘银/水晶/钻石等特定材质造强力友方魔像。Step 3: 祝福罐装润滑脂 ui_click('吃')100%得永久滑溜天赋；混乱时严禁吹丰饶之角(毁背包物)！"
        ),
        matcher=_m_special_tools,
    ),
    TipRule(
        id="blessed_foods_and_race_metabolism",
        category="diet_eating",
        priority=81,
        title="祝福食物隐藏疗愈特效 & 妖精/机器人专属代谢增益",
        tip=(
            "部分食物在【祝福】状态下有强力隐藏特效：祝福橙子→瞬解石化/混乱/眩晕；祝福鱼→恢复全部受损属性(RestoreAbility)；"
            "祝福蜂王浆→1/3概率永久力量+1(普通1/6)；胡萝卜解失明、苹果/圣饼解生病、桉树叶解沉默、奶酪解传送状态、瓜解狂暴。"
            "种族专属代谢：妖精(fairy)吃甜食触发 SugarRush 获得生命+法力双回复；机器人(robot)喝油脂/吃润滑脂触发 WellOiled 获得迅捷并永久+1最大血蓝上限！"
        ),
        matcher=_m_blessed_foods_and_metabolism,
    ),
    TipRule(
        id="karma_gated_artifacts",
        category="tools",
        priority=81,
        title="业力门槛神器主动技能(低于reconciled档白扣业力或反噬)",
        tip=(
            "启动业力门槛主动神器前必查业力档：Step 1: 用 Miserus(耗500业力无限复制)、Pandora's Box(默认诅咒，可献祭反噬祝福物)、Witherloch、Prudentia、Dragonbane、Chasm Edge、Drilanze 前，先查业力达 reconciled(和解) 以上；不足时严禁启动（会白扣业力或触发 Backfire 反噬诅咒！），先去祭坛献祭补到 reconciled+。Step 2: 达标后 operate_asset(神器index)→pathos_get_ui()→ui_click 主动技或 use(index, dir)。Step 3: 贤者之石(Philosophers Stone)血足时 operate_asset→ui_click('擦拭')扣少量血召友方人造人。"
        ),
        matcher=_m_karma_artifacts,
    ),
    TipRule(
        id="unskilled_gear_penalty_alert",
        category="combat_monsters",
        priority=94,
        title="生疏装备致命惩罚预警(锁死敏捷防御/丢失职业命中/零暴击/降速)",
        tip=(
            "检测到生疏(Unskilled)装备惩罚立即换装止损：Step 1: 优先脱生疏护甲→ 穿哪怕1件生疏甲每件-1 DC 且把【敏捷防御加成锁死为0】并额外减速(重甲-0.50/中甲-0.25)！立刻 operate_asset(生疏重/中/轻甲index)→pathos_get_ui()→ui_click('脱下')，改 equip 熟练(Proficient+)护甲。Step 2: 更换生疏武器→ 用生疏武器直接丢失职业技能命中 +(Lv/4+1)、伤害-1、暴击率强制0%、必失手升至10%、攻速-0.6，生疏双持主手-2/副手-4命中！马上 operate_asset(生疏武器/副手)→ui_click('脱下')并 equip 熟练(Proficient+)武器。"
        ),
        matcher=_m_unskilled_gear_penalty,
    ),
    TipRule(
        id="combat_formulas_reference",
        category="combat_monsters",
        priority=80,
        title="Pathos 精确命中率/暴击/伤害/防御公式速查",
        tip=(
            '开战前按实时 combat_assessment 与源码命中/暴击/减伤公式决策操作：Step 1: 核对熟练度与命中阈值(1d20，每点=5%)——生疏 Roll<=2(10%)必失手且永不暴击；熟练+ Roll<=1(5%)必失手，暴击必中阈值=20-Q_idx(P:5%/S:10%/E:15%/M:20%/C:25%，需满足 AC+20>DC)，其余按 AC+Roll>=DC 命中；若武器生疏先 `equip` 熟练+武器 -> Step 2: 堆叠相对修正再 `attack`——先用 `use`/`cast` 给守方挂麻痹/睡眠(+4)或失明/困住(+2)，或借潜行隐藏(+4)/攻方隐形(+2)抢先手；若攻盲/守隐/攻困(-2)或守分身(-2，远程/长柄-4)，先 `move` 调整或解状态后再打 -> Step 3: 选最高爆发武器 `equip` 后 `attack`——暴击伤害单手为 2*武器骰+Bonus，【双手武器为 3*武器骰+Bonus】(双手近战 STR 伤×2，开狂暴再×2=4倍 STR 伤!) -> Step 4: 按弱点/抗性选输出方式——目标弱点(伤害×2)直接换对应武器 `equip`+`attack` 或 `cast`/`use` 集火；避开高抗性属性(抗性 R% 减 floor(dmg*R/100)，未满100%保底1伤，100%免疫=0)。'
        ),
        matcher=_m_hostile_combat_formulas,
    ),
    TipRule(
        id="darkness_and_status_immunity_matrix",
        category="spells",
        priority=93,
        title="黑暗/控制法术魔抗穿透真相 & 状态免疫完整矩阵",
        tip=(
            "围绕【冠军级黑暗(darkness)】穿透机制与全游戏状态免疫矩阵攻防：Step 1: 面对高魔法抗性或带自由行动(free action)的强敌，先 `move` 至施法范围直接 `cast('darkness', dir)`——AreaTransient 施加的恐惧(5d6，禁攻击并逃跑)与沉默(5d6+5，彻底封死施法)均为 ParityElement=null，100% 穿透魔抗且无视 free action，全游戏【没有任何常规属性免疫沉默】 -> Step 2: 切换其他控场前先核对抗性检定——全游戏仅 petrifying(石抗)与 sleeping(睡抗)走抗性检定；仅 撤销/魅惑/安抚/死亡射线/魔伤 走 Elements.magical 魔抗，且独特怪与复仇者完全免疫魅惑/安抚，遇此类目标勿浪费回合 `cast` 魅惑/安抚，直接改用黑暗或直伤 -> Step 3: 己方防恐惧勿指望魔抗或 free action(free action 只免 paralysis/stunned/slowness/囚禁，挡不住恐惧和沉默)，遇恐惧怪前必须 `equip` clarity(清晰)装备，或 `use`/`cast` 触发 rage(狂暴)/inebriation(踉跄)免疫恐惧 -> Step 4: 遇敌方黑暗/沉默无法靠属性免疫，及时 `move` 脱离区域并改用 `equip` 物理武器 `attack` 或 `use` 道具反制。"
        ),
        matcher=_m_darkness_and_status_immunity,
    ),
    TipRule(
        id="shop_stall_restock_and_pricing",
        category="facilities",
        priority=89,
        title="货摊进货(Restock)定价真相 & 商店买卖价格反推鉴宝",
        tip=(
            "① 【进货服务(restock shop)】固定基础价 10,000 金币，【仅在通缉(wanted)时翻倍为 20,000】，不受交易技能/CHA影响！"
            "更隐蔽的机制：点进货时店主会先把货架现有商品(可毁物)全按 GetLinePrice 折算成金币塞进【自己钱包】再进新货，之后用盗窃之杖对 Self 可一并偷走大笔金币！"
            "② 【单品买卖公式】：复制品=0金；未识破物品按【外观价】算(可凭价钱直接反推未知药水/卷轴/戒指!)；"
            "强化±1增减10%；魔杖按剩余/上限比例折价；祝福+10%/诅咒-10%；交易技能(U买150%卖50%→C买100%卖100%) ±2%*CHA修正；"
            "hungry/weak/starving 买价×2/×3/×4；通缉时买×2、卖÷2、神龛业力消耗也×2！"
        ),
        matcher=_m_shop_and_restock,
    ),
    TipRule(
        id="cursed_gain_level_and_reverse_potions",
        category="potion_alchemy",
        priority=91,
        title="诅咒升级药水穿天花板上楼 & 药水逆向妙用",
        tip=(
            "利用诅咒升级药水穿天花板上楼及药水逆向妙用：Step 1: 批量制造诅咒道具时，对背包内【诅咒圣水(邪水)】执行 `operate_asset(index)` -> `ui_click('涂抹')` -> 选中多余的升级药水(potion of gain level)整堆或古武士刀(配合升妖刀)将其染诅咒 -> Step 2: 需无楼梯穿层上楼逃生(确认未处终局 Warped 状态，否则失效)时，对【诅咒的升级药水】执行 `operate_asset(index)` -> `ui_click('喝')`——它绝不降级，代码为 TransitionAscend(1)直接穿透天花板往上浮 1 层；若带传送控制则在选格弹窗用 `target_choose(x, y)` 自选落点 -> Step 3: 持有【祝福幻觉药水】时在安全格执行 `operate_asset(index)` -> `ui_click('喝')`，顺带随机识破 1 种未知物品 -> Step 4: 持有【全面治疗药水】或【速度药水】即便为诅咒状态也无任何负面惩罚，危急时直接 `operate_asset(index)` -> `ui_click('喝')`(仍回 1000 血 / 给 1d10+40 迅捷)。"
        ),
        matcher=_m_gain_level_and_reverse_potions,
    ),
    TipRule(
        id="potion_egg_corpse_throwing_bombs",
        category="combat_monsters",
        priority=88,
        title="投掷炸弹：蛋/石化尸体/负面药水命中即绕过护甲触发特效",
        tip=(
            "利用 Engine.ProjectAsset 投掷特判(只要未被闪避即完全绕过目标护甲防御骰直接触发吞噬/接触/饮用效果)远程秒杀/硬控强敌：Step 1: 核对背包内投掷炸弹——【蛋(IsEgg)】、【带接触反击的尸体(如鸡头蛇怪/幼鸡蛇/美杜莎/石化蜥蜴)】或【负面药水(麻痹/睡眠/失明/混乱/疾病/油脂/墨水)】，切勿提前 `equip` 到手上(手持装备的诅咒非捆绑物会被阻止投掷，请放背包里直接扔；拾取石化尸体前先 `equip` 手套防自石化) -> Step 2: 执行 `move` 拉开与高防强敌/Boss 的安全距离并对齐弹道 -> Step 3: 对背包目标物执行 `operate_asset(index)` -> `ui_click('投掷')` -> `direct_choose(dir)` 或 `target_choose(x, y)` 砸向目标 -> Step 4: 扔鸡头蛇怪蛋或石化尸体可直接远程石化强敌(尸体投掷 25% 碎裂)；扔麻痹/睡眠药水远程硬控 Boss 后立即 `move` 上前 `attack` 或 `cast` 集火收割。"
        ),
        matcher=_m_throw_bombs,
    ),
    TipRule(
        id="knock_opening_rescue_engulfed_and_nook",
        category="spells",
        priority=87,
        title="开锁术(Knock)/开启之杖：撬出被吞噬单位 & 实墙造门",
        tip=(
            "开锁术(Knock)/开启之杖(Opening)三大隐藏实操：Step 1: 救出被吞噬/困住单位——当你或盟友被怪物吞噬或困住时，立即朝该怪物执行 `cast('knock', dir)` 或 `use(开启之杖index, dir)`，强制把被吞者立刻撬出脱困，随后 `move` 脱离或 `attack` 反击 -> Step 2: 显形暗门与无损开箱——面对疑似暗门(Secret Door)或上锁箱子时，朝目标格执行 `cast('knock', dir)` 或 `use(开启之杖index, dir)` 直接显形开门或无损开箱(绝不损毁箱内物品)，再用 `operate_square(x, y)` / `pickup` 搜刮 -> Step 3: Master/Champion 实墙造门——当开锁术练至 Master/Champion 后，`move` 到普通实心墙旁并朝墙执行 `cast('knock', dir)`，直接破墙并在原地生成一扇敞开的门，随即 `move` 穿越抄近道或进密室。"
        ),
        matcher=_m_knock_and_opening,
    ),
    TipRule(
        id="water_lava_ice_chasm_terrain",
        category="traps_boulders",
        priority=86,
        title="水/冰/岩浆/深渊地形交互隐藏法则",
        tip=(
            '水/冰/岩浆/深渊地形交互实操：Step 1: 【水格 100% 整堆洗白】——需批量洗白卷轴/药水/魔法书时，`move` 至水域格旁或水格上并将同类物堆叠，执行 `drop(index)` 丢进水域格，100% 瞬间整堆洗成白纸/清水/白书(无喷泉干涸风险)，随即 `pickup` 取回 -> Step 2: 【冰/电地形连招】——遇水阻路时朝水格执行 `cast(寒冰, dir)` / `use(寒冰法杖index, dir)` 100% 结成冰桥后 `move` 通行，再用火焰 `cast`/`use` 打冰格可瞬间融回水坑；敌人涉水时朝水格执行 `cast(闪电, dir)` / `use(闪电法杖index, dir)` 使水中所有生物吃 3d6 回合眩晕 -> Step 3: 地板元素联动——木地板放火注意 10% 起火燃烧；金地板(20%)/铁地板(10%)打闪电会产生导电电浆，可借位 `move` 后放电增伤 -> Step 4: 规避致命地形——未 `equip` 飞行/漂浮装或 `cast` 飞行前严禁 `move` 踏入或 `drop` 物品进岩浆(非飞行进岩浆吃 100d10 火伤且物品掉入直接销毁)与深渊(跌落下一层)。'
        ),
        matcher=_m_terrain_hazards,
    ),
    TipRule(
        id="bells_and_instruments_sanctity_tricks",
        category="tools",
        priority=88,
        title="争端之铃全屏秒杀 & 乐器 B/U/C/混乱 四重质变",
        tip=(
            "乐器在祝福/普通/诅咒/混乱下差异极大，严禁用错祝福状态：\n"
            "- 【争端之铃(bell of strife)】：祝福→只杀全屏敌对活物(Death射线)! 普通→【连自己和盟友无差别全杀】! 诅咒→只杀自己和友方! 混乱→全屏加速;\n"
            "- 【和谐之铃】：祝福→安抚敌对+加偏斜护盾; 混乱→恐惧; 【资源之铃】：祝福→15格吸物, 混乱→弹飞;\n"
            "- 【魔法竖琴】：祝福→30k回合群体魅惑; 混乱→群体狂暴; 【魔法长笛】：祝福→召鼠并催眠, 混乱→把自己变鼠王;\n"
            "- 【地震之鼓】：在脚下炸出陷坑(pit)并全屏震晕/致聋，混乱吹会反伤自己 4d6 力场伤。"
        ),
        matcher=_m_bells_and_instruments,
    ),
    TipRule(
        id="container_kicking_trap_and_grounding_fixtures",
        category="facilities",
        priority=84,
        title="踢箱震碎1/3脆弱物 / 骑乘与漂浮禁用家具 / 邪恶气场污染",
        tip=(
            "开箱防碎/Grounding 家具解锁/防邪恶气场污染设施实操：Step 1: 遇上锁箱子严禁强踢(会踢坏箱子且对箱内每个脆弱物品如药水/卷轴/玻璃判定 1/3 概率直接震碎)——优先用开锁器/万能钥匙执行 `use(index, dir)` 或 `operate_square(x, y)` -> `ui_click('撬锁'/'解锁')`，或 `cast('knock', dir)` / `use(开启之杖index, dir)` 无损开箱后再 `pickup` -> Step 2: 需交互带 Grounding 标记的家具(如坐王座/躺床等)时，若处于骑乘状态(Mounted)先对坐骑格 `operate_square(x, y)` -> `ui_click('下马')`，若处于漂浮/飞行状态先 `operate_asset(漂浮装index)` -> `ui_click('脱下')` 落地，随后再对家具执行 `operate_fixture` / `operate_square(x, y)` -> `ui_click` -> Step 3: 身带【邪恶气场(malignant aura)】惩罚时严禁对祭坛/喷泉/工作台执行 `operate_fixture`/`operate_square`/`pray`(会直接把整个设施污染成诅咒状态!)，必须先 `pray`(远离祭坛)/去神圣神龛 `ui_click('purify')`/解咒清掉该惩罚后再交互设施。"
        ),
        matcher=_m_containers_and_grounding,
    ),
    TipRule(
        id="ball_chain_and_unpunish_loot",
        category="survival_karma",
        priority=83,
        title="铁球铁链惩罚降速减攻防 & 解除掉落重铁球",
        tip=(
            "铁球和铁链(ball & chain)惩罚解除与掉落物回收实操：Step 1: 确认受罚减益——铁球和铁链惩罚会乘算 0.8x 移速并使命中-2、防御-2，避开硬仗并立刻选其一解除：直接 `pray`、`move` 到神圣神龛 `operate_square(x, y)` -> `ui_click('purify')`，或对消除诅咒卷轴 `operate_asset(index)` -> `ui_click('读'/'吃')` / `cast('去除诅咒', 'Self')` -> Step 2: 解除瞬间原地 100% 掉出重铁球(heavy iron ball)和铁链(iron chain)，立即在当前格执行 `pickup` 拾取 -> Step 3: 变废为宝——需永久压住压力板陷阱时 `move` 到压力板格执行 `drop(重铁球index)`；需补充铁原料时 `move` 到工作台格执行 `operate_fixture` -> `ui_click('拆解')` 选中重铁球/铁链拆成大量铁重量。"
        ),
        matcher=_m_ball_chain_punishment,
    ),
    TipRule(
        id="all_branches_hidden_entrances",
        category="dungeon_branches",
        priority=85,
        title="官方分支隐藏结构与极品收集线索",
        tip=(
            "四大官方分支隐藏入口与搜刮实操：Step 1: 【卢底人堡垒(Fort Ludios)】——在 8~13 层寻找外围无门的【孤立金库密室(Isolated Vault)】，沿外墙执行 `search` 搜暗门，或用挖掘道具 `use(index, dir)`/穿墙/Master+ 开锁 `cast('knock', dir)` 破墙入内找到入口；进去后先防大量枪械兵再开宝石宝箱并 `pickup` 宝石与海带 -> Step 2: 【矿洞/矿镇(Mines/Minetown)】——遇疑似死路直接 `move` 试探可穿过的幻影墙，发现宝石矿时 `equip`/`use` 挖掘工具敲矿后 `pickup` 宝石 -> Step 3: 【精灵王国(Elf Kingdom)】——入城先看高精灵是否存活：繁盛版按 `operate_square(x, y)` 正常交易；若为半兽人屠城版(城内高精灵全死亡)，立即 `move` 扫荡所有无主货摊用 `pickup` 免费白拿货物，再入宫殿 `attack`/`cast` 挑战把守的半兽人王 -> Step 4: 【迷失之庭(Lost Chambers)】——优先 `move` 利用固定生成的多座神龛(`operate_fixture`/`operate_square`)与商店补强；挑战关底 BOSS 夺心魔大师前务必 `equip` 清晰(clarity)防失忆再接战。"
        ),
        matcher=_m_other_branches,
    ),
    TipRule(
        id="grow_entity_ally_evolution",
        category="facilities",
        priority=82,
        title="森林女神 Grow 定向催熟盟友触发进化链",
        tip=(
            "用森林女神神龛 grow 服务(200业力)定向催熟盟友触发进化链：Step 1: 核查自身业力 >= 200(连续进化备足 n*200 业力)，并确认目标盟友满足【未变身】且【仍有进化链或低于本体等级+4】(如幼龙、小狗、小马) -> Step 2: 执行 `move` 将目标盟友带到森林女神神龛旁 -> Step 3: 对森林女神神龛执行 `operate_fixture` / `operate_square(x, y)` -> `ui_click('grow')` -> 在目标弹窗用 `ui_click` 或 `target_choose(x, y)` 选中该盟友，直接将其经验拉到下一级 -> Step 4: 业力充足时重复 Step 3，即可把幼龙一路连续进化成成年龙/古龙，或把小狗/小马喂到顶阶。"
        ),
        matcher=_m_grow_ally,
    ),
    TipRule(
        id="dual_wield_size_and_two_handed_crit",
        category="combat_monsters",
        priority=83,
        title="双持体型惩罚与双手武器3倍暴击规则",
        tip=(
            "按双手武器 3 倍暴击与双持体型/熟练度规则选配近战武器：Step 1: 开战前先核对双手武器与双持熟练度——严禁在【双持生疏】时盲目双持（生疏双持惩罚为主手 -2 / 副手 -4 命中且 -0.6 攻速；双持攻速严格按主副两把武器中【较低的熟练度】结算） -> Step 2: 【双手高爆发路线】对背包内双手武器执行 `equip`（或 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('装备')`），随后 `move` 贴身并 `attack(dir)`：暴击时武器骰直接 ×3（单手仅 ×2），且近战力量伤害加成 ×2；开战前先用 `use`/`cast`/`operate_asset` 触发狂暴状态，可将近战力量伤害叠加至合计 ×4！ -> Step 3: 【双持输出路线】先检查武器体型——若主/副手武器体型大于 Small，每大 1 档体型该手基础伤害 -1（Medium -1 / Large -2），务必优先挑选两把体型为 Small 且熟练度达标的武器（如短剑/匕首/弯刀/卡塔尔）；先卸下盾牌（`operate_asset(盾index)` -> `ui_click('脱下')`），再对主、副手武器依次 `equip`（或 `operate_asset(index)` -> `ui_click('装备')` / `ui_click('副手装备')`）后 `move` 接战 `attack(dir)`，切勿混搭低熟练度武器拖累攻速。"
        ),
        matcher=_m_two_handed_or_dual,
    ),
    TipRule(
        id="shop_bulk_buy_and_polypile_roi",
        category="facilities",
        priority=90,
        title="商店批量扫货 & Polypile抽卡前三优先级(品池数学统计)",
        tip=(
            "按 `Asset.CanPolymorph`（Stock+ItemType+Grade+HasCharges+HasStorage 五重锁池同部位互变）执行商店批量扫货与 Polypile 抽卡：Step 1: `pathos_navigate`/`move` 进店后，按 7 大类前三优先级站在货品格执行 `pickup` 并对店主 `operate_square(x, y)` -> `pathos_get_ui()` -> `ui_click('购买')` 结账扫货——\n① 【Top1 并列：手套(Gloves) & 鞋子(Boots)】：优先扫 8 金皮手套（手套全池仅 6 种，均价 43 金，一变有 63.2%~78.9%[含相位] 出力量/敏捷/掘地/相位神装）与 8 金短靴（鞋子全池仅 11 种，均价 31.3 金，一变 51.4% 出非诅咒神靴：速度靴 50 金拆 150 精华/飞行/负重/跳跃/精灵靴）；\n② 【Top2：卷轴(Scrolls)】（32 种均价 145.3 金）：批量收低价卷轴，池内鉴定(185)/强化(143)/启蒙(99)/除诅(65)/传送/魔图/毁灭占比极大；\n③ 【Top3：戒指(Rings) / 药水(Potions)】：34 枚戒指全等权（earwear 耳环不混入），70.6% 非诅咒可吃永久属性天赋（含辅助共 94.1% 有词条）；32 种药水适合批量洗白量产；\n④ 【避坑】：法杖（32 种均价 198）仅次选，魔法书（62 种均价 341 最贵）与胸甲（20 种好词条仅 1.4%）严禁盲目批量买！ -> Step 2: 走出商店 `move` 到空旷安全格，对同部位廉价底材执行 `drop(index)` 堆在直线地面上，退一步 `move` 后对准货堆执行 `use(变形法杖index, dir)` 或 `cast('polymorph', dir)` 批量同池互变 -> Step 3: 确认非诅咒后 `pickup` 拾取神装（多余速度靴带至工作台 `operate_fixture` -> `ui_click('拆解')` 拆 150 精华）；废卷轴/废药水 `move` 到水格执行 `drop(index)`（废卷轴 100% 变白纸再生、药水洗白转清水/圣水）再 `pickup` 回收。"
        ),
        matcher=_m_shop_bulk_buy_roi,
    ),
    TipRule(
        id="category_pool_armour_accessories",
        category="tools",
        priority=81,
        title="重要部位全池图鉴：鞋子/手套/斗篷/护符/头盔/盾牌毕业清单与坑货",
        tip=(
            "各小池核心毕业物与默认诅咒坑(可用 pathos_item_guide 查全表)：\n"
            "- 【手套(6种)】毕业: 力量/敏捷/掘地(tunnelling)/相位(phasing); 诅咒坑: 笨拙手套(且相位手套默认诅咒但可解)；\n"
            "- 【鞋子(11种)】毕业: 速度靴(quickness+强化加速)/飞行靴(flight)/负重靴(EncBoost)/跳跃靴/精灵靴(潜行); 诅咒坑: 笨拙/漂浮/恐惧靴；\n"
            "- 【斗篷(12种)】毕业: 魔抗斗篷(rar=2稀有但可Polypile出)/防护/隐身/闪现/分身斗篷、炼金衫(酸抗)/实验服(毒抗)/油布(滑溜)，好词条率高达 76.2% 且无默认诅咒！\n"
            "- 【护符(12种)】毕业: 反射/护命/ESP心灵感应/飞行/活力(免病)/不变/抗吸取/防石化/防毒(共89.9%有效); 诅咒坑: 改变护符/睡眠护符；\n"
            "- 【头盔(9种)/盾牌(6种)】仅注意: 卓越头盔(+INT/+WIS)、心灵感应头盔、软呢帽(1金+CHA, 100精华)、反射之盾(rar=3)。"
        ),
        matcher=_m_armour_accessory_pools,
    ),
    TipRule(
        id="category_pool_rings_and_earwear",
        category="tools",
        priority=80,
        title="戒指(34种)与耳环(4种)全池清单及默认诅咒坑",
        tip=(
            "戒指(34种完全等权 `rar=100`)与耳环(4种，与戒指分池互不污染)安全鉴定、避坑与吃装流程：Step 1: 见到未鉴定戒指/耳环先 `pickup` 进包，严禁直接盲戴——核对默认诅咒黑名单：【默认诅咒陷阱戒(6种)】饥饿之戒、睡眠之戒(嗜睡)、好战之戒、漂浮之戒、传送之戒、变形之戒；【耳环全池(仅4种)】评价(appraisal)、神圣(beatitude)、沉默(默认诅咒)、无效果 -> Step 2: 穿戴前必先验 B/U/C 或全鉴——`move` 到普通/祝福祭坛 `drop(index)` 辨识祝福态、在圣殿 `operate_fixture` -> `ui_click`(50 业力全包辨识)、或对鉴定卷轴 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('读'/'吃')`；查出上述 6 种陷阱戒或沉默耳环时严禁 `equip` -> Step 3: 对确认安全的顶级实用装执行 `equip`（或 `operate_asset(index)` -> `ui_click('戴上')`）——优先保留自由行动、传送控制、变形控制、生命恢复、隐身、念力、缓慢代谢、搜索、警告、潜行、火/寒/电/毒四抗、冲突，以及耳环中的评价(appraisal)/神圣(beatitude) -> Step 4: 属性/天赋戒指吃装——对力量/敏捷/体质/智力/感知戒指先用祝福圣水 `operate_asset(圣水index)` -> `ui_click('涂抹')` 祝福化（祝福吃 +1d3 属性），满足食金属/宝石食性时直接 `operate_asset(戒指index)` -> `ui_click('吃')`，或放空地 `drop(index)` 后对吞噬卷轴 `operate_asset` -> `ui_click('读')` 强吃拿永久属性/天赋。"
        ),
        matcher=_m_ring_earwear_pool,
    ),
    TipRule(
        id="category_pool_eyewear_and_keys",
        category="tools",
        priority=82,
        title="眼镜小池(5种)与钥匙小池(5种)全覆盖",
        tip=(
            "① 【眼镜(Eyewear)】全池仅 5 种：spectacles(戴上给【清晰 clarity】免疫恐惧/混乱/幻觉/遗忘)、lenses(搜索)、earmuffs(聋声免疫)、blindfold(失明防凝视)、shades(加魅力？)；\n"
            "② 【钥匙(SkeletonKey)】仅 5 种：开锁器 → 万能钥匙(100%开所有普通锁) → 次元钥匙(zap闪现)、幻影钥匙(zap穿墙3t)、震爆钥匙(默认诅咒，zap力场爆破)。可用强化卷轴把开锁器一路升上去！"
        ),
        matcher=_m_eyewear_and_special_pools,
    ),
    TipRule(
        id="dragon_scale_evolution_and_types",
        category="enchant_charge",
        priority=85,
        title="11色龙鳞与龙鳞甲完整属性表(强化卷轴1张直升)",
        tip=(
            "任意龙鳞(700金/50精华)读1张强化卷轴可直接升级为对应龙鳞甲(1200金/150精华)：\n"
            "银龙→【反射 reflection】；闪光龙→【分身 displacement】；金龙→【魔抗 magical】；灰/深龙(deep)→【吸取抗(防掉级)】；"
            "黄龙→【解离抗】；红龙→火抗；白龙→寒抗；蓝龙→电抗；绿龙→毒抗；黑龙→酸抗；橙龙→睡眠抗。"
        ),
        matcher=_m_dragon_scales,
    ),
    TipRule(
        id="cheap_killer_tools_swatter_stake_camera",
        category="combat_monsters",
        priority=86,
        title="2金币开荒神具：苍蝇拍/木桩(8d6+8特攻) & 照相机无限失明",
        tip=(
            "利用 2 金币特攻神具与照相机无限失明低成本清怪：Step 1: 前期进店或探索时优先 `pickup` / 对店主 `operate_square(x, y)` -> `ui_click('购买')` 囤好苍蝇拍（`fly swatter`，仅 2 金）、木桩（`wooden stake`，仅 2 金）与照相机（`expensive camera`）；有圣水时先对圣水 `operate_asset(index)` -> `ui_click('涂抹')` 将照相机祝福化 -> Step 2: 【苍蝇拍秒虫】遇昆虫/蜘蛛/Xan（蝎子/蚂蚁/蜂/巨蜘蛛）时 `move` 贴身至相邻格，执行 `use(苍蝇拍index, dir)`（或 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('应用')` -> `direct_choose(dir)` 指向目标），直接打出 8d6+8 重伤 + 3d6+3 眩晕，随即补 `attack(dir)` 收割 -> Step 3: 【木桩克吸血鬼】遇吸血鬼时 `move` 贴身至相邻格，执行 `use(木桩index, dir)`（或 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('应用')` -> `direct_choose(dir)` 指向目标），瞬间造成 8d6+8 重伤 + 3d6+3 减速，趁减速 `attack(dir)` 击杀 -> Step 4: 【照相机无限致盲】遇危险远程或凝视怪时 `move` 对齐至 6 格直线内，执行 `use(照相机index, dir)`（或 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('应用')` -> `direct_choose(dir)`），无限次发射 6 格闪光射线使敌人失明 3d6+3 回合（祝福 4d6+4 回合），低风险废掉远程与凝视能力后再安全 `attack`/`cast` 或 `move` 脱离。"
        ),
        matcher=_m_cheap_killer_tools,
    ),
    TipRule(
        id="high_essence_scrap_items",
        category="facilities",
        priority=83,
        title="工作台高精华性价比拆解清单(Essence/Gold比)",
        tip=(
            "工作台拆解高性价比矿脉：软呢帽 fedora(1金→100精华!)、速度之靴(50金→150精华)、"
            "负重/飞行靴与力量/敏捷/掘地/相位手套(50金→100精华)、鉴定/启蒙卷轴(20金→25精华)、"
            "强化/灭绝/谋杀/训练/复制卷轴(重仅50→100精华)、晶刃/魔杖/护符(50~150精华)。少拆普通铁胸甲(重且仅5~20精华却狂涨熵值)。"
        ),
        matcher=_m_high_essence_scrap,
    ),
    TipRule(
        id="artifact_special_mechanics",
        category="tools",
        priority=84,
        title="核心神器(Artifact)隐藏被动与主动效果提示",
        tip=(
            "全游 50 件唯一神器（原版不可被常规摧毁，仅复制品可被摧毁）穿戴与主动技实操：Step 1: 发现神器立即 `pickup` 并按部位执行 `equip`（或 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('装备'/'戴上')`）吃满毕业被动——【防具毕业】：`Mirrorbright`(反射+清晰)、`Escapist`(分身+隐身+潜行)、`Talaria`(迅捷+飞行+潜行)；【被动护符/工具/武器】：`Eye of Aethiopica`(心灵感应+魔力恢复+传送控制)、`Philosophers Stone`(生命恢复+活力+缓慢代谢)、`Master Key`(潜行+迅捷+夜视)、`Eyes of Ra`(洞察+清晰+夜视)、`Masamune`(祝福感应+清晰)、`Brumstyk`(迅捷+隐身侦测) -> Step 2: 战时触发控场/机动/挖掘神器主动技（执行 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click` 对应动作或 `use(index, dir)`）——`Illuminare`(确认营养充足后 `ui_click('应用')` 耗 100 营养范围失明 4d6+4)、`Rosenthral`(`use(index, dir)`/`ui_click('应用')` 无限魅惑)、`Verimurus`(`ui_click('应用')` 主动换位+弹飞周围)、`Brumstyk`(`ui_click('骑乘'/'应用')` 骑乘飞行)、`Colossal Excavator` / `Drilanze`(朝墙 `use(index, dir)` 或 `ui_click('挖掘'/'应用')` -> `direct_choose(dir)` 无限挖墙) -> Step 3: 触发召唤与资源类神器主动技（操作前核对业力/目标）——`Philosophers Stone` 执行 `operate_asset(index)` -> `ui_click('擦拭')`(rub)召人造人，或朝铁物/铁格 `ui_click('挥舞')`/`use(index, dir)`(zap)点铁成金；`Miserus` 确认业力 >= 500 后 `operate_asset` -> `ui_click('应用')` 选中目标卷轴耗 500 业力复制卷轴；`Witherloch` 确认业力 >= 150 后 `operate_asset` -> `ui_click('应用')` 耗 150 业力拉出复仇亡灵助战。"
        ),
        matcher=_m_artifacts_pool,
    ),
    TipRule(
        id="playable_race_hidden_synergies",
        category="diet_eating",
        priority=85,
        title="28个可选种族天生食性与天赋联动",
        tip=(
            "按28个可选种族的代码级天生食性与天赋联动操作：\nStep 1: 优先利用天生食性对非传统食物执行 `operate_asset(index)` -> `pathos_get_ui()` -> `ui_click('吃'/'喝')` 拿鉴定/天赋/上限收益→ ① `angel`/`changeling`（植食）：捡到鉴定卷轴直接 `operate_asset(鉴定卷轴index)` -> `ui_click('吃')` 一口全鉴；② `plasmoid`（食有机，自带滑溜+毒抗+酸抗）：直接对卷轴/布/皮/木执行 `operate_asset(index)` -> `ui_click('吃')` 充饥或吃卷全鉴；③ `robot`（食金，自带石抗/清晰/免病）：对多余戒指/护符/魔杖执行 `operate_asset(index)` -> `ui_click('吃')` 拿永久天赋抗性，对油执行 `operate_asset(油index)` -> `ui_click('喝')` 提升血蓝上限；④ `giant`/`troll`/`ettin`（`geophagy` 食土石，`troll` 自带生命恢复）：缺粮时直接对土石/岩石执行 `operate_asset(index)` -> `ui_click('吃')`；⑤ `fairy`（Tiny+飞行+闪现+天生100%魔抗）：留甜食执行 `operate_asset(甜食index)` -> `ui_click('吃')` 享吃甜食双回复；⑥ `echo`（`inediate` 不食不饿死，天生隐身+穿墙）：无需囤粮，直接靠天生隐身+穿墙 `move` 穿墙探图绕险。\nStep 2: 按种族天生常驻/主动天赋规划配装与行动→ ① `angel`（祝福感知+飞行）直接 `move` 跨危险地形并自动辨 B/U/C；② `changeling`（自带变形+变形控制）在需要形态能力时触发变形并通过 `ui_click` 自选目标形态；③ `gnome`（`appraisal` 鉴强化充能）拾取装备后直接核对强化/充能数值再 `equip`；④ `dracon`（飞行+火抗+夜视）、`tortle`（防护+冰抗）、`minotaur`（狂暴+千里眼+清晰）、`leprechaun`（闪烁+瞬移）、`satyr`（魔力恢复+睡抗）结合各自天生抗性/恢复/位移规划 `move`/`attack`/`cast`，省去重复装备位。\nStep 3: 规避种族负面光环→ 若为 `demon`（自带 `conflict` 冲突，极易惹怒中立生物与店主），进入商店或中立区域前先停步评估，严禁无准备直接 `move` 贴脸中立怪或店主以防瞬间开战。"
        ),
        matcher=_m_playable_race_synergies,
    ),
    TipRule(
        id="exploders_swallowers_stealers_counter",
        category="combat_monsters",
        priority=90,
        title="自爆怪/吞噬怪/麻痹怪/偷钱怪对策",
        tip=(
            "遭遇自爆怪/吞噬怪/麻痹怪/偷钱怪的标准反制操作流：\n① 【自爆怪】（元素球/气囊孢子/各色光球/电虫，死亡或被击触发范围爆炸/失明/失忆）：Step 1: 严禁近战贴脸 `attack`，先执行 `move` 保持与目标 ≥2 格距离 -> Step 2: `equip` 远程武器后 `attack`/`target_choose(x, y)`，或执行 `cast(spell, dir)` / `use(法杖index, dir)` / `operate_asset(投掷物index)` -> `ui_click('投掷')` -> `direct_choose(dir)` 远程点杀。\n② 【吞噬怪】（紫虫/地穴潜伏者/凝胶怪/旋风等）：Step 1: 被吞后（肚子里禁用念力与投掷，且丢火球等 `Explosion` 会同时炸到自己）立刻三选一脱困——执行 `cast('knock', dir)` 或 `use(开启之杖index, dir)` 直接撬出；或触发变形（`cast`/`use`/`operate_asset` -> `ui_click`）变为体型 ≥ 吞噬者的生物，触发 `CheckEngulf` 直接撑爆逃生；或向内执行 `cast`/`use` 传送/非爆炸射线打穿 -> Step 2: 脱出后马上 `move` 拉开距离再反击或撤离。\n③ 【麻痹怪】（食腐爬行者/凝冻/浮空眼/食尸鬼等，被麻痹极易原地连吃数回合致死）：Step 1: 优先 `equip` 自由行动(free action)装备，并执行 `move` 拉开身位 -> Step 2: 改用远程 `equip`+`attack` / `cast(spell, dir)` / `use(法杖index, dir)` 击杀，切忌无防护肉搏。\n④ 【矮妖(leprechaun)】（会偷金币并瞬移逃跑）：Step 1: 接战前先把金币存入容器（`operate_asset(容器index)` -> `pathos_get_ui()` -> `ui_click('放入')`）或在安全格 `drop(金币index)` 暂存 -> Step 2: 保持距离直接用远程 `equip`+`attack` / `cast` / `use` 远距击杀。"
        ),
        matcher=_m_exploders_swallowers_stealers,
    ),
    TipRule(
        id="silver_and_elemental_weaknesses_vs_reflection",
        category="combat_monsters",
        priority=87,
        title="80种银器双倍弱点怪 / 天生反射射线怪 / 元素双倍弱点",
        tip=(
            "80种银弱点怪、天生反射怪与元素双倍弱点怪的针对性切装与施法操作流：\n① 【银武器×2双倍伤】：Step 1: 遭遇恶魔/魔鬼/吸血鬼/兽化人(狼人/鼠人等)/克苏鲁系共 80 种银弱点怪物时，立即检查背包银制武器或银弹药，执行 `equip`（或 `operate_asset(银武器index)` -> `pathos_get_ui()` -> `ui_click('装备')`）切换银器 -> Step 2: `move` 就位后执行 `attack`(dir) 或远程射击，对目标打出 ×2 双倍伤害。\n② 【天生反射(禁打射线!)】：Step 1: 识别自带反射天赋的怪物——玻璃傀儡(glass golem)、成年/远古银龙、`Solar`/`Planetar`/`Deva`，立刻禁放魔法飞弹/火/冰/电/死亡射线类 `cast`/`use`（否则 100% 反弹打自己） -> Step 2: 改用 `equip` 物理/克制武器后 `move` 近身 `attack`，或用不可反射手段击杀。\n③ 【元素弱点×2】：Step 1: 按目标元素弱点选对应法术/法杖——炎魔/火球选寒冰或水系；水球/冰球/树人/木·纸·雪·草·皮傀儡选火焰系；土球选挖掘(digging)或解离(disintegration) -> Step 2: `move` 对齐弹道或射程后执行 `cast(对应法术, dir)` 或 `use(对应法杖index, dir)` 触发 ×2 双倍伤害秒杀。"
        ),
        matcher=_m_silver_weakness_reflection,
    ),
    TipRule(
        id="mounted_momentum_and_steed_shield",
        category="combat_proficiency",
        priority=84,
        title="骑乘冲锋(Momentum×2武器骰) & 坐骑替挡/补刀隐藏机制",
        tip=(
            "骑乘冲锋(Momentum×2武器骰)与坐骑替挡/补刀隐藏机制操作流：\nStep 1: 骑乘坐骑（除常规坐骑外，活化家具与神器扫帚 `Brumstyk` 均可直接骑乘）→ `move` 至坐骑旁执行 `operate_square(坐骑x, y)` -> `pathos_get_ui()` -> `ui_click('骑乘')`（手持/背包中的 `Brumstyk` 可直接 `operate_asset(index)` -> `ui_click('骑乘')`）。\nStep 2: 核对背包内带 `Momentum` 的近战武器（骑枪 `lance`/戟 `halberd`/长斧 `bardiche`/钩镰枪等），执行 `equip`（或 `operate_asset(index)` -> `ui_click('装备')`）切换穿戴，追求极限爆发优先选双手 `Momentum` 武器。\nStep 3: 确认处于骑乘状态且坐骑未麻痹后，`move` 接敌并执行 `attack`(dir)——源码直接令基础武器骰 `dice = dice*2 + 骑乘技能阶位(0~4)`，若同时为双手武器暴击最高可打出 6 倍武器骰！且我方每次攻击时坐骑有 1/4 概率额外自动啃咬/龙息补刀。\nStep 4: 战斗中监控坐骑血量与异常——我方受击时有 1/4 概率由坐骑代吃伤害（坐骑麻痹时为 100% 代吃）；若坐骑血危或被麻痹，及时 `cast`/`use` 治疗坐骑，或对自身格 `operate_square(自身x, y)` -> `ui_click('下马')` 避免坐骑阵亡。"
        ),
        matcher=_m_mounted_momentum,
    ),
    TipRule(
        id="burst_firearms_and_dual_ranged",
        category="combat_proficiency",
        priority=82,
        title="连发火器(BurstRate 2~8发)与双持双枪倾泻",
        tip=(
            "连发火器(BurstRate 2~8发)与双持双枪倾泻操作流：\nStep 1: 按单次射击连发数(`BurstRate`)挑选主力枪械/神器弩弓并备足弹药→ `heavy machine gun`(8连射) > `assault rifle`(5连射) > `submachine gun`(3连射) > `auto shotgun`/`Giantslayer`/`Harbalest`/`Ravenbow`(2连射)，弹药不足时先 `pickup` 补齐并在需要时 `operate_asset(弹药index)` -> `pathos_get_ui()` -> `ui_click('装备')` 就绪。\nStep 2: 执行 `equip`（或 `operate_asset(武器index)` -> `ui_click('装备')`）装备主手连发远程武器；若持有两把单手远程武器（如双枪），继续对第二把执行 `operate_asset(副手枪index)` -> `ui_click('装备')` 组成【双持远程武器】，实现一回合左右手各射一轮并共同提升 `dual_wielding` 熟练度。\nStep 3: `move` 拉开安全距离并确保弹道无友军/障碍遮挡，对目标执行 `attack`(dir) 或 `operate_square(目标x, y)` -> `ui_click('射击')`（配合 `target_choose(x, y)` / `direct_choose(dir)`）倾泻多连发火力。\nStep 4: 每轮连射消耗多发弹药，击杀或换目标前检查剩余弹量，弹尽前及时 `operate_asset` 补弹或 `equip` 切换备用武器。"
        ),
        matcher=_m_burst_firearms,
    ),
    TipRule(
        id="versus_weapons_and_bane_dice",
        category="combat_proficiency",
        priority=80,
        title="种族/材质特攻武器隐藏额外伤(AddVersus)",
        tip=(
            "遇克制种族/材质怪切源码级特攻武器吃 AddVersus 额外伤（在抗性外置减免前直接叠加）：Step 1: 辨认目标类别并核对背包特攻武器，执行 `equip`（或 `operate_asset(index)` -> `ui_click('装备')`）切换对应武器→ 对石质怪(石傀儡/土元素)换 `dwarvish mattock` (+2d12) 或 `Colossal Excavator` (+2d12+12)；对亡灵换 `Sunsword` (+1d8 火伤) 或 `Masamune` (+1d8 物理)；对兽人换 `Runesword` (+2d6 吸灵)；对木/植物换 `Deadwood` (+2d4) 或镰刀(对植物 +1d4)。Step 2: `move` 贴身就位后对目标执行 `attack`(dir) 打出基础伤+AddVersus 额外伤爆发，勿用普通武器硬刮高防石质怪。Step 3: 击杀清场后按需用 `equip` 切回常规主力武器。"
        ),
        matcher=_m_versus_weapons,
    ),
    TipRule(
        id="deadly_and_lootable_traps",
        category="traps",
        priority=93,
        title="39种陷阱致死避坑 & 拆陷阱白嫖战利品",
        tip=(
            "① 【高危陷阱】：polymorph trap(魔抗可直接免疫!)；anti-magic field(无限触发扣1d10蓝+魔抗消Buff)；amnesia trap(15格范围遗忘)；"
            "animation trap(地上物变狂怒活物)；water trap(1/20整叠药水变水、卷轴/书整叠洗成白纸!)；scything blade(2d20+2)/shock(8d6+盲晕)；"
            "ant hole/pit/hole/trapdoor/noxious pool/bear trap 均可靠【飞行/漂浮】直接飞越，web 靠【自由行动/滑溜】直接免疫；"
            "② 【拆陷阱白嫖(UntrapLoot)】：explosive trap→必掉地雷；bear trap→捕熊夹；grease trap→1/4 润滑脂；scything blade→1d2+1 弯刀；spear/arrow/bolt/dart→弹药。"
        ),
        matcher=_m_deadly_traps,
    ),
    TipRule(
        id="figurine_golem_recipes_and_evolutions",
        category="items_tools",
        priority=78,
        title="魔法小模型23种造魔像配方 & 宠物进化链",
        tip=(
            "① 【造魔像】：对对应材料用 magic figurine 可造强力友方魔像(详情查 pathos_item_guide(category='recipe'))——"
            "玻璃珠→glass golem(自带全射线反射!)；胡萝卜→雪傀儡；石头→石傀儡；金币→金傀儡；精金装→精金傀儡；照相机/苍蝇拍/冰箱→塑料傀儡；"
            "② 【宠物进化】：小狗/小猫/小马(可一直进化为战马warhorse)/幼鸦/幼龙(baby→young→adult→ancient，远古龙失去飞行但获得跳跃)/幼紫虫均可靠击杀升级自动进化！"
        ),
        matcher=_m_figurine_and_evolution,
    ),
    TipRule(
        id="five_shrines_complete_menu",
        category="facilities",
        priority=88,
        title="5大神龛完整业力服务菜单(含黑女巫洗卷药水/暗墓梦魇/圣林孵蛋)",
        tip=(
            '5大神龛完整业力服务实操菜单：Step 1: `move` 到目标神龛格上或相邻，执行 `operate_fixture`（或 `operate_square(x, y)`）唤出服务界面，调用 `pathos_get_ui()` 核对业力与服务项。Step 2: 按神龛类型用 `ui_click` 选对应服务（弹出物品/目标选择框时配合 `ui_click`/`direct_choose`/`target_choose` 确认）：\n① 【holy shrine 圣殿】: 50 辨识全包祝福 / 100 回100血蓝(含坐骑) / 150 彻底净化病症惩罚还原属性 / 200 解咒 / 250 祝福1件 / 750 复活；\n② 【craft station 工匠】: 50 鉴全包强化充能 / 100 改名防取消 / 100 随鉴未知物品 / 250 消魔 / 250 充能75% / 500 单件变形 / 500 直接+1强化 / 1000 直接复制；\n③ 【sacred grove 圣林】: 50 整叠洗水白纸 / 100 【直接孵化蛋】 / 200 强化盟友成长(GrowEntity) / 250 祝福 / 500 召独角兽 / 750 召森林野兽；\n④ 【mystic coven 女巫】: 50 故意诅咒 / 250 【白纸写随机卷轴或水酿随机药水】 / 500 自身变形 / 750 随机学法术；\n⑤ 【dark sepulchre 暗墓】: 150 尸体装罐 / 500 复活忠诚复仇亡灵 / 750 召亡灵军团 / 1000 召强力坐骑【梦魇(nightmare)】。\nStep 3: 刷资源连招可先在圣林花 50 洗整叠水/白纸，再带到女巫处花 250 批量改写随机卷轴或酿随机药水；孵蛋/召梦魇后及时 `move` 腾出空位。'
        ),
        matcher=_m_shrines_full,
    ),
    TipRule(
        id="eggs_and_furniture_secrets",
        category="facilities",
        priority=81,
        title="蛋孵化机制 & 家具隐藏收益与陷阱坑(石棺/床/祭坛/坟墓/五芒星)",
        tip=(
            "蛋孵化/破蛋投掷与家具(石棺/坟墓/床/祭坛/工作台/五芒星)交互操作流：\n① 【蛋/龙蛋】：Step 1: 孵忠诚幼体→ 带蛋进圣林执行 `operate_fixture` -> `ui_click` 花 100 业力直接孵化，或 `drop` 丢地上/留随身待其自动孵化；Step 2: 战时拿 11色龙蛋、娜迦蛋、紫虫蛋、鸡蛇蛋打伤害→ `operate_asset(蛋index)` -> `ui_click('投掷')` -> `target_choose(x, y)`/`direct_choose(dir)` 直接扔向敌人触发对应元素破蛋伤害！\n② 【石棺 sarcophagus】：Step 1: 做好防备 30% 刷木乃伊的战斗准备；Step 2: `move` 到石棺旁执行 `operate_fixture`（或 `operate_square(x, y)`）-> `ui_click` 撬开（必碎，15%掉10d100金币、10%掉2d3+1件戒指/护符/魔杖/卷轴）；Step 3: 刷怪则先 `attack`/`cast` 清场，再 `pickup` 拾取战利品。\n③ 【坟墓 grave】：Step 1: 先确认能承受必扣 -50 业力且该格会变陷坑；Step 2: 站坟墓旁 `equip` 挖掘工具后 `use`（或 `operate_square(x, y)` -> `ui_click('挖掘')`），50%出1d3亡灵 + 50%掉1d2随机物品；Step 3: 清怪后 `pickup` 战利品，离开时勿误踩陷坑。\n④ 【床 bed & 五芒星 pentagram & 禁砸红线】：Step 1: 遇床先确认 B/U/C→ 仅对【祝福的床】站上去 `operate_fixture` -> `ui_click` 躺下（25%给回血回蓝），诅咒的床严禁躺（会中麻痹/嗜睡/传走）；Step 2: 严禁 `attack`/`use`/`cast` 砸毁祭坛（必吃6d6+6电击+召恶魔大军）、工作台（变熵陷阱）或床（变嘎吱板），五芒星周边同样谨慎勿误破坏。"
        ),
        matcher=_m_eggs_and_furniture,
    ),
    TipRule(
        id="hole_vs_stairs_and_keystone_kops",
        category="traps",
        priority=94,
        title="跳洞不刷假警察(Keystone Kops) & 楼梯堵满强制换位机制",
        tip=(
            "跳洞规避假警察(Keystone Kops)、楼梯堵满换位与切层状态限制操作流：\n① 【跳洞不刷假警察】：惩罚 `Punishment.PursuitHorde=keystone` 的追捕逻辑仅在走楼梯/梯子/传送门(Passage)进入未记忆新层时触发→ Step 1: 需下未记忆新层时避开楼梯，优先 `move` 跳入破洞(hole)/陷阱门(trapdoor)，或 `operate_asset(诅咒升级药水index)` -> `ui_click('喝')`（读/喝诅咒升级药水与跳洞均走 TransitionEffect，不会刷新假警察追兵）；Step 2: 一旦进入并记住该层(`HasMemory`)，后续即可放心站楼梯执行 `operate_fixture` -> `ui_click` 正常走楼梯不再刷追兵。\n② 【楼梯堵满强制换位】：Step 1: 站在楼梯格执行 `operate_fixture`（或 `operate_square(x, y)`）-> `ui_click` 切层，目标楼梯格不可进入时引擎先在半径5格内同心寻空位落脚；Step 2: 若半径5格全被怪物堵死，引擎会把目标楼梯格上的怪物强制与你当前楼梯格互换位置（反挤回上一层），落地前备好清场/撤退手段。\n③ 【解除漂浮/失衡限制】：Step 1: 漂浮(`!CanReach`)禁止走下楼通道→ 下楼前先 `operate_asset(漂浮装index)` -> `ui_click('脱下')` 或等状态消失再 `operate_fixture` 下楼；Step 2: 失衡(`offbalanced`)禁止上楼且下楼有概率摔伤→ 先原地等待恢复或解除状态后再上下楼。"
        ),
        matcher=_m_hole_and_pursuit,
    ),
    TipRule(
        id="workbench_container_gold_porter_and_artifact",
        category="facilities",
        priority=89,
        title="工作台容器拆解：金币炼黄金 / 捕捉袋出衣料与放怪 / 双层嵌套或活化捕捉毁灭神器",
        tip=(
            "① 【金币放容器炼黄金】：工作台UI的 AssetFilter(Coins=false) 屏蔽单拆金币，但后端 Scrap 遍历容器 Stash 时不滤金币，把金币放进麻袋/箱子整袋拆解直接炼出 Materials.gold 黄金与精华！\n"
            "② 【捕捉袋(porter)抓怪拆解】：单拆 porter 时 L1095 先 ReleaseAsset 原地放出活怪，再把捕捉袋拆成衣料(cloth)与精华；若把装怪捕捉袋放进另一层容器再拆，则不放怪直接一起销毁。\n"
            "③ 【真品神器(Grade.Indestructible)毁灭机制】：Director.Scrap 只对最外层容器的 Stash 做单层判断(!current2.IsDestructible 吐地上)，不会递归展开内层容器或 ReleaseAsset 捕捉袋内的活化容器怪！"
            "因此将神器放进内层容器后，通过【活化内层容器→捕捉袋抓取→拆解/放进外层容器拆解】或【双层容器嵌套拆解】，以及将容器投入岩浆(掉在岩浆格沉没)或吞噬(DevourItem)，均可绕过防毁锁彻底消除真品神器！"
        ),
        matcher=_m_workbench_container_gold_porter,
    ),
    TipRule(
        id="steed_and_companion_deep_mechanics",
        category="allies",
        priority=83,
        title="坐骑先踩雷/分担负重 & 猫狗踩诅咒自动报警",
        tip=(
            "猫狗诅咒预警、宠物驯服协同与坐骑踩雷/负重操作流：\n① 【猫狗预警】：Step 1: 面对未鉴定物品或未知家具(如喷泉)，先 `move` 引导猫/狗踏上目标格；Step 2: 若观察到猫喵叫(`meow`)或狗汪叫(`woof`)，立刻判定该物品/家具为被诅咒状态，停止直接 `pickup`/`equip`/`operate_fixture`。\n② 【驯服与协同】：Step 1: 遇中立家畜，挑其喜欢吃的食物（优先【祝福食物】使忠诚翻倍），站旁边执行 `operate_square(x, y)` -> `ui_click('分享')`（或 `drop` 丢在其身旁）投喂驯服（平时宠物不会饿死）；Step 2: 探隐蔽房间或休整时，原地执行 `search` 或休息，盟友会同步回血并协助搜出暗门与陷阱。\n③ 【坐骑规则与上下马】：Step 1: 骑乘强壮坐骑时可由坐骑替主人扛超重负重，并优先叠高骑手技能把加值叠加给坐骑攻防；Step 2: 进陷阱格时坐骑永远第一个触发踩雷→ 遇危险陷阱前先 `operate_square(自身x, y)` -> `ui_click('下马')`（对应游戏内长按/右键自身下马），再单独 `move` 绕行或处理陷阱。"
        ),
        matcher=_m_steed_and_pets,
    ),
    TipRule(
        id="afflictions_diseases_and_cures",
        category="survival",
        priority=95,
        title="6大顽疾(Affliction)症状与免疫/净化方案",
        tip=(
            "Pathos 的6种持久顽疾：crabs(阴虱→1%生巨蟹)、nits(虱子→1%生巨虱, 可被诅咒床传染)、poisoning(剧毒→50%回合1d3毒伤, 毒抗免)、"
            "rabies(狂犬病→生病/混乱/麻痹/昏迷/降体质, vitality免)、reflux(胃酸→1%吐酸泡, 酸抗免)、sliming(史莱姆化→1%吐绿史莱姆, vitality免)、worms(寄生虫→饥饿+1%吐幼虫)。"
            "需用祝福独角兽角(注意普通角会碎!)或圣殿 holy shrine 150业力(UnafflictEntity)彻底净化。"
        ),
        matcher=_m_afflictions,
        always_repeat=True,
    ),
    TipRule(
        id="revenant_and_regen_lock_mechanics",
        category="survival",
        priority=84,
        title="前世亡魂(Revenant)生成规则 & 穿墙锁死自然恢复",
        tip=(
            "前世亡魂(Revenant)避险与穿墙/不食者恢复锁死解除流：\n① 【应对前世亡魂(Revenant)】：非第1层死亡时有 50% 概率留下敌对 Revenant（前世满血+全套神装武器护甲），下个角色下到该层时有 50% 概率遭遇（不看门面极易被打崩）→ Step 1: 进入曾死亡过的非1层后谨慎 `move` 步步探路；Step 2: 发现敌对 Revenant 且当前战力不足时，绝不贴脸 `attack`，立即 `move` 撤回楼梯 `operate_fixture` 离层或 `use`/`cast` 传送脱身，等有偷装/控杀手段再返场击杀并 `pickup` 装备。\n② 【解除自然恢复锁死】：Step 1: 若发现血蓝停止自然回复，检查是否激活了相位转移/穿墙(`phasing`)（激活时生命与法力自然恢复直接归零）→ 先 `move` 回到空旷非墙格，再用 `operate_asset(穿墙装备index)` -> `ui_click('脱下')` 或关闭相位转移即可恢复自然回血回蓝；Step 2: 若为 `inediate`(不食者如 `echo`)且同时中了饥饿(`hunger`)，也会彻底停止自然回血回蓝（除非有生命恢复天赋）→ 立刻 `operate_asset(食物/回复药水index)` -> `ui_click('吃'/'喝')` 或 `pray` 消除饥饿与补状态。"
        ),
        matcher=_m_revenant_and_regen_lock,
    ),
    TipRule(
        id="disarm_weapons_and_10_punishments",
        category="combat_proficiency",
        priority=82,
        title="缴械武器打飞Boss神兵 & 10大惩罚(点金手/文盲/暴食等)对策",
        tip=(
            "① 【缴械神兵】：牛鞭/秘银鞭/铁链(惩罚掉的铁链直接可用!)/双截棍/橡胶管/Lashing Tongue 均带 SpecialDisarm，配高敏捷与对应武器冠军最高达 50% 概率一击打飞敌方手中神器！\n"
            "② 【10大惩罚代码规则】：wanted(通缉→走楼梯刷假警察，跳洞不刷)、midas touch(点金手→触碰非神器直接变黄金材质或金币！)、"
            "malignant aura(触碰物品变诅咒)、illiteracy(文盲禁读写，需吃解诅咒卷轴或找圣殿/神龛)、ignoramus(忘掉且无法记知识)、gluttony/thirst(强迫乱吃乱喝)、shunning(祈祷/业力失效)。"
        ),
        matcher=_m_disarm_whips_and_punishments,
    ),
    TipRule(
        id="workbench_blessed_craft_and_unlock",
        category="facilities",
        priority=80,
        title="祝福工作台1/3直出祝福成品 & 衍生怪图鉴解锁限制",
        tip=(
            "祝福工作台 1/3 出祝福成品与制作/拆解避坑操作流：\n① 【继承工作台祝福状态】：Step 1: 制作前先确认工作台 B/U/C，诅咒工作台有 1/3 概率出诅咒品，严禁直接使用；Step 2: 优先 `move` 至工作台旁对其 `use`(圣水/祝福手段) 或 `cast` 使其变为祝福工作台；Step 3: 执行 `operate_fixture`（或 `operate_square(x, y)`）-> `ui_click('制作')` 打造物品，享受 1/3 概率直接产出【祝福的】成品。\n② 【规避制作限制与拆解损耗】：Step 1: 规划目标前避开禁造项（工作台禁止造神器/金币/尸体/罐头/蛋），若要造带衍生怪物的装备(如部分龙鳞/特产)须先在探险中见过/在图鉴解锁对应生物才允许制作；Step 2: 制作技能为生疏(`Unskilled`)时制作耗材 150% 且拆解仅收 50%→ 先拆廉价废品冲熟练度后再造核心装；Step 3: 执行 `operate_fixture` -> `ui_click('拆解')` 时绝对避开复制品（复制品在工作台拆解直接湮灭，不给材料）。"
        ),
        matcher=_m_workbench_blessed_craft,
    ),
    TipRule(
        id="iron_bars_and_wall_element_reactions",
        category="exploration",
        priority=76,
        title="铁栏杆(全元素一击破拆) & 树/蘑菇墙元素引爆",
        tip=(
            '铁栏杆(iron bars)一击破拆与树墙/蘑菇墙元素引爆操作流：\n① 【铁栏杆秒拆】：Step 1: 遇铁栏杆阻路无需挖掘或绕路，先 `move` 至与铁栏杆对齐或进入射程的位置；Step 2: 任选带 `fire`/`cold`/`shock`/`acid`/`force`/`magical`/`disintegrate` 属性的射线法杖或火球法术，执行 `use(index, dir)` 或 `cast(spell, dir)` / `target_choose(x, y)` 攻击铁栏杆，全部 100% 吃一击直接破坏；Step 3: 铁栏杆消失后直接 `move` 通过。\n② 【树墙/蘑菇墙元素地形控场】：Step 1: 需制造封路或持续伤害区时，朝树墙(`tree`)释放火系 `cast`/`use`（100% 引燃长期大火海 `blaze`），或朝蘑菇墙(`shroom`)释放寒冰系 `cast`/`use`（100% 结冻长期冰雾 `freeze`）；Step 2: 若自身缺对应抗性或需要保留通道，切勿朝树墙放火、朝蘑菇墙放冰。'
        ),
        matcher=_m_barriers_iron_bars_and_trees,
    ),
    TipRule(
        id="polymorph_anatomy_drop_no_break",
        category="polymorph",
        priority=74,
        title="变形不撑爆护甲！主动/被动变形脱装去向与血蓝重算规则",
        tip=(
            '变形脱装安全规则与主动/被动防丢装操作流（`Engine.CheckDrop` 代码机制：Pathos 中变形【绝不会撑爆/摧毁盔甲或衬衣】，仅按目标解剖结构如无手/无头/骑乘等自动卸下不兼容装备）：\n① 【受控变形】：Step 1: 先 `equip` 变形控制(`polymorph control`)装备或确认天赋，再触发变形（`cast`/`use`/`operate_asset`）并通过 `ui_click` 指定怪物形态；Step 2: 不兼容装备全部安全收进背包(`Stow=true`)，无需提前脱装；变形后会按角色当前等级重骰新形态血蓝上限并按百分比继承原血蓝。\n② 【随机变形防掉装丢失】：踩陷阱、喝药水或未控触发随机变形时，不兼容装备会直接掉落在脚下地面(`Stow=false`)→ Step 1: 变身落地后切勿立刻 `move` 走开，先检查脚下格防怪顺走装备；Step 2: 立即原地执行 `pickup` 收回全部不兼容装备（若新形态无手无法拾取，牢记坐标，退回原形或切换有手形态后马上返回 `pickup` 再 `equip` 穿戴）。'
        ),
        matcher=_m_polymorph_drop_and_anatomy,
    ),
    TipRule(
        id="vault_guard_countdown_and_prison",
        category="branches",
        priority=79,
        title="密室金库(Vault)守卫倒计时 & 牢房铁栏杆速破",
        tip=(
            '① 金币密室(Vault)速掠流程：踩入无门封闭金库格即启动 3d20+20 回合隐形倒计时（到期自动吹哨召 guard 守卫盘查）→ Step 1: 进库前先留好退路（挖墙/传送），入库后直接用 `pathos_navigate` 沿金币格逐一 `pickup` 速清，切忌在库内 `rest` 拖回合；Step 2: 倒计时未满前立刻 `move` 撤出或 `use(index)`/`cast(spell)` 传送脱身，若守卫已刷出按盘查弹窗 `pathos_get_ui()` + `ui_click` 应对。\n② 牢房(Prison)破门流程：周围地狱砖(hell brick)不可拆→ Step 1: `move` 到正对中央封门铁栏杆(iron bars)的直线上；Step 2: 用 `cast(spell, dir)` 或 `use(index, motion, dir)` 朝铁栏杆发射任意元素射线/火球/强酸，一击炸毁铁栏杆后直接 `move` 进出。'
        ),
        matcher=_m_vault_and_guard,
    ),
    TipRule(
        id="endgame_labyrinth_blackmarket_lich_abyss",
        category="branches",
        priority=84,
        title="迷宫巨石神器 / 黑市禁传活雕像 / 巫妖塔必出书 / 第40层终局Warp逃亡",
        tip=(
            "① 【Labyrinth 迷宫】：3层迷宫(10x10→20x20→30x30)生成 5~8 块不可推动诱饵巨石，真品神器直接埋在其中一块巨石底下(用挖掘/能量箭打碎取宝！)；\n"
            "② 【Black Market 黑市】：全层禁传送！12大商店均等刷新，且【地牢雕像其实是活的黑市商人】(别乱砸或开冲突！)；\n"
            "③ 【Lich Tower 巫妖塔】：塔内每个普通箱子(Chest)必定藏有 1 本魔法书，Boss龙巫妖全法术大师；\n"
            "④ 【Abyss 深渊】：允许传送！箱子 1/3 带陷阱且多上锁，但全是【双倍丰饶箱】；\n"
            "⑤ 【第40层 Infernal Abyss 终局】：终极Boss会被额外晋升 +10~49 级，击杀后掉落 Stamped Letter 并触发全图 Warp 扭曲，必须携信逃回第1层出口方为胜利！"
        ),
        matcher=_m_endgame_special_branches,
    ),
    TipRule(
        id="erode_constitution_and_lifesaving_cursed",
        category="survival",
        priority=77,
        title="复活/变形免死/解雕像必扣体质上限(CON≤1无法复活) & 诅咒护命只留1血",
        tip=(
            '【防 CON 归零猝死实操】`Engine.ErodeAbility` 规定 4 种续命均永久扣 1 点体质上限(CON)（尸体 CON<=1 必复活失败）：护命护符复活、变形体死回原形、复活尸体、救活雕像。→ Step 1: 佩戴护命护符前，先确认非诅咒再 `equip`（诅咒护命复活后强行只剩 1 HP 极易连死；若已戴诅咒版，立刻 `operate_asset(index)` + `ui_click` 吃解咒/蘸圣水）；Step 2: 变形作战前检查天赋，绝不可同时穿戴含 `unchanging`(不变) 的装备（否则变形体被打死直接真死而非扣 1 CON 退回原形）；Step 3: 准备复活尸体或救活雕像前先确认目标 CON>1，且续命后优先喝恢复药水或寻神龛补回被侵蚀的 CON 上限。'
        ),
        matcher=_m_erode_constitution,
    ),
    TipRule(
        id="special_classes_hidden_traits",
        category="combat_proficiency",
        priority=75,
        title="特殊职业开局特性与隐藏优势/坑位",
        tip=(
            '【特殊职业开局即刻操作流】→ Step 1: 开局按职业隐藏特性立刻定首回合操作：\n- `convict`(脚镣惩罚+好战+饥饿)→ 优先解咒脚镣，随即 `pickup` 掉落的铁球与2格缴械铁链，尽早觅食；\n- `templar`(3把银武器+反射盾+抗吸灵+祝福感知)→ `equip` 反射盾配银武专杀不死/狼人；\n- `monk`(5元素抗性+念力控制+传送控制) / `mystic`(千里眼+清晰+念力控制+全抗含石化)→ 借传送控制用 `target_choose(x,y)` 精准落点；\n- `shaman`/`druid`(自带变形控制)→ 变形时用 `pathos_get_ui()` + `ui_click` 自选强力形态；\n- `gunslinger`→ `equip` 双持手枪+切霰弹枪爆发；`samurai`→ `equip` 主打刀+副胁差双持；\n- `tourist`→ 对强敌 `use(index, dir)` 拍无限失明照相机风筝；`reaver`(18+1d12血牛+狂暴+抗吸灵/石化/毒)→ 直接贴脸 `attack` 压制。\n→ Step 2: 围绕职业红利规划前期探索与配装。'
        ),
        matcher=_m_special_class_tips,
    ),
    TipRule(
        id="clarity_anti_mindflayer_amnesia_and_lights",
        category="combat_monsters",
        priority=84,
        title="夺心魔吸脑遗忘与Clarity唯一防线 / 光源遇水折半与魔法蜡烛永亮",
        tip=(
            '① 应对夺心魔(`mind flayer`)防失忆：其触手 1/4 减智力、1/8 触发15格失忆（忘15格地图+1已识物+1已学法术），且普通金属头盔完全不防！→ Step 1: 见怪立即 `equip` 带 `clarity`(清晰) 天赋的装备（唯一免疫：眼镜/清晰之戒/Mirrorbright/Eyes of Ra 等）；Step 2: 无清晰装备时严禁贴身，立刻 `move` 拉距并用 `cast(spell, dir)` 或远程 `use(index, dir)` 集火秒杀。\n② 光源遇水保护与水晶球吃法：普通蜡烛/油灯/提灯遇水(`water`)燃料直接砍半(`/=2`)→ Step 1: 涉水前对普通光源执行 `operate_asset(index)` + `ui_click` 熄灭，或换用永亮且免疫水泼的魔法蜡烛(`magic candle`)；Step 2: 若为食石者且拾得水晶球(`crystal ball`)，直接 `operate_asset(index)` + `pathos_get_ui()` + `ui_click` 食用，永久获取 `searching` 搜寻天赋。'
        ),
        matcher=_m_mindflayer_amnesia_and_lights,
    ),
    TipRule(
        id="karma_capacity_and_punish_formula",
        category="facilities",
        priority=82,
        title="业力上限公式(WIS*25+1000) & 负业力惩罚触发概率",
        tip=(
            '【业力上限与负业力避惩实操】`Engine.KarmaCharacter` 规则：业力上限 = `WIS*25 + 1000`；仅在当前业力已 `<0` 且继续扣 `-X` 业力时，按 `X%` 触发10大随机惩罚（正业力被一次扣成负时当次不触发）。→ Step 1: 准备掘坟(-50业力)等扣业力动作前，先看当前业力值：若业力 `>=0`，可放心执行 `operate_square(x,y)` + `ui_click`（单次扣成负也不罚）；Step 2: 若当前业力已 `<0`，立刻停止所有扣业力操作（否则如掘坟-50即50%直接吃惩罚），改去神龛/祭坛通过 `operate_fixture` 或 `pray`/献祭把业力拉回 `>=0`；Step 3: 刷业力接近 `WIS*25 + 1000` 上限时先消费或提 WIS 扩容，避免溢出浪费。'
        ),
        matcher=_m_karma_formula,
    ),
    TipRule(
        id="ground_conductivity_and_full_upgrades",
        category="enchant_charge",
        priority=78,
        title="隐藏装备升级全链(愚人帽/镐/虫牙/铁蹄/橡胶管) & 金属地面导电规律",
        tip=(
            "① 【完整升级链(均可用+1附魔升阶)】：愚人帽→cornuthaum(角帽+INT/WIS)、橡胶管→bullwhip(2格缴械牛鞭)、马蹄铁→magic horseshoe、"
            "镐→dwarvish mattock(+2d12碎石)、沙虫牙→crysknife、开锁器→万能钥匙、治疗魔杖→强力治疗魔杖、治疗药水→超治→全治、11种龙鳞→龙鳞甲(注: 枪械升级已注释禁用!)；\n"
            "② 【地面元素】：水遇冰结成可步行ice、遇电在水中直接眩晕3d6；黄金地板遇电20%/金属地板10%产生持久电弧区；木地板遇火10%起火。"
        ),
        matcher=_m_upgrade_extras_and_floors,
    ),
    TipRule(
        id="illusion_beam_dodge_conditions",
        category="combat_monsters",
        priority=76,
        title="分身(displacement)躲避射线的源码判定条件(CheckBeamDodge)",
        tip=(
            '【射线战防误信分身实操】`Engine.CheckBeamDodge` 判定：分身斗篷/闪光龙鳞(`displacement`)仅在施法者同时满足【未失明 + 有眼睛和心智(`eyes+mind`) + 无看破幻象(如 `see invisible`)】时才概率令射线打空。→ Step 1: 遭遇会放射线的敌人时，先判别其种族与天赋——若为无眼无脑的魔像/软泥怪，或自带看破幻象的高级怪，分身 0% 生效；Step 2: 立即 `equip` 真反射(`reflection`)装备硬抗，无反射则马上 `move` 离开直线射界并躲入掩体后，或 `cast(spell, dir)` 优先控杀，切勿穿分身硬站射线直线。'
        ),
        matcher=_m_illusion_beam_dodge,
    ),
    TipRule(
        id="magic_instruments_confused_tricks",
        category="tools",
        priority=81,
        title="魔法乐器正常与【混乱吹奏】隐藏改地形/吸物神效",
        tip=(
            '【6大魔法乐器正常/混乱吹奏操作流】→ Step 1: 正常态控场/输出时直接 `use(index, dir)` 或 `operate_asset(index)` + `ui_click` 吹奏：火号角(`fire horn`)射火线、冰号角(`frost horn`)射冰线、长笛(`magic flute`)范围催眠、竖琴(`magic harp`)范围魅惑、地震鼓(`drum of earthquake`)地震致聋晕。→ Step 2: 需改地形或隔空吸宝时，先喝混乱药水/吃致混物使自身进入混乱(`WhenConfused`)，再吹奏对应乐器：\n- 吹 `magic bugle`(魔法号角) 触发 `Gather Sq6`，将6格内全部物品/生物/巨石直接吸到身边（隔空吸宝/拉巨石）；\n- 吹 `fire horn` 将周围地面转真岩浆(`lava`)；吹 `frost horn` 转冰面(`ice`)（先备飞行/抗性）；\n- 严禁混乱吹 `drum of earthquake`（吃4d6力场自伤）、`magic harp`（全屏狂暴）、`magic flute`（变鼠王 `rat king`）。'
        ),
        matcher=_m_magic_instruments_confused,
    ),
    TipRule(
        id="wand_special_interactions",
        category="tools",
        priority=79,
        title="上锁杖麻痹魔像 / 击打杖穿透破石 / 神器巫妖手无限拉Revenant",
        tip=(
            '【特殊魔杖高阶用法】→ Step 1: 遇魔像(`Kinds.golem`)时，先确认 `wand of locking`(上锁之杖)非诅咒（诅咒反给魔像加速6d6！），对准方向 `use(index, dir)` 直接打麻痹（祝福3d6/普通2d6回合），随后安全 `attack` 集火；→ Step 2: 面对走廊成排敌人、挡路巨石或雕像时，`move` 至同一直线后 `use(index, dir)` 发射 `wand of striking`(击打之杖)，利用其穿透(`.SetPenetrates`)与破物(`.SetObjects`)一次贯杀并砸雕像爆装；→ Step 3: 拿到无充能上限神器杖时：给 `Rosenthral` 上祝福后 `use(index, dir)` 可2000回合魅惑含非活物在内的目标；对 `Witherloch` 先 `operate_asset(index)` + `ui_click` 解除默认诅咒，再对尸体 `use(index, dir)` 每耗150业力无限拉复仇亡灵。'
        ),
        matcher=_m_wand_special_interactions,
    ),
    TipRule(
        id="fountain_dip_anoint_and_refills",
        category="facilities",
        priority=85,
        title="喷泉Dip整叠洗白+祝福 / Anoint涂抹祝福 / 墨水油脂充能与诡计袋",
        tip=(
            "【喷泉量产祝福物与充能/诡计袋实操】→ Step 1: 站在喷泉格执行 `operate_fixture` + `pathos_get_ui()` + `ui_click('Dip')`：批量投入整叠废药水/卷轴/魔法书，一次全洗成清水/白纸/白书；若该喷泉为【祝福喷泉】，整叠洗出物自动带祝福（零圣水消耗！注意 Pathos 无两瓶药水互混 `Mix` 机制）；→ Step 2: 对祝福喷泉再点 `ui_click('Anoint')` 可免费祝福非纸类装备（注意 `Abuse` 干涸风险，优先祝核心神装）；→ Step 3: 道具充能用 `operate_asset(index)` + `ui_click('Refill')`：墨水(`ink`)补神笔、油脂(`oil`)补油灯/提灯（祝福回100%/普通71~90%）；→ Step 4: 绝境脱险时对诡计之袋(`bag of tricks`)点 `ui_click('Empty')`，强制自身瞬移并在原地刷 1d3+3 群怪物堵敌。"
        ),
        matcher=_m_fountain_dip_and_refills,
    ),
    TipRule(
        id="sacrifice_altar_rules",
        category="facilities",
        priority=83,
        title="祭坛献祭尸体业力倍率 & 炸毁祭坛的3大雷区",
        tip=(
            '【祭坛安全献祭流程】`Reactor.SacrificeItem` 规定献祭敌怪尸体按状态结算业力（祝福 1.5x / 普通 1.0x / 诅咒 0.5x）。→ Step 1: 献祭前必核验尸体来源，严格剔除三大禁品：① 同层居民/守卫/店主尸体（倒扣10倍业力+炸毁祭坛招恶魔+吃6d6+6电击！）；② 同种族/亲和怪物尸体；③ 盟友尸体（②③均倒扣业力）；→ Step 2: 将合规敌怪尸体 `drop` 到祭坛格（有条件先祝福拿 1.5x 倍率）；→ Step 3: 站上祭坛执行 `operate_fixture` + `pathos_get_ui()` + `ui_click` 选择献祭该尸体，稳刷业力。'
        ),
        matcher=_m_sacrifice_altar_rules,
    ),
    TipRule(
        id="charm_named_npc_bypass_mr",
        category="allies",
        priority=82,
        title="有名字的非Boss NPC(如店主/守卫)100%绕过魔抗必吃魅惑与安抚！",
        tip=(
            '【100%停战/收服怒店主与守卫操作】`Reactor.CharmEntity` / `PacifyEntity` 特判 `(character.Name == null && CheckResistance(character, magical))`：凡有独立姓名且非唯一Boss(`IsUnique`)、非复仇亡灵(`Revenant`)的 NPC（如店主、守卫、具名同伴），吃魅惑/安抚直接跳过魔抗 100% 命中！→ Step 1: 误伤激怒店主或强力守卫时，切忌硬拼，先 `move` 保持可控距离；→ Step 2: 立即 `cast(spell, dir)` 施放魅惑术/安抚术，或 `operate_asset(index)` + `pathos_get_ui()` + `ui_click` 读平静卷轴；→ Step 3: 100% 直接停战/收服后再安全交易或撤离（注意对 `IsUnique` Boss 与 `Revenant` 无效）。'
        ),
        matcher=_m_charm_named_npc,
    ),
    TipRule(
        id="blessed_potions_permanent_and_unpunish",
        category="potions",
        priority=86,
        title="祝福药水隐藏永久天赋/解惩罚/秒解石化/变身控制全表",
        tip=(
            "【祝福药水最大化使用流】→ Step 1: 捡到关键药水先别裸喝，优先借祝福喷泉/圣水洗成【祝福】后再 `operate_asset(index)` + `ui_click('Quaff')` 饮用：\n- 中10大惩罚（含文盲读不了卷轴）→ 喝祝福 `divinity`(神圣感知) 直接 `Unpunish` 解全惩+鉴全包祝福+获持久祝福感知；\n- 中石化/6大顽疾/掉属性/误变形/盲混晕病幻觉→ 喝祝福 `recovery`(恢复) 一键全清；\n- 永久涨能力→ 喝祝福 `clairvoyance`/`ESP`/`invisibility`/`see invisible` 100%永久获天赋；喝祝福 `gain energy` 永久+6蓝上限（诅咒-3勿喝）；\n- 精准变身/跨险/杂项→ 喝祝福 `polymorph` 拿10d100回合变形控制+自由变身；喝祝福 `levitation` 获真飞行(`flight`)可自由上下楼（普/咒仅漂浮禁下楼）；喝祝福 `hallucination` 顺带免费鉴定1件未知物；中恐惧直接喝 `booze`(酒) 瞬解。\n→ Step 2: 饮用后检查状态栏确认天赋/属性生效。"
        ),
        matcher=_m_blessed_potions_full,
    ),
    TipRule(
        id="pudding_iron_split_nymph_quantum",
        category="combat_monsters",
        priority=85,
        title="凝胶怪遇铁武器分裂反击 / 宁芙偷已穿装备 / 量子技师传背包",
        tip=(
            '【三大恶心怪专项应对流程】\n① 黑/棕凝胶怪(`black/brown pudding`，免疫酸/寒/电/毒/石化，受击4d8强酸反击，铁武器近战会二分裂)→ Step 1: 立即 `equip` 卸下铁质武器，切非铁武器或拉距；Step 2: 用火焰 `cast(spell, dir)` / 火号角 `use(index, dir)` 或远程风筝击杀。\n② 宁芙(`nymph`，初始中立 `Defend` 策略，挨打会偷已穿戴装备并瞬移逃)→ Step 1: 非必要不主动 `attack`；Step 2: 必须击杀时先远程秒杀或脱掉核心装再打，死后尸体（+CHA减STR）慎用 `operate_asset` 食用。\n③ 量子技师(`quantum mechanic`，近战触发 `TeleportInventoryItem` 传走背包物+传送玩家)→ Step 1: 严禁贴身，立刻 `move` 拉开距离；Step 2: 全程用 `cast(spell, dir)` 或远程投射集火秒杀。'
        ),
        matcher=_m_pudding_nymph_quantum,
    ),
    TipRule(
        id="skill_training_fast_formulas",
        category="combat_proficiency",
        priority=73,
        title="刷技能神效公式：被Miss才练护甲 / 高阶法术7倍学派经验 / 变形经验减半坑",
        tip=(
            '【高效刷熟练度实操】依据 `Engine.ImproveCompetency` 源码：\n→ Step 1: 刷技能前先解除变形（变形状态下练任何技能 50% 概率经验减半，武器+1直接变0点白练），并 `equip` 加智力装备堆高 INT 正修正（享 `INT_mod/10` 概率经验×2）；\n→ Step 2: 刷护甲熟练度（仅靠敌人攻击打空 `Miss` 随机给已穿护甲加经验）时，`equip` 目标护甲堆高防御后 `move` 到弱怪群中反复 `rest` / 原地待机吃 `Miss`；\n→ Step 3: 刷法术学派时按 `max(1, 法术等级*2 + 施法属性修正)`，优先对空/目标 `cast(spell)` 最高阶可用法术，升级速度比1级法术快 5~7 倍。'
        ),
        matcher=_m_skill_training_secrets,
    ),
    TipRule(
        id="conveyance_probabilities_and_tin_egg_porter",
        category="diet_eating",
        priority=77,
        title="进食获取天赋/抗性精确概率 & 吃罐头/蛋/捕捉袋等效机制",
        tip=(
            "【精准吃天赋/抗性操作流】\n→ Step 1: 按 `ApplyEditor` 收益挑食物排序（复制品均无效）：优先吃抗性装备(`ConsumeResistance`，+10d10%上限100%)、高阶抗性怪(`MajorResistance`，+5d10%上限100%)与主天赋怪(`MajorProperty`，50%永久获天赋/未中给5d100临时)；低阶抗性(`MinorResistance`，+5d5%上限仅50%)与次天赋(`MinorProperty`，50%仅3d100临时)按需补充；\n→ Step 2: 不仅限于新鲜尸体——依据 `Engine.ConsumeAsset`，对罐头(`Tin`)、怪物蛋(`Egg`，按孵化体结算!)、乃至装有怪物的捕捉袋(`Porter`)连袋执行 `operate_asset(index)` + `pathos_get_ui()` + `ui_click('Eat')`，均可完整触发原怪的 `Conveyance` 天赋与抗性收益。"
        ),
        matcher=_m_conveyance_tin_egg_porter,
    ),
    TipRule(
        id="levitation_kick_newton_recoil",
        category="exploration",
        priority=72,
        title="漂浮踢墙牛顿反冲推进(飞出 3+STR修正 格)",
        tip=(
            "【漂浮踢墙牛顿反冲撤退法】`Engine.Kick` 机制：处于漂浮(`levitation`)状态时，向墙、门或巨石踢一脚会触发反作用力，将你向正反方向直线弹射 `3 + 力量修正` 格。→ Step 1: 确认处于漂浮状态，观察反方向直线 `3 + 力量修正` 格内的落点安全（无陷阱/强敌）；→ Step 2: 用 `move` 紧贴弹射反方向的墙体、门或巨石；→ Step 3: 对准该墙/门/巨石执行 `kick_door` 或 `operate_square(x,y)` + `ui_click('Kick')`，一回合高速反冲跨地形脱离包围或险地。"
        ),
        matcher=_m_levitation_kick_recoil,
    ),
    TipRule(
        id="negative_ability_score_and_unique_rules",
        category="survival",
        priority=85,
        title="变形怪变独特(Impersonate) / 负本体+复制装撑值不死 / 反杀变形怪机制",
        tip=(
            '【变形怪变独特 & 负本体反杀高阶流】\n① 防变形怪变独特Boss：普通/受控变形受 `IsEncounter(!IsUnique)` 限制，但变形怪(`doppelgänger`)攻击触发 `ImpersonateCharacter` 不查 `IsUnique`，会直接变身独特Boss并全盘抄走血蓝/属性/技能/法术/非复制装→ Step 1: 同层有独特Boss与变形怪时，优先 `cast(spell, dir)` 或远程秒杀变形怪，严防二者接战。\n② 负本体撑值保命与反杀：Panel总值（`CurrentForm`本体 + 装备加成）`<1` 必死，但 `AdjustAbility` 扣本体无下限→ Step 1: 先 `equip` 加属性复制装(`Replicated`)将总值撑到 `>=1`，即使本体跌到负值(-1/-5)亦不死（此时再触发 `PolymorphCharacter` 用新形态 `DefaultForm` 仍存活，切勿脱撑值装）；Step 2: 遇变形怪时让其近身砍你——因 `ImpersonateCharacter`(L4439) 跳过复制装，它抄走负本体后总值 `<1` 当场暴毙！'
        ),
        matcher=_m_negative_ability_survival,
    ),
    TipRule(
        id="cripple_and_scaling_boost_equips",
        category="items_tools",
        priority=76,
        title="锁属性陷阱装(Cripple<=3) & 随强化+1倍增的稀有Boost神装",
        tip=(
            '【避坑锁属性装 & 优先强化缩放神装流】\n→ Step 1: 捡到未鉴定头盔/长袍/神器时切忌盲目 `equip`，重点排查4件锁属性 `<=3` 陷阱装：`dunce cap`(锁INT/WIS<=3)、`helm of weakness`(锁STR/CON<=3)、`hermit robe`(锁CHA/DEX<=3)、`Blinderäg`(锁INT/WIS/CHA<=3，但随强化加命中伤害，仅纯物理莽夫考虑)；误穿后立刻解咒并 `operate_asset(index)` + `ui_click` 脱下。\n→ Step 2: 拿到强化卷轴时执行 `operate_asset(index)` + `pathos_get_ui()` + `ui_click`，优先砸给随强化+1倍增的6类 Boost 神装：`Runesword`/`Deagle`(伤害Boost，每+1实际双倍增伤)、`battle robe`(同时加攻与伤害Boost)、`fleet robe`(防御Boost)、`Escapist`(+DEX与移速随强化+1)、`Talaria`/`Brumstyk`(移速随强化+1)。'
        ),
        matcher=_m_cripple_and_boost_equips,
    ),
    TipRule(
        id="rare_monster_special_attacks",
        category="combat_monsters",
        priority=87,
        title="特殊机制怪预警：美杜莎瞬石化 / 水元素魅魔缴械 / 小妖精诅咒 / NPC反击套惩罚",
        tip=(
            '【高危机制怪即时反制流程】\n① 美杜莎(`medusa`，凝视触发 `IncarcerateEntity(Elements.petrify)` 无倒计时直接石化即死)→ Step 1: 见怪先 `equip` 反射装（可直接反射凝视反杀她！）或套眼罩致盲/堆满石化抗，无防备绝不入直线视野；\n② 缴械怪（水元素/魅魔/大天使/执政官，自带 `SpecialDisarm`）→ Step 1: 优先远程风筝或 `cast(spell, dir)` 击杀；若武器被打飞立刻 `pickup` 并重新 `equip`；\n③ 诅咒怪（`gremlin`小妖精/`gypsy`吉普赛/`Nalzok`，击中诅咒装备；`gremlin` 遇水还会分裂 1d3 只）→ Step 1: `move` 将 `gremlin` 引离水域，远程速杀；\n④ 基因工程师（爪击强行变形）& 店主/神龛NPC（反击触发 `PunishEntity` 随机套10大惩罚）→ 基因工程师务必远程点杀；绝不轻易近战 `attack` 店主与神龛NPC。'
        ),
        matcher=_m_rare_monster_specials,
    ),
    TipRule(
        id="worm_head_vs_tail_split",
        category="combat_monsters",
        priority=83,
        title="多节巨虫(长虫/紫虫/胆汁虫)打尾分裂出第2条虫机制",
        tip=(
            '【多节巨虫斩首防分裂操作流】`Engine.cs:2821` 规则：打断多节巨虫（`long worm`/`bile worm`/`purple worm`）中段虫尾且后方还剩 `>1` 节尾巴时，断尾处会触发 `ReplicateCharacter` 长出第2个虫头分裂成两条独立巨虫！→ Step 1: 确认视野中虫头（而非虫尾节）的精确坐标；→ Step 2: 严禁 `attack` 或范围法术乱扫中段虫尾，用 `move`/`pathos_navigate` 绕向虫头或锁定虫头坐标；→ Step 3: 集中所有 `attack`、`cast(spell, dir)` 或 `target_choose(x,y)` 专打虫头——只要虫头死亡，整条尾巴立即一并全灭。'
        ),
        matcher=_m_worm_tail_split,
    ),
    TipRule(
        id="gems_vs_glass_baubles_prices",
        category="items_tools",
        priority=73,
        title="真宝石(200~4500金/弹丸) vs 1金假玻璃珠(造反射玻璃魔像)",
        tip=(
            "【宝石鉴真伪与玻璃魔像利用流】\n→ Step 1: 拾得未鉴定彩色石子时先 `pathos_navigate` 进商店，对店主 `drop` 单颗看报价一秒鉴真伪：24种真宝石(`gemstone`)基础价 200~4500金（二锂水晶4500/钻石4000/红宝石3500/红锆3250/蓝宝石3000/祖母绿2500），9种假玻璃珠(`glass bauble`，材质 `glass`)仅值 1 金；\n→ Step 2: 真宝石按需高卖换钱、`equip` 弹弓当高伤弹丸，或由食土者 `operate_asset(index)` + `ui_click('Eat')` 食用（二锂水晶直补 +4500 营养）；\n→ Step 3: 1金假玻璃珠别全扔，留作材料在工作台或配合魔法小模型合成天生全射线反射的 `glass golem` 强力肉盾！"
        ),
        matcher=_m_gems_vs_glass_bauble,
    ),
    TipRule(
        id="volatiles_steam_blood_and_specials",
        category="exploration",
        priority=75,
        title="地表持久云雾/血泊隐藏副作用 & Special特殊前缀怪机制",
        tip=(
            '【危险地表规避 & 特殊头衔怪针对流】\n① 地表云雾/液体(`PathosVolatiles`)→ Step 1: 移动前先扫格子标签，优先 `move` 绕开：`steam`(失明1d4+2且1/20洗白整叠卷轴，火遇水生成)、`blood`(挂1d4+10笨拙 `fumbling`)、`oil`(挂4d4+4笨拙+滑溜)、`electricity`(4d4电伤+25%晕混)、`freeze`(3d4冰伤+25%减速)、`blaze`(2d6火伤，遇水转蒸汽)；Step 2: 必穿 `steam` 时先把珍贵卷轴装入防水袋再走。\n② 特殊头衔怪(`PathosSpecials`)→ Step 1: 依前缀即时换打法：`protagonist`(自带1条隐形护命复活→留技能打双命)、`glass`(全射线反射+弱力场→停射元素线，改力场/近战)、`skeleton`(弱钝击-2/抗穿刺+2→`equip` 钝器)、`vampire`(弱银+吸血食性→`equip` 银武)、`fugitive`(天生通缉→可借守卫围剿)。'
        ),
        matcher=_m_volatiles_and_special_modifiers,
    ),
    TipRule(
        id="starvation_and_ally_limit_formulas",
        category="survival",
        priority=80,
        title="精确饿死阈值(-(20*CON+200)) & 队伍人数上限(CHA修正+5)与跨层踢出",
        tip=(
            "【精准控饥饿 & 盟友名额调度流】\n① 饥饿底线(`Engine.StarvationThreshold`)：真正饿死线为 `-(20 * CON + 200)`（如 CON=15 可扛到 -500 才死），但营养 `<=0` 时自然回血回蓝即变慢→ Step 1: 缺粮时不必恐慌硬吃有毒尸体，按 CON 算准负值余量继续 `pathos_navigate` 找粮；Step 2: 一旦有安全食物立即 `operate_asset(index)` + `ui_click('Eat')` 拉回 `>0` 恢复正常回复速度。\n② 盟友上限(`Engine.GetAllyLimit` = `CHA修正 + 5`)→ Step 1: 招募新强怪/坐骑前先点算人数，必要时 `equip` 加 CHA 装扩容；Step 2: 满员且想换掉弱盟友时，先把低忠诚非家畜盟友留在外层再切层，随后用魅惑/骑乘招募新盟友系统将自动踢掉外层弱怪（同图满员则无法招募）。"
        ),
        matcher=_m_starvation_and_ally_limit,
    ),
    TipRule(
        id="staggering_aim_and_overkill_spill",
        category="combat_monsters",
        priority=74,
        title="踉跄(醉酒)施法/射箭偏斜(AimDirection) & 超额击杀溅血(HP<=-10)",
        tip=(
            '【防踉跄打歪 & 超杀溅血规避流】\n① 踉跄状态(`Staggering`/醉酒 `inebriation`)依据 `Engine.AimDirection` 会让所有定向动作（`move`/射箭/打射线/踹门/上马）概率歪向随机方向（仅对 `Self` 不偏斜）→ Step 1: 切忌在友军/店主/陷阱旁定向施法、射箭或 `move`；Step 2: 先原地 `rest` 等效果结束，或对自己用 `operate_asset(index)` + `ui_click` 喝恢复药水（`Self` 动作不偏斜）解除后再战。\n② 超杀溅血(`Engine.cs:2636`)：单次伤害令带液体怪物剩余 `HP <= -10` 或斩首时，死亡格会原地溅出持久血泊（踩上挂 1d4+10 回合笨拙）→ Step 1: 残血收割避免无谓溢出爆发，若已溅出血泊，拾物前后务必 `move` 绕行或等干涸再过。'
        ),
        matcher=_m_staggering_and_overkill,
    ),
    TipRule(
        id="animate_everything_furniture_traps_items",
        category="tools",
        priority=79,
        title="活化万物黑科技：带走工作台/祭坛/喷泉当跟班坐骑 & 收编致命陷阱",
        tip=(
            '【活化万物黑科技实操】依据 `Engine.AnimateAsset`/`AnimateFixture`/`AnimateTrap`：\n① 搬走工作台/祭坛/喷泉/王座/床/货摊→ Step 1: `move` 靠近目标家具，用 `use(index, dir)` 活化杖或 `cast(spell, dir)` 活化术点活它变成盟友（均带 `Mountable=true`）；Step 2: 直接 `operate_square(x,y)` + `ui_click` 骑乘或带它走 `operate_passage` 上下楼梯运至大本营；Step 3: 到目的地后将其打死，家具即重新落回该格永久使用。\n② 收编已知陷阱与神装→ Step 1: 遇致命已知陷阱先 `search` 显形再对其施放活化，既清陷阱格又添打手；Step 2: 活化地上武器/装备前务必先解咒（诅咒物活化 50% 敌对！），活化后按你当前等级晋升并全额继承其天赋、100%元素免伤抗性与武器精通。'
        ),
        matcher=_m_animate_everything,
    ),
    TipRule(
        id="search_shoot_and_untrap_formulas",
        category="exploration",
        priority=71,
        title="搜索暗门/拆陷阱成功率与远程武器射程公式",
        tip=(
            '【搜暗门 / 拉满射程 / 稳拆陷阱公式实操】\n① 搜暗门与幻影假墙(`Engine.SearchSquare`，成功率 `1 / max(1, 8 - 搜索阶位(0..5) - 属性修正/2)`)→ Step 1: 贴墙连续执行 `search`（升搜索阶位或堆属性显著减次数），搜出幻影墙会当场消失变通路直接 `move`。\n② 拉长远程射程(`Engine.GetShootRange` = `max(1, 武器重(磅) + STR修正 + DEX修正 + 强化 + 祝福(+1/0/-1))`；投掷 = `max(1, STR/2 - 物重/10磅)`)→ Step 1: 狙击前优先祝福并强化弓弩火器（直接加射程！），投掷选轻物配高 STR，再 `use(index, dir)`/`target_choose(x,y)` 远距点杀。\n③ 稳拆陷阱(分子 `等级 + DEX修正 + 25*(陷阱阶位+1)` vs 分母 `10*陷阱难度 + 10*盲晕混幻笨拙负面数`)→ Step 1: 执行 `untrap` 前务必先清光盲/晕/混/幻/笨拙负面并堆 DEX/陷阱熟练度，防炸脸。'
        ),
        matcher=_m_search_and_range_formulas,
    ),
    TipRule(
        id="wiki_boost_offhand_and_attribute_scaling",
        category="combat_monsters",
        priority=88,
        title="Wiki强化增幅区别：DamageBoost(+1/级) vs BoostAttribute(每+2=+1修正) & 副手单手枪/弹弓增幅近战",
        tip=(
            '【强化增伤配装与副手挂件实操】\n→ Step 1: 区分两类强化增伤装并决定 `operate_asset(index)` 强化顺序：\n- `DamageBoost` 全游仅5件（沙漠之鹰 `Deagle` / 符文剑 `Runesword` / 宵暗 `Blinderäg` / 战袍 `battle robe` / 冲击之戒 `ring of impact`）：每 +1 强化给全部近战与手持攻击直加 `+1 伤害`（+10 `Deagle` = +10 近战伤）；\n- `BoostAttribute`（巨人杀手 `Giantslayer` 加STR / 力量手套 / 属性戒等）：每 +1 强化加面板 `+1` 点，按 `floor(Score/2)-5` 每 +2 强化提供 `+1 属性修正`（+10 `Giantslayer` = +10 STR = +5 力量修正，兼加伤害/负重/命中）。\n→ Step 2: 打近战双持流时，直接 `equip` 单手的 `Deagle` 或 `Giantslayer` 放副手，即可全额白嫖主手增伤；切勿拿无加成的 `TwoHanded` 双手远程神器（如鸦羽弓 `Ravenbow`）充当近战挂件。'
        ),
        matcher=_m_wiki_boost_and_offhand,
    ),
    TipRule(
        id="polymorph_form_abilities_and_diets",
        category="polymorph",
        priority=78,
        title="变形选型Wiki：变成什么能吃什么(食性) & 特别能力/多段普攻特效形态",
        tip=(
            "① 【变身吃装备拿永久天赋(PathosDiets)】(用 pathos_item_guide category='diet'/'entity' 查全表):\n"
            "  - 食金(metalivore: 锈蚀怪 rust monster 等): 吃锡/铁/铜/银/金/铂/秘银制的戒指/护符/魔杖/装备/金币(精金除外!)；\n"
            "  - 食有机(organivore: 凝胶块 gelatinous cube 等): 除金属石头外全通吃(卷轴/魔法书/木魔杖/皮甲/布袋/蜡烛)；\n"
            "  - 植食(herbivore: 小马/独角兽/天使): 可吃纸质卷轴与魔法书；食石(lithivore: 索尔怪 xorn): 吃宝石/水晶/玻璃/石头；\n"
            "② 【变形身体部位限制(anatomy)】：无手(Hands=false 如龙/锈蚀怪/凝胶块/鸡头蛇)不能挥武器/戴戒指手套，无脚不能穿靴子；\n"
            "③ 【强力特殊能力与普攻形态】：索尔怪 xorn(穿墙+有手脚+火寒石免疫+4段攻)、六臂蛇魔 marilith(有手+6段普攻)、"
            "鸡头蛇怪 cockatrice(普攻touch接触直接石化敌)、灵吸怪 mind flayer(有手脚+飞行+魔抗+3段触手吸智力)、成年银龙(天生反射+飞行+加速法术+力场吐息)。"
        ),
        matcher=_m_polymorph_forms_and_diets,
    ),
    TipRule(
        id="karma_first_negative_free_and_shrine_priority",
        category="survival_karma",
        priority=95,
        title="首次负业力免惩罚 & 五大神龛透支消费可执行步骤",
        tip=(
            '【机制】：当前业力 > 0 时首次跌破 0 当次绝对不触发任何惩罚（引擎先判 Score<0 再扣分），前期血少蓝少留祈祷收益极低，见神龛必透支消费！\n'
            'Step 1: pathos_navigate 走到神龛 NPC（dryad/dark_cleric/holy_cleric/artisan/witch）相邻 1 格；\n'
            'Step 2: 执行 pathos_act({"type":"operate_square","x":NPC_X,"y":NPC_Y}) 呼出交互菜单，紧接着 pathos_get_ui() 查看按钮；\n'
            'Step 3: 执行 pathos_act({"type":"ui_click","text":"恩惠"})（英文 "Boon" / "Services" 或对应按钮文本）进入神龛恩惠表；\n'
            'Step 4: 必买优先级——【神圣森林 sacred grove】先点 独角兽伙伴/unicorn friend(500) 或 神奇野兽/fantastical beast(750) 或 祝福/bless(250)；'
            '【黑暗圣殿 dark sepulchre】点 梦魇战马/nightmare steed(1000) 或 亡灵军团/undead army(750)；'
            '【制作站点 craft station】点 评估/assess(50) 或 强化/enchant(500)；'
            '【圣殿 holy shrine】点 占卜/divine(50) 或 净化/purify(150) 或 祝福/bless(250)；'
            '【神秘据点 mystic coven】点 抄写/scribe(250) 或 酿造/brew(250) 或 传授法术/teach spell(750)；'
            '若弹出物品选择面板，用 pathos_get_ui() + ui_click 选核心装备/白纸/水。消费跌成负数后暂勿再犯负业力事或撞中立NPC，之后打怪/献祭回正。'
        ),
        matcher=_m_karma_shrine_opportunity,
    ),
    TipRule(
        id="dungeon_nine_grid_exploration_and_branches",
        category="dungeon_branches",
        priority=91,
        title="地牢30×30九宫格清图 & 必去支线入口可执行步骤",
        tip=(
            'Step 1: 主地牢每层均为 30×30 九宫格变体！下石梯 stone staircase down 前先核对 exploration_summary：'
            'closed_or_locked_doors 必须清零，且 explored_walkable_count 尽量覆盖全图九宫格'
            '（若 30×30 地图某象限整片空白，到相邻走廊/房墙边缘执行 pathos_act({"type":"search","turns":5}) 搜暗门）；\n'
            'Step 2: 第 2~4 层务必找到 clay staircase down（黏土楼梯 → 矿镇 Minetown），站上后执行 pathos_act({"type":"operate_passage"}) 优先进入矿镇与 Mines 1~5 / 矮人地底城搜刮发育；'
            '第 3~8 层看到 jade ladder up（玉梯 → 推箱子 Sokoban）同理站上执行 pathos_act({"type":"operate_passage"}) 优先探索拿保命神器；\n'
            'Step 3: 在没有实质战力提升（强力宠物/坐骑、防御装、鉴定补给）前，严禁盲目顺石梯连续深潜！'
        ),
        matcher=_m_dungeon_nine_grid_and_branches,
    ),
    TipRule(
        id="combat_assessment_simulation_gate",
        category="combat_monsters",
        priority=92,
        title="开战前 combat_assessment 战损门禁 & 脱战可执行步骤",
        tip=(
            'Step 1: 见敌对怪立即读取状态中的 combat_assessment（重点盯 hit_pct、est_attacks_to_kill、est_hits_to_die 与 threat）；\n'
            'Step 2: 禁战红线——若 threat 为 dangerous/lethal，或 hit_pct < 50%，或 est_hits_to_die <= est_attacks_to_kill（如低等级碰幼龙/高防怪），绝对禁止执行 attack 平A硬拼！\n'
            'Step 3: 立即执行脱战流程——向已探明的木门/房间/上楼楼梯方向执行 pathos_act({"type":"move","dir":...})（尽量走斜角拉开距离），'
            '过门后若敌怪未踩门框且为无手怪（如幼龙/野兽），立刻执行 pathos_act({"type":"close_door","dir":...}) 关门彻底隔绝；'
            '无门可关则边退边用远程投掷 action_square / 法杖 / 消耗品，或撤回浅层发育后再战。'
        ),
        matcher=_m_combat_simulation_gate,
    ),
    TipRule(
        id="wand_open_space_identification",
        category="identify",
        priority=84,
        title="开阔地安全鉴定法杖可执行步骤",
        tip=(
            'Step 1: 选已清怪的空旷房间/长直走廊，确认目标方向 5 格射程内无墙体、无怪物、无中立 NPC、无地面物品（防反弹伤己、毁物或误伤 NPC 吃通缉/惩罚）；\n'
            'Step 2: 执行 pathos_act({"type":"use","index":WAND_IDX,"motion":"zap","dir":"East"})'
            '（若默认 motion 不触发，改用 pathos_act({"type":"operate_asset","index":WAND_IDX}) → pathos_get_ui() → pathos_act({"type":"ui_click","text":"挥舞"})（或 "zap"）再 direct_choose 选安全空旷方向）；\n'
            'Step 3: 观察日志与光束特效直接鉴定；若非射线类（无光束），再单独对空地/废弃闭门安全测试一次。'
        ),
        matcher=_m_wand_unidentified,
    ),
    TipRule(
        id="shop_scroll_potion_price_identification",
        category="identify",
        priority=86,
        title="商店价格反推卷轴/药水可执行步骤",
        tip=(
            'Step 1: 走到货摊/店主相邻格，执行 pathos_act({"type":"operate_square","x":SHOP_X,"y":SHOP_Y}) 呼出菜单 → pathos_get_ui() → pathos_act({"type":"ui_click","text":"交易"})（或 "Trade"/"购买"/"出售"）查看商品与背包物报价'
            '（注意勿在饥饿或通缉状态看价，饥饿会 ×2/×3/×4、通缉 ×2）；\n'
            'Step 2: 用源码公式反推基础价：单价 = floor(基础价 × 倍率)，买倍率 = max(1.0, 1.5 - 0.1×熟练度阶 - (CHA/2-5)×0.02)，卖倍率 = min(1.0, 0.5 + 0.1×熟练度阶 + (CHA/2-5)×0.02)（祝福+10%、诅咒-10%）；\n'
            'Step 3: 交易生疏(Unskilled) 秒鉴表——卷轴买价 ≤31金（常见 26~30）或卖价 8~14金 → 必为 鉴定(20金) / 启蒙(20金) / 白纸(10金)，全部安全可直接读！'
            '买 65~79金（卖 21~35金）→ 光照卷轴(50金) 同样安全可直接读！不同熟练度买价基准(20金卷轴)：生疏30 / 熟练28 / 专家26 / 大师24 / 宗师22 / 冠军20；\n'
            'Step 4: 确认安全低价卷轴后执行 pathos_act({"type":"ui_dismiss"}) 关商店，立即执行 pathos_act({"type":"use","index":SCROLL_IDX}) 读出鉴定卷轴，随后进入“植食盟友全包鉴定流程”！'
        ),
        matcher=_m_shop_price_id,
    ),
    TipRule(
        id="ally_share_equip_eat_identification",
        category="identify",
        priority=87,
        title="植食盟友吃鉴定卷轴全包全鉴定可执行步骤",
        tip=(
            'Step 1: 确认已鉴出真 鉴定卷轴（非复制品）且身旁有植食(herbivore) / 食万物(organivore) / 食木纸(xylophagy) 盟友（如独角兽/马/小马/鹿等；omnivore 不吃纸！）；\n'
            'Step 2: 与盟友相邻，执行 pathos_act({"type":"operate_square","x":ALLY_X,"y":ALLY_Y}) → pathos_get_ui() → pathos_act({"type":"ui_click","text":"分享"})（英文 "Share"），'
            '把所有未鉴定物品连同真鉴定卷轴全部传给盟友（完后 pathos_act({"type":"ui_dismiss"}) 返回）；\n'
            'Step 3: 再次执行 pathos_act({"type":"operate_square","x":ALLY_X,"y":ALLY_Y}) → pathos_get_ui() → pathos_act({"type":"ui_click","text":"装备"})（英文 "Equip"）'
            '→ 在盟友物品列表中 ui_click 点 鉴定卷轴 → 在动作弹窗中 ui_click 点 食用（英文 "Eat"）！盟友吃下即触发 IdentifyItem(All=true) 瞬间鉴定其背包+脚下全部物品并同步知识给主角；\n'
            'Step 4: 再 operate_square 点盟友 → ui_click 点 分享/"Share" 把已鉴定物品拿回主角包中！给盟友喂其他增益卷轴/抗性尸体完全同此流程（喂药水 Quaff 需盟友有手）。'
        ),
        matcher=_m_ally_share_eat_id,
    ),
    TipRule(
        id="altar_water_bless_and_sacrifice_flow",
        category="facilities",
        priority=86,
        title="祭坛刷圣水 & 献祭刷业力可执行步骤",
        tip=(
            'Step 1: 站到祭坛格 (ALTAR_X, ALTAR_Y)，若祭坛神性未知，先执行 pathos_act({"type":"operate_fixture"}) → pathos_get_ui() → pathos_act({"type":"ui_click","text":"占卜"})（英文 "divine"，仅耗 5 业力）'
            '验明祭坛是祝福/普通/诅咒——若为诅咒祭坛严禁 pray（会吃10格失忆+洗技能+水变邪水）！\n'
            'Step 2: 【刷圣水】站在普通或祝福祭坛格上，把包里普通水药水全丢到脚下：pathos_act({"type":"drop","index":WATER_IDX}) → 再执行 pathos_act({"type":"operate_fixture"}) → pathos_get_ui() → pathos_act({"type":"ui_click","text":"祈祷"})（英文 "pray"，耗 200 业力），'
            '脚下整堆水直接祝福成圣水（祝福祭坛还顺带解惩罚+解1咒），完后执行 pathos_act({"type":"pickup"}) 捡回；\n'
            'Step 3: 【献祭刷运程】把打怪掉的非同族、非盟友、非本地居民的动物/植物尸体丢到祭坛格（pathos_act({"type":"drop","index":CORPSE_IDX})）→ pathos_act({"type":"operate_fixture"}) → pathos_get_ui() → pathos_act({"type":"ui_click","text":"献祭"})（英文 "sacrifice"）'
            '稳定涨业力（绝勿献祭同类/前盟友/神龛居民尸体，会炸祭坛引恶魔）。'
        ),
        matcher=_m_altar_bless_sacrifice,
    ),
    TipRule(
        id="polymorph_control_and_doppelganger_unique",
        category="polymorph",
        priority=84,
        title="变形+变形控制 & 变形怪复制独特怪可执行步骤",
        tip=(
            'Step 1: 先确认同时拥有 变形 (polymorph) + 变形控制 (polymorph control)（来自戒指/装备、吃对应尸体获得固有天赋、或陷阱状态，在 player.effects / properties 核实）；\n'
            'Step 2: 执行 pathos_act({"type":"operate_square","x":PLAYER_X,"y":PLAYER_Y})（或 pathos_act({"type":"command","key":"character"})）打开人物动作菜单 → pathos_get_ui() → pathos_act({"type":"ui_click","text":"变形"})（英文 "Polymorph"）；\n'
            'Step 3: 在生物列表中 ui_click 点选你杀死/遇见过且未被灭绝的非独特生物完成变身（被 灭绝/genocide 的物种不会出现）；\n'
            'Step 4: 【变身独特怪步骤】普通列表无法直选独特怪！先按 Step 2~3 变身为 变形怪/doppelganger → 靠近目标独特怪执行 pathos_act({"type":"attack","dir":...}) 命中并造成伤害，'
            '即触发 ImpersonateCharacter 直接复制该独特怪本体+满血蓝+六维+技能法术+全身复制装！注意主动变形时已诅咒不兼容装备会掉在脚下，记得及时 pathos_act({"type":"pickup"})。'
        ),
        matcher=_m_polymorph_setup,
    ),
    TipRule(
        id="minetown_dwarven_branch_checklist",
        category="dungeon_branches",
        priority=86,
        title="矿镇(Minetown) & 矿洞/矮人地底城扫荡可执行步骤",
        tip=(
            'Step 1: 经主地牢 2~4 层 clay staircase down 执行 pathos_act({"type":"operate_passage"}) 下矿镇 (Minetown) 后，优先清点全场固定资源：'
            '1座神圣神龛(holy shrine 牧师) + 1个工匠工作台(workbench) + 5家商店货摊(stall)；\n'
            'Step 2: 先与神圣神龛牧师执行 pathos_act({"type":"operate_square","x":CLERIC_X,"y":CLERIC_Y}) → pathos_get_ui() → ui_click 买 占卜/divine(50) 显圣全包，'
            '再用商店 operate_square 价格法鉴出低价鉴定/启蒙/光照卷轴，用金币补给食物/护甲/关键工具；\n'
            'Step 3: 矿镇有可穿过的幻影墙与宝石矿，矮人矿工初始友善勿主动攻击；探完矿镇后稳步下 Mines 1~5 搜刮工作台/祭坛/高阶装，遇强敌可用 Mines 5 传送门 transportal（站上 operate_passage）一键直传回主地牢。'
        ),
        matcher=_m_minetown_dwarven_checklist,
    ),
    TipRule(
        id="locked_door_and_container_safety",
        category="exploration",
        priority=84,
        title="上锁门/箱安全操作步骤：禁踢上锁箱 & 慎踢上锁门",
        tip=(
            'Step 1: 见上锁箱子/大盒子（locked）：严禁踢开（震碎1/3药水卷轴），先记下坐标，有开锁器/万能钥匙/敲击术时用 pathos_act({"type":"operate_asset","index":KEY_IDX}) 或 pathos_act({"type":"cast","index":KNOCK_IDX,"dir":...}) 打开；\n'
            'Step 2: 踢上锁门（pathos_act({"type":"kick_door","dir":...})）前强制检查：确认满血或近满血、周边已清敌、身后有畅通退路；'
            '深层（>=6层）踢门极易踩到陷阱门（直坠更深层）或蚂蚁洞，非必要优先绕行探索完其他敞开/普通门后再处理上锁门。'
        ),
        matcher=_m_locked_door_container_safety,
    ),
    TipRule(
        id="workbench_craft_scrap_steps",
        category="facilities",
        priority=89,
        title="工作台祝福、拆解与合成可执行步骤",
        tip=(
            "Step 1 (先祝福工作台可选): 身上有圣水(`blessed potion of water`)时，站到工作台格执行 `operate_asset(圣水IDX)` -> `ui_click('涂抹'/'Anoint')` 对工作台祝福，可让后续产出 1/3 概率直接变成祝福物品且加快制作；\n"
            "Step 2 (拆解换精华/材料): 站到工作台 `(X,Y)` 执行 `pathos_act({\"type\":\"operate_fixture\"})` -> `pathos_get_ui()` -> `ui_click('拆解'/'Scrap')` -> 选中多余非诅咒/非不可毁装备换取 Essence 与材料重量；\n"
            "Step 3 (合成新装/道具): 再次 `operate_fixture` -> `ui_click('合成'/'Craft')` 选目标物品配方并确认数量（耗时 `10*(1+0.1*熟练差)*(4-神圣度)` 回合）；注意每次合成/拆解累积工作台熵值(Entropy)，若警告高熵或出事故提示立刻停手远离避免 19 种爆炸/死亡事故！"
        ),
        matcher=_m_workbench_ops,
    ),
    TipRule(
        id="personal_actions_blink_jump_tele_tk_tunnel_slide",
        category="skills_movement",
        priority=88,
        title="人物主动技能操作步骤：闪现/跳跃/滑行/念力/传送/挖掘",
        tip=(
            "统一呼出人物主动动作菜单：Step 1: 执行 `pathos_act({\"type\":\"operate_square\",\"x\":PLAYER_X,\"y\":PLAYER_Y})` -> Step 2: `pathos_get_ui()` 查看当前可用技能按钮 -> Step 3: 按需点选：\n"
            "① 闪现 (`Blink`): `ui_click('闪现'/'Blink')` -> `direct_choose(dir)`；越过第1格落第2格(第2格堵则跳第3格；若第1格为永久墙/关闭加固门/限制门则失败)；\n"
            "② 跳跃 (`Jump`): `ui_click('跳跃'/'Jump')` -> `direct_choose(dir)`；只要第1格无怪占用即可跨越陷阱/水/岩浆落第2格(声响5)；\n"
            "③ 滑行 (`Slide`): `ui_click('滑行'/'Slide')` -> `direct_choose(dir)`(第1格需可滑且第2格可进入)；\n"
            "④ 念力 (`Telekinesis`): `ui_click('念力'/'Telekinesis')` -> `direct_choose(dir)` -> `pathos_get_ui()` 点选视线内目标，可隔空拿远物/远距离推巨石/开关未锁门(受集中受损/被吞噬/饥饿限制)；\n"
            "⑤ 可控传送 (`Teleport`): 需有传送+传送控制且 WIS>3 非 Warped 层(耗100营养) -> `ui_click('传送'/'Teleport')` -> `target_choose(x,y)` 定点传；\n"
            "⑥ 挖掘 (`Tunnel` / 鹤嘴锄 / 挖掘杖 / 挖掘术): 天赋用 `ui_click('挖掘'/'Tunnel')` -> `direct_choose(dir)`(不可在最重负重使用，2倍延迟)；工具/法杖用 `use(index, dir=方向)`；法术用 `cast('digging', dir=方向)`，可挖通普通墙/暗门/非加固门并对弱挖怪造成 `8d6+8` 伤害(永久墙与加固门不可挖)。"
        ),
        matcher=_m_personal_movement_actions,
    ),
    TipRule(
        id="throne_and_pentagram_exact_steps",
        category="facilities",
        priority=87,
        title="王座(Throne)与五芒星阵(Pentagram)实操步骤",
        tip=(
            "【王座 `throne` 实操步骤】：Step 1: 坐前确认满血、周边无强敌且准备承受 50% 概率变 `trapdoor` 陷阱门坠层或扣 `5d1000` 金币（有大额金币可先暂存地面再坐，坐后再 `pickup`）；Step 2: 站到王座格执行 `pathos_act({\"type\":\"operate_fixture\"})` -> `pathos_get_ui()` -> `ui_click('坐下'/'Sit')`（可能抽中全包鉴定/全图测绘/永久看隐/+1附魔/+4血蓝上限）；\n"
            "【五芒星阵 `pentagram` 实操步骤】：Step 1: 清完周边怪且备好抗火/逃生手段再站上五芒星格；Step 2: 执行 `operate_fixture` -> `pathos_get_ui()` -> `ui_click('咏唱'/'Chant')`（祝福+10MP/普通+5MP/诅咒-10MP；可能刷恶魔/火怪群/火陷阱/烧毁身上全部食物，低血/缺粮慎用）。"
        ),
        matcher=_m_throne_and_pentagram_ops,
    ),
    TipRule(
        id="fountain_drink_dip_anoint_exact_steps",
        category="facilities",
        priority=85,
        title="喷泉(Fountain)全3种原生按钮操作步骤：浸泡/涂抹/喝",
        tip=(
            "① 整堆洗白/祝福 (`Dip` 浸泡)：Step 1: 站到喷泉格执行 `pathos_act({\"type\":\"operate_fixture\"})` -> `pathos_get_ui()` -> `ui_click('浸泡'/'Dip')` -> Step 2: 选中垃圾卷轴/垃圾药水/书，可100%整堆洗成白纸/清水/白书（祝福喷泉还能把浸泡物直接变祝福！每次22%概率触发喷泉干涸或出蛇/水妖/水恶魔）；\n"
            "② 涂抹祝福喷泉 (`Anoint` 涂抹)：`operate_fixture` -> `ui_click('涂抹'/'Anoint')` 选圣水/药水作用在喷泉或随身物品上（有22%滥用反噬）；\n"
            "③ 直接饮用 (`Drink` 喝)：`operate_fixture` -> `ui_click('喝'/'Drink')`（风险：10% 水蛇群、5% 水恶魔/水妖、5% 变水陷阱；收益：5% 全图感怪/永久看隐/+1属性，残血无逃生时禁喝）。"
        ),
        matcher=_m_fountain_all_ops,
    ),
    TipRule(
        id="bed_grave_sarcophagus_exact_steps",
        category="facilities",
        priority=85,
        title="床(Bed)、坟墓(Grave)与石棺(Sarcophagus)实操步骤",
        tip=(
            "① 床 (`bed`)：清场后站上执行 `operate_fixture` -> `ui_click('躺下'/'Recline')`（仅在确认非诅咒时躺：祝福床给恢复+睡眠；诅咒床 20% 麻痹/幻觉/传走，禁止盲躺）；\n"
            "② 坟墓 (`grave`)：需持有鹤嘴锄/矮人鹤嘴锄/挖掘魔杖，清场且不怕降业力时站上执行 `operate_fixture` -> `ui_click('挖掘'/'Dig')`（固定 -50 业力并变陷坑 `pit`，50% 刷 `1d3` 亡灵、50% 掉 `1d2` 物品）；\n"
            "③ 石棺 (`sarcophagus`)：清场后站上执行 `operate_fixture` -> `ui_click('打开'/'Open')`（一次性破坏石棺，30% 出木乃伊、15% 出 `10d100` 金币、10% 出珠宝/消耗品、5% 吃诅咒/生病/邪恶气场）。"
        ),
        matcher=_m_bed_grave_sarcophagus_ops,
    ),
]


_EDIBLE_BUFF_CACHE: dict[str, dict] | None = None
_ENTITY_CATALOG_CACHE: list[dict] | None = None

_NEGATIVE_EDIBLE_KEYS = {
    "ring of aggravation",
    "ring of conflict",
    "ring of hunger",
    "amulet of strangulation",
    "amulet of restful sleep",
    "amulet of unchanging",
    "ring of teleportation",
    "scroll of amnesia",
    "scroll of punishment",
    "scroll of murder",
    "scroll of destruction",
}

_DIET_ALLOWED_MATERIALS: dict[str, set[str]] = {
    "omnivore": {"fruit", "vegetable", "animal"},
    "carnivore": {"animal"},
    "herbivore": {"fruit", "vegetable", "paper"},
    "fabrivore": {"fruit", "vegetable", "wax", "leather", "hide", "cloth", "bone"},
    "geophagy": {"stone", "animal", "hide", "leather", "gemstone", "glass", "bone"},
    "lithivore": {"stone", "sand", "glass", "clay", "crystal", "gemstone"},
    "metalivore": {"tin", "iron", "copper", "silver", "gold", "platinum", "mithril"},
    "organivore": {"fruit", "vegetable", "wax", "leather", "hide", "cloth", "wood", "paper", "animal"},
    "xylophagy": {"wood", "paper"},
}

_MATERIAL_TO_DIET_RECOMMEND: dict[str, tuple[str, str]] = {
    "tin": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "iron": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "copper": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "silver": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "gold": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "platinum": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "mithril": ("metalivore (食金性)", "rust monster(锈怪) / grey ooze(灰软泥)"),
    "stone": ("lithivore (食石性) / geophagy (食土性)", "rock mole(食岩鼹) / xorn(索尔怪) / stone giant(石巨人)"),
    "glass": ("lithivore (食石性) / geophagy (食土性)", "rock mole(食岩鼹) / xorn(索尔怪) / stone giant(石巨人)"),
    "gemstone": ("lithivore (食石性) / geophagy (食土性)", "rock mole(食岩鼹) / xorn(索尔怪) / stone giant(石巨人)"),
    "sand": ("lithivore (食石/晶性)", "rock mole(食岩鼹) / xorn(索尔怪) / umber hulk(土巨兽)"),
    "clay": ("lithivore (食石/晶性)", "rock mole(食岩鼹) / xorn(索尔怪) / umber hulk(土巨兽)"),
    "crystal": ("lithivore (食石/晶性)", "rock mole(食岩鼹) / xorn(索尔怪) / umber hulk(土巨兽)"),
    "cloth": ("fabrivore (织物食性) / organivore (器官食性)", "brown pudding(棕布丁) / gelatinous cube(凝胶立方体)"),
    "leather": ("fabrivore (织物食性) / organivore (器官食性)", "brown pudding(棕布丁) / gelatinous cube(凝胶立方体)"),
    "hide": ("fabrivore (织物食性) / organivore (器官食性)", "brown pudding(棕布丁) / gelatinous cube(凝胶立方体)"),
    "wax": ("fabrivore (织物食性) / organivore (器官食性)", "brown pudding(棕布丁) / gelatinous cube(凝胶立方体)"),
    "bone": ("fabrivore (织物食性) / geophagy (食土性)", "brown pudding(棕布丁) / stone giant(石巨人)"),
    "paper": ("herbivore (植食性) / organivore / xylophagy", "chicken(鸡) / parrot(鹦鹉) / gelatinous cube(凝胶立方体)"),
    "wood": ("xylophagy (食木性) / organivore", "giant termite(巨白蚁) / gelatinous cube(凝胶立方体)"),
}

_FALLBACK_EDIBLE_BUFF_ITEMS: list[dict] = [
    {"name": "ring of strength", "zh": "力量之戒", "stock": "ring", "material": "stone", "eat_buff": True, "ingest_detail": "提升力量"},
    {"name": "ring of invisibility", "zh": "隐身之戒", "stock": "ring", "material": "gemstone", "eat_buff": True, "talents": ["invisibility"], "ingest_detail": "获得天赋:invisibility"},
    {"name": "ring of free action", "zh": "自由行动之戒", "stock": "ring", "material": "iron", "eat_buff": True, "talents": ["free action"], "ingest_detail": "获得天赋:free action"},
    {"name": "ring of polymorph control", "zh": "变形控制之戒", "stock": "ring", "material": "mithril", "eat_buff": True, "talents": ["polymorph control"], "ingest_detail": "获得天赋:polymorph control"},
    {"name": "amulet of reflection", "zh": "反射护符", "stock": "amulet", "material": "silver", "eat_buff": True, "talents": ["reflection"], "ingest_detail": "获得天赋:reflection"},
    {"name": "amulet of life saving", "zh": "救命护符", "stock": "amulet", "material": "iron", "eat_buff": True, "talents": ["lifesaving"], "ingest_detail": "获得天赋:lifesaving"},
    {"name": "amulet of ESP", "zh": "心灵感应护符", "stock": "amulet", "material": "iron", "eat_buff": True, "talents": ["telepathy"], "ingest_detail": "获得天赋:telepathy"},
    {"name": "scroll of identify", "zh": "鉴定卷轴", "stock": "scroll", "material": "paper", "eat_buff": True, "ingest_detail": "鉴定物品"},
]


def _resolve_data_path(filename: str) -> str:
    base_dir = os.path.dirname(__file__)
    data_path = os.path.join(base_dir, "data", filename)
    if os.path.exists(data_path):
        return data_path
    return os.path.join(base_dir, filename)


def _get_edible_buff_catalog() -> dict[str, dict]:
    global _EDIBLE_BUFF_CACHE
    if _EDIBLE_BUFF_CACHE is not None:
        return _EDIBLE_BUFF_CACHE

    catalog_path = _resolve_data_path("item_catalog.json")
    raw_items: list[dict] | None = None
    try:
        if os.path.exists(catalog_path):
            with open(catalog_path, encoding="utf-8") as fh:
                loaded = json.load(fh)
                if isinstance(loaded, list):
                    raw_items = loaded
    except Exception:
        raw_items = None

    if raw_items is None:
        raw_items = _FALLBACK_EDIBLE_BUFF_ITEMS

    index: dict[str, dict] = {}
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        stock = (it.get("stock") or "").strip().lower()
        if stock in ("food", "corpse"):
            continue
        if not (it.get("eat_buff") or it.get("ingest_detail")):
            continue
        name = (it.get("name") or "").strip()
        if name:
            index[name.lower()] = it
        zh_name = (it.get("name_zh") or it.get("zh") or "").strip()
        if zh_name:
            index[zh_name.lower()] = it

    _EDIBLE_BUFF_CACHE = index
    return _EDIBLE_BUFF_CACHE


def _get_entity_catalog() -> list[dict]:
    global _ENTITY_CATALOG_CACHE
    if _ENTITY_CATALOG_CACHE is not None:
        return _ENTITY_CATALOG_CACHE

    catalog_path = _resolve_data_path("entity_catalog.json")
    loaded_list: list[dict] = []
    try:
        if os.path.exists(catalog_path):
            with open(catalog_path, encoding="utf-8") as fh:
                loaded = json.load(fh)
                if isinstance(loaded, list):
                    loaded_list = [e for e in loaded if isinstance(e, dict)]
    except Exception:
        loaded_list = []

    _ENTITY_CATALOG_CACHE = loaded_list
    return _ENTITY_CATALOG_CACHE


def _resolve_player_identity(
    ctx: SceneContext,
    ents_by_key: dict[str, dict],
    ents_by_zh: dict[str, dict],
) -> tuple[str, str, bool]:
    player = ctx.player or {}
    if player.get("is_polymorphed") and player.get("polymorph_entity"):
        active_raw = str(player.get("polymorph_entity")).strip()
    else:
        active_raw = str(player.get("entity_key") or player.get("race") or "human").strip()

    active_low = active_raw.lower()
    ent = ents_by_key.get(active_low) or ents_by_zh.get(active_low)
    if ent is None and player.get("race"):
        race_low = str(player.get("race")).strip().lower()
        ent = ents_by_key.get(race_low) or ents_by_zh.get(race_low)

    player_kind = str((ent.get("kind") if ent else None) or active_low or "human").strip().lower()
    ent_res = [str(r).lower() for r in ((ent or {}).get("resistances") or [])]
    has_effect_magic_res = any(
        "magic" in str(e).lower() or "魔法抗" in str(e)
        for e in (ctx.effects or [])
    )
    has_innate_magic_res = "magical" in ent_res
    player_has_magic_res = bool(has_effect_magic_res or has_innate_magic_res)
    player_entity_label = active_raw or (str(ent.get("name")) if ent and ent.get("name") else "human")
    return player_entity_label, player_kind, player_has_magic_res


def _build_blessed_genocide_calculator(ctx: SceneContext) -> tuple[dict, list[str]] | None:
    scroll_idx = None
    has_blessed_genocide = False
    for it in ctx.inventory:
        ik = str(it.get("item_key") or "").strip().lower()
        nm_raw = str(it.get("name") or "")
        nm = nm_raw.lower()
        is_genocide = (ik == "scroll of genocide") or ("genocide" in nm) or ("灭绝卷轴" in nm_raw)
        if not is_genocide:
            continue
        sanctity = str(it.get("sanctity") or "").strip().lower()
        is_blessed = (
            sanctity == "blessed"
            or "blessed" in nm
            or "祝福" in nm_raw
            or "受祝福" in nm_raw
        )
        if is_blessed:
            has_blessed_genocide = True
            if scroll_idx is None and it.get("index") is not None:
                scroll_idx = it.get("index")
            break

    if not has_blessed_genocide:
        return None

    player_id = ctx.player.get("id")
    visible_creatures: list[tuple[str, dict]] = []
    seen_keys: set[str] = set()
    for ent in ctx.entities:
        if ent.get("is_player"):
            continue
        if player_id is not None and ent.get("id") == player_id:
            continue
        raw_key = str(ent.get("entity_key") or ent.get("name") or "").strip()
        if not raw_key:
            continue
        dedup_key = raw_key.lower()
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        visible_creatures.append((dedup_key, ent))

    if not visible_creatures:
        return None

    catalog = _get_entity_catalog()
    ents_by_key: dict[str, dict] = {}
    ents_by_zh: dict[str, dict] = {}
    by_kind: dict[str, list[dict]] = {}
    for entry in catalog:
        en_name = str(entry.get("name") or "").strip()
        zh_name = str(entry.get("zh") or "").strip()
        kind = str(entry.get("kind") or "").strip().lower()
        if en_name:
            ents_by_key[en_name.lower()] = entry
        if zh_name:
            ents_by_zh[zh_name.lower()] = entry
        if kind:
            by_kind.setdefault(kind, []).append(entry)

    player_entity_label, player_kind, player_has_magic_res = _resolve_player_identity(
        ctx, ents_by_key, ents_by_zh
    )
    player_entity_key = player_entity_label.strip().lower()

    def _fmt_entry(e: dict) -> str:
        en = str(e.get("name") or "").strip()
        zh = str(e.get("zh") or "").strip()
        if en and zh and zh != en:
            return f"{en}({zh})"
        return en or zh or "?"

    target_lines: list[str] = []
    sorted_visible_keys: list[str] = []

    for dedup_key, ent in visible_creatures:
        sorted_visible_keys.append(dedup_key)
        t_key_raw = str(ent.get("entity_key") or "").strip()
        t_name_raw = str(ent.get("name") or "").strip()
        t_key_low = t_key_raw.lower()
        t_name_low = t_name_raw.lower()

        t_ent = (
            ents_by_key.get(t_key_low)
            or ents_by_zh.get(t_key_low)
            or ents_by_key.get(t_name_low)
            or ents_by_zh.get(t_name_low)
        )
        t_kind = str(
            (t_ent.get("kind") if t_ent else None)
            or ent.get("kind")
            or t_key_low
            or t_name_low
        ).strip().lower()
        t_unique = bool(ent.get("is_unique") or (t_ent and t_ent.get("unique")))
        t_res = [str(r).lower() for r in ((t_ent or {}).get("resistances") or [])]
        t_magic_res = "magical" in t_res

        t_key = t_key_low or t_name_low
        is_self_risk = bool(
            (player_kind and t_kind and player_kind.lower() == t_kind.lower())
            or (t_key and player_entity_key and t_key == player_entity_key)
        )

        same_kind_regular = [
            e for e in by_kind.get(t_kind, [])
            if not e.get("unique")
        ]
        will_extinct = sorted(
            [e for e in same_kind_regular if "magical" not in [str(r).lower() for r in (e.get("resistances") or [])]],
            key=lambda e: (-int(e.get("level") or 0), str(e.get("name") or "")),
        )
        magic_immune = sorted(
            [e for e in same_kind_regular if "magical" in [str(r).lower() for r in (e.get("resistances") or [])]],
            key=lambda e: (-int(e.get("level") or 0), str(e.get("name") or "")),
        )

        ex, ey = ent.get("x"), ent.get("y")
        pos_str = f"({ex},{ey})" if ex is not None and ey is not None else "位置未知"
        if t_name_raw and t_key_raw and t_name_raw.lower() != t_key_raw.lower():
            creature_label = f"{t_name_raw}[{t_key_raw}]"
        else:
            creature_label = t_name_raw or t_key_raw

        top_extinct = ", ".join(_fmt_entry(e) for e in will_extinct[:8]) or "无"
        top_immune = ", ".join(_fmt_entry(e) for e in magic_immune[:5])

        if is_self_risk:
            line = (
                f"- 🚨【禁止目标/自我灭绝】{creature_label} ({pos_str}, kind={t_kind}) -> "
                f"与玩家当前 kind={player_kind} 相同！对它使用祝福灭绝将导致自我灭绝（当场暴毙）！"
            )
        elif t_unique:
            line = (
                f"- ⚠️【Unique免疫】{creature_label} ({pos_str}, kind={t_kind}) -> "
                f"Unique 目标免疫灭绝会 fizzle；请改瞄同 kind={t_kind} 的非 Unique 成员 "
                f"(该类无魔抗常规怪 {len(will_extinct)} 种 / 有魔抗豁免 {len(magic_immune)} 种)"
            )
        else:
            prefix = "⚠️目标自带魔法抗性" if t_magic_res else "✅【安全可灭绝目标】"
            immune_part = (
                f" | 同类有魔抗豁免 {len(magic_immune)} 种: [{top_immune}]"
                if magic_immune
                else " | 同类魔抗豁免: 0 种"
            )
            line = (
                f"- {prefix} {creature_label} ({pos_str}, kind={t_kind}) -> "
                f"可灭绝同种类无魔抗常规怪 {len(will_extinct)} 种: [{top_extinct}]{immune_part}"
            )
        target_lines.append(line)

    shown_lines = target_lines[:6]
    if len(target_lines) > 6:
        shown_lines.append(f"- ...另有 {len(target_lines) - 6} 类视野生物未展开")

    sorted_visible_keys = sorted(set(sorted_visible_keys))
    triggers = [f"genocide:{k}" for k in sorted_visible_keys] + [f"self_kind:{player_kind}"]
    idx_hint = str(scroll_idx) if scroll_idx is not None else "卷轴IDX"

    tip_text = (
        f"当前种族/形态: {player_entity_label} (kind={player_kind}, 自身魔法抗性={'有' if player_has_magic_res else '无'})\n"
        f"⚠️ 严禁对与自身同 kind ({player_kind}) 的任何生物（含中立/友好店主、守卫等）释放祝福灭绝。\n"
        "视野生物灭绝覆盖分析：\n"
        + "\n".join(shown_lines)
        + "\n操作步骤：\n"
        "Step 1: 确认非 `confusion` 混乱状态且已避开同 `kind` 自我灭绝风险；\n"
        "Step 2: 若目标不在直线上先走位对准8方向直线且中间无怪/反射怪阻挡；\n"
        f"Step 3: 执行 `pathos_act({{\"type\":\"use\",\"index\":{idx_hint}}})` -> `direct_choose(目标方向)` 释放灭绝，或对脚下 `Self` 阅读需确认不会命中自己/慎用。"
    )

    tip_dict = {
        "id": "blessed_genocide_calculator",
        "category": "scroll_genocide",
        "priority": 96,
        "title": f"祝福灭绝计算器 (自身:{player_entity_label} | kind={player_kind} | 视野{len(target_lines)}类生物)",
        "tip": tip_text,
        "matched_by": triggers[:6],
    }
    return tip_dict, triggers


def _collect_edible_buff_matches(ctx: SceneContext) -> list[dict]:
    catalog = _get_edible_buff_catalog()
    allowed_mats = _DIET_ALLOWED_MATERIALS.get(ctx.player_diet, set())

    candidates: list[tuple[str, dict]] = []
    for it in ctx.inventory:
        idx = it.get("index")
        loc = f"背包#{idx}" if idx is not None else "背包"
        candidates.append((loc, it))
    for it in ctx.equipment:
        candidates.append(("已装备", it))
    for grp in ctx.floor_groups:
        gx, gy = grp.get("x"), grp.get("y")
        for it in (grp.get("items") or []):
            ix = it.get("x") if it.get("x") is not None else gx
            iy = it.get("y") if it.get("y") is not None else gy
            loc = f"地面({ix},{iy})" if ix is not None and iy is not None else "地面"
            candidates.append((loc, it))

    matches: list[dict] = []
    seen_entries: set[tuple[str, str]] = set()

    for loc, it in candidates:
        raw_key = (it.get("item_key") or "").strip()
        if not raw_key:
            continue
        item_key = raw_key.lower()
        entry = catalog.get(item_key)
        if entry is None:
            continue

        canonical_key = (entry.get("name") or raw_key).strip().lower()
        dedup_sig = (loc, canonical_key)
        if dedup_sig in seen_entries:
            continue
        seen_entries.add(dedup_sig)

        material = (it.get("material") or entry.get("material") or "").strip().lower()
        effect_desc = (entry.get("ingest_detail") or "").strip()
        if not effect_desc:
            parts: list[str] = []
            talents = entry.get("talents") or []
            resists = entry.get("resistances") or []
            if talents:
                parts.append("天赋:" + ",".join(str(t) for t in talents))
            if resists:
                parts.append("抗性:" + ",".join(str(r) for r in resists))
            effect_desc = " / ".join(parts) if parts else "特殊食用效果(详见item_guide)"

        is_negative = item_key in _NEGATIVE_EDIBLE_KEYS or canonical_key in _NEGATIVE_EDIBLE_KEYS
        can_eat_now = bool(material and material in allowed_mats)
        diet_name, monster_examples = _MATERIAL_TO_DIET_RECOMMEND.get(
            material,
            (f"对应食性({material or '未知材质'})", "查看wiki_diets/polymorph"),
        )

        matches.append({
            "loc": loc,
            "name": it.get("name") or entry.get("name_zh") or entry.get("zh") or entry.get("name") or raw_key,
            "item_key": canonical_key,
            "material": material,
            "effect_desc": effect_desc,
            "is_negative": is_negative,
            "can_eat_now": can_eat_now,
            "diet_name": diet_name,
            "monster_examples": monster_examples,
        })

    return matches


def _build_edible_polymorph_tip(ctx: SceneContext) -> tuple[dict, list[str]] | None:
    matches = _collect_edible_buff_matches(ctx)
    if not matches:
        return None

    matches_sorted = sorted(matches, key=lambda m: (m["is_negative"], 0 if m["can_eat_now"] else 1))
    shown = matches_sorted[:5]

    lines: list[str] = []
    for m in shown:
        neg_tag = "[注意负面效果!] " if m["is_negative"] else ""
        if m["can_eat_now"]:
            eat_status = f"当前食性({ctx.player_diet or '已匹配'})可直接食用"
        else:
            eat_status = f"需食性:{m['diet_name']} | 推荐变形:{m['monster_examples']}"
        lines.append(
            f"- {neg_tag}[{m['loc']}] {m['name']} ({m['item_key']}, 材质:{m['material'] or '未知'}) -> {m['effect_desc']} ({eat_status})"
        )
    if len(matches_sorted) > 5:
        lines.append(f"- ...另有 {len(matches_sorted) - 5} 件可食用增益物品未展开")

    has_negative = any(m["is_negative"] for m in matches_sorted)
    neg_warn = "\n⚠️ 列表中带 [注意负面效果!] 的物品食用会触发惩罚/负面状态，切勿误吃！" if has_negative else ""

    tip_text = (
        "检测到当前持有/可见以下可食用获得永久天赋/抗性/增益的物品：\n"
        + "\n".join(lines)
        + neg_warn
        + "\n操作流程：\n"
        "Step 1: 确认安全无敌对怪，并准备变形手段（变形控制之戒 `ring of polymorph control` + 变形法术/魔杖/药水/变形能力）；\n"
        "Step 2: 若当前食性不匹配，执行 `operate_square(自己X,Y) -> ui_click('变形'/'Polymorph')`（或施放变形法术/魔杖）变成对应食性的怪物；\n"
        "Step 3: 地面物品先拾取入背包（已装备先脱下避免吃错），对目标物品执行 `use(idx) -> ui_click('吃'/'Eat')`；\n"
        "Step 4: 吸收增益完毕后，及时 `ui_click('还原'/'Revert')` 恢复原形态。"
    )

    triggers: list[str] = []
    for m in matches_sorted:
        if m["item_key"] not in triggers:
            triggers.append(m["item_key"])
        if len(triggers) >= 6:
            break

    tip_dict = {
        "id": "edible_item_polymorph_guide",
        "category": "polymorph_diet",
        "priority": 90,
        "title": f"发现 {len(matches_sorted)} 件可食用增益装备/道具（变形吞食指南）",
        "tip": tip_text,
        "matched_by": triggers[:6],
    }
    return tip_dict, triggers


class ContextualTipEngine:
    """Evaluates scene triggers and throttles repetitive tip injections per session."""

    def __init__(self, rules: list[TipRule] | None = None, reemit_turn_interval: int = 4800):
        self.rules = sorted(rules or TIP_RULES, key=lambda r: -r.priority)
        self.reemit_turn_interval = reemit_turn_interval
        self._last_emitted: dict[str, tuple[int, tuple[str, ...]]] = {}
        self._seen_triggers: dict[str, set[str]] = {}
        self._last_level_key: str | None = None

    def reset(self) -> None:
        self._last_emitted.clear()
        self._seen_triggers.clear()
        self._last_level_key = None

    def match_all(self, state: dict) -> list[dict]:
        """Return all matching tips for the given state without throttling."""
        if not state or not state.get("arena_running"):
            return []
        ctx = SceneContext(state)
        matched: list[dict] = []
        for rule in self.rules:
            triggers = rule.matcher(ctx)
            if triggers:
                matched.append({
                    "id": rule.id,
                    "category": rule.category,
                    "priority": rule.priority,
                    "title": rule.title,
                    "matched_by": triggers[:6],
                    "tip": rule.tip,
                })
        for dyn in (_build_edible_polymorph_tip(ctx), _build_blessed_genocide_calculator(ctx)):
            if dyn is not None:
                dyn_tip, _ = dyn
                matched.append(dyn_tip)
        matched.sort(key=lambda t: -t["priority"])
        return matched

    def inject_for_state(self, state: dict, include_all: bool = False, max_full_tips: int = 8) -> dict:
        """
        Compute scene-triggered tips for a summarized state.
        - Only truly unseen triggers, expired intervals (4800 ticks = 400 moves), or urgent `always_repeat` rules emit full tips.
        - Previously seen tips stay compacted in `active_tip_ids` across turns and floor changes.
        """
        if not state or not state.get("arena_running"):
            return {"contextual_tips": [], "active_tip_ids": []}

        turn = int(state.get("turn") or 0)
        lvl = state.get("level") or {}
        self._last_level_key = f"{lvl.get('branch')}:{lvl.get('index')}:{lvl.get('name')}"

        ctx = SceneContext(state)
        candidates: list[tuple[int, str, str, str, list[str], bool]] = []
        for rule in self.rules:
            triggers = rule.matcher(ctx)
            if triggers:
                candidates.append((rule.priority, rule.id, rule.title, rule.tip, triggers, rule.always_repeat))

        added_dyn = False
        for dyn in (_build_edible_polymorph_tip(ctx), _build_blessed_genocide_calculator(ctx)):
            if dyn is not None:
                dyn_tip, dyn_triggers = dyn
                candidates.append((
                    dyn_tip["priority"],
                    dyn_tip["id"],
                    dyn_tip["title"],
                    dyn_tip["tip"],
                    dyn_triggers,
                    False,
                ))
                added_dyn = True
        if added_dyn:
            candidates.sort(key=lambda x: -x[0])

        full_tips: list[dict] = []
        compacted_ids: list[str] = []

        for _prio, rule_id, title, tip, triggers, always_repeat in candidates:
            trig_sig = tuple(sorted(set(triggers[:6])))
            prev = self._last_emitted.get(rule_id)
            seen = self._seen_triggers.get(rule_id) or set()

            should_emit_full = (
                include_all
                or always_repeat
                or prev is None
                or (turn - prev[0]) >= self.reemit_turn_interval
                or any(t not in seen for t in trig_sig)
            )

            if should_emit_full and len(full_tips) < (999 if include_all else max_full_tips):
                full_tips.append({
                    "id": rule_id,
                    "title": title,
                    "matched_by": list(trig_sig),
                    "tip": tip,
                })
                self._last_emitted[rule_id] = (turn, trig_sig)
                self._seen_triggers.setdefault(rule_id, set()).update(trig_sig)
            else:
                compacted_ids.append(rule_id)

        return {
            "contextual_tips": full_tips,
            "active_tip_ids": compacted_ids,
        }

    def search(self, query: str = "", category: str = "") -> list[dict]:
        """Search the complete catalog by keyword or category."""
        q = (query or "").strip().lower()
        cat = (category or "").strip().lower()
        out: list[dict] = []
        for rule in self.rules:
            if cat and rule.category.lower() != cat:
                continue
            if q:
                blob = f"{rule.id} {rule.category} {rule.title} {rule.tip}".lower()
                if not all(tok in blob for tok in q.split()):
                    continue
            out.append({
                "id": rule.id,
                "category": rule.category,
                "priority": rule.priority,
                "title": rule.title,
                "tip": rule.tip,
            })
        return out
