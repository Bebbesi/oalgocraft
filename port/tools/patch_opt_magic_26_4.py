#!/usr/bin/env python3
"""Phase B Optimization Patcher — Magic Suites (Slice 7) for MC 26.4 / Java 25.

Targets (in <mods> directory or explicit jar path(s)):
  1. goety-3.2.3.jar:
     - com/Vivideru/Goety/common/world/structures/StructureTerrain.sitesNear:
       Cache IdentityHashMap<Structure, Profile> per Registry identity (early-exit
       when dimension has 0 profiled structures; eliminates Registry.getResourceKey
       + Optional + double PROFILES lookup), and skip empty chunk.getAllStarts().
     - com/Polarice3/Goety/client/render/block/ResonanceCrystalRenderer.render:
       Fix O(N^2) rendering bug (hoist renderColourCubes + draw + ColorUtil
       outside the BlockPos loop).
     - com/Polarice3/Goety/common/blocks/entities/BlackCrystalBlockEntity.tick:
       Throttle idle target==null LivingEntity AABB scan + RADIUS enchantment
       lookup to 1/8 ticks staggered by worldPosition.hashCode().
     - assets/goety/sounds.json:
       Losslessly set "stream": true on 5 SFX entries >150 KB (apostle_shade,
       void_rift, flame_construct_loop, wight_loop, scary_recite).
  2. IronsSpellbooks-Suite-26.4.jar:
     - io/redspace/ironsspellbooks/entity/mobs/frozen_humanoid/FrozenHumanoidRenderer.extractRenderState:
       Cache dummy LivingEntity and texture rectangularity per
       (WeakReference<ClientLevel>, EntityType) so EntityType.create is not run
       every render frame; record failed types per level to stop LOGGER.error spam.
     - io/redspace/ironsspellbooks/entity/spells/ice_spike/IceSpikeEntity.tick:
       Guard refreshDimensions() behind tickCount <= 1 || tickCount == waitTime
       || spikeSize != lastSpikeSize.
     - assets/irons_spellbooks/sounds.json:
       Losslessly set "stream": true on 11 music discs / boss music / ambience
       entries >100 KB (~3.38 MB Vorbis / ~30-40 MB decoded PCM RAM saved).
  3. ArsNouveau-Suite-26.4.jar:
     - data/ars_additions/worldgen/processor_list/arcane_library.json:
       Deduplicate mathematically unreachable duplicate blockstate_match (always_true)
       and duplicate probability==1.0 random_blockstate_match rules (308 -> 44).
     - com/hollingsworth/arsnouveau/common/block/tile/MobJarTile.tick:
       Prepend this.level == null guard and replace Exception.printStackTrace()
       with 60s-throttled SLF4J warn logging.
     - com/hollingsworth/arsnouveau/common/entity/Starbuncle.tick:
       Replace two System.out.println() calls in catch with 60s-throttled SLF4J
       warn logging.
     - com/hollingsworth/arsnouveau/common/entity/GiftStarbuncle.tick:
       Throttle server-side ItemEntity AABB scan to 1/8 ticks staggered by entity ID.
     - com/hollingsworth/arsnouveau/client/renderer/tile/IntangibleAirRenderer.extractRenderState:
       Reuse a ThreadLocal<ArrayList> scratch list for BlockStateModel.collectParts().

Hard invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES / EXPAND_FRAMES).
  - Built-in OW2 ASM CheckClassAdapter + Analyzer(BasicVerifier) on every output class.
  - Preserves ZIP_STORED on META-INF/jarjar/*.jar (and any originally stored entries).
  - Strips META-INF/*.{SF,RSA,DSA,EC} only when rewriting a modified jar.
  - Atomic temp-file write + strict idempotency (--check / --apply / --mods).

Usage:
  py -3.14 port/tools/patch_opt_magic_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_opt_magic_26_4.py --mods <dir> --apply
  py -3.14 port/tools/patch_opt_magic_26_4.py --check <jar_or_dir>...
  py -3.14 port/tools/patch_opt_magic_26_4.py --apply <jar_or_dir>...
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jar_tools  # noqa: E402

GOETY_JAR = "goety-3.2.3.jar"
ISS_JAR = "IronsSpellbooks-Suite-26.4.jar"
ARS_JAR = "ArsNouveau-Suite-26.4.jar"
TARGET_JARS = (GOETY_JAR, ISS_JAR, ARS_JAR)
TARGET_SET = set(TARGET_JARS)

MARKER = "oalgo$optMagicPatched"
MARKER_BYTES = b"oalgo$optMagicPatched"

GOETY_STREAM_EVENTS = (
    "apostle_shade",
    "void_rift",
    "flame_construct_loop",
    "wight_loop",
    "scary_recite",
)

ISS_STREAM_EVENTS = (
    "music.whispers_of_ice",
    "music.dead_king_lullaby",
    "music.flame_still_burns",
    "entity.dead_king.music.second_phase_melody_alt",
    "entity.dead_king.music.first_phase_accent_01",
    "entity.dead_king.music.first_phase_melody",
    "entity.dead_king.ambience",
    "entity.dead_king.music.intro",
    "music.fire_boss.bells_b",
    "music.fire_boss.melody_a",
    "music.fire_boss.melody_b",
)

CLASSES_BY_JAR: dict[str, tuple[str, ...]] = {
    GOETY_JAR: (
        "com/Vivideru/Goety/common/world/structures/StructureTerrain.class",
        "com/Polarice3/Goety/client/render/block/ResonanceCrystalRenderer.class",
        "com/Polarice3/Goety/common/blocks/entities/BlackCrystalBlockEntity.class",
    ),
    ISS_JAR: (
        "io/redspace/ironsspellbooks/entity/mobs/frozen_humanoid/FrozenHumanoidRenderer.class",
        "io/redspace/ironsspellbooks/entity/spells/ice_spike/IceSpikeEntity.class",
    ),
    ARS_JAR: (
        "com/hollingsworth/arsnouveau/common/block/tile/MobJarTile.class",
        "com/hollingsworth/arsnouveau/common/entity/Starbuncle.class",
        "com/hollingsworth/arsnouveau/common/entity/GiftStarbuncle.class",
        "com/hollingsworth/arsnouveau/client/renderer/tile/IntangibleAirRenderer.class",
    ),
}

ASM_TRANSFORMER_JAVA = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class OptMagicTransformer implements Opcodes {
    private static final String MARKER = "oalgo$optMagicPatched";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] input = Files.readAllBytes(Path.of(args[1]));
        byte[] output;
        switch (mode) {
            case "StructureTerrain" -> output = patchStructureTerrain(input);
            case "ResonanceCrystalRenderer" -> output = patchResonanceCrystalRenderer(input);
            case "BlackCrystalBlockEntity" -> output = patchBlackCrystalBlockEntity(input);
            case "FrozenHumanoidRenderer" -> output = patchFrozenHumanoidRenderer(input);
            case "IceSpikeEntity" -> output = patchIceSpikeEntity(input);
            case "MobJarTile" -> output = patchMobJarTile(input);
            case "Starbuncle" -> output = patchStarbuncle(input);
            case "GiftStarbuncle" -> output = patchGiftStarbuncle(input);
            case "IntangibleAirRenderer" -> output = patchIntangibleAirRenderer(input);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        verify(output, mode);
        Files.write(Path.of(args[2]), output);
    }

    private static ClassNode readNode(byte[] bytes) {
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeNode(byte[] orig, ClassNode cn) {
        ensureMarker(cn);
        ClassWriter cw = new ClassWriter(new ClassReader(orig), ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static void addFieldIfMissing(ClassNode cn, int acc, String name, String desc, Object val) {
        if (!hasField(cn, name, desc)) {
            cn.fields.add(new FieldNode(acc, name, desc, null, val));
        }
    }

    private static void ensureMarker(ClassNode cn) {
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", Integer.valueOf(1));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static void verify(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        StringWriter sw = new StringWriter();
        try {
            cr.accept(new CheckClassAdapter(cw, false), 0);
        } catch (Throwable t) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + t, t);
        }
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(bytes).accept(cn, 0);
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fieldKeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc + " in " + label);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methodKeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + m.name + m.desc + " in " + label);
            }
            if (m.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, m);
            } catch (Throwable t) {
                PrintWriter pw = new PrintWriter(sw);
                t.printStackTrace(pw);
                throw new IllegalStateException("BasicVerifier failed for " + label + "." + m.name + m.desc + "\n" + sw, t);
            }
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getPrevious();
        return n;
    }

    // ------------------------------------------------------------------
    // 1. goety: StructureTerrain.sitesNear
    // ------------------------------------------------------------------
    private static byte[] patchStructureTerrain(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/Vivideru/Goety/common/world/structures/StructureTerrain";
        String profile = "com/Vivideru/Goety/common/world/structures/StructureTerrain$Profile";
        String site = "com/Vivideru/Goety/common/world/structures/StructureTerrain$Site";
        String approach = "com/Vivideru/Goety/common/world/structures/StructureTerrain$Approach";

        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$cachedReg", "Lnet/minecraft/core/Registry;", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$profileByObj", "Ljava/util/IdentityHashMap;", null);

        // Helper: private static synthetic IdentityHashMap oalgo$profilesFor(Registry reg)
        String hDesc = "(Lnet/minecraft/core/Registry;)Ljava/util/IdentityHashMap;";
        if (!hasMethod(cn, "oalgo$profilesFor", hDesc)) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$profilesFor", hDesc, null, null);
            Label lBuild = new Label();
            Label lLoop = new Label();
            Label lNext = new Label();
            Label lDone = new Label();

            hm.visitFieldInsn(GETSTATIC, owner, "oalgo$profileByObj", "Ljava/util/IdentityHashMap;");
            hm.visitVarInsn(ASTORE, 1);
            hm.visitFieldInsn(GETSTATIC, owner, "oalgo$cachedReg", "Lnet/minecraft/core/Registry;");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitJumpInsn(IF_ACMPNE, lBuild);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitJumpInsn(IFNULL, lBuild);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitInsn(ARETURN);

            hm.visitLabel(lBuild);
            hm.visitFrame(F_FULL, 2, new Object[]{"net/minecraft/core/Registry", "java/util/IdentityHashMap"}, 0, new Object[]{});
            hm.visitTypeInsn(NEW, "java/util/IdentityHashMap");
            hm.visitInsn(DUP);
            hm.visitMethodInsn(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false);
            hm.visitVarInsn(ASTORE, 1);
            hm.visitFieldInsn(GETSTATIC, owner, "PROFILES", "Ljava/util/Map;");
            hm.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true);
            hm.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true);
            hm.visitVarInsn(ASTORE, 2);

            hm.visitLabel(lLoop);
            hm.visitFrame(F_FULL, 3, new Object[]{"net/minecraft/core/Registry", "java/util/IdentityHashMap", "java/util/Iterator"}, 0, new Object[]{});
            hm.visitVarInsn(ALOAD, 2);
            hm.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
            hm.visitJumpInsn(IFEQ, lDone);
            hm.visitVarInsn(ALOAD, 2);
            hm.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
            hm.visitTypeInsn(CHECKCAST, "java/util/Map$Entry");
            hm.visitVarInsn(ASTORE, 3);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitVarInsn(ALOAD, 3);
            hm.visitMethodInsn(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true);
            hm.visitTypeInsn(CHECKCAST, "net/minecraft/resources/ResourceKey");
            hm.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/core/Registry", "getValue", "(Lnet/minecraft/resources/ResourceKey;)Ljava/lang/Object;", true);
            hm.visitVarInsn(ASTORE, 4);
            hm.visitVarInsn(ALOAD, 4);
            hm.visitJumpInsn(IFNULL, lNext);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitVarInsn(ALOAD, 4);
            hm.visitVarInsn(ALOAD, 3);
            hm.visitMethodInsn(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true);
            hm.visitMethodInsn(INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
            hm.visitInsn(POP);

            hm.visitLabel(lNext);
            hm.visitFrame(F_FULL, 3, new Object[]{"net/minecraft/core/Registry", "java/util/IdentityHashMap", "java/util/Iterator"}, 0, new Object[]{});
            hm.visitJumpInsn(GOTO, lLoop);

            hm.visitLabel(lDone);
            hm.visitFrame(F_FULL, 2, new Object[]{"net/minecraft/core/Registry", "java/util/IdentityHashMap"}, 0, new Object[]{});
            hm.visitVarInsn(ALOAD, 1);
            hm.visitFieldInsn(PUTSTATIC, owner, "oalgo$profileByObj", "Ljava/util/IdentityHashMap;");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitFieldInsn(PUTSTATIC, owner, "oalgo$cachedReg", "Lnet/minecraft/core/Registry;");
            hm.visitVarInsn(ALOAD, 1);
            hm.visitInsn(ARETURN);
            cn.methods.add(hm);
        }

        // Rename sitesNear? No, mutate sitesNear cleanly while preserving groundPieces/approaches/Site
        String sDesc = "(Lnet/minecraft/server/level/WorldGenRegion;Lnet/minecraft/world/level/ChunkPos;)Ljava/util/List;";
        MethodNode mn = findMethod(cn, "sitesNear", sDesc);
        // Verify expected shape: starts with registryAccess().lookupOrThrow(...) -> ASTORE 2
        // Replace slot 2 type in ALL FrameNodes from net/minecraft/core/Registry -> java/util/IdentityHashMap
        // and verify chunk.getAllStarts() + getResourceKey replacement.
        AbstractInsnNode astore2 = null;
        AbstractInsnNode getAllStarts = null;
        AbstractInsnNode keyLookupStart = null;
        AbstractInsnNode profileStore12 = null;
        Label continueEntryLabel = null;
        Label nextChunkLabel = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (astore2 == null && n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 2) {
                astore2 = n;
            }
            if (getAllStarts == null && n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/chunk/ChunkAccess")
                    && mi.name.equals("getAllStarts")) {
                getAllStarts = n;
            }
            if (keyLookupStart == null && n instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 2) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof VarInsnNode vi2 && vi2.getOpcode() == ALOAD && vi2.var == 10) {
                    keyLookupStart = n;
                }
            }
            if (keyLookupStart != null && profileStore12 == null
                    && n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 12) {
                profileStore12 = n;
            }
        }
        if (astore2 == null || getAllStarts == null || keyLookupStart == null || profileStore12 == null) {
            throw new IllegalStateException("StructureTerrain.sitesNear bytecode mismatch: a2=" + astore2 + " gas=" + getAllStarts + " kls=" + keyLookupStart + " p12=" + profileStore12);
        }
        // Locate continueEntryLabel (target of Optional.isEmpty IFNE) and nextChunkLabel (target of hasChunk IFNE / IFEQ)
        for (AbstractInsnNode n = keyLookupStart; n != profileStore12; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFNE && continueEntryLabel == null) {
                continueEntryLabel = ji.label.getLabel();
            }
        }
        AbstractInsnNode gasEntrySet = nextReal(getAllStarts.getNext());
        if (!(gasEntrySet instanceof MethodInsnNode em) || !em.name.equals("entrySet")) {
            throw new IllegalStateException("Expected entrySet() after getAllStarts()");
        }
        // Find nextChunkLabel: iterator loop exit IFEQ inside getAllStarts loop
        for (AbstractInsnNode n = gasEntrySet; n != keyLookupStart; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                nextChunkLabel = ji.label.getLabel();
                break;
            }
        }
        if (continueEntryLabel == null || nextChunkLabel == null) {
            throw new IllegalStateException("Missing loop labels in sitesNear");
        }

        // Note: update FrameNodes slot 2 type BEFORE mutating
        // Rewrite via clean full method replacement? Wait — surgical edit preserves bci 216..469 verbatim!
        // First rewrite FrameNodes using EXPAND_FRAMES? NO: never EXPAND_FRAMES on write!
        // We replace sitesNear instructions using an exact normalized rewrite only where frames are compressed ->
        // Check first: if sitesNear has compressed frames (F_APPEND/F_SAME/etc.), modifying slot 2 requires F_FULL only
        // at labels whose live locals include slot 2. To be 100% immune to compressed-frame drift, rewrite sitesNear
        // cleanly using exact instructions & F_FULL frames (preserving exact groundPieces/approaches/Site calls!).
        // Check exact local/call pattern of sitesNear by rebuilding with F_FULL frames:
        MethodNode repl = new MethodNode(mn.access, mn.name, mn.desc, mn.signature,
                mn.exceptions == null ? null : mn.exceptions.toArray(new String[0]));

        Label lStart = new Label();
        Label lDxLoop = new Label();
        Label lDzLoop = new Label();
        Label lTryStart = new Label();
        Label lTryEnd = new Label();
        Label lCatch = new Label();
        Label lGotChunk = new Label();
        Label lEntryLoop = new Label();
        Label lForeLoop = new Label();
        Label lForeDone = new Label();
        Label lPieceLoop = new Label();
        Label lAfterPieces = new Label();
        Label lNextDz = new Label();
        Label lNextDx = new Label();
        Label lReturn = new Label();

        repl.visitTryCatchBlock(lTryStart, lTryEnd, lCatch, "java/lang/RuntimeException");

        // IdentityHashMap profileMap = oalgo$profilesFor(region.registryAccess().lookupOrThrow(Registries.STRUCTURE));
        // if (profileMap.isEmpty()) return List.of();
        repl.visitVarInsn(ALOAD, 0);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false);
        repl.visitFieldInsn(GETSTATIC, "net/minecraft/core/registries/Registries", "STRUCTURE", "Lnet/minecraft/resources/ResourceKey;");
        repl.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true);
        repl.visitMethodInsn(INVOKESTATIC, owner, "oalgo$profilesFor", hDesc, false);
        repl.visitVarInsn(ASTORE, 2);
        repl.visitVarInsn(ALOAD, 2);
        repl.visitMethodInsn(INVOKEVIRTUAL, "java/util/IdentityHashMap", "isEmpty", "()Z", false);
        repl.visitJumpInsn(IFEQ, lStart);
        repl.visitMethodInsn(INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true);
        repl.visitInsn(ARETURN);

        repl.visitLabel(lStart);
        repl.visitFrame(F_FULL, 3, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap"}, 0, new Object[]{});
        repl.visitTypeInsn(NEW, "java/util/ArrayList");
        repl.visitInsn(DUP);
        repl.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        repl.visitVarInsn(ASTORE, 3);

        repl.visitIntInsn(BIPUSH, -8);
        repl.visitVarInsn(ISTORE, 4);
        repl.visitLabel(lDxLoop);
        repl.visitFrame(F_FULL, 5, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER}, 0, new Object[]{});
        repl.visitVarInsn(ILOAD, 4);
        repl.visitIntInsn(BIPUSH, 8);
        repl.visitJumpInsn(IF_ICMPGT, lReturn);

        repl.visitIntInsn(BIPUSH, -8);
        repl.visitVarInsn(ISTORE, 5);
        repl.visitLabel(lDzLoop);
        repl.visitFrame(F_FULL, 6, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER}, 0, new Object[]{});
        repl.visitVarInsn(ILOAD, 5);
        repl.visitIntInsn(BIPUSH, 8);
        repl.visitJumpInsn(IF_ICMPGT, lNextDx);

        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "x", "()I", false);
        repl.visitVarInsn(ILOAD, 4);
        repl.visitInsn(IADD);
        repl.visitVarInsn(ISTORE, 6);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "z", "()I", false);
        repl.visitVarInsn(ILOAD, 5);
        repl.visitInsn(IADD);
        repl.visitVarInsn(ISTORE, 7);

        repl.visitVarInsn(ALOAD, 0);
        repl.visitVarInsn(ILOAD, 6);
        repl.visitVarInsn(ILOAD, 7);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "hasChunk", "(II)Z", false);
        repl.visitJumpInsn(IFEQ, lNextDz);

        repl.visitLabel(lTryStart);
        repl.visitVarInsn(ALOAD, 0);
        repl.visitVarInsn(ILOAD, 6);
        repl.visitVarInsn(ILOAD, 7);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "getChunk", "(II)Lnet/minecraft/world/level/chunk/ChunkAccess;", false);
        repl.visitVarInsn(ASTORE, 8);
        repl.visitLabel(lTryEnd);
        repl.visitJumpInsn(GOTO, lGotChunk);

        repl.visitLabel(lCatch);
        repl.visitFrame(F_FULL, 8, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER}, 1, new Object[]{"java/lang/RuntimeException"});
        repl.visitVarInsn(ASTORE, 9);
        repl.visitJumpInsn(GOTO, lNextDz);

        repl.visitLabel(lGotChunk);
        repl.visitFrame(F_FULL, 9, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "net/minecraft/world/level/chunk/ChunkAccess"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 8);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess", "getAllStarts", "()Ljava/util/Map;", false);
        repl.visitVarInsn(ASTORE, 9);
        repl.visitVarInsn(ALOAD, 9);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true);
        repl.visitJumpInsn(IFNE, lNextDz);
        repl.visitVarInsn(ALOAD, 9);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true);
        repl.visitVarInsn(ASTORE, 10);

        repl.visitLabel(lEntryLoop);
        repl.visitFrame(F_FULL, 11, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "net/minecraft/world/level/chunk/ChunkAccess", "java/util/Map", "java/util/Iterator"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 10);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        repl.visitJumpInsn(IFEQ, lNextDz);
        repl.visitVarInsn(ALOAD, 10);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, "java/util/Map$Entry");
        repl.visitVarInsn(ASTORE, 11);

        // Single IdentityHashMap lookup instead of Registry.getResourceKey + Optional + double PROFILES lookup
        repl.visitVarInsn(ALOAD, 2);
        repl.visitVarInsn(ALOAD, 11);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true);
        repl.visitMethodInsn(INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        repl.visitTypeInsn(CHECKCAST, profile);
        repl.visitVarInsn(ASTORE, 12);
        repl.visitVarInsn(ALOAD, 12);
        repl.visitJumpInsn(IFNULL, lEntryLoop);

        repl.visitVarInsn(ALOAD, 11);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/world/level/levelgen/structure/StructureStart");
        repl.visitVarInsn(ASTORE, 13);
        repl.visitVarInsn(ALOAD, 13);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/StructureStart", "getPieces", "()Ljava/util/List;", false);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        repl.visitJumpInsn(IFNE, lEntryLoop);

        repl.visitVarInsn(ALOAD, 13);
        repl.visitVarInsn(ALOAD, 12);
        repl.visitMethodInsn(INVOKESTATIC, owner, "groundPieces", "(Lnet/minecraft/world/level/levelgen/structure/StructureStart;L" + profile + ";)Ljava/util/List;", false);
        repl.visitVarInsn(ASTORE, 14);
        repl.visitVarInsn(ALOAD, 14);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        repl.visitJumpInsn(IFNE, lEntryLoop);

        repl.visitTypeInsn(NEW, "java/util/ArrayList");
        repl.visitInsn(DUP);
        repl.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        repl.visitVarInsn(ASTORE, 15);
        repl.visitVarInsn(ALOAD, 13);
        repl.visitMethodInsn(INVOKESTATIC, owner, "approaches", "(Lnet/minecraft/world/level/levelgen/structure/StructureStart;)Ljava/util/List;", false);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        repl.visitVarInsn(ASTORE, 16);

        repl.visitLabel(lForeLoop);
        repl.visitFrame(F_FULL, 17, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "net/minecraft/world/level/chunk/ChunkAccess", "java/util/Map", "java/util/Iterator", "java/util/Map$Entry", profile, "net/minecraft/world/level/levelgen/structure/StructureStart", "java/util/List", "java/util/List", "java/util/Iterator"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 16);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        repl.visitJumpInsn(IFEQ, lForeDone);
        repl.visitVarInsn(ALOAD, 16);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, approach);
        repl.visitMethodInsn(INVOKEVIRTUAL, approach, "forecourt", "()Lnet/minecraft/world/level/levelgen/structure/BoundingBox;", false);
        repl.visitVarInsn(ASTORE, 17);
        repl.visitVarInsn(ALOAD, 15);
        repl.visitVarInsn(ALOAD, 17);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        repl.visitInsn(POP);
        repl.visitJumpInsn(GOTO, lForeLoop);

        repl.visitLabel(lForeDone);
        repl.visitFrame(F_FULL, 16, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "net/minecraft/world/level/chunk/ChunkAccess", "java/util/Map", "java/util/Iterator", "java/util/Map$Entry", profile, "net/minecraft/world/level/levelgen/structure/StructureStart", "java/util/List", "java/util/List"}, 0, new Object[]{});
        // int reach = profile.reach() + 10 + 1;
        repl.visitVarInsn(ALOAD, 12);
        repl.visitMethodInsn(INVOKEVIRTUAL, profile, "reach", "()I", false);
        repl.visitIntInsn(BIPUSH, 11);
        repl.visitInsn(IADD);
        repl.visitVarInsn(ISTORE, 16);

        // chunk block bounds: minX = center.getMinBlockX() - reach, maxX = center.getMaxBlockX() + reach, same Z
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMinBlockX", "()I", false);
        repl.visitVarInsn(ILOAD, 16);
        repl.visitInsn(ISUB);
        repl.visitVarInsn(ISTORE, 17);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMaxBlockX", "()I", false);
        repl.visitVarInsn(ILOAD, 16);
        repl.visitInsn(IADD);
        repl.visitVarInsn(ISTORE, 18);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMinBlockZ", "()I", false);
        repl.visitVarInsn(ILOAD, 16);
        repl.visitInsn(ISUB);
        repl.visitVarInsn(ISTORE, 19);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMaxBlockZ", "()I", false);
        repl.visitVarInsn(ILOAD, 16);
        repl.visitInsn(IADD);
        repl.visitVarInsn(ISTORE, 20);

        repl.visitInsn(ICONST_0);
        repl.visitVarInsn(ISTORE, 21);
        repl.visitVarInsn(ALOAD, 14);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        repl.visitVarInsn(ASTORE, 22);

        repl.visitLabel(lPieceLoop);
        repl.visitFrame(F_FULL, 23, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "net/minecraft/world/level/chunk/ChunkAccess", "java/util/Map", "java/util/Iterator", "java/util/Map$Entry", profile, "net/minecraft/world/level/levelgen/structure/StructureStart", "java/util/List", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, "java/util/Iterator"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 22);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        repl.visitJumpInsn(IFEQ, lAfterPieces);
        repl.visitVarInsn(ALOAD, 22);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/world/level/levelgen/structure/BoundingBox");
        repl.visitVarInsn(ASTORE, 23);
        repl.visitVarInsn(ALOAD, 23);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "maxX", "()I", false);
        repl.visitVarInsn(ILOAD, 17);
        repl.visitJumpInsn(IF_ICMPLT, lPieceLoop);
        repl.visitVarInsn(ALOAD, 23);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "minX", "()I", false);
        repl.visitVarInsn(ILOAD, 18);
        repl.visitJumpInsn(IF_ICMPGT, lPieceLoop);
        repl.visitVarInsn(ALOAD, 23);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "maxZ", "()I", false);
        repl.visitVarInsn(ILOAD, 19);
        repl.visitJumpInsn(IF_ICMPLT, lPieceLoop);
        repl.visitVarInsn(ALOAD, 23);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "minZ", "()I", false);
        repl.visitVarInsn(ILOAD, 20);
        repl.visitJumpInsn(IF_ICMPGT, lPieceLoop);
        repl.visitInsn(ICONST_1);
        repl.visitVarInsn(ISTORE, 21);
        repl.visitJumpInsn(GOTO, lAfterPieces);

        repl.visitLabel(lAfterPieces);
        repl.visitFrame(F_FULL, 22, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, "net/minecraft/world/level/chunk/ChunkAccess", "java/util/Map", "java/util/Iterator", "java/util/Map$Entry", profile, "net/minecraft/world/level/levelgen/structure/StructureStart", "java/util/List", "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
        repl.visitVarInsn(ILOAD, 21);
        repl.visitJumpInsn(IFEQ, lEntryLoop);
        repl.visitVarInsn(ALOAD, 3);
        repl.visitTypeInsn(NEW, site);
        repl.visitInsn(DUP);
        repl.visitVarInsn(ALOAD, 12);
        repl.visitVarInsn(ALOAD, 14);
        repl.visitVarInsn(ALOAD, 15);
        repl.visitMethodInsn(INVOKESPECIAL, site, "<init>", "(L" + profile + ";Ljava/util/List;Ljava/util/List;)V", false);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        repl.visitInsn(POP);
        repl.visitJumpInsn(GOTO, lEntryLoop);

        repl.visitLabel(lNextDz);
        repl.visitFrame(F_FULL, 6, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER, INTEGER}, 0, new Object[]{});
        repl.visitIincInsn(5, 1);
        repl.visitJumpInsn(GOTO, lDzLoop);

        repl.visitLabel(lNextDx);
        repl.visitFrame(F_FULL, 5, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List", INTEGER}, 0, new Object[]{});
        repl.visitIincInsn(4, 1);
        repl.visitJumpInsn(GOTO, lDxLoop);

        repl.visitLabel(lReturn);
        repl.visitFrame(F_FULL, 4, new Object[]{"net/minecraft/server/level/WorldGenRegion", "net/minecraft/world/level/ChunkPos", "java/util/IdentityHashMap", "java/util/List"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 3);
        repl.visitInsn(ARETURN);

        int idx = cn.methods.indexOf(mn);
        cn.methods.set(idx, repl);
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 2. goety: ResonanceCrystalRenderer.render (O(N^2) -> O(N))
    // ------------------------------------------------------------------
    private static byte[] patchResonanceCrystalRenderer(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/Polarice3/Goety/client/render/block/ResonanceCrystalRenderer";
        String be = "com/Polarice3/Goety/common/blocks/entities/ResonanceCrystalBlockEntity";
        String desc = "(L" + be + ";FLcom/mojang/blaze3d/vertex/PoseStack;Lcom/Polarice3/Goety/client/render/GoetyBufferSource;II)V";
        MethodNode mn = findMethod(cn, "render", desc);

        MethodNode repl = new MethodNode(mn.access, mn.name, mn.desc, mn.signature,
                mn.exceptions == null ? null : mn.exceptions.toArray(new String[0]));

        Label lRet = new Label();
        Label lLoop = new Label();
        Label lDraw = new Label();

        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, be, "isShowBlock", "()Z", false);
        repl.visitJumpInsn(IFEQ, lRet);

        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, be, "getBlockPosList", "()Ljava/util/List;", false);
        repl.visitVarInsn(ASTORE, 7);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        repl.visitJumpInsn(IFNE, lRet);

        // Single ColorUtil instance per frame (no aliasing risk even if mutated)
        repl.visitTypeInsn(NEW, "com/Polarice3/Goety/utils/ColorUtil");
        repl.visitInsn(DUP);
        repl.visitLdcInsn(Integer.valueOf(6786962));
        repl.visitMethodInsn(INVOKESPECIAL, "com/Polarice3/Goety/utils/ColorUtil", "<init>", "(I)V", false);
        repl.visitVarInsn(ASTORE, 8);

        repl.visitTypeInsn(NEW, "java/util/HashMap");
        repl.visitInsn(DUP);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "size", "()I", true);
        repl.visitInsn(ICONST_2);
        repl.visitInsn(IMUL);
        repl.visitMethodInsn(INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false);
        repl.visitVarInsn(ASTORE, 9);

        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        repl.visitVarInsn(ASTORE, 10);

        repl.visitLabel(lLoop);
        repl.visitFrame(F_FULL, 11, new Object[]{
                owner, be, FLOAT, "com/mojang/blaze3d/vertex/PoseStack",
                "com/Polarice3/Goety/client/render/GoetyBufferSource", INTEGER, INTEGER,
                "java/util/List", "com/Polarice3/Goety/utils/ColorUtil",
                "java/util/Map", "java/util/Iterator"
        }, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 10);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        repl.visitJumpInsn(IFEQ, lDraw);
        repl.visitVarInsn(ALOAD, 10);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/core/BlockPos");
        repl.visitVarInsn(ASTORE, 11);
        repl.visitVarInsn(ALOAD, 9);
        repl.visitVarInsn(ALOAD, 11);
        repl.visitVarInsn(ALOAD, 8);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        repl.visitInsn(POP);
        repl.visitJumpInsn(GOTO, lLoop);

        repl.visitLabel(lDraw);
        repl.visitFrame(F_FULL, 10, new Object[]{
                owner, be, FLOAT, "com/mojang/blaze3d/vertex/PoseStack",
                "com/Polarice3/Goety/client/render/GoetyBufferSource", INTEGER, INTEGER,
                "java/util/List", "com/Polarice3/Goety/utils/ColorUtil", "java/util/Map"
        }, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKEVIRTUAL, be, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false);
        repl.visitMethodInsn(INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atLowerCornerOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false);
        repl.visitVarInsn(ASTORE, 10);
        repl.visitVarInsn(ALOAD, 3);
        repl.visitVarInsn(ALOAD, 10);
        repl.visitVarInsn(ALOAD, 9);
        repl.visitInsn(FCONST_1);
        repl.visitInsn(FCONST_1);
        repl.visitMethodInsn(INVOKESTATIC, "com/Polarice3/Goety/utils/RenderBlockUtils", "renderColourCubes",
                "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/phys/Vec3;Ljava/util/Map;FF)V", false);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitVarInsn(ALOAD, 3);
        repl.visitVarInsn(ALOAD, 4);
        repl.visitMethodInsn(INVOKESTATIC, owner, "draw",
                "(L" + be + ";Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/Polarice3/Goety/client/render/GoetyBufferSource;)V", false);

        repl.visitLabel(lRet);
        repl.visitFrame(F_FULL, 7, new Object[]{
                owner, be, FLOAT, "com/mojang/blaze3d/vertex/PoseStack",
                "com/Polarice3/Goety/client/render/GoetyBufferSource", INTEGER, INTEGER
        }, 0, new Object[]{});
        repl.visitInsn(RETURN);

        cn.methods.set(cn.methods.indexOf(mn), repl);
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 3. goety: BlackCrystalBlockEntity.tick (1/8 idle scan throttle)
    // ------------------------------------------------------------------
    private static byte[] patchBlackCrystalBlockEntity(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/Polarice3/Goety/common/blocks/entities/BlackCrystalBlockEntity";

        // Rename original tick() -> oalgo$tickOrig()V and emit thin throttled wrapper!
        // Preserves every single frame inside the original 824B tick() untouched.
        MethodNode mn = findMethod(cn, "tick", "()V");
        mn.access = (mn.access & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE | ACC_SYNTHETIC;
        mn.name = "oalgo$tickOrig";

        MethodNode wrap = new MethodNode(ACC_PUBLIC, "tick", "()V", null, null);
        Label lRun = new Label();
        Label lTick = new Label();

        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitFieldInsn(GETFIELD, owner, "level", "Lnet/minecraft/world/level/Level;");
        wrap.visitJumpInsn(IFNULL, lRun);
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitFieldInsn(GETFIELD, owner, "level", "Lnet/minecraft/world/level/Level;");
        wrap.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false);
        wrap.visitJumpInsn(IFNE, lRun);
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitFieldInsn(GETFIELD, owner, "target", "Lnet/minecraft/world/entity/LivingEntity;");
        wrap.visitJumpInsn(IFNONNULL, lRun);

        // Idle server tick: still increment tickCount, only scan every 8 ticks staggered by worldPosition.hashCode()
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitInsn(DUP);
        wrap.visitFieldInsn(GETFIELD, owner, "tickCount", "I");
        wrap.visitInsn(ICONST_1);
        wrap.visitInsn(IADD);
        wrap.visitFieldInsn(PUTFIELD, owner, "tickCount", "I");
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitFieldInsn(GETFIELD, owner, "tickCount", "I");
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitFieldInsn(GETFIELD, owner, "worldPosition", "Lnet/minecraft/core/BlockPos;");
        wrap.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "hashCode", "()I", false);
        wrap.visitInsn(IADD);
        wrap.visitIntInsn(BIPUSH, 7);
        wrap.visitInsn(IAND);
        wrap.visitJumpInsn(IFEQ, lTick);
        wrap.visitInsn(RETURN);

        // Compensate tickCount so oalgo$tickOrig increments to the exact same value
        wrap.visitLabel(lTick);
        wrap.visitFrame(F_FULL, 1, new Object[]{owner}, 0, new Object[]{});
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitInsn(DUP);
        wrap.visitFieldInsn(GETFIELD, owner, "tickCount", "I");
        wrap.visitInsn(ICONST_1);
        wrap.visitInsn(ISUB);
        wrap.visitFieldInsn(PUTFIELD, owner, "tickCount", "I");

        wrap.visitLabel(lRun);
        wrap.visitFrame(F_FULL, 1, new Object[]{owner}, 0, new Object[]{});
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitMethodInsn(INVOKESPECIAL, owner, "oalgo$tickOrig", "()V", false);
        wrap.visitInsn(RETURN);

        cn.methods.add(wrap);
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 4. IronsSpellbooks: FrozenHumanoidRenderer.extractRenderState
    //    Per-(WeakReference<ClientLevel>, EntityType) dummy + rectangular cache
    // ------------------------------------------------------------------
    private static byte[] patchFrozenHumanoidRenderer(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "io/redspace/ironsspellbooks/entity/mobs/frozen_humanoid/FrozenHumanoidRenderer";
        String entity = "io/redspace/ironsspellbooks/entity/mobs/frozen_humanoid/FrozenHumanoid";
        String state = owner + "$FrozenRenderState";

        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$cachedLevel", "Ljava/lang/ref/WeakReference;", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$dummyCache", "Ljava/util/Map;", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$rectCache", "Ljava/util/Map;", null);
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$failedTypes", "Ljava/util/Set;", null);

        String desc = "(L" + entity + ";L" + state + ";F)V";
        MethodNode mn = findMethod(cn, "extractRenderState", desc);
        MethodNode repl = new MethodNode(mn.access, mn.name, mn.desc, mn.signature,
                mn.exceptions == null ? null : mn.exceptions.toArray(new String[0]));

        Label lRet = new Label();
        Label lTryStart = new Label();
        Label lTryEnd = new Label();
        Label lCatch = new Label();
        Label lResetCache = new Label();
        Label lCacheOk = new Label();
        Label lHaveDummy = new Label();
        Label lHaveRect = new Label();
        Label lStoreRectFalse = new Label();
        Label lStoreRectVal = new Label();
        Label lApplyState = new Label();

        repl.visitTryCatchBlock(lTryStart, lTryEnd, lCatch, "java/lang/Exception");

        // super.extractRenderState(entity, state, partialTick);
        repl.visitVarInsn(ALOAD, 0);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitVarInsn(ALOAD, 2);
        repl.visitVarInsn(FLOAD, 3);
        repl.visitMethodInsn(INVOKESPECIAL, "net/minecraft/client/renderer/entity/LivingEntityRenderer",
                "extractRenderState",
                "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;F)V",
                false);

        repl.visitVarInsn(ALOAD, 2);
        repl.visitInsn(ICONST_0);
        repl.visitFieldInsn(PUTFIELD, state, "rectangular", "Z");
        repl.visitVarInsn(ALOAD, 2);
        repl.visitInsn(ACONST_NULL);
        repl.visitFieldInsn(PUTFIELD, state, "copiedModel", "Lnet/minecraft/client/model/EntityModel;");
        repl.visitVarInsn(ALOAD, 2);
        repl.visitInsn(ACONST_NULL);
        repl.visitFieldInsn(PUTFIELD, state, "copiedState", "Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;");

        repl.visitVarInsn(ALOAD, 1);
        repl.visitFieldInsn(GETFIELD, entity, "entityToCopy", "Lnet/minecraft/world/entity/EntityType;");
        repl.visitVarInsn(ASTORE, 4);
        repl.visitVarInsn(ALOAD, 4);
        repl.visitJumpInsn(IFNULL, lRet);

        repl.visitMethodInsn(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false);
        repl.visitVarInsn(ASTORE, 5);
        repl.visitVarInsn(ALOAD, 5);
        repl.visitFieldInsn(GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;");
        repl.visitVarInsn(ASTORE, 6);
        repl.visitVarInsn(ALOAD, 6);
        repl.visitJumpInsn(IFNULL, lRet);

        // Cache reset when ClientLevel changes (WeakReference avoids holding dead ClientLevel)
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$cachedLevel", "Ljava/lang/ref/WeakReference;");
        repl.visitVarInsn(ASTORE, 7);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitJumpInsn(IFNULL, lResetCache);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false);
        repl.visitVarInsn(ALOAD, 6);
        repl.visitJumpInsn(IF_ACMPNE, lResetCache);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$dummyCache", "Ljava/util/Map;");
        repl.visitJumpInsn(IFNULL, lResetCache);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$rectCache", "Ljava/util/Map;");
        repl.visitJumpInsn(IFNULL, lResetCache);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$failedTypes", "Ljava/util/Set;");
        repl.visitJumpInsn(IFNONNULL, lCacheOk);

        repl.visitLabel(lResetCache);
        repl.visitFrame(F_FULL, 8, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "java/lang/ref/WeakReference"}, 0, new Object[]{});
        repl.visitTypeInsn(NEW, "java/util/HashMap");
        repl.visitInsn(DUP);
        repl.visitMethodInsn(INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false);
        repl.visitFieldInsn(PUTSTATIC, owner, "oalgo$dummyCache", "Ljava/util/Map;");
        repl.visitTypeInsn(NEW, "java/util/HashMap");
        repl.visitInsn(DUP);
        repl.visitMethodInsn(INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false);
        repl.visitFieldInsn(PUTSTATIC, owner, "oalgo$rectCache", "Ljava/util/Map;");
        repl.visitTypeInsn(NEW, "java/util/HashSet");
        repl.visitInsn(DUP);
        repl.visitMethodInsn(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false);
        repl.visitFieldInsn(PUTSTATIC, owner, "oalgo$failedTypes", "Ljava/util/Set;");
        repl.visitTypeInsn(NEW, "java/lang/ref/WeakReference");
        repl.visitInsn(DUP);
        repl.visitVarInsn(ALOAD, 6);
        repl.visitMethodInsn(INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false);
        repl.visitFieldInsn(PUTSTATIC, owner, "oalgo$cachedLevel", "Ljava/lang/ref/WeakReference;");

        repl.visitLabel(lCacheOk);
        repl.visitFrame(F_FULL, 7, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{});
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$failedTypes", "Ljava/util/Set;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true);
        repl.visitJumpInsn(IFNE, lRet);

        repl.visitLabel(lTryStart);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$dummyCache", "Ljava/util/Map;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/world/entity/LivingEntity");
        repl.visitVarInsn(ASTORE, 7);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitJumpInsn(IFNONNULL, lHaveDummy);

        repl.visitVarInsn(ALOAD, 4);
        repl.visitVarInsn(ALOAD, 6);
        repl.visitFieldInsn(GETSTATIC, "net/minecraft/world/entity/EntitySpawnReason", "COMMAND", "Lnet/minecraft/world/entity/EntitySpawnReason;");
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "create",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;", false);
        repl.visitVarInsn(ASTORE, 8);
        repl.visitVarInsn(ALOAD, 8);
        repl.visitTypeInsn(INSTANCEOF, "net/minecraft/world/entity/LivingEntity");
        Label lNotLiving = new Label();
        repl.visitJumpInsn(IFEQ, lNotLiving);
        repl.visitVarInsn(ALOAD, 8);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/world/entity/LivingEntity");
        repl.visitVarInsn(ASTORE, 7);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$dummyCache", "Ljava/util/Map;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        repl.visitInsn(POP);
        repl.visitJumpInsn(GOTO, lHaveDummy);

        repl.visitLabel(lNotLiving);
        repl.visitFrame(F_FULL, 9, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/LivingEntity", "net/minecraft/world/entity/Entity"}, 0, new Object[]{});
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$failedTypes", "Ljava/util/Set;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
        repl.visitInsn(POP);
        repl.visitJumpInsn(GOTO, lTryEnd);

        repl.visitLabel(lHaveDummy);
        repl.visitFrame(F_FULL, 8, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/LivingEntity"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 7);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitMethodInsn(INVOKESTATIC, entity, "copyEntityVisualProperties",
                "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/entity/LivingEntity;)V", false);
        repl.visitVarInsn(ALOAD, 5);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getEntityRenderDispatcher", "()Lnet/minecraft/client/renderer/entity/EntityRenderDispatcher;", false);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/renderer/entity/EntityRenderDispatcher", "getRenderer", "(Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/client/renderer/entity/EntityRenderer;", false);
        repl.visitVarInsn(ASTORE, 8);
        repl.visitVarInsn(ALOAD, 8);
        repl.visitTypeInsn(INSTANCEOF, "net/minecraft/client/renderer/entity/LivingEntityRenderer");
        repl.visitJumpInsn(IFEQ, lTryEnd);
        repl.visitVarInsn(ALOAD, 8);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/client/renderer/entity/LivingEntityRenderer");
        repl.visitVarInsn(ASTORE, 9);
        repl.visitVarInsn(ALOAD, 9);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitVarInsn(FLOAD, 3);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/renderer/entity/LivingEntityRenderer", "createRenderState",
                "(Lnet/minecraft/world/entity/Entity;F)Lnet/minecraft/client/renderer/entity/state/EntityRenderState;", false);
        repl.visitTypeInsn(CHECKCAST, "net/minecraft/client/renderer/entity/state/LivingEntityRenderState");
        repl.visitVarInsn(ASTORE, 10);

        // Cache rectangularity check per EntityType (avoids per-frame TextureManager.getTexture + GpuTextureView queries)
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$rectCache", "Ljava/util/Map;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        repl.visitTypeInsn(CHECKCAST, "java/lang/Boolean");
        repl.visitVarInsn(ASTORE, 11);
        repl.visitVarInsn(ALOAD, 11);
        repl.visitJumpInsn(IFNONNULL, lHaveRect);

        repl.visitVarInsn(ALOAD, 9);
        repl.visitVarInsn(ALOAD, 10);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/renderer/entity/LivingEntityRenderer", "getTextureLocation",
                "(Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;)Lnet/minecraft/resources/Identifier;", false);
        repl.visitVarInsn(ASTORE, 12);
        repl.visitVarInsn(ALOAD, 5);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getTextureManager", "()Lnet/minecraft/client/renderer/texture/TextureManager;", false);
        repl.visitVarInsn(ALOAD, 12);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/renderer/texture/TextureManager", "getTexture",
                "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/texture/TextureHandle;", false);
        repl.visitVarInsn(ASTORE, 13);
        repl.visitVarInsn(ALOAD, 13);
        repl.visitJumpInsn(IFNULL, lApplyState);
        repl.visitVarInsn(ALOAD, 13);
        repl.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/client/renderer/texture/TextureHandle", "textureView",
                "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", true);
        repl.visitJumpInsn(IFNULL, lApplyState);
        repl.visitVarInsn(ALOAD, 13);
        repl.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/client/renderer/texture/TextureHandle", "textureView",
                "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", true);
        repl.visitInsn(ICONST_0);
        repl.visitMethodInsn(INVOKEINTERFACE, "com/mojang/renderpearl/api/textures/GpuTextureView", "getWidth", "(I)I", true);
        repl.visitVarInsn(ALOAD, 13);
        repl.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/client/renderer/texture/TextureHandle", "textureView",
                "()Lcom/mojang/renderpearl/api/textures/GpuTextureView;", true);
        repl.visitInsn(ICONST_0);
        repl.visitMethodInsn(INVOKEINTERFACE, "com/mojang/renderpearl/api/textures/GpuTextureView", "getHeight", "(I)I", true);
        repl.visitJumpInsn(IF_ICMPEQ, lStoreRectFalse);
        repl.visitInsn(ICONST_1);
        repl.visitJumpInsn(GOTO, lStoreRectVal);

        repl.visitLabel(lStoreRectFalse);
        repl.visitFrame(F_FULL, 14, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/LivingEntity", "net/minecraft/client/renderer/entity/EntityRenderer", "net/minecraft/client/renderer/entity/LivingEntityRenderer", "net/minecraft/client/renderer/entity/state/LivingEntityRenderState", "java/lang/Boolean", "net/minecraft/resources/Identifier", "net/minecraft/client/renderer/texture/TextureHandle"}, 0, new Object[]{});
        repl.visitInsn(ICONST_0);

        repl.visitLabel(lStoreRectVal);
        repl.visitFrame(F_FULL, 14, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/LivingEntity", "net/minecraft/client/renderer/entity/EntityRenderer", "net/minecraft/client/renderer/entity/LivingEntityRenderer", "net/minecraft/client/renderer/entity/state/LivingEntityRenderState", "java/lang/Boolean", "net/minecraft/resources/Identifier", "net/minecraft/client/renderer/texture/TextureHandle"}, 1, new Object[]{INTEGER});
        repl.visitMethodInsn(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false);
        repl.visitVarInsn(ASTORE, 11);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$rectCache", "Ljava/util/Map;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitVarInsn(ALOAD, 11);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        repl.visitInsn(POP);

        repl.visitLabel(lHaveRect);
        repl.visitFrame(F_FULL, 12, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/LivingEntity", "net/minecraft/client/renderer/entity/EntityRenderer", "net/minecraft/client/renderer/entity/LivingEntityRenderer", "net/minecraft/client/renderer/entity/state/LivingEntityRenderState", "java/lang/Boolean"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 2);
        repl.visitVarInsn(ALOAD, 11);
        repl.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false);
        repl.visitFieldInsn(PUTFIELD, state, "rectangular", "Z");

        repl.visitLabel(lApplyState);
        repl.visitFrame(F_FULL, 12, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/LivingEntity", "net/minecraft/client/renderer/entity/EntityRenderer", "net/minecraft/client/renderer/entity/LivingEntityRenderer", "net/minecraft/client/renderer/entity/state/LivingEntityRenderState", "java/lang/Boolean"}, 0, new Object[]{});
        repl.visitVarInsn(ALOAD, 2);
        repl.visitVarInsn(ALOAD, 9);
        repl.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/renderer/entity/LivingEntityRenderer", "getModel", "()Lnet/minecraft/client/model/EntityModel;", false);
        repl.visitFieldInsn(PUTFIELD, state, "copiedModel", "Lnet/minecraft/client/model/EntityModel;");
        repl.visitVarInsn(ALOAD, 2);
        repl.visitVarInsn(ALOAD, 10);
        repl.visitFieldInsn(PUTFIELD, state, "copiedState", "Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;");

        repl.visitLabel(lTryEnd);
        repl.visitFrame(F_FULL, 7, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{});
        repl.visitJumpInsn(GOTO, lRet);

        repl.visitLabel(lCatch);
        repl.visitFrame(F_FULL, 7, new Object[]{owner, entity, state, FLOAT, "net/minecraft/world/entity/EntityType", "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientLevel"}, 1, new Object[]{"java/lang/Exception"});
        repl.visitVarInsn(ASTORE, 7);
        repl.visitFieldInsn(GETSTATIC, owner, "oalgo$failedTypes", "Ljava/util/Set;");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitMethodInsn(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
        repl.visitInsn(POP);
        repl.visitFieldInsn(GETSTATIC, "io/redspace/ironsspellbooks/IronsSpellbooks", "LOGGER", "Lorg/slf4j/Logger;");
        repl.visitLdcInsn("Failed to extract Ice Shadow of {}: {}");
        repl.visitVarInsn(ALOAD, 4);
        repl.visitVarInsn(ALOAD, 7);
        repl.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Exception", "getMessage", "()Ljava/lang/String;", false);
        repl.visitMethodInsn(INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true);
        repl.visitVarInsn(ALOAD, 1);
        repl.visitInsn(ACONST_NULL);
        repl.visitFieldInsn(PUTFIELD, entity, "entityToCopy", "Lnet/minecraft/world/entity/EntityType;");

        repl.visitLabel(lRet);
        repl.visitFrame(F_FULL, 4, new Object[]{owner, entity, state, FLOAT}, 0, new Object[]{});
        repl.visitInsn(RETURN);

        cn.methods.set(cn.methods.indexOf(mn), repl);
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 5. IronsSpellbooks: IceSpikeEntity.tick (guard refreshDimensions)
    // ------------------------------------------------------------------
    private static byte[] patchIceSpikeEntity(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "io/redspace/ironsspellbooks/entity/spells/ice_spike/IceSpikeEntity";
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$lastSpikeSize", "F", null);

        String hDesc = "(L" + owner + ";)V";
        if (!hasMethod(cn, "oalgo$maybeRefresh", hDesc)) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$maybeRefresh", hDesc, null, null);
            Label lDo = new Label();
            Label lEnd = new Label();
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEVIRTUAL, owner, "getSpikeSize", "()F", false);
            hm.visitVarInsn(FSTORE, 1);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitFieldInsn(GETFIELD, owner, "tickCount", "I");
            hm.visitInsn(ICONST_1);
            hm.visitJumpInsn(IF_ICMPLE, lDo);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitFieldInsn(GETFIELD, owner, "tickCount", "I");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEVIRTUAL, owner, "getWaitTime", "()I", false);
            hm.visitJumpInsn(IF_ICMPEQ, lDo);
            hm.visitVarInsn(FLOAD, 1);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitFieldInsn(GETFIELD, owner, "oalgo$lastSpikeSize", "F");
            hm.visitInsn(FCMPL);
            hm.visitJumpInsn(IFEQ, lEnd);

            hm.visitLabel(lDo);
            hm.visitFrame(F_FULL, 2, new Object[]{owner, FLOAT}, 0, new Object[]{});
            hm.visitVarInsn(ALOAD, 0);
            hm.visitVarInsn(FLOAD, 1);
            hm.visitFieldInsn(PUTFIELD, owner, "oalgo$lastSpikeSize", "F");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEVIRTUAL, owner, "refreshDimensions", "()V", false);

            hm.visitLabel(lEnd);
            hm.visitFrame(F_FULL, 2, new Object[]{owner, FLOAT}, 0, new Object[]{});
            hm.visitInsn(RETURN);
            cn.methods.add(hm);
        }

        MethodNode mn = findMethod(cn, "tick", "()V");
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && mi.name.equals("refreshDimensions") && mi.desc.equals("()V")) {
                mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$maybeRefresh", hDesc, false));
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("refreshDimensions() not found in IceSpikeEntity.tick()");
        }
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 6. ArsNouveau: MobJarTile.tick (null level guard + throttled log)
    // ------------------------------------------------------------------
    private static byte[] patchMobJarTile(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/hollingsworth/arsnouveau/common/block/tile/MobJarTile";
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$lastErrMs", "J", null);

        if (!hasMethod(cn, "oalgo$logErr", "(Ljava/lang/Exception;)V")) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$logErr", "(Ljava/lang/Exception;)V", null, null);
            Label lSkip = new Label();
            hm.visitMethodInsn(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false);
            hm.visitVarInsn(LSTORE, 1);
            hm.visitVarInsn(LLOAD, 1);
            hm.visitFieldInsn(GETSTATIC, owner, "oalgo$lastErrMs", "J");
            hm.visitInsn(LSUB);
            hm.visitLdcInsn(Long.valueOf(60000L));
            hm.visitInsn(LCMP);
            hm.visitJumpInsn(IFLT, lSkip);
            hm.visitVarInsn(LLOAD, 1);
            hm.visitFieldInsn(PUTSTATIC, owner, "oalgo$lastErrMs", "J");
            hm.visitLdcInsn("ars_nouveau");
            hm.visitMethodInsn(INVOKESTATIC, "org/slf4j/LoggerFactory", "getLogger", "(Ljava/lang/String;)Lorg/slf4j/Logger;", false);
            hm.visitLdcInsn("MobJarTile tick failed (throttled 60s): {}");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Exception", "toString", "()Ljava/lang/String;", false);
            hm.visitMethodInsn(INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true);
            hm.visitLabel(lSkip);
            hm.visitFrame(F_FULL, 2, new Object[]{"java/lang/Exception", LONG}, 0, new Object[]{});
            hm.visitInsn(RETURN);
            cn.methods.add(hm);
        }

        MethodNode mn = findMethod(cn, "tick", "()V");
        // Replace printStackTrace() with throttled logger (zero frame delta)
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && mi.name.equals("printStackTrace") && mi.desc.equals("()V")) {
                mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$logErr", "(Ljava/lang/Exception;)V", false));
                replaced++;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("printStackTrace() not found in MobJarTile.tick()");
        }
        // Rename original tick() -> oalgo$tickOrig()V and prepend null-level guard safely!
        mn.access = (mn.access & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE | ACC_SYNTHETIC;
        mn.name = "oalgo$tickOrig";

        MethodNode wrap = new MethodNode(ACC_PUBLIC, "tick", "()V", null, null);
        Label lOk = new Label();
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitFieldInsn(GETFIELD, owner, "level", "Lnet/minecraft/world/level/Level;");
        wrap.visitJumpInsn(IFNONNULL, lOk);
        wrap.visitInsn(RETURN);
        wrap.visitLabel(lOk);
        wrap.visitFrame(F_FULL, 1, new Object[]{owner}, 0, new Object[]{});
        wrap.visitVarInsn(ALOAD, 0);
        wrap.visitMethodInsn(INVOKESPECIAL, owner, "oalgo$tickOrig", "()V", false);
        wrap.visitInsn(RETURN);
        cn.methods.add(wrap);
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 7. ArsNouveau: Starbuncle.tick (throttled stdout println -> SLF4J warn)
    // ------------------------------------------------------------------
    private static byte[] patchStarbuncle(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/hollingsworth/arsnouveau/common/entity/Starbuncle";
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$lastPathErrMs", "J", null);

        if (!hasMethod(cn, "oalgo$logPathFail", "(Ljava/lang/Object;)V")) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$logPathFail", "(Ljava/lang/Object;)V", null, null);
            Label lSkip = new Label();
            hm.visitMethodInsn(INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false);
            hm.visitVarInsn(LSTORE, 1);
            hm.visitVarInsn(LLOAD, 1);
            hm.visitFieldInsn(GETSTATIC, owner, "oalgo$lastPathErrMs", "J");
            hm.visitInsn(LSUB);
            hm.visitLdcInsn(Long.valueOf(60000L));
            hm.visitInsn(LCMP);
            hm.visitJumpInsn(IFLT, lSkip);
            hm.visitVarInsn(LLOAD, 1);
            hm.visitFieldInsn(PUTSTATIC, owner, "oalgo$lastPathErrMs", "J");
            hm.visitLdcInsn("ars_nouveau");
            hm.visitMethodInsn(INVOKESTATIC, "org/slf4j/LoggerFactory", "getLogger", "(Ljava/lang/String;)Lorg/slf4j/Logger;", false);
            hm.visitLdcInsn("Starbuncle threaded pathing failed (throttled 60s): {}");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true);
            hm.visitLabel(lSkip);
            hm.visitFrame(F_FULL, 2, new Object[]{"java/lang/Object", LONG}, 0, new Object[]{});
            hm.visitInsn(RETURN);
            cn.methods.add(hm);
        }

        MethodNode mn = findMethod(cn, "tick", "()V");
        // Replace: GETSTATIC System.out; LDC "Starbuncle threaded pathing failed."; INVOKEVIRTUAL println(String)
        //          GETSTATIC System.out; ALOAD 0; INVOKEVIRTUAL println(Object)
        // with:    ALOAD 0; INVOKESTATIC oalgo$logPathFail(Object)V
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && fi.owner.equals("java/lang/System") && fi.name.equals("out")) {
                AbstractInsnNode a1 = nextReal(fi.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                AbstractInsnNode a5 = a4 != null ? nextReal(a4.getNext()) : null;
                if (a1 instanceof LdcInsnNode ldc && "Starbuncle threaded pathing failed.".equals(ldc.cst)
                        && a2 instanceof MethodInsnNode p1 && p1.name.equals("println")
                        && a3 instanceof FieldInsnNode fi2 && fi2.owner.equals("java/lang/System") && fi2.name.equals("out")
                        && a4 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0
                        && a5 instanceof MethodInsnNode p2 && p2.name.equals("println")) {
                    mn.instructions.remove(fi);
                    mn.instructions.remove(a1);
                    mn.instructions.remove(a2);
                    mn.instructions.remove(fi2);
                    mn.instructions.set(p2, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$logPathFail", "(Ljava/lang/Object;)V", false));
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException("System.out.println pattern not found in Starbuncle.tick()");
        }
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 8. ArsNouveau: GiftStarbuncle.tick (1/8 throttle on ItemEntity scan)
    // ------------------------------------------------------------------
    private static byte[] patchGiftStarbuncle(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/hollingsworth/arsnouveau/common/entity/GiftStarbuncle";
        MethodNode mn = findMethod(cn, "tick", "()V");

        // Replace getEntitiesOfClass(Class, AABB) inside tick() via static helper returning Collections.emptyList()
        // on 7/8 ticks staggered by entity ID — ZERO new branches/frames inside tick()!
        String hDesc = "(L" + owner + ";Lnet/minecraft/world/level/Level;Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;";
        if (!hasMethod(cn, "oalgo$scanItems", hDesc)) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$scanItems", hDesc, null, null);
            Label lSkip = new Label();
            hm.visitVarInsn(ALOAD, 0);
            hm.visitFieldInsn(GETFIELD, owner, "tickCount", "I");
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEVIRTUAL, owner, "getId", "()I", false);
            hm.visitInsn(IADD);
            hm.visitIntInsn(BIPUSH, 7);
            hm.visitInsn(IAND);
            hm.visitJumpInsn(IFNE, lSkip);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitVarInsn(ALOAD, 2);
            hm.visitVarInsn(ALOAD, 3);
            hm.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
                    "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false);
            hm.visitInsn(ARETURN);

            hm.visitLabel(lSkip);
            hm.visitFrame(F_FULL, 4, new Object[]{owner, "net/minecraft/world/level/Level", "java/lang/Class", "net/minecraft/world/phys/AABB"}, 0, new Object[]{});
            hm.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false);
            hm.visitInsn(ARETURN);
            cn.methods.add(hm);
        }

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getEntitiesOfClass")
                    && mi.desc.equals("(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;")) {
                // Insert ALOAD 0 right before the ALOAD 0; GETFIELD level that pushed the receiver:
                // Walk backwards to the matching GETFIELD level and insert ALOAD 0 before its ALOAD 0.
                AbstractInsnNode cur = prevReal(mi.getPrevious());
                AbstractInsnNode recvGet = null;
                while (cur != null) {
                    if (cur instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && fi.name.equals("level")) {
                        recvGet = cur;
                        break;
                    }
                    cur = prevReal(cur.getPrevious());
                }
                if (recvGet == null) throw new IllegalStateException("Receiver level not found in GiftStarbuncle.tick()");
                AbstractInsnNode recvThis = prevReal(recvGet.getPrevious());
                if (!(recvThis instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0)) {
                    throw new IllegalStateException("Expected ALOAD 0 before GETFIELD level in GiftStarbuncle.tick()");
                }
                mn.instructions.insertBefore(recvThis, new VarInsnNode(ALOAD, 0));
                mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$scanItems", hDesc, false));
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("getEntitiesOfClass not found in GiftStarbuncle.tick()");
        }
        return writeNode(input, cn);
    }

    // ------------------------------------------------------------------
    // 9. ArsNouveau: IntangibleAirRenderer.extractRenderState
    //    ThreadLocal<ArrayList> scratch list for BlockStateModel.collectParts()
    // ------------------------------------------------------------------
    private static byte[] patchIntangibleAirRenderer(byte[] input) {
        ClassNode cn = readNode(input);
        if (hasField(cn, MARKER, "Z")) return input;
        String owner = "com/hollingsworth/arsnouveau/client/renderer/tile/IntangibleAirRenderer";
        addFieldIfMissing(cn, ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$PARTS_TL", "Ljava/lang/ThreadLocal;", null);

        if (!hasMethod(cn, "oalgo$scratchParts", "()Ljava/util/ArrayList;")) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$scratchParts", "()Ljava/util/ArrayList;", null, null);
            Label lHaveTl = new Label();
            Label lHaveList = new Label();

            hm.visitFieldInsn(GETSTATIC, owner, "oalgo$PARTS_TL", "Ljava/lang/ThreadLocal;");
            hm.visitVarInsn(ASTORE, 0);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitJumpInsn(IFNONNULL, lHaveTl);
            hm.visitTypeInsn(NEW, "java/lang/ThreadLocal");
            hm.visitInsn(DUP);
            hm.visitMethodInsn(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false);
            hm.visitVarInsn(ASTORE, 0);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitFieldInsn(PUTSTATIC, owner, "oalgo$PARTS_TL", "Ljava/lang/ThreadLocal;");

            hm.visitLabel(lHaveTl);
            hm.visitFrame(F_FULL, 1, new Object[]{"java/lang/ThreadLocal"}, 0, new Object[]{});
            hm.visitVarInsn(ALOAD, 0);
            hm.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false);
            hm.visitTypeInsn(CHECKCAST, "java/util/ArrayList");
            hm.visitVarInsn(ASTORE, 1);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitJumpInsn(IFNONNULL, lHaveList);
            hm.visitTypeInsn(NEW, "java/util/ArrayList");
            hm.visitInsn(DUP);
            hm.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
            hm.visitVarInsn(ASTORE, 1);
            hm.visitVarInsn(ALOAD, 0);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false);

            hm.visitLabel(lHaveList);
            hm.visitFrame(F_FULL, 2, new Object[]{"java/lang/ThreadLocal", "java/util/ArrayList"}, 0, new Object[]{});
            hm.visitVarInsn(ALOAD, 1);
            hm.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false);
            hm.visitVarInsn(ALOAD, 1);
            hm.visitInsn(ARETURN);
            cn.methods.add(hm);
        }

        String desc = "(Lcom/hollingsworth/arsnouveau/common/block/tile/IntangibleAirTile;L" + owner
                + "$AirRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V";
        MethodNode mn = findMethod(cn, "extractRenderState", desc);
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                if (dup != null && dup.getOpcode() == DUP
                        && init instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && mi.owner.equals("java/util/ArrayList") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    mn.instructions.remove(ti);
                    mn.instructions.remove(dup);
                    mn.instructions.set(init, new MethodInsnNode(INVOKESTATIC, owner, "oalgo$scratchParts", "()Ljava/util/ArrayList;", false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("new ArrayList() not found in IntangibleAirRenderer.extractRenderState()");
        }
        return writeNode(input, cn);
    }
}
"""


def _compile_transformer(tdir: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = jar_tools.find_java_tools()
    src = tdir / "OptMagicTransformer.java"
    src.write_text(ASM_TRANSFORMER_JAVA, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            "javac failed:\n" + res.stdout.decode("utf-8", errors="replace")
            + res.stderr.decode("utf-8", errors="replace")
        )
    return java, f"{tdir}{os.pathsep}{asm_cp}"


def _run_transformer(java: str, cp: str, mode: str, raw: bytes, tdir: Path) -> bytes:
    in_p = tdir / f"{mode}.in.class"
    out_p = tdir / f"{mode}.out.class"
    in_p.write_bytes(raw)
    res = subprocess.run([java, "-cp", cp, "OptMagicTransformer", mode, str(in_p), str(out_p)], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"OptMagicTransformer({mode}) failed:\n"
            + res.stdout.decode("utf-8", errors="replace")
            + res.stderr.decode("utf-8", errors="replace")
        )
    return out_p.read_bytes()


def _patch_sounds_stream(raw: bytes, events: tuple[str, ...]) -> tuple[bytes, int]:
    data = json.loads(raw.decode("utf-8"))
    changed = 0
    for ev in events:
        spec = data.get(ev)
        if not isinstance(spec, dict):
            continue
        sounds = spec.get("sounds")
        if not isinstance(sounds, list):
            continue
        new_sounds = []
        ev_changed = False
        for entry in sounds:
            if isinstance(entry, str):
                new_sounds.append({"name": entry, "stream": True})
                ev_changed = True
            elif isinstance(entry, dict):
                if entry.get("stream") is not True:
                    updated = dict(entry)
                    updated["stream"] = True
                    new_sounds.append(updated)
                    ev_changed = True
                else:
                    new_sounds.append(entry)
            else:
                new_sounds.append(entry)
        if ev_changed:
            spec["sounds"] = new_sounds
            changed += 1
    if changed == 0:
        return raw, 0
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), changed


def _sounds_stream_missing(raw: bytes, events: tuple[str, ...]) -> list[str]:
    data = json.loads(raw.decode("utf-8"))
    missing = []
    for ev in events:
        spec = data.get(ev)
        if not isinstance(spec, dict):
            missing.append(f"{ev}:missing_event")
            continue
        sounds = spec.get("sounds", [])
        if not all(isinstance(s, dict) and s.get("stream") is True for s in sounds):
            missing.append(ev)
    return missing


def _dedup_arcane_library(raw: bytes) -> tuple[bytes, int, int]:
    data = json.loads(raw.decode("utf-8"))
    processors = data.get("processors", [])
    if not processors:
        return raw, 0, 0
    rules = processors[0].get("rules", [])
    before = len(rules)
    kept = []
    seen_exact: set[str] = set()
    for r in rules:
        ip = r.get("input_predicate", {})
        lp = r.get("location_predicate", {})
        pt = ip.get("predicate_type")
        is_always = lp.get("predicate_type") == "minecraft:always_true"
        if is_always and pt == "minecraft:blockstate_match":
            key = "exact:" + json.dumps(ip, sort_keys=True)
            if key in seen_exact:
                continue
            seen_exact.add(key)
        elif is_always and pt == "minecraft:random_blockstate_match" and ip.get("probability") == 1.0:
            key = "exact_rand1:" + json.dumps(ip.get("block_state"), sort_keys=True)
            if key in seen_exact:
                continue
            seen_exact.add(key)
        kept.append(r)
    after = len(kept)
    if after == before:
        return raw, before, after
    processors[0]["rules"] = kept
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), before, after


def _rewrite_jar_strip_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                fn = zi.filename
                if jar_tools.is_signature_entry(fn):
                    continue
                if fn in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                seen.add(fn)
                data = replacements[fn] if fn in replacements else zin.read(fn)
                is_jij = fn.lower().startswith("meta-inf/jarjar/") and fn.lower().endswith(".jar")
                ctype = zipfile.ZIP_STORED if (is_jij or zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                out_zi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                out_zi.compress_type = ctype
                out_zi.external_attr = zi.external_attr
                out_zi.internal_attr = zi.internal_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b"" if ctype == zipfile.ZIP_STORED else zi.extra
                if ctype == zipfile.ZIP_STORED:
                    out_zi.file_size = len(data)
                    out_zi.compress_size = len(data)
                    out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        jar_tools.verify_zip_integrity(tmp_path)
        jar_tools.atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def check_jar(jar_path: Path) -> list[str]:
    issues: list[str] = []
    name = jar_path.name
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls_path in CLASSES_BY_JAR.get(name, ()):
            if cls_path not in names:
                issues.append(f"missing class {cls_path}")
            elif MARKER_BYTES not in zf.read(cls_path):
                issues.append(f"unpatched class {cls_path}")
        if name == GOETY_JAR:
            sj = "assets/goety/sounds.json"
            if sj not in names:
                issues.append(f"missing {sj}")
            else:
                miss = _sounds_stream_missing(zf.read(sj), GOETY_STREAM_EVENTS)
                if miss:
                    issues.append(f"{sj} stream!=true: {miss}")
        elif name == ISS_JAR:
            sj = "assets/irons_spellbooks/sounds.json"
            if sj not in names:
                issues.append(f"missing {sj}")
            else:
                miss = _sounds_stream_missing(zf.read(sj), ISS_STREAM_EVENTS)
                if miss:
                    issues.append(f"{sj} stream!=true: {miss}")
        elif name == ARS_JAR:
            al = "data/ars_additions/worldgen/processor_list/arcane_library.json"
            if al not in names:
                issues.append(f"missing {al}")
            else:
                _, before, after = _dedup_arcane_library(zf.read(al))
                if after < before:
                    issues.append(f"{al} has {before - after} dead duplicate rules ({before} -> {after})")
        for zi in zf.infolist():
            fl = zi.filename.lower()
            if fl.startswith("meta-inf/jarjar/") and fl.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                issues.append(f"{zi.filename}: expected ZIP_STORED (0), got {zi.compress_type}")
    return issues


def apply_jar(jar_path: Path, java: str, cp: str, tdir: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    name = jar_path.name
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls_path in CLASSES_BY_JAR.get(name, ()):
            if cls_path not in names:
                raise FileNotFoundError(f"{name}: missing {cls_path}")
            raw = zf.read(cls_path)
            if MARKER_BYTES in raw:
                continue
            mode = Path(cls_path).stem
            replacements[cls_path] = _run_transformer(java, cp, mode, raw, tdir)
            notes.append(f"cls:{mode}")

        if name == GOETY_JAR:
            sj = "assets/goety/sounds.json"
            new_sj, cnt = _patch_sounds_stream(zf.read(sj), GOETY_STREAM_EVENTS)
            if cnt:
                replacements[sj] = new_sj
                notes.append(f"sounds.json:+stream({cnt})")
        elif name == ISS_JAR:
            sj = "assets/irons_spellbooks/sounds.json"
            new_sj, cnt = _patch_sounds_stream(zf.read(sj), ISS_STREAM_EVENTS)
            if cnt:
                replacements[sj] = new_sj
                notes.append(f"sounds.json:+stream({cnt})")
        elif name == ARS_JAR:
            al = "data/ars_additions/worldgen/processor_list/arcane_library.json"
            new_al, before, after = _dedup_arcane_library(zf.read(al))
            if after < before:
                replacements[al] = new_al
                notes.append(f"arcane_library.json:{before}->{after}")

    if replacements:
        _rewrite_jar_strip_sigs(jar_path, replacements)
    return notes


def discover_targets(mods_dir: str | None, raw_targets: list[str]) -> list[Path]:
    inputs = ([mods_dir] if mods_dir else []) + raw_targets
    if not inputs:
        raise SystemExit("ERROR: pass --mods <dir> and/or jar/dir positional target(s).")
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rc = cand.resolve()
                    if rc not in seen:
                        seen.add(rc)
                        found.append(cand)
        elif p.is_file() and p.name in TARGET_SET:
            rc = p.resolve()
            if rc not in seen:
                seen.add(rc)
                found.append(p)
        elif p.is_file():
            continue
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 magic suites perf patcher (slice 7).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all patches present.")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently in place.")
    parser.add_argument("--mods", default=None, help="Mods directory containing target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM directory.")
    parser.add_argument("targets", nargs="*", help="Optional explicit jar or directory path(s).")
    args = parser.parse_args(argv)

    jars = discover_targets(args.mods, args.targets)
    if not jars:
        print("No target jars found.", file=sys.stderr)
        return 1

    if args.check:
        total_issues = 0
        for jp in jars:
            issues = check_jar(jp)
            if issues:
                print(f"[FAIL] {jp.name}:")
                for msg in issues:
                    print(f"  - {msg}")
                total_issues += len(issues)
            else:
                print(f"[OK]   {jp.name}")
        print(f"Checked {len(jars)} jar(s): {total_issues} problem(s).")
        return 0 if total_issues == 0 else 1

    asm_cp = jar_tools.find_asm_classpath(args.asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_opt_magic_") as td:
        tdir = Path(td)
        java, cp = _compile_transformer(tdir, asm_cp)
        for jp in jars:
            notes = apply_jar(jp, java, cp, tdir)
            if notes:
                print(f"[PATCH] {jp.name}: " + ", ".join(notes))
            else:
                print(f"[SKIP]  {jp.name}: already patched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
