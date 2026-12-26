#!/usr/bin/env python3
"""Wave-6 MC 26.4 Magic & Ritual Suites OW2 ASM 9.x patcher.

Deterministic, idempotent --check / --apply patcher covering 5 jars
(NeoForge 26.4.0.32-beta, Temurin JDK 25):

1. ArsNouveau-Suite-26.4.jar
   - com/hollingsworth/arsnouveau/common/block/tile/TransientCustomContainer.clearContent()V:
     `this.items` is created with `NonNullList.withSize(width * height, ItemStack.EMPTY)`
     (fixed-size Arrays.asList backing). Replace `this.items.clear()` (always throws
     UnsupportedOperationException) with `Collections.fill(this.items, ItemStack.EMPTY)`.
   - com/hollingsworth/arsnouveau/common/network/Networking$ClientMessageHandler.handleClient:
     Guard against `mc == null || mc.player == null || mc.level == null` via
     `private static synthetic oalgo$handleClientImpl` + thin wrapper (fixes live
     `ars_nouveau:update_mana` NullPointerException on disconnect/config phase as well
     as `PacketSyncPlayerCap` and `ChangeBiomePacket`).
   - com/hollingsworth/arsnouveau/common/block/tile/SourcelinkTile.getSurroundingPedestals()
     and com/hollingsworth/arsnouveau/api/block/IPedestalMachine.pedestalList(...):
     Route `Level.getBlockEntity(BlockPos)` inside `betweenClosed` scans through
     `oalgo$getLoadedBlockEntity(Level, BlockPos)` (`level != null && level.isLoaded(pos)`)
     so pedestals near chunk borders never force-load unloaded chunks.

2. IronsSpellbooks-Suite-26.4.jar
   - io/redspace/ironsspellbooks/block/alchemist_cauldron/AlchemistCauldronTile
     .{handleUpdateTag(ValueInput)V, clearContent()V}:
     `this.inputItems` is created with `NonNullList.withSize(INPUT_SIZE, ItemStack.EMPTY)`
     (fixed-size). Replace `this.inputItems.clear()` (throws UnsupportedOperationException)
     with `Collections.fill(this.inputItems, ItemStack.EMPTY)`.

3. hexerei-26.4.jar
   - net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity.clearContent()V:
     Replace fixed-size `NonNullList.clear()` with `Collections.fill(this.items, ItemStack.EMPTY)`.
   - net/joefoxe/hexerei/tileentity/MixingCauldronTile.clearContent()V:
     Replace fixed-size `NonNullList.clear()` with `Collections.fill(this.items, ItemStack.EMPTY)`.
   - net/joefoxe/hexerei/util/HexereiPacketHandler$ClientMessageHandler.handleClient:
     Guard against `mc == null || mc.player == null || mc.level == null` via
     `private static synthetic oalgo$handleClientImpl` + thin wrapper (protects all 25
     clientbound `onClientReceived` handlers).

4. eidolon_repraised-26.4.jar
   - alexthw/eidolon_repraised/network/Networking$ClientMessageHandler.handleClient:
     Guard against `mc == null || mc.player == null || mc.level == null` via
     `private static synthetic oalgo$handleClientImpl` + thin wrapper (protects all 18
     clientbound `onClientReceived` handlers).

5. goety-3.2.3.jar
   - com/Polarice3/Goety/common/entities/projectiles/FlyingItem.tick()V:
     Assign the returned normalized vector (`vec = vec.normalize()`) instead of discarding
     the immutable `Vec3` result with `POP`.
   - com/Polarice3/Goety/common/magic/cantrips/MagnetCantrip.callItems(Player)V:
     Assign the returned normalized vector (`vec = vec.normalize()`) instead of discarding
     the immutable `Vec3` result with `POP`.

Usage:
  py port/tools/patch_w6_magic_26_4.py --check <mods_dir_or_jar>... [--asm-dir <dir>]
  py port/tools/patch_w6_magic_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

TARGET_JARS = (
    "ArsNouveau-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "hexerei-26.4.jar",
    "eidolon_repraised-26.4.jar",
    "goety-3.2.3.jar",
)

JAR_CLASSES: dict[str, tuple[str, ...]] = {
    "ArsNouveau-Suite-26.4.jar": (
        "com/hollingsworth/arsnouveau/common/block/tile/TransientCustomContainer.class",
        "com/hollingsworth/arsnouveau/common/network/Networking$ClientMessageHandler.class",
        "com/hollingsworth/arsnouveau/common/block/tile/SourcelinkTile.class",
        "com/hollingsworth/arsnouveau/api/block/IPedestalMachine.class",
    ),
    "IronsSpellbooks-Suite-26.4.jar": (
        "io/redspace/ironsspellbooks/block/alchemist_cauldron/AlchemistCauldronTile.class",
    ),
    "hexerei-26.4.jar": (
        "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity.class",
        "net/joefoxe/hexerei/tileentity/MixingCauldronTile.class",
        "net/joefoxe/hexerei/util/HexereiPacketHandler$ClientMessageHandler.class",
    ),
    "eidolon_repraised-26.4.jar": (
        "alexthw/eidolon_repraised/network/Networking$ClientMessageHandler.class",
    ),
    "goety-3.2.3.jar": (
        "com/Polarice3/Goety/common/entities/projectiles/FlyingItem.class",
        "com/Polarice3/Goety/common/magic/cantrips/MagnetCantrip.class",
    ),
}

JAVA_PATCHER_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LookupSwitchInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TableSwitchInsnNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W6MagicAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final String NNL = "net/minecraft/core/NonNullList";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_DESC = "L" + ITEM_STACK + ";";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String FILL_DESC = "(Ljava/util/List;Ljava/lang/Object;)V";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String MC_DESC = "L" + MC + ";";
    private static final String PLAYER_DESC = "Lnet/minecraft/client/player/LocalPlayer;";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "L" + LEVEL + ";";
    private static final String CLIENT_LEVEL_DESC = "Lnet/minecraft/client/multiplayer/ClientLevel;";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_POS_DESC = "L" + BLOCK_POS + ";";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BLOCK_ENTITY_DESC = "L" + BLOCK_ENTITY + ";";
    private static final String GET_BE_DESC = "(" + BLOCK_POS_DESC + ")" + BLOCK_ENTITY_DESC;
    private static final String LOADED_BE_NAME = "oalgo$getLoadedBlockEntity";
    private static final String LOADED_BE_DESC = "(" + LEVEL_DESC + BLOCK_POS_DESC + ")" + BLOCK_ENTITY_DESC;
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String VEC3_DESC = "L" + VEC3 + ";";
    private static final String HANDLE_IMPL_NAME = "oalgo$handleClientImpl";
    private static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: W6MagicAsmPatcher (--check|--apply) <classFile>...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }

        int pending = 0;
        for (int i = 1; i < args.length; i++) {
            Path path = Path.of(args[i]);
            byte[] orig = Files.readAllBytes(path);
            ClassNode cn = new ClassNode(ASM_API);
            new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

            List<String> changes = new ArrayList<>();
            patchClass(cn, changes);
            if (!changes.isEmpty()) {
                pending++;
                if (apply) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] updated = cw.toByteArray();
                    verifyClass(updated, cn.name);
                    Files.write(path, updated);
                    System.out.println("PATCHED " + cn.name + ": " + String.join("; ", changes));
                } else {
                    System.out.println("PENDING " + cn.name + ": " + String.join("; ", changes));
                }
            } else {
                verifyClass(orig, cn.name);
                System.out.println("OK " + cn.name);
            }
        }
        if (!apply && pending > 0) {
            System.exit(10);
        }
    }

    private static void patchClass(ClassNode cn, List<String> changes) {
        switch (cn.name) {
            case "com/hollingsworth/arsnouveau/common/block/tile/TransientCustomContainer":
                patchNnlClear(cn, "clearContent", "()V", changes);
                break;
            case "io/redspace/ironsspellbooks/block/alchemist_cauldron/AlchemistCauldronTile":
                patchNnlClear(cn, "handleUpdateTag", "(Lnet/minecraft/world/level/storage/ValueInput;)V", changes);
                patchNnlClear(cn, "clearContent", "()V", changes);
                break;
            case "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity":
                patchNnlClear(cn, "clearContent", "()V", changes);
                break;
            case "net/joefoxe/hexerei/tileentity/MixingCauldronTile":
                patchNnlClear(cn, "clearContent", "()V", changes);
                break;
            case "com/hollingsworth/arsnouveau/common/network/Networking$ClientMessageHandler":
                patchClientHandler(cn, "Lcom/hollingsworth/arsnouveau/common/network/AbstractPacket;", changes);
                break;
            case "net/joefoxe/hexerei/util/HexereiPacketHandler$ClientMessageHandler":
                patchClientHandler(cn, "Lnet/joefoxe/hexerei/util/AbstractPacket;", changes);
                break;
            case "alexthw/eidolon_repraised/network/Networking$ClientMessageHandler":
                patchClientHandler(cn, "Lalexthw/eidolon_repraised/network/AbstractPacket;", changes);
                break;
            case "com/hollingsworth/arsnouveau/common/block/tile/SourcelinkTile":
                patchLoadedBlockEntity(cn, "getSurroundingPedestals", "()Ljava/util/List;", false, changes);
                break;
            case "com/hollingsworth/arsnouveau/api/block/IPedestalMachine":
                patchLoadedBlockEntity(
                    cn,
                    "pedestalList",
                    "(Lnet/minecraft/core/BlockPos;ILnet/minecraft/world/level/Level;)Ljava/util/List;",
                    true,
                    changes
                );
                break;
            case "com/Polarice3/Goety/common/entities/projectiles/FlyingItem":
                patchVec3NormalizePop(cn, "tick", "()V", 12, changes);
                break;
            case "com/Polarice3/Goety/common/magic/cantrips/MagnetCantrip":
                patchVec3NormalizePop(cn, "callItems", "(Lnet/minecraft/world/entity/player/Player;)V", 6, changes);
                break;
            default:
                throw new IllegalStateException("Unexpected class: " + cn.name);
        }
    }

    private static void patchNnlClear(ClassNode cn, String methodName, String methodDesc, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int raw = 0;
        int patched = 0;
        MethodInsnNode target = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && NNL.equals(mi.owner)
                        && "clear".equals(mi.name) && "()V".equals(mi.desc)) {
                    raw++;
                    target = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && COLLECTIONS.equals(mi.owner)
                        && "fill".equals(mi.name) && FILL_DESC.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 1) {
            return;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected NonNullList.clear counts in " + cn.name + "." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ")"
            );
        }
        mn.instructions.insertBefore(target, new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", ITEM_STACK_DESC));
        mn.instructions.set(target, new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTIONS, "fill", FILL_DESC, false));
        changes.add(methodName + ": NonNullList.clear -> Collections.fill(EMPTY)");
    }

    private static void patchClientHandler(ClassNode cn, String pktDesc, List<String> changes) {
        String desc = "(" + pktDesc + "L" + PAYLOAD_CTX + ";)V";
        MethodNode orig = requireMethod(cn, "handleClient", desc);
        MethodNode impl = findMethod(cn, HANDLE_IMPL_NAME, desc);
        if (impl != null) {
            if (!callsMethod(orig, cn.name, HANDLE_IMPL_NAME, desc)) {
                throw new IllegalStateException(cn.name + ".handleClient partially patched");
            }
            return;
        }
        if ((orig.access & Opcodes.ACC_STATIC) == 0) {
            throw new IllegalStateException(cn.name + ".handleClient is not static");
        }
        String origSig = orig.signature;
        List<String> origEx = orig.exceptions == null ? null : new ArrayList<>(orig.exceptions);
        int wrapperAccess = orig.access;
        String pktInternal = pktDesc.substring(1, pktDesc.length() - 1);

        // Rename original method untouched to avoid StackMapFrame issues.
        orig.name = HANDLE_IMPL_NAME;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode wrapper = new MethodNode(wrapperAccess, "handleClient", desc, origSig,
            origEx == null ? null : origEx.toArray(new String[0]));
        InsnList il = wrapper.instructions;
        LabelNode lNull = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", PLAYER_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HANDLE_IMPL_NAME, desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lNull);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            3,
            new Object[] {pktInternal, PAYLOAD_CTX, MC},
            0,
            new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrapper);
        changes.add("handleClient: guard mc/player/level null via " + HANDLE_IMPL_NAME);
    }

    private static void patchLoadedBlockEntity(
            ClassNode cn, String methodName, String methodDesc, boolean isInterface, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        MethodNode helper = findMethod(cn, LOADED_BE_NAME, LOADED_BE_DESC);
        int raw = 0;
        int patched = 0;
        MethodInsnNode target = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && LEVEL.equals(mi.owner)
                        && "getBlockEntity".equals(mi.name) && GET_BE_DESC.equals(mi.desc)) {
                    raw++;
                    target = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && LOADED_BE_NAME.equals(mi.name) && LOADED_BE_DESC.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 1 && helper != null) {
            return;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected getBlockEntity counts in " + cn.name + "." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ")"
            );
        }
        if (helper == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                LOADED_BE_NAME,
                LOADED_BE_DESC,
                null,
                null
            );
            LabelNode lUnloaded = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BLOCK_POS_DESC + ")Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", GET_BE_DESC, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lUnloaded);
            il.add(new FrameNode(
                Opcodes.F_NEW,
                2,
                new Object[] {LEVEL, BLOCK_POS},
                0,
                new Object[0]
            ));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        mn.instructions.set(
            target,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, LOADED_BE_NAME, LOADED_BE_DESC, isInterface)
        );
        changes.add(methodName + ": guard Level.getBlockEntity with isLoaded");
    }

    private static void patchVec3NormalizePop(
            ClassNode cn, String methodName, String methodDesc, int expectedVar, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int rawPop = 0;
        int alreadyStored = 0;
        AbstractInsnNode popTarget = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && VEC3.equals(mi.owner)
                    && "normalize".equals(mi.name)
                    && ("()" + VEC3_DESC).equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode next = nextReal(mi);
                if (prev instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ALOAD && pv.var == expectedVar
                        && next != null && !hasControlTargetBetween(mn, prev, next)) {
                    if (next.getOpcode() == Opcodes.POP) {
                        rawPop++;
                        popTarget = next;
                    } else if (next instanceof VarInsnNode nv && nv.getOpcode() == Opcodes.ASTORE && nv.var == expectedVar) {
                        alreadyStored++;
                    }
                }
            }
        }
        if (rawPop == 0 && alreadyStored == 1) {
            return;
        }
        if (rawPop != 1 || alreadyStored != 0) {
            throw new IllegalStateException(
                "Unexpected Vec3.normalize pattern in " + cn.name + "." + methodName
                    + " (rawPop=" + rawPop + ", stored=" + alreadyStored + ")"
            );
        }
        mn.instructions.set(popTarget, new VarInsnNode(Opcodes.ASTORE, expectedVar));
        changes.add(methodName + ": assign Vec3.normalize() result to local " + expectedVar);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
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

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        for (AbstractInsnNode cur = insn == null ? null : insn.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (cur.getOpcode() >= 0) {
                return cur;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        for (AbstractInsnNode cur = insn == null ? null : insn.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) {
                return cur;
            }
        }
        return null;
    }

    private static boolean hasControlTargetBetween(MethodNode m, AbstractInsnNode start, AbstractInsnNode end) {
        Set<LabelNode> inner = new HashSet<>();
        for (AbstractInsnNode cur = start.getNext(); cur != null && cur != end; cur = cur.getNext()) {
            if (cur instanceof FrameNode) {
                return true;
            }
            if (cur instanceof LabelNode ln) {
                inner.add(ln);
            }
        }
        if (inner.isEmpty()) {
            return false;
        }
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof JumpInsnNode ji && inner.contains(ji.label)) {
                return true;
            }
            if (insn instanceof TableSwitchInsnNode ts) {
                if (inner.contains(ts.dflt)) {
                    return true;
                }
                for (LabelNode l : ts.labels) {
                    if (inner.contains(l)) {
                        return true;
                    }
                }
            }
            if (insn instanceof LookupSwitchInsnNode ls) {
                if (inner.contains(ls.dflt)) {
                    return true;
                }
                for (LabelNode l : ls.labels) {
                    if (inner.contains(l)) {
                        return true;
                    }
                }
            }
        }
        if (m.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if (inner.contains(tcb.start) || inner.contains(tcb.end) || inner.contains(tcb.handler)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static void verifyClass(byte[] bytecode, String className) {
        try {
            ClassReader cr = new ClassReader(bytecode);
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            ClassNode cn = new ClassNode(ASM_API);
            cr.accept(cn, 0);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : cn.methods) {
                if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                    continue;
                }
                analyzer.analyze(cn.name, mn);
            }
        } catch (RuntimeException | AnalyzerException ex) {
            throw new IllegalStateException("Bytecode verification failed for " + className + ": " + ex.getMessage(), ex);
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def verify_nested_jars(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar") and not info.is_dir():
                with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nz:
                    bad = nz.testzip()
                    if bad is not None:
                        raise RuntimeError(f"Corrupt nested jar {jar_path.name}!{info.filename}!{bad}")


def run_patcher(targets: list[Path], apply: bool, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
    javac_exe, java_exe = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="w6_magic_") as td:
        td_path = Path(td)
        java_src = td_path / "W6MagicAsmPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "--release", "21", "-cp", cp, "-d", str(td_path), str(java_src)],
            capture_output=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(
                "javac failed:\n"
                + comp.stdout.decode("utf-8", "replace")
                + comp.stderr.decode("utf-8", "replace")
            )

        pending_jars = 0
        for jar_path in targets:
            classes = JAR_CLASSES[jar_path.name]
            cls_files: list[tuple[str, Path]] = []
            with zipfile.ZipFile(jar_path, "r") as zf:
                for entry in zf.namelist():
                    if is_signature_entry(entry):
                        raise RuntimeError(f"Refusing to modify signed jar {jar_path.name} ({entry})")
                for idx, entry in enumerate(classes):
                    if entry not in zf.namelist():
                        raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                    out_file = td_path / f"{jar_path.stem}_{idx}.class"
                    out_file.write_bytes(zf.read(entry))
                    cls_files.append((entry, out_file))

            cmd = [
                java_exe,
                "-cp",
                f"{td_path}{os.pathsep}{cp}",
                "W6MagicAsmPatcher",
                "--apply" if apply else "--check",
                *(str(p) for _, p in cls_files),
            ]
            run = subprocess.run(cmd, capture_output=True)
            stdout = run.stdout.decode("utf-8", "replace").strip()
            stderr = run.stderr.decode("utf-8", "replace").strip()
            if run.returncode not in (0, 10):
                raise RuntimeError(
                    f"ASM patcher failed for {jar_path.name} (rc={run.returncode}):\n{stdout}\n{stderr}"
                )
            for line in stdout.splitlines():
                print(f"[{jar_path.name}] {line}")

            if apply:
                replacements: dict[str, bytes] = {}
                with zipfile.ZipFile(jar_path, "r") as zf:
                    for entry, cls_file in cls_files:
                        new_bytes = cls_file.read_bytes()
                        if new_bytes != zf.read(entry):
                            replacements[entry] = new_bytes
                if replacements:
                    rewrite_jar_atomic(jar_path, replacements)
                    verify_zip_integrity(jar_path)
                    verify_nested_jars(jar_path)
                    print(f"[APPLIED] {jar_path.name}: {len(replacements)} class(es) updated")
            elif run.returncode == 10:
                pending_jars += 1

        if not apply and pending_jars > 0:
            print(f"SUMMARY: {pending_jars} jar(s) pending patch")
            return 1
        if apply:
            print(f"SUMMARY: applied/verified {len(targets)} jar(s)")
        else:
            print(f"SUMMARY: OK ({len(targets)} jar(s) verified patched)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave-6 MC 26.4 Magic & Ritual Suites patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    mode.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise FileNotFoundError("No matching magic suite jars found in supplied path(s)")
        return run_patcher(targets, apply=apply_mode, asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
