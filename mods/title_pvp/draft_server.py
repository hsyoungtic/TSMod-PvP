"""Two-seat web draft for the title PvP deployment rules.

Unit auction (sealed bids), item auction, then deployment. The room is the
single authority; browsers only submit proposals. Export uses the same
``version/map/teams`` document as ``planner.py`` and passes
``match_rules.validate_match`` unchanged, so battle code does not need to know
about the draft.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from ipaddress import ip_address
import json
import math
from pathlib import Path
import random
import secrets
import ssl
from threading import BoundedSemaphore, Lock
import time
import zipfile

from match_rules import DIRECTIONS, game_profile, validate_match

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_FACING = {1: "east", 2: "west"}
DEFAULT_ITEMS = {
    "potion": {"name": "回复药", "price": 300, "note": "战斗中回复少量 HP"},
    "hi_potion": {"name": "上等回复药", "price": 600, "note": "战斗中回复大量 HP"},
    "tp_tonic": {"name": "精气药", "price": 400, "note": "补充 TP"},
    "antidote": {"name": "解毒药", "price": 200, "note": "解除中毒"},
    "smoke": {"name": "烟雾弹", "price": 300, "note": "降低目标命中"},
    "bomb": {"name": "火焰弹", "price": 500, "note": "范围火焰伤害"},
}
MAX_BODY = 4096


def expand_zone(bounds):
    x0, y0, x1, y1 = bounds
    return [f"{x}:{y}" for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def normalize_rules(data):
    """Accept both a generated deployment.json and the source rules.json."""
    rules = dict(data)
    rules["version"] = int(rules.get("version", 2))
    rules["budget"] = int(rules.get("budget", 5000))
    rules["max_units"] = int(rules.get("max_units", 3))
    units = rules.get("units")
    arenas = rules.get("arenas")
    if not isinstance(units, dict) or not units:
        raise ValueError("规则缺少 units")
    if not isinstance(arenas, dict) or not arenas:
        raise ValueError("规则缺少 arenas")
    for key, unit in units.items():
        unit.setdefault("name", key)
        unit.setdefault("price", 500)
        unit.setdefault("kind", "hero" if str(key).startswith("p") else "soldier")
        unit.setdefault("level", 50)
        unit.setdefault("template", key)
        unit.setdefault("master", "UNIT_MASTER_CH_" + unit["template"])
        unit.setdefault("param", "BATTLE_UNITPARAM_CH_" + unit["template"])
        unit["price"] = int(unit["price"])
    if "maps" not in rules:
        rules["maps"] = {name: [expand_zone(zone) for zone in arena["zones"]]
                         for name, arena in arenas.items()}
    if "battlefield" not in rules:
        rules["battlefield"] = {name: {} for name in arenas}
    draft = rules.setdefault("draft", {})
    draft.setdefault("seconds", 45)
    draft.setdefault("item_slots", 2)
    draft.setdefault("items", DEFAULT_ITEMS)
    if not isinstance(draft["items"], dict) or not draft["items"]:
        draft["items"] = DEFAULT_ITEMS
    return rules


def find_catalog(path=None):
    if path:
        return Path(path)
    local = HERE / "deployment.json"
    if local.is_file():
        return local
    builds = sorted(ROOT.glob("build/title_pvp_*/deployment.json"),
                    key=lambda item: item.stat().st_mtime, reverse=True)
    if builds:
        return builds[0]
    return HERE / "rules.json"


def load_catalog(path=None):
    return normalize_rules(json.loads(find_catalog(path).read_text(encoding="utf-8")))


class Draft:
    def __init__(self, rules, seconds=None, clock=time.monotonic):
        self.rules = rules
        self.clock = clock
        self.seconds = int(seconds or rules["draft"]["seconds"])
        self.budget = int(rules["budget"])
        self.max_units = int(rules.get("draft_max_units", rules["max_units"]))
        self.item_slots = int(rules["draft"].get("item_slots", 0))
        self.rounds = self.max_units * 2
        self.random_units = 5
        self.free_units = 5
        self.random_map = False
        self.items = rules["draft"]["items"]
        self.map = next(iter(rules["maps"]))
        self.phase = "lobby"
        self.revision = 0
        self.code = secrets.token_hex(4).upper()
        self.invites = {seat: secrets.token_hex(12).upper() for seat in (1, 2)}
        self.tokens = {}
        self.players = {seat: self.new_player() for seat in (1, 2)}
        self.unit_round = 0
        self.item_round = 0
        self.nominator = None
        self.nomination = None
        self.bids = {}
        self.deadline = None
        self.owner = {}
        self.logs = []
        self.auctions = []
        self.export_dir = False
        self.random_mode = False
        self.free_mode = False

    def new_player(self):
        return dict(budget=self.budget, roster=[], items=[], ready=False)

    def record(self, event):
        self.logs = (self.logs + [event])[-40:]
        self.revision += 1

    def join(self, code, map_key=None):
        if not code.strip():
            if map_key is not None and map_key not in self.rules["maps"]:
                raise ValueError("地图不存在")
            if 1 in self.tokens:
                raise ValueError("房间已存在，请输入页面上的房间码加入")
            self.tokens[1] = secrets.token_hex(24)
            if map_key:
                self.map = map_key
            return self.tokens[1], 1
        supplied = code.upper().encode("utf-8")
        for seat, invite in self.invites.items():
            if secrets.compare_digest(supplied, invite.encode("ascii")):
                self.tokens[seat] = secrets.token_hex(24)
                return self.tokens[seat], seat
        if not secrets.compare_digest(supplied, self.code.encode("ascii")):
            raise ValueError("房间码错误")
        for seat in (1, 2):
            if seat not in self.tokens:
                self.tokens[seat] = secrets.token_hex(24)
                return self.tokens[seat], seat
        raise ValueError("房间已满，请使用席位邀请码恢复")

    def seat(self, token):
        for seat, key in self.tokens.items():
            if secrets.compare_digest(token.encode("utf-8"), key.encode("ascii")):
                return seat
        raise PermissionError("请先加入房间")

    def slots_left(self, seat):
        return self.max_units - len(self.players[seat]["roster"])

    def min_price(self):
        return min(int(unit["price"]) for unit in self.rules["units"].values())

    def unit_price(self, key):
        return int(self.rules["units"][key]["price"])

    def maximum_bid(self, seat, base, kind="unit"):
        if kind == "unit":
            reserve = max(0, self.slots_left(seat) - 1) * self.min_price()
            return self.players[seat]["budget"] - reserve
        return self.players[seat]["budget"]

    def can_pay(self, seat, payment, kind="unit"):
        if kind == "unit":
            reserve = max(0, self.slots_left(seat) - 1) * self.min_price()
            return self.players[seat]["budget"] - payment >= reserve
        return self.players[seat]["budget"] >= payment

    def can_acquire(self, seat, key):
        if self.slots_left(seat) <= 0:
            return False
        return self.can_pay(seat, self.unit_price(key), "unit")

    def available_units(self, seat):
        taken = set(self.owner)
        if self.phase == "free_pick":
            return [key for key in self.rules["units"] if key not in taken]
        return [key for key, unit in self.rules["units"].items()
                if (unit["kind"] != "hero" or key not in taken) and self.can_acquire(seat, key)]

    def available_items(self):
        taken = {item["key"] for player in self.players.values() for item in player["items"]}
        return [key for key in self.items if key not in taken]

    def can_afford_item(self, seat):
        return any(int(item["price"]) <= self.players[seat]["budget"]
                   for item in self.items.values())

    def command(self, seat, data):
        self.tick()
        if not isinstance(data, dict) or type(data.get("revision")) is not int:
            raise ValueError("指令缺少版本号")
        action, target = data.get("action"), data.get("target")
        # 两名玩家同时提交暗标时，后到的一方会拿到只差一版的状态。只要仍
        # 停在同一个出价轮次，接受这次出价；进入下一轮后旧版本仍然拒绝。
        stale_bid = (action == "bid" and self.phase in ("unit_bid", "item_bid")
                     and data["revision"] == self.revision - 1)
        # 自选阶段双方独立点选，任何一方的选择都会推进版本号；另一方仍应能继续选。
        stale_free = action in ("pick", "unpick") and self.phase == "free_pick"
        if data["revision"] != self.revision and not stale_bid and not stale_free:
            raise ValueError("状态已经更新，请重试")
        if action == "start":
            self.start(seat)
        elif action == "map":
            self.change_map(seat, target)
        elif action == "nominate":
            self.nominate(seat, target)
        elif action == "bid":
            self.bid(seat, target)
        elif action == "place":
            self.place(seat, target)
        elif action == "unplace":
            self.unplace(seat, target)
        elif action == "shuffle":
            self.shuffle(seat)
        elif action == "facing":
            self.change_facing(seat, target)
        elif action == "ready":
            self.ready(seat)
        elif action == "reset":
            self.reset(seat)
        elif action == "withdraw":
            self.withdraw(seat)
        elif action == "random":
            self.set_random(seat, target)
        elif action == "free":
            self.set_free(seat, target)
        elif action == "pick":
            self.free_pick(seat, target)
        elif action == "unpick":
            self.free_unpick(seat, target)
        elif action == "settings":
            self.set_settings(seat, target)
        else:
            raise ValueError("未知指令")

    def start(self, seat):
        if seat != 1:
            raise ValueError("只有房主可以开始")
        if self.phase != "lobby":
            raise ValueError("竞拍已经开始")
        if set(self.tokens) != {1, 2}:
            raise ValueError("需要两名玩家都加入")
        if not self.random_mode:
            zones = self.rules["maps"][self.map]
            if len(zones[0]) < self.max_units or len(zones[1]) < self.max_units:
                raise ValueError("该地图部署区放不下角色上限，请换图或调低上限")
        self.unit_round = 0
        self.item_round = 0
        if self.random_mode:
            self.begin_random()
        elif self.free_mode:
            self.begin_free()
        else:
            self.begin_unit_round()

    def set_settings(self, seat, value):
        if seat != 1:
            raise ValueError("只有房主可以修改设置")
        if self.phase != "lobby":
            raise ValueError("开局后不能修改设置")
        if not isinstance(value, dict):
            raise ValueError("设置无效")

        def read(key, low, high):
            raw = value.get(key)
            if type(raw) is not int or not low <= raw <= high:
                raise ValueError(f"{key} 需在 {low} 到 {high} 之间")
            return raw

        self.budget = read("budget", 1000, 20000)
        self.rounds = read("rounds", 1, 20)
        self.max_units = read("max_units", 1, 9)
        self.item_slots = read("item_slots", 0, 8)
        self.seconds = read("seconds", 10, 180)
        self.random_units = read("random_units", 1, 9)
        if "free_units" in value:
            self.free_units = read("free_units", 1, 9)
        if "random_map" in value:
            if type(value["random_map"]) is not bool:
                raise ValueError("random_map 无效")
            self.random_map = value["random_map"]
        for number in (1, 2):
            self.players[number]["budget"] = self.budget
        self.record(f"房主修改设置 · 金币 {self.budget} · 轮数 {self.rounds} · "
                    f"角色上限 {self.max_units} · 道具 {self.item_slots} · 随机 {self.random_units} · "
                    f"自选 {self.free_units} · "
                    f"地图随机 {'开' if self.random_map else '关'}")

    def set_random(self, seat, value):
        if seat != 1:
            raise ValueError("只有房主可以切换随机模式")
        if self.phase != "lobby":
            raise ValueError("竞拍开始后不能切换随机模式")
        if not isinstance(value, bool):
            raise ValueError("随机模式开关无效")
        self.random_mode = value
        if value:
            self.free_mode = False
        self.record("房主开启随机模式" if value else "房主关闭随机模式")

    def set_free(self, seat, value):
        if seat != 1:
            raise ValueError("只有房主可以切换自选模式")
        if self.phase != "lobby":
            raise ValueError("开局后不能切换自选模式")
        if not isinstance(value, bool):
            raise ValueError("自选模式开关无效")
        self.free_mode = value
        if value:
            self.random_mode = False
        self.record("房主开启自选模式" if value else "房主关闭自选模式")

    def begin_free(self):
        count = self.free_units
        zones = self.rules["maps"][self.map]
        if len(zones[0]) < count or len(zones[1]) < count:
            raise ValueError("该地图部署区放不下角色上限，请换图或调低上限")
        for player in self.players.values():
            player["roster"] = []
            player["items"] = []
            player["ready"] = False
        self.owner = {}
        self.unit_round = 0
        self.item_round = 0
        self.nominator = None
        self.nomination = None
        self.bids = {}
        self.deadline = None
        self.phase = "free_pick"
        self.record(f"自选模式 · {self.map_name()} · 双方各 {count} 个单位")

    def free_pick(self, seat, key):
        if self.phase != "free_pick":
            raise ValueError("当前不是自选阶段")
        if not isinstance(key, str) or key not in self.rules["units"]:
            raise ValueError("单位不存在")
        if key in self.owner:
            raise ValueError("该单位已被选走")
        if len(self.players[seat]["roster"]) >= self.free_units:
            raise ValueError("已经选满")
        self.players[seat]["roster"].append(dict(unit=key, cell=None, facing=DEFAULT_FACING[seat]))
        self.owner[key] = seat
        self.record(f"玩家 {seat} 选择 {self.rules['units'][key]['name']}")
        if all(len(player["roster"]) >= self.free_units for player in self.players.values()):
            self.begin_deploy("双方自选完成，开始布阵")

    def free_unpick(self, seat, key):
        if self.phase != "free_pick":
            raise ValueError("当前不是自选阶段")
        roster = self.players[seat]["roster"]
        for index, slot in enumerate(roster):
            if slot["unit"] == key:
                del roster[index]
                self.owner.pop(key, None)
                self.record(f"玩家 {seat} 取消 {self.rules['units'][key]['name']}")
                return
        raise ValueError("没有选择该单位")

    def begin_random(self):
        count = self.random_units
        heroes = [key for key, unit in self.rules["units"].items() if unit["kind"] == "hero"]
        if len(heroes) < count * 2:
            raise ValueError("英雄数量不足，无法随机开局")
        picked = random.sample(heroes, count * 2)
        if self.random_map:
            maps = [key for key, zones in self.rules["maps"].items()
                    if len(zones[0]) >= count and len(zones[1]) >= count]
            if not maps:
                raise ValueError(f"没有地图能放下 {count} 个单位")
            self.map = random.choice(maps)
        else:
            zones = self.rules["maps"][self.map]
            if len(zones[0]) < count or len(zones[1]) < count:
                raise ValueError("当前地图部署区放不下随机人数，请换图或调低随机人数")
        for seat in (1, 2):
            keys = picked[(seat - 1) * count:seat * count]
            player = self.players[seat]
            player["roster"] = [dict(unit=key, cell=None, facing=DEFAULT_FACING[seat])
                                for key in keys]
            player["items"] = []
            player["ready"] = False
            cost = sum(self.unit_price(key) for key in keys)
            if player["budget"] < cost:
                raise ValueError("金币不足以随机这么多单位")
            player["budget"] -= cost
            for key in keys:
                self.owner[key] = seat
        self.unit_round = 0
        self.item_round = 0
        self.nominator = None
        self.nomination = None
        self.bids = {}
        self.deadline = None
        self.phase = "deploy"
        self.record(f"随机模式 · {self.map_name()} · 双方各 {count} 名英雄")

    def change_map(self, seat, key):
        if seat != 1:
            raise ValueError("只有房主可以更换地图")
        if self.phase != "lobby":
            raise ValueError("竞拍开始后不能更换地图")
        if not isinstance(key, str) or key not in self.rules["maps"]:
            raise ValueError("地图不存在")
        self.map = key
        self.record(f"房主选择地图 · {self.map_name()}")

    def map_name(self):
        return self.rules["arenas"].get(self.map, {}).get("name", self.map)

    def _candidates(self):
        return [s for s in (1, 2) if self.slots_left(s) > 0 and self.available_units(s)]

    def begin_unit_round(self):
        candidates = self._candidates()
        if not candidates or self.unit_round >= self.rounds:
            self.begin_items()
            return
        preferred = 1 if self.unit_round % 2 == 0 else 2
        self.nominator = preferred if preferred in candidates else candidates[0]
        self.phase = "unit_nominate"
        self.nomination = None
        self.bids = {}
        self.deadline = self.clock() + self.seconds
        self.record(f"第 {self.unit_round + 1} 轮 · 玩家 {self.nominator} 提名单位")

    def begin_items(self):
        self.item_round = 0
        self.begin_item_round()

    def begin_deploy(self, event="竞拍结束，开始布阵"):
        self.phase = "deploy"
        self.nominator = None
        self.nomination = None
        self.bids = {}
        self.deadline = None
        for player in self.players.values():
            player["ready"] = False
        self.record(event)

    def nominate(self, seat, key):
        if self.phase not in ("unit_nominate", "item_nominate"):
            raise ValueError("当前不是提名阶段")
        if seat != self.nominator:
            raise ValueError("还没有轮到你提名")
        if not isinstance(key, str):
            raise ValueError("提名目标无效")
        if self.phase == "unit_nominate":
            if key not in self.available_units(seat):
                raise ValueError("该单位不可用或金币不足")
            unit = self.rules["units"][key]
            base = int(unit["price"])
            self.nomination = dict(kind="unit", key=key, name=unit["name"], base=base, nominator=seat)
            label = f'玩家 {seat} 提名 {unit["name"]}'
            self.phase = "unit_bid"
        else:
            if key not in self.available_items():
                raise ValueError("该物品已被拍走")
            item = self.items[key]
            base = int(item["price"])
            if base > self.players[seat]["budget"]:
                raise ValueError("金币不足，无法提名该物品")
            self.nomination = dict(kind="item", key=key, name=item["name"], base=base, nominator=seat)
            label = f'玩家 {seat} 提名 {item["name"]}'
            self.phase = "item_bid"
        self.bids = {}
        self.deadline = self.clock() + self.seconds
        self.record(label + "，双方暗标出价")

    def bid(self, seat, value):
        if self.phase not in ("unit_bid", "item_bid") or not self.nomination:
            raise ValueError("当前不是出价阶段")
        if seat in self.bids:
            raise ValueError("本轮已经出价")
        if type(value) is not int or value < 0:
            raise ValueError("出价必须是非负整数")
        kind = self.nomination["kind"]
        base = self.nomination["base"]
        maximum = self.maximum_bid(seat, base, kind)
        if maximum < 0 and value != 0:
            raise ValueError("金币不足，无法出价")
        if maximum >= 0 and value > maximum:
            raise ValueError(f"最多出价 {maximum:,}")
        self.bids[seat] = value
        self.record(f"玩家 {seat} 已提交出价")
        other = 3 - seat
        if other not in self.bids and (self.maximum_bid(other, base, kind) < 0
                                       or not self.can_pay(other, base, kind)):
            self.bids[other] = 0
            self.record(f"玩家 {other} 金币不足，自动放弃")
        if len(self.bids) == 2:
            self.resolve_bid()

    def resolve_bid(self):
        nomination = self.nomination
        bids, kind, base = self.bids, nomination["kind"], nomination["base"]
        candidates = []
        for seat in (1, 2):
            bid = bids.get(seat)
            if bid is None:
                continue
            payment = max(bid, base)
            if self.can_pay(seat, payment, kind):
                candidates.append((bid, seat, payment))
        if not candidates:
            self.record("双方都无法支付，本轮流拍")
            self.nomination = None
            self.bids = {}
            self.deadline = None
            if kind == "unit":
                self.unit_round += 1
                self.begin_unit_round()
            else:
                self.item_round += 1
                self.begin_item_round()
            return
        winner = max(candidates, key=lambda row: (row[0], row[1] == nomination["nominator"]))[1]
        payment = next(row[2] for row in candidates if row[1] == winner)
        self.players[winner]["budget"] -= payment
        result = dict(kind=kind, key=nomination["key"], name=nomination["name"], base=base,
                      winner=winner, bids={str(seat): value for seat, value in sorted(bids.items())},
                      payment=payment)
        if kind == "unit":
            unit = self.rules["units"][nomination["key"]]
            self.players[winner]["roster"].append(dict(
                unit=nomination["key"], cell=None, facing=DEFAULT_FACING[winner]))
            if unit["kind"] == "hero":
                self.owner[nomination["key"]] = winner
            self.unit_round += 1
            self.record(f'玩家 {winner} 以 {payment:,} 金币获得 {nomination["name"]}')
        else:
            self.players[winner]["items"].append(dict(
                key=nomination["key"], name=nomination["name"], price=base, paid=payment))
            self.item_round += 1
            self.record(f'玩家 {winner} 以 {payment:,} 金币拍得 {nomination["name"]}')
        self.auctions = (self.auctions + [result])[-24:]
        self.nomination = None
        self.bids = {}
        self.deadline = None
        if kind == "unit":
            self.begin_unit_round()
        else:
            self.begin_item_round()

    def begin_item_round(self):
        if self.item_slots <= 0 or not self.available_items():
            self.begin_deploy()
            return
        candidates = [s for s in (1, 2)
                      if len(self.players[s]["items"]) < self.item_slots and self.can_afford_item(s)]
        if not candidates or self.item_round >= self.item_slots * 2:
            self.begin_deploy()
            return
        preferred = 1 if self.item_round % 2 == 0 else 2
        self.nominator = preferred if preferred in candidates else candidates[0]
        self.phase = "item_nominate"
        self.nomination = None
        self.bids = {}
        self.deadline = self.clock() + self.seconds
        self.record(f"物品拍卖 {self.item_round + 1} · 玩家 {self.nominator} 提名物品")

    def occupied(self):
        cells = {}
        for seat, player in self.players.items():
            for index, slot in enumerate(player["roster"]):
                if slot["cell"]:
                    cells[slot["cell"]] = (seat, index)
        return cells

    def place(self, seat, target):
        if self.phase != "deploy":
            raise ValueError("当前不是布阵阶段")
        if not isinstance(target, str) or target.count("@") != 2:
            raise ValueError("布阵指令无效")
        raw_slot, cell, facing = target.split("@")
        try:
            slot = int(raw_slot)
        except ValueError as error:
            raise ValueError("单位序号无效") from error
        roster = self.players[seat]["roster"]
        if not 0 <= slot < len(roster):
            raise ValueError("单位序号无效")
        if cell not in self.rules["maps"][self.map][seat - 1]:
            raise ValueError("只能部署在己方部署区")
        if facing not in DIRECTIONS:
            raise ValueError("朝向无效")
        taken = self.occupied()
        if cell in taken and taken[cell] != (seat, slot):
            raise ValueError("该格已被占用")
        roster[slot]["cell"] = cell
        roster[slot]["facing"] = facing
        self.players[seat]["ready"] = False
        self.revision += 1

    def unplace(self, seat, target):
        if self.phase != "deploy":
            raise ValueError("当前不是布阵阶段")
        try:
            slot = int(target)
        except (TypeError, ValueError) as error:
            raise ValueError("单位序号无效") from error
        roster = self.players[seat]["roster"]
        if not 0 <= slot < len(roster):
            raise ValueError("单位序号无效")
        roster[slot]["cell"] = None
        self.players[seat]["ready"] = False
        self.revision += 1

    def shuffle(self, seat):
        if self.phase != "deploy":
            raise ValueError("当前不是布阵阶段")
        roster = self.players[seat]["roster"]
        if not roster:
            raise ValueError("没有可部署的单位")
        rivals = {slot["cell"] for number, player in self.players.items() if number != seat
                  for slot in player["roster"] if slot["cell"]}
        free = [cell for cell in self.rules["maps"][self.map][seat - 1] if cell not in rivals]
        if len(free) < len(roster):
            raise ValueError("部署区放不下全部单位")
        for slot, cell in zip(roster, random.sample(free, len(roster))):
            slot["cell"] = cell
            slot["facing"] = DEFAULT_FACING[seat]
        self.players[seat]["ready"] = False
        self.record(f"玩家 {seat} 随机布阵")

    def change_facing(self, seat, target):
        if self.phase != "deploy" or not isinstance(target, str) or "@" not in target:
            raise ValueError("朝向指令无效")
        raw_slot, facing = target.split("@", 1)
        try:
            slot = int(raw_slot)
        except ValueError as error:
            raise ValueError("单位序号无效") from error
        roster = self.players[seat]["roster"]
        if not 0 <= slot < len(roster):
            raise ValueError("单位序号无效")
        if facing not in DIRECTIONS:
            raise ValueError("朝向无效")
        roster[slot]["facing"] = facing
        self.players[seat]["ready"] = False
        self.revision += 1

    def ready(self, seat):
        if self.phase != "deploy":
            raise ValueError("当前不是布阵阶段")
        roster = self.players[seat]["roster"]
        if not roster:
            raise ValueError("没有可部署的单位")
        if any(slot["cell"] is None for slot in roster):
            raise ValueError("请先部署全部单位")
        self.players[seat]["ready"] = not self.players[seat]["ready"]
        state = "确认" if self.players[seat]["ready"] else "取消确认"
        self.record(f"玩家 {seat} {state}布阵")
        if all(player["ready"] for player in self.players.values()):
            self.phase = "done"
            self.record("双方布阵完成，可以导出")

    def reset(self, seat):
        if seat != 1:
            raise ValueError("只有房主可以重置")
        self.phase = "lobby"
        self.players = {seat_number: self.new_player() for seat_number in (1, 2)}
        self.unit_round = self.item_round = 0
        self.nominator = None
        self.nomination = None
        self.bids = {}
        self.deadline = None
        self.owner = {}
        self.auctions = []
        self.record("房主重置竞拍")

    def withdraw(self, seat):
        if self.phase == "lobby":
            raise ValueError("竞拍尚未开始")
        self.record(f"玩家 {seat} 放弃本局")
        self.phase = "aborted"

    def tick(self):
        if self.deadline is None or self.clock() < self.deadline:
            return
        if self.phase in ("unit_nominate", "item_nominate"):
            available = (self.available_units(self.nominator) if self.phase == "unit_nominate"
                         else self.available_items())
            affordable = [key for key in available
                          if (self.phase == "unit_nominate"
                              or int(self.items[key]["price"]) <= self.players[self.nominator]["budget"])]
            if affordable:
                self.nominate(self.nominator, affordable[0])
            else:
                if self.phase == "unit_nominate":
                    self.unit_round += 1
                    self.begin_unit_round()
                else:
                    self.item_round += 1
                    self.begin_item_round()
            return
        if self.phase in ("unit_bid", "item_bid"):
            for seat in (1, 2):
                if seat not in self.bids:
                    self.bids[seat] = 0
            self.record("出价超时，未出价按 0 计")
            self.resolve_bid()

    def export(self):
        if self.phase != "done":
            raise ValueError("双方确认布阵后才能导出")
        teams = []
        for seat in (1, 2):
            roster = self.players[seat]["roster"]
            teams.append([dict(unit=slot["unit"], cell=slot["cell"], facing=slot["facing"])
                          for slot in roster])
        match = dict(version=self.rules["version"], map=self.map, teams=teams)
        limit = (self.free_units if self.free_mode
                 else self.random_units if self.random_mode else self.max_units)
        rules = dict(self.rules, max_units=limit)
        validate_match(rules, match)
        profile = game_profile(rules, match)
        draft = dict(
            version=1,
            map=self.map,
            arena=self.map_name(),
            budget=self.budget,
            players={str(seat): dict(
                remaining=player["budget"],
                roster=[dict(unit=slot["unit"],
                             name=self.rules["units"][slot["unit"]]["name"],
                             cell=slot["cell"], facing=slot["facing"])
                        for slot in player["roster"]],
                items=player["items"],
            ) for seat, player in self.players.items()},
            auctions=self.auctions,
        )
        return match, profile, draft

    def export_files(self):
        match, profile, draft = self.export()
        return dict(
            **{"TSMod_TitlePvP.match.json": json.dumps(match, ensure_ascii=False, indent=2).encode("utf-8"),
               "TSMod_TitlePvP.txt": profile.encode("ascii"),
               "TSMod_TitlePvP.draft.json": json.dumps(draft, ensure_ascii=False, indent=2).encode("utf-8")}
        )

    def view(self, seat):
        self.tick()
        kind = self.nomination["kind"] if self.nomination else None
        base = self.nomination["base"] if self.nomination else 0
        bidding = self.phase in ("unit_bid", "item_bid")
        return dict(
            seat=seat,
            host=seat == 1,
            code=self.code,
            joined=sorted(self.tokens),
            phase=self.phase,
            revision=self.revision,
            random_mode=self.random_mode,
            free_mode=self.free_mode,
            free_units=self.free_units,
            title=self.map_name(),
            map=self.map,
            maps=[dict(key=key, name=arena.get("name", key))
                  for key, arena in self.rules["arenas"].items()],
            zones=self.rules["maps"][self.map],
            battlefield=dict(self.rules["battlefield"].get(self.map, {})),
            available_units=self.available_units(seat),
            available_items=self.available_items(),
            export_dir=self.export_dir,
            budget=self.budget,
            max_units=self.max_units,
            item_slots=self.item_slots,
            settings=dict(budget=self.budget, rounds=self.rounds, max_units=self.max_units,
                          item_slots=self.item_slots, seconds=self.seconds,
                          random_units=self.random_units,
                          free_units=self.free_units,
                          random_map=self.random_map),
            unit_round=self.unit_round,
            item_round=self.item_round,
            units={key: dict(name=unit["name"], kind=unit["kind"], price=int(unit["price"]),
                             level=unit.get("level", 50),
                             hp=unit.get("combat", {}).get("hp"),
                             move=unit.get("combat", {}).get("move"),
                             speed=unit.get("combat", {}).get("speed"))
                   for key, unit in self.rules["units"].items()},
            owner=dict(self.owner),
            items={key: dict(item, key=key) for key, item in self.items.items()},
            players={str(number): dict(
                budget=player["budget"],
                roster=[dict(unit=slot["unit"], name=self.rules["units"][slot["unit"]]["name"],
                             cell=slot["cell"], facing=slot["facing"])
                        for slot in player["roster"]],
                items=player["items"],
                ready=player["ready"],
                joined=number in self.tokens,
            ) for number, player in self.players.items()},
            nominator=self.nominator,
            nomination=(dict(self.nomination, bids=None) if self.nomination else None),
            bids={str(number): dict(submitted=number in self.bids,
                                    value=(self.bids.get(number) if number == seat or not bidding else None))
                  for number in (1, 2)},
            bid_base=base,
            bid_max=self.maximum_bid(seat, base, kind) if bidding and kind else None,
            bid_kind=kind,
            remaining=(max(0, math.ceil(self.deadline - self.clock()))
                       if self.deadline is not None and self.phase not in ("done", "aborted") else None),
            auctions=self.auctions[-8:],
            logs=self.logs[-24:],
            can_export=self.phase == "done",
        )


class DraftServer(ThreadingHTTPServer):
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


def serve(draft, port, listen="127.0.0.1", context=None, export_dir=None, stop=None):
    state_lock = Lock()
    page = (HERE / "draft.html").read_bytes()
    export_dir = Path(export_dir).resolve() if export_dir else None
    draft.export_dir = export_dir is not None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, data, kind="application/json; charset=utf-8", headers=None):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'unsafe-inline'; "
                             "script-src 'unsafe-inline'; connect-src 'self'; "
                             "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def session(self):
            header = self.headers.get("Authorization", "")
            return draft.seat(header.removeprefix("Bearer ") if header.startswith("Bearer ") else "")

        def do_GET(self):
            if self.path == "/":
                self.reply(200, page, "text/html; charset=utf-8")
            elif self.path == "/catalog":
                maps = [{"key": key, "name": arena.get("name", key)}
                        for key, arena in draft.rules["arenas"].items()]
                self.reply(200, {"maps": maps})
            elif self.path == "/state":
                try:
                    with state_lock:
                        view = json.dumps(draft.view(self.session()), ensure_ascii=False).encode()
                    self.reply(200, view)
                except PermissionError as error:
                    self.reply(401, {"error": str(error)})
            elif self.path == "/export.zip":
                try:
                    with state_lock:
                        self.session()
                        files = draft.export_files()
                        if export_dir is not None:
                            export_dir.mkdir(parents=True, exist_ok=True)
                            for name, data in files.items():
                                (export_dir / name).write_bytes(data)
                except PermissionError as error:
                    self.reply(401, {"error": str(error)})
                    return
                except ValueError as error:
                    self.reply(400, {"error": str(error)})
                    return
                except OSError as error:
                    self.reply(503, {"error": str(error)})
                    return
                buffer = BytesIO()
                with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                    for name, data in files.items():
                        archive.writestr(name, data)
                self.reply(200, buffer.getvalue(), "application/zip",
                           {"Content-Disposition": 'attachment; filename="TSMod_TitlePvP_draft.zip"'})
            else:
                self.reply(404, {"error": "页面不存在"})

        def do_POST(self):
            self.connection.settimeout(3)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= MAX_BODY:
                    raise ValueError("请求大小无效")
                data = json.loads(self.rfile.read(length))
                if self.path == "/join" and isinstance(data, dict) and isinstance(data.get("code"), str):
                    with state_lock:
                        map_key = data.get("map")
                        token, seat = draft.join(data["code"].strip(),
                                                 map_key if isinstance(map_key, str) else None)
                    self.reply(200, dict(token=token, seat=seat))
                elif self.path == "/action":
                    with state_lock:
                        seat = self.session()
                        draft.command(seat, data)
                        view = json.dumps(draft.view(seat), ensure_ascii=False).encode()
                    self.reply(200, view)
                elif self.path == "/export":
                    with state_lock:
                        seat = self.session()
                        if seat != 1:
                            raise ValueError("只有房主可以写入导出目录")
                        files = draft.export_files()
                        if export_dir is None:
                            raise ValueError("服务端未配置导出目录")
                        export_dir.mkdir(parents=True, exist_ok=True)
                        paths = []
                        for name, payload in files.items():
                            target = export_dir / name
                            target.write_bytes(payload)
                            paths.append(str(target))
                    self.reply(200, dict(dir=str(export_dir), files=paths))
                else:
                    self.reply(404, {"error": "无效请求"})
            except PermissionError as error:
                self.reply(401, {"error": str(error)})
            except ValueError as error:
                self.reply(400, {"error": str(error)})
            except OSError as error:
                self.reply(503, {"error": str(error)})

    with DraftServer((listen, port), Handler, context) as server:
        server.timeout = 0.25
        scheme = "https" if context else "http"
        address = f"{scheme}://{listen}:{server.server_port}/"
        print(f"{address}  房间码 {draft.code}", flush=True)
        for seat, invite in draft.invites.items():
            print(f"玩家 {seat}: {invite}", flush=True)
        if export_dir:
            print(f"导出目录: {export_dir}", flush=True)
        while stop is None or not stop.is_set():
            server.handle_request()
            with state_lock:
                draft.tick()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, help="deployment.json 或 rules.json")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--listen", default="127.0.0.1")
    parser.add_argument("--seconds", type=int, default=None, help="每轮竞价时限（秒）")
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--export-dir", type=Path, default=HERE / "matches",
                        help="房主导出时直接写入该目录（默认为本目录下的 matches）")
    args = parser.parse_args()
    try:
        address = ip_address(args.listen)
    except ValueError:
        parser.error("--listen 需要 IPv4 地址")
    if address.version != 4:
        parser.error("--listen 需要 IPv4 地址")
    if bool(args.cert) != bool(args.key) or (not address.is_loopback and not args.cert):
        parser.error("非回环监听必须同时提供 --cert 和 --key")
    context = None
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key)
    draft = Draft(load_catalog(args.catalog), seconds=args.seconds)
    try:
        serve(draft, args.port, str(address), context, export_dir=args.export_dir)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
