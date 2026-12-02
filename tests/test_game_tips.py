"""Automated tests for Pathos contextual tips engine and server integration."""

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pathos_mcp
from pathos_mcp import audit_run, game_tips, item_knowledge as ik, proficiency_combat as pc, server


def base_state(**overrides):
    st = {
        "screen": "arena",
        "arena_running": True,
        "turn": 10,
        "busy": False,
        "level": {"name": "Dungeon 1", "index": 1, "branch": "Dungeon", "width": 30, "height": 30},
        "player": {
            "name": "Hero",
            "cls": "valkyrie",
            "race": "human",
            "entity_key": "human",
            "diet": "omnivore",
            "is_polymorphed": False,
            "hp": 40,
            "hp_max": 40,
            "mp": 10,
            "mp_max": 10,
            "appetite": "satiated",
            "offbalanced": False,
            "karma": 100,
            "standing": "neutral",
            "affliction": None,
            "punishment": None,
            "effects": [],
            "stuck": False,
        },
        "map_view": {
            "ascii": "@.",
            "ascii_origin_x": 0,
            "ascii_origin_y": 0,
            "visible_entities": [],
            "visible_items": [],
            "visible_features": [],
        },
        "inventory": [],
        "equipment": [{"slot": "weapon", "name": "long sword", "item_key": "long sword"}],
        "spells": [],
        "logs": [],
        "overlays": {"is_modal_blocked": False},
    }
    for k, v in overrides.items():
        st[k] = v
    return st


def test_clean_scene_zero_noise():
    eng = game_tips.ContextualTipEngine()
    st = base_state(
        inventory=[{"name": "food ration", "item_key": "food ration", "is_identified": True}],
        map_view={
            "visible_entities": [{"name": "pony_neutral", "entity_key": "kobold", "diet": "omnivore", "is_unique": False, "is_domestic": False, "hostile": False}],
            "visible_items": [],
            "visible_features": [],
        },
    )
    res = eng.inject_for_state(st)
    assert res["contextual_tips"] == [], f"Expected 0 tips on plain non-hostile scene, got {res}"
    assert res["active_tip_ids"] == []


def test_identify_and_herbivore_triggers():
    eng = game_tips.ContextualTipEngine()
    # 1) Chinese scroll of identify in inventory
    st1 = base_state(inventory=[{"name": "未诅咒的 鉴定卷轴", "is_identified": True}])
    ids1 = {t["id"] for t in eng.match_all(st1)}
    assert "eat_identify_and_herbivore_ally" in ids1
    assert "theft_self_steal_all_unique" not in ids1
    assert "polymorph_polypile_items" not in ids1

    # 2) Domestic herbivore pony in sight (even without identify scroll yet)
    st2 = base_state(map_view={
        "visible_entities": [{"name": "小马", "entity_key": "pony", "diet": "herbivore", "is_domestic": True, "neutral": True}],
        "visible_items": [],
        "visible_features": [],
    })
    ids2 = {t["id"] for t in eng.match_all(st2)}
    assert "eat_identify_and_herbivore_ally" in ids2

    # 3) Chinese-only fallback without Bridge v2 metadata
    st3 = base_state(map_view={
        "visible_entities": [{"name": "山羊", "neutral": True}],
        "visible_items": [],
        "visible_features": [],
    })
    ids3 = {t["id"] for t in eng.match_all(st3)}
    assert "eat_identify_and_herbivore_ally" in ids3


def test_theft_unique_and_polymorph_triggers():
    eng = game_tips.ContextualTipEngine()
    # Unique boss
    st_u = base_state(map_view={
        "visible_entities": [{"name": "索尔马克", "entity_key": "Tholmak", "is_unique": True, "hostile": True}],
        "visible_items": [],
        "visible_features": [],
    })
    assert "theft_self_steal_all_unique" in {t["id"] for t in eng.match_all(st_u)}

    # Wand of theft
    st_w = base_state(inventory=[{"name": "盗窃之杖 (0:5)"}])
    assert "theft_self_steal_all_unique" in {t["id"] for t in eng.match_all(st_w)}

    # Wand of polymorph / Polymorph spell
    st_p1 = base_state(inventory=[{"name": "变形之杖", "item_key": "wand of polymorph"}])
    assert "polymorph_polypile_items" in {t["id"] for t in eng.match_all(st_p1)}

    st_p2 = base_state(spells=[{"name": "polymorph", "spell_key": "polymorph", "qualification": "master"}])
    assert "polymorph_polypile_items" in {t["id"] for t in eng.match_all(st_p2)}


def test_broad_code_mechanics_triggers():
    eng = game_tips.ContextualTipEngine()
    cases = [
        ("scroll_devouring_force_eat", base_state(inventory=[{"name": "吞噬卷轴"}])),
        ("scroll_enchantment_upgrade_and_limits", base_state(inventory=[{"name": "强化卷轴"}])),
        ("scroll_enchantment_upgrade_and_limits", base_state(inventory=[{"name": "油灯", "item_key": "oil lamp"}])),
        ("scroll_confused_high_value_tricks", base_state(inventory=[{"name": "毁灭卷轴"}])),
        ("scroll_genocide_warning_and_kind", base_state(inventory=[{"name": "灭绝卷轴"}])),
        ("scroll_replication_rules", base_state(inventory=[{"name": "sword", "replicated": True}])),
        ("cancellation_reset_ladder_and_golem_oneshot", base_state(inventory=[{"name": "取消之杖"}])),
        ("cancellation_reset_ladder_and_golem_oneshot", base_state(map_view={"visible_entities": [{"name": "铁傀儡", "is_constructed": True}], "visible_items": [], "visible_features": []})),
        ("charging_capacity_decay", base_state(inventory=[{"name": "充能卷轴"}])),
        ("holy_water_batch_bless_and_fountain_alchemy", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "喷泉", "feature_key": "fountain"}]})),
        ("blessed_potions_permanent_talents", base_state(inventory=[{"name": "能力提升药水"}])),
        ("workbench_entropy_and_sanctity", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "工作台", "feature_key": "workbench", "entropy": 60, "entropy_limit": 100}]})),
        ("altar_sacrifice_and_shrines", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "祭坛", "feature_key": "altar"}]})),
        ("throne_gold_trap", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "王座", "feature_key": "throne"}]})),
        ("prayer_tiers_and_requirements", base_state(player={**base_state()["player"], "hp": 5, "hp_max": 40, "karma": 300})),
        ("petrification_emergency_cure", base_state(player={**base_state()["player"], "effects": [{"name": "petrifying"}]})),
        ("gear_destroying_monsters_reach_counter", base_state(map_view={"visible_entities": [{"name": "锈蚀怪", "entity_key": "rust monster"}], "visible_items": [], "visible_features": []})),
        ("monster_elemental_reactions_and_witch_melt", base_state(map_view={"visible_entities": [{"name": "女巫", "entity_key": "witch"}], "visible_items": [], "visible_features": []})),
        ("floating_eye_and_gaze_blind_counter", base_state(map_view={"visible_entities": [{"name": "浮空巨眼", "entity_key": "floating eye"}], "visible_items": [], "visible_features": []})),
        ("dangerous_corpses_warning", base_state(map_view={"visible_entities": [], "visible_items": [{"items": [{"name": "鸡头蛇怪 尸体", "is_corpse": True, "corpse_key": "cockatrice"}]}], "visible_features": []})),
        ("bag_of_holding_sanctity_multiplier", base_state(inventory=[{"name": "收纳之袋"}])),
        ("porter_blessed_capture_and_loot_drop", base_state(inventory=[{"name": "捕捉袋"}])),
        ("magic_lamp_no_wish_blessed_genie", base_state(inventory=[{"name": "魔法油灯"}])),
        ("unicorn_horn_sanctity_and_affliction_break", base_state(inventory=[{"name": "独角兽角"}])),
        ("special_tools_hidden_uses", base_state(inventory=[{"name": "神笔"}])),
        ("spell_adept_breakpoints", base_state(spells=[{"name": "animate dead", "spell_key": "animate dead", "qualification": "unskilled"}])),
        ("boulder_crush_traps_fill_water_and_statues", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "boulder", "x": 2, "y": 2}]})),
        ("offbalanced_stairs_and_unarmed_gloves", base_state(player={**base_state()["player"], "offbalanced": True})),
        ("branch_sokoban_secrets", base_state(level={"name": "仓库番 1", "index": 4, "branch": "Sokoban"})),
        ("branch_medusa_lair_secrets", base_state(level={"name": "美杜莎领地", "index": 21, "branch": "Medusa Lair"})),
        ("punishment_special_mechanics", base_state(player={**base_state()["player"], "punishment": "midas touch"})),
        ("blessed_foods_and_race_metabolism", base_state(inventory=[{"name": "orange", "item_key": "orange"}])),
        ("karma_gated_artifacts", base_state(inventory=[{"name": "Miserus", "item_key": "Miserus"}])),
        ("darkness_and_status_immunity_matrix", base_state(spells=[{"name": "darkness", "spell_key": "darkness", "qualification": "champion"}])),
        ("shop_stall_restock_and_pricing", base_state(map_view={"visible_entities": [{"name": "商人", "entity_key": "merchant"}], "visible_items": [], "visible_features": []})),
        ("cursed_gain_level_and_reverse_potions", base_state(inventory=[{"name": "诅咒的 提升等级药水", "item_key": "potion of gain level"}])),
        ("potion_egg_corpse_throwing_bombs", base_state(inventory=[{"name": "麻痹药水", "item_key": "potion of paralysis"}])),
        ("knock_opening_rescue_engulfed_and_nook", base_state(spells=[{"name": "knock", "spell_key": "knock", "qualification": "master"}])),
        ("water_lava_ice_chasm_terrain", base_state(logs=[{"id": 1, "message": "There is deep water ahead."}])),
        ("bells_and_instruments_sanctity_tricks", base_state(inventory=[{"name": "争端之铃", "item_key": "bell of strife"}])),
        ("container_kicking_trap_and_grounding_fixtures", base_state(inventory=[{"name": "chest", "is_container": True}])),
        ("ball_chain_and_unpunish_loot", base_state(player={**base_state()["player"], "punishment": "ball & chain"})),
        ("all_branches_hidden_entrances", base_state(level={"name": "矿镇", "index": 3, "branch": "Minetown"})),
        ("grow_entity_ally_evolution", base_state(map_view={"visible_entities": [{"name": "森林女神", "entity_key": "dryad"}, {"name": "小狗", "allied": True}], "visible_items": [], "visible_features": []})),
        ("dual_wield_size_and_two_handed_crit", base_state(player={**base_state()["player"], "combat": {"is_dual_wield": True}})),
        # Container-penetrating trigger: scroll of identify inside Bag of Holding!
        ("eat_identify_and_herbivore_ally", base_state(inventory=[{"name": "收纳之袋", "is_container": True, "contents": [{"name": "鉴定卷轴", "item_key": "scroll of identify"}]}])),
        ("shop_bulk_buy_and_polypile_roi", base_state(map_view={"visible_entities": [{"name": "merchant", "entity_key": "merchant"}], "visible_items": [], "visible_features": []})),
        ("category_pool_armour_accessories", base_state(inventory=[{"name": "短靴", "item_key": "low boots", "type": "Boots"}])),
        ("category_pool_rings_and_earwear", base_state(inventory=[{"name": "力量之戒", "item_key": "ring of strength", "type": "Ring", "stock": "ring"}])),
        ("category_pool_eyewear_and_keys", base_state(inventory=[{"name": "spectacles", "item_key": "spectacles", "type": "Eyewear"}])),
        ("dragon_scale_evolution_and_types", base_state(inventory=[{"name": "silver dragon scales", "item_key": "silver dragon scales"}])),
        ("cheap_killer_tools_swatter_stake_camera", base_state(inventory=[{"name": "fly swatter", "item_key": "fly swatter"}])),
        ("high_essence_scrap_items", base_state(inventory=[{"name": "fedora", "item_key": "fedora"}], map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "工作台", "feature_key": "workbench"}]})),
        ("artifact_special_mechanics", base_state(inventory=[{"name": "Mirrorbright", "item_key": "Mirrorbright", "grade": "artifact"}])),
        ("playable_race_hidden_synergies", base_state(player={**base_state()["player"], "race": "changeling", "entity_key": "changeling"})),
        ("exploders_swallowers_stealers_counter", base_state(map_view={"visible_entities": [{"name": "gas spore", "entity_key": "gas spore"}], "visible_items": [], "visible_features": []})),
        ("silver_and_elemental_weaknesses_vs_reflection", base_state(map_view={"visible_entities": [{"name": "glass golem", "entity_key": "glass golem"}], "visible_items": [], "visible_features": []})),
        ("mounted_momentum_and_steed_shield", base_state(inventory=[{"name": "lance", "item_key": "lance", "quantity": 1}])),
        ("burst_firearms_and_dual_ranged", base_state(inventory=[{"name": "assault rifle", "item_key": "assault rifle", "quantity": 1}])),
        ("versus_weapons_and_bane_dice", base_state(inventory=[{"name": "dwarvish mattock", "item_key": "dwarvish mattock", "quantity": 1}])),
        ("deadly_and_lootable_traps", base_state(traps=[{"device_key": "water trap", "x": 5, "y": 5}])),
        ("figurine_golem_recipes_and_evolutions", base_state(inventory=[{"name": "magic figurine", "item_key": "magic figurine", "quantity": 1}])),
        ("five_shrines_complete_menu", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "sacred grove", "feature_key": "sacred grove"}]})),
        ("eggs_and_furniture_secrets", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "sarcophagus", "feature_key": "sarcophagus"}]})),
        ("hole_vs_stairs_and_keystone_kops", base_state(traps=[{"device_key": "hole", "x": 5, "y": 5}])),
        ("workbench_container_gold_porter_and_artifact", base_state(inventory=[{"name": "porter", "item_key": "porter", "quantity": 1}])),
        ("steed_and_companion_deep_mechanics", base_state(player={**base_state()["player"], "steed": {"name": "pony", "entity_key": "pony"}})),
        ("afflictions_diseases_and_cures", base_state(player={**base_state()["player"], "affliction": "sliming"})),
        ("revenant_and_regen_lock_mechanics", base_state(player={**base_state()["player"], "diet": "inediate"})),
        ("disarm_weapons_and_10_punishments", base_state(inventory=[{"name": "bullwhip", "item_key": "bullwhip", "quantity": 1}])),
        ("workbench_blessed_craft_and_unlock", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "workbench", "feature_key": "workbench"}]})),
        ("iron_bars_and_wall_element_reactions", base_state(spells=[{"name": "fireball", "spell_key": "fireball"}])),
        ("polymorph_anatomy_drop_no_break", base_state(player={**base_state()["player"], "is_polymorphed": True, "polymorph_entity": "adult red dragon"})),
        ("vault_guard_countdown_and_prison", base_state(map_view={"visible_entities": [{"name": "guard", "entity_key": "guard"}], "visible_items": [], "visible_features": []})),
        ("endgame_labyrinth_blackmarket_lich_abyss", base_state(level={"name": "黑市", "index": 18, "branch": "Black Market"})),
        ("erode_constitution_and_lifesaving_cursed", base_state(inventory=[{"name": "amulet of lifesaving", "item_key": "amulet of lifesaving", "quantity": 1}])),
        ("special_classes_hidden_traits", base_state(player={**base_state()["player"], "cls": "templar"})),
        ("clarity_anti_mindflayer_amnesia_and_lights", base_state(map_view={"visible_entities": [{"name": "mind flayer", "entity_key": "mind flayer"}], "visible_items": [], "visible_features": []})),
        ("karma_capacity_and_punish_formula", base_state(player={**base_state()["player"], "karma": -100})),
        ("ground_conductivity_and_full_upgrades", base_state(inventory=[{"name": "dunce cap", "item_key": "dunce cap", "quantity": 1}])),
        ("illusion_beam_dodge_conditions", base_state(inventory=[{"name": "cloak of displacement", "item_key": "cloak of displacement", "quantity": 1}])),
        ("magic_instruments_confused_tricks", base_state(inventory=[{"name": "fire horn", "item_key": "fire horn", "quantity": 1}])),
        ("wand_special_interactions", base_state(inventory=[{"name": "wand of locking", "item_key": "wand of locking", "quantity": 1}])),
        ("fountain_dip_anoint_and_refills", base_state(inventory=[{"name": "bag of tricks", "item_key": "bag of tricks", "quantity": 1}])),
        ("sacrifice_altar_rules", base_state(map_view={"visible_entities": [], "visible_items": [], "visible_features": [{"kind": "fixture", "name": "altar", "feature_key": "altar"}]})),
        ("charm_named_npc_bypass_mr", base_state(spells=[{"name": "charm", "spell_key": "charm"}])),
        ("blessed_potions_permanent_and_unpunish", base_state(inventory=[{"name": "potion of recovery", "item_key": "potion of recovery", "quantity": 1}])),
        ("pudding_iron_split_nymph_quantum", base_state(map_view={"visible_entities": [{"name": "black pudding", "entity_key": "black pudding"}], "visible_items": [], "visible_features": []})),
        ("skill_training_fast_formulas", base_state(player={**base_state()["player"], "is_polymorphed": True})),
        ("conveyance_probabilities_and_tin_egg_porter", base_state(inventory=[{"name": "tinning kit", "item_key": "tinning kit", "quantity": 1}])),
        ("levitation_kick_newton_recoil", base_state(player={**base_state()["player"], "properties": ["levitation"]})),
        ("negative_ability_score_and_unique_rules", base_state(map_view={"visible_entities": [{"name": "变形怪", "entity_key": "doppelgänger"}], "visible_items": [], "visible_features": []})),
        ("cripple_and_scaling_boost_equips", base_state(inventory=[{"name": "battle robe", "item_key": "battle robe", "quantity": 1}])),
        ("rare_monster_special_attacks", base_state(map_view={"visible_entities": [{"name": "genetic engineer", "entity_key": "genetic engineer"}], "visible_items": [], "visible_features": []})),
        ("worm_head_vs_tail_split", base_state(map_view={"visible_entities": [{"name": "purple worm", "entity_key": "purple worm"}], "visible_items": [], "visible_features": []})),
        ("gems_vs_glass_baubles_prices", base_state(inventory=[{"name": "blue glass bauble", "item_key": "blue glass bauble", "type": "Gem", "stock": "gem"}])),
        ("volatiles_steam_blood_and_specials", base_state(spells=[{"name": "cone of cold", "spell_key": "cone of cold"}])),
        ("starvation_and_ally_limit_formulas", base_state(player={**base_state()["player"], "nutrition": 50})),
        ("staggering_aim_and_overkill_spill", base_state(player={**base_state()["player"], "properties": ["inebriation"]})),
        ("animate_everything_furniture_traps_items", base_state(inventory=[{"name": "wand of animation", "item_key": "wand of animation", "quantity": 1}])),
		("search_shoot_and_untrap_formulas", base_state(equipment=[{"slot": "main hand", "name": "bow", "item_key": "bow", "skill": "bow"}])),
		("wiki_boost_offhand_and_attribute_scaling", base_state(inventory=[{"name": "沙漠之鹰", "item_key": "Deagle", "quantity": 1}])),
		("polymorph_form_abilities_and_diets", base_state(inventory=[{"name": "ring of polymorph control", "item_key": "ring of polymorph control", "quantity": 1}])),
    ]
    for expected_id, st in cases:
        matched_ids = {t["id"] for t in eng.match_all(st)}
        assert expected_id in matched_ids, f"Rule {expected_id} failed to match; got {matched_ids}"


def test_throttling_and_server_integration():
    server._tip_engine.reset()
    st1 = base_state(turn=10, inventory=[{"name": "鉴定卷轴", "item_key": "scroll of identify"}])
    sum1 = server._summarize_state(st1)
    assert "contextual_tips" in sum1
    assert any(t["id"] == "eat_identify_and_herbivore_ally" for t in sum1["contextual_tips"])

    # Next turn same scene -> compacted into active_tip_ids, not spamming full text
    st2 = base_state(turn=11, inventory=[{"name": "鉴定卷轴", "item_key": "scroll of identify"}])
    sum2 = server._summarize_state(st2)
    assert "contextual_tips" not in sum2
    assert "eat_identify_and_herbivore_ally" in (sum2.get("active_tip_ids") or [])

    # New trigger entity appears (pony) -> re-emits full tip because trigger set changed
    st3 = base_state(
        turn=12,
        inventory=[{"name": "鉴定卷轴", "item_key": "scroll of identify"}],
        map_view={"visible_entities": [{"name": "pony", "entity_key": "pony", "diet": "herbivore", "is_domestic": True}], "visible_items": [], "visible_features": []},
    )
    sum3 = server._summarize_state(st3)
    assert any(t["id"] == "eat_identify_and_herbivore_ally" for t in (sum3.get("contextual_tips") or []))

    # Search catalog works
    found = server._tip_engine.search(query="盗窃")
    assert any(t["id"] == "theft_self_steal_all_unique" for t in found)


def test_combat_math_and_proficiency():
    # 1) Exact AttackCheck verification across all 6 tiers (AC=5, DC=15 => need roll >= 10)
    # Unskilled (q=-1): fumble <=2 (10%), crit_min=21 (0% crit), hits = 10..20 => 11/20 = 55%
    u = pc.exact_attack_probs(5, 15, -1)
    assert u["hit_pct"] == 55.0 and u["crit_pct"] == 0.0 and u["fumble_pct"] == 10.0, u
    # Proficient (q=0): fumble <=1 (5%), crit_min=20 (5% crit), hits = 10..20 => 55%
    p = pc.exact_attack_probs(5, 15, 0)
    assert p["hit_pct"] == 55.0 and p["crit_pct"] == 5.0 and p["fumble_pct"] == 5.0, p
    # Champion (q=4): fumble <=1 (5%), crit_min=16 (25% crit), hits = 10..20 => 55%
    c = pc.exact_attack_probs(5, 15, 4)
    assert c["hit_pct"] == 55.0 and c["crit_pct"] == 25.0 and c["fumble_pct"] == 5.0, c

    # High DC case (AC=0, DC=22 => AC+20=20 <= DC so crit_min still auto-hits, but Critical=false)
    hd = pc.exact_attack_probs(0, 22, 4)
    assert hd["hit_pct"] == 25.0 and hd["crit_pct"] == 0.0, hd

    # 2) Two-handed 3x dice on crit vs one-handed 2x dice on crit
    one_h = pc.expected_damage_per_swing(10, 15, 4, "1d8+4", two_handed=False)
    two_h = pc.expected_damage_per_swing(10, 15, 4, "1d8+4", two_handed=True)
    assert one_h["normal_dmg_avg"] == 8.5 and one_h["crit_dmg_avg"] == 13.0, one_h
    assert two_h["crit_dmg_avg"] == 17.5, two_h

    # 3) Full state with combat_assessment + proficiency_brief + throttling
    st = base_state(
        turn=20,
        player={
            **base_state()["player"],
            "level": 8,
            "hp": 60,
            "hp_max": 60,
            "combat": {
                "skill_bonus": 3,
                "attack_class_melee": 9,
                "defence": 16,
                "attack_delay": 10,
                "is_dual_wield": False,
                "primary_weapon_skill": "heavy blade",
                "primary_weapon_qual": "specialist",
                "primary_weapon_qual_index": 1,
                "primary_weapon_two_handed": True,
                "primary_weapon_damage_type": "Slash",
                "primary_weapon_dice": "2d6+6",
                "primary_weapon_avg": 13.0,
            },
            "skills": [
                {"skill": "heavy blade", "category": "Offensive", "qualification": "specialist", "qual_index": 1, "rating": 260},
                {"skill": "heavy armour", "category": "Defensive", "qualification": "unskilled", "qual_index": -1, "rating": -400},
                {"skill": "transmutation", "category": "Mystical", "qualification": "expert", "qual_index": 2, "rating": 720},
                {"skill": "crafting", "category": "Utility", "qualification": "master", "qual_index": 3, "rating": 1200},
            ],
        },
        equipment=[
            {"slot": "both hands", "name": "two-handed sword", "item_key": "two-handed sword", "skill": "heavy blade", "two_handed": True},
            {"slot": "suit", "name": "plate mail", "item_key": "plate mail", "skill": "heavy armour"},
        ],
        inventory=[
            {"index": 0, "name": "book of fireball", "item_key": "book of fireball", "type": "Book"},
            {"index": 1, "name": "long sword", "item_key": "long sword", "skill": "medium blade", "damage_dice": "1d8"},
        ],
        spells=[
            {"index": 0, "name": "polymorph", "spell_key": "polymorph", "school": "transmutation", "qualification": "expert", "qual_index": 2, "mana_cost": 30, "mastery_level": 1},
        ],
        map_view={
            "visible_entities": [
                {
                    "name": "ogre",
                    "entity_key": "ogre",
                    "hostile": True,
                    "dist": 2,
                    "x": 5,
                    "y": 5,
                    "hp": 40,
                    "hp_max": 40,
                    "defence": 14,
                    "defence_slash": 13,
                    "attack_class": 6,
                    "damage_class": "2d4+2",
                    "attack_delay": 12,
                }
            ],
            "visible_items": [],
            "visible_features": [],
        },
    )

    server._tip_engine.reset()
    server._prof_throttler.reset()
    s1 = server._summarize_state(st)
    assert "combat_assessment" in s1 and len(s1["combat_assessment"]) == 1
    ca = s1["combat_assessment"][0]
    assert ca["target_dc"] == 13  # Slash defence picked!
    assert ca["my_vs_target"]["hit_pct"] == 85.0  # AC 9 vs DC 13, roll 4..20 = 17/20 = 85%
    assert ca["my_vs_target"]["crit_pct"] == 10.0  # Specialist = 19..20 = 10%
    assert "proficiency_brief" in s1
    pb = s1["proficiency_brief"]
    assert any("生疏护甲" in w for w in pb["warnings"])
    assert len(pb["learned_spells"]) == 1
    assert "master" in pb["learned_spells"][0]["u_to_c"]
    assert "PolymorphItemAndEntityAndTrap" in pb["learned_spells"][0]["u_to_c"]["master"]
    assert len(pb["carried_spellbooks"]) == 1
    assert any(t["id"] == "unskilled_gear_penalty_alert" for t in s1.get("contextual_tips") or [])
    assert any(t["id"] == "combat_formulas_reference" for t in s1.get("contextual_tips") or [])

    # Next turn same loadout -> proficiency_brief throttled
    s2 = server._summarize_state({**st, "turn": 21})
    assert "proficiency_brief" not in s2
    assert "combat_assessment" in s2  # live enemy math always updates

    # 4) Verify RelativeAttackModifier + hazard threat + resistance_note
    st_rel = base_state(
        player={
            **base_state()["player"],
            "properties": ["blindness"],
            "combat": {
                "skill_bonus": 2,
                "attack_class_melee": 10,
                "defence": 15,
                "attack_delay": 10,
                "primary_weapon_skill": "medium blade",
                "primary_weapon_qual_index": 0,
                "primary_weapon_dice": "1d8+2",
            },
        },
        map_view={
            "visible_entities": [
                {
                    "name": "cockatrice",
                    "entity_key": "cockatrice",
                    "hostile": True,
                    "dist": 1,
                    "hp": 10,
                    "hp_max": 10,
                    "defence": 14,
                    "attack_class": 4,
                    "damage_class": "1d3",
                    "attack_delay": 10,
                    "hazards": ["melee:petrifying", "retaliate:petrifying"],
                }
            ],
            "visible_items": [],
            "visible_features": [],
        },
    )
    ev = pc.evaluate_combat_matchups(st_rel)
    assert ev[0]["my_vs_target"]["ac"] == 8  # 10 - 2 blindness penalty
    assert "失明-2命中" in ev[0]["my_vs_target"]["rel_mods"]
    assert ev[0]["threat"] == "dangerous_hazard"
    assert "石化" in ev[0]["hazard_advice"]
    assert "无视魔法抗性" in pc.lookup_spell_progression("darkness")["resistance_note"]

    # All 61 spells loaded with 0 truncation
    assert len(pc.SPELL_PROGRESSION) == 61
    assert sum(1 for v in pc.SPELL_PROGRESSION.values() for t in v["tiers"].values() if "…" in t) == 0

    # Item catalog & shop bulk-buy guide verification
    assert len(ik.ITEM_CATALOG) >= 600
    rank_info = ik.query_item_guide(category="shop_buy_ranking")
    assert rank_info["mode"] == "shop_bulk_buy_ranking"
    assert len(rank_info["categories_comparison"]) == 7
    boots_g = ik.query_item_guide(category="boots")
    assert boots_g["polypile_shop_pool_count"] == 11 and boots_g["good_rate_pct"] > 40
    gloves_g = ik.query_item_guide(category="gloves")
    assert gloves_g["polypile_shop_pool_count"] == 6 and gloves_g["good_rate_pct"] > 40
    ring_g = ik.query_item_guide(category="ring")
    assert ring_g["polypile_shop_pool_count"] == 34 and ring_g["good_rate_pct"] > 70

    # New categories: recipe (23 golems), entity (691 monsters), weapon, food
    rec_g = ik.query_item_guide(category="recipe")
    assert rec_g["mode"] == "golem_figurine_recipes" and rec_g["total"] == 23
    ent_g = ik.query_item_guide(category="entity", query="glass golem")
    assert ent_g["mode"] == "entity_encyclopedia" and ent_g["count"] >= 1
    assert "reflection" in (ent_g["entities"][0].get("talents") or [])
    wp_g = ik.query_item_guide(category="weapon")
    assert wp_g["total_items"] >= 100 and wp_g["artifact_weapons_count"] >= 10
    fd_g = ik.query_item_guide(category="food")
    assert fd_g["total_items"] >= 30

    # Wiki catalog & full weapon/boost fields (Deagle / Giantslayer / Ravenbow / Attributes)
    deagle_s = ik.query_item_guide(query="沙漠之鹰")
    assert deagle_s["count"] >= 1 and "单手" in deagle_s["items"][0] and "增幅全部近战/远程伤害" in deagle_s["items"][0]
    giant_s = ik.query_item_guide(query="巨人杀手")
    assert giant_s["count"] >= 1 and "单手" in giant_s["items"][0] and ("力量" in giant_s["items"][0] or "strength" in giant_s["items"][0])
    raven_s = ik.query_item_guide(query="鸦羽")
    assert raven_s["count"] >= 1 and "双手" in raven_s["items"][0]
    wiki_attr = ik.query_item_guide(category="attribute")
    assert wiki_attr["mode"] == "wiki_attributes" and wiki_attr["count"] == 6
    wiki_traps = ik.query_item_guide(category="trap")
    assert wiki_traps["mode"] == "wiki_traps" and wiki_traps["count"] >= 35
    wiki_shrines = ik.query_item_guide(category="shrine")
    assert wiki_shrines["mode"] == "wiki_shrines" and wiki_shrines["count"] == 5
    wiki_diets = ik.query_item_guide(category="diet")
    assert wiki_diets["mode"] == "wiki_diets" and wiki_diets["count"] >= 10
    wiki_morph = ik.query_item_guide(category="polymorph")
    assert wiki_morph["mode"] == "wiki_polymorph_forms" and wiki_morph["count"] >= 3
    wiki_morph_zh = ik.query_item_guide(category="polymorph", query="金属食性")
    assert wiki_morph_zh["matching_non_unique_forms_count"] >= 3
    ent_phase_zh = ik.query_item_guide(category="entity", query="相位转移")
    assert ent_phase_zh["count"] >= 1 and any(x["name"] == "xorn" for x in ent_phase_zh["entities"])
    wiki_mats = ik.query_item_guide(category="material")
    assert wiki_mats["mode"] == "wiki_materials" and wiki_mats["count"] >= 15
    wiki_evos = ik.query_item_guide(category="evolution")
    assert wiki_evos["mode"] == "wiki_evolutions" and wiki_evos["count"] >= 45
    wiki_shops = ik.query_item_guide(category="shop")
    assert wiki_shops["mode"] == "wiki_shops" and wiki_shops["count"] >= 10
    wiki_spells = ik.query_item_guide(category="spell", query="火球")
    assert wiki_spells["mode"] == "wiki_spells" and wiki_spells["count"] >= 1
    ent_xorn = ik.query_item_guide(category="entity", query="xorn")
    assert ent_xorn["count"] >= 1 and ent_xorn["entities"][0]["anatomy"]["hands"] is True
    assert "phasing" in (ent_xorn["entities"][0].get("talents") or []) and len(ent_xorn["entities"][0].get("attacks") or []) == 4
    wiki_all = ik.query_item_guide(category="wiki", query="力量")
    assert wiki_all["wiki_count"] >= 1
    assert "attribute_wiki_definitions" in pc.COMBAT_FORMULAS
    assert "DamageBoost" in pc.COMBAT_FORMULAS["attribute_wiki_definitions"]

    # Combat assessment reflects monster reflection + silver 2x vulnerability
    st_sil = base_state(
        turn=25,
        equipment=[{"slot": "main hand", "name": "silver long sword", "item_key": "silver long sword", "material": "silver"}],
        player={
            **base_state()["player"],
            "level": 6, "hp": 50, "hp_max": 50,
            "combat": {"attack_class_melee": 10, "defence": 15, "attack_delay": 10, "primary_weapon_qual_index": 0, "primary_weapon_dice": "1d8+2"},
        },
        map_view={
            "visible_entities": [
                {"name": "vampire", "entity_key": "vampire", "hostile": True, "dist": 1, "hp": 30, "hp_max": 30, "defence": 12, "attack_class": 5, "damage_class": "1d6", "attack_delay": 10, "hazards": []},
                {"name": "glass golem", "entity_key": "glass golem", "hostile": True, "dist": 2, "hp": 40, "hp_max": 40, "defence": 16, "attack_class": 6, "damage_class": "2d6", "attack_delay": 10, "hazards": []},
            ],
            "visible_items": [], "visible_features": [],
        },
    )
    ev_sil = pc.evaluate_combat_matchups(st_sil)
    assert any("银" in n or "silver" in n for n in (ev_sil[0].get("entity_notes") or []))
    assert ev_sil[0]["my_vs_target"]["exp_dmg"] > 10.0  # doubled by silver vulnerability!
    assert any("反射射线" in n for n in (ev_sil[1].get("entity_notes") or []))


def test_edible_item_polymorph_guide():
    eng = game_tips.ContextualTipEngine()

    # 1a) ring of polymorph (bone) -> fabrivore / geophagy + brown pudding / stone giant + Step 1..Step 4
    st_ring = base_state(
        inventory=[{"index": 0, "name": "ring of polymorph", "item_key": "ring of polymorph", "material": "bone"}]
    )
    tips_ring = {t["id"]: t for t in eng.match_all(st_ring)}
    assert "edible_item_polymorph_guide" in tips_ring
    tip_ring = tips_ring["edible_item_polymorph_guide"]["tip"]
    assert "fabrivore" in tip_ring and "geophagy" in tip_ring
    assert "brown pudding" in tip_ring and "stone giant" in tip_ring
    for step in ("Step 1", "Step 2", "Step 3", "Step 4"):
        assert step in tip_ring
    assert "operate_square" in tip_ring and "use(idx)" in tip_ring and "Revert" in tip_ring

    # 1b) shield of reflection (silver) -> metalivore + rust monster / grey ooze + Step 1..Step 4
    st_shield = base_state(
        inventory=[{"index": 1, "name": "shield of reflection", "item_key": "shield of reflection", "material": "silver"}]
    )
    tips_shield = {t["id"]: t for t in eng.match_all(st_shield)}
    assert "edible_item_polymorph_guide" in tips_shield
    tip_shield = tips_shield["edible_item_polymorph_guide"]["tip"]
    assert "metalivore" in tip_shield
    assert "rust monster" in tip_shield and "grey ooze" in tip_shield
    for step in ("Step 1", "Step 2", "Step 3", "Step 4"):
        assert step in tip_shield
    assert "operate_square" in tip_shield and "use(idx)" in tip_shield and "Revert" in tip_shield

    # 2) Clean base_state() still produces zero tips
    eng.reset()
    clean_res = eng.inject_for_state(base_state())
    assert clean_res["contextual_tips"] == [], f"Expected 0 tips on clean base_state(), got {clean_res}"
    assert clean_res["active_tip_ids"] == []


def test_blessed_genocide_calculator():
    eng = game_tips.ContextualTipEngine()

    # 1) Blessed scroll of genocide as human with shopkeeper (self-risk), baby orange dragon (dragon kind), fairy (magical res)
    st = base_state(
        inventory=[
            {
                "index": 0,
                "name": "blessed scroll of genocide",
                "item_key": "scroll of genocide",
                "sanctity": "Blessed",
            }
        ],
        map_view={
            "visible_entities": [
                {"name": "shopkeeper", "entity_key": "shopkeeper", "kind": "human", "x": 3, "y": 4},
                {"name": "baby orange dragon", "entity_key": "baby orange dragon", "x": 6, "y": 4},
                {"name": "fairy", "entity_key": "fairy", "kind": "fairy", "x": 8, "y": 2},
            ],
            "visible_items": [],
            "visible_features": [],
        },
    )
    tips = {t["id"]: t for t in eng.match_all(st)}
    assert "blessed_genocide_calculator" in tips
    tip = tips["blessed_genocide_calculator"]
    tip_text = tip["tip"]
    assert "kind=human" in tip["title"]
    assert "kind=human" in tip_text

    # Self-genocide warning on shopkeeper (kind=human)
    assert "禁止目标/自我灭绝" in tip_text
    assert "shopkeeper" in tip_text and "kind=human" in tip_text
    assert "自我灭绝" in tip_text

    # Dragon coverage breakdown (non-magic-resistant dragons + magic-immune dragon note)
    assert "baby orange dragon" in tip_text and "kind=dragon" in tip_text
    assert "可灭绝同种类无魔抗常规怪 37 种" in tip_text
    assert "同类有魔抗豁免 11 种" in tip_text
    assert "ancient gold dragon" in tip_text

    # Fairy has magical resistance
    assert "fairy" in tip_text and "kind=fairy" in tip_text
    assert "目标自带魔法抗性" in tip_text
    assert "可灭绝同种类无魔抗常规怪 8 种" in tip_text
    assert "同类有魔抗豁免 1 种" in tip_text

    # 2) Polymorphed as elf -> player_kind resolves to "elf" instead of "human", shopkeeper no longer self-risk
    st_poly = base_state(
        player={
            **base_state()["player"],
            "race": "human",
            "entity_key": "human",
            "is_polymorphed": True,
            "polymorph_entity": "elf",
        },
        inventory=[
            {
                "index": 0,
                "name": "blessed scroll of genocide",
                "item_key": "scroll of genocide",
                "sanctity": "Blessed",
            }
        ],
        map_view={
            "visible_entities": [
                {"name": "shopkeeper", "entity_key": "shopkeeper", "kind": "human", "x": 3, "y": 4},
            ],
            "visible_items": [],
            "visible_features": [],
        },
    )
    tips_poly = {t["id"]: t for t in eng.match_all(st_poly)}
    assert "blessed_genocide_calculator" in tips_poly
    poly_tip = tips_poly["blessed_genocide_calculator"]
    assert "kind=elf" in poly_tip["title"]
    assert "kind=elf" in poly_tip["tip"]
    assert "kind=human" in poly_tip["tip"]  # shopkeeper's kind=human
    assert "禁止目标/自我灭绝" not in poly_tip["tip"]
    assert "self_kind:elf" in poly_tip["matched_by"] or "kind=elf" in poly_tip["tip"]

    # 3) Clean base_state() stays silent ([])
    eng.reset()
    clean_res = eng.inject_for_state(base_state())
    assert clean_res["contextual_tips"] == [], f"Expected 0 tips on clean base_state(), got {clean_res}"
    assert clean_res["active_tip_ids"] == []


def test_package_data_and_env_resolution_and_mcp_tools():
    # 1) Package version & all 4 JSON catalogs loaded from pathos_mcp/data/
    assert pathos_mcp.__version__ == "0.1.0"
    assert len(ik.ITEM_CATALOG) >= 600, "item_catalog.json failed to load in item_knowledge"
    assert len(ik.ENTITY_CATALOG) >= 600, "entity_catalog.json failed to load in item_knowledge"
    assert len(ik.WIKI_CATALOG) >= 10 and "spells" in ik.WIKI_CATALOG, "wiki_catalog.json failed to load"
    assert len(pc.SPELL_PROGRESSION) == 61, "spells_progression.json failed to load in proficiency_combat"
    assert len(pc.ENTITY_CATALOG) >= 600, "entity_catalog.json failed to load in proficiency_combat"
    assert len(pc.ITEM_CATALOG_BY_KEY) >= 600, "item_catalog.json failed to load in proficiency_combat"
    assert len(game_tips._get_edible_buff_catalog()) >= 50, "item_catalog.json failed to load in game_tips"
    assert len(game_tips._get_entity_catalog()) >= 600, "entity_catalog.json failed to load in game_tips"

    # 2) audit_run.resolve_runs_dir & resolve_adventures_dir env overrides + missing dir message
    env_keys = ("PATHOS_RUNS_DIR", "PATHOS_LOG_DIR", "PATHOS_ADVENTURES_DIR", "PATHOS_GAME_DIR")
    saved = {k: os.environ.get(k) for k in env_keys}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            runs_override = os.path.join(tmp, "custom_runs")
            log_override = os.path.join(tmp, "custom_logs")
            adv_override = os.path.join(tmp, "custom_adv")
            game_override = os.path.join(tmp, "custom_game")

            for k in env_keys:
                os.environ.pop(k, None)

            os.environ["PATHOS_LOG_DIR"] = log_override
            assert audit_run.resolve_runs_dir() == os.path.join(os.path.abspath(log_override), "runs")

            os.environ["PATHOS_RUNS_DIR"] = runs_override
            assert audit_run.resolve_runs_dir() == os.path.abspath(runs_override)
            explicit_runs = os.path.join(tmp, "arg_runs")
            assert audit_run.resolve_runs_dir(explicit_runs) == os.path.abspath(explicit_runs)

            os.environ["PATHOS_GAME_DIR"] = game_override
            assert audit_run.resolve_adventures_dir() == os.path.join(os.path.abspath(game_override), "Adventures")

            os.environ["PATHOS_ADVENTURES_DIR"] = adv_override
            assert audit_run.resolve_adventures_dir() == os.path.abspath(adv_override)
            explicit_adv = os.path.join(tmp, "arg_adv")
            assert audit_run.resolve_adventures_dir(explicit_adv) == os.path.abspath(explicit_adv)

            missing_rep = audit_run.audit_adventure(adventures_dir=os.path.join(tmp, "nonexistent_adv"))
            assert missing_rep.get("ok") is False
            assert "PATHOS_ADVENTURES_DIR" in missing_rep.get("error", "")
            assert "PATHOS_GAME_DIR" in missing_rep.get("error", "")
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # 3) Verify all 11 MCP tools are registered on server.mcp
    expected_tools = {
        "pathos_health",
        "pathos_get_ui",
        "pathos_think",
        "pathos_get_tips",
        "pathos_item_guide",
        "pathos_combat_and_proficiency",
        "pathos_get_state",
        "pathos_act",
        "pathos_act_batch",
        "pathos_navigate",
        "pathos_postgame_audit",
    }
    tools = asyncio.run(server.mcp.list_tools())
    registered_names = {t.name for t in tools}
    assert len(tools) == 11, f"Expected 11 MCP tools, got {len(tools)}: {sorted(registered_names)}"
    assert registered_names == expected_tools, f"Tool mismatch: {registered_names ^ expected_tools}"


if __name__ == "__main__":
    test_clean_scene_zero_noise()
    test_identify_and_herbivore_triggers()
    test_theft_unique_and_polymorph_triggers()
    test_broad_code_mechanics_triggers()
    test_throttling_and_server_integration()
    test_combat_math_and_proficiency()
    test_edible_item_polymorph_guide()
    test_blessed_genocide_calculator()
    test_package_data_and_env_resolution_and_mcp_tools()
    print(f"ALL TESTS PASSED! Total tip rules: {len(game_tips.TIP_RULES)}, Total 6-tier spells: {len(pc.SPELL_PROGRESSION)}")
