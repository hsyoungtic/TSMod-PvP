"""Extract the supported PvP commands and stats from the installed game's tables."""

from buff_schema import BUFF_IDS

MANAGED_FIELD_SKILLS = {
    "BATTLE_ABILITY_LADDER": ("ladder", "LADDER", "LADDER", "BATTLE_LADDER"),
    "BATTLE_ABILITY_LADDER_2": ("ladder", "LADDER", "LADDER", "BATTLE_LADDER_2"),
    "BATTLE_ABILITY_BOOBY_TRAP": ("trap", "BOOBY_TRAP", "SET_TRAP", "BATTLE_TRAP_DAMAGE"),
    "BATTLE_ABILITY_SPRINGBOARD": ("trap", "SPRINGBOARD", "SET_TRAP", "BATTLE_TRAP_SPRING"),
    "BATTLE_ABILITY_TURRET": ("turret", "TURRET", "SET_TURRET", "UNIT_MASTER_OBJ_TURRET"),
}


def values(row):
    return {key: field["v"] for key, field in row.items()}


def enum(value):
    return value.rsplit("::", 1)[-1]


def combat_catalog(rules, tables, buff_tables=None, item_rows=()):
    jobs, weapons, growth, abilities, attacks, params, corrections = tables

    def teleport(data, definition):
        return (definition is not None and data.get("SelfId") == "BATTLE_ATTACKPARAM_ABILITY_TELEPORT"
                and enum(definition["eOptionalEffect"]) == "CHANGE_LOCATION"
                and enum(data["eOptionalMoveTypeForDefender"]) == "TELEPORT"
                and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                and enum(data["eEffectableRangeType"]) == "POINT")

    def catapult(data, definition):
        return (definition is not None and definition["SelfId"] == "BATTLE_ABILITY_HORSE_TACKLE"
                and definition["FNameParam1"] == "BATTLE_ATTACKPARAM_ABILITY_HORSE_TACKLE_MOVE"
                and data.get("SelfId") == "BATTLE_ATTACKPARAM_ABILITY_HORSE_TACKLE"
                and enum(definition["eOptionalEffect"]) == "CHANGE_LOCATION"
                and enum(data["eOptionalMoveTypeForDefender"]) == "CATAPULT"
                and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                and enum(data["eEffectableRangeType"]) == "POINT")

    def cyclone(data, definition):
        return (definition is not None and enum(definition["eAbilityClassType"]) == "CHANGE_DIRECTION"
                and data["SelfId"] in {"BATTLE_ATTACKPARAM_ABILITY_CYCLONE", "BATTLE_ATTACKPARAM_ABILITY_CYCLONE_RITUAL"}
                and enum(data["eEffectableRangeType"]) == "CONE" and enum(data["eElementalType"]) == "WIND"
                and data["bChangeDirectionEffect"] and not (data["bSpread"] or data["bSpreadFire"]))

    def rewind(data, definition):
        if not definition or enum(definition["eAbilityClassType"]) != "GO_BACK_ONE_TURN":
            return None
        signature = (definition["SelfId"], data["SelfId"], definition["iParam1"],
                     enum(data["eTargetCategory"]), enum(data["eEffectableRangeType"]),
                     enum(data["eAttackableRangeType"]), enum(data["eOptionalMoveTypeForDefender"]))
        return {
            ("BATTLE_ABILITY_TIME_REWIND", "BATTLE_ATTACKPARAM_ABILITY_TIME_REWIND", 1,
             "FOR_ALL", "POINT", "STANDARD", "GOBACK_ONETURN"): "unit",
            ("BATTLE_ABILITY_DEJAVU", "BATTLE_ATTACKPARAM_ABILITY_DEJAVU", 3,
             "FOR_ALL", "EXISTS_UNIT", "EVERY", "NONE"): "all",
        }.get(signature)

    def prayer(data, definition, kind, parameter):
        return (definition
                and definition["SelfId"] == "BATTLE_ABILITY_PRAY_" + kind
                and data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_PRAY_" + kind
                and enum(definition["eAbilityClassType"]) == "PRAY_WEATHER"
                and definition["iParam1"] == parameter
                and enum(data["eAttackType"]) == "GENERATE"
                and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                and enum(data["eEffectableRangeType"]) == "POINT"
                and data["iMaxTargetRange"] == 0 and data["bActivateNow"])

    def gale(data, definition):
        return prayer(data, definition, "GALE", 2)

    def rain(data, definition):
        return prayer(data, definition, "RAINY", 1)

    def swaps_positions(data, definition):
        return (definition is not None and data.get("SelfId") == "BATTLE_ATTACKPARAM_ABILITY_SWAP_UNIT"
                and enum(definition["eAbilityClassType"]) == "SWAP_POSITION"
                and enum(data["eTargetCategory"]) == "FOR_ALL"
                and enum(data["eEffectableRangeType"]) == "POINT"
                and enum(data["eOptionalMoveType"]) == "EXCHANGE"
                and enum(data["eOptionalMoveTypeForDefender"]) == "EXCHANGE")

    def field_command(data, definition):
        if not definition or enum(data["eAttackType"]) != "GENERATE" or enum(data["eEffectableRangeType"]) != "POINT":
            return None
        signature = (definition["SelfId"], data["SelfId"], enum(definition["eAbilityClassType"]),
                     enum(data["eTargetCategory"]), enum(data["eOptionalMoveType"]),
                     enum(data["eOptionalMoveTypeForDefender"]))
        managed = MANAGED_FIELD_SKILLS.get(definition["SelfId"])
        if managed:
            kind, parameter, ability_class, _ = managed
            if signature[1:] == ("BATTLE_ATTACKPARAM_ABILITY_" + parameter, ability_class, "NONE", "NONE", "NONE"):
                return kind
        return {
            ("BATTLE_ABILITY_DECOY", "BATTLE_ATTACKPARAM_ABILITY_DECOY",
             "SPAWN_UNIT", "NONE", "NONE", "NONE"): "decoy_spawn",
            ("BATTLE_ABILITY_SWAP_DECOY", "BATTLE_ATTACKPARAM_ABILITY_SWAP_DECOY",
             "SWAP_POSITION", "FOR_FRIEND", "EXCHANGE", "EXCHANGE"): "decoy_swap",
        }.get(signature)

    def mimic_copy(data, definition):
        return (definition
                and definition["SelfId"] == "BATTLE_ABILITY_COPY_ABILITY"
                and enum(definition["eAbilityClassType"]) == "MIMIC"
                and data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_COPY_ABILITY"
                and enum(data["eTargetCategory"]) == "FOR_ENEMY"
                and enum(data["eEffectableRangeType"]) == "POINT"
                and data["bActivateNow"] and data["fUseTP"] == 0)

    def restrictions(data, definition):
        blocked = []
        if not data:
            return ["missing_attack_parameters"]
        if not data["bActivateNow"] and not delayed_attack(data):
            blocked.append("charge_time")
        if data.get("bOverHeal") and (definition is None or definition["SelfId"] != "BATTLE_ABILITY_OVER_HEAL"):
            blocked.append("overheal")
        if not wall_of_ice(data) and not puddle_propagation(data, definition) and (
            (enum(data["eElementalType"]) != "NONE"
             and not (terrain_effect(data) or charged_thunder(data) or cyclone(data, definition))) or any(data[field] for field in (
                "bSpread", "bSpreadFire", "bIsLandEffectForceTransitionToEndStatus",
            ))
        ):
            blocked.append("terrain")
        if data["StatusEffectId"] != "None" and not grants_extra_series(data, definition) and not ailment(data):
            blocked.append("status")
        if data["iConsumeItem"] or data["ConsumeItemId"] != "None":
            blocked.append("item_cost")
        if data["BuffEffectId"] != "None" and not supported_buff(data)[0]:
            blocked.append("buff")
        field_object = field_command(data, definition)
        swap = swaps_positions(data, definition) or field_object == "decoy_swap"
        if not swap and (enum(data["eOptionalMoveType"]) not in {"NONE", "JUMP", "TRY_THROUGH", "TACKLE"}
                         or (enum(data["eOptionalMoveTypeForDefender"]) != "NONE"
                             and not (teleport(data, definition) or catapult(data, definition)
                                      or rewind(data, definition) or backward_toss(data)))):
            blocked.append("special_movement")
        if definition and (definition["LuaEvent"] or
                           (enum(definition["eAbilityClassType"]) != "NONE"
                            and not native_whisper(data, definition)
                            and not transfers_all_tp(data, definition)
                            and not advances_turn(data, definition)
                            and not grants_extra_series(data, definition)
                            and not decimal_hp_attack(data, definition)
                            and not drains_tp(data, definition)
                            and not charged_fire(data, definition)
                            and not cyclone(data, definition)
                            and not rewind(data, definition)
                            and not mimic_copy(data, definition)
                            and not gale(data, definition)
                            and not rain(data, definition)
                            and not mixed_hp_line(data, definition)
                            and terrain_effect(data) not in {"ice_tomb", "ice_line"}
                            and not native_condition(data, definition) and not swap and not field_object)):
            blocked.append("special_rule")
        if not action(data, definition):
            blocked.append("unsupported_effect")
        return blocked

    def native_whisper(data, definition):
        return (enum(definition["eAbilityClassType"]) == "WHISPER"
                and (data["SelfId"], data["StatusEffectId"]) == (
                    "BATTLE_ATTACKPARAM_ABILITY_WHISPER", "BATTLE_STATUSEFFECTATK_APLLY_TEMPTATION",
                )
                and (enum(data["eTargetCategory"]), enum(data["eEffectableRangeType"])) == ("FOR_ENEMY", "POINT"))

    def ailment(data):
        return {
            ("BATTLE_ATTACKPARAM_ABILITY_POISON_THROW", "BATTLE_STATUSEFFECTATK_APLLY_POISON_II"): "P",
            ("BATTLE_ATTACKPARAM_ABILITY_AUTO_POSION", "BATTLE_STATUSEFFECTATK_APLLY_POISON_II_P019"): "M",
            ("BATTLE_ATTACKPARAM_ABILITY_BLIND_ARROW", "BATTLE_STATUSEFFECTATK_APLLY_BLIND_II"): "B",
            ("BATTLE_ATTACKPARAM_ABILITY_SLEEPY_DAGGER", "BATTLE_STATUSEFFECTATK_APLLY_SLEEP_II"): "S",
            ("BATTLE_ATTACKPARAM_ABILITY_TRANQUILIZER", "BATTLE_STATUSEFFECTATK_APLLY_SLEEP_II"): "T",
            ("BATTLE_ATTACKPARAM_ABILITY_BREAK_SKULL", "BATTLE_STATUSEFFECTATK_APLLY_SLEEP_II"): "K",
            ("BATTLE_ATTACKPARAM_ABILITY_POISON_DANCE", "BATTLE_STATUSEFFECTATK_APLLY_POISON_II"): "G",
            ("BATTLE_ATTACKPARAM_ABILITY_STATUS_CURE_MAGIC", "BATTLE_STATUSEFFECTATK_REMOVE_ALL"): "C",
            ("BATTLE_ATTACKPARAM_ABILITY_REGEN", "BATTLE_STATUSEFFECTATK_APLLY_REGENE"): "R",
            ("BATTLE_ATTACKPARAM_ABILITY_STITCH_SHADOW", "BATTLE_STATUSEFFECTATK_APLLY_IMMOVABLE_II"): "I",
            ("BATTLE_ATTACKPARAM_ABILITY_FOOT_SWEEP", "BATTLE_STATUSEFFECTATK_APLLY_IMMOVABLE"): "I",
            ("BATTLE_ATTACKPARAM_ABILITY_IVY_BEAM", "BATTLE_STATUSEFFECTATK_APLLY_IMMOVABLE"): "I",
            ("BATTLE_ATTACKPARAM_ABILITY_STEALTH", "BATTLE_STATUSEFFECTATK_APLLY_STEALTH"): "V",
            ("BATTLE_ATTACKPARAM_ABILITY_ABSORB_FIRE", "BATTLE_STATUSEFFECTATK_APLLY_ABSORB_FIRE"): "F",
            ("BATTLE_ATTACKPARAM_ABILITY_STARDUST", "BATTLE_STATUSEFFECTATK_APLLY_PARALYSIS_II"): "A",
            ("BATTLE_ATTACKPARAM_ABILITY_ICY", "BATTLE_STATUSEFFECTATK_APLLY_SILENCE_II"): "E",
            ("BATTLE_ATTACKPARAM_ABILITY_AUTO_ATTACK_BOW", "BATTLE_STATUSEFFECTATK_APLLY_AMBUSH_BY_BOW"): "Y",
            ("BATTLE_ATTACKPARAM_ABILITY_SPEECH", "BATTLE_STATUSEFFECTATK_APLLY_SLEEP_SILENCE"): "E",
            ("BATTLE_ATTACKPARAM_ABILITY_REVENGE_FLAME", "BATTLE_STATUSEFFECTATK_APLLY_COUNTER_FIRE"): "J",
            ("BATTLE_ATTACKPARAM_ABILITY_DELAY_DAMAGE", "BATTLE_STATUSEFFECTATK_APLLY_DELAY_DAMAGE_1T"): "L",
            ("BATTLE_ATTACKPARAM_ABILITY_SPARK", "BATTLE_STATUSEFFECTATK_APLLY_PARALYSIS"): "A",
            ("BATTLE_ATTACKPARAM_ABILITY_LIGHTNING", "BATTLE_STATUSEFFECTATK_APLLY_PARALYSIS_II"): "A",
            ("BATTLE_ATTACKPARAM_ABILITY_GLASS_SHIELD", "BATTLE_STATUSEFFECTATK_APLLY_INVINCIBLE_COUNT"): "H",
            ("BATTLE_ATTACKPARAM_ABILITY_REFLECT_ICE", "BATTLE_STATUSEFFECTATK_APLLY_REFLECT_ICE"): "N",
            ("BATTLE_ATTACKPARAM_ABILITY_AUTO_REVIVE", "BATTLE_STATUSEFFECTATK_APLLY_AUTO_REVIVE"): "O",
            ("BATTLE_ATTACKPARAM_ABILITY_ANGRY_SKY", "BATTLE_STATUSEFFECTATK_APLLY_PARALYSIS_1T"): "A",
            ("BATTLE_ATTACKPARAM_ABILITY_PROVOCATION", "BATTLE_STATUSEFFECTATK_APLLY_ANGRY"): "Q",
            ("BATTLE_ATTACKPARAM_ABILITY_NOSE_BREAK", "BATTLE_STATUSEFFECTATK_APLLY_ANGRY_II"): "Q",
            ("BATTLE_ATTACKPARAM_ABILITY_SLANDER", "BATTLE_STATUSEFFECTATK_APLLY_ANGRY_II"): "Q",
            ("BATTLE_ATTACKPARAM_ABILITY_COME_ON", "BATTLE_STATUSEFFECTATK_APLLY_ANGRY_II"): "Q",
            ("BATTLE_ATTACKPARAM_ABILITY_LEAVE_IT", "BATTLE_STATUSEFFECTATK_APLLY_ANGRY_1T_100"): "Q",
            ("BATTLE_ATTACKPARAM_ABILITY_KOT", "BATTLE_STATUSEFFECTATK_APLLY_TEMPTATION_1T"): "g",
            ("BATTLE_ATTACKPARAM_ABILITY_GOLD_RUSH", "BATTLE_STATUSEFFECTATK_APLLY_TEMPTATION_1T"): "g",
            ("BATTLE_ATTACKPARAM_ABILITY_SUCKER", "BATTLE_STATUSEFFECTATK_APLLY_TEMPTATION_II"): "g",
            ("BATTLE_ATTACKPARAM_ABILITY_WHISPER", "BATTLE_STATUSEFFECTATK_APLLY_TEMPTATION"): "g",
            ("BATTLE_ATTACKPARAM_ABILITY_COVER_P001", "BATTLE_STATUSEFFECTATK_APLLY_COVER"): "c",
            ("BATTLE_ATTACKPARAM_ABILITY_COVER", "BATTLE_STATUSEFFECTATK_APLLY_COVER"): "c",
            ("BATTLE_ATTACKPARAM_ABILITY_GUARDIAN", "BATTLE_STATUSEFFECTATK_APLLY_GUARDIAN"): "k",
            ("BATTLE_ATTACKPARAM_ABILITY_TIME_BREAK", "BATTLE_STATUSEFFECTATK_APLLY_STOP"): "z",
        }.get((data["SelfId"], data["StatusEffectId"]), "")

    def puddle_propagation(data, definition):
        return (definition is not None
                and data["SelfId"] in {"BATTLE_ATTACKPARAM_ABILITY_SPARK", "BATTLE_ATTACKPARAM_ABILITY_LIGHTNING"}
                and enum(definition["eAbilityClassType"]) == "PUDDLE_PROPAGATION"
                and enum(data["eElementalType"]) == "THUNDER"
                and enum(data["eEffectableRangeType"]) == "POINT"
                and enum(data["eAdoptableRangeType"]) == "LEAST_ONE_UNIT"
                and data["bSpread"] and not data["bSpreadFire"] and not data["bIsLandEffectForceTransitionToEndStatus"])

    def backward_toss(data):
        return (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_THROW_AWAY"
                and enum(data["eTargetCategory"]) == "FOR_ENEMY"
                and enum(data["eEffectableRangeType"]) == "POINT"
                and enum(data["eAttackEvaluationType"]) == "POSITIONING"
                and enum(data["eOptionalMoveType"]) == "NONE"
                and enum(data["eOptionalMoveTypeForDefender"]) == "THROW_AWAY")

    def mixed_hp_line(data, definition):
        return (definition is not None
                and data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_DIV_BEAM"
                and enum(definition["eAbilityClassType"]) == "DAMAGE_ENEMIES_RECOVER_ALLIES"
                and enum(data["eTargetCategory"]) == "FOR_ALL"
                and enum(data["eEffectableRangeType"]) == "STRAIGHT"
                and enum(data["eAttackEvaluationType"]) == "DAMAGE"
                and data["bIsDamageHeal"] and data["fRecoveryPower"] > 0)

    def transfers_all_tp(data, definition):
        return (enum(definition["eAbilityClassType"]) == "EXPEND_ALL_TP"
                and data["bHealTP"] and data["fUseTP"] == -1
                and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                and enum(data["eEffectableRangeType"]) == "POINT")

    def drains_tp(data, definition):
        return (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_WEAKEN_DANCE"
                and enum(definition["eAbilityClassType"]) == "DRAIN_TP"
                and enum(data["eAttackEvaluationType"]) == "DEBUFF"
                and supported_buff(data)[0] == "STAT_BUFF")

    def decimal_hp_attack(data, definition):
        target = enum(data["eTargetCategory"])
        if target != "FOR_ENEMY" or enum(data["eAttackEvaluationType"]) != "DAMAGE":
            return False
        signature = (enum(definition["eAbilityClassType"]), enum(data["eEffectableRangeType"]))
        return (
            (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_HP5_ATK"
             and signature == ("HP5_ATTACK", "EXISTS_UNIT_HP5"))
            or (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_HP7_ATK"
                and signature == ("EXPEND_ALL_TP", "EXISTS_UNIT_RUCKEY_NUM") and data["fUseTP"] == -1)
        )

    def native_condition(data, definition):
        if definition is None:
            return False
        if puddle_propagation(data, definition):
            return True
        if definition["SelfId"] == "BATTLE_ABILITY_LEAVE_IT":
            return ((data["SelfId"], ailment(data), enum(definition["eAbilityClassType"]),
                     definition["FNameParam1"], enum(data["eAdoptableRangeType"])) ==
                    ("BATTLE_ATTACKPARAM_ABILITY_LEAVE_IT", "Q", "INVINCIBLE_ENEMY_PROVOCATE",
                     "BATTLE_STATUSEFFECT_INVINCIBLE_TURN_1", "NO_CONDITIONAL"))
        if ailment(data) == "O":
            return (enum(definition["eAbilityClassType"]) == "AUTO_REVIVE"
                    and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                    and enum(data["eEffectableRangeType"]) == "CIRCLE" and data["bMustHit"])
        if data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_AUTO_ATTACK_BOW":
            return (enum(definition["eAbilityClassType"]) == "AUTO_ATTACK_BY_BOW"
                    and definition["FNameParam1"] == "BATTLE_ABILITY_AUTO_ATTACK_BOW_ATTACK"
                    and data["iMinTargetRange"] == data["iMaxTargetRange"] == 0
                    and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                    and enum(data["eEffectableRangeType"]) == "POINT")
        allowed = {
            "BATTLE_ATTACKPARAM_ABILITY_SELF_SAC": ("ACTIVATED_BY_HP_COST", "FOR_FRIEND", "POINT"),
            "BATTLE_ATTACKPARAM_ABILITY_LOD_SLASH": ("ACTIVATED_BY_HP_COST", "FOR_ENEMY", "POINT"),
            "BATTLE_ATTACKPARAM_ABILITY_QUAKE": ("DEPENDS_ON_GROUND", "FOR_ENEMY", "POINT"),
            "BATTLE_ATTACKPARAM_ABILITY_REFRESH_WATER": ("DEPENDS_ON_GROUND", "FOR_FRIEND", "POINT"),
            "BATTLE_ATTACKPARAM_ABILITY_IVY_BEAM": ("DEPENDS_ON_GROUND", "FOR_ENEMY", "STRAIGHT"),
            "BATTLE_ATTACKPARAM_ABILITY_BURN_FIELD": ("DEPENDS_ON_GROUND", "FOR_ENEMY", "STRAIGHT"),
        }
        return allowed.get(data["SelfId"]) == (
            enum(definition["eAbilityClassType"]), enum(data["eTargetCategory"]), enum(data["eEffectableRangeType"]),
        )

    def advances_turn(data, definition):
        return (definition is not None and enum(definition["eAbilityClassType"]) == "CHANGE_CT"
                and data["SelfId"] in {"BATTLE_ATTACKPARAM_ABILITY_URGENT", "BATTLE_ATTACKPARAM_ABILITY_DOPING"}
                and definition["CorrectParam"] == "BATTLE_CORRECTPARAM_ABILITY_QUICK_LINK"
                and data["bMustHit"] and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                and enum(data["eEffectableRangeType"]) == "POINT")

    def self_extra_series(data):
        return ((data["SelfId"], data["StatusEffectId"]) == (
                    "BATTLE_ATTACKPARAM_ABILITY_DOUBLE_TURN", "BATTLE_STATUSEFFECTATK_APLLY_DOUBLE_TURN",
                ) and data["iMinTargetRange"] == data["iMaxTargetRange"] == 0)

    def grants_extra_series(data, definition):
        extra_series = {
            ("BATTLE_ATTACKPARAM_ABILITY_MULTI_ACTION",
             "BATTLE_STATUSEFFECTATK_APLLY_MULTI_ACTION"),
            ("BATTLE_ATTACKPARAM_ABILITY_DOUBLE_TURN",
             "BATTLE_STATUSEFFECTATK_APLLY_DOUBLE_TURN"),
        }
        return (definition is not None and enum(definition["eAbilityClassType"]) == "ACT_TWICE"
                and ((data["SelfId"], data["StatusEffectId"]) == (
                    "BATTLE_ATTACKPARAM_ABILITY_MULTI_ACTION", "BATTLE_STATUSEFFECTATK_APLLY_MULTI_ACTION",
                ) or self_extra_series(data))
                and data["bMustHit"] and enum(data["eTargetCategory"]) == "FOR_FRIEND"
                and enum(data["eEffectableRangeType"]) == "POINT")

    def wall_of_ice(data):
        return (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_ICE_WALL"
                and enum(data["eAttackType"]) == "GENERATE"
                and enum(data["eEffectableRangeType"]) == "FRONT3_ONLY_NO_UNIT")

    def terrain_effect(data):
        if (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_FIRE_001" and delayed_attack(data)
                and enum(data["eElementalType"]) == "FIRE"
                and enum(data["eEffectableRangeType"]) == "CIRCLE"
                and data["fEffectiveRangeLevel"] == 2):
            return "fire_area"
        element = enum(data["eElementalType"])
        key, shape = data["SelfId"], enum(data["eEffectableRangeType"])
        if wall_of_ice(data):
            return "ice_wall"
        if element == "ICE" and key == "BATTLE_ATTACKPARAM_ABILITY_ICE_SPIKE" and shape == "FROZEN_FLOOR":
            return "ice_tomb"
        if element == "ICE" and key == "BATTLE_ATTACKPARAM_ABILITY_ICE_IMPALE" and shape == "STRAIGHT":
            return "ice_line"
        if element == "ICE" and shape == "POINT" and key in {
            "BATTLE_ATTACKPARAM_ABILITY_ICE_ARROW", "BATTLE_ATTACKPARAM_ABILITY_ICY",
        }:
            return "ice"
        if element == "FIRE" and shape == "POINT" and key in {
            "BATTLE_ATTACKPARAM_ABILITY_LONG_FIRE_ARROW", "BATTLE_ATTACKPARAM_ABILITY_FLAME_CHAIN",
        }:
            return "fire_point"
        if element == "FIRE" and key == "BATTLE_ATTACKPARAM_ABILITY_FIRE_CARNIVAL" and shape == "FRONT5":
            return "fire_front5"
        if element == "FIRE" and key == "BATTLE_ATTACKPARAM_ABILITY_BURN_FIELD" and shape == "STRAIGHT":
            return "fire_line"
        if (element, key, shape, data["fEffectiveRangeLevel"]) == (
            "ICE", "BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL", "CIRCLE", 2,
        ):
            return "ice_area"
        if shape == "CIRCLE" and data["fEffectiveRangeLevel"] == 1:
            if element == "ICE" and key in {
                "BATTLE_ATTACKPARAM_ABILITY_ICE_MAGIC", "BATTLE_ATTACKPARAM_ABILITY_ICE_MAGIC_P018",
            }:
                return "ice_area"
            if element == "FIRE" and key in {
                "BATTLE_ATTACKPARAM_ABILITY_FIRE_MAGIC", "BATTLE_ATTACKPARAM_ABILITY_FIRE_MAGIC_P018",
            }:
                return "fire_area"
        return ""

    def delayed_attack(data):
        charge_sequences = {
            "BATTLE_ATTACKPARAM_ABILITY_HEAVY_SMASH": "LS_ABILITY_HEAVY_SMASH",
            "BATTLE_ATTACKPARAM_ABILITY_PENETRATE_ARROW_II": "LS_ABILITY_SILVER_ARROW_CAST",
            "BATTLE_ATTACKPARAM_ABILITY_ANGRY_SKY": "LS_ABILITY_ANGRY_SKY",
            "BATTLE_ATTACKPARAM_ABILITY_FIRE_001": "LS_ABILITY_FIRE001_START",
        }
        sequence = charge_sequences.get(data["SelfId"])
        return (sequence is not None and not data["bActivateNow"] and data["fActivateSpeed"] > 0
                and enum(data["eBattleSequenceCTStart"]) == sequence)

    def charged_fire(data, definition):
        return (definition["SelfId"] == "BATTLE_ABILITY_FIRE_001" and delayed_attack(data)
                and data["ChargeTimeStatusEffectId"] == "BATTLE_STATUSEFFECT_FIRE_001"
                and data["fUseTP"] == -1 and enum(definition["eAbilityClassType"]) == "EXPEND_ALL_TP"
                and terrain_effect(data) == "fire_area")

    def charged_thunder(data):
        return (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_ANGRY_SKY" and delayed_attack(data)
                and enum(data["eElementalType"]) == "THUNDER"
                and enum(data["eEffectableRangeType"]) == "EXISTS_UNIT"
                and data["ChargeTimeStatusEffectId"] == "BATTLE_STATUSEFFECT_ANGRY_SKY")

    def supported_buff(data):
        if not buff_tables or data["BuffEffectId"] == "None":
            return "", 0
        target = enum(data["eTargetCategory"])
        shape = enum(data["eEffectableRangeType"])
        impact = enum(data["eAttackEvaluationType"])
        if ((data["SelfId"], target, shape, impact, data["BuffEffectId"]) == (
            "BATTLE_ATTACKPARAM_ABILITY_ICE_SPECIAL", "FOR_ENEMY", "CIRCLE", "DAMAGE",
            "BATTLE_BUFFEFFECTATK_DB_UN_BUFF",
        ) and terrain_effect(data) == "ice_area" and not data["bFriendlyFire"]):
            removal = values(buff_tables[0].get(data["BuffEffectId"], {}))
            if (removal.get("bRemoveBuffAll") is True
                    and removal.get("bRemoveDebuffAll") is False and removal.get("bApply") is False
                    and all(removal.get(f"BuffEffect{i}") == "None" for i in range(1, 5))):
                return "DAMAGE", 0
        additional_shapes = {
            ("BATTLE_ATTACKPARAM_ABILITY_SPEECH", "CIRCLE", "STATUS_EFFECT"),
            ("BATTLE_ATTACKPARAM_ABILITY_WIDE_SLASH", "FRONT3", "DAMAGE"),
            ("BATTLE_ATTACKPARAM_ABILITY_HP4_ATK", "EXISTS_UNIT_HP4", "DAMAGE"),
        }
        if ((data["SelfId"], target, shape, impact, data["BuffEffectId"]) == (
            "BATTLE_ATTACKPARAM_ABILITY_HORSE_TACKLE", "FOR_FRIEND", "POINT", "POSITIONING",
            "BATTLE_BUFFEFFECTATK_B_DEFFENCE_MEASURE",
        ) and data["bMustHit"]):
            durations = buff_durations(data["BuffEffectId"])
            return ("POSITIONING", min(durations)) if durations else ("", 0)
        if (target not in {"FOR_FRIEND", "FOR_ENEMY"}
                or (shape not in {"POINT", "EXISTS_UNIT_TP", "EXISTS_UNIT"}
                    and (data["SelfId"], shape, impact) not in additional_shapes)
                or impact not in {"BUFF", "DEBUFF", "OTHER", "DAMAGE", "STATUS_EFFECT"}
                or (target == "FOR_FRIEND" and not data["bMustHit"])):
            return "", 0
        durations = buff_durations(data["BuffEffectId"])
        if not durations:
            return "", 0
        if data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_DEFFENCE_MEASURE":
            return "BULWARK", min(durations)
        return ("DAMAGE" if impact == "DAMAGE" else "STAT_BUFF"), min(durations)

    def buff_durations(buff_id):
        attacks, effects = buff_tables
        buff = values(attacks.get(buff_id, {}))
        if not buff.get("bApply") or buff["bRemoveBuffAll"] or buff["bRemoveDebuffAll"]:
            return set()
        effect_ids = [buff[f"BuffEffect{i}"] for i in range(1, 5) if buff[f"BuffEffect{i}"] != "None"]
        if not effect_ids or any(key not in BUFF_IDS or key not in effects for key in effect_ids):
            return set()
        entries = [values(effects[key]) for key in effect_ids]
        durations = {entry["iDurationTurn"] for entry in entries}
        return durations if all(1 <= turns <= 9 for turns in durations) else set()

    def action(data, definition=None):
        target = enum(data["eTargetCategory"])
        shape = enum(data["eEffectableRangeType"])
        impact = enum(data["eAttackEvaluationType"])
        field_object = field_command(data, definition)
        buff_impact, buff_turns = supported_buff(data)
        delays_turn = data["CorrectParamId"] == "BATTLE_CORRECTPARAM_ABILITY_ACTION_DELAY"
        ball_throw = (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_THROWING_STONE_P027"
                      and (target, shape, impact) == ("FOR_ALL", "POINT", "DAMAGE")
                      and data["bFriendlyFire"])
        if impact in {"BUFF", "OTHER"} and data["bHealTP"] and not data["bHealHP"]:
            # Buff and status IDs are filtered separately when selecting native moves.
            impact = "HEAL"
        if wall_of_ice(data):
            impact = "FIELD_WALL"
        elif field_object:
            impact = "FIELD_OBJECT"
        elif advances_turn(data, definition):
            impact = "TURN_ORDER"
        elif grants_extra_series(data, definition):
            impact = "EXTRA_SERIES"
        elif impact == "OTHER" and ailment(data) == "Y" and native_condition(data, definition):
            impact = "STATUS_EFFECT"
        elif impact in {"BUFF", "OTHER"} and ailment(data) in {"c", "k"}:
            impact = "STATUS_EFFECT"
        elif (impact, target, shape, ailment(data)) == ("BUFF", "FOR_FRIEND", "CIRCLE", "H") and data["bMustHit"]:
            impact = "STATUS_EFFECT"
        elif (impact, target, shape, ailment(data)) == ("BUFF", "FOR_ENEMY", "AROUND", "Q") and native_condition(data, definition):
            impact = "STATUS_EFFECT"
        elif impact == "HEAL" and ailment(data) == "O" and native_condition(data, definition):
            impact = "STATUS_EFFECT"
        elif buff_impact:
            impact = buff_impact
        elif rewind(data, definition):
            impact = "REWIND"
        elif mimic_copy(data, definition):
            impact = "MIMIC"
        elif gale(data, definition):
            impact = "WIND"
        elif rain(data, definition):
            impact = "WEATHER"
        elif swaps_positions(data, definition):
            impact = "SWAP_POSITION"
        elif mixed_hp_line(data, definition):
            impact = "MIXED_HP_LINE"
        elif (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_NET_LAUNCHER"
              and (target, shape, impact) == ("FOR_ENEMY", "POINT", "DEBUFF")
              and delays_turn):
            impact = "DELAY_TURN"
        global_status = (ailment(data) == "z" and (target, shape, impact) == ("FOR_ALL", "EXISTS_UNIT", "STATUS_EFFECT")
                         and enum(data["eAttackableRangeType"]) == "EVERY" and not data["bFriendlyFire"])
        delayed = delayed_attack(data)
        if ((target not in {"FOR_ENEMY", "FOR_FRIEND", "NONE"}
             and impact not in {"SWAP_POSITION", "MIXED_HP_LINE", "REWIND"} and not ball_throw
             and not global_status)
                or (target == "NONE" and impact not in {"POSITIONING", "FIELD_WALL", "FIELD_OBJECT"})
                or (impact not in {"DAMAGE", "HEAL", "POSITIONING", "TURN_ORDER", "EXTRA_SERIES", "BULWARK",
                                   "SWAP_POSITION", "DELAY_TURN", "MIXED_HP_LINE", "STAT_BUFF", "FIELD_WALL",
                                   "FIELD_OBJECT", "REWIND", "WIND", "WEATHER", "MIMIC"}
                    and not (impact == "STATUS_EFFECT" and ailment(data) in {"G", "I", "M", "V", "F", "A", "Y", "L", "H", "N", "O", "Q", "g", "c", "k", "z"}))
                or not (data["bActivateNow"] or delayed)
                or (impact == "HEAL" and not (data["bHealHP"] or data.get("bHealTP") or ailment(data) in {"C", "R"}))):
            return None
        return {
            "parameter": data["SelfId"],
            **({"field_object": field_object} if field_object else {}),
            **({"field_template": MANAGED_FIELD_SKILLS[definition["SelfId"]][-1]}
               if field_object in {"ladder", "trap", "turret"} else {}),
            "delays_turn": delays_turn,
            "target": target, "shape": shape, "impact": impact,
            "self_series": impact == "EXTRA_SERIES" and self_extra_series(data),
            "global_status": global_status,
            "funds_cost": 7500 if (data["SelfId"] == "BATTLE_ATTACKPARAM_ABILITY_GOLD_RUSH"
                                  and enum(data["eDamageType"]) == "GOLD_BASE") else 0,
            "minimum": data["iMinTargetRange"], "maximum": data["iMaxTargetRange"],
            "native_range": enum(data["eAttackableRangeType"]) == "THROW_PARABOLA"
                            and (impact in {"DELAY_TURN", "TURN_ORDER"} or ailment(data) == "M"),
            "rise": data["fMaxReachHeight"], "drop": data["fMinReachHeight"],
            "radius": int(data["fEffectiveRangeLevel"]), "power": data["fPower"],
            "tp": data["fUseTP"], "weapon_range": data["bDependOnWeaponRange"],
            "magic": "MAGIC" in data["eDamageType"], "effect": data["HitEffect"],
            "sound": data["HitSE"], "land_sound": data.get("HitSEToLand", ""),
            "heals_hp": data["bHealHP"] and data["fPower"] > 0,
            "overheal": bool(data.get("bOverHeal")),
            "friendly_fire": data["bFriendlyFire"],
            "optional_move": enum(data["eOptionalMoveType"]),
            "impact_move": backward_toss(data) or (
                target == "FOR_ENEMY" and enum(data["eOptionalMoveTypeForDefender"]) == "NONE"
                and (
                    (data["SelfId"] in {
                        "BATTLE_ATTACKPARAM_ABILITY_RUN_THROUGH", "BATTLE_ATTACKPARAM_ABILITY_STAB_THRU",
                    } and (enum(data["eOptionalMoveType"]), shape) == ("TRY_THROUGH", "STRAIGHT"))
                    or (data["SelfId"] in {
                        "BATTLE_ATTACKPARAM_ABILITY_TACKLE", "BATTLE_ATTACKPARAM_ABILITY_PUSH",
                    } and (enum(data["eOptionalMoveType"]), shape) == ("TACKLE", "POINT")
                        and data["bKnockBack"])
                )
            ),
            "self_landing": (
                enum(data["eOptionalMoveType"]) == "JUMP"
                and enum(data["eOptionalMoveTypeForDefender"]) == "NONE"
                and (
                    (data["SelfId"] in {
                        "BATTLE_ATTACKPARAM_ABILITY_MINI_JUMP", "BATTLE_ATTACKPARAM_ABILITY_HOOK_MOVE",
                        "BATTLE_ATTACKPARAM_ABILITY_SUPER_JUMP", "BATTLE_ATTACKPARAM_ABILITY_VERTICAL_JUMP",
                        "BATTLE_ATTACKPARAM_ABILITY_MOON_JUMP",
                    } and (target, shape, impact) == ("NONE", "POINT", "POSITIONING"))
                    or (data["SelfId"] in {
                        "BATTLE_ATTACKPARAM_ABILITY_HI_JUMP", "BATTLE_ATTACKPARAM_ABILITY_HAWK_SCREW",
                    } and (target, shape, impact) == ("FOR_ENEMY", "CIRCLE", "DAMAGE"))
                )
            ),
            "terrain": terrain_effect(data),
            "status": ailment(data),
            "buff_turns": buff_turns,
            "buff_sync": bool(rewind(data, definition) or buff_impact and buff_impact != "BULWARK"),
            **({"rewind": kind} if (kind := rewind(data, definition)) else {}),
            **({"mimic_copy": True} if mimic_copy(data, definition) else {}),
            **({"wind": True} if gale(data, definition) else {}),
            **({"rain": True} if rain(data, definition) else {}),
            **({"catapult": True} if catapult(data, definition) else {}),
            **({"cyclone": True} if cyclone(data, definition) else {}),
            "delayed": delayed,
            **({"charge_idle_animation": data["iChargeTimeIdleAnim"]} if delayed else {}),
        }

    def active_command(data, definition, command):
        all_tp = (transfers_all_tp(data, definition)
                  or decimal_hp_attack(data, definition) and data["fUseTP"] == -1)
        cost = 1 if all_tp or charged_fire(data, definition) else max(0, command["tp"])
        return dict(command, tp=cost, all_tp=all_tp, continues=bool(definition["bIsNotEndAction"]))

    copy_catalog = {}
    copy_eligible = set()
    for key, row in abilities.items():
        definition = values(row)
        if (enum(definition["eAbilityCategory"]) != "COMMAND"
                or not (definition.get("bEnableCopy") or definition.get("bEnableCopyAtEnemySide"))):
            continue
        if enum(definition["eAbilityClassType"]) == "COMMAND_STEAL":
            continue  # Robbery is excluded from the PvP coverage plan.
        copy_eligible.add(key)
    rules["copy_eligible"] = sorted(copy_eligible)
    rules["copy_catalog"] = copy_catalog

    for unit in rules["units"].values():
        param = values(params[unit["param"]])
        hero = unit["kind"] == "hero"
        level = unit["level"]
        growth_id = param.get("UnitGrowthTable3") if hero else param.get("UnitGrowthTable")
        stats = values(growth.get(f"{growth_id}_{level:02}", {})) or param
        weapon = values(weapons[param["EquippedWeapon"]]) if param["EquippedWeapon"] in weapons else {}
        for _ in range(2 if hero else unit["weapon_rank"] - 1):
            next_rank = weapon.get("RankUpWeapon")
            if next_rank in weapons:
                weapon = values(weapons[next_rank])
        basic_data = values(attacks.get(weapon.get("AttackParam"), {}))
        moves = {}
        blocked = {}
        native_moves = {}
        actions_per_turn = 1
        basic = action(basic_data) if basic_data else None
        if basic:
            basic["command_id"] = weapon["SelfId"]
            basic["native_range"] = enum(basic_data["eAttackableRangeType"]) == "THROW_PARABOLA"
        if basic:
            moves["basic"] = basic
        if reasons := restrictions(basic_data, None):
            blocked["basic"] = reasons
        elif basic:
            native_moves["basic"] = basic
        learned = set(unit.get("weapon_abilities", ()))
        if unit.get("weapon_skill"):
            learned.add(unit["weapon_skill"])
        entry = param.get("UnitClass")
        visited = set()
        while entry in jobs and entry not in visited:
            visited.add(entry)
            job = values(jobs[entry])
            for i in range(1, 11):
                if job.get(f"iLearnableLevel{i}", 0) <= level:
                    learned.add(job.get(f"LearnableAbility{i}"))
            entry = job.get("JobTypeAfter1")
        item_costs = {}
        item_moves = {}
        discounts = {}
        buff_swaps, buff_extensions = {}, {}
        advanced_magic = values(abilities.get("BATTLE_ABILITY_ADVANCED_MAGIC", {}))
        magic_extension = (advanced_magic["iParam1"]
                           if "BATTLE_ABILITY_ADVANCED_MAGIC" in learned
                           and enum(advanced_magic.get("eAbilityClassType", "")) == "RANGE_EXTEND" else 0)
        max_hp = stats["fMaxHitPoint"]
        move_force, jump_up, jump_down = (stats[field] for field in ("fMoveForce", "fJumpForceUp", "fJumpForceDown"))
        for key in unit.get("weapon_abilities", ()):
            node = values(abilities.get(key, {}))
            node_class = enum(node.get("eAbilityClassType", ""))
            if node_class == "REDUCE_CONSUME_TP":
                skill = node["FNameParam1"]
                discounts[skill] = discounts.get(skill, 0) + node["iParam1"]
            elif node_class == "SWAP_BUFF_EFFECT":
                buff_swaps.setdefault(node["FNameParam1"], set()).add(node["FNameParam2"])
            elif node_class == "ENHANCE_EFFECT_TURN":
                skill = node["FNameParam1"]
                buff_extensions[skill] = buff_extensions.get(skill, 0) + node["iParam1"]
            correction = values(corrections.get(node.get("CorrectParam"), {}))
            if enum(correction.get("eCorrectParamType", "")) == "PERMANENT":
                max_hp += correction["fMaxHitPoint"]
                move_force += correction["fMoveForce"]
                jump_up += correction["fJumpForceUp"]
                jump_down += correction["fJumpForceDown"]
        for key in sorted(k for k in learned if k in abilities):
            definition = values(abilities[key])
            if (enum(definition["eAbilityCategory"]) != "COMMAND"
                    and not (key == unit.get("weapon_skill") == "BATTLE_ABILITY_AUTO_REVIVE")):
                if enum(definition["eAbilityClassType"]) == "CHANGE_UNIT_ACTION_COUNT":
                    actions_per_turn += definition["iParam2"]
                continue
            data = values(attacks.get(definition["AttackParam"], {}))
            command = action(data, definition) if data else None
            reasons = restrictions(data, definition)
            if "item_cost" in reasons:
                item, count = data["ConsumeItemId"], data["iConsumeItem"]
                if item not in item_rows or type(count) != int or not 1 <= count <= 99:
                    raise ValueError(f"Invalid original item cost: {key}: {item} × {count}")
                item_costs[key] = {"item": item, "count": count}
            if command and command["buff_turns"]:
                variants = {data["BuffEffectId"]} | buff_swaps.get(key, set())
                extension = buff_extensions.get(key, 0)
                variant_durations = [buff_durations(variant) for variant in variants]
                if (not all(variant_durations) or
                        any(not 1 <= turns + extension <= 9 for group in variant_durations for turns in group)):
                    reasons.append("unsupported_buff_upgrade")
            if teleport(data, definition) or catapult(data, definition):
                if command:
                    command["secondary"] = "move"
            elif (enum(definition["eOptionalEffect"]) != "NONE"
                  and not (command and command.get("field_template") == "BATTLE_TRAP_SPRING"
                           and enum(definition["eOptionalEffect"]) == "CHANGE_DIRECTION")):
                reasons.append("special_target")
            elif (command and "item_cost" not in reasons
                  and (command["target"] != "FOR_ALL" or command["global_status"])
                  and not (native_condition(data, definition) or command.get("cyclone"))):
                moves[key] = command
            if reasons:
                blocked[key] = reasons
            if command and reasons in ([], ["item_cost"]):
                base_move = active_command(data, definition, command)
                move = dict(base_move)
                if not (move["all_tp"] or charged_fire(data, definition)):
                    move["tp"] = max(0, move["tp"] - discounts.get(key, 0))
                if key in {"BATTLE_ABILITY_FIRE_MAGIC_P018", "BATTLE_ABILITY_ICE_MAGIC_P018"} and not data["bDisableRangeExtend"]:
                    move["maximum"] += magic_extension
                if not reasons and key in copy_eligible:
                    move["mimic_eligible"] = True
                    copy_catalog.setdefault(key, base_move)
                if reasons:
                    item_moves[key] = dict(move, item_cost=item_costs[key])
                else:
                    native_moves[key] = move
        unit["combat"] = {
            "hp": max(1, round(max_hp)), "move": max(1, round(move_force / 100)),
            "jump_up": jump_up, "jump_down": jump_down,
            "speed": stats["fUnitSpeed"], "max_tp": stats["fMaxTacticalPoint"],
            "gain_tp": stats["fGainTacticalPoint"], "strength": stats["fStrength"],
            "magic": stats["fIntelligence"], "defense": stats["fDefence"], "resist": stats["fMagicDefence"],
            "moves": {key: move for key, move in moves.items()
                      if move["shape"] in {"POINT", "CIRCLE"}
                      and not (move["delayed"] or move["delays_turn"] or move["overheal"] or move["status"])
                      and (move["impact"] == "DAMAGE" or move["heals_hp"])},
            "native_moves": native_moves, "native_blocked": blocked, "actions_per_turn": actions_per_turn,
        }
        stat_fields = {
            "hp": "fMaxHitPoint", "jump_up": "fJumpForceUp", "jump_down": "fJumpForceDown",
            "speed": "fUnitSpeed", "max_tp": "fMaxTacticalPoint", "gain_tp": "fGainTacticalPoint",
            "strength": "fStrength", "magic": "fIntelligence", "defense": "fDefence", "resist": "fMagicDefence",
        }
        adjustments = {"hp": max_hp - stats["fMaxHitPoint"],
                       "jump_up": jump_up - stats["fJumpForceUp"],
                       "jump_down": jump_down - stats["fJumpForceDown"]}
        for rank, profile in unit.get("progression", {}).items():
            column = {"base": "UnitGrowthTable", "middle": "UnitGrowthTable2", "high": "UnitGrowthTable3"}[rank]
            profile["levels"] = []
            for target in range(1, 51):
                row = values(growth[f"{param[column]}_{target:02}"])
                snapshot = {key: row[field] + adjustments.get(key, 0) for key, field in stat_fields.items()}
                snapshot["hp"] = max(1, round(snapshot["hp"]))
                snapshot["move"] = max(1, round((row["fMoveForce"] + move_force - stats["fMoveForce"]) / 100))
                profile["levels"].append(snapshot)
        if "BATTLE_ABILITY_RUN_AWAY" in learned:
            passive = values(attacks["BATTLE_ATTACKPARAM_ABILITY_RUN_AWAY"])
            correction = values(corrections[passive["CorrectParamId"]])
            unit["combat"]["nearby_enemy_move"] = {
                "bonus": round(correction["fMoveForce"] / 100),
                "range": passive["iMaxTargetRange"],
                "rise": passive["fMaxReachHeight"],
                "drop": passive["fMinReachHeight"],
            }
        if "BATTLE_ABILITY_DOUBLE_ITEM" in learned:
            double_definition = values(abilities["BATTLE_ABILITY_DOUBLE_ITEM"])
            double_tp = values(attacks[double_definition["AttackParam"]])["fUseTP"]
            for item in ("ITEM_BATTLE_HEAL_HP_REGULAR", "ITEM_BATTLE_BUFF_STR", "ITEM_BATTLE_BUFF_SPEED"):
                row = values(item_rows[item])
                data = values(attacks[row["AttackParam"]])
                move = action(data)
                if not move or restrictions(data, None) or move["shape"] != "POINT":
                    continue
                item_moves[item] = dict(move, stock_item=True, double_tp=int(double_tp),
                                        item_cost={"item": item, "count": 1})
        if item_costs:
            unit["combat"]["item_costs"] = item_costs
        if item_moves:
            unit["combat"]["item_moves"] = item_moves
