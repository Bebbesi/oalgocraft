#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lossless asset optimizer for Slice 10 QoL/misc suites
plus PacketFixer & SkinRestorer (MC 26.4 / NeoForge 26.4.0.32-beta).

Implements verified Phase A specs (opt-jar-c-10.md + opt-prof-4.md):
  1. QoL-Bundle-26.4.jar (FallingTree):
     - LeafBreakingListener.onNeighborNotifyEvent: early-out on !isLeavesBreaking() or !state.isAir()
       before allocating wrappers; replace EnumSet.stream().map().collect(toSet()) with direct loop.
     - LeafBreakingHandler.{onServerTick,onBlockUpdate}: check hasChunk(x >> 4, z >> 4) BEFORE
       calling getBlockState, removing backwards getChunk(pos) -> hasChunk forced chunk lookups.
  2. Supplementaries-Suite-26.4.jar (Spelunkery):
     - BlockStripeFeature.place: hoist 3x FastNoiseLite to static final fields + Vector3 to
       ThreadLocal; replace per-block new Random(seed).nextFloat() (~30k-60k allocs/chunk) with
       bit-exact LCG oalgo$seedFloat(J)F; cache biome test per 4x4x4 cell in ThreadLocal<int[]>.
  3. LetsDo-Suite-26.4.jar:
     - Farm & Charm {CatEatFromBowlGoal,DogEatFromBowlGoal,BegAtBowlGoal}.canUse: replace 9,801-block
       betweenClosed scan with loaded-chunk LevelChunk.getBlockEntities() iteration (Cat/Dog cooldown
       20t -> 60t).
     - BloomingNature FallingLeaves.tick: reuse static MutableBlockPos fields and scale SAMPLES
       500 -> 200 with exact compensated BASE_CHANCE 0.2f -> 0.5f (same expected spawn rate, 2.5x
       fewer ClientLevel.getBlockState calls).
     - Deduplicate 10 exact-SHA .ogg groups by remapping sounds.json to one canonical path.
  4. Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
     - InfinityClockHandler.onServerTick: eliminate dead new HashMap() alloc per block/tick inside
       displayEntities.getOrDefault; drop e.printStackTrace() in bonemeal catch; throttle
       addAccelerationParticles (5t -> 10t, loop 10 -> 4).
  5. Nourished-Suite-26.4.jar:
     - MarieTooltipHelper.oalgo$hasTooltipLines: lightweight boolean check (no Component/Map allocs).
     - ClientEvents.onItemTooltip: cache itemKey.toString() once and short-circuit before building
       full tooltip Component lists when SHOW_TOOLTIP_DETAILS (Shift) is not held.
  6. Compass-Suite-26.4.jar:
     - BiomeUtils.parseXpLevelOverridesConfig: cache parsed map keyed by config list snapshot and
       replace String.split(",") with indexOf(',').
     - BiomeUtils.getGeneratingDimensionsForAllowedBiomes: single-pass O(D+B) map over all levels.
     - BiomeUtils.getIdForBiome: single registry + resource-key lookup.
  7. VisualsQoL-Shared-Suite-26.4.jar (SkinRestorer):
     - PlayerUtils.refreshPlayer: defer ClientboundSetPassengersPacket sends by 150ms onto server
       thread (after ClientboundRespawnPacket bundle + entity spawn order) with liveness guards,
       eliminating 'Received passengers for unknown entity'.
  8. PerfUtils-Suite-26.4.jar (PacketFixer):
     - dev.tonimatas.packetfixer.util.Config: default allSizesUnlimited=false and cap both <clinit>
       defaults and allSizesUnlimited getter branches to bounded modded limits (16M NBT/packet/
       chunkPacketData, 32M decoderSize, 256K stringSize, varInt21=4).
  9. Fzzy-Effects-Suite-26.4.jar (Wave-2 Spark profile sHkhBqqsyk):
     - ValidatedCondition$ConditionSupplierImpl.get: drop redundant Kotlin null check and cache
       non-null Boolean result in volatile field with 100ms TTL (cuts per-block animateTick calls).
     - ModBlockTickers + ClientLevelMixin.animateTick: replace HashMap.forEach + capturing
       BiConsumer lambda over REGISTERED_SPECIAL with atomic volatile flat-pair dispatch
       oalgo$dispatchSpecial; replace ClientLevel.getFluidState(pos) with state.getFluidState().
     - GeyserManager.tick: replace per-block RandomSource.create(seed) allocation with bit-exact
       inline LegacyRandomSource LCG double probe; allocate RandomSource only on rare hit.
     - BaseWaterfallParticle.tick + WaterfallCloud.tick: short-circuit removed/onGround before
       pos.set, throttle getFluidState to every 4 ticks ((age & 3) == 0), skip setSpriteFromAge
       when removed.
  10. Lossless PNG metadata chunk stripping across 15 unsigned slice-10 jars (keeps IHDR/PLTE/IDAT/
     IEND/tRNS/acTL/fcTL/fdAT/sRGB/gAMA; keeps entry only when DEFLATE size shrinks; verifies exact
     IDAT payload equality). Also drops proven-unreferenced duplicate icon hapi.png in KotlinAddons.

Rules: ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS ONLY, CheckClassAdapter + BasicVerifier.

Usage:
  py -3.14 port/tools/patch_opt_qol_misc_26_4.py --check [--mods <dir>] [<mods_dir_or_jar>...]
  py -3.14 port/tools/patch_opt_qol_misc_26_4.py --apply [--mods <dir>] [<mods_dir_or_jar>...]
Exit code: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

# Exact ASM target classes per jar.
ASM_SPEC: dict[str, list[tuple[str, str]]] = {
    "QoL-Bundle-26.4.jar": [
        ("ft_listener", "fr/rakambda/fallingtree/forge/event/LeafBreakingListener.class"),
        ("ft_handler", "fr/rakambda/fallingtree/common/leaf/LeafBreakingHandler.class"),
    ],
    "Supplementaries-Suite-26.4.jar": [
        ("spel_stripe", "com/ordana/spelunkery/worldgen/features/BlockStripeFeature.class"),
    ],
    "LetsDo-Suite-26.4.jar": [
        ("ld_cat_goal", "net/satisfy/farm_and_charm/core/entity/ai/CatEatFromBowlGoal.class"),
        ("ld_dog_goal", "net/satisfy/farm_and_charm/core/entity/ai/DogEatFromBowlGoal.class"),
        ("ld_beg_goal", "net/satisfy/farm_and_charm/core/entity/ai/BegAtBowlGoal.class"),
        ("ld_leaves", "net/satisfy/bloomingnature/client/FallingLeaves.class"),
        ("ld_living_renderer", "net/satisfy/farm_and_charm/core/mixin/LivingEntityRendererMixin.class"),
    ],
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar": [
        ("ava_clock", "committee/nova/mods/avaritia/init/handler/InfinityClockHandler.class"),
    ],
    "Nourished-Suite-26.4.jar": [
        ("nour_helper", "dev/marie/framework/tooltips/MarieTooltipHelper.class"),
        ("nour_client", "dev/maire/nourished/client/ClientEvents.class"),
    ],
    "Compass-Suite-26.4.jar": [
        ("comp_biome", "com/chaosthedude/naturescompass/util/BiomeUtils.class"),
    ],
    "VisualsQoL-Shared-Suite-26.4.jar": [
        ("sr_player", "net/lionarius/skinrestorer/util/PlayerUtils.class"),
    ],
    "PerfUtils-Suite-26.4.jar": [
        ("pf_config", "dev/tonimatas/packetfixer/util/Config.class"),
    ],
    "Fzzy-Effects-Suite-26.4.jar": [
        ("fz_cond_sup", "me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedCondition$ConditionSupplierImpl.class"),
        ("se_block_tickers", "einstein/subtle_effects/init/ModBlockTickers.class"),
        ("se_client_level", "einstein/subtle_effects/mixin/client/ClientLevelMixin.class"),
        ("se_geyser", "einstein/subtle_effects/ticking/GeyserManager.class"),
        ("se_base_waterfall", "einstein/subtle_effects/particle/BaseWaterfallParticle.class"),
        ("se_waterfall_cloud", "einstein/subtle_effects/particle/WaterfallCloud.class"),
    ],
}

# 15 unsigned slice-10 jars eligible for lossless PNG metadata stripping.
PNG_META_JARS: frozenset[str] = frozenset({
    "LetsDo-Suite-26.4.jar",
    "Supplementaries-Suite-26.4.jar",
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
    "Balm-Suite-26.4.jar",
    "QoL-Bundle-26.4.jar",
    "FarmersDelight-Suite-26.4.jar",
    "Compass-Suite-26.4.jar",
    "lootr-neoforge-26.4-1.26.43.126.jar",
    "Fuzs-Suite-26.4.jar",
    "cluttered-26.4.jar",
    "Ecologics-NeoFab-26.4-2.8.1.jar",
    "KotlinAddons-Suite-26.4.jar",
    "SharedLibs-Suite-26.4.jar",
    "open-parties-and-claims-neoforge-26.4-0.34.1.jar",
    "JustHammers-Suite-26.4.jar",
})

KEEP_PNG_CHUNKS: frozenset[bytes] = frozenset({
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS",
    b"acTL", b"fcTL", b"fdAT", b"sRGB", b"gAMA",
})

OGG_DEDUP_JARS: frozenset[str] = frozenset({"LetsDo-Suite-26.4.jar"})
DROP_DUP_PNG_CANDIDATES: dict[str, tuple[str, str]] = {
    # jar -> (duplicate_to_drop_if_unreferenced, canonical_that_must_exist_with_same_sha)
    "KotlinAddons-Suite-26.4.jar": ("hapi.png", "assets/hapi/icon.png"),
}

ALL_TARGET_JARS: tuple[str, ...] = tuple(sorted(set(ASM_SPEC) | PNG_META_JARS | OGG_DEDUP_JARS | set(DROP_DUP_PNG_CANDIDATES)))


JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptQolMisc {
    static final int ASM = Opcodes.ASM9;

    static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
        + "Ljava/lang/invoke/CallSite;",
        false
    );

    static boolean isMeta(AbstractInsnNode n) {
        return n.getType() == AbstractInsnNode.LABEL
            || n.getType() == AbstractInsnNode.LINE
            || n.getType() == AbstractInsnNode.FRAME;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getNext();
            if (n != null && !isMeta(n)) return n;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getPrevious();
            if (n != null && !isMeta(n)) return n;
        }
        return null;
    }

    static ClassNode readClass(Path p) throws Exception {
        ClassNode cn = new ClassNode(ASM);
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    static void ensureField(ClassNode cn, int access, String name, String desc, String sig) {
        if (!hasField(cn, name, desc)) {
            cn.fields.add(new FieldNode(access, name, desc, sig, null));
        }
    }

    static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);

        ClassNode v = new ClassNode(ASM);
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : v.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(v.name, m);
        }
        return out;
    }

    static void patchIntPush(MethodNode m, int from, int to) {
        // Not used blindly; only targeted sites call helper below.
    }

    // =========================================================================
    // 1. FallingTree: LeafBreakingListener
    // =========================================================================
    static boolean patchFtListener(ClassNode cn) {
        String hName = "oalgo$toCompatSet";
        String hDesc = "(Lfr/rakambda/fallingtree/common/FallingTreeCommon;Ljava/util/EnumSet;)Ljava/util/Set;";
        if (hasMethod(cn, hName, hDesc)) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
        InsnList hi = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/EnumSet", "size", "()I", false));
        hi.add(new InsnNode(Opcodes.ICONST_2));
        hi.add(new InsnNode(Opcodes.IMUL));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(I)V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/EnumSet", "iterator", "()Ljava/util/Iterator;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(lLoop);
        hi.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"fr/rakambda/fallingtree/common/FallingTreeCommon", "java/util/EnumSet", "java/util/HashSet", "java/util/Iterator"},
            0, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Enum"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "fr/rakambda/fallingtree/common/FallingTreeCommon",
            "asDirectionCompat", "(Ljava/lang/Enum;)Lfr/rakambda/fallingtree/common/wrapper/DirectionCompat;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hi.add(lDone);
        hi.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"fr/rakambda/fallingtree/common/FallingTreeCommon", "java/util/EnumSet", "java/util/HashSet", "java/util/Iterator"},
            0, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        MethodNode m = reqMethod(cn, "onNeighborNotifyEvent",
            "(Lnet/minecraftforge/event/level/BlockEvent$NeighborNotifyEvent;)V");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraftforge/event/level/BlockEvent$NeighborNotifyEvent",
            "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // Fast-path 1: config check before allocating any wrappers.
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mod", "Lfr/rakambda/fallingtree/common/FallingTreeCommon;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "fr/rakambda/fallingtree/common/FallingTreeCommon",
            "getConfiguration", "()Lfr/rakambda/fallingtree/common/config/IConfiguration;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "fr/rakambda/fallingtree/common/config/IConfiguration",
            "getTrees", "()Lfr/rakambda/fallingtree/common/config/ITreeConfiguration;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "fr/rakambda/fallingtree/common/config/ITreeConfiguration",
            "isLeavesBreaking", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // Fast-path 2: only air block updates can break adjacent leaves.
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraftforge/event/level/BlockEvent$NeighborNotifyEvent",
            "getState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mod", "Lfr/rakambda/fallingtree/common/FallingTreeCommon;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "fr/rakambda/fallingtree/common/FallingTreeCommon",
            "getLeafBreakingHandler", "()Lfr/rakambda/fallingtree/common/leaf/LeafBreakingHandler;", false));

        il.add(new TypeInsnNode(Opcodes.NEW, "fr/rakambda/fallingtree/forge/common/wrapper/ServerLevelWrapper"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "fr/rakambda/fallingtree/forge/common/wrapper/ServerLevelWrapper",
            "<init>", "(Lnet/minecraft/server/level/ServerLevel;)V", false));

        il.add(new TypeInsnNode(Opcodes.NEW, "fr/rakambda/fallingtree/forge/common/wrapper/BlockPosWrapper"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraftforge/event/level/BlockEvent$NeighborNotifyEvent",
            "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "fr/rakambda/fallingtree/forge/common/wrapper/BlockPosWrapper",
            "<init>", "(Lnet/minecraft/core/BlockPos;)V", false));

        il.add(new TypeInsnNode(Opcodes.NEW, "fr/rakambda/fallingtree/forge/common/wrapper/BlockStateWrapper"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "fr/rakambda/fallingtree/forge/common/wrapper/BlockStateWrapper",
            "<init>", "(Lnet/minecraft/world/level/block/state/BlockState;)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mod", "Lfr/rakambda/fallingtree/common/FallingTreeCommon;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraftforge/event/level/BlockEvent$NeighborNotifyEvent",
            "getNotifiedSides", "()Ljava/util/EnumSet;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "fr/rakambda/fallingtree/common/leaf/LeafBreakingHandler",
            "onBlockUpdate",
            "(Lfr/rakambda/fallingtree/common/wrapper/IServerLevel;Lfr/rakambda/fallingtree/common/wrapper/IBlockPos;"
            + "Lfr/rakambda/fallingtree/common/wrapper/IBlockState;Ljava/util/Set;)V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{cn.name, "net/minecraftforge/event/level/BlockEvent$NeighborNotifyEvent", "net/minecraft/world/level/LevelAccessor"},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // =========================================================================
    // 2. FallingTree: LeafBreakingHandler (hasChunk before getChunk)
    // =========================================================================
    static boolean patchFtHandler(ClassNode cn) {
        String hName = "oalgo$hasChunkAt";
        String hDesc = "(Lfr/rakambda/fallingtree/common/wrapper/IServerLevel;Lfr/rakambda/fallingtree/common/wrapper/IBlockPos;)Z";
        if (hasMethod(cn, hName, hDesc)) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "fr/rakambda/fallingtree/common/wrapper/IBlockPos", "getX", "()I", true));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new InsnNode(Opcodes.ISHR));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "fr/rakambda/fallingtree/common/wrapper/IBlockPos", "getZ", "()I", true));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new InsnNode(Opcodes.ISHR));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "fr/rakambda/fallingtree/common/wrapper/IServerLevel", "hasChunk", "(II)Z", true));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        int replaced = 0;
        for (String targetName : new String[]{"onServerTick", "onBlockUpdate"}) {
            MethodNode m = null;
            for (MethodNode cand : cn.methods) {
                if (cand.name.equals(targetName)) { m = cand; break; }
            }
            if (m == null) throw new IllegalStateException("Missing LeafBreakingHandler." + targetName);

            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof MethodInsnNode mi)
                    || !mi.owner.equals("fr/rakambda/fallingtree/common/wrapper/IServerLevel")
                    || !mi.name.equals("getChunk")) continue;

                // Walk backward to find matching ASTORE chunk <- getChunk <- pos <- level.
                AbstractInsnNode aStoreChunk = nextReal(mi);
                AbstractInsnNode aLoadChunk = nextReal(aStoreChunk);
                AbstractInsnNode getPos = nextReal(aLoadChunk);
                AbstractInsnNode aStoreCP = nextReal(getPos);
                AbstractInsnNode aLoadLvl = nextReal(aStoreCP);
                AbstractInsnNode aLoadCP1 = nextReal(aLoadLvl);
                AbstractInsnNode getX = nextReal(aLoadCP1);
                AbstractInsnNode aLoadCP2 = nextReal(getX);
                AbstractInsnNode getZ = nextReal(aLoadCP2);
                AbstractInsnNode hasChunk = nextReal(getZ);

                if (!(hasChunk instanceof MethodInsnNode hc) || !hc.name.equals("hasChunk")) {
                    throw new IllegalStateException("Unexpected getChunk..hasChunk sequence in " + targetName);
                }
                int chunkVar = ((VarInsnNode) aStoreChunk).var;
                int chunkPosVar = ((VarInsnNode) aStoreCP).var;
                // Keep downstream FrameNodes referencing chunk/chunkPos slots valid with zero allocations.
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new VarInsnNode(Opcodes.ASTORE, chunkVar));
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new VarInsnNode(Opcodes.ASTORE, chunkPosVar));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                m.instructions.insertBefore(mi, rep);
                AbstractInsnNode cur = mi;
                while (true) {
                    AbstractInsnNode nxt = cur.getNext();
                    boolean stop = (cur == hasChunk);
                    if (!isMeta(cur)) m.instructions.remove(cur);
                    if (stop) break;
                    cur = nxt;
                }
                replaced++;
                break;
            }
        }
        if (replaced != 2) throw new IllegalStateException("Expected 2 getChunk->hasChunk rewrites, got " + replaced);
        return true;
    }

    // =========================================================================
    // 3. Spelunkery: BlockStripeFeature (hoist FastNoiseLite, bit-exact LCG, 4x4x4 biome cache)
    // =========================================================================
    static boolean patchBlockStripe(ClassNode cn) {
        if (hasMethod(cn, "oalgo$seedFloat", "(J)F")) return false;

        final String FNL = "com/ordana/spelunkery/worldgen/feature_configs/util/FastNoiseLite";
        final String VEC3 = FNL + "$Vector3";
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "oalgo$noiseA", "L" + FNL + ";", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "oalgo$noiseB", "L" + FNL + ";", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "oalgo$warp", "L" + FNL + ";", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$vecTL", "Ljava/lang/ThreadLocal;", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$biomeTL", "Ljava/lang/ThreadLocal;", null);

        // Initialize ThreadLocals in <clinit>
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$vecTL", "Ljava/lang/ThreadLocal;"));
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$biomeTL", "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insert(ci);

        // oalgo$seedFloat(J)F -> bit-exact java.util.Random(seed).nextFloat()
        MethodNode mSeed = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$seedFloat", "(J)F", null, null);
        InsnList si = mSeed.instructions;
        si.add(new VarInsnNode(Opcodes.LLOAD, 0));
        si.add(new LdcInsnNode(0x5DEECE66DL));
        si.add(new InsnNode(Opcodes.LXOR));
        si.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
        si.add(new InsnNode(Opcodes.LAND));
        si.add(new LdcInsnNode(0x5DEECE66DL));
        si.add(new InsnNode(Opcodes.LMUL));
        si.add(new LdcInsnNode(0xBL));
        si.add(new InsnNode(Opcodes.LADD));
        si.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
        si.add(new InsnNode(Opcodes.LAND));
        si.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        si.add(new InsnNode(Opcodes.LUSHR));
        si.add(new InsnNode(Opcodes.L2I));
        si.add(new InsnNode(Opcodes.I2F));
        si.add(new LdcInsnNode(16777216.0f));
        si.add(new InsnNode(Opcodes.FDIV));
        si.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(mSeed);

        // Helper oalgo$getNoiseA()
        MethodNode mA = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getNoiseA", "()L" + FNL + ";", null, null);
        {
            InsnList il = mA.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$noiseA", "L" + FNL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new TypeInsnNode(Opcodes.NEW, FNL));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FNL, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$NoiseType", "Cellular", "L" + FNL + "$NoiseType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetNoiseType", "(L" + FNL + "$NoiseType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$CellularReturnType", "CellValue", "L" + FNL + "$CellularReturnType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetCellularReturnType", "(L" + FNL + "$CellularReturnType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$DomainWarpType", "OpenSimplex2", "L" + FNL + "$DomainWarpType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetDomainWarpType", "(L" + FNL + "$DomainWarpType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$RotationType3D", "ImproveXZPlanes", "L" + FNL + "$RotationType3D;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetRotationType3D", "(L" + FNL + "$RotationType3D;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode(0.01f));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetFrequency", "(F)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetFractalOctaves", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$noiseA", "L" + FNL + ";"));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FNL}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mA);

        // Helper oalgo$getNoiseB()
        MethodNode mB = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getNoiseB", "()L" + FNL + ";", null, null);
        {
            InsnList il = mB.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$noiseB", "L" + FNL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new TypeInsnNode(Opcodes.NEW, FNL));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FNL, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$NoiseType", "Cellular", "L" + FNL + "$NoiseType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetNoiseType", "(L" + FNL + "$NoiseType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$CellularReturnType", "Distance2Div", "L" + FNL + "$CellularReturnType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetCellularReturnType", "(L" + FNL + "$CellularReturnType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$DomainWarpType", "OpenSimplex2", "L" + FNL + "$DomainWarpType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetDomainWarpType", "(L" + FNL + "$DomainWarpType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$RotationType3D", "ImproveXZPlanes", "L" + FNL + "$RotationType3D;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetRotationType3D", "(L" + FNL + "$RotationType3D;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode(0.01f));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetFrequency", "(F)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetFractalOctaves", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$noiseB", "L" + FNL + ";"));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FNL}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mB);

        // Helper oalgo$getWarp()
        MethodNode mW = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getWarp", "()L" + FNL + ";", null, null);
        {
            InsnList il = mW.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$warp", "L" + FNL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new TypeInsnNode(Opcodes.NEW, FNL));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FNL, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$DomainWarpType", "OpenSimplex2", "L" + FNL + "$DomainWarpType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetDomainWarpType", "(L" + FNL + "$DomainWarpType;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FNL + "$RotationType3D", "ImproveXZPlanes", "L" + FNL + "$RotationType3D;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetRotationType3D", "(L" + FNL + "$RotationType3D;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode(0.03f));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetFrequency", "(F)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode(1.5f));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetDomainWarpAmp", "(F)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FNL, "SetFractalOctaves", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$warp", "L" + FNL + ";"));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FNL}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mW);

        // Helper oalgo$getVec3()
        MethodNode mV = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getVec3", "()L" + VEC3 + ";", null, null);
        {
            InsnList il = mV.instructions;
            LabelNode lOk = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$vecTL", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, VEC3));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            il.add(new TypeInsnNode(Opcodes.NEW, VEC3));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$vecTL", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
            il.add(lOk);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{VEC3}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(mV);

        // Helper oalgo$resetBiomeCache()
        MethodNode mRst = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$resetBiomeCache", "()V", null, null);
        {
            InsnList il = mRst.instructions;
            LabelNode lSet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$biomeTL", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSet));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$biomeTL", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
            il.add(lSet);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"[I"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new LdcInsnNode(Integer.MIN_VALUE));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new LdcInsnNode(Integer.MIN_VALUE));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new LdcInsnNode(Integer.MIN_VALUE));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mRst);

        // Helper oalgo$biomeMatches(HolderSet, WorldGenLevel, BlockPos)Z -> caches per 4x4x4 cell
        MethodNode mBm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$biomeMatches",
            "(Lnet/minecraft/core/HolderSet;Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;)Z", null, null);
        {
            InsnList il = mBm.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$biomeTL", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[I"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/core/HolderSet", "net/minecraft/world/level/WorldGenLevel", "net/minecraft/core/BlockPos",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[I"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel",
                "getBiome", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet",
                "contains", "(Lnet/minecraft/core/Holder;)Z", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 8,
                new Object[]{"net/minecraft/core/HolderSet", "net/minecraft/world/level/WorldGenLevel", "net/minecraft/core/BlockPos",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[I", Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(mBm);

        MethodNode m = reqMethod(cn, "place",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/chunk/ChunkGenerator;"
            + "Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;)Z");

        // 1) Replace the 3x FastNoiseLite + Vector3 init block (ASTORE 5 .. last SetFractalOctaves(1) before ALOAD 4 getX)
        AbstractInsnNode startInit = null;
        AbstractInsnNode endInit = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (startInit == null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(FNL)) {
                startInit = n;
            }
            if (startInit != null && n instanceof MethodInsnNode mi && mi.owner.equals(FNL) && mi.name.equals("SetFractalOctaves")) {
                endInit = n;
            }
        }
        if (startInit == null || endInit == null) throw new IllegalStateException("BlockStripeFeature FastNoiseLite block not found");
        InsnList replInit = new InsnList();
        replInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getNoiseA", "()L" + FNL + ";", false));
        replInit.add(new VarInsnNode(Opcodes.ASTORE, 6));
        replInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getNoiseB", "()L" + FNL + ";", false));
        replInit.add(new VarInsnNode(Opcodes.ASTORE, 7));
        replInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getWarp", "()L" + FNL + ";", false));
        replInit.add(new VarInsnNode(Opcodes.ASTORE, 8));
        replInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getVec3", "()L" + VEC3 + ";", false));
        replInit.add(new VarInsnNode(Opcodes.ASTORE, 9));
        replInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$resetBiomeCache", "()V", false));
        m.instructions.insertBefore(startInit, replInit);
        AbstractInsnNode cur = startInit;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            boolean stop = (cur == endInit);
            if (!isMeta(cur)) m.instructions.remove(cur);
            if (stop) break;
            cur = nxt;
        }

        // 2) Replace new java/util/Random((long) f) .. nextFloat() -> oalgo$seedFloat((long) f)
        int randFixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/Random")) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode fl = nextReal(dup);
                AbstractInsnNode f2l = nextReal(fl);
                AbstractInsnNode init = nextReal(f2l);
                AbstractInsnNode astore = nextReal(init);
                AbstractInsnNode aload = nextReal(astore);
                AbstractInsnNode nf = nextReal(aload);
                if (!(nf instanceof MethodInsnNode mi) || !mi.name.equals("nextFloat")) {
                    throw new IllegalStateException("Unexpected Random.nextFloat pattern in BlockStripeFeature");
                }
                int flVar = ((VarInsnNode) fl).var;
                int randVar = ((VarInsnNode) astore).var;
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new VarInsnNode(Opcodes.ASTORE, randVar));
                rep.add(new VarInsnNode(Opcodes.FLOAD, flVar));
                rep.add(new InsnNode(Opcodes.F2L));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$seedFloat", "(J)F", false));
                m.instructions.insertBefore(ti, rep);
                AbstractInsnNode[] kill = {ti, dup, fl, f2l, init, astore, aload, nf};
                for (AbstractInsnNode k : kill) m.instructions.remove(k);
                randFixed++;
                break;
            }
        }
        if (randFixed != 1) throw new IllegalStateException("Expected 1 new Random() in BlockStripeFeature");

        // 3) Replace level.getBiome(pos) + HolderSet.contains -> oalgo$biomeMatches(biomes, level, pos)
        int biomeFixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/WorldGenLevel") && mi.name.equals("getBiome")) {
                AbstractInsnNode contains = nextReal(mi);
                if (contains instanceof MethodInsnNode ci2 && ci2.owner.equals("net/minecraft/core/HolderSet") && ci2.name.equals("contains")) {
                    m.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$biomeMatches",
                        "(Lnet/minecraft/core/HolderSet;Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;)Z", false));
                    m.instructions.remove(mi);
                    m.instructions.remove(contains);
                    biomeFixed++;
                    break;
                }
            }
        }
        if (biomeFixed != 1) throw new IllegalStateException("Expected 1 getBiome+contains in BlockStripeFeature");
        return true;
    }

    // =========================================================================
    // 4. LetsDo: PetBowl goals (chunk.getBlockEntities() scan) & FallingLeaves
    // =========================================================================
    static boolean patchPetEatGoal(ClassNode cn, String petField, String petDesc, String foodEnum) {
        if (hasMethod(cn, "oalgo$findBowl", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity;")) {
            return false;
        }
        // Raise oalgo$shouldSkipScan cooldown 20L -> 60L.
        MethodNode skipM = reqMethod(cn, "oalgo$shouldSkipScan", "(Lnet/minecraft/world/level/Level;)Z");
        for (AbstractInsnNode n = skipM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Long.valueOf(20L).equals(ldc.cst)) {
                ldc.cst = 60L;
            }
        }

        // Helper oalgo$findBowl(Level level, BlockPos pos) -> PetBowlBlockEntity
        MethodNode find = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$findBowl",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity;", null, null);
        {
            InsnList il = find.instructions;
            LabelNode lCx = new LabelNode(), lCxEnd = new LabelNode();
            LabelNode lCz = new LabelNode(), lCzNext = new LabelNode(), lCzEnd = new LabelNode();
            LabelNode lIt = new LabelNode(), lItNext = new LabelNode();
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // best
            il.add(new LdcInsnNode(Double.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.DSTORE, 4)); // bestDist
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/satisfy/farm_and_charm/core/registry/ObjectRegistry",
                "PET_BOWL", "Ldev/architectury/registry/registries/RegistrySupplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/architectury/registry/registries/RegistrySupplier",
                "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // petBowlBlock
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // px
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8)); // py
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9)); // pz
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "getChunkSource", "()Lnet/minecraft/world/level/chunk/ChunkSource;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10)); // chunkSrc

            // minCx = (px - 16) >> 4, maxCx = (px + 16) >> 4
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11)); // cx
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12)); // maxCx
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 13)); // minCz
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14)); // maxCz

            Object[] pCxLocals = {
                cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity", Opcodes.DOUBLE,
                "net/minecraft/world/level/block/Block", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/chunk/ChunkSource",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            };
            Object[] pCzLocals = {
                cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity", Opcodes.DOUBLE,
                "net/minecraft/world/level/block/Block", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/chunk/ChunkSource",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            };
            Object[] pItLocals = {
                cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity", Opcodes.DOUBLE,
                "net/minecraft/world/level/block/Block", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/chunk/ChunkSource",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/chunk/LevelChunk", "java/util/Iterator"
            };
            il.add(lCx);
            il.add(new FrameNode(Opcodes.F_NEW, pCxLocals.length, pCxLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15)); // cz
            il.add(lCz);
            il.add(new FrameNode(Opcodes.F_NEW, pCzLocals.length, pCzLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkSource",
                "getChunkNow", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk",
                "getBlockEntities", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 17));
            il.add(lIt);
            il.add(new FrameNode(Opcodes.F_NEW, pItLocals.length, pItLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCzNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 20));
            // Range checks |dx|<=16, |dy|<=4, |dz|<=16
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lItNext));
            // BlockState & FOOD_TYPE checks
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "getBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 21));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/satisfy/farm_and_charm/core/block/PetBowlBlock",
                "FOOD_TYPE", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/satisfy/farm_and_charm/core/block/PetBowlBlock",
                "FOOD_TYPE", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/satisfy/farm_and_charm/core/util/GeneralUtil$FoodType",
                foodEnum, "Lnet/satisfy/farm_and_charm/core/util/GeneralUtil$FoodType;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lItNext));
            // Non-empty and usable by animal
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, petField, petDesc));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "canBeUsedBy", "(Lnet/minecraft/world/entity/animal/Animal;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            // Distance
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos",
                "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 22));
            il.add(new VarInsnNode(Opcodes.DLOAD, 22));
            il.add(new VarInsnNode(Opcodes.DLOAD, 4));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lItNext));
            il.add(new VarInsnNode(Opcodes.DLOAD, 22));
            il.add(new VarInsnNode(Opcodes.DSTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(lItNext);
            il.add(new FrameNode(Opcodes.F_NEW, pItLocals.length, pItLocals, 0, new Object[0]));
            il.add(new JumpInsnNode(Opcodes.GOTO, lIt));
            il.add(lCzNext);
            il.add(new FrameNode(Opcodes.F_NEW, pCzLocals.length, pCzLocals, 0, new Object[0]));
            il.add(new org.objectweb.asm.tree.IincInsnNode(15, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCz));
            il.add(lCzEnd);
            il.add(new FrameNode(Opcodes.F_NEW, pCxLocals.length, pCxLocals, 0, new Object[0]));
            il.add(new org.objectweb.asm.tree.IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCx));
            il.add(lCxEnd);
            il.add(new FrameNode(Opcodes.F_NEW, pCxLocals.length, pCxLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(find);

        // Replace canUse()
        String petInternal = Type.getType(petDesc).getInternalName();
        MethodNode m = reqMethod(cn, "canUse", "()Z");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, petField, petDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, petInternal, "isTame", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, petField, petDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, petInternal, "isOrderedToSit", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, petField, petDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, petInternal, "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$shouldSkipScan", "(Lnet/minecraft/world/level/Level;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, petField, petDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, petInternal, "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$findBowl",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
            "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "targetBowl", "Lnet/minecraft/core/BlockPos;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new LdcInsnNode(0.5f));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new LdcInsnNode(0.5f));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "(FFF)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "targetVec", "Lorg/joml/Vector3f;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
            "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "foodStack", "Lnet/minecraft/world/item/ItemStack;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchBegAtBowlGoal(ClassNode cn) {
        if (hasMethod(cn, "oalgo$findEmptyBowl", "(Lnet/minecraft/server/level/ServerLevel;I)Lnet/minecraft/core/BlockPos;")) {
            return false;
        }
        MethodNode find = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$findEmptyBowl",
            "(Lnet/minecraft/server/level/ServerLevel;I)Lnet/minecraft/core/BlockPos;", null, null);
        {
            InsnList il = find.instructions;
            LabelNode lCx = new LabelNode(), lCxEnd = new LabelNode();
            LabelNode lCz = new LabelNode(), lCzNext = new LabelNode(), lCzEnd = new LabelNode();
            LabelNode lIt = new LabelNode(), lItNext = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5)); // bestPos
            il.add(new LdcInsnNode(Double.MAX_VALUE));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6)); // bestDist
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/satisfy/farm_and_charm/core/registry/ObjectRegistry",
                "PET_BOWL", "Ldev/architectury/registry/registries/RegistrySupplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/architectury/registry/registries/RegistrySupplier",
                "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // petBowlBlock
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 13)); // cx
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14)); // maxCx
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 15)); // minCz
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new VarInsnNode(Opcodes.ISTORE, 16)); // maxCz

            Object[] bCxLocals = {
                cn.name, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
                "net/minecraft/core/BlockPos", "net/minecraft/world/phys/Vec3", "net/minecraft/core/BlockPos", Opcodes.DOUBLE,
                "net/minecraft/world/level/block/Block", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/server/level/ServerChunkCache",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            };
            Object[] bCzLocals = {
                cn.name, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
                "net/minecraft/core/BlockPos", "net/minecraft/world/phys/Vec3", "net/minecraft/core/BlockPos", Opcodes.DOUBLE,
                "net/minecraft/world/level/block/Block", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/server/level/ServerChunkCache",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            };
            Object[] bItLocals = {
                cn.name, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
                "net/minecraft/core/BlockPos", "net/minecraft/world/phys/Vec3", "net/minecraft/core/BlockPos", Opcodes.DOUBLE,
                "net/minecraft/world/level/block/Block", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/server/level/ServerChunkCache",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/level/chunk/LevelChunk", "java/util/Iterator"
            };
            il.add(lCx);
            il.add(new FrameNode(Opcodes.F_NEW, bCxLocals.length, bCxLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));
            il.add(new VarInsnNode(Opcodes.ILOAD, 15));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17)); // cz
            il.add(lCz);
            il.add(new FrameNode(Opcodes.F_NEW, bCzLocals.length, bCzLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 16));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerChunkCache",
                "getChunkNow", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 18));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk",
                "getBlockEntities", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(lIt);
            il.add(new FrameNode(Opcodes.F_NEW, bItLocals.length, bItLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCzNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 20));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 21));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 22));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "getBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/satisfy/farm_and_charm/core/block/entity/PetBowlBlockEntity",
                "canBeUsedBy", "(Lnet/minecraft/world/entity/animal/Animal;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/Vec3",
                "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3",
                "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false));
            il.add(new VarInsnNode(Opcodes.DSTORE, 23));
            il.add(new VarInsnNode(Opcodes.DLOAD, 23));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lItNext));
            il.add(new VarInsnNode(Opcodes.DLOAD, 23));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(lItNext);
            il.add(new FrameNode(Opcodes.F_NEW, bItLocals.length, bItLocals, 0, new Object[0]));
            il.add(new JumpInsnNode(Opcodes.GOTO, lIt));
            il.add(lCzNext);
            il.add(new FrameNode(Opcodes.F_NEW, bCzLocals.length, bCzLocals, 0, new Object[0]));
            il.add(new org.objectweb.asm.tree.IincInsnNode(17, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCz));
            il.add(lCzEnd);
            il.add(new FrameNode(Opcodes.F_NEW, bCxLocals.length, bCxLocals, 0, new Object[0]));
            il.add(new org.objectweb.asm.tree.IincInsnNode(13, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCx));
            il.add(lCxEnd);
            il.add(new FrameNode(Opcodes.F_NEW, bCxLocals.length, bCxLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(find);

        MethodNode m = reqMethod(cn, "canUse", "()Z");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isEnabled", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "isAlive", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "isTame", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "isOrderedToSit", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animal", "Lnet/minecraft/world/entity/TamableAnimal;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getGameTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastScanTick", "J"));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new LdcInsnNode(60L));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLT, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastScanTick", "J"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getOverworldClockTime", "()J", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isFeedingTime", "(J)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/satisfy/farm_and_charm/platform/PlatformHelper",
            "getPetBowlSearchRange", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$findEmptyBowl",
            "(Lnet/minecraft/server/level/ServerLevel;I)Lnet/minecraft/core/BlockPos;", false));
        il.add(new InsnNode(Opcodes.DUP_X1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "bowlPos", "Lnet/minecraft/core/BlockPos;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchFallingLeaves(ClassNode cn) {
        if (hasField(cn, "oalgo$posA", "Lnet/minecraft/core/BlockPos$MutableBlockPos;")) return false;
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$posA", "Lnet/minecraft/core/BlockPos$MutableBlockPos;", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$posB", "Lnet/minecraft/core/BlockPos$MutableBlockPos;", null);

        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$posA", "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
        ci.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$posB", "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
        clinit.instructions.insert(ci);

        MethodNode m = reqMethod(cn, "tick", "(Lnet/minecraft/client/Minecraft;)V");
        int posReplaced = 0, samplesPatched = 0, chancePatched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof LdcInsnNode ldc && Float.valueOf(0.2f).equals(ldc.cst) && chancePatched == 0) {
                ldc.cst = 0.5f;
                chancePatched++;
            } else if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 500 && samplesPatched == 0) {
                ii.operand = 200;
                samplesPatched++;
            } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals("net/minecraft/core/BlockPos$MutableBlockPos") && posReplaced < 2) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode init = nextReal(dup);
                nxt = init.getNext();
                String fld = (posReplaced == 0) ? "oalgo$posA" : "oalgo$posB";
                m.instructions.insertBefore(ti, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fld,
                    "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
                m.instructions.remove(ti);
                m.instructions.remove(dup);
                m.instructions.remove(init);
                posReplaced++;
            }
            n = nxt;
        }
        if (posReplaced != 2 || samplesPatched != 1 || chancePatched != 1) {
            throw new IllegalStateException("FallingLeaves mismatch: pos=" + posReplaced + " samples=" + samplesPatched + " chance=" + chancePatched);
        }
        return true;
    }

    static boolean patchFarmLivingEntityRenderer(ClassNode cn) {
        String hName = "oalgo$isEntityPullingCart";
        String hDesc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/Level;)Z";
        if (hasMethod(cn, hName, hDesc)) return false;

        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cartScanTick", "J", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cartScanLevel", "Ljava/lang/ref/WeakReference;", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$pullingIds", "[I", null);

        // Initialize static defaults in <clinit>
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        InsnList ci = new InsnList();
        ci.add(new LdcInsnNode(Long.MIN_VALUE));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$cartScanTick", "J"));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$pullingIds", "[I"));
        clinit.instructions.insert(ci);

        // Scan ClientLevel.entitiesForRendering() ONCE per gameTime tick instead of 128x128x128 AABB per entity/pass.
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
        {
            InsnList il = h.instructions;
            LabelNode lNeedScan = new LabelNode(), lHaveIds = new LabelNode();
            LabelNode lRetFalse = new LabelNode(), lScanLoop = new LabelNode(), lScanNext = new LabelNode(), lScanDone = new LabelNode();
            LabelNode lMatchLoop = new LabelNode(), lMatchNext = new LabelNode(), lGrow = new LabelNode(), lStoreId = new LabelNode();
            final String CART = "net/satisfy/farm_and_charm/core/entity/AbstractCartEntity";

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/multiplayer/ClientLevel"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 2)); // now

            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$cartScanTick", "J"));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNeedScan));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$cartScanLevel", "Ljava/lang/ref/WeakReference;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNeedScan));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lHaveIds));

            // Rebuild pullingIds array (length 0 reuses existing empty array without allocation).
            il.add(lNeedScan);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG},
                0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // int[] buf
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // count
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/multiplayer/ClientLevel"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
                "entitiesForRendering", "()Ljava/lang/Iterable;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lScanLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lScanDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CART));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lScanNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CART));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CART, "getPulling", "()Lnet/minecraft/world/entity/Entity;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lScanNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lGrow));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStoreId));
            il.add(lGrow);
            il.add(new FrameNode(Opcodes.F_NEW, 8,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator", "java/lang/Object", "net/minecraft/world/entity/Entity"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lStoreId));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", "([II)[I", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lStoreId);
            il.add(new FrameNode(Opcodes.F_NEW, 8,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator", "java/lang/Object", "net/minecraft/world/entity/Entity"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
            il.add(new InsnNode(Opcodes.IASTORE));
            il.add(lScanNext);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[0]));
            il.add(new JumpInsnNode(Opcodes.GOTO, lScanLoop));

            il.add(lScanDone);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            LabelNode lSetArr = new LabelNode(), lTrim = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lTrim));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$pullingIds", "[I"));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSetArr));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$pullingIds", "[I"));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSetArr));
            il.add(lTrim);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", "([II)[I", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$pullingIds", "[I"));
            il.add(lSetArr);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$cartScanTick", "J"));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$cartScanLevel", "Ljava/lang/ref/WeakReference;"));

            il.add(lHaveIds);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG},
                0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$pullingIds", "[I"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getId", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(lMatchLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMatchNext));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lMatchNext);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level", Opcodes.LONG,
                    "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new org.objectweb.asm.tree.IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lMatchLoop));

            il.add(lRetFalse);
            il.add(new FrameNode(Opcodes.F_NEW, 2,
                new Object[]{"net/minecraft/world/entity/LivingEntity", "net/minecraft/world/level/Level"},
                0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(h);

        // Replace offsets 17..90 (getEntitiesOfClass(inflate 64) loop) with oalgo$isEntityPullingCart(entity, level).
        MethodNode m = reqMethod(cn, "farm_and_charm$extract",
            "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;"
            + "FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        AbstractInsnNode startNode = null, endNode = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getEntitiesOfClass")) {
                // Walk backward to the ICONST_0; ISTORE 5 right before the scan.
                AbstractInsnNode p = n;
                while (p != null) {
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 5) {
                        startNode = prevReal(p);
                        break;
                    }
                    p = p.getPrevious();
                }
            }
            if (startNode != null && n instanceof MethodInsnNode mi && mi.name.equals("setPulling")) {
                endNode = prevReal(mi); // ILOAD 5 right before INVOKESTATIC setPulling
                break;
            }
        }
        if (startNode == null || endNode == null) {
            throw new IllegalStateException("LivingEntityRendererMixin getEntitiesOfClass block not found");
        }
        // Replace startNode .. endNode inclusive (stack empty before startNode; leaving boolean on stack before setPulling).
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "level", "()Lnet/minecraft/world/level/Level;", false));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
        rep.add(new VarInsnNode(Opcodes.ISTORE, 5));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 5));
        m.instructions.insertBefore(startNode, rep);
        AbstractInsnNode cur = startNode;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            boolean stop = (cur == endNode);
            if (!isMeta(cur) || cur.getType() == AbstractInsnNode.FRAME) m.instructions.remove(cur);
            if (stop) break;
            cur = nxt;
        }
        return true;
    }

    // =========================================================================
    // 5. Re-Avaritia: InfinityClockHandler
    // =========================================================================
    static boolean patchInfinityClock(ClassNode cn) {
        String hName = "oalgo$getDisplayEntity";
        String hDesc = "(Ljava/util/Map;Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/core/BlockPos;)Lcommittee/nova/mods/avaritia/common/entity/AcceleratorDisplayEntity;";
        if (hasMethod(cn, hName, hDesc)) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
        {
            InsnList il = h.instructions;
            LabelNode lNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "committee/nova/mods/avaritia/common/entity/AcceleratorDisplayEntity"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_NEW, 4,
                new Object[]{"java/util/Map", "net/minecraft/resources/ResourceKey", "net/minecraft/core/BlockPos", "java/util/Map"},
                0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(h);

        MethodNode m = reqMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        int hashReplaced = 0, stackDropped = 0, periodChanged = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("printStackTrace")) {
                m.instructions.insertBefore(mi, new InsnNode(Opcodes.POP));
                m.instructions.remove(mi);
                stackDropped++;
            } else if (n instanceof LdcInsnNode ldc && Long.valueOf(5L).equals(ldc.cst)) {
                ldc.cst = 10L;
                periodChanged++;
            } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode init = nextReal(dup);
                AbstractInsnNode gDef = nextReal(init);
                AbstractInsnNode chk1 = nextReal(gDef);
                AbstractInsnNode loadPos = nextReal(chk1);
                AbstractInsnNode mGet = nextReal(loadPos);
                AbstractInsnNode chk2 = nextReal(mGet);
                if (gDef instanceof MethodInsnNode gdm && gdm.name.equals("getOrDefault")
                    && mGet instanceof MethodInsnNode gm && gm.name.equals("get")) {
                    nxt = chk2.getNext();
                    m.instructions.insertBefore(ti, new VarInsnNode(Opcodes.ALOAD, ((VarInsnNode) loadPos).var));
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                    AbstractInsnNode[] kill = {ti, dup, init, gDef, chk1, loadPos, mGet, chk2};
                    for (AbstractInsnNode k : kill) m.instructions.remove(k);
                    hashReplaced++;
                }
            }
            n = nxt;
        }
        MethodNode pm = reqMethod(cn, "addAccelerationParticles",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;I)V");
        int loopChanged = 0;
        for (AbstractInsnNode n = pm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 10) {
                ii.operand = 4;
                loopChanged++;
                break;
            }
        }
        if (hashReplaced != 1 || stackDropped != 1 || periodChanged != 2 || loopChanged != 1) {
            throw new IllegalStateException("InfinityClock mismatch: hash=" + hashReplaced + " stack=" + stackDropped
                + " period=" + periodChanged + " loop=" + loopChanged);
        }
        return true;
    }

    // =========================================================================
    // 6. Nourished: MarieTooltipHelper + ClientEvents.onItemTooltip
    // =========================================================================
    static boolean patchNourishedHelper(ClassNode cn) {
        String name = "oalgo$hasTooltipLines";
        String desc = "(Lnet/minecraft/world/item/ItemStack;)Z";
        if (hasMethod(cn, name, desc)) return false;

        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode(), lTrue = new LabelNode(), lLoop = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/FMLEnvironment",
            "getDist", "()Lnet/neoforged/api/distmarker/Dist;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/api/distmarker/Dist",
            "CLIENT", "Lnet/neoforged/api/distmarker/Dist;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/core/MarieContext",
            "isRegistered", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "sourceTooltipsEnabled", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft",
            "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft",
            "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/core/MarieModRegistry",
            "getAll", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/client/player/LocalPlayer", "java/util/Iterator"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        LabelNode lCheckDefault = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckDefault));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/marie/framework/core/MarieContext"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/marie/framework/core/MarieContext",
            "tooltipValueResolver", "()Ljava/util/function/BiFunction;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/BiFunction",
            "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        il.add(new JumpInsnNode(Opcodes.GOTO, lTrue));

        il.add(lCheckDefault);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/client/player/LocalPlayer", "java/util/Iterator"},
            0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/core/MarieContext",
            "get", "()Ldev/marie/framework/core/MarieContext;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/marie/framework/core/MarieContext",
            "sourceItemFilter", "()Ljava/util/function/Predicate;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate",
            "test", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/client/player/LocalPlayer", "java/util/Iterator", "java/util/Map"},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/ItemStack"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
        return true;
    }

    static boolean patchNourishedClientEvents(ClassNode cn) {
        MethodNode m = reqMethod(cn, "onItemTooltip",
            "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$hasTooltipLines")) return false;
        }
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode(), lNoId = new LabelNode(), lHaveId = new LabelNode();
        LabelNode lCheckFull = new LabelNode(), lExcl = new LabelNode(), lGotLines = new LabelNode();
        LabelNode lAddHint = new LabelNode(), lNotHeld = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/maire/nourished/config/NourishedConfig",
            "get", "()Ldev/maire/nourished/config/NourishedConfig;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/maire/nourished/config/NourishedConfig",
            "enableFoodTooltips", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent",
            "getItemStack", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // Cache itemKey().toString() ONCE in local 2.
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/util/MarieRegistryUtils",
            "itemKey", "(Lnet/minecraft/world/item/Item;)Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoId));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
            "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveId));
        il.add(lNoId);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", Opcodes.TOP, "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lHaveId);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier"},
            0, new Object[0]));

        // Shift check FIRST: when Shift is NOT held, avoid building Component lists entirely!
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/maire/nourished/client/NourishedKeys",
            "SHOW_TOOLTIP_DETAILS", "Lnet/minecraft/client/KeyMapping;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
            "isKeyHeld", "(Lnet/minecraft/client/KeyMapping;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotHeld));

        // Details held: run original path (reusing cached id in local 2)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckFull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/maire/nourished/core/nutrition/NutrientClassificationLookup",
            "isExcluded", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lExcl));
        il.add(lCheckFull);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/tooltips/MarieTooltipHelper",
            "getTooltipLines", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lGotLines));
        il.add(lExcl);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
            "excludedTooltipLines", "(Ljava/lang/String;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lGotLines);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier", "java/util/List"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent",
            "getToolTip", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component",
            "empty", "()Lnet/minecraft/network/chat/MutableComponent;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/maire/nourished/client/micro/MicroTooltip",
            "lines", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        // Details NOT held: lightweight boolean check only!
        il.add(lNotHeld);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAddHint));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/maire/nourished/core/nutrition/NutrientClassificationLookup",
            "isExcluded", "(Ljava/lang/String;)Z", false));
        LabelNode lShowHint = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lShowHint));
        il.add(lAddHint);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/tooltips/MarieTooltipHelper",
            "oalgo$hasTooltipLines", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(lShowHint);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent", "net/minecraft/world/item/ItemStack", "java/lang/String", "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent",
            "getToolTip", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component",
            "empty", "()Lnet/minecraft/network/chat/MutableComponent;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode("nourished.tooltip.holdForDetails"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/maire/nourished/client/NourishedKeys",
            "SHOW_TOOLTIP_DETAILS", "Lnet/minecraft/client/KeyMapping;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
            "getTranslatedKeyMessage", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component",
            "translatable", "(Ljava/lang/String;[Ljava/lang/Object;)Lnet/minecraft/network/chat/MutableComponent;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // =========================================================================
    // 7. Compass-Suite: BiomeUtils (cached parse, O(D+B) dims, single lookup)
    // =========================================================================
    static boolean patchBiomeUtils(ClassNode cn) {
        if (hasField(cn, "oalgo$xpRawSnapshot", "Ljava/util/List;")) return false;
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$xpRawSnapshot", "Ljava/util/List;", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$xpMapCache", "Ljava/util/Map;", null);

        // 1) getIdForBiome: single registry + single resourceKey lookup
        MethodNode mId = reqMethod(cn, "getIdForBiome",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/biome/Biome;)Ljava/util/Optional;");
        clearMethod(mId);
        {
            InsnList il = mId.instructions;
            LabelNode lEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getBiomeRegistry",
                "(Lnet/minecraft/world/level/Level;)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Registry"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
                "getResourceKey", "(Ljava/lang/Object;)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey",
                "identifier", "()Lnet/minecraft/resources/Identifier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional",
                "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/biome/Biome", "java/util/Optional"},
                0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional",
                "empty", "()Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 2) parseXpLevelOverridesConfig: snapshot-cached HashMap + indexOf(',') (no regex split)
        MethodNode mXp = reqMethod(cn, "parseXpLevelOverridesConfig", "()Ljava/util/Map;");
        clearMethod(mXp);
        {
            InsnList il = mXp.instructions;
            LabelNode lRebuild = new LabelNode(), lLoop = new LabelNode(), lDone = new LabelNode();
            LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode();
            mXp.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/NumberFormatException"));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/naturescompass/config/ConfigHandler",
                "GENERAL", "Lcom/chaosthedude/naturescompass/config/ConfigHandler$General;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/chaosthedude/naturescompass/config/ConfigHandler$General",
                "perBiomeXpLevels", "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
                "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0)); // raw
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$xpMapCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$xpRawSnapshot", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "equals", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRebuild));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lRebuild);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", "java/util/Map"}, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // map
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new IntInsnNode(Opcodes.BIPUSH, ','));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFLT, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new IntInsnNode(Opcodes.BIPUSH, ','));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false));
            il.add(new JumpInsnNode(Opcodes.IFGE, lLoop));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "parseInt", "(Ljava/lang/String;)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_NEW, 6,
                new Object[]{"java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator", "java/lang/String", Opcodes.INTEGER},
                1, new Object[]{"java/lang/NumberFormatException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator"}, 0, new Object[0]));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$xpRawSnapshot", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$xpMapCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 3) getGeneratingDimensionsForAllowedBiomes: single-pass O(D+B) build
        MethodNode mDim = reqMethod(cn, "getGeneratingDimensionsForAllowedBiomes",
            "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/List;)Lcom/google/common/collect/ListMultimap;");
        clearMethod(mDim);
        {
            InsnList il = mDim.instructions;
            LabelNode lRet = new LabelNode(), lLvl = new LabelNode(), lLvlEnd = new LabelNode();
            LabelNode lBio = new LabelNode(), lBioList = new LabelNode(), lHasList = new LabelNode();
            LabelNode lOut = new LabelNode();

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/collect/ArrayListMultimap",
                "create", "()Lcom/google/common/collect/ArrayListMultimap;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // result
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getBiomeRegistry",
                "(Lnet/minecraft/world/level/Level;)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Registry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // registry

            // Map<Holder<Biome>, List<Identifier>> byHolder
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                "getAllLevels", "()Ljava/lang/Iterable;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lLvl);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/server/level/ServerLevel", "java/util/List", "com/google/common/collect/ArrayListMultimap",
                    "java/util/Optional", "net/minecraft/core/Registry", "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLvlEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // dim
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey",
                "identifier", "()Lnet/minecraft/resources/Identifier;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // dimId
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerChunkCache",
                "getGenerator", "()Lnet/minecraft/world/level/chunk/ChunkGenerator;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkGenerator",
                "getBiomeSource", "()Lnet/minecraft/world/level/biome/BiomeSource;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/biome/BiomeSource",
                "possibleBiomes", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(lBio);
            il.add(new FrameNode(Opcodes.F_NEW, 10,
                new Object[]{"net/minecraft/server/level/ServerLevel", "java/util/List", "com/google/common/collect/ArrayListMultimap",
                    "java/util/Optional", "net/minecraft/core/Registry", "java/util/HashMap", "java/util/Iterator",
                    "net/minecraft/server/level/ServerLevel", "net/minecraft/resources/Identifier", "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLvl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10)); // Holder<Biome>
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
            il.add(lBioList);
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lHasList);
            il.add(new FrameNode(Opcodes.F_NEW, 12,
                new Object[]{"net/minecraft/server/level/ServerLevel", "java/util/List", "com/google/common/collect/ArrayListMultimap",
                    "java/util/Optional", "net/minecraft/core/Registry", "java/util/HashMap", "java/util/Iterator",
                    "net/minecraft/server/level/ServerLevel", "net/minecraft/resources/Identifier", "java/util/Iterator",
                    "java/lang/Object", "java/util/List"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBio));

            il.add(lLvlEnd);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/server/level/ServerLevel", "java/util/List", "com/google/common/collect/ArrayListMultimap",
                    "java/util/Optional", "net/minecraft/core/Registry", "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(lOut);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/server/level/ServerLevel", "java/util/List", "com/google/common/collect/ArrayListMultimap",
                    "java/util/Optional", "net/minecraft/core/Registry", "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // biomeId
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
                "getOptional", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOut));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
                "wrapAsHolder", "(Ljava/lang/Object;)Lnet/minecraft/core/Holder;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOut));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/ListMultimap",
                "putAll", "(Ljava/lang/Object;Ljava/lang/Iterable;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOut));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 4,
                new Object[]{"net/minecraft/server/level/ServerLevel", "java/util/List", "com/google/common/collect/ArrayListMultimap", "java/util/Optional"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        return true;
    }

    // =========================================================================
    // 8. SkinRestorer: PlayerUtils.refreshPlayer deferred passengers packet
    // =========================================================================
    static boolean patchSkinRestorer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$deferPassengers", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/entity/Entity;)V")) {
            return false;
        }
        // Static body executed on server thread after 150ms delay.
        MethodNode mRun = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sendPassengersNow",
            "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;IZ)V", null, null);
        {
            InsnList il = mRun.instructions;
            LabelNode lRet = new LabelNode(), lSelf = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "isRunning", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
                "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSelf));
            // Vehicle case
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
                "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
                "getVehicle", "()Lnet/minecraft/world/entity/Entity;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
                "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/network/protocol/game/ClientboundSetPassengersPacket"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/network/protocol/game/ClientboundSetPassengersPacket",
                "<init>", "(Lnet/minecraft/world/entity/Entity;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl",
                "send", "(Lnet/minecraft/network/protocol/Packet;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // Self-passengers case
            il.add(lSelf);
            il.add(new FrameNode(Opcodes.F_NEW, 4,
                new Object[]{"net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
                "getPassengers", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
                "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/network/protocol/game/ClientboundSetPassengersPacket"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/network/protocol/game/ClientboundSetPassengersPacket",
                "<init>", "(Lnet/minecraft/world/entity/Entity;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl",
                "send", "(Lnet/minecraft/network/protocol/Packet;)V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 4,
                new Object[]{"net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mRun);

        // Trampoline invoked by delayedExecutor -> server.execute(runnable)
        MethodNode mHop = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$enqueueOnServer",
            "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;IZ)V", null, null);
        {
            InsnList il = mHop.instructions;
            Handle hNow = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$sendPassengersNow",
                "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;IZ)V", false);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new org.objectweb.asm.tree.InvokeDynamicInsnNode(
                "run",
                "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;IZ)Ljava/lang/Runnable;",
                LMF, Type.getType("()V"), hNow, Type.getType("()V")));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                "executeIfPossible", "(Ljava/lang/Runnable;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mHop);

        MethodNode mDef = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$deferPassengers",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/entity/Entity;)V", null, null);
        {
            InsnList il = mDef.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
                "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            Handle hHop = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$enqueueOnServer",
                "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;IZ)V", false);
            il.add(new LdcInsnNode(150L));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/concurrent/TimeUnit",
                "MILLISECONDS", "Ljava/util/concurrent/TimeUnit;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
                "delayedExecutor", "(JLjava/util/concurrent/TimeUnit;)Ljava/util/concurrent/Executor;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            LabelNode lEq = new LabelNode(), lPush = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lEq));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new JumpInsnNode(Opcodes.GOTO, lPush));
            il.add(lEq);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/world/entity/Entity", "net/minecraft/server/MinecraftServer"},
                4, new Object[]{"java/util/concurrent/Executor", "net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(lPush);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/world/entity/Entity", "net/minecraft/server/MinecraftServer"},
                5, new Object[]{"java/util/concurrent/Executor", "net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER, Opcodes.INTEGER}));
            il.add(new org.objectweb.asm.tree.InvokeDynamicInsnNode(
                "run",
                "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;IZ)Ljava/lang/Runnable;",
                LMF, Type.getType("()V"), hHop, Type.getType("()V")));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/Executor",
                "execute", "(Ljava/lang/Runnable;)V", true));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 2,
                new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/world/entity/Entity"},
                0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mDef);

        MethodNode m = reqMethod(cn, "refreshPlayer", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        int patched = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("net/minecraft/network/protocol/game/ClientboundSetPassengersPacket")
                && mi.name.equals("<init>")) {
                // Sequence: ALOAD 0; GETFIELD connection; NEW pkt; DUP; ALOAD target; INVOKESPECIAL <init>; INVOKEVIRTUAL send
                AbstractInsnNode loadTarget = prevReal(mi);
                AbstractInsnNode dup = prevReal(loadTarget);
                AbstractInsnNode newPkt = prevReal(dup);
                AbstractInsnNode getConn = prevReal(newPkt);
                AbstractInsnNode loadPlayer = prevReal(getConn);
                AbstractInsnNode send = nextReal(mi);
                if (!(send instanceof MethodInsnNode sm) || !sm.name.equals("send")) {
                    throw new IllegalStateException("Unexpected ClientboundSetPassengersPacket sequence in PlayerUtils");
                }
                nxt = send.getNext();
                int targetVar = ((VarInsnNode) loadTarget).var;
                m.instructions.insertBefore(loadPlayer, new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.insertBefore(loadPlayer, new VarInsnNode(Opcodes.ALOAD, targetVar));
                m.instructions.insertBefore(loadPlayer, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$deferPassengers", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/entity/Entity;)V", false));
                AbstractInsnNode[] kill = {loadPlayer, getConn, newPkt, dup, loadTarget, mi, send};
                for (AbstractInsnNode k : kill) m.instructions.remove(k);
                patched++;
            }
            n = nxt;
        }
        if (patched != 2) throw new IllegalStateException("Expected 2 ClientboundSetPassengersPacket sends, got " + patched);
        return true;
    }

    // =========================================================================
    // 9. PacketFixer: Config bounded limits (16M / 32M / 256K / varInt21=4)
    // =========================================================================
    static boolean patchPacketFixerConfig(ClassNode cn) {
        boolean changed = false;

        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC) {
                AbstractInsnNode prev = prevReal(fi);
                if (fi.name.equals("allSizesUnlimited") && prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    clinit.instructions.set(prev, new InsnNode(Opcodes.ICONST_0));
                    changed = true;
                } else if (fi.name.equals("nbtMaxSize") && prev instanceof LdcInsnNode l && Long.valueOf(2097152L).equals(l.cst)) {
                    l.cst = 16777216L;
                    changed = true;
                } else if (fi.name.equals("packetSize") && prev instanceof LdcInsnNode l && Integer.valueOf(1048576).equals(l.cst)) {
                    l.cst = 16777216;
                    changed = true;
                } else if (fi.name.equals("decoderSize") && prev instanceof LdcInsnNode l && Integer.valueOf(8388608).equals(l.cst)) {
                    l.cst = 33554432;
                    changed = true;
                } else if (fi.name.equals("chunkPacketData") && prev instanceof LdcInsnNode l && Integer.valueOf(2097152).equals(l.cst)) {
                    l.cst = 16777216;
                    changed = true;
                } else if (fi.name.equals("stringSize") && prev instanceof IntInsnNode ii && ii.operand == 32767) {
                    clinit.instructions.set(prev, new LdcInsnNode(262144));
                    changed = true;
                } else if (fi.name.equals("varInt21") && prev != null && prev.getOpcode() == Opcodes.ICONST_3) {
                    clinit.instructions.set(prev, new InsnNode(Opcodes.ICONST_4));
                    changed = true;
                }
            }
        }

        // Also cap the allSizesUnlimited==true branch in getters so existing properties files stay safe.
        String[][] caps = {
            {"getNbtMaxSize", "()J", "L", "16777216"},
            {"getPacketSize", "()I", "I", "16777216"},
            {"getDecoderSize", "()I", "I", "33554432"},
            {"getChunkPacketData", "()I", "I", "16777216"},
            {"getStringSize", "()I", "I", "262144"},
            {"getVarInt21Size", "()I", "I", "4"},
        };
        for (String[] spec : caps) {
            MethodNode m = reqMethod(cn, spec[0], spec[1]);
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc) {
                    if (spec[2].equals("L") && Long.valueOf(Long.MAX_VALUE).equals(ldc.cst)) {
                        ldc.cst = Long.parseLong(spec[3]);
                        changed = true;
                    } else if (spec[2].equals("I")) {
                        int val = Integer.parseInt(spec[3]);
                        if (Integer.valueOf(Integer.MAX_VALUE).equals(ldc.cst) || Integer.valueOf(327670000).equals(ldc.cst)) {
                            ldc.cst = val;
                            changed = true;
                        }
                    }
                }
            }
        }
        return changed;
    }

    // =========================================================================
    // 10. Fzzy-Effects-Suite (Wave-2 Spark profile sHkhBqqsyk)
    // =========================================================================
    static boolean patchFzzyCondSupplier(ClassNode cn) {
        if (hasField(cn, "oalgo$cachedVal", "Ljava/lang/Boolean;")) return false;
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE, "oalgo$cachedVal", "Ljava/lang/Boolean;", null);
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE, "oalgo$expiresMs", "J", null);

        MethodNode m = reqMethod(cn, "get", "()Ljava/lang/Boolean;");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lNonNull = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$cachedVal", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$expiresMs", "J"));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.LONG, "java/lang/Boolean"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "condition", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/NullPointerException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Condition supplier returned null"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/NullPointerException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, Opcodes.LONG, "java/lang/Boolean", "java/lang/Boolean"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$cachedVal", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new LdcInsnNode(100L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$expiresMs", "J"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchModBlockTickers(ClassNode cn) {
        String dName = "oalgo$dispatchSpecial";
        String dDesc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V";
        if (hasMethod(cn, dName, dDesc)) return false;

        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$specialPairs", "[Ljava/lang/Object;", null);

        // Rebuild interleaved [pred0, prov0, pred1, prov1, ...] into a single volatile reference.
        MethodNode mReb = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$rebuildSpecial", "()V", null, null);
        {
            InsnList il = mReb.instructions;
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "REGISTERED_SPECIAL", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/Set", "[Ljava/lang/Object;", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/Set", "[Ljava/lang/Object;", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$specialPairs", "[Ljava/lang/Object;"));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mReb);

        MethodNode mDisp = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, dName, dDesc, null, null);
        {
            InsnList il = mDisp.instructions;
            LabelNode lHave = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$specialPairs", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$rebuildSpecial", "()V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$specialPairs", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lHave);
            il.add(new FrameNode(Opcodes.F_NEW, 5,
                new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "[Ljava/lang/Object;"},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "[Ljava/lang/Object;",
                    Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Predicate"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "einstein/subtle_effects/util/BlockTickerProvider"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "einstein/subtle_effects/util/BlockTickerProvider",
                "apply", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;"
                + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V", true));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "[Ljava/lang/Object;",
                    Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new org.objectweb.asm.tree.IincInsnNode(6, 2));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 7,
                new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "[Ljava/lang/Object;",
                    Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(mDisp);

        // Rebuild snapshot at end of init() and after register(Predicate, ...).
        MethodNode mInit = reqMethod(cn, "init", "()V");
        int initRet = 0;
        for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                mInit.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$rebuildSpecial", "()V", false));
                initRet++;
            }
        }
        MethodNode mReg = reqMethod(cn, "register",
            "(Ljava/util/function/Predicate;Ljava/util/function/Supplier;Leinstein/subtle_effects/util/BlockTickerProvider;)V");
        int regPut = 0;
        for (AbstractInsnNode n = mReg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("put")) {
                AbstractInsnNode pop = nextReal(mi);
                mReg.instructions.insert(pop, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$rebuildSpecial", "()V", false));
                regPut++;
                break;
            }
        }
        if (initRet < 1 || regPut != 1) {
            throw new IllegalStateException("ModBlockTickers mismatch: initRet=" + initRet + " regPut=" + regPut);
        }
        return true;
    }

    static boolean patchSubtleClientLevelMixin(ClassNode cn) {
        MethodNode m = reqMethod(cn, "animateTick",
            "(IIIILnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/block/Block;"
            + "Lnet/minecraft/core/BlockPos$MutableBlockPos;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$dispatchSpecial")) return false;
        }
        int fluidFixed = 0, specialFixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("getFluidState")
                && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;")) {
                AbstractInsnNode loadPos = prevReal(mi);
                AbstractInsnNode loadThis = prevReal(loadPos);
                if (loadThis instanceof VarInsnNode lt && lt.getOpcode() == Opcodes.ALOAD && lt.var == 0
                    && loadPos instanceof VarInsnNode lp && lp.getOpcode() == Opcodes.ALOAD && lp.var == 9) {
                    m.instructions.insertBefore(loadThis, new VarInsnNode(Opcodes.ALOAD, 10));
                    m.instructions.insertBefore(loadThis, new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/level/block/state/BlockState", "getFluidState",
                        "()Lnet/minecraft/world/level/material/FluidState;", false));
                    m.instructions.remove(loadThis);
                    m.instructions.remove(loadPos);
                    m.instructions.remove(mi);
                    fluidFixed++;
                }
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("einstein/subtle_effects/init/ModBlockTickers")
                && fi.name.equals("REGISTERED_SPECIAL")) {
                AbstractInsnNode l0 = nextReal(fi);
                AbstractInsnNode l10 = nextReal(l0);
                AbstractInsnNode l9 = nextReal(l10);
                AbstractInsnNode l5 = nextReal(l9);
                AbstractInsnNode indy = nextReal(l5);
                AbstractInsnNode fe = nextReal(indy);
                if (!(fe instanceof MethodInsnNode fm) || !fm.name.equals("forEach")) {
                    throw new IllegalStateException("Unexpected REGISTERED_SPECIAL.forEach sequence");
                }
                nxt = fe.getNext();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 10));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 9));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "einstein/subtle_effects/init/ModBlockTickers",
                    "oalgo$dispatchSpecial",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/BlockState;"
                    + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V", false));
                m.instructions.insertBefore(fi, rep);
                AbstractInsnNode[] kill = {fi, l0, l10, l9, l5, indy, fe};
                for (AbstractInsnNode k : kill) m.instructions.remove(k);
                specialFixed++;
            }
            n = nxt;
        }
        if (fluidFixed != 1 || specialFixed != 1) {
            throw new IllegalStateException("ClientLevelMixin mismatch: fluid=" + fluidFixed + " special=" + specialFixed);
        }
        return true;
    }

    static boolean patchGeyserManager(ClassNode cn) {
        if (hasMethod(cn, "oalgo$legacyNextDouble", "(J)D")) return false;

        // Bit-exact match with LegacyRandomSource(seed).nextDouble() without allocating RandomSource/AtomicLong.
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$legacyNextDouble", "(J)D", null, null);
        {
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new LdcInsnNode(0x5DEECE66DL));
            il.add(new InsnNode(Opcodes.LXOR));
            il.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
            il.add(new InsnNode(Opcodes.LAND));
            il.add(new LdcInsnNode(0x5DEECE66DL));
            il.add(new InsnNode(Opcodes.LMUL));
            il.add(new LdcInsnNode(0xBL));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
            il.add(new InsnNode(Opcodes.LAND));
            il.add(new VarInsnNode(Opcodes.LSTORE, 2)); // s1
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 22));
            il.add(new InsnNode(Opcodes.LUSHR));
            il.add(new InsnNode(Opcodes.L2I));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 27));
            il.add(new InsnNode(Opcodes.LSHL));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new LdcInsnNode(0x5DEECE66DL));
            il.add(new InsnNode(Opcodes.LMUL));
            il.add(new LdcInsnNode(0xBL));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new LdcInsnNode(0xFFFFFFFFFFFFL));
            il.add(new InsnNode(Opcodes.LAND));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 21));
            il.add(new InsnNode(Opcodes.LUSHR));
            il.add(new InsnNode(Opcodes.L2I));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LADD));
            il.add(new InsnNode(Opcodes.L2D));
            il.add(new LdcInsnNode(0x1.0p-53));
            il.add(new InsnNode(Opcodes.DMUL));
            il.add(new InsnNode(Opcodes.DRETURN));
        }
        cn.methods.add(h);

        MethodNode m = reqMethod(cn, "tick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;)V");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode(), lChk = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        final String GT = "einstein/subtle_effects/ticking/tickers/geyser/GeyserType";
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "$j25$get$0", "()[L" + GT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/core/BlockPos", "[L" + GT + ";", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, GT, "isNetherOnly", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lChk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/Level",
            "NETHER", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lChk));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lChk);
        il.add(new FrameNode(Opcodes.F_NEW, 7,
            new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/core/BlockPos", "[L" + GT + ";", Opcodes.INTEGER, Opcodes.INTEGER, GT},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getSeed", "(Lnet/minecraft/core/BlockPos;)J", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GT, "ordinal", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LMUL));
        il.add(new VarInsnNode(Opcodes.LSTORE, 7)); // seed
        il.add(new VarInsnNode(Opcodes.LLOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$legacyNextDouble", "(J)D", false));
        il.add(new LdcInsnNode(1.0E-4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, GT, "spawnChance", "Lme/fzzyhmstrs/fzzy_config/validation/ValidatedField;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "me/fzzyhmstrs/fzzy_config/validation/ValidatedField",
            "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        // Rare hit (<0.01%): allocate LegacyRandomSource and consume 1 nextDouble for exact RNG parity.
        il.add(new VarInsnNode(Opcodes.LLOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/RandomSource",
            "create", "(J)Lnet/minecraft/util/RandomSource;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextDouble", "()D", true));
        il.add(new InsnNode(Opcodes.POP2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "einstein/subtle_effects/ticking/tickers/geyser/GeyserTicker",
            "trySpawn", "(L" + GT + ";Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V", false));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, 7,
            new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/core/BlockPos", "[L" + GT + ";", Opcodes.INTEGER, Opcodes.INTEGER, GT},
            0, new Object[0]));
        il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/core/BlockPos", "[L" + GT + ";", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchBaseWaterfallParticle(ClassNode cn) {
        MethodNode m = reqMethod(cn, "tick", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("removed")) return false;
        }
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lNotGround = new LabelNode(), lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/particle/SingleQuadParticle", "tick", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "removed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "onGround", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotGround));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "remove", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNotGround);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        // Throttle ClientLevel.getFluidState(pos) to every 4 ticks (tick 0, 4, 8, ...).
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "age", "I"));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "x", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "y", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "z", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
            "set", "(DDD)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
            "getFluidState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "remove", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchWaterfallCloud(ClassNode cn) {
        MethodNode m = reqMethod(cn, "tick", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("removed")) return false;
        }
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "einstein/subtle_effects/particle/BaseWaterfallParticle", "tick", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "removed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sprites", "Lnet/minecraft/client/particle/SpriteSet;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setSpriteFromAge", "(Lnet/minecraft/client/particle/SpriteSet;)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    public static void main(String[] args) throws Exception {
        // args: <tag> <in_class> <out_class>
        if (args.length != 3) throw new IllegalArgumentException("Expected 3 args");
        String tag = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        ClassNode cn = readClass(inPath);
        boolean changed;
        switch (tag) {
            case "ft_listener" -> changed = patchFtListener(cn);
            case "ft_handler" -> changed = patchFtHandler(cn);
            case "spel_stripe" -> changed = patchBlockStripe(cn);
            case "ld_cat_goal" -> changed = patchPetEatGoal(cn, "cat", "Lnet/minecraft/world/entity/animal/feline/Cat;", "CAT");
            case "ld_dog_goal" -> changed = patchPetEatGoal(cn, "dog", "Lnet/minecraft/world/entity/animal/wolf/Wolf;", "DOG");
            case "ld_beg_goal" -> changed = patchBegAtBowlGoal(cn);
            case "ld_leaves" -> changed = patchFallingLeaves(cn);
            case "ld_living_renderer" -> changed = patchFarmLivingEntityRenderer(cn);
            case "ava_clock" -> changed = patchInfinityClock(cn);
            case "nour_helper" -> changed = patchNourishedHelper(cn);
            case "nour_client" -> changed = patchNourishedClientEvents(cn);
            case "comp_biome" -> changed = patchBiomeUtils(cn);
            case "sr_player" -> changed = patchSkinRestorer(cn);
            case "pf_config" -> changed = patchPacketFixerConfig(cn);
            case "fz_cond_sup" -> changed = patchFzzyCondSupplier(cn);
            case "se_block_tickers" -> changed = patchModBlockTickers(cn);
            case "se_client_level" -> changed = patchSubtleClientLevelMixin(cn);
            case "se_geyser" -> changed = patchGeyserManager(cn);
            case "se_base_waterfall" -> changed = patchBaseWaterfallParticle(cn);
            case "se_waterfall_cloud" -> changed = patchWaterfallCloud(cn);
            default -> throw new IllegalArgumentException("Unknown tag: " + tag);
        }
        if (changed) {
            byte[] out = writeAndVerify(cn);
            Files.write(outPath, out);
            System.out.println("PATCHED " + tag + " " + cn.name + " (" + out.length + " B)");
        } else {
            System.out.println("ALREADY " + tag + " " + cn.name);
        }
    }
}
"""


def deflate_size(data: bytes, level: int = 6) -> int:
    co = zlib.compressobj(level, zlib.DEFLATED, -15)
    return len(co.compress(data) + co.flush())


def strip_png_metadata(data: bytes) -> tuple[bytes, int]:
    """Strip non-essential PNG ancillary chunks losslessly; returns (new_bytes, raw_bytes_removed)."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return data, 0
    pos = 8
    kept = bytearray(data[:8])
    stripped = 0
    orig_idat = bytearray()
    new_idat = bytearray()
    while pos + 8 <= len(data):
        clen = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        end = pos + 12 + clen
        if end > len(data):
            return data, 0
        if ctype == b"IDAT":
            orig_idat.extend(data[pos + 8:pos + 8 + clen])
        if ctype in KEEP_PNG_CHUNKS:
            kept.extend(data[pos:end])
            if ctype == b"IDAT":
                new_idat.extend(data[pos + 8:pos + 8 + clen])
        else:
            stripped += end - pos
        pos = end
        if ctype == b"IEND":
            break
    if stripped == 0 or pos != len(data):
        return data, 0
    if orig_idat != new_idat:
        raise RuntimeError("PNG IDAT mismatch during lossless metadata strip")
    return bytes(kept), stripped


def compute_ogg_dedup_plan(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str], int]:
    """Remap duplicate .ogg paths inside assets/*/sounds.json to a single canonical path."""
    hmap: dict[str, list[tuple[str, int]]] = defaultdict(list)
    names = zf.namelist()
    for n in names:
        if n.startswith("assets/") and n.endswith(".ogg") and "/sounds/" in n:
            b = zf.read(n)
            hmap[hashlib.sha256(b).hexdigest()].append((n, len(b)))
    remap: dict[str, str] = {}
    remove_paths: set[str] = set()
    bytes_saved = 0
    for grp in hmap.values():
        if len(grp) < 2:
            continue
        grp.sort(key=lambda x: x[0])
        canon_path, size = grp[0]
        _, c_ns, _, c_rel = canon_path.split("/", 3)
        canon_id = f"{c_ns}:{c_rel[:-4]}"
        for dup_path, _ in grp[1:]:
            _, d_ns, _, d_rel = dup_path.split("/", 3)
            remap[f"{d_ns}:{d_rel[:-4]}"] = canon_id
            remove_paths.add(dup_path)
            bytes_saved += size
    if not remap:
        return {}, set(), 0

    json_repls: dict[str, bytes] = {}
    for n in names:
        if n.startswith("assets/") and n.endswith("/sounds.json"):
            raw = zf.read(n).decode("utf-8")
            obj = json.loads(raw)
            dirty = False
            for ev_spec in obj.values():
                if not isinstance(ev_spec, dict):
                    continue
                sounds = ev_spec.get("sounds")
                if not isinstance(sounds, list):
                    continue
                for idx, entry in enumerate(sounds):
                    if isinstance(entry, str) and entry in remap:
                        sounds[idx] = remap[entry]
                        dirty = True
                    elif isinstance(entry, dict) and entry.get("name") in remap:
                        entry["name"] = remap[entry["name"]]
                        dirty = True
            if dirty:
                json_repls[n] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    # Safety: only remove a dup path if ALL references across sounds.json are rewritten away.
    all_after = []
    for n in names:
        if n.startswith("assets/") and n.endswith("/sounds.json"):
            all_after.append(json_repls[n].decode("utf-8") if n in json_repls else zf.read(n).decode("utf-8"))
    joined = "\n".join(all_after)
    safe_remove: set[str] = set()
    for p in remove_paths:
        _, ns, _, rel = p.split("/", 3)
        sid = f"{ns}:{rel[:-4]}"
        if f'"{sid}"' not in joined:
            safe_remove.add(p)
    return json_repls, safe_remove, bytes_saved


def find_unreferenced_dup_png(jar_name: str, zf: zipfile.ZipFile) -> str | None:
    pair = DROP_DUP_PNG_CANDIDATES.get(jar_name)
    if not pair:
        return None
    dup_path, canon_path = pair
    names = set(zf.namelist())
    if dup_path not in names or canon_path not in names:
        return None
    if hashlib.sha256(zf.read(dup_path)).digest() != hashlib.sha256(zf.read(canon_path)).digest():
        return None
    needle = dup_path.encode("utf-8")
    stem = dup_path.rsplit("/", 1)[-1].encode("utf-8")
    for n in names:
        if n.endswith((".toml", ".mcmeta", ".json", ".class", ".cfg", ".txt")):
            b = zf.read(n)
            if needle in b or stem in b:
                return None
    return dup_path


def compile_helper(tmp_dir: Path, asm_cp: str) -> tuple[str, Path]:
    javac, java = find_java_tools()
    java_file = tmp_dir / "PatchOptQolMisc.java"
    java_file.write_text(JAVA_SRC, encoding="utf-8")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(tmp_dir), str(java_file)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, tmp_dir


def resolve_targets(args_list: list[str], mods_flag: str | None) -> list[Path]:
    roots: list[str] = []
    if mods_flag:
        roots.append(mods_flag)
    roots.extend(args_list)
    if not roots:
        raise ValueError("Specify --mods <dir> or jar/directory path(s).")
    found: dict[str, Path] = {}
    for r in roots:
        p = Path(r)
        if p.is_file() and p.name in ALL_TARGET_JARS:
            found[p.name] = p
        elif p.is_dir():
            for jname in ALL_TARGET_JARS:
                cand = p / jname
                if cand.is_file():
                    found[jname] = cand
    return [found[k] for k in sorted(found)]


def process_jar(
    jar_path: Path,
    apply_mode: bool,
    java_exe: str,
    asm_cp: str,
    helper_dir: Path,
    work_dir: Path,
) -> tuple[bool, list[str]]:
    jname = jar_path.name
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in zf.namelist():
            if is_signature_entry(name):
                notes.append(f"SKIP_SIGNED {jname}")
                return False, notes

        replacements: dict[str, bytes] = {}
        removals: set[str] = set()

        # 1) ASM bytecode patches
        asm_entries = ASM_SPEC.get(jname, [])
        for tag, cls_path in asm_entries:
            if cls_path not in zf.namelist():
                raise FileNotFoundError(f"Missing {cls_path} in {jname}")
            in_cls = work_dir / f"{tag}.in.class"
            out_cls = work_dir / f"{tag}.out.class"
            in_cls.write_bytes(zf.read(cls_path))
            if out_cls.exists():
                out_cls.unlink()
            cp = f"{helper_dir}{os.pathsep}{asm_cp}"
            proc = subprocess.run(
                [java_exe, "-cp", cp, "PatchOptQolMisc", tag, str(in_cls), str(out_cls)],
                capture_output=True, text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"ASM failed for {jname}::{tag}:\n{proc.stdout}\n{proc.stderr}")
            line = proc.stdout.strip()
            if line.startswith("PATCHED "):
                replacements[cls_path] = out_cls.read_bytes()
                notes.append(f"ASM_PENDING {jname}::{tag}")
            elif line.startswith("ALREADY "):
                pass
            else:
                raise RuntimeError(f"Unexpected ASM output: {line}")

        # 2) Lossless PNG metadata strip
        if jname in PNG_META_JARS:
            png_count = 0
            png_raw_saved = 0
            png_zip_saved = 0
            for zi in zf.infolist():
                if zi.is_dir() or not zi.filename.lower().endswith(".png"):
                    continue
                orig = zf.read(zi.filename)
                stripped, raw_rm = strip_png_metadata(orig)
                if raw_rm <= 0:
                    continue
                if zi.compress_type == zipfile.ZIP_STORED:
                    saves = len(stripped) < len(orig)
                    saved_est = len(orig) - len(stripped)
                else:
                    new_z = deflate_size(stripped, 6)
                    orig_z = deflate_size(orig, 6)
                    saves = new_z < orig_z
                    saved_est = orig_z - new_z
                if saves:
                    replacements[zi.filename] = stripped
                    png_count += 1
                    png_raw_saved += raw_rm
                    png_zip_saved += saved_est
            if png_count > 0:
                notes.append(f"PNG_META {jname}: {png_count} files, raw=-{png_raw_saved}B, est_zip=-{png_zip_saved}B")

        # 3) LetsDo dup OGG remapping
        if jname in OGG_DEDUP_JARS:
            json_repls, ogg_rm, ogg_saved = compute_ogg_dedup_plan(zf)
            if ogg_rm:
                replacements.update(json_repls)
                removals.update(ogg_rm)
                notes.append(f"OGG_DEDUP {jname}: {len(ogg_rm)} dup files (-{ogg_saved}B), {len(json_repls)} sounds.json")

        # 4) Proven-unreferenced dup PNG
        dup_png = find_unreferenced_dup_png(jname, zf)
        if dup_png:
            removals.add(dup_png)
            notes.append(f"DUP_PNG {jname}: drop unreferenced {dup_png}")

    pending = bool(replacements or removals)
    if not pending:
        return False, notes
    if not apply_mode:
        return True, notes

    tmp_jar = jar_path.with_name(jar_path.name + ".opt_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    if info.filename in removals or info.filename in seen:
                        continue
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.internal_attr = info.internal_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.extra = b""
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_jar)
        # Verify entry count and non-replaced CRCs match 1:1.
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "r") as znew:
            new_infos = {zi.filename: zi for zi in znew.infolist()}
            for zi in zin.infolist():
                if zi.filename in removals:
                    if zi.filename in new_infos:
                        raise RuntimeError(f"Removal failed: {zi.filename}")
                    continue
                nzi = new_infos.get(zi.filename)
                if nzi is None:
                    raise RuntimeError(f"Missing output entry: {zi.filename}")
                if zi.filename not in replacements and (nzi.file_size != zi.file_size or nzi.CRC != zi.CRC):
                    raise RuntimeError(f"CRC drift on untouched entry: {zi.filename}")
        atomic_replace(tmp_jar, jar_path)
    except BaseException:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass
        raise
    return True, notes


def main() -> int:
    ap = argparse.ArgumentParser(description="Slice 10 QoL/misc OW2 ASM + lossless asset optimizer (MC 26.4)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patches are pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically")
    ap.add_argument("--mods", default=None, help="Directory containing target mod jars")
    ap.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x jar directory")
    ap.add_argument("targets", nargs="*", help="Target mods directory or jar path(s)")
    args = ap.parse_args()

    try:
        jars = resolve_targets(args.targets, args.mods)
        if not jars:
            print("No matching Slice 10 target jars found.", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="opt_qol_misc_") as td:
            tmp_dir = Path(td)
            helper_dir = tmp_dir / "helper"
            work_dir = tmp_dir / "work"
            helper_dir.mkdir()
            work_dir.mkdir()
            java_exe, _ = compile_helper(helper_dir, asm_cp)

            any_pending = False
            for jp in jars:
                changed, notes = process_jar(jp, args.apply, java_exe, asm_cp, helper_dir, work_dir)
                for line in notes:
                    print(line)
                if changed:
                    any_pending = True
                    print(f"{'APPLIED' if args.apply else 'PENDING'} {jp.name}")
                else:
                    print(f"OK {jp.name}")
        if args.check:
            return 1 if any_pending else 0
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
