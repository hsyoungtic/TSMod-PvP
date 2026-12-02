"""Validate untrusted roster proposals without the GUI or game process."""


MAX_NATIVE_REPORT_LENGTH = 6144
MAX_TEAM_UNITS = 9
MAX_BATTLE_FUNDS = 100_000
DIRECTIONS = {"north", "east", "south", "west"}


def team_limit(rules, arena, side):
    return min(rules["max_units"], len(rules["maps"][arena][side]))


def validate_team(rules, arena, side, team):
    limit = team_limit(rules, arena, side)
    if not isinstance(team, list) or not 1 <= len(team) <= limit:
        raise ValueError(f'玩家 {side + 1} 需要 1–{limit} 名单位。')
    allowed = set(rules["maps"][arena][side])
    occupied = set()
    spent = 0
    for slot in team:
        if not isinstance(slot, dict) or set(slot) != {"unit", "cell", "facing"}:
            raise ValueError("单位数据格式无效。")
        unit, cell = slot["unit"], slot["cell"]
        if not isinstance(unit, str) or unit not in rules["units"]:
            raise ValueError("兵种不在当前规则目录中。")
        if not isinstance(cell, str) or cell not in allowed or cell in occupied:
            raise ValueError("部署格无效或重叠。")
        if not isinstance(slot["facing"], str) or slot["facing"] not in DIRECTIONS:
            raise ValueError("单位朝向无效。")
        occupied.add(cell)
        spent += rules["units"][unit]["price"]
    if spent > rules["budget"]:
        raise ValueError("阵容超过金币预算。")
    return occupied, rules["budget"] - spent


def validate_match(rules, match):
    if not isinstance(match, dict) or set(match) - {"battle_funds"} != {"version", "map", "teams"}:
        raise ValueError("对战配置格式无效。")
    if "battle_funds" in match:
        funds = match["battle_funds"]
        if (not isinstance(funds, list) or len(funds) != 2
                or any(type(amount) is not int or not 0 <= amount <= MAX_BATTLE_FUNDS for amount in funds)):
            raise ValueError(f"战斗余额需填写双方各一个 0–{MAX_BATTLE_FUNDS} 的整数。")
    arena, teams = match["map"], match["teams"]
    if type(match["version"]) is not int or match["version"] != rules["version"]:
        raise ValueError("对战规则版本不兼容。")
    if not isinstance(arena, str) or arena not in rules["maps"]:
        raise ValueError("地图不在当前规则目录中。")
    if not isinstance(teams, list) or len(teams) != 2:
        raise ValueError("比赛需要两支队伍。")
    first, _ = validate_team(rules, arena, 0, teams[0])
    second, _ = validate_team(rules, arena, 1, teams[1])
    heroes = [rules["units"][slot["unit"]]["master"] for team in teams for slot in team
              if rules["units"][slot["unit"]]["kind"] == "hero"]
    if len(heroes) != len(set(heroes)):
        raise ValueError("同一英雄全场只能出战一次。")
    if first & second:
        raise ValueError("双方出战格不能重叠。")


def game_profile(rules, match):
    validate_match(rules, match)
    teams = match["teams"]
    fields = [",".join(slot[field] for slot in team)
              for field in ("unit", "cell", "facing") for team in teams]
    return " ".join([match["map"], *fields]) + "\n"
