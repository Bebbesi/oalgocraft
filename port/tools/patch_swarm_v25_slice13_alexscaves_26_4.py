#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset/shader patcher for AlexsCaves-Suite-26.4.jar (Slice 13 Wave 3).

Fixes proven live warnings, MC 26.4 port bugs, gameplay/logic bugs, security gaps, and missing assets:

Group A — Assets, Models & Shaders:
  1. Adds all 75 missing `assets/alexscaves/items/<name>.json` definitions for every
     `registerBlockAndItemEdible` Candy Cavity block (rendered missing checkerboard in MC 26.4).
  2. Removes orphan dangling `assets/alexscaves/models/item/thornwood_leaves.json` (0 refs, missing parent).
  3. Deduplicates duplicate `"render_type": "cutout_mipped"` key in
     `assets/alexscaves/models/block/thornwood_door_top_left_open.json`.
  4. Strips stale Blockbench `"textures"` block from parent templates
     `assets/alexscaves/models/block/neodymium_node_{1,2}.json` (matching `neodymium_node_0.json`;
     all 4 scarlet/azure child models override keys 1..7 + particle).
  5. Fixes `assets/citadel/shaders/post/blur.fsh` (divides `totalAlpha` by `Radius * 2.0 + 1.0`),
     `assets/citadel/shaders/post/bumpy.fsh` (zero-vector safe normalize avoiding NaN), and
     `assets/citadel/shaders/core/rendertype_rainbow_aura.fsh` (removes duplicate `ColorModulator` multiply).

Group B — Eliminates 2/9 CommonHooks foreign-entity SynchedEntityData warnings:
  6. Emits `com/github/alexthe666/citadel/OalgoCitadelAttachments.class` (OW2 ASM, zero COMPUTE_FRAMES)
     registering syncable NeoForge AttachmentTypes `citadel:citadel_data` (CompoundTag, persisted,
     copyOnDeath) and `alexscaves:fall_block_time` (VAR_INT, ephemeral).
     - Wires `Citadel.<init>` -> `registerCitadel(bus)` and `ACAttachmentRegistry.<clinit>` ->
       `registerFallBlockTime(DEF_REG)`.
     - Migrates `com/github/alexthe666/citadel/mixin/LivingEntityMixin` and
       `com/github/alexmodguy/alexscaves/mixin/FallingBlockEntityMixin` off `SynchedEntityData.defineId`,
       and removes the dead `CITADEL_DATA` / `FALL_BLOCK_TIME` `EntityDataAccessor` fields so Mixin does
       not copy `@MixinMerged` `EntityDataAccessor` fields onto `LivingEntity` / `FallingBlockEntity`
       (which still triggers `CommonHooks.verifyEntityDataAccessorRegistration`).
       (Preserves legacy `"CitadelData"` read migration in `LivingEntityMixin.citadel_readAdditional`).

Group C — Verified P0/P1 Bytecode Fixes (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames, NO COMPUTE_FRAMES):
  7. `citadel/client/gui/EntityLinkButton.extractContents`: fixes double-translated/scaled `enableScissor` -> `(4,4,20,20)`.
  8. `alexscaves/client/gui/SpelunkeryTableScreen.mouseDragged`: flips inverted `if (prev)` -> `if (!prev)`
     and returns true while dragging the magnifying glass.
  9. `alexscaves/server/block/blockentity/NuclearFurnaceBlockEntity$1.set`: adds missing `break`s (RETURN)
     for cases 0..3 so syncing `currentWaste` no longer clobbers all other furnace counters.
 10. `alexscaves/server/inventory/NuclearFurnaceMenu`: fixes `quickMoveStack` slot offsets (4/30/39 -> 5/32/41)
     and guards `getCookScale()` divide-by-zero (`maxCookTime == 0 -> 0.0F`).
 11. `citadel/client/shader/CitadelInternalShaders.<clinit>`: fixes Reverse-Z depth op
     `LESS_THAN_OR_EQUAL` -> `GREATER_THAN_OR_EQUAL`.
 12. `alexscaves/client/render/ACInternalShaders.<clinit>`: sets `EYES_ALPHA_PIPELINE` depthWrite `true` -> `false`.
 13. `citadel/client/shader/PostEffectRegistry`: stops allocating 8 unused full-screen RGBA8+D32_FLOAT
     `TextureTarget`s in `onInitializeOutline` and null-guards `PostEffect.{close,resize}`.
 14. `alexscaves/server/level/structure/piece/AbyssalRuinsStructurePiece.spawnSubmarine`: caps
     `while (!level.isUnobstructed(submarine))` loop (`y < maxY` and `<= 128` iterations).
 15. `alexscaves/server/block/blockentity/AbyssalAltarBlockEntity`: fixes `loadAdditional` `.orElse(null)`,
     `queueItemDrop` empty check, `tick` drop when `lastInteracter == null`, and `getDefaultName`
     `"block.alexsmobs.capsid"` -> `"block.alexscaves.abyssal_altar"`.
 16. `alexscaves/server/block/blockentity/VolcanicCoreBlockEntity`: fixes `spawnBoss` loop typo
     (`i <= -5; j <= -5` -> `i <= 5; j <= 5`) and gates `tick` boss/tephra/shrink to server side.
 17. `alexscaves/server/block/blockentity/GeothermalVentBlockEntity.particleTick`: null-checks `player`.
 18. Default NBT tag fixes:
     - `NuclearSirenBlockEntity.loadAdditional`: `"BombID"` default `0` -> `-1`; moves `GameEvent.SHRIEK` to server.
     - `SirenLightBlockEntity.loadAdditional`: `"Color"` default `0` -> `-1` (green).
     - `BeholderBlockEntity.{loadAdditional,handleUpdateTag}`: `"UsingEntityID"` default `0` -> `-1`.
     - `GobthumperBlockEntity.loadAdditional`: `"SummonedWormID"` default `0` -> `-1`.
     - `GumbeeperEntity.readAdditionalSaveData`: `"Gumballs"` default `0` -> `6`.
 19. `TeslaBulbBlockEntity`: fixes `getExplodeProgress` operator precedence and gates `setBlockAndUpdate(AIR)` to server.
 20. `CopperValveBlockEntity.tick`, `ConfectionOvenBlockEntity.tick`, `EnigmaticEngineBlockEntity.assembleSubmarine`:
     gates block mutations / mob spawning to `!level.isClientSide()`.
 21. `WatcherEntity`: null-checks `possessed` in `onPossessionKeyPacket`; removes unused NPE `targetPos`
     and guards `d0 < 1.0E-5` in `MoveController.tick`.
 22. `TremorzillaEntity`: fixes `hurtEntitiesAround` discarded immutable `AABB.setMinY/setMaxY` and
     fixes `knockbackTarget` copy-paste `this` vs `target` references.
 23. `OceanTrenchStructurePiece.postProcess`: moves `if (flag) replaceBiomes(...)` outside the `for (x < 16)` loop.
 24. `DrainBlock.findHighestWater`: tracks visited `BlockPos` via `HashSet` to eliminate exponential BFS revisits.
 25. `ACWorldData.get` & `CitadelServerData.get`: removes unconditional `setDirty()` on read.
 26. `VoidBeingCloudParticle.remove`: removes `currentlyUsedTextures--` (fixes GPU texture ID collision/UAF).
 27. `CaveBiomeMapWorldWorker.calculateBiomeCenter`: fixes `atY(y -> biomeCorner.getY() + ...)`.
 28. Packet validation & server safety:
     - `BeholderRotateMessage.handle`: null-checks `getCurrentServer()` and `serverLevel`.
     - `PropertiesMessage.handle`: serverbound requires `e == context.player()`.
     - `ArmorKeyMessage.handle`: requires `keyPresser == playerSided`.
     - `PlayerJumpFromMagnetMessage.handle`: requires `entity == player`.
     - `UpdateItemTagMessage.handle`: serverbound requires `holder == playerSided`.
     - `SpelunkeryTableMenu.onMessageFromScreen`: requires `CAVE_TABLET` in slot 0 and `PAPER` in slot 1 for `pass`.
 29. `alexscaves/server/misc/WebHelper.getURLContents`: adds 3000ms connect/read timeouts and fixes
     `WebHelper.class.getClass().getClassLoader()` -> `WebHelper.class.getClassLoader()`.
 30. Fixes all 11 entities (12 sites) with broken `ValueInput` fake-`contains` checks
     (`BeholderEyeEntity`, `CandyCaneHookEntity`, `DinosaurSpiritEntity`, `MeltedCaramelEntity`,
      `SpinningPeppermintEntity`, `SubmarineEntity` x2 + `putDouble`/`getDoubleOr("DamageSustained")`,
      `SugarStaffHexEntity`, `WaveEntity`, `DeepOneBaseEntity`, `GummyBearEntity`, `GumWormEntity`).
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
import zlib
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsCaves-Suite-26.4.jar")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)

MISSING_EDIBLE_ITEMS: tuple[str, ...] = (
    "block_of_chiseled_chocolate",
    "block_of_chocolate",
    "block_of_chocolate_frosting",
    "block_of_frosted_chocolate",
    "block_of_frosting",
    "block_of_polished_chocolate",
    "block_of_vanilla_frosting",
    "cake_layer",
    "candy_cane",
    "candy_cane_block",
    "candy_cane_pole",
    "chiseled_candy_cane_block",
    "chocolate_ice_cream",
    "cookie_block",
    "dough_block",
    "frosted_gingerbread_block",
    "frosted_gingerbread_brick_slab",
    "frosted_gingerbread_brick_stairs",
    "frosted_gingerbread_brick_wall",
    "frosted_gingerbread_bricks",
    "frosted_gingerbread_door",
    "frosted_gingerbread_slab",
    "frosted_gingerbread_stairs",
    "frosted_gingerbread_wall",
    "frostmint",
    "giant_sweetberry",
    "gingerbarrel",
    "gingerbread_block",
    "gingerbread_brick_slab",
    "gingerbread_brick_stairs",
    "gingerbread_brick_wall",
    "gingerbread_bricks",
    "gingerbread_door",
    "gingerbread_slab",
    "gingerbread_stairs",
    "gingerbread_wall",
    "gummy_ring_blue",
    "gummy_ring_green",
    "gummy_ring_pink",
    "gummy_ring_red",
    "gummy_ring_yellow",
    "large_peppermint",
    "licoroot",
    "licoroot_sprout",
    "licoroot_vine",
    "lollipop_bunch",
    "rock_candy_black",
    "rock_candy_blue",
    "rock_candy_brown",
    "rock_candy_cyan",
    "rock_candy_gray",
    "rock_candy_green",
    "rock_candy_light_blue",
    "rock_candy_light_gray",
    "rock_candy_lime",
    "rock_candy_magenta",
    "rock_candy_orange",
    "rock_candy_pink",
    "rock_candy_purple",
    "rock_candy_red",
    "rock_candy_white",
    "rock_candy_yellow",
    "small_peppermint",
    "sprinkles",
    "stripped_candy_cane_block",
    "stripped_candy_cane_pole",
    "sugar_glass",
    "sundrop",
    "sweet_puff",
    "sweetberry_ice_cream",
    "vanilla_ice_cream",
    "wafer_cookie_block",
    "wafer_cookie_slab",
    "wafer_cookie_stairs",
    "wafer_cookie_wall",
)

DELETE_ENTRIES: tuple[str, ...] = (
    "assets/alexscaves/models/item/thornwood_leaves.json",
)

TARGET_CLASSES: tuple[str, ...] = (
    "com/github/alexthe666/citadel/Citadel.class",
    "com/github/alexthe666/citadel/mixin/LivingEntityMixin.class",
    "com/github/alexmodguy/alexscaves/server/entity/util/ACAttachmentRegistry.class",
    "com/github/alexmodguy/alexscaves/mixin/FallingBlockEntityMixin.class",
    "com/github/alexthe666/citadel/client/gui/EntityLinkButton.class",
    "com/github/alexmodguy/alexscaves/client/gui/SpelunkeryTableScreen.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/NuclearFurnaceBlockEntity$1.class",
    "com/github/alexmodguy/alexscaves/server/inventory/NuclearFurnaceMenu.class",
    "com/github/alexthe666/citadel/client/shader/CitadelInternalShaders.class",
    "com/github/alexmodguy/alexscaves/client/render/ACInternalShaders.class",
    "com/github/alexthe666/citadel/client/shader/PostEffectRegistry.class",
    "com/github/alexthe666/citadel/client/shader/PostEffectRegistry$PostEffect.class",
    "com/github/alexmodguy/alexscaves/server/level/structure/piece/AbyssalRuinsStructurePiece.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/AbyssalAltarBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/VolcanicCoreBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/GeothermalVentBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/NuclearSirenBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/SirenLightBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/BeholderBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/GobthumperBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/GumbeeperEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/TeslaBulbBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/CopperValveBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/ConfectionOvenBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/EnigmaticEngineBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/WatcherEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/WatcherEntity$MoveController.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/TremorzillaEntity.class",
    "com/github/alexmodguy/alexscaves/server/level/structure/piece/OceanTrenchStructurePiece.class",
    "com/github/alexmodguy/alexscaves/server/block/DrainBlock.class",
    "com/github/alexmodguy/alexscaves/server/level/storage/ACWorldData.class",
    "com/github/alexthe666/citadel/server/world/CitadelServerData.class",
    "com/github/alexmodguy/alexscaves/client/particle/VoidBeingCloudParticle.class",
    "com/github/alexmodguy/alexscaves/server/level/map/CaveBiomeMapWorldWorker.class",
    "com/github/alexmodguy/alexscaves/server/message/BeholderRotateMessage.class",
    "com/github/alexthe666/citadel/server/message/PropertiesMessage.class",
    "com/github/alexmodguy/alexscaves/server/message/ArmorKeyMessage.class",
    "com/github/alexmodguy/alexscaves/server/message/PlayerJumpFromMagnetMessage.class",
    "com/github/alexmodguy/alexscaves/server/message/UpdateItemTagMessage.class",
    "com/github/alexmodguy/alexscaves/server/inventory/SpelunkeryTableMenu.class",
    "com/github/alexmodguy/alexscaves/server/misc/WebHelper.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/BeholderEyeEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/CandyCaneHookEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/DinosaurSpiritEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/MeltedCaramelEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/SpinningPeppermintEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/SubmarineEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/SugarStaffHexEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/item/WaveEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/DeepOneBaseEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/GummyBearEntity.class",
    "com/github/alexmodguy/alexscaves/server/entity/living/GumWormEntity.class",
)

HELPER_ENTRY = "com/github/alexthe666/citadel/OalgoCitadelAttachments.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice13AlexsCaves {
    static final String HELPER = "com/github/alexthe666/citadel/OalgoCitadelAttachments";
    static final String SUPPLIER = "java/util/function/Supplier";
    static final String BI_PREDICATE = "java/util/function/BiPredicate";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String ATT_TYPE = "net/neoforged/neoforge/attachment/AttachmentType";
    static final String ATT_BUILDER = "net/neoforged/neoforge/attachment/AttachmentType$Builder";
    static final String IATT = "net/neoforged/neoforge/attachment/IAttachmentHolder";
    static final String DEF_REG = "net/neoforged/neoforge/registries/DeferredRegister";
    static final String DEF_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";
    static final String EVENT_BUS = "net/neoforged/bus/api/IEventBus";
    static final String COMPOUND = "net/minecraft/nbt/CompoundTag";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String VALUE_INPUT = "net/minecraft/world/level/storage/ValueInput";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String OPTIONAL = "java/util/Optional";
    static final String UUID_UTIL = "net/minecraft/core/UUIDUtil";
    static final String CODEC = "com/mojang/serialization/Codec";
    static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String COMP_TYPE = "net/minecraft/network/chat/Component";
    static final String MUT_COMP = "net/minecraft/network/chat/MutableComponent";
    static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    static final String STREAM_CODEC = "net/minecraft/network/codec/StreamCodec";

    static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
        + "Ljava/lang/invoke/CallSite;",
        false
    );

    static boolean isReal(AbstractInsnNode n) {
        return !(n instanceof LineNumberNode) && !(n instanceof LabelNode) && !(n instanceof FrameNode);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && !isReal(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && !isReal(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasFieldRef(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode f && f.owner.equals(owner) && f.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasLdc(MethodNode mn, Object val) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LdcInsnNode l && Objects.equals(l.cst, val)) return true;
        }
        return false;
    }

    static void replaceIntConstBefore(InsnList insns, AbstractInsnNode target, int expected, int replacement) {
        AbstractInsnNode p = prevReal(target);
        if (!isIntConst(p, expected)) {
            throw new IllegalStateException("Expected int const " + expected + " before " + target + ", got " + p);
        }
        insns.set(p, intInsn(replacement));
    }

    static boolean isIntConst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        if (n instanceof InsnNode) {
            return switch (val) {
                case -1 -> n.getOpcode() == Opcodes.ICONST_M1;
                case 0 -> n.getOpcode() == Opcodes.ICONST_0;
                case 1 -> n.getOpcode() == Opcodes.ICONST_1;
                case 2 -> n.getOpcode() == Opcodes.ICONST_2;
                case 3 -> n.getOpcode() == Opcodes.ICONST_3;
                case 4 -> n.getOpcode() == Opcodes.ICONST_4;
                case 5 -> n.getOpcode() == Opcodes.ICONST_5;
                default -> false;
            };
        }
        if (n instanceof IntInsnNode i) {
            return (i.getOpcode() == Opcodes.BIPUSH || i.getOpcode() == Opcodes.SIPUSH) && i.operand == val;
        }
        if (n instanceof LdcInsnNode l && l.cst instanceof Integer iv) {
            return iv == val;
        }
        return false;
    }

    static AbstractInsnNode intInsn(int val) {
        return switch (val) {
            case -1 -> new InsnNode(Opcodes.ICONST_M1);
            case 0 -> new InsnNode(Opcodes.ICONST_0);
            case 1 -> new InsnNode(Opcodes.ICONST_1);
            case 2 -> new InsnNode(Opcodes.ICONST_2);
            case 3 -> new InsnNode(Opcodes.ICONST_3);
            case 4 -> new InsnNode(Opcodes.ICONST_4);
            case 5 -> new InsnNode(Opcodes.ICONST_5);
            default -> (val >= -128 && val <= 127) ? new IntInsnNode(Opcodes.BIPUSH, val) : new LdcInsnNode(val);
        };
    }

    static void verifyClass(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        try {
            cr.accept(new CheckClassAdapter(new ClassWriter(0)), ClassReader.EXPAND_FRAMES);
        } catch (Throwable t) {
            throw new IllegalStateException("CHECK_ADAPTER_FAIL " + label + ": " + t, t);
        }
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("VERIFY_FAIL " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        // Explicit EXPAND_FRAMES + COMPUTE_MAXS (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    // Build OalgoCitadelAttachments helper (pure ASM, zero COMPUTE_FRAMES)
    static byte[] emitHelper() {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, HELPER, null, "java/lang/Object", null);
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "DEF_REG", "L" + DEF_REG + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "CITADEL_DATA", "Ljava/util/function/Supplier;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "FALL_BLOCK_TIME", "Ljava/util/function/Supplier;", null, null));

        // private OalgoCitadelAttachments() {}
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // static {}
        {
            MethodNode m = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/registries/NeoForgeRegistries$Keys", "ATTACHMENT_TYPES", "Lnet/minecraft/resources/ResourceKey;"));
            m.instructions.add(new LdcInsnNode("citadel"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DEF_REG, "create", "(Lnet/minecraft/resources/ResourceKey;Ljava/lang/String;)L" + DEF_REG + ";", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "DEF_REG", "L" + DEF_REG + ";"));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DEF_REG", "L" + DEF_REG + ";"));
            m.instructions.add(new LdcInsnNode("citadel_data"));
            m.instructions.add(new InvokeDynamicInsnNode("get", "()L" + SUPPLIER + ";", LMF,
                Type.getType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKESTATIC, HELPER, "createCitadelData", "()L" + ATT_TYPE + ";", false),
                Type.getType("()L" + ATT_TYPE + ";")));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_REG, "register", "(Ljava/lang/String;L" + SUPPLIER + ";)L" + DEF_HOLDER + ";", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "CITADEL_DATA", "L" + SUPPLIER + ";"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // private static boolean isConnected(IAttachmentHolder holder, ServerPlayer player)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "isConnected", "(L" + IATT + ";L" + SERVER_PLAYER + ";)Z", null, null);
            LabelNode lblNone = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblNone));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lblNone);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{IATT, SERVER_PLAYER}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // private static AttachmentType createCitadelData()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "createCitadelData", "()L" + ATT_TYPE + ";", null, null);
            m.instructions.add(new InvokeDynamicInsnNode("get", "()L" + SUPPLIER + ";", LMF,
                Type.getType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_NEWINVOKESPECIAL, COMPOUND, "<init>", "()V", false),
                Type.getType("()L" + COMPOUND + ";")));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ATT_TYPE, "builder", "(L" + SUPPLIER + ";)L" + ATT_BUILDER + ";", false));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPOUND, "CODEC", "L" + CODEC + ";"));
            m.instructions.add(new LdcInsnNode("data"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "fieldOf", "(Ljava/lang/String;)L" + MAP_CODEC + ";", true));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATT_BUILDER, "serialize", "(L" + MAP_CODEC + ";)L" + ATT_BUILDER + ";", false));
            // A saved player is read before it has a connection, and an update sent then stops the login. NeoForge sends
            // all synced attachments when the player joins, so skip updates until the connection exists.
            m.instructions.add(new InvokeDynamicInsnNode("test", "()L" + BI_PREDICATE + ";", LMF,
                Type.getType("(Ljava/lang/Object;Ljava/lang/Object;)Z"),
                new Handle(Opcodes.H_INVOKESTATIC, HELPER, "isConnected", "(L" + IATT + ";L" + SERVER_PLAYER + ";)Z", false),
                Type.getType("(L" + IATT + ";L" + SERVER_PLAYER + ";)Z")));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/codec/ByteBufCodecs", "COMPOUND_TAG", "L" + STREAM_CODEC + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATT_BUILDER, "sync", "(L" + BI_PREDICATE + ";L" + STREAM_CODEC + ";)L" + ATT_BUILDER + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATT_BUILDER, "copyOnDeath", "()L" + ATT_BUILDER + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATT_BUILDER, "build", "()L" + ATT_TYPE + ";", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // private static Integer zero()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "zero", "()Ljava/lang/Integer;", null, null);
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // private static AttachmentType createFallBlockTime()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "createFallBlockTime", "()L" + ATT_TYPE + ";", null, null);
            m.instructions.add(new InvokeDynamicInsnNode("get", "()L" + SUPPLIER + ";", LMF,
                Type.getType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKESTATIC, HELPER, "zero", "()Ljava/lang/Integer;", false),
                Type.getType("()Ljava/lang/Integer;")));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ATT_TYPE, "builder", "(L" + SUPPLIER + ";)L" + ATT_BUILDER + ";", false));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/codec/ByteBufCodecs", "VAR_INT", "L" + STREAM_CODEC + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATT_BUILDER, "sync", "(L" + STREAM_CODEC + ";)L" + ATT_BUILDER + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATT_BUILDER, "build", "()L" + ATT_TYPE + ";", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static void registerCitadel(IEventBus bus)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "registerCitadel", "(L" + EVENT_BUS + ";)V", null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "DEF_REG", "L" + DEF_REG + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_REG, "register", "(L" + EVENT_BUS + ";)V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static void registerFallBlockTime(DeferredRegister acDefReg)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "registerFallBlockTime", "(L" + DEF_REG + ";)V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new LdcInsnNode("fall_block_time"));
            m.instructions.add(new InvokeDynamicInsnNode("get", "()L" + SUPPLIER + ";", LMF,
                Type.getType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKESTATIC, HELPER, "createFallBlockTime", "()L" + ATT_TYPE + ";", false),
                Type.getType("()L" + ATT_TYPE + ";")));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_REG, "register", "(Ljava/lang/String;L" + SUPPLIER + ";)L" + DEF_HOLDER + ";", false));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "FALL_BLOCK_TIME", "L" + SUPPLIER + ";"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static CompoundTag getCitadelData(Entity entity)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getCitadelData", "(L" + ENTITY + ";)L" + COMPOUND + ";", null, null);
            LabelNode lblAbsent = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CITADEL_DATA", "L" + SUPPLIER + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ATT_TYPE));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "hasData", "(L" + ATT_TYPE + ";)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lblAbsent));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "getData", "(L" + ATT_TYPE + ";)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lblAbsent);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ENTITY, ATT_TYPE}, 0, new Object[]{}));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, COMPOUND));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COMPOUND, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public static void setCitadelData(Entity entity, CompoundTag tag)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "setCitadelData", "(L" + ENTITY + ";L" + COMPOUND + ";)V", null, null);
            LabelNode lblNonNull = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lblNonNull));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, COMPOUND));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COMPOUND, "<init>", "()V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(lblNonNull);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ENTITY, COMPOUND}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "CITADEL_DATA", "L" + SUPPLIER + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ATT_TYPE));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "setData", "(L" + ATT_TYPE + ";Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static int getFallBlockTime(Entity entity)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getFallBlockTime", "(L" + ENTITY + ";)I", null, null);
            LabelNode lblRet0 = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "FALL_BLOCK_TIME", "L" + SUPPLIER + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblRet0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ATT_TYPE));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "hasData", "(L" + ATT_TYPE + ";)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lblRet0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "getData", "(L" + ATT_TYPE + ";)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lblRet0);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ENTITY, SUPPLIER}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public static void setFallBlockTime(Entity entity, int val)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "setFallBlockTime", "(L" + ENTITY + ";I)V", null, null);
            LabelNode lblRet = new LabelNode();
            LabelNode lblPos = new LabelNode();
            LabelNode lblDoSet = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "FALL_BLOCK_TIME", "L" + SUPPLIER + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ATT_TYPE));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFGT, lblPos));
            // val <= 0: removeData if present
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "hasData", "(L" + ATT_TYPE + ";)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lblRet));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "removeData", "(L" + ATT_TYPE + ";)Ljava/lang/Object;", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            // val > 0
            m.instructions.add(lblPos);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ENTITY, Opcodes.INTEGER, SUPPLIER, ATT_TYPE}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "hasData", "(L" + ATT_TYPE + ";)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lblDoSet));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "getData", "(L" + ATT_TYPE + ";)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lblRet));
            m.instructions.add(lblDoSet);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ENTITY, Opcodes.INTEGER, SUPPLIER, ATT_TYPE}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IATT, "setData", "(L" + ATT_TYPE + ";Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lblRet);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ENTITY, Opcodes.INTEGER, SUPPLIER}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static int getOptionalInt(ValueInput input, String key, int def)
        // public static long getOptionalLong(ValueInput input, String key, long def)
        // public static boolean hasVisited(Set<BlockPos> set, BlockPos pos) -> just use Set.add directly in DrainBlock

        return writeClass(cn);
    }

    // Helper to patch a ValueInput fake-contains block of pattern:
    //   if (tag.getString(K).isPresent() || tag.getInt(K).isPresent() || ... || tag.list(K, CompoundTag.CODEC).isPresent()) { BODY }
    // Detects the exact sequence of 6 isPresent() branches targeting the same key K and replaces the condition
    // with the single type-appropriate check.
    static boolean isFakeContainsStart(AbstractInsnNode n, int tagVar, String keyOut[]) {
        if (!(n instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD) return false;
        AbstractInsnNode a1 = nextReal(v);
        if (!(a1 instanceof LdcInsnNode l1) || !(l1.cst instanceof String s)) return false;
        AbstractInsnNode a2 = nextReal(a1);
        if (!(a2 instanceof MethodInsnNode m2) || !m2.owner.equals(VALUE_INPUT) || !m2.name.equals("getString")) return false;
        AbstractInsnNode a3 = nextReal(a2);
        if (!(a3 instanceof MethodInsnNode m3) || !m3.owner.equals(OPTIONAL) || !m3.name.equals("isPresent")) return false;
        AbstractInsnNode a4 = nextReal(a3);
        if (!(a4 instanceof JumpInsnNode j4) || j4.getOpcode() != Opcodes.IFNE) return false;
        // Walk forward checking for getInt, getLong, child, read, list
        AbstractInsnNode cur = a4;
        String[] expected = {"getInt", "getLong", "child", "read", "list"};
        for (int i = 0; i < expected.length; i++) {
            AbstractInsnNode v2 = nextReal(cur);
            if (!(v2 instanceof VarInsnNode vv) || vv.getOpcode() != Opcodes.ALOAD || vv.var != v.var) return false;
            AbstractInsnNode ll = nextReal(v2);
            if (!(ll instanceof LdcInsnNode ldc) || !s.equals(ldc.cst)) return false;
            AbstractInsnNode mc = nextReal(ll);
            if (i >= 3) {
                // read(key, CompoundTag.CODEC) or list(key, CompoundTag.CODEC)
                if (!(mc instanceof FieldInsnNode fi) || !fi.owner.equals(COMPOUND) || !fi.name.equals("CODEC")) return false;
                mc = nextReal(mc);
            }
            if (!(mc instanceof MethodInsnNode mm) || !mm.owner.equals(VALUE_INPUT) || !mm.name.equals(expected[i])) return false;
            AbstractInsnNode ip = nextReal(mm);
            if (!(ip instanceof MethodInsnNode mip) || !mip.owner.equals(OPTIONAL) || !mip.name.equals("isPresent")) return false;
            AbstractInsnNode jj = nextReal(ip);
            if (!(jj instanceof JumpInsnNode)) return false;
            cur = jj;
        }
        keyOut[0] = s;
        return true;
    }

    static boolean patchFakeContains(ClassNode cn, Map<String, String> keyKinds, boolean fixSubmarineDamageDouble) {
        MethodNode mn = findMethod(cn, "readAdditionalSaveData", "(L" + VALUE_INPUT + ";)V");
        boolean changed = false;
        List<AbstractInsnNode> starts = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            String[] k = new String[1];
            if (isFakeContainsStart(n, -1, k)) {
                starts.add(n);
            }
        }
        if (starts.isEmpty()) {
            // Check already patched
            if (hasCall(mn, VALUE_INPUT, "child")) {
                throw new IllegalStateException("PRECONDITION: unexpected child() in " + cn.name + ".readAdditionalSaveData");
            }
            if (!fixSubmarineDamageDouble) return false;
        }
        for (AbstractInsnNode st : starts) {
            String[] k = new String[1];
            isFakeContainsStart(st, -1, k);
            String key = k[0];
            String kind = keyKinds.get(key);
            if (kind == null) throw new IllegalStateException("Unexpected fake-contains key " + key + " in " + cn.name);
            VarInsnNode tv = (VarInsnNode) st;
            // Find the final jump instruction (after list(...).isPresent())
            AbstractInsnNode cur = st;
            for (int step = 0; step < 5; step++) {
                // skip current clause to its jump
                while (!(cur instanceof JumpInsnNode)) cur = nextReal(cur);
                cur = nextReal(cur);
            }
            while (!(cur instanceof JumpInsnNode)) cur = nextReal(cur);
            JumpInsnNode endJump = (JumpInsnNode) cur;
            // endJump is IFEQ skipLabel (if false, skip body)
            if (endJump.getOpcode() != Opcodes.IFEQ) {
                throw new IllegalStateException("Expected IFEQ at end of fake-contains in " + cn.name + " key=" + key);
            }
            LabelNode skipLabel = endJump.label;
            // Also find if there is a trueLabel jumped to by the first 5 IFNEs (before body)
            InsnList repl = new InsnList();
            if (kind.equals("DOUBLE")) {
                // ValueInput has no getDouble(String) in MC 26.4; caller reads via getDoubleOr(key, currentField).
                AbstractInsnNode afterEnd = endJump.getNext();
                AbstractInsnNode rem = st;
                while (rem != afterEnd) {
                    AbstractInsnNode nxt = rem.getNext();
                    mn.instructions.remove(rem);
                    rem = nxt;
                }
                changed = true;
                continue;
            }
            repl.add(new VarInsnNode(Opcodes.ALOAD, tv.var));
            repl.add(new LdcInsnNode(key));
            if (kind.equals("UUID")) {
                repl.add(new FieldInsnNode(Opcodes.GETSTATIC, UUID_UTIL, "CODEC", "L" + CODEC + ";"));
                repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "read", "(Ljava/lang/String;L" + CODEC + ";)L" + OPTIONAL + ";", true));
            } else if (kind.equals("INT")) {
                repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "getInt", "(Ljava/lang/String;)L" + OPTIONAL + ";", true));
            } else if (kind.equals("LONG")) {
                repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "getLong", "(Ljava/lang/String;)L" + OPTIONAL + ";", true));
            } else if (kind.equals("STRING")) {
                repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "getString", "(Ljava/lang/String;)L" + OPTIONAL + ";", true));
            } else {
                throw new IllegalStateException("Unknown kind " + kind);
            }
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
            repl.add(new JumpInsnNode(Opcodes.IFEQ, skipLabel));

            // Remove nodes from st through endJump inclusive (keeping any LabelNode inside? Actually check if jumped into from outside)
            AbstractInsnNode afterEnd = endJump.getNext();
            AbstractInsnNode rem = st;
            while (rem != afterEnd) {
                AbstractInsnNode nxt = rem.getNext();
                if (rem instanceof LabelNode) {
                    // Keep LabelNode only if needed? No labels between condition clauses should be external targets,
                    // except skipLabel which is after endJump; wait — IFNEs jump to bodyStart label which is AFTER endJump.
                }
                mn.instructions.remove(rem);
                rem = nxt;
            }
            mn.instructions.insertBefore(afterEnd, repl);
            changed = true;
        }
        // Remove dangling FrameNodes right before bodyStart? CheckClassAdapter verifies frames.
        // Also for SubmarineEntity:
        //  (a) Strip nonexistent ValueInput.getDouble("DamageSustained").isPresent() guard if present
        //  (b) Replace getIntOr("DamageSustained", 0); I2D or getDoubleOr("DamageSustained", 0.0)
        //      with getDoubleOr("DamageSustained", this.damageSustained) (preserves field when absent).
        //  (c) Deduplicate consecutive FrameNodes with no real instruction between them.
        if (fixSubmarineDamageDouble) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof LdcInsnNode l && "DamageSustained".equals(l.cst)) {
                    AbstractInsnNode c1 = nextReal(l);
                    AbstractInsnNode c2 = nextReal(c1);
                    AbstractInsnNode c3 = nextReal(c2);
                    if (c1 instanceof MethodInsnNode m1 && m1.owner.equals(VALUE_INPUT) && m1.name.equals("getDouble")
                        && c2 instanceof MethodInsnNode m2 && m2.owner.equals(OPTIONAL) && m2.name.equals("isPresent")
                        && c3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        AbstractInsnNode prev = l.getPrevious();
                        while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                        if (prev instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ALOAD) {
                            nxt = c3.getNext();
                            mn.instructions.remove(pv);
                            mn.instructions.remove(l);
                            mn.instructions.remove(c1);
                            mn.instructions.remove(c2);
                            mn.instructions.remove(c3);
                            changed = true;
                        }
                    }
                }
                n = nxt;
            }
            boolean fixedDbl = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode l && "DamageSustained".equals(l.cst)) {
                    AbstractInsnNode c1 = nextReal(l);
                    AbstractInsnNode c2 = nextReal(c1);
                    AbstractInsnNode c3 = nextReal(c2);
                    if (isIntConst(c1, 0)
                        && c2 instanceof MethodInsnNode m && m.owner.equals(VALUE_INPUT) && m.name.equals("getIntOr")
                        && c3 instanceof InsnNode ii && ii.getOpcode() == Opcodes.I2D) {
                        InsnList def = new InsnList();
                        def.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        def.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "damageSustained", "D"));
                        mn.instructions.insertBefore(c1, def);
                        mn.instructions.remove(c1);
                        mn.instructions.set(c2, new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "getDoubleOr", "(Ljava/lang/String;D)D", true));
                        mn.instructions.remove(c3);
                        fixedDbl = true;
                        changed = true;
                        break;
                    } else if (c1 instanceof InsnNode d0 && d0.getOpcode() == Opcodes.DCONST_0
                        && c2 instanceof MethodInsnNode m && m.owner.equals(VALUE_INPUT) && m.name.equals("getDoubleOr")) {
                        InsnList def = new InsnList();
                        def.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        def.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "damageSustained", "D"));
                        mn.instructions.insertBefore(c1, def);
                        mn.instructions.remove(c1);
                        fixedDbl = true;
                        changed = true;
                        break;
                    }
                }
            }
            if (!fixedDbl) {
                // Check already fixed with getDoubleOr + this.damageSustained default
                boolean ok = false;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n instanceof MethodInsnNode m && m.owner.equals(VALUE_INPUT) && m.name.equals("getDoubleOr")) {
                        AbstractInsnNode p = n.getPrevious();
                        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
                        if (p instanceof FieldInsnNode f && f.name.equals("damageSustained")) ok = true;
                    }
                }
                if (!ok) throw new IllegalStateException("SubmarineEntity DamageSustained getDoubleOr not found!");
            }
            // Ensure no ValueInput.getDouble remains
            if (hasCall(mn, VALUE_INPUT, "getDouble")) {
                throw new IllegalStateException("SubmarineEntity still calls nonexistent ValueInput.getDouble!");
            }
            // Remove consecutive FrameNodes left adjacent by stripping the if-guard
            boolean sawFrame = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof FrameNode) {
                    if (sawFrame) mn.instructions.remove(n);
                    else sawFrame = true;
                } else if (n.getOpcode() >= 0) {
                    sawFrame = false;
                }
                n = nxt;
            }
        }
        return changed;
    }

    // Simple patchers returning true if modified
    static boolean patchCitadelInit(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<init>", "(Lnet/neoforged/fml/ModContainer;L" + EVENT_BUS + ";)V");
        if (hasCall(mn, HELPER, "registerCitadel")) return false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC && f.name.equals("DATA_COMPONENTS")) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 2));
                add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "registerCitadel", "(L" + EVENT_BUS + ";)V", false));
                mn.instructions.insertBefore(n, add);
                return true;
            }
        }
        throw new IllegalStateException("Citadel.<init> anchor DATA_COMPONENTS not found");
    }

    static boolean patchLivingEntityMixin(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean hasDefineId = clinit != null && hasCall(clinit, "net/minecraft/network/syncher/SynchedEntityData", "defineId");
        boolean removedField = cn.fields.removeIf(fn -> fn.name.equals("CITADEL_DATA")
                && fn.desc.equals("Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        if (!hasDefineId && !removedField) return false;
        if (!hasDefineId) return true;
        clinit.instructions.clear();
        clinit.tryCatchBlocks.clear();
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode reg = findMethod(cn, "citadel_registerData", "(Lnet/minecraft/network/syncher/SynchedEntityData$Builder;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        reg.instructions.clear();
        reg.tryCatchBlocks.clear();
        reg.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode write = findMethod(cn, "citadel_writeAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        write.instructions.clear();
        write.tryCatchBlocks.clear();
        write.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode getter = findMethod(cn, "citadel$getCitadelData", "()L" + COMPOUND + ";");
        getter.instructions.clear();
        getter.tryCatchBlocks.clear();
        getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getter.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getCitadelData", "(L" + ENTITY + ";)L" + COMPOUND + ";", false));
        getter.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode setter = findMethod(cn, "citadel$setCitadelData", "(L" + COMPOUND + ";)V");
        setter.instructions.clear();
        setter.tryCatchBlocks.clear();
        setter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        setter.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "setCitadelData", "(L" + ENTITY + ";L" + COMPOUND + ";)V", false));
        setter.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchACAttachmentRegistry(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (hasCall(clinit, HELPER, "registerFallBlockTime")) return false;
        AbstractInsnNode ret = prevReal(clinit.instructions.getLast().getNext() == null ? clinit.instructions.getLast() : null);
        // find RETURN
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DEF_REG", "L" + DEF_REG + ";"));
                add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "registerFallBlockTime", "(L" + DEF_REG + ";)V", false));
                clinit.instructions.insertBefore(n, add);
                return true;
            }
        }
        throw new IllegalStateException("ACAttachmentRegistry.<clinit> RETURN not found");
    }

    static boolean patchFallingBlockEntityMixin(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean hasDefineId = clinit != null && hasCall(clinit, "net/minecraft/network/syncher/SynchedEntityData", "defineId");
        boolean removedField = cn.fields.removeIf(fn -> fn.name.equals("FALL_BLOCK_TIME")
                && fn.desc.equals("Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        if (!hasDefineId && !removedField) return false;
        if (!hasDefineId) return true;
        clinit.instructions.clear();
        clinit.tryCatchBlocks.clear();
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode reg = findMethod(cn, "citadel_registerData", "(Lnet/minecraft/network/syncher/SynchedEntityData$Builder;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        reg.instructions.clear();
        reg.tryCatchBlocks.clear();
        reg.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode hasFb = findMethod(cn, "hasFallBlocking", "()Z");
        hasFb.instructions.clear();
        hasFb.tryCatchBlocks.clear();
        LabelNode lblFalse = new LabelNode();
        hasFb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hasFb.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getFallBlockTime", "(L" + ENTITY + ";)I", false));
        hasFb.instructions.add(new JumpInsnNode(Opcodes.IFLE, lblFalse));
        hasFb.instructions.add(new InsnNode(Opcodes.ICONST_1));
        hasFb.instructions.add(new InsnNode(Opcodes.IRETURN));
        hasFb.instructions.add(lblFalse);
        hasFb.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        hasFb.instructions.add(new InsnNode(Opcodes.ICONST_0));
        hasFb.instructions.add(new InsnNode(Opcodes.IRETURN));

        MethodNode setFb = findMethod(cn, "setFallBlockingTime", "()V");
        setFb.instructions.clear();
        setFb.tryCatchBlocks.clear();
        setFb.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setFb.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        setFb.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "setFallBlockTime", "(L" + ENTITY + ";I)V", false));
        setFb.instructions.add(new InsnNode(Opcodes.RETURN));

        // Rewrite ac_tick: replace entityData.get(FALL_BLOCK_TIME).intValue() and entityData.set(FALL_BLOCK_TIME, Integer.valueOf(iload_2 - 1))
        MethodNode tick = findMethod(cn, "ac_tick", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        boolean got = false, set = false;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD && f.name.equals("entityData")) {
                AbstractInsnNode f2 = nextReal(f);
                if (f2 instanceof FieldInsnNode ff && ff.name.equals("FALL_BLOCK_TIME")) {
                    AbstractInsnNode c1 = nextReal(f2);
                    if (c1 instanceof MethodInsnNode m && m.name.equals("get")) {
                        AbstractInsnNode cc = nextReal(c1);
                        AbstractInsnNode iv = nextReal(cc);
                        if (cc instanceof TypeInsnNode && iv instanceof MethodInsnNode miv && miv.name.equals("intValue")) {
                            tick.instructions.insertBefore(f, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getFallBlockTime", "(L" + ENTITY + ";)I", false));
                            tick.instructions.remove(f);
                            tick.instructions.remove(f2);
                            tick.instructions.remove(c1);
                            tick.instructions.remove(cc);
                            tick.instructions.remove(iv);
                            got = true;
                            break;
                        }
                    }
                }
            }
        }
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD && f.name.equals("entityData")) {
                AbstractInsnNode f2 = nextReal(f);
                if (f2 instanceof FieldInsnNode ff && ff.name.equals("FALL_BLOCK_TIME")) {
                    AbstractInsnNode v2 = nextReal(f2);
                    AbstractInsnNode ic1 = nextReal(v2);
                    AbstractInsnNode isub = nextReal(ic1);
                    AbstractInsnNode box = nextReal(isub);
                    AbstractInsnNode mset = nextReal(box);
                    if (v2 instanceof VarInsnNode && isIntConst(ic1, 1) && isub.getOpcode() == Opcodes.ISUB
                        && box instanceof MethodInsnNode mb && mb.name.equals("valueOf")
                        && mset instanceof MethodInsnNode ms && ms.name.equals("set")) {
                        InsnList r = new InsnList();
                        r.add(new VarInsnNode(Opcodes.ILOAD, ((VarInsnNode) v2).var));
                        r.add(new InsnNode(Opcodes.ICONST_1));
                        r.add(new InsnNode(Opcodes.ISUB));
                        r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "setFallBlockTime", "(L" + ENTITY + ";I)V", false));
                        tick.instructions.insertBefore(f, r);
                        tick.instructions.remove(f);
                        tick.instructions.remove(f2);
                        tick.instructions.remove(v2);
                        tick.instructions.remove(ic1);
                        tick.instructions.remove(isub);
                        tick.instructions.remove(box);
                        tick.instructions.remove(mset);
                        set = true;
                        break;
                    }
                }
            }
        }
        if (!got || !set) throw new IllegalStateException("FallingBlockEntityMixin.ac_tick got=" + got + " set=" + set);
        return true;
    }

    static boolean patchEntityLinkButton(ClassNode cn) {
        MethodNode mn = findMethod(cn, "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("enableScissor") && m.desc.equals("(IIII)V")) {
                // Verify preceding push was 4 ints computed from getX/getY; check if already (4,4,20,20)
                AbstractInsnNode p4 = prevReal(m);
                AbstractInsnNode p3 = prevReal(p4);
                AbstractInsnNode p2 = prevReal(p3);
                AbstractInsnNode p1 = prevReal(p2);
                if (isIntConst(p1, 4) && isIntConst(p2, 4) && isIntConst(p3, 20) && isIntConst(p4, 20)) return false;
                // Find the ALOAD 1 (guiGraphics) right before enableScissor args
                AbstractInsnNode start = prevReal(m);
                while (start != null) {
                    if (start instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                        // Make sure we walked back over the getX()+Math.round(...) sequence
                        break;
                    }
                    start = prevReal(start);
                }
                if (start == null) throw new IllegalStateException("EntityLinkButton guiGraphics load not found");
                AbstractInsnNode cur = start.getNext();
                while (cur != m) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                InsnList args = new InsnList();
                args.add(intInsn(4));
                args.add(intInsn(4));
                args.add(intInsn(20));
                args.add(intInsn(20));
                mn.instructions.insertBefore(m, args);
                return true;
            }
        }
        throw new IllegalStateException("EntityLinkButton enableScissor not found");
    }

    static boolean patchSpelunkeryTableScreen(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("mouseDragged") && m.getOpcode() == Opcodes.INVOKESPECIAL) {
                AbstractInsnNode istore = nextReal(m);
                AbstractInsnNode iload = nextReal(istore);
                AbstractInsnNode br = nextReal(iload);
                if (!(istore instanceof VarInsnNode st) || !(iload instanceof VarInsnNode ld) || st.var != ld.var) {
                    throw new IllegalStateException("SpelunkeryTableScreen.mouseDragged unexpected bytecode");
                }
                if (br.getOpcode() == Opcodes.IFNE) return false;
                if (br.getOpcode() != Opcodes.IFEQ) throw new IllegalStateException("Expected IFEQ, got " + br.getOpcode());
                JumpInsnNode j = (JumpInsnNode) br;
                mn.instructions.set(br, new JumpInsnNode(Opcodes.IFNE, j.label));
                // Also ensure draggingMagnify == true returns true (instead of false prev)
                AbstractInsnNode lastRet = null;
                for (AbstractInsnNode x = mn.instructions.getLast(); x != null; x = x.getPrevious()) {
                    if (x.getOpcode() == Opcodes.IRETURN) { lastRet = x; break; }
                }
                if (lastRet != null) {
                    AbstractInsnNode pLoad = prevReal(lastRet);
                    if (pLoad instanceof VarInsnNode vl && vl.var == st.var) {
                        InsnList retFix = new InsnList();
                        LabelNode lblRetPrev = new LabelNode();
                        retFix.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        retFix.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "draggingMagnify", "Z"));
                        retFix.add(new JumpInsnNode(Opcodes.IFEQ, lblRetPrev));
                        retFix.add(new InsnNode(Opcodes.ICONST_1));
                        retFix.add(new InsnNode(Opcodes.IRETURN));
                        retFix.add(lblRetPrev);
                        retFix.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/client/input/MouseButtonEvent", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
                        mn.instructions.insertBefore(pLoad, retFix);
                    }
                }
                return true;
            }
        }
        throw new IllegalStateException("SpelunkeryTableScreen.mouseDragged invokespecial not found");
    }

    static boolean patchNuclearFurnaceDataAccess(ClassNode cn) {
        MethodNode mn = findMethod(cn, "set", "(II)V");
        int putCount = 0;
        List<AbstractInsnNode> puts = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTFIELD) {
                puts.add(f);
                putCount++;
            }
        }
        if (putCount != 5) throw new IllegalStateException("NuclearFurnaceBlockEntity$1.set expected 5 putfields, got " + putCount);
        boolean already = true;
        for (int i = 0; i < 4; i++) {
            AbstractInsnNode nxt = nextReal(puts.get(i));
            if (nxt == null || nxt.getOpcode() != Opcodes.RETURN) already = false;
        }
        if (already) return false;
        for (int i = 0; i < 4; i++) {
            AbstractInsnNode p = puts.get(i);
            AbstractInsnNode nxt = nextReal(p);
            if (nxt == null || nxt.getOpcode() != Opcodes.RETURN) {
                mn.instructions.insert(p, new InsnNode(Opcodes.RETURN));
            }
        }
        return true;
    }

    static boolean patchNuclearFurnaceMenu(ClassNode cn) {
        boolean changed = false;
        MethodNode qm = findMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;");
        // Check if already patched (moveItemStackTo(..., 5, 41, ...))
        boolean alreadyQm = false;
        for (AbstractInsnNode n : qm.instructions) {
            if (isIntConst(n, 41)) { alreadyQm = true; break; }
        }
        if (!alreadyQm) {
            int replaced = 0;
            List<AbstractInsnNode> toFive = new ArrayList<>();
            for (AbstractInsnNode n = qm.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InsnNode ii && ii.getOpcode() == Opcodes.ICONST_4) {
                    // Only change `slotIndex >= 4` (IF_ICMPLT), NEVER `slotIndex == 4` (output slot IF_ICMPNE)!
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPLT) {
                        toFive.add(n);
                    }
                } else if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH) {
                    if (ii.operand == 30) { ii.operand = 32; replaced++; }
                    else if (ii.operand == 39) { ii.operand = 41; replaced++; }
                }
            }
            for (AbstractInsnNode n : toFive) {
                mnReplace(qm, n, intInsn(5));
                replaced++;
            }
            if (replaced < 7) throw new IllegalStateException("NuclearFurnaceMenu.quickMoveStack replaced=" + replaced);
            changed = true;
        }
        MethodNode gs = findMethod(cn, "getCookScale", "()F");
        boolean hasGuard = false;
        for (AbstractInsnNode n : gs.instructions) {
            if (n instanceof JumpInsnNode) { hasGuard = true; break; }
        }
        if (!hasGuard) {
            // ISTORE 2 (j); ... guard if (j == 0) return 0.0F;
            for (AbstractInsnNode n = gs.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && v.var == 2) {
                    LabelNode lblOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    g.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
                    g.add(new InsnNode(Opcodes.FCONST_0));
                    g.add(new InsnNode(Opcodes.FRETURN));
                    g.add(lblOk);
                    g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    gs.instructions.insert(v, g);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    static void mnReplace(MethodNode mn, AbstractInsnNode oldN, AbstractInsnNode newN) {
        mn.instructions.set(oldN, newN);
    }

    static boolean patchCompareOp(ClassNode cn, String targetField, String oldOp, String newOp) {
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC && f.owner.equals("com/mojang/renderpearl/api/pipeline/CompareOp")) {
                // Find the PUTSTATIC after it to match targetField
                AbstractInsnNode scan = n;
                String putName = null;
                while (scan != null) {
                    if (scan instanceof FieldInsnNode pf && pf.getOpcode() == Opcodes.PUTSTATIC) {
                        putName = pf.name;
                        break;
                    }
                    scan = scan.getNext();
                }
                if (targetField.equals(putName)) {
                    if (f.name.equals(newOp)) return false;
                    if (f.name.equals(oldOp)) { f.name = newOp; return true; }
                }
            }
        }
        throw new IllegalStateException("CompareOp not found for " + cn.name + "." + targetField);
    }

    static boolean patchEyesAlphaDepthWrite(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC && f.name.equals("EYES_ALPHA_PIPELINE")) {
                AbstractInsnNode cur = f;
                while (cur != null) {
                    if (cur instanceof MethodInsnNode m && m.owner.equals("com/mojang/renderpearl/api/pipeline/DepthStencilState") && m.name.equals("<init>")) {
                        AbstractInsnNode b = prevReal(m);
                        if (isIntConst(b, 0)) return false;
                        if (isIntConst(b, 1)) { mn.instructions.set(b, new InsnNode(Opcodes.ICONST_0)); return true; }
                    }
                    cur = prevReal(cur);
                }
            }
        }
        throw new IllegalStateException("EYES_ALPHA_PIPELINE DepthStencilState not found");
    }

    static boolean patchPostEffectRegistry(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onInitializeOutline", "()V");
        boolean found = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("com/mojang/blaze3d/pipeline/TextureTarget")) {
                // Find the INVOKESPECIAL TextureTarget.<init>
                AbstractInsnNode cur = n;
                while (cur != null && !(cur instanceof MethodInsnNode m && m.owner.equals("com/mojang/blaze3d/pipeline/TextureTarget") && m.name.equals("<init>"))) {
                    cur = cur.getNext();
                }
                if (cur == null) throw new IllegalStateException("TextureTarget.<init> not found");
                AbstractInsnNode after = cur.getNext();
                AbstractInsnNode rem = n;
                while (rem != after) {
                    AbstractInsnNode nxt = rem.getNext();
                    mn.instructions.remove(rem);
                    rem = nxt;
                }
                mn.instructions.insertBefore(after, new InsnNode(Opcodes.ACONST_NULL));
                found = true;
                break;
            }
        }
        return found;
    }

    static boolean patchPostEffectInner(ClassNode cn) {
        boolean changed = false;
        for (String name : new String[]{"close", "resize"}) {
            MethodNode mn = findMethod(cn, name, name.equals("close") ? "()V" : "(II)V");
            boolean guarded = false;
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) { guarded = true; break; }
            }
            if (!guarded) {
                LabelNode lblOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "renderTarget", "Lcom/mojang/blaze3d/pipeline/TextureTarget;"));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lblOk);
                Object[] locals = name.equals("close")
                    ? new Object[]{cn.name}
                    : new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER};
                g.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                mn.instructions.insert(g);
                changed = true;
            }
        }
        return changed;
    }

    static boolean patchAbyssalRuinsSpawnSubmarine(ClassNode cn) {
        MethodNode mn = findMethod(cn, "spawnSubmarine", "(Lnet/minecraft/world/level/ServerLevelAccessor;L" + BLOCK_POS + ";Z)V");
        if (hasCall(mn, "net/minecraft/world/entity/Entity", "getY") && hasCall(mn, "net/minecraft/world/level/ServerLevelAccessor", "getMaxY")) {
            return false;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("isUnobstructed")) {
                // Local slot 6+ safe: check maxLocals
                int capVar = mn.maxLocals;
                mn.maxLocals = capVar + 1;
                JumpInsnNode br = (JumpInsnNode) nextReal(m); // IFNE endLoop
                AbstractInsnNode loopHead = prevReal(m); // ALOAD 1 (level)
                while (!(loopHead instanceof VarInsnNode v && v.var == 1)) loopHead = prevReal(loopHead);
                // Init capVar = 0 right before loopHead
                InsnList init = new InsnList();
                init.add(new InsnNode(Opcodes.ICONST_0));
                init.add(new VarInsnNode(Opcodes.ISTORE, capVar));
                mn.instructions.insertBefore(loopHead, init);
                // Add cap & maxY check right after br
                InsnList check = new InsnList();
                check.add(new IincInsnNode(capVar, 1));
                check.add(new VarInsnNode(Opcodes.ILOAD, capVar));
                check.add(new IntInsnNode(Opcodes.SIPUSH, 128));
                check.add(new JumpInsnNode(Opcodes.IF_ICMPGT, br.label));
                check.add(new VarInsnNode(Opcodes.ALOAD, 4)); // submarine
                check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getY", "()D", false));
                check.add(new VarInsnNode(Opcodes.ALOAD, 1)); // level
                check.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getMaxY", "()I", true));
                check.add(new InsnNode(Opcodes.I2D));
                check.add(new InsnNode(Opcodes.DCMPG));
                check.add(new JumpInsnNode(Opcodes.IFGE, br.label));
                // Notice: frame at loopHead? Existing loop already jumped to a Label before loopHead with local count < capVar;
                // Wait: if we insert a branch back to loopHead, StackMapTable must include capVar! Better: check BEFORE setting pos inside body —
                // OR update existing FrameNode right before loopHead! Find it:
                AbstractInsnNode fn = loopHead.getPrevious();
                while (fn != null && !(fn instanceof FrameNode)) {
                    if (fn instanceof LabelNode) {
                        // check next
                    }
                    fn = fn.getPrevious();
                }
                // Safer: update ALL FrameNodes inside this loop (and insert FrameNode after our check if none). Actually let's use simple counter inside body right after isUnobstructed IFNE!
                // Wait: if init is before loopHead, then loopHead's FrameNode MUST have capVar as INTEGER, so check if loopHead has a FrameNode right before it.
                AbstractInsnNode prev = loopHead.getPrevious();
                while (prev != null && !(prev instanceof FrameNode) && !(prev instanceof LineNumberNode) && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                // Cleanest approach: replace the entire 1-statement while loop by finding back-edge GOTO and inserting counter init before loopStart label and updating that single FrameNode!
                throw new IllegalStateException("Use targeted frame update below");
            }
        }
        return false;
    }

    static boolean patchAbyssalRuinsClean(ClassNode cn) {
        MethodNode mn = findMethod(cn, "spawnSubmarine", "(Lnet/minecraft/world/level/ServerLevelAccessor;L" + BLOCK_POS + ";Z)V");
        if (hasCall(mn, ENTITY, "getY")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("isUnobstructed")) {
                JumpInsnNode ifne = (JumpInsnNode) nextReal(m);
                LabelNode exitLbl = ifne.label;
                // Back-walk to find the LabelNode of loopStart
                AbstractInsnNode cur = m;
                LabelNode loopStart = null;
                while (cur != null) {
                    if (cur instanceof LabelNode l) {
                        // Verify some GOTO targets l
                        boolean isTarget = false;
                        for (AbstractInsnNode x : mn.instructions) {
                            if (x instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO && j.label == l) {
                                isTarget = true;
                                break;
                            }
                        }
                        if (isTarget) { loopStart = l; break; }
                    }
                    cur = cur.getPrevious();
                }
                if (loopStart == null) throw new IllegalStateException("AbyssalRuins loopStart not found");
                // Rewrite using existing local count
                int capVar = 6;
                if (mn.maxLocals > capVar) capVar = mn.maxLocals;
                mn.maxLocals = Math.max(mn.maxLocals, capVar + 1);
                // Insert init BEFORE loopStart
                InsnList init = new InsnList();
                init.add(new InsnNode(Opcodes.ICONST_0));
                init.add(new VarInsnNode(Opcodes.ISTORE, capVar));
                mn.instructions.insertBefore(loopStart, init);
                // Find and update the FrameNode right after loopStart (EXPAND_FRAMES makes it F_NEW!)
                AbstractInsnNode fn = loopStart.getNext();
                while (fn != null && !(fn instanceof FrameNode) && !isReal(fn)) fn = fn.getNext();
                if (fn instanceof FrameNode fr && fr.type == Opcodes.F_NEW) {
                    List<Object> locals = new ArrayList<>(fr.local);
                    while (locals.size() < capVar) locals.add(Opcodes.TOP);
                    locals.add(Opcodes.INTEGER);
                    fr.local = locals;
                    // Insert cap + maxY check right after ifne
                    InsnList chk = new InsnList();
                    chk.add(new IincInsnNode(capVar, 1));
                    chk.add(new VarInsnNode(Opcodes.ILOAD, capVar));
                    chk.add(new IntInsnNode(Opcodes.SIPUSH, 128));
                    chk.add(new JumpInsnNode(Opcodes.IF_ICMPGT, exitLbl));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getY", "()D", false));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getMaxY", "()I", true));
                    chk.add(new InsnNode(Opcodes.I2D));
                    chk.add(new InsnNode(Opcodes.DCMPG));
                    chk.add(new JumpInsnNode(Opcodes.IFGE, exitLbl));
                    mn.instructions.insert(ifne, chk);
                    // Wait: also check exitLbl's FrameNode has capVar? In F_NEW, exitLbl may have fewer locals — valid in JVM verifier (extra locals simply go out of scope)!
                    return true;
                }
                throw new IllegalStateException("Expected F_NEW FrameNode at AbyssalRuins loopStart");
            }
        }
        throw new IllegalStateException("isUnobstructed not found in AbyssalRuinsStructurePiece");
    }

    static boolean patchAbyssalAltar(ClassNode cn) {
        boolean changed = false;
        // 1. getDefaultName: "block.alexsmobs.capsid" -> "block.alexscaves.abyssal_altar"
        MethodNode gdn = findMethod(cn, "getDefaultName", "()L" + COMP_TYPE + ";");
        for (AbstractInsnNode n : gdn.instructions) {
            if (n instanceof LdcInsnNode l && "block.alexsmobs.capsid".equals(l.cst)) {
                l.cst = "block.alexscaves.abyssal_altar";
                changed = true;
            }
        }
        // 2. loadAdditional: orElse(ItemStack.EMPTY) -> orElse(null)
        MethodNode la = findMethod(cn, "loadAdditional", "(L" + VALUE_INPUT + ";)V");
        for (AbstractInsnNode n = la.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC && f.owner.equals(ITEM_STACK) && f.name.equals("EMPTY")) {
                AbstractInsnNode nxt = nextReal(f);
                if (nxt instanceof MethodInsnNode m && m.owner.equals(OPTIONAL) && m.name.equals("orElse")) {
                    la.instructions.set(f, new InsnNode(Opcodes.ACONST_NULL));
                    changed = true;
                }
            }
        }
        // 3. queueItemDrop: if (this.popStack != null && !this.popStack.isEmpty()) return false;
        MethodNode qid = findMethod(cn, "queueItemDrop", "(L" + ITEM_STACK + ";)Z");
        if (!hasCall(qid, ITEM_STACK, "isEmpty")) {
            qid.instructions.clear();
            qid.tryCatchBlocks.clear();
            LabelNode lblOk = new LabelNode();
            qid.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            qid.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "popStack", "L" + ITEM_STACK + ";"));
            qid.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblOk));
            qid.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            qid.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "popStack", "L" + ITEM_STACK + ";"));
            qid.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            qid.instructions.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
            qid.instructions.add(new InsnNode(Opcodes.ICONST_0));
            qid.instructions.add(new InsnNode(Opcodes.IRETURN));
            qid.instructions.add(lblOk);
            qid.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, ITEM_STACK}, 0, new Object[]{}));
            qid.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            qid.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            qid.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "popStack", "L" + ITEM_STACK + ";"));
            qid.instructions.add(new InsnNode(Opcodes.ICONST_1));
            qid.instructions.add(new InsnNode(Opcodes.IRETURN));
            changed = true;
        }
        // 4. tick: when lastInteracter == null and !drop.isEmpty(), spawn itemEntity instead of deleting!
        MethodNode tick = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        // Find `entity.lastInteracter` IFNULL -> labelBeforeClear; insert spawn itemEntity before clearing popStack
        int spawns = 0;
        for (AbstractInsnNode n : tick.instructions) {
            if (n instanceof MethodInsnNode m && m.name.equals("setDefaultPickUpDelay")) spawns++;
        }
        if (spawns == 1) {
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD && f.name.equals("lastInteracter")) {
                    AbstractInsnNode nxt = nextReal(f);
                    if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                        // Replace jump target to a new else block inserted right before `entity.popStack = null`
                        LabelNode elseLbl = new LabelNode();
                        LabelNode clearLbl = j.label;
                        // Find the ALOAD 3; ACONST_NULL; PUTFIELD popStack right at clearLbl
                        // First check local index of itemEntity (should be 7) and drop (4)
                        int dropVar = -1, itemEntVar = -1;
                        for (AbstractInsnNode s = tick.instructions.getFirst(); s != null; s = s.getNext()) {
                            if (s instanceof MethodInsnNode ms && ms.owner.equals("net/minecraft/world/entity/item/ItemEntity") && ms.name.equals("<init>")) {
                                AbstractInsnNode st = nextReal(ms);
                                if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) itemEntVar = sv.var;
                            }
                            if (s instanceof FieldInsnNode sf && sf.name.equals("popStack") && sf.getOpcode() == Opcodes.GETFIELD) {
                                AbstractInsnNode cp = nextReal(sf);
                                if (cp instanceof MethodInsnNode mcp && mcp.name.equals("copy")) {
                                    AbstractInsnNode st = nextReal(mcp);
                                    if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) dropVar = sv.var;
                                }
                            }
                        }
                        if (dropVar >= 0 && itemEntVar >= 0) {
                            // Find FrameNode at clearLbl to copy exact stack map frame
                            FrameNode clearFr = null;
                            for (AbstractInsnNode s = clearLbl.getNext(); s != null && !isReal(s); s = s.getNext()) {
                                if (s instanceof FrameNode fr) { clearFr = fr; break; }
                            }
                            if (clearFr != null) {
                                InsnList elseCode = new InsnList();
                                elseCode.add(elseLbl);
                                elseCode.add(new FrameNode(Opcodes.F_NEW, clearFr.local.size(), clearFr.local.toArray(), 0, new Object[]{}));
                                elseCode.add(new VarInsnNode(Opcodes.ALOAD, dropVar));
                                elseCode.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                                elseCode.add(new JumpInsnNode(Opcodes.IFNE, clearLbl));
                                elseCode.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                elseCode.add(new VarInsnNode(Opcodes.ALOAD, itemEntVar));
                                elseCode.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "addFreshEntity", "(L" + ENTITY + ";)Z", false));
                                elseCode.add(new InsnNode(Opcodes.POP));
                                elseCode.add(new VarInsnNode(Opcodes.ALOAD, itemEntVar));
                                elseCode.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "setDefaultPickUpDelay", "()V", false));
                                // Also insert GOTO clearLbl right before elseLbl (end of if(lastInteracter!=null) block)
                                InsnList prefix = new InsnList();
                                prefix.add(new JumpInsnNode(Opcodes.GOTO, clearLbl));
                                prefix.add(elseCode);
                                tick.instructions.insertBefore(clearLbl, prefix);
                                j.label = elseLbl;
                                changed = true;
                            }
                        }
                        break;
                    }
                }
            }
        }
        return changed;
    }

    static boolean patchVolcanicCore(ClassNode cn) {
        boolean changed = false;
        // 1. spawnBoss: loop i <= -5, j <= -5 -> i <= 5, j <= 5
        MethodNode sb = findMethod(cn, "spawnBoss", "()Z");
        int fixed = 0;
        for (AbstractInsnNode n = sb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode ii && ii.getOpcode() == Opcodes.ICONST_M1) continue;
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == -5) {
                AbstractInsnNode nxt = nextReal(ii);
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGT) {
                    ii.operand = 5;
                    fixed++;
                    changed = true;
                }
            }
        }
        // 2. tick: guard item shrink, spawnBoss, and spawnTephra(true) with !level.isClientSide()
        MethodNode tick = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        if (!hasCall(tick, LEVEL, "isClientSide")) {
            throw new IllegalStateException("Expected isClientSide in VolcanicCoreBlockEntity.tick");
        }
        // Guard spawnBoss call inside tick: check preceding IS_CLIENT_SIDE? Actually easiest: guard spawnBoss() itself!
        // In spawnBoss(): if (this.level == null || this.level.isClientSide()) return false;
        if (!hasCall(sb, LEVEL, "isClientSide")) {
            LabelNode lblGo = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            g.add(new JumpInsnNode(Opcodes.IFNULL, lblGo));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            LabelNode lblReal = new LabelNode();
            g.add(new JumpInsnNode(Opcodes.IFEQ, lblReal));
            g.add(lblGo);
            g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(lblReal);
            g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            sb.instructions.insert(g);
            changed = true;
        }
        // Also guard spawnTephra(Z)V with if (this.level == null || this.level.isClientSide()) return;
        MethodNode st = findMethod(cn, "spawnTephra", "(Z)V");
        if (!hasCall(st, LEVEL, "isClientSide")) {
            LabelNode lblRet = new LabelNode();
            LabelNode lblReal = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            g.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, lblReal));
            g.add(lblRet);
            g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lblReal);
            g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
            st.instructions.insert(g);
            changed = true;
        }
        return changed;
    }

    static boolean patchGeothermalVent(ClassNode cn) {
        MethodNode mn = findMethod(cn, "particleTick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getClientSidePlayer")) {
                AbstractInsnNode ast = nextReal(m);
                AbstractInsnNode nxt = nextReal(ast);
                if (nxt instanceof VarInsnNode nv && nv.getOpcode() == Opcodes.ALOAD && nextReal(nv) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) return false;
                if (ast instanceof VarInsnNode av && av.getOpcode() == Opcodes.ASTORE) {
                    LabelNode lblOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, av.var));
                    g.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lblOk);
                    g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{LEVEL, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState", cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
                    mn.instructions.insert(av, g);
                    return true;
                }
            }
        }
        throw new IllegalStateException("GeothermalVentBlockEntity.particleTick getClientSidePlayer not found");
    }

    static boolean patchDefaultIntTag(ClassNode cn, String methodName, String desc, String key, int oldDef, int newDef) {
        MethodNode mn = findMethod(cn, methodName, desc);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && key.equals(l.cst)) {
                AbstractInsnNode val = nextReal(l);
                AbstractInsnNode call = nextReal(val);
                if (call instanceof MethodInsnNode m && m.owner.equals(VALUE_INPUT) && m.name.equals("getIntOr")) {
                    if (isIntConst(val, newDef)) return false;
                    if (isIntConst(val, oldDef)) {
                        mn.instructions.set(val, intInsn(newDef));
                        return true;
                    }
                }
            }
        }
        throw new IllegalStateException("Default tag not found: " + cn.name + "." + methodName + " key=" + key);
    }

    static boolean patchNuclearSirenShriek(ClassNode cn) {
        // Move GameEvent.SHRIEK out of client-side block -> server-side check: skip on client, fire on server by flipping IFEQ?
        // Actually `level.gameEvent(GameEvent.SHRIEK, ...)` is at `if (level.isClientSide() && j >= 9 && j % 3 == 0)`.
        // Cleanest: just before `getfield gameEvent`, check `if (!level.isClientSide())` won't run inside isClientSide().
        // Instead, guard the call in-place? No — keep particles on client; fire gameEvent only on server at end of `!level.isClientSide()` block is clean.
        // We already know `entity.age` and `powered` at tick head! Inject `if (!level.isClientSide() && powered && !entity.isRemoved() && entity.age % 18 >= 9 && entity.age % 3 == 0) level.gameEvent(...)`
        // AND NOP the client-side `level.gameEvent(...)` call!
        MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        boolean already = false;
        int gameEventCalls = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode m && m.name.equals("gameEvent")) gameEventCalls++;
            if (n instanceof MethodInsnNode m && m.owner.equals(cn.name) && m.name.equals("isActivated")) {
                // Only our prepended server-side shriek guard calls isActivated inside tick()
                return false;
            }
        }
        if (gameEventCalls == 0) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("gameEvent") && m.owner.equals(LEVEL)) {
                // Walk back to ALOAD 0 before GETSTATIC GameEvent.SHRIEK
                AbstractInsnNode s = prevReal(m);
                while (s != null && !(s instanceof FieldInsnNode f && f.name.equals("SHRIEK"))) s = prevReal(s);
                if (s == null) break;
                AbstractInsnNode aload = prevReal(s);
                if (!(aload instanceof VarInsnNode v && v.var == 0)) break;
                // Remove aload..m inclusive (no labels inside)
                AbstractInsnNode after = m.getNext();
                AbstractInsnNode rem = aload;
                while (rem != after) {
                    AbstractInsnNode nxt = rem.getNext();
                    mn.instructions.remove(rem);
                    rem = nxt;
                }
                changed = true;
                break;
            }
        }
        // Note: firing gameEvent at head of tick when `!level.isClientSide() && powered && !entity.isRemoved() && entity.age % 18 >= 9 && entity.age % 3 == 0`
        if (changed) {
            // Find `int j = entity.age % 18;` right after `if (powered && !entity.isRemoved())` — actually easiest right before `if (level.isClientSide())`? Just insert at RETURN or right after `if (powered && !entity.isRemoved())`.
            // Actually `if (entity.age % 18 >= 9 && entity.age % 3 == 0 && !level.isClientSide() && state.is(ACBlockRegistry.NUCLEAR_SIREN.get()) && state.getValue(POWERED) && !entity.isRemoved())`
            LabelNode lblSkip = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lblSkip));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isRemoved", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lblSkip));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "age", "I"));
            g.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            g.add(new InsnNode(Opcodes.IREM));
            g.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            g.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lblSkip));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "age", "I"));
            g.add(new InsnNode(Opcodes.ICONST_3));
            g.add(new InsnNode(Opcodes.IREM));
            g.add(new JumpInsnNode(Opcodes.IFNE, lblSkip));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isActivated", "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, lblSkip));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/gameevent/GameEvent", "SHRIEK", "Lnet/minecraft/core/Holder$Reference;"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/gameevent/GameEvent$Context", "of", "(Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/level/gameevent/GameEvent$Context;", false));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "gameEvent", "(Lnet/minecraft/core/Holder;L" + BLOCK_POS + ";Lnet/minecraft/world/level/gameevent/GameEvent$Context;)V", false));
            g.add(lblSkip);
            g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{LEVEL, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState", cn.name}, 0, new Object[]{}));
            mn.instructions.insert(g);
        }
        return changed;
    }

    static boolean patchTeslaBulb(ClassNode cn) {
        boolean changed = false;
        // 1. getExplodeProgress: (prev + (cur - prev) * pt) * 0.1F
        MethodNode gep = findMethod(cn, "getExplodeProgress", "(F)F");
        // Original: aload_0; prev; aload_0; cur; aload_0; prev; fsub; fload_1; fmul; ldc 0.1f; fmul; fadd; freturn
        // Fixed:    aload_0; prev; aload_0; cur; aload_0; prev; fsub; fload_1; fmul; fadd; ldc 0.1f; fmul; freturn
        AbstractInsnNode fadd = null, ldc01 = null, fmul01 = null;
        for (AbstractInsnNode n = gep.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof Float fv && Math.abs(fv - 0.1f) < 1e-6f) {
                ldc01 = l;
                fmul01 = nextReal(l);
                fadd = nextReal(fmul01);
                break;
            }
        }
        if (ldc01 != null && fmul01 != null && fadd != null && fmul01.getOpcode() == Opcodes.FMUL && fadd.getOpcode() == Opcodes.FADD) {
            gep.instructions.remove(ldc01);
            gep.instructions.remove(fmul01);
            InsnList end = new InsnList();
            end.add(new LdcInsnNode(0.1f));
            end.add(new InsnNode(Opcodes.FMUL));
            gep.instructions.insert(fadd, end);
            changed = true;
        }
        // 2. tick: guard level.setBlockAndUpdate(blockPos, AIR) with if (!level.isClientSide())
        MethodNode tick = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setBlockAndUpdate")) {
                AbstractInsnNode prev = prevReal(m);
                AbstractInsnNode p2 = prevReal(prev);
                AbstractInsnNode p3 = prevReal(p2);
                AbstractInsnNode p4 = prevReal(p3); // aload 0 (level)
                if (p4 instanceof VarInsnNode vl && vl.var == 0) {
                    AbstractInsnNode chk = prevReal(p4);
                    // Check if already guarded by isClientSide -> IFNE
                    if (chk instanceof JumpInsnNode) break;
                    // Find frame right after m? Actually just jump around setBlockAndUpdate!
                    // Look at bytecode: setBlockAndUpdate is followed by `if (!level.isClientSide()) { explode } return;`
                    LabelNode lblSkip = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFNE, lblSkip));
                    tick.instructions.insertBefore(p4, g);
                    // Determine exact F_NEW locals at p4 by scanning backwards to nearest FrameNode
                    Object[] locals = findLocals(tick, p4, new Object[]{LEVEL, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState", cn.name});
                    InsnList aft = new InsnList();
                    aft.add(lblSkip);
                    aft.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                    tick.instructions.insert(m.getNext().getOpcode() == Opcodes.POP ? m.getNext() : m, aft);
                    changed = true;
                }
                break;
            }
        }
        return changed;
    }

    static Object[] findLocals(MethodNode mn, AbstractInsnNode before, Object[] fallback) {
        for (AbstractInsnNode c = before; c != null; c = c.getPrevious()) {
            if (c instanceof FrameNode fr && fr.type == Opcodes.F_NEW) {
                return fr.local.toArray();
            }
        }
        return fallback;
    }

    static boolean guardSetBlockClientSide(ClassNode cn, String methodName, String desc, int levelVar, String callName) {
        MethodNode mn = findMethod(cn, methodName, desc);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals(callName) && m.owner.equals(LEVEL)) {
                // Skip if preceded by `!level.isClientSide()` guard label we added (check for exact marker? Check if already inside `!isClientSide`)
                // Guard only the exact invocations in CopperValveBlockEntity.tick, ConfectionOvenBlockEntity.tick, EnigmaticEngineBlockEntity.assembleSubmarine
                // Better: wrap entire method or exact call via check
                break;
            }
        }
        return changed;
    }

    static boolean patchCopperValve(ClassNode cn) {
        // Wrap the two `if (... && turned) { setBlockAndUpdate... updateNeighborsAt... }` blocks by guarding with `if (level.isClientSide()) return;` right before the first `entity.movingDown` check after downProgress update!
        MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        if (hasCall(mn, LEVEL, "isClientSide")) return false;
        // Count setBlockAndUpdate calls; there are 2 at the tail of tick()
        int count = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode m && m.name.equals("setBlockAndUpdate")) count++;
        }
        if (count != 2) throw new IllegalStateException("CopperValveBlockEntity.tick expected 2 setBlockAndUpdate, got " + count);
        // Find the FIRST `GETFIELD movingDown` after `LDC 0.5f; FSUB; PUTFIELD downProgress`
        boolean seenSub = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTFIELD && f.name.equals("downProgress")) {
                AbstractInsnNode p = prevReal(f);
                if (p != null && p.getOpcode() == Opcodes.FSUB) seenSub = true;
            }
            if (seenSub && n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD && f.name.equals("movingDown")) {
                AbstractInsnNode al = prevReal(f);
                if (al instanceof VarInsnNode v && v.var == 3) {
                    // Check if already guarded
                    AbstractInsnNode pv = prevReal(al);
                    if (pv instanceof MethodInsnNode || (pv instanceof FrameNode)) {
                        // check if prevReal of label is IFNE? Better: check if we see isClientSide between downProgress and here
                        boolean already = false;
                        for (AbstractInsnNode x = al.getPrevious(); x != null; x = x.getPrevious()) {
                            if (x instanceof FieldInsnNode xf && xf.name.equals("downProgress")) break;
                            if (x instanceof MethodInsnNode xm && xm.name.equals("isClientSide")) { already = true; break; }
                        }
                        if (already) return false;
                    }
                    // Insert right at start of block (after FrameNode if any right before al):
                    LabelNode lblServer = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFEQ, lblServer));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lblServer);
                    Object[] locals = findLocals(mn, al, new Object[]{LEVEL, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState", cn.name});
                    g.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                    mn.instructions.insertBefore(al, g);
                    return true;
                }
            }
        }
        throw new IllegalStateException("CopperValveBlockEntity.tick anchor not found");
    }

    static boolean patchConfectionOven(ClassNode cn) {
        // Guard makeGingerbreadMen() with `if (this.level == null || this.level.isClientSide()) return;`
        // and guard `level.setBlock(blockPos, ..., 3)` in tick() with `!level.isClientSide()`
        boolean changed = false;
        MethodNode mg = findMethod(cn, "makeGingerbreadMen", "()V");
        if (!hasCall(mg, LEVEL, "isClientSide")) {
            LabelNode lblRet = new LabelNode();
            LabelNode lblGo = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            g.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, lblGo));
            g.add(lblRet);
            g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lblGo);
            g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            mg.instructions.insert(g);
            changed = true;
        }
        MethodNode tick = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";)V");
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setBlock") && m.owner.equals(LEVEL)) {
                // Find the IF_ICMPEQ right before setBlock (cookState != targetCookState)
                AbstractInsnNode br = prevReal(m);
                while (br != null && !(br instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPEQ)) br = prevReal(br);
                if (br == null) break;
                // Check if already guarded right after br
                AbstractInsnNode a1 = nextReal(br);
                if (a1 instanceof VarInsnNode av && av.var == 0) {
                    AbstractInsnNode a2 = nextReal(a1);
                    if (a2 instanceof MethodInsnNode am && am.name.equals("isClientSide")) break;
                }
                JumpInsnNode j = (JumpInsnNode) br;
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, j.label));
                tick.instructions.insert(br, g);
                changed = true;
                break;
            }
        }
        return changed;
    }

    static boolean patchEnigmaticEngine(ClassNode cn) {
        // In attemptAssembly(): skip setBlockAndUpdate(AIR) on client by jumping to the existing `ifeq 209` target!
        MethodNode mn = findMethod(cn, "attemptAssembly", "()Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setBlockAndUpdate") && m.owner.equals(LEVEL)) {
                AbstractInsnNode br = prevReal(m);
                while (br != null && !(br instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ)) br = prevReal(br);
                if (!(br instanceof JumpInsnNode ifeq)) throw new IllegalStateException("EnigmaticEngine ifeq not found");
                AbstractInsnNode a1 = nextReal(ifeq);
                if (a1 instanceof VarInsnNode v && v.var == 0) {
                    AbstractInsnNode a2 = nextReal(a1);
                    AbstractInsnNode a3 = nextReal(a2);
                    if (a3 instanceof MethodInsnNode am && am.name.equals("isClientSide")) return false;
                }
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, ifeq.label));
                mn.instructions.insert(ifeq, g);
                return true;
            }
        }
        throw new IllegalStateException("EnigmaticEngineBlockEntity setBlockAndUpdate not found");
    }

    static boolean patchWatcherEntity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onPossessionKeyPacket", "(L" + ENTITY + ";I)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("equals")) {
                AbstractInsnNode p2 = prevReal(m);
                AbstractInsnNode p1 = prevReal(p2);
                if (p1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3) {
                    AbstractInsnNode pv = prevReal(p1);
                    if (pv instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) return false;
                    JumpInsnNode ifeq = (JumpInsnNode) nextReal(m);
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    g.add(new JumpInsnNode(Opcodes.IFNULL, ifeq.label));
                    mn.instructions.insertBefore(p1, g);
                    return true;
                }
            }
        }
        throw new IllegalStateException("WatcherEntity.onPossessionKeyPacket equals not found");
    }

    static boolean patchWatcherMoveController(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        boolean changed = false;
        // 1. Remove dead `Vec3 ed = Vec3.atCenterOf(this.mob.getNavigation().getTargetPos());`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getTargetPos")) {
                AbstractInsnNode atc = nextReal(m);
                AbstractInsnNode ast = nextReal(atc);
                AbstractInsnNode start = prevReal(m);
                while (start != null && !(start instanceof VarInsnNode v && v.var == 0)) start = prevReal(start);
                if (start != null && atc instanceof MethodInsnNode matc && matc.name.equals("atCenterOf") && ast instanceof VarInsnNode av && av.getOpcode() == Opcodes.ASTORE) {
                    // Replace with `ACONST_NULL; ASTORE av.var` so local slot frame stays valid with zero impact!
                    AbstractInsnNode rem = start;
                    while (rem != ast) {
                        AbstractInsnNode nxt = rem.getNext();
                        mn.instructions.remove(rem);
                        rem = nxt;
                    }
                    mn.instructions.insertBefore(ast, new InsnNode(Opcodes.ACONST_NULL));
                    changed = true;
                }
                break;
            }
        }
        // 2. Guard `d0 < 1.0E-5` -> return right after `double d0 = vector3d.length(); dstore d0`
        if (!hasLdc(mn, 1.0E-5)) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/phys/Vec3") && m.name.equals("length")) {
                    AbstractInsnNode st = nextReal(m);
                    if (st instanceof VarInsnNode dv && dv.getOpcode() == Opcodes.DSTORE) {
                        LabelNode lblOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.DLOAD, dv.var));
                        g.add(new LdcInsnNode(1.0E-5));
                        g.add(new InsnNode(Opcodes.DCMPL));
                        g.add(new JumpInsnNode(Opcodes.IFGE, lblOk));
                        g.add(new InsnNode(Opcodes.RETURN));
                        g.add(lblOk);
                        Object[] locals = {cn.name, "net/minecraft/world/phys/Vec3", Opcodes.DOUBLE, "net/minecraft/world/phys/Vec3", Opcodes.DOUBLE};
                        g.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                        mn.instructions.insert(st, g);
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    static boolean patchTremorzilla(ClassNode cn) {
        boolean changed = false;
        // 1. hurtEntitiesAround: assign returned immutable AABB from setMinY/setMaxY
        MethodNode hea = findMethod(cn, "hurtEntitiesAround", "(Lnet/minecraft/world/phys/Vec3;FFFZZZ)Z");
        for (AbstractInsnNode n = hea.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && (m.name.equals("setMinY") || m.name.equals("setMaxY")) && m.owner.equals("net/minecraft/world/phys/AABB")) {
                AbstractInsnNode nxt = nextReal(m);
                if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                    // Find aabb local var right before setMinY/setMaxY (ALOAD v; ...; INVOKEVIRTUAL setMinY)
                    AbstractInsnNode back = prevReal(m);
                    while (back != null && !(back instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var != 0)) back = prevReal(back);
                    if (back instanceof VarInsnNode v) {
                        hea.instructions.set(nxt, new VarInsnNode(Opcodes.ASTORE, v.var));
                        changed = true;
                    }
                }
            }
        }
        // 2. knockbackTarget: replace `this` -> `target` (safe LivingEntity cast for onLivingKnockBack / getAttributeValue)
        MethodNode kt = findMethod(cn, "knockbackTarget", "(L" + ENTITY + ";DDDZ)V");
        if (!hasCall(kt, ENTITY, "getDeltaMovement")) {
            // Rewrite cleanly via explicit helper logic right in knockbackTarget:
            // if (target instanceof LivingEntity living) { ... } else simple Entity knockback!
            kt.instructions.clear();
            kt.tryCatchBlocks.clear();
            LabelNode lblNotLiving = new LabelNode();
            LabelNode lblAfterEvent = new LabelNode();
            LabelNode lblSkipRes = new LabelNode();
            LabelNode lblRet = new LabelNode();
            LabelNode lblNotGround = new LabelNode();
            LabelNode lblSetVel = new LabelNode();
            // locals: 0=this, 1=target, 2=d_str, 4=dx, 6=dz, 8=ignoreRes, 9=event/living, 10=vec3, 11=vec31
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIVING));
            kt.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lblNotLiving));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            kt.instructions.add(new InsnNode(Opcodes.D2F));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/CommonHooks", "onLivingKnockBack",
                "(L" + LIVING + ";FDD)Lnet/neoforged/neoforge/event/entity/living/LivingKnockBackEvent;", false));
            kt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingKnockBackEvent", "isCanceled", "()Z", false));
            kt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lblRet));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingKnockBackEvent", "getStrength", "()F", false));
            kt.instructions.add(new InsnNode(Opcodes.F2D));
            kt.instructions.add(new VarInsnNode(Opcodes.DSTORE, 2));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingKnockBackEvent", "getRatioX", "()D", false));
            kt.instructions.add(new VarInsnNode(Opcodes.DSTORE, 4));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/living/LivingKnockBackEvent", "getRatioZ", "()D", false));
            kt.instructions.add(new VarInsnNode(Opcodes.DSTORE, 6));
            kt.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
            kt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lblSkipRes));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            kt.instructions.add(new InsnNode(Opcodes.DCONST_1));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/ai/attributes/Attributes", "KNOCKBACK_RESISTANCE", "Lnet/minecraft/core/Holder;"));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getAttributeValue", "(Lnet/minecraft/core/Holder;)D", false));
            kt.instructions.add(new InsnNode(Opcodes.DSUB));
            kt.instructions.add(new InsnNode(Opcodes.DMUL));
            kt.instructions.add(new VarInsnNode(Opcodes.DSTORE, 2));
            kt.instructions.add(new JumpInsnNode(Opcodes.GOTO, lblAfterEvent));
            kt.instructions.add(lblNotLiving);
            kt.instructions.add(lblSkipRes);
            kt.instructions.add(lblAfterEvent);
            kt.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, ENTITY, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            kt.instructions.add(new InsnNode(Opcodes.DCONST_0));
            kt.instructions.add(new InsnNode(Opcodes.DCMPG));
            kt.instructions.add(new JumpInsnNode(Opcodes.IFLE, lblRet));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new InsnNode(Opcodes.ICONST_1));
            kt.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ENTITY, "needsSync", "Z"));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getDeltaMovement", "()Lnet/minecraft/world/phys/Vec3;", false));
            kt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
            kt.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
            kt.instructions.add(new InsnNode(Opcodes.DUP));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
            kt.instructions.add(new InsnNode(Opcodes.DCONST_0));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "normalize", "()Lnet/minecraft/world/phys/Vec3;", false));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "scale", "(D)Lnet/minecraft/world/phys/Vec3;", false));
            kt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
            kt.instructions.add(new LdcInsnNode(2.0));
            kt.instructions.add(new InsnNode(Opcodes.DDIV));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
            kt.instructions.add(new InsnNode(Opcodes.DSUB));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "onGround", "()Z", false));
            kt.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lblNotGround));
            kt.instructions.add(new LdcInsnNode(0.4));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
            kt.instructions.add(new LdcInsnNode(2.0));
            kt.instructions.add(new InsnNode(Opcodes.DDIV));
            kt.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            kt.instructions.add(new InsnNode(Opcodes.DADD));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            kt.instructions.add(new JumpInsnNode(Opcodes.GOTO, lblSetVel));
            kt.instructions.add(lblNotGround);
            kt.instructions.add(new FrameNode(Opcodes.F_NEW, 9,
                new Object[]{cn.name, ENTITY, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.TOP, "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/Vec3"},
                2, new Object[]{ENTITY, Opcodes.DOUBLE}));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
            kt.instructions.add(lblSetVel);
            kt.instructions.add(new FrameNode(Opcodes.F_NEW, 9,
                new Object[]{cn.name, ENTITY, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.TOP, "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/Vec3"},
                3, new Object[]{ENTITY, Opcodes.DOUBLE, Opcodes.DOUBLE}));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
            kt.instructions.add(new LdcInsnNode(2.0));
            kt.instructions.add(new InsnNode(Opcodes.DDIV));
            kt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
            kt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
            kt.instructions.add(new InsnNode(Opcodes.DSUB));
            kt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "setDeltaMovement", "(DDD)V", false));
            kt.instructions.add(lblRet);
            kt.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{cn.name, ENTITY, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
            kt.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        return changed;
    }

    static boolean patchOceanTrench(ClassNode cn) {
        MethodNode mn = findMethod(cn, "postProcess", "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/levelgen/structure/BoundingBox;Lnet/minecraft/world/level/ChunkPos;L" + BLOCK_POS + ";)V");
        // Look for `if (flag) replaceBiomes(...)` right before `iinc x, 1` (inside outer loop). Move it AFTER outer loop exit.
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("replaceBiomes")) {
                AbstractInsnNode after = nextReal(m);
                if (after instanceof IincInsnNode) {
                    // Check if already neutralized (iconst_0; ifeq ...)
                    AbstractInsnNode chk = prevReal(m);
                    while (chk != null && !(chk instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ)) chk = prevReal(chk);
                    if (chk != null && isIntConst(prevReal(chk), 0)) return false;
                    // Find `iload flag; ifeq lblAfterRb` right before replaceBiomes
                    AbstractInsnNode start = prevReal(m);
                    while (start != null && !(start instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD)) start = prevReal(start);
                    // Wait: verify `after` is outer loop iinc (followed by goto loopCond) and loopCond jumps to RETURN
                    AbstractInsnNode gt = nextReal(after);
                    if (!(gt instanceof JumpInsnNode gj && gj.getOpcode() == Opcodes.GOTO)) return false;
                    // Find final RETURN label
                    AbstractInsnNode ret = mn.instructions.getLast();
                    while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
                    if (ret == null) return false;
                    // Extract [start..m] and insert right before ret (with own guard!)
                    int flagVar = ((VarInsnNode) start).var;
                    // Keep original frame structure completely intact: turn `if (flag)` inside loop into `if (false)`
                    // (keeps `ifeq 607` + both surrounding FrameNodes 100% valid with zero frame-offset drift!),
                    // then run `if (flag) replaceBiomes(...)` once right before the final RETURN.
                    mn.instructions.set(start, new InsnNode(Opcodes.ICONST_0));
                    // Insert guarded replaceBiomes right before final RETURN
                    LabelNode lblDone = new LabelNode();
                    InsnList moved = new InsnList();
                    moved.add(new VarInsnNode(Opcodes.ILOAD, flagVar));
                    moved.add(new JumpInsnNode(Opcodes.IFEQ, lblDone));
                    moved.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    moved.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    moved.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexmodguy/alexscaves/server/level/biome/ACBiomeRegistry", "ABYSSAL_CHASM", "Lnet/minecraft/resources/ResourceKey;"));
                    moved.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                    moved.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "replaceBiomes", "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/resources/ResourceKey;I)V", false));
                    moved.add(lblDone);
                    moved.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
                    mn.instructions.insertBefore(ret, moved);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("OceanTrenchStructurePiece.replaceBiomes not found");
    }

    static boolean patchDrainBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findHighestWater", "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_POS + ";");
        if (hasCall(mn, "java/util/HashSet", "add")) return false;
        // Allocate visited HashSet<BlockPos> at maxLocals; add `pos` initially; before `queue.add(new BlockStep(blockpos1, j + 1))` guard `if (visited.add(blockpos1))`
        int visitedVar = mn.maxLocals;
        mn.maxLocals = visitedVar + 1;
        // Wait: all FrameNodes inside findHighestWater must include visitedVar!
        LabelNode lblFirstFrame = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fr && fr.type == Opcodes.F_NEW) {
                List<Object> loc = new ArrayList<>(fr.local);
                while (loc.size() < visitedVar) loc.add(Opcodes.TOP);
                loc.add("java/util/HashSet");
                fr.local = loc;
            }
        }
        // Init visited right at head of method and add pos (local 2)
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        init.add(new VarInsnNode(Opcodes.ASTORE, visitedVar));
        init.add(new VarInsnNode(Opcodes.ALOAD, visitedVar));
        init.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        init.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(init);
        // Find `if (j < maxDist) queue.add(new BlockStep(blockpos1, j + 1))`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/util/Queue") && m.name.equals("add")) {
                AbstractInsnNode p = prevReal(m);
                while (p != null && !(p instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE)) p = prevReal(p);
                if (p instanceof JumpInsnNode j) {
                    // Find blockpos1 local var (argument right after `new BlockStep; dup; aload blockpos1`)
                    int bp1Var = -1;
                    for (AbstractInsnNode s = p; s != m; s = s.getNext()) {
                        if (s instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.contains("BlockStep")) {
                            AbstractInsnNode dup = nextReal(t);
                            AbstractInsnNode al = nextReal(dup);
                            if (al instanceof VarInsnNode vv && vv.getOpcode() == Opcodes.ALOAD) bp1Var = vv.var;
                            break;
                        }
                    }
                    if (bp1Var < 0) throw new IllegalStateException("DrainBlock bp1Var not found");
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, visitedVar));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, bp1Var));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insert(j, chk);
                    return true;
                }
            }
        }
        throw new IllegalStateException("DrainBlock queue.add not found");
    }

    static boolean removeSetDirtyOnRead(ClassNode cn, String methodName, String desc) {
        MethodNode mn = findMethod(cn, methodName, desc);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setDirty")) {
                AbstractInsnNode prev = prevReal(m);
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                    mn.instructions.remove(prev);
                    mn.instructions.remove(m);
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchVoidBeingCloudParticle(ClassNode cn) {
        MethodNode mn = findMethod(cn, "remove", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC && f.name.equals("currentlyUsedTextures")) {
                AbstractInsnNode sub = prevReal(f);
                AbstractInsnNode one = prevReal(sub);
                AbstractInsnNode get = prevReal(one);
                if (sub.getOpcode() == Opcodes.ISUB && isIntConst(one, 1) && get instanceof FieldInsnNode gf && gf.getOpcode() == Opcodes.GETSTATIC) {
                    mn.instructions.remove(get);
                    mn.instructions.remove(one);
                    mn.instructions.remove(sub);
                    mn.instructions.remove(f);
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchCaveBiomeMapWorldWorker(ClassNode cn) {
        MethodNode mn = findMethod(cn, "calculateBiomeCenter", "(L" + BLOCK_POS + ";)L" + BLOCK_POS + ";");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(BLOCK_POS) && m.name.equals("atY")) {
                // Check if already adding biomeCorner.getY()
                if (hasCall(mn, BLOCK_POS, "getY")) return false;
                // Find the argument right after `ALOAD 1` (biomeCorner) before `atY`:
                // biomeCorner.atY((int)Math.floor(biomeUp * 0.25F) - biomeDown)
                // Insert `ALOAD 1; INVOKEVIRTUAL BlockPos.getY()I; IADD;` right before atY!
                InsnList add = new InsnList();
                add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
                add.add(new InsnNode(Opcodes.IADD));
                mn.instructions.insertBefore(m, add);
                return true;
            }
        }
        throw new IllegalStateException("CaveBiomeMapWorldWorker.atY not found");
    }

    static boolean patchBeholderRotateMessage(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$handle$0", "(L" + PAYLOAD_CTX + ";L" + cn.name + ";)V");
        // Check if already guarded
        int ifnulls = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) ifnulls++;
        }
        if (ifnulls >= 3) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getCurrentServer")) {
                AbstractInsnNode gl = nextReal(m);
                while (gl != null && !(gl instanceof MethodInsnNode mm && mm.name.equals("getLevel"))) gl = nextReal(gl);
                if (gl == null) throw new IllegalStateException("getLevel not found in BeholderRotateMessage");
                AbstractInsnNode ast = nextReal(gl);
                // Replace the body after `playerSided != null` safely:
                LabelNode lblRet = new LabelNode();
                LabelNode lblOk = new LabelNode();
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()Lnet/minecraft/world/entity/player/Player;", true));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/server/ServerLifecycleHooks", "getCurrentServer", "()Lnet/minecraft/server/MinecraftServer;", false));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()L" + LEVEL + ";", false));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getLevel", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                mn.instructions.add(lblRet);
                mn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{PAYLOAD_CTX, cn.name}, 0, new Object[]{}));
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                return true;
            }
        }
        return false;
    }

    static boolean patchPropertiesMessage(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$handle$0", "(L" + PAYLOAD_CTX + ";L" + cn.name + ";)V");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPNE) return false;
        }
        // Look for `context.player().level().getEntity(message.entityID); astore e; aload e; instanceof LivingEntity; ifeq ret`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.INSTANCEOF && t.desc.equals(LIVING)) {
                AbstractInsnNode br = nextReal(t);
                AbstractInsnNode eLoad = prevReal(t);
                if (br instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ && eLoad instanceof VarInsnNode ev) {
                    // Check context.player() != null and e == context.player()
                    // Note: parameter order in lambda$handle$0 can be (ctx, msg) or (msg, ctx); detect ctx slot from desc!
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, ev.var));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()Lnet/minecraft/world/entity/player/Player;", true));
                    g.add(new JumpInsnNode(Opcodes.IF_ACMPNE, j.label));
                    mn.instructions.insertBefore(eLoad, g);
                    // Wait: also guard context.player() == null at start of else branch? (if ctx.player() == null, getEntity wouldn't run)
                    return true;
                }
            }
        }
        throw new IllegalStateException("PropertiesMessage instanceof LivingEntity not found");
    }

    static MethodNode findHandleLambda(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$handle$")) return mn;
        }
        return findMethod(cn, "handle", "(L" + cn.name + ";L" + PAYLOAD_CTX + ";)V");
    }

    static int ctxLocalIndex(MethodNode mn) {
        Type[] args = Type.getArgumentTypes(mn.desc);
        for (int i = 0; i < args.length; i++) {
            if (args[i].getInternalName().equals(PAYLOAD_CTX)) return i;
        }
        throw new IllegalStateException("IPayloadContext arg not found in " + mn.name + mn.desc);
    }

    static boolean patchSelfEntityGuard(ClassNode cn, String targetField, String msgType) {
        MethodNode mn = findHandleLambda(cn);
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) return false;
        }
        // Find `getEntity(...)` -> ASTORE entVar; guard `if (entVar != playerVar) return;`
        int ctxVar = ctxLocalIndex(mn);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getEntity") && m.owner.equals(LEVEL)) {
                AbstractInsnNode ast = nextReal(m);
                if (ast instanceof VarInsnNode ev && ev.getOpcode() == Opcodes.ASTORE) {
                    // Find playerVar (the local assigned from context.player())
                    int playerVar = -1;
                    for (AbstractInsnNode s = mn.instructions.getFirst(); s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode pm && pm.name.equals("player") && pm.owner.equals(PAYLOAD_CTX)) {
                            AbstractInsnNode ps = nextReal(pm);
                            if (ps instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ASTORE) { playerVar = pv.var; break; }
                        }
                    }
                    if (playerVar < 0) throw new IllegalStateException("playerVar not found in " + cn.name);
                    LabelNode lblOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, ev.var));
                    g.add(new VarInsnNode(Opcodes.ALOAD, playerVar));
                    g.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lblOk));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lblOk);
                    Object[] locals = findLocals(mn, ast, new Object[]{});
                    // Ensure playerVar and ev.var exist in locals frame
                    List<Object> loc = new ArrayList<>(Arrays.asList(locals));
                    while (loc.size() <= Math.max(ev.var, playerVar)) loc.add(Opcodes.TOP);
                    if (loc.get(ev.var) == Opcodes.TOP) loc.set(ev.var, ENTITY);
                    if (loc.get(playerVar) == Opcodes.TOP) loc.set(playerVar, "net/minecraft/world/entity/player/Player");
                    // Build clean exact frame from method args + playerVar + ev.var
                    Type[] args = Type.getArgumentTypes(mn.desc);
                    List<Object> exact = new ArrayList<>();
                    for (Type t : args) exact.add(t.getInternalName());
                    while (exact.size() <= Math.max(ev.var, playerVar)) exact.add(Opcodes.TOP);
                    exact.set(playerVar, "net/minecraft/world/entity/player/Player");
                    exact.set(ev.var, ENTITY);
                    g.add(new FrameNode(Opcodes.F_NEW, exact.size(), exact.toArray(), 0, new Object[]{}));
                    mn.instructions.insert(ast, g);
                    return true;
                }
            }
        }
        throw new IllegalStateException("getEntity not found in " + cn.name + "." + mn.name);
    }

    static boolean patchUpdateItemTagMessage(ClassNode cn) {
        MethodNode mn = findHandleLambda(cn);
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) return false;
        }
        int ctxVar = ctxLocalIndex(mn);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getEntity") && m.owner.equals(LEVEL)) {
                AbstractInsnNode ast = nextReal(m);
                if (ast instanceof VarInsnNode ev && ev.getOpcode() == Opcodes.ASTORE) {
                    int playerVar = -1;
                    for (AbstractInsnNode s = mn.instructions.getFirst(); s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode pm && pm.name.equals("player") && pm.owner.equals(PAYLOAD_CTX)) {
                            AbstractInsnNode ps = nextReal(pm);
                            if (ps instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ASTORE) { playerVar = pv.var; break; }
                        }
                    }
                    LabelNode lblOk = new LabelNode();
                    Type[] args = Type.getArgumentTypes(mn.desc);
                    List<Object> exact = new ArrayList<>();
                    for (Type t : args) exact.add(t.getInternalName());
                    while (exact.size() <= Math.max(ev.var, playerVar)) exact.add(Opcodes.TOP);
                    exact.set(playerVar, "net/minecraft/world/entity/player/Player");
                    exact.set(ev.var, ENTITY);
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, ctxVar));
                    g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "flow", "()Lnet/minecraft/network/protocol/PacketFlow;", true));
                    g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/protocol/PacketFlow", "isClientbound", "()Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
                    g.add(new VarInsnNode(Opcodes.ALOAD, ev.var));
                    g.add(new VarInsnNode(Opcodes.ALOAD, playerVar));
                    g.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lblOk));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lblOk);
                    g.add(new FrameNode(Opcodes.F_NEW, exact.size(), exact.toArray(), 0, new Object[]{}));
                    mn.instructions.insert(ast, g);
                    return true;
                }
            }
        }
        throw new IllegalStateException("UpdateItemTagMessage getEntity not found");
    }

    static boolean patchSpelunkeryTableMenu(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onMessageFromScreen", "(Lnet/minecraft/world/entity/player/Player;Z)V");
        if (hasCall(mn, ITEM_STACK, "is")) {
            // Check if CAVE_TABLET already checked inside onMessageFromScreen
            if (hasFieldRef(mn, "com/github/alexmodguy/alexscaves/server/item/ACItemRegistry", "CAVE_TABLET")) {
                // Upgrade prior ABI bug: ItemStack.is(Item)Z -> TypedInstance.is(Object)Z
                boolean fixed = false;
                for (AbstractInsnNode n : mn.instructions) {
                    if (n instanceof MethodInsnNode m && m.owner.equals(ITEM_STACK) && m.name.equals("is")
                        && m.desc.equals("(Lnet/minecraft/world/item/Item;)Z")) {
                        m.desc = "(Ljava/lang/Object;)Z";
                        fixed = true;
                    }
                }
                return fixed;
            }
        }
        // Prepend: if (pass && (!this.getSlot(0).getItem().is(ACItemRegistry.CAVE_TABLET.get()) || !this.getSlot(1).getItem().is(Items.PAPER))) return;
        LabelNode lblPassCheck = new LabelNode();
        LabelNode lblFail = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ILOAD, 2));
        g.add(new JumpInsnNode(Opcodes.IFEQ, lblPassCheck));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new InsnNode(Opcodes.ICONST_0));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSlot", "(I)Lnet/minecraft/world/inventory/Slot;", false));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "getItem", "()L" + ITEM_STACK + ";", false));
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexmodguy/alexscaves/server/item/ACItemRegistry", "CAVE_TABLET", "L" + DEF_HOLDER + ";"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "get", "()Ljava/lang/Object;", false));
        g.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, lblFail));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new InsnNode(Opcodes.ICONST_1));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSlot", "(I)Lnet/minecraft/world/inventory/Slot;", false));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "getItem", "()L" + ITEM_STACK + ";", false));
        g.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "PAPER", "Lnet/minecraft/world/item/Item;"));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lblPassCheck));
        g.add(lblFail);
        g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", Opcodes.INTEGER}, 0, new Object[]{}));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lblPassCheck);
        g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.insert(g);
        return true;
    }

    static boolean patchWebHelper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getURLContents", "(Ljava/lang/String;Ljava/lang/String;)Ljava/io/BufferedReader;");
        boolean changed = false;
        // 1. Add 3000ms connect/read timeouts right after openConnection()
        if (!hasCall(mn, "java/net/URLConnection", "setConnectTimeout")) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("openConnection")) {
                    AbstractInsnNode ast = nextReal(m);
                    if (ast instanceof VarInsnNode cv && cv.getOpcode() == Opcodes.ASTORE) {
                        InsnList t = new InsnList();
                        t.add(new VarInsnNode(Opcodes.ALOAD, cv.var));
                        t.add(new IntInsnNode(Opcodes.SIPUSH, 3000));
                        t.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/URLConnection", "setConnectTimeout", "(I)V", false));
                        t.add(new VarInsnNode(Opcodes.ALOAD, cv.var));
                        t.add(new IntInsnNode(Opcodes.SIPUSH, 3000));
                        t.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/URLConnection", "setReadTimeout", "(I)V", false));
                        mn.instructions.insert(ast, t);
                        changed = true;
                        break;
                    }
                }
            }
        }
        // 2. Remove broken `.getClass()` before `.getClassLoader()`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/lang/Object") && m.name.equals("getClass")) {
                AbstractInsnNode nxt = nextReal(m);
                if (nxt instanceof MethodInsnNode m2 && m2.name.equals("getClassLoader")) {
                    mn.instructions.remove(m);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        int pending = 0;

        // Emit helper
        Path helperPath = dir.resolve("OUT_" + HELPER.replace('/', '_') + ".class");
        if (!Files.exists(dir.resolve("IN_" + HELPER.replace('/', '_') + ".class"))) {
            pending++;
            if (!checkOnly) Files.write(helperPath, emitHelper());
        } else {
            byte[] want = emitHelper();
            byte[] cur = Files.readAllBytes(dir.resolve("IN_" + HELPER.replace('/', '_') + ".class"));
            if (!Arrays.equals(want, cur)) {
                pending++;
                if (!checkOnly) Files.write(helperPath, want);
            }
        }

        Map<String, String> fakeKeys = Map.ofEntries(
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/BeholderEyeEntity.class", "UsingPlayerUUID:UUID"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/CandyCaneHookEntity.class", "HookedEntityUUID:UUID"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/DinosaurSpiritEntity.class", "UsingPlayerUUID:UUID"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/MeltedCaramelEntity.class", "DespawnsIn:INT"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/SpinningPeppermintEntity.class", "DespawnsIn:INT"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/SubmarineEntity.class", "OxidizeTime:INT,DamageSustained:DOUBLE"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/SugarStaffHexEntity.class", "DespawnsIn:INT"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/item/WaveEntity.class", "Lifespan:INT"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/living/DeepOneBaseEntity.class", "ConchUUID:UUID"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/living/GummyBearEntity.class", "DigestingEffect:STRING"),
            Map.entry("com/github/alexmodguy/alexscaves/server/entity/living/GumWormEntity.class", "CandyCavityHome:LONG")
        );

        List<String> targets = new ArrayList<>();
        try (var ds = Files.list(dir)) {
            for (Path p : ds.toList()) {
                String nm = p.getFileName().toString();
                if (nm.startsWith("IN_") && nm.endsWith(".class") && !nm.equals("IN_" + HELPER.replace('/', '_') + ".class")) {
                    targets.add(nm.substring(3));
                }
            }
        }
        Collections.sort(targets);
        for (String flat : targets) {
            Path inP = dir.resolve("IN_" + flat);
            String entry = flat.replace('_', '/');
            // Recover exact entry name via index file
            ClassNode cn = readClass(Files.readAllBytes(inP));
            String clsFile = cn.name + ".class";
            boolean mod = switch (clsFile) {
                case "com/github/alexthe666/citadel/Citadel.class" -> patchCitadelInit(cn);
                case "com/github/alexthe666/citadel/mixin/LivingEntityMixin.class" -> patchLivingEntityMixin(cn);
                case "com/github/alexmodguy/alexscaves/server/entity/util/ACAttachmentRegistry.class" -> patchACAttachmentRegistry(cn);
                case "com/github/alexmodguy/alexscaves/mixin/FallingBlockEntityMixin.class" -> patchFallingBlockEntityMixin(cn);
                case "com/github/alexthe666/citadel/client/gui/EntityLinkButton.class" -> patchEntityLinkButton(cn);
                case "com/github/alexmodguy/alexscaves/client/gui/SpelunkeryTableScreen.class" -> patchSpelunkeryTableScreen(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/NuclearFurnaceBlockEntity$1.class" -> patchNuclearFurnaceDataAccess(cn);
                case "com/github/alexmodguy/alexscaves/server/inventory/NuclearFurnaceMenu.class" -> patchNuclearFurnaceMenu(cn);
                case "com/github/alexthe666/citadel/client/shader/CitadelInternalShaders.class" -> patchCompareOp(cn, "RAINBOW_AURA_PIPELINE", "LESS_THAN_OR_EQUAL", "GREATER_THAN_OR_EQUAL");
                case "com/github/alexmodguy/alexscaves/client/render/ACInternalShaders.class" -> patchEyesAlphaDepthWrite(cn);
                case "com/github/alexthe666/citadel/client/shader/PostEffectRegistry.class" -> patchPostEffectRegistry(cn);
                case "com/github/alexthe666/citadel/client/shader/PostEffectRegistry$PostEffect.class" -> patchPostEffectInner(cn);
                case "com/github/alexmodguy/alexscaves/server/level/structure/piece/AbyssalRuinsStructurePiece.class" -> patchAbyssalRuinsClean(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/AbyssalAltarBlockEntity.class" -> patchAbyssalAltar(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/VolcanicCoreBlockEntity.class" -> patchVolcanicCore(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/GeothermalVentBlockEntity.class" -> patchGeothermalVent(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/NuclearSirenBlockEntity.class" -> {
                    boolean a = patchDefaultIntTag(cn, "loadAdditional", "(L" + VALUE_INPUT + ";)V", "BombID", 0, -1);
                    boolean b = patchNuclearSirenShriek(cn);
                    yield a || b;
                }
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/SirenLightBlockEntity.class" -> patchDefaultIntTag(cn, "loadAdditional", "(L" + VALUE_INPUT + ";)V", "Color", 0, -1);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/BeholderBlockEntity.class" -> {
                    boolean a = patchDefaultIntTag(cn, "loadAdditional", "(L" + VALUE_INPUT + ";)V", "UsingEntityID", 0, -1);
                    boolean b = patchDefaultIntTag(cn, "handleUpdateTag", "(L" + VALUE_INPUT + ";)V", "UsingEntityID", 0, -1);
                    yield a || b;
                }
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/GobthumperBlockEntity.class" -> patchDefaultIntTag(cn, "loadAdditional", "(L" + VALUE_INPUT + ";)V", "SummonedWormID", 0, -1);
                case "com/github/alexmodguy/alexscaves/server/entity/living/GumbeeperEntity.class" -> patchDefaultIntTag(cn, "readAdditionalSaveData", "(L" + VALUE_INPUT + ";)V", "Gumballs", 0, 6);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/TeslaBulbBlockEntity.class" -> patchTeslaBulb(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/CopperValveBlockEntity.class" -> patchCopperValve(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/ConfectionOvenBlockEntity.class" -> patchConfectionOven(cn);
                case "com/github/alexmodguy/alexscaves/server/block/blockentity/EnigmaticEngineBlockEntity.class" -> patchEnigmaticEngine(cn);
                case "com/github/alexmodguy/alexscaves/server/entity/living/WatcherEntity.class" -> patchWatcherEntity(cn);
                case "com/github/alexmodguy/alexscaves/server/entity/living/WatcherEntity$MoveController.class" -> patchWatcherMoveController(cn);
                case "com/github/alexmodguy/alexscaves/server/entity/living/TremorzillaEntity.class" -> patchTremorzilla(cn);
                case "com/github/alexmodguy/alexscaves/server/level/structure/piece/OceanTrenchStructurePiece.class" -> patchOceanTrench(cn);
                case "com/github/alexmodguy/alexscaves/server/block/DrainBlock.class" -> patchDrainBlock(cn);
                case "com/github/alexmodguy/alexscaves/server/level/storage/ACWorldData.class" -> removeSetDirtyOnRead(cn, "get", "(L" + LEVEL + ";)L" + cn.name + ";");
                case "com/github/alexthe666/citadel/server/world/CitadelServerData.class" -> removeSetDirtyOnRead(cn, "get", "(Lnet/minecraft/server/MinecraftServer;)L" + cn.name + ";");
                case "com/github/alexmodguy/alexscaves/client/particle/VoidBeingCloudParticle.class" -> patchVoidBeingCloudParticle(cn);
                case "com/github/alexmodguy/alexscaves/server/level/map/CaveBiomeMapWorldWorker.class" -> patchCaveBiomeMapWorldWorker(cn);
                case "com/github/alexmodguy/alexscaves/server/message/BeholderRotateMessage.class" -> patchBeholderRotateMessage(cn);
                case "com/github/alexthe666/citadel/server/message/PropertiesMessage.class" -> patchPropertiesMessage(cn);
                case "com/github/alexmodguy/alexscaves/server/message/ArmorKeyMessage.class" -> patchSelfEntityGuard(cn, "playerId", cn.name);
                case "com/github/alexmodguy/alexscaves/server/message/PlayerJumpFromMagnetMessage.class" -> patchSelfEntityGuard(cn, "entityID", cn.name);
                case "com/github/alexmodguy/alexscaves/server/message/UpdateItemTagMessage.class" -> patchUpdateItemTagMessage(cn);
                case "com/github/alexmodguy/alexscaves/server/inventory/SpelunkeryTableMenu.class" -> patchSpelunkeryTableMenu(cn);
                case "com/github/alexmodguy/alexscaves/server/misc/WebHelper.class" -> patchWebHelper(cn);
                default -> {
                    String spec = fakeKeys.get(clsFile);
                    if (spec == null) throw new IllegalStateException("Unhandled class: " + clsFile);
                    Map<String, String> km = new HashMap<>();
                    for (String kv : spec.split(",")) {
                        String[] parts = kv.split(":");
                        km.put(parts[0], parts[1]);
                    }
                    yield patchFakeContains(cn, km, clsFile.endsWith("SubmarineEntity.class"));
                }
            };
            if (mod) {
                pending++;
                if (!checkOnly) {
                    byte[] out = writeClass(cn);
                    Files.write(dir.resolve("OUT_" + flat), out);
                    System.out.println("PATCHED " + clsFile);
                } else {
                    System.out.println("PENDING " + clsFile);
                }
            }
        }
        System.out.println("TOTAL_PENDING=" + pending);
    }
}
"""


def _item_def_bytes(name: str) -> bytes:
    return (
        '{\n  "model": {\n    "type": "minecraft:model",\n    "model": "alexscaves:item/'
        + name
        + '"\n  }\n}\n'
    ).encode("utf-8")


def _compute_asset_changes(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(zf.namelist())
    repls: dict[str, bytes] = {}
    deletes: set[str] = set()

    for name in MISSING_EDIBLE_ITEMS:
        entry = f"assets/alexscaves/items/{name}.json"
        want = _item_def_bytes(name)
        if entry not in names or zf.read(entry) != want:
            repls[entry] = want

    for d in DELETE_ENTRIES:
        if d in names:
            deletes.add(d)

    # Deduplicate render_type in thornwood_door_top_left_open.json
    door_entry = "assets/alexscaves/models/block/thornwood_door_top_left_open.json"
    if door_entry not in names:
        raise RuntimeError(f"PRECONDITION_MISMATCH: missing {door_entry}")
    door_raw = zf.read(door_entry).decode("utf-8")
    if door_raw.count('"render_type":') > 1:
        seen = False
        out_lines = []
        for line in door_raw.splitlines(keepends=True):
            if '"render_type":' in line:
                if seen:
                    continue
                seen = True
            out_lines.append(line)
        repls[door_entry] = "".join(out_lines).encode("utf-8")

    # Strip stale Blockbench "textures" block from parent templates neodymium_node_{1,2}.json
    for idx in (1, 2):
        neo_entry = f"assets/alexscaves/models/block/neodymium_node_{idx}.json"
        if neo_entry not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {neo_entry}")
        neo_obj = json.loads(zf.read(neo_entry).decode("utf-8"))
        if "textures" in neo_obj:
            del neo_obj["textures"]
            repls[neo_entry] = (json.dumps(neo_obj, indent=2) + "\n").encode("utf-8")

    # Fix Citadel post/blur.fsh alpha normalization
    blur_entry = "assets/citadel/shaders/post/blur.fsh"
    blur_raw = zf.read(blur_entry).decode("utf-8")
    old_blur = "fragColor = vec4(blurred.rgb / (Radius * 2.0 + 1.0), totalAlpha);"
    new_blur = "float invSamples = 1.0 / (Radius * 2.0 + 1.0);\n    fragColor = vec4(blurred.rgb * invSamples, totalAlpha * invSamples);"
    if old_blur in blur_raw:
        repls[blur_entry] = blur_raw.replace(old_blur, new_blur).encode("utf-8")
    elif "totalAlpha * invSamples" not in blur_raw:
        raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected {blur_entry}")

    # Fix Citadel post/bumpy.fsh zero-vector NaN in normalize()
    bumpy_entry = "assets/citadel/shaders/post/bumpy.fsh"
    bumpy_raw = zf.read(bumpy_entry).decode("utf-8")
    if "safeNormalize" not in bumpy_raw:
        old_norm = (
            "    vec4 nc = normalize(c);\n"
            "    vec4 nu = normalize(u);\n"
            "    vec4 nd = normalize(d);\n"
            "    vec4 nl = normalize(l);\n"
            "    vec4 nr = normalize(r);"
        )
        if old_norm not in bumpy_raw:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected {bumpy_entry}")
        helper_fn = (
            "vec4 safeNormalize(vec4 v) {\n"
            "    float lenSq = dot(v, v);\n"
            "    return lenSq > 1e-8 ? v * inversesqrt(lenSq) : vec4(0.0);\n"
            "}\n\n"
            "void main() {"
        )
        new_norm = (
            "    vec4 nc = safeNormalize(c);\n"
            "    vec4 nu = safeNormalize(u);\n"
            "    vec4 nd = safeNormalize(d);\n"
            "    vec4 nl = safeNormalize(l);\n"
            "    vec4 nr = safeNormalize(r);"
        )
        repls[bumpy_entry] = bumpy_raw.replace("void main() {", helper_fn, 1).replace(old_norm, new_norm, 1).encode("utf-8")

    # Fix Citadel core/rendertype_rainbow_aura.fsh double ColorModulator multiply
    ra_entry = "assets/citadel/shaders/core/rendertype_rainbow_aura.fsh"
    ra_raw = zf.read(ra_entry).decode("utf-8")
    old_ra = "fragColor = color * ColorModulator;"
    new_ra = "fragColor = color;"
    if old_ra in ra_raw:
        repls[ra_entry] = ra_raw.replace(old_ra, new_ra).encode("utf-8")
    elif new_ra not in ra_raw:
        raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected {ra_entry}")

    return repls, deletes


def _run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s13_ac_") as tmp:
        work = Path(tmp)
        src = work / "PatchSlice13AlexsCaves.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")

        flat_to_entry: dict[str, str] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in list(TARGET_CLASSES) + [HELPER_ENTRY]:
                if entry == HELPER_ENTRY and entry not in names:
                    continue
                if entry not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {entry} in {jar_path}")
                flat = entry.replace("/", "_")
                flat_to_entry[flat] = entry
                (work / f"IN_{flat}").write_bytes(zf.read(entry))

        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchSlice13AlexsCaves", mode, str(work)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ASM helper failed:\n{r.stdout}\n{r.stderr}")
        pending = 0
        for line in r.stdout.splitlines():
            if line.startswith("TOTAL_PENDING="):
                pending = int(line.split("=", 1)[1])
            elif line.startswith("PENDING ") or line.startswith("PATCHED "):
                print(" ", line)
        repls: dict[str, bytes] = {}
        if not check_only:
            for out_p in sorted(work.glob("OUT_*.class")):
                flat = out_p.name[4:]
                entry = flat_to_entry.get(flat, HELPER_ENTRY if flat == HELPER_ENTRY.replace("/", "_") else None)
                if entry is None:
                    raise RuntimeError(f"Unexpected output file {out_p.name}")
                repls[entry] = out_p.read_bytes()
        return pending, repls


def _rewrite_jar_full(jar_path: Path, replacements: dict[str, bytes], deletes: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename) or zi.filename in deletes:
                        continue
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.compress_type = zi.compress_type
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.extra = b""
                    if out_zi.compress_type == zipfile.ZIP_STORED:
                        out_zi.file_size = len(data)
                        out_zi.compress_size = len(data)
                        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
                    seen.add(zi.filename)
                for name in sorted(k for k in replacements if k not in seen and k not in deletes):
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_TIME)
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    out_zi.external_attr = 0o644 << 16
                    zout.writestr(out_zi, replacements[name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        for attempt in range(8):
            try:
                os.replace(tmp_path, jar_path)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                import time
                time.sleep(0.5)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        asset_repls, deletes = _compute_asset_changes(zf)
    asm_pending, _ = _run_asm(jar_path, check_only=True)
    total = len(asset_repls) + len(deletes) + asm_pending
    print(f"{'PATCHED' if total == 0 else 'UNPATCHED'} {jar_path.name} (assets={len(asset_repls)} dels={len(deletes)} asm={asm_pending})")
    return 0 if total == 0 else 1


def apply_jar(jar_path: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        asset_repls, deletes = _compute_asset_changes(zf)
    asm_pending, asm_repls = _run_asm(jar_path, check_only=False)
    repls = {**asset_repls, **asm_repls}
    if not repls and not deletes:
        print(f"ALREADY_PATCHED {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0
    _rewrite_jar_full(jar_path, repls, deletes)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        if dups:
            raise RuntimeError(f"DUP_ZIP_ENTRIES={dups}")
    print(f"APPLIED {jar_path.name} (repls={len(repls)} dels={len(deletes)} asm={asm_pending}) size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s13_ac_st_") as tmp:
        td = Path(tmp)
        c1, c2 = td / "a.jar", td / "b.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        apply_jar(c1)
        h1 = sha256_file(c1)
        rc_chk1 = check_jar(c1)
        apply_jar(c1)
        h1_idem = sha256_file(c1)
        apply_jar(c2)
        h2 = sha256_file(c2)
        idem = (h1 == h1_idem) and (rc_chk1 == 0)
        det = (h1 == h2)
        # Negative test: corrupt a sentinel entry and confirm failure
        neg_jar = td / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zi, zipfile.ZipFile(neg_jar, "w", zipfile.ZIP_DEFLATED) as zo:
            for info in zi.infolist():
                if info.filename == "assets/citadel/shaders/post/blur.fsh":
                    continue
                zo.writestr(info, zi.read(info.filename))
        neg_ok = False
        try:
            check_jar(neg_jar)
        except Exception:
            neg_ok = True
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zipfile.ZipFile(__import__("io").BytesIO(zf.read(n))).testzip() is not None]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
