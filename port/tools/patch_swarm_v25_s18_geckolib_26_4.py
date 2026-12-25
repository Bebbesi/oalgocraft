#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for GeckoLib-Suite-26.4.jar (Wave 3 Slice 18).

Covers proven real bugs in both SmartBrainLib (`net/tslat/smartbrainlib/**`) and
GeckoLib (`com/geckolib/**`), preserving both prior patchers (`v21_vs2_entities_anim_ram`
and `v23_geckolib_allocs`):

  SmartBrainLib (17 classes):
    1.  net/tslat/smartbrainlib/api/core/behaviour/base/RepeatingBehaviour:
        `canStillUse`: require `shouldRepeat.test(entity)` when `child.getStatus() == STOPPED`
        (prevents infinite RUNNING state when `shouldRepeat` becomes false).
        (Note: `<init>` already assigns `this.child = child;` before `super()` in shipped bytecode.)
    2.  net/tslat/smartbrainlib/util/BehaviourUtil:
        `getChildrenOfBehaviour`: include `RepeatingBehaviour` arm (`List.of(rb.child)`).
    3.  net/tslat/smartbrainlib/api/internal/SmartBrain:
        `setMemoryInternal(type, val, lifespan)`: deduplicate `expirableMemories.add(memory)`.
        `forgetOutdatedMemories` lambda: only `memory.clear()` when `memory.canExpire()`,
        removing promoted permanent memories without wiping their value.
    4.  net/tslat/smartbrainlib/api/core/navigation/ExtendedNavigator:
        `collidesWhileTraversing`: negate `canPathInto(insidePathType)` (`IFEQ -> IFNE`)
        and use `yStep > 0 ? yBound : ray.leadingEdgeBound[1]` for `floorY`.
    5.  net/tslat/smartbrainlib/api/core/behaviour/custom/move/FollowEntity:
        `checkTeleportDestination`: query `pos.getY()` instead of `pos.getY() - 1`.
    6.  net/tslat/smartbrainlib/api/core/schedule/SmartBrainSchedule:
        `sortSchedule`: pass `this.type.comparator` to `Arrays.sort(keys, comparator)`.
    7.  net/tslat/smartbrainlib/api/core/behaviour/custom/target/SetAdditionalAttackTargets:
        Default `allowDuplicateTargets = false`; negate `BrainUtil.hasMemory` in `start`.
    8.  net/tslat/smartbrainlib/api/core/behaviour/custom/target/InvalidateAttackTarget:
        Check `target instanceof Player` instead of `entity instanceof Player`.
    9.  net/tslat/smartbrainlib/api/core/behaviour/custom/move/Panic:
        `stop`: call `BrainUtil.clearMemory(entity, IS_PANICKING)` instead of `setMemory(..., false)`.
   10.  net/tslat/smartbrainlib/api/core/behaviour/custom/target/TargetOrRetaliate:
        Clear `this.target = null` on swap-cooldown return; declare `HURT_BY_ENTITY` instead
        of unused `HURT_BY` in `MEMORY_REQUIREMENTS`; compute `followRange` via `this.allyAlertRange`.
   11.  net/tslat/smartbrainlib/api/core/behaviour/custom/look/LookAtAttackTarget:
        `checkExtraStartConditions`: fix `== target || !isAlive()` -> `== target && isAlive()`.
   12.  net/tslat/smartbrainlib/api/internal/ActivityMapRedirect:
        `containsValue`: fix `!=` -> `==` size check and continue outer loop on entry mismatch.
   13.  net/tslat/smartbrainlib/library/object/MemoryTest:
        `add`: remove `existingCondition` before adding `newCondition` (avoiding duplicate call).
        `remove`: set `removed = true;` when removing a match.
   14.  net/tslat/smartbrainlib/library/object/collection/TransformingListView$1:
        `remove`: decrement `this.index` when `this.last < this.index`.
        `previous`: set `this.last = this.index` after `--this.index`.
   15.  net/tslat/smartbrainlib/library/object/EasyRandom:
        `numberBetween`: remove off-by-one `1 +` from `maxExc - minInc`.
   16.  net/tslat/smartbrainlib/api/SmartBrainBuilder:
        `getMemoriesUsedByBehaviour`: recurse into `getMemoriesUsedByBehaviour(child)` for
        `GateBehavior` and `GroupBehaviour`.
   17.  net/tslat/smartbrainlib/api/core/sensor/vanilla/NearbyAdultSensor:
        `supportAnyFriendlyAdult`: fix `&&` -> `||` for `FOLLOWABLE_FRIENDLY_MOBS`.
   18.  net/tslat/smartbrainlib/api/core/sensor/vanilla/BreezeSpecificSensor:
        `memoriesUsed`: return `MEMORIES` instead of `List.of()`.
   19.  net/tslat/smartbrainlib/api/core/sensor/vanilla/PiglinBruteSpecificSensor:
        `<clinit>`: include `NEAREST_VISIBLE_NEMESIS`, `NEAREST_LIVING_ENTITIES`, and
        `NEAREST_VISIBLE_LIVING_ENTITIES` in `MEMORIES`.

  GeckoLib (20 classes):
    1.  com/geckolib/cache/GeckoLibResources:
        Add `ACC_VOLATILE` on `MODELS`, `ANIMATIONS`, `LOADERS` static fields.
    2.  com/geckolib/cache/OalgoLazyGeckoMap:
        In `get(Object)`: catch `java/lang/Exception` instead of `java/lang/Throwable`,
        and do NOT cache `NULL_SENTINEL` on `IllegalStateException` (closed-zip reload race).
    3.  com/geckolib/mixin/client/EntityRendererMixin:
        Remove `slot == EquipmentSlot.HEAD ? renderState :` shortcut so HEAD gets a clone.
    4.  com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer:
        - `getScaleFactorForBone`: also check `bodyPartSizeX/Y/Z != 0.0`.
        - `renderVanillaEquippable` / `checkForElytraModel`: pass `cleanRenderState` and
          populate elytra/crouch fields on it directly (keeping 4-arg method for compat).
        - `positionModelPartFromBone`: capture `wearerBone.frameSnapshot` rotation eagerly
          (fixes deferred read of cleared `frameSnapshot` inside `submitCustomGeometry`).
    5.  com/geckolib/renderer/specialty/DyeableGeoArmorRenderer:
        - `adjustModelBonesForRender`: call `super.adjustModelBonesForRender(...)` first.
        - `renderDyedBone`: call `bone1.translateAwayFromPivotPoint(poseStack)` before `bone1.render`.
        - `preRenderPass`: filter `dyeableBones` to the active slot's segment bone names.
    6.  com/geckolib/animation/keyframehandler/AutoPlayingSoundKeyframeHandler:
        Fix inverted `isAssignableFrom` checks (`BlockEntity.class.isAssignableFrom(...)`,
        `Enemy.class.isAssignableFrom(...)`).
    7.  com/geckolib/loading/math/MolangQueries:
        Fix `query.main_hand_item_use_duration` (`isUsingItem() && getUsedItemHand() == MAIN_HAND`,
        `(ticks + partialTick) / 20.0`), and fix `query.can_swim`/`query.can_walk` precedence
        (`!isNoAi() && (a || b)`).
    8.  com/geckolib/util/OalgoGeckoScratch:
        Guard `sleepRotation` with `instanceof LivingEntity` (return `0.0` otherwise).
    9.  com/geckolib/loading/math/function/random/RandomIntegerFunction:
        Use `long` span math + local `new Random(seed)` when seeded (fixes `IAE` on `-1` / overflow / race).
   10.  com/geckolib/loading/math/function/random/DieRollIntegerFunction:
        Use `long` span math + local `new Random(seed)` when seeded.
   11.  com/geckolib/animation/object/EasingType:
        `step`: check `!(n2 >= 2.0)` (rejects `NaN`); guard `NaN` in lambda and use `> 1`.
        `circle`: clamp `1.0 - n * n` at `>= 0.0`.
   12.  com/geckolib/animation/AnimationController:
        `progressExistingAnimation`: assign `prevTimelineTime = this.timelineTime;` on `-2.0` backtrack reset.
   13.  com/geckolib/animation/state/AnimationPoint:
        `createNext`: deep-copy `keyFramePoints` before mutating in place.
   14.  com/geckolib/animation/AnimationProcessor:
        `findResetPointValue`: guard `transitionTicks() == 0` (avoid `0/0` `NaN`).
   15.  com/geckolib/animatable/stateless/StatelessGeoReplacedEntity:
        Send `relatedEntity.getId()` instead of `(int)instanceId` in server packets.
   16.  com/geckolib/animatable/stateless/StatelessGeoBlockEntity:
        Guard `self.getLevel() == null` before falling through to client handler.
   17.  com/geckolib/cache/BakedAnimationCache:
        `stripLegacyPath`: strip `- 11` for `".animations"` and `- 10` for `".animation"`.
   18.  com/geckolib/cache/SyncedSingletonAnimatableCache:
        Reserve allocated IDs in `oalgo$RESERVED_IDS` under `synchronized (SYNCED_ANIMATABLES)`.
   19.  com/geckolib/renderer/texture/GeckoLibAnimatedTexture:
        Wrap each `handle.tick(encoder)` in `try/catch (Exception)`.
   20.  com/geckolib/renderer/texture/GeckoLibAnimatedTexture$Provider:
        Move `ANIMATED_TEXTURES.remove(texture)` into `finally` in `releaseTexture`.
   21.  com/geckolib/loading/definition/geometry/object/VertexSet:
        Do not swap `UP`/`DOWN` when `mirror && !boxUv`.
   22.  com/geckolib/loading/definition/geometry/GeometryLocator:
        Use 3-arg `GsonHelper.getAsJsonArray(obj, "rotation", null)`.
   23.  com/geckolib/renderer/GeoObjectRenderer:
        Pass `relatedObject` instead of `null` to `createRenderState`.
   24.  com/geckolib/renderer/specialty/DirectionalProjectileRenderer:
        Use `Mth.rotLerp` instead of `Mth.lerp` in `calculateYRot`.
   25.  com/geckolib/util/ClientUtil:
        Cast `mc.level.getGameTime()` to `double` instead of `float`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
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

from jar_tools import (
    find_asm_jars,
    find_game_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\GeckoLib-Suite-26.4.jar")

TARGET_CLASSES = (
    # SmartBrainLib (19)
    "net/tslat/smartbrainlib/api/core/behaviour/base/RepeatingBehaviour.class",
    "net/tslat/smartbrainlib/util/BehaviourUtil.class",
    "net/tslat/smartbrainlib/api/internal/SmartBrain.class",
    "net/tslat/smartbrainlib/api/core/navigation/ExtendedNavigator.class",
    "net/tslat/smartbrainlib/api/core/behaviour/custom/move/FollowEntity.class",
    "net/tslat/smartbrainlib/api/core/schedule/SmartBrainSchedule.class",
    "net/tslat/smartbrainlib/api/core/behaviour/custom/target/SetAdditionalAttackTargets.class",
    "net/tslat/smartbrainlib/api/core/behaviour/custom/target/InvalidateAttackTarget.class",
    "net/tslat/smartbrainlib/api/core/behaviour/custom/move/Panic.class",
    "net/tslat/smartbrainlib/api/core/behaviour/custom/target/TargetOrRetaliate.class",
    "net/tslat/smartbrainlib/api/core/behaviour/custom/look/LookAtAttackTarget.class",
    "net/tslat/smartbrainlib/api/internal/ActivityMapRedirect.class",
    "net/tslat/smartbrainlib/library/object/MemoryTest.class",
    "net/tslat/smartbrainlib/library/object/collection/TransformingListView$1.class",
    "net/tslat/smartbrainlib/library/object/EasyRandom.class",
    "net/tslat/smartbrainlib/api/SmartBrainBuilder.class",
    "net/tslat/smartbrainlib/api/core/sensor/vanilla/NearbyAdultSensor.class",
    "net/tslat/smartbrainlib/api/core/sensor/vanilla/BreezeSpecificSensor.class",
    "net/tslat/smartbrainlib/api/core/sensor/vanilla/PiglinBruteSpecificSensor.class",
    # GeckoLib (25)
    "com/geckolib/cache/GeckoLibResources.class",
    "com/geckolib/cache/OalgoLazyGeckoMap.class",
    "com/geckolib/mixin/client/EntityRendererMixin.class",
    "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer.class",
    "com/geckolib/renderer/specialty/DyeableGeoArmorRenderer.class",
    "com/geckolib/animation/keyframehandler/AutoPlayingSoundKeyframeHandler.class",
    "com/geckolib/loading/math/MolangQueries.class",
    "com/geckolib/util/OalgoGeckoScratch.class",
    "com/geckolib/loading/math/function/random/RandomIntegerFunction.class",
    "com/geckolib/loading/math/function/random/DieRollIntegerFunction.class",
    "com/geckolib/animation/object/EasingType.class",
    "com/geckolib/animation/AnimationController.class",
    "com/geckolib/animation/state/AnimationPoint.class",
    "com/geckolib/animation/AnimationProcessor.class",
    "com/geckolib/animatable/stateless/StatelessGeoReplacedEntity.class",
    "com/geckolib/animatable/stateless/StatelessGeoBlockEntity.class",
    "com/geckolib/cache/BakedAnimationCache.class",
    "com/geckolib/cache/SyncedSingletonAnimatableCache.class",
    "com/geckolib/renderer/texture/GeckoLibAnimatedTexture.class",
    "com/geckolib/renderer/texture/GeckoLibAnimatedTexture$Provider.class",
    "com/geckolib/loading/definition/geometry/object/VertexSet.class",
    "com/geckolib/loading/definition/geometry/GeometryLocator.class",
    "com/geckolib/renderer/GeoObjectRenderer.class",
    "com/geckolib/renderer/specialty/DirectionalProjectileRenderer.class",
    "com/geckolib/util/ClientUtil.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import java.util.function.Function;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS18GeckoLib {
    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals("oalgo$S18_PATCHED")) {
                if ((cn.access & Opcodes.ACC_INTERFACE) != 0 && (f.access & Opcodes.ACC_PRIVATE) != 0) {
                    return false; // needs interface modifier fix
                }
                return true;
            }
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        int vis = (cn.access & Opcodes.ACC_INTERFACE) != 0 ? Opcodes.ACC_PUBLIC : Opcodes.ACC_PRIVATE;
        for (FieldNode f : cn.fields) {
            if (f.name.equals("oalgo$S18_PATCHED")) {
                f.access = vis | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
                return;
            }
        }
        cn.fields.add(new FieldNode(
            vis | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$S18_PATCHED", "Z", null, Integer.valueOf(1)));
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode findMethodByName(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n == null ? null : n.getNext(); c != null; c = c.getNext()) {
            if (!(c instanceof LineNumberNode) && !(c instanceof FrameNode)) return c;
        }
        return null;
    }

    static AbstractInsnNode nextRealOrLabel(AbstractInsnNode n) {
        for (AbstractInsnNode c = n == null ? null : n.getNext(); c != null; c = c.getNext()) {
            if (!(c instanceof LineNumberNode) && !(c instanceof FrameNode) && !(c instanceof LabelNode)) return c;
        }
        return null;
    }

    static AbstractInsnNode prevRealOrLabel(AbstractInsnNode n) {
        for (AbstractInsnNode c = n == null ? null : n.getPrevious(); c != null; c = c.getPrevious()) {
            if (!(c instanceof LineNumberNode) && !(c instanceof FrameNode) && !(c instanceof LabelNode)) return c;
        }
        return null;
    }

    static void dedupFrames(InsnList insns) {
        for (AbstractInsnNode n = insns.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FrameNode) {
                AbstractInsnNode s = nxt;
                while (s instanceof LineNumberNode || s instanceof LabelNode) s = s.getNext();
                if (s instanceof FrameNode) insns.remove(n);
            }
            n = nxt;
        }
    }

    static byte[] emitVerified(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.instructions != null && m.instructions.size() > 0) dedupFrames(m.instructions);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // ===================== SmartBrainLib =====================

    // SBL 1. RepeatingBehaviour.canStillUse
    static byte[] patchSblRepeatingBehaviour(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "canStillUse");
        // Rewrite: (child.getStatus() != STOPPED || (repeats > 0 && shouldRepeat.test(entity))) && !stopCondition.test(entity)
        InsnList insns = new InsnList();
        LabelNode lCheckStop = new LabelNode();
        LabelNode lFalse = new LabelNode();
        Object[] locals = new Object[]{
            cn.name, "net/minecraft/server/level/ServerLevel",
            "net/minecraft/world/entity/LivingEntity", Opcodes.LONG
        };
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "child",
            "Lnet/tslat/smartbrainlib/api/core/behaviour/base/ExtendedBehaviour;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/tslat/smartbrainlib/api/core/behaviour/base/ExtendedBehaviour", "getStatus",
            "()Lnet/minecraft/world/entity/ai/behavior/Behavior$Status;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/minecraft/world/entity/ai/behavior/Behavior$Status", "STOPPED",
            "Lnet/minecraft/world/entity/ai/behavior/Behavior$Status;"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCheckStop));
        insns.add(new JumpInsnNode(Opcodes.GOTO, new LabelNode())); // replaced below

        // Simpler, zero-jump-patch version:
        insns.clear();
        LabelNode lTryRepeat = new LabelNode();
        LabelNode lCond = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "child",
            "Lnet/tslat/smartbrainlib/api/core/behaviour/base/ExtendedBehaviour;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/tslat/smartbrainlib/api/core/behaviour/base/ExtendedBehaviour", "getStatus",
            "()Lnet/minecraft/world/entity/ai/behavior/Behavior$Status;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/minecraft/world/entity/ai/behavior/Behavior$Status", "STOPPED",
            "Lnet/minecraft/world/entity/ai/behavior/Behavior$Status;"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCond));
        // child == STOPPED: need repeats > 0 && shouldRepeat.test(entity)
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "repeats", "I"));
        insns.add(new JumpInsnNode(Opcodes.IFLE, lRetFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "shouldRepeat", "Ljava/util/function/Predicate;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        insns.add(lCond);
        insns.add(fNew(locals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stopCondition", "Ljava/util/function/Predicate;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IRETURN));
        insns.add(lRetFalse);
        insns.add(fNew(locals, new Object[0]));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));
        m.instructions = insns;
        m.localVariables = null;
        m.tryCatchBlocks = new ArrayList<>();
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 2. BehaviourUtil.getChildrenOfBehaviour: include RepeatingBehaviour
    static byte[] patchSblBehaviourUtil(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "getChildrenOfBehaviour");
        String RB = "net/tslat/smartbrainlib/api/core/behaviour/base/RepeatingBehaviour";
        LabelNode lNotRb = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, RB));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lNotRb));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, RB));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, RB, "child",
            "Lnet/tslat/smartbrainlib/api/core/behaviour/base/ExtendedBehaviour;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of",
            "(Ljava/lang/Object;)Ljava/util/List;", true));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(lNotRb);
        pre.add(fNew(new Object[]{"net/minecraft/world/entity/ai/behavior/BehaviorControl"}, new Object[0]));
        m.instructions.insert(pre);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 3. SmartBrain: dedup expirableMemories.add; don't clear() promoted non-expiring memories
    static byte[] patchSblSmartBrain(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String MS = "net/minecraft/world/entity/ai/memory/MemorySlot";
        String OLD_MS = "net/tslat/smartbrainlib/api/internal/MemorySlot";
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            // Repair old wrong MemorySlot owner if present
            boolean bad = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && OLD_MS.equals(mi.owner)) bad = true;
                    if (n instanceof FrameNode fn) {
                        if (fn.local != null && fn.local.contains(OLD_MS)) bad = true;
                        if (fn.stack != null && fn.stack.contains(OLD_MS)) bad = true;
                    }
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && OLD_MS.equals(mi.owner)) mi.owner = MS;
                    if (n instanceof FrameNode fn) {
                        if (fn.local != null) for (int i = 0; i < fn.local.size(); i++) if (OLD_MS.equals(fn.local.get(i))) fn.local.set(i, MS);
                        if (fn.stack != null) for (int i = 0; i < fn.stack.size(); i++) if (OLD_MS.equals(fn.stack.get(i))) fn.stack.set(i, MS);
                    }
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        // 3a. setMemoryInternal(MemoryModuleType, Object, long): check !expirableMemories.contains(memory) before add
        MethodNode smi = findMethod(cn, "setMemoryInternal",
            "(Lnet/minecraft/world/entity/ai/memory/MemoryModuleType;Ljava/lang/Object;J)V");
        AbstractInsnNode addCall = null;
        for (AbstractInsnNode n = smi.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("add")) {
                addCall = n;
                break;
            }
        }
        if (addCall == null) throw new IllegalStateException("Missing List.add in SmartBrain.setMemoryInternal");
        AbstractInsnNode afterAdd = nextReal(addCall);
        LabelNode lSkip = new LabelNode();
        InsnList wrap = new InsnList();
        wrap.add(new InsnNode(Opcodes.DUP2)); // [list, mem, list, mem]
        wrap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
        wrap.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        wrap.add(new InsnNode(Opcodes.POP2));
        LabelNode lEnd = new LabelNode();
        wrap.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        wrap.add(lSkip);
        Object[] smiLocals = new Object[]{
            cn.name, "net/minecraft/world/entity/ai/memory/MemoryModuleType",
            "java/lang/Object", Opcodes.LONG, MS
        };
        wrap.add(fNew(smiLocals, new Object[]{"java/util/List", MS}));
        smi.instructions.insertBefore(addCall, wrap);
        smi.instructions.insert(afterAdd, fNew(smiLocals, new Object[0]));
        smi.instructions.insert(afterAdd, lEnd);

        // 3b. lambda$forgetOutdatedMemories$0(MemorySlot)Z:
        MethodNode lam = null;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("lambda$forgetOutdatedMemories")) { lam = m; break; }
        }
        if (lam == null) throw new IllegalStateException("Missing forgetOutdatedMemories lambda in SmartBrain");
        LabelNode lCanExp = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MS, "canExpire", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCanExp));
        guard.add(new InsnNode(Opcodes.ICONST_1));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lCanExp);
        guard.add(fNew(new Object[]{MS}, new Object[0]));
        lam.instructions.insert(guard);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 4. ExtendedNavigator.collidesWhileTraversing: negate canPathInto + downward floorY
    static byte[] patchSblExtendedNavigator(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "collidesWhileTraversing");
        // 4a. Negate `if (this.canPathInto(insidePathType)) return false;` (IFEQ -> IFNE)
        int neg = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("canPathInto")) {
                AbstractInsnNode j = nextReal(n);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ji.setOpcode(Opcodes.IFNE);
                    neg++;
                }
            }
        }
        if (neg != 1) throw new IllegalStateException("Expected 1 canPathInto IFEQ in ExtendedNavigator, got " + neg);
        // 4b. Wait: check `yBound` usage for floorY: if yStep <= 0, pass `ray.leadingEdgeBound[1]` instead of `yBound`
        // Find the `canPathOnto` call -> preceding `getPathType(ctx, x, yBound - 1, z)` uses `iload 16` (`yBound`).
        // Replace `iload yBoundVar` before `iconst_1; isub` (canPathOnto) AND `iload yBoundVar` for `insidePathType`
        // by calling a static helper `oalgo$floorY(yStep, yBound, ray)`.
        // Find `yStep` slot, `yBound` slot, and `ray` slot from `trailingEdgeBound; iconst_1; iaload; istore yBound`.
        int yBoundVar = -1, rayVar = -1, yStepVar = -1;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("trailingEdgeBound")) {
                AbstractInsnNode idx = nextRealOrLabel(n);
                AbstractInsnNode load = nextRealOrLabel(idx);
                AbstractInsnNode store = nextRealOrLabel(load);
                if (idx != null && idx.getOpcode() == Opcodes.ICONST_1
                    && load != null && load.getOpcode() == Opcodes.IALOAD
                    && store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE) {
                    yBoundVar = sv.var;
                    AbstractInsnNode prev = prevRealOrLabel(n);
                    if (prev instanceof VarInsnNode rv && rv.getOpcode() == Opcodes.ALOAD) rayVar = rv.var;
                    break;
                }
            }
        }
        if (yBoundVar < 0 || rayVar < 0) throw new IllegalStateException("Could not find yBound/ray slots in ExtendedNavigator");
        // Find yStep = absStep[1] in collidesWhileTraversing
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("absStep")) {
                AbstractInsnNode idx = nextRealOrLabel(n);
                AbstractInsnNode load = nextRealOrLabel(idx);
                AbstractInsnNode store = nextRealOrLabel(load);
                if (idx != null && idx.getOpcode() == Opcodes.ICONST_1
                    && load != null && load.getOpcode() == Opcodes.IALOAD
                    && store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE) {
                    yStepVar = sv.var;
                    break;
                }
            }
        }
        if (yStepVar < 0) throw new IllegalStateException("Could not find yStep slot in ExtendedNavigator");
        // Add private static helper on ExtendedNavigator (interface supports private static in Java 9+)
        String RAY = "net/tslat/smartbrainlib/api/core/navigation/ExtendedNavigator$VoxelRayDetails";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$floorY", "(IIL" + RAY + ";)I", null, null);
        LabelNode lPos = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RAY, "leadingEdgeBound", "[I"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IALOAD));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lPos);
        h.instructions.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, RAY}, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        // Replace `iload yBoundVar` in the two `getPathType` calls (canPathOnto & canPathInto) with `oalgo$floorY(yStep, yBound, ray)`
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getPathType")) {
                // Walk back up to 8 insns for `iload yBoundVar`
                AbstractInsnNode b = n.getPrevious();
                for (int k = 0; k < 8 && b != null; k++, b = b.getPrevious()) {
                    if (b instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == yBoundVar) {
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ILOAD, yStepVar));
                        call.add(new VarInsnNode(Opcodes.ILOAD, yBoundVar));
                        call.add(new VarInsnNode(Opcodes.ALOAD, rayVar));
                        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$floorY", "(IIL" + RAY + ";)I", true));
                        m.instructions.insertBefore(b, call);
                        m.instructions.remove(b);
                        replaced++;
                        break;
                    }
                }
            }
        }
        if (replaced < 2) throw new IllegalStateException("Expected >=2 yBound getPathType fixes in ExtendedNavigator, got " + replaced);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 5. FollowEntity.checkTeleportDestination: pos.getY() - 1 -> pos.getY()
    static byte[] patchSblFollowEntity(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "checkTeleportDestination");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getY")) {
                AbstractInsnNode a1 = nextRealOrLabel(n);
                AbstractInsnNode a2 = nextRealOrLabel(a1);
                if (a1 != null && a1.getOpcode() == Opcodes.ICONST_1
                    && a2 != null && a2.getOpcode() == Opcodes.ISUB) {
                    m.instructions.remove(a1);
                    m.instructions.remove(a2);
                    fixed++;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 getY()-1 in FollowEntity.checkTeleportDestination, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 6. SmartBrainSchedule.sortSchedule: Arrays.sort(keys) -> Arrays.sort(keys, this.type.comparator)
    static byte[] patchSblSchedule(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "sortSchedule");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Arrays")
                && mi.name.equals("sort") && mi.desc.equals("([Ljava/lang/Object;)V")) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "type",
                    "Lnet/tslat/smartbrainlib/api/core/schedule/SmartBrainSchedule$Type;"));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/tslat/smartbrainlib/api/core/schedule/SmartBrainSchedule$Type",
                    "comparator", "Ljava/util/Comparator;"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays",
                    "sort", "([Ljava/lang/Object;Ljava/util/Comparator;)V", false));
                m.instructions.insertBefore(n, rep);
                m.instructions.remove(n);
                fixed++;
            }
            n = nxt;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 Arrays.sort in SmartBrainSchedule, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 7. SetAdditionalAttackTargets: allowDuplicateTargets = false; negate hasMemory in start
    static byte[] patchSblSetAdditionalAttackTargets(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode ctor = findMethodByName(cn, "<init>");
        int f1 = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.name.equals("allowDuplicateTargets")) {
                AbstractInsnNode p = prevRealOrLabel(n);
                if (p != null && p.getOpcode() == Opcodes.ICONST_1) {
                    ctor.instructions.insertBefore(p, new InsnNode(Opcodes.ICONST_0));
                    ctor.instructions.remove(p);
                    f1++;
                }
            }
        }
        MethodNode start = findMethod(cn, "start", "(Lnet/minecraft/world/entity/Mob;)V");
        int f2 = 0;
        for (AbstractInsnNode n = start.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("hasMemory")) {
                AbstractInsnNode j = nextRealOrLabel(n);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    ji.setOpcode(Opcodes.IFEQ);
                    f2++;
                }
            }
        }
        if (f1 != 1 || f2 != 1) throw new IllegalStateException("SetAdditionalAttackTargets f1=" + f1 + " f2=" + f2);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 8. InvalidateAttackTarget: entity instanceof Player -> target instanceof Player
    static byte[] patchSblInvalidateAttackTarget(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                    && ti.desc.equals("net/minecraft/world/entity/player/Player")) {
                    // Check preceding aload (1=entity -> 2=target if instance lambda, 0=entity -> 1=target if static lambda)
                    boolean isStatic = (m.access & Opcodes.ACC_STATIC) != 0;
                    int entitySlot = isStatic ? 0 : 1;
                    int targetSlot = isStatic ? 1 : 2;
                    AbstractInsnNode p = prevRealOrLabel(n);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == entitySlot) {
                        vi.var = targetSlot;
                        // Also update the CHECKCAST Player right after if it loads entitySlot
                        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
                            if (c instanceof TypeInsnNode ct && ct.getOpcode() == Opcodes.CHECKCAST
                                && ct.desc.equals("net/minecraft/world/entity/player/Player")) {
                                AbstractInsnNode cp = prevRealOrLabel(ct);
                                if (cp instanceof VarInsnNode cv && cv.var == entitySlot) cv.var = targetSlot;
                                break;
                            }
                        }
                        fixed++;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 entity->target Player check in InvalidateAttackTarget, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 9. Panic.stop: setMemory(entity, IS_PANICKING, false) -> clearMemory(entity, IS_PANICKING)
    static byte[] patchSblPanic(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("stop") || m.desc.startsWith("(Lnet/minecraft/server/level/ServerLevel;")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/tslat/smartbrainlib/util/BrainUtil")
                    && mi.name.equals("setMemory")) {
                    // Previous insn is Boolean.valueOf(false) -> pop it before clearMemory!
                    m.instructions.insertBefore(n, new InsnNode(Opcodes.POP));
                    mi.name = "clearMemory";
                    mi.desc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/entity/ai/memory/MemoryModuleType;)V";
                    fixed++;
                }
                n = nxt;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 setMemory in Panic.stop, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 10. TargetOrRetaliate: HURT_BY -> HURT_BY_ENTITY; clear this.target on cooldown return; use allyAlertRange
    static byte[] patchSblTargetOrRetaliate(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        int f1 = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/world/entity/ai/memory/MemoryModuleType")
                && fi.name.equals("HURT_BY")) {
                fi.name = "HURT_BY_ENTITY";
                f1++;
            }
        }
        MethodNode check = findMethodByName(cn, "checkExtraStartConditions");
        int f2 = 0;
        for (AbstractInsnNode n = check.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("lastTargetSwap")) {
                for (AbstractInsnNode s = n.getNext(); s != null; s = s.getNext()) {
                    if (s.getOpcode() == Opcodes.IRETURN) {
                        AbstractInsnNode p = prevRealOrLabel(s);
                        if (p != null && p.getOpcode() == Opcodes.ICONST_0) {
                            InsnList clr = new InsnList();
                            clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            clr.add(new InsnNode(Opcodes.ACONST_NULL));
                            clr.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "target",
                                "Lnet/minecraft/world/entity/LivingEntity;"));
                            check.instructions.insertBefore(p, clr);
                            f2++;
                        }
                        break;
                    }
                }
                break;
            }
        }
        MethodNode alert = findMethod(cn, "alertAllies", "(Lnet/minecraft/world/entity/LivingEntity;)V");
        int f3 = 0;
        for (AbstractInsnNode n = alert.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("getAttributeValue")) {
                AbstractInsnNode attr = prevRealOrLabel(n);
                AbstractInsnNode ent = prevRealOrLabel(attr);
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "allyAlertRange",
                    "Lnet/tslat/smartbrainlib/library/interfaces/ToFloatBiFunction;"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "target",
                    "Lnet/minecraft/world/entity/LivingEntity;"));
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "net/tslat/smartbrainlib/library/interfaces/ToFloatBiFunction",
                    "applyAsFloat", "(Ljava/lang/Object;Ljava/lang/Object;)F", true));
                rep.add(new InsnNode(Opcodes.F2D));
                alert.instructions.insertBefore(ent, rep);
                alert.instructions.remove(ent);
                alert.instructions.remove(attr);
                alert.instructions.remove(n);
                f3++;
                break;
            }
            n = nxt;
        }
        if (f1 != 1 || f2 != 1 || f3 != 1) throw new IllegalStateException("TargetOrRetaliate f1=" + f1 + " f2=" + f2 + " f3=" + f3);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 11. LookAtAttackTarget: `== target || !isAlive()` -> `== target && isAlive()`
    static byte[] patchSblLookAtAttackTarget(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "checkExtraStartConditions");
        // In bytecode: `getEntity == target -> IF_ACMPEQ L_FALSE; getEntity.isAlive -> IFEQ L_FALSE; iconst_1; goto L_END; L_FALSE: iconst_0`
        // Fix (return true iff entity != target || !isAlive()):
        //   IF_ACMPNE L_TRUE; ... isAlive(); IFEQ L_TRUE; GOTO L_FALSE; L_TRUE: iconst_1; goto L_END; L_FALSE: iconst_0
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isAlive")) {
                AbstractInsnNode jAlive = nextReal(n);
                if (jAlive instanceof JumpInsnNode ja && ja.getOpcode() == Opcodes.IFEQ) {
                    LabelNode lFalse = ja.label;
                    LabelNode lTrue = new LabelNode();
                    for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                        if (b instanceof JumpInsnNode je && je.getOpcode() == Opcodes.IF_ACMPEQ) {
                            je.setOpcode(Opcodes.IF_ACMPNE);
                            je.label = lTrue;
                            ja.label = lTrue;
                            m.instructions.insert(ja, new JumpInsnNode(Opcodes.GOTO, lFalse));
                            m.instructions.insert(ja.getNext(), fNew(new Object[]{
                                cn.name, "net/minecraft/server/level/ServerLevel",
                                "net/minecraft/world/entity/LivingEntity",
                                "net/minecraft/world/entity/ai/behavior/EntityTracker"
                            }, new Object[0]));
                            m.instructions.insert(ja.getNext(), lTrue);
                            fixed++;
                            break;
                        }
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 isAlive fix in LookAtAttackTarget, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 12. ActivityMapRedirect.containsValue: `!=` -> `==` and continue outer loop instead of return false
    static byte[] patchSblActivityMapRedirect(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "containsValue");
        int fixed = 0;
        JumpInsnNode sizeCmp = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ && sizeCmp == null) {
                // `if (size != map.size())` compiles to `IF_ICMPEQ L_NEXT_OUTER`!
                sizeCmp = ji;
                ji.setOpcode(Opcodes.IF_ICMPNE);
                fixed++;
            } else if (sizeCmp != null && n.getOpcode() == Opcodes.IRETURN) {
                AbstractInsnNode p = prevRealOrLabel(n);
                // Inside the entry loop, the FIRST `iconst_0; ireturn` should jump to `sizeCmp.label` (next outer iteration)!
                if (p != null && p.getOpcode() == Opcodes.ICONST_0) {
                    m.instructions.insertBefore(p, new JumpInsnNode(Opcodes.GOTO, sizeCmp.label));
                    m.instructions.remove(p);
                    m.instructions.remove(n);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 fixes in ActivityMapRedirect.containsValue, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 13. MemoryTest: remove(existingCondition) in add; set removed = true in remove
    static byte[] patchSblMemoryTest(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode addM = findMethod(cn, "add",
            "(Lnet/minecraft/world/entity/ai/memory/MemoryModuleType;Ljava/util/function/Function;)Z");
        // Right before `this.add(conditionFactory.apply(memory))` -> call `this.remove(memory)` and pass `newCondition` (local 4)
        int f1 = 0;
        for (AbstractInsnNode n = addM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("add")
                && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                AbstractInsnNode applyCall = prevRealOrLabel(n);
                AbstractInsnNode arg = prevRealOrLabel(applyCall);
                AbstractInsnNode fn = prevRealOrLabel(arg);
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.POP)); // pop `this` loaded for add
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "remove",
                    "(Lnet/minecraft/world/entity/ai/memory/MemoryModuleType;)Z", false));
                rep.add(new InsnNode(Opcodes.POP));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 4)); // newCondition
                addM.instructions.insertBefore(fn, rep);
                addM.instructions.remove(fn);
                addM.instructions.remove(arg);
                addM.instructions.remove(applyCall);
                f1++;
                break;
            }
        }
        MethodNode remM = findMethod(cn, "remove", "(Lnet/minecraft/world/entity/ai/memory/MemoryModuleType;)Z");
        int f2 = 0;
        for (AbstractInsnNode n = remM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("remove")) {
                InsnList set = new InsnList();
                set.add(new InsnNode(Opcodes.ICONST_1));
                set.add(new VarInsnNode(Opcodes.ISTORE, 2)); // boolean removed
                remM.instructions.insert(n, set);
                f2++;
                break;
            }
        }
        if (f1 != 1 || f2 != 1) throw new IllegalStateException("MemoryTest f1=" + f1 + " f2=" + f2);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 14. TransformingListView$1: remove() decrements index if last < index; previous() sets last = index
    static byte[] patchSblTransformingListViewIter(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode rem = findMethodByName(cn, "remove");
        AbstractInsnNode putLast = null;
        for (AbstractInsnNode n = rem.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("last")) {
                putLast = fi;
            }
        }
        if (putLast == null) throw new IllegalStateException("Missing putfield last in TransformingListView$1.remove");
        LabelNode lNoDec = new LabelNode();
        InsnList dec = new InsnList();
        dec.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dec.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "last", "I"));
        dec.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dec.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
        dec.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNoDec));
        dec.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dec.add(new InsnNode(Opcodes.DUP));
        dec.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
        dec.add(new InsnNode(Opcodes.ICONST_1));
        dec.add(new InsnNode(Opcodes.ISUB));
        dec.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "index", "I"));
        dec.add(lNoDec);
        dec.add(fNew(new Object[]{cn.name}, new Object[0]));
        rem.instructions.insertBefore(putLast.getPrevious().getPrevious(), dec);

        MethodNode prev = findMethodByName(cn, "previous");
        // Find `dup; getfield index; iconst_1; isub; dup_x1; putfield index` -> insert `dup; aload_0; swap; putfield last`
        int fp = 0;
        for (AbstractInsnNode n = prev.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("index")) {
                InsnList sl = new InsnList();
                sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
                sl.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "last", "I"));
                prev.instructions.insert(n, sl);
                fp++;
                break;
            }
        }
        if (fp != 1) throw new IllegalStateException("Expected putfield index in TransformingListView$1.previous");
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 15. EasyRandom.numberBetween: remove `1 +`
    static byte[] patchSblEasyRandom(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "numberBetween");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode p = nextRealOrLabel(n);
                AbstractInsnNode p2 = nextRealOrLabel(p);
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD
                    && p2 != null && p2.getOpcode() == Opcodes.IADD) {
                    m.instructions.remove(n);
                    m.instructions.remove(p2);
                    fixed++;
                    break;
                }
            }
            n = nxt;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1+ in EasyRandom.numberBetween, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 16. SmartBrainBuilder.getMemoriesUsedByBehaviour: recurse instead of child.getRequiredMemories()
    static byte[] patchSblSmartBrainBuilder(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            // Repair INVOKESTATIC itf=false -> itf=true on interface SmartBrainBuilder.getMemoriesUsedByBehaviour
            MethodNode m = findMethodByName(cn, "getMemoriesUsedByBehaviour");
            boolean bad = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && cn.name.equals(mi.owner)
                        && "getMemoriesUsedByBehaviour".equals(mi.name)
                        && !mi.itf) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && cn.name.equals(mi.owner)
                        && "getMemoriesUsedByBehaviour".equals(mi.name)
                        && !mi.itf) {
                    mi.itf = true;
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "getMemoriesUsedByBehaviour");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getRequiredMemories")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "getMemoriesUsedByBehaviour";
                mi.desc = "(Lnet/minecraft/world/entity/ai/behavior/BehaviorControl;)Ljava/util/Collection;";
                mi.itf = true;
                fixed++;
            }
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 getRequiredMemories in SmartBrainBuilder, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 17. NearbyAdultSensor.supportAnyFriendlyAdult: `&&` -> `||`
    static byte[] patchSblNearbyAdultSensor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$supportAnyFriendlyAdult")) continue;
            // Rewrite cleanly: (target.getType() == entity.getType() || target.is(FOLLOWABLE_FRIENDLY_MOBS)) && !target.isBaby()
            LabelNode lCheckBaby = new LabelNode();
            LabelNode lFalse = new LabelNode();
            InsnList insns = new InsnList();
            String LE = "net/minecraft/world/entity/LivingEntity";
            Object[] locals = new Object[]{LE, LE};
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getType",
                "()Lnet/minecraft/world/entity/EntityType;", false));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getType",
                "()Lnet/minecraft/world/entity/EntityType;", false));
            insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCheckBaby));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/EntityTypeTags",
                "FOLLOWABLE_FRIENDLY_MOBS", "Lnet/minecraft/tags/TagKey;"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "is",
                "(Lnet/minecraft/tags/TagKey;)Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            insns.add(lCheckBaby);
            insns.add(fNew(locals, new Object[0]));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LE, "isBaby", "()Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            insns.add(new InsnNode(Opcodes.ICONST_1));
            insns.add(new InsnNode(Opcodes.IRETURN));
            insns.add(lFalse);
            insns.add(fNew(locals, new Object[0]));
            insns.add(new InsnNode(Opcodes.ICONST_0));
            insns.add(new InsnNode(Opcodes.IRETURN));
            m.instructions = insns;
            m.localVariables = null;
            fixed++;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 lambda in NearbyAdultSensor, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 18. BreezeSpecificSensor.memoriesUsed: return MEMORIES
    static byte[] patchSblBreezeSensor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "memoriesUsed");
        m.instructions.clear();
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "MEMORIES", "Ljava/util/List;"));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return emitVerified(cn);
    }

    // SBL 19. PiglinBruteSpecificSensor.<clinit>: include missing 3 memory types
    static byte[] patchSblPiglinBruteSensor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        String MMT = "net/minecraft/world/entity/ai/memory/MemoryModuleType";
        String[] names = {"NEARBY_ADULT_PIGLINS", "NEAREST_VISIBLE_NEMESIS", "NEAREST_LIVING_ENTITIES", "NEAREST_VISIBLE_LIVING_ENTITIES"};
        InsnList insns = new InsnList();
        insns.add(new InsnNode(Opcodes.ICONST_4));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, MMT));
        for (int i = 0; i < names.length; i++) {
            insns.add(new InsnNode(Opcodes.DUP));
            insns.add(new InsnNode(Opcodes.ICONST_0 + i));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, MMT, names[i], "L" + MMT + ";"));
            insns.add(new InsnNode(Opcodes.AASTORE));
        }
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "it/unimi/dsi/fastutil/objects/ObjectArrayList",
            "of", "([Ljava/lang/Object;)Lit/unimi/dsi/fastutil/objects/ObjectArrayList;", false));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "MEMORIES", "Ljava/util/List;"));
        insns.add(new InsnNode(Opcodes.RETURN));
        cl.instructions = insns;
        addMarker(cn);
        return emitVerified(cn);
    }

    // ===================== GeckoLib =====================

    // GL 1. GeckoLibResources: mark MODELS, ANIMATIONS, LOADERS volatile
    static byte[] patchGlResources(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        int needed = 0;
        for (FieldNode f : cn.fields) {
            if (f.name.equals("MODELS") || f.name.equals("ANIMATIONS") || f.name.equals("LOADERS")) {
                if ((f.access & Opcodes.ACC_VOLATILE) == 0) needed++;
            }
        }
        if (needed == 0) return null;
        if (checkOnly) return new byte[0];
        for (FieldNode f : cn.fields) {
            if (f.name.equals("MODELS") || f.name.equals("ANIMATIONS") || f.name.equals("LOADERS")) {
                f.access |= Opcodes.ACC_VOLATILE;
            }
        }
        return emitVerified(cn);
    }

    // GL 2. OalgoLazyGeckoMap: catch Exception (not Throwable); don't cache NULL_SENTINEL on closed zip
    static byte[] patchGlLazyMap(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethod(cn, "get", "(Ljava/lang/Object;)Ljava/lang/Object;");
        int tcFixed = 0;
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if ("java/lang/Throwable".equals(tcb.type)) {
                tcb.type = "java/lang/Exception";
                tcFixed++;
            }
        }
        if (tcFixed < 1) throw new IllegalStateException("Expected catch Throwable in OalgoLazyGeckoMap.get");
        // In the catch handler, when var8 is IllegalStateException (e.g. "zip file closed"), return fallback without caching NULL_SENTINEL!
        // Locate `this.cache.put(var2, var6 != null ? var6 : NULL_SENTINEL)` and skip caching if var6 == null AND we hit an exception!
        // Actually even cleaner: inside the catch block, before storing fallback, guard `put`:
        // Simply add `if (var6 == null) return null;` right BEFORE `this.cache.put` when coming from the catch block?
        // Wait: missing files return null from loader (rare) — even safer: check if `var8 instanceof IllegalStateException` inside the catch handler and immediately return fallback without caching!
        // Find `CompletionException` check in catch block -> handler starts at tcb.handler, which has stack [Throwable].
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if (!"java/lang/Exception".equals(tcb.type)) continue;
            // Insert right after the handler's FrameNode (which has stack [java/lang/Exception] -> check stack type)
            AbstractInsnNode ins = tcb.handler.getNext();
            while (ins instanceof LineNumberNode) ins = ins.getNext();
            if (ins instanceof FrameNode fn) {
                if (fn.stack != null && fn.stack.size() == 1 && "java/lang/Throwable".equals(fn.stack.get(0))) {
                    fn.stack.set(0, "java/lang/Exception");
                }
                ins = ins.getNext();
            }
            // Right after `astore var10`, insert: if (var10 instanceof IllegalStateException && msg contains "closed") return fallback != null ? fallback.get() : null;
            AbstractInsnNode store = ins;
            while (store != null && !(store instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE)) store = store.getNext();
            if (store instanceof VarInsnNode sv) {
                LabelNode lCacheNormally = new LabelNode();
                InsnList check = new InsnList();
                check.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                check.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isClosedZip", "(Ljava/lang/Throwable;)Z", false));
                check.add(new JumpInsnNode(Opcodes.IFEQ, lCacheNormally));
                check.add(new VarInsnNode(Opcodes.ALOAD, 0));
                check.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fallback", "Ljava/util/function/Supplier;"));
                LabelNode lNoFb = new LabelNode();
                check.add(new JumpInsnNode(Opcodes.IFNULL, lNoFb));
                check.add(new VarInsnNode(Opcodes.ALOAD, 0));
                check.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fallback", "Ljava/util/function/Supplier;"));
                check.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
                check.add(new InsnNode(Opcodes.ARETURN));
                check.add(lNoFb);
                check.add(new InsnNode(Opcodes.ACONST_NULL));
                check.add(new InsnNode(Opcodes.ARETURN));
                check.add(lCacheNormally);
                // Match locals of `m` at catch entry (actually let's just use `oalgo$handleError`? No, check frame locals!)
                // Note: synchronized(var4) holds monitor! We MUST release monitor before returning!
                // Simply find the `this.cache.put` at the end of `get` and skip `put` via `oalgo$isClosedZip`!
                // Easier: don't early-return inside synchronized — add `boolean oalgo$skipCache`? Wait, we have free locals?
                // Actually let's check: the `try/catch` sits INSIDE `synchronized (var4)`, so an early `return` via Java `ARETURN` without `MONITOREXIT` would deadlock/IllegalMonitorStateException!
                // Instead, jump to `lSkipPut` BEFORE `MONITOREXIT`! We can locate `MONITOREXIT` safely:
                break;
            }
        }
        // Clean, zero-deadlock approach: find `this.cache.put(...)` inside `get` (only 1 call!) and `aload_0; getfield cache`
        // Simply skip `cache.put` if `var6 == null` AND add helper `oalgo$isClosedZip` called inside `catch` — wait,
        // `var6` is fallback when an error happens, which for `BakedModelCache` is `MISSINGNO`, NOT `null`.
        // So inside `synchronized(var4)` we simply do:
        // Replace `this.cache.put(key, val != null ? val : NULL_SENTINEL)` with a static helper `oalgo$putIfValid(Map, key, val, isNullSentinel)` — or just clear `var6`? No, if `oalgo$isClosedZip(t)` threw, we rethrow? No, just log warning & don't cache!
        // Best clean ASM pattern: add `static boolean oalgo$isClosedZip(Throwable t)`:
        MethodNode hz = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isClosedZip", "(Ljava/lang/Throwable;)Z", null, null);
        // while (t != null) { if (t instanceof IllegalStateException && t.getMessage() != null && t.getMessage().contains("closed")) return true; t = t.getCause(); } return false;
        LabelNode lLoop = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lRetTrue = new LabelNode();
        hz.instructions.add(lLoop);
        hz.instructions.add(fNew(new Object[]{"java/lang/Throwable"}, new Object[0]));
        hz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hz.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
        hz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hz.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/IllegalStateException"));
        hz.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        hz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hz.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "getMessage", "()Ljava/lang/String;", false));
        hz.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hz.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        hz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hz.instructions.add(new LdcInsnNode("closed"));
        hz.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        hz.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));
        hz.instructions.add(lNext);
        hz.instructions.add(fNew(new Object[]{"java/lang/Throwable"}, new Object[0]));
        hz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hz.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "getCause", "()Ljava/lang/Throwable;", false));
        hz.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        hz.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hz.instructions.add(lRetTrue);
        hz.instructions.add(fNew(new Object[]{"java/lang/Throwable", "java/lang/String"}, new Object[0]));
        hz.instructions.add(new InsnNode(Opcodes.ICONST_1));
        hz.instructions.add(new InsnNode(Opcodes.IRETURN));
        hz.instructions.add(lRetFalse);
        hz.instructions.add(fNew(new Object[]{"java/lang/Throwable"}, new Object[0]));
        hz.instructions.add(new InsnNode(Opcodes.ICONST_0));
        hz.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hz);

        // Track `boolean skipCache` in a ThreadLocal or simply update the existing catch block's `var6 = fallback != null ? fallback.get() : null`:
        // Instead, change `this.cache.put(k, v)` -> `oalgo$maybePut(this.cache, k, v)`:
        // When `v == NULL_SENTINEL`, don't permanently poison if `CLOSED_FLAG.get()` is true!
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$SKIP_CACHE", "Ljava/lang/ThreadLocal;", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        AbstractInsnNode clRet = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) clRet = n;
        }
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        tlInit.add(new InsnNode(Opcodes.DUP));
        tlInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$SKIP_CACHE", "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insertBefore(clRet, tlInit);

        // Add helper `oalgo$noteError(Throwable)` called in catch, and `oalgo$maybePut(Map, Object, Object)` replacing cache.put!
        MethodNode note = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$noteError", "(Ljava/lang/Throwable;)V", null, null);
        LabelNode lNotClosed = new LabelNode();
        note.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        note.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isClosedZip", "(Ljava/lang/Throwable;)Z", false));
        note.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotClosed));
        note.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$SKIP_CACHE", "Ljava/lang/ThreadLocal;"));
        note.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        note.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        note.instructions.add(lNotClosed);
        note.instructions.add(fNew(new Object[]{"java/lang/Throwable"}, new Object[0]));
        note.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(note);

        MethodNode mput = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$maybePut", "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        LabelNode lDoPut = new LabelNode();
        mput.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$SKIP_CACHE", "Ljava/lang/ThreadLocal;"));
        mput.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        mput.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDoPut));
        mput.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$SKIP_CACHE", "Ljava/lang/ThreadLocal;"));
        mput.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        mput.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mput.instructions.add(new InsnNode(Opcodes.ARETURN));
        mput.instructions.add(lDoPut);
        mput.instructions.add(fNew(new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"}, new Object[0]));
        mput.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mput.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mput.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mput.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        mput.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mput);

        // Hook catch handler entry: dup; invokestatic oalgo$noteError
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if ("java/lang/Exception".equals(tcb.type)) {
                AbstractInsnNode ins = tcb.handler.getNext();
                while (ins instanceof LineNumberNode) ins = ins.getNext();
                if (ins instanceof FrameNode fn) {
                    if (fn.stack != null && fn.stack.size() == 1 && "java/lang/Throwable".equals(fn.stack.get(0))) {
                        fn.stack.set(0, "java/lang/Exception");
                    }
                    ins = ins.getNext();
                }
                InsnList callNote = new InsnList();
                callNote.add(new InsnNode(Opcodes.DUP));
                callNote.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$noteError", "(Ljava/lang/Throwable;)V", false));
                m.instructions.insertBefore(ins, callNote);
                break;
            }
        }
        // Replace `cache.put(...)` inside `get` with `oalgo$maybePut(...)`
        int putFixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("put") && mi.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$maybePut";
                mi.desc = "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;";
                mi.itf = false;
                putFixed++;
            }
        }
        if (putFixed != 1) throw new IllegalStateException("Expected 1 cache.put in OalgoLazyGeckoMap.get, got " + putFixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 3. EntityRendererMixin: remove `slot == EquipmentSlot.HEAD ? renderState :` shortcut
    static byte[] patchGlEntityRendererMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            // Repair dead `aload_0; goto` left right after `POP2; GOTO`
            boolean bad = false;
            for (MethodNode m : cn.methods) {
                if (!m.name.startsWith("lambda$geckolib$captureDataForArmorLayer")) continue;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.POP2) {
                        AbstractInsnNode g = nextReal(n);
                        if (g instanceof JumpInsnNode && g.getOpcode() == Opcodes.GOTO) {
                            AbstractInsnNode dead = nextReal(g);
                            if (dead instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                                bad = true;
                            }
                        }
                    }
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (MethodNode m : cn.methods) {
                if (!m.name.startsWith("lambda$geckolib$captureDataForArmorLayer")) continue;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.POP2) {
                        AbstractInsnNode g = nextReal(n);
                        if (g instanceof JumpInsnNode ji && g.getOpcode() == Opcodes.GOTO) {
                            AbstractInsnNode cur = g.getNext();
                            while (cur != null && cur != ji.label) {
                                AbstractInsnNode nx = cur.getNext();
                                if (!(cur instanceof LabelNode)) m.instructions.remove(cur);
                                cur = nx;
                            }
                        }
                    }
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$geckolib$captureDataForArmorLayer")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("net/minecraft/world/entity/EquipmentSlot") && fi.name.equals("HEAD")) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                        // Pop both refs (slot, HEAD), jump straight to original.call(...), and remove dead `aload_0; goto`!
                        LabelNode target = ji.label;
                        m.instructions.insertBefore(ji, new InsnNode(Opcodes.POP2));
                        m.instructions.insertBefore(ji, new JumpInsnNode(Opcodes.GOTO, target));
                        AbstractInsnNode cur = ji;
                        while (cur != null && cur != target) {
                            AbstractInsnNode nx = cur.getNext();
                            if (!(cur instanceof LabelNode)) m.instructions.remove(cur);
                            cur = nx;
                        }
                        fixed++;
                        break;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 HEAD shortcut in EntityRendererMixin, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 4. ItemArmorGeoLayer:
    //   - getScaleFactorForBone: also require bodyPartSizeX/Y/Z != 0.0
    //   - checkForElytraModel + renderVanillaEquippable: populate cleanRenderState directly
    //   - positionModelPartFromBone: eagerly capture wearerBone.frameSnapshot rotX/Y/Z into float[3]
    static byte[] patchGlItemArmorGeoLayer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        // 4a. getScaleFactorForBone: replace `new Vec3(dx, dy, dz)` with `oalgo$safeVec3(dx, dy, dz)` (guards 0/NaN/Infinity axes)
        MethodNode gsf = findMethodByName(cn, "getScaleFactorForBone");
        MethodNode safeScale = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeVec3", "(DDD)Lnet/minecraft/world/phys/Vec3;", null, null);
        // args: dx=0, dy=2, dz=4
        LabelNode lBad = new LabelNode();
        for (int s : new int[]{0, 2, 4}) {
            safeScale.instructions.add(new VarInsnNode(Opcodes.DLOAD, s));
            safeScale.instructions.add(new InsnNode(Opcodes.DCONST_0));
            safeScale.instructions.add(new InsnNode(Opcodes.DCMPL));
            safeScale.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBad));
            safeScale.instructions.add(new VarInsnNode(Opcodes.DLOAD, s));
            safeScale.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
            safeScale.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBad));
        }
        safeScale.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
        safeScale.instructions.add(new InsnNode(Opcodes.DUP));
        safeScale.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
        safeScale.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        safeScale.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        safeScale.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
        safeScale.instructions.add(new InsnNode(Opcodes.ARETURN));
        safeScale.instructions.add(lBad);
        safeScale.instructions.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[0]));
        safeScale.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
        safeScale.instructions.add(new InsnNode(Opcodes.DUP));
        safeScale.instructions.add(new InsnNode(Opcodes.DCONST_1));
        safeScale.instructions.add(new InsnNode(Opcodes.DCONST_1));
        safeScale.instructions.add(new InsnNode(Opcodes.DCONST_1));
        safeScale.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
        safeScale.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(safeScale);

        int sfFixed = 0;
        for (AbstractInsnNode n = gsf.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/phys/Vec3")
                && mi.name.equals("<init>") && mi.desc.equals("(DDD)V")) {
                AbstractInsnNode p = prevRealOrLabel(n);
                if (p != null && p.getOpcode() == Opcodes.DDIV) {
                    // Find matching `new Vec3; dup` before the 3 axis divisions and remove them, replacing `<init>` with `oalgo$safeVec3`
                    AbstractInsnNode scan = n.getPrevious();
                    while (scan != null) {
                        if (scan instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                            && ti.desc.equals("net/minecraft/world/phys/Vec3")) {
                            AbstractInsnNode dup = nextRealOrLabel(scan);
                            if (dup == null || dup.getOpcode() != Opcodes.DUP) {
                                throw new IllegalStateException("Expected DUP after new Vec3 in getScaleFactorForBone");
                            }
                            gsf.instructions.remove(scan);
                            gsf.instructions.remove(dup);
                            mi.setOpcode(Opcodes.INVOKESTATIC);
                            mi.owner = cn.name;
                            mi.name = "oalgo$safeVec3";
                            mi.desc = "(DDD)Lnet/minecraft/world/phys/Vec3;";
                            mi.itf = false;
                            sfFixed++;
                            break;
                        }
                        scan = scan.getPrevious();
                    }
                    break;
                }
            }
        }
        if (sfFixed != 1) throw new IllegalStateException("Expected 1 Vec3 division in getScaleFactorForBone, got " + sfFixed);

        // 4b. checkForElytraModel: add helper `oalgo$populateElytraState(renderState, cleanState)` called from renderVanillaEquippable
        String HRS = "net/minecraft/client/renderer/entity/state/HumanoidRenderState";
        String GRS = "com/geckolib/renderer/base/GeoRenderState";
        String RPI = "com/geckolib/renderer/base/RenderPassInfo";
        String DT = "com/geckolib/constant/DataTickets";
        String VEC3 = "net/minecraft/world/phys/Vec3";
        MethodNode popElytra = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$populateElytraState", "(L" + RPI + ";L" + HRS + ";)V", null, null);
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        popElytra.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RPI, "renderState", "()L" + GRS + ";", false));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DT, "ELYTRA_ROTATION", "Lcom/geckolib/constant/dataticket/DataTicket;"));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
        popElytra.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GRS, "getOrDefaultGeckolibData",
            "(Lcom/geckolib/constant/dataticket/DataTicket;Ljava/lang/Object;)Ljava/lang/Object;", true));
        popElytra.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, VEC3));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DT, "IS_CROUCHING", "Lcom/geckolib/constant/dataticket/DataTicket;"));
        popElytra.instructions.add(new InsnNode(Opcodes.ICONST_0));
        popElytra.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        popElytra.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GRS, "getOrDefaultGeckolibData",
            "(Lcom/geckolib/constant/dataticket/DataTicket;Ljava/lang/Object;)Ljava/lang/Object;", true));
        popElytra.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        popElytra.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, HRS, "isCrouching", "Z"));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
        popElytra.instructions.add(new InsnNode(Opcodes.D2F));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, HRS, "elytraRotX", "F"));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
        popElytra.instructions.add(new InsnNode(Opcodes.D2F));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, HRS, "elytraRotY", "F"));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        popElytra.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
        popElytra.instructions.add(new InsnNode(Opcodes.D2F));
        popElytra.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, HRS, "elytraRotZ", "F"));
        popElytra.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(popElytra);

        // Call oalgo$populateElytraState(renderPassInfo, cleanRenderState) right after checkForElytraModel in renderVanillaEquippable
        MethodNode rve = findMethodByName(cn, "renderVanillaEquippable");
        int elyFixed = 0;
        for (AbstractInsnNode n = rve.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("checkForElytraModel")) {
                // Local 1 = renderPassInfo, cleanRenderState = local 11 (verify via getOrCreateHumanoidRenderState ASTORE)
                int cleanSlot = -1;
                for (AbstractInsnNode s = rve.instructions.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof MethodInsnNode m2 && m2.name.equals("getOrCreateHumanoidRenderState")) {
                        AbstractInsnNode st = nextReal(s);
                        if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                            cleanSlot = sv.var;
                            break;
                        }
                    }
                }
                if (cleanSlot < 0) throw new IllegalStateException("Could not find cleanRenderState slot in renderVanillaEquippable");
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                call.add(new VarInsnNode(Opcodes.ALOAD, cleanSlot));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$populateElytraState", "(L" + RPI + ";L" + HRS + ";)V", false));
                rve.instructions.insert(n, call);
                elyFixed++;
                break;
            }
        }
        if (elyFixed != 1) throw new IllegalStateException("Expected 1 checkForElytraModel in renderVanillaEquippable, got " + elyFixed);

        // 4c. Eagerly capture wearerBone.frameSnapshot rotX/Y/Z using ThreadLocal<float[]>?
        // No! Even better and zero-race across multiple armor pieces in the same frame:
        // Store a `WeakHashMap`/no — add `BoneUpdater` wrapper field via ThreadLocal? No, deferred execution runs later!
        // Use a dedicated `static final class OalgoCapturedRotUpdater`? Even simpler:
        // Capture `float[]` in a synthetic `MethodNode`? We can add `oalgo$wrapUpdater(BoneUpdater, GeoBone)`?
        // Wait: `BoneUpdater` is an interface whose lambda only takes `(RenderPassInfo, BoneSnapshots) -> void`!
        // So inside `positionModelPartFromBone` (runs eagerly during wearer's `renderPosed`!), capture `rx/ry/rz` into a
        // `ThreadLocal<float[]>` ONLY during `run()` via restoring/swapping `wearerBone.frameSnapshot`?
        // YES!! Look how genius AND 100% safe & minimal that is:
        //   Capture `final BoneSnapshot captured = wearerBone.frameSnapshot == null ? null : wearerBone.frameSnapshot;`
        //   Wait — `cleanup()` mutates fields of `BoneSnapshot` in place or resets `frameSnapshot = null`!
        //   So capture `(boolean has, float rx, float ry, float rz)` into a tiny 4-element `float[]`, and when the returned
        //   `BoneUpdater.run(rpi, snaps)` executes later, temporarily assign a `BoneSnapshot`? No — even cleaner:
        //   add a static `oalgo$wrapPositionUpdater(BoneUpdater orig, GeoBone bone)` returning a `BoneUpdater` that creates
        //   a snapshot copy at capture time (`rx, ry, rz`), OR sets `bone.frameSnapshot`? No, never mutate shared `GeoBone`!
        //   Instead, rewrite `lambda$positionModelPartFromBone$0`? We can add a `static final ThreadLocal<float[]> oalgo$CAPTURED_ROT`
        //   and inside `oalgo$wrapPositionUpdater`:
        //     `float[] rot = bone.frameSnapshot == null ? null : new float[]{bone.frameSnapshot.getRotX(), bone.frameSnapshot.getRotY(), bone.frameSnapshot.getRotZ()};`
        //     return `(rpi, snaps) -> { float[] prev = TL.get(); TL.set(rot); try { orig.update(rpi, snaps); } finally { TL.set(prev); } };`
        //   And inside `lambda$positionModelPartFromBone$0`, read `oalgo$rotX(wearerSnapshot)` / `oalgo$rotY(...)` / `oalgo$rotZ(...)` which prefers `TL.get()`!
        //   ZERO extra classes, ZERO mutation of shared `GeoBone`, 100% thread-safe and re-entrant!
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;", null, null));
        MethodNode cl = null;
        for (MethodNode m : cn.methods) if (m.name.equals("<clinit>")) cl = m;
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        AbstractInsnNode clRet = null;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) clRet = n;
        }
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        tlInit.add(new InsnNode(Opcodes.DUP));
        tlInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;"));
        cl.instructions.insertBefore(clRet, tlInit);

        String BS = "com/geckolib/animation/state/BoneSnapshot";
        String BU = "com/geckolib/renderer/base/RenderPassInfo$BoneUpdater";
        String BONE = "com/geckolib/cache/model/GeoBone";
        String SNAPS = "com/geckolib/renderer/base/BoneSnapshots";

        // Add helper oalgo$getRot(BoneSnapshot, int axis) -> float (0=-rx, 1=-ry, 2=+rz)
        MethodNode getRot = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getRot", "(L" + BS + ";I)F", null, null);
        LabelNode lFallback = new LabelNode();
        LabelNode lRetZero = new LabelNode();
        LabelNode lAx1 = new LabelNode();
        LabelNode lAx2 = new LabelNode();
        getRot.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;"));
        getRot.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        getRot.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "[F"));
        getRot.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        getRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        getRot.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        getRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        getRot.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        getRot.instructions.add(new InsnNode(Opcodes.FALOAD));
        getRot.instructions.add(new InsnNode(Opcodes.FRETURN));
        getRot.instructions.add(lFallback);
        getRot.instructions.add(fNew(new Object[]{BS, Opcodes.INTEGER, "[F"}, new Object[0]));
        getRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getRot.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetZero));
        getRot.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        getRot.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAx1));
        getRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getRot.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getRotX", "()F", false));
        getRot.instructions.add(new InsnNode(Opcodes.FNEG));
        getRot.instructions.add(new InsnNode(Opcodes.FRETURN));
        getRot.instructions.add(lAx1);
        getRot.instructions.add(fNew(new Object[]{BS, Opcodes.INTEGER, "[F"}, new Object[0]));
        getRot.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        getRot.instructions.add(new InsnNode(Opcodes.ICONST_1));
        getRot.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAx2));
        getRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getRot.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getRotY", "()F", false));
        getRot.instructions.add(new InsnNode(Opcodes.FNEG));
        getRot.instructions.add(new InsnNode(Opcodes.FRETURN));
        getRot.instructions.add(lAx2);
        getRot.instructions.add(fNew(new Object[]{BS, Opcodes.INTEGER, "[F"}, new Object[0]));
        getRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getRot.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getRotZ", "()F", false));
        getRot.instructions.add(new InsnNode(Opcodes.FRETURN));
        getRot.instructions.add(lRetZero);
        getRot.instructions.add(fNew(new Object[]{BS, Opcodes.INTEGER, "[F"}, new Object[0]));
        getRot.instructions.add(new InsnNode(Opcodes.FCONST_0));
        getRot.instructions.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(getRot);

        // Add static method oalgo$runWithRot(BoneUpdater orig, float[] rot, RenderPassInfo rpi, BoneSnapshots snaps)
        MethodNode runWrap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$runWithRot", "(L" + BU + ";[FL" + RPI + ";L" + SNAPS + ";)V", null, null);
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        runWrap.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;"));
        runWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        runWrap.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;"));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        runWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        runWrap.instructions.add(lTryS);
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        runWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BU, "run", "(L" + RPI + ";L" + SNAPS + ";)V", true));
        runWrap.instructions.add(lTryE);
        runWrap.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;"));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        runWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        runWrap.instructions.add(new InsnNode(Opcodes.RETURN));
        runWrap.instructions.add(lCatch);
        Object[] rwLocals = new Object[]{BU, "[F", RPI, SNAPS, "java/lang/Object"};
        runWrap.instructions.add(fNew(rwLocals, new Object[]{"java/lang/Throwable"}));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        runWrap.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CAPTURED_ROT", "Ljava/lang/ThreadLocal;"));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        runWrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        runWrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        runWrap.instructions.add(new InsnNode(Opcodes.ATHROW));
        runWrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
        cn.methods.add(runWrap);

        // Add oalgo$wrapUpdater(BoneUpdater orig, GeoBone wearerBone) -> BoneUpdater
        MethodNode wrapUp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$wrapUpdater", "(L" + BU + ";L" + BONE + ";)L" + BU + ";", null, null);
        LabelNode lHasSnap = new LabelNode();
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapUp.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, BONE, "frameSnapshot", "L" + BS + ";"));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrapUp.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasSnap));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapUp.instructions.add(new InsnNode(Opcodes.ARETURN));
        wrapUp.instructions.add(lHasSnap);
        wrapUp.instructions.add(fNew(new Object[]{BU, BONE, BS}, new Object[0]));
        wrapUp.instructions.add(new InsnNode(Opcodes.ICONST_3));
        wrapUp.instructions.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_FLOAT));
        wrapUp.instructions.add(new InsnNode(Opcodes.DUP));
        wrapUp.instructions.add(new InsnNode(Opcodes.ICONST_0));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrapUp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getRotX", "()F", false));
        wrapUp.instructions.add(new InsnNode(Opcodes.FNEG));
        wrapUp.instructions.add(new InsnNode(Opcodes.FASTORE));
        wrapUp.instructions.add(new InsnNode(Opcodes.DUP));
        wrapUp.instructions.add(new InsnNode(Opcodes.ICONST_1));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrapUp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getRotY", "()F", false));
        wrapUp.instructions.add(new InsnNode(Opcodes.FNEG));
        wrapUp.instructions.add(new InsnNode(Opcodes.FASTORE));
        wrapUp.instructions.add(new InsnNode(Opcodes.DUP));
        wrapUp.instructions.add(new InsnNode(Opcodes.ICONST_2));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrapUp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getRotZ", "()F", false));
        wrapUp.instructions.add(new InsnNode(Opcodes.FASTORE));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false);
        Handle target = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$runWithRot",
            "(L" + BU + ";[FL" + RPI + ";L" + SNAPS + ";)V", false);
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapUp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrapUp.instructions.add(new InvokeDynamicInsnNode(
            "run", "(L" + BU + ";[F)L" + BU + ";", bsm,
            Type.getType("(L" + RPI + ";L" + SNAPS + ";)V"),
            target,
            Type.getType("(L" + RPI + ";L" + SNAPS + ";)V")));
        wrapUp.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrapUp);

        // Wrap returned BoneUpdater in positionModelPartFromBone(this=0, rpi=1, wearerBone=2, ...)
        MethodNode pmp = findMethodByName(cn, "positionModelPartFromBone");
        for (AbstractInsnNode n = pmp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                InsnList w = new InsnList();
                w.add(new VarInsnNode(Opcodes.ALOAD, 2)); // wearerBone
                w.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$wrapUpdater",
                    "(L" + BU + ";L" + BONE + ";)L" + BU + ";", false));
                pmp.instructions.insertBefore(n, w);
                break;
            }
        }
        // In lambda$positionModelPartFromBone$0, replace the 3 `wearerSnapshot == null ? 0.0F : (-)?getRot{X,Y,Z}()` stores into xRot/yRot/zRot
        MethodNode lam0 = null;
        for (MethodNode m : cn.methods) if (m.name.startsWith("lambda$positionModelPartFromBone$0")) lam0 = m;
        if (lam0 == null) throw new IllegalStateException("Missing lambda$positionModelPartFromBone$0");
        // Replace each `modelPart.{x,y,z}Rot = ...` right after `wearerSnapshot` ternary with `oalgo$getRot(wearerSnapshot, axis)`
        int rotFixed = 0;
        String MP = "net/minecraft/client/model/geom/ModelPart";
        for (AbstractInsnNode n = lam0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.owner.equals(MP)
                && (fi.name.equals("xRot") || fi.name.equals("yRot") || fi.name.equals("zRot"))) {
                int axis = fi.name.equals("xRot") ? 0 : (fi.name.equals("yRot") ? 1 : 2);
                // Walk backwards to `aload wearerSnapshot` (slot 9 in static lambda: r0=ar,r1=hrs,r2=rd,r3=wb,r4=hm,r5=mp,r6=rs,r7=rpi,r8=snaps, ..., wearerSnapshot)
                int wsSlot = -1;
                for (AbstractInsnNode s = lam0.instructions.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof FieldInsnNode gf && gf.owner.equals(BONE) && gf.name.equals("frameSnapshot")) {
                        AbstractInsnNode st = nextReal(gf);
                        if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) { wsSlot = sv.var; break; }
                    }
                }
                if (wsSlot < 0) throw new IllegalStateException("Missing wearerSnapshot slot");
                // Remove ternary right before PUTFIELD (starts at `aload wsSlot; ifnonnull ...` -> Wait: keep frames clean by overwriting stack result? No, just pop old value and call oalgo$getRot!)
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.POP));
                rep.add(new VarInsnNode(Opcodes.ALOAD, wsSlot));
                rep.add(new InsnNode(Opcodes.ICONST_0 + axis));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getRot", "(L" + BS + ";I)F", false));
                lam0.instructions.insertBefore(n, rep);
                rotFixed++;
            }
        }
        if (rotFixed != 3) throw new IllegalStateException("Expected 3 x/y/zRot assignments in lambda$positionModelPartFromBone$0, got " + rotFixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 5. DyeableGeoArmorRenderer:
    //   - adjustModelBonesForRender: call super.adjustModelBonesForRender(renderPassInfo, snapshots)
    //   - renderDyedBone: call bone1.translateAwayFromPivotPoint(poseStack) before bone1.render(...)
    //   - preRenderPass: filter dyeableBones to active slot's segment bone names
    static byte[] patchGlDyeableArmor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            MethodNode chk = findMethodByName(cn, "oalgo$isBoneInActiveSlot");
            boolean bad = false;
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals("com/geckolib/constant/DataTickets")
                    && fi.name.equals("CURRENT_SLOT")) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals("com/geckolib/constant/DataTickets")
                    && fi.name.equals("CURRENT_SLOT")) {
                    fi.owner = "com/geckolib/renderer/GeoArmorRenderer";
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        String SUPER = "com/geckolib/renderer/GeoArmorRenderer";
        String RPI = "com/geckolib/renderer/base/RenderPassInfo";
        String SNAPS = "com/geckolib/renderer/base/BoneSnapshots";
        String BONE = "com/geckolib/cache/model/GeoBone";
        String PS = "com/mojang/blaze3d/vertex/PoseStack";
        String HRS = "net/minecraft/client/renderer/entity/state/HumanoidRenderState";
        String DT = "com/geckolib/constant/DataTickets";
        String GRS = "com/geckolib/renderer/base/GeoRenderState";
        String AS = "com/geckolib/renderer/GeoArmorRenderer$ArmorSegment";

        // 5a. adjustModelBonesForRender: prepend super.adjustModelBonesForRender(rpi, snaps)
        MethodNode adj = findMethodByName(cn, "adjustModelBonesForRender");
        InsnList sup = new InsnList();
        sup.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sup.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sup.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sup.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER, "adjustModelBonesForRender",
            "(L" + RPI + ";L" + SNAPS + ";)V", false));
        adj.instructions.insert(sup);

        // 5b. renderDyedBone: call bone1.translateAwayFromPivotPoint(poseStack) before bone1.render(...)
        MethodNode rdb = findMethodByName(cn, "renderDyedBone");
        int trFixed = 0;
        for (AbstractInsnNode n = rdb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(BONE) && mi.name.equals("render")) {
                // Local 3 = bone1, local 7 = poseStack (find ASTORE of new PoseStack)
                int psVar = -1;
                for (AbstractInsnNode s = rdb.instructions.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof TypeInsnNode ti && ti.desc.equals(PS)) {
                        for (AbstractInsnNode t = s.getNext(); t != null; t = t.getNext()) {
                            if (t instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) { psVar = sv.var; break; }
                        }
                        break;
                    }
                }
                if (psVar < 0) throw new IllegalStateException("Missing poseStack var in renderDyedBone");
                // Insert BEFORE loading arguments to bone1.render (right after `poseStack.last().set(pose)`)
                AbstractInsnNode setCall = null;
                for (AbstractInsnNode s = rdb.instructions.getFirst(); s != null; s = s.getNext()) {
                    if (s instanceof MethodInsnNode m2 && m2.owner.equals("com/mojang/blaze3d/vertex/PoseStack$Pose") && m2.name.equals("set")) {
                        setCall = m2;
                        break;
                    }
                }
                if (setCall == null) throw new IllegalStateException("Missing poseStack.last().set in renderDyedBone");
                InsnList tr = new InsnList();
                tr.add(new VarInsnNode(Opcodes.ALOAD, 3));
                tr.add(new VarInsnNode(Opcodes.ALOAD, psVar));
                tr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BONE, "translateAwayFromPivotPoint", "(L" + PS + ";)V", false));
                rdb.instructions.insert(setCall, tr);
                trFixed++;
                break;
            }
        }
        if (trFixed != 1) throw new IllegalStateException("Expected 1 bone1.render in renderDyedBone");

        // 5c. Add helper `oalgo$isBoneInActiveSlot(RenderPassInfo, GeoBone)Z` and gate `addPerBoneRender` in `preRenderPass`
        MethodNode isAct = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            "oalgo$isBoneInActiveSlot", "(L" + RPI + ";L" + BONE + ";)Z", null, null);
        LabelNode lRetTrue = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RPI, "renderState", "()L" + GRS + ";", false));
        isAct.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HRS));
        isAct.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        isAct.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SUPER, "CURRENT_SLOT", "Lcom/geckolib/constant/dataticket/DataTicket;"));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GRS, "getGeckolibData",
            "(Lcom/geckolib/constant/dataticket/DataTicket;)Ljava/lang/Object;", true));
        isAct.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/EquipmentSlot"));
        isAct.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        isAct.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetTrue)); // fallback if slot absent
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSegmentsForSlot",
            "(L" + HRS + ";Lnet/minecraft/world/entity/EquipmentSlot;)Ljava/util/List;", false));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        isAct.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BONE, "name", "()Ljava/lang/String;", false));
        isAct.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        isAct.instructions.add(lLoop);
        Object[] loopLocals = new Object[]{
            cn.name, RPI, BONE, HRS, "net/minecraft/world/entity/EquipmentSlot",
            "java/util/Iterator", "java/lang/String"
        };
        isAct.instructions.add(fNew(loopLocals, new Object[0]));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        isAct.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        isAct.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, AS));
        isAct.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        isAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBoneNameForSegment",
            "(L" + HRS + ";L" + AS + ";)Ljava/lang/String;", false));
        isAct.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        isAct.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        isAct.instructions.add(lRetTrue);
        isAct.instructions.add(fNew(new Object[]{cn.name, RPI, BONE, HRS, "net/minecraft/world/entity/EquipmentSlot"}, new Object[0]));
        isAct.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isAct.instructions.add(new InsnNode(Opcodes.IRETURN));
        isAct.instructions.add(lRetFalse);
        isAct.instructions.add(fNew(loopLocals, new Object[0]));
        isAct.instructions.add(new InsnNode(Opcodes.ICONST_0));
        isAct.instructions.add(new InsnNode(Opcodes.IRETURN));
        // Fix frame merge at lRetTrue: use Object-sized minimal common prefix {cn, rpi, bone, hrs, slot} (valid for both jumps!)
        cn.methods.add(isAct);

        MethodNode pre = findMethodByName(cn, "preRenderPass");
        // Right after `checkcast GeoBone; astore 4` in `for (GeoBone bone : this.dyeableBones)`, skip if !oalgo$isBoneInActiveSlot(rpi, bone)
        for (AbstractInsnNode n = pre.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(BONE)) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                    // Find loop header GOTO target
                    LabelNode lCont = null;
                    for (AbstractInsnNode s = st.getNext(); s != null; s = s.getNext()) {
                        if (s instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                            lCont = ji.label;
                            break;
                        }
                    }
                    if (lCont == null) throw new IllegalStateException("Missing loop goto in DyeableGeoArmorRenderer.preRenderPass");
                    LabelNode lOk = new LabelNode();
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$isBoneInActiveSlot", "(L" + RPI + ";L" + BONE + ";)Z", false));
                    chk.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                    chk.add(new JumpInsnNode(Opcodes.GOTO, lCont));
                    chk.add(lOk);
                    chk.add(fNew(new Object[]{cn.name, RPI, "net/minecraft/client/renderer/SubmitNodeCollector", "java/util/Iterator", BONE}, new Object[0]));
                    pre.instructions.insert(st, chk);
                    break;
                }
            }
        }
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 6. AutoPlayingSoundKeyframeHandler: fix inverted isAssignableFrom x2
    static byte[] patchGlSoundKeyframe(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Class") && mi.name.equals("isAssignableFrom")) {
                    AbstractInsnNode ldc = prevRealOrLabel(n);
                    AbstractInsnNode clsVar = prevRealOrLabel(ldc);
                    if (ldc instanceof LdcInsnNode l && clsVar instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                        // Swap order: [cls, BlockEntity.class] -> [BlockEntity.class, cls]
                        m.instructions.insertBefore(clsVar, new LdcInsnNode(l.cst));
                        m.instructions.insertBefore(clsVar, new VarInsnNode(Opcodes.ALOAD, vi.var));
                        m.instructions.remove(clsVar);
                        m.instructions.remove(ldc);
                        fixed++;
                    }
                }
            }
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 isAssignableFrom swaps in AutoPlayingSoundKeyframeHandler, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 7. MolangQueries: fix main_hand_item_use_duration, can_swim, can_walk
    static byte[] patchGlMolangQueries(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String ACTOR = "com/geckolib/loading/math/MolangQueries$Actor";
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            boolean bad = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.owner.equals(ACTOR) && fi.name.equals("animatable")
                        && !fi.desc.equals("Ljava/lang/Object;")) {
                        bad = true;
                    }
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n instanceof FieldInsnNode fi && fi.owner.equals(ACTOR) && fi.name.equals("animatable")
                        && !fi.desc.equals("Ljava/lang/Object;")) {
                        m.instructions.insertBefore(n, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, ACTOR, "animatable", "()Ljava/lang/Object;", false));
                        m.instructions.remove(n);
                    }
                    n = nxt;
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        String LE = "net/minecraft/world/entity/LivingEntity";
        String MOB = "net/minecraft/world/entity/Mob";
        String NAV = "net/minecraft/world/entity/ai/navigation/PathNavigation";

        // Identify the 3 lambda methods by their invokedynamics in setDefaultLivingEntityQueryValues / setDefaultMobQueryValues
        String mhdName = null, swimName = null, walkName = null;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                    if (s.equals("query.main_hand_item_use_duration") || s.equals("query.can_swim") || s.equals("query.can_walk")) {
                        for (AbstractInsnNode f = n.getNext(); f != null; f = f.getNext()) {
                            if (f instanceof InvokeDynamicInsnNode indy) {
                                for (Object ba : indy.bsmArgs) {
                                    if (ba instanceof Handle h) {
                                        if (s.equals("query.main_hand_item_use_duration")) mhdName = h.getName();
                                        else if (s.equals("query.can_swim")) swimName = h.getName();
                                        else walkName = h.getName();
                                    }
                                }
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (mhdName == null || swimName == null || walkName == null) {
            throw new IllegalStateException("Missing Molang lambdas: " + mhdName + "/" + swimName + "/" + walkName);
        }

        // Fix main_hand_item_use_duration: isUsingItem() && getUsedItemHand() == MAIN_HAND ? (ticks + partialTick) / 20.0 : 0.0
        MethodNode mhd = findMethodByName(cn, mhdName);
        LabelNode lZero = new LabelNode();
        InsnList mi = new InsnList();
        mi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACTOR, "animatable", "()Ljava/lang/Object;", false));
        mi.add(new TypeInsnNode(Opcodes.CHECKCAST, LE));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LE, "isUsingItem", "()Z", false));
        mi.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LE, "getUsedItemHand", "()Lnet/minecraft/world/InteractionHand;", false));
        mi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionHand", "MAIN_HAND", "Lnet/minecraft/world/InteractionHand;"));
        mi.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lZero));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LE, "getTicksUsingItem", "()I", false));
        mi.add(new InsnNode(Opcodes.I2D));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mi.add(new FieldInsnNode(Opcodes.GETFIELD, ACTOR, "partialTick", "F"));
        mi.add(new InsnNode(Opcodes.F2D));
        mi.add(new InsnNode(Opcodes.DADD));
        mi.add(new LdcInsnNode(Double.valueOf(20.0)));
        mi.add(new InsnNode(Opcodes.DDIV));
        mi.add(new InsnNode(Opcodes.DRETURN));
        mi.add(lZero);
        mi.add(fNew(new Object[]{ACTOR, LE}, new Object[0]));
        mi.add(new InsnNode(Opcodes.DCONST_0));
        mi.add(new InsnNode(Opcodes.DRETURN));
        mhd.instructions = mi;
        mhd.localVariables = null;

        // Fix can_swim & can_walk: !isNoAi() && (nav instanceof Primary || nav instanceof Amphibious) ? 1.0 : 0.0
        String[] navPrimary = {
            "net/minecraft/world/entity/ai/navigation/WaterBoundPathNavigation",
            "net/minecraft/world/entity/ai/navigation/GroundPathNavigation"
        };
        String[] navNames = {swimName, walkName};
        for (int i = 0; i < 2; i++) {
            MethodNode nm = findMethodByName(cn, navNames[i]);
            LabelNode lOne = new LabelNode();
            LabelNode lNo = new LabelNode();
            InsnList ni = new InsnList();
            ni.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACTOR, "animatable", "()Ljava/lang/Object;", false));
            ni.add(new TypeInsnNode(Opcodes.CHECKCAST, MOB));
            ni.add(new VarInsnNode(Opcodes.ASTORE, 1));
            ni.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "isNoAi", "()Z", false));
            ni.add(new JumpInsnNode(Opcodes.IFNE, lNo));
            ni.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB, "getNavigation", "()L" + NAV + ";", false));
            ni.add(new VarInsnNode(Opcodes.ASTORE, 2));
            ni.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ni.add(new TypeInsnNode(Opcodes.INSTANCEOF, navPrimary[i]));
            ni.add(new JumpInsnNode(Opcodes.IFNE, lOne));
            ni.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ni.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/ai/navigation/AmphibiousPathNavigation"));
            ni.add(new JumpInsnNode(Opcodes.IFEQ, lNo));
            ni.add(lOne);
            ni.add(fNew(new Object[]{ACTOR, MOB, NAV}, new Object[0]));
            ni.add(new InsnNode(Opcodes.DCONST_1));
            ni.add(new InsnNode(Opcodes.DRETURN));
            ni.add(lNo);
            ni.add(fNew(new Object[]{ACTOR, MOB}, new Object[0]));
            ni.add(new InsnNode(Opcodes.DCONST_0));
            ni.add(new InsnNode(Opcodes.DRETURN));
            nm.instructions = ni;
            nm.localVariables = null;
        }
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 8. OalgoGeckoScratch.sleepRotation: instanceof LivingEntity guard
    static byte[] patchGlScratch(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String ACTOR = "com/geckolib/loading/math/MolangQueries$Actor";
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            MethodNode m = findMethodByName(cn, "sleepRotation");
            boolean bad = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(ACTOR) && fi.name.equals("animatable")
                    && !fi.desc.equals("Ljava/lang/Object;")) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof FieldInsnNode fi && fi.owner.equals(ACTOR) && fi.name.equals("animatable")
                    && !fi.desc.equals("Ljava/lang/Object;")) {
                    m.instructions.insertBefore(n, new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, ACTOR, "animatable", "()Ljava/lang/Object;", false));
                    m.instructions.remove(n);
                }
                n = nxt;
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        String LE = "net/minecraft/world/entity/LivingEntity";
        MethodNode m = findMethodByName(cn, "sleepRotation");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACTOR, "animatable", "()Ljava/lang/Object;", false));
        g.add(new TypeInsnNode(Opcodes.INSTANCEOF, LE));
        g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        g.add(new InsnNode(Opcodes.DCONST_0));
        g.add(new InsnNode(Opcodes.DRETURN));
        g.add(lOk);
        g.add(fNew(new Object[]{ACTOR}, new Object[0]));
        m.instructions.insert(g);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 9. RandomIntegerFunction: long span math + local Random when seeded
    static byte[] patchGlRandomInt(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "compute");
        // Helper: static int oalgo$nextIntInclusive(Random r, int a, int b)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$nextIntInclusive", "(Ljava/util/Random;II)I", null, null);
        LabelNode lSingle = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3)); // lo
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4)); // hi
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lSingle));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new InsnNode(Opcodes.I2L));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.I2L));
        h.instructions.add(new InsnNode(Opcodes.LSUB));
        h.instructions.add(new InsnNode(Opcodes.LCONST_1));
        h.instructions.add(new InsnNode(Opcodes.LADD));
        h.instructions.add(new VarInsnNode(Opcodes.LSTORE, 5)); // span (long, always >= 2)
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.LLOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Random", "nextLong", "(J)J", false));
        h.instructions.add(new InsnNode(Opcodes.L2I));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lSingle);
        h.instructions.add(fNew(new Object[]{"java/util/Random", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        String CS = "com/geckolib/animation/state/ControllerState";
        String MV = "com/geckolib/loading/math/MathValue";
        InsnList insns = new InsnList();
        LabelNode lTlr = new LabelNode();
        LabelNode lHaveR = new LabelNode();
        LabelNode lOneArg = new LabelNode();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "valueA", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
        insns.add(new InsnNode(Opcodes.L2I));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2)); // a
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "seed", "L" + MV + ";"));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lTlr));
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/Random"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "seed", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new InsnNode(Opcodes.D2L));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Random", "<init>", "(J)V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lHaveR));
        insns.add(lTlr);
        insns.add(fNew(new Object[]{cn.name, CS, Opcodes.INTEGER}, new Object[0]));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(lHaveR);
        insns.add(fNew(new Object[]{cn.name, CS, Opcodes.INTEGER, "java/util/Random"}, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "valueB", "L" + MV + ";"));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lOneArg));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "valueB", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
        insns.add(new InsnNode(Opcodes.L2I));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nextIntInclusive", "(Ljava/util/Random;II)I", false));
        insns.add(new InsnNode(Opcodes.I2D));
        insns.add(new InsnNode(Opcodes.DRETURN));
        insns.add(lOneArg);
        insns.add(fNew(new Object[]{cn.name, CS, Opcodes.INTEGER, "java/util/Random"}, new Object[0]));
        // For 1-arg math.random_integer(a): return inclusive [min(0, a), max(0, a)] (wait: safe even for a == -1 or MAX_VALUE!)
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nextIntInclusive", "(Ljava/util/Random;II)I", false));
        insns.add(new InsnNode(Opcodes.I2D));
        insns.add(new InsnNode(Opcodes.DRETURN));
        m.instructions = insns;
        m.localVariables = null;
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 10. DieRollIntegerFunction: long span math + local Random when seeded
    static byte[] patchGlDieRollInt(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        String CS = "com/geckolib/animation/state/ControllerState";
        String MV = "com/geckolib/loading/math/MathValue";
        MethodNode m = findMethodByName(cn, "compute");
        LabelNode lTlr = new LabelNode();
        LabelNode lHaveR = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lSpanOk = new LabelNode();
        InsnList insns = new InsnList();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "rolls", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        insns.add(new InsnNode(Opcodes.D2I));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2)); // rolls
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "min", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "max", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "ceil", "(D)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 5)); // lo
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 6)); // hi
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "seed", "L" + MV + ";"));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lTlr));
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/Random"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "seed", "L" + MV + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MV, "get", "(L" + CS + ";)D", true));
        insns.add(new InsnNode(Opcodes.D2L));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Random", "<init>", "(J)V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lHaveR));
        insns.add(lTlr);
        insns.add(fNew(new Object[]{cn.name, CS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));
        insns.add(lHaveR);
        insns.add(fNew(new Object[]{cn.name, CS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Random"}, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new InsnNode(Opcodes.I2L));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new InsnNode(Opcodes.I2L));
        insns.add(new InsnNode(Opcodes.LSUB));
        insns.add(new InsnNode(Opcodes.LCONST_1));
        insns.add(new InsnNode(Opcodes.LADD));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 8)); // span
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 10)); // sum
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 11)); // i
        Object[] loopLocals = new Object[]{
            cn.name, CS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Random",
            Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER
        };
        insns.add(lLoop);
        insns.add(fNew(loopLocals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Random", "nextLong", "(J)J", false));
        insns.add(new InsnNode(Opcodes.L2I));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 10));
        insns.add(new IincInsnNode(11, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        insns.add(lDone);
        insns.add(fNew(loopLocals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.I2D));
        insns.add(new InsnNode(Opcodes.DRETURN));
        m.instructions = insns;
        m.localVariables = null;
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 11. EasingType: step NaN guard + `> 1`; circle clamp `1.0 - n*n >= 0.0`
    static byte[] patchGlEasingType(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode step = findMethodByName(cn, "step");
        // `if (n2 < 2.0)` compiles to `DCMPG; IFGE` -> change `DCMPG` to `DCMPL` so NaN falls into throw!
        int f1 = 0;
        for (AbstractInsnNode n = step.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DCMPG) {
                n = n;
                step.instructions.insertBefore(n, new InsnNode(Opcodes.DCMPL));
                step.instructions.remove(n);
                f1++;
                break;
            }
        }
        // In lambda$step$0: guard `if (Double.isNaN(t) || t < 0.0) return 0.0;` + `IF_ICMPEQ -> IF_ICMPLE` (`right - left > 1`)
        int f2 = 0, f3 = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$step$")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IF_ICMPEQ) {
                    ((JumpInsnNode) n).setOpcode(Opcodes.IF_ICMPLE);
                    f2++;
                }
            }
            LabelNode lNotNan = new LabelNode();
            InsnList nan = new InsnList();
            nan.add(new VarInsnNode(Opcodes.DLOAD, 1));
            nan.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "isNaN", "(D)Z", false));
            nan.add(new JumpInsnNode(Opcodes.IFEQ, lNotNan));
            nan.add(new InsnNode(Opcodes.DCONST_0));
            nan.add(new InsnNode(Opcodes.DRETURN));
            nan.add(lNotNan);
            nan.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.DOUBLE}, new Object[0]));
            m.instructions.insert(nan);
            f3++;
            break;
        }
        // circle: 1.0 - Math.sqrt(Math.max(0.0, 1.0 - n * n))
        MethodNode circle = findMethodByName(cn, "circle");
        int f4 = 0;
        for (AbstractInsnNode n = circle.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("sqrt")) {
                InsnList cl = new InsnList();
                cl.add(new InsnNode(Opcodes.DCONST_0));
                cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
                circle.instructions.insertBefore(n, cl);
                f4++;
                break;
            }
        }
        if (f1 != 1 || f2 != 1 || f3 != 1 || f4 != 1) {
            throw new IllegalStateException("EasingType f1=" + f1 + " f2=" + f2 + " f3=" + f3 + " f4=" + f4);
        }
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 12. AnimationController.progressExistingAnimation: prevTimelineTime = this.timelineTime on -2.0 reset
    static byte[] patchGlAnimController(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "progressExistingAnimation");
        // Find `putfield timelineTime` immediately after `totalTime()` (inside the `< 0.0` reset branch)
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("timelineTime")) {
                // prevTimelineTime is local slot 3 (double, args: this=0, anim=1, rs=2, prevTimelineTime=3, timeAdvanced=5)
                InsnList upd = new InsnList();
                upd.add(new VarInsnNode(Opcodes.ALOAD, 0));
                upd.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "timelineTime", "D"));
                upd.add(new VarInsnNode(Opcodes.DSTORE, 3));
                m.instructions.insert(n, upd);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 reset putfield timelineTime in AnimationController, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 13. AnimationPoint.createNext: deep-copy keyFramePoints before mutating
    static byte[] patchGlAnimPoint(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        // Add static helper oalgo$copyPoints(int[][][]) -> int[][][]
        MethodNode cp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$copyPoints", "([[[I)[[[I", null, null);
        LabelNode lOuter = new LabelNode();
        LabelNode lOuterDone = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lInnerDone = new LabelNode();
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cp.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        cp.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[[I"));
        cp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        cp.instructions.add(new InsnNode(Opcodes.ICONST_0));
        cp.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        cp.instructions.add(lOuter);
        cp.instructions.add(fNew(new Object[]{"[[[I", "[[[I", Opcodes.INTEGER}, new Object[0]));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cp.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        cp.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterDone));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cp.instructions.add(new InsnNode(Opcodes.AALOAD));
        cp.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        cp.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[I"));
        cp.instructions.add(new InsnNode(Opcodes.AASTORE));
        cp.instructions.add(new InsnNode(Opcodes.ICONST_0));
        cp.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        cp.instructions.add(lInner);
        cp.instructions.add(fNew(new Object[]{"[[[I", "[[[I", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cp.instructions.add(new InsnNode(Opcodes.AALOAD));
        cp.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        cp.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerDone));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cp.instructions.add(new InsnNode(Opcodes.AALOAD));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        cp.instructions.add(new InsnNode(Opcodes.AALOAD));
        cp.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        cp.instructions.add(new InsnNode(Opcodes.AALOAD));
        cp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "[I", "clone", "()Ljava/lang/Object;", false));
        cp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
        cp.instructions.add(new InsnNode(Opcodes.AASTORE));
        cp.instructions.add(new IincInsnNode(3, 1));
        cp.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInner));
        cp.instructions.add(lInnerDone);
        cp.instructions.add(fNew(new Object[]{"[[[I", "[[[I", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        cp.instructions.add(new IincInsnNode(2, 1));
        cp.instructions.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
        cp.instructions.add(lOuterDone);
        cp.instructions.add(fNew(new Object[]{"[[[I", "[[[I", Opcodes.INTEGER}, new Object[0]));
        cp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cp.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(cp);

        MethodNode m = findMethodByName(cn, "createNext");
        // Wrap the 2nd `getfield keyFramePoints` (the non-equal branch) with `oalgo$copyPoints`
        int seen = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("keyFramePoints")) {
                seen++;
                if (seen == 2) {
                    m.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$copyPoints", "([[[I)[[[I", false));
                    break;
                }
            }
        }
        if (seen != 2) throw new IllegalStateException("Expected 2nd keyFramePoints load in AnimationPoint.createNext, got " + seen);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 14. AnimationProcessor.findResetPointValue: guard transitionTicks() == 0
    static byte[] patchGlAnimProcessor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "findResetPointValue");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeDelta", "(DD)D", null, null);
        LabelNode lOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.DCONST_0));
        h.instructions.add(new InsnNode(Opcodes.DCMPG));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        h.instructions.add(new InsnNode(Opcodes.DCONST_1));
        h.instructions.add(new InsnNode(Opcodes.DRETURN));
        h.instructions.add(lOk);
        h.instructions.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.DDIV));
        h.instructions.add(new InsnNode(Opcodes.DRETURN));
        cn.methods.add(h);

        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n.getOpcode() == Opcodes.DDIV) {
                AbstractInsnNode p = prevRealOrLabel(n);
                if (p instanceof LdcInsnNode l && Double.valueOf(20.0).equals(l.cst)) {
                    // This is `transitionTicks() / 20.0`; the next DDIV is `transitionTime() / (...)`!
                    for (AbstractInsnNode s = n.getNext(); s != null; s = s.getNext()) {
                        if (s.getOpcode() == Opcodes.DDIV) {
                            m.instructions.insertBefore(s, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeDelta", "(DD)D", false));
                            m.instructions.remove(s);
                            fixed++;
                            break;
                        }
                    }
                    break;
                }
            }
            n = nxt;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 transitionTime/transitionTicks DDIV in AnimationProcessor, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 15. StatelessGeoReplacedEntity: send relatedEntity.getId() instead of (int)instanceId
    static byte[] patchGlStatelessReplaced(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (String mn : new String[]{"playAnimation", "stopAnimation"}) {
            for (MethodNode m : cn.methods) {
                if (!m.name.equals(mn) || !m.desc.endsWith("Lnet/minecraft/world/entity/Entity;J)V")) continue;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n.getOpcode() == Opcodes.L2I) {
                        AbstractInsnNode prev = prevRealOrLabel(n);
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.LLOAD && vi.var == 3) {
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(Opcodes.ALOAD, 2)); // relatedEntity
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
                            m.instructions.insertBefore(prev, rep);
                            m.instructions.remove(prev);
                            m.instructions.remove(n);
                            fixed++;
                        }
                    }
                    n = nxt;
                }
            }
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 (int)instanceId fixes in StatelessGeoReplacedEntity, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 16. StatelessGeoBlockEntity: early-return if self.getLevel() == null
    static byte[] patchGlStatelessBE(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        String BE = "net/minecraft/world/level/block/entity/BlockEntity";
        int fixed = 0;
        for (String mn : new String[]{"playAnimation", "stopAnimation"}) {
            MethodNode m = findMethodByName(cn, mn);
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(BE) && mi.name.equals("getLevel")) {
                    AbstractInsnNode p = prevRealOrLabel(n);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                        LabelNode lNonNull = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, vi.var));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(lNonNull);
                        Object[] locals = new Object[]{cn.name, mn.equals("playAnimation") ? "com/geckolib/animation/RawAnimation" : "java/lang/String", BE};
                        g.add(fNew(locals, new Object[0]));
                        m.instructions.insertBefore(p, g);
                        fixed++;
                        break;
                    }
                }
            }
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 getLevel null guards in StatelessGeoBlockEntity, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 17. BakedAnimationCache.stripLegacyPath: -11 for ".animations", -10 for ".animation"
    static byte[] patchGlBakedAnimCache(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "stripLegacyPath");
        // Rewrite cleanly matching GeckoLibResources.SUFFIX_STRIPPER behavior
        String ID = "net/minecraft/resources/Identifier";
        LabelNode lCheckSing = new LabelNode();
        LabelNode lCheckJson = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList insns = new InsnList();
        Object[] locals = new Object[]{ID, "java/lang/String"};
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new LdcInsnNode(".json"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCheckJson));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        insns.add(new InsnNode(Opcodes.ICONST_5));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(lCheckJson);
        insns.add(fNew(locals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new LdcInsnNode(".animations"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCheckSing));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 11));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        insns.add(lCheckSing);
        insns.add(fNew(locals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new LdcInsnNode(".animation"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(lDone);
        insns.add(fNew(locals, new Object[0]));
        // Strip leading "animations/" if present (preserve original behavior!)
        LabelNode lRet = new LabelNode();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new LdcInsnNode("animations/"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(lRet);
        insns.add(fNew(locals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getNamespace", "()Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
        insns.add(new InsnNode(Opcodes.ARETURN));
        m.instructions = insns;
        m.localVariables = null;
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 18. SyncedSingletonAnimatableCache: reserve allocated IDs in oalgo$RESERVED_IDS
    static byte[] patchGlSyncedSingletonCache(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$RESERVED_IDS")) return null;
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$RESERVED_IDS", "Ljava/util/Set;", null, null));
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) ret = n;
        }
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$RESERVED_IDS", "Ljava/util/Set;"));
        cl.instructions.insertBefore(ret, init);

        // Add helper oalgo$isTaken(String id) -> SYNCED_ANIMATABLES.containsKey(id) || oalgo$RESERVED_IDS.contains(id)
        MethodNode taken = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isTaken", "(Ljava/lang/String;)Z", null, null);
        LabelNode lTrue = new LabelNode();
        taken.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SYNCED_ANIMATABLES", "Ljava/util/Map;"));
        taken.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        taken.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        taken.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        taken.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$RESERVED_IDS", "Ljava/util/Set;"));
        taken.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        taken.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        taken.instructions.add(new InsnNode(Opcodes.IRETURN));
        taken.instructions.add(lTrue);
        taken.instructions.add(fNew(new Object[]{"java/lang/String"}, new Object[0]));
        taken.instructions.add(new InsnNode(Opcodes.ICONST_1));
        taken.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(taken);

        MethodNode m = findMethodByName(cn, "lambda$getOrCreateId$0");
        int cFixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("containsKey")) {
                // Previous insns: GETSTATIC SYNCED_ANIMATABLES; aload_2; iload_3; indy makeConcatWithConstants
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof FieldInsnNode fi && fi.name.equals("SYNCED_ANIMATABLES")) {
                        m.instructions.remove(b);
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = cn.name;
                        mi.name = "oalgo$isTaken";
                        mi.desc = "(Ljava/lang/String;)Z";
                        mi.itf = false;
                        cFixed++;
                        break;
                    }
                }
            } else if (n.getOpcode() == Opcodes.ARETURN) {
                InsnList res = new InsnList();
                res.add(new InsnNode(Opcodes.DUP));
                res.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$RESERVED_IDS", "Ljava/util/Set;"));
                res.add(new InsnNode(Opcodes.SWAP));
                res.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
                res.add(new InsnNode(Opcodes.POP));
                m.instructions.insertBefore(n, res);
            }
            n = nxt;
        }
        if (cFixed < 1) throw new IllegalStateException("Expected containsKey in SyncedSingletonAnimatableCache.getOrCreateId");
        return emitVerified(cn);
    }

    // GL 19. GeckoLibAnimatedTexture.tick: per-handle try/catch (Exception)
    static byte[] patchGlAnimatedTex(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String H = "com/geckolib/renderer/texture/GeckoLibAnimatedTexture$AnimatedTextureHandle";
        String ENC = "com/mojang/renderpearl/api/commands/CommandEncoder";
        String OLD_ENC = "com/mojang/blaze3d/systems/CommandEncoder";
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            // Repair old CommandEncoder descriptor if present
            boolean bad = false;
            for (MethodNode m : cn.methods) {
                if (m.desc.contains(OLD_ENC)) bad = true;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.desc.contains(OLD_ENC)) bad = true;
                    if (n instanceof FrameNode fn) {
                        if (fn.local != null && fn.local.contains(OLD_ENC)) bad = true;
                    }
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (MethodNode m : cn.methods) {
                m.desc = m.desc.replace(OLD_ENC, ENC);
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi) mi.desc = mi.desc.replace(OLD_ENC, ENC);
                    if (n instanceof FrameNode fn && fn.local != null) {
                        for (int i = 0; i < fn.local.size(); i++) if (OLD_ENC.equals(fn.local.get(i))) fn.local.set(i, ENC);
                    }
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        // Add static helper oalgo$safeTick(handle, encoder)
        MethodNode st = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeTick", "(L" + H + ";L" + ENC + ";)V", null, null);
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lEnd = new LabelNode();
        st.instructions.add(lTryS);
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, H, "tick", "(L" + ENC + ";)V", true));
        st.instructions.add(lTryE);
        st.instructions.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        st.instructions.add(lCatch);
        st.instructions.add(fNew(new Object[]{H, ENC}, new Object[]{"java/lang/Exception"}));
        st.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        st.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/geckolib/GeckoLibConstants", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        st.instructions.add(new LdcInsnNode("Error ticking GeckoLib animated texture"));
        st.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        st.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        st.instructions.add(lEnd);
        st.instructions.add(fNew(new Object[]{H, ENC}, new Object[0]));
        st.instructions.add(new InsnNode(Opcodes.RETURN));
        st.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Exception"));
        cn.methods.add(st);

        MethodNode m = findMethodByName(cn, "tick");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(H) && mi.name.equals("tick")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safeTick";
                mi.desc = "(L" + H + ";L" + ENC + ";)V";
                mi.itf = false;
                fixed++;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 handle.tick in GeckoLibAnimatedTexture.tick, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 20. GeckoLibAnimatedTexture$Provider.releaseTexture: remove in finally
    static byte[] patchGlAnimatedTexProvider(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        String H = "com/geckolib/renderer/texture/GeckoLibAnimatedTexture$AnimatedTextureHandle";
        String OUTER = "com/geckolib/renderer/texture/GeckoLibAnimatedTexture";
        MethodNode m = findMethodByName(cn, "releaseTexture");
        // Wrap `texture.close()` in try/finally { ANIMATED_TEXTURES.remove(texture); }
        AbstractInsnNode closeCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("close")) {
                closeCall = n;
                break;
            }
        }
        if (closeCall == null) throw new IllegalStateException("Missing close() in releaseTexture");
        AbstractInsnNode aloadTex = prevRealOrLabel(closeCall);
        AbstractInsnNode remStart = nextReal(closeCall);
        AbstractInsnNode remCall = null;
        for (AbstractInsnNode s = remStart; s != null; s = s.getNext()) {
            if (s instanceof MethodInsnNode mi && mi.name.equals("remove")) { remCall = s; break; }
        }
        if (remCall == null) throw new IllegalStateException("Missing remove() in releaseTexture");
        AbstractInsnNode remPop = nextReal(remCall);
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        m.instructions.insertBefore(aloadTex, lTryS);
        m.instructions.insert(closeCall, lTryE);
        // After existing remove() + pop(), add catch block removing texture and rethrowing (keeping existing monitor try/catch!)
        InsnList handler = new InsnList();
        LabelNode lDone = new LabelNode();
        handler.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        handler.add(lCatch);
        // Locals inside synchronized block: this=0, texture=1, monitor=2
        handler.add(fNew(new Object[]{cn.name, H, "java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
        handler.add(new VarInsnNode(Opcodes.ASTORE, 3));
        handler.add(new FieldInsnNode(Opcodes.GETSTATIC, OUTER, "ANIMATED_TEXTURES", "Ljava/util/List;"));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 1));
        handler.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
        handler.add(new InsnNode(Opcodes.POP));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 3));
        handler.add(new InsnNode(Opcodes.ATHROW));
        handler.add(lDone);
        handler.add(fNew(new Object[]{cn.name, H, "java/lang/Object"}, new Object[0]));
        m.instructions.insert(remPop, handler);
        m.tryCatchBlocks.add(0, new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 21. VertexSet.verticesForQuad: do not swap UP/DOWN on mirror
    static byte[] patchGlVertexSet(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "verticesForQuad");
        // For UP/DOWN case when mirror && !boxUv: make `quadUp`/`quadDown` unaffected by `mirror` (replace ILOAD 1 check -> ICONST_0? Wait: only in UP & DOWN!)
        // Find GETSTATIC Direction.UP/DOWN or the `tableswitch`/`lookupswitch` arms returning quadDown/quadUp.
        int swapped = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name)
                && (mi.name.equals("quadUp") || mi.name.equals("quadDown"))) {
                // Inside `verticesForQuad(Direction dir=1, boolean boxUv=2, boolean mirror=3)`:
                // If preceded by `iload 3; ifeq ...` (check mirror) inside UP/DOWN branch, simply skip mirror check!
                // Wait: in `boxUv` branch UP calls quadUp and DOWN calls quadDown; in `!boxUv && mirror` branch UP calls quadDown and DOWN calls quadUp.
                // Simply find ALL 4 `quadUp`/`quadDown` calls in `verticesForQuad` — the 2 inside `mirror` branch (after `quadUp` vs `quadDown` order) swap their names!
                swapped++;
            }
        }
        // Only swap if there are 4 calls (`quadUp`/`quadDown` x2 each: normal & mirrored)
        if (swapped == 4) {
            int idx = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name)
                    && (mi.name.equals("quadUp") || mi.name.equals("quadDown"))) {
                    idx++;
                    if (idx == 1 || idx == 3) {
                        // Actually safer: check if `iload 3` (`mirror`) immediately jumps over this call!
                    }
                }
            }
        }
        // Safest exact edit: find `boxUv` (local 2) / `mirror` (local 3) and inspect `tableswitch`!
        TableSwitchInsnNode ts = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TableSwitchInsnNode t) { ts = t; break; }
        }
        if (ts == null) throw new IllegalStateException("Missing tableswitch in VertexSet.verticesForQuad");
        // Find Direction.ordinal() mapping: DOWN=0, UP=1
        int fixed = 0;
        for (int i = 0; i < 2; i++) {
            // In case i (DOWN=0 -> should always be quadDown, UP=1 -> should always be quadUp)
            LabelNode lbl = ts.labels.get(i);
            String want = (i == 0) ? "quadDown" : "quadUp";
            for (AbstractInsnNode s = lbl.getNext(); s != null; s = s.getNext()) {
                if (s instanceof MethodInsnNode mi && mi.owner.equals(cn.name)
                    && (mi.name.equals("quadUp") || mi.name.equals("quadDown"))) {
                    mi.name = want;
                    fixed++;
                }
                if (s.getOpcode() == Opcodes.ARETURN) {
                    // Check if there is a 2nd ARETURN belonging to the same case
                    AbstractInsnNode nx = nextReal(s);
                    if (nx instanceof LabelNode || nx instanceof FrameNode) {
                        AbstractInsnNode nx2 = nextRealOrLabel(s);
                        if (nx2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) continue;
                    }
                    break;
                }
            }
        }
        if (fixed < 2) throw new IllegalStateException("Expected >=2 UP/DOWN quad calls in VertexSet, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 22. GeometryLocator.gsonDeserializer: 2-arg getAsJsonArray -> 3-arg (..., null)
    static byte[] patchGlGeometryLocator(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/GsonHelper")
                    && mi.name.equals("getAsJsonArray")
                    && mi.desc.equals("(Lcom/google/gson/JsonObject;Ljava/lang/String;)Lcom/google/gson/JsonArray;")) {
                    AbstractInsnNode p = prevRealOrLabel(n);
                    if (p instanceof LdcInsnNode l && "rotation".equals(l.cst)) {
                        m.instructions.insertBefore(n, new InsnNode(Opcodes.ACONST_NULL));
                        mi.desc = "(Lcom/google/gson/JsonObject;Ljava/lang/String;Lcom/google/gson/JsonArray;)Lcom/google/gson/JsonArray;";
                        fixed++;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 2-arg getAsJsonArray(rotation) in GeometryLocator, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 23. GeoObjectRenderer.performRenderPass: pass relatedObject instead of null
    static byte[] patchGlGeoObjectRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("performRenderPass")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("createRenderState")) {
                    AbstractInsnNode p = prevRealOrLabel(n);
                    if (p != null && p.getOpcode() == Opcodes.ACONST_NULL) {
                        m.instructions.insertBefore(p, new VarInsnNode(Opcodes.ALOAD, 2)); // relatedObject
                        m.instructions.remove(p);
                        fixed++;
                        break;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 createRenderState(anim, null) in GeoObjectRenderer, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 24. DirectionalProjectileRenderer.calculateYRot: Mth.lerp -> Mth.rotLerp
    static byte[] patchGlDirProjRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];
        MethodNode m = findMethodByName(cn, "calculateYRot");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/Mth")
                && mi.name.equals("lerp") && mi.desc.equals("(FFF)F")) {
                mi.name = "rotLerp";
                fixed++;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 Mth.lerp in DirectionalProjectileRenderer, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // GL 25. ClientUtil.getCurrentTick(Float): L2F -> L2D (remove F2D)
    static byte[] patchGlClientUtil(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            // Repair frame @30 stack {Float} -> {Double} if present
            MethodNode m = findMethod(cn, "getCurrentTick", "(Ljava/lang/Float;)D");
            boolean bad = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.stack != null && fn.stack.size() == 1 && Opcodes.FLOAT.equals(fn.stack.get(0))) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.stack != null && fn.stack.size() == 1 && Opcodes.FLOAT.equals(fn.stack.get(0))) {
                    fn.stack.set(0, Opcodes.DOUBLE);
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        MethodNode m = findMethod(cn, "getCurrentTick", "(Ljava/lang/Float;)D");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getGameTime")) {
                AbstractInsnNode l2f = nextRealOrLabel(n);
                if (l2f != null && l2f.getOpcode() == Opcodes.L2F) {
                    m.instructions.insertBefore(l2f, new InsnNode(Opcodes.L2D));
                    m.instructions.remove(l2f);
                    AbstractInsnNode a1 = nextRealOrLabel(n);
                    for (AbstractInsnNode s = a1.getNext(); s != null; s = s.getNext()) {
                        if (s.getOpcode() == Opcodes.FADD) {
                            m.instructions.insertBefore(s, new InsnNode(Opcodes.F2D));
                            m.instructions.insertBefore(s, new InsnNode(Opcodes.DADD));
                            m.instructions.remove(s);
                            for (AbstractInsnNode t = a1.getNext(); t != null; t = t.getNext()) {
                                if (t.getOpcode() == Opcodes.F2D && t.getPrevious() != null && t.getPrevious().getOpcode() == Opcodes.DADD) {
                                    m.instructions.remove(t);
                                    break;
                                }
                            }
                            break;
                        }
                    }
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 getGameTime L2F in ClientUtil.getCurrentTick, got " + fixed);
        // Update both ternary frames ({Float} and {Float, Float}) -> ({Double} and {Double, Float})
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.stack != null) {
                if (fn.stack.size() == 1 && Opcodes.FLOAT.equals(fn.stack.get(0))) {
                    fn.stack.set(0, Opcodes.DOUBLE);
                } else if (fn.stack.size() == 2 && Opcodes.FLOAT.equals(fn.stack.get(0)) && Opcodes.FLOAT.equals(fn.stack.get(1))) {
                    fn.stack.set(0, Opcodes.DOUBLE);
                }
            }
        }
        addMarker(cn);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int patched = 0, already = 0, pending = 0;

        Object[][] tasks = new Object[][]{
            // SmartBrainLib (19)
            {"net/tslat/smartbrainlib/api/core/behaviour/base/RepeatingBehaviour.class", (Function<byte[], byte[]>) b -> patchSblRepeatingBehaviour(b, checkOnly)},
            {"net/tslat/smartbrainlib/util/BehaviourUtil.class", (Function<byte[], byte[]>) b -> patchSblBehaviourUtil(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/internal/SmartBrain.class", (Function<byte[], byte[]>) b -> patchSblSmartBrain(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/navigation/ExtendedNavigator.class", (Function<byte[], byte[]>) b -> patchSblExtendedNavigator(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/behaviour/custom/move/FollowEntity.class", (Function<byte[], byte[]>) b -> patchSblFollowEntity(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/schedule/SmartBrainSchedule.class", (Function<byte[], byte[]>) b -> patchSblSchedule(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/behaviour/custom/target/SetAdditionalAttackTargets.class", (Function<byte[], byte[]>) b -> patchSblSetAdditionalAttackTargets(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/behaviour/custom/target/InvalidateAttackTarget.class", (Function<byte[], byte[]>) b -> patchSblInvalidateAttackTarget(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/behaviour/custom/move/Panic.class", (Function<byte[], byte[]>) b -> patchSblPanic(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/behaviour/custom/target/TargetOrRetaliate.class", (Function<byte[], byte[]>) b -> patchSblTargetOrRetaliate(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/behaviour/custom/look/LookAtAttackTarget.class", (Function<byte[], byte[]>) b -> patchSblLookAtAttackTarget(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/internal/ActivityMapRedirect.class", (Function<byte[], byte[]>) b -> patchSblActivityMapRedirect(b, checkOnly)},
            {"net/tslat/smartbrainlib/library/object/MemoryTest.class", (Function<byte[], byte[]>) b -> patchSblMemoryTest(b, checkOnly)},
            {"net/tslat/smartbrainlib/library/object/collection/TransformingListView$1.class", (Function<byte[], byte[]>) b -> patchSblTransformingListViewIter(b, checkOnly)},
            {"net/tslat/smartbrainlib/library/object/EasyRandom.class", (Function<byte[], byte[]>) b -> patchSblEasyRandom(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/SmartBrainBuilder.class", (Function<byte[], byte[]>) b -> patchSblSmartBrainBuilder(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/sensor/vanilla/NearbyAdultSensor.class", (Function<byte[], byte[]>) b -> patchSblNearbyAdultSensor(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/sensor/vanilla/BreezeSpecificSensor.class", (Function<byte[], byte[]>) b -> patchSblBreezeSensor(b, checkOnly)},
            {"net/tslat/smartbrainlib/api/core/sensor/vanilla/PiglinBruteSpecificSensor.class", (Function<byte[], byte[]>) b -> patchSblPiglinBruteSensor(b, checkOnly)},
            // GeckoLib (25)
            {"com/geckolib/cache/GeckoLibResources.class", (Function<byte[], byte[]>) b -> patchGlResources(b, checkOnly)},
            {"com/geckolib/cache/OalgoLazyGeckoMap.class", (Function<byte[], byte[]>) b -> patchGlLazyMap(b, checkOnly)},
            {"com/geckolib/mixin/client/EntityRendererMixin.class", (Function<byte[], byte[]>) b -> patchGlEntityRendererMixin(b, checkOnly)},
            {"com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer.class", (Function<byte[], byte[]>) b -> patchGlItemArmorGeoLayer(b, checkOnly)},
            {"com/geckolib/renderer/specialty/DyeableGeoArmorRenderer.class", (Function<byte[], byte[]>) b -> patchGlDyeableArmor(b, checkOnly)},
            {"com/geckolib/animation/keyframehandler/AutoPlayingSoundKeyframeHandler.class", (Function<byte[], byte[]>) b -> patchGlSoundKeyframe(b, checkOnly)},
            {"com/geckolib/loading/math/MolangQueries.class", (Function<byte[], byte[]>) b -> patchGlMolangQueries(b, checkOnly)},
            {"com/geckolib/util/OalgoGeckoScratch.class", (Function<byte[], byte[]>) b -> patchGlScratch(b, checkOnly)},
            {"com/geckolib/loading/math/function/random/RandomIntegerFunction.class", (Function<byte[], byte[]>) b -> patchGlRandomInt(b, checkOnly)},
            {"com/geckolib/loading/math/function/random/DieRollIntegerFunction.class", (Function<byte[], byte[]>) b -> patchGlDieRollInt(b, checkOnly)},
            {"com/geckolib/animation/object/EasingType.class", (Function<byte[], byte[]>) b -> patchGlEasingType(b, checkOnly)},
            {"com/geckolib/animation/AnimationController.class", (Function<byte[], byte[]>) b -> patchGlAnimController(b, checkOnly)},
            {"com/geckolib/animation/state/AnimationPoint.class", (Function<byte[], byte[]>) b -> patchGlAnimPoint(b, checkOnly)},
            {"com/geckolib/animation/AnimationProcessor.class", (Function<byte[], byte[]>) b -> patchGlAnimProcessor(b, checkOnly)},
            {"com/geckolib/animatable/stateless/StatelessGeoReplacedEntity.class", (Function<byte[], byte[]>) b -> patchGlStatelessReplaced(b, checkOnly)},
            {"com/geckolib/animatable/stateless/StatelessGeoBlockEntity.class", (Function<byte[], byte[]>) b -> patchGlStatelessBE(b, checkOnly)},
            {"com/geckolib/cache/BakedAnimationCache.class", (Function<byte[], byte[]>) b -> patchGlBakedAnimCache(b, checkOnly)},
            {"com/geckolib/cache/SyncedSingletonAnimatableCache.class", (Function<byte[], byte[]>) b -> patchGlSyncedSingletonCache(b, checkOnly)},
            {"com/geckolib/renderer/texture/GeckoLibAnimatedTexture.class", (Function<byte[], byte[]>) b -> patchGlAnimatedTex(b, checkOnly)},
            {"com/geckolib/renderer/texture/GeckoLibAnimatedTexture$Provider.class", (Function<byte[], byte[]>) b -> patchGlAnimatedTexProvider(b, checkOnly)},
            {"com/geckolib/loading/definition/geometry/object/VertexSet.class", (Function<byte[], byte[]>) b -> patchGlVertexSet(b, checkOnly)},
            {"com/geckolib/loading/definition/geometry/GeometryLocator.class", (Function<byte[], byte[]>) b -> patchGlGeometryLocator(b, checkOnly)},
            {"com/geckolib/renderer/GeoObjectRenderer.class", (Function<byte[], byte[]>) b -> patchGlGeoObjectRenderer(b, checkOnly)},
            {"com/geckolib/renderer/specialty/DirectionalProjectileRenderer.class", (Function<byte[], byte[]>) b -> patchGlDirProjRenderer(b, checkOnly)},
            {"com/geckolib/util/ClientUtil.class", (Function<byte[], byte[]>) b -> patchGlClientUtil(b, checkOnly)},
        };

        for (Object[] t : tasks) {
            String rel = (String) t[0];
            @SuppressWarnings("unchecked")
            Function<byte[], byte[]> fn = (Function<byte[], byte[]>) t[1];
            byte[] in = Files.readAllBytes(inDir.resolve(rel));
            byte[] out = fn.apply(in);
            // Ensure interface marker field is ACC_PUBLIC (never ACC_PRIVATE, which causes ClassFormatError 0x101A)
            byte[] cand = (out != null && out.length > 0) ? out : (out == null ? in : null);
            if (cand != null) {
                ClassNode mcn = new ClassNode();
                new ClassReader(cand).accept(mcn, ClassReader.EXPAND_FRAMES);
                if ((mcn.access & Opcodes.ACC_INTERFACE) != 0) {
                    boolean badMod = false;
                    for (FieldNode f : mcn.fields) {
                        if (f.name.equals("oalgo$S18_PATCHED") && (f.access & Opcodes.ACC_PRIVATE) != 0) {
                            badMod = true;
                            if (!checkOnly) {
                                f.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
                            }
                        }
                    }
                    if (badMod) {
                        out = checkOnly ? new byte[0] : emitVerified(mcn);
                    }
                }
            }
            if (out == null) {
                already++;
            } else if (checkOnly) {
                System.out.println("PENDING: " + rel);
                pending++;
            } else {
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
                patched++;
            }
        }
        System.out.println("SUMMARY mode=" + mode + " patched=" + patched + " already=" + already + " pending=" + pending);
        if (checkOnly && pending > 0) System.exit(2);
    }
}
"""

VERIFY_JAVA = r"""
public class VerifyS18GeckoLib {
    public static void main(String[] args) throws Exception {
        int ok = 0, fail = 0;
        ClassLoader cl = VerifyS18GeckoLib.class.getClassLoader();
        for (String name : args) {
            try {
                Class<?> c = Class.forName(name, false, cl);
                c.getDeclaredMethods();
                c.getDeclaredConstructors();
                ok++;
            } catch (Throwable t) {
                System.out.println("VERIFY_FAIL " + name + ": " + t.getClass().getName() + ": " + t.getMessage());
                fail++;
            }
        }
        System.out.println("VERIFY_SUMMARY ok=" + ok + " fail=" + fail);
        if (fail > 0) System.exit(1);
    }
}
"""


def _compile_helper(work: Path) -> tuple[Path, str]:
    asm_jars = find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work / "PatchS18GeckoLib.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    classes = work / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return classes, asm_cp


def _run_java_patcher(jar_path: Path, mode: str) -> dict[str, bytes]:
    with tempfile.TemporaryDirectory(prefix="s18_gl_") as td:
        work = Path(td)
        classes, asm_cp = _compile_helper(work)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        java = find_java_tool("java")
        cp = f"{classes}{os.pathsep}{asm_cp}"
        proc = subprocess.run(
            [java, "-cp", cp, "PatchS18GeckoLib", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            if proc.returncode == 0:
                return {}
            if proc.returncode == 2:
                return {"__PENDING__": b""}
            raise RuntimeError(f"Patcher check failed rc={proc.returncode}")
        if proc.returncode != 0:
            raise RuntimeError(f"Patcher apply failed rc={proc.returncode}")
        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()
        return replacements


def check_jar(jar_path: Path) -> int:
    res = _run_java_patcher(jar_path, "check")
    if "__PENDING__" in res:
        return 1
    print(f"CHECK_OK: all {len(TARGET_CLASSES)} classes patched")
    return 0


def apply_jar(jar_path: Path) -> int:
    replacements = _run_java_patcher(jar_path, "apply")
    if not replacements:
        print("ALREADY_PATCHED: 0 changes")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    print(f"APPLIED: {len(replacements)} entries -> {jar_path} ({jar_path.stat().st_size} B, sha256={sha256_file(jar_path)})")
    return 0


def _verify_jvm(jar_path: Path) -> bool:
    env_cp = os.environ.get("OALGO_VERIFY_CP", "").strip()
    if env_cp:
        cp_entries = [p for p in env_cp.split(os.pathsep) if p]
        cp_entries = [str(jar_path) if Path(p).resolve() == jar_path.resolve() else p for p in cp_entries]
        if str(jar_path) not in cp_entries:
            cp_entries.append(str(jar_path))
    else:
        cp_entries = [str(jar_path)] + find_game_classpath()
    with tempfile.TemporaryDirectory(prefix="s18_gl_ver_") as td:
        work = Path(td)
        vsrc = work / "VerifyS18GeckoLib.java"
        vsrc.write_text(VERIFY_JAVA, encoding="utf-8")
        javac = find_java_tool("javac")
        java = find_java_tool("java")
        r1 = subprocess.run([javac, "-d", str(work), str(vsrc)], capture_output=True, text=True)
        if r1.returncode != 0:
            raise RuntimeError(f"javac verify failed:\n{r1.stderr}")
        full_cp = os.pathsep.join([str(work)] + cp_entries)
        argfile = work / "cp.args"
        argfile.write_text(f"-cp\n{full_cp.replace(chr(92), '/')}\n", encoding="utf-8")
        log_file = work / "ver.log"
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        r2 = subprocess.run(
            [java, "-Xverify:all", f"-Xlog:verification=info:file={str(log_file).replace(chr(92), '/')}", f"@{argfile}", "VerifyS18GeckoLib"] + cls_names,
            capture_output=True,
            text=True,
        )
        print(r2.stdout.strip())
        if r2.stderr.strip():
            print(r2.stderr.strip(), file=sys.stderr)
        log_txt = log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else ""
        hits = sum(1 for cn in cls_names if f"End class verification for: {cn}" in log_txt)
        print(f"END_CLASS_VER_HITS={hits}/{len(cls_names)}")
        return r2.returncode == 0 and hits == len(cls_names)


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s18_gl_st_") as td:
        work = Path(td)
        copy1 = work / "copy1.jar"
        copy2 = work / "copy2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        assert check_jar(copy1) != 0, "Expected NEG check rc != 0 on unpatched copy"
        neg_ok = True

        apply_jar(copy1)
        sha1 = sha256_file(copy1)
        assert check_jar(copy1) == 0, "Expected check rc == 0 after first apply"

        apply_jar(copy1)
        sha1_idem = sha256_file(copy1)
        idem_ok = (sha1 == sha1_idem)

        apply_jar(copy2)
        sha2 = sha256_file(copy2)
        det_ok = (sha1 == sha2)

        bad_zip = verify_zip_integrity(copy1)
        with zipfile.ZipFile(copy1, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [
                info.filename
                for info in zf.infolist()
                if (info.filename.startswith("META-INF/jarjar/") or info.filename.startswith("META-INF/jars/"))
                and info.filename.endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            ]

        jvm_ok = _verify_jvm(copy1)
        print(
            f"SELF_TEST IDEM={idem_ok} DET={det_ok} NEG={neg_ok} "
            f"testzip={bad_zip} dups={dups} bad_jij={bad_jij} JVM={jvm_ok}"
        )
        return 0 if (idem_ok and det_ok and neg_ok and bad_zip is None and dups == 0 and not bad_jij and jvm_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
