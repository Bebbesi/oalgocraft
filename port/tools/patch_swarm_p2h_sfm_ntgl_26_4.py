#!/usr/bin/env python3
"""Swarm Phase 2h-2 SFM & NTGL missing writeClientSideData / null-buf patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jars:
  1. Super Factory Manager (SFM)-MC26.4-4.34.0.jar
  2. ntgl-26.4-3.1.8.jar

Root causes (NeoForge 26.4 removed 2-arg ServerPlayer.openMenu(MenuProvider, Consumer);
ServerPlayer.openMenu(MenuProvider) calls IMenuProviderExtension.writeClientSideData and
sends a plain ClientboundOpenScreenPacket with no buffer when 0 bytes are written):

  SFM (all 2 registered MenuTypes audited):
  1. ManagerBlockEntity (covers sfm:manager and TunnelledManagerBlockEntity /
     sfm:tunnelled_manager; Run B7 L16):
     - Extends BaseContainerBlockEntity (MenuProvider) without overriding
       writeClientSideData. ManagerBlock.openMenu calls player.openMenu(manager) ->
       0 bytes -> ClientboundOpenScreenPacket -> SFMMenus$1.create(id, inv) falls back
       to ClientRayCastHelpers.getLookBlockEntity() and then delegates to
       ExtendedMenuSupplier.create(id, inv, null) -> NPE at ManagerContainerMenu.<init>:91.
     - Fix: add writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)
       delegating to existing ManagerContainerMenu.encode(this, buf) (matches <init> 1:1).
  2. TestBarrelTank (sibling bug — sfm:test_barrel_tank):
     - TestBarrelTankBlockEntity lacked writeClientSideData AND
       TestBarrelTankBlock.useWithoutItem wrapped it in SimpleMenuProvider (0 bytes).
     - TestBarrelTankContainerMenu.encode (0 callers in jar) wrote an extra 8-byte
       long that TestBarrelTankContainerMenu(int, Inventory, RegistryFriendlyByteBuf)
       never reads, and both encode and <init> used FluidStack.STREAM_CODEC (throws on
       empty tanks) instead of FluidStack.OPTIONAL_STREAM_CODEC (writes VarInt(0) = 1 B).
     - Fix: rewrite TestBarrelTankContainerMenu.encode to encode displayedFluid(be) via
       FluidStack.OPTIONAL_STREAM_CODEC; switch TestBarrelTankContainerMenu.<init> to
       FluidStack.OPTIONAL_STREAM_CODEC; add writeClientSideData on
       TestBarrelTankBlockEntity calling TestBarrelTankContainerMenu.encode(this, buf);
       pass blockEntity directly to player.openMenu(blockEntity) in
       TestBarrelTankBlock.useWithoutItem (removing the SimpleMenuProvider wrapper).

  NTGL (all 4 registered MenuTypes audited; EXAMPLE_CHASSIS_MENU already wraps with
  WearableChassis$1.writeClientSideData and EXAMPLE_STATION_MENU ignores buf):
  1. WorkbenchBlockEntity (ntgl:workbench; Run B7 L1):
     - Sole IStorageBlock (MenuProvider) implementation; lacked writeClientSideData.
       WorkbenchBlock.useWithoutItem calls player.openMenu(be) -> 0 bytes ->
       NtglContainers.lambda$static$0(id, inv, null) -> NPE at data.readBlockPos():27.
     - Fix: add writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)
       calling buf.writeBlockPos(this.getBlockPos()).
  2. AttachmentContainer & ServerPlayHandler.handleAttachments (sibling bug —
     ntgl:attachments, triggered by attachment keybind incl. Shift+key for OFF_HAND):
     - ServerPlayHandler.handleAttachments passed SimpleMenuProvider (0 bytes) ->
       AttachmentContainer(id, inv, null) -> NPE at data.isReadable():37.
     - Fix: emit top-level package-private MenuProvider helper
       com/nukateam/ntgl/common/network/OalgoAttachmentMenuProvider encoding weapon via
       ItemStack.OPTIONAL_STREAM_CODEC and use it in ServerPlayHandler.handleAttachments
       (preserving OFF_HAND support); also guard AttachmentContainer.<init> with
       `data != null && data.isReadable()` against any direct null-buffer open.

Preserves ZipEntry.STORED + exact CRC32 + size on existing STORED entries (including both
nested Jar-in-Jar archives: antlr4-runtime-4.13.1.jar and
sable-companion-common-1.21.1-1.6.0.jar) and dirs, uses explicit DEFLATE level 6,
ClassWriter.COMPUTE_MAXS with explicit/preserved stack map frames (never COMPUTE_FRAMES),
CheckClassAdapter(..., true), full stream/CRC verify before 8x500ms atomic replace, and
zipfile.ZipFile.testzip().

Usage:
    python port/tools/patch_swarm_p2h_sfm_ntgl_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2h_sfm_ntgl_26_4.py --check <mods_dir> [--asm-dir <path>]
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

SFM_JAR = "Super Factory Manager (SFM)-MC26.4-4.34.0.jar"
NTGL_JAR = "ntgl-26.4-3.1.8.jar"
TARGET_JARS: tuple[str, ...] = (SFM_JAR, NTGL_JAR)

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

public final class SwarmP2hSfmNtglAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    // Shared MC / NeoForge internal names
    private static final String ABSTRACT_CONTAINER_MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String REGISTRY_FRIENDLY_BYTE_BUF = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String FRIENDLY_BYTE_BUF = "net/minecraft/network/FriendlyByteBuf";
    private static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String MENU_PROVIDER = "net/minecraft/world/MenuProvider";
    private static final String SIMPLE_MENU_PROVIDER = "net/minecraft/world/SimpleMenuProvider";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String MUTABLE_COMPONENT = "net/minecraft/network/chat/MutableComponent";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_HIT_RESULT = "net/minecraft/world/phys/BlockHitResult";
    private static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";
    private static final String INTERACTION_HAND = "net/minecraft/world/InteractionHand";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String STREAM_CODEC = "net/minecraft/network/codec/StreamCodec";
    private static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";

    private static final String WRITE_CSD_NAME = "writeClientSideData";
    private static final String WRITE_CSD_DESC =
            "(L" + ABSTRACT_CONTAINER_MENU + ";L" + REGISTRY_FRIENDLY_BYTE_BUF + ";)V";

    // SFM
    private static final String SFM_MANAGER_BE = "ca/teamdman/sfm/common/blockentity/ManagerBlockEntity";
    private static final String SFM_MANAGER_MENU = "ca/teamdman/sfm/common/containermenu/ManagerContainerMenu";
    private static final String SFM_TBT_BE = "ca/teamdman/sfm/common/blockentity/TestBarrelTankBlockEntity";
    private static final String SFM_TBT_BLOCK = "ca/teamdman/sfm/common/block/TestBarrelTankBlock";
    private static final String SFM_TBT_MENU = "ca/teamdman/sfm/common/containermenu/TestBarrelTankContainerMenu";
    private static final String USE_WITHOUT_ITEM_DESC =
            "(L" + BLOCK_STATE + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + PLAYER
                    + ";L" + BLOCK_HIT_RESULT + ";)L" + INTERACTION_RESULT + ";";

    // NTGL
    private static final String NTGL_WORKBENCH_BE = "com/nukateam/ntgl/common/foundation/blockentity/WorkbenchBlockEntity";
    private static final String NTGL_ATTACHMENT_MENU = "com/nukateam/ntgl/common/foundation/container/AttachmentContainer";
    private static final String NTGL_SERVER_PLAY = "com/nukateam/ntgl/common/network/ServerPlayHandler";
    private static final String NTGL_ATTACHMENT_MP = "com/nukateam/ntgl/common/network/OalgoAttachmentMenuProvider";

    private enum Status {
        ALREADY_PATCHED,
        NEEDS_PATCH,
        PATCHED
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: SwarmP2hSfmNtglAsmPatcher <apply|check> <sfm|ntgl> <jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        String kind = args[1];
        Path jarPath = Path.of(args[2]);
        int issues;
        if ("sfm".equals(kind)) {
            issues = processSfm(jarPath, apply);
        } else if ("ntgl".equals(kind)) {
            issues = processNtgl(jarPath, apply);
        } else {
            System.err.println("Unknown target kind: " + kind);
            System.exit(2);
            return;
        }
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    // ==================== SFM ====================

    private static int processSfm(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        String eMgrBe = SFM_MANAGER_BE + ".class";
        String eTbtBe = SFM_TBT_BE + ".class";
        String eTbtMenu = SFM_TBT_MENU + ".class";
        String eTbtBlock = SFM_TBT_BLOCK + ".class";

        Map<String, byte[]> raw = readEntries(jarPath, List.of(eMgrBe, eTbtBe, eTbtMenu, eTbtBlock));
        List<String> issues = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        // 1. ManagerBlockEntity.writeClientSideData -> ManagerContainerMenu.encode(this, buf)
        ClassNode mgrBe = loadClass(raw.get(eMgrBe));
        Status sMgrBe = ensureDelegateWriteCsd(
                mgrBe, SFM_MANAGER_BE, SFM_MANAGER_MENU,
                "(L" + SFM_MANAGER_BE + ";L" + FRIENDLY_BYTE_BUF + ";)V", apply);
        if (sMgrBe == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: ManagerBlockEntity missing writeClientSideData");
        } else if (apply && sMgrBe == Status.PATCHED) {
            replacements.put(eMgrBe, writeAndCheck(mgrBe, eMgrBe));
        }

        // 2. TestBarrelTankBlockEntity.writeClientSideData -> TestBarrelTankContainerMenu.encode(this, buf)
        ClassNode tbtBe = loadClass(raw.get(eTbtBe));
        Status sTbtBe = ensureDelegateWriteCsd(
                tbtBe, SFM_TBT_BE, SFM_TBT_MENU,
                "(L" + SFM_TBT_BE + ";L" + REGISTRY_FRIENDLY_BYTE_BUF + ";)V", apply);
        if (sTbtBe == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: TestBarrelTankBlockEntity missing writeClientSideData");
        } else if (apply && sTbtBe == Status.PATCHED) {
            replacements.put(eTbtBe, writeAndCheck(tbtBe, eTbtBe));
        }

        // 3. TestBarrelTankContainerMenu.encode + <init>(int, Inventory, RegistryFriendlyByteBuf)
        ClassNode tbtMenu = loadClass(raw.get(eTbtMenu));
        Status sTbtEnc = patchTbtMenuEncode(tbtMenu, apply);
        Status sTbtInit = patchTbtMenuInit(tbtMenu, apply);
        if (sTbtEnc == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: TestBarrelTankContainerMenu.encode writes stray long / uses STREAM_CODEC");
        }
        if (sTbtInit == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: TestBarrelTankContainerMenu.<init> uses STREAM_CODEC instead of OPTIONAL_STREAM_CODEC");
        }
        if (apply && (sTbtEnc == Status.PATCHED || sTbtInit == Status.PATCHED)) {
            replacements.put(eTbtMenu, writeAndCheck(tbtMenu, eTbtMenu));
        }

        // 4. TestBarrelTankBlock.useWithoutItem -> player.openMenu(blockEntity) instead of SimpleMenuProvider
        ClassNode tbtBlock = loadClass(raw.get(eTbtBlock));
        Status sTbtBlock = patchTbtBlockUse(tbtBlock, apply);
        if (sTbtBlock == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: TestBarrelTankBlock.useWithoutItem wraps blockEntity in SimpleMenuProvider");
        } else if (apply && sTbtBlock == Status.PATCHED) {
            replacements.put(eTbtBlock, writeAndCheck(tbtBlock, eTbtBlock));
        }

        if (!apply) {
            for (String issue : issues) {
                System.out.println(issue);
            }
            System.out.println("CHECK_SUMMARY jar=" + fname
                    + " mgrBe=" + sMgrBe
                    + " tbtBe=" + sTbtBe
                    + " tbtEnc=" + sTbtEnc
                    + " tbtInit=" + sTbtInit
                    + " tbtBlock=" + sTbtBlock
                    + " issues=" + issues.size());
            return issues.size();
        }
        if (replacements.isEmpty()) {
            System.out.println("APPLY_SUMMARY jar=" + fname + " changed=0 (already patched)");
            return 0;
        }
        rewriteJar(jarPath, replacements, Map.of(), -1L);
        System.out.println("APPLY_SUMMARY jar=" + fname
                + " changed=" + replacements.size()
                + " mgrBe=" + sMgrBe
                + " tbtBe=" + sTbtBe
                + " tbtEnc=" + sTbtEnc
                + " tbtInit=" + sTbtInit
                + " tbtBlock=" + sTbtBlock);
        return 0;
    }

    private static Status ensureDelegateWriteCsd(
            ClassNode cn, String selfOwner, String helperOwner, String helperDesc, boolean apply) {
        MethodNode existing = findMethod(cn, WRITE_CSD_NAME, WRITE_CSD_DESC);
        if (existing != null) {
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && helperOwner.equals(mi.owner)
                        && "encode".equals(mi.name)
                        && helperDesc.equals(mi.desc)) {
                    return Status.ALREADY_PATCHED;
                }
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + selfOwner);
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WRITE_CSD_NAME, WRITE_CSD_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, helperOwner, "encode", helperDesc, false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        cn.methods.add(mn);
        return Status.PATCHED;
    }

    private static Status patchTbtMenuEncode(ClassNode cn, boolean apply) {
        String desc = "(L" + SFM_TBT_BE + ";L" + REGISTRY_FRIENDLY_BYTE_BUF + ";)V";
        MethodNode mn = findMethod(cn, "encode", desc);
        if (mn == null) {
            throw new IllegalStateException("Missing TestBarrelTankContainerMenu.encode");
        }
        String dispDesc = "(L" + SFM_TBT_BE + ";)L" + FLUID_STACK + ";";
        boolean hasOptional = false;
        boolean hasDisplayed = false;
        boolean hasWriteLong = false;
        boolean hasStreamCodec = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && FLUID_STACK.equals(fi.owner)
                    && ("L" + STREAM_CODEC + ";").equals(fi.desc)) {
                if ("OPTIONAL_STREAM_CODEC".equals(fi.name)) hasOptional = true;
                if ("STREAM_CODEC".equals(fi.name)) hasStreamCodec = true;
            } else if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && SFM_TBT_MENU.equals(mi.owner)
                        && "displayedFluid".equals(mi.name)
                        && dispDesc.equals(mi.desc)) {
                    hasDisplayed = true;
                } else if ("writeLong".equals(mi.name)) {
                    hasWriteLong = true;
                }
            }
        }
        if (hasOptional && hasDisplayed && !hasWriteLong && !hasStreamCodec) {
            return Status.ALREADY_PATCHED;
        }
        if (!hasWriteLong || !hasStreamCodec) {
            throw new IllegalStateException("Unexpected bytecode in TestBarrelTankContainerMenu.encode");
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        LabelNode start = new LabelNode();
        LabelNode end = new LabelNode();
        mn.instructions.add(start);
        mn.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, FLUID_STACK, "OPTIONAL_STREAM_CODEC", "L" + STREAM_CODEC + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, SFM_TBT_MENU, "displayedFluid", dispDesc, false));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, STREAM_CODEC, "encode", "(Ljava/lang/Object;Ljava/lang/Object;)V", true));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.add(end);
        mn.localVariables = new ArrayList<>();
        mn.localVariables.add(new LocalVariableNode("blockEntity", "L" + SFM_TBT_BE + ";", null, start, end, 0));
        mn.localVariables.add(new LocalVariableNode("buf", "L" + REGISTRY_FRIENDLY_BYTE_BUF + ";", null, start, end, 1));
        mn.maxStack = 3;
        mn.maxLocals = 2;
        return Status.PATCHED;
    }

    private static Status patchTbtMenuInit(ClassNode cn, boolean apply) {
        String desc = "(IL" + INVENTORY + ";L" + REGISTRY_FRIENDLY_BYTE_BUF + ";)V";
        MethodNode mn = findMethod(cn, "<init>", desc);
        if (mn == null) {
            throw new IllegalStateException("Missing TestBarrelTankContainerMenu.<init>(int, Inventory, RegistryFriendlyByteBuf)");
        }
        FieldInsnNode target = null;
        boolean hasOptional = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && FLUID_STACK.equals(fi.owner)
                    && ("L" + STREAM_CODEC + ";").equals(fi.desc)) {
                if ("STREAM_CODEC".equals(fi.name)) target = fi;
                if ("OPTIONAL_STREAM_CODEC".equals(fi.name)) hasOptional = true;
            }
        }
        if (hasOptional && target == null) {
            return Status.ALREADY_PATCHED;
        }
        if (target == null) {
            throw new IllegalStateException("Unexpected bytecode in TestBarrelTankContainerMenu.<init>");
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        target.name = "OPTIONAL_STREAM_CODEC";
        return Status.PATCHED;
    }

    private static Status patchTbtBlockUse(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "useWithoutItem", USE_WITHOUT_ITEM_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing TestBarrelTankBlock.useWithoutItem");
        }
        MethodInsnNode openMenu = null;
        TypeInsnNode newSmp = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && SIMPLE_MENU_PROVIDER.equals(ti.desc)) {
                newSmp = ti;
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && PLAYER.equals(mi.owner)
                    && "openMenu".equals(mi.name)
                    && ("(L" + MENU_PROVIDER + ";)Ljava/util/OptionalInt;").equals(mi.desc)) {
                openMenu = mi;
            }
        }
        if (openMenu == null) {
            throw new IllegalStateException("Missing Player.openMenu in TestBarrelTankBlock.useWithoutItem");
        }
        if (newSmp == null) {
            AbstractInsnNode prev1 = prevReal(openMenu.getPrevious());
            AbstractInsnNode prev2 = prev1 != null ? prevReal(prev1.getPrevious()) : null;
            if (prev1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 6
                    && prev2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 4) {
                return Status.ALREADY_PATCHED;
            }
            throw new IllegalStateException("Unexpected openMenu argument in TestBarrelTankBlock.useWithoutItem");
        }
        AbstractInsnNode beforeNew = prevReal(newSmp.getPrevious());
        AbstractInsnNode beforeOpen = prevReal(openMenu.getPrevious());
        if (!(beforeNew instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD && vp.var == 4)
                || !(beforeOpen instanceof MethodInsnNode init && init.getOpcode() == Opcodes.INVOKESPECIAL
                && SIMPLE_MENU_PROVIDER.equals(init.owner) && "<init>".equals(init.name))) {
            throw new IllegalStateException("Unexpected SimpleMenuProvider wrapper in TestBarrelTankBlock.useWithoutItem");
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        // Remove instructions from newSmp through beforeOpen inclusive, replace with `aload 6`.
        mn.instructions.insertBefore(newSmp, new VarInsnNode(Opcodes.ALOAD, 6));
        removeInclusive(mn.instructions, newSmp, beforeOpen);
        return Status.PATCHED;
    }

    // ==================== NTGL ====================

    private static int processNtgl(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        String eWbBe = NTGL_WORKBENCH_BE + ".class";
        String eAttMenu = NTGL_ATTACHMENT_MENU + ".class";
        String eServerPlay = NTGL_SERVER_PLAY + ".class";
        String eAttMp = NTGL_ATTACHMENT_MP + ".class";

        Map<String, byte[]> raw = readEntries(jarPath, List.of(eWbBe, eAttMenu, eServerPlay));
        byte[] existingAttMp = readOptionalEntry(jarPath, eAttMp);
        long serverPlayTime = readEntryTime(jarPath, eServerPlay);

        List<String> issues = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Map<String, byte[]> additions = new LinkedHashMap<>();

        // 1. WorkbenchBlockEntity.writeClientSideData -> buf.writeBlockPos(this.getBlockPos())
        ClassNode wbBe = loadClass(raw.get(eWbBe));
        Status sWbBe = ensureWorkbenchWriteCsd(wbBe, apply);
        if (sWbBe == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: WorkbenchBlockEntity missing writeClientSideData");
        } else if (apply && sWbBe == Status.PATCHED) {
            replacements.put(eWbBe, writeAndCheck(wbBe, eWbBe));
        }

        // 2. AttachmentContainer.<init>(int, Inventory, RegistryFriendlyByteBuf) -> data != null && data.isReadable()
        ClassNode attMenu = loadClass(raw.get(eAttMenu));
        Status sAttMenu = patchAttachmentContainerInit(attMenu, apply);
        if (sAttMenu == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: AttachmentContainer.<init> calls data.isReadable() without null check");
        } else if (apply && sAttMenu == Status.PATCHED) {
            replacements.put(eAttMenu, writeAndCheck(attMenu, eAttMenu));
        }

        // 3. ServerPlayHandler.handleAttachments + OalgoAttachmentMenuProvider helper class
        ClassNode serverPlay = loadClass(raw.get(eServerPlay));
        Status sServerPlay = patchServerPlayAttachments(serverPlay, apply);
        byte[] desiredAttMp = buildAttachmentMenuProvider(serverPlay.version);
        boolean attMpOk = existingAttMp != null && Arrays.equals(existingAttMp, desiredAttMp);
        Status sAttMp = attMpOk ? Status.ALREADY_PATCHED : (apply ? Status.PATCHED : Status.NEEDS_PATCH);

        if (sServerPlay == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: ServerPlayHandler.handleAttachments wraps AttachmentContainer in SimpleMenuProvider");
        } else if (apply && sServerPlay == Status.PATCHED) {
            replacements.put(eServerPlay, writeAndCheck(serverPlay, eServerPlay));
        }
        if (sAttMp == Status.NEEDS_PATCH) {
            issues.add("UNPATCHED: Missing or outdated OalgoAttachmentMenuProvider helper class");
        } else if (apply && sAttMp == Status.PATCHED) {
            if (existingAttMp != null) {
                replacements.put(eAttMp, desiredAttMp);
            } else {
                additions.put(eAttMp, desiredAttMp);
            }
        }

        if (!apply) {
            for (String issue : issues) {
                System.out.println(issue);
            }
            System.out.println("CHECK_SUMMARY jar=" + fname
                    + " wbBe=" + sWbBe
                    + " attMenu=" + sAttMenu
                    + " serverPlay=" + sServerPlay
                    + " attMp=" + sAttMp
                    + " issues=" + issues.size());
            return issues.size();
        }
        if (replacements.isEmpty() && additions.isEmpty()) {
            System.out.println("APPLY_SUMMARY jar=" + fname + " changed=0 (already patched)");
            return 0;
        }
        rewriteJar(jarPath, replacements, additions, serverPlayTime);
        System.out.println("APPLY_SUMMARY jar=" + fname
                + " changed=" + replacements.size()
                + " added=" + additions.size()
                + " wbBe=" + sWbBe
                + " attMenu=" + sAttMenu
                + " serverPlay=" + sServerPlay
                + " attMp=" + sAttMp);
        return 0;
    }

    private static Status ensureWorkbenchWriteCsd(ClassNode cn, boolean apply) {
        MethodNode existing = findMethod(cn, WRITE_CSD_NAME, WRITE_CSD_DESC);
        if (existing != null) {
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && "writeBlockPos".equals(mi.name)
                        && ("(L" + BLOCK_POS + ";)L" + FRIENDLY_BYTE_BUF + ";").equals(mi.desc)) {
                    return Status.ALREADY_PATCHED;
                }
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in WorkbenchBlockEntity");
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WRITE_CSD_NAME, WRITE_CSD_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, NTGL_WORKBENCH_BE, "getBlockPos", "()L" + BLOCK_POS + ";", false));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, REGISTRY_FRIENDLY_BYTE_BUF, "writeBlockPos",
                "(L" + BLOCK_POS + ";)L" + FRIENDLY_BYTE_BUF + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        cn.methods.add(mn);
        return Status.PATCHED;
    }

    private static Status patchAttachmentContainerInit(ClassNode cn, boolean apply) {
        String desc = "(IL" + INVENTORY + ";L" + REGISTRY_FRIENDLY_BYTE_BUF + ";)V";
        MethodNode mn = findMethod(cn, "<init>", desc);
        if (mn == null) {
            throw new IllegalStateException("Missing AttachmentContainer.<init>(int, Inventory, RegistryFriendlyByteBuf)");
        }
        MethodInsnNode isReadable = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && REGISTRY_FRIENDLY_BYTE_BUF.equals(mi.owner)
                    && "isReadable".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                isReadable = mi;
                break;
            }
        }
        if (isReadable == null) {
            throw new IllegalStateException("Missing data.isReadable() in AttachmentContainer.<init>");
        }
        AbstractInsnNode loadData = prevReal(isReadable.getPrevious());
        AbstractInsnNode ifeq = nextReal(isReadable.getNext());
        if (!(loadData instanceof VarInsnNode vd && vd.getOpcode() == Opcodes.ALOAD && vd.var == 3)
                || !(ifeq instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ)) {
            throw new IllegalStateException("Unexpected isReadable() sequence in AttachmentContainer.<init>");
        }
        AbstractInsnNode beforeLoad = prevReal(loadData.getPrevious());
        if (beforeLoad instanceof JumpInsnNode jn
                && jn.getOpcode() == Opcodes.IFNULL
                && nextReal(jn.label) == nextReal(ji.label)) {
            return Status.ALREADY_PATCHED;
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        // ji.label already carries an F_FULL frame matching [UNINITIALIZED_THIS, int, Inventory] on stack.
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, ji.label));
        mn.instructions.insertBefore(loadData, guard);
        return Status.PATCHED;
    }

    private static Status patchServerPlayAttachments(ClassNode cn, boolean apply) {
        String desc = "(L" + PLAYER + ";L" + INTERACTION_HAND + ";)V";
        MethodNode mn = findMethod(cn, "handleAttachments", desc);
        if (mn == null) {
            throw new IllegalStateException("Missing ServerPlayHandler.handleAttachments");
        }
        MethodInsnNode openMenu = null;
        TypeInsnNode newSmp = null;
        TypeInsnNode newHelper = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                if (SIMPLE_MENU_PROVIDER.equals(ti.desc)) newSmp = ti;
                if (NTGL_ATTACHMENT_MP.equals(ti.desc)) newHelper = ti;
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && PLAYER.equals(mi.owner)
                    && "openMenu".equals(mi.name)
                    && ("(L" + MENU_PROVIDER + ";)Ljava/util/OptionalInt;").equals(mi.desc)) {
                openMenu = mi;
            }
        }
        if (openMenu == null) {
            throw new IllegalStateException("Missing Player.openMenu in ServerPlayHandler.handleAttachments");
        }
        if (newHelper != null && newSmp == null) {
            return Status.ALREADY_PATCHED;
        }
        if (newSmp == null) {
            throw new IllegalStateException("Unexpected MenuProvider in ServerPlayHandler.handleAttachments");
        }
        AbstractInsnNode beforeNew = prevReal(newSmp.getPrevious());
        AbstractInsnNode beforeOpen = prevReal(openMenu.getPrevious());
        if (!(beforeNew instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD && vp.var == 0)
                || !(beforeOpen instanceof MethodInsnNode init && init.getOpcode() == Opcodes.INVOKESPECIAL
                && SIMPLE_MENU_PROVIDER.equals(init.owner) && "<init>".equals(init.name))) {
            throw new IllegalStateException("Unexpected SimpleMenuProvider wrapper in ServerPlayHandler.handleAttachments");
        }
        if (!apply) {
            return Status.NEEDS_PATCH;
        }
        InsnList repl = new InsnList();
        repl.add(new TypeInsnNode(Opcodes.NEW, NTGL_ATTACHMENT_MP));
        repl.add(new InsnNode(Opcodes.DUP));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, NTGL_ATTACHMENT_MP, "<init>", "(L" + ITEM_STACK + ";)V", false));
        mn.instructions.insertBefore(newSmp, repl);
        removeInclusive(mn.instructions, newSmp, beforeOpen);
        return Status.PATCHED;
    }

    private static byte[] buildAttachmentMenuProvider(int classVersion) {
        ClassNode cn = new ClassNode(ASM_API);
        cn.version = classVersion;
        cn.access = Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = NTGL_ATTACHMENT_MP;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(MENU_PROVIDER);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "weapon", "L" + ITEM_STACK + ";", null, null));

        // package-private <init>(ItemStack)
        MethodNode ctor = new MethodNode(0, "<init>", "(L" + ITEM_STACK + ";)V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, NTGL_ATTACHMENT_MP, "weapon", "L" + ITEM_STACK + ";"));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        ctor.maxStack = 2;
        ctor.maxLocals = 2;
        cn.methods.add(ctor);

        // public Component getDisplayName()
        MethodNode disp = new MethodNode(Opcodes.ACC_PUBLIC, "getDisplayName", "()L" + COMPONENT + ";", null, null);
        disp.instructions.add(new LdcInsnNode("container.ntgl.attachments"));
        disp.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, COMPONENT, "translatable", "(Ljava/lang/String;)L" + MUTABLE_COMPONENT + ";", true));
        disp.instructions.add(new InsnNode(Opcodes.ARETURN));
        disp.maxStack = 1;
        disp.maxLocals = 1;
        cn.methods.add(disp);

        // public AbstractContainerMenu createMenu(int, Inventory, Player)
        MethodNode cm = new MethodNode(
                Opcodes.ACC_PUBLIC, "createMenu",
                "(IL" + INVENTORY + ";L" + PLAYER + ";)L" + ABSTRACT_CONTAINER_MENU + ";", null, null);
        cm.instructions.add(new TypeInsnNode(Opcodes.NEW, NTGL_ATTACHMENT_MENU));
        cm.instructions.add(new InsnNode(Opcodes.DUP));
        cm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cm.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, NTGL_ATTACHMENT_MP, "weapon", "L" + ITEM_STACK + ";"));
        cm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, NTGL_ATTACHMENT_MENU, "<init>",
                "(IL" + INVENTORY + ";L" + ITEM_STACK + ";)V", false));
        cm.instructions.add(new InsnNode(Opcodes.ARETURN));
        cm.maxStack = 5;
        cm.maxLocals = 4;
        cn.methods.add(cm);

        // public void writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)
        MethodNode wcsd = new MethodNode(Opcodes.ACC_PUBLIC, WRITE_CSD_NAME, WRITE_CSD_DESC, null, null);
        wcsd.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, ITEM_STACK, "OPTIONAL_STREAM_CODEC", "L" + STREAM_CODEC + ";"));
        wcsd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wcsd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wcsd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, NTGL_ATTACHMENT_MP, "weapon", "L" + ITEM_STACK + ";"));
        wcsd.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, STREAM_CODEC, "encode", "(Ljava/lang/Object;Ljava/lang/Object;)V", true));
        wcsd.instructions.add(new InsnNode(Opcodes.RETURN));
        wcsd.maxStack = 3;
        wcsd.maxLocals = 3;
        cn.methods.add(wcsd);

        return writeAndCheck(cn, NTGL_ATTACHMENT_MP + ".class");
    }

    // ==================== Helpers ====================

    private static ClassNode loadClass(byte[] bytes) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndCheck(ClassNode cn, String entryName) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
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

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    private static void removeInclusive(InsnList list, AbstractInsnNode start, AbstractInsnNode end) {
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            if (cur instanceof LabelNode) {
                if (cur == end) break;
                cur = next;
                continue;
            }
            list.remove(cur);
            if (cur == end) {
                return;
            }
            cur = next;
        }
        throw new IllegalStateException("End instruction not reached in removeInclusive");
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static Map<String, byte[]> readEntries(Path jarPath, List<String> names) throws IOException {
        Map<String, byte[]> out = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String n : names) {
                ZipEntry e = zf.getEntry(n);
                if (e == null) {
                    throw new IllegalStateException("Missing entry " + n + " in " + jarPath.getFileName());
                }
                out.put(n, readAll(zf.getInputStream(e)));
            }
        }
        return out;
    }

    private static byte[] readOptionalEntry(Path jarPath, String name) throws IOException {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(name);
            return e == null ? null : readAll(zf.getInputStream(e));
        }
    }

    private static long readEntryTime(Path jarPath, String name) throws IOException {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(name);
            return e == null ? -1L : e.getTime();
        }
    }

    private static void rewriteJar(
            Path jarPath, Map<String, byte[]> replacements, Map<String, byte[]> additions, long addTime)
            throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".p2hsfmntgl.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean strippedSig = false;
                List<ZipEntry> entries = new ArrayList<>();
                Enumeration<? extends ZipEntry> en = zf.entries();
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
                for (Map.Entry<String, byte[]> add : additions.entrySet()) {
                    writeEntry(zos, add.getKey(), add.getValue(), ZipEntry.DEFLATED, addTime);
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


def run_asm_tool(mode: str, targets: list[tuple[str, Path]], asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)

    with tempfile.TemporaryDirectory(prefix="p2h_sfm_ntgl_") as tmpdir:
        tmp = Path(tmpdir)
        src = tmp / "SwarmP2hSfmNtglAsmPatcher.java"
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
        overall_rc = 0
        for kind, jar_path in targets:
            proc = subprocess.run(
                [java, "-cp", run_cp, "SwarmP2hSfmNtglAsmPatcher", mode, kind, str(jar_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.stdout:
                sys.stdout.write(proc.stdout)
            if proc.stderr:
                sys.stderr.write(proc.stderr)
            if proc.returncode == 0 and mode == "apply":
                verify_zip_integrity(jar_path)
            if proc.returncode != 0:
                overall_rc = max(overall_rc, proc.returncode)
        return overall_rc


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch SFM & NTGL menu opening bugs (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patches to mods dir")
    group.add_argument("--check", metavar="MODS_DIR", help="Check mods dir without modifying")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM directory")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    mods_dir = Path(args.apply or args.check)
    if not mods_dir.is_dir():
        sys.stderr.write(f"ERROR: mods dir not found: {mods_dir}\n")
        return 2

    targets = [("sfm", mods_dir / SFM_JAR), ("ntgl", mods_dir / NTGL_JAR)]
    for _, jp in targets:
        if not jp.is_file():
            sys.stderr.write(f"ERROR: Target jar not found: {jp}\n")
            return 2

    t0 = time.monotonic()
    rc = run_asm_tool(mode, targets, args.asm_dir)
    elapsed = time.monotonic() - t0
    print(f"DONE mode={mode} rc={rc} elapsed={elapsed:.2f}s")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
