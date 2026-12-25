#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Curios-Suite-26.4.jar (Wave 3 Slice 18).

Fixes 21 proven bugs across `Curios-Suite-26.4.jar` (canonical: `merged-suites-v5`) and its
nested JarInJar `META-INF/jarjar/expandability-neoforge-16.0.0.jar`:

Curios API / Common:
  1. `IDynamicStackHandler`:
     - `insertItem`: guard `stack.isEmpty()`; validate `isValid`, matching resource, and
       `space >= 0` clamp during `simulate`; pass `toInsert` (NOT `stack.getMaxStackSize()`)
       to `OalgoCuriosTx.insertCommit` (fixes direct item dupe!).
     - `extractItem`: guard `amount <= 0`; pass `extracted` (NOT `existingAmount`) to
       `OalgoCuriosTx.extractCommit` (fixes full-stack drain on extract 1 or 0!).
     (Preserves all `OalgoCuriosTx` calls for `patch_swarm_v23_curios_transaction_leak_26_4.py`.)
  2. `CuriosServerPayloadHandler`:
     - `handleDestroyPacket`: require `player.isCreative()` (prevents Survival client wipe
       of all equipped & cosmetic curios); pass `ItemStack.EMPTY` instead of `stack` to
       `curio.onUnequip`.
     - `handlerToggleRender`: guard `data.index() >= 0 && stacksHandler.canToggleRendering()`.
  3. `CurioInventoryCapability`:
     - `loadInventory`: allocate a fresh `ItemStacksResourceHandler` for `"Cosmetics"` instead
       of reusing the already-populated `"Stacks"` handler.
     - `loadStacks`: on non-empty slot, pass `loadedStack` (not existing `stack`) to
       `loseInvalidStack`.
  4. `CurioStacksHandler`:
     - `resize`: call `loseStacks(cosmeticStackHandler, identifier, change)` when shrinking.
     - `deserialize`: clamp `Renders` and `ActiveStates` loops against current list sizes.
  5. `CuriosSlotResources`:
     - `populateData`: use `Map.compute` instead of `Map.computeIfPresent` for `replace: true`
       so absent entities don't leave `builder == null` and NPE in `Objects.requireNonNull`.
  6. `CuriosCommonEvents`:
     - `curioRightClick`: simulate `OalgoCuriosTx.extractSimulate` with `present` (not held
       `stack`) so swapping two different curios works (preserves `OalgoCuriosTx`).
     - `enderManAnger`: write `Pair.of(gameTime, false)` into `enderManMaskCache` BEFORE
       `ifPresent(...)` so the lambda's `true` entry isn't overwritten with `false`.
  7. `SlotTypePredicate.matches(ISlotType)`:
     - Check `!this.id().isEmpty() && !this.id().contains(slotType.getId())` instead of
       AND-equality loop that broke every multi-slot predicate.
  8. `SetCurioAttributesFunction.updateModifiers`:
     - Default to `SlotTypePredicate.ANY` when `modifier.slotTypePredicate()` is empty
       instead of `Util.getRandom(empty, rng)` (`IAE`).
  9. `SlotAttribute`:
     - Use `ConcurrentHashMap` instead of unsynchronized `Object2ObjectArrayMap`.
     - Use `Math.abs(value) > 1.0` instead of `value > 1.0` in `toComponent`.

Artifacts:
 10. `artifacts/mixin/item/ItemStackMixin.onItemDamaged`:
     - Retarget `@Inject` to `applyDamage(ILnet/minecraft/world/entity/LivingEntity;Ljava/util/function/Consumer;)V`,
       update param 2 to `LivingEntity` and param 3 to `Consumer<ItemStack>`, and call
       `if (ItemDamageUtil.needsRepair(self) && !self.isBroken()) onBreak.accept(self.copy())`.
 11. `DamageOnAttack`, `DamageOnBlockMined`, `DamageOnHurt`:
     - Use `ValueTypes.NON_NEGATIVE_INT.streamCodec()` instead of `ValueTypes.DURATION.streamCodec()`.
 12. `ArtifactProperties$CompositeComponentInitializer`:
     - Filter `Objects::nonNull` before `Stream.toList()` (prevents startup NPE when
       `charmOfSinking.enabled = false`).
 13. `DamageOverTime`:
     - Guard `damagePerTick <= 0.0` and clamp `interval = Math.round(1.0 / damagePerTick)`
       before `tickCount % interval` (prevents 20/s damage at 0.0 DPS).
 14. `DoubleJumpPacket`:
     - Move `ModDataComponents.DOUBLE_JUMP.on(player).findAny()` inside `context.queue(...)`
       so component lookup runs on the server thread instead of Netty IO thread.
 15. `PlaySoundAtPlayerPacket`:
     - Wrap `apply(PayloadContext)` in `context.queue(...)`.
 16. `artifacts/mixin/attribute/invincibilityticks/LivingEntityMixin`:
     - Add `ordinal = 1` on `damageCooldownTime` `PUTFIELD` `@At` so only the fresh-hit branch
       applies the invincibility ticks attribute.
 17. `EntityCondition.isOnFluid`:
     - Use `Mth.frac(double)` instead of `% 1.0` (fixes negative Y coordinates).
 18. `EquipmentMobEffect$Ticker.onUnequip`:
     - Pass `provider.getDuration(1)` directly instead of `provider.getDuration(1) * 20 + 19`
       (`getDuration` already returns ticks).
 19. `CureEffects$Ticker`:
     - Guard `if (entity.level().isClientSide()) return;` and use `removeEffect` instead of
       `removeEffectNoUpdate`.
 20. `UmbrellaHelper.shouldGlide`:
     - Pass `allowCosmetic = false` instead of `true`.

ExpandAbility JiJ (`META-INF/jarjar/expandability-neoforge-16.0.0.jar`):
 21. `be/florens/expandability/mixin/swimming/EntityMixin.shouldPlayWaterSwimSound`:
     - Fix inverted `player.isInWater()` jump so vanilla water swim sounds play for players
       in water (`!(this instanceof Avatar p) || p.isInWater() || onPlayerSwim(p) == SUCCESS`).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import io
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Curios-Suite-26.4.jar")
JIJ_EXPANDABILITY = "META-INF/jarjar/expandability-neoforge-16.0.0.jar"
EXPANDABILITY_ENTITY_MIXIN = "be/florens/expandability/mixin/swimming/EntityMixin.class"

TARGET_CLASSES = (
    "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler.class",
    "top/theillusivec4/curios/common/network/server/CuriosServerPayloadHandler.class",
    "top/theillusivec4/curios/common/capability/CurioInventoryCapability.class",
    "top/theillusivec4/curios/common/inventory/CurioStacksHandler.class",
    "top/theillusivec4/curios/common/data/CuriosSlotResources.class",
    "top/theillusivec4/curios/common/CuriosCommonEvents.class",
    "top/theillusivec4/curios/api/common/slot/SlotTypePredicate.class",
    "top/theillusivec4/curios/api/common/loot/SetCurioAttributesFunction.class",
    "top/theillusivec4/curios/api/SlotAttribute.class",
    "artifacts/mixin/item/ItemStackMixin.class",
    "artifacts/component/itemdamage/DamageOnAttack.class",
    "artifacts/component/itemdamage/DamageOnBlockMined.class",
    "artifacts/component/itemdamage/DamageOnHurt.class",
    "artifacts/item/ArtifactProperties$CompositeComponentInitializer.class",
    "artifacts/component/itemdamage/DamageOverTime.class",
    "artifacts/network/payload/DoubleJumpPacket.class",
    "artifacts/network/payload/PlaySoundAtPlayerPacket.class",
    "artifacts/mixin/attribute/invincibilityticks/LivingEntityMixin.class",
    "artifacts/component/ability/EntityCondition.class",
    "artifacts/component/ability/mobeffect/EquipmentMobEffect$Ticker.class",
    "artifacts/component/ability/CureEffects$Ticker.class",
    "artifacts/item/UmbrellaHelper.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS18Curios {
    static final String MARKER = "oalgo$S18_CURIOS_PATCHED";
    static final String TX = "top/theillusivec4/curios/OalgoCuriosTx";
    static final String IDYN = "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler";
    static final String ITEM_RES = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String RES = "net/neoforged/neoforge/transfer/resource/Resource";
    static final String STACK = "net/minecraft/world/item/ItemStack";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static void mark(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)));
    }

    static void markInterface(ClassNode cn) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode) {
            cur = cur.getNext();
        }
        return cur;
    }

    static byte[] emitVerified(ClassNode cn) {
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

    // 1. IDynamicStackHandler
    static byte[] patchIDynamicStackHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode ins = findMethod(cn, "insertItem", "(ILnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;");
        ins.instructions.clear();
        ins.tryCatchBlocks.clear();
        ins.localVariables = null;
        InsnList il = ins.instructions;
        LabelNode lNotEmpty = new LabelNode(), lValid = new LabelNode(), lMatch = new LabelNode();
        LabelNode lNonNeg = new LabelNode(), lSimDone = new LabelNode(), lCommit = new LabelNode();
        LabelNode lInsRem = new LabelNode();
        Object[] locBase = new Object[]{IDYN, Opcodes.INTEGER, STACK, Opcodes.INTEGER};
        // if (stack.isEmpty()) return ItemStack.EMPTY;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNotEmpty);
        il.add(fNew(locBase, new Object[]{}));
        // ItemResource resource = ItemResource.of(stack); int toInsert = stack.getCount();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_RES, "of", "(L" + STACK + ";)L" + ITEM_RES + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        Object[] locRes = new Object[]{IDYN, Opcodes.INTEGER, STACK, Opcodes.INTEGER, ITEM_RES, Opcodes.INTEGER};
        // if (simulate)
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCommit));
        // if (!this.isValid(slot, resource)) return stack.copy();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDYN, "isValid", "(IL" + RES + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lValid));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "copy", "()L" + STACK + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lValid);
        il.add(fNew(locRes, new Object[]{}));
        // ItemResource existing = (ItemResource) this.getResource(slot);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDYN, "getResource", "(I)L" + RES + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_RES));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        Object[] locEx = new Object[]{IDYN, Opcodes.INTEGER, STACK, Opcodes.INTEGER, ITEM_RES, Opcodes.INTEGER, ITEM_RES};
        // if (!existing.isEmpty() && !existing.equals(resource)) return stack.copy();
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RES, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMatch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMatch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "copy", "()L" + STACK + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lMatch);
        il.add(fNew(locEx, new Object[]{}));
        // int space = Math.max(0, this.getCapacityAsInt(slot, resource) - this.getAmountAsInt(slot));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDYN, "getCapacityAsInt", "(IL" + RES + ";)I", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDYN, "getAmountAsInt", "(I)I", true));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        Object[] locSp = new Object[]{IDYN, Opcodes.INTEGER, STACK, Opcodes.INTEGER, ITEM_RES, Opcodes.INTEGER, ITEM_RES, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lSimDone));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lSimDone);
        il.add(fNew(locSp, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "copyWithCount", "(I)L" + STACK + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // else: int inserted = OalgoCuriosTx.insertCommit(this, slot, resource, toInsert);
        il.add(lCommit);
        il.add(fNew(locRes, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "insertCommit", "(L" + IDYN + ";IL" + RES + ";I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] locIns = new Object[]{IDYN, Opcodes.INTEGER, STACK, Opcodes.INTEGER, ITEM_RES, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lInsRem));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lInsRem);
        il.add(fNew(locIns, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "copyWithCount", "(I)L" + STACK + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        MethodNode ext = findMethod(cn, "extractItem", "(IIZ)Lnet/minecraft/world/item/ItemStack;");
        ext.instructions.clear();
        ext.tryCatchBlocks.clear();
        ext.localVariables = null;
        InsnList el = ext.instructions;
        LabelNode lAmtPos = new LabelNode(), lExtSimDone = new LabelNode(), lRetEmpty = new LabelNode();
        el.add(new VarInsnNode(Opcodes.ILOAD, 2));
        el.add(new JumpInsnNode(Opcodes.IFGT, lAmtPos));
        el.add(new FieldInsnNode(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";"));
        el.add(new InsnNode(Opcodes.ARETURN));
        el.add(lAmtPos);
        el.add(fNew(new Object[]{IDYN, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDYN, "getAmountAsInt", "(I)I", true));
        el.add(new VarInsnNode(Opcodes.ILOAD, 2));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        el.add(new VarInsnNode(Opcodes.ISTORE, 4)); // extracted
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IDYN, "getResource", "(I)L" + RES + ";", true));
        el.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_RES));
        el.add(new VarInsnNode(Opcodes.ASTORE, 5)); // resource
        Object[] locExt = new Object[]{IDYN, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ITEM_RES};
        el.add(new VarInsnNode(Opcodes.ILOAD, 3));
        el.add(new JumpInsnNode(Opcodes.IFNE, lExtSimDone));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ILOAD, 1));
        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new VarInsnNode(Opcodes.ILOAD, 4));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "extractCommit", "(L" + IDYN + ";IL" + RES + ";I)I", false));
        el.add(new VarInsnNode(Opcodes.ISTORE, 4));
        el.add(lExtSimDone);
        el.add(fNew(locExt, new Object[]{}));
        el.add(new VarInsnNode(Opcodes.ILOAD, 4));
        el.add(new JumpInsnNode(Opcodes.IFLE, lRetEmpty));
        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new VarInsnNode(Opcodes.ILOAD, 4));
        el.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RES, "toStack", "(I)L" + STACK + ";", false));
        el.add(new InsnNode(Opcodes.ARETURN));
        el.add(lRetEmpty);
        el.add(fNew(locExt, new Object[]{}));
        el.add(new FieldInsnNode(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";"));
        el.add(new InsnNode(Opcodes.ARETURN));

        markInterface(cn);
        return emitVerified(cn);
    }

    // 2. CuriosServerPayloadHandler
    static byte[] patchServerPayloadHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        // handleDestroyPacket lambda$0: if (!player.isCreative()) return;
        MethodNode d0 = findMethod(cn, "lambda$handleDestroyPacket$0", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        AbstractInsnNode playerStore = null;
        for (AbstractInsnNode n = d0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                playerStore = n;
                break;
            }
        }
        if (playerStore == null) throw new IllegalStateException("ASTORE 1 not found in lambda$handleDestroyPacket$0");
        LabelNode lCreative = new LabelNode();
        InsnList cGuard = new InsnList();
        cGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isCreative", "()Z", false));
        cGuard.add(new JumpInsnNode(Opcodes.IFNE, lCreative));
        cGuard.add(new InsnNode(Opcodes.RETURN));
        cGuard.add(lCreative);
        cGuard.add(fNew(new Object[]{"net/neoforged/neoforge/network/handling/IPayloadContext", "net/minecraft/world/entity/player/Player"}, new Object[]{}));
        d0.instructions.insert(playerStore, cGuard);
        d0.localVariables = null;

        // lambda$handleDestroyPacket$4: pass ItemStack.EMPTY instead of stack to curio.onUnequip
        MethodNode d4 = findMethod(cn, "lambda$handleDestroyPacket$4", null);
        boolean replacedUnequip = false;
        for (AbstractInsnNode n = d4.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("onUnequip")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    d4.instructions.set(vi, new FieldInsnNode(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";"));
                    replacedUnequip = true;
                    break;
                }
            }
        }
        if (!replacedUnequip) throw new IllegalStateException("onUnequip arg not found in lambda$handleDestroyPacket$4");

        // handlerToggleRender lambda$2: require data.index() >= 0 && stacksHandler.canToggleRendering()
        MethodNode t2 = findMethod(cn, "lambda$handlerToggleRender$2", null);
        LabelNode lToggleOk = new LabelNode();
        InsnList tGuard = new InsnList();
        tGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "top/theillusivec4/curios/common/network/client/CPacketToggleRender", "index", "()I", false));
        tGuard.add(new JumpInsnNode(Opcodes.IFLT, lToggleOk));
        tGuard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "canToggleRendering", "()Z", true));
        LabelNode lProceed = new LabelNode();
        tGuard.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        tGuard.add(lToggleOk);
        tGuard.add(fNew(new Object[]{
            "top/theillusivec4/curios/common/network/client/CPacketToggleRender",
            "net/minecraft/world/entity/player/Player",
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"
        }, new Object[]{}));
        tGuard.add(new InsnNode(Opcodes.RETURN));
        tGuard.add(lProceed);
        tGuard.add(fNew(new Object[]{
            "top/theillusivec4/curios/common/network/client/CPacketToggleRender",
            "net/minecraft/world/entity/player/Player",
            "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"
        }, new Object[]{}));
        t2.instructions.insertBefore(t2.instructions.getFirst(), tGuard);
        t2.localVariables = null;

        mark(cn);
        return emitVerified(cn);
    }

    // 3. CurioInventoryCapability
    static byte[] patchCurioInvCap(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        // loadInventory: allocate fresh ItemStacksResourceHandler(slotType.getSize()) before Cosmetics deserialize
        MethodNode li = findMethod(cn, "loadInventory", "(Lnet/minecraft/nbt/ListTag;)V");
        AbstractInsnNode cosLdc = null;
        for (AbstractInsnNode n = li.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "Cosmetics".equals(l.cst)) {
                cosLdc = n;
                break;
            }
        }
        if (cosLdc == null) throw new IllegalStateException("Cosmetics LDC not found in loadInventory");
        // Find the `deserialize` call after Cosmetics LDC, and find loaded var slot from the first `new ItemStacksResourceHandler`
        int loadedVar = -1;
        int slotTypeVar = -1;
        for (AbstractInsnNode n = li.instructions.getFirst(); n != null && n != cosLdc; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && ti.desc.equals("net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler")) {
                AbstractInsnNode scan = n.getNext();
                for (int k = 0; k < 10 && scan != null; k++, scan = scan.getNext()) {
                    if (scan instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && slotTypeVar == -1) {
                        slotTypeVar = vi.var;
                    }
                    if (scan instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                        loadedVar = vi.var;
                        break;
                    }
                }
                break;
            }
        }
        if (loadedVar < 0 || slotTypeVar < 0) {
            throw new IllegalStateException("Could not find loadedVar/slotTypeVar in loadInventory");
        }
        AbstractInsnNode cosDeserLoad = null;
        for (AbstractInsnNode n = cosLdc; n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == loadedVar) {
                cosDeserLoad = n;
                break;
            }
        }
        if (cosDeserLoad == null) throw new IllegalStateException("Could not find loaded ALOAD for Cosmetics");
        InsnList fresh = new InsnList();
        fresh.add(new TypeInsnNode(Opcodes.NEW, "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler"));
        fresh.add(new InsnNode(Opcodes.DUP));
        fresh.add(new VarInsnNode(Opcodes.ALOAD, slotTypeVar));
        fresh.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/ISlotType", "getSize", "()I", true));
        fresh.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler", "<init>", "(I)V", false));
        fresh.add(new VarInsnNode(Opcodes.ASTORE, loadedVar));
        li.instructions.insertBefore(cosDeserLoad, fresh);
        li.localVariables = null;

        // loadStacks: else branch calls loseInvalidStack(loadedStack) (var 6) instead of stack (var 5)
        MethodNode ls = findMethod(cn, "loadStacks", null);
        boolean fixedLs = false;
        for (AbstractInsnNode n = ls.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("loseInvalidStack")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                    vi.var = 6;
                    fixedLs = true;
                    break;
                }
            }
        }
        if (!fixedLs) throw new IllegalStateException("loseInvalidStack(stack) not found in loadStacks");

        mark(cn);
        return emitVerified(cn);
    }

    // 4. CurioStacksHandler
    static byte[] patchCurioStacksHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        // resize: before cosmeticStackHandler.shrink(change), call loseStacks(cosmeticStackHandler, identifier, change)
        MethodNode resize = findMethod(cn, "resize", "(I)V");
        AbstractInsnNode cosShrinkField = null;
        for (AbstractInsnNode n = resize.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("cosmeticStackHandler")) {
                AbstractInsnNode scan = nextReal(nextReal(n));
                if (scan instanceof MethodInsnNode mi && mi.name.equals("shrink")) {
                    cosShrinkField = n.getPrevious();
                    while (cosShrinkField instanceof LineNumberNode || cosShrinkField instanceof LabelNode) {
                        cosShrinkField = cosShrinkField.getPrevious();
                    }
                    break;
                }
            }
        }
        if (cosShrinkField == null) throw new IllegalStateException("cosmeticStackHandler.shrink not found in resize");
        InsnList loseCos = new InsnList();
        loseCos.add(new VarInsnNode(Opcodes.ALOAD, 0));
        loseCos.add(new VarInsnNode(Opcodes.ALOAD, 0));
        loseCos.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cosmeticStackHandler",
            "Ltop/theillusivec4/curios/common/inventory/CuriosStacksResourceHandler;"));
        loseCos.add(new VarInsnNode(Opcodes.ALOAD, 0));
        loseCos.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "identifier", "Ljava/lang/String;"));
        loseCos.add(new VarInsnNode(Opcodes.ILOAD, 3));
        loseCos.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "loseStacks",
            "(L" + IDYN + ";Ljava/lang/String;I)V", false));
        resize.instructions.insertBefore(cosShrinkField, loseCos);
        resize.localVariables = null;

        // deserialize: replace list.size() loop upper bounds for renders/activeStates with Math.min(list.size(), current.size())
        MethodNode deser = findMethod(cn, "deserialize", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        int clamped = 0;
        for (AbstractInsnNode n = deser.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/List") && mi.name.equals("size") && mi.desc.equals("()I")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                    AbstractInsnNode prev = n.getPrevious();
                    while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                        int curVar = vi.var + 1;
                        InsnList minCall = new InsnList();
                        minCall.add(new VarInsnNode(Opcodes.ALOAD, curVar));
                        minCall.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                        minCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                        deser.instructions.insert(n, minCall);
                        clamped++;
                    }
                }
            }
        }
        if (clamped != 2) throw new IllegalStateException("Expected 2 clamped loops in deserialize, got " + clamped);
        deser.localVariables = null;

        mark(cn);
        return emitVerified(cn);
    }

    // 5. CuriosSlotResources
    static byte[] patchSlotResources(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("computeIfPresent")) {
                    mi.name = "compute";
                    count++;
                }
            }
        }
        if (count == 0) throw new IllegalStateException("computeIfPresent not found in CuriosSlotResources");
        mark(cn);
        return emitVerified(cn);
    }

    // 6. CuriosCommonEvents
    static byte[] patchCommonEvents(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        // curioRightClick lambda$1: replace extractSimulate(..., ItemResource.of(stack), stack.getMaxStackSize()) == stack.getCount()
        // with ItemResource.of(present), present.getMaxStackSize(), present.getCount()
        MethodNode cr = findMethod(cn, "lambda$curioRightClick$1", null);
        MethodInsnNode simCall = null;
        for (AbstractInsnNode n = cr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(TX) && mi.name.equals("extractSimulate")) {
                simCall = mi;
                break;
            }
        }
        if (simCall == null) throw new IllegalStateException("extractSimulate not found in lambda$curioRightClick$1");
        // Locate `present` local var stored right before extractSimulate: `stackHandler.getStackInSlot(i); ASTORE present`
        int presentVar = -1;
        for (AbstractInsnNode n = simCall.getPrevious(); n != null; n = n.getPrevious()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getStackInSlot")) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    presentVar = vi.var;
                    break;
                }
            }
        }
        if (presentVar < 0) throw new IllegalStateException("Could not find present local var in lambda$curioRightClick$1");
        int replacedArgs = 0;
        for (AbstractInsnNode n = simCall.getPrevious(); n != null && replacedArgs < 2; n = n.getPrevious()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                vi.var = presentVar;
                replacedArgs++;
            }
        }
        AbstractInsnNode countLoad = nextReal(simCall);
        if (!(countLoad instanceof VarInsnNode viCount) || viCount.getOpcode() != Opcodes.ALOAD || viCount.var != 1) {
            throw new IllegalStateException("Expected ALOAD 1 (stack.getCount()) after extractSimulate");
        }
        viCount.var = presentVar;
        if (replacedArgs != 2) throw new IllegalStateException("Expected 2 stack arg replacements before extractSimulate");

        // enderManAnger: move enderManMaskCache.put(uuid, Pair.of(gameTime, false)) from end to BEFORE ifPresent
        MethodNode ema = findMethod(cn, "enderManAnger", "(Lnet/neoforged/neoforge/event/entity/living/EndermanAngerEvent;)V");
        AbstractInsnNode ifPresCall = null;
        for (AbstractInsnNode n = ema.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("ifPresent")) {
                ifPresCall = n;
                break;
            }
        }
        if (ifPresCall == null) throw new IllegalStateException("Optional.ifPresent not found in enderManAnger");
        AbstractInsnNode getCacheStart = null;
        AbstractInsnNode popAfterPut = null;
        for (AbstractInsnNode n = ifPresCall.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("enderManMaskCache")) {
                getCacheStart = n;
            }
            if (getCacheStart != null && n.getOpcode() == Opcodes.POP) {
                popAfterPut = n;
                break;
            }
        }
        if (getCacheStart == null || popAfterPut == null) {
            throw new IllegalStateException("Could not find trailing enderManMaskCache.put block in enderManAnger");
        }
        // Find CuriosApi.getCuriosInventory(player) before ifPresent
        AbstractInsnNode getInvStart = null;
        for (AbstractInsnNode n = ifPresCall.getPrevious(); n != null; n = n.getPrevious()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getCuriosInventory")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                getInvStart = prev;
                break;
            }
        }
        if (getInvStart == null) throw new IllegalStateException("getCuriosInventory not found in enderManAnger");
        List<AbstractInsnNode> moveNodes = new ArrayList<>();
        for (AbstractInsnNode c = getCacheStart; c != null; c = c.getNext()) {
            moveNodes.add(c);
            if (c == popAfterPut) break;
        }
        InsnList moved = new InsnList();
        for (AbstractInsnNode c : moveNodes) {
            ema.instructions.remove(c);
            if (!(c instanceof LineNumberNode)) moved.add(c);
        }
        ema.instructions.insertBefore(getInvStart, moved);
        ema.localVariables = null;

        mark(cn);
        return emitVerified(cn);
    }

    // 7. SlotTypePredicate
    static byte[] patchSlotTypePredicate(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "matches", "(Ltop/theillusivec4/curios/api/type/ISlotType;)Z");
        // Replace entire loop at head with:
        //   if (!this.id().isEmpty() && !this.id().contains(slotType.getId())) return false;
        AbstractInsnNode firstAfterLoop = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("size")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                firstAfterLoop = prev;
                break;
            }
        }
        if (firstAfterLoop == null) throw new IllegalStateException("Could not find size() call in SlotTypePredicate.matches");
        AbstractInsnNode cur = m.instructions.getFirst();
        while (cur != null && cur != firstAfterLoop) {
            AbstractInsnNode nx = cur.getNext();
            m.instructions.remove(cur);
            cur = nx;
        }
        LabelNode lCheckRest = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "id", "()Ljava/util/List;", false));
        head.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        head.add(new JumpInsnNode(Opcodes.IFNE, lCheckRest));
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "id", "()Ljava/util/List;", false));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/ISlotType", "getId", "()Ljava/lang/String;", true));
        head.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
        head.add(new JumpInsnNode(Opcodes.IFNE, lCheckRest));
        head.add(new InsnNode(Opcodes.ICONST_0));
        head.add(new InsnNode(Opcodes.IRETURN));
        head.add(lCheckRest);
        head.add(fNew(new Object[]{cn.name, "top/theillusivec4/curios/api/type/ISlotType"}, new Object[]{}));
        m.instructions.insertBefore(firstAfterLoop, head);
        m.localVariables = null;

        mark(cn);
        return emitVerified(cn);
    }

    // 8. SetCurioAttributesFunction
    static byte[] patchSetCurioAttrs(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "updateModifiers", null);
        MethodInsnNode randCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/Util") && mi.name.equals("getRandom")) {
                randCall = mi;
                break;
            }
        }
        if (randCall == null) throw new IllegalStateException("Util.getRandom not found in updateModifiers");
        String helperName = "oalgo$pickSlotPredicate";
        randCall.setOpcode(Opcodes.INVOKESTATIC);
        randCall.owner = cn.name;
        randCall.name = helperName;
        randCall.desc = "(Ljava/util/List;Lnet/minecraft/util/RandomSource;)Ljava/lang/Object;";
        randCall.itf = false;

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName, "(Ljava/util/List;Lnet/minecraft/util/RandomSource;)Ljava/lang/Object;", null, null);
        InsnList hl = helper.instructions;
        LabelNode lNonEmpty = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, "top/theillusivec4/curios/api/common/slot/SlotTypePredicate",
            "ANY", "Ltop/theillusivec4/curios/api/common/slot/SlotTypePredicate;"));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lNonEmpty);
        hl.add(fNew(new Object[]{"java/util/List", "net/minecraft/util/RandomSource"}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Util", "getRandom",
            "(Ljava/util/List;Lnet/minecraft/util/RandomSource;)Ljava/lang/Object;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        mark(cn);
        return emitVerified(cn);
    }

    // 9. SlotAttribute
    static byte[] patchSlotAttribute(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        boolean replacedMap = false;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && ti.desc.equals("it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap")) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap") && mi.name.equals("<init>")) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                replacedMap = true;
            }
        }
        if (!replacedMap) throw new IllegalStateException("Object2ObjectArrayMap not found in SlotAttribute.<clinit>");

        MethodNode tc = findMethod(cn, "toComponent", null);
        boolean replacedAbs = false;
        for (AbstractInsnNode n = tc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DCONST_1) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DLOAD) {
                    tc.instructions.insertBefore(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
                    replacedAbs = true;
                    break;
                }
            }
        }
        if (!replacedAbs) throw new IllegalStateException("value > 1.0 check not found in SlotAttribute.toComponent");

        mark(cn);
        return emitVerified(cn);
    }

    // 10. artifacts/mixin/item/ItemStackMixin
    static byte[] patchItemStackMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "onItemDamaged", null);
        m.desc = "(ILnet/minecraft/world/entity/LivingEntity;Ljava/util/function/Consumer;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        m.signature = null;
        boolean updatedAnn = false;
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc)) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("method".equals(an.values.get(i))) {
                            an.values.set(i + 1, List.of(
                                "applyDamage(ILnet/minecraft/world/entity/LivingEntity;Ljava/util/function/Consumer;)V"));
                            updatedAnn = true;
                        }
                    }
                }
            }
        }
        if (!updatedAnn) throw new IllegalStateException("@Inject method not found on ItemStackMixin.onItemDamaged");
        m.localVariables = null;
        m.instructions.clear();
        InsnList il = m.instructions;
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "artifacts/util/ItemDamageUtil",
            "needsRepair", "(L" + STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isBroken", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "copy", "()L" + STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer",
            "accept", "(Ljava/lang/Object;)V", true));
        il.add(lEnd);
        il.add(fNew(new Object[]{cn.name, Opcodes.INTEGER, "net/minecraft/world/entity/LivingEntity",
            "java/util/function/Consumer", "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", STACK}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mark(cn);
        return emitVerified(cn);
    }

    // 11. DamageOnAttack, DamageOnBlockMined, DamageOnHurt
    static byte[] patchDamageDurationCodec(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        int count = 0;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("artifacts/config/value/ValueTypes") && fi.name.equals("DURATION")) {
                fi.name = "NON_NEGATIVE_INT";
                count++;
            }
        }
        if (count != 1) throw new IllegalStateException("Expected 1 ValueTypes.DURATION in " + cn.name + ".<clinit>, got " + count);
        mark(cn);
        return emitVerified(cn);
    }

    // 12. ArtifactProperties$CompositeComponentInitializer
    static byte[] patchCompositeInit(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "lambda$addTo$0", null);
        MethodInsnNode toList = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("toList")) {
                toList = mi;
                break;
            }
        }
        if (toList == null) throw new IllegalStateException("Stream.toList not found in lambda$addTo$0");
        InsnList flt = new InsnList();
        flt.add(new InvokeDynamicInsnNode(
            "test",
            "()Ljava/util/function/Predicate;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;", false),
            Type.getType("(Ljava/lang/Object;)Z"),
            new Handle(Opcodes.H_INVOKESTATIC, "java/util/Objects", "nonNull", "(Ljava/lang/Object;)Z", false),
            Type.getType("(Ljava/lang/Object;)Z")));
        flt.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream",
            "filter", "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true));
        m.instructions.insertBefore(toList, flt);

        mark(cn);
        return emitVerified(cn);
    }

    // 13. DamageOverTime
    static byte[] patchDamageOverTime(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) {
            MethodNode chk = findMethod(cn, "lambda$onLivingUpdate$0",
                "(Lnet/minecraft/world/entity/LivingEntity;Lartifacts/component/itemdamage/DamageOverTime;Lartifacts/equipment/EquipmentSlotAccess;)V");
            boolean bad = false;
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("artifacts/equipment/EquipmentSlotAccess")
                    && mi.name.equals("hurtAndBreak") && mi.getOpcode() != Opcodes.INVOKEINTERFACE) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("artifacts/equipment/EquipmentSlotAccess")
                    && mi.name.equals("hurtAndBreak") && mi.getOpcode() != Opcodes.INVOKEINTERFACE) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.itf = true;
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "lambda$onLivingUpdate$0",
            "(Lnet/minecraft/world/entity/LivingEntity;Lartifacts/component/itemdamage/DamageOverTime;Lartifacts/equipment/EquipmentSlotAccess;)V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lEnd = new LabelNode(), lSubOne = new LabelNode();
        // if (!component.condition.test(entity)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "condition", "Lartifacts/component/ability/EntityCondition;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "artifacts/component/ability/EntityCondition",
            "test", "(Lnet/minecraft/world/entity/LivingEntity;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        // double dpt = component.damagePerSecond.get() / 20.0;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "damagePerSecond", "Lartifacts/config/value/Value;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "artifacts/config/value/Value", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new LdcInsnNode(20.0));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new VarInsnNode(Opcodes.DSTORE, 3));
        // if (dpt <= 0.0 || !Double.isFinite(dpt)) return;
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLE, lEnd));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        // if (dpt >= 1.0) { slot.hurtAndBreak(dpt); return; }
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSubOne));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotAccess",
            "hurtAndBreak", "(D)V", true));
        il.add(new InsnNode(Opcodes.RETURN));
        // long interval = Math.round(1.0 / dpt); if (interval <= 0L || interval > Integer.MAX_VALUE) return;
        il.add(lSubOne);
        Object[] locD = new Object[]{"net/minecraft/world/entity/LivingEntity", cn.name,
            "artifacts/equipment/EquipmentSlotAccess", Opcodes.DOUBLE};
        il.add(fNew(locD, new Object[]{}));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 5));
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, lEnd));
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new LdcInsnNode(Long.valueOf(Integer.MAX_VALUE)));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGT, lEnd));
        // if (entity.tickCount % (int) interval == 0) slot.hurtAndBreak(1.0);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/Entity", "tickCount", "I"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 5));
        il.add(new InsnNode(Opcodes.L2I));
        il.add(new InsnNode(Opcodes.IREM));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "artifacts/equipment/EquipmentSlotAccess",
            "hurtAndBreak", "(D)V", true));
        il.add(lEnd);
        il.add(fNew(new Object[]{"net/minecraft/world/entity/LivingEntity", cn.name,
            "artifacts/equipment/EquipmentSlotAccess"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mark(cn);
        return emitVerified(cn);
    }

    // 14. DoubleJumpPacket
    static byte[] patchDoubleJumpPacket(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) {
            MethodNode chk = findMethod(cn, "lambda$apply$0", "(Lnet/minecraft/server/level/ServerPlayer;)V");
            boolean bad = false;
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.desc.equals("Lartifacts/registry/ModDataComponents$ComponentType$Singleton;")) bad = true;
                if (n instanceof MethodInsnNode mi && (mi.owner.equals("artifacts/registry/ModDataComponents$ComponentType$Singleton")
                    || mi.owner.equals("artifacts/component/EquipmentAbility$Query")
                    || mi.desc.contains("EquipmentAbility$Query"))) bad = true;
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.desc.equals("Lartifacts/registry/ModDataComponents$ComponentType$Singleton;")) {
                    fi.desc = "Lartifacts/component/ComponentType$Singleton;";
                }
                if (n instanceof MethodInsnNode mi) {
                    if (mi.owner.equals("artifacts/registry/ModDataComponents$ComponentType$Singleton")) {
                        mi.owner = "artifacts/component/ComponentType$Singleton";
                        mi.desc = "(Lnet/minecraft/world/entity/LivingEntity;)Lartifacts/component/ComponentQuery;";
                    } else if (mi.owner.equals("artifacts/component/EquipmentAbility$Query")) {
                        mi.owner = "artifacts/component/ComponentQuery";
                    }
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        MethodNode app = findMethod(cn, "apply", "(Lartifacts/network/PayloadContext;)V");
        FieldInsnNode djGet = null;
        for (AbstractInsnNode n = app.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("DOUBLE_JUMP")) {
                djGet = fi;
                break;
            }
        }
        if (djGet == null) throw new IllegalStateException("DOUBLE_JUMP GETSTATIC not found in DoubleJumpPacket.apply");
        AbstractInsnNode ifeq = null;
        for (AbstractInsnNode n = djGet; n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                ifeq = ji;
                break;
            }
        }
        if (ifeq == null) throw new IllegalStateException("IFEQ after DOUBLE_JUMP check not found");
        AbstractInsnNode cur = djGet;
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            app.instructions.remove(cur);
            if (cur == ifeq) break;
            cur = nx;
        }
        app.localVariables = null;

        MethodNode l0 = findMethod(cn, "lambda$apply$0", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        LabelNode lHas = new LabelNode();
        InsnList check = new InsnList();
        check.add(new FieldInsnNode(Opcodes.GETSTATIC, "artifacts/registry/ModDataComponents",
            "DOUBLE_JUMP", "Lartifacts/component/ComponentType$Singleton;"));
        check.add(new VarInsnNode(Opcodes.ALOAD, 0));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "artifacts/component/ComponentType$Singleton",
            "on", "(Lnet/minecraft/world/entity/LivingEntity;)Lartifacts/component/ComponentQuery;", false));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "artifacts/component/ComponentQuery", "findAny", "()Z", false));
        check.add(new JumpInsnNode(Opcodes.IFNE, lHas));
        check.add(new InsnNode(Opcodes.RETURN));
        check.add(lHas);
        check.add(fNew(new Object[]{"net/minecraft/server/level/ServerPlayer"}, new Object[]{}));
        l0.instructions.insertBefore(l0.instructions.getFirst(), check);
        l0.localVariables = null;

        mark(cn);
        return emitVerified(cn);
    }

    // 15. PlaySoundAtPlayerPacket
    static byte[] patchPlaySoundPacket(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) {
            MethodNode chk = findMethod(cn, "apply", "(Lartifacts/network/PayloadContext;)V");
            boolean bad = false;
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("artifacts/network/PayloadContext")
                    && mi.name.equals("queue") && mi.getOpcode() != Opcodes.INVOKEVIRTUAL) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("artifacts/network/PayloadContext")
                    && mi.name.equals("queue") && mi.getOpcode() != Opcodes.INVOKEVIRTUAL) {
                    mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                    mi.itf = false;
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        MethodNode app = findMethod(cn, "apply", "(Lartifacts/network/PayloadContext;)V");
        String bodyName = "oalgo$playSoundOnThread";
        MethodNode body = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            bodyName, "(Lartifacts/network/PayloadContext;)V", null, null);
        for (AbstractInsnNode n = app.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            app.instructions.remove(n);
            if (!(n instanceof LineNumberNode)) body.instructions.add(n);
            n = nx;
        }
        body.localVariables = null;
        cn.methods.add(body);

        app.tryCatchBlocks.clear();
        app.localVariables = null;
        InsnList il = app.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InvokeDynamicInsnNode(
            "run",
            "(L" + cn.name + ";Lartifacts/network/PayloadContext;)Ljava/lang/Runnable;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;", false),
            Type.getType("()V"),
            new Handle(Opcodes.H_INVOKESPECIAL, cn.name, bodyName, "(Lartifacts/network/PayloadContext;)V", false),
            Type.getType("()V")));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "artifacts/network/PayloadContext",
            "queue", "(Ljava/lang/Runnable;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        mark(cn);
        return emitVerified(cn);
    }

    // 16. artifacts/mixin/attribute/invincibilityticks/LivingEntityMixin
    static byte[] patchInvincMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "hurt", null);
        boolean patched = false;
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc)) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("at".equals(an.values.get(i))) {
                            Object atVal = an.values.get(i + 1);
                            List<?> list = atVal instanceof List<?> l ? l : List.of(atVal);
                            for (Object elem : list) {
                                if (elem instanceof AnnotationNode atAnn) {
                                    atAnn.values.add("ordinal");
                                    atAnn.values.add(Integer.valueOf(1));
                                    patched = true;
                                }
                            }
                        }
                    }
                }
            }
        }
        if (!patched) throw new IllegalStateException("@At not found in invincibilityticks/LivingEntityMixin.hurt");
        mark(cn);
        return emitVerified(cn);
    }

    // 17. EntityCondition.isOnFluid
    static byte[] patchEntityCondition(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "isOnFluid", null);
        boolean patched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DCONST_1) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DREM) {
                    m.instructions.insertBefore(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "frac", "(D)D", false));
                    m.instructions.remove(n);
                    m.instructions.remove(nx);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("DCONST_1; DREM not found in EntityCondition.isOnFluid");
        mark(cn);
        return emitVerified(cn);
    }

    // 18. EquipmentMobEffect$Ticker.onUnequip
    static byte[] patchEquipMobEffect(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "onUnequip",
            "(Lartifacts/component/ability/mobeffect/EquipmentMobEffect;Lnet/minecraft/world/entity/LivingEntity;)V");
        boolean patched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getDuration")) {
                AbstractInsnNode a = nextReal(mi);
                AbstractInsnNode b = nextReal(a);
                AbstractInsnNode c = nextReal(b);
                AbstractInsnNode d = nextReal(c);
                if (a instanceof IntInsnNode i1 && i1.operand == 20
                    && b != null && b.getOpcode() == Opcodes.IMUL
                    && c instanceof IntInsnNode i2 && i2.operand == 19
                    && d != null && d.getOpcode() == Opcodes.IADD) {
                    m.instructions.remove(a);
                    m.instructions.remove(b);
                    m.instructions.remove(c);
                    m.instructions.remove(d);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("* 20 + 19 not found in EquipmentMobEffect$Ticker.onUnequip");
        mark(cn);
        return emitVerified(cn);
    }

    // 19. CureEffects$Ticker
    static byte[] patchCureEffects(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) {
            MethodNode chk = findMethod(cn, "lambda$wornTick$1", null);
            boolean bad = false;
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("removeEffect")
                    && !mi.desc.equals("(Lnet/minecraft/core/Holder;)Z")) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("removeEffect")
                    && !mi.desc.equals("(Lnet/minecraft/core/Holder;)Z")) {
                    mi.desc = "(Lnet/minecraft/core/Holder;)Z";
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        MethodNode wt = findMethod(cn, "wornTick",
            "(Lartifacts/component/ability/CureEffects;Lartifacts/equipment/EquipmentSlotAccess;"
                + "Lnet/minecraft/world/entity/LivingEntity;ZZ)V");
        LabelNode lServer = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level",
            "()Lnet/minecraft/world/level/Level;", false));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lServer);
        g.add(fNew(new Object[]{cn.name, "artifacts/component/ability/CureEffects",
            "artifacts/equipment/EquipmentSlotAccess", "net/minecraft/world/entity/LivingEntity",
            Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        wt.instructions.insertBefore(wt.instructions.getFirst(), g);
        wt.localVariables = null;

        MethodNode l1 = findMethod(cn, "lambda$wornTick$1", null);
        boolean patched = false;
        for (AbstractInsnNode n = l1.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("removeEffectNoUpdate")) {
                mi.name = "removeEffect";
                mi.desc = "(Lnet/minecraft/core/Holder;)Z";
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("removeEffectNoUpdate not found in CureEffects$Ticker.lambda$wornTick$1");
        mark(cn);
        return emitVerified(cn);
    }

    // 20. UmbrellaHelper.shouldGlide
    static byte[] patchUmbrella(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "shouldGlide", "(Lnet/minecraft/world/entity/LivingEntity;)Z");
        boolean patched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isHoldingUmbrellaUpright")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev instanceof LineNumberNode || prev instanceof LabelNode) prev = prev.getPrevious();
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    m.instructions.set(prev, new InsnNode(Opcodes.ICONST_0));
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("allowCosmetic=true not found in UmbrellaHelper.shouldGlide");
        mark(cn);
        return emitVerified(cn);
    }

    // 21. ExpandAbility EntityMixin.shouldPlayWaterSwimSound (nested JiJ)
    static byte[] patchExpandabilityEntityMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethod(cn, "shouldPlayWaterSwimSound", "(Lnet/minecraft/world/entity/Entity;)Z");
        JumpInsnNode isInWaterJump = null;
        LabelNode trueLabel = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isInWater")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    isInWaterJump = ji;
                }
            }
            if (isInWaterJump != null && n.getOpcode() == Opcodes.ICONST_1 && trueLabel == null) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof LabelNode ln) {
                    trueLabel = ln;
                } else {
                    trueLabel = new LabelNode();
                    m.instructions.insertBefore(n, trueLabel);
                }
                break;
            }
        }
        if (isInWaterJump == null || trueLabel == null) {
            throw new IllegalStateException("Could not locate isInWater() IFNE / trueLabel in shouldPlayWaterSwimSound");
        }
        m.instructions.insert(trueLabel, fNew(new Object[]{
            cn.name, "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/Avatar", cn.name
        }, new Object[]{}));
        isInWaterJump.label = trueLabel;
        mark(cn);
        return emitVerified(cn);
    }

    static byte[] dispatch(String rel, byte[] in, boolean checkOnly) {
        return switch (rel) {
            case "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler.class" -> patchIDynamicStackHandler(in, checkOnly);
            case "top/theillusivec4/curios/common/network/server/CuriosServerPayloadHandler.class" -> patchServerPayloadHandler(in, checkOnly);
            case "top/theillusivec4/curios/common/capability/CurioInventoryCapability.class" -> patchCurioInvCap(in, checkOnly);
            case "top/theillusivec4/curios/common/inventory/CurioStacksHandler.class" -> patchCurioStacksHandler(in, checkOnly);
            case "top/theillusivec4/curios/common/data/CuriosSlotResources.class" -> patchSlotResources(in, checkOnly);
            case "top/theillusivec4/curios/common/CuriosCommonEvents.class" -> patchCommonEvents(in, checkOnly);
            case "top/theillusivec4/curios/api/common/slot/SlotTypePredicate.class" -> patchSlotTypePredicate(in, checkOnly);
            case "top/theillusivec4/curios/api/common/loot/SetCurioAttributesFunction.class" -> patchSetCurioAttrs(in, checkOnly);
            case "top/theillusivec4/curios/api/SlotAttribute.class" -> patchSlotAttribute(in, checkOnly);
            case "artifacts/mixin/item/ItemStackMixin.class" -> patchItemStackMixin(in, checkOnly);
            case "artifacts/component/itemdamage/DamageOnAttack.class",
                 "artifacts/component/itemdamage/DamageOnBlockMined.class",
                 "artifacts/component/itemdamage/DamageOnHurt.class" -> patchDamageDurationCodec(in, checkOnly);
            case "artifacts/item/ArtifactProperties$CompositeComponentInitializer.class" -> patchCompositeInit(in, checkOnly);
            case "artifacts/component/itemdamage/DamageOverTime.class" -> patchDamageOverTime(in, checkOnly);
            case "artifacts/network/payload/DoubleJumpPacket.class" -> patchDoubleJumpPacket(in, checkOnly);
            case "artifacts/network/payload/PlaySoundAtPlayerPacket.class" -> patchPlaySoundPacket(in, checkOnly);
            case "artifacts/mixin/attribute/invincibilityticks/LivingEntityMixin.class" -> patchInvincMixin(in, checkOnly);
            case "artifacts/component/ability/EntityCondition.class" -> patchEntityCondition(in, checkOnly);
            case "artifacts/component/ability/mobeffect/EquipmentMobEffect$Ticker.class" -> patchEquipMobEffect(in, checkOnly);
            case "artifacts/component/ability/CureEffects$Ticker.class" -> patchCureEffects(in, checkOnly);
            case "artifacts/item/UmbrellaHelper.class" -> patchUmbrella(in, checkOnly);
            case "be/florens/expandability/mixin/swimming/EntityMixin.class" -> patchExpandabilityEntityMixin(in, checkOnly);
            default -> throw new IllegalArgumentException("Unexpected class: " + rel);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) throw new IllegalArgumentException("mode apply|check");
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        int pending = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            byte[] in = Files.readAllBytes(inDir.resolve(rel));
            byte[] out = dispatch(rel, in, checkOnly);
            if (out != null) {
                pending++;
                if (!checkOnly) {
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }
        System.out.println("PENDING=" + pending);
        if (checkOnly && pending > 0) System.exit(2);
    }
}
"""


def _rewrite_nested_jij(jij_bytes: bytes, class_replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(jij_bytes), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            data = class_replacements.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data, compress_type=info.compress_type, compresslevel=6 if info.compress_type == zipfile.ZIP_DEFLATED else None)
    return buf.getvalue()


def _run_asm(mode: str, jar_path: Path, asm_dir: Path | None = None) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s18_curios_") as tmp_s:
        tmp = Path(tmp_s)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        cls_dir = tmp / "cls"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()
        src = tmp / "PatchS18Curios.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")

        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            jij_bytes = zf.read(JIJ_EXPANDABILITY)
            with zipfile.ZipFile(io.BytesIO(jij_bytes), "r") as nj:
                dest = in_dir / EXPANDABILITY_ENTITY_MIXIN
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(nj.read(EXPANDABILITY_ENTITY_MIXIN))

        subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(src)], check=True)
        all_rels = [*TARGET_CLASSES, EXPANDABILITY_ENTITY_MIXIN]
        res = subprocess.run(
            [java, "-cp", f"{cls_dir};{asm_cp}", "PatchS18Curios", mode, str(in_dir), str(out_dir), *all_rels],
            capture_output=True,
            text=True,
        )
        if res.returncode not in (0, 2) or (mode == "apply" and res.returncode != 0):
            raise RuntimeError(f"ASM {mode} failed rc={res.returncode}\n{res.stdout}\n{res.stderr}")
        replacements: dict[str, bytes] = {}
        if mode == "apply":
            for rel in TARGET_CLASSES:
                p = out_dir / rel
                if p.exists():
                    replacements[rel] = p.read_bytes()
            ep = out_dir / EXPANDABILITY_ENTITY_MIXIN
            if ep.exists():
                replacements[JIJ_EXPANDABILITY] = _rewrite_nested_jij(
                    jij_bytes, {EXPANDABILITY_ENTITY_MIXIN: ep.read_bytes()}
                )
        return res.returncode, replacements


def verify_hotspot(jar_path: Path) -> bool:
    import os

    java = find_java_tool("java")
    javac = find_java_tool("javac")
    sep = ";" if sys.platform == "win32" else ":"
    override_cp = os.environ.get("OALGO_VERIFY_CP")
    game_cp = override_cp if override_cp else find_game_classpath()
    probe_src = r"""
public class VerifyS18Curios {
    public static void main(String[] args) throws Throwable {
        ClassLoader cl = VerifyS18Curios.class.getClassLoader();
        for (String name : args) {
            Class<?> c = Class.forName(name, false, cl);
            c.getDeclaredMethods();
            c.getDeclaredConstructors();
            c.getDeclaredFields();
            System.out.println("VERIFIED " + name);
        }
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="s18_curios_ver_") as tmp_s:
        tmp = Path(tmp_s)
        jij_out = tmp / "expandability.jar"
        with zipfile.ZipFile(jar_path, "r") as zf:
            jij_out.write_bytes(zf.read(JIJ_EXPANDABILITY))
        src = tmp / "VerifyS18Curios.java"
        src.write_text(probe_src, encoding="utf-8")
        subprocess.run([javac, "-d", str(tmp), str(src)], check=True)
        cls_names = [c[:-6].replace("/", ".") for c in (*TARGET_CLASSES, EXPANDABILITY_ENTITY_MIXIN)]
        full_cp = f"{tmp}{sep}{jar_path}{sep}{jij_out}{sep}{game_cp}".replace("\\", "/")
        argfile = tmp / "cp.arg"
        argfile.write_text(f"-cp\n\"{full_cp}\"\n", encoding="utf-8")
        res = subprocess.run(
            [java, "-Xverify:all", f"@{argfile}", "VerifyS18Curios", *cls_names],
            capture_output=True,
            text=True,
        )
        print(res.stdout.strip())
        if res.returncode != 0:
            print(res.stderr.strip(), file=sys.stderr)
            return False
        return True


def _zip_stats(jar_path: Path) -> tuple[int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij: list[str] = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as nj:
                    if nj.testzip() is not None:
                        bad_jij.append(n)
        return dups, bad_jij


def apply_jar(jar_path: Path, asm_dir: Path | None = None) -> int:
    _, reps = _run_asm("apply", jar_path, asm_dir)
    if not reps:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, reps)
    verify_zip_integrity(jar_path)
    dups, bad_jij = _zip_stats(jar_path)
    print(f"PATCHED {jar_path.name} ({len(reps)} entries) sha256={sha256_file(jar_path)} dups={dups} bad_jij={bad_jij}")
    return 0 if dups == 0 and not bad_jij else 1


def check_jar(jar_path: Path, asm_dir: Path | None = None) -> int:
    rc, _ = _run_asm("check", jar_path, asm_dir)
    if rc == 0:
        print(f"PATCHED {jar_path.name} (pending=0, already={len(TARGET_CLASSES) + 1})")
        return 0
    print(f"UNPATCHED {jar_path.name}")
    return 1


def self_test(jar_path: Path, asm_dir: Path | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="s18_curios_test_") as tmp_s:
        tmp = Path(tmp_s)
        j1 = tmp / "a.jar"
        j2 = tmp / "b.jar"
        j3 = tmp / "c.jar"
        shutil.copy2(jar_path, j1)
        apply_jar(j1, asm_dir)
        h1 = sha256_file(j1)
        shutil.copy2(j1, j2)
        apply_jar(j2, asm_dir)
        h2 = sha256_file(j2)
        idem = h1 == h2 and check_jar(j1, asm_dir) == 0

        shutil.copy2(jar_path, j3)
        apply_jar(j3, asm_dir)
        det = sha256_file(j3) == h1

        j4 = tmp / "neg.jar"
        with zipfile.ZipFile(j1, "r") as zin, zipfile.ZipFile(j4, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename == TARGET_CLASSES[0]:
                    continue
                zout.writestr(info, zin.read(info.filename))
        neg = False
        try:
            check_jar(j4, asm_dir)
        except Exception:
            neg = True

        verify_zip_integrity(j1)
        dups, bad_jij = _zip_stats(j1)
        jvm_ok = verify_hotspot(j1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip=None dups={dups} bad_jij={bad_jij} JVM={jvm_ok}")
        return 0 if (idem and det and neg and dups == 0 and not bad_jij and jvm_ok) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    parser.add_argument("--asm-dir", type=Path, default=None)
    args = parser.parse_args()
    if args.apply:
        return apply_jar(args.jar, args.asm_dir)
    if args.check:
        return check_jar(args.jar, args.asm_dir)
    return self_test(args.jar, args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
