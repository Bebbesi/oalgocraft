#!/usr/bin/env python3
"""Phase B performance, bugfix, and lossless asset patcher for Create-Suite-26.4.jar (MC 26.4).

Implements verified findings from opt-jar-a-3.md (OW2 ASM 9.x, ClassReader.accept(cn, 0),
ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY — never COMPUTE_FRAMES / EXPAND_FRAMES,
explicit FrameNodes on every new branch, CheckClassAdapter + BasicVerifier on every
transformed class, deterministic atomic ZIP output, ZIP_STORED preserved for nested JiJ jars):

Bytecode transforms (14 classes across Create, CreateCasing, CreateDieselGenerators,
create_mekanism_compat, CreatePowerLoader, LinkTablet, CreateNewAge, CreateTrainParts,
Aeronautics, Bits 'n' Bobs, CreateAddition):
  1. CreateCasing (Flywheel OFF on Vulkan -> EncasedCustomCogRenderer runs EVERY frame!):
     - EncasedCustomCogRenderer.getRotatedModel: replaces both String.replaceAll calls
       with a lazy synchronized IdentityHashMap<Block, PartialModel> cache (zero regex
       compile, zero registry/string/map lookup per frame).
     - EncasedCustomCogVisual.getCogModel (2x), WoodenShaftVisual.create,
       WoodenCogwheelBlockEntityVisual.create, WoodenCogwheelBlockEntityVisual$LargeCogVisual.<init>:
       replaces literal String.replaceAll -> String.replace(CharSequence, CharSequence).
  2. Create ScheduleRuntime.createPrediction: replaceAll("\\\\*", "") -> replace("*", "").
  3. CreateDieselGenerators GameEvents.lambda$loadLootTable$1: replaceAll("entities/", "") -> replace.
  4. create_mekanism_compat (6 remaining unpatched calls across 4 classes):
     Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction()).
  5. CreatePowerLoader ChunkLoadManager.onServerWorldTick:
     Guards level.dimension() == Level.OVERWORLD (fixes 47x multi-dim countdown bug on
     static savedChunksDiscardCountdown and skips 46 redundant unforceQueue checks/tick).
  6. LinkTablet DroppedTabletHandler: throttles SWEEP_INTERVAL 4L -> 20L in both
     oalgo$canSkipLevel and onLevelTick (80% reduction in 2x full-world entity scans).
  7. Create ContraptionCollider.collideEntities: replaces entity.getSelfAndPassengers().forEach(...)
     Stream allocation with zero-alloc recursive static helper oalgo$resetAboveGroundTickCount.
  8. CreateNewAge ReactorRodBlockEntity.tick: caches 5 CNAConfig.getServer().*.get() values
     with a 40-tick gameTime refresh helper (eliminates 2-5 boxed config reads/tick/rod).
  9. CreateTrainParts CatenaryNetwork.tickForeign: caches CTPServerConfig.ENERGY_PER_STRESS_UNIT
     per 20 ticks outside the per-node loop.
 10. Aeronautics LevititeCrystallizerManager.tick: O(1) empty fast-path when
     tickers.isEmpty() && queuedTickers.isEmpty(), plus single get() instead of containsKey+get.
 11. Create WaterEffectHandler.apply: replaces BlockPos.betweenClosedStream(AABB).forEach(...)
     with zero-stream BlockPos.betweenClosed(AABB) loop helper.
 12. Bits 'n' Bobs FlywheelBearingBlockEntity.addPropagationLocations: replaces 2x new BlockPos
     + betweenClosedStream + lambda with direct [-1..1]^3 edge loop (dx^2+dy^2+dz^2 == 2).
 13. CreateAddition WireGraphVerifier.onRead: replaces unconditional ChunkPos.unpack(long)
     with ChunkPos.getX(long)/getZ(long), allocating ChunkPos only inside the warn branch.
 14. Create VirtualChunkSource.lambda$getChunk$0: replaces ChunkPos.unpack(long) with
     ChunkPos.getX(long)/getZ(long).

Asset transforms (zero visual loss; keeps ALL referenced logoFile AND iconFile intact!):
  - Strips pure dev/source artifacts: .blend1 (5), .xcf (16), .bbmodel (5), .py (1).
  - Strips verified zero-reference dead entries: copycats_icon.webp, create_connected_icon.webp,
    6 truly unreferenced root/META-INF/logos PNGs, duplicate zero-ref
    assets/create_new_age_accumulators/textures/new_create_logo_background-overlay.png,
    and 5 unreferenced .ogg files.
  - Downscales oversized referenced logoFile/iconFile PNGs (max(w,h) > 256, e.g.
    simulated.png 2400x2400, aeronautics.png 1080x1080) to fit 256x256 RGBA (LANCZOS,
    optimize=True), keeping all TOML references intact.
  - Losslessly optimizes createbionics 1024x1024 organ_*.png ONLY (NO resize — pixel-art
    UV atlas; verifies identical RGBA SHA-256 before keeping).

Usage:
  py -B port/tools/patch_opt_create_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_opt_create_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_opt_create_26_4.py --mods <mods_dir_or_jar> --check [--asm-dir <path>]
  py -B port/tools/patch_opt_create_26_4.py --mods <mods_dir_or_jar> --apply [--asm-dir <path>]
Exit codes: 0 up-to-date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
MARKER_FIELD = "oalgo$optCreate26"
MARKER_BYTES = b"oalgo$optCreate26"
ICON_MAX_DIM = 256
MIN_ICON_SAVE_BYTES = 4096
MIN_LOSSLESS_SAVE_BYTES = 4096

# (mode, class_entry)
CLASS_SPECS: list[tuple[str, str]] = [
    ("cc_cog_renderer", "fr/iglee42/createcasing/blockEntities/renderers/EncasedCustomCogRenderer.class"),
    ("cc_cog_visual", "fr/iglee42/createcasing/blockEntities/visuals/EncasedCustomCogVisual.class"),
    ("cc_wood_shaft", "fr/iglee42/createcasing/blockEntities/visuals/WoodenShaftVisual.class"),
    ("cc_wood_cog", "fr/iglee42/createcasing/blockEntities/visuals/WoodenCogwheelBlockEntityVisual.class"),
    ("cc_wood_large_cog", "fr/iglee42/createcasing/blockEntities/visuals/WoodenCogwheelBlockEntityVisual$LargeCogVisual.class"),
    ("create_sched", "com/simibubi/create/content/trains/schedule/ScheduleRuntime.class"),
    ("cdg_loot", "com/jesz/createdieselgenerators/events/GameEvents.class"),
    ("cmc_openroot", "com/jarrettonesource/createmekanismcompat/assembly/MekanismAssemblyMoveTracker.class"),
    ("cmc_openroot", "com/jarrettonesource/createmekanismcompat/mixin/PacketPortableTeleporterTeleportMixin.class"),
    ("cmc_openroot", "com/jarrettonesource/createmekanismcompat/mixin/TransmitterContentsUpdateTagMixin.class"),
    ("cmc_openroot", "com/jarrettonesource/createmekanismcompat/mounted/miner/scan/MountedMiningExecutor.class"),
    ("cpl_overworld", "com/hlysine/create_power_loader/content/ChunkLoadManager.class"),
    ("lt_throttle", "com/modpack/linktablet/compat/DroppedTabletHandler.class"),
    ("create_collider", "com/simibubi/create/content/contraptions/ContraptionCollider.class"),
    ("cna_rod_cfg", "org/antarcticgardens/cna/content/nuclear/reactor/rod/ReactorRodBlockEntity.class"),
    ("ctp_cat_cfg", "com/tiestoettoet/create_train_parts/content/trains/catenary/CatenaryNetwork.class"),
    ("aero_levitite", "dev/eriksonn/aeronautics/api/levitite_blend_crystallization/LevititeCrystallizerManager.class"),
    ("create_water", "com/simibubi/create/impl/effect/WaterEffectHandler.class"),
    ("bnb_flywheel", "com/kipti/bnb/content/kinetics/flywheel_bearing/FlywheelBearingBlockEntity.class"),
    ("ca_wire_ver", "com/mrh0/createaddition/energy/network/WireGraphVerifier.class"),
    ("create_vchunk", "com/simibubi/create/foundation/virtualWorld/VirtualChunkSource.class"),
    ("create_rvc_replay", "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer.class"),
    ("catnip_ssbb", "net/createmod/catnip/api/client/render/ShadeSeparatingSuperByteBuffer.class"),
]

# Verified zero-reference dev/source/dead files (checked against classes, JSON, TOML).
STRIP_EXACT_ENTRIES: frozenset[str] = frozenset({
    "copycats_icon.webp",
    "create_connected_icon.webp",
    "META-INF/logos/createsifter_logo.png",
    "META-INF/logos/create_mechanical_extruder_logo.png",
    "text_logo.png",
    "META-INF/logos/mechanicals_logo.png",
    "copycats_icon_borderless.png",
    "copycats_icon_bordered.png",
    "assets/create_new_age_accumulators/textures/new_create_logo_background-overlay.png",
    "assets/simulated/sounds/gui/contraption_diagram/loop.ogg",
    "assets/simulated/sounds/block/linked_typewriter/carriage_slide.ogg",
    "assets/electroenergetics/sounds/trip.ogg",
    "assets/simulated/sounds/item/plunger_launcher/rattle.ogg",
    "assets/simulated/sounds/item/spring/boing.ogg",
})

STRIP_DEV_EXTS: tuple[str, ...] = (".blend1", ".xcf", ".bbmodel", ".py")

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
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
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptCreate26 {
    static final String MARKER = "oalgo$optCreate26";
    static final String STR_REPLACE_ALL = "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;";
    static final String STR_REPLACE = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
    static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode firstReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() == -1) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() == -1) n = n.getPrevious();
        return n;
    }

    static int replaceLiteralReplaceAll(MethodNode mn, String matchRegex, String newLit) {
        int count = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/lang/String")
                    && mi.name.equals("replaceAll")
                    && mi.desc.equals(STR_REPLACE_ALL)) {
                AbstractInsnNode p2 = prevReal(mi.getPrevious()); // replacement ""
                AbstractInsnNode p1 = p2 != null ? prevReal(p2.getPrevious()) : null; // regex
                if (p1 instanceof LdcInsnNode l1 && matchRegex.equals(l1.cst)
                        && p2 instanceof LdcInsnNode l2 && l2.cst instanceof String) {
                    if (newLit != null) l1.cst = newLit;
                    mi.name = "replace";
                    mi.desc = STR_REPLACE;
                    count++;
                }
            }
        }
        return count;
    }

    // 1a. EncasedCustomCogRenderer: cache Block -> PartialModel + replaceAll->replace
    static boolean patchCogRenderer(ClassNode cn) {
        boolean changed = false;
        String owner = cn.name;
        if (!hasField(cn, "oalgo$smallCogCache")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$smallCogCache", "Ljava/util/Map;", null, null));
            changed = true;
        }
        if (!hasField(cn, "oalgo$largeCogCache")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$largeCogCache", "Ljava/util/Map;", null, null));
            changed = true;
        }
        String helperDesc = "(Lnet/minecraft/world/level/block/state/BlockState;Z)Ldev/engine_room/flywheel/lib/model/baked/PartialModel;";
        if (!hasMethod(cn, "oalgo$lookupCogPartial", helperDesc)) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$lookupCogPartial", helperDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lCacheReady = new LabelNode();
            LabelNode lSmallMap = new LabelNode();
            LabelNode lAfterMap = new LabelNode();
            LabelNode lMiss = new LabelNode();
            LabelNode lSmallLookup = new LabelNode();
            LabelNode lAfterLookup = new LabelNode();
            LabelNode lReturn = new LabelNode();

            // var0 = BlockState, var1 = boolean large, var2 = Block, var3 = Map, var4 = PartialModel
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$smallCogCache", "Ljava/util/Map;"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCacheReady));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                "(Ljava/util/Map;)Ljava/util/Map;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$smallCogCache", "Ljava/util/Map;"));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                "(Ljava/util/Map;)Ljava/util/Map;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$largeCogCache", "Ljava/util/Map;"));

            il.add(lCacheReady);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER, "net/minecraft/world/level/block/Block"
            }, 0, new Object[]{}));

            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSmallMap));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$largeCogCache", "Ljava/util/Map;"));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterMap));

            il.add(lSmallMap);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$smallCogCache", "Ljava/util/Map;"));

            il.add(lAfterMap);
            il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/util/Map"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/engine_room/flywheel/lib/model/baked/PartialModel"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
                "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER,
                "net/minecraft/world/level/block/Block", "java/util/Map",
                "dev/engine_room/flywheel/lib/model/baked/PartialModel"
            }, 0, new Object[]{}));

            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSmallLookup));
            // large branch
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/iglee42/createcasing/registries/EncasedPartialModels",
                "SHAFTLESS_LARGE_COGS_MODELS", "Ljava/util/Map;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
                "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "fr/iglee42/createcasing/blocks/customs/EncasedCustomCogwheelBlock"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "fr/iglee42/createcasing/blocks/customs/EncasedCustomCogwheelBlock",
                "getCogwheel", "()Ljava/util/function/Supplier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier",
                "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry",
                "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
                "getPath", "()Ljava/lang/String;", false));
            il.add(new LdcInsnNode("_large_cogwheel"));
            il.add(new LdcInsnNode(""));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "replace", STR_REPLACE, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/engine_room/flywheel/lib/model/baked/PartialModel"));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterLookup));

            // small branch
            il.add(lSmallLookup);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/iglee42/createcasing/registries/EncasedPartialModels",
                "SHAFTLESS_COGS_MODELS", "Ljava/util/Map;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
                "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "fr/iglee42/createcasing/blocks/customs/EncasedCustomCogwheelBlock"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "fr/iglee42/createcasing/blocks/customs/EncasedCustomCogwheelBlock",
                "getCogwheel", "()Ljava/util/function/Supplier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier",
                "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry",
                "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
                "getPath", "()Ljava/lang/String;", false));
            il.add(new LdcInsnNode("_cogwheel"));
            il.add(new LdcInsnNode(""));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "replace", STR_REPLACE, false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/engine_room/flywheel/lib/model/baked/PartialModel"));

            il.add(lAfterLookup);
            il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1,
                new Object[]{"dev/engine_room/flywheel/lib/model/baked/PartialModel"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lReturn));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lReturn);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.maxLocals = 5;
            h.maxStack = 6;
            cn.methods.add(h);
            changed = true;
        }

        MethodNode mn = requireMethod(cn, "getRotatedModel",
            "(Lcom/simibubi/create/content/kinetics/simpleRelays/SimpleKineticBlockEntity;Lnet/minecraft/world/level/block/state/BlockState;)Lnet/createmod/catnip/api/client/render/SuperByteBuffer;");
        boolean already = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.name.equals("oalgo$lookupCogPartial")) {
                already = true;
                break;
            }
        }
        if (!already) {
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            InsnList il = mn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "large", "Z"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$lookupCogPartial", helperDesc, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/iglee42/createcasing/blocks/customs/EncasedCustomCogwheelBlock",
                "AXIS", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction$Axis"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction$AxisDirection",
                "POSITIVE", "Lnet/minecraft/core/Direction$AxisDirection;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction",
                "fromAxisAndDirection", "(Lnet/minecraft/core/Direction$Axis;Lnet/minecraft/core/Direction$AxisDirection;)Lnet/minecraft/core/Direction;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/simibubi/create/foundation/render/CachedBuffers",
                "partialFacingVertical",
                "(Ldev/engine_room/flywheel/lib/model/baked/PartialModel;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Lcom/simibubi/create/foundation/render/CreateSuperByteBuffer;",
                false));
            il.add(new InsnNode(Opcodes.ARETURN));
            mn.maxLocals = 3;
            mn.maxStack = 5;
            changed = true;
        }
        addMarker(cn);
        return changed;
    }

    // 1b..3: Simple replaceAll -> replace
    static boolean patchSimpleReplaceAll(ClassNode cn, String mName, String mDesc, String regex, String lit) {
        MethodNode mn = requireMethod(cn, mName, mDesc);
        int n = replaceLiteralReplaceAll(mn, regex, lit);
        addMarker(cn);
        return n > 0;
    }

    static boolean patchMultiReplaceAll(ClassNode cn, String mName, String mDesc, String[] regexes) {
        MethodNode mn = requireMethod(cn, mName, mDesc);
        int total = 0;
        for (String r : regexes) total += replaceLiteralReplaceAll(mn, r, null);
        addMarker(cn);
        return total > 0;
    }

    // 4. Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction())
    static boolean patchOpenRoot(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(TX)
                        && mi.name.equals("openRoot")
                        && mi.desc.equals("()L" + TX + ";")) {
                    mn.instructions.insertBefore(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                    mi.name = "open";
                    mi.desc = "(L" + TX_CTX + ";)L" + TX + ";";
                    count++;
                }
                insn = next;
            }
        }
        addMarker(cn);
        return count > 0;
    }

    // 5. ChunkLoadManager.onServerWorldTick: only run on Level.OVERWORLD (fixes 47x dim bug!)
    static boolean patchChunkLoadManager(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onServerWorldTick",
            "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Pre;)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/level/Level")
                    && fi.name.equals("OVERWORLD")) {
                addMarker(cn);
                return false;
            }
        }
        // Insert right after the initial `if (event.getLevel().isClientSide()) return;`
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.name.equals("getServer")) {
                anchor = prevReal(insn.getPrevious()); // getLevel()
                anchor = prevReal(anchor.getPrevious()); // aload_0
                break;
            }
        }
        if (anchor == null) throw new IllegalStateException("Could not find anchor in ChunkLoadManager.onServerWorldTick");
        LabelNode lContinue = new LabelNode();
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Pre",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/Level",
            "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        add.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lContinue));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(lContinue);
        add.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(anchor, add);
        addMarker(cn);
        return true;
    }

    // 6. DroppedTabletHandler: throttle 4L -> 20L in oalgo$canSkipLevel and onLevelTick
    static boolean patchDroppedTablet(ClassNode cn) {
        int changed = 0;
        for (String name : new String[]{"oalgo$canSkipLevel", "onLevelTick"}) {
            for (MethodNode mn : cn.methods) {
                if (!mn.name.equals(name)) continue;
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof LdcInsnNode li && Long.valueOf(4L).equals(li.cst)) {
                        AbstractInsnNode nx = firstReal(insn.getNext());
                        if (nx != null && nx.getOpcode() == Opcodes.LREM) {
                            li.cst = Long.valueOf(20L);
                            changed++;
                        }
                    }
                }
            }
        }
        addMarker(cn);
        return changed > 0;
    }

    // 7. ContraptionCollider: replace entity.getSelfAndPassengers().forEach(lambda$collideEntities$4)
    static boolean patchContraptionCollider(ClassNode cn) {
        boolean changed = false;
        String owner = cn.name;
        String helperDesc = "(Lnet/minecraft/world/entity/Entity;)V";
        if (!hasMethod(cn, "oalgo$resetAboveGroundTickCount", helperDesc)) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$resetAboveGroundTickCount", helperDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lNotSp = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            // var0 = Entity, var1 = List<Entity>, var2 = int i, var3 = int n
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotSp));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
                "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, "net/minecraft/server/network/ServerGamePacketListenerImpl",
                "aboveGroundTickCount", "I"));

            il.add(lNotSp);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
                "isVehicle", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
                "getPassengers", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                "net/minecraft/world/entity/Entity", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get",
                "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$resetAboveGroundTickCount", helperDesc, false));
            il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_CHOP, 3, null, 0, null));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxLocals = 4;
            h.maxStack = 2;
            cn.methods.add(h);
            changed = true;
        }
        MethodNode mn = requireMethod(cn, "collideEntities",
            "(Lcom/simibubi/create/content/contraptions/AbstractContraptionEntity;)V");
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/entity/Entity")
                    && mi.name.equals("getSelfAndPassengers")
                    && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                AbstractInsnNode indy = firstReal(mi.getNext());
                AbstractInsnNode forEach = indy != null ? firstReal(indy.getNext()) : null;
                if (indy instanceof InvokeDynamicInsnNode && forEach instanceof MethodInsnNode fe
                        && fe.owner.equals("java/util/stream/Stream") && fe.name.equals("forEach")) {
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, owner, "oalgo$resetAboveGroundTickCount", helperDesc, false));
                    mn.instructions.remove(indy);
                    mn.instructions.remove(forEach);
                    changed = true;
                    break;
                }
            }
        }
        addMarker(cn);
        return changed;
    }

    // 8. ReactorRodBlockEntity: cache 5 CNAConfig.getServer().*.get() values for 40 ticks
    static boolean patchReactorRod(ClassNode cn) {
        boolean changed = false;
        String owner = cn.name;
        String srvCfg = "org/antarcticgardens/cna/config/ServerConfig";
        String cv = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
        if (!hasField(cn, "oalgo$cfgLastTime")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgLastTime", "J", null, Long.valueOf(Long.MIN_VALUE)));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgOverheatMult", "D", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgRodHeat", "D", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgRodHeatLoss", "D", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgRadExplScale", "F", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgOverheatExplMult", "F", null, null));
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$ensureCfg", "(Lnet/minecraft/world/level/Level;)V")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$ensureCfg", "(Lnet/minecraft/world/level/Level;)V", null, null);
            InsnList il = m.instructions;
            LabelNode lRefresh = new LabelNode();
            LabelNode lDone = new LabelNode();
            // var0 = Level, var1-2 = now, var3-4 = last, var5 = ServerConfig
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cfgLastTime", "J"));
            il.add(new VarInsnNode(Opcodes.LSTORE, 3));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.LLOAD, 3));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRefresh));
            il.add(new VarInsnNode(Opcodes.LLOAD, 3));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRefresh));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.LLOAD, 3));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new LdcInsnNode(Long.valueOf(40L)));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLT, lDone));

            il.add(lRefresh);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/level/Level", Opcodes.LONG, Opcodes.LONG
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cfgLastTime", "J"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/antarcticgardens/cna/config/CNAConfig",
                "getServer", "()L" + srvCfg + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            String[][] flds = {
                {"overheatingMultiplier", "oalgo$cfgOverheatMult", "D"},
                {"nuclearReactorRodHeat", "oalgo$cfgRodHeat", "D"},
                {"nuclearReactorRodHeatLoss", "oalgo$cfgRodHeatLoss", "D"},
                {"radiationDamageExplosionScale", "oalgo$cfgRadExplScale", "F"},
                {"reactorOverheatExplosionMultiplier", "oalgo$cfgOverheatExplMult", "F"},
            };
            for (String[] f : flds) {
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, srvCfg, f[0], "L" + cv + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cv, "get", "()Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
                if (f[2].equals("D")) {
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
                } else {
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "floatValue", "()F", false));
                }
                il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, f[1], f[2]));
            }
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/level/Level", Opcodes.LONG, Opcodes.LONG
            }, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            m.maxLocals = 6;
            m.maxStack = 4;
            cn.methods.add(m);
            changed = true;
        }
        // Fix frame in lRefresh: locals are [Level, long, long] -> length 3 with 2 longs = 3 slots
        for (MethodNode m : cn.methods) {
            if (m.name.equals("oalgo$ensureCfg")) {
                for (AbstractInsnNode n : m.instructions) {
                    if (n instanceof FrameNode fn && fn.type == Opcodes.F_FULL) {
                        fn.local = new ArrayList<>(List.of("net/minecraft/world/level/Level", Opcodes.LONG, Opcodes.LONG));
                        break;
                    }
                }
            }
        }
        MethodNode tick = requireMethod(cn, "tick",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/block/state/BlockState;)V");
        boolean hasEnsure = false;
        for (AbstractInsnNode n : tick.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$ensureCfg")) { hasEnsure = true; break; }
        }
        if (!hasEnsure) {
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$ensureCfg", "(Lnet/minecraft/world/level/Level;)V", false));
            tick.instructions.insert(pre);
            changed = true;
        }
        // Replace each `getfield ServerConfig.<f>; invokevirtual ConfigValue.get; checkcast Double; invokevirtual doubleValue/floatValue`
        // Note: also drop the preceding `aload 4` or `invokestatic CNAConfig.getServer()`.
        for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.owner.equals(srvCfg)) {
                String targetFld = null, targetDesc = null;
                switch (fi.name) {
                    case "overheatingMultiplier" -> { targetFld = "oalgo$cfgOverheatMult"; targetDesc = "D"; }
                    case "nuclearReactorRodHeat" -> { targetFld = "oalgo$cfgRodHeat"; targetDesc = "D"; }
                    case "nuclearReactorRodHeatLoss" -> { targetFld = "oalgo$cfgRodHeatLoss"; targetDesc = "D"; }
                    case "radiationDamageExplosionScale" -> { targetFld = "oalgo$cfgRadExplScale"; targetDesc = "F"; }
                    case "reactorOverheatExplosionMultiplier" -> { targetFld = "oalgo$cfgOverheatExplMult"; targetDesc = "F"; }
                }
                if (targetFld != null) {
                    AbstractInsnNode prev = prevReal(fi.getPrevious());
                    AbstractInsnNode g1 = firstReal(fi.getNext()); // ConfigValue.get
                    AbstractInsnNode g2 = g1 != null ? firstReal(g1.getNext()) : null; // checkcast Double
                    AbstractInsnNode g3 = g2 != null ? firstReal(g2.getNext()) : null; // doubleValue / floatValue
                    if (prev != null && g1 instanceof MethodInsnNode && g2 instanceof TypeInsnNode && g3 instanceof MethodInsnNode) {
                        next = g3.getNext();
                        tick.instructions.remove(prev);
                        tick.instructions.remove(g1);
                        tick.instructions.remove(g2);
                        tick.instructions.remove(g3);
                        tick.instructions.set(fi, new FieldInsnNode(Opcodes.GETSTATIC, owner, targetFld, targetDesc));
                        changed = true;
                    }
                }
            }
            insn = next;
        }
        addMarker(cn);
        return changed;
    }

    // 9. CatenaryNetwork.tickForeign: cache CTPServerConfig.ENERGY_PER_STRESS_UNIT for 20 ticks
    static boolean patchCatenary(ClassNode cn) {
        boolean changed = false;
        String owner = cn.name;
        if (!hasField(cn, "oalgo$cfgEnergyPerSuTick")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgEnergyPerSuTick", "J", null, Long.valueOf(Long.MIN_VALUE)));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$cfgEnergyPerSu", "D", null, null));
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$getEnergyPerSu", "(J)D")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getEnergyPerSu", "(J)D", null, null);
            InsnList il = m.instructions;
            LabelNode lRefresh = new LabelNode();
            LabelNode lRet = new LabelNode();
            // var0-1 = gameTime, var2-3 = last
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cfgEnergyPerSuTick", "J"));
            il.add(new VarInsnNode(Opcodes.LSTORE, 2));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRefresh));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new LdcInsnNode(Long.valueOf(Long.MIN_VALUE)));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRefresh));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new LdcInsnNode(Long.valueOf(20L)));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRet));

            il.add(lRefresh);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.LONG, Opcodes.LONG}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cfgEnergyPerSuTick", "J"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "com/tiestoettoet/create_train_parts/infrastructure/config/CTPServerConfig",
                "ENERGY_PER_STRESS_UNIT", "Lnet/neoforged/neoforge/common/ModConfigSpec$DoubleValue;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cfgEnergyPerSu", "D"));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cfgEnergyPerSu", "D"));
            il.add(new InsnNode(Opcodes.DRETURN));
            m.maxLocals = 4;
            m.maxStack = 4;
            cn.methods.add(m);
            changed = true;
        }
        MethodNode mn = requireMethod(cn, "tickForeign", "()V");
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("com/tiestoettoet/create_train_parts/infrastructure/config/CTPServerConfig")
                    && fi.name.equals("ENERGY_PER_STRESS_UNIT")) {
                AbstractInsnNode g1 = firstReal(fi.getNext());
                AbstractInsnNode g2 = g1 != null ? firstReal(g1.getNext()) : null;
                AbstractInsnNode g3 = g2 != null ? firstReal(g2.getNext()) : null;
                if (g1 instanceof MethodInsnNode && g2 instanceof TypeInsnNode && g3 instanceof MethodInsnNode) {
                    next = g3.getNext();
                    mn.instructions.remove(g1);
                    mn.instructions.remove(g2);
                    mn.instructions.remove(g3);
                    mn.instructions.insertBefore(fi, new VarInsnNode(Opcodes.LLOAD, 1));
                    mn.instructions.set(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$getEnergyPerSu", "(J)D", false));
                    changed = true;
                }
            }
            insn = next;
        }
        addMarker(cn);
        return changed;
    }

    // 10. LevititeCrystallizerManager.tick: empty fast-path + single Map.get
    static boolean patchLevitite(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;)V");
        String owner = cn.name;
        boolean already = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isEmpty")) { already = true; break; }
        }
        if (!already) {
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            InsnList il = mn.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lDoQueued = new LabelNode();
            // var0 = Level, var1 = List
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "tickers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "queuedTickers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "tickers", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDoQueued));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDoQueued));
            // Call LevititeBlendTicker.tick()Z directly via iterator loop (zero Predicate alloc!)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/level/Level", "java/util/List", "java/util/Iterator"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDoQueued));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/eriksonn/aeronautics/api/levitite_blend_crystallization/LevititeBlendTicker"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/eriksonn/aeronautics/api/levitite_blend_crystallization/LevititeBlendTicker",
                "tick", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDoQueued);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
                "net/minecraft/world/level/Level", "java/util/List"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "addQueued", "(Lnet/minecraft/world/level/Level;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            mn.maxLocals = 3;
            mn.maxStack = 2;
            addMarker(cn);
            return true;
        }
        addMarker(cn);
        return false;
    }

    // 11. WaterEffectHandler.apply: replace betweenClosedStream(AABB).forEach with betweenClosed(AABB) loop
    static boolean patchWaterEffect(ClassNode cn) {
        boolean changed = false;
        String owner = cn.name;
        String helperDesc = "(Lnet/minecraft/world/phys/AABB;Lnet/minecraft/world/level/Level;)V";
        if (!hasMethod(cn, "oalgo$dowseFireInAABB", helperDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$dowseFireInAABB", helperDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos",
                "betweenClosed", "(Lnet/minecraft/world/phys/AABB;)Ljava/lang/Iterable;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable",
                "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/phys/AABB", "net/minecraft/world/level/Level", "java/util/Iterator"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "dowseFire",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxLocals = 3;
            h.maxStack = 2;
            cn.methods.add(h);
            changed = true;
        }
        MethodNode mn = requireMethod(cn, "apply",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/phys/AABB;Lnet/neoforged/neoforge/fluids/FluidStack;)V");
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/core/BlockPos")
                    && mi.name.equals("betweenClosedStream")
                    && mi.desc.equals("(Lnet/minecraft/world/phys/AABB;)Ljava/util/stream/Stream;")) {
                AbstractInsnNode aloadLvl = firstReal(mi.getNext());
                AbstractInsnNode indy = aloadLvl != null ? firstReal(aloadLvl.getNext()) : null;
                AbstractInsnNode forEach = indy != null ? firstReal(indy.getNext()) : null;
                if (aloadLvl instanceof VarInsnNode && indy instanceof InvokeDynamicInsnNode
                        && forEach instanceof MethodInsnNode fe && fe.name.equals("forEach")) {
                    mn.instructions.remove(mi);
                    mn.instructions.remove(indy);
                    mn.instructions.set(forEach, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, owner, "oalgo$dowseFireInAABB", helperDesc, false));
                    changed = true;
                    break;
                }
            }
        }
        addMarker(cn);
        return changed;
    }

    // 12. FlywheelBearingBlockEntity.addPropagationLocations: direct [-1..1]^3 edge loop (dx^2+dy^2+dz^2==2)
    static boolean patchFlywheelBearing(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "addPropagationLocations",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;Lnet/minecraft/world/level/block/state/BlockState;Ljava/util/List;)Ljava/util/List;");
        boolean hasStream = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("betweenClosedStream")) { hasStream = true; break; }
        }
        if (!hasStream) { addMarker(cn); return false; }
        String owner = cn.name;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lLarge = new LabelNode();
        LabelNode lLoopX = new LabelNode();
        LabelNode lLoopY = new LabelNode();
        LabelNode lLoopZ = new LabelNode();
        LabelNode lNextZ = new LabelNode();
        LabelNode lEndZ = new LabelNode();
        LabelNode lEndY = new LabelNode();
        LabelNode lEndX = new LabelNode();

        // var0=this, var1=IRotate, var2=BlockState, var3=List, var4=x, var5=y, var6=z
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/simibubi/create/content/kinetics/simpleRelays/ICogWheel", "isLargeCog",
            "(Lnet/minecraft/world/level/block/state/BlockState;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLarge));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "com/simibubi/create/content/kinetics/base/GeneratingKineticBlockEntity", "addPropagationLocations",
            "(Lcom/simibubi/create/content/kinetics/base/IRotate;Lnet/minecraft/world/level/block/state/BlockState;Ljava/util/List;)Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lLarge);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoopX);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEndX));

        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(lLoopY);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEndY));

        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(lLoopZ);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEndZ));

        // if (x*x + y*y + z*z == 2) list.add(this.worldPosition.offset(x, y, z));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNextZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos",
            "offset", "(III)Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNextZ);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new org.objectweb.asm.tree.IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoopZ));

        il.add(lEndZ);
        il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoopY));

        il.add(lEndY);
        il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoopX));

        il.add(lEndX);
        il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxLocals = 7;
        mn.maxStack = 5;
        addMarker(cn);
        return true;
    }

    // 13. WireGraphVerifier.onRead: replace unconditional ChunkPos.unpack(long)
    static boolean patchWireGraphVerifier(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onRead", "(JLjava/util/Optional;Ljava/lang/Throwable;)V");
        boolean changed = false;
        AbstractInsnNode unpack = null, astore6 = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/ChunkPos")
                    && mi.name.equals("unpack") && mi.desc.equals("(J)Lnet/minecraft/world/level/ChunkPos;")) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                AbstractInsnNode nx = firstReal(mi.getNext());
                if (prev instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.LLOAD && pv.var == 1
                        && nx instanceof VarInsnNode nv && nv.getOpcode() == Opcodes.ASTORE && nv.var == 6) {
                    unpack = mi;
                    astore6 = nx;
                    break;
                }
            }
        }
        if (unpack != null) {
            // Remove `lload 1; unpack; astore 6` by replacing with `aconst_null; astore 6` (preserves exact FrameNodes!)
            mn.instructions.remove(prevReal(unpack.getPrevious()));
            mn.instructions.set(unpack, new InsnNode(Opcodes.ACONST_NULL));
            // Replace `aload 6; ChunkPos.x()` -> `lload 1; ChunkPos.getX(long)`
            // Replace `aload 6; ChunkPos.z()` -> `lload 1; ChunkPos.getZ(long)`
            // Replace `aload 6` passed to LOGGER.warn -> `lload 1; ChunkPos.unpack(long)`
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 6) {
                    AbstractInsnNode nx = firstReal(v.getNext());
                    if (nx instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/ChunkPos")
                            && (mi.name.equals("x") || mi.name.equals("z")) && mi.desc.equals("()I")) {
                        next = nx.getNext();
                        mn.instructions.set(v, new VarInsnNode(Opcodes.LLOAD, 1));
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.name = mi.name.equals("x") ? "getX" : "getZ";
                        mi.desc = "(J)I";
                    } else {
                        // Only the warn branch uses the ChunkPos object itself
                        mn.instructions.insertBefore(v, new VarInsnNode(Opcodes.LLOAD, 1));
                        mn.instructions.set(v, new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "net/minecraft/world/level/ChunkPos", "unpack",
                            "(J)Lnet/minecraft/world/level/ChunkPos;", false));
                    }
                }
                insn = next;
            }
            changed = true;
        }
        addMarker(cn);
        return changed;
    }

    // 14. VirtualChunkSource.lambda$getChunk$0: ChunkPos.unpack -> getX/getZ
    static boolean patchVirtualChunkSource(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "lambda$getChunk$0",
            "(J)Lcom/simibubi/create/foundation/virtualWorld/VirtualChunk;");
        boolean hasUnpack = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("unpack")) { hasUnpack = true; break; }
        }
        if (!hasUnpack) { addMarker(cn); return false; }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "com/simibubi/create/foundation/virtualWorld/VirtualChunk"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "world",
            "Lcom/simibubi/create/foundation/virtualWorld/VirtualRenderWorld;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getX", "(J)I", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getZ", "(J)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/simibubi/create/foundation/virtualWorld/VirtualChunk",
            "<init>", "(Lcom/simibubi/create/foundation/virtualWorld/VirtualRenderWorld;II)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxLocals = 3;
        mn.maxStack = 6;
        addMarker(cn);
        return true;
    }

    // Wave 2 Spark #5a: RecordingVertexConsumer.replay — hoist all 8 arrays + count,
    // running strides (i2/i3/i4), single flags[i] load, straight-line f==31 fast-path,
    // inline fallback (zero oalgo$fillMissingVertexElements call).
    static boolean patchRecordingReplay(ClassNode cn) {
        String owner = cn.name;
        String vc = "com/mojang/blaze3d/vertex/VertexConsumer";
        MethodNode mn = requireMethod(cn, "replay", "(L" + vc + ";)V");
        boolean already = hasField(cn, MARKER);
        if (already) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        // Locals: 0=this, 1=consumer, 2=count, 3=xyz, 4=rgba, 5=uv, 6=uv1, 7=uv2,
        //         8=normal, 9=lineWidth, 10=flags, 11=i, 12=i2, 13=i3, 14=i4, 15=f
        LabelNode lPos = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lSlow = new LabelNode();
        LabelNode lUv = new LabelNode();
        LabelNode lUvE = new LabelNode();
        LabelNode lUv1 = new LabelNode();
        LabelNode lUv1E = new LabelNode();
        LabelNode lUv2 = new LabelNode();
        LabelNode lUv2E = new LabelNode();
        LabelNode lNorm = new LabelNode();
        LabelNode lNormE = new LabelNode();
        LabelNode lLw = new LabelNode();
        LabelNode lLwE = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "vertexCount", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lPos);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "xyz", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "rgba", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "uv", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "uv1", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "uv2", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "normal", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "lineWidth", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "flags", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        Object[] loopLocals = new Object[]{
            owner, vc, Opcodes.INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[I",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 15, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        // int f = flags[i];
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));

        // consumer.addVertex(xyz[i3], xyz[i3+1], xyz[i3+2]);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "addVertex", "(FFF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // Fast-path: f == 31 (COLOR|UV|UV1|UV2|NORMAL, no LineWidth)
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSlow));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_3)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setColor", "(IIII)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv", "(FF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv1", "(II)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv2", "(II)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setNormal", "(FFF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv3", "(FF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setLineWidth", "(F)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        // Slow fallback: exact inline bitmask checks matching oalgo$fillMissingVertexElements
        il.add(lSlow);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        // Color (bit 1)
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUvE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 14)); il.add(new InsnNode(Opcodes.ICONST_3)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setColor", "(IIII)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lUv));
        il.add(lUvE);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 255)); il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 255)); il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setColor", "(IIII)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // UV0 (bit 2)
        il.add(lUv);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUv1E));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv", "(FF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lUv1));
        il.add(lUv1E);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.FCONST_0)); il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv", "(FF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // UV1 (bit 4)
        il.add(lUv1);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUv2E));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv1", "(II)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lUv2));
        il.add(lUv2E);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv1", "(II)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // UV2 (bit 8)
        il.add(lUv2);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNormE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new VarInsnNode(Opcodes.ILOAD, 12)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv2", "(II)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNorm));
        il.add(lNormE);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 240)); il.add(new IntInsnNode(Opcodes.SIPUSH, 240));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv2", "(II)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // Normal (bit 16)
        il.add(lNorm);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLwE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 13)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new InsnNode(Opcodes.IADD)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setNormal", "(FFF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLw));
        il.add(lLwE);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.FCONST_0)); il.add(new InsnNode(Opcodes.FCONST_1)); il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setNormal", "(FFF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // LineWidth (bit 32)
        il.add(lLw);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new InsnNode(Opcodes.IAND));
        LabelNode lSetLwOne = new LabelNode();
        LabelNode lDoUv3 = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSetLwOne));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new InsnNode(Opcodes.FALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setLineWidth", "(F)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDoUv3));
        il.add(lSetLwOne);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setLineWidth", "(F)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lDoUv3);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, vc, "setUv3", "(FF)L" + vc + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // i++, i2+=2, i3+=3, i4+=4
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new org.objectweb.asm.tree.IincInsnNode(11, 1));
        il.add(new org.objectweb.asm.tree.IincInsnNode(12, 2));
        il.add(new org.objectweb.asm.tree.IincInsnNode(13, 3));
        il.add(new org.objectweb.asm.tree.IincInsnNode(14, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 15, loopLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxLocals = 16;
        mn.maxStack = 6;
        addMarker(cn);
        return true;
    }

    // Wave 2 Spark #5b: ShadeSeparatingSuperByteBuffer
    //  1) reset(): skip redundant popPose/pushPose (25-float Pose.set copy) + 13 putfields when clean
    //     via private boolean oalgo$resetClean (cleared on entry of getTransforms + all 13 mutators);
    //     also hoist this.transforms into local var1 when dirty.
    //  2) renderInto(): hoist oalgo$mapVertexIndex(i, count) once per vertex into slot 22
    //     (eliminates 6 redundant calls per vertex).
    static boolean patchShadeSeparatingSbb(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String owner = cn.name;
        if (!hasField(cn, "oalgo$resetClean")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$resetClean", "Z", null, null));
        }

        // Clear oalgo$resetClean on entry of getTransforms + every mutator method
        java.util.Set<String> mutators = java.util.Set.of(
            "getTransforms", "color", "disableDiffuse",
            "shiftUV", "shiftUVScrolling", "shiftUVtoSheet",
            "overlay", "light", "useLevelLight"
        );
        int mutCount = 0;
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != 0) continue;
            if (mutators.contains(mn.name)) {
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new InsnNode(Opcodes.ICONST_0));
                pre.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$resetClean", "Z"));
                mn.instructions.insert(pre);
                mutCount++;
            }
        }
        if (mutCount < 10) throw new IllegalStateException("Expected >=10 mutators on ShadeSeparatingSuperByteBuffer, got " + mutCount);

        // Rewrite reset() cleanly with clean-flag fast-path + hoisted PoseStack local
        MethodNode reset = requireMethod(cn, "reset", "()Lnet/createmod/catnip/api/client/render/SuperByteBuffer;");
        reset.instructions.clear();
        reset.tryCatchBlocks.clear();
        reset.localVariables = null;
        InsnList ril = reset.instructions;
        LabelNode lDirty = new LabelNode();
        LabelNode lPopLoop = new LabelNode();
        LabelNode lPush = new LabelNode();
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$resetClean", "Z"));
        ril.add(new JumpInsnNode(Opcodes.IFEQ, lDirty));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new InsnNode(Opcodes.ARETURN));

        ril.add(lDirty);
        ril.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "transforms", "Lcom/mojang/blaze3d/vertex/PoseStack;"));
        ril.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ril.add(lPopLoop);
        ril.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"com/mojang/blaze3d/vertex/PoseStack"}, 0, null));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "isEmpty", "()Z", false));
        ril.add(new JumpInsnNode(Opcodes.IFNE, lPush));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        ril.add(new JumpInsnNode(Opcodes.GOTO, lPopLoop));

        ril.add(lPush);
        ril.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "pushPose", "()V", false));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.FCONST_1)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "r", "F"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.FCONST_1)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "g", "F"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.FCONST_1)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "b", "F"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.FCONST_1)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "a", "F"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ICONST_0)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "disableDiffuse", "Z"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ACONST_NULL)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "spriteShiftFunc", "Lnet/createmod/catnip/api/client/render/SuperByteBuffer$SpriteShiftFunc;"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ICONST_0)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "hasCustomOverlay", "Z"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/renderer/texture/OverlayTexture", "NO_OVERLAY", "I")); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "overlay", "I"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ICONST_0)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "hasCustomLight", "Z"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ICONST_0)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "packedLight", "I"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ICONST_0)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "useLevelLight", "Z"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ACONST_NULL)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "levelWithLight", "Lnet/minecraft/client/renderer/block/BlockAndTintGetter;"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ACONST_NULL)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "lightTransform", "Lorg/joml/Matrix4f;"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0)); ril.add(new InsnNode(Opcodes.ICONST_1)); ril.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$resetClean", "Z"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new InsnNode(Opcodes.ARETURN));
        reset.maxLocals = 2;
        reset.maxStack = 2;

        // Hoist oalgo$mapVertexIndex(i, count) once per vertex into local slot 22 in renderInto
        MethodNode ri = requireMethod(cn, "renderInto", "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V");
        List<MethodInsnNode> mapCalls = new ArrayList<>();
        for (AbstractInsnNode insn : ri.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.owner.equals(owner)
                    && mi.name.equals("oalgo$mapVertexIndex") && mi.desc.equals("(II)I")) {
                mapCalls.add(mi);
            }
        }
        if (mapCalls.size() == 7) {
            // Insert `int mapped = this.oalgo$mapVertexIndex(i, count);` before the `aload 0; getfield template` preceding mapCalls[0]
            MethodInsnNode first = mapCalls.get(0);
            AbstractInsnNode iload13 = prevReal(first.getPrevious());
            AbstractInsnNode iload14 = iload13 != null ? prevReal(iload13.getPrevious()) : null;
            AbstractInsnNode aload0Call = iload14 != null ? prevReal(iload14.getPrevious()) : null;
            AbstractInsnNode getTemplate = aload0Call != null ? prevReal(aload0Call.getPrevious()) : null;
            AbstractInsnNode aload0Tmpl = getTemplate != null ? prevReal(getTemplate.getPrevious()) : null;
            if (aload0Tmpl instanceof VarInsnNode && getTemplate instanceof FieldInsnNode fi && fi.name.equals("template")) {
                InsnList hoist = new InsnList();
                hoist.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hoist.add(new VarInsnNode(Opcodes.ILOAD, ((VarInsnNode) iload14).var));
                hoist.add(new VarInsnNode(Opcodes.ILOAD, ((VarInsnNode) iload13).var));
                hoist.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, owner, "oalgo$mapVertexIndex", "(II)I", false));
                hoist.add(new VarInsnNode(Opcodes.ISTORE, 22));
                ri.instructions.insertBefore(aload0Tmpl, hoist);

                for (MethodInsnNode mc : mapCalls) {
                    AbstractInsnNode c13 = prevReal(mc.getPrevious());
                    AbstractInsnNode c14 = prevReal(c13.getPrevious());
                    AbstractInsnNode c0 = prevReal(c14.getPrevious());
                    ri.instructions.remove(c0);
                    ri.instructions.remove(c14);
                    ri.instructions.remove(c13);
                    ri.instructions.set(mc, new VarInsnNode(Opcodes.ILOAD, 22));
                }
                // Extend the single F_FULL(21) frame (between UV0/UV1 and light) to carry TOP(21), INT(22),
                // AND rewrite the immediately following F_APPEND(1, [INT]) (after istore 21) to F_FULL(23)
                // with slot 21 = INT (light) and slot 22 = INT (mapped) so slot 21 never becomes TOP.
                boolean sawFull21 = false;
                boolean fixedAppend21 = false;
                List<Object> full21Base = null;
                for (AbstractInsnNode n : ri.instructions) {
                    if (!(n instanceof FrameNode fn)) continue;
                    if (!sawFull21 && fn.type == Opcodes.F_FULL && fn.local != null && fn.local.size() == 21) {
                        full21Base = new ArrayList<>(fn.local);
                        List<Object> nl = new ArrayList<>(full21Base);
                        nl.add(Opcodes.TOP);
                        nl.add(Opcodes.INTEGER);
                        fn.local = nl;
                        sawFull21 = true;
                    } else if (sawFull21 && !fixedAppend21 && fn.type == Opcodes.F_APPEND
                            && fn.local != null && fn.local.size() == 1
                            && Opcodes.INTEGER.equals(fn.local.get(0))) {
                        List<Object> nl = new ArrayList<>(full21Base);
                        nl.add(Opcodes.INTEGER);
                        nl.add(Opcodes.INTEGER);
                        fn.type = Opcodes.F_FULL;
                        fn.local = nl;
                        fn.stack = new ArrayList<>();
                        fixedAppend21 = true;
                        break;
                    }
                }
                if (!sawFull21 || !fixedAppend21) {
                    throw new IllegalStateException(
                        "Unexpected StackMapTable in ShadeSeparatingSuperByteBuffer.renderInto: sawFull21="
                        + sawFull21 + " fixedAppend21=" + fixedAppend21);
                }
                if (ri.maxLocals < 23) ri.maxLocals = 23;
            }
        }
        addMarker(cn);
        return true;
    }

    static byte[] verifyAndWrite(ClassNode cn, ClassReader cr) {
        // HARD INVARIANT: ClassWriter.COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Structural CheckClassAdapter (dataFlow=false so MC/mod classes need not be on classpath)
        // + BasicVerifier analyzer on every non-abstract method.
        ClassReader vr = new ClassReader(out);
        vr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        // args: <mode> <in.class> <out.class>
        String mode = args[0];
        byte[] input = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: flags = 0 (never EXPAND_FRAMES)
        cr.accept(cn, 0);

        boolean changed = switch (mode) {
            case "cc_cog_renderer" -> patchCogRenderer(cn);
            case "cc_cog_visual" -> patchMultiReplaceAll(cn, "getCogModel",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;Z)Ldev/engine_room/flywheel/lib/model/baked/PartialModel;",
                new String[]{"_large_cogwheel", "_cogwheel"});
            case "cc_wood_shaft" -> patchSimpleReplaceAll(cn, "create",
                "(Ldev/engine_room/flywheel/api/visualization/VisualizationContext;Lfr/iglee42/createcasing/blockEntities/WoodenShaftBlockEntity;F)Ldev/engine_room/flywheel/api/visual/BlockEntityVisual;",
                "_shaft", null);
            case "cc_wood_cog" -> patchSimpleReplaceAll(cn, "create",
                "(Ldev/engine_room/flywheel/api/visualization/VisualizationContext;Lcom/simibubi/create/content/kinetics/simpleRelays/BracketedKineticBlockEntity;F)Ldev/engine_room/flywheel/api/visual/BlockEntityVisual;",
                "_cogwheel", null);
            case "cc_wood_large_cog" -> patchSimpleReplaceAll(cn, "<init>",
                "(Ldev/engine_room/flywheel/api/visualization/VisualizationContext;Lcom/simibubi/create/content/kinetics/simpleRelays/BracketedKineticBlockEntity;F)V",
                "_large_cogwheel", null);
            case "create_sched" -> patchSimpleReplaceAll(cn, "createPrediction",
                "(ILjava/lang/String;Ljava/lang/String;I)Lcom/simibubi/create/content/trains/display/GlobalTrainDisplayData$TrainDeparturePrediction;",
                "\\*", "*");
            case "cdg_loot" -> patchSimpleReplaceAll(cn, "lambda$loadLootTable$1",
                "(Lnet/minecraft/resources/Identifier;Ljava/util/List;)V",
                "entities/", null);
            case "cmc_openroot" -> patchOpenRoot(cn);
            case "cpl_overworld" -> patchChunkLoadManager(cn);
            case "lt_throttle" -> patchDroppedTablet(cn);
            case "create_collider" -> patchContraptionCollider(cn);
            case "cna_rod_cfg" -> patchReactorRod(cn);
            case "ctp_cat_cfg" -> patchCatenary(cn);
            case "aero_levitite" -> patchLevitite(cn);
            case "create_water" -> patchWaterEffect(cn);
            case "bnb_flywheel" -> patchFlywheelBearing(cn);
            case "ca_wire_ver" -> patchWireGraphVerifier(cn);
            case "create_vchunk" -> patchVirtualChunkSource(cn);
            case "create_rvc_replay" -> patchRecordingReplay(cn);
            case "catnip_ssbb" -> patchShadeSeparatingSbb(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };

        byte[] out = verifyAndWrite(cn, cr);
        Files.write(Path.of(args[2]), out);
        System.out.println((changed ? "PATCHED " : "UNCHANGED ") + mode + " " + cn.name + " (" + out.length + "B)");
    }
}
"""


def resolve_jar(targets: list[str]) -> Path | None:
    for t in targets:
        p = Path(t)
        if p.is_file() and p.name == TARGET_JAR_NAME:
            return p
        if p.is_dir():
            cand = p / TARGET_JAR_NAME
            if cand.is_file():
                return cand
    return None


def referenced_icon_paths(zf: zipfile.ZipFile) -> set[str]:
    """Return ALL logoFile and iconFile paths referenced in META-INF/neoforge.mods.toml."""
    refs: set[str] = set()
    if "META-INF/neoforge.mods.toml" not in zf.namelist():
        return refs
    data = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8", "replace"))
    for mod in data.get("mods", []):
        for key in ("logoFile", "iconFile"):
            val = mod.get(key)
            if isinstance(val, str) and val.strip():
                refs.add(val.strip().lstrip("./").replace("\\", "/"))
    return refs


def should_strip(filename: str, ref_icons: set[str]) -> bool:
    if filename in STRIP_EXACT_ENTRIES:
        if filename in ref_icons:
            return False
        return True
    low = filename.lower()
    if low.endswith(STRIP_DEV_EXTS) and not low.startswith("meta-inf/"):
        return True
    return False


def png_dimensions(raw: bytes) -> tuple[int, int]:
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n":
        import struct
        return struct.unpack(">II", raw[16:24])
    return (0, 0)


def is_organ_png(filename: str) -> bool:
    return filename.startswith("assets/createbionics/textures/item/entity/organ/") and filename.endswith(".png")


def downscale_icon_png(raw: bytes) -> bytes | None:
    if Image is None:
        return None
    w, h = png_dimensions(raw)
    if max(w, h) <= ICON_MAX_DIM:
        return None
    im = Image.open(io.BytesIO(raw))
    if getattr(im, "is_animated", False):
        return None
    im = im.convert("RGBA")
    im.thumbnail((ICON_MAX_DIM, ICON_MAX_DIM), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    out = buf.getvalue()
    # Verify output PNG decodes cleanly
    Image.open(io.BytesIO(out)).verify()
    return out if len(out) + MIN_ICON_SAVE_BYTES < len(raw) else None


def lossless_optimize_png(raw: bytes) -> bytes | None:
    if Image is None or len(raw) < 32768:
        return None
    im = Image.open(io.BytesIO(raw))
    if getattr(im, "is_animated", False):
        return None
    rgba = im.convert("RGBA")
    orig_hash = hashlib.sha256(rgba.tobytes()).hexdigest()
    buf = io.BytesIO()
    rgba.save(buf, format="PNG", optimize=True)
    out = buf.getvalue()
    if len(out) + MIN_LOSSLESS_SAVE_BYTES >= len(raw):
        return None
    chk = Image.open(io.BytesIO(out)).convert("RGBA")
    if chk.size != rgba.size or hashlib.sha256(chk.tobytes()).hexdigest() != orig_hash:
        return None
    return out


def check_jar(jar_path: Path, skip_png: bool = False) -> tuple[bool, list[str]]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for _, cls in CLASS_SPECS:
            if cls not in names:
                issues.append(f"MISSING_CLASS: {cls}")
            elif MARKER_BYTES not in zf.read(cls):
                issues.append(f"UNPATCHED_CLASS: {cls}")
        ref_icons = referenced_icon_paths(zf)
        strip_cnt = 0
        oversized_icons = 0
        for info in zf.infolist():
            fn = info.filename
            if should_strip(fn, ref_icons):
                strip_cnt += 1
            elif not skip_png and Image is not None and fn.endswith(".png") and fn in ref_icons:
                raw = zf.read(fn)
                w, h = png_dimensions(raw)
                if max(w, h) > ICON_MAX_DIM and downscale_icon_png(raw) is not None:
                    oversized_icons += 1
        if strip_cnt:
            issues.append(f"PENDING_STRIP: {strip_cnt} dev/zero-ref entries")
        if oversized_icons:
            issues.append(f"PENDING_ICON_DOWNSCALE: {oversized_icons} referenced icons >{ICON_MAX_DIM}px")
    return (len(issues) == 0, issues)


def apply_jar(jar_path: Path, asm_dir: str | None, skip_png: bool = False) -> int:
    ok, before_issues = check_jar(jar_path, skip_png=skip_png)
    if ok:
        print(f"ALREADY_APPLIED: {jar_path.name}")
        return 0
    print(f"APPLYING {jar_path.name}: {len(before_issues)} pending items")

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    orig_size = jar_path.stat().st_size

    stripped_bytes = 0
    stripped_cnt = 0
    icon_saved = 0
    icon_cnt = 0
    organ_saved = 0
    organ_cnt = 0
    replacements: dict[str, bytes] = {}

    with tempfile.TemporaryDirectory(prefix="oalgo_create26_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchOptCreate26.java"
        java_file.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(java_file)], check=True)
        run_cp = f"{tdir}{os.pathsep}{asm_cp}"

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin:
                ref_icons = referenced_icon_paths(zin)
                names = set(zin.namelist())

                # 1. Transform classes
                for mode, cls in CLASS_SPECS:
                    if cls not in names:
                        print(f"  WARN missing class: {cls}")
                        continue
                    in_c = tdir / "in.class"
                    out_c = tdir / "out.class"
                    in_c.write_bytes(zin.read(cls))
                    res = subprocess.run(
                        [java, "-cp", run_cp, "PatchOptCreate26", mode, str(in_c), str(out_c)],
                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                    )
                    if res.returncode != 0:
                        print(res.stdout, file=sys.stderr)
                        print(res.stderr, file=sys.stderr)
                        raise RuntimeError(f"ASM failed for {mode} {cls}")
                    print("  " + res.stdout.strip())
                    replacements[cls] = out_c.read_bytes()

                # 2. Compute asset strips & PNG optimizations
                strip_set: set[str] = set()
                for info in zin.infolist():
                    fn = info.filename
                    if should_strip(fn, ref_icons):
                        strip_set.add(fn)
                        stripped_cnt += 1
                        stripped_bytes += info.compress_size
                    elif not skip_png and fn.endswith(".png") and fn in ref_icons:
                        raw = zin.read(fn)
                        new_raw = downscale_icon_png(raw)
                        if new_raw is not None:
                            replacements[fn] = new_raw
                            icon_saved += len(raw) - len(new_raw)
                            icon_cnt += 1
                    elif not skip_png and is_organ_png(fn):
                        raw = zin.read(fn)
                        new_raw = lossless_optimize_png(raw)
                        if new_raw is not None:
                            replacements[fn] = new_raw
                            organ_saved += len(raw) - len(new_raw)
                            organ_cnt += 1

                # 3. Write temp JAR deterministically (ZIP_STORED for JiJ/jars)
                seen: set[str] = set()
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zout:
                    for info in zin.infolist():
                        fn = info.filename
                        if fn in seen or fn in strip_set or is_signature_entry(fn):
                            continue
                        seen.add(fn)
                        data = replacements.get(fn)
                        if data is None:
                            data = zin.read(fn)
                        fn_low = fn.lower()
                        is_jij = (fn_low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and fn_low.endswith(".jar"))
                        ctype = zipfile.ZIP_STORED if (info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                        out_zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                        out_zi.compress_type = ctype
                        out_zi.external_attr = info.external_attr
                        out_zi.internal_attr = info.internal_attr
                        out_zi.create_system = info.create_system
                        out_zi.comment = info.comment
                        zout.writestr(out_zi, data, compress_type=ctype)
            # zin handle is now closed before Windows os.replace
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        except BaseException:
            if tmp_jar.exists():
                tmp_jar.unlink()
            raise

    new_size = jar_path.stat().st_size
    print(f"ASSETS: stripped={stripped_cnt} ({stripped_bytes/1e6:.2f} MB comp), "
          f"icons_downscaled={icon_cnt} (-{icon_saved/1e6:.2f} MB raw), "
          f"organs_lossless={organ_cnt} (-{organ_saved/1e3:.1f} KB raw)")
    print(f"JAR SIZE: {orig_size/1048576:.2f} MiB -> {new_size/1048576:.2f} MiB ({(orig_size-new_size)/1048576:+.2f} MiB saved)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mods", dest="mods_opt", default=None, help="Mods directory or JAR path")
    parser.add_argument("--check", nargs="*", default=None, help="Verify patch status (exit 0=applied, 1=pending)")
    parser.add_argument("--apply", nargs="*", default=None, help="Apply patch idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    parser.add_argument("--skip-png", action="store_true", help="Skip PNG downscale/lossless re-encode (defer PNGs to texture suite patcher)")
    args = parser.parse_args()

    do_check = args.check is not None
    do_apply = args.apply is not None
    if do_check == do_apply:
        parser.error("Specify exactly one of --check or --apply")

    raw_targets = (args.check if do_check else args.apply) or []
    if args.mods_opt:
        raw_targets = [args.mods_opt, *raw_targets]
    if not raw_targets:
        parser.error("Provide a mods directory or Create-Suite-26.4.jar path")

    jar = resolve_jar(raw_targets)
    if jar is None:
        print(f"ERROR: {TARGET_JAR_NAME} not found in {raw_targets}", file=sys.stderr)
        return 2

    if do_check:
        ok, issues = check_jar(jar, skip_png=args.skip_png)
        if ok:
            print(f"CHECK OK: {jar.name}")
            return 0
        print(f"CHECK PENDING: {jar.name} ({len(issues)} items)")
        for it in issues:
            print("  " + it)
        return 1

    try:
        return apply_jar(jar, args.asm_dir, skip_png=args.skip_png)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
