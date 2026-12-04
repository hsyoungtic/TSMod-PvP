"""Authoritative snapshots of persistent native battlefield objects."""

import re
from typing import NamedTuple

MAX_OBJECTS = 32
OBJECT_ROW = re.compile(
    r"([A-Za-z0-9_]{1,24}):(wall|trap|ladder|turret|decoy):([A-Z0-9_]{1,48}):([12]-[1-9]):"
    r"([0-9]{1,4}:[0-9]{1,4}):([0-7]):([0-9]{1,4}):([0-9]{1,3})"
    r"(?::([0-9]{1,4}:[0-9]{1,4}|y[0-9]{1,5}))?"
)
BLOCKING_KINDS = {"wall", "turret", "decoy"}
NEW_TEMPLATES = {
    "ladder": {"BATTLE_LADDER", "BATTLE_LADDER_2"},
    "turret": {"UNIT_MASTER_OBJ_TURRET"},
    "decoy": {"UNIT_MASTER_CH_P100"},
}


class FieldObject(NamedTuple):
    kind: str
    template: str
    source: str
    cell: str
    facing: int
    hp: int
    turns: int
    endpoint: str | None = None
    turret_yaw: int | None = None


def encode_objects(objects):
    rows = []
    for key, obj in sorted(objects.items()):
        row = f"{key}:" + ":".join(str(field) for field in obj[:8] if field is not None)
        if len(obj) > 8 and obj[8] is not None:
            row += f":y{obj[8]}"
        rows.append(row)
    return ";".join(rows) or "-"


def split_object_receipt(report, enabled):
    body, separator, rows = report.partition("@OBJ:")
    if bool(separator) != enabled:
        raise ValueError("原版场地单位回报与房间设置不符")
    return body, rows if enabled else None


def read_objects(rows, units, board):
    """Validate a complete replacement without changing the room."""
    if rows is None or rows == "-":
        return {}
    entries = rows.split(";")
    if len(entries) > MAX_OBJECTS:
        raise ValueError("原版场地单位数量超限")
    occupied = {unit["cell"] for unit in units.values() if unit["hp"] > 0}
    objects, cells, ladders = {}, set(), set()
    has_decoy = False
    for row in entries:
        match = OBJECT_ROW.fullmatch(row)
        if not match:
            raise ValueError("原版场地单位记录无效")
        key, kind, template, source, cell, facing, hp, turns, endpoint = match.groups()
        hp, turns = int(hp), int(turns)
        if (key in objects or source not in units or cell not in board
                or kind != "ladder" and cell in cells or kind in BLOCKING_KINDS and cell in occupied):
            raise ValueError("原版场地单位位置或来源无效")
        if kind in NEW_TEMPLATES and (template not in NEW_TEMPLATES[kind] or turns != 0):
            raise ValueError("原版场地单位模板或时长无效")
        yaw = None
        if kind == "ladder":
            if endpoint not in board or endpoint == cell or hp != 0 or facing != "0" or template in ladders:
                raise ValueError("原版云梯端点或类型无效")
            ladders.add(template)
        else:
            if kind == "decoy" and has_decoy:
                raise ValueError("原版诱饵记录重复")
            if kind == "turret":
                if endpoint is not None and (not endpoint.startswith("y") or int(endpoint[1:]) > 36000):
                    raise ValueError("原版炮塔角度无效")
                yaw = int(endpoint[1:]) if endpoint is not None else None
                endpoint = None
            elif endpoint is not None:
                raise ValueError("原版场地单位端点无效")
            if kind in {"turret", "decoy"} and hp == 0:
                raise ValueError("原版场地单位端点或生命无效")
            if kind == "decoy":
                has_decoy = True
            cells.add(cell)
        objects[key] = FieldObject(kind, template, source, cell, int(facing), hp, turns, endpoint, yaw)
    return objects
