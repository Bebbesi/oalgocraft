#!/usr/bin/env python3
"""Swarm Phase 2h-4 Create entity & packet crash patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  create-26.4-6.0.11.jar (11 classes, all classfile v69; 0 nested jars modified)

Fixes (from Run B7 failures and 12-site `ItemStack.STREAM_CODEC` audit):
1. `com/simibubi/create/content/logistics/box/PackageDestroyPacket`:
   - `<clinit>` used `ItemStack.STREAM_CODEC` inside `StreamCodec.composite`, causing an
     `EncoderException: Empty ItemStack not allowed` client disconnect whenever a
     `PackageEntity` with an empty `box` is destroyed (`PackageEntity.destroy`).
   - Switches `ItemStack.STREAM_CODEC` -> `ItemStack.OPTIONAL_STREAM_CODEC` (shared by both
     encoder and decoder) and prepends an `oalgo$canHandle` guard at the start of
     `handle(LocalPlayer)` returning early if `box` is null/empty, `location` is null, or
     `Minecraft.getInstance()` / `.level` is null (preventing
     `ItemStackTemplate.fromNonEmptyStack` and `level.getRandom()` crashes on empty boxes).
2. `com/simibubi/create/content/logistics/box/PackageEntity`:
   - `writeSpawnData` and `readSpawnData` both used `ItemStack.STREAM_CODEC`, crashing when
     spawning a default-constructed `PackageEntity` (`box == ItemStack.EMPTY`), while
     `addAdditionalSaveData` / `readAdditionalSaveData` already use `ItemStack.OPTIONAL_CODEC`
     and `PackageItem.getWidth/getHeight`, `PackageRenderer`, and `PackageVisual` already
     handle empty stacks.
   - Switches both `writeSpawnData` and `readSpawnData` symmetrically to
     `ItemStack.OPTIONAL_STREAM_CODEC`.
3. `com/simibubi/create/foundation/networking/BlockEntityConfigurationPacket`:
   - `handle(ServerPlayer)` only checked `be instanceof SyncedBlockEntity` before invoking
     erased `applySettings(ServerPlayer, SyncedBlockEntity)`, throwing `ClassCastException`
     inside subclasses' synthetic bridge `checkcast` when another `SyncedBlockEntity`
     replaces `this.pos` while a GUI-close packet is in flight (e.g.
     `PackagePortConfigurationPacket`, `RedstoneRequesterConfigurationPacket`).
   - Adds a cached `ConcurrentHashMap<Class<?>, Class<?>>` resolver `oalgo$isApplicable`
     that walks superclasses up to `BlockEntityConfigurationPacket`, finds the most specific
     non-bridge, non-synthetic `applySettings(ServerPlayer, <? extends SyncedBlockEntity>)`
     parameter type (catching `LinkageError` safely for side-only sibling signatures and
     falling back to `SyncedBlockEntity.class`), and returns `false` when the block entity
     does not match — skipping `applySettings`, `sendData`, and `setChanged` without
     swallowing unrelated internal `ClassCastException`s.
4. `com/simibubi/create/content/trains/entity/CarriageContraptionEntity`:
   - `writeAdditional` called `CreateNbtHelper.putUUID(tag, "TrainId", this.trainId)` while
     `this.trainId` is `null` on default-constructed entities (`UUIDUtil.uuidToIntArray` NPE).
   - Redirects to `oalgo$putUUIDIfNonNull` (`CreateNbtHelper.getUUID` already defaults missing
     keys to `Util.NIL_UUID`).
5. `com/simibubi/create/content/equipment/blueprint/BlueprintEntity`:
   - `<init>(EntityType, Level)` left `this.verticalOrientation` `null`, causing NPE in
     `addAdditionalSaveData` (`verticalOrientation.get3DDataValue()`), while
     `readAdditionalSaveData` defaults it to `Direction.DOWN`.
   - Initializes `this.verticalOrientation = Direction.DOWN` in `<init>(EntityType, Level)`
     and routes `addAdditionalSaveData`'s `getfield verticalOrientation` through
     `oalgo$getVerticalOrientation` (returning `Direction.DOWN` when `null`).
6. `com/simibubi/create/content/contraptions/gantry/GantryContraptionEntity`:
   - `writeAdditional` called `CreateNbtHelper.writeEnum(tag, "GantryAxis", this.movementAxis)`
     while `this.movementAxis` is `null` on default-constructed entities.
   - Redirects to `oalgo$writeEnumIfNonNull` (`CreateNbtHelper.readEnum` already defaults
     missing keys to `Direction.DOWN`).
7. `com/simibubi/create/content/contraptions/ControlledContraptionEntity`:
   - `writeAdditional` dereferenced `this.controllerPos.subtract(this.blockPosition())` while
     `this.controllerPos` is `null` on default-constructed entities (`stationary_contraption`),
     whereas `readAdditional` checks `contains("ControllerRelative")` and `tickContraption`
     already guards `controllerPos == null`.
   - Replaces the `"ControllerRelative"` write with `oalgo$writeControllerRelative`, skipping
     the tag when `this.controllerPos == null`.
8. `com/simibubi/create/content/contraptions/Contraption`:
   - `fromNBT` dereferenced `ContraptionType.fromType(type)` unconditionally when `type` is
     empty or unknown.
   - Returns `null` immediately when `ContraptionType.fromType` returns `null`.
9. `com/simibubi/create/content/contraptions/AbstractContraptionEntity`:
   - `readAdditional` unconditionally called `Contraption.fromNBT` on
     `tag.getCompoundOrEmpty("Contraption")` and dereferenced `this.contraption.entity = this`,
     even though `writeAdditional` omits `"Contraption"` when `this.contraption == null` and
     `tick()` already discards entities with `this.contraption == null`.
   - Replaces that block with `oalgo$readContraption`, setting `self.contraption = null` when
     `"Contraption"` is absent and only assigning `c.entity = self` when `c != null`.
10. `com/simibubi/create/content/contraptions/mounted/MinecartContraptionItem`:
    - `addContraptionToMinecart` (the only other `Contraption.fromNBT` caller in Create)
      passed the result straight to `OrientedContraptionEntity.create` / `createAtYaw`.
    - Returns early if `Contraption.fromNBT` returns `null`.
11. `com/simibubi/create/content/equipment/potatoCannon/PotatoProjectileEntity`:
    - `<init>(EntityType, Level)` sets `this.stack = ItemStack.EMPTY` and leaves `this.type`
      `null`, causing NPE in `tick()` (and `onHitEntity` / `onHitBlock`), while
      `readAdditionalSaveData` calls `setItem(stack)` which resolves `AllPotatoProjectileTypes.FALLBACK`.
    - Adds `oalgo$hasType` (lazy-calling `setItem(stack != null ? stack : ItemStack.EMPTY)`
      inside `try/catch (RuntimeException)`) and prepends `if (!oalgo$hasType(this)) {
      this.discard(); return; }` to `tick`, `onHitEntity`, and `onHitBlock`.

Remaining 9 `ItemStack.STREAM_CODEC` sites in `create-26.4-6.0.11.jar` were audited and
intentionally left unchanged (caller-guarded or dead `BigItemStack.receive` / held-item
menu `Item.use` pairs).

Preserves `ZipEntry.STORED` + exact CRC32 + size on existing `STORED` entries (including all
4 nested JiJ jars) and directory entries, uses explicit `DEFLATE` level 6 for compressed
entries, validates modified bytecode with `CheckClassAdapter(..., true)`, verifies full
stream/CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2h_create_ent_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2h_create_ent_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TARGET_JAR = "create-26.4-6.0.11.jar"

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

public final class SwarmP2hCreateEntAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    // Common descriptors / internal names
    private static final String OBJECT = "java/lang/Object";
    private static final String CLASS = "java/lang/Class";
    private static final String CLASS_DESC = "L" + CLASS + ";";
    private static final String CLASS_ARR = "[" + CLASS_DESC;
    private static final String STRING = "java/lang/String";
    private static final String STRING_DESC = "L" + STRING + ";";
    private static final String ENUM = "java/lang/Enum";
    private static final String ENUM_DESC = "L" + ENUM + ";";
    private static final String UUID = "java/util/UUID";
    private static final String UUID_DESC = "L" + UUID + ";";
    private static final String METHOD = "java/lang/reflect/Method";
    private static final String METHOD_DESC = "L" + METHOD + ";";
    private static final String METHOD_ARR = "[" + METHOD_DESC;
    private static final String LINKAGE_ERROR = "java/lang/LinkageError";
    private static final String RUNTIME_EX = "java/lang/RuntimeException";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CHM_DESC = "L" + CHM + ";";

    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_DESC = "L" + ITEM_STACK + ";";
    private static final String STREAM_CODEC_DESC = "Lnet/minecraft/network/codec/StreamCodec;";
    private static final String REG_BUF_DESC = "Lnet/minecraft/network/RegistryFriendlyByteBuf;";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String VEC3_DESC = "L" + VEC3 + ";";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String MINECRAFT_DESC = "L" + MINECRAFT + ";";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String CLIENT_LEVEL_DESC = "L" + CLIENT_LEVEL + ";";
    private static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    private static final String LOCAL_PLAYER_DESC = "L" + LOCAL_PLAYER + ";";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String SERVER_PLAYER_DESC = "L" + SERVER_PLAYER + ";";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BLOCK_ENTITY_DESC = "L" + BLOCK_ENTITY + ";";
    private static final String SYNCED_BE = "com/simibubi/create/foundation/blockEntity/SyncedBlockEntity";
    private static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    private static final String COMPOUND_TAG_DESC = "L" + COMPOUND_TAG + ";";
    private static final String TAG_DESC = "Lnet/minecraft/nbt/Tag;";
    private static final String PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    private static final String PROVIDER_DESC = "L" + PROVIDER + ";";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "L" + LEVEL + ";";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String DIRECTION_DESC = "L" + DIRECTION + ";";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_POS_DESC = "L" + BLOCK_POS + ";";
    private static final String VEC3I_DESC = "Lnet/minecraft/core/Vec3i;";
    private static final String ENTITY_TYPE_DESC = "Lnet/minecraft/world/entity/EntityType;";
    private static final String VALUE_OUTPUT_DESC = "Lnet/minecraft/world/level/storage/ValueOutput;";
    private static final String ABSTRACT_MINECART = "net/minecraft/world/entity/vehicle/minecart/AbstractMinecart";
    private static final String ABSTRACT_MINECART_DESC = "L" + ABSTRACT_MINECART + ";";
    private static final String ENTITY_HIT = "net/minecraft/world/phys/EntityHitResult";
    private static final String ENTITY_HIT_DESC = "L" + ENTITY_HIT + ";";
    private static final String BLOCK_HIT = "net/minecraft/world/phys/BlockHitResult";
    private static final String BLOCK_HIT_DESC = "L" + BLOCK_HIT + ";";

    private static final String NBT_HELPER = "com/simibubi/create/foundation/utility/CreateNbtHelper";
    private static final String CONTRAPTION_TYPE = "com/simibubi/create/api/contraption/ContraptionType";
    private static final String POTATO_TYPE_DESC =
        "Lcom/simibubi/create/api/equipment/potatoCannon/PotatoCannonProjectileType;";

    private static final String WRITE_ADD_DESC = "(" + COMPOUND_TAG_DESC + PROVIDER_DESC + "Z)V";
    private static final String READ_ADD_DESC = "(" + COMPOUND_TAG_DESC + "Z)V";
    private static final String ENTITY_CTOR_DESC = "(" + ENTITY_TYPE_DESC + LEVEL_DESC + ")V";

    // Target classes
    private static final String PKG_DESTROY = "com/simibubi/create/content/logistics/box/PackageDestroyPacket";
    private static final String PKG_ENTITY = "com/simibubi/create/content/logistics/box/PackageEntity";
    private static final String BECP = "com/simibubi/create/foundation/networking/BlockEntityConfigurationPacket";
    private static final String CARRIAGE_ENT = "com/simibubi/create/content/trains/entity/CarriageContraptionEntity";
    private static final String BLUEPRINT_ENT = "com/simibubi/create/content/equipment/blueprint/BlueprintEntity";
    private static final String GANTRY_ENT = "com/simibubi/create/content/contraptions/gantry/GantryContraptionEntity";
    private static final String CONTROLLED_ENT = "com/simibubi/create/content/contraptions/ControlledContraptionEntity";
    private static final String CONTRAPTION = "com/simibubi/create/content/contraptions/Contraption";
    private static final String ABS_CONTR_ENT = "com/simibubi/create/content/contraptions/AbstractContraptionEntity";
    private static final String MINECART_CONTR_ITEM =
        "com/simibubi/create/content/contraptions/mounted/MinecartContraptionItem";
    private static final String POTATO_ENT = "com/simibubi/create/content/equipment/potatoCannon/PotatoProjectileEntity";

    private static final String CONTRAPTION_DESC = "L" + CONTRAPTION + ";";
    private static final String ABS_CONTR_ENT_DESC = "L" + ABS_CONTR_ENT + ";";

    // Injected member names
    private static final String PKG_CAN_HANDLE = "oalgo$canHandle";
    private static final String BECP_CACHE_FIELD = "oalgo$TARGET_BE";
    private static final String BECP_RESOLVE = "oalgo$resolveTargetBe";
    private static final String BECP_APPLICABLE = "oalgo$isApplicable";
    private static final String CARRIAGE_PUT_UUID = "oalgo$putUUIDIfNonNull";
    private static final String BLUEPRINT_GET_VO = "oalgo$getVerticalOrientation";
    private static final String GANTRY_WRITE_ENUM = "oalgo$writeEnumIfNonNull";
    private static final String CONTROLLED_WRITE_CR = "oalgo$writeControllerRelative";
    private static final String ABS_READ_CONTR = "oalgo$readContraption";
    private static final String POTATO_HAS_TYPE = "oalgo$hasType";

    private static final String[] TARGET_ENTRIES = {
        PKG_DESTROY + ".class",
        PKG_ENTITY + ".class",
        BECP + ".class",
        CARRIAGE_ENT + ".class",
        BLUEPRINT_ENT + ".class",
        GANTRY_ENT + ".class",
        CONTROLLED_ENT + ".class",
        CONTRAPTION + ".class",
        ABS_CONTR_ENT + ".class",
        MINECART_CONTR_ITEM + ".class",
        POTATO_ENT + ".class",
    };

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2hCreateEntAsmPatcher <apply|check> <jar>");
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
        Map<String, byte[]> originals = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : TARGET_ENTRIES) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) {
                    throw new FileNotFoundException("Missing " + entry + " in " + fname);
                }
                originals.put(entry, readAll(zf.getInputStream(ze)));
            }
        }

        List<String> notes = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        putIfChanged(replacements, PKG_DESTROY + ".class",
            patchPackageDestroyPacket(originals.get(PKG_DESTROY + ".class"), notes, apply));
        putIfChanged(replacements, PKG_ENTITY + ".class",
            patchPackageEntity(originals.get(PKG_ENTITY + ".class"), notes, apply));
        putIfChanged(replacements, BECP + ".class",
            patchBlockEntityConfigPacket(originals.get(BECP + ".class"), notes, apply));
        putIfChanged(replacements, CARRIAGE_ENT + ".class",
            patchCarriageContraptionEntity(originals.get(CARRIAGE_ENT + ".class"), notes, apply));
        putIfChanged(replacements, BLUEPRINT_ENT + ".class",
            patchBlueprintEntity(originals.get(BLUEPRINT_ENT + ".class"), notes, apply));
        putIfChanged(replacements, GANTRY_ENT + ".class",
            patchGantryContraptionEntity(originals.get(GANTRY_ENT + ".class"), notes, apply));
        putIfChanged(replacements, CONTROLLED_ENT + ".class",
            patchControlledContraptionEntity(originals.get(CONTROLLED_ENT + ".class"), notes, apply));
        putIfChanged(replacements, CONTRAPTION + ".class",
            patchContraption(originals.get(CONTRAPTION + ".class"), notes, apply));
        putIfChanged(replacements, ABS_CONTR_ENT + ".class",
            patchAbstractContraptionEntity(originals.get(ABS_CONTR_ENT + ".class"), notes, apply));
        putIfChanged(replacements, MINECART_CONTR_ITEM + ".class",
            patchMinecartContraptionItem(originals.get(MINECART_CONTR_ITEM + ".class"), notes, apply));
        putIfChanged(replacements, POTATO_ENT + ".class",
            patchPotatoProjectileEntity(originals.get(POTATO_ENT + ".class"), notes, apply));

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }
        if (replacements.isEmpty()) {
            System.out.println("ASM already patched " + fname + " (0 changes)");
            return 0;
        }

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2hcreate.tmp");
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
                    byte[] data = replacements.containsKey(name)
                        ? replacements.get(name)
                        : readAll(zf.getInputStream(in));
                    if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println(
                "ASM patched " + fname + " (" + replacements.size() + " classes: " + String.join(", ", notes) + ")"
            );
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    private static void putIfChanged(Map<String, byte[]> map, String key, byte[] val) {
        if (val != null) {
            map.put(key, val);
        }
    }

    private static ClassNode readExpanded(byte[] orig) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // --- 1. PackageDestroyPacket ---
    private static byte[] patchPackageDestroyPacket(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        if (replaceItemStackStreamCodec(clinit, PKG_DESTROY + ".<clinit>", false)) {
            notes.add("PKG_DESTROY_OPTIONAL_STREAM_CODEC");
            if (apply) {
                replaceItemStackStreamCodec(clinit, PKG_DESTROY + ".<clinit>", true);
                changed = true;
            }
        }

        String helperDesc = "(L" + PKG_DESTROY + ";)Z";
        MethodNode helper = findMethod(cn, PKG_CAN_HANDLE, helperDesc);
        if (helper == null || !callsMethod(helper, ITEM_STACK, "isEmpty", "()Z")
            || !callsMethod(helper, MINECRAFT, "getInstance", "()" + MINECRAFT_DESC)) {
            notes.add("PKG_DESTROY_ADD_CAN_HANDLE");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                cn.methods.add(createPkgDestroyCanHandle(helperDesc));
                changed = true;
            }
        }

        MethodNode handle = requireMethod(cn, "handle", "(" + LOCAL_PLAYER_DESC + ")V");
        if (!callsMethod(handle, PKG_DESTROY, PKG_CAN_HANDLE, helperDesc)) {
            if (!callsMethod(handle, "net/minecraft/world/item/ItemStackTemplate", "fromNonEmptyStack",
                "(" + ITEM_STACK_DESC + ")Lnet/minecraft/world/item/ItemStackTemplate;")) {
                throw new IllegalStateException("Unexpected " + PKG_DESTROY + ".handle body");
            }
            notes.add("PKG_DESTROY_GUARD_HANDLE");
            if (apply) {
                LabelNode cont = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PKG_DESTROY, PKG_CAN_HANDLE, helperDesc, false));
                pre.add(new JumpInsnNode(Opcodes.IFNE, cont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(cont);
                pre.add(new FrameNode(
                    Opcodes.F_NEW,
                    2,
                    new Object[] {PKG_DESTROY, LOCAL_PLAYER},
                    0,
                    new Object[0]
                ));
                handle.instructions.insertBefore(firstReal(handle), pre);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static MethodNode createPkgDestroyCanHandle(String desc) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            PKG_CAN_HANDLE,
            desc,
            null,
            null
        );
        LabelNode retFalse = new LabelNode();
        // if (pkt.box == null || pkt.box.isEmpty()) return false;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, PKG_DESTROY, "box", ITEM_STACK_DESC));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, PKG_DESTROY, "box", ITEM_STACK_DESC));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        // if (pkt.location == null) return false;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, PKG_DESTROY, "location", VEC3_DESC));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        // Minecraft mc = Minecraft.getInstance(); if (mc == null || mc.level == null) return false;
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()" + MINECRAFT_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", CLIENT_LEVEL_DESC));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(retFalse);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {PKG_DESTROY}, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // --- 2. PackageEntity ---
    private static byte[] patchPackageEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;

        MethodNode write = requireMethod(cn, "writeSpawnData", "(" + REG_BUF_DESC + ")V");
        if (replaceItemStackStreamCodec(write, PKG_ENTITY + ".writeSpawnData", false)) {
            notes.add("PKG_ENTITY_WRITE_OPTIONAL_STREAM_CODEC");
            if (apply) {
                replaceItemStackStreamCodec(write, PKG_ENTITY + ".writeSpawnData", true);
                changed = true;
            }
        }

        MethodNode read = requireMethod(cn, "readSpawnData", "(" + REG_BUF_DESC + ")V");
        if (replaceItemStackStreamCodec(read, PKG_ENTITY + ".readSpawnData", false)) {
            notes.add("PKG_ENTITY_READ_OPTIONAL_STREAM_CODEC");
            if (apply) {
                replaceItemStackStreamCodec(read, PKG_ENTITY + ".readSpawnData", true);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static boolean replaceItemStackStreamCodec(MethodNode m, String label, boolean apply) {
        int strictHits = 0;
        int optHits = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && ITEM_STACK.equals(fi.owner)
                && STREAM_CODEC_DESC.equals(fi.desc)) {
                if ("STREAM_CODEC".equals(fi.name)) {
                    strictHits++;
                    if (apply) {
                        fi.name = "OPTIONAL_STREAM_CODEC";
                    }
                } else if ("OPTIONAL_STREAM_CODEC".equals(fi.name)) {
                    optHits++;
                }
            }
        }
        if (strictHits == 1) {
            return true;
        }
        if (strictHits == 0 && optHits == 1) {
            return false;
        }
        throw new IllegalStateException(
            "Unexpected ItemStack codec counts in " + label + " (strict=" + strictHits + ", optional=" + optHits + ")"
        );
    }

    // --- 3. BlockEntityConfigurationPacket ---
    private static byte[] patchBlockEntityConfigPacket(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;

        if (!hasField(cn, BECP_CACHE_FIELD, CHM_DESC)) {
            notes.add("BECP_ADD_CACHE_FIELD");
            if (apply) {
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    BECP_CACHE_FIELD,
                    CHM_DESC,
                    null,
                    null
                ));
                changed = true;
            }
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null || !putsStaticField(clinit, BECP, BECP_CACHE_FIELD, CHM_DESC)) {
            notes.add("BECP_INIT_CACHE");
            if (apply) {
                InsnList init = new InsnList();
                init.add(new TypeInsnNode(Opcodes.NEW, CHM));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
                init.add(new FieldInsnNode(Opcodes.PUTSTATIC, BECP, BECP_CACHE_FIELD, CHM_DESC));
                if (clinit == null) {
                    clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                    clinit.instructions.add(init);
                    clinit.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(clinit);
                } else {
                    clinit.instructions.insertBefore(findReturn(clinit), init);
                }
                changed = true;
            }
        }

        String resolveDesc = "(" + CLASS_DESC + ")" + CLASS_DESC;
        MethodNode resolve = findMethod(cn, BECP_RESOLVE, resolveDesc);
        if (resolve == null || !callsMethod(resolve, CLASS, "getDeclaredMethods", "()" + METHOD_ARR)
            || !callsMethod(resolve, METHOD, "getParameterTypes", "()" + CLASS_ARR)) {
            notes.add("BECP_ADD_RESOLVE_TARGET_BE");
            if (apply) {
                if (resolve != null) cn.methods.remove(resolve);
                cn.methods.add(createBecpResolveTargetBe(resolveDesc));
                changed = true;
            }
        }

        String appDesc = "(L" + BECP + ";" + BLOCK_ENTITY_DESC + ")Z";
        MethodNode app = findMethod(cn, BECP_APPLICABLE, appDesc);
        if (app == null || !callsMethod(app, BECP, BECP_RESOLVE, resolveDesc)
            || !callsMethod(app, CLASS, "isInstance", "(Ljava/lang/Object;)Z")) {
            notes.add("BECP_ADD_IS_APPLICABLE");
            if (apply) {
                if (app != null) cn.methods.remove(app);
                cn.methods.add(createBecpIsApplicable(appDesc, resolveDesc));
                changed = true;
            }
        }

        MethodNode handle = requireMethod(cn, "handle", "(" + SERVER_PLAYER_DESC + ")V");
        if (!callsMethod(handle, BECP, BECP_APPLICABLE, appDesc)) {
            VarInsnNode matchedAload = null;
            TypeInsnNode matchedInst = null;
            for (AbstractInsnNode insn : handle.instructions.toArray()) {
                if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                    AbstractInsnNode n1 = nextReal(vi);
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n1 instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.INSTANCEOF
                        && SYNCED_BE.equals(ti.desc)
                        && n2 instanceof JumpInsnNode ji
                        && ji.getOpcode() == Opcodes.IFEQ
                        && !hasControlTargetBetween(handle, vi, ti)) {
                        if (matchedAload != null) {
                            throw new IllegalStateException("Multiple instanceof SyncedBlockEntity in " + BECP + ".handle");
                        }
                        matchedAload = vi;
                        matchedInst = ti;
                    }
                }
            }
            if (matchedAload == null) {
                throw new IllegalStateException("Expected `be instanceof SyncedBlockEntity` not found in " + BECP + ".handle");
            }
            notes.add("BECP_GUARD_HANDLE");
            if (apply) {
                handle.instructions.insertBefore(matchedAload, new VarInsnNode(Opcodes.ALOAD, 0));
                handle.instructions.set(
                    matchedInst,
                    new MethodInsnNode(Opcodes.INVOKESTATIC, BECP, BECP_APPLICABLE, appDesc, false)
                );
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static MethodNode createBecpResolveTargetBe(String desc) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            BECP_RESOLVE,
            desc,
            null,
            null
        );
        LabelNode lOuter = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lSetBest = new LabelNode();
        LabelNode lInnerNext = new LabelNode();
        LabelNode lInnerDone = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode lNextClass = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lFallback = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, LINKAGE_ERROR));

        // Class<?> best = null; Class<?> c = pktClass;
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // while (c != null && c != BlockEntityConfigurationPacket.class)
        m.instructions.add(lOuter);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {CLASS, CLASS, CLASS}, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(BECP)));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDone));

        m.instructions.add(tryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLASS, "getDeclaredMethods", "()" + METHOD_ARR, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

        m.instructions.add(lInner);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 5, new Object[] {CLASS, CLASS, CLASS, METHOD_ARR, Opcodes.INTEGER}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerDone));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (m.isBridge() || m.isSynthetic()) continue;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "isBridge", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lInnerNext));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "isSynthetic", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lInnerNext));

        // if (!"applySettings".equals(m.getName())) continue;
        m.instructions.add(new LdcInsnNode("applySettings"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "getName", "()" + STRING_DESC, false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRING, "equals", "(Ljava/lang/Object;)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lInnerNext));

        // Class<?>[] params = m.getParameterTypes();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, METHOD, "getParameterTypes", "()" + CLASS_ARR, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        m.instructions.add(new InsnNode(Opcodes.ICONST_2));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lInnerNext));

        // if (params[0] != ServerPlayer.class) continue;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(SERVER_PLAYER)));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lInnerNext));

        // Class<?> p1 = params[1]; if (!SyncedBlockEntity.class.isAssignableFrom(p1)) continue;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(SYNCED_BE)));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLASS, "isAssignableFrom", "(" + CLASS_DESC + ")Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lInnerNext));

        // if (best == null || best.isAssignableFrom(p1)) best = p1;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSetBest));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLASS, "isAssignableFrom", "(" + CLASS_DESC + ")Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lInnerNext));

        m.instructions.add(lSetBest);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW,
            8,
            new Object[] {CLASS, CLASS, CLASS, METHOD_ARR, Opcodes.INTEGER, METHOD, CLASS_ARR, CLASS},
            0,
            new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

        m.instructions.add(lInnerNext);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 5, new Object[] {CLASS, CLASS, CLASS, METHOD_ARR, Opcodes.INTEGER}, 0, new Object[0]
        ));
        m.instructions.add(new IincInsnNode(4, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInner));

        m.instructions.add(lInnerDone);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {CLASS, CLASS, CLASS}, 0, new Object[0]));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lNextClass));
        m.instructions.add(tryEnd);

        m.instructions.add(catchHandler);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {CLASS, CLASS, CLASS}, 1, new Object[] {LINKAGE_ERROR}
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));

        m.instructions.add(lNextClass);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {CLASS, CLASS, CLASS}, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLASS, "getSuperclass", "()" + CLASS_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

        m.instructions.add(lDone);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {CLASS, CLASS}, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));

        m.instructions.add(lFallback);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {CLASS, CLASS}, 0, new Object[0]));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(SYNCED_BE)));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    private static MethodNode createBecpIsApplicable(String desc, String resolveDesc) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            BECP_APPLICABLE,
            desc,
            null,
            null
        );
        LabelNode lCheck = new LabelNode();
        LabelNode lFalse = new LabelNode();

        // if (!(be instanceof SyncedBlockEntity)) return false;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SYNCED_BE));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        // Class<?> key = pkt.getClass();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()" + CLASS_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Class<?> target = oalgo$TARGET_BE.get(key);
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BECP, BECP_CACHE_FIELD, CHM_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false
        ));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CLASS));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (target == null) { target = oalgo$resolveTargetBe(key); oalgo$TARGET_BE.putIfAbsent(key, target); }
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheck));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BECP, BECP_RESOLVE, resolveDesc, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BECP, BECP_CACHE_FIELD, CHM_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));

        // return target.isInstance(be);
        m.instructions.add(lCheck);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4, new Object[] {BECP, BLOCK_ENTITY, CLASS, CLASS}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLASS, "isInstance", "(Ljava/lang/Object;)Z", false));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(lFalse);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {BECP, BLOCK_ENTITY}, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // --- 4. CarriageContraptionEntity ---
    private static byte[] patchCarriageContraptionEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String desc = "(" + COMPOUND_TAG_DESC + STRING_DESC + UUID_DESC + ")V";

        MethodNode helper = findMethod(cn, CARRIAGE_PUT_UUID, desc);
        if (helper == null || !callsMethod(helper, NBT_HELPER, "putUUID", desc)) {
            notes.add("CARRIAGE_ADD_PUT_UUID_GUARD");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                cn.methods.add(createGuardThirdArgNonNull(CARRIAGE_PUT_UUID, desc, UUID, "putUUID"));
                changed = true;
            }
        }

        MethodNode write = requireMethod(cn, "writeAdditional", WRITE_ADD_DESC);
        if (redirectStaticCall(write, NBT_HELPER, "putUUID", desc, CARRIAGE_ENT, CARRIAGE_PUT_UUID, false)) {
            notes.add("CARRIAGE_GUARD_TRAIN_ID");
            if (apply) {
                redirectStaticCall(write, NBT_HELPER, "putUUID", desc, CARRIAGE_ENT, CARRIAGE_PUT_UUID, true);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    // --- 5. BlueprintEntity ---
    private static byte[] patchBlueprintEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;

        MethodNode ctor = requireMethod(cn, "<init>", ENTITY_CTOR_DESC);
        if (!putsField(ctor, BLUEPRINT_ENT, "verticalOrientation", DIRECTION_DESC)) {
            notes.add("BLUEPRINT_INIT_VERTICAL_ORIENTATION");
            if (apply) {
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new FieldInsnNode(Opcodes.GETSTATIC, DIRECTION, "DOWN", DIRECTION_DESC));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, BLUEPRINT_ENT, "verticalOrientation", DIRECTION_DESC));
                ctor.instructions.insertBefore(findReturn(ctor), init);
                changed = true;
            }
        }

        String helperDesc = "(L" + BLUEPRINT_ENT + ";)" + DIRECTION_DESC;
        MethodNode helper = findMethod(cn, BLUEPRINT_GET_VO, helperDesc);
        if (helper == null || !readsField(helper, BLUEPRINT_ENT, "verticalOrientation", DIRECTION_DESC)) {
            notes.add("BLUEPRINT_ADD_GET_VO_HELPER");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    BLUEPRINT_GET_VO,
                    helperDesc,
                    null,
                    null
                );
                LabelNode lFallback = new LabelNode();
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, BLUEPRINT_ENT, "verticalOrientation", DIRECTION_DESC));
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new InsnNode(Opcodes.ARETURN));
                m.instructions.add(lFallback);
                m.instructions.add(new FrameNode(
                    Opcodes.F_NEW, 2, new Object[] {BLUEPRINT_ENT, DIRECTION}, 0, new Object[0]
                ));
                m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DIRECTION, "DOWN", DIRECTION_DESC));
                m.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(m);
                changed = true;
            }
        }

        MethodNode save = requireMethod(cn, "addAdditionalSaveData", "(" + VALUE_OUTPUT_DESC + ")V");
        if (!callsMethod(save, BLUEPRINT_ENT, BLUEPRINT_GET_VO, helperDesc)) {
            int hits = 0;
            for (AbstractInsnNode insn : save.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && BLUEPRINT_ENT.equals(fi.owner)
                    && "verticalOrientation".equals(fi.name)
                    && DIRECTION_DESC.equals(fi.desc)) {
                    hits++;
                    if (apply) {
                        save.instructions.set(
                            fi,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, BLUEPRINT_ENT, BLUEPRINT_GET_VO, helperDesc, false)
                        );
                    }
                }
            }
            if (hits != 1) {
                throw new IllegalStateException(
                    "Expected 1 getfield verticalOrientation in " + BLUEPRINT_ENT + ".addAdditionalSaveData, got " + hits
                );
            }
            notes.add("BLUEPRINT_GUARD_SAVE_VO");
            if (apply) changed = true;
        }

        return changed ? emitVerified(cn) : null;
    }

    // --- 6. GantryContraptionEntity ---
    private static byte[] patchGantryContraptionEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String desc = "(" + COMPOUND_TAG_DESC + STRING_DESC + ENUM_DESC + ")V";

        MethodNode helper = findMethod(cn, GANTRY_WRITE_ENUM, desc);
        if (helper == null || !callsMethod(helper, NBT_HELPER, "writeEnum", desc)) {
            notes.add("GANTRY_ADD_WRITE_ENUM_GUARD");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                cn.methods.add(createGuardThirdArgNonNull(GANTRY_WRITE_ENUM, desc, ENUM, "writeEnum"));
                changed = true;
            }
        }

        MethodNode write = requireMethod(cn, "writeAdditional", WRITE_ADD_DESC);
        if (redirectStaticCall(write, NBT_HELPER, "writeEnum", desc, GANTRY_ENT, GANTRY_WRITE_ENUM, false)) {
            notes.add("GANTRY_GUARD_MOVEMENT_AXIS");
            if (apply) {
                redirectStaticCall(write, NBT_HELPER, "writeEnum", desc, GANTRY_ENT, GANTRY_WRITE_ENUM, true);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static MethodNode createGuardThirdArgNonNull(String name, String desc, String arg2Type, String targetMethod) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            name,
            desc,
            null,
            null
        );
        LabelNode ret = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NBT_HELPER, targetMethod, desc, false));
        m.instructions.add(ret);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {COMPOUND_TAG, STRING, arg2Type}, 0, new Object[0]
        ));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    // --- 7. ControlledContraptionEntity ---
    private static byte[] patchControlledContraptionEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String helperDesc = "(L" + CONTROLLED_ENT + ";" + COMPOUND_TAG_DESC + ")V";

        MethodNode helper = findMethod(cn, CONTROLLED_WRITE_CR, helperDesc);
        if (helper == null || !callsMethod(helper, NBT_HELPER, "writeBlockPos", "(" + BLOCK_POS_DESC + ")" + TAG_DESC)) {
            notes.add("CONTROLLED_ADD_WRITE_CR_HELPER");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    CONTROLLED_WRITE_CR,
                    helperDesc,
                    null,
                    null
                );
                LabelNode ret = new LabelNode();
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CONTROLLED_ENT, "controllerPos", BLOCK_POS_DESC));
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new LdcInsnNode("ControllerRelative"));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, CONTROLLED_ENT, "blockPosition", "()" + BLOCK_POS_DESC, false
                ));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, BLOCK_POS, "subtract", "(" + VEC3I_DESC + ")" + BLOCK_POS_DESC, false
                ));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, NBT_HELPER, "writeBlockPos", "(" + BLOCK_POS_DESC + ")" + TAG_DESC, false
                ));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "put", "(" + STRING_DESC + TAG_DESC + ")" + TAG_DESC, false
                ));
                m.instructions.add(new InsnNode(Opcodes.POP));
                m.instructions.add(ret);
                m.instructions.add(new FrameNode(
                    Opcodes.F_NEW, 2, new Object[] {CONTROLLED_ENT, COMPOUND_TAG}, 0, new Object[0]
                ));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
                changed = true;
            }
        }

        MethodNode write = requireMethod(cn, "writeAdditional", WRITE_ADD_DESC);
        if (!callsMethod(write, CONTROLLED_ENT, CONTROLLED_WRITE_CR, helperDesc)) {
            List<AbstractInsnNode> seq = findControlledWriteSeq(write);
            if (seq == null) {
                throw new IllegalStateException(
                    "Expected ControllerRelative write sequence not found in " + CONTROLLED_ENT + ".writeAdditional"
                );
            }
            notes.add("CONTROLLED_GUARD_CONTROLLER_POS");
            if (apply) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTROLLED_ENT, CONTROLLED_WRITE_CR, helperDesc, false));
                write.instructions.insertBefore(seq.get(0), rep);
                for (AbstractInsnNode node : seq) {
                    write.instructions.remove(node);
                }
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static List<AbstractInsnNode> findControlledWriteSeq(MethodNode m) {
        List<AbstractInsnNode> match = null;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            AbstractInsnNode i0 = insn;
            if (!isVar(i0, Opcodes.ALOAD, 1)) continue;
            AbstractInsnNode i1 = nextReal(i0);
            AbstractInsnNode i2 = nextReal(i1);
            AbstractInsnNode i3 = nextReal(i2);
            AbstractInsnNode i4 = nextReal(i3);
            AbstractInsnNode i5 = nextReal(i4);
            AbstractInsnNode i6 = nextReal(i5);
            AbstractInsnNode i7 = nextReal(i6);
            AbstractInsnNode i8 = nextReal(i7);
            AbstractInsnNode i9 = nextReal(i8);
            if (i1 instanceof LdcInsnNode ldc && "ControllerRelative".equals(ldc.cst)
                && isVar(i2, Opcodes.ALOAD, 0)
                && isField(i3, Opcodes.GETFIELD, CONTROLLED_ENT, "controllerPos", BLOCK_POS_DESC)
                && isVar(i4, Opcodes.ALOAD, 0)
                && isMethod(i5, Opcodes.INVOKEVIRTUAL, CONTROLLED_ENT, "blockPosition", "()" + BLOCK_POS_DESC)
                && isMethod(i6, Opcodes.INVOKEVIRTUAL, BLOCK_POS, "subtract", "(" + VEC3I_DESC + ")" + BLOCK_POS_DESC)
                && isMethod(i7, Opcodes.INVOKESTATIC, NBT_HELPER, "writeBlockPos", "(" + BLOCK_POS_DESC + ")" + TAG_DESC)
                && isMethod(i8, Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "put", "(" + STRING_DESC + TAG_DESC + ")" + TAG_DESC)
                && i9 != null && i9.getOpcode() == Opcodes.POP
                && !hasControlTargetBetween(m, i0, i9)) {
                if (match != null) {
                    throw new IllegalStateException("Multiple ControllerRelative sequences found");
                }
                match = Arrays.asList(i0, i1, i2, i3, i4, i5, i6, i7, i8, i9);
            }
        }
        return match;
    }

    // --- 8. Contraption ---
    private static byte[] patchContraption(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String desc = "(" + LEVEL_DESC + COMPOUND_TAG_DESC + "Z)" + CONTRAPTION_DESC;
        MethodNode fromNbt = requireMethod(cn, "fromNBT", desc);

        VarInsnNode store = null;
        for (AbstractInsnNode insn : fromNbt.instructions.toArray()) {
            if (isMethod(insn, Opcodes.INVOKESTATIC, CONTRAPTION_TYPE, "fromType", "(" + STRING_DESC + ")" + CONTRAPTION_DESC)) {
                AbstractInsnNode n = nextReal(insn);
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                    if (store != null) {
                        throw new IllegalStateException("Multiple ContraptionType.fromType calls in Contraption.fromNBT");
                    }
                    store = vi;
                }
            }
        }
        if (store == null) {
            throw new IllegalStateException("Expected ContraptionType.fromType -> astore 4 not found in Contraption.fromNBT");
        }
        if (!hasNullReturnAfter(store, 4, true)) {
            notes.add("CONTRAPTION_FROM_NBT_NULL_CHECK");
            if (apply) {
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(new InsnNode(Opcodes.ACONST_NULL));
                guard.add(new InsnNode(Opcodes.ARETURN));
                guard.add(ok);
                guard.add(new FrameNode(
                    Opcodes.F_NEW,
                    5,
                    new Object[] {LEVEL, COMPOUND_TAG, Opcodes.INTEGER, STRING, CONTRAPTION},
                    0,
                    new Object[0]
                ));
                fromNbt.instructions.insert(store, guard);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    // --- 9. AbstractContraptionEntity ---
    private static byte[] patchAbstractContraptionEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String helperDesc = "(" + ABS_CONTR_ENT_DESC + COMPOUND_TAG_DESC + "Z)V";
        String fromNbtDesc = "(" + LEVEL_DESC + COMPOUND_TAG_DESC + "Z)" + CONTRAPTION_DESC;

        MethodNode helper = findMethod(cn, ABS_READ_CONTR, helperDesc);
        if (helper == null || !callsMethod(helper, COMPOUND_TAG, "contains", "(" + STRING_DESC + ")Z")
            || !callsMethod(helper, CONTRAPTION, "fromNBT", fromNbtDesc)) {
            notes.add("ABS_CONTR_ADD_READ_HELPER");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    ABS_READ_CONTR,
                    helperDesc,
                    null,
                    null
                );
                LabelNode lHas = new LabelNode();
                LabelNode lRet = new LabelNode();

                // if (!tag.contains("Contraption")) { self.contraption = null; return; }
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new LdcInsnNode("Contraption"));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "contains", "(" + STRING_DESC + ")Z", false
                ));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lHas));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ABS_CONTR_ENT, "contraption", CONTRAPTION_DESC));
                m.instructions.add(new InsnNode(Opcodes.RETURN));

                // Contraption c = Contraption.fromNBT(self.level(), tag.getCompoundOrEmpty("Contraption"), spawnData);
                m.instructions.add(lHas);
                m.instructions.add(new FrameNode(
                    Opcodes.F_NEW, 3, new Object[] {ABS_CONTR_ENT, COMPOUND_TAG, Opcodes.INTEGER}, 0, new Object[0]
                ));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABS_CONTR_ENT, "level", "()" + LEVEL_DESC, false));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new LdcInsnNode("Contraption"));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompoundOrEmpty", "(" + STRING_DESC + ")" + COMPOUND_TAG_DESC, false
                ));
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTRAPTION, "fromNBT", fromNbtDesc, false));
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

                // self.contraption = c; if (c != null) c.entity = self;
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ABS_CONTR_ENT, "contraption", CONTRAPTION_DESC));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CONTRAPTION, "entity", ABS_CONTR_ENT_DESC));

                m.instructions.add(lRet);
                m.instructions.add(new FrameNode(
                    Opcodes.F_NEW,
                    4,
                    new Object[] {ABS_CONTR_ENT, COMPOUND_TAG, Opcodes.INTEGER, CONTRAPTION},
                    0,
                    new Object[0]
                ));
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(m);
                changed = true;
            }
        }

        MethodNode read = requireMethod(cn, "readAdditional", READ_ADD_DESC);
        if (!callsMethod(read, ABS_CONTR_ENT, ABS_READ_CONTR, helperDesc)) {
            List<AbstractInsnNode> seq = findAbsContrReadSeq(read, fromNbtDesc);
            if (seq == null) {
                throw new IllegalStateException(
                    "Expected Contraption.fromNBT sequence not found in " + ABS_CONTR_ENT + ".readAdditional"
                );
            }
            notes.add("ABS_CONTR_GUARD_READ_ADDITIONAL");
            if (apply) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new VarInsnNode(Opcodes.ILOAD, 2));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ABS_CONTR_ENT, ABS_READ_CONTR, helperDesc, false));
                read.instructions.insertBefore(seq.get(0), rep);
                for (AbstractInsnNode node : seq) {
                    read.instructions.remove(node);
                }
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static List<AbstractInsnNode> findAbsContrReadSeq(MethodNode m, String fromNbtDesc) {
        List<AbstractInsnNode> match = null;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            AbstractInsnNode i0 = insn;
            if (!isVar(i0, Opcodes.ALOAD, 0)) continue;
            AbstractInsnNode i1 = nextReal(i0);
            AbstractInsnNode i2 = nextReal(i1);
            AbstractInsnNode i3 = nextReal(i2);
            AbstractInsnNode i4 = nextReal(i3);
            AbstractInsnNode i5 = nextReal(i4);
            AbstractInsnNode i6 = nextReal(i5);
            AbstractInsnNode i7 = nextReal(i6);
            AbstractInsnNode i8 = nextReal(i7);
            AbstractInsnNode i9 = nextReal(i8);
            AbstractInsnNode i10 = nextReal(i9);
            AbstractInsnNode i11 = nextReal(i10);
            AbstractInsnNode i12 = nextReal(i11);
            if (isVar(i1, Opcodes.ALOAD, 0)
                && isMethod(i2, Opcodes.INVOKEVIRTUAL, ABS_CONTR_ENT, "level", "()" + LEVEL_DESC)
                && isVar(i3, Opcodes.ALOAD, 1)
                && i4 instanceof LdcInsnNode ldc && "Contraption".equals(ldc.cst)
                && isMethod(i5, Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompoundOrEmpty", "(" + STRING_DESC + ")" + COMPOUND_TAG_DESC)
                && isVar(i6, Opcodes.ILOAD, 2)
                && isMethod(i7, Opcodes.INVOKESTATIC, CONTRAPTION, "fromNBT", fromNbtDesc)
                && isField(i8, Opcodes.PUTFIELD, ABS_CONTR_ENT, "contraption", CONTRAPTION_DESC)
                && isVar(i9, Opcodes.ALOAD, 0)
                && isField(i10, Opcodes.GETFIELD, ABS_CONTR_ENT, "contraption", CONTRAPTION_DESC)
                && isVar(i11, Opcodes.ALOAD, 0)
                && isField(i12, Opcodes.PUTFIELD, CONTRAPTION, "entity", ABS_CONTR_ENT_DESC)
                && !hasControlTargetBetween(m, i0, i12)) {
                if (match != null) {
                    throw new IllegalStateException("Multiple Contraption.fromNBT sequences found");
                }
                match = Arrays.asList(i0, i1, i2, i3, i4, i5, i6, i7, i8, i9, i10, i11, i12);
            }
        }
        return match;
    }

    // --- 10. MinecartContraptionItem ---
    private static byte[] patchMinecartContraptionItem(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String desc = "(" + LEVEL_DESC + ITEM_STACK_DESC + ABSTRACT_MINECART_DESC + DIRECTION_DESC + ")V";
        String fromNbtDesc = "(" + LEVEL_DESC + COMPOUND_TAG_DESC + "Z)" + CONTRAPTION_DESC;
        MethodNode add = requireMethod(cn, "addContraptionToMinecart", desc);

        VarInsnNode store = null;
        for (AbstractInsnNode insn : add.instructions.toArray()) {
            if (isMethod(insn, Opcodes.INVOKESTATIC, CONTRAPTION, "fromNBT", fromNbtDesc)) {
                AbstractInsnNode n = nextReal(insn);
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 6) {
                    if (store != null) {
                        throw new IllegalStateException("Multiple Contraption.fromNBT calls in " + MINECART_CONTR_ITEM);
                    }
                    store = vi;
                }
            }
        }
        if (store == null) {
            throw new IllegalStateException(
                "Expected Contraption.fromNBT -> astore 6 not found in " + MINECART_CONTR_ITEM + ".addContraptionToMinecart"
            );
        }
        if (!hasNullReturnAfter(store, 6, false)) {
            notes.add("MINECART_CONTR_NULL_CHECK");
            if (apply) {
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(ok);
                guard.add(new FrameNode(
                    Opcodes.F_NEW,
                    7,
                    new Object[] {LEVEL, ITEM_STACK, ABSTRACT_MINECART, DIRECTION, COMPOUND_TAG, DIRECTION, CONTRAPTION},
                    0,
                    new Object[0]
                ));
                add.instructions.insert(store, guard);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    // --- 11. PotatoProjectileEntity ---
    private static byte[] patchPotatoProjectileEntity(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;
        String helperDesc = "(L" + POTATO_ENT + ";)Z";

        MethodNode helper = findMethod(cn, POTATO_HAS_TYPE, helperDesc);
        if (helper == null || !callsMethod(helper, POTATO_ENT, "setItem", "(" + ITEM_STACK_DESC + ")V")) {
            notes.add("POTATO_ADD_HAS_TYPE_HELPER");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                cn.methods.add(createPotatoHasType(helperDesc));
                changed = true;
            }
        }

        changed |= guardPotatoMethod(cn, "tick", "()V", new Object[] {POTATO_ENT}, helperDesc, "POTATO_GUARD_TICK", notes, apply);
        changed |= guardPotatoMethod(
            cn, "onHitEntity", "(" + ENTITY_HIT_DESC + ")V", new Object[] {POTATO_ENT, ENTITY_HIT},
            helperDesc, "POTATO_GUARD_ON_HIT_ENTITY", notes, apply
        );
        changed |= guardPotatoMethod(
            cn, "onHitBlock", "(" + BLOCK_HIT_DESC + ")V", new Object[] {POTATO_ENT, BLOCK_HIT},
            helperDesc, "POTATO_GUARD_ON_HIT_BLOCK", notes, apply
        );

        return changed ? emitVerified(cn) : null;
    }

    private static boolean guardPotatoMethod(
        ClassNode cn, String name, String desc, Object[] entryLocals,
        String helperDesc, String note, List<String> notes, boolean apply
    ) {
        MethodNode m = requireMethod(cn, name, desc);
        if (callsMethod(m, POTATO_ENT, POTATO_HAS_TYPE, helperDesc)) {
            return false;
        }
        if (!readsField(m, POTATO_ENT, "type", POTATO_TYPE_DESC)) {
            throw new IllegalStateException("Expected read of field `type` in " + POTATO_ENT + "." + name + desc);
        }
        notes.add(note);
        if (!apply) {
            return false;
        }
        LabelNode cont = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, POTATO_ENT, POTATO_HAS_TYPE, helperDesc, false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, cont));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POTATO_ENT, "discard", "()V", false));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(cont);
        pre.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[0]));
        m.instructions.insertBefore(firstReal(m), pre);
        return true;
    }

    private static MethodNode createPotatoHasType(String desc) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            POTATO_HAS_TYPE,
            desc,
            null,
            null
        );
        LabelNode lTrue = new LabelNode();
        LabelNode lUseStack = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode lFalse = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, RUNTIME_EX));

        // if (self.type != null) return true;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, POTATO_ENT, "type", POTATO_TYPE_DESC));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lTrue));

        // ItemStack s = self.stack != null ? self.stack : ItemStack.EMPTY;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, POTATO_ENT, "stack", ITEM_STACK_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lUseStack));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", ITEM_STACK_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // try { self.setItem(s); } catch (RuntimeException ignored) { return false; }
        m.instructions.add(lUseStack);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {POTATO_ENT, ITEM_STACK}, 0, new Object[0]
        ));
        m.instructions.add(tryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POTATO_ENT, "setItem", "(" + ITEM_STACK_DESC + ")V", false));
        m.instructions.add(tryEnd);

        // return self.type != null;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, POTATO_ENT, "type", POTATO_TYPE_DESC));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));

        m.instructions.add(lTrue);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {POTATO_ENT}, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(catchHandler);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {POTATO_ENT, ITEM_STACK}, 1, new Object[] {RUNTIME_EX}
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));

        m.instructions.add(lFalse);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {POTATO_ENT}, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // --- ASM / Zip Helpers ---
    private static boolean hasNullReturnAfter(AbstractInsnNode anchor, int var, boolean returnsNull) {
        AbstractInsnNode i0 = nextReal(anchor);
        AbstractInsnNode i1 = nextReal(i0);
        if (!isVar(i0, Opcodes.ALOAD, var) || !(i1 instanceof JumpInsnNode ji) || ji.getOpcode() != Opcodes.IFNONNULL) {
            return false;
        }
        AbstractInsnNode i2 = nextReal(i1);
        if (returnsNull) {
            AbstractInsnNode i3 = nextReal(i2);
            return i2 != null && i2.getOpcode() == Opcodes.ACONST_NULL && i3 != null && i3.getOpcode() == Opcodes.ARETURN;
        }
        return i2 != null && i2.getOpcode() == Opcodes.RETURN;
    }

    private static boolean redirectStaticCall(
        MethodNode m, String origOwner, String origName, String desc,
        String newOwner, String newName, boolean apply
    ) {
        int origHits = 0;
        int newHits = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && desc.equals(mi.desc)) {
                if (origOwner.equals(mi.owner) && origName.equals(mi.name)) {
                    origHits++;
                    if (apply) {
                        mi.owner = newOwner;
                        mi.name = newName;
                    }
                } else if (newOwner.equals(mi.owner) && newName.equals(mi.name)) {
                    newHits++;
                }
            }
        }
        if (origHits == 1) return true;
        if (origHits == 0 && newHits == 1) return false;
        throw new IllegalStateException(
            "Unexpected call counts for " + origOwner + "." + origName + " in " + m.name + m.desc
                + " (orig=" + origHits + ", patched=" + newHits + ")"
        );
    }

    private static AbstractInsnNode firstReal(MethodNode m) {
        for (AbstractInsnNode cur = m.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        throw new IllegalStateException("Empty method " + m.name + m.desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        if (insn == null) return null;
        for (AbstractInsnNode cur = insn.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    private static boolean hasControlTargetBetween(MethodNode m, AbstractInsnNode start, AbstractInsnNode end) {
        Set<LabelNode> inner = new HashSet<>();
        for (AbstractInsnNode cur = start.getNext(); cur != null && cur != end; cur = cur.getNext()) {
            if (cur instanceof FrameNode) return true;
            if (cur instanceof LabelNode ln) inner.add(ln);
        }
        if (inner.isEmpty()) return false;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof JumpInsnNode ji && inner.contains(ji.label)) return true;
            if (insn instanceof TableSwitchInsnNode ts) {
                if (inner.contains(ts.dflt)) return true;
                for (LabelNode l : ts.labels) if (inner.contains(l)) return true;
            }
            if (insn instanceof LookupSwitchInsnNode ls) {
                if (inner.contains(ls.dflt)) return true;
                for (LabelNode l : ls.labels) if (inner.contains(l)) return true;
            }
        }
        if (m.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if (inner.contains(tcb.start) || inner.contains(tcb.end) || inner.contains(tcb.handler)) return true;
            }
        }
        return false;
    }

    private static boolean isVar(AbstractInsnNode insn, int opcode, int var) {
        return insn instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == var;
    }

    private static boolean isField(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof FieldInsnNode fi && fi.getOpcode() == opcode
            && owner.equals(fi.owner) && name.equals(fi.name) && desc.equals(fi.desc);
    }

    private static boolean isMethod(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof MethodInsnNode mi && mi.getOpcode() == opcode
            && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    private static boolean readsField(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (isField(insn, Opcodes.GETFIELD, owner, name, desc)) return true;
        }
        return false;
    }

    private static boolean putsField(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (isField(insn, Opcodes.PUTFIELD, owner, name, desc)) return true;
        }
        return false;
    }

    private static boolean putsStaticField(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (isField(insn, Opcodes.PUTSTATIC, owner, name, desc)) return true;
        }
        return false;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode findReturn(MethodNode mn) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) found = insn;
        }
        if (found == null) throw new IllegalStateException("No RETURN in " + mn.name + mn.desc);
        return found;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
        return m;
    }

    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[16384];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify stream + CRC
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
        if (!up.startsWith("META-INF/")) return false;
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) continue;
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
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


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2h_create_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2hCreateEntAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            check=False,
        )
        if comp.returncode != 0:
            err = (comp.stdout + comp.stderr).decode("utf-8", errors="replace")
            print("javac failed:\n" + err, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2hCreateEntAsmPatcher", mode, str(jar_path)],
            check=False,
        )
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / TARGET_JAR
    return p


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2h-4 Create entity & packet crash patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or Create jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or Create jar) to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    jar_path = resolve_target(args.apply if args.apply else args.check)
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc != 0:
        return rc
    if mode == "check":
        verify_zip_integrity(jar_path)
        dt = time.monotonic() - t0
        print(f"Checked {jar_path.name}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
