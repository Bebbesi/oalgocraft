#!/usr/bin/env python3
"""Swarm Phase 2f-A block/GUI crash patcher (MC 26.4 / NeoForge 26.4.0.32-beta).

Deterministic, idempotent --apply / --check script fixing 4 confirmed runtime crashes
from Playtest B5 across 4 jars (4 classes, all classfile v69):

1. delightful-neoforge-26.4-3.8.1.jar (net.brnbrd.delightful.common.events.ModEvents):
   - Delightful's 2 cabinet blocks (DelightfulBlocks.QUARTZ_CABINET, BASALT_CABINET;
     both DelightfulCabinetBlock extends CabinetBlock) were never added to
     farmersdelight:cabinet BlockEntityType validBlocks, causing IllegalStateException
     on setBlock.
   - Adds @SubscribeEvent public void oalgo$addCabinetBlocks(BlockEntityTypeAddBlocksEvent)
     on ModEvents (already registered on modEventBus in CommonProxy.start) calling
     event.modify(ModBlockEntityTypes.CABINET.get(), QUARTZ_CABINET.get(), BASALT_CABINET.get()).

2. buildinggadgets2-26.4.0.1.jar (com.direwolf20.buildinggadgets2.client.screen.widgets.ScrollingMaterialList):
   - sort() called this.children().sort(...), throwing UnsupportedOperationException in
     MC 26.4 because AbstractSelectionList.children() returns an unmodifiable list.
   - Rebuilds sort() to copy children() into a fresh ArrayList when size > 1, sort it
     with sortingMode.getComparator(), preserve getSelected(), call replaceEntries(copy),
     and restore setSelected(selected) when non-null.

3. CompactMekanismMachinesPlus-26.4-0.4.2.jar (com.nanaios.CompactMekanismMachinesPlus.common.tile.TileEntityCompactSPS):
   - CompactPlusBlockTypes.COMPACT_SPS already declares withEnergyStorage(MekanismConfig.storage.spsPort)
     (AttributeEnergyStorage, matching MekanismBlockTypes.SPS_PORT), while
     TileEntityCompactSPS.getInitialEnergyContainer called MachineEnergyContainer.input(this, listener),
     which calls Attribute.getOrThrow(block, AttributeEnergy.class).
   - Mirrors Mekanism's TileEntitySPSPort.getInitialEnergyContainer by switching to
     VariableCapacityEnergyContainer.input(AttributeEnergyStorage.validateBlock(this), listener)
     (energyContainer is already typed IEnergyContainer).

4. Mekanism-Suite-26.4.jar (mekanism.common.tile.TileEntityPersonalChest):
   - onOpen and onClose both called vanilla ChestBlockEntity.playSound(level, pos, state, sound),
     which reads ChestBlock.TYPE (ChestType), crashing on mekanism:personal_chest because it
     has no ChestType property.
   - Redirects both calls to private static synthetic oalgo$playSound(Level, BlockPos, BlockState, SoundEvent)
     playing SoundSource.BLOCKS at (pos + 0.5), volume 0.5F, pitch level.getRandom().nextFloat() * 0.1F + 0.9F
     (matching vanilla single-chest ChestBlockEntity.playSound).

Preserves ZipEntry STORED + CRC32 + size on existing STORED entries/dirs/nested .jar/.ogg,
uses explicit DEFLATE level 6 for compressed entries, validates modified bytecode via
CheckClassAdapter(..., true), verifies testzip(), and replaces atomically with retry.

Usage:
    python port/tools/patch_swarm_p2f_blocks_a_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2f_blocks_a_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

DELIGHTFUL_JAR = "delightful-neoforge-26.4-3.8.1.jar"
BG2_JAR = "buildinggadgets2-26.4.0.1.jar"
CMMP_JAR = "CompactMekanismMachinesPlus-26.4-0.4.2.jar"
MEKANISM_JAR = "Mekanism-Suite-26.4.jar"

TARGET_JARS: tuple[str, ...] = (
    DELIGHTFUL_JAR,
    BG2_JAR,
    CMMP_JAR,
    MEKANISM_JAR,
)

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2fBlocksAAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    // 1. Delightful
    private static final String DELIGHTFUL_JAR = "delightful-neoforge-26.4-3.8.1.jar";
    private static final String DEL_MOD_EVENTS = "net/brnbrd/delightful/common/events/ModEvents";
    private static final String DEL_BLOCKS = "net/brnbrd/delightful/common/block/DelightfulBlocks";
    private static final String FD_BET = "vectorwing/farmersdelight/common/registry/ModBlockEntityTypes";
    private static final String BET_ADD_EVENT = "net/neoforged/neoforge/event/BlockEntityTypeAddBlocksEvent";
    private static final String BET = "net/minecraft/world/level/block/entity/BlockEntityType";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String DEFERRED_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";
    private static final String DEL_METHOD = "oalgo$addCabinetBlocks";
    private static final String DEL_DESC = "(L" + BET_ADD_EVENT + ";)V";

    // 2. BuildingGadgets2
    private static final String BG2_JAR = "buildinggadgets2-26.4.0.1.jar";
    private static final String BG2_SML = "com/direwolf20/buildinggadgets2/client/screen/widgets/ScrollingMaterialList";
    private static final String BG2_SORT_MODES = BG2_SML + "$SortingModes";
    private static final String ASL_ENTRY = "net/minecraft/client/gui/components/AbstractSelectionList$Entry";

    // 3. CompactMekanismMachinesPlus
    private static final String CMMP_JAR = "CompactMekanismMachinesPlus-26.4-0.4.2.jar";
    private static final String CMMP_SPS = "com/nanaios/CompactMekanismMachinesPlus/common/tile/TileEntityCompactSPS";
    private static final String MEK_TILE = "mekanism/common/tile/base/TileEntityMekanism";
    private static final String MEK_MEC = "mekanism/common/capabilities/energy/MachineEnergyContainer";
    private static final String MEK_VCEC = "mekanism/common/capabilities/energy/VariableCapacityEnergyContainer";
    private static final String MEK_AES = "mekanism/common/block/attribute/AttributeEnergyStorage";
    private static final String MEK_LISTENER = "mekanism/api/IContentsListener";

    // 4. Mekanism-Suite
    private static final String MEK_JAR = "Mekanism-Suite-26.4.jar";
    private static final String MEK_PCHEST = "mekanism/common/tile/TileEntityPersonalChest";
    private static final String MC_CHEST_BE = "net/minecraft/world/level/block/entity/ChestBlockEntity";
    private static final String MC_LEVEL = "net/minecraft/world/level/Level";
    private static final String MC_POS = "net/minecraft/core/BlockPos";
    private static final String MC_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String MC_SOUND = "net/minecraft/sounds/SoundEvent";
    private static final String MC_SOUND_SRC = "net/minecraft/sounds/SoundSource";
    private static final String MC_ENTITY = "net/minecraft/world/entity/Entity";
    private static final String MC_RANDOM = "net/minecraft/util/RandomSource";
    private static final String PLAY_SOUND_HELPER = "oalgo$playSound";
    private static final String PLAY_SOUND_DESC =
        "(L" + MC_LEVEL + ";L" + MC_POS + ";L" + MC_STATE + ";L" + MC_SOUND + ";)V";

    @FunctionalInterface
    private interface ClassPatcher {
        List<String> patch(ClassNode cn, boolean apply);
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2fBlocksAAsmPatcher <apply|check> <mods-dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path modsDir = Path.of(args[1]);
        int issues = 0;
        issues += processJar(modsDir.resolve(DELIGHTFUL_JAR), DEL_MOD_EVENTS + ".class", SwarmP2fBlocksAAsmPatcher::patchDelightful, apply);
        issues += processJar(modsDir.resolve(BG2_JAR), BG2_SML + ".class", SwarmP2fBlocksAAsmPatcher::patchBg2, apply);
        issues += processJar(modsDir.resolve(CMMP_JAR), CMMP_SPS + ".class", SwarmP2fBlocksAAsmPatcher::patchCmmp, apply);
        issues += processJar(modsDir.resolve(MEK_JAR), MEK_PCHEST + ".class", SwarmP2fBlocksAAsmPatcher::patchMekanism, apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String entryName, ClassPatcher patcher, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("MISSING_JAR: " + jarPath);
            return 1;
        }
        byte[] origBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(entryName);
            if (e == null) {
                throw new FileNotFoundException("Missing " + entryName + " in " + jarPath);
            }
            origBytes = readAll(zf.getInputStream(e));
        }

        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(origBytes).accept(cn, 0);
        List<String> notes = patcher.patch(cn, apply);

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }
        if (notes.isEmpty()) {
            System.out.println("ASM already patched " + fname + " (0 changes)");
            return 0;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        ClassVisitor checker = new CheckClassAdapter(cw, true);
        cn.accept(checker);
        byte[] patchedBytes = cw.toByteArray();

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2fa.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data = entryName.equals(name) ? patchedBytes : readAll(zf.getInputStream(in));
                    if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println("ASM patched " + fname + " (" + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    // --- Fix 1: Delightful ModEvents ---
    private static List<String> patchDelightful(ClassNode cn, boolean apply) {
        MethodNode existing = findMethod(cn, DEL_METHOD, DEL_DESC);
        if (existing != null && hasSubscribeEvent(existing) && referencesField(existing, DEL_BLOCKS, "QUARTZ_CABINET")
            && referencesField(existing, DEL_BLOCKS, "BASALT_CABINET")
            && referencesField(existing, FD_BET, "CABINET")) {
            return Collections.emptyList();
        }
        if (apply) {
            if (existing != null) {
                cn.methods.remove(existing);
            }
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, DEL_METHOD, DEL_DESC, null, null);
            m.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true).visitEnd();

            LabelNode done = new LabelNode();
            // BlockEntityType<?> cabinet = (BlockEntityType<?>) ModBlockEntityTypes.CABINET.get();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, FD_BET, "CABINET", "Ljava/util/function/Supplier;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BET));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));

            // event.modify(cabinet, new Block[] { (Block) QUARTZ_CABINET.get(), (Block) BASALT_CABINET.get() });
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ICONST_2));
            m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, BLOCK));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DEL_BLOCKS, "QUARTZ_CABINET", "L" + DEFERRED_HOLDER + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEFERRED_HOLDER, "get", "()Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DEL_BLOCKS, "BASALT_CABINET", "L" + DEFERRED_HOLDER + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEFERRED_HOLDER, "get", "()Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
            m.instructions.add(new InsnNode(Opcodes.AASTORE));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BET_ADD_EVENT, "modify", "(L" + BET + ";[L" + BLOCK + ";)V", false));

            m.instructions.add(done);
            m.instructions.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[] {DEL_MOD_EVENTS, BET_ADD_EVENT},
                0,
                new Object[0]
            ));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 0;
            m.maxLocals = 3;
            cn.methods.add(m);
        }
        return List.of("DELIGHTFUL_ADD_CABINET_BLOCKS");
    }

    // --- Fix 2: BuildingGadgets2 ScrollingMaterialList.sort() ---
    private static List<String> patchBg2(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "sort", "()V");
        if (m == null) {
            throw new IllegalStateException("Method not found: " + BG2_SML + ".sort()V");
        }
        if (callsMethod(m, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V")
            && callsMethod(m, BG2_SML, "replaceEntries", "(Ljava/util/Collection;)V")) {
            return Collections.emptyList();
        }
        if (!callsMethod(m, "java/util/List", "sort", "(Ljava/util/Comparator;)V")) {
            throw new IllegalStateException("Unexpected ScrollingMaterialList.sort() body; refusing to overwrite.");
        }
        if (apply) {
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;

            LabelNode done = new LabelNode();

            // List current = this.children();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BG2_SML, "children", "()Ljava/util/List;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // if (current == null || current.size() <= 1) return;
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, done));

            // Entry selected = this.getSelected();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BG2_SML, "getSelected", "()L" + ASL_ENTRY + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // ArrayList copy = new ArrayList(current);
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

            // copy.sort(this.sortingMode.getComparator());
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, BG2_SML, "sortingMode", "L" + BG2_SORT_MODES + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BG2_SORT_MODES, "getComparator", "()Ljava/util/Comparator;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "sort", "(Ljava/util/Comparator;)V", true));

            // this.replaceEntries(copy);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BG2_SML, "replaceEntries", "(Ljava/util/Collection;)V", false));

            // if (selected != null) this.setSelected(selected);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BG2_SML, "setSelected", "(L" + ASL_ENTRY + ";)V", false));

            m.instructions.add(done);
            m.instructions.add(new FrameNode(
                Opcodes.F_FULL,
                1,
                new Object[] {BG2_SML},
                0,
                new Object[0]
            ));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 0;
            m.maxLocals = 4;
        }
        return List.of("BG2_SCROLLING_LIST_COPY_SORT");
    }

    // --- Fix 3: CompactMekanismMachinesPlus TileEntityCompactSPS ---
    private static List<String> patchCmmp(ClassNode cn, boolean apply) {
        String desc = "(L" + MEK_LISTENER + ";)Lmekanism/common/capabilities/holder/single/ISingleContainerHolder;";
        MethodNode m = findMethod(cn, "getInitialEnergyContainer", desc);
        if (m == null) {
            throw new IllegalStateException("Method not found: " + CMMP_SPS + ".getInitialEnergyContainer" + desc);
        }
        String oldInputDesc = "(L" + MEK_TILE + ";L" + MEK_LISTENER + ";)L" + MEK_MEC + ";";
        String newInputDesc = "(Ljava/util/function/LongSupplier;L" + MEK_LISTENER + ";)L" + MEK_VCEC + ";";
        String validateDesc = "(L" + MEK_TILE + ";)L" + MEK_AES + ";";

        if (callsMethod(m, MEK_AES, "validateBlock", validateDesc)
            && callsMethod(m, MEK_VCEC, "input", newInputDesc)
            && !callsMethod(m, MEK_MEC, "input", oldInputDesc)) {
            return Collections.emptyList();
        }
        MethodInsnNode target = null;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && MEK_MEC.equals(mi.owner)
                && "input".equals(mi.name)
                && oldInputDesc.equals(mi.desc)) {
                target = mi;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("MachineEnergyContainer.input not found in " + CMMP_SPS);
        }
        AbstractInsnNode prev1 = prevReal(target);
        AbstractInsnNode prev0 = prevReal(prev1);
        if (!(prev0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)
            || !(prev1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1)) {
            throw new IllegalStateException("Unexpected stack args before MachineEnergyContainer.input in " + CMMP_SPS);
        }
        if (apply) {
            m.instructions.insert(prev0, new MethodInsnNode(
                Opcodes.INVOKESTATIC, MEK_AES, "validateBlock", validateDesc, false
            ));
            m.instructions.set(target, new MethodInsnNode(
                Opcodes.INVOKESTATIC, MEK_VCEC, "input", newInputDesc, false
            ));
        }
        return List.of("CMMP_SPS_VARIABLE_ENERGY_CONTAINER");
    }

    // --- Fix 4: Mekanism TileEntityPersonalChest ---
    private static List<String> patchMekanism(ClassNode cn, boolean apply) {
        List<String> notes = new ArrayList<>();
        for (String mname : List.of("onOpen", "onClose")) {
            MethodNode m = findMethod(cn, mname, "(L" + MC_LEVEL + ";L" + MC_POS + ";L" + MC_STATE + ";)V");
            if (m == null) {
                throw new IllegalStateException("Method not found: " + MEK_PCHEST + "." + mname);
            }
            MethodInsnNode oldCall = null;
            boolean already = false;
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && PLAY_SOUND_DESC.equals(mi.desc)) {
                    if (MC_CHEST_BE.equals(mi.owner) && "playSound".equals(mi.name)) {
                        oldCall = mi;
                    } else if (MEK_PCHEST.equals(mi.owner) && PLAY_SOUND_HELPER.equals(mi.name)) {
                        already = true;
                    }
                }
            }
            if (!already) {
                if (oldCall == null) {
                    throw new IllegalStateException("ChestBlockEntity.playSound not found in " + MEK_PCHEST + "." + mname);
                }
                notes.add("MEK_PCHEST_" + mname.toUpperCase(Locale.ROOT));
                if (apply) {
                    m.instructions.set(oldCall, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, MEK_PCHEST, PLAY_SOUND_HELPER, PLAY_SOUND_DESC, false
                    ));
                }
            }
        }
        MethodNode helper = findMethod(cn, PLAY_SOUND_HELPER, PLAY_SOUND_DESC);
        String levelPlayDesc = "(L" + MC_ENTITY + ";DDDL" + MC_SOUND + ";L" + MC_SOUND_SRC + ";FF)V";
        if (helper == null || !callsMethod(helper, MC_LEVEL, "playSound", levelPlayDesc)) {
            notes.add("MEK_PCHEST_PLAY_SOUND_HELPER");
            if (apply) {
                if (helper != null) {
                    cn.methods.remove(helper);
                }
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    PLAY_SOUND_HELPER,
                    PLAY_SOUND_DESC,
                    null,
                    null
                );
                LabelNode ret = new LabelNode();
                // if (level == null || pos == null || sound == null) return;
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));

                // level.playSound(null, pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5,
                //                 sound, SoundSource.BLOCKS, 0.5F, level.getRandom().nextFloat() * 0.1F + 0.9F);
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_POS, "getX", "()I", false));
                h.instructions.add(new InsnNode(Opcodes.I2D));
                h.instructions.add(new LdcInsnNode(0.5d));
                h.instructions.add(new InsnNode(Opcodes.DADD));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_POS, "getY", "()I", false));
                h.instructions.add(new InsnNode(Opcodes.I2D));
                h.instructions.add(new LdcInsnNode(0.5d));
                h.instructions.add(new InsnNode(Opcodes.DADD));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_POS, "getZ", "()I", false));
                h.instructions.add(new InsnNode(Opcodes.I2D));
                h.instructions.add(new LdcInsnNode(0.5d));
                h.instructions.add(new InsnNode(Opcodes.DADD));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MC_SOUND_SRC, "BLOCKS", "L" + MC_SOUND_SRC + ";"));
                h.instructions.add(new LdcInsnNode(0.5f));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_LEVEL, "getRandom", "()L" + MC_RANDOM + ";", false));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MC_RANDOM, "nextFloat", "()F", true));
                h.instructions.add(new LdcInsnNode(0.1f));
                h.instructions.add(new InsnNode(Opcodes.FMUL));
                h.instructions.add(new LdcInsnNode(0.9f));
                h.instructions.add(new InsnNode(Opcodes.FADD));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_LEVEL, "playSound", levelPlayDesc, false));

                h.instructions.add(ret);
                h.instructions.add(new FrameNode(
                    Opcodes.F_FULL,
                    4,
                    new Object[] {MC_LEVEL, MC_POS, MC_STATE, MC_SOUND},
                    0,
                    new Object[0]
                ));
                h.instructions.add(new InsnNode(Opcodes.RETURN));
                h.maxStack = 0;
                h.maxLocals = 4;
                cn.methods.add(h);
            }
        }
        return notes;
    }

    // --- Helpers ---
    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn == null ? null : insn.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LINE || p.getType() == AbstractInsnNode.LABEL || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasSubscribeEvent(MethodNode mn) {
        if (mn.visibleAnnotations == null) {
            return false;
        }
        for (AnnotationNode an : mn.visibleAnnotations) {
            if ("Lnet/neoforged/bus/api/SubscribeEvent;".equals(an.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean referencesField(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && owner.equals(fi.owner) && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[16384];
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                try (InputStream is = zf.getInputStream(e)) {
                    while (is.read(buf) >= 0) {
                        // verify stream + CRC
                    }
                }
            }
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) {
            return false;
        }
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) {
                continue;
            }
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) {
                    continue;
                }
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) {
                    continue;
                }
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable.")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in required:
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in required):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(mods_dir: Path) -> None:
    for name in TARGET_JARS:
        jp = mods_dir / name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                raise RuntimeError(f"CORRUPT_ZIP: {name} -> {bad}")


def run_asm_tool(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2f_blocks_a_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2fBlocksAAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2fBlocksAAsmPatcher", mode, str(mods_dir)],
            check=False,
        )
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2f-A block/GUI crash patcher (delightful, buildinggadgets2, CMMP, Mekanism-Suite)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    mods_dir = Path(args.apply if args.apply else args.check)
    if not mods_dir.is_dir():
        print(f"MISSING_DIR: {mods_dir}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, mods_dir, args.asm_dir)
    if rc != 0:
        return rc
    if mode == "check":
        verify_zip_integrity(mods_dir)
        dt = time.monotonic() - t0
        print(f"Checked {len(TARGET_JARS)}/{len(TARGET_JARS)} jars in {mods_dir}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
