#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Tinkers/Mantle JEI errors (MC 26.4).

Fixes two JEI startup errors in Tinkers-Suite-26.4.jar:
  1. slimeknights/mantle/recipe/helper/RecipeHelper.getItems(Ingredient):
     MaterialValueSwappingRecipe.lambda$getRecipes$0 calls RecipeHelper.getItems
     on vanilla tag ingredients (e.g. c:leathers, minecraft:planks). When JEI
     builds multi-recipe displays before client item tags are bound,
     HolderSet$Named.contents() throws IllegalStateException ("Trying to access
     unbound tag ..."), aborting the whole multi recipe with an ERROR stack
     trace. Mantle's own LazyTagIngredient.items() and display() already catch
     IllegalStateException and return empty; mirror that guard in
     RecipeHelper.getItems (returning List.of() on null or IllegalStateException,
     matching Stream.toList()'s unmodifiable list contract).
  2. slimeknights/tconstruct/library/recipe/casting/material/ToolCastingRecipe.getRecipes(RegistryAccess):
     When no fluid casting recipe matches a tool casting recipe's conditions
     (e.g. optional/filtered fluids absent for slime_skull/*, slimelytra,
     slime_boots, slimecage, slimeshell, plate_shield), demote the
     "Failed to create display recipes for Tool Casting {}: no fluid casting matches conditions."
     log call from Logger.error to Logger.debug while leaving the existing skip
     logic intact. (The separate "tool {} has too few materials." error is
     intentionally kept as ERROR.)

Uses OW2 ASM 9.x with EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames
(zero COMPUTE_FRAMES), verified with BasicVerifier + CheckClassAdapter.

Usage:
  python -B port/tools/patch_tcon_jei_errors_26_4.py --check <jar_or_mods_dir>
  python -B port/tools/patch_tcon_jei_errors_26_4.py --apply <jar_or_mods_dir>
  python -B port/tools/patch_tcon_jei_errors_26_4.py --self-test <jar_or_mods_dir>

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
RECIPE_HELPER_CLASS = "slimeknights/mantle/recipe/helper/RecipeHelper.class"
TOOL_CASTING_CLASS = "slimeknights/tconstruct/library/recipe/casting/material/ToolCastingRecipe.class"
TARGET_CLASSES = (RECIPE_HELPER_CLASS, TOOL_CASTING_CLASS)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTconJeiErrors {
    private static final String MARKER = "oalgo$w2TconJei";
    private static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    private static final String LIST = "java/util/List";
    private static final String ISE = "java/lang/IllegalStateException";
    private static final String LOGGER = "org/apache/logging/log4j/Logger";
    private static final String GET_ITEMS_DESC = "(L" + INGREDIENT + ";)Ljava/util/List;";
    private static final String GET_RECIPES_DESC = "(Lnet/minecraft/core/RegistryAccess;)Ljava/util/List;";
    private static final String NO_FLUID_MSG =
        "Failed to create display recipes for Tool Casting {}: no fluid casting matches conditions.";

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

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && (c instanceof LabelNode || c instanceof LineNumberNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static boolean isRecipeHelperPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getItems", GET_ITEMS_DESC);
        boolean hasIseCatch = false;
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if (ISE.equals(tcb.type)) {
                    hasIseCatch = true;
                    break;
                }
            }
        }
        return hasMarker(cn) && hasIseCatch;
    }

    private static void patchRecipeHelper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getItems", GET_ITEMS_DESC);
        boolean hasInvokeDynamic = false;
        boolean hasToList = false;
        AbstractInsnNode returnNode = null;
        int returnCount = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof InvokeDynamicInsnNode) {
                hasInvokeDynamic = true;
            } else if (insn instanceof MethodInsnNode mi
                    && "java/util/stream/Stream".equals(mi.owner)
                    && "toList".equals(mi.name)
                    && "()Ljava/util/List;".equals(mi.desc)) {
                hasToList = true;
            } else if (insn.getOpcode() == Opcodes.ARETURN) {
                returnNode = insn;
                returnCount++;
            }
        }
        if (!hasInvokeDynamic || !hasToList || returnCount != 1 || returnNode == null) {
            throw new IllegalStateException(
                "Unexpected RecipeHelper.getItems shape: indy=" + hasInvokeDynamic
                + " toList=" + hasToList + " returns=" + returnCount
            );
        }

        // Preserve original instructions (including invokedynamic/BootstrapMethods) inside try/catch.
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();

        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new JumpInsnNode(Opcodes.IFNONNULL, tryStart));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()Ljava/util/List;", true));
        prefix.add(new InsnNode(Opcodes.ARETURN));
        prefix.add(tryStart);
        prefix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{INGREDIENT}, 0, new Object[]{}));

        mn.instructions.insert(prefix);
        mn.instructions.insertBefore(returnNode, tryEnd);

        InsnList suffix = new InsnList();
        suffix.add(handler);
        suffix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{INGREDIENT}, 1, new Object[]{ISE}));
        suffix.add(new InsnNode(Opcodes.POP));
        suffix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()Ljava/util/List;", true));
        suffix.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.insert(returnNode, suffix);

        if (mn.tryCatchBlocks == null) {
            mn.tryCatchBlocks = new ArrayList<>();
        }
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, ISE));
        mn.localVariables = null;
        addMarker(cn);
    }

    private static int countNoFluidLoggerCalls(MethodNode mn, String levelMethod) {
        int count = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && NO_FLUID_MSG.equals(ldc.cst)) {
                AbstractInsnNode cur = nextReal(insn);
                int steps = 0;
                while (cur != null && steps < 6) {
                    if (cur instanceof MethodInsnNode mi
                            && LOGGER.equals(mi.owner)
                            && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)
                            && levelMethod.equals(mi.name)) {
                        count++;
                        break;
                    }
                    cur = nextReal(cur);
                    steps++;
                }
            }
        }
        return count;
    }

    private static boolean isToolCastingPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getRecipes", GET_RECIPES_DESC);
        return hasMarker(cn)
            && countNoFluidLoggerCalls(mn, "error") == 0
            && countNoFluidLoggerCalls(mn, "debug") == 1;
    }

    private static void patchToolCasting(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getRecipes", GET_RECIPES_DESC);
        int patched = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && NO_FLUID_MSG.equals(ldc.cst)) {
                AbstractInsnNode cur = nextReal(insn);
                int steps = 0;
                while (cur != null && steps < 6) {
                    if (cur instanceof MethodInsnNode mi
                            && LOGGER.equals(mi.owner)
                            && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)
                            && "error".equals(mi.name)) {
                        mi.name = "debug";
                        patched++;
                        break;
                    }
                    cur = nextReal(cur);
                    steps++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 ToolCastingRecipe no-fluid error call, found " + patched);
        }
        addMarker(cn);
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
        return new java.net.URLClassLoader(urls.toArray(new java.net.URL[0]), PatchTconJeiErrors.class.getClassLoader());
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
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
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
            if (args.length != 3) {
                throw new IllegalArgumentException("check expects <recipeHelper.class> <toolCasting.class>");
            }
            ClassNode rh = readClass(Path.of(args[1]));
            ClassNode tc = readClass(Path.of(args[2]));
            boolean rhOk = isRecipeHelperPatched(rh);
            boolean tcOk = isToolCastingPatched(tc);
            if (rhOk && tcOk) {
                System.out.println("PATCHED recipeHelper=ALREADY_PATCHED toolCasting=ALREADY_PATCHED");
            } else {
                System.out.println("UNPATCHED recipeHelper=" + (rhOk ? "ALREADY_PATCHED" : "NEEDS_PATCH")
                    + " toolCasting=" + (tcOk ? "ALREADY_PATCHED" : "NEEDS_PATCH"));
            }
            return;
        }
        if ("patch".equals(mode)) {
            if (args.length != 4) {
                throw new IllegalArgumentException("patch expects <recipe_helper|tool_casting> <in.class> <out.class>");
            }
            String kind = args[1];
            Path inp = Path.of(args[2]);
            Path outp = Path.of(args[3]);
            ClassNode cn = readClass(inp);
            boolean changed = false;
            if ("recipe_helper".equals(kind)) {
                if (!isRecipeHelperPatched(cn)) {
                    patchRecipeHelper(cn);
                    changed = true;
                }
            } else if ("tool_casting".equals(kind)) {
                if (!isToolCastingPatched(cn)) {
                    patchToolCasting(cn);
                    changed = true;
                }
            } else {
                throw new IllegalArgumentException("Unknown kind: " + kind);
            }
            if (!changed) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            byte[] out = writeAndVerify(cn);
            Files.write(outp, out);
            System.out.println("PATCHED");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

RUNTIME_MOCK_HOLDER = r"""
package net.minecraft.core;
public interface Holder<T> {}
"""

RUNTIME_MOCK_JAVA = r"""
package net.minecraft.world.item.crafting;
import java.util.stream.Stream;
import net.minecraft.core.Holder;
public class Ingredient {
    private final int mode;
    public Ingredient(int mode) { this.mode = mode; }
    public Stream<Holder<Object>> items() {
        if (mode == 1) {
            throw new IllegalStateException("Trying to access unbound tag 'TagKey[minecraft:item / c:leathers]'");
        }
        if (mode == 2) {
            return Stream.generate(() -> {
                throw new IllegalStateException("Trying to access unbound tag 'TagKey[minecraft:item / minecraft:planks]'");
            });
        }
        return Stream.of(new Holder<Object>() {});
    }
}
"""

RUNTIME_MOCK_ITEMSTACK = r"""
package net.minecraft.world.item;
import net.minecraft.core.Holder;
public class ItemStack {
    public ItemStack(Holder<?> holder) {}
}
"""

RUNTIME_MOCK_DRIVER = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;
import java.lang.invoke.*;
public class MockDriver {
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
        try (URLClassLoader cl = new URLClassLoader(
                urls.toArray(new URL[0]),
                ClassLoader.getPlatformClassLoader())) {
            Class<?> ingCls = cl.loadClass("net.minecraft.world.item.crafting.Ingredient");
            Class<?> rhCls = cl.loadClass("slimeknights.mantle.recipe.helper.RecipeHelper");
            MethodHandle getItems = MethodHandles.lookup().findStatic(
                rhCls, "getItems", MethodType.methodType(List.class, ingCls));
            Object bound = ingCls.getConstructor(int.class).newInstance(0);
            Object eagerUnbound = ingCls.getConstructor(int.class).newInstance(1);
            Object lazyUnbound = ingCls.getConstructor(int.class).newInstance(2);

            try {
                List<?> boundOut = (List<?>) getItems.invoke(bound);
                if (boundOut.size() != 1) {
                    throw new AssertionError("Expected 1 bound item, got " + boundOut.size());
                }
                if (expectPatched) {
                    List<?> eagerOut = (List<?>) getItems.invoke(eagerUnbound);
                    List<?> lazyOut = (List<?>) getItems.invoke(lazyUnbound);
                    List<?> nullOut = (List<?>) getItems.invoke((Object) null);
                    if (!eagerOut.isEmpty() || !lazyOut.isEmpty() || !nullOut.isEmpty()) {
                        throw new AssertionError("Expected empty lists for eager/lazy/null");
                    }
                    System.out.println("MOCK_PASS patched eager=0 lazy=0 null=0 bound=1");
                } else {
                    for (Object bad : new Object[]{eagerUnbound, lazyUnbound}) {
                        boolean threw = false;
                        try {
                            getItems.invoke(bad);
                        } catch (IllegalStateException ex) {
                            threw = true;
                        }
                        if (!threw) {
                            throw new AssertionError("Expected IllegalStateException on unpatched jar");
                        }
                    }
                    System.out.println("MOCK_PASS orig_threw_ISE_eager_and_lazy");
                }
            } catch (Throwable t) {
                if (t instanceof Exception e) throw e;
                if (t instanceof Error e) throw e;
                throw new RuntimeException(t);
            }
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / JAR_NAME
    return target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchTconJeiErrors.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    res = subprocess.run(
        [javac, "-cp", asm_cp, str(src)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def write_verify_cp_file(wd: Path, jar_path: Path) -> Path | None:
    try:
        game_cp = find_game_classpath()
    except FileNotFoundError:
        return None
    entries = [str(jar_path), *game_cp.split(os.pathsep)]
    cp_file = wd / "verify_cp.txt"
    cp_file.write_text("\n".join(entries) + "\n", encoding="utf-8")
    return cp_file


def run_helper(wd: Path, asm_cp: str, *args: str, verify_cp_file: Path | None = None) -> str:
    java = find_java_tool("java")
    cmd = [java]
    if verify_cp_file is not None:
        cmd.append(f"-Dverify.cp.file={verify_cp_file}")
    cmd += ["-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchTconJeiErrors", *args]
    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchTconJeiErrors failed:\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad = zf.testzip()
        for info in zf.infolist():
            if (
                info.filename.startswith("META-INF/jarjar/")
                and info.filename.endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            ):
                bad_jij.append(info.filename)
    return bad, dups, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        rh = wd / "chk_rh.class"
        tc = wd / "chk_tc.class"
        rh.write_bytes(zf.read(RECIPE_HELPER_CLASS))
        tc.write_bytes(zf.read(TOOL_CASTING_CLASS))
    return run_helper(wd, asm_cp, "check", str(rh), str(tc))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, list[str]]:
    replacements: dict[str, bytes] = {}
    verify_lines: list[str] = []
    verify_cp_file = write_verify_cp_file(wd, jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in (
            ("recipe_helper", RECIPE_HELPER_CLASS),
            ("tool_casting", TOOL_CASTING_CLASS),
        ):
            inp = wd / f"in_{kind}.class"
            outp = wd / f"out_{kind}.class"
            inp.write_bytes(zf.read(entry))
            out = run_helper(wd, asm_cp, "patch", kind, str(inp), str(outp), verify_cp_file=verify_cp_file)
            lines = out.splitlines()
            if lines and lines[-1] == "PATCHED":
                replacements[entry] = outp.read_bytes()
                verify_lines.extend(line for line in lines if line.startswith("VERIFY "))
            elif lines and lines[-1] == "ALREADY_PATCHED":
                continue
            else:
                raise RuntimeError(f"Unexpected helper output for {entry}:\n{out}")
    if not replacements:
        return "ALREADY_PATCHED", verify_lines
    rewrite_jar_atomic(jar_path, replacements)
    bad, dups, bad_jij = verify_jar_integrity(jar_path)
    if bad is not None or dups != 0 or bad_jij:
        raise RuntimeError(f"Integrity failed: testzip={bad}, dups={dups}, bad_jij={bad_jij}")
    return f"PATCHED({len(replacements)})", verify_lines


def run_mock_runtime(orig_jar: Path, patched_jar: Path, wd: Path) -> str:
    verify_cp_file = write_verify_cp_file(wd, orig_jar)
    if verify_cp_file is None:
        return "skipped(no_game_cp)"
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    stubs_src = wd / "stubs_src"
    stubs_bin = wd / "stubs_bin"
    (stubs_src / "net/minecraft/core").mkdir(parents=True, exist_ok=True)
    (stubs_src / "net/minecraft/world/item/crafting").mkdir(parents=True, exist_ok=True)
    (stubs_src / "net/minecraft/world/item").mkdir(parents=True, exist_ok=True)
    stubs_bin.mkdir(parents=True, exist_ok=True)
    hld_file = stubs_src / "net/minecraft/core/Holder.java"
    ing_file = stubs_src / "net/minecraft/world/item/crafting/Ingredient.java"
    stk_file = stubs_src / "net/minecraft/world/item/ItemStack.java"
    drv_file = wd / "MockDriver.java"
    hld_file.write_text(RUNTIME_MOCK_HOLDER, encoding="utf-8")
    ing_file.write_text(RUNTIME_MOCK_JAVA, encoding="utf-8")
    stk_file.write_text(RUNTIME_MOCK_ITEMSTACK, encoding="utf-8")
    drv_file.write_text(RUNTIME_MOCK_DRIVER, encoding="utf-8")
    res = subprocess.run(
        [javac, "-d", str(stubs_bin), str(hld_file), str(ing_file), str(stk_file), str(drv_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"mock javac failed:\n{res.stdout}")
    outputs = []
    for label, jar, expect in (("orig", orig_jar, "false"), ("patched", patched_jar, "true")):
        r = subprocess.run(
            [java, "-Xverify:all", "-cp", str(stubs_bin), "MockDriver", str(jar), str(stubs_bin), expect, str(verify_cp_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"mock runtime failed ({label}):\n{r.stdout}")
        outputs.append(r.stdout.strip())
    return "; ".join(outputs)


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="tcon_jei_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        c1 = wd / "copy1.jar"
        c2 = wd / "copy2.jar"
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
        neg_fail = False
        try:
            neg = wd / "neg.class"
            with zipfile.ZipFile(jar_path, "r") as zf:
                neg.write_bytes(zf.read("slimeknights/tconstruct/TConstruct.class"))
            run_helper(wd, asm_cp, "check", str(neg), str(neg))
        except RuntimeError:
            neg_fail = True
        mock = run_mock_runtime(jar_path, c1, wd)
        print(
            f"SELF_TEST before={before_ok} r1={r1} after={after_ok} IDEM={idem} DET={det} "
            f"NEG={neg_fail} testzip={bad} dups={dups} bad_jij={len(bad_jij)} "
            f"verify=[{'; '.join(verify_lines)}] mock=[{mock}] sha256={h1}"
        )
        if not (before_ok and after_ok and idem and det and neg_fail and bad is None and dups == 0 and not bad_jij):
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
    with tempfile.TemporaryDirectory(prefix="tcon_jei_patch_") as td:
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
