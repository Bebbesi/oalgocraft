#!/usr/bin/env python3
"""Keeps JEI's bookmark list (the panel on the left, with its own page buttons) closed until the player opens it.

  python scripts/patch_jei_hide_bookmarks.py --check JEI-Suite-26.4.jar   exit 0 patched, 1 not patched, 2 wrong jar
  python scripts/patch_jei_hide_bookmarks.py --apply JEI-Suite-26.4.jar   patch in place; a second run changes nothing

JEI 32.4 cannot save this choice. The list is on at every game start, and any added bookmark turns it on again: the
key for that is A, so one stray key press over the items is enough, and AE2 addons add bookmarks too. Two edits:

- ClientToggleState: the list is off at game start.
- BookmarkOverlay: a change to the bookmarks still closes the list when none are left, but no longer opens it.

The bookmark button at the bottom left and its key binding still open the list, and bookmarks work as before. The item
list on the right has a switch of its own (overlayEnabled), which is not touched.

Only the standard library is needed: both edits keep the length of the code, so they are a few bytes in the class files.
"""
import argparse, copy, os, sys, zipfile

TOGGLE_STATE = "mezz/jei/common/config/ClientToggleState"
OVERLAY = "mezz/jei/gui/overlay/bookmarks/BookmarkOverlay"

# Instructions, named as in the JVM specification.
ICONST_0, ICONST_1, POP, RETURN = b"\x03", b"\x04", b"\x57", b"\xb1"
ALOAD_0, ALOAD_1, ALOAD_2 = b"\x2a", b"\x2b", b"\x2c"
IFNE, GOTO = b"\x9a", b"\xa7"
PUTFIELD, INVOKEVIRTUAL, INVOKEINTERFACE = b"\xb5", b"\xb6", b"\xb9"


class Unexpected(Exception):
    """The class does not hold the code this patch was written for."""


def number(data, pos, size):
    return int.from_bytes(data[pos:pos + size], "big")


class ClassFile:
    """Just enough of the class file format to look up members and find the code of the methods."""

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

    def member(self, owner, name, descriptor):
        """The operand of an instruction that refers to this field or method."""
        for index, (tag, body) in self.constants.items():
            if tag in (9, 10, 11):
                holder, signature = (self.constants[number(body, at, 2)][1] for at in (0, 2))
                found = [self.utf8(number(holder, 0, 2))] + [self.utf8(number(signature, at, 2)) for at in (0, 2)]
                if found == [owner, name, descriptor]:
                    return index.to_bytes(2, "big")
        raise Unexpected(f"no use of {owner}.{name}{descriptor}")

    def attributes(self, pos):
        """({name: (start, size)}, end) of the attribute table at pos."""
        table, count = {}, number(self.data, pos, 2)
        pos += 2
        for _ in range(count):
            size = number(self.data, pos + 2, 4)
            table[self.utf8(number(self.data, pos, 2))] = (pos + 6, size)
            pos += 6 + size
        return table, pos

    def code(self):
        """(start, size) of the Code attribute of every method that has one."""
        pos = self.body + 6
        pos += 2 + 2 * number(self.data, pos, 2)  # interfaces
        for is_method in (False, True):  # the fields come first
            count = number(self.data, pos, 2)
            pos += 2
            for _ in range(count):
                table, pos = self.attributes(pos + 6)
                if is_method and "Code" in table:
                    yield table["Code"]


def patch_toggle_state(data):
    """bookmarkOverlayEnabled = true becomes false, in both constructors."""
    field = PUTFIELD + ClassFile(data).member(TOGGLE_STATE, "bookmarkOverlayEnabled", "Z")
    on, off = ALOAD_0 + ICONST_1 + field, ALOAD_0 + ICONST_0 + field
    if (data.count(on), data.count(off)) not in ((2, 0), (0, 2)):
        raise Unexpected("bookmarkOverlayEnabled does not start as true in two constructors")
    return data.replace(on, off)


def patch_overlay(data):
    """In the listener for bookmark changes, toggleState.setBookmarkEnabled(!bookmarkList.isEmpty()) becomes
    if (bookmarkList.isEmpty()) toggleState.setBookmarkEnabled(false)."""
    cls = ClassFile(data)
    is_empty = INVOKEVIRTUAL + cls.member("mezz/jei/gui/bookmarks/BookmarkList", "isEmpty", "()Z")
    set_enabled = INVOKEINTERFACE + cls.member("mezz/jei/common/config/IClientToggleState", "setBookmarkEnabled", "(Z)V")
    mark_dirty = INVOKEVIRTUAL + cls.member(OVERLAY, "markScreenPropertiesDirty", "()V")

    head = ALOAD_1 + ALOAD_2 + is_empty + IFNE + b"\0\x07"                       # offset 0, jumps to 12
    old = head + ICONST_1 + GOTO + b"\0\x04"                                     # offset 8, jumps to 13: call with true
    new = head + POP + GOTO + b"\0\x09"                                          # offset 8, jumps to 18: no call
    tail = ICONST_0 + set_enabled + b"\x02\0" + ALOAD_0 + mark_dirty + RETURN    # offsets 12, 13, 18, 19 and 22

    methods = [(start, size, data[start + 8:start + 8 + number(data, start + 4, 4)]) for start, size in cls.code()]
    if any(code == new + tail for _, _, code in methods):
        return data
    listeners = [(start, size) for start, size, code in methods if code == old + tail]
    if len(listeners) != 1:
        raise Unexpected(f"found {len(listeners)} listeners for bookmark changes instead of 1")
    start, size = listeners[0]

    # Offset 18 is a new jump target, so the JVM wants a stack map frame there. The last one so far is at offset 13.
    code_end = start + 8 + len(old + tail)
    table, _ = cls.attributes(code_end + 2 + 8 * number(data, code_end, 2))
    frames, frames_size = table["StackMapTable"]
    same_frame = bytes([18 - 13 - 1])
    out = bytearray(data)  # edited from the end, so that the positions stay right
    out[frames + frames_size:frames + frames_size] = same_frame
    out[frames:frames + 2] = (number(data, frames, 2) + 1).to_bytes(2, "big")
    out[frames - 4:frames] = (frames_size + 1).to_bytes(4, "big")
    out[start + 8:code_end] = new + tail
    out[start - 4:start] = (size + 1).to_bytes(4, "big")
    return bytes(out)


PATCHES = {TOGGLE_STATE + ".class": patch_toggle_state, OVERLAY + ".class": patch_overlay}


def rewrite(path, changed):
    """Writes the jar again with the changed entries. The rest keeps its order, dates and compression (the nested jar
    must stay uncompressed)."""
    part = path + ".tmp"
    try:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(part, "w") as target:
            for info in source.infolist():
                data = changed.get(info.filename)
                target.writestr(copy.copy(info), source.read(info) if data is None else data)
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

    try:
        with zipfile.ZipFile(args.jar) as jar:
            old = {name: jar.read(name) for name in PATCHES}
        changed = {name: new for name, patch in PATCHES.items() if (new := patch(old[name])) != old[name]}
        if changed and args.apply:
            rewrite(args.jar, changed)
    except (OSError, KeyError, zipfile.BadZipFile, Unexpected) as e:
        print(f"ERROR: {args.jar}: {e}", file=sys.stderr)
        return 2

    if not changed:
        print(f"already patched: {args.jar}")
        return 0
    print(f"{'patched' if args.apply else 'not patched'}: {args.jar} ({', '.join(changed)})")
    return 0 if args.apply else 1


if __name__ == "__main__":
    sys.exit(main())
