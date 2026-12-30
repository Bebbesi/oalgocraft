#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lossless PNG optimization patcher (Slice 10, MC 26.4 / Java 25).

Targets (all optional when passing --mods <dir> or individual JAR paths):
  1. AlmostReliable-Suite-26.4.jar
     - AlmostUnifiedCommon.RUNTIME: add ACC_VOLATILE (fixes cross-thread null-runtime visibility race).
     - CRTLookup.getLink(Identifier): replace stubbed Utils.getRL() alloc + unconditional null with ACONST_NULL; ARETURN.
     - AlmostJEI.registerAdvanced(IAdvancedRegistration): early RETURN when CRTLookup.getLink unconditionally returns null
       (eliminates 1,292 stateless Decorator allocations, 1,292 INFO log lines, and per-frame getIdentifier churn).
     - TagReloadHandler.oalgo$patchPendingTags: HashMap.newHashMap(size) to avoid 9,980-entry rehash at 7,485.
  2. JEI-Suite-26.4.jar
     - AdvancedRegistration.addRecipeCategoryDecorator: downgrade Logger.info -> Logger.debug.
     - jeresources.util.LootTableHelper + Compatibility.init: single indexed loop over LootPool entries with int[] cached
       weights (no 3x Stream pipelines, single reflective Field.getInt per entry), reusable ThreadLocal IdentityHashMap
       for cycle tracking, and cycle-safe per-initCompatibility() LootTable -> List<LootDrop> memoization cache.
     - mezz.jei.neoforge.platform.ItemStackHelper: cache 3 furnace BlockStates + ThreadLocal<RandomSource> in createFuelContext.
     - FuelRecipeMaker + VanillaPlugin.registerRecipes: pre-filter DataComponents.COOKING_FUEL stacks once (80k x1 instead of x3)
       and build FuelingRecipes via indexed loop.
     - IngredientFilter.onIngredientsVisibilityChanged: hoist getIngredientHelper(type) across loop iterations.
  3. KubeJS-Suite-26.4.jar
     - RegistryType$Scanner.scan: replace Thread.currentThread().getStackTrace() (286x at boot) with StackWalker
       (RETAIN_CLASS_REFERENCE; no StackTraceElement[] or line-number resolution).
     - KubeJSJEIPlugin.onRuntimeAvailable: build category HashMap directly (drop Collectors.toMap copy), defer
       getAllIngredients(ITEM_STACK/FLUID_STACK) into non-empty remote removal branches, and fast-path simple single-item
       vanilla Ingredients via IdentityHashMap before CompoundIngredient fallback.
     - KubeJSReloadPerf26.forEachReplace: reuse ThreadLocal<IdentityHashMap> seen-set instead of allocating per call.
  4. FTB-Suite-26.4.jar
     - Lossless PNG metadata chunk stripping: keep IHDR/PLTE/tRNS/IDAT/IEND verbatim (CRC32 verified); drop
       zTXt/tEXt/iTXt/iCCP/pHYs/tIME/eXIf/cHRM/bKGD/sBIT (~740 KB saved across 164 PNGs).
  5. Curios-Suite-26.4.jar
     - CuriosCommonEvents.lambda$livingEquipmentChange$0: lazy HashMultimap allocated only when a SlotAttribute is seen,
       with non-empty guard on BOTH from and to stacks (no Collections.singleton or empty addTransientSlotModifiers).
     - CuriosCommonEvents.entityConstructing: use CuriosApi.getCuriosInventoryOrNull + null check (no Optional/lambda per mob).
     - Wave-2 Spark fixes (CurioInventoryCapability, CombinedCuriosResourceHandler, CuriosResourceHandler,
       CurioStacksHandler, CuriosStacksResourceHandler, CurioInventory, EquipmentSlotManager, CuriosSlotProvider,
       ArmorSlotProvider): OalgoVersionedLinkedHashMap snapshot arrays (zero EntrySet/Iterator allocs, mutation-safe even
       for external getCurios().put/remove/replace), direct NonNullList reads skipping CurioStacksHandler.update() when
       clean and redundant Objects.checkIndex, thread-safe/tx-safe per-entity CombinedCuriosResourceHandler caching with
       zero-slot skipping & OALGO_EMPTY singleton, copy-on-write EquipmentSlotProvider[] + reentrancy-safe OalgoEqReducer
       pool, and ArmorSlotProvider prefiltered non-hand EquipmentSlot[].

Hard invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES).
  - CheckClassAdapter + Analyzer(BasicVerifier) on every transformed class before writing.
  - Raw duplicate (name, desc) member guard.
  - Preserve ZIP_STORED for META-INF/jarjar/*.jar and directories; strip META-INF/*.SF/.RSA/.DSA/.EC & manifest digests.
  - Supports --mods <dir>, --check <jar-or-dir>..., --apply <jar-or-dir>..., --asm-dir <dir>.
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

MARKER_NAME = "oalgo$opt10Patched"
MARKER_BYTES = MARKER_NAME.encode("ascii")
W2_MARKER_NAME = "oalgo$opt10W2Patched"
W2_MARKER_BYTES = W2_MARKER_NAME.encode("ascii")
CURIOS_W2_MARKER_CLS = "top/theillusivec4/curios/common/capability/CurioInventoryCapability.class"

AU_JAR = "AlmostReliable-Suite-26.4.jar"
JEI_JAR = "JEI-Suite-26.4.jar"
KJS_JAR = "KubeJS-Suite-26.4.jar"
FTB_JAR = "FTB-Suite-26.4.jar"
CURIOS_JAR = "Curios-Suite-26.4.jar"

ALL_TARGETS = (AU_JAR, JEI_JAR, KJS_JAR, FTB_JAR, CURIOS_JAR)

MARKED_CLASSES: dict[str, str] = {
    AU_JAR: "com/almostreliable/unified/AlmostUnifiedCommon.class",
    JEI_JAR: "mezz/jei/library/load/registration/AdvancedRegistration.class",
    KJS_JAR: "dev/latvian/mods/kubejs/registry/RegistryType$Scanner.class",
    CURIOS_JAR: "top/theillusivec4/curios/common/CuriosCommonEvents.class",
}

KEEP_PNG_CHUNKS = frozenset((b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"))
DROP_PNG_CHUNKS = frozenset((b"zTXt", b"tEXt", b"iTXt", b"iCCP", b"pHYs", b"tIME", b"eXIf", b"cHRM", b"bKGD", b"sBIT"))
PNG_SIG = b"\x89PNG\r\n\x1a\n"

# Standalone pure-JDK helper compiled with `javac --release 25` and injected into KubeJS-Suite.
OALGO_STACK_SCAN_HELPER_JAVA = r"""
package dev.latvian.mods.kubejs.registry;

import java.util.Set;
import java.util.function.Consumer;
import java.util.function.Function;
import java.util.stream.Stream;

public final class OalgoStackScanHelper implements Function<Stream<StackWalker.StackFrame>, Void>, Consumer<StackWalker.StackFrame> {
    private static final StackWalker WALKER = StackWalker.getInstance(StackWalker.Option.RETAIN_CLASS_REFERENCE);
    private final Set<String> modulesToSkip;
    private final Set<String> classesToScan;

    private OalgoStackScanHelper(Set<String> modulesToSkip, Set<String> classesToScan) {
        this.modulesToSkip = modulesToSkip;
        this.classesToScan = classesToScan;
    }

    public static void collectClasses(Set<String> modulesToSkip, Set<String> classesToScan) {
        WALKER.walk(new OalgoStackScanHelper(modulesToSkip, classesToScan));
    }

    @Override
    public Void apply(Stream<StackWalker.StackFrame> frames) {
        frames.forEach(this);
        return null;
    }

    @Override
    public void accept(StackWalker.StackFrame frame) {
        Class<?> cls = frame.getDeclaringClass();
        Module mod = cls.getModule();
        String modName = mod != null ? mod.getName() : null;
        if (modName != null && modulesToSkip.contains(modName)) {
            return;
        }
        String name = cls.getName();
        if (!classesToScan.contains(name)) {
            classesToScan.add(name);
        }
    }
}
"""

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class PatchOpt10 {
    static final String MARKER = "oalgo$opt10Patched";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        switch (mode) {
            case "au" -> patchAlmostReliable(inDir, outDir);
            case "jei" -> patchJei(inDir, outDir);
            case "kjs" -> patchKubeJs(inDir, outDir);
            case "curios" -> patchCurios(inDir, outDir);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }

    static ClassNode readClass(Path p) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        return cn;
    }

    static void checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + fn.name + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + mn.name + mn.desc);
            }
        }
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return fn;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Boolean.TRUE
            ));
        }
    }

    static void writeAndVerify(ClassNode cn, Path outFile) throws Exception {
        checkNoDuplicateMembers(cn);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader crCheck = new ClassReader(out);
        ClassNode cnCheck = new ClassNode(Opcodes.ASM9);
        crCheck.accept(new CheckClassAdapter(cnCheck, false), 0);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cnCheck.methods) {
            try {
                analyzer.analyze(cnCheck.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + cnCheck.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex
                );
            }
        }
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, out);
    }

    static void verifyGenerated(byte[] bytes, Path outFile) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(new CheckClassAdapter(cn, false), 0);
        checkNoDuplicateMembers(cn);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed on generated " + cn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex
                );
            }
        }
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, bytes);
    }

    static void clearMethodBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
    }

    // -------------------------------------------------------------------------
    // 1. AlmostReliable-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static void patchAlmostReliable(Path inDir, Path outDir) throws Exception {
        // 1a. CRTLookup.getLink: verify it unconditionally returns null before short-circuiting.
        ClassNode crt = readClass(inDir.resolve("com/almostreliable/unified/compat/viewer/CRTLookup.class"));
        MethodNode getLink = findMethod(
            crt,
            "getLink",
            "(Lnet/minecraft/resources/Identifier;)Lcom/almostreliable/unified/compat/viewer/ClientRecipeTracker$ClientRecipeLink;"
        );
        boolean returnsOnlyNull = true;
        for (AbstractInsnNode n = getLink.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev == null || prev.getOpcode() != Opcodes.ACONST_NULL) {
                    returnsOnlyNull = false;
                    break;
                }
            }
        }
        if (!returnsOnlyNull) {
            throw new IllegalStateException("CRTLookup.getLink no longer unconditionally returns null; aborting decorator bypass!");
        }
        clearMethodBody(getLink);
        getLink.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        getLink.instructions.add(new InsnNode(Opcodes.ARETURN));
        writeAndVerify(crt, outDir.resolve("com/almostreliable/unified/compat/viewer/CRTLookup.class"));

        // 1b. AlmostJEI.registerAdvanced: safe early return (saves 1,292 decorator allocs + 1,292 INFO lines + per-frame draw calls).
        ClassNode ajei = readClass(inDir.resolve("com/almostreliable/unified/compat/viewer/AlmostJEI.class"));
        MethodNode regAdv = findMethod(ajei, "registerAdvanced", "(Lmezz/jei/api/registration/IAdvancedRegistration;)V");
        clearMethodBody(regAdv);
        regAdv.instructions.add(new InsnNode(Opcodes.RETURN));
        writeAndVerify(ajei, outDir.resolve("com/almostreliable/unified/compat/viewer/AlmostJEI.class"));

        // 1c. AlmostUnifiedCommon.RUNTIME: add ACC_VOLATILE to prevent cross-thread visibility races.
        ClassNode auc = readClass(inDir.resolve("com/almostreliable/unified/AlmostUnifiedCommon.class"));
        FieldNode runtimeField = findField(auc, "RUNTIME", "Lcom/almostreliable/unified/core/AlmostUnifiedRuntimeImpl;");
        runtimeField.access |= Opcodes.ACC_VOLATILE;
        addMarker(auc);
        writeAndVerify(auc, outDir.resolve("com/almostreliable/unified/AlmostUnifiedCommon.class"));

        // 1d. TagReloadHandler.oalgo$patchPendingTags: HashMap.newHashMap(size) avoids 9,980-entry rehash at 7,485.
        ClassNode trh = readClass(inDir.resolve("com/almostreliable/unified/core/TagReloadHandler.class"));
        MethodNode patchPending = findMethod(trh, "oalgo$patchPendingTags", "(Ljava/util/List;)Ljava/util/List;");
        boolean replacedHashMapInit = false;
        for (AbstractInsnNode n = patchPending.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                    && n2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                    && n3 instanceof MethodInsnNode sz && sz.name.equals("size")
                    && n4 instanceof MethodInsnNode init && init.owner.equals("java/util/HashMap") && init.name.equals("<init>") && init.desc.equals("(I)V")) {
                    patchPending.instructions.remove(ti);
                    patchPending.instructions.remove(n1);
                    patchPending.instructions.set(n4, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "java/util/HashMap", "newHashMap", "(I)Ljava/util/HashMap;", false
                    ));
                    replacedHashMapInit = true;
                    break;
                }
            }
        }
        if (!replacedHashMapInit) {
            throw new IllegalStateException("Could not find new HashMap(map.size()) in TagReloadHandler.oalgo$patchPendingTags");
        }
        writeAndVerify(trh, outDir.resolve("com/almostreliable/unified/core/TagReloadHandler.class"));
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    // -------------------------------------------------------------------------
    // 2. JEI-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static void patchJei(Path inDir, Path outDir) throws Exception {
        // 2a. AdvancedRegistration.addRecipeCategoryDecorator: LOGGER.info -> LOGGER.debug.
        ClassNode advReg = readClass(inDir.resolve("mezz/jei/library/load/registration/AdvancedRegistration.class"));
        MethodNode addDec = findMethod(
            advReg,
            "addRecipeCategoryDecorator",
            "(Lmezz/jei/api/recipe/types/IRecipeType;Lmezz/jei/api/recipe/category/extensions/IRecipeCategoryDecorator;)V"
        );
        int infoReplaced = 0;
        for (AbstractInsnNode n = addDec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("org/apache/logging/log4j/Logger")
                && mi.name.equals("info")
                && mi.desc.equals("(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V")) {
                mi.name = "debug";
                infoReplaced++;
            }
        }
        if (infoReplaced != 1) {
            throw new IllegalStateException("Expected 1 Logger.info call in AdvancedRegistration.addRecipeCategoryDecorator, got " + infoReplaced);
        }
        addMarker(advReg);
        writeAndVerify(advReg, outDir.resolve("mezz/jei/library/load/registration/AdvancedRegistration.class"));

        // 2b. jeresources.util.LootTableHelper + Compatibility.init
        patchJerLootTableHelper(inDir, outDir);

        // 2c. mezz.jei.neoforge.platform.ItemStackHelper: cached BlockStates + ThreadLocal<RandomSource>
        patchJeiItemStackHelper(inDir, outDir);

        // 2d. FuelRecipeMaker + VanillaPlugin.registerRecipes + BurnTime Comparator
        patchJeiFuelRecipes(inDir, outDir);

        // 2e. IngredientFilter.onIngredientsVisibilityChanged: hoist getIngredientHelper(type)
        patchJeiIngredientFilter(inDir, outDir);
    }

    static void patchJerLootTableHelper(Path inDir, Path outDir) throws Exception {
        ClassNode lth = readClass(inDir.resolve("jeresources/util/LootTableHelper.class"));

        // Add fields for reusable drop cache + cycle counter
        if (!hasField(lth, "oalgo$dropCache", "Ljava/lang/ThreadLocal;")) {
            lth.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$dropCache", "Ljava/lang/ThreadLocal;", null, null));
        }
        if (!hasField(lth, "oalgo$cycleHits", "Ljava/lang/ThreadLocal;")) {
            lth.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$cycleHits", "Ljava/lang/ThreadLocal;", null, null));
        }

        // Init new ThreadLocals in <clinit>
        MethodNode clinit = findMethod(lth, "<clinit>", "()V");
        InsnList initFields = new InsnList();
        initFields.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        initFields.add(new InsnNode(Opcodes.DUP));
        initFields.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initFields.add(new FieldInsnNode(Opcodes.PUTSTATIC, lth.name, "oalgo$dropCache", "Ljava/lang/ThreadLocal;"));
        initFields.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        initFields.add(new InsnNode(Opcodes.DUP));
        initFields.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initFields.add(new FieldInsnNode(Opcodes.PUTSTATIC, lth.name, "oalgo$cycleHits", "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insert(initFields);

        // Add oalgo$beginDropCache()V and oalgo$endDropCache()V
        MethodNode beginCache = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$beginDropCache", "()V", null, null);
        beginCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$dropCache", "Ljava/lang/ThreadLocal;"));
        beginCache.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        beginCache.instructions.add(new InsnNode(Opcodes.DUP));
        beginCache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        beginCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        beginCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$cycleHits", "Ljava/lang/ThreadLocal;"));
        beginCache.instructions.add(new InsnNode(Opcodes.ICONST_1));
        beginCache.instructions.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        beginCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        beginCache.instructions.add(new InsnNode(Opcodes.RETURN));
        lth.methods.add(beginCache);

        MethodNode endCache = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$endDropCache", "()V", null, null);
        endCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$dropCache", "Ljava/lang/ThreadLocal;"));
        endCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        endCache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$cycleHits", "Ljava/lang/ThreadLocal;"));
        endCache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        endCache.instructions.add(new InsnNode(Opcodes.RETURN));
        lth.methods.add(endCache);

        // Reuse IdentityHashMap in oalgo$w4ExitTable (call clear() instead of remove() when empty!)
        MethodNode exitTable = findMethod(lth, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V");
        int removedCalls = 0;
        for (AbstractInsnNode n = exitTable.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/ThreadLocal") && mi.name.equals("remove")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev instanceof FieldInsnNode fi && fi.name.equals("oalgo$w4ActiveTables")) {
                    // Replace GETSTATIC + INVOKEVIRTUAL remove with NOP (no-op; map is already empty and reusable!)
                    exitTable.instructions.set(prev, new InsnNode(Opcodes.NOP));
                    exitTable.instructions.set(n, new InsnNode(Opcodes.NOP));
                    removedCalls++;
                }
            }
            n = nxt;
        }
        if (removedCalls != 1) {
            throw new IllegalStateException("Expected 1 ThreadLocal.remove in LootTableHelper.oalgo$w4ExitTable, got " + removedCalls);
        }

        // Replace oalgo$w4EnterTable cycle return (2nd ICONST_0; IRETURN, after IdentityHashMap.put) to increment cycleHits[0]
        // Note: 1st ICONST_0; IRETURN (bci 4-5) is the `if (table == null) return false;` guard where local 1 is uninitialized!
        MethodNode enterTable = findMethod(lth, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z");
        List<AbstractInsnNode> falseReturnInsn = new ArrayList<>();
        for (AbstractInsnNode n = enterTable.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IRETURN) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    falseReturnInsn.add(prev);
                }
            }
        }
        if (falseReturnInsn.size() != 2) {
            throw new IllegalStateException("Expected 2 ICONST_0; IRETURN sites (null-guard + cycle) in LootTableHelper.oalgo$w4EnterTable, got " + falseReturnInsn.size());
        }
        AbstractInsnNode cycleIcon0 = falseReturnInsn.get(1);
        AbstractInsnNode beforeCycle = cycleIcon0.getPrevious();
        while (beforeCycle != null && beforeCycle.getOpcode() < 0) beforeCycle = beforeCycle.getPrevious();
        if (beforeCycle == null || beforeCycle.getOpcode() != Opcodes.IRETURN) {
            throw new IllegalStateException("Unexpected instruction before cycle ICONST_0 in LootTableHelper.oalgo$w4EnterTable: " + beforeCycle);
        }
        InsnList bump = new InsnList();
        LabelNode lDone = new LabelNode();
        bump.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$cycleHits", "Ljava/lang/ThreadLocal;"));
        bump.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        bump.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
        bump.add(new InsnNode(Opcodes.DUP));
        bump.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        bump.add(new InsnNode(Opcodes.ICONST_0));
        bump.add(new InsnNode(Opcodes.DUP2));
        bump.add(new InsnNode(Opcodes.IALOAD));
        bump.add(new InsnNode(Opcodes.ICONST_1));
        bump.add(new InsnNode(Opcodes.IADD));
        bump.add(new InsnNode(Opcodes.IASTORE));
        LabelNode lAfter = new LabelNode();
        bump.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
        bump.add(lDone);
        bump.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap"
        }, 1, new Object[]{"[I"}));
        bump.add(new InsnNode(Opcodes.POP));
        bump.add(lAfter);
        bump.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap"
        }, 0, new Object[]{}));
        enterTable.instructions.insertBefore(cycleIcon0, bump);

        // Replace toDrops(LootTable) with cache-aware wrapper (keeps original cycle-guard semantics)
        MethodNode toDrops = findMethod(lth, "toDrops", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Ljava/util/List;");
        clearMethodBody(toDrops);
        InsnList td = toDrops.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lNoCache = new LabelNode();
        LabelNode lNotCycle = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lSkipPut = new LabelNode();

        // local 0 = table, local 1 = cache, local 2 = hits, local 3 = beforeHits, local 4 = result, local 5 = ex
        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        td.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        td.add(new InsnNode(Opcodes.DUP));
        td.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        td.add(new InsnNode(Opcodes.ARETURN));

        td.add(lNotNull);
        td.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/level/storage/loot/LootTable"}, 0, new Object[]{}));
        td.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$dropCache", "Ljava/lang/ThreadLocal;"));
        td.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        td.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/IdentityHashMap"));
        td.add(new VarInsnNode(Opcodes.ASTORE, 1));
        td.add(new VarInsnNode(Opcodes.ALOAD, 1));
        td.add(new JumpInsnNode(Opcodes.IFNULL, lNoCache));
        td.add(new VarInsnNode(Opcodes.ALOAD, 1));
        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        td.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        td.add(new VarInsnNode(Opcodes.ASTORE, 4));
        td.add(new VarInsnNode(Opcodes.ALOAD, 4));
        td.add(new JumpInsnNode(Opcodes.IFNULL, lNoCache));
        // Return fresh ArrayList copy so callers mutating returned list never corrupt cache
        td.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        td.add(new InsnNode(Opcodes.DUP));
        td.add(new VarInsnNode(Opcodes.ALOAD, 4));
        td.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        td.add(new InsnNode(Opcodes.ARETURN));

        td.add(lNoCache);
        td.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap"
        }, 0, new Object[]{}));
        td.add(new FieldInsnNode(Opcodes.GETSTATIC, lth.name, "oalgo$cycleHits", "Ljava/lang/ThreadLocal;"));
        td.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        td.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
        td.add(new VarInsnNode(Opcodes.ASTORE, 2));
        td.add(new VarInsnNode(Opcodes.ALOAD, 2));
        LabelNode lZeroHits = new LabelNode();
        LabelNode lHaveBefore = new LabelNode();
        td.add(new JumpInsnNode(Opcodes.IFNULL, lZeroHits));
        td.add(new VarInsnNode(Opcodes.ALOAD, 2));
        td.add(new InsnNode(Opcodes.ICONST_0));
        td.add(new InsnNode(Opcodes.IALOAD));
        td.add(new JumpInsnNode(Opcodes.GOTO, lHaveBefore));
        td.add(lZeroHits);
        td.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap", "[I"
        }, 0, new Object[]{}));
        td.add(new InsnNode(Opcodes.ICONST_0));
        td.add(lHaveBefore);
        td.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap", "[I"
        }, 1, new Object[]{Opcodes.INTEGER}));
        td.add(new VarInsnNode(Opcodes.ISTORE, 3));

        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z", false));
        td.add(new JumpInsnNode(Opcodes.IFNE, lNotCycle));
        td.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        td.add(new InsnNode(Opcodes.DUP));
        td.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        td.add(new InsnNode(Opcodes.ARETURN));

        td.add(lNotCycle);
        td.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap", "[I", Opcodes.INTEGER
        }, 0, new Object[]{}));
        td.add(lTryStart);
        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "oalgo$w4ToDropsImpl", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Ljava/util/List;", false));
        td.add(new VarInsnNode(Opcodes.ASTORE, 4));
        td.add(lTryEnd);
        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", false));

        // Cache only if active cache exists and no cycle occurred during traversal
        td.add(new VarInsnNode(Opcodes.ALOAD, 1));
        td.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
        td.add(new VarInsnNode(Opcodes.ALOAD, 2));
        td.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPut));
        td.add(new VarInsnNode(Opcodes.ALOAD, 2));
        td.add(new InsnNode(Opcodes.ICONST_0));
        td.add(new InsnNode(Opcodes.IALOAD));
        td.add(new VarInsnNode(Opcodes.ILOAD, 3));
        td.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSkipPut));
        td.add(new VarInsnNode(Opcodes.ALOAD, 1));
        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new VarInsnNode(Opcodes.ALOAD, 4));
        td.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        td.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        td.add(new InsnNode(Opcodes.POP));

        td.add(lSkipPut);
        td.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap", "[I", Opcodes.INTEGER, "java/util/List"
        }, 0, new Object[]{}));
        td.add(new VarInsnNode(Opcodes.ALOAD, 4));
        td.add(new InsnNode(Opcodes.ARETURN));

        td.add(lCatch);
        td.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap", "[I", Opcodes.INTEGER
        }, 1, new Object[]{"java/lang/Throwable"}));
        td.add(new VarInsnNode(Opcodes.ASTORE, 5));
        td.add(new VarInsnNode(Opcodes.ALOAD, 0));
        td.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", false));
        td.add(new VarInsnNode(Opcodes.ALOAD, 5));
        td.add(new InsnNode(Opcodes.ATHROW));
        toDrops.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        // Rewrite lambda$toDrops$0 to single indexed loop with int[] cached weights (no 3x Stream, 1x Field.getInt per entry!)
        MethodNode lam0 = findMethod(
            lth,
            "lambda$toDrops$0",
            "(Ljava/util/List;Ljeresources/util/LootTableFetcher;Lnet/minecraft/world/level/storage/loot/LootPool;)V"
        );
        clearMethodBody(lam0);
        InsnList l0 = lam0.instructions;
        // locals: 0=out, 1=fetcher, 2=pool, 3=entries, 4=n, 5=weights[], 6=totalWeight, 7=i, 8=entry, 9=conds, 10=totalF
        LabelNode lLoop1Start = new LabelNode();
        LabelNode lLoop1Next = new LabelNode();
        LabelNode lLoop1End = new LabelNode();
        LabelNode lLoop2Start = new LabelNode();
        LabelNode lCheckDyn = new LabelNode();
        LabelNode lLoop2Next = new LabelNode();
        LabelNode lLoop2End = new LabelNode();

        l0.add(new VarInsnNode(Opcodes.ALOAD, 2));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "getLootEntries", "(Lnet/minecraft/world/level/storage/loot/LootPool;)Ljava/util/List;", false));
        l0.add(new VarInsnNode(Opcodes.ASTORE, 3));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 3));
        l0.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        l0.add(new VarInsnNode(Opcodes.ISTORE, 4));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 4));
        l0.add(new JumpInsnNode(Opcodes.IFNE, lLoop1Start));
        l0.add(new InsnNode(Opcodes.RETURN));

        l0.add(lLoop1Start);
        l0.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER
        }, 0, new Object[]{}));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 4));
        l0.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        l0.add(new VarInsnNode(Opcodes.ASTORE, 5));
        l0.add(new InsnNode(Opcodes.ICONST_0));
        l0.add(new VarInsnNode(Opcodes.ISTORE, 6));
        l0.add(new InsnNode(Opcodes.ICONST_0));
        l0.add(new VarInsnNode(Opcodes.ISTORE, 7));

        LabelNode lL1Head = new LabelNode();
        l0.add(lL1Head);
        l0.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 7));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 4));
        l0.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop1End));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 3));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 7));
        l0.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        l0.add(new VarInsnNode(Opcodes.ASTORE, 8));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 8));
        l0.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/storage/loot/entries/UniformContainerBase"));
        l0.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1Next));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 8));
        l0.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/storage/loot/entries/UniformContainerBase"));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "getEntryWeight", "(Lnet/minecraft/world/level/storage/loot/entries/UniformContainerBase;)I", false));
        l0.add(new InsnNode(Opcodes.DUP));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 5));
        l0.add(new InsnNode(Opcodes.SWAP));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 7));
        l0.add(new InsnNode(Opcodes.SWAP));
        l0.add(new InsnNode(Opcodes.IASTORE));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 6));
        l0.add(new InsnNode(Opcodes.IADD));
        l0.add(new VarInsnNode(Opcodes.ISTORE, 6));
        l0.add(lLoop1Next);
        l0.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        l0.add(new IincInsnNode(7, 1));
        l0.add(new JumpInsnNode(Opcodes.GOTO, lL1Head));

        l0.add(lLoop1End);
        l0.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 2));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "getLootConditions", "(Lnet/minecraft/world/level/storage/loot/LootPool;)Ljava/util/List;", false));
        l0.add(new VarInsnNode(Opcodes.ASTORE, 9));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 6));
        l0.add(new InsnNode(Opcodes.I2F));
        l0.add(new VarInsnNode(Opcodes.FSTORE, 10));
        l0.add(new InsnNode(Opcodes.ICONST_0));
        l0.add(new VarInsnNode(Opcodes.ISTORE, 7));

        l0.add(lLoop2Start);
        l0.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP,
            "java/util/List", Opcodes.FLOAT
        }, 0, new Object[]{}));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 7));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 4));
        l0.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop2End));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 3));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 7));
        l0.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        l0.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // if (entry instanceof LootItem li)
        l0.add(new VarInsnNode(Opcodes.ALOAD, 8));
        l0.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/storage/loot/entries/LootItem"));
        l0.add(new JumpInsnNode(Opcodes.IFEQ, lCheckDyn));
        l0.add(new TypeInsnNode(Opcodes.NEW, "jeresources/api/drop/LootDrop"));
        l0.add(new InsnNode(Opcodes.DUP));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 8));
        l0.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/storage/loot/entries/LootItem"));
        l0.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/level/storage/loot/entries/LootItem", "item", "Lnet/minecraft/core/Holder;"));
        l0.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        l0.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 5));
        l0.add(new VarInsnNode(Opcodes.ILOAD, 7));
        l0.add(new InsnNode(Opcodes.IALOAD));
        l0.add(new VarInsnNode(Opcodes.FLOAD, 10));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "oalgo$safeRatio", "(IF)F", false));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        l0.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "jeresources/api/drop/LootDrop", "<init>",
            "(Lnet/minecraft/world/item/Item;FLjava/util/Collection;Ljava/util/Collection;)V", false));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 9));
        l0.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/api/drop/LootDrop", "addLootConditions",
            "(Ljava/util/Collection;)Ljeresources/api/drop/LootDrop;", false));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 0));
        l0.add(new InsnNode(Opcodes.SWAP));
        l0.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        l0.add(new InsnNode(Opcodes.POP));
        l0.add(new JumpInsnNode(Opcodes.GOTO, lLoop2Next));

        // else if (entry instanceof DynamicLoot dl)
        l0.add(lCheckDyn);
        l0.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Object",
            "java/util/List", Opcodes.FLOAT
        }, 0, new Object[]{}));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 8));
        l0.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/storage/loot/entries/DynamicLoot"));
        l0.add(new JumpInsnNode(Opcodes.IFEQ, lLoop2Next));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 0));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 1));
        l0.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "LOOT_TABLE", "Lnet/minecraft/resources/ResourceKey;"));
        l0.add(new VarInsnNode(Opcodes.ALOAD, 8));
        l0.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/storage/loot/entries/DynamicLoot"));
        l0.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/level/storage/loot/entries/DynamicLoot", "name", "Lnet/minecraft/resources/Identifier;"));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create",
            "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
        l0.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/util/LootTableFetcher", "getLootTable",
            "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/world/level/storage/loot/LootTable;", false));
        l0.add(new MethodInsnNode(Opcodes.INVOKESTATIC, lth.name, "toDrops",
            "(Lnet/minecraft/world/level/storage/loot/LootTable;)Ljava/util/List;", false));
        l0.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
        l0.add(new InsnNode(Opcodes.POP));

        l0.add(lLoop2Next);
        l0.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP,
            "java/util/List", Opcodes.FLOAT
        }, 0, new Object[]{}));
        l0.add(new IincInsnNode(7, 1));
        l0.add(new JumpInsnNode(Opcodes.GOTO, lLoop2Start));

        l0.add(lLoop2End);
        l0.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "java/util/List", "jeresources/util/LootTableFetcher", "net/minecraft/world/level/storage/loot/LootPool",
            "java/util/List", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP,
            "java/util/List", Opcodes.FLOAT
        }, 0, new Object[]{}));
        l0.add(new InsnNode(Opcodes.RETURN));

        writeAndVerify(lth, outDir.resolve("jeresources/util/LootTableHelper.class"));

        // Wrap Compatibility.init() to scope oalgo$dropCache
        ClassNode compat = readClass(inDir.resolve("jeresources/compatibility/Compatibility.class"));
        MethodNode origInit = findMethod(compat, "init", "()V");
        origInit.name = "oalgo$initImpl";
        origInit.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrapInit = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "init", "()V", null, null);
        LabelNode cStart = new LabelNode();
        LabelNode cEnd = new LabelNode();
        LabelNode cHandler = new LabelNode();
        wrapInit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "jeresources/util/LootTableHelper", "oalgo$beginDropCache", "()V", false));
        wrapInit.instructions.add(cStart);
        wrapInit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, compat.name, "oalgo$initImpl", "()V", false));
        wrapInit.instructions.add(cEnd);
        wrapInit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "jeresources/util/LootTableHelper", "oalgo$endDropCache", "()V", false));
        wrapInit.instructions.add(new InsnNode(Opcodes.RETURN));
        wrapInit.instructions.add(cHandler);
        wrapInit.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        wrapInit.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        wrapInit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "jeresources/util/LootTableHelper", "oalgo$endDropCache", "()V", false));
        wrapInit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapInit.instructions.add(new InsnNode(Opcodes.ATHROW));
        wrapInit.tryCatchBlocks.add(new TryCatchBlockNode(cStart, cEnd, cHandler, null));
        compat.methods.add(wrapInit);
        writeAndVerify(compat, outDir.resolve("jeresources/compatibility/Compatibility.class"));
    }

    static void patchJeiItemStackHelper(Path inDir, Path outDir) throws Exception {
        ClassNode ish = readClass(inDir.resolve("mezz/jei/neoforge/platform/ItemStackHelper.class"));
        ish.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$furnaceState", "Lnet/minecraft/world/level/block/state/BlockState;", null, null));
        ish.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$smokerState", "Lnet/minecraft/world/level/block/state/BlockState;", null, null));
        ish.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$blastState", "Lnet/minecraft/world/level/block/state/BlockState;", null, null));
        ish.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$fuelRandom", "Ljava/lang/ThreadLocal;", null, null));

        MethodNode clinit = null;
        for (MethodNode m : ish.methods) {
            if (m.name.equals("<clinit>") && m.desc.equals("()V")) {
                clinit = m;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            ish.methods.add(clinit);
        }
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        tlInit.add(new InsnNode(Opcodes.DUP));
        tlInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, ish.name, "oalgo$fuelRandom", "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insert(tlInit);

        MethodNode getRnd = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getFuelRandom", "()Lnet/minecraft/util/RandomSource;", null, null);
        LabelNode lRet = new LabelNode();
        getRnd.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ish.name, "oalgo$fuelRandom", "Ljava/lang/ThreadLocal;"));
        getRnd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        getRnd.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/util/RandomSource"));
        getRnd.instructions.add(new InsnNode(Opcodes.DUP));
        getRnd.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        getRnd.instructions.add(new InsnNode(Opcodes.POP));
        getRnd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/RandomSource", "create", "()Lnet/minecraft/util/RandomSource;", true));
        getRnd.instructions.add(new InsnNode(Opcodes.DUP));
        getRnd.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ish.name, "oalgo$fuelRandom", "Ljava/lang/ThreadLocal;"));
        getRnd.instructions.add(new InsnNode(Opcodes.SWAP));
        getRnd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        getRnd.instructions.add(lRet);
        getRnd.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"net/minecraft/util/RandomSource"}));
        getRnd.instructions.add(new InsnNode(Opcodes.ARETURN));
        ish.methods.add(getRnd);

        MethodNode cfc = findMethod(
            ish,
            "createFuelContext",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/crafting/RecipeType;)Lnet/minecraft/world/level/storage/loot/LootContext;"
        );
        int rndHits = 0;
        for (AbstractInsnNode n = cfc.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/RandomSource")
                && mi.name.equals("create") && mi.desc.equals("()Lnet/minecraft/util/RandomSource;")) {
                cfc.instructions.set(n, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, ish.name, "oalgo$getFuelRandom", "()Lnet/minecraft/util/RandomSource;", false
                ));
                rndHits++;
            }
            n = nxt;
        }
        if (rndHits != 1) {
            throw new IllegalStateException("Expected 1 RandomSource.create() in ItemStackHelper.createFuelContext, got " + rndHits);
        }

        MethodNode gfb = findMethod(
            ish,
            "getFurnaceBlockState",
            "(Lnet/minecraft/world/item/crafting/RecipeType;)Lnet/minecraft/world/level/block/state/BlockState;"
        );
        clearMethodBody(gfb);
        emitCachedBlockStateLookup(gfb.instructions, ish.name);
        writeAndVerify(ish, outDir.resolve("mezz/jei/neoforge/platform/ItemStackHelper.class"));
    }

    static void emitCachedBlockStateLookup(InsnList il, String owner) {
        LabelNode lSmoke = new LabelNode();
        LabelNode lFurn = new LabelNode();
        LabelNode lBlastHit = new LabelNode();
        LabelNode lSmokeHit = new LabelNode();
        LabelNode lFurnHit = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/crafting/RecipeType", "BLASTING", "Lnet/minecraft/world/item/crafting/RecipeType;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lSmoke));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$blastState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lBlastHit));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "BLAST_FURNACE", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$blastState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(lBlastHit);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/item/crafting/RecipeType"}, 1, new Object[]{"net/minecraft/world/level/block/state/BlockState"}));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lSmoke);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/item/crafting/RecipeType"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/crafting/RecipeType", "SMOKING", "Lnet/minecraft/world/item/crafting/RecipeType;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFurn));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$smokerState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSmokeHit));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "SMOKER", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$smokerState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(lSmokeHit);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/item/crafting/RecipeType"}, 1, new Object[]{"net/minecraft/world/level/block/state/BlockState"}));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFurn);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/item/crafting/RecipeType"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$furnaceState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFurnHit));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "FURNACE", "Lnet/minecraft/world/level/block/Block;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$furnaceState", "Lnet/minecraft/world/level/block/state/BlockState;"));
        il.add(lFurnHit);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/item/crafting/RecipeType"}, 1, new Object[]{"net/minecraft/world/level/block/state/BlockState"}));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static byte[] generateBurnTimeCmp() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "mezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp", null, "java/lang/Object",
            new String[]{"java/util/Comparator"});
        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "INSTANCE",
            "Lmezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp;", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(1, 1);
        init.visitEnd();

        MethodVisitor cmp = cw.visitMethod(Opcodes.ACC_PUBLIC, "compare", "(Ljava/lang/Object;Ljava/lang/Object;)I", null, null);
        cmp.visitCode();
        cmp.visitVarInsn(Opcodes.ALOAD, 1);
        cmp.visitTypeInsn(Opcodes.CHECKCAST, "mezz/jei/api/recipe/vanilla/IJeiFuelingRecipe");
        cmp.visitMethodInsn(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/vanilla/IJeiFuelingRecipe", "getBurnTime", "()I", true);
        cmp.visitVarInsn(Opcodes.ALOAD, 2);
        cmp.visitTypeInsn(Opcodes.CHECKCAST, "mezz/jei/api/recipe/vanilla/IJeiFuelingRecipe");
        cmp.visitMethodInsn(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/vanilla/IJeiFuelingRecipe", "getBurnTime", "()I", true);
        cmp.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Integer", "compare", "(II)I", false);
        cmp.visitInsn(Opcodes.IRETURN);
        cmp.visitMaxs(2, 3);
        cmp.visitEnd();

        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitTypeInsn(Opcodes.NEW, "mezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp");
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, "mezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp", "<init>", "()V", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, "mezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp", "INSTANCE",
            "Lmezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp;");
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(2, 0);
        clinit.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static void patchJeiFuelRecipes(Path inDir, Path outDir) throws Exception {
        verifyGenerated(
            generateBurnTimeCmp(),
            outDir.resolve("mezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp.class")
        );

        ClassNode frm = readClass(inDir.resolve("mezz/jei/library/plugins/vanilla/cooking/fuel/FuelRecipeMaker.class"));

        // Add oalgo$collectFuelCandidates(IIngredientManager) -> List<ItemStack>
        MethodNode collect = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$collectFuelCandidates", "(Lmezz/jei/api/runtime/IIngredientManager;)Ljava/util/List;", null, null);
        InsnList ci = collect.instructions;
        LabelNode cHead = new LabelNode();
        LabelNode cEnd = new LabelNode();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/runtime/IIngredientManager", "getAllItemStacks", "()Ljava/util/Collection;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ci.add(cHead);
        ci.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "COOKING_FUEL", "Lnet/minecraft/core/component/DataComponentType;"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cHead));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ci.add(new InsnNode(Opcodes.POP));
        ci.add(new JumpInsnNode(Opcodes.GOTO, cHead));
        ci.add(cEnd);
        ci.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new InsnNode(Opcodes.ARETURN));
        frm.methods.add(collect);

        // Add oalgo$getFuelRecipesFromList(List, RecipeType) -> List<IJeiFuelingRecipe>
        MethodNode fromList = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getFuelRecipesFromList", "(Ljava/util/List;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;", null, null);
        InsnList fi = fromList.instructions;
        LabelNode fHead = new LabelNode();
        LabelNode fNext = new LabelNode();
        LabelNode fEnd = new LabelNode();
        // locals: 0=candidates, 1=recipeType, 2=helper, 3=out, 4=n, 5=i, 6=stack, 7=props
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/common/platform/Services", "PLATFORM", "Lmezz/jei/common/platform/IPlatformHelper;"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformHelper", "getItemStackHelper",
            "()Lmezz/jei/common/platform/IPlatformItemStackHelper;", true));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        fi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        fi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        fi.add(new InsnNode(Opcodes.DUP));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fi.add(new InsnNode(Opcodes.ICONST_0));
        fi.add(new VarInsnNode(Opcodes.ISTORE, 5));

        fi.add(fHead);
        fi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "java/util/List", "net/minecraft/world/item/crafting/RecipeType",
            "mezz/jei/common/platform/IPlatformItemStackHelper", "java/util/ArrayList",
            Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, fEnd));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/platform/IPlatformItemStackHelper", "getFuelProperties",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/crafting/RecipeType;)Lmezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties;", true));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties", "burnTime", "()I", false));
        fi.add(new JumpInsnNode(Opcodes.IFLE, fNext));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new TypeInsnNode(Opcodes.NEW, "mezz/jei/library/plugins/vanilla/cooking/fuel/FuelingRecipe"));
        fi.add(new InsnNode(Opcodes.DUP));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties", "burnTime", "()I", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties", "speedMultiplier", "()F", false));
        fi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "mezz/jei/library/plugins/vanilla/cooking/fuel/FuelingRecipe", "<init>", "(Ljava/util/Collection;IF)V", false));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        fi.add(new InsnNode(Opcodes.POP));
        fi.add(fNext);
        fi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "java/util/List", "net/minecraft/world/item/crafting/RecipeType",
            "mezz/jei/common/platform/IPlatformItemStackHelper", "java/util/ArrayList",
            Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        fi.add(new IincInsnNode(5, 1));
        fi.add(new JumpInsnNode(Opcodes.GOTO, fHead));
        fi.add(fEnd);
        fi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "java/util/List", "net/minecraft/world/item/crafting/RecipeType",
            "mezz/jei/common/platform/IPlatformItemStackHelper", "java/util/ArrayList",
            Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp", "INSTANCE",
            "Lmezz/jei/library/plugins/vanilla/cooking/fuel/OalgoBurnTimeCmp;"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new InsnNode(Opcodes.ARETURN));
        frm.methods.add(fromList);
        writeAndVerify(frm, outDir.resolve("mezz/jei/library/plugins/vanilla/cooking/fuel/FuelRecipeMaker.class"));

        // Patch VanillaPlugin.registerRecipes to call collectFuelCandidates once (replaces 3x 80k scans!)
        ClassNode vp = readClass(inDir.resolve("mezz/jei/library/plugins/vanilla/VanillaPlugin.class"));
        MethodNode reg = findMethod(vp, "registerRecipes", "(Lmezz/jei/api/registration/IRecipeRegistration;)V");
        int candSlot = reg.maxLocals;
        int fuelCalls = 0;
        for (AbstractInsnNode n = reg.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("mezz/jei/library/plugins/vanilla/cooking/fuel/FuelRecipeMaker")
                && mi.name.equals("getFuelRecipes")
                && mi.desc.equals("(Lmezz/jei/api/runtime/IIngredientManager;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;")) {
                AbstractInsnNode prev2 = n.getPrevious();
                while (prev2 != null && prev2.getOpcode() < 0) prev2 = prev2.getPrevious(); // GETSTATIC RecipeType.*
                AbstractInsnNode prev1 = prev2 != null ? prev2.getPrevious() : null;
                while (prev1 != null && prev1.getOpcode() < 0) prev1 = prev1.getPrevious(); // ALOAD 3 (ingredientManager)
                if (!(prev1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3)) {
                    throw new IllegalStateException("Unexpected stack before FuelRecipeMaker.getFuelRecipes in VanillaPlugin.registerRecipes");
                }
                if (fuelCalls == 0) {
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    pre.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "mezz/jei/library/plugins/vanilla/cooking/fuel/FuelRecipeMaker",
                        "oalgo$collectFuelCandidates",
                        "(Lmezz/jei/api/runtime/IIngredientManager;)Ljava/util/List;",
                        false
                    ));
                    pre.add(new VarInsnNode(Opcodes.ASTORE, candSlot));
                    reg.instructions.insertBefore(prev1, pre);
                }
                reg.instructions.set(prev1, new VarInsnNode(Opcodes.ALOAD, candSlot));
                mi.name = "oalgo$getFuelRecipesFromList";
                mi.desc = "(Ljava/util/List;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;";
                fuelCalls++;
            }
            n = nxt;
        }
        if (fuelCalls != 3) {
            throw new IllegalStateException("Expected 3 FuelRecipeMaker.getFuelRecipes calls in VanillaPlugin.registerRecipes, got " + fuelCalls);
        }
        writeAndVerify(vp, outDir.resolve("mezz/jei/library/plugins/vanilla/VanillaPlugin.class"));
    }

    static void patchJeiIngredientFilter(Path inDir, Path outDir) throws Exception {
        ClassNode inf = readClass(inDir.resolve("mezz/jei/gui/ingredients/IngredientFilter.class"));
        MethodNode mn = findMethod(inf, "onIngredientsVisibilityChanged", "(Ljava/util/Collection;Z)V");
        clearMethodBody(mn);
        InsnList il = mn.instructions;
        // locals: 0=this, 1=ingredients, 2=visible, 3=changed, 4=it, 5=typed, 6=type, 7=helper, 8=elem, 9=lastType, 10=lastHelper
        LabelNode lHead = new LabelNode();
        LabelNode lReuse = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lHead);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "mezz/jei/gui/ingredients/IngredientFilter", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/Iterator", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "mezz/jei/api/ingredients/IIngredientType", "mezz/jei/api/ingredients/IIngredientHelper"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/api/ingredients/ITypedIngredient"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/ingredients/ITypedIngredient", "getType",
            "()Lmezz/jei/api/ingredients/IIngredientType;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lReuse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, inf.name, "ingredientManager", "Lmezz/jei/api/runtime/IIngredientManager;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/runtime/IIngredientManager", "getIngredientHelper",
            "(Lmezz/jei/api/ingredients/IIngredientType;)Lmezz/jei/api/ingredients/IIngredientHelper;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(lReuse);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "mezz/jei/gui/ingredients/IngredientFilter", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/Iterator", "mezz/jei/api/ingredients/ITypedIngredient",
            "mezz/jei/api/ingredients/IIngredientType", Opcodes.TOP, Opcodes.TOP,
            "mezz/jei/api/ingredients/IIngredientType", "mezz/jei/api/ingredients/IIngredientHelper"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, inf.name, "elementSearch", "Lmezz/jei/gui/search/IElementSearch;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/gui/search/IElementSearch", "findElement",
            "(Lmezz/jei/api/ingredients/ITypedIngredient;Lmezz/jei/api/ingredients/IIngredientHelper;)Lmezz/jei/gui/ingredients/IListElement;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inf.name, "updateHiddenState", "(Lmezz/jei/gui/ingredients/IListElement;)Z", false));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lSkip);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "mezz/jei/gui/ingredients/IngredientFilter", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/Iterator", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "mezz/jei/api/ingredients/IIngredientType", "mezz/jei/api/ingredients/IIngredientHelper"
        }, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHead));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "mezz/jei/gui/ingredients/IngredientFilter", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/Iterator", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "mezz/jei/api/ingredients/IIngredientType", "mezz/jei/api/ingredients/IIngredientHelper"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        LabelNode lRet = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inf.name, "invalidateCache", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inf.name, "notifyListenersOfChange", "()V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            "mezz/jei/gui/ingredients/IngredientFilter", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/Iterator", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "mezz/jei/api/ingredients/IIngredientType", "mezz/jei/api/ingredients/IIngredientHelper"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        writeAndVerify(inf, outDir.resolve("mezz/jei/gui/ingredients/IngredientFilter.class"));
    }

    // -------------------------------------------------------------------------
    // 3. KubeJS-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static void patchKubeJs(Path inDir, Path outDir) throws Exception {
        // 3a. RegistryType$Scanner.scan: replace Thread.getStackTrace() with OalgoStackScanHelper.collectClasses (StackWalker)
        ClassNode sc = readClass(inDir.resolve("dev/latvian/mods/kubejs/registry/RegistryType$Scanner.class"));
        MethodNode scan = findMethod(sc, "scan", "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/resources/Identifier;)V");
        clearMethodBody(scan);
        InsnList si = scan.instructions;
        LabelNode sOk1 = new LabelNode();
        LabelNode sOk2 = new LabelNode();
        LabelNode sOk3 = new LabelNode();

        si.add(new FieldInsnNode(Opcodes.GETSTATIC, sc.name, "frozen", "Z"));
        si.add(new JumpInsnNode(Opcodes.IFEQ, sOk1));
        si.add(new InsnNode(Opcodes.RETURN));

        si.add(sOk1);
        si.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/resources/Identifier", "net/minecraft/resources/Identifier"
        }, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ROOT_REGISTRY_NAME", "Lnet/minecraft/resources/Identifier;"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "equals", "(Ljava/lang/Object;)Z", false));
        si.add(new JumpInsnNode(Opcodes.IFNE, sOk2));
        si.add(new InsnNode(Opcodes.RETURN));

        si.add(sOk2);
        si.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/resources/Identifier", "net/minecraft/resources/Identifier"
        }, 0, new Object[]{}));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, sc.name, "NAMESPACES_TO_SKIP", "Ljava/util/Set;"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace", "()Ljava/lang/String;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        si.add(new JumpInsnNode(Opcodes.IFEQ, sOk3));
        si.add(new InsnNode(Opcodes.RETURN));

        si.add(sOk3);
        si.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/resources/Identifier", "net/minecraft/resources/Identifier"
        }, 0, new Object[]{}));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, sc.name, "MODULES_TO_SKIP", "Ljava/util/Set;"));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, sc.name, "CLASSES_TO_SCAN", "Ljava/util/Set;"));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/latvian/mods/kubejs/registry/OalgoStackScanHelper",
            "collectClasses", "(Ljava/util/Set;Ljava/util/Set;)V", false));
        si.add(new InsnNode(Opcodes.RETURN));
        addMarker(sc);
        writeAndVerify(sc, outDir.resolve("dev/latvian/mods/kubejs/registry/RegistryType$Scanner.class"));

        // 3b. KubeJSJEIPlugin.onRuntimeAvailable: direct HashMap build + lazy getAllIngredients + fast ItemSet match
        ClassNode kj = readClass(inDir.resolve("dev/latvian/mods/kubejs/integration/jei/KubeJSJEIPlugin.class"));

        // Helper: oalgo$buildCategoryMap(IRecipeManager) -> HashMap
        MethodNode bcm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$buildCategoryMap", "(Lmezz/jei/api/recipe/IRecipeManager;)Ljava/util/HashMap;", null, null);
        InsnList bi = bcm.instructions;
        LabelNode bHead = new LabelNode();
        LabelNode bEnd = new LabelNode();
        bi.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        bi.add(new InsnNode(Opcodes.DUP));
        bi.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        bi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/IRecipeManager", "createRecipeCategoryLookup",
            "()Lmezz/jei/api/recipe/IRecipeCategoriesLookup;", true));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/IRecipeCategoriesLookup", "get",
            "()Ljava/util/stream/Stream;", true));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator",
            "()Ljava/util/Iterator;", true));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        bi.add(bHead);
        bi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "mezz/jei/api/recipe/IRecipeManager", "java/util/HashMap", "java/util/Iterator"
        }, 0, new Object[]{}));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        bi.add(new JumpInsnNode(Opcodes.IFEQ, bEnd));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        bi.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/api/recipe/category/IRecipeCategory"));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/category/IRecipeCategory", "getRecipeType",
            "()Lmezz/jei/api/recipe/types/IRecipeType;", true));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/types/IRecipeType", "getUid",
            "()Lnet/minecraft/resources/Identifier;", true));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        bi.add(new InsnNode(Opcodes.POP));
        bi.add(new JumpInsnNode(Opcodes.GOTO, bHead));
        bi.add(bEnd);
        bi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "mezz/jei/api/recipe/IRecipeManager", "java/util/HashMap", "java/util/Iterator"
        }, 0, new Object[]{}));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new InsnNode(Opcodes.ARETURN));
        kj.methods.add(bcm);

        // Helper: oalgo$matchRemovedItems(IIngredientManager, List) -> ArrayList<ItemStack>
        // Splits simple vanilla single-item Ingredients into IdentityHashMap<Item, Boolean> (O(1))
        // and runs CompoundIngredient.of(...) only on remaining complex/custom ingredients.
        MethodNode mri = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$matchRemovedItems", "(Lmezz/jei/api/runtime/IIngredientManager;Ljava/util/List;)Ljava/util/ArrayList;", null, null);
        InsnList mi = mri.instructions;
        // locals: 0=mgr, 1=ings, 2=simpleItems(IdentityHashMap), 3=complex(ArrayList), 4=it, 5=ing, 6=compound, 7=out, 8=st, 9=hit
        mi.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        LabelNode lSplitHead = new LabelNode();
        LabelNode lSplitComplexPop = new LabelNode();
        LabelNode lSplitComplex = new LabelNode();
        LabelNode lSplitInner = new LabelNode();
        LabelNode lSplitEnd = new LabelNode();
        mi.add(lSplitHead);
        mi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mi.add(new JumpInsnNode(Opcodes.IFEQ, lSplitEnd));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/Ingredient"));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "isCustom", "()Z", false));
        mi.add(new JumpInsnNode(Opcodes.IFNE, lSplitComplex));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "getValues", "()Lnet/minecraft/core/HolderSet;", false));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new JumpInsnNode(Opcodes.IFNULL, lSplitComplexPop));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "iterator", "()Ljava/util/Iterator;", true));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mi.add(lSplitInner);
        mi.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            "net/minecraft/world/item/crafting/Ingredient", "java/util/Iterator"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mi.add(new JumpInsnNode(Opcodes.IFEQ, lSplitHead));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        mi.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mi.add(new InsnNode(Opcodes.POP));
        mi.add(new JumpInsnNode(Opcodes.GOTO, lSplitInner));
        mi.add(lSplitComplexPop);
        mi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            "net/minecraft/world/item/crafting/Ingredient"
        }, 1, new Object[]{"net/minecraft/core/HolderSet"}));
        mi.add(new InsnNode(Opcodes.POP));
        mi.add(lSplitComplex);
        mi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            "net/minecraft/world/item/crafting/Ingredient"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mi.add(new InsnNode(Opcodes.POP));
        mi.add(new JumpInsnNode(Opcodes.GOTO, lSplitHead));

        mi.add(lSplitEnd);
        mi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        // Build compound only if complex non-empty
        LabelNode lNoCmp = new LabelNode();
        LabelNode lScan = new LabelNode();
        mi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        mi.add(new JumpInsnNode(Opcodes.IFNE, lNoCmp));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mi.add(new InsnNode(Opcodes.ICONST_0));
        mi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/item/crafting/Ingredient"));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        mi.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Lnet/minecraft/world/item/crafting/Ingredient;"));
        mi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/crafting/CompoundIngredient", "of",
            "([Lnet/minecraft/world/item/crafting/Ingredient;)Lnet/minecraft/world/item/crafting/Ingredient;", false));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mi.add(new JumpInsnNode(Opcodes.GOTO, lScan));
        mi.add(lNoCmp);
        mi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));
        mi.add(new InsnNode(Opcodes.ACONST_NULL));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 6));

        mi.add(lScan);
        mi.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            Opcodes.TOP, "net/minecraft/world/item/crafting/Ingredient"
        }, 0, new Object[]{}));
        mi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mi.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/constants/VanillaTypes", "ITEM_STACK",
            "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;"));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/runtime/IIngredientManager", "getAllIngredients",
            "(Lmezz/jei/api/ingredients/IIngredientType;)Ljava/util/Collection;", true));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        LabelNode lStHead = new LabelNode();
        LabelNode lAddHit = new LabelNode();
        LabelNode lStEnd = new LabelNode();
        mi.add(lStHead);
        mi.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            Opcodes.TOP, "net/minecraft/world/item/crafting/Ingredient", "java/util/ArrayList"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mi.add(new JumpInsnNode(Opcodes.IFEQ, lStEnd));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "containsKey", "(Ljava/lang/Object;)Z", false));
        mi.add(new JumpInsnNode(Opcodes.IFNE, lAddHit));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mi.add(new JumpInsnNode(Opcodes.IFNULL, lStHead));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "test", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        mi.add(new JumpInsnNode(Opcodes.IFEQ, lStHead));
        mi.add(lAddHit);
        mi.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            Opcodes.TOP, "net/minecraft/world/item/crafting/Ingredient", "java/util/ArrayList",
            "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mi.add(new InsnNode(Opcodes.POP));
        mi.add(new JumpInsnNode(Opcodes.GOTO, lStHead));
        mi.add(lStEnd);
        mi.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            "mezz/jei/api/runtime/IIngredientManager", "java/util/List",
            "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/Iterator",
            Opcodes.TOP, "net/minecraft/world/item/crafting/Ingredient", "java/util/ArrayList"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mi.add(new InsnNode(Opcodes.ARETURN));
        kj.methods.add(mri);

        // Patch onRuntimeAvailable:
        // (1) Replace double HashMap(Collectors.toMap(...)) with oalgo$buildCategoryMap(recipeManager)
        // (2) Defer eager getAllIngredients(ITEM_STACK / FLUID_STACK) into non-empty remote removal blocks
        // (3) Replace CompoundIngredient.of(...) + loop with oalgo$matchRemovedItems(ingredientManager, list)
        MethodNode ora = findMethod(kj, "onRuntimeAvailable", "(Lmezz/jei/api/runtime/IJeiRuntime;)V");
        AbstractInsnNode hmStart = null, hmEnd = null;
        for (AbstractInsnNode n = ora.instructions.getFirst(); n != null; n = n.getNext()) {
            if (hmStart == null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                hmStart = n;
            }
            if (hmStart != null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                hmEnd = n;
                break;
            }
        }
        if (hmStart == null || hmEnd == null) {
            throw new IllegalStateException("Could not find HashMap category build in KubeJSJEIPlugin.onRuntimeAvailable");
        }
        AbstractInsnNode cur = hmStart;
        while (cur != hmEnd) {
            AbstractInsnNode nxt = cur.getNext();
            ora.instructions.remove(cur);
            cur = nxt;
        }
        InsnList callBcm = new InsnList();
        callBcm.add(new VarInsnNode(Opcodes.ALOAD, 2));
        callBcm.add(new MethodInsnNode(Opcodes.INVOKESTATIC, kj.name, "oalgo$buildCategoryMap",
            "(Lmezz/jei/api/recipe/IRecipeManager;)Ljava/util/HashMap;", false));
        ora.instructions.insertBefore(hmEnd, callBcm);

        // Remove eager getAllIngredients calls storing into local 5 and local 6; replace with ACONST_NULL
        int lazyReplaced = 0;
        for (AbstractInsnNode n = ora.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && (vi.var == 5 || vi.var == 6)) {
                AbstractInsnNode prev = vi.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev instanceof MethodInsnNode mi2 && mi2.name.equals("getAllIngredients")) {
                    AbstractInsnNode pField = mi2.getPrevious();
                    while (pField != null && pField.getOpcode() < 0) pField = pField.getPrevious();
                    AbstractInsnNode pMgr = pField != null ? pField.getPrevious() : null;
                    while (pMgr != null && pMgr.getOpcode() < 0) pMgr = pMgr.getPrevious();
                    if (pField instanceof FieldInsnNode && pMgr instanceof VarInsnNode pm && pm.var == 3) {
                        ora.instructions.remove(pMgr);
                        ora.instructions.remove(pField);
                        ora.instructions.set(mi2, new InsnNode(Opcodes.ACONST_NULL));
                        lazyReplaced++;
                    }
                }
            }
        }
        if (lazyReplaced != 2) {
            throw new IllegalStateException("Expected 2 eager getAllIngredients calls in KubeJSJEIPlugin.onRuntimeAvailable, got " + lazyReplaced);
        }

        // Replace item removal CompoundIngredient scan (from `local 7.toArray(...)` to `ASTORE 9`..`removeIngredientsAtRuntime`)
        AbstractInsnNode itemArrStart = null;
        AbstractInsnNode itemRemoveCall = null;
        for (AbstractInsnNode n = ora.instructions.getFirst(); n != null; n = n.getNext()) {
            if (itemArrStart == null && n instanceof MethodInsnNode mi2
                && mi2.owner.equals("net/neoforged/neoforge/common/crafting/CompoundIngredient")
                && mi2.name.equals("of")) {
                // walk backward to `ALOAD 7`
                AbstractInsnNode back = n.getPrevious();
                while (back != null && !(back instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 7)) {
                    back = back.getPrevious();
                }
                itemArrStart = back;
            }
            if (itemArrStart != null && n instanceof MethodInsnNode mi2 && mi2.name.equals("removeIngredientsAtRuntime")) {
                itemRemoveCall = n;
                break;
            }
        }
        if (itemArrStart == null || itemRemoveCall == null) {
            throw new IllegalStateException("Could not find item CompoundIngredient removal block in KubeJSJEIPlugin.onRuntimeAvailable");
        }
        cur = itemArrStart;
        while (cur != itemRemoveCall) {
            AbstractInsnNode nxt = cur.getNext();
            ora.instructions.remove(cur);
            cur = nxt;
        }
        InsnList fastItemRm = new InsnList();
        fastItemRm.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fastItemRm.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/constants/VanillaTypes", "ITEM_STACK",
            "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;"));
        fastItemRm.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fastItemRm.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fastItemRm.add(new MethodInsnNode(Opcodes.INVOKESTATIC, kj.name, "oalgo$matchRemovedItems",
            "(Lmezz/jei/api/runtime/IIngredientManager;Ljava/util/List;)Ljava/util/ArrayList;", false));
        ora.instructions.insertBefore(itemRemoveCall, fastItemRm);

        // Fix the StackMapTable frame right after itemRemoveCall: removing the original CompoundIngredient loop
        // dropped its FrameNodes, so the original F_CHOP(3) would chop locals 4..6 (HashMap, Collection, Collection)
        // instead of the removed loop locals 7..9! Replace it with an explicit F_FULL(7).
        boolean fixedPostItemFrame = false;
        for (AbstractInsnNode n = itemRemoveCall.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                ora.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                    kj.name,
                    "mezz/jei/api/runtime/IJeiRuntime",
                    "mezz/jei/api/recipe/IRecipeManager",
                    "mezz/jei/api/runtime/IIngredientManager",
                    "java/util/HashMap",
                    "java/util/Collection",
                    "java/util/Collection"
                }, 0, new Object[]{}));
                fixedPostItemFrame = true;
                break;
            }
            if (n.getOpcode() >= 0) {
                break;
            }
        }
        if (!fixedPostItemFrame) {
            throw new IllegalStateException("Could not find post-item-removal FrameNode in KubeJSJEIPlugin.onRuntimeAvailable");
        }

        // Lazily populate local 6 (FLUID_STACK) right before it is iterated in the fluid removal block
        boolean fluidPopulated = false;
        for (AbstractInsnNode n = ora.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 6) {
                AbstractInsnNode nxt = nextReal(vi);
                if (nxt instanceof MethodInsnNode mi2 && mi2.name.equals("iterator")) {
                    InsnList fill = new InsnList();
                    fill.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    fill.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/neoforge/NeoForgeTypes", "FLUID_STACK",
                        "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;"));
                    fill.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/runtime/IIngredientManager", "getAllIngredients",
                        "(Lmezz/jei/api/ingredients/IIngredientType;)Ljava/util/Collection;", true));
                    fill.add(new VarInsnNode(Opcodes.ASTORE, 6));
                    ora.instructions.insertBefore(vi, fill);
                    fluidPopulated = true;
                    break;
                }
            }
        }
        if (!fluidPopulated) {
            throw new IllegalStateException("Could not find fluid iterator ALOAD 6 in KubeJSJEIPlugin.onRuntimeAvailable");
        }
        writeAndVerify(kj, outDir.resolve("dev/latvian/mods/kubejs/integration/jei/KubeJSJEIPlugin.class"));

        // 3c. KubeJSReloadPerf26.forEachReplace: reuse ThreadLocal<IdentityHashMap> seen map across 725 replace passes
        ClassNode rp = readClass(inDir.resolve("dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class"));
        rp.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$seenPool", "Ljava/lang/ThreadLocal;", null, null));
        MethodNode rpClinit = null;
        for (MethodNode m : rp.methods) {
            if (m.name.equals("<clinit>") && m.desc.equals("()V")) {
                rpClinit = m;
                break;
            }
        }
        if (rpClinit == null) {
            rpClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            rpClinit.instructions.add(new InsnNode(Opcodes.RETURN));
            rp.methods.add(rpClinit);
        }
        InsnList rpInit = new InsnList();
        rpInit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        rpInit.add(new InsnNode(Opcodes.DUP));
        rpInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        rpInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, rp.name, "oalgo$seenPool", "Ljava/lang/ThreadLocal;"));
        rpClinit.instructions.insert(rpInit);

        MethodNode borrowSeen = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$borrowSeen", "()Ljava/util/IdentityHashMap;", null, null);
        InsnList bs = borrowSeen.instructions;
        LabelNode lAlloc = new LabelNode();
        bs.add(new FieldInsnNode(Opcodes.GETSTATIC, rp.name, "oalgo$seenPool", "Ljava/lang/ThreadLocal;"));
        bs.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        bs.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/IdentityHashMap"));
        bs.add(new InsnNode(Opcodes.DUP));
        bs.add(new JumpInsnNode(Opcodes.IFNULL, lAlloc));
        // Exclusive borrow (reentrancy-safe): clear pool slot while in use
        bs.add(new FieldInsnNode(Opcodes.GETSTATIC, rp.name, "oalgo$seenPool", "Ljava/lang/ThreadLocal;"));
        bs.add(new InsnNode(Opcodes.ACONST_NULL));
        bs.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        bs.add(new InsnNode(Opcodes.DUP));
        bs.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "clear", "()V", false));
        bs.add(new InsnNode(Opcodes.ARETURN));
        bs.add(lAlloc);
        bs.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/util/IdentityHashMap"}));
        bs.add(new InsnNode(Opcodes.POP));
        bs.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        bs.add(new InsnNode(Opcodes.DUP));
        bs.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        bs.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        bs.add(new InsnNode(Opcodes.ARETURN));
        rp.methods.add(borrowSeen);

        MethodNode returnSeen = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$returnSeen", "(Ljava/util/IdentityHashMap;)V", null, null);
        InsnList rs = returnSeen.instructions;
        LabelNode lRsDone = new LabelNode();
        rs.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.add(new JumpInsnNode(Opcodes.IFNULL, lRsDone));
        // Release KubeRecipe refs immediately so ThreadLocal never retains old reload events
        rs.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "clear", "()V", false));
        rs.add(new FieldInsnNode(Opcodes.GETSTATIC, rp.name, "oalgo$seenPool", "Ljava/lang/ThreadLocal;"));
        rs.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rs.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        rs.add(lRsDone);
        rs.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/IdentityHashMap"}, 0, new Object[]{}));
        rs.add(new InsnNode(Opcodes.RETURN));
        rp.methods.add(returnSeen);

        MethodNode fer = findMethod(
            rp,
            "forEachReplace",
            "(Ldev/latvian/mods/kubejs/recipe/RecipesKubeEvent;Ldev/latvian/mods/rhino/Context;Ldev/latvian/mods/kubejs/recipe/filter/RecipeFilter;Ldev/latvian/mods/kubejs/recipe/match/ReplacementMatchInfo;Ljava/util/function/Consumer;Z)V"
        );
        boolean seenReplaced = false;
        AbstractInsnNode seenStore = null;
        for (AbstractInsnNode n = fer.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/IdentityHashMap")) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                    && n2 instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 64
                    && n3 instanceof MethodInsnNode im && im.owner.equals("java/util/IdentityHashMap") && im.name.equals("<init>")
                    && n4 instanceof VarInsnNode st && st.getOpcode() == Opcodes.ASTORE && st.var == 15) {
                    fer.instructions.remove(ti);
                    fer.instructions.remove(n1);
                    fer.instructions.remove(n2);
                    fer.instructions.set(n3, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, rp.name, "oalgo$borrowSeen", "()Ljava/util/IdentityHashMap;", false
                    ));
                    seenStore = n4;
                    seenReplaced = true;
                    break;
                }
            }
        }
        if (!seenReplaced) {
            throw new IllegalStateException("Could not find new IdentityHashMap(64) in KubeJSReloadPerf26.forEachReplace");
        }
        AbstractInsnNode tryFirst = nextReal(seenStore);
        AbstractInsnNode indexedRet = null;
        for (AbstractInsnNode n = tryFirst; n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                indexedRet = n;
                break;
            }
            if (n instanceof MethodInsnNode mi2 && mi2.name.equals("forEachRecipe")) {
                break;
            }
        }
        if (tryFirst == null || indexedRet == null) {
            throw new IllegalStateException("Could not locate indexed return in KubeJSReloadPerf26.forEachReplace");
        }
        LabelNode lFerTryStart = new LabelNode();
        LabelNode lFerTryEnd = new LabelNode();
        LabelNode lFerCatch = new LabelNode();
        fer.instructions.insertBefore(tryFirst, lFerTryStart);
        InsnList retCleanup = new InsnList();
        retCleanup.add(lFerTryEnd);
        retCleanup.add(new VarInsnNode(Opcodes.ALOAD, 15));
        retCleanup.add(new MethodInsnNode(Opcodes.INVOKESTATIC, rp.name, "oalgo$returnSeen", "(Ljava/util/IdentityHashMap;)V", false));
        fer.instructions.insertBefore(indexedRet, retCleanup);
        InsnList catchCleanup = new InsnList();
        catchCleanup.add(lFerCatch);
        catchCleanup.add(new FrameNode(Opcodes.F_FULL, 16, new Object[]{
            "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent",
            "dev/latvian/mods/rhino/Context",
            "dev/latvian/mods/kubejs/recipe/filter/RecipeFilter",
            "dev/latvian/mods/kubejs/recipe/match/ReplacementMatchInfo",
            "java/util/function/Consumer",
            Opcodes.INTEGER,
            "dev/latvian/mods/kubejs/recipe/match/ReplacementMatch",
            "net/minecraft/world/item/crafting/Ingredient",
            "net/minecraft/core/HolderSet",
            Opcodes.INTEGER,
            "java/util/IdentityHashMap",
            "java/util/ArrayList",
            "java/util/ArrayList",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "java/util/IdentityHashMap"
        }, 1, new Object[]{"java/lang/Throwable"}));
        catchCleanup.add(new VarInsnNode(Opcodes.ALOAD, 15));
        catchCleanup.add(new MethodInsnNode(Opcodes.INVOKESTATIC, rp.name, "oalgo$returnSeen", "(Ljava/util/IdentityHashMap;)V", false));
        catchCleanup.add(new InsnNode(Opcodes.ATHROW));
        fer.instructions.insert(indexedRet, catchCleanup);
        fer.tryCatchBlocks.add(new TryCatchBlockNode(lFerTryStart, lFerTryEnd, lFerCatch, null));
        writeAndVerify(rp, outDir.resolve("dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class"));
    }

    // -------------------------------------------------------------------------
    // 4. Curios-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static byte[] generateSlotModCollector() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        String owner = "top/theillusivec4/curios/common/OalgoSlotModCollector";
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            owner, null, "java/lang/Object", new String[]{"java/util/function/BiConsumer"});
        cw.visitField(Opcodes.ACC_PUBLIC, "map", "Lcom/google/common/collect/HashMultimap;", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(1, 1);
        init.visitEnd();

        MethodVisitor accept = cw.visitMethod(Opcodes.ACC_PUBLIC, "accept", "(Ljava/lang/Object;Ljava/lang/Object;)V", null, null);
        accept.visitCode();
        Label lRet = new Label();
        Label lHaveMap = new Label();
        accept.visitVarInsn(Opcodes.ALOAD, 1);
        accept.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/core/Holder");
        accept.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true);
        accept.visitVarInsn(Opcodes.ASTORE, 3);
        accept.visitVarInsn(Opcodes.ALOAD, 3);
        accept.visitTypeInsn(Opcodes.INSTANCEOF, "top/theillusivec4/curios/api/SlotAttribute");
        accept.visitJumpInsn(Opcodes.IFEQ, lRet);
        accept.visitVarInsn(Opcodes.ALOAD, 0);
        accept.visitFieldInsn(Opcodes.GETFIELD, owner, "map", "Lcom/google/common/collect/HashMultimap;");
        accept.visitJumpInsn(Opcodes.IFNONNULL, lHaveMap);
        accept.visitVarInsn(Opcodes.ALOAD, 0);
        accept.visitMethodInsn(Opcodes.INVOKESTATIC, "com/google/common/collect/HashMultimap", "create",
            "()Lcom/google/common/collect/HashMultimap;", false);
        accept.visitFieldInsn(Opcodes.PUTFIELD, owner, "map", "Lcom/google/common/collect/HashMultimap;");
        accept.visitLabel(lHaveMap);
        accept.visitFrame(Opcodes.F_FULL, 4, new Object[]{
            owner, "java/lang/Object", "java/lang/Object", "java/lang/Object"
        }, 0, new Object[]{});
        accept.visitVarInsn(Opcodes.ALOAD, 0);
        accept.visitFieldInsn(Opcodes.GETFIELD, owner, "map", "Lcom/google/common/collect/HashMultimap;");
        accept.visitVarInsn(Opcodes.ALOAD, 3);
        accept.visitTypeInsn(Opcodes.CHECKCAST, "top/theillusivec4/curios/api/SlotAttribute");
        accept.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "top/theillusivec4/curios/api/SlotAttribute", "id", "()Ljava/lang/String;", false);
        accept.visitVarInsn(Opcodes.ALOAD, 2);
        accept.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/HashMultimap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false);
        accept.visitInsn(Opcodes.POP);
        accept.visitLabel(lRet);
        accept.visitFrame(Opcodes.F_FULL, 4, new Object[]{
            owner, "java/lang/Object", "java/lang/Object", "java/lang/Object"
        }, 0, new Object[]{});
        accept.visitInsn(Opcodes.RETURN);
        accept.visitMaxs(3, 4);
        accept.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static final String W2_MARKER = "oalgo$opt10W2Patched";

    static void addW2Marker(ClassNode cn) {
        if (!hasField(cn, W2_MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                W2_MARKER, "Z", null, Boolean.TRUE
            ));
        }
    }

    static byte[] generateVersionedLinkedHashMap() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        String owner = "top/theillusivec4/curios/common/capability/OalgoVersionedLinkedHashMap";
        String sup = "java/util/LinkedHashMap";
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            owner, null, sup, null);
        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT, "oalgo$ver", "I", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, sup, "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(1, 1);
        init.visitEnd();

        emitBumpAndSuper(cw, owner, sup, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", Opcodes.ARETURN, 2);
        emitBumpAndSuper(cw, owner, sup, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", Opcodes.ARETURN, 1);
        emitBumpAndSuper(cw, owner, sup, "remove", "(Ljava/lang/Object;Ljava/lang/Object;)Z", Opcodes.IRETURN, 2);
        emitBumpAndSuper(cw, owner, sup, "clear", "()V", Opcodes.RETURN, 0);
        emitBumpAndSuper(cw, owner, sup, "putAll", "(Ljava/util/Map;)V", Opcodes.RETURN, 1);
        emitBumpAndSuper(cw, owner, sup, "replace", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", Opcodes.ARETURN, 2);
        emitBumpAndSuper(cw, owner, sup, "replace", "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Z", Opcodes.IRETURN, 3);
        emitBumpAndSuper(cw, owner, sup, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", Opcodes.ARETURN, 2);
        emitBumpAndSuper(cw, owner, sup, "computeIfAbsent", "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", Opcodes.ARETURN, 2);
        emitBumpAndSuper(cw, owner, sup, "compute", "(Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;", Opcodes.ARETURN, 2);
        emitBumpAndSuper(cw, owner, sup, "merge", "(Ljava/lang/Object;Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;", Opcodes.ARETURN, 3);

        cw.visitEnd();
        return cw.toByteArray();
    }

    static void emitBumpAndSuper(ClassWriter cw, String owner, String sup, String name, String desc, int retOp, int argCount) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, name, desc, null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.DUP);
        mv.visitFieldInsn(Opcodes.GETFIELD, owner, "oalgo$ver", "I");
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IADD);
        mv.visitFieldInsn(Opcodes.PUTFIELD, owner, "oalgo$ver", "I");
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        for (int i = 1; i <= argCount; i++) {
            mv.visitVarInsn(Opcodes.ALOAD, i);
        }
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, sup, name, desc, false);
        mv.visitInsn(retOp);
        mv.visitMaxs(argCount + 3, argCount + 1);
        mv.visitEnd();
    }

    static byte[] generateEqReducer() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        String owner = "artifacts/equipment/OalgoEqReducer";
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            owner, null, "java/lang/Object", new String[]{"java/util/function/BiFunction"});
        cw.visitField(Opcodes.ACC_PUBLIC, "ignoreCooldown", "Z", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "ignoreDisabled", "Z", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "entity", "Lnet/minecraft/world/entity/LivingEntity;", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "delegate", "Ljava/util/function/BiFunction;", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(1, 1);
        init.visitEnd();

        // apply(slotAccess, acc) -> matches EquipmentSlotProvider.reduceEquipment BiFunction<EquipmentSlotAccess, ACC, ACC>
        MethodVisitor apply = cw.visitMethod(Opcodes.ACC_PUBLIC, "apply",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        apply.visitCode();
        Label lCheckDis = new Label();
        Label lRun = new Label();
        Label lSkip = new Label();
        apply.visitVarInsn(Opcodes.ALOAD, 1);
        apply.visitTypeInsn(Opcodes.CHECKCAST, "artifacts/equipment/EquipmentSlotAccess");
        apply.visitVarInsn(Opcodes.ASTORE, 3);
        apply.visitVarInsn(Opcodes.ALOAD, 0);
        apply.visitFieldInsn(Opcodes.GETFIELD, owner, "ignoreCooldown", "Z");
        apply.visitJumpInsn(Opcodes.IFEQ, lCheckDis);
        apply.visitVarInsn(Opcodes.ALOAD, 3);
        apply.visitVarInsn(Opcodes.ALOAD, 0);
        apply.visitFieldInsn(Opcodes.GETFIELD, owner, "entity", "Lnet/minecraft/world/entity/LivingEntity;");
        apply.visitMethodInsn(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotAccess",
            "isOnCooldown", "(Lnet/minecraft/world/entity/LivingEntity;)Z", true);
        apply.visitJumpInsn(Opcodes.IFNE, lSkip);
        apply.visitLabel(lCheckDis);
        apply.visitFrame(Opcodes.F_FULL, 4, new Object[]{
            owner, "java/lang/Object", "java/lang/Object", "artifacts/equipment/EquipmentSlotAccess"
        }, 0, new Object[]{});
        apply.visitVarInsn(Opcodes.ALOAD, 0);
        apply.visitFieldInsn(Opcodes.GETFIELD, owner, "ignoreDisabled", "Z");
        apply.visitJumpInsn(Opcodes.IFEQ, lRun);
        apply.visitVarInsn(Opcodes.ALOAD, 3);
        apply.visitMethodInsn(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotAccess",
            "isDisabledOrBroken", "()Z", true);
        apply.visitJumpInsn(Opcodes.IFNE, lSkip);
        apply.visitLabel(lRun);
        apply.visitFrame(Opcodes.F_FULL, 4, new Object[]{
            owner, "java/lang/Object", "java/lang/Object", "artifacts/equipment/EquipmentSlotAccess"
        }, 0, new Object[]{});
        apply.visitVarInsn(Opcodes.ALOAD, 0);
        apply.visitFieldInsn(Opcodes.GETFIELD, owner, "delegate", "Ljava/util/function/BiFunction;");
        apply.visitVarInsn(Opcodes.ALOAD, 2);
        apply.visitVarInsn(Opcodes.ALOAD, 3);
        apply.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction",
            "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        apply.visitInsn(Opcodes.ARETURN);
        apply.visitLabel(lSkip);
        apply.visitFrame(Opcodes.F_FULL, 4, new Object[]{
            owner, "java/lang/Object", "java/lang/Object", "artifacts/equipment/EquipmentSlotAccess"
        }, 0, new Object[]{});
        apply.visitVarInsn(Opcodes.ALOAD, 2);
        apply.visitInsn(Opcodes.ARETURN);
        apply.visitMaxs(3, 4);
        apply.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static void patchCurios(Path inDir, Path outDir) throws Exception {
        ClassNode ce = readClass(inDir.resolve("top/theillusivec4/curios/common/CuriosCommonEvents.class"));
        if (!hasField(ce, MARKER, "Z")) {
            patchCuriosWave1(ce, outDir);
        }
        ClassNode cic = readClass(inDir.resolve("top/theillusivec4/curios/common/capability/CurioInventoryCapability.class"));
        if (!hasField(cic, W2_MARKER, "Z")) {
            patchCuriosWave2(inDir, outDir, cic);
        }
    }

    static void patchCuriosWave2(Path inDir, Path outDir, ClassNode cic) throws Exception {
        String vmap = "top/theillusivec4/curios/common/capability/OalgoVersionedLinkedHashMap";
        String invName = "top/theillusivec4/curios/common/capability/CurioInventory";
        String cshName = "top/theillusivec4/curios/common/inventory/CurioStacksHandler";
        String csrName = "top/theillusivec4/curios/common/inventory/CuriosStacksResourceHandler";
        String crhName = "top/theillusivec4/curios/api/common/inventory/CuriosResourceHandler";
        String ccrhName = "top/theillusivec4/curios/common/capability/CombinedCuriosResourceHandler";
        String idshDesc = "Ltop/theillusivec4/curios/api/type/inventory/IDynamicStackHandler;";
        String icshDesc = "Ltop/theillusivec4/curios/api/type/inventory/ICurioStacksHandler;";
        String csrDesc = "L" + csrName + ";";
        String crhArrDesc = "[L" + crhName + ";";
        String ccrhDesc = "L" + ccrhName + ";";

        verifyGenerated(generateVersionedLinkedHashMap(), outDir.resolve(vmap + ".class"));
        verifyGenerated(generateEqReducer(), outDir.resolve("artifacts/equipment/OalgoEqReducer.class"));

        // 1. CuriosStacksResourceHandler: direct NonNullList size/get (skips redundant Objects.checkIndex in bounded loops)
        ClassNode csr = readClass(inDir.resolve(csrName + ".class"));
        MethodNode rawSize = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, "oalgo$rawSize", "()I", null, null);
        rawSize.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rawSize.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, csrName, "stacks", "Lnet/minecraft/core/NonNullList;"));
        rawSize.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        rawSize.instructions.add(new InsnNode(Opcodes.IRETURN));
        csr.methods.add(rawSize);

        MethodNode rawGet = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$rawGet", "(I)Lnet/minecraft/world/item/ItemStack;", null, null);
        rawGet.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rawGet.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, csrName, "stacks", "Lnet/minecraft/core/NonNullList;"));
        rawGet.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        rawGet.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        rawGet.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        rawGet.instructions.add(new InsnNode(Opcodes.ARETURN));
        csr.methods.add(rawGet);
        writeAndVerify(csr, outDir.resolve(csrName + ".class"));

        // 2. CurioStacksHandler: oalgo$fastStacks() avoids update() frame when !(dataLoaded && update)
        ClassNode csh = readClass(inDir.resolve(cshName + ".class"));
        MethodNode fastStacks = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$fastStacks", "()" + csrDesc, null, null);
        LabelNode fsRet = new LabelNode();
        fastStacks.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastStacks.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cshName, "dataLoaded", "Z"));
        fastStacks.instructions.add(new JumpInsnNode(Opcodes.IFEQ, fsRet));
        fastStacks.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastStacks.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cshName, "update", "Z"));
        fastStacks.instructions.add(new JumpInsnNode(Opcodes.IFEQ, fsRet));
        fastStacks.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastStacks.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cshName, "update", "()V", false));
        fastStacks.instructions.add(fsRet);
        fastStacks.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cshName}, 0, new Object[]{}));
        fastStacks.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastStacks.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cshName, "stackHandler", csrDesc));
        fastStacks.instructions.add(new InsnNode(Opcodes.ARETURN));
        csh.methods.add(fastStacks);
        writeAndVerify(csh, outDir.resolve(cshName + ".class"));

        // 3. CuriosResourceHandler: skip empty NonNullList.set in <init> + add oalgo$syncIfCompatible
        ClassNode crh = readClass(inDir.resolve(crhName + ".class"));
        MethodNode crhInit = findMethod(crh, "<init>", "(" + idshDesc + ")V");
        clearMethodBody(crhInit);
        InsnList hi = crhInit.instructions;
        LabelNode hiHead = new LabelNode();
        LabelNode hiNext = new LabelNode();
        LabelNode hiEnd = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getSlots", "()I", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler",
            "<init>", "(I)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.PUTFIELD, crhName, "curioStacks", idshDesc));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, crhName, "stacks", "Lnet/minecraft/core/NonNullList;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hi.add(hiHead);
        hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, hiEnd));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, hiNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, crhName, "stacks", "Lnet/minecraft/core/NonNullList;"));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(hiNext);
        hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, hiHead));
        hi.add(hiEnd);
        hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));

        MethodNode sync = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$syncIfCompatible", "(" + idshDesc + ")Z", null, null);
        InsnList sy = sync.instructions;
        LabelNode syFalse = new LabelNode();
        LabelNode syLoop = new LabelNode();
        LabelNode syNext = new LabelNode();
        LabelNode syTrue = new LabelNode();
        sy.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sy.add(new FieldInsnNode(Opcodes.GETFIELD, crhName, "curioStacks", idshDesc));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sy.add(new JumpInsnNode(Opcodes.IF_ACMPNE, syFalse));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sy.add(new FieldInsnNode(Opcodes.GETFIELD, crhName, "stacks", "Lnet/minecraft/core/NonNullList;"));
        sy.add(new VarInsnNode(Opcodes.ASTORE, 5));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sy.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        sy.add(new VarInsnNode(Opcodes.ISTORE, 2));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sy.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getSlots", "()I", true));
        sy.add(new VarInsnNode(Opcodes.ILOAD, 2));
        sy.add(new JumpInsnNode(Opcodes.IF_ICMPNE, syFalse));
        sy.add(new InsnNode(Opcodes.ICONST_0));
        sy.add(new VarInsnNode(Opcodes.ISTORE, 3));
        sy.add(syLoop);
        sy.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, "net/minecraft/core/NonNullList"
        }, 0, new Object[]{}));
        sy.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sy.add(new VarInsnNode(Opcodes.ILOAD, 2));
        sy.add(new JumpInsnNode(Opcodes.IF_ICMPGE, syTrue));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sy.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sy.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        sy.add(new VarInsnNode(Opcodes.ASTORE, 4));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sy.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sy.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sy.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, syNext));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sy.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sy.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sy.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        sy.add(new InsnNode(Opcodes.POP));
        sy.add(syNext);
        sy.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, "net/minecraft/core/NonNullList"
        }, 0, new Object[]{}));
        sy.add(new IincInsnNode(3, 1));
        sy.add(new JumpInsnNode(Opcodes.GOTO, syLoop));
        sy.add(syTrue);
        sy.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, "net/minecraft/core/NonNullList"
        }, 0, new Object[]{}));
        sy.add(new InsnNode(Opcodes.ICONST_1));
        sy.add(new InsnNode(Opcodes.IRETURN));
        sy.add(syFalse);
        sy.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            crhName, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        sy.add(new InsnNode(Opcodes.ICONST_0));
        sy.add(new InsnNode(Opcodes.IRETURN));
        crh.methods.add(sync);
        writeAndVerify(crh, outDir.resolve(crhName + ".class"));

        // 4. CurioInventory: OalgoVersionedLinkedHashMap + cached snapshot arrays + cached CombinedCuriosResourceHandler fields
        ClassNode inv = readClass(inDir.resolve(invName + ".class"));
        MethodNode invInit = findMethod(inv, "<init>", "(Lnet/neoforged/neoforge/attachment/IAttachmentHolder;)V");
        boolean replacedMap = false;
        for (AbstractInsnNode n = invInit.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/LinkedHashMap")) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                    && n2 instanceof MethodInsnNode mi && mi.owner.equals("java/util/LinkedHashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    ti.desc = vmap;
                    mi.owner = vmap;
                    replacedMap = true;
                    break;
                }
            }
            n = nxt;
        }
        if (!replacedMap) {
            throw new IllegalStateException("Could not replace new LinkedHashMap<>() in CurioInventory.<init>");
        }
        inv.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "OALGO_EMPTY_KEYS", "[Ljava/lang/String;", null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "OALGO_EMPTY_HANDLERS", "[" + icshDesc, null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$snapKeys", "[Ljava/lang/String;", null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$snapHandlers", "[" + icshDesc, null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$snapVer", "I", null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$cachedCombined", ccrhDesc, null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$cachedResArr", crhArrDesc, null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$cachedResCount", "I", null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$cachedResVer", "I", null, null));
        inv.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
            "oalgo$combinedOwner", "Ljava/lang/Thread;", null, null));

        MethodNode invClinit = null;
        for (MethodNode m : inv.methods) {
            if (m.name.equals("<clinit>") && m.desc.equals("()V")) {
                invClinit = m;
                break;
            }
        }
        if (invClinit == null) {
            invClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            invClinit.instructions.add(new InsnNode(Opcodes.RETURN));
            inv.methods.add(invClinit);
        }
        InsnList emptyInit = new InsnList();
        emptyInit.add(new InsnNode(Opcodes.ICONST_0));
        emptyInit.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        emptyInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, invName, "OALGO_EMPTY_KEYS", "[Ljava/lang/String;"));
        emptyInit.add(new InsnNode(Opcodes.ICONST_0));
        emptyInit.add(new TypeInsnNode(Opcodes.ANEWARRAY, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"));
        emptyInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, invName, "OALGO_EMPTY_HANDLERS", "[" + icshDesc));
        invClinit.instructions.insert(emptyInit);

        MethodNode syncSnap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, "oalgo$syncSnapshot", "()V", null, null);
        InsnList sn = syncSnap.instructions;
        LabelNode snCheckVer = new LabelNode();
        LabelNode snRebuild = new LabelNode();
        LabelNode snNonEmpty = new LabelNode();
        LabelNode snLoop = new LabelNode();
        LabelNode snDone = new LabelNode();
        LabelNode snRet = new LabelNode();
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "curios", "Ljava/util/Map;"));
        sn.add(new VarInsnNode(Opcodes.ASTORE, 1));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        sn.add(new VarInsnNode(Opcodes.ISTORE, 3));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sn.add(new TypeInsnNode(Opcodes.INSTANCEOF, vmap));
        sn.add(new JumpInsnNode(Opcodes.IFEQ, snRebuild));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sn.add(new TypeInsnNode(Opcodes.CHECKCAST, vmap));
        sn.add(new VarInsnNode(Opcodes.ASTORE, 2));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapHandlers", "[" + icshDesc));
        sn.add(new JumpInsnNode(Opcodes.IFNULL, snCheckVer));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapVer", "I"));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sn.add(new FieldInsnNode(Opcodes.GETFIELD, vmap, "oalgo$ver", "I"));
        sn.add(new JumpInsnNode(Opcodes.IF_ICMPNE, snCheckVer));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapHandlers", "[" + icshDesc));
        sn.add(new InsnNode(Opcodes.ARRAYLENGTH));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sn.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, snRet));
        sn.add(snCheckVer);
        sn.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            invName, "java/util/Map", vmap, Opcodes.INTEGER
        }, 0, new Object[]{}));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sn.add(new FieldInsnNode(Opcodes.GETFIELD, vmap, "oalgo$ver", "I"));
        sn.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$snapVer", "I"));
        sn.add(snRebuild);
        sn.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            invName, "java/util/Map", Opcodes.TOP, Opcodes.INTEGER
        }, 0, new Object[]{}));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sn.add(new JumpInsnNode(Opcodes.IFNE, snNonEmpty));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new FieldInsnNode(Opcodes.GETSTATIC, invName, "OALGO_EMPTY_KEYS", "[Ljava/lang/String;"));
        sn.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$snapKeys", "[Ljava/lang/String;"));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new FieldInsnNode(Opcodes.GETSTATIC, invName, "OALGO_EMPTY_HANDLERS", "[" + icshDesc));
        sn.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$snapHandlers", "[" + icshDesc));
        sn.add(new InsnNode(Opcodes.RETURN));
        sn.add(snNonEmpty);
        sn.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            invName, "java/util/Map", Opcodes.TOP, Opcodes.INTEGER
        }, 0, new Object[]{}));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sn.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        sn.add(new VarInsnNode(Opcodes.ASTORE, 4));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sn.add(new TypeInsnNode(Opcodes.ANEWARRAY, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"));
        sn.add(new VarInsnNode(Opcodes.ASTORE, 5));
        sn.add(new InsnNode(Opcodes.ICONST_0));
        sn.add(new VarInsnNode(Opcodes.ISTORE, 6));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        sn.add(new VarInsnNode(Opcodes.ASTORE, 7));
        sn.add(snLoop);
        sn.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            invName, "java/util/Map", Opcodes.TOP, Opcodes.INTEGER,
            "[Ljava/lang/String;", "[" + icshDesc, Opcodes.INTEGER, "java/util/Iterator"
        }, 0, new Object[]{}));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 7));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        sn.add(new JumpInsnNode(Opcodes.IFEQ, snDone));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sn.add(new JumpInsnNode(Opcodes.IF_ICMPGE, snDone));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 7));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        sn.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        sn.add(new VarInsnNode(Opcodes.ASTORE, 8));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        sn.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        sn.add(new InsnNode(Opcodes.AASTORE));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sn.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sn.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        sn.add(new TypeInsnNode(Opcodes.CHECKCAST, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"));
        sn.add(new InsnNode(Opcodes.AASTORE));
        sn.add(new IincInsnNode(6, 1));
        sn.add(new JumpInsnNode(Opcodes.GOTO, snLoop));
        sn.add(snDone);
        sn.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            invName, "java/util/Map", Opcodes.TOP, Opcodes.INTEGER,
            "[Ljava/lang/String;", "[" + icshDesc, Opcodes.INTEGER, "java/util/Iterator"
        }, 0, new Object[]{}));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 4));
        sn.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$snapKeys", "[Ljava/lang/String;"));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sn.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sn.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$snapHandlers", "[" + icshDesc));
        sn.add(snRet);
        sn.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            invName, "java/util/Map", Opcodes.TOP, Opcodes.INTEGER
        }, 0, new Object[]{}));
        sn.add(new InsnNode(Opcodes.RETURN));
        inv.methods.add(syncSnap);

        MethodNode getKeys = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, "oalgo$getKeys", "()[Ljava/lang/String;", null, null);
        getKeys.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getKeys.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$syncSnapshot", "()V", false));
        getKeys.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getKeys.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapKeys", "[Ljava/lang/String;"));
        getKeys.instructions.add(new InsnNode(Opcodes.ARETURN));
        inv.methods.add(getKeys);

        MethodNode getHandlers = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, "oalgo$getHandlers", "()[" + icshDesc, null, null);
        getHandlers.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getHandlers.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$syncSnapshot", "()V", false));
        getHandlers.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getHandlers.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapHandlers", "[" + icshDesc));
        getHandlers.instructions.add(new InsnNode(Opcodes.ARETURN));
        inv.methods.add(getHandlers);
        writeAndVerify(inv, outDir.resolve(invName + ".class"));

        // 5. CombinedCuriosResourceHandler: OALGO_EMPTY singleton + zero-slot skip + thread/tx-safe per-entity cache
        ClassNode ccrh = readClass(inDir.resolve(ccrhName + ".class"));
        ccrh.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "OALGO_EMPTY", ccrhDesc, null, null));
        MethodNode ccrhClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        ccrhClinit.instructions.add(new TypeInsnNode(Opcodes.NEW, ccrhName));
        ccrhClinit.instructions.add(new InsnNode(Opcodes.DUP));
        ccrhClinit.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ccrhClinit.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/neoforged/neoforge/transfer/ResourceHandler"));
        ccrhClinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ccrhName, "<init>",
            "([Lnet/neoforged/neoforge/transfer/ResourceHandler;)V", false));
        ccrhClinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, ccrhName, "OALGO_EMPTY", ccrhDesc));
        ccrhClinit.instructions.add(new InsnNode(Opcodes.RETURN));
        ccrh.methods.add(ccrhClinit);

        MethodNode fastOf = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$fastStacksOf", "(" + icshDesc + ")" + idshDesc, null, null);
        LabelNode foIface = new LabelNode();
        fastOf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastOf.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, cshName));
        fastOf.instructions.add(new JumpInsnNode(Opcodes.IFEQ, foIface));
        fastOf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastOf.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, cshName));
        fastOf.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cshName, "oalgo$fastStacks", "()" + csrDesc, false));
        fastOf.instructions.add(new InsnNode(Opcodes.ARETURN));
        fastOf.instructions.add(foIface);
        fastOf.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"
        }, 0, new Object[]{}));
        fastOf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fastOf.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getStacks", "()" + idshDesc, true));
        fastOf.instructions.add(new InsnNode(Opcodes.ARETURN));
        ccrh.methods.add(fastOf);

        MethodNode from = findMethod(ccrh, "from", "(Lnet/minecraft/world/entity/LivingEntity;)" + ccrhDesc);
        clearMethodBody(from);
        InsnList fr = from.instructions;
        LabelNode frNonEmpty = new LabelNode();
        LabelNode frNoCache = new LabelNode();
        LabelNode frCanCheck = new LabelNode();
        LabelNode frTryCache = new LabelNode();
        LabelNode frCheckHead = new LabelNode();
        LabelNode frCheckNext = new LabelNode();
        LabelNode frCheckEnd = new LabelNode();
        LabelNode frRebuild = new LabelNode();
        LabelNode frCountHead = new LabelNode();
        LabelNode frCountNext = new LabelNode();
        LabelNode frCountEnd = new LabelNode();
        LabelNode frBuildArr = new LabelNode();
        LabelNode frFillHead = new LabelNode();
        LabelNode frFillNext = new LabelNode();
        LabelNode frMakeObj = new LabelNode();
        LabelNode frFillEnd = new LabelNode();
        LabelNode frDone = new LabelNode();

        fr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fr.add(new FieldInsnNode(Opcodes.GETSTATIC, "top/theillusivec4/curios/impl/CuriosRegistry", "INVENTORY", "Ljava/util/function/Supplier;"));
        fr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        fr.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/attachment/AttachmentType"));
        fr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getData",
            "(Lnet/neoforged/neoforge/attachment/AttachmentType;)Ljava/lang/Object;", false));
        fr.add(new TypeInsnNode(Opcodes.CHECKCAST, invName));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$getHandlers", "()[" + icshDesc, false));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fr.add(new InsnNode(Opcodes.ARRAYLENGTH));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 3));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fr.add(new JumpInsnNode(Opcodes.IFNE, frNonEmpty));
        fr.add(new FieldInsnNode(Opcodes.GETSTATIC, ccrhName, "OALGO_EMPTY", ccrhDesc));
        fr.add(new InsnNode(Opcodes.ARETURN));

        fr.add(frNonEmpty);
        fr.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 12));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 4));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction",
            "getCurrentOpenedTransaction", "()Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;", false));
        fr.add(new JumpInsnNode(Opcodes.IFNONNULL, frNoCache));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$combinedOwner", "Ljava/lang/Thread;"));
        fr.add(new InsnNode(Opcodes.DUP));
        fr.add(new JumpInsnNode(Opcodes.IFNULL, frCanCheck));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 12));
        fr.add(new JumpInsnNode(Opcodes.IF_ACMPNE, frNoCache));
        fr.add(new InsnNode(Opcodes.ICONST_1));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 4));
        fr.add(new JumpInsnNode(Opcodes.GOTO, frTryCache));
        fr.add(frCanCheck);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 1, new Object[]{"java/lang/Thread"}));
        fr.add(new InsnNode(Opcodes.POP));
        fr.add(new InsnNode(Opcodes.ICONST_1));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 4));
        fr.add(frTryCache);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$cachedCombined", ccrhDesc));
        fr.add(new JumpInsnNode(Opcodes.IFNULL, frRebuild));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$cachedResVer", "I"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapVer", "I"));
        fr.add(new JumpInsnNode(Opcodes.IF_ICMPNE, frRebuild));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$cachedResArr", crhArrDesc));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 7));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$cachedResCount", "I"));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 8));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 5));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 6));
        fr.add(frCheckHead);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, crhArrDesc, Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fr.add(new JumpInsnNode(Opcodes.IF_ICMPGE, frCheckEnd));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new InsnNode(Opcodes.AALOAD));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ccrhName, "oalgo$fastStacksOf", "(" + icshDesc + ")" + idshDesc, false));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 9));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getSlots", "()I", true));
        fr.add(new JumpInsnNode(Opcodes.IFLE, frCheckNext));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 8));
        fr.add(new JumpInsnNode(Opcodes.IF_ICMPGE, frRebuild));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 7));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new InsnNode(Opcodes.AALOAD));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, crhName, "oalgo$syncIfCompatible", "(" + idshDesc + ")Z", false));
        fr.add(new JumpInsnNode(Opcodes.IFEQ, frRebuild));
        fr.add(new IincInsnNode(6, 1));
        fr.add(frCheckNext);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, crhArrDesc, Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new IincInsnNode(5, 1));
        fr.add(new JumpInsnNode(Opcodes.GOTO, frCheckHead));
        fr.add(frCheckEnd);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, crhArrDesc, Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 8));
        fr.add(new JumpInsnNode(Opcodes.IF_ICMPNE, frRebuild));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$cachedCombined", ccrhDesc));
        fr.add(new InsnNode(Opcodes.ARETURN));

        fr.add(frNoCache);
        fr.add(frRebuild);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 6));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 5));
        fr.add(frCountHead);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fr.add(new JumpInsnNode(Opcodes.IF_ICMPGE, frCountEnd));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new InsnNode(Opcodes.AALOAD));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ccrhName, "oalgo$fastStacksOf", "(" + icshDesc + ")" + idshDesc, false));
        fr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getSlots", "()I", true));
        fr.add(new JumpInsnNode(Opcodes.IFLE, frCountNext));
        fr.add(new IincInsnNode(6, 1));
        fr.add(frCountNext);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new IincInsnNode(5, 1));
        fr.add(new JumpInsnNode(Opcodes.GOTO, frCountHead));
        fr.add(frCountEnd);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new JumpInsnNode(Opcodes.IFNE, frBuildArr));
        fr.add(new InsnNode(Opcodes.ACONST_NULL));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 10));
        fr.add(new FieldInsnNode(Opcodes.GETSTATIC, ccrhName, "OALGO_EMPTY", ccrhDesc));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 11));
        fr.add(new JumpInsnNode(Opcodes.GOTO, frFillEnd));

        fr.add(frBuildArr);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new TypeInsnNode(Opcodes.ANEWARRAY, crhName));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 10));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 5));
        fr.add(new InsnNode(Opcodes.ICONST_0));
        fr.add(new VarInsnNode(Opcodes.ISTORE, 8));
        fr.add(frFillHead);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER,
            Opcodes.TOP, crhArrDesc, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 3));
        fr.add(new JumpInsnNode(Opcodes.IF_ICMPGE, frMakeObj));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 5));
        fr.add(new InsnNode(Opcodes.AALOAD));
        fr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ccrhName, "oalgo$fastStacksOf", "(" + icshDesc + ")" + idshDesc, false));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 9));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
            "getSlots", "()I", true));
        fr.add(new JumpInsnNode(Opcodes.IFLE, frFillNext));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 10));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 8));
        fr.add(new TypeInsnNode(Opcodes.NEW, crhName));
        fr.add(new InsnNode(Opcodes.DUP));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 9));
        fr.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, crhName, "<init>", "(" + idshDesc + ")V", false));
        fr.add(new InsnNode(Opcodes.AASTORE));
        fr.add(new IincInsnNode(8, 1));
        fr.add(frFillNext);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER,
            Opcodes.TOP, crhArrDesc, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new IincInsnNode(5, 1));
        fr.add(new JumpInsnNode(Opcodes.GOTO, frFillHead));
        fr.add(frMakeObj);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.INTEGER,
            Opcodes.TOP, crhArrDesc, Opcodes.TOP, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new TypeInsnNode(Opcodes.NEW, ccrhName));
        fr.add(new InsnNode(Opcodes.DUP));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 10));
        fr.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ccrhName, "<init>",
            "([Lnet/neoforged/neoforge/transfer/ResourceHandler;)V", false));
        fr.add(new VarInsnNode(Opcodes.ASTORE, 11));
        fr.add(frFillEnd);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, crhArrDesc, ccrhName, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 4));
        fr.add(new JumpInsnNode(Opcodes.IFEQ, frDone));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 12));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$combinedOwner", "Ljava/lang/Thread;"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 10));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$cachedResArr", crhArrDesc));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new VarInsnNode(Opcodes.ILOAD, 6));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$cachedResCount", "I"));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 11));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$cachedCombined", ccrhDesc));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fr.add(new FieldInsnNode(Opcodes.GETFIELD, invName, "oalgo$snapVer", "I"));
        fr.add(new FieldInsnNode(Opcodes.PUTFIELD, invName, "oalgo$cachedResVer", "I"));
        fr.add(frDone);
        fr.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "net/minecraft/world/entity/LivingEntity", invName, "[" + icshDesc, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP,
            Opcodes.TOP, crhArrDesc, ccrhName, "java/lang/Thread"
        }, 0, new Object[]{}));
        fr.add(new VarInsnNode(Opcodes.ALOAD, 11));
        fr.add(new InsnNode(Opcodes.ARETURN));
        writeAndVerify(ccrh, outDir.resolve(ccrhName + ".class"));

        // 6. CurioInventoryCapability: zero-alloc findFirstCurio(Item) & findFirstCurio(Predicate, boolean, String) + getter
        MethodNode getInv = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getInventory", "()L" + invName + ";", null, null);
        getInv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getInv.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cic.name, "curioInventory", "L" + invName + ";"));
        getInv.instructions.add(new InsnNode(Opcodes.ARETURN));
        cic.methods.add(getInv);

        patchFindFirstCurioItem(cic, invName, cshName, csrName, icshDesc, csrDesc, idshDesc);
        patchFindFirstCurioPred(cic, invName, cshName, csrName, icshDesc, csrDesc, idshDesc);
        addW2Marker(cic);
        writeAndVerify(cic, outDir.resolve(cic.name + ".class"));

        // 7. EquipmentSlotManager, 8. CuriosSlotProvider, 9. ArmorSlotProvider
        patchEquipmentSlotManager(inDir, outDir);
        patchCuriosSlotProvider(inDir, outDir, cic.name, invName, cshName, csrName, icshDesc, csrDesc, idshDesc);
        patchArmorSlotProvider(inDir, outDir);
    }

    static void patchFindFirstCurioItem(ClassNode cic, String invName, String cshName, String csrName,
                                        String icshDesc, String csrDesc, String idshDesc) {
        MethodNode mn = findMethod(cic, "findFirstCurio", "(Lnet/minecraft/world/item/Item;)Ljava/util/Optional;");
        clearMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lHLoop = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lFastLoop = new LabelNode();
        LabelNode lFastNext = new LabelNode();
        LabelNode lFbLoop = new LabelNode();
        LabelNode lFbNext = new LabelNode();
        LabelNode lFound = new LabelNode();
        LabelNode lChkAct = new LabelNode();
        LabelNode lVisChk = new LabelNode();
        LabelNode lVisDone = new LabelNode();
        LabelNode lHNext = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cic.name, "curioInventory", "L" + invName + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$getHandlers", "()[" + icshDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$getKeys", "()[Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(lHLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, cshName));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cshName));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cshName, "oalgo$fastStacks", "()" + csrDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, csrName, "oalgo$rawSize", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(lFastLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, csrName
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, csrName, "oalgo$rawGet", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFastNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lChkAct));
        il.add(lFastNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, csrName
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFastLoop));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getStacks", "()" + idshDesc, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getSlots", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(lFbLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFbNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lFound));
        il.add(lFbNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFbLoop));

        il.add(lChkAct);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack", csrName
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getActiveStates", "()Lnet/minecraft/core/NonNullList;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lVisChk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFastNext));
        il.add(new JumpInsnNode(Opcodes.GOTO, lVisChk));

        il.add(lFound);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack", "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getActiveStates", "()Lnet/minecraft/core/NonNullList;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lVisChk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFbNext));

        il.add(lVisChk);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getRenders", "()Lnet/minecraft/core/NonNullList;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lVisDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lVisDone));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(lVisDone);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack",
            Opcodes.TOP, "net/minecraft/core/NonNullList", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "top/theillusivec4/curios/api/SlotResult"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "top/theillusivec4/curios/api/SlotContext"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cic.name, "livingEntity", "Lnet/minecraft/world/entity/LivingEntity;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "top/theillusivec4/curios/api/SlotContext", "<init>",
            "(Ljava/lang/String;Lnet/minecraft/world/entity/LivingEntity;IZZ)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "top/theillusivec4/curios/api/SlotResult", "<init>",
            "(Ltop/theillusivec4/curios/api/SlotContext;Lnet/minecraft/world/item/ItemStack;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lHNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName,
            "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHLoop));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            cic.name, "net/minecraft/world/item/Item", invName, "[" + icshDesc
        }, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static void patchFindFirstCurioPred(ClassNode cic, String invName, String cshName, String csrName,
                                        String icshDesc, String csrDesc, String idshDesc) {
        MethodNode mn = findMethod(cic, "findFirstCurio", "(Ljava/util/function/Predicate;ZLjava/lang/String;)Ljava/util/Optional;");
        clearMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lHLoop = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lFastLoop = new LabelNode();
        LabelNode lFastTest = new LabelNode();
        LabelNode lFastNext = new LabelNode();
        LabelNode lFbLoop = new LabelNode();
        LabelNode lFbTest = new LabelNode();
        LabelNode lFbNext = new LabelNode();
        LabelNode lVisChk = new LabelNode();
        LabelNode lVisDone = new LabelNode();
        LabelNode lHNext = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cic.name, "curioInventory", "L" + invName + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$getHandlers", "()[" + icshDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$getKeys", "()[Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(lHLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, cshName));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cshName));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cshName, "oalgo$fastStacks", "()" + csrDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, csrName, "oalgo$rawSize", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(lFastLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, csrName
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, csrName, "oalgo$rawGet", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFastNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFastTest));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getActiveStates", "()Lnet/minecraft/core/NonNullList;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lFastTest));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFastNext));
        il.add(lFastTest);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack", csrName
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lVisChk));
        il.add(lFastNext);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, csrName
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFastLoop));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getStacks", "()" + idshDesc, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getSlots", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(lFbLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFbNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFbTest));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getActiveStates", "()Lnet/minecraft/core/NonNullList;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lFbTest));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFbNext));
        il.add(lFbTest);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack",
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lVisChk));
        il.add(lFbNext);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler"
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFbLoop));

        il.add(lVisChk);
        il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getRenders", "()Lnet/minecraft/core/NonNullList;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lVisDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lVisDone));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(lVisDone);
        il.add(new FrameNode(Opcodes.F_FULL, 15, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack",
            Opcodes.TOP, "net/minecraft/core/NonNullList", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "top/theillusivec4/curios/api/SlotResult"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, "top/theillusivec4/curios/api/SlotContext"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cic.name, "livingEntity", "Lnet/minecraft/world/entity/LivingEntity;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "top/theillusivec4/curios/api/SlotContext", "<init>",
            "(Ljava/lang/String;Lnet/minecraft/world/entity/LivingEntity;IZZ)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "top/theillusivec4/curios/api/SlotResult", "<init>",
            "(Ltop/theillusivec4/curios/api/SlotContext;Lnet/minecraft/world/item/ItemStack;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lHNext);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc, "[Ljava/lang/String;", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHLoop));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cic.name, "java/util/function/Predicate", Opcodes.INTEGER, "java/lang/String",
            invName, "[" + icshDesc
        }, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static void patchEquipmentSlotManager(Path inDir, Path outDir) throws Exception {
        ClassNode esm = readClass(inDir.resolve("artifacts/equipment/EquipmentSlotManager.class"));
        String pDesc = "Lartifacts/equipment/EquipmentSlotProvider;";
        String pArrDesc = "[" + pDesc;
        String redName = "artifacts/equipment/OalgoEqReducer";
        esm.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$providers", pArrDesc, null, null));
        esm.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$reducerPool", "Ljava/lang/ThreadLocal;", null, null));

        MethodNode clinit = findMethod(esm, "<clinit>", "()V");
        InsnList ci = new InsnList();
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new TypeInsnNode(Opcodes.ANEWARRAY, "artifacts/equipment/EquipmentSlotProvider"));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, esm.name, "oalgo$providers", pArrDesc));
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, esm.name, "oalgo$reducerPool", "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insert(ci);

        MethodNode reg = findMethod(esm, "register", "(" + pDesc + ")V");
        clearMethodBody(reg);
        InsnList ri = reg.instructions;
        LabelNode rTry = new LabelNode();
        LabelNode rEnd = new LabelNode();
        LabelNode rSkip = new LabelNode();
        LabelNode rCatch = new LabelNode();
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "SLOT_PROVIDERS", "Ljava/util/Set;"));
        ri.add(new InsnNode(Opcodes.DUP));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ri.add(new InsnNode(Opcodes.MONITORENTER));
        ri.add(rTry);
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "SLOT_PROVIDERS", "Ljava/util/Set;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, rSkip));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$providers", pArrDesc));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ri.add(new InsnNode(Opcodes.ICONST_1));
        ri.add(new InsnNode(Opcodes.IADD));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", "([Ljava/lang/Object;I)[Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, pArrDesc));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new InsnNode(Opcodes.AASTORE));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, esm.name, "oalgo$providers", pArrDesc));
        ri.add(rSkip);
        ri.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "artifacts/equipment/EquipmentSlotProvider", "java/lang/Object"
        }, 0, new Object[]{}));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new InsnNode(Opcodes.MONITOREXIT));
        ri.add(rEnd);
        ri.add(new InsnNode(Opcodes.RETURN));
        ri.add(rCatch);
        ri.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "artifacts/equipment/EquipmentSlotProvider", "java/lang/Object"
        }, 1, new Object[]{"java/lang/Throwable"}));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new InsnNode(Opcodes.MONITOREXIT));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ri.add(new InsnNode(Opcodes.ATHROW));
        reg.tryCatchBlocks.add(new TryCatchBlockNode(rTry, rEnd, rCatch, null));

        MethodNode red5 = findMethod(esm, "reduceEquipment",
            "(Lnet/minecraft/world/entity/LivingEntity;ZZLjava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;");
        clearMethodBody(red5);
        InsnList r5 = red5.instructions;
        LabelNode r5NonNull = new LabelNode();
        LabelNode r5Alloc = new LabelNode();
        LabelNode r5Use = new LabelNode();
        LabelNode r5Try = new LabelNode();
        LabelNode r5End = new LabelNode();
        LabelNode r5Catch = new LabelNode();
        r5.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r5.add(new JumpInsnNode(Opcodes.IFNONNULL, r5NonNull));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 3));
        r5.add(new InsnNode(Opcodes.ARETURN));
        r5.add(r5NonNull);
        r5.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/lang/Object", "java/util/function/BiFunction"
        }, 0, new Object[]{}));
        r5.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$reducerPool", "Ljava/lang/ThreadLocal;"));
        r5.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        r5.add(new TypeInsnNode(Opcodes.CHECKCAST, redName));
        r5.add(new VarInsnNode(Opcodes.ASTORE, 5));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new JumpInsnNode(Opcodes.IFNULL, r5Alloc));
        r5.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$reducerPool", "Ljava/lang/ThreadLocal;"));
        r5.add(new InsnNode(Opcodes.ACONST_NULL));
        r5.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        r5.add(new JumpInsnNode(Opcodes.GOTO, r5Use));
        r5.add(r5Alloc);
        r5.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/lang/Object", "java/util/function/BiFunction", redName
        }, 0, new Object[]{}));
        r5.add(new TypeInsnNode(Opcodes.NEW, redName));
        r5.add(new InsnNode(Opcodes.DUP));
        r5.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, redName, "<init>", "()V", false));
        r5.add(new VarInsnNode(Opcodes.ASTORE, 5));
        r5.add(r5Use);
        r5.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/lang/Object", "java/util/function/BiFunction", redName
        }, 0, new Object[]{}));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new VarInsnNode(Opcodes.ILOAD, 1));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "ignoreCooldown", "Z"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new VarInsnNode(Opcodes.ILOAD, 2));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "ignoreDisabled", "Z"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "entity", "Lnet/minecraft/world/entity/LivingEntity;"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 4));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "delegate", "Ljava/util/function/BiFunction;"));
        r5.add(r5Try);
        r5.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 3));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new MethodInsnNode(Opcodes.INVOKESTATIC, esm.name, "reduceEquipment",
            "(Lnet/minecraft/world/entity/LivingEntity;Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;", false));
        r5.add(new VarInsnNode(Opcodes.ASTORE, 6));
        r5.add(r5End);
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new InsnNode(Opcodes.ACONST_NULL));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "entity", "Lnet/minecraft/world/entity/LivingEntity;"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new InsnNode(Opcodes.ACONST_NULL));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "delegate", "Ljava/util/function/BiFunction;"));
        r5.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$reducerPool", "Ljava/lang/ThreadLocal;"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 6));
        r5.add(new InsnNode(Opcodes.ARETURN));
        r5.add(r5Catch);
        r5.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/lang/Object", "java/util/function/BiFunction", redName
        }, 1, new Object[]{"java/lang/Throwable"}));
        r5.add(new VarInsnNode(Opcodes.ASTORE, 7));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new InsnNode(Opcodes.ACONST_NULL));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "entity", "Lnet/minecraft/world/entity/LivingEntity;"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new InsnNode(Opcodes.ACONST_NULL));
        r5.add(new FieldInsnNode(Opcodes.PUTFIELD, redName, "delegate", "Ljava/util/function/BiFunction;"));
        r5.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$reducerPool", "Ljava/lang/ThreadLocal;"));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 5));
        r5.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        r5.add(new VarInsnNode(Opcodes.ALOAD, 7));
        r5.add(new InsnNode(Opcodes.ATHROW));
        red5.tryCatchBlocks.add(new TryCatchBlockNode(r5Try, r5End, r5Catch, null));

        MethodNode red3 = findMethod(esm, "reduceEquipment",
            "(Lnet/minecraft/world/entity/LivingEntity;Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;");
        clearMethodBody(red3);
        InsnList r3 = red3.instructions;
        LabelNode r3Loop = new LabelNode();
        LabelNode r3Done = new LabelNode();
        r3.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r3.add(new JumpInsnNode(Opcodes.IFNULL, r3Done));
        r3.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$providers", pArrDesc));
        r3.add(new VarInsnNode(Opcodes.ASTORE, 3));
        r3.add(new InsnNode(Opcodes.ICONST_0));
        r3.add(new VarInsnNode(Opcodes.ISTORE, 4));
        r3.add(r3Loop);
        r3.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        r3.add(new VarInsnNode(Opcodes.ILOAD, 4));
        r3.add(new VarInsnNode(Opcodes.ALOAD, 3));
        r3.add(new InsnNode(Opcodes.ARRAYLENGTH));
        r3.add(new JumpInsnNode(Opcodes.IF_ICMPGE, r3Done));
        r3.add(new VarInsnNode(Opcodes.ALOAD, 3));
        r3.add(new VarInsnNode(Opcodes.ILOAD, 4));
        r3.add(new InsnNode(Opcodes.AALOAD));
        r3.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r3.add(new VarInsnNode(Opcodes.ALOAD, 1));
        r3.add(new VarInsnNode(Opcodes.ALOAD, 2));
        r3.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotProvider",
            "reduceEquipment", "(Lnet/minecraft/world/entity/LivingEntity;Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;", true));
        r3.add(new VarInsnNode(Opcodes.ASTORE, 1));
        r3.add(new IincInsnNode(4, 1));
        r3.add(new JumpInsnNode(Opcodes.GOTO, r3Loop));
        r3.add(r3Done);
        r3.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction"
        }, 0, new Object[]{}));
        r3.add(new VarInsnNode(Opcodes.ALOAD, 1));
        r3.add(new InsnNode(Opcodes.ARETURN));

        MethodNode tea = findMethod(esm, "tryEquipAccessory",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;)Z");
        clearMethodBody(tea);
        InsnList ti = tea.instructions;
        LabelNode tLoop = new LabelNode();
        LabelNode tNext = new LabelNode();
        LabelNode tFalse = new LabelNode();
        ti.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$providers", pArrDesc));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ti.add(tLoop);
        ti.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack", pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ti.add(new JumpInsnNode(Opcodes.IF_ICMPGE, tFalse));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ti.add(new InsnNode(Opcodes.AALOAD));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotProvider",
            "tryEquip", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;", true));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ti.add(new JumpInsnNode(Opcodes.IFEQ, tNext));
        ti.add(new InsnNode(Opcodes.ICONST_1));
        ti.add(new InsnNode(Opcodes.IRETURN));
        ti.add(tNext);
        ti.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack", pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ti.add(new IincInsnNode(3, 1));
        ti.add(new JumpInsnNode(Opcodes.GOTO, tLoop));
        ti.add(tFalse);
        ti.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack", pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new InsnNode(Opcodes.IRETURN));

        MethodNode tefu = findMethod(esm, "tryEquipFromUse",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;");
        clearMethodBody(tefu);
        InsnList ui = tefu.instructions;
        LabelNode uLoop = new LabelNode();
        LabelNode uNext = new LabelNode();
        LabelNode uDone = new LabelNode();
        ui.add(new FieldInsnNode(Opcodes.GETSTATIC, esm.name, "oalgo$providers", pArrDesc));
        ui.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ui.add(new InsnNode(Opcodes.ICONST_0));
        ui.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ui.add(uLoop);
        ui.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack",
            Opcodes.INTEGER, pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ui.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ui.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ui.add(new JumpInsnNode(Opcodes.IF_ICMPGE, uDone));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ui.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ui.add(new InsnNode(Opcodes.AALOAD));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ui.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ui.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotProvider",
            "tryEquip", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;", true));
        ui.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ui.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, uNext));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ui.add(new InsnNode(Opcodes.ARETURN));
        ui.add(uNext);
        ui.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack",
            Opcodes.INTEGER, pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ui.add(new IincInsnNode(4, 1));
        ui.add(new JumpInsnNode(Opcodes.GOTO, uLoop));
        ui.add(uDone);
        ui.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/item/ItemStack",
            Opcodes.INTEGER, pArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ui.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ui.add(new InsnNode(Opcodes.ARETURN));

        writeAndVerify(esm, outDir.resolve("artifacts/equipment/EquipmentSlotManager.class"));
    }

    static void patchCuriosSlotProvider(Path inDir, Path outDir, String cicName, String invName,
                                        String cshName, String csrName, String icshDesc, String csrDesc, String idshDesc) throws Exception {
        ClassNode csp = readClass(inDir.resolve("artifacts/neoforge/integration/curios/CuriosSlotProvider.class"));
        MethodNode mn = findMethod(csp, "reduceEquipment",
            "(Lnet/minecraft/world/entity/LivingEntity;Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;");
        clearMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lOtherInv = new LabelNode();
        LabelNode lHLoop = new LabelNode();
        LabelNode lHNext = new LabelNode();
        LabelNode lFallbackSh = new LabelNode();
        LabelNode lFastLoop = new LabelNode();
        LabelNode lFastNext = new LabelNode();
        LabelNode lFbLoop = new LabelNode();
        LabelNode lFbNext = new LabelNode();
        LabelNode lOtherLoop = new LabelNode();
        LabelNode lOtherInner = new LabelNode();
        LabelNode lOtherNext = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosApi",
            "getCuriosInventoryOrNull",
            "(Lnet/minecraft/world/entity/LivingEntity;)Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;",
            false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, cicName));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOtherInv));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cicName));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cicName, "oalgo$getInventory", "()L" + invName + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, invName, "oalgo$getHandlers", "()[" + icshDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(lHLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, cshName));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallbackSh));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cshName));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cshName, "oalgo$fastStacks", "()" + csrDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, csrName, "oalgo$rawSize", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lFastLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", csrName, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, csrName, "oalgo$rawGet", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFastNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "artifacts/neoforge/integration/curios/CuriosSlotProvider$SlotAccess"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "artifacts/neoforge/integration/curios/CuriosSlotProvider$SlotAccess", "<init>",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Ltop/theillusivec4/curios/api/type/inventory/ICurioStacksHandler;I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction",
            "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lFastNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", csrName, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFastLoop));

        il.add(lFallbackSh);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getStacks", "()" + idshDesc, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getSlots", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lFbLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFbNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "artifacts/neoforge/integration/curios/CuriosSlotProvider$SlotAccess"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "artifacts/neoforge/integration/curios/CuriosSlotProvider$SlotAccess", "<init>",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Ltop/theillusivec4/curios/api/type/inventory/ICurioStacksHandler;I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction",
            "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lFbNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFbLoop));

        il.add(lHNext);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "[" + icshDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHLoop));

        il.add(lOtherInv);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "getCurios", "()Ljava/util/Map;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lOtherLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "java/util/Iterator"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getStacks", "()" + idshDesc, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getSlots", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(lOtherInner);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "java/util/Iterator", Opcodes.TOP,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOtherLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOtherNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "artifacts/neoforge/integration/curios/CuriosSlotProvider$SlotAccess"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "artifacts/neoforge/integration/curios/CuriosSlotProvider$SlotAccess", "<init>",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Ltop/theillusivec4/curios/api/type/inventory/ICurioStacksHandler;I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction",
            "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lOtherNext);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "java/util/Iterator", Opcodes.TOP,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
            "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lOtherInner));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            csp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        writeAndVerify(csp, outDir.resolve("artifacts/neoforge/integration/curios/CuriosSlotProvider.class"));
    }

    static void patchArmorSlotProvider(Path inDir, Path outDir) throws Exception {
        ClassNode asp = readClass(inDir.resolve("artifacts/integration/minecraft/ArmorSlotProvider.class"));
        String esArrDesc = "[Lnet/minecraft/world/entity/EquipmentSlot;";
        asp.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$nonHandSlots", esArrDesc, null, null));

        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        InsnList ci = clinit.instructions;
        LabelNode cLoop = new LabelNode();
        LabelNode cNext = new LabelNode();
        LabelNode cEnd = new LabelNode();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "VALUES", "Ljava/util/List;"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ci.add(cLoop);
        ci.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, cEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/EquipmentSlot"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EquipmentSlotGroup", "HAND", "Lnet/minecraft/world/entity/EquipmentSlotGroup;"));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EquipmentSlotGroup", "test",
            "(Lnet/minecraft/world/entity/EquipmentSlot;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, cNext));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ci.add(new InsnNode(Opcodes.POP));
        ci.add(cNext);
        ci.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        ci.add(new JumpInsnNode(Opcodes.GOTO, cLoop));
        ci.add(cEnd);
        ci.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/entity/EquipmentSlot"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, esArrDesc));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, asp.name, "oalgo$nonHandSlots", esArrDesc));
        ci.add(new InsnNode(Opcodes.RETURN));
        asp.methods.add(clinit);

        MethodNode mn = findMethod(asp, "reduceEquipment",
            "(Lnet/minecraft/world/entity/LivingEntity;Ljava/lang/Object;Ljava/util/function/BiFunction;)Ljava/lang/Object;");
        clearMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode aLoop = new LabelNode();
        LabelNode aNext = new LabelNode();
        LabelNode aDone = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, asp.name, "oalgo$nonHandSlots", esArrDesc));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(aLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            asp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            esArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, aDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getItemBySlot",
            "(Lnet/minecraft/world/entity/EquipmentSlot;)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, aNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "artifacts/integration/minecraft/ArmorSlotProvider$SlotAccess"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "artifacts/integration/minecraft/ArmorSlotProvider$SlotAccess", "<init>",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/EquipmentSlot;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction",
            "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(aNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            asp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction",
            esArrDesc, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, aLoop));
        il.add(aDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            asp.name, "net/minecraft/world/entity/LivingEntity", "java/lang/Object", "java/util/function/BiFunction"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        writeAndVerify(asp, outDir.resolve("artifacts/integration/minecraft/ArmorSlotProvider.class"));
    }

    static void patchCuriosWave1(ClassNode ce, Path outDir) throws Exception {
        String col = "top/theillusivec4/curios/common/OalgoSlotModCollector";
        verifyGenerated(generateSlotModCollector(), outDir.resolve(col + ".class"));

        // 4a. lambda$livingEquipmentChange$0: lazy HashMultimap + non-empty guard on BOTH from and to
        MethodNode lec = findMethod(
            ce,
            "lambda$livingEquipmentChange$0",
            "(Lnet/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent;Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;)V"
        );
        clearMethodBody(lec);
        InsnList li = lec.instructions;
        LabelNode lCheckTo = new LabelNode();
        LabelNode lDone = new LabelNode();
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent", "getFrom", "()Lnet/minecraft/world/item/ItemStack;", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 2));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent", "getTo", "()Lnet/minecraft/world/item/ItemStack;", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 3));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent", "getSlot", "()Lnet/minecraft/world/entity/EquipmentSlot;", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // from
        li.add(new VarInsnNode(Opcodes.ALOAD, 2));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        li.add(new JumpInsnNode(Opcodes.IFNE, lCheckTo));
        li.add(new TypeInsnNode(Opcodes.NEW, col));
        li.add(new InsnNode(Opcodes.DUP));
        li.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, col, "<init>", "()V", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 5));
        li.add(new VarInsnNode(Opcodes.ALOAD, 2));
        li.add(new VarInsnNode(Opcodes.ALOAD, 4));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "forEachModifier",
            "(Lnet/minecraft/world/entity/EquipmentSlot;Ljava/util/function/BiConsumer;)V", false));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new FieldInsnNode(Opcodes.GETFIELD, col, "map", "Lcom/google/common/collect/HashMultimap;"));
        li.add(new JumpInsnNode(Opcodes.IFNULL, lCheckTo));
        li.add(new VarInsnNode(Opcodes.ALOAD, 1));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new FieldInsnNode(Opcodes.GETFIELD, col, "map", "Lcom/google/common/collect/HashMultimap;"));
        li.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler",
            "removeSlotModifiers", "(Lcom/google/common/collect/Multimap;)V", true));

        // to
        li.add(lCheckTo);
        li.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/EquipmentSlot"
        }, 0, new Object[]{}));
        li.add(new VarInsnNode(Opcodes.ALOAD, 3));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        li.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        li.add(new TypeInsnNode(Opcodes.NEW, col));
        li.add(new InsnNode(Opcodes.DUP));
        li.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, col, "<init>", "()V", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 5));
        li.add(new VarInsnNode(Opcodes.ALOAD, 3));
        li.add(new VarInsnNode(Opcodes.ALOAD, 4));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "forEachModifier",
            "(Lnet/minecraft/world/entity/EquipmentSlot;Ljava/util/function/BiConsumer;)V", false));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new FieldInsnNode(Opcodes.GETFIELD, col, "map", "Lcom/google/common/collect/HashMultimap;"));
        li.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        li.add(new VarInsnNode(Opcodes.ALOAD, 1));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new FieldInsnNode(Opcodes.GETFIELD, col, "map", "Lcom/google/common/collect/HashMultimap;"));
        li.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler",
            "addTransientSlotModifiers", "(Lcom/google/common/collect/Multimap;)V", true));

        li.add(lDone);
        li.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent",
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/EquipmentSlot"
        }, 0, new Object[]{}));
        li.add(new InsnNode(Opcodes.RETURN));

        // 4b. entityConstructing: getCuriosInventoryOrNull + null check (zero Optional/lambda alloc per mob spawn)
        MethodNode ec = findMethod(
            ce,
            "entityConstructing",
            "(Lnet/neoforged/neoforge/event/entity/EntityEvent$EntityConstructing;)V"
        );
        clearMethodBody(ec);
        InsnList ei = ec.instructions;
        LabelNode eDone = new LabelNode();
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/EntityEvent$EntityConstructing",
            "getEntity", "()Lnet/minecraft/world/entity/Entity;", false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        ei.add(new JumpInsnNode(Opcodes.IFEQ, eDone));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
        ei.add(new JumpInsnNode(Opcodes.IFNE, eDone));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosApi",
            "getCuriosInventoryOrNull",
            "(Lnet/minecraft/world/entity/LivingEntity;)Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;",
            false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new JumpInsnNode(Opcodes.IFNULL, eDone));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler",
            "reset", "()V", true));
        ei.add(eDone);
        ei.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            ce.name, "net/neoforged/neoforge/event/entity/EntityEvent$EntityConstructing",
            "net/minecraft/world/entity/Entity"
        }, 0, new Object[]{}));
        ei.add(new InsnNode(Opcodes.RETURN));

        addMarker(ce);
        writeAndVerify(ce, outDir.resolve("top/theillusivec4/curios/common/CuriosCommonEvents.class"));
    }
}
"""

EXTRACT_MAP: dict[str, tuple[str, list[str]]] = {
    AU_JAR: (
        "au",
        [
            "com/almostreliable/unified/compat/viewer/CRTLookup.class",
            "com/almostreliable/unified/compat/viewer/AlmostJEI.class",
            "com/almostreliable/unified/AlmostUnifiedCommon.class",
            "com/almostreliable/unified/core/TagReloadHandler.class",
        ],
    ),
    JEI_JAR: (
        "jei",
        [
            "mezz/jei/library/load/registration/AdvancedRegistration.class",
            "jeresources/util/LootTableHelper.class",
            "jeresources/compatibility/Compatibility.class",
            "mezz/jei/neoforge/platform/ItemStackHelper.class",
            "mezz/jei/library/plugins/vanilla/cooking/fuel/FuelRecipeMaker.class",
            "mezz/jei/library/plugins/vanilla/VanillaPlugin.class",
            "mezz/jei/gui/ingredients/IngredientFilter.class",
        ],
    ),
    KJS_JAR: (
        "kjs",
        [
            "dev/latvian/mods/kubejs/registry/RegistryType$Scanner.class",
            "dev/latvian/mods/kubejs/integration/jei/KubeJSJEIPlugin.class",
            "dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class",
        ],
    ),
    CURIOS_JAR: (
        "curios",
        [
            "top/theillusivec4/curios/common/CuriosCommonEvents.class",
            "top/theillusivec4/curios/common/capability/CurioInventory.class",
            "top/theillusivec4/curios/common/capability/CurioInventoryCapability.class",
            "top/theillusivec4/curios/common/capability/CombinedCuriosResourceHandler.class",
            "top/theillusivec4/curios/api/common/inventory/CuriosResourceHandler.class",
            "top/theillusivec4/curios/common/inventory/CurioStacksHandler.class",
            "top/theillusivec4/curios/common/inventory/CuriosStacksResourceHandler.class",
            "artifacts/equipment/EquipmentSlotManager.class",
            "artifacts/neoforge/integration/curios/CuriosSlotProvider.class",
            "artifacts/integration/minecraft/ArmorSlotProvider.class",
        ],
    ),
}


def strip_png_metadata(data: bytes) -> tuple[bytes, int]:
    """Losslessly drop non-pixel metadata chunks from a PNG, keeping IHDR/PLTE/tRNS/IDAT/IEND verbatim."""
    if len(data) < 8 or data[:8] != PNG_SIG:
        return data, 0
    pos = 8
    out = bytearray(PNG_SIG)
    removed = 0
    saw_iend = False
    while pos + 12 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        end = pos + 12 + length
        if end > len(data):
            return data, 0  # malformed, leave untouched
        raw_chunk = data[pos:end]
        if ctype in DROP_PNG_CHUNKS:
            removed += len(raw_chunk)
        else:
            out.extend(raw_chunk)
        if ctype == b"IEND":
            saw_iend = True
            if end != len(data):
                return data, 0
            break
        pos = end
    if not saw_iend or removed == 0:
        return data, 0
    return bytes(out), removed


def strip_manifest_digests(raw: bytes) -> bytes:
    """Remove per-entry digest sections from META-INF/MANIFEST.MF after modifying JAR entries."""
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    parts = text.split("\n\n")
    kept = []
    for idx, section in enumerate(parts):
        if idx == 0:
            kept.append(section.strip("\n"))
        else:
            lines = [ln for ln in section.split("\n") if ln.strip()]
            if any(re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest\s*:", ln, re.I) for ln in lines):
                continue
            if lines:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")


def check_jar(jar_path: Path) -> bool:
    name = jar_path.name
    if not jar_path.is_file():
        return False
    if name == FTB_JAR:
        with zipfile.ZipFile(jar_path, "r") as zf:
            for fn in zf.namelist():
                if fn.lower().endswith(".png"):
                    _, removed = strip_png_metadata(zf.read(fn))
                    if removed > 0:
                        return False
        return True
    marker_cls = MARKED_CLASSES.get(name)
    if not marker_cls:
        return True
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if marker_cls not in names or MARKER_BYTES not in zf.read(marker_cls):
            return False
        if name == CURIOS_JAR:
            if CURIOS_W2_MARKER_CLS not in names or W2_MARKER_BYTES not in zf.read(CURIOS_W2_MARKER_CLS):
                return False
        return True


def rewrite_jar_with_replacements(jar_path: Path, replacements: dict[str, bytes]) -> int:
    """Atomically rewrite jar_path with replacements, stripping signatures/digests and preserving ZIP_STORED JiJ."""
    if not replacements:
        return 0
    tmp_path = jar_path.with_name(jar_path.name + ".opt10_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written = 0
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn):
                    continue
                if fn in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                if fn == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                is_jij = fn.lower().startswith("meta-inf/jarjar/") and fn.lower().endswith(".jar")
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or is_jij:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
                written += 1
            for fn, data in sorted(replacements.items()):
                if fn in seen:
                    continue
                out_info = zipfile.ZipInfo(fn)
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
                written += 1
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        return written
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_helpers(tdir: Path, javac: str, asm_cp: str) -> Path:
    patcher_src = tdir / "PatchOpt10.java"
    patcher_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "--release", "21", "-cp", asm_cp, "-d", str(tdir), str(patcher_src)], check=True)

    helper_dir = tdir / "kjs_helper_src" / "dev" / "latvian" / "mods" / "kubejs" / "registry"
    helper_dir.mkdir(parents=True, exist_ok=True)
    helper_out = tdir / "kjs_helper_out"
    helper_out.mkdir(parents=True, exist_ok=True)
    helper_src = helper_dir / "OalgoStackScanHelper.java"
    helper_src.write_text(OALGO_STACK_SCAN_HELPER_JAVA, encoding="utf-8")
    subprocess.run([javac, "--release", "25", "-d", str(helper_out), str(helper_src)], check=True)
    return helper_out / "dev" / "latvian" / "mods" / "kubejs" / "registry" / "OalgoStackScanHelper.class"


def apply_jar(jar_path: Path, tdir: Path, java: str, asm_cp: str, kjs_helper_cls: Path) -> str:
    name = jar_path.name
    if check_jar(jar_path):
        return "ALREADY_APPLIED"

    if name == FTB_JAR:
        repl: dict[str, bytes] = {}
        total_saved = 0
        count = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for fn in zf.namelist():
                if fn.lower().endswith(".png"):
                    orig = zf.read(fn)
                    stripped, saved = strip_png_metadata(orig)
                    if saved > 0:
                        repl[fn] = stripped
                        total_saved += saved
                        count += 1
        if not repl:
            return "ALREADY_APPLIED"
        rewrite_jar_with_replacements(jar_path, repl)
        return f"PATCHED (stripped {count} PNGs, -{total_saved:,} B metadata)"

    spec = EXTRACT_MAP.get(name)
    if spec is None:
        return "SKIPPED"
    mode, rel_classes = spec
    in_dir = tdir / f"in_{mode}"
    out_dir = tdir / f"out_{mode}"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in rel_classes:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    subprocess.run(
        [java, "-Xverify:all", "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchOpt10", mode, str(in_dir), str(out_dir)],
        check=True,
    )

    repl = {}
    for cls_file in sorted(out_dir.rglob("*.class")):
        rel = cls_file.relative_to(out_dir).as_posix()
        repl[rel] = cls_file.read_bytes()
    if mode == "kjs":
        repl["dev/latvian/mods/kubejs/registry/OalgoStackScanHelper.class"] = kjs_helper_cls.read_bytes()

    rewrite_jar_with_replacements(jar_path, repl)
    return f"PATCHED ({len(repl)} classes)"


def resolve_targets(paths: list[str], mods_dir: str | None) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    candidates = ([mods_dir] if mods_dir else []) + paths
    for raw in candidates:
        p = Path(raw)
        if p.is_dir():
            for name in ALL_TARGETS:
                jp = p / name
                if jp.is_file() and jp.resolve() not in seen:
                    seen.add(jp.resolve())
                    found.append(jp)
        elif p.is_file() and p.name in ALL_TARGETS:
            if p.resolve() not in seen:
                seen.add(p.resolve())
                found.append(p)
        elif p.is_file():
            raise ValueError(f"Unsupported JAR for Slice 10 patcher: {p.name}")
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Slice 10 OW2 ASM + lossless PNG optimizer (MC 26.4 / Java 25).")
    parser.add_argument("--mods", metavar="DIR", help="Mods directory containing Slice 10 JARs")
    parser.add_argument("--check", nargs="*", metavar="PATH", help="Check status (exit 0 iff all target JARs patched)")
    parser.add_argument("--apply", nargs="*", metavar="PATH", help="Apply patches idempotently")
    parser.add_argument("--asm-dir", metavar="DIR", help="Override OW2 ASM 9 folder")
    args = parser.parse_args()

    if (args.check is None) == (args.apply is None):
        parser.error("Specify exactly one of --check or --apply")

    is_check = args.check is not None
    raw_paths = args.check if is_check else args.apply
    targets = resolve_targets(raw_paths or [], args.mods)
    if not targets:
        print("ERROR: no matching Slice 10 JARs found", file=sys.stderr)
        return 2

    if is_check:
        all_ok = True
        for jp in targets:
            ok = check_jar(jp)
            print(f"CHECK {jp.name}: {'APPLIED' if ok else 'MISSING'}")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    javac, java = find_java_tools()
    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    print(f"Using ASM jars: {[j.name for j in asm_jars]}")

    with tempfile.TemporaryDirectory(prefix="oalgo_opt10_") as td:
        tdir = Path(td)
        need_java = any(j.name in EXTRACT_MAP and not check_jar(j) for j in targets)
        kjs_helper_cls = compile_helpers(tdir, javac, asm_cp) if need_java else tdir / "unused"
        for jp in targets:
            status = apply_jar(jp, tdir, java, asm_cp, kjs_helper_cls)
            print(f"APPLY {jp.name}: {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
