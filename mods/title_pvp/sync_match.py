"""Single-authority tactical match using the Mod's deployment export."""
import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
import math
from pathlib import Path
import re
import secrets
import ssl
from threading import BoundedSemaphore, Lock
import time

from buff_schema import BUFF_IDS
from field_objects import BLOCKING_KINDS, read_objects, split_object_receipt
from match_rules import MAX_NATIVE_REPORT_LENGTH, roster_progression, validate_match

HERE = Path(__file__).resolve().parent
FACINGS = {"north", "east", "south", "west"}
COMMAND_CELL = re.compile(r"(?:0|[1-9][0-9]{0,2}):(?:0|[1-9][0-9]{0,2})")
FIRE_TERRAIN = {"fire_area", "fire_point", "fire_front5", "fire_line"}
NATIVE_UNIT = re.compile(r"([12]-[1-9]):([0-9]{1,5}):([0-9]{1,5}):([0-9]{1,3}):([0-9]{1,3}):([0-9]{1,4}:[0-9]{1,4}):(north|east|south|west|none)")
HANDOFF_UNIT = re.compile(r"([12]-[1-9]):([0-9]{1,5}):([0-9]{1,3}):([0-9]{1,4}:[0-9]{1,4}):(north|east|south|west|none)")
STATUS_UNIT = re.compile(r"([12]-[1-9]):([0-9]):([0-9]):([0-9])")
STATUS_ROW_KIND = {"P": "P", "B": "B", "S": "S", "M": "P", "R": "R", "I": "I", "V": "V", "F": "F", "A": "A", "E": "E", "Y": "Y", "J": "J", "L": "L", "H": "H", "N": "N", "U": "U", "O": "O", "W": "A",
                   "Q": "Q", "q": "Q", "g": "g", "c": "g", "i": "i",
                   "e": "c", "m": "d", "o": "k", "s": "z"}
COUNTED_STATUS_KINDS = {"H", "N", "U", "O"}
STATUS_ORIGIN_KIND = {
    "P": "P", "B": "B", "S": "S", "T": "S", "K": "S", "G": "P", "M": "P", "D": "B", "R": "R",
    "X": "A", "Z": "A", "a": "A", "o": "k", "e": "c", "h": "c",
}
EXACT_STATUS = re.compile(
    rf"([{''.join(sorted(set(STATUS_ROW_KIND.values())))}])([1-9][0-9]?)"
    rf"([{''.join(STATUS_ROW_KIND)}])([0{''.join(STATUS_ORIGIN_KIND)}])([12][1-9]|00)"
)
BUFF_UNIT = re.compile(rf"([12]-[1-9]):([0-9]{{{len(BUFF_IDS)}}})")
STATUS_KIND = {"P": "P", "B": "B", "S": "S", "T": "S", "K": "S", "G": "P"}
FUNDS_RECEIPT = re.compile(r"([12]):([0-9]{1,6}):([0-9]{1,6})")
ITEM_RECEIPT = re.compile(r"(ITEM_[A-Z0-9_]{1,59}):([0-9]{1,2}):([0-9]{1,2})")
MOVE_BUFFS = {"BATTLE_BUFFEFFECT_B_MOV_UP_II": 1, "BATTLE_BUFFEFFECT_DB_MOV_DOWN_II": -1}
JUMP_BUFFS = {"BATTLE_BUFFEFFECT_B_JMP_UP_II": 1}


def buff_delta(durations, bonuses):
    applied = 0
    for effect, bonus in bonuses.items():
        index = BUFF_IDS.index(effect)
        if index < len(durations) and durations[index] != "0":
            applied += bonus
    return applied


class Match:
    def __init__(self, rules, setup, seconds, clock=time.monotonic, original=False, native=False,
                 engine_order=False, ice_test=False, host_actions=False, optional_targets=False,
                 handoff_seconds=20, native_seconds=45, terrain_bridge=False, overheal_bridge=False,
                 status_bridge=False, buff_read=False, inventory_bridge=False, field_objects=False,
                 field_bridges=False, wind_sync=False, rain_sync=False):
        validate_match(rules, setup)
        self.clock, self.seconds = clock, seconds
        self.handoff_seconds, self.native_seconds = handoff_seconds, native_seconds
        map_key = setup["map"]
        boards = rules["battlefield"]
        self.simulation_board = rules.get("legacy_battlefield", boards)[map_key]
        self.board = boards[map_key] if host_actions else self.simulation_board
        self.title = rules["arenas"][setup["map"]]["name"]
        if native and not original:
            raise ValueError("Native attack testing requires a game match")
        if (engine_order or ice_test or host_actions) and not native:
            raise ValueError("Experimental game features require --native-attack")
        if optional_targets and not host_actions:
            raise ValueError("Optional targeting requires host-owned native actions")
        if terrain_bridge and not (host_actions and ice_test):
            raise ValueError("Snow melt requires host-owned native actions and effects testing")
        if rain_sync and not terrain_bridge:
            raise ValueError("Rain synchronization requires the native terrain bridge")
        if overheal_bridge and not host_actions:
            raise ValueError("Overheal requires host-owned native actions")
        if status_bridge and not host_actions:
            raise ValueError("Status synchronization requires host-owned native actions")
        if inventory_bridge and not host_actions:
            raise ValueError("Battle inventory requires host-owned native actions")
        if field_objects and not host_actions:
            raise ValueError("Field objects require host-owned native actions")
        if field_bridges and not field_objects:
            raise ValueError("Field manager bridges require field objects")
        if buff_read and (not host_actions or not ice_test or (overheal_bridge and not terrain_bridge)):
            raise ValueError("Buff synchronization requires host actions and effects mode without overheal")
        self.original = original
        self.native = native
        self.engine_order = engine_order or host_actions
        self.host_actions = host_actions
        self.optional_targets = optional_targets
        self.remote_order = None
        self.ice_test = ice_test
        self.terrain_bridge = terrain_bridge
        self.overheal_bridge = overheal_bridge
        self.status_bridge = status_bridge
        self.buff_read = buff_read
        balances = setup.get("battle_funds")
        if balances is not None and not (host_actions and status_bridge):
            raise ValueError("战斗余额需要主机原版结算和状态同步。")
        self.battle_funds = dict(enumerate(balances, 1)) if balances is not None else None
        self.inventory = {1: {}, 2: {}} if inventory_bridge else None
        self.field_objects = {} if field_objects else None
        self.field_bridges = field_bridges
        self.buff_durations = {}
        self.statuses = {}
        self.schedule = None
        self.native_preview = ()
        self.native_ct = ""
        self.native_ct_revision = 0
        self.pre_turn_ct = ""
        self.pre_turn_ct_revision = 0
        self.charges = {}
        self.charge_events = []
        self.acted = False
        self.completed_move = False
        self.frozen = set()
        self.burning = set()
        self.expired_fire = set()
        self.thawed = set()
        self.puddles = set()
        self.drained = set()
        self.cleared_snow = set()
        self.snow_melt = {}
        self.bulwark = {}
        self.native_pending = None
        self.impact = None
        self.replays = []
        self.stats = {}
        self.units = {}
        for seat, team in enumerate(setup["teams"], 1):
            for slot, placement in enumerate(team, 1):
                key = placement["unit"]
                fighter = rules["units"][key]
                hero = fighter["kind"] == "hero"
                stats = fighter["combat"] if original else None
                if stats is not None and ("job_rank" in placement or "level" in placement):
                    rank, level = roster_progression(fighter, placement)
                    stats = stats | fighter["progression"][rank]["levels"][level - 1]
                hp = stats["hp"] if stats else (100 if hero else 85)
                self.stats[f"{seat}-{slot}"] = stats
                self.units[f"{seat}-{slot}"] = dict(
                    seat=seat, name=fighter["name"], hp=hp, max_hp=hp, tp=2,
                    cell=placement["cell"], facing=placement["facing"],
                    range=3 if key in {"bow", "mage", "p004", "p007"} else 1,
                    power=34 if hero else 28, skill=hero,
                )
                if self.inventory is not None:
                    for move in stats.get("item_moves", {}).values():
                        if move.get("status") and not status_bridge:
                            continue
                        if move.get("buff_sync") and not buff_read:
                            continue
                        cost = move["item_cost"]
                        items = self.inventory[seat]
                        count = 2 if move.get("stock_item") else cost["count"]
                        items[cost["item"]] = max(items.get(cost["item"], 0), count)
        self.wind_sync = wind_sync and host_actions and any(
            move.get("wind") for stats in self.stats.values() for move in stats["native_moves"].values()
        )
        self.wind = None
        self.rain_sync = rain_sync and any(
            move.get("rain") for stats in self.stats.values() for move in stats["native_moves"].values()
        )
        self.weather = None
        self.copy_catalog = rules.get("copy_catalog")
        self.projectile_sequences = frozenset(rules.get("animation_projectile_sequences", ()))
        self.projectile_parameters = frozenset(rules.get("animation_projectile_parameters", ()))
        self.attack_clip_parameters = frozenset(rules.get("animation_attack_parameters", ()))
        self.copy_eligible = rules.get("copy_eligible")
        if self.copy_eligible is not None:
            self.copy_eligible = frozenset(self.copy_eligible)
        self.mimic_copies = {}
        self.mimic_history = {}
        self.mimic_enabled = host_actions and any(
            move.get("mimic_copy") for stats in self.stats.values() for move in stats["native_moves"].values()
        )
        self.code = secrets.token_hex(4).upper()
        self.invites = {seat: secrets.token_hex(12).upper() for seat in (1, 2)}
        self.tokens = {}
        self.ready = set()
        self.revision = 0
        self.winner = None
        self.active = None
        self.deadline = None
        self.moved = False
        self.move_origin = None
        self.actions_left = 1
        self.double_item_pending = False
        self.free_action_used = False
        self.order = sorted(self.units, key=lambda key: (key.split("-")[1], key))
        if original:
            self.order.sort(key=lambda key: (-self.stats[key]["speed"], key))
        self.upcoming = None
        self.extra_series = set()
        self.repeat_active = False
        self.history = []
        self.completed_turns = deque(maxlen=5)

    def record(self, event):
        self.history = (self.history + [event])[-20:]
        self.revision += 1

    def join(self, code, allow_shared=True):
        supplied = code.upper().encode("utf-8")
        for seat, invite in self.invites.items():
            if secrets.compare_digest(supplied, invite.encode("ascii")):
                self.tokens[seat] = secrets.token_hex(24)
                return self.tokens[seat], seat
        if not allow_shared or not secrets.compare_digest(supplied, self.code.encode("ascii")):
            raise ValueError("邀请码错误")
        for seat in (1, 2):
            if seat not in self.tokens:
                self.tokens[seat] = secrets.token_hex(24)
                return self.tokens[seat], seat
        raise ValueError("房间已满，请使用原标签页或席位邀请码恢复")
    def seat(self, token):
        for seat, key in self.tokens.items():
            if secrets.compare_digest(token.encode("utf-8"), key.encode("ascii")):
                return seat
        raise PermissionError("请先加入房间")

    def begin_turn(self, actor, resumed=False, *, native_tp=False):
        if self.native and self.upcoming is None:
            self.upcoming = deque(self.order[self.order.index(actor) + 1:])
        self.active = actor
        self.moved = False
        self.move_origin = None
        self.deadline = self.clock() + self.seconds
        unit = self.units[actor]
        stats = self.stats[actor]
        self.actions_left = stats.get("actions_per_turn", 1) if self.native else 1
        self.double_item_pending = False
        self.free_action_used = False
        if not resumed:
            self.acted = False
            self.completed_move = False
            self.repeat_active = actor in self.extra_series
            self.extra_series.discard(actor)
            if not native_tp:
                unit["tp"] = (min(stats["max_tp"], unit["tp"] + stats["gain_tp"])
                              if stats else min(5, unit["tp"] + 1))
        self.record(f'玩家 {unit["seat"]} · {unit["name"]} {"追加行动" if resumed else "行动"}')

    def finish_turn(self):
        if self.winner is not None:
            return
        if self.native:
            if self.repeat_active and self.units[self.active]["hp"] > 0:
                self.repeat_active = False
                self.completed_move |= self.moved
                self.begin_turn(self.active, resumed=True)
                return
            if self.active in self.bulwark:
                effect = self.bulwark[self.active]
                effect["turns"] -= 1
                if not effect["turns"]:
                    del self.bulwark[self.active]

        if self.engine_order:
            self.await_engine(int(self.moved or self.completed_move) + 2 * int(self.acted))
            return

        if self.native:
            self.upcoming = deque(key for key in self.upcoming if self.units[key]["hp"] > 0)
            if not self.upcoming:
                self.upcoming.extend(key for key in self.order if self.units[key]["hp"] > 0)
            if self.upcoming:
                self.begin_turn(self.upcoming.popleft())
            return
        start = self.order.index(self.active)
        for offset in range(1, len(self.order) + 1):
            next_actor = self.order[(start + offset) % len(self.order)]
            if self.units[next_actor]["hp"] > 0:
                self.begin_turn(next_actor)
                return

    def await_engine(self, behaviour):
        self.schedule = behaviour
        self.deadline = self.clock() + self.handoff_seconds
        self.record("等待主机引擎确定行动单位")

    def read_native_ct(self, ct, units, charges=(), preview=()):
        rows = ct.split(";")
        roster = sorted(key for key, unit in units.items() if unit["hp"] > 0)
        if not self.host_actions or len(rows) != len(roster):
            return ""
        for key, row in zip(roster, rows):
            if (row == "x" and key in charges) or (row == "y" and preview):
                continue
            if (not re.fullmatch(r"[0-9a-f]{24}", row)
                    or any(int(row[index:index + 8], 16) >= 0x7f800000 for index in (0, 8, 16))):
                return ""
        return ct

    def accept_engine_turn(self, target):
        if not isinstance(target, str) or len(target) > MAX_NATIVE_REPORT_LENGTH:
            raise ValueError("主机引擎返回了无效行动单位")
        target, ct_separator, ct = target.partition("@CT:")
        target, preview = self.split_native_preview(target)
        target, _, charge_receipt = target.partition("@CH:")
        target, fire_report, fire_cells = target.partition("@CB:")
        target, object_rows = split_object_receipt(target, self.field_objects is not None)
        target, statuses, buffs = self.split_effect_receipts(target)
        target, weather = self.split_weather_receipt(target)
        target, wind = self.split_wind_receipt(target)
        footprint = self.charged_fire_footprint(charge_receipt)
        target, reactions = self.split_reactions(target, footprint)
        target, expired_fire = self.split_fire_expiry(target)
        fire = set() if fire_cells in {"", "-"} else set(fire_cells.split(";"))
        if (bool(fire_report) != bool(footprint) or (fire_report and (not self.terrain_bridge or not fire_cells))
                or not fire <= footprint or (fire and len(fire) != len(fire_cells.split(";")))
                or fire & expired_fire):
            raise ValueError("原版蓄力火地形回报无效")
        actor, separator, receipt = target.partition("@")
        updated = {}
        if self.host_actions and (self.schedule != -1 or separator):
            living = {key for key, unit in self.units.items() if unit["hp"] > 0}
            occupied = set()
            if not separator:
                raise ValueError("主机引擎未返回交接时的单位状态")
            for entry in receipt.split(";"):
                match = HANDOFF_UNIT.fullmatch(entry)
                if not match:
                    raise ValueError("主机引擎交接格式无效")
                key, raw_hp, raw_tp, cell, facing = match.groups()
                if key not in living or key in updated:
                    raise ValueError("主机引擎交接单位无效")
                unit = self.units[key]
                hp, tp = int(raw_hp), int(raw_tp)
                initial = self.schedule == -1
                full = unit["hp"] == unit["max_hp"]
                limit = 9999 if full else max(unit["max_hp"], unit["hp"])
                if not initial and (hp > limit or tp > self.stats[key]["max_tp"]):
                    raise ValueError("主机引擎交接数值越界")
                if hp and (cell in occupied or facing not in FACINGS):
                    raise ValueError("主机引擎交接落点或朝向无效")
                if hp:
                    occupied.add(cell)
                max_hp = hp if initial and hp > 0 else max(unit["max_hp"], hp) if full else unit["max_hp"]
                updated[key] = dict(unit, hp=hp, tp=tp, cell=cell, max_hp=max_hp,
                                    facing=facing if facing in FACINGS else unit["facing"])
            if updated.keys() != living:
                raise ValueError("主机引擎交接缺少存活单位")
        elif separator:
            raise ValueError("此交接阶段不接受单位状态")
        resolved = updated or self.units
        objects = read_objects(object_rows, self.units | updated, self.board)
        sides = {unit["seat"] for unit in resolved.values() if unit["hp"] > 0}
        if actor == "0-0" and (not updated or len(sides) > 1):
            raise ValueError("终局交接仍有双方存活单位")
        if len(sides) > 1 and (actor not in resolved or resolved[actor]["hp"] <= 0):
            raise ValueError("主机引擎返回了无效行动单位")
        preview = self.live_native_preview(preview, resolved)
        charges, charge_events = self.read_charge_receipt(charge_receipt, resolved, handoff=True)
        if ct_separator:
            ct = self.read_native_ct(ct, resolved, charges, preview)
        status_snapshot = self.read_status_receipt(statuses, resolved)
        buff_snapshot = self.read_buff_receipt(buffs, resolved)
        remaining_water = (self.puddles | self.snow_melt.keys() | reactions["W"]) - reactions["D"]
        remaining_ice = self.frozen - reactions["I"]
        if remaining_water & ((self.burning - expired_fire) | fire | remaining_ice) or fire & remaining_ice:
            raise ValueError("原版地形反应结果重叠")
        self.apply_native_state(updated, status_snapshot, buff_snapshot, expired_fire, reactions)
        self.wind = wind
        self.weather = weather
        self.burning.update(fire)
        self.expired_fire.difference_update(fire)
        self.apply_charge_receipt(charges, charge_events)
        self.native_preview = preview or ()
        self.native_ct = ct
        self.native_ct_revision = self.revision + 1
        self.pre_turn_ct = ""
        if self.field_objects is not None:
            self.field_objects = objects
        for key in updated:
            if not updated[key]["hp"]:
                self.bulwark.pop(key, None)
        if self.schedule != -1:
            self.completed_turns.append(self.active)
        self.schedule = None
        if len(sides) <= 1:
            self.winner = next(iter(sides), 3)
            self.record("原版交接结算战斗结果")
        else:
            # A complete handoff already includes the native turn's TP changes.
            self.begin_turn(actor, native_tp=bool(updated))

    def tick(self):
        if self.winner is None and self.deadline is not None and self.clock() >= self.deadline:
            if self.schedule is not None:
                self.schedule = None
                self.winner = 3
                self.record("主机引擎未返回行动单位，本局结束")
                return
            if self.native_pending:
                self.abort_native("执行超时")
                return
            self.record("行动超时，自动待机")
            self.finish_turn()

    @staticmethod
    def xy(cell):
        return tuple(int(n) for n in cell.split(":"))

    @classmethod
    def valid_native_cell(cls, cell):
        return (isinstance(cell, str) and COMMAND_CELL.fullmatch(cell) is not None
                and max(cls.xy(cell)) <= 255)

    def field_walls(self):
        return {obj.cell for obj in (self.field_objects or {}).values() if obj.kind == "wall"}

    def blocking_field_cells(self):
        return {obj.cell for obj in (self.field_objects or {}).values() if obj.kind in BLOCKING_KINDS}

    def reachable(self):
        if "I" in self.statuses.get(self.active, {}):
            return set()
        board = self.simulation_board
        origin = self.units[self.active]["cell"]
        if origin not in board:
            return set()
        active_seat = self.units[self.active]["seat"]
        occupied = {unit["cell"]: unit["seat"] for unit in self.units.values() if unit["hp"] > 0}
        blocked = self.blocking_field_cells()
        ladder_edges = {}
        for obj in (self.field_objects or {}).values():
            if obj.kind == "ladder":
                ladder_edges.setdefault(obj.cell, []).append(obj.endpoint)
                ladder_edges.setdefault(obj.endpoint, []).append(obj.cell)
        stats = self.stats[self.active]
        durations = self.buff_durations.get(self.active, "")
        budget = max(0, (stats["move"] if stats else 4) + buff_delta(durations, MOVE_BUFFS))
        jump_up = max(0, (stats["jump_up"] if stats else 2) + buff_delta(durations, JUMP_BUFFS))
        jump_down = max(0, (stats["jump_down"] if stats else 2) + buff_delta(durations, JUMP_BUFFS))
        if stats and (passive := stats.get("nearby_enemy_move")):
            x, y = self.xy(origin)
            height = board[origin]
            for cell, seat in occupied.items():
                enemy_x, enemy_y = self.xy(cell)
                if (seat != active_seat and cell in board
                        and abs(enemy_x - x) + abs(enemy_y - y) <= passive["range"]
                        and -passive["drop"] <= board[cell] - height <= passive["rise"]):
                    budget += passive["bonus"]
                    break
        queue = deque([(origin, 0)])
        visited = {origin: 0}
        while queue:
            cell, distance = queue.popleft()
            if distance != visited[cell] or distance >= budget:
                continue
            x, y = self.xy(cell)
            neighbors = [(f"{col}:{row}", 1) for col, row in
                         ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))]
            neighbors.extend((endpoint, 2) for endpoint in ladder_edges.get(cell, ()))
            for neighbor, cost in neighbors:
                total = distance + cost
                if total > budget or total >= visited.get(neighbor, budget + 1):
                    continue
                if neighbor not in board or neighbor in blocked:
                    continue
                if neighbor in occupied and (not self.original or occupied[neighbor] != active_seat):
                    continue
                difference = board[neighbor] - board[cell]
                if cost == 1 and (difference > jump_up or -difference > jump_down):
                    continue
                visited[neighbor] = total
                queue.append((neighbor, total))
        return visited.keys() - occupied.keys()

    def view(self, seat):
        self.tick()
        current = self.units.get(self.active)
        own_turn = (self.winner is None and self.schedule is None and self.native_pending is None
                    and current and current["seat"] == seat)
        return dict(seat=seat, title=self.title, units=self.units, board=self.board,
                    active=self.active, winner=self.winner, revision=self.revision,
                    ready=sorted(self.ready), moved=self.moved, undo_move=self.move_origin is not None,
                    actions_left=self.actions_left, free_action_used=self.free_action_used,
                    double_item_pending=self.double_item_pending,
                    engine_order=self.engine_order, schedule=self.schedule, ice_test=self.ice_test,
                    completed_turns=list(self.completed_turns),
                    host_actions=self.host_actions, optional_targets=self.optional_targets, remote_order=self.remote_order,
                    frozen=sorted(self.frozen), burning=sorted(self.burning), expired_fire=sorted(self.expired_fire),
                    snow_melt=dict(self.snow_melt), thawed=sorted(self.thawed), puddles=sorted(self.puddles),
                    drained=sorted(self.drained), cleared_snow=sorted(self.cleared_snow),
                    terrain_bridge=self.terrain_bridge, bulwark=self.bulwark,
                    overheal_bridge=self.overheal_bridge,
                    status_bridge=self.status_bridge, statuses=self.statuses,
                    buff_read=self.buff_read, buff_durations=self.buff_durations,
                    inventory=self.inventory, field_objects=self.field_objects,
                    mimic_copies=self.mimic_copies,
                    mimic_offer=self.native_pending[3].get("mimic_offer")
                    if self.native_pending and seat == 1 else None,
                    wind_sync=self.wind_sync, wind=self.wind,
                    rain_sync=self.rain_sync, weather=self.weather,
                    battle_funds=list(self.battle_funds.values()) if self.battle_funds is not None else None,
                    turn_preview=self.turn_preview(), native_ct=self.native_ct,
                    native_ct_revision=self.native_ct_revision,
                    pre_turn_ct=self.pre_turn_ct, pre_turn_ct_revision=self.pre_turn_ct_revision,
                    charges=self.charges, charge_events=self.charge_events,
                    history=self.history, impact=self.impact,
                    replays=[event for event in self.replays if self.revision - event["revision"] <= 2],
                    remaining=max(0, math.ceil(self.deadline - self.clock()))
                    if self.deadline is not None and self.winner is None else None,
                    reachable=sorted(self.reachable()) if own_turn and not self.moved else [])

    def turn_preview(self):
        if not self.active or self.winner is not None:
            return []
        if self.engine_order:
            if self.schedule is not None:
                return []
            return [self.active, *(key for key in self.native_preview if self.units[key]["hp"] > 0)]
        pivot = self.order.index(self.active)
        planned = list(self.upcoming) if self.native else self.order[pivot + 1:]
        pending_bonus = self.extra_series.copy()
        preview = [self.active]
        if self.repeat_active:
            preview.append(self.active)
        for key in planned + self.order * 6:
            if self.units[key]["hp"] <= 0:
                continue
            preview.append(key)
            if key in pending_bonus:
                pending_bonus.remove(key)
                preview.append(key)
            if len(preview) >= 6:
                break
        return preview[:6]

    def split_native_preview(self, report):
        base, separator, fields = report.partition("@AT:")
        if not separator:
            return report, None
        keys = () if fields == "-" else tuple(fields.split(";"))
        if not self.host_actions or len(keys) > 5 or any(key not in self.units for key in keys):
            return base, ()
        return base, keys

    @staticmethod
    def live_native_preview(preview, units):
        if preview and any(units[key]["hp"] <= 0 for key in preview):
            return ()
        return preview

    def record_impact(self, actor, attack, affected, skill, cell, native_seat=None, facing=None, tp_changes=None,
                      priority_unit=None, status_rows=None, buff_targets=(), ground=False, changed_units=(),
                      projectile=None, attack_clip=None):
        status_rows = status_rows or {}
        changed = {key for key, delta in affected.items() if delta} | status_rows.keys() | set(buff_targets)
        changed.update(changed_units)
        if priority_unit:
            changed.add(priority_unit)
        visual = {"revision": self.revision, "actor": actor, "effect": attack["effect"],
                  "sound": attack.get("sound", ""), "units": affected, "native_seat": native_seat,
                  "facing": facing or self.units[actor]["facing"], "tp_units": tp_changes or {},
                  "priority_unit": priority_unit, "skill": skill, "cell": cell,
                  "source": attack.get("mimic_source"), "ground": ground, "projectile": projectile,
                  "attack_clip": attack_clip,
                  "targets": {key: (self.units[key]["cell"],
                                    int(bool(affected.get(key) or (tp_changes or {}).get(key)
                                             or key == priority_unit or key in buff_targets)),
                                    status_rows.get(key, ""))
                              for key in sorted(changed)}}
        self.impact = visual
        self.replays = (self.replays + [visual])[-12:]

    def cast(self, target):
        if not isinstance(target, str) or target.count("@") != 1:
            raise ValueError("招式或目标格式无效")
        key, cell = target.split("@")
        actor = self.units[self.active]
        stats = self.stats[self.active]
        attack = stats["moves"].get(key)
        if attack is None or cell not in self.board:
            raise ValueError("此招式或目标格尚不支持")
        if actor["tp"] < attack["tp"]:
            raise ValueError("TP 不足")

        def distance(left, right):
            return sum(abs(a - b) for a, b in zip(self.xy(left), self.xy(right)))

        minimum, maximum = attack["minimum"], attack["maximum"]
        if attack["weapon_range"] and "basic" in stats["moves"]:
            basic = stats["moves"]["basic"]
            minimum, maximum = basic["minimum"], basic["maximum"]
        height = self.board[cell] - self.board[actor["cell"]]
        if not minimum <= distance(actor["cell"], cell) <= maximum or not -attack["drop"] <= height <= attack["rise"]:
            raise ValueError("目标超出原版招式射程或高度差")
        heal = attack["impact"] == "HEAL"
        radius = attack["radius"] if attack["shape"] == "CIRCLE" else 0
        affected = {}
        attack_stat = stats["magic"] if attack["magic"] or heal else stats["strength"]
        for unit_id, unit in self.units.items():
            if unit["hp"] <= 0 or distance(unit["cell"], cell) > radius:
                continue
            same_side = actor["seat"] == unit["seat"]
            if same_side != (attack["target"] == "FOR_FRIEND") and (heal or not attack["friendly_fire"]):
                continue
            defense = self.stats[unit_id]["resist" if attack["magic"] else "defense"]
            power = attack["power"]
            if key == "basic":
                score = attack_stat + power
            else:
                score = attack_stat * power if 0 < power <= 5 else attack_stat + power
            amount = max(1, round(score if heal else score - defense * 0.55))
            old_hp = unit["hp"]
            unit["hp"] = min(unit["max_hp"], old_hp + amount) if heal else max(0, old_hp - amount)
            affected[unit_id] = unit["hp"] - old_hp
        if not affected:
            raise ValueError("作用范围没有可用目标")
        actor["tp"] -= attack["tp"]
        self.record(f'{actor["name"]} · {key} · {cell}')
        self.record_impact(self.active, attack, affected, key, cell)
        living_sides = {unit["seat"] for unit in self.units.values() if unit["hp"] > 0}
        if len(living_sides) <= 1:
            self.winner = next(iter(living_sides), 3)
            self.record("双方全灭，平局" if self.winner == 3 else f"玩家 {self.winner} 获胜")

    def terrain_footprint(self, attack, origin, target):
        x, y = self.xy(target)
        if attack.get("terrain") in {"ice_line", "fire_line"}:
            sx, sy = self.xy(origin)
            if (x == sx) == (y == sy):
                return set()
            dx, dy = (x > sx) - (x < sx), (y > sy) - (y < sy)
            return {f"{sx + distance * dx}:{sy + distance * dy}"
                    for distance in range(1, attack["maximum"] + 1)} & self.board.keys()
        if attack.get("terrain") in {"fire_front5", "ice_wall"}:
            sx, sy = self.xy(origin)
            if (x == sx) == (y == sy):
                return set()
            radius = 1 if attack["terrain"] == "ice_wall" else 2
            return {f"{x + offset * (x == sx)}:{y + offset * (y == sy)}"
                    for offset in range(-radius, radius + 1)} & self.board.keys()
        radius = attack["radius"]
        return {f"{x + dx}:{y + dy}" for dx in range(-radius, radius + 1)
                for dy in range(-radius, radius + 1) if abs(dx) + abs(dy) <= radius} & self.board.keys()

    def can_copy(self, source, skill):
        if self.copy_eligible is not None:
            return skill in self.copy_eligible
        original = self.stats[source]["native_moves"].get(skill, {})
        return bool(original.get("mimic_eligible"))

    def copied_command(self, source, skill):
        if self.copy_catalog is not None:
            return self.copy_catalog.get(skill)
        original = self.stats[source]["native_moves"].get(skill)
        if original and original.get("mimic_eligible"):
            return dict(original, tp=original.get("mimic_tp", original["tp"]),
                        maximum=original.get("mimic_maximum", original["maximum"]))
        return None

    def native_command(self, key):
        stats = self.stats[self.active]
        attack = stats["native_moves"].get(key)
        copy = self.mimic_copies.get(self.active)
        if copy and key == copy[1]:
            source, copied = copy
            original = self.copied_command(source, copied)
            attack = dict(original, mimic_source=source) if original else None
        if attack is None and self.inventory is not None:
            attack = stats.get("item_moves", {}).get(key)
        return attack

    def check_native_action_budget(self, attack):
        if self.actions_left <= 0:
            raise ValueError("本回合的攻击指令已用完")
        if self.free_action_used and attack and attack.get("continues"):
            raise ValueError("本回合已使用过一次不结束行动的技能")

    def begin_native(self, seat, order, *, replay_on_host=False):
        key, _, cell = order.partition("@")
        if not cell:
            key, cell = "basic", key
        cell, separator, destination = cell.partition("@")
        actor = self.units[self.active]
        stats = self.stats[self.active]
        if (not self.host_actions and key != "basic" and not self.double_item_pending
                and "E" in self.statuses.get(self.active, {})):
            raise ValueError("沉默期间不能使用技能")
        attack = self.native_command(key)
        self.check_native_action_budget(attack)
        if not attack:
            raise ValueError("此原版招式或目标尚不支持")
        if self.host_actions:
            if not self.valid_native_cell(cell):
                raise ValueError("技能目标坐标格式无效")
            if cell not in self.board and (attack.get("terrain") or attack.get("field_object")):
                raise ValueError("当前同步桥无法记录此格的地形或场地对象")
        elif cell not in self.board:
            raise ValueError("此原版招式或目标尚不支持")
        if attack.get("mimic_copy") and not (self.mimic_enabled and self.status_bridge):
            raise ValueError("其人之道需要主机原版结算和状态同步")
        if self.double_item_pending and not attack.get("stock_item"):
            raise ValueError("请先完成第二件道具的选择")
        if attack.get("stock_item"):
            first = not self.double_item_pending
            attack = dict(attack, tp=attack["double_tp"] if first else 0, double_first=first)
        if attack.get("overheal") and not self.overheal_bridge:
            raise ValueError("超量治疗需要隔离实验补丁")
        if attack.get("status") and not self.status_bridge:
            raise ValueError("此异常状态技能需要隔离实验补丁")
        if attack.get("cyclone") and not self.host_actions:
            raise ValueError("旋风技能需要主机原版结算")
        if attack.get("wind") and not self.wind_sync:
            raise ValueError("暴风仪式需要主机原版风力回报")
        if attack.get("rain") and not self.rain_sync:
            raise ValueError("祈雨仪式需要主机原版天气回报")
        if attack.get("catapult") and not (self.host_actions and self.status_bridge):
            raise ValueError("弹射需要主机原版结算和蓄力中断同步")
        rewind = attack.get("rewind")
        if rewind and (not (self.host_actions and self.status_bridge and self.buff_read) or self.charges
                       or any(unit["hp"] <= 0 for unit in self.units.values())):
            raise ValueError("回溯需要完整效果桥、全员存活且没有蓄力")
        funds_cost = attack.get("funds_cost", 0)
        if funds_cost and (self.battle_funds is None or self.battle_funds[seat] < funds_cost):
            raise ValueError("当前席位战斗余额不足或尚未配置")
        if cost := attack.get("item_cost"):
            if self.inventory[seat].get(cost["item"], 0) < cost["count"]:
                raise ValueError("战斗库存不足")
        if attack.get("secondary") == "move":
            valid_destination = self.valid_native_cell(destination) if self.host_actions else destination in self.board
            if not self.optional_targets or not separator or not valid_destination:
                raise ValueError("此技能需要有效的第二落点")
            if not self.host_actions and (destination in self.blocking_field_cells()
                    or any(u["hp"] > 0 and u["cell"] == destination for u in self.units.values())):
                raise ValueError("第二落点已有单位")
        elif attack.get("field_template") == "BATTLE_TRAP_SPRING":
            if not separator or not re.fullmatch(r"d[0-7]", destination):
                raise ValueError("弹簧陷阱需要原版确认的八向方向")
        elif separator:
            raise ValueError("此技能无需第二落点")
        swap = attack.get("impact") == "SWAP_POSITION"
        field_command = attack.get("field_object")
        decoy_swap = field_command == "decoy_swap"
        if field_command and (not self.host_actions or self.field_objects is None):
            raise ValueError("场地技能需要主机场地对象同步")
        if attack.get("field_template") and not self.field_bridges:
            raise ValueError("此场地技能需要对应的原版登记桥")
        mixed_hp_line = attack.get("impact") == "MIXED_HP_LINE"
        if attack.get("delayed") and not (self.host_actions and self.ice_test):
            raise ValueError("蓄力技能需要主机结算和效果实验模式")
        if attack.get("delayed"):
            if self.active in self.charges:
                raise ValueError("原版单位已经在蓄力")
            attack = dict(attack, charge_skill=key)
        if swap and not self.host_actions:
            raise ValueError("交换位置需要主机执行原版技能")
        if mixed_hp_line and not self.host_actions:
            raise ValueError("双阵营招式需要主机执行原版技能")
        self_landing = attack.get("self_landing")
        if (self.host_actions and (seat == 2 or replay_on_host) and not (swap or decoy_swap)
                and (attack.get("optional_move", "NONE") != "NONE" or attack.get("impact_move"))):
            if not ((self_landing or attack.get("impact_move")) and self.optional_targets):
                raise ValueError("此位移技能需要原版选格实验模式")
        if not self.host_actions and self_landing and (cell in self.blocking_field_cells()
                or any(unit["hp"] > 0 and unit["cell"] == cell for unit in self.units.values())):
            raise ValueError("位移落点已有单位")
        if self.engine_order and not self.host_actions and attack.get("impact") in {"TURN_ORDER", "EXTRA_SERIES"}:
            raise ValueError("此技能需要同步原版的行动顺序状态")
        if (attack.get("delays_turn") or attack.get("impact") == "DELAY_TURN") and not self.host_actions:
            raise ValueError("推迟行动需要主机原版行动顺序")
        terrain = attack.get("terrain")
        if terrain == "ice_wall" and (self.field_objects is None or not self.terrain_bridge):
            raise ValueError("冰墙需要场地单位和地形同步")
        if terrain in {"ice_tomb", "ice_line", "fire_line"} and not self.terrain_bridge:
            raise ValueError("此招式需要隔离地形桥")
        if attack.get("delayed") and terrain and not self.terrain_bridge:
            raise ValueError("蓄力火地形需要原版地形桥")
        if attack.get("impact") == "BULWARK" and not self.ice_test:
            raise ValueError("Bulwark 仅在效果实验模式开放")
        if attack.get("buff_sync") and not self.buff_read:
            raise ValueError("此属性增益需要隔离原版增益桥")
        if terrain and not self.ice_test:
            raise ValueError("此招式仅在地形实验模式开放")
        if not self.host_actions and actor["tp"] < attack["tp"]:
            raise ValueError("TP 不足")
        cx, cy = self.xy(cell)
        if mixed_hp_line:
            ax, ay = self.xy(actor["cell"])
            if (cx == ax) == (cy == ay):
                raise ValueError("直线招式需要选择同轴方向")
        if terrain and terrain != "ice_tomb":
            opposite = self.frozen if terrain in FIRE_TERRAIN else self.burning
            footprint = self.terrain_footprint(attack, actor["cell"], cell)
            if not footprint:
                raise ValueError("地形技能目标方向无效")
            if opposite & footprint and not self.terrain_bridge:
                raise ValueError("此实验暂不支持火与冰相互转化")
        global_status = attack.get("global_status", False)
        radius = attack["radius"] if attack["shape"] == "CIRCLE" else 0
        targets = []
        for unit_id, unit in self.units.items():
            if (decoy_swap or attack["target"] == "NONE" or unit["hp"] <= 0
                    or ((swap or global_status) and unit_id == self.active)
                    or (attack["target"] != "FOR_ALL"
                        and (unit["seat"] == seat) != (attack["target"] == "FOR_FRIEND"))):
                continue
            tx, ty = self.xy(unit["cell"])
            if terrain == "ice_tomb":
                if unit["cell"] in self.frozen:
                    targets.append(unit_id)
            elif global_status or rewind == "all" or (unit["cell"] in footprint if terrain in {"fire_front5", "ice_line", "fire_line"}
                                   else abs(tx - cx) + abs(ty - cy) <= radius):
                targets.append(unit_id)
        simple_shape = attack["shape"] in {"POINT", "CIRCLE"}
        needs_recipient = (attack.get("mimic_copy") or attack.get("secondary") == "move"
                           or attack.get("impact") in {"SWAP_POSITION", "TURN_ORDER", "EXTRA_SERIES", "BULWARK"})
        if needs_recipient and not targets:
            raise ValueError("技能结算缺少可同步的目标单位")
        if (not self.host_actions and simple_shape and attack["target"] != "NONE" and not targets
                and terrain in {None, "", "fire_point"}):
            raise ValueError("原版招式范围内没有目标")
        if key == "BATTLE_ABILITY_ANGRY_SKY" and not targets:
            raise ValueError("怒天需要选择一个存活的敌军目标")
        if attack.get("self_series"):
            if cell != actor["cell"] or targets != [self.active]:
                raise ValueError("此技能只能对自身施加")
        elif attack.get("impact") in {"EXTRA_SERIES", "BULWARK"} and self.active in targets:
            raise ValueError("此技能暂时只支持施加给队友")
        if not self.host_actions and (simple_shape or terrain in {"fire_front5", "ice_line", "fire_line", "ice_wall"}):
            ax, ay = self.xy(actor["cell"])
            distance = abs(ax - cx) + abs(ay - cy)
            height = self.board[cell] - self.board[actor["cell"]]
            reach = stats["native_moves"].get("basic", attack) if attack["weapon_range"] else attack
            if not reach["minimum"] <= distance <= reach["maximum"] or not -attack["drop"] <= height <= attack["rise"]:
                raise ValueError("原版招式目标超出射程")
        attack = dict(attack, mimic_key=key)
        if self.mimic_enabled:
            if attack.get("mimic_copy"):
                source = targets[0]
                skill = self.mimic_history.get(source)
                attack["mimic_offer"] = (source, skill if self.can_copy(source, skill) else None)
        remaining = max(0, self.deadline - self.clock())
        self.native_pending = (seat, self.active, targets, attack, remaining, cell, destination)
        if self.host_actions and (seat == 2 or replay_on_host):
            self.remote_order = {"skill": key, "cell": cell}
            if destination:
                self.remote_order["destination"] = destination
        self.deadline = self.clock() + self.native_seconds
        self.record("等待行动端完成原版攻击")

    @staticmethod
    def split_effect_receipts(report):
        report, _, buffs = report.partition("@V:")
        report, _, statuses = report.partition("@S:")
        return report, statuses, buffs

    def read_status_receipt(self, receipt, units, actor=None, effect=None, targets=()):
        if not self.status_bridge:
            if receipt:
                raise ValueError("此对局未开启异常状态同步")
            return {}
        living = {key for key, unit in units.items() if unit["hp"] > 0}
        if receipt.startswith("X;"):
            return self.read_exact_status_receipt(receipt[2:], living)
        if effect in (set(STATUS_ROW_KIND.keys()) | set(STATUS_ROW_KIND.values())) - {"P", "B", "S"} or any(
            effects.keys() - {"P", "B", "S"} or effects.get("P", ())[3:] == ("M",)
            for effects in self.statuses.values()
        ):
            raise ValueError("此异常状态需要精确回报")
        snapshot = {}
        entries = [] if receipt == "-" else receipt.split(";")
        for entry in entries:
            row = STATUS_UNIT.fullmatch(entry)
            if row is None or row[1] not in living or row[1] in snapshot:
                raise ValueError("原版异常状态回报无效")
            key = row[1]
            effects = {}
            for kind, raw_turns in zip(("P", "B", "S"), row.groups()[1:]):
                turns = int(raw_turns)
                previous = self.statuses.get(key, {}).get(kind)
                if not turns:
                    continue
                if kind == STATUS_KIND.get(effect) and key in targets and (previous is None or turns > previous[0]):
                    effects[kind] = (turns, actor, effect)
                elif previous and turns <= previous[0]:
                    effects[kind] = (turns, previous[1], previous[2])
                else:
                    raise ValueError("异常状态来源不在当前结算中")
            snapshot[key] = effects
        if snapshot.keys() != living:
            raise ValueError("原版异常状态回报缺少存活单位")
        return snapshot

    def read_exact_status_receipt(self, receipt, living):
        snapshot = {}
        for entry in ([] if receipt == "-" else receipt.split(";")):
            key, separator, payload = entry.partition(":")
            if not separator or key not in living or key in snapshot:
                raise ValueError("原版异常状态单位回报无效")
            effects = {}
            for record in ([] if payload == "-" else payload.split("-")):
                fields = EXACT_STATUS.fullmatch(record)
                if fields is None:
                    raise ValueError("原版异常状态记录无效")
                kind, turns, row, origin, source_id = fields.groups()
                source = "-" if source_id == "00" else "-".join(source_id)
                if (kind in effects or STATUS_ROW_KIND[row] != kind or (origin != "0" and STATUS_ORIGIN_KIND[origin] != kind)
                        or (kind != "c" and len(turns) != 1)
                        or (kind == "c" and (origin not in {"e", "h"} or source not in living or source == key))
                        or (kind == "d" and (origin != "0" or int(turns) > 2))
                        or (kind in COUNTED_STATUS_KINDS and turns != "1")
                        or (row in {"W", "c", "q", "i"} and (turns != "1" or origin != "0" and (row, origin) != ("W", "a")))
                        or (origin == "a" and row != "W")
                        or (source != "-" and source not in self.units)):
                    raise ValueError("原版异常状态行或来源无效")
                effects[kind] = (int(turns), source, origin, row)
            snapshot[key] = effects
        if snapshot.keys() != living:
            raise ValueError("原版异常状态回报缺少存活单位")
        protected_by = {}
        for key, effects in snapshot.items():
            if cover := effects.get("c"):
                caster = cover[1]
                master = snapshot[caster].get("d")
                if caster in protected_by or not master or master[1] != key:
                    raise ValueError("原版掩护回报缺少唯一配对")
                protected_by[caster] = key
        if set(protected_by) != {key for key, effects in snapshot.items() if "d" in effects}:
            raise ValueError("原版掩护来源缺少受保护单位")
        return snapshot

    def read_buff_receipt(self, receipt, units):
        if not self.buff_read:
            if receipt:
                raise ValueError("此对局未开启原版增益同步")
            return {}
        living = {key for key, unit in units.items() if unit["hp"] > 0}
        records = {}
        for entry in ([] if receipt == "-" else receipt.split(";")):
            row = BUFF_UNIT.fullmatch(entry)
            if row is None or row[1] not in living or row[1] in records:
                raise ValueError("原版增益回报无效")
            records[row[1]] = row[2]
        if records.keys() != living:
            raise ValueError("原版增益回报缺少存活单位")
        return records

    def split_fire_expiry(self, report):
        report, separator, cells = report.partition("@F:")
        if not separator:
            return report, set()
        expired = cells.split(";")
        if not self.terrain_bridge or len(set(expired)) != len(expired) or not set(expired) <= self.burning:
            raise ValueError("原版熄火回报无效")
        return report, set(expired)

    def split_reactions(self, report, footprint=()):
        report, separator, payload = report.partition("@R:")
        changes = {"I": set(), "W": set(), "D": set(), "N": set()}
        if separator:
            for entry in payload.split(";"):
                kind, cell = entry[:1], entry[1:]
                if not self.terrain_bridge or kind not in changes or cell in changes[kind]:
                    raise ValueError("原版地形反应回报无效")
                changes[kind].add(cell)
        if (not changes["I"] <= self.frozen
                or not changes["W"] <= (self.board.keys() if self.rain_sync
                                        else set(footprint) | self.frozen | self.burning)
                or not changes["D"] <= self.puddles | self.snow_melt.keys()
                or not changes["N"] <= set(footprint) - self.cleared_snow
                or changes["W"] & changes["D"]):
            raise ValueError("原版地形反应与当前战场不一致")
        return report, changes

    def apply_reactions(self, changes):
        self.frozen.difference_update(changes["I"])
        self.thawed.update(changes["I"])
        self.puddles.difference_update(changes["D"])
        self.puddles.update(changes["W"])
        self.drained.difference_update(changes["W"])
        self.drained.update(changes["D"])
        self.cleared_snow.update(changes["N"])
        for cell in changes["D"]:
            self.snow_melt.pop(cell, None)

    def apply_native_state(self, units, statuses, buffs, expired_fire, reactions):
        self.units.update(units)
        self.statuses = statuses
        self.buff_durations = buffs
        self.burning.difference_update(expired_fire)
        self.expired_fire.update(expired_fire)
        self.apply_reactions(reactions)

    def read_charge_receipt(self, receipt, units, *, handoff=False, registration=None):
        charges = self.charges.copy()
        events = []
        registered = False
        for entry in receipt.split(";") if receipt else ():
            start = re.fullmatch(r"S([12]-[1-9])", entry)
            if start:
                if not registration or registered or start[1] != registration[0] or start[1] in charges:
                    raise ValueError("原版蓄力登记回报无效")
                actor, skill, cell, *source = registration
                charges[actor] = (self.revision + 1, skill, cell, *source)
                events.append(("S", actor, *charges[actor][:3]))
                registered = True
                continue
            result = re.fullmatch(r"([RC])([12]-[1-9]):([1-9][0-9]*)", entry)
            if not result or (result[1] == "R" and not handoff):
                raise ValueError("原版蓄力结果回报无效")
            outcome, actor, revision = result.groups()
            charge = charges.pop(actor, None)
            if charge is None or str(charge[0]) != revision:
                raise ValueError("原版蓄力结果不匹配登记")
            events.append((outcome, actor, *charge[:3]))
        if registration and not registered:
            raise ValueError("原版技能缺少蓄力登记回报")
        # A defeated unit cannot retain a scheduled action, including at battle end.
        for actor, charge in tuple(charges.items()):
            if units[actor]["hp"] <= 0:
                del charges[actor]
                events.append(("C", actor, *charge[:3]))
        return charges, events

    def charged_fire_footprint(self, receipt):
        footprint = set()
        for entry in receipt.split(";"):
            release = re.fullmatch(r"R([12]-[1-9]):([1-9][0-9]*)", entry)
            if not release:
                continue
            actor, revision = release.groups()
            charge = self.charges.get(actor)
            if charge and str(charge[0]) == revision:
                _, skill, cell, *source = charge
                attack = (self.copied_command(source[0], skill) if source
                          else self.stats[actor]["native_moves"][skill])
                if attack.get("terrain") in FIRE_TERRAIN:
                    footprint.update(self.terrain_footprint(attack, self.units[actor]["cell"], cell))
        return footprint

    def apply_charge_receipt(self, charges, events):
        self.charges = charges
        self.charge_events = (self.charge_events + [(self.revision + 1, *event) for event in events])[-36:]

    def split_wind_receipt(self, report):
        report, separator, wind = report.partition("@WN:")
        if bool(separator) != self.wind_sync or (separator and wind not in {"0", "1", "2", "3"}):
            raise ValueError("原版风力回报无效")
        return report, int(wind) if separator else None

    def split_weather_receipt(self, report):
        report, separator, weather = report.partition("@WX:")
        if bool(separator) != self.rain_sync or (separator and (len(weather) != 1 or weather not in "0123456")):
            raise ValueError("原版天气回报无效")
        return report, int(weather) if separator else None

    def abort_native(self, reason):
        seat, actor, _, attack, _, cell, _ = self.native_pending
        skill = attack.get("mimic_key", "field_move")
        self.native_pending = None
        self.remote_order = None
        self.winner = 3
        self.record(f"原版行动{reason}，本局结束 · 玩家 {seat} · {actor} {skill} {cell}")

    def finish_native(self, seat, report):
        owner, actor, targets, attack, remaining, target_cell, destination = self.native_pending
        executor = 1 if self.host_actions else owner
        if seat != executor:
            raise ValueError("只有原版执行端可提交原版结果")
        if report is None:
            self.abort_native("结果无法同步")
            return
        if not isinstance(report, str):
            raise ValueError("原版结算格式无效")
        if len(report) > MAX_NATIVE_REPORT_LENGTH:
            raise ValueError("原版结算格式无效")
        report, ct_separator, ct = report.partition("@PC:")
        report, _, parameter = report.partition("@AC:")
        report, move_separator, move_outcome = report.partition("@MV:")
        native_move = attack.get("field_move")
        if bool(move_separator) != bool(native_move) or (native_move and move_outcome not in {"arrived", "trap", "interrupt"}):
            raise ValueError("原版移动结算格式无效")
        attack_clip = None
        if (parameter in self.attack_clip_parameters and not
                (native_move or attack.get("delayed") or attack.get("mimic_source"))):
            attack_clip = (parameter, self.units[actor]["cell"])
        report, projectile_separator, sequence = report.partition("@PJ:")
        projectile = None
        # A visual receipt must never prevent an otherwise valid native settlement.
        if (projectile_separator and sequence.isascii() and sequence.isdecimal() and len(sequence) <= 4
                and not (attack.get("delayed") or native_move)
                and int(sequence) in self.projectile_sequences
                and attack.get("parameter") in self.projectile_parameters):
            projectile = (int(sequence), self.units[actor]["cell"])
        report, preview = self.split_native_preview(report)
        report, _, charge_receipt = report.partition("@CH:")
        report, mimic_separator, mimic_fields = report.partition("@MC:")
        mimic_offer = attack.get("mimic_offer")
        if bool(mimic_separator) != bool(mimic_offer):
            raise ValueError("其人之道缺少原版复制回报")
        if mimic_offer and mimic_fields != "-":
            if not mimic_offer[1] or mimic_fields != ":".join(mimic_offer):
                raise ValueError("原版复制技能或来源与待结算记录不符")
        report, funds_separator, funds_fields = report.partition("@G:")
        funds_cost = attack.get("funds_cost", 0)
        if funds_cost:
            current_funds = self.battle_funds[owner]
            funds = FUNDS_RECEIPT.fullmatch(funds_fields)
            if not funds or tuple(map(int, funds.groups())) != (owner, current_funds, current_funds - funds_cost):
                raise ValueError("原版金币消耗与施术席位战斗余额不符")
        elif funds_separator:
            raise ValueError("此招式没有金币消耗回报")
        report, item_separator, item_fields = report.partition("@I:")
        cost = attack.get("item_cost")
        if cost:
            item = cost["item"]
            current = self.inventory[owner][item]
            receipt = ITEM_RECEIPT.fullmatch(item_fields)
            if (receipt is None or receipt[1] != item
                    or int(receipt[2]) != current or int(receipt[3]) != current - cost["count"]):
                raise ValueError("原版道具消耗与战斗库存不符")
        elif item_separator:
            raise ValueError("此招式没有道具消耗回报")
        report, object_rows = split_object_receipt(report, self.field_objects is not None)
        report, statuses, buffs = self.split_effect_receipts(report)
        report, weather = self.split_weather_receipt(report)
        report, wind = self.split_wind_receipt(report)
        if attack.get("wind") and wind != 2:
            raise ValueError("暴风仪式缺少暴风回报")
        if attack.get("rain") and weather != 3:
            raise ValueError("祈雨仪式缺少暴雨回报")
        effect = None if attack.get("delayed") else attack.get("terrain")
        footprint = self.terrain_footprint(attack, self.units[actor]["cell"], target_cell) if effect and effect != "ice_tomb" else set()
        report, reactions = self.split_reactions(report, footprint)
        if effect == "ice_tomb" and not reactions["I"] <= {self.units[key]["cell"] for key in targets}:
            raise ValueError("冰棺回报消除了非敌军所在的冰格")
        report, expired_fire = self.split_fire_expiry(report)
        facing, separator, units = report.partition("@")
        if not separator or facing not in FACINGS | {"none"}:
            raise ValueError("原版结算格式无效")
        units, terrain_separator, terrain = units.partition("@")
        terrain, melt_separator, melted = terrain.partition("@")
        terrain_cells = set()
        melted_cells = set()
        if melt_separator:
            if effect not in FIRE_TERRAIN or not self.terrain_bridge:
                raise ValueError("此招式没有融雪回报")
            for cell in melted.split(";"):
                if cell in melted_cells:
                    raise ValueError("融雪回报出现无效格")
                if cell not in footprint:
                    raise ValueError("融雪回报超出选中区域")
                melted_cells.add(cell)
        if attack.get("terrain") == "ice":
            if not terrain_separator or terrain not in {"ice", "dry"}:
                raise ValueError("Ice Arrow 缺少原版格状态")
            if terrain == "dry" and target_cell in self.frozen - reactions["I"]:
                raise ValueError("冰面发生实验模式尚未支持的消退")
            if terrain == "ice":
                terrain_cells.add(target_cell)
        elif effect in {"ice_area", "ice_line", "ice_wall"} or effect in FIRE_TERRAIN:
            if not terrain_separator:
                raise ValueError("缺少原版范围地形回报")
            cells = [] if terrain == "dry" else terrain.split(";")
            for cell in cells:
                if cell in terrain_cells:
                    raise ValueError("地形回报出现无效格")
                if cell not in footprint:
                    raise ValueError("地形回报超出选中区域")
                terrain_cells.add(cell)
            known = self.burning if effect in FIRE_TERRAIN else self.frozen
            if effect in FIRE_TERRAIN and terrain_cells & expired_fire:
                raise ValueError("同一格不能同时燃烧和熄灭")
            if (known & footprint) - terrain_cells - (expired_fire if effect in FIRE_TERRAIN else reactions["I"]):
                raise ValueError("地形发生实验模式尚未支持的消退")
        elif terrain_separator:
            raise ValueError("此招式没有地形回报")
        remaining_fire = self.burning - expired_fire
        remaining_ice = self.frozen - reactions["I"]
        if effect in FIRE_TERRAIN:
            remaining_fire |= terrain_cells
        else:
            remaining_ice |= terrain_cells
        remaining_water = (self.puddles | self.snow_melt.keys() | reactions["W"] | melted_cells) - reactions["D"]
        if remaining_fire & remaining_ice or (remaining_ice | remaining_fire) & remaining_water:
            raise ValueError("原版地形反应结果重叠")
        alive = {key for key, unit in self.units.items() if unit["hp"] > 0}
        updated, occupied = {}, set()
        changed_units = set()
        affected = dict.fromkeys(targets, 0)
        tp_changes = {}
        for entry in units.split(";"):
            data = NATIVE_UNIT.fullmatch(entry)
            if not data or data[1] not in alive or data[1] in updated or int(data[2]) == 0:
                raise ValueError("原版结算的单位记录无效")
            key, _, _, _, _, cell, direction = data.groups()
            before_hp, after_hp, before_tp, after_tp = map(int, data.groups()[1:5])
            unit = self.units[key]
            max_tp = self.stats[key]["max_tp"]
            if before_tp > max_tp or after_tp > max_tp or (not self.host_actions and cell not in self.board):
                raise ValueError("原版结算的 TP 或坐标无效")
            if (effect == "ice_wall" or funds_cost or attack.get("field_object") or attack.get("wind")
                    or attack.get("rain") or attack.get("stock_item")) and key == actor and before_tp - after_tp != attack["tp"]:
                raise ValueError("原版技能回报的 TP 消耗不符")
            spends_all_tp = attack.get("all_tp") and key == actor
            if spends_all_tp and (before_tp < 1 or after_tp != 0):
                raise ValueError("原版技能未完整交付施术者的 TP")
            if self.host_actions and attack.get("overheal") and key in targets:
                # The host's native result supplies the actual excess, including any native cap.
                hp = after_hp
            else:
                hp_limit = max(unit["max_hp"], unit["hp"])
                hp = min(hp_limit, max(1, unit["hp"] + after_hp - before_hp)) if after_hp else 0
            if hp and (cell in occupied or direction == "none"):
                raise ValueError("原版结算的落点或朝向无效")
            if hp:
                occupied.add(cell)
            tp = 0 if spends_all_tp else min(max_tp, max(0, unit["tp"] + after_tp - before_tp))
            updated[key] = dict(unit, hp=hp, tp=tp, cell=cell,
                                facing=direction if direction in FACINGS else unit["facing"])
            if hp != unit["hp"] or tp != unit["tp"] and key != actor or cell != unit["cell"]:
                affected[key] = hp - unit["hp"]
                changed_units.add(key)
            if key != actor and tp != unit["tp"]:
                tp_changes[key] = int(tp - unit["tp"])
        if updated.keys() != alive:
            raise ValueError("原版结算缺少存活单位")
        if native_move and move_outcome == "arrived" and updated[actor]["cell"] != target_cell:
            raise ValueError("原版移动未抵达预约格")
        if native_move and destination and move_outcome == "arrived" and updated[actor]["facing"] != destination:
            raise ValueError("原版待机朝向与已提交的方向不一致")
        preview = self.live_native_preview(preview, self.units | updated)
        objects = read_objects(object_rows, self.units | updated, self.board)
        if effect == "ice_wall":
            created = [obj for key, obj in objects.items() if key not in self.field_objects]
            if (not created or any(obj.kind != "wall" or obj.template != "UNIT_MASTER_OBJ_ICE_ROCK"
                                   or obj.source != actor or obj.cell not in footprint or not 1 <= obj.hp <= 50
                                   or obj.turns != 0 for obj in created)):
                raise ValueError("冰墙技能缺少有效的原版机关回报")
        field_kind, field_template = attack.get("field_object"), attack.get("field_template")
        if field_template:
            created = [(key, obj) for key, obj in objects.items() if key not in self.field_objects and obj.kind == field_kind]
            if (len(created) != 1 or created[0][1].source != actor or created[0][1].template != field_template
                    or (field_kind == "ladder" and (created[0][1].cell != self.units[actor]["cell"]
                                                   or created[0][1].endpoint != target_cell))
                    or (field_kind == "trap" and (created[0][1].cell != target_cell
                                                 or destination and f"d{created[0][1].facing}" != destination))
                    or (field_kind == "turret" and (created[0][1].cell != target_cell
                                                    or sum(obj.kind == "turret" for obj in objects.values()) != 1))):
                raise ValueError("场地技能缺少有效的原版登记回报")
        elif field_kind == "decoy_spawn":
            decoys = [(key, obj) for key, obj in objects.items() if obj.kind == "decoy"]
            if (len(decoys) != 1 or decoys[0][0] in self.field_objects
                    or decoys[0][1].source != actor or decoys[0][1].cell != target_cell):
                raise ValueError("诱饵技能缺少有效的原版生成回报")
        elif field_kind == "decoy_swap":
            prior = next((key for key, obj in self.field_objects.items() if obj.kind == "decoy"), None)
            decoy = objects.get(prior)
            if (not decoy or decoy.kind != "decoy" or decoy.source != actor
                    or decoy.cell != self.units[actor]["cell"] or updated[actor]["cell"] != target_cell):
                raise ValueError("原版结算没有交换施术者与诱饵的位置")
        if attack.get("rewind") and (not statuses.startswith("X;")
                                     or any(unit["hp"] <= 0 for unit in updated.values())):
            raise ValueError("回溯缺少完整存活单位及精确状态回报")
        status_snapshot = self.read_status_receipt(statuses, updated, actor, attack.get("status"), targets)
        buff_snapshot = self.read_buff_receipt(buffs, updated)
        registration = None
        if attack.get("delayed"):
            registration = (actor, attack["charge_skill"], target_cell)
            if source := attack.get("mimic_source"):
                registration += (source,)
        charges, charge_events = self.read_charge_receipt(charge_receipt, self.units | updated, registration=registration)
        if ct_separator:
            if charges or not self.engine_order or not updated[actor]["hp"]:
                ct = ""
            else:
                ct = self.read_native_ct(ct, self.units | updated)
        if attack.get("secondary") == "move" and updated[targets[0]]["hp"] > 0 and updated[targets[0]]["cell"] != destination:
            raise ValueError("原版结算的落点与已提交的第二落点不一致")
        if attack.get("self_landing") and updated[actor]["hp"] > 0 and updated[actor]["cell"] != target_cell:
            raise ValueError("原版结算的落点与已提交的位移目标不一致")
        if attack.get("impact") == "SWAP_POSITION":
            target = targets[0]
            if updated[actor]["cell"] != self.units[target]["cell"] or updated[target]["cell"] != self.units[actor]["cell"]:
                raise ValueError("原版结算没有交换双方位置")
        priority_unit = None
        if attack.get("impact") == "TURN_ORDER":
            target = targets[0]
            if updated[target]["hp"] > 0:
                priority_unit = target
                # Pull the next already scheduled occurrence forward, even across a round boundary.
                if not self.engine_order:
                    if target not in self.upcoming:
                        self.upcoming.extend(key for key in self.order if self.units[key]["hp"] > 0)
                    self.upcoming.remove(target)
                    self.upcoming.appendleft(target)
        elif attack.get("impact") == "EXTRA_SERIES" and updated[targets[0]]["hp"] > 0:
            self.extra_series.add(targets[0])
        elif attack.get("impact") == "BULWARK" and not self.buff_read and updated[targets[0]]["hp"] > 0:
            self.bulwark[targets[0]] = {"cast": self.revision + 1, "turns": attack["buff_turns"]}
        status_rows = {}
        buff_targets = set()
        if not native_move and not attack.get("delayed"):
            for key, effects in status_snapshot.items():
                previous = self.statuses.get(key, {})
                added = []
                for kind, status_effect in effects.items():
                    old = previous.get(kind)
                    if not old or status_effect[0] > old[0] or status_effect[1:] != old[1:]:
                        added.append(status_effect[3] if len(status_effect) == 4 else kind)
                if added:
                    status_rows[key] = "".join(sorted(added))
            for key, durations in buff_snapshot.items():
                if durations != self.buff_durations.get(key, "0" * len(BUFF_IDS)):
                    buff_targets.add(key)
        clean_move = (
            native_move and move_outcome == "arrived"
            and updated[actor]["hp"] > 0
            and all(unit == (dict(self.units[key], cell=target_cell, facing=unit["facing"])
                             if key == actor else self.units[key]) for key, unit in updated.items())
            and status_snapshot == self.statuses and buff_snapshot == self.buff_durations
            and objects == (self.field_objects or {}) and not expired_fire and not any(reactions.values())
            and wind == self.wind and weather == self.weather and not charge_events
        )
        undo_origin = None
        if (clean_move and not destination and not self.acted
                and not any(obj.kind in {"trap", "ladder", "turret"} for obj in objects.values())):
            undo_origin = (self.units[actor]["cell"], self.units[actor]["facing"])
        self.apply_native_state(updated, status_snapshot, buff_snapshot, expired_fire, reactions)
        if self.mimic_enabled and not native_move:
            command = attack.get("mimic_key")
            if not attack.get("mimic_source") and self.can_copy(actor, command):
                self.mimic_history[actor] = command
            elif command != "basic":
                self.mimic_history.pop(actor, None)
            if mimic_offer and mimic_fields != "-":
                self.mimic_copies[actor] = mimic_offer
                self.mimic_history.pop(mimic_offer[0], None)
            elif attack.get("mimic_source"):
                self.mimic_copies.pop(actor, None)
        self.wind = wind
        self.weather = weather
        self.apply_charge_receipt(charges, charge_events)
        if preview is not None:
            self.native_preview = preview
        if not clean_move:
            self.native_ct = ""
            self.pre_turn_ct = ct
            self.pre_turn_ct_revision = self.revision + 1
        if self.field_objects is not None:
            self.field_objects = objects
        if cost:
            self.inventory[owner][item] = current - cost["count"]
        if funds_cost:
            self.battle_funds[owner] = current_funds - funds_cost
        for key in tuple(self.bulwark):
            if self.units[key]["hp"] == 0:
                del self.bulwark[key]
        terrain_state = self.burning if effect in FIRE_TERRAIN else self.frozen
        terrain_state.update(terrain_cells)
        if effect in FIRE_TERRAIN:
            self.expired_fire.difference_update(terrain_cells)
        else:
            self.thawed.difference_update(terrain_cells)
        self.snow_melt.update(dict.fromkeys(melted_cells, self.revision + 1))
        self.native_pending = None
        self.remote_order = None
        self.move_origin = undo_origin
        if native_move:
            self.moved = True
            if move_outcome == "trap":
                self.acted = True
                self.actions_left = 0
            self.record(f"原版移动结算 · 玩家 {owner}")
        else:
            self.acted = True
            if attack.get("stock_item"):
                self.double_item_pending = attack["double_first"]
                if not self.double_item_pending:
                    self.actions_left -= 1
            elif attack.get("continues"):
                self.free_action_used = True
            else:
                self.actions_left -= 1
            self.record(f"原版结算 · 玩家 {owner}")
            if not attack.get("delayed"):
                self.record_impact(actor, attack, affected, attack["mimic_key"], target_cell, native_seat=executor,
                                   facing=facing if facing in FACINGS else None, tp_changes=tp_changes,
                                   priority_unit=priority_unit, status_rows=status_rows, buff_targets=buff_targets,
                                   ground=bool(terrain_cells or melted_cells or any(reactions.values()) or field_kind
                                               or attack.get("field_template")), changed_units=changed_units,
                                   projectile=projectile, attack_clip=attack_clip)
        sides = {unit["seat"] for unit in self.units.values() if unit["hp"] > 0}
        if len(sides) <= 1:
            self.winner = next(iter(sides), 3)
            self.record("双方全灭，平局" if self.winner == 3 else f"玩家 {self.winner} 获胜")
        elif attack.get("delayed"):
            self.moved = True
            self.finish_turn()
        elif native_move and (destination or move_outcome != "arrived"):
            self.finish_turn()
        elif self.units[actor]["hp"] > 0 and (self.actions_left > 0 or not self.moved):
            self.deadline = self.clock() + remaining
            followup = attack.get("followup")
            if followup:
                self.move_origin = None
                try:
                    self.begin_native(owner, followup, replay_on_host=True)
                except ValueError as exc:
                    self.record(f"原版移动已结算，后续技能未执行 · {exc}")
        else:
            self.finish_turn()

    def commit_move(self, target, facing):
        unit = self.units[self.active]
        self.move_origin = (unit["cell"], unit["facing"])
        unit["cell"] = target
        self.moved = True
        self.record(f'{unit["name"]} 移动 {self.move_origin[0]} → {target}')
        if facing:
            unit["facing"] = facing
            self.record(f'{unit["name"]} 待机')
            self.finish_turn()

    def command(self, seat, data):
        self.tick()
        if not isinstance(data, dict) or type(data.get("revision")) is not int:
            raise ValueError("指令缺少版本号")
        action = data.get("action")
        target = data.get("target")
        # Both players can confirm the same lobby snapshot before either sees the other ready.
        simultaneous_ready = action == "ready" and self.active is None and self.schedule is None and (
            data["revision"] == 0 and self.revision == 1 and len(self.ready) == 1)
        if data["revision"] != self.revision and not simultaneous_ready:
            raise ValueError("状态已经更新，请重试")
        if self.winner is not None:
            raise ValueError("比赛已结束")
        if self.schedule is not None:
            if action != "engine_next" or seat != 1:
                raise ValueError("等待主机引擎同步行动单位")
            self.accept_engine_turn(target)
            return
        if self.native_pending:
            if action == "native_reject":
                owner, _, _, _, remaining, _, _ = self.native_pending
                if seat != (1 if self.host_actions else owner):
                    raise ValueError("只有原版执行端可撤回未执行的技能")
                self.native_pending = self.remote_order = None
                self.deadline = self.clock() + remaining
                self.record("主机原版未确认行动，请重新选择")
                return
            if action not in ("native_result", "native_abort"):
                raise ValueError("原版攻击正在执行")
            self.finish_native(seat, target if action == "native_result" else None)
            return
        if action in ("native_result", "native_abort", "native_reject"):
            raise ValueError("没有待结算的原版攻击")
        if action == "ready" and self.active is None:
            if seat in self.ready:
                return
            self.ready.add(seat)
            if len(self.ready) == 2:
                if self.engine_order:
                    self.await_engine(-1)
                else:
                    self.begin_turn(self.order[0])
            else:
                self.record(f"玩家 {seat} 已准备")
            return
        if action == "withdraw" and self.active:
            self.winner = 3 - seat
            self.record(f"玩家 {seat} 撤退")
            return
        if not self.active or self.units[self.active]["seat"] != seat:
            raise ValueError("当前是对方回合")
        unit = self.units[self.active]
        if action == "native_begin" and self.native:
            if not isinstance(target, str):
                raise ValueError("原版攻击目标无效")
            self.begin_native(seat, target)
            return
        if action == "end_double_item" and self.double_item_pending:
            self.double_item_pending = False
            self.actions_left -= 1
            self.record("结束双重道具")
            if self.moved and self.actions_left == 0:
                self.finish_turn()
            return
        if self.double_item_pending and action != "wait":
            raise ValueError("请先完成第二件道具的选择")
        if action == "undo_move":
            if not self.moved or self.move_origin is None:
                raise ValueError("没有可撤销的移动")
            origin, facing = self.move_origin
            previous = unit["cell"]
            unit["cell"], unit["facing"] = origin, facing
            self.moved = False
            self.move_origin = None
            self.record(f'{unit["name"]} 撤销移动 {previous} → {origin}')
            return
        if action in ("move", "move_wait", "move_cast"):
            facing = None
            followup = None
            if action == "move_cast":
                if not self.host_actions or not isinstance(target, str):
                    raise ValueError("当前无法在移动后施放原版技能")
                target, _, followup = target.partition("@")
                if not re.fullmatch(r"[A-Za-z0-9_]+@\d{1,3}:\d{1,3}(?:@(?:\d{1,3}:\d{1,3}|d[0-7]))?", followup):
                    raise ValueError("移动后的原版攻击格式无效")
                self.check_native_action_budget(self.native_command(followup.split("@", 1)[0]))
            if action == "move_wait" and isinstance(target, str) and "@" in target:
                target, facing = target.split("@", 1)
                if facing not in FACINGS:
                    raise ValueError("无效朝向")
            if self.moved:
                raise ValueError("本回合已移动")
            if not self.valid_native_cell(target):
                raise ValueError("移动坐标格式无效")
            if self.host_actions:
                if action == "move_wait" and facing is None:
                    facing = unit["facing"]
                remaining = max(0, self.deadline - self.clock())
                self.native_pending = (seat, self.active, [], {"field_move": True, "followup": followup},
                                       remaining, target, facing)
                self.remote_order = {"skill": "field_move", "cell": target, "destination": facing}
                self.deadline = self.clock() + self.native_seconds
                self.record("等待主机完成原版移动")
                return
            if target not in self.reachable():
                raise ValueError("目标格不可到达")
            self.commit_move(target, (facing or unit["facing"]) if action == "move_wait" else None)
            return
        if action == "cast" and self.original:
            if self.native and isinstance(target, str):
                key = target.split("@", 1)[0]
                if key in self.stats[self.active]["native_moves"]:
                    raise ValueError("本房间的该招式必须提交原版结算")
                raise ValueError("此招式影响尚未同步的状态，在原版实验中禁用")
            self.cast(target)
        elif action in ("attack", "skill") and not self.original:
            enemy = self.units.get(target) if isinstance(target, str) else None
            if not enemy or enemy["hp"] <= 0 or enemy["seat"] == seat:
                raise ValueError("请选择存活的敌方单位")
            distance = sum(abs(a - b) for a, b in zip(self.xy(unit["cell"]), self.xy(enemy["cell"])))
            skill = action == "skill"
            if distance > unit["range"] + int(skill) or abs(self.board[unit["cell"]] - self.board[enemy["cell"]]) > 4:
                raise ValueError("目标超出攻击范围或高度差过大")
            if skill and (not unit["skill"] or unit["tp"] < 2):
                raise ValueError("该单位无法施放技能或 TP 不足")
            if skill:
                unit["tp"] -= 2
            damage = unit["power"] + (18 if skill else 0)
            enemy["hp"] = max(0, enemy["hp"] - damage)
            self.record(f'{unit["name"]} {"施放技能" if skill else "攻击"} {enemy["name"]}，造成 {damage} 点伤害')
            if not any(u["hp"] > 0 and u["seat"] != seat for u in self.units.values()):
                self.winner = seat
                self.record(f"玩家 {seat} 获胜")
                return
        elif action == "wait":
            self.double_item_pending = False
            if target is not None:
                if not isinstance(target, str) or target not in FACINGS:
                    raise ValueError("无效朝向")
                unit["facing"] = target
            self.record(f'{unit["name"]} 待机')
        else:
            raise ValueError("未知指令")
        self.finish_turn()


class MatchServer(ThreadingHTTPServer):
    def __init__(self, address, handler, context=None):
        self.context = context
        self.connections = BoundedSemaphore(16)
        super().__init__(address, handler)

    def process_request(self, request, address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.connections.release()
            raise

    def process_request_thread(self, request, address):
        try:
            request.settimeout(4)
            if self.context is not None:
                try:
                    request = self.context.wrap_socket(request, server_side=True)
                except OSError:
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, address)
        finally:
            self.connections.release()


def serve(match, port, listen="127.0.0.1", context=None, private=False,
          state_lock=None, stop=None):
    state_lock = state_lock or Lock()
    page = (HERE / "sync_match.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, data, kind="application/json; charset=utf-8"):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def session(self):
            header = self.headers.get("Authorization", "")
            return match.seat(header.removeprefix("Bearer ") if header.startswith("Bearer ") else "")

        def do_GET(self):
            if self.path == "/":
                self.reply(200, page, "text/html; charset=utf-8")
            elif self.path == "/state":
                try:
                    with state_lock:
                        view = json.dumps(match.view(self.session()), ensure_ascii=False).encode()
                    self.reply(200, view)
                except PermissionError as error:
                    self.reply(401, {"error": str(error)})
                except OSError as error:
                    self.reply(503, {"error": str(error)})
            else:
                self.reply(404, {"error": "页面不存在"})

        def do_POST(self):
            self.connection.settimeout(3)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= MAX_NATIVE_REPORT_LENGTH + 256:
                    raise ValueError("请求大小无效")
                data = json.loads(self.rfile.read(length))
                if self.path == "/join" and isinstance(data, dict) and isinstance(data.get("code"), str):
                    with state_lock:
                        token, seat = match.join(data["code"].strip(), allow_shared=not private)
                    self.reply(200, {"token": token, "seat": seat})
                elif self.path == "/action":
                    with state_lock:
                        seat = self.session()
                        match.command(seat, data)
                        view = json.dumps(match.view(seat), ensure_ascii=False).encode()
                    self.reply(200, view)
                else:
                    self.reply(404, {"error": "无效请求"})
            except PermissionError as error:
                self.reply(401, {"error": str(error)})
            except ValueError as error:
                self.reply(400, {"error": str(error)})
            except OSError as error:
                self.reply(503, {"error": str(error)})

    with MatchServer((listen, port), Handler, context) as server:
        server.timeout = 0.25
        scheme = "https" if context else "http"
        address = f"{scheme}://{listen}:{server.server_port}/"
        print(address if private else f"{address}  {match.code}", flush=True)
        for seat, invite in match.invites.items():
            print(f"Player {seat}: {invite}", flush=True)
        while stop is None or not stop.is_set():
            server.handle_request()
            with state_lock:
                match.tick()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("match", type=Path)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--seconds", type=int, default=60, choices=range(10, 301), metavar="10-300")
    parser.add_argument("--listen", default="127.0.0.1", help="IPv4 interface for the HTTPS listener")
    parser.add_argument("--cert", type=Path, help="PEM certificate chain")
    parser.add_argument("--key", type=Path, help="PEM private key")
    parser.add_argument("--private", action="store_true", help="require separate seat codes, including behind a proxy")
    args = parser.parse_args()
    try:
        address = ip_address(args.listen)
    except ValueError:
        parser.error("--listen requires an IPv4 address")
    if address.version != 4:
        parser.error("--listen requires an IPv4 address")
    if bool(args.cert) != bool(args.key) or (not address.is_loopback and not args.cert):
        parser.error("provide --cert and --key together; both are required for non-loopback bind")
    context = None
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key)
    rules = json.loads((HERE / "deployment.json").read_text(encoding="utf-8"))
    setup = json.loads(args.match.read_text(encoding="utf-8"))
    try:
        serve(Match(rules, setup, args.seconds), args.port, str(address), context,
              private=args.private or not address.is_loopback)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
