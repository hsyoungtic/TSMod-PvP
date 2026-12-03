"""Finite-state conformance for ordinary native skills on either PvP seat."""
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, replace
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys

MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
from buff_schema import BUFF_IDS
from steam_game import read_order, state_line
from sync_match import Match


@dataclass(frozen=True)
class Skill:
    unit: str
    key: str
    cost: int
    hp: int = -15
    tp: int = 0
    knockback: int = 0


@dataclass(frozen=True)
class State:
    phase: str = "open"
    outcome: str = ""


EVENTS = {
    "begin": ("actor", "native_begin", "target"),
    "poor": ("actor", "native_begin", "poor"),
    "off_board": ("actor", "native_begin", "off_board"),
    "wrong_actor": ("opponent", "native_begin", "target"),
    "stale_begin": ("actor", "native_begin", "stale"),
    "confirm": ("host", "native_result", "hit"),
    "no_effect": ("host", "native_result", "miss"),
    "malformed": ("host", "native_result", "partial"),
    "wrong_result": ("guest", "native_result", "hit"),
    "stale_result": ("host", "native_result", "stale"),
    "reject": ("host", "native_reject", "none"),
    "wrong_reject": ("guest", "native_reject", "none"),
    "abort": ("host", "native_abort", "none"),
    "wrong_abort": ("guest", "native_abort", "none"),
    "wait": ("actor", "wait", "none"),
    "handoff": ("host", "engine_next", "handoff"),
    "wrong_handoff": ("guest", "engine_next", "handoff"),
}
INVENTORY_EVENTS = {
    "empty_stock": ("actor", "native_begin", "empty_stock"),
    "missing_item": ("host", "native_result", "missing_item"),
    "wrong_item": ("host", "native_result", "wrong_item"),
    "wrong_item_count": ("host", "native_result", "wrong_item_count"),
}
WALL_EVENTS = {
    "missing_objects": ("host", "native_result", "missing_objects"),
    "wrong_wall_source": ("host", "native_result", "wrong_wall_source"),
    "wrong_wall_cell": ("host", "native_result", "wrong_wall_cell"),
    "wrong_wall_cost": ("host", "native_result", "wrong_wall_cost"),
    "occupied_wall": ("actor", "native_begin", "occupied_wall"),
    "diagonal_wall": ("actor", "native_begin", "diagonal_wall"),
    "no_field_bridge": ("actor", "native_begin", "no_field_bridge"),
    "no_terrain_bridge": ("actor", "native_begin", "no_terrain_bridge"),
    "missing_handoff_objects": ("host", "engine_next", "missing_objects"),
}
COMMANDS = EVENTS | INVENTORY_EVENTS | WALL_EVENTS | {"missing_status": ("host", "native_result", "missing_status")}


def transition(state, event):
    if state.phase == "open" and event == "begin":
        return replace(state, phase="pending")
    if state.phase == "pending":
        if event == "reject":
            return State()
        if event == "abort":
            return State("aborted")
        if event in {"confirm", "no_effect"}:
            return State("spent", "hit" if event == "confirm" else "miss")
    if state.phase in {"open", "spent"} and event == "wait":
        return replace(state, phase="handoff")
    if state.phase == "handoff" and event == "handoff":
        return replace(state, phase="next")
    return None


def catalog(rules):
    yield from (Skill(unit, "basic", 0) for unit in rules["units"])
    damage = {
        "sword": {"CHARGE_STRIKE": 2},
        "rogue": {"KNIFE_THROW": 2},
        "rider": {"FALCONRY": 2},
        "p001": {"AROUND_BREAK": 2, "ASSAULT": 2},
        "p002": {"DRAGON_FLASH": 3, "STABBER": 4},
        "p007": {"HAWK_SHOT": 2, "JUDGEMENT_RAY": 4},
        "p009": {"PIERCING_ARROW": 2, "SAMIDARE_ARROW": 3},
        "p011": {"NONATTRIBUTE_MAGIC": 1},
        "p015": {"ALWAYS_HIT": 1},
        "p017": {"CLEAVE": 2},
        "p021": {"THROW_LANCE": 2},
        "p022": {"SEARCH_ARROW": 2, "SILVER_ARROW": 2},
        "p025": {"FULL_SWING": 2},
        "p026": {"SHORYUKEN": 4},
        "p028": {"HEIGHT5_ATK": 4, "HP3_ATK": 2},
        "p030": {"EARTH_CRACK": 5},
    }
    for unit, skills in damage.items():
        for key, cost in skills.items():
            yield Skill(unit, "BATTLE_ABILITY_" + key, cost)
    for unit, key, cost in (
        ("mage", "HEAL_MAGIC", 1), ("p005", "AREA_HEAL_MAGIC", 2),
        ("p005", "GREAT_HEAL_MAGIC", 3), ("p005", "HEAL_MAGIC_2", 1),
        ("p013", "CURAGA", 2), ("p017", "GUTS", 2), ("p018", "AREA_HEAL_MAGIC_P018", 2),
    ):
        yield Skill(unit, "BATTLE_ABILITY_" + key, cost, hp=15)
    for unit, key, cost, cells in (
        ("spear", "SHIELD_SLAM", 2, 3), ("p002", "THRUST_AWAY", 2, 3),
        ("p009", "KB_ARROW_2", 2, 2), ("p016", "GRAND_CROSS", 4, 3),
    ):
        yield Skill(unit, "BATTLE_ABILITY_" + key, cost, knockback=cells)
    yield Skill("p011", "BATTLE_ABILITY_DOMINATE", 4, tp=-1)
    yield Skill("p011", "BATTLE_ABILITY_SUPPRESS", 2, tp=-1)
    yield Skill("p011", "BATTLE_ABILITY_FINISH_IT", 3, hp=0, tp=2)
    yield Skill("p010", "BATTLE_ABILITY_ICE_WALL", 2, hp=0)


class Scenario:
    def __init__(self, rules, skill, seat, move, admission_only=False):
        self.skill, self.seat = skill, seat
        self.admission_only = admission_only
        self.item_cost = move.get("item_cost")
        self.medina_poison = self.item_cost is not None and move.get("status") == "M"
        self.priority = self.item_cost is not None and move["impact"] == "TURN_ORDER"
        self.actor, ally = f"{seat}-1", f"{seat}-2"
        self.opponent = f"{3 - seat}-1"
        terrain = move.get("terrain", "")
        self.ice_wall = terrain == "ice_wall"
        if not admission_only and not self.ice_wall:
            friendly = skill.hp > 0 or skill.tp > 0 or self.priority
            assert move["target"] == ("FOR_FRIEND" if friendly else "FOR_ENEMY")
        friendly = move["target"] == "FOR_FRIEND"
        distance = max(1, move["minimum"])
        self.target = ally if friendly else self.opponent
        if (move["maximum"] == 0 and friendly) or move.get("rewind") == "all":
            self.target, distance = self.actor, 0
        self.cell = f"9:{11 + distance}"
        if self.ice_wall:
            if seat == 1:
                self.wall_cells = [f"{x}:{11 + distance}" for x in (8, 9, 10)]
            else:
                self.cell = f"{9 + distance}:11"
                self.wall_cells = [f"{9 + distance}:{y}" for y in (10, 11, 12)]
            self.walls = ";".join(
                f"W{i}:wall:UNIT_MASTER_OBJ_ICE_ROCK:{self.actor}:{cell}:0:50:0"
                for i, cell in enumerate(self.wall_cells, 1))
        self.landing = f"9:{11 + distance + skill.knockback}"
        self.selection = f"{skill.key}@{self.cell}"
        if move.get("secondary") == "move":
            self.selection += "@10:11"
        setup = json.loads(Path(__file__).with_name("teleport-match.json").read_bytes())
        setup["teams"][seat - 1][0]["unit"] = skill.unit
        setup["teams"][2 - seat][0]["unit"] = "sword"
        if funds_cost := move.get("funds_cost"):
            setup["battle_funds"] = [funds_cost, funds_cost]
        buffs = move.get("buff_sync", False)
        statuses = bool(move.get("status") or move.get("catapult") or move.get("rewind") or move.get("mimic_copy"))
        rain = bool(move.get("rain"))
        room = Match(rules, setup, 60, clock=lambda: 0, original=True, native=True, host_actions=True,
                     optional_targets=admission_only,
                     terrain_bridge=rain or terrain in {"ice_tomb", "ice_line", "fire_line", "ice_wall"}
                     or bool(terrain and move.get("delayed")),
                     ice_test=bool(rain or terrain or buffs or move.get("delayed") or move["impact"] == "BULWARK"),
                     buff_read=buffs, status_bridge=statuses, overheal_bridge=move.get("overheal", False),
                     inventory_bridge=self.item_cost is not None, field_objects=self.ice_wall,
                     wind_sync=bool(move.get("wind")), rain_sync=rain)
        for player in (1, 2):
            self.command(room, player, "ready")
        ready_receipt = self.actor
        if statuses or buffs:
            ready_receipt += "@" + ";".join(
                f"{key}:{u['hp']}:{u['tp']}:{u['cell']}:{u['facing']}" for key, u in room.units.items())
        if room.wind_sync:
            ready_receipt += "@WN:0"
        if room.rain_sync:
            ready_receipt += "@WX:0"
        if statuses:
            ready_receipt += "@S:X;" + ";".join(f"{key}:-" for key in room.units)
        if buffs:
            empty = "0" * len(BUFF_IDS)
            ready_receipt += "@V:" + ";".join(f"{key}:{empty}" for key in room.units)
        if self.ice_wall:
            ready_receipt += "@OBJ:-"
        self.command(room, 1, "engine_next", ready_receipt)
        # The separate turn model covers multiple action slots. Start on the last slot.
        room.actions_left = 1
        idle = self.opponent if friendly else ally
        room.units[self.actor].update(cell="9:11", tp=max(1, skill.cost))
        if not (move.get("self_landing") or move["target"] == "NONE"):
            room.units[self.target].update(cell=self.cell, hp=room.units[self.target]["max_hp"] - 50)
            if self.target != self.actor:
                room.units[self.target]["tp"] = 2
        room.units[idle]["cell"] = "8:11"
        if move.get("self_landing") or move["target"] == "NONE":
            room.units[self.target]["cell"] = "7:10" if self.ice_wall else "10:12"
        if terrain == "ice_tomb":
            room.frozen.add(self.cell)
        room.units[f"{3 - seat}-2"]["cell"] = "8:10" if self.ice_wall else "11:11"
        assert self.landing in room.board
        self.room = room

    @staticmethod
    def command(room, seat, action, target=None, stale=False):
        room.command(seat, dict(action=action, target=target, revision=room.revision - int(stale)))

    def expected_units(self, outcome):
        units = deepcopy(self.room.units)
        if outcome:
            units[self.actor]["tp"] -= self.skill.cost
        if outcome == "hit" and not self.ice_wall:
            target = units[self.target]
            target["hp"] += self.skill.hp
            target["tp"] = min(int(self.room.stats[self.target]["max_tp"]), target["tp"] + self.skill.tp)
            target["cell"] = self.landing
        return units

    def poison_receipt(self, room, outcome):
        record = "P5M0" + self.actor.replace("-", "")
        return "@S:X;" + ";".join(
            f"{key}:{record if key == self.target and outcome == 'hit' else '-'}"
            for key in room.units
        )

    def deliver(self, room, event):
        owner, action, payload = COMMANDS[event]
        seat = {"actor": self.seat, "opponent": 3 - self.seat, "host": 1, "guest": 2}[owner]
        target, stale = None, payload == "stale"
        if action == "native_begin":
            target = f"{self.skill.key}@999:999" if payload == "off_board" else self.selection
            if payload == "poor":
                # Zero-cost attacks must still be tested with an invalid request.
                if self.skill.cost:
                    room.units[self.actor]["tp"] = self.skill.cost - 1
                else:
                    target = "unknown@9:12"
            if payload == "occupied_wall":
                target = f"{self.skill.key}@{room.units[self.target]['cell']}"
            if payload == "diagonal_wall":
                target = f"{self.skill.key}@10:12"
            if payload == "no_field_bridge":
                room.field_objects = None
            if payload == "no_terrain_bridge":
                room.terrain_bridge = False
            if payload == "empty_stock":
                room.inventory[self.seat][self.item_cost["item"]] = 0
        elif action == "native_result":
            updates = self.expected_units("miss" if payload == "miss" else "hit")
            if payload == "wrong_wall_cost":
                updates[self.actor]["tp"] = room.units[self.actor]["tp"]
            rows = []
            for key, unit in room.units.items():
                after = updates[key]
                rows.append(f"{key}:{unit['hp']}:{after['hp']}:{unit['tp']}:{after['tp']}:"
                            f"{after['cell']}:{after['facing']}")
            target = "east@" + ";".join(rows[:-1] if payload == "partial" else rows)
            if room.wind_sync:
                target += "@WN:2" if self.selection.startswith("BATTLE_ABILITY_PRAY_GALE@") else "@WN:0"
            if room.rain_sync:
                target += "@WX:3" if self.selection.startswith("BATTLE_ABILITY_PRAY_RAINY@") else "@WX:0"
            if self.ice_wall:
                target += "@" + ("dry" if payload == "miss" else ";".join(self.wall_cells))
                if payload != "missing_objects":
                    objects = self.walls
                    if payload == "miss":
                        objects = "-"
                    if payload == "wrong_wall_source":
                        objects = objects.replace(":" + self.actor + ":", ":" + self.opponent + ":")
                    if payload == "wrong_wall_cell":
                        objects = objects.replace(self.wall_cells[0], "6:10")
                    target += "@OBJ:" + objects
            if self.medina_poison and payload != "missing_status":
                target += self.poison_receipt(room, "miss" if payload == "miss" else "hit")
            if self.item_cost and payload != "missing_item":
                item, count = self.item_cost["item"], self.item_cost["count"]
                reported_item = "ITEM_WRONG" if payload == "wrong_item" else item
                remaining = int(payload == "wrong_item_count")
                target += f"@I:{reported_item}:{count}:{remaining}"
        elif action == "engine_next":
            next_actor = self.target if self.priority and room.acted else self.opponent
            stats = room.stats[next_actor]
            native_tp = int(min(stats["max_tp"], room.units[next_actor]["tp"] + stats["gain_tp"]))
            rows = [f"{key}:{u['hp']}:{native_tp if key == next_actor else u['tp']}:{u['cell']}:{u['facing']}"
                    for key, u in room.units.items()]
            target = next_actor + "@" + ";".join(rows)
            if room.wind_sync:
                target += "@WN:0"
            if room.rain_sync:
                target += "@WX:0"
            if self.medina_poison:
                target += self.poison_receipt(room, "hit" if "P" in room.statuses.get(self.target, {}) else "miss")
            if self.ice_wall and payload != "missing_objects":
                target += "@OBJ:-"
        wire = f"0123456789ab 1 {room.revision - int(stale)} {action} {target or 'none'}\n"
        order = read_order(StringIO(wire))
        assert order is not None, wire
        before = deepcopy(vars(room))
        try:
            room.command(seat, dict(action=order[4], target=target, revision=int(order[3])))
        except ValueError:
            assert vars(room) == before, event
            return False
        assert room.revision > before["revision"], event
        return True

    def check(self, room, state):
        pending = state.phase == "pending"
        settled = self.expected_units(state.outcome)
        units = deepcopy(settled)
        if state.phase == "next":
            next_actor = self.target if self.priority and state.outcome else self.opponent
            stats = self.room.stats[next_actor]
            units[next_actor]["tp"] = int(min(stats["max_tp"], units[next_actor]["tp"] + stats["gain_tp"]))
            assert room.active == next_actor and room.actions_left == 1
        else:
            assert room.active == self.actor
            assert room.actions_left == (0 if state.outcome else self.room.actions_left)
        assert room.winner == (3 if state.phase == "aborted" else None)
        assert room.units == units
        assert bool(room.native_pending) == pending
        assert (room.schedule is not None) == (state.phase == "handoff")
        if self.item_cost:
            inventory = deepcopy(self.room.inventory)
            if state.outcome:
                inventory[self.seat][self.item_cost["item"]] -= self.item_cost["count"]
            assert room.inventory == inventory
            items = ";".join(f"{owner}:{item}:{count}" for owner, stock in sorted(inventory.items())
                             for item, count in sorted(stock.items()))
        if self.medina_poison:
            expected = (5, self.actor, "0", "M") if state.outcome == "hit" else None
            assert room.statuses.get(self.target, {}).get("P") == expected
        for viewer in (1, 2):
            fields = state_line("0123456789ab", room.view(viewer), 0, 0).strip().split("|")
            if self.item_cost:
                assert fields[11] == items
            if self.medina_poison:
                effect = f"{self.target}:P:5:{self.actor}:0:M" if state.outcome == "hit" else "-"
                assert fields[10] == effect
            if pending or state.phase in {"handoff", "aborted"}:
                assert fields[2] == "-"
            assert fields[5] == (self.actor if state.phase == "next" else "-")
            assert fields[8] == (self.selection if pending and self.seat == 2 else "-")
            projected = {row[0]: row[1:] for row in (entry.split(",") for entry in fields[3].split(";"))}
            assert projected == {
                key: [u["cell"], str(u["hp"]), str(u["max_hp"]), str(u["tp"]),
                      str(int(u["skill"])), u["facing"]] for key, u in units.items()
            }
            if self.ice_wall:
                placed = bool(state.outcome) and state.phase != "next"
                assert fields[12] == (self.walls if placed else "-")
                assert room.field_walls() == (set(self.wall_cells) if placed else set())
                assert room.frozen == (set(self.wall_cells) if state.outcome else set())
            if viewer == 2 and state.outcome and room.replays and room.revision - room.replays[-1]["revision"] <= 2:
                visual = room.replays[-1]
                assert f",{self.actor},{visual['skill']},{visual['cell']}," in fields[9]
                if not visual["targets"]:
                    assert fields[9].endswith(",-")
                else:
                    for target, (cell, _, _) in visual["targets"].items():
                        assert cell == settled[target]["cell"]
                        assert f"{target}:{cell}:" in fields[9]
            else:
                assert fields[9] == "-"

    def verify(self):
        start = State()
        queue, seen = deque([(start, self.room, ())]), {start}
        checks = 0
        events = list(EVENTS)
        if self.item_cost:
            events.extend(INVENTORY_EVENTS)
        if self.medina_poison:
            events.append("missing_status")
        if self.priority:
            events.remove("no_effect")
        if self.ice_wall:
            events.extend(WALL_EVENTS)
        if self.admission_only:
            # Effect-specific suites cover valid settlement. Prove the gate and negative paths here.
            events = [event for event in events
                      if event not in {"confirm", "no_effect", "wait", "handoff", "wrong_handoff"}]
        while queue:
            state, before, trace = queue.popleft()
            if state.phase in {"next", "aborted"}:
                continue
            for event in events:
                path = trace + (event,)
                room, expected = deepcopy(before), transition(state, event)
                if self.ice_wall and event == "no_effect":
                    expected = None
                try:
                    assert self.deliver(room, event) == (expected is not None)
                    if expected is not None:
                        self.check(room, expected)
                except AssertionError as error:
                    raise AssertionError((self.skill, self.seat, path)) from error
                # Rejection returns to the same abstract state with a new revision.
                if expected is not None and expected not in seen:
                    queue.append((expected, room, path))
                    seen.add(expected)
                checks += 1
        return len(seen), checks


def verify_lua(folder, cases):
    wrapped = next(folder.glob("Scenario_*_append.lua"))
    generated = wrapped.read_text(encoding="utf-8")
    config = next(line for line in generated.splitlines()
                  if line.startswith("local prices, fighters, maps = "))
    entries = "\n".join("{" + ",".join(json.dumps(value) for value in case) + "}," for case in cases)
    harness = Path(__file__).with_name("skill_contract.lua").read_text(encoding="utf-8")
    setup, checks = harness.split("-- Production Lua is loaded here.\n")
    production = (MOD / "src/steam_match.lua").read_text(encoding="utf-8")
    assert production in generated
    subprocess.run([MOD.parents[1] / "tools/lua51/lua51.exe", "-"],
                   input=(config + "\nlocal cases = {\n" + entries + "\n}\n"
                          + setup + production + "\n" + checks).encode("utf-8"), check=True)


def main(folder):
    rules = json.loads((folder / "deployment.json").read_bytes())
    cases, states, checks = [], 0, 0
    for skill in catalog(rules):
        combat = rules["units"][skill.unit]["combat"]
        move = combat["native_moves"][skill.key]
        assert move["tp"] == skill.cost, skill
        for seat in (1, 2):
            scenario = Scenario(rules, skill, seat, move)
            visited, attempts = scenario.verify()
            states += visited
            checks += attempts
        expected_command = move["command_id"] if skill.key == "basic" else skill.key
        cases.append((skill.unit, skill.key, expected_command, move["parameter"], scenario.cell))
    item_cases = []
    for key, hp in (("AUTO_POSION", 0), ("DOPING", 0), ("HEAL_MIST", 15)):
        command = "BATTLE_ABILITY_" + key
        move = rules["units"]["p019"]["combat"]["item_moves"][command]
        skill = Skill("p019", command, int(move["tp"]), hp=hp)
        scenarios = [Scenario(rules, skill, seat, move) for seat in (1, 2)]
        total = sum(scenario.verify()[1] for scenario in scenarios)
        item, count = move["item_cost"]["item"], move["item_cost"]["count"]
        item_cases.append(("p019", command, command, move["parameter"], scenarios[-1].cell, item, count))
        print(f"INVENTORY p019/{command}: {total} transition checks")
    extra_remote_cases = []
    for unit, key in (("p015", "DOUBLE_TURN"), ("p025", "WHISPER")):
        command = "BATTLE_ABILITY_" + key
        move = rules["units"][unit]["combat"]["native_moves"][command]
        scenario = Scenario(rules, Skill(unit, command, int(move["tp"])), 2, move, admission_only=True)
        extra_remote_cases.append((unit, command, command, move["parameter"], scenario.cell))
    verify_lua(folder, cases + item_cases + extra_remote_cases)
    verified = {(unit, key) for unit, key, *_ in cases}
    admission_cases, admission_states, admission_checks = [], 0, 0
    for unit, fighter in rules["units"].items():
        for key, move in fighter["combat"]["native_moves"].items():
            if (unit, key) in verified or move.get("field_object"):
                continue
            skill = Skill(unit, key, int(move["tp"]))
            for seat in (1, 2):
                scenario = Scenario(rules, skill, seat, move, admission_only=True)
                visited, attempts = scenario.verify()
                admission_states += visited
                admission_checks += attempts
            admission_cases.append((unit, key))
    for unit, skill, *_ in cases:
        print(f"PASS {unit}/{skill}")
    for unit, key in admission_cases:
        print(f"ADMISSION {unit}/{key}")
    print(f"{len(cases)} settlement contracts: {states} state visits and {checks} transition checks")
    print(f"{len(admission_cases)} admission contracts: {admission_states} state visits and "
          f"{admission_checks} transition checks")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
