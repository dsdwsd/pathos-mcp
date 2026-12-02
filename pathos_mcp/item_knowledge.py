"""
Pathos Item Catalog, Wiki Encyclopedia, Pool Math & Category Buying Guide.

All numbers and Wiki entries are extracted 1:1 from:
- PathosItems.cs (649 items: hands, skill, dice, damage_type, boosts, boost_attributes, versus, detonations, on_hit)
- PathosEntities.cs (691 entities: resistances, weaknesses, mat_vulnerabilities, talents, conveyance)
- PathosAttributes/Properties/Elements/Punishments/Afflictions/Classes/Skills/Races & zh-Simplified.Dictionary
"""

from __future__ import annotations

import json
import os
from typing import Any

_BASE_DIR = os.path.dirname(__file__)


def _resolve_data_path(filename: str) -> str:
    data_path = os.path.join(_BASE_DIR, "data", filename)
    if os.path.exists(data_path):
        return data_path
    return os.path.join(_BASE_DIR, filename)


_CATALOG_PATH = _resolve_data_path("item_catalog.json")
try:
    with open(_CATALOG_PATH, encoding="utf-8") as _f:
        ITEM_CATALOG: list[dict[str, Any]] = json.load(_f)
except Exception:
    ITEM_CATALOG = []

ITEM_BY_NAME: dict[str, dict[str, Any]] = {
    (it.get("name") or "").lower(): it for it in ITEM_CATALOG if it.get("name")
}

_ENTITIES_PATH = _resolve_data_path("entity_catalog.json")
try:
    with open(_ENTITIES_PATH, encoding="utf-8") as _ef:
        ENTITY_CATALOG: list[dict[str, Any]] = json.load(_ef)
except Exception:
    ENTITY_CATALOG = []

_WIKI_PATH = _resolve_data_path("wiki_catalog.json")
try:
    with open(_WIKI_PATH, encoding="utf-8") as _wf:
        WIKI_CATALOG: dict[str, list[dict[str, Any]]] = json.load(_wf)
except Exception:
    WIKI_CATALOG = {}

_SPELLS_PATH = _resolve_data_path("spells_progression.json")
try:
    with open(_SPELLS_PATH, encoding="utf-8") as _sf:
        _SPELLS_DICT: dict[str, dict[str, Any]] = json.load(_sf)
    if _SPELLS_DICT and "spells" not in WIKI_CATALOG:
        WIKI_CATALOG["spells"] = [{"name": k, **v} for k, v in _SPELLS_DICT.items()]
except Exception:
    pass

GOLEM_RECIPES: dict[str, str] = {
    "adamantine_golem(精金傀儡)": "精金长剑/斧/巨斧/巨剑/板甲/双手剑/马刀 (adamantine)",
    "clay_golem(粘土傀儡)": "石头 rock (clay)",
    "crystal_golem(水晶傀儡)": "水晶板甲/水晶球/二锂水晶 (crystal)",
    "diamond_golem(钻石傀儡)": "钻石 diamond (gemstone)",
    "emerald_golem(祖母绿傀儡)": "祖母绿 emerald (gemstone)",
    "flesh_golem(血肉傀儡)": "大块肉 huge chunk of meat (animal)",
    "glass_golem(玻璃傀儡·反射一切射线!)": "各色玻璃珠 glass bauble (glass)",
    "gold_golem(黄金傀儡)": "金币 gold coin (gold)",
    "iron_golem(铁傀儡)": "铁链/板甲/铁鞋/长剑/双手剑/马刀 (iron)",
    "leather_golem(皮傀儡)": "皮甲/皮斗篷/皮夹克/皮手套 (leather)",
    "mithril_golem(秘银傀儡)": "精灵秘银衫/矮人秘银衫/卓尔秘银衫/秘银盾/马铠/武器 (mithril)",
    "paper_golem(纸傀儡)": "空白卷轴 / 空白书 (paper)",
    "pearl_golem(珍珠傀儡)": "珍珠 pearl (gemstone)",
    "plastic_golem(塑料傀儡)": "照相机/苍蝇拍/橡胶管/冰箱/塑料剑 (plastic)",
    "rope_golem(绳傀儡)": "麻袋 sack (cloth)",
    "ruby_golem(红宝石傀儡)": "红宝石 ruby (gemstone)",
    "sapphire_golem(蓝宝石傀儡)": "蓝宝石 sapphire (gemstone)",
    "snow_golem(雪傀儡)": "胡萝卜 carrot (ice)",
    "stone_golem(石傀儡)": "抗石化护符/燧石/石棒 (stone)",
    "straw_golem(稻草傀儡)": "煎饼/圣饼/口粮/幸运饼干/兰巴斯/三明治/玉米饼 (vegetable)",
    "topaz_golem(黄玉傀儡)": "黄玉 topaz (gemstone)",
    "wax_golem(蜡傀儡)": "蜡烛/魔法蜡烛 (wax)",
    "wood_golem(木傀儡)": "短杖 quarterstaff / 箱子 chest (wood)",
}


CATEGORY_ALIASES: dict[str, tuple[str, str]] = {
    "scroll": ("stock", "scroll"),
    "scrolls": ("stock", "scroll"),
    "卷轴": ("stock", "scroll"),
    "potion": ("stock", "potion"),
    "potions": ("stock", "potion"),
    "药水": ("stock", "potion"),
    "wand": ("stock", "wand"),
    "wands": ("stock", "wand"),
    "法杖": ("stock", "wand"),
    "ring": ("type", "Ring"),
    "rings": ("type", "Ring"),
    "戒指": ("type", "Ring"),
    "earwear": ("type", "Earwear"),
    "earring": ("type", "Earwear"),
    "耳环": ("type", "Earwear"),
    "book": ("stock", "book"),
    "books": ("stock", "book"),
    "魔法书": ("stock", "book"),
    "boots": ("type", "Boots"),
    "shoe": ("type", "Boots"),
    "shoes": ("type", "Boots"),
    "鞋子": ("type", "Boots"),
    "靴子": ("type", "Boots"),
    "gloves": ("type", "Gloves"),
    "glove": ("type", "Gloves"),
    "手套": ("type", "Gloves"),
    "cloak": ("type", "Cloak"),
    "cloaks": ("type", "Cloak"),
    "斗篷": ("type", "Cloak"),
    "amulet": ("stock", "amulet"),
    "amulets": ("stock", "amulet"),
    "护符": ("stock", "amulet"),
    "helmet": ("type", "Helmet"),
    "helmets": ("type", "Helmet"),
    "头盔": ("type", "Helmet"),
    "shield": ("type", "Shield"),
    "shields": ("type", "Shield"),
    "盾牌": ("type", "Shield"),
    "suit": ("type", "Suit"),
    "armour": ("type", "Suit"),
    "胸甲": ("type", "Suit"),
    "bag": ("type", "Bag"),
    "bags": ("type", "Bag"),
    "背包": ("type", "Bag"),
    "袋": ("type", "Bag"),
    "eyewear": ("type", "Eyewear"),
    "眼镜": ("type", "Eyewear"),
    "instrument": ("type", "Instrument"),
    "乐器": ("type", "Instrument"),
    "key": ("type", "SkeletonKey"),
    "钥匙": ("type", "SkeletonKey"),
    "tool": ("stock", "tool"),
    "工具": ("stock", "tool"),
    "artifact": ("grade", "artifact"),
    "artifacts": ("grade", "artifact"),
    "神器": ("grade", "artifact"),
    "food": ("stock", "food"),
    "foods": ("stock", "food"),
    "食物": ("stock", "food"),
    "weapon": ("stock", "weapon"),
    "weapons": ("stock", "weapon"),
    "武器": ("stock", "weapon"),
    "melee": ("type", "MeleeWeapon"),
    "近战": ("type", "MeleeWeapon"),
    "reach": ("type", "ReachWeapon"),
    "polearm": ("type", "ReachWeapon"),
    "长柄": ("type", "ReachWeapon"),
    "ranged": ("type", "RangedWeapon"),
    "远程": ("type", "RangedWeapon"),
    "thrown": ("type", "ThrownWeapon"),
    "投掷": ("type", "ThrownWeapon"),
}

WIKI_CATEGORY_MAP: dict[str, str] = {
    "attribute": "attributes",
    "attributes": "attributes",
    "属性": "attributes",
    "property": "properties",
    "properties": "properties",
    "talent": "properties",
    "talents": "properties",
    "天赋": "properties",
    "element": "elements",
    "elements": "elements",
    "元素": "elements",
    "punishment": "punishments",
    "punishments": "punishments",
    "惩罚": "punishments",
    "affliction": "afflictions",
    "afflictions": "afflictions",
    "疾病": "afflictions",
    "class": "classes",
    "classes": "classes",
    "职业": "classes",
    "skill": "skills",
    "skills": "skills",
    "技能": "skills",
    "race": "races",
    "races": "races",
    "种族": "races",
    "trap": "traps",
    "traps": "traps",
    "陷阱": "traps",
    "shrine": "shrines",
    "shrines": "shrines",
    "神龛": "shrines",
    "diet": "diets",
    "diets": "diets",
    "食性": "diets",
    "吃什么": "diets",
    "polymorph": "polymorph_forms",
    "morph": "polymorph_forms",
    "变形": "polymorph_forms",
    "变身": "polymorph_forms",
    "material": "materials",
    "materials": "materials",
    "材质": "materials",
    "evolution": "evolutions",
    "evolutions": "evolutions",
    "进化": "evolutions",
    "shop": "shops",
    "shops": "shops",
    "商店": "shops",
    "spell": "spells",
    "spells": "spells",
    "法术": "spells",
}

SHOP_BULK_BUY_GUIDE: dict[str, Any] = {
    "summary": (
        "按【源码品池大小 × 毕业出货率 × Polypile同部位锁池(Asset.CanPolymorph) × 吃装备/洗白再生价值 × 金币成本】综合评估，"
        "批量购买这7大类的【前三优先级】为：\n"
        "【第1梯队(并列Top1): 手套(Gloves) & 鞋子(Boots)】—— Polypile 暴富第一黑马！\n"
        "  - Asset.CanPolymorph 严格按 Stock+ItemType+Grade+Charges+Storage 五重锁池(只同部位互变)！\n"
        "  - 手套全池仅 6 种(均价43金/均精华75.8)，花 8 金买皮手套一变形有 63.2%(非诅咒力量/敏捷/掘地) ~ 78.9%(含解诅咒相位手套) 直接出神装(仅1种笨拙陷阱)！\n"
        "  - 鞋子全池仅 11 种(均价31.3金/均精华52.7)，花 8 金买短靴变形有 51.4%(非诅咒速度/飞行/负重/跳跃/精灵靴) ~ 62.6%(含漂浮靴) 出神装！50金速度靴拆150精华性价比全游顶格。\n"
        "【第2位: 卷轴(Scrolls)】—— 功能与再生天花板(32种, 均价145.3金, 均精华40.2)！\n"
        "  - 权重极度偏向神卡：鉴定(185)+强化(143)+启蒙(99)+移除诅咒(65)+传送(55)+魔图/毁灭/召唤(各45)占大半壁江山；\n"
        "  - 任意垃圾卷轴丢水格/喷泉 100% 变白纸再用神笔/巫女重写，强化/灭绝/谋杀/训练/复制单张仅重50却给100精华。\n"
        "【第3位: 戒指(Rings) 与 药水(Potions) 按阶段争第3】\n"
        "  - 若已能变身食金/食石或手握吞噬卷轴，【戒指(34种均权rar=100, 均价165.4, 有效词条率94.1%)】稳居第3——耳环(Earwear)不混入戒指池，5种属性+1~3戒指/自由行动/传送控制/变形控制/生命恢复/念力控制/隐身/四抗极易出，吃掉直接永久固化属性天赋；\n"
        "  - 若偏重前期续航/洗水祝福/控场或缺乏圣水，【药水(33种, 均价160.6)】居第3——能力提升(祝福全属性+1)/洞察/超强感知/隐身/全治疗/升级药水收益爆炸，且垃圾药水可水格100%洗成清水转圣水。\n"
        "【第6位: 法杖(Wands)】(32种均价198.4, 需带充能才能同池互变, 虽有死杖/盗窃/变形/取消/挖掘, 但成本高且废杖不能洗水再生)；\n"
        "【第7位: 魔法书(Books)】(62种均价341.1金, 池子最大、7级书700金最贵, 仅在缺关键法术/冲星或拿50金空白之书/100金1级书Polypile抽7级书时才买)。"
    ),
    "top3": [
        "1. 手套(Gloves, 6种/均价43金/8金皮手套变形63.2%~78.9%出神装) & 鞋子(Boots, 11种/均价31.3金/8金短靴变形51.4%出神靴)",
        "2. 卷轴(Scrolls, 32种/均价145.3金/神卡权重最高且可水洗再生)",
        "3. 戒指(Rings, 34种/70.6%非诅咒可吃词条或天赋) / 药水(Potions, 32种/可水洗转圣水)",
    ],
}

_BOOST_LABELS = {
    "damage": "强化增幅全部近战/远程伤害(+1/强化)",
    "attack": "强化增幅命中(+1/强化)",
    "defence": "强化增幅防御(+1/强化)",
    "speed": "强化增幅速度(+0.25/强化)",
    "encumbrance": "强化增幅负重上限",
}
_HANDS_ZH = {"one_handed": "单手", "two_handed": "双手", "thrown": "投掷"}
_DMG_TYPE_ZH = {"bludgeon": "钝击", "pierce": "穿刺", "slash": "劈砍"}
_ELEM_ZH = {
    "acid": "强酸", "cold": "寒冷", "digging": "挖掘", "disintegrate": "解离",
    "drain": "吸取", "fire": "火焰", "force": "力场", "magical": "魔法",
    "necrotic": "死灵", "petrify": "石化", "physical": "物理", "poison": "毒素",
    "shock": "电击", "sleep": "睡眠", "water": "水",
}
_DIET_ZH = {
    "carnivore": "肉食性", "fabrivore": "布食性", "geophagy": "土食性",
    "hematophagy": "吸血", "herbivore": "植食性", "inediate": "不进食",
    "lithivore": "石食性", "metalivore": "金属食性", "omnivore": "杂食性",
    "organivore": "有机食品食性", "xylophagy": "木食性",
}
_PROP_ZH = {
    "aggravation": "好战", "appraisal": "评价", "beatitude": "祝福",
    "berserking": "狂暴", "blindness": "失明", "blinking": "闪现",
    "cannibalism": "食人", "clairvoyance": "洞察", "clarity": "清晰",
    "conflict": "冲突", "confusion": "混乱", "dark_vision": "夜视",
    "deafness": "失聪", "deflection": "防护", "displacement": "分身",
    "fainting": "昏迷", "fear": "恐惧", "flight": "飞行",
    "free_action": "自由行动", "fumbling": "笨拙", "hallucination": "幻觉",
    "hunger": "饥饿", "inebriation": "踉跄", "invisibility": "隐身",
    "jumping": "跳跃", "levitation": "漂浮", "life_regeneration": "生命恢复",
    "lifesaving": "生命拯救", "mana_regeneration": "魔力恢复", "narcolepsy": "嗜睡",
    "paralysis": "麻痹", "petrifying": "石化", "phasing": "相位转移",
    "polymorph": "变形", "polymorph_control": "变形控制", "quickness": "迅捷",
    "rage": "暴怒", "reflection": "反射", "searching": "搜索",
    "see_invisible": "隐身侦测", "sickness": "疾病", "silence": "沉默",
    "sleeping": "睡眠", "slippery": "润滑", "slow_digestion": "缓慢代谢",
    "slowness": "缓慢", "stealth": "潜行", "stunned": "眩晕",
    "sustain_ability": "能力维持", "telekinesis": "念力控制", "telepathy": "心灵感应",
    "teleport_control": "传送控制", "teleportation": "传送", "tunnelling": "隧道挖掘",
    "unchanging": "不变", "vitality": "活力", "warning": "警告",
}
_SKILL_ZH = {
    "abjuration": "防护术", "axe": "战斧", "bartering": "交易", "bow": "弓",
    "clerical": "圣灵术", "club": "棍棒", "conjuration": "唤灵系", "crafting": "工艺",
    "crossbow": "弩", "dart": "飞镖", "disc": "投掷物", "divination": "占卜术",
    "dual_wielding": "副手武器", "enchantment": "控惑术", "evocation": "塑能术",
    "firearms": "火器", "flail": "连枷", "hammer": "战锤", "heavy_armour": "重甲",
    "heavy_blade": "重刃", "lance": "骑枪", "light_armour": "轻甲",
    "light_blade": "轻刃", "literacy": "阅读", "locks": "开锁", "mace": "钉头锤",
    "medium_armour": "中甲", "medium_blade": "中刃", "music": "演奏",
    "necromancy": "亡灵术", "pick": "鹤嘴锄", "polearm": "长柄武器",
    "riding": "骑乘", "sling": "投石器", "spear": "矛", "staff": "手杖",
    "swimming": "游泳", "transmutation": "变化术", "traps": "陷阱",
    "unarmed_combat": "徒手格斗", "whip": "鞭",
}


def _zh_prop(p: str) -> str:
    k = str(p).lower().replace(" ", "_")
    return _PROP_ZH.get(k, p)


def _zh_elem(e: str) -> str:
    return _ELEM_ZH.get(str(e).lower(), e)


def _zh_skill(s: str) -> str:
    k = str(s).lower().replace(" ", "_")
    return _SKILL_ZH.get(k, s)


def _zh_inline(text: str) -> str:
    out = str(text)
    for k, v in _PROP_ZH.items():
        if k in out:
            out = out.replace(k, v)
    for k, v in _ELEM_ZH.items():
        if k in out:
            out = out.replace(k, v)
    return out


def _format_entity_summary(e: dict[str, Any], include_full: bool = True) -> dict[str, Any]:
    diet_raw = e.get("diet")
    res: dict[str, Any] = {
        "name": e.get("name"),
        "zh": e.get("zh"),
        "kind": e.get("kind"),
        "level": e.get("level"),
        "speed": e.get("speed"),
        "defence": e.get("defence"),
        "base_stats": e.get("base_stats"),
        "limit_stats": e.get("limit_stats"),
        "life_adv": e.get("life_adv"),
        "mana_adv": e.get("mana_adv"),
        "diet": diet_raw,
        "diet_zh": _DIET_ZH.get(str(diet_raw or "").lower(), diet_raw),
        "can_eat_materials": e.get("can_eat_materials"),
        "anatomy": e.get("anatomy"),
        "talents": e.get("talents"),
        "talents_zh": [_zh_prop(t) for t in (e.get("talents") or [])],
        "resistances": e.get("resistances"),
        "resistances_zh": [_zh_elem(r) for r in (e.get("resistances") or [])],
        "weaknesses": e.get("weaknesses"),
        "weaknesses_zh": [_zh_elem(w) for w in (e.get("weaknesses") or [])],
        "mat_vulnerabilities": e.get("mat_vulnerabilities"),
        "grimoire": e.get("grimoire"),
        "attacks": e.get("attacks"),
        "retaliations": [_zh_inline(r) for r in (e.get("retaliations") or [])],
    }
    if include_full:
        res["conveyance"] = [_zh_inline(c) for c in (e.get("conveyance") or [])]
    return res


def _describe_item_brief(it: dict[str, Any]) -> str:
    tags: list[str] = []
    if it.get("hands"):
        h = _HANDS_ZH.get(it["hands"], it["hands"])
        sk = _zh_skill(it["skill"]) if it.get("skill") else ""
        tags.append(f"{h}/{sk}" if sk else h)
    elif it.get("skill"):
        tags.append(f"技能:{_zh_skill(it['skill'])}")
    if it.get("damage_dice"):
        dt = _DMG_TYPE_ZH.get(str(it.get("damage_type") or "").lower(), it.get("damage_type") or "")
        de = _zh_elem(it.get("damage_element") or "")
        tags.append(f"伤:{it['damage_dice']} {dt}/{de}".strip("/ "))
    if it.get("attack_mod"):
        tags.append(f"命中{it['attack_mod']:+d}")
    if it.get("defence") is not None:
        mods = []
        if it.get("pierce_mod"):
            mods.append(f"穿{it['pierce_mod']:+d}")
        if it.get("slash_mod"):
            mods.append(f"劈{it['slash_mod']:+d}")
        if it.get("bludgeon_mod"):
            mods.append(f"钝{it['bludgeon_mod']:+d}")
        ms = ("(" + "/".join(mods) + ")") if mods else ""
        tags.append(f"防:{it['defence']}{ms}")
    if it.get("fixed_range"):
        tags.append(f"射程:{it['fixed_range']}")
    if it.get("burst_rate"):
        tags.append(f"连发x{it['burst_rate']}")
    if it.get("reach"):
        tags.append(f"攻击距:{it['reach']}格")
    if it.get("infinite_quantity"):
        tags.append("无限量")
    if it.get("origin_race"):
        tags.append(f"同族({it['origin_race']})+1")
    if it.get("talents"):
        tags.append("天赋:" + "/".join(_zh_prop(t) for t in it["talents"]))
    if it.get("resistances"):
        tags.append("抗性:" + "/".join(_zh_elem(r) for r in it["resistances"]))
    boosts = list(it.get("boosts") or [])
    if it.get("enc_boost") and "encumbrance" not in boosts:
        boosts.append("encumbrance")
    if it.get("spd_boost") and "speed" not in boosts:
        boosts.append("speed")
    if it.get("atk_boost") and "attack" not in boosts:
        boosts.append("attack")
    if it.get("def_boost") and "defence" not in boosts:
        boosts.append("defence")
    for b in boosts:
        tags.append(_BOOST_LABELS.get(b, f"{b}_boost"))
    if it.get("boost_attributes"):
        attr_zh = {"strength": "力量", "dexterity": "敏捷", "constitution": "体质", "intelligence": "智力", "wisdom": "感知", "charisma": "魅力"}
        tags.append("强化加属性:" + "/".join(attr_zh.get(a, a) for a in it["boost_attributes"]) + "(+1点/强化,每+2=+1修正)")
    if it.get("cripple_attributes"):
        attr_zh = {"strength": "力量", "dexterity": "敏捷", "constitution": "体质", "intelligence": "智力", "wisdom": "感知", "charisma": "魅力"}
        tags.append("锁死属性:" + "/".join(attr_zh.get(a, a) for a in it["cripple_attributes"]) + "=3")
    if it.get("versus"):
        vs_parts = [f"特攻 {','.join(v['targets'])} +{v['dice']} {_zh_elem(v['element'])}" for v in it["versus"]]
        tags.append(";".join(vs_parts))
    if it.get("on_hit"):
        tags.append(f"命中特效:{_zh_inline(it['on_hit'])}")
    if it.get("detonations"):
        tags.append("爆炸:" + "/".join(it["detonations"]))
    if it.get("evoke_effect"):
        tags.append(f"主动:{_zh_inline(it['evoke_effect'])}")
    if it.get("use_effect"):
        tags.append(f"使用:{_zh_inline(it['use_effect'])}")
    if it.get("ingest_detail"):
        tags.append(f"吃掉:{_zh_inline(it['ingest_detail'])}")
    elif it.get("eat_buff"):
        tags.append("可吃出增益")
    if it.get("nutrition") and it.get("stock") == "food":
        tags.append(f"营养:{it['nutrition']}")
    if it.get("cursed_default"):
        tags.append("默认诅咒!")
    tag_s = f" [{' | '.join(tags)}]" if tags else ""
    zh = it.get("zh") or it["name"]
    label = f"{it['name']}({zh})" if zh != it["name"] else it["name"]
    return f"{label} 价={it['price']} 精={it['essence']} 权={it['rarity']}{tag_s}"


def _search_wiki(toks: list[str], section: str = "") -> list[dict[str, Any]]:
    sections = [section] if section else list(WIKI_CATALOG.keys())
    hits: list[dict[str, Any]] = []
    for sec in sections:
        for entry in WIKI_CATALOG.get(sec, []):
            blob = json.dumps(entry, ensure_ascii=False).lower()
            if not toks or all(t in blob for t in toks):
                hits.append({"section": sec, **entry})
    return hits


def _entity_search_blob(e: dict[str, Any]) -> str:
    summary = _format_entity_summary(e, include_full=True)
    return json.dumps({**e, **summary}, ensure_ascii=False).lower()


def _item_search_blob(it: dict[str, Any]) -> str:
    return (json.dumps(it, ensure_ascii=False) + " " + _describe_item_brief(it)).lower()


def summarize_category(field: str, value: str, include_all_items: bool = False, query: str = "") -> dict[str, Any]:
    matched = [
        it for it in ITEM_CATALOG
        if str(it.get(field, "")).lower() == value.lower()
    ]
    if query:
        toks = query.lower().split()
        matched = [
            it for it in matched
            if all(t in _item_search_blob(it) for t in toks)
        ]
    if field != "grade":
        non_art = [it for it in matched if it.get("grade") != "artifact"]
    else:
        non_art = matched

    pool = [it for it in non_art if it.get("rarity", 0) > 0]
    tot_r = sum(it["rarity"] for it in pool) or 1
    prices = [it["price"] for it in pool if it.get("price", 0) > 0]
    essences = [it["essence"] for it in pool]

    def _is_good(x: dict[str, Any]) -> bool:
        return bool(
            (x.get("talents") or x.get("resistances") or x.get("eat_buff") or x.get("enc_boost")
             or x.get("spd_boost") or x.get("boosts") or x.get("boost_attributes") or x.get("versus"))
            and not x.get("cursed_default")
        )

    good_items = [it for it in pool if _is_good(it)]
    cursed_items = [it for it in pool if it.get("cursed_default")]
    top_essence = sorted(pool, key=lambda x: (-x.get("essence", 0), x.get("price", 9999)))[:8]

    out: dict[str, Any] = {
        "category": f"{field}={value}",
        "total_items": len(non_art),
        "polypile_shop_pool_count": len(pool),
        "avg_price": round(sum(prices) / len(prices), 1) if prices else 0,
        "avg_essence": round(sum(essences) / len(essences), 1) if essences else 0,
        "good_rate_pct": round(100.0 * sum(x["rarity"] for x in good_items) / tot_r, 1),
        "cursed_trap_pct": round(100.0 * sum(x["rarity"] for x in cursed_items) / tot_r, 1),
        "key_items": [_describe_item_brief(x) for x in sorted(good_items, key=lambda r: (-r["rarity"], -r["price"]))[:18]],
        "cursed_or_traps": [_describe_item_brief(x) for x in cursed_items],
        "best_essence_efficiency": [_describe_item_brief(x) for x in top_essence[:6]],
    }
    if include_all_items or len(non_art) <= 25:
        out["all_items"] = [_describe_item_brief(x) for x in sorted(non_art, key=lambda r: (-r["rarity"], r["price"]))]
    if field == "stock" and value == "weapon" and not query:
        art_weapons = [it for it in matched if it.get("grade") == "artifact"]
        out["artifact_weapons_count"] = len(art_weapons)
        out["artifact_weapons"] = [_describe_item_brief(x) for x in art_weapons]
    return out


def query_item_guide(category: str = "", query: str = "") -> dict[str, Any]:
    cat = (category or "").strip().lower()
    q = (query or "").strip().lower()
    toks = q.split() if q else []

    if cat in ("shop_buy_ranking", "ranking", "buy", "扫货", "购买", "排行"):
        return {
            "mode": "shop_bulk_buy_ranking",
            **SHOP_BULK_BUY_GUIDE,
            "categories_comparison": [
                summarize_category("type", "Gloves"),
                summarize_category("type", "Boots"),
                summarize_category("stock", "scroll"),
                summarize_category("type", "Ring"),
                summarize_category("stock", "potion"),
                summarize_category("stock", "wand"),
                summarize_category("stock", "book"),
            ],
        }

    if cat in ("recipe", "recipes", "golem", "配方", "魔像"):
        return {
            "mode": "golem_figurine_recipes",
            "tip": "对下列物品使用 magic figurine(魔法小模型) 可精准制造对应高战力友方魔像(其中 glass_golem 天生自带全射线反射!)",
            "total": len(GOLEM_RECIPES),
            "recipes": GOLEM_RECIPES,
        }

    if cat in ("wiki", "百科"):
        wiki_hits = _search_wiki(toks)
        item_hits = [
            _describe_item_brief(it) + f" [{it['stock']}/{it['type']}/{it['material']}]"
            for it in ITEM_CATALOG
            if not toks or all(t in _item_search_blob(it) for t in toks)
        ][:25]
        return {
            "mode": "wiki_encyclopedia",
            "query": query,
            "wiki_count": len(wiki_hits),
            "wiki_entries": wiki_hits[:40],
            "item_matches": item_hits if toks else [],
        }

    if cat in ("polymorph", "morph", "变形", "变身"):
        # Combine static polymorph recommendations with dynamic query over all non-unique entities
        wiki_hits = _search_wiki([], section="polymorph_forms")
        dyn_hits = []
        if toks:
            for e in ENTITY_CATALOG:
                if e.get("unique"):
                    continue
                eblob = _entity_search_blob(e)
                if all(t in eblob for t in toks):
                    dyn_hits.append(_format_entity_summary(e, include_full=False))
        else:
            for e in ENTITY_CATALOG:
                if e.get("unique"):
                    continue
                hands = (e.get("anatomy") or {}).get("hands")
                atks = e.get("attacks") or []
                tals = e.get("talents") or []
                if (hands and len(atks) >= 3) or ("phasing" in tals) or ("reflection" in tals):
                    entry = _format_entity_summary(e, include_full=False)
                    entry["hands"] = hands
                    entry["attack_count"] = len(atks)
                    dyn_hits.append(entry)
            dyn_hits.sort(key=lambda x: (-x.get("attack_count", 0), -(x.get("level") or 0)))
        return {
            "mode": "wiki_polymorph_forms",
            "query": query,
            "count": len(wiki_hits),
            "entries": wiki_hits,
            "matching_non_unique_forms_count": len(dyn_hits),
            "matching_non_unique_forms": dyn_hits[:25],
        }

    if cat in WIKI_CATEGORY_MAP:
        sec = WIKI_CATEGORY_MAP[cat]
        wiki_hits = _search_wiki(toks, section=sec)
        return {
            "mode": f"wiki_{sec}",
            "query": query,
            "count": len(wiki_hits),
            "entries": wiki_hits[:45],
        }

    if cat in ("entity", "entities", "monster", "monsters", "怪物", "图鉴"):
        ent_hits = []
        for e in ENTITY_CATALOG:
            blob = _entity_search_blob(e)
            if all(t in blob for t in toks):
                ent_hits.append(_format_entity_summary(e, include_full=True))
        return {
            "mode": "entity_encyclopedia",
            "query": query,
            "count": len(ent_hits),
            "entities": ent_hits[:30],
        }

    if cat in CATEGORY_ALIASES:
        field, val = CATEGORY_ALIASES[cat]
        res = summarize_category(field, val, include_all_items=True, query=query)
        res["mode"] = "category_guide"
        return res

    if q:
        for alias, (field, val) in CATEGORY_ALIASES.items():
            if q == alias:
                res = summarize_category(field, val, include_all_items=True)
                res["mode"] = "category_guide"
                return res

        hits = []
        for it in ITEM_CATALOG:
            blob = _item_search_blob(it)
            if all(t in blob for t in toks):
                hits.append(_describe_item_brief(it) + f" [{it['stock']}/{it['type']}/{it['material']}]")
        ent_hits = []
        for e in ENTITY_CATALOG:
            eblob = _entity_search_blob(e)
            if all(t in eblob for t in toks):
                ent_hits.append(_format_entity_summary(e, include_full=False))
        wiki_hits = _search_wiki(toks)
        out: dict[str, Any] = {
            "mode": "item_search",
            "query": query,
            "count": len(hits),
            "items": hits[:40],
        }
        if ent_hits:
            out["entity_matches"] = ent_hits[:10]
        if wiki_hits:
            out["wiki_matches"] = wiki_hits[:15]
        return out

    return {
        "mode": "overview",
        **SHOP_BULK_BUY_GUIDE,
        "available_categories": sorted(set(
            k for k in CATEGORY_ALIASES.keys()
            if k.isascii() and (
                k.endswith("s") or k in (
                    "scroll", "potion", "wand", "ring", "book", "food",
                    "weapon", "melee", "reach", "ranged", "thrown",
                    "boots", "gloves", "cloak", "amulet", "helmet",
                    "shield", "suit", "bag", "eyewear", "instrument",
                    "key", "tool", "artifact",
                )
            )
        )) + ["recipe", "entity", "wiki", "attribute", "property", "element", "punishment", "affliction", "class", "skill", "race", "trap", "shrine", "diet", "polymorph", "material", "evolution", "shop", "spell"],
    }
