#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 3 Slice 03 (MC 26.4).

Targets (canonical paths from client-v4-modlist.txt / server-v4-modlist.txt):
  1. merged-suites-v5/ForbiddenArcanus-Suite-26.4.jar
     Helper: com/stal111/forbidden_arcanus/OalgoFaSlice03Helper.class
     - CapacityBucket.setFullness: persist clamped ModDataComponents.STORED_FLUID_AMOUNT
       instead of returning the ItemStack unchanged when fullness > 0.
     - CapacityBucketItem.inventoryTick: remove unconditional per-tick
       level.setBlockAndUpdate(entity.blockPosition(), ...) (empty Edelwood bucket replaced
       blocks at player feet with air 20x/s; water/lava buckets flooded infinitely).
     - CapacityBucketItem.use: implement multi-capacity fluid/powder-snow pickup & empty
       via OalgoFaSlice03Helper.useBucket instead of unconditionally returning FAIL.
     - ItemEntityMixin.forbiddenArcanus_hurtServer:
       return instance.isInvulnerableToBase(damageSource) || (damageSource.is(IS_EXPLOSION) &&
       getItem().is(EXPLOSION_RESISTANT)) instead of discarding base invulnerability and
       damage type checks.
     - ClientPayloadHandler.handle(SpawnParticlePayload): guard null minecraft.level and
       restore dropped addParticle(...) call inside the case-1 AUREAL_MOTE burst loop.
     - WandItemModel & WandItemModel$Unbaked: pre-bake base model during Unbaked.bake()
       and replace the static unsynchronized HashMap cache with a WeakHashMap keyed by
       BakingContext + ConcurrentHashMap so models clear cleanly on reload and avoid
       lazy post-bake ModelBakery warnings.

  2. merged-suites-v4/ArsNouveau-Suite-26.4.jar (incl. nested nuggets JiJ)
     - CraftingTerminalScreen.mouseClicked: SDL3 button mapping (0->1 Left, 1->3 Right).
     - ars_nouveau NoShadowTextField.mouseClicked: SDL3 right-click clear (1->3).
     - nuggets JiJ (META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar)
       NoShadowTextField.mouseClicked: SDL3 (0->1 Left cursor, 1->3 Right clear).
     - BaseDocScreen.mouseClicked: SDL3 right-click back (1->3).
     - FavoritedColorButton.mouseReleased: SDL3 right-click delete (1->3).
     - ColorProperty$1$1.mouseReleased: SDL3 right-click clear gradient2 (1->3).
     - DocEntryButton.isValidClickButton: SDL3 right-click custom handler (1->3).
     - SoundProperty.lambda$buildWidgets$5: SDL3 right-click sound preview (1->3).
     - ars_ocultas EventHandler.playerRightClick: move DataComponents.ENTITY_DATA removal
       until after blacklist/deny-list/null checks (prevents losing trapped mobs), and
       clear event.getHand() instead of hardcoded MAIN_HAND for FRAGILE_SOUL_GEM_ITEM.
     - EffectFreeze.extinguishOrFreeze: check isSource() on the Fluids.LAVA -> OBSIDIAN
       branch and keep Fluids.LAVA on the !isSource() -> COBBLESTONE branch (MC 26.4
       unified Fluids to {EMPTY, WATER, LAVA}; Fluids.FLOWING_LAVA no longer exists).

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter(ClassWriter.COMPUTE_MAXS) with
explicit Opcodes.F_NEW frames, CheckClassAdapter, and BasicVerifier. Nested jarjar entries
keep ZIP_STORED compression and deterministic ZIP timestamps.

Usage:
  python -B port/tools/patch_swarm_v25_slice03_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v25_slice03_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v25_slice03_26_4.py --self-test [jar]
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
    atomic_replace,
    find_asm_paths,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_FA_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ForbiddenArcanus-Suite-26.4.jar")
DEFAULT_ARS_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\ArsNouveau-Suite-26.4.jar")
NUGGETS_JIJ = "META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar"
FA_HELPER_ENTRY = "com/stal111/forbidden_arcanus/OalgoFaSlice03Helper.class"
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

FA_HELPER_JAVA = r"""
package com.stal111.forbidden_arcanus;

import com.stal111.forbidden_arcanus.common.item.bucket.CapacityBucket;
import com.stal111.forbidden_arcanus.common.item.bucket.CapacityBucketItem;
import com.stal111.forbidden_arcanus.common.item.wand.WandMaterial;
import com.stal111.forbidden_arcanus.client.renderer.item.WandItemModel;
import com.stal111.forbidden_arcanus.core.init.ModDataComponents;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.advancements.triggers.CriteriaTriggers;
import net.minecraft.client.renderer.block.dispatch.BlockModelRotation;
import net.minecraft.client.renderer.item.CompositeModel;
import net.minecraft.client.renderer.item.CuboidItemModelWrapper;
import net.minecraft.client.renderer.item.ItemModel;
import net.minecraft.client.renderer.item.ItemModel.BakingContext;
import net.minecraft.client.renderer.item.ModelRenderProperties;
import net.minecraft.client.resources.model.ModelBaker;
import net.minecraft.client.resources.model.ModelDebugName;
import net.minecraft.client.resources.model.ResolvedModel;
import net.minecraft.client.resources.model.cuboid.ItemModelGenerator.ItemLayerKey;
import net.minecraft.client.resources.model.geometry.QuadCollection;
import net.minecraft.client.resources.model.sprite.Material;
import net.minecraft.client.resources.model.sprite.TextureSlots;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.BucketPickup;
import net.minecraft.world.level.block.LiquidBlockContainer;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.gameevent.GameEvent;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult.Type;
import org.joml.Matrix4fc;

public final class OalgoFaSlice03Helper {
    private static final ModelDebugName WAND_DEBUG_NAME = () -> "WandModel";
    private static final Map<BakingContext, Map<WandCacheKey, ItemModel>> WAND_MODELS = new WeakHashMap<>();

    private record WandCacheKey(Identifier base, WandMaterial pommel, WandMaterial transition) {}

    private OalgoFaSlice03Helper() {}

    public static ItemStack setFullness(CapacityBucket bucket, ItemStack stack, int fullness) {
        if (fullness <= 0) {
            return bucket.getEmptyBucket().getDefaultInstance();
        }
        int capacity = bucket.getCapacity(stack);
        int clamped = capacity > 0 ? Math.min(fullness, capacity) : fullness;
        stack.set(ModDataComponents.STORED_FLUID_AMOUNT.get(), clamped);
        return stack;
    }

    public static InteractionResult useBucket(
            CapacityBucketItem item,
            Level level,
            Player player,
            InteractionHand hand,
            BlockHitResult hit
    ) {
        if (hit == null || hit.getType() != Type.BLOCK) {
            return InteractionResult.PASS;
        }
        ItemStack stack = player.getItemInHand(hand);
        BlockPos pos = hit.getBlockPos();
        Direction face = hit.getDirection();
        BlockPos placePos = pos.relative(face);
        if (!level.mayInteract(player, pos) || !player.mayUseItemAt(placePos, face, stack)) {
            return InteractionResult.FAIL;
        }

        Fluid heldFluid = item.getFluid();
        BlockState state = level.getBlockState(pos);
        Block block = state.getBlock();

        if (heldFluid == Fluids.EMPTY) {
            if (block instanceof BucketPickup pickup) {
                FluidState fluidState = level.getFluidState(pos);
                Item filledItem = null;
                if (state.is(Blocks.POWDER_SNOW)) {
                    filledItem = item.getFamily().powderSnowBucket().get();
                } else if (fluidState.isSource()) {
                    filledItem = item.getFilledBucket(fluidState.getType());
                }
                if (filledItem != null && filledItem != item.getEmptyBucket()) {
                    ItemStack picked = pickup.pickupBlock(player, level, pos, state);
                    if (!picked.isEmpty()) {
                        pickup.getPickupSound(state).ifPresent(sound -> player.playSound(sound, 1.0F, 1.0F));
                        level.gameEvent(player, GameEvent.FLUID_PICKUP, pos);
                        ItemStack filled = new ItemStack(filledItem);
                        if (player instanceof ServerPlayer serverPlayer) {
                            CriteriaTriggers.FILLED_BUCKET.trigger(serverPlayer, filled);
                        }
                        return InteractionResult.SUCCESS.heldItemTransformedTo(
                                ItemUtils.createFilledResult(stack, player, filled)
                        );
                    }
                }
            }
            return InteractionResult.PASS;
        }

        FluidState hitFluidState = level.getFluidState(pos);
        if (!item.isFull(stack) && hitFluidState.isSource() && hitFluidState.getType() == heldFluid && block instanceof BucketPickup pickup) {
            ItemStack picked = pickup.pickupBlock(player, level, pos, state);
            if (!picked.isEmpty()) {
                pickup.getPickupSound(state).ifPresent(sound -> player.playSound(sound, 1.0F, 1.0F));
                level.gameEvent(player, GameEvent.FLUID_PICKUP, pos);
                if (player instanceof ServerPlayer serverPlayer) {
                    CriteriaTriggers.FILLED_BUCKET.trigger(serverPlayer, stack);
                }
                ItemStack updated = player.hasInfiniteMaterials() ? stack : item.setFullness(stack.copy(), item.getFullness(stack) + 1);
                return InteractionResult.SUCCESS.heldItemTransformedTo(updated);
            }
        }

        BlockPos targetPos = (block instanceof LiquidBlockContainer lbc
                && lbc.canPlaceLiquid(player, level, pos, state, heldFluid.defaultFluidState()))
                ? pos
                : placePos;
        if (item.emptyContents(player, level, targetPos, hit, stack)) {
            level.gameEvent(player, GameEvent.FLUID_PLACE, targetPos);
            if (player instanceof ServerPlayer serverPlayer) {
                CriteriaTriggers.PLACED_BLOCK.trigger(serverPlayer, targetPos, stack);
            }
            ItemStack updated = player.hasInfiniteMaterials() ? stack : item.setFullness(stack.copy(), item.getFullness(stack) - 1);
            return InteractionResult.SUCCESS.heldItemTransformedTo(updated);
        }
        return InteractionResult.FAIL;
    }

    public static void prebakeWandBase(Identifier base, BakingContext context, Matrix4fc transformation) {
        if (base == null || context == null) {
            return;
        }
        WandCacheKey key = new WandCacheKey(base, null, null);
        Map<WandCacheKey, ItemModel> perContext = getWandCache(context);
        perContext.computeIfAbsent(key, k -> buildWandModel(context, transformation, k));
    }

    public static ItemModel resolveWandModel(WandItemModel self, Holder<WandMaterial> pommelHolder, Holder<WandMaterial> transitionHolder) {
        BakingContext context = self.bakingContext();
        WandMaterial pommel = pommelHolder != null ? pommelHolder.value() : null;
        WandMaterial transition = transitionHolder != null ? transitionHolder.value() : null;
        WandCacheKey key = new WandCacheKey(self.base(), pommel, transition);
        Map<WandCacheKey, ItemModel> perContext = getWandCache(context);
        return perContext.computeIfAbsent(key, k -> buildWandModel(context, self.transformation(), k));
    }

    private static Map<WandCacheKey, ItemModel> getWandCache(BakingContext context) {
        synchronized (WAND_MODELS) {
            return WAND_MODELS.computeIfAbsent(context, ignored -> new ConcurrentHashMap<>());
        }
    }

    private static ItemModel buildWandModel(BakingContext context, Matrix4fc transformation, WandCacheKey key) {
        List<ItemModel> models = new ArrayList<>();
        ModelBaker baker = context.blockModelBaker();
        ResolvedModel resolved = baker.getModel(key.base());
        TextureSlots slots = resolved.getTopTextureSlots();
        QuadCollection quads = resolved.bakeTopGeometry(slots, baker, BlockModelRotation.IDENTITY);
        ModelRenderProperties props = ModelRenderProperties.fromResolvedModel(baker, resolved, slots);
        models.add(new CuboidItemModelWrapper(List.of(), quads, props, transformation));
        if (key.pommel() != null) {
            models.add(buildWandLayer(baker, key.pommel().texture(), props, transformation));
        }
        if (key.transition() != null) {
            models.add(buildWandLayer(baker, key.transition().texture(), props, transformation));
        }
        return new CompositeModel(models);
    }

    private static ItemModel buildWandLayer(ModelBaker baker, Identifier texture, ModelRenderProperties props, Matrix4fc transformation) {
        Material.Baked sprite = baker.materials().get(new Material(texture), WAND_DEBUG_NAME);
        QuadCollection quads = new ItemLayerKey(sprite, BlockModelRotation.IDENTITY, 0).compute(baker);
        return new CuboidItemModelWrapper(List.of(), quads, props, transformation);
    }
}
"""

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice03 {
    static final String FA_HELPER = "com/stal111/forbidden_arcanus/OalgoFaSlice03Helper";
    static final String CAP_BUCKET = "com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucket";
    static final String CAP_BUCKET_ITEM = "com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucketItem";
    static final String ITEM_ENTITY_MIXIN = "com/stal111/forbidden_arcanus/core/mixin/ItemEntityMixin";
    static final String CLIENT_PAYLOAD = "com/stal111/forbidden_arcanus/client/ClientPayloadHandler";
    static final String WAND_MODEL = "com/stal111/forbidden_arcanus/client/renderer/item/WandItemModel";
    static final String WAND_UNBAKED = "com/stal111/forbidden_arcanus/client/renderer/item/WandItemModel$Unbaked";

    static final String ARS_TERM_SCREEN = "com/hollingsworth/arsnouveau/client/container/CraftingTerminalScreen";
    static final String ARS_TEXT_FIELD = "com/hollingsworth/arsnouveau/client/gui/NoShadowTextField";
    static final String NUG_TEXT_FIELD = "com/hollingsworth/nuggets/client/gui/NoShadowTextField";
    static final String ARS_BASE_DOC = "com/hollingsworth/arsnouveau/client/gui/documentation/BaseDocScreen";
    static final String ARS_FAV_COLOR = "com/hollingsworth/arsnouveau/client/gui/buttons/FavoritedColorButton";
    static final String ARS_GRAD2 = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ColorProperty$1$1";
    static final String ARS_DOC_BTN = "com/hollingsworth/arsnouveau/client/gui/documentation/DocEntryButton";
    static final String ARS_SOUND_PROP = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/SoundProperty";
    static final String OCULTAS_EVENTS = "com/mystchonky/arsocultas/content/EventHandler";
    static final String ARS_FREEZE = "com/hollingsworth/arsnouveau/common/spell/effect/EffectFreeze";

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String family = args[1]; // fa | ars | nug
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        boolean checkOnly = mode.equals("check");

        int pending = 0;
        int already = 0;
        String[] targets = switch (family) {
            case "fa" -> new String[]{CAP_BUCKET, CAP_BUCKET_ITEM, ITEM_ENTITY_MIXIN, CLIENT_PAYLOAD, WAND_MODEL, WAND_UNBAKED};
            case "ars" -> new String[]{ARS_TERM_SCREEN, ARS_TEXT_FIELD, ARS_BASE_DOC, ARS_FAV_COLOR, ARS_GRAD2, ARS_DOC_BTN, ARS_SOUND_PROP, OCULTAS_EVENTS, ARS_FREEZE};
            case "nug" -> new String[]{NUG_TEXT_FIELD};
            default -> throw new IllegalArgumentException("Unknown family: " + family);
        };

        for (String cls : targets) {
            Path p = inDir.resolve(cls + ".class");
            byte[] orig = Files.readAllBytes(p);
            ClassNode cn = readClass(orig);
            int st = switch (cls) {
                case CAP_BUCKET -> patchCapacityBucket(cn, checkOnly);
                case CAP_BUCKET_ITEM -> patchCapacityBucketItem(cn, checkOnly);
                case ITEM_ENTITY_MIXIN -> patchItemEntityMixin(cn, checkOnly);
                case CLIENT_PAYLOAD -> patchClientPayload(cn, checkOnly);
                case WAND_MODEL -> patchWandModel(cn, checkOnly);
                case WAND_UNBAKED -> patchWandUnbaked(cn, checkOnly);
                case ARS_TERM_SCREEN -> patchCraftingTerminalScreen(cn, checkOnly);
                case ARS_TEXT_FIELD -> patchSingleButtonCmp(cn, "mouseClicked",
                    "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z",
                    "net/minecraft/client/input/MouseButtonEvent", "button", "()I",
                    Opcodes.ICONST_1, Opcodes.ICONST_3, Opcodes.IF_ICMPNE, checkOnly);
                case NUG_TEXT_FIELD -> patchNuggetsTextField(cn, checkOnly);
                case ARS_BASE_DOC -> patchSingleButtonCmp(cn, "mouseClicked",
                    "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z",
                    "net/minecraft/client/input/MouseButtonEvent", "button", "()I",
                    Opcodes.ICONST_1, Opcodes.ICONST_3, Opcodes.IF_ICMPNE, checkOnly);
                case ARS_FAV_COLOR -> patchSingleButtonCmp(cn, "mouseReleased",
                    "(Lnet/minecraft/client/input/MouseButtonEvent;)Z",
                    "net/minecraft/client/input/MouseButtonEvent", "button", "()I",
                    Opcodes.ICONST_1, Opcodes.ICONST_3, Opcodes.IF_ICMPNE, checkOnly);
                case ARS_GRAD2 -> patchSingleButtonCmp(cn, "mouseReleased",
                    "(Lnet/minecraft/client/input/MouseButtonEvent;)Z",
                    "net/minecraft/client/input/MouseButtonEvent", "button", "()I",
                    Opcodes.ICONST_1, Opcodes.ICONST_3, Opcodes.IF_ICMPNE, checkOnly);
                case ARS_DOC_BTN -> patchSingleButtonCmp(cn, "isValidClickButton",
                    "(Lnet/minecraft/client/input/MouseButtonInfo;)Z",
                    "net/minecraft/client/input/MouseButtonInfo", "button", "()I",
                    Opcodes.ICONST_1, Opcodes.ICONST_3, Opcodes.IF_ICMPNE, checkOnly);
                case ARS_SOUND_PROP -> patchSingleButtonCmp(cn, "lambda$buildWidgets$5",
                    "(Lcom/hollingsworth/arsnouveau/client/gui/documentation/DocEntryButton;Lcom/hollingsworth/arsnouveau/api/sound/SpellSound;Ljava/lang/Double;Ljava/lang/Double;Ljava/lang/Integer;)Ljava/lang/Boolean;",
                    "java/lang/Integer", "intValue", "()I",
                    Opcodes.ICONST_1, Opcodes.ICONST_3, Opcodes.IF_ICMPNE, checkOnly);
                case OCULTAS_EVENTS -> patchOcultasEvents(cn, checkOnly);
                case ARS_FREEZE -> patchEffectFreeze(cn, checkOnly);
                default -> throw new IllegalStateException("Unhandled class: " + cls);
            };
            if (st == 0) {
                already++;
            } else {
                pending++;
                if (!checkOnly) {
                    byte[] out = writeAndVerify(cn);
                    Path dst = outDir.resolve(cls + ".class");
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }
        System.out.println("FAMILY=" + family + " MODE=" + mode + " PENDING=" + pending + " ALREADY=" + already);
        if (checkOnly && pending > 0) {
            System.exit(1);
        }
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode chk = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(chk, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode x = n.getNext();
        while (x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) {
            x = x.getNext();
        }
        return x;
    }

    static boolean hasCall(MethodNode mn, String owner, String name) {
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) return true;
        }
        return false;
    }

    static void require(boolean cond, String msg) {
        if (!cond) throw new IllegalStateException(msg);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    // --- FA 1: CapacityBucket.setFullness ---
    static int patchCapacityBucket(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "setFullness", "(Lnet/minecraft/world/item/ItemStack;I)Lnet/minecraft/world/item/ItemStack;");
        require(mn != null, "Missing CapacityBucket.setFullness");
        if (hasCall(mn, FA_HELPER, "setFullness")) return 0;
        if (checkOnly) return 1;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FA_HELPER, "setFullness",
            "(L" + CAP_BUCKET + ";Lnet/minecraft/world/item/ItemStack;I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
        return 1;
    }

    // --- FA 2: CapacityBucketItem.inventoryTick + use ---
    static int patchCapacityBucketItem(ClassNode cn, boolean checkOnly) {
        MethodNode tick = findMethod(cn, "inventoryTick",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        MethodNode use = findMethod(cn, "use",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        require(tick != null && use != null, "Missing CapacityBucketItem methods");
        boolean tickDone = !hasCall(tick, "net/minecraft/server/level/ServerLevel", "setBlockAndUpdate");
        boolean useDone = hasCall(use, FA_HELPER, "useBucket");
        if (tickDone && useDone) return 0;
        if (checkOnly) return 1;
        if (!tickDone) {
            tick.tryCatchBlocks.clear();
            tick.localVariables = null;
            InsnList il = new InsnList();
            il.add(new InsnNode(Opcodes.RETURN));
            tick.instructions = il;
        }
        if (!useDone) {
            use.tryCatchBlocks.clear();
            use.localVariables = null;
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/ClipContext$Fluid", "SOURCE_ONLY", "Lnet/minecraft/world/level/ClipContext$Fluid;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/Item", "getPlayerPOVHitResult",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/ClipContext$Fluid;)Lnet/minecraft/world/phys/BlockHitResult;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FA_HELPER, "useBucket",
                "(L" + CAP_BUCKET_ITEM + ";Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            use.instructions = il;
        }
        return 1;
    }

    // --- FA 3: ItemEntityMixin.forbiddenArcanus_hurtServer ---
    static int patchItemEntityMixin(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "forbiddenArcanus_hurtServer",
            "(Lnet/minecraft/world/entity/item/ItemEntity;Lnet/minecraft/world/damagesource/DamageSource;)Z");
        require(mn != null, "Missing ItemEntityMixin.forbiddenArcanus_hurtServer");
        // The method is declared in Entity. Mixin looks for a @Shadow only in ItemEntity itself, so a shadow stops the
        // game at the start. The first version of this patch added one: remove it from jars that already have it.
        MethodNode shadow = findMethod(cn, "isInvulnerableToBase", "(Lnet/minecraft/world/damagesource/DamageSource;)Z");
        if (shadow == null && hasCall(mn, "net/minecraft/world/entity/item/ItemEntity", "isInvulnerableToBase")) return 0;
        if (checkOnly) return 1;
        if (shadow != null) cn.methods.remove(shadow);
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lCheckExp = new LabelNode();
        LabelNode lFalse = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "isInvulnerableToBase",
            "(Lnet/minecraft/world/damagesource/DamageSource;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckExp));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCheckExp);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/item/ItemEntity", "net/minecraft/world/damagesource/DamageSource"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/DamageTypeTags", "IS_EXPLOSION", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/damagesource/DamageSource", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/stal111/forbidden_arcanus/util/ModTags$Items", "EXPLOSION_RESISTANT", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/item/ItemEntity", "net/minecraft/world/damagesource/DamageSource"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions = il;
        return 1;
    }

    // --- FA 4: ClientPayloadHandler.handle(SpawnParticlePayload) ---
    static int patchClientPayload(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "handle",
            "(Lcom/stal111/forbidden_arcanus/common/network/clientbound/SpawnParticlePayload;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        require(mn != null, "Missing ClientPayloadHandler.handle(SpawnParticlePayload)");
        int addParticleCalls = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/client/multiplayer/ClientLevel") && m.name.equals("addParticle")) {
                addParticleCalls++;
            }
        }
        // Original has 2 addParticle calls (8x splash item + 1x spell explosion); patched has 3 (+100x AUREAL_MOTE)
        AbstractInsnNode first = mn.instructions.getFirst();
        while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode || first instanceof FrameNode)) {
            first = first.getNext();
        }
        boolean hasNullGuard = false;
        if (first instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
            AbstractInsnNode g1 = nextReal(v);
            AbstractInsnNode g2 = g1 != null ? nextReal(g1) : null;
            AbstractInsnNode j = g2 != null ? nextReal(g2) : null;
            if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                hasNullGuard = true;
            }
        }
        if (addParticleCalls >= 3 && hasNullGuard) return 0;
        if (checkOnly) return 1;

        if (!hasNullGuard) {
            LabelNode ok = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(ok);
            guard.add(fNew(new Object[]{
                cn.name,
                "com/stal111/forbidden_arcanus/common/network/clientbound/SpawnParticlePayload",
                "net/neoforged/neoforge/network/handling/IPayloadContext"
            }, new Object[]{}));
            mn.instructions.insertBefore(mn.instructions.getFirst(), guard);
        }

        if (addParticleCalls < 3) {
            AbstractInsnNode target = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof IincInsnNode ii && ii.var == 12 && ii.incr == 1) {
                    target = n;
                    break;
                }
            }
            require(target != null, "ClientPayloadHandler AUREAL_MOTE loop iinc 12 not found");
            InsnList addP = new InsnList();
            addP.add(new VarInsnNode(Opcodes.ALOAD, 0));
            addP.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minecraft", "Lnet/minecraft/client/Minecraft;"));
            addP.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            addP.add(new VarInsnNode(Opcodes.ALOAD, 11)); // particleoptions
            addP.add(new VarInsnNode(Opcodes.DLOAD, 5));  // x
            addP.add(new VarInsnNode(Opcodes.DLOAD, 7));  // y
            addP.add(new VarInsnNode(Opcodes.DLOAD, 9));  // z
            addP.add(new VarInsnNode(Opcodes.DLOAD, 17)); // xSpeed
            addP.add(new VarInsnNode(Opcodes.DLOAD, 19)); // ySpeed
            addP.add(new VarInsnNode(Opcodes.DLOAD, 21)); // zSpeed
            addP.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "addParticle",
                "(Lnet/minecraft/core/particles/ParticleOptions;DDDDDD)V", false));
            mn.instructions.insertBefore(target, addP);
        }
        return 1;
    }

    // --- FA 5: WandItemModel.update ---
    static int patchWandModel(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "update",
            "(Lnet/minecraft/client/renderer/item/ItemStackRenderState;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/renderer/item/ItemModelResolver;Lnet/minecraft/world/item/ItemDisplayContext;Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/world/entity/ItemOwner;I)V");
        require(mn != null, "Missing WandItemModel.update");
        if (hasCall(mn, FA_HELPER, "resolveWandModel")) return 0;
        if (checkOnly) return 1;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/stal111/forbidden_arcanus/core/init/ModDataComponents", "POMMEL_MATERIAL",
            "Lnet/valhelsia/valhelsia_core/api/common/registry/RegistryEntry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get",
            "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/stal111/forbidden_arcanus/core/init/ModDataComponents", "TRANSITION_MATERIAL",
            "Lnet/valhelsia/valhelsia_core/api/common/registry/RegistryEntry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get",
            "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FA_HELPER, "resolveWandModel",
            "(L" + WAND_MODEL + ";Lnet/minecraft/core/Holder;Lnet/minecraft/core/Holder;)Lnet/minecraft/client/renderer/item/ItemModel;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/renderer/item/ItemModel", "update",
            "(Lnet/minecraft/client/renderer/item/ItemStackRenderState;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/renderer/item/ItemModelResolver;Lnet/minecraft/world/item/ItemDisplayContext;Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/world/entity/ItemOwner;I)V", true));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
        return 1;
    }

    // --- FA 6: WandItemModel$Unbaked.bake ---
    static int patchWandUnbaked(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "bake",
            "(Lnet/minecraft/client/renderer/item/ItemModel$BakingContext;Lorg/joml/Matrix4fc;)Lnet/minecraft/client/renderer/item/ItemModel;");
        require(mn != null, "Missing WandItemModel$Unbaked.bake");
        if (hasCall(mn, FA_HELPER, "prebakeWandBase")) return 0;
        if (checkOnly) return 1;
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, WAND_UNBAKED, "base", "Lnet/minecraft/resources/Identifier;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FA_HELPER, "prebakeWandBase",
            "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/client/renderer/item/ItemModel$BakingContext;Lorg/joml/Matrix4fc;)V", false));
        mn.instructions.insertBefore(mn.instructions.getFirst(), pre);
        return 1;
    }

    // --- ARS 1: CraftingTerminalScreen.mouseClicked (SDL3 0->1, 1->3) ---
    static int patchCraftingTerminalScreen(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        require(mn != null, "Missing CraftingTerminalScreen.mouseClicked");
        int seenIfne0 = 0, seen1 = 0, seen3 = 0;
        List<InsnNode> to3 = new ArrayList<>();
        List<JumpInsnNode> ifneTo1 = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 3) {
                AbstractInsnNode c = nextReal(v);
                if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    seenIfne0++;
                    ifneTo1.add(ji);
                } else if (c instanceof InsnNode ci) {
                    AbstractInsnNode j = nextReal(ci);
                    if (j instanceof JumpInsnNode ji
                            && (ji.getOpcode() == Opcodes.IF_ICMPNE || ji.getOpcode() == Opcodes.IF_ICMPEQ)) {
                        if (ci.getOpcode() == Opcodes.ICONST_1) { seen1++; to3.add(ci); }
                        else if (ci.getOpcode() == Opcodes.ICONST_3) { seen3++; }
                    }
                }
            }
        }
        // After patching: 0 IFNE, 2 ICONST_1 (left click), 2 ICONST_3 (right click)
        if (seenIfne0 == 0 && seen1 == 2 && seen3 == 2) return 0;
        require(seenIfne0 == 2 && seen1 == 2 && seen3 == 0,
            "Unexpected CraftingTerminalScreen button pattern: ifne0=" + seenIfne0 + " 1=" + seen1 + " 3=" + seen3);
        if (checkOnly) return 1;
        for (InsnNode ci : to3) mn.instructions.set(ci, new InsnNode(Opcodes.ICONST_3));
        for (JumpInsnNode ji : ifneTo1) {
            InsnList repl = new InsnList();
            repl.add(new InsnNode(Opcodes.ICONST_1));
            repl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, ji.label));
            mn.instructions.insertBefore(ji, repl);
            mn.instructions.remove(ji);
        }
        return 1;
    }

    // --- ARS helper: single button().compare(oldConst, newConst) ---
    static int patchSingleButtonCmp(ClassNode cn, String mName, String mDesc,
                                    String callOwner, String callName, String callDesc,
                                    int oldConst, int newConst, int jumpOp, boolean checkOnly) {
        MethodNode mn = findMethod(cn, mName, mDesc);
        require(mn != null, "Missing " + cn.name + "#" + mName + mDesc);
        int oldHits = 0, newHits = 0;
        InsnNode target = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(callOwner) && m.name.equals(callName) && m.desc.equals(callDesc)) {
                AbstractInsnNode c = nextReal(m);
                AbstractInsnNode j = c != null ? nextReal(c) : null;
                if (c instanceof InsnNode ci && j instanceof JumpInsnNode ji && ji.getOpcode() == jumpOp) {
                    if (ci.getOpcode() == oldConst) { oldHits++; target = ci; }
                    else if (ci.getOpcode() == newConst) { newHits++; }
                }
            }
        }
        if (oldHits == 0 && newHits == 1) return 0;
        require(oldHits == 1 && newHits == 0,
            "Unexpected button cmp in " + cn.name + "#" + mName + ": old=" + oldHits + " new=" + newHits);
        if (checkOnly) return 1;
        mn.instructions.set(target, new InsnNode(newConst));
        return 1;
    }

    // --- NUG: nuggets NoShadowTextField.mouseClicked (mouseButton var 7: 0->1, 1->3) ---
    static int patchNuggetsTextField(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        require(mn != null, "Missing nuggets NoShadowTextField.mouseClicked");
        int seenIfne0 = 0, seenCmp1 = 0, seenCmp3 = 0, seenCmp1Left = 0;
        JumpInsnNode ifne0 = null;
        InsnNode node1To3 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 7) {
                AbstractInsnNode c = nextReal(v);
                if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    seenIfne0++;
                    ifne0 = ji;
                } else if (c instanceof InsnNode ci) {
                    AbstractInsnNode j = nextReal(ci);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                        if (ci.getOpcode() == Opcodes.ICONST_1) { seenCmp1++; node1To3 = ci; }
                        else if (ci.getOpcode() == Opcodes.ICONST_3) { seenCmp3++; }
                    }
                }
            }
        }
        // Check idempotency: after patching, there are 0 IFNE, 1 ICONST_1 (left click), 1 ICONST_3 (right click)
        if (seenIfne0 == 0 && seenCmp1 == 1 && seenCmp3 == 1) return 0;
        require(seenIfne0 == 1 && seenCmp1 == 1 && seenCmp3 == 0,
            "Unexpected nuggets NoShadowTextField button pattern: ifne0=" + seenIfne0 + " cmp1=" + seenCmp1 + " cmp3=" + seenCmp3);
        if (checkOnly) return 1;
        mn.instructions.set(node1To3, new InsnNode(Opcodes.ICONST_3));
        InsnList repl0 = new InsnList();
        repl0.add(new InsnNode(Opcodes.ICONST_1));
        repl0.add(new JumpInsnNode(Opcodes.IF_ICMPNE, ifne0.label));
        mn.instructions.insertBefore(ifne0, repl0);
        mn.instructions.remove(ifne0);
        return 1;
    }

    // --- ARS_OCULTAS: EventHandler.playerRightClick ---
    static int patchOcultasEvents(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "playerRightClick",
            "(Lnet/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickBlock;)V");
        require(mn != null, "Missing EventHandler.playerRightClick");

        // Find stack.remove(DataComponents.ENTITY_DATA)
        AbstractInsnNode remStart = null, remEnd = null;
        AbstractInsnNode loadIntoCall = null;
        AbstractInsnNode mainHandField = null;
        boolean hasGetHand = hasCall(mn, "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickBlock", "getHand");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/ItemStack") && m.name.equals("remove")) {
                AbstractInsnNode p1 = n.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                if (p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2
                        && p1 instanceof FieldInsnNode f && f.name.equals("ENTITY_DATA")) {
                    remStart = p2;
                    remEnd = nextReal(n); // POP
                }
            }
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/component/TypedEntityData") && m.name.equals("loadInto")) {
                loadIntoCall = n;
            }
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                    && f.owner.equals("net/minecraft/world/InteractionHand") && f.name.equals("MAIN_HAND")) {
                mainHandField = f;
            }
        }
        require(remStart != null && remEnd != null && loadIntoCall != null, "EventHandler anchors missing");
        boolean removeAfterLoad = false;
        for (AbstractInsnNode n = loadIntoCall.getNext(); n != null; n = n.getNext()) {
            if (n == remStart) { removeAfterLoad = true; break; }
        }
        if (removeAfterLoad && mainHandField == null && hasGetHand) return 0;
        if (checkOnly) return 1;

        if (!removeAfterLoad) {
            // Remove the premature 4-insn sequence: aload_2; getstatic ENTITY_DATA; invokevirtual remove; pop
            AbstractInsnNode n1 = remStart.getNext();
            AbstractInsnNode n2 = n1.getNext();
            AbstractInsnNode n3 = n2.getNext();
            mn.instructions.remove(remStart);
            mn.instructions.remove(n1);
            mn.instructions.remove(n2);
            mn.instructions.remove(n3);

            // Insert right after entityData.loadInto(entity) (after all blacklist/deny-list/null checks)
            InsnList delayed = new InsnList();
            delayed.add(new VarInsnNode(Opcodes.ALOAD, 2));
            delayed.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "ENTITY_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            delayed.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "remove", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
            delayed.add(new InsnNode(Opcodes.POP));
            mn.instructions.insert(loadIntoCall, delayed);
        }
        if (mainHandField != null) {
            InsnList hand = new InsnList();
            hand.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hand.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickBlock",
                "getHand", "()Lnet/minecraft/world/InteractionHand;", false));
            mn.instructions.insertBefore(mainHandField, hand);
            mn.instructions.remove(mainHandField);
        }
        return 1;
    }

    // --- ARS: EffectFreeze.extinguishOrFreeze ---
    static int patchEffectFreeze(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "extinguishOrFreeze",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lcom/hollingsworth/arsnouveau/api/spell/SpellStats;)Lnet/minecraft/core/BlockPos;");
        require(mn != null, "Missing EffectFreeze.extinguishOrFreeze");
        int lavaFields = 0, isSourceCalls = 0;
        FieldInsnNode firstLava = null;
        List<FieldInsnNode> flowingLavaNodes = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                    && f.owner.equals("net/minecraft/world/level/material/Fluids")) {
                if (f.name.equals("LAVA")) {
                    lavaFields++;
                    if (firstLava == null) firstLava = f;
                } else if (f.name.equals("FLOWING_LAVA")) {
                    flowingLavaNodes.add(f);
                }
            } else if (n instanceof MethodInsnNode m
                    && m.owner.equals("net/minecraft/world/level/material/FluidState")
                    && m.name.equals("isSource") && m.desc.equals("()Z")) {
                isSourceCalls++;
            }
        }
        int totalLava = lavaFields + flowingLavaNodes.size();
        if (flowingLavaNodes.isEmpty() && lavaFields == 2 && isSourceCalls == 2) return 0;
        require(totalLava == 2 && firstLava != null && (isSourceCalls == 1 || isSourceCalls == 2),
            "Unexpected EffectFreeze LAVA state: lava=" + lavaFields + " flowing=" + flowingLavaNodes.size() + " isSource=" + isSourceCalls);
        if (checkOnly) return 1;

        // Upgrade any prior v25 Fluids.FLOWING_LAVA back to MC 26.4 Fluids.LAVA (unified fluid)
        for (FieldInsnNode fn : flowingLavaNodes) {
            fn.name = "LAVA";
        }
        // First branch: ensure aboveFluidstate.isSource() check is present after if_acmpne
        if (isSourceCalls == 1) {
            JumpInsnNode firstJump = (JumpInsnNode) nextReal(firstLava);
            require(firstJump != null && firstJump.getOpcode() == Opcodes.IF_ACMPNE,
                "EffectFreeze first branch jump missing");
            InsnList srcCheck = new InsnList();
            srcCheck.add(new VarInsnNode(Opcodes.ALOAD, 6));
            srcCheck.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "isSource", "()Z", false));
            srcCheck.add(new JumpInsnNode(Opcodes.IFEQ, firstJump.label));
            mn.instructions.insert(firstJump, srcCheck);
        }
        return 1;
    }
}
"""


def find_mc_and_libs() -> tuple[Path, list[Path]]:
    mc_candidates = [
        Path(os.environ["MC_26_4_JAR"]) if os.environ.get("MC_26_4_JAR") else None,
        Path(r"C:\oalgocraft\_build\gpucraft-repo\port\mods-src\gpucraft\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
        Path(r"C:\oalgocraft\_build\port-src\aces-spell-utils\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
    ]
    mc_jar = next((p for p in mc_candidates if p and p.is_file()), None)
    if mc_jar is None:
        raise FileNotFoundError("Could not locate minecraft-patched-26.4.0.32-beta-merged.jar")

    lib_roots = [
        Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries"),
        Path.home() / "Documents" / "OalgoCraft Server" / "libraries",
    ]
    lib_root = next((p for p in lib_roots if p.is_dir()), None)
    if lib_root is None:
        raise FileNotFoundError("Could not locate NeoForge 26.4 libraries directory")
    libs = sorted(p for p in lib_root.rglob("*.jar") if not p.name.endswith("-sources.jar"))
    return mc_jar, libs


def detect_family(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if "com/stal111/forbidden_arcanus/ForbiddenArcanus.class" in names:
        return "fa"
    if "com/hollingsworth/arsnouveau/ArsNouveau.class" in names and NUGGETS_JIJ in names:
        return "ars"
    raise ValueError(f"Unrecognized JAR for Slice 03 patcher: {jar_path}")


def extract_entries(jar_path: Path, entries: list[str], dst_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for e in entries:
            out = dst_dir / e
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(e))


def patch_nested_nuggets_bytes(raw_bytes: bytes, java_exe: str, asm_cp: str, patcher_dir: Path, work: Path, check_only: bool) -> tuple[bytes | None, bool]:
    nug_in = work / "nug_in"
    nug_out = work / "nug_out"
    nug_in.mkdir(parents=True, exist_ok=True)
    nug_out.mkdir(parents=True, exist_ok=True)
    target = "com/hollingsworth/nuggets/client/gui/NoShadowTextField.class"
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        p = nug_in / target
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(zf.read(target))

    cmd = [java_exe, "-cp", f"{patcher_dir}{os.pathsep}{asm_cp}", "PatchSlice03", "check" if check_only else "apply", "nug", str(nug_in), str(nug_out)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if check_only:
        return None, res.returncode == 0
    if res.returncode != 0:
        raise RuntimeError(f"PatchSlice03 nug failed:\n{res.stdout}\n{res.stderr}")
    patched_cls = nug_out / target
    if not patched_cls.is_file():
        return raw_bytes, False

    rep = {target: patched_cls.read_bytes()}
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if is_signature_entry(info.filename):
                continue
            if info.filename in seen:
                raise ValueError(f"Duplicate entry in nested nuggets jar: {info.filename}")
            seen.add(info.filename)
            data = rep.get(info.filename, zin.read(info.filename))
            out_info = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            out_info.external_attr = info.external_attr
            out_info.internal_attr = info.internal_attr
            out_info.create_system = info.create_system
            out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zout.writestr(out_info, data)
    out_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt nested nuggets jar entry: {bad}")
    return out_bytes, True


def run_patcher(jar_path: Path, check_only: bool) -> int:
    family = detect_family(jar_path)
    javac_exe, java_exe = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="slice03_") as td:
        work = Path(td)
        pdir = work / "patcher"
        pdir.mkdir()
        (pdir / "PatchSlice03.java").write_text(JAVA_PATCHER, encoding="utf-8")
        res = subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, str(pdir / "PatchSlice03.java")], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"javac PatchSlice03 failed:\n{res.stdout}\n{res.stderr}")

        if family == "fa":
            targets = [
                "com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucket.class",
                "com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucketItem.class",
                "com/stal111/forbidden_arcanus/core/mixin/ItemEntityMixin.class",
                "com/stal111/forbidden_arcanus/client/ClientPayloadHandler.class",
                "com/stal111/forbidden_arcanus/client/renderer/item/WandItemModel.class",
                "com/stal111/forbidden_arcanus/client/renderer/item/WandItemModel$Unbaked.class",
            ]
            in_dir = work / "fa_in"
            out_dir = work / "fa_out"
            in_dir.mkdir()
            out_dir.mkdir()
            extract_entries(jar_path, targets, in_dir)
            with zipfile.ZipFile(jar_path, "r") as zf:
                helper_present = FA_HELPER_ENTRY in zf.namelist()
            cmd = [java_exe, "-cp", f"{pdir}{os.pathsep}{asm_cp}", "PatchSlice03", "check" if check_only else "apply", "fa", str(in_dir), str(out_dir)]
            res = subprocess.run(cmd, capture_output=True, text=True)
            print(res.stdout.strip())
            if check_only:
                ok = res.returncode == 0 and helper_present
                if not helper_present:
                    print(f"MISSING_HELPER={FA_HELPER_ENTRY}")
                return 0 if ok else 1
            if res.returncode != 0:
                raise RuntimeError(f"PatchSlice03 fa failed:\n{res.stdout}\n{res.stderr}")

            replacements: dict[str, bytes] = {}
            additions: dict[str, bytes] = {}
            for t in targets:
                p = out_dir / t
                if p.is_file():
                    replacements[t] = p.read_bytes()

            if not helper_present or replacements:
                mc_jar, libs = find_mc_and_libs()
                hdir = work / "helper"
                hdir.mkdir()
                hsrc = hdir / "OalgoFaSlice03Helper.java"
                hsrc.write_text(FA_HELPER_JAVA, encoding="utf-8")
                compile_cp = os.pathsep.join([str(jar_path), str(mc_jar), *[str(l) for l in libs]])
                argfile = hdir / "javac.args"
                argfile.write_text(
                    "\n".join([
                        "--release", "25",
                        "-cp", f'"{compile_cp.replace(os.sep, "/")}"',
                        "-d", f'"{str(hdir).replace(os.sep, "/")}"',
                        f'"{str(hsrc).replace(os.sep, "/")}"',
                    ]),
                    encoding="utf-8",
                )
                cres = subprocess.run([javac_exe, f"@{argfile}"], capture_output=True, text=True)
                if cres.returncode != 0:
                    raise RuntimeError(f"javac OalgoFaSlice03Helper failed:\n{cres.stdout}\n{cres.stderr}")
                pkg_dir = hdir / "com" / "stal111" / "forbidden_arcanus"
                for cls_file in sorted(pkg_dir.glob("OalgoFaSlice03Helper*.class")):
                    entry_name = cls_file.relative_to(hdir).as_posix()
                    if entry_name == FA_HELPER_ENTRY or entry_name.startswith("com/stal111/forbidden_arcanus/OalgoFaSlice03Helper$"):
                        additions[entry_name] = cls_file.read_bytes()

            if not replacements and not any(k not in _zip_names(jar_path) for k in additions):
                return 0
            _rewrite_jar_with_additions(jar_path, replacements, additions)
            return 0

        # family == "ars"
        targets = [
            "com/hollingsworth/arsnouveau/client/container/CraftingTerminalScreen.class",
            "com/hollingsworth/arsnouveau/client/gui/NoShadowTextField.class",
            "com/hollingsworth/arsnouveau/client/gui/documentation/BaseDocScreen.class",
            "com/hollingsworth/arsnouveau/client/gui/buttons/FavoritedColorButton.class",
            "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ColorProperty$1$1.class",
            "com/hollingsworth/arsnouveau/client/gui/documentation/DocEntryButton.class",
            "com/hollingsworth/arsnouveau/api/particle/configurations/properties/SoundProperty.class",
            "com/mystchonky/arsocultas/content/EventHandler.class",
            "com/hollingsworth/arsnouveau/common/spell/effect/EffectFreeze.class",
        ]
        in_dir = work / "ars_in"
        out_dir = work / "ars_out"
        in_dir.mkdir()
        out_dir.mkdir()
        extract_entries(jar_path, targets, in_dir)
        with zipfile.ZipFile(jar_path, "r") as zf:
            nug_raw = zf.read(NUGGETS_JIJ)
        cmd = [java_exe, "-cp", f"{pdir}{os.pathsep}{asm_cp}", "PatchSlice03", "check" if check_only else "apply", "ars", str(in_dir), str(out_dir)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        print(res.stdout.strip())
        if not check_only and res.returncode != 0:
            raise RuntimeError(f"PatchSlice03 ars failed:\n{res.stdout}\n{res.stderr}")
        nug_patched, nug_ok_or_changed = patch_nested_nuggets_bytes(nug_raw, java_exe, asm_cp, pdir, work, check_only)
        if check_only:
            if res.stderr.strip():
                print(res.stderr.strip())
            print(f"NUGGETS_CHECK_OK={nug_ok_or_changed}")
            return 0 if (res.returncode == 0 and nug_ok_or_changed) else 1
        replacements = {}
        for t in targets:
            p = out_dir / t
            if p.is_file():
                replacements[t] = p.read_bytes()
        if nug_ok_or_changed and nug_patched is not None:
            replacements[NUGGETS_JIJ] = nug_patched
        if not replacements:
            return 0
        _rewrite_jar_with_additions(jar_path, replacements, {})
        return 0


def _zip_names(jar_path: Path) -> set[str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        return set(zf.namelist())


def _check_jij_integrity(jar_path: Path) -> tuple[int, list[str]]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:not_stored")
                else:
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nz:
                            nb = nz.testzip()
                            if nb is not None:
                                bad.append(f"{info.filename}:{nb}")
                    except Exception as exc:
                        bad.append(f"{info.filename}:{exc}")
    return dups, bad


def _rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".slice03.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                if info.filename in replacements:
                    data = replacements[info.filename]
                elif info.filename in additions:
                    data = additions[info.filename]
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
            for name in sorted(additions.keys()):
                if name in seen:
                    continue
                out_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, additions[name])
        verify_zip_integrity(tmp_path)
        dups, bad_jij = _check_jij_integrity(tmp_path)
        if dups != 0 or bad_jij:
            raise RuntimeError(f"Output jar invalid: dups={dups} bad_jij={bad_jij}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def self_test(jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory(prefix="slice03_selftest_") as td:
        work = Path(td)
        for jar in jars:
            print(f"=== SELF-TEST {jar.name} ===")
            a = work / f"a_{jar.name}"
            b = work / f"b_{jar.name}"
            shutil.copy2(jar, a)
            shutil.copy2(jar, b)
            neg_rc = run_patcher(a, check_only=True)
            assert run_patcher(a, check_only=False) == 0
            sha1 = sha256_file(a)
            chk_rc = run_patcher(a, check_only=True)
            assert run_patcher(a, check_only=False) == 0
            sha2 = sha256_file(a)
            assert run_patcher(b, check_only=False) == 0
            shab = sha256_file(b)
            verify_zip_integrity(a)
            dups, bad_jij = _check_jij_integrity(a)
            idem = sha1 == sha2 and chk_rc == 0
            det = sha1 == shab
            neg = neg_rc == 1
            print(f"IDEM={idem} DET={det} NEG={neg} testzip=None dups={dups} bad_jij={bad_jij} sha={sha1}")
            if not (idem and det and dups == 0 and not bad_jij):
                return 1
            if not neg:
                print("NOTE: input jar was already patched (NEG requires unpatched baseline)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 3 Slice 03 patcher (ArsNouveau + ForbiddenArcanus)")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", type=Path, help="Check whether jar is already patched (0=patched, 1=unpatched)")
    group.add_argument("--apply", type=Path, help="Apply patch idempotently to jar")
    group.add_argument("--self-test", nargs="?", const="ALL", help="Run IDEM/DET/NEG/ZIP self-test on jar (or both defaults)")
    args = ap.parse_args()
    if args.check is not None:
        return run_patcher(args.check, check_only=True)
    if args.apply is not None:
        return run_patcher(args.apply, check_only=False)
    if args.self_test == "ALL":
        return self_test([DEFAULT_FA_JAR, DEFAULT_ARS_JAR])
    return self_test([Path(args.self_test)])


if __name__ == "__main__":
    raise SystemExit(main())
