#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 29 (MC 26.4 / NeoForge 26.4).

Fixes real, proven runtime dupe, item-void, NPE, and debug-spam bugs missed in Wave 3:
  1. Draconic-Suite-26.4.jar:
     - `codechicken/lib/inventory/container/modular/ModularGuiContainerMenu`:
       Call `slot.set(itemStack2)` before `slot.setChanged()` in both stack-merge branches of
       `moveItemStackTo`, and `slot.set(stack)` before `slot.setChanged()` in the partial-move
       `else` branch of `quickMoveStack` (fixes P0 item void & infinite item duplication under
       NeoForge 26.4 `ModularSlot$HandlerContainer` copy semantics where `ItemUtil.getStack`
       returns a fresh copy).
     - `codechicken/lib/inventory/container/ContainerExtended`:
       Same `slot.set(...)` fix before `slot.setChanged()` in both merge branches of
       `moveItemStackTo` and the partial-move `else` branch of `quickMoveStack`.
     - `com/brandon3055/draconicevolution/api/modules/lib/ModuleHostContainer`:
       In `quickMoveModule`, call `slot.set(stack)` + `slot.setChanged()` after `stack.shrink(1)`
       (fixes P0 infinite module duplication when shift-clicking out of copy-returning slots).
     - `com/brandon3055/draconicevolution/inventory/ReactorMenu`:
       In `clicked`, clamp `free = Math.max(0, maxFuel - installedFuel)` right after computing
       `free` (fixes BOTH remaining negative-`insert` bugs missed by Wave 3: negative
       `reactableFuel.add(insert * value)` AND Chaos Fragment duplication + negative
       `convertedFuel.add(insert * value)` via `heldStack.shrink(insert)`).
  2. Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
     - `committee/nova/mods/avaritia/common/tile/NeutronCollectorTile`:
       In `getSlotsForFace`, change fallback `new int[1]` (returns `{0}`, exposing output slot
       on `OFF` faces) to `new int[0]`.
     - `committee/nova/mods/avaritia/common/item/tools/infinity/InfinityAxeItem`:
       In `onLeftClickEntity`, determine the defending player's blocking `EquipmentSlot` via
       `oalgo$blockingSlot(ServerPlayer, ItemStack)` instead of hardcoded `EquipmentSlot.OFFHAND`
       (prevents deleting a player's offhand Totem/Infinity item when breaking a mainhand shield).
  3. McJty-Suite-26.4.jar:
     - `mcjty/rftoolsbuilder/modules/mover/blocks/VehicleBuilderTileEntity`:
       In `copyVehicle`, null-guard `ServerLevel world = LevelTools.getLevel(...)` before
       calling `getBlocks` (fixes guaranteed NPE for unloaded/removed Space Chamber dimensions);
       in `getBlocks`, remove the two leftover `System.out.println` debug prints.
     - `mcjty/rftoolsutility/modules/teleporter/blocks/DialingDeviceTileEntity`:
       In `checkStatus`, remove the leftover `System.out.println("powerPercentage = ...")` spam.
     - `mcjty/lib/network/PacketContainerDataToClient`:
       In `lambda$handle$0`, null-guard `SafeClientTools.getClientPlayer()` before reading
       `containerMenu` (prevents client NPE if packet arrives during disconnect/world unload).
  4. epic-knights-26.4.jar:
     - `com/magistuarmory/item/LanceItem`:
       In `onHurtEntity`, replace the `maxDamage - 1` `this.onBroken(player)` call with helper
       `oalgo$handleLowDurabilityBreak(Player, ItemStack)` which guards `!player.isCreative()`
       and calls `this.onBroken(player); stack.setCount(0); stack.setDamageValue(0);` (fixes P0
       infinite stick/iron/gold/diamond/netherite/steel ingot duplication on every hit with a
       1-durability lance; keeps 1 direct `onBroken` call so Wave 3 `v25_slice34 --check` stays 0).

(`armoroftheages-neoforge-26.4-1.8.0.jar` was audited and is CLEAN.)

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
frames; NEVER `ClassWriter.COMPUTE_FRAMES`), verified with `CheckClassAdapter` + `BasicVerifier`.
Preserves `ZIP_STORED` on nested `.jar` entries and strips stale signature entries.

Usage:
  python port/tools/patch_swarm_w4_slice29_26_4.py --check <jar_or_dir> [...]
  python port/tools/patch_swarm_w4_slice29_26_4.py --apply <jar_or_dir> [...]
  python port/tools/patch_swarm_w4_slice29_26_4.py --self-test <jar_or_dir> [...]
Exit code: 0 patched/up-to-date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

ASM_LIBS = [
    Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm"),
    Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm"),
    Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
]

TARGET_CLASSES = {
    "draconic": [
        "codechicken/lib/inventory/container/modular/ModularGuiContainerMenu.class",
        "codechicken/lib/inventory/container/ContainerExtended.class",
        "com/brandon3055/draconicevolution/api/modules/lib/ModuleHostContainer.class",
        "com/brandon3055/draconicevolution/inventory/ReactorMenu.class",
    ],
    "avaritia": [
        "committee/nova/mods/avaritia/common/tile/NeutronCollectorTile.class",
        "committee/nova/mods/avaritia/common/item/tools/infinity/InfinityAxeItem.class",
    ],
    "mcjty": [
        "mcjty/rftoolsbuilder/modules/mover/blocks/VehicleBuilderTileEntity.class",
        "mcjty/rftoolsutility/modules/teleporter/blocks/DialingDeviceTileEntity.class",
        "mcjty/lib/network/PacketContainerDataToClient.class",
    ],
    "epic-knights": [
        "com/magistuarmory/item/LanceItem.class",
    ],
}

ALL_KNOWN_FILENAMES = {
    "draconic-suite-26.4.jar": "draconic",
    "re-avaritia-neoforge-26.4-1.4.4-release.jar": "avaritia",
    "mcjty-suite-26.4.jar": "mcjty",
    "epic-knights-26.4.jar": "epic-knights",
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class Slice29W4Patcher {
    static final String SLOT = "net/minecraft/world/inventory/Slot";
    static final String ITEMSTACK = "net/minecraft/world/item/ItemStack";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String EQUIP_SLOT = "net/minecraft/world/entity/EquipmentSlot";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";

    static ClassNode read(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : check.methods) {
            analyzer.analyze(check.name, m);
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && p.getOpcode() == -1) p = p.getPrevious();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && p.getOpcode() == -1) p = p.getNext();
        return p;
    }

    static boolean isSlotSet(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
                && mi.owner.equals(SLOT)
                && mi.name.equals("set")
                && mi.desc.equals("(L" + ITEMSTACK + ";)V");
    }

    static boolean isSlotSetChanged(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
                && mi.owner.equals(SLOT)
                && mi.name.equals("setChanged")
                && mi.desc.equals("()V");
    }

    static boolean insertSlotSetBeforeSetChanged(MethodNode m, int slotVar, int stackVar, boolean apply, int expectedCount) {
        List<MethodInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isSlotSetChanged(n)) continue;
            AbstractInsnNode loadSlot = prevReal(n);
            if (!(loadSlot instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == slotVar)) continue;
            AbstractInsnNode before = prevReal(loadSlot);
            if (isSlotSet(before)) continue; // already patched
            // Skip the empty-slot set(...) + setChanged() case in moveItemStackTo
            if (before instanceof LabelNode) continue;
            if (before != null && before.getOpcode() == Opcodes.GOTO) continue;
            targets.add((MethodInsnNode) n);
        }
        // Fallback: identify exact unpatched sites even when preceded by a label via looking at preceding insn pattern
        if (targets.isEmpty() && expectedCount > 0) {
            return false;
        }
        if (targets.size() != expectedCount) {
            throw new IllegalStateException("Unexpected setChanged target count in " + m.name + m.desc + ": got " + targets.size() + " expected " + expectedCount);
        }
        if (!apply) return true;
        for (MethodInsnNode sc : targets) {
            AbstractInsnNode loadSlot = prevReal(sc);
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, slotVar));
            ins.add(new VarInsnNode(Opcodes.ALOAD, stackVar));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "set", "(L" + ITEMSTACK + ";)V", false));
            m.instructions.insertBefore(loadSlot, ins);
        }
        return true;
    }

    static int findStackVarForSetCount(MethodNode m, MethodInsnNode sc) {
        // Walk backwards inside the block to find the ItemStack.setCount(...) call
        for (AbstractInsnNode p = sc.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof MethodInsnNode mi && mi.owner.equals(ITEMSTACK) && mi.name.equals("setCount")) {
                AbstractInsnNode arg = prevReal(mi);
                // handle `invokevirtual` / `invokestatic` / `iload` / `iconst` / `aload`
                if (arg instanceof VarInsnNode a1 && a1.getOpcode() == Opcodes.ALOAD) return a1.var;
                AbstractInsnNode a2 = prevReal(arg);
                if (a2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) return v.var;
                AbstractInsnNode a3 = a2 == null ? null : prevReal(a2);
                if (a3 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) return v.var;
                // Search backwards up to 8 real insns for ALOAD
                AbstractInsnNode q = prevReal(mi);
                for (int k = 0; k < 8 && q != null; k++, q = prevReal(q)) {
                    if (q instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var != 0 && v.var != 1) {
                        return v.var;
                    }
                }
                break;
            }
        }
        return -1;
    }

    static boolean patchQuickMoveAndMoveItem(ClassNode cn, String moveDesc, boolean apply) {
        boolean changed = false;

        // 1. quickMoveStack: in the `else` branch right before `slot.setChanged()`, insert `slot.set(stack)`
        MethodNode qm = findMethod(cn, "quickMoveStack", "(L" + PLAYER + ";I)L" + ITEMSTACK + ";");
        List<AbstractInsnNode> qmTargets = new ArrayList<>();
        int qmSlotVar = -1;
        int qmStackVar = -1;
        for (AbstractInsnNode n = qm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(SLOT) && mi.name.equals("getItem") && qmStackVar < 0) {
                AbstractInsnNode ld = prevReal(mi);
                AbstractInsnNode st = nextReal(mi);
                if (ld instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD
                        && st instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ASTORE) {
                    qmSlotVar = v1.var;
                    qmStackVar = v2.var;
                }
            }
            if (isSlotSetChanged(n) && qmSlotVar >= 0) {
                AbstractInsnNode ld = prevReal(n);
                if (ld instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == qmSlotVar) {
                    if (!isSlotSet(prevReal(ld))) {
                        qmTargets.add(ld);
                    }
                }
            }
        }
        if (qmSlotVar < 0 || qmStackVar < 0) {
            throw new IllegalStateException("Could not locate slot/stack locals in " + cn.name + ".quickMoveStack");
        }
        if (!qmTargets.isEmpty()) {
            if (qmTargets.size() != 1) {
                throw new IllegalStateException("Expected 1 quickMoveStack setChanged in " + cn.name + ", got " + qmTargets.size());
            }
            changed = true;
            if (apply) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, qmSlotVar));
                ins.add(new VarInsnNode(Opcodes.ALOAD, qmStackVar));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "set", "(L" + ITEMSTACK + ";)V", false));
                qm.instructions.insertBefore(qmTargets.get(0), ins);
            }
        }

        // 2. moveItemStackTo: in BOTH merge branches (immediately after `slotStack.setCount(...)`), insert `slot.set(slotStack)`
        MethodNode mv = findMethod(cn, "moveItemStackTo", moveDesc);
        int mvSlotVar = -1;
        int mvStackVar = -1;
        List<AbstractInsnNode> mvTargets = new ArrayList<>();
        for (AbstractInsnNode n = mv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(SLOT) && mi.name.equals("getItem") && mvStackVar < 0) {
                AbstractInsnNode ld = prevReal(mi);
                AbstractInsnNode st = nextReal(mi);
                if (ld instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD
                        && st instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ASTORE) {
                    mvSlotVar = v1.var;
                    mvStackVar = v2.var;
                }
            }
            if (isSlotSetChanged(n) && mvSlotVar >= 0 && mvStackVar >= 0) {
                AbstractInsnNode ld = prevReal(n);
                if (ld instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == mvSlotVar) {
                    AbstractInsnNode prev = prevReal(ld);
                    if (prev instanceof MethodInsnNode pmi && pmi.owner.equals(ITEMSTACK) && pmi.name.equals("setCount")) {
                        mvTargets.add(ld);
                    }
                }
            }
        }
        if (mvSlotVar < 0 || mvStackVar < 0) {
            throw new IllegalStateException("Could not locate slot/stack locals in " + cn.name + ".moveItemStackTo");
        }
        if (!mvTargets.isEmpty()) {
            if (mvTargets.size() != 2) {
                throw new IllegalStateException("Expected 2 moveItemStackTo merge setChanged sites in " + cn.name + ", got " + mvTargets.size());
            }
            changed = true;
            if (apply) {
                for (AbstractInsnNode ld : mvTargets) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, mvSlotVar));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, mvStackVar));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "set", "(L" + ITEMSTACK + ";)V", false));
                    mv.instructions.insertBefore(ld, ins);
                }
            }
        }
        return changed;
    }

    static boolean patchModuleHostContainer(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "quickMoveModule",
                "(Lcom/brandon3055/draconicevolution/api/capability/ModuleHost;L" + PLAYER + ";L" + SLOT + ";)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isSlotSet(n)) return false;
        }
        MethodInsnNode shrinkCall = null;
        int stackVar = -1;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEMSTACK) && mi.name.equals("shrink") && mi.desc.equals("(I)V")) {
                shrinkCall = mi;
                AbstractInsnNode iconst = prevReal(mi);
                AbstractInsnNode ld = iconst == null ? null : prevReal(iconst);
                if (ld instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    stackVar = vi.var;
                }
                break;
            }
        }
        if (shrinkCall == null || stackVar < 0) {
            throw new IllegalStateException("Could not find stack.shrink(1) in ModuleHostContainer.quickMoveModule");
        }
        if (!apply) return true;
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3)); // slot
        ins.add(new VarInsnNode(Opcodes.ALOAD, stackVar));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "set", "(L" + ITEMSTACK + ";)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "setChanged", "()V", false));
        m.instructions.insert(shrinkCall, ins);
        return true;
    }

    static boolean patchReactorMenu(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "clicked", "(IILnet/minecraft/world/inventory/ContainerInput;L" + PLAYER + ";)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("max") && mi.desc.equals("(II)I")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 7) {
                    return false; // already clamped free
                }
            }
        }
        VarInsnNode storeFree = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 7) {
                AbstractInsnNode p = prevReal(vi);
                if (p != null && p.getOpcode() == Opcodes.ISUB) {
                    storeFree = vi;
                    break;
                }
            }
        }
        if (storeFree == null) {
            throw new IllegalStateException("Could not find `free = maxFuel - installedFuel` in ReactorMenu.clicked");
        }
        if (!apply) return true;
        InsnList ins = new InsnList();
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));
        m.instructions.insert(storeFree, ins);
        return true;
    }

    static boolean patchNeutronCollectorTile(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "getSlotsForFace", "(Lnet/minecraft/core/Direction;)[I");
        AbstractInsnNode target = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.NEWARRAY && ii.operand == Opcodes.T_INT) {
                AbstractInsnNode p = prevReal(ii);
                AbstractInsnNode nx = nextReal(ii);
                // The buggy fallback is `ICONST_1; NEWARRAY T_INT; ARETURN` (no IASTORE!)
                if (p != null && p.getOpcode() == Opcodes.ICONST_1 && nx != null && nx.getOpcode() == Opcodes.ARETURN) {
                    target = p;
                    break;
                }
                if (p != null && p.getOpcode() == Opcodes.ICONST_0 && nx != null && nx.getOpcode() == Opcodes.ARETURN) {
                    return false; // already patched
                }
            }
        }
        if (target == null) {
            throw new IllegalStateException("Could not find fallback `new int[1]` in NeutronCollectorTile.getSlotsForFace");
        }
        if (!apply) return true;
        m.instructions.set(target, new InsnNode(Opcodes.ICONST_0));
        return true;
    }

    static boolean patchInfinityAxeItem(ClassNode cn, boolean apply) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals("oalgo$blockingSlot")) return false;
        }
        MethodNode m = findMethod(cn, "onLeftClickEntity", "(L" + ITEMSTACK + ";L" + PLAYER + ";Lnet/minecraft/world/entity/Entity;)Z");
        FieldInsnNode offhandGet = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(EQUIP_SLOT)
                    && fi.name.equals("OFFHAND")
                    && fi.desc.equals("L" + EQUIP_SLOT + ";")) {
                AbstractInsnNode p = prevReal(fi);
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                    offhandGet = fi;
                    break;
                }
            }
        }
        if (offhandGet == null) {
            throw new IllegalStateException("Could not find hardcoded EquipmentSlot.OFFHAND in InfinityAxeItem.onLeftClickEntity");
        }
        if (!apply) return true;

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
        call.add(new VarInsnNode(Opcodes.ALOAD, 6));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$blockingSlot",
                "(L" + SERVER_PLAYER + ";L" + ITEMSTACK + ";)L" + EQUIP_SLOT + ";", false));
        m.instructions.insertBefore(offhandGet, call);
        m.instructions.remove(offhandGet);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$blockingSlot",
                "(L" + SERVER_PLAYER + ";L" + ITEMSTACK + ";)L" + EQUIP_SLOT + ";", null, null);
        LabelNode lOff = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getMainHandItem", "()L" + ITEMSTACK + ";", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lOff));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, EQUIP_SLOT, "MAINHAND", "L" + EQUIP_SLOT + ";"));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lOff);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SERVER_PLAYER, ITEMSTACK}, 0, new Object[]{}));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, EQUIP_SLOT, "OFFHAND", "L" + EQUIP_SLOT + ";"));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean removePrintlnSequences(MethodNode m, boolean apply) {
        List<AbstractInsnNode[]> spans = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("java/lang/System") && fi.name.equals("out")) {
                AbstractInsnNode cur = n.getNext();
                while (cur != null) {
                    if (cur instanceof MethodInsnNode mi && mi.owner.equals("java/io/PrintStream") && mi.name.equals("println")) {
                        spans.add(new AbstractInsnNode[]{n, cur});
                        break;
                    }
                    cur = cur.getNext();
                }
            }
        }
        if (spans.isEmpty()) return false;
        if (!apply) return true;
        for (AbstractInsnNode[] sp : spans) {
            AbstractInsnNode p = sp[0];
            AbstractInsnNode end = sp[1].getNext();
            while (p != end) {
                AbstractInsnNode nx = p.getNext();
                if (!(p instanceof LineNumberNode) && !(p instanceof LabelNode)) {
                    m.instructions.remove(p);
                }
                p = nx;
            }
        }
        return true;
    }

    static boolean patchVehicleBuilderTileEntity(ClassNode cn, boolean apply) {
        boolean changed = false;

        // 1. Null-guard ServerLevel world in copyVehicle before getBlocks
        MethodNode cp = findMethod(cn, "copyVehicle", "(L" + PLAYER + ";)V");
        boolean hasGuard = false;
        for (AbstractInsnNode n = cp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("mcjty/lib/varia/LevelTools") && mi.name.equals("getLevel")) {
                AbstractInsnNode st = nextReal(mi);
                AbstractInsnNode afterSt = st == null ? null : nextReal(st);
                AbstractInsnNode afterLd = afterSt == null ? null : nextReal(afterSt);
                if (afterSt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8
                        && afterLd instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    hasGuard = true;
                }
                break;
            }
        }
        if (!hasGuard) {
            VarInsnNode storeWorld = null;
            for (AbstractInsnNode n = cp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("mcjty/lib/varia/LevelTools") && mi.name.equals("getLevel")) {
                    AbstractInsnNode st = nextReal(mi);
                    if (st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 8) {
                        storeWorld = v;
                    }
                    break;
                }
            }
            if (storeWorld == null) {
                throw new IllegalStateException("Could not find `ServerLevel world = LevelTools.getLevel(...)` in VehicleBuilderTileEntity.copyVehicle");
            }
            changed = true;
            if (apply) {
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 8));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{
                        cn.name,
                        PLAYER,
                        ITEMSTACK,
                        ITEMSTACK,
                        "mcjty/rftoolsbuilder/modules/builder/SpaceChamberRepository$SpaceChamberChannel",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/resources/ResourceKey",
                        SERVER_LEVEL
                }, 0, new Object[]{}));
                cp.instructions.insert(storeWorld, g);
            }
        }

        // 2. Remove leftover System.out.println debug prints in getBlocks
        MethodNode gb = findMethod(cn, "getBlocks", null);
        if (removePrintlnSequences(gb, apply)) {
            changed = true;
        }
        return changed;
    }

    static boolean patchDialingDeviceTileEntity(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "checkStatus", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/resources/ResourceKey;)I");
        return removePrintlnSequences(m, apply);
    }

    static boolean patchPacketContainerDataToClient(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "lambda$handle$0", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("mcjty/lib/varia/SafeClientTools") && mi.name.equals("getClientPlayer")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx != null && nx.getOpcode() == Opcodes.DUP) {
                    return false; // already guarded
                }
                if (!apply) return true;
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(Opcodes.DUP));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                g.add(new InsnNode(Opcodes.POP));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(ok);
                g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 1, new Object[]{PLAYER}));
                m.instructions.insert(mi, g);
                return true;
            }
        }
        throw new IllegalStateException("Could not find SafeClientTools.getClientPlayer() in PacketContainerDataToClient.lambda$handle$0");
    }

    static boolean patchLanceItem(ClassNode cn, boolean apply) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals("oalgo$handleLowDurabilityBreak")) return false;
        }
        MethodNode m = findMethod(cn, "onHurtEntity",
                "(Lnet/minecraft/world/damagesource/DamageSource;Lnet/minecraft/world/entity/LivingEntity;F)Z");
        // Find the FIRST `aload_0; aload 9; invokevirtual onBroken(Player)V` (inside maxDamage - 1 branch)
        MethodInsnNode target = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("onBroken")
                    && mi.desc.equals("(L" + PLAYER + ";)V")) {
                AbstractInsnNode aPlayer = prevReal(mi);
                AbstractInsnNode aThis = aPlayer == null ? null : prevReal(aPlayer);
                AbstractInsnNode after = nextReal(mi);
                if (aThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0
                        && aPlayer instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD && vp.var == 9
                        && after instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                    target = mi;
                    break;
                }
            }
        }
        if (target == null) {
            throw new IllegalStateException("Could not find 1-durability onBroken branch in LanceItem.onHurtEntity");
        }
        if (!apply) return true;
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 10));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$handleLowDurabilityBreak",
                "(L" + PLAYER + ";L" + ITEMSTACK + ";)V", false));
        m.instructions.insertBefore(target, call);
        m.instructions.remove(target);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$handleLowDurabilityBreak",
                "(L" + PLAYER + ";L" + ITEMSTACK + ";)V", null, null);
        LabelNode lBreak = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isCreative", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lBreak));
        hi.add(new InsnNode(Opcodes.RETURN));
        hi.add(lBreak);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, PLAYER, ITEMSTACK}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "onBroken", "(L" + PLAYER + ";)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "setCount", "(I)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "setDamageValue", "(I)V", false));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path dir = Path.of(args[2]);
        boolean apply = mode.equals("apply");
        int pending = 0;
        int patched = 0;

        for (int i = 3; i < args.length; i++) {
            String entry = args[i];
            Path inFile = dir.resolve(entry.replace('/', '_'));
            byte[] data = Files.readAllBytes(inFile);
            ClassNode cn = read(data);
            boolean ch = switch (kind + ":" + entry) {
                case "draconic:codechicken/lib/inventory/container/modular/ModularGuiContainerMenu.class" ->
                        patchQuickMoveAndMoveItem(cn, "(L" + ITEMSTACK + ";Ljava/util/List;Z)Z", apply);
                case "draconic:codechicken/lib/inventory/container/ContainerExtended.class" ->
                        patchQuickMoveAndMoveItem(cn, "(L" + ITEMSTACK + ";IIZ)Z", apply);
                case "draconic:com/brandon3055/draconicevolution/api/modules/lib/ModuleHostContainer.class" ->
                        patchModuleHostContainer(cn, apply);
                case "draconic:com/brandon3055/draconicevolution/inventory/ReactorMenu.class" ->
                        patchReactorMenu(cn, apply);
                case "avaritia:committee/nova/mods/avaritia/common/tile/NeutronCollectorTile.class" ->
                        patchNeutronCollectorTile(cn, apply);
                case "avaritia:committee/nova/mods/avaritia/common/item/tools/infinity/InfinityAxeItem.class" ->
                        patchInfinityAxeItem(cn, apply);
                case "mcjty:mcjty/rftoolsbuilder/modules/mover/blocks/VehicleBuilderTileEntity.class" ->
                        patchVehicleBuilderTileEntity(cn, apply);
                case "mcjty:mcjty/rftoolsutility/modules/teleporter/blocks/DialingDeviceTileEntity.class" ->
                        patchDialingDeviceTileEntity(cn, apply);
                case "mcjty:mcjty/lib/network/PacketContainerDataToClient.class" ->
                        patchPacketContainerDataToClient(cn, apply);
                case "epic-knights:com/magistuarmory/item/LanceItem.class" ->
                        patchLanceItem(cn, apply);
                default -> throw new IllegalArgumentException("Unknown target: " + kind + ":" + entry);
            };
            if (ch) {
                if (!apply) {
                    System.out.println("PENDING: " + entry);
                    pending++;
                } else {
                    byte[] out = writeAndVerify(cn);
                    Files.write(dir.resolve(entry.replace('/', '_') + ".out"), out);
                    System.out.println("PATCHED: " + entry);
                    patched++;
                }
            }
        }
        if (!apply) {
            System.out.println("CHECK pending=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLY patched=" + patched);
    }
}
"""


def _find_asm_cp() -> str:
    pat = re.compile(r"^(asm|asm-tree|asm-analysis|asm-util|asm-commons)-\d[\d.]*\.jar$")
    found: dict[str, str] = {}
    for root in ASM_LIBS + [Path.home() / ".gradle" / "caches"]:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            m = pat.match(p.name)
            if m and m.group(1) not in found:
                found[m.group(1)] = str(p)
        if all(k in found for k in ("asm", "asm-tree", "asm-analysis", "asm-util")):
            break
    missing = [k for k in ("asm", "asm-tree", "asm-analysis", "asm-util") if k not in found]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM jars: {missing} (found={found})")
    return os.pathsep.join(found[k] for k in sorted(found))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_zip(path: Path) -> dict:
    with zipfile.ZipFile(path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for info in z.infolist():
            fn = info.filename
            if (fn.startswith("META-INF/jars/") or fn.startswith("META-INF/jarjar/")) and fn.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(fn)
        if tz is not None or dups != 0 or bad_jij:
            raise RuntimeError(f"ZIP check failed on {path}: testzip={tz} dups={dups} bad_jij={bad_jij}")
        return {"entries": len(names), "dups": dups, "testzip": tz, "bad_jij": bad_jij}


def _rewrite_zip(jar: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar.with_suffix(jar.suffix + ".w4tmp")
    sig_re = re.compile(r"^META-INF/[^/]+\.(SF|RSA|DSA|EC)$", re.IGNORECASE)
    with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", allowZip64=True) as zout:
        for info in zin.infolist():
            name = info.filename
            if sig_re.match(name):
                continue
            is_jij = (name.startswith("META-INF/jars/") or name.startswith("META-INF/jarjar/")) and name.endswith(".jar")
            zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME if name in replacements else info.date_time)
            zi.compress_type = zipfile.ZIP_STORED if is_jij else info.compress_type
            zi.external_attr = info.external_attr
            data = replacements[name] if name in replacements else zin.read(name)
            zout.writestr(zi, data)
    os.replace(tmp, jar)


def _kind_for_jar(jar: Path) -> str | None:
    return ALL_KNOWN_FILENAMES.get(jar.name.lower())


def _collect_jars(paths: list[str]) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Path not found: {p}")
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and child.suffix.lower() == ".jar":
                    k = _kind_for_jar(child)
                    if k is not None:
                        out.append((k, child))
        else:
            k = _kind_for_jar(p)
            if k is None:
                raise ValueError(f"Unrecognized Slice 29 jar: {p}")
            out.append((k, p))
    if not out:
        raise RuntimeError("No Slice 29 target jars found.")
    return out


def _compile_helper(work: Path, asm_cp: str) -> None:
    src = work / "Slice29W4Patcher.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run(["javac", "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")


def _run_jar(kind: str, jar: Path, mode: str, work: Path, asm_cp: str) -> int:
    sub = work / f"run_{kind}_{mode}_{abs(hash(str(jar)))}"
    if sub.exists():
        shutil.rmtree(sub)
    sub.mkdir(parents=True)
    entries = TARGET_CLASSES[kind]
    with zipfile.ZipFile(jar, "r") as z:
        for e in entries:
            (sub / e.replace("/", "_")).write_bytes(z.read(e))
    cp = f"{work}{os.pathsep}{asm_cp}"
    cmd = ["java", "-cp", cp, "Slice29W4Patcher", mode, kind, str(sub), *entries]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout.strip():
        print(f"[{jar.name}] {r.stdout.strip()}")
    if mode == "check":
        if r.returncode not in (0, 1):
            print(r.stderr, file=sys.stderr)
            return 2
        return r.returncode
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        return 2
    repl: dict[str, bytes] = {}
    for e in entries:
        out_f = sub / (e.replace("/", "_") + ".out")
        if out_f.exists():
            repl[e] = out_f.read_bytes()
    if repl:
        _rewrite_zip(jar, repl)
    _verify_zip(jar)
    return 0


def _self_test(targets: list[tuple[str, Path]], work: Path, asm_cp: str) -> int:
    ok = True
    for kind, jar in targets:
        tmp1 = work / f"st1_{jar.name}"
        tmp2 = work / f"st2_{jar.name}"
        shutil.copy2(jar, tmp1)
        shutil.copy2(jar, tmp2)
        rc_pre = _run_jar(kind, tmp1, "check", work, asm_cp)
        neg = (rc_pre == 1)
        rc_a1 = _run_jar(kind, tmp1, "apply", work, asm_cp)
        sha1 = _sha256(tmp1)
        rc_c1 = _run_jar(kind, tmp1, "check", work, asm_cp)
        rc_a2 = _run_jar(kind, tmp1, "apply", work, asm_cp)
        sha2 = _sha256(tmp1)
        idem = (rc_a1 == 0 and rc_c1 == 0 and rc_a2 == 0 and sha1 == sha2)
        rc_b = _run_jar(kind, tmp2, "apply", work, asm_cp)
        sha_b = _sha256(tmp2)
        det = (rc_b == 0 and sha_b == sha1)
        zinfo = _verify_zip(tmp1)
        print(
            f"SELF-TEST {jar.name}: IDEM={idem} DET={det} NEG={neg} "
            f"sha={sha1[:16]} testzip={zinfo['testzip']} dups={zinfo['dups']} bad_jij={zinfo['bad_jij']}"
        )
        if not (idem and det):
            ok = False
    return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 4 Slice 29 deterministic ASM patcher")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    try:
        targets = _collect_jars(args.paths)
        asm_cp = _find_asm_cp()
        with tempfile.TemporaryDirectory(prefix="w4_s29_") as td:
            work = Path(td)
            _compile_helper(work, asm_cp)
            if args.self_test:
                return _self_test(targets, work, asm_cp)
            mode = "check" if args.check else "apply"
            rcs = [_run_jar(k, p, mode, work, asm_cp) for k, p in targets]
            if 2 in rcs:
                return 2
            if args.check and 1 in rcs:
                return 1
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
