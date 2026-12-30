#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 5 tech/power suites (MC 26.4).

Targets 4 JARs (supports --mods DIR --check | --apply):
  1. Oritech-Suite-26.4.jar (oritech 2.0.0-exp18 + oritechthings 0.1.9)
     - AcceleratorSpeedSensorBlockEntity: fix infinite loop in readNumber/readItemStack
       (missing getSuperclass() when field exists with wrong type/null), cache Method/Field
       reflection in ConcurrentHashMap, tick uses ignored param + isLoaded(targetDesignator),
       cache RecipeMap->collision recipes & Item->velocity lookup instead of full modpack
       recipeMap().values() scan every tick, cache Direction.values() in notifyNeighbors.
     - AcceleratorMotorInteractionMixin: fix Block.equals(DeferredBlock) -> .get(),
       2x Transaction.openRoot() -> open(getCurrentOpenedTransaction()), fix long->float->long
       velocity precision stall above 2^24.
     - AcceleratorParticleLogicMixin: Transaction.openRoot() -> open(getCurrentOpenedTransaction()),
       throttle createMagneticFieldParticles to every 4 ticks.
     - OritechScreenHandler & OritechEnergyItem: Transaction.openRoot() -> open(getCurrentOpenedTransaction()).
     - FluidPipeInterfaceEntity / EnergyPipeInterfaceEntity / ItemPipeInterfaceEntity:
       clear cachedNetworkTargets = null when BlockCapabilityCache.getCapability() throws
       IllegalStateException; add 6-slot source BlockCapabilityCache in Fluid/Item pipes;
       key ItemPipeInterfaceEntity.blockedUntil per-Level with expiry pruning.
     - NuclearReactorControllerBlockEntity#outputEnergy: cache BlockCapabilityCache per port
       (reset on ISE) and use rotating startIndex instead of ArrayList copy + shuffle.
     - DronePortEntityMixin: isLoaded guards in validateCrossDimensionalAddonState &
       setCrossDimensionalTarget.
     - AcceleratorParticleLogic: replace Stream/toList/forEach in resetCachedGate &
       resetNearbyCache with direct Iterator.remove() loops.

  2. Powah-26.4.0-alpha.jar
     - PowahBaseEnergyStorageBlockEntity & CableBlockEntity: null out capabilityCaches[idx]
       when BlockCapabilityCache.getCapability() throws IllegalStateException.
     - PowahBaseEnergyStorageBlockEntity#onFirstTick: remove unconditional sync().
     - ReactorBlockEntity: guard processTemperature sync(5) on state change or open GUI / 5t;
       guard chargeItems(1) and push Transaction loop on stored > 0L; cache 6-side
       BlockCapabilityCache instead of raw EnergyUtil.pushEnergy.
     - EnergizingRodBlockEntity: fix BlockPos.ZERO reference compare (if_acmpeq -> equals);
       skip orb.fillEnergy(0).
     - EnergizingOrbBlockEntity: guard fillEnergy sync(5) on filled > 0L; merge double
       (2r+1)^3 preRemoveSideEffects cube loop into a single pass.
     - PlayerTransmitterBlockEntity#postTick: skip Transaction + inv scan when stored <= 0L.
     - PowahBaseBlockEntity#readSync: cache Redstone.values() and clamp NBT ordinal.
     - Dead asset trim (0 internal + 0 cross-jar refs): remove 16 legacy
       assets/powah/textures/gui/book/images/*.png + assets/lollipop/textures/misc/magic/sym.png.

  3. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar
     - FluxControllerHandler: eliminate dead ArrayList/WirelessHandler/List.of/Curios
       allocations in updatePlayers() (never read by chargeAllItems); skip & remove
       disconnected/dead ServerPlayer refs in chargeAllItems().
     - OalgoWirelessAccess#chargeAccess: check EnergyUtils blacklist + single ForgeEnergy
       ItemAccess capability fast-path before allocating resource.toStack(amount).
     - TileFluxDevice: throttle markChunkUnsaved() in markEnergyChanged() to 40t; throttle
       GUI makeDeviceBuffer(this, -1) in onServerTick() to every 4t.
     - ServerFluxNetwork: companion IdentityHashMap sets for O(1) contains() checks in
       enqueueConnectionAddition/Removal (synced in handleConnectionQueue/onDelete).

  4. pneumaticcraft-repressurized-8.2.25+mc26.4.jar
     - NetworkUtils: cache class-hierarchy getDeclaredFields()/getAnnotation() in
       getSyncedFields(); replace e.printStackTrace() with Log.error.
     - MachineAirHandler: zero-alloc disperseAir() using instance scratch arrays (skips
       ArrayList(6) + Connection + 2 Iterators per tick per pressurized tube/machine).
     - AssemblyIOUnitBlockEntity#tickServer: replace System.out.printf with Log.warning.
     - AbstractPneumaticCraftBlockEntity#countPlayersUsing: replace Stream chain with loop.
     - PressureTubeBlockEntity#onNeighborTileUpdate: replace Stream chain with loop.
     - PressureChamberValveBlockEntity#handleEntitiesInChamber: throttle to every 10t
       and cache multiblock AABB.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
Every transformed class is verified via CheckClassAdapter(false) + Analyzer<BasicValue>(BasicVerifier).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_jdk_bin

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchOptTechPower implements Opcodes {
    private static final String ORITECH_JAR = "Oritech-Suite-26.4.jar";
    private static final String POWAH_JAR = "Powah-26.4.0-alpha.jar";
    private static final String FLUX_JAR = "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar";
    private static final String PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar";

    private static final String MARKER_PREFIX = "oalgo$optTechPowerV1";
    private static final String TX_CLS = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX_DESC = "Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;";
    private static final String TX_DESC = "Lnet/neoforged/neoforge/transfer/transaction/Transaction;";
    private static final String CAP_CACHE = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String CAP_CACHE_DESC = "Lnet/neoforged/neoforge/capabilities/BlockCapabilityCache;";
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_DESC = "Lnet/minecraft/core/Direction;";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String BPOS_DESC = "Lnet/minecraft/core/BlockPos;";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "Lnet/minecraft/world/level/Level;";
    private static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String SLEVEL_DESC = "Lnet/minecraft/server/level/ServerLevel;";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BSTATE_DESC = "Lnet/minecraft/world/level/block/state/BlockState;";
    private static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BE_DESC = "Lnet/minecraft/world/level/block/entity/BlockEntity;";
    private static final String ENERGY_HANDLER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    private static final String CAP_ENERGY = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    private static final String CAP_FLUID = "net/neoforged/neoforge/capabilities/Capabilities$Fluid";
    private static final String CAP_ITEM = "net/neoforged/neoforge/capabilities/Capabilities$Item";
    private static final String BCAP_DESC = "Lnet/neoforged/neoforge/capabilities/BlockCapability;";
    private static final String ICAP_DESC = "Lnet/neoforged/neoforge/capabilities/ItemCapability;";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEM_DESC = "Lnet/minecraft/world/item/Item;";
    private static final String ISTACK = "net/minecraft/world/item/ItemStack";
    private static final String ISTACK_DESC = "Lnet/minecraft/world/item/ItemStack;";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchOptTechPower <check|apply> <modsDir>");
            System.exit(2);
        }
        String mode = args[0];
        if (!"check".equals(mode) && !"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path modsDir = Path.of(args[1]);
        boolean apply = "apply".equals(mode);
        boolean allOk = true;
        int needsPatch = 0;

        String[] jars = {ORITECH_JAR, POWAH_JAR, FLUX_JAR, PNC_JAR};
        for (String jarName : jars) {
            Path jarPath = modsDir.resolve(jarName);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                allOk = false;
                continue;
            }
            boolean patched = processJar(jarPath, jarName, apply);
            if (!apply && !patched) {
                needsPatch++;
            }
        }
        if (!allOk) {
            System.exit(2);
        }
        if (!apply) {
            System.out.println("CHECK_RESULT=" + (needsPatch == 0 ? "UP_TO_DATE" : "NEEDS_PATCH(" + needsPatch + ")"));
            System.exit(needsPatch == 0 ? 0 : 1);
        }
        System.out.println("APPLY_RESULT=OK");
    }

    private static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        Map<String, byte[]> entries = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                if (!e.isDirectory()) {
                    try (InputStream in = zf.getInputStream(e)) {
                        entries.put(e.getName(), in.readAllBytes());
                    }
                }
            }
        }
        boolean already = switch (jarName) {
            case ORITECH_JAR -> hasMarker(entries, "com/lumengrid/oritechthings/entity/custom/AcceleratorSpeedSensorBlockEntity.class")
                    && hasMarker(entries, "rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity.class")
                    && hasMarker(entries, "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity.class");
            case POWAH_JAR -> hasMarker(entries, "owmii/powah/block/reactor/ReactorBlockEntity.class")
                    && hasMarker(entries, "owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity.class")
                    && !entries.containsKey("assets/lollipop/textures/misc/magic/sym.png");
            case FLUX_JAR -> hasMarker(entries, "sonar/fluxnetworks/common/device/FluxControllerHandler.class")
                    && hasMarker(entries, "sonar/fluxnetworks/common/device/TileFluxDevice.class")
                    && hasMarker(entries, "sonar/fluxnetworks/common/connection/ServerFluxNetwork.class");
            case PNC_JAR -> hasMarker(entries, "me/desht/pneumaticcraft/common/network/NetworkUtils.class")
                    && hasMarker(entries, "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.class")
                    && hasMarker(entries, "me/desht/pneumaticcraft/common/block/entity/processing/PressureChamberValveBlockEntity.class");
            default -> false;
        };
        if (already) {
            System.out.println(jarName + ": ALREADY_UP_TO_DATE");
            return true;
        }
        if (!apply) {
            System.out.println(jarName + ": NEEDS_PATCH");
            return false;
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> removals = new LinkedHashSet<>();

        switch (jarName) {
            case ORITECH_JAR -> patchOritech(entries, replacements);
            case POWAH_JAR -> patchPowah(entries, replacements, removals);
            case FLUX_JAR -> patchFlux(entries, replacements);
            case PNC_JAR -> patchPnc(entries, replacements);
        }

        // Verify every modified class with CheckClassAdapter + BasicVerifier before writing.
        for (Map.Entry<String, byte[]> me : replacements.entrySet()) {
            verifyClass(me.getKey(), me.getValue());
        }

        rewriteJar(jarPath, replacements, removals);
        System.out.println(jarName + ": PATCHED (" + replacements.size() + " classes, -" + removals.size() + " entries)");
        return true;
    }

    private static boolean hasMarker(Map<String, byte[]> entries, String clsEntry) {
        byte[] b = entries.get(clsEntry);
        if (b == null) return false;
        ClassNode cn = readClass(b);
        for (FieldNode fn : cn.fields) {
            if (MARKER_PREFIX.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER_PREFIX.equals(fn.name)) return;
        }
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER_PREFIX, "Z", null, Integer.valueOf(1)));
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClass(String name, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        ClassVisitor cca = new CheckClassAdapter(cw, false);
        cr.accept(cca, 0);
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + " :: " + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements, Set<String> removals) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(6);
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry e = en.nextElement();
                    String name = e.getName();
                    if (removals.contains(name)) continue;
                    // Strip signature files if modifying a jar.
                    String up = name.toUpperCase(Locale.ROOT);
                    if (name.startsWith("META-INF/") && (up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC"))) {
                        continue;
                    }
                    byte[] rep = replacements.get(name);
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(e.getTime());
                    if (rep != null) {
                        zos.putNextEntry(outE);
                        zos.write(rep);
                        zos.closeEntry();
                    } else {
                        if (e.getMethod() == ZipEntry.STORED) {
                            byte[] data;
                            try (InputStream in = zf.getInputStream(e)) {
                                data = in.readAllBytes();
                            }
                            outE.setMethod(ZipEntry.STORED);
                            outE.setSize(data.length);
                            outE.setCompressedSize(data.length);
                            CRC32 crc = new CRC32();
                            crc.update(data);
                            outE.setCrc(crc.getValue());
                            zos.putNextEntry(outE);
                            zos.write(data);
                            zos.closeEntry();
                        } else {
                            zos.putNextEntry(outE);
                            try (InputStream in = zf.getInputStream(e)) {
                                in.transferTo(zos);
                            }
                            zos.closeEntry();
                        }
                    }
                }
            }
            // Verify zip integrity.
            try (ZipFile chk = new ZipFile(tmp.toFile())) {
                Enumeration<? extends ZipEntry> en = chk.entries();
                Set<String> seen = new HashSet<>();
                byte[] buf = new byte[16384];
                while (en.hasMoreElements()) {
                    ZipEntry e = en.nextElement();
                    if (!seen.add(e.getName())) throw new IllegalStateException("Duplicate entry: " + e.getName());
                    if (!e.isDirectory()) {
                        try (InputStream in = chk.getInputStream(e)) {
                            while (in.read(buf) >= 0) {}
                        }
                    }
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "#" + name + desc);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static MethodNode findOrRequireClinit(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) return mn;
        }
        MethodNode cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new InsnNode(RETURN));
        cn.methods.add(cl);
        return cl;
    }

    private static void prependClinit(ClassNode cn, InsnList init) {
        MethodNode cl = findOrRequireClinit(cn);
        cl.instructions.insert(init);
    }

    private static void appendBeforeReturns(MethodNode mn, InsnList extra) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == RETURN) {
                InsnList copy = cloneInsnList(extra);
                mn.instructions.insertBefore(insn, copy);
            }
        }
    }

    private static InsnList cloneInsnList(InsnList src) {
        Map<LabelNode, LabelNode> map = new HashMap<>();
        for (AbstractInsnNode i = src.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof LabelNode ln) map.put(ln, new LabelNode());
        }
        InsnList dst = new InsnList();
        for (AbstractInsnNode i = src.getFirst(); i != null; i = i.getNext()) {
            dst.add(i.clone(map));
        }
        return dst;
    }

    private static int replaceOpenRoot(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESTATIC
                        && TX_CLS.equals(min.owner)
                        && "openRoot".equals(min.name)
                        && ("()" + TX_DESC).equals(min.desc)) {
                    mn.instructions.insertBefore(min, new MethodInsnNode(
                            INVOKESTATIC, TX_CLS, "getCurrentOpenedTransaction", "()" + TX_CTX_DESC, false));
                    min.name = "open";
                    min.desc = "(" + TX_CTX_DESC + ")" + TX_DESC;
                    count++;
                }
            }
        }
        return count;
    }

    private static void replaceDirectionValues(ClassNode cn, String fieldName, Set<String> skipMethods) {
        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, fieldName, "[" + DIR_DESC, null, null));
            InsnList cl = new InsnList();
            cl.add(new MethodInsnNode(INVOKESTATIC, DIR, "values", "()[" + DIR_DESC, false));
            cl.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, "[" + DIR_DESC));
            prependClinit(cn, cl);
        }
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || skipMethods.contains(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESTATIC
                        && DIR.equals(min.owner)
                        && "values".equals(min.name)
                        && ("()[" + DIR_DESC).equals(min.desc)) {
                    mn.instructions.set(min, new FieldInsnNode(GETSTATIC, cn.name, fieldName, "[" + DIR_DESC));
                }
                insn = next;
            }
        }
    }

    private static void addMethodIfAbsent(ClassNode cn, MethodNode mn) {
        for (MethodNode existing : cn.methods) {
            if (existing.name.equals(mn.name) && existing.desc.equals(mn.desc)) return;
        }
        cn.methods.add(mn);
    }

    // ==================== 1. ORITECH-SUITE ====================

    private static void patchOritech(Map<String, byte[]> entries, Map<String, byte[]> out) {
        // OR-1: AcceleratorSpeedSensorBlockEntity
        {
            String entry = "com/lumengrid/oritechthings/entity/custom/AcceleratorSpeedSensorBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            patchSpeedSensor(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // OR-2: AcceleratorMotorInteractionMixin
        {
            String entry = "com/lumengrid/oritechthings/mixin/AcceleratorMotorInteractionMixin.class";
            ClassNode cn = readClass(entries.get(entry));
            patchMotorMixin(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // OR-3: AcceleratorParticleLogicMixin
        {
            String entry = "com/lumengrid/oritechthings/mixin/AcceleratorParticleLogicMixin.class";
            ClassNode cn = readClass(entries.get(entry));
            int n = replaceOpenRoot(cn);
            if (n != 1) throw new IllegalStateException("Expected 1 openRoot in AcceleratorParticleLogicMixin, got " + n);
            patchMagFieldParticles(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // Extra verified openRoot sites in Oritech
        for (String entry : new String[]{
                "rearth/oritech/client/ui/OritechScreenHandler.class",
                "rearth/oritech/item/tools/util/OritechEnergyItem.class"}) {
            ClassNode cn = readClass(entries.get(entry));
            int n = replaceOpenRoot(cn);
            if (n > 0) {
                addMarker(cn);
                out.put(entry, writeClass(cn));
            }
        }
        // OR-4: Oritech pipes (ISE recovery + source cap cache + per-dim blockedUntil)
        patchOritechPipe(entries, out, "rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity.class",
                CAP_FLUID, "net/neoforged/neoforge/transfer/ResourceHandler", true);
        patchOritechPipe(entries, out, "rearth/oritech/block/entity/pipes/ItemPipeInterfaceEntity.class",
                CAP_ITEM, "net/neoforged/neoforge/transfer/ResourceHandler", true);
        patchOritechPipe(entries, out, "rearth/oritech/block/entity/pipes/EnergyPipeInterfaceEntity.class",
                CAP_ENERGY, ENERGY_HANDLER, false);
        // OR-5: NuclearReactorControllerBlockEntity
        {
            String entry = "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            patchOritechReactor(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // OR-6: DronePortEntityMixin
        {
            String entry = "com/lumengrid/oritechthings/mixin/DronePortEntityMixin.class";
            ClassNode cn = readClass(entries.get(entry));
            patchDronePortMixin(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // OR-7: AcceleratorParticleLogic
        {
            String entry = "rearth/oritech/block/entity/accelerator/AcceleratorParticleLogic.class";
            ClassNode cn = readClass(entries.get(entry));
            patchAcceleratorParticleLogic(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
    }

    private static void patchSpeedSensor(ClassNode cn) {
        // 1) Cache Direction.values() in notifyNeighbors
        replaceDirectionValues(cn, "OALGO$DIRS", Collections.emptySet());

        // 2) Add reflection caches + recipe velocity cache
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO$METHOD_CACHE",
                "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO$FIELD_CACHE",
                "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO$MISS",
                "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "OALGO$RECIPE_MAP_REF",
                "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "OALGO$COLLISION_RECIPES",
                "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "OALGO$ITEM_VEL_CACHE",
                "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$METHOD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        cl.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        cl.add(new TypeInsnNode(NEW, "java/lang/Object"));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$MISS", "Ljava/lang/Object;"));
        prependClinit(cn, cl);

        // 3) Fix infinite loop + uncached reflection in readNumber & readItemStack
        for (String[] spec : new String[][]{
                {"readNumber", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/Number;", "java/lang/Number"},
                {"readItemStack", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/world/item/ItemStack;", ISTACK}}) {
            MethodNode mn = findMethod(cn, spec[0], spec[1]);
            rebuildCachedReadMethod(cn.name, mn, spec[2]);
        }

        // 4) Replace invokeNoArg with cached Method lookup
        {
            MethodNode mn = findMethod(cn, "invokeNoArg", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;");
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables.clear();
            LabelNode lFound = new LabelNode();
            LabelNode lNotMiss = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lInvokeStart = new LabelNode();
            LabelNode lInvokeEnd = new LabelNode();
            LabelNode lInvokeCatch = new LabelNode();
            LabelNode lNullArg = new LabelNode();

            // if (obj == null) return null;
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new JumpInsnNode(IFNONNULL, lNullArg));
            mn.instructions.add(new InsnNode(ACONST_NULL));
            mn.instructions.add(new InsnNode(ARETURN));
            mn.instructions.add(lNullArg);
            mn.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));

            // String key = obj.getClass().getName() + "#" + methodName;
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            mn.instructions.add(new VarInsnNode(ASTORE, 2)); // Class<?> cls
            mn.instructions.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            mn.instructions.add(new InsnNode(DUP));
            mn.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            mn.instructions.add(new VarInsnNode(ALOAD, 2));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            mn.instructions.add(new LdcInsnNode("#"));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            mn.instructions.add(new VarInsnNode(ALOAD, 1));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            mn.instructions.add(new VarInsnNode(ASTORE, 3)); // key

            // Object cached = OALGO$METHOD_CACHE.get(key);
            mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$METHOD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            mn.instructions.add(new VarInsnNode(ALOAD, 3));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            mn.instructions.add(new VarInsnNode(ASTORE, 4)); // cached
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            mn.instructions.add(new JumpInsnNode(IFNULL, lFound));
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$MISS", "Ljava/lang/Object;"));
            mn.instructions.add(new JumpInsnNode(IF_ACMPNE, lNotMiss));
            mn.instructions.add(new InsnNode(ACONST_NULL));
            mn.instructions.add(new InsnNode(ARETURN));

            // Walk superclass chain once to populate cache
            mn.instructions.add(lFound);
            mn.instructions.add(new FrameNode(F_APPEND, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Object"}, 0, null));
            mn.instructions.add(new VarInsnNode(ALOAD, 2));
            mn.instructions.add(new VarInsnNode(ASTORE, 5)); // cur
            mn.instructions.add(lLoop);
            mn.instructions.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/Class"}, 0, null));
            mn.instructions.add(new VarInsnNode(ALOAD, 5));
            mn.instructions.add(new JumpInsnNode(IFNULL, lDone));
            mn.instructions.add(lTryStart);
            mn.instructions.add(new VarInsnNode(ALOAD, 5));
            mn.instructions.add(new VarInsnNode(ALOAD, 1));
            mn.instructions.add(new InsnNode(ICONST_0));
            mn.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getDeclaredMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            mn.instructions.add(new VarInsnNode(ASTORE, 6));
            mn.instructions.add(new VarInsnNode(ALOAD, 6));
            mn.instructions.add(new InsnNode(ICONST_1));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "setAccessible", "(Z)V", false));
            mn.instructions.add(new VarInsnNode(ALOAD, 6));
            mn.instructions.add(new VarInsnNode(ASTORE, 4));
            mn.instructions.add(lTryEnd);
            mn.instructions.add(new JumpInsnNode(GOTO, lDone));
            mn.instructions.add(lCatch);
            mn.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
            mn.instructions.add(new InsnNode(POP));
            mn.instructions.add(new VarInsnNode(ALOAD, 5));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSuperclass", "()Ljava/lang/Class;", false));
            mn.instructions.add(new VarInsnNode(ASTORE, 5));
            mn.instructions.add(new JumpInsnNode(GOTO, lLoop));

            mn.instructions.add(lDone);
            mn.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
            mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$METHOD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            mn.instructions.add(new VarInsnNode(ALOAD, 3));
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            LabelNode lHasM = new LabelNode();
            mn.instructions.add(new JumpInsnNode(IFNONNULL, lHasM));
            mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$MISS", "Ljava/lang/Object;"));
            LabelNode lPut = new LabelNode();
            mn.instructions.add(new JumpInsnNode(GOTO, lPut));
            mn.instructions.add(lHasM);
            mn.instructions.add(new FrameNode(F_FULL, 6, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/Class", "java/lang/String", "java/lang/Object", "java/lang/Class"}, 2, new Object[]{"java/util/concurrent/ConcurrentHashMap", "java/lang/String"}));
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            mn.instructions.add(lPut);
            mn.instructions.add(new FrameNode(F_FULL, 6, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/Class", "java/lang/String", "java/lang/Object", "java/lang/Class"}, 3, new Object[]{"java/util/concurrent/ConcurrentHashMap", "java/lang/String", "java/lang/Object"}));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            mn.instructions.add(new InsnNode(POP));
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            mn.instructions.add(new JumpInsnNode(IFNONNULL, lNotMiss));
            mn.instructions.add(new InsnNode(ACONST_NULL));
            mn.instructions.add(new InsnNode(ARETURN));

            mn.instructions.add(lNotMiss);
            mn.instructions.add(new FrameNode(F_FULL, 5, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/Class", "java/lang/String", "java/lang/Object"}, 0, new Object[]{}));
            mn.instructions.add(lInvokeStart);
            mn.instructions.add(new VarInsnNode(ALOAD, 4));
            mn.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/reflect/Method"));
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new InsnNode(ICONST_0));
            mn.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
            mn.instructions.add(lInvokeEnd);
            mn.instructions.add(new InsnNode(ARETURN));
            mn.instructions.add(lInvokeCatch);
            mn.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
            mn.instructions.add(new InsnNode(POP));
            mn.instructions.add(new InsnNode(ACONST_NULL));
            mn.instructions.add(new InsnNode(ARETURN));

            mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/ReflectiveOperationException"));
            mn.tryCatchBlocks.add(new TryCatchBlockNode(lInvokeStart, lInvokeEnd, lInvokeCatch, "java/lang/ReflectiveOperationException"));
        }

        // 5) Fix tick(): use param 3 (ignored) instead of level.getBlockEntity(pos), guard isLoaded(targetDesignator), throttle 4t
        {
            MethodNode mn = findMethod(cn, "tick",
                    "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";L" + BE + ";)V");
            // Replace first level.getBlockEntity(pos) (for self) with ALOAD 3
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min
                        && LEVEL.equals(min.owner)
                        && "getBlockEntity".equals(min.name)
                        && ("(L" + BPOS + ";)L" + BE + ";").equals(min.desc)) {
                    // Check if previous two instructions are ALOAD 0, ALOAD 1 (self lookup)
                    AbstractInsnNode p1 = prevReal(min);
                    AbstractInsnNode p2 = prevReal(p1);
                    if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 1
                            && p2 instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD && v2.var == 0) {
                        mn.instructions.remove(p2);
                        mn.instructions.remove(p1);
                        mn.instructions.set(min, new VarInsnNode(ALOAD, 3));
                    } else if (p1 instanceof FieldInsnNode fi && "targetDesignator".equals(fi.name)) {
                        // Guard: if (!level.isLoaded(sensor.targetDesignator)) return;
                        LabelNode lLoaded = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, 0));
                        g.add(new VarInsnNode(ALOAD, 4));
                        g.add(new FieldInsnNode(GETFIELD, cn.name, "targetDesignator", BPOS_DESC));
                        g.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BPOS_DESC + ")Z", false));
                        g.add(new JumpInsnNode(IFNE, lLoaded));
                        g.add(new InsnNode(RETURN));
                        g.add(lLoaded);
                        g.add(new FrameNode(F_SAME, 0, null, 0, null));
                        // Insert right before `aload 0; aload 4; getfield targetDesignator`
                        AbstractInsnNode p3 = prevReal(p2);
                        mn.instructions.insertBefore(p3, g);
                    }
                }
                insn = next;
            }
        }

        // 6) Cache RecipeMap -> collision recipes + Item -> max required velocity in getRequiredVelocityFromRecipe
        patchSpeedSensorRecipeCache(cn);
    }

    private static void patchSpeedSensorRecipeCache(ClassNode cn) {
        // In getRequiredVelocityFromRecipe: replace recipeMap().values() call with cached collision-recipe filter
        // AND wrap the full body with Item -> Integer cache keyed by RecipeMap reference identity!
        MethodNode mn = findMethod(cn, "getRequiredVelocityFromRecipe", "(L" + BE + ";L" + LEVEL + ";)I");
        mn.localVariables.clear();
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$filterCollisionRecipes",
                "(Lnet/minecraft/world/item/crafting/RecipeMap;)Ljava/util/Collection;", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lRebuild = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$RECIPE_MAP_REF", "Ljava/lang/Object;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lRebuild));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$COLLISION_RECIPES", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRebuild));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lRebuild);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2)); // filtered
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "values", "()Ljava/util/Collection;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"net/minecraft/world/item/crafting/RecipeMap", TOP, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "id", "()Lnet/minecraft/resources/ResourceKey;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("oritech"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("particle_collision"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
            LabelNode lAdd = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lAdd));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new LdcInsnNode("particle"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(lAdd);
            il.add(new FrameNode(F_FULL, 6, new Object[]{"net/minecraft/world/item/crafting/RecipeMap", TOP, "java/util/ArrayList", "java/util/Iterator", "net/minecraft/world/item/crafting/RecipeHolder", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"net/minecraft/world/item/crafting/RecipeMap", TOP, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$ITEM_VEL_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$COLLISION_RECIPES", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$RECIPE_MAP_REF", "Ljava/lang/Object;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
        }
        addMethodIfAbsent(cn, helper);

        // Replace `recipeMap.values()` with `oalgo$filterCollisionRecipes(recipeMap)` and add per-Item cache!
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && "net/minecraft/world/item/crafting/RecipeMap".equals(min.owner)
                    && "values".equals(min.name)
                    && "()Ljava/util/Collection;".equals(min.desc)) {
                min.setOpcode(INVOKESTATIC);
                min.owner = cn.name;
                min.name = "oalgo$filterCollisionRecipes";
                min.desc = "(Lnet/minecraft/world/item/crafting/RecipeMap;)Ljava/util/Collection;";
                min.itf = false;
                // Wait: after ASTORE 4 (allRecipes), check OALGO$ITEM_VEL_CACHE.get(activeItem.getItem())
                AbstractInsnNode storeNode = nextReal(min);
                if (storeNode instanceof VarInsnNode v && v.getOpcode() == ASTORE) {
                    int itemVar = 3; // activeItem slot verified from javap L78
                    LabelNode lCompute = new LabelNode();
                    InsnList chk = new InsnList();
                    chk.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$ITEM_VEL_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
                    chk.add(new VarInsnNode(ASTORE, 15));
                    chk.add(new VarInsnNode(ALOAD, 15));
                    chk.add(new JumpInsnNode(IFNULL, lCompute));
                    chk.add(new VarInsnNode(ALOAD, 15));
                    chk.add(new VarInsnNode(ALOAD, itemVar));
                    chk.add(new MethodInsnNode(INVOKEVIRTUAL, ISTACK, "getItem", "()" + ITEM_DESC, false));
                    chk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    chk.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
                    chk.add(new VarInsnNode(ASTORE, 16));
                    chk.add(new VarInsnNode(ALOAD, 16));
                    chk.add(new JumpInsnNode(IFNULL, lCompute));
                    chk.add(new VarInsnNode(ALOAD, 16));
                    chk.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                    chk.add(new InsnNode(IRETURN));
                    chk.add(lCompute);
                    chk.add(new FrameNode(F_FULL, 5, new Object[]{BE_DESC.substring(1, BE_DESC.length()-1), LEVEL, SLEVEL, ISTACK, "java/util/Collection"}, 0, new Object[]{}));
                    mn.instructions.insert(storeNode, chk);
                    // Drop duplicate leading Collection from the next original F_APPEND frame (now shifted after lCompute).
                    for (AbstractInsnNode q = lCompute.getNext(); q != null; q = q.getNext()) {
                        if (q instanceof FrameNode fn && fn.type == F_APPEND
                                && fn.local != null && fn.local.size() >= 2 && "java/util/Collection".equals(fn.local.get(0))) {
                            List<Object> rest = new ArrayList<>(fn.local.subList(1, fn.local.size()));
                            mn.instructions.set(fn, new FrameNode(F_APPEND, rest.size(), rest.toArray(), 0, null));
                            break;
                        }
                    }
                }
                // Before final IRETURN (iload 5; ireturn), store into OALGO$ITEM_VEL_CACHE
                AbstractInsnNode last = mn.instructions.getLast();
                while (last != null && last.getOpcode() != IRETURN) last = last.getPrevious();
                if (last != null) {
                    AbstractInsnNode il5 = prevReal(last);
                    LabelNode lSkipPut = new LabelNode();
                    InsnList put = new InsnList();
                    put.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$ITEM_VEL_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
                    put.add(new InsnNode(DUP));
                    put.add(new JumpInsnNode(IFNULL, lSkipPut));
                    put.add(new VarInsnNode(ALOAD, 3));
                    put.add(new MethodInsnNode(INVOKEVIRTUAL, ISTACK, "getItem", "()" + ITEM_DESC, false));
                    put.add(new VarInsnNode(ILOAD, 5));
                    put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                    put.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                    put.add(new InsnNode(POP));
                    LabelNode lAfter = new LabelNode();
                    put.add(new JumpInsnNode(GOTO, lAfter));
                    put.add(lSkipPut);
                    put.add(new FrameNode(F_FULL, 6, new Object[]{BE_DESC.substring(1, BE_DESC.length()-1), LEVEL, SLEVEL, ISTACK, "java/util/Collection", INTEGER}, 1, new Object[]{"java/util/concurrent/ConcurrentHashMap"}));
                    put.add(new InsnNode(POP));
                    put.add(lAfter);
                    put.add(new FrameNode(F_SAME, 0, null, 0, null));
                    mn.instructions.insertBefore(il5, put);
                }
                break;
            }
        }
    }

    private static void rebuildCachedReadMethod(String owner, MethodNode mn, String targetInternal) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();

        InsnList il = mn.instructions;
        LabelNode lCheckFieldGetter = new LabelNode();
        LabelNode lTryField = new LabelNode();
        LabelNode lCacheCheck = new LabelNode();
        LabelNode lCacheHit = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lLoopDone = new LabelNode();
        LabelNode lReadStart = new LabelNode();
        LabelNode lReadEnd = new LabelNode();
        LabelNode lReadCatch = new LabelNode();
        LabelNode lMissStore = new LabelNode();
        LabelNode lDoStore = new LabelNode();
        LabelNode lNullRet = new LabelNode();
        LabelNode lFieldNonNull = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, owner, "invokeNoArg", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(INSTANCEOF, targetInternal));
        il.add(new JumpInsnNode(IFEQ, lCheckFieldGetter));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(CHECKCAST, targetInternal));
        il.add(new InsnNode(ARETURN));

        il.add(lCheckFieldGetter);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, owner, "invokeNoArg", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new TypeInsnNode(INSTANCEOF, targetInternal));
        il.add(new JumpInsnNode(IFEQ, lTryField));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new TypeInsnNode(CHECKCAST, targetInternal));
        il.add(new InsnNode(ARETURN));

        il.add(lTryField);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, lCacheCheck));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lCacheCheck);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode("#"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new FieldInsnNode(GETSTATIC, owner, "OALGO$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lCacheHit));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new FieldInsnNode(GETSTATIC, owner, "OALGO$MISS", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(IF_ACMPNE, lFieldNonNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lCacheHit);
        il.add(new FrameNode(F_APPEND, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Object"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(lLoop);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/lang/Class"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lLoopDone));
        il.add(lTryStart);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(GOTO, lLoopDone));
        il.add(lCatch);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSuperclass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lLoopDone);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(GETSTATIC, owner, "OALGO$FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNONNULL, lMissStore));
        il.add(new FieldInsnNode(GETSTATIC, owner, "OALGO$MISS", "Ljava/lang/Object;"));
        il.add(new JumpInsnNode(GOTO, lDoStore));
        il.add(lMissStore);
        il.add(new FrameNode(F_FULL, 9, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/String", "java/lang/Object", "java/lang/Object", "java/lang/Class", "java/lang/String", "java/lang/Object", "java/lang/Class"}, 2, new Object[]{"java/util/concurrent/ConcurrentHashMap", "java/lang/String"}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(lDoStore);
        il.add(new FrameNode(F_FULL, 9, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/String", "java/lang/Object", "java/lang/Object", "java/lang/Class", "java/lang/String", "java/lang/Object", "java/lang/Class"}, 3, new Object[]{"java/util/concurrent/ConcurrentHashMap", "java/lang/String", "java/lang/Object"}));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNONNULL, lFieldNonNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lFieldNonNull);
        il.add(new FrameNode(F_FULL, 8, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/String", "java/lang/Object", "java/lang/Object", "java/lang/Class", "java/lang/String", "java/lang/Object"}, 0, new Object[]{}));
        il.add(lReadStart);
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/reflect/Field"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new TypeInsnNode(INSTANCEOF, targetInternal));
        il.add(new JumpInsnNode(IFEQ, lNullRet));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new TypeInsnNode(CHECKCAST, targetInternal));
        il.add(lReadEnd);
        il.add(new InsnNode(ARETURN));
        il.add(lReadCatch);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(POP));
        il.add(lNullRet);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/ReflectiveOperationException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lReadStart, lReadEnd, lReadCatch, "java/lang/ReflectiveOperationException"));
    }

    private static void patchMotorMixin(ClassNode cn) {
        // 1) Fix Transaction.openRoot() -> open(getCurrentOpenedTransaction())
        int n = replaceOpenRoot(cn);
        if (n != 2) throw new IllegalStateException("Expected 2 openRoot in AcceleratorMotorInteractionMixin, got " + n);

        // 2) Fix Block.equals(DeferredBlock) -> DeferredBlock.get()
        MethodNode find = findMethod(cn, "findMotorAddon",
                "(L" + LEVEL + ";L" + BPOS + ";)Lcom/lumengrid/oritechthings/mixin/AcceleratorMotorInteractionMixin$AddonStats;");
        int eqFixed = 0;
        for (AbstractInsnNode insn = find.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && "rearth/oritech/init/BlockContent".equals(fi.owner)
                    && ("MACHINE_SPEED_ADDON".equals(fi.name) || "MACHINE_EFFICIENCY_ADDON".equals(fi.name))
                    && "Lnet/neoforged/neoforge/registries/DeferredBlock;".equals(fi.desc)) {
                find.instructions.insert(fi, new MethodInsnNode(
                        INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredBlock", "get", "()Ljava/lang/Object;", false));
                eqFixed++;
            }
        }
        if (eqFixed != 2) throw new IllegalStateException("Expected 2 DeferredBlock fixes in findMotorAddon, got " + eqFixed);

        // 3) Fix long -> float -> +bonus -> long precision stall above 2^24
        MethodNode handle = findMethod(cn, "handleParticleMotorInteraction",
                "(L" + BPOS + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        int precFixed = 0;
        for (AbstractInsnNode insn = handle.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn.getOpcode() == L2F) {
                AbstractInsnNode a1 = nextReal(insn);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                if (a1 != null && a2 != null && a3 != null
                        && a2.getOpcode() == FADD && a3.getOpcode() == F2L) {
                    next = a3.getNext();
                    if (a1.getOpcode() == FCONST_1) {
                        handle.instructions.set(insn, new InsnNode(LCONST_1));
                        handle.instructions.set(a1, new InsnNode(LADD));
                        handle.instructions.remove(a2);
                        handle.instructions.remove(a3);
                        precFixed++;
                    } else if (a1.getOpcode() == FLOAD) {
                        handle.instructions.set(insn, new InsnNode(L2D));
                        handle.instructions.insert(a1, new InsnNode(F2D));
                        handle.instructions.set(a2, new InsnNode(DADD));
                        handle.instructions.set(a3, new InsnNode(D2L));
                        precFixed++;
                    }
                }
            }
            insn = next;
        }
        if (precFixed != 4) throw new IllegalStateException("Expected 4 velocity precision fixes in handleParticleMotorInteraction, got " + precFixed);
    }

    private static void patchMagFieldParticles(ClassNode cn) {
        MethodNode mn = findMethod(cn, "createMagneticFieldParticles", "(L" + SLEVEL + ";L" + BPOS + ";)V");
        LabelNode lCont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(ALOAD, 0));
        g.add(new MethodInsnNode(INVOKEVIRTUAL, SLEVEL, "getGameTime", "()J", false));
        g.add(new LdcInsnNode(3L));
        g.add(new InsnNode(LAND));
        g.add(new InsnNode(LCONST_0));
        g.add(new InsnNode(LCMP));
        g.add(new JumpInsnNode(IFEQ, lCont));
        g.add(new InsnNode(RETURN));
        g.add(lCont);
        g.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(g);
    }

    private static void patchOritechPipe(Map<String, byte[]> entries, Map<String, byte[]> out,
                                         String entry, String capHolder, String retInternal, boolean hasSource) {
        ClassNode cn = readClass(entries.get(entry));
        String retDesc = "L" + retInternal + ";";
        String genericOwner = "rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity";

        // 1) Instance helper oalgo$safeGetTarget(BlockCapabilityCache) -> clears cachedNetworkTargets on ISE
        MethodNode safeTarget = new MethodNode(ACC_PRIVATE, "oalgo$safeGetTarget",
                "(" + CAP_CACHE_DESC + ")Ljava/lang/Object;", null, null);
        {
            InsnList il = safeTarget.instructions;
            LabelNode lNonNull = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            il.add(lNonNull);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
            il.add(lTryEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, genericOwner, "cachedNetworkTargets", "Ljava/util/Set;"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            safeTarget.tryCatchBlocks.add(new TryCatchBlockNode(lNonNull, lTryEnd, lCatch, "java/lang/IllegalStateException"));
        }
        addMethodIfAbsent(cn, safeTarget);

        // Replace INVOKESTATIC oalgo$s50SafeCapGet with ALOAD 0; INVOKEVIRTUAL oalgo$safeGetTarget
        int calls = 0;
        for (MethodNode mn : cn.methods) {
            if ("oalgo$safeGetTarget".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESTATIC
                        && cn.name.equals(min.owner)
                        && "oalgo$s50SafeCapGet".equals(min.name)) {
                    // Insert ALOAD 0 before the arg push (`aload cacheVar`)
                    AbstractInsnNode argPush = prevReal(min);
                    if (argPush != null) {
                        mn.instructions.insertBefore(argPush, new VarInsnNode(ALOAD, 0));
                        min.setOpcode(INVOKEVIRTUAL);
                        min.name = "oalgo$safeGetTarget";
                        calls++;
                    }
                }
            }
        }
        if (calls == 0) throw new IllegalStateException("No oalgo$s50SafeCapGet call found in " + entry);

        // 2) Source-side BlockCapabilityCache[6] in Fluid & Item pipes
        if (hasSource) {
            cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$srcCaches", "[" + CAP_CACHE_DESC, null, null));
            MethodNode srcHelper = new MethodNode(ACC_PRIVATE, "oalgo$getSourceCap",
                    "(L" + LEVEL + ";L" + BPOS + ";L" + DIR + ";)" + retDesc, null, null);
            {
                InsnList il = srcHelper.instructions;
                LabelNode lServer = new LabelNode();
                LabelNode lArrOk = new LabelNode();
                LabelNode lCreate = new LabelNode();
                LabelNode lQuery = new LabelNode();
                LabelNode lTryEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();

                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new TypeInsnNode(INSTANCEOF, SLEVEL));
                il.add(new JumpInsnNode(IFNE, lServer));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));

                il.add(lServer);
                il.add(new FrameNode(F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$srcCaches", "[" + CAP_CACHE_DESC));
                il.add(new VarInsnNode(ASTORE, 4));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new JumpInsnNode(IFNONNULL, lArrOk));
                il.add(new IntInsnNode(BIPUSH, 6));
                il.add(new TypeInsnNode(ANEWARRAY, CAP_CACHE));
                il.add(new VarInsnNode(ASTORE, 4));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$srcCaches", "[" + CAP_CACHE_DESC));

                il.add(lArrOk);
                il.add(new FrameNode(F_APPEND, 1, new Object[]{"[" + CAP_CACHE_DESC}, 0, null));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "ordinal", "()I", false));
                il.add(new VarInsnNode(ISTORE, 5));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new InsnNode(AALOAD));
                il.add(new VarInsnNode(ASTORE, 6));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new JumpInsnNode(IFNULL, lCreate));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CAP_CACHE, "pos", "()" + BPOS_DESC, false));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(IFNE, lQuery));

                il.add(lCreate);
                il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, CAP_CACHE}, 0, null));
                il.add(new FieldInsnNode(GETSTATIC, capHolder, "BLOCK", BCAP_DESC));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new TypeInsnNode(CHECKCAST, SLEVEL));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new MethodInsnNode(INVOKESTATIC, CAP_CACHE, "create",
                        "(" + BCAP_DESC + SLEVEL_DESC + BPOS_DESC + "Ljava/lang/Object;)" + CAP_CACHE_DESC, false));
                il.add(new VarInsnNode(ASTORE, 6));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new InsnNode(AASTORE));

                il.add(lQuery);
                il.add(new FrameNode(F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(ALOAD, 6));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
                il.add(new TypeInsnNode(CHECKCAST, retInternal));
                il.add(lTryEnd);
                il.add(new InsnNode(ARETURN));

                il.add(lCatch);
                il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
                il.add(new InsnNode(POP));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(AASTORE));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));

                srcHelper.tryCatchBlocks.add(new TryCatchBlockNode(lQuery, lTryEnd, lCatch, "java/lang/IllegalStateException"));
            }
            addMethodIfAbsent(cn, srcHelper);

            // Replace raw level.getCapability(Capabilities.{Fluid,Item}.BLOCK, sourcePos, sourceState, null, accessDir)
            MethodNode tick = findMethod(cn, "tick",
                    "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";L" + genericOwner + ";)V");
            for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && LEVEL.equals(min.owner)
                        && "getCapability".equals(min.name)
                        && min.desc.startsWith("(" + BCAP_DESC + BPOS_DESC + BSTATE_DESC + BE_DESC + "Ljava/lang/Object;)")) {
                    // Stack before: [level, cap, pos, state, null, dir]
                    // Walk backwards to remove `state`, `null`, `cap` and prepend `this`
                    AbstractInsnNode dirPush = prevReal(min);
                    AbstractInsnNode nullPush = prevReal(dirPush);
                    AbstractInsnNode statePush = prevReal(nullPush);
                    AbstractInsnNode posPush = prevReal(statePush);
                    AbstractInsnNode capPush = prevReal(posPush);
                    AbstractInsnNode lvlPush = prevReal(capPush);
                    if (nullPush != null && nullPush.getOpcode() == ACONST_NULL
                            && capPush instanceof FieldInsnNode fi && capHolder.equals(fi.owner)) {
                        tick.instructions.insertBefore(lvlPush, new VarInsnNode(ALOAD, 0));
                        tick.instructions.remove(capPush);
                        tick.instructions.remove(statePush);
                        tick.instructions.remove(nullPush);
                        min.setOpcode(INVOKEVIRTUAL);
                        min.owner = cn.name;
                        min.name = "oalgo$getSourceCap";
                        min.desc = "(L" + LEVEL + ";L" + BPOS + ";L" + DIR + ";)" + retDesc;
                        min.itf = false;
                        break;
                    }
                }
            }
        }

        // 3) ItemPipeInterfaceEntity: per-dimension blockedUntil with expiry pruning
        if (entry.endsWith("ItemPipeInterfaceEntity.class")) {
            patchItemPipeBlockedUntil(cn);
        }

        addMarker(cn);
        out.put(entry, writeClass(cn));
    }

    private static void patchItemPipeBlockedUntil(ClassNode cn) {
        String mapType = "java/util/WeakHashMap";
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO$BLOCKED_DIM",
                "Ljava/util/WeakHashMap;", null, null));
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, mapType));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, mapType, "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$BLOCKED_DIM", "Ljava/util/WeakHashMap;"));
        prependClinit(cn, cl);

        MethodNode getMap = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$dimBlockedMap",
                "(L" + LEVEL + ";)Ljava/util/HashMap;", null, null);
        {
            InsnList il = getMap.instructions;
            LabelNode lHave = new LabelNode();
            LabelNode lNoPrune = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$BLOCKED_DIM", "Ljava/util/WeakHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mapType, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/HashMap"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lHave));
            il.add(new TypeInsnNode(NEW, "java/util/HashMap"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$BLOCKED_DIM", "Ljava/util/WeakHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, mapType, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(lHave);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/HashMap"}, 0, null));
            // Prune expired entries if size > 256
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "size", "()I", false));
            il.add(new IntInsnNode(SIPUSH, 256));
            il.add(new JumpInsnNode(IF_ICMPLE, lNoPrune));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
            il.add(new VarInsnNode(LSTORE, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "entrySet", "()Ljava/util/Set;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{LONG, "java/util/Iterator"}, 0, null));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lLoop));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_CHOP, 2, null, 0, null));
            il.add(lNoPrune);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        addMethodIfAbsent(cn, getMap);

        // Replace GETSTATIC ItemPipeInterfaceEntity.blockedUntil in non-<clinit> methods with ALOAD level; INVOKESTATIC oalgo$dimBlockedMap
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || "oalgo$dimBlockedMap".equals(mn.name)) continue;
            boolean hasLevelArg1 = mn.desc.startsWith("(L" + LEVEL + ";");
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == GETSTATIC
                        && cn.name.equals(fi.owner)
                        && "blockedUntil".equals(fi.name)) {
                    if (hasLevelArg1) {
                        mn.instructions.insertBefore(fi, new VarInsnNode(ALOAD, 1));
                    } else {
                        mn.instructions.insertBefore(fi, new VarInsnNode(ALOAD, 0));
                        mn.instructions.insertBefore(fi, new FieldInsnNode(GETFIELD, cn.name, "level", LEVEL_DESC));
                    }
                    mn.instructions.set(fi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$dimBlockedMap",
                            "(L" + LEVEL + ";)Ljava/util/HashMap;", false));
                }
                insn = next;
            }
        }
    }

    private static void patchOritechReactor(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$portCapCaches", "Ljava/util/HashMap;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$nextPortIdx", "I", null, null));

        MethodNode helper = new MethodNode(ACC_PRIVATE, "oalgo$getPortCap",
                "(Lrearth/oritech/util/Tuple;)L" + ENERGY_HANDLER + ";", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lSLevel = new LabelNode();
            LabelNode lMapOk = new LabelNode();
            LabelNode lHave = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "level", LEVEL_DESC));
            il.add(new TypeInsnNode(INSTANCEOF, SLEVEL));
            il.add(new JumpInsnNode(IFNE, lSLevel));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lSLevel);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$portCapCaches", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lMapOk));
            il.add(new TypeInsnNode(NEW, "java/util/HashMap"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$portCapCaches", "Ljava/util/HashMap;"));

            il.add(lMapOk);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/HashMap"}, 0, null));
            // Bound cache size (Tuple uses identity equals/hashCode) so rebuilt multiblocks cannot leak.
            LabelNode lSizeOk = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "size", "()I", false));
            il.add(new IntInsnNode(BIPUSH, 64));
            il.add(new JumpInsnNode(IF_ICMPLE, lSizeOk));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false));
            il.add(lSizeOk);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, CAP_CACHE));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHave));
            il.add(new FieldInsnNode(GETSTATIC, CAP_ENERGY, "BLOCK", BCAP_DESC));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "level", LEVEL_DESC));
            il.add(new TypeInsnNode(CHECKCAST, SLEVEL));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/util/Tuple", "getA", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BPOS));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/util/Tuple", "getB", "()Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, CAP_CACHE, "create",
                    "(" + BCAP_DESC + SLEVEL_DESC + BPOS_DESC + "Ljava/lang/Object;)" + CAP_CACHE_DESC, false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            il.add(lHave);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{CAP_CACHE}, 0, null));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, ENERGY_HANDLER));
            il.add(lTryEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            helper.tryCatchBlocks.add(new TryCatchBlockNode(lHave, lTryEnd, lCatch, "java/lang/IllegalStateException"));
        }
        addMethodIfAbsent(cn, helper);

        MethodNode outE = findMethod(cn, "outputEnergy", "()V");
        // 1) Replace Collections.shuffle(list) with Collections.rotate(list, nextPortIdx++)
        for (AbstractInsnNode insn = outE.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && "java/util/Collections".equals(min.owner)
                    && "shuffle".equals(min.name)
                    && "(Ljava/util/List;)V".equals(min.desc)) {
                InsnList rot = new InsnList();
                rot.add(new VarInsnNode(ALOAD, 0));
                rot.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$nextPortIdx", "I"));
                rot.add(new InsnNode(DUP));
                rot.add(new InsnNode(ICONST_1));
                rot.add(new InsnNode(IADD));
                rot.add(new VarInsnNode(ALOAD, 0));
                rot.add(new InsnNode(SWAP));
                rot.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$nextPortIdx", "I"));
                rot.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "rotate", "(Ljava/util/List;I)V", false));
                outE.instructions.insertBefore(min, rot);
                outE.instructions.remove(min);
                break;
            }
        }
        // 2) Replace raw level.getCapability(Energy.BLOCK, tuple.getA(), tuple.getB()) with oalgo$getPortCap(tuple)
        for (AbstractInsnNode insn = outE.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && LEVEL.equals(min.owner)
                    && "getCapability".equals(min.name)
                    && ("(" + BCAP_DESC + BPOS_DESC + "Ljava/lang/Object;)Ljava/lang/Object;").equals(min.desc)) {
                // Find the preceding ALOAD 0 starting `this.level`
                AbstractInsnNode cur = prevReal(min);
                int steps = 0;
                while (cur != null && steps < 12) {
                    if (cur instanceof FieldInsnNode fi && "level".equals(fi.name)) {
                        AbstractInsnNode a0 = prevReal(cur);
                        // Remove everything from a0 up to min inclusive, replace with ALOAD 0; ALOAD 4; INVOKEVIRTUAL oalgo$getPortCap
                        AbstractInsnNode p = a0;
                        while (p != min) {
                            AbstractInsnNode nx = p.getNext();
                            outE.instructions.remove(p);
                            p = nx;
                        }
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(ALOAD, 0));
                        call.add(new VarInsnNode(ALOAD, 4));
                        call.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$getPortCap",
                                "(Lrearth/oritech/util/Tuple;)L" + ENERGY_HANDLER + ";", false));
                        outE.instructions.insertBefore(min, call);
                        outE.instructions.remove(min);
                        break;
                    }
                    cur = prevReal(cur);
                    steps++;
                }
                break;
            }
        }
    }

    private static void patchDronePortMixin(ClassNode cn) {
        // 1) validateCrossDimensionalAddonState: guard level.isLoaded(addonPos)
        MethodNode val = findMethod(cn, "validateCrossDimensionalAddonState", "()V");
        for (AbstractInsnNode insn = val.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && LEVEL.equals(min.owner)
                    && "getBlockState".equals(min.name)) {
                // Preceding: aload 1; invokevirtual getLevel; aload 4
                AbstractInsnNode a4 = prevReal(min);
                AbstractInsnNode getLvl = prevReal(a4);
                AbstractInsnNode a1 = prevReal(getLvl);
                if (a4 instanceof VarInsnNode v4 && v4.var == 4 && a1 instanceof VarInsnNode v1 && v1.var == 1) {
                    // Find target label of the preceding `ifnull 77`
                    AbstractInsnNode ifn = prevReal(a1);
                    if (ifn instanceof JumpInsnNode jn && jn.getOpcode() == IFNULL) {
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, 1));
                        g.add(new MethodInsnNode(INVOKEVIRTUAL, "rearth/oritech/block/entity/interaction/DronePortEntity", "getLevel", "()" + LEVEL_DESC, false));
                        g.add(new VarInsnNode(ALOAD, 4));
                        g.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BPOS_DESC + ")Z", false));
                        g.add(new JumpInsnNode(IFEQ, jn.label));
                        val.instructions.insertBefore(a1, g);
                    }
                }
                break;
            }
        }
        // 2) setCrossDimensionalTarget: guard targetLevel.isLoaded(pos) right after targetLevel null check
        MethodNode setT = findMethod(cn, "setCrossDimensionalTarget",
                "(" + BPOS_DESC + "Lnet/minecraft/resources/ResourceKey;)Z");
        for (AbstractInsnNode insn = setT.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && LEVEL.equals(min.owner)
                    && "getBlockState".equals(min.name)) {
                AbstractInsnNode a1 = prevReal(min);
                AbstractInsnNode a5 = prevReal(a1);
                if (a5 instanceof VarInsnNode v5 && v5.var == 5) {
                    LabelNode lLoaded = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(ALOAD, 5));
                    g.add(new VarInsnNode(ALOAD, 1));
                    g.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BPOS_DESC + ")Z", false));
                    g.add(new JumpInsnNode(IFNE, lLoaded));
                    g.add(new VarInsnNode(ALOAD, 0));
                    g.add(new LdcInsnNode("message.oritechthings.drone.dimension_unavailable"));
                    g.add(new FieldInsnNode(PUTFIELD, cn.name, "statusMessage", "Ljava/lang/String;"));
                    g.add(new InsnNode(ICONST_0));
                    g.add(new InsnNode(IRETURN));
                    g.add(lLoaded);
                    g.add(new FrameNode(F_SAME, 0, null, 0, null));
                    setT.instructions.insertBefore(a5, g);
                }
                break;
            }
        }
    }

    private static void patchAcceleratorParticleLogic(ClassNode cn) {
        // Replace Stream chains in resetCachedGate & resetNearbyCache with direct Iterator.remove() loops
        MethodNode rcg = findMethod(cn, "resetCachedGate", "(" + BPOS_DESC + ")V");
        {
            rcg.instructions.clear();
            rcg.localVariables.clear();
            InsnList il = rcg.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "cachedGates", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(lLoop);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$resetCachedGate$0",
                    "(" + BPOS_DESC + "Ljava/util/Map$Entry;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "cachedGateStates", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
        }

        MethodNode rnc = findMethod(cn, "resetNearbyCache", "(" + BPOS_DESC + ")V");
        {
            rnc.instructions.clear();
            rnc.localVariables.clear();
            InsnList il = rnc.instructions;
            // Loop 1: cachedGates.keySet()
            LabelNode l1 = new LabelNode();
            LabelNode d1 = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "cachedGates", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(l1);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, d1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "rearth/oritech/block/entity/accelerator/AcceleratorParticleLogic$CompPair"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$resetNearbyCache$0",
                    "(" + BPOS_DESC + "Lrearth/oritech/block/entity/accelerator/AcceleratorParticleLogic$CompPair;)Z", false));
            il.add(new JumpInsnNode(IFEQ, l1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, l1));
            il.add(d1);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            // Loop 2: cachedGateStates.keySet()
            LabelNode l2 = new LabelNode();
            LabelNode d2 = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "cachedGateStates", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(l2);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, d2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, BPOS));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$resetNearbyCache$1",
                    "(" + BPOS_DESC + BPOS_DESC + ")Z", false));
            il.add(new JumpInsnNode(IFEQ, l2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, l2));
            il.add(d2);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(RETURN));
        }
    }

    // ==================== 2. POWAH ====================

    private static void patchPowah(Map<String, byte[]> entries, Map<String, byte[]> out, Set<String> removals) {
        // PW-1 & PW-5: PowahBaseEnergyStorageBlockEntity
        {
            String entry = "owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            patchPowahCapCacheRecovery(cn, "extractFromSides", "oalgo$srvhh04SafeCapGet");
            // Remove unconditional this.sync() in onFirstTick
            MethodNode oft = findMethod(cn, "onFirstTick", "(L" + LEVEL + ";)V");
            for (AbstractInsnNode insn = oft.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min && cn.name.equals(min.owner)
                        && "sync".equals(min.name) && "()V".equals(min.desc)) {
                    AbstractInsnNode a0 = prevReal(min);
                    if (a0 instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0) {
                        oft.instructions.remove(a0);
                        oft.instructions.remove(min);
                        break;
                    }
                }
            }
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-1: CableBlockEntity
        {
            String entry = "owmii/powah/block/cable/CableBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            patchPowahCapCacheRecovery(cn, "oalgo$s50ReceiveSide", "oalgo$srvhh04SafeCapGet");
            patchPowahCapCacheRecovery(cn, "receive", "oalgo$srvhh04SafeCapGet");
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-2: ReactorBlockEntity
        {
            String entry = "owmii/powah/block/reactor/ReactorBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            patchPowahReactor(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-3: EnergizingRodBlockEntity
        {
            String entry = "owmii/powah/block/energizing/EnergizingRodBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            // getOrbTile: replace IF_ACMPEQ against BlockPos.ZERO with !BlockPos.ZERO.equals(orbPos)
            MethodNode got = findMethod(cn, "getOrbTile", "()Lowmii/powah/block/energizing/EnergizingOrbBlockEntity;");
            for (AbstractInsnNode insn = got.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof JumpInsnNode jn && jn.getOpcode() == IF_ACMPEQ) {
                    got.instructions.insertBefore(jn, new MethodInsnNode(
                            INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
                    jn.setOpcode(IFNE);
                    break;
                }
            }
            // postTick: skip orb.fillEnergy(fill) when fill <= 0L
            MethodNode pt = findMethod(cn, "postTick", "(L" + LEVEL + ";)I");
            for (AbstractInsnNode insn = pt.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && "owmii/powah/block/energizing/EnergizingOrbBlockEntity".equals(min.owner)
                        && "fillEnergy".equals(min.name)) {
                    // Find `aload 0; invokevirtual getEnergy; aload 3; lload 4; invokevirtual fillEnergy; invokevirtual consume; pop2; iconst_1; istore 2`
                    AbstractInsnNode ll4 = prevReal(min);
                    AbstractInsnNode al3 = prevReal(ll4);
                    AbstractInsnNode ge = prevReal(al3);
                    AbstractInsnNode a0 = prevReal(ge);
                    AbstractInsnNode consume = nextReal(min);
                    AbstractInsnNode pop2 = nextReal(consume);
                    AbstractInsnNode ic1 = nextReal(pop2);
                    AbstractInsnNode is2 = nextReal(ic1);
                    if (ll4 instanceof VarInsnNode vl && vl.getOpcode() == LLOAD && a0 instanceof VarInsnNode va && va.var == 0) {
                        LabelNode lSkip = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(LLOAD, vl.var));
                        g.add(new InsnNode(LCONST_0));
                        g.add(new InsnNode(LCMP));
                        g.add(new JumpInsnNode(IFLE, lSkip));
                        pt.instructions.insertBefore(a0, g);
                        pt.instructions.insert(is2, lSkip);
                        pt.instructions.insert(lSkip, new FrameNode(F_SAME, 0, null, 0, null));
                    }
                    break;
                }
            }
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-3: EnergizingOrbBlockEntity
        {
            String entry = "owmii/powah/block/energizing/EnergizingOrbBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            // fillEnergy: guard this.sync(5) with if (filled > 0L)
            MethodNode fe = findMethod(cn, "fillEnergy", "(J)J");
            for (AbstractInsnNode insn = fe.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min && "sync".equals(min.name) && "(I)V".equals(min.desc)) {
                    AbstractInsnNode ic5 = prevReal(min);
                    AbstractInsnNode a0 = prevReal(ic5);
                    if (a0 instanceof VarInsnNode va && va.var == 0) {
                        LabelNode lSkip = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(LLOAD, 3));
                        g.add(new InsnNode(LCONST_0));
                        g.add(new InsnNode(LCMP));
                        g.add(new JumpInsnNode(IFLE, lSkip));
                        fe.instructions.insertBefore(a0, g);
                        fe.instructions.insert(min, lSkip);
                        fe.instructions.insert(lSkip, new FrameNode(F_SAME, 0, null, 0, null));
                    }
                    break;
                }
            }
            // preRemoveSideEffects: merge double (2r+1)^3 cube scan into a single pass
            rebuildOrbPreRemove(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-4: PlayerTransmitterBlockEntity
        {
            String entry = "owmii/powah/block/transmitter/PlayerTransmitterBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            MethodNode pt = findMethod(cn, "postTick", "(L" + LEVEL + ";)I");
            LabelNode lHasE = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(ALOAD, 0));
            g.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getEnergy", "()Lowmii/powah/lib/logistics/energy/Energy;", false));
            g.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/lib/logistics/energy/Energy", "getStored", "()J", false));
            g.add(new InsnNode(LCONST_0));
            g.add(new InsnNode(LCMP));
            g.add(new JumpInsnNode(IFGT, lHasE));
            g.add(new InsnNode(ICONST_M1));
            g.add(new InsnNode(IRETURN));
            g.add(lHasE);
            g.add(new FrameNode(F_SAME, 0, null, 0, null));
            pt.instructions.insert(g);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-7: PowahBaseBlockEntity#readSync
        {
            String entry = "owmii/powah/lib/block/PowahBaseBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO$REDSTONE",
                    "[Lowmii/powah/lib/logistics/Redstone;", null, null));
            InsnList cl = new InsnList();
            cl.add(new MethodInsnNode(INVOKESTATIC, "owmii/powah/lib/logistics/Redstone", "values",
                    "()[Lowmii/powah/lib/logistics/Redstone;", false));
            cl.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$REDSTONE", "[Lowmii/powah/lib/logistics/Redstone;"));
            prependClinit(cn, cl);
            MethodNode rs = findMethod(cn, "readSync", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
            for (AbstractInsnNode insn = rs.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min
                        && "owmii/powah/lib/logistics/Redstone".equals(min.owner)
                        && "values".equals(min.name)) {
                    rs.instructions.set(min, new FieldInsnNode(GETSTATIC, cn.name, "OALGO$REDSTONE",
                            "[Lowmii/powah/lib/logistics/Redstone;"));
                } else if (insn.getOpcode() == AALOAD) {
                    AbstractInsnNode prev = prevReal(insn);
                    if (prev instanceof MethodInsnNode m2 && "getIntOr".equals(m2.name)) {
                        InsnList clamp = new InsnList();
                        clamp.add(new InsnNode(ICONST_0));
                        clamp.add(new InsnNode(SWAP));
                        clamp.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                        clamp.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$REDSTONE",
                                "[Lowmii/powah/lib/logistics/Redstone;"));
                        clamp.add(new InsnNode(ARRAYLENGTH));
                        clamp.add(new InsnNode(ICONST_1));
                        clamp.add(new InsnNode(ISUB));
                        clamp.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                        rs.instructions.insertBefore(insn, clamp);
                        break;
                    }
                }
                insn = next;
            }
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PW-6: Remove confirmed 0-ref legacy book images + lollipop sym.png
        for (String name : entries.keySet()) {
            if (name.startsWith("assets/powah/textures/gui/book/images/") && name.endsWith(".png")) {
                removals.add(name);
            } else if ("assets/lollipop/textures/misc/magic/sym.png".equals(name)) {
                removals.add(name);
            }
        }
    }

    private static void patchPowahCapCacheRecovery(ClassNode cn, String methodName, String oldHelper) {
        MethodNode helper = new MethodNode(ACC_PRIVATE, "oalgo$safeGetSideCap", "(I)Ljava/lang/Object;", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode lNonNull = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "capabilityCaches", "[" + CAP_CACHE_DESC));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            il.add(lNonNull);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{CAP_CACHE}, 0, null));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
            il.add(lTryEnd);
            il.add(new InsnNode(ARETURN));
            il.add(lCatch);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "capabilityCaches", "[" + CAP_CACHE_DESC));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
            helper.tryCatchBlocks.add(new TryCatchBlockNode(lNonNull, lTryEnd, lCatch, "java/lang/IllegalStateException"));
        }
        addMethodIfAbsent(cn, helper);

        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals(methodName)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == INVOKESTATIC
                        && cn.name.equals(min.owner)
                        && oldHelper.equals(min.name)) {
                    AbstractInsnNode prev = prevReal(min);
                    if (prev != null && prev.getOpcode() == AALOAD) {
                        // Replace `aload 0; getfield capabilityCaches; <idx>; aaload; invokestatic oldHelper`
                        // with    `aload 0; <idx>; invokevirtual oalgo$safeGetSideCap(I)`
                        AbstractInsnNode cur = prevReal(prev);
                        // Walk backwards to getfield capabilityCaches
                        while (cur != null && !(cur instanceof FieldInsnNode fi && "capabilityCaches".equals(fi.name))) {
                            cur = prevReal(cur);
                        }
                        if (cur != null) {
                            mn.instructions.remove(cur);
                            mn.instructions.remove(prev);
                            min.setOpcode(INVOKEVIRTUAL);
                            min.name = "oalgo$safeGetSideCap";
                            min.desc = "(I)Ljava/lang/Object;";
                        }
                    } else if (prev instanceof VarInsnNode vl && vl.getOpcode() == ALOAD) {
                        // oalgo$s50ReceiveSide: `aload 8; invokestatic oldHelper` where iload 7 is the index
                        mn.instructions.insertBefore(vl, new VarInsnNode(ALOAD, 0));
                        mn.instructions.set(vl, new VarInsnNode(ILOAD, 7));
                        min.setOpcode(INVOKEVIRTUAL);
                        min.name = "oalgo$safeGetSideCap";
                        min.desc = "(I)Ljava/lang/Object;";
                    }
                }
            }
        }
    }

    private static void patchPowahReactor(ClassNode cn) {
        // 1) Add 6-side BlockCapabilityCache for push loop (replaces raw EnergyUtil.pushEnergy)
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$outCaches", "[" + CAP_CACHE_DESC, null, null));
        MethodNode pushH = new MethodNode(ACC_PRIVATE, "oalgo$pushEnergyCached",
                "(L" + LEVEL + ";L" + BPOS + ";L" + DIR + ";J" + TX_CTX_DESC + ")J", null, null);
        {
            InsnList il = pushH.instructions;
            LabelNode lOk = new LabelNode();
            LabelNode lArrOk = new LabelNode();
            LabelNode lCreate = new LabelNode();
            LabelNode lQuery = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lNullRet = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, SLEVEL));
            il.add(new JumpInsnNode(IFEQ, lNullRet));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lOk));
            il.add(lNullRet);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LRETURN));

            il.add(lOk);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$outCaches", "[" + CAP_CACHE_DESC));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNONNULL, lArrOk));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new TypeInsnNode(ANEWARRAY, CAP_CACHE));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$outCaches", "[" + CAP_CACHE_DESC));

            il.add(lArrOk);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{"[" + CAP_CACHE_DESC}, 0, null));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "ordinal", "()I", false));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNONNULL, lQuery));

            il.add(lCreate);
            il.add(new FieldInsnNode(GETSTATIC, CAP_ENERGY, "BLOCK", BCAP_DESC));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, SLEVEL));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, CAP_CACHE, "create",
                    "(" + BCAP_DESC + SLEVEL_DESC + BPOS_DESC + "Ljava/lang/Object;)" + CAP_CACHE_DESC, false));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(AASTORE));

            il.add(lQuery);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{INTEGER, CAP_CACHE}, 0, null));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, ENERGY_HANDLER));
            il.add(lTryEnd);
            il.add(new VarInsnNode(ASTORE, 10));
            LabelNode lHaveCap = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNONNULL, lHaveCap));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LRETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(AASTORE));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LRETURN));

            il.add(lHaveCap);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{ENERGY_HANDLER}, 0, null));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ENERGY_HANDLER, "insert", "(I" + TX_CTX_DESC + ")I", true));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LRETURN));
            pushH.tryCatchBlocks.add(new TryCatchBlockNode(lQuery, lTryEnd, lCatch, "java/lang/IllegalStateException"));
        }
        addMethodIfAbsent(cn, pushH);

        // 2) postTick: guard chargeItems(1) & push Transaction loop on stored > 0L; replace EnergyUtil.pushEnergy
        MethodNode pt = findMethod(cn, "postTick", "(L" + LEVEL + ";)I");
        pt.localVariables.clear();
        for (AbstractInsnNode insn = pt.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && "chargeItems".equals(min.name) && "(I)J".equals(min.desc)) {
                AbstractInsnNode ic1 = prevReal(min);
                AbstractInsnNode a0 = prevReal(ic1);
                AbstractInsnNode ls2 = nextReal(min);
                LabelNode lZero = new LabelNode();
                LabelNode lAfter = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getEnergy", "()Lowmii/powah/lib/logistics/energy/Energy;", false));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/lib/logistics/energy/Energy", "getStored", "()J", false));
                g.add(new InsnNode(LCONST_0));
                g.add(new InsnNode(LCMP));
                g.add(new JumpInsnNode(IFLE, lZero));
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new FieldInsnNode(GETFIELD, cn.name, "inv", "Lowmii/powah/lib/logistics/inventory/Inventory;"));
                g.add(new InsnNode(ICONST_0));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/lib/logistics/inventory/Inventory", "getStackInSlot", "(I)" + ISTACK_DESC, false));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, ISTACK, "isEmpty", "()Z", false));
                g.add(new JumpInsnNode(IFNE, lZero));
                pt.instructions.insertBefore(a0, g);
                InsnList tail = new InsnList();
                tail.add(new JumpInsnNode(GOTO, lAfter));
                tail.add(lZero);
                tail.add(new FrameNode(F_SAME, 0, null, 0, null));
                tail.add(new InsnNode(LCONST_0));
                tail.add(new VarInsnNode(LSTORE, 2));
                tail.add(lAfter);
                tail.add(new FrameNode(F_APPEND, 1, new Object[]{LONG}, 0, null));
                pt.instructions.insert(ls2, tail);
                // Trim duplicate leading LONG from the next original F_APPEND frame (now shifted after lAfter).
                for (AbstractInsnNode q = lAfter.getNext(); q != null; q = q.getNext()) {
                    if (q instanceof FrameNode fn && fn.type == F_APPEND
                            && fn.local != null && fn.local.size() >= 2 && LONG.equals(fn.local.get(0))) {
                        List<Object> rest = new ArrayList<>(fn.local.subList(1, fn.local.size()));
                        pt.instructions.set(fn, new FrameNode(F_APPEND, rest.size(), rest.toArray(), 0, null));
                        break;
                    }
                }
                break;
            }
        }
        // Replace EnergyUtil.pushEnergy call with oalgo$pushEnergyCached
        for (AbstractInsnNode insn = pt.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && "owmii/powah/util/EnergyUtil".equals(min.owner)
                    && "pushEnergy".equals(min.name)) {
                // Find preceding aload 1 pushing `world`
                AbstractInsnNode cur = prevReal(min);
                int c = 0;
                while (cur != null && c < 10) {
                    if (cur instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 1) {
                        pt.instructions.insertBefore(cur, new VarInsnNode(ALOAD, 0));
                        min.setOpcode(INVOKEVIRTUAL);
                        min.owner = cn.name;
                        min.name = "oalgo$pushEnergyCached";
                        min.desc = "(L" + LEVEL + ";L" + BPOS + ";L" + DIR + ";J" + TX_CTX_DESC + ")J";
                        break;
                    }
                    cur = prevReal(cur);
                    c++;
                }
                break;
            }
        }
        // Wrap Transaction.open..end in `if (getEnergy().getStored() > 0L)`
        for (AbstractInsnNode insn = pt.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && "checkGenMode".equals(min.name) && "()V".equals(min.desc)) {
                AbstractInsnNode afterCheck = insn;
                // Find the target of `this.running == flag2` right after the tx try/catch block
                AbstractInsnNode endTx = null;
                for (AbstractInsnNode p = afterCheck; p != null; p = p.getNext()) {
                    if (p instanceof FieldInsnNode fi && "running".equals(fi.name)) {
                        endTx = prevReal(fi); // aload 0
                        break;
                    }
                }
                if (endTx != null) {
                    // Reuse existing LabelNode/FrameNode directly before endTx when present to avoid duplicate frames.
                    LabelNode lSkipTx = null;
                    boolean hasFrame = false;
                    for (AbstractInsnNode q = endTx.getPrevious(); q != null && (q instanceof LabelNode || q instanceof LineNumberNode || q instanceof FrameNode); q = q.getPrevious()) {
                        if (q instanceof LabelNode ln && lSkipTx == null) lSkipTx = ln;
                        if (q instanceof FrameNode) hasFrame = true;
                    }
                    if (lSkipTx == null) lSkipTx = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(ALOAD, 0));
                    g.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getEnergy", "()Lowmii/powah/lib/logistics/energy/Energy;", false));
                    g.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/lib/logistics/energy/Energy", "getStored", "()J", false));
                    g.add(new InsnNode(LCONST_0));
                    g.add(new InsnNode(LCMP));
                    g.add(new JumpInsnNode(IFLE, lSkipTx));
                    pt.instructions.insert(afterCheck, g);
                    if (!hasFrame) {
                        pt.instructions.insertBefore(endTx, lSkipTx);
                        pt.instructions.insertBefore(endTx, new FrameNode(F_FULL, 5,
                                new Object[]{cn.name, LEVEL, LONG, INTEGER, INTEGER}, 0, new Object[]{}));
                    }
                }
                break;
            }
        }

        // 3) processTemperature: guard sync(5) with `if (flag || (isContainerOpen && ticks % 5 == 0))`
        MethodNode ptemp = findMethod(cn, "processTemperature", "(L" + LEVEL + ";Z)Z");
        for (AbstractInsnNode insn = ptemp.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && "sync".equals(min.name) && "(I)V".equals(min.desc)) {
                AbstractInsnNode ic5 = prevReal(min);
                AbstractInsnNode a0 = prevReal(ic5);
                if (a0 instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0) {
                    LabelNode lDoSync = new LabelNode();
                    LabelNode lSkipSync = null;
                    FrameNode existingAfterFrame = null;
                    for (AbstractInsnNode q = min.getNext(); q != null && (q instanceof LabelNode || q instanceof LineNumberNode || q instanceof FrameNode); q = q.getNext()) {
                        if (q instanceof LabelNode ln && lSkipSync == null) lSkipSync = ln;
                        if (q instanceof FrameNode fn && existingAfterFrame == null) existingAfterFrame = fn;
                    }
                    if (lSkipSync == null) lSkipSync = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(ILOAD, 3)); // flag
                    g.add(new JumpInsnNode(IFNE, lDoSync));
                    g.add(new VarInsnNode(ALOAD, 0));
                    g.add(new FieldInsnNode(GETFIELD, cn.name, "isContainerOpen", "Z"));
                    g.add(new JumpInsnNode(IFEQ, lSkipSync));
                    g.add(new VarInsnNode(ALOAD, 0));
                    g.add(new FieldInsnNode(GETFIELD, cn.name, "ticks", "I"));
                    g.add(new InsnNode(ICONST_5));
                    g.add(new InsnNode(IREM));
                    g.add(new JumpInsnNode(IFNE, lSkipSync));
                    g.add(lDoSync);
                    g.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, LEVEL, INTEGER, INTEGER, DOUBLE}, 0, new Object[]{}));
                    ptemp.instructions.insertBefore(a0, g);
                    if (existingAfterFrame == null) {
                        ptemp.instructions.insert(min, lSkipSync);
                        ptemp.instructions.insert(lSkipSync, new FrameNode(F_FULL, 5, new Object[]{cn.name, LEVEL, INTEGER, INTEGER, DOUBLE}, 0, new Object[]{}));
                    } else {
                        ptemp.instructions.set(existingAfterFrame, new FrameNode(F_FULL, 5, new Object[]{cn.name, LEVEL, INTEGER, INTEGER, DOUBLE}, 0, new Object[]{}));
                    }
                }
                break;
            }
        }
    }

    private static void rebuildOrbPreRemove(ClassNode cn) {
        MethodNode mn = findMethod(cn, "preRemoveSideEffects", "(" + BPOS_DESC + BSTATE_DESC + ")V");
        mn.instructions.clear();
        mn.localVariables.clear();
        mn.tryCatchBlocks.clear();
        InsnList il = mn.instructions;
        LabelNode lEnd = new LabelNode();
        LabelNode lX = new LabelNode();
        LabelNode lY = new LabelNode();
        LabelNode lYEnd = new LabelNode();
        LabelNode lZ = new LabelNode();
        LabelNode lZEnd = new LabelNode();
        LabelNode lCheck = new LabelNode();
        LabelNode lNextZ = new LabelNode();
        LabelNode lChkOrb = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, "owmii/powah/lib/block/PowahBaseTickingBlockEntity",
                "preRemoveSideEffects", "(" + BPOS_DESC + BSTATE_DESC + ")V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLevel", "()" + LEVEL_DESC, false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lEnd));

        il.add(new MethodInsnNode(INVOKESTATIC, "owmii/powah/Powah", "config", "()Lowmii/powah/config/v2/PowahConfig;", false));
        il.add(new FieldInsnNode(GETFIELD, "owmii/powah/config/v2/PowahConfig", "general", "Lowmii/powah/config/v2/PowahConfig$General;"));
        il.add(new FieldInsnNode(GETFIELD, "owmii/powah/config/v2/PowahConfig$General", "energizing_range", "I"));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "getX", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "getY", "()I", false));
        il.add(new VarInsnNode(ISTORE, 6));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "getZ", "()I", false));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(new TypeInsnNode(NEW, BPOS + "$MutableBlockPos"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, BPOS + "$MutableBlockPos", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 8));

        // Single (2r+1)^3 pass
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(lX);
        il.add(new FrameNode(F_FULL, 10, new Object[]{cn.name, BPOS, BSTATE, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, BPOS + "$MutableBlockPos", INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lEnd));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(lY);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lYEnd));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(lZ);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IF_ICMPGT, lZEnd));

        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new JumpInsnNode(IFNE, lCheck));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IFNE, lCheck));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IFEQ, lNextZ));

        il.add(lCheck);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS + "$MutableBlockPos", "set", "(III)L" + BPOS + "$MutableBlockPos;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BPOS_DESC + ")Z", false));
        il.add(new JumpInsnNode(IFEQ, lNextZ));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(" + BPOS_DESC + ")" + BE_DESC, false));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new TypeInsnNode(INSTANCEOF, "owmii/powah/block/energizing/EnergizingRodBlockEntity"));
        il.add(new JumpInsnNode(IFEQ, lChkOrb));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new TypeInsnNode(CHECKCAST, "owmii/powah/block/energizing/EnergizingRodBlockEntity"));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/block/energizing/EnergizingRodBlockEntity", "getOrbPos", "()" + BPOS_DESC, false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNextZ));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new FieldInsnNode(GETSTATIC, BPOS, "ZERO", BPOS_DESC));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/block/energizing/EnergizingRodBlockEntity", "setOrbPos", "(" + BPOS_DESC + ")V", false));
        il.add(new JumpInsnNode(GOTO, lNextZ));

        il.add(lChkOrb);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{BE}, 0, null));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new TypeInsnNode(INSTANCEOF, cn.name));
        il.add(new JumpInsnNode(IFEQ, lNextZ));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(" + BPOS_DESC + ")" + BSTATE_DESC, false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BSTATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(new VarInsnNode(ASTORE, 14));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new TypeInsnNode(INSTANCEOF, "owmii/powah/block/energizing/EnergizingOrbBlock"));
        il.add(new JumpInsnNode(IFEQ, lNextZ));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new TypeInsnNode(CHECKCAST, "owmii/powah/block/energizing/EnergizingOrbBlock"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS + "$MutableBlockPos", "immutable", "()" + BPOS_DESC, false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "owmii/powah/block/energizing/EnergizingOrbBlock", "search", "(" + LEVEL_DESC + BPOS_DESC + ")V", false));

        il.add(lNextZ);
        il.add(new FrameNode(F_FULL, 12, new Object[]{cn.name, BPOS, BSTATE, LEVEL, INTEGER, INTEGER, INTEGER, INTEGER, BPOS + "$MutableBlockPos", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(GOTO, lZ));
        il.add(lZEnd);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(GOTO, lY));
        il.add(lYEnd);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lX));
        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cn.name, BPOS, BSTATE, LEVEL}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
    }

    // ==================== 3. FLUX NETWORKS ====================

    private static void patchFlux(Map<String, byte[]> entries, Map<String, byte[]> out) {
        // FN-1a: FluxControllerHandler
        {
            String entry = "sonar/fluxnetworks/common/device/FluxControllerHandler.class";
            ClassNode cn = readClass(entries.get(entry));
            patchFluxController(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // FN-1b: EnergyUtils public helpers + OalgoWirelessAccess fast-path
        {
            String entry = "sonar/fluxnetworks/common/util/EnergyUtils.class";
            ClassNode cn = readClass(entries.get(entry));
            patchFluxEnergyUtils(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        {
            String entry = "sonar/fluxnetworks/common/device/OalgoWirelessAccess.class";
            ClassNode cn = readClass(entries.get(entry));
            patchOalgoWirelessAccess(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // FN-2: TileFluxDevice
        {
            String entry = "sonar/fluxnetworks/common/device/TileFluxDevice.class";
            ClassNode cn = readClass(entries.get(entry));
            patchTileFluxDevice(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // FN-3: ServerFluxNetwork O(1) companion sets
        {
            String entry = "sonar/fluxnetworks/common/connection/ServerFluxNetwork.class";
            ClassNode cn = readClass(entries.get(entry));
            patchServerFluxNetwork(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
    }

    private static void patchFluxController(ClassNode cn) {
        // 1) Replace dead ArrayList/WirelessHandler/List.of/subList/CuriosIntegration construction in updatePlayers()
        //    Keep exact eligibility checks, put Collections.emptyList() as map value.
        MethodNode up = findMethod(cn, "updatePlayers", "()V");
        AbstractInsnNode startDead = null;
        AbstractInsnNode endDead = null;
        for (AbstractInsnNode insn = up.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (startDead == null && insn instanceof MethodInsnNode min
                    && "net/minecraft/server/level/ServerPlayer".equals(min.owner)
                    && "getInventory".equals(min.name)) {
                startDead = prevReal(min); // aload 4
            } else if (insn instanceof MethodInsnNode min
                    && "java/util/Map".equals(min.owner)
                    && "put".equals(min.name)) {
                endDead = nextReal(min); // pop
                break;
            }
        }
        if (startDead != null && endDead != null) {
            AbstractInsnNode p = startDead;
            while (p != endDead) {
                AbstractInsnNode nx = p.getNext();
                up.instructions.remove(p);
                p = nx;
            }
            InsnList put = new InsnList();
            put.add(new VarInsnNode(ALOAD, 0));
            put.add(new FieldInsnNode(GETFIELD, cn.name, "mPlayers", "Ljava/util/Map;"));
            put.add(new VarInsnNode(ALOAD, 4));
            put.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            put.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            up.instructions.insertBefore(endDead, put);
        } else {
            throw new IllegalStateException("Could not locate dead allocation span in FluxControllerHandler#updatePlayers");
        }

        // 2) chargeAllItems: skip & remove disconnected/dead ServerPlayer references immediately
        MethodNode ca = findMethod(cn, "chargeAllItems", "(JZ)J");
        ca.instructions.clear();
        ca.localVariables.clear();
        {
            InsnList il = ca.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lRemove = new LabelNode();
            LabelNode lCharge = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(LSTORE, 4)); // remaining
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mPlayers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(lLoop);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{LONG, "java/util/Iterator"}, 0, null));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lRemove));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "hasDisconnected", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRemove));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "isAlive", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCharge));
            il.add(lRemove);
            il.add(new FrameNode(F_APPEND, 1, new Object[]{"net/minecraft/server/level/ServerPlayer"}, 0, null));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lCharge);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mDevice", "Lsonar/fluxnetworks/common/device/TileFluxController;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "sonar/fluxnetworks/common/device/TileFluxController", "getNetworkID", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "sonar/fluxnetworks/common/device/OalgoWirelessAccess",
                    "chargePlayer", "(Lnet/minecraft/server/level/ServerPlayer;JZI)J", false));
            il.add(new VarInsnNode(LSTORE, 4));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lLoop));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LRETURN));
            il.add(lDone);
            il.add(new FrameNode(F_CHOP, 1, null, 0, null));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LSUB));
            il.add(new InsnNode(LRETURN));
        }
    }

    private static void patchFluxEnergyUtils(ClassNode cn) {
        MethodNode bl = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$isItemBlacklisted", "(" + ITEM_DESC + ")Z", null, null);
        {
            InsnList il = bl.instructions;
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "ITEM_BLACKLIST", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(IRETURN));
        }
        addMethodIfAbsent(cn, bl);

        MethodNode onlyFe = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$isOnlyForgeItemConnector", "()Z", null, null);
        {
            InsnList il = onlyFe.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "ITEM_ENERGY_CONNECTORS", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPNE, lFalse));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "ITEM_ENERGY_CONNECTORS", "Ljava/util/List;"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new FieldInsnNode(GETSTATIC, "sonar/fluxnetworks/common/integration/energy/ForgeEnergyConnector",
                    "INSTANCE", "Lsonar/fluxnetworks/common/integration/energy/ForgeEnergyConnector;"));
            il.add(new JumpInsnNode(IF_ACMPNE, lFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        addMethodIfAbsent(cn, onlyFe);
    }

    private static void patchOalgoWirelessAccess(ClassNode cn) {
        MethodNode mn = findMethod(cn, "chargeAccess",
                "(Lnet/neoforged/neoforge/transfer/access/ItemAccess;JZ)J");
        mn.localVariables.clear();
        // Insert right before `aload 4; iload 5; invokevirtual ItemResource.toStack` (offset 39)
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && "net/neoforged/neoforge/transfer/item/ItemResource".equals(min.owner)
                    && "toStack".equals(min.name)) {
                AbstractInsnNode il5 = prevReal(min);
                AbstractInsnNode al4 = prevReal(il5);
                LabelNode lNotBlack = new LabelNode();
                LabelNode lSlow = new LabelNode();
                LabelNode lCommit = new LabelNode();
                LabelNode lTryEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();

                InsnList fast = new InsnList();
                // if (EnergyUtils.oalgo$isItemBlacklisted(resource.getItem())) return remaining;
                fast.add(new VarInsnNode(ALOAD, 4));
                fast.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource",
                        "getItem", "()" + ITEM_DESC, false));
                fast.add(new MethodInsnNode(INVOKESTATIC, "sonar/fluxnetworks/common/util/EnergyUtils",
                        "oalgo$isItemBlacklisted", "(" + ITEM_DESC + ")Z", false));
                fast.add(new JumpInsnNode(IFEQ, lNotBlack));
                fast.add(new VarInsnNode(LLOAD, 1));
                fast.add(new InsnNode(LRETURN));

                // if (EnergyUtils.oalgo$isOnlyForgeItemConnector()) handle directly via ItemAccess without toStack()!
                fast.add(lNotBlack);
                fast.add(new FrameNode(F_SAME, 0, null, 0, null));
                fast.add(new MethodInsnNode(INVOKESTATIC, "sonar/fluxnetworks/common/util/EnergyUtils",
                        "oalgo$isOnlyForgeItemConnector", "()Z", false));
                fast.add(new JumpInsnNode(IFEQ, lSlow));
                fast.add(new VarInsnNode(ALOAD, 0));
                fast.add(new FieldInsnNode(GETSTATIC, CAP_ENERGY, "ITEM", ICAP_DESC));
                fast.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess",
                        "getCapability", "(" + ICAP_DESC + ")Ljava/lang/Object;", true));
                fast.add(new TypeInsnNode(CHECKCAST, ENERGY_HANDLER));
                fast.add(new VarInsnNode(ASTORE, 13));
                fast.add(new VarInsnNode(ALOAD, 13));
                LabelNode lHave = new LabelNode();
                fast.add(new JumpInsnNode(IFNONNULL, lHave));
                fast.add(new VarInsnNode(LLOAD, 1));
                fast.add(new InsnNode(LRETURN));

                fast.add(lHave);
                fast.add(new FrameNode(F_FULL, 13, new Object[]{
                        "net/neoforged/neoforge/transfer/access/ItemAccess", LONG, INTEGER,
                        "net/neoforged/neoforge/transfer/item/ItemResource", INTEGER,
                        TOP, TOP, TOP, TOP, TOP, TOP, TOP, ENERGY_HANDLER}, 0, new Object[]{}));
                fast.add(new VarInsnNode(LLOAD, 1));
                fast.add(new LdcInsnNode(2147483647L));
                fast.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
                fast.add(new InsnNode(L2I));
                fast.add(new VarInsnNode(ISTORE, 14));
                fast.add(new MethodInsnNode(INVOKESTATIC, TX_CLS, "getCurrentOpenedTransaction", "()" + TX_CTX_DESC, false));
                fast.add(new MethodInsnNode(INVOKESTATIC, TX_CLS, "open", "(" + TX_CTX_DESC + ")" + TX_DESC, false));
                fast.add(new VarInsnNode(ASTORE, 15));
                LabelNode lTryStart = new LabelNode();
                fast.add(lTryStart);
                fast.add(new VarInsnNode(ALOAD, 13));
                fast.add(new VarInsnNode(ILOAD, 14));
                fast.add(new VarInsnNode(ALOAD, 15));
                fast.add(new MethodInsnNode(INVOKEINTERFACE, ENERGY_HANDLER, "insert", "(I" + TX_CTX_DESC + ")I", true));
                fast.add(new VarInsnNode(ISTORE, 16));
                fast.add(new VarInsnNode(ILOAD, 3));
                fast.add(new JumpInsnNode(IFNE, lCommit));
                fast.add(new VarInsnNode(ILOAD, 16));
                fast.add(new JumpInsnNode(IFLE, lCommit));
                fast.add(new VarInsnNode(ALOAD, 15));
                fast.add(new MethodInsnNode(INVOKEVIRTUAL, TX_CLS, "commit", "()V", false));
                fast.add(lCommit);
                fast.add(new FrameNode(F_FULL, 16, new Object[]{
                        "net/neoforged/neoforge/transfer/access/ItemAccess", LONG, INTEGER,
                        "net/neoforged/neoforge/transfer/item/ItemResource", INTEGER,
                        TOP, TOP, TOP, TOP, TOP, TOP, TOP, ENERGY_HANDLER, INTEGER, TX_CLS, INTEGER}, 0, new Object[]{}));
                fast.add(new VarInsnNode(LLOAD, 1));
                fast.add(new VarInsnNode(ILOAD, 16));
                fast.add(new InsnNode(I2L));
                fast.add(new InsnNode(LSUB));
                fast.add(new VarInsnNode(LSTORE, 1));
                fast.add(lTryEnd);
                fast.add(new VarInsnNode(ALOAD, 15));
                fast.add(new MethodInsnNode(INVOKEVIRTUAL, TX_CLS, "close", "()V", false));
                fast.add(new VarInsnNode(LLOAD, 1));
                fast.add(new InsnNode(LRETURN));
                fast.add(lCatch);
                fast.add(new FrameNode(F_FULL, 15, new Object[]{
                        "net/neoforged/neoforge/transfer/access/ItemAccess", LONG, INTEGER,
                        "net/neoforged/neoforge/transfer/item/ItemResource", INTEGER,
                        TOP, TOP, TOP, TOP, TOP, TOP, TOP, ENERGY_HANDLER, INTEGER, TX_CLS}, 1, new Object[]{"java/lang/Throwable"}));
                fast.add(new VarInsnNode(ASTORE, 17));
                fast.add(new VarInsnNode(ALOAD, 15));
                fast.add(new MethodInsnNode(INVOKEVIRTUAL, TX_CLS, "close", "()V", false));
                fast.add(new VarInsnNode(ALOAD, 17));
                fast.add(new InsnNode(ATHROW));

                fast.add(lSlow);
                fast.add(new FrameNode(F_FULL, 5, new Object[]{
                        "net/neoforged/neoforge/transfer/access/ItemAccess", LONG, INTEGER,
                        "net/neoforged/neoforge/transfer/item/ItemResource", INTEGER}, 0, new Object[]{}));
                mn.instructions.insertBefore(al4, fast);
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
                break;
            }
        }
    }

    private static void patchTileFluxDevice(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$lastDirtyTick", "J", null, null));

        // 1) markEnergyChanged(): throttle markChunkUnsaved() to every 40 ticks
        MethodNode mec = findMethod(cn, "markEnergyChanged", "()V");
        mec.localVariables.clear();
        for (AbstractInsnNode insn = mec.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && "markChunkUnsaved".equals(min.name)) {
                AbstractInsnNode a0 = prevReal(min);
                LabelNode lMark = new LabelNode();
                LabelNode lSkip = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new FieldInsnNode(GETFIELD, cn.name, "level", LEVEL_DESC));
                g.add(new JumpInsnNode(IFNULL, lSkip));
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new FieldInsnNode(GETFIELD, cn.name, "level", LEVEL_DESC));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
                g.add(new VarInsnNode(LSTORE, 1));
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$lastDirtyTick", "J"));
                g.add(new InsnNode(LCONST_0));
                g.add(new InsnNode(LCMP));
                g.add(new JumpInsnNode(IFEQ, lMark));
                g.add(new VarInsnNode(LLOAD, 1));
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$lastDirtyTick", "J"));
                g.add(new InsnNode(LSUB));
                g.add(new LdcInsnNode(40L));
                g.add(new InsnNode(LCMP));
                g.add(new JumpInsnNode(IFLT, lSkip));
                g.add(lMark);
                g.add(new FrameNode(F_APPEND, 1, new Object[]{LONG}, 0, null));
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new VarInsnNode(LLOAD, 1));
                g.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$lastDirtyTick", "J"));
                mec.instructions.insertBefore(a0, g);
                mec.instructions.insert(min, lSkip);
                mec.instructions.insert(lSkip, new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
                break;
            }
        }

        // 2) onServerTick(): throttle GUI makeDeviceBuffer(this, -1) to every 4 ticks
        MethodNode ost = findMethod(cn, "onServerTick", "()V");
        for (AbstractInsnNode insn = ost.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && "sendToPlayer".equals(min.name)) {
                // Find the preceding `aload 0; getfield mPlayerUsing; ifnull`
                AbstractInsnNode cur = prevReal(min);
                while (cur != null && !(cur instanceof JumpInsnNode jn && jn.getOpcode() == IFNULL)) {
                    cur = prevReal(cur);
                }
                if (cur instanceof JumpInsnNode jn) {
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(ALOAD, 0));
                    g.add(new FieldInsnNode(GETFIELD, cn.name, "level", LEVEL_DESC));
                    g.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
                    g.add(new LdcInsnNode(3L));
                    g.add(new InsnNode(LAND));
                    g.add(new InsnNode(LCONST_0));
                    g.add(new InsnNode(LCMP));
                    g.add(new JumpInsnNode(IFNE, jn.label));
                    ost.instructions.insert(jn, g);
                }
                break;
            }
        }
    }

    private static void patchServerFluxNetwork(ClassNode cn) {
        // Companion IdentityHashMap-backed sets for O(1) contains() checks in enqueue/dequeue
        String setDesc = "Ljava/util/Set;";
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$toAddSet", setDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$toRemoveSet", setDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$deviceSet", setDesc, null, null));

        MethodNode newSet = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$newIdSet", "()Ljava/util/Set;", null, null);
        {
            InsnList il = newSet.instructions;
            il.add(new TypeInsnNode(NEW, "java/util/IdentityHashMap"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
            il.add(new InsnNode(ARETURN));
        }
        addMethodIfAbsent(cn, newSet);

        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) {
                InsnList init = new InsnList();
                for (String f : new String[]{"oalgo$toAddSet", "oalgo$toRemoveSet", "oalgo$deviceSet"}) {
                    init.add(new VarInsnNode(ALOAD, 0));
                    init.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$newIdSet", "()Ljava/util/Set;", false));
                    init.add(new FieldInsnNode(PUTFIELD, cn.name, f, setDesc));
                }
                appendBeforeReturns(mn, init);
            }
        }

        // Rebuild handleConnectionQueue to keep sets strictly synced (and remove O(N) contains/remove)
        MethodNode hcq = findMethod(cn, "handleConnectionQueue", "()V");
        {
            hcq.instructions.clear();
            hcq.localVariables.clear();
            InsnList il = hcq.instructions;
            LabelNode lAddLoop = new LabelNode();
            LabelNode lAddTypeLoop = new LabelNode();
            LabelNode lAddNextType = new LabelNode();
            LabelNode lAddTypeDone = new LabelNode();
            LabelNode lRemStart = new LabelNode();
            LabelNode lRemTypeLoop = new LabelNode();
            LabelNode lRemNextType = new LabelNode();
            LabelNode lRemTypeDone = new LabelNode();
            LabelNode lSortCheck = new LabelNode();
            LabelNode lEnd = new LabelNode();
            String devCls = "sonar/fluxnetworks/common/device/TileFluxDevice";

            // while ((device = mToAdd.poll()) != null)
            il.add(lAddLoop);
            il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mToAdd", "Ljava/util/LinkedList;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedList", "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, devCls));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new JumpInsnNode(IFNULL, lRemStart));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toAddSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$deviceSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lAddLoop));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lAddTypeLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, devCls, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "sLogicalTypes", "[Ljava/lang/Class;"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lAddTypeDone));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "sLogicalTypes", "[Ljava/lang/Class;"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lAddNextType));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mSortConnections", "Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLogicalDevices", "(I)Ljava/util/ArrayList;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(IOR));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "mSortConnections", "Z"));
            il.add(lAddNextType);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lAddTypeLoop));
            il.add(lAddTypeDone);
            il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lAddLoop));

            // while ((device = mToRemove.poll()) != null)
            il.add(lRemStart);
            il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mToRemove", "Ljava/util/LinkedList;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedList", "poll", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, devCls));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new JumpInsnNode(IFNULL, lSortCheck));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toRemoveSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$deviceSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lRemStart));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lRemTypeLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, devCls, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "sLogicalTypes", "[Ljava/lang/Class;"));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lRemTypeDone));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "sLogicalTypes", "[Ljava/lang/Class;"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRemNextType));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mSortConnections", "Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLogicalDevices", "(I)Ljava/util/ArrayList;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(IOR));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "mSortConnections", "Z"));
            il.add(lRemNextType);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lRemTypeLoop));
            il.add(lRemTypeDone);
            il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new JumpInsnNode(GOTO, lRemStart));

            il.add(lSortCheck);
            il.add(new FrameNode(F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mSortConnections", "Z"));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLogicalDevices", "(I)Ljava/util/ArrayList;", false));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "sDescendingOrder", "Ljava/util/Comparator;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLogicalDevices", "(I)Ljava/util/ArrayList;", false));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "sDescendingOrder", "Ljava/util/Comparator;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "mSortConnections", "Z"));
            il.add(lEnd);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(RETURN));
        }

        // Replace enqueueConnectionAddition & enqueueConnectionRemoval to use O(1) sets
        MethodNode enqAdd = findMethod(cn, "enqueueConnectionAddition",
                "(Lsonar/fluxnetworks/common/device/TileFluxDevice;)Z");
        {
            enqAdd.instructions.clear();
            enqAdd.localVariables.clear();
            InsnList il = enqAdd.instructions;
            LabelNode lNotCtrl = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "sonar/fluxnetworks/common/device/TileFluxDevice",
                    "getDeviceType", "()Lsonar/fluxnetworks/api/device/FluxDeviceType;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "sonar/fluxnetworks/api/device/FluxDeviceType",
                    "isController", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNotCtrl));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLogicalDevices", "(I)Ljava/util/ArrayList;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetFalse));
            il.add(lNotCtrl);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toAddSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$deviceSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toAddSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mToAdd", "Ljava/util/LinkedList;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedList", "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toRemoveSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
            LabelNode lNoRem = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, lNoRem));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mToRemove", "Ljava/util/LinkedList;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedList", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(lNoRem);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mConnectionMap", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "sonar/fluxnetworks/common/device/TileFluxDevice",
                    "getGlobalPos", "()Lnet/minecraft/core/GlobalPos;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lRetFalse);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        MethodNode enqRem = findMethod(cn, "enqueueConnectionRemoval",
                "(Lsonar/fluxnetworks/common/device/TileFluxDevice;Z)V");
        {
            enqRem.instructions.clear();
            enqRem.localVariables.clear();
            InsnList il = enqRem.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lNoAdd = new LabelNode();
            LabelNode lNotUnload = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toRemoveSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$deviceSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toRemoveSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mToRemove", "Ljava/util/LinkedList;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedList", "offer", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$toAddSet", setDesc));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFEQ, lNoAdd));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mToAdd", "Ljava/util/LinkedList;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedList", "remove", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(lNoAdd);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFEQ, lNotUnload));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mConnectionMap", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "sonar/fluxnetworks/common/device/TileFluxDevice",
                    "getGlobalPos", "()Lnet/minecraft/core/GlobalPos;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, "sonar/fluxnetworks/common/connection/PhantomFluxDevice",
                    "makeUnloaded", "(Lsonar/fluxnetworks/common/device/TileFluxDevice;)Lsonar/fluxnetworks/common/connection/PhantomFluxDevice;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
            il.add(lNotUnload);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "mConnectionMap", "Ljava/util/HashMap;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "sonar/fluxnetworks/common/device/TileFluxDevice",
                    "getGlobalPos", "()Lnet/minecraft/core/GlobalPos;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(lRet);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(RETURN));
        }

        // Clear companion sets in onDelete
        MethodNode onDel = findMethod(cn, "onDelete", "()V");
        InsnList clr = new InsnList();
        for (String f : new String[]{"oalgo$toAddSet", "oalgo$toRemoveSet", "oalgo$deviceSet"}) {
            clr.add(new VarInsnNode(ALOAD, 0));
            clr.add(new FieldInsnNode(GETFIELD, cn.name, f, setDesc));
            clr.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        }
        appendBeforeReturns(onDel, clr);
    }

    // ==================== 4. PNEUMATICCRAFT ====================

    private static void patchPnc(Map<String, byte[]> entries, Map<String, byte[]> out) {
        // PN-1: NetworkUtils
        {
            String entry = "me/desht/pneumaticcraft/common/network/NetworkUtils.class";
            ClassNode cn = readClass(entries.get(entry));
            patchPncNetworkUtils(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PN-2: MachineAirHandler zero-alloc disperseAir
        {
            String entry = "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.class";
            ClassNode cn = readClass(entries.get(entry));
            patchPncMachineAirHandler(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PN-3: PressureChamberValveBlockEntity
        {
            String entry = "me/desht/pneumaticcraft/common/block/entity/processing/PressureChamberValveBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            patchPncPressureChamber(cn);
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PN-4a: AssemblyIOUnitBlockEntity System.out.printf -> Log.warning
        {
            String entry = "me/desht/pneumaticcraft/common/block/entity/processing/AssemblyIOUnitBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            MethodNode ts = findMethod(cn, "tickServer", "()V");
            for (AbstractInsnNode insn = ts.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi && "java/lang/System".equals(fi.owner) && "out".equals(fi.name)) {
                    AbstractInsnNode ldc = nextReal(fi);
                    // Remove System.out, change format string to slf4j style, replace printf with Log.warning
                    ts.instructions.remove(fi);
                    if (ldc instanceof LdcInsnNode l) l.cst = "unexpected state: {}";
                    for (AbstractInsnNode p = ldc; p != null; p = p.getNext()) {
                        if (p instanceof MethodInsnNode pm && "java/io/PrintStream".equals(pm.owner) && "printf".equals(pm.name)) {
                            pm.setOpcode(INVOKESTATIC);
                            pm.owner = "me/desht/pneumaticcraft/lib/Log";
                            pm.name = "warning";
                            pm.desc = "(Ljava/lang/String;[Ljava/lang/Object;)V";
                            // Remove trailing POP if printf returns PrintStream
                            AbstractInsnNode pop = nextReal(pm);
                            if (pop != null && pop.getOpcode() == POP) ts.instructions.remove(pop);
                            break;
                        }
                    }
                    break;
                }
            }
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PN-4b: AbstractPneumaticCraftBlockEntity#countPlayersUsing
        {
            String entry = "me/desht/pneumaticcraft/common/block/entity/AbstractPneumaticCraftBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            MethodNode cpu = findMethod(cn, "countPlayersUsing", "()I");
            cpu.instructions.clear();
            cpu.localVariables.clear();
            InsnList il = cpu.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "nonNullLevel", "()" + LEVEL_DESC, false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "players", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2)); // count
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3)); // i
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4)); // n
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{cn.name, "java/util/List", INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/player/Player"));
            il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(INSTANCEOF, "me/desht/pneumaticcraft/common/inventory/AbstractPneumaticCraftMenu"));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new TypeInsnNode(CHECKCAST, "me/desht/pneumaticcraft/common/inventory/AbstractPneumaticCraftMenu"));
            il.add(new FieldInsnNode(GETFIELD, "me/desht/pneumaticcraft/common/inventory/AbstractPneumaticCraftMenu",
                    "blockEntity", "L" + cn.name + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lNext));
            il.add(new IincInsnNode(2, 1));
            il.add(lNext);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IRETURN));
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
        // PN-4c: PressureTubeBlockEntity#onNeighborTileUpdate
        {
            String entry = "me/desht/pneumaticcraft/common/block/entity/tube/PressureTubeBlockEntity.class";
            ClassNode cn = readClass(entries.get(entry));
            MethodNode ont = findMethod(cn, "onNeighborTileUpdate", "(" + BPOS_DESC + ")V");
            ont.instructions.clear();
            ont.localVariables.clear();
            InsnList il = ont.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, "me/desht/pneumaticcraft/common/block/entity/AbstractAirHandlingBlockEntity",
                    "onNeighborTileUpdate", "(" + BPOS_DESC + ")V", false));
            il.add(new FieldInsnNode(GETSTATIC, "me/desht/pneumaticcraft/common/util/DirectionUtil", "VALUES", "[" + DIR_DESC));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{"[" + DIR_DESC, INTEGER}, 0, null));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getModule",
                    "(" + DIR_DESC + ")Lme/desht/pneumaticcraft/common/tubemodules/AbstractTubeModule;", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getBlockPos", "()" + BPOS_DESC, false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "relative", "(" + DIR_DESC + ")" + BPOS_DESC, false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "me/desht/pneumaticcraft/common/tubemodules/AbstractTubeModule",
                    "onNeighborBlockUpdate", "()V", false));
            il.add(lNext);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(RETURN));
            addMarker(cn);
            out.put(entry, writeClass(cn));
        }
    }

    private static void patchPncNetworkUtils(ClassNode cn) {
        // 1) Cache class-hierarchy annotated Field[] per (class, annotation)
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "OALGO$SYNC_FIELD_CACHE",
                "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        InsnList cl = new InsnList();
        cl.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        cl.add(new InsnNode(DUP));
        cl.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        cl.add(new FieldInsnNode(PUTSTATIC, cn.name, "OALGO$SYNC_FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        prependClinit(cn, cl);

        MethodNode gsf = findMethod(cn, "getSyncedFields",
                "(Ljava/lang/Object;Ljava/lang/Class;)Ljava/util/List;");
        gsf.instructions.clear();
        gsf.localVariables.clear();
        {
            InsnList il = gsf.instructions;
            LabelNode lHaveFields = new LabelNode();
            LabelNode lWalk = new LabelNode();
            LabelNode lWalkField = new LabelNode();
            LabelNode lWalkNextF = new LabelNode();
            LabelNode lWalkDone = new LabelNode();
            LabelNode lBuildLoop = new LabelNode();
            LabelNode lBuildDone = new LabelNode();

            // key = obj.getClass().getName() + "#" + annotation.getName()
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new VarInsnNode(ASTORE, 2)); // cls
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new LdcInsnNode("#"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 3)); // key

            il.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$SYNC_FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(ASTORE, 4)); // cached Field[]
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNONNULL, lHaveFields));

            // Discover once
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 5)); // found
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ASTORE, 6)); // cur
            il.add(lWalk);
            il.add(new FrameNode(F_FULL, 7, new Object[]{"java/lang/Object", "java/lang/Class", "java/lang/Class", "java/lang/String", "[Ljava/lang/reflect/Field;", "java/util/ArrayList", "java/lang/Class"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lWalkDone));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getDeclaredFields", "()[Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(lWalkField);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{"[Ljava/lang/reflect/Field;", INTEGER}, 0, null));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ARRAYLENGTH));
            LabelNode lNextClass = new LabelNode();
            il.add(new JumpInsnNode(IF_ICMPGE, lNextClass));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "getAnnotation",
                    "(Ljava/lang/Class;)Ljava/lang/annotation/Annotation;", false));
            il.add(new JumpInsnNode(IFNULL, lWalkNextF));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(lWalkNextF);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(GOTO, lWalkField));
            il.add(lNextClass);
            il.add(new FrameNode(F_CHOP, 2, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getSuperclass", "()Ljava/lang/Class;", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new JumpInsnNode(GOTO, lWalk));
            il.add(lWalkDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/reflect/Field"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "OALGO$SYNC_FIELD_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            // Fast return when empty
            il.add(lHaveFields);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"java/lang/Object", "java/lang/Class", "java/lang/Class", "java/lang/String", "[Ljava/lang/reflect/Field;"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARRAYLENGTH));
            LabelNode lNonEmpty = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lNonEmpty));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/collect/ImmutableList", "of",
                    "()Lcom/google/common/collect/ImmutableList;", false));
            il.add(new InsnNode(ARETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/collect/ImmutableList", "builder",
                    "()Lcom/google/common/collect/ImmutableList$Builder;", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(lBuildLoop);
            il.add(new FrameNode(F_APPEND, 2, new Object[]{"com/google/common/collect/ImmutableList$Builder", INTEGER}, 0, null));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lBuildDone));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "getSyncedFieldsForField",
                    "(Ljava/lang/reflect/Field;Ljava/lang/Object;Ljava/lang/Class;)Ljava/util/List;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/google/common/collect/ImmutableList$Builder", "addAll",
                    "(Ljava/lang/Iterable;)Lcom/google/common/collect/ImmutableList$Builder;", false));
            il.add(new InsnNode(POP));
            il.add(new IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lBuildLoop));
            il.add(lBuildDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/google/common/collect/ImmutableList$Builder", "build",
                    "()Lcom/google/common/collect/ImmutableList;", false));
            il.add(new InsnNode(ARETURN));
        }

        // 2) Replace e.printStackTrace() with Log.stacktrace("NetworkUtils synced-field error", e)
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min && "printStackTrace".equals(min.name) && "()V".equals(min.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new LdcInsnNode("NetworkUtils synced-field error"));
                    rep.add(new InsnNode(SWAP));
                    rep.add(new MethodInsnNode(INVOKESTATIC, "me/desht/pneumaticcraft/lib/Log",
                            "stacktrace", "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
                    mn.instructions.insertBefore(min, rep);
                    mn.instructions.remove(min);
                }
                insn = next;
            }
        }
    }

    private static void patchPncMachineAirHandler(ClassNode cn) {
        String airIf = "me/desht/pneumaticcraft/api/tileentity/IAirHandlerMachine";
        String airIfDesc = "L" + airIf + ";";
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$h", "[" + airIfDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$d", "[" + DIR_DESC, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$max", "[I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$disp", "[I", null, null));

        MethodNode da = findMethod(cn, "disperseAir", "(" + BE_DESC + ")V");
        da.instructions.clear();
        da.localVariables.clear();
        {
            InsnList il = da.instructions;
            LabelNode lInitDone = new LabelNode();
            LabelNode lCollect = new LabelNode();
            LabelNode lNextDir = new LabelNode();
            LabelNode lClientLookup = new LabelNode();
            LabelNode lHaveH = new LabelNode();
            LabelNode lCollectDone = new LabelNode();
            LabelNode lLoop2 = new LabelNode();
            LabelNode lLoop2Done = new LabelNode();
            LabelNode lLoop3 = new LabelNode();
            LabelNode lNext3 = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lCacheOk = new LabelNode();

            // Lazy-init 4 tiny 6-element scratch arrays per handler
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$h", "[" + airIfDesc));
            il.add(new JumpInsnNode(IFNONNULL, lInitDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new TypeInsnNode(ANEWARRAY, airIf));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$h", "[" + airIfDesc));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new TypeInsnNode(ANEWARRAY, DIR));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$d", "[" + DIR_DESC));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$max", "[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 6));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$disp", "[I"));

            il.add(lInitDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$h", "[" + airIfDesc));
            il.add(new VarInsnNode(ASTORE, 2)); // hs
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$d", "[" + DIR_DESC));
            il.add(new VarInsnNode(ASTORE, 3)); // ds
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$max", "[I"));
            il.add(new VarInsnNode(ASTORE, 4)); // maxD
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$disp", "[I"));
            il.add(new VarInsnNode(ASTORE, 5)); // disp

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6)); // count
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getVolume", "()I", false));
            il.add(new VarInsnNode(ISTORE, 7)); // totalVolume
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getAir", "()I", false));
            il.add(new VarInsnNode(ISTORE, 8)); // totalAir
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getPressure", "()F", false));
            il.add(new VarInsnNode(FSTORE, 9)); // myPressure
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BE, "getLevel", "()" + LEVEL_DESC, false));
            il.add(new VarInsnNode(ASTORE, 10)); // level
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new TypeInsnNode(INSTANCEOF, SLEVEL));
            il.add(new VarInsnNode(ISTORE, 11)); // isServer
            il.add(new FieldInsnNode(GETSTATIC, "me/desht/pneumaticcraft/common/util/DirectionUtil", "VALUES", "[" + DIR_DESC));
            il.add(new VarInsnNode(ASTORE, 12)); // dirs
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 13)); // i

            // Loop 1: collect connected lower-pressure handlers + sum volume/air
            il.add(lCollect);
            il.add(new FrameNode(F_FULL, 14, new Object[]{
                    cn.name, BE, "[" + airIfDesc, "[" + DIR_DESC, "[I", "[I",
                    INTEGER, INTEGER, INTEGER, FLOAT, LEVEL, INTEGER, "[" + DIR_DESC, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lCollectDone));
            il.add(new VarInsnNode(ALOAD, 12));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 14)); // dir
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "connectableFaces", "Ljava/util/BitSet;"));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "get3DDataValue", "()I", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/BitSet", "get", "(I)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNextDir));

            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new JumpInsnNode(IFEQ, lClientLookup));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "neighbourAirHandlers", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, CAP_CACHE));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new JumpInsnNode(IFNONNULL, lCacheOk));
            il.add(new FieldInsnNode(GETSTATIC, "me/desht/pneumaticcraft/api/PNCCapabilities", "AIR_HANDLER_MACHINE", BCAP_DESC));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new TypeInsnNode(CHECKCAST, SLEVEL));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BE, "getBlockPos", "()" + BPOS_DESC, false));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BPOS, "relative", "(" + DIR_DESC + ")" + BPOS_DESC, false));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DIR, "getOpposite", "()" + DIR_DESC, false));
            il.add(new MethodInsnNode(INVOKESTATIC, CAP_CACHE, "create",
                    "(" + BCAP_DESC + SLEVEL_DESC + BPOS_DESC + "Ljava/lang/Object;)" + CAP_CACHE_DESC, false));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "neighbourAirHandlers", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(lCacheOk);
            il.add(new FrameNode(F_FULL, 16, new Object[]{
                    cn.name, BE, "[" + airIfDesc, "[" + DIR_DESC, "[I", "[I",
                    INTEGER, INTEGER, INTEGER, FLOAT, LEVEL, INTEGER, "[" + DIR_DESC, INTEGER, DIR, CAP_CACHE}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new MethodInsnNode(INVOKESTATIC, "me/desht/pneumaticcraft/common/util/IOHelper", "getCapability",
                    "(" + CAP_CACHE_DESC + ")Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, airIf));
            il.add(new VarInsnNode(ASTORE, 16));
            il.add(new JumpInsnNode(GOTO, lHaveH));

            il.add(lClientLookup);
            il.add(new FrameNode(F_FULL, 15, new Object[]{
                    cn.name, BE, "[" + airIfDesc, "[" + DIR_DESC, "[I", "[I",
                    INTEGER, INTEGER, INTEGER, FLOAT, LEVEL, INTEGER, "[" + DIR_DESC, INTEGER, DIR}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getNeighbourAirHandler",
                    "(" + BE_DESC + DIR_DESC + ")Ljava/util/Optional;", false));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, airIf));
            il.add(new VarInsnNode(ASTORE, 16));

            il.add(lHaveH);
            il.add(new FrameNode(F_FULL, 17, new Object[]{
                    cn.name, BE, "[" + airIfDesc, "[" + DIR_DESC, "[I", "[I",
                    INTEGER, INTEGER, INTEGER, FLOAT, LEVEL, INTEGER, "[" + DIR_DESC, INTEGER, DIR, TOP, airIf}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new JumpInsnNode(IFNULL, lNextDir));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEINTERFACE, airIf, "getPressure", "()F", true));
            il.add(new VarInsnNode(FLOAD, 9));
            il.add(new InsnNode(FCMPG));
            il.add(new JumpInsnNode(IFGE, lNextDir));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new InsnNode(AASTORE));
            il.add(new IincInsnNode(6, 1));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEINTERFACE, airIf, "getVolume", "()I", true));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ALOAD, 16));
            il.add(new MethodInsnNode(INVOKEINTERFACE, airIf, "getAir", "()I", true));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 8));

            il.add(lNextDir);
            il.add(new FrameNode(F_FULL, 14, new Object[]{
                    cn.name, BE, "[" + airIfDesc, "[" + DIR_DESC, "[I", "[I",
                    INTEGER, INTEGER, INTEGER, FLOAT, LEVEL, INTEGER, "[" + DIR_DESC, INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(13, 1));
            il.add(new JumpInsnNode(GOTO, lCollect));

            il.add(lCollectDone);
            il.add(new FrameNode(F_FULL, 14, new Object[]{
                    cn.name, BE, "[" + airIfDesc, "[" + DIR_DESC, "[I", "[I",
                    INTEGER, INTEGER, INTEGER, FLOAT, LEVEL, INTEGER, "[" + DIR_DESC, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            LabelNode lL2Start = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lL2Start));
            il.add(new InsnNode(RETURN));

            // Loop 2: compute maxDispersion and airToDisperse per neighbor
            il.add(lL2Start);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 13));
            il.add(lLoop2);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IF_ICMPGE, lLoop2Done));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 14)); // handler
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(I2L));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, airIf, "getVolume", "()I", true));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LMUL));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LDIV));
            il.add(new InsnNode(L2I));
            il.add(new VarInsnNode(ISTORE, 15)); // totalMachineAir
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getMaxDispersion",
                    "(" + BE_DESC + DIR_DESC + ")I", false));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new MethodInsnNode(INVOKEINTERFACE, airIf, "getAir", "()I", true));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new InsnNode(IASTORE));
            il.add(new IincInsnNode(13, 1));
            il.add(new JumpInsnNode(GOTO, lLoop2));

            // Loop 3: apply dispersion and clear scratch handler refs so unloaded BEs aren't retained
            il.add(lLoop2Done);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 13));
            il.add(lLoop3);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(IALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 15));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new JumpInsnNode(IFEQ, lNext3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "onAirDispersion",
                    "(" + BE_DESC + DIR_DESC + "I)V", false));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new MethodInsnNode(INVOKEINTERFACE, airIf, "addAir", "(I)V", true));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 15));
            il.add(new InsnNode(INEG));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "addAir", "(I)V", false));
            il.add(lNext3);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new IincInsnNode(13, 1));
            il.add(new JumpInsnNode(GOTO, lLoop3));

            il.add(lDone);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new InsnNode(RETURN));
        }
    }

    private static void patchPncPressureChamber(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$chamberAabb", "Lnet/minecraft/world/phys/AABB;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$bx", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$by", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$bz", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$bs", "I", null, null));

        // Gate handleEntitiesInChamber in tickServer() to every 10 ticks (matches entity hurt i-frames)
        MethodNode ts = findMethod(cn, "tickServer", "()V");
        for (AbstractInsnNode insn = ts.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && "handleEntitiesInChamber".equals(min.name)) {
                AbstractInsnNode a0 = prevReal(min);
                LabelNode lSkip = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "nonNullLevel", "()" + LEVEL_DESC, false));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
                g.add(new LdcInsnNode(10L));
                g.add(new InsnNode(LREM));
                g.add(new InsnNode(LCONST_0));
                g.add(new InsnNode(LCMP));
                g.add(new JumpInsnNode(IFNE, lSkip));
                ts.instructions.insertBefore(a0, g);
                ts.instructions.insert(min, lSkip);
                ts.instructions.insert(lSkip, new FrameNode(F_SAME, 0, null, 0, null));
                break;
            }
        }

        // Cache AABB inside handleEntitiesInChamber()
        MethodNode he = findMethod(cn, "handleEntitiesInChamber", "()V");
        he.localVariables.clear();
        AbstractInsnNode newAabb = null;
        AbstractInsnNode storeAabb = null;
        for (AbstractInsnNode insn = he.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "net/minecraft/world/phys/AABB".equals(ti.desc)) {
                newAabb = ti;
            } else if (newAabb != null && insn instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 1) {
                storeAabb = insn;
                break;
            }
        }
        if (newAabb != null && storeAabb != null) {
            LabelNode lRebuild = new LabelNode();
            LabelNode lUse = new LabelNode();
            InsnList chk = new InsnList();
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$chamberAabb", "Lnet/minecraft/world/phys/AABB;"));
            chk.add(new JumpInsnNode(IFNULL, lRebuild));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$bx", "I"));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockX", "I"));
            chk.add(new JumpInsnNode(IF_ICMPNE, lRebuild));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$by", "I"));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockY", "I"));
            chk.add(new JumpInsnNode(IF_ICMPNE, lRebuild));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$bz", "I"));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockZ", "I"));
            chk.add(new JumpInsnNode(IF_ICMPNE, lRebuild));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$bs", "I"));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockSize", "I"));
            chk.add(new JumpInsnNode(IF_ICMPNE, lRebuild));
            chk.add(new VarInsnNode(ALOAD, 0));
            chk.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$chamberAabb", "Lnet/minecraft/world/phys/AABB;"));
            chk.add(new VarInsnNode(ASTORE, 1));
            chk.add(new JumpInsnNode(GOTO, lUse));
            chk.add(lRebuild);
            chk.add(new FrameNode(F_SAME, 0, null, 0, null));
            he.instructions.insertBefore(newAabb, chk);

            InsnList save = new InsnList();
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new VarInsnNode(ALOAD, 1));
            save.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$chamberAabb", "Lnet/minecraft/world/phys/AABB;"));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockX", "I"));
            save.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$bx", "I"));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockY", "I"));
            save.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$by", "I"));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockZ", "I"));
            save.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$bz", "I"));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new VarInsnNode(ALOAD, 0));
            save.add(new FieldInsnNode(GETFIELD, cn.name, "multiBlockSize", "I"));
            save.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$bs", "I"));
            save.add(lUse);
            save.add(new FrameNode(F_APPEND, 1, new Object[]{"net/minecraft/world/phys/AABB"}, 0, null));
            he.instructions.insert(storeAabb, save);
            // Drop duplicate leading AABB from the next original F_APPEND frame (now shifted after lUse).
            for (AbstractInsnNode q = lUse.getNext(); q != null; q = q.getNext()) {
                if (q instanceof FrameNode fn && fn.type == F_APPEND
                        && fn.local != null && fn.local.size() >= 2 && "net/minecraft/world/phys/AABB".equals(fn.local.get(0))) {
                    List<Object> rest = new ArrayList<>(fn.local.subList(1, fn.local.size()));
                    he.instructions.set(fn, new FrameNode(F_APPEND, rest.size(), rest.toArray(), 0, null));
                    break;
                }
            }
        }
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode p = n.getNext();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getNext();
        }
        return p;
    }
}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="OW2 ASM 9.x patcher for Slice 5 tech/power suites (MC 26.4).")
    parser.add_argument("--mods", type=Path, required=True, help="Directory containing the 4 target JARs.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check whether all 4 JARs are already patched.")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically (idempotent).")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional explicit directory with OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mods_dir = args.mods.resolve()
    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    jdk_bin = find_jdk_bin()
    ext = ".exe" if os.name == "nt" else ""
    javac = str(jdk_bin / f"javac{ext}")
    java = str(jdk_bin / f"java{ext}")

    with tempfile.TemporaryDirectory(prefix="oalgo_opt_tech_power_") as tmpdir:
        tmp = Path(tmpdir)
        src = tmp / "PatchOptTechPower.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stdout.decode("utf-8", errors="replace"))
            sys.stderr.write(c.stderr.decode("utf-8", errors="replace"))
            return 2
        mode = "apply" if args.apply else "check"
        cp = f"{tmp}{os.pathsep}{asm_cp}"
        r = subprocess.run([java, "-cp", cp, "PatchOptTechPower", mode, str(mods_dir)], capture_output=True)
        sys.stdout.write(r.stdout.decode("utf-8", errors="replace"))
        sys.stderr.write(r.stderr.decode("utf-8", errors="replace"))
        return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
