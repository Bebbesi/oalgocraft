#!/usr/bin/env python3
"""Make the commands of Valkyrien Skies that take a ship work on Minecraft 26.4.

ShipArgument and the commands /vs teleport and /vs scale use net.minecraft.commands.SharedSuggestionProvider, which
Minecraft 26.4 no longer has. The first use ends with a NoClassDefFoundError.

The classes never call a method of that interface: they only pass the command source on as this type. So the patch
renames the type to java.lang.Object in the constant pools. VSCommandsKt.getShipWorld still checks the real type.

Usage:
  python port/tools/patch_swarm_v24_vs2_ship_commands_26_4.py --check <VS2-Suite-26.4.jar>
  python port/tools/patch_swarm_v24_vs2_ship_commands_26_4.py --apply <VS2-Suite-26.4.jar>
Exit code: 0 up to date or applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic

FOLDER = "org/valkyrienskies/mod/common/command/"
OLD, NEW = b"net/minecraft/commands/SharedSuggestionProvider", b"java/lang/Object"
# Size of each kind of constant after its tag. Long (5) and Double (6) take two places.
SIZES = {3: 4, 4: 4, 5: 8, 6: 8, 7: 2, 8: 2, 9: 4, 10: 4, 11: 4, 12: 4, 15: 3, 16: 2, 17: 4, 18: 4, 19: 2, 20: 2}


def rename_type(data: bytes) -> bytes:
    """Return the class with the old type name replaced in all its text constants."""
    count = struct.unpack_from(">H", data, 8)[0]
    out, at, index = bytearray(data[:10]), 10, 1
    while index < count:
        tag = data[at]
        if tag == 1:
            end = at + 3 + struct.unpack_from(">H", data, at + 1)[0]
            text = data[at + 3:end].replace(OLD, NEW)
            out += struct.pack(">BH", 1, len(text)) + text
        else:
            end = at + 1 + SIZES[tag]
            out += data[at:end]
        at = end
        index += 2 if tag in (5, 6) else 1
    return bytes(out + data[at:])


def find_changes(jar: Path) -> dict[str, bytes]:
    """Return the classes that still use the old type, already changed."""
    with zipfile.ZipFile(jar) as archive:
        classes = {name: archive.read(name) for name in archive.namelist()
                   if name.startswith(FOLDER) and name.endswith(".class")}
    if not classes:
        raise RuntimeError(f"{jar.name} has no classes in {FOLDER}")
    return {name: rename_type(data) for name, data in classes.items() if OLD in data}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()
    try:
        changes = find_changes(args.jar)
        if changes and args.apply:
            rewrite_jar_atomic(args.jar, changes)
    except (OSError, RuntimeError, zipfile.BadZipFile) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    print(f"{args.jar.name}: {len(changes)} classes {'pending' if args.check else 'patched'}")
    return 1 if changes and args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
