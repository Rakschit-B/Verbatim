"""Tiny Mach-O helpers for cross-building the Mac app on Linux: thin universal files to arm64 (each slice keeps its
own code signature, so the result stays valid on Apple Silicon) and list a binary's dylib dependencies."""
import struct
from pathlib import Path

FAT_MAGIC, FAT_MAGIC_64 = 0xCAFEBABE, 0xCAFEBABF
MH_MAGIC_64 = 0xFEEDFACF
CPU_ARM64 = 0x0100000C
LOAD_CMDS = {0xC, 0x80000018, 0x8000001F, 0x80000023}   # LOAD_DYLIB, LOAD_WEAK, REEXPORT, LAZY_LOAD


def kind(p: Path) -> str:
    try:
        with open(p, "rb") as f:
            head = f.read(8)
    except OSError:
        return ""
    if len(head) < 8:
        return ""
    be = struct.unpack(">I", head[:4])[0]
    if be in (FAT_MAGIC, FAT_MAGIC_64) and struct.unpack(">I", head[4:8])[0] < 20:   # not a Java class file
        return "fat"
    if struct.unpack("<I", head[:4])[0] == MH_MAGIC_64:
        return "macho"
    return ""


def thin(p: Path) -> bool:
    """Replace a universal file by its arm64 slice. Returns True when it changed."""
    data = p.read_bytes()
    magic, n = struct.unpack(">II", data[:8])
    off = 8
    for _ in range(n):
        if magic == FAT_MAGIC:
            cpu, _sub, o, size, _al = struct.unpack(">iiIII", data[off:off + 20])
            off += 20
        else:
            cpu, _sub, o, size, _al, _r = struct.unpack(">iiQQII", data[off:off + 32])
            off += 32
        if cpu == CPU_ARM64:
            mode = p.stat().st_mode
            p.write_bytes(data[o:o + size])
            p.chmod(mode)
            return True
    raise ValueError(f"{p}: no arm64 slice")


def deps(p: Path) -> list[str]:
    data = p.read_bytes()
    if struct.unpack("<I", data[:4])[0] != MH_MAGIC_64:
        return []
    ncmds = struct.unpack("<I", data[16:20])[0]
    off, out = 32, []
    for _ in range(ncmds):
        cmd, size = struct.unpack("<II", data[off:off + 8])
        if cmd in LOAD_CMDS:
            name_off = struct.unpack("<I", data[off + 8:off + 12])[0]
            raw = data[off + name_off:off + size]
            out.append(raw.split(b"\0", 1)[0].decode())
        off += size
    return out
