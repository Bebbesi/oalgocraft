#!/usr/bin/env python3
"""Swarm Phase 2g Powah cable menu patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  Powah-26.4.0-alpha.jar

Note on Sophisticated-Suite-26.4.jar (sophisticatedcore / sophisticatedstorage):
  Audited alongside Powah in Run B6. All 7/7 sophisticatedstorage MenuProviders
  override writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)
  matching NeoForge 26.4 IMenuProviderExtension, buffer read/write layouts match 1:1,
  and both LimitedBarrelScreen and StorageScreen opened cleanly in Run B6. The 4 Run B6
  missing/incorrect BlockEntity rows (storage, tank, decoration_table, limited_barrel)
  were caused by the Run B6 playtest harness omitting Block.UPDATE_CLIENTS on teardown
  without a client-BE sync barrier. Therefore Sophisticated-Suite-26.4.jar is NOT modified.

Root cause in Powah-26.4.0-alpha.jar (powah:cable):
  1. `owmii.powah.block.cable.CableBlock.getHitSide(Vec3, BlockPos)` returns
     `Optional.empty()` for the center cube [0.4, 0.6]^3 (including `Vec3.atCenterOf`)
     and exact 0.0/1.0/0.4/0.6 boundary coordinates (such as the outer tip faces of
     `MULTIPART` arms).
  2. `CableBlock.useWithoutItem` (L139) checks:
         if (hitSide.isPresent() && !canConnectEnergy(world, pos, hitSide.get()))
             return InteractionResult.FAIL;
     When `hitSide` is empty, it falls through to `PowahBaseBlock.useWithoutItem`, which
     calls `CableBlock.getContainer` (returning `new CableMenu(...)`) and opens the menu.
  3. `CableBlock.additionalGuiData` (L158) calls
         getHitSide(...).ifPresent(side -> buffer.writeInt(side.get3DDataValue()));
     writing 0 extra bytes when empty (total 8-byte BlockPos payload).
  4. `CableMenu.<init>(int, Inventory, FriendlyByteBuf)` (L14) unconditionally calls
     `buffer.readInt()` after reading the 8-byte BlockPos, throwing
     `IndexOutOfBoundsException: readerIndex(8) + length(4) exceeds writerIndex(8)`,
     which causes NeoForge's `ClientPayloadHandler` to disconnect the client.

Fix (2 classes in Powah-26.4.0-alpha.jar):
  1. `owmii/powah/block/cable/CableBlock.class`:
     - `useWithoutItem`: flip `if (hitSide.isPresent() && !canConnectEnergy(...))` to
       `if (hitSide.isEmpty() || !canConnectEnergy(...))` so empty `hitSide` returns
       `InteractionResult.FAIL` without opening a bogus server-side `CableMenu` or
       sending an `AdvancedOpenScreenPayload`.
     - `additionalGuiData`: replace `getHitSide(...).ifPresent(...)` with
       `buffer.writeInt(getHitSide(...).orElse(Direction.NORTH).get3DDataValue())` so
       any direct call always emits the full 12-byte wire format matching `CableMenu`'s
       default `Direction.NORTH`.
  2. `owmii/powah/inventory/CableMenu.class`:
     - `<init>(int, Inventory, FriendlyByteBuf)`: guard `buffer.readInt()` with
       `if (buffer.isReadable(4))`, preserving the already-initialized `Direction.NORTH`
       field if a short 8-byte payload ever arrives.

Preserves `ZipEntry.STORED` + CRC32 + size on existing `STORED` entries and dirs, uses
explicit `DEFLATE` level 6 for compressed entries, uses `ClassWriter.COMPUTE_MAXS` with
explicit stack map frames (never `COMPUTE_FRAMES`), validates modified bytecode with
`CheckClassAdapter(..., true)`, verifies full stream/CRC before `8x500ms` atomic
replace, and checks `zipfile.ZipFile.testzip()`.

Usage:
    python port/tools/patch_swarm_p2g_powah_soph_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2g_powah_soph_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TARGET_JAR = "Powah-26.4.0-alpha.jar"

_LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(_LOCAL_APP_DATA / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\java.exe",
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\javac.exe",
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(_LOCAL_APP_DATA / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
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

public final class SwarmP2gPowahAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    private static final String CABLE_BLOCK = "owmii/powah/block/cable/CableBlock";
    private static final String CABLE_BLOCK_ENTRY = CABLE_BLOCK + ".class";
    private static final String BASE_ENERGY_BLOCK = "owmii/powah/lib/block/PowahBaseEnergyBlock";
    private static final String CABLE_MENU = "owmii/powah/inventory/CableMenu";
    private static final String CABLE_MENU_ENTRY = CABLE_MENU + ".class";

    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String BLOCK_HIT_RESULT = "net/minecraft/world/phys/BlockHitResult";
    private static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";
    private static final String INTERACTION_RESULT_FAIL = "net/minecraft/world/InteractionResult$Fail";
    private static final String FRIENDLY_BYTE_BUF = "net/minecraft/network/FriendlyByteBuf";
    private static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String OPTIONAL = "java/util/Optional";

    private static final String USE_WITHOUT_ITEM_DESC =
            "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + PLAYER
                    + ";L" + BLOCK_HIT_RESULT + ";)L" + INTERACTION_RESULT + ";";
    private static final String ADDITIONAL_GUI_DATA_DESC =
            "(L" + FRIENDLY_BYTE_BUF + ";L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS
                    + ";L" + PLAYER + ";L" + BLOCK_HIT_RESULT + ";)V";
    private static final String CABLE_MENU_INIT_DESC =
            "(IL" + INVENTORY + ";L" + FRIENDLY_BYTE_BUF + ";)V";

    private enum Status {
        ALREADY_PATCHED,
        NEEDS_PATCH,
        PATCHED
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2gPowahAsmPatcher <apply|check> <jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        int issues = processJar(Path.of(args[1]), apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        byte[] cableBlockBytes;
        byte[] cableMenuBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry cb = zf.getEntry(CABLE_BLOCK_ENTRY);
            ZipEntry cm = zf.getEntry(CABLE_MENU_ENTRY);
            if (cb == null || cm == null) {
                throw new IllegalStateException("Missing expected Powah class entry in " + fname);
            }
            cableBlockBytes = readAll(zf.getInputStream(cb));
            cableMenuBytes = readAll(zf.getInputStream(cm));
        }

        List<String> issues = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        // 1. CableBlock.class
        ClassNode cbNode = new ClassNode(ASM_API);
        new ClassReader(cableBlockBytes).accept(cbNode, 0);
        MethodNode useMethod = findMethod(cbNode, "useWithoutItem", USE_WITHOUT_ITEM_DESC);
        MethodNode guiMethod = findMethod(cbNode, "additionalGuiData", ADDITIONAL_GUI_DATA_DESC);
        if (useMethod == null) {
            throw new IllegalStateException("Missing CableBlock.useWithoutItem");
        }
        if (guiMethod == null) {
            throw new IllegalStateException("Missing CableBlock.additionalGuiData");
        }
        Status useStatus = handleUseWithoutItem(useMethod, apply);
        Status guiStatus = handleAdditionalGuiData(guiMethod, apply);
        if (useStatus == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: CableBlock.useWithoutItem allows empty hitSide to open menu");
        }
        if (guiStatus == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: CableBlock.additionalGuiData omits side int when hitSide is empty");
        }
        if (apply && (useStatus == Status.PATCHED || guiStatus == Status.PATCHED)) {
            byte[] out = writeAndCheck(cbNode, CABLE_BLOCK_ENTRY);
            replacements.put(CABLE_BLOCK_ENTRY, out);
        }

        // 2. CableMenu.class
        ClassNode cmNode = new ClassNode(ASM_API);
        new ClassReader(cableMenuBytes).accept(cmNode, 0);
        MethodNode initMethod = findMethod(cmNode, "<init>", CABLE_MENU_INIT_DESC);
        if (initMethod == null) {
            throw new IllegalStateException("Missing CableMenu.<init>(int, Inventory, FriendlyByteBuf)");
        }
        Status initStatus = handleCableMenuInit(initMethod, apply);
        if (initStatus == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: CableMenu.<init> reads side int without isReadable(4) guard");
        }
        if (apply && initStatus == Status.PATCHED) {
            byte[] out = writeAndCheck(cmNode, CABLE_MENU_ENTRY);
            replacements.put(CABLE_MENU_ENTRY, out);
        }

        if (!apply) {
            for (String issue : issues) {
                System.out.println(issue);
            }
            System.out.println("CHECK_SUMMARY jar=" + fname
                    + " useWithoutItem=" + useStatus
                    + " additionalGuiData=" + guiStatus
                    + " cableMenuInit=" + initStatus
                    + " issues=" + issues.size());
            return issues.size();
        }

        if (replacements.isEmpty()) {
            System.out.println("APPLY_SUMMARY jar=" + fname + " changed=0 (already patched)");
            return 0;
        }

        rewriteJar(jarPath, replacements);
        System.out.println("APPLY_SUMMARY jar=" + fname
                + " changed=" + replacements.size()
                + " useWithoutItem=" + useStatus
                + " additionalGuiData=" + guiStatus
                + " cableMenuInit=" + initStatus);
        return 0;
    }

    private static Status handleUseWithoutItem(MethodNode mn, boolean apply) {
        MethodInsnNode isPresent = null;
        JumpInsnNode ifeq = null;
        FieldInsnNode getFail = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && OPTIONAL.equals(mi.owner)
                    && "isPresent".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi.getNext());
                if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    isPresent = mi;
                    ifeq = ji;
                }
            }
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && INTERACTION_RESULT.equals(fi.owner)
                    && "FAIL".equals(fi.name)
                    && ("L" + INTERACTION_RESULT_FAIL + ";").equals(fi.desc)) {
                AbstractInsnNode next = nextReal(fi.getNext());
                if (next != null && next.getOpcode() == Opcodes.ARETURN) {
                    getFail = fi;
                }
            }
        }
        if (isPresent == null || ifeq == null || getFail == null) {
            throw new IllegalStateException("Unexpected bytecode in CableBlock.useWithoutItem");
        }

        AbstractInsnNode targetReal = nextReal(ifeq.label);
        if (targetReal == getFail) {
            return Status.ALREADY_PATCHED;
        }

        // Verify original target is the super.useWithoutItem tail (ALOAD 0 ... INVOKESPECIAL).
        boolean pointsToSuper = false;
        if (targetReal instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
            for (AbstractInsnNode k = targetReal; k != null; k = nextReal(k.getNext())) {
                if (k instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && BASE_ENERGY_BLOCK.equals(mi.owner)
                        && "useWithoutItem".equals(mi.name)
                        && USE_WITHOUT_ITEM_DESC.equals(mi.desc)) {
                    pointsToSuper = true;
                    break;
                }
            }
        }
        if (!pointsToSuper) {
            throw new IllegalStateException("Unexpected IFEQ target in CableBlock.useWithoutItem");
        }

        if (!apply) {
            return Status.NEEDS_PATCH;
        }

        LabelNode superLabel = ifeq.label;
        LabelNode failLabel = new LabelNode();
        Object[] fullLocals = new Object[]{
                CABLE_BLOCK, BLOCK_STATE, LEVEL, BLOCK_POS, PLAYER, BLOCK_HIT_RESULT, OPTIONAL
        };

        InsnList failPrefix = new InsnList();
        failPrefix.add(failLabel);
        failPrefix.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals.clone(), 0, new Object[]{}));
        mn.instructions.insertBefore(getFail, failPrefix);

        // Normalize the existing frame at superLabel to F_FULL so adding a prior frame cannot
        // corrupt F_APPEND / F_SAME relative delta compression.
        FrameNode existingSuperFrame = findFrameAtLabel(superLabel);
        if (existingSuperFrame != null) {
            mn.instructions.set(
                    existingSuperFrame,
                    new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals.clone(), 0, new Object[]{})
            );
        } else {
            mn.instructions.insert(
                    superLabel,
                    new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals.clone(), 0, new Object[]{})
            );
        }

        ifeq.label = failLabel;
        return Status.PATCHED;
    }

    private static Status handleAdditionalGuiData(MethodNode mn, boolean apply) {
        boolean hasOrElse = false;
        boolean hasWriteInt = false;
        MethodInsnNode getHitSide = null;
        MethodInsnNode ifPresent = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && CABLE_BLOCK.equals(mi.owner)
                        && "getHitSide".equals(mi.name)
                        && ("(L" + VEC3 + ";L" + BLOCK_POS + ";)L" + OPTIONAL + ";").equals(mi.desc)) {
                    getHitSide = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && OPTIONAL.equals(mi.owner)
                        && "ifPresent".equals(mi.name)
                        && "(Ljava/util/function/Consumer;)V".equals(mi.desc)) {
                    ifPresent = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && OPTIONAL.equals(mi.owner)
                        && "orElse".equals(mi.name)
                        && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    hasOrElse = true;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && FRIENDLY_BYTE_BUF.equals(mi.owner)
                        && "writeInt".equals(mi.name)
                        && ("(I)L" + FRIENDLY_BYTE_BUF + ";").equals(mi.desc)) {
                    hasWriteInt = true;
                }
            }
        }

        if (getHitSide != null && ifPresent == null && hasOrElse && hasWriteInt) {
            return Status.ALREADY_PATCHED;
        }
        if (getHitSide == null || ifPresent == null) {
            throw new IllegalStateException("Unexpected bytecode in CableBlock.additionalGuiData");
        }

        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        AbstractInsnNode s1 = nextReal(getHitSide.getNext());
        AbstractInsnNode s2 = s1 != null ? nextReal(s1.getNext()) : null;
        if (!(first instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 6)
                || !(s1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1)
                || !(s2 instanceof InvokeDynamicInsnNode)
                || nextReal(s2.getNext()) != ifPresent) {
            throw new IllegalStateException("Unexpected instruction layout in CableBlock.additionalGuiData");
        }

        if (!apply) {
            return Status.NEEDS_PATCH;
        }

        // Push buffer before `getHitSide(result.getLocation(), pos)`.
        mn.instructions.insertBefore(first, new VarInsnNode(Opcodes.ALOAD, 1));

        // Replace `aload 1; invokedynamic; invokevirtual Optional.ifPresent` with
        // `.orElse(Direction.NORTH).get3DDataValue()` followed by `buffer.writeInt(...)` + `pop`.
        InsnList repl = new InsnList();
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, DIRECTION, "NORTH", "L" + DIRECTION + ";"));
        repl.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, DIRECTION));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "get3DDataValue", "()I", false));
        repl.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, FRIENDLY_BYTE_BUF, "writeInt", "(I)L" + FRIENDLY_BYTE_BUF + ";", false));
        repl.add(new InsnNode(Opcodes.POP));

        mn.instructions.insertBefore(s1, repl);
        mn.instructions.remove(s1);
        mn.instructions.remove(s2);
        mn.instructions.remove(ifPresent);
        return Status.PATCHED;
    }

    private static Status handleCableMenuInit(MethodNode mn, boolean apply) {
        FieldInsnNode defaultSidePut = null;
        MethodInsnNode readInt = null;
        FieldInsnNode readSidePut = null;
        boolean hasIsReadableGuard = false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && FRIENDLY_BYTE_BUF.equals(mi.owner)
                    && "isReadable".equals(mi.name)
                    && "(I)Z".equals(mi.desc)) {
                hasIsReadableGuard = true;
            }
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && FRIENDLY_BYTE_BUF.equals(mi.owner)
                    && "readInt".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                readInt = mi;
            }
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && CABLE_MENU.equals(fi.owner)
                    && "side".equals(fi.name)
                    && ("L" + DIRECTION + ";").equals(fi.desc)) {
                if (readInt == null) {
                    defaultSidePut = fi;
                } else {
                    readSidePut = fi;
                }
            }
        }

        if (defaultSidePut == null || readInt == null || readSidePut == null) {
            throw new IllegalStateException("Unexpected bytecode in CableMenu.<init>");
        }
        if (hasIsReadableGuard) {
            return Status.ALREADY_PATCHED;
        }

        AbstractInsnNode loadThis = nextReal(defaultSidePut.getNext());
        AbstractInsnNode loadBuf = loadThis != null ? nextReal(loadThis.getNext()) : null;
        AbstractInsnNode ret = nextReal(readSidePut.getNext());
        if (!(loadThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0)
                || !(loadBuf instanceof VarInsnNode vb && vb.getOpcode() == Opcodes.ALOAD && vb.var == 3)
                || nextReal(loadBuf.getNext()) != readInt
                || ret == null || ret.getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Unexpected readInt sequence in CableMenu.<init>");
        }

        if (!apply) {
            return Status.NEEDS_PATCH;
        }

        LabelNode doneLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new InsnNode(Opcodes.ICONST_4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRIENDLY_BYTE_BUF, "isReadable", "(I)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, doneLabel));
        mn.instructions.insertBefore(loadThis, guard);

        // Must use F_FULL (not F_SAME) inside <init> because slot 0 transitioned from
        // UNINITIALIZED_THIS to owmii/powah/inventory/CableMenu after super(...).
        Object[] fullLocals = new Object[]{
                CABLE_MENU, Opcodes.INTEGER, INVENTORY, FRIENDLY_BYTE_BUF
        };
        InsnList suffix = new InsnList();
        suffix.add(doneLabel);
        suffix.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals, 0, new Object[]{}));
        mn.instructions.insertBefore(ret, suffix);
        return Status.PATCHED;
    }

    private static byte[] writeAndCheck(ClassNode cn, String entryName) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // Structural + frame syntax check without full classpath hierarchy resolution.
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        System.out.println("CHECK_CLASS_OK " + entryName + " (" + bytes.length + " B)");
        return bytes;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static FrameNode findFrameAtLabel(LabelNode label) {
        for (AbstractInsnNode n = label.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                return fn;
            }
            if (n.getOpcode() >= 0) {
                return null;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".p2gpowah.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean strippedSig = false;
                Enumeration<? extends ZipEntry> en = zf.entries();
                List<ZipEntry> entries = new ArrayList<>();
                while (en.hasMoreElements()) {
                    ZipEntry e = en.nextElement();
                    if (isSignatureFile(e.getName())) {
                        strippedSig = true;
                        continue;
                    }
                    entries.add(e);
                }
                for (ZipEntry e : entries) {
                    String name = e.getName();
                    byte[] data = replacements.containsKey(name)
                            ? replacements.get(name)
                            : readAll(zf.getInputStream(e));
                    if (strippedSig && "META-INF/MANIFEST.MF".equalsIgnoreCase(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, e.getMethod(), e.getTime());
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
        } catch (Throwable t) {
            try {
                Files.deleteIfExists(tmp);
            } catch (IOException ignored) {
            }
            throw t;
        }
    }

    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[16384];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify full stream + CRC32
                    }
                }
            }
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time)
            throws IOException {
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
    raise FileNotFoundError(f"Could not locate `{name}` executable")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots = [asm_dir] if asm_dir else list(DEFAULT_ASM_ROOTS)
    needed = ("asm", "asm-tree", "asm-util", "asm-analysis", "asm-commons")
    picked: dict[str, Path] = {}
    for root_str in roots:
        root = Path(root_str)
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("*.jar")):
            stem = jar.stem
            if stem.endswith(("-sources", "-javadoc")):
                continue
            for prefix in needed:
                if stem.startswith(prefix + "-") and stem[len(prefix) + 1 :][:1].isdigit():
                    picked[prefix] = jar
    missing = [p for p in needed if p not in picked]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars {missing} under {roots}")
    return [str(picked[p]) for p in needed]


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Zip integrity failure in {jar_path.name}: bad member {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)

    with tempfile.TemporaryDirectory(prefix="p2g_powah_") as tmpdir:
        tmp = Path(tmpdir)
        src = tmp / "SwarmP2gPowahAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            sys.stderr.write(comp.stderr)
            raise RuntimeError(f"javac failed with rc={comp.returncode}")

        run_cp = os.pathsep.join([str(tmp), *asm_jars])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2gPowahAsmPatcher", mode, str(jar_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_file():
        return p
    return p / TARGET_JAR


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch Powah cable menu empty-hitSide crash (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to mods dir (or Powah jar)")
    group.add_argument("--check", metavar="MODS_DIR", help="Check mods dir (or Powah jar) without modifying")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM directory")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    jar_path = resolve_target(args.apply or args.check)
    if not jar_path.is_file():
        sys.stderr.write(f"ERROR: Target jar not found: {jar_path}\n")
        return 2

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc == 0 and mode == "apply":
        verify_zip_integrity(jar_path)
    elapsed = time.monotonic() - t0
    print(f"DONE mode={mode} rc={rc} elapsed={elapsed:.2f}s")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
