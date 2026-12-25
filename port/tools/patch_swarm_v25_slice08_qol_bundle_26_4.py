#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + TOML bug-fix patcher for QoL-Bundle-26.4.jar.

Fixes (merged-suites-v5/QoL-Bundle-26.4.jar):
1. `META-INF/neoforge.mods.toml`: registers `torchmaster.mixins.json` (`MinecraftServerMixin` +
   `PatrolSpawnerMixin`, fixing patrol bypass of Mega Torches and `onGlobalTick` never running).
2. `torchmaster` `FilteredLightManager.onGlobalTick`: removes entries when `cleanupCheck(level)`
   returns `true` and calls `setDirty()`.
3. `torchmaster` `FeralFlareLanternBlockEntity`: guards `level.isLoaded(pos)` in `removeChildLights`;
   in `tick`, uses `level.getMaxY()` instead of `level.getHeight()` and `< hardcap` instead of `<=`.
4. `constructionstick` `ItemStick.hurtItem`: writes back `stack.applyComponents(access.getResource()
   .getComponentsPatch())` after `tx.commit()` (fixes infinite battery).
5. `constructionstick` `HandlerCapability.useItems`: writes back `inventoryStack.applyComponents(
   access.getResource().getComponentsPatch())` after `tx.commit()` (fixes infinite container item dupe).
6. `wands` `EnergyMining.consumeTransferEnergy`: writes back `live.applyComponents(access.getResource()
   .getComponentsPatch())` when falling back to `ItemAccess.forStack(live)`.
7. `buildinggadgets2` `BaseGadget`: fixes `rotateModes` off-by-one (`<=` -> `<` preventing IOOBE) and
   null-guards `peekUndoList`/`popUndoList` in `canUndo`/`undo`.
8. `buildinggadgets2` `PacketModeSwitch`: returns after `rotateModes` so `modeId` does not overwrite it.
9. `buildinggadgets2` `TemplateManagerGUI.extractLabels`: SDL3 mouse buttons (`0/1/2` -> `1/3/2`).
10. `effortlessbuilding` `PacketHandler`: preserves `DataComponents` on block drops via
    `oalgo$giveOrDropStack(Player, ItemStack)` instead of `giveOrDropItems(player, item, count)`.
11. `effortlessbuilding` `ConstraintSystem`: guards `level.isLoaded(pos)` before `getBlockEntity` /
    `getBlockState`.
12. `gravestone` `GraveStoneBlock.fillPlayerInventory`: clears `armorInventory` and `offHandInventory`
    after equipping (fixes 2x armor + offhand dupe on every grave break / sneak-pickup).
13. `gravestone` `corelib/death/DeathManager.getDeaths(ServerPlayer)`: fixes infinite self-recursion
    (`return getDeaths(player.level(), player.getUUID());`).
14. `guardvillagers` `HandlerEvents.convertVillager`: `itemstack.copy()` -> `itemstack.copyWithCount(1)`
    (fixes up-to-64x weapon/item dupe).
15. `easy_villagers` `VillagerEvents` + `EasyVillagersClientMod`: removes `@SubscribeEvent` from
    client-only `onKeyInput(InputEvent.Key)` and registers it inside `EasyVillagersClientMod.clientSetup`
    (prevents dedicated server crash while keeping client pickup hotkey working).
16. `easy_villagers` `BreederTileentity.tickServer`: calls `VillagerData.applyToItem(...)` when
    `advanceAge` returns `true` (fixes baby age loss).
17. `easy_villagers` `VillagerInventorySlot.mayPlace`: guards `inventoryViewer.getLevel() instanceof
    ServerLevel` instead of passing `null` to `wantsToPickUp`.
18. `fallingtree` `neoforge/common/FallingTreeCommonsImpl.registerNeoForge`: guards
    `PlayerLeaveListener` registration behind `FMLEnvironment.getDist().isClient()`.
19. `carryon` `CommonEvents.playerAttack`: changes parameter from `AttackEntityEvent` (attacker) to
    `LivingDamageEvent.Post` (victim).
20. `carryon` `ScriptManager`: unwraps `Optional<Holder.Reference<?>>` in entity and block matching.
21. `carryon` `EntityMixin.onDismountPassenger`: guards `thisPlayer instanceof ServerPlayer`.
22. `carryon` `Matchables.getValueFromString`: matches exact `key + "="` prefix (fixes `"dx"` matching `"x"`).
23. `jamlib` `ConfigEntry.hasChanged`: inverts `equals` to `!Objects.equals(...)`.
24. `trashslot` `TrashSlotGuiHandler.runKeyBindings`: maps `SlotWrapper` hotbar container slot `< 9` to
    `InventoryMenu` index (`slot + 36`) instead of raw `getContainerSlot()`.
25. `ironfurnaces` `FurnaceGuiButton`: SDL3 buttons `0->1`, `1->3`.
26. `ironfurnaces` `BlockIronFurnaceScreenBase`: clears `sideButtons` in `init()`; SDL3 `0->1`, `1->3`
    and `buttonid == 1` shift-reset guard in `clickSideButton`.
27. `ironfurnaces` `BlockIronFurnaceTileBase`: `addSmokingBurn` returns `burnTime` (not `0`);
    `getGeneratorBurn` null-guards `getRecipeGeneratorBlasting`; `energyOut` calls `other.insert` before
    `this.energyStorage.extract(inserted, tx)` (stops voiding RF); `smeltItemMult`/`smeltFactoryItemMult`
    use `getMaxStackSize()` and `copyWithCount(whenSmelted)`.
28. `ironfurnaces` `ItemUpgrade.useOn`: null-guards `te` and copies `currentAugment`, `owner`, `customName`.
29. `ironfurnaces` `PacketFurnaceSettings`: checks `isLoaded(pos)`, distance `<= 64.0`, bounds
    `index in [0,5]` / `set in [0,4]`, and `instanceof BlockIronFurnaceTileBase`.
30. `easy_mob_farm` `MobFarmBlockEntity.canGrowOutputSlot`: uses `ItemStack.isSameItemSameComponents`.
31. `easy_mob_farm` `MobFarmBonusConfig.addBonusDropEntry`: guards `amount < 1` before `ItemStackTemplate`.
32. `doubledoors` `neoforge/util/Util.recursivelyOpenDoors`: passes `bpa.immutable()`, checks
    `ignoreOpenList`, caps `posToOpenList.size() < 64`, compares `oBlock == block`.
33. `clumps` `MixinExperienceOrb`: guards `xpToRepair > 0` and uses `long` multiply to avoid overflow.

Usage:
  python -B port/tools/patch_swarm_v25_slice08_qol_bundle_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_v25_slice08_qol_bundle_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_v25_slice08_qol_bundle_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\QoL-Bundle-26.4.jar")
JAR_NAME = "QoL-Bundle-26.4.jar"
TOML_PATH = "META-INF/neoforge.mods.toml"
TORCHMASTER_MIXIN_LINE = 'config = "torchmaster.mixins.json"'

TARGETS = (
    "net/xalcon/torchmaster/logic/entityblocking/FilteredLightManager.class",
    "net/xalcon/torchmaster/blocks/FeralFlareLanternBlockEntity.class",
    "mrbysco/constructionstick/items/stick/ItemStick.class",
    "mrbysco/constructionstick/containers/handlers/HandlerCapability.class",
    "net/nicguzzo/wands/compat/EnergyMining.class",
    "com/direwolf20/buildinggadgets2/common/items/BaseGadget.class",
    "com/direwolf20/buildinggadgets2/common/network/handler/PacketModeSwitch.class",
    "com/direwolf20/buildinggadgets2/client/screen/TemplateManagerGUI.class",
    "nl/requios/effortlessbuilding/network/PacketHandler.class",
    "nl/requios/effortlessbuilding/buildpipeline/ConstraintSystem.class",
    "de/maxhenkel/gravestone/blocks/GraveStoneBlock.class",
    "de/maxhenkel/gravestone/corelib/death/DeathManager.class",
    "tallestegg/guardvillagers/HandlerEvents.class",
    "de/maxhenkel/easyvillagers/events/VillagerEvents.class",
    "de/maxhenkel/easyvillagers/EasyVillagersClientMod.class",
    "de/maxhenkel/easyvillagers/blocks/tileentity/BreederTileentity.class",
    "de/maxhenkel/easyvillagers/gui/VillagerInventorySlot.class",
    "fr/rakambda/fallingtree/neoforge/common/FallingTreeCommonsImpl.class",
    "tschipp/carryon/events/CommonEvents.class",
    "tschipp/carryon/common/scripting/ScriptManager.class",
    "tschipp/carryon/mixin/EntityMixin.class",
    "tschipp/carryon/common/scripting/Matchables.class",
    "io/github/jamalam360/jamlib/client/impl/config/entry/ConfigEntry.class",
    "net/blay09/mods/trashslot/client/TrashSlotGuiHandler.class",
    "ironfurnaces/util/gui/FurnaceGuiButton.class",
    "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase.class",
    "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class",
    "ironfurnaces/items/upgrades/ItemUpgrade.class",
    "ironfurnaces/network/PacketFurnaceSettings.class",
    "de/markusbordihn/easymobfarm/block/entity/MobFarmBlockEntity.class",
    "de/markusbordihn/easymobfarm/config/MobFarmBonusConfig.class",
    "com/serilum/doubledoors_common_neoforge/util/Util.class",
    "com/blamejared/clumps/mixin/MixinExperienceOrb.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchSlice08QoLBundle {

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    static int intConstVal(AbstractInsnNode n) {
        if (n == null) return Integer.MIN_VALUE;
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode iin && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return iin.operand;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv;
        return Integer.MIN_VALUE;
    }

    static AbstractInsnNode makeIntConst(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(Opcodes.BIPUSH, v);
        return new LdcInsnNode(v);
    }

    static void replaceCode(MethodNode mn, InsnList code, List<TryCatchBlockNode> tcb, int maxStack, int maxLocals) {
        mn.instructions.clear();
        mn.instructions.add(code);
        mn.tryCatchBlocks = tcb != null ? tcb : new ArrayList<>();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.maxStack = maxStack;
        mn.maxLocals = maxLocals;
    }

    static MethodNode addHelper(ClassNode cn, int access, String name, String desc) {
        MethodNode h = new MethodNode(access, name, desc, null, null);
        h.visitCode();
        cn.methods.add(h);
        return h;
    }

    // 1. torchmaster FilteredLightManager.onGlobalTick(Level)V
    static int patchFilteredLightManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onGlobalTick", "(Lnet/minecraft/world/level/Level;)V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "remove".equals(mi.name) && "()V".equals(mi.desc)) return 0;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lLoop = new Label(), lEnd = new Label(), lNoDirty = new Label();
        mn.visitCode();
        mn.visitInsn(Opcodes.ICONST_0);
        mn.visitVarInsn(Opcodes.ISTORE, 2); // boolean dirty = false
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "lights", "Ljava/util/Map;");
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true);
        mn.visitVarInsn(Opcodes.ASTORE, 3);
        mn.visitLabel(lLoop);
        mn.visitFrame(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mn.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "net/xalcon/torchmaster/logic/entityblocking/IEntityBlockingLight");
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/xalcon/torchmaster/logic/entityblocking/IEntityBlockingLight", "cleanupCheck", "(Lnet/minecraft/world/level/Level;)Z", true);
        mn.visitJumpInsn(Opcodes.IFEQ, lLoop);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitVarInsn(Opcodes.ISTORE, 2);
        mn.visitJumpInsn(Opcodes.GOTO, lLoop);
        mn.visitLabel(lEnd);
        mn.visitFrame(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]);
        mn.visitVarInsn(Opcodes.ILOAD, 2);
        mn.visitJumpInsn(Opcodes.IFEQ, lNoDirty);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, "setDirty", "()V", false);
        mn.visitLabel(lNoDirty);
        mn.visitFrame(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(2, 4);
        mn.visitEnd();
        return 1;
    }

    // 2. torchmaster FeralFlareLanternBlockEntity
    static int patchFeralFlare(ClassNode cn) {
        int changed = 0;
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (tick != null) {
            for (AbstractInsnNode n : tick.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/Level".equals(mi.owner)
                        && "getHeight".equals(mi.name) && "()I".equals(mi.desc)) {
                    mi.name = "getMaxY";
                    changed++;
                } else if (n instanceof MethodInsnNode mi && "getFeralFlareLanternLightCountHardcap".equals(mi.name)) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) {
                        ji.setOpcode(Opcodes.IF_ICMPGE);
                        changed++;
                    }
                }
            }
        }
        MethodNode rem = findMethod(cn, "removeChildLights", "()V");
        if (rem != null && hasMethod(cn, "oalgo$removeIfLoaded", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V")) {
            MethodNode existing = findMethod(cn, "oalgo$removeIfLoaded", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
            for (AbstractInsnNode n : existing.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && "net/xalcon/torchmaster/ModRegistry".equals(fi.owner)
                        && "blockInvisibleLight".equals(fi.name) && "Ljava/util/function/Supplier;".equals(fi.desc)) {
                    fi.desc = "Lnet/xalcon/torchmaster/platform/RegistryObject;";
                    changed++;
                } else if (n instanceof MethodInsnNode mi && "get".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)
                        && ("java/util/function/Supplier".equals(mi.owner)
                            || ("net/xalcon/torchmaster/platform/RegistryObject".equals(mi.owner)
                                && (mi.getOpcode() != Opcodes.INVOKEINTERFACE || !mi.itf)))) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.owner = "net/xalcon/torchmaster/platform/RegistryObject";
                    mi.itf = true;
                    changed++;
                }
            }
        }
        if (rem != null && !hasMethod(cn, "oalgo$removeIfLoaded", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V")) {
            // Wrap getBlockState(pos) check via zero-frame helper on removeChildLights body
            boolean hasCall = false;
            for (AbstractInsnNode n : rem.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "removeBlock".equals(mi.name)) { hasCall = true; break; }
            }
            if (hasCall) {
                rem.instructions.clear();
                rem.tryCatchBlocks.clear();
                if (rem.localVariables != null) rem.localVariables.clear();
                Label lEnd = new Label(), lLoop = new Label();
                rem.visitCode();
                rem.visitVarInsn(Opcodes.ALOAD, 0);
                rem.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                rem.visitJumpInsn(Opcodes.IFNULL, lEnd);
                rem.visitVarInsn(Opcodes.ALOAD, 0);
                rem.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                rem.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false);
                rem.visitJumpInsn(Opcodes.IFNE, lEnd);
                rem.visitVarInsn(Opcodes.ALOAD, 0);
                rem.visitFieldInsn(Opcodes.GETFIELD, cn.name, "childLights", "Ljava/util/List;");
                rem.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
                rem.visitVarInsn(Opcodes.ASTORE, 1);
                rem.visitLabel(lLoop);
                rem.visitFrame(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[0]);
                rem.visitVarInsn(Opcodes.ALOAD, 1);
                rem.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
                Label lDone = new Label();
                rem.visitJumpInsn(Opcodes.IFEQ, lDone);
                rem.visitVarInsn(Opcodes.ALOAD, 0);
                rem.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                rem.visitVarInsn(Opcodes.ALOAD, 1);
                rem.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
                rem.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos");
                rem.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeIfLoaded", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", false);
                rem.visitJumpInsn(Opcodes.GOTO, lLoop);
                rem.visitLabel(lDone);
                rem.visitFrame(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[0]);
                rem.visitVarInsn(Opcodes.ALOAD, 0);
                rem.visitFieldInsn(Opcodes.GETFIELD, cn.name, "childLights", "Ljava/util/List;");
                rem.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true);
                rem.visitLabel(lEnd);
                rem.visitFrame(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]);
                rem.visitInsn(Opcodes.RETURN);
                rem.visitMaxs(3, 2);
                rem.visitEnd();

                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$removeIfLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V");
                Label hEnd = new Label();
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitVarInsn(Opcodes.ALOAD, 1);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
                h.visitJumpInsn(Opcodes.IFEQ, hEnd);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitVarInsn(Opcodes.ALOAD, 1);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false);
                h.visitFieldInsn(Opcodes.GETSTATIC, "net/xalcon/torchmaster/ModRegistry", "blockInvisibleLight", "Lnet/xalcon/torchmaster/platform/RegistryObject;");
                h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/xalcon/torchmaster/platform/RegistryObject", "get", "()Ljava/lang/Object;", true);
                h.visitJumpInsn(Opcodes.IF_ACMPNE, hEnd);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitVarInsn(Opcodes.ALOAD, 1);
                h.visitInsn(Opcodes.ICONST_0);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "removeBlock", "(Lnet/minecraft/core/BlockPos;Z)Z", false);
                h.visitInsn(Opcodes.POP);
                h.visitLabel(hEnd);
                h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[0]);
                h.visitInsn(Opcodes.RETURN);
                h.visitMaxs(3, 2);
                h.visitEnd();
                changed++;
            }
        }
        return changed;
    }

    // 3. constructionstick ItemStick.hurtItem: applyComponents from ItemAccess back to stack
    static int patchItemStick(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hurtItem", "(Lnet/minecraft/world/item/ItemStack;ILnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (mn == null) return 0;
        if (hasMethod(cn, "oalgo$drainEnergy", "(Lnet/minecraft/world/item/ItemStack;I)V")) {
            int fixed = 0;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && "mrbysco/constructionstick/registry/ModDataComponents".equals(fi.owner)
                        && "BATTERY_ENABLED".equals(fi.name) && "Ljava/util/function/Supplier;".equals(fi.desc)) {
                    fi.desc = "Lnet/neoforged/neoforge/registries/DeferredHolder;";
                    fixed++;
                } else if (n instanceof MethodInsnNode mi && "java/util/function/Supplier".equals(mi.owner)
                        && "get".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                    mi.owner = "net/neoforged/neoforge/registries/DeferredHolder";
                    mi.itf = false;
                    fixed++;
                } else if (n instanceof MethodInsnNode mi && "mrbysco/constructionstick/config/ConstructionConfig".equals(mi.owner)
                        && "getStickProperties".equals(mi.name)
                        && "(Ljava/lang/Object;)Lmrbysco/constructionstick/config/StickProperties;".equals(mi.desc)) {
                    mi.desc = "(Lnet/minecraft/world/item/Item;)Lmrbysco/constructionstick/config/ConstructionConfig$StickProperties;";
                    fixed++;
                } else if (n instanceof MethodInsnNode mi && "mrbysco/constructionstick/config/StickProperties".equals(mi.owner)
                        && "getBatteryUsage".equals(mi.name)) {
                    mi.owner = "mrbysco/constructionstick/config/ConstructionConfig$StickProperties";
                    fixed++;
                }
            }
            return fixed;
        }
        // Redirect inside hurtItem via zero-frame helper: replace OalgoEmptyItemAccess.forStack -> keep hurtItem super clean
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lRet = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitFieldInsn(Opcodes.GETSTATIC, "mrbysco/constructionstick/registry/ModDataComponents", "BATTERY_ENABLED", "Lnet/neoforged/neoforge/registries/DeferredHolder;");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/core/component/DataComponentType");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lRet);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "hasInfiniteMaterials", "()Z", false);
        mn.visitJumpInsn(Opcodes.IFNE, lRet);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "mrbysco/constructionstick/config/ConstructionConfig", "getStickProperties", "(Lnet/minecraft/world/item/Item;)Lmrbysco/constructionstick/config/ConstructionConfig$StickProperties;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "mrbysco/constructionstick/config/ConstructionConfig$StickProperties", "getBatteryUsage", "()I", false);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$drainEnergy", "(Lnet/minecraft/world/item/ItemStack;I)V", false);
        mn.visitLabel(lRet);
        mn.visitFrame(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/entity/EquipmentSlot"}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(3, 5);
        mn.visitEnd();

        MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$drainEnergy", "(Lnet/minecraft/world/item/ItemStack;I)V");
        Label tStart = new Label(), tEnd = new Label(), tHandler = new Label(), lNoCap = new Label(), lCloseOk = new Label(), lDone = new Label(), lSup = new Label(), lThrow = new Label();
        h.visitTryCatchBlock(tStart, tEnd, tHandler, null);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "mrbysco/constructionstick/basics/OalgoEmptyItemAccess", "forStack", "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", false);
        h.visitVarInsn(Opcodes.ASTORE, 2);
        h.visitVarInsn(Opcodes.ALOAD, 2);
        h.visitFieldInsn(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Energy", "ITEM", "Lnet/neoforged/neoforge/capabilities/ItemCapability;");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getCapability", "(Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/energy/EnergyHandler");
        h.visitVarInsn(Opcodes.ASTORE, 3);
        h.visitVarInsn(Opcodes.ALOAD, 3);
        h.visitJumpInsn(Opcodes.IFNULL, lNoCap);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction", "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false);
        h.visitVarInsn(Opcodes.ASTORE, 4);
        h.visitLabel(tStart);
        h.visitVarInsn(Opcodes.ALOAD, 3);
        h.visitVarInsn(Opcodes.ILOAD, 1);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/energy/EnergyHandler", "extract", "(ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true);
        h.visitVarInsn(Opcodes.ILOAD, 1);
        h.visitJumpInsn(Opcodes.IF_ICMPNE, lCloseOk);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitVarInsn(Opcodes.ALOAD, 2);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getResource", "()Lnet/neoforged/neoforge/transfer/item/ItemResource;", true);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "getComponentsPatch", "()Lnet/minecraft/core/component/DataComponentPatch;", false);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "applyComponents", "(Lnet/minecraft/core/component/DataComponentPatch;)V", false);
        h.visitLabel(lCloseOk);
        h.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 0, new Object[0]);
        h.visitLabel(tEnd);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
        h.visitJumpInsn(Opcodes.GOTO, lNoCap);
        h.visitLabel(tHandler);
        h.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 1, new Object[]{"java/lang/Throwable"});
        h.visitVarInsn(Opcodes.ASTORE, 5);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitInsn(Opcodes.ATHROW);
        h.visitLabel(lNoCap);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler"}, 0, new Object[0]);
        h.visitInsn(Opcodes.RETURN);
        h.visitMaxs(3, 6);
        h.visitEnd();
        return 1;
    }

    // 4. constructionstick HandlerCapability.useItems: applyComponents back to inventoryStack
    static int patchHandlerCapability(ClassNode cn) {
        MethodNode mn = findMethod(cn, "useItems", "(Lnet/minecraft/world/entity/player/Player;Lmrbysco/constructionstick/containers/ContainerTrace;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;I)I");
        if (mn == null || hasMethod(cn, "oalgo$useItemsSafe", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;I)I")) return 0;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitVarInsn(Opcodes.ILOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$useItemsSafe", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;I)I", false);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitMaxs(3, 6);
        mn.visitEnd();

        MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$useItemsSafe",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;I)I");
        Label lNoCap = new Label(), tStart = new Label(), tEnd = new Label(), tHandler = new Label();
        Label lLoop = new Label(), lNext = new Label(), lAfter = new Label(), lNoCommit = new Label();
        h.visitTryCatchBlock(tStart, tEnd, tHandler, null);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "mrbysco/constructionstick/basics/OalgoEmptyItemAccess", "forStack", "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", false);
        h.visitVarInsn(Opcodes.ASTORE, 3);
        h.visitVarInsn(Opcodes.ALOAD, 3);
        h.visitFieldInsn(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Item", "ITEM", "Lnet/neoforged/neoforge/capabilities/ItemCapability;");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getCapability", "(Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/ResourceHandler");
        h.visitVarInsn(Opcodes.ASTORE, 4);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitJumpInsn(Opcodes.IFNULL, lNoCap);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction", "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false);
        h.visitVarInsn(Opcodes.ASTORE, 5);
        h.visitLabel(tStart);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitVarInsn(Opcodes.ISTORE, 6); // initialCount
        h.visitInsn(Opcodes.ICONST_0);
        h.visitVarInsn(Opcodes.ISTORE, 7); // i
        h.visitLabel(lLoop);
        h.visitFrame(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 7);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "size", "()I", true);
        h.visitJumpInsn(Opcodes.IF_ICMPGE, lAfter);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitVarInsn(Opcodes.ILOAD, 7);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/item/ItemResource");
        h.visitVarInsn(Opcodes.ASTORE, 8);
        h.visitVarInsn(Opcodes.ALOAD, 8);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "isEmpty", "()Z", false);
        h.visitJumpInsn(Opcodes.IFNE, lNext);
        h.visitVarInsn(Opcodes.ALOAD, 8);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "matches", "(Lnet/minecraft/world/item/ItemStack;)Z", false);
        h.visitJumpInsn(Opcodes.IFEQ, lNext);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitVarInsn(Opcodes.ILOAD, 7);
        h.visitVarInsn(Opcodes.ALOAD, 8);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "extract", "(ILnet/neoforged/neoforge/transfer/resource/Resource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true);
        h.visitVarInsn(Opcodes.ISTORE, 9);
        h.visitVarInsn(Opcodes.ILOAD, 9);
        h.visitJumpInsn(Opcodes.IFLE, lNext);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitVarInsn(Opcodes.ILOAD, 9);
        h.visitInsn(Opcodes.ISUB);
        h.visitVarInsn(Opcodes.ISTORE, 2);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitJumpInsn(Opcodes.IFLE, lAfter);
        h.visitLabel(lNext);
        h.visitFrame(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitIincInsn(7, 1);
        h.visitJumpInsn(Opcodes.GOTO, lLoop);
        h.visitLabel(lAfter);
        h.visitFrame(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 6);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitJumpInsn(Opcodes.IF_ICMPEQ, lNoCommit);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitVarInsn(Opcodes.ALOAD, 3);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getResource", "()Lnet/neoforged/neoforge/transfer/item/ItemResource;", true);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "getComponentsPatch", "()Lnet/minecraft/core/component/DataComponentPatch;", false);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "applyComponents", "(Lnet/minecraft/core/component/DataComponentPatch;)V", false);
        h.visitLabel(lNoCommit);
        h.visitFrame(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitLabel(tEnd);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitInsn(Opcodes.IRETURN);
        h.visitLabel(tHandler);
        h.visitFrame(Opcodes.F_NEW, 6, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/ResourceHandler", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 1, new Object[]{"java/lang/Throwable"});
        h.visitVarInsn(Opcodes.ASTORE, 6);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
        h.visitVarInsn(Opcodes.ALOAD, 6);
        h.visitInsn(Opcodes.ATHROW);
        h.visitLabel(lNoCap);
        h.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/ResourceHandler"}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitInsn(Opcodes.IRETURN);
        h.visitMaxs(5, 10);
        h.visitEnd();
        return 1;
    }

    // 5. wands EnergyMining.consumeTransferEnergy: write back components when using ItemAccess.forStack(live)
    static int patchEnergyMining(ClassNode cn) {
        MethodNode mn = findMethod(cn, "consumeTransferEnergy",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/entity/player/Player;IIZ)V");
        if (mn == null) return 0;
        MethodNode existing = findMethod(cn, "oalgo$extractEnergy", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;II)Z");
        if (existing != null) {
            int fixed = 0;
            for (AbstractInsnNode n : existing.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                        && "net/neoforged/neoforge/transfer/access/ItemAccess".equals(mi.owner)
                        && ("forPlayerSlot".equals(mi.name) || "forStack".equals(mi.name))
                        && !mi.itf) {
                    mi.itf = true;
                    fixed++;
                }
            }
            return fixed;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lFallback = new Label(), lEnd = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitVarInsn(Opcodes.ILOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "resolveLiveStack", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 8);
        mn.visitVarInsn(Opcodes.ILOAD, 7);
        mn.visitJumpInsn(Opcodes.IFEQ, lFallback);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitVarInsn(Opcodes.ILOAD, 5);
        mn.visitVarInsn(Opcodes.ILOAD, 6);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$extractEnergy", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;II)Z", false);
        mn.visitJumpInsn(Opcodes.IFNE, lEnd);
        mn.visitLabel(lFallback);
        mn.visitFrame(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"}, 0, new Object[0]);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitJumpInsn(Opcodes.IFNULL, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitJumpInsn(Opcodes.IFNULL, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "mineBlock", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)V", false);
        mn.visitLabel(lEnd);
        mn.visitFrame(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(5, 9);
        mn.visitEnd();

        MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$extractEnergy",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;II)Z");
        Label lRetFalse = new Label(), lForStack = new Label(), lGotAccess = new Label();
        Label tStart = new Label(), tEnd = new Label(), tHandler = new Label();
        Label lLoop = new Label(), lAfter = new Label(), lNoPatch = new Label();
        h.visitTryCatchBlock(tStart, tEnd, tHandler, null);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitJumpInsn(Opcodes.IFNULL, lRetFalse);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false);
        h.visitJumpInsn(Opcodes.IFNE, lRetFalse);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitVarInsn(Opcodes.ISTORE, 4); // boolean needApply = false
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitJumpInsn(Opcodes.IFNULL, lForStack);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitJumpInsn(Opcodes.IFLT, lForStack);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "getContainerSize", "()I", false);
        h.visitJumpInsn(Opcodes.IF_ICMPGE, lForStack);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitJumpInsn(Opcodes.IF_ACMPNE, lForStack);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitVarInsn(Opcodes.ILOAD, 2);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/access/ItemAccess", "forPlayerSlot", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", true);
        h.visitVarInsn(Opcodes.ASTORE, 5);
        h.visitJumpInsn(Opcodes.GOTO, lGotAccess);
        h.visitLabel(lForStack);
        h.visitFrame(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitVarInsn(Opcodes.ISTORE, 4);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/access/ItemAccess", "forStack", "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", true);
        h.visitVarInsn(Opcodes.ASTORE, 5);
        h.visitLabel(lGotAccess);
        h.visitFrame(Opcodes.F_NEW, 6, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess"}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitFieldInsn(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Energy", "ITEM", "Lnet/neoforged/neoforge/capabilities/ItemCapability;");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getCapability", "(Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/energy/EnergyHandler");
        h.visitVarInsn(Opcodes.ASTORE, 6);
        h.visitVarInsn(Opcodes.ALOAD, 6);
        h.visitJumpInsn(Opcodes.IFNULL, lRetFalse);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction", "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false);
        h.visitVarInsn(Opcodes.ASTORE, 7);
        h.visitLabel(tStart);
        h.visitVarInsn(Opcodes.ILOAD, 3);
        h.visitVarInsn(Opcodes.ISTORE, 8); // remaining
        h.visitInsn(Opcodes.ICONST_0);
        h.visitVarInsn(Opcodes.ISTORE, 9); // step
        h.visitLabel(lLoop);
        h.visitFrame(Opcodes.F_NEW, 10, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ILOAD, 9);
        h.visitIntInsn(Opcodes.BIPUSH, 64);
        h.visitJumpInsn(Opcodes.IF_ICMPGE, lAfter);
        h.visitVarInsn(Opcodes.ILOAD, 8);
        h.visitJumpInsn(Opcodes.IFLE, lAfter);
        h.visitVarInsn(Opcodes.ALOAD, 6);
        h.visitVarInsn(Opcodes.ILOAD, 8);
        h.visitVarInsn(Opcodes.ALOAD, 7);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/energy/EnergyHandler", "extract", "(ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true);
        h.visitVarInsn(Opcodes.ISTORE, 10);
        h.visitVarInsn(Opcodes.ILOAD, 10);
        h.visitJumpInsn(Opcodes.IFLE, lAfter);
        h.visitVarInsn(Opcodes.ILOAD, 8);
        h.visitVarInsn(Opcodes.ILOAD, 10);
        h.visitInsn(Opcodes.ISUB);
        h.visitVarInsn(Opcodes.ISTORE, 8);
        h.visitIincInsn(9, 1);
        h.visitJumpInsn(Opcodes.GOTO, lLoop);
        h.visitLabel(lAfter);
        h.visitFrame(Opcodes.F_NEW, 10, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitVarInsn(Opcodes.ALOAD, 7);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false);
        h.visitVarInsn(Opcodes.ILOAD, 4);
        h.visitJumpInsn(Opcodes.IFEQ, lNoPatch);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getResource", "()Lnet/neoforged/neoforge/transfer/item/ItemResource;", true);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "getComponentsPatch", "()Lnet/minecraft/core/component/DataComponentPatch;", false);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "applyComponents", "(Lnet/minecraft/core/component/DataComponentPatch;)V", false);
        h.visitLabel(lNoPatch);
        h.visitFrame(Opcodes.F_NEW, 10, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler", "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitLabel(tEnd);
        h.visitVarInsn(Opcodes.ALOAD, 7);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitInsn(Opcodes.IRETURN);
        h.visitLabel(tHandler);
        h.visitFrame(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/neoforged/neoforge/transfer/access/ItemAccess", "net/neoforged/neoforge/transfer/energy/EnergyHandler", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 1, new Object[]{"java/lang/Throwable"});
        h.visitVarInsn(Opcodes.ASTORE, 8);
        h.visitVarInsn(Opcodes.ALOAD, 7);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
        h.visitVarInsn(Opcodes.ALOAD, 8);
        h.visitInsn(Opcodes.ATHROW);
        h.visitLabel(lRetFalse);
        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitInsn(Opcodes.IRETURN);
        h.visitMaxs(3, 11);
        h.visitEnd();
        return 1;
    }

    // 6. buildinggadgets2 BaseGadget: rotateModes off-by-one + canUndo/undo null guards
    static int patchBaseGadget(ClassNode cn) {
        int changed = 0;
        MethodNode rot = findMethod(cn, "rotateModes", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/resources/Identifier;");
        if (rot != null) {
            for (AbstractInsnNode n : rot.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "size".equals(mi.name) && "()I".equals(mi.desc)) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) {
                        // bytecode `if (++modeIndex <= arrayOfModes.size())` is typically compiled as `IF_ICMPLE` or negated `IF_ICMPGT`
                        // Inspect which way it jumps by checking if nextReal loads ICONST_0 (modeIndex = 0)
                        AbstractInsnNode nxt = nextReal(j);
                        if (nxt != null && nxt.getOpcode() == Opcodes.ICONST_0) {
                            ji.setOpcode(Opcodes.IF_ICMPGE);
                            changed++;
                        }
                    } else if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLE) {
                        ji.setOpcode(Opcodes.IF_ICMPLT);
                        changed++;
                    }
                }
            }
        }
        // Null-guard BG2Data.peekUndoList / popUndoList via zero-frame helper returning empty list when null
        if (!hasMethod(cn, "oalgo$nonNullList", "(Ljava/util/ArrayList;)Ljava/util/ArrayList;")) {
            int wrapped = 0;
            for (String mname : new String[]{"canUndo", "undo"}) {
                MethodNode mn = findMethod(cn, mname, null);
                if (mn == null) continue;
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && "com/direwolf20/buildinggadgets2/common/worlddata/BG2Data".equals(mi.owner)
                            && ("peekUndoList".equals(mi.name) || "popUndoList".equals(mi.name))) {
                        mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nonNullList", "(Ljava/util/ArrayList;)Ljava/util/ArrayList;", false));
                        wrapped++;
                    }
                }
            }
            if (wrapped > 0) {
                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$nonNullList", "(Ljava/util/ArrayList;)Ljava/util/ArrayList;");
                Label ok = new Label();
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitJumpInsn(Opcodes.IFNONNULL, ok);
                h.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
                h.visitInsn(Opcodes.DUP);
                h.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
                h.visitInsn(Opcodes.ARETURN);
                h.visitLabel(ok);
                h.visitFrame(Opcodes.F_NEW, 1, new Object[]{"java/util/ArrayList"}, 0, new Object[0]);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitInsn(Opcodes.ARETURN);
                h.visitMaxs(2, 1);
                h.visitEnd();
                changed += wrapped;
            }
        }
        return changed;
    }

    // 7. buildinggadgets2 PacketModeSwitch: return after rotateModes
    static int patchPacketModeSwitch(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "rotateModes".equals(mi.name)) {
                AbstractInsnNode pop = nextReal(n);
                AbstractInsnNode after = pop != null && pop.getOpcode() == Opcodes.POP ? nextReal(pop) : pop;
                if (after != null && after.getOpcode() == Opcodes.RETURN) return 0;
                if (pop != null && pop.getOpcode() == Opcodes.POP) {
                    mn.instructions.insert(pop, new InsnNode(Opcodes.RETURN));
                    return 1;
                }
            }
        }
        return 0;
    }

    // 8. buildinggadgets2 TemplateManagerGUI.extractLabels: SDL3 0/1/2 -> 1/3/2
    static int patchTemplateManagerGUI(ClassNode cn) {
        MethodNode mn = findMethod(cn, "extractLabels", null);
        if (mn == null) return 0;
        // Guard: if any clickButton compare uses 3, already patched
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && "clickButton".equals(fi.name)) {
                AbstractInsnNode cmp = nextReal(n);
                if (cmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) return 0;
                if (intConstVal(cmp) == 3) return 0;
            }
        }
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && "clickButton".equals(fi.name)) {
                AbstractInsnNode nxt = nextReal(n);
                // Case 0: `IFEQ` / `IFNE`
                if (nxt instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IFNE || ji.getOpcode() == Opcodes.IFEQ)) {
                    mn.instructions.insert(fi, new InsnNode(Opcodes.ICONST_1));
                    ji.setOpcode(ji.getOpcode() == Opcodes.IFNE ? Opcodes.IF_ICMPNE : Opcodes.IF_ICMPEQ);
                    changed++;
                } else if (intConstVal(nxt) == 1) {
                    mn.instructions.set(nxt, new InsnNode(Opcodes.ICONST_3));
                    changed++;
                }
            }
        }
        return changed;
    }

    // 9. effortlessbuilding PacketHandler: preserve DataComponents on block drops
    static int patchEffortlessPacketHandler(ClassNode cn) {
        if (hasMethod(cn, "oalgo$giveOrDropStack", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V")) return 0;
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            AbstractInsnNode[] arr = mn.instructions.toArray();
            for (int i = 0; i < arr.length; i++) {
                if (arr[i] instanceof MethodInsnNode mi
                        && "nl/requios/effortlessbuilding/utilities/InventoryHelper".equals(mi.owner)
                        && "giveOrDropItems".equals(mi.name)
                        && "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/Item;I)V".equals(mi.desc)) {
                    // Pattern right before call: ALOAD drop; INVOKEVIRTUAL getItem; ALOAD drop; INVOKEVIRTUAL getCount; INVOKESTATIC giveOrDropItems
                    AbstractInsnNode getCount = prevReal(arr[i]);
                    AbstractInsnNode drop2 = prevReal(getCount);
                    AbstractInsnNode getItem = prevReal(drop2);
                    if (getCount instanceof MethodInsnNode mc && "getCount".equals(mc.name)
                            && getItem instanceof MethodInsnNode mgi && "getItem".equals(mgi.name)
                            && drop2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD) {
                        mn.instructions.remove(getCount);
                        mn.instructions.remove(drop2);
                        mn.instructions.remove(getItem);
                        mi.owner = cn.name;
                        mi.name = "oalgo$giveOrDropStack";
                        mi.desc = "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V";
                        changed++;
                    }
                }
            }
        }
        if (changed > 0) {
            MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$giveOrDropStack",
                    "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V");
            Label lEnd = new Label();
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false);
            h.visitJumpInsn(Opcodes.IFNE, lEnd);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false);
            h.visitVarInsn(Opcodes.ASTORE, 2);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "add", "(Lnet/minecraft/world/item/ItemStack;)Z", false);
            h.visitJumpInsn(Opcodes.IFNE, lEnd);
            h.visitTypeInsn(Opcodes.NEW, "net/minecraft/world/entity/item/ItemEntity");
            h.visitInsn(Opcodes.DUP);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getX", "()D", false);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getY", "()D", false);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getZ", "()D", false);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/item/ItemEntity", "<init>", "(Lnet/minecraft/world/level/Level;DDDLnet/minecraft/world/item/ItemStack;)V", false);
            h.visitVarInsn(Opcodes.ASTORE, 3);
            h.visitVarInsn(Opcodes.ALOAD, 3);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "setNoPickUpDelay", "()V", false);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false);
            h.visitVarInsn(Opcodes.ALOAD, 3);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "addFreshEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false);
            h.visitInsn(Opcodes.POP);
            h.visitLabel(lEnd);
            h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack"}, 0, new Object[0]);
            h.visitInsn(Opcodes.RETURN);
            h.visitMaxs(10, 4);
            h.visitEnd();
        }
        return changed;
    }

    // 10. effortlessbuilding ConstraintSystem: isLoaded guards via zero-frame helpers
    static int patchConstraintSystem(ClassNode cn) {
        if (hasMethod(cn, "oalgo$safeGetBlockEntity", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")) return 0;
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/Level".equals(mi.owner)) {
                    if ("getBlockEntity".equals(mi.name) && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;".equals(mi.desc)) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = cn.name;
                        mi.name = "oalgo$safeGetBlockEntity";
                        mi.desc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;";
                        changed++;
                    } else if ("getBlockState".equals(mi.name) && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;".equals(mi.desc)) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = cn.name;
                        mi.name = "oalgo$safeGetBlockState";
                        mi.desc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;";
                        changed++;
                    }
                }
            }
        }
        if (changed > 0) {
            MethodNode h1 = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeGetBlockEntity",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;");
            Label ok1 = new Label();
            h1.visitVarInsn(Opcodes.ALOAD, 0);
            h1.visitVarInsn(Opcodes.ALOAD, 1);
            h1.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
            h1.visitJumpInsn(Opcodes.IFNE, ok1);
            h1.visitInsn(Opcodes.ACONST_NULL);
            h1.visitInsn(Opcodes.ARETURN);
            h1.visitLabel(ok1);
            h1.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[0]);
            h1.visitVarInsn(Opcodes.ALOAD, 0);
            h1.visitVarInsn(Opcodes.ALOAD, 1);
            h1.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false);
            h1.visitInsn(Opcodes.ARETURN);
            h1.visitMaxs(2, 2);
            h1.visitEnd();

            MethodNode h2 = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeGetBlockState",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;");
            Label ok2 = new Label();
            h2.visitVarInsn(Opcodes.ALOAD, 0);
            h2.visitVarInsn(Opcodes.ALOAD, 1);
            h2.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
            h2.visitJumpInsn(Opcodes.IFNE, ok2);
            h2.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;");
            h2.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false);
            h2.visitInsn(Opcodes.ARETURN);
            h2.visitLabel(ok2);
            h2.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[0]);
            h2.visitVarInsn(Opcodes.ALOAD, 0);
            h2.visitVarInsn(Opcodes.ALOAD, 1);
            h2.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
            h2.visitInsn(Opcodes.ARETURN);
            h2.visitMaxs(2, 2);
            h2.visitEnd();
        }
        return changed;
    }

    // 11. gravestone GraveStoneBlock.fillPlayerInventory: clear armor & offhand lists after equipping (fixes 2x dupe!)
    static int patchGraveStoneBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "fillPlayerInventory", "(Lnet/minecraft/world/entity/player/Player;Lde/maxhenkel/gravestone/corelib/death/Death;)Lnet/minecraft/core/NonNullList;");
        if (mn == null || hasMethod(cn, "oalgo$clearEquipped", "(Lde/maxhenkel/gravestone/corelib/death/Death;)V")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "getAdditionalItems".equals(mi.name)) {
                AbstractInsnNode loadDeath = prevReal(n);
                if (loadDeath != null) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clearEquipped", "(Lde/maxhenkel/gravestone/corelib/death/Death;)V", false));
                    mn.instructions.insertBefore(loadDeath, ins);
                    MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clearEquipped", "(Lde/maxhenkel/gravestone/corelib/death/Death;)V");
                    Label lLoop = new Label(), lDone = new Label(), lNoOff = new Label();
                    h.visitInsn(Opcodes.ICONST_0);
                    h.visitVarInsn(Opcodes.ISTORE, 1);
                    h.visitLabel(lLoop);
                    h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"de/maxhenkel/gravestone/corelib/death/Death", Opcodes.INTEGER}, 0, new Object[0]);
                    h.visitVarInsn(Opcodes.ILOAD, 1);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/gravestone/corelib/death/Death", "getArmorInventory", "()Lnet/minecraft/core/NonNullList;", false);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false);
                    h.visitJumpInsn(Opcodes.IF_ICMPGE, lDone);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/gravestone/corelib/death/Death", "getArmorInventory", "()Lnet/minecraft/core/NonNullList;", false);
                    h.visitVarInsn(Opcodes.ILOAD, 1);
                    h.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;");
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false);
                    h.visitInsn(Opcodes.POP);
                    h.visitIincInsn(1, 1);
                    h.visitJumpInsn(Opcodes.GOTO, lLoop);
                    h.visitLabel(lDone);
                    h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"de/maxhenkel/gravestone/corelib/death/Death", Opcodes.INTEGER}, 0, new Object[0]);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/gravestone/corelib/death/Death", "getOffHandInventory", "()Lnet/minecraft/core/NonNullList;", false);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "isEmpty", "()Z", false);
                    h.visitJumpInsn(Opcodes.IFNE, lNoOff);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/gravestone/corelib/death/Death", "getOffHandInventory", "()Lnet/minecraft/core/NonNullList;", false);
                    h.visitInsn(Opcodes.ICONST_0);
                    h.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;");
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false);
                    h.visitInsn(Opcodes.POP);
                    h.visitLabel(lNoOff);
                    h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"de/maxhenkel/gravestone/corelib/death/Death", Opcodes.INTEGER}, 0, new Object[0]);
                    h.visitInsn(Opcodes.RETURN);
                    h.visitMaxs(3, 2);
                    h.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    // 12. gravestone corelib DeathManager.getDeaths(ServerPlayer): fix infinite recursion
    static int patchDeathManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getDeaths", "(Lnet/minecraft/server/level/ServerPlayer;)Ljava/util/List;");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "getUUID".equals(mi.name)) return 0;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "level", "()Lnet/minecraft/server/level/ServerLevel;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getUUID", "()Ljava/util/UUID;", false);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "getDeaths", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/UUID;)Ljava/util/List;", false);
        mn.visitInsn(Opcodes.ARETURN);
        mn.visitMaxs(2, 1);
        mn.visitEnd();
        return 1;
    }

    // 13. guardvillagers HandlerEvents.convertVillager: itemstack.copy() -> itemstack.copyWithCount(1)
    static int patchGuardVillagersHandlerEvents(ClassNode cn) {
        MethodNode mn = findMethod(cn, "convertVillager", null);
        if (mn == null) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "copy".equals(mi.name) && "()Lnet/minecraft/world/item/ItemStack;".equals(mi.desc)) {
                mn.instructions.insertBefore(n, new InsnNode(Opcodes.ICONST_1));
                mi.name = "copyWithCount";
                mi.desc = "(I)Lnet/minecraft/world/item/ItemStack;";
                changed++;
            }
        }
        return changed;
    }

    // 14. easy_villagers VillagerEvents: remove @SubscribeEvent from onKeyInput + add static client delegate
    static int patchVillagerEvents(ClassNode cn) {
        int changed = 0;
        MethodNode mn = findMethod(cn, "onKeyInput", "(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V");
        if (mn != null && mn.visibleAnnotations != null) {
            int before = mn.visibleAnnotations.size();
            mn.visibleAnnotations.removeIf(a -> "Lnet/neoforged/bus/api/SubscribeEvent;".equals(a.desc));
            if (mn.visibleAnnotations.size() != before) changed++;
        }
        if (mn != null && !hasMethod(cn, "oalgo$onKeyStatic", "(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V")) {
            MethodNode h = addHelper(cn, Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onKeyStatic",
                    "(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V");
            h.visitTypeInsn(Opcodes.NEW, cn.name);
            h.visitInsn(Opcodes.DUP);
            h.visitMethodInsn(Opcodes.INVOKESPECIAL, cn.name, "<init>", "()V", false);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, "onKeyInput", "(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V", false);
            h.visitInsn(Opcodes.RETURN);
            h.visitMaxs(2, 1);
            h.visitEnd();
            changed++;
        }
        return changed;
    }

    // 15. easy_villagers EasyVillagersClientMod.clientSetup: register InputEvent$Key listener on client bus
    static int patchEasyVillagersClientMod(ClassNode cn) {
        MethodNode mn = findMethod(cn, "clientSetup", "(Lnet/neoforged/fml/event/lifecycle/FMLClientSetupEvent;)V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Type t
                    && "net/neoforged/neoforge/client/event/InputEvent$Key".equals(t.getInternalName())) {
                return 0;
            }
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.RETURN) ret = n;
        }
        if (ret == null) return 0;
        Handle bootstrap = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false);
        Handle target = new Handle(
                Opcodes.H_INVOKESTATIC,
                "de/maxhenkel/easyvillagers/events/VillagerEvents",
                "oalgo$onKeyStatic",
                "(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V",
                false);
        InsnList ins = new InsnList();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
        ins.add(new LdcInsnNode(Type.getObjectType("net/neoforged/neoforge/client/event/InputEvent$Key")));
        ins.add(new InvokeDynamicInsnNode(
                "accept",
                "()Ljava/util/function/Consumer;",
                bootstrap,
                Type.getMethodType("(Ljava/lang/Object;)V"),
                target,
                Type.getMethodType("(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V")));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "addListener", "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
        mn.instructions.insertBefore(ret, ins);
        return 1;
    }

    // 16. easy_villagers BreederTileentity.tickServer: persist grown baby age back to ItemStack
    static int patchBreederTileentity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tickServer", "()V");
        if (mn == null || hasMethod(cn, "oalgo$persistAge", "(ZZ)V")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "sync".equals(mi.name) && "()V".equals(mi.desc)) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$persistAge", "(ZZ)V", false));
                mn.instructions.insertBefore(n, ins);
                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE, "oalgo$persistAge", "(ZZ)V");
                Label l2 = new Label(), lEnd = new Label();
                h.visitVarInsn(Opcodes.ILOAD, 1);
                h.visitJumpInsn(Opcodes.IFEQ, l2);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villager1", "Lnet/minecraft/world/item/ItemStack;");
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false);
                h.visitJumpInsn(Opcodes.IFNE, l2);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villagerEntity1", "Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;");
                h.visitJumpInsn(Opcodes.IFNULL, l2);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villager1", "Lnet/minecraft/world/item/ItemStack;");
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villagerEntity1", "Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;");
                h.visitMethodInsn(Opcodes.INVOKESTATIC, "de/maxhenkel/easyvillagers/datacomponents/VillagerData", "applyToItem", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/npc/villager/Villager;)V", false);
                h.visitLabel(l2);
                h.visitFrame(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitJumpInsn(Opcodes.IFEQ, lEnd);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villager2", "Lnet/minecraft/world/item/ItemStack;");
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false);
                h.visitJumpInsn(Opcodes.IFNE, lEnd);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villagerEntity2", "Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;");
                h.visitJumpInsn(Opcodes.IFNULL, lEnd);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villager2", "Lnet/minecraft/world/item/ItemStack;");
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "villagerEntity2", "Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;");
                h.visitMethodInsn(Opcodes.INVOKESTATIC, "de/maxhenkel/easyvillagers/datacomponents/VillagerData", "applyToItem", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/npc/villager/Villager;)V", false);
                h.visitLabel(lEnd);
                h.visitFrame(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                h.visitInsn(Opcodes.RETURN);
                h.visitMaxs(2, 3);
                h.visitEnd();
                return 1;
            }
        }
        return 0;
    }

    // 17. easy_villagers VillagerInventorySlot.mayPlace: avoid passing null ServerLevel to wantsToPickUp
    static int patchVillagerInventorySlot(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mayPlace", "(Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null || hasMethod(cn, "oalgo$wantsSafe", "(Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;Lnet/minecraft/world/item/ItemStack;)Z")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "wantsToPickUp".equals(mi.name)) {
                AbstractInsnNode stackLoad = prevReal(n);
                AbstractInsnNode nullLoad = prevReal(stackLoad);
                if (nullLoad != null && nullLoad.getOpcode() == Opcodes.ACONST_NULL) {
                    mn.instructions.remove(nullLoad);
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$wantsSafe";
                    mi.desc = "(Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;Lnet/minecraft/world/item/ItemStack;)Z";
                    MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$wantsSafe",
                            "(Lde/maxhenkel/easyvillagers/entity/EasyVillagerEntity;Lnet/minecraft/world/item/ItemStack;)Z");
                    Label lNoSrv = new Label();
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/easyvillagers/entity/EasyVillagerEntity", "level", "()Lnet/minecraft/world/level/Level;", false);
                    h.visitTypeInsn(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel");
                    h.visitJumpInsn(Opcodes.IFEQ, lNoSrv);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/easyvillagers/entity/EasyVillagerEntity", "level", "()Lnet/minecraft/world/level/Level;", false);
                    h.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel");
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/easyvillagers/entity/EasyVillagerEntity", "wantsToPickUp", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;)Z", false);
                    h.visitInsn(Opcodes.IRETURN);
                    h.visitLabel(lNoSrv);
                    h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"de/maxhenkel/easyvillagers/entity/EasyVillagerEntity", "net/minecraft/world/item/ItemStack"}, 0, new Object[0]);
                    h.visitInsn(Opcodes.ICONST_1);
                    h.visitInsn(Opcodes.IRETURN);
                    h.visitMaxs(3, 2);
                    h.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    // 18. fallingtree FallingTreeCommonsImpl.registerNeoForge: guard PlayerLeaveListener behind isClient
    static int patchFallingTree(ClassNode cn) {
        MethodNode mn = findMethod(cn, "registerNeoForge", "(Lnet/neoforged/bus/api/IEventBus;)V");
        if (mn == null || hasMethod(cn, "oalgo$registerClientLeave", "(Lnet/neoforged/bus/api/IEventBus;)V")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && "fr/rakambda/fallingtree/neoforge/client/event/PlayerLeaveListener".equals(ti.desc)) {
                AbstractInsnNode busLoad = prevReal(n);
                AbstractInsnNode regCall = n;
                while (regCall != null && !(regCall instanceof MethodInsnNode mi && "register".equals(mi.name))) regCall = regCall.getNext();
                if (busLoad != null && regCall != null) {
                    AbstractInsnNode cur = n;
                    while (cur != null && cur != regCall) {
                        AbstractInsnNode nx = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nx;
                    }
                    MethodInsnNode mi = (MethodInsnNode) regCall;
                    mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                    mi.owner = cn.name;
                    mi.name = "oalgo$registerClientLeave";
                    mi.desc = "(Lnet/neoforged/bus/api/IEventBus;)V";
                    mi.itf = false;
                    // Also need `this` before `eventBus`!
                    mn.instructions.insertBefore(busLoad, new VarInsnNode(Opcodes.ALOAD, 0));

                    MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE, "oalgo$registerClientLeave", "(Lnet/neoforged/bus/api/IEventBus;)V");
                    Label lEnd = new Label();
                    h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/FMLEnvironment", "getDist", "()Lnet/neoforged/api/distmarker/Dist;", false);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/api/distmarker/Dist", "isClient", "()Z", false);
                    h.visitJumpInsn(Opcodes.IFEQ, lEnd);
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitTypeInsn(Opcodes.NEW, "fr/rakambda/fallingtree/neoforge/client/event/PlayerLeaveListener");
                    h.visitInsn(Opcodes.DUP);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitMethodInsn(Opcodes.INVOKESPECIAL, "fr/rakambda/fallingtree/neoforge/client/event/PlayerLeaveListener", "<init>", "(Lfr/rakambda/fallingtree/common/FallingTreeCommon;)V", false);
                    h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "register", "(Ljava/lang/Object;)V", true);
                    h.visitLabel(lEnd);
                    h.visitFrame(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/neoforged/bus/api/IEventBus"}, 0, new Object[0]);
                    h.visitInsn(Opcodes.RETURN);
                    h.visitMaxs(4, 2);
                    h.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    // 19. carryon CommonEvents.playerAttack: AttackEntityEvent -> LivingDamageEvent$Post
    static int patchCarryOnCommonEvents(ClassNode cn) {
        MethodNode mn = findMethod(cn, "playerAttack", "(Lnet/neoforged/neoforge/event/entity/player/AttackEntityEvent;)V");
        if (mn == null) return 0;
        mn.desc = "(Lnet/neoforged/neoforge/event/entity/living/LivingDamageEvent$Post;)V";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lEnd = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingDamageEvent$Post", "getEntity", "()Lnet/minecraft/world/entity/LivingEntity;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitTypeInsn(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player");
        mn.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "tschipp/carryon/CarryOnCommon", "onPlayerAttacked", "(Lnet/minecraft/world/entity/player/Player;)V", false);
        mn.visitLabel(lEnd);
        mn.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/neoforged/neoforge/event/entity/living/LivingDamageEvent$Post", "net/minecraft/world/entity/LivingEntity"}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(1, 2);
        mn.visitEnd();
        return 1;
    }

    // 20. carryon ScriptManager: unwrap Optional<Holder.Reference<?>> safely
    static int patchScriptManager(ClassNode cn) {
        if (hasMethod(cn, "oalgo$unwrapEntityType", "(Ljava/util/Optional;)Ljava/lang/Object;")) return 0;
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            if (!"matchesAll".equals(mn.name)) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/core/DefaultedRegistry".equals(mi.owner)
                        && "get".equals(mi.name) && "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;".equals(mi.desc)) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof MethodInsnNode m2 && "java/util/Optional".equals(m2.owner) && "get".equals(m2.name)) {
                        // Block branch: replace Optional.get() + CHECKCAST + value() with safe helper returning null on empty
                        AbstractInsnNode cc = nextReal(m2);
                        AbstractInsnNode val = cc != null && cc.getOpcode() == Opcodes.CHECKCAST ? nextReal(cc) : cc;
                        if (val instanceof MethodInsnNode mv && "value".equals(mv.name)) {
                            mn.instructions.remove(m2);
                            if (cc != val) mn.instructions.remove(cc);
                            mv.setOpcode(Opcodes.INVOKESTATIC);
                            mv.owner = cn.name;
                            mv.name = "oalgo$unwrapHolderVal";
                            mv.desc = "(Ljava/util/Optional;)Ljava/lang/Object;";
                            mv.itf = false;
                            changed++;
                        }
                    } else if (nxt instanceof MethodInsnNode m2 && "java/lang/Object".equals(m2.owner) && "equals".equals(m2.name)) {
                        // Entity branch: unwrap Optional before Object.equals
                        mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$unwrapEntityType", "(Ljava/util/Optional;)Ljava/lang/Object;", false));
                        changed++;
                    }
                }
            }
        }
        if (changed > 0) {
            for (String hname : new String[]{"oalgo$unwrapEntityType", "oalgo$unwrapHolderVal"}) {
                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hname, "(Ljava/util/Optional;)Ljava/lang/Object;");
                Label lEmpty = new Label();
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false);
                h.visitJumpInsn(Opcodes.IFEQ, lEmpty);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false);
                h.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/core/Holder");
                h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true);
                h.visitInsn(Opcodes.ARETURN);
                h.visitLabel(lEmpty);
                h.visitFrame(Opcodes.F_NEW, 1, new Object[]{"java/util/Optional"}, 0, new Object[0]);
                h.visitInsn(Opcodes.ACONST_NULL);
                h.visitInsn(Opcodes.ARETURN);
                h.visitMaxs(1, 1);
                h.visitEnd();
            }
        }
        return changed;
    }

    // 21. carryon EntityMixin.onDismountPassenger: guard instanceof ServerPlayer
    static int patchCarryOnEntityMixinExact(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onDismountPassenger", null);
        if (mn == null || hasMethod(cn, "oalgo$sendPacketSafe", null)) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "sendPacketToPlayer".equals(mi.name)) {
                AbstractInsnNode cast = prevReal(n);
                if (cast instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                    String origOwner = mi.owner;
                    String origDesc = mi.desc;
                    Type origType = Type.getMethodType(origDesc);
                    Type[] origArgs = origType.getArgumentTypes();
                    // Replace last arg ServerPlayer with Player, prepend receiver
                    Type[] hArgs = new Type[origArgs.length + 1];
                    hArgs[0] = Type.getObjectType(origOwner);
                    for (int i = 0; i < origArgs.length - 1; i++) hArgs[i + 1] = origArgs[i];
                    hArgs[origArgs.length] = Type.getObjectType("net/minecraft/world/entity/player/Player");
                    String hDesc = Type.getMethodDescriptor(Type.VOID_TYPE, hArgs);
                    mn.instructions.remove(cast);
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$sendPacketSafe";
                    mi.desc = hDesc;
                    mi.itf = false;

                    MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sendPacketSafe", hDesc);
                    Label lEnd = new Label();
                    int playerSlot = origArgs.length; // all ref types
                    h.visitVarInsn(Opcodes.ALOAD, playerSlot);
                    h.visitTypeInsn(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer");
                    h.visitJumpInsn(Opcodes.IFEQ, lEnd);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    for (int i = 1; i < playerSlot; i++) h.visitVarInsn(Opcodes.ALOAD, i);
                    h.visitVarInsn(Opcodes.ALOAD, playerSlot);
                    h.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer");
                    h.visitMethodInsn(Opcodes.INVOKEINTERFACE, origOwner, "sendPacketToPlayer", origDesc, true);
                    h.visitLabel(lEnd);
                    Object[] locals = new Object[hArgs.length];
                    for (int i = 0; i < hArgs.length; i++) locals[i] = hArgs[i].getInternalName();
                    h.visitFrame(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]);
                    h.visitInsn(Opcodes.RETURN);
                    h.visitMaxs(hArgs.length, hArgs.length);
                    h.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    // 22. carryon Matchables.getValueFromString: exact prefix key + "="
    static int patchMatchables(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getValueFromString", "(Ljava/lang/String;Ljava/lang/String;)Ljava/util/Optional;");
        if (mn == null || hasMethod(cn, "oalgo$hasKey", "(Ljava/lang/String;Ljava/lang/CharSequence;)Z")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                    && "contains".equals(mi.name) && "(Ljava/lang/CharSequence;)Z".equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$hasKey";
                mi.desc = "(Ljava/lang/String;Ljava/lang/CharSequence;)Z";
                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$hasKey", "(Ljava/lang/String;Ljava/lang/CharSequence;)Z");
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false);
                h.visitTypeInsn(Opcodes.NEW, "java/lang/StringBuilder");
                h.visitInsn(Opcodes.DUP);
                h.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false);
                h.visitVarInsn(Opcodes.ALOAD, 1);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/CharSequence;)Ljava/lang/StringBuilder;", false);
                h.visitLdcInsn("=");
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false);
                h.visitInsn(Opcodes.IRETURN);
                h.visitMaxs(3, 2);
                h.visitEnd();
                return 1;
            }
        }
        return 0;
    }

    // 23. jamlib ConfigEntry.hasChanged(): invert equals -> !Objects.equals
    static int patchJamLibConfigEntry(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hasChanged", "()Z");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/util/Objects".equals(mi.owner) && "equals".equals(mi.name)) return 0;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lNe = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, "getFieldValue", "()Ljava/lang/Object;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "originalValue", "Ljava/lang/Object;");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lNe);
        mn.visitInsn(Opcodes.ICONST_0);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitLabel(lNe);
        mn.visitFrame(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitMaxs(2, 1);
        mn.visitEnd();
        return 1;
    }

    // 24. trashslot TrashSlotGuiHandler: map SlotWrapper hotbar index < 9 -> + 36
    static int patchTrashSlot(ClassNode cn) {
        MethodNode mn = findMethod(cn, "runKeyBindings", null);
        if (mn == null || hasMethod(cn, "oalgo$toMenuSlot", "(I)I")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/inventory/Slot".equals(mi.owner)
                    && "getContainerSlot".equals(mi.name) && "()I".equals(mi.desc)) {
                mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$toMenuSlot", "(I)I", false));
                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$toMenuSlot", "(I)I");
                Label ok = new Label();
                h.visitVarInsn(Opcodes.ILOAD, 0);
                h.visitIntInsn(Opcodes.BIPUSH, 9);
                h.visitJumpInsn(Opcodes.IF_ICMPGE, ok);
                h.visitVarInsn(Opcodes.ILOAD, 0);
                h.visitIntInsn(Opcodes.BIPUSH, 36);
                h.visitInsn(Opcodes.IADD);
                h.visitInsn(Opcodes.IRETURN);
                h.visitLabel(ok);
                h.visitFrame(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]);
                h.visitVarInsn(Opcodes.ILOAD, 0);
                h.visitInsn(Opcodes.IRETURN);
                h.visitMaxs(2, 1);
                h.visitEnd();
                return 1;
            }
        }
        return 0;
    }

    // 25. ironfurnaces FurnaceGuiButton: SDL3 0->1, 1->3 (button is local 5 after this, double mouseX, double mouseY)
    static int patchFurnaceGuiButton(ClassNode cn) {
        int changed = 0;
        MethodNode oc = findMethod(cn, "onClick", null);
        if (oc != null) {
            for (AbstractInsnNode n : oc.instructions.toArray()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        oc.instructions.insert(n, new InsnNode(Opcodes.ICONST_1));
                        ji.setOpcode(Opcodes.IF_ICMPNE);
                        changed++;
                        break;
                    }
                }
            }
        }
        MethodNode orc = findMethod(cn, "onRightClick", null);
        if (orc != null) {
            for (AbstractInsnNode n : orc.instructions.toArray()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                    AbstractInsnNode c = nextReal(n);
                    AbstractInsnNode j = nextReal(c);
                    if (intConstVal(c) == 1 && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                        orc.instructions.set(c, new InsnNode(Opcodes.ICONST_3));
                        changed++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 26. ironfurnaces BlockIronFurnaceScreenBase: clear sideButtons in init() + SDL3 in clickSideButton
    static int patchFurnaceScreenBase(ClassNode cn) {
        int changed = 0;
        MethodNode init = findMethod(cn, "init", "()V");
        if (init != null) {
            boolean cleared = false;
            for (AbstractInsnNode n : init.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "clear".equals(mi.name) && "()V".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(n);
                    if (p instanceof FieldInsnNode fi && "sideButtons".equals(fi.name)) { cleared = true; break; }
                }
            }
            if (!cleared) {
                for (AbstractInsnNode n : init.instructions.toArray()) {
                    if (n instanceof FieldInsnNode fi && "sideButtons".equals(fi.name) && fi.getOpcode() == Opcodes.GETFIELD) {
                        AbstractInsnNode al = prevReal(n);
                        if (al != null) {
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sideButtons", "Ljava/util/List;"));
                            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                            init.instructions.insertBefore(al, ins);
                            changed++;
                            break;
                        }
                    }
                }
            }
        }
        MethodNode cs = findMethod(cn, "clickSideButton", "(DDLironfurnaces/util/gui/FurnaceGuiButton;IILnet/minecraft/core/Direction;Z)V");
        if (cs != null) {
            // Shift reset: guard buttonid == 1 && shift && ...
            // SDL3 buttonid == 0 -> 1, buttonid == 1 -> 3 (buttonid is local 6!)
            boolean already = false;
            for (AbstractInsnNode n : cs.instructions.toArray()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6 && intConstVal(nextReal(n)) == 3) {
                    already = true;
                    break;
                }
            }
            if (!already) {
                for (AbstractInsnNode n : cs.instructions.toArray()) {
                    if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 6) {
                        AbstractInsnNode nxt = nextReal(n);
                        AbstractInsnNode after = nextReal(nxt);
                        if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                            cs.instructions.insert(n, new InsnNode(Opcodes.ICONST_1));
                            ji.setOpcode(Opcodes.IF_ICMPNE);
                            changed++;
                        } else if (intConstVal(nxt) == 1 && after instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                            cs.instructions.set(nxt, new InsnNode(Opcodes.ICONST_3));
                            changed++;
                        }
                    }
                }
            }
        }
        return changed;
    }

    // 27. ironfurnaces BlockIronFurnaceTileBase
    static int patchFurnaceTileBase(ClassNode cn) {
        int changed = 0;
        // 27a. addSmokingBurn: return burnTime (local 1) instead of iconst_0
        MethodNode asb = findMethod(cn, "addSmokingBurn", "(Lnet/minecraft/world/item/ItemStack;)I");
        if (asb != null) {
            for (AbstractInsnNode n : asb.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.IRETURN) {
                    AbstractInsnNode p = prevReal(n);
                    if (p != null && p.getOpcode() == Opcodes.ICONST_0) {
                        asb.instructions.set(p, new VarInsnNode(Opcodes.ILOAD, 1));
                        changed++;
                    }
                }
            }
        }
        // 27b. getGeneratorBurn: null-guard getRecipeGeneratorBlasting
        MethodNode ggb = findMethod(cn, "getGeneratorBurn", "()I");
        if (ggb != null && !hasMethod(cn, "oalgo$recipeEnergy", "(Lnet/minecraft/world/item/crafting/RecipeHolder;)I")) {
            for (AbstractInsnNode n : ggb.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "getRecipeGeneratorBlasting".equals(mi.name)) {
                    AbstractInsnNode valCall = nextReal(n);
                    AbstractInsnNode cc = nextReal(valCall);
                    AbstractInsnNode getE = nextReal(cc);
                    if (valCall instanceof MethodInsnNode mv && "value".equals(mv.name)
                            && getE instanceof MethodInsnNode mge && "getEnergy".equals(mge.name)) {
                        ggb.instructions.remove(valCall);
                        if (cc != getE) ggb.instructions.remove(cc);
                        mge.setOpcode(Opcodes.INVOKESTATIC);
                        mge.owner = cn.name;
                        mge.name = "oalgo$recipeEnergy";
                        mge.desc = "(Lnet/minecraft/world/item/crafting/RecipeHolder;)I";
                        MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$recipeEnergy",
                                "(Lnet/minecraft/world/item/crafting/RecipeHolder;)I");
                        Label ok = new Label();
                        h.visitVarInsn(Opcodes.ALOAD, 0);
                        h.visitJumpInsn(Opcodes.IFNONNULL, ok);
                        h.visitInsn(Opcodes.ICONST_0);
                        h.visitInsn(Opcodes.IRETURN);
                        h.visitLabel(ok);
                        h.visitFrame(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/crafting/RecipeHolder"}, 0, new Object[0]);
                        h.visitVarInsn(Opcodes.ALOAD, 0);
                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false);
                        h.visitTypeInsn(Opcodes.CHECKCAST, "ironfurnaces/recipes/GeneratorRecipe");
                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/recipes/GeneratorRecipe", "getEnergy", "()I", false);
                        h.visitInsn(Opcodes.IRETURN);
                        h.visitMaxs(1, 1);
                        h.visitEnd();
                        changed++;
                    }
                }
            }
        }
        // 27c. energyOut: replace extract-then-refund with other.insert(energy, tx) -> this.energyStorage.extract(inserted, tx)
        MethodNode eo = findMethod(cn, "energyOut", "()V");
        if (eo != null && !hasMethod(cn, "oalgo$pushEnergy", "(Lnet/neoforged/neoforge/transfer/energy/EnergyHandler;I)V")) {
            // Only replace the inner transaction block inside energyOut via clean static-style helper on `this`
            boolean hasInsertRefund = false;
            for (AbstractInsnNode n : eo.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/neoforged/neoforge/transfer/energy/EnergyHandler".equals(mi.owner)
                        && "extract".equals(mi.name)) {
                    hasInsertRefund = true;
                    break;
                }
            }
            if (hasInsertRefund) {
                // Find the `other.insert(extracted, tx)` call inside energyOut and wrap via full method rewrite of oalgo$pushEnergy?
                // Even cleaner: replace `energyOut()` completely by delegating the transfer to `oalgo$pushEnergy`!
                eo.instructions.clear();
                eo.tryCatchBlocks.clear();
                if (eo.localVariables != null) eo.localVariables.clear();
                Label lDir = new Label(), lDirNext = new Label(), lLoop = new Label(), lEnd = new Label();
                eo.visitCode();
                eo.visitMethodInsn(Opcodes.INVOKESTATIC, "com/google/common/collect/Maps", "newHashMap", "()Ljava/util/HashMap;", false);
                eo.visitVarInsn(Opcodes.ASTORE, 1); // tiles
                eo.visitFieldInsn(Opcodes.GETSTATIC, cn.name, "OALGO$DIRECTIONS", "[Lnet/minecraft/core/Direction;");
                eo.visitVarInsn(Opcodes.ASTORE, 2);
                eo.visitVarInsn(Opcodes.ALOAD, 2);
                eo.visitInsn(Opcodes.ARRAYLENGTH);
                eo.visitVarInsn(Opcodes.ISTORE, 3);
                eo.visitInsn(Opcodes.ICONST_0);
                eo.visitVarInsn(Opcodes.ISTORE, 4);
                eo.visitLabel(lDir);
                eo.visitFrame(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/util/Map", "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                eo.visitVarInsn(Opcodes.ILOAD, 4);
                eo.visitVarInsn(Opcodes.ILOAD, 3);
                Label lAfterDirs = new Label();
                eo.visitJumpInsn(Opcodes.IF_ICMPGE, lAfterDirs);
                eo.visitVarInsn(Opcodes.ALOAD, 2);
                eo.visitVarInsn(Opcodes.ILOAD, 4);
                eo.visitInsn(Opcodes.AALOAD);
                eo.visitVarInsn(Opcodes.ASTORE, 5);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "furnaceSettings", "Lironfurnaces/util/FurnaceSettings;");
                eo.visitVarInsn(Opcodes.ALOAD, 5);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/util/FurnaceSettings", "getSideSetting", "(Lnet/minecraft/core/Direction;)I", false);
                eo.visitVarInsn(Opcodes.ISTORE, 6);
                eo.visitVarInsn(Opcodes.ILOAD, 6);
                eo.visitInsn(Opcodes.ICONST_2);
                Label lMatch = new Label();
                eo.visitJumpInsn(Opcodes.IF_ICMPEQ, lMatch);
                eo.visitVarInsn(Opcodes.ILOAD, 6);
                eo.visitInsn(Opcodes.ICONST_3);
                eo.visitJumpInsn(Opcodes.IF_ICMPNE, lDirNext);
                eo.visitLabel(lMatch);
                eo.visitFrame(Opcodes.F_NEW, 7, new Object[]{cn.name, "java/util/Map", "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/Direction", Opcodes.INTEGER}, 0, new Object[0]);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;");
                eo.visitVarInsn(Opcodes.ALOAD, 5);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "relative", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;", false);
                eo.visitVarInsn(Opcodes.ASTORE, 7);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                eo.visitVarInsn(Opcodes.ALOAD, 7);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
                eo.visitJumpInsn(Opcodes.IFEQ, lDirNext);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                eo.visitVarInsn(Opcodes.ALOAD, 7);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false);
                eo.visitVarInsn(Opcodes.ASTORE, 8);
                eo.visitVarInsn(Opcodes.ALOAD, 8);
                eo.visitJumpInsn(Opcodes.IFNULL, lDirNext);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                eo.visitFieldInsn(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Energy", "BLOCK", "Lnet/neoforged/neoforge/capabilities/BlockCapability;");
                eo.visitVarInsn(Opcodes.ALOAD, 7);
                eo.visitVarInsn(Opcodes.ALOAD, 5);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getOpposite", "()Lnet/minecraft/core/Direction;", false);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getCapability", "(Lnet/neoforged/neoforge/capabilities/BlockCapability;Lnet/minecraft/core/BlockPos;Ljava/lang/Object;)Ljava/lang/Object;", false);
                eo.visitTypeInsn(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/energy/EnergyHandler");
                eo.visitVarInsn(Opcodes.ASTORE, 9);
                eo.visitVarInsn(Opcodes.ALOAD, 9);
                eo.visitJumpInsn(Opcodes.IFNULL, lDirNext);
                eo.visitVarInsn(Opcodes.ALOAD, 9);
                eo.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "energyHandlerCanAccept", "(Lnet/neoforged/neoforge/transfer/energy/EnergyHandler;)Z", false);
                eo.visitJumpInsn(Opcodes.IFEQ, lDirNext);
                eo.visitVarInsn(Opcodes.ALOAD, 9);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/energy/EnergyHandler", "getAmountAsLong", "()J", true);
                eo.visitVarInsn(Opcodes.ALOAD, 9);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/energy/EnergyHandler", "getCapacityAsLong", "()J", true);
                eo.visitInsn(Opcodes.LCMP);
                eo.visitJumpInsn(Opcodes.IFGE, lDirNext);
                eo.visitVarInsn(Opcodes.ALOAD, 1);
                eo.visitVarInsn(Opcodes.ALOAD, 8);
                eo.visitVarInsn(Opcodes.ALOAD, 5);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getOpposite", "()Lnet/minecraft/core/Direction;", false);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
                eo.visitInsn(Opcodes.POP);
                eo.visitLabel(lDirNext);
                eo.visitFrame(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/util/Map", "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                eo.visitIincInsn(4, 1);
                eo.visitJumpInsn(Opcodes.GOTO, lDir);
                eo.visitLabel(lAfterDirs);
                eo.visitFrame(Opcodes.F_NEW, 5, new Object[]{cn.name, "java/util/Map", "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                eo.visitVarInsn(Opcodes.ALOAD, 1);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true);
                eo.visitVarInsn(Opcodes.ASTORE, 2);
                eo.visitLabel(lLoop);
                eo.visitFrame(Opcodes.F_NEW, 3, new Object[]{cn.name, "java/util/Map", "java/util/Iterator"}, 0, new Object[0]);
                eo.visitVarInsn(Opcodes.ALOAD, 2);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
                eo.visitJumpInsn(Opcodes.IFEQ, lEnd);
                eo.visitVarInsn(Opcodes.ALOAD, 2);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
                eo.visitTypeInsn(Opcodes.CHECKCAST, "java/util/Map$Entry");
                eo.visitVarInsn(Opcodes.ASTORE, 3);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;");
                eo.visitFieldInsn(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Energy", "BLOCK", "Lnet/neoforged/neoforge/capabilities/BlockCapability;");
                eo.visitVarInsn(Opcodes.ALOAD, 3);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true);
                eo.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity");
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false);
                eo.visitVarInsn(Opcodes.ALOAD, 3);
                eo.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getCapability", "(Lnet/neoforged/neoforge/capabilities/BlockCapability;Lnet/minecraft/core/BlockPos;Ljava/lang/Object;)Ljava/lang/Object;", false);
                eo.visitTypeInsn(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/energy/EnergyHandler");
                eo.visitVarInsn(Opcodes.ASTORE, 4);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitFieldInsn(Opcodes.GETFIELD, cn.name, "energyStorage", "Lironfurnaces/energy/FEnergyStorage;");
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/energy/FEnergyStorage", "getMaxExtract", "()I", false);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, "getEnergy", "()I", false);
                eo.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
                eo.visitVarInsn(Opcodes.ISTORE, 5);
                eo.visitVarInsn(Opcodes.ALOAD, 4);
                eo.visitJumpInsn(Opcodes.IFNULL, lLoop);
                eo.visitVarInsn(Opcodes.ILOAD, 5);
                eo.visitJumpInsn(Opcodes.IFLE, lLoop);
                eo.visitVarInsn(Opcodes.ALOAD, 0);
                eo.visitVarInsn(Opcodes.ALOAD, 4);
                eo.visitVarInsn(Opcodes.ILOAD, 5);
                eo.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$pushEnergy", "(Lnet/neoforged/neoforge/transfer/energy/EnergyHandler;I)V", false);
                eo.visitJumpInsn(Opcodes.GOTO, lLoop);
                eo.visitLabel(lEnd);
                eo.visitFrame(Opcodes.F_NEW, 3, new Object[]{cn.name, "java/util/Map", "java/util/Iterator"}, 0, new Object[0]);
                eo.visitInsn(Opcodes.RETURN);
                eo.visitMaxs(5, 10);
                eo.visitEnd();

                MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE, "oalgo$pushEnergy", "(Lnet/neoforged/neoforge/transfer/energy/EnergyHandler;I)V");
                Label tStart = new Label(), tEnd = new Label(), tHandler = new Label(), lNoExt = new Label();
                h.visitTryCatchBlock(tStart, tEnd, tHandler, null);
                h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction", "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false);
                h.visitVarInsn(Opcodes.ASTORE, 3);
                h.visitLabel(tStart);
                h.visitVarInsn(Opcodes.ALOAD, 1);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitVarInsn(Opcodes.ALOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/energy/EnergyHandler", "insert", "(ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true);
                h.visitVarInsn(Opcodes.ISTORE, 4);
                h.visitVarInsn(Opcodes.ILOAD, 4);
                h.visitJumpInsn(Opcodes.IFLE, lNoExt);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "energyStorage", "Lironfurnaces/energy/FEnergyStorage;");
                h.visitVarInsn(Opcodes.ILOAD, 4);
                h.visitVarInsn(Opcodes.ALOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/energy/FEnergyStorage", "extract", "(ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", false);
                h.visitInsn(Opcodes.POP);
                h.visitVarInsn(Opcodes.ALOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false);
                h.visitLabel(lNoExt);
                h.visitFrame(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/neoforged/neoforge/transfer/energy/EnergyHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/transaction/Transaction", Opcodes.INTEGER}, 0, new Object[0]);
                h.visitLabel(tEnd);
                h.visitVarInsn(Opcodes.ALOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
                h.visitInsn(Opcodes.RETURN);
                h.visitLabel(tHandler);
                h.visitFrame(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/neoforged/neoforge/transfer/energy/EnergyHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/transaction/Transaction"}, 1, new Object[]{"java/lang/Throwable"});
                h.visitVarInsn(Opcodes.ASTORE, 4);
                h.visitVarInsn(Opcodes.ALOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false);
                h.visitVarInsn(Opcodes.ALOAD, 4);
                h.visitInsn(Opcodes.ATHROW);
                h.visitMaxs(3, 5);
                h.visitEnd();
                changed++;
            }
        }
        // 27d. smeltItemMult & smeltFactoryItemMult: getMaxStackSize() instead of 64, copyWithCount instead of new ItemStack
        for (String mname : new String[]{"smeltItemMult", "smeltFactoryItemMult"}) {
            MethodNode sm = findMethod(cn, mname, null);
            if (sm == null) continue;
            int outLocal = "smeltItemMult".equals(mname) ? 4 : 6;
            for (AbstractInsnNode n : sm.instructions.toArray()) {
                if (n instanceof IntInsnNode iin && iin.getOpcode() == Opcodes.BIPUSH && iin.operand == 64) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, outLocal));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
                    sm.instructions.insertBefore(n, rep);
                    sm.instructions.remove(n);
                    changed++;
                } else if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                        && "<init>".equals(mi.name) && "(Lnet/minecraft/world/level/ItemLike;I)V".equals(mi.desc)) {
                    // Pattern: NEW ItemStack; DUP; ALOAD out; INVOKEVIRTUAL copy; INVOKEVIRTUAL getItem; ILOAD whenSmelted; INVOKESPECIAL <init>
                    AbstractInsnNode loadCnt = prevReal(n);
                    AbstractInsnNode getItem = prevReal(loadCnt);
                    AbstractInsnNode copyCall = prevReal(getItem);
                    AbstractInsnNode loadOut = prevReal(copyCall);
                    AbstractInsnNode dup = prevReal(loadOut);
                    AbstractInsnNode nw = prevReal(dup);
                    if (getItem instanceof MethodInsnNode mgi && "getItem".equals(mgi.name)
                            && copyCall instanceof MethodInsnNode mcp && "copy".equals(mcp.name)
                            && nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                        sm.instructions.remove(nw);
                        sm.instructions.remove(dup);
                        sm.instructions.remove(copyCall);
                        sm.instructions.remove(getItem);
                        mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                        mi.name = "copyWithCount";
                        mi.desc = "(I)Lnet/minecraft/world/item/ItemStack;";
                        changed++;
                    }
                }
            }
        }
        return changed;
    }

    // 28. ironfurnaces ItemUpgrade.useOn: null-guard te + copy currentAugment, owner, customName
    static int patchItemUpgrade(ClassNode cn) {
        MethodNode mn = findMethod(cn, "useOn", "(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;");
        if (mn == null || hasMethod(cn, "oalgo$copyExtras", "(Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;)V")) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "getBlockState".equals(mi.name)
                    && "net/minecraft/world/level/block/entity/BlockEntity".equals(mi.owner)) {
                AbstractInsnNode loadTe = prevReal(n);
                if (loadTe instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$safeBlockState";
                    mi.desc = "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lnet/minecraft/world/level/block/state/BlockState;";
                    MethodNode hs = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeBlockState",
                            "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lnet/minecraft/world/level/block/state/BlockState;");
                    Label ok = new Label();
                    hs.visitVarInsn(Opcodes.ALOAD, 0);
                    hs.visitJumpInsn(Opcodes.IFNONNULL, ok);
                    hs.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;");
                    hs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false);
                    hs.visitInsn(Opcodes.ARETURN);
                    hs.visitLabel(ok);
                    hs.visitFrame(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/block/entity/BlockEntity"}, 0, new Object[0]);
                    hs.visitVarInsn(Opcodes.ALOAD, 0);
                    hs.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false);
                    hs.visitInsn(Opcodes.ARETURN);
                    hs.visitMaxs(1, 1);
                    hs.visitEnd();
                    changed++;
                }
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && "inventory".equals(fi.name) && "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase".equals(fi.owner)) {
                // Insert oalgo$copyExtras((BlockIronFurnaceTileBase) te, (BlockIronFurnaceTileBase) newTe) right after putfield inventory
                // Find te local (stored from getBlockEntity(pos)) and newTe local
                AbstractInsnNode invLoad = prevReal(n);
                AbstractInsnNode cc = prevReal(invLoad);
                AbstractInsnNode newTeLoad = prevReal(cc);
                if (newTeLoad instanceof VarInsnNode vn) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 4)); // te
                    ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase"));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, vn.var));
                    ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase"));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$copyExtras",
                            "(Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;)V", false));
                    mn.instructions.insert(n, ins);
                    MethodNode hx = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$copyExtras",
                            "(Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;)V");
                    Label lNoName = new Label();
                    hx.visitVarInsn(Opcodes.ALOAD, 1);
                    hx.visitVarInsn(Opcodes.ALOAD, 0);
                    hx.visitFieldInsn(Opcodes.GETFIELD, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "currentAugment", "[I");
                    hx.visitFieldInsn(Opcodes.PUTFIELD, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "currentAugment", "[I");
                    hx.visitVarInsn(Opcodes.ALOAD, 1);
                    hx.visitVarInsn(Opcodes.ALOAD, 0);
                    hx.visitFieldInsn(Opcodes.GETFIELD, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "owner", "Ljava/util/UUID;");
                    hx.visitFieldInsn(Opcodes.PUTFIELD, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "owner", "Ljava/util/UUID;");
                    hx.visitVarInsn(Opcodes.ALOAD, 0);
                    hx.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "hasCustomName", "()Z", false);
                    hx.visitJumpInsn(Opcodes.IFEQ, lNoName);
                    hx.visitVarInsn(Opcodes.ALOAD, 1);
                    hx.visitVarInsn(Opcodes.ALOAD, 0);
                    hx.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "getCustomName", "()Lnet/minecraft/network/chat/Component;", false);
                    hx.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "setCustomName", "(Lnet/minecraft/network/chat/Component;)V", false);
                    hx.visitLabel(lNoName);
                    hx.visitFrame(Opcodes.F_NEW, 2, new Object[]{"ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase"}, 0, new Object[0]);
                    hx.visitInsn(Opcodes.RETURN);
                    hx.visitMaxs(2, 2);
                    hx.visitEnd();
                    changed++;
                }
            }
        }
        return changed;
    }

    // 29. ironfurnaces PacketFurnaceSettings: safe bounds/dist/isLoaded/instanceof
    static int patchPacketFurnaceSettings(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$handle$0", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "distanceToSqr".equals(mi.name)) {
                int fixed = 0;
                for (AbstractInsnNode m : mn.instructions.toArray()) {
                    if (m instanceof MethodInsnNode mm && "ironfurnaces/util/FurnaceSettings".equals(mm.owner)
                            && "setSideSetting".equals(mm.name) && "(Lnet/minecraft/core/Direction;I)V".equals(mm.desc)) {
                        mm.desc = "(Lnet/minecraft/core/Direction;I)I";
                        mn.instructions.insert(m, new InsnNode(Opcodes.POP));
                        fixed++;
                    }
                }
                return fixed;
            }
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lEnd = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "player", "()Lnet/minecraft/world/entity/player/Player;", true);
        mn.visitVarInsn(Opcodes.ASTORE, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "index", "I");
        mn.visitJumpInsn(Opcodes.IFLT, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "index", "I");
        mn.visitInsn(Opcodes.ICONST_5);
        mn.visitJumpInsn(Opcodes.IF_ICMPGT, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "set", "I");
        mn.visitJumpInsn(Opcodes.IFLT, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "set", "I");
        mn.visitInsn(Opcodes.ICONST_4);
        mn.visitJumpInsn(Opcodes.IF_ICMPGT, lEnd);
        mn.visitTypeInsn(Opcodes.NEW, "net/minecraft/core/BlockPos");
        mn.visitInsn(Opcodes.DUP);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "x", "I");
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "y", "I");
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "z", "I");
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false);
        mn.visitVarInsn(Opcodes.ASTORE, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false);
        mn.visitInsn(Opcodes.I2D);
        mn.visitLdcInsn(0.5D);
        mn.visitInsn(Opcodes.DADD);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false);
        mn.visitInsn(Opcodes.I2D);
        mn.visitLdcInsn(0.5D);
        mn.visitInsn(Opcodes.DADD);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false);
        mn.visitInsn(Opcodes.I2D);
        mn.visitLdcInsn(0.5D);
        mn.visitInsn(Opcodes.DADD);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "distanceToSqr", "(DDD)D", false);
        mn.visitLdcInsn(64.0D);
        mn.visitInsn(Opcodes.DCMPL);
        mn.visitJumpInsn(Opcodes.IFGT, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 4);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitTypeInsn(Opcodes.INSTANCEOF, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase");
        mn.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase");
        mn.visitVarInsn(Opcodes.ASTORE, 5);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitFieldInsn(Opcodes.GETFIELD, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "furnaceSettings", "Lironfurnaces/util/FurnaceSettings;");
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "index", "I");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "ironfurnaces/util/DirectionUtil", "fromId", "(I)Lnet/minecraft/core/Direction;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "set", "I");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/util/FurnaceSettings", "setSideSetting", "(Lnet/minecraft/core/Direction;I)I", false);
        mn.visitInsn(Opcodes.POP);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "getLevel", "()Lnet/minecraft/world/level/Level;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getChunkAt", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/chunk/LevelChunk;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "getLevel", "()Lnet/minecraft/world/level/Level;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "getLevel", "()Lnet/minecraft/world/level/Level;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
        mn.visitInsn(Opcodes.ICONST_2);
        mn.visitInsn(Opcodes.ICONST_0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "markAndNotifyBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/chunk/LevelChunk;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;II)V", false);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase", "setChanged", "()V", false);
        mn.visitLabel(lEnd);
        mn.visitFrame(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/neoforged/neoforge/network/handling/IPayloadContext", "net/minecraft/world/entity/player/Player"}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(7, 6);
        mn.visitEnd();
        return 1;
    }

    // 30. easy_mob_farm MobFarmBlockEntity.canGrowOutputSlot: isSameItemSameComponents
    static int patchMobFarmBlockEntity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "canGrowOutputSlot", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "isSameItemSameComponents".equals(mi.name)) return 0;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lNo = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack", "isSameItemSameComponents", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lNo);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false);
        mn.visitJumpInsn(Opcodes.IF_ICMPGE, lNo);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitLabel(lNo);
        mn.visitFrame(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack"}, 0, new Object[0]);
        mn.visitInsn(Opcodes.ICONST_0);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitMaxs(2, 3);
        mn.visitEnd();
        return 1;
    }

    // 31. easy_mob_farm MobFarmBonusConfig.addBonusDropEntry: guard amount < 1 before new ItemStackTemplate
    static int patchMobFarmBonusConfig(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addBonusDropEntry", "(Ljava/lang/String;ILjava/lang/String;ILjava/lang/String;I)V");
        if (mn == null || hasMethod(cn, "oalgo$safeTemplate", "(Lnet/minecraft/world/item/Item;I)Lnet/minecraft/world/item/ItemStackTemplate;")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/ItemStackTemplate".equals(mi.owner)
                    && "<init>".equals(mi.name) && "(Lnet/minecraft/world/item/Item;I)V".equals(mi.desc)) {
                AbstractInsnNode amt = prevReal(n);
                AbstractInsnNode itemGet = prevReal(amt);
                AbstractInsnNode cc = itemGet != null && itemGet.getOpcode() == Opcodes.CHECKCAST ? itemGet : null;
                AbstractInsnNode optGet = prevReal(itemGet);
                AbstractInsnNode dup = null;
                AbstractInsnNode nw = null;
                for (AbstractInsnNode x = optGet; x != null; x = x.getPrevious()) {
                    if (x.getOpcode() == Opcodes.DUP && dup == null) dup = x;
                    else if (x instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/item/ItemStackTemplate".equals(ti.desc)) { nw = x; break; }
                }
                if (nw != null && dup != null) {
                    mn.instructions.remove(nw);
                    mn.instructions.remove(dup);
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$safeTemplate";
                    mi.desc = "(Lnet/minecraft/world/item/Item;I)Lnet/minecraft/world/item/ItemStackTemplate;";
                    MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeTemplate",
                            "(Lnet/minecraft/world/item/Item;I)Lnet/minecraft/world/item/ItemStackTemplate;");
                    Label ok = new Label();
                    h.visitVarInsn(Opcodes.ILOAD, 1);
                    h.visitInsn(Opcodes.ICONST_1);
                    h.visitJumpInsn(Opcodes.IF_ICMPGE, ok);
                    h.visitInsn(Opcodes.ACONST_NULL);
                    h.visitInsn(Opcodes.ARETURN);
                    h.visitLabel(ok);
                    h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/Item", Opcodes.INTEGER}, 0, new Object[0]);
                    h.visitTypeInsn(Opcodes.NEW, "net/minecraft/world/item/ItemStackTemplate");
                    h.visitInsn(Opcodes.DUP);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitVarInsn(Opcodes.ILOAD, 1);
                    h.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStackTemplate", "<init>", "(Lnet/minecraft/world/item/Item;I)V", false);
                    h.visitInsn(Opcodes.ARETURN);
                    h.visitMaxs(4, 2);
                    h.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    // 32. doubledoors Util.recursivelyOpenDoors: pass immutable, check ignoreOpenList, cap at 64, oBlock == block
    static int patchDoubleDoorsUtil(ClassNode cn) {
        MethodNode mn = findMethod(cn, "recursivelyOpenDoors", null);
        if (mn == null) return 0;
        if (hasMethod(cn, "oalgo$sameBlock", "(Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/level/block/Block;)Z")) {
            int fixed = 0;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "com/serilum/collective_common_neoforge/functions/BlockPosFunctions".equals(mi.owner)
                        && "withinDistance".equals(mi.name) && "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;I)Z".equals(mi.desc)) {
                    mi.desc = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;I)Ljava/lang/Boolean;";
                    mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                    fixed++;
                }
            }
            return fixed;
        }
        int changed = 0;
        // Guard: cap posToOpenList.size() < 64 via zero-frame helper replacing contains? Rewrite cleanly with F_NEW!
        // Match exact method descriptor first:
        if (!"(Ljava/util/List;Ljava/util/List;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/Block;I)Ljava/util/List;".equals(mn.desc)) return 0;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lLoop = new Label(), lEnd = new Label(), lIgnore = new Label(), lNext = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitInsn(Opcodes.ISUB);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false);
        mn.visitVarInsn(Opcodes.ILOAD, 6);
        mn.visitInsn(Opcodes.ISUB);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitInsn(Opcodes.ISUB);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitInsn(Opcodes.IADD);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false);
        mn.visitVarInsn(Opcodes.ILOAD, 6);
        mn.visitInsn(Opcodes.IADD);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitInsn(Opcodes.IADD);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true);
        mn.visitVarInsn(Opcodes.ASTORE, 7);
        mn.visitLabel(lLoop);
        mn.visitFrame(Opcodes.F_NEW, 8, new Object[]{"java/util/List", "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true);
        mn.visitIntInsn(Opcodes.BIPUSH, 64);
        mn.visitJumpInsn(Opcodes.IF_ICMPGE, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 7);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mn.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mn.visitVarInsn(Opcodes.ALOAD, 7);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 8);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true);
        mn.visitJumpInsn(Opcodes.IFNE, lNext);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true);
        mn.visitJumpInsn(Opcodes.IFNE, lNext);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitFieldInsn(Opcodes.GETSTATIC, "com/serilum/doubledoors_common_neoforge/config/ConfigHandler", "recursiveOpeningMaxBlocksDistance", "I");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "com/serilum/collective_common_neoforge/functions/BlockPosFunctions", "withinDistance", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;I)Ljava/lang/Boolean;", false);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lNext);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lNext);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 9);
        mn.visitVarInsn(Opcodes.ALOAD, 9);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "isDoorBlock", "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lIgnore);
        mn.visitVarInsn(Opcodes.ALOAD, 9);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$sameBlock", "(Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/level/block/Block;)Z", false);
        mn.visitJumpInsn(Opcodes.IFEQ, lIgnore);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mn.visitInsn(Opcodes.POP);
        mn.visitFieldInsn(Opcodes.GETSTATIC, "com/serilum/doubledoors_common_neoforge/config/ConfigHandler", "enableRecursiveOpening", "Z");
        mn.visitJumpInsn(Opcodes.IFEQ, lNext);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitVarInsn(Opcodes.ALOAD, 5);
        mn.visitVarInsn(Opcodes.ILOAD, 6);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "recursivelyOpenDoors", mn.desc, false);
        mn.visitInsn(Opcodes.POP);
        mn.visitJumpInsn(Opcodes.GOTO, lNext);
        mn.visitLabel(lIgnore);
        mn.visitFrame(Opcodes.F_NEW, 9, new Object[]{"java/util/List", "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block", Opcodes.INTEGER, "java/util/Iterator", "net/minecraft/core/BlockPos"}, 0, new Object[0]);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 8);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mn.visitInsn(Opcodes.POP);
        mn.visitLabel(lNext);
        mn.visitFrame(Opcodes.F_NEW, 8, new Object[]{"java/util/List", "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]);
        mn.visitJumpInsn(Opcodes.GOTO, lLoop);
        mn.visitLabel(lEnd);
        mn.visitFrame(Opcodes.F_NEW, 8, new Object[]{"java/util/List", "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitInsn(Opcodes.ARETURN);
        mn.visitMaxs(7, 10);
        mn.visitEnd();

        MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sameBlock", "(Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/level/block/Block;)Z");
        Label lEq = new Label();
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitJumpInsn(Opcodes.IF_ACMPEQ, lEq);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitInsn(Opcodes.IRETURN);
        h.visitLabel(lEq);
        h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/block/Block", "net/minecraft/world/level/block/Block"}, 0, new Object[0]);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitInsn(Opcodes.IRETURN);
        h.visitMaxs(2, 2);
        h.visitEnd();
        return 1;
    }

    // 33. clumps MixinExperienceOrb.lambda$clumps$repairPlayerItems$0: safe long math + xpToRepair > 0 guard
    static int patchClumpsExperienceOrb(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$clumps$repairPlayerItems$0",
                "(Lnet/minecraft/server/level/ServerPlayer;ILnet/minecraft/world/item/enchantment/EnchantedItemInUse;)Ljava/lang/Integer;");
        if (mn == null || hasMethod(cn, "oalgo$calcUsedXp", "(III)I")) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.IDIV) {
                AbstractInsnNode loadDen = prevReal(n);
                AbstractInsnNode imul = prevReal(loadDen);
                AbstractInsnNode loadAmt2 = prevReal(imul);
                AbstractInsnNode loadRep = prevReal(loadAmt2);
                if (imul != null && imul.getOpcode() == Opcodes.IMUL) {
                    mn.instructions.remove(imul);
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$calcUsedXp", "(III)I", false));
                    MethodNode h = addHelper(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$calcUsedXp", "(III)I");
                    Label ok = new Label();
                    h.visitVarInsn(Opcodes.ILOAD, 2);
                    h.visitJumpInsn(Opcodes.IFGT, ok);
                    h.visitInsn(Opcodes.ICONST_0);
                    h.visitInsn(Opcodes.IRETURN);
                    h.visitLabel(ok);
                    h.visitFrame(Opcodes.F_NEW, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                    h.visitVarInsn(Opcodes.ILOAD, 0);
                    h.visitInsn(Opcodes.I2L);
                    h.visitVarInsn(Opcodes.ILOAD, 1);
                    h.visitInsn(Opcodes.I2L);
                    h.visitInsn(Opcodes.LMUL);
                    h.visitVarInsn(Opcodes.ILOAD, 2);
                    h.visitInsn(Opcodes.I2L);
                    h.visitInsn(Opcodes.LDIV);
                    h.visitInsn(Opcodes.L2I);
                    h.visitInsn(Opcodes.IRETURN);
                    h.visitMaxs(4, 3);
                    h.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    static int dispatch(String rel, ClassNode cn) {
        switch (rel) {
            case "net/xalcon/torchmaster/logic/entityblocking/FilteredLightManager.class": return patchFilteredLightManager(cn);
            case "net/xalcon/torchmaster/blocks/FeralFlareLanternBlockEntity.class": return patchFeralFlare(cn);
            case "mrbysco/constructionstick/items/stick/ItemStick.class": return patchItemStick(cn);
            case "mrbysco/constructionstick/containers/handlers/HandlerCapability.class": return patchHandlerCapability(cn);
            case "net/nicguzzo/wands/compat/EnergyMining.class": return patchEnergyMining(cn);
            case "com/direwolf20/buildinggadgets2/common/items/BaseGadget.class": return patchBaseGadget(cn);
            case "com/direwolf20/buildinggadgets2/common/network/handler/PacketModeSwitch.class": return patchPacketModeSwitch(cn);
            case "com/direwolf20/buildinggadgets2/client/screen/TemplateManagerGUI.class": return patchTemplateManagerGUI(cn);
            case "nl/requios/effortlessbuilding/network/PacketHandler.class": return patchEffortlessPacketHandler(cn);
            case "nl/requios/effortlessbuilding/buildpipeline/ConstraintSystem.class": return patchConstraintSystem(cn);
            case "de/maxhenkel/gravestone/blocks/GraveStoneBlock.class": return patchGraveStoneBlock(cn);
            case "de/maxhenkel/gravestone/corelib/death/DeathManager.class": return patchDeathManager(cn);
            case "tallestegg/guardvillagers/HandlerEvents.class": return patchGuardVillagersHandlerEvents(cn);
            case "de/maxhenkel/easyvillagers/events/VillagerEvents.class": return patchVillagerEvents(cn);
            case "de/maxhenkel/easyvillagers/EasyVillagersClientMod.class": return patchEasyVillagersClientMod(cn);
            case "de/maxhenkel/easyvillagers/blocks/tileentity/BreederTileentity.class": return patchBreederTileentity(cn);
            case "de/maxhenkel/easyvillagers/gui/VillagerInventorySlot.class": return patchVillagerInventorySlot(cn);
            case "fr/rakambda/fallingtree/neoforge/common/FallingTreeCommonsImpl.class": return patchFallingTree(cn);
            case "tschipp/carryon/events/CommonEvents.class": return patchCarryOnCommonEvents(cn);
            case "tschipp/carryon/common/scripting/ScriptManager.class": return patchScriptManager(cn);
            case "tschipp/carryon/mixin/EntityMixin.class": return patchCarryOnEntityMixinExact(cn);
            case "tschipp/carryon/common/scripting/Matchables.class": return patchMatchables(cn);
            case "io/github/jamalam360/jamlib/client/impl/config/entry/ConfigEntry.class": return patchJamLibConfigEntry(cn);
            case "net/blay09/mods/trashslot/client/TrashSlotGuiHandler.class": return patchTrashSlot(cn);
            case "ironfurnaces/util/gui/FurnaceGuiButton.class": return patchFurnaceGuiButton(cn);
            case "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase.class": return patchFurnaceScreenBase(cn);
            case "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class": return patchFurnaceTileBase(cn);
            case "ironfurnaces/items/upgrades/ItemUpgrade.class": return patchItemUpgrade(cn);
            case "ironfurnaces/network/PacketFurnaceSettings.class": return patchPacketFurnaceSettings(cn);
            case "de/markusbordihn/easymobfarm/block/entity/MobFarmBlockEntity.class": return patchMobFarmBlockEntity(cn);
            case "de/markusbordihn/easymobfarm/config/MobFarmBonusConfig.class": return patchMobFarmBonusConfig(cn);
            case "com/serilum/doubledoors_common_neoforge/util/Util.class": return patchDoubleDoorsUtil(cn);
            case "com/blamejared/clumps/mixin/MixinExperienceOrb.class": return patchClumpsExperienceOrb(cn);
            default: throw new IllegalArgumentException("Unknown target: " + rel);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        int totalChanges = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path src = inDir.resolve(rel);
            if (!Files.exists(src)) throw new FileNotFoundException("Missing target: " + src);
            byte[] orig = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
            int changes = dispatch(rel, cn);
            if (changes > 0) {
                totalChanges += changes;
                System.out.println("PATCH " + rel + " changes=" + changes);
                if (!"check".equals(mode)) {
                    byte[] out = writeClass(cn);
                    verifyClass(out, rel);
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            } else {
                System.out.println("OK " + rel);
            }
        }
        System.out.println("TOTAL_CHANGES=" + totalChanges);
        if ("check".equals(mode) && totalChanges > 0) System.exit(1);
    }
}
"""


def _patch_toml(toml_bytes: bytes) -> tuple[bytes, int]:
    text = toml_bytes.decode("utf-8")
    if TORCHMASTER_MIXIN_LINE in text:
        return toml_bytes, 0
    nl = "\r\n" if "\r\n" in text else "\n"
    anchor = 'config = "doubledoors_neoforge.mixins.json"'
    block = f"{anchor}{nl}{nl}[[mixins]]{nl}{TORCHMASTER_MIXIN_LINE}"
    if anchor in text:
        return text.replace(anchor, block, 1).encode("utf-8"), 1
    return (text.rstrip() + f"{nl}{nl}[[mixins]]{nl}{TORCHMASTER_MIXIN_LINE}{nl}").encode("utf-8"), 1


def _compile_helper(tmp: Path) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchSlice08QoLBundle.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([str(javac_bin), "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return str(java_bin), f"{tmp}{os.pathsep}{asm_cp}"


def _check_or_apply(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="s08_qol_") as td:
        tmp = Path(td)
        java_bin, cp = _compile_helper(tmp)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        with zipfile.ZipFile(jar_path, "r") as zf:
            toml_orig = zf.read(TOML_PATH)
            for t in TARGETS:
                dst = in_dir / t
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(t))
        toml_new, toml_changes = _patch_toml(toml_orig)
        print(f"{'PATCH' if toml_changes else 'OK'} {TOML_PATH} changes={toml_changes}")
        r = subprocess.run(
            [java_bin, "-cp", cp, "PatchSlice08QoLBundle", mode, str(in_dir), str(out_dir), *TARGETS],
            capture_output=True, text=True,
        )
        print((r.stdout + r.stderr).strip())
        if mode == "check":
            if r.returncode == 0 and toml_changes == 0:
                return 0
            if r.returncode in (0, 1):
                return 1
            return 2
        if r.returncode != 0:
            return 2
        repls: dict[str, bytes] = {}
        if toml_changes:
            repls[TOML_PATH] = toml_new
        if out_dir.exists():
            for f in sorted(out_dir.rglob("*.class")):
                repls[f.relative_to(out_dir).as_posix()] = f.read_bytes()
        if repls:
            rewrite_jar_atomic(jar_path, repls)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {len(repls)} entries to {jar_path.name} sha256={sha256_file(jar_path)}")
        else:
            print(f"NOOP {jar_path.name} (already patched)")
        return 0


def _resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s08_qol_st_") as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1 = sha256_file(c1)
        chk = _check_or_apply(c1, "check")
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1b = sha256_file(c1)
        if _check_or_apply(c2, "apply") != 0:
            return 2
        h2 = sha256_file(c2)
        with zipfile.ZipFile(c1, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
            tz = z.testzip()
            bad_jij = []
            for n in names:
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    with zipfile.ZipFile(io.BytesIO(z.read(n)), "r") as jz:
                        if jz.testzip() is not None:
                            bad_jij.append(n)
            toml_cur = z.read(TOML_PATH).decode("utf-8")
        # NEG: remove torchmaster.mixins.json entry from neg copy and assert --check returns 1
        neg_jar = tmp / "neg.jar"
        shutil.copy2(c1, neg_jar)
        reverted = toml_cur.replace(f'\r\n[[mixins]]\r\n{TORCHMASTER_MIXIN_LINE}', "").replace(f'\n[[mixins]]\n{TORCHMASTER_MIXIN_LINE}', "").replace(TORCHMASTER_MIXIN_LINE, "")
        rewrite_jar_atomic(neg_jar, {TOML_PATH: reverted.encode("utf-8")})
        neg_ok = (_check_or_apply(neg_jar, "check") == 1)
        idem = (chk == 0 and h1 == h1b)
        det = (h1 == h2)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar = _resolve_jar(args.target)
    if args.self_test:
        return _self_test(jar)
    return _check_or_apply(jar, "check" if args.check else "apply")


if __name__ == "__main__":
    raise SystemExit(main())
