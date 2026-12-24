#!/usr/bin/env python3
"""Swarm Run 6 N6 (MC 26.4) Mantle + TinkersConstruct network codec patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar and originally-STORED entries,
and atomically replaces jars with cleanup of temporary files.

Root cause (N6):
  `ShapedMaterialsRecipe$Serializer.toNetworkSafe` maps `Optional.empty()` grid cells to
  `IngredientLoadable.EMPTY` (wrapping `EMPTY_CUSTOM`, whose `getType()` intentionally
  throws `UnsupportedOperationException`). `MaterialRecipePattern.write` then encoded
  each distinct ingredient via `Ingredient.CONTENTS_STREAM_CODEC`, crashing
  `neoforge:recipe_content` sync on `tconstruct:tables/scorched_anvil_material` (and any
  shaped material recipe with blank slots).

Secondary traps found during bytecode audit (also fixed symmetrically below):
  - `MaterialValueIngredient.items()` reads `MaterialRecipeCache.getSortedRecipes()`,
    which is empty while `neoforge:recipe_content` is decoding on the client. Using
    `Ingredient.isEmpty()` (as `IngredientLoadable.ALLOW_EMPTY.encode` and
    `MaterialRecipePattern.create` did) treats `tconstruct:material_value` (used in
    `travelers/{boots,chestplate,goggles,pants,shield}`) as empty, dropping it to `' '`
    and causing `MaterialRecipePattern.symbols` to throw `IllegalArgumentException`.
  - `Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC` also drops temporarily empty
    `HolderSet.Named` tag ingredients to `Optional.empty()` on decode; using a 1-byte
    presence boolean + `Ingredient.CONTENTS_STREAM_CODEC` guarded by
    `ing == null || IngredientLoadable.isEmpty(ing)` safely round-trips the `EMPTY`
    sentinel while preserving custom ingredients (even with empty `items()`) and empty
    `HolderSet.Named` tags verbatim.
  - `FluidOutput$Loadable.REQUIRED` wraps `FluidStackLoadable.REQUIRED_STACK_NBT`
    (`OPTIONAL_STACK_NBT.validate(NOT_EMPTY)` -> `MappedLoadable$Record`), which throws
    `EncoderException`/`DecoderException` on `FluidStack.EMPTY` (the exact fluid twin of
    Run 5 N4 `ItemOutput$Loadable` when a `FluidOutput$OfTagPreference` tag is empty).

Target jars (2):
1. Mantle-26.4-1.11-port.5.jar (4 classes; Run 5 `ItemOutput$Loadable` untouched):
   - `slimeknights/mantle/data/loadable/common/IngredientLoadable`:
     * Adds `public static synthetic oalgo$writeIngredient(RegistryFriendlyByteBuf, Ingredient)`
       and `oalgo$readIngredient(RegistryFriendlyByteBuf)` using a presence boolean +
       `Ingredient.CONTENTS_STREAM_CODEC` guarded strictly by
       `ing == null || IngredientLoadable.isEmpty(ing)`.
     * Routes both `ALLOW_EMPTY` and `DISALLOW_EMPTY` `encode`/`decode` through those
       helpers whenever `buf instanceof RegistryFriendlyByteBuf` (keeping `this.codec` for
       plain `FriendlyByteBuf` and keeping JSON `convert`/`serialize` unchanged).
   - `slimeknights/mantle/recipe/crafting/ShapedRetexturedRecipe`:
     * Symmetrically swaps `Ingredient.CONTENTS_STREAM_CODEC` in `lambda$static$0` /
       `lambda$static$1` (`texture`) to `oalgo$writeIngredient` / `oalgo$readIngredient`.
   - `slimeknights/mantle/recipe/ingredient/FluidContainerIngredient`:
     * Replaces `display` write in `lambda$static$0` with `oalgo$writeIngredient(buf, display)`
       (wire-compatible with unchanged `lambda$static$1`: `null` and `EMPTY` both write
       `false` -> decode as `null`, which `items()`/`display()` already handle).
   - `slimeknights/mantle/recipe/helper/FluidOutput$Loadable`:
     * Uses `FluidStackLoadable.OPTIONAL_STACK_NBT` directly in `encode`/`decode`
       (wire-identical `FluidStack.OPTIONAL_STREAM_CODEC`; `FluidOutput.fromStack` maps
       `FluidStack.EMPTY` -> `FluidOutput.EMPTY`; JSON `deserialize`/`serialize` keep
       `this.stack` unchanged).
2. TinkersConstruct-26.4-3.12.1-port.11.jar (2 classes; prior patches untouched):
   - `slimeknights/tconstruct/library/recipe/material/MaterialRecipePattern`:
     * Swaps `Ingredient.CONTENTS_STREAM_CODEC` in `write` / `read` to
       `oalgo$writeIngredient` / `oalgo$readIngredient` (fixes N6).
     * Swaps `Ingredient.isEmpty()` -> `IngredientLoadable.isEmpty(Ingredient)` in `create`
       so `MaterialValueIngredient` / empty tags are never erased to `' '` before `symbols`.
   - `slimeknights/tconstruct/library/recipe/ingredient/MaterialIngredient$Serializer`:
     * Symmetrically swaps `Ingredient.CONTENTS_STREAM_CODEC` in `encode` / `decode`
       (`nested`) to `oalgo$writeIngredient` / `oalgo$readIngredient`.

Usage:
    python port/tools/patch_swarm_run6_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run6_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars

MANTLE_JAR = "Mantle-26.4-1.11-port.5.jar"
TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun6Patcher {
    private static final String IL = "slimeknights/mantle/data/loadable/common/IngredientLoadable";
    private static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    private static final String RBUF = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String FBUF = "net/minecraft/network/FriendlyByteBuf";
    private static final String SC = "net/minecraft/network/codec/StreamCodec";
    private static final String TM = "slimeknights/mantle/util/typed/TypedMap";
    private static final String CL = "slimeknights/mantle/data/loadable/common/CodecLoadable";
    private static final String RL = "slimeknights/mantle/data/loadable/record/RecordLoadable";
    private static final String LDB = "slimeknights/mantle/data/loadable/Loadable";
    private static final String FSL = "slimeknights/mantle/data/loadable/common/FluidStackLoadable";
    private static final String FO = "slimeknights/mantle/recipe/helper/FluidOutput";
    private static final String FO_L = "slimeknights/mantle/recipe/helper/FluidOutput$Loadable";
    private static final String SRR = "slimeknights/mantle/recipe/crafting/ShapedRetexturedRecipe";
    private static final String FCI = "slimeknights/mantle/recipe/ingredient/FluidContainerIngredient";
    private static final String FI = "slimeknights/mantle/recipe/ingredient/FluidIngredient";
    private static final String MRP = "slimeknights/tconstruct/library/recipe/material/MaterialRecipePattern";
    private static final String MI = "slimeknights/tconstruct/library/recipe/ingredient/MaterialIngredient";
    private static final String MI_S = "slimeknights/tconstruct/library/recipe/ingredient/MaterialIngredient$Serializer";

    private static final String W_NAME = "oalgo$writeIngredient";
    private static final String W_DESC = "(L" + RBUF + ";L" + ING + ";)V";
    private static final String R_NAME = "oalgo$readIngredient";
    private static final String R_DESC = "(L" + RBUF + ";)L" + ING + ";";

    private static final String SC_ENC_DESC = "(Ljava/lang/Object;Ljava/lang/Object;)V";
    private static final String SC_DEC_DESC = "(Ljava/lang/Object;)Ljava/lang/Object;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: SwarmRun6Patcher <apply|check> <mantleJar> <tconJar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path mantleJar = Paths.get(args[1]);
        Path tconJar = Paths.get(args[2]);
        if (!Files.isRegularFile(mantleJar)) {
            System.err.println("Missing jar: " + mantleJar);
            System.exit(2);
        }
        if (!Files.isRegularFile(tconJar)) {
            System.err.println("Missing jar: " + tconJar);
            System.exit(2);
        }

        int pending = 0;
        pending += processMantle(mantleJar, apply);
        pending += processTcon(tconJar, apply);

        if (!apply && pending > 0) {
            System.exit(1);
        }
    }

    private static int processMantle(Path jar, boolean apply) throws Exception {
        Map<String, byte[]> updates = new LinkedHashMap<>();
        int pending = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            pending += handleClass(zf, jar, IL + ".class", apply, updates, SwarmRun6Patcher::isIngredientLoadablePatched, SwarmRun6Patcher::patchIngredientLoadable);
            pending += handleClass(zf, jar, SRR + ".class", apply, updates, SwarmRun6Patcher::isShapedRetexturedPatched, SwarmRun6Patcher::patchShapedRetextured);
            pending += handleClass(zf, jar, FCI + ".class", apply, updates, SwarmRun6Patcher::isFluidContainerPatched, SwarmRun6Patcher::patchFluidContainer);
            pending += handleClass(zf, jar, FO_L + ".class", apply, updates, SwarmRun6Patcher::isFluidOutputLoadablePatched, SwarmRun6Patcher::patchFluidOutputLoadable);
        }
        if (apply && !updates.isEmpty()) {
            rewriteJar(jar, updates);
        }
        return pending;
    }

    private static int processTcon(Path jar, boolean apply) throws Exception {
        Map<String, byte[]> updates = new LinkedHashMap<>();
        int pending = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            pending += handleClass(zf, jar, MRP + ".class", apply, updates, SwarmRun6Patcher::isMaterialRecipePatternPatched, SwarmRun6Patcher::patchMaterialRecipePattern);
            pending += handleClass(zf, jar, MI_S + ".class", apply, updates, SwarmRun6Patcher::isMaterialIngredientSerializerPatched, SwarmRun6Patcher::patchMaterialIngredientSerializer);
        }
        if (apply && !updates.isEmpty()) {
            rewriteJar(jar, updates);
        }
        return pending;
    }

    @FunctionalInterface
    private interface Checker {
        boolean test(ClassNode cn);
    }

    @FunctionalInterface
    private interface Patcher {
        void accept(ClassNode cn);
    }

    private static int handleClass(
            ZipFile zf, Path jar, String entry, boolean apply,
            Map<String, byte[]> updates, Checker checker, Patcher patcher) throws Exception {
        ZipEntry ze = zf.getEntry(entry);
        if (ze == null) {
            throw new IllegalStateException("Missing entry " + entry + " in " + jar.getFileName());
        }
        byte[] orig;
        try (InputStream is = zf.getInputStream(ze)) {
            orig = is.readAllBytes();
        }
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        if (checker.test(cn)) {
            System.out.println("[ASM OK] " + jar.getFileName() + " :: " + entry);
            return 0;
        }
        if (!apply) {
            System.out.println("[ASM PENDING] " + jar.getFileName() + " :: " + entry);
            return 1;
        }
        patcher.accept(cn);
        if (!checker.test(cn)) {
            throw new IllegalStateException("Post-patch check failed for " + entry + " in " + jar.getFileName());
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);
        updates.put(entry, out);
        System.out.println("[ASM PATCHED] " + jar.getFileName() + " :: " + entry);
        return 1;
    }

    // ---- 1. IngredientLoadable ----

    private static final String IL_ENC_DESC = "(L" + FBUF + ";L" + ING + ";)V";
    private static final String IL_DEC_DESC = "(L" + FBUF + ";L" + TM + ";)L" + ING + ";";

    private static boolean isIngredientLoadablePatched(ClassNode cn) {
        MethodNode w = findMethod(cn, W_NAME, W_DESC);
        MethodNode r = findMethod(cn, R_NAME, R_DESC);
        MethodNode enc = findMethod(cn, "encode", IL_ENC_DESC);
        MethodNode dec = findMethod(cn, "decode", IL_DEC_DESC);
        if (w == null || r == null || enc == null || dec == null) return false;
        return hasStaticCall(w, IL, "isEmpty", "(L" + ING + ";)Z")
                && hasStaticCall(enc, IL, W_NAME, W_DESC)
                && !hasFieldGet(enc, IL, "ALLOW_EMPTY")
                && !hasVirtualCall(enc, ING, "isEmpty", "()Z")
                && hasStaticCall(dec, IL, R_NAME, R_DESC)
                && !hasFieldGet(dec, IL, "ALLOW_EMPTY");
    }

    private static void patchIngredientLoadable(ClassNode cn) {
        cn.methods.removeIf(mn ->
                (W_NAME.equals(mn.name) && W_DESC.equals(mn.desc))
                        || (R_NAME.equals(mn.name) && R_DESC.equals(mn.desc)));

        // public static synthetic void oalgo$writeIngredient(RegistryFriendlyByteBuf, Ingredient)
        MethodNode w = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                W_NAME, W_DESC, null, null);
        LabelNode wEmpty = new LabelNode();
        InsnList wl = w.instructions;
        wl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wl.add(new JumpInsnNode(Opcodes.IFNULL, wEmpty));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IL, "isEmpty", "(L" + ING + ";)Z", false));
        wl.add(new JumpInsnNode(Opcodes.IFNE, wEmpty));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new InsnNode(Opcodes.ICONST_1));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RBUF, "writeBoolean", "(Z)L" + FBUF + ";", false));
        wl.add(new InsnNode(Opcodes.POP));
        wl.add(new FieldInsnNode(Opcodes.GETSTATIC, ING, "CONTENTS_STREAM_CODEC", "L" + SC + ";"));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SC, "encode", SC_ENC_DESC, true));
        wl.add(new InsnNode(Opcodes.RETURN));
        wl.add(wEmpty);
        wl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new InsnNode(Opcodes.ICONST_0));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RBUF, "writeBoolean", "(Z)L" + FBUF + ";", false));
        wl.add(new InsnNode(Opcodes.POP));
        wl.add(new InsnNode(Opcodes.RETURN));
        w.maxStack = 3;
        w.maxLocals = 2;
        cn.methods.add(w);

        // public static synthetic Ingredient oalgo$readIngredient(RegistryFriendlyByteBuf)
        MethodNode r = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                R_NAME, R_DESC, null, null);
        LabelNode rEmpty = new LabelNode();
        InsnList rl = r.instructions;
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RBUF, "readBoolean", "()Z", false));
        rl.add(new JumpInsnNode(Opcodes.IFEQ, rEmpty));
        rl.add(new FieldInsnNode(Opcodes.GETSTATIC, ING, "CONTENTS_STREAM_CODEC", "L" + SC + ";"));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SC, "decode", SC_DEC_DESC, true));
        rl.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        rl.add(new InsnNode(Opcodes.ARETURN));
        rl.add(rEmpty);
        rl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        rl.add(new FieldInsnNode(Opcodes.GETSTATIC, IL, "EMPTY", "L" + ING + ";"));
        rl.add(new InsnNode(Opcodes.ARETURN));
        r.maxStack = 2;
        r.maxLocals = 1;
        cn.methods.add(r);

        // encode(FriendlyByteBuf, Ingredient)
        MethodNode enc = requireMethod(cn, "encode", IL_ENC_DESC);
        LabelNode encFallback = new LabelNode();
        InsnList el = new InsnList();
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new TypeInsnNode(Opcodes.INSTANCEOF, RBUF));
        el.add(new JumpInsnNode(Opcodes.IFEQ, encFallback));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new TypeInsnNode(Opcodes.CHECKCAST, RBUF));
        el.add(new VarInsnNode(Opcodes.ALOAD, 2));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IL, W_NAME, W_DESC, false));
        el.add(new InsnNode(Opcodes.RETURN));
        el.add(encFallback);
        el.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, IL, "codec", "L" + CL + ";"));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new VarInsnNode(Opcodes.ALOAD, 2));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CL, "encode", "(L" + FBUF + ";Ljava/lang/Object;)V", false));
        el.add(new InsnNode(Opcodes.RETURN));
        enc.instructions = el;
        enc.tryCatchBlocks = new ArrayList<>();
        enc.localVariables = null;
        enc.maxStack = 3;
        enc.maxLocals = 3;

        // decode(FriendlyByteBuf, TypedMap)
        MethodNode dec = requireMethod(cn, "decode", IL_DEC_DESC);
        LabelNode decFallback = new LabelNode();
        InsnList dl = new InsnList();
        dl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dl.add(new TypeInsnNode(Opcodes.INSTANCEOF, RBUF));
        dl.add(new JumpInsnNode(Opcodes.IFEQ, decFallback));
        dl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dl.add(new TypeInsnNode(Opcodes.CHECKCAST, RBUF));
        dl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IL, R_NAME, R_DESC, false));
        dl.add(new InsnNode(Opcodes.ARETURN));
        dl.add(decFallback);
        dl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        dl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dl.add(new FieldInsnNode(Opcodes.GETFIELD, IL, "codec", "L" + CL + ";"));
        dl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        dl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CL, "decode", "(L" + FBUF + ";L" + TM + ";)Ljava/lang/Object;", false));
        dl.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        dl.add(new InsnNode(Opcodes.ARETURN));
        dec.instructions = dl;
        dec.tryCatchBlocks = new ArrayList<>();
        dec.localVariables = null;
        dec.maxStack = 3;
        dec.maxLocals = 3;
    }

    // ---- 2. ShapedRetexturedRecipe ----

    private static final String SRR_ENC_DESC = "(L" + RBUF + ";L" + SRR + ";)V";
    private static final String SRR_DEC_DESC = "(L" + RBUF + ";)L" + SRR + ";";

    private static boolean isShapedRetexturedPatched(ClassNode cn) {
        MethodNode enc = findMethod(cn, "lambda$static$0", SRR_ENC_DESC);
        MethodNode dec = findMethod(cn, "lambda$static$1", SRR_DEC_DESC);
        if (enc == null || dec == null) return false;
        return hasStaticCall(enc, IL, W_NAME, W_DESC)
                && !hasFieldGet(enc, ING, "CONTENTS_STREAM_CODEC")
                && hasStaticCall(dec, IL, R_NAME, R_DESC)
                && !hasFieldGet(dec, ING, "CONTENTS_STREAM_CODEC");
    }

    private static void patchShapedRetextured(ClassNode cn) {
        MethodNode enc = requireMethod(cn, "lambda$static$0", SRR_ENC_DESC);
        MethodNode dec = requireMethod(cn, "lambda$static$1", SRR_DEC_DESC);
        replaceContentsEncode(enc, SRR + ".lambda$static$0");
        replaceContentsDecode(dec, SRR + ".lambda$static$1");
    }

    // ---- 3. FluidContainerIngredient ----

    private static final String FCI_ENC_DESC = "(L" + RBUF + ";L" + FCI + ";)V";

    private static boolean isFluidContainerPatched(ClassNode cn) {
        MethodNode enc = findMethod(cn, "lambda$static$0", FCI_ENC_DESC);
        if (enc == null) return false;
        return hasStaticCall(enc, IL, W_NAME, W_DESC)
                && !hasFieldGet(enc, ING, "CONTENTS_STREAM_CODEC");
    }

    private static void patchFluidContainer(ClassNode cn) {
        MethodNode enc = requireMethod(cn, "lambda$static$0", FCI_ENC_DESC);
        if (!hasFieldGet(enc, ING, "CONTENTS_STREAM_CODEC")) {
            throw new IllegalStateException("Unexpected bytecode in " + FCI + ".lambda$static$0");
        }
        InsnList el = new InsnList();
        el.add(new FieldInsnNode(Opcodes.GETSTATIC, FI, "LOADABLE", "L" + LDB + ";"));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, FCI, "fluidIngredient", "L" + FI + ";"));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LDB, "encode", "(L" + FBUF + ";Ljava/lang/Object;)V", true));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ALOAD, 1));
        el.add(new FieldInsnNode(Opcodes.GETFIELD, FCI, "display", "L" + ING + ";"));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IL, W_NAME, W_DESC, false));
        el.add(new InsnNode(Opcodes.RETURN));
        enc.instructions = el;
        enc.tryCatchBlocks = new ArrayList<>();
        enc.localVariables = null;
        enc.maxStack = 3;
        enc.maxLocals = 2;
    }

    // ---- 4. FluidOutput$Loadable ----

    private static final String FO_ENC_DESC = "(L" + FBUF + ";L" + FO + ";)V";
    private static final String FO_DEC_DESC = "(L" + FBUF + ";L" + TM + ";)L" + FO + ";";

    private static boolean isFluidOutputLoadablePatched(ClassNode cn) {
        MethodNode enc = findMethod(cn, "encode", FO_ENC_DESC);
        MethodNode dec = findMethod(cn, "decode", FO_DEC_DESC);
        if (enc == null || dec == null) return false;
        return hasFieldGet(enc, FSL, "OPTIONAL_STACK_NBT")
                && !hasFieldGet(enc, FO_L, "stack")
                && hasFieldGet(dec, FSL, "OPTIONAL_STACK_NBT")
                && !hasFieldGet(dec, FO_L, "stack");
    }

    private static void patchFluidOutputLoadable(ClassNode cn) {
        MethodNode enc = requireMethod(cn, "encode", FO_ENC_DESC);
        MethodNode dec = requireMethod(cn, "decode", FO_DEC_DESC);
        replaceThisStackField(enc, FO_L + ".encode");
        replaceThisStackField(dec, FO_L + ".decode");
    }

    private static void replaceThisStackField(MethodNode mn, String label) {
        List<FieldInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && FO_L.equals(fi.owner)
                    && "stack".equals(fi.name)
                    && ("L" + RL + ";").equals(fi.desc)) {
                targets.add(fi);
            }
        }
        int count = 0;
        for (FieldInsnNode fi : targets) {
            AbstractInsnNode prev = prevReal(fi);
            if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
                throw new IllegalStateException("Expected ALOAD 0 before GETFIELD stack in " + label);
            }
            mn.instructions.remove(prev);
            mn.instructions.set(fi, new FieldInsnNode(Opcodes.GETSTATIC, FSL, "OPTIONAL_STACK_NBT", "L" + RL + ";"));
            count++;
        }
        if (count != 1) {
            throw new IllegalStateException("Expected 1 GETFIELD stack in " + label + ", found " + count);
        }
    }

    // ---- 5. MaterialRecipePattern ----

    private static final String MRP_W_DESC = "(L" + RBUF + ";Ljava/util/List;Ljava/util/List;)V";
    private static final String MRP_R_DESC = "(L" + RBUF + ";II)L" + MRP + "$WireData;";
    private static final String MRP_C_DESC = "(IILnet/minecraft/core/NonNullList;)Lnet/minecraft/world/item/crafting/ShapedRecipePattern;";

    private static boolean isMaterialRecipePatternPatched(ClassNode cn) {
        MethodNode w = findMethod(cn, "write", MRP_W_DESC);
        MethodNode r = findMethod(cn, "read", MRP_R_DESC);
        MethodNode c = findMethod(cn, "create", MRP_C_DESC);
        if (w == null || r == null || c == null) return false;
        return hasStaticCall(w, IL, W_NAME, W_DESC)
                && !hasFieldGet(w, ING, "CONTENTS_STREAM_CODEC")
                && hasStaticCall(r, IL, R_NAME, R_DESC)
                && !hasFieldGet(r, ING, "CONTENTS_STREAM_CODEC")
                && hasStaticCall(c, IL, "isEmpty", "(L" + ING + ";)Z")
                && !hasVirtualCall(c, ING, "isEmpty", "()Z");
    }

    private static void patchMaterialRecipePattern(ClassNode cn) {
        MethodNode w = requireMethod(cn, "write", MRP_W_DESC);
        MethodNode r = requireMethod(cn, "read", MRP_R_DESC);
        MethodNode c = requireMethod(cn, "create", MRP_C_DESC);
        if (!hasStaticCall(w, IL, W_NAME, W_DESC)) {
            replaceContentsEncode(w, MRP + ".write");
        }
        if (!hasStaticCall(r, IL, R_NAME, R_DESC)) {
            replaceContentsDecode(r, MRP + ".read");
        }
        if (!hasStaticCall(c, IL, "isEmpty", "(L" + ING + ";)Z")) {
            List<MethodInsnNode> calls = new ArrayList<>();
            for (AbstractInsnNode n = c.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && ING.equals(mi.owner)
                        && "isEmpty".equals(mi.name)
                        && "()Z".equals(mi.desc)) {
                    calls.add(mi);
                }
            }
            int swapped = 0;
            for (MethodInsnNode mi : calls) {
                c.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, IL, "isEmpty", "(L" + ING + ";)Z", false));
                swapped++;
            }
            if (swapped != 1) {
                throw new IllegalStateException("Expected 1 Ingredient.isEmpty() in " + MRP + ".create, found " + swapped);
            }
        }
    }

    // ---- 6. MaterialIngredient$Serializer ----

    private static final String MIS_ENC_DESC = "(L" + FBUF + ";L" + MI + ";)V";
    private static final String MIS_DEC_DESC = "(L" + FBUF + ";L" + TM + ";)L" + MI + ";";

    private static boolean isMaterialIngredientSerializerPatched(ClassNode cn) {
        MethodNode enc = findMethod(cn, "encode", MIS_ENC_DESC);
        MethodNode dec = findMethod(cn, "decode", MIS_DEC_DESC);
        if (enc == null || dec == null) return false;
        return hasStaticCall(enc, IL, W_NAME, W_DESC)
                && !hasFieldGet(enc, ING, "CONTENTS_STREAM_CODEC")
                && hasStaticCall(dec, IL, R_NAME, R_DESC)
                && !hasFieldGet(dec, ING, "CONTENTS_STREAM_CODEC");
    }

    private static void patchMaterialIngredientSerializer(ClassNode cn) {
        MethodNode enc = requireMethod(cn, "encode", MIS_ENC_DESC);
        MethodNode dec = requireMethod(cn, "decode", MIS_DEC_DESC);
        replaceContentsEncode(enc, MI_S + ".encode");
        replaceContentsDecode(dec, MI_S + ".decode");
    }

    // ---- Pattern helpers ----

    private static void replaceContentsEncode(MethodNode mn, String label) {
        int count = 0;
        List<FieldInsnNode> gets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isContentsCodecGet(n)) gets.add((FieldInsnNode) n);
        }
        for (FieldInsnNode get : gets) {
            AbstractInsnNode cur = nextReal(get);
            MethodInsnNode call = null;
            int depth = 0;
            while (cur != null && depth < 8) {
                if (cur instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && SC.equals(mi.owner)
                        && "encode".equals(mi.name)
                        && SC_ENC_DESC.equals(mi.desc)) {
                    call = mi;
                    break;
                }
                if (cur instanceof JumpInsnNode || cur instanceof FrameNode || cur instanceof MethodInsnNode) {
                    break;
                }
                cur = nextReal(cur);
                depth++;
            }
            if (call == null) {
                throw new IllegalStateException("Could not find matching StreamCodec.encode in " + label);
            }
            mn.instructions.remove(get);
            mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, IL, W_NAME, W_DESC, false));
            count++;
        }
        if (count != 1) {
            throw new IllegalStateException("Expected 1 CONTENTS_STREAM_CODEC.encode in " + label + ", found " + count);
        }
    }

    private static void replaceContentsDecode(MethodNode mn, String label) {
        int count = 0;
        List<FieldInsnNode> gets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isContentsCodecGet(n)) gets.add((FieldInsnNode) n);
        }
        for (FieldInsnNode get : gets) {
            AbstractInsnNode cur = nextReal(get);
            MethodInsnNode call = null;
            int depth = 0;
            while (cur != null && depth < 6) {
                if (cur instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && SC.equals(mi.owner)
                        && "decode".equals(mi.name)
                        && SC_DEC_DESC.equals(mi.desc)) {
                    call = mi;
                    break;
                }
                if (cur instanceof JumpInsnNode || cur instanceof FrameNode || cur instanceof MethodInsnNode) {
                    break;
                }
                cur = nextReal(cur);
                depth++;
            }
            if (call == null) {
                throw new IllegalStateException("Could not find matching StreamCodec.decode in " + label);
            }
            AbstractInsnNode after = nextReal(call);
            mn.instructions.remove(get);
            mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, IL, R_NAME, R_DESC, false));
            if (after instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ING.equals(ti.desc)) {
                mn.instructions.remove(after);
            }
            count++;
        }
        if (count != 1) {
            throw new IllegalStateException("Expected 1 CONTENTS_STREAM_CODEC.decode in " + label + ", found " + count);
        }
    }

    private static boolean isContentsCodecGet(AbstractInsnNode n) {
        return n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && ING.equals(fi.owner)
                && "CONTENTS_STREAM_CODEC".equals(fi.name)
                && ("L" + SC + ";").equals(fi.desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c instanceof LineNumberNode || c instanceof LabelNode) c = c.getNext();
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getPrevious();
        while (c instanceof LineNumberNode || c instanceof LabelNode) c = c.getPrevious();
        return c;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static boolean hasStaticCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) return true;
        }
        return false;
    }

    private static boolean hasVirtualCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) return true;
        }
        return false;
    }

    private static boolean hasFieldGet(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi
                    && (fi.getOpcode() == Opcodes.GETSTATIC || fi.getOpcode() == Opcodes.GETFIELD)
                    && owner.equals(fi.owner)
                    && name.equals(fi.name)) return true;
        }
        return false;
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws Exception {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun6.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    ZipEntry outEntry = new ZipEntry(name);
                    if (ze.getTime() > 0) outEntry.setTime(ze.getTime());
                    byte[] replaced = updates.get(name);
                    if (replaced != null) {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                        outZip.putNextEntry(outEntry);
                        outZip.write(replaced);
                        outZip.closeEntry();
                    } else {
                        byte[] raw;
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        boolean keepStored = ze.isDirectory()
                                || ze.getMethod() == ZipEntry.STORED
                                || name.toLowerCase(Locale.ROOT).endsWith(".jar");
                        if (keepStored) {
                            CRC32 crc = new CRC32();
                            crc.update(raw);
                            outEntry.setMethod(ZipEntry.STORED);
                            outEntry.setSize(raw.length);
                            outEntry.setCompressedSize(raw.length);
                            outEntry.setCrc(crc.getValue());
                        } else {
                            outEntry.setMethod(ZipEntry.DEFLATED);
                        }
                        outZip.putNextEntry(outEntry);
                        outZip.write(raw);
                        outZip.closeEntry();
                    }
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def run_asm(mantle_jar: Path, tcon_jar: Path, apply: bool, asm_dir: str | None) -> int:
    for jar in (mantle_jar, tcon_jar):
        if not jar.is_file():
            print(f"ERROR: missing jar: {jar}", file=sys.stderr)
            return 2
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")
    with tempfile.TemporaryDirectory(prefix="swarm_run6_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun6Patcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(f"ERROR: javac failed:\n{c_res.stdout}{c_res.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [
                java,
                "-cp",
                f"{td_path}{os.pathsep}{cp}",
                "SwarmRun6Patcher",
                mode,
                str(mantle_jar),
                str(tcon_jar),
            ],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.stderr.strip():
            print(r_res.stderr.strip(), file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 6 N6 fixes (Mantle + TinkersConstruct network codecs)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply Run 6 N6 fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check Run 6 N6 fixes in MODS_DIR (exit 1 if pending).")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    rc = run_asm(mods_dir / MANTLE_JAR, mods_dir / TCON_JAR, apply=apply, asm_dir=args.asm_dir)
    if rc == 0:
        print(f"Run6-N6 {'apply' if apply else 'check'}: OK (6 classes across 2 jars)")
    elif rc == 1 and not apply:
        print("Run6-N6 check: pending class(es) found")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
