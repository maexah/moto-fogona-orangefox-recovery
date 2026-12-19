#!/usr/bin/env python3
"""Generate assets/foxkeyring: tiny static AArch64 ELF that adds a keyring named
"fscrypt" to the calling process's session keyring.

syscall: add_key("keyring", "fscrypt", NULL, 0, KEY_SPEC_SESSION_KEYRING)
Exit code 0 regardless of add_key result (EEXIST is fine).

Usage: python3 tools/make_foxkeyring.py [output_path]
"""
import os
import struct
import sys

DEFAULT_OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "assets", "foxkeyring")


def movz(rd, imm):
    return 0xD2800000 | ((imm & 0xFFFF) << 5) | rd


def movn(rd, imm):
    return 0x92800000 | ((imm & 0xFFFF) << 5) | rd


def adr(rd, off):
    imm = off
    immlo = imm & 3
    immhi = (imm >> 2) & 0x7FFFF
    return (immlo << 29) | (0x10 << 24) | (immhi << 5) | rd


SVC = 0xD4000001


def build():
    code = [
        adr(0, 0x28 - 0x00),   # x0 -> "keyring"
        adr(1, 0x30 - 0x04),   # x1 -> "fscrypt"
        movz(2, 0),            # x2 = NULL payload
        movz(3, 0),            # x3 = 0 payload length
        movn(4, 2),            # x4 = -3 (KEY_SPEC_SESSION_KEYRING)
        movz(8, 217),          # x8 = __NR_add_key (arm64)
        SVC,
        movz(0, 0),            # x0 = 0
        movz(8, 93),           # x8 = __NR_exit (arm64)
        SVC,
    ]
    code_b = b"".join(struct.pack("<I", w) for w in code)
    assert len(code_b) == 0x28
    strings = b"keyring\0" + b"fscrypt\0"
    assert len(strings) == 16
    text = code_b + strings
    code_off = 0x100
    vaddr = 0x400000
    entry = vaddr + code_off
    ehdr = bytearray(64)
    ehdr[0:4] = b"\x7fELF"
    ehdr[4] = 2   # ELFCLASS64
    ehdr[5] = 1   # little endian
    ehdr[6] = 1   # ELF version
    struct.pack_into("<HHIQQQIHHHHHH", ehdr, 16,
                     2, 183, 1, entry, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, vaddr, vaddr,
                       code_off + len(text), code_off + len(text), 0x1000)
    out = bytes(ehdr) + phdr + b"\0" * (code_off - (64 + 56)) + text
    return out


if __name__ == "__main__":
    out_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    data = build()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(data)
    os.chmod(out_path, 0o755)
    print(f"wrote {out_path} ({len(data)} bytes)")
