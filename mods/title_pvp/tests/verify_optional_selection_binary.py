"""Verify optional targeting against the supported stock Win64 executable."""

import hashlib
from pathlib import Path
import struct
import sys

import pefile
from capstone import CS_ARCH_X86, CS_MODE_64, Cs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import optional_host as host


STOCK_SHA256 = "20c99fb9fa78d9160f1b26bdb4fa5c66c8ec05bfc44387089247b03d23a1d889"
STOCK = (Path(__file__).resolve().parents[4] /
         "TRIANGLE_STRATEGY/Binaries/Win64/TRIANGLE_STRATEGY-Win64-Shipping.exe")


def verify(path: Path) -> None:
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != STOCK_SHA256:
            raise SystemExit(f"Unsupported executable: {path}")

    with pefile.PE(str(path), fast_load=True) as pe:
        read = pe.get_data

        def expect(rva, signature):
            expected = bytes.fromhex(signature)
            actual = read(rva, len(expected))
            if actual != expected:
                raise SystemExit(f"Unexpected bytes at RVA 0x{rva:X}: {actual.hex()}")

        def expect_target(rva, opcode, target):
            expect(rva, opcode)
            relative = rva + len(bytes.fromhex(opcode))
            displacement = struct.unpack("<i", read(relative, 4))[0]
            if relative + 4 + displacement != target:
                raise SystemExit(f"Unexpected target at RVA 0x{rva:X}")

        def expect_message(rva, call_rva, message):
            encoded = message.encode("utf-16-le") + bytes(2)
            expect(rva, "48 8d 15")
            displacement = struct.unpack("<i", read(rva + 3, 4))[0]
            expect(rva + 7 + displacement, encoded.hex())
            expect_target(call_rva, "e8", 0xEEF8A0)

        expect(0xDE9ECD, "48 8d 4f d0 b2 0f")
        expect_target(0xDE9ED3, "e8", 0xDF5790)
        expect_target(0xEDCFA9, "e9", 0xDEA9F0)
        entry, adapter = host.patches()
        for rva, original, _ in (entry, adapter):
            assert read(rva, len(original)) == original
        start, _, code = adapter
        ops = list(Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, start))
        assert sum(op.size for op in ops) == len(code)
        ai, player, confirm = ops[-3:]
        assert (ai.mnemonic, ai.op_str) == ("jmp", hex(host.NATIVE_AI))
        assert (player.mnemonic, player.op_str) == ("mov", "dl, 0xf")
        assert (confirm.mnemonic, confirm.op_str) == ("jmp", hex(host.NATIVE_CONFIRM))
        assert [(op.mnemonic, op.op_str) for op in ops if op.mnemonic in ("je", "jne")] == [
            ("je", hex(player.address)), ("jne", hex(ai.address)),
            ("je", hex(ai.address)), ("je", hex(player.address)),
        ]
        assert [(op.mnemonic, op.op_str) for op in ops if op.mnemonic in ("cmp", "call")] == [
            ("cmp", "al, 0x20"), ("cmp", "al, 0xd"), ("call", hex(host.FORCED_AI_STATUS)),
        ]

        for mode, confirm, cancel in (
            (0x1A, 0xDF598A, 0xDEA02D),
            (0x1D, 0xDF598A, 0xDEA031),
            (0x20, 0xDF5AB5, 0xDEA035),
        ):
            index = read(0xDF5C98 + mode - 0xA, 1)[0]
            expect(0xDF5C7C + 4 * index, struct.pack("<I", confirm).hex())
            expect(0xDEA73C + 4 * (mode - 0xA), struct.pack("<I", cancel).hex())

        expect_target(0xDF5A1E, "e8", 0xDDC6F0)
        # Rotation is read as a quaternion and converted before eight-way quantization.
        expect(0xDF599B, "0f 10 8f c0 01 00 00")
        expect_target(0xDF59C7, "e8", 0x13028F0)
        expect(0xDDC760, "0f c6 c0 55")
        expect(0x3B21E6C, struct.pack("<f", 360.0).hex())
        expect(0x3BC0C38, struct.pack("<f", 22.5).hex())
        expect(0x3BC0C3C, struct.pack("<f", 45.0).hex())
        expect(0xDDC80A, "bf 09 00 00 00")
        expect(0xDDC80F, "c7 44 24 20 00 04 02 05")
        expect(0xDDC819, "c7 44 24 24 01 06 03 07")
        expect(0xDDC824, "c6 44 24 28 00")
        expect(0xDF5A34, "88 41 6c")
        expect_message(0xDF5A5B, 0xDF5A71, "UNIT_WORK_END")
        expect(0xDF5AA6, "b2 1b")
        expect_target(0xDF5AAB, "e8", 0xDF25A0)
        expect(0xDF5A97, "b2 1e")
        expect_target(0xDF5A9C, "e8", 0xDF25A0)

        expect(0xDF5ACB, "bf 00 20 00 00")
        expect_target(0xDF5AE3, "e8", 0xF5E780)
        expect(0xDF5AE8, "84 c0")
        expect_target(0xDF5AEA, "0f 84", 0xDF5C66)
        expect(0xDF5B04, "89 41 7c")
        expect(0xDF5B0A, "89 81 80 00 00 00")
        expect(0xDF5B13, "89 81 84 00 00 00")
        expect_message(0xDF5B3D, 0xDF5B53, "UNIT_WORK_END")
        expect(0xDF5B66, "b2 21")
        expect_target(0xDF5B6B, "e8", 0xDF25A0)

        expect(0xDEA02D, "b2 1c")
        expect(0xDEA031, "b2 1f")
        expect_target(0xDEA045, "e8", 0xDED830)
        expect(0xDEA04A, "b2 22")
        expect_target(0xDEA054, "e8", 0xDF25A0)
        expect_message(0xDEA08A, 0xDEA0A0, "UNIT_WORK_CANCEL")

    print("Verified original confirmation and cancellation routes and the host AI dispatch adapter.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv) > 1 else STOCK)
