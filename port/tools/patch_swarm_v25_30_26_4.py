#!/usr/bin/env python3
"""Wave 3 Slice 30 ASM/ZIP patcher for all 5 canonical Slice 30 JARs (MC 26.4).

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES!).
Idempotent, deterministic, preserves ZIP_STORED on META-INF/jarjar/*.jar entries.

Targets & Fixes:
  IceAndFire-Suite-26.4.jar (15 classes + 2 JSON assets):
    1. TileEntityDragonforge#tick: pass iload 6 (new assembled state) instead of prevAssembled
       to BlockDragonforgeCore.setState.
    2. TileEntityDragonforge#getDefaultName: "container.dragonforge_fire\\u0001" ->
       "block.iceandfire.dragonforge_\\u0001_core".
    3. TileEntityDragonforge / TileEntityLectern / TileEntityPodium #clearContent:
       replace NonNullList.clear() with Collections.fill(list, ItemStack.EMPTY).
    4. TileEntityDragonforge / TileEntityPodium / TileEntityMyrmexCocoon / TileEntityJar /
       TileEntityPixieHouse / TileEntityEggInIce #saveAdditional: invoke super.saveAdditional.
    5. TileEntityMyrmexCocoon#setItems: assign this.chestContents = items.
    6. TileEntityJar#releasePixie: guard Level.addFreshEntity with server-side null check.
    7. TileEntityDragonforgeInput: ignore/clear removed TileEntityDragonforge core refs.
    8. NeoForgeTransfer: wrap ADAPTERS values in WeakReference to break value->key leak.
    9. BiomeConfig: volatile init flag + synchronized init().
   10. ContainerDragonForge#quickMoveStack: allow shift-click into slot 0 for all forge types.
   11. GuiLectern#mouseClicked: require isLeftMouse() before buying pages.
   12. GuiMyrmexStaff & GuiMyrmexAddRoom: addWidget -> addRenderableWidget; stop per-frame init().
   13. GuiBestiary: hide off-page indexButtons, drop duplicate renderables pass, close txt streams.
   14. assets/iceandfire/models/block/dread_stone_double_slab.json: block/upper_slab -> minecraft:block/slab_top.
   15. assets/iceandfire/post_effect/siren.json: minecraft:core/screenquad -> minecraft:core/screentriangle.

  mowziesmobs-26.4-1.8.2.jar (3 classes):
    1. InventoryUmvuthana#clearContent: replace List.clear() with Collections.fill(..., EMPTY).
    2. GeckoPlayerItemInHandLayer & SolarFlareLayer: null-guard ClientLevel before getEntity.

  friendsandfoes-neoforge-5.0.7+mc26.4.jar (11 classes):
    1. TemptGoalMixin: return false in canStartWithReturn when canScare() (prevents player==null
       distanceToSqr NPE for Cat/Ocelot) and clear stale closestTuffGolem when original canUse=true.
    2. PlayerIllusionUtil / TotemUtil / IllusionerEntity #tryToTeleport: use getMaxY() instead of
       getLogicalHeight() - 1 and clamp d0 <= d1 to prevent Math.clamp IllegalArgumentException.
    3. TotemUtil#createIllusion: return null instead of unspawned Mannequin if teleport fails.
    4. TotemEffectPacket#sendToClient: drop redundant sendToPlayer (already in sendToAllLoaded).
    5. TotemEffectPacket$Handler#lambda$handle$0: null-guard ClientLevel before getEntity.
    6. NetworkChannel#sendToAllLoaded: check ServerChunkCache && hasChunk before getChunkAt.
    7. TuffGolemEntity#tryToInteractMobWithAxe: invert IFEQ -> IFNE so Creative doesn't hurt axe.
    8. GlareEntity#tryToHealWithGlowBerries: read item before consume(1, player).
    9. CrabLayEggTask#stop & PenguinLayEggTask#stop: verify dimension, loaded chunk, accessibility,
       and proximity before playing effects / calling setBlock.

  naturalist-neoforge-26.4-2.0.7.jar (7 classes):
    1. Bear$BearHarvestFoodGoal#getMoveToTarget: stop downward air scan at level.getMinY().
    2. Elephant#getDismountLocationInDirection: flip inverted IFGE -> IFLT in Y loop.
    3. GlowGoopBlock#canBeReplaced: remove popResource + removeBlock side effect from pure query.
    4. Hippo#mobInteract: use itemstack.copyWithCount(1) instead of copy() (fixes stack dupe).
    5. Snake#canRattle: guard setTarget(...) with !isClientSide() && isRattlesnake().
    6. Snail#readAdditionalSaveData: clamp Color byte to [0, BY_ID.length - 1] before aaload.
    7. Vulture$VultureSearchForFoodGoal: add canContinueToUse() so v23 & 7 doesn't cancel after 1 tick.

  eternalstarlight-26.4.jar (17 classes):
    1. AlloyFurnaceBlockEntity: resolve DataComponents.COOKING_FUEL via BaseContainerBlockEntity
       getLootContext; copy coolant before shrink(1); guard % coolingEfficiency when <= 0; fix
       crackle sound Z coord; clear items before loadAllItems.
    2. AlloyFurnaceBlockEntity$1#set: add missing return statements on cases 3, 4, 5.
    3. CrystalbornCatalystBlockEntity: check !itemstack.isEmpty() in tick lambda (fixes 14x dupe);
       clear cursors and items before loadAdditional.
    4. FlareSpawner#getOrCreateDisplayEntity: EntityProcessor.NOP -> BaseSpawner.SET_DISPLAY_ENTITY_ID.
    5. StarfireBirdNestBlockEntity$Occupant#createEntity: use SET_DISPLAY_ENTITY_ID when !release.
    6. EclipseCoreRenderer#submit: setColor(1,1,1,1) -> setColor(255,255,255,255).
    7. TheGatekeeper: handleDialogueClose uses getOffers() instead of raw offers field; add
       oalgo$isConversationTarget(ServerPlayer) helper.
    8. CloseGatekeeperGuiPacket#handle: require oalgo$isConversationTarget(serverplayer).
    9. UpdateBookProgressionPacket#handle: strip eternal_starlight:permitted_by_gatekeeper.
   10. ProjectileWeaponItemMixin#useAmmo: map raw Inventory slot to InventoryMenu slot and break
       once i <= 0.
   11. UnrealiumArmorItem: give second MOVEMENT_SPEED modifier distinct suffix _mult.
   12. CrystallizedMoth#mobInteract: read DataComponents.FOOD before consume(1, player).
   13. CrystallizedMoth$MothMoveControl & ShimmerLacewing$LacewingMoveControl: guard d0 < 1e-7.
   14. StarlightGolemSmashPhase: break after first valid jump vector.
   15. SimpleActionPacket#handle: guard client handler with level().isClientSide().
   16. BookScreen: replace removeIf(arraylist::contains) with subList(idx+1, size).clear().
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tool as find_jdk_tool

JAVA_SRC = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class Slice30Patcher {
    private static final String MARKER_PREFIX = "oalgo$s30_";

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return false;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String marker) {
        if (!hasField(cn, marker)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                marker, "Z", null, 1));
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getNext();
        }
        return p;
    }

    private static int maxUsedLocal(MethodNode mn) {
        int max = (mn.access & Opcodes.ACC_STATIC) != 0 ? 0 : 1;
        for (Type t : Type.getArgumentTypes(mn.desc)) max += t.getSize();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v) {
                int sz = (v.getOpcode() == Opcodes.LLOAD || v.getOpcode() == Opcodes.LSTORE
                        || v.getOpcode() == Opcodes.DLOAD || v.getOpcode() == Opcodes.DSTORE) ? 2 : 1;
                if (v.var + sz > max) max = v.var + sz;
            } else if (n instanceof IincInsnNode ii) {
                if (ii.var + 1 > max) max = ii.var + 1;
            }
        }
        return max;
    }

    private static boolean replaceClearWithFill(ClassNode cn, String methodName, String desc) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null || mn.instructions == null) return false;
        boolean changed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "clear".equals(mi.name) && "()V".equals(mi.desc)
                    && (mi.getOpcode() == Opcodes.INVOKEVIRTUAL || mi.getOpcode() == Opcodes.INVOKEINTERFACE)) {
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "fill", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                mn.instructions.insertBefore(in, rep);
                mn.instructions.remove(in);
                changed = true;
                break;
            }
        }
        return changed;
    }

    private static boolean prependSuperSave(ClassNode cn, String superOwner) {
        MethodNode mn = findMethod(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
        if (mn == null || mn.instructions == null) return false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "saveAdditional".equals(mi.name)
                    && "(Lnet/minecraft/world/level/storage/ValueOutput;)V".equals(mi.desc)) {
                return false;
            }
        }
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superOwner, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V", false));
        mn.instructions.insert(pre);
        return true;
    }

    private static void addClientLevelGetEntitySafeHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$getEntitySafe", "(Lnet/minecraft/client/multiplayer/ClientLevel;I)Lnet/minecraft/world/entity/Entity;")) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getEntitySafe", "(Lnet/minecraft/client/multiplayer/ClientLevel;I)Lnet/minecraft/world/entity/Entity;", null, null);
        LabelNode isNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, isNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(isNull);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    private static byte[] patchClientLevelGetEntitySafe(byte[] bytes, String marker) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + marker)) return null;
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "net/minecraft/client/multiplayer/ClientLevel".equals(mi.owner)
                        && "getEntity".equals(mi.name)
                        && "(I)Lnet/minecraft/world/entity/Entity;".equals(mi.desc)) {
                    mn.instructions.set(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$getEntitySafe",
                        "(Lnet/minecraft/client/multiplayer/ClientLevel;I)Lnet/minecraft/world/entity/Entity;", false));
                    changed = true;
                }
            }
        }
        if (!changed) throw new IllegalStateException(cn.name + " ClientLevel.getEntity call not found");
        addClientLevelGetEntitySafeHelper(cn);
        addMarker(cn, MARKER_PREFIX + marker);
        return writeClass(cn);
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // =========================================================================
    // IceAndFire-Suite-26.4.jar
    // =========================================================================
    private static byte[] patchDragonforge(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "df")) return null;
        boolean changed = false;

        MethodNode tick = findMethod(cn, "tick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcom/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge;)V");
        if (tick != null) {
            for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "com/github/alexthe666/iceandfire/block/BlockDragonforgeCore".equals(mi.owner)
                        && "setState".equals(mi.name)
                        && "(IZLnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V".equals(mi.desc)) {
                    AbstractInsnNode a1 = prevReal(mi);
                    AbstractInsnNode a0 = a1 != null ? prevReal(a1) : null;
                    AbstractInsnNode gf = a0 != null ? prevReal(a0) : null;
                    AbstractInsnNode a3 = gf != null ? prevReal(gf) : null;
                    if (gf instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                            && "prevAssembled".equals(fi.name)
                            && a3 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                        tick.instructions.insertBefore(a3, new VarInsnNode(Opcodes.ILOAD, 6));
                        tick.instructions.remove(a3);
                        tick.instructions.remove(gf);
                        changed = true;
                    }
                    break;
                }
            }
        }

        MethodNode gdn = findMethod(cn, "getDefaultName", "()Lnet/minecraft/network/chat/Component;");
        if (gdn != null) {
            for (AbstractInsnNode in = gdn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof InvokeDynamicInsnNode indy && "makeConcatWithConstants".equals(indy.name)
                        && indy.bsmArgs != null && indy.bsmArgs.length >= 1
                        && "container.dragonforge_fire\u0001".equals(indy.bsmArgs[0])) {
                    indy.bsmArgs[0] = "block.iceandfire.dragonforge_\u0001_core";
                    changed = true;
                }
            }
        }

        if (replaceClearWithFill(cn, "clearContent", "()V")) changed = true;
        if (prependSuperSave(cn, "net/minecraft/world/level/block/entity/BaseContainerBlockEntity")) changed = true;
        if (!changed) throw new IllegalStateException("TileEntityDragonforge expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + "df");
        return writeClass(cn);
    }

    private static byte[] patchClearAndSave(byte[] bytes, String marker, boolean doClear, boolean doSave, String superSaveOwner) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + marker)) return null;
        boolean changed = false;
        if (doClear && replaceClearWithFill(cn, "clearContent", "()V")) changed = true;
        if (doSave && prependSuperSave(cn, superSaveOwner)) changed = true;
        if (!changed) throw new IllegalStateException(cn.name + " expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + marker);
        return writeClass(cn);
    }

    private static byte[] patchMyrmexCocoon(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "cocoon")) return null;
        boolean changed = false;
        if (prependSuperSave(cn, "net/minecraft/world/level/block/entity/BaseContainerBlockEntity")) changed = true;
        MethodNode setItems = findMethod(cn, "setItems", "(Lnet/minecraft/core/NonNullList;)V");
        if (setItems != null) {
            setItems.instructions.clear();
            setItems.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            setItems.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            setItems.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "chestContents", "Lnet/minecraft/core/NonNullList;"));
            setItems.instructions.add(new InsnNode(Opcodes.RETURN));
            setItems.tryCatchBlocks.clear();
            setItems.localVariables = null;
            changed = true;
        }
        if (!changed) throw new IllegalStateException("TileEntityMyrmexCocoon expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + "cocoon");
        return writeClass(cn);
    }

    private static byte[] patchTileEntityJar(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "jar")) return null;
        boolean changed = false;
        if (prependSuperSave(cn, "net/minecraft/world/level/block/entity/BlockEntity")) changed = true;
        MethodNode rel = findMethod(cn, "releasePixie", "()V");
        if (rel != null) {
            for (AbstractInsnNode in = rel.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "net/minecraft/world/level/Level".equals(mi.owner)
                        && "addFreshEntity".equals(mi.name)
                        && "(Lnet/minecraft/world/entity/Entity;)Z".equals(mi.desc)) {
                    rel.instructions.set(in, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$addFreshEntityIfServer",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;)Z", false));
                    changed = true;
                }
            }
        }
        if (!hasMethod(cn, "oalgo$addFreshEntityIfServer", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$addFreshEntityIfServer", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;)Z", null, null);
            LabelNode ok = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ok));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, ok));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "addFreshEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(ok);
            h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        if (!changed) throw new IllegalStateException("TileEntityJar expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + "jar");
        return writeClass(cn);
    }

    private static byte[] patchDragonforgeInput(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "dfin")) return null;
        boolean changed = false;
        String dfDesc = "Lcom/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge;";
        String selfDesc = "L" + cn.name + ";";
        Set<String> targets = Set.of("onHitWithFlame", "isAssembled", "getItemHandler", "getCore", "tick");
        for (MethodNode mn : cn.methods) {
            if (!targets.contains(mn.name) || mn.instructions == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "core".equals(fi.name) && dfDesc.equals(fi.desc)) {
                    mn.instructions.set(in, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$liveCore",
                        "(" + selfDesc + ")" + dfDesc, false));
                    changed = true;
                }
            }
        }
        if (!hasMethod(cn, "oalgo$liveCore", "(" + selfDesc + ")" + dfDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$liveCore", "(" + selfDesc + ")" + dfDesc, null, null);
            LabelNode retNull = new LabelNode();
            LabelNode retVal = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "core", dfDesc));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge", "isRemoved", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retVal));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "core", dfDesc));
            h.instructions.add(retNull);
            h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge"}, 0, null));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(retVal);
            h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        if (!changed) throw new IllegalStateException("TileEntityDragonforgeInput expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + "dfin");
        return writeClass(cn);
    }

    private static byte[] patchNeoForgeTransfer(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "nft")) return null;
        boolean changed = false;
        MethodNode toNeo = findMethod(cn, "toNeo",
            "(Ldev/vladeezyy/iceandfire/platform/transfer/ItemHandler;)Lnet/neoforged/neoforge/transfer/ResourceHandler;");
        if (toNeo == null) throw new IllegalStateException("NeoForgeTransfer.toNeo not found");
        for (AbstractInsnNode in = toNeo.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE && "java/util/Map".equals(mi.owner)) {
                if ("get".equals(mi.name) && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    toNeo.instructions.set(in, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$getAdapter",
                        "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;", false));
                    changed = true;
                } else if ("put".equals(mi.name) && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    toNeo.instructions.set(in, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$putAdapter",
                        "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                    changed = true;
                }
            }
        }
        if (!hasMethod(cn, "oalgo$getAdapter", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;")) {
            MethodNode g = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getAdapter", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
            LabelNode isNull = new LabelNode();
            g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            g.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
            g.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.instructions.add(new JumpInsnNode(Opcodes.IFNULL, isNull));
            g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
            g.instructions.add(new InsnNode(Opcodes.ARETURN));
            g.instructions.add(isNull);
            g.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/ref/WeakReference"}, 0, null));
            g.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            g.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(g);
        }
        if (!hasMethod(cn, "oalgo$putAdapter", "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
            MethodNode p = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$putAdapter", "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
            p.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            p.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
            p.instructions.add(new InsnNode(Opcodes.DUP));
            p.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            p.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
            p.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            p.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(p);
        }
        if (!changed) throw new IllegalStateException("NeoForgeTransfer expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + "nft");
        return writeClass(cn);
    }

    private static byte[] patchBiomeConfig(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "bc")) return null;
        boolean changed = false;
        for (FieldNode fn : cn.fields) {
            if ("init".equals(fn.name) && "Z".equals(fn.desc)) {
                fn.access |= Opcodes.ACC_VOLATILE;
                changed = true;
            }
        }
        MethodNode initM = findMethod(cn, "init", "()V");
        if (initM != null) {
            initM.access |= Opcodes.ACC_SYNCHRONIZED;
            changed = true;
        }
        if (!changed) throw new IllegalStateException("BiomeConfig expected patch sites not found");
        addMarker(cn, MARKER_PREFIX + "bc");
        return writeClass(cn);
    }

    private static byte[] patchContainerDragonForge(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "cdf")) return null;
        boolean changed = false;
        MethodNode qms = findMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;");
        if (qms != null) {
            for (AbstractInsnNode in = qms.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "fireType".equals(fi.name) && "I".equals(fi.desc)) {
                    AbstractInsnNode prev = prevReal(fi);
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        qms.instructions.insertBefore(prev, new InsnNode(Opcodes.ICONST_0));
                        qms.instructions.remove(prev);
                        qms.instructions.remove(fi);
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (!changed) throw new IllegalStateException("ContainerDragonForge expected patch site not found");
        addMarker(cn, MARKER_PREFIX + "cdf");
        return writeClass(cn);
    }

    private static byte[] patchGuiLectern(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "gl")) return null;
        MethodNode mc = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        if (mc == null) throw new IllegalStateException("GuiLectern.mouseClicked not found");
        InsnList guard = new InsnList();
        LabelNode cont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "isLeftMouse", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen", "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", false));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mc.instructions.insert(guard);
        addMarker(cn, MARKER_PREFIX + "gl");
        return writeClass(cn);
    }

    private static int switchAddWidgetToRenderable(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "addWidget".equals(mi.name)
                    && "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)Lnet/minecraft/client/gui/components/events/GuiEventListener;".equals(mi.desc)) {
                mi.name = "addRenderableWidget";
                count++;
            }
        }
        return count;
    }

    private static byte[] patchGuiMyrmexAddRoom(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "mar")) return null;
        MethodNode initM = findMethod(cn, "init", "()V");
        if (initM == null || switchAddWidgetToRenderable(initM) == 0) {
            throw new IllegalStateException("GuiMyrmexAddRoom addWidget calls not found");
        }
        MethodNode ext = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (ext == null) throw new IllegalStateException("GuiMyrmexAddRoom.extractRenderState not found");
        boolean removed = false;
        for (AbstractInsnNode in = ext.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && cn.name.equals(mi.owner) && "init".equals(mi.name) && "()V".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    ext.instructions.remove(prev);
                    ext.instructions.remove(mi);
                    removed = true;
                    break;
                }
            }
        }
        if (!removed) throw new IllegalStateException("GuiMyrmexAddRoom extractRenderState init() call not found");
        addMarker(cn, MARKER_PREFIX + "mar");
        return writeClass(cn);
    }

    private static byte[] patchGuiMyrmexStaff(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "ms")) return null;
        MethodNode initM = findMethod(cn, "init", "()V");
        if (initM == null || switchAddWidgetToRenderable(initM) == 0) {
            throw new IllegalStateException("GuiMyrmexStaff addWidget calls not found");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastHive", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastState", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$initialized", "Z", null, null));
        MethodNode ext = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (ext == null) throw new IllegalStateException("GuiMyrmexStaff.extractRenderState not found");
        boolean replaced = false;
        for (AbstractInsnNode in = ext.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && cn.name.equals(mi.owner) && "init".equals(mi.name) && "()V".equals(mi.desc)) {
                ext.instructions.set(in, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$initIfChanged", "()V", false));
                replaced = true;
                break;
            }
        }
        if (!replaced) throw new IllegalStateException("GuiMyrmexStaff extractRenderState init() call not found");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$initIfChanged", "()V", null, null);
        String hiveCls = "com/github/alexthe666/iceandfire/entity/util/MyrmexHive";
        LabelNode nullHive = new LabelNode();
        LabelNode doInit = new LabelNode();
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/github/alexthe666/iceandfire/client/ClientProxy", "getReferedClientHive", "()L" + hiveCls + ";", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentPage", "I"));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, nullHive));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        h.instructions.add(new InsnNode(Opcodes.IMUL));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, hiveCls, "reproduces", "Z"));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        h.instructions.add(new InsnNode(Opcodes.IMUL));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hiveCls, "getAllRooms", "()Ljava/util/List;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        h.instructions.add(new InsnNode(Opcodes.IMUL));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hiveCls, "getEntrances", "()Ljava/util/Map;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        h.instructions.add(new InsnNode(Opcodes.IMUL));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, hiveCls, "getEntranceBottoms", "()Ljava/util/Map;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(nullHive);
        h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{hiveCls, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$initialized", "Z"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, doInit));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastHive", "Ljava/lang/Object;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, doInit));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastState", "I"));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, doInit));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.instructions.add(doInit);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$initialized", "Z"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastHive", "Ljava/lang/Object;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastState", "I"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "init", "()V", false));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        addMarker(cn, MARKER_PREFIX + "ms");
        return writeClass(cn);
    }

    private static byte[] patchGuiBestiary(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "gb")) return null;
        boolean visFixed = false, dupFixed = false, streamFixed = false;

        MethodNode ext = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (ext != null) {
            for (AbstractInsnNode in = ext.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && "com/github/alexthe666/iceandfire/client/gui/bestiary/IndexPageButton".equals(fi.owner)
                        && "active".equals(fi.name) && "Z".equals(fi.desc)) {
                    AbstractInsnNode nx = nextReal(fi);
                    if (nx instanceof IincInsnNode) {
                        InsnList ins = new InsnList();
                        ins.add(new InsnNode(Opcodes.DUP2));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "com/github/alexthe666/iceandfire/client/gui/bestiary/IndexPageButton",
                            "setVisible", "(Z)V", false));
                        ext.instructions.insertBefore(in, ins);
                        visFixed = true;
                        break;
                    }
                }
            }
            for (AbstractInsnNode in = ext.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "java/util/List".equals(mi.owner) && "forEach".equals(mi.name)) {
                    AbstractInsnNode indy = prevReal(mi);
                    AbstractInsnNode al1 = indy != null ? prevReal(indy) : null;
                    AbstractInsnNode gf = al1 != null ? prevReal(al1) : null;
                    AbstractInsnNode al0 = gf != null ? prevReal(gf) : null;
                    if (indy instanceof InvokeDynamicInsnNode && al1 instanceof VarInsnNode v1 && v1.var == 1
                            && gf instanceof FieldInsnNode f && "renderables".equals(f.name)
                            && al0 instanceof VarInsnNode v0 && v0.var == 0) {
                        ext.instructions.remove(al0);
                        ext.instructions.remove(gf);
                        ext.instructions.remove(al1);
                        ext.instructions.remove(indy);
                        ext.instructions.remove(mi);
                        dupFixed = true;
                        break;
                    }
                }
            }
        }

        for (String mname : new String[]{"imageFromTxt", "writeFromTxt"}) {
            MethodNode mn = findMethod(cn, mname, "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
            if (mn == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "org/apache/commons/io/IOUtils".equals(mi.owner) && "readLines".equals(mi.name)) {
                    if ("(Ljava/io/InputStream;Ljava/nio/charset/Charset;)Ljava/util/List;".equals(mi.desc)) {
                        mn.instructions.set(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$readLinesCharset", mi.desc, false));
                        streamFixed = true;
                    } else if ("(Ljava/io/InputStream;Ljava/lang/String;)Ljava/util/List;".equals(mi.desc)) {
                        mn.instructions.set(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$readLinesEncoding", mi.desc, false));
                        streamFixed = true;
                    }
                }
            }
        }
        addReadLinesHelper(cn, "oalgo$readLinesCharset", "(Ljava/io/InputStream;Ljava/nio/charset/Charset;)Ljava/util/List;", false);
        addReadLinesHelper(cn, "oalgo$readLinesEncoding", "(Ljava/io/InputStream;Ljava/lang/String;)Ljava/util/List;", true);

        if (!visFixed || !dupFixed || !streamFixed) {
            throw new IllegalStateException("GuiBestiary patch sites missing: vis=" + visFixed + " dup=" + dupFixed + " stream=" + streamFixed);
        }
        addMarker(cn, MARKER_PREFIX + "gb");
        return writeClass(cn);
    }

    private static void addReadLinesHelper(ClassNode cn, String name, String desc, boolean isString) {
        if (hasMethod(cn, name, desc)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, desc, null, new String[]{"java/io/IOException"});
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchStart = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, null));
        h.instructions.add(tryStart);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/io/IOUtils", "readLines", desc, false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(tryEnd);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        LabelNode retOk = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retOk));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        h.instructions.add(retOk);
        h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(catchStart);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/io/InputStream", isString ? "java/lang/String" : "java/nio/charset/Charset"}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        LabelNode rethrow = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, rethrow));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        h.instructions.add(rethrow);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/io/InputStream", isString ? "java/lang/String" : "java/nio/charset/Charset", Opcodes.TOP, "java/lang/Throwable"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(h);
    }

    private static byte[] patchJsonReplace(byte[] bytes, String oldStr, String newStr, String label) {
        String s = new String(bytes, StandardCharsets.UTF_8);
        if (!s.contains(oldStr)) {
            if (s.contains(newStr)) return null;
            throw new IllegalStateException(label + ": expected pattern not found: " + oldStr);
        }
        return s.replace(oldStr, newStr).getBytes(StandardCharsets.UTF_8);
    }

    // =========================================================================
    // mowziesmobs-26.4-1.8.2.jar
    // =========================================================================
    private static byte[] patchInventoryUmvuthana(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "iu")) return null;
        if (!replaceClearWithFill(cn, "clearContent", "()V")) {
            throw new IllegalStateException("InventoryUmvuthana.clearContent not found");
        }
        addMarker(cn, MARKER_PREFIX + "iu");
        return writeClass(cn);
    }

    // =========================================================================
    // friendsandfoes-neoforge-5.0.7+mc26.4.jar
    // =========================================================================
    private static byte[] patchTemptGoalMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "tgm")) return null;
        MethodNode canRet = findMethod(cn, "friendsandfoes$canStartWithReturn", "()Z");
        MethodNode canStart = findMethod(cn, "friendsandfoes$canStart", "(Z)Z");
        if (canRet == null || canStart == null) throw new IllegalStateException("TemptGoalMixin methods missing");

        // 1. In canStartWithReturn(): if (this.canScare()) return false; (avoids player==null NPE in TemptGoal.canContinueToUse)
        LabelNode lNotScare = new LabelNode();
        InsnList sc = new InsnList();
        sc.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "canScare", "()Z", false));
        sc.add(new JumpInsnNode(Opcodes.IFEQ, lNotScare));
        sc.add(new InsnNode(Opcodes.ICONST_0));
        sc.add(new InsnNode(Opcodes.IRETURN));
        sc.add(lNotScare);
        sc.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        canRet.instructions.insert(sc);

        // 2. In canStart(boolean): if original==true, clear stale closestTuffGolem before returning true
        boolean cleared = false;
        for (AbstractInsnNode in = canStart.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode nx = nextReal(in);
                if (nx != null && nx.getOpcode() == Opcodes.IRETURN) {
                    InsnList clr = new InsnList();
                    clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    clr.add(new InsnNode(Opcodes.ACONST_NULL));
                    clr.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name,
                        "friendsandfoes$closestTuffGolem",
                        "Lcom/faboslav/friendsandfoes/common/entity/TuffGolemEntity;"));
                    canStart.instructions.insertBefore(in, clr);
                    cleared = true;
                    break;
                }
            }
        }
        if (!cleared) throw new IllegalStateException("TemptGoalMixin.friendsandfoes$canStart return true not found");
        addMarker(cn, MARKER_PREFIX + "tgm");
        return writeClass(cn);
    }

    private static byte[] patchTryToTeleport(byte[] bytes, String marker, String desc) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + marker)) return null;
        MethodNode mn = findMethod(cn, "tryToTeleport", desc);
        if (mn == null) throw new IllegalStateException(cn.name + ".tryToTeleport not found");
        boolean replacedMax = false;
        int d0Slot = -1, d1Slot = -1;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/server/level/ServerLevel".equals(mi.owner)
                    && "getLogicalHeight".equals(mi.name) && "()I".equals(mi.desc)) {
                mi.name = "getMaxY";
                // Look for optional ICONST_1; ISUB right after getLogicalHeight() or stored var
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 != null && n2.getOpcode() == Opcodes.ISUB) {
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                } else if (n1 instanceof VarInsnNode st && st.getOpcode() == Opcodes.ISTORE) {
                    // PlayerIllusionUtil stores getLogicalHeight() in local 6 then later loads 6; iconst_1; isub
                    for (AbstractInsnNode k = n1.getNext(); k != null; k = k.getNext()) {
                        if (k instanceof VarInsnNode ld && ld.getOpcode() == Opcodes.ILOAD && ld.var == st.var) {
                            AbstractInsnNode c1 = nextReal(ld);
                            AbstractInsnNode sb = c1 != null ? nextReal(c1) : null;
                            if (c1 != null && c1.getOpcode() == Opcodes.ICONST_1 && sb != null && sb.getOpcode() == Opcodes.ISUB) {
                                mn.instructions.remove(c1);
                                mn.instructions.remove(sb);
                                break;
                            }
                        }
                    }
                }
                replacedMax = true;
            }
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/lang/Math".equals(mi.owner) && "min".equals(mi.name) && "(DD)D".equals(mi.desc)) {
                AbstractInsnNode st = nextReal(mi);
                if (st instanceof VarInsnNode dv && dv.getOpcode() == Opcodes.DSTORE) {
                    d1Slot = dv.var;
                    d0Slot = d1Slot - 2;
                    InsnList clamp = new InsnList();
                    clamp.add(new VarInsnNode(Opcodes.DLOAD, d0Slot));
                    clamp.add(new VarInsnNode(Opcodes.DLOAD, d1Slot));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
                    clamp.add(new VarInsnNode(Opcodes.DSTORE, d0Slot));
                    mn.instructions.insert(st, clamp);
                    break;
                }
            }
        }
        if (!replacedMax || d1Slot < 0) {
            throw new IllegalStateException(cn.name + ".tryToTeleport sites missing: max=" + replacedMax + " d1=" + d1Slot);
        }
        addMarker(cn, MARKER_PREFIX + marker);
        return writeClass(cn);
    }

    private static byte[] patchTotemUtil(byte[] bytes) {
        byte[] step1 = patchTryToTeleport(bytes, "tu_tp",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/server/level/ServerLevel;III)Z");
        ClassNode cn = new ClassNode();
        new ClassReader(step1 != null ? step1 : bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "tu")) return step1;
        MethodNode ci = findMethod(cn, "createIllusion",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/server/level/ServerLevel;III)Lnet/minecraft/world/entity/LivingEntity;");
        if (ci == null) throw new IllegalStateException("TotemUtil.createIllusion not found");
        boolean fixed = false;
        for (AbstractInsnNode in = ci.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/faboslav/friendsandfoes/common/util/PlayerIllusionUtil".equals(mi.owner)
                    && "tryToTeleport".equals(mi.name)) {
                AbstractInsnNode st = nextReal(mi);
                AbstractInsnNode ld = st != null ? nextReal(st) : null;
                AbstractInsnNode jp = ld != null ? nextReal(ld) : null;
                if (jp instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    // Right before j.label (the return mannequin instruction), replace ALOAD 5; ARETURN with ACONST_NULL; ARETURN
                    AbstractInsnNode retVal = j.label;
                    while (retVal != null && (retVal instanceof LabelNode || retVal instanceof LineNumberNode || retVal instanceof FrameNode)) {
                        retVal = retVal.getNext();
                    }
                    if (retVal instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 5) {
                        AbstractInsnNode ret = nextReal(v);
                        if (ret != null && ret.getOpcode() == Opcodes.ARETURN) {
                            ci.instructions.set(v, new InsnNode(Opcodes.ACONST_NULL));
                            fixed = true;
                            break;
                        }
                    }
                }
            }
        }
        if (!fixed) throw new IllegalStateException("TotemUtil.createIllusion return site not found");
        addMarker(cn, MARKER_PREFIX + "tu");
        return writeClass(cn);
    }

    private static byte[] patchTotemEffectPacket(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "tep")) return null;
        MethodNode mn = findMethod(cn, "sendToClient",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/Item;)V");
        if (mn == null) throw new IllegalStateException("TotemEffectPacket.sendToClient not found");
        boolean removed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "com/faboslav/friendsandfoes/common/network/NetworkChannel".equals(mi.owner)
                    && "sendToPlayer".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(mi); // aload 0 (player)
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload 2 (packet)
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // getstatic DEFAULT_CHANNEL
                if (p3 instanceof FieldInsnNode && p2 instanceof VarInsnNode && p1 instanceof VarInsnNode) {
                    mn.instructions.remove(p3);
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(mi);
                    removed = true;
                    break;
                }
            }
        }
        if (!removed) throw new IllegalStateException("TotemEffectPacket.sendToClient redundant sendToPlayer not found");
        addMarker(cn, MARKER_PREFIX + "tep");
        return writeClass(cn);
    }

    private static byte[] patchNetworkChannel(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "nc")) return null;
        MethodNode mn = findMethod(cn, "sendToAllLoaded",
            "(Lcom/faboslav/friendsandfoes/common/network/Packet;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
        if (mn == null) throw new IllegalStateException("NetworkChannel.sendToAllLoaded not found");
        // Rewrite cleanly: if (level.getChunkSource() instanceof ServerChunkCache scc && scc.hasChunk(pos.getX()>>4, pos.getZ()>>4)) { ... }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lEnd = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getChunkSource", "()Lnet/minecraft/world/level/chunk/ChunkSource;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerChunkCache"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerChunkCache"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_4));
        mn.instructions.add(new InsnNode(Opcodes.ISHR));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_4));
        mn.instructions.add(new InsnNode(Opcodes.ISHR));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerChunkCache", "hasChunk", "(II)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerChunkCache", "chunkMap", "Lnet/minecraft/server/level/ChunkMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getChunkAt", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getPos", "()Lnet/minecraft/world/level/ChunkPos;", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ChunkMap", "getPlayers", "(Lnet/minecraft/world/level/ChunkPos;Z)Ljava/util/List;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        LabelNode lLoop = new LabelNode();
        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            cn.name, "com/faboslav/friendsandfoes/common/network/Packet", "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos", "net/minecraft/world/level/chunk/ChunkSource",
            "net/minecraft/server/level/ServerChunkCache", "java/util/Iterator"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "sendToPlayer",
            "(Lcom/faboslav/friendsandfoes/common/network/Packet;Lnet/minecraft/server/level/ServerPlayer;)V", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            cn.name, "com/faboslav/friendsandfoes/common/network/Packet", "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn, MARKER_PREFIX + "nc");
        return writeClass(cn);
    }

    private static byte[] patchTuffGolemAxe(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "tga")) return null;
        MethodNode mn = findMethod(cn, "tryToInteractMobWithAxe",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null) throw new IllegalStateException("TuffGolemEntity.tryToInteractMobWithAxe not found");
        boolean flipped = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && "net/minecraft/world/entity/player/Abilities".equals(fi.owner)
                    && "instabuild".equals(fi.name)) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    j.setOpcode(Opcodes.IFNE);
                    flipped = true;
                    break;
                }
            }
        }
        if (!flipped) throw new IllegalStateException("TuffGolemEntity instabuild IFEQ not found");
        addMarker(cn, MARKER_PREFIX + "tga");
        return writeClass(cn);
    }

    private static byte[] patchGlareEntity(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "glare")) return null;
        MethodNode mn = findMethod(cn, "tryToHealWithGlowBerries",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null) throw new IllegalStateException("GlareEntity.tryToHealWithGlowBerries not found");
        int savedSlot = maxUsedLocal(mn);
        boolean saved = false, replaced = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "consume".equals(mi.name)
                    && "(ILnet/minecraft/world/entity/LivingEntity;)V".equals(mi.desc)) {
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
                pre.add(new VarInsnNode(Opcodes.ASTORE, savedSlot));
                // Insert before aload 2; iconst_1; aload 1; invokevirtual consume
                AbstractInsnNode a1 = prevReal(mi);
                AbstractInsnNode c1 = a1 != null ? prevReal(a1) : null;
                AbstractInsnNode a2 = c1 != null ? prevReal(c1) : null;
                if (a2 != null) {
                    mn.instructions.insertBefore(a2, pre);
                    saved = true;
                }
            } else if (saved && in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "getItem".equals(mi.name)
                    && "()Lnet/minecraft/world/item/Item;".equals(mi.desc)) {
                AbstractInsnNode a2 = prevReal(mi);
                if (a2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2) {
                    mn.instructions.insertBefore(a2, new VarInsnNode(Opcodes.ALOAD, savedSlot));
                    mn.instructions.remove(a2);
                    mn.instructions.remove(mi);
                    replaced = true;
                    break;
                }
            }
        }
        if (!saved || !replaced) throw new IllegalStateException("GlareEntity patch sites missing: saved=" + saved + " replaced=" + replaced);
        addMarker(cn, MARKER_PREFIX + "glare");
        return writeClass(cn);
    }

    private static byte[] patchLayEggTask(byte[] bytes, String marker, String entityInternal, String accessibleMethod) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + marker)) return null;
        String desc = "(Lnet/minecraft/server/level/ServerLevel;L" + entityInternal + ";J)V";
        MethodNode mn = findMethod(cn, "stop", desc);
        if (mn == null) throw new IllegalStateException(cn.name + ".stop not found");
        boolean guarded = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                LabelNode skip = j.label;
                // Add: && gp.dimension() == world.dimension() && world.hasChunkAt(gp.pos()) && entity.isAccessible(gp.pos()) && gp.pos().closerToCenterThan(entity.position(), 3.0)
                InsnList chk = new InsnList();
                chk.add(new VarInsnNode(Opcodes.ALOAD, 5));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/GlobalPos", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                chk.add(new JumpInsnNode(Opcodes.IF_ACMPNE, skip));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 5));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/GlobalPos", "pos", "()Lnet/minecraft/core/BlockPos;", false));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "hasChunkAt", "(Lnet/minecraft/core/BlockPos;)Z", false));
                chk.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 2));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 5));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/GlobalPos", "pos", "()Lnet/minecraft/core/BlockPos;", false));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityInternal, accessibleMethod, "(Lnet/minecraft/core/BlockPos;)Z", false));
                chk.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 5));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/GlobalPos", "pos", "()Lnet/minecraft/core/BlockPos;", false));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 2));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityInternal, "position", "()Lnet/minecraft/world/phys/Vec3;", false));
                chk.add(new LdcInsnNode(3.0d));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "closerToCenterThan", "(Lnet/minecraft/core/Position;D)Z", false));
                chk.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                mn.instructions.insert(j, chk);
                guarded = true;
                break;
            }
        }
        if (!guarded) throw new IllegalStateException(cn.name + ".stop IFNULL site not found");
        addMarker(cn, MARKER_PREFIX + marker);
        return writeClass(cn);
    }

    // =========================================================================
    // naturalist-neoforge-26.4-2.0.7.jar
    // =========================================================================
    private static byte[] patchBearHarvestGoal(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "bhg")) return null;
        MethodNode mn = findMethod(cn, "getMoveToTarget", "()Lnet/minecraft/core/BlockPos;");
        if (mn == null) throw new IllegalStateException("BearHarvestFoodGoal.getMoveToTarget not found");
        boolean guarded = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)
                    && "isAir".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    LabelNode exit = j.label;
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getY", "()I", false));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    chk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "bear", "Lcom/crispytwig/naturalist/world/entity/animal/bear/Bear;"));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/crispytwig/naturalist/world/entity/animal/bear/Bear", "level", "()Lnet/minecraft/world/level/Level;", false));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMinY", "()I", false));
                    chk.add(new JumpInsnNode(Opcodes.IF_ICMPLE, exit));
                    mn.instructions.insert(j, chk);
                    guarded = true;
                    break;
                }
            }
        }
        if (!guarded) throw new IllegalStateException("BearHarvestFoodGoal isAir loop not found");
        addMarker(cn, MARKER_PREFIX + "bhg");
        return writeClass(cn);
    }

    private static byte[] patchElephant(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "ele")) return null;
        MethodNode mn = findMethod(cn, "getDismountLocationInDirection",
            "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/phys/Vec3;");
        if (mn == null) throw new IllegalStateException("Elephant.getDismountLocationInDirection not found");
        boolean flipped = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in.getOpcode() == Opcodes.DCMPG) {
                AbstractInsnNode nx = nextReal(in);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGE) {
                    j.setOpcode(Opcodes.IFLT);
                    flipped = true;
                    break;
                }
            }
        }
        if (!flipped) throw new IllegalStateException("Elephant inverted DCMPG+IFGE not found");
        addMarker(cn, MARKER_PREFIX + "ele");
        return writeClass(cn);
    }

    private static byte[] patchGlowGoopBlock(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "ggb")) return null;
        MethodNode mn = findMethod(cn, "canBeReplaced",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/item/context/BlockPlaceContext;)Z");
        if (mn == null) throw new IllegalStateException("GlowGoopBlock.canBeReplaced not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "popResource".equals(mi.name)) {
                // Find enclosing isClientSide() check jump and replace popResource + removeBlock with NOP sequence
                AbstractInsnNode cur = prevReal(mi);
                while (cur != null && !(cur instanceof MethodInsnNode m2 && "isClientSide".equals(m2.name))) {
                    cur = prevReal(cur);
                }
                if (cur != null) {
                    AbstractInsnNode ifne = nextReal(cur);
                    AbstractInsnNode al4 = prevReal(cur);
                    if (al4 != null && ifne instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                        // Delete the entire `if (!level.isClientSide()) { popResource; removeBlock; }` block
                        // and its now-unused target FrameNode so StackMapTable stays exact.
                        LabelNode endLbl = j.label;
                        AbstractInsnNode del = al4;
                        while (del != null && del != endLbl) {
                            AbstractInsnNode nx = del.getNext();
                            mn.instructions.remove(del);
                            del = nx;
                        }
                        AbstractInsnNode fn = endLbl.getNext();
                        while (fn != null && fn instanceof LineNumberNode) fn = fn.getNext();
                        if (fn instanceof FrameNode) {
                            mn.instructions.remove(fn);
                        }
                        fixed = true;
                        break;
                    }
                }
            }
        }
        if (!fixed) throw new IllegalStateException("GlowGoopBlock.canBeReplaced popResource guard not found");
        addMarker(cn, MARKER_PREFIX + "ggb");
        return writeClass(cn);
    }

    private static byte[] patchHippo(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "hip")) return null;
        MethodNode mn = findMethod(cn, "mobInteract",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        if (mn == null) throw new IllegalStateException("Hippo.mobInteract not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "copy".equals(mi.name)
                    && "()Lnet/minecraft/world/item/ItemStack;".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof MethodInsnNode m2 && "setItemSlot".equals(m2.name)) {
                    mn.instructions.insertBefore(mi, new InsnNode(Opcodes.ICONST_1));
                    mi.name = "copyWithCount";
                    mi.desc = "(I)Lnet/minecraft/world/item/ItemStack;";
                    fixed = true;
                    break;
                }
            }
        }
        if (!fixed) throw new IllegalStateException("Hippo.mobInteract copy() -> setItemSlot not found");
        addMarker(cn, MARKER_PREFIX + "hip");
        return writeClass(cn);
    }

    private static byte[] patchSnake(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "snk")) return null;
        MethodNode mn = findMethod(cn, "canRattle", "()Z");
        if (mn == null) throw new IllegalStateException("Snake.canRattle not found");
        int replaced = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && cn.name.equals(mi.owner)
                    && "setTarget".equals(mi.name)
                    && "(Lnet/minecraft/world/entity/LivingEntity;)V".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$setRattleTarget",
                    "(L" + cn.name + ";Lnet/minecraft/world/entity/LivingEntity;)V", false));
                replaced++;
            }
        }
        if (replaced == 0) throw new IllegalStateException("Snake.canRattle setTarget calls not found");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$setRattleTarget", "(L" + cn.name + ";Lnet/minecraft/world/entity/LivingEntity;)V", null, null);
        LabelNode lRet = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isRattlesnake", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setTarget", "(Lnet/minecraft/world/entity/LivingEntity;)V", false));
        h.instructions.add(lRet);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        addMarker(cn, MARKER_PREFIX + "snk");
        return writeClass(cn);
    }

    private static byte[] patchSnail(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "snl")) return null;
        MethodNode mn = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) throw new IllegalStateException("Snail.readAdditionalSaveData not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "getByteOr".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx != null && nx.getOpcode() == Opcodes.AALOAD) {
                    InsnList clamp = new InsnList();
                    clamp.add(new InsnNode(Opcodes.ICONST_0));
                    clamp.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "com/crispytwig/naturalist/world/entity/animal/snail/Snail$Color", "BY_ID",
                        "[Lcom/crispytwig/naturalist/world/entity/animal/snail/Snail$Color;"));
                    clamp.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    clamp.add(new InsnNode(Opcodes.ICONST_1));
                    clamp.add(new InsnNode(Opcodes.ISUB));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
                    // Actually Math.clamp(int,int,int) doesn't exist in Java 21+, use (III)I? No, Java 21 has (JII)I!
                    // I2L before clamp(JII)I!
                    InsnList safeClamp = new InsnList();
                    safeClamp.add(new InsnNode(Opcodes.I2L));
                    safeClamp.add(clamp);
                    mn.instructions.insert(mi, safeClamp);
                    fixed = true;
                    break;
                }
            }
        }
        if (!fixed) throw new IllegalStateException("Snail.readAdditionalSaveData Color BY_ID[byte] not found");
        addMarker(cn, MARKER_PREFIX + "snl");
        return writeClass(cn);
    }

    private static byte[] patchVultureFoodGoal(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "vfg")) return null;
        if (hasMethod(cn, "canContinueToUse", "()Z")) return null;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "canContinueToUse", "()Z", null, null);
        LabelNode lFalse = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$targetItem", "Lnet/minecraft/world/entity/item/ItemEntity;"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "isAlive", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture", "FOOD_ITEMS",
            "Lnet/minecraft/world/item/crafting/Ingredient;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mob",
            "Lcom/crispytwig/naturalist/world/entity/animal/vulture/Vulture;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture", "getMainHandItem",
            "()Lnet/minecraft/world/item/ItemStack;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/crafting/Ingredient", "test",
            "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lFalse);
        m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/world/entity/item/ItemEntity"}, 0, null));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
        addMarker(cn, MARKER_PREFIX + "vfg");
        return writeClass(cn);
    }

    // =========================================================================
    // eternalstarlight-26.4.jar
    // =========================================================================
    private static byte[] patchAlloyFurnaceBE(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "afbe")) return null;
        boolean burnFixed = false, coolFixed = false, effFixed = false, crackleFixed = false, loadFixed = false;

        MethodNode tick = findMethod(cn, "tick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcn/leolezury/eternalstarlight/common/block/entity/AlloyFurnaceBlockEntity;)V");
        if (tick == null) throw new IllegalStateException("AlloyFurnaceBlockEntity.tick not found");

        for (AbstractInsnNode in = tick.instructions.getFirst(); in != null; ) {
            AbstractInsnNode nextInsn = in.getNext();
            // 1. Replace ESPlatform.INSTANCE.getBurnTime(itemstack, ESRecipes.ALLOY.get()) -> oalgo$getBurnTime(var0, var3, itemstack)
            if (!burnFixed && in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "cn/leolezury/eternalstarlight/common/platform/ESPlatform".equals(mi.owner)
                    && "getBurnTime".equals(mi.name)) {
                AbstractInsnNode chk = prevReal(mi); // checkcast RecipeType
                AbstractInsnNode rget = chk != null ? prevReal(chk) : null; // RegistryObject.get
                AbstractInsnNode rfield = rget != null ? prevReal(rget) : null; // getstatic ALLOY
                AbstractInsnNode al10 = rfield != null ? prevReal(rfield) : null; // aload 10
                AbstractInsnNode inst = al10 != null ? prevReal(al10) : null; // getstatic INSTANCE
                if (inst instanceof FieldInsnNode && al10 instanceof VarInsnNode vi10 && rfield instanceof FieldInsnNode) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, vi10.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBurnTime",
                        "(Lnet/minecraft/world/level/Level;L" + cn.name + ";Lnet/minecraft/world/item/ItemStack;)I", false));
                    tick.instructions.insertBefore(inst, rep);
                    tick.instructions.remove(inst);
                    tick.instructions.remove(al10);
                    tick.instructions.remove(rfield);
                    tick.instructions.remove(rget);
                    tick.instructions.remove(chk);
                    tick.instructions.remove(mi);
                    burnFixed = true;
                }
            }
            // 2. Coolant shrink(1) before hasCraftingRemainingItem / getCraftingRemainingItem
            if (!coolFixed && in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && cn.name.equals(fi.owner) && "coolingEfficiency".equals(fi.name)) {
                AbstractInsnNode a10 = nextReal(fi);
                AbstractInsnNode c1 = a10 != null ? nextReal(a10) : null;
                AbstractInsnNode sh = c1 != null ? nextReal(c1) : null;
                if (a10 instanceof VarInsnNode v10 && sh instanceof MethodInsnNode ms && "shrink".equals(ms.name)) {
                    int copySlot = maxUsedLocal(tick);
                    InsnList cp = new InsnList();
                    cp.add(new VarInsnNode(Opcodes.ALOAD, v10.var));
                    cp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
                    cp.add(new VarInsnNode(Opcodes.ASTORE, copySlot));
                    tick.instructions.insertBefore(a10, cp);
                    // Replace the next two ALOAD v10 feeding hasCraftingRemainingItem & getCraftingRemainingItem
                    int swapped = 0;
                    for (AbstractInsnNode k = sh.getNext(); k != null && swapped < 2; k = k.getNext()) {
                        if (k instanceof MethodInsnNode m2 && ("hasCraftingRemainingItem".equals(m2.name) || "getCraftingRemainingItem".equals(m2.name))) {
                            AbstractInsnNode arg = prevReal(m2);
                            if (arg instanceof VarInsnNode av && av.getOpcode() == Opcodes.ALOAD && av.var == v10.var) {
                                av.var = copySlot;
                                swapped++;
                            }
                        }
                    }
                    coolFixed = (swapped == 2);
                }
            }
            // 3. Guard % coolingEfficiency against <= 0 (prevent / by zero on corrupt NBT)
            if (!effFixed && in.getOpcode() == Opcodes.IREM) {
                AbstractInsnNode gf = prevReal(in);
                AbstractInsnNode a3b = gf != null ? prevReal(gf) : null;
                AbstractInsnNode lt = a3b != null ? prevReal(a3b) : null;
                AbstractInsnNode a3a = lt != null ? prevReal(lt) : null;
                if (gf instanceof FieldInsnNode f && "coolingEfficiency".equals(f.name) && a3a instanceof VarInsnNode) {
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeMod", "(II)I", false));
                    tick.instructions.insertBefore(in, rep);
                    tick.instructions.remove(in);
                    effFixed = true;
                }
            }
            // 4. Client crackle sound Z coord: var1.getX() -> var1.getZ()
            if (!crackleFixed && in instanceof MethodInsnNode mi && "playLocalSound".equals(mi.name)) {
                // Walk back: iconst_0, fconst_1, fconst_1, BLOCKS, CRACKLE, dadd, ldc 0.5, i2d, getX()
                AbstractInsnNode cur = prevReal(mi);
                while (cur != null && !(cur instanceof MethodInsnNode m2 && "getX".equals(m2.name)
                        && "net/minecraft/core/BlockPos".equals(m2.owner))) {
                    cur = prevReal(cur);
                }
                if (cur instanceof MethodInsnNode gx) {
                    gx.name = "getZ";
                    crackleFixed = true;
                }
            }
            in = nextInsn;
        }

        // Helper oalgo$getBurnTime(Level, AlloyFurnaceBlockEntity, ItemStack)I
        MethodNode gbt = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getBurnTime",
            "(Lnet/minecraft/world/level/Level;L" + cn.name + ";Lnet/minecraft/world/item/ItemStack;)I", null, null);
        LabelNode lZero = new LabelNode();
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbt.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        gbt.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        gbt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lZero));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "COOKING_FUEL", "Lnet/minecraft/core/component/DataComponentType;"));
        gbt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
        gbt.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/component/CookingFuel"));
        gbt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gbt.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gbt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/CookingFuel", "burnTime", "()Lnet/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt;", false));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbt.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        gbt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getLootContext",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/level/storage/loot/LootContext;", false));
        gbt.instructions.add(new InsnNode(Opcodes.ICONST_0));
        gbt.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt", "get",
            "(Lnet/minecraft/world/level/storage/loot/LootContext;I)I", true));
        gbt.instructions.add(new InsnNode(Opcodes.IRETURN));
        gbt.instructions.add(lZero);
        gbt.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        gbt.instructions.add(new InsnNode(Opcodes.ICONST_0));
        gbt.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(gbt);

        MethodNode sm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeMod", "(II)I", null, null);
        LabelNode lPos = new LabelNode();
        sm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sm.instructions.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        sm.instructions.add(new InsnNode(Opcodes.ICONST_0));
        sm.instructions.add(new InsnNode(Opcodes.IRETURN));
        sm.instructions.add(lPos);
        sm.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        sm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        sm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sm.instructions.add(new InsnNode(Opcodes.IREM));
        sm.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(sm);

        // 5. loadAdditional: Collections.fill(this.items, ItemStack.EMPTY) before loadAllItems
        MethodNode load = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (load != null) {
            for (AbstractInsnNode in = load.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && "loadAllItems".equals(mi.name)) {
                    AbstractInsnNode gf = prevReal(mi);
                    AbstractInsnNode a0 = gf != null ? prevReal(gf) : null;
                    AbstractInsnNode a1 = a0 != null ? prevReal(a0) : null;
                    if (a1 != null) {
                        InsnList clr = new InsnList();
                        clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        clr.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Lnet/minecraft/core/NonNullList;"));
                        clr.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                        clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "fill", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                        load.instructions.insertBefore(a1, clr);
                        loadFixed = true;
                        break;
                    }
                }
            }
        }

        if (!burnFixed || !coolFixed || !effFixed || !crackleFixed || !loadFixed) {
            throw new IllegalStateException("AlloyFurnaceBE missing: burn=" + burnFixed + " cool=" + coolFixed
                + " eff=" + effFixed + " crackle=" + crackleFixed + " load=" + loadFixed);
        }
        addMarker(cn, MARKER_PREFIX + "afbe");
        return writeClass(cn);
    }

    private static byte[] patchAlloyFurnaceDataAccess(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "afda")) return null;
        MethodNode mn = findMethod(cn, "set", "(II)V");
        if (mn == null) throw new IllegalStateException("AlloyFurnaceBlockEntity$1.set not found");
        int fixed = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && ("totalBurnTicks".equals(fi.name) || "overheatTicks".equals(fi.name) || "coolingTicks".equals(fi.name))) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx != null && nx.getOpcode() != Opcodes.GOTO && nx.getOpcode() != Opcodes.RETURN) {
                    mn.instructions.insert(fi, new InsnNode(Opcodes.RETURN));
                    fixed++;
                }
            }
        }
        if (fixed != 3) throw new IllegalStateException("AlloyFurnaceBlockEntity$1.set expected 3 fallthroughs, got " + fixed);
        addMarker(cn, MARKER_PREFIX + "afda");
        return writeClass(cn);
    }

    private static byte[] patchCrystalbornCatalyst(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "cbcat")) return null;
        boolean tickFixed = false, loadFixed = false;

        MethodNode lam = findMethod(cn, "lambda$tick$1",
            "(Lcn/leolezury/eternalstarlight/common/block/entity/CrystalbornCatalystBlockEntity;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/ItemStack;)V");
        if (lam == null) throw new IllegalStateException("CrystalbornCatalystBlockEntity.lambda$tick$1 not found");
        for (AbstractInsnNode in = lam.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                    vi.var = 5; // itemstack (remaining stack), not original var3x
                    tickFixed = true;
                    break;
                }
            }
        }

        MethodNode load = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (load != null) {
            for (AbstractInsnNode in = load.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && "loadAdditional".equals(mi.name)) {
                    InsnList clr = new InsnList();
                    clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    clr.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cursors", "Ljava/util/List;"));
                    clr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                    clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    clr.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Lnet/minecraft/core/NonNullList;"));
                    clr.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                    clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "fill", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                    load.instructions.insert(mi, clr);
                    loadFixed = true;
                    break;
                }
            }
        }
        if (!tickFixed || !loadFixed) throw new IllegalStateException("CrystalbornCatalyst missing: tick=" + tickFixed + " load=" + loadFixed);
        addMarker(cn, MARKER_PREFIX + "cbcat");
        return writeClass(cn);
    }

    private static byte[] patchFlareSpawner(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "fs")) return null;
        MethodNode mn = findMethod(cn, "getOrCreateDisplayEntity",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/entity/Entity;");
        if (mn == null) throw new IllegalStateException("FlareSpawner.getOrCreateDisplayEntity not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/entity/EntityProcessor".equals(fi.owner)
                    && "NOP".equals(fi.name)) {
                fi.owner = "net/minecraft/world/level/BaseSpawner";
                fi.name = "SET_DISPLAY_ENTITY_ID";
                fixed = true;
                break;
            }
        }
        if (!fixed) throw new IllegalStateException("FlareSpawner EntityProcessor.NOP not found");
        addMarker(cn, MARKER_PREFIX + "fs");
        return writeClass(cn);
    }

    private static byte[] patchStarfireBirdNestOccupant(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "sbno")) return null;
        MethodNode mn = findMethod(cn, "createEntity",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Z)Lnet/minecraft/world/entity/Entity;");
        if (mn == null) throw new IllegalStateException("StarfireBirdNestBlockEntity$Occupant.createEntity not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/entity/EntityProcessor".equals(fi.owner)
                    && "NOP".equals(fi.name)) {
                // Only use SET_DISPLAY_ENTITY_ID when !release (boolean param 3 == false, client display entity)
                InsnList pick = new InsnList();
                pick.add(new VarInsnNode(Opcodes.ILOAD, 3));
                pick.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$processorFor",
                    "(Z)Lnet/minecraft/world/entity/EntityProcessor;", false));
                mn.instructions.insertBefore(fi, pick);
                mn.instructions.remove(fi);
                fixed = true;
                break;
            }
        }
        if (!fixed) throw new IllegalStateException("StarfireBirdNestBlockEntity$Occupant EntityProcessor.NOP not found");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$processorFor", "(Z)Lnet/minecraft/world/entity/EntityProcessor;", null, null);
        LabelNode lDisp = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDisp));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityProcessor", "NOP", "Lnet/minecraft/world/entity/EntityProcessor;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lDisp);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/BaseSpawner", "SET_DISPLAY_ENTITY_ID", "Lnet/minecraft/world/entity/EntityProcessor;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        addMarker(cn, MARKER_PREFIX + "sbno");
        return writeClass(cn);
    }

    private static byte[] patchEclipseCoreRenderer(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "ecr")) return null;
        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$submit")) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "com/mojang/blaze3d/vertex/VertexConsumer".equals(mi.owner)
                        && "setColor".equals(mi.name) && "(IIII)Lcom/mojang/blaze3d/vertex/VertexConsumer;".equals(mi.desc)) {
                    AbstractInsnNode c4 = prevReal(mi);
                    AbstractInsnNode c3 = c4 != null ? prevReal(c4) : null;
                    AbstractInsnNode c2 = c3 != null ? prevReal(c3) : null;
                    AbstractInsnNode c1 = c2 != null ? prevReal(c2) : null;
                    if (c1 != null && c1.getOpcode() == Opcodes.ICONST_1
                            && c2.getOpcode() == Opcodes.ICONST_1
                            && c3.getOpcode() == Opcodes.ICONST_1
                            && c4.getOpcode() == Opcodes.ICONST_1) {
                        mn.instructions.set(c1, new IntInsnNode(Opcodes.SIPUSH, 255));
                        mn.instructions.set(c2, new IntInsnNode(Opcodes.SIPUSH, 255));
                        mn.instructions.set(c3, new IntInsnNode(Opcodes.SIPUSH, 255));
                        mn.instructions.set(c4, new IntInsnNode(Opcodes.SIPUSH, 255));
                        fixed++;
                    }
                }
            }
        }
        if (fixed != 4) throw new IllegalStateException("EclipseCoreRenderer expected 4 setColor(1,1,1,1), got " + fixed);
        addMarker(cn, MARKER_PREFIX + "ecr");
        return writeClass(cn);
    }

    private static byte[] patchTheGatekeeper(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "gk")) return null;
        MethodNode mn = findMethod(cn, "handleDialogueClose", "(I)V");
        if (mn == null) throw new IllegalStateException("TheGatekeeper.handleDialogueClose not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && cn.name.equals(fi.owner) && "offers".equals(fi.name)) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    // Replace `aload 0; getfield offers; ifnull L; aload 0; getfield offers; invokevirtual isEmpty`
                    // with `aload 0; invokevirtual getOffers; invokevirtual isEmpty`
                    AbstractInsnNode a0b = nextReal(j);
                    AbstractInsnNode gfb = a0b != null ? nextReal(a0b) : null;
                    if (a0b instanceof VarInsnNode && gfb instanceof FieldInsnNode f2 && "offers".equals(f2.name)) {
                        mn.instructions.insertBefore(fi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name,
                            "getOffers", "()Lnet/minecraft/world/item/trading/MerchantOffers;", false));
                        mn.instructions.remove(fi);
                        mn.instructions.remove(j);
                        mn.instructions.remove(a0b);
                        mn.instructions.remove(gfb);
                        fixed = true;
                        break;
                    }
                }
            }
        }
        if (!fixed) throw new IllegalStateException("TheGatekeeper.handleDialogueClose offers check not found");

        // Add public synthetic oalgo$isConversationTarget(ServerPlayer)Z
        MethodNode chk = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isConversationTarget", "(Lnet/minecraft/server/level/ServerPlayer;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        chk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        chk.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        chk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        chk.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "conversationTarget", "Lnet/minecraft/server/level/ServerPlayer;"));
        chk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        chk.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
        chk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        chk.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isActivated", "()Z", false));
        chk.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        chk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        chk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        chk.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "distanceToSqr", "(Lnet/minecraft/world/entity/Entity;)D", false));
        chk.instructions.add(new LdcInsnNode(256.0d));
        chk.instructions.add(new InsnNode(Opcodes.DCMPL));
        chk.instructions.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
        chk.instructions.add(new InsnNode(Opcodes.ICONST_1));
        chk.instructions.add(new InsnNode(Opcodes.IRETURN));
        chk.instructions.add(lFalse);
        chk.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        chk.instructions.add(new InsnNode(Opcodes.ICONST_0));
        chk.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(chk);

        addMarker(cn, MARKER_PREFIX + "gk");
        return writeClass(cn);
    }

    private static byte[] patchCloseGatekeeperPacket(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "cgkp")) return null;
        MethodNode mn = findMethod(cn, "handle",
            "(Lcn/leolezury/eternalstarlight/common/network/CloseGatekeeperGuiPacket;Lnet/minecraft/world/entity/player/Player;)V");
        if (mn == null) throw new IllegalStateException("CloseGatekeeperGuiPacket.handle not found");
        boolean guarded = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "handleDialogueClose".equals(mi.name)) {
                AbstractInsnNode a0 = prevReal(mi); // invokevirtual operation()I
                AbstractInsnNode p0 = a0 != null ? prevReal(a0) : null; // aload 0
                AbstractInsnNode a3 = p0 != null ? prevReal(p0) : null; // aload 3 (thegatekeeper)
                AbstractInsnNode ret = nextReal(mi);
                AbstractInsnNode existingLbl = mi.getNext();
                while (existingLbl != null && (existingLbl instanceof LineNumberNode)) existingLbl = existingLbl.getNext();
                InsnList chk = new InsnList();
                chk.add(new VarInsnNode(Opcodes.ALOAD, 3));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 2));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "cn/leolezury/eternalstarlight/common/entity/living/boss/gatekeeper/TheGatekeeper",
                    "oalgo$isConversationTarget", "(Lnet/minecraft/server/level/ServerPlayer;)Z", false));
                if (existingLbl instanceof LabelNode el) {
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, el));
                    mn.instructions.insertBefore(a3, chk);
                } else {
                    LabelNode skip = new LabelNode();
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                    mn.instructions.insertBefore(a3, chk);
                    mn.instructions.insert(mi, skip);
                    mn.instructions.insert(skip, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                }
                guarded = true;
                break;
            }
        }
        if (!guarded) throw new IllegalStateException("CloseGatekeeperGuiPacket handleDialogueClose not found");
        addMarker(cn, MARKER_PREFIX + "cgkp");
        return writeClass(cn);
    }

    private static byte[] patchUpdateBookProgressionPacket(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "ubpp")) return null;
        MethodNode mn = findMethod(cn, "handle",
            "(Lcn/leolezury/eternalstarlight/common/network/UpdateBookProgressionPacket;Lnet/minecraft/world/entity/player/Player;)V");
        if (mn == null) throw new IllegalStateException("UpdateBookProgressionPacket.handle not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "toArray".equals(mi.name) && "java/util/Set".equals(mi.owner)) {
                AbstractInsnNode chkcast = nextReal(mi);
                if (chkcast instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST) {
                    mn.instructions.insert(chkcast, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$filterIds", "([Lnet/minecraft/resources/Identifier;)[Lnet/minecraft/resources/Identifier;", false));
                    fixed = true;
                    break;
                }
            }
        }
        if (!fixed) throw new IllegalStateException("UpdateBookProgressionPacket toArray not found");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$filterIds", "([Lnet/minecraft/resources/Identifier;)[Lnet/minecraft/resources/Identifier;", null, null);
        // Strip eternal_starlight:permitted_by_gatekeeper and cap at 256 entries
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        h.instructions.add(new LdcInsnNode("permitted_by_gatekeeper"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "cn/leolezury/eternalstarlight/common/EternalStarlight", "id", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "[Lnet/minecraft/resources/Identifier;", "net/minecraft/resources/Identifier", "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "equals", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lNext);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/resources/Identifier"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Lnet/minecraft/resources/Identifier;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        addMarker(cn, MARKER_PREFIX + "ubpp");
        return writeClass(cn);
    }

    private static byte[] patchProjectileWeaponMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "pwm")) return null;
        MethodNode mn = findMethod(cn, "useAmmo",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/LivingEntity;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (mn == null) throw new IllegalStateException("ProjectileWeaponItemMixin.useAmmo not found");
        boolean slotFixed = false, breakFixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "net/minecraft/network/protocol/game/ClientboundContainerSetSlotPacket".equals(mi.owner)
                    && "<init>".equals(mi.name)) {
                AbstractInsnNode a10 = prevReal(mi); // aload 10
                AbstractInsnNode il9 = a10 != null ? prevReal(a10) : null; // iload 9
                if (il9 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 9) {
                    mn.instructions.insert(il9, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$toMenuSlot", "(I)I", false));
                    slotFixed = true;
                }
            }
            if (slotFixed && !breakFixed && in instanceof MethodInsnNode mi && "send".equals(mi.name)
                    && "net/minecraft/server/network/ServerGamePacketListenerImpl".equals(mi.owner)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof IincInsnNode ii && ii.var == 9) {
                    AbstractInsnNode gt = nextReal(ii);
                    if (gt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                        AbstractInsnNode retLabel = j.getNext();
                        while (retLabel != null && !(retLabel instanceof LabelNode)) retLabel = retLabel.getNext();
                        if (retLabel instanceof LabelNode rl) {
                            InsnList brk = new InsnList();
                            brk.add(new VarInsnNode(Opcodes.ILOAD, 5));
                            brk.add(new JumpInsnNode(Opcodes.IFLE, rl));
                            mn.instructions.insertBefore(ii, brk);
                            breakFixed = true;
                        }
                    }
                }
            }
        }
        if (!slotFixed || !breakFixed) throw new IllegalStateException("ProjectileWeaponItemMixin missing: slot=" + slotFixed + " break=" + breakFixed);

        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$toMenuSlot", "(I)I", null, null);
        // 0..8 -> 36 + j; 36..39 -> 8 - (j - 36); 40 -> 45; else j
        LabelNode notHotbar = new LabelNode();
        LabelNode notArmor = new LabelNode();
        LabelNode notOffhand = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, notHotbar));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 36));
        m.instructions.add(new InsnNode(Opcodes.IADD));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(notHotbar);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 36));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, notArmor));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, notArmor));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 44));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ISUB));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(notArmor);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 40));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notOffhand));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 45));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(notOffhand);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);

        addMarker(cn, MARKER_PREFIX + "pwm");
        return writeClass(cn);
    }

    private static byte[] patchUnrealiumArmorItem(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "uai")) return null;
        boolean fixed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$new$")) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && "net/minecraft/world/entity/ai/attributes/AttributeModifier$Operation".equals(fi.owner)
                        && "ADD_MULTIPLIED_TOTAL".equals(fi.name)) {
                    // Check preceding attribute is MOVEMENT_SPEED (aload 3 is identifier)
                    AbstractInsnNode ldc = prevReal(fi);
                    AbstractInsnNode al3 = ldc != null ? prevReal(ldc) : null;
                    if (ldc instanceof LdcInsnNode li && Double.valueOf(0.1d).equals(li.cst)
                            && al3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3) {
                        InsnList suf = new InsnList();
                        suf.add(new LdcInsnNode("_mult"));
                        suf.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
                            "withSuffix", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
                        mn.instructions.insert(al3, suf);
                        fixed = true;
                        break;
                    }
                }
            }
        }
        if (!fixed) throw new IllegalStateException("UnrealiumArmorItem duplicate MOVEMENT_SPEED modifier not found");
        addMarker(cn, MARKER_PREFIX + "uai");
        return writeClass(cn);
    }

    private static byte[] patchCrystallizedMoth(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "cm")) return null;
        MethodNode mn = findMethod(cn, "mobInteract",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        if (mn == null) throw new IllegalStateException("CrystallizedMoth.mobInteract not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "consume".equals(mi.name)) {
                AbstractInsnNode a3 = nextReal(mi);
                AbstractInsnNode df = a3 != null ? nextReal(a3) : null;
                if (a3 instanceof VarInsnNode && df instanceof FieldInsnNode fi && "FOOD".equals(fi.name)) {
                    AbstractInsnNode a1 = prevReal(mi);
                    AbstractInsnNode c1 = a1 != null ? prevReal(a1) : null;
                    AbstractInsnNode a3b = c1 != null ? prevReal(c1) : null;
                    AbstractInsnNode getM = nextReal(df);
                    AbstractInsnNode chk = getM != null ? nextReal(getM) : null;
                    AbstractInsnNode st = chk != null ? nextReal(chk) : null;
                    if (a3b != null && st instanceof VarInsnNode) {
                        // Move consume(1, player) to right AFTER `astore 4` (FoodProperties)
                        mn.instructions.remove(a3b);
                        mn.instructions.remove(c1);
                        mn.instructions.remove(a1);
                        mn.instructions.remove(mi);
                        mn.instructions.insert(st, mi);
                        mn.instructions.insert(st, a1);
                        mn.instructions.insert(st, c1);
                        mn.instructions.insert(st, a3b);
                        fixed = true;
                        break;
                    }
                }
            }
        }
        if (!fixed) throw new IllegalStateException("CrystallizedMoth.mobInteract FOOD after consume not found");
        addMarker(cn, MARKER_PREFIX + "cm");
        return writeClass(cn);
    }

    private static byte[] patchMoveControlDivZero(byte[] bytes, String marker) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + marker)) return null;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException(cn.name + ".tick not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in.getOpcode() == Opcodes.DDIV) {
                // Guard right before `ddiv`: if (d0 < 1.0E-7) { this.operation = WAIT; this.mob.setNoGravity(true); return; }
                // Wait: even simpler and zero FrameNode risk: replace `ddiv` with `INVOKESTATIC oalgo$safeDiv(DD)D`
                mn.instructions.set(in, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$safeDiv", "(DD)D", false));
                fixed = true;
                break;
            }
        }
        if (!fixed) throw new IllegalStateException(cn.name + ".tick ddiv not found");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeDiv", "(DD)D", null, null);
        LabelNode lZero = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        h.instructions.add(new LdcInsnNode(1.0E-7d));
        h.instructions.add(new InsnNode(Opcodes.DCMPG));
        h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.DDIV));
        h.instructions.add(new InsnNode(Opcodes.DRETURN));
        h.instructions.add(lZero);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.DCONST_0));
        h.instructions.add(new InsnNode(Opcodes.DRETURN));
        cn.methods.add(h);
        addMarker(cn, MARKER_PREFIX + marker);
        return writeClass(cn);
    }

    private static byte[] patchStarlightGolemSmash(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "sgs")) return null;
        MethodNode mn = findMethod(cn, "tick",
            "(Lcn/leolezury/eternalstarlight/common/entity/living/boss/golem/StarlightGolem;)V");
        if (mn == null) throw new IllegalStateException("StarlightGolemSmashPhase.tick not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "addDeltaMovement".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                    // Find label immediately after this GOTO (loop exit at bci 286)
                    AbstractInsnNode exit = j.getNext();
                    while (exit != null && !(exit instanceof LabelNode)) exit = exit.getNext();
                    if (exit instanceof LabelNode el) {
                        j.label = el;
                        fixed = true;
                        break;
                    }
                }
            }
        }
        if (!fixed) throw new IllegalStateException("StarlightGolemSmashPhase addDeltaMovement goto not found");
        addMarker(cn, MARKER_PREFIX + "sgs");
        return writeClass(cn);
    }

    private static byte[] patchSimpleActionPacket(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        if (hasField(cn, MARKER_PREFIX + "sap")) return null;
        MethodNode mn = findMethod(cn, "handle",
            "(Lcn/leolezury/eternalstarlight/common/network/SimpleActionPacket;Lnet/minecraft/world/entity/player/Player;)V");
        if (mn == null) throw new IllegalStateException("SimpleActionPacket.handle not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "handleServerToClientSimpleAction".equals(mi.name)) {
                AbstractInsnNode p0 = prevReal(mi); // aload 0
                AbstractInsnNode gch = p0 != null ? prevReal(p0) : null; // getClientHelper
                if (gch != null) {
                    LabelNode skip = new LabelNode();
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    chk.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                    mn.instructions.insertBefore(gch, chk);
                    mn.instructions.insert(mi, skip);
                    mn.instructions.insert(skip, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    fixed = true;
                    break;
                }
            }
        }
        if (!fixed) throw new IllegalStateException("SimpleActionPacket handleServerToClientSimpleAction not found");
        addMarker(cn, MARKER_PREFIX + "sap");
        return writeClass(cn);
    }

    private static byte[] patchBookScreen(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX + "bs")) return null;
        MethodNode mn = findMethod(cn, "jumpTo", "(Lnet/minecraft/resources/Identifier;Z)V");
        if (mn == null) {
            for (MethodNode cand : cn.methods) {
                if ("(Lnet/minecraft/resources/Identifier;Z)V".equals(cand.desc)) {
                    mn = cand;
                    break;
                }
            }
        }
        if (mn == null) throw new IllegalStateException("BookScreen jumpTo method not found");
        boolean fixed = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && "removeIf".equals(mi.name) && "java/util/List".equals(mi.owner)) {
                AbstractInsnNode pop = nextReal(mi);
                // Walk back to `new ArrayList`
                AbstractInsnNode start = prevReal(mi);
                while (start != null && !(start instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc))) {
                    start = prevReal(start);
                }
                if (start != null && pop != null && pop.getOpcode() == Opcodes.POP) {
                    // Replace with single helper call (zero branches/FrameNodes inside jumpToComponent)
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$truncateFutureStamps", "()V", false));
                    mn.instructions.insertBefore(start, rep);
                    AbstractInsnNode cur = start;
                    while (true) {
                        AbstractInsnNode next = cur.getNext();
                        mn.instructions.remove(cur);
                        if (cur == pop) break;
                        cur = next;
                    }
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                        "oalgo$truncateFutureStamps", "()V", null, null);
                    LabelNode lSkip = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentIndex", "I"));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new InsnNode(Opcodes.IADD));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stamps", "Ljava/util/List;"));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkip));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stamps", "Ljava/util/List;"));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentIndex", "I"));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new InsnNode(Opcodes.IADD));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stamps", "Ljava/util/List;"));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "subList", "(II)Ljava/util/List;", true));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                    h.instructions.add(lSkip);
                    h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(h);
                    fixed = true;
                    break;
                }
            }
        }
        if (!fixed) throw new IllegalStateException("BookScreen stamps.removeIf not found");
        addMarker(cn, MARKER_PREFIX + "bs");
        return writeClass(cn);
    }

    private static byte[] transformEntry(String kind, String name, byte[] bytes) {
        return switch (kind) {
            case "iaf" -> switch (name) {
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge.class" -> patchDragonforge(bytes);
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityLectern.class" -> patchClearAndSave(bytes, "lec", true, false, null);
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityPodium.class" -> patchClearAndSave(bytes, "pod", true, true, "net/minecraft/world/level/block/entity/BaseContainerBlockEntity");
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityMyrmexCocoon.class" -> patchMyrmexCocoon(bytes);
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityJar.class" -> patchTileEntityJar(bytes);
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityPixieHouse.class" -> patchClearAndSave(bytes, "pxh", false, true, "net/minecraft/world/level/block/entity/BlockEntity");
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityEggInIce.class" -> patchClearAndSave(bytes, "eii", false, true, "net/minecraft/world/level/block/entity/BlockEntity");
                case "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforgeInput.class" -> patchDragonforgeInput(bytes);
                case "dev/vladeezyy/iceandfire/neoforge/NeoForgeTransfer.class" -> patchNeoForgeTransfer(bytes);
                case "com/github/alexthe666/iceandfire/config/BiomeConfig.class" -> patchBiomeConfig(bytes);
                case "com/github/alexthe666/iceandfire/inventory/ContainerDragonForge.class" -> patchContainerDragonForge(bytes);
                case "com/github/alexthe666/iceandfire/client/gui/GuiLectern.class" -> patchGuiLectern(bytes);
                case "com/github/alexthe666/iceandfire/client/gui/GuiMyrmexAddRoom.class" -> patchGuiMyrmexAddRoom(bytes);
                case "com/github/alexthe666/iceandfire/client/gui/GuiMyrmexStaff.class" -> patchGuiMyrmexStaff(bytes);
                case "com/github/alexthe666/iceandfire/client/gui/bestiary/GuiBestiary.class" -> patchGuiBestiary(bytes);
                case "assets/iceandfire/models/block/dread_stone_double_slab.json" -> patchJsonReplace(bytes, "block/upper_slab", "minecraft:block/slab_top", name);
                case "assets/iceandfire/post_effect/siren.json" -> patchJsonReplace(bytes, "minecraft:core/screenquad", "minecraft:core/screentriangle", name);
                default -> null;
            };
            case "mm" -> switch (name) {
                case "com/bobmowzie/mowziesmobs/server/inventory/InventoryUmvuthana.class" -> patchInventoryUmvuthana(bytes);
                case "com/bobmowzie/mowziesmobs/client/render/entity/layer/GeckoPlayerItemInHandLayer.class" -> patchClientLevelGetEntitySafe(bytes, "gpih");
                case "com/bobmowzie/mowziesmobs/client/render/entity/layer/SolarFlareLayer.class" -> patchClientLevelGetEntitySafe(bytes, "sfl");
                default -> null;
            };
            case "ff" -> switch (name) {
                case "com/faboslav/friendsandfoes/common/mixin/TemptGoalMixin.class" -> patchTemptGoalMixin(bytes);
                case "com/faboslav/friendsandfoes/common/util/PlayerIllusionUtil.class" -> patchTryToTeleport(bytes, "piu", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/LivingEntity;III)Z");
                case "com/faboslav/friendsandfoes/common/util/TotemUtil.class" -> patchTotemUtil(bytes);
                case "com/faboslav/friendsandfoes/common/entity/IllusionerEntity.class" -> patchTryToTeleport(bytes, "ill", "(III)Z");
                case "com/faboslav/friendsandfoes/common/network/packet/TotemEffectPacket.class" -> patchTotemEffectPacket(bytes);
                case "com/faboslav/friendsandfoes/common/network/packet/TotemEffectPacket$Handler.class" -> patchClientLevelGetEntitySafe(bytes, "teph");
                case "com/faboslav/friendsandfoes/common/network/NetworkChannel.class" -> patchNetworkChannel(bytes);
                case "com/faboslav/friendsandfoes/common/entity/TuffGolemEntity.class" -> patchTuffGolemAxe(bytes);
                case "com/faboslav/friendsandfoes/common/entity/GlareEntity.class" -> patchGlareEntity(bytes);
                case "com/faboslav/friendsandfoes/common/entity/ai/brain/task/crab/CrabLayEggTask.class" -> patchLayEggTask(bytes, "clet", "com/faboslav/friendsandfoes/common/entity/CrabEntity", "isBurrowSpotAccessible");
                case "com/faboslav/friendsandfoes/common/entity/ai/brain/task/penguin/PenguinLayEggTask.class" -> patchLayEggTask(bytes, "plet", "com/faboslav/friendsandfoes/common/entity/PenguinEntity", "isEggSpotAccessible");
                default -> null;
            };
            case "nat" -> switch (name) {
                case "com/crispytwig/naturalist/world/entity/animal/bear/Bear$BearHarvestFoodGoal.class" -> patchBearHarvestGoal(bytes);
                case "com/crispytwig/naturalist/world/entity/animal/elephant/Elephant.class" -> patchElephant(bytes);
                case "com/crispytwig/naturalist/world/level/block/GlowGoopBlock.class" -> patchGlowGoopBlock(bytes);
                case "com/crispytwig/naturalist/world/entity/animal/hippo/Hippo.class" -> patchHippo(bytes);
                case "com/crispytwig/naturalist/world/entity/animal/snake/Snake.class" -> patchSnake(bytes);
                case "com/crispytwig/naturalist/world/entity/animal/snail/Snail.class" -> patchSnail(bytes);
                case "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture$VultureSearchForFoodGoal.class" -> patchVultureFoodGoal(bytes);
                default -> null;
            };
            case "es" -> switch (name) {
                case "cn/leolezury/eternalstarlight/common/block/entity/AlloyFurnaceBlockEntity.class" -> patchAlloyFurnaceBE(bytes);
                case "cn/leolezury/eternalstarlight/common/block/entity/AlloyFurnaceBlockEntity$1.class" -> patchAlloyFurnaceDataAccess(bytes);
                case "cn/leolezury/eternalstarlight/common/block/entity/CrystalbornCatalystBlockEntity.class" -> patchCrystalbornCatalyst(bytes);
                case "cn/leolezury/eternalstarlight/common/block/entity/FlareSpawner.class" -> patchFlareSpawner(bytes);
                case "cn/leolezury/eternalstarlight/common/block/entity/StarfireBirdNestBlockEntity$Occupant.class" -> patchStarfireBirdNestOccupant(bytes);
                case "cn/leolezury/eternalstarlight/common/client/renderer/blockentity/EclipseCoreRenderer.class" -> patchEclipseCoreRenderer(bytes);
                case "cn/leolezury/eternalstarlight/common/entity/living/boss/gatekeeper/TheGatekeeper.class" -> patchTheGatekeeper(bytes);
                case "cn/leolezury/eternalstarlight/common/network/CloseGatekeeperGuiPacket.class" -> patchCloseGatekeeperPacket(bytes);
                case "cn/leolezury/eternalstarlight/common/network/UpdateBookProgressionPacket.class" -> patchUpdateBookProgressionPacket(bytes);
                case "cn/leolezury/eternalstarlight/common/mixin/ProjectileWeaponItemMixin.class" -> patchProjectileWeaponMixin(bytes);
                case "cn/leolezury/eternalstarlight/common/item/armor/UnrealiumArmorItem.class" -> patchUnrealiumArmorItem(bytes);
                case "cn/leolezury/eternalstarlight/common/entity/living/animal/CrystallizedMoth.class" -> patchCrystallizedMoth(bytes);
                case "cn/leolezury/eternalstarlight/common/entity/living/animal/CrystallizedMoth$MothMoveControl.class" -> patchMoveControlDivZero(bytes, "mmc");
                case "cn/leolezury/eternalstarlight/common/entity/living/animal/ShimmerLacewing$LacewingMoveControl.class" -> patchMoveControlDivZero(bytes, "lmc");
                case "cn/leolezury/eternalstarlight/common/entity/living/boss/golem/StarlightGolemSmashPhase.class" -> patchStarlightGolemSmash(bytes);
                case "cn/leolezury/eternalstarlight/common/network/SimpleActionPacket.class" -> patchSimpleActionPacket(bytes);
                case "cn/leolezury/eternalstarlight/common/client/gui/screen/BookScreen.class" -> patchBookScreen(bytes);
                default -> null;
            };
            default -> null;
        };
    }

    private static Set<String> targetsFor(String kind) {
        return switch (kind) {
            case "iaf" -> Set.of(
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityLectern.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityPodium.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityMyrmexCocoon.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityJar.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityPixieHouse.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityEggInIce.class",
                "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforgeInput.class",
                "dev/vladeezyy/iceandfire/neoforge/NeoForgeTransfer.class",
                "com/github/alexthe666/iceandfire/config/BiomeConfig.class",
                "com/github/alexthe666/iceandfire/inventory/ContainerDragonForge.class",
                "com/github/alexthe666/iceandfire/client/gui/GuiLectern.class",
                "com/github/alexthe666/iceandfire/client/gui/GuiMyrmexAddRoom.class",
                "com/github/alexthe666/iceandfire/client/gui/GuiMyrmexStaff.class",
                "com/github/alexthe666/iceandfire/client/gui/bestiary/GuiBestiary.class",
                "assets/iceandfire/models/block/dread_stone_double_slab.json",
                "assets/iceandfire/post_effect/siren.json"
            );
            case "mm" -> Set.of(
                "com/bobmowzie/mowziesmobs/server/inventory/InventoryUmvuthana.class",
                "com/bobmowzie/mowziesmobs/client/render/entity/layer/GeckoPlayerItemInHandLayer.class",
                "com/bobmowzie/mowziesmobs/client/render/entity/layer/SolarFlareLayer.class"
            );
            case "ff" -> Set.of(
                "com/faboslav/friendsandfoes/common/mixin/TemptGoalMixin.class",
                "com/faboslav/friendsandfoes/common/util/PlayerIllusionUtil.class",
                "com/faboslav/friendsandfoes/common/util/TotemUtil.class",
                "com/faboslav/friendsandfoes/common/entity/IllusionerEntity.class",
                "com/faboslav/friendsandfoes/common/network/packet/TotemEffectPacket.class",
                "com/faboslav/friendsandfoes/common/network/packet/TotemEffectPacket$Handler.class",
                "com/faboslav/friendsandfoes/common/network/NetworkChannel.class",
                "com/faboslav/friendsandfoes/common/entity/TuffGolemEntity.class",
                "com/faboslav/friendsandfoes/common/entity/GlareEntity.class",
                "com/faboslav/friendsandfoes/common/entity/ai/brain/task/crab/CrabLayEggTask.class",
                "com/faboslav/friendsandfoes/common/entity/ai/brain/task/penguin/PenguinLayEggTask.class"
            );
            case "nat" -> Set.of(
                "com/crispytwig/naturalist/world/entity/animal/bear/Bear$BearHarvestFoodGoal.class",
                "com/crispytwig/naturalist/world/entity/animal/elephant/Elephant.class",
                "com/crispytwig/naturalist/world/level/block/GlowGoopBlock.class",
                "com/crispytwig/naturalist/world/entity/animal/hippo/Hippo.class",
                "com/crispytwig/naturalist/world/entity/animal/snake/Snake.class",
                "com/crispytwig/naturalist/world/entity/animal/snail/Snail.class",
                "com/crispytwig/naturalist/world/entity/animal/vulture/Vulture$VultureSearchForFoodGoal.class"
            );
            case "es" -> Set.of(
                "cn/leolezury/eternalstarlight/common/block/entity/AlloyFurnaceBlockEntity.class",
                "cn/leolezury/eternalstarlight/common/block/entity/AlloyFurnaceBlockEntity$1.class",
                "cn/leolezury/eternalstarlight/common/block/entity/CrystalbornCatalystBlockEntity.class",
                "cn/leolezury/eternalstarlight/common/block/entity/FlareSpawner.class",
                "cn/leolezury/eternalstarlight/common/block/entity/StarfireBirdNestBlockEntity$Occupant.class",
                "cn/leolezury/eternalstarlight/common/client/renderer/blockentity/EclipseCoreRenderer.class",
                "cn/leolezury/eternalstarlight/common/entity/living/boss/gatekeeper/TheGatekeeper.class",
                "cn/leolezury/eternalstarlight/common/network/CloseGatekeeperGuiPacket.class",
                "cn/leolezury/eternalstarlight/common/network/UpdateBookProgressionPacket.class",
                "cn/leolezury/eternalstarlight/common/mixin/ProjectileWeaponItemMixin.class",
                "cn/leolezury/eternalstarlight/common/item/armor/UnrealiumArmorItem.class",
                "cn/leolezury/eternalstarlight/common/entity/living/animal/CrystallizedMoth.class",
                "cn/leolezury/eternalstarlight/common/entity/living/animal/CrystallizedMoth$MothMoveControl.class",
                "cn/leolezury/eternalstarlight/common/entity/living/animal/ShimmerLacewing$LacewingMoveControl.class",
                "cn/leolezury/eternalstarlight/common/entity/living/boss/golem/StarlightGolemSmashPhase.class",
                "cn/leolezury/eternalstarlight/common/network/SimpleActionPacket.class",
                "cn/leolezury/eternalstarlight/common/client/gui/screen/BookScreen.class"
            );
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String kind = args[1]; // iaf | mm | ff | nat | es
        Path jarPath = Path.of(args[2]);
        Set<String> targets = targetsFor(kind);
        if ("check".equals(mode)) {
            int unpatched = 0;
            try (ZipFile zf = new ZipFile(jarPath.toFile())) {
                for (String t : new TreeSet<>(targets)) {
                    ZipEntry ze = zf.getEntry(t);
                    if (ze == null) {
                        System.err.println("MISSING " + t);
                        System.exit(2);
                    }
                    byte[] data = zf.getInputStream(ze).readAllBytes();
                    if (transformEntry(kind, t, data) != null) {
                        System.out.println("UNPATCHED " + t);
                        unpatched++;
                    }
                }
            }
            System.out.println("CHECK " + kind + " " + jarPath.getFileName() + ": unpatched=" + unpatched);
            System.exit(unpatched == 0 ? 0 : 1);
        } else if ("apply".equals(mode)) {
            Path tmp = Files.createTempFile(jarPath.getParent(), ".s30_", ".jar");
            int patched = 0;
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                List<? extends ZipEntry> entries = Collections.list(zf.entries());
                for (ZipEntry ze : entries) {
                    byte[] data;
                    try (InputStream is = zf.getInputStream(ze)) {
                        data = is.readAllBytes();
                    }
                    String name = ze.getName();
                    if (targets.contains(name)) {
                        byte[] rep = transformEntry(kind, name, data);
                        if (rep != null) {
                            data = rep;
                            patched++;
                        }
                    }
                    ZipEntry out = new ZipEntry(name);
                    out.setTime(ze.getTime());
                    if (ze.getMethod() == ZipEntry.STORED || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"))) {
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(out);
                    zos.write(data);
                    zos.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("APPLY " + kind + " " + jarPath.getFileName() + ": patched=" + patched);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }
}
"""


def compile_patcher(work_dir: Path) -> tuple[str, str]:
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = find_asm_classpath()
    src = work_dir / "Slice30Patcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", cp, str(src)], check=True)
    return java, f"{work_dir}{os.pathsep}{cp}"


def check_jar_integrity(jar: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar) as z:
        names = z.namelist()
        dups = len(names) - len(set(names))
        tz = z.testzip()
        bad_jij: list[str] = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as z2:
                        if z2.testzip() is not None:
                            bad_jij.append(n)
                except Exception as exc:
                    bad_jij.append(f"{n}:{exc}")
    return tz, dups, bad_jij


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(java: str, cp: str, kind: str, jar: Path, tmp: Path) -> bool:
    c1 = tmp / f"{kind}_1.jar"
    c2 = tmp / f"{kind}_2.jar"
    c1.write_bytes(jar.read_bytes())
    c2.write_bytes(jar.read_bytes())
    neg_rc = subprocess.run([java, "-cp", cp, "Slice30Patcher", "check", kind, str(c1)]).returncode
    neg_ok = (neg_rc == 1)
    subprocess.run([java, "-cp", cp, "Slice30Patcher", "apply", kind, str(c1)], check=True)
    h1 = sha256(c1)
    chk_rc = subprocess.run([java, "-cp", cp, "Slice30Patcher", "check", kind, str(c1)]).returncode
    subprocess.run([java, "-cp", cp, "Slice30Patcher", "apply", kind, str(c1)], check=True)
    h1_idem = sha256(c1)
    idem_ok = (h1 == h1_idem and chk_rc == 0)
    subprocess.run([java, "-cp", cp, "Slice30Patcher", "apply", kind, str(c2)], check=True)
    det_ok = (sha256(c2) == h1)
    tz, dups, bad_jij = check_jar_integrity(c1)
    print(f"SELF-TEST {kind}: IDEM={idem_ok} DET={det_ok} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
    return idem_ok and det_ok and neg_ok and tz is None and dups == 0 and not bad_jij


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--iaf-jar", type=Path, help="Path to IceAndFire-Suite-26.4.jar")
    ap.add_argument("--mm-jar", type=Path, help="Path to mowziesmobs-26.4-1.8.2.jar")
    ap.add_argument("--ff-jar", type=Path, help="Path to friendsandfoes-neoforge-5.0.7+mc26.4.jar")
    ap.add_argument("--nat-jar", type=Path, help="Path to naturalist-neoforge-26.4-2.0.7.jar")
    ap.add_argument("--es-jar", type=Path, help="Path to eternalstarlight-26.4.jar")
    ap.add_argument("mods_dir", nargs="?", type=Path, help="Optional mods dir containing target JARs")
    args = ap.parse_args()

    def pick(explicit: Path | None, name: str) -> Path | None:
        return explicit or (args.mods_dir / name if args.mods_dir else None)

    mapping = [
        ("iaf", pick(args.iaf_jar, "IceAndFire-Suite-26.4.jar")),
        ("mm", pick(args.mm_jar, "mowziesmobs-26.4-1.8.2.jar")),
        ("ff", pick(args.ff_jar, "friendsandfoes-neoforge-5.0.7+mc26.4.jar")),
        ("nat", pick(args.nat_jar, "naturalist-neoforge-26.4-2.0.7.jar")),
        ("es", pick(args.es_jar, "eternalstarlight-26.4.jar")),
    ]
    targets = [(k, p) for k, p in mapping if p and p.exists()]
    if not targets:
        print("ERROR: no target JARs found", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="s30_patch_") as td:
        tmp = Path(td)
        java, cp = compile_patcher(tmp)
        if args.self_test:
            ok = all(run_self_test(java, cp, k, j, tmp) for k, j in targets)
            return 0 if ok else 1
        cmd = "check" if args.check else "apply"
        rc = 0
        for k, j in targets:
            r = subprocess.run([java, "-cp", cp, "Slice30Patcher", cmd, k, str(j)])
            if r.returncode != 0:
                rc = r.returncode
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
