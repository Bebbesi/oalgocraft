#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for BOMD-Suite-26.4.jar (Wave 3 Slice 16).

Fixes proven bugs in Bosses of Mass Destruction + Cerbons API:
  1. `SimpleParticle` (`cerbons_api`):
     - `getLayer()` returns `SingleQuadParticle$Layer.OPAQUE_TERRAIN` (`LOCATION_BLOCKS`,
       translucent=false) instead of `TRANSLUCENT` (`LOCATION_PARTICLES`), causing all 29 BOMD
       particles to sample random block-atlas regions without translucency.
     - `extract(...)` sets `oRoll`/`roll` from degree values (`rotationOverride`) while MC 26.4
       `SingleQuadParticle.extract` passes them to `Quaternionf.rotateZ` (radians). Scales by
       `Mth.DEG_TO_RAD` (`0.017453292F`).
  2. `MonolithBlock`:
     - `mirror(...)` calls `.cycle(DoorBlock.HINGE)` on a block without `HINGE`, throwing
       `IllegalArgumentException` whenever mirrored. Removes `.cycle(DoorBlock.HINGE)`.
     - `getStateForPlacement(...)` hardcodes `y < 255` instead of `ctx.getLevel().getMaxY() - 1`.
  3. `VoidBlossomBlock.canSurvive(...)`:
     - Calls `canSupportCenter(level, pos, Direction.UP)` on self instead of `pos.below()`.
  4. `MultipartEntityInteractionC2SPacket.handle(...)` (`cerbons_api`):
     - Drops untrusted `serverPlayer.setShiftKeyDown(packet.isSneaking)`.
     - Guards `!serverPlayer.isSpectator() && entity instanceof MultipartAwareEntity &&
       serverPlayer.isWithinEntityInteractionRange(entity, 1.0)`.
     - Routes `INTERACT` to `((MultipartAwareEntity)entity).interact(serverPlayer, hand, part)`.
  5. `MultiplayerGameModeMixin` (`cerbons_api`):
     - `attackHook` & `interactHook` null-guard `client.getCameraEntity()` / `client.player` and
       return before sending `MultipartEntityInteractionC2SPacket` when `localPlayerMode == SPECTATOR`.
     - `interactHook` stops unconditionally overwriting `multipartAwareEntity.interact(...)` return
       value with `InteractionResult.PASS`.
  6. `NodeBossBarRenderer.renderBossNodes(...)`:
     - Clamps `steppedPercentage <= 192` and skips second `blit` when `steppedPercentageReverse <= 0`
       (fixes negative `-7` width at full HP).
  7. `EarthdiveSpear.onUseTick(...)`:
     - Inverts `if (tryTeleport(..., eyePos))` to `if (!tryTeleport(..., eyePos))` so feet-height
       particles appear when eye-height fails (matching `releaseUsing`).
  8. `ChargedEnderPearlEntity.isInYDistance(...)`:
     - Fixes `maxY > yBottom || minY < yTop` tautology to `&&`.
  9. `CometProjectile.onImpact(...)`:
     - Moves `this.discard()` outside `if (owner instanceof LivingEntity)` so ownerless comets do
       not leak forever.
 10. `LichActions.lambda$buildAttackGoal$0(...)`:
     - Broadcasts entity event `(byte)4` (`stopAttackAnimation`) instead of `(byte)6` (`volleyAttack`).
 11. `LichParticleHandler`:
     - `lambda$animatedParticleMagicCircle$1`: assigns `off = off.yRot((float)Math.toRadians(deg))`.
     - `lambda$animatedParticleMagicCircle$2`: replaces dead `stream().peek(...)` with `.forEach(...)`.
 12. `GauntletClientEnergyShieldHandler.onSyncedDataUpdated(...)`:
     - Resets `energizedRenderAlpha = 0.0F` only when `data == GauntletEntity.isEnergized` and false.
 13. `ObsidilithEntity.load(...)` / `lambda$load$0(...)`:
     - Clears `this.activePillars` before loading and loops `i + 2 < activePillarsArray.length`
       (fixes duplicate pillars on reload and AIOOBE on malformed NBT).
 14. `VoidBlossomCavernPieceGenerator.replaceBlock(...)`:
     - Moves `ICaveDecorator.onBlockPlaced` loop inside `if (predicate.get())`.
 15. `MathUtils.lineCallback(...)` / `willAABBFit(...)` (`cerbons_api`):
     - Guards `points <= 1` (prevents `1.0 / 0.0` `NaN`/`Infinity`) and clamps `points >= 2` in
       `willAABBFit`.
 16. `CompoundOrientedBox.inflate(...)` (`cerbons_api`):
     - Drops `this.cached` (`null`) instead of passing `this.cached.move(x, y, z)` (un-inflated shape).
 17. `VoidBlossomDropExpDeathTick` & `ClientDeathEffectHandler`:
     - Fixes `.yRot(180.0F)` (radians!) to `.yRot((float)Math.PI)`.

No ClassWriter.COMPUTE_FRAMES is used anywhere: uses ClassReader.EXPAND_FRAMES +
ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes.

Usage:
  python port/tools/patch_swarm_v25_bomd_26_4.py --check [--jar PATH]
  python port/tools/patch_swarm_v25_bomd_26_4.py --apply [--jar PATH]
  python port/tools/patch_swarm_v25_bomd_26_4.py --self-test [--jar PATH]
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

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\BOMD-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/cerbon/cerbons_api/api/general/particle/SimpleParticle.class",
    "com/cerbon/bosses_of_mass_destruction/block/custom/MonolithBlock.class",
    "com/cerbon/bosses_of_mass_destruction/block/custom/VoidBlossomBlock.class",
    "com/cerbon/cerbons_api/packet/custom/MultipartEntityInteractionC2SPacket.class",
    "com/cerbon/cerbons_api/mixin/multipart_entities/client/MultiplayerGameModeMixin.class",
    "com/cerbon/bosses_of_mass_destruction/client/render/NodeBossBarRenderer.class",
    "com/cerbon/bosses_of_mass_destruction/item/custom/EarthdiveSpear.class",
    "com/cerbon/bosses_of_mass_destruction/item/custom/ChargedEnderPearlEntity.class",
    "com/cerbon/bosses_of_mass_destruction/projectile/comet/CometProjectile.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/lich/LichActions.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/lich/LichParticleHandler.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/gauntlet/GauntletClientEnergyShieldHandler.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/obsidilith/ObsidilithEntity.class",
    "com/cerbon/bosses_of_mass_destruction/structure/void_blossom_cavern/VoidBlossomCavernPieceGenerator.class",
    "com/cerbon/cerbons_api/api/static_utilities/MathUtils.class",
    "com/cerbon/cerbons_api/api/multipart_entities/util/CompoundOrientedBox.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/void_blossom/VoidBlossomDropExpDeathTick.class",
    "com/cerbon/bosses_of_mass_destruction/entity/custom/void_blossom/ClientDeathEffectHandler.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchBomdV25 {
    private static final float DEG_TO_RAD = 0.017453292F;
    private static final float PI_F = (float) Math.PI;
    private static final String MULTIPART = "com/cerbon/cerbons_api/api/multipart_entities/entity/MultipartAwareEntity";
    private static final String MGMM = "com/cerbon/cerbons_api/mixin/multipart_entities/client/MultiplayerGameModeMixin";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    private static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String descPrefix) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (descPrefix == null || m.desc.startsWith(descPrefix))) return m;
        }
        throw new IllegalStateException("Missing method " + name + " in " + cn.name);
    }

    private static boolean patchSimpleParticle(ClassNode cn) {
        boolean changed = false;
        MethodNode gl = findMethod(cn, "getLayer", "()");
        for (AbstractInsnNode insn : gl.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "net/minecraft/client/particle/SingleQuadParticle$Layer".equals(fi.owner)) {
                if ("OPAQUE_TERRAIN".equals(fi.name)) {
                    fi.name = "TRANSLUCENT";
                    changed = true;
                } else if (!"TRANSLUCENT".equals(fi.name)) {
                    throw new IllegalStateException("Unexpected Layer field: " + fi.name);
                }
            }
        }
        MethodNode ex = findMethod(cn, "extract", "(Lnet/minecraft/client/renderer/state/level/QuadParticleRenderState;Lnet/minecraft/client/Camera;F)V");
        boolean alreadyScaled = false;
        for (AbstractInsnNode insn : ex.instructions) {
            if (insn instanceof LdcInsnNode li && li.cst instanceof Float f && Math.abs(f - DEG_TO_RAD) < 1e-7f) {
                alreadyScaled = true;
            }
        }
        if (!alreadyScaled) {
            int putCount = 0;
            for (AbstractInsnNode insn : ex.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && ("oRoll".equals(fi.name) || "roll".equals(fi.name))) {
                    InsnList mul = new InsnList();
                    mul.add(new LdcInsnNode(DEG_TO_RAD));
                    mul.add(new InsnNode(Opcodes.FMUL));
                    ex.instructions.insertBefore(fi, mul);
                    putCount++;
                }
            }
            if (putCount != 2) throw new IllegalStateException("Expected 2 roll PUTFIELDs in SimpleParticle.extract, got " + putCount);
            changed = true;
        }
        return changed;
    }

    private static boolean patchMonolithBlock(ClassNode cn) {
        boolean changed = false;
        MethodNode mirror = findMethod(cn, "mirror", null);
        for (AbstractInsnNode insn : mirror.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "net/minecraft/world/level/block/DoorBlock".equals(fi.owner) && "HINGE".equals(fi.name)) {
                AbstractInsnNode cycle = nextReal(fi.getNext());
                if (!(cycle instanceof MethodInsnNode mi) || !"cycle".equals(mi.name)) {
                    throw new IllegalStateException("Expected cycle() after DoorBlock.HINGE");
                }
                mirror.instructions.remove(fi);
                mirror.instructions.remove(cycle);
                changed = true;
            }
        }
        MethodNode gsp = findMethod(cn, "getStateForPlacement", null);
        for (AbstractInsnNode insn : gsp.instructions.toArray()) {
            if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 255) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/context/BlockPlaceContext", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMaxY", "()I", false));
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new InsnNode(Opcodes.ISUB));
                gsp.instructions.insertBefore(ii, rep);
                gsp.instructions.remove(ii);
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchVoidBlossomBlock(ClassNode cn) {
        MethodNode cs = findMethod(cn, "canSurvive", null);
        for (AbstractInsnNode insn : cs.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "canSupportCenter".equals(mi.name)) {
                AbstractInsnNode up = prevReal(mi.getPrevious());
                AbstractInsnNode posLoad = up != null ? prevReal(up.getPrevious()) : null;
                if (posLoad instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                    cs.instructions.insert(posLoad, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "below", "()Lnet/minecraft/core/BlockPos;", false));
                    return true;
                }
                if (posLoad instanceof MethodInsnNode pmi && "below".equals(pmi.name)) {
                    return false;
                }
                throw new IllegalStateException("Unexpected canSupportCenter args in VoidBlossomBlock.canSurvive");
            }
        }
        throw new IllegalStateException("Missing canSupportCenter in VoidBlossomBlock.canSurvive");
    }

    private static boolean patchMultipartPacket(ClassNode cn) {
        MethodNode h = findMethod(cn, "handle", null);
        boolean changed = false;
        for (AbstractInsnNode insn : h.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "setShiftKeyDown".equals(mi.name)) {
                AbstractInsnNode gf = prevReal(mi.getPrevious());
                AbstractInsnNode ld2 = gf != null ? prevReal(gf.getPrevious()) : null;
                AbstractInsnNode ld1 = ld2 != null ? prevReal(ld2.getPrevious()) : null;
                if (gf instanceof FieldInsnNode && ld2 instanceof VarInsnNode && ld1 instanceof VarInsnNode) {
                    h.instructions.remove(ld1);
                    h.instructions.remove(ld2);
                    h.instructions.remove(gf);
                    h.instructions.remove(mi);
                    changed = true;
                } else {
                    throw new IllegalStateException("Unexpected setShiftKeyDown sequence");
                }
            }
        }
        boolean hasGuard = false;
        for (AbstractInsnNode insn : h.instructions) {
            if (insn instanceof MethodInsnNode mi && "isWithinEntityInteractionRange".equals(mi.name)) hasGuard = true;
        }
        if (!hasGuard) {
            // Find: aload 4; ifnonnull <cont>; return; <cont>:
            JumpInsnNode ifnn = null;
            AbstractInsnNode ret = null;
            for (AbstractInsnNode insn : h.instructions.toArray()) {
                if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    AbstractInsnNode prev = prevReal(ji.getPrevious());
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                        AbstractInsnNode r = nextReal(ji.getNext());
                        if (r != null && r.getOpcode() == Opcodes.RETURN) {
                            ifnn = ji;
                            ret = r;
                            break;
                        }
                    }
                }
            }
            if (ifnn == null || ret == null) throw new IllegalStateException("Missing entity null check");
            LabelNode cont = ifnn.label;
            LabelNode bail = new LabelNode();
            // Insert before cont: bail label is right before `ret`, so we can reuse `ret`!
            // Actually place `if (serverPlayer.isSpectator() || !(entity instanceof MultipartAwareEntity) || !isWithinEntityInteractionRange(entity, 1.0)) return;`
            // right BEFORE cont's first real insn, jumping to a new label right before `ret`!
            // Note: bail sits right before `ret` with explicit F_NEW frame matching locals!
            Object[] bailLocals = new Object[] {
                "com/cerbon/cerbons_api/api/network/data/PacketContext",
                "net/minecraft/server/level/ServerPlayer",
                cn.name,
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/world/entity/Entity"
            };
            h.instructions.insertBefore(ret, bail);
            h.instructions.insertBefore(ret, new FrameNode(Opcodes.F_NEW, bailLocals.length, bailLocals, 0, new Object[0]));
            // Ensure cont itself has our guard after it
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "isSpectator", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, bail));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, MULTIPART));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, bail));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
            guard.add(new InsnNode(Opcodes.DCONST_1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "isWithinEntityInteractionRange", "(Lnet/minecraft/world/entity/Entity;D)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, bail));
            // Insert after the existing FrameNode at cont
            AbstractInsnNode afterCont = nextReal(cont);
            h.instructions.insertBefore(afterCont, guard);
            changed = true;
        }
        for (AbstractInsnNode insn : h.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "net/minecraft/world/entity/Entity".equals(mi.owner) && "interact".equals(mi.name)) {
                AbstractInsnNode posCall = prevReal(mi.getPrevious());
                AbstractInsnNode entDup = posCall != null ? prevReal(posCall.getPrevious()) : null;
                if (posCall instanceof MethodInsnNode pmi && "position".equals(pmi.name) && entDup instanceof VarInsnNode) {
                    h.instructions.remove(entDup);
                    h.instructions.insertBefore(posCall, new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.set(posCall, new FieldInsnNode(Opcodes.GETFIELD, cn.name, "part", "Ljava/lang/String;"));
                    h.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKEINTERFACE,
                        MULTIPART,
                        "interact",
                        "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/InteractionHand;Ljava/lang/String;)Lnet/minecraft/world/InteractionResult;",
                        true
                    ));
                    changed = true;
                }
            }
        }
        return changed;
    }

    private static boolean patchMultiplayerGameModeMixin(ClassNode cn) {
        boolean changed = false;
        changed |= guardHookSpectator(findMethod(cn, "attackHook", null), true);
        MethodNode ih = findMethod(cn, "interactHook", null);
        changed |= guardHookSpectator(ih, false);
        for (AbstractInsnNode insn : ih.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "net/minecraft/world/InteractionResult".equals(fi.owner) && "PASS".equals(fi.name)) {
                AbstractInsnNode setRet = nextReal(fi.getNext());
                AbstractInsnNode cirLoad = prevReal(fi.getPrevious());
                if (cirLoad instanceof VarInsnNode && setRet instanceof MethodInsnNode) {
                    AbstractInsnNode before = prevReal(cirLoad.getPrevious());
                    if (!(before instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO)) {
                        AbstractInsnNode retInsn = nextReal(setRet.getNext());
                        if (!(retInsn instanceof InsnNode ri) || ri.getOpcode() != Opcodes.RETURN) {
                            throw new IllegalStateException("Expected RETURN after cir.setReturnValue(PASS)");
                        }
                        // Find the existing target label of `ifeq` at the start of interactHook (right before `return`)
                        LabelNode endLbl = null;
                        for (AbstractInsnNode x = ih.instructions.getFirst(); x != null; x = x.getNext()) {
                            if (x instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                                endLbl = ji.label;
                                break;
                            }
                        }
                        if (endLbl == null) throw new IllegalStateException("Missing instanceof IFEQ in interactHook");
                        // Clear any existing FrameNode sitting right before cirLoad so we never emit consecutive frames
                        for (AbstractInsnNode x = cirLoad.getPrevious(); x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode); ) {
                            AbstractInsnNode px = x.getPrevious();
                            if (x instanceof FrameNode) ih.instructions.remove(x);
                            x = px;
                        }
                        LabelNode elseLbl = new LabelNode();
                        Object[] locals12 = new Object[] {
                            MGMM,
                            "net/minecraft/world/entity/player/Player",
                            "net/minecraft/world/entity/Entity",
                            "net/minecraft/world/phys/EntityHitResult",
                            "net/minecraft/world/InteractionHand",
                            "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                            MULTIPART,
                            "net/minecraft/client/Minecraft",
                            "net/minecraft/world/phys/Vec3",
                            "net/minecraft/world/phys/Vec3",
                            Opcodes.DOUBLE,
                            "java/lang/String"
                        };
                        ih.instructions.insertBefore(cirLoad, new JumpInsnNode(Opcodes.GOTO, endLbl));
                        ih.instructions.insertBefore(cirLoad, elseLbl);
                        ih.instructions.insertBefore(cirLoad, new FrameNode(Opcodes.F_NEW, locals12.length, locals12, 0, new Object[0]));
                        // Re-point the preceding IF_ACMPEQ (localPlayerMode == SPECTATOR) to elseLbl
                        for (AbstractInsnNode x = cirLoad.getPrevious(); x != null; x = x.getPrevious()) {
                            if (x instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                                ji.label = elseLbl;
                                break;
                            }
                        }
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    private static boolean guardHookSpectator(MethodNode mn, boolean isAttack) {
        int found = 0;
        MethodInsnNode ensureCall = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "ensureHasSentCarriedItem".equals(mi.name)) ensureCall = mi;
            if (insn instanceof FieldInsnNode fi && "localPlayerMode".equals(fi.name)) found++;
        }
        if (found >= 2) return false;
        if (ensureCall == null) throw new IllegalStateException("Missing ensureHasSentCarriedItem in " + mn.name);
        Object[] locals = isAttack
            ? new Object[] { MGMM, "net/minecraft/world/entity/player/Player", "net/minecraft/world/entity/Entity", "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", MULTIPART }
            : new Object[] { MGMM, "net/minecraft/world/entity/player/Player", "net/minecraft/world/entity/Entity", "net/minecraft/world/phys/EntityHitResult", "net/minecraft/world/InteractionHand", "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", MULTIPART };
        LabelNode bail = new LabelNode();
        LabelNode cont = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, MGMM, "localPlayerMode", "Lnet/minecraft/world/level/GameType;"));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/GameType", "SPECTATOR", "Lnet/minecraft/world/level/GameType;"));
        pre.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, bail));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getCameraEntity", "()Lnet/minecraft/world/entity/Entity;", false));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, bail));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        pre.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
        pre.add(bail);
        pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(cont);
        pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        mn.instructions.insert(ensureCall, pre);
        return true;
    }

    private static boolean patchNodeBossBar(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderBossNodes", null);
        // Check if already patched (invokes Math.min(II)I)
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "min".equals(mi.name)) return false;
        }
        // Find istore 5 (steppedPercentage) and the second blit call
        VarInsnNode store5 = null;
        MethodInsnNode lastBlit = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 5 && store5 == null) store5 = vi;
            if (insn instanceof MethodInsnNode mi && "blit".equals(mi.name)) lastBlit = mi;
        }
        if (store5 == null || lastBlit == null) throw new IllegalStateException("Unexpected NodeBossBarRenderer.renderBossNodes");
        // Clamp steppedPercentage = Math.min(steppedPercentage, 192);
        InsnList clamp = new InsnList();
        clamp.add(new IntInsnNode(Opcodes.SIPUSH, 192));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        mn.instructions.insertBefore(store5, clamp);
        // Find istore 6 (steppedPercentageReverse = 192 - steppedPercentage)
        VarInsnNode store6 = null;
        for (AbstractInsnNode x = store5.getNext(); x != null; x = x.getNext()) {
            if (x instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 6) { store6 = vi; break; }
        }
        if (store6 == null) throw new IllegalStateException("Missing steppedPercentageReverse store");
        AbstractInsnNode ret = nextReal(lastBlit.getNext());
        LabelNode skip = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 6));
        guard.add(new JumpInsnNode(Opcodes.IFLE, skip));
        mn.instructions.insert(store6, guard);
        mn.instructions.insertBefore(ret, skip);
        mn.instructions.insertBefore(ret, new FrameNode(Opcodes.F_NEW, 7, new Object[] {
            cn.name,
            "net/minecraft/world/BossEvent",
            "net/minecraft/client/gui/GuiGraphicsExtractor",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            Opcodes.INTEGER
        }, 0, new Object[0]));
        return true;
    }

    private static boolean patchEarthdiveSpear(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onUseTick", null);
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "tryTeleport".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IFEQ) {
                        ji.setOpcode(Opcodes.IFNE);
                        return true;
                    }
                    if (ji.getOpcode() == Opcodes.IFNE) {
                        return false;
                    }
                }
            }
        }
        throw new IllegalStateException("Missing tryTeleport branch in EarthdiveSpear.onUseTick");
    }

    private static boolean patchChargedEnderPearl(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isInYDistance", null);
        // Original: maxY > yBottom -> ifgt 48; minY < yTop -> ifge 52; iconst_1; goto 53; iconst_0; ireturn
        // Change:   maxY > yBottom -> ifle 52; minY < yTop -> ifge 52; iconst_1; goto 53; iconst_0; ireturn
        JumpInsnNode first = null;
        JumpInsnNode second = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IFGT || ji.getOpcode() == Opcodes.IFLE || ji.getOpcode() == Opcodes.IFGE)) {
                if (first == null) first = ji;
                else if (second == null) second = ji;
            }
        }
        if (first == null || second == null) throw new IllegalStateException("Unexpected ChargedEnderPearlEntity.isInYDistance");
        if (first.getOpcode() == Opcodes.IFGT && second.getOpcode() == Opcodes.IFGE) {
            first.setOpcode(Opcodes.IFLE);
            first.label = second.label;
            return true;
        }
        if (first.getOpcode() == Opcodes.IFLE && first.label == second.label) {
            return false;
        }
        throw new IllegalStateException("Unexpected branch pattern in ChargedEnderPearlEntity.isInYDistance");
    }

    private static boolean patchCometProjectile(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onImpact", "()V");
        if (isCometPatched(cn)) return false;
        // Rewrite onImpact cleanly with explicit F_NEW frames (zero stale frames!):
        // if (!this.impacted) {
        //     this.impacted = true;
        //     Entity owner = this.getOwner();
        //     if (owner instanceof LivingEntity && this.impactAction != null) {
        //         this.impactAction.accept(this.position());
        //     }
        //     this.discard();
        // }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode doDiscard = new LabelNode();
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "impacted", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "impacted", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getOwner", "()Lnet/minecraft/world/entity/Entity;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, doDiscard));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "impactAction", "Ljava/util/function/Consumer;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, doDiscard));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "impactAction", "Ljava/util/function/Consumer;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "position", "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        il.add(doDiscard);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "discard", "()V", false));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    private static boolean patchLichActions(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$buildAttackGoal$0", null);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 6) {
                mn.instructions.set(ii, new InsnNode(Opcodes.ICONST_4));
                return true;
            }
            if (insn.getOpcode() == Opcodes.ICONST_4) {
                return false;
            }
        }
        throw new IllegalStateException("Unexpected LichActions.lambda$buildAttackGoal$0");
    }

    private static boolean patchLichParticleHandler(ClassNode cn) {
        boolean changed = false;
        // lambda$animatedParticleMagicCircle$1: off = off.yRot(deg * DEG_TO_RAD)
        MethodNode l1 = findMethod(cn, "lambda$animatedParticleMagicCircle$1", null);
        boolean hasRad = false;
        for (AbstractInsnNode insn : l1.instructions) {
            if (insn instanceof LdcInsnNode li && li.cst instanceof Float f && Math.abs(f - DEG_TO_RAD) < 1e-7f) hasRad = true;
        }
        if (!hasRad) {
            MethodInsnNode yrot = null;
            for (AbstractInsnNode insn : l1.instructions) {
                if (insn instanceof MethodInsnNode mi && "yRot".equals(mi.name)) yrot = mi;
            }
            if (yrot == null) throw new IllegalStateException("Missing yRot in lambda$animatedParticleMagicCircle$1");
            AbstractInsnNode pop = nextReal(yrot.getNext());
            if (pop == null || pop.getOpcode() != Opcodes.POP) throw new IllegalStateException("Expected POP after yRot");
            InsnList mul = new InsnList();
            mul.add(new LdcInsnNode(DEG_TO_RAD));
            mul.add(new InsnNode(Opcodes.FMUL));
            l1.instructions.insertBefore(yrot, mul);
            l1.instructions.set(pop, new VarInsnNode(Opcodes.ASTORE, 1));
            changed = true;
        }
        // lambda$animatedParticleMagicCircle$2: stream().peek(c); pop -> forEach(c)
        MethodNode l2 = findMethod(cn, "lambda$animatedParticleMagicCircle$2", null);
        for (AbstractInsnNode insn : l2.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "peek".equals(mi.name)) {
                // Find preceding stream() and following pop
                MethodInsnNode streamCall = null;
                for (AbstractInsnNode x = insn.getPrevious(); x != null; x = x.getPrevious()) {
                    if (x instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                }
                AbstractInsnNode pop = nextReal(insn.getNext());
                if (streamCall == null || pop == null || pop.getOpcode() != Opcodes.POP) {
                    throw new IllegalStateException("Unexpected stream().peek() sequence");
                }
                l2.instructions.remove(streamCall);
                l2.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "forEach", "(Ljava/util/function/Consumer;)V", true));
                l2.instructions.remove(pop);
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchGauntletShield(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onSyncedDataUpdated", null);
        int fieldRefs = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && "isEnergized".equals(fi.name)) fieldRefs++;
        }
        if (fieldRefs >= 3) return false;
        // Find the `else { this.energizedRenderAlpha = 0.0F; }` (last PUTFIELD energizedRenderAlpha)
        FieldInsnNode putAlpha = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "energizedRenderAlpha".equals(fi.name)) putAlpha = fi;
        }
        if (putAlpha == null) throw new IllegalStateException("Missing energizedRenderAlpha PUTFIELD");
        AbstractInsnNode fconst0 = prevReal(putAlpha.getPrevious());
        AbstractInsnNode aload0 = fconst0 != null ? prevReal(fconst0.getPrevious()) : null;
        AbstractInsnNode ret = nextReal(putAlpha.getNext());
        if (!(aload0 instanceof VarInsnNode vi) || vi.var != 0 || ret == null || ret.getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Unexpected else block in GauntletClientEnergyShieldHandler");
        }
        // Check right after aload0..putAlpha: if `data != GauntletEntity.isEnergized`, skip zeroing!
        LabelNode skip = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/cerbon/bosses_of_mass_destruction/entity/custom/gauntlet/GauntletEntity", "isEnergized", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, skip));
        mn.instructions.insertBefore(aload0, guard);
        // Remove any duplicate FrameNode sitting between putAlpha and ret, then place one clean F_NEW frame at skip
        for (AbstractInsnNode x = putAlpha.getNext(); x != null && x != ret; ) {
            AbstractInsnNode nx = x.getNext();
            if (x instanceof FrameNode) mn.instructions.remove(x);
            x = nx;
        }
        mn.instructions.insertBefore(ret, skip);
        mn.instructions.insertBefore(ret, new FrameNode(Opcodes.F_NEW, 2, new Object[] {
            cn.name,
            "net/minecraft/network/syncher/EntityDataAccessor"
        }, 0, new Object[0]));
        return true;
    }

    private static boolean patchObsidilith(ClassNode cn) {
        boolean changed = false;
        MethodNode load = findMethod(cn, "load", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        boolean hasClear = false;
        for (AbstractInsnNode insn : load.instructions) {
            if (insn instanceof MethodInsnNode mi && "clear".equals(mi.name)) hasClear = true;
        }
        if (!hasClear) {
            AbstractInsnNode ret = null;
            for (AbstractInsnNode insn : load.instructions) {
                if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode mi && "getIntArray".equals(mi.name)) {
                    ret = prevReal(prevReal(insn.getPrevious()).getPrevious()); // aload_1
                    break;
                }
            }
            if (ret == null) throw new IllegalStateException("Missing getIntArray in ObsidilithEntity.load");
            InsnList clr = new InsnList();
            clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
            clr.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "activePillars", "Ljava/util/List;"));
            clr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
            load.instructions.insertBefore(ret, clr);
            changed = true;
        }
        MethodNode lam = findMethod(cn, "lambda$load$0", "([I)V");
        for (AbstractInsnNode insn : lam.instructions.toArray()) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                AbstractInsnNode arrLen = prevReal(ji.getPrevious());
                if (arrLen != null && arrLen.getOpcode() == Opcodes.ARRAYLENGTH) {
                    AbstractInsnNode aload1 = prevReal(arrLen.getPrevious());
                    AbstractInsnNode beforeAload1 = aload1 != null ? prevReal(aload1.getPrevious()) : null;
                    if (!(beforeAload1 instanceof InsnNode i && i.getOpcode() == Opcodes.IADD)) {
                        // iload_2; aload_1; arraylength -> iload_2; iconst_2; iadd; aload_1; arraylength
                        if (!(beforeAload1 instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ILOAD) {
                            throw new IllegalStateException("Expected ILOAD before ALOAD in ObsidilithEntity.lambda$load$0");
                        }
                        InsnList add2 = new InsnList();
                        add2.add(new InsnNode(Opcodes.ICONST_2));
                        add2.add(new InsnNode(Opcodes.IADD));
                        lam.instructions.insert(beforeAload1, add2);
                        changed = true;
                    }
                    break;
                }
            }
        }
        return changed;
    }

    private static boolean patchVoidBlossomCavern(ClassNode cn) {
        MethodNode mn = findMethod(cn, "replaceBlock", null);
        // Check if `decorator` loop is already inside `if (predicate.get())` by checking if `ifeq` target is after `onBlockPlaced`
        JumpInsnNode ifeq = null;
        MethodInsnNode placeBlock = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ && ifeq == null) ifeq = ji;
            if (insn instanceof MethodInsnNode mi && "placeBlock".equals(mi.name)) placeBlock = mi;
        }
        if (ifeq == null || placeBlock == null) throw new IllegalStateException("Unexpected VoidBlossomCavernPieceGenerator.replaceBlock");
        // If `ifeq.label` is already at the final RETURN, it's already patched!
        AbstractInsnNode afterTarget = nextReal(ifeq.label);
        if (afterTarget != null && afterTarget.getOpcode() == Opcodes.RETURN) return false;
        // Move ifeq target to final RETURN (there is a FrameNode at ifeq.label with same locals! Remove stale FrameNode? No, leave it as harmless or insert new label at RETURN)
        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn = mn.instructions.getLast(); insn != null; insn = insn.getPrevious()) {
            if (insn.getOpcode() == Opcodes.RETURN) { ret = insn; break; }
        }
        if (ret == null) throw new IllegalStateException("Missing RETURN in replaceBlock");
        // Clear any existing FrameNode sitting right before `ret` so there are never two consecutive frames
        for (AbstractInsnNode x = ret.getPrevious(); x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode); ) {
            AbstractInsnNode px = x.getPrevious();
            if (x instanceof FrameNode) mn.instructions.remove(x);
            x = px;
        }
        LabelNode endLbl = new LabelNode();
        mn.instructions.insertBefore(ret, endLbl);
        mn.instructions.insertBefore(ret, new FrameNode(Opcodes.F_NEW, 8, new Object[] {
            cn.name,
            "java/util/function/Supplier",
            "net/minecraft/world/level/WorldGenLevel",
            "net/minecraft/core/BlockPos",
            "com/cerbon/bosses_of_mass_destruction/structure/util/IStructurePiece",
            "net/minecraft/world/level/levelgen/structure/BoundingBox",
            "net/minecraft/world/level/block/state/BlockState",
            "java/util/List"
        }, 0, new Object[0]));
        ifeq.label = endLbl;
        return true;
    }

    private static boolean patchMathUtils(ClassNode cn) {
        boolean changed = false;
        // 1. lineCallback: guard `if (points <= 0) return; if (points == 1) { callback.accept(start, 0); return; }`
        MethodNode lc = findMethod(cn, "lineCallback", null);
        boolean hasGuard = false;
        for (AbstractInsnNode insn : lc.instructions) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) hasGuard = true;
        }
        if (!hasGuard) {
            LabelNode cont = new LabelNode();
            LabelNode oneLbl = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ILOAD, 2));
            pre.add(new InsnNode(Opcodes.ICONST_1));
            pre.add(new JumpInsnNode(Opcodes.IF_ICMPGT, cont));
            pre.add(new VarInsnNode(Opcodes.ILOAD, 2));
            pre.add(new InsnNode(Opcodes.ICONST_1));
            pre.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, oneLbl));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(oneLbl);
            Object[] locals = new Object[] {
                "net/minecraft/world/phys/Vec3",
                "net/minecraft/world/phys/Vec3",
                Opcodes.INTEGER,
                "java/util/function/BiConsumer"
            };
            pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new InsnNode(Opcodes.ICONST_0));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiConsumer", "accept", "(Ljava/lang/Object;Ljava/lang/Object;)V", true));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(cont);
            pre.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            lc.instructions.insert(pre);
            changed = true;
        }
        // 2. willAABBFit: points = Math.max(points, 2)
        MethodNode waf = findMethod(cn, "willAABBFit", null);
        boolean hasMax = false;
        for (AbstractInsnNode insn : waf.instructions) {
            if (insn instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "max".equals(mi.name)) hasMax = true;
        }
        if (!hasMax) {
            for (AbstractInsnNode insn : waf.instructions.toArray()) {
                if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 4) {
                    InsnList m = new InsnList();
                    m.add(new InsnNode(Opcodes.ICONST_2));
                    m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    waf.instructions.insertBefore(vi, m);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    private static boolean patchCompoundOrientedBox(ClassNode cn) {
        MethodNode mn = findMethod(cn, "inflate", "(DDD)Lnet/minecraft/world/phys/AABB;");
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "cached".equals(fi.name)) {
                AbstractInsnNode next = nextReal(fi.getNext());
                if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    // Replace `aload_0; getfield cached; ifnull L` with `aconst_null; ifnull L`
                    // Keeps exact CFG & stackmap frames intact with zero dead-code frame issues!
                    AbstractInsnNode aload0 = prevReal(fi.getPrevious());
                    mn.instructions.remove(aload0);
                    mn.instructions.set(fi, new InsnNode(Opcodes.ACONST_NULL));
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchYRot180(ClassNode cn) {
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi && "net/minecraft/world/phys/Vec3".equals(mi.owner) && "yRot".equals(mi.name)) {
                    AbstractInsnNode arg = prevReal(mi.getPrevious());
                    if (arg instanceof LdcInsnNode li && li.cst instanceof Float f && Math.abs(f - 180.0F) < 1e-4f) {
                        li.cst = PI_F;
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    private static boolean isCometPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onImpact", "()V");
        JumpInsnNode instJump = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF) {
                instJump = (JumpInsnNode) nextReal(ti.getNext());
                break;
            }
        }
        if (instJump == null) return false;
        for (AbstractInsnNode x = instJump.label; x != null; x = x.getNext()) {
            if (x instanceof MethodInsnNode mi && "discard".equals(mi.name)) return true;
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        Map<String, Boolean> results = new LinkedHashMap<>();
        int changedCount = 0;

        String[] files = {
            "SimpleParticle.class",
            "MonolithBlock.class",
            "VoidBlossomBlock.class",
            "MultipartEntityInteractionC2SPacket.class",
            "MultiplayerGameModeMixin.class",
            "NodeBossBarRenderer.class",
            "EarthdiveSpear.class",
            "ChargedEnderPearlEntity.class",
            "CometProjectile.class",
            "LichActions.class",
            "LichParticleHandler.class",
            "GauntletClientEnergyShieldHandler.class",
            "ObsidilithEntity.class",
            "VoidBlossomCavernPieceGenerator.class",
            "MathUtils.class",
            "CompoundOrientedBox.class",
            "VoidBlossomDropExpDeathTick.class",
            "ClientDeathEffectHandler.class",
        };

        for (String f : files) {
            ClassNode cn;
            try {
                cn = readClass(inDir.resolve(f));
            } catch (Throwable t) {
                throw new RuntimeException("Failed reading " + f, t);
            }
            boolean ch = switch (f) {
                case "SimpleParticle.class" -> patchSimpleParticle(cn);
                case "MonolithBlock.class" -> patchMonolithBlock(cn);
                case "VoidBlossomBlock.class" -> patchVoidBlossomBlock(cn);
                case "MultipartEntityInteractionC2SPacket.class" -> patchMultipartPacket(cn);
                case "MultiplayerGameModeMixin.class" -> patchMultiplayerGameModeMixin(cn);
                case "NodeBossBarRenderer.class" -> patchNodeBossBar(cn);
                case "EarthdiveSpear.class" -> patchEarthdiveSpear(cn);
                case "ChargedEnderPearlEntity.class" -> patchChargedEnderPearl(cn);
                case "CometProjectile.class" -> isCometPatched(cn) ? false : patchCometProjectile(cn);
                case "LichActions.class" -> patchLichActions(cn);
                case "LichParticleHandler.class" -> patchLichParticleHandler(cn);
                case "GauntletClientEnergyShieldHandler.class" -> patchGauntletShield(cn);
                case "ObsidilithEntity.class" -> patchObsidilith(cn);
                case "VoidBlossomCavernPieceGenerator.class" -> patchVoidBlossomCavern(cn);
                case "MathUtils.class" -> patchMathUtils(cn);
                case "CompoundOrientedBox.class" -> patchCompoundOrientedBox(cn);
                case "VoidBlossomDropExpDeathTick.class" -> patchYRot180(cn);
                case "ClientDeathEffectHandler.class" -> patchYRot180(cn);
                default -> throw new IllegalStateException(f);
            };
            results.put(f, ch);
            if (ch) {
                changedCount++;
                if ("apply".equals(mode)) {
                    Files.write(outDir.resolve(f), writeClass(cn));
                }
            }
        }

        if ("check".equals(mode)) {
            if (changedCount == 0) {
                System.out.println("CHECK_OK bomd v25 (classes=" + files.length + ")");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH bomd v25 (pending=" + changedCount + "/" + files.length + " " + results + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (changedCount == 0) {
                System.out.println("NOOP_ALREADY_PATCHED bomd v25 (classes=" + files.length + ")");
                System.exit(0);
            }
            System.out.println("PATCHED bomd v25 (modified=" + changedCount + "/" + files.length + ")");
            System.exit(0);
        }

        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

TARGET_ENTRY_MAP = {Path(c).name: c for c in TARGET_CLASSES}


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_suffix(jar_path.suffix + ".v25tmp")
    seen: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for zi in zin.infolist():
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            if name in replacements:
                nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                nzi.external_attr = 0o100644 << 16
                zout.writestr(nzi, replacements[name])
            else:
                zout.writestr(zi, zin.read(name))
    verify_zip_integrity(tmp)
    atomic_replace(tmp, jar_path)


def run_mode(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        entries: dict[str, bytes] = {}
        for cls in TARGET_CLASSES:
            if cls not in names:
                print(f"ERROR: missing {cls} in {jar_path}", file=sys.stderr)
                return 2
            entries[Path(cls).name] = z.read(cls)

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="bomd_v25_") as td:
        td_path = Path(td)
        in_dir = td_path / "in"
        out_dir = td_path / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        for fname, data in entries.items():
            (in_dir / fname).write_bytes(data)
        src = td_path / "PatchBomdV25.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stderr, file=sys.stderr)
            return 2
        r = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchBomdV25", mode, str(in_dir), str(out_dir)],
            capture_output=True, text=True,
        )
        print((r.stdout or r.stderr).strip())
        if r.returncode != 0:
            return r.returncode
        if mode == "apply":
            replacements = {TARGET_ENTRY_MAP[p.name]: p.read_bytes() for p in sorted(out_dir.glob("*.class"))}
            if replacements:
                rewrite_jar(jar_path, replacements)
                print(f"WROTE {len(replacements)} entries -> {jar_path}")
        return 0


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip_hygiene(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                    tf.write(z.read(n))
                    tp = Path(tf.name)
                try:
                    with zipfile.ZipFile(tp, "r") as nz:
                        if nz.testzip() is not None:
                            bad_jij.append(n)
                finally:
                    tp.unlink(missing_ok=True)
        return tz is None, dups, bad_jij


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="bomd_v25_st_") as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = (run_mode(a, "check") == 1)
        if run_mode(a, "apply") != 0:
            print("FAIL apply a1")
            return 1
        h_a1 = sha256(a)
        if run_mode(a, "check") != 0:
            print("FAIL check after apply")
            return 1
        rc_a2 = run_mode(a, "apply")
        h_a2 = sha256(a)
        rc_b = run_mode(b, "apply")
        h_b = sha256(b)
        idem = (rc_a2 == 0 and h_a1 == h_a2)
        det = (rc_b == 0 and h_a1 == h_b)
        tz_ok, dups, bad_jij = check_zip_hygiene(a)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={'None' if tz_ok else 'BAD'} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and tz_ok and dups == 0 and not bad_jij) else 1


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
    return run_mode(args.jar, "apply" if args.apply else "check")


if __name__ == "__main__":
    sys.exit(main())
