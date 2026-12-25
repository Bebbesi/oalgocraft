#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Tinkers MaterialValueIngredient unbound tag errors (MC 26.4).

Fixes the JEI startup error in Tinkers-Suite-26.4.jar:
  IllegalStateException: Trying to access unbound tag 'TagKey[minecraft:item / c:ingots/copper]'
    at net.minecraft.world.item.crafting.Ingredient.items(Ingredient.java:70)
    at slimeknights.tconstruct.library.recipe.ingredient.MaterialValueIngredient.lambda$items$0(MaterialValueIngredient.java:75)
    <- Ingredient.updateCustomIngredientValues <- Ingredient.isEmpty
    <- ShapedMaterialsExtension.create <- VanillaPlugin.registerRecipes

Mirrors Mantle's own LazyTagIngredient.items() and LazyTagIngredient.display():
  1. MaterialValueIngredient.lambda$items$0(MaterialRecipe):
     Catch IllegalStateException and return Stream.empty().
  2. MaterialValueIngredient.lambda$display$0(MaterialRecipe):
     Catch IllegalStateException and return SlotDisplay$Empty.INSTANCE.

Uses OW2 ASM 9.x with EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames
(zero COMPUTE_FRAMES), verified with BasicVerifier + CheckClassAdapter.

Usage:
  python -B port/tools/patch_w2_tcon_material_value_tag_26_4.py --check <jar_or_mods_dir>
  python -B port/tools/patch_w2_tcon_material_value_tag_26_4.py --apply <jar_or_mods_dir>
  python -B port/tools/patch_w2_tcon_material_value_tag_26_4.py --self-test <jar_or_mods_dir>

Exit code: 0 ok/patched/already-patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_game_classpath, find_java_tool, rewrite_jar_atomic, sha256_file

JAR_NAME = "Tinkers-Suite-26.4.jar"
TARGET_CLASS = "slimeknights/tconstruct/library/recipe/ingredient/MaterialValueIngredient.class"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTconMaterialValueTag {
    private static final String MARKER = "oalgo$w2TconMvTag";
    private static final String MATERIAL_RECIPE = "slimeknights/tconstruct/library/recipe/material/MaterialRecipe";
    private static final String ISE = "java/lang/IllegalStateException";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String SLOT_DISPLAY_EMPTY = "net/minecraft/world/item/crafting/display/SlotDisplay$Empty";
    private static final String ITEMS_LAMBDA_DESC = "(L" + MATERIAL_RECIPE + ";)Ljava/util/stream/Stream;";
    private static final String DISPLAY_LAMBDA_DESC =
        "(L" + MATERIAL_RECIPE + ";)Lnet/minecraft/world/item/crafting/display/SlotDisplay;";

    private static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (MARKER.equals(mn.name) && "()V".equals(mn.desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            MARKER,
            "()V",
            null,
            null
        );
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasIseCatch(MethodNode mn) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (ISE.equals(tcb.type)) return true;
        }
        return false;
    }

    private static boolean isPatched(ClassNode cn) {
        MethodNode itemsLam = findMethod(cn, "lambda$items$0", ITEMS_LAMBDA_DESC);
        MethodNode dispLam = findMethod(cn, "lambda$display$0", DISPLAY_LAMBDA_DESC);
        return hasMarker(cn) && hasIseCatch(itemsLam) && hasIseCatch(dispLam);
    }

    private static void wrapReturnWithIseFallback(MethodNode mn, AbstractInsnNode fallbackInsn, String expectedCallOwner, String expectedCallName) {
        if (hasIseCatch(mn)) return;
        boolean foundCall = false;
        AbstractInsnNode retNode = null;
        int retCount = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && expectedCallOwner.equals(mi.owner)
                    && expectedCallName.equals(mi.name)) {
                foundCall = true;
            } else if (insn.getOpcode() == Opcodes.ARETURN) {
                retNode = insn;
                retCount++;
            }
        }
        if (!foundCall || retCount != 1 || retNode == null) {
            throw new IllegalStateException(
                "Unexpected shape in " + mn.name + mn.desc
                + ": foundCall=" + foundCall + " retCount=" + retCount
            );
        }

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();

        mn.instructions.insert(tryStart);
        mn.instructions.insertBefore(retNode, tryEnd);

        InsnList suffix = new InsnList();
        suffix.add(handler);
        suffix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MATERIAL_RECIPE}, 1, new Object[]{ISE}));
        suffix.add(new InsnNode(Opcodes.POP));
        suffix.add(fallbackInsn);
        suffix.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.insert(retNode, suffix);

        if (mn.tryCatchBlocks == null) {
            mn.tryCatchBlocks = new ArrayList<>();
        }
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, ISE));
        mn.localVariables = null;
    }

    private static ClassLoader buildVerifyLoader() throws Exception {
        String cpFile = System.getProperty("verify.cp.file");
        if (cpFile == null || cpFile.isBlank()) {
            return null;
        }
        List<java.net.URL> urls = new ArrayList<>();
        for (String line : Files.readAllLines(Path.of(cpFile), java.nio.charset.StandardCharsets.UTF_8)) {
            String trimmed = line.trim();
            if (!trimmed.isEmpty()) {
                Path p = Path.of(trimmed);
                if (Files.exists(p)) {
                    urls.add(p.toUri().toURL());
                }
            }
        }
        if (urls.isEmpty()) {
            return null;
        }
        return new java.net.URLClassLoader(urls.toArray(new java.net.URL[0]), PatchTconMaterialValueTag.class.getClassLoader());
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] out = cw.toByteArray();

        ClassReader verifyReader = new ClassReader(out);
        ClassLoader verifyLoader = buildVerifyLoader();
        String ccaMode = "structure";
        if (verifyLoader != null) {
            StringWriter sw = new StringWriter();
            PrintWriter pw = new PrintWriter(sw);
            CheckClassAdapter.verify(verifyReader, verifyLoader, false, pw);
            String cca = sw.toString();
            if (cca.contains("AnalyzerException") || cca.contains("Error at instruction")) {
                throw new IllegalStateException("CheckClassAdapter failed for " + cn.name + ":\n" + cca);
            }
            ccaMode = "full";
        }

        ClassNode vcn = new ClassNode();
        verifyReader.accept(vcn, ClassReader.EXPAND_FRAMES);
        int ok = 0;
        int fail = 0;
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(vcn.name, mn);
                ok++;
            } catch (AnalyzerException ex) {
                fail++;
                System.err.println("BasicVerifier FAIL " + vcn.name + "." + mn.name + mn.desc + ": " + ex.getMessage());
            }
        }
        if (fail != 0) {
            throw new IllegalStateException("BasicVerifier failed for " + cn.name + " ok=" + ok + " fail=" + fail);
        }
        System.out.println("VERIFY " + cn.name + " ok=" + ok + " fail=" + fail + " cca=" + ccaMode);
        return out;
    }

    private static ClassNode readClass(Path p) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            throw new IllegalArgumentException("Expected <check|patch> ...");
        }
        String mode = args[0];
        if ("check".equals(mode)) {
            ClassNode cn = readClass(Path.of(args[1]));
            boolean ok = isPatched(cn);
            System.out.println(ok ? "PATCHED materialValueIngredient=ALREADY_PATCHED" : "UNPATCHED materialValueIngredient=NEEDS_PATCH");
            return;
        }
        if ("patch".equals(mode)) {
            ClassNode cn = readClass(Path.of(args[1]));
            if (isPatched(cn)) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            MethodNode itemsLam = findMethod(cn, "lambda$items$0", ITEMS_LAMBDA_DESC);
            wrapReturnWithIseFallback(
                itemsLam,
                new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()Ljava/util/stream/Stream;", true),
                "net/minecraft/world/item/crafting/Ingredient",
                "items"
            );
            MethodNode dispLam = findMethod(cn, "lambda$display$0", DISPLAY_LAMBDA_DESC);
            wrapReturnWithIseFallback(
                dispLam,
                new FieldInsnNode(Opcodes.GETSTATIC, SLOT_DISPLAY_EMPTY, "INSTANCE", "L" + SLOT_DISPLAY_EMPTY + ";"),
                "net/minecraft/world/item/crafting/Ingredient",
                "display"
            );
            addMarker(cn);
            byte[] out = writeAndVerify(cn);
            Files.write(Path.of(args[2]), out);
            System.out.println("PATCHED");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

MOCK_MR_JAVA = r"""
package slimeknights.tconstruct.library.recipe.material;
import net.minecraft.world.item.crafting.Ingredient;
public class MaterialRecipe {
    private final Ingredient ingredient;
    public MaterialRecipe(Ingredient ingredient) { this.ingredient = ingredient; }
    public Ingredient getIngredient() { return ingredient; }
}
"""

MOCK_ING_JAVA = r"""
package net.minecraft.world.item.crafting;
import java.util.stream.Stream;
import net.minecraft.world.item.crafting.display.SlotDisplay;
public class Ingredient {
    private final boolean throwUnbound;
    public Ingredient(boolean throwUnbound) { this.throwUnbound = throwUnbound; }
    public Stream<Object> items() {
        if (throwUnbound) throw new IllegalStateException("Trying to access unbound tag 'TagKey[minecraft:item / c:ingots/copper]'");
        return Stream.of("copper_ingot");
    }
    public SlotDisplay display() {
        if (throwUnbound) throw new IllegalStateException("Trying to access unbound tag 'TagKey[minecraft:item / c:ingots/copper]'");
        return new SlotDisplay() {};
    }
}
"""

MOCK_SD_JAVA = r"""
package net.minecraft.world.item.crafting.display;
public interface SlotDisplay {
    enum Empty implements SlotDisplay { INSTANCE }
}
"""

MOCK_DRIVER_JAVA = r"""
import java.lang.reflect.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;
import java.util.stream.*;
public class MockMvDriver {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        Path stubs = Path.of(args[1]);
        boolean expectPatched = Boolean.parseBoolean(args[2]);
        List<URL> urls = new ArrayList<>();
        urls.add(stubs.toUri().toURL());
        urls.add(jar.toUri().toURL());
        if (args.length >= 4 && !args[3].isBlank()) {
            for (String line : Files.readAllLines(Path.of(args[3]), java.nio.charset.StandardCharsets.UTF_8)) {
                String trimmed = line.trim();
                if (!trimmed.isEmpty()) {
                    Path p = Path.of(trimmed);
                    if (Files.exists(p) && !p.equals(jar)) {
                        urls.add(p.toUri().toURL());
                    }
                }
            }
        }
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getPlatformClassLoader())) {
            Class<?> ingCls = cl.loadClass("net.minecraft.world.item.crafting.Ingredient");
            Class<?> mrCls = cl.loadClass("slimeknights.tconstruct.library.recipe.material.MaterialRecipe");
            Class<?> sdEmptyCls = cl.loadClass("net.minecraft.world.item.crafting.display.SlotDisplay$Empty");
            Class<?> mvCls = cl.loadClass("slimeknights.tconstruct.library.recipe.ingredient.MaterialValueIngredient");
            Method itemsLam = mvCls.getDeclaredMethod("lambda$items$0", mrCls);
            Method dispLam = mvCls.getDeclaredMethod("lambda$display$0", mrCls);
            itemsLam.setAccessible(true);
            dispLam.setAccessible(true);

            Object boundMr = mrCls.getConstructor(ingCls).newInstance(ingCls.getConstructor(boolean.class).newInstance(false));
            Object unboundMr = mrCls.getConstructor(ingCls).newInstance(ingCls.getConstructor(boolean.class).newInstance(true));

            Stream<?> boundStream = (Stream<?>) itemsLam.invoke(null, boundMr);
            if (boundStream.count() != 1L) throw new AssertionError("Expected 1 bound item");
            Object boundDisp = dispLam.invoke(null, boundMr);
            if (boundDisp == sdEmptyCls.getField("INSTANCE").get(null)) throw new AssertionError("Expected non-empty bound display");

            if (expectPatched) {
                Stream<?> unboundStream = (Stream<?>) itemsLam.invoke(null, unboundMr);
                if (unboundStream.count() != 0L) throw new AssertionError("Expected empty stream for unbound tag");
                Object unboundDisp = dispLam.invoke(null, unboundMr);
                if (unboundDisp != sdEmptyCls.getField("INSTANCE").get(null)) throw new AssertionError("Expected Empty.INSTANCE display");
                System.out.println("MOCK_PASS patched unbound_items=0 unbound_display=EMPTY bound_items=1");
            } else {
                for (Method m : new Method[]{itemsLam, dispLam}) {
                    boolean threw = false;
                    try {
                        m.invoke(null, unboundMr);
                    } catch (InvocationTargetException ex) {
                        if (ex.getCause() instanceof IllegalStateException) threw = true;
                    }
                    if (!threw) throw new AssertionError("Expected ISE on unpatched " + m.getName());
                }
                System.out.println("MOCK_PASS orig_threw_ISE_items_and_display");
            }
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchTconMaterialValueTag.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def write_verify_cp_file(wd: Path, jar_path: Path) -> Path | None:
    try:
        game_cp = find_game_classpath()
    except FileNotFoundError:
        return None
    cp_file = wd / "verify_cp.txt"
    cp_file.write_text("\n".join([str(jar_path), *game_cp.split(os.pathsep)]) + "\n", encoding="utf-8")
    return cp_file


def run_helper(wd: Path, asm_cp: str, *args: str, verify_cp_file: Path | None = None) -> str:
    java = find_java_tool("java")
    cmd = [java]
    if verify_cp_file is not None:
        cmd.append(f"-Dverify.cp.file={verify_cp_file}")
    cmd += ["-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchTconMaterialValueTag", *args]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"PatchTconMaterialValueTag failed:\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, dups, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls = wd / "chk_mv.class"
        cls.write_bytes(zf.read(TARGET_CLASS))
    return run_helper(wd, asm_cp, "check", str(cls))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, list[str]]:
    verify_cp_file = write_verify_cp_file(wd, jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        inp = wd / "in_mv.class"
        outp = wd / "out_mv.class"
        inp.write_bytes(zf.read(TARGET_CLASS))
    out = run_helper(wd, asm_cp, "patch", str(inp), str(outp), verify_cp_file=verify_cp_file)
    lines = out.splitlines()
    verify_lines = [line for line in lines if line.startswith("VERIFY ")]
    if lines and lines[-1] == "ALREADY_PATCHED":
        return "ALREADY_PATCHED", verify_lines
    if not lines or lines[-1] != "PATCHED":
        raise RuntimeError(f"Unexpected helper output:\n{out}")
    rewrite_jar_atomic(jar_path, {TARGET_CLASS: outp.read_bytes()})
    bad, dups, bad_jij = verify_jar_integrity(jar_path)
    if bad is not None or dups != 0 or bad_jij:
        raise RuntimeError(f"Integrity failed: testzip={bad}, dups={dups}, bad_jij={bad_jij}")
    return "PATCHED(1)", verify_lines


def run_mock_runtime(orig_jar: Path, patched_jar: Path, wd: Path) -> str:
    verify_cp_file = write_verify_cp_file(wd, orig_jar)
    if verify_cp_file is None:
        return "skipped(no_game_cp)"
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src_dir = wd / "mv_stubs_src"
    bin_dir = wd / "mv_stubs_bin"
    (src_dir / "slimeknights/tconstruct/library/recipe/material").mkdir(parents=True, exist_ok=True)
    (src_dir / "net/minecraft/world/item/crafting/display").mkdir(parents=True, exist_ok=True)
    bin_dir.mkdir(parents=True, exist_ok=True)
    mr_f = src_dir / "slimeknights/tconstruct/library/recipe/material/MaterialRecipe.java"
    sd_f = src_dir / "net/minecraft/world/item/crafting/display/SlotDisplay.java"
    ing_f = src_dir / "net/minecraft/world/item/crafting/Ingredient.java"
    drv_f = wd / "MockMvDriver.java"
    mr_f.write_text(MOCK_MR_JAVA, encoding="utf-8")
    sd_f.write_text(MOCK_SD_JAVA, encoding="utf-8")
    ing_f.write_text(MOCK_ING_JAVA, encoding="utf-8")
    drv_f.write_text(MOCK_DRIVER_JAVA, encoding="utf-8")
    res = subprocess.run([javac, "-d", str(bin_dir), str(sd_f), str(ing_f), str(mr_f), str(drv_f)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"mock javac failed:\n{res.stdout}")
    outputs = []
    for label, jar, expect in (("orig", orig_jar, "false"), ("patched", patched_jar, "true")):
        r = subprocess.run([java, "-Xverify:all", "-cp", str(bin_dir), "MockMvDriver", str(jar), str(bin_dir), expect, str(verify_cp_file)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"mock runtime failed ({label}):\n{r.stdout}")
        outputs.append(r.stdout.strip())
    return "; ".join(outputs)


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="tcon_mv_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        c1, c2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        before = check_jar(c1, wd, asm_cp)
        before_ok = before.startswith("UNPATCHED")
        r1, verify_lines = apply_jar(c1, wd, asm_cp)
        h1 = sha256_file(c1)
        after = check_jar(c1, wd, asm_cp)
        after_ok = after.startswith("PATCHED")
        r2, _ = apply_jar(c1, wd, asm_cp)
        idem = r2 == "ALREADY_PATCHED" and h1 == sha256_file(c1)
        apply_jar(c2, wd, asm_cp)
        det = h1 == sha256_file(c2)
        bad, dups, bad_jij = verify_jar_integrity(c1)
        neg_ok = False
        try:
            neg = wd / "neg.class"
            with zipfile.ZipFile(jar_path, "r") as zf:
                neg.write_bytes(zf.read("slimeknights/tconstruct/TConstruct.class"))
            run_helper(wd, asm_cp, "check", str(neg))
        except RuntimeError:
            neg_ok = True
        mock = run_mock_runtime(jar_path, c1, wd)
        print(
            f"SELF_TEST before={before_ok} r1={r1} after={after_ok} IDEM={idem} DET={det} "
            f"NEG={neg_ok} testzip={bad} dups={dups} bad_jij={len(bad_jij)} "
            f"verify=[{'; '.join(verify_lines)}] mock=[{mock}] sha256={h1}"
        )
        if not (before_ok and after_ok and idem and det and neg_ok and bad is None and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", type=Path, help="Path to Tinkers-Suite-26.4.jar or mods directory")
    ap.add_argument("--jar", type=Path, dest="jar_opt", help="Optional --jar path alias")
    args = ap.parse_args()

    raw_target = args.jar_opt or args.target
    if raw_target is None:
        print("ERROR: Missing path to Tinkers-Suite-26.4.jar or mods directory.", file=sys.stderr)
        return 2
    jar_path = resolve_jar(raw_target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        self_test(jar_path)
        return 0

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="tcon_mv_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {st}")
            return 0 if st.startswith("PATCHED") else 1
        res, verify_lines = apply_jar(jar_path, wd, asm_cp)
        extra = f" verify=[{'; '.join(verify_lines)}]" if verify_lines else ""
        print(f"APPLY {jar_path.name}: {res}{extra} sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
