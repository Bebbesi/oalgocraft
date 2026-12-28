#!/usr/bin/env python3
"""Mega-swarm Slice 6 (Render, Shaders, Perf, Client, UI, Audio & Core Libs) MC 26.4 patcher.

Applies deterministic, idempotent OW2 ASM 9.11 bug fixes & Java 25 bytecode optimizations:

Part 1 — Targeted bug fixes & hot-path optimizations (6 JARs, 8 classes):
  1. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
     - com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper.class (deserialize):
       * Fixes check-then-act race on BROKEN_RESOURCE_LOCATIONS (`!oalgo$syncContains` then
         `oalgo$syncAdd` -> atomic `if (oalgo$syncAdd(...))`), and lowers missing-block /
         missing-property log severity from `LOGGER.warn` to `LOGGER.debug` (eliminates
         D26 live WARN spam for removed `immersivegeology:*` & migrated `create:copycat_*`
         states without hiding real errors).
       * Replaces double ConcurrentHashMap lookup (`containsKey(k)` + `get(k)`) at method
         entry with single `get(k)` + null check.
     - com/seibel/distanthorizons/common/wrappers/worldGeneration/mimicObject/DhLitWorldGenRegion.class
       (oalgo$getBiomeBlendRadius):
       * Replaces per-block `Class.forName` + `getMethod` + `getField` + `Method.invoke`
         (and per-block `ClassNotFoundException` stack capture on dedicated servers!) with
         cached `oalgo$bbrFailed` / `oalgo$bbrOpt` / `oalgo$bbrGet` + 2000ms TTL cache.
  2. Iceberg-Suite-26.4.jar
     - com/anthonyhilyard/advancementplaques/ui/ToastManagerWrapper.class (oalgo$updateWailaJade):
       * Adds `oalgo$lastShowingPlaque` transition guard so reflective `disableWaila`/
         `disableJade`/`enableWaila`/`enableJade` calls only fire on visibility transitions
         instead of 60-240x/sec every rendered frame.
  3. SharedLibs-Suite-26.4.jar
     - net/smileycorp/atlas/api/client/PlanarQuadRenderer.class (getQuadsFor):
       * Lazily caches all 6 constant unit-quad `Vec3[4]` arrays by `Direction.ordinal()`
         (callers in RenderingUtils only read elements via `aaload`), eliminating 5 heap
         allocations (`Vec3[4]` + 4 `Vec3`) per call.
  4. gpucraft-2.0.6.jar
     - com/oalgocraft/gpucraft/passive/DimensionDiscoveryService.class (matchesPattern):
       * Adds bounded `ConcurrentHashMap<String, Pattern>` cache (`oalgo$PAT_CACHE`, cleared
         at 256 entries) so `regex:` dimension patterns compile once instead of per call.
  5. JEI-Suite-26.4.jar
     - com/christofmeg/justenoughbreeding/rei/REIUtils.class (drawMobNameAndEntity):
       * Replaces `.replaceAll(":[^:]*$", "")` with zero-regex `oalgo$stripTrailingColon(String)`.
     - mezz/jei/modshade/org/apache/lucene/search/BooleanScorerSupplier.class (computeCost):
       * Replaces `Stream.concat(MUST.stream(), FILTER.stream()).mapToLong(...).min()` with
         zero-stream `oalgo$minCost(Collection, Collection)` (avoiding Stream, lambda, and
         OptionalLong allocations during Lucene query cost computation).
  6. VoiceChat-Suite-26.4.jar
     - de/maxhenkel/voicechat/gui/group/JoinGroupList.class (updateGroups):
       * Replaces `groups.stream().filter(!isHidden).collect(Collectors.toMap(...))` with
         zero-stream `oalgo$buildGroupMap(Collection)`.

Part 2 — Java 25 lazy-helper optimization engine (`j25_opt_core.py`) on 24 safe pending JARs:
  Sodium-Suite, iris-neoforge, DistantHorizons, DistantHorizonsSeedGen, moreculling,
  AmbientSounds-Suite, TR7ZW-Suite, ETF-EMF-Suite, FancyMenu-Suite, VoiceChat-Suite,
  journeymap, ftb-ultimine, Fzzy-Effects-Suite, VisualsQoL-Shared-Suite, Iceberg-Suite,
  CustomPlayerModels, libIPN, CrashAssistant, PerfUtils-Suite, servercore, spark,
  SharedLibs-Suite, GeckoLib-Suite, better_lib.
  (Explicitly excludes `kotlinforforge-6.6.0-all.jar` per stdlib-intrinsics rule and holds
  `fbxskins-1.3.0.jar` pending server 588KB vs client 4.45MB BFX parity resolution.)

Safety invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES).
  - Explicit FrameNode(F_NEW/F_SAME/F_SAME1/F_FULL) on every inserted control-flow target.
  - CheckClassAdapter + BasicVerifier + verify_zip_integrity() on every modified class/JAR.
  - Preserves ZIP_STORED on META-INF/jarjar/*.jar and directories; strips JAR signatures.
  - Atomic replace with Windows retry backoff; fully deterministic and idempotent.

Usage:
  python port/tools/patch_mega_render_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_mega_render_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error / precondition or verification failure
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j25_opt_core
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
ICEBERG_JAR = "Iceberg-Suite-26.4.jar"
SHAREDLIBS_JAR = "SharedLibs-Suite-26.4.jar"
GPUCRAFT_JAR = "gpucraft-2.0.6.jar"
JEI_JAR = "JEI-Suite-26.4.jar"
VOICECHAT_JAR = "VoiceChat-Suite-26.4.jar"

TARGETED_JARS = (
    DH_JAR,
    ICEBERG_JAR,
    SHAREDLIBS_JAR,
    GPUCRAFT_JAR,
    JEI_JAR,
    VOICECHAT_JAR,
)

J25_JARS = (
    "Sodium-Suite-26.4.jar",
    "iris-neoforge-1.12.5+mc26.4.1.jar",
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
    "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar",
    "moreculling-neoforge-26.4-1.10.0-beta.1.jar",
    "AmbientSounds-Suite-26.4.jar",
    "TR7ZW-Suite-26.4.jar",
    "ETF-EMF-Suite-26.4.jar",
    "FancyMenu-Suite-26.4.jar",
    "VoiceChat-Suite-26.4.jar",
    "journeymap-neoforge-26.4-6.0.12.jar",
    "ftb-ultimine-neoforge-26.4.0.6.jar",
    "Fzzy-Effects-Suite-26.4.jar",
    "VisualsQoL-Shared-Suite-26.4.jar",
    "Iceberg-Suite-26.4.jar",
    "CustomPlayerModels-26.4-0.6.28c.jar",
    "libIPN-neoforge-26.4-6.10.0.jar",
    "CrashAssistant-neoforge-26.4-1.11.15.jar",
    "PerfUtils-Suite-26.4.jar",
    "servercore-neoforge-1.6.0+26.4.jar",
    "spark-1.10.201-neoforge.jar",
    "SharedLibs-Suite-26.4.jar",
    "GeckoLib-Suite-26.4.jar",
    "better_lib-neoforge-26.4-2.1.3.jar",
    "fbxskins-1.3.0.jar",
)

ALL_TARGET_JARS = tuple(dict.fromkeys(TARGETED_JARS + J25_JARS))

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchMegaRender {
    static final String DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar";
    static final String ICEBERG_JAR = "Iceberg-Suite-26.4.jar";
    static final String SHAREDLIBS_JAR = "SharedLibs-Suite-26.4.jar";
    static final String GPUCRAFT_JAR = "gpucraft-2.0.6.jar";
    static final String JEI_JAR = "JEI-Suite-26.4.jar";
    static final String VOICECHAT_JAR = "VoiceChat-Suite-26.4.jar";

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchMegaRender <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean pending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                String jarName = jarPath.getFileName().toString();
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) pending = true;
                System.out.printf("TARGET=%s mode=%s changed=%s%n", jarName, args[0], changed);
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    private static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (entryData.containsKey(nm)) continue;
                entries.add(ze);
                entryData.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        switch (jarName) {
            case DH_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper.class",
                    PatchMegaRender::patchDhBlockStateWrapper);
                patchEntry(entryData, replacements, apply,
                    "com/seibel/distanthorizons/common/wrappers/worldGeneration/mimicObject/DhLitWorldGenRegion.class",
                    PatchMegaRender::patchDhBiomeBlendRadius);
            }
            case ICEBERG_JAR -> patchEntry(entryData, replacements, apply,
                "com/anthonyhilyard/advancementplaques/ui/ToastManagerWrapper.class",
                PatchMegaRender::patchIcebergToastGuard);
            case SHAREDLIBS_JAR -> patchEntry(entryData, replacements, apply,
                "net/smileycorp/atlas/api/client/PlanarQuadRenderer.class",
                PatchMegaRender::patchSharedLibsPlanarQuad);
            case GPUCRAFT_JAR -> patchEntry(entryData, replacements, apply,
                "com/oalgocraft/gpucraft/passive/DimensionDiscoveryService.class",
                PatchMegaRender::patchGpuCraftRegexCache);
            case JEI_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "com/christofmeg/justenoughbreeding/rei/REIUtils.class",
                    PatchMegaRender::patchJeiReiUtilsStripColon);
                patchEntry(entryData, replacements, apply,
                    "mezz/jei/modshade/org/apache/lucene/search/BooleanScorerSupplier.class",
                    PatchMegaRender::patchJeiLuceneComputeCost);
            }
            case VOICECHAT_JAR -> patchEntry(entryData, replacements, apply,
                "de/maxhenkel/voicechat/gui/group/JoinGroupList.class",
                PatchMegaRender::patchVoiceChatJoinGroupList);
            default -> { return false; }
        }

        if (replacements.isEmpty()) return false;
        if (!apply) return true;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(orig.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSignatureEntry(nm)) continue;
                byte[] data = replacements.getOrDefault(nm, entryData.get(nm));
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) out.setLastModifiedTime(ze.getLastModifiedTime());
                int method = (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED || nm.startsWith("META-INF/jarjar/"))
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
                if (!ze.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }
        Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".mrtmp");
        Files.write(tmp, baos.toByteArray());
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    is.readAllBytes();
                }
            }
        }
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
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

    @FunctionalInterface
    interface ClassTransform {
        // Returns null if already patched; non-null replacement bytes (or empty sentinel when !apply) if changed.
        byte[] apply(byte[] classBytes, boolean doApply) throws Exception;
    }

    private static void patchEntry(Map<String, byte[]> entryData, Map<String, byte[]> replacements,
                                   boolean apply, String entry, ClassTransform xf) throws Exception {
        byte[] raw = entryData.get(entry);
        if (raw == null) {
            throw new IllegalStateException("PRECONDITION_MISSING_ENTRY: " + entry);
        }
        byte[] out = xf.apply(raw, apply);
        if (out != null) {
            replacements.put(entry, out);
            System.out.printf("  CLASS=%s state=%s%n", entry, apply ? "PATCHED" : "PENDING");
        } else {
            System.out.printf("  CLASS=%s state=ALREADY_PATCHED%n", entry);
        }
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassReader origCr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new RuntimeException("BasicVerifier failed on " + chk.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode x = n == null ? null : n.getNext(); x != null; x = x.getNext()) {
            if (!(x instanceof LabelNode) && !(x instanceof LineNumberNode) && !(x instanceof FrameNode)) {
                return x;
            }
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode x = n == null ? null : n.getPrevious(); x != null; x = x.getPrevious()) {
            if (!(x instanceof LabelNode) && !(x instanceof LineNumberNode) && !(x instanceof FrameNode)) {
                return x;
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // 1a. DistantHorizons: BlockStateWrapper.deserialize
    //     - Atomic oalgo$syncAdd() instead of check-then-act syncContains+syncAdd
    //     - LOGGER.warn -> LOGGER.debug for missing-block & missing-property logs
    //     - Single ConcurrentHashMap.get(key) instead of containsKey(key)+get(key)
    // -------------------------------------------------------------------------
    private static byte[] patchDhBlockStateWrapper(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper";
        String dhLogger = "com/seibel/distanthorizons/core/logging/DhLogger";
        String chm = "java/util/concurrent/ConcurrentHashMap";
        MethodNode mn = findMethod(cn, "deserialize",
            "(Ljava/lang/String;Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper;)Lcom/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper;");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing BlockStateWrapper.deserialize");

        if (hasField(cn, "oalgo$MR_BSW_V1")) return null;
        if (!apply) return new byte[0];

        // 1) Replace containsKey(k) + IFEQ + GETSTATIC + ALOAD + get(k) + CHECKCAST + ARETURN
        //    with single get(k) -> if non-null return (CHECKCAST).
        int chmReplaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && chm.equals(mi.owner) && "containsKey".equals(mi.name)
                    && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                AbstractInsnNode iIf = nextReal(mi);
                AbstractInsnNode iGs = nextReal(iIf);
                AbstractInsnNode iAl = nextReal(iGs);
                AbstractInsnNode iGet = nextReal(iAl);
                AbstractInsnNode iCast = nextReal(iGet);
                AbstractInsnNode iRet = nextReal(iCast);
                if (iIf instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ
                        && iGs instanceof FieldInsnNode gs && gs.getOpcode() == Opcodes.GETSTATIC
                        && owner.equals(gs.owner) && "WRAPPER_BY_RESOURCE_LOCATION".equals(gs.name)
                        && iAl instanceof VarInsnNode al && al.getOpcode() == Opcodes.ALOAD && al.var == 2
                        && iGet instanceof MethodInsnNode gmi && gmi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && chm.equals(gmi.owner) && "get".equals(gmi.name)
                        && iCast instanceof TypeInsnNode cast && cast.getOpcode() == Opcodes.CHECKCAST
                        && iRet != null && iRet.getOpcode() == Opcodes.ARETURN) {
                    // Replace containsKey with get; keep value in local 3 (temporarily overwritten only before line 46 which assigns AIR to local 3!).
                    // Wait: verify stack height stays 0 on fallthrough without adding a local slot:
                    //   WRAPPER_BY_RESOURCE_LOCATION.get(aload_2)
                    //   DUP; IFNULL lMiss; CHECKCAST BlockStateWrapper; ARETURN
                    //   lMiss: POP
                    LabelNode lMiss = new LabelNode();
                    InsnList repl = new InsnList();
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    repl.add(new InsnNode(Opcodes.DUP));
                    repl.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
                    repl.add(new TypeInsnNode(Opcodes.CHECKCAST, owner));
                    repl.add(new InsnNode(Opcodes.ARETURN));
                    repl.add(lMiss);
                    repl.add(new FrameNode(Opcodes.F_NEW, 3,
                        new Object[]{"java/lang/String", "com/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper", "java/lang/String"},
                        1, new Object[]{"java/lang/Object"}));
                    repl.add(new InsnNode(Opcodes.POP));
                    mn.instructions.insertBefore(mi, repl);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(iIf);
                    mn.instructions.remove(iGs);
                    mn.instructions.remove(iAl);
                    mn.instructions.remove(iGet);
                    mn.instructions.remove(iCast);
                    mn.instructions.remove(iRet);
                    chmReplaced++;
                    break;
                }
            }
        }
        if (chmReplaced != 1) {
            throw new IllegalStateException("PRECONDITION: expected 1 containsKey+get in BlockStateWrapper.deserialize, got " + chmReplaced);
        }

        // 2) Replace both check-then-act patterns:
        //      GETSTATIC BROKEN_RESOURCE_LOCATIONS; ALOAD 7; INVOKESTATIC oalgo$syncContains; IFNE lSkip;
        //      GETSTATIC BROKEN_RESOURCE_LOCATIONS; ALOAD 7; INVOKESTATIC oalgo$syncAdd; POP;
        //      ... LOGGER.warn(...)
        //    with atomic:
        //      GETSTATIC BROKEN_RESOURCE_LOCATIONS; ALOAD 7; INVOKESTATIC oalgo$syncAdd; IFEQ lSkip;
        //      ... LOGGER.debug(...)
        int raceFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && owner.equals(mi.owner) && "oalgo$syncContains".equals(mi.name)) {
                AbstractInsnNode iIfne = nextReal(mi);
                AbstractInsnNode iGs2 = nextReal(iIfne);
                AbstractInsnNode iAl2 = nextReal(iGs2);
                AbstractInsnNode iAdd = nextReal(iAl2);
                AbstractInsnNode iPop = nextReal(iAdd);
                if (iIfne instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNE
                        && iGs2 instanceof FieldInsnNode gs2 && gs2.getOpcode() == Opcodes.GETSTATIC
                        && "BROKEN_RESOURCE_LOCATIONS".equals(gs2.name)
                        && iAl2 instanceof VarInsnNode al2 && al2.getOpcode() == Opcodes.ALOAD && al2.var == 7
                        && iAdd instanceof MethodInsnNode addMi && addMi.getOpcode() == Opcodes.INVOKESTATIC
                        && "oalgo$syncAdd".equals(addMi.name)
                        && iPop != null && iPop.getOpcode() == Opcodes.POP) {
                    mi.name = "oalgo$syncAdd";
                    jmp.setOpcode(Opcodes.IFEQ); // syncAdd returns true if newly added -> skip log if false
                    mn.instructions.remove(iGs2);
                    mn.instructions.remove(iAl2);
                    mn.instructions.remove(iAdd);
                    mn.instructions.remove(iPop);
                    // Lower the immediately following LOGGER.warn to LOGGER.debug
                    boolean lowered = false;
                    for (AbstractInsnNode w = iIfne.getNext(); w != null && w != jmp.label; w = w.getNext()) {
                        if (w instanceof MethodInsnNode wmi && wmi.getOpcode() == Opcodes.INVOKEVIRTUAL
                                && dhLogger.equals(wmi.owner) && "warn".equals(wmi.name)
                                && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(wmi.desc)) {
                            wmi.name = "debug";
                            lowered = true;
                            break;
                        }
                    }
                    if (!lowered) {
                        throw new IllegalStateException("PRECONDITION: missing LOGGER.warn after BROKEN_RESOURCE_LOCATIONS guard");
                    }
                    raceFixed++;
                    next = jmp.getNext();
                }
            }
            n = next;
        }
        if (raceFixed != 2) {
            throw new IllegalStateException("PRECONDITION: expected 2 BROKEN_RESOURCE_LOCATIONS guards, got " + raceFixed);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$MR_BSW_V1", "Z", null, Integer.valueOf(1)));
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 1b. DistantHorizons: DhLitWorldGenRegion.oalgo$getBiomeBlendRadius()
    //     Caches Class/OptionInstance/Method + 2000ms TTL; server fast-returns 0.
    // -------------------------------------------------------------------------
    private static byte[] patchDhBiomeBlendRadius(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/seibel/distanthorizons/common/wrappers/worldGeneration/mimicObject/DhLitWorldGenRegion";
        MethodNode mn = findMethod(cn, "oalgo$getBiomeBlendRadius", "()I");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing oalgo$getBiomeBlendRadius");
        if (hasField(cn, "oalgo$bbrFailed")) return null;
        if (!apply) return new byte[0];

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$bbrFailed", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$bbrOpt", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$bbrGet", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$bbrCached", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$bbrNextMs", "J", null, null));

        // Rebuild method cleanly with explicit F_FULL frames (never COMPUTE_FRAMES).
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lNotFailed = new LabelNode();
        LabelNode lTryInitStart = new LabelNode();
        LabelNode lTryInitEnd = new LabelNode();
        LabelNode lCatchInit = new LabelNode();
        LabelNode lInitFail = new LabelNode();
        LabelNode lHaveOpt = new LabelNode();
        LabelNode lTryReadStart = new LabelNode();
        LabelNode lTryReadEnd = new LabelNode();
        LabelNode lCatchRead = new LabelNode();
        LabelNode lRetCached = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryInitStart, lTryInitEnd, lCatchInit, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryReadStart, lTryReadEnd, lCatchRead, "java/lang/Throwable"));

        InsnList il = mn.instructions;
        // if (oalgo$bbrFailed) return 0;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$bbrFailed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotFailed));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // long now = System.currentTimeMillis();
        // if (oalgo$bbrOpt != null && now < oalgo$bbrNextMs) return oalgo$bbrCached;
        il.add(lNotFailed);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$bbrOpt", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lTryInitStart));
        il.add(new VarInsnNode(Opcodes.LLOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$bbrNextMs", "J"));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, lHaveOpt));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$bbrCached", "I"));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Lazy one-time reflective discovery of Minecraft.getInstance().options.biomeBlendRadius()
        il.add(lTryInitStart);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/lang/Object"}, 0, new Object[]{}));
        il.add(new LdcInsnNode("net.minecraft.client.Minecraft"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("getInstance"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lInitFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("options"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lInitFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("biomeBlendRadius"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lInitFail));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("get"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$bbrGet", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$bbrOpt", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveOpt));

        il.add(lInitFail);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/lang/Object"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTryInitEnd);

        il.add(lCatchInit);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$bbrFailed", "Z"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Refresh cached value from cached OptionInstance + Method every 2000ms
        il.add(lHaveOpt);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/lang/Object"}, 0, new Object[]{}));
        il.add(lTryReadStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$bbrGet", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetCached));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Integer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetCached));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$bbrCached", "I"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 0));
        il.add(new LdcInsnNode(2000L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$bbrNextMs", "J"));
        il.add(lTryReadEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRetCached));

        il.add(lCatchRead);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.LLOAD, 0));
        il.add(new LdcInsnNode(2000L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$bbrNextMs", "J"));

        il.add(lRetCached);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.LONG, "java/lang/Object"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$bbrCached", "I"));
        il.add(new InsnNode(Opcodes.IRETURN));

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 2. Iceberg: ToastManagerWrapper.oalgo$updateWailaJade
    //    Only invoke disable/enable reflection on visibility state transitions.
    // -------------------------------------------------------------------------
    private static byte[] patchIcebergToastGuard(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/anthonyhilyard/advancementplaques/ui/ToastManagerWrapper";
        String plaqueArr = "[Lcom/anthonyhilyard/advancementplaques/ui/render/AdvancementPlaque;";
        MethodNode mn = findMethod(cn, "oalgo$updateWailaJade", "(" + plaqueArr + ")V");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing ToastManagerWrapper.oalgo$updateWailaJade");
        if (hasField(cn, "oalgo$lastShowingPlaque")) return null;
        if (!apply) return new byte[0];

        // Locate: ILOAD 1; IFEQ lEnable; GETSTATIC oalgo$disableWaila ...
        VarInsnNode iLoad1 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 1) {
                AbstractInsnNode nx = nextReal(vi);
                AbstractInsnNode nx2 = nextReal(nx);
                if (nx instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ
                        && nx2 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && "oalgo$disableWaila".equals(fi.name)) {
                    iLoad1 = vi;
                    break;
                }
            }
        }
        if (iLoad1 == null) {
            throw new IllegalStateException("PRECONDITION: could not locate iload_1/ifeq/disableWaila anchor");
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$lastShowingPlaque", "Z", null, null));

        // Insert right before iload_1:
        //   if (showing == oalgo$lastShowingPlaque) return;
        //   oalgo$lastShowingPlaque = showing;
        // Copy exact frame locals from previous FrameNode if any (avoids mismatched local slot count).
        LabelNode lProceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastShowingPlaque", "Z"));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lProceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lProceed);
        guard.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{plaqueArr, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastShowingPlaque", "Z"));
        mn.instructions.insertBefore(iLoad1, guard);

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 3. SharedLibs: PlanarQuadRenderer.getQuadsFor(Direction)
    //    Caches the 6 constant unit-quad Vec3[4] arrays by Direction.ordinal().
    // -------------------------------------------------------------------------
    private static byte[] patchSharedLibsPlanarQuad(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "net/smileycorp/atlas/api/client/PlanarQuadRenderer";
        String dir = "Lnet/minecraft/core/Direction;";
        String vecArr = "[Lnet/minecraft/world/phys/Vec3;";
        String desc = "(" + dir + ")" + vecArr;
        MethodNode mn = findMethod(cn, "getQuadsFor", desc);
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing PlanarQuadRenderer.getQuadsFor");
        if (hasField(cn, "oalgo$QUAD_CACHE")) return null;
        if (!apply) return new byte[0];

        // Rename existing method untouched to private static oalgo$computeQuadsFor
        mn.name = "oalgo$computeQuadsFor";
        mn.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$QUAD_CACHE", "[" + vecArr, null, null));

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getQuadsFor", desc, null, null);
        LabelNode lHaveCache = new LabelNode();
        LabelNode lNonNull = new LabelNode();
        InsnList il = wrap.instructions;

        // if (dir == null) return oalgo$computeQuadsFor(null);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$computeQuadsFor", desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Vec3[][] cache = oalgo$QUAD_CACHE;
        // if (cache == null) cache = oalgo$initQuadCache(); (volatile publish of fully populated array)
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/core/Direction"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$QUAD_CACHE", "[" + vecArr));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveCache));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$initQuadCache", "()[" + vecArr, false));

        il.add(lHaveCache);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/core/Direction"}, 1, new Object[]{"[" + vecArr}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "ordinal", "()I", false));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrap);

        // private static synchronized Vec3[][] oalgo$initQuadCache()
        MethodNode initM = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
            "oalgo$initQuadCache", "()[" + vecArr, null, null);
        LabelNode lNeedInit = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList ii = initM.instructions;
        ii.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$QUAD_CACHE", "[" + vecArr));
        ii.add(new InsnNode(Opcodes.DUP));
        ii.add(new JumpInsnNode(Opcodes.IFNULL, lNeedInit));
        ii.add(new InsnNode(Opcodes.ARETURN));

        ii.add(lNeedInit);
        ii.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{"[" + vecArr}));
        ii.add(new InsnNode(Opcodes.POP));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[" + dir, false));
        ii.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ii.add(new TypeInsnNode(Opcodes.ANEWARRAY, vecArr));
        ii.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ii.add(new InsnNode(Opcodes.ICONST_0));
        ii.add(new VarInsnNode(Opcodes.ISTORE, 2));

        ii.add(lLoop);
        ii.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[" + dir, "[" + vecArr, Opcodes.INTEGER}, 0, new Object[]{}));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ii.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ii.add(new InsnNode(Opcodes.AALOAD));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$computeQuadsFor", desc, false));
        ii.add(new InsnNode(Opcodes.AASTORE));
        ii.add(new IincInsnNode(2, 1));
        ii.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ii.add(lDone);
        ii.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"[" + dir, "[" + vecArr, Opcodes.INTEGER}, 0, new Object[]{}));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$QUAD_CACHE", "[" + vecArr));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(initM);

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 4. gpucraft: DimensionDiscoveryService.matchesPattern
    //    Bounded ConcurrentHashMap<String, Pattern> cache (max 256 entries).
    // -------------------------------------------------------------------------
    private static byte[] patchGpuCraftRegexCache(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/oalgocraft/gpucraft/passive/DimensionDiscoveryService";
        MethodNode mn = findMethod(cn, "matchesPattern", "(Ljava/lang/String;Ljava/lang/String;)Z");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing DimensionDiscoveryService.matchesPattern");
        if (hasField(cn, "oalgo$PAT_CACHE")) return null;
        if (!apply) return new byte[0];

        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/regex/Pattern".equals(mi.owner)
                    && "compile".equals(mi.name)
                    && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                mi.owner = owner;
                mi.name = "oalgo$compileCached";
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("PRECONDITION: expected 1 Pattern.compile in matchesPattern, got " + replaced);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$PAT_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$compileCached", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", null, null);
        LabelNode lHaveMap = new LabelNode();
        LabelNode lNotFull = new LabelNode();
        LabelNode lHavePat = new LabelNode();
        InsnList il = helper.instructions;
        String chm = "java/util/concurrent/ConcurrentHashMap";
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$PAT_CACHE", "L" + chm + ";"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new TypeInsnNode(Opcodes.NEW, chm));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, chm, "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$PAT_CACHE", "L" + chm + ";"));

        il.add(lHaveMap);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 1, new Object[]{chm}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/regex/Pattern"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHavePat));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNotFull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "clear", "()V", false));

        il.add(lNotFull);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/lang/String", chm, "java/util/regex/Pattern"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chm, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));

        il.add(lHavePat);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", chm}, 1, new Object[]{"java/util/regex/Pattern"}));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 5a. JEI: REIUtils.drawMobNameAndEntity
    //     Replaces .replaceAll(":[^:]*$", "") with zero-regex lastIndexOf(':').
    // -------------------------------------------------------------------------
    private static byte[] patchJeiReiUtilsStripColon(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "com/christofmeg/justenoughbreeding/rei/REIUtils";
        if (hasMethod(cn, "oalgo$stripTrailingColon")) return null;

        MethodNode target = null;
        AbstractInsnNode ldcPat = null, ldcEmpty = null, callRepl = null;
        for (MethodNode mn : cn.methods) {
            if (!"drawMobNameAndEntity".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode l1 && ":[^:]*$".equals(l1.cst)) {
                    AbstractInsnNode n2 = nextReal(l1);
                    AbstractInsnNode n3 = nextReal(n2);
                    if (n2 instanceof LdcInsnNode l2 && "".equals(l2.cst)
                            && n3 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/String".equals(mi.owner) && "replaceAll".equals(mi.name)) {
                        target = mn;
                        ldcPat = l1;
                        ldcEmpty = n2;
                        callRepl = n3;
                        break;
                    }
                }
            }
            if (target != null) break;
        }
        if (target == null) {
            throw new IllegalStateException("PRECONDITION: missing replaceAll(\":[^:]*$\", \"\") in REIUtils.drawMobNameAndEntity");
        }
        if (!apply) return new byte[0];

        target.instructions.remove(ldcPat);
        target.instructions.remove(ldcEmpty);
        target.instructions.set(callRepl, new MethodInsnNode(
            Opcodes.INVOKESTATIC, owner, "oalgo$stripTrailingColon", "(Ljava/lang/String;)Ljava/lang/String;", false));

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$stripTrailingColon", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode lRetOrig = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, ':'));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "lastIndexOf", "(I)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRetOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetOrig);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 5b. JEI: Lucene BooleanScorerSupplier.computeCost()
    //     Replaces Stream.concat(MUST, FILTER).mapToLong(cost).min() with zero-stream loop.
    // -------------------------------------------------------------------------
    private static byte[] patchJeiLuceneComputeCost(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "mezz/jei/modshade/org/apache/lucene/search/BooleanScorerSupplier";
        String scorerSup = "mezz/jei/modshade/org/apache/lucene/search/ScorerSupplier";
        if (hasMethod(cn, "oalgo$minCost")) return null;
        MethodNode mn = findMethod(cn, "computeCost", "()J");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing BooleanScorerSupplier.computeCost");

        // Locate exact sequence:
        //   aload 0; getfield subs; getstatic MUST; invokeinterface Map.get; checkcast Collection; invokeinterface stream;
        //   aload 0; getfield subs; getstatic FILTER; invokeinterface Map.get; checkcast Collection; invokeinterface stream;
        //   invokestatic Stream.concat; invokedynamic; invokeinterface mapToLong; invokeinterface min; astore 1;
        AbstractInsnNode firstStream = null, secondColEnd = null, concatInsn = null, mapInsn = null, minInsn = null;
        AbstractInsnNode storeOpt = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/stream/Stream".equals(mi.owner) && "concat".equals(mi.name)) {
                concatInsn = mi;
                mapInsn = nextReal(nextReal(mi));
                minInsn = nextReal(mapInsn);
                storeOpt = nextReal(minInsn);
                break;
            }
        }
        if (concatInsn == null || !(storeOpt instanceof VarInsnNode stOpt) || stOpt.var != 1) {
            throw new IllegalStateException("PRECONDITION: unexpected Stream.concat pattern in computeCost");
        }
        // Walk backwards to remove the two .stream() calls cleanly
        List<MethodInsnNode> streams = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != concatInsn; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                streams.add(mi);
            }
        }
        if (streams.size() != 2) {
            throw new IllegalStateException("PRECONDITION: expected 2 Collection.stream() before Stream.concat, got " + streams.size());
        }
        if (!apply) return new byte[0];

        AbstractInsnNode indy = nextReal(concatInsn);
        mn.instructions.remove(streams.get(0));
        mn.instructions.remove(streams.get(1));
        mn.instructions.remove(concatInsn);
        mn.instructions.remove(indy);
        mn.instructions.remove(mapInsn);
        mn.instructions.set(minInsn, new MethodInsnNode(
            Opcodes.INVOKESTATIC, owner, "oalgo$minCost", "(Ljava/util/Collection;Ljava/util/Collection;)Ljava/util/OptionalLong;", false));

        // Add zero-stream oalgo$minCost(Collection, Collection) -> OptionalLong
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$minCost", "(Ljava/util/Collection;Ljava/util/Collection;)Ljava/util/OptionalLong;", null, null);
        LabelNode lLoop1 = new LabelNode();
        LabelNode lLoop1End = new LabelNode();
        LabelNode lLoop1Next = new LabelNode();
        LabelNode lLoop2 = new LabelNode();
        LabelNode lLoop2End = new LabelNode();
        LabelNode lLoop2Next = new LabelNode();
        LabelNode lRetEmpty = new LabelNode();
        InsnList il = helper.instructions;
        // long min = Long.MAX_VALUE; boolean found = false;
        il.add(new LdcInsnNode(Long.MAX_VALUE));
        il.add(new VarInsnNode(Opcodes.LSTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        // loop 1: col a
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lLoop1);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1End));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, scorerSup));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, scorerSup, "cost", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1Next));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, lLoop1));
        il.add(lLoop1Next);
        il.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator", Opcodes.LONG}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new VarInsnNode(Opcodes.LSTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));
        il.add(lLoop1End);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        // loop 2: col b
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lLoop2);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop2End));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, scorerSup));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, scorerSup, "cost", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop2Next));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, lLoop2));
        il.add(lLoop2Next);
        il.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator", Opcodes.LONG}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new VarInsnNode(Opcodes.LSTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));
        il.add(lLoop2End);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetEmpty));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/OptionalLong", "of", "(J)Ljava/util/OptionalLong;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Collection", "java/util/Collection", Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/OptionalLong", "empty", "()Ljava/util/OptionalLong;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 6. VoiceChat: JoinGroupList.updateGroups()
    //    Replaces Stream.filter(!isHidden).collect(Collectors.toMap) with direct loop.
    // -------------------------------------------------------------------------
    private static byte[] patchVoiceChatJoinGroupList(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String owner = "de/maxhenkel/voicechat/gui/group/JoinGroupList";
        String clientGroup = "de/maxhenkel/voicechat/voice/common/ClientGroup";
        String groupEntry = "de/maxhenkel/voicechat/gui/group/JoinGroupEntry$Group";
        if (hasMethod(cn, "oalgo$buildGroupMap")) return null;
        MethodNode mn = findMethod(cn, "updateGroups", "()V");
        if (mn == null) throw new IllegalStateException("PRECONDITION: missing JoinGroupList.updateGroups");

        AbstractInsnNode streamCall = null, collectCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (streamCall == null && n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                streamCall = mi;
            } else if (streamCall != null && n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/stream/Stream".equals(mi.owner) && "collect".equals(mi.name)) {
                collectCall = mi;
                break;
            }
        }
        if (streamCall == null || collectCall == null) {
            throw new IllegalStateException("PRECONDITION: missing stream..collect chain in JoinGroupList.updateGroups");
        }
        if (!apply) return new byte[0];

        // Remove everything from streamCall through collectCall inclusive, replace with oalgo$buildGroupMap(Collection) -> Map
        AbstractInsnNode cur = streamCall;
        while (cur != collectCall) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.set(collectCall, new MethodInsnNode(
            Opcodes.INVOKESTATIC, owner, "oalgo$buildGroupMap", "(Ljava/util/Collection;)Ljava/util/Map;", false));

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$buildGroupMap", "(Ljava/util/Collection;)Ljava/util/Map;", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"java/util/Collection", "java/util/HashMap", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, clientGroup));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, clientGroup, "isHidden", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, clientGroup, "getId", "()Ljava/util/UUID;", false));
        il.add(new TypeInsnNode(Opcodes.NEW, groupEntry));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, groupEntry, "<init>", "(L" + clientGroup + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"java/util/Collection", "java/util/HashMap", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        return writeAndVerify(cr, cn);
    }
}
"""


def _resolve_targets(inputs: list[Path], allowed: tuple[str, ...]) -> list[Path]:
    allowed_set = set(allowed)
    found: dict[str, Path] = {}
    for inp in inputs:
        if inp.is_dir():
            for name in allowed:
                p = inp / name
                if p.is_file():
                    found[name] = p
        elif inp.is_file() and inp.name in allowed_set:
            found[inp.name] = inp
        elif not inp.exists():
            raise FileNotFoundError(f"Input path does not exist: {inp}")
    return [found[name] for name in allowed if name in found]


def _run_targeted(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_mega_render_") as tmpdir:
        src = Path(tmpdir) / "PatchMegaRender.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cp_sep = ";" if sys.platform == "win32" else ":"
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2
        cmd = [java, "-cp", f"{tmpdir}{cp_sep}{asm_cp}", "PatchMegaRender", mode, *[str(j) for j in jars]]
        run = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        sys.stdout.write(run.stdout)
        if run.returncode == 0 and mode == "apply":
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft Slice 6 Render/Perf/UI/Audio/CoreLibs MC 26.4 patcher")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply idempotently and verify")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("inputs", nargs="+", type=Path, help="Mods directory or target JAR file(s)")
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    targeted = _resolve_targets(args.inputs, TARGETED_JARS)
    j25_targets = _resolve_targets(args.inputs, J25_JARS)

    if not targeted and not j25_targets:
        print("No matching Slice 6 JARs found in inputs.")
        return 0

    rc_t = _run_targeted(mode, targeted, args.asm_dir)
    if rc_t == 2:
        return 2

    rc_j = j25_opt_core.run_engine(mode, j25_targets, asm_dir=args.asm_dir) if j25_targets else 0
    if rc_j == 2:
        return 2

    if mode == "check" and (rc_t == 1 or rc_j == 1):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
