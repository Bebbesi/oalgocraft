#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Mega Slice 4
(Worldgen, Dimensions, Biomes, Structures, Mobs & Bosses — all 24 JARs).

Applies:
  Part 1 — Targeted bytecode fixes, memory-leak fixes, tick budgets, Stream->loop
           optimizations, and missing structure template_pool JSON fixes:
    - DungeonsAndTaverns-Suite-26.4.jar: fix 10 broken nova_structures pool elements
      referencing non-existent .nbt files (prune missing variants / empty_pool_element).
    - Worldgen-Suite-26.4.jar: add missing dungeons_arise:underworld/foundry/foundry_corridor_gears
      template pool JSON (fixes D35 WARN referencing existing gear_0/gear_1 NBTs).
    - arphex-26.4.jar:
        * Replace Stream.sorted().findFirst() in all 140 findEntityInWorldRange() copies
          with zero-alloc O(n) linear scan + direct AABB construction (no Vec3 alloc).
        * Add WeakReference<MinecraftServer>/<MapVariables> cache to
          ArphexModVariables$MapVariables.get(LevelAccessor) (Spark hotspot).
        * Guard AntArsonistSoldierOnEntityTickUpdateProcedure setBaseValue(1.0d)
          with getBaseValue() != 1.0d check.
    - AlexsCaves-Suite-26.4.jar:
        * FissurePrimalMagmaBlock#tick: 3 Stream.anyMatch -> zero-alloc oalgo$hasBlock loop.
        * CaveBiomeMapWorldWorker#onServerTick: cap per-tick server budget 50ms -> 8ms.
        * LanternfishEntity$JoinSchoolGoal#canUse: leader Stream.findAny -> loop.
        * ClientProxy.<clinit>: WeakHashMap for darknessTrailPosMap,
          darknessTrailPointerMap, BLOCK_ENTITY_SOUND_INSTANCE_MAP (entity/BE leaks).
    - AlexsMobs-Suite-26.4.jar:
        * CosmicCodAIFollowLeader#canUse: leader Stream.findAny -> loop.
        * FroststalkerAIFollowLeader#canUse: leader Stream.findAny -> loop.
    - Aquaculture-26.4-2.10.2.jar:
        * FollowTypeSchoolLeaderGoal#canUse: leader Stream.findAny -> loop.
    - mowziesmobs-26.4-1.8.2.jar:
        * ServerEventHandler#onLivingTick: Stream.min(distanceToSqr) -> O(n) loop.
    - Aether-Suite-26.4.jar:
        * ExploreRuinsAetherMod#tick: fast-path if (workQueue.isEmpty()) return;.
    - The_Undergarden-26.4-0.9.9.jar:
        * DenizenTotemBlockEntity#tick: Stream.filter().forEach() -> indexed loop.
    - BOMD-Suite-26.4.jar:
        * CompositeGoal#canUse: Stream.allMatch(Goal::canUse) -> indexed loop.
        * LaserAction#applyLaserToEntities: Stream.filter().map().toList() -> loop.
    - Ecologics-NeoFab-26.4-2.8.1.jar:
        * SappyLogDecorator#place: Stream.min(getY) -> indexed loop.
    - naturalist-neoforge-26.4-2.0.7.jar:
        * MobVariantUtil#weightedChoice: Stream.mapToInt().sum() -> indexed loop.
    - Abnormals-Suite-26.4.jar:
        * PikeVariant#getSpawnVariant: Stream.map().toList() -> indexed ArrayList loop.
    - Yungs-Suite-26.4.jar:
        * EnhancedBeardifierHelper#forStructuresInChunk: Stream.filter().toList() -> loop.
    - eternalstarlight-26.4.jar:
        * BehaviorManager#selectPhase: Stream.filter().toList() -> indexed loop.
        * CaveMossCarpetBlock#getStateForPlacement: Arrays.stream(DIRECTIONS) -> cached List.
    - the_bumblezone-26.4.jar:
        * TagReplaceProcessor#processBlock: Stream.filter(DoublePlantBlock) -> loop.
    - Cataclysm-Suite-26.4.jar:
        * ClientProxy.<clinit>: WeakHashMap for BLOCK_ENTITY_SOUND_INSTANCE_MAP.
    - TwilightForest-Suite-26.4.jar:
        * TFPortalBlock.<clinit>: Collections.synchronizedSet wrapper on playersNotified.
    - IceAndFire-Suite-26.4.jar:
        * MessageDragonControl.<clinit>: Collections.synchronizedMap wrapper on LAST_POSITION.

  Part 2 — Delegates all 23 code JARs to j25_opt_core.py (zero-<clinit> lazy
           Enum.values() caching, constant Pattern.compile() hoisting,
           Math.random() -> ThreadLocalRandom.current().nextDouble(),
           non-escaping local StringBuffer -> StringBuilder).

Safety invariants:
  - Strictly ClassWriter(ClassWriter.COMPUTE_MAXS) on existing methods (NEVER COMPUTE_FRAMES).
  - Every modified class verified with CheckClassAdapter + BasicVerifier.
  - Signatures (.SF/.RSA/.DSA/.EC) stripped when modified; ZIP_STORED preserved for
    META-INF/jarjar/*.jar and directories.
  - Exit codes: 0 = clean/applied, 1 = pending (--check), 2 = error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j25_opt_core
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

SLICE_JARS = [
    "Worldgen-Suite-26.4.jar",
    "Abnormals-Suite-26.4.jar",
    "Aether-Suite-26.4.jar",
    "AlexsCaves-Suite-26.4.jar",
    "AlexsMobs-Suite-26.4.jar",
    "Cataclysm-Suite-26.4.jar",
    "TwilightForest-Suite-26.4.jar",
    "the_bumblezone-26.4.jar",
    "The_Undergarden-26.4-0.9.9.jar",
    "deeperdarker-neoforge-26.4-1.4.1.jar",
    "eternalstarlight-26.4.jar",
    "GlitchCore-Suite-26.4.jar",
    "DungeonsAndTaverns-Suite-26.4.jar",
    "Moogs-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
    "Ecologics-NeoFab-26.4-2.8.1.jar",
    "naturalist-neoforge-26.4-2.0.7.jar",
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar",
    "Aquaculture-26.4-2.10.2.jar",
    "arphex-26.4.jar",
    "mowziesmobs-26.4-1.8.2.jar",
    "BOMD-Suite-26.4.jar",
    "IceAndFire-Suite-26.4.jar",
    "Almanac-Suite-26.4.jar",
]

FOUNDRY_CORRIDOR_GEARS_PATH = "data/dungeons_arise/worldgen/template_pool/underworld/foundry/foundry_corridor_gears.json"
FOUNDRY_CORRIDOR_GEARS_JSON = (
    json.dumps(
        {
            "name": "dungeons_arise:underworld/foundry/foundry_corridor_gears",
            "fallback": "minecraft:empty",
            "elements": [
                {
                    "weight": 3,
                    "element": {
                        "location": "dungeons_arise:foundry/foundry_corridor_gear_0",
                        "processors": "dungeons_arise:foundry_blaze",
                        "projection": "rigid",
                        "element_type": "minecraft:single_pool_element",
                    },
                },
                {
                    "weight": 3,
                    "element": {
                        "location": "dungeons_arise:foundry/foundry_corridor_gear_1",
                        "processors": "dungeons_arise:foundry_blaze",
                        "projection": "rigid",
                        "element_type": "minecraft:single_pool_element",
                    },
                },
                {
                    "weight": 2,
                    "element": {
                        "element_type": "minecraft:empty_pool_element",
                    },
                },
            ],
        },
        indent=2,
    )
    + "\n"
).encode("utf-8")

DT_POOL_PRUNE: dict[str, set[str]] = {
    "data/nova_structures/worldgen/template_pool/toxic_lair/underground_room.json": {
        "nova_structures:toxic_lair/room/tall_room_4",
    },
    "data/nova_structures/worldgen/template_pool/toxic_lair/underground_room_no_door.json": {
        "nova_structures:toxic_lair/room/tall_room_4",
    },
    "data/nova_structures/worldgen/template_pool/witch_huts/mangrove_witch_hut.json": {
        "nova_structures:witch_huts/mangrove/mangrove_witch_hut_8",
    },
    "data/nova_structures/worldgen/template_pool/mangrove_witch_hut_brewing.json": {
        f"nova_structures:mangrove_witch_hut/mangrove_witch_hut_brewingstand_{i}" for i in range(1, 7)
    },
    "data/nova_structures/worldgen/template_pool/mangrove_witch_hut_suport.json": {
        "nova_structures:mangrove_witch_hut/mangrove_witch_hut_suport",
    },
}

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchMegaWorld implements Opcodes {
    static int patchedClasses = 0;
    static int pendingClasses = 0;
    static final List<String> log = new ArrayList<>();

    public static void main(String[] args) throws Exception {
        try {
            runMain(args);
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static void runMain(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchMegaWorld <check|apply> <jar...>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Bad mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            int beforeP = pendingClasses;
            boolean changed = processJar(jarPath, apply);
            if (changed) anyPending = true;
            System.out.printf("MEGA_WORLD JAR=%s mode=%s changed=%s delta=%d%n",
                    jarPath.getFileName(), args[0], changed, (pendingClasses - beforeP));
        }
        for (String line : log) {
            System.out.println("  " + line);
        }
        System.out.printf("MEGA_WORLD_SUMMARY pending=%d patched=%d%n", pendingClasses, patchedClasses);
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    static boolean isSignature(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    static boolean processJar(Path jarPath, boolean apply) throws Exception {
        String jn = jarPath.getFileName().toString();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        byte[] raw = Files.readAllBytes(jarPath);
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(raw))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                byte[] data = zis.readAllBytes();
                entries.add(ze);
                entryData.put(name, data);
            }
        }

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            if (!name.endsWith(".class")) continue;
            byte[] data = entryData.get(name);
            byte[] out = dispatchClass(jn, name, data);
            if (out != null) {
                pendingClasses++;
                log.add(jn + " :: " + name);
                if (apply) {
                    replacements.put(name, out);
                    patchedClasses++;
                }
            }
        }

        if (replacements.isEmpty() && (!apply || !hasPendingFor(jn, entryData))) {
            return false;
        }
        if (!apply) return true;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(raw.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignature(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry out = new ZipEntry(name);
                if (orig.getLastModifiedTime() != null) out.setLastModifiedTime(orig.getLastModifiedTime());
                int method = (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED || name.startsWith("META-INF/jarjar/"))
                        ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!orig.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".megatmp");
        Files.write(tmp, baos.toByteArray());
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                try (InputStream is = zf.getInputStream(e)) { is.readAllBytes(); }
            }
        }
        IOException last = null;
        for (int a = 0; a < 8; a++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    static boolean hasPendingFor(String jn, Map<String, byte[]> entryData) {
        return false;
    }

    static byte[] dispatchClass(String jn, String name, byte[] data) {
        if ("arphex-26.4.jar".equals(jn)) {
            if (name.startsWith("net/arphex/procedures/") && name.endsWith(".class")) {
                if (name.equals("net/arphex/procedures/AntArsonistSoldierOnEntityTickUpdateProcedure.class")) {
                    return runPatch(name, data, cn -> {
                        boolean a = patchArphexFindNearest(cn);
                        boolean b = patchArphexAntStepHeightGuard(cn);
                        return a || b;
                    });
                }
                return runPatch(name, data, PatchMegaWorld::patchArphexFindNearest);
            }
            if (name.equals("net/arphex/network/ArphexModVariables$MapVariables.class")) {
                return runPatch(name, data, PatchMegaWorld::patchArphexMapVarsCache);
            }
        } else if ("AlexsCaves-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/github/alexmodguy/alexscaves/server/block/FissurePrimalMagmaBlock.class")) {
                return runPatch(name, data, PatchMegaWorld::patchFissurePrimalMagma);
            }
            if (name.equals("com/github/alexmodguy/alexscaves/server/level/map/CaveBiomeMapWorldWorker.class")) {
                return runPatch(name, data, PatchMegaWorld::patchCaveMapBudget);
            }
            if (name.equals("com/github/alexmodguy/alexscaves/server/entity/living/LanternfishEntity$JoinSchoolGoal.class")) {
                return runPatch(name, data, cn -> patchSchoolLeaderLookup(
                        cn, "mob", "Lcom/github/alexmodguy/alexscaves/server/entity/living/LanternfishEntity;",
                        "com/github/alexmodguy/alexscaves/server/entity/living/LanternfishEntity",
                        "lambda$canUse$1"));
            }
            if (name.equals("com/github/alexmodguy/alexscaves/client/ClientProxy.class")) {
                return runPatch(name, data, cn -> patchClinitHashMapToWeak(cn, Set.of(
                        "darknessTrailPosMap", "darknessTrailPointerMap", "BLOCK_ENTITY_SOUND_INSTANCE_MAP")));
            }
        } else if ("AlexsMobs-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/github/alexthe666/alexsmobs/entity/ai/CosmicCodAIFollowLeader.class")) {
                return runPatch(name, data, cn -> patchSchoolLeaderLookup(
                        cn, "mob", "Lcom/github/alexthe666/alexsmobs/entity/EntityCosmicCod;",
                        "com/github/alexthe666/alexsmobs/entity/EntityCosmicCod",
                        "lambda$canUse$1"));
            }
            if (name.equals("com/github/alexthe666/alexsmobs/entity/ai/FroststalkerAIFollowLeader.class")) {
                return runPatch(name, data, cn -> patchSchoolLeaderLookup(
                        cn, "mob", "Lcom/github/alexthe666/alexsmobs/entity/EntityFroststalker;",
                        "com/github/alexthe666/alexsmobs/entity/EntityFroststalker",
                        "lambda$canUse$1"));
            }
        } else if ("Aquaculture-26.4-2.10.2.jar".equals(jn)) {
            if (name.equals("com/teammetallurgy/aquaculture/entity/ai/goal/FollowTypeSchoolLeaderGoal.class")) {
                return runPatch(name, data, cn -> patchSchoolLeaderLookup(
                        cn, "taskOwner", "Lnet/minecraft/world/entity/animal/fish/AbstractSchoolingFish;",
                        "net/minecraft/world/entity/animal/fish/AbstractSchoolingFish",
                        "lambda$canUse$1"));
            }
        } else if ("mowziesmobs-26.4-1.8.2.jar".equals(jn)) {
            if (name.equals("com/bobmowzie/mowziesmobs/server/ServerEventHandler.class")) {
                return runPatch(name, data, PatchMegaWorld::patchMowziesOnLivingTick);
            }
        } else if ("Aether-Suite-26.4.jar".equals(jn)) {
            if (name.equals("net/mcreator/exploreruinsaether/ExploreRuinsAetherMod.class")) {
                return runPatch(name, data, PatchMegaWorld::patchExploreRuinsTickFastPath);
            }
        } else if ("The_Undergarden-26.4-0.9.9.jar".equals(jn)) {
            if (name.equals("quek/undergarden/block/entity/DenizenTotemBlockEntity.class")) {
                return runPatch(name, data, PatchMegaWorld::patchDenizenTotemTick);
            }
        } else if ("BOMD-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/cerbon/bosses_of_mass_destruction/entity/ai/goals/CompositeGoal.class")) {
                return runPatch(name, data, PatchMegaWorld::patchBomdCompositeGoal);
            }
            if (name.equals("com/cerbon/bosses_of_mass_destruction/entity/custom/gauntlet/LaserAction.class")) {
                return runPatch(name, data, PatchMegaWorld::patchBomdLaserAction);
            }
        } else if ("Ecologics-NeoFab-26.4-2.8.1.jar".equals(jn)) {
            if (name.equals("samebutdifferent/ecologics/worldgen/feature/treedecorators/SappyLogDecorator.class")) {
                return runPatch(name, data, PatchMegaWorld::patchSappyLogDecorator);
            }
        } else if ("naturalist-neoforge-26.4-2.0.7.jar".equals(jn)) {
            if (name.equals("com/crispytwig/naturalist/world/entity/variant/MobVariantUtil.class")) {
                return runPatch(name, data, PatchMegaWorld::patchNaturalistWeightedChoice);
            }
        } else if ("Abnormals-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/teamabnormals/upgrade_aquatic/common/entity/animal/PikeVariant.class")) {
                return runPatch(name, data, PatchMegaWorld::patchPikeVariant);
            }
        } else if ("Yungs-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/beardifier/EnhancedBeardifierHelper.class")) {
                return runPatch(name, data, PatchMegaWorld::patchYungsBeardifier);
            }
        } else if ("eternalstarlight-26.4.jar".equals(jn)) {
            if (name.equals("cn/leolezury/eternalstarlight/common/entity/living/phase/BehaviorManager.class")) {
                return runPatch(name, data, PatchMegaWorld::patchBehaviorManagerSelectPhase);
            }
            if (name.equals("cn/leolezury/eternalstarlight/common/block/CaveMossCarpetBlock.class")) {
                return runPatch(name, data, PatchMegaWorld::patchCaveMossCarpet);
            }
        } else if ("the_bumblezone-26.4.jar".equals(jn)) {
            if (name.equals("com/telepathicgrunt/the_bumblezone/worldgen/processors/TagReplaceProcessor.class")) {
                return runPatch(name, data, PatchMegaWorld::patchBumblezoneTagReplace);
            }
        } else if ("Cataclysm-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/github/L_Ender/cataclysm/ClientProxy.class")) {
                return runPatch(name, data, cn -> patchClinitHashMapToWeak(cn, Set.of("BLOCK_ENTITY_SOUND_INSTANCE_MAP")));
            }
        } else if ("TwilightForest-Suite-26.4.jar".equals(jn)) {
            if (name.equals("twilightforest/block/TFPortalBlock.class")) {
                return runPatch(name, data, PatchMegaWorld::patchTfPortalSyncWeakSet);
            }
        } else if ("IceAndFire-Suite-26.4.jar".equals(jn)) {
            if (name.equals("com/github/alexthe666/iceandfire/message/MessageDragonControl.class")) {
                return runPatch(name, data, PatchMegaWorld::patchIafDragonControlSyncWeakMap);
            }
        }
        return null;
    }

    @FunctionalInterface
    interface ClassPatch { boolean apply(ClassNode cn); }

    static byte[] runPatch(String label, byte[] data, ClassPatch patch) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + label);
        }
        if (!patch.apply(cn)) return null;
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(label, out);
        return out;
    }

    static void verifyClass(String label, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode vn = new ClassNode(ASM9);
        cr.accept(new CheckClassAdapter(vn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, name, "Z", null, Boolean.TRUE));
        }
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n == null ? null : n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode x = n == null ? null : n.getNext();
        while (x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) {
            x = x.getNext();
        }
        return x;
    }

    static void removeRange(InsnList list, AbstractInsnNode start, AbstractInsnNode end) {
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            list.remove(cur);
            if (cur == end) break;
            cur = next;
        }
    }

    // -------------------------------------------------------------------------
    // 1. arphex: 140x findEntityInWorldRange O(n log n) Stream -> O(n) zero-alloc
    // -------------------------------------------------------------------------
    static boolean patchArphexFindNearest(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/level/LevelAccessor;Ljava/lang/Class;DDDD)Lnet/minecraft/world/entity/Entity;";
        MethodNode mn = findMethod(cn, "findEntityInWorldRange", desc);
        if (mn == null) return false;
        if (hasField(cn, "oalgo$megaFindNearest")) return false;
        // Verify shape contains Stream.sorted and lambda$findEntityInWorldRange$0
        boolean hasSorted = false;
        InvokeDynamicInsnNode alwaysTrueIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "sorted".equals(m.name)) {
                hasSorted = true;
            } else if (n instanceof InvokeDynamicInsnNode indy && "test".equals(indy.name)
                    && "()Ljava/util/function/Predicate;".equals(indy.desc)) {
                alwaysTrueIndy = indy;
            }
        }
        if (!hasSorted || alwaysTrueIndy == null) return false;
        // Verify lambda$findEntityInWorldRange$0 returns iconst_1
        MethodNode l0 = findMethod(cn, "lambda$findEntityInWorldRange$0", "(Lnet/minecraft/world/entity/Entity;)Z");
        if (l0 == null) return false;

        // Clear body and emit exact O(n) loop with F_NEW frames (JDK 25 safe)
        // Parameters: 0=world, 1=clazz, 2-3=x, 4-5=y, 6-7=z, 8-9=range
        // Locals: 10-11=half, 12=list, 13=best, 14-15=bestDist, 16=i, 17=n, 18=cur, 19-20=d
        InsnList il = new InsnList();
        il.add(new VarInsnNode(DLOAD, 8));
        il.add(new LdcInsnNode(0.5d));
        il.add(new InsnNode(DMUL));
        il.add(new VarInsnNode(DSTORE, 10));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(DLOAD, 2)); il.add(new VarInsnNode(DLOAD, 10)); il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(DLOAD, 4)); il.add(new VarInsnNode(DLOAD, 10)); il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(DLOAD, 6)); il.add(new VarInsnNode(DLOAD, 10)); il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(DLOAD, 2)); il.add(new VarInsnNode(DLOAD, 10)); il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DLOAD, 4)); il.add(new VarInsnNode(DLOAD, 10)); il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DLOAD, 6)); il.add(new VarInsnNode(DLOAD, 10)); il.add(new InsnNode(DADD));
        il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(DDDDDD)V", false));
        il.add(alwaysTrueIndy.clone(new HashMap<>()));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor",
                "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;", true));
        il.add(new VarInsnNode(ASTORE, 12));

        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        il.add(new VarInsnNode(DSTORE, 14));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 16));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 17));

        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(lLoop);
        il.add(new FrameNode(F_NEW, 12, new Object[]{
                "net/minecraft/world/level/LevelAccessor", "java/lang/Class",
                DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
                "java/util/List", "net/minecraft/world/entity/Entity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));

        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ILOAD, 17));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/Entity"));
        il.add(new VarInsnNode(ASTORE, 18));
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new VarInsnNode(DLOAD, 2));
        il.add(new VarInsnNode(DLOAD, 4));
        il.add(new VarInsnNode(DLOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr", "(DDD)D", false));
        il.add(new VarInsnNode(DSTORE, 19));
        il.add(new VarInsnNode(DLOAD, 19));
        il.add(new VarInsnNode(DLOAD, 14));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGE, lNext));
        il.add(new VarInsnNode(DLOAD, 19));
        il.add(new VarInsnNode(DSTORE, 14));
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new VarInsnNode(ASTORE, 13));

        il.add(lNext);
        il.add(new FrameNode(F_NEW, 12, new Object[]{
                "net/minecraft/world/level/LevelAccessor", "java/lang/Class",
                DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
                "java/util/List", "net/minecraft/world/entity/Entity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(16, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_NEW, 12, new Object[]{
                "net/minecraft/world/level/LevelAccessor", "java/lang/Class",
                DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
                "java/util/List", "net/minecraft/world/entity/Entity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new InsnNode(ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        addMarker(cn, "oalgo$megaFindNearest");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. arphex: AntArsonistSoldierOnEntityTickUpdateProcedure setBaseValue guard
    // -------------------------------------------------------------------------
    static boolean patchArphexAntStepHeightGuard(ClassNode cn) {
        if (hasField(cn, "oalgo$megaStepGuard")) return false;
        MethodNode mn = findMethod(cn, "execute", "(Lnet/minecraft/world/level/LevelAccessor;DDDLnet/minecraft/world/entity/Entity;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == INVOKEVIRTUAL
                    && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(m.owner)
                    && "setBaseValue".equals(m.name) && "(D)V".equals(m.desc)) {
                m.setOpcode(INVOKESTATIC);
                m.owner = cn.name;
                m.name = "oalgo$setBaseValueIfChanged";
                m.desc = "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V";
                m.itf = false;
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$setBaseValueIfChanged",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V", null, null);
                LabelNode lRet = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance", "getBaseValue", "()D", false));
                h.instructions.add(new VarInsnNode(DLOAD, 1));
                h.instructions.add(new InsnNode(DCMPL));
                h.instructions.add(new JumpInsnNode(IFEQ, lRet));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(DLOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance", "setBaseValue", "(D)V", false));
                h.instructions.add(lRet);
                h.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
                h.instructions.add(new InsnNode(RETURN));
                cn.methods.add(h);
                addMarker(cn, "oalgo$megaStepGuard");
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 3. arphex: MapVariables.get(LevelAccessor) WeakReference cache
    // -------------------------------------------------------------------------
    static boolean patchArphexMapVarsCache(ClassNode cn) {
        if (hasField(cn, "oalgo$cachedSrv")) return false;
        MethodNode mn = findMethod(cn, "get", "(Lnet/minecraft/world/level/LevelAccessor;)Lnet/arphex/network/ArphexModVariables$MapVariables;");
        if (mn == null) return false;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$cachedSrv", "Ljava/lang/ref/WeakReference;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$cachedVars", "Ljava/lang/ref/WeakReference;", null, null));

        InsnList il = new InsnList();
        LabelNode lClient = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lNoSrv = new LabelNode();

        // if (level instanceof ServerLevelAccessor sla)
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/level/ServerLevelAccessor"));
        il.add(new JumpInsnNode(IFEQ, lClient));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/ServerLevelAccessor"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getLevel", "()Lnet/minecraft/server/level/ServerLevel;", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lClient));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lClient));

        // Check WeakReference cache
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$cachedSrv", "Ljava/lang/ref/WeakReference;"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$cachedVars", "Ljava/lang/ref/WeakReference;"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPNE, lMiss));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, cn.name));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ARETURN));

        // Cache miss -> lookup OVERWORLD storage and populate WeakReferences
        il.add(lMiss);
        il.add(new FrameNode(F_NEW, 5, new Object[]{
                "net/minecraft/world/level/LevelAccessor",
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/server/MinecraftServer",
                "java/lang/ref/WeakReference",
                "java/lang/ref/WeakReference"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/Level", "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getLevel", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lClient));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getDataStorage", "()Lnet/minecraft/world/level/storage/SavedDataStorage;", false));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "TYPE", "Lnet/minecraft/world/level/saveddata/SavedDataType;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/storage/SavedDataStorage", "computeIfAbsent", "(Lnet/minecraft/world/level/saveddata/SavedDataType;)Lnet/minecraft/world/level/saveddata/SavedData;", false));
        il.add(new TypeInsnNode(CHECKCAST, cn.name));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new TypeInsnNode(NEW, "java/lang/ref/WeakReference"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$cachedSrv", "Ljava/lang/ref/WeakReference;"));
        il.add(new TypeInsnNode(NEW, "java/lang/ref/WeakReference"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$cachedVars", "Ljava/lang/ref/WeakReference;"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ARETURN));

        il.add(lClient);
        il.add(new FrameNode(F_NEW, 1, new Object[]{"net/minecraft/world/level/LevelAccessor"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "clientSide", "L" + cn.name + ";"));
        il.add(new InsnNode(ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. AlexsCaves: FissurePrimalMagmaBlock#tick 3x Stream.anyMatch -> loop
    // -------------------------------------------------------------------------
    static boolean patchFissurePrimalMagma(ClassNode cn) {
        if (hasField(cn, "oalgo$megaMagma")) return false;
        MethodNode mn = findMethod(cn, "tick",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V");
        if (mn == null) return false;
        String[] blocks = {"GRASS_BLOCK", "MOSS_BLOCK", "DIRT"};
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null && replaced < 3; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode m && m.getOpcode() == INVOKEINTERFACE
                    && "java/util/stream/Stream".equals(m.owner) && "anyMatch".equals(m.name)) {
                AbstractInsnNode p1 = prevReal(m);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof InvokeDynamicInsnNode && p2 instanceof MethodInsnNode sm
                        && "stream".equals(sm.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks",
                            blocks[replaced], "Lnet/minecraft/world/level/block/Block;"));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$hasBlock",
                            "(Ljava/util/List;Lnet/minecraft/world/level/block/Block;)Z", false));
                    mn.instructions.insertBefore(p2, repl);
                    removeRange(mn.instructions, p2, m);
                    replaced++;
                    next = repl.size() == 0 ? next : mn.instructions.getFirst();
                }
            }
            n = next;
        }
        if (replaced != 3) return false;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$hasBlock", "(Ljava/util/List;Lnet/minecraft/world/level/block/Block;)Z", null, null);
        InsnList hi = h.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFalse = new LabelNode();
        hi.add(new InsnNode(ICONST_0));
        hi.add(new VarInsnNode(ISTORE, 2));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(ISTORE, 3));
        hi.add(lLoop);
        hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", "net/minecraft/world/level/block/Block", INTEGER, INTEGER}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ILOAD, 2));
        hi.add(new VarInsnNode(ILOAD, 3));
        hi.add(new JumpInsnNode(IF_ICMPGE, lFalse));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ILOAD, 2));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(IFEQ, lNext));
        hi.add(new InsnNode(ICONST_1));
        hi.add(new InsnNode(IRETURN));
        hi.add(lNext);
        hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", "net/minecraft/world/level/block/Block", INTEGER, INTEGER}, 0, new Object[]{}));
        hi.add(new IincInsnNode(2, 1));
        hi.add(new JumpInsnNode(GOTO, lLoop));
        hi.add(lFalse);
        hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", "net/minecraft/world/level/block/Block", INTEGER, INTEGER}, 0, new Object[]{}));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new InsnNode(IRETURN));
        cn.methods.add(h);
        addMarker(cn, "oalgo$megaMagma");
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. AlexsCaves: CaveBiomeMapWorldWorker budget 50ms -> 8ms
    // -------------------------------------------------------------------------
    static boolean patchCaveMapBudget(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        if (mn == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Long.valueOf(50_000_000L).equals(ldc.cst)) {
                ldc.cst = 8_000_000L;
                changed = true;
            }
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // 6. AlexsCaves / Cataclysm: ClientProxy HashMap -> WeakHashMap
    // -------------------------------------------------------------------------
    static boolean patchClinitHashMapToWeak(ClassNode cn, Set<String> fieldNames) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == PUTSTATIC && f.owner.equals(cn.name)
                    && fieldNames.contains(f.name)) {
                AbstractInsnNode p1 = prevReal(f);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                if (p1 instanceof MethodInsnNode init && init.getOpcode() == INVOKESPECIAL
                        && "java/util/HashMap".equals(init.owner) && "<init>".equals(init.name) && "()V".equals(init.desc)
                        && p2 instanceof InsnNode dup && dup.getOpcode() == DUP
                        && p3 instanceof TypeInsnNode nw && nw.getOpcode() == NEW && "java/util/HashMap".equals(nw.desc)) {
                    nw.desc = "java/util/WeakHashMap";
                    init.owner = "java/util/WeakHashMap";
                    changed = true;
                }
            }
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // 7. School leader lookup Stream.findAny -> loop (AM, AC, Aquaculture)
    // -------------------------------------------------------------------------
    static boolean patchSchoolLeaderLookup(ClassNode cn, String mobField, String mobDesc,
                                           String mobInternal, String predLambdaName) {
        if (hasField(cn, "oalgo$megaSchool")) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) return false;
        if (findMethod(cn, predLambdaName, "(L" + mobInternal + ";)Z") == null) return false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode dfu && dfu.getOpcode() == INVOKESTATIC
                    && "com/mojang/datafixers/DataFixUtils".equals(dfu.owner) && "orElse".equals(dfu.name)) {
                // Sequence: stream -> indy -> filter -> findAny -> aload_0 -> getfield mob -> DataFixUtils.orElse
                AbstractInsnNode p1 = prevReal(dfu); // getfield mob
                AbstractInsnNode p2 = prevReal(p1);  // aload 0
                AbstractInsnNode p3 = prevReal(p2);  // findAny
                AbstractInsnNode p4 = prevReal(p3);  // filter
                AbstractInsnNode p5 = prevReal(p4);  // indy
                AbstractInsnNode p6 = prevReal(p5);  // List.stream
                if (p6 instanceof MethodInsnNode sm && "stream".equals(sm.name)
                        && p4 instanceof MethodInsnNode fm && "filter".equals(fm.name)
                        && p3 instanceof MethodInsnNode fam && "findAny".equals(fam.name)
                        && p1 instanceof FieldInsnNode gf && mobField.equals(gf.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 0));
                    repl.add(new FieldInsnNode(GETFIELD, cn.name, mobField, mobDesc));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$findLeader",
                            "(Ljava/util/List;" + mobDesc + ")Ljava/lang/Object;", false));
                    mn.instructions.insertBefore(p6, repl);
                    removeRange(mn.instructions, p6, dfu);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$findLeader", "(Ljava/util/List;" + mobDesc + ")Ljava/lang/Object;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 2));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", mobInternal, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, mobInternal));
                    hi.add(new VarInsnNode(ASTORE, 4));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, predLambdaName, "(L" + mobInternal + ";)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new InsnNode(ARETURN));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", mobInternal, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new IincInsnNode(2, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lEnd);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", mobInternal, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$megaSchool");
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 8. mowziesmobs: ServerEventHandler#onLivingTick Stream.min -> O(n) loop
    // -------------------------------------------------------------------------
    static boolean patchMowziesOnLivingTick(ClassNode cn) {
        if (hasField(cn, "oalgo$megaCrane")) return false;
        MethodNode mn = findMethod(cn, "onLivingTick", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Post;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode orElse && "java/util/Optional".equals(orElse.owner) && "orElse".equals(orElse.name)) {
                AbstractInsnNode p = orElse;
                AbstractInsnNode streamCall = null;
                for (int k = 0; k < 12 && p != null; k++) {
                    if (p instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                    p = prevReal(p);
                }
                if (streamCall == null) continue;
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(ALOAD, 3));
                repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$nearestEntity",
                        "(Ljava/util/List;Lnet/minecraft/world/entity/Entity;)Ljava/lang/Object;", false));
                mn.instructions.insertBefore(streamCall, repl);
                removeRange(mn.instructions, streamCall, orElse);

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$nearestEntity", "(Ljava/util/List;Lnet/minecraft/world/entity/Entity;)Ljava/lang/Object;", null, null);
                InsnList hi = h.instructions;
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lDone = new LabelNode();
                hi.add(new InsnNode(ACONST_NULL));
                hi.add(new VarInsnNode(ASTORE, 2));
                hi.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
                hi.add(new VarInsnNode(DSTORE, 3));
                hi.add(new InsnNode(ICONST_0));
                hi.add(new VarInsnNode(ISTORE, 5));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                hi.add(new VarInsnNode(ISTORE, 6));
                hi.add(lLoop);
                hi.add(new FrameNode(F_NEW, 6, new Object[]{
                        "java/util/List", "net/minecraft/world/entity/Entity",
                        "net/minecraft/world/entity/Entity", DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new VarInsnNode(ILOAD, 5));
                hi.add(new VarInsnNode(ILOAD, 6));
                hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new VarInsnNode(ILOAD, 5));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/Entity"));
                hi.add(new VarInsnNode(ASTORE, 7));
                hi.add(new VarInsnNode(ALOAD, 1));
                hi.add(new VarInsnNode(ALOAD, 7));
                hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr", "(Lnet/minecraft/world/entity/Entity;)D", false));
                hi.add(new VarInsnNode(DSTORE, 8));
                hi.add(new VarInsnNode(DLOAD, 8));
                hi.add(new VarInsnNode(DLOAD, 3));
                hi.add(new InsnNode(DCMPG));
                hi.add(new JumpInsnNode(IFGE, lNext));
                hi.add(new VarInsnNode(DLOAD, 8));
                hi.add(new VarInsnNode(DSTORE, 3));
                hi.add(new VarInsnNode(ALOAD, 7));
                hi.add(new VarInsnNode(ASTORE, 2));
                hi.add(lNext);
                hi.add(new FrameNode(F_NEW, 6, new Object[]{
                        "java/util/List", "net/minecraft/world/entity/Entity",
                        "net/minecraft/world/entity/Entity", DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new IincInsnNode(5, 1));
                hi.add(new JumpInsnNode(GOTO, lLoop));
                hi.add(lDone);
                hi.add(new FrameNode(F_NEW, 6, new Object[]{
                        "java/util/List", "net/minecraft/world/entity/Entity",
                        "net/minecraft/world/entity/Entity", DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new VarInsnNode(ALOAD, 2));
                hi.add(new InsnNode(ARETURN));
                cn.methods.add(h);
                addMarker(cn, "oalgo$megaCrane");
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 9. Aether: ExploreRuinsAetherMod#tick fast-path on empty workQueue
    // -------------------------------------------------------------------------
    static boolean patchExploreRuinsTickFastPath(ClassNode cn) {
        if (hasField(cn, "oalgo$megaEmptyGuard")) return false;
        MethodNode mn = findMethod(cn, "tick", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        if (mn == null) return false;
        LabelNode lCont = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new FieldInsnNode(GETSTATIC, cn.name, "workQueue", "Ljava/util/Collection;"));
        pre.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(IFEQ, lCont));
        pre.add(new InsnNode(RETURN));
        pre.add(lCont);
        pre.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
        addMarker(cn, "oalgo$megaEmptyGuard");
        return true;
    }

    // -------------------------------------------------------------------------
    // 10. The_Undergarden: DenizenTotemBlockEntity#tick Stream -> loop
    // -------------------------------------------------------------------------
    static boolean patchDenizenTotemTick(ClassNode cn) {
        if (hasField(cn, "oalgo$megaTotem")) return false;
        MethodNode mn = findMethod(cn, "tick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lquek/undergarden/block/entity/DenizenTotemBlockEntity;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode fe && fe.getOpcode() == INVOKEINTERFACE
                    && "java/util/stream/Stream".equals(fe.owner) && "forEach".equals(fe.name)) {
                AbstractInsnNode p = fe;
                AbstractInsnNode streamCall = null;
                for (int k = 0; k < 12 && p != null; k++) {
                    if (p instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                    p = prevReal(p);
                }
                if (streamCall == null) continue;
                String hDesc = "(Ljava/util/List;Lnet/minecraft/world/level/Level;Lquek/undergarden/block/entity/DenizenTotemBlockEntity;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)V";
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(ALOAD, 0));
                repl.add(new VarInsnNode(ALOAD, 3));
                repl.add(new VarInsnNode(ALOAD, 4));
                repl.add(new VarInsnNode(ALOAD, 1));
                repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$applyPurity", hDesc, false));
                mn.instructions.insertBefore(streamCall, repl);
                removeRange(mn.instructions, streamCall, fe);

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$applyPurity", hDesc, null, null);
                InsnList hi = h.instructions;
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lDone = new LabelNode();
                hi.add(new InsnNode(ICONST_0));
                hi.add(new VarInsnNode(ISTORE, 5));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                hi.add(new VarInsnNode(ISTORE, 6));
                hi.add(lLoop);
                hi.add(new FrameNode(F_NEW, 7, new Object[]{
                        "java/util/List", "net/minecraft/world/level/Level",
                        cn.name, "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/core/BlockPos", INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new VarInsnNode(ILOAD, 5));
                hi.add(new VarInsnNode(ILOAD, 6));
                hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new VarInsnNode(ILOAD, 5));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
                hi.add(new VarInsnNode(ASTORE, 7));
                hi.add(new VarInsnNode(ALOAD, 7));
                hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$tick$0", "(Lnet/minecraft/world/entity/LivingEntity;)Z", false));
                hi.add(new JumpInsnNode(IFEQ, lNext));
                hi.add(new VarInsnNode(ALOAD, 1));
                hi.add(new VarInsnNode(ALOAD, 2));
                hi.add(new VarInsnNode(ALOAD, 3));
                hi.add(new VarInsnNode(ALOAD, 4));
                hi.add(new VarInsnNode(ALOAD, 7));
                hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$tick$1",
                        "(Lnet/minecraft/world/level/Level;Lquek/undergarden/block/entity/DenizenTotemBlockEntity;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/LivingEntity;)V", false));
                hi.add(lNext);
                hi.add(new FrameNode(F_NEW, 7, new Object[]{
                        "java/util/List", "net/minecraft/world/level/Level",
                        cn.name, "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/core/BlockPos", INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new IincInsnNode(5, 1));
                hi.add(new JumpInsnNode(GOTO, lLoop));
                hi.add(lDone);
                hi.add(new FrameNode(F_NEW, 7, new Object[]{
                        "java/util/List", "net/minecraft/world/level/Level",
                        cn.name, "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/core/BlockPos", INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new InsnNode(RETURN));
                cn.methods.add(h);
                addMarker(cn, "oalgo$megaTotem");
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 11. BOMD: CompositeGoal#canUse Stream.allMatch -> indexed loop
    // -------------------------------------------------------------------------
    static boolean patchBomdCompositeGoal(ClassNode cn) {
        if (hasField(cn, "oalgo$megaAllMatch")) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) return false;
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lTrue = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "goals", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lTrue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/ai/goal/Goal"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/goal/Goal", "canUse", "()Z", false));
        LabelNode lCont = new LabelNode();
        il.add(new JumpInsnNode(IFNE, lCont));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        il.add(lCont);
        il.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lTrue);
        il.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        addMarker(cn, "oalgo$megaAllMatch");
        return true;
    }

    // -------------------------------------------------------------------------
    // 12. BOMD: LaserAction#applyLaserToEntities Stream -> indexed loop
    // -------------------------------------------------------------------------
    static boolean patchBomdLaserAction(ClassNode cn) {
        if (hasField(cn, "oalgo$megaLaser")) return false;
        MethodNode mn = findMethod(cn, "applyLaserToEntities", "(Lnet/minecraft/world/phys/Vec3;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode p = tl;
                AbstractInsnNode streamCall = null;
                for (int k = 0; k < 14 && p != null; k++) {
                    if (p instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                    p = prevReal(p);
                }
                if (streamCall == null) continue;
                mn.instructions.insertBefore(streamCall, new MethodInsnNode(INVOKESTATIC, cn.name,
                        "oalgo$filterLiving", "(Ljava/util/List;)Ljava/util/List;", false));
                removeRange(mn.instructions, streamCall, tl);

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$filterLiving", "(Ljava/util/List;)Ljava/util/List;", null, null);
                InsnList hi = h.instructions;
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lDone = new LabelNode();
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                hi.add(new VarInsnNode(ISTORE, 1));
                hi.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                hi.add(new InsnNode(DUP));
                hi.add(new VarInsnNode(ILOAD, 1));
                hi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                hi.add(new VarInsnNode(ASTORE, 2));
                hi.add(new InsnNode(ICONST_0));
                hi.add(new VarInsnNode(ISTORE, 3));
                hi.add(lLoop);
                hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                hi.add(new VarInsnNode(ILOAD, 3));
                hi.add(new VarInsnNode(ILOAD, 1));
                hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new VarInsnNode(ILOAD, 3));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                hi.add(new VarInsnNode(ASTORE, 4));
                hi.add(new VarInsnNode(ALOAD, 4));
                hi.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
                hi.add(new JumpInsnNode(IFEQ, lNext));
                hi.add(new VarInsnNode(ALOAD, 2));
                hi.add(new VarInsnNode(ALOAD, 4));
                hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                hi.add(new InsnNode(POP));
                hi.add(lNext);
                hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                hi.add(new IincInsnNode(3, 1));
                hi.add(new JumpInsnNode(GOTO, lLoop));
                hi.add(lDone);
                hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                hi.add(new VarInsnNode(ALOAD, 2));
                hi.add(new InsnNode(ARETURN));
                cn.methods.add(h);
                addMarker(cn, "oalgo$megaLaser");
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 13. Ecologics: SappyLogDecorator#place Stream.min(getY) -> indexed loop
    // -------------------------------------------------------------------------
    static boolean patchSappyLogDecorator(ClassNode cn) {
        if (hasField(cn, "oalgo$megaLog")) return false;
        MethodNode mn = findMethod(cn, "place", "(Lnet/minecraft/world/level/levelgen/feature/treedecorators/TreeDecorator$Context;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode orElse && "java/util/Optional".equals(orElse.owner) && "orElse".equals(orElse.name)) {
                AbstractInsnNode p = orElse;
                AbstractInsnNode streamCall = null;
                for (int k = 0; k < 10 && p != null; k++) {
                    if (p instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                    p = prevReal(p);
                }
                if (streamCall == null) continue;
                mn.instructions.insertBefore(streamCall, new MethodInsnNode(INVOKESTATIC, cn.name,
                        "oalgo$lowestPos", "(Ljava/util/List;)Ljava/lang/Object;", false));
                removeRange(mn.instructions, streamCall, orElse);

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$lowestPos", "(Ljava/util/List;)Ljava/lang/Object;", null, null);
                InsnList hi = h.instructions;
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lDone = new LabelNode();
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new InsnNode(ICONST_0));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/BlockPos"));
                hi.add(new VarInsnNode(ASTORE, 1));
                hi.add(new VarInsnNode(ALOAD, 1));
                hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                hi.add(new VarInsnNode(ISTORE, 2));
                hi.add(new InsnNode(ICONST_1));
                hi.add(new VarInsnNode(ISTORE, 3));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                hi.add(new VarInsnNode(ISTORE, 4));
                hi.add(lLoop);
                hi.add(new FrameNode(F_NEW, 5, new Object[]{"java/util/List", "net/minecraft/core/BlockPos", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
                hi.add(new VarInsnNode(ILOAD, 3));
                hi.add(new VarInsnNode(ILOAD, 4));
                hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new VarInsnNode(ILOAD, 3));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/BlockPos"));
                hi.add(new VarInsnNode(ASTORE, 5));
                hi.add(new VarInsnNode(ALOAD, 5));
                hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                hi.add(new VarInsnNode(ISTORE, 6));
                hi.add(new VarInsnNode(ILOAD, 6));
                hi.add(new VarInsnNode(ILOAD, 2));
                hi.add(new JumpInsnNode(IF_ICMPGE, lNext));
                hi.add(new VarInsnNode(ILOAD, 6));
                hi.add(new VarInsnNode(ISTORE, 2));
                hi.add(new VarInsnNode(ALOAD, 5));
                hi.add(new VarInsnNode(ASTORE, 1));
                hi.add(lNext);
                hi.add(new FrameNode(F_NEW, 5, new Object[]{"java/util/List", "net/minecraft/core/BlockPos", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
                hi.add(new IincInsnNode(3, 1));
                hi.add(new JumpInsnNode(GOTO, lLoop));
                hi.add(lDone);
                hi.add(new FrameNode(F_NEW, 5, new Object[]{"java/util/List", "net/minecraft/core/BlockPos", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
                hi.add(new VarInsnNode(ALOAD, 1));
                hi.add(new InsnNode(ARETURN));
                cn.methods.add(h);
                addMarker(cn, "oalgo$megaLog");
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 14. naturalist: MobVariantUtil#weightedChoice IntStream.sum -> loop
    // -------------------------------------------------------------------------
    static boolean patchNaturalistWeightedChoice(ClassNode cn) {
        if (hasField(cn, "oalgo$megaWeight")) return false;
        MethodNode mn = findMethod(cn, "weightedChoice", "(Ljava/util/List;Lnet/minecraft/util/RandomSource;)Ljava/util/Optional;");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode sum && "java/util/stream/IntStream".equals(sum.owner) && "sum".equals(sum.name)) {
                AbstractInsnNode mapToInt = prevReal(sum);
                AbstractInsnNode indy = prevReal(mapToInt);
                AbstractInsnNode stream = prevReal(indy);
                if (stream instanceof MethodInsnNode sm && "stream".equals(sm.name)) {
                    mn.instructions.insertBefore(stream, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$sumWeights", "(Ljava/util/List;)I", false));
                    removeRange(mn.instructions, stream, sum);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$sumWeights", "(Ljava/util/List;)I", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 1));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 2));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                    hi.add(new VarInsnNode(ILOAD, 1));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/Holder$Reference"));
                    hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$weightedChoice$0", "(Lnet/minecraft/core/Holder$Reference;)I", false));
                    hi.add(new InsnNode(IADD));
                    hi.add(new VarInsnNode(ISTORE, 1));
                    hi.add(new IincInsnNode(2, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lDone);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 1));
                    hi.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$megaWeight");
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 15. Abnormals: PikeVariant#getSpawnVariant Stream.map().toList() -> loop
    // -------------------------------------------------------------------------
    static boolean patchPikeVariant(ClassNode cn) {
        if (hasField(cn, "oalgo$megaPike")) return false;
        MethodNode mn = findMethod(cn, "getSpawnVariant",
                "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Holder;ZLnet/minecraft/util/RandomSource;)Lnet/minecraft/core/Holder;");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode map = prevReal(tl);
                AbstractInsnNode indy = prevReal(map);
                AbstractInsnNode stream = prevReal(indy);
                if (stream instanceof MethodInsnNode sm && "stream".equals(sm.name)) {
                    mn.instructions.insertBefore(stream, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$toWeighted", "(Ljava/util/List;)Ljava/util/List;", false));
                    removeRange(mn.instructions, stream, tl);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$toWeighted", "(Ljava/util/List;)Ljava/util/List;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 1));
                    hi.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    hi.add(new InsnNode(DUP));
                    hi.add(new VarInsnNode(ILOAD, 1));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    hi.add(new VarInsnNode(ASTORE, 2));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new VarInsnNode(ILOAD, 1));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                    hi.add(new VarInsnNode(ALOAD, 2));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, cn.name));
                    hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$getSpawnVariant$0", "(L" + cn.name + ";)Lnet/minecraft/util/random/Weighted;", false));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    hi.add(new InsnNode(POP));
                    hi.add(new IincInsnNode(3, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lDone);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 2));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$megaPike");
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 16. Yungs: EnhancedBeardifierHelper#forStructuresInChunk Stream -> loop
    // -------------------------------------------------------------------------
    static boolean patchYungsBeardifier(ClassNode cn) {
        if (hasField(cn, "oalgo$megaBeard")) return false;
        MethodNode mn = findMethod(cn, "forStructuresInChunk",
                "(Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/level/levelgen/Beardifier;)Lnet/minecraft/world/level/levelgen/Beardifier;");
        if (mn == null) return false;
        if (findMethod(cn, "lambda$forStructuresInChunk$1",
                "(Lnet/minecraft/world/level/ChunkPos;ILnet/minecraft/world/level/levelgen/structure/StructurePiece;)Z") == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode filt = prevReal(tl);
                AbstractInsnNode indy = prevReal(filt);
                AbstractInsnNode rad = prevReal(indy);
                AbstractInsnNode cp = prevReal(rad);
                AbstractInsnNode stream = prevReal(cp);
                if (stream instanceof MethodInsnNode sm && "stream".equals(sm.name)) {
                    mn.instructions.insertBefore(stream, new VarInsnNode(ALOAD, 1));
                    mn.instructions.insertBefore(stream, new VarInsnNode(ILOAD, 12));
                    mn.instructions.insertBefore(stream, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$filterPieces", "(Ljava/util/List;Lnet/minecraft/world/level/ChunkPos;I)Ljava/util/List;", false));
                    removeRange(mn.instructions, stream, tl);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$filterPieces", "(Ljava/util/List;Lnet/minecraft/world/level/ChunkPos;I)Ljava/util/List;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    hi.add(new InsnNode(DUP));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    hi.add(new VarInsnNode(ASTORE, 4));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 5));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_NEW, 6, new Object[]{
                            "java/util/List", "net/minecraft/world/level/ChunkPos", INTEGER,
                            INTEGER, "java/util/ArrayList", INTEGER
                    }, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 5));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 5));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/levelgen/structure/StructurePiece"));
                    hi.add(new VarInsnNode(ASTORE, 6));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new VarInsnNode(ALOAD, 6));
                    hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$forStructuresInChunk$1",
                            "(Lnet/minecraft/world/level/ChunkPos;ILnet/minecraft/world/level/levelgen/structure/StructurePiece;)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new VarInsnNode(ALOAD, 6));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    hi.add(new InsnNode(POP));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_NEW, 6, new Object[]{
                            "java/util/List", "net/minecraft/world/level/ChunkPos", INTEGER,
                            INTEGER, "java/util/ArrayList", INTEGER
                    }, 0, new Object[]{}));
                    hi.add(new IincInsnNode(5, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lDone);
                    hi.add(new FrameNode(F_NEW, 6, new Object[]{
                            "java/util/List", "net/minecraft/world/level/ChunkPos", INTEGER,
                            INTEGER, "java/util/ArrayList", INTEGER
                    }, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$megaBeard");
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 17. eternalstarlight: BehaviorManager#selectPhase Stream -> loop
    // -------------------------------------------------------------------------
    static boolean patchBehaviorManagerSelectPhase(ClassNode cn) {
        if (hasField(cn, "oalgo$megaPhase")) return false;
        MethodNode mn = findMethod(cn, "selectPhase", "()Ljava/util/Optional;");
        if (mn == null) return false;
        String phaseCls = "cn/leolezury/eternalstarlight/common/entity/living/phase/BehaviorPhase";
        if (findMethod(cn, "lambda$selectPhase$0", "(L" + phaseCls + ";)Z") == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode filt = prevReal(tl);
                AbstractInsnNode indy = prevReal(filt);
                AbstractInsnNode aload0 = prevReal(indy);
                AbstractInsnNode stream = prevReal(aload0);
                if (stream instanceof MethodInsnNode sm && "stream".equals(sm.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 0));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$filterPhases",
                            "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", false));
                    mn.instructions.insertBefore(stream, repl);
                    removeRange(mn.instructions, stream, tl);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$filterPhases", "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 2));
                    hi.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    hi.add(new InsnNode(DUP));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    hi.add(new VarInsnNode(ASTORE, 3));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 4));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_NEW, 5, new Object[]{"java/util/List", cn.name, INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 4));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 4));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, phaseCls));
                    hi.add(new VarInsnNode(ASTORE, 5));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new VarInsnNode(ALOAD, 5));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$selectPhase$0", "(L" + phaseCls + ";)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new VarInsnNode(ALOAD, 3));
                    hi.add(new VarInsnNode(ALOAD, 5));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    hi.add(new InsnNode(POP));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_NEW, 5, new Object[]{"java/util/List", cn.name, INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new IincInsnNode(4, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lDone);
                    hi.add(new FrameNode(F_NEW, 5, new Object[]{"java/util/List", cn.name, INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 3));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$megaPhase");
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 18. eternalstarlight: CaveMossCarpetBlock Arrays.stream(DIRECTIONS) -> cached List
    // -------------------------------------------------------------------------
    static boolean patchCaveMossCarpet(ClassNode cn) {
        if (hasField(cn, "oalgo$horizDirsList")) return false;
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!"getStateForPlacement".equals(mn.name) && !"updateShape".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                    AbstractInsnNode filt = prevReal(tl);
                    AbstractInsnNode indy = prevReal(filt);
                    AbstractInsnNode arrStr = prevReal(indy);
                    AbstractInsnNode getDirs = prevReal(arrStr);
                    if (arrStr instanceof MethodInsnNode am && "java/util/Arrays".equals(am.owner) && "stream".equals(am.name)
                            && getDirs instanceof FieldInsnNode gf && "DIRECTIONS".equals(gf.name)) {
                        mn.instructions.insertBefore(getDirs, new MethodInsnNode(INVOKESTATIC, cn.name,
                                "oalgo$horizDirs", "()Ljava/util/List;", false));
                        removeRange(mn.instructions, getDirs, tl);
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (!changed) return false;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$horizDirsList", "Ljava/util/List;", null, null));
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$horizDirs", "()Ljava/util/List;", null, null);
        InsnList hi = h.instructions;
        LabelNode lRet = new LabelNode();
        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$horizDirsList", "Ljava/util/List;"));
        hi.add(new InsnNode(DUP));
        hi.add(new JumpInsnNode(IFNONNULL, lRet));
        hi.add(new InsnNode(POP));
        hi.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/Direction", "NORTH", "Lnet/minecraft/core/Direction;"));
        hi.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/Direction", "SOUTH", "Lnet/minecraft/core/Direction;"));
        hi.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/Direction", "WEST", "Lnet/minecraft/core/Direction;"));
        hi.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/Direction", "EAST", "Lnet/minecraft/core/Direction;"));
        hi.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/util/List;", true));
        hi.add(new InsnNode(DUP));
        hi.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$horizDirsList", "Ljava/util/List;"));
        hi.add(lRet);
        hi.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/util/List"}));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }

    // -------------------------------------------------------------------------
    // 19. the_bumblezone: TagReplaceProcessor#processBlock Stream -> loop
    // -------------------------------------------------------------------------
    static boolean patchBumblezoneTagReplace(ClassNode cn) {
        if (hasField(cn, "oalgo$megaTagRep")) return false;
        MethodNode mn = findMethod(cn, "processBlock",
                "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;");
        if (mn == null) return false;
        if (findMethod(cn, "lambda$processBlock$3", "(Lnet/minecraft/world/level/block/Block;)Z") == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode coll && "java/util/stream/Stream".equals(coll.owner) && "collect".equals(coll.name)) {
                AbstractInsnNode toL = prevReal(coll);
                AbstractInsnNode filt = prevReal(toL);
                AbstractInsnNode indy = prevReal(filt);
                AbstractInsnNode stream = prevReal(indy);
                if (stream instanceof MethodInsnNode sm && "stream".equals(sm.name)
                        && toL instanceof MethodInsnNode tm && "java/util/stream/Collectors".equals(tm.owner)) {
                    mn.instructions.insertBefore(stream, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$filterDoublePlant", "(Ljava/util/List;)Ljava/util/List;", false));
                    removeRange(mn.instructions, stream, coll);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$filterDoublePlant", "(Ljava/util/List;)Ljava/util/List;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 1));
                    hi.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    hi.add(new InsnNode(DUP));
                    hi.add(new VarInsnNode(ILOAD, 1));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    hi.add(new VarInsnNode(ASTORE, 2));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new VarInsnNode(ILOAD, 1));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/Block"));
                    hi.add(new VarInsnNode(ASTORE, 4));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$processBlock$3", "(Lnet/minecraft/world/level/block/Block;)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new VarInsnNode(ALOAD, 2));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    hi.add(new InsnNode(POP));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new IincInsnNode(3, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lDone);
                    hi.add(new FrameNode(F_NEW, 4, new Object[]{"java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 2));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$megaTagRep");
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 20. TwilightForest: TFPortalBlock.playersNotified synchronizedSet wrapper
    // -------------------------------------------------------------------------
    static boolean patchTfPortalSyncWeakSet(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == PUTSTATIC && f.owner.equals(cn.name)
                    && "playersNotified".equals(f.name)) {
                AbstractInsnNode prev = prevReal(f);
                if (prev instanceof MethodInsnNode m && "java/util/Collections".equals(m.owner)
                        && "synchronizedSet".equals(m.name)) {
                    return false;
                }
                if (prev instanceof MethodInsnNode m && "java/util/Collections".equals(m.owner)
                        && "newSetFromMap".equals(m.name)) {
                    clinit.instructions.insertBefore(f, new MethodInsnNode(INVOKESTATIC, "java/util/Collections",
                            "synchronizedSet", "(Ljava/util/Set;)Ljava/util/Set;", false));
                    return true;
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 21. IceAndFire: MessageDragonControl.LAST_POSITION synchronizedMap wrapper
    // -------------------------------------------------------------------------
    static boolean patchIafDragonControlSyncWeakMap(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == PUTSTATIC && f.owner.equals(cn.name)
                    && "LAST_POSITION".equals(f.name)) {
                AbstractInsnNode prev = prevReal(f);
                if (prev instanceof MethodInsnNode m && "java/util/Collections".equals(m.owner)
                        && "synchronizedMap".equals(m.name)) {
                    return false;
                }
                if (prev instanceof MethodInsnNode m && "java/util/WeakHashMap".equals(m.owner)
                        && "<init>".equals(m.name)) {
                    clinit.instructions.insertBefore(f, new MethodInsnNode(INVOKESTATIC, "java/util/Collections",
                            "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                    return true;
                }
            }
        }
        return false;
    }
}
"""


def _check_or_apply_json_fixes(jar_path: Path, apply: bool) -> tuple[bool, list[str]]:
    """Apply/check JSON structure pool fixes for DungeonsAndTaverns & Worldgen-Suite."""
    jn = jar_path.name
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    if jn == "Worldgen-Suite-26.4.jar":
        with zipfile.ZipFile(jar_path, "r") as zf:
            if FOUNDRY_CORRIDOR_GEARS_PATH not in zf.namelist():
                replacements[FOUNDRY_CORRIDOR_GEARS_PATH] = FOUNDRY_CORRIDOR_GEARS_JSON
                notes.append(f"add {FOUNDRY_CORRIDOR_GEARS_PATH}")
    elif jn == "DungeonsAndTaverns-Suite-26.4.jar":
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for pool_path, bad_locs in DT_POOL_PRUNE.items():
                if pool_path not in names:
                    continue
                orig_raw = zf.read(pool_path)
                obj = json.loads(orig_raw.decode("utf-8"))
                elems = obj.get("elements", [])
                kept = [
                    e for e in elems
                    if e.get("element", {}).get("location") not in bad_locs
                ]
                if len(kept) != len(elems):
                    pruned = len(elems) - len(kept)
                    if not kept:
                        kept = [{"weight": 1, "element": {"element_type": "minecraft:empty_pool_element"}}]
                    obj["elements"] = kept
                    replacements[pool_path] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                    notes.append(f"prune {pruned} missing ref(s) in {pool_path}")

    if not replacements:
        return False, notes
    if not apply:
        return True, notes

    tmp = jar_path.with_name(jar_path.name + ".jsontmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    write_zip_entry(zout, info, data)
                for add_name in sorted(replacements):
                    if add_name not in seen:
                        zi = zipfile.ZipInfo(add_name, date_time=(2026, 1, 1, 0, 0, 0))
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, replacements[add_name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar_path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return True, notes


def _run_java_pass(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    cp_sep = ";" if sys.platform == "win32" else ":"
    with tempfile.TemporaryDirectory(prefix="oalgo_megaworld_") as td:
        src = Path(td) / "PatchMegaWorld.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=td,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2
        cmd = [java, "-cp", f"{td}{cp_sep}{asm_cp}", "PatchMegaWorld", mode, *[str(j) for j in jars]]
        run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        sys.stdout.write(run.stdout)
        if "MEGA_WORLD_SUMMARY" not in run.stdout:
            return 2
        return run.returncode


def resolve_targets(raw_targets: list[Path]) -> list[Path]:
    out: list[Path] = []
    for t in raw_targets:
        if t.is_dir():
            for name in SLICE_JARS:
                p = t / name
                if p.is_file():
                    out.append(p)
        elif t.is_file():
            out.append(t)
        else:
            raise FileNotFoundError(f"Target not found: {t}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mega Slice 4 bytecode + JSON + J25 optimizer")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("targets", nargs="+", type=Path)
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    apply = args.apply
    jars = resolve_targets(args.targets)
    if not jars:
        sys.stderr.write("No target JARs found.\n")
        return 2

    any_pending = False

    # 1. JSON template_pool fixes
    for j in jars:
        if j.name in ("Worldgen-Suite-26.4.jar", "DungeonsAndTaverns-Suite-26.4.jar"):
            changed, notes = _check_or_apply_json_fixes(j, apply=apply)
            print(f"JSON JAR={j.name} mode={mode} changed={changed} notes={notes}")
            if changed:
                any_pending = True

    # 2. Targeted OW2 ASM bytecode fixes
    java_jars = [j for j in jars if j.name != "DungeonsAndTaverns-Suite-26.4.jar"]
    if java_jars:
        rc = _run_java_pass(mode, java_jars, args.asm_dir)
        if rc == 2:
            return 2
        if rc == 1:
            any_pending = True

        # 3. Shared Java 25 lazy-helper optimization engine (idempotent, zero <clinit> side effects)
        rc2 = j25_opt_core.run_engine(mode, java_jars, asm_dir=args.asm_dir)
        if rc2 == 2:
            return 2
        if rc2 == 1:
            any_pending = True

    if apply:
        for j in jars:
            verify_zip_integrity(j)

    if not apply and any_pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
