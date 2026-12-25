#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + asset patcher for deeperdarker-neoforge-26.4-1.4.1.jar (Wave 3 Slice 12).

Fixes 13 proven bugs in Deeper and Darker (MC 26.4):
1. IceLilyBlock.getStateForPlacement: check DataComponents.CUSTOM_DATA ("has_flower" == false)
   matching DeeperDarkerEvents.breakEvent (previously checked DataComponents.ENTITY_DATA, so
   flowerless Ice Lilies always regrew flowers when placed).
2. SoulElytraItem.inventoryTick: remove dead `if (level.isClientSide())` on ServerLevel so the
   boost cooldown overlay actually displays.
3. SoulElytraItem.equipableComponent + DeeperDarkerClientEvents.addLayers + equipment asset:
   add `assets/deeperdarker/equipment/soul_elytra.json` and copy
   `assets/deeperdarker/textures/entity/soul_elytra.png` to
   `assets/deeperdarker/textures/entity/equipment/wings/soul_elytra.png`, point Soul Elytra's
   Equippable assetId to `deeperdarker:soul_elytra`, and skip adding the duplicate no-override
   SoulElytraRenderer (WingsLayer) in DeeperDarkerClientEvents so wings render once with the
   correct Soul Elytra texture.
4. SculkJawBlockEntity: call setChanged() in stealXP() and override preRemoveSideEffects() to
   award stored XP via ExperienceOrb.award() BEFORE LevelChunk.removeBlockEntity() deletes the BE
   (SculkJawBlock.affectNeighborsAfterRemoval always saw null BE in MC 26.4).
5. SculkJawBlock.entityInside: skip hurting / stealing XP from creative players and sculk mobs.
6. SculkTransmitterItem.transmit & stillValid: null-check getServer() and linkedLevel so a
   removed/unloaded dimension cannot NPE (or crash every tick in ServerPlayer.tick()).
7. SculkSnapper: guard enchanted-book drop logic in tick() with !level.isClientSide() and
   enchantments.size() >= 2; persist `droppedBooks` in addAdditionalSaveData/readAdditionalSaveData.
8. SonorousStaffItem.inventoryTick: skip rewriting DataComponents.CUSTOM_DATA when `charged`
   is unchanged (stops 20x/s inventory sync packets and GC churn).
9. WardenHeartItem.inventoryTick: replace RandomSource.create() with owner.getRandom().
10. SoulElytraClientPacket.lambda$handle$0: null-check Minecraft.getInstance().player.
11. ShriekWorm.tick: guard setBlock(..., INFESTED_SCULK, 3) with !level.isClientSide().
12. DisturbanceGoal.canContinueToUse: compare targetPos and disturbanceLocation with
    Objects.equals instead of `==`.
13. AnglerFish.getBucketItemStack: return ItemStack.EMPTY instead of null.

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES), explicit
F_NEW FrameNodes, CheckClassAdapter + BasicVerifier, and deterministic ZIP timestamps.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\deeperdarker-neoforge-26.4-1.4.1.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

SOUL_ELYTRA_ASSET_JSON = (
    b'{\n'
    b'  "layers": {\n'
    b'    "wings": [\n'
    b'      {\n'
    b'        "texture": "deeperdarker:soul_elytra"\n'
    b'      }\n'
    b'    ]\n'
    b'  }\n'
    b'}\n'
)
SRC_WINGS_TEX = "assets/deeperdarker/textures/entity/soul_elytra.png"
DST_WINGS_TEX = "assets/deeperdarker/textures/entity/equipment/wings/soul_elytra.png"
DST_EQUIP_JSON = "assets/deeperdarker/equipment/soul_elytra.json"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchDeeperDarkerV25 {
    static final String MARK_HELPER = "oalgo$isFlowerless";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c.getOpcode() == -1)) c = c.getNext();
        return c;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader cr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        cr.accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static ClassNode readNode(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static int patchIceLily(ClassNode cn, boolean[] changed) {
        int hits = 0;
        if (!hasMethod(cn, "oalgo$isFlowerless", "(Lnet/minecraft/world/item/ItemStack;)Z")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$isFlowerless", "(Lnet/minecraft/world/item/ItemStack;)Z", null, null);
            InsnList il = mn.instructions;
            LabelNode lCheckEntity = new LabelNode();
            LabelNode lRetTrue = new LabelNode();
            // CustomData cd = (CustomData) stack.get(DataComponents.CUSTOM_DATA);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "CUSTOM_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/component/CustomData"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckEntity));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/CustomData", "copyTag", "()Lnet/minecraft/nbt/CompoundTag;", false));
            il.add(new LdcInsnNode("has_flower"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getBooleanOr", "(Ljava/lang/String;Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetTrue));
            il.add(lCheckEntity);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/component/CustomData"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "ENTITY_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lRetTrue);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/component/CustomData"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }
        MethodNode gsp = findMethod(cn, "getStateForPlacement", "(Lnet/minecraft/world/item/context/BlockPlaceContext;)Lnet/minecraft/world/level/block/state/BlockState;");
        if (gsp != null) {
            for (AbstractInsnNode n = gsp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                        && "net/minecraft/core/component/DataComponents".equals(f.owner)
                        && "ENTITY_DATA".equals(f.name)) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "net/minecraft/world/item/ItemStack".equals(m.owner)
                            && "has".equals(m.name)) {
                        gsp.instructions.remove(n);
                        gsp.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                                "oalgo$isFlowerless", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
        }
        return hits;
    }

    static int patchSoulElytraItem(ClassNode cn, boolean[] changed) {
        int hits = 0;
        // 1. inventoryTick: drop dead `if (level.isClientSide())` on ServerLevel -> replace POP + jump logic with ICONST_1
        MethodNode tick = findMethod(cn, "inventoryTick", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (tick != null) {
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "net/minecraft/server/level/ServerLevel".equals(m.owner)
                        && "isClientSide".equals(m.name) && "()Z".equals(m.desc)) {
                    tick.instructions.insertBefore(m, new InsnNode(Opcodes.POP));
                    tick.instructions.set(m, new InsnNode(Opcodes.ICONST_1));
                    changed[0] = true;
                    hits++;
                    break;
                }
            }
        }
        // 2. equipableComponent: replace EquipmentAssets.ELYTRA with ResourceKey.create(EquipmentAssets.ROOT_ID, DeeperDarker.rl("soul_elytra"))
        MethodNode eq = findMethod(cn, "equipableComponent", "()Lnet/minecraft/world/item/equipment/Equippable;");
        if (eq != null) {
            for (AbstractInsnNode n = eq.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                        && "net/minecraft/world/item/equipment/EquipmentAssets".equals(f.owner)
                        && "ELYTRA".equals(f.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/equipment/EquipmentAssets", "ROOT_ID", "Lnet/minecraft/resources/ResourceKey;"));
                    rep.add(new LdcInsnNode("soul_elytra"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/kyanite/deeperdarker/DeeperDarker", "rl", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
                    eq.instructions.insert(f, rep);
                    eq.instructions.remove(f);
                    changed[0] = true;
                    hits++;
                    break;
                }
            }
        }
        return hits;
    }

    static int patchClientEvents(ClassNode cn, boolean[] changed) {
        int hits = 0;
        for (String target : new String[]{"addLayers", "lambda$addLayers$0"}) {
            for (MethodNode mn : cn.methods) {
                if (!target.equals(mn.name)) continue;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW
                            && "com/kyanite/deeperdarker/client/render/SoulElytraRenderer".equals(t.desc)) {
                        // Find the matching addLayer(RenderLayer) call followed by POP
                        AbstractInsnNode cur = n;
                        AbstractInsnNode end = null;
                        while (cur != null) {
                            if (cur instanceof MethodInsnNode m && "addLayer".equals(m.name)
                                    && "(Lnet/minecraft/client/renderer/entity/layers/RenderLayer;)Z".equals(m.desc)) {
                                AbstractInsnNode p = nextReal(cur);
                                end = (p != null && p.getOpcode() == Opcodes.POP) ? p : cur;
                                break;
                            }
                            cur = cur.getNext();
                        }
                        if (end != null) {
                            // Also remove the preceding ALOAD (renderer receiver)
                            AbstractInsnNode start = n.getPrevious();
                            while (start != null && start.getOpcode() == -1) start = start.getPrevious();
                            if (start != null && start.getOpcode() == Opcodes.ALOAD) {
                                AbstractInsnNode toRemove = start;
                                while (true) {
                                    AbstractInsnNode nxt = toRemove.getNext();
                                    mn.instructions.remove(toRemove);
                                    if (toRemove == end) break;
                                    toRemove = nxt;
                                }
                                changed[0] = true;
                                hits++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        return hits;
    }

    static int patchSculkJawBE(ClassNode cn, boolean[] changed) {
        int hits = 0;
        // 1. stealXP: call this.setChanged() before RETURN
        MethodNode steal = findMethod(cn, "stealXP", "(Lnet/minecraft/world/entity/player/Player;I)V");
        if (steal != null) {
            boolean already = false;
            for (AbstractInsnNode n = steal.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && "setChanged".equals(m.name)) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                for (AbstractInsnNode n = steal.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
                        steal.instructions.insertBefore(n, call);
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
        }
        // 2. Override preRemoveSideEffects(BlockPos, BlockState) to award stored XP before BE removal
        if (!hasMethod(cn, "preRemoveSideEffects", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "preRemoveSideEffects",
                    "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", null, null);
            InsnList il = mn.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/entity/BlockEntity",
                    "preRemoveSideEffects", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "experience", "I"));
            il.add(new JumpInsnNode(Opcodes.IFLE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/level/block/entity/BlockEntity", "level", "Lnet/minecraft/world/level/Level;"));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/level/block/entity/BlockEntity", "level", "Lnet/minecraft/world/level/Level;"));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "experience", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/entity/ExperienceOrb", "award",
                    "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/phys/Vec3;I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "experience", "I"));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }
        return hits;
    }

    static int patchSculkJawBlock(ClassNode cn, boolean[] changed) {
        int hits = 0;
        if (!hasMethod(cn, "oalgo$shouldSkipEntityInside", "(Lnet/minecraft/world/entity/Entity;)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$shouldSkipEntityInside", "(Lnet/minecraft/world/entity/Entity;)Z", null, null);
            InsnList il = h.instructions;
            LabelNode lNotPlayer = new LabelNode();
            LabelNode lNotMonster = new LabelNode();
            LabelNode lSkip = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotPlayer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isCreative", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            il.add(lNotPlayer);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/monster/Monster"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotMonster));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/kyanite/deeperdarker/util/DDTags$Misc", "SCULK", "Lnet/minecraft/tags/TagKey;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            il.add(lNotMonster);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lSkip);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
            changed[0] = true;
            hits++;
        }
        MethodNode ei = findMethod(cn, "entityInside", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/InsideBlockEffectApplier;Z)V");
        if (ei != null) {
            boolean already = false;
            for (AbstractInsnNode n = ei.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && "oalgo$shouldSkipEntityInside".equals(m.name)) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                LabelNode lCont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$shouldSkipEntityInside", "(Lnet/minecraft/world/entity/Entity;)Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lCont);
                guard.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                        cn.name,
                        "net/minecraft/world/level/block/state/BlockState",
                        "net/minecraft/world/level/Level",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/entity/Entity",
                        "net/minecraft/world/entity/InsideBlockEffectApplier",
                        Opcodes.INTEGER
                }, 0, new Object[]{}));
                ei.instructions.insert(guard);
                changed[0] = true;
                hits++;
            }
        }
        return hits;
    }

    static int patchSculkTransmitter(ClassNode cn, boolean[] changed) {
        int hits = 0;
        if (!hasMethod(cn, "oalgo$getLinkedLevel", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$getLinkedLevel",
                    "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;",
                    null, null);
            InsnList il = mn.instructions;
            LabelNode lNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getLevel",
                    "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                    "net/minecraft/world/entity/player/Player",
                    "net/minecraft/resources/ResourceKey",
                    "net/minecraft/server/MinecraftServer"
            }, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }
        if (!hasMethod(cn, "oalgo$canConnectSafe", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$canConnectSafe", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", null, null);
            InsnList il = mn.instructions;
            LabelNode lNonNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNonNull);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "canConnect", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }
        if (!hasMethod(cn, "oalgo$matchesSavedBlock", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Ljava/lang/String;)Z")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$matchesSavedBlock", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Ljava/lang/String;)Z", null, null);
            InsnList il = mn.instructions;
            LabelNode lNonNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNonNull);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "getDescriptionId", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }

        // Replace player.level().getServer().getLevel(dim) in transmit & stillValid
        for (String mname : new String[]{"transmit", "stillValid"}) {
            MethodNode mn = findMethod(cn, mname, mname.equals("transmit")
                    ? "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/InteractionResult;"
                    : "(Lnet/minecraft/world/entity/player/Player;)Z");
            if (mn == null) continue;
            // Rewrite getLevel -> oalgo$getLinkedLevel (dropping intermediate level().getServer() calls)
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "net/minecraft/server/MinecraftServer".equals(m.owner)
                        && "getLevel".equals(m.name)) {
                    // Find preceding getServer() and level() right before GlobalPos loading:
                    // bytecode is: aload player; invokevirtual level(); invokevirtual getServer(); <arg expr>; invokevirtual getLevel()
                    // Safer: replace `invokevirtual level(); invokevirtual getServer()`? No, arg expr sits between!
                    // Keep player on stack by calling helper via stack? Better: locate matching getServer() before it and save player into a fresh local? No, simplest:
                    // In transmit, player is local 1; in stillValid, player is local 0!
                    int playerVar = mname.equals("transmit") ? 1 : 0;
                    // Remove `aload player; invokevirtual level(); invokevirtual getServer()` and push player right before getLinkedLevel
                    AbstractInsnNode cur = m.getPrevious();
                    AbstractInsnNode getSrv = null;
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode pm && "getServer".equals(pm.name) && "net/minecraft/world/level/Level".equals(pm.owner)) {
                            getSrv = cur;
                            break;
                        }
                        cur = cur.getPrevious();
                    }
                    if (getSrv != null) {
                        AbstractInsnNode lvlCall = getSrv.getPrevious();
                        while (lvlCall != null && lvlCall.getOpcode() == -1) lvlCall = lvlCall.getPrevious();
                        AbstractInsnNode aloadPl = lvlCall != null ? lvlCall.getPrevious() : null;
                        while (aloadPl != null && aloadPl.getOpcode() == -1) aloadPl = aloadPl.getPrevious();
                        if (lvlCall instanceof MethodInsnNode lm && "level".equals(lm.name)
                                && aloadPl instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == playerVar) {
                            mn.instructions.remove(aloadPl);
                            mn.instructions.remove(lvlCall);
                            mn.instructions.remove(getSrv);
                            // Stack currently has [ResourceKey]. Insert oalgo$getLinkedLevelSwap(ResourceKey, Player) -> actually add swap helper?
                            // Simpler: use a fresh local slot? Even simpler: helper takes (ResourceKey, Player)!
                            if (!hasMethod(cn, "oalgo$getLinkedLevelSwap", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/server/level/ServerLevel;")) {
                                MethodNode sw = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                                        "oalgo$getLinkedLevelSwap",
                                        "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/server/level/ServerLevel;",
                                        null, null);
                                sw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                                sw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                sw.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getLinkedLevel",
                                        "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
                                sw.instructions.add(new InsnNode(Opcodes.ARETURN));
                                cn.methods.add(sw);
                            }
                            InsnList call = new InsnList();
                            call.add(new VarInsnNode(Opcodes.ALOAD, playerVar));
                            call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getLinkedLevelSwap",
                                    "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/server/level/ServerLevel;", false));
                            mn.instructions.insert(m, call);
                            mn.instructions.remove(m);
                            changed[0] = true;
                            hits++;
                            break;
                        }
                    }
                }
            }
            if (mname.equals("transmit")) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                            && cn.name.equals(m.owner) && "canConnect".equals(m.name)) {
                        mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canConnectSafe", m.desc, false));
                        changed[0] = true;
                        hits++;
                    }
                    n = nxt;
                }
            } else {
                // stillValid: replace linkedLevel.getBlockState(pos).getBlock().getDescriptionId().equals(blockName)
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "net/minecraft/world/level/Level".equals(m.owner) && "getBlockState".equals(m.name)) {
                        AbstractInsnNode gblk = nextReal(m);
                        AbstractInsnNode gdesc = gblk != null ? nextReal(gblk) : null;
                        AbstractInsnNode lvar = gdesc != null ? nextReal(gdesc) : null;
                        AbstractInsnNode eq = lvar != null ? nextReal(lvar) : null;
                        if (gblk instanceof MethodInsnNode m1 && "getBlock".equals(m1.name)
                                && gdesc instanceof MethodInsnNode m2 && "getDescriptionId".equals(m2.name)
                                && eq instanceof MethodInsnNode m3 && "equals".equals(m3.name)) {
                            mn.instructions.remove(m);
                            mn.instructions.remove(gblk);
                            mn.instructions.remove(gdesc);
                            mn.instructions.set(eq, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                                    "oalgo$matchesSavedBlock", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Ljava/lang/String;)Z", false));
                            changed[0] = true;
                            hits++;
                            break;
                        }
                    }
                }
            }
        }
        return hits;
    }

    static int patchSculkSnapper(ClassNode cn, boolean[] changed) {
        int hits = 0;
        // 1. Add helper oalgo$canDropBook(SculkSnapper)Z -> !level().isClientSide() && isTame()
        // Wait: wrap the drop block inside tick() right before registryAccess() lookup AND check enchantments.size() >= 2!
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (tick != null) {
            boolean already = false;
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && "isClientSide".equals(m.name)) {
                    // Check if there are already 2 isClientSide calls (one for client animations, one for our guard)
                    // Better check marker helper call!
                }
                if (n instanceof MethodInsnNode m && "oalgo$serverCanDropBook".equals(m.name)) {
                    already = true;
                    break;
                }
            }
            if (!hasMethod(cn, "oalgo$serverCanDropBook", "(Lcom/kyanite/deeperdarker/content/entities/SculkSnapper;)Z")) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$serverCanDropBook", "(Lcom/kyanite/deeperdarker/content/entities/SculkSnapper;)Z", null, null);
                InsnList il = h.instructions;
                LabelNode lNo = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNo));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isTame", "()Z", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNo);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);
                changed[0] = true;
                hits++;
            }
            if (!already) {
                // Replace first `aload_0; invokevirtual isTame()Z` in tick() with `aload_0; invokestatic oalgo$serverCanDropBook`
                for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && cn.name.equals(m.owner) && "isTame".equals(m.name) && "()Z".equals(m.desc)) {
                        tick.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$serverCanDropBook",
                                "(Lcom/kyanite/deeperdarker/content/entities/SculkSnapper;)Z", false));
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
            // Guard enchantments.size() < 2 before remove()
            if (!hasMethod(cn, "oalgo$hasTwoEnchants", "(Ljava/util/List;)Z")) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$hasTwoEnchants", "(Ljava/util/List;)Z", null, null);
                LabelNode lNo = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                h.instructions.add(new InsnNode(Opcodes.ICONST_2));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNo));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(lNo);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                // only add if we actually insert the jump below
                // Find the jump target of the book block (`ifge 291`) and insert right after `forEach`
                AbstractInsnNode afterForEach = null;
                LabelNode skipLabel = null;
                for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (skipLabel == null && n instanceof MethodInsnNode m && "oalgo$serverCanDropBook".equals(m.name)) {
                        AbstractInsnNode j = nextReal(m);
                        if (j instanceof JumpInsnNode jn) skipLabel = jn.label;
                    }
                    if (n instanceof MethodInsnNode m && "forEach".equals(m.name) && "net/minecraft/core/Registry".equals(m.owner)) {
                        afterForEach = m;
                        break;
                    }
                }
                if (afterForEach != null && skipLabel != null) {
                    cn.methods.add(h);
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasTwoEnchants", "(Ljava/util/List;)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, skipLabel));
                    tick.instructions.insert(afterForEach, guard);
                    changed[0] = true;
                    hits++;
                }
            }
        }
        // 2. Persist droppedBooks across chunk reload / server restart
        if (!hasMethod(cn, "addAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueOutput;)V")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "addAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueOutput;)V", null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/TamableAnimal",
                    "addAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueOutput;)V", false));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new LdcInsnNode("DroppedBooks"));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "droppedBooks", "I"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput",
                    "putInt", "(Ljava/lang/String;I)V", true));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }
        if (!hasMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V")) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V", null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/TamableAnimal",
                    "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V", false));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new LdcInsnNode("DroppedBooks"));
            mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput",
                    "getIntOr", "(Ljava/lang/String;I)I", true));
            mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "droppedBooks", "I"));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
            changed[0] = true;
            hits++;
        }
        return hits;
    }

    static int patchSonorousStaff(ClassNode cn, boolean[] changed) {
        int hits = 0;
        MethodNode mn = findMethod(cn, "inventoryTick", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (mn != null && !hasMethod(cn, "oalgo$updateCharged", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)V")) {
            // Clean replacement body using a helper method that only writes CUSTOM_DATA when charged actually changes
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$updateCharged", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)V", null, null);
            InsnList il = h.instructions;
            LabelNode lNotCharged = new LabelNode();
            LabelNode lHaveNext = new LabelNode();
            LabelNode lNoPrev = new LabelNode();
            LabelNode lHavePrev = new LabelNode();
            LabelNode lDone = new LabelNode();
            // boolean next = (player.getUseItem() == stack) && (stack.getUseDuration(player) - player.getUseItemRemainingTicks() >= 128);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUseItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotCharged));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getUseDuration", "(Lnet/minecraft/world/entity/LivingEntity;)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUseItemRemainingTicks", "()I", false));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNotCharged));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHaveNext));
            il.add(lNotCharged);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(lHaveNext);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player"}, 1, new Object[]{Opcodes.INTEGER}));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // next
            // CustomData cd = (CustomData) stack.get(DataComponents.CUSTOM_DATA);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "CUSTOM_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/component/CustomData"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNoPrev));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/CustomData", "copyTag", "()Lnet/minecraft/nbt/CompoundTag;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("charged"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getBooleanOr", "(Ljava/lang/String;Z)Z", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHavePrev));
            il.add(lNoPrev);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, "net/minecraft/world/item/component/CustomData"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(lHavePrev);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, "net/minecraft/world/item/component/CustomData", "net/minecraft/nbt/CompoundTag"}, 1, new Object[]{Opcodes.INTEGER}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("charged"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "putBoolean", "(Ljava/lang/String;Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "CUSTOM_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/component/CustomData", "of", "(Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/item/component/CustomData;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, "net/minecraft/world/item/component/CustomData"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);

            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables.clear();
            LabelNode lEnd = new LabelNode();
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
            mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$updateCharged",
                    "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)V", false));
            mn.instructions.add(lEnd);
            mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                    cn.name,
                    "net/minecraft/world/item/ItemStack",
                    "net/minecraft/server/level/ServerLevel",
                    "net/minecraft/world/entity/Entity",
                    "net/minecraft/world/entity/EquipmentSlot"
            }, 0, new Object[]{}));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            changed[0] = true;
            hits++;
        }
        return hits;
    }

    static int patchWardenHeart(ClassNode cn, boolean[] changed) {
        int hits = 0;
        MethodNode mn = findMethod(cn, "inventoryTick", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (mn != null) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                        && "net/minecraft/util/RandomSource".equals(m.owner)
                        && "create".equals(m.name) && "()Lnet/minecraft/util/RandomSource;".equals(m.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
                    mn.instructions.insert(m, rep);
                    mn.instructions.remove(m);
                    changed[0] = true;
                    hits++;
                    break;
                }
            }
        }
        return hits;
    }

    static int patchSoulElytraClientPacket(ClassNode cn, boolean[] changed) {
        int hits = 0;
        MethodNode mn = findMethod(cn, "lambda$handle$0", "()V");
        if (mn != null) {
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IFNONNULL) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD
                            && "net/minecraft/client/Minecraft".equals(f.owner) && "player".equals(f.name)) {
                        LabelNode lOk = new LabelNode();
                        InsnList guard = new InsnList();
                        guard.add(new InsnNode(Opcodes.DUP));
                        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                        guard.add(new InsnNode(Opcodes.POP));
                        guard.add(new InsnNode(Opcodes.RETURN));
                        guard.add(lOk);
                        guard.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{"net/minecraft/client/player/LocalPlayer"}));
                        mn.instructions.insert(f, guard);
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
        }
        return hits;
    }

    static int patchShriekWorm(ClassNode cn, boolean[] changed) {
        int hits = 0;
        if (!hasMethod(cn, "oalgo$placeInfestedSculk", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z")) {
            MethodNode mn = findMethod(cn, "tick", "()V");
            if (mn != null) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "net/minecraft/world/level/Level".equals(m.owner) && "setBlock".equals(m.name)
                            && "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z".equals(m.desc)) {
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                                "oalgo$placeInfestedSculk",
                                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z",
                                null, null);
                        LabelNode lSkip = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "setBlock",
                                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        h.instructions.add(lSkip);
                        h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                                "net/minecraft/world/level/Level",
                                "net/minecraft/core/BlockPos",
                                "net/minecraft/world/level/block/state/BlockState",
                                Opcodes.INTEGER
                        }, 0, new Object[]{}));
                        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        cn.methods.add(h);
                        mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$placeInfestedSculk",
                                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false));
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
        }
        return hits;
    }

    static int patchDisturbanceGoal(ClassNode cn, boolean[] changed) {
        int hits = 0;
        MethodNode mn = findMethod(cn, "canContinueToUse", "()Z");
        if (mn != null) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IF_ACMPNE) {
                    AbstractInsnNode prev = n.getPrevious();
                    while (prev != null && prev.getOpcode() == -1) prev = prev.getPrevious();
                    if (prev instanceof MethodInsnNode m && "getDisturbanceLocation".equals(m.name)) {
                        InsnList eq = new InsnList();
                        eq.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        mn.instructions.insertBefore(n, eq);
                        mn.instructions.set(n, new JumpInsnNode(Opcodes.IFEQ, ((JumpInsnNode) n).label));
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
        }
        return hits;
    }

    static int patchAnglerFish(ClassNode cn, boolean[] changed) {
        int hits = 0;
        MethodNode mn = findMethod(cn, "getBucketItemStack", "()Lnet/minecraft/world/item/ItemStack;");
        if (mn != null) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.ACONST_NULL) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == Opcodes.ARETURN) {
                        mn.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack",
                                "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                        changed[0] = true;
                        hits++;
                        break;
                    }
                }
            }
        }
        return hits;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String className = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        byte[] data = Files.readAllBytes(inPath);
        ClassNode cn = readNode(data);
        boolean[] changed = new boolean[]{false};
        int hits = switch (className) {
            case "com/kyanite/deeperdarker/content/blocks/vegetation/IceLilyBlock.class" -> patchIceLily(cn, changed);
            case "com/kyanite/deeperdarker/content/items/SoulElytraItem.class" -> patchSoulElytraItem(cn, changed);
            case "com/kyanite/deeperdarker/DeeperDarkerClientEvents.class" -> patchClientEvents(cn, changed);
            case "com/kyanite/deeperdarker/content/blocks/entity/SculkJawBlockEntity.class" -> patchSculkJawBE(cn, changed);
            case "com/kyanite/deeperdarker/content/blocks/SculkJawBlock.class" -> patchSculkJawBlock(cn, changed);
            case "com/kyanite/deeperdarker/content/items/SculkTransmitterItem.class" -> patchSculkTransmitter(cn, changed);
            case "com/kyanite/deeperdarker/content/entities/SculkSnapper.class" -> patchSculkSnapper(cn, changed);
            case "com/kyanite/deeperdarker/content/items/SonorousStaffItem.class" -> patchSonorousStaff(cn, changed);
            case "com/kyanite/deeperdarker/content/items/WardenHeartItem.class" -> patchWardenHeart(cn, changed);
            case "com/kyanite/deeperdarker/network/SoulElytraClientPacket.class" -> patchSoulElytraClientPacket(cn, changed);
            case "com/kyanite/deeperdarker/content/entities/ShriekWorm.class" -> patchShriekWorm(cn, changed);
            case "com/kyanite/deeperdarker/content/entities/goals/DisturbanceGoal.class" -> patchDisturbanceGoal(cn, changed);
            case "com/kyanite/deeperdarker/content/entities/AnglerFish.class" -> patchAnglerFish(cn, changed);
            default -> throw new IllegalArgumentException("Unknown class: " + className);
        };
        if ("check".equals(mode)) {
            System.out.println("CHECK " + className + " changed=" + changed[0] + " hits=" + hits);
            System.exit(changed[0] ? 1 : 0);
        }
        if (changed[0]) {
            byte[] out = writeAndVerify(cn);
            Files.write(outPath, out);
        } else {
            Files.write(outPath, data);
        }
        System.out.println("PATCH " + className + " changed=" + changed[0] + " hits=" + hits);
    }
}
"""

TARGET_CLASSES = [
    "com/kyanite/deeperdarker/content/blocks/vegetation/IceLilyBlock.class",
    "com/kyanite/deeperdarker/content/items/SoulElytraItem.class",
    "com/kyanite/deeperdarker/DeeperDarkerClientEvents.class",
    "com/kyanite/deeperdarker/content/blocks/entity/SculkJawBlockEntity.class",
    "com/kyanite/deeperdarker/content/blocks/SculkJawBlock.class",
    "com/kyanite/deeperdarker/content/items/SculkTransmitterItem.class",
    "com/kyanite/deeperdarker/content/entities/SculkSnapper.class",
    "com/kyanite/deeperdarker/content/items/SonorousStaffItem.class",
    "com/kyanite/deeperdarker/content/items/WardenHeartItem.class",
    "com/kyanite/deeperdarker/network/SoulElytraClientPacket.class",
    "com/kyanite/deeperdarker/content/entities/ShriekWorm.class",
    "com/kyanite/deeperdarker/content/entities/goals/DisturbanceGoal.class",
    "com/kyanite/deeperdarker/content/entities/AnglerFish.class",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if len(jars) < 4:
        raise RuntimeError(f"Missing OW2 ASM jars in {asm_dir}: {jars}")
    return os.pathsep.join(jars)


def resolve_tool(jdk_bin: Path, name: str) -> str:
    exe = jdk_bin / (f"{name}.exe" if os.name == "nt" else name)
    return str(exe) if exe.exists() else name


def compile_helper(tmp: Path, jdk_bin: Path, cp: str) -> Path:
    src = tmp / "PatchDeeperDarkerV25.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = tmp / "classes"
    out.mkdir(exist_ok=True)
    res = subprocess.run(
        [resolve_tool(jdk_bin, "javac"), "-cp", cp, "-d", str(out), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return out


def validate_zip(path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                info = z.getinfo(n)
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
        return (tz is None, dups, bad_jij)


def process_jar(jar_path: Path, apply: bool, asm_dir: Path, jdk_bin: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        if "META-INF/neoforge.mods.toml" not in names or TARGET_CLASSES[0] not in names:
            print(f"SKIP: not deeperdarker jar: {jar_path}", file=sys.stderr)
            return 2
        cp_base = asm_classpath(asm_dir)
        with tempfile.TemporaryDirectory(prefix="dd_v25_") as td:
            tmp = Path(td)
            helper_dir = compile_helper(tmp, jdk_bin, cp_base)
            cp = f"{helper_dir}{os.pathsep}{cp_base}"
            java_exe = resolve_tool(jdk_bin, "java")

            pending_assets: dict[str, bytes] = {}
            if DST_EQUIP_JSON not in names or zin.read(DST_EQUIP_JSON) != SOUL_ELYTRA_ASSET_JSON:
                pending_assets[DST_EQUIP_JSON] = SOUL_ELYTRA_ASSET_JSON
            if SRC_WINGS_TEX in names:
                src_tex = zin.read(SRC_WINGS_TEX)
                if DST_WINGS_TEX not in names or zin.read(DST_WINGS_TEX) != src_tex:
                    pending_assets[DST_WINGS_TEX] = src_tex

            replacements: dict[str, bytes] = {}
            needs_patch = bool(pending_assets)
            for cls in TARGET_CLASSES:
                raw = zin.read(cls)
                in_f = tmp / "in.class"
                out_f = tmp / "out.class"
                in_f.write_bytes(raw)
                res = subprocess.run(
                    [java_exe, "-cp", cp, "PatchDeeperDarkerV25", "apply" if apply else "check", cls, str(in_f), str(out_f)],
                    capture_output=True,
                    text=True,
                )
                if not apply:
                    if res.returncode == 1:
                        needs_patch = True
                        print(res.stdout.strip())
                    elif res.returncode != 0:
                        raise RuntimeError(f"Check failed on {cls}:\n{res.stdout}\n{res.stderr}")
                    else:
                        print(res.stdout.strip())
                else:
                    if res.returncode != 0:
                        raise RuntimeError(f"Patch failed on {cls}:\n{res.stdout}\n{res.stderr}")
                    new_data = out_f.read_bytes()
                    if new_data != raw:
                        replacements[cls] = new_data
                        needs_patch = True
                    print(res.stdout.strip())

            if not apply:
                for k in sorted(pending_assets):
                    print(f"CHECK ASSET {k} needs_update=True")
                return 1 if needs_patch else 0

            replacements.update(pending_assets)
            if not replacements:
                print(f"ALREADY_PATCHED: {jar_path}")
                return 0

            out_jar = jar_path.with_suffix(".jar.v25.tmp")
            seen = set()
            with zipfile.ZipFile(out_jar, "w") as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in seen:
                        continue
                    seen.add(name)
                    new_info = zipfile.ZipInfo(filename=name, date_time=DETERMINISTIC_ZIP_DATE)
                    new_info.compress_type = (
                        zipfile.ZIP_STORED
                        if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                        else zipfile.ZIP_DEFLATED
                    )
                    new_info.external_attr = info.external_attr
                    data = replacements[name] if name in replacements else zin.read(name)
                    zout.writestr(new_info, data)
                for name in sorted(replacements):
                    if name not in seen:
                        new_info = zipfile.ZipInfo(filename=name, date_time=DETERMINISTIC_ZIP_DATE)
                        new_info.compress_type = zipfile.ZIP_DEFLATED
                        new_info.external_attr = 0o644 << 16
                        zout.writestr(new_info, replacements[name])

            ok, dups, bad_jij = validate_zip(out_jar)
            if not ok or dups != 0 or bad_jij:
                out_jar.unlink(missing_ok=True)
                raise RuntimeError(f"ZIP validation failed: ok={ok} dups={dups} bad_jij={bad_jij}")
    os.replace(out_jar, jar_path)
    print(f"APPLIED: {jar_path} updated={len(replacements)} sha256={sha256_file(jar_path)}")
    return 0


def self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="dd_v25_selftest_") as td:
        tmp = Path(td)
        copy1 = tmp / "dd1.jar"
        copy2 = tmp / "dd2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        rc1 = process_jar(copy1, True, asm_dir, jdk_bin)
        sha1 = sha256_file(copy1)
        rc_chk = process_jar(copy1, False, asm_dir, jdk_bin)
        rc_idem = process_jar(copy1, True, asm_dir, jdk_bin)
        sha1b = sha256_file(copy1)
        rc2 = process_jar(copy2, True, asm_dir, jdk_bin)
        sha2 = sha256_file(copy2)

        # Negative test: jar without deeperdarker classes
        neg = tmp / "neg.jar"
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = process_jar(neg, False, asm_dir, jdk_bin)

        ok, dups, bad_jij = validate_zip(copy1)
        idem = (rc1 == 0 and rc_chk == 0 and rc_idem == 0 and sha1 == sha1b)
        det = (rc2 == 0 and sha1 == sha2)
        neg_ok = (rc_neg == 2)
        print(f"SELFTEST IDEM={idem} DET={det} NEG={neg_ok} testzip={'None' if ok else 'BAD'} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg_ok and ok and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.jar, args.asm_dir, args.jdk_bin)
    return process_jar(args.jar, args.apply, args.asm_dir, args.jdk_bin)


if __name__ == "__main__":
    raise SystemExit(main())
