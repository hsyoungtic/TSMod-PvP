"""Find native Lua registration sites for selected stock binding names."""

import argparse
import re
import struct
from pathlib import Path

import capstone
import pefile


GROUPS = {
    "title": "OpenLevel ChangeBattleStart SetQuestBattleVariables GetLevelName CreateTeamMemberList SetupTestPlayUnits",
    "newgame": "NewGame RequestNewGame OnPreOpenNewGameLevel SetNewGameDifficulty InitializePrepareGameDataLoad",
    "pvp": ("ChangeUnitFriendlyType GetTeamId GetAIType ChangeBattleUnitMoveMode ChangeBattleUnitAttackMode "
            "SYS_DoBattleActionPanel GetCurrentAttackCommand IsInBattleUnitSelectActionTargetMode"),
}
STOCK_EXE = (Path(__file__).resolve().parents[3] / "TRIANGLE_STRATEGY"
             / "Binaries" / "Win64" / "TRIANGLE_STRATEGY-Win64-Shipping.exe")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", metavar="GROUP_OR_NAME", nargs="+", help="title, newgame, pvp, or a Lua binding name")
    parser.add_argument("--exe", type=Path, default=STOCK_EXE)
    args = parser.parse_args()
    names = {name for item in args.names for name in GROUPS.get(item, item).split()}
    pe = pefile.PE(str(args.exe), fast_load=True)
    data = pe.__data__
    section = next(section for section in pe.sections if section.Name.startswith(b".text"))
    code = section.get_data()
    hits = {
        pe.get_rva_from_offset(match.start() + 1): name
        for name in names
        for match in re.finditer(rb"\x00" + re.escape(name.encode("ascii")) + rb"\x00", data)
    }
    disassembler = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    for match in re.finditer(rb"[\x48-\x4f]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d](?=....)", code, re.S):
        offset = match.start()
        address = section.VirtualAddress + offset
        target = address + 7 + struct.unpack_from("<i", code, offset + 3)[0]
        if target in hits:
            print(hits[target], hex(target), hex(address))
            for instruction in disassembler.disasm(code[offset:offset + 32], address):
                print(" ", hex(instruction.address), instruction.mnemonic, instruction.op_str)


if __name__ == "__main__":
    main()
