#!/usr/bin/env python3
"""Repair the screens of three Goety items (in Magic-Suite-26.4.jar).

Brew Bag and Eternal Cauldron: the icon of an empty slot was pink and black. Since 26.x such icons come from the interface
pictures in textures/gui/sprites, and the two icons were only in textures/item. They are copied there.
Focus Pack: the window is 227 pixels high, but the screen was made with the standard 166, so the lower part of the inventory
was cut off and the word Inventory lay over the focuses.

Usage: patch_goety_bag_screens_26_4.py --check|--apply|--self-test JAR
Exit code of --check: 0 patched, 1 not patched, 2 the jar is not what the script expects.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

TARGETS = [
    "com/Polarice3/Goety/client/gui/screen/inventory/FocusPackScreen.class",
]
ICONS = "assets/goety/textures/"
# new file -> file in the jar with the same picture
COPIES = {
    f"{ICONS}gui/sprites/item/{name}.png": f"{ICONS}item/{name}.png" for name in ("empty_slot_brew", "empty_slot_potion")
}

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchGoetyBags {
    static void require(boolean ok, String what) { if (!ok) throw new IllegalStateException("unknown code: " + what); }

    static MethodNode method(ClassNode c, String name) {
        MethodNode found = null;
        for (MethodNode m : c.methods) if (m.name.equals(name) && (m.access & Opcodes.ACC_BRIDGE) == 0) { require(found == null, name + " exists twice"); found = m; }
        require(found != null, c.name + "." + name);
        return found;
    }

    static AbstractInsnNode next(AbstractInsnNode i) { do i = i.getNext(); while (i != null && i.getOpcode() < 0); return i; }

    static AbstractInsnNode previous(AbstractInsnNode i) { do i = i.getPrevious(); while (i != null && i.getOpcode() < 0); return i; }

    static boolean calls(AbstractInsnNode i, String owner, String name) {
        return i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name);
    }

    static boolean patch(ClassNode c) {
        MethodNode m = method(c, "<init>");
        MethodInsnNode parent = null;
        for (AbstractInsnNode i : m.instructions) if (parent == null && calls(i, c.superName, "<init>")) parent = (MethodInsnNode) i;
        require(parent != null, "super call");
        if (parent.desc.endsWith("II)V")) return false;
        InsnList size = new InsnList();
        size.add(new IntInsnNode(Opcodes.SIPUSH, 176));
        size.add(new IntInsnNode(Opcodes.SIPUSH, 227));
        m.instructions.insertBefore(parent, size);
        parent.desc = parent.desc.replace(")V", "II)V");
        return true;
    }

    public static void main(String[] args) throws Exception {
        for (int a = 0; a < args.length; a += 2) {
            ClassNode c = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[a]))).accept(c, ClassReader.EXPAND_FRAMES);
            if (!patch(c)) continue;
            ClassWriter w = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            c.accept(w);
            ClassNode out = new ClassNode();
            new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
            for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
            Files.write(Path.of(args[a + 1]), w.toByteArray());
        }
    }
}
"""


def patch_classes(classes: dict[str, bytes]) -> dict[str, bytes]:
    """Return the classes that still need the change, patched."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="goety_bags_") as td:
        tmp = Path(td)
        source = tmp / "PatchGoetyBags.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchGoetyBags", *pairs],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return {name: out.read_bytes() for name, out in results.items() if out.exists()}


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_classes({name: zf.read(name) for name in TARGETS})
            names = set(zf.namelist())
            added = {new: zf.read(old) for new, old in COPIES.items() if new not in names}
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if not patched and not added:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    with zipfile.ZipFile(jar, "a", zipfile.ZIP_DEFLATED) as zf:
        for name, data in added.items():
            zf.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data)
    rewrite_jar_atomic(jar, patched)
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target classes differ."""
    with tempfile.TemporaryDirectory(prefix="goety_bags_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and set(new.namelist()) - set(old.namelist()) <= set(COPIES)
            ok = ok and all(n in TARGETS or old.read(n) == new.read(n) for n in old.namelist())
    print("SELF_TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()
    return self_test(args.jar) if args.self_test else run(args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
