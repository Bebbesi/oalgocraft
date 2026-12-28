#!/usr/bin/env python3
"""Mega-Swarm Slice 2 (Heavy Tech, Energy, Space & Automation, MC 26.4 / Java 25):
Deterministic, idempotent --check / --apply OW2 ASM 9.x bytecode fixer & optimizer.

Covers all 20 exclusive Slice 2 tech JARs:
  1.  AdAstra-Suite-26.4.jar
  2.  AlmostReliable-Suite-26.4.jar
  3.  Bronze-Suite-26.4.jar
  4.  CC-Suite-26.4.jar
  5.  Cucumber-Suite-26.4.jar
  6.  Draconic-Suite-26.4.jar
  7.  EnderIO-Suite-26.4.jar
  8.  ExtremeReactors-Suite-26.4.jar
  9.  FluxNetworks-26.4-8.1.0-SNAPSHOT.jar
  10. ImmersiveEngineering-Suite-26.4.jar
  11. McJty-Suite-26.4.jar
  12. Mekanism-Suite-26.4.jar
  13. Mystical-Suite-26.4.jar
  14. oritech-2.0.0-exp18.jar
  15. pneumaticcraft-repressurized-8.2.25+mc26.4.jar
  16. Powah-26.4.0-alpha.jar
  17. productivebees-26.4-13.13.0.jar
  18. Re-Avaritia-neoforge-26.4-1.4.4-release.jar
  19. SuperMartijn642-Suite-26.4.jar
  20. Titanium-Suite-26.4.jar

Passes applied safely in a single rewrite per JAR:
  Pass 1 (Crash Fixes — Nested NeoForge 26.4 Transaction & BlockCapabilityCache):
    - Replace Transaction.openRoot() and ACONST_NULL + Transaction.open(TransactionContext)
      with Transaction.open(Transaction.getCurrentOpenedTransaction()) in non-test,
      non-close/commit production methods across all 20 JARs (fixes nested transfer ISEs).
    - Route unguarded BlockCapabilityCache.getCapability() through synthetic safe helper
      `oalgo$mtechSafeCapGet` returning null on null cache or IllegalStateException.

  Pass 2 (Merged-Suite Config Ownership Bug Fix — Titanium-Suite-26.4.jar):
    - Guard `com/hrznstudio/titanium/module/ModuleController.lambda$onPostInit$2(Class)`:
      in merged Titanium-Suite JAR, `AnnotationUtil.getFilteredAnnotatedClasses` returned
      all 11 `@ConfigFile` classes to all 3 sub-mod containers (`titanium`,
      `functionalstorage`, `industrialforegoing`), causing 33 watched configs, static
      default flip-flop (`UPGRADE_TICK` 4 <-> 8), and `.toml.bak` spam on every boot.
      Filters strictly by package ownership so each mod registers only its own configs.

  Pass 3 (Java 25 Lazy Helpers — zero <clinit> side effects, COMPUTE_MAXS only):
    - Escape-analyzed read-only `Enum.values()` -> lazy `$j25$get$N()` helper (F_SAME1).
    - Constant `Pattern.compile(String)` -> lazy `$j25$pat$N()` helper (F_SAME1).
    - `Math.random()` -> `ThreadLocalRandom.current().nextDouble()`.
    - Local non-escaping `StringBuffer` -> `StringBuilder`.
    - Migrates any legacy eager `$j25$ev$*` / `$oalgo_ev$*` / `$j25$pat$*` fields.

  Pass 4 (Constant Regex Hoisting — Mekanism & Oritech):
    - `EnergyEnterScreen.updateJules`: `str.replaceAll("[\\s_]", "")` -> lazy cached Pattern.
    - `MachineSoundHandler.handle`: `str.split("\\|")` -> lazy cached Pattern.split(str, 0).

  Pass 5 (Cached Reflection / MethodHandle — Re-Avaritia & ProductiveBees):
    - `IrisCompat.isShaderPackEnabled()`: replace per-frame `Class.forName` + 2x `getMethod`
      + 2x `invoke` + 4 array allocs with volatile-cached `MethodHandle.invokeExact`.
    - `DyenamicsCompat.getColor(ItemStack)`: cache `getColor` / `getColorValue` Methods
      with single-entry class cache + shared empty arrays.
    - `EventHandler.canGrowInColony(ServerLevel, BlockPos)`: cache `minecolonies` loaded
      state + `IColonyManager.getInstance()` + `getIColony(Level, BlockPos)` Method.

  Pass 6 (Targeted Hot-Path Stream -> Zero-Alloc Loop & Live Spark Hotspots):
    - Bronze `Sickle.findReplantTargetIfMature` (Stream+3 lambdas+Optional -> loop)
    - ProductiveBees `BottlerBlockEntity.tick` (Stream.filter.toList + .next -> first-match)
    - ProductiveBees `AdvancedBeehiveBlockEntityAbstract.tickBees` (LIVE Spark 176ms/1.90%:
      zero-alloc indexed tick fast-path skipping `new ArrayList(stored)` + `ListIterator`
      when no bee is ready to exit, 99.9% of all hive/nest ticks!)
    - AdAstra `OxygenApiImpl.hasOxygen(ResourceKey)` (LIVE Spark 84ms/0.91%:
      eliminate `Function` lambda + `Boolean` boxing + `Optionull.mapOrDefault`)
    - Titanium `MovementUtils.handleConveyorMovement` (Stream.noneMatch -> indexed loop)
    - Mystical `AugmentHandler.onPlayerUpdate` (Stream.noneMatch -> indexed loop)
    - Re-Avaritia `GapingVoidEntity.tick` (Stream.filter.forEach -> indexed loop)
    - SuperMartijn `PacketToggleMagnet.findCuriosStack` (Stream.map.toSet -> direct loop)
    - IE `BlockMatcher.matches` (Stream.concat.map.reduce -> dual indexed loop)
    - ExtremeReactors `FluidMappingsRegistry.getFrom` (Stream.filter.map.findAny -> loop)
    - Oritech `FluidPipeInterfaceEntity.refreshTargetCaches` (Stream.filter.map.toList -> loop)
    - Oritech `StabilizedEnchanterBlockEntity.updateNearbyCatalysts` (Stream.filter.map.toList -> loop)
    - EnderIO `ConnectionPathProperty` (sum/avg/min/max Int/Long Stream.reduce -> loops)
    - Draconic `TagPart.validBlocks` (Registry.stream().filter.collect -> iterator loop)
    (Plus Draconic `ModularArmorEventHandler.livingTick` LIVE Spark 48ms/0.52%:
      `EquipmentSlot.values()` cached lazily by Pass 3!)

Safety invariants:
  - Always `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` (never `COMPUTE_FRAMES`).
  - Explicit exact StackMapTable FrameNodes on every injected branch / synthetic helper.
  - Skips @Mixin, interfaces, annotations, module-info, META-INF/versions/, tests.
  - Enforces classfile major version <= 69 (Java 25).
  - Verifies every modified class with CheckClassAdapter + Analyzer<BasicVerifier>.
  - Atomic JAR rewrite stripping signatures and preserving ZIP_STORED (incl. jarjar).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JARS = (
    "AdAstra-Suite-26.4.jar",
    "AlmostReliable-Suite-26.4.jar",
    "Bronze-Suite-26.4.jar",
    "CC-Suite-26.4.jar",
    "Cucumber-Suite-26.4.jar",
    "Draconic-Suite-26.4.jar",
    "EnderIO-Suite-26.4.jar",
    "ExtremeReactors-Suite-26.4.jar",
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
    "ImmersiveEngineering-Suite-26.4.jar",
    "McJty-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "Mystical-Suite-26.4.jar",
    "oritech-2.0.0-exp18.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
    "Powah-26.4.0-alpha.jar",
    "productivebees-26.4-13.13.0.jar",
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
    "SuperMartijn642-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.function.Function;
import java.util.zip.*;

public final class PatchMegaTech264 implements Opcodes {
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String TX_OPEN_ROOT_DESC = "()L" + TX + ";";
    private static final String TX_OPEN_DESC = "(L" + TX_CTX + ";)L" + TX + ";";
    private static final String TX_GET_CUR_DESC = "()L" + TX_CTX + ";";

    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String BCC_GET_DESC = "()Ljava/lang/Object;";
    private static final String SAFE_CAP_NAME = "oalgo$mtechSafeCapGet";
    private static final String SAFE_CAP_DESC = "(L" + BCC + ";)Ljava/lang/Object;";
    private static final String ISE = "java/lang/IllegalStateException";

    static final class Stats {
        int classesScanned;
        int classesPatched;
        int txRoot;
        int txNull;
        int bccGuard;
        int cfgFilter;
        int legacyMigrated;
        int enumCached;
        int patHoisted;
        int mathRand;
        int sbConv;
        int regexHoist;
        int reflCache;
        int streamLoop;
        int verifierRejected;

        int totalChanges() {
            return txRoot + txNull + bccGuard + cfgFilter + legacyMigrated
                    + enumCached + patHoisted + mathRand + sbConv
                    + regexHoist + reflCache + streamLoop;
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchMegaTech264 <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            Stats st = new Stats();
            boolean changed = processJarFile(jarPath, apply, st);
            if (changed) anyPending = true;
            System.out.printf(
                "JAR=%s mode=%s changed=%s scanned=%d patched=%d txR=%d txN=%d bcc=%d cfg=%d mig=%d enum=%d pat=%d rand=%d sb=%d rx=%d rfl=%d str=%d rej=%d%n",
                jarPath.getFileName(), args[0], changed,
                st.classesScanned, st.classesPatched,
                st.txRoot, st.txNull, st.bccGuard, st.cfgFilter,
                st.legacyMigrated, st.enumCached, st.patHoisted, st.mathRand, st.sbConv,
                st.regexHoist, st.reflCache, st.streamLoop, st.verifierRejected
            );
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJarFile(Path jarPath, boolean apply, Stats st) throws Exception {
        byte[] origBytes = Files.readAllBytes(jarPath);
        byte[] outBytes = processJarBytes(origBytes, apply, st);
        if (outBytes == null) return false;
        if (apply) {
            Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".mtech.tmp");
            Files.write(tmp, outBytes);
            try (ZipFile zf = new ZipFile(tmp.toFile())) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    try (InputStream is = zf.getInputStream(ze)) {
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
        }
        return true;
    }

    private static byte[] processJarBytes(byte[] jarBytes, boolean apply, Stats st) throws Exception {
        Set<String> jarClasses = new HashSet<>();
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                byte[] data = zis.readAllBytes();
                entries.add(ze);
                entryData.put(name, data);
                if (name.endsWith(".class") && !name.equals("module-info.class")) {
                    jarClasses.add(name.substring(0, name.length() - 6));
                }
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);
            if (name.endsWith(".class") && !name.equals("module-info.class") && !name.startsWith("META-INF/versions/")) {
                st.classesScanned++;
                byte[] patched = transformClass(data, jarClasses, st);
                if (patched != null) {
                    anyChanged = true;
                    st.classesPatched++;
                    if (apply) {
                        replacements.put(name, patched);
                    }
                }
            } else if (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar")) {
                byte[] nested = processJarBytes(data, apply, st);
                if (nested != null) {
                    anyChanged = true;
                    if (apply) {
                        replacements.put(name, nested);
                    }
                }
            }
        }

        if (!anyChanged) return null;
        if (!apply) return new byte[0];

        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignatureEntry(name)) continue;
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
                if (!orig.isDirectory()) {
                    zos.write(data);
                }
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean isMixinClass(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        return false;
    }

    private static boolean isExcludedTestClass(String name) {
        String l = name.toLowerCase(Locale.ROOT);
        return l.contains("/testplots/") || l.contains("/testworld/")
                || l.contains("/gametest/") || l.contains("/test/");
    }

    private static boolean isExcludedTxMethod(String methodName) {
        String l = methodName.toLowerCase(Locale.ROOT);
        return l.contains("fromcommit") || l.equals("onclose") || l.equals("onrootcommit")
                || l.equals("close") || l.equals("commit") || l.equals("revert") || l.equals("abort");
    }

    private static boolean isInTryCatch(MethodNode mn, AbstractInsnNode target) {
        if (mn.tryCatchBlocks == null || mn.tryCatchBlocks.isEmpty()) return false;
        int idx = mn.instructions.indexOf(target);
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (tcb.type == null || ISE.equals(tcb.type)
                    || "java/lang/Exception".equals(tcb.type)
                    || "java/lang/RuntimeException".equals(tcb.type)
                    || "java/lang/Throwable".equals(tcb.type)) {
                int s = mn.instructions.indexOf(tcb.start);
                int e = mn.instructions.indexOf(tcb.end);
                if (idx >= s && idx < e) return true;
            }
        }
        return false;
    }

    private static boolean hasJumpBetween(AbstractInsnNode from, AbstractInsnNode to) {
        AbstractInsnNode cur = from.getNext();
        while (cur != null && cur != to) {
            if (cur instanceof LabelNode) return true;
            cur = cur.getNext();
        }
        return false;
    }

    private static boolean isLegacyFieldName(String name) {
        return name.startsWith("$j25$ev$") || name.startsWith("$oalgo_ev$")
                || name.startsWith("$j25$pat$") || name.startsWith("$oalgo_pat$")
                || name.startsWith("$j25$p$");
    }

    private static boolean isSafeEnumOwner(String enumOwner, String currentOwner, Set<String> jarClasses) {
        if (enumOwner.equals(currentOwner)) return true;
        if (enumOwner.contains("/client/") || enumOwner.startsWith("net/minecraft/client/")) return false;
        if (enumOwner.endsWith("$Entries") || enumOwner.contains("kotlin/enums/")) return false;
        if (jarClasses.contains(enumOwner)) return true;
        return enumOwner.startsWith("java/") || enumOwner.startsWith("net/minecraft/") || enumOwner.startsWith("net/neoforged/");
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    private static byte[] transformClass(byte[] classBytes, Set<String> jarClasses, Stats st) {
        ClassReader cr;
        try {
            cr = new ClassReader(classBytes);
        } catch (Throwable t) {
            return null;
        }
        ClassNode cn = new ClassNode(ASM9);
        try {
            cr.accept(cn, 0);
        } catch (Throwable t) {
            return null;
        }

        if ((cn.access & (ACC_INTERFACE | ACC_ANNOTATION | ACC_MODULE)) != 0) return null;
        if ((cn.version & 0xFFFF) > 69) return null;
        if (isMixinClass(cn)) return null;
        if (cn.name.endsWith("/GunRefitScreen")) return null;

        boolean modified = false;
        boolean emitFrames = (cn.version & 0xFFFF) >= V1_6;
        boolean needSafeCap = false;

        int locTxR = 0, locTxN = 0, locBcc = 0, locCfg = 0, locMig = 0;
        int locEnum = 0, locPat = 0, locRand = 0, locSb = 0;
        int locRx = 0, locRfl = 0, locStr = 0;

        // Track existing lazy helpers & fields for Pass 3
        Set<String> existingFieldNames = new HashSet<>();
        Set<String> existingMethodNames = new HashSet<>();
        Map<String, String> existingLazyEnumHelpers = new HashMap<>();
        Map<String, String> existingLazyPatHelpers = new HashMap<>();
        for (FieldNode fn : cn.fields) existingFieldNames.add(fn.name);
        for (MethodNode mn : cn.methods) {
            existingMethodNames.add(mn.name);
            if (mn.name.startsWith("$j25$get$") && mn.desc.startsWith("()[L") && mn.desc.endsWith(";")) {
                existingLazyEnumHelpers.put(mn.desc.substring(4, mn.desc.length() - 1), mn.name);
            } else if (mn.name.startsWith("$j25$pat$") && "()Ljava/util/regex/Pattern;".equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                        existingLazyPatHelpers.put(s, mn.name);
                        break;
                    }
                }
            }
        }

        // Legacy <clinit> migration
        Map<String, String> legacyEnumFields = new LinkedHashMap<>();
        Map<String, String> legacyPatFields = new LinkedHashMap<>();
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) { clinit = mn; break; }
        }
        if (clinit != null) {
            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == PUTSTATIC && insn instanceof FieldInsnNode put
                        && put.owner.equals(cn.name) && isLegacyFieldName(put.name)) {
                    AbstractInsnNode prev = prevReal(put);
                    if (prev instanceof MethodInsnNode call && call.getOpcode() == INVOKESTATIC) {
                        if ("values".equals(call.name) && call.desc.equals("()[L" + call.owner + ";")) {
                            legacyEnumFields.put(put.name, call.owner);
                            toRemove.add(call);
                            toRemove.add(put);
                        } else if ("java/util/regex/Pattern".equals(call.owner)
                                && "compile".equals(call.name)
                                && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(call.desc)) {
                            AbstractInsnNode prev2 = prevReal(call);
                            if (prev2 instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                legacyPatFields.put(put.name, regex);
                                toRemove.add(ldc);
                                toRemove.add(call);
                                toRemove.add(put);
                            }
                        }
                    }
                }
            }
            if (!toRemove.isEmpty()) {
                for (AbstractInsnNode rem : toRemove) clinit.instructions.remove(rem);
                Set<String> migrated = new HashSet<>();
                migrated.addAll(legacyEnumFields.keySet());
                migrated.addAll(legacyPatFields.keySet());
                cn.fields.removeIf(fn -> migrated.contains(fn.name));
                existingFieldNames.removeAll(migrated);
                modified = true;
                locMig += migrated.size();
            }
        }

        Map<String, String> newEnumHelpers = new LinkedHashMap<>();
        Map<String, String> newPatHelpers = new LinkedHashMap<>();

        Function<String, String> getOrCreateEnumHelper = (enumOwner) -> {
            String h = existingLazyEnumHelpers.get(enumOwner);
            if (h != null) return h;
            h = newEnumHelpers.get(enumOwner);
            if (h != null) return h;
            int idx = 0;
            while (existingMethodNames.contains("$j25$get$" + idx) || existingFieldNames.contains("$j25$laz$ev$" + idx)) idx++;
            String name = "$j25$get$" + idx;
            existingMethodNames.add(name);
            existingFieldNames.add("$j25$laz$ev$" + idx);
            newEnumHelpers.put(enumOwner, name);
            return name;
        };

        Function<String, String> getOrCreatePatHelper = (regex) -> {
            String h = existingLazyPatHelpers.get(regex);
            if (h != null) return h;
            h = newPatHelpers.get(regex);
            if (h != null) return h;
            int idx = 0;
            while (existingMethodNames.contains("$j25$pat$" + idx) || existingFieldNames.contains("$j25$laz$pat$" + idx)) idx++;
            String name = "$j25$pat$" + idx;
            existingMethodNames.add(name);
            existingFieldNames.add("$j25$laz$pat$" + idx);
            newPatHelpers.put(regex, name);
            return name;
        };

        // Pass 2: Titanium merged-suite config ownership filter
        if ("com/hrznstudio/titanium/module/ModuleController".equals(cn.name)) {
            if (patchTitaniumModuleControllerConfig(cn, emitFrames)) {
                modified = true;
                locCfg++;
            }
        }

        // Pass 5: Targeted reflection -> cached MethodHandle / Method
        if ("committee/nova/mods/avaritia/client/compat/IrisCompat".equals(cn.name)) {
            if (patchAvaritiaIrisCompat(cn, emitFrames)) {
                modified = true;
                locRfl++;
            }
        } else if ("cy/jdkdigital/productivebees/compat/dyenamics/DyenamicsCompat".equals(cn.name)) {
            if (patchBeesDyenamicsCompat(cn, emitFrames)) {
                modified = true;
                locRfl++;
            }
        } else if ("cy/jdkdigital/productivebees/event/EventHandler".equals(cn.name)) {
            if (patchBeesCanGrowInColony(cn, emitFrames)) {
                modified = true;
                locRfl++;
            }
        }

        // Pass 6: Targeted hot-path Stream -> zero-alloc loop
        int sLoop = applyTargetedStreamLoops(cn, emitFrames);
        if (sLoop > 0) {
            modified = true;
            locStr += sLoop;
        }

        // Pass 4: Targeted constant String.replaceAll / String.split -> lazy Pattern
        if ("giselle/jei_mekanism_multiblocks/client/gui/EnergyEnterScreen".equals(cn.name)) {
            if (patchReplaceAllLiteral(cn, "updateJules", "[\\s_]", "", getOrCreatePatHelper)) {
                modified = true;
                locRx++;
            }
        } else if ("rearth/oritech/util/MachineSoundHandler".equals(cn.name)) {
            if (patchSplitLiteral(cn, "handle", "\\|", getOrCreatePatHelper)) {
                modified = true;
                locRx++;
            }
        }

        // Pass 1 + Pass 3 across all methods
        boolean checkTx = !isExcludedTestClass(cn.name);
        for (MethodNode mn : new ArrayList<>(cn.methods)) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            if (mn.name.startsWith("$j25$") || mn.name.startsWith("oalgo$mtech")) continue;

            // Rewrite legacy migrated GETSTATIC sites
            if (!legacyEnumFields.isEmpty() || !legacyPatFields.isEmpty()) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn.getOpcode() == GETSTATIC && insn instanceof FieldInsnNode get && get.owner.equals(cn.name)) {
                        if (legacyEnumFields.containsKey(get.name)) {
                            String eo = legacyEnumFields.get(get.name);
                            String helper = getOrCreateEnumHelper.apply(eo);
                            mn.instructions.set(get, new MethodInsnNode(INVOKESTATIC, cn.name, helper, "()[L" + eo + ";", false));
                            modified = true;
                        } else if (legacyPatFields.containsKey(get.name)) {
                            String regex = legacyPatFields.get(get.name);
                            String helper = getOrCreatePatHelper.apply(regex);
                            mn.instructions.set(get, new MethodInsnNode(INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                            modified = true;
                        }
                    }
                    insn = next;
                }
            }

            if ("<clinit>".equals(mn.name)) continue;

            boolean allowTx = checkTx && !isExcludedTxMethod(mn.name);
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi) {
                    // Pass 1A: Transaction.openRoot()
                    if (allowTx && mi.getOpcode() == INVOKESTATIC
                            && TX.equals(mi.owner) && "openRoot".equals(mi.name)
                            && TX_OPEN_ROOT_DESC.equals(mi.desc)) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(
                                INVOKESTATIC, TX, "getCurrentOpenedTransaction", TX_GET_CUR_DESC, false));
                        mi.name = "open";
                        mi.desc = TX_OPEN_DESC;
                        modified = true;
                        locTxR++;
                    }
                    // Pass 1B: ACONST_NULL + Transaction.open(TransactionContext)
                    else if (allowTx && mi.getOpcode() == INVOKESTATIC
                            && TX.equals(mi.owner) && "open".equals(mi.name)
                            && TX_OPEN_DESC.equals(mi.desc)) {
                        AbstractInsnNode prev = prevReal(mi);
                        if (prev != null && prev.getOpcode() == ACONST_NULL && !hasJumpBetween(prev, mi)) {
                            mn.instructions.set(prev, new MethodInsnNode(
                                    INVOKESTATIC, TX, "getCurrentOpenedTransaction", TX_GET_CUR_DESC, false));
                            modified = true;
                            locTxN++;
                        }
                    }
                    // Pass 1C: Unguarded BlockCapabilityCache.getCapability()
                    else if (checkTx && mi.getOpcode() == INVOKEVIRTUAL
                            && BCC.equals(mi.owner) && "getCapability".equals(mi.name)
                            && BCC_GET_DESC.equals(mi.desc)
                            && !isInTryCatch(mn, mi)) {
                        mn.instructions.set(mi, new MethodInsnNode(
                                INVOKESTATIC, cn.name, SAFE_CAP_NAME, SAFE_CAP_DESC, false));
                        needSafeCap = true;
                        modified = true;
                        locBcc++;
                    }
                    // Pass 3A: Escape-analyzed read-only Enum.values()
                    else if (mi.getOpcode() == INVOKESTATIC
                            && "values".equals(mi.name)
                            && mi.desc.equals("()[L" + mi.owner + ";")
                            && isSafeEnumOwner(mi.owner, cn.name, jarClasses)
                            && isReadOnlyEnumArrayUse(mn, mi)) {
                        String helper = getOrCreateEnumHelper.apply(mi.owner);
                        mn.instructions.set(mi, new MethodInsnNode(
                                INVOKESTATIC, cn.name, helper, mi.desc, false));
                        modified = true;
                        locEnum++;
                    }
                    // Pass 3B: Constant Pattern.compile(String)
                    else if (mi.getOpcode() == INVOKESTATIC
                            && "java/util/regex/Pattern".equals(mi.owner)
                            && "compile".equals(mi.name)
                            && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                        AbstractInsnNode prev = mi.getPrevious();
                        if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                            String helper = getOrCreatePatHelper.apply(regex);
                            mn.instructions.remove(ldc);
                            mn.instructions.set(mi, new MethodInsnNode(
                                    INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                            modified = true;
                            locPat++;
                        }
                    }
                    // Pass 3C: Math.random() -> ThreadLocalRandom.current().nextDouble()
                    else if (mi.getOpcode() == INVOKESTATIC
                            && "java/lang/Math".equals(mi.owner)
                            && "random".equals(mi.name)
                            && "()D".equals(mi.desc)) {
                        InsnList repl = new InsnList();
                        repl.add(new MethodInsnNode(INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom",
                                "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                        repl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom",
                                "nextDouble", "()D", false));
                        mn.instructions.insertBefore(mi, repl);
                        mn.instructions.remove(mi);
                        modified = true;
                        locRand++;
                    }
                }
                insn = next;
            }

            // Pass 3D: Local non-escaping StringBuffer -> StringBuilder
            int sbConv = tryConvertLocalStringBuffer(mn);
            if (sbConv > 0) {
                modified = true;
                locSb += sbConv;
            }
        }

        if (!modified) return null;

        if (needSafeCap && !hasMethod(cn, SAFE_CAP_NAME, SAFE_CAP_DESC)) {
            emitSafeCapHelper(cn, emitFrames);
        }

        // Emit new lazy enum helpers
        for (Map.Entry<String, String> e : newEnumHelpers.entrySet()) {
            String eo = e.getKey();
            String helperName = e.getValue();
            String idxStr = helperName.substring("$j25$get$".length());
            String fieldName = "$j25$laz$ev$" + idxStr;
            String arrDesc = "[L" + eo + ";";
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, fieldName, arrDesc, null, null));
            MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, "()" + arrDesc, null, null);
            LabelNode lRet = new LabelNode();
            helper.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, arrDesc));
            helper.instructions.add(new InsnNode(DUP));
            helper.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            helper.instructions.add(new InsnNode(POP));
            helper.instructions.add(new MethodInsnNode(INVOKESTATIC, eo, "values", "()" + arrDesc, false));
            helper.instructions.add(new InsnNode(DUP));
            helper.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, arrDesc));
            helper.instructions.add(lRet);
            if (emitFrames) helper.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{arrDesc}));
            helper.instructions.add(new InsnNode(ARETURN));
            helper.maxStack = 2;
            helper.maxLocals = 0;
            cn.methods.add(helper);
        }

        // Emit new lazy pattern helpers
        for (Map.Entry<String, String> e : newPatHelpers.entrySet()) {
            String regex = e.getKey();
            String helperName = e.getValue();
            String idxStr = helperName.substring("$j25$pat$".length());
            String fieldName = "$j25$laz$pat$" + idxStr;
            String patDesc = "Ljava/util/regex/Pattern;";
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, fieldName, patDesc, null, null));
            MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, "()" + patDesc, null, null);
            LabelNode lRet = new LabelNode();
            helper.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, patDesc));
            helper.instructions.add(new InsnNode(DUP));
            helper.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            helper.instructions.add(new InsnNode(POP));
            helper.instructions.add(new LdcInsnNode(regex));
            helper.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/regex/Pattern", "compile",
                    "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
            helper.instructions.add(new InsnNode(DUP));
            helper.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, patDesc));
            helper.instructions.add(lRet);
            if (emitFrames) helper.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/util/regex/Pattern"}));
            helper.instructions.add(new InsnNode(ARETURN));
            helper.maxStack = 2;
            helper.maxLocals = 0;
            cn.methods.add(helper);
        }

        // Strictly COMPUTE_MAXS (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        try {
            ClassNode checkNode = new ClassNode(ASM9);
            new ClassReader(outBytes).accept(new CheckClassAdapter(checkNode, false), 0);
            Set<String> seenFields = new HashSet<>();
            for (FieldNode fn : checkNode.fields) {
                if (!seenFields.add(fn.name + ":" + fn.desc)) {
                    throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc);
                }
            }
            Set<String> seenMethods = new HashSet<>();
            for (MethodNode mn : checkNode.methods) {
                if (!seenMethods.add(mn.name + mn.desc)) {
                    throw new IllegalStateException("Duplicate method " + mn.name + mn.desc);
                }
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : checkNode.methods) {
                if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
                if (mn.instructions != null && mn.instructions.size() > 0) {
                    analyzer.analyze(checkNode.name, mn);
                }
            }
        } catch (Throwable t) {
            System.err.println("VERIFY_REJECT " + cn.name + ": " + t.getMessage());
            st.verifierRejected++;
            return null;
        }

        st.txRoot += locTxR;
        st.txNull += locTxN;
        st.bccGuard += locBcc;
        st.cfgFilter += locCfg;
        st.legacyMigrated += locMig;
        st.enumCached += locEnum;
        st.patHoisted += locPat;
        st.mathRand += locRand;
        st.sbConv += locSb;
        st.regexHoist += locRx;
        st.reflCache += locRfl;
        st.streamLoop += locStr;
        return outBytes;
    }

    private static void emitSafeCapHelper(ClassNode cn, boolean emitFrames) {
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, SAFE_CAP_NAME, SAFE_CAP_DESC, null, null);
        LabelNode tryStart = new LabelNode(), tryEnd = new LabelNode(), catchStart = new LabelNode(), notNull = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, ISE));
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, notNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        il.add(notNull);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", BCC_GET_DESC, false));
        il.add(tryEnd);
        il.add(new InsnNode(ARETURN));
        il.add(catchStart);
        if (emitFrames) il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{ISE}));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(helper);
    }

    // -------------------------------------------------------------------------
    // Pass 2: Titanium-Suite ModuleController merged-suite config ownership fix
    // -------------------------------------------------------------------------
    private static boolean patchTitaniumModuleControllerConfig(ClassNode cn, boolean emitFrames) {
        String helperName = "oalgo$mtechOwnsConfig";
        String helperDesc = "(Ljava/lang/Class;Ljava/lang/String;)Z";
        if (hasMethod(cn, helperName, helperDesc)) return false;
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("lambda$onPostInit$2".equals(mn.name) && "(Ljava/lang/Class;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) return false;

        // Helper: returns true if cls belongs to modid (or unknown external package)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lCheckIF = new LabelNode(), lCheckTi = new LabelNode(), lAllow = new LabelNode(), lDeny = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 2)); // local 2 = name

        // if (name.startsWith("com.buuz135.functionalstorage.")) return "functionalstorage".equals(modid);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode("com.buuz135.functionalstorage."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckIF));
        il.add(new LdcInsnNode("functionalstorage"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(IRETURN));

        // if (name.startsWith("com.buuz135.industrial.")) return "industrialforegoing".equals(modid);
        il.add(lCheckIF);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode("com.buuz135.industrial."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckTi));
        il.add(new LdcInsnNode("industrialforegoing"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(IRETURN));

        // if (name.startsWith("com.hrznstudio.titanium.")) return "titanium".equals(modid);
        il.add(lCheckTi);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode("com.hrznstudio.titanium."));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lAllow));
        il.add(new LdcInsnNode("titanium"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(IRETURN));

        il.add(lAllow);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        // Insert guard at top of lambda$onPostInit$2(Class cls)
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, cn.name, "modid", "Ljava/lang/String;"));
        guard.add(new MethodInsnNode(INVOKESTATIC, cn.name, helperName, helperDesc, false));
        guard.add(new JumpInsnNode(IFNE, lCont));
        guard.add(new InsnNode(RETURN));
        guard.add(lCont);
        if (emitFrames) guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        target.instructions.insert(guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // Pass 4: Constant regex hoisting for String.replaceAll / String.split
    // -------------------------------------------------------------------------
    private static boolean patchReplaceAllLiteral(ClassNode cn, String methodName, String regex, String repl,
                                                  Function<String, String> getPat) {
        for (MethodNode mn : cn.methods) {
            if (!methodName.equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && "java/lang/String".equals(mi.owner)
                        && "replaceAll".equals(mi.name)
                        && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                    AbstractInsnNode p2 = prevReal(mi);
                    AbstractInsnNode p1 = p2 != null ? prevReal(p2) : null;
                    if (p1 instanceof LdcInsnNode l1 && regex.equals(l1.cst)
                            && p2 instanceof LdcInsnNode l2 && repl.equals(l2.cst)) {
                        String helper = getPat.apply(regex);
                        // Stack before l1: [..., str]
                        // Replace l1, l2, replaceAll with: [..., str] -> pat.matcher(str).replaceAll(repl)
                        // Note: insert before l1? We need pat UNDER str -> swap!
                        InsnList il = new InsnList();
                        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                        il.add(new InsnNode(SWAP));
                        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher",
                                "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
                        il.add(new LdcInsnNode(repl));
                        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll",
                                "(Ljava/lang/String;)Ljava/lang/String;", false));
                        mn.instructions.insertBefore(l1, il);
                        mn.instructions.remove(l1);
                        mn.instructions.remove(l2);
                        mn.instructions.remove(mi);
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean patchSplitLiteral(ClassNode cn, String methodName, String regex,
                                             Function<String, String> getPat) {
        for (MethodNode mn : cn.methods) {
            if (!methodName.equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && "java/lang/String".equals(mi.owner)
                        && "split".equals(mi.name)
                        && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)) {
                    AbstractInsnNode p1 = prevReal(mi);
                    if (p1 instanceof LdcInsnNode l1 && regex.equals(l1.cst)) {
                        String helper = getPat.apply(regex);
                        // Stack before l1: [..., str] -> pat.split(str, 0)
                        InsnList il = new InsnList();
                        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, helper, "()Ljava/util/regex/Pattern;", false));
                        il.add(new InsnNode(SWAP));
                        il.add(new InsnNode(ICONST_0));
                        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/regex/Pattern", "split",
                                "(Ljava/lang/CharSequence;I)[Ljava/lang/String;", false));
                        mn.instructions.insertBefore(l1, il);
                        mn.instructions.remove(l1);
                        mn.instructions.remove(mi);
                        return true;
                    }
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Pass 5: Reflection -> cached MethodHandle / Method
    // -------------------------------------------------------------------------
    private static boolean patchAvaritiaIrisCompat(ClassNode cn, boolean emitFrames) {
        if (hasField(cn, "oalgo$mtechIrisInit", "Z")) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("isShaderPackEnabled".equals(m.name) && "()Z".equals(m.desc)) { mn = m; break; }
        }
        if (mn == null) return false;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$mtechIrisInit", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$mtechIrisApi", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$mtechIrisMH", "Ljava/lang/invoke/MethodHandle;", null, null));

        // Init helper: synchronized + DCL so racing threads never clobber valid handles
        MethodNode init = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC, "oalgo$mtechInitIris", "()V", null, null);
        LabelNode lNeedInit = new LabelNode(), tStart = new LabelNode(), tEnd = new LabelNode(), tCatch = new LabelNode(), tDone = new LabelNode();
        init.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tCatch, "java/lang/Throwable"));
        InsnList ii = init.instructions;
        ii.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechIrisInit", "Z"));
        ii.add(new JumpInsnNode(IFEQ, lNeedInit));
        ii.add(new InsnNode(RETURN));
        ii.add(lNeedInit);
        if (emitFrames) ii.add(new FrameNode(F_SAME, 0, null, 0, null));
        ii.add(tStart);
        ii.add(new LdcInsnNode("net.irisshaders.iris.api.v0.IrisApi"));
        ii.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        ii.add(new VarInsnNode(ASTORE, 0)); // cls
        ii.add(new VarInsnNode(ALOAD, 0));
        ii.add(new LdcInsnNode("getInstance"));
        ii.add(new InsnNode(ICONST_0));
        ii.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ii.add(new InsnNode(ACONST_NULL));
        ii.add(new InsnNode(ICONST_0));
        ii.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechIrisApi", "Ljava/lang/Object;"));
        ii.add(new VarInsnNode(ALOAD, 0));
        ii.add(new LdcInsnNode("isShaderPackInUse"));
        ii.add(new InsnNode(ICONST_0));
        ii.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ii.add(new VarInsnNode(ASTORE, 1)); // Method
        ii.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup",
                "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
        ii.add(new VarInsnNode(ALOAD, 1));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect",
                "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
        ii.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
        ii.add(new LdcInsnNode(Type.getType("Ljava/lang/Object;")));
        ii.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodType", "methodType",
                "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType",
                "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechIrisMH", "Ljava/lang/invoke/MethodHandle;"));
        ii.add(tEnd);
        ii.add(new JumpInsnNode(GOTO, tDone));
        ii.add(tCatch);
        if (emitFrames) ii.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        ii.add(new InsnNode(POP));
        ii.add(new InsnNode(ACONST_NULL));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechIrisMH", "Ljava/lang/invoke/MethodHandle;"));
        ii.add(tDone);
        if (emitFrames) ii.add(new FrameNode(F_SAME, 0, null, 0, null));
        ii.add(new InsnNode(ICONST_1));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechIrisInit", "Z"));
        ii.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // Replace isShaderPackEnabled() body with zero-alloc cached MethodHandle call
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lReady = new LabelNode(), lRetFalse = new LabelNode(), tryS = new LabelNode(), tryE = new LabelNode(), cS = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryS, tryE, cS, "java/lang/Throwable"));
        InsnList ml = mn.instructions;
        ml.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechIrisInit", "Z"));
        ml.add(new JumpInsnNode(IFNE, lReady));
        ml.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mtechInitIris", "()V", false));
        ml.add(lReady);
        if (emitFrames) ml.add(new FrameNode(F_SAME, 0, null, 0, null));
        ml.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechIrisMH", "Ljava/lang/invoke/MethodHandle;"));
        ml.add(new VarInsnNode(ASTORE, 0));
        ml.add(new VarInsnNode(ALOAD, 0));
        ml.add(new JumpInsnNode(IFNULL, lRetFalse));
        ml.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechIrisApi", "Ljava/lang/Object;"));
        ml.add(new VarInsnNode(ASTORE, 1));
        ml.add(new VarInsnNode(ALOAD, 1));
        ml.add(new JumpInsnNode(IFNULL, lRetFalse));
        ml.add(tryS);
        ml.add(new VarInsnNode(ALOAD, 0));
        ml.add(new VarInsnNode(ALOAD, 1));
        ml.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact",
                "(Ljava/lang/Object;)Z", false));
        ml.add(tryE);
        ml.add(new InsnNode(IRETURN));
        ml.add(cS);
        if (emitFrames) ml.add(new FrameNode(F_FULL, 2,
                new Object[]{"java/lang/invoke/MethodHandle", "java/lang/Object"},
                1, new Object[]{"java/lang/Throwable"}));
        ml.add(new InsnNode(POP));
        ml.add(lRetFalse);
        if (emitFrames) ml.add(new FrameNode(F_CHOP, 2, null, 0, null));
        ml.add(new InsnNode(ICONST_0));
        ml.add(new InsnNode(IRETURN));
        return true;
    }

    private static boolean patchBeesDyenamicsCompat(ClassNode cn, boolean emitFrames) {
        if (hasField(cn, "oalgo$mtechEmptyArgs", "[Ljava/lang/Object;")) return false;
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("getColor".equals(m.name) && "(Lnet/minecraft/world/item/ItemStack;)I".equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) return false;

        // Replace `cls.getMethod("getDyeColor", new Class[0]).invoke(item, new Object[0])`
        // and `obj.getClass().getMethod("getColorValue", new Class[0]).invoke(obj, new Object[0])`
        // via atomic single-reference volatile Object[]{Class, Method} caches + shared EMPTY arrays.
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$mtechEmptyCls", "[Ljava/lang/Class;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$mtechEmptyArgs", "[Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$mtechItemCache", "[Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$mtechColorCache", "[Ljava/lang/Object;", null, null));

        // Add lazy init inside <clinit>
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) { clinit = m; break; }
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
        }
        InsnList ci = new InsnList();
        ci.add(new InsnNode(ICONST_0));
        ci.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        ci.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechEmptyCls", "[Ljava/lang/Class;"));
        ci.add(new InsnNode(ICONST_0));
        ci.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        ci.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechEmptyArgs", "[Ljava/lang/Object;"));
        clinit.instructions.insert(ci);

        // Emit lock-free atomic cached reflective lookup helper: oalgo$mtechInvokeNoArg(Object target, boolean isItem) -> Object
        MethodNode inv = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$mtechInvokeNoArg", "(Ljava/lang/Object;Z)Ljava/lang/Object;", null, new String[]{"java/lang/ReflectiveOperationException"});
        LabelNode lColor = new LabelNode(), lMissItem = new LabelNode(), lMissColor = new LabelNode(), lHave = new LabelNode();
        InsnList il = inv.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(ASTORE, 2)); // cls
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFEQ, lColor));

        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechItemCache", "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(ASTORE, 3)); // pair = {Class, Method}
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lMissItem));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPNE, lMissItem));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/reflect/Method"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new JumpInsnNode(GOTO, lHave));
        il.add(lMissItem);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{"java/lang/Class", "[Ljava/lang/Object;"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode("getDyeColor"));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechEmptyCls", "[Ljava/lang/Class;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(AASTORE));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechItemCache", "[Ljava/lang/Object;"));
        il.add(new JumpInsnNode(GOTO, lHave));

        il.add(lColor);
        if (emitFrames) il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechColorCache", "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lMissColor));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IF_ACMPNE, lMissColor));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/reflect/Method"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new JumpInsnNode(GOTO, lHave));
        il.add(lMissColor);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{"[Ljava/lang/Object;"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode("getColorValue"));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechEmptyCls", "[Ljava/lang/Class;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(AASTORE));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechColorCache", "[Ljava/lang/Object;"));

        il.add(lHave);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/reflect/Method"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechEmptyArgs", "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(inv);

        // Find the two existing `getMethod("getDyeColor"|"getColorValue", new Class[0]).invoke(target, new Object[0])`
        // inside getColor and replace cleanly with cached oalgo$mtechInvokeNoArg(target, isItem).
        int hits = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof LdcInsnNode ldc && ("getDyeColor".equals(ldc.cst) || "getColorValue".equals(ldc.cst))) {
                boolean isItem = "getDyeColor".equals(ldc.cst);
                AbstractInsnNode beforeLdc = prevReal(ldc);
                AbstractInsnNode ic0 = nextReal(ldc);
                AbstractInsnNode arrC = ic0 != null ? nextReal(ic0) : null;
                AbstractInsnNode gm = arrC != null ? nextReal(arrC) : null;
                AbstractInsnNode cur = gm;
                MethodInsnNode invNode = null;
                for (int k = 0; k < 8 && cur != null; k++) {
                    cur = nextReal(cur);
                    if (cur instanceof MethodInsnNode mi && "java/lang/reflect/Method".equals(mi.owner) && "invoke".equals(mi.name)) {
                        invNode = mi;
                        break;
                    }
                }
                if (beforeLdc != null && gm instanceof MethodInsnNode && invNode != null) {
                    AbstractInsnNode removeStart = beforeLdc;
                    if (!isItem && beforeLdc instanceof MethodInsnNode gcMi && "getClass".equals(gcMi.name)) {
                        AbstractInsnNode aload1 = prevReal(gcMi);
                        if (aload1 != null && aload1.getOpcode() == ALOAD) removeStart = aload1;
                    }
                    AbstractInsnNode r = removeStart;
                    while (r != null && r != gm) {
                        AbstractInsnNode rn = r.getNext();
                        target.instructions.remove(r);
                        r = rn;
                    }
                    target.instructions.remove(gm);
                    AbstractInsnNode a2 = prevReal(invNode);
                    AbstractInsnNode a1 = a2 != null ? prevReal(a2) : null;
                    if (a1 != null && a1.getOpcode() == ICONST_0 && a2 != null && a2.getOpcode() == ANEWARRAY) {
                        target.instructions.remove(a1);
                        target.instructions.remove(a2);
                    }
                    InsnList repl = new InsnList();
                    repl.add(new InsnNode(isItem ? ICONST_1 : ICONST_0));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mtechInvokeNoArg",
                            "(Ljava/lang/Object;Z)Ljava/lang/Object;", false));
                    target.instructions.insertBefore(invNode, repl);
                    next = invNode.getNext();
                    target.instructions.remove(invNode);
                    hits++;
                }
            }
            n = next;
        }
        return hits == 2;
    }

    private static boolean patchBeesCanGrowInColony(ClassNode cn, boolean emitFrames) {
        if (hasField(cn, "oalgo$mtechMcChecked", "Z")) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("canGrowInColony".equals(m.name)
                    && "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z".equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) return false;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$mtechMcChecked", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$mtechMcMgr", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$mtechMcMethod", "Ljava/lang/reflect/Method;", null, null));

        // Init helper: synchronized + DCL so racing threads never clobber valid handles
        MethodNode init = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC, "oalgo$mtechInitMc", "()V", null, null);
        LabelNode lNeedMc = new LabelNode(), tS = new LabelNode(), tE = new LabelNode(), tC = new LabelNode(), tDone = new LabelNode(), lNotLoaded = new LabelNode();
        init.tryCatchBlocks.add(new TryCatchBlockNode(tS, tE, tC, "java/lang/Throwable"));
        InsnList ii = init.instructions;
        ii.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechMcChecked", "Z"));
        ii.add(new JumpInsnNode(IFEQ, lNeedMc));
        ii.add(new InsnNode(RETURN));
        ii.add(lNeedMc);
        if (emitFrames) ii.add(new FrameNode(F_SAME, 0, null, 0, null));
        ii.add(tS);
        ii.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        ii.add(new LdcInsnNode("minecolonies"));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/fml/ModList", "isLoaded", "(Ljava/lang/String;)Z", false));
        ii.add(new JumpInsnNode(IFEQ, lNotLoaded));
        ii.add(new LdcInsnNode("com.minecolonies.api.colony.IColonyManager"));
        ii.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        ii.add(new VarInsnNode(ASTORE, 0));
        ii.add(new VarInsnNode(ALOAD, 0));
        ii.add(new LdcInsnNode("getInstance"));
        ii.add(new InsnNode(ICONST_0));
        ii.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ii.add(new InsnNode(ACONST_NULL));
        ii.add(new InsnNode(ICONST_0));
        ii.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechMcMgr", "Ljava/lang/Object;"));
        ii.add(new VarInsnNode(ALOAD, 0));
        ii.add(new LdcInsnNode("getIColony"));
        ii.add(new InsnNode(ICONST_2));
        ii.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        ii.add(new InsnNode(DUP));
        ii.add(new InsnNode(ICONST_0));
        ii.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/level/Level;")));
        ii.add(new InsnNode(AASTORE));
        ii.add(new InsnNode(DUP));
        ii.add(new InsnNode(ICONST_1));
        ii.add(new LdcInsnNode(Type.getType("Lnet/minecraft/core/BlockPos;")));
        ii.add(new InsnNode(AASTORE));
        ii.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechMcMethod", "Ljava/lang/reflect/Method;"));
        ii.add(lNotLoaded);
        if (emitFrames) ii.add(new FrameNode(F_SAME, 0, null, 0, null));
        ii.add(tE);
        ii.add(new JumpInsnNode(GOTO, tDone));
        ii.add(tC);
        if (emitFrames) ii.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        ii.add(new InsnNode(POP));
        ii.add(new InsnNode(ACONST_NULL));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechMcMethod", "Ljava/lang/reflect/Method;"));
        ii.add(tDone);
        if (emitFrames) ii.add(new FrameNode(F_SAME, 0, null, 0, null));
        ii.add(new InsnNode(ICONST_1));
        ii.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$mtechMcChecked", "Z"));
        ii.add(new InsnNode(RETURN));
        cn.methods.add(init);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lReady = new LabelNode(), lRetTrue = new LabelNode(), lRetFalse = new LabelNode(),
                tS2 = new LabelNode(), tE2 = new LabelNode(), tC2 = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tS2, tE2, tC2, "java/lang/Throwable"));
        InsnList ml = mn.instructions;
        ml.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechMcChecked", "Z"));
        ml.add(new JumpInsnNode(IFNE, lReady));
        ml.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mtechInitMc", "()V", false));
        ml.add(lReady);
        if (emitFrames) ml.add(new FrameNode(F_SAME, 0, null, 0, null));
        ml.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechMcMethod", "Ljava/lang/reflect/Method;"));
        ml.add(new VarInsnNode(ASTORE, 2));
        ml.add(new VarInsnNode(ALOAD, 2));
        ml.add(new JumpInsnNode(IFNULL, lRetTrue));
        ml.add(tS2);
        ml.add(new VarInsnNode(ALOAD, 2));
        ml.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$mtechMcMgr", "Ljava/lang/Object;"));
        ml.add(new InsnNode(ICONST_2));
        ml.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        ml.add(new InsnNode(DUP));
        ml.add(new InsnNode(ICONST_0));
        ml.add(new VarInsnNode(ALOAD, 0));
        ml.add(new InsnNode(AASTORE));
        ml.add(new InsnNode(DUP));
        ml.add(new InsnNode(ICONST_1));
        ml.add(new VarInsnNode(ALOAD, 1));
        ml.add(new InsnNode(AASTORE));
        ml.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ml.add(tE2);
        ml.add(new JumpInsnNode(IFNULL, lRetTrue));
        ml.add(lRetFalse);
        if (emitFrames) ml.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/reflect/Method"}, 0, null));
        ml.add(new InsnNode(ICONST_0));
        ml.add(new InsnNode(IRETURN));
        ml.add(tC2);
        if (emitFrames) ml.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        ml.add(new InsnNode(POP));
        ml.add(lRetTrue);
        if (emitFrames) ml.add(new FrameNode(F_SAME, 0, null, 0, null));
        ml.add(new InsnNode(ICONST_1));
        ml.add(new InsnNode(IRETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // Pass 6: Targeted hot-path Stream -> zero-alloc loops (12 hotspots)
    // -------------------------------------------------------------------------
    private static int applyTargetedStreamLoops(ClassNode cn, boolean emitFrames) {
        return switch (cn.name) {
            case "com/khazoda/bronze/item/Sickle" -> patchBronzeSickle(cn, emitFrames) ? 1 : 0;
            case "cy/jdkdigital/productivebees/common/block/entity/BottlerBlockEntity" -> patchBeesBottler(cn, emitFrames) ? 1 : 0;
            case "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract" -> patchBeesTickFastPath(cn, emitFrames) ? 1 : 0;
            case "earth/terrarium/adastra/common/systems/OxygenApiImpl" -> patchAdAstraHasOxygen(cn, emitFrames) ? 1 : 0;
            case "com/buuz135/industrial/utils/MovementUtils" -> patchTitaniumMovement(cn, emitFrames) ? 1 : 0;
            case "com/blakebr0/mysticalagriculture/handler/AugmentHandler" -> patchMysticalAugment(cn, emitFrames) ? 1 : 0;
            case "committee/nova/mods/avaritia/common/entity/GapingVoidEntity" -> patchAvaritiaVoid(cn, emitFrames) ? 1 : 0;
            case "com/supermartijn642/simplemagnets/packets/magnet/PacketToggleMagnet" -> patchSuperMartijnMagnet(cn, emitFrames) ? 1 : 0;
            case "blusunrize/immersiveengineering/api/multiblocks/BlockMatcher" -> patchIEBlockMatcher(cn, emitFrames) ? 1 : 0;
            case "it/zerono/mods/extremereactors/api/coolant/FluidMappingsRegistry" -> patchERFluidMappings(cn, emitFrames) ? 1 : 0;
            case "rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity" -> patchOritechFluidPipe(cn, emitFrames) ? 1 : 0;
            case "rearth/oritech/block/entity/arcane/StabilizedEnchanterBlockEntity" -> patchOritechEnchanter(cn, emitFrames) ? 1 : 0;
            case "com/enderio/enderio/api/conduits/connection/path/ConnectionPathProperty" -> patchEnderIOPathProps(cn, emitFrames);
            case "com/brandon3055/brandonscore/multiblock/TagPart" -> patchDraconicTagPart(cn, emitFrames) ? 1 : 0;
            default -> 0;
        };
    }

    // 1. Bronze: Sickle.findReplantTargetIfMature -> findAgeIntProperty(Collection)
    private static boolean patchBronzeSickle(ClassNode cn, boolean emitFrames) {
        if (hasMethod(cn, "oalgo$mtechFindAgeProp", "(Ljava/util/Collection;)Ljava/util/Optional;")) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("findReplantTargetIfMature".equals(m.name)) { mn = m; break; }
        if (mn == null) return false;
        // Replace `Collection.stream() ... findFirst()` (ending right after findFirst)
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                start = mi;
            } else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "findFirst".equals(mi.name)) {
                end = mi;
                break;
            }
        }
        if (start == null || end == null) return false;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$mtechFindAgeProp", "(Ljava/util/Collection;)Ljava/util/Optional;", null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lEnd = new LabelNode();
        InsnList il = h.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/level/block/state/properties/IntegerProperty"));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/state/properties/IntegerProperty"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new LdcInsnNode("age"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/properties/Property",
                "getName", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        replaceRange(mn.instructions, start, end,
                new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mtechFindAgeProp", "(Ljava/util/Collection;)Ljava/util/Optional;", false));
        return true;
    }

    // 2. ProductiveBees: BottlerBlockEntity.tick -> first-match loop (avoids allocating Stream + List)
    private static boolean patchBeesBottler(ClassNode cn, boolean emitFrames) {
        if (hasMethod(cn, "oalgo$mtechFilterBees", "(Ljava/util/List;)Ljava/util/List;")) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("tick".equals(m.name) && m.desc.contains("BottlerBlockEntity")) { mn = m; break; }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "toList".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;
        // Returns singletonList of FIRST matching bee (caller only ever calls .iterator().next()!)
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$mtechFilterBees", "(Ljava/util/List;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        InsnList il = h.instructions;
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/animal/bee/Bee"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$tick$0",
                "(Lnet/minecraft/world/entity/animal/bee/Bee;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "singletonList",
                "(Ljava/lang/Object;)Ljava/util/List;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(1, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        replaceRange(mn.instructions, start, end,
                new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mtechFilterBees", "(Ljava/util/List;)Ljava/util/List;", false));
        return true;
    }

    // 3. Titanium: MovementUtils.handleConveyorMovement -> noneMatch indexed loop
    private static boolean patchTitaniumMovement(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechNoneIntersects";
        String hDesc = "(Ljava/util/List;Lnet/minecraft/world/entity/Entity;)Z";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("handleConveyorMovement".equals(m.name)
                    && m.desc.equals("(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/Direction;Lnet/minecraft/core/BlockPos;Lcom/buuz135/industrial/block/transportstorage/ConveyorBlock$EnumType;)V")) {
                mn = m; break;
            }
        }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "noneMatch".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lTrue = new LabelNode();
        InsnList il = h.instructions;
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lTrue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/phys/AABB"));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$handleConveyorMovement$0",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lTrue);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        // Original stack before stream(): [..., list]; original had aload_0; indy test; noneMatch() -> restore aload_0!
        AbstractInsnNode rM = start.getNext();
        while (rM != null && rM != end) {
            AbstractInsnNode rn = rM.getNext();
            mn.instructions.remove(rM);
            rM = rn;
        }
        mn.instructions.remove(end);
        InsnList replM = new InsnList();
        replM.add(new VarInsnNode(ALOAD, 0));
        replM.add(new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insertBefore(start, replM);
        mn.instructions.remove(start);
        return true;
    }

    // 4. Mystical: AugmentHandler.onPlayerUpdate -> noneMatch indexed loop
    private static boolean patchMysticalAugment(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechNoneHasAugment";
        String hDesc = "(Ljava/util/List;Ljava/lang/String;)Z";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("onPlayerUpdate".equals(m.name)) { mn = m; break; }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "noneMatch".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lTrue = new LabelNode();
        InsnList il = h.instructions;
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lTrue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "com/blakebr0/mysticalagriculture/api/tinkering/Augment"));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$onPlayerUpdate$0",
                "(Ljava/lang/String;Lcom/blakebr0/mysticalagriculture/api/tinkering/Augment;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lTrue);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        cn.methods.add(h);

        // Original bytecode: stream(); aload_6; indy test; noneMatch() -> restore aload_6!
        AbstractInsnNode rA = start.getNext();
        while (rA != null && rA != end) {
            AbstractInsnNode rn = rA.getNext();
            mn.instructions.remove(rA);
            rA = rn;
        }
        mn.instructions.remove(end);
        InsnList replA = new InsnList();
        replA.add(new VarInsnNode(ALOAD, 6));
        replA.add(new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insertBefore(start, replA);
        mn.instructions.remove(start);
        return true;
    }

    // 5. Re-Avaritia: GapingVoidEntity.tick -> filter.forEach indexed loop
    private static boolean patchAvaritiaVoid(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechProcessVoidEntities";
        String hDesc = "(Ljava/util/List;L" + cn.name + ";)V";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("tick".equals(m.name) && "()V".equals(m.desc)) { mn = m; break; }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "forEach".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        InsnList il = h.instructions;
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/Entity"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$tick$0",
                "(Lnet/minecraft/world/entity/Entity;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$tick$1",
                "(Lnet/minecraft/world/entity/Entity;)V", false));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(RETURN));
        cn.methods.add(h);

        // Original bytecode: stream(); aload_0; indy test; filter; aload_0; indy accept; forEach
        // Wait: strip start..end keeping single `aload_0`? Easier: remove start..end and insert `aload_0; invokestatic helper`!
        AbstractInsnNode r = start.getNext();
        while (r != null && r != end) {
            AbstractInsnNode rn = r.getNext();
            mn.instructions.remove(r);
            r = rn;
        }
        mn.instructions.remove(end);
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insertBefore(start, repl);
        mn.instructions.remove(start);
        return true;
    }

    // 6. SuperMartijn: PacketToggleMagnet.findCuriosStack -> direct Collection iteration (zero Stream+HashSet)
    private static boolean patchSuperMartijnMagnet(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechCollectStacks";
        String hDesc = "(Ljava/util/Collection;)Ljava/util/Set;";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("findCuriosStack".equals(m.name)) { mn = m; break; }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "collect".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;
        // Return HashSet? Even better: find the MagnetItem directly or fill LinkedHashSet without Stream/Collector/lambda!
        // Caller casts return value of collect() to Set<IDynamicStackHandler> and iterates it.
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        InsnList il = h.instructions;
        il.add(new TypeInsnNode(NEW, "java/util/HashSet"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{"java/util/HashSet", "java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDone));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
                "getStacks", "()Ltop/theillusivec4/curios/api/type/inventory/IDynamicStackHandler;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        replaceRange(mn.instructions, start, end,
                new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        return true;
    }

    // 7. IE: BlockMatcher.matches -> dual indexed loop (replaces Stream.concat + map + reduce)
    private static boolean patchIEBlockMatcher(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechEvalMatchers";
        String res = "blusunrize/immersiveengineering/api/multiblocks/BlockMatcher$Result";
        String pred = "blusunrize/immersiveengineering/api/multiblocks/BlockMatcher$MatcherPredicate";
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String lvl = "net/minecraft/world/level/Level";
        String bp = "net/minecraft/core/BlockPos";
        String hDesc = "(L" + bs + ";L" + bs + ";L" + lvl + ";L" + bp + ";Ljava/util/List;)L" + res + ";";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("matches".equals(m.name) && m.desc.equals(hDesc)) { mn = m; break; }
        }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && "GLOBAL_MATCHERS".equals(fi.name)) start = fi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "reduce".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop1 = new LabelNode(), lDone1 = new LabelNode(), lLoop2 = new LabelNode(), lDone2 = new LabelNode();
        InsnList il = h.instructions;
        il.add(new FieldInsnNode(GETSTATIC, res, "DEFAULT", "L" + res + ";"));
        il.add(new VarInsnNode(ASTORE, 5)); // acc
        // Loop 1: GLOBAL_MATCHERS
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "GLOBAL_MATCHERS", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(aloadSize(6));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(lLoop1);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 3, new Object[]{"L" + res + ";", "java/util/List", INTEGER}, 0, null));
        // Oops: we appended 4 locals (5, 6, 7, 8), emit exact FULL/APPEND
        il.remove(il.getLast());
        if (emitFrames) il.add(new FrameNode(F_APPEND, 3, new Object[]{"L" + res + ";", "java/util/List", INTEGER}, 0, null)); // replaced below
        h.instructions.clear();
        il = h.instructions;
        il.add(new FieldInsnNode(GETSTATIC, res, "DEFAULT", "L" + res + ";"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "GLOBAL_MATCHERS", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(aloadSize(6));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(lLoop1);
        if (emitFrames) il.add(new FrameNode(F_FULL, 9,
                new Object[]{bs, bs, lvl, bp, "java/util/List", res, "java/util/List", INTEGER, INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone1));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, pred));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, pred, "matches",
                "(L" + bs + ";L" + bs + ";L" + lvl + ";L" + bp + ";)L" + res + ";", true));
        il.add(new MethodInsnNode(INVOKESTATIC, res, "combine", "(L" + res + ";L" + res + ";)L" + res + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lLoop1));
        il.add(lDone1);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        // Loop 2: localMatchers (arg 4)
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(aloadSize(4));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(lLoop2);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, pred));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, pred, "matches",
                "(L" + bs + ";L" + bs + ";L" + lvl + ";L" + bp + ";)L" + res + ";", true));
        il.add(new MethodInsnNode(INVOKESTATIC, res, "combine", "(L" + res + ";L" + res + ";)L" + res + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lLoop2));
        il.add(lDone2);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        // Replace `GLOBAL_MATCHERS ... reduce(...)` with `ALOAD 0,5,2,3,4; INVOKESTATIC oalgo$mtechEvalMatchers`
        AbstractInsnNode r = start.getNext();
        while (r != null && r != end) {
            AbstractInsnNode rn = r.getNext();
            mn.instructions.remove(r);
            r = rn;
        }
        mn.instructions.remove(end);
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new VarInsnNode(ALOAD, 5));
        repl.add(new VarInsnNode(ALOAD, 2));
        repl.add(new VarInsnNode(ALOAD, 3));
        repl.add(new VarInsnNode(ALOAD, 4));
        repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insertBefore(start, repl);
        mn.instructions.remove(start);
        return true;
    }

    // 8. ExtremeReactors: FluidMappingsRegistry.getFrom -> entrySet iterator loop
    private static boolean patchERFluidMappings(ClassNode cn, boolean emitFrames) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("getFrom".equals(m.name) && m.desc.contains("Optional;")) { mn = m; break; }
        if (mn == null) return false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name)) { hasStream = true; break; }
        }
        if (!hasStream) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lEnd = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, "it/zerono/mods/zerocore/lib/tag/TagsHelper", "FLUIDS",
                "Lit/zerono/mods/zerocore/lib/tag/TagSource;"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/tag/TagSource",
                "getTags", "(Ljava/lang/Object;)Ljava/util/List;", false));
        il.add(new VarInsnNode(ASTORE, 2)); // tags
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{"java/util/List", "java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lEnd);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    // 9. Oritech: FluidPipeInterfaceEntity.refreshTargetCaches -> direct ArrayList loop
    private static boolean patchOritechFluidPipe(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechBuildTargets";
        String hDesc = "(Ljava/util/Set;Lnet/minecraft/world/level/Level;)Ljava/util/List;";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("refreshTargetCaches".equals(m.name)) { mn = m; break; }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "toList".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;
        String tgt = "rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity$PipeNetworkTarget";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        InsnList il = h.instructions;
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDone));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, tgt));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$refreshTargetCaches$0",
                "(Lnet/minecraft/world/level/Level;L" + tgt + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$refreshTargetCaches$1",
                "(Lnet/minecraft/world/level/Level;L" + tgt + ";)Lnet/neoforged/neoforge/capabilities/BlockCapabilityCache;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        // Original: aload_2; stream(); aload_1; indy; filter; aload_1; indy; map; toList()
        AbstractInsnNode r = start.getNext();
        while (r != null && r != end) {
            AbstractInsnNode rn = r.getNext();
            mn.instructions.remove(r);
            r = rn;
        }
        mn.instructions.remove(end);
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 1));
        repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insertBefore(start, repl);
        mn.instructions.remove(start);
        return true;
    }

    // 10. Oritech: StabilizedEnchanterBlockEntity.updateNearbyCatalysts -> direct ArrayList loop
    private static boolean patchOritechEnchanter(ClassNode cn, boolean emitFrames) {
        String hName = "oalgo$mtechCollectCatalysts";
        String hDesc = "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;";
        if (hasMethod(cn, hName, hDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("updateNearbyCatalysts".equals(m.name)) { mn = m; break; }
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ("java/util/List".equals(mi.owner) || "java/util/Collection".equals(mi.owner)) && "stream".equals(mi.name)) start = mi;
            else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "toList".equals(mi.name)) {
                end = mi; break;
            }
        }
        if (start == null || end == null) return false;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        InsnList il = h.instructions;
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 3, new Object[]{"java/util/ArrayList", INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$updateNearbyCatalysts$0",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$updateNearbyCatalysts$1",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lrearth/oritech/block/entity/arcane/ArcaneCatalystBlockEntity;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        AbstractInsnNode r = start.getNext();
        while (r != null && r != end) {
            AbstractInsnNode rn = r.getNext();
            mn.instructions.remove(r);
            r = rn;
        }
        mn.instructions.remove(end);
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insertBefore(start, repl);
        mn.instructions.remove(start);
        return true;
    }

    // 11. EnderIO: ConnectionPathProperty (8 Stream.reduce/min/max lambdas -> zero-alloc indexed loops!)
    private static int patchEnderIOPathProps(ClassNode cn, boolean emitFrames) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (!"(Ljava/util/List;)Ljava/util/Optional;".equals(mn.desc)) continue;
            boolean hasStream = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "stream".equals(mi.name)) { hasStream = true; break; }
            }
            if (!hasStream) continue;

            if ("lambda$sumLong$0".equals(mn.name) || "lambda$avgLong$0".equals(mn.name)) {
                boolean avg = "lambda$avgLong$0".equals(mn.name);
                replaceWithLongAgg(mn, emitFrames, avg ? 1 : 0);
                count++;
            } else if ("lambda$maxLong$0".equals(mn.name)) {
                replaceWithLongAgg(mn, emitFrames, 2);
                count++;
            } else if ("lambda$minLong$0".equals(mn.name)) {
                replaceWithLongAgg(mn, emitFrames, 3);
                count++;
            } else if ("lambda$sumInt$0".equals(mn.name) || "lambda$avgInt$0".equals(mn.name)) {
                boolean avg = "lambda$avgInt$0".equals(mn.name);
                replaceWithIntAgg(mn, emitFrames, avg ? 1 : 0);
                count++;
            } else if ("lambda$maxInt$0".equals(mn.name)) {
                replaceWithIntAgg(mn, emitFrames, 2);
                count++;
            } else if ("lambda$minInt$0".equals(mn.name)) {
                replaceWithIntAgg(mn, emitFrames, 3);
                count++;
            }
        }
        return count;
    }

    private static void replaceWithLongAgg(MethodNode mn, boolean emitFrames, int mode) {
        // mode: 0=sum, 1=avg, 2=max, 3=min
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lNotEmpty = new LabelNode(), lLoop = new LabelNode(), lSkip = new LabelNode(), lDone = new LabelNode();
        InsnList il = mn.instructions;
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 1)); // n
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFNE, lNotEmpty));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lNotEmpty);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        if (mode <= 1) {
            il.add(new InsnNode(LCONST_0));
            il.add(new VarInsnNode(LSTORE, 2)); // acc
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4)); // i
        } else {
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new VarInsnNode(LSTORE, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 4));
        }
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{LONG, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        if (mode <= 1) {
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new InsnNode(LADD));
            il.add(new VarInsnNode(LSTORE, 2));
        } else {
            il.add(new VarInsnNode(LSTORE, 5));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(mode == 2 ? IFLE : IFGE, lSkip));
            il.add(new VarInsnNode(LLOAD, 5));
            il.add(new VarInsnNode(LSTORE, 2));
            il.add(lSkip);
            if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        }
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(LLOAD, 2));
        if (mode == 1) {
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LDIV));
        }
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
    }

    private static void replaceWithIntAgg(MethodNode mn, boolean emitFrames, int mode) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lNotEmpty = new LabelNode(), lLoop = new LabelNode(), lSkip = new LabelNode(), lDone = new LabelNode();
        InsnList il = mn.instructions;
        il.add(aloadSize(0));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFNE, lNotEmpty));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lNotEmpty);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        if (mode <= 1) {
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
        } else {
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 3));
        }
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        if (mode <= 1) {
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 2));
        } else {
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(mode == 2 ? IF_ICMPLE : IF_ICMPGE, lSkip));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lSkip);
            if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        }
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ILOAD, 2));
        if (mode == 1) {
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(IDIV));
        }
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(ARETURN));
    }

    // 12. Draconic: TagPart.validBlocks -> direct iterator loop over BuiltInRegistries.BLOCK
    private static boolean patchDraconicTagPart(ClassNode cn, boolean emitFrames) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) if ("validBlocks".equals(m.name) && "()Ljava/util/Collection;".equals(m.desc)) { mn = m; break; }
        if (mn == null) return false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name)) { hasStream = true; break; }
        }
        if (!hasStream) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "blockCache", "Ljava/util/List;"));
        il.add(new JumpInsnNode(IFNONNULL, lDone));
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "BLOCK",
                "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(lLoop);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/Block",
                "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "tag", "Lnet/minecraft/tags/TagKey;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lLoop));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lLoop));
        il.add(lNext);
        if (emitFrames) il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, "blockCache", "Ljava/util/List;"));
        il.add(lDone);
        if (emitFrames) il.add(new FrameNode(F_CHOP, 2, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "blockCache", "Ljava/util/List;"));
        il.add(new InsnNode(ARETURN));
        return true;
    }

    // 13. LIVE Spark Hotspot (#1 in Slice 2: 176ms / 1.90% active server tick):
    //     ProductiveBees AdvancedBeehiveBlockEntityAbstract.tickBees
    //     Avoids `new ArrayList(this.stored)` + `listIterator()` on 99.9% of ticks where no bee is ready!
    private static boolean patchBeesTickFastPath(ClassNode cn, boolean emitFrames) {
        String maskHelper = "oalgo$mtechTickBeesMask";
        String maskDesc = "(Ljava/util/List;)J";
        String readyHelper = "oalgo$mtechBeeReady";
        String readyDesc = "(Lnet/minecraft/world/level/block/entity/BeehiveBlockEntity$BeeData;JI)Z";
        if (hasMethod(cn, maskHelper, maskDesc)) return false;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("tickBees".equals(m.name) && m.desc.contains("AdvancedBeehiveBlockEntityAbstract")) { mn = m; break; }
        }
        if (mn == null) return false;
        AbstractInsnNode newListInsn = null;
        MethodInsnNode beeTickCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (newListInsn == null && n.getOpcode() == NEW && n instanceof TypeInsnNode ti && "java/util/ArrayList".equals(ti.desc)) {
                newListInsn = n;
            } else if (beeTickCall == null && n instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/block/entity/BeehiveBlockEntity$BeeData".equals(mi.owner)
                    && "tick".equals(mi.name) && "()Z".equals(mi.desc)) {
                beeTickCall = mi;
            }
        }
        if (newListInsn == null || beeTickCall == null) return false;

        // Helper 1: ticks all bees via indexed loop, returns bitmask of ready bees (0L = none, -1L = >64 fallback)
        MethodNode mh = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, maskHelper, maskDesc, null, null);
        LabelNode lOk = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        InsnList mi = mh.instructions;
        mi.add(aloadSize(0));
        mi.add(new VarInsnNode(ISTORE, 1));
        mi.add(new VarInsnNode(ILOAD, 1));
        mi.add(new IntInsnNode(BIPUSH, 64));
        mi.add(new JumpInsnNode(IF_ICMPLE, lOk));
        mi.add(new LdcInsnNode(-1L));
        mi.add(new InsnNode(LRETURN));
        mi.add(lOk);
        if (emitFrames) mi.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        mi.add(new InsnNode(LCONST_0));
        mi.add(new VarInsnNode(LSTORE, 2));
        mi.add(new InsnNode(ICONST_0));
        mi.add(new VarInsnNode(ISTORE, 4));
        mi.add(lLoop);
        if (emitFrames) mi.add(new FrameNode(F_APPEND, 2, new Object[]{LONG, INTEGER}, 0, null));
        mi.add(new VarInsnNode(ILOAD, 4));
        mi.add(new VarInsnNode(ILOAD, 1));
        mi.add(new JumpInsnNode(IF_ICMPGE, lDone));
        mi.add(new VarInsnNode(ALOAD, 0));
        mi.add(new VarInsnNode(ILOAD, 4));
        mi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/entity/BeehiveBlockEntity$BeeData"));
        mi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BeehiveBlockEntity$BeeData", "tick", "()Z", false));
        mi.add(new JumpInsnNode(IFEQ, lNext));
        mi.add(new VarInsnNode(LLOAD, 2));
        mi.add(new InsnNode(LCONST_1));
        mi.add(new VarInsnNode(ILOAD, 4));
        mi.add(new InsnNode(LSHL));
        mi.add(new InsnNode(LOR));
        mi.add(new VarInsnNode(LSTORE, 2));
        mi.add(lNext);
        if (emitFrames) mi.add(new FrameNode(F_SAME, 0, null, 0, null));
        mi.add(new IincInsnNode(4, 1));
        mi.add(new JumpInsnNode(GOTO, lLoop));
        mi.add(lDone);
        if (emitFrames) mi.add(new FrameNode(F_SAME, 0, null, 0, null));
        mi.add(new VarInsnNode(LLOAD, 2));
        mi.add(new InsnNode(LRETURN));

        // Helper 2: checks precomputed mask (or ticks directly if mask == -1L for >64 bees)
        MethodNode rh = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, readyHelper, readyDesc, null, null);
        LabelNode lBit = new LabelNode(), lFalse = new LabelNode();
        InsnList ri = rh.instructions;
        ri.add(new VarInsnNode(LLOAD, 1));
        ri.add(new LdcInsnNode(-1L));
        ri.add(new InsnNode(LCMP));
        ri.add(new JumpInsnNode(IFNE, lBit));
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BeehiveBlockEntity$BeeData", "tick", "()Z", false));
        ri.add(new InsnNode(IRETURN));
        ri.add(lBit);
        if (emitFrames) ri.add(new FrameNode(F_SAME, 0, null, 0, null));
        ri.add(new VarInsnNode(LLOAD, 1));
        ri.add(new InsnNode(LCONST_1));
        ri.add(new VarInsnNode(ILOAD, 3));
        ri.add(new InsnNode(LSHL));
        ri.add(new InsnNode(LAND));
        ri.add(new InsnNode(LCONST_0));
        ri.add(new InsnNode(LCMP));
        ri.add(new JumpInsnNode(IFEQ, lFalse));
        ri.add(new InsnNode(ICONST_1));
        ri.add(new InsnNode(IRETURN));
        ri.add(lFalse);
        if (emitFrames) ri.add(new FrameNode(F_SAME, 0, null, 0, null));
        ri.add(new InsnNode(ICONST_0));
        ri.add(new InsnNode(IRETURN));

        // Clone original copy+release body into slow helper with exact shifted locals (slots >=4 shifted +3)
        MethodNode slow = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$mtechTickBeesSlow",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";J)V",
                null, null);
        Map<LabelNode, LabelNode> lblMap = new HashMap<>();
        for (AbstractInsnNode n = newListInsn; n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) lblMap.put(ln, new LabelNode());
        }
        slow.instructions.add(new InsnNode(ICONST_0));
        slow.instructions.add(new VarInsnNode(ISTORE, 6));
        for (AbstractInsnNode n = newListInsn; n != null; n = n.getNext()) {
            if (n == beeTickCall) {
                slow.instructions.add(new VarInsnNode(LLOAD, 4));
                slow.instructions.add(new VarInsnNode(ILOAD, 6));
                slow.instructions.add(new IincInsnNode(6, 1));
                slow.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, readyHelper, readyDesc, false));
                continue;
            }
            AbstractInsnNode cloned = n.clone(lblMap);
            if (cloned instanceof VarInsnNode vi && vi.var >= 4) vi.var += 3;
            else if (cloned instanceof IincInsnNode ii && ii.var >= 4) ii.var += 3;
            slow.instructions.add(cloned);
        }
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if (lblMap.containsKey(tcb.start) && lblMap.containsKey(tcb.end) && lblMap.containsKey(tcb.handler)) {
                    slow.tryCatchBlocks.add(new TryCatchBlockNode(lblMap.get(tcb.start), lblMap.get(tcb.end), lblMap.get(tcb.handler), tcb.type));
                }
            }
        }
        boolean firstAppend = true;
        for (AbstractInsnNode n = slow.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (firstAppend && fn.type == F_APPEND && fn.local != null && fn.local.size() == 3) {
                    firstAppend = false;
                    fn.type = F_FULL;
                    fn.local = new ArrayList<>(Arrays.asList(
                            "net/minecraft/server/level/ServerLevel",
                            "net/minecraft/core/BlockPos",
                            "net/minecraft/world/level/block/state/BlockState",
                            cn.name,
                            LONG,
                            INTEGER,
                            "java/util/List",
                            INTEGER,
                            "java/util/ListIterator"
                    ));
                    fn.stack = new ArrayList<>();
                } else if (fn.type == F_FULL && fn.local != null && fn.local.size() >= 4) {
                    List<Object> nl = new ArrayList<>(fn.local);
                    nl.add(4, LONG);
                    nl.add(5, INTEGER);
                    fn.local = nl;
                }
            }
        }
        cn.methods.add(mh);
        cn.methods.add(rh);
        cn.methods.add(slow);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lHasBees = new LabelNode(), lSlow = new LabelNode();
        InsnList tl = mn.instructions;
        tl.add(new VarInsnNode(ALOAD, 3));
        tl.add(new FieldInsnNode(GETFIELD, cn.name, "stored", "Ljava/util/List;"));
        tl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        tl.add(new JumpInsnNode(IFEQ, lHasBees));
        tl.add(new InsnNode(RETURN));
        tl.add(lHasBees);
        if (emitFrames) tl.add(new FrameNode(F_SAME, 0, null, 0, null));
        tl.add(new VarInsnNode(ALOAD, 3));
        tl.add(new FieldInsnNode(GETFIELD, cn.name, "stored", "Ljava/util/List;"));
        tl.add(new MethodInsnNode(INVOKESTATIC, cn.name, maskHelper, maskDesc, false));
        tl.add(new VarInsnNode(LSTORE, 4));
        tl.add(new VarInsnNode(LLOAD, 4));
        tl.add(new InsnNode(LCONST_0));
        tl.add(new InsnNode(LCMP));
        tl.add(new JumpInsnNode(IFNE, lSlow));
        tl.add(new InsnNode(RETURN));
        tl.add(lSlow);
        if (emitFrames) tl.add(new FrameNode(F_APPEND, 1, new Object[]{LONG}, 0, null));
        tl.add(new VarInsnNode(ALOAD, 0));
        tl.add(new VarInsnNode(ALOAD, 1));
        tl.add(new VarInsnNode(ALOAD, 2));
        tl.add(new VarInsnNode(ALOAD, 3));
        tl.add(new VarInsnNode(LLOAD, 4));
        tl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mtechTickBeesSlow",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + cn.name + ";J)V", false));
        tl.add(new InsnNode(RETURN));
        return true;
    }

    // 14. LIVE Spark Hotspot (#2 in Slice 2: 84ms / 0.91% active server tick):
    //     AdAstra OxygenApiImpl.hasOxygen(ResourceKey<Level>)
    //     Replaces Optionull.mapOrDefault(planet, Planet::oxygen, true) with direct null-check (zero lambda/boxing!)
    private static boolean patchAdAstraHasOxygen(ClassNode cn, boolean emitFrames) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("hasOxygen".equals(m.name) && "(Lnet/minecraft/resources/ResourceKey;)Z".equals(m.desc)) { mn = m; break; }
        }
        if (mn == null) return false;
        boolean hasIndy = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode) { hasIndy = true; break; }
        }
        if (!hasIndy) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lNotNull = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, "earth/terrarium/adastra/api/planets/PlanetApi", "API",
                "Learth/terrarium/adastra/api/planets/PlanetApi;"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "earth/terrarium/adastra/api/planets/PlanetApi",
                "getPlanet", "(Lnet/minecraft/resources/ResourceKey;)Learth/terrarium/adastra/api/planets/Planet;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNONNULL, lNotNull));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        il.add(lNotNull);
        if (emitFrames) il.add(new FrameNode(F_APPEND, 1, new Object[]{"earth/terrarium/adastra/api/planets/Planet"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "earth/terrarium/adastra/api/planets/Planet",
                "oxygen", "()Z", false));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    private static InsnList aloadSize(int listVar) {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, listVar));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        return il;
    }

    private static void replaceRange(InsnList list, AbstractInsnNode start, AbstractInsnNode end, AbstractInsnNode repl) {
        AbstractInsnNode r = start.getNext();
        while (r != null && r != end) {
            AbstractInsnNode rn = r.getNext();
            list.remove(r);
            r = rn;
        }
        list.remove(end);
        list.set(start, repl);
    }

    private static boolean isReadOnlyEnumArrayUse(MethodNode mn, MethodInsnNode call) {
        AbstractInsnNode n1 = nextReal(call);
        if (n1 == null) return false;
        int op1 = n1.getOpcode();
        if (op1 == ARRAYLENGTH) return true;
        if (op1 == ILOAD || (op1 >= ICONST_0 && op1 <= ICONST_5) || op1 == BIPUSH || op1 == SIPUSH) {
            AbstractInsnNode n2 = nextReal(n1);
            if (n2 != null && n2.getOpcode() == AALOAD) return true;
        }
        if (op1 == ASTORE && n1 instanceof VarInsnNode store) {
            int varIdx = store.var;
            int stores = 0, reads = 0;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof VarInsnNode v && v.var == varIdx) {
                    if (v.getOpcode() == ASTORE) {
                        if (++stores > 1) return false;
                    } else if (v.getOpcode() == ALOAD) {
                        reads++;
                        AbstractInsnNode u1 = nextReal(v);
                        if (u1 == null) return false;
                        int uop = u1.getOpcode();
                        if (uop == ARRAYLENGTH) continue;
                        if (uop == ILOAD || (uop >= ICONST_0 && uop <= ICONST_5) || uop == BIPUSH || uop == SIPUSH) {
                            AbstractInsnNode u2 = nextReal(u1);
                            if (u2 != null && u2.getOpcode() == AALOAD) continue;
                        }
                        return false;
                    } else return false;
                }
            }
            return stores == 1 && reads >= 1;
        }
        return false;
    }

    private static int tryConvertLocalStringBuffer(MethodNode mn) {
        if (mn.desc.contains("StringBuffer")) return 0;
        boolean hasNewSb = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == NEW && insn instanceof TypeInsnNode t && "java/lang/StringBuffer".equals(t.desc)) hasNewSb = true;
            if (insn instanceof FieldInsnNode f && f.desc.contains("StringBuffer")) return 0;
            if (insn instanceof MethodInsnNode m && !"java/lang/StringBuffer".equals(m.owner) && m.desc.contains("StringBuffer")) return 0;
            if (insn instanceof InvokeDynamicInsnNode indy && indy.desc.contains("StringBuffer")) return 0;
            if (insn instanceof TypeInsnNode t && t.getOpcode() != NEW && t.desc.contains("StringBuffer")) return 0;
        }
        if (!hasNewSb) return 0;
        int converted = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == NEW && insn instanceof TypeInsnNode t && "java/lang/StringBuffer".equals(t.desc)) {
                t.desc = "java/lang/StringBuilder";
                converted++;
            } else if (insn instanceof MethodInsnNode m && "java/lang/StringBuffer".equals(m.owner)) {
                m.owner = "java/lang/StringBuilder";
                m.desc = m.desc.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
            } else if (insn instanceof FrameNode fn) {
                replaceFrameType(fn.local, "java/lang/StringBuffer", "java/lang/StringBuilder");
                replaceFrameType(fn.stack, "java/lang/StringBuffer", "java/lang/StringBuilder");
            }
        }
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if ("Ljava/lang/StringBuffer;".equals(lv.desc)) lv.desc = "Ljava/lang/StringBuilder;";
            }
        }
        return converted;
    }

    private static void replaceFrameType(List<Object> items, String oldType, String newType) {
        if (items == null) return;
        for (int i = 0; i < items.size(); i++) {
            if (oldType.equals(items.get(i))) items.set(i, newType);
        }
    }
}
"""


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand.resolve()
        elif p.is_file():
            if p.name not in TARGET_SET:
                raise ValueError(f"Unsupported JAR argument: {p.name}")
            found[p.name] = p.resolve()
        else:
            raise FileNotFoundError(f"Path does not exist: {p}")
    if not found:
        raise FileNotFoundError("No target Slice 2 tech JARs found in given paths.")
    return [found[name] for name in TARGET_JARS if name in found]


def run_engine(mode: str, jars: list[Path], asm_dir: Path | None = None) -> int:
    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars(asm_dir)
    cp_asm = os.pathsep.join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_mtech_") as td:
        tmp = Path(td)
        src = tmp / "PatchMegaTech264.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "--release", "21", "-cp", cp_asm, "-d", str(tmp), str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write("COMPILE_ERROR:\n" + comp.stdout)
            return 2
        cmd = [java_exe, "-cp", f"{tmp}{os.pathsep}{cp_asm}", "PatchMegaTech264", mode, *(str(j) for j in jars)]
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
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if all 20 JARs are up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply all patches idempotently in place")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit target JAR path(s)")
    args = parser.parse_args(argv)
    try:
        jars = resolve_targets(args.targets)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return run_engine("apply" if args.apply else "check", jars, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
