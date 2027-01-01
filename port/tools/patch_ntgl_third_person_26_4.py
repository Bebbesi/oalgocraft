#!/usr/bin/env python3
"""Show NTGL's guns in their colours and in the hand in third person (Firearms-Suite-26.4.jar).

Two mistakes of the port to MC 26.4:
1. GeckoLib calls GeoItemRenderer.submit(state, poseStack, collector, outlineColor). NTGL's ProxyItemRenderer took the
   last number for the light, and it is 0 without an outline. So the guns were black in the hand of a player seen from
   outside, and as icons. It now reads the light from the render state.
2. ItemInHandLayerMixin draws a gun only if the stack is the same object as the one the player holds. MC 26.4 gives the
   layer a copy, so NTGL never placed its guns itself and they floated beside the hand. It now compares the contents.

Usage: patch_ntgl_third_person_26_4.py --check|--apply|--self-test JAR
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
    "com/nukateam/geo/render/ProxyItemRenderer.class",
    "com/nukateam/ntgl/mixin/ntgl/client/ItemInHandLayerMixin.class",
]

JAVA = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchNtglThirdPerson {
    static final String STATE = "com/geckolib/renderer/base/GeoRenderState";
    static final String STACK = "net/minecraft/world/item/ItemStack";

    static MethodNode method(ClassNode c, String name, String start) {
        MethodNode found = null;
        for (MethodNode m : c.methods)
            if (m.name.equals(name) && m.desc.startsWith(start)) {
                if (found != null) throw new IllegalStateException(name + " is there twice");
                found = m;
            }
        if (found == null) throw new IllegalStateException(name + " not found");
        return found;
    }

    static MethodInsnNode call(MethodNode m, String owner, String name) {
        MethodInsnNode found = null;
        for (AbstractInsnNode i : m.instructions)
            if (i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name)) {
                if (found != null) throw new IllegalStateException(name + " is called twice");
                found = x;
            }
        return found;
    }

    static AbstractInsnNode next(AbstractInsnNode i) {
        do i = i.getNext(); while (i != null && i.getOpcode() < 0);
        return i;
    }

    /** The light is the last argument of the call that draws the gun. */
    static boolean light(ClassNode c) {
        MethodNode m = method(c, "submit", "(L" + STATE + ";");
        if (call(m, STATE, "getPackedLight") != null) return false;
        MethodInsnNode draw = call(m, "com/nukateam/geo/render/DynamicGeoItemRenderer", "render");
        if (draw == null || !(draw.getPrevious() instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ILOAD || v.var != 4)
            throw new IllegalStateException("submit has unknown code");
        m.instructions.insertBefore(v, new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.set(v, new MethodInsnNode(Opcodes.INVOKEINTERFACE, STATE, "getPackedLight", "()I", true));
        return true;
    }

    static boolean sameStack(ClassNode c) {
        MethodNode m = method(c, "ntgl$submitArmWithItem", "(");
        if (call(m, STACK, "matches") != null) return false;
        JumpInsnNode compare = null;
        for (AbstractInsnNode i : m.instructions)
            if (i instanceof MethodInsnNode x && x.name.equals("getItemInHand") && next(i) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) {
                if (compare != null) throw new IllegalStateException("the stacks are compared twice");
                compare = j;
            }
        if (compare == null) throw new IllegalStateException("ntgl$submitArmWithItem has unknown code");
        m.instructions.insertBefore(compare, new MethodInsnNode(Opcodes.INVOKESTATIC, STACK, "matches", "(L" + STACK + ";L" + STACK + ";)Z", false));
        m.instructions.set(compare, new JumpInsnNode(Opcodes.IFNE, compare.label));
        return true;
    }

    public static void main(String[] args) throws Exception {
        for (int a = 0; a < args.length; a += 2) {
            ClassNode c = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[a]))).accept(c, ClassReader.EXPAND_FRAMES);
            if (!(c.name.endsWith("ProxyItemRenderer") ? light(c) : sameStack(c))) continue;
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
    with tempfile.TemporaryDirectory(prefix="ntgl_third_person_") as td:
        tmp = Path(td)
        source = tmp / "PatchNtglThirdPerson.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchNtglThirdPerson", *pairs],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return {name: out.read_bytes() for name, out in results.items() if out.exists()}


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_classes({name: zf.read(name) for name in TARGETS})
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if not patched:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    rewrite_jar_atomic(jar, patched)
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target classes differ."""
    with tempfile.TemporaryDirectory(prefix="ntgl_third_person_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and old.namelist() == new.namelist()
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
