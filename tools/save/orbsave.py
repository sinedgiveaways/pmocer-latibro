# /// script
# requires-python = ">=3.11"
# ///
"""Reads and edits Orbitals' save files (Unreal GVAS): the checkpoint the game resumes at.

Why: the owner plays alone and cannot reach the later places of a two-player game to test them. The game's AutoSave
holds `LastCheckpointName` (where Continue puts the players, "AsteroidFields - DMCDoorFirstTime") and
`LastMainCheckpointName` (the last main one, "AsteroidFields - FirstArrival"), both NameProperty at the top level of
BP_OrbSaveGame. Changing them is the first test of moving through the game without playing it. Measured on the owner's
AutoSave of 30/11/2026 (GVAS 3, UE 5.6, tag format with an inner type count): a NameProperty is its name, the type
"NameProperty", an int32 0 (no inner types), the int32 size of the value, a flags byte, then the value as an FString.

Usage (from the game folder, with the Python the setup installed):
  setup\\python\\python.exe orbsave.py show profile\\save\\<id>\\AutoSave
  setup\\python\\python.exe orbsave.py set  profile\\save\\<id>\\AutoSave "AsteroidFields - FirstArrival" [--main NAME]
`set` writes a copy of the file beside it first (<file>.bak, kept if it exists). Edit with the game closed.
"""

import argparse
import shutil
import struct
import sys
from pathlib import Path

PROPS = ("LastCheckpointName", "LastMainCheckpointName")


def fstring(s: str) -> bytes:
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<i", len(b)) + b


def read_fstring(d: bytes, o: int) -> tuple[str, int]:
    (n,) = struct.unpack_from("<i", d, o)
    if n < 0:
        return d[o + 4 : o + 4 - 2 * n].decode("utf-16-le").rstrip("\0"), o + 4 - 2 * n
    return d[o + 4 : o + 4 + n].rstrip(b"\0").decode("utf-8", "replace"), o + 4 + n


def find_name_prop(d: bytes, prop: str) -> tuple[int, int, int, str] | None:
    """(offset of the size field, offset of the value, end of the value, value) of a top-level NameProperty."""
    key = fstring(prop) + fstring("NameProperty")
    at = d.find(key)
    if at < 0:
        return None
    o = at + len(key)
    (inner,) = struct.unpack_from("<i", d, o)
    if inner != 0:
        raise ValueError(f"{prop}: {inner} inner types, not a plain NameProperty")
    size_at = o + 4
    (size,) = struct.unpack_from("<i", d, size_at)
    value_at = size_at + 4 + 1  # the flags byte
    value, end = read_fstring(d, value_at)
    if end - value_at != size:
        raise ValueError(f"{prop}: size {size} but the value takes {end - value_at} bytes")
    return size_at, value_at, end, value


def show(path: Path) -> int:
    d = path.read_bytes()
    if d[:4] != b"GVAS":
        print(f"{path}: not an Unreal save (GVAS)", file=sys.stderr)
        return 1
    for p in PROPS:
        f = find_name_prop(d, p)
        print(f"{p}: {f[3]!r}" if f else f"{p}: absent")
    return 0


def add_name(d: bytes, prop: str, value: str) -> bytes:
    """The property added at the top level, before the last "None" (the end of BP_OrbSaveGame's properties): a save
    whose checkpoint is None leaves it out (Unreal writes no property at its default; the owner's save of 01/12/2026,
    after the story's cutscenes)."""
    end = d.rfind(fstring("None"))
    if end < 0:
        raise ValueError("no end of properties in this save")
    v = fstring(value)
    p = fstring(prop) + fstring("NameProperty") + struct.pack("<ii", 0, len(v)) + b"\0" + v
    return d[:end] + p + d[end:]


def set_name(d: bytes, prop: str, value: str) -> bytes:
    f = find_name_prop(d, prop)
    if not f:
        return add_name(d, prop, value)
    size_at, value_at, end, _ = f
    v = fstring(value)
    return d[:size_at] + struct.pack("<i", len(v)) + d[size_at + 4 : value_at] + v + d[end:]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["show", "set"])
    ap.add_argument("save", type=Path, help="the AutoSave file (profile/save/<id>/AutoSave)")
    ap.add_argument("checkpoint", nargs="?", help="set: the new LastCheckpointName")
    ap.add_argument("--main", help="set: the new LastMainCheckpointName too")
    a = ap.parse_args()
    if a.command == "show":
        return show(a.save)
    if not a.checkpoint:
        ap.error("set needs the checkpoint name")
    d = a.save.read_bytes()
    try:
        d = set_name(d, "LastCheckpointName", a.checkpoint)
        if a.main:
            d = set_name(d, "LastMainCheckpointName", a.main)
    except ValueError as e:
        print(f"orbsave: {e}", file=sys.stderr)
        return 1
    bak = a.save.with_name(a.save.name + ".bak")
    if not bak.exists():
        shutil.copy2(a.save, bak)
    a.save.write_bytes(d)
    return show(a.save)


if __name__ == "__main__":
    sys.exit(main())
