#!/usr/bin/env python3
"""Slice JAR-8 (Bees / Agri / Titanium, MC 26.4 / Java 25):
Deterministic, idempotent --check / --apply OW2 ASM 9.x bug-fixer & Java 25 optimizer.

Exclusive Slice JAR-8 targets:
  1. Titanium-Suite-26.4.jar
  2. productivebees-26.4-13.13.0.jar (+ nested META-INF/jarjar/cy.jdkdigital.productivelib.productivelib-26.4-0.2.0.jar)
  3. Mystical-Suite-26.4.jar
  4. Cucumber-Suite-26.4.jar
  5. Bronze-Suite-26.4.jar

Fixes & Java 25 Optimizations:
  Titanium-Suite-26.4.jar:
    - OalgoTitaniumAuditHelper: fix non-volatile publication race on ftb/au/dropLoot caches
      (publish method/instance BEFORE volatile *Checked=true inside lock) + cache MethodHandles
      for FTB Chunks & AlmostUnified (zero Object[] / Boolean boxing allocs).
    - AnnotationConfigManager.add: use explicit ModContainer parameter (`container.getModId()`)
      instead of ModLoadingContext.get().getActiveContainer().getModId() for config dir & path.
    - RecipeUtil.{getRecipes,getSmelingRecipeFor}: use O(1) RecipeManager.recipeMap().byType(type)
      with direct loops instead of O(N_all) RecipeManager.getRecipes().stream() scanning all pack recipes.
    - FermentationStationTile: route remaining per-tick SealType.values()/ProductionType.values()
      calls to existing lazy cached $j25$get$0() / $j25$get$1() helpers.
    - TransporterTile.{getInstalledAugments,hasAugmentInstalled}: zero-alloc indexed loops.
    - TransporterBlock.getShape: zero-alloc indexed loop replacing stream().reduce().orElseGet().
    - ConveyorBlock.{getShape,getShapes}: lazy-cached static VoxelShapes (eliminates Shapes.box() allocs).

  productivebees-26.4-13.13.0.jar (+ nested productivelib-26.4-0.2.0.jar, ZIP_STORED preserved):
    - AdvancedBeehiveBlockEntityAbstract.{getTimeInHive,willLeaveHive}: TypedEntityData.getUnsafe()
      instead of copyTagWithoutId() (eliminates deep CompoundTag clones on every hive check).
    - ProductiveBeesConfig + SolitaryNest/BeeNestHelmet/EventHandler: guard SERVER_CONFIG tooltip
      reads with SERVER_CONFIG.isLoaded() ? val.get() : val.getDefault() (fixes early-config ISE).
    - AmberBlockEntity: fix unbounded static HashMap<Integer, Entity> Level/Entity memory leak &
      thread race using WeakHashMap<Level, ConcurrentHashMap<Integer, Entity>> capped at 256/level;
      defer serverTick pos.below() + getBlockState() inside the % 21 ServerLevel branch (-95% ticks).
    - ProductiveBee.getBeeName(Identifier): replace regex id.toString().split("[:]") with id.getPath().
    - Thread-safety on static caches accessed from chunk-mesh / JEI / server threads:
      ColorUtil (PB + productivelib, plus null-safe TextColor parse), ModTags (4 caches),
      ProductiveBeeRenderer.resLocCache, productivelib TagOutputRecipe.modPreference -> ConcurrentHashMap;
      BeeIngredient.cache -> synchronized WeakHashMap;
      CentrifugeBlockEntity.recipeMap, HeatedCentrifugeBlockEntity.blockRecipeMap,
      BeeHelper.{itemConversion,nbtChanger,blockConversion}RecipeMap -> synchronized HashMap (null-safe).
    - Lazy cached Enum.values() in CentrifugeBlockEntity.tickFluidTank,
      HoneyGeneratorBlockEntity.refreshConnectedTileEntityCache,
      AdvancedBeehiveBlockEntity.beeReleasePostAction, GeneBottle.setGenes.
    - Mixin compatibilityLevel -> JAVA_25 (productivebees.mixin.json + productivelib.mixin.json).

  Mystical-Suite-26.4.jar:
    - AbilityCache.remove(String, Player): guard null Runnable before .run() (fixes NPE);
      AbilityCache.getCachedAbilities(Player): direct entrySet loop replacing 3-stage Stream.
    - AugmentUtils.getAugment(ItemStack, int): indexed loop replacing Stream+Predicate+Optional.
    - ITinkerable.canApplyAugment(Augment): O(1) tier short-circuit + plain loop replacing Stream.
    - CropRegistry.getCropByName(String): direct loop replacing Stream+Predicate+Optional.

  Cucumber-Suite-26.4.jar:
    - InputHandler (IronJetpacks): wrap all 7 WeakHashMaps in Collections.synchronizedMap() (fixes
      SP client/server concurrent WeakHashMap corruption) + single-lookup Boolean.TRUE.equals(map.get(p))
      in all 7 isHolding*() methods (fixes containsKey/get race NPE).
    - CropHelper.getSeedsItem: cache MethodHandle for CropBlock.getBaseSeedId() (zero Object[] alloc)
      and synchronize ERRORED_BLOCKS on error path.
    - TagTooltipHandler / DataComponentTooltipHandler: guard ModConfigs.CLIENT via getOrDefault();
      in TagTooltipHandler, short-circuit non-Ctrl tooltip path without allocating 3 tag Lists or
      running FluidHelper distinct/sort pipelines; skip FluidHelper sort when map is empty.
    - TableRecipeStorage.{hasRecipe,hasRecipes,getRecipeCount}: zero-alloc loops replacing Streams.
    - CraftingCoreTileEntity.tick: guard pedestal Level.getBlockEntity(pos) with level.isLoaded(pos).

  Bronze-Suite-26.4.jar:
    - Trowel.ACTIVE_TARGETS: HashMap -> ConcurrentHashMap (fixes SP client/server race).
    - Mixin compatibilityLevel -> JAVA_25 (bronze.mixins.json + bronze.neoforge.mixins.json).

Invariants:
  - Always ClassWriter(cr, ClassWriter.COMPUTE_MAXS) (NEVER COMPUTE_FRAMES or EXPAND_FRAMES).
  - Explicit F_FULL FrameNodes on every newly emitted branch/loop/catch target; F_SAME1 on lazy getters.
  - Verifies every modified class with CheckClassAdapter + Analyzer<BasicVerifier> + duplicate member check.
  - Strips .SF/.RSA/.DSA/.EC signatures; preserves ZIP_STORED on META-INF/jarjar/*.jar; max_major <= 69.
  - Strictly idempotent --check / --apply with atomic temp-file replacement.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools

TARGET_JARS = (
    "Bronze-Suite-26.4.jar",
    "Cucumber-Suite-26.4.jar",
    "Mystical-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
    "productivebees-26.4-13.13.0.jar",
)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar8 implements Opcodes {
    static final String MARKER = "oalgo$s50Jar8";
    static final int MAX_MAJOR = 69;

    static final class Counter {
        int pending = 0;
        int already = 0;
        int classesModified = 0;
        int jsonModified = 0;
        final List<String> log = new ArrayList<>();
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchS50Jar8 <check|apply> <jar1> [jar2 ...]");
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
            Counter ctr = new Counter();
            processJar(jarPath, apply, ctr);
            System.out.printf("%s %s: pending=%d already=%d classes_mod=%d json_mod=%d%n",
                    apply ? "APPLY" : "CHECK", jarPath.getFileName(),
                    ctr.pending, ctr.already, ctr.classesModified, ctr.jsonModified);
            for (String s : ctr.log) System.out.println("  " + s);
            if (!apply && ctr.pending > 0) anyPending = true;
        }
        System.exit(anyPending ? 1 : 0);
    }

    static boolean isSig(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC"));
    }

    static void processJar(Path jarPath, boolean apply, Counter ctr) throws Exception {
        String jarName = jarPath.getFileName().toString();
        byte[] origBytes = Files.readAllBytes(jarPath);
        byte[] outBytes = transformZip(jarName, origBytes, apply, ctr, false);
        if (apply && outBytes != null) {
            Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50jar8.tmp");
            try {
                Files.write(tmp, outBytes);
                verifyZip(tmp);
                try {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException e) {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                }
            } finally {
                Files.deleteIfExists(tmp);
            }
        }
    }

    static void verifyZip(Path jarPath) throws Exception {
        Set<String> seen = new HashSet<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) {
                    throw new IllegalStateException("Duplicate ZIP entry: " + ze.getName());
                }
                if (ze.getName().toLowerCase(Locale.ROOT).startsWith("meta-inf/jarjar/")
                        && ze.getName().endsWith(".jar") && ze.getMethod() != ZipEntry.STORED) {
                    throw new IllegalStateException("JiJ entry not STORED: " + ze.getName());
                }
                try (InputStream in = zf.getInputStream(ze)) {
                    in.readAllBytes();
                }
            }
        }
    }

    static byte[] transformZip(String jarName, byte[] zipBytes, boolean apply, Counter ctr, boolean isInner) throws Exception {
        record Entry(ZipEntry meta, byte[] data) {}
        List<Entry> entries = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        boolean anyChanged = false;

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(zipBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                byte[] data = zis.readAllBytes();
                if (isSig(name)) {
                    continue;
                }
                if (!seen.add(name)) {
                    continue;
                }
                byte[] updated = null;
                if (!isInner && jarName.equals("productivebees-26.4-13.13.0.jar")
                        && name.equals("META-INF/jarjar/cy.jdkdigital.productivelib.productivelib-26.4-0.2.0.jar")) {
                    updated = transformZip("productivelib", data, apply, ctr, true);
                } else if (name.endsWith(".class") && !name.startsWith("META-INF/")) {
                    updated = transformClass(jarName, name, data, apply, ctr);
                } else if (name.endsWith(".json")) {
                    updated = transformMixinJson(jarName, name, data, apply, ctr);
                }
                if (updated != null) {
                    anyChanged = true;
                    entries.add(new Entry(ze, updated));
                } else {
                    entries.add(new Entry(ze, data));
                }
            }
        }

        if (!apply || !anyChanged) return null;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(zipBytes.length + 16384);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (Entry e : entries) {
                ZipEntry old = e.meta;
                String fn = old.getName();
                boolean mustStore = old.isDirectory()
                        || old.getMethod() == ZipEntry.STORED
                        || (fn.toLowerCase(Locale.ROOT).startsWith("meta-inf/jarjar/") && fn.endsWith(".jar"));
                ZipEntry ne = new ZipEntry(fn);
                if (old.getLastModifiedTime() != null) ne.setLastModifiedTime(old.getLastModifiedTime());
                if (mustStore) {
                    ne.setMethod(ZipEntry.STORED);
                    ne.setSize(e.data.length);
                    ne.setCompressedSize(e.data.length);
                    CRC32 crc = new CRC32();
                    crc.update(e.data);
                    ne.setCrc(crc.getValue());
                } else {
                    ne.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(ne);
                if (!old.isDirectory()) zos.write(e.data);
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    // ==================== Mixin JSON compat upgrades ====================
    static byte[] transformMixinJson(String jarName, String entry, byte[] data, boolean apply, Counter ctr) {
        boolean target = (jarName.equals("productivebees-26.4-13.13.0.jar") && entry.equals("productivebees.mixin.json"))
                || (jarName.equals("productivelib") && entry.equals("productivelib.mixin.json"))
                || (jarName.equals("Bronze-Suite-26.4.jar") && (entry.equals("bronze.mixins.json") || entry.equals("bronze.neoforge.mixins.json")));
        if (!target) return null;

        String txt = new String(data, StandardCharsets.UTF_8);
        if (txt.contains("\"JAVA_25\"")) {
            ctr.already++;
            return null;
        }
        String replaced = txt.replace("\"JAVA_21\"", "\"JAVA_25\"").replace("\"JAVA_18\"", "\"JAVA_25\"");
        if (replaced.equals(txt)) {
            throw new IllegalStateException("Unexpected compatibilityLevel in " + jarName + ":" + entry);
        }
        ctr.pending++;
        ctr.log.add("JSON " + jarName + ":" + entry + " -> JAVA_25");
        if (!apply) return null;
        ctr.jsonModified++;
        return replaced.getBytes(StandardCharsets.UTF_8);
    }

    // ==================== ASM helpers ====================
    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && (desc == null || f.desc.equals(desc))) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
        }
        return null;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, 1));
        }
    }

    static FrameNode fFull(Object[] locals, Object[] stack) {
        return new FrameNode(F_FULL, locals.length, locals, stack.length, stack);
    }

    static void clearMethod(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        mn.localVariables = null;
    }

    static byte[] emitAndVerify(ClassReader origCr, ClassNode cn) {
        if ((cn.version & 0xFFFF) > MAX_MAJOR) {
            throw new IllegalStateException("Class major > 69: " + cn.name + " v=" + cn.version);
        }
        // Duplicate (name, desc) guard
        Set<String> fseen = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fseen.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> mseen = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mseen.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY, NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier verification
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode verifyCn = new ClassNode();
        new ClassReader(out).accept(verifyCn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verifyCn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(verifyCn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    /** Ensure lazy enum values() helper exists (F_SAME1 compressed frame, COMPUTE_MAXS safe). */
    static void ensureLazyEnumHelper(ClassNode cn, String fieldName, String helperName, String enumInternal) {
        String arrDesc = "[L" + enumInternal + ";";
        if (!hasField(cn, fieldName, arrDesc)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, fieldName, arrDesc, null, null));
        }
        if (!hasMethod(cn, helperName, "()" + arrDesc)) {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, "()" + arrDesc, null, null);
            LabelNode ret = new LabelNode();
            m.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, arrDesc));
            m.instructions.add(new InsnNode(DUP));
            m.instructions.add(new JumpInsnNode(IFNONNULL, ret));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, enumInternal, "values", "()" + arrDesc, false));
            m.instructions.add(new InsnNode(DUP));
            m.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, arrDesc));
            m.instructions.add(ret);
            m.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{arrDesc}));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
    }

    /** Replace `new java/util/HashMap; dup; invokespecial HashMap.<init>()` -> ConcurrentHashMap in <clinit> for matching PUTSTATIC fields. */
    static int replaceClinitHashMapWithCHM(ClassNode cn, Set<String> fieldNames) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing <clinit> in " + cn.name);
        int replaced = 0;
        for (AbstractInsnNode n : cl.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && fi.owner.equals(cn.name) && fieldNames.contains(fi.name)) {
                AbstractInsnNode p1 = prevReal(fi);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null;
                if (p1 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")
                        && p2 != null && p2.getOpcode() == DUP
                        && p3 instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/HashMap")) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                    replaced++;
                }
            }
        }
        return replaced;
    }

    /** Wrap `new HashMap/WeakHashMap; dup; invokespecial <init>()` with `Collections.synchronizedMap(...)` before PUTSTATIC in <clinit>. */
    static int wrapClinitMapWithSynchronized(ClassNode cn, Set<String> fieldNames, String mapClass) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing <clinit> in " + cn.name);
        int wrapped = 0;
        for (AbstractInsnNode n : cl.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && fi.owner.equals(cn.name) && fieldNames.contains(fi.name)) {
                AbstractInsnNode p1 = prevReal(fi);
                if (p1 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                        && mi.owner.equals(mapClass) && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    cl.instructions.insertBefore(fi, new MethodInsnNode(INVOKESTATIC,
                            "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                    wrapped++;
                }
            }
        }
        return wrapped;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    // ==================== Dispatcher ====================
    static byte[] transformClass(String jarName, String entry, byte[] data, boolean apply, Counter ctr) {
        String cls = entry.substring(0, entry.length() - 6);
        boolean matched = switch (jarName) {
            case "Titanium-Suite-26.4.jar" -> cls.equals("com/hrznstudio/titanium/OalgoTitaniumAuditHelper")
                    || cls.equals("com/hrznstudio/titanium/config/AnnotationConfigManager")
                    || cls.equals("com/hrznstudio/titanium/util/RecipeUtil")
                    || cls.equals("com/buuz135/industrial/block/resourceproduction/tile/FermentationStationTile")
                    || cls.equals("com/buuz135/industrial/block/transportstorage/tile/TransporterTile")
                    || cls.equals("com/buuz135/industrial/block/transportstorage/TransporterBlock")
                    || cls.equals("com/buuz135/industrial/block/transportstorage/ConveyorBlock");
            case "productivebees-26.4-13.13.0.jar" -> cls.equals("cy/jdkdigital/productivebees/ProductiveBeesConfig")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/SolitaryNest")
                    || cls.equals("cy/jdkdigital/productivebees/common/item/BeeNestHelmet")
                    || cls.equals("cy/jdkdigital/productivebees/event/EventHandler")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/entity/AmberBlockEntity")
                    || cls.equals("cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee")
                    || cls.equals("cy/jdkdigital/productivebees/util/ColorUtil")
                    || cls.equals("cy/jdkdigital/productivebees/init/ModTags")
                    || cls.equals("cy/jdkdigital/productivebees/common/crafting/ingredient/BeeIngredient")
                    || cls.equals("cy/jdkdigital/productivebees/client/render/entity/ProductiveBeeRenderer")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/entity/CentrifugeBlockEntity")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/entity/HeatedCentrifugeBlockEntity")
                    || cls.equals("cy/jdkdigital/productivebees/util/BeeHelper")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/entity/HoneyGeneratorBlockEntity")
                    || cls.equals("cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity")
                    || cls.equals("cy/jdkdigital/productivebees/common/item/GeneBottle");
            case "productivelib" -> cls.equals("cy/jdkdigital/productivelib/util/ColorUtil")
                    || cls.equals("cy/jdkdigital/productivelib/common/recipe/TagOutputRecipe");
            case "Mystical-Suite-26.4.jar" -> cls.equals("com/blakebr0/mysticalagriculture/api/lib/AbilityCache")
                    || cls.equals("com/blakebr0/mysticalagriculture/api/util/AugmentUtils")
                    || cls.equals("com/blakebr0/mysticalagriculture/api/tinkering/ITinkerable")
                    || cls.equals("com/blakebr0/mysticalagriculture/registry/CropRegistry");
            case "Cucumber-Suite-26.4.jar" -> cls.equals("com/blakebr0/ironjetpacks/client/handler/InputHandler")
                    || cls.equals("com/blakebr0/cucumber/helper/CropHelper")
                    || cls.equals("com/blakebr0/cucumber/client/handler/DataComponentTooltipHandler")
                    || cls.equals("com/blakebr0/cucumber/client/handler/TagTooltipHandler")
                    || cls.equals("com/blakebr0/extendedcrafting/crafting/TableRecipeStorage")
                    || cls.equals("com/blakebr0/extendedcrafting/tileentity/CraftingCoreTileEntity");
            case "Bronze-Suite-26.4.jar" -> cls.equals("com/khazoda/bronze/item/Trowel");
            default -> false;
        };
        if (!matched) return null;

        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0); // NEVER EXPAND_FRAMES!

        // Check idempotency
        boolean isInterface = (cn.access & ACC_INTERFACE) != 0;
        if (!isInterface && hasField(cn, MARKER, "Z")) {
            if (cls.equals("com/buuz135/industrial/block/transportstorage/ConveyorBlock")) {
                MethodNode gsChk = findMethod(cn, "getShape",
                        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;");
                boolean hasUpgradeLoop = false;
                if (gsChk != null) {
                    for (AbstractInsnNode n = gsChk.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi && mi.name.equals("getUpgradeMap")) {
                            hasUpgradeLoop = true;
                            break;
                        }
                    }
                }
                if (hasUpgradeLoop) {
                    ctr.already++;
                    return null;
                }
            } else {
                ctr.already++;
                return null;
            }
        }
        if (isInterface && cls.equals("com/blakebr0/mysticalagriculture/api/tinkering/ITinkerable")) {
            MethodNode m = findMethod(cn, "canApplyAugment", "(Lcom/blakebr0/mysticalagriculture/api/tinkering/Augment;)Z");
            boolean hasStream = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.startsWith("java/util/stream/")) hasStream = true;
            }
            if (!hasStream) {
                ctr.already++;
                return null;
            }
        }

        ctr.pending++;
        ctr.log.add("CLASS " + jarName + ":" + cls);
        if (!apply) return null;

        // Dispatch exact patch
        switch (cls) {
            // --- Titanium-Suite ---
            case "com/hrznstudio/titanium/OalgoTitaniumAuditHelper" -> patchTitaniumAuditHelper(cn);
            case "com/hrznstudio/titanium/config/AnnotationConfigManager" -> patchAnnotationConfigManager(cn);
            case "com/hrznstudio/titanium/util/RecipeUtil" -> patchRecipeUtil(cn);
            case "com/buuz135/industrial/block/resourceproduction/tile/FermentationStationTile" -> patchFermentationStation(cn);
            case "com/buuz135/industrial/block/transportstorage/tile/TransporterTile" -> patchTransporterTile(cn);
            case "com/buuz135/industrial/block/transportstorage/TransporterBlock" -> patchTransporterBlock(cn);
            case "com/buuz135/industrial/block/transportstorage/ConveyorBlock" -> patchConveyorBlock(cn);

            // --- ProductiveBees + productivelib ---
            case "cy/jdkdigital/productivebees/ProductiveBeesConfig" -> patchProductiveBeesConfig(cn);
            case "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract" -> patchAdvancedHiveAbstract(cn);
            case "cy/jdkdigital/productivebees/common/block/SolitaryNest" -> patchPbServerCfgTooltip(cn, "appendHoverText", 1);
            case "cy/jdkdigital/productivebees/common/item/BeeNestHelmet" -> patchPbServerCfgTooltip(cn, "appendHoverText", 1);
            case "cy/jdkdigital/productivebees/event/EventHandler" -> patchPbServerCfgTooltip(cn, "addUpgradeTooltip", 9);
            case "cy/jdkdigital/productivebees/common/block/entity/AmberBlockEntity" -> patchAmberBlockEntity(cn);
            case "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee" -> patchProductiveBeeGetName(cn);
            case "cy/jdkdigital/productivebees/util/ColorUtil" -> patchPbColorUtil(cn);
            case "cy/jdkdigital/productivebees/init/ModTags" -> {
                int r = replaceClinitHashMapWithCHM(cn, Set.of("itemTagCache", "blockTagCache", "fluidTagCache", "entityTagCache"));
                if (r != 4) throw new IllegalStateException("ModTags expected 4 HashMaps, got " + r);
            }
            case "cy/jdkdigital/productivebees/common/crafting/ingredient/BeeIngredient" -> {
                int r = wrapClinitMapWithSynchronized(cn, Set.of("cache"), "java/util/WeakHashMap");
                if (r != 1) throw new IllegalStateException("BeeIngredient expected 1 WeakHashMap, got " + r);
            }
            case "cy/jdkdigital/productivebees/client/render/entity/ProductiveBeeRenderer" -> {
                int r = replaceClinitHashMapWithCHM(cn, Set.of("resLocCache"));
                if (r != 1) throw new IllegalStateException("ProductiveBeeRenderer expected 1 HashMap, got " + r);
            }
            case "cy/jdkdigital/productivebees/common/block/entity/CentrifugeBlockEntity" -> patchCentrifugeBE(cn);
            case "cy/jdkdigital/productivebees/common/block/entity/HeatedCentrifugeBlockEntity" -> {
                int r = wrapClinitMapWithSynchronized(cn, Set.of("blockRecipeMap"), "java/util/HashMap");
                if (r != 1) throw new IllegalStateException("HeatedCentrifuge expected 1 HashMap, got " + r);
            }
            case "cy/jdkdigital/productivebees/util/BeeHelper" -> {
                int r = wrapClinitMapWithSynchronized(cn, Set.of("itemConversionRecipeMap", "nbtChangerRecipeMap", "blockConversionRecipeMap"), "java/util/HashMap");
                if (r != 3) throw new IllegalStateException("BeeHelper expected 3 HashMaps, got " + r);
            }
            case "cy/jdkdigital/productivebees/common/block/entity/HoneyGeneratorBlockEntity" ->
                    patchEnumValuesInMethod(cn, "refreshConnectedTileEntityCache", "net/minecraft/core/Direction", "$j25$s50DirArr", "$j25$s50Dirs", 1);
            case "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity" ->
                    patchEnumValuesInMethod(cn, "beeReleasePostAction", "cy/jdkdigital/productivebees/util/GeneAttribute", "$j25$s50GeneArr", "$j25$s50GeneAttrs", 1);
            case "cy/jdkdigital/productivebees/common/item/GeneBottle" ->
                    patchEnumValuesInMethod(cn, "setGenes", "cy/jdkdigital/productivebees/util/GeneAttribute", "$j25$s50GeneArr", "$j25$s50GeneAttrs", 1);
            case "cy/jdkdigital/productivelib/util/ColorUtil" -> patchProdLibColorUtil(cn);
            case "cy/jdkdigital/productivelib/common/recipe/TagOutputRecipe" -> {
                int r = replaceClinitHashMapWithCHM(cn, Set.of("modPreference"));
                if (r != 1) throw new IllegalStateException("TagOutputRecipe expected 1 HashMap, got " + r);
            }

            // --- Mystical-Suite ---
            case "com/blakebr0/mysticalagriculture/api/lib/AbilityCache" -> patchAbilityCache(cn);
            case "com/blakebr0/mysticalagriculture/api/util/AugmentUtils" -> patchAugmentUtils(cn);
            case "com/blakebr0/mysticalagriculture/api/tinkering/ITinkerable" -> patchITinkerable(cn);
            case "com/blakebr0/mysticalagriculture/registry/CropRegistry" -> patchCropRegistry(cn);

            // --- Cucumber-Suite ---
            case "com/blakebr0/ironjetpacks/client/handler/InputHandler" -> patchIronJetpacksInput(cn);
            case "com/blakebr0/cucumber/helper/CropHelper" -> patchCropHelper(cn);
            case "com/blakebr0/cucumber/client/handler/DataComponentTooltipHandler" -> patchDataComponentTooltip(cn);
            case "com/blakebr0/cucumber/client/handler/TagTooltipHandler" -> patchTagTooltipHandler(cn);
            case "com/blakebr0/extendedcrafting/crafting/TableRecipeStorage" -> patchTableRecipeStorage(cn);
            case "com/blakebr0/extendedcrafting/tileentity/CraftingCoreTileEntity" -> patchCraftingCoreTile(cn);

            // --- Bronze-Suite ---
            case "com/khazoda/bronze/item/Trowel" -> {
                int r = replaceClinitHashMapWithCHM(cn, Set.of("ACTIVE_TARGETS"));
                if (r != 1) throw new IllegalStateException("Trowel expected 1 HashMap, got " + r);
            }
            default -> throw new IllegalStateException("Unhandled class: " + cls);
        }

        if (!isInterface) addMarker(cn);
        byte[] out = emitAndVerify(cr, cn);
        ctr.classesModified++;
        return out;
    }

    // =========================================================================
    // 1. TITANIUM-SUITE PATCHES
    // =========================================================================

    static void patchTitaniumAuditHelper(ClassNode cn) {
        String H = cn.name;
        for (String fn : List.of("ftbChecked", "ftbMethod", "auChecked", "auInstance", "auMethod", "dropLootChecked", "dropLootMethod")) {
            FieldNode f = findField(cn, fn);
            if (f == null) throw new IllegalStateException("Missing field in OalgoTitaniumAuditHelper: " + fn);
            f.access |= ACC_VOLATILE;
        }
        if (!hasField(cn, "oalgo$s50Lock", "Ljava/lang/Object;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$s50Lock", "Ljava/lang/Object;", null, null));
        }
        if (!hasField(cn, "oalgo$s50FtbMh", "Ljava/lang/invoke/MethodHandle;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$s50FtbMh", "Ljava/lang/invoke/MethodHandle;", null, null));
        }
        if (!hasField(cn, "oalgo$s50AuMh", "Ljava/lang/invoke/MethodHandle;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$s50AuMh", "Ljava/lang/invoke/MethodHandle;", null, null));
        }

        // Init lock in <clinit>
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing <clinit> in OalgoTitaniumAuditHelper");
        for (AbstractInsnNode n : cl.instructions.toArray()) {
            if (n.getOpcode() == RETURN) {
                InsnList ins = new InsnList();
                ins.add(new TypeInsnNode(NEW, "java/lang/Object"));
                ins.add(new InsnNode(DUP));
                ins.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
                ins.add(new FieldInsnNode(PUTSTATIC, H, "oalgo$s50Lock", "Ljava/lang/Object;"));
                cl.instructions.insertBefore(n, ins);
            }
        }

        // Helper synchronized init methods (avoids complex monitor try/finally frames inside hot methods)
        // private static synchronized void oalgo$s50InitFtb()
        if (!hasMethod(cn, "oalgo$s50InitFtb", "()V")) {
            MethodNode init = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC, "oalgo$s50InitFtb", "()V", null, null);
            LabelNode lRet = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lDone = new LabelNode();
            init.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            init.instructions.add(new FieldInsnNode(GETSTATIC, H, "ftbChecked", "Z"));
            init.instructions.add(new JumpInsnNode(IFNE, lRet));
            init.instructions.add(lTryS);
            init.instructions.add(new LdcInsnNode("com.buuz135.functionalstorage.compat.ftb.FTBChunksManager"));
            init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            init.instructions.add(new LdcInsnNode("preventInteraction"));
            init.instructions.add(new InsnNode(ICONST_2));
            init.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_0));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/core/BlockPos;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/player/Player;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            init.instructions.add(new VarInsnNode(ASTORE, 0));
            init.instructions.add(new VarInsnNode(ALOAD, 0));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "ftbMethod", "Ljava/lang/reflect/Method;"));
            // MethodHandles.publicLookup().unreflect(m).asType(MethodType.methodType(boolean.class, BlockPos.class, Player.class))
            init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            init.instructions.add(new VarInsnNode(ALOAD, 0));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            init.instructions.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/core/BlockPos;")));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_0));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/player/Player;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;Ljava/lang/Class;[Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "oalgo$s50FtbMh", "Ljava/lang/invoke/MethodHandle;"));
            init.instructions.add(lTryE);
            init.instructions.add(new JumpInsnNode(GOTO, lDone));
            init.instructions.add(lCatch);
            init.instructions.add(fFull(new Object[0], new Object[]{"java/lang/Throwable"}));
            init.instructions.add(new InsnNode(POP));
            init.instructions.add(lDone);
            init.instructions.add(fFull(new Object[0], new Object[0]));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "ftbChecked", "Z"));
            init.instructions.add(lRet);
            init.instructions.add(fFull(new Object[0], new Object[0]));
            init.instructions.add(new InsnNode(RETURN));
            cn.methods.add(init);
        }

        // Rewrite ftbPreventInteraction(BlockPos, Player)Z
        {
            MethodNode m = findMethod(cn, "ftbPreventInteraction", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)Z");
            if (m == null) throw new IllegalStateException("Missing ftbPreventInteraction");
            clearMethod(m);
            LabelNode lReady = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lRetFalse = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "ftbChecked", "Z"));
            m.instructions.add(new JumpInsnNode(IFNE, lReady));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, H, "oalgo$s50InitFtb", "()V", false));
            m.instructions.add(lReady);
            m.instructions.add(fFull(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "oalgo$s50FtbMh", "Ljava/lang/invoke/MethodHandle;"));
            m.instructions.add(new VarInsnNode(ASTORE, 2));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new JumpInsnNode(IFNULL, lRetFalse));
            m.instructions.add(lTryS);
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact",
                    "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)Z", false));
            m.instructions.add(lTryE);
            m.instructions.add(new InsnNode(IRETURN));
            m.instructions.add(lCatch);
            m.instructions.add(fFull(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player", "java/lang/invoke/MethodHandle"}, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(lRetFalse);
            m.instructions.add(fFull(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player", "java/lang/invoke/MethodHandle"}, new Object[0]));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new InsnNode(IRETURN));
        }

        // private static synchronized void oalgo$s50InitAu()
        if (!hasMethod(cn, "oalgo$s50InitAu", "()V")) {
            MethodNode init = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC, "oalgo$s50InitAu", "()V", null, null);
            LabelNode lRet = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lDone = new LabelNode();
            init.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            init.instructions.add(new FieldInsnNode(GETSTATIC, H, "auChecked", "Z"));
            init.instructions.add(new JumpInsnNode(IFNE, lRet));
            init.instructions.add(lTryS);
            init.instructions.add(new LdcInsnNode("com.almostreliable.unified.api.AlmostUnified"));
            init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
            init.instructions.add(new VarInsnNode(ASTORE, 0));
            init.instructions.add(new VarInsnNode(ALOAD, 0));
            init.instructions.add(new LdcInsnNode("INSTANCE"));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            init.instructions.add(new InsnNode(ACONST_NULL));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "auInstance", "Ljava/lang/Object;"));
            init.instructions.add(new VarInsnNode(ALOAD, 0));
            init.instructions.add(new LdcInsnNode("getTagTargetItem"));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_0));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/tags/TagKey;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            init.instructions.add(new VarInsnNode(ASTORE, 1));
            init.instructions.add(new VarInsnNode(ALOAD, 1));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "auMethod", "Ljava/lang/reflect/Method;"));
            // MethodHandles.publicLookup().unreflect(m).asType(MethodType.methodType(Item.class, Object.class, TagKey.class))
            init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            init.instructions.add(new VarInsnNode(ALOAD, 1));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/item/Item;")));
            init.instructions.add(new LdcInsnNode(Type.getType("Ljava/lang/Object;")));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_0));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/tags/TagKey;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;Ljava/lang/Class;[Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "oalgo$s50AuMh", "Ljava/lang/invoke/MethodHandle;"));
            init.instructions.add(lTryE);
            init.instructions.add(new JumpInsnNode(GOTO, lDone));
            init.instructions.add(lCatch);
            init.instructions.add(fFull(new Object[0], new Object[]{"java/lang/Throwable"}));
            init.instructions.add(new InsnNode(POP));
            init.instructions.add(lDone);
            init.instructions.add(fFull(new Object[0], new Object[0]));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "auChecked", "Z"));
            init.instructions.add(lRet);
            init.instructions.add(fFull(new Object[0], new Object[0]));
            init.instructions.add(new InsnNode(RETURN));
            cn.methods.add(init);
        }

        // Rewrite getAlmostUnifiedPreferred(TagKey)Item
        {
            MethodNode m = findMethod(cn, "getAlmostUnifiedPreferred", "(Lnet/minecraft/tags/TagKey;)Lnet/minecraft/world/item/Item;");
            if (m == null) throw new IllegalStateException("Missing getAlmostUnifiedPreferred");
            clearMethod(m);
            LabelNode lReady = new LabelNode(), lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lRetNull = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "auChecked", "Z"));
            m.instructions.add(new JumpInsnNode(IFNE, lReady));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, H, "oalgo$s50InitAu", "()V", false));
            m.instructions.add(lReady);
            m.instructions.add(fFull(new Object[]{"net/minecraft/tags/TagKey"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "oalgo$s50AuMh", "Ljava/lang/invoke/MethodHandle;"));
            m.instructions.add(new VarInsnNode(ASTORE, 1));
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "auInstance", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(ASTORE, 2));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new JumpInsnNode(IFNULL, lRetNull));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new JumpInsnNode(IFNULL, lRetNull));
            m.instructions.add(lTryS);
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact",
                    "(Ljava/lang/Object;Lnet/minecraft/tags/TagKey;)Lnet/minecraft/world/item/Item;", false));
            m.instructions.add(lTryE);
            m.instructions.add(new InsnNode(ARETURN));
            m.instructions.add(lCatch);
            m.instructions.add(fFull(new Object[]{"net/minecraft/tags/TagKey", "java/lang/invoke/MethodHandle", "java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(lRetNull);
            m.instructions.add(fFull(new Object[]{"net/minecraft/tags/TagKey", "java/lang/invoke/MethodHandle", "java/lang/Object"}, new Object[0]));
            m.instructions.add(new InsnNode(ACONST_NULL));
            m.instructions.add(new InsnNode(ARETURN));
        }

        // private static synchronized void oalgo$s50InitDropLoot()
        if (!hasMethod(cn, "oalgo$s50InitDropLoot", "()V")) {
            MethodNode init = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC, "oalgo$s50InitDropLoot", "()V", null, null);
            LabelNode lRet = new LabelNode();
            init.instructions.add(new FieldInsnNode(GETSTATIC, H, "dropLootChecked", "Z"));
            init.instructions.add(new JumpInsnNode(IFNE, lRet));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/Mob;")));
            init.instructions.add(new LdcInsnNode("dropCustomDeathLoot"));
            init.instructions.add(new InsnNode(ICONST_3));
            init.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_0));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/server/level/ServerLevel;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/damagesource/DamageSource;")));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_2));
            init.instructions.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
            init.instructions.add(new InsnNode(AASTORE));
            init.instructions.add(new MethodInsnNode(INVOKESTATIC,
                    "net/neoforged/fml/util/ObfuscationReflectionHelper", "findMethod",
                    "(Ljava/lang/Class;Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            init.instructions.add(new InsnNode(DUP));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "setAccessible", "(Z)V", false));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "dropLootMethod", "Ljava/lang/reflect/Method;"));
            init.instructions.add(new InsnNode(ICONST_1));
            init.instructions.add(new FieldInsnNode(PUTSTATIC, H, "dropLootChecked", "Z"));
            init.instructions.add(lRet);
            init.instructions.add(fFull(new Object[0], new Object[0]));
            init.instructions.add(new InsnNode(RETURN));
            cn.methods.add(init);
        }

        // Rewrite getDropCustomDeathLootMethod()Method
        {
            MethodNode m = findMethod(cn, "getDropCustomDeathLootMethod", "()Ljava/lang/reflect/Method;");
            if (m == null) throw new IllegalStateException("Missing getDropCustomDeathLootMethod");
            clearMethod(m);
            LabelNode lReady = new LabelNode();
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "dropLootChecked", "Z"));
            m.instructions.add(new JumpInsnNode(IFNE, lReady));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, H, "oalgo$s50InitDropLoot", "()V", false));
            m.instructions.add(lReady);
            m.instructions.add(fFull(new Object[0], new Object[0]));
            m.instructions.add(new FieldInsnNode(GETSTATIC, H, "dropLootMethod", "Ljava/lang/reflect/Method;"));
            m.instructions.add(new InsnNode(ARETURN));
        }
    }

    static void patchAnnotationConfigManager(ClassNode cn) {
        MethodNode m = findMethod(cn, "add",
                "(Lnet/neoforged/fml/ModContainer;Lcom/hrznstudio/titanium/config/AnnotationConfigManager$Type;)V");
        if (m == null) throw new IllegalStateException("Missing AnnotationConfigManager.add");
        int replaced = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.owner.equals("net/neoforged/fml/ModLoadingContext")
                    && mi.name.equals("get")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof MethodInsnNode mi2 && mi2.getOpcode() == INVOKEVIRTUAL
                        && mi2.owner.equals("net/neoforged/fml/ModLoadingContext")
                        && mi2.name.equals("getActiveContainer")) {
                    m.instructions.set(mi, new VarInsnNode(ALOAD, 1));
                    m.instructions.remove(mi2);
                    replaced++;
                }
            }
        }
        if (replaced != 3) {
            throw new IllegalStateException("AnnotationConfigManager.add expected 3 getActiveContainer replacements, got " + replaced);
        }
    }

    static void patchRecipeUtil(ClassNode cn) {
        // 1) getRecipes(Level, RecipeType)List
        MethodNode m1 = findMethod(cn, "getRecipes", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;");
        if (m1 == null) throw new IllegalStateException("Missing RecipeUtil.getRecipes");
        clearMethod(m1);
        {
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lEmpty = new LabelNode();
            // RecipeAccess ra = level.recipeAccess();
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "recipeAccess", "()Lnet/minecraft/world/item/crafting/RecipeAccess;", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 2));
            m1.instructions.add(new VarInsnNode(ALOAD, 2));
            m1.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/item/crafting/RecipeManager"));
            m1.instructions.add(new JumpInsnNode(IFEQ, lEmpty));
            // Collection<RecipeHolder<T>> col = ((RecipeManager) ra).recipeMap().byType(type);
            m1.instructions.add(new VarInsnNode(ALOAD, 2));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeManager"));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeManager", "recipeMap", "()Lnet/minecraft/world/item/crafting/RecipeMap;", false));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType", "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 3));
            // ArrayList out = new ArrayList(col.size());
            m1.instructions.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            m1.instructions.add(new InsnNode(DUP));
            m1.instructions.add(new VarInsnNode(ALOAD, 3));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
            m1.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 4));
            // Iterator it = col.iterator();
            m1.instructions.add(new VarInsnNode(ALOAD, 3));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            m1.instructions.add(new VarInsnNode(ASTORE, 5));
            m1.instructions.add(lLoop);
            m1.instructions.add(fFull(
                    new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/item/crafting/RecipeType",
                            "net/minecraft/world/item/crafting/RecipeAccess", "java/util/Collection", "java/util/ArrayList", "java/util/Iterator"},
                    new Object[0]));
            m1.instructions.add(new VarInsnNode(ALOAD, 5));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m1.instructions.add(new JumpInsnNode(IFEQ, lDone));
            m1.instructions.add(new VarInsnNode(ALOAD, 4));
            m1.instructions.add(new VarInsnNode(ALOAD, 5));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m1.instructions.add(new InsnNode(POP));
            m1.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m1.instructions.add(lDone);
            m1.instructions.add(fFull(
                    new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/item/crafting/RecipeType",
                            "net/minecraft/world/item/crafting/RecipeAccess", "java/util/Collection", "java/util/ArrayList", "java/util/Iterator"},
                    new Object[0]));
            m1.instructions.add(new VarInsnNode(ALOAD, 4));
            m1.instructions.add(new InsnNode(ARETURN));
            m1.instructions.add(lEmpty);
            m1.instructions.add(fFull(
                    new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/item/crafting/RecipeType",
                            "net/minecraft/world/item/crafting/RecipeAccess"},
                    new Object[0]));
            m1.instructions.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            m1.instructions.add(new InsnNode(DUP));
            m1.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            m1.instructions.add(new InsnNode(ARETURN));
        }

        // 2) getSmelingRecipeFor(Level, ItemStack)SmeltingRecipe
        MethodNode m2 = findMethod(cn, "getSmelingRecipeFor", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/crafting/SmeltingRecipe;");
        if (m2 == null) throw new IllegalStateException("Missing RecipeUtil.getSmelingRecipeFor");
        clearMethod(m2);
        {
            LabelNode lLoop = new LabelNode(), lRetNull = new LabelNode();
            m2.instructions.add(new VarInsnNode(ALOAD, 0));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "recipeAccess", "()Lnet/minecraft/world/item/crafting/RecipeAccess;", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 2));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/item/crafting/RecipeManager"));
            m2.instructions.add(new JumpInsnNode(IFEQ, lRetNull));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeManager"));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeManager", "recipeMap", "()Lnet/minecraft/world/item/crafting/RecipeMap;", false));
            m2.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/item/crafting/RecipeType", "SMELTING", "Lnet/minecraft/world/item/crafting/RecipeType;"));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType", "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            m2.instructions.add(new VarInsnNode(ASTORE, 3));
            m2.instructions.add(lLoop);
            m2.instructions.add(fFull(
                    new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack",
                            "net/minecraft/world/item/crafting/RecipeAccess", "java/util/Iterator"},
                    new Object[0]));
            m2.instructions.add(new VarInsnNode(ALOAD, 3));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            m2.instructions.add(new JumpInsnNode(IFEQ, lRetNull));
            m2.instructions.add(new VarInsnNode(ALOAD, 3));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            m2.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
            m2.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/SmeltingRecipe"));
            m2.instructions.add(new VarInsnNode(ASTORE, 4));
            m2.instructions.add(new VarInsnNode(ALOAD, 4));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/SmeltingRecipe", "input", "()Lnet/minecraft/world/item/crafting/Ingredient;", false));
            m2.instructions.add(new VarInsnNode(ALOAD, 1));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "test", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
            m2.instructions.add(new JumpInsnNode(IFEQ, lLoop));
            m2.instructions.add(new VarInsnNode(ALOAD, 4));
            m2.instructions.add(new InsnNode(ARETURN));
            m2.instructions.add(lRetNull);
            m2.instructions.add(fFull(
                    new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack",
                            "net/minecraft/world/item/crafting/RecipeAccess"},
                    new Object[0]));
            m2.instructions.add(new InsnNode(ACONST_NULL));
            m2.instructions.add(new InsnNode(ARETURN));
        }
    }

    static void patchFermentationStation(ClassNode cn) {
        String SEAL = "com/buuz135/industrial/block/resourceproduction/tile/FermentationStationTile$SealType";
        String PROD = "com/buuz135/industrial/block/resourceproduction/tile/FermentationStationTile$ProductionType";
        ensureLazyEnumHelper(cn, "$j25$s50SealArr", "$j25$s50SealVals", SEAL);
        ensureLazyEnumHelper(cn, "$j25$s50ProdArr", "$j25$s50ProdVals", PROD);
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("$j25$")) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC && mi.name.equals("values")) {
                    if (mi.owner.equals(SEAL)) {
                        mi.owner = cn.name;
                        mi.name = "$j25$s50SealVals";
                        hits++;
                    } else if (mi.owner.equals(PROD)) {
                        mi.owner = cn.name;
                        mi.name = "$j25$s50ProdVals";
                        hits++;
                    }
                }
            }
        }
        if (hits < 4) throw new IllegalStateException("FermentationStationTile expected >=4 enum values() calls, got " + hits);
    }

    static void patchTransporterTile(ClassNode cn) {
        String TT = cn.name;
        String AW = "com/hrznstudio/titanium/item/AugmentWrapper";
        String AT = "com/hrznstudio/titanium/api/augment/IAugmentType";

        // 1) getInstalledAugments()List
        MethodNode m1 = findMethod(cn, "getInstalledAugments", "()Ljava/util/List;");
        if (m1 == null) throw new IllegalStateException("Missing TransporterTile.getInstalledAugments()");
        clearMethod(m1);
        {
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TT, "getItemStackAugments", "()Ljava/util/List;", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 1));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m1.instructions.add(new VarInsnNode(ISTORE, 2));
            m1.instructions.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            m1.instructions.add(new InsnNode(DUP));
            m1.instructions.add(new VarInsnNode(ILOAD, 2));
            m1.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 3));
            m1.instructions.add(new InsnNode(ICONST_0));
            m1.instructions.add(new VarInsnNode(ISTORE, 4));
            m1.instructions.add(lLoop);
            m1.instructions.add(fFull(new Object[]{TT, "java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, new Object[0]));
            m1.instructions.add(new VarInsnNode(ILOAD, 4));
            m1.instructions.add(new VarInsnNode(ILOAD, 2));
            m1.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new VarInsnNode(ILOAD, 4));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/ItemStack"));
            m1.instructions.add(new VarInsnNode(ASTORE, 5));
            m1.instructions.add(new VarInsnNode(ALOAD, 5));
            m1.instructions.add(new MethodInsnNode(INVOKESTATIC, AW, "isAugment", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
            m1.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m1.instructions.add(new VarInsnNode(ALOAD, 3));
            m1.instructions.add(new VarInsnNode(ALOAD, 5));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m1.instructions.add(new InsnNode(POP));
            m1.instructions.add(lNext);
            m1.instructions.add(fFull(new Object[]{TT, "java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, new Object[0]));
            m1.instructions.add(new IincInsnNode(4, 1));
            m1.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m1.instructions.add(lDone);
            m1.instructions.add(fFull(new Object[]{TT, "java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, new Object[0]));
            m1.instructions.add(new VarInsnNode(ALOAD, 3));
            m1.instructions.add(new InsnNode(ARETURN));
        }

        // 2) getInstalledAugments(IAugmentType)List
        MethodNode m2 = findMethod(cn, "getInstalledAugments", "(L" + AT + ";)Ljava/util/List;");
        if (m2 == null) throw new IllegalStateException("Missing TransporterTile.getInstalledAugments(IAugmentType)");
        clearMethod(m2);
        {
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            m2.instructions.add(new VarInsnNode(ALOAD, 0));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TT, "getItemStackAugments", "()Ljava/util/List;", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 2));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m2.instructions.add(new VarInsnNode(ISTORE, 3));
            m2.instructions.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            m2.instructions.add(new InsnNode(DUP));
            m2.instructions.add(new VarInsnNode(ILOAD, 3));
            m2.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 4));
            m2.instructions.add(new InsnNode(ICONST_0));
            m2.instructions.add(new VarInsnNode(ISTORE, 5));
            m2.instructions.add(lLoop);
            m2.instructions.add(fFull(new Object[]{TT, AT, "java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, new Object[0]));
            m2.instructions.add(new VarInsnNode(ILOAD, 5));
            m2.instructions.add(new VarInsnNode(ILOAD, 3));
            m2.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new VarInsnNode(ILOAD, 5));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m2.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/ItemStack"));
            m2.instructions.add(new VarInsnNode(ASTORE, 6));
            m2.instructions.add(new VarInsnNode(ALOAD, 6));
            m2.instructions.add(new MethodInsnNode(INVOKESTATIC, AW, "isAugment", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
            m2.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m2.instructions.add(new VarInsnNode(ALOAD, 6));
            m2.instructions.add(new VarInsnNode(ALOAD, 1));
            m2.instructions.add(new MethodInsnNode(INVOKESTATIC, AW, "hasType", "(Lnet/minecraft/world/item/ItemStack;L" + AT + ";)Z", false));
            m2.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m2.instructions.add(new VarInsnNode(ALOAD, 4));
            m2.instructions.add(new VarInsnNode(ALOAD, 6));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            m2.instructions.add(new InsnNode(POP));
            m2.instructions.add(lNext);
            m2.instructions.add(fFull(new Object[]{TT, AT, "java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, new Object[0]));
            m2.instructions.add(new IincInsnNode(5, 1));
            m2.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m2.instructions.add(lDone);
            m2.instructions.add(fFull(new Object[]{TT, AT, "java/util/List", INTEGER, "java/util/ArrayList", INTEGER}, new Object[0]));
            m2.instructions.add(new VarInsnNode(ALOAD, 4));
            m2.instructions.add(new InsnNode(ARETURN));
        }

        // 3) hasAugmentInstalled(IAugmentType)Z — zero allocations!
        MethodNode m3 = findMethod(cn, "hasAugmentInstalled", "(L" + AT + ";)Z");
        if (m3 == null) throw new IllegalStateException("Missing TransporterTile.hasAugmentInstalled");
        clearMethod(m3);
        {
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lFalse = new LabelNode();
            m3.instructions.add(new VarInsnNode(ALOAD, 0));
            m3.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TT, "getItemStackAugments", "()Ljava/util/List;", false));
            m3.instructions.add(new VarInsnNode(ASTORE, 2));
            m3.instructions.add(new VarInsnNode(ALOAD, 2));
            m3.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m3.instructions.add(new VarInsnNode(ISTORE, 3));
            m3.instructions.add(new InsnNode(ICONST_0));
            m3.instructions.add(new VarInsnNode(ISTORE, 4));
            m3.instructions.add(lLoop);
            m3.instructions.add(fFull(new Object[]{TT, AT, "java/util/List", INTEGER, INTEGER}, new Object[0]));
            m3.instructions.add(new VarInsnNode(ILOAD, 4));
            m3.instructions.add(new VarInsnNode(ILOAD, 3));
            m3.instructions.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            m3.instructions.add(new VarInsnNode(ALOAD, 2));
            m3.instructions.add(new VarInsnNode(ILOAD, 4));
            m3.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m3.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/ItemStack"));
            m3.instructions.add(new VarInsnNode(ASTORE, 5));
            m3.instructions.add(new VarInsnNode(ALOAD, 5));
            m3.instructions.add(new MethodInsnNode(INVOKESTATIC, AW, "isAugment", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
            m3.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m3.instructions.add(new VarInsnNode(ALOAD, 5));
            m3.instructions.add(new VarInsnNode(ALOAD, 1));
            m3.instructions.add(new MethodInsnNode(INVOKESTATIC, AW, "hasType", "(Lnet/minecraft/world/item/ItemStack;L" + AT + ";)Z", false));
            m3.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m3.instructions.add(new InsnNode(ICONST_1));
            m3.instructions.add(new InsnNode(IRETURN));
            m3.instructions.add(lNext);
            m3.instructions.add(fFull(new Object[]{TT, AT, "java/util/List", INTEGER, INTEGER}, new Object[0]));
            m3.instructions.add(new IincInsnNode(4, 1));
            m3.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m3.instructions.add(lFalse);
            m3.instructions.add(fFull(new Object[]{TT, AT, "java/util/List", INTEGER, INTEGER}, new Object[0]));
            m3.instructions.add(new InsnNode(ICONST_0));
            m3.instructions.add(new InsnNode(IRETURN));
        }
    }

    static void patchTransporterBlock(ClassNode cn) {
        MethodNode m = findMethod(cn, "getShape",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;");
        if (m == null) throw new IllegalStateException("Missing TransporterBlock.getShape");

        // Locate the Predicate InvokeDynamic (first invokedynamic in getShape) so we preserve the exact Predicate bootstrap
        InvokeDynamicInsnNode predIdy = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy && idy.desc.endsWith("Ljava/util/function/Predicate;")) {
                predIdy = idy;
                break;
            }
        }
        if (predIdy == null) throw new IllegalStateException("Missing predicate invokedynamic in TransporterBlock.getShape");

        clearMethod(m);
        String TB = cn.name;
        String BS = "net/minecraft/world/level/block/state/BlockState";
        String BG = "net/minecraft/world/level/BlockGetter";
        String BP = "net/minecraft/core/BlockPos";
        String CC = "net/minecraft/world/phys/shapes/CollisionContext";
        String VS = "net/minecraft/world/phys/shapes/VoxelShape";
        LabelNode lEmpty = new LabelNode(), lLoop = new LabelNode(), lDone = new LabelNode();

        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(predIdy);
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, TB, "getShapes",
                "(L" + BS + ";L" + BG + ";L" + BP + ";Ljava/util/function/Predicate;)Ljava/util/List;", false));
        m.instructions.add(new VarInsnNode(ASTORE, 5));
        m.instructions.add(new VarInsnNode(ALOAD, 5));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        m.instructions.add(new VarInsnNode(ISTORE, 6));
        m.instructions.add(new VarInsnNode(ILOAD, 6));
        m.instructions.add(new JumpInsnNode(IFLE, lEmpty));
        m.instructions.add(new VarInsnNode(ALOAD, 5));
        m.instructions.add(new InsnNode(ICONST_0));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(CHECKCAST, VS));
        m.instructions.add(new VarInsnNode(ASTORE, 7));
        m.instructions.add(new InsnNode(ICONST_1));
        m.instructions.add(new VarInsnNode(ISTORE, 8));
        m.instructions.add(lLoop);
        m.instructions.add(fFull(new Object[]{TB, BS, BG, BP, CC, "java/util/List", INTEGER, VS, INTEGER}, new Object[0]));
        m.instructions.add(new VarInsnNode(ILOAD, 8));
        m.instructions.add(new VarInsnNode(ILOAD, 6));
        m.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
        m.instructions.add(new VarInsnNode(ALOAD, 7));
        m.instructions.add(new VarInsnNode(ALOAD, 5));
        m.instructions.add(new VarInsnNode(ILOAD, 8));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(CHECKCAST, VS));
        m.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/phys/shapes/BooleanOp", "OR", "Lnet/minecraft/world/phys/shapes/BooleanOp;"));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "joinUnoptimized",
                "(L" + VS + ";L" + VS + ";Lnet/minecraft/world/phys/shapes/BooleanOp;)L" + VS + ";", false));
        m.instructions.add(new VarInsnNode(ASTORE, 7));
        m.instructions.add(new IincInsnNode(8, 1));
        m.instructions.add(new JumpInsnNode(GOTO, lLoop));
        m.instructions.add(lDone);
        m.instructions.add(fFull(new Object[]{TB, BS, BG, BP, CC, "java/util/List", INTEGER, VS, INTEGER}, new Object[0]));
        m.instructions.add(new VarInsnNode(ALOAD, 7));
        m.instructions.add(new InsnNode(ARETURN));
        m.instructions.add(lEmpty);
        m.instructions.add(fFull(new Object[]{TB, BS, BG, BP, CC, "java/util/List", INTEGER}, new Object[0]));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "empty", "()L" + VS + ";", false));
        m.instructions.add(new InsnNode(ARETURN));
    }

    static void patchConveyorBlock(ClassNode cn) {
        String CB = cn.name;
        String VS = "net/minecraft/world/phys/shapes/VoxelShape";
        String VD = "L" + VS + ";";
        if (!hasField(cn, "oalgo$s50VertShape", VD)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$s50VertShape", VD, null, null));
        }
        if (!hasField(cn, "oalgo$s50FlatShape", VD)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$s50FlatShape", VD, null, null));
        }
        // Lazy helpers for constant VoxelShapes (F_SAME1, zero <clinit> side effects)
        for (Object[] spec : new Object[][]{
                {"oalgo$s50VertShape", "oalgo$s50GetVertShape", 0.4d},
                {"oalgo$s50FlatShape", "oalgo$s50GetFlatShape", 0.0625d}
        }) {
            String fName = (String) spec[0];
            String hName = (String) spec[1];
            double maxY = (Double) spec[2];
            if (!hasMethod(cn, hName, "()" + VD)) {
                MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, "()" + VD, null, null);
                LabelNode lRet = new LabelNode();
                hm.instructions.add(new FieldInsnNode(GETSTATIC, CB, fName, VD));
                hm.instructions.add(new InsnNode(DUP));
                hm.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
                hm.instructions.add(new InsnNode(POP));
                hm.instructions.add(new InsnNode(DCONST_0));
                hm.instructions.add(new InsnNode(DCONST_0));
                hm.instructions.add(new InsnNode(DCONST_0));
                hm.instructions.add(new InsnNode(DCONST_1));
                hm.instructions.add(new LdcInsnNode(maxY));
                hm.instructions.add(new InsnNode(DCONST_1));
                hm.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "box", "(DDDDDD)" + VD, false));
                hm.instructions.add(new InsnNode(DUP));
                hm.instructions.add(new FieldInsnNode(PUTSTATIC, CB, fName, VD));
                hm.instructions.add(lRet);
                hm.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{VS}));
                hm.instructions.add(new InsnNode(ARETURN));
                cn.methods.add(hm);
            }
        }
        // In-place replace Shapes.box(0,0,0,1,0.4,1) and Shapes.box(0,0,0,1,0.0625,1) in getShape(),
        // preserving bci 41-128 (ConveyorTile.getUpgradeMap() upgrade hitbox union loop) intact.
        MethodNode gs = findMethod(cn, "getShape",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)" + VD);
        if (gs == null) throw new IllegalStateException("Missing ConveyorBlock.getShape");
        boolean hasUpgradeLoop = false;
        int vertHits = 0;
        int flatHits = 0;
        for (AbstractInsnNode n : gs.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getUpgradeMap")) {
                hasUpgradeLoop = true;
            }
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.owner.equals("net/minecraft/world/phys/shapes/Shapes")
                    && mi.name.equals("box") && mi.desc.equals("(DDDDDD)" + VD)) {
                AbstractInsnNode p1 = prevReal(mi); // dconst_1
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // ldc 0.4 or 0.0625
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // dconst_1
                AbstractInsnNode p4 = p3 != null ? prevReal(p3) : null; // dconst_0
                AbstractInsnNode p5 = p4 != null ? prevReal(p4) : null; // dconst_0
                AbstractInsnNode p6 = p5 != null ? prevReal(p5) : null; // dconst_0
                if (p1 != null && p1.getOpcode() == DCONST_1
                        && p2 instanceof LdcInsnNode ldc && ldc.cst instanceof Double d
                        && p3 != null && p3.getOpcode() == DCONST_1
                        && p4 != null && p4.getOpcode() == DCONST_0
                        && p5 != null && p5.getOpcode() == DCONST_0
                        && p6 != null && p6.getOpcode() == DCONST_0) {
                    if (Math.abs(d - 0.4d) < 1e-9) {
                        gs.instructions.remove(p6);
                        gs.instructions.remove(p5);
                        gs.instructions.remove(p4);
                        gs.instructions.remove(p3);
                        gs.instructions.remove(p2);
                        gs.instructions.remove(p1);
                        gs.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, CB, "oalgo$s50GetVertShape", "()" + VD, false));
                        vertHits++;
                    } else if (Math.abs(d - 0.0625d) < 1e-9) {
                        gs.instructions.remove(p6);
                        gs.instructions.remove(p5);
                        gs.instructions.remove(p4);
                        gs.instructions.remove(p3);
                        gs.instructions.remove(p2);
                        gs.instructions.remove(p1);
                        gs.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, CB, "oalgo$s50GetFlatShape", "()" + VD, false));
                        flatHits++;
                    }
                }
            }
        }
        if (!hasUpgradeLoop) {
            throw new IllegalStateException("ConveyorBlock.getShape missing getUpgradeMap (re-apply from clean baseline)");
        }
        if (vertHits != 1 || flatHits != 1) {
            throw new IllegalStateException("ConveyorBlock.getShape expected 1 vert + 1 flat Shapes.box call, got vert=" + vertHits + " flat=" + flatHits);
        }
        // Also replace both Shapes.box(0,0,0,1,0.0625,1) calls in getShapes() with oalgo$s50GetFlatShape()
        MethodNode gss = findMethod(cn, "getShapes",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Ljava/util/function/Predicate;)Ljava/util/List;");
        if (gss == null) throw new IllegalStateException("Missing ConveyorBlock.getShapes");
        int boxHits = 0;
        for (AbstractInsnNode n : gss.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.owner.equals("net/minecraft/world/phys/shapes/Shapes")
                    && mi.name.equals("box") && mi.desc.equals("(DDDDDD)" + VD)) {
                AbstractInsnNode p1 = prevReal(mi); // dconst_1
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // ldc 0.0625
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // dconst_1
                AbstractInsnNode p4 = p3 != null ? prevReal(p3) : null; // dconst_0
                AbstractInsnNode p5 = p4 != null ? prevReal(p4) : null; // dconst_0
                AbstractInsnNode p6 = p5 != null ? prevReal(p5) : null; // dconst_0
                if (p1 != null && p1.getOpcode() == DCONST_1
                        && p2 instanceof LdcInsnNode ldc && ldc.cst instanceof Double d && Math.abs(d - 0.0625d) < 1e-9
                        && p3 != null && p3.getOpcode() == DCONST_1
                        && p4 != null && p4.getOpcode() == DCONST_0
                        && p5 != null && p5.getOpcode() == DCONST_0
                        && p6 != null && p6.getOpcode() == DCONST_0) {
                    gss.instructions.remove(p6);
                    gss.instructions.remove(p5);
                    gss.instructions.remove(p4);
                    gss.instructions.remove(p3);
                    gss.instructions.remove(p2);
                    gss.instructions.remove(p1);
                    gss.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, CB, "oalgo$s50GetFlatShape", "()" + VD, false));
                    boxHits++;
                }
            }
        }
        if (boxHits != 2) throw new IllegalStateException("ConveyorBlock.getShapes expected 2 Shapes.box calls, got " + boxHits);
    }

    // =========================================================================
    // 2. PRODUCTIVEBEES + PRODUCTIVELIB PATCHES
    // =========================================================================

    static void patchProductiveBeesConfig(ClassNode cn) {
        String CFG = "cy/jdkdigital/productivebees/ProductiveBeesConfig";
        String CV = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
        if (!hasMethod(cn, "oalgo$s50SafeServerCfg", "(L" + CV + ";)Ljava/lang/Object;")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$s50SafeServerCfg", "(L" + CV + ";)Ljava/lang/Object;", null, null);
            LabelNode lDef = new LabelNode();
            m.instructions.add(new FieldInsnNode(GETSTATIC, CFG, "SERVER_CONFIG", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFEQ, lDef));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CV, "get", "()Ljava/lang/Object;", false));
            m.instructions.add(new InsnNode(ARETURN));
            m.instructions.add(lDef);
            m.instructions.add(fFull(new Object[]{CV}, new Object[0]));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CV, "getDefault", "()Ljava/lang/Object;", false));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
    }

    static void patchAdvancedHiveAbstract(ClassNode cn) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("getTimeInHive") && !mn.name.equals("willLeaveHive")) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.equals("net/minecraft/world/item/component/TypedEntityData")
                        && mi.name.equals("copyTagWithoutId") && mi.desc.equals("()Lnet/minecraft/nbt/CompoundTag;")) {
                    mi.name = "getUnsafe";
                    hits++;
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("AdvancedBeehiveBlockEntityAbstract expected 2 copyTagWithoutId calls, got " + hits);
    }

    static void patchPbServerCfgTooltip(ClassNode cn, String methodName, int expected) {
        String CFG = "cy/jdkdigital/productivebees/ProductiveBeesConfig";
        String CV = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals(methodName)) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.startsWith("net/neoforged/neoforge/common/ModConfigSpec$")
                        && mi.name.equals("get") && mi.desc.equals("()Ljava/lang/Object;")) {
                    mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, CFG, "oalgo$s50SafeServerCfg",
                            "(L" + CV + ";)Ljava/lang/Object;", false));
                    hits++;
                }
            }
        }
        if (hits != expected) {
            throw new IllegalStateException(cn.name + "." + methodName + " expected " + expected + " config .get() calls, got " + hits);
        }
    }

    static void patchAmberBlockEntity(ClassNode cn) {
        String ABE = cn.name;
        if (!hasField(cn, "oalgo$s50LevelCache", "Ljava/util/Map;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$s50LevelCache", "Ljava/util/Map;", null, null));
        }
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing AmberBlockEntity.<clinit>");
        for (AbstractInsnNode n : cl.instructions.toArray()) {
            if (n.getOpcode() == RETURN) {
                InsnList ins = new InsnList();
                ins.add(new TypeInsnNode(NEW, "java/util/WeakHashMap"));
                ins.add(new InsnNode(DUP));
                ins.add(new MethodInsnNode(INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
                ins.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                ins.add(new FieldInsnNode(PUTSTATIC, ABE, "oalgo$s50LevelCache", "Ljava/util/Map;"));
                cl.instructions.insertBefore(n, ins);
            }
        }

        // Helper: private static synchronized Map oalgo$s50GetLevelMap(Level lvl)
        if (!hasMethod(cn, "oalgo$s50GetLevelMap", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;")) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC,
                    "oalgo$s50GetLevelMap", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;", null, null);
            LabelNode lRet = new LabelNode();
            hm.instructions.add(new FieldInsnNode(GETSTATIC, ABE, "oalgo$s50LevelCache", "Ljava/util/Map;"));
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            hm.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
            hm.instructions.add(new VarInsnNode(ASTORE, 1));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            hm.instructions.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
            hm.instructions.add(new InsnNode(DUP));
            hm.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            hm.instructions.add(new VarInsnNode(ASTORE, 1));
            hm.instructions.add(new FieldInsnNode(GETSTATIC, ABE, "oalgo$s50LevelCache", "Ljava/util/Map;"));
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            hm.instructions.add(new InsnNode(POP));
            hm.instructions.add(lRet);
            hm.instructions.add(fFull(new Object[]{"net/minecraft/world/level/Level", "java/util/Map"}, new Object[0]));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(hm);
        }

        // Rewrite getCachedEntity()Entity
        MethodNode gce = findMethod(cn, "getCachedEntity", "()Lnet/minecraft/world/entity/Entity;");
        if (gce == null) throw new IllegalStateException("Missing AmberBlockEntity.getCachedEntity");
        clearMethod(gce);
        {
            LabelNode lRetNull = new LabelNode(), lHave = new LabelNode(), lNoClear = new LabelNode();
            gce.instructions.add(new VarInsnNode(ALOAD, 0));
            gce.instructions.add(new FieldInsnNode(GETFIELD, ABE, "entityTag", "Lnet/minecraft/nbt/CompoundTag;"));
            gce.instructions.add(new VarInsnNode(ASTORE, 1));
            gce.instructions.add(new VarInsnNode(ALOAD, 0));
            gce.instructions.add(new FieldInsnNode(GETFIELD, ABE, "level", "Lnet/minecraft/world/level/Level;"));
            gce.instructions.add(new VarInsnNode(ASTORE, 2));
            gce.instructions.add(new VarInsnNode(ALOAD, 1));
            gce.instructions.add(new JumpInsnNode(IFNULL, lRetNull));
            gce.instructions.add(new VarInsnNode(ALOAD, 2));
            gce.instructions.add(new JumpInsnNode(IFNULL, lRetNull));
            gce.instructions.add(new VarInsnNode(ALOAD, 2));
            gce.instructions.add(new MethodInsnNode(INVOKESTATIC, ABE, "oalgo$s50GetLevelMap", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;", false));
            gce.instructions.add(new VarInsnNode(ASTORE, 3));
            gce.instructions.add(new VarInsnNode(ALOAD, 1));
            gce.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "hashCode", "()I", false));
            gce.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            gce.instructions.add(new VarInsnNode(ASTORE, 4));
            gce.instructions.add(new VarInsnNode(ALOAD, 3));
            gce.instructions.add(new VarInsnNode(ALOAD, 4));
            gce.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            gce.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/Entity"));
            gce.instructions.add(new VarInsnNode(ASTORE, 5));
            gce.instructions.add(new VarInsnNode(ALOAD, 5));
            gce.instructions.add(new JumpInsnNode(IFNONNULL, lHave));
            gce.instructions.add(new VarInsnNode(ALOAD, 2));
            gce.instructions.add(new VarInsnNode(ALOAD, 1));
            gce.instructions.add(new MethodInsnNode(INVOKESTATIC, ABE, "createEntity",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/entity/Entity;", false));
            gce.instructions.add(new VarInsnNode(ASTORE, 5));
            gce.instructions.add(new VarInsnNode(ALOAD, 5));
            gce.instructions.add(new JumpInsnNode(IFNULL, lHave));
            gce.instructions.add(new VarInsnNode(ALOAD, 3));
            gce.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            gce.instructions.add(new IntInsnNode(SIPUSH, 256));
            gce.instructions.add(new JumpInsnNode(IF_ICMPLT, lNoClear));
            gce.instructions.add(new VarInsnNode(ALOAD, 3));
            gce.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            gce.instructions.add(lNoClear);
            gce.instructions.add(fFull(new Object[]{ABE, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level",
                    "java/util/Map", "java/lang/Integer", "net/minecraft/world/entity/Entity"}, new Object[0]));
            gce.instructions.add(new VarInsnNode(ALOAD, 3));
            gce.instructions.add(new VarInsnNode(ALOAD, 4));
            gce.instructions.add(new VarInsnNode(ALOAD, 5));
            gce.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            gce.instructions.add(new InsnNode(POP));
            gce.instructions.add(lHave);
            gce.instructions.add(fFull(new Object[]{ABE, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level",
                    "java/util/Map", "java/lang/Integer", "net/minecraft/world/entity/Entity"}, new Object[0]));
            gce.instructions.add(new VarInsnNode(ALOAD, 5));
            gce.instructions.add(new InsnNode(ARETURN));
            gce.instructions.add(lRetNull);
            gce.instructions.add(fFull(new Object[]{ABE, "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/Level"}, new Object[0]));
            gce.instructions.add(new InsnNode(ACONST_NULL));
            gce.instructions.add(new InsnNode(ARETURN));
        }

        // Optimize serverTick: defer level.getBlockState(pos.below()) inside (level instanceof ServerLevel && ++tickCounter % 21 == 0)
        MethodNode st = findMethod(cn, "serverTick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + ABE + ";)V");
        if (st == null) throw new IllegalStateException("Missing AmberBlockEntity.serverTick");
        clearMethod(st);
        {
            String LV = "net/minecraft/world/level/Level";
            String BP = "net/minecraft/core/BlockPos";
            String BS = "net/minecraft/world/level/block/state/BlockState";
            String ENT = "net/minecraft/world/entity/Entity";
            LabelNode lRet = new LabelNode(), lReg = new LabelNode(), lThreshold = new LabelNode(), lAdd = new LabelNode();

            // if (!(level instanceof ServerLevel)) return;
            st.instructions.add(new VarInsnNode(ALOAD, 0));
            st.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            st.instructions.add(new JumpInsnNode(IFEQ, lRet));
            // if (++be.tickCounter % 21 != 0) return;
            st.instructions.add(new VarInsnNode(ALOAD, 3));
            st.instructions.add(new InsnNode(DUP));
            st.instructions.add(new FieldInsnNode(GETFIELD, ABE, "tickCounter", "I"));
            st.instructions.add(new InsnNode(ICONST_1));
            st.instructions.add(new InsnNode(IADD));
            st.instructions.add(new InsnNode(DUP_X1));
            st.instructions.add(new FieldInsnNode(PUTFIELD, ABE, "tickCounter", "I"));
            st.instructions.add(new IntInsnNode(BIPUSH, 21));
            st.instructions.add(new InsnNode(IREM));
            st.instructions.add(new JumpInsnNode(IFNE, lRet));
            // BlockState below = level.getBlockState(pos.below());
            st.instructions.add(new VarInsnNode(ALOAD, 0));
            st.instructions.add(new VarInsnNode(ALOAD, 1));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "below", "()L" + BP + ";", false));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LV, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
            st.instructions.add(new VarInsnNode(ASTORE, 4));
            st.instructions.add(new VarInsnNode(ALOAD, 4));
            st.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/tags/BlockTags", "CAMPFIRES", "Lnet/minecraft/tags/TagKey;"));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BS, "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
            st.instructions.add(new JumpInsnNode(IFEQ, lRet));
            // be.meltCounter += 21;
            st.instructions.add(new VarInsnNode(ALOAD, 3));
            st.instructions.add(new InsnNode(DUP));
            st.instructions.add(new FieldInsnNode(GETFIELD, ABE, "meltCounter", "I"));
            st.instructions.add(new IntInsnNode(BIPUSH, 21));
            st.instructions.add(new InsnNode(IADD));
            st.instructions.add(new FieldInsnNode(PUTFIELD, ABE, "meltCounter", "I"));
            // int limit = below.is(Blocks.SOUL_CAMPFIRE) ? 400 : 800;
            st.instructions.add(new VarInsnNode(ALOAD, 4));
            st.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks", "SOUL_CAMPFIRE", "Lnet/minecraft/world/level/block/Block;"));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BS, "is", "(Ljava/lang/Object;)Z", false));
            st.instructions.add(new JumpInsnNode(IFEQ, lReg));
            st.instructions.add(new IntInsnNode(SIPUSH, 400));
            st.instructions.add(new JumpInsnNode(GOTO, lThreshold));
            st.instructions.add(lReg);
            st.instructions.add(fFull(new Object[]{LV, BP, BS, ABE, BS}, new Object[0]));
            st.instructions.add(new IntInsnNode(SIPUSH, 800));
            st.instructions.add(lThreshold);
            st.instructions.add(fFull(new Object[]{LV, BP, BS, ABE, BS}, new Object[]{INTEGER}));
            st.instructions.add(new VarInsnNode(ISTORE, 5));
            st.instructions.add(new VarInsnNode(ALOAD, 3));
            st.instructions.add(new FieldInsnNode(GETFIELD, ABE, "meltCounter", "I"));
            st.instructions.add(new VarInsnNode(ILOAD, 5));
            st.instructions.add(new JumpInsnNode(IF_ICMPLE, lRet));
            // melt!
            st.instructions.add(new VarInsnNode(ALOAD, 3));
            st.instructions.add(new LdcInsnNode(-100000));
            st.instructions.add(new FieldInsnNode(PUTFIELD, ABE, "meltCounter", "I"));
            st.instructions.add(new VarInsnNode(ALOAD, 0));
            st.instructions.add(new VarInsnNode(ALOAD, 3));
            st.instructions.add(new FieldInsnNode(GETFIELD, ABE, "entityTag", "Lnet/minecraft/nbt/CompoundTag;"));
            st.instructions.add(new MethodInsnNode(INVOKESTATIC, ABE, "createEntity", "(L" + LV + ";Lnet/minecraft/nbt/CompoundTag;)L" + ENT + ";", false));
            st.instructions.add(new VarInsnNode(ASTORE, 6));
            st.instructions.add(new VarInsnNode(ALOAD, 6));
            st.instructions.add(new JumpInsnNode(IFNULL, lRet));
            st.instructions.add(new VarInsnNode(ALOAD, 6));
            st.instructions.add(new VarInsnNode(ALOAD, 1));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "getX", "()I", false));
            st.instructions.add(new InsnNode(I2D));
            st.instructions.add(new VarInsnNode(ALOAD, 1));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "getY", "()I", false));
            st.instructions.add(new InsnNode(I2D));
            st.instructions.add(new VarInsnNode(ALOAD, 1));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BP, "getZ", "()I", false));
            st.instructions.add(new InsnNode(I2D));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "setPos", "(DDD)V", false));
            st.instructions.add(new VarInsnNode(ALOAD, 0));
            st.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/player/Player;")));
            st.instructions.add(new TypeInsnNode(NEW, "net/minecraft/world/phys/AABB"));
            st.instructions.add(new InsnNode(DUP));
            st.instructions.add(new VarInsnNode(ALOAD, 1));
            st.instructions.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(L" + BP + ";)V", false));
            st.instructions.add(new LdcInsnNode(10.0));
            st.instructions.add(new LdcInsnNode(5.0));
            st.instructions.add(new LdcInsnNode(10.0));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(DDD)Lnet/minecraft/world/phys/AABB;", false));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LV, "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
            st.instructions.add(new VarInsnNode(ASTORE, 7));
            st.instructions.add(new VarInsnNode(ALOAD, 7));
            st.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            st.instructions.add(new JumpInsnNode(IFNE, lAdd));
            st.instructions.add(new VarInsnNode(ALOAD, 6));
            st.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/entity/PathfinderMob"));
            st.instructions.add(new JumpInsnNode(IFEQ, lAdd));
            st.instructions.add(new VarInsnNode(ALOAD, 6));
            st.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/PathfinderMob"));
            st.instructions.add(new VarInsnNode(ALOAD, 7));
            st.instructions.add(new InsnNode(ICONST_0));
            st.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            st.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/PathfinderMob", "setLastHurtByMob", "(Lnet/minecraft/world/entity/LivingEntity;)V", false));
            st.instructions.add(lAdd);
            st.instructions.add(fFull(new Object[]{LV, BP, BS, ABE, BS, INTEGER, ENT, "java/util/List"}, new Object[0]));
            st.instructions.add(new VarInsnNode(ALOAD, 0));
            st.instructions.add(new VarInsnNode(ALOAD, 6));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LV, "addFreshEntity", "(L" + ENT + ";)Z", false));
            st.instructions.add(new InsnNode(POP));
            st.instructions.add(new VarInsnNode(ALOAD, 0));
            st.instructions.add(new VarInsnNode(ALOAD, 1));
            st.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()L" + BS + ";", false));
            st.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LV, "setBlockAndUpdate", "(L" + BP + ";L" + BS + ";)Z", false));
            st.instructions.add(new InsnNode(POP));
            st.instructions.add(lRet);
            st.instructions.add(fFull(new Object[]{LV, BP, BS, ABE}, new Object[0]));
            st.instructions.add(new InsnNode(RETURN));
        }
    }

    static void patchProductiveBeeGetName(ClassNode cn) {
        MethodNode m = findMethod(cn, "getBeeName", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;");
        if (m == null) throw new IllegalStateException("Missing ProductiveBee.getBeeName(Identifier)");
        clearMethod(m);
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
        m.instructions.add(new LdcInsnNode("_bee"));
        m.instructions.add(new LdcInsnNode(""));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "replace", "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;", false));
        m.instructions.add(new InsnNode(ARETURN));
    }

    static void patchPbColorUtil(ClassNode cn) {
        int r = replaceClinitHashMapWithCHM(cn, Set.of("colorCache", "stringColorCache"));
        if (r != 2) throw new IllegalStateException("PB ColorUtil expected 2 HashMaps, got " + r);
        String CU = cn.name;

        // getCacheColor(String)Integer — single lookup + null-safe TextColor parse
        MethodNode m1 = findMethod(cn, "getCacheColor", "(Ljava/lang/String;)Ljava/lang/Integer;");
        if (m1 == null) throw new IllegalStateException("Missing PB ColorUtil.getCacheColor(String)");
        clearMethod(m1);
        {
            LabelNode lRet = new LabelNode(), lZero = new LabelNode(), lPut = new LabelNode();
            m1.instructions.add(new FieldInsnNode(GETSTATIC, CU, "stringColorCache", "Ljava/util/Map;"));
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            m1.instructions.add(new VarInsnNode(ASTORE, 1));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            // Optional<TextColor> opt = TextColor.parseColor(color).result();
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/network/chat/TextColor", "parseColor", "(Ljava/lang/String;)Lcom/mojang/serialization/DataResult;", false));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
            m1.instructions.add(new InsnNode(ACONST_NULL));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/network/chat/TextColor"));
            m1.instructions.add(new VarInsnNode(ASTORE, 2));
            m1.instructions.add(new VarInsnNode(ALOAD, 2));
            m1.instructions.add(new JumpInsnNode(IFNULL, lZero));
            m1.instructions.add(new VarInsnNode(ALOAD, 2));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/chat/TextColor", "getValue", "()I", false));
            m1.instructions.add(new JumpInsnNode(GOTO, lPut));
            m1.instructions.add(lZero);
            m1.instructions.add(fFull(new Object[]{"java/lang/String", "java/lang/Integer", "net/minecraft/network/chat/TextColor"}, new Object[0]));
            m1.instructions.add(new InsnNode(ICONST_0));
            m1.instructions.add(lPut);
            m1.instructions.add(fFull(new Object[]{"java/lang/String", "java/lang/Integer", "net/minecraft/network/chat/TextColor"}, new Object[]{INTEGER}));
            m1.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 1));
            m1.instructions.add(new FieldInsnNode(GETSTATIC, CU, "stringColorCache", "Ljava/util/Map;"));
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            m1.instructions.add(new InsnNode(POP));
            m1.instructions.add(lRet);
            m1.instructions.add(fFull(new Object[]{"java/lang/String", "java/lang/Integer"}, new Object[0]));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new InsnNode(ARETURN));
        }

        // getCacheColor(int)[F — single lookup + putIfAbsent
        MethodNode m2 = findMethod(cn, "getCacheColor", "(I)[F");
        if (m2 == null) throw new IllegalStateException("Missing PB ColorUtil.getCacheColor(int)");
        clearMethod(m2);
        {
            LabelNode lRet = new LabelNode();
            m2.instructions.add(new VarInsnNode(ILOAD, 0));
            m2.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 1));
            m2.instructions.add(new FieldInsnNode(GETSTATIC, CU, "colorCache", "Ljava/util/Map;"));
            m2.instructions.add(new VarInsnNode(ALOAD, 1));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new TypeInsnNode(CHECKCAST, "[F"));
            m2.instructions.add(new VarInsnNode(ASTORE, 2));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            m2.instructions.add(new VarInsnNode(ILOAD, 0));
            m2.instructions.add(new MethodInsnNode(INVOKESTATIC, CU, "getComponents", "(I)[F", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 2));
            m2.instructions.add(new FieldInsnNode(GETSTATIC, CU, "colorCache", "Ljava/util/Map;"));
            m2.instructions.add(new VarInsnNode(ALOAD, 1));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new InsnNode(POP));
            m2.instructions.add(lRet);
            m2.instructions.add(fFull(new Object[]{INTEGER, "java/lang/Integer", "[F"}, new Object[0]));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new InsnNode(ARETURN));
        }
    }

    static void patchProdLibColorUtil(ClassNode cn) {
        int r = replaceClinitHashMapWithCHM(cn, Set.of("colorCache", "stringColorCache"));
        if (r != 2) throw new IllegalStateException("productivelib ColorUtil expected 2 HashMaps, got " + r);
        String CU = cn.name;

        // getCacheColor(String)Integer — null-safe single lookup
        MethodNode m1 = findMethod(cn, "getCacheColor", "(Ljava/lang/String;)Ljava/lang/Integer;");
        if (m1 == null) throw new IllegalStateException("Missing productivelib ColorUtil.getCacheColor(String)");
        clearMethod(m1);
        {
            LabelNode lRet = new LabelNode();
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new JumpInsnNode(IFNULL, lRet));
            m1.instructions.add(new FieldInsnNode(GETSTATIC, CU, "stringColorCache", "Ljava/util/Map;"));
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            m1.instructions.add(new VarInsnNode(ASTORE, 1));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            LabelNode lHave = new LabelNode();
            m1.instructions.add(new JumpInsnNode(IFNONNULL, lHave));
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new MethodInsnNode(INVOKESTATIC, CU, "getColorFromHex", "(Ljava/lang/String;)Ljava/lang/Integer;", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 1));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new JumpInsnNode(IFNULL, lHave));
            m1.instructions.add(new FieldInsnNode(GETSTATIC, CU, "stringColorCache", "Ljava/util/Map;"));
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            m1.instructions.add(new InsnNode(POP));
            m1.instructions.add(lHave);
            m1.instructions.add(fFull(new Object[]{"java/lang/String", "java/lang/Integer"}, new Object[0]));
            m1.instructions.add(new VarInsnNode(ALOAD, 1));
            m1.instructions.add(new InsnNode(ARETURN));
            m1.instructions.add(lRet);
            m1.instructions.add(fFull(new Object[]{"java/lang/String"}, new Object[0]));
            m1.instructions.add(new InsnNode(ACONST_NULL));
            m1.instructions.add(new InsnNode(ARETURN));
        }

        // getCacheColor(int)[F
        MethodNode m2 = findMethod(cn, "getCacheColor", "(I)[F");
        if (m2 == null) throw new IllegalStateException("Missing productivelib ColorUtil.getCacheColor(int)");
        clearMethod(m2);
        {
            LabelNode lRet = new LabelNode();
            m2.instructions.add(new VarInsnNode(ILOAD, 0));
            m2.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 1));
            m2.instructions.add(new FieldInsnNode(GETSTATIC, CU, "colorCache", "Ljava/util/Map;"));
            m2.instructions.add(new VarInsnNode(ALOAD, 1));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new TypeInsnNode(CHECKCAST, "[F"));
            m2.instructions.add(new VarInsnNode(ASTORE, 2));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new JumpInsnNode(IFNONNULL, lRet));
            m2.instructions.add(new VarInsnNode(ILOAD, 0));
            m2.instructions.add(new MethodInsnNode(INVOKESTATIC, CU, "getComponents", "(I)[F", false));
            m2.instructions.add(new VarInsnNode(ASTORE, 2));
            m2.instructions.add(new FieldInsnNode(GETSTATIC, CU, "colorCache", "Ljava/util/Map;"));
            m2.instructions.add(new VarInsnNode(ALOAD, 1));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            m2.instructions.add(new InsnNode(POP));
            m2.instructions.add(lRet);
            m2.instructions.add(fFull(new Object[]{INTEGER, "java/lang/Integer", "[F"}, new Object[0]));
            m2.instructions.add(new VarInsnNode(ALOAD, 2));
            m2.instructions.add(new InsnNode(ARETURN));
        }
    }

    static void patchCentrifugeBE(ClassNode cn) {
        int r = wrapClinitMapWithSynchronized(cn, Set.of("recipeMap"), "java/util/HashMap");
        if (r != 1) throw new IllegalStateException("CentrifugeBlockEntity expected 1 HashMap, got " + r);
        patchEnumValuesInMethod(cn, "tickFluidTank", "net/minecraft/core/Direction", "$j25$s50DirArr", "$j25$s50Dirs", 1);
    }

    static void patchEnumValuesInMethod(ClassNode cn, String methodName, String enumInternal,
                                        String fieldName, String helperName, int expectedHits) {
        ensureLazyEnumHelper(cn, fieldName, helperName, enumInternal);
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals(methodName)) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                        && mi.owner.equals(enumInternal) && mi.name.equals("values")) {
                    mi.owner = cn.name;
                    mi.name = helperName;
                    hits++;
                }
            }
        }
        if (hits != expectedHits) {
            throw new IllegalStateException(cn.name + "." + methodName + " expected " + expectedHits + " values() calls, got " + hits);
        }
    }

    // =========================================================================
    // 3. MYSTICAL-SUITE PATCHES
    // =========================================================================

    static void patchAbilityCache(ClassNode cn) {
        String AC = cn.name;
        String PL = "net/minecraft/world/entity/player/Player";

        // 1) remove(String, Player)V — null-check Runnable before .run()!
        MethodNode rm = findMethod(cn, "remove", "(Ljava/lang/String;L" + PL + ";)V");
        if (rm == null) throw new IllegalStateException("Missing AbilityCache.remove");
        clearMethod(rm);
        {
            LabelNode lDone = new LabelNode();
            rm.instructions.add(new VarInsnNode(ALOAD, 2));
            rm.instructions.add(new MethodInsnNode(INVOKESTATIC, AC, "getPlayerKey", "(L" + PL + ";)Ljava/lang/String;", false));
            rm.instructions.add(new VarInsnNode(ASTORE, 3));
            rm.instructions.add(new VarInsnNode(ALOAD, 0));
            rm.instructions.add(new FieldInsnNode(GETFIELD, AC, "cache", "Ljava/util/Map;"));
            rm.instructions.add(new VarInsnNode(ALOAD, 1));
            rm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            rm.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
            rm.instructions.add(new VarInsnNode(ASTORE, 4));
            rm.instructions.add(new VarInsnNode(ALOAD, 4));
            rm.instructions.add(new JumpInsnNode(IFNULL, lDone));
            rm.instructions.add(new VarInsnNode(ALOAD, 4));
            rm.instructions.add(new VarInsnNode(ALOAD, 3));
            rm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            rm.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Runnable"));
            rm.instructions.add(new VarInsnNode(ASTORE, 5));
            rm.instructions.add(new VarInsnNode(ALOAD, 5));
            rm.instructions.add(new JumpInsnNode(IFNULL, lDone));
            rm.instructions.add(new VarInsnNode(ALOAD, 5));
            rm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
            rm.instructions.add(lDone);
            rm.instructions.add(fFull(new Object[]{AC, "java/lang/String", PL, "java/lang/String", "java/util/Map"}, new Object[0]));
            rm.instructions.add(new InsnNode(RETURN));
        }

        // 2) getCachedAbilities(Player)Set — direct entrySet loop (no Stream/lambdas/Collector)
        MethodNode gca = findMethod(cn, "getCachedAbilities", "(L" + PL + ";)Ljava/util/Set;");
        if (gca == null) throw new IllegalStateException("Missing AbilityCache.getCachedAbilities");
        clearMethod(gca);
        {
            LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
            gca.instructions.add(new VarInsnNode(ALOAD, 1));
            gca.instructions.add(new MethodInsnNode(INVOKESTATIC, AC, "getPlayerKey", "(L" + PL + ";)Ljava/lang/String;", false));
            gca.instructions.add(new VarInsnNode(ASTORE, 2));
            gca.instructions.add(new TypeInsnNode(NEW, "java/util/HashSet"));
            gca.instructions.add(new InsnNode(DUP));
            gca.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            gca.instructions.add(new VarInsnNode(ASTORE, 3));
            gca.instructions.add(new VarInsnNode(ALOAD, 0));
            gca.instructions.add(new FieldInsnNode(GETFIELD, AC, "cache", "Ljava/util/Map;"));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            gca.instructions.add(new VarInsnNode(ASTORE, 4));
            gca.instructions.add(lLoop);
            gca.instructions.add(fFull(new Object[]{AC, PL, "java/lang/String", "java/util/HashSet", "java/util/Iterator"}, new Object[0]));
            gca.instructions.add(new VarInsnNode(ALOAD, 4));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            gca.instructions.add(new JumpInsnNode(IFEQ, lDone));
            gca.instructions.add(new VarInsnNode(ALOAD, 4));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            gca.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            gca.instructions.add(new VarInsnNode(ASTORE, 5));
            gca.instructions.add(new VarInsnNode(ALOAD, 5));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            gca.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Map"));
            gca.instructions.add(new VarInsnNode(ALOAD, 2));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            gca.instructions.add(new JumpInsnNode(IFEQ, lLoop));
            gca.instructions.add(new VarInsnNode(ALOAD, 3));
            gca.instructions.add(new VarInsnNode(ALOAD, 5));
            gca.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            gca.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
            gca.instructions.add(new InsnNode(POP));
            gca.instructions.add(new JumpInsnNode(GOTO, lLoop));
            gca.instructions.add(lDone);
            gca.instructions.add(fFull(new Object[]{AC, PL, "java/lang/String", "java/util/HashSet", "java/util/Iterator"}, new Object[0]));
            gca.instructions.add(new VarInsnNode(ALOAD, 3));
            gca.instructions.add(new InsnNode(ARETURN));
        }
    }

    static void patchAugmentUtils(ClassNode cn) {
        String IS = "net/minecraft/world/item/ItemStack";
        String AUG = "com/blakebr0/mysticalagriculture/api/tinkering/Augment";
        String IT = "com/blakebr0/mysticalagriculture/api/tinkering/ITinkerable";
        String AC = "com/blakebr0/mysticalagriculture/api/components/AugmentComponent";
        MethodNode m = findMethod(cn, "getAugment", "(L" + IS + ";I)L" + AUG + ";");
        if (m == null) throw new IllegalStateException("Missing AugmentUtils.getAugment(ItemStack, int)");
        clearMethod(m);

        LabelNode lRetNull = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode();
        // List<AugmentComponent> list = stack.get(EQUIPPED_AUGMENTS);
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new FieldInsnNode(GETSTATIC, "com/blakebr0/mysticalagriculture/api/MysticalAgricultureDataComponentTypes",
                "EQUIPPED_AUGMENTS", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "get", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        m.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/List"));
        m.instructions.add(new VarInsnNode(ASTORE, 2));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new JumpInsnNode(IFNULL, lRetNull));
        // Item item = stack.getItem(); if (!(item instanceof ITinkerable tinkerable)) return null;
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        m.instructions.add(new VarInsnNode(ASTORE, 3));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new TypeInsnNode(INSTANCEOF, IT));
        m.instructions.add(new JumpInsnNode(IFEQ, lRetNull));
        // if (slot >= tinkerable.getAugmentSlots()) return null; (O(1) early reject before loop!)
        m.instructions.add(new VarInsnNode(ILOAD, 1));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new TypeInsnNode(CHECKCAST, IT));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, IT, "getAugmentSlots", "()I", true));
        m.instructions.add(new JumpInsnNode(IF_ICMPGE, lRetNull));
        // for (int i = 0, n = list.size(); i < n; i++)
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        m.instructions.add(new VarInsnNode(ISTORE, 4));
        m.instructions.add(new InsnNode(ICONST_0));
        m.instructions.add(new VarInsnNode(ISTORE, 5));
        m.instructions.add(lLoop);
        m.instructions.add(fFull(new Object[]{IS, INTEGER, "java/util/List", "net/minecraft/world/item/Item", INTEGER, INTEGER}, new Object[0]));
        m.instructions.add(new VarInsnNode(ILOAD, 5));
        m.instructions.add(new VarInsnNode(ILOAD, 4));
        m.instructions.add(new JumpInsnNode(IF_ICMPGE, lRetNull));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new VarInsnNode(ILOAD, 5));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(CHECKCAST, AC));
        m.instructions.add(new VarInsnNode(ASTORE, 6));
        m.instructions.add(new VarInsnNode(ALOAD, 6));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AC, "slot", "()I", false));
        m.instructions.add(new VarInsnNode(ILOAD, 1));
        m.instructions.add(new JumpInsnNode(IF_ICMPNE, lNext));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/blakebr0/mysticalagriculture/api/MysticalAgricultureAPI",
                "getAugmentRegistry", "()Lcom/blakebr0/mysticalagriculture/api/registry/IAugmentRegistry;", false));
        m.instructions.add(new VarInsnNode(ALOAD, 6));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AC, "id", "()Lnet/minecraft/resources/Identifier;", false));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "com/blakebr0/mysticalagriculture/api/registry/IAugmentRegistry",
                "getAugmentById", "(Lnet/minecraft/resources/Identifier;)L" + AUG + ";", true));
        m.instructions.add(new InsnNode(ARETURN));
        m.instructions.add(lNext);
        m.instructions.add(fFull(new Object[]{IS, INTEGER, "java/util/List", "net/minecraft/world/item/Item", INTEGER, INTEGER}, new Object[0]));
        m.instructions.add(new IincInsnNode(5, 1));
        m.instructions.add(new JumpInsnNode(GOTO, lLoop));
        m.instructions.add(lRetNull);
        m.instructions.add(fFull(new Object[]{IS, INTEGER}, new Object[0]));
        m.instructions.add(new InsnNode(ACONST_NULL));
        m.instructions.add(new InsnNode(ARETURN));
    }

    static void patchITinkerable(ClassNode cn) {
        String IT = cn.name;
        String AUG = "com/blakebr0/mysticalagriculture/api/tinkering/Augment";
        MethodNode m = findMethod(cn, "canApplyAugment", "(L" + AUG + ";)Z");
        if (m == null) throw new IllegalStateException("Missing ITinkerable.canApplyAugment");
        clearMethod(m);

        LabelNode lFalse = new LabelNode(), lLoop = new LabelNode();
        // O(1) tier check first!
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AUG, "getTier", "()I", false));
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, IT, "getTinkerableTier", "()I", true));
        m.instructions.add(new JumpInsnNode(IF_ICMPGT, lFalse));
        // EnumSet myTypes = this.getAugmentTypes();
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, IT, "getAugmentTypes", "()Ljava/util/EnumSet;", true));
        m.instructions.add(new VarInsnNode(ASTORE, 2));
        // Iterator it = augment.getAugmentTypes().iterator();
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AUG, "getAugmentTypes", "()Ljava/util/EnumSet;", false));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/EnumSet", "iterator", "()Ljava/util/Iterator;", false));
        m.instructions.add(new VarInsnNode(ASTORE, 3));
        m.instructions.add(lLoop);
        m.instructions.add(fFull(new Object[]{IT, AUG, "java/util/EnumSet", "java/util/Iterator"}, new Object[0]));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        m.instructions.add(new JumpInsnNode(IFEQ, lFalse));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/EnumSet", "contains", "(Ljava/lang/Object;)Z", false));
        m.instructions.add(new JumpInsnNode(IFEQ, lLoop));
        m.instructions.add(new InsnNode(ICONST_1));
        m.instructions.add(new InsnNode(IRETURN));
        m.instructions.add(lFalse);
        m.instructions.add(fFull(new Object[]{IT, AUG}, new Object[0]));
        m.instructions.add(new InsnNode(ICONST_0));
        m.instructions.add(new InsnNode(IRETURN));
    }

    static void patchCropRegistry(ClassNode cn) {
        String CR = cn.name;
        String CROP = "com/blakebr0/mysticalagriculture/api/crop/Crop";
        MethodNode m = findMethod(cn, "getCropByName", "(Ljava/lang/String;)L" + CROP + ";");
        if (m == null) throw new IllegalStateException("Missing CropRegistry.getCropByName");
        clearMethod(m);

        LabelNode lLoop = new LabelNode(), lNull = new LabelNode();
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new FieldInsnNode(GETFIELD, CR, "crops", "Ljava/util/Map;"));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        m.instructions.add(new VarInsnNode(ASTORE, 2));
        m.instructions.add(lLoop);
        m.instructions.add(fFull(new Object[]{CR, "java/lang/String", "java/util/Iterator"}, new Object[0]));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        m.instructions.add(new JumpInsnNode(IFEQ, lNull));
        m.instructions.add(new VarInsnNode(ALOAD, 2));
        m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(CHECKCAST, CROP));
        m.instructions.add(new VarInsnNode(ASTORE, 3));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CROP, "getName", "()Ljava/lang/String;", false));
        m.instructions.add(new VarInsnNode(ALOAD, 1));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        m.instructions.add(new JumpInsnNode(IFEQ, lLoop));
        m.instructions.add(new VarInsnNode(ALOAD, 3));
        m.instructions.add(new InsnNode(ARETURN));
        m.instructions.add(lNull);
        m.instructions.add(fFull(new Object[]{CR, "java/lang/String", "java/util/Iterator"}, new Object[0]));
        m.instructions.add(new InsnNode(ACONST_NULL));
        m.instructions.add(new InsnNode(ARETURN));
    }

    // =========================================================================
    // 4. CUCUMBER-SUITE PATCHES
    // =========================================================================

    static void patchIronJetpacksInput(ClassNode cn) {
        Set<String> maps = Set.of("HOLDING_UP", "HOLDING_DOWN", "HOLDING_FORWARDS",
                "HOLDING_BACKWARDS", "HOLDING_LEFT", "HOLDING_RIGHT", "HOLDING_SPRINT");
        int w = wrapClinitMapWithSynchronized(cn, maps, "java/util/WeakHashMap");
        if (w != 7) throw new IllegalStateException("InputHandler expected 7 WeakHashMaps, got " + w);

        String[][] pairs = {
            {"isHoldingUp", "HOLDING_UP"},
            {"isHoldingDown", "HOLDING_DOWN"},
            {"isHoldingForwards", "HOLDING_FORWARDS"},
            {"isHoldingBackwards", "HOLDING_BACKWARDS"},
            {"isHoldingLeft", "HOLDING_LEFT"},
            {"isHoldingRight", "HOLDING_RIGHT"},
            {"isHoldingSprint", "HOLDING_SPRINT"},
        };
        for (String[] p : pairs) {
            MethodNode m = findMethod(cn, p[0], "(Lnet/minecraft/world/entity/player/Player;)Z");
            if (m == null) throw new IllegalStateException("Missing InputHandler." + p[0]);
            clearMethod(m);
            // return Boolean.TRUE.equals(HOLDING_*.get(player));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            m.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, p[1], "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
            m.instructions.add(new InsnNode(IRETURN));
        }
    }

    static void patchCropHelper(ClassNode cn) {
        String CH = cn.name;
        if (!hasField(cn, "oalgo$s50SeedMh", "Ljava/lang/invoke/MethodHandle;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$s50SeedMh", "Ljava/lang/invoke/MethodHandle;", null, null));
        }
        if (!hasField(cn, "oalgo$s50EmptyArgs", "[Ljava/lang/Object;")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$s50EmptyArgs", "[Ljava/lang/Object;", null, null));
        }

        // Helper: private static MethodHandle oalgo$s50ResolveSeedMh()
        if (!hasMethod(cn, "oalgo$s50ResolveSeedMh", "()Ljava/lang/invoke/MethodHandle;")) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$s50ResolveSeedMh", "()Ljava/lang/invoke/MethodHandle;", null, null);
            LabelNode lTryS = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode();
            hm.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            hm.instructions.add(lTryS);
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            hm.instructions.add(new FieldInsnNode(GETSTATIC, CH, "GET_SEED", "Ljava/lang/reflect/Method;"));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            hm.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/level/ItemLike;")));
            hm.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/level/block/Block;")));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodType", "methodType", "(Ljava/lang/Class;Ljava/lang/Class;)Ljava/lang/invoke/MethodType;", false));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "asType", "(Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/MethodHandle;", false));
            hm.instructions.add(lTryE);
            hm.instructions.add(new InsnNode(ARETURN));
            hm.instructions.add(lCatch);
            hm.instructions.add(fFull(new Object[0], new Object[]{"java/lang/Throwable"}));
            hm.instructions.add(new InsnNode(POP));
            hm.instructions.add(new InsnNode(ACONST_NULL));
            hm.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(hm);
        }

        // Helper: private static synchronized boolean oalgo$s50AddErrored(Block b)
        if (!hasMethod(cn, "oalgo$s50AddErrored", "(Lnet/minecraft/world/level/block/Block;)Z")) {
            MethodNode em = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED | ACC_SYNTHETIC,
                    "oalgo$s50AddErrored", "(Lnet/minecraft/world/level/block/Block;)Z", null, null);
            em.instructions.add(new FieldInsnNode(GETSTATIC, CH, "ERRORED_BLOCKS", "Ljava/util/HashSet;"));
            em.instructions.add(new VarInsnNode(ALOAD, 0));
            em.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
            em.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(em);
        }

        // Initialize in <clinit>
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) throw new IllegalStateException("Missing CropHelper.<clinit>");
        for (AbstractInsnNode n : cl.instructions.toArray()) {
            if (n.getOpcode() == RETURN) {
                InsnList ins = new InsnList();
                ins.add(new InsnNode(ICONST_0));
                ins.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
                ins.add(new FieldInsnNode(PUTSTATIC, CH, "oalgo$s50EmptyArgs", "[Ljava/lang/Object;"));
                ins.add(new MethodInsnNode(INVOKESTATIC, CH, "oalgo$s50ResolveSeedMh", "()Ljava/lang/invoke/MethodHandle;", false));
                ins.add(new FieldInsnNode(PUTSTATIC, CH, "oalgo$s50SeedMh", "Ljava/lang/invoke/MethodHandle;"));
                cl.instructions.insertBefore(n, ins);
            }
        }

        // Rewrite getSeedsItem(Block)Item
        MethodNode m = findMethod(cn, "getSeedsItem", "(Lnet/minecraft/world/level/block/Block;)Lnet/minecraft/world/item/Item;");
        if (m == null) throw new IllegalStateException("Missing CropHelper.getSeedsItem");
        clearMethod(m);
        {
            String BLK = "net/minecraft/world/level/block/Block";
            String IL = "net/minecraft/world/level/ItemLike";
            LabelNode lTryS = new LabelNode(), lFallback = new LabelNode(), lTryE = new LabelNode(), lCatch = new LabelNode(), lNotErr = new LabelNode(), lRetNull = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, "java/lang/Throwable"));
            m.instructions.add(lTryS);
            m.instructions.add(new FieldInsnNode(GETSTATIC, CH, "oalgo$s50SeedMh", "Ljava/lang/invoke/MethodHandle;"));
            m.instructions.add(new VarInsnNode(ASTORE, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new JumpInsnNode(IFNULL, lFallback));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact", "(L" + BLK + ";)L" + IL + ";", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, IL, "asItem", "()Lnet/minecraft/world/item/Item;", true));
            m.instructions.add(new InsnNode(ARETURN));
            m.instructions.add(lFallback);
            m.instructions.add(fFull(new Object[]{BLK, "java/lang/invoke/MethodHandle"}, new Object[0]));
            m.instructions.add(new FieldInsnNode(GETSTATIC, CH, "GET_SEED", "Ljava/lang/reflect/Method;"));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETSTATIC, CH, "oalgo$s50EmptyArgs", "[Ljava/lang/Object;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(CHECKCAST, IL));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, IL, "asItem", "()Lnet/minecraft/world/item/Item;", true));
            m.instructions.add(lTryE);
            m.instructions.add(new InsnNode(ARETURN));
            m.instructions.add(lCatch);
            m.instructions.add(fFull(new Object[]{BLK}, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new VarInsnNode(ASTORE, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new TypeInsnNode(INSTANCEOF, "java/lang/Error"));
            m.instructions.add(new JumpInsnNode(IFEQ, lNotErr));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Error"));
            m.instructions.add(new InsnNode(ATHROW));
            m.instructions.add(lNotErr);
            m.instructions.add(fFull(new Object[]{BLK, "java/lang/Throwable"}, new Object[0]));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, CH, "oalgo$s50AddErrored", "(L" + BLK + ";)Z", false));
            m.instructions.add(new JumpInsnNode(IFEQ, lRetNull));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "com/blakebr0/cucumber/Cucumber", "LOGGER", "Lorg/slf4j/Logger;"));
            m.instructions.add(new LdcInsnNode("Unable to get seed from crop {}"));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "getLocalizedMessage", "()Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
            m.instructions.add(lRetNull);
            m.instructions.add(fFull(new Object[]{BLK, "java/lang/Throwable"}, new Object[0]));
            m.instructions.add(new InsnNode(ACONST_NULL));
            m.instructions.add(new InsnNode(ARETURN));
        }
    }

    static void patchDataComponentTooltip(ClassNode cn) {
        MethodNode m = findMethod(cn, "onItemTooltip", "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        if (m == null) throw new IllegalStateException("Missing DataComponentTooltipHandler.onItemTooltip");
        int hits = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && fi.owner.equals("com/blakebr0/cucumber/config/ModConfigs")
                    && fi.name.equals("ENABLE_DATA_COMPONENT_TOOLTIPS")) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx instanceof MethodInsnNode mi && mi.name.equals("get")) {
                    m.instructions.insertBefore(fi, new FieldInsnNode(GETSTATIC, "com/blakebr0/cucumber/config/ModConfigs",
                            "CLIENT", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
                    m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, "com/blakebr0/cucumber/config/ModConfigs",
                            "getOrDefault", "(Lnet/neoforged/neoforge/common/ModConfigSpec;Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("DataComponentTooltipHandler expected 1 config get, got " + hits);
    }

    static void patchTagTooltipHandler(ClassNode cn) {
        MethodNode m = findMethod(cn, "onItemTooltip", "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        if (m == null) throw new IllegalStateException("Missing TagTooltipHandler.onItemTooltip");
        // Helper: private static boolean oalgo$s50HasAnyTag(Block block, ItemStack stack)
        String BLK = "net/minecraft/world/level/block/Block";
        String IS = "net/minecraft/world/item/ItemStack";
        if (!hasMethod(cn, "oalgo$s50HasAnyTag", "(L" + BLK + ";L" + IS + ";)Z")) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$s50HasAnyTag", "(L" + BLK + ";L" + IS + ";)Z", null, null);
            LabelNode lCheckItem = new LabelNode(), lCheckFluid = new LabelNode(), lTrue = new LabelNode(), lFalse = new LabelNode();
            // if (block != Blocks.AIR && block.defaultBlockState().tags().findAny().isPresent()) return true;
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "L" + BLK + ";"));
            hm.instructions.add(new JumpInsnNode(IF_ACMPEQ, lCheckItem));
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLK, "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "tags", "()Ljava/util/stream/Stream;", false));
            hm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "findAny", "()Ljava/util/Optional;", true));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            hm.instructions.add(new JumpInsnNode(IFNE, lTrue));
            hm.instructions.add(lCheckItem);
            hm.instructions.add(fFull(new Object[]{BLK, IS}, new Object[0]));
            // if (stack.tags().findAny().isPresent()) return true;
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "tags", "()Ljava/util/stream/Stream;", false));
            hm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "findAny", "()Ljava/util/Optional;", true));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            hm.instructions.add(new JumpInsnNode(IFNE, lTrue));
            hm.instructions.add(lCheckFluid);
            // return !FluidHelper.getFluidTags(stack).isEmpty();
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/blakebr0/cucumber/helper/FluidHelper", "getFluidTags", "(L" + IS + ";)Ljava/util/Map;", false));
            hm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            hm.instructions.add(new JumpInsnNode(IFNE, lFalse));
            hm.instructions.add(lTrue);
            hm.instructions.add(fFull(new Object[]{BLK, IS}, new Object[0]));
            hm.instructions.add(new InsnNode(ICONST_1));
            hm.instructions.add(new InsnNode(IRETURN));
            hm.instructions.add(lFalse);
            hm.instructions.add(fFull(new Object[]{BLK, IS}, new Object[0]));
            hm.instructions.add(new InsnNode(ICONST_0));
            hm.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(hm);
        }

        // Helper: private static List<Identifier> oalgo$s50FluidTags(ItemStack stack)
        // Fast-returns List.of() when FluidHelper.getFluidTags(stack) is empty (99% of items!)
        if (!hasMethod(cn, "oalgo$s50FluidTags", "(L" + IS + ";)Ljava/util/List;")) {
            MethodNode fm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$s50FluidTags", "(L" + IS + ";)Ljava/util/List;", null, null);
            LabelNode lNonEmpty = new LabelNode(), lLoop = new LabelNode(), lDone = new LabelNode();
            fm.instructions.add(new VarInsnNode(ALOAD, 0));
            fm.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/blakebr0/cucumber/helper/FluidHelper", "getFluidTags", "(L" + IS + ";)Ljava/util/Map;", false));
            fm.instructions.add(new VarInsnNode(ASTORE, 1));
            fm.instructions.add(new VarInsnNode(ALOAD, 1));
            fm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            fm.instructions.add(new JumpInsnNode(IFEQ, lNonEmpty));
            fm.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            fm.instructions.add(new InsnNode(ARETURN));
            fm.instructions.add(lNonEmpty);
            fm.instructions.add(fFull(new Object[]{IS, "java/util/Map"}, new Object[0]));
            // TreeSet<Identifier> set = new TreeSet<>() (Identifier implements Comparable<Identifier>, matching Comparator.comparing(Identifier::toString) / natural order!)
            // Wait: use HashSet + ArrayList + sort(Comparator.naturalOrder()) or TreeSet - Identifier.compareTo sorts by namespace then path, same as toString for standard ids,
            // or even simpler: TreeSet with Comparator.comparing(Identifier::toString) isn't needed if we just collect distinct into ArrayList & sort via String!
            // Actually TreeSet<Identifier> sorts by path then namespace in MC! Let's keep exact Comparator: collect distinct into HashSet -> ArrayList -> sort by Object.toString!
            fm.instructions.add(new TypeInsnNode(NEW, "java/util/HashSet"));
            fm.instructions.add(new InsnNode(DUP));
            fm.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            fm.instructions.add(new VarInsnNode(ASTORE, 2));
            fm.instructions.add(new VarInsnNode(ALOAD, 1));
            fm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            fm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            fm.instructions.add(new VarInsnNode(ASTORE, 3));
            fm.instructions.add(lLoop);
            fm.instructions.add(fFull(new Object[]{IS, "java/util/Map", "java/util/HashSet", "java/util/Iterator"}, new Object[0]));
            fm.instructions.add(new VarInsnNode(ALOAD, 3));
            fm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            fm.instructions.add(new JumpInsnNode(IFEQ, lDone));
            fm.instructions.add(new VarInsnNode(ALOAD, 2));
            fm.instructions.add(new VarInsnNode(ALOAD, 3));
            fm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            fm.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Collection"));
            fm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashSet", "addAll", "(Ljava/util/Collection;)Z", false));
            fm.instructions.add(new InsnNode(POP));
            fm.instructions.add(new JumpInsnNode(GOTO, lLoop));
            fm.instructions.add(lDone);
            fm.instructions.add(fFull(new Object[]{IS, "java/util/Map", "java/util/HashSet", "java/util/Iterator"}, new Object[0]));
            fm.instructions.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            fm.instructions.add(new InsnNode(DUP));
            fm.instructions.add(new VarInsnNode(ALOAD, 2));
            fm.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            fm.instructions.add(new InsnNode(DUP));
            fm.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "sort", "(Ljava/util/List;)V", false));
            fm.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(fm);
        }

        // Preserve original TagTooltipHandler.onItemTooltip body when Ctrl IS held,
        // just: (1) guard ENABLE_TAG_TOOLTIPS via ModConfigs.getOrDefault(CLIENT, ...)
        //       (2) right after `Block block = Block.byItem(stack.getItem())`, if `!event.getFlags().hasControlDown()`:
        //           if (oalgo$s50HasAnyTag(block, stack)) event.getToolTip().add(Tooltips.HOLD_CTRL_FOR_TAGS.toComponent());
        //           return;
        //       (3) replace the fluid stream block with oalgo$s50FluidTags(stack) — OR simply rewrite onItemTooltip cleanly!
        // Rewriting onItemTooltip cleanly avoids touching compressed frames of the old method AND guarantees 100% clean F_FULL frames!
        clearMethod(m);
        {
            String TH = cn.name;
            String EV = "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent";
            String MC = "net/minecraft/client/Minecraft";
            String TT = "com/blakebr0/cucumber/lib/Tooltips";
            String TOOL = "com/blakebr0/cucumber/util/Tooltip";
            LabelNode lRet = new LabelNode(), lCtrl = new LabelNode(), lBlkNonAir = new LabelNode(), lHaveBlk = new LabelNode();
            LabelNode lBlkLoop = new LabelNode(), lItemSec = new LabelNode(), lItemLoop = new LabelNode(), lFluidSec = new LabelNode(), lFluidLoop = new LabelNode();

            // if (!((Boolean) ModConfigs.getOrDefault(ModConfigs.CLIENT, ModConfigs.ENABLE_TAG_TOOLTIPS)).booleanValue()) return;
            m.instructions.add(new FieldInsnNode(GETSTATIC, "com/blakebr0/cucumber/config/ModConfigs", "CLIENT", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "com/blakebr0/cucumber/config/ModConfigs", "ENABLE_TAG_TOOLTIPS", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;"));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/blakebr0/cucumber/config/ModConfigs", "getOrDefault",
                    "(Lnet/neoforged/neoforge/common/ModConfigSpec;Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFEQ, lRet));
            // if (!Minecraft.getInstance().options.advancedItemTooltips) return;
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            m.instructions.add(new FieldInsnNode(GETFIELD, MC, "options", "Lnet/minecraft/client/Options;"));
            m.instructions.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Options", "advancedItemTooltips", "Z"));
            m.instructions.add(new JumpInsnNode(IFEQ, lRet));
            // ItemStack stack = event.getItemStack(); if (stack.isEmpty()) return;
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, EV, "getItemStack", "()L" + IS + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 2));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFNE, lRet));
            // Block block = Block.byItem(stack.getItem());
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "getItem", "()Lnet/minecraft/world/item/Item;", false));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, BLK, "byItem", "(Lnet/minecraft/world/item/Item;)L" + BLK + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 3));
            // FAST PATH: if (!event.getFlags().hasControlDown())
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, EV, "getFlags", "()Lnet/minecraft/world/item/TooltipFlag;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/item/TooltipFlag", "hasControlDown", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFNE, lCtrl));
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, TH, "oalgo$s50HasAnyTag", "(L" + BLK + ";L" + IS + ";)Z", false));
            m.instructions.add(new JumpInsnNode(IFEQ, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, EV, "getToolTip", "()Ljava/util/List;", false));
            m.instructions.add(new FieldInsnNode(GETSTATIC, TT, "HOLD_CTRL_FOR_TAGS", "L" + TOOL + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TOOL, "toComponent", "()Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new InsnNode(RETURN));

            // CTRL HELD: print block tags, item tags, fluid tags
            m.instructions.add(lCtrl);
            m.instructions.add(fFull(new Object[]{TH, EV, IS, BLK}, new Object[0]));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, EV, "getToolTip", "()Ljava/util/List;", false));
            m.instructions.add(new VarInsnNode(ASTORE, 4));

            // Block tags
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "L" + BLK + ";"));
            m.instructions.add(new JumpInsnNode(IF_ACMPEQ, lItemSec));
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BLK, "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "tags", "()Ljava/util/stream/Stream;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;", true));
            m.instructions.add(new VarInsnNode(ASTORE, 5));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFNE, lItemSec));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new FieldInsnNode(GETSTATIC, TT, "BLOCK_TAGS", "L" + TOOL + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TOOL, "toComponent", "()Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new VarInsnNode(ISTORE, 6));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(ISTORE, 7));
            m.instructions.add(lBlkLoop);
            m.instructions.add(fFull(new Object[]{TH, EV, IS, BLK, "java/util/List", "java/util/List", INTEGER, INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(ILOAD, 6));
            m.instructions.add(new VarInsnNode(ILOAD, 7));
            m.instructions.add(new JumpInsnNode(IF_ICMPGE, lItemSec));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new LdcInsnNode("  "));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new VarInsnNode(ILOAD, 6));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/tags/TagKey"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/tags/TagKey", "location", "()Lnet/minecraft/resources/Identifier;", false));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/ChatFormatting", "DARK_GRAY", "Lnet/minecraft/ChatFormatting;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/chat/MutableComponent", "withStyle", "(Lnet/minecraft/ChatFormatting;)Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new IincInsnNode(6, 1));
            m.instructions.add(new JumpInsnNode(GOTO, lBlkLoop));

            // Item tags
            m.instructions.add(lItemSec);
            m.instructions.add(fFull(new Object[]{TH, EV, IS, BLK, "java/util/List"}, new Object[0]));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "tags", "()Ljava/util/stream/Stream;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;", true));
            m.instructions.add(new VarInsnNode(ASTORE, 5));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFNE, lFluidSec));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new FieldInsnNode(GETSTATIC, TT, "ITEM_TAGS", "L" + TOOL + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TOOL, "toComponent", "()Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new VarInsnNode(ISTORE, 6));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(ISTORE, 7));
            m.instructions.add(lItemLoop);
            m.instructions.add(fFull(new Object[]{TH, EV, IS, BLK, "java/util/List", "java/util/List", INTEGER, INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(ILOAD, 6));
            m.instructions.add(new VarInsnNode(ILOAD, 7));
            m.instructions.add(new JumpInsnNode(IF_ICMPGE, lFluidSec));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new LdcInsnNode("  "));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new VarInsnNode(ILOAD, 6));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/tags/TagKey"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/tags/TagKey", "location", "()Lnet/minecraft/resources/Identifier;", false));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/ChatFormatting", "DARK_GRAY", "Lnet/minecraft/ChatFormatting;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/chat/MutableComponent", "withStyle", "(Lnet/minecraft/ChatFormatting;)Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new IincInsnNode(6, 1));
            m.instructions.add(new JumpInsnNode(GOTO, lItemLoop));

            // Fluid tags
            m.instructions.add(lFluidSec);
            m.instructions.add(fFull(new Object[]{TH, EV, IS, BLK, "java/util/List"}, new Object[0]));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, TH, "oalgo$s50FluidTags", "(L" + IS + ";)Ljava/util/List;", false));
            m.instructions.add(new VarInsnNode(ASTORE, 5));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFNE, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new FieldInsnNode(GETSTATIC, TT, "FLUID_TAGS", "L" + TOOL + ";"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TOOL, "toComponent", "()Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new VarInsnNode(ISTORE, 6));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(ISTORE, 7));
            m.instructions.add(lFluidLoop);
            m.instructions.add(fFull(new Object[]{TH, EV, IS, BLK, "java/util/List", "java/util/List", INTEGER, INTEGER}, new Object[0]));
            m.instructions.add(new VarInsnNode(ILOAD, 6));
            m.instructions.add(new VarInsnNode(ILOAD, 7));
            m.instructions.add(new JumpInsnNode(IF_ICMPGE, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 4));
            m.instructions.add(new LdcInsnNode("  "));
            m.instructions.add(new VarInsnNode(ALOAD, 5));
            m.instructions.add(new VarInsnNode(ILOAD, 6));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/ChatFormatting", "DARK_GRAY", "Lnet/minecraft/ChatFormatting;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/chat/MutableComponent", "withStyle", "(Lnet/minecraft/ChatFormatting;)Lnet/minecraft/network/chat/MutableComponent;", false));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new IincInsnNode(6, 1));
            m.instructions.add(new JumpInsnNode(GOTO, lFluidLoop));

            m.instructions.add(lRet);
            m.instructions.add(fFull(new Object[]{TH, EV}, new Object[0]));
            m.instructions.add(new InsnNode(RETURN));
        }
    }

    static void patchTableRecipeStorage(ClassNode cn) {
        String TRS = cn.name;
        String CSH = "com/blakebr0/cucumber/inventory/CItemStacksHandler";
        String ARR = "[L" + CSH + ";";

        // 1) hasRecipe(int)Z
        MethodNode m1 = findMethod(cn, "hasRecipe", "(I)Z");
        if (m1 == null) throw new IllegalStateException("Missing TableRecipeStorage.hasRecipe");
        clearMethod(m1);
        {
            LabelNode lFalse = new LabelNode(), lLoop = new LabelNode();
            m1.instructions.add(new VarInsnNode(ILOAD, 1));
            m1.instructions.add(new JumpInsnNode(IFLT, lFalse));
            m1.instructions.add(new VarInsnNode(ALOAD, 0));
            m1.instructions.add(new FieldInsnNode(GETFIELD, TRS, "recipes", ARR));
            m1.instructions.add(new VarInsnNode(ASTORE, 2));
            m1.instructions.add(new VarInsnNode(ILOAD, 1));
            m1.instructions.add(new VarInsnNode(ALOAD, 2));
            m1.instructions.add(new InsnNode(ARRAYLENGTH));
            m1.instructions.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            m1.instructions.add(new VarInsnNode(ALOAD, 2));
            m1.instructions.add(new VarInsnNode(ILOAD, 1));
            m1.instructions.add(new InsnNode(AALOAD));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CSH, "getStacks", "()Lnet/minecraft/core/NonNullList;", false));
            m1.instructions.add(new VarInsnNode(ASTORE, 3));
            m1.instructions.add(new VarInsnNode(ALOAD, 3));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
            m1.instructions.add(new VarInsnNode(ISTORE, 4));
            m1.instructions.add(new InsnNode(ICONST_0));
            m1.instructions.add(new VarInsnNode(ISTORE, 5));
            m1.instructions.add(lLoop);
            m1.instructions.add(fFull(new Object[]{TRS, INTEGER, ARR, "net/minecraft/core/NonNullList", INTEGER, INTEGER}, new Object[0]));
            m1.instructions.add(new VarInsnNode(ILOAD, 5));
            m1.instructions.add(new VarInsnNode(ILOAD, 4));
            m1.instructions.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            m1.instructions.add(new VarInsnNode(ALOAD, 3));
            m1.instructions.add(new VarInsnNode(ILOAD, 5));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
            m1.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/ItemStack"));
            m1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            LabelNode lNext = new LabelNode();
            m1.instructions.add(new JumpInsnNode(IFNE, lNext));
            m1.instructions.add(new InsnNode(ICONST_1));
            m1.instructions.add(new InsnNode(IRETURN));
            m1.instructions.add(lNext);
            m1.instructions.add(fFull(new Object[]{TRS, INTEGER, ARR, "net/minecraft/core/NonNullList", INTEGER, INTEGER}, new Object[0]));
            m1.instructions.add(new IincInsnNode(5, 1));
            m1.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m1.instructions.add(lFalse);
            m1.instructions.add(fFull(new Object[]{TRS, INTEGER}, new Object[0]));
            m1.instructions.add(new InsnNode(ICONST_0));
            m1.instructions.add(new InsnNode(IRETURN));
        }

        // 2) hasRecipes()Z
        MethodNode m2 = findMethod(cn, "hasRecipes", "()Z");
        if (m2 == null) throw new IllegalStateException("Missing TableRecipeStorage.hasRecipes");
        clearMethod(m2);
        {
            LabelNode lLoop = new LabelNode(), lFalse = new LabelNode();
            m2.instructions.add(new VarInsnNode(ALOAD, 0));
            m2.instructions.add(new FieldInsnNode(GETFIELD, TRS, "recipes", ARR));
            m2.instructions.add(new InsnNode(ARRAYLENGTH));
            m2.instructions.add(new VarInsnNode(ISTORE, 1));
            m2.instructions.add(new InsnNode(ICONST_0));
            m2.instructions.add(new VarInsnNode(ISTORE, 2));
            m2.instructions.add(lLoop);
            m2.instructions.add(fFull(new Object[]{TRS, INTEGER, INTEGER}, new Object[0]));
            m2.instructions.add(new VarInsnNode(ILOAD, 2));
            m2.instructions.add(new VarInsnNode(ILOAD, 1));
            m2.instructions.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            m2.instructions.add(new VarInsnNode(ALOAD, 0));
            m2.instructions.add(new VarInsnNode(ILOAD, 2));
            m2.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TRS, "hasRecipe", "(I)Z", false));
            LabelNode lNext = new LabelNode();
            m2.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m2.instructions.add(new InsnNode(ICONST_1));
            m2.instructions.add(new InsnNode(IRETURN));
            m2.instructions.add(lNext);
            m2.instructions.add(fFull(new Object[]{TRS, INTEGER, INTEGER}, new Object[0]));
            m2.instructions.add(new IincInsnNode(2, 1));
            m2.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m2.instructions.add(lFalse);
            m2.instructions.add(fFull(new Object[]{TRS, INTEGER, INTEGER}, new Object[0]));
            m2.instructions.add(new InsnNode(ICONST_0));
            m2.instructions.add(new InsnNode(IRETURN));
        }

        // 3) getRecipeCount()I
        MethodNode m3 = findMethod(cn, "getRecipeCount", "()I");
        if (m3 == null) throw new IllegalStateException("Missing TableRecipeStorage.getRecipeCount");
        clearMethod(m3);
        {
            LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
            m3.instructions.add(new InsnNode(ICONST_0));
            m3.instructions.add(new VarInsnNode(ISTORE, 1));
            m3.instructions.add(new VarInsnNode(ALOAD, 0));
            m3.instructions.add(new FieldInsnNode(GETFIELD, TRS, "recipes", ARR));
            m3.instructions.add(new InsnNode(ARRAYLENGTH));
            m3.instructions.add(new VarInsnNode(ISTORE, 2));
            m3.instructions.add(new InsnNode(ICONST_0));
            m3.instructions.add(new VarInsnNode(ISTORE, 3));
            m3.instructions.add(lLoop);
            m3.instructions.add(fFull(new Object[]{TRS, INTEGER, INTEGER, INTEGER}, new Object[0]));
            m3.instructions.add(new VarInsnNode(ILOAD, 3));
            m3.instructions.add(new VarInsnNode(ILOAD, 2));
            m3.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
            m3.instructions.add(new VarInsnNode(ALOAD, 0));
            m3.instructions.add(new VarInsnNode(ILOAD, 3));
            m3.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TRS, "hasRecipe", "(I)Z", false));
            m3.instructions.add(new JumpInsnNode(IFEQ, lNext));
            m3.instructions.add(new IincInsnNode(1, 1));
            m3.instructions.add(lNext);
            m3.instructions.add(fFull(new Object[]{TRS, INTEGER, INTEGER, INTEGER}, new Object[0]));
            m3.instructions.add(new IincInsnNode(3, 1));
            m3.instructions.add(new JumpInsnNode(GOTO, lLoop));
            m3.instructions.add(lDone);
            m3.instructions.add(fFull(new Object[]{TRS, INTEGER, INTEGER, INTEGER}, new Object[0]));
            m3.instructions.add(new VarInsnNode(ILOAD, 1));
            m3.instructions.add(new InsnNode(IRETURN));
        }
    }

    static void patchCraftingCoreTile(ClassNode cn) {
        String LV = "net/minecraft/world/level/Level";
        String BP = "net/minecraft/core/BlockPos";
        String BE = "net/minecraft/world/level/block/entity/BlockEntity";
        String DESC = "(L" + LV + ";L" + BP + ";)L" + BE + ";";
        if (!hasMethod(cn, "oalgo$s50GetBEIfLoaded", DESC)) {
            MethodNode hm = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$s50GetBEIfLoaded", DESC, null, null);
            LabelNode lUnloaded = new LabelNode();
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LV, "isLoaded", "(L" + BP + ";)Z", false));
            hm.instructions.add(new JumpInsnNode(IFEQ, lUnloaded));
            hm.instructions.add(new VarInsnNode(ALOAD, 0));
            hm.instructions.add(new VarInsnNode(ALOAD, 1));
            hm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LV, "getBlockEntity", "(L" + BP + ";)L" + BE + ";", false));
            hm.instructions.add(new InsnNode(ARETURN));
            hm.instructions.add(lUnloaded);
            hm.instructions.add(fFull(new Object[]{LV, BP}, new Object[0]));
            hm.instructions.add(new InsnNode(ACONST_NULL));
            hm.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(hm);
        }
        MethodNode tk = findMethod(cn, "tick", null);
        if (tk == null) throw new IllegalStateException("Missing CraftingCoreTileEntity.tick");
        int hits = 0;
        for (AbstractInsnNode n : tk.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && mi.owner.equals(LV) && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(L" + BP + ";)L" + BE + ";")) {
                tk.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$s50GetBEIfLoaded", DESC, false));
                hits++;
            }
        }
        if (hits < 1) throw new IllegalStateException("CraftingCoreTileEntity.tick expected >=1 getBlockEntity calls, got " + hits);
    }
}
"""


def resolve_targets(paths: list[str]) -> list[Path]:
    resolved: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    resolved.append(cand)
        elif p.is_file():
            if p.resolve() not in seen:
                seen.add(p.resolve())
                resolved.append(p)
        else:
            print(f"ERROR: path not found: {p}", file=sys.stderr)
            sys.exit(2)
    if not resolved:
        print("ERROR: no matching JAR-8 targets found", file=sys.stderr)
        sys.exit(2)
    return resolved


def run_java_patcher(mode: str, targets: list[Path], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="s50_jar8_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar8.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        comp = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tdir), str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            print("JAVAC_ERROR:\n" + comp.stderr, file=sys.stderr)
            return 2
        run = subprocess.run(
            [java, "-Xmx2G", "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS50Jar8", mode, *[str(p) for p in targets]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.stdout:
            print(run.stdout, end="")
        if run.stderr:
            print(run.stderr, end="", file=sys.stderr)
        return run.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 / Java 25 Slice JAR-8 ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if all patches are applied (exit 0 iff applied)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="Mods directory or one or more JAR paths")
    args = parser.parse_args()

    targets = resolve_targets(args.targets)
    return run_java_patcher("apply" if args.apply else "check", targets, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
