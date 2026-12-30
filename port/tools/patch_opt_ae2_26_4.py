#!/usr/bin/env python3
"""Deterministic, idempotent optimization & bugfix patcher for AE2-Suite-26.4.jar (MC 26.4).

Fixes & optimizations:
  1. aipatternforge lossless VRAM trim (-672 MiB blocks.png VRAM, 16384x16384 -> 16384x8192):
     Downscales all 9 NN-upscaled 1536x1536 block face PNGs -> exact 16x16.
     Refuses to write any PNG unless ImageChops.difference(nearest_up, orig).getbbox() is None.
  2. ae2cs client GUI packet fix (P0):
     IntegratedInterfaceGUI / UpgradeablePatternProviderGUI selectNextPatternProviderMode():
     replaces serverbound-illegal PacketDistributor.sendToAllPlayers(ConfigButtonPacket)
     with ClientPacketDistributor.sendToServer(ConfigButtonPacket).
  3. NeoForge nested-transaction safety (P1, 16 calls across 5 classes):
     Rewrites unguarded Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction())
     in FluxCrafterPatternProviderBlockEntity, InventoryAccess, FluxCellBaseBlockEntity,
     IEnergyExtractor, and IItemExtractor.
  4. ExtendedAE per-tick BlockEntity sync spam (P1):
     - TileCaner.tickingRequest(): dirty-gates markForUpdate() on container[0] snapshot
       and returns TickRateModulation.SLEEP when !hasJob().
     - TileCrystalFixer.tickingRequest(): dirty-gates markForUpdate() on inv[0] snapshot.
     - TileCircuitCutter.tickingRequest(): dirty-gates fastUpdate() on (isWorking, progress, input[0])
       and switches fastUpdate() flag 1 (UPDATE_NEIGHBORS) -> 2 (UPDATE_CLIENTS).
  5. recursiveae2patternprovider autocrafting & pattern-lookup hot path (P1):
     - PatternOrdering.userPatternsFirst(): zero-alloc pre-check returning input collection
       immediately when no generated recursive pattern is present (avoids 4 ArrayList allocs
       on every CraftingService.getCraftingFor(AEKey) call).
     - NetworkCraftingProviders / CraftingService: expose synthetic oalgo$optGetProviderNodes()
       returning craftingProviders.keySet().
     - CraftingServiceMixin.refreshStaleRecursivePatterns(): replaces CPU Stream + full
       grid.getNodes() scan with zero-stream helper iterating only crafting provider nodes.
  6. SuperAssemblerMatrixFrameBlockEntity.refreshLoadedFrameModels() (P2):
     Replaces 3x3x3 (27-neighbor) chunk-load refresh storm with self-only refresh.
  7. Lossless GuideME duplicate PNG dedup (P2, 138 files, ~4.63 MiB zip):
     Removes assets/<ns>/ae2guide/_<locale>/<relpath>.png ONLY when the root
     assets/<ns>/ae2guide/<relpath>.png exists with identical SHA-256.
     Verified safe in MutableGuide.loadAsset(): falls back automatically to root asset.

OW2 ASM 9.x ClassWriter(cr, COMPUTE_MAXS) only (no COMPUTE_FRAMES, no EXPAND_FRAMES),
explicit FrameNodes on new methods/branches, CheckClassAdapter + BasicVerifier,
signature stripping, ZIP_STORED preserved for nested JARs, deterministic rewrite.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "AE2-Suite-26.4.jar"
AIPATTERNFORGE_PREFIX = "assets/aipatternforge/textures/block/"
AIPATTERNFORGE_COUNT = 9

LOCALE_GUIDE_PNG_RE = re.compile(r"^(assets/[^/]+/ae2guide)/_[^/]+/(.+\.png)$")

TX_CLASSES = (
    "com/gali/applied_extended_crafting/blockentity/FluxCrafterPatternProviderBlockEntity.class",
    "com/lhy/createpackage/content/crafting/InventoryAccess.class",
    "io/github/sapporo1101/appgen/common/blockentities/FluxCellBaseBlockEntity.class",
    "io/github/sapporo1101/appgen/common/blockentities/interfaces/IEnergyExtractor.class",
    "io/github/sapporo1101/appgen/common/blockentities/interfaces/IItemExtractor.class",
)

AE2CS_GUI_CLASSES = (
    "io/github/lounode/ae2cs/client/gui/IntegratedInterfaceGUI.class",
    "io/github/lounode/ae2cs/client/gui/UpgradeablePatternProviderGUI.class",
)

ALL_BYTECODE_TARGETS = (
    *AE2CS_GUI_CLASSES,
    *TX_CLASSES,
    "com/glodblock/github/extendedae/common/tileentities/TileCaner.class",
    "com/glodblock/github/extendedae/common/tileentities/TileCrystalFixer.class",
    "com/glodblock/github/extendedae/common/tileentities/TileCircuitCutter.class",
    "appeng/me/service/helpers/NetworkCraftingProviders.class",
    "appeng/me/service/CraftingService.class",
    "com/lumengrid/recursiveae2patternprovider/PatternOrdering.class",
    "com/lumengrid/recursiveae2patternprovider/mixin/CraftingServiceMixin.class",
    "com/extendedae_plus/content/matrix/supermatrix/SuperAssemblerMatrixFrameBlockEntity.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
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
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptAe2264 implements Opcodes {
    private static final String PKT_DIST = "net/neoforged/neoforge/network/PacketDistributor";
    private static final String CLIENT_PKT_DIST = "net/neoforged/neoforge/client/network/ClientPacketDistributor";
    private static final String PKT_SEND_DESC =
        "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V";

    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String TX_OPEN_ROOT_DESC = "()L" + TX + ";";
    private static final String TX_GET_CUR_DESC = "()L" + TX_CTX + ";";
    private static final String TX_OPEN_DESC = "(L" + TX_CTX + ";)L" + TX + ";";

    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_DESC = "L" + ITEM_STACK + ";";
    private static final String AE_INV = "appeng/util/inv/AppEngInternalInventory";
    private static final String TICK_MOD = "appeng/api/networking/ticking/TickRateModulation";
    private static final String TICK_MOD_DESC = "L" + TICK_MOD + ";";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String LEVEL = "net/minecraft/world/level/Level";

    private static final String NCP = "appeng/me/service/helpers/NetworkCraftingProviders";
    private static final String CS = "appeng/me/service/CraftingService";
    private static final String PO = "com/lumengrid/recursiveae2patternprovider/PatternOrdering";
    private static final String RRP = "com/lumengrid/recursiveae2patternprovider/RefreshingRecursiveProvider";
    private static final String PE = "com/lumengrid/recursiveae2patternprovider/PlanExplanation";
    private static final String PAT = "appeng/api/crafting/IPatternDetails";
    private static final String GRID_NODE = "appeng/api/networking/IGridNode";
    private static final String CRAFT_PROV = "appeng/api/networking/crafting/ICraftingProvider";
    private static final String CRAFT_CPU = "appeng/api/networking/crafting/ICraftingCPU";

    private static final String FIELD_LAST_SYNC = "oalgo$optLastSync";
    private static final String METHOD_SYNC_CHECK = "oalgo$optSyncIfChanged";
    private static final String METHOD_GET_NODES = "oalgo$optGetProviderNodes";
    private static final String METHOD_HAS_GEN = "oalgo$optHasGenerated";
    private static final String METHOD_REFRESH_STALE = "oalgo$optRefreshStaleRecursive";

    private static final Set<String> TX_SET = new HashSet<>(Arrays.asList(
        "com/gali/applied_extended_crafting/blockentity/FluxCrafterPatternProviderBlockEntity",
        "com/lhy/createpackage/content/crafting/InventoryAccess",
        "io/github/sapporo1101/appgen/common/blockentities/FluxCellBaseBlockEntity",
        "io/github/sapporo1101/appgen/common/blockentities/interfaces/IEnergyExtractor",
        "io/github/sapporo1101/appgen/common/blockentities/interfaces/IItemExtractor"
    ));

    private static final Set<String> AE2CS_GUI_SET = new HashSet<>(Arrays.asList(
        "io/github/lounode/ae2cs/client/gui/IntegratedInterfaceGUI",
        "io/github/lounode/ae2cs/client/gui/UpgradeablePatternProviderGUI"
    ));

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Usage: PatchOptAe2264 <check|apply> <in.class> <out.class>");
        }
        boolean apply = "apply".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String name = cn.name;
        boolean changed = false;
        if (AE2CS_GUI_SET.contains(name)) {
            changed = patchAe2csGui(cn);
        } else if (TX_SET.contains(name)) {
            changed = patchTxOpenRoot(cn);
        } else if ("com/glodblock/github/extendedae/common/tileentities/TileCaner".equals(name)) {
            changed = patchTileCaner(cn);
        } else if ("com/glodblock/github/extendedae/common/tileentities/TileCrystalFixer".equals(name)) {
            changed = patchTileCrystalFixer(cn);
        } else if ("com/glodblock/github/extendedae/common/tileentities/TileCircuitCutter".equals(name)) {
            changed = patchTileCircuitCutter(cn);
        } else if (NCP.equals(name)) {
            changed = patchNetworkCraftingProviders(cn);
        } else if (CS.equals(name)) {
            changed = patchCraftingService(cn);
        } else if (PO.equals(name)) {
            changed = patchPatternOrdering(cn);
        } else if ("com/lumengrid/recursiveae2patternprovider/mixin/CraftingServiceMixin".equals(name)) {
            changed = patchCraftingServiceMixin(cn);
        } else if ("com/extendedae_plus/content/matrix/supermatrix/SuperAssemblerMatrixFrameBlockEntity".equals(name)) {
            changed = patchSuperMatrixFrame(cn);
        } else {
            throw new IllegalArgumentException("Unexpected class: " + name);
        }

        if (!changed) {
            System.out.println("NOOP:" + name);
            return;
        }
        if (!apply) {
            System.out.println("PENDING:" + name);
            return;
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, name);
        Files.write(outPath, out);
        System.out.println("PATCHED:" + name);
    }

    private static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassReader vr = new ClassReader(bytes);
        StringWriter sw = new StringWriter();
        ClassNode checked = new ClassNode();
        vr.accept(new CheckClassAdapter(checked, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checked.methods) {
            if (mn.instructions != null && mn.instructions.size() > 0) {
                analyzer.analyze(checked.name, mn);
            }
        }
        if (sw.getBuffer().length() > 0) {
            throw new IllegalStateException("CheckClassAdapter warning on " + name + ": " + sw);
        }
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    // 1. ae2cs client GUIs: PacketDistributor.sendToAllPlayers -> ClientPacketDistributor.sendToServer
    private static boolean patchAe2csGui(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "selectNextPatternProviderMode", "()V");
        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == INVOKESTATIC
                && PKT_DIST.equals(mi.owner)
                && "sendToAllPlayers".equals(mi.name)
                && PKT_SEND_DESC.equals(mi.desc)) {
                mi.owner = CLIENT_PKT_DIST;
                mi.name = "sendToServer";
                patched = true;
            }
        }
        if (!patched) {
            // Confirm already patched
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && CLIENT_PKT_DIST.equals(mi.owner)
                    && "sendToServer".equals(mi.name)
                    && PKT_SEND_DESC.equals(mi.desc)) {
                    return false;
                }
            }
            throw new IllegalStateException("Anchor missing in " + cn.name + ".selectNextPatternProviderMode");
        }
        return true;
    }

    // 2. Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction())
    private static boolean patchTxOpenRoot(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && TX.equals(mi.owner)
                    && "openRoot".equals(mi.name)
                    && TX_OPEN_ROOT_DESC.equals(mi.desc)) {
                    mn.instructions.insertBefore(mi, new MethodInsnNode(INVOKESTATIC, TX, "getCurrentOpenedTransaction", TX_GET_CUR_DESC, false));
                    mi.name = "open";
                    mi.desc = TX_OPEN_DESC;
                    count++;
                }
                insn = next;
            }
        }
        return count > 0;
    }

    // Shared item-sync helper for TileCaner / TileCrystalFixer
    private static MethodNode makeItemSyncHelper(String owner, String invField, boolean isVirtual) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, METHOD_SYNC_CHECK, "()V", null, null);
        InsnList il = m.instructions;
        LabelNode lDoSync = new LabelNode();
        LabelNode lRet = new LabelNode();

        // ItemStack cur = this.<invField>.getStackInSlot(0);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, owner, invField, "L" + AE_INV + ";"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AE_INV, "getStackInSlot", "(I)" + ITEM_STACK_DESC, false));
        il.add(new VarInsnNode(ASTORE, 1));

        // ItemStack last = this.oalgo$optLastSync;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, owner, FIELD_LAST_SYNC, ITEM_STACK_DESC));
        il.add(new VarInsnNode(ASTORE, 2));

        // if (last == null) goto lDoSync;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lDoSync));

        // if (cur.isEmpty() && last.isEmpty()) return;
        LabelNode lCheckDiff = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckDiff));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lRet));

        // if (cur.getCount() != last.getCount() || !ItemStack.isSameItemSameComponents(cur, last)) goto lDoSync;
        il.add(lCheckDiff);
        il.add(new FrameNode(F_FULL, 3, new Object[]{owner, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lDoSync));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(" + ITEM_STACK_DESC + ITEM_STACK_DESC + ")Z", false));
        il.add(new JumpInsnNode(IFNE, lRet));

        // lDoSync: this.oalgo$optLastSync = cur.copy(); this.markForUpdate();
        il.add(lDoSync);
        il.add(new FrameNode(F_FULL, 3, new Object[]{owner, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "copy", "()" + ITEM_STACK_DESC, false));
        il.add(new FieldInsnNode(PUTFIELD, owner, FIELD_LAST_SYNC, ITEM_STACK_DESC));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(isVirtual ? INVOKEVIRTUAL : INVOKESPECIAL, owner, "markForUpdate", "()V", false));

        // lRet: return;
        il.add(lRet);
        il.add(new FrameNode(F_FULL, 3, new Object[]{owner, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        return m;
    }

    // 3a. TileCaner
    private static boolean patchTileCaner(ClassNode cn) {
        if (hasField(cn, FIELD_LAST_SYNC, ITEM_STACK_DESC)) return false;
        MethodNode mn = requireMethod(cn, "tickingRequest", "(L" + GRID_NODE + ";I)" + TICK_MOD_DESC);

        // Remove entry aload_0; invokevirtual markForUpdate()V
        AbstractInsnNode first = firstRealInsn(mn);
        if (!(first instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0)) {
            throw new IllegalStateException("TileCaner.tickingRequest unexpected entry");
        }
        AbstractInsnNode second = nextRealInsn(first);
        if (!(second instanceof MethodInsnNode mi && "markForUpdate".equals(mi.name) && "()V".equals(mi.desc))) {
            throw new IllegalStateException("TileCaner.tickingRequest missing entry markForUpdate()");
        }
        mn.instructions.remove(first);
        mn.instructions.remove(second);

        // Replace trailing GETSTATIC FASTER; ARETURN with sync check + hasJob() ? FASTER : SLEEP
        AbstractInsnNode ret = lastRealInsn(mn);
        if (!(ret != null && ret.getOpcode() == ARETURN)) {
            throw new IllegalStateException("TileCaner.tickingRequest missing trailing ARETURN");
        }
        AbstractInsnNode prev = prevRealInsn(ret);
        if (!(prev instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && TICK_MOD.equals(fi.owner) && "FASTER".equals(fi.name))) {
            throw new IllegalStateException("TileCaner.tickingRequest missing trailing FASTER");
        }
        LabelNode lSleep = new LabelNode();
        InsnList tail = new InsnList();
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new MethodInsnNode(INVOKESPECIAL, cn.name, METHOD_SYNC_CHECK, "()V", false));
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "hasJob", "()Z", false));
        tail.add(new JumpInsnNode(IFEQ, lSleep));
        tail.add(new FieldInsnNode(GETSTATIC, TICK_MOD, "FASTER", TICK_MOD_DESC));
        tail.add(new InsnNode(ARETURN));
        tail.add(lSleep);
        tail.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, GRID_NODE, INTEGER}, 0, new Object[]{}));
        tail.add(new FieldInsnNode(GETSTATIC, TICK_MOD, "SLEEP", TICK_MOD_DESC));
        tail.add(new InsnNode(ARETURN));

        mn.instructions.insertBefore(prev, tail);
        mn.instructions.remove(prev);
        mn.instructions.remove(ret);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, FIELD_LAST_SYNC, ITEM_STACK_DESC, null, null));
        cn.methods.add(makeItemSyncHelper(cn.name, "container", true));
        return true;
    }

    // 3b. TileCrystalFixer
    private static boolean patchTileCrystalFixer(ClassNode cn) {
        if (hasField(cn, FIELD_LAST_SYNC, ITEM_STACK_DESC)) return false;
        MethodNode mn = requireMethod(cn, "tickingRequest", "(L" + GRID_NODE + ";I)" + TICK_MOD_DESC);

        AbstractInsnNode first = firstRealInsn(mn);
        if (!(first instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0)) {
            throw new IllegalStateException("TileCrystalFixer.tickingRequest unexpected entry");
        }
        AbstractInsnNode second = nextRealInsn(first);
        if (!(second instanceof MethodInsnNode mi && "markForUpdate".equals(mi.name) && "()V".equals(mi.desc))) {
            throw new IllegalStateException("TileCrystalFixer.tickingRequest missing entry markForUpdate()");
        }
        mn.instructions.remove(first);
        mn.instructions.remove(second);

        AbstractInsnNode ret = lastRealInsn(mn);
        if (!(ret != null && ret.getOpcode() == ARETURN)) {
            throw new IllegalStateException("TileCrystalFixer.tickingRequest missing trailing ARETURN");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new MethodInsnNode(INVOKESPECIAL, cn.name, METHOD_SYNC_CHECK, "()V", false));
        mn.instructions.insertBefore(ret, call);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, FIELD_LAST_SYNC, ITEM_STACK_DESC, null, null));
        cn.methods.add(makeItemSyncHelper(cn.name, "inv", true));
        return true;
    }

    // 3c. TileCircuitCutter
    private static boolean patchTileCircuitCutter(ClassNode cn) {
        if (hasField(cn, "oalgo$optSyncInit", "Z")) return false;

        // Fix fastUpdate() flag 1 (UPDATE_NEIGHBORS) -> 2 (UPDATE_CLIENTS)
        MethodNode fu = requireMethod(cn, "fastUpdate", "()V");
        boolean flagFixed = false;
        for (AbstractInsnNode insn = fu.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "sendBlockUpdated".equals(mi.name)) {
                AbstractInsnNode prev = prevRealInsn(mi);
                if (prev != null && prev.getOpcode() == ICONST_1) {
                    fu.instructions.set(prev, new InsnNode(ICONST_2));
                    flagFixed = true;
                }
            }
        }
        if (!flagFixed) {
            throw new IllegalStateException("TileCircuitCutter.fastUpdate missing ICONST_1 before sendBlockUpdated");
        }

        // Remove unconditional fastUpdate() call inside tickingRequest and call dirty-gated helper before ARETURN
        MethodNode tr = requireMethod(cn, "tickingRequest", "(L" + GRID_NODE + ";I)" + TICK_MOD_DESC);
        boolean removed = false;
        for (AbstractInsnNode insn = tr.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "fastUpdate".equals(mi.name) && "()V".equals(mi.desc)) {
                AbstractInsnNode prev = prevRealInsn(mi);
                if (!(prev instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0)) {
                    throw new IllegalStateException("TileCircuitCutter.tickingRequest unexpected fastUpdate receiver");
                }
                tr.instructions.remove(prev);
                tr.instructions.remove(mi);
                removed = true;
                break;
            }
        }
        if (!removed) {
            throw new IllegalStateException("TileCircuitCutter.tickingRequest missing fastUpdate() call");
        }
        AbstractInsnNode ret = lastRealInsn(tr);
        if (!(ret != null && ret.getOpcode() == ARETURN)) {
            throw new IllegalStateException("TileCircuitCutter.tickingRequest missing trailing ARETURN");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new MethodInsnNode(INVOKESPECIAL, cn.name, METHOD_SYNC_CHECK, "()V", false));
        tr.instructions.insertBefore(ret, call);

        String o = cn.name;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$optSyncInit", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$optLastWorking", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$optLastProgress", "D", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_TRANSIENT | ACC_SYNTHETIC, "oalgo$optLastInput", ITEM_STACK_DESC, null, null));

        // private void oalgo$optSyncIfChanged()
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, METHOD_SYNC_CHECK, "()V", null, null);
        InsnList il = m.instructions;
        LabelNode lDoSync = new LabelNode();
        LabelNode lCheckItem = new LabelNode();
        LabelNode lRet = new LabelNode();

        // ItemStack cur = this.input.getStackInSlot(0);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "input", "L" + AE_INV + ";"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AE_INV, "getStackInSlot", "(I)" + ITEM_STACK_DESC, false));
        il.add(new VarInsnNode(ASTORE, 1));

        // if (!this.oalgo$optSyncInit || this.isWorking != this.oalgo$optLastWorking) goto lDoSync;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "oalgo$optSyncInit", "Z"));
        il.add(new JumpInsnNode(IFEQ, lDoSync));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "isWorking", "Z"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "oalgo$optLastWorking", "Z"));
        il.add(new JumpInsnNode(IF_ICMPNE, lDoSync));

        // if (Double.doubleToLongBits(progress) != Double.doubleToLongBits(lastProgress)) goto lDoSync;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "progress", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "doubleToLongBits", "(D)J", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "oalgo$optLastProgress", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "doubleToLongBits", "(D)J", false));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFNE, lDoSync));

        // ItemStack last = this.oalgo$optLastInput;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "oalgo$optLastInput", ITEM_STACK_DESC));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lDoSync));

        // if (cur.isEmpty() && last.isEmpty()) return;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckItem));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lRet));

        // lCheckItem
        il.add(lCheckItem);
        il.add(new FrameNode(F_FULL, 3, new Object[]{o, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lDoSync));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(" + ITEM_STACK_DESC + ITEM_STACK_DESC + ")Z", false));
        il.add(new JumpInsnNode(IFNE, lRet));

        // lDoSync
        il.add(lDoSync);
        il.add(new FrameNode(F_FULL, 2, new Object[]{o, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTFIELD, o, "oalgo$optSyncInit", "Z"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "isWorking", "Z"));
        il.add(new FieldInsnNode(PUTFIELD, o, "oalgo$optLastWorking", "Z"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "progress", "D"));
        il.add(new FieldInsnNode(PUTFIELD, o, "oalgo$optLastProgress", "D"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "copy", "()" + ITEM_STACK_DESC, false));
        il.add(new FieldInsnNode(PUTFIELD, o, "oalgo$optLastInput", ITEM_STACK_DESC));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, o, "fastUpdate", "()V", false));

        // lRet (merge reachable from both 2-local lDoSync and 3-local checks)
        il.add(lRet);
        il.add(new FrameNode(F_FULL, 2, new Object[]{o, ITEM_STACK}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        cn.methods.add(m);
        return true;
    }

    // 4a. NetworkCraftingProviders: public synthetic Set<IGridNode> oalgo$optGetProviderNodes()
    private static boolean patchNetworkCraftingProviders(ClassNode cn) {
        if (hasMethod(cn, METHOD_GET_NODES, "()Ljava/util/Set;")) return false;
        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, METHOD_GET_NODES, "()Ljava/util/Set;", null, null);
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new FieldInsnNode(GETFIELD, NCP, "craftingProviders", "Ljava/util/Map;"));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
        m.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(m);
        return true;
    }

    // 4b. CraftingService: public synthetic Set<IGridNode> oalgo$optGetProviderNodes()
    private static boolean patchCraftingService(ClassNode cn) {
        if (hasMethod(cn, METHOD_GET_NODES, "()Ljava/util/Set;")) return false;
        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNTHETIC, METHOD_GET_NODES, "()Ljava/util/Set;", null, null);
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new FieldInsnNode(GETFIELD, CS, "craftingProviders", "L" + NCP + ";"));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NCP, METHOD_GET_NODES, "()Ljava/util/Set;", false));
        m.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(m);
        return true;
    }

    // 4c. PatternOrdering: zero-alloc pre-check in userPatternsFirst + static helper for CraftingServiceMixin
    private static boolean patchPatternOrdering(ClassNode cn) {
        if (hasMethod(cn, METHOD_HAS_GEN, "(Ljava/util/Collection;)Z")) return false;
        MethodNode upf = requireMethod(cn, "userPatternsFirst", "(Ljava/util/Collection;)Ljava/util/Collection;");

        // Find the IF_ICMPGE right after size() / iconst_2
        JumpInsnNode cmp = null;
        for (AbstractInsnNode insn = upf.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPGE) {
                cmp = ji;
                break;
            }
        }
        if (cmp == null) {
            throw new IllegalStateException("PatternOrdering.userPatternsFirst missing IF_ICMPGE");
        }
        LabelNode origTarget = cmp.label;
        LabelNode newCheck = new LabelNode();
        cmp.label = newCheck;

        InsnList guard = new InsnList();
        guard.add(newCheck);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKESTATIC, PO, METHOD_HAS_GEN, "(Ljava/util/Collection;)Z", false));
        guard.add(new JumpInsnNode(IFNE, origTarget));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new InsnNode(ARETURN));
        upf.instructions.insertBefore(origTarget, guard);

        // private static synthetic boolean oalgo$optHasGenerated(Collection)
        MethodNode hg = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, METHOD_HAS_GEN, "(Ljava/util/Collection;)Z", null, null);
        InsnList hi = hg.instructions;
        LabelNode hLoop = new LabelNode();
        LabelNode hFalse = new LabelNode();
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        hi.add(new VarInsnNode(ASTORE, 1));
        hi.add(hLoop);
        hi.add(new FrameNode(F_FULL, 2, new Object[]{"java/util/Collection", "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(IFEQ, hFalse));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(CHECKCAST, PAT));
        hi.add(new MethodInsnNode(INVOKESTATIC, PE, "isGenerated", "(L" + PAT + ";)Z", false));
        hi.add(new JumpInsnNode(IFEQ, hLoop));
        hi.add(new InsnNode(ICONST_1));
        hi.add(new InsnNode(IRETURN));
        hi.add(hFalse);
        hi.add(new FrameNode(F_FULL, 2, new Object[]{"java/util/Collection", "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new InsnNode(IRETURN));
        cn.methods.add(hg);

        // public static synthetic void oalgo$optRefreshStaleRecursive(CraftingService)
        MethodNode rs = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, METHOD_REFRESH_STALE, "(L" + CS + ";)V", null, null);
        InsnList ri = rs.instructions;
        LabelNode rCpuLoop = new LabelNode();
        LabelNode rCpuDone = new LabelNode();
        LabelNode rNodeLoop = new LabelNode();
        LabelNode rNodeNext = new LabelNode();
        LabelNode rNodeDone = new LabelNode();
        LabelNode rHaveList = new LabelNode();
        LabelNode rRefreshLoop = new LabelNode();
        LabelNode rEnd = new LabelNode();

        // for (ICraftingCPU cpu : service.getCpus()) if (cpu.isBusy()) return;
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, CS, "getCpus", "()Lcom/google/common/collect/ImmutableSet;", false));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, "com/google/common/collect/ImmutableSet", "iterator", "()Lcom/google/common/collect/UnmodifiableIterator;", false));
        ri.add(new VarInsnNode(ASTORE, 1));
        ri.add(rCpuLoop);
        ri.add(new FrameNode(F_FULL, 2, new Object[]{CS, "java/util/Iterator"}, 0, new Object[]{}));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ri.add(new JumpInsnNode(IFEQ, rCpuDone));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ri.add(new TypeInsnNode(CHECKCAST, CRAFT_CPU));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, CRAFT_CPU, "isBusy", "()Z", true));
        ri.add(new JumpInsnNode(IFEQ, rCpuLoop));
        ri.add(new InsnNode(RETURN));

        // ArrayList<IGridNode> stale = null;
        ri.add(rCpuDone);
        ri.add(new FrameNode(F_FULL, 1, new Object[]{CS}, 0, new Object[]{}));
        ri.add(new InsnNode(ACONST_NULL));
        ri.add(new VarInsnNode(ASTORE, 1)); // stale

        // for (IGridNode node : service.oalgo$optGetProviderNodes())
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, CS, METHOD_GET_NODES, "()Ljava/util/Set;", false));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ri.add(new VarInsnNode(ASTORE, 2)); // it
        ri.add(rNodeLoop);
        ri.add(new FrameNode(F_FULL, 3, new Object[]{CS, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        ri.add(new VarInsnNode(ALOAD, 2));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ri.add(new JumpInsnNode(IFEQ, rNodeDone));
        ri.add(new VarInsnNode(ALOAD, 2));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ri.add(new TypeInsnNode(CHECKCAST, GRID_NODE));
        ri.add(new VarInsnNode(ASTORE, 3)); // node
        ri.add(new VarInsnNode(ALOAD, 3));
        ri.add(new org.objectweb.asm.tree.LdcInsnNode(org.objectweb.asm.Type.getObjectType(CRAFT_PROV)));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, GRID_NODE, "getService", "(Ljava/lang/Class;)Lappeng/api/networking/IGridNodeService;", true));
        ri.add(new VarInsnNode(ASTORE, 4)); // provider
        ri.add(new VarInsnNode(ALOAD, 4));
        ri.add(new TypeInsnNode(INSTANCEOF, RRP));
        ri.add(new JumpInsnNode(IFEQ, rNodeNext));
        ri.add(new VarInsnNode(ALOAD, 4));
        ri.add(new TypeInsnNode(CHECKCAST, RRP));
        ri.add(new MethodInsnNode(INVOKEINTERFACE, RRP, "recursiveAE2$refreshStalePatterns", "()Z", true));
        ri.add(new JumpInsnNode(IFEQ, rNodeNext));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new JumpInsnNode(IFNONNULL, rHaveList));
        ri.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        ri.add(new InsnNode(DUP));
        ri.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ri.add(new VarInsnNode(ASTORE, 1));
        ri.add(rHaveList);
        ri.add(new FrameNode(F_FULL, 4, new Object[]{CS, "java/util/ArrayList", "java/util/Iterator", GRID_NODE}, 0, new Object[]{}));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new VarInsnNode(ALOAD, 3));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ri.add(new InsnNode(POP));
        ri.add(rNodeNext);
        ri.add(new FrameNode(F_FULL, 3, new Object[]{CS, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        ri.add(new JumpInsnNode(GOTO, rNodeLoop));

        // if (stale != null) for (int i = 0, n = stale.size(); i < n; i++) service.refreshNodeCraftingProvider(stale.get(i));
        ri.add(rNodeDone);
        ri.add(new FrameNode(F_FULL, 2, new Object[]{CS, "java/util/ArrayList"}, 0, new Object[]{}));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new JumpInsnNode(IFNULL, rEnd));
        ri.add(new InsnNode(ICONST_0));
        ri.add(new VarInsnNode(ISTORE, 2)); // i
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        ri.add(new VarInsnNode(ISTORE, 3)); // n
        ri.add(rRefreshLoop);
        ri.add(new FrameNode(F_FULL, 4, new Object[]{CS, "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
        ri.add(new VarInsnNode(ILOAD, 2));
        ri.add(new VarInsnNode(ILOAD, 3));
        ri.add(new JumpInsnNode(IF_ICMPGE, rEnd));
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new VarInsnNode(ILOAD, 2));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(CHECKCAST, GRID_NODE));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, CS, "refreshNodeCraftingProvider", "(L" + GRID_NODE + ";)V", false));
        ri.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
        ri.add(new JumpInsnNode(GOTO, rRefreshLoop));

        ri.add(rEnd);
        ri.add(new FrameNode(F_FULL, 2, new Object[]{CS, "java/util/ArrayList"}, 0, new Object[]{}));
        ri.add(new InsnNode(RETURN));
        cn.methods.add(rs);
        return true;
    }

    // 4d. CraftingServiceMixin.refreshStaleRecursivePatterns
    private static boolean patchCraftingServiceMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "refreshStaleRecursivePatterns", null);
        // Check if already patched
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && PO.equals(mi.owner) && METHOD_REFRESH_STALE.equals(mi.name)) {
                return false;
            }
        }
        // Find CHECKCAST appeng/me/service/CraftingService followed by ASTORE <slot>
        AbstractInsnNode castNode = null;
        int serviceSlot = -1;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && CS.equals(ti.desc)) {
                AbstractInsnNode nx = nextRealInsn(ti);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == ASTORE) {
                    castNode = nx;
                    serviceSlot = vi.var;
                    break;
                }
            }
        }
        if (castNode == null) {
            throw new IllegalStateException("CraftingServiceMixin.refreshStaleRecursivePatterns missing CraftingService ASTORE");
        }
        // Remove everything after castNode
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        Set<LabelNode> removedLabels = new HashSet<>();
        for (AbstractInsnNode cur = castNode.getNext(); cur != null; cur = cur.getNext()) {
            toRemove.add(cur);
            if (cur instanceof LabelNode ln) removedLabels.add(ln);
        }
        for (AbstractInsnNode cur : toRemove) {
            mn.instructions.remove(cur);
        }
        if (mn.localVariables != null) {
            List<LocalVariableNode> keep = new ArrayList<>();
            for (LocalVariableNode lv : mn.localVariables) {
                if (!removedLabels.contains(lv.start) && !removedLabels.contains(lv.end)) {
                    keep.add(lv);
                }
            }
            mn.localVariables = keep;
        }
        mn.instructions.add(new VarInsnNode(ALOAD, serviceSlot));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, PO, METHOD_REFRESH_STALE, "(L" + CS + ";)V", false));
        mn.instructions.add(new InsnNode(RETURN));
        return true;
    }

    // 5. SuperAssemblerMatrixFrameBlockEntity.refreshLoadedFrameModels() -> self-only refresh
    private static boolean patchSuperMatrixFrame(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "refreshLoadedFrameModels", "()V");
        boolean hasLoop = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "getBlockEntity".equals(mi.name)) {
                hasLoop = true;
                break;
            }
        }
        if (!hasLoop) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        String o = cn.name;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, o, "requestModelDataUpdate", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, o, "getBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, o, "worldPosition", "L" + BLOCK_POS + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "sendBlockUpdated", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + BLOCK_STATE + ";I)V", false));
        il.add(new InsnNode(RETURN));
        return true;
    }

    private static AbstractInsnNode firstRealInsn(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode nextRealInsn(AbstractInsnNode start) {
        for (AbstractInsnNode n = start.getNext(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode prevRealInsn(AbstractInsnNode start) {
        for (AbstractInsnNode n = start.getPrevious(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode lastRealInsn(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }
}
"""


def _png_size(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))


def _downscale_aipatternforge_exact(raw: bytes, entry_name: str) -> bytes | None:
    sz = _png_size(raw)
    if sz == (16, 16):
        return None
    if sz != (1536, 1536):
        raise RuntimeError(f"Unexpected dimensions {sz} for {entry_name}")
    from PIL import Image, ImageChops

    img = Image.open(io.BytesIO(raw))
    small = img.resize((16, 16), Image.Resampling.NEAREST)
    up = small.resize(img.size, Image.Resampling.NEAREST)
    diff = ImageChops.difference(up.convert("RGBA"), img.convert("RGBA")).getbbox()
    if diff is not None:
        raise RuntimeError(f"Lossless NN roundtrip failed on {entry_name}: diff bbox={diff}")
    buf = io.BytesIO()
    small.save(buf, format="PNG", optimize=True, compress_level=9)
    return buf.getvalue()


def _find_dup_guide_pngs(zf: zipfile.ZipFile) -> list[str]:
    names = set(zf.namelist())
    sha_cache: dict[str, str] = {}

    def entry_sha(fn: str) -> str:
        val = sha_cache.get(fn)
        if val is None:
            val = hashlib.sha256(zf.read(fn)).hexdigest()
            sha_cache[fn] = val
        return val

    dups: list[str] = []
    for fn in sorted(names):
        m = LOCALE_GUIDE_PNG_RE.match(fn)
        if not m:
            continue
        root_fn = f"{m.group(1)}/{m.group(2)}"
        if root_fn in names and entry_sha(fn) == entry_sha(root_fn):
            dups.append(fn)
    return dups


def _compile_helper(td: Path, asm_cp: str) -> str:
    javac, java_exe = find_java_tools()
    src = td / "PatchOptAe2264.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(td), str(src)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed compiling PatchOptAe2264.java:\n{res.stdout}")
    return java_exe


def _process_jar(jar_path: Path, apply: bool, asm_dir: Path | None) -> int:
    if not jar_path.is_file():
        print(f"MISSING JAR: {jar_path}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(asm_dir)
    pending: list[str] = []
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()

    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        java_exe = _compile_helper(td, asm_cp)
        run_cp = f"{td}{os.pathsep}{asm_cp}"

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [e for e in ALL_BYTECODE_TARGETS if e not in names]
            if missing:
                print(f"MISSING TARGETS in {jar_path.name}: {missing}", file=sys.stderr)
                return 2

            # 1. Bytecode targets
            mode = "apply" if apply else "check"
            for entry in ALL_BYTECODE_TARGETS:
                in_cls = td / "in.class"
                out_cls = td / "out.class"
                if out_cls.exists():
                    out_cls.unlink()
                in_cls.write_bytes(zf.read(entry))
                res = subprocess.run(
                    [java_exe, "-cp", run_cp, "PatchOptAe2264", mode, str(in_cls), str(out_cls)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if res.returncode != 0:
                    print(f"ERROR on {entry}:\n{res.stdout}", file=sys.stderr)
                    return 1
                line = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
                if line.startswith("PENDING:"):
                    pending.append(f"class:{entry}")
                elif line.startswith("PATCHED:"):
                    replacements[entry] = out_cls.read_bytes()
                elif not line.startswith("NOOP:"):
                    raise RuntimeError(f"Unexpected helper output for {entry}: {res.stdout}")

            # 2. aipatternforge 1536x1536 -> exact lossless 16x16
            ai_pngs = sorted(
                fn for fn in names if fn.startswith(AIPATTERNFORGE_PREFIX) and fn.endswith(".png")
            )
            if len(ai_pngs) != AIPATTERNFORGE_COUNT:
                print(f"UNEXPECTED aipatternforge PNG count: {len(ai_pngs)} != {AIPATTERNFORGE_COUNT}", file=sys.stderr)
                return 2
            for fn in ai_pngs:
                raw = zf.read(fn)
                sz = _png_size(raw)
                if sz != (16, 16):
                    if not apply:
                        pending.append(f"png:{fn}({sz})")
                    else:
                        new_png = _downscale_aipatternforge_exact(raw, fn)
                        if new_png is not None:
                            replacements[fn] = new_png

            # 3. GuideME lossless duplicate localized PNG removal
            dup_guides = _find_dup_guide_pngs(zf)
            if dup_guides:
                if not apply:
                    pending.append(f"guide_dups:{len(dup_guides)}")
                else:
                    removals.update(dup_guides)

    if not apply:
        if pending:
            print(f"PENDING ({len(pending)} items) in {jar_path.name}:")
            for item in pending[:20]:
                print(f"  - {item}")
            return 1
        print(f"OK (already patched): {jar_path.name}")
        return 0

    if not replacements and not removals:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        removed_sigs = 0
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if fn in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {fn}")
                    seen.add(fn)
                    if is_signature_entry(fn):
                        removed_sigs += 1
                        continue
                    if fn in removals:
                        continue
                    ni = zipfile.ZipInfo(fn, date_time=info.date_time)
                    if fn.endswith(".jar") and (fn.startswith("META-INF/jarjar/") or fn.startswith("META-INF/thunderbolt/")):
                        ni.compress_type = zipfile.ZIP_STORED
                    elif info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        ni.compress_type = zipfile.ZIP_STORED
                    else:
                        ni.compress_type = zipfile.ZIP_DEFLATED
                    ni.external_attr = info.external_attr
                    ni.internal_attr = info.internal_attr
                    ni.create_system = info.create_system
                    ni.comment = info.comment
                    ni.extra = info.extra
                    data = replacements[fn] if fn in replacements else zin.read(fn)
                    zout.writestr(ni, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    except BaseException:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass
        raise

    print(
        f"PATCHED: {jar_path.name} "
        f"(replaced={len(replacements)}, removed={len(removals)}, sigs_stripped={removed_sigs}, "
        f"size={jar_path.stat().st_size}, sha256={sha256_file(jar_path)})"
    )
    return 0


def _resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / JAR_NAME
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimization & bugfix patcher for AE2-Suite-26.4.jar")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether AE2-Suite-26.4.jar is already patched")
    mode.add_argument("--apply", action="store_true", help="Apply all optimizations/fixes atomically")
    parser.add_argument("--mods", type=Path, help="Mods directory containing AE2-Suite-26.4.jar")
    parser.add_argument("--jar", type=Path, help="Direct path to AE2-Suite-26.4.jar")
    parser.add_argument("--asm-dir", type=Path, help="Optional OW2 ASM 9.x directory")
    parser.add_argument("target", nargs="?", type=Path, help="Optional jar or mods directory path")
    args = parser.parse_args()

    raw_target = args.jar or args.mods or args.target
    if raw_target is None:
        parser.error("Provide --mods <dir>, --jar <file>, or a positional path")
    jar_path = _resolve_jar(raw_target)
    return _process_jar(jar_path, apply=bool(args.apply), asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
