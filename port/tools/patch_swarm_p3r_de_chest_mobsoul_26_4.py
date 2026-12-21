#!/usr/bin/env python3
"""
p3r Draconic Evolution MC 26.4 Draconium Chest & Mob Soul Render Fix.

Fixes two remaining visual issues spotted during live RTX 3070 QA of
`Draconic-Evolution-26.4-3.1.4.9999.jar` after PR #172:

1. Invisible `draconicevolution:draconium_chest` (both GUI/hand item AND placed
   `TileDraconiumChest` block):
   - `RenderItemDraconiumChest.renderItem` defaults `colour = 6553750`
     (`0x00640096`, 24-bit RGB purple with `alpha = 0x00`), and
     `bc_managed_data.getIntOr("colour", 6553750)` / `TileDraconiumChest` also
     store 24-bit `0x00RRGGBB` colours.
   - `DraconiumChestTileRenderer.render(...)` forwards `colour` directly to MC
     26.4 `ModelPart.render(PoseStack, VertexConsumer, int, int, int argb)` on
     `RenderTypes.entityCutout(...)`. Because `alpha == 0` (< 0.1 cutout
     threshold), 100% of fragments are discarded -> completely invisible chest.
   - Fix: at entry of `DraconiumChestTileRenderer.render(...)`, OR `0xFF000000`
     into local slot `9` (`colour |= 0xFF000000`), preserving all RGB channels
     while restoring full opacity for both item and placed-block rendering.

2. Blank / dark / Peaceful-broken `draconicevolution:mob_soul`
   (`RenderItemMobSoul` & `MobSoul$Client`):
   - `RenderItemMobSoul.renderItem` extracts an `EntityRenderState` for a dummy
     entity at `(0, 0, 0)` without overriding `state.lightCoords` with the
     passed `light` argument (`15728880` in GUI), without clearing
     `state.shadowPieces` / `state.outlineColor` / `state.nameTag` /
     `state.displayFireAnimation` (unlike vanilla `EntityPortraitWidget`),
     without null/zero-dimension guards, and without `PoseStack.pushPose()/
     popPose()` or per-entity `brokenMobs` exception isolation.
   - `MobSoul$Client.getRenderEntity` omits a `Minecraft.level == null` guard,
     never invalidates cached entities when `ClientLevel` changes across world
     reloads/dimension switches, and calls `EntityType.create(level,
     EntitySpawnReason.SPAWN_ITEM_USE)` (`ignoreChecks = false`), which returns
     `null` for all hostile mobs on Peaceful difficulty.
   - Fix:
     a) `MobSoul$Client.getRenderEntity`: guard null `id`/`Minecraft`/`level`,
        invalidate stale `cached.level() != level`, and instantiate with
        `EntityType.create(level, new EntitySpawnRequest(SPAWN_ITEM_USE, true))`
        (`ignoreChecks = true`) with safe `EntityTypes.PIG` fallback.
     b) `RenderItemMobSoul.renderItem`: null-guard `entity`, clamp dimension
        divisor to `Math.max(0.1F, Math.max(bbWidth, bbHeight))`, wrap in
        `poseStack.pushPose()` / `try-catch(Throwable -> brokenMobs.add)` /
        `poseStack.popPose()`, and normalize `EntityRenderState`
        (`lightCoords = light`, `outlineColor = 0`, `nameTag = null`,
        `displayFireAnimation = false`, `shadowPieces.clear()`).

Contract:
- Disjoint class footprint from PR #172 (`patch_swarm_p3q_de_custom_items_26_4.py`)
  and `patch_swarm_run3_assets_26_4.py`: 100% 3-way commutative.
- Pure OW2 ASM 9.x bytecode patcher with `CheckClassAdapter` +
  `Analyzer<BasicVerifier>` verification on all 3 patched classes.
- Idempotent & deterministic (`--check` / `--apply`), preserves `ZIP_STORED` on
  directories and nested `*.jar`, strips stale JAR signatures, validates archive
  with `zv.testzip()` before atomic `os.replace`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "Draconic-Evolution-26.4-3.1.4.9999.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-de-chest-mobsoul-26.4.marker"
MARKER_VALUE = b"p3r-de-chest-mobsoul-v1\n"

CHEST_RENDERER_CLS = "com/brandon3055/draconicevolution/client/render/tile/DraconiumChestTileRenderer.class"
MOB_SOUL_RENDERER_CLS = "com/brandon3055/draconicevolution/client/render/item/RenderItemMobSoul.class"
MOB_SOUL_CLIENT_CLS = "com/brandon3055/draconicevolution/items/MobSoul$Client.class"

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(SF|DSA|RSA|EC)$", re.IGNORECASE)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.IOException;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

public final class PatchP3rDeChestMobSoul {
    private static final String CHEST_RENDERER =
        "com/brandon3055/draconicevolution/client/render/tile/DraconiumChestTileRenderer";
    private static final String CHEST_RENDER_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lcom/mojang/blaze3d/vertex/VertexConsumer;"
        + "Lnet/minecraft/client/model/geom/ModelPart;"
        + "Lnet/minecraft/client/model/geom/ModelPart;"
        + "Lnet/minecraft/client/model/geom/ModelPart;FIII)V";
    private static final int ALPHA_MASK = 0xFF000000;

    private static final String MOB_SOUL_RENDERER =
        "com/brandon3055/draconicevolution/client/render/item/RenderItemMobSoul";
    private static final String RENDER_ITEM_DESC =
        "(Lnet/minecraft/world/item/ItemStack;"
        + "Lnet/minecraft/world/item/ItemDisplayContext;"
        + "Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeCollector;II)V";

    private static final String MOB_SOUL =
        "com/brandon3055/draconicevolution/items/MobSoul";
    private static final String MOB_SOUL_CLIENT =
        "com/brandon3055/draconicevolution/items/MobSoul$Client";
    private static final String GET_RENDER_ENTITY_DESC =
        "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/world/entity/Entity;";

    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ENTITY_TYPE = "net/minecraft/world/entity/EntityType";
    private static final String ENTITY_TYPES = "net/minecraft/world/entity/EntityTypes";
    private static final String SPAWN_REASON = "net/minecraft/world/entity/EntitySpawnReason";
    private static final String SPAWN_REQUEST = "net/minecraft/world/entity/EntitySpawnRequest";
    private static final String BUILTIN_REGISTRIES = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEFAULTED_REGISTRY = "net/minecraft/core/DefaultedRegistry";
    private static final String DE_CONTENT = "com/brandon3055/draconicevolution/init/DEContent";
    private static final String DEFERRED_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String DISPLAY_CTX = "net/minecraft/world/item/ItemDisplayContext";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String DELTA_TRACKER = "net/minecraft/client/DeltaTracker";
    private static final String TIME_KEEPER = "com/brandon3055/brandonscore/api/TimeKeeper";
    private static final String QUATERNIONF = "org/joml/Quaternionf";
    private static final String QUATERNIONFC = "org/joml/Quaternionfc";
    private static final String ERD = "net/minecraft/client/renderer/entity/EntityRenderDispatcher";
    private static final String ERS = "net/minecraft/client/renderer/entity/state/EntityRenderState";
    private static final String CAMERA_STATE = "net/minecraft/client/renderer/state/level/CameraRenderState";

    private static final String CREATE_REQ_DESC =
        "(L" + LEVEL + ";L" + SPAWN_REQUEST + ";)L" + ENTITY + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Usage: PatchP3rDeChestMobSoul <mode:check|apply> <workDir>");
        }
        String mode = args[0];
        Path workDir = Path.of(args[1]);
        Path chestPath = workDir.resolve(CHEST_RENDERER + ".class");
        Path soulRendererPath = workDir.resolve(MOB_SOUL_RENDERER + ".class");
        Path soulClientPath = workDir.resolve(MOB_SOUL_CLIENT + ".class");

        byte[] chestBytes = Files.readAllBytes(chestPath);
        byte[] soulRendererBytes = Files.readAllBytes(soulRendererPath);
        byte[] soulClientBytes = Files.readAllBytes(soulClientPath);

        boolean chestPatched = isChestPatched(chestBytes);
        boolean soulRendererPatched = isMobSoulRendererPatched(soulRendererBytes);
        boolean soulClientPatched = isMobSoulClientPatched(soulClientBytes);

        if ("check".equals(mode)) {
            System.out.println(
                "CHECK chest_alpha=" + chestPatched
                + " mob_soul_render=" + soulRendererPatched
                + " mob_soul_client=" + soulClientPatched
            );
            System.exit((chestPatched && soulRendererPatched && soulClientPatched) ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] newChest = chestPatched ? chestBytes : patchChestRenderer(chestBytes);
        byte[] newSoulRenderer = soulRendererPatched ? soulRendererBytes : patchMobSoulRenderer(soulRendererBytes);
        byte[] newSoulClient = soulClientPatched ? soulClientBytes : patchMobSoulClient(soulClientBytes);

        verifyClass("DraconiumChestTileRenderer", newChest);
        verifyClass("RenderItemMobSoul", newSoulRenderer);
        verifyClass("MobSoul$Client", newSoulClient);

        writeBytes(chestPath, newChest);
        writeBytes(soulRendererPath, newSoulRenderer);
        writeBytes(soulClientPath, newSoulClient);

        System.out.println(
            "APPLIED chest_changed=" + (!chestPatched)
            + " mob_soul_render_changed=" + (!soulRendererPatched)
            + " mob_soul_client_changed=" + (!soulClientPatched)
            + " verified=3/3"
        );
    }

    private static void writeBytes(Path path, byte[] data) throws IOException {
        Files.createDirectories(path.getParent());
        Files.write(path, data);
    }

    private static void verifyClass(String label, byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode node) {
        AbstractInsnNode cur = node;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static boolean isChestPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name) && CHEST_RENDER_DESC.equals(mn.desc)) {
                AbstractInsnNode a = nextReal(mn.instructions.getFirst());
                AbstractInsnNode b = a == null ? null : nextReal(a.getNext());
                AbstractInsnNode c = b == null ? null : nextReal(b.getNext());
                AbstractInsnNode d = c == null ? null : nextReal(c.getNext());
                return a instanceof VarInsnNode va && va.getOpcode() == Opcodes.ILOAD && va.var == 9
                    && b instanceof LdcInsnNode lb && Integer.valueOf(ALPHA_MASK).equals(lb.cst)
                    && c != null && c.getOpcode() == Opcodes.IOR
                    && d instanceof VarInsnNode vd && vd.getOpcode() == Opcodes.ISTORE && vd.var == 9;
            }
        }
        throw new IllegalStateException("DraconiumChestTileRenderer.render" + CHEST_RENDER_DESC + " not found");
    }

    private static byte[] patchChestRenderer(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name) && CHEST_RENDER_DESC.equals(mn.desc)) {
                InsnList prefix = new InsnList();
                prefix.add(new VarInsnNode(Opcodes.ILOAD, 9));
                prefix.add(new LdcInsnNode(ALPHA_MASK));
                prefix.add(new InsnNode(Opcodes.IOR));
                prefix.add(new VarInsnNode(Opcodes.ISTORE, 9));
                mn.instructions.insert(prefix);
                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("Failed to patch DraconiumChestTileRenderer.render");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isMobSoulRendererPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("renderItem".equals(mn.name) && RENDER_ITEM_DESC.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.PUTFIELD
                            && ERS.equals(fi.owner)
                            && "lightCoords".equals(fi.name)
                            && "I".equals(fi.desc)) {
                        return true;
                    }
                }
                return false;
            }
        }
        throw new IllegalStateException("RenderItemMobSoul.renderItem" + RENDER_ITEM_DESC + " not found");
    }

    private static byte[] patchMobSoulRenderer(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("renderItem".equals(mn.name) && RENDER_ITEM_DESC.equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks = new ArrayList<>();
                mn.localVariables = null;

                Object[] baseLocals = new Object[] {
                    MOB_SOUL_RENDERER, ITEM_STACK, DISPLAY_CTX, POSE_STACK, SUBMIT_COLLECTOR,
                    Opcodes.INTEGER, Opcodes.INTEGER
                };
                Object[] renderLocals = new Object[] {
                    MOB_SOUL_RENDERER, ITEM_STACK, DISPLAY_CTX, POSE_STACK, SUBMIT_COLLECTOR,
                    Opcodes.INTEGER, Opcodes.INTEGER,
                    ENTITY, Opcodes.FLOAT, MINECRAFT, Opcodes.FLOAT
                };

                LabelNode lReturnEarly = new LabelNode();
                LabelNode lTryStart = new LabelNode();
                LabelNode lAfterRot = new LabelNode();
                LabelNode lAfterShadowClear = new LabelNode();
                LabelNode lAfterSubmit = new LabelNode();
                LabelNode lTryEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lDone = new LabelNode();

                InsnList il = mn.instructions;

                // Entity entity = DEContent.MOB_SOUL.get().getRenderEntity(stack);
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, DE_CONTENT, "MOB_SOUL", "L" + DEFERRED_HOLDER + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEFERRED_HOLDER, "get", "()Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, MOB_SOUL));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB_SOUL, "getRenderEntity", "(L" + ITEM_STACK + ";)L" + ENTITY + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 7));

                // if (entity == null || brokenMobs.contains(entity)) return;
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnEarly));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_SOUL_RENDERER, "brokenMobs", "Ljava/util/Set;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
                il.add(new JumpInsnNode(Opcodes.IFNE, lReturnEarly));

                // float scale = 1.0F / Math.max(0.1F, Math.max(entity.getBbWidth(), entity.getBbHeight()));
                il.add(new InsnNode(Opcodes.FCONST_1));
                il.add(new LdcInsnNode(0.1f));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBbWidth", "()F", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBbHeight", "()F", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
                il.add(new InsnNode(Opcodes.FDIV));
                il.add(new VarInsnNode(Opcodes.FSTORE, 8));

                // Minecraft mc = Minecraft.getInstance(); if (mc == null) return;
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 9));
                il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnEarly));

                // float partialTick = mc.getDeltaTracker().getGameTimeDeltaPartialTick(false);
                il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "getDeltaTracker", "()L" + DELTA_TRACKER + ";", false));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DELTA_TRACKER, "getGameTimeDeltaPartialTick", "(Z)F", true));
                il.add(new VarInsnNode(Opcodes.FSTORE, 10));

                // poseStack.pushPose();
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));

                il.add(lTryStart);
                // poseStack.translate(0.5D, 0.0D, 0.5D);
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new LdcInsnNode(0.5d));
                il.add(new InsnNode(Opcodes.DCONST_0));
                il.add(new LdcInsnNode(0.5d));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "translate", "(DDD)V", false));

                // poseStack.scale(scale, scale, scale);
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.FLOAD, 8));
                il.add(new VarInsnNode(Opcodes.FLOAD, 8));
                il.add(new VarInsnNode(Opcodes.FLOAD, 8));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "scale", "(FFF)V", false));

                // if (ctx != GROUND && ctx != FIXED) { tilt & spin }
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISPLAY_CTX, "GROUND", "L" + DISPLAY_CTX + ";"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lAfterRot));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISPLAY_CTX, "FIXED", "L" + DISPLAY_CTX + ";"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lAfterRot));

                // float rot1 = (float) Math.sin((TimeKeeper.getClientTick() + partialTick) / 50.0F) * 15.0F;
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TIME_KEEPER, "getClientTick", "()I", false));
                il.add(new InsnNode(Opcodes.I2F));
                il.add(new VarInsnNode(Opcodes.FLOAD, 10));
                il.add(new InsnNode(Opcodes.FADD));
                il.add(new LdcInsnNode(50.0f));
                il.add(new InsnNode(Opcodes.FDIV));
                il.add(new InsnNode(Opcodes.F2D));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "sin", "(D)D", false));
                il.add(new InsnNode(Opcodes.D2F));
                il.add(new LdcInsnNode(15.0f));
                il.add(new InsnNode(Opcodes.FMUL));
                il.add(new VarInsnNode(Opcodes.FSTORE, 11));

                // float rot2 = (TimeKeeper.getClientTick() + partialTick) * 3.0F;
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TIME_KEEPER, "getClientTick", "()I", false));
                il.add(new InsnNode(Opcodes.I2F));
                il.add(new VarInsnNode(Opcodes.FLOAD, 10));
                il.add(new InsnNode(Opcodes.FADD));
                il.add(new LdcInsnNode(3.0f));
                il.add(new InsnNode(Opcodes.FMUL));
                il.add(new VarInsnNode(Opcodes.FSTORE, 12));

                // poseStack.rotate(new Quaternionf().rotationXYZ(rot1 * DEG2RAD, 0.0F, -0.5F * rot1 * DEG2RAD));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new TypeInsnNode(Opcodes.NEW, QUATERNIONF));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QUATERNIONF, "<init>", "()V", false));
                il.add(new VarInsnNode(Opcodes.FLOAD, 11));
                il.add(new LdcInsnNode(0.017453292f));
                il.add(new InsnNode(Opcodes.FMUL));
                il.add(new InsnNode(Opcodes.FCONST_0));
                il.add(new LdcInsnNode(-0.5f));
                il.add(new VarInsnNode(Opcodes.FLOAD, 11));
                il.add(new InsnNode(Opcodes.FMUL));
                il.add(new LdcInsnNode(0.017453292f));
                il.add(new InsnNode(Opcodes.FMUL));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, QUATERNIONF, "rotationXYZ", "(FFF)L" + QUATERNIONF + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "rotate", "(L" + QUATERNIONFC + ";)V", false));

                // poseStack.rotate(new Quaternionf().rotationXYZ(0.0F, rot2 * DEG2RAD, 0.0F));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new TypeInsnNode(Opcodes.NEW, QUATERNIONF));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QUATERNIONF, "<init>", "()V", false));
                il.add(new InsnNode(Opcodes.FCONST_0));
                il.add(new VarInsnNode(Opcodes.FLOAD, 12));
                il.add(new LdcInsnNode(0.017453292f));
                il.add(new InsnNode(Opcodes.FMUL));
                il.add(new InsnNode(Opcodes.FCONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, QUATERNIONF, "rotationXYZ", "(FFF)L" + QUATERNIONF + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "rotate", "(L" + QUATERNIONFC + ";)V", false));

                il.add(lAfterRot);
                il.add(new FrameNode(Opcodes.F_FULL, renderLocals.length, renderLocals, 0, new Object[0]));

                // EntityRenderDispatcher erd = mc.getEntityRenderDispatcher();
                il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "getEntityRenderDispatcher", "()L" + ERD + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 13));

                // EntityRenderState state = erd.extractEntity(entity, partialTick);
                il.add(new VarInsnNode(Opcodes.ALOAD, 13));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new VarInsnNode(Opcodes.FLOAD, 10));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ERD, "extractEntity", "(L" + ENTITY + ";F)L" + ERS + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 14));

                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterSubmit));

                // state.lightCoords = light;
                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, ERS, "lightCoords", "I"));

                // state.outlineColor = 0;
                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, ERS, "outlineColor", "I"));

                // state.nameTag = null;
                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, ERS, "nameTag", "Lnet/minecraft/network/chat/Component;"));

                // state.displayFireAnimation = false;
                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, ERS, "displayFireAnimation", "Z"));

                // if (state.shadowPieces != null) state.shadowPieces.clear();
                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, ERS, "shadowPieces", "Ljava/util/List;"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterShadowClear));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                il.add(new InsnNode(Opcodes.ACONST_NULL));

                Object[] submitLocals = new Object[] {
                    MOB_SOUL_RENDERER, ITEM_STACK, DISPLAY_CTX, POSE_STACK, SUBMIT_COLLECTOR,
                    Opcodes.INTEGER, Opcodes.INTEGER,
                    ENTITY, Opcodes.FLOAT, MINECRAFT, Opcodes.FLOAT,
                    Opcodes.TOP, Opcodes.TOP, ERD, ERS
                };
                il.add(lAfterShadowClear);
                il.add(new FrameNode(Opcodes.F_FULL, submitLocals.length, submitLocals, 1, new Object[] { "java/util/List" }));
                il.add(new InsnNode(Opcodes.POP));

                // erd.submit(state, new CameraRenderState(), 0.0D, 0.0D, 0.0D, poseStack, collector);
                il.add(new VarInsnNode(Opcodes.ALOAD, 13));
                il.add(new VarInsnNode(Opcodes.ALOAD, 14));
                il.add(new TypeInsnNode(Opcodes.NEW, CAMERA_STATE));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CAMERA_STATE, "<init>", "()V", false));
                il.add(new InsnNode(Opcodes.DCONST_0));
                il.add(new InsnNode(Opcodes.DCONST_0));
                il.add(new InsnNode(Opcodes.DCONST_0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    ERD,
                    "submit",
                    "(L" + ERS + ";L" + CAMERA_STATE + ";DDDL" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";)V",
                    false
                ));

                il.add(lAfterSubmit);
                il.add(new FrameNode(Opcodes.F_FULL, renderLocals.length, renderLocals, 0, new Object[0]));
                il.add(lTryEnd);
                il.add(new JumpInsnNode(Opcodes.GOTO, lDone));

                // catch (Throwable t) { brokenMobs.add(entity); }
                il.add(lCatch);
                il.add(new FrameNode(Opcodes.F_FULL, renderLocals.length, renderLocals, 1, new Object[] { "java/lang/Throwable" }));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_SOUL_RENDERER, "brokenMobs", "Ljava/util/Set;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(Opcodes.POP));

                // poseStack.popPose(); return;
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_FULL, renderLocals.length, renderLocals, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));

                il.add(lReturnEarly);
                il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.RETURN));

                mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("Failed to patch RenderItemMobSoul.renderItem");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isMobSoulClientPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("getRenderEntity".equals(mn.name) && GET_RENDER_ENTITY_DESC.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && ENTITY_TYPE.equals(mi.owner)
                            && "create".equals(mi.name)
                            && CREATE_REQ_DESC.equals(mi.desc)) {
                        return true;
                    }
                }
                return false;
            }
        }
        throw new IllegalStateException("MobSoul$Client.getRenderEntity" + GET_RENDER_ENTITY_DESC + " not found");
    }

    private static byte[] patchMobSoulClient(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("getRenderEntity".equals(mn.name) && GET_RENDER_ENTITY_DESC.equals(mn.desc)) {
                // Locate the first GETSTATIC MobSoul.renderEntityMap:Ljava/util/Map;
                // Everything before it (bc 0..99, randomDisplayList + lambdas + frames) stays intact.
                AbstractInsnNode split = null;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && MOB_SOUL.equals(fi.owner)
                            && "renderEntityMap".equals(fi.name)
                            && "Ljava/util/Map;".equals(fi.desc)) {
                        split = insn;
                        break;
                    }
                }
                if (split == null) {
                    throw new IllegalStateException("Expected GETSTATIC MobSoul.renderEntityMap in MobSoul$Client.getRenderEntity");
                }

                // Remove old tail from split onward
                AbstractInsnNode cur = split;
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = next;
                }
                mn.tryCatchBlocks = new ArrayList<>();
                mn.localVariables = null;

                Object[] idOnly = new Object[] { IDENTIFIER };
                Object[] withLevel = new Object[] { IDENTIFIER, MINECRAFT, CLIENT_LEVEL };
                Object[] withReq = new Object[] { IDENTIFIER, MINECRAFT, CLIENT_LEVEL, ENTITY, SPAWN_REQUEST };

                LabelNode lRetNull = new LabelNode();
                LabelNode lCreate = new LabelNode();
                LabelNode lTryMainStart = new LabelNode();
                LabelNode lCheckPig = new LabelNode();
                LabelNode lTryMainEnd = new LabelNode();
                LabelNode lCatchMain = new LabelNode();
                LabelNode lTryPigStart = new LabelNode();
                LabelNode lTryPigEnd = new LabelNode();
                LabelNode lCatchPig = new LabelNode();
                LabelNode lAfterCreate = new LabelNode();
                LabelNode lReturnEntity = new LabelNode();

                InsnList il = mn.instructions;

                // if (id == null) return null;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

                // Minecraft mc = Minecraft.getInstance(); if (mc == null) return null;
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

                // ClientLevel level = mc.level; if (level == null) return null;
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

                // Entity cached = (Entity) MobSoul.renderEntityMap.get(id);
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_SOUL, "renderEntityMap", "Ljava/util/Map;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));

                // if (cached != null && cached.level() == level) return cached;
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCreate));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ARETURN));

                il.add(lCreate);
                il.add(new FrameNode(Opcodes.F_FULL, withLevel.length, withLevel, 0, new Object[0]));

                // Entity entity = null;
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));

                // EntitySpawnRequest req = new EntitySpawnRequest(EntitySpawnReason.SPAWN_ITEM_USE, true);
                il.add(new TypeInsnNode(Opcodes.NEW, SPAWN_REQUEST));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, SPAWN_REASON, "SPAWN_ITEM_USE", "L" + SPAWN_REASON + ";"));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SPAWN_REQUEST, "<init>", "(L" + SPAWN_REASON + ";Z)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));

                il.add(lTryMainStart);
                // EntityType type = (EntityType) BuiltInRegistries.ENTITY_TYPE.getValue(id);
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REGISTRIES, "ENTITY_TYPE", "L" + DEFAULTED_REGISTRY + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEFAULTED_REGISTRY, "getValue", "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY_TYPE));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));

                // if (type != null) entity = type.create(level, req);
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckPig));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TYPE, "create", CREATE_REQ_DESC, false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));

                il.add(lCheckPig);
                il.add(new FrameNode(Opcodes.F_FULL, withReq.length, withReq, 0, new Object[0]));

                // if (entity == null) entity = EntityTypes.PIG.create(level, req);
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lAfterCreate));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ENTITY_TYPES, "PIG", "L" + ENTITY_TYPE + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TYPE, "create", CREATE_REQ_DESC, false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(lTryMainEnd);
                il.add(new JumpInsnNode(Opcodes.GOTO, lAfterCreate));

                // catch (Throwable t) { try { entity = EntityTypes.PIG.create(level, req); } catch (Throwable ignored) { entity = null; } }
                il.add(lCatchMain);
                il.add(new FrameNode(Opcodes.F_FULL, withReq.length, withReq, 1, new Object[] { "java/lang/Throwable" }));
                il.add(new InsnNode(Opcodes.POP));
                il.add(lTryPigStart);
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ENTITY_TYPES, "PIG", "L" + ENTITY_TYPE + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TYPE, "create", CREATE_REQ_DESC, false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(lTryPigEnd);
                il.add(new JumpInsnNode(Opcodes.GOTO, lAfterCreate));

                il.add(lCatchPig);
                il.add(new FrameNode(Opcodes.F_FULL, withReq.length, withReq, 1, new Object[] { "java/lang/Throwable" }));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));

                il.add(lAfterCreate);
                il.add(new FrameNode(Opcodes.F_FULL, withReq.length, withReq, 0, new Object[0]));

                // if (entity != null) MobSoul.renderEntityMap.put(id, entity);
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnEntity));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_SOUL, "renderEntityMap", "Ljava/util/Map;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(Opcodes.POP));

                il.add(lReturnEntity);
                il.add(new FrameNode(Opcodes.F_FULL, withReq.length, withReq, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ARETURN));

                il.add(lRetNull);
                il.add(new FrameNode(Opcodes.F_FULL, idOnly.length, idOnly, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));

                mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryMainStart, lTryMainEnd, lCatchMain, "java/lang/Throwable"));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryPigStart, lTryPigEnd, lCatchPig, "java/lang/Throwable"));
                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("Failed to patch MobSoul$Client.getRenderEntity");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        j = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        jc = Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        if j.is_file() and jc.is_file():
            return str(j), str(jc)
    j = shutil.which("java")
    jc = shutil.which("javac")
    if j and jc:
        return j, jc
    raise RuntimeError("Could not locate java and javac (set JAVA_HOME or PATH)")


def find_asm_jars(extra_dirs: list[Path] | None = None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    candidates: list[Path] = []
    if extra_dirs:
        candidates.extend(extra_dirs)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR")
    if env_dir:
        for part in env_dir.split(os.pathsep):
            if part.strip():
                candidates.append(Path(part.strip()))
    home = Path.home()
    candidates.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            home / ".m2" / "repository" / "org" / "ow2" / "asm",
        ]
    )
    found: dict[str, Path] = {}
    for root in candidates:
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for art in needed:
                if re.match(rf"^{re.escape(art)}-9\.\d+(\.\d+)?\.jar$", name):
                    prev = found.get(art)
                    if prev is None or name > prev.name:
                        found[art] = jar
        if len(found) == len(needed):
            break
    missing = [art for art in needed if art not in found]
    if missing:
        raise RuntimeError(
            f"Missing OW2 ASM 9.x jars: {missing}. Pass --asm-dir <dir> or set OALGOCRAFT_ASM_DIR."
        )
    return [found[art] for art in needed]


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest(-Manifest)?:", ln, re.IGNORECASE)
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        else:
            non_name = [ln for ln in lines if ln.strip() and not ln.startswith("Name:")]
            if non_name:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def run_asm_tool(
    jar_path: Path, mode: str, asm_dirs: list[Path] | None = None
) -> tuple[int, dict[str, bytes], str]:
    java, javac = find_jdk()
    asm_jars = find_asm_jars(asm_dirs)
    sep = ";" if os.name == "nt" else ":"
    asm_cp = sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_p3r_de_") as td:
        tdir = Path(td)
        src_dir = tdir / "src"
        tool_dir = tdir / "tool"
        work_dir = tdir / "work"
        src_dir.mkdir()
        tool_dir.mkdir()
        work_dir.mkdir()

        java_src = src_dir / "PatchP3rDeChestMobSoul.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        compile_af = tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in (CHEST_RENDERER_CLS, MOB_SOUL_RENDERER_CLS, MOB_SOUL_CLIENT_CLS):
                if rel not in names:
                    raise RuntimeError(f"Missing expected class {rel} in {jar_path.name}")
                dst = work_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        run_af = tdir / "run_cp.txt"
        run_af.write_text(
            '-cp "' + (str(tool_dir) + sep + asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_r = subprocess.run(
            [java, f"@{run_af}", "PatchP3rDeChestMobSoul", mode, str(work_dir)],
            capture_output=True,
            text=True,
        )
        if mode == "check":
            return rc_r.returncode, {}, (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{rc_r.stdout}\n{rc_r.stderr}")

        out_entries: dict[str, bytes] = {}
        for rel in (CHEST_RENDERER_CLS, MOB_SOUL_RENDERER_CLS, MOB_SOUL_CLIENT_CLS):
            p = work_dir / rel
            if not p.is_file():
                raise RuntimeError(f"ASM patcher did not emit {rel}")
            out_entries[rel] = p.read_bytes()
        out_entries[MARKER_ENTRY] = MARKER_VALUE
        return 0, out_entries, (rc_r.stdout + rc_r.stderr).strip()


def is_jar_patched(jar_path: Path, asm_dirs: list[Path] | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MARKER_ENTRY not in names or zf.read(MARKER_ENTRY) != MARKER_VALUE:
            return False, "marker missing/outdated"
    rc, _, msg = run_asm_tool(jar_path, "check", asm_dirs)
    return rc == 0, msg


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".oalgo_p3r_tmp_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                found.append(p)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r Draconic Evolution MC 26.4 Draconium Chest alpha & Mob Soul render patcher"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Draconic-Evolution jar is patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently to Draconic-Evolution jar")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or Draconic-Evolution-26.4-3.1.4.9999.jar path(s)")
    args = parser.parse_args(argv)

    asm_dirs = [Path(d) for d in args.asm_dir]
    jars = collect_target_jars(args.paths)
    if not jars:
        print(f"[p3r-de-chest-mobsoul] ERROR: no {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        patched, detail = is_jar_patched(jar, asm_dirs)
        if args.check:
            status = "OK" if patched else "PENDING"
            print(f"[p3r-de-chest-mobsoul] CHECK {status}: {jar.name} ({detail})")
            if not patched:
                pending += 1
        else:
            if patched:
                print(f"[p3r-de-chest-mobsoul] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = run_asm_tool(jar, "apply", asm_dirs)
            rewrite_jar(jar, updates)
            ok, check_msg = is_jar_patched(jar, asm_dirs)
            if not ok:
                print(
                    f"[p3r-de-chest-mobsoul] ERROR: post-apply check failed for {jar.name}: {check_msg}",
                    file=sys.stderr,
                )
                return 2
            print(f"[p3r-de-chest-mobsoul] APPLIED: {jar.name} ({msg}; {check_msg})")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
