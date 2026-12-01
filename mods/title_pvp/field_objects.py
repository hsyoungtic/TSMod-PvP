"""Authoritative snapshots of persistent native battlefield objects."""

import re
from typing import NamedTuple

MAX_OBJECTS = 16
OBJECT_ROW = re.compile(
    r"([A-Za-z0-9_]{1,24}):(wall|trap):([A-Z0-9_]{1,48}):([12]-[1-9]):"
    r"([0-9]{1,4}:[0-9]{1,4}):([0-7]):([0-9]{1,4}):([0-9]{1,3})"
)


class FieldObject(NamedTuple):
    kind: str
    template: str
    source: str
    cell: str
    facing: int
    hp: int
    turns: int


def encode_objects(objects):
    return ";".join(
        f"{key}:{kind}:{template}:{source}:{cell}:{facing}:{hp}:{turns}"
        for key, (kind, template, source, cell, facing, hp, turns) in sorted(objects.items())
    ) or "-"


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
    objects, cells = {}, set()
    for row in entries:
        match = OBJECT_ROW.fullmatch(row)
        if not match:
            raise ValueError("原版场地单位记录无效")
        key, kind, template, source, cell, facing, hp, turns = match.groups()
        if (key in objects or cell in cells or source not in units or cell not in board
                or kind == "wall" and cell in occupied):
            raise ValueError("原版场地单位位置或来源无效")
        objects[key] = FieldObject(kind, template, source, cell, int(facing), int(hp), int(turns))
        cells.add(cell)
    return objects
