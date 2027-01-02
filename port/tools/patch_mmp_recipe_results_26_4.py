#!/usr/bin/env python3
"""Show the real product of a More Mekanism Processing recipe in JEI (in Mekanism-Suite-26.4.jar).

These recipes name their product by a tag and hand an Atomic Alloy to the recipe class they build on, as a stand-in. The
machines ask getOutput, which is overridden, and make the right item. JEI and the recipe book ask getOutputDisplay, or
result for a furnace, which are not, so every one of these recipes showed an Atomic Alloy as its product, and the real
products had no recipe.

Both now answer with the product that the machine makes.

Usage: patch_mmp_recipe_results_26_4.py --check|--apply|--self-test JAR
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
    "gisellevonbingen/mmp/common/crafting/BlastingTaggedOutputRecipe.class",
    "gisellevonbingen/mmp/common/crafting/ChemicalCrystallizerTaggedOutputRecipe.class",
    "gisellevonbingen/mmp/common/crafting/CrushingTaggedOutputRecipe.class",
    "gisellevonbingen/mmp/common/crafting/EnrichingTaggedOutputRecipe.class",
    "gisellevonbingen/mmp/common/crafting/InjectingTaggedOutputRecipe.class",
    "gisellevonbingen/mmp/common/crafting/PurifyingTaggedOutputRecipe.class",
    "gisellevonbingen/mmp/common/crafting/SmeltingTaggedOutputRecipe.class",
]

JAVA = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchMmpResults {
    static final String STACK = "net/minecraft/world/item/ItemStack", TEMPLATE = "net/minecraft/world/item/ItemStackTemplate",
            DISPLAY = "net/minecraft/world/item/crafting/display/SlotDisplay", SHOWN = DISPLAY + "$ItemStackSlotDisplay";

    static void require(boolean ok, String what) { if (!ok) throw new IllegalStateException("unknown code: " + what); }

    static boolean has(ClassNode c, String name, String desc) {
        for (MethodNode m : c.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static boolean patch(ClassNode c) {
        boolean furnace = c.superName.startsWith("net/minecraft/world/item/crafting/");
        String name = furnace ? "result" : "getOutputDisplay", desc = furnace ? "()L" + TEMPLATE + ";" : "()L" + DISPLAY + ";";
        if (has(c, name, desc)) return false;
        MethodNode m = new MethodNode(furnace ? Opcodes.ACC_PROTECTED : Opcodes.ACC_PUBLIC, name, desc, null, null);
        if (furnace) {
            // ItemStack s = getItemStackResult(); return s.isEmpty() ? super.result() : ItemStackTemplate.fromNonEmptyStack(s);
            require(has(c, "getItemStackResult", "()L" + STACK + ";"), "getItemStackResult");
            LabelNode empty = new LabelNode();
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, c.name, "getItemStackResult", "()L" + STACK + ";", false);
            m.visitVarInsn(Opcodes.ASTORE, 1);
            m.visitVarInsn(Opcodes.ALOAD, 1);
            m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false);
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, empty));
            m.visitVarInsn(Opcodes.ALOAD, 1);
            m.visitMethodInsn(Opcodes.INVOKESTATIC, TEMPLATE, "fromNonEmptyStack", "(L" + STACK + ";)L" + TEMPLATE + ";", false);
            m.visitInsn(Opcodes.ARETURN);
            m.instructions.add(empty);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{c.name, STACK}, 0, new Object[0]));
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitMethodInsn(Opcodes.INVOKESPECIAL, c.superName, name, desc, false);
        } else {
            // return new SlotDisplay.ItemStackSlotDisplay(getTemplateResult());
            require(has(c, "getTemplateResult", "()L" + TEMPLATE + ";"), "getTemplateResult");
            m.visitTypeInsn(Opcodes.NEW, SHOWN);
            m.visitInsn(Opcodes.DUP);
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, c.name, "getTemplateResult", "()L" + TEMPLATE + ";", false);
            m.visitMethodInsn(Opcodes.INVOKESPECIAL, SHOWN, "<init>", "(L" + TEMPLATE + ";)V", false);
        }
        m.visitInsn(Opcodes.ARETURN);
        c.methods.add(m);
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
    with tempfile.TemporaryDirectory(prefix="mmp_results_") as td:
        tmp = Path(td)
        source = tmp / "PatchMmpResults.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchMmpResults", *pairs],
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
    with tempfile.TemporaryDirectory(prefix="mmp_results_test_") as td:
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
