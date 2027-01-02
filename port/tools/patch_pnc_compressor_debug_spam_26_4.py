#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TechPower-Suite-26.4.jar.

Root cause:
  `me.desht.pneumaticcraft.common.recipes.special.CompressorUpgradeCrafting.assemble(CraftingInput)`
  logs `"Just crafted a PNC Compressor upgrade recipe but couldn't find a compressor in the input!"`
  via `me.desht.pneumaticcraft.lib.Log.debug(...)` (originally `Log.warning(...)`) whenever
  `getMainItem(inv) == -1`. During post-boot recipe inspection and Netty recipe sync, callers
  probe `assemble(...)` with empty/dummy inputs lacking a compressor, spamming `debug.log`
  100+ times per boot/login even though returning `ItemStack.EMPTY` is the expected result.

Fix:
  In `me/desht/pneumaticcraft/common/recipes/special/CompressorUpgradeCrafting.class`:
    - Keep the `getMainItem(inv) == -1` guard and `return ItemStack.EMPTY` intact.
    - Redirect the `Log.{debug|warning}(String, Object...)` call immediately after the
      compressor-missing message to synthetic helper
      `oalgo$traceMissingCompressor(Ljava/lang/String;[Ljava/lang/Object;)V`, which lazily
      caches `LogManager.getLogger("pneumaticcraft")` in `private static volatile Logger
      oalgo$traceLogger` and emits the diagnostic only when `logger.isTraceEnabled()`.
    - Preserves all original labels, branches, and StackMapTable frames in `assemble`.

Uses OW2 ASM 9.x (`ClassReader` flags `0` — never `EXPAND_FRAMES` — and
`ClassWriter(cr, COMPUTE_MAXS)` — never `COMPUTE_FRAMES` — verified by `CheckClassAdapter`,
`BasicVerifier`, and binary duplicate-member scan).

Usage:
  python port/tools/patch_pnc_compressor_debug_spam_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_pnc_compressor_debug_spam_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_pnc_compressor_debug_spam_26_4.py --self-test [jar_or_mods_dir] [--asm-dir DIR]

Exit codes:
  --check:     0 already patched, 1 unpatched, 2 invalid jar or unexpected bytecode
  --apply:     0 patched or already patched, 2 error
  --self-test: 0 all checks and JVM unit tests passed, 1 failure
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "TechPower-Suite-26.4.jar"
TARGET_CLASS = "me/desht/pneumaticcraft/common/recipes/special/CompressorUpgradeCrafting.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchPncCompressorDebugSpam {
    private static final String OWNER =
            "me/desht/pneumaticcraft/common/recipes/special/CompressorUpgradeCrafting";
    private static final String TARGET_METHOD = "assemble";
    private static final String TARGET_DESC =
            "(Lnet/minecraft/world/item/crafting/CraftingInput;)Lnet/minecraft/world/item/ItemStack;";
    private static final String LOG_OWNER = "me/desht/pneumaticcraft/lib/Log";
    private static final String LOG_DESC = "(Ljava/lang/String;[Ljava/lang/Object;)V";
    private static final String MSG =
            "Just crafted a PNC Compressor upgrade recipe but couldn't find a compressor in the input!";

    private static final String FIELD_NAME = "oalgo$traceLogger";
    private static final String FIELD_DESC = "Lorg/apache/logging/log4j/Logger;";
    private static final String HELPER_NAME = "oalgo$traceMissingCompressor";
    private static final String HELPER_DESC = "(Ljava/lang/String;[Ljava/lang/Object;)V";

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String key = mn.name + mn.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    private static void verifyBytecode(byte[] bytes) {
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        verifyNoDuplicateMembers(vcn);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode buildTraceHelper() {
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null
        );
        InsnList il = helper.instructions;
        LabelNode lHaveLogger = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, FIELD_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveLogger));
        il.add(new LdcInsnNode("pneumaticcraft"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "org/apache/logging/log4j/LogManager",
                "getLogger",
                "(Ljava/lang/String;)Lorg/apache/logging/log4j/Logger;",
                false
        ));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, FIELD_DESC));

        il.add(lHaveLogger);
        il.add(new FrameNode(
                Opcodes.F_APPEND,
                1,
                new Object[]{"org/apache/logging/log4j/Logger"},
                0,
                null
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "org/apache/logging/log4j/Logger",
                "isTraceEnabled",
                "()Z",
                true
        ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "org/apache/logging/log4j/Logger",
                "trace",
                "(Ljava/lang/String;[Ljava/lang/Object;)V",
                true
        ));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        return helper;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchPncCompressorDebugSpam <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("ERROR: unexpected class name: " + cn.name);
            System.exit(2);
        }

        MethodNode assemble = findMethod(cn, TARGET_METHOD, TARGET_DESC);
        if (assemble == null) {
            System.err.println("ERROR: missing method " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        MethodInsnNode unpatchedSite = null;
        int unpatchedCount = 0;
        int patchedCount = 0;
        int msgCount = 0;

        for (AbstractInsnNode n = assemble.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && MSG.equals(ldc.cst)) {
                msgCount++;
                AbstractInsnNode q = n.getNext();
                for (int k = 0; k < 8 && q != null; k++, q = q.getNext()) {
                    if (q instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                        if (LOG_OWNER.equals(mi.owner)
                                && LOG_DESC.equals(mi.desc)
                                && ("debug".equals(mi.name) || "warning".equals(mi.name))) {
                            unpatchedSite = mi;
                            unpatchedCount++;
                            break;
                        }
                        if (OWNER.equals(mi.owner)
                                && HELPER_NAME.equals(mi.name)
                                && HELPER_DESC.equals(mi.desc)) {
                            patchedCount++;
                            break;
                        }
                    }
                }
            }
        }

        boolean hasField = hasField(cn, FIELD_NAME, FIELD_DESC);
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;

        if (msgCount != 1 || (unpatchedCount + patchedCount) != 1) {
            System.err.println("ERROR: unexpected CompressorUpgradeCrafting.assemble pattern: msg="
                    + msgCount + " unpatched=" + unpatchedCount + " patched=" + patchedCount);
            System.exit(2);
        }

        boolean alreadyPatched = unpatchedCount == 0 && patchedCount == 1 && hasField && hasHelper;
        if (checkOnly) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }

        if (alreadyPatched) {
            Files.write(Path.of(args[2]), raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        if (unpatchedSite != null) {
            unpatchedSite.owner = OWNER;
            unpatchedSite.name = HELPER_NAME;
            unpatchedSite.desc = HELPER_DESC;
            unpatchedSite.itf = false;
        }
        if (!hasField) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    FIELD_NAME,
                    FIELD_DESC,
                    null,
                    null
            ));
        }
        if (!hasHelper) {
            cn.methods.add(buildTraceHelper());
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytecode(out);
        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED_OK");
    }
}
"""

JAVA_SYNTHETIC_STUBS: dict[str, str] = {
    "org/apache/logging/log4j/Logger.java": r"""
package org.apache.logging.log4j;
public interface Logger {
    boolean isTraceEnabled();
    void trace(String message, Object... params);
}
""",
    "org/apache/logging/log4j/LogManager.java": r"""
package org.apache.logging.log4j;
public final class LogManager {
    public static Logger TEST_LOGGER;
    public static int GET_LOGGER_CALLS;
    public static String LAST_LOGGER_NAME;
    public static Logger getLogger(String name) {
        GET_LOGGER_CALLS++;
        LAST_LOGGER_NAME = name;
        return TEST_LOGGER;
    }
}
""",
    "com/google/common/base/Supplier.java": r"""
package com.google.common.base;
@FunctionalInterface
public interface Supplier<T> extends java.util.function.Supplier<T> {
    @Override T get();
}
""",
    "com/google/common/base/Suppliers.java": r"""
package com.google.common.base;
public final class Suppliers {
    public static <T> Supplier<T> memoize(Supplier<T> delegate) { return delegate; }
}
""",
    "me/desht/pneumaticcraft/lib/Log.java": r"""
package me.desht.pneumaticcraft.lib;
public final class Log {
    public static int DEBUG_CALLS;
    public static void debug(String msg, Object... args) { DEBUG_CALLS++; }
    public static void warning(String msg, Object... args) { DEBUG_CALLS++; }
}
""",
    "net/minecraft/world/item/crafting/CraftingInput.java": r"""
package net.minecraft.world.item.crafting;
import net.minecraft.world.item.ItemStack;
public class CraftingInput {
    public int size() { return 0; }
    public ItemStack getItem(int i) { return ItemStack.EMPTY; }
}
""",
    "net/minecraft/world/item/crafting/ShapedRecipe.java": r"""
package net.minecraft.world.item.crafting;
public class ShapedRecipe {}
""",
    "net/minecraft/world/item/crafting/RecipeSerializer.java": r"""
package net.minecraft.world.item.crafting;
public interface RecipeSerializer<T> {}
""",
    "net/minecraft/core/component/DataComponentType.java": r"""
package net.minecraft.core.component;
public interface DataComponentType<T> {}
""",
    "net/minecraft/core/component/DataComponents.java": r"""
package net.minecraft.core.component;
import net.minecraft.world.item.component.TypedEntityData;
public final class DataComponents {
    public static final DataComponentType<TypedEntityData> BLOCK_ENTITY_DATA = null;
}
""",
    "net/minecraft/world/item/component/TypedEntityData.java": r"""
package net.minecraft.world.item.component;
public class TypedEntityData {}
""",
    "net/minecraft/world/item/Item.java": r"""
package net.minecraft.world.item;
public class Item {}
""",
    "net/minecraft/world/item/ItemStack.java": r"""
package net.minecraft.world.item;
import net.minecraft.core.component.DataComponentType;
public class ItemStack {
    public static final ItemStack EMPTY = new ItemStack();
    public Item getItem() { return null; }
    public <T> T get(DataComponentType<T> t) { return null; }
    public <T> T set(DataComponentType<T> t, T v) { return v; }
}
""",
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public class Identifier {}
""",
    "net/minecraft/core/DefaultedRegistry.java": r"""
package net.minecraft.core;
import net.minecraft.resources.Identifier;
public interface DefaultedRegistry<T> {
    T getValue(Identifier id);
}
""",
    "net/minecraft/core/registries/BuiltInRegistries.java": r"""
package net.minecraft.core.registries;
import net.minecraft.core.DefaultedRegistry;
import net.minecraft.world.item.Item;
public final class BuiltInRegistries {
    public static DefaultedRegistry<Item> ITEM;
}
""",
    "me/desht/pneumaticcraft/api/PneumaticRegistry.java": r"""
package me.desht.pneumaticcraft.api;
import net.minecraft.resources.Identifier;
public final class PneumaticRegistry {
    public static Identifier RL(String s) { return new Identifier(); }
}
""",
    "me/desht/pneumaticcraft/common/registry/ModRecipeSerializers.java": r"""
package me.desht.pneumaticcraft.common.registry;
import java.util.function.Supplier;
import net.minecraft.world.item.crafting.RecipeSerializer;
public final class ModRecipeSerializers {
    public static Supplier<RecipeSerializer<?>> COMPRESSOR_UPGRADE_CRAFTING;
}
""",
    "me/desht/pneumaticcraft/common/recipes/special/WrappedShapedRecipe.java": r"""
package me.desht.pneumaticcraft.common.recipes.special;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.ShapedRecipe;
public class WrappedShapedRecipe {
    public WrappedShapedRecipe(ShapedRecipe wrapped) {}
    public ItemStack assemble(CraftingInput inv) { return new ItemStack(); }
}
""",
}

JAVA_SYNTHETIC_UNPATCHED = r"""
package me.desht.pneumaticcraft.common.recipes.special;
import me.desht.pneumaticcraft.lib.Log;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.ShapedRecipe;
public class CompressorUpgradeCrafting extends WrappedShapedRecipe {
    public CompressorUpgradeCrafting(ShapedRecipe wrapped) { super(wrapped); }
    public ItemStack assemble(CraftingInput inv) {
        ItemStack result = super.assemble(inv);
        int index = getMainItem(inv);
        if (index == -1) {
            Log.debug("Just crafted a PNC Compressor upgrade recipe but couldn't find a compressor in the input!");
            return ItemStack.EMPTY;
        }
        return result;
    }
    private int getMainItem(CraftingInput inv) { return -1; }
}
"""

JAVA_RUNTIME_UNIT_TEST = r"""
import java.lang.reflect.Field;
import me.desht.pneumaticcraft.common.recipes.special.CompressorUpgradeCrafting;
import me.desht.pneumaticcraft.lib.Log;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.ShapedRecipe;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

public final class TestPncCompressorDebugSpam {
    private static final class RecordingLogger implements Logger {
        boolean traceEnabled;
        int traceCalls;
        String lastMsg;
        int lastArgLen = -1;

        @Override
        public boolean isTraceEnabled() { return traceEnabled; }

        @Override
        public void trace(String message, Object... params) {
            traceCalls++;
            lastMsg = message;
            lastArgLen = params == null ? -1 : params.length;
        }
    }

    private static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError(msg);
    }

    public static void main(String[] args) throws Exception {
        RecordingLogger rec = new RecordingLogger();
        rec.traceEnabled = false;
        LogManager.TEST_LOGGER = rec;
        LogManager.GET_LOGGER_CALLS = 0;
        Log.DEBUG_CALLS = 0;

        CompressorUpgradeCrafting recipe = new CompressorUpgradeCrafting(new ShapedRecipe());
        ItemStack out1 = recipe.assemble(new CraftingInput());
        check(out1 == ItemStack.EMPTY, "assemble must still return ItemStack.EMPTY when no compressor found");
        check(Log.DEBUG_CALLS == 0, "Log.debug must not be called");
        check("pneumaticcraft".equals(LogManager.LAST_LOGGER_NAME), "logger name must be pneumaticcraft");
        check(LogManager.GET_LOGGER_CALLS == 1, "logger lookup should happen once");
        check(rec.traceCalls == 0, "trace must not fire when trace is disabled");

        // Second call must reuse cached logger without re-querying LogManager.
        ItemStack out2 = recipe.assemble(new CraftingInput());
        check(out2 == ItemStack.EMPTY, "second assemble must return ItemStack.EMPTY");
        check(LogManager.GET_LOGGER_CALLS == 1, "cached logger must be reused");
        check(rec.traceCalls == 0, "trace must remain suppressed when disabled");

        // When trace is enabled, message is routed cleanly at TRACE level.
        rec.traceEnabled = true;
        ItemStack out3 = recipe.assemble(new CraftingInput());
        check(out3 == ItemStack.EMPTY, "third assemble must return ItemStack.EMPTY");
        check(rec.traceCalls == 1, "trace must fire once when enabled");
        check(rec.lastMsg != null && rec.lastMsg.contains("PNC Compressor upgrade recipe"), "trace message mismatch");
        check(rec.lastArgLen == 0, "empty args array preserved");

        // Null logger fallback safety via real assemble() -> oalgo$traceMissingCompressor path.
        Field f = CompressorUpgradeCrafting.class.getDeclaredField("oalgo$traceLogger");
        f.setAccessible(true);
        f.set(null, null);
        LogManager.TEST_LOGGER = null;
        ItemStack out4 = recipe.assemble(new CraftingInput());
        check(out4 == ItemStack.EMPTY, "null logger fallback must still return ItemStack.EMPTY");

        System.out.println("UNIT_TESTS=PASS");
    }
}
"""


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        candidate = path / JAR_NAME
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"{JAR_NAME} not found in directory: {path}")
    if path.is_file():
        return path
    raise FileNotFoundError(f"JAR not found: {path}")


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            low = info.filename.lower()
            if low.startswith("meta-inf/jarjar/") and low.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(info.filename)
    return bad


def _run_asm(mode: str, raw_class: bytes, asm_cp: str) -> tuple[int, bytes, str]:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="pnc_comp_asm_") as td:
        tmp = Path(td)
        src = tmp / "PatchPncCompressorDebugSpam.java"
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_cls.write_bytes(raw_class)

        res_c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        res_r = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchPncCompressorDebugSpam", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        out_bytes = out_cls.read_bytes() if out_cls.is_file() else b""
        combined = (res_r.stdout + res_r.stderr).strip()
        return res_r.returncode, out_bytes, combined


def check_jar(jar_path: Path, asm_cp: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: missing {TARGET_CLASS} in {jar_path.name}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    rc, _, msg = _run_asm("check", raw, asm_cp)
    print(f"CHECK {jar_path.name}: {msg or rc}")
    return rc


def apply_jar(jar_path: Path, asm_cp: str) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise KeyError(f"Missing {TARGET_CLASS} in {jar_path.name}")
        raw = zf.read(TARGET_CLASS)
    rc, patched, msg = _run_asm("apply", raw, asm_cp)
    if rc != 0:
        raise RuntimeError(f"ASM apply failed ({rc}): {msg}")
    if msg == "ALREADY_PATCHED":
        return False, msg

    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = patched if info.filename == TARGET_CLASS else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                low = info.filename.lower()
                if low.startswith("meta-inf/jarjar/") and low.endswith(".jar"):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type
                write_zip_entry(zout, out_info, data)
        verify_zip_integrity(tmp_jar)
        bad_jij = verify_nested_jars(tmp_jar)
        if bad_jij:
            raise RuntimeError(f"Non-ZIP_STORED nested jars: {bad_jij}")
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    return True, msg


def run_runtime_unit_tests(patched_class_bytes: bytes) -> str:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="pnc_comp_ut_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_SYNTHETIC_STUBS.items():
            p = src_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            java_files.append(str(p))

        # Compile stubs first, then drop in the real patched class before compiling the test runner.
        res_stubs = subprocess.run([javac, "-d", str(classes_dir), *java_files], capture_output=True, text=True)
        if res_stubs.returncode != 0:
            raise RuntimeError(f"stub javac failed:\n{res_stubs.stdout}\n{res_stubs.stderr}")

        target_out = classes_dir / TARGET_CLASS
        target_out.parent.mkdir(parents=True, exist_ok=True)
        target_out.write_bytes(patched_class_bytes)

        test_src = tmp / "TestPncCompressorDebugSpam.java"
        test_src.write_text(JAVA_RUNTIME_UNIT_TEST, encoding="utf-8")
        res_test_c = subprocess.run(
            [javac, "-cp", str(classes_dir), "-d", str(classes_dir), str(test_src)],
            capture_output=True,
            text=True,
        )
        if res_test_c.returncode != 0:
            raise RuntimeError(f"test javac failed:\n{res_test_c.stdout}\n{res_test_c.stderr}")

        res_run = subprocess.run(
            [java, "-Xverify:all", "-cp", str(classes_dir), "TestPncCompressorDebugSpam"],
            capture_output=True,
            text=True,
        )
        if res_run.returncode != 0:
            raise RuntimeError(f"runtime test failed:\n{res_run.stdout}\n{res_run.stderr}")
        return res_run.stdout.strip()


def build_synthetic_jar(out_jar: Path) -> None:
    javac, _ = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="pnc_comp_syn_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_SYNTHETIC_STUBS.items():
            p = src_root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            java_files.append(str(p))
        target_java = src_root / TARGET_CLASS.replace(".class", ".java")
        target_java.parent.mkdir(parents=True, exist_ok=True)
        target_java.write_text(JAVA_SYNTHETIC_UNPATCHED, encoding="utf-8")
        java_files.append(str(target_java))

        res_c = subprocess.run([javac, "-d", str(classes_dir), *java_files], capture_output=True, text=True)
        if res_c.returncode != 0:
            raise RuntimeError(f"synthetic javac failed:\n{res_c.stdout}\n{res_c.stderr}")
        with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(TARGET_CLASS, (classes_dir / TARGET_CLASS).read_bytes())


def self_test(jar: Path | None, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="pnc_comp_st_") as td:
        tmp = Path(td)
        if jar is None:
            source_jar = tmp / JAR_NAME
            build_synthetic_jar(source_jar)
        else:
            source_jar = jar

        first = tmp / "first.jar"
        second = tmp / "second.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(source_jar, first)
        shutil.copy2(source_jar, second)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = check_jar(first, asm_cp)
        changed1, log1 = apply_jar(first, asm_cp)
        digest1 = sha256_file(first)
        rc_post = check_jar(first, asm_cp)
        changed2, log2 = apply_jar(first, asm_cp)
        idempotent = (not changed2) and (sha256_file(first) == digest1)

        apply_jar(second, asm_cp)
        deterministic = sha256_file(second) == digest1

        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        with zipfile.ZipFile(source_jar, "r") as old, zipfile.ZipFile(first, "r") as new:
            expected_names = [n for n in old.namelist() if not is_signature_entry(n)]
            same_names = expected_names == new.namelist()
            other_diff = [
                n for n in expected_names
                if n != TARGET_CLASS and old.read(n) != new.read(n)
            ]
            no_sigs = not any(is_signature_entry(n) for n in new.namelist())
            bad_jij = verify_nested_jars(first)
            bad_zip = new.testzip()
            patched_bytes = new.read(TARGET_CLASS)

        ut_out = run_runtime_unit_tests(patched_bytes)
        ut_ok = "UNIT_TESTS=PASS" in ut_out

        print(f"APPLY_1: {log1} | APPLY_2: {log2} | {ut_out}")
        print(
            f"SELF_TEST: pre={rc_pre} post={rc_post} changed={changed1} IDEM={idempotent} "
            f"DET={deterministic} NEG_RC={neg_rc} UNIT_OK={ut_ok} names={same_names} "
            f"other_diff={len(other_diff)} no_sigs={no_sigs} bad_jij={bad_jij} testzip={bad_zip}"
        )
        ok = (
            rc_pre in (0, 1)
            and rc_post == 0
            and idempotent
            and deterministic
            and neg_rc == 2
            and ut_ok
            and same_names
            and not other_diff
            and no_sigs
            and not bad_jij
            and bad_zip is None
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched; never modifies jar")
    mode.add_argument("--apply", action="store_true", help="Apply patch atomically in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and JVM unit tests")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jar", nargs="?", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    args = parser.parse_args()

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            target = resolve_jar(args.jar) if args.jar is not None else None
            return self_test(target, asm_cp)

        if args.jar is None:
            parser.error("jar argument is required for --check and --apply")
        jar_path = resolve_jar(args.jar)

        if args.check:
            return check_jar(jar_path, asm_cp)

        changed, log = apply_jar(jar_path, asm_cp)
        print(f"APPLY {jar_path.name}: {'PATCHED' if changed else 'ALREADY_APPLIED'} ({log})")
        return 0
    except (FileNotFoundError, KeyError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
