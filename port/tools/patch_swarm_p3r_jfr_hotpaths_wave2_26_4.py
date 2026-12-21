#!/usr/bin/env python3
"""
p3r JFR Hot-Paths Wave 2 (MC 26.4) — Overworld/Boot CPU & Allocation Fixes.

Measured on steady-state Overworld JDK 25 JFR (`239` live mods, OIT On, shaders OFF):
1. `lithostitched` (`lithostitched-2.0.8+beta1-neoforge-26.4.jar`):
   `EnvironmentAttributeSystemValueSamplerMixin.removeBiomeTimelineLayers` and
   `applyBiomeTimelineLayers` allocate Java `Stream` pipelines (`list.stream().filter(...).toList()`)
   on EVERY positional biome attribute sample (`20.5 MiB/s` allocs + `2.6%` Server CPU).
   Fix: zero-allocation indexed `for` loops (fast-path returning original `list` unchanged when no
   `PositionalTimeBasedLayer` is present; direct inline loop in `applyBiomeTimelineLayers`).
2. `Immersive-Vehicles` (`Immersive-Vehicles-26.4-24.0.0.jar`, `mcinterface261.InterfaceCore`):
   `getPackResource(String)` caches strategy hits (`0..8`) in `resourceLookupCache` but NEVER caches
   misses (`null`), and `scanAllModJarsForResource` + `scanPackJarsForResource` re-open hundreds of
   `ZipFile`s across every mod container & `mods/` twice per missing lookup (~830 `ZipFile` opens
   per missing resource, causing `9.5 MiB/s` + `6.4%` Render CPU on `RenderText$FontData.<init>`
   and heavy `CleanerImpl` lock contention during boot resource reloads).
   Fix:
   - Cache misses as `-1` in `resourceLookupCache` with O(1) early `null` return in `getPackResource`.
   - Replace per-call JAR scanning in `scanAllModJarsForResource` & `scanPackJarsForResource` with a
     one-time synchronized `assets/` -> `Path` index built over deduplicated JAR `Path`s, reading
     the single matched JAR entry into a `ByteArrayInputStream` on hit (`0` `ZipFile` opens on miss).
3. `DistantHorizons` (`DistantHorizons-3.4.1-26.4-fabric-neoforge.jar`):
   `DhChunkPos.hashCode()` calls `Objects.hash(this.x, this.z)`, allocating `Object[2]` + boxed
   `Integer`s on every `ConcurrentHashMap.get` inside `ChunkPosQueue.peekClosest`.
   Fix: primitive `31 * (31 + this.x) + this.z` (exact same hash value as `Objects.hash(x, z)`,
   zero heap allocations).
4. `entity_texture_features` (`entity_texture_features-7.2.9-26.4-neoforge.jar`):
   `MixinIdentifier.etf$illegalPathOverride` uses `@Inject(method="isValidPath", at=@At("RETURN"),
   cancellable=true)`, allocating `CallbackInfoReturnable<Boolean>` + boxing `Boolean` + querying
   `ETF.config()` on EVERY `Identifier.isValidPath` call (`3.6 MiB/s` `CIR` churn).
   Fix: convert to MixinExtras `@ModifyReturnValue(method="isValidPath", at=@At("RETURN"), require=0)`
   with `(boolean original, @Local(argsOnly = true) String path)` and immediate `if (original) return true;`
   fast path, preserving 100% of ETF's `IllegalPathMode` handling & warning logs on invalid paths.

Usage:
  python -B port/tools/patch_swarm_p3r_jfr_hotpaths_wave2_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3r_jfr_hotpaths_wave2_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

LITHO_CLS = "dev/worldgen/lithostitched/mixin/common/timeline/EnvironmentAttributeSystemValueSamplerMixin.class"
LITHO_MARKER = "META-INF/oalgo-p3r-jfr-w2-litho-26.4.marker"
LITHO_MARKER_VAL = b"p3r-jfr-w2-litho-v1\n"

MTS_CLS = "mcinterface261/InterfaceCore.class"
MTS_MARKER = "META-INF/oalgo-p3r-jfr-w2-mts-26.4.marker"
MTS_MARKER_VAL = b"p3r-jfr-w2-mts-v1\n"

DH_CLS = "com/seibel/distanthorizons/core/pos/DhChunkPos.class"
DH_MARKER = "META-INF/oalgo-p3r-jfr-w2-dh-26.4.marker"
DH_MARKER_VAL = b"p3r-jfr-w2-dh-v1\n"

ETF_CLS = "traben/entity_texture_features/mixin/mixins/MixinIdentifier.class"
ETF_MARKER = "META-INF/oalgo-p3r-jfr-w2-etf-26.4.marker"
ETF_MARKER_VAL = b"p3r-jfr-w2-etf-v1\n"

TARGETS = (
    ("litho", LITHO_CLS, LITHO_MARKER, LITHO_MARKER_VAL),
    ("mts", MTS_CLS, MTS_MARKER, MTS_MARKER_VAL),
    ("dh", DH_CLS, DH_MARKER, DH_MARKER_VAL),
    ("etf", ETF_CLS, ETF_MARKER, ETF_MARKER_VAL),
)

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

import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

public final class PatchP3rJfrWave2 {

    private static final String LITHO_OWNER =
        "dev/worldgen/lithostitched/mixin/common/timeline/EnvironmentAttributeSystemValueSamplerMixin";
    private static final String LITHO_LAYER =
        "dev/worldgen/lithostitched/impl/worldgen/attribute/PositionalTimeBasedLayer";
    private static final String ATTR_LAYER =
        "net/minecraft/world/attribute/EnvironmentAttributeLayer";

    private static final String MTS_OWNER = "mcinterface261/InterfaceCore";
    private static final String MTS_IDX_FIELD = "oalgo$modJarIndex";
    private static final String MTS_GET_IDX = "oalgo$getModJarIndex";
    private static final String MTS_LOOKUP = "oalgo$lookupIndexedJar";
    private static final String MTS_SCAN_DIR = "oalgo$collectDirJars";

    private static final String DH_OWNER = "com/seibel/distanthorizons/core/pos/DhChunkPos";

    private static final String ETF_OWNER = "traben/entity_texture_features/mixin/mixins/MixinIdentifier";
    private static final String ETF_SWITCH = "traben/entity_texture_features/mixin/mixins/MixinIdentifier$1";
    private static final String ETF_MAIN = "traben/entity_texture_features/ETF";
    private static final String ETF_TCONF_HANDLER = "traben/tconfig/TConfigHandler";
    private static final String ETF_TCONF = "traben/tconfig/TConfig";
    private static final String ETF_CONFIG = "traben/entity_texture_features/config/ETFConfig";
    private static final String ETF_MODE = "traben/entity_texture_features/config/ETFConfig$IllegalPathMode";
    private static final String ETF_UTILS = "traben/entity_texture_features/utils/ETFUtils2";
    private static final String ETF_LOG_HELPER = "oalgo$allowPathAndLog";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP3rJfrWave2 <litho|mts|dh|etf> <check|apply> <classfile>");
            System.exit(2);
        }
        String kind = args[0];
        String mode = args[1];
        Path path = Path.of(args[2]);
        byte[] orig = Files.readAllBytes(path);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        boolean ok;
        switch (kind) {
            case "litho" -> ok = handleLitho(cn, mode);
            case "mts" -> ok = handleMts(cn, mode);
            case "dh" -> ok = handleDh(cn, mode);
            case "etf" -> ok = handleEtf(cn, mode);
            default -> {
                System.err.println("Unknown kind: " + kind);
                System.exit(2);
                return;
            }
        }

        if ("check".equals(mode)) {
            System.out.println((ok ? "OK:" : "PENDING:") + kind);
            System.exit(ok ? 0 : 1);
        }

        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        if (ok) {
            System.out.println("ALREADY_PATCHED:" + kind);
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(path, out);
        System.out.println("PATCHED:" + kind);
    }

    // =========================================================================
    // 1. Lithostitched: zero-alloc loops in EnvironmentAttributeSystemValueSamplerMixin
    // =========================================================================
    private static boolean handleLitho(ClassNode cn, String mode) {
        if (!LITHO_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode rm = findMethod(cn, "removeBiomeTimelineLayers", "(Ljava/util/List;)Ljava/util/List;");
        MethodNode ap = findMethod(cn, "applyBiomeTimelineLayers", null);
        if (rm == null || ap == null) {
            throw new IllegalStateException("Missing expected Lithostitched mixin methods");
        }
        boolean rmClean = !callsMethod(rm, "java/util/List", "stream", "()Ljava/util/stream/Stream;");
        boolean apClean = !callsMethod(ap, "java/util/List", "stream", "()Ljava/util/stream/Stream;");
        if (rmClean && apClean) {
            return true;
        }
        if ("check".equals(mode)) {
            return false;
        }
        if (!rmClean) {
            rewriteLithoRemove(rm);
        }
        if (!apClean) {
            rewriteLithoApply(ap);
        }
        return false;
    }

    private static void rewriteLithoRemove(MethodNode mn) {
        // Locals: 0=this, 1=List list, 2=int n, 3=int i, 4=Object elem, 5=ArrayList out
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        LabelNode loop1 = new LabelNode();
        LabelNode found = new LabelNode();
        LabelNode loop1Next = new LabelNode();
        LabelNode copyLoop = new LabelNode();
        LabelNode copyDone = new LabelNode();
        LabelNode tailLoop = new LabelNode();
        LabelNode tailNext = new LabelNode();
        LabelNode tailDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // Pass 1: fast-path scan for any PositionalTimeBasedLayer
        il.add(loop1);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[] { LITHO_OWNER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, copyDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LITHO_LAYER));
        il.add(new JumpInsnNode(Opcodes.IFNE, found));
        il.add(loop1Next);
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop1));

        // Fast-path return original list (zero allocs!)
        il.add(copyDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Slow-path: found PositionalTimeBasedLayer at index i; allocate ArrayList(n - 1), copy [0..i-1], filter [i+1..n-1]
        il.add(found);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // j = 0..i-1
        il.add(copyLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[] { LITHO_OWNER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, tailNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, copyLoop));

        // Filter remaining [i+1 .. n-1]
        il.add(tailNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[] { LITHO_OWNER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP, "java/util/ArrayList" },
            0, new Object[0]));
        il.add(new IincInsnNode(3, 1));
        il.add(tailLoop);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, tailDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LITHO_LAYER));
        il.add(new JumpInsnNode(Opcodes.IFNE, tailNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, tailNext));

        il.add(tailDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void rewriteLithoApply(MethodNode mn) {
        // Params: 0=this, 1=EnvironmentAttribute, 2=Object value, 3=Operation, 4=Vec3, 5=SpatialAttributeInterpolator
        // Locals: 6=List list, 7=int n, 8=int i, 9=Object elem
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LITHO_OWNER, "layers", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        il.add(loop);
        il.add(new FrameNode(Opcodes.F_FULL, 9,
            new Object[] {
                LITHO_OWNER,
                "net/minecraft/world/attribute/EnvironmentAttribute",
                "java/lang/Object",
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                "net/minecraft/world/phys/Vec3",
                "net/minecraft/world/attribute/SpatialAttributeInterpolator",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER
            },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LITHO_LAYER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LITHO_LAYER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LITHO_OWNER, "cacheTickId", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, LITHO_LAYER, "applyPositionalTimeBased",
            "(Ljava/lang/Object;ILnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/attribute/SpatialAttributeInterpolator;)Ljava/lang/Object;",
            true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(next);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
            "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    // =========================================================================
    // 2. Immersive-Vehicles (mts): one-time assets/ JAR index + negative miss cache
    // =========================================================================
    private static boolean handleMts(ClassNode cn, String mode) {
        if (!MTS_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode getPack = findMethod(cn, "getPackResource", "(Ljava/lang/String;)Ljava/io/InputStream;");
        MethodNode scanAll = findMethod(cn, "scanAllModJarsForResource", "(Ljava/lang/String;)Ljava/io/InputStream;");
        MethodNode scanPack = findMethod(cn, "scanPackJarsForResource", "(Ljava/lang/String;)Ljava/io/InputStream;");
        if (getPack == null || scanAll == null || scanPack == null) {
            throw new IllegalStateException("Missing expected InterfaceCore resource methods");
        }
        boolean hasField = hasField(cn, MTS_IDX_FIELD);
        boolean hasGetIdx = findMethod(cn, MTS_GET_IDX, "()Ljava/util/Map;") != null;
        boolean hasLookup = findMethod(cn, MTS_LOOKUP, "(Ljava/lang/String;)Ljava/io/InputStream;") != null;
        boolean hasScanDir = findMethod(cn, MTS_SCAN_DIR, "(Ljava/util/Set;Ljava/nio/file/Path;)V") != null;
        boolean scanAllUses = callsMethod(scanAll, MTS_OWNER, MTS_LOOKUP, "(Ljava/lang/String;)Ljava/io/InputStream;");
        boolean scanPackUses = callsMethod(scanPack, MTS_OWNER, MTS_LOOKUP, "(Ljava/lang/String;)Ljava/io/InputStream;");
        boolean getPackHasNeg = hasNegMissCache(getPack);

        if (hasField && hasGetIdx && hasLookup && hasScanDir && scanAllUses && scanPackUses && getPackHasNeg) {
            return true;
        }
        if ("check".equals(mode)) {
            return false;
        }
        if (!hasField) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                MTS_IDX_FIELD, "Ljava/util/Map;", null, null));
        }
        if (!hasScanDir) {
            cn.methods.add(buildMtsCollectDirJars());
        }
        if (!hasGetIdx) {
            cn.methods.add(buildMtsGetModJarIndex());
        }
        if (!hasLookup) {
            cn.methods.add(buildMtsLookupIndexedJar());
        }
        if (!scanAllUses) {
            rewriteMtsScanDelegate(scanAll);
        }
        if (!scanPackUses) {
            rewriteMtsScanDelegate(scanPack);
        }
        if (!getPackHasNeg) {
            patchMtsGetPackResourceNegCache(getPack);
        }
        return false;
    }

    private static boolean hasNegMissCache(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_M1) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof MethodInsnNode mi
                    && "java/lang/Integer".equals(mi.owner)
                    && "valueOf".equals(mi.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static void patchMtsGetPackResourceNegCache(MethodNode mn) {
        // 1) Right after `aload 7; ifnull ...` (cache hit on resourceLookupCache.get(path)):
        //    if (cached.intValue() == -1) return null;
        //    Look for: checkcast java/lang/Integer -> astore 7 -> aload 7 -> ifnull L_miss
        boolean patchedHit = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && MTS_OWNER.equals(fi.owner)
                && "resourceLookupCache".equals(fi.name)) {
                AbstractInsnNode cur = n.getNext();
                int steps = 0;
                while (cur != null && steps < 12) {
                    if (cur instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                        // Right after IFNULL, cached (local 7) is known non-null.
                        // Insert: if (cached.intValue() == -1) return null;
                        LabelNode notNeg = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                        ins.add(new InsnNode(Opcodes.ICONST_M1));
                        ins.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notNeg));
                        ins.add(new InsnNode(Opcodes.ACONST_NULL));
                        ins.add(new InsnNode(Opcodes.ARETURN));
                        ins.add(notNeg);
                        ins.add(new FrameNode(
                            Opcodes.F_APPEND, 2,
                            new Object[] { "java/lang/String", "java/lang/Integer" },
                            0, null));
                        mn.instructions.insert(ji, ins);
                        // Update ji.label's existing F_APPEND [String, Integer] -> F_SAME (since notNeg already appended them!)
                        for (AbstractInsnNode fn = ji.label.getNext(); fn != null; fn = fn.getNext()) {
                            if (fn instanceof FrameNode fr) {
                                if (fr.type == Opcodes.F_APPEND) {
                                    fr.type = Opcodes.F_SAME;
                                    fr.local = null;
                                    fr.stack = null;
                                }
                                break;
                            }
                            if (!(fn instanceof LineNumberNode) && !(fn instanceof LabelNode)) {
                                break;
                            }
                        }
                        patchedHit = true;
                        break;
                    }
                    cur = cur.getNext();
                    steps++;
                }
                if (patchedHit) break;
            }
        }
        if (!patchedHit) {
            throw new IllegalStateException("Could not find resourceLookupCache hit branch in getPackResource");
        }

        // 2) Before the final `aconst_null; areturn` at the end of getPackResource:
        //    resourceLookupCache.put(path, Integer.valueOf(-1));
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode prev = prevReal(n.getPrevious());
                if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                    lastRet = prev;
                    break;
                }
            }
        }
        if (lastRet == null) {
            throw new IllegalStateException("Could not find final null return in getPackResource");
        }
        InsnList putNeg = new InsnList();
        putNeg.add(new FieldInsnNode(Opcodes.GETSTATIC, MTS_OWNER, "resourceLookupCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        putNeg.add(new VarInsnNode(Opcodes.ALOAD, 1));
        putNeg.add(new InsnNode(Opcodes.ICONST_M1));
        putNeg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        putNeg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        putNeg.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(lastRet, putNeg);
    }

    private static void rewriteMtsScanDelegate(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTS_OWNER, MTS_LOOKUP, "(Ljava/lang/String;)Ljava/io/InputStream;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    private static MethodNode buildMtsCollectDirJars() {
        // private static void oalgo$collectDirJars(Set<Path> out, Path dir)
        // Locals: 0=Set out, 1=Path dir, 2=DirectoryStream ds, 3=Iterator it, 4=Path p
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MTS_SCAN_DIR, "(Ljava/util/Set;Ljava/nio/file/Path;)V", null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchEx = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode doneLoop = new LabelNode();
        LabelNode ret = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchEx, "java/lang/Throwable"));

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "isDirectory", "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("*.jar"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "newDirectoryStream", "(Ljava/nio/file/Path;Ljava/lang/String;)Ljava/nio/file/DirectoryStream;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/DirectoryStream", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(loop);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[] { "java/util/Set", "java/nio/file/Path", "java/nio/file/DirectoryStream", "java/util/Iterator" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, doneLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "isRegularFile", "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(next);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(doneLoop);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/DirectoryStream", "close", "()V", true));
        il.add(tryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, ret));

        il.add(catchEx);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Set", "java/nio/file/Path" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));

        il.add(ret);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Set", "java/nio/file/Path" },
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildMtsGetModJarIndex() {
        // private static synchronized Map<String, Path> oalgo$getModJarIndex()
        // Builds Map<entryName, jarPath> ONCE for all unique JARs in ModList + FMLPaths.MODSDIR (assets/ entries only).
        // Locals: 0=Map idx, 1=LinkedHashSet jars, 2=Iterator modIt/jarIt, 3=ModContainer/Path, 4=String modId/ZipFile, 5=Path/Enumeration, 6=ZipEntry, 7=String name
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            MTS_GET_IDX, "()Ljava/util/Map;", null, null);
        LabelNode build = new LabelNode();
        LabelNode modTryStart = new LabelNode();
        LabelNode modTryEnd = new LabelNode();
        LabelNode modCatch = new LabelNode();
        LabelNode modLoop = new LabelNode();
        LabelNode modNext = new LabelNode();
        LabelNode modDone = new LabelNode();
        LabelNode dirTryStart = new LabelNode();
        LabelNode dirTryEnd = new LabelNode();
        LabelNode dirCatch = new LabelNode();
        LabelNode dirAfter = new LabelNode();
        LabelNode jarLoop = new LabelNode();
        LabelNode jarTryStart = new LabelNode();
        LabelNode jarTryEnd = new LabelNode();
        LabelNode jarCatch = new LabelNode();
        LabelNode entryLoop = new LabelNode();
        LabelNode entryNext = new LabelNode();
        LabelNode entryDone = new LabelNode();
        LabelNode jarNext = new LabelNode();
        LabelNode jarsDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(modTryStart, modTryEnd, modCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(dirTryStart, dirTryEnd, dirCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(jarTryStart, jarTryEnd, jarCatch, "java/lang/Throwable"));

        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MTS_OWNER, MTS_IDX_FIELD, "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, build));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(build);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { "java/util/Map" }, 0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // 1) Collect unique JAR paths from ModList
        il.add(modTryStart);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "getSortedMods", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(modLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, modDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/fml/ModContainer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModContainer", "getModId", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode("minecraft"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, modNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode("neoforge"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, modNext));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "getModFileById", "(Ljava/lang/String;)Lnet/neoforged/neoforgespi/language/IModFileInfo;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, modNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/language/IModFileInfo", "getFile", "()Lnet/neoforged/neoforgespi/locating/IModFile;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/locating/IModFile", "getFilePath", "()Ljava/nio/file/Path;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, modNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "isRegularFile", "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, modNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashSet", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(modNext);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator" },
            0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, modLoop));
        il.add(modDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(modTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, dirTryStart));

        il.add(modCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));

        // 2) Collect any extra *.jar in FMLPaths.MODSDIR and mts parent dir
        il.add(dirTryStart);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/fml/loading/FMLPaths", "MODSDIR", "Lnet/neoforged/fml/loading/FMLPaths;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/loading/FMLPaths", "get", "()Ljava/nio/file/Path;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTS_OWNER, MTS_SCAN_DIR, "(Ljava/util/Set;Ljava/nio/file/Path;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        il.add(new LdcInsnNode("mts"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "getModFileById", "(Ljava/lang/String;)Lnet/neoforged/neoforgespi/language/IModFileInfo;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, dirTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/language/IModFileInfo", "getFile", "()Lnet/neoforged/neoforgespi/locating/IModFile;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/locating/IModFile", "getFilePath", "()Ljava/nio/file/Path;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getParent", "()Ljava/nio/file/Path;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTS_OWNER, MTS_SCAN_DIR, "(Ljava/util/Set;Ljava/nio/file/Path;)V", false));
        il.add(dirTryEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet" },
            0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, dirAfter));

        il.add(dirCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));

        // 3) Scan each unique JAR ONCE for non-directory assets/ entries
        il.add(dirAfter);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashSet", "iterator", "()Ljava/util/Iterator;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(jarLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, jarsDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(jarTryStart);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/zip/ZipFile"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toFile", "()Ljava/io/File;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/zip/ZipFile", "<init>", "(Ljava/io/File;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipFile", "entries", "()Ljava/util/Enumeration;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(entryLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator", "java/nio/file/Path", "java/util/zip/ZipFile", "java/util/Enumeration" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Enumeration", "hasMoreElements", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, entryDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Enumeration", "nextElement", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/zip/ZipEntry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipEntry", "isDirectory", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, entryNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipEntry", "getName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new LdcInsnNode("assets/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, entryNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(entryNext);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator", "java/nio/file/Path", "java/util/zip/ZipFile", "java/util/Enumeration" },
            0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, entryLoop));

        il.add(entryDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipFile", "close", "()V", false));
        il.add(jarTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, jarNext));

        il.add(jarCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));

        il.add(jarNext);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[] { "java/util/Map", "java/util/LinkedHashSet", "java/util/Iterator" },
            0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, jarLoop));

        il.add(jarsDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, MTS_OWNER, MTS_IDX_FIELD, "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildMtsLookupIndexedJar() {
        // private static InputStream oalgo$lookupIndexedJar(String entryPath)
        // Locals: 0=String entryPath, 1=Path jarPath, 2=ZipFile zf, 3=ZipEntry ze, 4=InputStream is, 5=byte[] bytes
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MTS_LOOKUP, "(Ljava/lang/String;)Ljava/io/InputStream;", null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchEx = new LabelNode();
        LabelNode missEntry = new LabelNode();
        LabelNode retNull = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchEx, "java/lang/Throwable"));

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MTS_OWNER, MTS_IDX_FIELD, "Ljava/util/Map;"));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode haveIdx = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveIdx));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTS_OWNER, MTS_GET_IDX, "()Ljava/util/Map;", false));
        il.add(haveIdx);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[] { "java/lang/String" },
            1, new Object[] { "java/util/Map" }));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));

        il.add(tryStart);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/zip/ZipFile"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toFile", "()Ljava/io/File;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/zip/ZipFile", "<init>", "(Ljava/io/File;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipFile", "getEntry", "(Ljava/lang/String;)Ljava/util/zip/ZipEntry;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, missEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipFile", "getInputStream", "(Ljava/util/zip/ZipEntry;)Ljava/io/InputStream;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "readAllBytes", "()[B", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipFile", "close", "()V", false));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/io/ByteArrayInputStream"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/io/ByteArrayInputStream", "<init>", "([B)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(missEntry);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[] { "java/lang/String", "java/nio/file/Path", "java/util/zip/ZipFile", "java/util/zip/ZipEntry" },
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/ZipFile", "close", "()V", false));
        il.add(tryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, retNull));

        il.add(catchEx);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { "java/lang/String", "java/nio/file/Path" },
            1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));

        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[] { "java/lang/String" },
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // =========================================================================
    // 3. DistantHorizons: zero-alloc DhChunkPos.hashCode()
    // =========================================================================
    private static boolean handleDh(ClassNode cn, String mode) {
        if (!DH_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode hc = findMethod(cn, "hashCode", "()I");
        if (hc == null) {
            throw new IllegalStateException("Missing DhChunkPos.hashCode()I");
        }
        boolean clean = !callsMethod(hc, "java/util/Objects", "hash", "([Ljava/lang/Object;)I");
        if (clean) {
            return true;
        }
        if ("check".equals(mode)) {
            return false;
        }
        hc.instructions.clear();
        hc.tryCatchBlocks.clear();
        hc.localVariables = null;
        InsnList il = hc.instructions;
        // Exact same value as Objects.hash(this.x, this.z) = 31 * (31 + x) + z
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DH_OWNER, "x", "I"));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DH_OWNER, "z", "I"));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.IRETURN));
        return false;
    }

    // =========================================================================
    // 4. Entity Texture Features: MixinIdentifier @Inject(CIR) -> @ModifyReturnValue
    // =========================================================================
    private static boolean handleEtf(ClassNode cn, String mode) {
        if (!ETF_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mrv = findMethod(cn, "etf$illegalPathOverride", "(ZLjava/lang/String;)Z");
        MethodNode oldInj = findMethod(cn, "etf$illegalPathOverride",
            "(Ljava/lang/String;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        boolean hasHelper = findMethod(cn, ETF_LOG_HELPER, "(Ljava/lang/String;)Z") != null;

        if (mrv != null && oldInj == null && hasHelper) {
            return true;
        }
        if ("check".equals(mode)) {
            return false;
        }
        if (oldInj == null) {
            throw new IllegalStateException("Missing expected etf$illegalPathOverride @Inject method");
        }

        // Replace @Inject method with @ModifyReturnValue(method={"isValidPath"}, at={@At("RETURN")}, require=0)
        // signature: private static boolean etf$illegalPathOverride(boolean original, @Local(argsOnly=true) String path)
        oldInj.desc = "(ZLjava/lang/String;)Z";
        oldInj.signature = null;
        oldInj.localVariables = null;
        oldInj.tryCatchBlocks.clear();
        oldInj.instructions.clear();

        // Update method annotation: replace @Inject with @ModifyReturnValue
        AnnotationNode mrvAnn = new AnnotationNode("Lcom/llamalad7/mixinextras/injector/ModifyReturnValue;");
        mrvAnn.values = new ArrayList<>();
        mrvAnn.values.add("method");
        mrvAnn.values.add(List.of("isValidPath"));
        AnnotationNode atAnn = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        atAnn.values = new ArrayList<>();
        atAnn.values.add("value");
        atAnn.values.add("RETURN");
        mrvAnn.values.add("at");
        mrvAnn.values.add(List.of(atAnn));
        mrvAnn.values.add("require");
        mrvAnn.values.add(0);
        oldInj.visibleAnnotations = new ArrayList<>(List.of(mrvAnn));

        // Add @Local(argsOnly=true) on parameter 1 (String path) (CLASS retention -> invisibleParameterAnnotations)
        AnnotationNode localAnn = new AnnotationNode("Lcom/llamalad7/mixinextras/sugar/Local;");
        localAnn.values = new ArrayList<>();
        localAnn.values.add("argsOnly");
        localAnn.values.add(Boolean.TRUE);
        oldInj.invisibleAnnotableParameterCount = 2;
        oldInj.invisibleParameterAnnotations = new List[] { null, new ArrayList<>(List.of(localAnn)) };
        oldInj.visibleParameterAnnotations = null;

        // Body:
        //   if (original) return true;
        //   TConfig cfg = ETF.config().getConfig();
        //   if (cfg == null) return false;
        //   IllegalPathMode m = ((ETFConfig) cfg).illegalPathSupportMode;
        //   if (m == IllegalPathMode.None || path == null || path.equals("DUMMY") || path.isBlank()) return false;
        //   switch ($SwitchMap[m.ordinal()]) {
        //     case 1: if ((contains /entity/|optifine/|etf/|emf/) && (endsWith .png|.properties|.mcmeta|.jem|.jpm)) return oalgo$allowPathAndLog(path); return false;
        //     case 2: return oalgo$allowPathAndLog(path);
        //     default: ETFUtils2.logWarn("this message should not appear #65164"); return false;
        //   }
        // Locals: 0=boolean original, 1=String path, 2=TConfig, 3=IllegalPathMode
        InsnList il = oldInj.instructions;
        LabelNode checkInvalid = new LabelNode();
        LabelNode retFalse = new LabelNode();
        LabelNode case1 = new LabelNode();
        LabelNode case1Ext = new LabelNode();
        LabelNode case2 = new LabelNode();
        LabelNode defBranch = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFEQ, checkInvalid));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(checkInvalid);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ETF_MAIN, "config", "()L" + ETF_TCONF_HANDLER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ETF_TCONF_HANDLER, "getConfig", "()L" + ETF_TCONF + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ETF_CONFIG));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ETF_CONFIG, "illegalPathSupportMode", "L" + ETF_MODE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ETF_MODE, "None", "L" + ETF_MODE + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("DUMMY"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isBlank", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ETF_SWITCH,
            "$SwitchMap$traben$entity_texture_features$config$ETFConfig$IllegalPathMode", "[I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ETF_MODE, "ordinal", "()I", false));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new LookupSwitchInsnNode(defBranch, new int[] { 1, 2 }, new LabelNode[] { case1, case2 }));

        // Case 1: Entity mode
        il.add(case1);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[] { Opcodes.INTEGER, "java/lang/String", ETF_TCONF, ETF_MODE },
            0, new Object[0]));
        addStrCheck(il, "contains", "(Ljava/lang/CharSequence;)Z", "/entity/", case1Ext);
        addStrCheck(il, "contains", "(Ljava/lang/CharSequence;)Z", "optifine/", case1Ext);
        addStrCheck(il, "contains", "(Ljava/lang/CharSequence;)Z", "etf/", case1Ext);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("emf/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

        il.add(case1Ext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        addStrCheck(il, "endsWith", "(Ljava/lang/String;)Z", ".png", case2);
        addStrCheck(il, "endsWith", "(Ljava/lang/String;)Z", ".properties", case2);
        addStrCheck(il, "endsWith", "(Ljava/lang/String;)Z", ".mcmeta", case2);
        addStrCheck(il, "endsWith", "(Ljava/lang/String;)Z", ".jem", case2);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(".jpm"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

        // Case 2: All mode (or Case 1 matched)
        il.add(case2);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ETF_OWNER, ETF_LOG_HELPER, "(Ljava/lang/String;)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Default
        il.add(defBranch);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new LdcInsnNode("this message should not appear #65164"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ETF_UTILS, "logWarn", "(Ljava/lang/String;)V", false));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[] { Opcodes.INTEGER, "java/lang/String" },
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        if (!hasHelper) {
            cn.methods.add(buildEtfAllowPathHelper());
        }
        return false;
    }

    private static void addStrCheck(InsnList il, String method, String desc, String lit, LabelNode ifTrue) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(lit));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", method, desc, false));
        il.add(new JumpInsnNode(Opcodes.IFNE, ifTrue));
    }

    private static MethodNode buildEtfAllowPathHelper() {
        // @Unique private static boolean oalgo$allowPathAndLog(String path)
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            ETF_LOG_HELPER, "(Ljava/lang/String;)Z", null, null);
        mn.visibleAnnotations = new ArrayList<>(List.of(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;")));
        LabelNode alreadyLogged = new LabelNode();
        InsnList il = mn.instructions;

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ETF_OWNER, "EXCUSED_ILLEGAL_PATHS", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, alreadyLogged));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        il.add(new LdcInsnNode("config.entity_texture_features.illegal_path_warn"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ETF_MAIN, "getTextFromTranslation",
            "(Ljava/lang/String;)Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString",
            "()Ljava/lang/String;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
            "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode(" ["));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
            "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
            "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("]"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
            "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString",
            "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ETF_UTILS, "logWarn", "(Ljava/lang/String;)V", false));

        il.add(alreadyLogged);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // =========================================================================
    // Shared ASM helpers
    // =========================================================================
    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        return null;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode vcn = new ClassNode();
        cr.accept(new CheckClassAdapter(vcn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def find_java_tools() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        bdir = Path(java_home) / "bin"
        java = bdir / ("java.exe" if os.name == "nt" else "java")
        javac = bdir / ("javac.exe" if os.name == "nt" else "javac")
        if java.is_file() and javac.is_file():
            return str(java), str(javac)
    java_p = shutil.which("java")
    javac_p = shutil.which("javac")
    if java_p and javac_p:
        return java_p, javac_p
    raise RuntimeError("Could not locate JDK java/javac executables (set JAVA_HOME or PATH)")


def find_asm_jars(extra_dirs: list[Path]) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util", "asm-commons")
    search_roots = list(extra_dirs)
    for env_key in ("OALGO_ASM_DIR", "ASM_DIR"):
        env_asm = os.environ.get(env_key)
        if env_asm:
            search_roots.append(Path(env_asm))
    search_roots.extend(
        [
            Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        ]
    )
    found: dict[str, Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for art in needed:
            if art in found:
                continue
            matches = sorted(root.rglob(f"{art}-9.*.jar"))
            matches = [
                m
                for m in matches
                if not m.name.endswith(("-sources.jar", "-javadoc.jar"))
            ]
            if matches:
                found[art] = matches[-1]
        if len(found) == len(needed):
            break
    missing = [a for a in needed if a not in found]
    if missing:
        raise RuntimeError(
            f"Missing OW2 ASM 9.x JARs ({', '.join(missing)}); pass --asm-dir <path>"
        )
    return [found[a] for a in needed]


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


class AsmRunner:
    def __init__(self, extra_asm_dirs: list[Path]) -> None:
        self.java, self.javac = find_java_tools()
        self.asm_jars = find_asm_jars(extra_asm_dirs)
        self.sep = ";" if os.name == "nt" else ":"
        self.asm_cp = self.sep.join(str(p) for p in self.asm_jars)
        self._td = tempfile.TemporaryDirectory(prefix="oalgo_p3r_jfr_w2_")
        self.tdir = Path(self._td.name)
        self.tool_dir = self.tdir / "classes"
        self.tool_dir.mkdir(parents=True, exist_ok=True)

        java_src = self.tdir / "PatchP3rJfrWave2.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        compile_af = self.tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + self.asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [self.javac, f"@{compile_af}", "-d", str(self.tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            self.close()
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        self.run_af = self.tdir / "run_cp.txt"
        self.run_af.write_text(
            '-cp "' + (str(self.tool_dir) + self.sep + self.asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )

    def run(self, kind: str, mode: str, class_bytes: bytes) -> tuple[int, bytes, str]:
        work_file = self.tdir / f"{kind}_{mode}.class"
        work_file.write_bytes(class_bytes)
        rc_r = subprocess.run(
            [self.java, f"@{self.run_af}", "PatchP3rJfrWave2", kind, mode, str(work_file)],
            capture_output=True,
            text=True,
        )
        msg = (rc_r.stdout + rc_r.stderr).strip()
        if mode == "check":
            return rc_r.returncode, class_bytes, msg
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed ({kind}):\n{msg}")
        return 0, work_file.read_bytes(), msg

    def close(self) -> None:
        self._td.cleanup()


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".oalgo_p3r_jfr_w2_tmp_", suffix=".jar", dir=str(jar_path.parent)
    )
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


def discover_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str, str, bytes]]]]:
    jar_candidates: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    jar_candidates.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar":
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                jar_candidates.append(p)

    matched: list[tuple[Path, list[tuple[str, str, str, bytes]]]] = []
    for jar in jar_candidates:
        try:
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            continue
        jar_targets = [t for t in TARGETS if t[1] in names]
        if jar_targets:
            matched.append((jar, jar_targets))
    return matched


def check_jar(
    runner: AsmRunner, jar: Path, jar_targets: list[tuple[str, str, str, bytes]]
) -> tuple[bool, list[str]]:
    details: list[str] = []
    all_ok = True
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for kind, cls_entry, marker, marker_val in jar_targets:
            marker_ok = marker in names and zf.read(marker) == marker_val
            rc, _, msg = runner.run(kind, "check", zf.read(cls_entry))
            ok = marker_ok and (rc == 0)
            if not ok:
                all_ok = False
            details.append(f"{kind}:{'OK' if ok else 'PENDING'}(marker={marker_ok},{msg})")
    return all_ok, details


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r JFR Hot-Paths Wave 2 (Lithostitched, Immersive-Vehicles, DistantHorizons, ETF)"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target JARs are patched")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently to target JARs")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target JAR path(s)")
    args = parser.parse_args(argv)

    matched = discover_targets(args.paths)
    if not matched:
        print(
            f"[p3r-jfr-wave2] ERROR: no matching Lithostitched/MTS/DH/ETF JARs found in {args.paths}",
            file=sys.stderr,
        )
        return 2

    runner = AsmRunner([Path(d) for d in args.asm_dir])
    pending = 0
    try:
        for jar, jar_targets in matched:
            ok, details = check_jar(runner, jar, jar_targets)
            if args.check:
                status = "OK" if ok else "PENDING"
                print(f"[p3r-jfr-wave2] CHECK {status}: {jar.name} ({'; '.join(details)})")
                if not ok:
                    pending += 1
            else:
                if ok:
                    print(f"[p3r-jfr-wave2] UP-TO-DATE: {jar.name} ({'; '.join(details)})")
                    continue
                updates: dict[str, bytes] = {}
                apply_msgs: list[str] = []
                with zipfile.ZipFile(jar, "r") as zf:
                    for kind, cls_entry, marker, marker_val in jar_targets:
                        _, new_bytes, msg = runner.run(kind, "apply", zf.read(cls_entry))
                        updates[cls_entry] = new_bytes
                        updates[marker] = marker_val
                        apply_msgs.append(msg)
                rewrite_jar(jar, updates)
                post_ok, post_details = check_jar(runner, jar, jar_targets)
                if not post_ok:
                    print(
                        f"[p3r-jfr-wave2] ERROR: post-apply check failed for {jar.name}: {'; '.join(post_details)}",
                        file=sys.stderr,
                    )
                    return 2
                print(
                    f"[p3r-jfr-wave2] APPLIED: {jar.name} ({'; '.join(apply_msgs)} | {'; '.join(post_details)})"
                )
    finally:
        runner.close()

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
