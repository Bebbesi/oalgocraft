#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for GlitchCore-Suite-26.4.jar (Wave 3 Slice 18).

Fixes proven bugs & warnings across Biomes O' Plenty, Serene Seasons, and TerraBlender
while preserving all prior GlitchCore patches (wasteland underwater fog, track5 LevelUtils,
wave_b2 RandomUpdateHandler, and v23_glitchcore_rework OalgoGlitchCoreHelper/Area/BOPTreeFeature):

  JSON / Resources (2):
    1. assets/biomesoplenty/lang/en_us.json:
       Add missing `fluid.biomesoplenty.blood` and `fluid.biomesoplenty.liquid_null`
       (closes w3-log-4 #4257).
    2. data/minecraft/tags/villager_trade/wandering_trader/common.json:
       Add the 15 shipped-but-untagged BOP sapling/log wandering trader trades.

  Classes (32):
    1.  biomesoplenty/neoforge/client/FluidClientHandler:
        Add `value = {Dist.CLIENT}` to @EventBusSubscriber (prevents dedicated-server client load).
    2.  biomesoplenty/client/renderer/AnomalyRenderer:
        Move `poseStack.popPose()` into `finally` and remove silent `catch (Exception)`.
    3.  biomesoplenty/worldgen/feature/misc/FleshTendonFeature:
        Fix Y-doubling `pos.offset(..., pos.getY(), ...)` -> `0`; widen `respectsCutoff`
        to `WorldGenLevel` with `instanceof WorldGenRegion` guard (prevents /place feature CCE).
    4.  biomesoplenty/worldgen/feature/misc/EndscraperFeature:
        Widen `respectsCutoff` to `WorldGenLevel` with `instanceof WorldGenRegion` guard;
        replace hardcoded `>= 255` with `>= world.getMaxY()`.
    5.  biomesoplenty/worldgen/feature/misc/StringyCobwebFeature:
        Widen static `respectsCutoff` to `WorldGenLevel` with `instanceof WorldGenRegion` guard.
    6.  biomesoplenty/worldgen/feature/misc/CragMossFeature:
        Fix `&&` vs `||` precedence so `AIR` above guards all 6 replaceable ground blocks.
    7.  biomesoplenty/worldgen/feature/misc/SmallFumaroleFeature:
        Check `world.getBlockState(blockpos)` instead of fixed origin `pos`.
    8.  biomesoplenty/worldgen/feature/misc/NetherVinesFeature:
        Replace inner height-loop `return false;` with `break;`.
    9.  biomesoplenty/worldgen/feature/misc/RainforestCliffsVinesFeature:
        Replace inner height-loop `return false;` with `break;`.
   10.  biomesoplenty/worldgen/feature/misc/DripstoneSplatterFeature:
        Cap `growPointedDripstone` height at first non-air/non-water block (stop overwriting solids).
   11-17. 7 BOP tree features (Bayou, Cypress, Empyreal, Palm, Redwood, Taiga, Umbran):
        - Fix `&&` vs `||` precedence in ground-descent `while` loop.
        - Fix discarded `pos.below();` -> `pos = pos.below();` (Bayou, Redwood, Taiga, Umbran).
        - Replace hardcoded `>= 255` with `>= world.getMaxY()`.
        - EmpyrealTreeFeature: widen `checkSpace` radius `2` -> `4` matching canopy extent.
   18.  biomesoplenty/worldgen/feature/tree/TwigletTreeFeature:
        Fix cocoa placement Y-offset `0` -> `y`.
   19.  biomesoplenty/worldgen/feature/tree/BOPTreeFeature:
        - `updateLeaves`: skip stale already-filled cells when `smallestDistance != 0`
          (preserves OalgoGlitchCoreHelper.DIRECTIONS / fillBothSets from v23_glitchcore_rework).
        - `setHanging` / `setTrunkFruit`: return `true` when a block is placed.
   20-21. BasicTreeFeature / BigTreeFeature:
        Start hanging-leaf loop at `i = 1` instead of `i = 0` so canopy leaf is not overwritten.
   22.  biomesoplenty/init/ModTags$Fluids:
        `NULL` tag path `"null"` -> `"liquid_null"` (matches shipped fluid tag).
   23.  biomesoplenty/init/ModTags$Blocks:
        `NULL_PLACEABLE` tag path `"null_replaceable"` -> `"null_placeable"`.
   24.  biomesoplenty/particle/DripParticleBOP$BloodFallProvider:
        Instantiate `BloodFallAndLandParticle` instead of `DripHangParticle`.
   25.  biomesoplenty/block/HugeLilyPadBlock:
        - Fix `NORTH_EAST` `sw = se.relative(facing)` -> `se.relative(facing.getCounterClockWise())`.
        - Fix 4 survival checks `FACING != facing && QUARTER != expected` -> `||`.
        - Override `isValidBonemealTarget(...)` -> `false` (stops lone 1/4 lily pad placement).
   26.  biomesoplenty/block/AlgalEndStoneBlock:
        In `performBonemeal`, place `optional` (`ENDERPHYTE_BONEMEAL`) directly like `NullBlock`.
   27.  biomesoplenty/block/SpiderEggBlock:
        Guard `onProjectileHit`, `fallOn`, and `spawnSpider` with `!level.isClientSide()`.
   28.  biomesoplenty/block/PusBubbleBlock:
        Guard `onProjectileHit` / `entityInside` with `!level.isClientSide()`;
        in `spawnParticles`, use `ServerLevel.sendParticles` on server side.
   29.  biomesoplenty/block/DoubleWaterPlantBlock:
        Replace hardcoded `blockpos.getY() < 255` with `context.getLevel().getMaxY() - 1`.
   30.  biomesoplenty/init/ModConfig:
        Fallback to `new TreeMap<>(defaultBiomeToggles)` if `getOrCreateConfigFile` returns null.
   31.  sereneseasons/neoforge/core/SereneSeasonsNeoForge:
        Register `LevelEvent.Unload` listener on `NeoForge.EVENT_BUS` to evict unloaded levels
        from `SeasonHandler.lastDayTimes` and `SeasonHandler.updateTicks` (fixes level leak
        without changing public `HashMap` field descriptors).
   32.  terrablender/worldgen/RegionUtils:
        Use `new ConcurrentHashMap<>()` instead of `Maps.newHashMap()` for `biomeParameterPointCache`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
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

from jar_tools import (
    find_asm_jars,
    find_game_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\GlitchCore-Suite-26.4.jar")

EN_US_ENTRY = "assets/biomesoplenty/lang/en_us.json"
EN_US_ADDITIONS = {
    "fluid.biomesoplenty.blood": "Blood",
    "fluid.biomesoplenty.liquid_null": "\ufffd\ufffd\ufffd\ufffd",
}

WT_COMMON_ENTRY = "data/minecraft/tags/villager_trade/wandering_trader/common.json"
WT_MISSING_TRADES = (
    "biomesoplenty:wandering_trader/cypress_sapling",
    "biomesoplenty:wandering_trader/dead_sapling",
    "biomesoplenty:wandering_trader/fir_log",
    "biomesoplenty:wandering_trader/fir_sapling",
    "biomesoplenty:wandering_trader/flowering_oak_sapling",
    "biomesoplenty:wandering_trader/jacaranda_sapling",
    "biomesoplenty:wandering_trader/mahogany_sapling",
    "biomesoplenty:wandering_trader/maple_log",
    "biomesoplenty:wandering_trader/maple_sapling",
    "biomesoplenty:wandering_trader/palm_sapling",
    "biomesoplenty:wandering_trader/pine_log",
    "biomesoplenty:wandering_trader/pine_sapling",
    "biomesoplenty:wandering_trader/redwood_sapling",
    "biomesoplenty:wandering_trader/snowblossom_sapling",
    "biomesoplenty:wandering_trader/willow_sapling",
)

TARGET_CLASSES = (
    "biomesoplenty/neoforge/client/FluidClientHandler.class",
    "biomesoplenty/client/renderer/AnomalyRenderer.class",
    "biomesoplenty/worldgen/feature/misc/FleshTendonFeature.class",
    "biomesoplenty/worldgen/feature/misc/EndscraperFeature.class",
    "biomesoplenty/worldgen/feature/misc/StringyCobwebFeature.class",
    "biomesoplenty/worldgen/feature/misc/CragMossFeature.class",
    "biomesoplenty/worldgen/feature/misc/SmallFumaroleFeature.class",
    "biomesoplenty/worldgen/feature/misc/NetherVinesFeature.class",
    "biomesoplenty/worldgen/feature/misc/RainforestCliffsVinesFeature.class",
    "biomesoplenty/worldgen/feature/misc/DripstoneSplatterFeature.class",
    "biomesoplenty/worldgen/feature/tree/BayouTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/CypressTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/EmpyrealTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/PalmTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/RedwoodTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/TaigaTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/UmbranTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/TwigletTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/BOPTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/BasicTreeFeature.class",
    "biomesoplenty/worldgen/feature/tree/BigTreeFeature.class",
    "biomesoplenty/init/ModTags$Fluids.class",
    "biomesoplenty/init/ModTags$Blocks.class",
    "biomesoplenty/particle/DripParticleBOP$BloodFallProvider.class",
    "biomesoplenty/block/HugeLilyPadBlock.class",
    "biomesoplenty/block/AlgalEndStoneBlock.class",
    "biomesoplenty/block/SpiderEggBlock.class",
    "biomesoplenty/block/PusBubbleBlock.class",
    "biomesoplenty/block/DoubleWaterPlantBlock.class",
    "biomesoplenty/init/ModConfig.class",
    "sereneseasons/neoforge/core/SereneSeasonsNeoForge.class",
    "terrablender/worldgen/RegionUtils.class",
)

JAVA_SOURCE = r"""
import java.lang.invoke.LambdaMetafactory;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS18GlitchCore {
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL_ACCESSOR = "net/minecraft/world/level/LevelAccessor";
    static final String LEVEL_READER = "net/minecraft/world/level/LevelReader";
    static final String LEVEL_HEIGHT = "net/minecraft/world/level/LevelHeightAccessor";
    static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    static final String BBOX = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    static final String VOXEL = "net/minecraft/world/phys/shapes/DiscreteVoxelShape";
    static final String QUARTER = "biomesoplenty/block/properties/QuarterProperty";
    static final String BLOCK_TAGS = "net/minecraft/tags/BlockTags";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode findMethodByName(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$S18_PATCHED", "Z", null, Integer.valueOf(1)));
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n == null ? null : n.getNext(); cur != null; cur = cur.getNext()) {
            if (!(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) return cur;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n == null ? null : n.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (!(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) return cur;
        }
        return null;
    }

    static AbstractInsnNode prevRealOrLabel(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n == null ? null : n.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (!(cur instanceof LineNumberNode) && !(cur instanceof FrameNode) && !(cur instanceof LabelNode)) return cur;
        }
        return null;
    }

    static AbstractInsnNode nextRealOrLabel(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n == null ? null : n.getNext(); cur != null; cur = cur.getNext()) {
            if (!(cur instanceof LineNumberNode) && !(cur instanceof FrameNode) && !(cur instanceof LabelNode)) return cur;
        }
        return null;
    }

    static int intConst(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return ii.operand;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv;
        return Integer.MIN_VALUE;
    }

    static void replaceConsecutiveFrames(InsnList insns) {
        for (AbstractInsnNode n = insns.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof FrameNode) {
                AbstractInsnNode scan = nxt;
                while (scan instanceof LineNumberNode || scan instanceof LabelNode) {
                    scan = scan.getNext();
                }
                if (scan instanceof FrameNode) {
                    insns.remove(n);
                }
            }
            n = nxt;
        }
    }

    static byte[] emitVerified(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.instructions != null && m.instructions.size() > 0) {
                replaceConsecutiveFrames(m.instructions);
            }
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

    static int countMatches(MethodNode m, java.util.function.Predicate<AbstractInsnNode> pred) {
        int c = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (pred.test(n)) c++;
        }
        return c;
    }

    static boolean is255(AbstractInsnNode n) {
        return intConst(n) == 255;
    }

    static int replaceHardcoded255WithGetMaxY(MethodNode m, int worldVar, boolean isWgl) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (is255(n)) {
                AbstractInsnNode prev = prevRealOrLabel(n);
                AbstractInsnNode after = nextRealOrLabel(n);
                if (prev instanceof MethodInsnNode pm && pm.name.equals("getY")
                    && after instanceof JumpInsnNode j
                    && (j.getOpcode() == Opcodes.IF_ICMPLT || j.getOpcode() == Opcodes.IF_ICMPGE)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, worldVar));
                    rep.add(new MethodInsnNode(
                        Opcodes.INVOKEINTERFACE,
                        isWgl ? WGL : LEVEL_HEIGHT,
                        "getMaxY",
                        "()I",
                        true));
                    m.instructions.insertBefore(n, rep);
                    m.instructions.remove(n);
                    count++;
                }
            }
            n = nxt;
        }
        return count;
    }

    // Check if an instruction invokes world.getMaxY() properly via LevelHeightAccessor in JVM:
    // Actually MC 26.4 LevelHeightAccessor has getMaxY()I; WorldGenLevel extends ServerLevelAccessor -> LevelAccessor -> LevelReader -> LevelHeightAccessor.
    // To be 100% safe for bytecode resolution on exact declared interface, always invoke on LevelHeightAccessor!
    static void fixGetMaxYOwner(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getMaxY") && mi.desc.equals("()I")
                    && mi.owner.equals(WGL)) {
                    mi.owner = LEVEL_HEIGHT;
                }
            }
        }
    }

    // 1. FluidClientHandler: @EventBusSubscriber(modid="biomesoplenty", value={Dist.CLIENT})
    static byte[] patchFluidClientHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (cn.visibleAnnotations == null) throw new IllegalStateException("No annotations on FluidClientHandler");
        AnnotationNode ebs = null;
        for (AnnotationNode an : cn.visibleAnnotations) {
            if (an.desc.equals("Lnet/neoforged/fml/common/EventBusSubscriber;")) {
                ebs = an;
                break;
            }
        }
        if (ebs == null) throw new IllegalStateException("Missing @EventBusSubscriber");
        if (ebs.values != null) {
            for (int i = 0; i < ebs.values.size(); i += 2) {
                if ("value".equals(ebs.values.get(i))) return null;
            }
        }
        if (checkOnly) return new byte[0];
        if (ebs.values == null) ebs.values = new ArrayList<>();
        ebs.values.add("value");
        List<Object> arr = new ArrayList<>();
        arr.add(new String[]{"Lnet/neoforged/api/distmarker/Dist;", "CLIENT"});
        ebs.values.add(arr);
        return emitVerified(cn);
    }

    // 2. AnomalyRenderer: pushPose(); try { submit(...); } finally { popPose(); } (no silent catch)
    static byte[] patchAnomalyRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "submit");
        // Verify original try/catch swallows java/lang/Exception
        if (m.tryCatchBlocks.size() != 1 || !"java/lang/Exception".equals(m.tryCatchBlocks.get(0).type)) {
            throw new IllegalStateException("Unexpected tryCatchBlocks in AnomalyRenderer.submit: " + m.tryCatchBlocks.size());
        }
        MethodInsnNode submitCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("submit")
                && mi.owner.equals("net/minecraft/client/renderer/block/BlockModelRenderState")) {
                submitCall = mi;
                break;
            }
        }
        if (submitCall == null) throw new IllegalStateException("Missing BlockModelRenderState.submit call");
        // Locate pushPose and popPose
        AbstractInsnNode pushPoseCall = null;
        AbstractInsnNode popPoseCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("com/mojang/blaze3d/vertex/PoseStack")) {
                if (mi.name.equals("pushPose")) pushPoseCall = mi;
                if (mi.name.equals("popPose")) popPoseCall = mi;
            }
        }
        if (pushPoseCall == null || popPoseCall == null) {
            throw new IllegalStateException("Missing pushPose/popPose in AnomalyRenderer.submit");
        }
        // Rebuild submit cleanly
        InsnList insns = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        insns.add(lStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD,
            "biomesoplenty/client/renderer/AnomalyRenderer$AnomalyRenderState",
            "state", "L" + BLOCK_STATE + ";"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "biomesoplenty/block/AnomalyBlock",
            "ANOMALY_TYPE", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue",
            "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "biomesoplenty/block/AnomalyBlock$AnomalyType",
            "STABLE", "Lbiomesoplenty/block/AnomalyBlock$AnomalyType;"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSkip));

        // poseStack.pushPose();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "pushPose", "()V", false));

        // try { renderState.anomalyRenderState.submit(...); } finally { poseStack.popPose(); }
        insns.add(lTryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD,
            "biomesoplenty/client/renderer/AnomalyRenderer$AnomalyRenderState",
            "anomalyRenderState", "Lnet/minecraft/client/renderer/block/BlockModelRenderState;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD,
            "biomesoplenty/client/renderer/AnomalyRenderer$AnomalyRenderState",
            "lightCoords", "I"));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/renderer/texture/OverlayTexture",
            "NO_OVERLAY", "I"));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/renderer/block/BlockModelRenderState",
            "submit", submitCall.desc, false));
        insns.add(lTryEnd);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lSkip));

        insns.add(lCatch);
        Object[] locals = new Object[]{
            "biomesoplenty/client/renderer/AnomalyRenderer",
            "biomesoplenty/client/renderer/AnomalyRenderer$AnomalyRenderState",
            "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/renderer/state/level/CameraRenderState",
            BLOCK_STATE
        };
        insns.add(fNew(locals, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new InsnNode(Opcodes.ATHROW));

        insns.add(lSkip);
        insns.add(fNew(locals, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));

        m.instructions = insns;
        m.tryCatchBlocks = new ArrayList<>();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        m.localVariables = null;
        m.maxLocals = 7;
        addMarker(cn);
        return emitVerified(cn);
    }

    // 3-5. respectsCutoff(WorldGenRegion, BlockPos)Z -> (WorldGenLevel, BlockPos)Z with instanceof guard
    static void widenRespectsCutoff(ClassNode cn) {
        String oldDesc = "(L" + WGR + ";L" + BLOCK_POS + ";)Z";
        String newDesc = "(L" + WGL + ";L" + BLOCK_POS + ";)Z";
        MethodNode rc = findMethod(cn, "respectsCutoff", oldDesc);
        boolean isStatic = (rc.access & Opcodes.ACC_STATIC) != 0;
        rc.desc = newDesc;
        int argRegion = isStatic ? 0 : 1;
        int argPos = isStatic ? 1 : 2;
        int tempRegion = isStatic ? 2 : 3;

        // Replace body: if (!(world instanceof WorldGenRegion r)) return true; else existing body using r
        // Safer: prepend instanceof check, store casted region into tempRegion, rewrite loads of argRegion inside body.
        // Note: existing body uses argRegion and argPos. Let's inspect local slot count and just shift or reuse argRegion after cast!
        // In JVM bytecode, after `aload argRegion; instanceof WGR; ifne ok; iconst_1; ireturn; ok: aload argRegion; checkcast WGR; astore argRegion`,
        // we must make sure F_NEW frame reflects argRegion as WGR (or Object).
        LabelNode lIsRegion = new LabelNode();
        Object[] locals;
        if (isStatic) {
            locals = new Object[]{WGL, BLOCK_POS};
        } else {
            locals = new Object[]{cn.name, WGL, BLOCK_POS};
        }
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, argRegion));
        prefix.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lIsRegion));
        prefix.add(new InsnNode(Opcodes.ICONST_1));
        prefix.add(new InsnNode(Opcodes.IRETURN));
        prefix.add(lIsRegion);
        prefix.add(fNew(locals, new Object[0]));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, argRegion));
        prefix.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        prefix.add(new VarInsnNode(Opcodes.ASTORE, argRegion));
        rc.instructions.insert(prefix);
        if (rc.localVariables != null) rc.localVariables = null;
        // Rewrite any existing frame in rc that lists WGR at argRegion: leave as WGR (valid since astore argRegion already cast it!).

        // Rewrite all call sites: remove CHECKCAST WGR immediately before respectsCutoff, update desc
        int callsUpdated = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name)
                    && mi.name.equals("respectsCutoff") && mi.desc.equals(oldDesc)) {
                    mi.desc = newDesc;
                    callsUpdated++;
                }
                n = nxt;
            }
            // Remove CHECKCAST WGR only when it immediately precedes loading pos and calling respectsCutoff
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(WGR)) {
                    // Look ahead up to 12 insns for respectsCutoff call on this class
                    AbstractInsnNode scan = nxt;
                    boolean feedsRespectsCutoff = false;
                    for (int k = 0; k < 12 && scan != null; k++, scan = scan.getNext()) {
                        if (scan instanceof MethodInsnNode mi && mi.owner.equals(cn.name)
                            && mi.name.equals("respectsCutoff")) {
                            feedsRespectsCutoff = true;
                            break;
                        }
                        if (scan instanceof JumpInsnNode || scan instanceof TypeInsnNode) break;
                    }
                    if (feedsRespectsCutoff) {
                        m.instructions.remove(n);
                    }
                }
                n = nxt;
            }
        }
        if (callsUpdated == 0) throw new IllegalStateException("No respectsCutoff callers updated in " + cn.name);
        // Check if any CHECKCAST WGR remains in the class (should be 0 except our own in respectsCutoff)
        for (MethodNode m : cn.methods) {
            if (m == rc) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(WGR)) {
                    throw new IllegalStateException("Remaining CHECKCAST WorldGenRegion in " + cn.name + "." + m.name);
                }
            }
        }
    }

    static byte[] patchFleshTendon(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        widenRespectsCutoff(cn);
        // Fix Y-doubling: pos.offset(..., pos.getY(), ...) -> 0 in place(...)
        MethodNode place = findMethodByName(cn, "place");
        int fixedY = 0;
        for (AbstractInsnNode n = place.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_POS)
                && mi.name.equals("getY") && mi.desc.equals("()I")) {
                AbstractInsnNode prev = prevRealOrLabel(n);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                    AbstractInsnNode after = nextRealOrLabel(n);
                    // Only match `pos.offset(x, pos.getY(), z)` (followed by loading zOff), NOT `endPos.getY() - pos.getY()` (`ISUB`) or `==` (`IF_ICMPNE`)
                    if (after instanceof VarInsnNode ai && ai.getOpcode() == Opcodes.ILOAD) {
                        place.instructions.insertBefore(prev, new InsnNode(Opcodes.ICONST_0));
                        place.instructions.remove(prev);
                        place.instructions.remove(n);
                        fixedY++;
                    }
                }
            }
            n = nxt;
        }
        if (fixedY != 1) throw new IllegalStateException("Expected 1 pos.getY() inside offset in FleshTendonFeature.place, got " + fixedY);
        addMarker(cn);
        return emitVerified(cn);
    }

    static byte[] patchEndscraper(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        widenRespectsCutoff(cn);
        int replaced255 = 0;
        for (MethodNode m : cn.methods) {
            // Find WorldGenLevel parameter local slot
            Type[] args = Type.getArgumentTypes(m.desc);
            int slot = ((m.access & Opcodes.ACC_STATIC) != 0) ? 0 : 1;
            int wglSlot = -1;
            for (Type t : args) {
                if (t.getInternalName().equals(WGL)) {
                    wglSlot = slot;
                    break;
                }
                slot += t.getSize();
            }
            if (wglSlot >= 0) {
                replaced255 += replaceHardcoded255WithGetMaxY(m, wglSlot, true);
            }
        }
        if (replaced255 != 1) throw new IllegalStateException("Expected 1 >=255 in EndscraperFeature, got " + replaced255);
        fixGetMaxYOwner(cn);
        addMarker(cn);
        return emitVerified(cn);
    }

    static byte[] patchStringyCobweb(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        widenRespectsCutoff(cn);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 6. CragMossFeature: blockstate1.getBlock() == AIR && (blockstate.getBlock() == STONE || GRAVEL || ...)
    static byte[] patchCragMoss(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "place");
        // Find the 6 comparisons: AIR (IF_ACMPNE -> labelX), STONE (IF_ACMPEQ -> labelBody),
        // GRAVEL, ANDESITE, DIORITE, GRANITE (IF_ACMPEQ -> labelBody), DIRT (IF_ACMPNE -> labelX)
        AbstractInsnNode airJump = null;
        AbstractInsnNode stoneJump = null;
        List<JumpInsnNode> orJumps = new ArrayList<>();
        JumpInsnNode dirtJump = null;
        String[] blocks = {"AIR", "STONE", "GRAVEL", "ANDESITE", "DIORITE", "GRANITE", "DIRT"};
        int idx = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(BLOCKS) && fi.name.equals(blocks[idx])) {
                AbstractInsnNode j = nextReal(n);
                if (!(j instanceof JumpInsnNode ji)) {
                    throw new IllegalStateException("Expected Jump after Blocks." + blocks[idx]);
                }
                if (idx == 0) airJump = ji;
                else if (idx == 1) stoneJump = ji;
                else if (idx < 6) orJumps.add(ji);
                else dirtJump = ji;
                idx++;
                if (idx == blocks.length) break;
            }
        }
        if (idx != blocks.length || airJump == null || stoneJump == null || dirtJump == null) {
            throw new IllegalStateException("Failed to match 7 block checks in CragMossFeature.place, matched=" + idx);
        }
        // Currently:
        //   if (bs1.getBlock() != AIR) goto L_CHECK_GRAVEL;   <-- BUG!
        //   if (bs.getBlock() == STONE) goto L_BODY;
        //   L_CHECK_GRAVEL:
        //   if (bs.getBlock() == GRAVEL) goto L_BODY;
        //   ...
        //   if (bs.getBlock() != DIRT) goto L_SKIP;
        //   L_BODY:
        // Fix: redirect airJump directly to dirtJump.label (L_SKIP)!
        JumpInsnNode airJi = (JumpInsnNode) airJump;
        JumpInsnNode stoneJi = (JumpInsnNode) stoneJump;
        if (airJi.getOpcode() != Opcodes.IF_ACMPNE || dirtJump.getOpcode() != Opcodes.IF_ACMPNE) {
            throw new IllegalStateException("Unexpected jump opcodes in CragMossFeature");
        }
        if (stoneJi.getOpcode() != Opcodes.IF_ACMPEQ) {
            // If compiled as STONE != -> skip, handle accordingly
            throw new IllegalStateException("Unexpected STONE jump opcode: " + stoneJi.getOpcode());
        }
        airJi.label = dirtJump.label;
        addMarker(cn);
        return emitVerified(cn);
    }

    // 7. SmallFumaroleFeature: check world.getBlockState(blockpos) instead of pos for ORPIMENT_BUD/CLUSTER
    static byte[] patchSmallFumarole(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "place");
        // Find the VarInsnNode loading blockpos right before the ORPIMENT_BUD/CLUSTER checks.
        // In place(WorldGenLevel world=1, ChunkGenerator=2, RandomSource=3, BlockPos pos=4), find `blockpos` var.
        int blockposVar = -1;
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("biomesoplenty/api/block/BOPBlocks")
                && (fi.name.equals("ORPIMENT_BUD") || fi.name.equals("ORPIMENT_CLUSTER"))) {
                // Walk back to world.getBlockState(var)
                AbstractInsnNode back = n;
                for (int k = 0; k < 10 && back != null; k++, back = back.getPrevious()) {
                    if (back instanceof MethodInsnNode mi && mi.name.equals("getBlockState")
                        && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";")) {
                        AbstractInsnNode arg = prevRealOrLabel(back);
                        if (arg instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                            if (blockposVar < 0) {
                                // Discover blockpos slot from the isAirOrLeaves call just before!
                                for (AbstractInsnNode b2 = back.getPrevious(); b2 != null; b2 = b2.getPrevious()) {
                                    if (b2 instanceof MethodInsnNode m2 && m2.name.equals("isAirOrLeaves")) {
                                        AbstractInsnNode a2 = prevRealOrLabel(b2);
                                        if (a2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var != 4) {
                                            blockposVar = v2.var;
                                            break;
                                        }
                                    }
                                }
                            }
                            if (blockposVar < 0) throw new IllegalStateException("Could not find blockpos slot in SmallFumaroleFeature");
                            vi.var = blockposVar;
                            fixed++;
                        }
                        break;
                    }
                }
            }
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 pos->blockpos fixes in SmallFumaroleFeature, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 8-9. NetherVinesFeature & RainforestCliffsVinesFeature: inner height-loop `return false;` -> `break;`
    static byte[] patchVineFeature(byte[] data, boolean checkOnly, String clsName) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "place");
        // Find the final `iconst_1; ireturn` (or loop end) and locate the inner height-loop exit label
        // Actually find the GOTO back to height loop header, or find the `for (int i = 0; i < 128; i++)` increment (`IINC i, 1`).
        // The `IINC` for outer loop is right after the inner height loop!
        int outerIncVar = -1;
        LabelNode lOuterInc = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode ii && ii.incr == 1) {
                // Find the `if_icmplt` against 128 that targets the outer loop body
                AbstractInsnNode p1 = nextReal(n);
                if (p1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                    // Check if header compares ii.var with 128
                    for (AbstractInsnNode h = j.label; h != null; h = h.getNext()) {
                        if (h instanceof IntInsnNode ci && ci.operand == 128) {
                            outerIncVar = ii.var;
                            break;
                        }
                        if (h instanceof JumpInsnNode) break;
                    }
                }
                if (outerIncVar >= 0) {
                    // Insert/find label right before this outer IINC!
                    // Wait: verify whether there's an inner IINC (height++) BEFORE this outer IINC!
                    lOuterInc = new LabelNode();
                    m.instructions.insertBefore(n, lOuterInc);
                    break;
                }
            }
        }
        if (lOuterInc == null) {
            // Maybe compiler put outer loop check with another pattern; scan for IINC whose preceding insn is a GOTO to inner loop header
            throw new IllegalStateException("Could not find outer loop IINC in " + clsName);
        }
        // Replace `ICONST_0; IRETURN` occurrences inside the inner loop (after first IINC, no — before lOuterInc and AFTER the `targetHeight` variable assignment)
        // Simply find the `return false;` immediately following `canPlaceOn`/`setBlock`/`replace` inside the inner loop:
        // There should be only 1 `ICONST_0; IRETURN` before the first `if (!placeOn) return false;` is BEFORE the 128 loop!
        boolean seen128 = false;
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n == lOuterInc) break;
            if (n instanceof IntInsnNode ci && ci.operand == 128) seen128 = true;
            if (seen128 && n.getOpcode() == Opcodes.IRETURN) {
                AbstractInsnNode prev = prevRealOrLabel(n);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    m.instructions.insertBefore(prev, new JumpInsnNode(Opcodes.GOTO, lOuterInc));
                    m.instructions.remove(prev);
                    m.instructions.remove(n);
                    replaced++;
                }
            }
            n = nxt;
        }
        if (replaced == 0) throw new IllegalStateException("No inner return false replaced in " + clsName);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 10. DripstoneSplatterFeature: cap height in growPointedDripstone before overwriting non-air/non-water
    static byte[] patchDripstoneSplatter(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "growPointedDripstone");
        // Signature: (LevelAccessor=0, BlockPos=1, Direction=2, int height=3, boolean merge=4)V
        // Prepend loop:
        //   MutableBlockPos probe = pos.mutable();
        //   int maxH = 0;
        //   while (maxH < height) {
        //       if (!isAir(level, probe) && !level.isWaterAt(probe)) break;
        //       maxH++;
        //       probe.move(dir);
        //   }
        //   height = maxH;
        //   if (height <= 0) return;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lOk = new LabelNode();
        LabelNode lReturn = new LabelNode();
        LabelNode lContinue = new LabelNode();
        Object[] locals = new Object[]{
            LEVEL_ACCESSOR, BLOCK_POS, DIRECTION, Opcodes.INTEGER, Opcodes.INTEGER, MUT_POS, Opcodes.INTEGER
        };
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "mutable", "()L" + MUT_POS + ";", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 5));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new VarInsnNode(Opcodes.ISTORE, 6));
        pre.add(lLoop);
        pre.add(fNew(locals, new Object[0]));
        pre.add(new VarInsnNode(Opcodes.ILOAD, 6));
        pre.add(new VarInsnNode(Opcodes.ILOAD, 3));
        pre.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        // if (isAir(level, probe)) goto lOk
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isAir",
            "(Lnet/minecraft/world/level/LevelSimulatedReader;L" + BLOCK_POS + ";)Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        // if (!level.isWaterAt(probe)) goto lDone
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_READER, "isWaterAt",
            "(L" + BLOCK_POS + ";)Z", true));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        pre.add(lOk);
        pre.add(fNew(locals, new Object[0]));
        pre.add(new IincInsnNode(6, 1));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "move",
            "(L" + DIRECTION + ";)L" + MUT_POS + ";", false));
        pre.add(new InsnNode(Opcodes.POP));
        pre.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        pre.add(lDone);
        pre.add(fNew(locals, new Object[0]));
        pre.add(new VarInsnNode(Opcodes.ILOAD, 6));
        pre.add(new VarInsnNode(Opcodes.ISTORE, 3));
        pre.add(new VarInsnNode(Opcodes.ILOAD, 3));
        pre.add(new JumpInsnNode(Opcodes.IFGT, lContinue));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lContinue);
        pre.add(fNew(new Object[]{LEVEL_ACCESSOR, BLOCK_POS, DIRECTION, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));

        // Shift existing local slots >= 5 by +2 so probe/maxH don't collide!
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.var >= 5) vi.var += 2;
            else if (n instanceof IincInsnNode ii && ii.var >= 5) ii.var += 2;
            else if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 5) {
                List<Object> nl = new ArrayList<>();
                for (int i = 0; i < 5; i++) nl.add(fn.local.get(i));
                nl.add(MUT_POS);
                nl.add(Opcodes.INTEGER);
                for (int i = 5; i < fn.local.size(); i++) nl.add(fn.local.get(i));
                fn.local = nl;
            }
        }
        m.localVariables = null;
        m.instructions.insert(pre);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 11-17. 7 BOP tree features:
    //   - fix ground-descent while loop: (startPos.getY() >= minY + 1 && (empty || leaves))
    //   - fix discarded `pos.below();` -> `pos = pos.below();` (4 trees)
    //   - fix hardcoded >= 255 -> >= world.getMaxY()
    //   - EmpyrealTreeFeature: checkSpace radius 2 -> 4
    static byte[] patchBopTree(byte[] data, boolean checkOnly, boolean fixPosBelow, boolean fixEmpyrealRadius) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode doPlace = findMethodByName(cn, "doPlace");

        // 1) Fix ground-descent `while (startPos.getY() >= world.getMinY() + 1 && X || leaves)`:
        //    In bytecode:
        //      getY; getMinY; iconst_1; iadd; if_icmplt L_LEAVES_CHECK  <-- BUG! should jump to L_EXIT!
        //      ... X ... ifne L_BODY
        //      L_LEAVES_CHECK:
        //      ... is(LEAVES) ... ifeq L_EXIT
        //      L_BODY:
        //      startPos = startPos.below(); goto L_HEADER
        //      L_EXIT:
        boolean fixedWhile = false;
        for (AbstractInsnNode n = doPlace.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(BLOCK_TAGS) && fi.name.equals("LEAVES")) {
                AbstractInsnNode isCall = nextReal(n);
                AbstractInsnNode leavesExit = nextReal(isCall);
                if (!(leavesExit instanceof JumpInsnNode lExitJump) || lExitJump.getOpcode() != Opcodes.IFEQ) {
                    continue;
                }
                LabelNode lExit = lExitJump.label;
                // Walk back to `getMinY; iconst_1; iadd; if_icmplt`
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof MethodInsnNode mi && mi.name.equals("getMinY")) {
                        AbstractInsnNode i1 = nextReal(b);
                        AbstractInsnNode iadd = nextReal(i1);
                        AbstractInsnNode cmp = nextReal(iadd);
                        if (i1 != null && intConst(i1) == 1
                            && iadd != null && iadd.getOpcode() == Opcodes.IADD
                            && cmp instanceof JumpInsnNode cmpJ && cmpJ.getOpcode() == Opcodes.IF_ICMPLT) {
                            cmpJ.label = lExit;
                            fixedWhile = true;
                            break;
                        }
                    }
                }
                if (fixedWhile) break;
            }
        }
        if (!fixedWhile) throw new IllegalStateException("Could not fix ground-descent while in " + cn.name);

        // 2) Fix discarded `pos.below();` -> `pos = pos.below();` (single occurrence in doPlace: aload pos; invokevirtual below()LBlockPos;; pop)
        if (fixPosBelow) {
            int fixed = 0;
            for (AbstractInsnNode n = doPlace.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_POS)
                    && mi.name.equals("below") && mi.desc.equals("()L" + BLOCK_POS + ";")) {
                    AbstractInsnNode prev = prevRealOrLabel(n);
                    AbstractInsnNode after = nextReal(n);
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && after != null && after.getOpcode() == Opcodes.POP) {
                        doPlace.instructions.insertBefore(after, new VarInsnNode(Opcodes.ASTORE, vi.var));
                        doPlace.instructions.remove(after);
                        fixed++;
                    }
                }
                n = nxt;
            }
            if (fixed != 1) throw new IllegalStateException("Expected 1 discarded pos.below() in " + cn.name + ", got " + fixed);
        }

        // 3) Fix hardcoded >= 255 -> >= world.getMaxY() in any method taking WorldGenLevel or LevelAccessor
        int replaced255 = 0;
        for (MethodNode m : cn.methods) {
            Type[] args = Type.getArgumentTypes(m.desc);
            int slot = ((m.access & Opcodes.ACC_STATIC) != 0) ? 0 : 1;
            int wglSlot = -1;
            for (Type t : args) {
                String iname = t.getInternalName();
                if (iname.equals(WGL) || iname.equals(LEVEL_ACCESSOR)) {
                    wglSlot = slot;
                    break;
                }
                slot += t.getSize();
            }
            if (wglSlot >= 0) {
                replaced255 += replaceHardcoded255WithGetMaxY(m, wglSlot, true);
            }
        }
        if (replaced255 < 1) throw new IllegalStateException("Expected >=1 hardcoded 255 in " + cn.name + ", got " + replaced255);
        fixGetMaxYOwner(cn);

        // 4) EmpyrealTreeFeature: checkSpace(world, pos, height + 20, 2) -> radius 4
        if (fixEmpyrealRadius) {
            int fixedRad = 0;
            for (AbstractInsnNode n = doPlace.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("checkSpace")) {
                    AbstractInsnNode arg = prevRealOrLabel(n);
                    if (arg != null && intConst(arg) == 2) {
                        doPlace.instructions.insertBefore(arg, new InsnNode(Opcodes.ICONST_4));
                        doPlace.instructions.remove(arg);
                        fixedRad++;
                    }
                }
            }
            if (fixedRad != 1) throw new IllegalStateException("Expected 1 checkSpace radius 2->4 in EmpyrealTreeFeature, got " + fixedRad);
        }

        addMarker(cn);
        return emitVerified(cn);
    }

    // 18. TwigletTreeFeature: cocoa pos.offset(dx, 0, dz) -> pos.offset(dx, y, dz)
    static byte[] patchTwigletTree(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "doPlace");
        // Find getOpposite().getStepX(); iconst_0; ... getOpposite().getStepZ(); offset(III)
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(DIRECTION) && mi.name.equals("getStepX")) {
                AbstractInsnNode zero = nextRealOrLabel(n);
                if (zero != null && zero.getOpcode() == Opcodes.ICONST_0) {
                    // Find loop variable y from preceding `pos.above(y)` or `iload y` compared to height
                    // Actually walk forward to confirm offset(III)
                    AbstractInsnNode scan = zero;
                    boolean ok = false;
                    for (int k = 0; k < 10 && scan != null; k++, scan = nextRealOrLabel(scan)) {
                        if (scan instanceof MethodInsnNode om && om.owner.equals(BLOCK_POS)
                            && om.name.equals("offset") && om.desc.equals("(III)L" + BLOCK_POS + ";")) {
                            ok = true;
                            break;
                        }
                    }
                    if (!ok) continue;
                    // Find `y` slot: right before this `pos.offset(...)`, there is a `for (int y = ...)` loop whose IINC increments y!
                    int yVar = -1;
                    for (AbstractInsnNode f = zero.getNext(); f != null; f = f.getNext()) {
                        if (f instanceof IincInsnNode ii && ii.incr == 1) {
                            yVar = ii.var;
                            break;
                        }
                    }
                    if (yVar < 0) throw new IllegalStateException("Could not find y loop var in TwigletTreeFeature.doPlace");
                    m.instructions.insertBefore(zero, new VarInsnNode(Opcodes.ILOAD, yVar));
                    m.instructions.remove(zero);
                    fixed++;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 cocoa offset dy=0->y in TwigletTreeFeature, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 19. BOPTreeFeature: updateLeaves skip stale filled cells when smallestDistance != 0; setHanging/setTrunkFruit return true
    static byte[] patchBopTreeFeature(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        // 19a. updateLeaves(LevelAccessor=0, BoundingBox=1, Set logs=2, Set dec=3, Set roots=4)
        // Locals: shape=5, maxDistance=6, toCheck=7, neighborPos=8, smallestDistance=9, iterator=10, pos=11
        MethodNode ul = findMethodByName(cn, "updateLeaves");
        // Verify v23_glitchcore_rework is intact
        boolean hasHelper = false;
        for (AbstractInsnNode n = ul.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("sereneseasons/util/OalgoGlitchCoreHelper")
                && mi.name.equals("fillBothSets")) {
                hasHelper = true;
                break;
            }
        }
        if (!hasHelper) throw new IllegalStateException("Expected v23 OalgoGlitchCoreHelper.fillBothSets in BOPTreeFeature.updateLeaves");

        // Find the first `BoundingBox.isInside(Vec3i)` followed by `IFEQ lLoopHead`
        JumpInsnNode firstIsInsideJump = null;
        for (AbstractInsnNode n = ul.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(BBOX) && mi.name.equals("isInside")) {
                AbstractInsnNode j = nextReal(n);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    firstIsInsideJump = ji;
                    break;
                }
            }
        }
        if (firstIsInsideJump == null) throw new IllegalStateException("Missing first isInside in updateLeaves");
        LabelNode lContinue = firstIsInsideJump.label;
        LabelNode lProceed = new LabelNode();
        Object[] locals = new Object[]{
            LEVEL_ACCESSOR, BBOX, "java/util/Set", "java/util/Set", "java/util/Set",
            VOXEL, Opcodes.INTEGER, "java/util/List", MUT_POS, Opcodes.INTEGER,
            "java/util/Iterator", BLOCK_POS
        };
        InsnList check = new InsnList();
        check.add(new VarInsnNode(Opcodes.ILOAD, 9)); // smallestDistance
        check.add(new JumpInsnNode(Opcodes.IFEQ, lProceed));
        check.add(new VarInsnNode(Opcodes.ALOAD, 5)); // shape
        check.add(new VarInsnNode(Opcodes.ALOAD, 11)); // pos
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        check.add(new VarInsnNode(Opcodes.ALOAD, 1));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minX", "()I", false));
        check.add(new InsnNode(Opcodes.ISUB));
        check.add(new VarInsnNode(Opcodes.ALOAD, 11));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        check.add(new VarInsnNode(Opcodes.ALOAD, 1));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minY", "()I", false));
        check.add(new InsnNode(Opcodes.ISUB));
        check.add(new VarInsnNode(Opcodes.ALOAD, 11));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        check.add(new VarInsnNode(Opcodes.ALOAD, 1));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minZ", "()I", false));
        check.add(new InsnNode(Opcodes.ISUB));
        check.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL, "isFull", "(III)Z", false));
        check.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        check.add(lProceed);
        check.add(fNew(locals, new Object[0]));
        ul.instructions.insert(firstIsInsideJump, check);

        // 19b. setHanging & setTrunkFruit: return true right after this.setBlock(...)
        for (String mname : new String[]{"setHanging", "setTrunkFruit"}) {
            MethodNode sm = findMethodByName(cn, mname);
            int fixed = 0;
            for (AbstractInsnNode n = sm.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("setBlock")) {
                    // Replace fall-through into `iconst_0; ireturn` by inserting `iconst_1; ireturn` right after setBlock (pop boolean if any)
                    AbstractInsnNode after = nextReal(n);
                    InsnList ret = new InsnList();
                    if (mi.desc.endsWith(")Z") && after != null && after.getOpcode() == Opcodes.POP) {
                        sm.instructions.insertBefore(after, new InsnNode(Opcodes.IRETURN));
                        sm.instructions.remove(after);
                    } else {
                        ret.add(new InsnNode(Opcodes.ICONST_1));
                        ret.add(new InsnNode(Opcodes.IRETURN));
                        sm.instructions.insert(n, ret);
                    }
                    fixed++;
                    break;
                }
            }
            if (fixed != 1) throw new IllegalStateException("Expected setBlock in BOPTreeFeature." + mname);
        }

        addMarker(cn);
        return emitVerified(cn);
    }

    // 20-21. BasicTreeFeature / BigTreeFeature: hanging loop `for (int i = 0; ...)` -> `i = 1`
    static byte[] patchHangingLoopStart1(byte[] data, boolean checkOnly, String methodName) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, methodName);
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setHanging")) {
                // Walk backwards to the `i = 0` (`ICONST_0; ISTORE k`) before the `ILOAD k; ILOAD hanging_height; IF_ICMPGE`
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                        AbstractInsnNode l2 = prevRealOrLabel(b);
                        AbstractInsnNode l1 = prevRealOrLabel(l2);
                        if (l1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD) {
                            AbstractInsnNode store = prevRealOrLabel(l1);
                            AbstractInsnNode zero = prevRealOrLabel(store);
                            if (store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE && sv.var == vi.var
                                && zero != null && zero.getOpcode() == Opcodes.ICONST_0) {
                                m.instructions.insertBefore(zero, new InsnNode(Opcodes.ICONST_1));
                                m.instructions.remove(zero);
                                fixed++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 hanging loop i=0->1 in " + cn.name + "." + methodName + ", got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 22-23. ModTags$Fluids ("null" -> "liquid_null") & ModTags$Blocks (NULL_PLACEABLE "null_replaceable" -> "null_placeable")
    static byte[] patchModTagsFluids(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "liquid_null".equals(ldc.cst)) return null;
        }
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "null".equals(ldc.cst)) {
                ldc.cst = "liquid_null";
                fixed++;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 'null' ldc in ModTags$Fluids.<clinit>, got " + fixed);
        return emitVerified(cn);
    }

    static byte[] patchModTagsBlocks(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "null_placeable".equals(ldc.cst)) return null;
        }
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                && fi.name.equals("NULL_PLACEABLE")) {
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof LdcInsnNode ldc && "null_replaceable".equals(ldc.cst)) {
                        ldc.cst = "null_placeable";
                        fixed++;
                        break;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 NULL_PLACEABLE ldc fix in ModTags$Blocks, got " + fixed);
        return emitVerified(cn);
    }

    // 24. DripParticleBOP$BloodFallProvider: DripHangParticle -> BloodFallAndLandParticle
    static byte[] patchBloodFallProvider(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String oldOwner = "biomesoplenty/particle/DripParticleBOP$DripHangParticle";
        String newOwner = "biomesoplenty/particle/DripParticleBOP$BloodFallAndLandParticle";
        MethodNode m = findMethodByName(cn, "createParticle");
        boolean hasOld = false;
        boolean hasNew = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals(oldOwner)) hasOld = true;
            if (n instanceof TypeInsnNode ti && ti.desc.equals(newOwner)) hasNew = true;
            if (n instanceof MethodInsnNode mi && mi.owner.equals(oldOwner)) hasOld = true;
            if (n instanceof FieldInsnNode fi && fi.owner.equals(oldOwner)) hasOld = true;
        }
        if (hasNew && !hasOld) return null;
        if (checkOnly) return new byte[0];
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(oldOwner)) {
                ti.desc = newOwner;
                replaced++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals(oldOwner)) {
                mi.owner = newOwner;
                replaced++;
            } else if (n instanceof FieldInsnNode fi && fi.owner.equals(oldOwner)) {
                fi.owner = newOwner;
                replaced++;
            }
        }
        if (replaced < 1) throw new IllegalStateException("Expected DripHangParticle refs in BloodFallProvider, got " + replaced);
        return emitVerified(cn);
    }

    // 25. HugeLilyPadBlock: fix NORTH_EAST sw, 4x && -> ||, override isValidBonemealTarget -> false
    static byte[] patchHugeLilyPad(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            // Also verify/repair missing frames at IF_ACMPNE -> ICONST_0 targets
            MethodNode usChk = findMethodByName(cn, "updateShape");
            boolean needsFrameFix = false;
            for (AbstractInsnNode n = usChk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    AbstractInsnNode after = nextRealOrLabel(ji.label);
                    if (after != null && after.getOpcode() == Opcodes.ICONST_0) {
                        boolean hasFrame = false;
                        for (AbstractInsnNode s = ji.label.getNext(); s != null && s != after; s = s.getNext()) {
                            if (s instanceof FrameNode) { hasFrame = true; break; }
                        }
                        if (!hasFrame) { needsFrameFix = true; break; }
                    }
                }
            }
            if (!needsFrameFix) return null;
            if (checkOnly) return new byte[0];
            FrameNode refFrame = null;
            for (AbstractInsnNode n = usChk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.type == Opcodes.F_NEW && fn.local != null) {
                    if (refFrame == null || fn.local.size() > refFrame.local.size()) refFrame = fn;
                }
            }
            for (AbstractInsnNode n = usChk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    AbstractInsnNode after = nextRealOrLabel(ji.label);
                    if (after != null && after.getOpcode() == Opcodes.ICONST_0) {
                        boolean hasFrame = false;
                        for (AbstractInsnNode s = ji.label.getNext(); s != null && s != after; s = s.getNext()) {
                            if (s instanceof FrameNode) { hasFrame = true; break; }
                        }
                        if (!hasFrame) {
                            usChk.instructions.insert(ji.label, fNew(refFrame.local.toArray(), new Object[0]));
                        }
                    }
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        MethodNode us = findMethodByName(cn, "updateShape");
        // 25a. Inside NORTH_EAST branch, `sw = se.relative(facing)` -> `se.relative(facing.getCounterClockWise())`
        boolean fixedNe = false;
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(QUARTER) && fi.name.equals("NORTH_EAST")) {
                // Find the 3rd `.relative(...)` inside this if block: nw=counterCW, se=opposite, sw=facing -> counterCW!
                int relCount = 0;
                for (AbstractInsnNode s = n.getNext(); s != null; s = s.getNext()) {
                    if (s instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_POS) && mi.name.equals("relative")) {
                        relCount++;
                        if (relCount == 3) {
                            us.instructions.insertBefore(s, new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL, DIRECTION, "getCounterClockWise", "()L" + DIRECTION + ";", false));
                            fixedNe = true;
                            break;
                        }
                    }
                    if (s instanceof FieldInsnNode f2 && f2.owner.equals(QUARTER) && f2.name.equals("SOUTH_EAST")) break;
                }
                break;
            }
        }
        if (!fixedNe) throw new IllegalStateException("Could not fix NORTH_EAST sw in HugeLilyPadBlock.updateShape");

        // 25b. 4 survival checks: `is(this) && FACING != facing && QUARTER != expected` -> `is(this) && (FACING != facing || QUARTER != expected)`
        //      In bytecode, for each quarter:
        //        is(this); IFEQ L_NEXT;
        //        getValue(FACING); aload facing; IF_ACMPEQ L_NEXT;   <-- BUG! Should jump to L_FAIL!
        //        getValue(QUARTER); getstatic Q; IF_ACMPEQ L_NEXT;
        //        L_FAIL: iconst_0; istore lilypadSurvive;
        //        L_NEXT:
        int fixedQ = 0;
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(cn.name) && fi.name.equals("FACING")) {
                // Verify this is followed by IF_ACMPEQ -> L_NEXT, then QUARTER check, then IF_ACMPEQ -> L_NEXT, then `iconst_0; istore`
                AbstractInsnNode j1 = nextReal(n);
                for (int k = 0; k < 5 && j1 != null && !(j1 instanceof JumpInsnNode); k++) j1 = nextReal(j1);
                if (!(j1 instanceof JumpInsnNode facingJump) || facingJump.getOpcode() != Opcodes.IF_ACMPEQ) continue;
                AbstractInsnNode qField = nextReal(j1);
                boolean isQuarterCheck = false;
                for (int k = 0; k < 6 && qField != null; k++, qField = nextReal(qField)) {
                    if (qField instanceof FieldInsnNode fq && fq.owner.equals(cn.name) && fq.name.equals("QUARTER")) {
                        isQuarterCheck = true;
                        break;
                    }
                    if (qField instanceof JumpInsnNode) break;
                }
                if (!isQuarterCheck) continue;
                AbstractInsnNode j2 = nextReal(qField);
                for (int k = 0; k < 6 && j2 != null && !(j2 instanceof JumpInsnNode); k++) j2 = nextReal(j2);
                if (!(j2 instanceof JumpInsnNode quarterJump) || quarterJump.getOpcode() != Opcodes.IF_ACMPEQ) continue;
                if (facingJump.label != quarterJump.label) continue;
                // Insert L_FAIL right after quarterJump and change facingJump to IF_ACMPNE -> L_FAIL
                LabelNode lFail = new LabelNode();
                us.instructions.insert(quarterJump, lFail);
                // Preserve exact frame from stack? Both paths arrive at L_FAIL with empty stack and same locals!
                // Wait: let's copy the frame right at lNext or compute? Even simpler: just emit no extra frame if quarterJump is followed by `iconst_0; istore`.
                // Wait: BasicVerifier REQUIRES a frame at any jump target!
                // Let's collect the exact frame at `facingJump` via Analyzer? We have Analyzer!
                facingJump.setOpcode(Opcodes.IF_ACMPNE);
                facingJump.label = lFail;
                fixedQ++;
            }
        }
        if (fixedQ != 4) throw new IllegalStateException("Expected 4 FACING/QUARTER checks in HugeLilyPadBlock.updateShape, got " + fixedQ);
        // Compute exact frames for the 4 newly inserted L_FAIL labels by reading locals at updateShape entry (no frame jump changes locals)
        // Wait: all 4 are in the same method scope with identical local vars! Find the FrameNode right before the 1st FACING check!
        FrameNode refFrame = null;
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.type == Opcodes.F_NEW && fn.local != null && fn.local.size() >= 14) {
                refFrame = fn;
                break;
            }
        }
        if (refFrame == null) {
            // Find any F_NEW frame with largest local list
            for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.type == Opcodes.F_NEW && fn.local != null) {
                    if (refFrame == null || fn.local.size() > refFrame.local.size()) refFrame = fn;
                }
            }
        }
        if (refFrame == null) throw new IllegalStateException("No reference F_NEW frame in HugeLilyPadBlock.updateShape");
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                AbstractInsnNode after = nextRealOrLabel(ji.label);
                if (after != null && after.getOpcode() == Opcodes.ICONST_0) {
                    us.instructions.insert(ji.label, fNew(refFrame.local.toArray(), new Object[0]));
                }
            }
        }

        // 25c. Override isValidBonemealTarget -> return false
        String bmDesc = "(L" + LEVEL_READER + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";Lnet/minecraft/world/level/block/BonemealSource;)Z";
        if (!hasMethod(cn, "isValidBonemealTarget", bmDesc)) {
            MethodNode bm = new MethodNode(Opcodes.ACC_PUBLIC, "isValidBonemealTarget", bmDesc, null, null);
            bm.instructions.add(new InsnNode(Opcodes.ICONST_0));
            bm.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(bm);
        }

        addMarker(cn);
        return emitVerified(cn);
    }

    // 26. AlgalEndStoneBlock: in performBonemeal, place `optional` (ENDERPHYTE_BONEMEAL) directly like NullBlock
    static byte[] patchAlgalEndStone(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) {
            MethodNode chk = findMethodByName(cn, "performBonemeal");
            boolean bad = false;
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_STATE)
                    && mi.name.equals("is") && mi.desc.equals("(L" + BLOCK + ";)Z")) {
                    bad = true;
                }
            }
            if (!bad) return null;
            if (checkOnly) return new byte[0];
            for (AbstractInsnNode n = chk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_STATE)
                    && mi.name.equals("is") && mi.desc.equals("(L" + BLOCK + ";)Z")) {
                    mi.desc = "(Ljava/lang/Object;)Z";
                }
            }
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "performBonemeal");
        // Verify original calls getBoneMealFeatures
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getBoneMealFeatures")) {
                found = true;
                break;
            }
        }
        if (!found) throw new IllegalStateException("Expected getBoneMealFeatures in AlgalEndStoneBlock.performBonemeal");

        // Replace method body cleanly mirroring NullBlock.performBonemeal with BOPEndPlacements.ENDERPHYTE_BONEMEAL
        // Params: (ServerLevel=1, RandomSource=2, BlockPos=3, BlockState=4, BonemealSource=5)V
        InsnList insns = new InsnList();
        String PLACED_FEATURE = "net/minecraft/world/level/levelgen/placement/PlacedFeature";
        String HOLDER = "net/minecraft/core/Holder";
        String OPT = "java/util/Optional";
        String REG = "net/minecraft/core/registries/Registries";
        String RES_KEY = "net/minecraft/resources/ResourceKey";
        String RANDOM = "net/minecraft/util/RandomSource";
        String SERVER_CHUNK = "net/minecraft/server/level/ServerChunkCache";
        String CHUNK_GEN = "net/minecraft/world/level/chunk/ChunkGenerator";

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "above", "()L" + BLOCK_POS + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6)); // blockpos

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "registryAccess",
            "()Lnet/minecraft/core/RegistryAccess;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, REG, "PLACED_FEATURE", "L" + RES_KEY + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow",
            "(L" + RES_KEY + ";)Lnet/minecraft/core/Registry;", true));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "biomesoplenty/worldgen/placement/BOPEndPlacements",
            "ENDERPHYTE_BONEMEAL", "L" + RES_KEY + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "get",
            "(L" + RES_KEY + ";)L" + OPT + ";", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7)); // optional

        LabelNode lOuter = new LabelNode();
        LabelNode lOuterEnd = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lInnerEnd = new LabelNode();
        LabelNode lContinueOuter = new LabelNode();
        LabelNode lSkipPlace = new LabelNode();
        LabelNode lNextIter = new LabelNode();

        Object[] outerLocals = new Object[]{
            cn.name, SERVER_LEVEL, RANDOM, BLOCK_POS, BLOCK_STATE,
            "net/minecraft/world/level/block/BonemealSource", BLOCK_POS, OPT, Opcodes.INTEGER
        };
        Object[] innerLocals = new Object[]{
            cn.name, SERVER_LEVEL, RANDOM, BLOCK_POS, BLOCK_STATE,
            "net/minecraft/world/level/block/BonemealSource", BLOCK_POS, OPT, Opcodes.INTEGER,
            BLOCK_POS, Opcodes.INTEGER
        };

        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 8)); // i
        insns.add(lOuter);
        insns.add(fNew(outerLocals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 8));
        insns.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9)); // blockpos1
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 10)); // j

        insns.add(lInner);
        insns.add(fNew(innerLocals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 8));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        insns.add(new InsnNode(Opcodes.IDIV));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM, "nextInt", "(I)I", true));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM, "nextInt", "(I)I", true));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM, "nextInt", "(I)I", true));
        insns.add(new InsnNode(Opcodes.IMUL));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new InsnNode(Opcodes.IDIV));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM, "nextInt", "(I)I", true));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "offset", "(III)L" + BLOCK_POS + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "below", "()L" + BLOCK_POS + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState",
            "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNextIter));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState",
            "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isCollisionShapeFullBlock",
            "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lNextIter));

        insns.add(new IincInsnNode(10, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lInner));

        insns.add(lInnerEnd);
        insns.add(fNew(innerLocals, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState",
            "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNextIter));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RANDOM, "nextInt", "(I)I", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lNextIter));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNextIter));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, PLACED_FEATURE));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunkSource",
            "()L" + SERVER_CHUNK + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_CHUNK, "getGenerator",
            "()L" + CHUNK_GEN + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACED_FEATURE, "place",
            "(L" + WGL + ";L" + CHUNK_GEN + ";L" + RANDOM + ";L" + BLOCK_POS + ";)Z", false));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lNextIter);
        insns.add(fNew(innerLocals, new Object[0]));
        insns.add(new IincInsnNode(8, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

        insns.add(lOuterEnd);
        insns.add(fNew(outerLocals, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));

        m.instructions = insns;
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = null;
        m.maxLocals = 11;
        addMarker(cn);
        return emitVerified(cn);
    }

    static void prependServerSideGuard(ClassNode cn, MethodNode m, int levelSlot) {
        LabelNode lContinue = new LabelNode();
        List<Object> locals = new ArrayList<>();
        if ((m.access & Opcodes.ACC_STATIC) == 0) locals.add(cn.name);
        for (Type t : Type.getArgumentTypes(m.desc)) {
            locals.add(switch (t.getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
                case Type.FLOAT -> Opcodes.FLOAT;
                case Type.LONG -> Opcodes.LONG;
                case Type.DOUBLE -> Opcodes.DOUBLE;
                default -> t.getInternalName();
            });
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, levelSlot));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lContinue);
        guard.add(fNew(locals.toArray(), new Object[0]));
        m.instructions.insert(guard);
    }

    // 27. SpiderEggBlock: guard onProjectileHit, fallOn, spawnSpider with !level.isClientSide()
    static byte[] patchSpiderEgg(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        prependServerSideGuard(cn, findMethodByName(cn, "onProjectileHit"), 1);
        prependServerSideGuard(cn, findMethodByName(cn, "fallOn"), 1);
        prependServerSideGuard(cn, findMethodByName(cn, "spawnSpider"), 1);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 28. PusBubbleBlock: guard onProjectileHit, entityInside; spawnParticles uses ServerLevel.sendParticles on server
    static byte[] patchPusBubble(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        prependServerSideGuard(cn, findMethodByName(cn, "onProjectileHit"), 1);
        prependServerSideGuard(cn, findMethodByName(cn, "entityInside"), 2);

        MethodNode sp = findMethodByName(cn, "spawnParticles");
        // static void spawnParticles(Level level=0, BlockPos pos=1)
        LabelNode lClient = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lClient));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, "biomesoplenty/init/ModParticles",
            "PUS", "Lnet/minecraft/core/particles/SimpleParticleType;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        pre.add(new InsnNode(Opcodes.I2D));
        pre.add(new LdcInsnNode(Double.valueOf(0.5)));
        pre.add(new InsnNode(Opcodes.DADD));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        pre.add(new InsnNode(Opcodes.I2D));
        pre.add(new LdcInsnNode(Double.valueOf(0.25)));
        pre.add(new InsnNode(Opcodes.DADD));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        pre.add(new InsnNode(Opcodes.I2D));
        pre.add(new LdcInsnNode(Double.valueOf(0.5)));
        pre.add(new InsnNode(Opcodes.DADD));
        pre.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        pre.add(new LdcInsnNode(Double.valueOf(0.06)));
        pre.add(new InsnNode(Opcodes.DCONST_0));
        pre.add(new LdcInsnNode(Double.valueOf(0.06)));
        pre.add(new InsnNode(Opcodes.DCONST_0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "sendParticles",
            "(Lnet/minecraft/core/particles/ParticleOptions;DDDIDDDD)I", false));
        pre.add(new InsnNode(Opcodes.POP));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lClient);
        pre.add(fNew(new Object[]{LEVEL, BLOCK_POS}, new Object[0]));
        sp.instructions.insert(pre);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 29. DoubleWaterPlantBlock: blockpos.getY() < 255 -> blockpos.getY() < context.getLevel().getMaxY() - 1
    static byte[] patchDoubleWaterPlant(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "getStateForPlacement");
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (is255(n)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/item/context/BlockPlaceContext", "getLevel", "()L" + LEVEL + ";", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getMaxY", "()I", false));
                rep.add(new InsnNode(Opcodes.ICONST_1));
                rep.add(new InsnNode(Opcodes.ISUB));
                m.instructions.insertBefore(n, rep);
                m.instructions.remove(n);
                fixed++;
            }
            n = nxt;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 hardcoded 255 in DoubleWaterPlantBlock, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 30. ModConfig: fallback to new TreeMap<>(defaultBiomeToggles) if JsonUtil.getOrCreateConfigFile returns null
    static byte[] patchModConfig(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$S18_PATCHED")) return null;
        if (checkOnly) return new byte[0];

        MethodNode m = findMethodByName(cn, "getBiomeToggles");
        FieldInsnNode put = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                && fi.owner.equals(cn.name) && fi.name.equals("biomeToggles")) {
                put = fi;
                break;
            }
        }
        if (put == null) throw new IllegalStateException("Missing PUTSTATIC biomeToggles in ModConfig.getBiomeToggles");
        LabelNode lNotNull = new LabelNode();
        InsnList fb = new InsnList();
        fb.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "biomeToggles", "Ljava/util/Map;"));
        fb.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        fb.add(new TypeInsnNode(Opcodes.NEW, "java/util/TreeMap"));
        fb.add(new InsnNode(Opcodes.DUP));
        fb.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "defaultBiomeToggles", "Ljava/util/TreeMap;"));
        fb.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/TreeMap", "<init>", "(Ljava/util/Map;)V", false));
        fb.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "biomeToggles", "Ljava/util/Map;"));
        fb.add(lNotNull);
        fb.add(fNew(new Object[0], new Object[0]));
        m.instructions.insert(put, fb);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 31. SereneSeasonsNeoForge: register LevelEvent.Unload listener on NeoForge.EVENT_BUS
    static byte[] patchSereneSeasonsNeoForge(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$onLevelUnload", "(Lnet/neoforged/neoforge/event/level/LevelEvent$Unload;)V")) return null;
        if (checkOnly) return new byte[0];

        String UNLOAD = "net/neoforged/neoforge/event/level/LevelEvent$Unload";
        MethodNode handler = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$onLevelUnload", "(L" + UNLOAD + ";)V", null, null);
        handler.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        handler.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UNLOAD, "getLevel", "()L" + LEVEL_ACCESSOR + ";", false));
        handler.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        handler.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonHandler",
            "lastDayTimes", "Ljava/util/HashMap;"));
        handler.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        handler.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        handler.instructions.add(new InsnNode(Opcodes.POP));
        handler.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonHandler",
            "updateTicks", "Ljava/util/HashMap;"));
        handler.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        handler.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        handler.instructions.add(new InsnNode(Opcodes.POP));
        handler.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(handler);

        MethodNode ctor = findMethodByName(cn, "<init>");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) ret = n;
        }
        if (ret == null) throw new IllegalStateException("No RETURN in SereneSeasonsNeoForge.<init>");
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false);
        Handle target = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$onLevelUnload", "(L" + UNLOAD + ";)V", false);
        InsnList reg = new InsnList();
        reg.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/common/NeoForge",
            "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
        reg.add(new LdcInsnNode(Type.getType("L" + UNLOAD + ";")));
        reg.add(new InvokeDynamicInsnNode(
            "accept", "()Ljava/util/function/Consumer;", bsm,
            Type.getType("(Ljava/lang/Object;)V"),
            target,
            Type.getType("(L" + UNLOAD + ";)V")));
        reg.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus",
            "addListener", "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
        ctor.instructions.insertBefore(ret, reg);
        return emitVerified(cn);
    }

    // 32. RegionUtils: Maps.newHashMap() -> new ConcurrentHashMap<>()
    static byte[] patchRegionUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals("java/util/concurrent/ConcurrentHashMap")) return null;
        }
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals("com/google/common/collect/Maps") && mi.name.equals("newHashMap")
                && mi.desc.equals("()Ljava/util/HashMap;")) {
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
                clinit.instructions.insertBefore(n, rep);
                clinit.instructions.remove(n);
                fixed++;
                break;
            }
            n = nxt;
        }
        if (fixed != 1) throw new IllegalStateException("Expected Maps.newHashMap() in RegionUtils.<clinit>, got " + fixed);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int pending = 0;
        int patched = 0;
        int already = 0;

        Object[][] tasks = new Object[][]{
            {"biomesoplenty/neoforge/client/FluidClientHandler.class", (java.util.function.Function<byte[], byte[]>) b -> patchFluidClientHandler(b, checkOnly)},
            {"biomesoplenty/client/renderer/AnomalyRenderer.class", (java.util.function.Function<byte[], byte[]>) b -> patchAnomalyRenderer(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/misc/FleshTendonFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchFleshTendon(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/misc/EndscraperFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchEndscraper(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/misc/StringyCobwebFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchStringyCobweb(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/misc/CragMossFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchCragMoss(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/misc/SmallFumaroleFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchSmallFumarole(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/misc/NetherVinesFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchVineFeature(b, checkOnly, "NetherVinesFeature")},
            {"biomesoplenty/worldgen/feature/misc/RainforestCliffsVinesFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchVineFeature(b, checkOnly, "RainforestCliffsVinesFeature")},
            {"biomesoplenty/worldgen/feature/misc/DripstoneSplatterFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchDripstoneSplatter(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/tree/BayouTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, true, false)},
            {"biomesoplenty/worldgen/feature/tree/CypressTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, false, false)},
            {"biomesoplenty/worldgen/feature/tree/EmpyrealTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, false, true)},
            {"biomesoplenty/worldgen/feature/tree/PalmTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, false, false)},
            {"biomesoplenty/worldgen/feature/tree/RedwoodTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, true, false)},
            {"biomesoplenty/worldgen/feature/tree/TaigaTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, true, false)},
            {"biomesoplenty/worldgen/feature/tree/UmbranTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTree(b, checkOnly, true, false)},
            {"biomesoplenty/worldgen/feature/tree/TwigletTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchTwigletTree(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/tree/BOPTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchBopTreeFeature(b, checkOnly)},
            {"biomesoplenty/worldgen/feature/tree/BasicTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchHangingLoopStart1(b, checkOnly, "doPlace")},
            {"biomesoplenty/worldgen/feature/tree/BigTreeFeature.class", (java.util.function.Function<byte[], byte[]>) b -> patchHangingLoopStart1(b, checkOnly, "crossSection")},
            {"biomesoplenty/init/ModTags$Fluids.class", (java.util.function.Function<byte[], byte[]>) b -> patchModTagsFluids(b, checkOnly)},
            {"biomesoplenty/init/ModTags$Blocks.class", (java.util.function.Function<byte[], byte[]>) b -> patchModTagsBlocks(b, checkOnly)},
            {"biomesoplenty/particle/DripParticleBOP$BloodFallProvider.class", (java.util.function.Function<byte[], byte[]>) b -> patchBloodFallProvider(b, checkOnly)},
            {"biomesoplenty/block/HugeLilyPadBlock.class", (java.util.function.Function<byte[], byte[]>) b -> patchHugeLilyPad(b, checkOnly)},
            {"biomesoplenty/block/AlgalEndStoneBlock.class", (java.util.function.Function<byte[], byte[]>) b -> patchAlgalEndStone(b, checkOnly)},
            {"biomesoplenty/block/SpiderEggBlock.class", (java.util.function.Function<byte[], byte[]>) b -> patchSpiderEgg(b, checkOnly)},
            {"biomesoplenty/block/PusBubbleBlock.class", (java.util.function.Function<byte[], byte[]>) b -> patchPusBubble(b, checkOnly)},
            {"biomesoplenty/block/DoubleWaterPlantBlock.class", (java.util.function.Function<byte[], byte[]>) b -> patchDoubleWaterPlant(b, checkOnly)},
            {"biomesoplenty/init/ModConfig.class", (java.util.function.Function<byte[], byte[]>) b -> patchModConfig(b, checkOnly)},
            {"sereneseasons/neoforge/core/SereneSeasonsNeoForge.class", (java.util.function.Function<byte[], byte[]>) b -> patchSereneSeasonsNeoForge(b, checkOnly)},
            {"terrablender/worldgen/RegionUtils.class", (java.util.function.Function<byte[], byte[]>) b -> patchRegionUtils(b, checkOnly)},
        };

        for (Object[] t : tasks) {
            String rel = (String) t[0];
            @SuppressWarnings("unchecked")
            java.util.function.Function<byte[], byte[]> fn = (java.util.function.Function<byte[], byte[]>) t[1];
            byte[] in = Files.readAllBytes(inDir.resolve(rel));
            byte[] out = fn.apply(in);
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
public class VerifyS18GlitchCore {
    public static void main(String[] args) throws Exception {
        int ok = 0, fail = 0;
        ClassLoader cl = VerifyS18GlitchCore.class.getClassLoader();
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


def _check_or_patch_en_us(raw: bytes, check_only: bool) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    missing = {k: v for k, v in EN_US_ADDITIONS.items() if data.get(k) != v}
    if not missing:
        return None
    if check_only:
        return b""
    out: dict[str, str] = {}
    inserted = False
    for k, v in data.items():
        out[k] = v
        if k == "block.biomesoplenty.liquid_null" and not inserted:
            for mk, mv in EN_US_ADDITIONS.items():
                out[mk] = mv
            inserted = True
    if not inserted:
        out.update(EN_US_ADDITIONS)
    return (json.dumps(out, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _check_or_patch_wt_common(raw: bytes, check_only: bool) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    values = list(data.get("values", []))
    present = set(values)
    missing = [t for t in WT_MISSING_TRADES if t not in present]
    if not missing:
        return None
    if check_only:
        return b""
    values.extend(missing)
    data["values"] = values
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _compile_helper(work: Path) -> tuple[Path, str]:
    asm_jars = find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work / "PatchS18GlitchCore.java"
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
    with tempfile.TemporaryDirectory(prefix="s18_gc_") as td:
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
            [java, "-cp", cp, "PatchS18GlitchCore", mode, str(in_dir), str(out_dir)],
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
    pending_json = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        if _check_or_patch_en_us(zf.read(EN_US_ENTRY), True) is not None:
            pending_json.append(EN_US_ENTRY)
        if _check_or_patch_wt_common(zf.read(WT_COMMON_ENTRY), True) is not None:
            pending_json.append(WT_COMMON_ENTRY)
    for pj in pending_json:
        print(f"PENDING: {pj}")
    res = _run_java_patcher(jar_path, "check")
    if pending_json or "__PENDING__" in res:
        return 1
    print("CHECK_OK: all 32 classes + 2 JSONs patched")
    return 0


def apply_jar(jar_path: Path) -> int:
    replacements = _run_java_patcher(jar_path, "apply")
    with zipfile.ZipFile(jar_path, "r") as zf:
        en_out = _check_or_patch_en_us(zf.read(EN_US_ENTRY), False)
        if en_out is not None:
            replacements[EN_US_ENTRY] = en_out
        wt_out = _check_or_patch_wt_common(zf.read(WT_COMMON_ENTRY), False)
        if wt_out is not None:
            replacements[WT_COMMON_ENTRY] = wt_out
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
    with tempfile.TemporaryDirectory(prefix="s18_gc_ver_") as td:
        work = Path(td)
        vsrc = work / "VerifyS18GlitchCore.java"
        vsrc.write_text(VERIFY_JAVA, encoding="utf-8")
        javac = find_java_tool("javac")
        java = find_java_tool("java")
        r1 = subprocess.run([javac, "-d", str(work), str(vsrc)], capture_output=True, text=True)
        if r1.returncode != 0:
            raise RuntimeError(f"javac verify failed:\n{r1.stderr}")
        full_cp = os.pathsep.join([str(work)] + cp_entries)
        argfile = work / "cp.args"
        argfile.write_text(f"-cp\n{full_cp.replace(chr(92), '/')}\n", encoding="utf-8")
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        r2 = subprocess.run([java, "-Xverify:all", f"@{argfile}", "VerifyS18GlitchCore"] + cls_names, capture_output=True, text=True)
        print(r2.stdout.strip())
        if r2.stderr.strip():
            print(r2.stderr.strip(), file=sys.stderr)
        return r2.returncode == 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s18_gc_st_") as td:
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
