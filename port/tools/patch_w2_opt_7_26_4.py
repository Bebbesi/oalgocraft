#!/usr/bin/env python3
"""Wave-2 OPT-7 deep entity-AI & spawn hotspot bytecode patcher for MC 26.4 / Java 25.

Targets 6 entity-heavy mod JARs (composable on top of Wave-1 patches):
  1. AlexsCaves-Suite-26.4.jar
     - Active-entity O(1) counter fast-path on EntityMixin.ac_collide (skips full collision
       cancellation when 0 AbstractMovingBlockEntity instances exist in any level)
     - Non-allocating getExistingDataOrNull for MagneticEntityData read-only getters
     - WeakReference-keyed atomic server cache for CitadelServerData.get
     - Empty-list / indexed-loop fast-paths in Citadel TickRateTracker
     - Active-effects empty-map fast-path on CommonEvents.livingTick & EntityMixin.ac_isInWater
     - Chunk-loaded guards on TremorzillaEntity block-break scans
     - Change-guarded AttributeInstance.setBaseValue in 7 entity tick() methods
  2. Cataclysm-Suite-26.4.jar
     - Zero-alloc 6-offset ThreadLocal MutableBlockPos rewrite of lionfishapi EntityMixin.fluidCollision
       (eliminates 13 array + 12 BlockPos + VoxelShape allocations per entity move while preserving
       exact StandOnFluidEvent dispatch and cancel behavior)
     - Active-effects empty-map fast-path on cataclysm LivingEntityMixin.onCanAttack
     - Chunk-loaded guards on 13 boss/AI betweenClosed block/fluid scans
  3. goety-3.2.3.jar
     - Active-effects empty-map fast-path on LivingEntityMixin.goetyHasEffect
     - Non-player early return on LivingEntityMixin.canAttack (before 5 tag lookups)
     - Player-only guard on EntityMixin.fireImmune (matching CuriosFinder.findCurio)
     - Non-allocating getExistingCapability for all 16 MiscCapHelper read-only getters + setFreezing(0)
     - Active-effects empty-map fast-paths on StunnedEvents.isStunned & PotionEvents.LivingEffects
     - Empty-helmet fast-return on ItemHelper.armorSet
     - Target-gated FOLLOW_RANGE attribute lookup in ModEvents.LivingEffects
     - Modulo/health-first guard on VivideruCommonEvents.onEntityTick
     - Lambda-free CuriosFinder.findCurio (Predicate & Item overloads)
     - Zero-Stream chunk-loaded loop in Apostle.aiStep (replacing Level.getBlockStates().anyMatch())
     - O(N) nearest scan in FreePrisonerGoal.canUse & Stream-free first element in ObtainLeaderBannerGoal
     - Empty-memory early exit in SensorMixin.mixinDoTick
     - Chunk-loaded guards in ModLeaveWaterGoal, TryFindWaterGoal, and BrewGas
  4. IceAndFire-Suite-26.4.jar
     - Cached AiDebug.isEnabled() version check
     - Zero-Optional CapabilityHandler.tickData via getExistingDataOrNull
     - Server-side direct tick fast-path in IceAndFireNeoForge.lambda$registerGameEvents$8 & null-target
       early return in lambda$registerGameEvents$14
     - Chunk-loaded guards in VehiclePassThroughMixin & PathNavigateDeathWormLand.isPositionClear
     - Change-guarded setBaseValue in EntityMyrmexBase.tick
     - ThreadLocalRandom.current() replacing per-call new Random() in 4 dragon classes
  5. AlexsMobs-Suite-26.4.jar
     - Empty-effects fast-path & single getEffect lookup in ServerEvents.onEntityDespawnAttempt
     - Thread-safe ConcurrentHashMap cache in AMCompat.effect(MobEffect)
     - Change-guarded setBaseValue in 12 entity tick() methods
     - Chunk-loaded guards in 7 AI/world/block-entity scan classes
  6. arphex-26.4.jar
     - Empty-tag fast-paths for CompoundTag.get{Double,Boolean,String}Or in 3 tick procedures
     - Thread-safe ConcurrentHashMap cache for BuiltInRegistries.ENTITY_TYPE.getKey().toString()
     - Player-list fast-path for LevelAccessor.getEntitiesOfClass(Player.class, ...) returning fresh ArrayList
     - Chunk-loaded guards in 6 *TryFindWaterGoal* classes

Invariants:
  - Strict `--check <jar-or-dir>` (read-only, exit 0 iff patched) & `--apply <jar-or-dir>` (idempotent)
  - ASM `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES` or `EXPAND_FRAMES`)
  - Explicit `F_FULL` `FrameNode`s on every generated helper and injected branch; classfile major <= 69
  - Built-in CheckClassAdapter + BasicVerifier + binary duplicate (name, desc) member check
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "AlexsCaves-Suite-26.4.jar": (
        "ac",
        (
            "com/github/alexmodguy/alexscaves/OalgoOpt7Fast.class",
            "com/github/alexmodguy/alexscaves/mixin/EntityMixin.class",
            "com/github/alexmodguy/alexscaves/server/entity/item/AbstractMovingBlockEntity.class",
            "com/github/alexthe666/citadel/server/world/CitadelServerData.class",
        ),
    ),
    "Cataclysm-Suite-26.4.jar": (
        "cat",
        (
            "com/github/L_Ender/lionfishapi/OalgoOpt7Fast.class",
            "com/github/L_Ender/lionfishapi/mixin/EntityMixin.class",
            "com/github/L_Ender/cataclysm/mixin/LivingEntityMixin.class",
        ),
    ),
    "goety-3.2.3.jar": (
        "goety",
        (
            "com/Polarice3/Goety/utils/OalgoOpt7Fast.class",
            "com/Polarice3/Goety/mixin/LivingEntityMixin.class",
            "com/Polarice3/Goety/mixin/EntityMixin.class",
            "com/Polarice3/Goety/utils/MiscCapHelper.class",
            "com/Polarice3/Goety/common/events/ModEvents.class",
        ),
    ),
    "IceAndFire-Suite-26.4.jar": (
        "iaf",
        (
            "dev/vladeezyy/iceandfire/neoforge/OalgoOpt7Fast.class",
            "dev/vladeezyy/iceandfire/neoforge/IceAndFireNeoForge.class",
            "com/github/alexthe666/iceandfire/entity/ai/AiDebug.class",
        ),
    ),
    "AlexsMobs-Suite-26.4.jar": (
        "am",
        (
            "com/github/alexthe666/alexsmobs/OalgoOpt7Fast.class",
            "com/github/alexthe666/alexsmobs/event/ServerEvents.class",
            "com/github/alexthe666/alexsmobs/misc/AMCompat.class",
        ),
    ),
    "arphex-26.4.jar": (
        "arp",
        (
            "net/arphex/extras/OalgoOpt7Fast.class",
            "net/arphex/procedures/EntitiesTickProcedure.class",
        ),
    ),
}

MARKER_BYTES = b"oalgo$w2Opt7"

OPT7_PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class Opt7Patcher implements Opcodes {
    private static final String MARKER_FIELD = "oalgo$w2Opt7";
    private static final int CLASS_VERSION = V25;
    private static final long FIXED_TIME_MS = 1767225600000L; // 2026-01-01T00:00:00Z

    // Common descriptors
    private static final String ENT = "net/minecraft/world/entity/Entity";
    private static final String LIV = "net/minecraft/world/entity/LivingEntity";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String PLR = "net/minecraft/world/entity/player/Player";
    private static final String LVL = "net/minecraft/world/level/Level";
    private static final String SLVL = "net/minecraft/server/level/ServerLevel";
    private static final String LVLA = "net/minecraft/world/level/LevelAccessor";
    private static final String LVLR = "net/minecraft/world/level/LevelReader";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String MPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BST = "net/minecraft/world/level/block/state/BlockState";
    private static final String FST = "net/minecraft/world/level/material/FluidState";
    private static final String BLKS = "net/minecraft/world/level/block/Blocks";
    private static final String FLDS = "net/minecraft/world/level/material/Fluids";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String AABB_T = "net/minecraft/world/phys/AABB";
    private static final String HLD = "net/minecraft/core/Holder";
    private static final String ATTI = "net/minecraft/world/entity/ai/attributes/AttributeInstance";
    private static final String ATTS = "net/minecraft/world/entity/ai/attributes/Attributes";
    private static final String NBT = "net/minecraft/nbt/CompoundTag";
    private static final String ISTK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ID_T = "net/minecraft/resources/Identifier";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    private static final String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    private static final String MAP_T = "java/util/Map";
    private static final String LIST_T = "java/util/List";
    private static final String ALIST_T = "java/util/ArrayList";
    private static final String OPT_T = "java/util/Optional";
    private static final String PRED_T = "java/util/function/Predicate";
    private static final String SUPP_T = "java/util/function/Supplier";
    private static final String CHM_T = "java/util/concurrent/ConcurrentHashMap";
    private static final String WREF_T = "java/lang/ref/WeakReference";
    private static final String AINT_T = "java/util/concurrent/atomic/AtomicInteger";
    private static final String TL_T = "java/lang/ThreadLocal";
    private static final String TLR_T = "java/util/concurrent/ThreadLocalRandom";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Opt7Patcher <mode:check|apply> <kind:ac|cat|goety|iaf|am|arp> <jarPath>");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        Path jarPath = Path.of(args[2]);

        if ("check".equals(mode)) {
            boolean ok = checkJar(kind, jarPath);
            System.out.println("CHECK " + jarPath.getFileName() + " [" + kind + "]: " + (ok ? "APPLIED" : "MISSING"));
            System.exit(ok ? 0 : 1);
        } else if ("apply".equals(mode)) {
            boolean changed = applyJar(kind, jarPath);
            System.out.println("APPLY " + jarPath.getFileName() + " [" + kind + "]: " + (changed ? "PATCHED" : "ALREADY_APPLIED"));
            System.exit(0);
        } else {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
    }

    private static boolean checkJar(String kind, Path jarPath) throws Exception {
        if (!Files.isRegularFile(jarPath)) return false;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            String helper = helperEntryName(kind);
            ZipEntry he = zf.getEntry(helper);
            if (he == null) return false;
            if (!hasMarkerField(readEntry(zf, he))) return false;
            for (String sentinel : sentinelClasses(kind)) {
                ZipEntry se = zf.getEntry(sentinel);
                if (se == null) return false;
                if (!hasMarkerField(readEntry(zf, se))) return false;
            }
            return true;
        }
    }

    private static String helperEntryName(String kind) {
        return switch (kind) {
            case "ac" -> "com/github/alexmodguy/alexscaves/OalgoOpt7Fast.class";
            case "cat" -> "com/github/L_Ender/lionfishapi/OalgoOpt7Fast.class";
            case "goety" -> "com/Polarice3/Goety/utils/OalgoOpt7Fast.class";
            case "iaf" -> "dev/vladeezyy/iceandfire/neoforge/OalgoOpt7Fast.class";
            case "am" -> "com/github/alexthe666/alexsmobs/OalgoOpt7Fast.class";
            case "arp" -> "net/arphex/extras/OalgoOpt7Fast.class";
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static String[] sentinelClasses(String kind) {
        return switch (kind) {
            case "ac" -> new String[]{
                "com/github/alexmodguy/alexscaves/mixin/EntityMixin.class",
                "com/github/alexmodguy/alexscaves/server/entity/item/AbstractMovingBlockEntity.class",
                "com/github/alexthe666/citadel/server/world/CitadelServerData.class",
                "com/github/alexthe666/citadel/server/tick/TickRateTracker.class",
                "com/github/alexmodguy/alexscaves/server/event/CommonEvents.class"
            };
            case "cat" -> new String[]{
                "com/github/L_Ender/lionfishapi/mixin/EntityMixin.class",
                "com/github/L_Ender/cataclysm/mixin/LivingEntityMixin.class"
            };
            case "goety" -> new String[]{
                "com/Polarice3/Goety/mixin/LivingEntityMixin.class",
                "com/Polarice3/Goety/mixin/EntityMixin.class",
                "com/Polarice3/Goety/mixin/SensorMixin.class",
                "com/Polarice3/Goety/utils/MiscCapHelper.class",
                "com/Polarice3/Goety/common/events/ModEvents.class",
                "com/Polarice3/Goety/utils/CuriosFinder.class",
                "com/Vivideru/Goety/common/events/VivideruCommonEvents.class"
            };
            case "iaf" -> new String[]{
                "dev/vladeezyy/iceandfire/neoforge/IceAndFireNeoForge.class",
                "com/github/alexthe666/iceandfire/entity/ai/AiDebug.class",
                "com/github/alexthe666/iceandfire/entity/props/CapabilityHandler.class"
            };
            case "am" -> new String[]{
                "com/github/alexthe666/alexsmobs/event/ServerEvents.class",
                "com/github/alexthe666/alexsmobs/misc/AMCompat.class"
            };
            case "arp" -> new String[]{
                "net/arphex/procedures/EntitiesTickProcedure.class",
                "net/arphex/procedures/DimensionTickProcedure.class",
                "net/arphex/procedures/GameModeDetectorProcedure.class"
            };
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static boolean hasMarkerField(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        for (FieldNode fn : cn.fields) {
            if (MARKER_FIELD.equals(fn.name)) return true;
        }
        return false;
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry e) throws IOException {
        try (InputStream is = zf.getInputStream(e)) {
            return is.readAllBytes();
        }
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerifyClass(ClassNode cn, byte[] originalOrNull) {
        if (cn.version > CLASS_VERSION) {
            throw new IllegalStateException("Class version > 69 in " + cn.name + ": " + cn.version);
        }
        // Duplicate (name, desc) member guard
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String k = fn.name + "\0" + fn.desc;
            if (!fieldKeys.add(k)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String k = mn.name + "\0" + mn.desc;
            if (!methodKeys.add(k)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + mn.name + " " + mn.desc);
            }
        }

        ClassWriter cw = (originalOrNull != null)
            ? new ClassWriter(new ClassReader(originalOrNull), ClassWriter.COMPUTE_MAXS)
            : new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out);
        return out;
    }

    private static void verifyClassBytes(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Emitted class major > 69: " + major);
        }
        // Structural check via CheckClassAdapter
        StringWriter sw = new StringWriter();
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        // BasicVerifier across every method
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Set<String> fset = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fset.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Verified duplicate field in " + cn.name + ": " + f.name + f.desc);
            }
        }
        Set<String> mset = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mset.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Verified duplicate method in " + cn.name + ": " + m.name + m.desc);
            }
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, m);
            } catch (Throwable t) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + m.name + m.desc + ": " + t.getMessage(), t);
            }
        }
    }

    private static void ensureMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER_FIELD.equals(fn.name)) return;
        }
        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            MARKER_FIELD, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static MethodNode findMethodByName(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return mn;
        }
        return null;
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    private static boolean replaceMethodCall(MethodNode mn, int opcode, String owner, String name, String desc,
                                             String newOwner, String newName, String newDesc) {
        boolean changed = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.getOpcode() == opcode && min.owner.equals(owner) && min.name.equals(name) && min.desc.equals(desc)) {
                    min.setOpcode(INVOKESTATIC);
                    min.owner = newOwner;
                    min.name = newName;
                    min.desc = newDesc;
                    min.itf = false;
                    changed = true;
                }
            }
        }
        return changed;
    }

    private static boolean replaceHasEffect(MethodNode mn, String helper) {
        boolean c = false;
        c |= replaceMethodCall(mn, INVOKEVIRTUAL, LIV, "hasEffect", "(L" + HLD + ";)Z",
            helper, "hasEffectFast", "(L" + LIV + ";L" + HLD + ";)Z");
        c |= replaceMethodCall(mn, INVOKEVIRTUAL, MOB, "hasEffect", "(L" + HLD + ";)Z",
            helper, "hasEffectFast", "(L" + LIV + ";L" + HLD + ";)Z");
        return c;
    }

    private static boolean replaceGetBlockStateLoaded(MethodNode mn, String helper) {
        boolean c = false;
        c |= replaceMethodCall(mn, INVOKEVIRTUAL, LVL, "getBlockState", "(L" + BPOS + ";)L" + BST + ";",
            helper, "getLoadedBlockState", "(L" + LVL + ";L" + BPOS + ";)L" + BST + ";");
        c |= replaceMethodCall(mn, INVOKEVIRTUAL, SLVL, "getBlockState", "(L" + BPOS + ";)L" + BST + ";",
            helper, "getLoadedBlockState", "(L" + LVL + ";L" + BPOS + ";)L" + BST + ";");
        return c;
    }

    private static boolean replaceGetFluidStateLoaded(MethodNode mn, String helper) {
        boolean c = false;
        c |= replaceMethodCall(mn, INVOKEVIRTUAL, LVL, "getFluidState", "(L" + BPOS + ";)L" + FST + ";",
            helper, "getLoadedFluidState", "(L" + LVL + ";L" + BPOS + ";)L" + FST + ";");
        c |= replaceMethodCall(mn, INVOKEVIRTUAL, SLVL, "getFluidState", "(L" + BPOS + ";)L" + FST + ";",
            helper, "getLoadedFluidState", "(L" + LVL + ";L" + BPOS + ";)L" + FST + ";");
        return c;
    }

    private static boolean replaceSetBaseValue(MethodNode mn, String helper) {
        return replaceMethodCall(mn, INVOKEVIRTUAL, ATTI, "setBaseValue", "(D)V",
            helper, "setBaseValueIfChanged", "(L" + ATTI + ";D)V");
    }

    private static boolean isSigEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean applyJar(String kind, Path jarPath) throws Exception {
        if (checkJar(kind, jarPath)) {
            return false;
        }
        Map<String, byte[]> additions = new LinkedHashMap<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        // Generate helper class
        String helperEntry = helperEntryName(kind);
        byte[] helperBytes = buildHelperClass(kind);
        additions.put(helperEntry, helperBytes);

        // Read and transform target classes
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class")) continue;
                if (!shouldInspect(kind, name)) continue;
                byte[] orig = readEntry(zf, ze);
                byte[] patched = transformClass(kind, name, orig);
                if (patched != null) {
                    replacements.put(name, patched);
                }
            }
        }

        // Verify all sentinels were transformed
        for (String sentinel : sentinelClasses(kind)) {
            if (!replacements.containsKey(sentinel)) {
                throw new IllegalStateException("Expected sentinel class was not patched in [" + kind + "]: " + sentinel);
            }
        }

        // Atomic rewrite preserving ZIP_STORED on META-INF/jarjar/*.jar and stripping sigs
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".opt7_tmp");
        Files.deleteIfExists(tmp);
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Set<String> written = new HashSet<>();
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSigEntry(name)) continue;
                    if (!written.add(name)) {
                        throw new IllegalStateException("Duplicate entry in source JAR: " + name);
                    }
                    byte[] data;
                    if (replacements.containsKey(name)) {
                        data = replacements.get(name);
                    } else if (additions.containsKey(name)) {
                        data = additions.get(name);
                    } else {
                        data = readEntry(zin, in);
                    }
                    writeZipEntry(zout, in, data);
                }
                for (Map.Entry<String, byte[]> add : additions.entrySet()) {
                    if (written.contains(add.getKey())) continue;
                    written.add(add.getKey());
                    ZipEntry ne = new ZipEntry(add.getKey());
                    ne.setTime(FIXED_TIME_MS);
                    ne.setMethod(ZipEntry.DEFLATED);
                    zout.putNextEntry(ne);
                    zout.write(add.getValue());
                    zout.closeEntry();
                }
            }
            // Validate temp JAR zip integrity
            try (ZipFile zchk = new ZipFile(tmp.toFile())) {
                Enumeration<? extends ZipEntry> en = zchk.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    try (InputStream is = zchk.getInputStream(ze)) {
                        byte[] buf = new byte[8192];
                        while (is.read(buf) != -1) { /* drain to verify CRC */ }
                    }
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmp);
        }
        return true;
    }

    private static void writeZipEntry(ZipOutputStream zout, ZipEntry src, byte[] data) throws IOException {
        String name = src.getName();
        String low = name.toLowerCase(Locale.ROOT);
        boolean forceStored = src.isDirectory() || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"))
            || src.getMethod() == ZipEntry.STORED;
        ZipEntry dst = new ZipEntry(name);
        if (src.getTime() != -1L) dst.setTime(src.getTime());
        if (src.getComment() != null) dst.setComment(src.getComment());
        if (forceStored) {
            dst.setMethod(ZipEntry.STORED);
            dst.setSize(data.length);
            dst.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            dst.setCrc(crc.getValue());
        } else {
            dst.setMethod(ZipEntry.DEFLATED);
        }
        zout.putNextEntry(dst);
        if (data.length > 0) zout.write(data);
        zout.closeEntry();
    }

    // ==================== HELPER CLASS GENERATION ====================

    private static void addCommonHasEffectFast(ClassNode cn) {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasEffectFast",
            "(L" + LIV + ";L" + HLD + ";)Z", null, null);
        LabelNode lFalse = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(IFNULL, lFalse));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getActiveEffectsMap", "()L" + MAP_T + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(IFNULL, lFalse));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP_T, "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(IFNE, lFalse));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "hasEffect", "(L" + HLD + ";)Z", false));
        mn.instructions.add(new InsnNode(IRETURN));
        mn.instructions.add(lFalse);
        mn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LIV, HLD}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mn);
    }

    private static void addCommonGetLoadedBlockState(ClassNode cn) {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getLoadedBlockState",
            "(L" + LVL + ";L" + BPOS + ";)L" + BST + ";", null, null);
        LabelNode lAir = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(IFNULL, lAir));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(IFNULL, lAir));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isLoaded", "(L" + BPOS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lAir));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "getBlockState", "(L" + BPOS + ";)L" + BST + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.instructions.add(lAir);
        mn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LVL, BPOS}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, BLKS, "AIR", "Lnet/minecraft/world/level/block/Block;"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()L" + BST + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
    }

    private static void addCommonGetLoadedFluidState(ClassNode cn) {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getLoadedFluidState",
            "(L" + LVL + ";L" + BPOS + ";)L" + FST + ";", null, null);
        LabelNode lEmpty = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(IFNULL, lEmpty));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(IFNULL, lEmpty));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isLoaded", "(L" + BPOS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lEmpty));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "getFluidState", "(L" + BPOS + ";)L" + FST + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.instructions.add(lEmpty);
        mn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LVL, BPOS}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, FLDS, "EMPTY", "Lnet/minecraft/world/level/material/Fluid;"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/material/Fluid", "defaultFluidState", "()L" + FST + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
    }

    private static void addCommonSetBaseValueIfChanged(ClassNode cn) {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "setBaseValueIfChanged",
            "(L" + ATTI + ";D)V", null, null);
        LabelNode lRet = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(IFNULL, lRet));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ATTI, "getBaseValue", "()D", false));
        mn.instructions.add(new VarInsnNode(DLOAD, 1));
        mn.instructions.add(new InsnNode(DCMPL));
        mn.instructions.add(new JumpInsnNode(IFEQ, lRet));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(DLOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ATTI, "setBaseValue", "(D)V", false));
        mn.instructions.add(lRet);
        mn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{ATTI, DOUBLE}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mn);
    }

    private static ClassNode newHelperSkeleton(String internalName) {
        ClassNode cn = new ClassNode();
        cn.version = CLASS_VERSION;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = internalName;
        cn.superName = "java/lang/Object";
        ensureMarker(cn);
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);
        return cn;
    }

    private static byte[] buildHelperClass(String kind) {
        return switch (kind) {
            case "ac" -> buildAcHelper();
            case "cat" -> buildCatHelper();
            case "goety" -> buildGoetyHelper();
            case "iaf" -> buildIafHelper();
            case "am" -> buildAmHelper();
            case "arp" -> buildArpHelper();
            default -> throw new IllegalArgumentException(kind);
        };
    }

    // ---- 1. AlexsCaves Helper ----
    private static byte[] buildAcHelper() {
        String self = "com/github/alexmodguy/alexscaves/OalgoOpt7Fast";
        String csd = "com/github/alexthe666/citadel/server/world/CitadelServerData";
        String mcs = "net/minecraft/server/MinecraftServer";
        ClassNode cn = newHelperSkeleton(self);
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "ACTIVE_MOVING_BLOCKS", "L" + AINT_T + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "citadelCache", "[Ljava/lang/Object;", null, null));

        // <clinit>
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, AINT_T));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new InsnNode(ICONST_0));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, AINT_T, "<init>", "(I)V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, self, "ACTIVE_MOVING_BLOCKS", "L" + AINT_T + ";"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // incMovingBlocks()
        MethodNode inc = new MethodNode(ACC_PUBLIC | ACC_STATIC, "incMovingBlocks", "()V", null, null);
        inc.instructions.add(new FieldInsnNode(GETSTATIC, self, "ACTIVE_MOVING_BLOCKS", "L" + AINT_T + ";"));
        inc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AINT_T, "incrementAndGet", "()I", false));
        inc.instructions.add(new InsnNode(POP));
        inc.instructions.add(new InsnNode(RETURN));
        cn.methods.add(inc);

        // decMovingBlocks() with clamp >= 0
        MethodNode dec = new MethodNode(ACC_PUBLIC | ACC_STATIC, "decMovingBlocks", "()V", null, null);
        LabelNode lOk = new LabelNode();
        dec.instructions.add(new FieldInsnNode(GETSTATIC, self, "ACTIVE_MOVING_BLOCKS", "L" + AINT_T + ";"));
        dec.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AINT_T, "decrementAndGet", "()I", false));
        dec.instructions.add(new JumpInsnNode(IFGE, lOk));
        dec.instructions.add(new FieldInsnNode(GETSTATIC, self, "ACTIVE_MOVING_BLOCKS", "L" + AINT_T + ";"));
        dec.instructions.add(new InsnNode(ICONST_0));
        dec.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AINT_T, "set", "(I)V", false));
        dec.instructions.add(lOk);
        dec.instructions.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        dec.instructions.add(new InsnNode(RETURN));
        cn.methods.add(dec);

        // hasActiveMovingBlocks()
        MethodNode has = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasActiveMovingBlocks", "()Z", null, null);
        LabelNode lZero = new LabelNode();
        has.instructions.add(new FieldInsnNode(GETSTATIC, self, "ACTIVE_MOVING_BLOCKS", "L" + AINT_T + ";"));
        has.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AINT_T, "get", "()I", false));
        has.instructions.add(new JumpInsnNode(IFLE, lZero));
        has.instructions.add(new InsnNode(ICONST_1));
        has.instructions.add(new InsnNode(IRETURN));
        has.instructions.add(lZero);
        has.instructions.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        has.instructions.add(new InsnNode(ICONST_0));
        has.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(has);

        // getCachedCitadelServerData(MinecraftServer)
        MethodNode gcsd = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getCachedCitadelServerData",
            "(L" + mcs + ";)L" + csd + ";", null, null);
        LabelNode lNotNull = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lNoOw = new LabelNode();
        gcsd.instructions.add(new VarInsnNode(ALOAD, 0));
        gcsd.instructions.add(new JumpInsnNode(IFNONNULL, lNotNull));
        gcsd.instructions.add(new InsnNode(ACONST_NULL));
        gcsd.instructions.add(new InsnNode(ARETURN));
        gcsd.instructions.add(lNotNull);
        gcsd.instructions.add(new FrameNode(F_FULL, 1, new Object[]{mcs}, 0, new Object[]{}));
        gcsd.instructions.add(new FieldInsnNode(GETSTATIC, self, "citadelCache", "[Ljava/lang/Object;"));
        gcsd.instructions.add(new VarInsnNode(ASTORE, 1));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 1));
        gcsd.instructions.add(new JumpInsnNode(IFNULL, lMiss));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 1));
        gcsd.instructions.add(new InsnNode(ICONST_0));
        gcsd.instructions.add(new InsnNode(AALOAD));
        gcsd.instructions.add(new TypeInsnNode(CHECKCAST, WREF_T));
        gcsd.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, WREF_T, "get", "()Ljava/lang/Object;", false));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 0));
        gcsd.instructions.add(new JumpInsnNode(IF_ACMPNE, lMiss));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 1));
        gcsd.instructions.add(new InsnNode(ICONST_1));
        gcsd.instructions.add(new InsnNode(AALOAD));
        gcsd.instructions.add(new TypeInsnNode(CHECKCAST, csd));
        gcsd.instructions.add(new InsnNode(ARETURN));
        gcsd.instructions.add(lMiss);
        gcsd.instructions.add(new FrameNode(F_FULL, 1, new Object[]{mcs}, 0, new Object[]{}));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 0));
        gcsd.instructions.add(new FieldInsnNode(GETSTATIC, LVL, "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        gcsd.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, mcs, "getLevel",
            "(Lnet/minecraft/resources/ResourceKey;)L" + SLVL + ";", false));
        gcsd.instructions.add(new VarInsnNode(ASTORE, 2));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 2));
        gcsd.instructions.add(new JumpInsnNode(IFNULL, lNoOw));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 2));
        gcsd.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, SLVL, "getDataStorage",
            "()Lnet/minecraft/world/level/storage/SavedDataStorage;", false));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 0));
        gcsd.instructions.add(new MethodInsnNode(INVOKESTATIC, csd, "type",
            "(L" + mcs + ";)Lnet/minecraft/world/level/saveddata/SavedDataType;", false));
        gcsd.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/storage/SavedDataStorage",
            "computeIfAbsent", "(Lnet/minecraft/world/level/saveddata/SavedDataType;)Lnet/minecraft/world/level/saveddata/SavedData;", false));
        gcsd.instructions.add(new TypeInsnNode(CHECKCAST, csd));
        gcsd.instructions.add(new VarInsnNode(ASTORE, 3));
        gcsd.instructions.add(new InsnNode(ICONST_2));
        gcsd.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        gcsd.instructions.add(new InsnNode(DUP));
        gcsd.instructions.add(new InsnNode(ICONST_0));
        gcsd.instructions.add(new TypeInsnNode(NEW, WREF_T));
        gcsd.instructions.add(new InsnNode(DUP));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 0));
        gcsd.instructions.add(new MethodInsnNode(INVOKESPECIAL, WREF_T, "<init>", "(Ljava/lang/Object;)V", false));
        gcsd.instructions.add(new InsnNode(AASTORE));
        gcsd.instructions.add(new InsnNode(DUP));
        gcsd.instructions.add(new InsnNode(ICONST_1));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 3));
        gcsd.instructions.add(new InsnNode(AASTORE));
        gcsd.instructions.add(new FieldInsnNode(PUTSTATIC, self, "citadelCache", "[Ljava/lang/Object;"));
        gcsd.instructions.add(new VarInsnNode(ALOAD, 3));
        gcsd.instructions.add(new InsnNode(ARETURN));
        gcsd.instructions.add(lNoOw);
        gcsd.instructions.add(new FrameNode(F_FULL, 1, new Object[]{mcs}, 0, new Object[]{}));
        gcsd.instructions.add(new InsnNode(ACONST_NULL));
        gcsd.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(gcsd);

        addCommonHasEffectFast(cn);
        addCommonGetLoadedBlockState(cn);
        addCommonSetBaseValueIfChanged(cn);
        return writeAndVerifyClass(cn, null);
    }

    // ---- 2. Cataclysm Helper ----
    private static byte[] buildCatHelper() {
        String self = "com/github/L_Ender/lionfishapi/OalgoOpt7Fast";
        String evT = "com/github/L_Ender/lionfishapi/server/event/StandOnFluidEvent";
        ClassNode cn = newHelperSkeleton(self);
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "TL_POS", "L" + TL_T + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OFF_X", "[I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OFF_Y", "[I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OFF_Z", "[I", null, null));

        // <clinit>: OFF_X={0,0,0,-1,-1,-1}, OFF_Y={0,-1,0,0,-1,0}, OFF_Z={0,0,-1,0,0,-1}
        MethodNode cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new TypeInsnNode(NEW, TL_T));
        cl.instructions.add(new InsnNode(DUP));
        cl.instructions.add(new MethodInsnNode(INVOKESPECIAL, TL_T, "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(PUTSTATIC, self, "TL_POS", "L" + TL_T + ";"));
        emitIntArrayField(cl, self, "OFF_X", new int[]{0, 0, 0, -1, -1, -1});
        emitIntArrayField(cl, self, "OFF_Y", new int[]{0, -1, 0, 0, -1, 0});
        emitIntArrayField(cl, self, "OFF_Z", new int[]{0, 0, -1, 0, 0, -1});
        cl.instructions.add(new InsnNode(RETURN));
        cn.methods.add(cl);

        // fluidCollision(Entity self, Vec3 vec) -> Vec3
        // Locals:
        // 0: Entity self, 1: Vec3 vec, 2: LivingEntity living, 3: Level level, 4: BlockPos bp,
        // 5: int bx0, 6: int by0, 7: int bz0, 8: MutableBlockPos mpos,
        // 9-10: double bestY, 11: FluidState highestFluid, 12: AABB bb,
        // 13-14: bbMinX, 15-16: bbMinY, 17-18: bbMinZ, 19-20: bbMaxX, 21-22: bbMaxY, 23-24: bbMaxZ,
        // 25: int i, 26: int x, 27: int y, 28: int z, 29: FluidState fs, 30-31: double sy, 32-33: double candY
        MethodNode fc = new MethodNode(ACC_PUBLIC | ACC_STATIC, "fluidCollision",
            "(L" + ENT + ";L" + VEC3 + ";)L" + VEC3 + ";", null, null);
        LabelNode lRetVec = new LabelNode();
        LabelNode lHaveMpos = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lHaveBb = new LabelNode();
        LabelNode lCont = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();

        fc.instructions.add(new VarInsnNode(ALOAD, 0));
        fc.instructions.add(new TypeInsnNode(INSTANCEOF, LIV));
        fc.instructions.add(new JumpInsnNode(IFEQ, lRetVec));
        fc.instructions.add(new VarInsnNode(ALOAD, 1));
        fc.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        fc.instructions.add(new InsnNode(DCONST_0));
        fc.instructions.add(new InsnNode(DCMPL));
        fc.instructions.add(new JumpInsnNode(IFGT, lRetVec));

        fc.instructions.add(new VarInsnNode(ALOAD, 0));
        fc.instructions.add(new TypeInsnNode(CHECKCAST, LIV));
        fc.instructions.add(new VarInsnNode(ASTORE, 2));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "level", "()L" + LVL + ";", false));
        fc.instructions.add(new VarInsnNode(ASTORE, 3));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "blockPosition", "()L" + BPOS + ";", false));
        fc.instructions.add(new VarInsnNode(ASTORE, 4));
        fc.instructions.add(new VarInsnNode(ALOAD, 4));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        fc.instructions.add(new VarInsnNode(ISTORE, 5));
        fc.instructions.add(new VarInsnNode(ALOAD, 4));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        fc.instructions.add(new VarInsnNode(ISTORE, 6));
        fc.instructions.add(new VarInsnNode(ALOAD, 4));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        fc.instructions.add(new VarInsnNode(ISTORE, 7));

        // ThreadLocal<MutableBlockPos>
        fc.instructions.add(new FieldInsnNode(GETSTATIC, self, "TL_POS", "L" + TL_T + ";"));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TL_T, "get", "()Ljava/lang/Object;", false));
        fc.instructions.add(new TypeInsnNode(CHECKCAST, MPOS));
        fc.instructions.add(new VarInsnNode(ASTORE, 8));
        fc.instructions.add(new VarInsnNode(ALOAD, 8));
        fc.instructions.add(new JumpInsnNode(IFNONNULL, lHaveMpos));
        fc.instructions.add(new TypeInsnNode(NEW, MPOS));
        fc.instructions.add(new InsnNode(DUP));
        fc.instructions.add(new MethodInsnNode(INVOKESPECIAL, MPOS, "<init>", "()V", false));
        fc.instructions.add(new VarInsnNode(ASTORE, 8));
        fc.instructions.add(new FieldInsnNode(GETSTATIC, self, "TL_POS", "L" + TL_T + ";"));
        fc.instructions.add(new VarInsnNode(ALOAD, 8));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, TL_T, "set", "(Ljava/lang/Object;)V", false));
        fc.instructions.add(lHaveMpos);
        fc.instructions.add(new FrameNode(F_FULL, 9,
            new Object[]{ENT, VEC3, LIV, LVL, BPOS, INTEGER, INTEGER, INTEGER, MPOS}, 0, new Object[]{}));

        fc.instructions.add(new VarInsnNode(ALOAD, 1));
        fc.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        fc.instructions.add(new VarInsnNode(DSTORE, 9));
        fc.instructions.add(new InsnNode(ACONST_NULL));
        fc.instructions.add(new VarInsnNode(ASTORE, 11));
        fc.instructions.add(new InsnNode(ACONST_NULL));
        fc.instructions.add(new VarInsnNode(ASTORE, 12));
        for (int s : new int[]{13, 15, 17, 19, 21, 23}) {
            fc.instructions.add(new InsnNode(DCONST_0));
            fc.instructions.add(new VarInsnNode(DSTORE, s));
        }
        fc.instructions.add(new InsnNode(ICONST_0));
        fc.instructions.add(new VarInsnNode(ISTORE, 25));

        Object[] loopLocals = new Object[]{
            ENT, VEC3, LIV, LVL, BPOS, INTEGER, INTEGER, INTEGER, MPOS,
            DOUBLE, FST, AABB_T,
            DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
            INTEGER
        };
        fc.instructions.add(lLoop);
        fc.instructions.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        fc.instructions.add(new VarInsnNode(ILOAD, 25));
        fc.instructions.add(new IntInsnNode(BIPUSH, 6));
        fc.instructions.add(new JumpInsnNode(IF_ICMPGE, lAfterLoop));

        // x = bx0 + OFF_X[i]; y = by0 + OFF_Y[i]; z = bz0 + OFF_Z[i]
        fc.instructions.add(new VarInsnNode(ILOAD, 5));
        fc.instructions.add(new FieldInsnNode(GETSTATIC, self, "OFF_X", "[I"));
        fc.instructions.add(new VarInsnNode(ILOAD, 25));
        fc.instructions.add(new InsnNode(IALOAD));
        fc.instructions.add(new InsnNode(IADD));
        fc.instructions.add(new VarInsnNode(ISTORE, 26));

        fc.instructions.add(new VarInsnNode(ILOAD, 6));
        fc.instructions.add(new FieldInsnNode(GETSTATIC, self, "OFF_Y", "[I"));
        fc.instructions.add(new VarInsnNode(ILOAD, 25));
        fc.instructions.add(new InsnNode(IALOAD));
        fc.instructions.add(new InsnNode(IADD));
        fc.instructions.add(new VarInsnNode(ISTORE, 27));

        fc.instructions.add(new VarInsnNode(ILOAD, 7));
        fc.instructions.add(new FieldInsnNode(GETSTATIC, self, "OFF_Z", "[I"));
        fc.instructions.add(new VarInsnNode(ILOAD, 25));
        fc.instructions.add(new InsnNode(IALOAD));
        fc.instructions.add(new InsnNode(IADD));
        fc.instructions.add(new VarInsnNode(ISTORE, 28));

        fc.instructions.add(new VarInsnNode(ALOAD, 8));
        fc.instructions.add(new VarInsnNode(ILOAD, 26));
        fc.instructions.add(new VarInsnNode(ILOAD, 27));
        fc.instructions.add(new VarInsnNode(ILOAD, 28));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        fc.instructions.add(new InsnNode(POP));

        fc.instructions.add(new VarInsnNode(ALOAD, 3));
        fc.instructions.add(new VarInsnNode(ALOAD, 8));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isLoaded", "(L" + BPOS + ";)Z", false));
        fc.instructions.add(new JumpInsnNode(IFEQ, lCont));

        fc.instructions.add(new VarInsnNode(ALOAD, 3));
        fc.instructions.add(new VarInsnNode(ALOAD, 8));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "getFluidState", "(L" + BPOS + ";)L" + FST + ";", false));
        fc.instructions.add(new VarInsnNode(ASTORE, 29));
        fc.instructions.add(new VarInsnNode(ALOAD, 29));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, FST, "isEmpty", "()Z", false));
        fc.instructions.add(new JumpInsnNode(IFNE, lCont));

        // Lazy BB fetch
        fc.instructions.add(new VarInsnNode(ALOAD, 12));
        fc.instructions.add(new JumpInsnNode(IFNONNULL, lHaveBb));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getBoundingBox", "()L" + AABB_T + ";", false));
        fc.instructions.add(new VarInsnNode(ASTORE, 12));
        emitBbBound(fc, 12, "minX", DSUB, 13);
        emitBbBound(fc, 12, "minY", DSUB, 15);
        emitBbBound(fc, 12, "minZ", DSUB, 17);
        emitBbBound(fc, 12, "maxX", DADD, 19);
        emitBbBound(fc, 12, "maxY", DADD, 21);
        emitBbBound(fc, 12, "maxZ", DADD, 23);

        Object[] innerLocals = new Object[]{
            ENT, VEC3, LIV, LVL, BPOS, INTEGER, INTEGER, INTEGER, MPOS,
            DOUBLE, FST, AABB_T,
            DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
            INTEGER, INTEGER, INTEGER, INTEGER, FST
        };
        fc.instructions.add(lHaveBb);
        fc.instructions.add(new FrameNode(F_FULL, innerLocals.length, innerLocals, 0, new Object[]{}));

        // sy = (double)((float)y + fs.getOwnHeight())
        fc.instructions.add(new VarInsnNode(ILOAD, 27));
        fc.instructions.add(new InsnNode(I2F));
        fc.instructions.add(new VarInsnNode(ALOAD, 29));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, FST, "getOwnHeight", "()F", false));
        fc.instructions.add(new InsnNode(FADD));
        fc.instructions.add(new InsnNode(F2D));
        fc.instructions.add(new VarInsnNode(DSTORE, 30));

        // Exact overlap vs Shapes.joinIsNotEmpty(Shapes.block().move(x, sy, z), Shapes.create(bb.inflate(0.5)), AND)
        // x + 1.0 > bbMinX + 1e-7 && x < bbMaxX - 1e-7 && sy + 1.0 > bbMinY + 1e-7 && sy < bbMaxY - 1e-7 && z + 1.0 > bbMinZ + 1e-7 && z < bbMaxZ - 1e-7
        emitAxisOverlapInt(fc, 26, 13, 19, lCont);
        emitAxisOverlapDbl(fc, 30, 15, 21, lCont);
        emitAxisOverlapInt(fc, 28, 17, 23, lCont);

        // candY = (sy + 1.0) - living.getY() - 1.0
        fc.instructions.add(new VarInsnNode(DLOAD, 30));
        fc.instructions.add(new InsnNode(DCONST_1));
        fc.instructions.add(new InsnNode(DADD));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getY", "()D", false));
        fc.instructions.add(new InsnNode(DSUB));
        fc.instructions.add(new InsnNode(DCONST_1));
        fc.instructions.add(new InsnNode(DSUB));
        fc.instructions.add(new VarInsnNode(DSTORE, 32));
        fc.instructions.add(new VarInsnNode(DLOAD, 9));
        fc.instructions.add(new VarInsnNode(DLOAD, 32));
        fc.instructions.add(new InsnNode(DCMPG));
        fc.instructions.add(new JumpInsnNode(IFGE, lCont));
        fc.instructions.add(new VarInsnNode(DLOAD, 32));
        fc.instructions.add(new VarInsnNode(DSTORE, 9));
        fc.instructions.add(new VarInsnNode(ALOAD, 29));
        fc.instructions.add(new VarInsnNode(ASTORE, 11));

        fc.instructions.add(lCont);
        fc.instructions.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        fc.instructions.add(new IincInsnNode(25, 1));
        fc.instructions.add(new JumpInsnNode(GOTO, lLoop));

        fc.instructions.add(lAfterLoop);
        fc.instructions.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        fc.instructions.add(new VarInsnNode(ALOAD, 11));
        fc.instructions.add(new JumpInsnNode(IFNULL, lRetVec));

        // StandOnFluidEvent
        fc.instructions.add(new TypeInsnNode(NEW, evT));
        fc.instructions.add(new InsnNode(DUP));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new VarInsnNode(ALOAD, 11));
        fc.instructions.add(new MethodInsnNode(INVOKESPECIAL, evT, "<init>", "(L" + LIV + ";L" + FST + ";)V", false));
        fc.instructions.add(new VarInsnNode(ASTORE, 26));
        fc.instructions.add(new FieldInsnNode(GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
        fc.instructions.add(new VarInsnNode(ALOAD, 26));
        fc.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "post",
            "(Lnet/neoforged/bus/api/Event;)Lnet/neoforged/bus/api/Event;", true));
        fc.instructions.add(new InsnNode(POP));
        fc.instructions.add(new VarInsnNode(ALOAD, 26));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, evT, "isCanceled", "()Z", false));
        fc.instructions.add(new JumpInsnNode(IFEQ, lRetVec));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "resetFallDistance", "()V", false));
        fc.instructions.add(new VarInsnNode(ALOAD, 2));
        fc.instructions.add(new InsnNode(ICONST_1));
        fc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "setOnGround", "(Z)V", false));
        fc.instructions.add(new TypeInsnNode(NEW, VEC3));
        fc.instructions.add(new InsnNode(DUP));
        fc.instructions.add(new VarInsnNode(ALOAD, 1));
        fc.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        fc.instructions.add(new VarInsnNode(DLOAD, 9));
        fc.instructions.add(new VarInsnNode(ALOAD, 1));
        fc.instructions.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        fc.instructions.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        fc.instructions.add(new InsnNode(ARETURN));

        fc.instructions.add(lRetVec);
        fc.instructions.add(new FrameNode(F_FULL, 2, new Object[]{ENT, VEC3}, 0, new Object[]{}));
        fc.instructions.add(new VarInsnNode(ALOAD, 1));
        fc.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(fc);

        addCommonHasEffectFast(cn);
        addCommonGetLoadedBlockState(cn);
        addCommonGetLoadedFluidState(cn);
        return writeAndVerifyClass(cn, null);
    }

    private static void emitIntArrayField(MethodNode cl, String owner, String name, int[] vals) {
        cl.instructions.add(new IntInsnNode(BIPUSH, vals.length));
        cl.instructions.add(new IntInsnNode(NEWARRAY, T_INT));
        for (int i = 0; i < vals.length; i++) {
            cl.instructions.add(new InsnNode(DUP));
            cl.instructions.add(new IntInsnNode(BIPUSH, i));
            cl.instructions.add(new IntInsnNode(BIPUSH, vals[i]));
            cl.instructions.add(new InsnNode(IASTORE));
        }
        cl.instructions.add(new FieldInsnNode(PUTSTATIC, owner, name, "[I"));
    }

    private static void emitBbBound(MethodNode mn, int bbSlot, String field, int op, int dstSlot) {
        mn.instructions.add(new VarInsnNode(ALOAD, bbSlot));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB_T, field, "D"));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        mn.instructions.add(new InsnNode(op));
        mn.instructions.add(new VarInsnNode(DSTORE, dstSlot));
    }

    private static void emitAxisOverlapInt(MethodNode mn, int intSlot, int minSlot, int maxSlot, LabelNode lCont) {
        // (double)v + 1.0 > min + 1e-7
        mn.instructions.add(new VarInsnNode(ILOAD, intSlot));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new InsnNode(DCONST_1));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(DLOAD, minSlot));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(1.0e-7d)));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new InsnNode(DCMPL));
        mn.instructions.add(new JumpInsnNode(IFLE, lCont));
        // (double)v < max - 1e-7
        mn.instructions.add(new VarInsnNode(ILOAD, intSlot));
        mn.instructions.add(new InsnNode(I2D));
        mn.instructions.add(new VarInsnNode(DLOAD, maxSlot));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(1.0e-7d)));
        mn.instructions.add(new InsnNode(DSUB));
        mn.instructions.add(new InsnNode(DCMPG));
        mn.instructions.add(new JumpInsnNode(IFGE, lCont));
    }

    private static void emitAxisOverlapDbl(MethodNode mn, int dblSlot, int minSlot, int maxSlot, LabelNode lCont) {
        mn.instructions.add(new VarInsnNode(DLOAD, dblSlot));
        mn.instructions.add(new InsnNode(DCONST_1));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new VarInsnNode(DLOAD, minSlot));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(1.0e-7d)));
        mn.instructions.add(new InsnNode(DADD));
        mn.instructions.add(new InsnNode(DCMPL));
        mn.instructions.add(new JumpInsnNode(IFLE, lCont));
        mn.instructions.add(new VarInsnNode(DLOAD, dblSlot));
        mn.instructions.add(new VarInsnNode(DLOAD, maxSlot));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(1.0e-7d)));
        mn.instructions.add(new InsnNode(DSUB));
        mn.instructions.add(new InsnNode(DCMPG));
        mn.instructions.add(new JumpInsnNode(IFGE, lCont));
    }

    // ---- 3. Goety Helper ----
    private static byte[] buildGoetyHelper() {
        String self = "com/Polarice3/Goety/utils/OalgoOpt7Fast";
        String apostle = "com/Polarice3/Goety/common/entities/boss/Apostle";
        String monolith = "com/Polarice3/Goety/common/entities/neutral/AbstractObsidianMonolith";
        String prisoner = "com/Polarice3/Goety/common/entities/ally/illager/raider/Prisoner";
        String curiosLoaded = "com/Polarice3/Goety/compat/curios/CuriosLoaded";
        String curiosApi = "top/theillusivec4/curios/api/CuriosApi";
        String curiosHandler = "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler";
        String slotResult = "top/theillusivec4/curios/api/SlotResult";
        String brain = "net/minecraft/world/entity/ai/Brain";
        String nvle = "net/minecraft/world/entity/ai/memory/NearestVisibleLivingEntities";
        String mmt = "net/minecraft/world/entity/ai/memory/MemoryModuleType";

        ClassNode cn = newHelperSkeleton(self);
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "defaultSpinTex", "L" + ID_T + ";", null, null));

        addCommonHasEffectFast(cn);
        addCommonGetLoadedBlockState(cn);
        addCommonGetLoadedFluidState(cn);

        // defaultSpinTexture() -> Identifier
        MethodNode dst = new MethodNode(ACC_PUBLIC | ACC_STATIC, "defaultSpinTexture", "()L" + ID_T + ";", null, null);
        LabelNode lHit = new LabelNode();
        dst.instructions.add(new FieldInsnNode(GETSTATIC, self, "defaultSpinTex", "L" + ID_T + ";"));
        dst.instructions.add(new VarInsnNode(ASTORE, 0));
        dst.instructions.add(new VarInsnNode(ALOAD, 0));
        dst.instructions.add(new JumpInsnNode(IFNONNULL, lHit));
        dst.instructions.add(new LdcInsnNode("textures/entity/trident_riptide.png"));
        dst.instructions.add(new MethodInsnNode(INVOKESTATIC, ID_T, "parse", "(Ljava/lang/String;)L" + ID_T + ";", false));
        dst.instructions.add(new VarInsnNode(ASTORE, 0));
        dst.instructions.add(new VarInsnNode(ALOAD, 0));
        dst.instructions.add(new FieldInsnNode(PUTSTATIC, self, "defaultSpinTex", "L" + ID_T + ";"));
        dst.instructions.add(lHit);
        dst.instructions.add(new FrameNode(F_FULL, 1, new Object[]{ID_T}, 0, new Object[]{}));
        dst.instructions.add(new VarInsnNode(ALOAD, 0));
        dst.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(dst);

        // followRangeIfNeeded(Mob) -> double
        MethodNode fr = new MethodNode(ACC_PUBLIC | ACC_STATIC, "followRangeIfNeeded", "(L" + MOB + ";)D", null, null);
        LabelNode lCalc = new LabelNode();
        LabelNode lDef = new LabelNode();
        fr.instructions.add(new VarInsnNode(ALOAD, 0));
        fr.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getTarget", "()L" + LIV + ";", false));
        fr.instructions.add(new VarInsnNode(ASTORE, 1));
        fr.instructions.add(new VarInsnNode(ALOAD, 1));
        fr.instructions.add(new TypeInsnNode(INSTANCEOF, apostle));
        fr.instructions.add(new JumpInsnNode(IFNE, lCalc));
        fr.instructions.add(new VarInsnNode(ALOAD, 1));
        fr.instructions.add(new TypeInsnNode(INSTANCEOF, monolith));
        fr.instructions.add(new JumpInsnNode(IFEQ, lDef));
        fr.instructions.add(lCalc);
        fr.instructions.add(new FrameNode(F_FULL, 2, new Object[]{MOB, LIV}, 0, new Object[]{}));
        fr.instructions.add(new VarInsnNode(ALOAD, 0));
        fr.instructions.add(new FieldInsnNode(GETSTATIC, ATTS, "FOLLOW_RANGE", "L" + HLD + ";"));
        fr.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getAttribute", "(L" + HLD + ";)L" + ATTI + ";", false));
        fr.instructions.add(new JumpInsnNode(IFNULL, lDef));
        fr.instructions.add(new VarInsnNode(ALOAD, 0));
        fr.instructions.add(new FieldInsnNode(GETSTATIC, ATTS, "FOLLOW_RANGE", "L" + HLD + ";"));
        fr.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getAttributeValue", "(L" + HLD + ";)D", false));
        fr.instructions.add(new LdcInsnNode(Double.valueOf(2.0d)));
        fr.instructions.add(new InsnNode(DMUL));
        fr.instructions.add(new InsnNode(DRETURN));
        fr.instructions.add(lDef);
        fr.instructions.add(new FrameNode(F_FULL, 2, new Object[]{MOB, LIV}, 0, new Object[]{}));
        fr.instructions.add(new LdcInsnNode(Double.valueOf(32.0d)));
        fr.instructions.add(new InsnNode(DRETURN));
        cn.methods.add(fr);

        // anyLoadedBlockState(Level, AABB, Predicate) -> boolean
        // Locals: 0:Level, 1:AABB, 2:Predicate, 3:minX, 4:maxX, 5:minY, 6:maxY, 7:minZ, 8:maxZ, 9:MutableBlockPos, 10:x, 11:y, 12:z
        MethodNode abs = new MethodNode(ACC_PUBLIC | ACC_STATIC, "anyLoadedBlockState",
            "(L" + LVL + ";L" + AABB_T + ";L" + PRED_T + ";)Z", null, null);
        LabelNode lRetFalse = new LabelNode();
        LabelNode lX = new LabelNode();
        LabelNode lY = new LabelNode();
        LabelNode lZ = new LabelNode();
        LabelNode lNextZ = new LabelNode();
        LabelNode lNextY = new LabelNode();
        LabelNode lNextX = new LabelNode();
        abs.instructions.add(new VarInsnNode(ALOAD, 0));
        abs.instructions.add(new JumpInsnNode(IFNULL, lRetFalse));
        abs.instructions.add(new VarInsnNode(ALOAD, 1));
        abs.instructions.add(new JumpInsnNode(IFNULL, lRetFalse));
        emitFloorField(abs, 1, "minX", 3);
        emitFloorField(abs, 1, "maxX", 4);
        emitFloorField(abs, 1, "minY", 5);
        emitFloorField(abs, 1, "maxY", 6);
        emitFloorField(abs, 1, "minZ", 7);
        emitFloorField(abs, 1, "maxZ", 8);
        abs.instructions.add(new TypeInsnNode(NEW, MPOS));
        abs.instructions.add(new InsnNode(DUP));
        abs.instructions.add(new MethodInsnNode(INVOKESPECIAL, MPOS, "<init>", "()V", false));
        abs.instructions.add(new VarInsnNode(ASTORE, 9));

        abs.instructions.add(new VarInsnNode(ILOAD, 3));
        abs.instructions.add(new VarInsnNode(ISTORE, 10));
        abs.instructions.add(lX);
        abs.instructions.add(new FrameNode(F_FULL, 11,
            new Object[]{LVL, AABB_T, PRED_T, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MPOS, INTEGER}, 0, new Object[]{}));
        abs.instructions.add(new VarInsnNode(ILOAD, 10));
        abs.instructions.add(new VarInsnNode(ILOAD, 4));
        abs.instructions.add(new JumpInsnNode(IF_ICMPGT, lRetFalse));

        abs.instructions.add(new VarInsnNode(ILOAD, 5));
        abs.instructions.add(new VarInsnNode(ISTORE, 11));
        abs.instructions.add(lY);
        abs.instructions.add(new FrameNode(F_FULL, 12,
            new Object[]{LVL, AABB_T, PRED_T, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MPOS, INTEGER, INTEGER}, 0, new Object[]{}));
        abs.instructions.add(new VarInsnNode(ILOAD, 11));
        abs.instructions.add(new VarInsnNode(ILOAD, 6));
        abs.instructions.add(new JumpInsnNode(IF_ICMPGT, lNextX));

        abs.instructions.add(new VarInsnNode(ILOAD, 7));
        abs.instructions.add(new VarInsnNode(ISTORE, 12));
        abs.instructions.add(lZ);
        abs.instructions.add(new FrameNode(F_FULL, 13,
            new Object[]{LVL, AABB_T, PRED_T, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MPOS, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        abs.instructions.add(new VarInsnNode(ILOAD, 12));
        abs.instructions.add(new VarInsnNode(ILOAD, 8));
        abs.instructions.add(new JumpInsnNode(IF_ICMPGT, lNextY));

        abs.instructions.add(new VarInsnNode(ALOAD, 9));
        abs.instructions.add(new VarInsnNode(ILOAD, 10));
        abs.instructions.add(new VarInsnNode(ILOAD, 11));
        abs.instructions.add(new VarInsnNode(ILOAD, 12));
        abs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        abs.instructions.add(new InsnNode(POP));
        abs.instructions.add(new VarInsnNode(ALOAD, 0));
        abs.instructions.add(new VarInsnNode(ALOAD, 9));
        abs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isLoaded", "(L" + BPOS + ";)Z", false));
        abs.instructions.add(new JumpInsnNode(IFEQ, lNextZ));
        abs.instructions.add(new VarInsnNode(ALOAD, 2));
        abs.instructions.add(new VarInsnNode(ALOAD, 0));
        abs.instructions.add(new VarInsnNode(ALOAD, 9));
        abs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "getBlockState", "(L" + BPOS + ";)L" + BST + ";", false));
        abs.instructions.add(new MethodInsnNode(INVOKEINTERFACE, PRED_T, "test", "(Ljava/lang/Object;)Z", true));
        abs.instructions.add(new JumpInsnNode(IFEQ, lNextZ));
        abs.instructions.add(new InsnNode(ICONST_1));
        abs.instructions.add(new InsnNode(IRETURN));

        abs.instructions.add(lNextZ);
        abs.instructions.add(new FrameNode(F_FULL, 13,
            new Object[]{LVL, AABB_T, PRED_T, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MPOS, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        abs.instructions.add(new IincInsnNode(12, 1));
        abs.instructions.add(new JumpInsnNode(GOTO, lZ));

        abs.instructions.add(lNextY);
        abs.instructions.add(new FrameNode(F_FULL, 12,
            new Object[]{LVL, AABB_T, PRED_T, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MPOS, INTEGER, INTEGER}, 0, new Object[]{}));
        abs.instructions.add(new IincInsnNode(11, 1));
        abs.instructions.add(new JumpInsnNode(GOTO, lY));

        abs.instructions.add(lNextX);
        abs.instructions.add(new FrameNode(F_FULL, 11,
            new Object[]{LVL, AABB_T, PRED_T, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, MPOS, INTEGER}, 0, new Object[]{}));
        abs.instructions.add(new IincInsnNode(10, 1));
        abs.instructions.add(new JumpInsnNode(GOTO, lX));

        abs.instructions.add(lRetFalse);
        abs.instructions.add(new FrameNode(F_FULL, 3, new Object[]{LVL, AABB_T, PRED_T}, 0, new Object[]{}));
        abs.instructions.add(new InsnNode(ICONST_0));
        abs.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(abs);

        // findNearestPrisoner(List, Mob) -> Prisoner
        // Locals: 0:List, 1:Mob, 2:Prisoner best, 3-4:double bestD, 5:int i, 6:int n, 7:Prisoner cur, 8-9:double d
        MethodNode fnp = new MethodNode(ACC_PUBLIC | ACC_STATIC, "findNearestPrisoner",
            "(L" + LIST_T + ";L" + MOB + ";)L" + prisoner + ";", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        fnp.instructions.add(new InsnNode(ACONST_NULL));
        fnp.instructions.add(new VarInsnNode(ASTORE, 2));
        fnp.instructions.add(new LdcInsnNode(Double.valueOf(Double.POSITIVE_INFINITY)));
        fnp.instructions.add(new VarInsnNode(DSTORE, 3));
        fnp.instructions.add(new InsnNode(ICONST_0));
        fnp.instructions.add(new VarInsnNode(ISTORE, 5));
        fnp.instructions.add(new VarInsnNode(ALOAD, 0));
        fnp.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "size", "()I", true));
        fnp.instructions.add(new VarInsnNode(ISTORE, 6));
        fnp.instructions.add(lLoop);
        fnp.instructions.add(new FrameNode(F_FULL, 6, new Object[]{LIST_T, MOB, prisoner, DOUBLE, INTEGER, INTEGER}, 0, new Object[]{}));
        fnp.instructions.add(new VarInsnNode(ILOAD, 5));
        fnp.instructions.add(new VarInsnNode(ILOAD, 6));
        fnp.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
        fnp.instructions.add(new VarInsnNode(ALOAD, 0));
        fnp.instructions.add(new VarInsnNode(ILOAD, 5));
        fnp.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "get", "(I)Ljava/lang/Object;", true));
        fnp.instructions.add(new TypeInsnNode(CHECKCAST, prisoner));
        fnp.instructions.add(new VarInsnNode(ASTORE, 7));
        fnp.instructions.add(new VarInsnNode(ALOAD, 7));
        fnp.instructions.add(new JumpInsnNode(IFNULL, lNext));
        fnp.instructions.add(new VarInsnNode(ALOAD, 1));
        fnp.instructions.add(new VarInsnNode(ALOAD, 7));
        fnp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "distanceToSqr", "(L" + ENT + ";)D", false));
        fnp.instructions.add(new VarInsnNode(DSTORE, 8));
        fnp.instructions.add(new VarInsnNode(DLOAD, 8));
        fnp.instructions.add(new VarInsnNode(DLOAD, 3));
        fnp.instructions.add(new InsnNode(DCMPG));
        fnp.instructions.add(new JumpInsnNode(IFGE, lNext));
        fnp.instructions.add(new VarInsnNode(DLOAD, 8));
        fnp.instructions.add(new VarInsnNode(DSTORE, 3));
        fnp.instructions.add(new VarInsnNode(ALOAD, 7));
        fnp.instructions.add(new VarInsnNode(ASTORE, 2));
        fnp.instructions.add(lNext);
        fnp.instructions.add(new FrameNode(F_FULL, 6, new Object[]{LIST_T, MOB, prisoner, DOUBLE, INTEGER, INTEGER}, 0, new Object[]{}));
        fnp.instructions.add(new IincInsnNode(5, 1));
        fnp.instructions.add(new JumpInsnNode(GOTO, lLoop));
        fnp.instructions.add(lDone);
        fnp.instructions.add(new FrameNode(F_FULL, 6, new Object[]{LIST_T, MOB, prisoner, DOUBLE, INTEGER, INTEGER}, 0, new Object[]{}));
        fnp.instructions.add(new VarInsnNode(ALOAD, 2));
        fnp.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(fnp);

        // firstOrEmpty(List) -> Optional
        MethodNode foe = new MethodNode(ACC_PUBLIC | ACC_STATIC, "firstOrEmpty", "(L" + LIST_T + ";)L" + OPT_T + ";", null, null);
        LabelNode lEmptyList = new LabelNode();
        foe.instructions.add(new VarInsnNode(ALOAD, 0));
        foe.instructions.add(new JumpInsnNode(IFNULL, lEmptyList));
        foe.instructions.add(new VarInsnNode(ALOAD, 0));
        foe.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "isEmpty", "()Z", true));
        foe.instructions.add(new JumpInsnNode(IFNE, lEmptyList));
        foe.instructions.add(new VarInsnNode(ALOAD, 0));
        foe.instructions.add(new InsnNode(ICONST_0));
        foe.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "get", "(I)Ljava/lang/Object;", true));
        foe.instructions.add(new MethodInsnNode(INVOKESTATIC, OPT_T, "ofNullable", "(Ljava/lang/Object;)L" + OPT_T + ";", false));
        foe.instructions.add(new InsnNode(ARETURN));
        foe.instructions.add(lEmptyList);
        foe.instructions.add(new FrameNode(F_FULL, 1, new Object[]{LIST_T}, 0, new Object[]{}));
        foe.instructions.add(new MethodInsnNode(INVOKESTATIC, OPT_T, "empty", "()L" + OPT_T + ";", false));
        foe.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(foe);

        // getVisibleOrNull(Brain) -> NearestVisibleLivingEntities
        MethodNode gvn = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getVisibleOrNull", "(L" + brain + ";)L" + nvle + ";", null, null);
        LabelNode lNoMem = new LabelNode();
        gvn.instructions.add(new VarInsnNode(ALOAD, 0));
        gvn.instructions.add(new FieldInsnNode(GETSTATIC, mmt, "NEAREST_VISIBLE_LIVING_ENTITIES", "L" + mmt + ";"));
        gvn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, brain, "getMemory", "(L" + mmt + ";)L" + OPT_T + ";", false));
        gvn.instructions.add(new VarInsnNode(ASTORE, 1));
        gvn.instructions.add(new VarInsnNode(ALOAD, 1));
        gvn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OPT_T, "isPresent", "()Z", false));
        gvn.instructions.add(new JumpInsnNode(IFEQ, lNoMem));
        gvn.instructions.add(new VarInsnNode(ALOAD, 1));
        gvn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OPT_T, "get", "()Ljava/lang/Object;", false));
        gvn.instructions.add(new TypeInsnNode(CHECKCAST, nvle));
        gvn.instructions.add(new InsnNode(ARETURN));
        gvn.instructions.add(lNoMem);
        gvn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{brain, OPT_T}, 0, new Object[]{}));
        gvn.instructions.add(new InsnNode(ACONST_NULL));
        gvn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(gvn);

        // findCurioPredicate(LivingEntity, Predicate) & findCurioItem(LivingEntity, Item)
        addFindCurioHelper(cn, "findCurioPredicate", PRED_T, curiosLoaded, curiosApi, curiosHandler, slotResult);
        addFindCurioHelper(cn, "findCurioItem", ITEM, curiosLoaded, curiosApi, curiosHandler, slotResult);

        return writeAndVerifyClass(cn, null);
    }

    private static void emitFloorField(MethodNode mn, int boxSlot, String field, int dstSlot) {
        mn.instructions.add(new VarInsnNode(ALOAD, boxSlot));
        mn.instructions.add(new FieldInsnNode(GETFIELD, AABB_T, field, "D"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(ISTORE, dstSlot));
    }

    private static void addFindCurioHelper(ClassNode cn, String methodName, String argType,
                                           String curiosLoaded, String curiosApi, String curiosHandler, String slotResult) {
        MethodNode mn = new MethodNode(ACC_PUBLIC | ACC_STATIC, methodName,
            "(L" + LIV + ";L" + argType + ";)L" + ISTK + ";", null, null);
        LabelNode lRetEmpty = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(INSTANCEOF, PLR));
        mn.instructions.add(new JumpInsnNode(IFEQ, lRetEmpty));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, curiosLoaded, "CURIOS", "L" + curiosLoaded + ";"));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, curiosLoaded, "isLoaded", "()Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lRetEmpty));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, curiosApi, "getCuriosInventory", "(L" + LIV + ";)L" + OPT_T + ";", false));
        mn.instructions.add(new VarInsnNode(ASTORE, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OPT_T, "isPresent", "()Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lRetEmpty));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OPT_T, "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, curiosHandler));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, curiosHandler, "findFirstCurio", "(L" + argType + ";)L" + OPT_T + ";", true));
        mn.instructions.add(new VarInsnNode(ASTORE, 3));
        mn.instructions.add(new VarInsnNode(ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OPT_T, "isPresent", "()Z", false));
        mn.instructions.add(new JumpInsnNode(IFEQ, lRetEmpty));
        mn.instructions.add(new VarInsnNode(ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, OPT_T, "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, slotResult));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, slotResult, "stack", "()L" + ISTK + ";", false));
        mn.instructions.add(new InsnNode(ARETURN));
        mn.instructions.add(lRetEmpty);
        mn.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LIV, argType}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, ISTK, "EMPTY", "L" + ISTK + ";"));
        mn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
    }

    // ---- 4. IceAndFire Helper (in dev/vladeezyy/iceandfire/neoforge for package access to IafAttachments!) ----
    private static byte[] buildIafHelper() {
        String self = "dev/vladeezyy/iceandfire/neoforge/OalgoOpt7Fast";
        String iafMain = "com/github/alexthe666/iceandfire/IceAndFire";
        String iafAtt = "dev/vladeezyy/iceandfire/neoforge/IafAttachments";
        String entData = "com/github/alexthe666/iceandfire/entity/props/EntityData";
        String aiDebug = "com/github/alexthe666/iceandfire/entity/ai/AiDebug";
        String nfTickPre = "net/neoforged/neoforge/event/tick/EntityTickEvent$Pre";
        String iafTickPre = "dev/vladeezyy/iceandfire/bus/EntityTickEvent$Pre";
        String iafBus = "dev/vladeezyy/iceandfire/bus/IafBus";
        String iafEv = "dev/vladeezyy/iceandfire/bus/Event";

        ClassNode cn = newHelperSkeleton(self);
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "cachedVer", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "cachedDebug", "Z", null, null));

        // isAiDebugEnabled() -> boolean
        MethodNode dbg = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isAiDebugEnabled", "()Z", null, null);
        LabelNode lMiss = new LabelNode();
        dbg.instructions.add(new FieldInsnNode(GETSTATIC, iafMain, "VERSION", "Ljava/lang/String;"));
        dbg.instructions.add(new VarInsnNode(ASTORE, 0));
        dbg.instructions.add(new VarInsnNode(ALOAD, 0));
        dbg.instructions.add(new FieldInsnNode(GETSTATIC, self, "cachedVer", "Ljava/lang/String;"));
        dbg.instructions.add(new JumpInsnNode(IF_ACMPNE, lMiss));
        dbg.instructions.add(new FieldInsnNode(GETSTATIC, self, "cachedDebug", "Z"));
        dbg.instructions.add(new InsnNode(IRETURN));
        dbg.instructions.add(lMiss);
        dbg.instructions.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        dbg.instructions.add(new LdcInsnNode("0.0NONE"));
        dbg.instructions.add(new VarInsnNode(ALOAD, 0));
        dbg.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        dbg.instructions.add(new VarInsnNode(ISTORE, 1));
        dbg.instructions.add(new VarInsnNode(ILOAD, 1));
        dbg.instructions.add(new FieldInsnNode(PUTSTATIC, self, "cachedDebug", "Z"));
        dbg.instructions.add(new VarInsnNode(ALOAD, 0));
        dbg.instructions.add(new FieldInsnNode(PUTSTATIC, self, "cachedVer", "Ljava/lang/String;"));
        dbg.instructions.add(new VarInsnNode(ILOAD, 1));
        dbg.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(dbg);

        // tickExistingEntityData(LivingEntity) -> void
        MethodNode ted = new MethodNode(ACC_PUBLIC | ACC_STATIC, "tickExistingEntityData", "(L" + LIV + ";)V", null, null);
        LabelNode lNull = new LabelNode();
        ted.instructions.add(new VarInsnNode(ALOAD, 0));
        ted.instructions.add(new FieldInsnNode(GETSTATIC, iafAtt, "ENTITY_DATA", "L" + SUPP_T + ";"));
        ted.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getExistingDataOrNull", "(L" + SUPP_T + ";)Ljava/lang/Object;", false));
        ted.instructions.add(new TypeInsnNode(CHECKCAST, entData));
        ted.instructions.add(new VarInsnNode(ASTORE, 1));
        ted.instructions.add(new VarInsnNode(ALOAD, 1));
        ted.instructions.add(new JumpInsnNode(IFNULL, lNull));
        ted.instructions.add(new VarInsnNode(ALOAD, 1));
        ted.instructions.add(new VarInsnNode(ALOAD, 0));
        ted.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, entData, "tick", "(L" + LIV + ";)V", false));
        ted.instructions.add(lNull);
        ted.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LIV, entData}, 0, new Object[]{}));
        ted.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ted);

        // onEntityTickPre(net.neoforged.neoforge.event.tick.EntityTickEvent$Pre) -> void
        MethodNode etp = new MethodNode(ACC_PUBLIC | ACC_STATIC, "onEntityTickPre", "(L" + nfTickPre + ";)V", null, null);
        LabelNode lPostBus = new LabelNode();
        LabelNode lDone = new LabelNode();
        etp.instructions.add(new VarInsnNode(ALOAD, 0));
        etp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, nfTickPre, "getEntity", "()L" + ENT + ";", false));
        etp.instructions.add(new VarInsnNode(ASTORE, 1));
        etp.instructions.add(new VarInsnNode(ALOAD, 1));
        etp.instructions.add(new TypeInsnNode(INSTANCEOF, LIV));
        etp.instructions.add(new JumpInsnNode(IFEQ, lDone));
        etp.instructions.add(new VarInsnNode(ALOAD, 1));
        etp.instructions.add(new TypeInsnNode(CHECKCAST, LIV));
        etp.instructions.add(new VarInsnNode(ASTORE, 2));
        etp.instructions.add(new VarInsnNode(ALOAD, 2));
        etp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "level", "()L" + LVL + ";", false));
        etp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
        etp.instructions.add(new JumpInsnNode(IFNE, lPostBus));
        etp.instructions.add(new MethodInsnNode(INVOKESTATIC, aiDebug, "isEnabled", "()Z", false));
        etp.instructions.add(new JumpInsnNode(IFNE, lPostBus));
        etp.instructions.add(new VarInsnNode(ALOAD, 2));
        etp.instructions.add(new MethodInsnNode(INVOKESTATIC, self, "tickExistingEntityData", "(L" + LIV + ";)V", false));
        etp.instructions.add(new InsnNode(RETURN));
        etp.instructions.add(lPostBus);
        etp.instructions.add(new FrameNode(F_FULL, 3, new Object[]{nfTickPre, ENT, LIV}, 0, new Object[]{}));
        etp.instructions.add(new TypeInsnNode(NEW, iafTickPre));
        etp.instructions.add(new InsnNode(DUP));
        etp.instructions.add(new VarInsnNode(ALOAD, 1));
        etp.instructions.add(new MethodInsnNode(INVOKESPECIAL, iafTickPre, "<init>", "(L" + ENT + ";)V", false));
        etp.instructions.add(new MethodInsnNode(INVOKESTATIC, iafBus, "post", "(L" + iafEv + ";)Z", false));
        etp.instructions.add(new InsnNode(POP));
        etp.instructions.add(lDone);
        etp.instructions.add(new FrameNode(F_FULL, 2, new Object[]{nfTickPre, ENT}, 0, new Object[]{}));
        etp.instructions.add(new InsnNode(RETURN));
        cn.methods.add(etp);

        // getLoadedBlockStateReader(LevelReader, BlockPos) -> BlockState
        MethodNode rdr = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getLoadedBlockStateReader",
            "(L" + LVLR + ";L" + BPOS + ";)L" + BST + ";", null, null);
        LabelNode lAir = new LabelNode();
        rdr.instructions.add(new VarInsnNode(ALOAD, 0));
        rdr.instructions.add(new JumpInsnNode(IFNULL, lAir));
        rdr.instructions.add(new VarInsnNode(ALOAD, 1));
        rdr.instructions.add(new JumpInsnNode(IFNULL, lAir));
        rdr.instructions.add(new VarInsnNode(ALOAD, 0));
        rdr.instructions.add(new VarInsnNode(ALOAD, 1));
        rdr.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LVLR, "hasChunkAt", "(L" + BPOS + ";)Z", true));
        rdr.instructions.add(new JumpInsnNode(IFEQ, lAir));
        rdr.instructions.add(new VarInsnNode(ALOAD, 0));
        rdr.instructions.add(new VarInsnNode(ALOAD, 1));
        rdr.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LVLR, "getBlockState", "(L" + BPOS + ";)L" + BST + ";", true));
        rdr.instructions.add(new InsnNode(ARETURN));
        rdr.instructions.add(lAir);
        rdr.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LVLR, BPOS}, 0, new Object[]{}));
        rdr.instructions.add(new FieldInsnNode(GETSTATIC, BLKS, "AIR", "Lnet/minecraft/world/level/block/Block;"));
        rdr.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()L" + BST + ";", false));
        rdr.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(rdr);

        addCommonGetLoadedBlockState(cn);
        addCommonSetBaseValueIfChanged(cn);
        return writeAndVerifyClass(cn, null);
    }

    // ---- 5. AlexsMobs Helper ----
    private static byte[] buildAmHelper() {
        String self = "com/github/alexthe666/alexsmobs/OalgoOpt7Fast";
        String mobEff = "net/minecraft/world/effect/MobEffect";
        String mobEffInst = "net/minecraft/world/effect/MobEffectInstance";
        String despEv = "net/neoforged/neoforge/event/entity/living/MobDespawnEvent";
        String despRes = "net/neoforged/neoforge/event/entity/living/MobDespawnEvent$Result";
        String amEffReg = "com/github/alexthe666/alexsmobs/effect/AMEffectRegistry";
        String amCompat = "com/github/alexthe666/alexsmobs/misc/AMCompat";

        ClassNode cn = newHelperSkeleton(self);
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "EFFECT_CACHE", "L" + CHM_T + ";", null, null));

        MethodNode cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new TypeInsnNode(NEW, CHM_T));
        cl.instructions.add(new InsnNode(DUP));
        cl.instructions.add(new MethodInsnNode(INVOKESPECIAL, CHM_T, "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(PUTSTATIC, self, "EFFECT_CACHE", "L" + CHM_T + ";"));
        cl.instructions.add(new InsnNode(RETURN));
        cn.methods.add(cl);

        // cachedEffectHolder(MobEffect) -> Holder
        MethodNode ceh = new MethodNode(ACC_PUBLIC | ACC_STATIC, "cachedEffectHolder",
            "(L" + mobEff + ";)L" + HLD + ";", null, null);
        LabelNode lNotNull = new LabelNode();
        LabelNode lMiss = new LabelNode();
        ceh.instructions.add(new VarInsnNode(ALOAD, 0));
        ceh.instructions.add(new JumpInsnNode(IFNONNULL, lNotNull));
        ceh.instructions.add(new InsnNode(ACONST_NULL));
        ceh.instructions.add(new InsnNode(ARETURN));
        ceh.instructions.add(lNotNull);
        ceh.instructions.add(new FrameNode(F_FULL, 1, new Object[]{mobEff}, 0, new Object[]{}));
        ceh.instructions.add(new FieldInsnNode(GETSTATIC, self, "EFFECT_CACHE", "L" + CHM_T + ";"));
        ceh.instructions.add(new VarInsnNode(ALOAD, 0));
        ceh.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM_T, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ceh.instructions.add(new TypeInsnNode(CHECKCAST, HLD));
        ceh.instructions.add(new VarInsnNode(ASTORE, 1));
        ceh.instructions.add(new VarInsnNode(ALOAD, 1));
        ceh.instructions.add(new JumpInsnNode(IFNULL, lMiss));
        ceh.instructions.add(new VarInsnNode(ALOAD, 1));
        ceh.instructions.add(new InsnNode(ARETURN));
        ceh.instructions.add(lMiss);
        ceh.instructions.add(new FrameNode(F_FULL, 1, new Object[]{mobEff}, 0, new Object[]{}));
        ceh.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "MOB_EFFECT", "Lnet/minecraft/core/Registry;"));
        ceh.instructions.add(new VarInsnNode(ALOAD, 0));
        ceh.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/core/Registry", "wrapAsHolder", "(Ljava/lang/Object;)L" + HLD + ";", true));
        ceh.instructions.add(new VarInsnNode(ASTORE, 1));
        ceh.instructions.add(new FieldInsnNode(GETSTATIC, self, "EFFECT_CACHE", "L" + CHM_T + ";"));
        ceh.instructions.add(new VarInsnNode(ALOAD, 0));
        ceh.instructions.add(new VarInsnNode(ALOAD, 1));
        ceh.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM_T, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        ceh.instructions.add(new InsnNode(POP));
        ceh.instructions.add(new VarInsnNode(ALOAD, 1));
        ceh.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(ceh);

        // onEntityDespawnAttempt(MobDespawnEvent) -> void
        MethodNode desp = new MethodNode(ACC_PUBLIC | ACC_STATIC, "onEntityDespawnAttempt", "(L" + despEv + ";)V", null, null);
        LabelNode lRet = new LabelNode();
        desp.instructions.add(new VarInsnNode(ALOAD, 0));
        desp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, despEv, "getEntity", "()L" + MOB + ";", false));
        desp.instructions.add(new VarInsnNode(ASTORE, 1));
        desp.instructions.add(new VarInsnNode(ALOAD, 1));
        desp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getActiveEffectsMap", "()L" + MAP_T + ";", false));
        desp.instructions.add(new VarInsnNode(ASTORE, 2));
        desp.instructions.add(new VarInsnNode(ALOAD, 2));
        desp.instructions.add(new JumpInsnNode(IFNULL, lRet));
        desp.instructions.add(new VarInsnNode(ALOAD, 2));
        desp.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP_T, "isEmpty", "()Z", true));
        desp.instructions.add(new JumpInsnNode(IFNE, lRet));
        desp.instructions.add(new VarInsnNode(ALOAD, 1));
        desp.instructions.add(new FieldInsnNode(GETSTATIC, amEffReg, "DEBILITATING_STING", "L" + SUPP_T + ";"));
        desp.instructions.add(new MethodInsnNode(INVOKEINTERFACE, SUPP_T, "get", "()Ljava/lang/Object;", true));
        desp.instructions.add(new TypeInsnNode(CHECKCAST, mobEff));
        desp.instructions.add(new MethodInsnNode(INVOKESTATIC, amCompat, "effect", "(L" + mobEff + ";)L" + HLD + ";", false));
        desp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MOB, "getEffect", "(L" + HLD + ";)L" + mobEffInst + ";", false));
        desp.instructions.add(new VarInsnNode(ASTORE, 3));
        desp.instructions.add(new VarInsnNode(ALOAD, 3));
        desp.instructions.add(new JumpInsnNode(IFNULL, lRet));
        desp.instructions.add(new VarInsnNode(ALOAD, 3));
        desp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, mobEffInst, "getAmplifier", "()I", false));
        desp.instructions.add(new JumpInsnNode(IFLE, lRet));
        desp.instructions.add(new VarInsnNode(ALOAD, 0));
        desp.instructions.add(new FieldInsnNode(GETSTATIC, despRes, "DENY", "L" + despRes + ";"));
        desp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, despEv, "setResult", "(L" + despRes + ";)V", false));
        desp.instructions.add(lRet);
        desp.instructions.add(new FrameNode(F_FULL, 2, new Object[]{despEv, MOB}, 0, new Object[]{}));
        desp.instructions.add(new InsnNode(RETURN));
        cn.methods.add(desp);

        addCommonGetLoadedBlockState(cn);
        addCommonGetLoadedFluidState(cn);
        addCommonSetBaseValueIfChanged(cn);
        return writeAndVerifyClass(cn, null);
    }

    // ---- 6. Arphex Helper ----
    private static byte[] buildArpHelper() {
        String self = "net/arphex/extras/OalgoOpt7Fast";
        String dreg = "net/minecraft/core/DefaultedRegistry";
        String etype = "net/minecraft/world/entity/EntityType";
        String bir = "net/minecraft/core/registries/BuiltInRegistries";

        ClassNode cn = newHelperSkeleton(self);
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "ENTITY_TYPE_ID_CACHE", "L" + CHM_T + ";", null, null));

        MethodNode cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new TypeInsnNode(NEW, CHM_T));
        cl.instructions.add(new InsnNode(DUP));
        cl.instructions.add(new MethodInsnNode(INVOKESPECIAL, CHM_T, "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(PUTSTATIC, self, "ENTITY_TYPE_ID_CACHE", "L" + CHM_T + ";"));
        cl.instructions.add(new InsnNode(RETURN));
        cn.methods.add(cl);

        // getDoubleOr(CompoundTag, String, double) -> double
        MethodNode gdo = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getDoubleOr", "(L" + NBT + ";Ljava/lang/String;D)D", null, null);
        LabelNode lDefD = new LabelNode();
        gdo.instructions.add(new VarInsnNode(ALOAD, 0));
        gdo.instructions.add(new JumpInsnNode(IFNULL, lDefD));
        gdo.instructions.add(new VarInsnNode(ALOAD, 0));
        gdo.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NBT, "isEmpty", "()Z", false));
        gdo.instructions.add(new JumpInsnNode(IFNE, lDefD));
        gdo.instructions.add(new VarInsnNode(ALOAD, 0));
        gdo.instructions.add(new VarInsnNode(ALOAD, 1));
        gdo.instructions.add(new VarInsnNode(DLOAD, 2));
        gdo.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NBT, "getDoubleOr", "(Ljava/lang/String;D)D", false));
        gdo.instructions.add(new InsnNode(DRETURN));
        gdo.instructions.add(lDefD);
        gdo.instructions.add(new FrameNode(F_FULL, 3, new Object[]{NBT, "java/lang/String", DOUBLE}, 0, new Object[]{}));
        gdo.instructions.add(new VarInsnNode(DLOAD, 2));
        gdo.instructions.add(new InsnNode(DRETURN));
        cn.methods.add(gdo);

        // getBooleanOr(CompoundTag, String, boolean) -> boolean
        MethodNode gbo = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getBooleanOr", "(L" + NBT + ";Ljava/lang/String;Z)Z", null, null);
        LabelNode lDefB = new LabelNode();
        gbo.instructions.add(new VarInsnNode(ALOAD, 0));
        gbo.instructions.add(new JumpInsnNode(IFNULL, lDefB));
        gbo.instructions.add(new VarInsnNode(ALOAD, 0));
        gbo.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NBT, "isEmpty", "()Z", false));
        gbo.instructions.add(new JumpInsnNode(IFNE, lDefB));
        gbo.instructions.add(new VarInsnNode(ALOAD, 0));
        gbo.instructions.add(new VarInsnNode(ALOAD, 1));
        gbo.instructions.add(new VarInsnNode(ILOAD, 2));
        gbo.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NBT, "getBooleanOr", "(Ljava/lang/String;Z)Z", false));
        gbo.instructions.add(new InsnNode(IRETURN));
        gbo.instructions.add(lDefB);
        gbo.instructions.add(new FrameNode(F_FULL, 3, new Object[]{NBT, "java/lang/String", INTEGER}, 0, new Object[]{}));
        gbo.instructions.add(new VarInsnNode(ILOAD, 2));
        gbo.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(gbo);

        // getStringOr(CompoundTag, String, String) -> String
        MethodNode gso = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getStringOr", "(L" + NBT + ";Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode lDefS = new LabelNode();
        gso.instructions.add(new VarInsnNode(ALOAD, 0));
        gso.instructions.add(new JumpInsnNode(IFNULL, lDefS));
        gso.instructions.add(new VarInsnNode(ALOAD, 0));
        gso.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NBT, "isEmpty", "()Z", false));
        gso.instructions.add(new JumpInsnNode(IFNE, lDefS));
        gso.instructions.add(new VarInsnNode(ALOAD, 0));
        gso.instructions.add(new VarInsnNode(ALOAD, 1));
        gso.instructions.add(new VarInsnNode(ALOAD, 2));
        gso.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NBT, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        gso.instructions.add(new InsnNode(ARETURN));
        gso.instructions.add(lDefS);
        gso.instructions.add(new FrameNode(F_FULL, 3, new Object[]{NBT, "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        gso.instructions.add(new VarInsnNode(ALOAD, 2));
        gso.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(gso);

        // registryKeyString(DefaultedRegistry, Object) -> String
        MethodNode rks = new MethodNode(ACC_PUBLIC | ACC_STATIC, "registryKeyString", "(L" + dreg + ";Ljava/lang/Object;)Ljava/lang/String;", null, null);
        LabelNode lFallback = new LabelNode();
        LabelNode lCacheMiss = new LabelNode();
        rks.instructions.add(new VarInsnNode(ALOAD, 0));
        rks.instructions.add(new FieldInsnNode(GETSTATIC, bir, "ENTITY_TYPE", "L" + dreg + ";"));
        rks.instructions.add(new JumpInsnNode(IF_ACMPNE, lFallback));
        rks.instructions.add(new VarInsnNode(ALOAD, 1));
        rks.instructions.add(new TypeInsnNode(INSTANCEOF, etype));
        rks.instructions.add(new JumpInsnNode(IFEQ, lFallback));
        rks.instructions.add(new FieldInsnNode(GETSTATIC, self, "ENTITY_TYPE_ID_CACHE", "L" + CHM_T + ";"));
        rks.instructions.add(new VarInsnNode(ALOAD, 1));
        rks.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM_T, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        rks.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/String"));
        rks.instructions.add(new VarInsnNode(ASTORE, 2));
        rks.instructions.add(new VarInsnNode(ALOAD, 2));
        rks.instructions.add(new JumpInsnNode(IFNULL, lCacheMiss));
        rks.instructions.add(new VarInsnNode(ALOAD, 2));
        rks.instructions.add(new InsnNode(ARETURN));
        rks.instructions.add(lCacheMiss);
        rks.instructions.add(new FrameNode(F_FULL, 2, new Object[]{dreg, "java/lang/Object"}, 0, new Object[]{}));
        rks.instructions.add(new VarInsnNode(ALOAD, 0));
        rks.instructions.add(new VarInsnNode(ALOAD, 1));
        rks.instructions.add(new MethodInsnNode(INVOKEINTERFACE, dreg, "getKey", "(Ljava/lang/Object;)L" + ID_T + ";", true));
        rks.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ID_T, "toString", "()Ljava/lang/String;", false));
        rks.instructions.add(new VarInsnNode(ASTORE, 2));
        rks.instructions.add(new FieldInsnNode(GETSTATIC, self, "ENTITY_TYPE_ID_CACHE", "L" + CHM_T + ";"));
        rks.instructions.add(new VarInsnNode(ALOAD, 1));
        rks.instructions.add(new VarInsnNode(ALOAD, 2));
        rks.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CHM_T, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        rks.instructions.add(new InsnNode(POP));
        rks.instructions.add(new VarInsnNode(ALOAD, 2));
        rks.instructions.add(new InsnNode(ARETURN));
        rks.instructions.add(lFallback);
        rks.instructions.add(new FrameNode(F_FULL, 2, new Object[]{dreg, "java/lang/Object"}, 0, new Object[]{}));
        rks.instructions.add(new VarInsnNode(ALOAD, 0));
        rks.instructions.add(new VarInsnNode(ALOAD, 1));
        rks.instructions.add(new MethodInsnNode(INVOKEINTERFACE, dreg, "getKey", "(Ljava/lang/Object;)L" + ID_T + ";", true));
        rks.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ID_T, "toString", "()Ljava/lang/String;", false));
        rks.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(rks);

        // getEntitiesOfClass(LevelAccessor, Class, AABB, Predicate) -> List
        // Locals: 0:LevelAccessor, 1:Class, 2:AABB, 3:Predicate, 4:List players, 5:ArrayList out, 6:int i, 7:int n, 8:Player p
        MethodNode ge = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getEntitiesOfClass",
            "(L" + LVLA + ";Ljava/lang/Class;L" + AABB_T + ";L" + PRED_T + ";)L" + LIST_T + ";", null, null);
        LabelNode lDelegate = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAdd = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        ge.instructions.add(new VarInsnNode(ALOAD, 1));
        ge.instructions.add(new LdcInsnNode(Type.getObjectType(PLR)));
        ge.instructions.add(new JumpInsnNode(IF_ACMPNE, lDelegate));
        ge.instructions.add(new VarInsnNode(ALOAD, 0));
        ge.instructions.add(new JumpInsnNode(IFNULL, lDelegate));
        ge.instructions.add(new VarInsnNode(ALOAD, 0));
        ge.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LVLA, "players", "()L" + LIST_T + ";", true));
        ge.instructions.add(new VarInsnNode(ASTORE, 4));
        ge.instructions.add(new TypeInsnNode(NEW, ALIST_T));
        ge.instructions.add(new InsnNode(DUP));
        ge.instructions.add(new MethodInsnNode(INVOKESPECIAL, ALIST_T, "<init>", "()V", false));
        ge.instructions.add(new VarInsnNode(ASTORE, 5));
        ge.instructions.add(new InsnNode(ICONST_0));
        ge.instructions.add(new VarInsnNode(ISTORE, 6));
        ge.instructions.add(new VarInsnNode(ALOAD, 4));
        ge.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "size", "()I", true));
        ge.instructions.add(new VarInsnNode(ISTORE, 7));
        ge.instructions.add(lLoop);
        ge.instructions.add(new FrameNode(F_FULL, 8,
            new Object[]{LVLA, "java/lang/Class", AABB_T, PRED_T, LIST_T, ALIST_T, INTEGER, INTEGER}, 0, new Object[]{}));
        ge.instructions.add(new VarInsnNode(ILOAD, 6));
        ge.instructions.add(new VarInsnNode(ILOAD, 7));
        ge.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
        ge.instructions.add(new VarInsnNode(ALOAD, 4));
        ge.instructions.add(new VarInsnNode(ILOAD, 6));
        ge.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "get", "(I)Ljava/lang/Object;", true));
        ge.instructions.add(new TypeInsnNode(CHECKCAST, PLR));
        ge.instructions.add(new VarInsnNode(ASTORE, 8));
        ge.instructions.add(new VarInsnNode(ALOAD, 8));
        ge.instructions.add(new JumpInsnNode(IFNULL, lNext));
        ge.instructions.add(new VarInsnNode(ALOAD, 8));
        ge.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, PLR, "isRemoved", "()Z", false));
        ge.instructions.add(new JumpInsnNode(IFNE, lNext));
        ge.instructions.add(new VarInsnNode(ALOAD, 8));
        ge.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, PLR, "getBoundingBox", "()L" + AABB_T + ";", false));
        ge.instructions.add(new VarInsnNode(ALOAD, 2));
        ge.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, AABB_T, "intersects", "(L" + AABB_T + ";)Z", false));
        ge.instructions.add(new JumpInsnNode(IFEQ, lNext));
        ge.instructions.add(new VarInsnNode(ALOAD, 3));
        ge.instructions.add(new JumpInsnNode(IFNULL, lAdd));
        ge.instructions.add(new VarInsnNode(ALOAD, 3));
        ge.instructions.add(new VarInsnNode(ALOAD, 8));
        ge.instructions.add(new MethodInsnNode(INVOKEINTERFACE, PRED_T, "test", "(Ljava/lang/Object;)Z", true));
        ge.instructions.add(new JumpInsnNode(IFEQ, lNext));
        ge.instructions.add(lAdd);
        ge.instructions.add(new FrameNode(F_FULL, 9,
            new Object[]{LVLA, "java/lang/Class", AABB_T, PRED_T, LIST_T, ALIST_T, INTEGER, INTEGER, PLR}, 0, new Object[]{}));
        ge.instructions.add(new VarInsnNode(ALOAD, 5));
        ge.instructions.add(new VarInsnNode(ALOAD, 8));
        ge.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ALIST_T, "add", "(Ljava/lang/Object;)Z", false));
        ge.instructions.add(new InsnNode(POP));
        ge.instructions.add(lNext);
        ge.instructions.add(new FrameNode(F_FULL, 8,
            new Object[]{LVLA, "java/lang/Class", AABB_T, PRED_T, LIST_T, ALIST_T, INTEGER, INTEGER}, 0, new Object[]{}));
        ge.instructions.add(new IincInsnNode(6, 1));
        ge.instructions.add(new JumpInsnNode(GOTO, lLoop));
        ge.instructions.add(lDone);
        ge.instructions.add(new FrameNode(F_FULL, 8,
            new Object[]{LVLA, "java/lang/Class", AABB_T, PRED_T, LIST_T, ALIST_T, INTEGER, INTEGER}, 0, new Object[]{}));
        ge.instructions.add(new VarInsnNode(ALOAD, 5));
        ge.instructions.add(new InsnNode(ARETURN));
        ge.instructions.add(lDelegate);
        ge.instructions.add(new FrameNode(F_FULL, 4,
            new Object[]{LVLA, "java/lang/Class", AABB_T, PRED_T}, 0, new Object[]{}));
        ge.instructions.add(new VarInsnNode(ALOAD, 0));
        ge.instructions.add(new VarInsnNode(ALOAD, 1));
        ge.instructions.add(new VarInsnNode(ALOAD, 2));
        ge.instructions.add(new VarInsnNode(ALOAD, 3));
        ge.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LVLA, "getEntitiesOfClass",
            "(Ljava/lang/Class;L" + AABB_T + ";L" + PRED_T + ";)L" + LIST_T + ";", true));
        ge.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(ge);

        addCommonGetLoadedBlockState(cn);
        addCommonGetLoadedFluidState(cn);
        return writeAndVerifyClass(cn, null);
    }

    // ==================== CLASS SELECTION & DISPATCH ====================

    private static final Set<String> AC_SETBASE_CLASSES = Set.of(
        "com/github/alexmodguy/alexscaves/server/entity/living/VallumraptorEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/MagnetronEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/CandicornEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/CaniacEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/FerrouslimeEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/ForsakenEntity.class",
        "com/github/alexmodguy/alexscaves/server/entity/living/TremorsaurusEntity.class"
    );

    private static final Map<String, Set<String>> CAT_BLOCKSCAN_METHODS = Map.ofEntries(
        Map.entry("com/github/L_Ender/cataclysm/entity/AI/MobAILeaveWater.class", Set.of("generateTarget")),
        Map.entry("com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/Ignis_Entity.class", Set.of("blockbreak")),
        Map.entry("com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Harbinger_Entity.class", Set.of("blockbreak", "destoryblock2")),
        Map.entry("com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Entity.class", Set.of("blockbreak", "blockbreak2", "chargeblockbreaking")),
        Map.entry("com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Tongue_Entity.class", Set.of("blockbreak")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Clawdian_Entity.class", Set.of("ChargeBlockBreaking")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Coralssus_Entity.class", Set.of("BlockBreaking")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Aptrgangr_Entity.class", Set.of("Icicle_Crash")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Ancient_Remnant/Ancient_Remnant_Entity.class", Set.of("ChargeBlockBreaking")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Maledictus/Maledictus_Entity.class", Set.of("blockdestroy", "blockdestroy2")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/NewNetherite_Monstrosity/Netherite_Monstrosity_Entity.class", Set.of("ChargeBlockBreaking", "BlockBreaking")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/IABossMonsters/Scylla/Scylla_Entity.class", Set.of("blockbreak")),
        Map.entry("com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Kobolediator_Entity.class", Set.of("ChargeBlockBreaking"))
    );

    private static final Set<String> AM_SETBASE_CLASSES = Set.of(
        "com/github/alexthe666/alexsmobs/entity/EntityFroststalker.class",
        "com/github/alexthe666/alexsmobs/entity/EntityFlutter.class",
        "com/github/alexthe666/alexsmobs/entity/EntityGorilla.class",
        "com/github/alexthe666/alexsmobs/entity/EntityBison.class",
        "com/github/alexthe666/alexsmobs/entity/EntityCrocodile.class",
        "com/github/alexthe666/alexsmobs/entity/EntityElephant.class",
        "com/github/alexthe666/alexsmobs/entity/EntityGazelle.class",
        "com/github/alexthe666/alexsmobs/entity/EntityGeladaMonkey.class",
        "com/github/alexthe666/alexsmobs/entity/EntityLaviathan.class",
        "com/github/alexthe666/alexsmobs/entity/EntityRoadrunner.class",
        "com/github/alexthe666/alexsmobs/entity/EntitySnowLeopard.class",
        "com/github/alexthe666/alexsmobs/entity/EntityTiger.class"
    );

    private static final Map<String, Set<String>> AM_BLOCKSCAN_METHODS = Map.of(
        "com/github/alexthe666/alexsmobs/entity/ai/AnimalAILeaveWater.class", Set.of("generateTarget"),
        "com/github/alexthe666/alexsmobs/entity/ai/AnimalAILeaveWaterLava.class", Set.of("generateTarget"),
        "com/github/alexthe666/alexsmobs/entity/EntityRainFrog$AIBurrow.class", Set.of("findSand"),
        "com/github/alexthe666/alexsmobs/entity/EntityRockyRoller.class", Set.of("earthquake"),
        "com/github/alexthe666/alexsmobs/misc/AMFrostWalker.class", Set.of("freezeAround"),
        "com/github/alexthe666/alexsmobs/tileentity/TileEntityLeafcutterAnthill.class", Set.of("isNearFire", "shrinkFungus", "growFungus"),
        "com/github/alexthe666/alexsmobs/world/BeachedCachalotWhaleSpawner.class", Set.of("func_226559_a_")
    );

    private static final Set<String> IAF_RANDOM_CLASSES = Set.of(
        "com/github/alexthe666/iceandfire/entity/EntityDragonBase.class",
        "com/github/alexthe666/iceandfire/entity/EntityFireDragon.class",
        "com/github/alexthe666/iceandfire/entity/EntityIceDragon.class",
        "com/github/alexthe666/iceandfire/entity/EntityLightningDragon.class"
    );

    private static final Set<String> ARP_NBT_PROCEDURES = Set.of(
        "net/arphex/procedures/EntitiesTickProcedure.class",
        "net/arphex/procedures/DimensionTickProcedure.class",
        "net/arphex/procedures/GameModeDetectorProcedure.class"
    );

    private static boolean shouldInspect(String kind, String name) {
        return switch (kind) {
            case "ac" -> name.equals("com/github/alexmodguy/alexscaves/mixin/EntityMixin.class")
                || name.equals("com/github/alexmodguy/alexscaves/server/entity/item/AbstractMovingBlockEntity.class")
                || name.equals("com/github/alexthe666/citadel/server/world/CitadelServerData.class")
                || name.equals("com/github/alexthe666/citadel/server/tick/TickRateTracker.class")
                || name.equals("com/github/alexmodguy/alexscaves/server/event/CommonEvents.class")
                || name.equals("com/github/alexmodguy/alexscaves/server/entity/living/TremorzillaEntity.class")
                || AC_SETBASE_CLASSES.contains(name);
            case "cat" -> name.equals("com/github/L_Ender/lionfishapi/mixin/EntityMixin.class")
                || name.equals("com/github/L_Ender/cataclysm/mixin/LivingEntityMixin.class")
                || CAT_BLOCKSCAN_METHODS.containsKey(name);
            case "goety" -> name.equals("com/Polarice3/Goety/mixin/LivingEntityMixin.class")
                || name.equals("com/Polarice3/Goety/mixin/EntityMixin.class")
                || name.equals("com/Polarice3/Goety/mixin/SensorMixin.class")
                || name.equals("com/Polarice3/Goety/utils/MiscCapHelper.class")
                || name.equals("com/Polarice3/Goety/common/events/StunnedEvents.class")
                || name.equals("com/Polarice3/Goety/utils/ItemHelper.class")
                || name.equals("com/Polarice3/Goety/common/events/ModEvents.class")
                || name.equals("com/Polarice3/Goety/common/events/PotionEvents.class")
                || name.equals("com/Vivideru/Goety/common/events/VivideruCommonEvents.class")
                || name.equals("com/Polarice3/Goety/utils/CuriosFinder.class")
                || name.equals("com/Polarice3/Goety/common/entities/boss/Apostle.class")
                || name.equals("com/Polarice3/Goety/common/entities/ai/FreePrisonerGoal.class")
                || name.equals("com/Polarice3/Goety/common/entities/ally/illager/raider/RaiderServant$ObtainLeaderBannerGoal.class")
                || name.equals("com/Polarice3/Goety/common/entities/ai/ModLeaveWaterGoal.class")
                || name.equals("com/Polarice3/Goety/common/entities/ai/TryFindWaterGoal.class")
                || name.equals("com/Polarice3/Goety/common/entities/util/BrewGas.class");
            case "iaf" -> name.equals("com/github/alexthe666/iceandfire/entity/ai/AiDebug.class")
                || name.equals("com/github/alexthe666/iceandfire/entity/props/CapabilityHandler.class")
                || name.equals("dev/vladeezyy/iceandfire/neoforge/IceAndFireNeoForge.class")
                || name.equals("com/github/alexthe666/iceandfire/mixin/VehiclePassThroughMixin.class")
                || name.equals("com/github/alexthe666/iceandfire/pathfinding/PathNavigateDeathWormLand.class")
                || name.equals("com/github/alexthe666/iceandfire/entity/EntityMyrmexBase.class")
                || IAF_RANDOM_CLASSES.contains(name);
            case "am" -> name.equals("com/github/alexthe666/alexsmobs/event/ServerEvents.class")
                || name.equals("com/github/alexthe666/alexsmobs/misc/AMCompat.class")
                || AM_SETBASE_CLASSES.contains(name)
                || AM_BLOCKSCAN_METHODS.containsKey(name);
            case "arp" -> name.startsWith("net/arphex/procedures/")
                || (name.startsWith("net/arphex/entity/") && name.contains("TryFindWaterGoal"));
            default -> false;
        };
    }

    private static byte[] transformClass(String kind, String entry, byte[] orig) {
        ClassNode cn = readClass(orig);
        boolean changed = switch (kind) {
            case "ac" -> transformAc(entry, cn);
            case "cat" -> transformCat(entry, cn);
            case "goety" -> transformGoety(entry, cn);
            case "iaf" -> transformIaf(entry, cn);
            case "am" -> transformAm(entry, cn);
            case "arp" -> transformArp(entry, cn);
            default -> false;
        };
        if (!changed) return null;
        ensureMarker(cn);
        return writeAndVerifyClass(cn, orig);
    }

    // ==================== 1. ALEXS CAVES TRANSFORMS ====================

    private static boolean transformAc(String entry, ClassNode cn) {
        String helper = "com/github/alexmodguy/alexscaves/OalgoOpt7Fast";
        if (entry.equals("com/github/alexmodguy/alexscaves/server/entity/item/AbstractMovingBlockEntity.class")) {
            String self = cn.name;
            boolean hasCounted = false;
            for (FieldNode f : cn.fields) {
                if ("oalgo$counted".equals(f.name)) hasCounted = true;
            }
            if (!hasCounted) {
                cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$counted", "Z", null, null));
            }
            // onAddedToLevel()
            if (findMethod(cn, "onAddedToLevel", "()V") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "onAddedToLevel", "()V", null, null);
                LabelNode lDone = new LabelNode();
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new MethodInsnNode(INVOKESPECIAL, ENT, "onAddedToLevel", "()V", false));
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new FieldInsnNode(GETFIELD, self, "oalgo$counted", "Z"));
                m.instructions.add(new JumpInsnNode(IFNE, lDone));
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new InsnNode(ICONST_1));
                m.instructions.add(new FieldInsnNode(PUTFIELD, self, "oalgo$counted", "Z"));
                m.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "incMovingBlocks", "()V", false));
                m.instructions.add(lDone);
                m.instructions.add(new FrameNode(F_FULL, 1, new Object[]{self}, 0, new Object[]{}));
                m.instructions.add(new InsnNode(RETURN));
                cn.methods.add(m);
            }
            // onRemovedFromLevel()
            if (findMethod(cn, "onRemovedFromLevel", "()V") == null) {
                MethodNode m = new MethodNode(ACC_PUBLIC, "onRemovedFromLevel", "()V", null, null);
                LabelNode lDone = new LabelNode();
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new MethodInsnNode(INVOKESPECIAL, ENT, "onRemovedFromLevel", "()V", false));
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new FieldInsnNode(GETFIELD, self, "oalgo$counted", "Z"));
                m.instructions.add(new JumpInsnNode(IFEQ, lDone));
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new InsnNode(ICONST_0));
                m.instructions.add(new FieldInsnNode(PUTFIELD, self, "oalgo$counted", "Z"));
                m.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "decMovingBlocks", "()V", false));
                m.instructions.add(lDone);
                m.instructions.add(new FrameNode(F_FULL, 1, new Object[]{self}, 0, new Object[]{}));
                m.instructions.add(new InsnNode(RETURN));
                cn.methods.add(m);
            }
            // Backup check in tick()
            MethodNode tick = findMethod(cn, "tick", "()V");
            if (tick != null) {
                InsnList pre = new InsnList();
                LabelNode lCont = new LabelNode();
                pre.add(new VarInsnNode(ALOAD, 0));
                pre.add(new FieldInsnNode(GETFIELD, self, "oalgo$counted", "Z"));
                pre.add(new JumpInsnNode(IFNE, lCont));
                pre.add(new VarInsnNode(ALOAD, 0));
                pre.add(new MethodInsnNode(INVOKEVIRTUAL, self, "isRemoved", "()Z", false));
                pre.add(new JumpInsnNode(IFNE, lCont));
                pre.add(new VarInsnNode(ALOAD, 0));
                pre.add(new InsnNode(ICONST_1));
                pre.add(new FieldInsnNode(PUTFIELD, self, "oalgo$counted", "Z"));
                pre.add(new MethodInsnNode(INVOKESTATIC, helper, "incMovingBlocks", "()V", false));
                pre.add(lCont);
                pre.add(new FrameNode(F_FULL, 1, new Object[]{self}, 0, new Object[]{}));
                tick.instructions.insert(pre);
            }
            return true;
        }
        if (entry.equals("com/github/alexmodguy/alexscaves/mixin/EntityMixin.class")) {
            String self = cn.name;
            String magData = "com/github/alexmodguy/alexscaves/server/entity/util/MagneticEntityData";
            String acAtt = "com/github/alexmodguy/alexscaves/server/entity/util/ACAttachmentRegistry";
            // 1. Guard ac_collide behind OalgoOpt7Fast.hasActiveMovingBlocks()
            MethodNode col = findMethod(cn, "ac_collide", "(L" + VEC3 + ";L" + CIR + ";)V");
            if (col == null) throw new IllegalStateException("Missing ac_collide in EntityMixin");
            InsnList pre = new InsnList();
            LabelNode lGo = new LabelNode();
            pre.add(new MethodInsnNode(INVOKESTATIC, helper, "hasActiveMovingBlocks", "()Z", false));
            pre.add(new JumpInsnNode(IFNE, lGo));
            pre.add(new InsnNode(RETURN));
            pre.add(lGo);
            pre.add(new FrameNode(F_FULL, 3, new Object[]{self, VEC3, CIR}, 0, new Object[]{}));
            col.instructions.insert(pre);

            // 2. Add oalgo$getExistingMagneticData()
            if (findMethod(cn, "oalgo$getExistingMagneticData", "()L" + magData + ";") == null) {
                MethodNode gm = new MethodNode(ACC_PRIVATE, "oalgo$getExistingMagneticData", "()L" + magData + ";", null, null);
                LabelNode lSup = new LabelNode();
                gm.instructions.add(new VarInsnNode(ALOAD, 0));
                gm.instructions.add(new MethodInsnNode(INVOKESPECIAL, self, "supportsMagneticData", "()Z", false));
                gm.instructions.add(new JumpInsnNode(IFNE, lSup));
                gm.instructions.add(new InsnNode(ACONST_NULL));
                gm.instructions.add(new InsnNode(ARETURN));
                gm.instructions.add(lSup);
                gm.instructions.add(new FrameNode(F_FULL, 1, new Object[]{self}, 0, new Object[]{}));
                gm.instructions.add(new VarInsnNode(ALOAD, 0));
                gm.instructions.add(new TypeInsnNode(CHECKCAST, ENT));
                gm.instructions.add(new FieldInsnNode(GETSTATIC, acAtt, "MAGNETIC_DATA", "L" + SUPP_T + ";"));
                gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "getExistingDataOrNull", "(L" + SUPP_T + ";)Ljava/lang/Object;", false));
                gm.instructions.add(new TypeInsnNode(CHECKCAST, magData));
                gm.instructions.add(new InsnNode(ARETURN));
                cn.methods.add(gm);
            }
            // 3. Rewire 4 read-only getters to oalgo$getExistingMagneticData()
            for (String mname : new String[]{"getMagneticAttachmentFace", "getMagneticDeltaX", "getMagneticDeltaY", "getMagneticDeltaZ"}) {
                MethodNode m = findMethodByName(cn, mname);
                if (m == null) throw new IllegalStateException("Missing " + mname + " in EntityMixin");
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode min && min.owner.equals(self) && min.name.equals("getMagneticData")) {
                        min.setOpcode(INVOKESPECIAL);
                        min.name = "oalgo$getExistingMagneticData";
                    }
                }
            }
            // 4. ac_isInWater: hasEffectFast
            MethodNode aiw = findMethodByName(cn, "ac_isInWater");
            if (aiw != null) replaceHasEffect(aiw, helper);
            return true;
        }
        if (entry.equals("com/github/alexthe666/citadel/server/world/CitadelServerData.class")) {
            String mcs = "net/minecraft/server/MinecraftServer";
            String csd = cn.name;
            MethodNode get = findMethod(cn, "get", "(L" + mcs + ";)L" + csd + ";");
            if (get == null) throw new IllegalStateException("Missing CitadelServerData.get");
            clearBody(get);
            get.instructions.add(new VarInsnNode(ALOAD, 0));
            get.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "getCachedCitadelServerData", "(L" + mcs + ";)L" + csd + ";", false));
            get.instructions.add(new InsnNode(ARETURN));
            return true;
        }
        if (entry.equals("com/github/alexthe666/citadel/server/tick/TickRateTracker.class")) {
            String self = cn.name;
            String trm = "com/github/alexthe666/citadel/server/tick/modifier/TickRateModifier";
            String trmt = "com/github/alexthe666/citadel/server/tick/modifier/TickRateModifierType";
            // 1. getEntityTickLengthModifier(Entity) -> indexed loop + empty fast-path
            MethodNode gm = findMethod(cn, "getEntityTickLengthModifier", "(L" + ENT + ";)F");
            if (gm == null) throw new IllegalStateException("Missing getEntityTickLengthModifier");
            clearBody(gm);
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            gm.instructions.add(new VarInsnNode(ALOAD, 0));
            gm.instructions.add(new FieldInsnNode(GETFIELD, self, "tickRateModifierList", "L" + LIST_T + ";"));
            gm.instructions.add(new VarInsnNode(ASTORE, 2));
            gm.instructions.add(new VarInsnNode(ALOAD, 2));
            gm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "size", "()I", true));
            gm.instructions.add(new VarInsnNode(ISTORE, 3));
            gm.instructions.add(new VarInsnNode(ILOAD, 3));
            LabelNode lNonEmpty = new LabelNode();
            gm.instructions.add(new JumpInsnNode(IFNE, lNonEmpty));
            gm.instructions.add(new InsnNode(FCONST_1));
            gm.instructions.add(new InsnNode(FRETURN));
            gm.instructions.add(lNonEmpty);
            gm.instructions.add(new FrameNode(F_FULL, 4, new Object[]{self, ENT, LIST_T, INTEGER}, 0, new Object[]{}));
            gm.instructions.add(new InsnNode(FCONST_1));
            gm.instructions.add(new VarInsnNode(FSTORE, 4));
            gm.instructions.add(new InsnNode(ICONST_0));
            gm.instructions.add(new VarInsnNode(ISTORE, 5));
            gm.instructions.add(lLoop);
            gm.instructions.add(new FrameNode(F_FULL, 6, new Object[]{self, ENT, LIST_T, INTEGER, FLOAT, INTEGER}, 0, new Object[]{}));
            gm.instructions.add(new VarInsnNode(ILOAD, 5));
            gm.instructions.add(new VarInsnNode(ILOAD, 3));
            gm.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
            gm.instructions.add(new VarInsnNode(ALOAD, 2));
            gm.instructions.add(new VarInsnNode(ILOAD, 5));
            gm.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "get", "(I)Ljava/lang/Object;", true));
            gm.instructions.add(new TypeInsnNode(CHECKCAST, trm));
            gm.instructions.add(new VarInsnNode(ASTORE, 6));
            gm.instructions.add(new VarInsnNode(ALOAD, 6));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, trm, "getType", "()L" + trmt + ";", false));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, trmt, "isLocal", "()Z", false));
            gm.instructions.add(new JumpInsnNode(IFEQ, lNext));
            gm.instructions.add(new VarInsnNode(ALOAD, 6));
            gm.instructions.add(new VarInsnNode(ALOAD, 1));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "level", "()L" + LVL + ";", false));
            gm.instructions.add(new VarInsnNode(ALOAD, 1));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "getX", "()D", false));
            gm.instructions.add(new VarInsnNode(ALOAD, 1));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "getY", "()D", false));
            gm.instructions.add(new VarInsnNode(ALOAD, 1));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ENT, "getZ", "()D", false));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, trm, "appliesTo", "(L" + LVL + ";DDD)Z", false));
            gm.instructions.add(new JumpInsnNode(IFEQ, lNext));
            gm.instructions.add(new VarInsnNode(FLOAD, 4));
            gm.instructions.add(new VarInsnNode(ALOAD, 6));
            gm.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, trm, "getTickRateMultiplier", "()F", false));
            gm.instructions.add(new InsnNode(FMUL));
            gm.instructions.add(new VarInsnNode(FSTORE, 4));
            gm.instructions.add(lNext);
            gm.instructions.add(new FrameNode(F_FULL, 6, new Object[]{self, ENT, LIST_T, INTEGER, FLOAT, INTEGER}, 0, new Object[]{}));
            gm.instructions.add(new IincInsnNode(5, 1));
            gm.instructions.add(new JumpInsnNode(GOTO, lLoop));
            gm.instructions.add(lDone);
            gm.instructions.add(new FrameNode(F_FULL, 6, new Object[]{self, ENT, LIST_T, INTEGER, FLOAT, INTEGER}, 0, new Object[]{}));
            gm.instructions.add(new VarInsnNode(FLOAD, 4));
            gm.instructions.add(new InsnNode(FRETURN));

            // 2. isTickingHandled(Entity) -> empty check before contains
            MethodNode ith = findMethod(cn, "isTickingHandled", "(L" + ENT + ";)Z");
            if (ith != null) {
                clearBody(ith);
                LabelNode lFalse = new LabelNode();
                ith.instructions.add(new VarInsnNode(ALOAD, 0));
                ith.instructions.add(new FieldInsnNode(GETFIELD, self, "specialTickRateEntities", "L" + LIST_T + ";"));
                ith.instructions.add(new VarInsnNode(ASTORE, 2));
                ith.instructions.add(new VarInsnNode(ALOAD, 2));
                ith.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "isEmpty", "()Z", true));
                ith.instructions.add(new JumpInsnNode(IFNE, lFalse));
                ith.instructions.add(new VarInsnNode(ALOAD, 2));
                ith.instructions.add(new VarInsnNode(ALOAD, 1));
                ith.instructions.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "contains", "(Ljava/lang/Object;)Z", true));
                ith.instructions.add(new InsnNode(IRETURN));
                ith.instructions.add(lFalse);
                ith.instructions.add(new FrameNode(F_FULL, 3, new Object[]{self, ENT, LIST_T}, 0, new Object[]{}));
                ith.instructions.add(new InsnNode(ICONST_0));
                ith.instructions.add(new InsnNode(IRETURN));
            }

            // 3. masterTick() -> early return after masterTickCount++ when both lists are empty
            MethodNode mt = findMethod(cn, "masterTick", "()V");
            if (mt != null) {
                for (AbstractInsnNode insn = mt.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode fin && fin.getOpcode() == PUTFIELD && "masterTickCount".equals(fin.name)) {
                        InsnList guard = new InsnList();
                        LabelNode lWork = new LabelNode();
                        guard.add(new VarInsnNode(ALOAD, 0));
                        guard.add(new FieldInsnNode(GETFIELD, self, "specialTickRateEntities", "L" + LIST_T + ";"));
                        guard.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "isEmpty", "()Z", true));
                        guard.add(new JumpInsnNode(IFEQ, lWork));
                        guard.add(new VarInsnNode(ALOAD, 0));
                        guard.add(new FieldInsnNode(GETFIELD, self, "tickRateModifierList", "L" + LIST_T + ";"));
                        guard.add(new MethodInsnNode(INVOKEINTERFACE, LIST_T, "isEmpty", "()Z", true));
                        guard.add(new JumpInsnNode(IFEQ, lWork));
                        guard.add(new InsnNode(RETURN));
                        guard.add(lWork);
                        guard.add(new FrameNode(F_FULL, 1, new Object[]{self}, 0, new Object[]{}));
                        mt.instructions.insert(fin, guard);
                        break;
                    }
                }
            }
            return true;
        }
        if (entry.equals("com/github/alexmodguy/alexscaves/server/event/CommonEvents.class")) {
            MethodNode lt = findMethodByName(cn, "livingTick");
            if (lt == null) throw new IllegalStateException("Missing CommonEvents.livingTick");
            return replaceHasEffect(lt, helper);
        }
        if (entry.equals("com/github/alexmodguy/alexscaves/server/entity/living/TremorzillaEntity.class")) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if ("breakBlocksAround".equals(m.name) || "breakBlocksInBoundingBox".equals(m.name)) {
                    c |= replaceGetBlockStateLoaded(m, helper);
                }
            }
            return c;
        }
        if (AC_SETBASE_CLASSES.contains(entry)) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if ("tick".equals(m.name) && "()V".equals(m.desc)) {
                    c |= replaceSetBaseValue(m, helper);
                }
            }
            return c;
        }
        return false;
    }

    // ==================== 2. CATACLYSM TRANSFORMS ====================

    private static boolean transformCat(String entry, ClassNode cn) {
        String helper = "com/github/L_Ender/lionfishapi/OalgoOpt7Fast";
        if (entry.equals("com/github/L_Ender/lionfishapi/mixin/EntityMixin.class")) {
            MethodNode fc = findMethod(cn, "fluidCollision", "(L" + VEC3 + ";)L" + VEC3 + ";");
            if (fc == null) throw new IllegalStateException("Missing lionfishapi EntityMixin.fluidCollision");
            clearBody(fc);
            fc.instructions.add(new VarInsnNode(ALOAD, 0));
            fc.instructions.add(new TypeInsnNode(CHECKCAST, ENT));
            fc.instructions.add(new VarInsnNode(ALOAD, 1));
            fc.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "fluidCollision", "(L" + ENT + ";L" + VEC3 + ";)L" + VEC3 + ";", false));
            fc.instructions.add(new InsnNode(ARETURN));
            return true;
        }
        if (entry.equals("com/github/L_Ender/cataclysm/mixin/LivingEntityMixin.class")) {
            MethodNode ca = findMethodByName(cn, "onCanAttack");
            if (ca == null) throw new IllegalStateException("Missing cataclysm LivingEntityMixin.onCanAttack");
            return replaceHasEffect(ca, helper);
        }
        Set<String> methods = CAT_BLOCKSCAN_METHODS.get(entry);
        if (methods != null) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if (methods.contains(m.name)) {
                    c |= replaceGetBlockStateLoaded(m, helper);
                    c |= replaceGetFluidStateLoaded(m, helper);
                }
            }
            return c;
        }
        return false;
    }

    // ==================== 3. GOETY TRANSFORMS ====================

    private static boolean transformGoety(String entry, ClassNode cn) {
        String helper = "com/Polarice3/Goety/utils/OalgoOpt7Fast";
        if (entry.equals("com/Polarice3/Goety/mixin/LivingEntityMixin.class")) {
            String self = cn.name;
            // 1. goetyHasEffect
            MethodNode ghe = findMethod(cn, "goetyHasEffect", "(L" + HLD + ";L" + CIR + ";)V");
            if (ghe == null) throw new IllegalStateException("Missing goetyHasEffect");
            clearBody(ghe);
            LabelNode lRet = new LabelNode();
            LabelNode lMatchPoison = new LabelNode();
            ghe.instructions.add(new VarInsnNode(ALOAD, 0));
            ghe.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, self, "getActiveEffectsMap", "()L" + MAP_T + ";", false));
            ghe.instructions.add(new VarInsnNode(ASTORE, 3));
            ghe.instructions.add(new VarInsnNode(ALOAD, 3));
            ghe.instructions.add(new JumpInsnNode(IFNULL, lRet));
            ghe.instructions.add(new VarInsnNode(ALOAD, 3));
            ghe.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP_T, "isEmpty", "()Z", true));
            ghe.instructions.add(new JumpInsnNode(IFNE, lRet));
            ghe.instructions.add(new VarInsnNode(ALOAD, 1));
            ghe.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/effect/MobEffects", "POISON", "L" + HLD + ";"));
            ghe.instructions.add(new JumpInsnNode(IF_ACMPEQ, lMatchPoison));
            ghe.instructions.add(new VarInsnNode(ALOAD, 1));
            ghe.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/effect/MobEffects", "POISON", "L" + HLD + ";"));
            ghe.instructions.add(new MethodInsnNode(INVOKEINTERFACE, HLD, "is", "(L" + HLD + ";)Z", true));
            ghe.instructions.add(new JumpInsnNode(IFEQ, lRet));
            ghe.instructions.add(lMatchPoison);
            ghe.instructions.add(new FrameNode(F_FULL, 4, new Object[]{self, HLD, CIR, MAP_T}, 0, new Object[]{}));
            ghe.instructions.add(new VarInsnNode(ALOAD, 3));
            ghe.instructions.add(new FieldInsnNode(GETSTATIC, "com/Polarice3/Goety/common/effects/GoetyEffects", "ACID_VENOM", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            ghe.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP_T, "containsKey", "(Ljava/lang/Object;)Z", true));
            ghe.instructions.add(new JumpInsnNode(IFEQ, lRet));
            ghe.instructions.add(new VarInsnNode(ALOAD, 2));
            ghe.instructions.add(new InsnNode(ICONST_1));
            ghe.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            ghe.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));
            ghe.instructions.add(lRet);
            ghe.instructions.add(new FrameNode(F_FULL, 4, new Object[]{self, HLD, CIR, MAP_T}, 0, new Object[]{}));
            ghe.instructions.add(new InsnNode(RETURN));

            // 2. canAttack: early return if !(target instanceof Player)
            MethodNode ca = findMethod(cn, "canAttack", "(L" + LIV + ";L" + CIR + ";)V");
            if (ca == null) throw new IllegalStateException("Missing Goety LivingEntityMixin.canAttack");
            InsnList pre = new InsnList();
            LabelNode lGo = new LabelNode();
            pre.add(new VarInsnNode(ALOAD, 1));
            pre.add(new TypeInsnNode(INSTANCEOF, PLR));
            pre.add(new JumpInsnNode(IFNE, lGo));
            pre.add(new InsnNode(RETURN));
            pre.add(lGo);
            pre.add(new FrameNode(F_FULL, 3, new Object[]{self, LIV, CIR}, 0, new Object[]{}));
            ca.instructions.insert(pre);
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/mixin/EntityMixin.class")) {
            MethodNode fi = findMethod(cn, "fireImmune", "(L" + CIR + ";)V");
            if (fi == null) throw new IllegalStateException("Missing Goety EntityMixin.fireImmune");
            boolean changed = false;
            for (AbstractInsnNode insn = fi.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof TypeInsnNode tin && tin.getOpcode() == INSTANCEOF && LIV.equals(tin.desc)) {
                    tin.desc = PLR;
                    changed = true;
                    break;
                }
            }
            if (!changed) throw new IllegalStateException("Expected INSTANCEOF LivingEntity in Goety EntityMixin.fireImmune");
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/mixin/SensorMixin.class")) {
            MethodNode mdt = findMethodByName(cn, "mixinDoTick");
            if (mdt == null) throw new IllegalStateException("Missing SensorMixin.mixinDoTick");
            // Find the final RETURN's label (bci 187, which has F_FULL [SensorMixin, ServerLevel, LivingEntity, CallbackInfo])
            LabelNode lReturn = null;
            for (AbstractInsnNode insn = mdt.instructions.getLast(); insn != null; insn = insn.getPrevious()) {
                if (insn instanceof LabelNode ln) {
                    // Find label immediately preceding final RETURN (possibly with FrameNode/LineNumberNode between)
                    AbstractInsnNode cur = ln.getNext();
                    while (cur != null && (cur instanceof FrameNode || cur instanceof LineNumberNode)) cur = cur.getNext();
                    if (cur != null && cur.getOpcode() == RETURN && cur.getNext() == null || (cur != null && cur.getOpcode() == RETURN && nextReal(cur) == null)) {
                        lReturn = ln;
                        break;
                    }
                }
            }
            if (lReturn == null) throw new IllegalStateException("Missing final return label in SensorMixin.mixinDoTick");
            // Replace sequence: GETSTATIC NEAREST_VISIBLE_LIVING_ENTITIES -> INVOKEVIRTUAL Brain.getMemory -> INVOKESTATIC NearestVisibleLivingEntities.empty -> INVOKEVIRTUAL Optional.orElse -> CHECKCAST NearestVisibleLivingEntities -> ASTORE 8
            boolean replaced = false;
            for (AbstractInsnNode insn = mdt.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fin && fin.getOpcode() == GETSTATIC && "NEAREST_VISIBLE_LIVING_ENTITIES".equals(fin.name)) {
                    // Collect up through ASTORE 8
                    AbstractInsnNode cur = fin;
                    VarInsnNode astore8 = null;
                    while (cur != null) {
                        if (cur instanceof VarInsnNode vin && vin.getOpcode() == ASTORE && vin.var == 8) {
                            astore8 = vin;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    if (astore8 == null) throw new IllegalStateException("Expected ASTORE 8 in SensorMixin.mixinDoTick");
                    AbstractInsnNode after = astore8.getNext();
                    // Remove fin..astore8
                    cur = fin;
                    while (cur != after) {
                        AbstractInsnNode nxt = cur.getNext();
                        mdt.instructions.remove(cur);
                        cur = nxt;
                    }
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(INVOKESTATIC, helper, "getVisibleOrNull",
                        "(Lnet/minecraft/world/entity/ai/Brain;)Lnet/minecraft/world/entity/ai/memory/NearestVisibleLivingEntities;", false));
                    rep.add(new VarInsnNode(ASTORE, 8));
                    rep.add(new VarInsnNode(ALOAD, 8));
                    rep.add(new JumpInsnNode(IFNULL, lReturn));
                    mdt.instructions.insertBefore(after, rep);
                    replaced = true;
                    break;
                }
            }
            if (!replaced) throw new IllegalStateException("Could not patch SensorMixin.mixinDoTick");
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/utils/MiscCapHelper.class")) {
            String self = cn.name;
            String imisc = "com/Polarice3/Goety/common/capabilities/misc/IMisc";
            // 1. isFreezing
            MethodNode isf = findMethod(cn, "isFreezing", "(L" + LIV + ";)Z");
            if (isf == null) throw new IllegalStateException("Missing MiscCapHelper.isFreezing");
            clearBody(isf);
            LabelNode lF = new LabelNode();
            isf.instructions.add(new VarInsnNode(ALOAD, 0));
            isf.instructions.add(new MethodInsnNode(INVOKESTATIC, self, "getExistingCapability", "(L" + LIV + ";)L" + imisc + ";", false));
            isf.instructions.add(new VarInsnNode(ASTORE, 1));
            isf.instructions.add(new VarInsnNode(ALOAD, 1));
            isf.instructions.add(new JumpInsnNode(IFNULL, lF));
            isf.instructions.add(new VarInsnNode(ALOAD, 1));
            isf.instructions.add(new MethodInsnNode(INVOKEINTERFACE, imisc, "freezeLevel", "()I", true));
            isf.instructions.add(new JumpInsnNode(IFLE, lF));
            isf.instructions.add(new InsnNode(ICONST_1));
            isf.instructions.add(new InsnNode(IRETURN));
            isf.instructions.add(lF);
            isf.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LIV, imisc}, 0, new Object[]{}));
            isf.instructions.add(new InsnNode(ICONST_0));
            isf.instructions.add(new InsnNode(IRETURN));

            // 2. 14 int getters (13 default 0, getCustomFoodLevel default -1!)
            String[][] intGetters = {
                {"freezeLevel", "freezeLevel", "0"},
                {"getShields", "shields", "0"},
                {"getShieldTime", "shieldTime", "0"},
                {"getShieldCool", "shieldCool", "0"},
                {"getAmbientSoundTime", "ambientSoundTime", "0"},
                {"getClientTargetID", "getClientTargetID", "0"},
                {"getMobTargetID", "getMobTargetID", "0"},
                {"getEnchanterID", "getEnchanterID", "0"},
                {"getEnchanterTime", "getEnchanterTime", "0"},
                {"getNoHealTime", "getNoHealTime", "0"},
                {"getShakeTime", "getShakeTime", "0"},
                {"getCustomFoodLevel", "getCustomFoodLevel", "-1"},
                {"getSunscreen", "getSunscreen", "0"},
            };
            for (String[] g : intGetters) {
                MethodNode m = findMethod(cn, g[0], "(L" + LIV + ";)I");
                if (m == null) throw new IllegalStateException("Missing MiscCapHelper." + g[0]);
                // Inspect existing IMisc call name so we never mismatch an interface method name
                String imiscCall = g[1];
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode min && min.owner.equals(imisc) && "()I".equals(min.desc)) {
                        imiscCall = min.name;
                        break;
                    }
                }
                int defVal = Integer.parseInt(g[2]);
                clearBody(m);
                LabelNode lDef = new LabelNode();
                m.instructions.add(new VarInsnNode(ALOAD, 0));
                m.instructions.add(new MethodInsnNode(INVOKESTATIC, self, "getExistingCapability", "(L" + LIV + ";)L" + imisc + ";", false));
                m.instructions.add(new VarInsnNode(ASTORE, 1));
                m.instructions.add(new VarInsnNode(ALOAD, 1));
                m.instructions.add(new JumpInsnNode(IFNULL, lDef));
                m.instructions.add(new VarInsnNode(ALOAD, 1));
                m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, imisc, imiscCall, "()I", true));
                m.instructions.add(new InsnNode(IRETURN));
                m.instructions.add(lDef);
                m.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LIV, imisc}, 0, new Object[]{}));
                m.instructions.add(new InsnNode(defVal == -1 ? ICONST_M1 : ICONST_0));
                m.instructions.add(new InsnNode(IRETURN));
            }

            // 3. getCustomSpinTexture
            MethodNode cst = findMethod(cn, "getCustomSpinTexture", "(L" + LIV + ";)L" + ID_T + ";");
            if (cst != null) {
                clearBody(cst);
                LabelNode lDefTex = new LabelNode();
                LabelNode lEmptyStr = new LabelNode();
                cst.instructions.add(new VarInsnNode(ALOAD, 0));
                cst.instructions.add(new MethodInsnNode(INVOKESTATIC, self, "getExistingCapability", "(L" + LIV + ";)L" + imisc + ";", false));
                cst.instructions.add(new VarInsnNode(ASTORE, 1));
                cst.instructions.add(new VarInsnNode(ALOAD, 1));
                cst.instructions.add(new JumpInsnNode(IFNULL, lDefTex));
                cst.instructions.add(new VarInsnNode(ALOAD, 1));
                cst.instructions.add(new MethodInsnNode(INVOKEINTERFACE, imisc, "customSpinTexture", "()Ljava/lang/String;", true));
                cst.instructions.add(new VarInsnNode(ASTORE, 2));
                cst.instructions.add(new VarInsnNode(ALOAD, 2));
                cst.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
                cst.instructions.add(new JumpInsnNode(IFNE, lEmptyStr));
                cst.instructions.add(new VarInsnNode(ALOAD, 2));
                cst.instructions.add(new MethodInsnNode(INVOKESTATIC, ID_T, "parse", "(Ljava/lang/String;)L" + ID_T + ";", false));
                cst.instructions.add(new InsnNode(ARETURN));
                cst.instructions.add(lEmptyStr);
                cst.instructions.add(new FrameNode(F_FULL, 3, new Object[]{LIV, imisc, "java/lang/String"}, 0, new Object[]{}));
                cst.instructions.add(new InsnNode(ACONST_NULL));
                cst.instructions.add(new InsnNode(ARETURN));
                cst.instructions.add(lDefTex);
                cst.instructions.add(new FrameNode(F_FULL, 2, new Object[]{LIV, imisc}, 0, new Object[]{}));
                cst.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "defaultSpinTexture", "()L" + ID_T + ";", false));
                cst.instructions.add(new InsnNode(ARETURN));
            }

            // 4. setFreezing(LivingEntity, int): skip attaching when val == 0 && getExistingCapability == null
            MethodNode sf = findMethod(cn, "setFreezing", "(L" + LIV + ";I)V");
            if (sf != null) {
                InsnList pre = new InsnList();
                LabelNode lProceed = new LabelNode();
                pre.add(new VarInsnNode(ILOAD, 1));
                pre.add(new JumpInsnNode(IFNE, lProceed));
                pre.add(new VarInsnNode(ALOAD, 0));
                pre.add(new MethodInsnNode(INVOKESTATIC, self, "getExistingCapability", "(L" + LIV + ";)L" + imisc + ";", false));
                pre.add(new JumpInsnNode(IFNONNULL, lProceed));
                pre.add(new InsnNode(RETURN));
                pre.add(lProceed);
                pre.add(new FrameNode(F_FULL, 2, new Object[]{LIV, INTEGER}, 0, new Object[]{}));
                sf.instructions.insert(pre);
            }
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/common/events/StunnedEvents.class")) {
            MethodNode m = findMethodByName(cn, "isStunned");
            return m != null && replaceHasEffect(m, helper);
        }
        if (entry.equals("com/Polarice3/Goety/common/events/PotionEvents.class")) {
            MethodNode m = findMethodByName(cn, "LivingEffects");
            return m != null && replaceHasEffect(m, helper);
        }
        if (entry.equals("com/Polarice3/Goety/utils/ItemHelper.class")) {
            String armorMat = "net/minecraft/world/item/equipment/ArmorMaterial";
            MethodNode m = findMethod(cn, "armorSet", "(L" + LIV + ";L" + armorMat + ";)Z");
            if (m == null) throw new IllegalStateException("Missing ItemHelper.armorSet");
            InsnList pre = new InsnList();
            LabelNode lGo = new LabelNode();
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "HEAD", "Lnet/minecraft/world/entity/EquipmentSlot;"));
            pre.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)L" + ISTK + ";", false));
            pre.add(new MethodInsnNode(INVOKEVIRTUAL, ISTK, "isEmpty", "()Z", false));
            pre.add(new JumpInsnNode(IFEQ, lGo));
            pre.add(new InsnNode(ICONST_0));
            pre.add(new InsnNode(IRETURN));
            pre.add(lGo);
            pre.add(new FrameNode(F_FULL, 2, new Object[]{LIV, armorMat}, 0, new Object[]{}));
            m.instructions.insert(pre);
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/common/events/ModEvents.class")) {
            MethodNode m = findMethodByName(cn, "LivingEffects");
            if (m == null) throw new IllegalStateException("Missing ModEvents.LivingEffects");
            // Replace LDC 32.0; DSTORE 3; ALOAD 2; GETSTATIC FOLLOW_RANGE; INVOKEVIRTUAL getAttribute; IFNULL L; ... DSTORE 3;
            boolean patched = false;
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && Double.valueOf(32.0d).equals(ldc.cst)) {
                    AbstractInsnNode n1 = nextReal(ldc);
                    if (n1 instanceof VarInsnNode ds3 && ds3.getOpcode() == DSTORE && ds3.var == 3) {
                        // Find IFNULL target label (bci 74)
                        AbstractInsnNode cur = ds3.getNext();
                        LabelNode ifnullTarget = null;
                        int scan = 0;
                        while (cur != null && scan < 12) {
                            if (cur instanceof JumpInsnNode jin && jin.getOpcode() == IFNULL) {
                                ifnullTarget = jin.label;
                                break;
                            }
                            cur = cur.getNext();
                            scan++;
                        }
                        if (ifnullTarget != null) {
                            // Remove all instructions from ldc up to (not including) ifnullTarget
                            cur = ldc;
                            while (cur != null && cur != ifnullTarget) {
                                AbstractInsnNode nxt = cur.getNext();
                                m.instructions.remove(cur);
                                cur = nxt;
                            }
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(ALOAD, 2));
                            rep.add(new MethodInsnNode(INVOKESTATIC, helper, "followRangeIfNeeded", "(L" + MOB + ";)D", false));
                            rep.add(new VarInsnNode(DSTORE, 3));
                            m.instructions.insertBefore(ifnullTarget, rep);
                            patched = true;
                            break;
                        }
                    }
                }
            }
            if (!patched) throw new IllegalStateException("Could not patch FOLLOW_RANGE in ModEvents.LivingEffects");
            return true;
        }
        if (entry.equals("com/Vivideru/Goety/common/events/VivideruCommonEvents.class")) {
            String ev = "net/neoforged/neoforge/event/tick/EntityTickEvent$Post";
            String vItems = "com/Vivideru/Goety/common/items/VivideruItems";
            String dh = "net/neoforged/neoforge/registries/DeferredHolder";
            MethodNode m = findMethod(cn, "onEntityTick", "(L" + ev + ";)V");
            if (m == null) throw new IllegalStateException("Missing VivideruCommonEvents.onEntityTick");
            clearBody(m);
            LabelNode lRet = new LabelNode();
            LabelNode lHeal = new LabelNode();
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ev, "getEntity", "()L" + ENT + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new TypeInsnNode(INSTANCEOF, LIV));
            m.instructions.add(new JumpInsnNode(IFEQ, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new TypeInsnNode(CHECKCAST, LIV));
            m.instructions.add(new VarInsnNode(ASTORE, 2));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new FieldInsnNode(GETFIELD, LIV, "tickCount", "I"));
            m.instructions.add(new IntInsnNode(BIPUSH, 100));
            m.instructions.add(new InsnNode(IREM));
            m.instructions.add(new JumpInsnNode(IFNE, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getHealth", "()F", false));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getMaxHealth", "()F", false));
            m.instructions.add(new InsnNode(FCMPG));
            m.instructions.add(new JumpInsnNode(IFGE, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "level", "()L" + LVL + ";", false));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LVL, "isClientSide", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFNE, lRet));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "BODY", "Lnet/minecraft/world/entity/EquipmentSlot;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)L" + ISTK + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 3));
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ISTK, "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFNE, lRet));
            String[] fields = {"DARK_WOLF_ARMOR", "BLACK_BEAST_DARK_ARMOR", "WARG_DARK_ARMOR"};
            for (int i = 0; i < fields.length; i++) {
                m.instructions.add(new VarInsnNode(ALOAD, 3));
                m.instructions.add(new FieldInsnNode(GETSTATIC, vItems, fields[i], "L" + dh + ";"));
                m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, dh, "get", "()Ljava/lang/Object;", false));
                m.instructions.add(new TypeInsnNode(CHECKCAST, ITEM));
                m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ISTK, "is", "(Ljava/lang/Object;)Z", false));
                m.instructions.add(new JumpInsnNode(i < fields.length - 1 ? IFNE : IFEQ, i < fields.length - 1 ? lHeal : lRet));
            }
            m.instructions.add(lHeal);
            m.instructions.add(new FrameNode(F_FULL, 4, new Object[]{ev, ENT, LIV, ISTK}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(ALOAD, 2));
            m.instructions.add(new InsnNode(FCONST_1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LIV, "heal", "(F)V", false));
            m.instructions.add(lRet);
            m.instructions.add(new FrameNode(F_FULL, 2, new Object[]{ev, ENT}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(RETURN));
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/utils/CuriosFinder.class")) {
            MethodNode fp = findMethod(cn, "findCurio", "(L" + LIV + ";L" + PRED_T + ";)L" + ISTK + ";");
            MethodNode fi = findMethod(cn, "findCurio", "(L" + LIV + ";L" + ITEM + ";)L" + ISTK + ";");
            if (fp == null || fi == null) throw new IllegalStateException("Missing CuriosFinder.findCurio overloads");
            clearBody(fp);
            fp.instructions.add(new VarInsnNode(ALOAD, 0));
            fp.instructions.add(new VarInsnNode(ALOAD, 1));
            fp.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "findCurioPredicate", "(L" + LIV + ";L" + PRED_T + ";)L" + ISTK + ";", false));
            fp.instructions.add(new InsnNode(ARETURN));
            clearBody(fi);
            fi.instructions.add(new VarInsnNode(ALOAD, 0));
            fi.instructions.add(new VarInsnNode(ALOAD, 1));
            fi.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "findCurioItem", "(L" + LIV + ";L" + ITEM + ";)L" + ISTK + ";", false));
            fi.instructions.add(new InsnNode(ARETURN));
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/common/entities/boss/Apostle.class")) {
            MethodNode m = findMethod(cn, "aiStep", "()V");
            if (m == null) throw new IllegalStateException("Missing Apostle.aiStep");
            boolean patched = false;
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode gbs && gbs.getOpcode() == INVOKEVIRTUAL
                        && LVL.equals(gbs.owner) && "getBlockStates".equals(gbs.name)
                        && ("(L" + AABB_T + ";)Ljava/util/stream/Stream;").equals(gbs.desc)) {
                    AbstractInsnNode n1 = nextReal(gbs);
                    AbstractInsnNode n2 = (n1 != null) ? nextReal(n1) : null;
                    if (n1 instanceof InvokeDynamicInsnNode && n2 instanceof MethodInsnNode am
                            && am.getOpcode() == INVOKEINTERFACE && "java/util/stream/Stream".equals(am.owner)
                            && "anyMatch".equals(am.name)) {
                        m.instructions.remove(gbs);
                        am.setOpcode(INVOKESTATIC);
                        am.owner = helper;
                        am.name = "anyLoadedBlockState";
                        am.desc = "(L" + LVL + ";L" + AABB_T + ";L" + PRED_T + ";)Z";
                        am.itf = false;
                        patched = true;
                        break;
                    }
                }
            }
            if (!patched) throw new IllegalStateException("Could not patch getBlockStates().anyMatch() in Apostle.aiStep");
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/common/entities/ai/FreePrisonerGoal.class")) {
            String self = cn.name;
            String prisoner = "com/Polarice3/Goety/common/entities/ally/illager/raider/Prisoner";
            MethodNode m = findMethod(cn, "canUse", "()Z");
            if (m == null) throw new IllegalStateException("Missing FreePrisonerGoal.canUse");
            // Find `INVOKEINTERFACE java/util/List.isEmpty ()Z` followed by `IFNE target`
            boolean patched = false;
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min && "java/util/List".equals(min.owner) && "isEmpty".equals(min.name)) {
                    AbstractInsnNode nxt = nextReal(min);
                    if (nxt instanceof JumpInsnNode jin && jin.getOpcode() == IFNE) {
                        LabelNode endLbl = jin.label;
                        // Remove everything strictly between jin and endLbl
                        AbstractInsnNode cur = jin.getNext();
                        while (cur != null && cur != endLbl) {
                            AbstractInsnNode next = cur.getNext();
                            m.instructions.remove(cur);
                            cur = next;
                        }
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new VarInsnNode(ALOAD, 4));
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new FieldInsnNode(GETFIELD, self, "liberator", "L" + MOB + ";"));
                        rep.add(new MethodInsnNode(INVOKESTATIC, helper, "findNearestPrisoner", "(L" + LIST_T + ";L" + MOB + ";)L" + prisoner + ";", false));
                        rep.add(new FieldInsnNode(PUTFIELD, self, "prisoner", "L" + prisoner + ";"));
                        m.instructions.insertBefore(endLbl, rep);
                        patched = true;
                        break;
                    }
                }
            }
            if (!patched) throw new IllegalStateException("Could not patch FreePrisonerGoal.canUse");
            return true;
        }
        if (entry.equals("com/Polarice3/Goety/common/entities/ally/illager/raider/RaiderServant$ObtainLeaderBannerGoal.class")) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if (!"canUse".equals(m.name) && !"tick".equals(m.name)) continue;
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn instanceof MethodInsnNode s && "java/util/List".equals(s.owner) && "stream".equals(s.name)) {
                        AbstractInsnNode f = nextReal(s);
                        if (f instanceof MethodInsnNode ff && "java/util/stream/Stream".equals(ff.owner) && "findFirst".equals(ff.name)) {
                            next = ff.getNext();
                            m.instructions.remove(s);
                            ff.setOpcode(INVOKESTATIC);
                            ff.owner = helper;
                            ff.name = "firstOrEmpty";
                            ff.desc = "(L" + LIST_T + ";)L" + OPT_T + ";";
                            ff.itf = false;
                            c = true;
                        }
                    }
                    insn = next;
                }
            }
            return c;
        }
        if (entry.equals("com/Polarice3/Goety/common/entities/ai/ModLeaveWaterGoal.class")
                || entry.equals("com/Polarice3/Goety/common/entities/ai/TryFindWaterGoal.class")
                || entry.equals("com/Polarice3/Goety/common/entities/util/BrewGas.class")) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                c |= replaceGetBlockStateLoaded(m, helper);
                c |= replaceGetFluidStateLoaded(m, helper);
            }
            return c;
        }
        return false;
    }

    // ==================== 4. ICE AND FIRE TRANSFORMS ====================

    private static boolean transformIaf(String entry, ClassNode cn) {
        String helper = "dev/vladeezyy/iceandfire/neoforge/OalgoOpt7Fast";
        if (entry.equals("com/github/alexthe666/iceandfire/entity/ai/AiDebug.class")) {
            MethodNode m = findMethod(cn, "isEnabled", "()Z");
            if (m == null) throw new IllegalStateException("Missing AiDebug.isEnabled");
            clearBody(m);
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "isAiDebugEnabled", "()Z", false));
            m.instructions.add(new InsnNode(IRETURN));
            return true;
        }
        if (entry.equals("com/github/alexthe666/iceandfire/entity/props/CapabilityHandler.class")) {
            String ev = "dev/vladeezyy/iceandfire/bus/EntityTickEvent$Pre";
            MethodNode m = findMethod(cn, "tickData", "(L" + ev + ";)V");
            if (m == null) throw new IllegalStateException("Missing CapabilityHandler.tickData");
            clearBody(m);
            LabelNode lDone = new LabelNode();
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, ev, "getEntity", "()L" + ENT + ";", false));
            m.instructions.add(new VarInsnNode(ASTORE, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new TypeInsnNode(INSTANCEOF, LIV));
            m.instructions.add(new JumpInsnNode(IFEQ, lDone));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new TypeInsnNode(CHECKCAST, LIV));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "tickExistingEntityData", "(L" + LIV + ";)V", false));
            m.instructions.add(lDone);
            m.instructions.add(new FrameNode(F_FULL, 2, new Object[]{ev, ENT}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(RETURN));
            return true;
        }
        if (entry.equals("dev/vladeezyy/iceandfire/neoforge/IceAndFireNeoForge.class")) {
            String nfTickPre = "net/neoforged/neoforge/event/tick/EntityTickEvent$Pre";
            String nfTarget = "net/neoforged/neoforge/event/entity/living/LivingChangeTargetEvent";
            MethodNode m8 = findMethod(cn, "lambda$registerGameEvents$8", "(L" + nfTickPre + ";)V");
            if (m8 == null) throw new IllegalStateException("Missing IceAndFireNeoForge.lambda$registerGameEvents$8");
            clearBody(m8);
            m8.instructions.add(new VarInsnNode(ALOAD, 0));
            m8.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "onEntityTickPre", "(L" + nfTickPre + ";)V", false));
            m8.instructions.add(new InsnNode(RETURN));

            MethodNode m14 = findMethod(cn, "lambda$registerGameEvents$14", "(L" + nfTarget + ";)V");
            if (m14 == null) throw new IllegalStateException("Missing IceAndFireNeoForge.lambda$registerGameEvents$14");
            InsnList pre = new InsnList();
            LabelNode lGo = new LabelNode();
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new MethodInsnNode(INVOKEVIRTUAL, nfTarget, "getNewAboutToBeSetTarget", "()L" + LIV + ";", false));
            pre.add(new JumpInsnNode(IFNONNULL, lGo));
            pre.add(new InsnNode(RETURN));
            pre.add(lGo);
            pre.add(new FrameNode(F_FULL, 1, new Object[]{nfTarget}, 0, new Object[]{}));
            m14.instructions.insert(pre);
            return true;
        }
        if (entry.equals("com/github/alexthe666/iceandfire/mixin/VehiclePassThroughMixin.class")) {
            MethodNode m = findMethodByName(cn, "iceandfire$passThrough");
            if (m == null) return false;
            return replaceMethodCall(m, INVOKEINTERFACE, LVLR, "getBlockState", "(L" + BPOS + ";)L" + BST + ";",
                helper, "getLoadedBlockStateReader", "(L" + LVLR + ";L" + BPOS + ";)L" + BST + ";");
        }
        if (entry.equals("com/github/alexthe666/iceandfire/pathfinding/PathNavigateDeathWormLand.class")) {
            MethodNode m = findMethodByName(cn, "isPositionClear");
            return m != null && replaceGetBlockStateLoaded(m, helper);
        }
        if (entry.equals("com/github/alexthe666/iceandfire/entity/EntityMyrmexBase.class")) {
            MethodNode m = findMethod(cn, "tick", "()V");
            return m != null && replaceSetBaseValue(m, helper);
        }
        if (IAF_RANDOM_CLASSES.contains(entry)) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if (!"finalizeSpawn".equals(m.name) && !"createEgg".equals(m.name) && !"doHurtTarget".equals(m.name)) continue;
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn instanceof TypeInsnNode tin && tin.getOpcode() == NEW && "java/util/Random".equals(tin.desc)) {
                        AbstractInsnNode n1 = nextReal(tin);
                        AbstractInsnNode n2 = (n1 != null) ? nextReal(n1) : null;
                        if (n1 != null && n1.getOpcode() == DUP
                                && n2 instanceof MethodInsnNode init && init.getOpcode() == INVOKESPECIAL
                                && "java/util/Random".equals(init.owner) && "<init>".equals(init.name) && "()V".equals(init.desc)) {
                            next = init.getNext();
                            m.instructions.remove(tin);
                            m.instructions.remove(n1);
                            init.setOpcode(INVOKESTATIC);
                            init.owner = TLR_T;
                            init.name = "current";
                            init.desc = "()L" + TLR_T + ";";
                            init.itf = false;
                            c = true;
                        }
                    }
                    insn = next;
                }
            }
            return c;
        }
        return false;
    }

    // ==================== 5. ALEXS MOBS TRANSFORMS ====================

    private static boolean transformAm(String entry, ClassNode cn) {
        String helper = "com/github/alexthe666/alexsmobs/OalgoOpt7Fast";
        if (entry.equals("com/github/alexthe666/alexsmobs/event/ServerEvents.class")) {
            String despEv = "net/neoforged/neoforge/event/entity/living/MobDespawnEvent";
            MethodNode m = findMethod(cn, "onEntityDespawnAttempt", "(L" + despEv + ";)V");
            if (m == null) throw new IllegalStateException("Missing AlexsMobs ServerEvents.onEntityDespawnAttempt");
            clearBody(m);
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "onEntityDespawnAttempt", "(L" + despEv + ";)V", false));
            m.instructions.add(new InsnNode(RETURN));
            return true;
        }
        if (entry.equals("com/github/alexthe666/alexsmobs/misc/AMCompat.class")) {
            String mobEff = "net/minecraft/world/effect/MobEffect";
            MethodNode m = findMethod(cn, "effect", "(L" + mobEff + ";)L" + HLD + ";");
            if (m == null) throw new IllegalStateException("Missing AMCompat.effect");
            clearBody(m);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, helper, "cachedEffectHolder", "(L" + mobEff + ";)L" + HLD + ";", false));
            m.instructions.add(new InsnNode(ARETURN));
            return true;
        }
        if (AM_SETBASE_CLASSES.contains(entry)) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if ("tick".equals(m.name) && "()V".equals(m.desc)) {
                    c |= replaceSetBaseValue(m, helper);
                }
            }
            return c;
        }
        Set<String> methods = AM_BLOCKSCAN_METHODS.get(entry);
        if (methods != null) {
            boolean c = false;
            for (MethodNode m : cn.methods) {
                if (methods.contains(m.name)) {
                    c |= replaceGetBlockStateLoaded(m, helper);
                    c |= replaceGetFluidStateLoaded(m, helper);
                }
            }
            return c;
        }
        return false;
    }

    // ==================== 6. ARPHEX TRANSFORMS ====================

    private static boolean transformArp(String entry, ClassNode cn) {
        String helper = "net/arphex/extras/OalgoOpt7Fast";
        String dreg = "net/minecraft/core/DefaultedRegistry";
        boolean c = false;
        if (entry.startsWith("net/arphex/procedures/")) {
            boolean doNbt = ARP_NBT_PROCEDURES.contains(entry);
            for (MethodNode m : cn.methods) {
                if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
                if (doNbt) {
                    c |= replaceMethodCall(m, INVOKEVIRTUAL, NBT, "getDoubleOr", "(Ljava/lang/String;D)D",
                        helper, "getDoubleOr", "(L" + NBT + ";Ljava/lang/String;D)D");
                    c |= replaceMethodCall(m, INVOKEVIRTUAL, NBT, "getBooleanOr", "(Ljava/lang/String;Z)Z",
                        helper, "getBooleanOr", "(L" + NBT + ";Ljava/lang/String;Z)Z");
                    c |= replaceMethodCall(m, INVOKEVIRTUAL, NBT, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;",
                        helper, "getStringOr", "(L" + NBT + ";Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;");
                }
                // Replace LevelAccessor/Level.getEntitiesOfClass(Class, AABB, Predicate)List
                c |= replaceMethodCall(m, INVOKEINTERFACE, LVLA, "getEntitiesOfClass",
                    "(Ljava/lang/Class;L" + AABB_T + ";L" + PRED_T + ";)L" + LIST_T + ";",
                    helper, "getEntitiesOfClass",
                    "(L" + LVLA + ";Ljava/lang/Class;L" + AABB_T + ";L" + PRED_T + ";)L" + LIST_T + ";");
                c |= replaceMethodCall(m, INVOKEVIRTUAL, LVL, "getEntitiesOfClass",
                    "(Ljava/lang/Class;L" + AABB_T + ";L" + PRED_T + ";)L" + LIST_T + ";",
                    helper, "getEntitiesOfClass",
                    "(L" + LVLA + ";Ljava/lang/Class;L" + AABB_T + ";L" + PRED_T + ";)L" + LIST_T + ";");

                // Replace (INVOKEINTERFACE DefaultedRegistry.getKey(Object)Identifier, INVOKEVIRTUAL Identifier.toString()String)
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn instanceof MethodInsnNode gk && gk.getOpcode() == INVOKEINTERFACE
                            && dreg.equals(gk.owner) && "getKey".equals(gk.name)
                            && ("(Ljava/lang/Object;)L" + ID_T + ";").equals(gk.desc)) {
                        AbstractInsnNode ts = nextNonLine(gk);
                        if (ts instanceof MethodInsnNode tsm && tsm.getOpcode() == INVOKEVIRTUAL
                                && ID_T.equals(tsm.owner) && "toString".equals(tsm.name)
                                && "()Ljava/lang/String;".equals(tsm.desc)) {
                            next = tsm.getNext();
                            m.instructions.remove(gk);
                            tsm.setOpcode(INVOKESTATIC);
                            tsm.owner = helper;
                            tsm.name = "registryKeyString";
                            tsm.desc = "(L" + dreg + ";Ljava/lang/Object;)Ljava/lang/String;";
                            tsm.itf = false;
                            c = true;
                        }
                    }
                    insn = next;
                }
            }
            return c;
        }
        if (entry.startsWith("net/arphex/entity/") && entry.contains("TryFindWaterGoal")) {
            for (MethodNode m : cn.methods) {
                c |= replaceGetFluidStateLoaded(m, helper);
                c |= replaceGetBlockStateLoaded(m, helper);
            }
            return c;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode nextNonLine(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur instanceof LineNumberNode) {
            cur = cur.getNext();
        }
        return cur;
    }
}
"""


def resolve_targets(target: Path) -> list[tuple[str, Path]]:
    if target.is_file():
        spec = TARGET_SPECS.get(target.name)
        if spec is None:
            raise SystemExit(f"ERROR: unsupported JAR for patch_w2_opt_7_26_4.py: {target.name}")
        return [(spec[0], target)]
    if target.is_dir():
        found: list[tuple[str, Path]] = []
        for jar_name, (kind, _) in TARGET_SPECS.items():
            p = target / jar_name
            if p.is_file():
                found.append((kind, p))
        if not found:
            raise SystemExit(f"ERROR: no OPT-7 target JARs found in {target}")
        return found
    raise SystemExit(f"ERROR: path does not exist: {target}")


def quick_check_jar(kind: str, jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    _, sentinels = next((v for v in TARGET_SPECS.values() if v[0] == kind))
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in sentinels:
            if entry not in names:
                return False
            if MARKER_BYTES not in zf.read(entry):
                return False
    return True


def run_java_patcher(mode: str, targets: list[tuple[str, Path]], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_w2_opt7_") as td:
        tdir = Path(td)
        src = tdir / "Opt7Patcher.java"
        src.write_text(OPT7_PATCHER_JAVA, encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(src)], check=True)
        cp = f"{tdir}{os.pathsep}{asm_cp}"
        all_ok = True
        for kind, jar_path in targets:
            res = subprocess.run([java, "-cp", cp, "Opt7Patcher", mode, kind, str(jar_path)])
            if mode == "check":
                if res.returncode != 0:
                    all_ok = False
            else:
                if res.returncode != 0:
                    return res.returncode
                verify_zip_integrity(jar_path)
                with zipfile.ZipFile(jar_path, "r") as zf:
                    for info in zf.infolist():
                        if is_signature_entry(info.filename):
                            raise RuntimeError(f"Signature left in {jar_path.name}: {info.filename}")
                        low = info.filename.lower()
                        if low.startswith("meta-inf/jarjar/") and low.endswith(".jar"):
                            if info.compress_type != zipfile.ZIP_STORED:
                                raise RuntimeError(f"JiJ not ZIP_STORED in {jar_path.name}: {info.filename}")
        return 0 if all_ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave-2 OPT-7 deep entity-AI & spawn hotspot bytecode patcher (MC 26.4 / Java 25)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="PATH", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="PATH", help="Apply patch in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 JARs")
    args = parser.parse_args()

    if args.check:
        targets = resolve_targets(Path(args.check))
        all_ok = True
        for kind, jar_path in targets:
            ok = quick_check_jar(kind, jar_path)
            print(f"CHECK {jar_path.name} [{kind}]: {'APPLIED' if ok else 'MISSING'}")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    targets = resolve_targets(Path(args.apply))
    return run_java_patcher("apply", targets, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
