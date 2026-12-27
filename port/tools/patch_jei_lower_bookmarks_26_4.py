#!/usr/bin/env python3
"""Moves JEI's bookmark list (the panel on the left, with its own page buttons) below the buttons at the top left.

  python port/tools/patch_jei_lower_bookmarks_26_4.py --check JEI-Suite-26.4.jar   exit 0 patched, 1 not patched, 2 wrong jar
  python port/tools/patch_jei_lower_bookmarks_26_4.py --apply JEI-Suite-26.4.jar   patch in place; a second run changes nothing

Every inventory screen has the FTB sidebar in that corner (two rows, down to y = 34) and below it the button of
Inventory Profiles Next (y = 52 to 62, from settings_top in config/inventoryprofilesnext/inventoryprofiles.json).
Neither mod tells JEI, so the page buttons and bookmarks covered them and took their clicks. The settings of JEI can
align the list to the top or bottom, but cannot keep space free: aligned to the bottom, a full page still covers them
when the window is 360 GUI pixels high or less.

One edit: BookmarkOverlayLayout.calculateDisplayArea, which gives the panel its space, returns
displayArea.cropRight(...).cropTop(TOP) instead of displayArea.cropRight(...). The bookmark button at the bottom left
stays where it is, and the item list on the right has a layout of its own.

If those buttons ever need more or less space, change TOP and run --apply again, also on a jar that is already patched.
"""
import argparse, copy, os, sys, zipfile

# GUI pixels kept free above the panel, at most 127. JEI adds 6, so the page buttons start at y = 64.
TOP = 58

LAYOUT = "mezz/jei/gui/overlay/bookmarks/BookmarkOverlayLayout"
RECT = "mezz/jei/common/util/ImmutableRect2i"

# Instructions, named as in the JVM specification.
BIPUSH, ARETURN, INVOKEVIRTUAL = b"\x10", b"\xb0", b"\xb6"


class Unexpected(Exception):
    """The class does not hold the code this patch was written for."""


def number(data, pos, size):
    return int.from_bytes(data[pos:pos + size], "big")


class ClassFile:
    """Just enough of the class file format to look up methods that are called and find the code of one."""

    # Bytes after the tag of a constant. Utf8 (tag 1) has its own length and the others have 4.
    SIZES = {5: 8, 6: 8, 7: 2, 8: 2, 15: 3, 16: 2, 19: 2, 20: 2}

    def __init__(self, data):
        self.data, self.constants = data, {}
        pos, index = 10, 1
        while index < number(data, 8, 2):
            tag = data[pos]
            size = 2 + number(data, pos + 1, 2) if tag == 1 else self.SIZES.get(tag, 4)
            self.constants[index] = (tag, data[pos + 1:pos + 1 + size])
            pos += 1 + size
            index += 2 if tag in (5, 6) else 1  # long and double use up two numbers
        self.body = pos

    def utf8(self, index):
        return self.constants[index][1][2:].decode("utf-8", "replace")

    def call(self, owner, name):
        """(operand of invokevirtual, constants of the owner and of the descriptor), or None if it is never called."""
        for index, (tag, body) in self.constants.items():
            if tag == 10:  # Methodref
                holder, signature = (self.constants[number(body, at, 2)][1] for at in (0, 2))
                if [self.utf8(number(part, 0, 2)) for part in (holder, signature)] == [owner, name]:
                    return index.to_bytes(2, "big"), body[:2], signature[2:]
        return None

    def code(self, method):
        """Position of the Code attribute of a method: max stack, max locals, code length, code."""
        pos = self.body + 6
        pos += 2 + 2 * number(self.data, pos, 2)  # interfaces
        for members in ("fields", "methods"):
            count = number(self.data, pos, 2)
            pos += 2
            for _ in range(count):
                name = self.utf8(number(self.data, pos + 2, 2))
                attributes = number(self.data, pos + 6, 2)
                pos += 8
                for _ in range(attributes):
                    if (members, name, self.utf8(number(self.data, pos, 2))) == ("methods", method, "Code"):
                        return pos + 6
                    pos += 6 + number(self.data, pos + 2, 4)
        raise Unexpected(f"no method {method}")

    def variables(self, end):
        """Positions of the entries (start, length, ...) in the debug tables of local variables, after the code."""
        if number(self.data, end, 2):
            raise Unexpected("the method has a try block")
        pos = end + 4
        for _ in range(number(self.data, end + 2, 2)):
            if self.utf8(number(self.data, pos, 2)) in ("LocalVariableTable", "LocalVariableTypeTable"):
                yield from range(pos + 8, pos + 8 + 10 * number(self.data, pos + 6, 2), 10)
            pos += 6 + number(self.data, pos + 2, 4)


def patch_layout(data):
    """return displayArea.cropRight(...) becomes return displayArea.cropRight(...).cropTop(TOP)."""
    cls = ClassFile(data)
    start = cls.code("calculateDisplayArea")
    size = number(data, start + 4, 4)
    end = start + 8 + size
    crop_right, crop_top = cls.call(RECT, "cropRight"), cls.call(RECT, "cropTop")
    if not crop_right:
        raise Unexpected("calculateDisplayArea does not call cropRight")
    old = INVOKEVIRTUAL + crop_right[0]

    if crop_top:
        head, tail = old + BIPUSH, INVOKEVIRTUAL + crop_top[0] + ARETURN
        if data[end - 9:end - 5] == head and data[end - 4:end] == tail:
            return data[:end - 5] + bytes([TOP]) + data[end - 4:]
    if data[end - 4:end] != old + ARETURN:
        raise Unexpected("calculateDisplayArea does not end with cropRight")

    # The new constants go to the end of the table: the name, the name with cropRight's descriptor, and the method.
    count = number(data, 8, 2)
    name, signature, method = (index.to_bytes(2, "big") for index in range(count, count + 3))
    constants = b"\x01\0\x07cropTop" + b"\x0c" + name + crop_right[2] + b"\x0a" + crop_right[1] + signature

    # The new code goes before the last instruction. Nothing jumps past it, so jumps and stack map frames stay right.
    call = BIPUSH + bytes([TOP]) + INVOKEVIRTUAL + method
    out = bytearray(data)  # edited from the end, so that the positions stay right
    for pos in cls.variables(end):
        if number(data, pos, 2) + number(data, pos + 2, 2) == size:  # used until the end, which moves
            out[pos + 2:pos + 4] = (number(data, pos + 2, 2) + len(call)).to_bytes(2, "big")
    out[end - 1:end - 1] = call
    out[start + 4:start + 8] = (size + len(call)).to_bytes(4, "big")
    out[start - 4:start] = (number(data, start - 4, 4) + len(call)).to_bytes(4, "big")
    out[cls.body:cls.body] = constants
    out[8:10] = (count + 3).to_bytes(2, "big")
    return bytes(out)


def rewrite(path, entry, new):
    """Writes the jar again with the changed entry. The rest keeps its order, dates and compression (the nested jar must
    stay uncompressed)."""
    part = path + ".tmp"
    try:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(part, "w") as target:
            for info in source.infolist():
                target.writestr(copy.copy(info), new if info.filename == entry else source.read(info))
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="exit with 1 if the jar is not patched")
    mode.add_argument("--apply", action="store_true", help="patch the jar in place")
    parser.add_argument("jar")
    args = parser.parse_args()

    entry = LAYOUT + ".class"
    try:
        with zipfile.ZipFile(args.jar) as jar:
            old = jar.read(entry)
        new = patch_layout(old)
        if new != old and args.apply:
            rewrite(args.jar, entry, new)
    except (OSError, KeyError, zipfile.BadZipFile, Unexpected) as e:
        print(f"ERROR: {args.jar}: {e}", file=sys.stderr)
        return 2

    if new == old:
        print(f"already patched: {args.jar}")
        return 0
    print(f"{'patched' if args.apply else 'not patched'}: {args.jar}")
    return 0 if args.apply else 1


if __name__ == "__main__":
    sys.exit(main())
