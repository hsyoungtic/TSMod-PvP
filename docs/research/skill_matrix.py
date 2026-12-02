"""Rebuild the handoff skill inventory from a normal title PvP deployment catalog."""

from collections import Counter
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]

EVIDENCE_LEVELS = {"live": "已实机验证", "automated": "自动测试通过"}
COVERAGE_OVERRIDES = {
    "native_passive": ("原版被动已同步", "host/guest 原版武器被动"),
    "excluded": ("计划外", "关闭"),
}
SUMMARY_START = "<!-- skill-coverage:begin -->"
SUMMARY_END = "<!-- skill-coverage:end -->"


def load_evidence():
    data = json.loads((ROOT / "docs/skill-evidence.json").read_text(encoding="utf-8"))
    for key, entry in data["skills"].items():
        if entry["level"] not in EVIDENCE_LEVELS or not entry["note"].strip():
            raise ValueError(f"Invalid skill evidence: {key}")
        if "run" in entry and entry["run"] not in data["runs"]:
            raise ValueError(f"Unknown test run for {key}: {entry['run']}")
        if "manual" in entry and not isinstance(entry["manual"], bool):
            raise ValueError(f"Invalid manual flag for {key}")
    return data


def inventory(deployment, historic_names, zh_names, ledger):
    for roster_id, unit in deployment["units"].items():
        combat = unit["combat"]
        item_moves = combat.get("item_moves", {})
        double_item = "BATTLE_ABILITY_DOUBLE_ITEM"
        stock_items = {key for key, move in item_moves.items() if move.get("stock_item")}
        keys = sorted((combat["native_moves"].keys() | combat["native_blocked"].keys() | item_moves.keys())
                      - stock_items)
        for skill in keys:
            identity = roster_id, skill
            key = f"{roster_id}/{skill}"
            annotation = ledger["catalog"].get(key, {})
            name = annotation.get("name", historic_names.get(identity, skill))
            move = combat["native_moves"].get(skill) or item_moves.get(skill)
            if skill == double_item and stock_items:
                move = item_moves[min(stock_items)]
            manual = ""
            coverage = annotation.get("coverage")
            if coverage:
                if move is not None or (coverage == "native_passive" and skill not in unit.get("weapon_abilities", [])):
                    raise ValueError(f"Coverage override {coverage} no longer matches the deployment: {key}")
                status, route = COVERAGE_OVERRIDES[coverage]
                evidence = annotation["note"]
            elif move is None:
                status = "尚未实现"
                route = "关闭"
                evidence = annotation.get("blocker") or ",".join(combat["native_blocked"][skill])
            else:
                status = "仅完成代码"
                evidence = "在生成目录中开启，缺该单位该技能的独立回归"
                route = "host/guest" if move["optional_move"] == "NONE" else "host"
                if move["impact"] == "SWAP_POSITION":
                    route = "host/guest --host-actions"
                if move.get("secondary") == "move":
                    route += " --optional-targets"
                if move.get("self_landing") or move.get("impact_move"):
                    route = "host；guest --host-actions --optional-targets"
                if move.get("terrain") or move["impact"] == "BULWARK" or move.get("buff_sync") or move.get("delayed"):
                    route += " --effects-test"
                if move["impact"] == "BULWARK":
                    route += " --host-actions --buff-read（隔离回环）"
                if move.get("buff_sync"):
                    route += " --host-actions --buff-read（隔离回环）"
                if move.get("cyclone"):
                    route += " --host-actions"
                if move.get("catapult"):
                    route += " --status-bridge"
                if move.get("terrain") in {"ice_tomb", "ice_line", "fire_line"}:
                    route += " --host-actions --terrain-bridge"
                if move.get("terrain") == "ice_wall":
                    route = "host/guest（本地回环默认启用）"
                if move["impact"] == "DELAY_TURN":
                    route += " --host-actions"
                if move.get("delayed") and not move.get("status"):
                    route += " --host-actions"
                if move.get("delayed") and move.get("terrain"):
                    route += " --terrain-bridge"
                if move.get("overheal"):
                    route += " --host-actions --overheal-bridge"
                if move.get("item_cost") or move.get("status"):
                    route += " --host-actions"
                if move.get("item_cost"):
                    route += " --inventory-bridge"
                if move.get("status"):
                    route += " --status-bridge"
                if move.get("wind") or move.get("rewind"):
                    route = "host/guest -AllSkills（本地回环）"
                if skill == double_item or move.get("mimic_copy"):
                    route = "host/guest -AllSkills（本地回环）"
                route = annotation.get("route", route)
                entry = ledger["skills"].get(key)
                if entry:
                    status, evidence = EVIDENCE_LEVELS[entry["level"]], entry["note"]
                    manual = "已确认" if entry.get("manual") else "未确认"
            yield (roster_id, unit["name"], skill, name, status, route, evidence,
                   annotation.get("zh_name", zh_names.get(identity, "")), manual)


def coverage_summary(rows):
    counts = Counter(row[4] for row in rows)
    live, automated = counts[EVIDENCE_LEVELS["live"]], counts[EVIDENCE_LEVELS["automated"]]
    code = counts["仅完成代码"]
    passive = counts["原版被动已同步"]
    return (f"技能目录共 {len(rows)} 条，计划覆盖 {len(rows) - counts['计划外']} 条。"
            f"已覆盖 {live + automated + code + passive} 条，其中 {live} 条有实机证据、{automated} 条通过自动回归、"
            f"{code} 条仅完成代码、{passive} 条原版被动已同步。计划内剩余 {counts['尚未实现']} 条。")


def replace_summary(path, summary):
    raw = path.read_bytes()
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    start, end = SUMMARY_START.encode(), SUMMARY_END.encode()
    if raw.count(start) != 1 or raw.count(end) != 1:
        raise ValueError(f"Missing or duplicate skill coverage markers in {path}")
    before, rest = raw.split(start)
    _, after = rest.split(end)
    return before + start + newline + summary.encode("utf-8") + newline + end + after


def main():
    source = json.loads(Path(sys.argv[1]).read_bytes())
    with (ROOT / "mods/title_pvp/current-skill-audit.csv").open(encoding="utf-8-sig", newline="") as file:
        audit = list(csv.DictReader(file))
    names = {(row["Roster ID"], row["技能 ID"]): row["原版英文名"] for row in audit}
    zh = {(row["Roster ID"], row["技能 ID"]): row["官方译名"] for row in audit}
    rows = list(inventory(source, names, zh, load_evidence()))
    summary = coverage_summary(rows)
    documents = {path: replace_summary(path, summary)
                 for path in (ROOT / "docs/coverage.md", ROOT / "CURRENT_STATUS.md")}
    with (ROOT / "docs/skill-coverage.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["阵容ID", "角色", "命令ID", "原版英文名或ID", "状态", "生产路径", "证据或阻塞原因",
                         "官方译名", "人工测试"])
        writer.writerows(rows)
    for path, content in documents.items():
        path.write_bytes(content)
    print(summary)


if __name__ == "__main__":
    main()
