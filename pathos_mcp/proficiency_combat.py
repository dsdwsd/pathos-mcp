"""
Pathos Code-Verified Proficiency (Unskilled -> Champion) & Exact Combat Math Engine.

All formulas are transcribed 1:1 from PathosEngine.dll (w2026.0806.1358):
- Engine.AttackCheck / AttackRoll (L4871-4893)
- AttackResult.Damage (single-hand 2x dice on crit, two-handed 3x dice on crit)
- Engine.DamageCheck / DamageAdjustment (L4895-4945)
- Engine.GetDefenceClass (L10483-10571)
- Engine.GetBaseAttackClass / GetMelee/Thrown/RangedAttackClass (L10611, L12124-12210)
- Engine.GetMelee/Thrown/RangedDamageDice (L11486-11604)
- Engine.GetBaseSpeed (L12021-12122)
- Engine.IncreasingPercent / DecreasingPercent (L10761-10773)
- Character.SpellCost / GetSkillBonus (L1848-1897)
- PathosQualifications.cs / PathosSkills.cs / PathosSpells.cs
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

def _resolve_data_path(filename: str) -> str:
    base_dir = os.path.dirname(__file__)
    data_path = os.path.join(base_dir, "data", filename)
    if os.path.exists(data_path):
        return data_path
    return os.path.join(base_dir, filename)


_SPELLS_JSON_PATH = _resolve_data_path("spells_progression.json")
try:
    with open(_SPELLS_JSON_PATH, encoding="utf-8") as _f:
        SPELL_PROGRESSION: dict[str, dict[str, Any]] = json.load(_f)
except Exception:
    SPELL_PROGRESSION = {}

_ENTITIES_JSON_PATH = _resolve_data_path("entity_catalog.json")
try:
    with open(_ENTITIES_JSON_PATH, encoding="utf-8") as _f:
        _ENTITY_LIST: list[dict[str, Any]] = json.load(_f)
    ENTITY_CATALOG: dict[str, dict[str, Any]] = {
        (e.get("name") or "").lower(): e for e in _ENTITY_LIST if e.get("name")
    }
    ENTITY_ZH_TO_EN: dict[str, str] = {
        (e.get("zh") or "").lower(): (e.get("name") or "").lower()
        for e in _ENTITY_LIST if e.get("zh") and e.get("name")
    }
except Exception:
    ENTITY_CATALOG = {}
    ENTITY_ZH_TO_EN = {}

_ITEMS_JSON_PATH = _resolve_data_path("item_catalog.json")
try:
    with open(_ITEMS_JSON_PATH, encoding="utf-8") as _f:
        _ITEM_LIST: list[dict[str, Any]] = json.load(_f)
    ITEM_CATALOG_BY_KEY: dict[str, dict[str, Any]] = {
        (x.get("name") or "").lower(): x for x in _ITEM_LIST if x.get("name")
    }
except Exception:
    ITEM_CATALOG_BY_KEY = {}

# Reverse map from zh-CN spell name -> English key
_SPELL_ZH_TO_EN: dict[str, str] = {
    (v.get("zh") or "").lower(): k for k, v in SPELL_PROGRESSION.items() if v.get("zh")
}

TIER_ORDER = ["unskilled", "proficient", "specialist", "expert", "master", "champion"]

QUAL_META: dict[str, dict[str, Any]] = {
    "unskilled":  {"index": -1, "zh": "生疏", "min_rating": -1000, "next_tier": "proficient", "next_rating": 0},
    "proficient": {"index":  0, "zh": "熟练", "min_rating":     0, "next_tier": "specialist", "next_rating": 200},
    "specialist": {"index":  1, "zh": "精通", "min_rating":   200, "next_tier": "expert",     "next_rating": 500},
    "expert":     {"index":  2, "zh": "专家", "min_rating":   500, "next_tier": "master",     "next_rating": 1000},
    "master":     {"index":  3, "zh": "大师", "min_rating":  1000, "next_tier": "champion",   "next_rating": 2000},
    "champion":   {"index":  4, "zh": "冠军", "min_rating":  2000, "next_tier": None,         "next_rating": None},
}

OFFENSIVE_SKILLS = {
    "axe", "bow", "club", "crossbow", "dart", "disc", "firearms", "flail",
    "hammer", "heavy blade", "lance", "light blade", "mace", "medium blade",
    "pick", "polearm", "sling", "spear", "staff", "unarmed combat", "whip",
}
DEFENSIVE_SKILLS = {"light armour", "medium armour", "heavy armour"}
MYSTICAL_SKILLS = {
    "abjuration", "clerical", "conjuration", "divination",
    "enchantment", "evocation", "necromancy", "transmutation",
}
UTILITY_SKILLS = {
    "bartering", "crafting", "dual wielding", "literacy",
    "locks", "music", "riding", "swimming", "traps",
}


COMBAT_FORMULAS: dict[str, str] = {
    "hit_and_crit": (
        "命中判定(1d20，每点=5%): "
        "必失手: 生疏 Roll<=2 (10%), 熟练+ Roll<=1 (5%) [若 AC+1 < DC 则为大失手]; "
        "必中/暴击阈值: crit_min = 20 - Q_idx → 生疏(0%永不暴击), 熟练(20=5%), 精通(19+=10%), 专家(18+=15%), 大师(17+=20%), 冠军(16+=25%) [需 AC+20 > DC 才算暴击]; "
        "其余点数当 AC + Roll >= DC 时普通命中。"
    ),
    "attack_class": (
        "攻击值 AC = 职业技能加值(floor(Lv/4)+1，生疏武器直接丢失!) + 武器熟练阶位(P+0/S+1/E+2/M+3/C+4) "
        "+ 属性修正(近战STR / 远程&投掷DEX, 修正=Score/2-5) + 武器自带命中 + 武器强化值(空手加手套强化) "
        "+ 同族武器(+1) + 装备AttackBoost强化 + 双持修正(生疏主-2/副-4; 熟练主+Q_idx/副Q_idx-2) - 负重惩罚(enc_idx*2-1)。"
    ),
    "relative_modifiers": (
        "相对命中修正: 攻失明-2 / 守隐身-2 / 守分身-2(远程或长柄-4) / 攻困-2; "
        "守失明+2 / 攻隐身+2 / 守困+2 / 守静止(麻痹/睡眠)+4 / 攻潜行隐藏+4。"
    ),
    "damage": (
        "伤害公式: 普通命中 = max(1, Dice + Bonus); "
        "暴击命中 = 单手 2*Dice + Bonus / 【双手武器 3*Dice + Bonus】(Bonus不翻倍)。"
        "近战Bonus = STR修正(双手×2, 狂暴×2, 双手+狂暴=×4) + 熟练加值(U:-1, P:0, S:+1, E:+2, M:+3, C:+4; 空手熟练额外+floor(Lv/4)+1) "
        "+ 武器/手套强化 + DamageBoost + 双持体型惩罚(大于Small每档-1) + 骑枪冲锋(骑乘×2)。"
        "远程Bonus = DEX修正(双手远程×2, 狂暴÷2) + 熟练加值 + 弹药强化 + 同族弹药(+1)。"
        "减伤: 元素弱点×2; 元素抗性R%减 floor(dmg*R/100)(未满100%保底1伤, 100%免疫=0); 材质弱点×2/免疫=0。"
    ),
    "defence": (
        "防御值 DC = 生物基础防御(按穿刺P/劈砍S/钝击B偏置) + 晋升加值 + Σ(护甲防御+强化+同族+1) "
        "+ min(DEX修正, 最低护甲敏捷上限[重甲2/中甲4/轻甲无限]) + 护甲熟练均值(+0~+4) - 负重惩罚(enc_idx*2-1) + 防御Boost强化。"
        "【致命坑】: 穿戴哪怕1件生疏(Unskilled)护甲，不仅每件-1 DC，还会直接把DEX防御上限锁死为0！"
    ),
    "speed_and_action_delay": (
        "攻速与移速: 任一武器生疏攻速-0.6; 全武器熟练攻速 +0.2*min(Q_idx) (冠军+0.8); "
        "重甲每件减速(熟练-0.25/生疏-0.50), 中甲生疏-0.25; 速度装备每+1强化+0.25速; 负重除以(1+enc_idx*0.2)。"
    ),
    "spell_mana": (
        "法术蓝耗: 基础 = SpellLv * 5; 每多读1次书升1星(Mastery)减 floor(SpellLv/2)+1; "
        "【生疏施法蓝耗直接翻倍 ×2】！且各法术按 U→P→S→E→M→C 6阶解锁射程/伤害/时长/特效质变。"
        "施法学派熟练每次加 max(1, SpellLv*2 + 施法属性修正) 点经验(7级法术比1级法术快5~7倍)。"
    ),
    "skill_training_rates": (
        "全技能修炼源码公式(Engine.ImproveCompetency): ① 智力INT正修正有 INT_mod/10 概率令每次技能经验 ×2 (负修正同理减半); "
        "② 武器暴击给2点基础经验; ③ 【护甲修炼】: 仅在敌人攻击【未命中(Miss)】时从已穿护甲随机抽1件加经验(找低命中弱怪Miss是最快刷护甲冠军法!); "
        "④ 【拆陷阱/撬锁】: 加 Difficulty*2 + DEX修正(拆高难度陷阱暴涨经验); ⑤ 【致命坑】: 在变形(IsPolymorphed)状态下练任何技能有 50% 概率经验减半(1点直接归0)! "
        "⑥ 水域每步 20% 涨游泳(骑乘时只涨坐骑游泳)。"
    ),
    "magic_resistance_and_status_immunity": (
        "魔法抗性与状态免疫矩阵: "
        "① 绝大多数异常状态(AreaTransient/ApplyTransient: darkness的恐惧+沉默、fear、slow、confusion、blindness等)均【无视魔法抗性】！"
        "全游戏只有 petrifying(受petrify抗) 与 sleeping(受sleep抗) 走元素抗性豁免；"
        "② 仅 Cancellation / CharmEntity / PacifyEntity / 死亡射线Death(magical) / HarmEntity(magical) 走 Elements.magical 魔抗检定；"
        "③ 天赋免疫表: free_action 只免 paralysis/stunned/slowness/囚禁(不免fear/silence!)；"
        "clarity 免 hallucination/confusion/fear/遗忘；vitality 免 sickness；unchanging 免 polymorph；rage/inebriation 免 fear；"
        "独特怪(IsUnique)与复仇者(Revenant)直接免疫魅惑与安抚。"
    ),
    "shop_and_service_pricing": (
        "货摊定价与进货公式: "
        "① 进货服务(restock shop)固定基础价 10,000 金币，【通缉(wanted)时翻倍为 20,000】，不受交易技能/CHA影响！"
        "进货时店主会把货架现有可毁商品按 GetLinePrice 折现成金币装进【自己钱包】，再按 1d(sqrt(商店格数))+8 生成新库存(含稀有度0极品兜底池)；"
        "② 买卖单品基础价 GetUnitPrice: 复制品=0金; 未识破物品按【外观价】(可据此反推未鉴定药水/卷轴/戒指种类); "
        "强化±1增减10%(至少±1); 魔杖按剩余/上限比例折价; 蛋/罐头加 怪物Lv*10; 祝福+10%/诅咒-10%；"
        "③ 成交乘数 PlayerBasePrice: bartering(U买150%卖50% → C买100%卖100%) ± 2%*CHA修正; "
        "饥饿(hungry×2 / weak×3 / starving×4); 通缉(买×2 卖÷2 全部服务&神龛业力×2)！"
    ),
    "attribute_wiki_definitions": (
        "六大核心属性(Pathos内置Wiki & 引擎精确计算): 修正公式 mod = floor(Score/2) - 5 (即每+2点数增加+1修正):\n"
        "- STR(力量): 近战命中与近战伤害(双手近战×2、狂暴×2、双手+狂暴=×4)、负重上限、投掷射程、推巨石/踢门。\n"
        "- DEX(敏捷): 远程/投掷命中与伤害(双手远程×2、狂暴÷2)、防御DC(受护甲DEX上限约束)、闪避射线、拆陷阱成功率。\n"
        "- CON(体质): 升级生命上限、自然回血速率、饿死底线 -(20*CON+200)、复活/解石化/反变形扣1点CON上限。\n"
        "- INT(智力): 技能修炼双倍概率(INT_mod/10)、法术习得率与法术经验(Lv*2+属性修正)、开锁失败经验。\n"
        "- WIS(感知): 升级法力上限、自然回蓝速率、业力上限(WIS*25+1000)、部分法术经验。\n"
        "- CHA(魅力): 商店买卖折扣(±2%*CHA_mod)、最大盟友/队伍人数上限(队长CHA_mod+5)。\n"
        "【装备强化增幅区别(Wiki核心)】: ① BoostAttribute(如巨人杀手Giantslayer加STR/力量手套/属性戒)每+1强化给对应属性面板+1点(=每+2强化才+1修正); "
        "② DamageBoost(仅沙漠之鹰Deagle/符文剑Runesword/宵暗Blinderäg/战袍battle robe/冲击之戒ring of impact共5件!)每+1强化直接给所有近战与手持攻击+1伤害(+10直接+10伤)!"
    ),
}


def norm_qual(q: str | None) -> str:
    ql = (q or "unskilled").strip().lower()
    if ql in QUAL_META:
        return ql
    for k, v in QUAL_META.items():
        if v["zh"] == ql:
            return k
    return "unskilled"


def skill_tier_summary(skill_name: str, current_qual: str = "unskilled", skill_bonus: int = 1) -> dict[str, Any]:
    """Return exact effects for current tier and full U->C progression for any Pathos skill."""
    sk = (skill_name or "").strip().lower()
    q = norm_qual(current_qual)
    q_idx = QUAL_META[q]["index"]
    q_zh = QUAL_META[q]["zh"]

    if sk == "unarmed combat":
        if q_idx < 0:
            cur = f"生疏: 骰1d2, 丢职业命中(+{skill_bonus}), 0%暴击, 10%必失手, 攻速-0.6"
        else:
            cur = f"{q_zh}: 骰1d3, 命中+{skill_bonus}+{q_idx}, 伤害+{skill_bonus}+{q_idx}, 暴击{(q_idx+1)*5}%, 必失手5%, 攻速+{q_idx*0.2:.1f}"
        prog = (
            f"U(1d2/0%暴/-0.6速) → P(1d3/+Lv加值/5%暴) → S(+1命伤/10%暴/+0.2速) → "
            f"E(+2命伤/15%暴/+0.4速) → M(+3命伤/20%暴/+0.6速) → C(+4命伤/25%暴/+0.8速); 手套强化加算空手命伤"
        )
    elif sk in OFFENSIVE_SKILLS:
        if q_idx < 0:
            cur = f"生疏: 丢职业命中(+{skill_bonus}), 伤害-1, 0%暴击, 10%必失手, 攻速-0.6"
        else:
            cur = f"{q_zh}: 命中+{skill_bonus}+{q_idx}, 伤害+{q_idx}, 暴击{(q_idx+1)*5}%, 必失手5%, 攻速+{q_idx*0.2:.1f}"
        prog = (
            "U(丢职业命中/-1伤/0%暴/10%失手/-0.6速) → P(恢复职业命中/+0伤/5%暴) → "
            "S(+1命伤/10%暴/+0.2速) → E(+2命伤/15%暴/+0.4速) → M(+3命伤/20%暴/+0.6速) → C(+4命伤/25%暴/+0.8速)"
        )
    elif sk == "dual wielding":
        if q_idx < 0:
            cur = "生疏双持: 主手命中-2, 副手命中-4"
        else:
            cur = f"{q_zh}双持: 主手命中+{q_idx}, 副手命中{q_idx - 2:+d}"
        prog = "U(主-2/副-4) → P(主+0/副-2) → S(主+1/副-1) → E(主+2/副+0) → M(主+3/副+1) → C(主+4/副+2); 大于Small武器每档-1伤"
    elif sk in DEFENSIVE_SKILLS:
        cap = 2 if sk == "heavy armour" else (4 if sk == "medium armour" else 99)
        spd_s = -0.25 if sk == "heavy armour" else 0.0
        spd_u = -0.50 if sk == "heavy armour" else (-0.25 if sk == "medium armour" else 0.0)
        if q_idx < 0:
            cur = f"生疏护甲: 每件-1 DC, 敏捷防御上限锁死为0!, 速度{spd_u:+.2f}"
        else:
            cap_str = f"DEX上限+{cap}" if cap < 99 else "无DEX上限"
            cur = f"{q_zh}护甲: 均阶防御贡献+{q_idx} DC, {cap_str}, 速度{spd_s:+.2f}"
        prog = (
            f"U(-1 DC且锁死DEX防御=0/速{spd_u:+.2f}) → P(+0 DC/速{spd_s:+.2f}) → S(+1 DC) → E(+2 DC) → M(+3 DC) → C(+4 DC)"
        )
    elif sk in MYSTICAL_SKILLS:
        if q_idx < 0:
            cur = "生疏施法: 蓝耗翻倍(×2), 仅用生疏阶(U)低效或带反噬效果"
        else:
            cur = f"{q_zh}施法: 正常蓝耗(×1), 触发该学派法术【{q_zh}】阶射程/伤害/质变"
        prog = "U(蓝耗×2, 基础/易反噬) → P(蓝耗×1, 解锁常规) → S/E/M/C(逐阶扩大射程、伤害骰与解锁特殊质变)"
    elif sk == "crafting":
        inc = int(round((1.0 + (4 - q_idx) * 0.1) * 100))
        dec = int(round((1.0 - (4 - q_idx) * 0.1) * 100))
        cur = f"{q_zh}制造: 合成消耗{inc}%, 拆解回收{dec}%(同时降低工作台熵值增量)"
        prog = "U(耗150%/收50%) → P(140%/60%) → S(130%/70%) → E(120%/80%) → M(110%/90%) → C(100%/100%最低熵)"
    elif sk == "bartering":
        inc = int(round((1.0 + (4 - q_idx) * 0.1) * 100))
        dec = int(round((1.0 - (4 - q_idx) * 0.1) * 100))
        cur = f"{q_zh}交易: 商店买价系数{inc}%, 卖价系数{dec}%(每点CHA修正再优2%; 饥饿会恶化价格)"
        prog = "U(买150%/卖50%) → P(140%/60%) → S(130%/70%) → E(120%/80%) → M(110%/90%) → C(100%/100%)"
    elif sk in ("locks", "traps"):
        rank = max(0, q_idx + 1)
        cur = f"{q_zh}: 拆解/开锁系数+{rank}(缩短耗时并显著提升成功率)"
        prog = "U(0) → P(+1) → S(+2) → E(+3) → M(+4) → C(+5), 随阶位大幅提高成功率与减少动作回合"
    elif sk == "riding":
        cur = "生疏骑乘: 上马耗时翻倍(×2)" if q_idx < 0 else f"{q_zh}骑乘: 正常上马(×1), 骑乘提升机动与冲锋"
        prog = "U(上马×2延迟) → P~C(正常上马并提升控骑与骑枪战斗体验)"
    else:
        cur = f"{q_zh} (阶位索引 {q_idx})"
        prog = "U(-1000) → P(0) → S(200) → E(500) → M(1000) → C(2000)"

    return {
        "skill": skill_name,
        "qualification": q,
        "qual_zh": q_zh,
        "qual_index": q_idx,
        "current_effect": cur,
        "progression": prog,
    }


def lookup_spell_progression(spell_name: str) -> dict[str, Any] | None:
    if not spell_name:
        return None
    kl = spell_name.strip().lower()
    if kl in SPELL_PROGRESSION:
        return SPELL_PROGRESSION[kl]
    if kl in _SPELL_ZH_TO_EN:
        return SPELL_PROGRESSION[_SPELL_ZH_TO_EN[kl]]
    # Handle "book of X" / "X之书"
    if kl.startswith("book of "):
        sub = kl[len("book of "):].strip()
        if sub in SPELL_PROGRESSION:
            return SPELL_PROGRESSION[sub]
    for k, v in SPELL_PROGRESSION.items():
        if k in kl or (v.get("zh") and v["zh"].lower() in kl):
            return v
    return None


def parse_dice_expr(expr: str | None) -> tuple[float, float]:
    """
    Parse Pathos dice string like '1d8+4', '2d6 - 1', '1d4 + 2 | 1d4 + 2' into (dice_avg, bonus_total).
    If multiple natural attacks separated by '|', sums their expectations.
    """
    if not expr:
        return 0.0, 0.0
    total_dice = 0.0
    total_bonus = 0.0
    for seg in str(expr).split("|"):
        seg = seg.strip()
        if not seg:
            continue
        # Remove dice-only ranges like "(3-10)"
        seg = re.sub(r"\([^)]*\)", "", seg).strip()
        # Match all signed terms: e.g. 2d6, +4, -1
        for m in re.finditer(r"([+-]?)\s*(\d+)(?:d(\d+))?", seg, re.I):
            sign = -1 if m.group(1) == "-" else 1
            n = int(m.group(2))
            if m.group(3):
                sides = int(m.group(3))
                total_dice += sign * n * (sides + 1) / 2.0
            else:
                total_bonus += sign * n
    return total_dice, total_bonus


def exact_attack_probs(attack_class: int, defence_class: int, qual_index: int) -> dict[str, float]:
    """
    Exact 1:1 implementation of Engine.AttackCheck(1..20, AC, DC, Qualification).
    qual_index: -1 (Unskilled), 0 (Proficient), 1 (Specialist), 2 (Expert), 3 (Master), 4 (Champion).
    """
    fumble_max = 2 if qual_index < 0 else 1
    crit_min = 20 - qual_index  # 21 for unskilled (impossible), 20 for P, 19 for S, ..., 16 for C

    hits = 0
    crits = 0
    fumbles = 0
    crit_misses = 0

    for roll in range(1, 21):
        if roll >= crit_min:
            hits += 1
            if attack_class + 20 > defence_class:
                crits += 1
        elif roll <= fumble_max:
            fumbles += 1
            if attack_class + 1 < defence_class:
                crit_misses += 1
        elif attack_class + roll >= defence_class:
            hits += 1

    return {
        "hit_pct": round(hits * 5.0, 1),
        "normal_hit_pct": round((hits - crits) * 5.0, 1),
        "crit_pct": round(crits * 5.0, 1),
        "miss_pct": round((20 - hits) * 5.0, 1),
        "fumble_pct": round(fumbles * 5.0, 1),
        "crit_miss_pct": round(crit_misses * 5.0, 1),
    }


def expected_damage_per_swing(
    attack_class: int,
    defence_class: int,
    qual_index: int,
    dice_str: str | None,
    two_handed: bool = False,
    fallback_avg: float | None = None,
) -> dict[str, float]:
    """Compute exact expected damage per attack swing combining AttackCheck + AttackResult.Damage."""
    probs = exact_attack_probs(attack_class, defence_class, qual_index)
    dice_avg, bonus = parse_dice_expr(dice_str)
    if dice_avg == 0.0 and bonus == 0.0 and fallback_avg is not None:
        dice_avg = max(1.0, float(fallback_avg))
    normal_dmg = max(1.0, dice_avg + bonus)
    crit_mult = 3.0 if two_handed else 2.0
    crit_dmg = max(1.0, crit_mult * dice_avg + bonus)
    exp_dmg = (probs["normal_hit_pct"] / 100.0) * normal_dmg + (probs["crit_pct"] / 100.0) * crit_dmg
    return {
        **probs,
        "normal_dmg_avg": round(normal_dmg, 2),
        "crit_dmg_avg": round(crit_dmg, 2),
        "expected_dmg": round(exp_dmg, 2),
    }


def _pick_target_dc(target: dict, damage_type: str | None) -> int | None:
    dt = (damage_type or "").lower()
    if dt == "pierce" and target.get("defence_pierce") is not None:
        return int(target["defence_pierce"])
    if dt == "slash" and target.get("defence_slash") is not None:
        return int(target["defence_slash"])
    if dt == "bludgeon" and target.get("defence_bludgeon") is not None:
        return int(target["defence_bludgeon"])
    if target.get("defence") is not None:
        return int(target["defence"])
    return None


def evaluate_combat_matchups(state: dict) -> list[dict[str, Any]]:
    """Evaluate exact hit%/crit%/expected dmg/TTK against every visible hostile entity."""
    if not state or not state.get("arena_running"):
        return []
    player = state.get("player") or {}
    combat = player.get("combat") or {}
    mv = state.get("map_view") or {}
    entities = mv.get("visible_entities") or state.get("visible_entities") or []
    hostiles = [e for e in entities if e.get("hostile")]
    if not hostiles or not combat:
        return []

    my_hp = max(1, int(player.get("hp") or 1))
    my_def = int(combat.get("defence") or 10)
    my_ac_base = int(combat.get("attack_class_melee") or 0)
    my_ranged_ac = combat.get("attack_class_ranged")

    # Apply player-side RelativeAttackModifier (from live properties/effects)
    props_lower = {str(p).lower() for p in (player.get("properties") or [])}
    props_lower |= {str((e.get("name") or "")).lower() for e in (player.get("effects") or [])}
    ac_rel_delta = 0
    rel_notes: list[str] = []
    if "blindness" in props_lower or "fainting" in props_lower or "sleeping" in props_lower:
        if "telepathy" not in props_lower and "clairvoyance" not in props_lower:
            ac_rel_delta -= 2
            rel_notes.append("失明-2命中")
    if "invisibility" in props_lower:
        ac_rel_delta += 2
        rel_notes.append("隐身+2命中(若敌无看破)")
    if player.get("stuck"):
        ac_rel_delta -= 2
        rel_notes.append("被困-2命中")
    if player.get("punishment") == "ball & chain":
        ac_rel_delta -= 2
        rel_notes.append("铁球惩罚-2命中")
    my_ac = my_ac_base + ac_rel_delta

    my_q = int(combat.get("primary_weapon_qual_index") if combat.get("primary_weapon_qual_index") is not None else -1)
    my_two_handed = bool(combat.get("primary_weapon_two_handed"))
    my_dt = combat.get("primary_weapon_damage_type")
    my_dice = combat.get("primary_weapon_dice") or combat.get("damage_class_str")
    my_avg = combat.get("primary_weapon_avg")
    my_atk_delay = max(1, int(combat.get("attack_delay") or 10))
    is_dual = bool(combat.get("is_dual_wield"))

    # Check primary weapon material (e.g. silver for 2x damage vs demons/vampires/werewolves)
    pri_material = None
    for eq in (state.get("equipment") or []):
        sl = (eq.get("slot") or "").lower()
        if any(k in sl for k in ("main", "both", "weapon", "主手", "双手")):
            pri_material = (eq.get("material") or "").lower()
            break

    results: list[dict[str, Any]] = []
    for ent in sorted(hostiles, key=lambda x: x.get("dist", 99))[:8]:
        edef = _pick_target_dc(ent, my_dt)
        if edef is None:
            continue
        ehp = max(1, int(ent.get("hp") or 1))

        ent_key_l = (ent.get("entity_key") or "").lower()
        if not ent_key_l:
            nm_l = (ent.get("name") or "").lower()
            ent_key_l = ENTITY_ZH_TO_EN.get(nm_l, nm_l)
        ent_meta = ENTITY_CATALOG.get(ent_key_l) or {}

        # My primary attack vs enemy
        pri = expected_damage_per_swing(my_ac, edef, my_q, my_dice, my_two_handed, my_avg)
        total_my_exp = pri["expected_dmg"]
        if pri_material and pri_material in (ent_meta.get("mat_vulnerabilities") or []):
            total_my_exp = round(total_my_exp * 2.0, 2)
        offhand_summary = None
        if is_dual and combat.get("offhand_attack_class") is not None:
            sec_dc = _pick_target_dc(ent, combat.get("offhand_weapon_damage_type")) or edef
            sec_q = int(combat.get("offhand_weapon_qual_index") if combat.get("offhand_weapon_qual_index") is not None else -1)
            sec = expected_damage_per_swing(
                int(combat["offhand_attack_class"]) + ac_rel_delta,
                sec_dc,
                sec_q,
                combat.get("offhand_weapon_dice"),
                False,
                combat.get("offhand_weapon_avg"),
            )
            total_my_exp = round(total_my_exp + sec["expected_dmg"], 2)
            offhand_summary = f"hit {sec['hit_pct']}% / crit {sec['crit_pct']}% / avg {sec['expected_dmg']}"

        est_attacks_to_kill = round(ehp / total_my_exp, 1) if total_my_exp > 0 else 999.0

        # Enemy attack vs me (monster natural attacks use Qualifications.First => index 0 in Director.Attack L677)
        e_ac = ent.get("attack_class")
        e_dmg_str = ent.get("damage_class")
        e_delay = max(1, int(ent.get("attack_delay") or 10))
        speed_ratio = round(e_delay / my_atk_delay, 2)  # >1 means player acts faster

        enemy_hit_pct = None
        enemy_crit_pct = None
        enemy_exp_dmg = None
        est_hits_to_die = None
        threat = "unknown"
        if e_ac is not None:
            segs = [s.strip() for s in (e_dmg_str or "1d4").split("|") if s.strip()]
            e_probs = exact_attack_probs(int(e_ac), my_def, 0)
            enemy_hit_pct = e_probs["hit_pct"]
            enemy_crit_pct = e_probs["crit_pct"]
            e_total = 0.0
            for seg in segs:
                ev = expected_damage_per_swing(int(e_ac), my_def, 0, seg, False)
                e_total += ev["expected_dmg"]
            enemy_exp_dmg = round(e_total, 2)
            est_hits_to_die = round(my_hp / enemy_exp_dmg, 1) if enemy_exp_dmg > 0 else 999.0

            my_ttk_turns = est_attacks_to_kill * my_atk_delay
            enemy_ttk_turns = est_hits_to_die * e_delay
            if enemy_ttk_turns <= my_atk_delay * 2.2 or my_ttk_turns > enemy_ttk_turns * 1.4:
                threat = "lethal"
            elif my_ttk_turns > enemy_ttk_turns * 0.85:
                threat = "dangerous"
            elif my_ttk_turns > enemy_ttk_turns * 0.45:
                threat = "even"
            elif my_ttk_turns > enemy_ttk_turns * 0.2:
                threat = "favorable"
            else:
                threat = "trivial"

        hazards = ent.get("hazards") or []
        hazard_warn = None
        if any("petrify" in str(h).lower() for h in hazards):
            hazard_warn = "石化反击/攻击：禁贴身硬砍，改远程或戴眼罩/反射!"
            if threat in ("trivial", "favorable"):
                threat = "dangerous_hazard"
        elif any("degrade_gear" in str(h) for h in hazards):
            hazard_warn = "近战1格概率毁装/降强化：改用远程/法术/2格长柄!"
            if threat in ("trivial", "favorable"):
                threat = "gear_hazard"

        entry: dict[str, Any] = {
            "target": ent.get("entity_key") or ent.get("name"),
            "pos": [ent.get("x"), ent.get("y")],
            "dist": ent.get("dist"),
            "hp": f"{ent.get('hp')}/{ent.get('hp_max')}",
            "target_dc": edef,
            "my_vs_target": {
                "ac": my_ac,
                "ranged_ac": (int(my_ranged_ac) + ac_rel_delta) if my_ranged_ac is not None else None,
                "hit_pct": pri["hit_pct"],
                "crit_pct": pri["crit_pct"],
                "fumble_pct": pri["fumble_pct"],
                "exp_dmg": total_my_exp,
                "est_attacks_to_kill": est_attacks_to_kill,
            },
            "target_vs_me": {
                "ac": e_ac,
                "my_dc": my_def,
                "hit_pct": enemy_hit_pct,
                "crit_pct": enemy_crit_pct,
                "exp_dmg": enemy_exp_dmg,
                "est_hits_to_die": est_hits_to_die,
            },
            "speed_ratio_me_vs_enemy": speed_ratio,
            "threat": threat,
        }
        if rel_notes:
            entry["my_vs_target"]["rel_mods"] = rel_notes
        if offhand_summary:
            entry["my_vs_target"]["offhand"] = offhand_summary
        if hazards:
            entry["hazards"] = hazards
        if hazard_warn:
            entry["hazard_advice"] = hazard_warn
        meta_notes: list[str] = []
        if "reflection" in (ent_meta.get("talents") or []):
            meta_notes.append("反射射线(禁打魔法/火/冰/死线!)")
        if ent_meta.get("weaknesses"):
            meta_notes.append("元素弱点×2:" + "/".join(ent_meta["weaknesses"]))
        if ent_meta.get("mat_vulnerabilities"):
            meta_notes.append("材质弱点×2:" + "/".join(ent_meta["mat_vulnerabilities"]))
        if meta_notes:
            entry["entity_notes"] = meta_notes
        results.append(entry)
    return results


def build_loadout_proficiency(state: dict, include_full_spell_tiers: bool = True) -> dict[str, Any]:
    """
    Build a structured proficiency briefing covering:
    - All equipped items (weapons, armour, tools) and their exact current tier effect + U->C progression
    - Carried skill-linked items (weapons/armour/tools/spellbooks)
    - All learned spells with current tier, exact mana cost, and full U->C 6-tier progression
    - Immediate warnings for any Unskilled penalties currently active on equipment/spells
    """
    if not state or not state.get("arena_running"):
        return {}

    player = state.get("player") or {}
    combat = player.get("combat") or {}
    skill_bonus = int(combat.get("skill_bonus") or ((int(player.get("level") or 1)) // 4 + 1))

    skill_map: dict[str, dict[str, Any]] = {}
    for sk in (player.get("skills") or []):
        sname = (sk.get("skill") or "").lower()
        if sname:
            skill_map[sname] = sk

    def _skill_status(skill_name: str) -> dict[str, Any]:
        kl = (skill_name or "").lower()
        rec = skill_map.get(kl)
        q = norm_qual(rec.get("qualification") if rec else "unskilled")
        raw_r = rec.get("rating") if rec else None
        rating = int(raw_r) if raw_r is not None else QUAL_META[q]["min_rating"]
        meta = QUAL_META[q]
        info = skill_tier_summary(skill_name, q, skill_bonus)
        info["rating"] = rating
        if meta["next_tier"]:
            info["to_next"] = f"{meta['next_rating'] - rating} pts -> {meta['next_tier']}({QUAL_META[meta['next_tier']]['zh']})"
        else:
            info["to_next"] = "MAX(冠军)"
        return info

    warnings: list[str] = []
    equipped_items: list[dict[str, Any]] = []
    seen_skills: set[str] = set()

    for eq in (state.get("equipment") or []):
        sk = eq.get("skill")
        if not sk:
            continue
        st = _skill_status(sk)
        seen_skills.add(sk.lower())
        item_entry = {
            "slot": eq.get("slot"),
            "item": eq.get("item_key") or eq.get("name"),
            "skill": sk,
            "tier": f"{st['qualification']}({st['qual_zh']})",
            "to_next": st["to_next"],
            "current_effect": st["current_effect"],
            "u_to_c": st["progression"],
        }
        if eq.get("two_handed"):
            item_entry["note"] = "双手武器(STR伤×2, 暴击3倍武器骰!)"
        if eq.get("momentum"):
            item_entry["note"] = (item_entry.get("note", "") + " 骑乘冲锋伤害×2!").strip()
        imeta = ITEM_CATALOG_BY_KEY.get(str(eq.get("item_key") or eq.get("name") or "").lower()) or {}
        boost_notes: list[str] = []
        if "damage" in (imeta.get("boosts") or []):
            boost_notes.append("伤害增幅(DamageBoost:每+1强化全攻击+1伤)")
        if "attack" in (imeta.get("boosts") or []):
            boost_notes.append("命中增幅(AttackBoost:每+1强化+1命中)")
        if imeta.get("boost_attributes"):
            boost_notes.append("属性增幅(" + "/".join(imeta["boost_attributes"]) + ":+1点/强化)")
        if imeta.get("versus"):
            boost_notes.append("特攻:" + ",".join(f"vs{'/'.join(v['targets'])}+{v['dice']}" for v in imeta["versus"]))
        if boost_notes:
            item_entry["wiki_bonuses"] = boost_notes
        equipped_items.append(item_entry)

        if st["qual_index"] < 0:
            if sk.lower() in DEFENSIVE_SKILLS:
                warnings.append(f"穿戴生疏护甲[{item_entry['item']}/{sk}]: -1 DC 且直接锁死敏捷防御加成=0并额外减速!")
            elif sk.lower() in OFFENSIVE_SKILLS:
                warnings.append(f"使用生疏武器[{item_entry['item']}/{sk}]: 丢失+{skill_bonus}职业命中, -1伤, 0%暴击, 10%必失手, 攻速-0.6!")

    if combat.get("is_dual_wield"):
        dw = _skill_status("dual wielding")
        equipped_items.append({
            "slot": "dual_wield",
            "item": "双持状态",
            "skill": "dual wielding",
            "tier": f"{dw['qualification']}({dw['qual_zh']})",
            "to_next": dw["to_next"],
            "current_effect": dw["current_effect"],
            "u_to_c": dw["progression"],
        })
        if dw["qual_index"] < 0:
            warnings.append("生疏双持: 主手命中-2, 副手命中-4!")

    # If unarmed, show unarmed combat progression
    has_weapon_eq = any((e.get("skill") or "").lower() in OFFENSIVE_SKILLS for e in (state.get("equipment") or []))
    if not has_weapon_eq:
        ua = _skill_status("unarmed combat")
        equipped_items.append({
            "slot": "unarmed",
            "item": "空手格斗",
            "skill": "unarmed combat",
            "tier": f"{ua['qualification']}({ua['qual_zh']})",
            "to_next": ua["to_next"],
            "current_effect": ua["current_effect"],
            "u_to_c": ua["progression"],
        })

    # Carried weapons/armour/tools/books
    carried_items: list[dict[str, Any]] = []
    book_spells: list[dict[str, Any]] = []
    for inv in (state.get("inventory") or []):
        sk = inv.get("skill")
        if sk:
            st = _skill_status(sk)
            carried_items.append({
                "index": inv.get("index"),
                "item": inv.get("item_key") or inv.get("name"),
                "skill": sk,
                "tier": f"{st['qualification']}({st['qual_zh']})",
                "current_effect": st["current_effect"],
                "damage_dice": inv.get("damage_dice"),
                "armour_defence": inv.get("armour_defence"),
            })
        # Spellbook in inventory
        ikey = (inv.get("item_key") or inv.get("name") or "").lower()
        if (inv.get("type") == "Book" or "book of " in ikey or "之书" in ikey) and "blank" not in ikey and "空白" not in ikey:
            sp_info = lookup_spell_progression(ikey)
            if sp_info:
                sk_st = _skill_status(sp_info["school"])
                book_spells.append({
                    "book": inv.get("item_key") or inv.get("name"),
                    "spell": f"{sp_info['name']}({sp_info['zh']})",
                    "school_tier": f"{sk_st['qualification']}({sk_st['qual_zh']})",
                    "base_mana": sp_info["base_mana"],
                    "tiers": sp_info["tiers"] if include_full_spell_tiers else {
                        sk_st["qualification"]: sp_info["tiers"].get(sk_st["qualification"]),
                        "champion": sp_info["tiers"].get("champion"),
                    },
                })

    # Learned spells with full U->C 6-tier breakdown
    learned_spells: list[dict[str, Any]] = []
    for sp in (state.get("spells") or []):
        sname = sp.get("spell_key") or sp.get("name") or ""
        q = norm_qual(sp.get("qualification"))
        q_idx = QUAL_META[q]["index"]
        sp_db = lookup_spell_progression(sname)
        entry: dict[str, Any] = {
            "spell": f"{sname}({sp_db['zh']})" if sp_db else sname,
            "school": sp.get("school") or (sp_db["school"] if sp_db else None),
            "tier": f"{q}({QUAL_META[q]['zh']})",
            "mana_cost": sp.get("mana_cost"),
            "mastery_stars": (sp.get("mastery_level") - 1) if sp.get("mastery_level") else 0,
        }
        if sp_db:
            entry["resistance_note"] = sp_db.get("resistance_note")
            entry["current_effect"] = sp_db["tiers"].get(q)
            nxt = QUAL_META[q]["next_tier"]
            if nxt:
                entry["next_tier_effect"] = f"{nxt}({QUAL_META[nxt]['zh']}): {sp_db['tiers'].get(nxt)}"
            if include_full_spell_tiers:
                entry["u_to_c"] = sp_db["tiers"]
        learned_spells.append(entry)
        if q_idx < 0:
            warnings.append(f"生疏法术[{entry['spell']}]: 蓝耗翻倍(×2), 仅生效生疏阶(U)效果!")

    # Other non-zero utility skills (crafting/bartering/locks/traps/riding/music)
    utility_skills: list[dict[str, Any]] = []
    for sk_name, rec in skill_map.items():
        if sk_name in UTILITY_SKILLS and sk_name != "dual wielding":
            st = _skill_status(sk_name)
            utility_skills.append({
                "skill": sk_name,
                "tier": f"{st['qualification']}({st['qual_zh']})",
                "to_next": st["to_next"],
                "current_effect": st["current_effect"],
            })

    out: dict[str, Any] = {}
    if warnings:
        out["warnings"] = warnings
    if equipped_items:
        out["equipped"] = equipped_items
    if carried_items:
        out["carried_skill_items"] = carried_items[:12]
    if learned_spells:
        out["learned_spells"] = learned_spells
    if book_spells:
        out["carried_spellbooks"] = book_spells
    if utility_skills:
        out["utility_skills"] = utility_skills
    return out


class ProficiencyBriefThrottler:
    """Only emit full proficiency_brief when loadout/spells/skill-tiers change (or on explicit request)."""

    def __init__(self):
        self._last_sig: str | None = None

    def reset(self) -> None:
        self._last_sig = None

    def _signature(self, state: dict) -> str:
        p = state.get("player") or {}
        eq = [(e.get("slot"), e.get("item_key") or e.get("name"), e.get("enchantment")) for e in (state.get("equipment") or [])]
        sp = [(s.get("spell_key") or s.get("name"), s.get("qualification"), s.get("mana_cost")) for s in (state.get("spells") or [])]
        sk = [(k.get("skill"), k.get("qualification")) for k in (p.get("skills") or [])]
        inv_sk = [(i.get("item_key") or i.get("name"), i.get("skill")) for i in (state.get("inventory") or []) if i.get("skill") or i.get("type") == "Book"]
        return json.dumps({"eq": eq, "sp": sp, "sk": sk, "inv": inv_sk}, ensure_ascii=False, sort_keys=True)

    def emit_if_changed(self, state: dict, force: bool = False) -> dict[str, Any] | None:
        if not state or not state.get("arena_running"):
            self.reset()
            return None
        sig = self._signature(state)
        if not force and sig == self._last_sig:
            return None
        self._last_sig = sig
        brief = build_loadout_proficiency(state, include_full_spell_tiers=True)
        return brief or None
