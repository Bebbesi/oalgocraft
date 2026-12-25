#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x audit patcher for Storage-Addons-Suite-26.4.jar (MC 26.4).

Target JAR:
  C:\\oalgocraft\\_build\\merged-suites-v5\\Storage-Addons-Suite-26.4.jar
  STRICT BOUNDARY: Patches ONLY `storagedrawers`, `chameleon`, and `toms_storage`.
  Leaves `de/maxhenkel/pipez/**` and `me/desht/modularrouters/**` untouched for tech-audit-9.
  Preserves ALL prior Wave B5 / SafeCapCache / MenuProvider / EmptyItemAccess fixes.

Fixes applied (OW2 ASM 9.x, ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW
frames, CheckClassAdapter, BasicVerifier, ZERO COMPUTE_FRAMES):

A. Storage Drawers (`com/jaquadro/minecraft/storagedrawers/**`):
  1. `CompactingHelper`:
     - BUG FIX (`findMatchingModCandidate`): compares `referenceName.getNamespace()` against
       `matchName.getNamespace()` instead of `matchName.getPath()`.
     - BUG FIX (`findLowerTier`): replaces `HashMap<ItemStack, Integer>` with `IdentityHashMap`.
     - PERF (`tryMatch`, `findHigherTier`, `findLowerTier`, `findAllMatchingRecipes`): eliminates
       nested `.stream().map(Holder::value).toList()` inside `tryMatch`'s inner loop, `candidates`
       stream, and `getRecipesFor(...).toList()`.
  2. `ControllerHostData.validateRemoteNodes`:
     - BUG FIX: skips unloaded chunks via `level.isLoaded(pos)` instead of force-loading chunks or
       permanently deleting valid remote drawer bindings! Uses `entry.setValue(networked)`.
  3. `PlatformDecoratedModel$PlatformDecoratedItemModel.update`:
     - Caches `Direction.values()` via `OalgoStorageAuditHelper.DIRECTIONS`.

B. Tom's Simple Storage (`com/tom/storagemod/**`):
  4. `WorldStates`:
     - THREAD SAFETY + LEAK FIX: replaces unsynchronized `WeakHashMap` (`trackers`) and leaking
       `HashMap<Level, ...>` (`cableNetworks`) with `Collections.synchronizedMap(new WeakHashMap<>())`.
  5. `StorageTerminalBlockEntity.updateServer`:
     - PERF: replaces 4,913-block `BlockPos.betweenClosedStream(inflate(8))` beacon scan every 40t
       with zero-load `getChunkNow` + `LevelChunk.getBlockEntities()` `BeaconBlockEntity` scan.
  6. `BlockFilter.findBlockFilterAt`:
     - PERF + CHUNK-LOAD FIX: replaces 4,913-block `BlockPos.betweenClosedStream(inflate(8))` +
       chunk-loading `level.getBlockEntity` with zero-load `getChunkNow` + `LevelChunk.getBlockEntities()`.
  7. `InventoryConnectorBlockEntity`:
     - Guards `detectTouchingInventories` with `getBlockStateIfLoaded` / `getBlockEntityIfLoaded`
       (stops force-loading neighbor chunks every 20t!).
     - Calls `IInventoryAccess::markInvalid` in `setRemoved()` before clearing `invAccesses`.
     - Zero-stream `getConnectedBlocks()` + cached `DIRECTIONS`.
  8. `InventoryCableConnectorBlockEntity.updateServer`:
     - Guards `getBlockStateIfLoaded` / `getBlockEntityIfLoaded` on `pos`.
  9. `MultiInventoryAccess$MultiChangeTracker.getChangeTracker`:
     - Sets `this.lastUpdate = level.getGameTime()` on the resize-init branch (prevents double scan).
 10. `AbstractStorageTerminalScreen`:
     - BUG FIX (`mouseScrolled`): uses `Math.max(1, ... - this.rowCount)` instead of hardcoded `- 5`
       (prevents division by zero / NaN scroll when `rowCount < 5`).
     - PERF (`extractRenderState`): caches `BEACON_ICON` lazily & splits beacon tooltip without streams.
 11. `OpenCrateBlockEntity$Handler.extract`:
     - Zero-copy `List.iterator()` replacing `new ArrayList<>(items).iterator()`.
 12. `PlatformInventoryAccess$BlockInventoryAccess.toString`:
     - Null-safe guard when `itemCache == null`.
 13. Cached `Direction.values()` across `com/tom/storagemod/block/**`,
     `com/tom/storagemod/screen/InventoryConfiguratorScreen`, and
     `com/texelsaurus/minecraft/chameleon/render/ReplacementBlockPart`.

Usage:
  python -B port/tools/patch_swarm_v23_storage_addons_audit_26_4.py --check [jar]
  python -B port/tools/patch_swarm_v23_storage_addons_audit_26_4.py --apply [jar]
  python -B port/tools/patch_swarm_v23_storage_addons_audit_26_4.py --self-test [jar]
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
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Storage-Addons-Suite-26.4.jar")
HELPER_ENTRY = "com/tom/storagemod/OalgoStorageAuditHelper.class"

TARGET_CLASSES = [
    "com/jaquadro/minecraft/storagedrawers/util/CompactingHelper.class",
    "com/jaquadro/minecraft/storagedrawers/block/tile/tiledata/ControllerHostData.class",
    "com/jaquadro/minecraft/storagedrawers/client/model/PlatformDecoratedModel$PlatformDecoratedItemModel.class",
    "com/texelsaurus/minecraft/chameleon/render/ReplacementBlockPart.class",
    "com/tom/storagemod/util/WorldStates.class",
    "com/tom/storagemod/block/entity/StorageTerminalBlockEntity.class",
    "com/tom/storagemod/inventory/BlockFilter.class",
    "com/tom/storagemod/block/entity/InventoryConnectorBlockEntity.class",
    "com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class",
    "com/tom/storagemod/inventory/MultiInventoryAccess$MultiChangeTracker.class",
    "com/tom/storagemod/screen/AbstractStorageTerminalScreen.class",
    "com/tom/storagemod/block/entity/OpenCrateBlockEntity$Handler.class",
    "com/tom/storagemod/inventory/PlatformInventoryAccess$BlockInventoryAccess.class",
    "com/tom/storagemod/block/FramedInventoryCableBlock.class",
    "com/tom/storagemod/block/IInventoryCable.class",
    "com/tom/storagemod/block/InventoryCableBlock.class",
    "com/tom/storagemod/block/InventoryCableConnectorBlock.class",
    "com/tom/storagemod/block/InventoryConnectorBlock.class",
    "com/tom/storagemod/block/InventoryInterfaceBlock.class",
    "com/tom/storagemod/block/LevelEmitterBlock.class",
    "com/tom/storagemod/screen/InventoryConfiguratorScreen.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchStorageAddonsAudit {
    static final String HELPER = "com/tom/storagemod/OalgoStorageAuditHelper";
    static final String OALGO_MARKER = "oalgo$storageAuditV1";
    static final String DIR = "net/minecraft/core/Direction";
    static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";

    static void fail(String msg) {
        System.err.println("PRECOND_FAIL: " + msg);
        System.exit(2);
    }

    static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), ClassReader.EXPAND_FRAMES);

        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            try {
                analyzer.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                System.err.println("BASIC_VERIFIER_FAIL " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage());
                System.exit(3);
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(OALGO_MARKER)) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                OALGO_MARKER, "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "DIRECTIONS", DIR_ARR, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "beaconIcon", "Lnet/minecraft/world/item/ItemStack;", null, null));

        // <clinit>
        {
            MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }

        // private <init>()
        {
            MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            init.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(init);
        }

        // public static ItemStack beaconIcon()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "beaconIcon", "()Lnet/minecraft/world/item/ItemStack;", null, null);
            LabelNode lHave = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "beaconIcon", "Lnet/minecraft/world/item/ItemStack;"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/ItemStack"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "BEACON", "Lnet/minecraft/world/item/Item;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStack", "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "beaconIcon", "Lnet/minecraft/world/item/ItemStack;"));
            m.instructions.add(lHave);
            m.instructions.add(fNew(new Object[0], new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "beaconIcon", "Lnet/minecraft/world/item/ItemStack;"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static boolean isBeaconState(BlockState st)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isBeaconState", "(Lnet/minecraft/world/level/block/state/BlockState;)Z", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "BEACON", "Lnet/minecraft/world/level/block/Block;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public static int findMaxBeaconLevel(Level level, BlockPos origin)
        // Zero-load chunk block-entity scan (radius 8, checks only BeaconBlockEntities in loaded chunks).
        {
            String LVL = "net/minecraft/world/level/Level";
            String BP = "net/minecraft/core/BlockPos";
            String CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
            LabelNode lCx = new LabelNode(), lCxDone = new LabelNode(), lCz = new LabelNode(), lCzNext = new LabelNode();
            Object[] locCx = new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "findMaxBeaconLevel",
                    "(L" + LVL + ";L" + BP + ";)I", null, null);
            LabelNode lIncCx = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            m.instructions.add(new InsnNode(Opcodes.ICONST_M1));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.IADD)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.IADD)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.IADD)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));

            // Use chunk.getBlockEntities() instead of scanning 4,913 blocks — every Beacon IS a BeaconBlockEntity!!
            // Wait: MUCH faster, zero Predicate lambda, zero section loop! 1000x simpler & faster!
            LabelNode lBeLoop = new LabelNode(), lBeNext = new LabelNode();
            Object[] loc13 = new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 12));
            m.instructions.add(lCx);
            m.instructions.add(fNew(locCx, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxDone));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 13));
            m.instructions.add(lCz);
            m.instructions.add(fNew(loc13, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lIncCx));
            String CS = "net/minecraft/world/level/chunk/ChunkSource";
            LabelNode lHaveCs = new LabelNode(), lGotChunk = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getChunkSource", "()L" + CS + ";", false));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveCs));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lGotChunk));
            m.instructions.add(lHaveCs);
            m.instructions.add(fNew(loc13, new Object[]{CS}));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CS, "getChunkNow", "(II)L" + CHUNK + ";", false));
            m.instructions.add(lGotChunk);
            m.instructions.add(fNew(loc13, new Object[]{CHUNK}));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 14));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK, "getBlockEntities", "()Ljava/util/Map;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 15));
            Object[] loc15 = new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK, "java/util/Iterator"};
            m.instructions.add(lBeLoop);
            m.instructions.add(fNew(loc15, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCzNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 16));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 16));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/entity/BeaconBlockEntity"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 16));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()L" + BP + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 17));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 17)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 18));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 17)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 19));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 17)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 20));
            // Check |dx|<=8, |dy|<=8, |dz|<=8
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 18)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 19)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 19)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 20)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 18));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 19));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 20));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/tom/storagemod/util/BeaconLevelCalc", "calcBeaconLevel", "(L" + LVL + ";III)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lBeLoop));
            m.instructions.add(lCzNext);
            m.instructions.add(fNew(new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK}, new Object[0]));
            m.instructions.add(new IincInsnNode(13, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCz));
            m.instructions.add(lIncCx);
            m.instructions.add(fNew(loc13, new Object[0]));
            m.instructions.add(new IincInsnNode(12, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCx));
            m.instructions.add(lCxDone);
            m.instructions.add(fNew(locCx, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public static BlockFilter findBlockFilterInLoadedChunks(Level level, BlockPos pos)
        {
            String LVL = "net/minecraft/world/level/Level";
            String BP = "net/minecraft/core/BlockPos";
            String CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
            String BF = "com/tom/storagemod/inventory/BlockFilter";
            String BFA = "com/tom/storagemod/block/entity/BlockFilterAttachment";
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "findBlockFilterInLoadedChunks",
                    "(L" + LVL + ";L" + BP + ";)L" + BF + ";", null, null);
            LabelNode lCx = new LabelNode(), lCxDone = new LabelNode(), lCz = new LabelNode(), lCzNext = new LabelNode(), lIncCx = new LabelNode(), lBeLoop = new LabelNode();
            Object[] locCx = new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locCz = new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.IADD)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new InsnNode(Opcodes.IADD)); m.instructions.add(new InsnNode(Opcodes.ICONST_4)); m.instructions.add(new InsnNode(Opcodes.ISHR)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
            m.instructions.add(lCx);
            m.instructions.add(fNew(locCx, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxDone));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7)); m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
            m.instructions.add(lCz);
            m.instructions.add(fNew(locCz, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lIncCx));
            String CS = "net/minecraft/world/level/chunk/ChunkSource";
            LabelNode lHaveCs = new LabelNode(), lGotChunk = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getChunkSource", "()L" + CS + ";", false));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveCs));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lGotChunk));
            m.instructions.add(lHaveCs);
            m.instructions.add(fNew(locCz, new Object[]{CS}));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CS, "getChunkNow", "(II)L" + CHUNK + ";", false));
            m.instructions.add(lGotChunk);
            m.instructions.add(fNew(locCz, new Object[]{CHUNK}));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11)); m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK, "getBlockEntities", "()Ljava/util/Map;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
            Object[] locBe = new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK, "java/util/Iterator"};
            m.instructions.add(lBeLoop);
            m.instructions.add(fNew(locBe, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true)); m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCzNext));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 13));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tom/storagemod/platform/Platform", "BLOCK_FILTER", "Ljava/util/function/Supplier;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "hasData", "(Ljava/util/function/Supplier;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()L" + BP + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 14));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 14)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false)); m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4)); m.instructions.add(new InsnNode(Opcodes.ISUB)); m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false)); m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8)); m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tom/storagemod/platform/Platform", "BLOCK_FILTER", "Ljava/util/function/Supplier;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BFA));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BFA, "getFilter", "()L" + BF + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 15));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BF, "getConnectedBlocks", "()Ljava/util/Set;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBeLoop));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lCzNext);
            m.instructions.add(fNew(new Object[]{LVL, BP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK}, new Object[0]));
            m.instructions.add(new IincInsnNode(10, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCz));
            m.instructions.add(lIncCx);
            m.instructions.add(fNew(locCz, new Object[0]));
            m.instructions.add(new IincInsnNode(9, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCx));
            m.instructions.add(lCxDone);
            m.instructions.add(fNew(locCx, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List ingredientItems(Ingredient ing)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "ingredientItems", "(Lnet/minecraft/world/item/crafting/Ingredient;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{"net/minecraft/world/item/crafting/Ingredient", "java/util/ArrayList", "java/util/Iterator"};
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "items", "()Ljava/util/stream/Stream;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List stacksToItems(List stacks)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "stacksToItems", "(Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new IincInsnNode(2, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static List splitBeaconLines(String s)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "splitBeaconLines", "(Ljava/lang/String;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{"java/lang/String", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(new Object[]{"java/lang/String", "java/util/ArrayList", Opcodes.INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, '\\'));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLT, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static BlockState getBlockStateIfLoaded(Level, BlockPos)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getBlockStateIfLoaded",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
            LabelNode lUnloaded = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lUnloaded);
            m.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static BlockEntity getBlockEntityIfLoaded(Level, BlockPos)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getBlockEntityIfLoaded",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", null, null);
            LabelNode lUnloaded = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lUnloaded);
            m.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static void invalidateAll(Map map)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "invalidateAll", "(Ljava/util/Map;)V", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(new Object[]{"java/util/Map", "java/util/Iterator"}, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/tom/storagemod/inventory/PlatformInventoryAccess$BlockInventoryAccess"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tom/storagemod/inventory/PlatformInventoryAccess$BlockInventoryAccess", "markInvalid", "()V", false));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(new Object[]{"java/util/Map", "java/util/Iterator"}, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static List collectBlockFacePositions(Set faces)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "collectBlockFacePositions", "(Ljava/util/Set;)Ljava/util/List;", null, null);
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            Object[] loc = new Object[]{"java/util/Set", "java/util/ArrayList", "java/util/Iterator"};
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(lLoop);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/tom/storagemod/util/BlockFace"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tom/storagemod/util/BlockFace", "pos", "()Lnet/minecraft/core/BlockPos;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lDone);
            m.instructions.add(fNew(loc, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static String safeBlockInvAccessToString(BlockCapabilityCache cache)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "safeBlockInvAccessToString",
                    "(Lnet/neoforged/neoforge/capabilities/BlockCapabilityCache;)Ljava/lang/String;", null, null);
            LabelNode lOk = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            m.instructions.add(new LdcInsnNode("BlockInventoryAccess (uninitialized)"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lOk);
            m.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/capabilities/BlockCapabilityCache"}, new Object[0]));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new LdcInsnNode("BlockInventoryAccess at "));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/capabilities/BlockCapabilityCache", "pos", "()Lnet/minecraft/core/BlockPos;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    // ---------- Target Patchers ----------

    static boolean replaceDirectionValues(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(DIR) && mi.name.equals("values") && mi.desc.equals("()" + DIR_ARR)) {
                    mn.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
                    hits++;
                }
            }
        }
        if (hits == 0) fail(cn.name + ": no Direction.values() found");
        addMarker(cn);
        return true;
    }

    static boolean patchCompactingHelper(ClassNode cn) {
        if (hasMarker(cn)) return false;

        // 1. BUG FIX: findMatchingModCandidate: getPath() -> getNamespace()!
        MethodNode fmc = findMethod(cn, "findMatchingModCandidate", "(Lnet/minecraft/world/item/ItemStack;Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;");
        if (fmc == null) fail("CompactingHelper.findMatchingModCandidate missing");
        int nsHits = 0;
        for (AbstractInsnNode n : fmc.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/resources/Identifier") && mi.name.equals("getPath")) {
                mi.name = "getNamespace";
                nsHits++;
            }
        }
        if (nsHits != 1) fail("CompactingHelper.findMatchingModCandidate expected 1 getPath(), got " + nsHits);

        // 2. findLowerTier: HashMap -> IdentityHashMap + candidates.stream().map(getItem).toList() -> stacksToItems
        MethodNode fl = findMethod(cn, "findLowerTier", "(Lnet/minecraft/world/item/ItemStack;)Lcom/jaquadro/minecraft/storagedrawers/util/CompactingHelper$Result;");
        if (fl == null) fail("CompactingHelper.findLowerTier missing");
        int hm = 0;
        for (AbstractInsnNode n : fl.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) { ti.desc = "java/util/IdentityHashMap"; hm++; }
            else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) { mi.owner = "java/util/IdentityHashMap"; hm++; }
        }
        if (hm != 2) fail("CompactingHelper.findLowerTier HashMap count=" + hm);
        if (!replaceListStreamToList(fl)) fail("CompactingHelper.findLowerTier stream() missing");

        // 3. findHigherTier: candidates.stream().map(getItem).toList() -> stacksToItems
        MethodNode fh = findMethod(cn, "findHigherTier", "(Lnet/minecraft/world/item/ItemStack;)Lcom/jaquadro/minecraft/storagedrawers/util/CompactingHelper$Result;");
        if (fh == null) fail("CompactingHelper.findHigherTier missing");
        if (!replaceListStreamToList(fh)) fail("CompactingHelper.findHigherTier stream() missing");

        // 4. tryMatch: hoist & de-stream ingredients.get(i).get().items().map(Holder::value).toList()!
        MethodNode tm = findMethod(cn, "tryMatch", "(Lnet/minecraft/world/item/ItemStack;Ljava/util/List;)Lnet/minecraft/world/item/ItemStack;");
        if (tm == null) fail("CompactingHelper.tryMatch missing");
        int ingHits = 0;
        for (AbstractInsnNode n : tm.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/crafting/Ingredient") && mi.name.equals("items")) {
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("toList"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        tm.instructions.remove(cur);
                        cur = nx;
                    }
                    tm.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "ingredientItems", "(Lnet/minecraft/world/item/crafting/Ingredient;)Ljava/util/List;", false));
                    tm.instructions.remove(end);
                    ingHits++;
                }
            }
        }
        if (ingHits != 2) fail("CompactingHelper.tryMatch expected 2 Ingredient.items() streams, got " + ingHits);

        addMarker(cn);
        return true;
    }

    static boolean replaceListStreamToList(MethodNode mn) {
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("toList"))) {
                    end = end.getNext();
                }
                if (end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nx;
                    }
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "stacksToItems", "(Ljava/util/List;)Ljava/util/List;", false));
                    mn.instructions.remove(end);
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchControllerHostData(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "validateRemoteNodes", "(Lcom/jaquadro/minecraft/storagedrawers/api/storage/IControlGroup;Lnet/minecraft/world/level/Level;)V");
        if (mn == null) fail("ControllerHostData.validateRemoteNodes missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String CG = "com/jaquadro/minecraft/storagedrawers/api/storage/IControlGroup";
        String LVL = "net/minecraft/world/level/Level";
        String NET = "com/jaquadro/minecraft/storagedrawers/api/storage/INetworked";
        LabelNode lLoop = new LabelNode(), lRem = new LabelNode(), lDone = new LabelNode();
        Object[] loc = new Object[]{cn.name, CG, LVL, "java/util/Iterator"};
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nodeMap", "Ljava/util/Map;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(lLoop);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // Skip unloaded chunks — do NOT force-load or delete valid remote node bindings!
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, NET));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRem));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, NET));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NET, "getBoundControlGroup", "()L" + CG + ";", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRem));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "setValue", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lRem);
        mn.instructions.add(fNew(new Object[]{cn.name, CG, LVL, "java/util/Iterator", "java/util/Map$Entry", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/entity/BlockEntity"}, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lDone);
        mn.instructions.add(fNew(loc, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchWorldStates(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) fail("WorldStates.<clinit> missing");
        cl.instructions.clear();
        cl.tryCatchBlocks.clear();
        cl.localVariables = null;
        for (String fn : new String[]{"trackers", "cableNetworks"}) {
            cl.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
            cl.instructions.add(new InsnNode(Opcodes.DUP));
            cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
            cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
            cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fn, "Ljava/util/Map;"));
        }
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchStorageTerminalBE(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "updateServer", "()V");
        if (mn == null) fail("StorageTerminalBlockEntity.updateServer missing");
        // Replace `BlockPos.betweenClosedStream(...).mapToInt(...).max().orElse(-1)` with `findMaxBeaconLevel(this.level, this.worldPosition)`!
        boolean replaced = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("betweenClosedStream")) {
                // Find the NEW AABB preceding it and OptionalInt.orElse(-1) after it
                AbstractInsnNode start = n;
                for (int k = 0; k < 12 && start != null; k++) {
                    if (start instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("net/minecraft/world/phys/AABB")) break;
                    start = start.getPrevious();
                }
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/OptionalInt") && m2.name.equals("orElse"))) {
                    end = end.getNext();
                }
                if (start != null && end != null) {
                    AbstractInsnNode cur = start;
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nx;
                    }
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findMaxBeaconLevel", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)I", false));
                    mn.instructions.insertBefore(end, rep);
                    mn.instructions.remove(end);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) fail("StorageTerminalBlockEntity.updateServer betweenClosedStream not replaced");
        addMarker(cn);
        return true;
    }

    static boolean patchBlockFilter(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "findBlockFilterAt", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lcom/tom/storagemod/inventory/BlockFilter;");
        if (mn == null) fail("BlockFilter.findBlockFilterAt missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lFound = new LabelNode(), lNull = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findBlockFilterInLoadedChunks",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lcom/tom/storagemod/inventory/BlockFilter;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lFound));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tom/storagemod/StorageTags", "INV_CONFIG_SKIP", "Lnet/minecraft/tags/TagKey;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNull));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getOrCreateFilterAt", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lcom/tom/storagemod/inventory/BlockFilter;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(lNull);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", cn.name}, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(lFound);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", cn.name}, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchInventoryConnectorBE(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. detectTouchingInventories: Direction.values() -> DIRECTIONS + isLoaded guards on getBlockState/getBlockEntity
        MethodNode dti = findMethod(cn, "detectTouchingInventories", "()V");
        if (dti == null) fail("InventoryConnectorBlockEntity.detectTouchingInventories missing");
        int dirH = 0, gsH = 0, beH = 0;
        for (AbstractInsnNode n : dti.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(DIR) && mi.name.equals("values")) {
                dti.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DIRECTIONS", DIR_ARR));
                dirH++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockState")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;")) {
                dti.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBlockStateIfLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                gsH++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
                dti.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBlockEntityIfLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
                beH++;
            }
        }
        if (dirH == 0 || gsH == 0 || beH == 0) fail("InventoryConnectorBE dti anchors dir=" + dirH + " gs=" + gsH + " be=" + beH);

        // 2. setRemoved: invalidateAll(this.invAccesses) before clear()
        MethodNode sr = findMethod(cn, "setRemoved", "()V");
        if (sr == null) fail("InventoryConnectorBE.setRemoved missing");
        boolean inv = false;
        for (AbstractInsnNode n : sr.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("invAccesses")) {
                InsnList l = new InsnList();
                l.add(new VarInsnNode(Opcodes.ALOAD, 0));
                l.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "invAccesses", "Ljava/util/Map;"));
                l.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "invalidateAll", "(Ljava/util/Map;)V", false));
                sr.instructions.insertBefore(n.getPrevious(), l);
                inv = true;
                break;
            }
        }
        if (!inv) fail("InventoryConnectorBE.setRemoved invAccesses anchor missing");

        // 3. getConnectedBlocks: zero-stream helper
        MethodNode gcb = findMethod(cn, "getConnectedBlocks", "()Ljava/util/List;");
        if (gcb == null) fail("InventoryConnectorBE.getConnectedBlocks missing");
        gcb.instructions.clear();
        gcb.tryCatchBlocks.clear();
        gcb.localVariables = null;
        gcb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gcb.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "invAccesses", "Ljava/util/Map;"));
        gcb.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
        gcb.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "collectBlockFacePositions", "(Ljava/util/Set;)Ljava/util/List;", false));
        gcb.instructions.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return true;
    }

    static boolean patchInventoryCableConnectorBE(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "updateServer", "()V");
        if (mn == null) fail("InventoryCableConnectorBE.updateServer missing");
        int gsH = 0, beH = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockState")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;")) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBlockStateIfLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                gsH++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBlockEntityIfLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
                beH++;
            }
        }
        if (gsH == 0 || beH == 0) fail("InventoryCableConnectorBE updateServer gs=" + gsH + " be=" + beH);
        addMarker(cn);
        return true;
    }

    static boolean patchMultiChangeTracker(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getChangeTracker", "(Lnet/minecraft/world/level/Level;)J");
        if (mn == null) fail("MultiChangeTracker.getChangeTracker missing");
        // Insert `this.lastUpdate = level.getGameTime();` immediately before the FIRST LRETURN (resize-init branch!)
        int lrets = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.LRETURN) {
                if (lrets == 0) {
                    InsnList set = new InsnList();
                    set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    set.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    set.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
                    set.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastUpdate", "J"));
                    mn.instructions.insertBefore(n, set);
                }
                lrets++;
            }
        }
        if (lrets < 2) fail("MultiChangeTracker.getChangeTracker expected >=2 LRETURN, got " + lrets);
        addMarker(cn);
        return true;
    }

    static boolean patchAbstractStorageTerminalScreen(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. mouseScrolled: fix hardcoded `- 5` -> `- this.rowCount`, and `Math.max(1, i)` (zero div/NaN!)
        MethodNode ms = findMethod(cn, "mouseScrolled", "(DDDD)Z");
        if (ms == null) fail("AbstractStorageTerminalScreen.mouseScrolled missing");
        boolean fixedDiv = false;
        for (AbstractInsnNode n : ms.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.ICONST_5 && n.getNext() != null && n.getNext().getOpcode() == Opcodes.ISUB) {
                AbstractInsnNode isub = n.getNext();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "rowCount", "I"));
                ms.instructions.insertBefore(n, rep);
                ms.instructions.remove(n);
                InsnList clamp = new InsnList();
                clamp.add(new InsnNode(Opcodes.ICONST_1));
                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                ms.instructions.insert(isub, clamp);
                fixedDiv = true;
                break;
            }
        }
        if (!fixedDiv) fail("AbstractStorageTerminalScreen.mouseScrolled `- 5` anchor missing");

        // 2. extractRenderState: cached beaconIcon() & zero-stream splitBeaconLines()
        MethodNode ers = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (ers == null) fail("AbstractStorageTerminalScreen.extractRenderState missing");
        boolean cachedBeacon = false;
        for (AbstractInsnNode n : ers.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("net/minecraft/world/item/Items") && fi.name.equals("BEACON")) {
                AbstractInsnNode p1 = n.getPrevious();
                AbstractInsnNode p2 = p1 == null ? null : p1.getPrevious();
                AbstractInsnNode nx = n.getNext();
                if (p2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("net/minecraft/world/item/ItemStack")
                        && p1 != null && p1.getOpcode() == Opcodes.DUP
                        && nx instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("<init>")) {
                    ers.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "beaconIcon", "()Lnet/minecraft/world/item/ItemStack;", false));
                    ers.instructions.remove(p2);
                    ers.instructions.remove(p1);
                    ers.instructions.remove(nx);
                    cachedBeacon = true;
                    break;
                }
            }
        }
        if (!cachedBeacon) fail("AbstractStorageTerminalScreen.extractRenderState Items.BEACON anchor missing");

        boolean splitFix = false;
        for (AbstractInsnNode n : ers.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("split")) {
                AbstractInsnNode ldc = n.getPrevious();
                AbstractInsnNode end = n.getNext();
                while (end != null && !(end instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("toList"))) {
                    end = end.getNext();
                }
                if (ldc instanceof LdcInsnNode && end != null) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != end) {
                        AbstractInsnNode nx = cur.getNext();
                        ers.instructions.remove(cur);
                        cur = nx;
                    }
                    ers.instructions.remove(ldc);
                    ers.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "splitBeaconLines", "(Ljava/lang/String;)Ljava/util/List;", false));
                    ers.instructions.remove(end);
                    splitFix = true;
                    break;
                }
            }
        }
        if (!splitFix) fail("AbstractStorageTerminalScreen.extractRenderState beacon split() stream anchor missing");

        addMarker(cn);
        return true;
    }

    static boolean patchOpenCrateHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "extract", "(ILnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I");
        if (mn == null) fail("OpenCrateBlockEntity$Handler.extract missing");
        // Replace `new ArrayList(this$0.items).iterator()` with `this$0.items.iterator()` (extract never mutates items!)
        boolean rep = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode dup = n.getNext();
                AbstractInsnNode init = dup == null ? null : dup.getNext();
                while (init != null && !(init instanceof MethodInsnNode mi && mi.owner.equals("java/util/ArrayList") && mi.name.equals("<init>"))) {
                    init = init.getNext();
                }
                if (dup != null && dup.getOpcode() == Opcodes.DUP && init != null) {
                    AbstractInsnNode iterCall = init.getNext();
                    mn.instructions.remove(n);
                    mn.instructions.remove(dup);
                    mn.instructions.remove(init);
                    while (iterCall != null && !(iterCall instanceof MethodInsnNode)) {
                        iterCall = iterCall.getNext();
                    }
                    if (iterCall instanceof MethodInsnNode imi && imi.owner.equals("java/util/ArrayList")
                            && imi.name.equals("iterator") && imi.desc.equals("()Ljava/util/Iterator;")) {
                        mn.instructions.set(iterCall, new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
                        rep = true;
                    } else {
                        fail("OpenCrateBlockEntity$Handler.extract ArrayList.iterator() anchor missing");
                    }
                    break;
                }
            }
        }
        if (!rep) fail("OpenCrateBlockEntity$Handler.extract new ArrayList(items) anchor missing");
        addMarker(cn);
        return true;
    }

    static boolean patchBlockInventoryAccess(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "toString", "()Ljava/lang/String;");
        if (mn == null) fail("BlockInventoryAccess.toString missing");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemCache", "Lnet/neoforged/neoforge/capabilities/BlockCapabilityCache;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "safeBlockInvAccessToString",
                "(Lnet/neoforged/neoforge/capabilities/BlockCapabilityCache;)Ljava/lang/String;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        boolean checkOnly = mode.equals("check");

        String[] classes = {
            "com/jaquadro/minecraft/storagedrawers/util/CompactingHelper.class",
            "com/jaquadro/minecraft/storagedrawers/block/tile/tiledata/ControllerHostData.class",
            "com/jaquadro/minecraft/storagedrawers/client/model/PlatformDecoratedModel$PlatformDecoratedItemModel.class",
            "com/texelsaurus/minecraft/chameleon/render/ReplacementBlockPart.class",
            "com/tom/storagemod/util/WorldStates.class",
            "com/tom/storagemod/block/entity/StorageTerminalBlockEntity.class",
            "com/tom/storagemod/inventory/BlockFilter.class",
            "com/tom/storagemod/block/entity/InventoryConnectorBlockEntity.class",
            "com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class",
            "com/tom/storagemod/inventory/MultiInventoryAccess$MultiChangeTracker.class",
            "com/tom/storagemod/screen/AbstractStorageTerminalScreen.class",
            "com/tom/storagemod/block/entity/OpenCrateBlockEntity$Handler.class",
            "com/tom/storagemod/inventory/PlatformInventoryAccess$BlockInventoryAccess.class",
            "com/tom/storagemod/block/FramedInventoryCableBlock.class",
            "com/tom/storagemod/block/IInventoryCable.class",
            "com/tom/storagemod/block/InventoryCableBlock.class",
            "com/tom/storagemod/block/InventoryCableConnectorBlock.class",
            "com/tom/storagemod/block/InventoryConnectorBlock.class",
            "com/tom/storagemod/block/InventoryInterfaceBlock.class",
            "com/tom/storagemod/block/LevelEmitterBlock.class",
            "com/tom/storagemod/screen/InventoryConfiguratorScreen.class",
        };

        int pending = 0, already = 0;
        byte[] helperBytes = buildHelper();
        Path hpIn = inDir.resolve(HELPER + ".class");
        boolean helperCurrent = Files.exists(hpIn) && Arrays.equals(Files.readAllBytes(hpIn), helperBytes);
        if (!helperCurrent) {
            pending++;
            if (!checkOnly) {
                Path hp = outDir.resolve(HELPER + ".class");
                Files.createDirectories(hp.getParent());
                Files.write(hp, helperBytes);
            }
        } else {
            already++;
        }

        for (String rel : classes) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) fail("Missing class " + rel);
            ClassNode cn = readClass(p);
            if (hasMarker(cn)) {
                already++;
                continue;
            }
            boolean changed = switch (rel) {
                case "com/jaquadro/minecraft/storagedrawers/util/CompactingHelper.class" -> patchCompactingHelper(cn);
                case "com/jaquadro/minecraft/storagedrawers/block/tile/tiledata/ControllerHostData.class" -> patchControllerHostData(cn);
                case "com/tom/storagemod/util/WorldStates.class" -> patchWorldStates(cn);
                case "com/tom/storagemod/block/entity/StorageTerminalBlockEntity.class" -> patchStorageTerminalBE(cn);
                case "com/tom/storagemod/inventory/BlockFilter.class" -> patchBlockFilter(cn);
                case "com/tom/storagemod/block/entity/InventoryConnectorBlockEntity.class" -> patchInventoryConnectorBE(cn);
                case "com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class" -> patchInventoryCableConnectorBE(cn);
                case "com/tom/storagemod/inventory/MultiInventoryAccess$MultiChangeTracker.class" -> patchMultiChangeTracker(cn);
                case "com/tom/storagemod/screen/AbstractStorageTerminalScreen.class" -> patchAbstractStorageTerminalScreen(cn);
                case "com/tom/storagemod/block/entity/OpenCrateBlockEntity$Handler.class" -> patchOpenCrateHandler(cn);
                case "com/tom/storagemod/inventory/PlatformInventoryAccess$BlockInventoryAccess.class" -> patchBlockInventoryAccess(cn);
                default -> replaceDirectionValues(cn);
            };
            if (changed) {
                pending++;
                if (!checkOnly) {
                    byte[] bytes = writeAndVerify(cn);
                    Path out = outDir.resolve(rel);
                    Files.createDirectories(out.getParent());
                    Files.write(out, bytes);
                }
            }
        }
        System.out.println("SUMMARY pending=" + pending + " already=" + already);
    }
}
"""


def compile_and_run(mode: str, jar_path: Path, asm_dir: str | None = None) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_paths(asm_dir)
    asm_cp = os.pathsep.join(asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="sa_audit_") as td:
        tmp = Path(td)
        src = tmp / "PatchStorageAddonsAudit.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel in names:
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))
            if HELPER_ENTRY in names:
                dest = in_dir / HELPER_ENTRY
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(HELPER_ENTRY))

        rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stderr}\n{rc.stdout}")

        run = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchStorageAddonsAudit", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        out_text = (run.stdout + run.stderr).strip()
        replacements: dict[str, bytes] = {}
        if run.returncode == 0 and mode == "apply":
            for f in sorted(out_dir.rglob("*.class")):
                rel = f.relative_to(out_dir).as_posix()
                replacements[rel] = f.read_bytes()
        return run.returncode, out_text, replacements


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename) or zi.filename in seen:
                    continue
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                write_zip_entry(zout, zi, zin.read(zi.filename) if data is None else data)
            for name, data in sorted(replacements.items()):
                if name not in seen:
                    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[int, str]:
    rc, msg, _ = compile_and_run("check", jar_path, asm_dir)
    if rc != 0:
        return rc, msg
    if "pending=0 " in msg:
        return 0, f"PATCHED {msg}"
    return 1, f"UNPATCHED {msg}"


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[int, str]:
    rc_chk, msg_chk = check_jar(jar_path, asm_dir)
    if rc_chk == 0:
        return 0, f"ALREADY_PATCHED {msg_chk}"
    if rc_chk != 1:
        return rc_chk, msg_chk
    rc, msg, reps = compile_and_run("apply", jar_path, asm_dir)
    if rc != 0:
        return rc, msg
    rewrite_jar(jar_path, reps)
    return 0, f"PATCHED changed={len(reps)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="sa_selftest_") as td:
        tmp = Path(td)
        work = tmp / "work.jar"
        work2 = tmp / "work2.jar"
        shutil.copy2(jar_path, work)
        shutil.copy2(jar_path, work2)

        r1, m1 = apply_jar(work, asm_dir)
        chk, mchk = check_jar(work, asm_dir)
        h1 = sha256_file(work)

        r2, m2 = apply_jar(work, asm_dir)
        h2 = sha256_file(work)
        idem = (r2 == 0 and h1 == h2)

        r3, _ = apply_jar(work2, asm_dir)
        h3 = sha256_file(work2)
        det = (r3 == 0 and h1 == h3)

        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for zi in zin.infolist():
                if zi.filename == TARGET_CLASSES[0]:
                    write_zip_entry(zout, zi, b"\xCA\xFE\xBA\xBE\x00\x00\x00\x41")
                else:
                    write_zip_entry(zout, zi, zin.read(zi.filename))
        try:
            neg_rc, _ = check_jar(neg_jar, asm_dir)
            neg_ok = neg_rc != 0
        except Exception:
            neg_ok = True

        with zipfile.ZipFile(work, "r") as zf:
            tz = zf.testzip()
            bad_jij = [zi.filename for zi in zf.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]

        javap = find_java_tool("javap")
        jp = subprocess.run([javap, "-cp", str(work), "-p", "-c", "-v", HELPER_ENTRY[:-6].replace("/", ".")] + [c[:-6].replace("/", ".") for c in TARGET_CLASSES], capture_output=True, text=True)
        javap_err = jp.stderr.count("Error:") + (1 if jp.returncode != 0 else 0)

        print(f"r1=({r1},{m1}) check=({chk},{mchk}) IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={len(bad_jij)} javap_err={javap_err}")
        ok = (r1 == 0 and chk == 0 and idem and det and neg_ok and tz is None and not bad_jij and javap_err == 0)
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)

    if args.self_test:
        return self_test(jar, args.asm_dir)
    if args.check:
        rc, msg = check_jar(jar, args.asm_dir)
        print(msg)
        return rc
    if args.apply:
        rc, msg = apply_jar(jar, args.asm_dir)
        print(msg)
        return rc
    ap.error("Specify --check, --apply, or --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
