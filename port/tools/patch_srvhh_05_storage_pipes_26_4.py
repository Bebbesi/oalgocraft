#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Storage, Pipes, Logistics &
Power Network suites (MC 26.4 / NeoForge 26.4.0.32-beta).

Confirmed bytecode fixes (6 JARs, 75 classes, 142 targeted fixes):

1. `Storage-Addons-Suite-26.4.jar` (9 classes, 20 nested-transaction fixes):
   - `com/tom/storagemod/inventory/InventoryChangeTracker` (2x `Transaction.open(null)`)
   - `de/maxhenkel/pipez/blocks/tileentity/types/EnergyPipeType` (3x `Transaction.open(null)`)
   - `me/desht/modularrouters/block/tile/ModularRouterBlockEntity` (3x `Transaction.openRoot()`)
   - `me/desht/modularrouters/logic/compiled/CompiledFluidModule` (4x `Transaction.openRoot()`)
   - `me/desht/modularrouters/logic/compiled/CompiledModule` (2x `Transaction.openRoot()`)
   - `me/desht/modularrouters/logic/compiled/CompiledPlayerModule` (1x `Transaction.openRoot()`)
   - `me/desht/modularrouters/logic/compiled/CompiledVacuumModule` (2x `Transaction.openRoot()`)
   - `me/desht/modularrouters/logic/compiled/CompiledVoidModule` (1x `Transaction.openRoot()`)
   - `me/desht/modularrouters/util/InventoryUtils` (2x `Transaction.openRoot()`)
   Replaces `Transaction.openRoot()` / `Transaction.open(null)` with
   `Transaction.open(Transaction.getCurrentOpenedTransaction())` to prevent
   `IllegalStateException` crashes whenever a pipe/router/storage transfer runs
   inside an already-open NeoForge 26.4 transaction.

2. `StorageNetwork-Suite-26.4.jar` (1 class):
   - `com/lothrazar/library/data/ShapeCache.<clinit>`:
     Replaces unsynchronized static `HashMap<BlockState, VoxelShape>` with
     `ConcurrentHashMap` to eliminate cross-thread `computeIfAbsent` CME and
     corruption between server collision/raycast reads and client meshing threads.

3. `Sophisticated-Suite-26.4.jar` (38 classes, 81 nested-transaction fixes):
   - Replaces all 81 `Transaction.openRoot()` call sites across
     `sophisticatedcore`, `sophisticatedbackpacks`, `sophisticatedstorage`, and
     `sophisticatedbackpackscreateintegration` (including all 16 transfer helpers
     in `InventoryHelper`) with
     `Transaction.open(Transaction.getCurrentOpenedTransaction())`.

4. `Titanium-Suite-26.4.jar` (17 classes, 18 fixes):
   - `com/buuz135/industrial/proxy/network/ConveyorButtonInteractMessage`:
     Guards `level.getBlockEntity(this.pos)` in `lambda$handleServerMessage$0`
     with `player != null`, `level != null`, `pos != null`, `level.isLoaded(pos)`,
     and `player.distanceToSqr(pos.x+0.5, pos.y+0.5, pos.z+0.5) <= 64.0`
     (fixes remote chunk-load DoS and missing reach check).
   - `com/buuz135/industrial/proxy/network/TransporterButtonInteractMessage`:
     Same `isLoaded(pos)` + `distanceToSqr <= 64.0` guard before
     `level.getBlockEntity(this.pos)`.
   - `com/buuz135/industrial/utils/CraftingUtils.<clinit>`:
     Wraps static `WeakHashMap` `recipesBySize` in
     `Collections.synchronizedMap(...)` to prevent cross-thread CME/corruption
     between client recipe/JEI queries and the integrated server thread.
   - `com/buuz135/functionalstorage/block/EnderDrawerBlock.lambda$getFrequencyDisplay$2`:
     Replaces `Math.abs(String.hashCode())` with `String.hashCode() & 0x7FFFFFFF`
     so a hash of `Integer.MIN_VALUE` cannot produce a negative list index
     (`IndexOutOfBoundsException`).
   - 14x `Transaction.openRoot()` -> `Transaction.open(Transaction.getCurrentOpenedTransaction())`
     across 13 classes (`GenerateFluidBehavior`, `GenerateItemBehavior`,
     `FluidDrawerTile`, `AnimalRancherTile`, `EnchantmentApplicatorTile`,
     `InfinityChargerTile`, `ConveyorExtractionUpgrade`, `TransporterWorldType`,
     `NumberUtils`, `CreativeFEGeneratorTile`, `TwentyFourTestTile`,
     `TankScreenAddon`, `TankInteractionBundle`).

5. `FluxNetworks-26.4-8.1.0-SNAPSHOT.jar` (2 classes, 9 nested-transaction fixes):
   - `sonar/fluxnetworks/common/integration/energy/ForgeEnergyConnector` (8 hot-path calls)
   - `sonar/fluxnetworks/common/device/OalgoWirelessAccess` (1 call)
   Preserves all 61 `ZIP_STORED` entries verbatim.

6. `ExtremeReactors-Suite-26.4.jar` (8 classes, 13 nested-transaction fixes):
   - `it/zerono/mods/zerocore/lib/fluid/FluidHelper` (4 calls)
   - `it/zerono/mods/zerocore/lib/item/ItemHelper` (3 calls)
   - `it/zerono/mods/extremereactors/gamecontent/multiblock/fluidizer/MultiblockFluidizer` (1)
   - `it/zerono/mods/extremereactors/gamecontent/multiblock/reprocessor/MultiblockReprocessor` (1)
   - `it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorSolidAccessPortEntity` (1)
   - `it/zerono/mods/zerocore/base/multiblock/part/io/power/charging/ChargingPortHandlerForgeEnergy` (1)
   - `it/zerono/mods/zerocore/lib/item/inventory/container/slot/type/SlotGeneric` (1)
   - `it/zerono/mods/zerocore/lib/recipe/ingredient/RecipeIngredientSourceWrapper$3` (1)

Uses OW2 ASM 9.x with `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`
(zero `COMPUTE_FRAMES`), explicit `F_NEW` frames, non-reflective
`CheckClassAdapter`, `BasicVerifier`, and atomic ZIP rewriting preserving
`ZIP_STORED` entries.

Usage:
  py -B port/tools/patch_srvhh_05_storage_pipes_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  py -B port/tools/patch_srvhh_05_storage_pipes_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TX_JARS = {
    "Storage-Addons-Suite-26.4.jar",
    "Sophisticated-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
    "ExtremeReactors-Suite-26.4.jar",
}

SPECIAL_TARGETS: dict[str, tuple[str, ...]] = {
    "StorageNetwork-Suite-26.4.jar": (
        "com/lothrazar/library/data/ShapeCache.class",
    ),
    "Titanium-Suite-26.4.jar": (
        "com/buuz135/industrial/proxy/network/ConveyorButtonInteractMessage.class",
        "com/buuz135/industrial/proxy/network/TransporterButtonInteractMessage.class",
        "com/buuz135/industrial/utils/CraftingUtils.class",
        "com/buuz135/functionalstorage/block/EnderDrawerBlock.class",
    ),
}

ALL_TARGET_JARS = tuple(sorted(TX_JARS | set(SPECIAL_TARGETS)))

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class Srvhh05StoragePipesPatcher {
    private static final String TX_OWNER = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;";
    private static final String TX_DESC = "Lnet/neoforged/neoforge/transfer/transaction/Transaction;";
    private static final String OPEN_ROOT_DESC = "()" + TX_DESC;
    private static final String OPEN_DESC = "(" + TX_CTX + ")" + TX_DESC;
    private static final String CURRENT_TX_DESC = "()" + TX_CTX;

    private static final String PAYLOAD_CTX_OWNER = "net/neoforged/neoforge/network/handling/IPayloadContext";
    private static final String PAYLOAD_CTX_DESC = "L" + PAYLOAD_CTX_OWNER + ";";
    private static final String PLAYER_OWNER = "net/minecraft/world/entity/player/Player";
    private static final String LEVEL_OWNER = "net/minecraft/world/level/Level";
    private static final String BLOCKPOS_OWNER = "net/minecraft/core/BlockPos";
    private static final String BLOCKPOS_DESC = "L" + BLOCKPOS_OWNER + ";";
    private static final String HELPER_NAME = "oalgo$canInteract";
    private static final String HELPER_DESC = "(" + PAYLOAD_CTX_DESC + BLOCKPOS_DESC + ")Z";

    private static final Set<String> CLOSE_HOOKS = Set.of(
        "onClose", "releaseSnapshot", "revertToSnapshot", "onRootCommit"
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: Srvhh05StoragePipesPatcher <jarName> <inJar> <outDir>");
            System.exit(2);
        }
        String jarName = args[0];
        Path inJar = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        boolean doTx = Boolean.parseBoolean(System.getProperty("srvhh05.tx", "false"));
        List<String> specialList = new ArrayList<>();
        String specialProp = System.getProperty("srvhh05.special", "");
        if (!specialProp.isEmpty()) {
            for (String s : specialProp.split(",")) {
                if (!s.isEmpty()) specialList.add(s);
            }
        }
        Set<String> specialSet = new HashSet<>(specialList);

        int changedClasses = 0;
        int totalFixes = 0;
        List<String> manifest = new ArrayList<>();

        try (ZipFile zf = new ZipFile(inJar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
                boolean isSpecial = specialSet.contains(name);
                if (!doTx && !isSpecial) continue;

                byte[] original;
                try (InputStream is = zf.getInputStream(ze)) {
                    original = is.readAllBytes();
                }

                // Fast byte pre-filter for TX-only scan so we don't parse unrelated classes unnecessarily
                if (!isSpecial && !containsAscii(original, "Transaction")) continue;

                ClassNode cn = new ClassNode(Opcodes.ASM9);
                new ClassReader(original).accept(cn, ClassReader.EXPAND_FRAMES);

                int fixes = 0;
                List<String> notes = new ArrayList<>();

                if (doTx) {
                    int txFixes = patchTransactions(cn);
                    if (txFixes > 0) {
                        fixes += txFixes;
                        notes.add("tx=" + txFixes);
                    }
                }

                if (isSpecial) {
                    if (name.equals("com/lothrazar/library/data/ShapeCache.class")) {
                        int n = patchShapeCache(cn);
                        if (n > 0) { fixes += n; notes.add("shapeCache=" + n); }
                    } else if (name.equals("com/buuz135/industrial/utils/CraftingUtils.class")) {
                        int n = patchCraftingUtils(cn);
                        if (n > 0) { fixes += n; notes.add("craftingUtils=" + n); }
                    } else if (name.equals("com/buuz135/functionalstorage/block/EnderDrawerBlock.class")) {
                        int n = patchEnderDrawerBlock(cn);
                        if (n > 0) { fixes += n; notes.add("enderDrawerHash=" + n); }
                    } else if (name.equals("com/buuz135/industrial/proxy/network/ConveyorButtonInteractMessage.class")
                            || name.equals("com/buuz135/industrial/proxy/network/TransporterButtonInteractMessage.class")) {
                        int n = patchButtonInteractMessage(cn);
                        if (n > 0) { fixes += n; notes.add("interactGuard=" + n); }
                    }
                }

                if (fixes > 0) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] patched = cw.toByteArray();
                    verifyClass(name, patched);

                    Path outPath = outDir.resolve(name);
                    Files.createDirectories(outPath.getParent());
                    Files.write(outPath, patched);
                    manifest.add(name);
                    changedClasses++;
                    totalFixes += fixes;
                    System.out.println("  PATCH " + jarName + " :: " + name + " (" + String.join(", ", notes) + ")");
                }
            }
        }

        Files.write(outDir.resolve("_manifest.txt"), manifest);
        System.out.println("SUMMARY|" + jarName + "|classes=" + changedClasses + "|fixes=" + totalFixes);
    }

    private static boolean containsAscii(byte[] data, String needle) {
        byte[] pat = needle.getBytes(java.nio.charset.StandardCharsets.ISO_8859_1);
        outer:
        for (int i = 0; i <= data.length - pat.length; i++) {
            for (int j = 0; j < pat.length; j++) {
                if (data[i + j] != pat[j]) continue outer;
            }
            return true;
        }
        return false;
    }

    private static boolean isMeta(AbstractInsnNode insn) {
        return insn instanceof LineNumberNode || insn instanceof FrameNode;
    }

    private static int patchTransactions(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (CLOSE_HOOKS.contains(mn.name)) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            AbstractInsnNode[] insns = mn.instructions.toArray();
            for (int i = 0; i < insns.length; i++) {
                AbstractInsnNode insn = insns[i];
                if (!(insn instanceof MethodInsnNode min)) continue;
                if (min.getOpcode() != Opcodes.INVOKESTATIC || !TX_OWNER.equals(min.owner)) continue;

                if ("openRoot".equals(min.name) && OPEN_ROOT_DESC.equals(min.desc)) {
                    mn.instructions.insertBefore(min, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, TX_OWNER, "getCurrentOpenedTransaction", CURRENT_TX_DESC, false
                    ));
                    mn.instructions.set(min, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, TX_OWNER, "open", OPEN_DESC, false
                    ));
                    count++;
                } else if ("open".equals(min.name) && OPEN_DESC.equals(min.desc)) {
                    int p = i - 1;
                    while (p >= 0 && isMeta(insns[p])) p--;
                    if (p >= 0 && insns[p].getOpcode() == Opcodes.ACONST_NULL) {
                        mn.instructions.set(insns[p], new MethodInsnNode(
                            Opcodes.INVOKESTATIC, TX_OWNER, "getCurrentOpenedTransaction", CURRENT_TX_DESC, false
                        ));
                        count++;
                    }
                }
            }
        }
        return count;
    }

    private static int patchShapeCache(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"<clinit>".equals(mn.name)) continue;
            AbstractInsnNode[] insns = mn.instructions.toArray();
            for (int i = 0; i + 2 < insns.length; i++) {
                if (insns[i] instanceof TypeInsnNode tin
                        && tin.getOpcode() == Opcodes.NEW
                        && "java/util/HashMap".equals(tin.desc)) {
                    // Find matching DUP and INVOKESPECIAL HashMap.<init>()V
                    int j = i + 1;
                    while (j < insns.length && isMeta(insns[j])) j++;
                    if (j >= insns.length || insns[j].getOpcode() != Opcodes.DUP) continue;
                    int k = j + 1;
                    while (k < insns.length && isMeta(insns[k])) k++;
                    if (k >= insns.length || !(insns[k] instanceof MethodInsnNode min)) continue;
                    if (min.getOpcode() != Opcodes.INVOKESPECIAL
                            || !"java/util/HashMap".equals(min.owner)
                            || !"<init>".equals(min.name)
                            || !"()V".equals(min.desc)) continue;
                    int m = k + 1;
                    while (m < insns.length && isMeta(insns[m])) m++;
                    if (m >= insns.length || !(insns[m] instanceof FieldInsnNode fin)) continue;
                    if (fin.getOpcode() != Opcodes.PUTSTATIC || !"CACHE".equals(fin.name)) continue;

                    tin.desc = "java/util/concurrent/ConcurrentHashMap";
                    min.owner = "java/util/concurrent/ConcurrentHashMap";
                    return 1;
                }
            }
        }
        return 0;
    }

    private static int patchCraftingUtils(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"<clinit>".equals(mn.name)) continue;
            AbstractInsnNode[] insns = mn.instructions.toArray();
            for (int i = 0; i < insns.length; i++) {
                if (insns[i] instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.PUTSTATIC
                        && "recipesBySize".equals(fin.name)
                        && "Ljava/util/Map;".equals(fin.desc)) {
                    int p = i - 1;
                    while (p >= 0 && isMeta(insns[p])) p--;
                    if (p >= 0 && insns[p] instanceof MethodInsnNode prev
                            && "java/util/Collections".equals(prev.owner)
                            && "synchronizedMap".equals(prev.name)) {
                        return 0; // already patched
                    }
                    mn.instructions.insertBefore(fin, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "java/util/Collections",
                        "synchronizedMap",
                        "(Ljava/util/Map;)Ljava/util/Map;",
                        false
                    ));
                    return 1;
                }
            }
        }
        return 0;
    }

    private static int patchEnderDrawerBlock(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"lambda$getFrequencyDisplay$2".equals(mn.name)) continue;
            AbstractInsnNode[] insns = mn.instructions.toArray();
            for (int i = 0; i < insns.length; i++) {
                if (insns[i] instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/lang/Math".equals(min.owner)
                        && "abs".equals(min.name)
                        && "(I)I".equals(min.desc)) {
                    int p = i - 1;
                    while (p >= 0 && isMeta(insns[p])) p--;
                    if (p >= 0 && insns[p] instanceof MethodInsnNode prev
                            && "hashCode".equals(prev.name)
                            && "()I".equals(prev.desc)) {
                        mn.instructions.insertBefore(min, new LdcInsnNode(Integer.valueOf(0x7FFFFFFF)));
                        mn.instructions.set(min, new InsnNode(Opcodes.IAND));
                        return 1;
                    }
                }
            }
        }
        return 0;
    }

    private static int patchButtonInteractMessage(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                return 0; // already patched
            }
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("lambda$handleServerMessage$0".equals(mn.name)
                    && ("(" + PAYLOAD_CTX_DESC + ")V").equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing lambda$handleServerMessage$0 in " + cn.name);
        }

        // Verify field `pos:Lnet/minecraft/core/BlockPos;` exists
        boolean hasPos = false;
        for (FieldNode fn : cn.fields) {
            if ("pos".equals(fn.name) && BLOCKPOS_DESC.equals(fn.desc)) {
                hasPos = true;
                break;
            }
        }
        if (!hasPos) {
            throw new IllegalStateException("Missing pos field in " + cn.name);
        }

        // Add helper: private static boolean oalgo$canInteract(IPayloadContext ctx, BlockPos pos)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        InsnList h = helper.instructions;
        LabelNode fail = new LabelNode();
        Object[] locals2 = new Object[] { PAYLOAD_CTX_OWNER, BLOCKPOS_OWNER };
        Object[] locals3 = new Object[] { PAYLOAD_CTX_OWNER, BLOCKPOS_OWNER, PLAYER_OWNER };
        Object[] locals4 = new Object[] { PAYLOAD_CTX_OWNER, BLOCKPOS_OWNER, PLAYER_OWNER, LEVEL_OWNER };

        // if (ctx == null || pos == null) return false;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new JumpInsnNode(Opcodes.IFNULL, fail));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFNULL, fail));
        // Player player = ctx.player(); if (player == null) return false;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX_OWNER, "player", "()L" + PLAYER_OWNER + ";", true));
        h.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new JumpInsnNode(Opcodes.IFNULL, fail));
        // Level level = player.level(); if (level == null || !level.isLoaded(pos)) return false;
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER_OWNER, "level", "()L" + LEVEL_OWNER + ";", false));
        h.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.add(new JumpInsnNode(Opcodes.IFNULL, fail));
        h.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_OWNER, "isLoaded", "(" + BLOCKPOS_DESC + ")Z", false));
        h.add(new JumpInsnNode(Opcodes.IFEQ, fail));
        // if (player.distanceToSqr(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5) > 64.0) return false;
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS_OWNER, "getX", "()I", false));
        h.add(new InsnNode(Opcodes.I2D));
        h.add(new LdcInsnNode(Double.valueOf(0.5D)));
        h.add(new InsnNode(Opcodes.DADD));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS_OWNER, "getY", "()I", false));
        h.add(new InsnNode(Opcodes.I2D));
        h.add(new LdcInsnNode(Double.valueOf(0.5D)));
        h.add(new InsnNode(Opcodes.DADD));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKPOS_OWNER, "getZ", "()I", false));
        h.add(new InsnNode(Opcodes.I2D));
        h.add(new LdcInsnNode(Double.valueOf(0.5D)));
        h.add(new InsnNode(Opcodes.DADD));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER_OWNER, "distanceToSqr", "(DDD)D", false));
        h.add(new LdcInsnNode(Double.valueOf(64.0D)));
        h.add(new InsnNode(Opcodes.DCMPL));
        h.add(new JumpInsnNode(Opcodes.IFGT, fail));
        h.add(new InsnNode(Opcodes.ICONST_1));
        h.add(new InsnNode(Opcodes.IRETURN));
        h.add(fail);
        h.add(new FrameNode(Opcodes.F_NEW, 2, locals2, 0, new Object[0]));
        h.add(new InsnNode(Opcodes.ICONST_0));
        h.add(new InsnNode(Opcodes.IRETURN));
        // Note: fail is reachable from locals2, locals3, locals4; unify frame to locals2 (common prefix).
        cn.methods.add(helper);

        // Inject guard at start of lambda$handleServerMessage$0(IPayloadContext)
        LabelNode proceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", BLOCKPOS_DESC));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(proceed);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, PAYLOAD_CTX_OWNER }, 0, new Object[0]));

        target.instructions.insert(guard);
        return 1;
    }

    private static void verifyClass(String entryName, byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        // Non-reflective CheckClassAdapter structural check
        StringWriter sw = new StringWriter();
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cr.accept(cca, 0);

        // BasicVerifier bytecode/stack/frame check on every method
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + entryName + " :: " + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }
}
"""


def rewrite_jar_preserving_stored(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar_path with replacements, stripping signatures and preserving ZIP_STORED."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in ALL_TARGET_JARS:
                candidate = p / name
                if candidate.is_file():
                    found[name] = candidate
        elif p.is_file():
            if p.name in ALL_TARGET_JARS:
                found[p.name] = p
        else:
            raise FileNotFoundError(f"Target path not found: {p}")
    return [found[name] for name in ALL_TARGET_JARS if name in found]


def compile_java_patcher(work_dir: Path, javac: str, asm_cp: str) -> None:
    src = work_dir / "Srvhh05StoragePipesPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"Failed to compile Srvhh05StoragePipesPatcher (rc={proc.returncode})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch MC 26.4 storage, pipes, logistics & FluxNetworks suites.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patches are pending (exit 1 if pending).")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically in place.")
    parser.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x jars.")
    parser.add_argument("targets", nargs="+", help="One or more JAR paths or mods directories.")
    args = parser.parse_args(argv)

    try:
        target_jars = resolve_targets(args.targets)
        if not target_jars:
            print("No matching target JARs found.", file=sys.stderr)
            return 2

        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)

        pending_total = 0
        applied_total = 0

        with tempfile.TemporaryDirectory(prefix="srvhh05_") as td:
            work_dir = Path(td)
            compile_java_patcher(work_dir, javac, asm_cp)
            cp = os.pathsep.join([asm_cp, str(work_dir)])

            for jar_path in target_jars:
                jar_name = jar_path.name
                out_dir = work_dir / f"out_{jar_name}"
                do_tx = "true" if jar_name in TX_JARS else "false"
                special = ",".join(SPECIAL_TARGETS.get(jar_name, ()))

                cmd = [
                    java,
                    f"-Dsrvhh05.tx={do_tx}",
                    f"-Dsrvhh05.special={special}",
                    "-cp", cp,
                    "Srvhh05StoragePipesPatcher",
                    jar_name,
                    str(jar_path),
                    str(out_dir),
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True)
                if proc.returncode != 0:
                    sys.stderr.write(proc.stdout)
                    sys.stderr.write(proc.stderr)
                    raise RuntimeError(f"Patcher failed on {jar_name} (rc={proc.returncode})")
                sys.stdout.write(proc.stdout)

                manifest_path = out_dir / "_manifest.txt"
                patched_entries = [
                    line.strip()
                    for line in manifest_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                if not patched_entries:
                    continue

                if args.check:
                    pending_total += len(patched_entries)
                else:
                    replacements = {
                        entry: (out_dir / entry).read_bytes()
                        for entry in patched_entries
                    }
                    rewrite_jar_preserving_stored(jar_path, replacements)
                    applied_total += len(patched_entries)

        if args.check:
            if pending_total > 0:
                print(f"CHECK: {pending_total} class(es) pending patch.")
                return 1
            print("CHECK: OK (all target JARs up to date).")
            return 0

        print(f"APPLY: OK ({applied_total} class(es) patched).")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
