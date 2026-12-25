#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + data tag patcher for arphex-26.4.jar (Wave 3 Slice 12).

Fixes proven bugs in ArPhEx (MC 26.4 / NeoForge 26.4):
1. BackpackMenu, SuperBackpackMenu, WayfinderMenu:
   - Fix boundItemMatcher reference identity check (`oldRef == curHandRef`) that forcibly
     closed the GUI after moving 1 item (NeoForge ItemAccess replaces the hand ItemStack).
     Now tracks `oalgo$boundSlot` (selected hotbar slot or 40 for offhand) and checks
     `!cur.isEmpty() && ItemStack.isSameItem(itemstack, cur)`.
   - Fix setItemInSlot transaction fallback committing even when insert() rejected/short-inserted;
     now only commits when resource is empty, amount <= 0, or inserted == amount.
2. ArphexModKeyMappings$1 & $2: null-check mc.player and mc.getConnection() in setDown()
   before ClientPacketDistributor.sendToServer / pressAction (prevents NPE on disconnect/title).
3. SpacePressMessage & PowerBindMessage: null-check entity in pressAction(); avoid secondary
   NPE in `.exceptionally` when e.getMessage() == null.
4. InherentPowersButtonMessage & WayfinderButtonMessage: null-check entity, require matching
   open containerMenu server-side, use entity coords instead of client-supplied x/y/z, and
   avoid secondary NPE in `.exceptionally`.
5. MenuStateUpdateMessage: avoid secondary NPE in `.exceptionally`.
6. ArphexMod: subscribe to ServerStoppedEvent to clear static workToBeScheduled & workQueue
   (fixes cross-world stale task execution and ServerLevel/entity leaks).
7. ArphexModVariables (+ MapVariables, PlayerVariablesSyncMessage, SavedDataSyncMessage):
   - MapVariables.get(): null-check getServer() and getLevel(OVERWORLD).
   - onWorldTick & onPlayerTickUpdateSyncPlayerVariables: null-check SavedData and deduplicate
     no-op markSyncDirty() sync packets by comparing serialized NBT against oalgo$lastSyncedTag
     (stops 20x/s/player full-NBT sync storms from DimensionTick/GameModeDetector/CompassTest).
   - PlayerVariablesSyncMessage.lambda$static$1: null-check buf.readNbt().
   - `.exceptionally` handlers: avoid secondary NPE when e.getMessage() == null.
8. BackpackScreen, InherentPowersScreen, SuperBackpackScreen, WayfinderScreen:
   replace dead GLFW key value 256 check with KeyEvent.isEscape() (SDL3 Escape == 41).
9. ArphexJigsawOnTickUpdateProcedure:
   - Fix respawn X checks mistakenly calling getZ() against x+100 / x-230.
   - Reuse the single computed BlockPos for both `pos` and `pivot` on the random-Y
     crawling_castle_portal placeInWorld() call.
10. CompassTestItemInInventoryTickProcedure: replace 3 per-tick `performPrefixedCommand`
    ("scoreboard objectives remove ...") calls with direct Scoreboard.getObjective/removeObjective.
11. ExtraProceduresSupport: null-check getServer() (and overworld()) in
    setPersistentItemCooldown, restorePersistentItemCooldowns, and playerSpawnCoordinate.
12. Data tags:
    - Remove exact byte-identical stale plural duplicate `data/arphex/tags/entity_types/arphex.json`
      (canonical singular `data/arphex/tags/entity_type/arphex.json` is retained).
    - Migrate dead `data/forge/tags/block/needs_netherite_tool.json` to
      `data/neoforge/tags/block/needs_netherite_tool.json`.

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES), explicit
F_NEW FrameNodes, CheckClassAdapter + BasicVerifier, and deterministic ZIP timestamps.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

STALE_PLURAL_TAG = "data/arphex/tags/entity_types/arphex.json"
CANONICAL_SINGULAR_TAG = "data/arphex/tags/entity_type/arphex.json"
OLD_FORGE_TAG = "data/forge/tags/block/needs_netherite_tool.json"
NEW_NEOFORGE_TAG = "data/neoforge/tags/block/needs_netherite_tool.json"

TARGET_CLASSES = (
    "net/arphex/world/inventory/BackpackMenu.class",
    "net/arphex/world/inventory/SuperBackpackMenu.class",
    "net/arphex/world/inventory/WayfinderMenu.class",
    "net/arphex/init/ArphexModKeyMappings$1.class",
    "net/arphex/init/ArphexModKeyMappings$2.class",
    "net/arphex/network/SpacePressMessage.class",
    "net/arphex/network/PowerBindMessage.class",
    "net/arphex/network/InherentPowersButtonMessage.class",
    "net/arphex/network/WayfinderButtonMessage.class",
    "net/arphex/network/MenuStateUpdateMessage.class",
    "net/arphex/ArphexMod.class",
    "net/arphex/network/ArphexModVariables.class",
    "net/arphex/network/ArphexModVariables$MapVariables.class",
    "net/arphex/network/ArphexModVariables$WorldVariables.class",
    "net/arphex/network/ArphexModVariables$PlayerVariables.class",
    "net/arphex/network/ArphexModVariables$PlayerVariablesSyncMessage.class",
    "net/arphex/network/ArphexModVariables$SavedDataSyncMessage.class",
    "net/arphex/client/gui/BackpackScreen.class",
    "net/arphex/client/gui/InherentPowersScreen.class",
    "net/arphex/client/gui/SuperBackpackScreen.class",
    "net/arphex/client/gui/WayfinderScreen.class",
    "net/arphex/procedures/ArphexJigsawOnTickUpdateProcedure.class",
    "net/arphex/procedures/CompassTestItemInInventoryTickProcedure.class",
    "net/arphex/extras/ExtraProceduresSupport.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchArphexV25 {
    static void require(boolean cond, String msg) {
        if (!cond) throw new IllegalStateException("Anchor failed: " + msg);
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static MethodNode getMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n;
        while (c != null && c.getOpcode() < 0) c = c.getNext();
        return c;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n;
        while (c != null && c.getOpcode() < 0) c = c.getPrevious();
        return c;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader cr = new ClassReader(out);
        ClassNode verifyNode = new ClassNode();
        cr.accept(new CheckClassAdapter(verifyNode, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verifyNode.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(verifyNode.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + verifyNode.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean patchExceptionallyMsg(ClassNode cn, String methodName) {
        MethodNode mn = getMethod(cn, methodName,
            "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Ljava/lang/Throwable;)Ljava/lang/Void;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/util/Objects") && m.name.equals("toString")) {
                return false;
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/lang/Throwable") && m.name.equals("getMessage")) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getSimpleName", "()Ljava/lang/String;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "toString",
                    "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/String;", false));
                mn.instructions.insert(n, rep);
                return true;
            }
        }
        throw new IllegalStateException("Anchor failed: exceptionally getMessage in " + cn.name + "." + methodName);
    }

    // 1. BackpackMenu, SuperBackpackMenu, WayfinderMenu
    static boolean patchBagMenu(ClassNode cn) {
        boolean changed = false;
        if (!hasField(cn, "oalgo$boundSlot")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$boundSlot", "I", null, null));
            // In <init>, initialize oalgo$boundSlot = -1 right after super, and set to selectedSlot/40 when hand read
            MethodNode init = getMethod(cn, "<init>",
                "(ILnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/network/FriendlyByteBuf;)V");
            AbstractInsnNode readByte = null;
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("readByte")) {
                    readByte = n;
                    break;
                }
            }
            require(readByte != null, cn.name + ".<init> first readByte");
            AbstractInsnNode istoreHand = nextReal(readByte.getNext());
            require(istoreHand instanceof VarInsnNode && istoreHand.getOpcode() == Opcodes.ISTORE,
                cn.name + ".<init> istore hand");
            int handVar = ((VarInsnNode) istoreHand).var;
            LabelNode lblOff = new LabelNode();
            LabelNode lblSet = new LabelNode();
            InsnList setSlot = new InsnList();
            setSlot.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setSlot.add(new VarInsnNode(Opcodes.ILOAD, handVar));
            setSlot.add(new JumpInsnNode(Opcodes.IFNE, lblOff));
            setSlot.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setSlot.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/player/Player;"));
            setSlot.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
            setSlot.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory",
                "getSelectedSlot", "()I", false));
            setSlot.add(new JumpInsnNode(Opcodes.GOTO, lblSet));
            setSlot.add(lblOff);
            setSlot.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name,
                Opcodes.INTEGER,
                "net/minecraft/world/entity/player/Inventory",
                "net/minecraft/network/FriendlyByteBuf",
                "net/minecraft/core/BlockPos",
                Opcodes.INTEGER
            }, 1, new Object[]{cn.name}));
            setSlot.add(new IntInsnNode(Opcodes.BIPUSH, 40));
            setSlot.add(lblSet);
            setSlot.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name,
                Opcodes.INTEGER,
                "net/minecraft/world/entity/player/Inventory",
                "net/minecraft/network/FriendlyByteBuf",
                "net/minecraft/core/BlockPos",
                Opcodes.INTEGER
            }, 2, new Object[]{cn.name, Opcodes.INTEGER}));
            setSlot.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$boundSlot", "I"));
            init.instructions.insert(istoreHand, setSlot);

            // Rewrite lambda$new$0(ItemStack, byte) -> Boolean
            MethodNode lam = getMethod(cn, "lambda$new$0", "(Lnet/minecraft/world/item/ItemStack;B)Ljava/lang/Boolean;");
            lam.instructions.clear();
            lam.tryCatchBlocks.clear();
            LabelNode lblFalse = new LabelNode();
            LabelNode lblOffhand = new LabelNode();
            LabelNode lblCheck = new LabelNode();
            InsnList li = lam.instructions;
            li.add(new VarInsnNode(Opcodes.ILOAD, 2));
            li.add(new JumpInsnNode(Opcodes.IFNE, lblOffhand));
            li.add(new VarInsnNode(Opcodes.ALOAD, 0));
            li.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/player/Player;"));
            li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
            li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory",
                "getSelectedSlot", "()I", false));
            li.add(new VarInsnNode(Opcodes.ALOAD, 0));
            li.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$boundSlot", "I"));
            li.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lblFalse));
            li.add(new VarInsnNode(Opcodes.ALOAD, 0));
            li.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/player/Player;"));
            li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "getMainHandItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            li.add(new JumpInsnNode(Opcodes.GOTO, lblCheck));
            li.add(lblOffhand);
            li.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, 0, new Object[]{}));
            li.add(new VarInsnNode(Opcodes.ALOAD, 0));
            li.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/player/Player;"));
            li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "getOffhandItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            li.add(lblCheck);
            li.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, 1, new Object[]{"net/minecraft/world/item/ItemStack"}));
            li.add(new VarInsnNode(Opcodes.ASTORE, 3));
            li.add(new VarInsnNode(Opcodes.ALOAD, 3));
            li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            li.add(new JumpInsnNode(Opcodes.IFNE, lblFalse));
            li.add(new VarInsnNode(Opcodes.ALOAD, 1));
            li.add(new VarInsnNode(Opcodes.ALOAD, 3));
            li.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack",
                "isSameItem", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
            li.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
            li.add(new InsnNode(Opcodes.ICONST_1));
            li.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            li.add(new InsnNode(Opcodes.ARETURN));
            li.add(lblFalse);
            li.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, 0, new Object[]{}));
            li.add(new InsnNode(Opcodes.ICONST_0));
            li.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            li.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        // setItemInSlot: only commit if inserted == amount
        MethodNode setSlotM = getMethod(cn, "setItemInSlot", "(ILnet/neoforged/neoforge/transfer/item/ItemResource;I)V");
        MethodInsnNode ins = null;
        for (AbstractInsnNode n = setSlotM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/neoforged/neoforge/transfer/ResourceHandler")
                    && m.name.equals("insert")) {
                ins = m;
                break;
            }
        }
        require(ins != null, cn.name + ".setItemInSlot insert");
        AbstractInsnNode afterIns = nextReal(ins.getNext());
        if (afterIns != null && afterIns.getOpcode() == Opcodes.POP) {
            // Find commit right after
            AbstractInsnNode commit = null;
            for (AbstractInsnNode n = afterIns.getNext(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/neoforged/neoforge/transfer/transaction/Transaction")
                        && m.name.equals("commit")) {
                    commit = n;
                    break;
                }
            }
            require(commit != null, cn.name + ".setItemInSlot commit");
            AbstractInsnNode aloadTx = prevReal(commit.getPrevious());
            require(aloadTx instanceof VarInsnNode && aloadTx.getOpcode() == Opcodes.ALOAD, cn.name + " aload tx");
            // Replace `pop` after insert() with `iload 3; if_icmpne lblSkipCommit`? Wait: lblSkipCommit has frame after commit!
            // Safer: store `int ok = 1`? Better: put `if (inserted != amount) { return; }`? No, must close tx!
            // Jump directly to `afterCommit` label (tx.close() in try-with-resources still runs!)
            LabelNode lblSkip = new LabelNode();
            setSlotM.instructions.remove(afterIns);
            setSlotM.instructions.insert(ins, new JumpInsnNode(Opcodes.IF_ICMPNE, lblSkip));
            setSlotM.instructions.insert(ins, new VarInsnNode(Opcodes.ILOAD, 3));
            setSlotM.instructions.insert(commit, lblSkip);
            setSlotM.instructions.insert(lblSkip, new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                cn.name,
                Opcodes.INTEGER,
                "net/neoforged/neoforge/transfer/item/ItemResource",
                Opcodes.INTEGER,
                Opcodes.TOP,
                Opcodes.TOP,
                "net/neoforged/neoforge/transfer/transaction/Transaction"
            }, 0, new Object[]{}));
            // Also make sure any FrameNode right before commit (from `if (!resource.isEmpty() && amount > 0)`) still matches;
            // it's BEFORE commit, which we didn't remove, and both paths reach `lblSkip` with identical locals & empty stack!
            changed = true;
        }
        return changed;
    }

    // 2. ArphexModKeyMappings$1 & $2
    static boolean patchKeyMappingAnon(ClassNode cn) {
        MethodNode mn = getMethod(cn, "setDown", "(Z)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getConnection")) {
                return false;
            }
        }
        // After `super.setDown(isDown);`, guard `mc.player == null || mc.getConnection() == null`
        AbstractInsnNode superCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESPECIAL && m.name.equals("setDown")) {
                superCall = n;
                break;
            }
        }
        require(superCall != null, cn.name + ".setDown super");
        LabelNode lblEarly = new LabelNode();
        LabelNode lblOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft",
            "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        guard.add(new VarInsnNode(Opcodes.ASTORE, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft",
            "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lblEarly));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft",
            "getConnection", "()Lnet/minecraft/client/multiplayer/ClientPacketListener;", false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
        guard.add(lblEarly);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, "net/minecraft/client/Minecraft"}, 0, new Object[]{}));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "isDownOld", "Z"));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lblOk);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, "net/minecraft/client/Minecraft"}, 0, new Object[]{}));
        mn.instructions.insert(superCall, guard);
        // NOTE: in $1, local 2 is reused as `int dt` in the else-if branch; frames after superCall must have local 2 = TOP or INTEGER/Minecraft compatible.
        // We don't read local 2 after lblOk, so existing frames stay valid with HotSpot (local 2 overwritten in else-if).
        return true;
    }

    // 3. SpacePressMessage & PowerBindMessage
    static boolean patchPressMessage(ClassNode cn) {
        boolean changed = patchExceptionallyMsg(cn, "lambda$handleData$1");
        MethodNode pa = getMethod(cn, "pressAction", "(Lnet/minecraft/world/entity/player/Player;II)V");
        AbstractInsnNode first = nextReal(pa.instructions.getFirst());
        if (!(first instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                && nextReal(v.getNext()) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL)) {
            LabelNode lblOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lblOk);
            g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            pa.instructions.insert(g);
            changed = true;
        }
        return changed;
    }

    // 4. InherentPowersButtonMessage & WayfinderButtonMessage
    static boolean patchButtonMessage(ClassNode cn, String expectedMenu) {
        boolean changed = patchExceptionallyMsg(cn, "lambda$handleData$1");
        MethodNode hb = getMethod(cn, "handleButtonAction", "(Lnet/minecraft/world/entity/player/Player;IIII)V");
        if (!hasMethod(cn, "oalgo$canHandle", "(Lnet/minecraft/world/entity/player/Player;)Z")) {
            LabelNode lblOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canHandle",
                "(Lnet/minecraft/world/entity/player/Player;)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lblOk);
            g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                "net/minecraft/world/entity/player/Player",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            // On server side, override x(2), y(3), z(4) with entity coordinates so clients cannot spoof coords
            LabelNode lblKeep = new LabelNode();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "level", "()Lnet/minecraft/world/level/Level;", false));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "isClientSide", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lblKeep));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getX", "()D", false));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            g.add(new VarInsnNode(Opcodes.ISTORE, 2));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getY", "()D", false));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            g.add(new VarInsnNode(Opcodes.ISTORE, 3));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getZ", "()D", false));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
            g.add(new VarInsnNode(Opcodes.ISTORE, 4));
            g.add(lblKeep);
            g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                "net/minecraft/world/entity/player/Player",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hb.instructions.insert(g);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canHandle",
                "(Lnet/minecraft/world/entity/player/Player;)Z", null, null);
            LabelNode lblRetFalse = new LabelNode();
            LabelNode lblRetTrue = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lblRetFalse));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "level", "()Lnet/minecraft/world/level/Level;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "isClientSide", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lblRetTrue));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player",
                "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, expectedMenu));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lblRetFalse));
            hi.add(lblRetTrue);
            hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ICONST_1));
            hi.add(new InsnNode(Opcodes.IRETURN));
            hi.add(lblRetFalse);
            hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed;
    }

    // 6. ArphexMod: @SubscribeEvent onServerStopped clearing static queues
    static boolean patchArphexMod(ClassNode cn) {
        if (hasMethod(cn, "oalgo$onServerStopped", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V")) {
            return false;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$onServerStopped",
            "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V", null, null);
        mn.visibleAnnotations = new ArrayList<>();
        mn.visibleAnnotations.add(new AnnotationNode("Lnet/neoforged/bus/api/SubscribeEvent;"));
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "workToBeScheduled", "Ljava/util/Queue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "clear", "()V", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "workQueue", "Ljava/util/PriorityQueue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/PriorityQueue", "clear", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return true;
    }

    // 7a. ArphexModVariables: dedup no-op sync packets + null-check SavedData in onWorldTick
    static boolean patchArphexModVariables(ClassNode cn) {
        if (hasMethod(cn, "oalgo$syncPlayerVarsIfChanged",
                "(Lnet/minecraft/server/level/ServerPlayer;Lnet/arphex/network/ArphexModVariables$PlayerVariables;)V")) {
            MethodNode existing = getMethod(cn, "oalgo$syncPlayerVarsIfChanged",
                "(Lnet/minecraft/server/level/ServerPlayer;Lnet/arphex/network/ArphexModVariables$PlayerVariables;)V");
            boolean upgraded = false;
            String oldDesc = "(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/world/level/storage/TagValueOutput;";
            String newDesc = "(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/world/level/storage/TagValueOutput;";
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m
                        && m.owner.equals("net/minecraft/world/level/storage/TagValueOutput")
                        && m.name.equals("createWithContext")
                        && m.desc.equals(oldDesc)) {
                    m.desc = newDesc;
                    upgraded = true;
                }
            }
            return upgraded;
        }
        // Rewrite onPlayerTickUpdateSyncPlayerVariables
        MethodNode pt = getMethod(cn, "onPlayerTickUpdateSyncPlayerVariables",
            "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        pt.instructions.clear();
        pt.tryCatchBlocks.clear();
        LabelNode lblPtRet = new LabelNode();
        InsnList pi = pt.instructions;
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post",
            "getEntity", "()Lnet/minecraft/world/entity/player/Player;", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        pi.add(new JumpInsnNode(Opcodes.IFEQ, lblPtRet));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PLAYER_VARIABLES", "Ljava/util/function/Supplier;"));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name + "$PlayerVariables"));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$PlayerVariables", "_syncDirty", "Z"));
        pi.add(new JumpInsnNode(Opcodes.IFEQ, lblPtRet));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$syncPlayerVarsIfChanged",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/arphex/network/ArphexModVariables$PlayerVariables;)V", false));
        pi.add(lblPtRet);
        pi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "net/minecraft/world/entity/player/Player"
        }, 0, new Object[]{}));
        pi.add(new InsnNode(Opcodes.RETURN));

        // Helper oalgo$syncPlayerVarsIfChanged
        MethodNode hp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$syncPlayerVarsIfChanged",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/arphex/network/ArphexModVariables$PlayerVariables;)V",
            null, null);
        LabelNode lblPSkip = new LabelNode();
        InsnList hpi = hp.instructions;
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hpi.add(new InsnNode(Opcodes.ICONST_0));
        hpi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$PlayerVariables", "_syncDirty", "Z"));
        hpi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/util/ProblemReporter", "DISCARDING",
            "Lnet/minecraft/util/ProblemReporter;"));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hpi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        hpi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/storage/TagValueOutput",
            "createWithContext", "(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/world/level/storage/TagValueOutput;", false));
        hpi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hpi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name + "$PlayerVariables",
            "serialize", "(Lnet/minecraft/world/level/storage/ValueOutput;)V", false));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hpi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/TagValueOutput",
            "buildResult", "()Lnet/minecraft/nbt/CompoundTag;", false));
        hpi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hpi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$PlayerVariables", "oalgo$lastSyncedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        hpi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "equals", "(Ljava/lang/Object;)Z", false));
        hpi.add(new JumpInsnNode(Opcodes.IFNE, lblPSkip));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hpi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$PlayerVariables", "oalgo$lastSyncedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hpi.add(new TypeInsnNode(Opcodes.NEW, cn.name + "$PlayerVariablesSyncMessage"));
        hpi.add(new InsnNode(Opcodes.DUP));
        hpi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hpi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name + "$PlayerVariablesSyncMessage", "<init>",
            "(Lnet/arphex/network/ArphexModVariables$PlayerVariables;)V", false));
        hpi.add(new InsnNode(Opcodes.ICONST_0));
        hpi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        hpi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
            "sendToPlayer", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        hpi.add(lblPSkip);
        hpi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/server/level/ServerPlayer",
            cn.name + "$PlayerVariables",
            "net/minecraft/world/level/storage/TagValueOutput",
            "net/minecraft/nbt/CompoundTag"
        }, 0, new Object[]{}));
        hpi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hp);

        // Rewrite onWorldTick
        MethodNode wt = getMethod(cn, "onWorldTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        wt.instructions.clear();
        wt.tryCatchBlocks.clear();
        LabelNode lblMapCheck = new LabelNode();
        LabelNode lblWtRet = new LabelNode();
        InsnList wi = wt.instructions;
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        wi.add(new JumpInsnNode(Opcodes.IFEQ, lblWtRet));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name + "$WorldVariables",
            "get", "(Lnet/minecraft/world/level/LevelAccessor;)Lnet/arphex/network/ArphexModVariables$WorldVariables;", false));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new JumpInsnNode(Opcodes.IFNULL, lblMapCheck));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$WorldVariables", "_syncDirty", "Z"));
        wi.add(new JumpInsnNode(Opcodes.IFEQ, lblMapCheck));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$syncWorldVarsIfChanged",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/arphex/network/ArphexModVariables$WorldVariables;)V", false));
        wi.add(lblMapCheck);
        wi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/neoforged/neoforge/event/tick/LevelTickEvent$Post",
            "net/minecraft/world/level/Level",
            "net/minecraft/server/level/ServerLevel",
            cn.name + "$WorldVariables"
        }, 0, new Object[]{}));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name + "$MapVariables",
            "get", "(Lnet/minecraft/world/level/LevelAccessor;)Lnet/arphex/network/ArphexModVariables$MapVariables;", false));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new JumpInsnNode(Opcodes.IFNULL, lblWtRet));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$MapVariables", "_syncDirty", "Z"));
        wi.add(new JumpInsnNode(Opcodes.IFEQ, lblWtRet));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$syncMapVarsIfChanged",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/arphex/network/ArphexModVariables$MapVariables;)V", false));
        wi.add(lblWtRet);
        wi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "net/minecraft/world/level/Level"
        }, 0, new Object[]{}));
        wi.add(new InsnNode(Opcodes.RETURN));

        // Helper oalgo$syncWorldVarsIfChanged
        MethodNode hw = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$syncWorldVarsIfChanged",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/arphex/network/ArphexModVariables$WorldVariables;)V",
            null, null);
        LabelNode lblWSkip = new LabelNode();
        InsnList hwi = hw.instructions;
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hwi.add(new InsnNode(Opcodes.ICONST_0));
        hwi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$WorldVariables", "_syncDirty", "Z"));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hwi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
        hwi.add(new InsnNode(Opcodes.DUP));
        hwi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hwi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        hwi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name + "$WorldVariables",
            "save", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;", false));
        hwi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hwi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$WorldVariables", "oalgo$lastSyncedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        hwi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "equals", "(Ljava/lang/Object;)Z", false));
        hwi.add(new JumpInsnNode(Opcodes.IFNE, lblWSkip));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hwi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$WorldVariables", "oalgo$lastSyncedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hwi.add(new TypeInsnNode(Opcodes.NEW, cn.name + "$SavedDataSyncMessage"));
        hwi.add(new InsnNode(Opcodes.DUP));
        hwi.add(new InsnNode(Opcodes.ICONST_1));
        hwi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hwi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name + "$SavedDataSyncMessage", "<init>",
            "(ILnet/minecraft/world/level/saveddata/SavedData;)V", false));
        hwi.add(new InsnNode(Opcodes.ICONST_0));
        hwi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        hwi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
            "sendToPlayersInDimension", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        hwi.add(lblWSkip);
        hwi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/server/level/ServerLevel", cn.name + "$WorldVariables", "net/minecraft/nbt/CompoundTag"
        }, 0, new Object[]{}));
        hwi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hw);

        // Helper oalgo$syncMapVarsIfChanged
        MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$syncMapVarsIfChanged",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/arphex/network/ArphexModVariables$MapVariables;)V",
            null, null);
        LabelNode lblMSkip = new LabelNode();
        InsnList hmi = hm.instructions;
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hmi.add(new InsnNode(Opcodes.ICONST_0));
        hmi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$MapVariables", "_syncDirty", "Z"));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hmi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
        hmi.add(new InsnNode(Opcodes.DUP));
        hmi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        hmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name + "$MapVariables",
            "save", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;", false));
        hmi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hmi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name + "$MapVariables", "oalgo$lastSyncedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        hmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "equals", "(Ljava/lang/Object;)Z", false));
        hmi.add(new JumpInsnNode(Opcodes.IFNE, lblMSkip));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hmi.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name + "$MapVariables", "oalgo$lastSyncedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        hmi.add(new TypeInsnNode(Opcodes.NEW, cn.name + "$SavedDataSyncMessage"));
        hmi.add(new InsnNode(Opcodes.DUP));
        hmi.add(new InsnNode(Opcodes.ICONST_0));
        hmi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hmi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name + "$SavedDataSyncMessage", "<init>",
            "(ILnet/minecraft/world/level/saveddata/SavedData;)V", false));
        hmi.add(new InsnNode(Opcodes.ICONST_0));
        hmi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        hmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
            "sendToAllPlayers", "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        hmi.add(lblMSkip);
        hmi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/server/level/ServerLevel", cn.name + "$MapVariables", "net/minecraft/nbt/CompoundTag"
        }, 0, new Object[]{}));
        hmi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hm);
        return true;
    }

    static boolean addLastSyncedTagField(ClassNode cn) {
        if (hasField(cn, "oalgo$lastSyncedTag")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_TRANSIENT, "oalgo$lastSyncedTag",
            "Lnet/minecraft/nbt/CompoundTag;", null, null));
        return true;
    }

    static boolean patchMapVariables(ClassNode cn) {
        boolean changed = addLastSyncedTagField(cn);
        MethodNode g = getMethod(cn, "get",
            "(Lnet/minecraft/world/level/LevelAccessor;)Lnet/arphex/network/ArphexModVariables$MapVariables;");
        boolean already = false;
        for (AbstractInsnNode n = g.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                already = true;
                break;
            }
        }
        if (!already) {
            g.instructions.clear();
            g.tryCatchBlocks.clear();
            LabelNode lblClient = new LabelNode();
            InsnList gi = g.instructions;
            gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/ServerLevelAccessor"));
            gi.add(new JumpInsnNode(Opcodes.IFEQ, lblClient));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/ServerLevelAccessor"));
            gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor",
                "getLevel", "()Lnet/minecraft/server/level/ServerLevel;", true));
            gi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gi.add(new JumpInsnNode(Opcodes.IFNULL, lblClient));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            gi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            gi.add(new JumpInsnNode(Opcodes.IFNULL, lblClient));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/Level",
                "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                "getLevel", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
            gi.add(new VarInsnNode(Opcodes.ASTORE, 3));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            gi.add(new JumpInsnNode(Opcodes.IFNULL, lblClient));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getDataStorage", "()Lnet/minecraft/world/level/storage/SavedDataStorage;", false));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "TYPE", "Lnet/minecraft/world/level/saveddata/SavedDataType;"));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/SavedDataStorage",
                "computeIfAbsent", "(Lnet/minecraft/world/level/saveddata/SavedDataType;)Lnet/minecraft/world/level/saveddata/SavedData;", false));
            gi.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
            gi.add(new InsnNode(Opcodes.ARETURN));
            gi.add(lblClient);
            gi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/LevelAccessor"}, 0, new Object[]{}));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clientSide", "L" + cn.name + ";"));
            gi.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        return changed;
    }

    static boolean patchPlayerVariablesSyncMsg(ClassNode cn) {
        boolean changed = patchExceptionallyMsg(cn, "lambda$handleData$1");
        MethodNode dec = getMethod(cn, "lambda$static$1",
            "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)Lnet/arphex/network/ArphexModVariables$PlayerVariablesSyncMessage;");
        boolean hasNullCheck = false;
        for (AbstractInsnNode n = dec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                hasNullCheck = true;
                break;
            }
        }
        if (!hasNullCheck) {
            dec.instructions.clear();
            dec.tryCatchBlocks.clear();
            LabelNode lblRet = new LabelNode();
            InsnList di = dec.instructions;
            di.add(new TypeInsnNode(Opcodes.NEW, cn.name));
            di.add(new InsnNode(Opcodes.DUP));
            di.add(new TypeInsnNode(Opcodes.NEW, "net/arphex/network/ArphexModVariables$PlayerVariables"));
            di.add(new InsnNode(Opcodes.DUP));
            di.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/arphex/network/ArphexModVariables$PlayerVariables", "<init>", "()V", false));
            di.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>",
                "(Lnet/arphex/network/ArphexModVariables$PlayerVariables;)V", false));
            di.add(new VarInsnNode(Opcodes.ASTORE, 1));
            di.add(new VarInsnNode(Opcodes.ALOAD, 0));
            di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf",
                "readNbt", "()Lnet/minecraft/nbt/CompoundTag;", false));
            di.add(new VarInsnNode(Opcodes.ASTORE, 2));
            di.add(new VarInsnNode(Opcodes.ALOAD, 2));
            di.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            di.add(new VarInsnNode(Opcodes.ALOAD, 1));
            di.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "data", "Lnet/arphex/network/ArphexModVariables$PlayerVariables;"));
            di.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/util/ProblemReporter", "DISCARDING",
                "Lnet/minecraft/util/ProblemReporter;"));
            di.add(new VarInsnNode(Opcodes.ALOAD, 0));
            di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf",
                "registries", "()Lnet/minecraft/core/HolderGetter$Provider;", false));
            di.add(new VarInsnNode(Opcodes.ALOAD, 2));
            di.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/storage/TagValueInput",
                "create", "(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/level/storage/ValueInput;", false));
            di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/arphex/network/ArphexModVariables$PlayerVariables",
                "deserialize", "(Lnet/minecraft/world/level/storage/ValueInput;)V", false));
            di.add(lblRet);
            di.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                "net/minecraft/network/RegistryFriendlyByteBuf", cn.name, "net/minecraft/nbt/CompoundTag"
            }, 0, new Object[]{}));
            di.add(new VarInsnNode(Opcodes.ALOAD, 1));
            di.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        return changed;
    }

    // 8. 4 screens: replace InputConstants.getKey(e).getValue() == 256 with e.isEscape()
    static boolean patchScreenEscape(ClassNode cn) {
        MethodNode mn = getMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("isEscape")) return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        LabelNode lblSuper = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "isEscape", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lblSuper));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "closeContainer", "()V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lblSuper);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/input/KeyEvent"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen",
            "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 9. ArphexJigsawOnTickUpdateProcedure: respawn getZ()->getX() against x+100 / x-230, and same BlockPos for pos & pivot
    static boolean patchArphexJigsaw(ClassNode cn) {
        boolean changed = false;
        MethodNode mn = getMethod(cn, "execute", "(Lnet/minecraft/world/level/LevelAccessor;DDD)V");
        // (a) For any `getRespawnData().pos().getZ(); i2d; dload_1` (local 1 is x), rewrite getZ -> getX
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/BlockPos") && m.name.equals("getZ")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.I2D
                        && n2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.DLOAD && v.var == 1) {
                    m.name = "getX";
                    changed = true;
                }
            }
        }
        // (b) Route placeInWorld calls whose preceding BlockPos args use RandomSource.create() through oalgo$placeSamePivot
        if (!hasMethod(cn, "oalgo$placeSamePivot",
                "(Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;Lnet/minecraft/util/RandomSource;I)Z")) {
            int replaced = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate")
                        && m.name.equals("placeInWorld")) {
                    // Check if RandomSource.create() occurred within the previous 60 instructions
                    boolean hasRandCreate = false;
                    AbstractInsnNode cur = n.getPrevious();
                    for (int k = 0; k < 60 && cur != null; k++, cur = cur.getPrevious()) {
                        if (cur instanceof MethodInsnNode cm && cm.owner.equals("net/minecraft/util/RandomSource")
                                && cm.name.equals("create")) {
                            hasRandCreate = true;
                            break;
                        }
                    }
                    if (hasRandCreate) {
                        mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$placeSamePivot",
                            "(Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;Lnet/minecraft/util/RandomSource;I)Z",
                            false));
                        replaced++;
                    }
                }
            }
            require(replaced >= 1, "ArphexJigsawOnTickUpdateProcedure random-Y placeInWorld");
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$placeSamePivot",
                "(Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate;Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;Lnet/minecraft/util/RandomSource;I)Z",
                null, null);
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate",
                "placeInWorld",
                "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;Lnet/minecraft/util/RandomSource;I)Z",
                false));
            hi.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed;
    }

    // 10. CompassTestItemInInventoryTickProcedure: replace 3 performPrefixedCommand("scoreboard objectives remove ...")
    static boolean patchCompassTest(ClassNode cn) {
        if (hasMethod(cn, "oalgo$removeObjective", "(Lnet/minecraft/world/level/LevelAccessor;Ljava/lang/String;)V")) {
            return false;
        }
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if (m.name.equals("execute")) { mn = m; break; }
        require(mn != null, "CompassTestItemInInventoryTickProcedure.execute");
        List<MethodInsnNode> cmds = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/commands/Commands")
                    && m.name.equals("performPrefixedCommand")) {
                AbstractInsnNode ldc = prevReal(n.getPrevious());
                if (ldc instanceof LdcInsnNode l && l.cst instanceof String s
                        && s.startsWith("scoreboard objectives remove arphextriang")) {
                    cmds.add(m);
                }
            }
        }
        require(cmds.size() == 3, "CompassTest 3 remove commands, found " + cmds.size());
        for (MethodInsnNode cmd : cmds) {
            LdcInsnNode ldc = (LdcInsnNode) prevReal(cmd.getPrevious());
            String objName = ((String) ldc.cst).substring("scoreboard objectives remove ".length()).trim();
            // Walk back to enclosing `aload 0; instanceof ServerLevel`
            AbstractInsnNode start = cmd;
            while (start != null) {
                if (start instanceof TypeInsnNode t && t.getOpcode() == Opcodes.INSTANCEOF
                        && t.desc.equals("net/minecraft/server/level/ServerLevel")) {
                    AbstractInsnNode a0 = prevReal(start.getPrevious());
                    if (a0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                        start = a0;
                        break;
                    }
                }
                start = prevReal(start.getPrevious());
            }
            require(start != null, "CompassTest enclosing ServerLevel check for " + objName);
            // Keep enclosing `ifne`/`ifeq` label target after cmd untouched
            AbstractInsnNode after = cmd.getNext();
            AbstractInsnNode cur = start;
            while (cur != null && cur != after) {
                AbstractInsnNode nx = cur.getNext();
                if (cur.getOpcode() >= 0 || cur instanceof FrameNode) {
                    mn.instructions.remove(cur);
                }
                cur = nx;
            }
            InsnList call = new InsnList();
            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
            call.add(new LdcInsnNode(objName));
            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeObjective",
                "(Lnet/minecraft/world/level/LevelAccessor;Ljava/lang/String;)V", false));
            mn.instructions.insertBefore(after, call);
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$removeObjective",
            "(Lnet/minecraft/world/level/LevelAccessor;Ljava/lang/String;)V", null, null);
        LabelNode lblRet = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lblRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
            "getScoreboard", "()Lnet/minecraft/server/ServerScoreboard;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/scores/Scoreboard",
            "getObjective", "(Ljava/lang/String;)Lnet/minecraft/world/scores/Objective;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/scores/Scoreboard",
            "removeObjective", "(Lnet/minecraft/world/scores/Objective;)V", false));
        hi.add(lblRet);
        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/minecraft/world/level/LevelAccessor", "java/lang/String"
        }, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    // 11. ExtraProceduresSupport: null-check getServer() in 3 methods
    static boolean patchExtraProceduresSupport(ClassNode cn) {
        boolean changed = false;
        // setPersistentItemCooldown: `astore 5` right after getServer(); check IFNULL -> return
        {
            MethodNode mn = getMethod(cn, "setPersistentItemCooldown",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/item/ItemStack;D)V");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("getServer")
                        && nextReal(nextReal(n.getNext()).getNext()) instanceof VarInsnNode v
                        && nextReal(v.getNext()) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.name.equals("getServer")) {
                        AbstractInsnNode st = nextReal(n.getNext());
                        require(st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 5,
                            "ExtraProceduresSupport.setPersistentItemCooldown astore 5");
                        LabelNode lblOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 5));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(lblOk);
                        g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                            "net/minecraft/world/entity/Entity",
                            "net/minecraft/world/item/ItemStack",
                            Opcodes.DOUBLE,
                            "net/minecraft/server/level/ServerPlayer",
                            "net/minecraft/server/MinecraftServer"
                        }, 0, new Object[]{}));
                        mn.instructions.insert(st, g);
                        changed = true;
                        break;
                    }
                }
            }
        }
        // restorePersistentItemCooldowns
        {
            MethodNode mn = getMethod(cn, "restorePersistentItemCooldowns",
                "(Lnet/minecraft/server/level/ServerPlayer;)V");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("getServer")
                        && nextReal(nextReal(n.getNext()).getNext()) instanceof VarInsnNode v
                        && nextReal(v.getNext()) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.name.equals("getServer")) {
                        AbstractInsnNode st = nextReal(n.getNext());
                        require(st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 1,
                            "ExtraProceduresSupport.restorePersistentItemCooldowns astore 1");
                        LabelNode lblOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(lblOk);
                        g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                            "net/minecraft/server/level/ServerPlayer",
                            "net/minecraft/server/MinecraftServer"
                        }, 0, new Object[]{}));
                        mn.instructions.insert(st, g);
                        changed = true;
                        break;
                    }
                }
            }
        }
        // playerSpawnCoordinate: guard getServer() == null -> return 0
        {
            MethodNode mn = getMethod(cn, "playerSpawnCoordinate",
                "(Lnet/minecraft/world/entity/Entity;Ljava/lang/String;I)I");
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("oalgo$safeGetLevel")) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/server/MinecraftServer")
                            && m.name.equals("getLevel")) {
                        mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$safeGetLevel",
                            "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;",
                            false));
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                            "oalgo$safeGetLevel",
                            "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;",
                            null, null);
                        LabelNode lblNull = new LabelNode();
                        InsnList hi = h.instructions;
                        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblNull));
                        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                            "getLevel", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
                        hi.add(new InsnNode(Opcodes.ARETURN));
                        hi.add(lblNull);
                        hi.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                            "net/minecraft/server/MinecraftServer", "net/minecraft/resources/ResourceKey"
                        }, 0, new Object[]{}));
                        hi.add(new InsnNode(Opcodes.ACONST_NULL));
                        hi.add(new InsnNode(Opcodes.ARETURN));
                        cn.methods.add(h);
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    static byte[] patchClass(String name, byte[] bytes, int[] count) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        boolean c = switch (name) {
            case "net/arphex/world/inventory/BackpackMenu.class",
                 "net/arphex/world/inventory/SuperBackpackMenu.class",
                 "net/arphex/world/inventory/WayfinderMenu.class" -> patchBagMenu(cn);
            case "net/arphex/init/ArphexModKeyMappings$1.class",
                 "net/arphex/init/ArphexModKeyMappings$2.class" -> patchKeyMappingAnon(cn);
            case "net/arphex/network/SpacePressMessage.class",
                 "net/arphex/network/PowerBindMessage.class" -> patchPressMessage(cn);
            case "net/arphex/network/InherentPowersButtonMessage.class" ->
                patchButtonMessage(cn, "net/arphex/world/inventory/InherentPowersMenu");
            case "net/arphex/network/WayfinderButtonMessage.class" ->
                patchButtonMessage(cn, "net/arphex/world/inventory/WayfinderMenu");
            case "net/arphex/network/MenuStateUpdateMessage.class" ->
                patchExceptionallyMsg(cn, "lambda$handleMenuState$1");
            case "net/arphex/ArphexMod.class" -> patchArphexMod(cn);
            case "net/arphex/network/ArphexModVariables.class" -> patchArphexModVariables(cn);
            case "net/arphex/network/ArphexModVariables$MapVariables.class" -> patchMapVariables(cn);
            case "net/arphex/network/ArphexModVariables$WorldVariables.class",
                 "net/arphex/network/ArphexModVariables$PlayerVariables.class" -> addLastSyncedTagField(cn);
            case "net/arphex/network/ArphexModVariables$PlayerVariablesSyncMessage.class" -> patchPlayerVariablesSyncMsg(cn);
            case "net/arphex/network/ArphexModVariables$SavedDataSyncMessage.class" ->
                patchExceptionallyMsg(cn, "lambda$handleData$1");
            case "net/arphex/client/gui/BackpackScreen.class",
                 "net/arphex/client/gui/InherentPowersScreen.class",
                 "net/arphex/client/gui/SuperBackpackScreen.class",
                 "net/arphex/client/gui/WayfinderScreen.class" -> patchScreenEscape(cn);
            case "net/arphex/procedures/ArphexJigsawOnTickUpdateProcedure.class" -> patchArphexJigsaw(cn);
            case "net/arphex/procedures/CompassTestItemInInventoryTickProcedure.class" -> patchCompassTest(cn);
            case "net/arphex/extras/ExtraProceduresSupport.class" -> patchExtraProceduresSupport(cn);
            default -> false;
        };
        if (!c) return null;
        count[0]++;
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        List<String> targets = Arrays.asList(Arrays.copyOfRange(args, 3, args.length));
        int[] count = new int[1];
        List<String> changed = new ArrayList<>();
        for (String name : targets) {
            Path p = inDir.resolve(name);
            if (!Files.exists(p)) throw new IllegalStateException("Missing extracted class: " + name);
            byte[] patched = patchClass(name, Files.readAllBytes(p), count);
            if (patched != null) {
                changed.add(name);
                if (mode.equals("apply")) {
                    Path out = outDir.resolve(name);
                    Files.createDirectories(out.getParent());
                    Files.write(out, patched);
                }
            }
        }
        System.out.println("MODE=" + mode + " CHANGED=" + count[0] + " FILES=" + changed);
        if (mode.equals("check")) System.exit(count[0] == 0 ? 0 : 1);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise RuntimeError(f"No ASM jars found under {asm_dir}")
    return os.pathsep.join(jars)


def compile_helper(tmp: Path, asm_dir: Path, jdk_bin: Path) -> str:
    src = tmp / "PatchArphexV25.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = asm_classpath(asm_dir)
    javac = str(jdk_bin / ("javac.exe" if os.name == "nt" else "javac"))
    proc = subprocess.run([javac, "-cp", cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return cp + os.pathsep + str(tmp)


def check_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n)), "r") as jz:
                        if jz.testzip() is not None:
                            bad_jij.append(n)
                except Exception:
                    bad_jij.append(n)
    return tz, dups, bad_jij


def run_patch(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path) -> int:
    java = str(jdk_bin / ("java.exe" if os.name == "nt" else "java"))
    with zipfile.ZipFile(jar_path, "r") as zin:
        znames = set(zin.namelist())
        data_needs_change = (
            (STALE_PLURAL_TAG in znames and CANONICAL_SINGULAR_TAG in znames)
            or (OLD_FORGE_TAG in znames)
        )
        remove_plural = STALE_PLURAL_TAG in znames and CANONICAL_SINGULAR_TAG in znames
        migrate_forge = OLD_FORGE_TAG in znames
        if migrate_forge and NEW_NEOFORGE_TAG in znames:
            raise RuntimeError(f"Both {OLD_FORGE_TAG} and {NEW_NEOFORGE_TAG} present")
        if remove_plural:
            if zin.read(STALE_PLURAL_TAG) != zin.read(CANONICAL_SINGULAR_TAG):
                raise RuntimeError("Plural and singular arphex entity_type tags differ!")

    with tempfile.TemporaryDirectory(prefix="arphex_v25_") as td:
        tmp = Path(td)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        cp = compile_helper(tmp, asm_dir, jdk_bin)
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    raise RuntimeError(f"Missing target class in JAR: {tc}")
                dest = in_dir / tc
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zin.read(tc))
        proc = subprocess.run(
            [java, "-cp", cp, "PatchArphexV25", mode, str(in_dir), str(out_dir), *TARGET_CLASSES],
            capture_output=True,
            text=True,
        )
        print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            print(f"DATA_NEEDS_CHANGE={data_needs_change} (remove_plural={remove_plural}, migrate_forge={migrate_forge})")
            return 0 if (proc.returncode == 0 and not data_needs_change) else 1
        if proc.returncode != 0:
            raise RuntimeError(f"Java patcher failed rc={proc.returncode}")

        replacements: dict[str, bytes] = {}
        for p in out_dir.rglob("*.class"):
            replacements[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        if not replacements and not data_needs_change:
            print("No changes needed (already patched).")
            return 0

        out_jar = tmp / "patched.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            forge_data: bytes | None = None
            for info in zin.infolist():
                fn = info.filename
                if fn in seen:
                    continue
                if remove_plural and fn == STALE_PLURAL_TAG:
                    continue
                if migrate_forge and fn == OLD_FORGE_TAG:
                    forge_data = zin.read(fn)
                    continue
                seen.add(fn)
                zi = zipfile.ZipInfo(fn, date_time=DETERMINISTIC_ZIP_DATE)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                if fn in replacements:
                    zout.writestr(zi, replacements[fn])
                else:
                    zout.writestr(zi, zin.read(fn))
            if forge_data is not None and NEW_NEOFORGE_TAG not in seen:
                zi = zipfile.ZipInfo(NEW_NEOFORGE_TAG, date_time=DETERMINISTIC_ZIP_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, forge_data)
        os.replace(out_jar, jar_path)
        return 0


def self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="arphex_v25_st_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        c = tmp / "c.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        neg_before = run_patch(a, "check", asm_dir, jdk_bin)
        run_patch(a, "apply", asm_dir, jdk_bin)
        sha_a1 = sha256_file(a)
        check_after = run_patch(a, "check", asm_dir, jdk_bin)

        shutil.copy2(a, c)
        run_patch(c, "apply", asm_dir, jdk_bin)
        sha_c = sha256_file(c)

        run_patch(b, "apply", asm_dir, jdk_bin)
        sha_b = sha256_file(b)

        tz, dups, bad_jij = check_jar_integrity(a)
        idem = (sha_a1 == sha_c) and (check_after == 0)
        det = (sha_a1 == sha_b)
        neg = (neg_before != 0)
        print(
            f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} "
            f"sha={sha_a1}"
        )
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default=str(DEFAULT_TARGET_JAR))
    ap.add_argument("--jar", default=None)
    ap.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR))
    ap.add_argument("--jdk-bin", default=str(DEFAULT_JDK_BIN))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    jar_path = Path(args.jar if args.jar else args.target)
    if jar_path.is_dir():
        jar_path = jar_path / DEFAULT_TARGET_JAR.name
    asm_dir = Path(args.asm_dir)
    jdk_bin = Path(args.jdk_bin)

    if args.self_test:
        return self_test(jar_path, asm_dir, jdk_bin)
    if args.check:
        return run_patch(jar_path, "check", asm_dir, jdk_bin)
    return run_patch(jar_path, "apply", asm_dir, jdk_bin)


if __name__ == "__main__":
    raise SystemExit(main())
