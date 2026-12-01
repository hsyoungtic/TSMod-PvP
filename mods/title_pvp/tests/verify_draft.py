"""Headless regression for the web draft room (no browser, no game)."""
import json
from pathlib import Path
import sys
import zipfile
from io import BytesIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from draft_server import Draft, normalize_rules
from match_rules import validate_match


def load_rules():
    source = Path(__file__).resolve().parents[1] / "rules.json"
    return normalize_rules(json.loads(source.read_text(encoding="utf-8")))


def expect_error(call, text):
    try:
        call()
    except ValueError as error:
        assert text in str(error), (text, str(error))
        return
    raise AssertionError("expected ValueError: " + text)


def fill_phase(draft):
    guard = 0
    while draft.phase in ("unit_nominate", "unit_bid", "item_nominate", "item_bid"):
        guard += 1
        assert guard < 60, "phase did not advance"
        if draft.phase.endswith("nominate"):
            seat = draft.nominator
            pool = (draft.available_units(seat) if draft.phase == "unit_nominate"
                    else [key for key in draft.available_items()
                          if int(draft.items[key]["price"]) <= draft.players[seat]["budget"]])
            assert pool, "nomination pool empty"
            draft.nominate(seat, pool[0])
        else:
            kind = draft.nomination["kind"]
            base = draft.nomination["base"]
            seat = 1 if 1 not in draft.bids else 2
            assert seat not in draft.bids
            if draft.maximum_bid(seat, base, kind) < 0:
                draft.bid(seat, 0)
            else:
                draft.bid(seat, 0)


def main():
    rules = load_rules()
    draft = Draft(rules, seconds=60, clock=lambda: 0)
    first, seat = draft.join(draft.code)
    second, other = draft.join(draft.code)
    assert (seat, other) == (1, 2) and first != second
    expect_error(lambda: draft.start(2), "房主")
    draft.start(1)
    assert draft.phase == "unit_nominate" and draft.nominator == 1

    expect_error(lambda: draft.nominate(2, "p001"), "轮到你")
    draft.nominate(1, "p001")
    assert draft.phase == "unit_bid"
    draft.bid(1, 700)
    hidden = draft.view(2)
    assert hidden["bids"]["1"]["submitted"] and hidden["bids"]["1"]["value"] is None
    assert draft.view(1)["bids"]["1"]["value"] == 700
    draft.bid(2, 900)
    assert draft.players[2]["budget"] == 4100
    assert draft.owner["p001"] == 2
    assert [slot["unit"] for slot in draft.players[2]["roster"]] == ["p001"]
    assert draft.phase == "unit_nominate" and draft.nominator == 2
    expect_error(lambda: draft.nominate(2, "p001"), "不可用")

    fill_phase(draft)
    assert [len(draft.players[s]["roster"]) for s in (1, 2)] == [3, 3]
    assert all(draft.players[s]["budget"] >= 0 for s in (1, 2))
    assert len(draft.players[1]["items"]) == 2 and len(draft.players[2]["items"]) == 2
    assert draft.phase == "deploy"

    zone = {s: list(rules["maps"][draft.map][s - 1]) for s in (1, 2)}
    expect_error(lambda: draft.place(1, "0@" + zone[2][0] + "@east"), "己方部署区")
    expect_error(lambda: draft.ready(1), "请先部署")
    for s in (1, 2):
        for index in range(3):
            draft.place(s, f"{index}@{zone[s][index]}@east")
    expect_error(lambda: draft.place(1, "0@" + zone[2][1] + "@east"), "己方部署区")
    expect_error(lambda: draft.place(1, "1@" + zone[1][0] + "@east"), "已被占用")
    draft.ready(1)
    assert draft.phase == "deploy"
    draft.ready(2)
    assert draft.phase == "done"
    expect_error(lambda: draft.start(1), "已经")

    match, profile, extra = draft.export()
    validate_match(rules, match)
    assert len(match["teams"]) == 2 and all(len(team) == 3 for team in match["teams"])
    assert all(set(slot) == {"unit", "cell", "facing"} for team in match["teams"] for slot in team)
    assert match["map"] in rules["maps"]
    assert profile.split(" ", 1)[0] == draft.map
    assert len(extra["auctions"]) == 10
    assert all(player["items"] for player in extra["players"].values())

    files = draft.export_files()
    assert set(files) == {"TSMod_TitlePvP.match.json", "TSMod_TitlePvP.txt",
                          "TSMod_TitlePvP.draft.json"}
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    assert buffer.tell() > 64

    timed = Draft(rules, seconds=30, clock=lambda: 0)
    timed.join(timed.code)
    timed.join(timed.code)
    timed.start(1)
    timed.deadline = 0
    timed.tick()
    assert timed.phase == "unit_bid" and timed.nomination is not None
    timed.deadline = 0
    timed.tick()
    assert timed.phase in ("unit_nominate", "item_nominate", "deploy")

    reset = Draft(rules, seconds=30, clock=lambda: 0)
    reset.join(reset.code)
    reset.join(reset.code)
    reset.start(1)
    reset.reset(1)
    assert reset.phase == "lobby" and reset.players[1]["budget"] == rules["budget"]

    print("verify_draft: 10 auctions, 3 units + 2 items per seat, deploy and export OK")


if __name__ == "__main__":
    main()
