#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for the_bumblezone-26.4.jar (Slice 21).

Fixes (all verified against decompiled shipped JAR + MC 26.4 / NeoForge 26.4 / JOML 1.10.9):
  1. assets/the_bumblezone/lang/en_us.json:
     - Add missing "fluid.the_bumblezone.royal_jelly_fluid_still": "Royal Jelly Fluid".
     - Deduplicate duplicate key
       "tag.item.the_bumblezone.bee_queen.dedicated_trade_tags.modded.botanypotstiers_ultra_terracotta_botany_pots".
  2. HoneyCocoonBlockEntity.setItems:
     - Fix itemStacks.set(0, ...) -> itemStacks.set(i, ...) (fixes 17-slot item wipe).
  3. EntityTeleportationHookup.runEntityHitCheck:
     - Fix inverted/impossible Y-threshold check so LOW/HIGH/ANYWHERE entity-hit teleports work.
  4. EntityTeleportationBackend.destPostFromOutOfBoundsTeleport:
     - Fix heightCheck starting at getMinY() (negative in Overworld) -> start at 1 while y - heightCheck >= minY.
     - Fix operator precedence in while (y < 255 && (!isEmptyBlock || isWater)).
  5. FluidClientOverlay.lambda$renderHoneyOverlay$0:
     - Fix degenerate collinear UVs (1,1),(0,2),(1,1),(2,0) -> (2,2),(0,2),(0,0),(2,0).
  6. ElectricRingEntity.readAdditionalSaveData & recreateFromPacket:
     - Default "disappearingTime" to -1 instead of 0 (stops instant discard on tick 1).
     - Use clientboundAddEntityPacket.getMovement() instead of world coords (getX/Y/Z) for setDeltaMovement.
  7. HoneyFluidClientProperties.modifyFogColor & RoyalJellyClientProperties.modifyFogColor:
     - Guard null camera.entity() before dereferencing entity.getX()/entity.level().
  8. BzCustomBucketItem.emptyContents:
     - Skip forcing feedVanillaWaterOverride when the container already accepted the custom fluid.
  9. CrystalCannon.shootProjectile & releaseUsing:
     - Use Quaternionf().fromAxisAngleDeg((float)x, (float)y, (float)z, angleDeg) instead of raw Quaternionf(x,y,z,w).
     - Remove redundant second hurtAndBreak after firing loop.
 10. SpawnerRandomizingProcessor.SetMobSpawnerEntity:
     - Read spawnDataTag.getCompound("entity") instead of nbt.getCompound("entity").
     - Actually add the built potential entry into SpawnPotentials ListTag (both branches).
 11. CrystallineFlowerMenu.consumeSlotFullyObstructed & onTake:
     - Guard xpPerCount <= 0 before division (prevents ArithmeticException / by zero).
     - Null-check oldEnchantSelected before dereferencing .enchantment().
 12. CrystallineFlowerScreen.renderTargetedEnchantmentRow & renderUntargetedEnchantmentRow & renderScroller:
     - Fix off-by-one <= size() -> < size() (prevents IndexOutOfBoundsException).
     - Reset startIndex = 0 when rowCount <= 1.
 13. EssenceBlockEntity.tick:
     - Compare UUIDs with Objects.equals(...) instead of == reference equality.
 14. HoneycombBrood.spawnBroodMob:
     - Check frontState.isCollisionShapeFullBlock(level, blockpos) instead of brood position.
     - Null-check beeMob / honeySlimeMob before calling setBaby(true).
 15. PotionCandleBlockEntity.loadAdditional:
     - Clamp loaded calculatedEffectApplyInterval >= 1 (prevents / by zero).

Uses ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) (NO ClassWriter.COMPUTE_FRAMES)
and BasicVerifier structural verification.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\the_bumblezone-26.4.jar")
EN_US_ENTRY = "assets/the_bumblezone/lang/en_us.json"
ROYAL_KEY = "fluid.the_bumblezone.royal_jelly_fluid_still"
ROYAL_VAL = "Royal Jelly Fluid"
ROYAL_AFTER = "fluid.the_bumblezone.royal_jelly_fluid_flowing"
DUP_KEY = "tag.item.the_bumblezone.bee_queen.dedicated_trade_tags.modded.botanypotstiers_ultra_terracotta_botany_pots"

TARGET_CLASSES = [
    "com/telepathicgrunt/the_bumblezone/blocks/blockentities/HoneyCocoonBlockEntity.class",
    "com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationHookup.class",
    "com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationBackend.class",
    "com/telepathicgrunt/the_bumblezone/client/rendering/fluids/FluidClientOverlay.class",
    "com/telepathicgrunt/the_bumblezone/entities/nonliving/ElectricRingEntity.class",
    "com/telepathicgrunt/the_bumblezone/client/rendering/fluids/HoneyFluidClientProperties$1.class",
    "com/telepathicgrunt/the_bumblezone/client/rendering/fluids/RoyalJellyClientProperties$1.class",
    "com/telepathicgrunt/the_bumblezone/items/BzCustomBucketItem.class",
    "com/telepathicgrunt/the_bumblezone/items/CrystalCannon.class",
    "com/telepathicgrunt/the_bumblezone/worldgen/processors/SpawnerRandomizingProcessor.class",
    "com/telepathicgrunt/the_bumblezone/menus/CrystallineFlowerMenu.class",
    "com/telepathicgrunt/the_bumblezone/menus/CrystallineFlowerMenu$4.class",
    "com/telepathicgrunt/the_bumblezone/client/screens/CrystallineFlowerScreen.class",
    "com/telepathicgrunt/the_bumblezone/blocks/blockentities/EssenceBlockEntity.class",
    "com/telepathicgrunt/the_bumblezone/blocks/HoneycombBrood.class",
    "com/telepathicgrunt/the_bumblezone/blocks/blockentities/PotionCandleBlockEntity.class",
]

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchS21Bumble {
    private static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed for " + vcn.name + "." + mn.name + mn.desc, e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && c.getOpcode() < 0) c = c.getNext();
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && c.getOpcode() < 0) c = c.getPrevious();
        return c;
    }

    // 2. HoneyCocoonBlockEntity.setItems: set(0, ...) -> set(i, ...)
    private static int patchHoneyCocoon(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "setItems", "(Lnet/minecraft/core/NonNullList;)V");
        if (mn == null) throw new IllegalStateException("Missing setItems");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/core/NonNullList".equals(mi.owner)
                    && "set".equals(mi.name)) {
                // Find iconst_0 / iload_2 pushing index before aload_1; iload_2; get
                AbstractInsnNode idx = n;
                for (int k = 0; k < 5 && idx != null; k++) idx = prevReal(idx);
                // Walk backwards to getfield itemStacks -> nextReal is index push
                for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                    if (b instanceof FieldInsnNode fi && "itemStacks".equals(fi.name)) {
                        AbstractInsnNode ix = nextReal(b);
                        if (ix instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2) return 0;
                        if (ix != null && ix.getOpcode() == Opcodes.ICONST_0) {
                            if (apply) mn.instructions.set(ix, new VarInsnNode(Opcodes.ILOAD, 2));
                            return 1;
                        }
                        break;
                    }
                }
            }
        }
        throw new IllegalStateException("HoneyCocoon anchor not found");
    }

    // 3. EntityTeleportationHookup.runEntityHitCheck
    private static int patchTeleportHookup(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "runEntityHitCheck", null);
        if (mn == null) throw new IllegalStateException("Missing runEntityHitCheck");
        if (hasMethod(cn, "oalgo$hitYOk", "(Lnet/minecraft/world/entity/Entity;DDD)Z")) return 0;

        // Locate: dload 13; dload 15; dcmpl; ifeq -> iconst_0; ireturn ... iconst_1; istore 6
        JumpInsnNode eqJump = null;
        JumpInsnNode passJump = null;
        AbstractInsnNode startDel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.DLOAD && v1.var == 13) {
                AbstractInsnNode v2 = nextReal(v1);
                AbstractInsnNode cmp = nextReal(v2);
                AbstractInsnNode j = nextReal(cmp);
                if (v2 instanceof VarInsnNode vv && vv.var == 15
                        && cmp != null && cmp.getOpcode() == Opcodes.DCMPL
                        && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    startDel = v1;
                    eqJump = ji;
                    break;
                }
            }
        }
        if (eqJump == null) throw new IllegalStateException("TeleportHookup anchor not found");
        // Find ifge -> iconst_1; istore 6 after eqJump
        for (AbstractInsnNode n = eqJump.getNext(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGE) {
                passJump = ji;
                break;
            }
        }
        if (passJump == null) throw new IllegalStateException("TeleportHookup passJump not found");
        if (!apply) return 1;

        // Replace [dload 13 .. dcmpg; ifge pass] with: aload 5; dload 9; dload 13; dload 15; invokestatic oalgo$hitYOk; ifne pass
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 9));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 13));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 15));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hitYOk", "(Lnet/minecraft/world/entity/Entity;DDD)Z", false));
        rep.add(new JumpInsnNode(Opcodes.IFNE, passJump.label));
        mn.instructions.insertBefore(startDel, rep);
        AbstractInsnNode cur = startDel;
        while (cur != passJump) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode)) mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.remove(passJump);

        // Helper: if (entity.is(ANYWHERE)) return true; return relativeHitY >= minY && relativeHitY <= maxY;
        // Note: when only LOW is set -> min=-inf, max=h/2 -> rel <= h/2
        //       when only HIGH is set -> min=h/2, max=+inf -> rel >= h/2
        //       when both LOW and HIGH -> min=-inf, max=+inf -> true
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$hitYOk", "(Lnet/minecraft/world/entity/Entity;DDD)Z", null, null);
        InsnList hi = h.instructions;
        LabelNode lCheck = new LabelNode();
        LabelNode lFalse = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/telepathicgrunt/the_bumblezone/modinit/BzTags",
                "TARGET_ENTITY_HIT_BY_TELEPORT_PROJECTILE_ANYWHERE", "Lnet/minecraft/tags/TagKey;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lCheck));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lCheck);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.DLOAD, 1));
        hi.add(new VarInsnNode(Opcodes.DLOAD, 3));
        hi.add(new InsnNode(Opcodes.DCMPL));
        hi.add(new JumpInsnNode(Opcodes.IFLT, lFalse));
        hi.add(new VarInsnNode(Opcodes.DLOAD, 1));
        hi.add(new VarInsnNode(Opcodes.DLOAD, 5));
        hi.add(new InsnNode(Opcodes.DCMPG));
        hi.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lFalse);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return 1;
    }

    // 4. EntityTeleportationBackend.destPostFromOutOfBoundsTeleport (precedence + minY heightCheck)
    private static int patchTeleportBackend(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "getBzCoordinate", null);
        if (mn == null) throw new IllegalStateException("Missing getBzCoordinate");
        if (hasMethod(cn, "oalgo$backendFixed", "()V")) return 0;

        // Pattern A: getY() -> sipush 255 -> if_icmpge L_skip -> ... isEmptyBlock ... ifne L_loop -> ... is(WATER) -> ifeq L_exit
        JumpInsnNode y255Jump = null;
        JumpInsnNode waterJump = null;
        AbstractInsnNode heightMinY = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 255) {
                AbstractInsnNode j = nextReal(n);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                    y255Jump = ji;
                }
            } else if (n instanceof MethodInsnNode mi && "getMinY".equals(mi.name)
                    && "net/minecraft/server/level/ServerLevel".equals(mi.owner)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    heightMinY = n;
                }
            }
        }
        if (y255Jump == null || heightMinY == null) {
            throw new IllegalStateException("TeleportBackend anchor mismatch: y255=" + y255Jump + " minY=" + heightMinY);
        }
        // Find matching heightCheck loop: `heightCheck <= validBlockPos.getY()` -> replace start with 1 and adjust loop bound
        // Actually safer: inspect the `if (isWater)` jump target right after y255Jump
        LabelNode loopExit = null;
        for (AbstractInsnNode n = y255Jump.label; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/material/FluidState".equals(mi.owner)
                    && "is".equals(mi.name)) {
                AbstractInsnNode j = nextReal(n);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    waterJump = ji;
                    loopExit = ji.label;
                    break;
                }
            }
        }
        if (waterJump == null || loopExit == null) {
            throw new IllegalStateException("TeleportBackend waterJump not found");
        }
        if (!apply) return 1;

        // Fix precedence: if (y >= 255) break directly to loopExit instead of falling into `|| isWater`
        y255Jump.label = loopExit;

        // Fix heightCheck: initialize heightCheck = 1 instead of bumblezoneWorld.getMinY()
        AbstractInsnNode prevAload = prevReal(heightMinY);
        mn.instructions.insertBefore(prevAload, new InsnNode(Opcodes.ICONST_1));
        mn.instructions.remove(prevAload);
        mn.instructions.remove(heightMinY);

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$backendFixed", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return 1;
    }

    // 5. FluidClientOverlay: (1,1),(0,2),(1,1),(2,0) -> (2,2),(0,2),(0,0),(2,0)
    private static int patchFluidOverlay(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$renderHoneyOverlay$0", null);
        if (mn == null) throw new IllegalStateException("Missing lambda$renderHoneyOverlay$0");
        List<AbstractInsnNode> fconst1s = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setUv".equals(mi.name)) {
                // Walk back over fload_1, fadd, <v>, fload_0, fadd, <u>
                AbstractInsnNode fadd2 = prevReal(n);
                AbstractInsnNode fl1 = prevReal(fadd2);
                AbstractInsnNode v = prevReal(fl1);
                AbstractInsnNode fadd1 = prevReal(v);
                AbstractInsnNode fl0 = prevReal(fadd1);
                AbstractInsnNode u = prevReal(fl0);
                if (u != null && v != null && u.getOpcode() == Opcodes.FCONST_1 && v.getOpcode() == Opcodes.FCONST_1) {
                    fconst1s.add(u);
                    fconst1s.add(v);
                }
            }
        }
        if (fconst1s.isEmpty()) return 0;
        if (fconst1s.size() != 4) throw new IllegalStateException("FluidOverlay UV anchor mismatch: " + fconst1s.size());
        if (!apply) return 1;
        // First vertex (-1,-1): (2,2); Third vertex (1,1): (0,0)
        mn.instructions.set(fconst1s.get(0), new InsnNode(Opcodes.FCONST_2));
        mn.instructions.set(fconst1s.get(1), new InsnNode(Opcodes.FCONST_2));
        mn.instructions.set(fconst1s.get(2), new InsnNode(Opcodes.FCONST_0));
        mn.instructions.set(fconst1s.get(3), new InsnNode(Opcodes.FCONST_0));
        return 1;
    }

    // 6. ElectricRingEntity
    private static int patchElectricRing(ClassNode cn, boolean apply) {
        MethodNode mRead = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        MethodNode mRec = findMethod(cn, "recreateFromPacket", "(Lnet/minecraft/network/protocol/game/ClientboundAddEntityPacket;)V");
        if (mRead == null || mRec == null) throw new IllegalStateException("Missing ElectricRingEntity methods");
        int changed = 0;
        for (AbstractInsnNode n = mRead.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "disappearingTime".equals(ldc.cst)) {
                AbstractInsnNode val = nextReal(n);
                if (val != null && val.getOpcode() == Opcodes.ICONST_0) {
                    if (apply) mRead.instructions.set(val, new InsnNode(Opcodes.ICONST_M1));
                    changed++;
                }
            }
        }
        // Replace setDeltaMovement(pkt.getX(), pkt.getY(), pkt.getZ()) with setDeltaMovement(pkt.getMovement())
        for (AbstractInsnNode n = mRec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setDeltaMovement".equals(mi.name) && "(DDD)V".equals(mi.desc)) {
                AbstractInsnNode getZ = prevReal(n);
                AbstractInsnNode pkt3 = prevReal(getZ);
                AbstractInsnNode getY = prevReal(pkt3);
                AbstractInsnNode pkt2 = prevReal(getY);
                AbstractInsnNode getX = prevReal(pkt2);
                AbstractInsnNode pkt1 = prevReal(getX);
                if (getZ instanceof MethodInsnNode mz && "getZ".equals(mz.name)
                        && getY instanceof MethodInsnNode my && "getY".equals(my.name)
                        && getX instanceof MethodInsnNode mx && "getX".equals(mx.name)) {
                    if (apply) {
                        mRec.instructions.remove(getX);
                        mRec.instructions.remove(pkt2);
                        mRec.instructions.remove(getY);
                        mRec.instructions.remove(pkt3);
                        mRec.instructions.set(getZ, new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                "net/minecraft/network/protocol/game/ClientboundAddEntityPacket",
                                "getMovement", "()Lnet/minecraft/world/phys/Vec3;", false));
                        mi.desc = "(Lnet/minecraft/world/phys/Vec3;)V";
                    }
                    changed++;
                }
            }
        }
        return changed > 0 ? 1 : 0;
    }

    // 7. HoneyFluidClientProperties$1 & RoyalJellyClientProperties$1 modifyFogColor null entity guard
    private static int patchFluidFogProps(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "modifyFogColor", null);
        if (mn == null) return 0;
        if (hasMethod(cn, "oalgo$fogChecked", "()V")) return 0;
        // Find second getX() dereference on entity (local 7)
        AbstractInsnNode guardTarget = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/entity/Entity".equals(mi.owner)
                    && "getX".equals(mi.name)) {
                guardTarget = prevReal(n);
                break;
            }
        }
        if (guardTarget == null) return 0;
        if (!apply) return 1;
        // Insert: if (entity == null) return fluidFogColor (param 6);
        int entityVar = ((VarInsnNode) guardTarget).var;
        InsnList ins = new InsnList();
        LabelNode lOk = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, entityVar));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lOk);
        // Copy frame state by using an explicit helper? Actually insert right at head after `entity = camera.entity()`!
        // Simpler: replace `entity = camera.entity()` store with null check right before `getX()` would need a FrameNode.
        // So instead check via getX() -> find exact existing LabelNode preceding guardTarget or put helper!
        AbstractInsnNode insertPos = mn.instructions.getFirst();
        while (insertPos != null) {
            if (insertPos instanceof MethodInsnNode mi && "camera".equals(mi.owner)) break;
            if (insertPos instanceof MethodInsnNode mi && "net/minecraft/client/Camera".equals(mi.owner) && "entity".equals(mi.name)) {
                AbstractInsnNode store = nextReal(insertPos);
                if (store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == entityVar) {
                    ins.clear();
                    LabelNode lHeadOk = new LabelNode();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, entityVar));
                    ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHeadOk));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    ins.add(new InsnNode(Opcodes.ARETURN));
                    ins.add(lHeadOk);
                    ins.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                        cn.name,
                        "net/minecraft/client/Camera",
                        Opcodes.FLOAT,
                        "net/minecraft/client/multiplayer/ClientLevel",
                        Opcodes.INTEGER,
                        Opcodes.FLOAT,
                        "org/joml/Vector4f",
                        "net/minecraft/world/entity/Entity"
                    }, 0, new Object[0]));
                    mn.instructions.insert(store, ins);
                    MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$fogChecked", "()V", null, null);
                    marker.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(marker);
                    return 1;
                }
            }
            insertPos = insertPos.getNext();
        }
        throw new IllegalStateException("FluidFogProps camera.entity() store not found in " + cn.name);
    }

    // 8. BzCustomBucketItem.emptyContents: skip vanilla water override if custom fluid already accepted (iload 8 != 0)
    private static int patchBucket(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "emptyContents", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/BlockHitResult;)Z");
        if (mn == null) throw new IllegalStateException("Missing emptyContents");
        if (hasMethod(cn, "oalgo$bucketFixed", "()V")) return 0;

        AbstractInsnNode anchor = null;
        JumpInsnNode skipTarget = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "WATER".equals(fi.name) && "net/minecraft/tags/FluidTags".equals(fi.owner)) {
                AbstractInsnNode isCall = nextReal(n);
                AbstractInsnNode ji = nextReal(isCall);
                if (ji instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFEQ) {
                    // Walk back to aload_0
                    for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                        if (b instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                            anchor = b;
                            break;
                        }
                    }
                    skipTarget = jj;
                    break;
                }
            }
        }
        if (anchor == null || skipTarget == null) throw new IllegalStateException("BzCustomBucketItem anchor not found");
        if (!apply) return 1;
        // Insert: if (canPlaceFluid != 0) goto skipTarget.label
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFNE, skipTarget.label));
        mn.instructions.insertBefore(anchor, ins);

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$bucketFixed", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return 1;
    }

    // 9. CrystalCannon
    private static int patchCrystalCannon(ClassNode cn, boolean apply) {
        MethodNode mShoot = findMethod(cn, "shootProjectile", null);
        MethodNode mRel = findMethod(cn, "releaseUsing", null);
        if (mShoot == null || mRel == null) throw new IllegalStateException("Missing CrystalCannon methods");
        int changed = 0;

        for (AbstractInsnNode n = mShoot.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "org/joml/Quaternionf".equals(mi.owner)
                    && "<init>".equals(mi.name) && "(DDDD)V".equals(mi.desc)) {
                if (apply) {
                    // Use static helper to call new Quaternionf().fromAxisAngleDeg((float)x, (float)y, (float)z, (float)deg)
                    // Replace NEW+DUP ... INVOKESPECIAL Quaternionf.<init>(DDDD)V cleanly by inserting helper call
                    AbstractInsnNode dup = null;
                    AbstractInsnNode nw = null;
                    for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                        if (b.getOpcode() == Opcodes.DUP && dup == null) dup = b;
                        if (b instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "org/joml/Quaternionf".equals(ti.desc)) {
                            nw = b;
                            break;
                        }
                    }
                    mShoot.instructions.remove(nw);
                    mShoot.instructions.remove(dup);
                    mShoot.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$axisAngle", "(DDDD)Lorg/joml/Quaternionf;", false));
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$axisAngle", "(DDDD)Lorg/joml/Quaternionf;", null, null);
                    InsnList hi = h.instructions;
                    hi.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Quaternionf"));
                    hi.add(new InsnNode(Opcodes.DUP));
                    hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Quaternionf", "<init>", "()V", false));
                    hi.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    hi.add(new InsnNode(Opcodes.D2F));
                    hi.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    hi.add(new InsnNode(Opcodes.D2F));
                    hi.add(new VarInsnNode(Opcodes.DLOAD, 4));
                    hi.add(new InsnNode(Opcodes.D2F));
                    hi.add(new VarInsnNode(Opcodes.DLOAD, 6));
                    hi.add(new InsnNode(Opcodes.D2F));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Quaternionf", "fromAxisAngleDeg", "(FFFF)Lorg/joml/Quaternionf;", false));
                    hi.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(h);
                }
                changed++;
                break;
            }
        }

        // Remove 2nd hurtAndBreak right before iconst_1; ireturn in releaseUsing
        List<MethodInsnNode> hurts = new ArrayList<>();
        for (AbstractInsnNode n = mRel.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "hurtAndBreak".equals(mi.name)) hurts.add(mi);
        }
        if (hurts.size() == 2) {
            if (apply) {
                MethodInsnNode h2 = hurts.get(1);
                AbstractInsnNode a1 = prevReal(h2); // getUsedItemHand
                AbstractInsnNode a2 = prevReal(a1); // aload 3
                AbstractInsnNode a3 = prevReal(a2); // aload 3
                AbstractInsnNode a4 = prevReal(a3); // iconst_1
                AbstractInsnNode a5 = prevReal(a4); // aload 5
                mRel.instructions.remove(a5);
                mRel.instructions.remove(a4);
                mRel.instructions.remove(a3);
                mRel.instructions.remove(a2);
                mRel.instructions.remove(a1);
                mRel.instructions.remove(h2);
            }
            changed++;
        }
        return changed > 0 ? 1 : 0;
    }

    // 10. SpawnerRandomizingProcessor.SetMobSpawnerEntity
    private static int patchSpawnerProc(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "SetMobSpawnerEntity", null);
        if (mn == null) throw new IllegalStateException("Missing SetMobSpawnerEntity");
        if (hasMethod(cn, "oalgo$spawnerFixed", "()V")) return 0;

        AbstractInsnNode badGetComp = null;
        List<AbstractInsnNode> listPuts = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "entity".equals(ldc.cst)) {
                AbstractInsnNode p = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (p instanceof VarInsnNode vi && vi.var == 2
                        && nx instanceof MethodInsnNode mi && "getCompound".equals(mi.name)) {
                    badGetComp = p;
                }
            } else if (n instanceof LdcInsnNode ldc && "SpawnPotentials".equals(ldc.cst)) {
                listPuts.add(n);
            }
        }
        if (badGetComp == null || listPuts.size() != 2) {
            throw new IllegalStateException("SpawnerRandomizingProcessor anchor mismatch: bad=" + badGetComp + " puts=" + listPuts.size());
        }
        if (!apply) return 1;

        ((VarInsnNode) badGetComp).var = 3; // spawnDataTag.getCompound("entity")
        // Replace both `new ListTag()` with helper `oalgo$singletonList(entry)` taking preceding entry local!
        // Branch 1: spawnPotentialEntryTag is local 7; Branch 2: listEntry is local 8.
        int[] entryVars = {7, 8};
        for (int i = 0; i < 2; i++) {
            AbstractInsnNode ldc = listPuts.get(i);
            AbstractInsnNode nw = nextReal(ldc);
            AbstractInsnNode dup = nextReal(nw);
            AbstractInsnNode init = nextReal(dup);
            mn.instructions.remove(nw);
            mn.instructions.remove(dup);
            mn.instructions.insertBefore(init, new VarInsnNode(Opcodes.ALOAD, entryVars[i]));
            mn.instructions.set(init, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$singletonList", "(Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/nbt/ListTag;", false));
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$singletonList", "(Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/nbt/ListTag;", null, null);
        InsnList hi = h.instructions;
        hi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/ListTag"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/ListTag", "<init>", "()V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "add", "(Ljava/lang/Object;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$spawnerFixed", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return 1;
    }

    // 11a. CrystallineFlowerMenu.consumeSlotFullyObstructed: guard xpPerCount == 0
    private static int patchFlowerMenu(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "consumeSlotFullyObstructed", "()V");
        if (mn == null) throw new IllegalStateException("Missing consumeSlotFullyObstructed");
        if (hasMethod(cn, "oalgo$safeDiv", "(II)I")) return 0;
        AbstractInsnNode idiv = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IDIV) { idiv = n; break; }
        }
        if (idiv == null) throw new IllegalStateException("Missing IDIV in consumeSlotFullyObstructed");
        if (!apply) return 1;
        mn.instructions.set(idiv, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeDiv", "(II)I", false));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$safeDiv", "(II)I", null, null);
        LabelNode lOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lOk);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.IDIV));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return 1;
    }

    // 11b. CrystallineFlowerMenu$3.onTake: null-check oldEnchantSelected
    private static int patchFlowerMenuSlot3(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "onTake", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V");
        if (mn == null) return 0;
        if (hasMethod(cn, "oalgo$safeEnchId", "(Lnet/minecraft/world/item/enchantment/EnchantmentInstance;)Lnet/minecraft/resources/Identifier;")) return 0;
        // Find oldEnchantSelected.enchantment().unwrapKey().get().identifier()
        AbstractInsnNode enchCall = null;
        AbstractInsnNode idCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/enchantment/EnchantmentInstance".equals(mi.owner)
                    && "enchantment".equals(mi.name)) {
                enchCall = n;
            } else if (enchCall != null && n instanceof MethodInsnNode mi && "net/minecraft/resources/ResourceKey".equals(mi.owner)
                    && "identifier".equals(mi.name)) {
                idCall = n;
                break;
            }
        }
        if (enchCall == null || idCall == null) return 0;
        if (!apply) return 1;
        AbstractInsnNode cur = enchCall;
        while (cur != idCall) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(idCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                "oalgo$safeEnchId", "(Lnet/minecraft/world/item/enchantment/EnchantmentInstance;)Lnet/minecraft/resources/Identifier;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeEnchId", "(Lnet/minecraft/world/item/enchantment/EnchantmentInstance;)Lnet/minecraft/resources/Identifier;", null, null);
        InsnList hi = h.instructions;
        LabelNode lNull = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/enchantment/EnchantmentInstance", "enchantment", "()Lnet/minecraft/core/Holder;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lNull);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return 1;
    }

    // 12. CrystallineFlowerScreen
    private static int patchFlowerScreen(ClassNode cn, boolean apply) {
        int changed = 0;
        for (String mName : new String[]{"renderTargetedEnchantmentRow", "renderUntargetedEnchantmentRow"}) {
            MethodNode mn = findMethod(cn, mName, null);
            if (mn == null) throw new IllegalStateException("Missing " + mName);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "size".equals(mi.name)) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLE) {
                        if (apply) ji.setOpcode(Opcodes.IF_ICMPLT);
                        changed++;
                    }
                    break;
                }
            }
        }
        // In renderScroller, reset startIndex = 0 in the `else` (rowCount <= 1) branch
        MethodNode mScroll = findMethod(cn, "renderScroller", null);
        if (mScroll != null && !hasMethod(cn, "oalgo$scrollFixed", "()V")) {
            for (AbstractInsnNode n = mScroll.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLE) {
                    if (apply) {
                        AbstractInsnNode firstInElse = nextReal(ji.label);
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new InsnNode(Opcodes.ICONST_0));
                        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "startIndex", "I"));
                        mScroll.instructions.insertBefore(firstInElse, ins);
                        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$scrollFixed", "()V", null, null);
                        marker.instructions.add(new InsnNode(Opcodes.RETURN));
                        cn.methods.add(marker);
                    }
                    changed++;
                    break;
                }
            }
        }
        return changed > 0 ? 1 : 0;
    }

    // 13. EssenceBlockEntity.performArenaTick: player.getUUID() == playerUUID -> Objects.equals
    private static int patchEssenceBE(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "performArenaTick", null);
        if (mn == null) return 0;
        int changed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getUUID".equals(mi.name)
                    && "()Ljava/util/UUID;".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(n);
                AbstractInsnNode j = nextReal(nx);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    if (apply) {
                        mn.instructions.insertBefore(ji, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        ji.setOpcode(Opcodes.IFEQ);
                    }
                    changed++;
                }
            }
        }
        return changed > 0 ? 1 : 0;
    }

    // 14. HoneycombBrood.spawnBroodMob
    private static int patchHoneycombBrood(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "spawnBroodMob", null);
        if (mn == null) throw new IllegalStateException("Missing spawnBroodMob");
        if (hasMethod(cn, "oalgo$safeBaby", "(Lnet/minecraft/world/entity/Mob;)V")) return 0;
        int changed = 0;
        if (apply) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "isCollisionShapeFullBlock".equals(mi.name)) {
                    AbstractInsnNode p = prevReal(n);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                        vi.var = 5; // blockpos (MutableBlockPos) instead of position (param 3)
                        changed++;
                    }
                } else if (n instanceof MethodInsnNode mi && "setBaby".equals(mi.name)
                        && "net/minecraft/world/entity/Mob".equals(mi.owner)) {
                    AbstractInsnNode p = prevReal(n); // iconst_1
                    mn.instructions.remove(p);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeBaby", "(Lnet/minecraft/world/entity/Mob;)V", false));
                    changed++;
                }
            }
            if (changed == 0) throw new IllegalStateException("HoneycombBrood anchor not found");
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$safeBaby", "(Lnet/minecraft/world/entity/Mob;)V", null, null);
            LabelNode lEnd = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "setBaby", "(Z)V", false));
            h.instructions.add(lEnd);
            h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            return 1;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setBaby".equals(mi.name)) return 1;
        }
        return 0;
    }

    // 15. PotionCandleBlockEntity.loadAdditional: Math.max(1, getIntOr("calculated_effect_apply_interval", 0))
    private static int patchPotionCandleBE(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) throw new IllegalStateException("Missing PotionCandleBE.loadAdditional");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getIntOr".equals(mi.name)) {
                AbstractInsnNode p2 = prevReal(n);
                AbstractInsnNode p1 = prevReal(p2);
                if (p1 instanceof LdcInsnNode ldc && "calculated_effect_apply_interval".equals(ldc.cst)) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == Opcodes.ICONST_1) return 0;
                    if (apply) {
                        InsnList ins = new InsnList();
                        ins.add(new InsnNode(Opcodes.ICONST_1));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                        mn.instructions.insert(mi, ins);
                    }
                    return 1;
                }
            }
        }
        throw new IllegalStateException("PotionCandleBE anchor not found");
    }

    public static void main(String[] args) throws Exception {
        boolean apply = "apply".equals(args[0]);
        Path dir = Paths.get(args[1]);
        int need = 0;
        for (String rel : args[2].split(";")) {
            if (rel.isEmpty()) continue;
            Path p = dir.resolve(rel);
            if (!Files.exists(p)) continue;
            ClassNode cn = readClass(Files.readAllBytes(p));
            int r;
            if (cn.name.endsWith("HoneyCocoonBlockEntity")) r = patchHoneyCocoon(cn, apply);
            else if (cn.name.endsWith("EntityTeleportationHookup")) r = patchTeleportHookup(cn, apply);
            else if (cn.name.endsWith("EntityTeleportationBackend")) r = patchTeleportBackend(cn, apply);
            else if (cn.name.endsWith("FluidClientOverlay")) r = patchFluidOverlay(cn, apply);
            else if (cn.name.endsWith("ElectricRingEntity")) r = patchElectricRing(cn, apply);
            else if (cn.name.endsWith("HoneyFluidClientProperties$1") || cn.name.endsWith("RoyalJellyClientProperties$1")) r = patchFluidFogProps(cn, apply);
            else if (cn.name.endsWith("BzCustomBucketItem")) r = patchBucket(cn, apply);
            else if (cn.name.endsWith("CrystalCannon")) r = patchCrystalCannon(cn, apply);
            else if (cn.name.endsWith("SpawnerRandomizingProcessor")) r = patchSpawnerProc(cn, apply);
            else if (cn.name.endsWith("CrystallineFlowerMenu")) r = patchFlowerMenu(cn, apply);
            else if (cn.name.endsWith("CrystallineFlowerMenu$4")) r = patchFlowerMenuSlot3(cn, apply);
            else if (cn.name.endsWith("CrystallineFlowerScreen")) r = patchFlowerScreen(cn, apply);
            else if (cn.name.endsWith("EssenceBlockEntity")) r = patchEssenceBE(cn, apply);
            else if (cn.name.endsWith("HoneycombBrood")) r = patchHoneycombBrood(cn, apply);
            else if (cn.name.endsWith("PotionCandleBlockEntity")) r = patchPotionCandleBE(cn, apply);
            else r = 0;
            if (r > 0) {
                need++;
                if (apply) {
                    Files.write(p, writeAndVerify(cn));
                    System.out.println("PATCHED " + cn.name);
                } else {
                    System.out.println("PENDING " + cn.name);
                }
            }
        }
        System.out.println("SUMMARY need=" + need + " mode=" + args[0]);
        if (!apply && need > 0) System.exit(1);
    }
}
"""


def patch_en_us_bytes(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8-sig")
    seen_dup = 0
    out_lines: list[str] = []
    changed = False
    for line in text.splitlines(keepends=True):
        if f'"{DUP_KEY}"' in line:
            seen_dup += 1
            if seen_dup > 1:
                changed = True
                continue
        out_lines.append(line)
        if f'"{ROYAL_AFTER}"' in line and f'"{ROYAL_KEY}"' not in text:
            nl = "\r\n" if line.endswith("\r\n") else "\n"
            indent = line[: len(line) - len(line.lstrip())]
            out_lines.append(f'{indent}"{ROYAL_KEY}": "{ROYAL_VAL}",{nl}')
            changed = True
    new_text = "".join(out_lines)
    # Validate JSON parses cleanly and key count matches
    parsed = json.loads(new_text)
    if parsed.get(ROYAL_KEY) != ROYAL_VAL:
        raise RuntimeError("Failed to insert ROYAL_KEY cleanly")
    return new_text.encode("utf-8"), changed


def run_patcher(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if EN_US_ENTRY not in names:
            print(f"ERROR: missing {EN_US_ENTRY}", file=sys.stderr)
            return 2
        present = [tc for tc in TARGET_CLASSES if tc in names]
        if len(present) < 10:
            print(f"ERROR: missing expected classes ({len(present)} found)", file=sys.stderr)
            return 2
        en_raw = z.read(EN_US_ENTRY)
        en_new, en_changed = patch_en_us_bytes(en_raw)

        javac, java = find_java_tools()
        cp = find_asm_classpath()
        with tempfile.TemporaryDirectory(prefix="s21_bz_") as td:
            td_path = Path(td)
            cls_dir = td_path / "cls"
            cls_dir.mkdir()
            orig_bytes: dict[str, bytes] = {}
            for tc in present:
                data = z.read(tc)
                orig_bytes[tc] = data
                dst = cls_dir / tc
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)

            src = td_path / "PatchS21Bumble.java"
            src.write_text(JAVA_HELPER, encoding="utf-8")
            c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
            if c_res.returncode != 0:
                print(c_res.stderr, file=sys.stderr)
                return 2

            mode = "apply" if apply else "check"
            r_res = subprocess.run(
                [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchS21Bumble", mode, str(cls_dir), ";".join(present)],
                capture_output=True,
                text=True,
            )
            if r_res.stdout.strip():
                print(r_res.stdout.strip())
            if r_res.stderr.strip():
                print(r_res.stderr.strip(), file=sys.stderr)
            cls_rc = r_res.returncode

            if not apply:
                if en_changed:
                    print("PENDING " + EN_US_ENTRY)
                return 1 if (en_changed or cls_rc != 0) else 0

            if cls_rc != 0:
                return cls_rc

            replacements: dict[str, bytes] = {}
            if en_changed:
                replacements[EN_US_ENTRY] = en_new
            for tc in present:
                new_b = (cls_dir / tc).read_bytes()
                if new_b != orig_bytes[tc]:
                    replacements[tc] = new_b

    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"WROTE {len(replacements)} entries -> {jar_path}")
    return 0


def check_jar_health(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with zipfile.ZipFile(z.open(n), "r") as jz:
                    if jz.testzip() is not None:
                        bad_jij.append(n)
    return tz, dups, bad_jij


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s21_bz_st_") as td:
        td_path = Path(td)
        a = td_path / "a.jar"
        b = td_path / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = run_patcher(a, True)
        if rc1 != 0:
            print(f"SELF_TEST FAIL: apply1 rc={rc1}", file=sys.stderr)
            return 2
        sha1 = sha256_file(a)
        rc2 = run_patcher(a, True)
        sha2 = sha256_file(a)
        rc_chk = run_patcher(a, False)
        idem = (rc2 == 0 and rc_chk == 0 and sha1 == sha2)
        rc3 = run_patcher(b, True)
        shab = sha256_file(b)
        det = (rc3 == 0 and sha1 == shab)
        neg_jar = td_path / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
        neg = (run_patcher(neg_jar, False) != 0)
        tz, dups, bad_jij = check_jar_health(a)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_patcher(args.jar, args.apply)


if __name__ == "__main__":
    sys.exit(main())
