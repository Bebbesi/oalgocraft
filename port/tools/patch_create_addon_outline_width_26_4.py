#!/usr/bin/env python3
"""Stop the crash when the outline of a Create add-on block is drawn (in Create-Suite-26.4.jar).

Since Minecraft 26.x every point of a line needs a line width. Looking at a boiler or another block with its own outline
from Steam 'n' Rails closed the game: IllegalStateException: Missing elements in vertex, in IHasCustomOutline.drawLine.
Nine more places in the jar draw their lines in the same way: shield generators, struts and cables, cogwheel chains, ropes,
throttle levers and the outline box of Create. The patch sets a width of 2 after every setNormal in them. Where a buffer
has no line width, Minecraft ignores the call.
patch_swarm_v23_create_lines_linewidth_26_4.py does the same for tracks and hypertubes.

Usage: patch_create_addon_outline_width_26_4.py --check|--apply|--self-test JAR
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

METHODS = {
    "com/anton/shieldgenerators/ShieldGeneratorRenderer": "renderLine",
    "com/cake/struts/content/shape/CableStrutConnectionShape": "line",
    "com/cake/struts/content/shape/DefaultStrutConnectionShape": "line",
    "com/cake/struts/content/shape/StrutInteractionHandler": "drawAttachmentEdge",
    "com/cake/struts/internal/microliner/MicrolinerOutline": "renderLine",
    "com/kipti/bnb/content/kinetics/cogwheel_chain/shape/CogwheelChainWholeShape": "line",
    "com/railwayteam/railways/mixin_interfaces/IHasCustomOutline": "drawLine",
    "com/simibubi/create/foundation/compat/oalgo/OalgoAbiBridge": "drawEdge",
    "dev/simulated_team/simulated/content/blocks/rope/strand/client/RopeStrandRenderer": "renderOutline",
    "dev/simulated_team/simulated/content/blocks/throttle_lever/ThrottleLeverRenderer": "lambda$renderShape$0",
}
TARGETS = [f"{name}.class" for name in METHODS]

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchOutlineWidth {
    static void require(boolean ok, String what) { if (!ok) throw new IllegalStateException("unknown code: " + what); }

    static MethodNode method(ClassNode c, String name) {
        MethodNode found = null;
        for (MethodNode m : c.methods) if (m.name.equals(name) && (m.access & Opcodes.ACC_BRIDGE) == 0) { require(found == null, name + " exists twice"); found = m; }
        require(found != null, c.name + "." + name);
        return found;
    }

    static final String VERTICES = "com/mojang/blaze3d/vertex/VertexConsumer";

    static boolean calls(AbstractInsnNode i, String name) {
        return i instanceof MethodInsnNode x && x.owner.equals(VERTICES) && x.name.equals(name);
    }

    static boolean patch(ClassNode c, String name) {
        MethodNode m = method(c, name);
        int points = 0, widths = 0;
        for (AbstractInsnNode i : m.instructions) { if (calls(i, "setNormal")) points++; if (calls(i, "setLineWidth")) widths++; }
        require(points == 2 && (widths == 0 || widths == 2), c.name + "." + name);
        if (widths == 2) return false;
        for (AbstractInsnNode i : m.instructions.toArray()) {
            if (!calls(i, "setNormal")) continue;
            InsnList add = new InsnList();
            add.add(new InsnNode(Opcodes.FCONST_2));
            add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VERTICES, "setLineWidth", "(F)L" + VERTICES + ";", true));
            m.instructions.insert(i, add);
        }
        return true;
    }

    public static void main(String[] args) throws Exception {
        for (int a = 0; a < args.length; a += 3) {
            ClassNode c = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[a]))).accept(c, ClassReader.EXPAND_FRAMES);
            if (!patch(c, args[a + 2])) continue;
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
    with tempfile.TemporaryDirectory(prefix="create_outline_width_") as td:
        tmp = Path(td)
        source = tmp / "PatchOutlineWidth.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out", METHODS[name.removesuffix(".class")]]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchOutlineWidth", *pairs],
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
    with tempfile.TemporaryDirectory(prefix="create_outline_width_test_") as td:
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
