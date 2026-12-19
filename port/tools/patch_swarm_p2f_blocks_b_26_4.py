#!/usr/bin/env python3
"""Swarm Phase 2f-B (#367 + #371 + #373) Playtest B5 bug-fix ASM patcher for MC 26.4.

Fixes the verified Playtest B5 runtime crashes and missing NeoForge 26.4
IMenuProviderExtension.writeClientSideData implementations across 4 owned jars
(note: functionalstorage & industrialforegoing are merged inside Titanium-Suite):

  1. enderio-1.0.0.0-port-26.4+51b5c4ad37.jar (2 classes; preserves STORED endercore JiJ)
     - SolarPanelBlockEntity::getGenerationRate:
       boundSoul defaults to Soul.EMPTY (entityType() == null); guard via private
       static synthetic oalgo$getSolarSoul(Soul) returning null when entityType is null
       (fixes energetic/pulsating/vibrant_photovoltaic_module serverTick NPE).
     - EnchanterBlockEntity::writeClientSideData:
       write buf.writeBlockPos(getBlockPos()) matching MachineBlockEntity &
       CapacitorBankBlockEntity (fixes EnchanterMenu null-buffer IAE; note
       PaintedCraftingTableBlock uses vanilla CraftingMenu and already works).

  2. Titanium-Suite-26.4.jar (7 classes; includes #371 critical autosave fix)
     - MycelialDataManager (#371 critical autosave/shutdown crash):
       guard owner == null at entry of setGeneratorInfo (return), removeGeneratorInfo
       (return), getReactorAvailable (return new ArrayList<>()), and skip owner == null
       entries inside save() so unowned mycelial blocks never poison or crash autosave.
     - InfinityBackpackTile:
       guard (backpack == null || backpack.isEmpty()) -> return at entry of serverTick
       (fixes ItemAccess.forStack(ItemStack.EMPTY) IllegalArgumentException);
       add writeClientSideData writing BasicAddonContainer.getLocatorInstance().
     - ActiveTile::writeClientSideData:
       if menu instanceof BasicAddonContainer and locator != null, call
       LocatorFactory.writePacketBuffer(buf, locator) (fixes titanium:addon_container
       and all Titanium/IndustrialForegoing machine GUIs).
     - ItemInfinity::writeClientSideData:
       same BasicAddonContainer/BackpackContainer locator writer (fixes Infinity items
       and held InfinityBackpack).
     - ArmoryCabinetTile::writeClientSideData:
       write buf.writeBlockPos(getBlockPos()) +
       buf.writeNbt(getStorage().serializeNBT(buf.registries())) matching
       ArmoryCabinetMenu.readClientData.
     - ConveyorTile::writeClientSideData & TransporterTile::writeClientSideData:
       write buf.writeBlockPos(getBlockPos()) + buf.writeEnum(facing) matching
       ContainerConveyor / ContainerTransporter client constructors.

  3. Re-Avaritia-neoforge-26.4-1.4.4-release.jar (6 classes + 1 helper class)
     - BaseTileEntity::writeClientSideData:
       buf.writeBlockPos(getBlockPos()) (fixes NeutronCollectorTile,
       NeutronCompressorTile, and all 4 TierCraftTile tables).
     - CompressedChestTile::writeClientSideData:
       buf.writeBlockPos(getBlockPos()) matching CompressedChestMenu.
     - ChannelSelectMenuProvider::writeClientSideData:
       buf.writeBlockPos(tile.getBlockPos()) + buf.writeUUID(terminalOwner).
     - ChannelMenuProvider::writeClientSideData:
       pos, owner, locked, craftingMode, filter (max 64), sortType, viewType matching
       TesseractMenu.readInitialData.
     - TesseractTile::writeClientSideData:
       pos + owner, plus locked/craftingMode/filter/sortType/viewType when
       menu instanceof TesseractMenu (for direct openMenu(tile) callers).
     - InfinityChestBlock::useWithoutItem + OalgoInfinityChestMenuProvider:
       replace SimpleMenuProvider with SimpleMenuProvider subclass writing pos, owner,
       locked, filter (max 64), sortType, channelId matching InfinityChestMenu.

  4. cc-tweaked-26.4-forge-1.122.0.jar (1 class + 1 helper class)
     - PlatformHelperImpl::openMenu + OalgoContainerDataMenuProvider:
       preserve the dropped ContainerData parameter by wrapping MenuConstructor +
       Component in a SimpleMenuProvider subclass whose writeClientSideData calls
       data.toBytes(buf) when data != null (fixes AbstractComputerBlock / turtle /
       pocket / lectern GUIs; disk_drive & printer already use vanilla MenuType).

Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames), atomic replacement with
retry, and ZIP_DEFLATED level 6 while preserving ZIP_STORED entries (nested jars,
.ogg files, etc.) with exact file_size and CRC32.

Usage:
  python port/tools/patch_swarm_p2f_blocks_b_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_p2f_blocks_b_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

EIO_JAR = "enderio-1.0.0.0-port-26.4+51b5c4ad37.jar"
TIT_JAR = "Titanium-Suite-26.4.jar"
AVA_JAR = "Re-Avaritia-neoforge-26.4-1.4.4-release.jar"
CC_JAR = "cc-tweaked-26.4-forge-1.122.0.jar"

# Existing classes to patch: (key, jar_name, class_entry)
TARGETS: tuple[tuple[str, str, str], ...] = (
    ("eio_solar", EIO_JAR, "com/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity.class"),
    ("eio_enchanter", EIO_JAR, "com/enderio/enderio/content/enchanter/EnchanterBlockEntity.class"),
    ("tit_mycelial", TIT_JAR, "com/buuz135/industrial/worlddata/MycelialDataManager.class"),
    ("tit_infbp", TIT_JAR, "com/buuz135/industrial/block/tool/tile/InfinityBackpackTile.class"),
    ("tit_active", TIT_JAR, "com/hrznstudio/titanium/block/tile/ActiveTile.class"),
    ("tit_item_inf", TIT_JAR, "com/buuz135/industrial/item/infinity/ItemInfinity.class"),
    ("tit_armory", TIT_JAR, "com/buuz135/functionalstorage/block/tile/ArmoryCabinetTile.class"),
    ("tit_conveyor", TIT_JAR, "com/buuz135/industrial/block/transportstorage/tile/ConveyorTile.class"),
    ("tit_transporter", TIT_JAR, "com/buuz135/industrial/block/transportstorage/tile/TransporterTile.class"),
    ("ava_base_tile", AVA_JAR, "committee/nova/mods/avaritia/api/common/tile/BaseTileEntity.class"),
    ("ava_comp_chest", AVA_JAR, "committee/nova/mods/avaritia/common/tile/CompressedChestTile.class"),
    ("ava_csmp", AVA_JAR, "committee/nova/mods/avaritia/common/menu/provider/ChannelSelectMenuProvider.class"),
    ("ava_cmp", AVA_JAR, "committee/nova/mods/avaritia/common/menu/provider/ChannelMenuProvider.class"),
    ("ava_tes_tile", AVA_JAR, "committee/nova/mods/avaritia/common/tile/TesseractTile.class"),
    ("ava_ic_blk", AVA_JAR, "committee/nova/mods/avaritia/common/block/chest/InfinityChestBlock.class"),
    ("cc_platform", CC_JAR, "dan200/computercraft/shared/platform/PlatformHelperImpl.class"),
)

# Synthetic helper classes generated into target jars: (key, jar_name, class_entry)
GENERATED: tuple[tuple[str, str, str], ...] = (
    ("gen_ava_ic_mp", AVA_JAR, "committee/nova/mods/avaritia/common/block/chest/OalgoInfinityChestMenuProvider.class"),
    ("gen_cc_cd_mp", CC_JAR, "dan200/computercraft/shared/platform/OalgoContainerDataMenuProvider.class"),
)

OWNED_JARS = frozenset({EIO_JAR, TIT_JAR, AVA_JAR, CC_JAR})
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SwarmP2fBlocksBAsmPatcher {
    // Common MC / NeoForge / JDK descriptors
    private static final String OBJECT = "java/lang/Object";
    private static final String STRING = "java/lang/String";
    private static final String STRING_DESC = "Ljava/lang/String;";
    private static final String UUID = "java/util/UUID";
    private static final String UUID_DESC = "Ljava/util/UUID;";
    private static final String ARRAYLIST = "java/util/ArrayList";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String BLOCKPOS = "net/minecraft/core/BlockPos";
    private static final String BLOCKPOS_DESC = "Lnet/minecraft/core/BlockPos;";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String DIRECTION_DESC = "Lnet/minecraft/core/Direction;";
    private static final String BLOCKSTATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCKSTATE_DESC = "Lnet/minecraft/world/level/block/state/BlockState;";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "Lnet/minecraft/world/level/Level;";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String COMPONENT_DESC = "Lnet/minecraft/network/chat/Component;";
    private static final String MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String MENU_CTOR = "net/minecraft/world/inventory/MenuConstructor";
    private static final String MENU_CTOR_DESC = "Lnet/minecraft/world/inventory/MenuConstructor;";
    private static final String MENU_PROVIDER_DESC = "Lnet/minecraft/world/MenuProvider;";
    private static final String SIMPLE_MP = "net/minecraft/world/SimpleMenuProvider";
    private static final String FBB = "net/minecraft/network/FriendlyByteBuf";
    private static final String FBB_DESC = "Lnet/minecraft/network/FriendlyByteBuf;";
    private static final String RFBB = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String ITEMSTACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEMSTACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    private static final String COMPOUND = "net/minecraft/nbt/CompoundTag";
    private static final String COMPOUND_DESC = "Lnet/minecraft/nbt/CompoundTag;";
    private static final String TAG_DESC = "Lnet/minecraft/nbt/Tag;";
    private static final String HG_PROVIDER = "net/minecraft/core/HolderGetter$Provider";
    private static final String HG_PROVIDER_DESC = "Lnet/minecraft/core/HolderGetter$Provider;";
    private static final String WCSD = "writeClientSideData";
    private static final String WCSD_DESC =
        "(L" + SERVER_PLAYER + ";L" + MENU + ";L" + RFBB + ";)V";

    // EnderIO
    private static final String EIO_SOLAR = "com/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity";
    private static final String EIO_SOUL = "com/enderio/enderio/api/soul/Soul";
    private static final String EIO_SOLAR_SOUL = "com/enderio/enderio/foundation/datamap/SolarSoul";
    private static final String EIO_DATAMAPS = "com/enderio/enderio/init/EIODataMaps";
    private static final String EIO_DATAMAP_TYPE = "net/neoforged/neoforge/registries/datamaps/DataMapType";
    private static final String EIO_ENCHANTER = "com/enderio/enderio/content/enchanter/EnchanterBlockEntity";
    private static final String ENTITY_TYPE = "net/minecraft/world/entity/EntityType";
    private static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";

    // Titanium-Suite
    private static final String TIT_MYCELIAL = "com/buuz135/industrial/worlddata/MycelialDataManager";
    private static final String TIT_IMGT = "com/buuz135/industrial/block/generator/mycelial/IMycelialGeneratorType";
    private static final String TIT_INFBP = "com/buuz135/industrial/block/tool/tile/InfinityBackpackTile";
    private static final String TIT_ACTIVE = "com/hrznstudio/titanium/block/tile/ActiveTile";
    private static final String TIT_ITEM_INF = "com/buuz135/industrial/item/infinity/ItemInfinity";
    private static final String TIT_BAC = "com/hrznstudio/titanium/container/BasicAddonContainer";
    private static final String TIT_LOC_FAC = "com/hrznstudio/titanium/network/locator/LocatorFactory";
    private static final String TIT_LOC_INST = "com/hrznstudio/titanium/network/locator/LocatorInstance";
    private static final String TIT_ARMORY = "com/buuz135/functionalstorage/block/tile/ArmoryCabinetTile";
    private static final String TIT_ARMORY_H = "com/buuz135/functionalstorage/inventory/ArmoryCabinetInventoryHandler";
    private static final String TIT_CONVEYOR = "com/buuz135/industrial/block/transportstorage/tile/ConveyorTile";
    private static final String TIT_CONV_MENU = "com/buuz135/industrial/gui/conveyor/ContainerConveyor";
    private static final String TIT_TRANSPORTER = "com/buuz135/industrial/block/transportstorage/tile/TransporterTile";
    private static final String TIT_TRANS_MENU = "com/buuz135/industrial/gui/transporter/ContainerTransporter";

    // Re-Avaritia
    private static final String AVA_BASE_TILE = "committee/nova/mods/avaritia/api/common/tile/BaseTileEntity";
    private static final String AVA_COMP_CHEST = "committee/nova/mods/avaritia/common/tile/CompressedChestTile";
    private static final String AVA_CSMP = "committee/nova/mods/avaritia/common/menu/provider/ChannelSelectMenuProvider";
    private static final String AVA_CMP = "committee/nova/mods/avaritia/common/menu/provider/ChannelMenuProvider";
    private static final String AVA_TES_TILE = "committee/nova/mods/avaritia/common/tile/TesseractTile";
    private static final String AVA_TES_MENU = "committee/nova/mods/avaritia/common/menu/TesseractMenu";
    private static final String AVA_IC_BLK = "committee/nova/mods/avaritia/common/block/chest/InfinityChestBlock";
    private static final String AVA_IC_TILE = "committee/nova/mods/avaritia/common/tile/InfinityChestTile";
    private static final String AVA_IC_MP = "committee/nova/mods/avaritia/common/block/chest/OalgoInfinityChestMenuProvider";

    // CC:Tweaked
    private static final String CC_PHI = "dan200/computercraft/shared/platform/PlatformHelperImpl";
    private static final String CC_CD = "dan200/computercraft/shared/network/container/ContainerData";
    private static final String CC_CD_MP = "dan200/computercraft/shared/platform/OalgoContainerDataMenuProvider";

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2fBlocksBAsmPatcher (--check|--apply) (<key> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        for (int i = 1; i < args.length; i += 2) {
            String key = args[i];
            Path clsPath = Path.of(args[i + 1]);
            if (key.startsWith("gen_")) {
                byte[] expected = generateHelper(key);
                if (Files.isRegularFile(clsPath) && Arrays.equals(Files.readAllBytes(clsPath), expected)) {
                    System.out.println("OK|" + key);
                } else if (!apply) {
                    System.out.println("PENDING|" + key + "|1");
                } else {
                    Files.write(clsPath, expected);
                    System.out.println("PATCHED|" + key + "|1");
                }
                continue;
            }

            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            int changed;
            try {
                changed = dispatch(key, cn);
            } catch (RuntimeException ex) {
                System.err.println("ERROR|" + key + "|" + ex.getMessage());
                System.exit(2);
                return;
            }

            if (changed == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + changed);
            } else {
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(clsPath, cw.toByteArray());
                System.out.println("PATCHED|" + key + "|" + changed);
            }
        }
    }

    private static int dispatch(String key, ClassNode cn) {
        switch (key) {
            case "eio_solar": return patchEioSolar(cn);
            case "eio_enchanter": return addWriteBlockPos(cn, EIO_ENCHANTER);
            case "tit_mycelial": return patchMycelial(cn);
            case "tit_infbp": return patchInfinityBackpackTile(cn);
            case "tit_active": return addWriteLocator(cn, TIT_ACTIVE);
            case "tit_item_inf": return addWriteLocator(cn, TIT_ITEM_INF);
            case "tit_armory": return addArmoryWriter(cn);
            case "tit_conveyor": return addPosAndDirWriter(cn, TIT_CONVEYOR, TIT_CONV_MENU);
            case "tit_transporter": return addPosAndDirWriter(cn, TIT_TRANSPORTER, TIT_TRANS_MENU);
            case "ava_base_tile": return addWriteBlockPos(cn, AVA_BASE_TILE);
            case "ava_comp_chest": return addWriteBlockPos(cn, AVA_COMP_CHEST);
            case "ava_csmp": return addChannelSelectWriter(cn);
            case "ava_cmp": return addChannelMenuWriter(cn);
            case "ava_tes_tile": return addTesseractTileWriter(cn);
            case "ava_ic_blk": return patchInfinityChestBlock(cn);
            case "cc_platform": return patchCcPlatformHelper(cn);
            default: throw new IllegalArgumentException("Unknown target key: " + key);
        }
    }

    private static byte[] generateHelper(String key) {
        switch (key) {
            case "gen_ava_ic_mp": return buildInfinityChestMenuProvider();
            case "gen_cc_cd_mp": return buildCcContainerDataMenuProvider();
            default: throw new IllegalArgumentException("Unknown generated key: " + key);
        }
    }

    private static void expectClass(ClassNode cn, String expected) {
        if (!expected.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name + " (expected " + expected + ")");
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static AbstractInsnNode firstReal(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                return n;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) {
                return c;
            }
        }
        return null;
    }

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode m = (MethodInsnNode) n;
                if (owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasType(MethodNode mn, int op, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode && n.getOpcode() == op && desc.equals(((TypeInsnNode) n).desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode) || n.getOpcode() != op) {
            return false;
        }
        MethodInsnNode m = (MethodInsnNode) n;
        return owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc);
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof FieldInsnNode) || n.getOpcode() != op) {
            return false;
        }
        FieldInsnNode f = (FieldInsnNode) n;
        return owner.equals(f.owner) && name.equals(f.name) && desc.equals(f.desc);
    }

    private static Object[] wcsdLocals(String owner) {
        return new Object[] { owner, SERVER_PLAYER, MENU, RFBB };
    }

    private static boolean isPatchedWcsd(MethodNode mn, String... requiredCalls) {
        for (int i = 0; i < requiredCalls.length; i += 3) {
            if (!hasCall(mn, requiredCalls[i], requiredCalls[i + 1], requiredCalls[i + 2])) {
                return false;
            }
        }
        return true;
    }

    // --- 1. EnderIO SolarPanelBlockEntity ---
    private static int patchEioSolar(ClassNode cn) {
        expectClass(cn, EIO_SOLAR);
        String helperName = "oalgo$getSolarSoul";
        String helperDesc = "(L" + EIO_SOUL + ";)L" + EIO_SOLAR_SOUL + ";";
        MethodNode gen = requireMethod(cn, "getGenerationRate", "()I");
        MethodNode helper = findMethod(cn, helperName, helperDesc);
        boolean callsHelper = hasCall(gen, EIO_SOLAR, helperName, helperDesc);
        boolean callsEntityType = hasCall(gen, EIO_SOUL, "entityType", "()L" + ENTITY_TYPE + ";");
        if (helper != null && callsHelper && !callsEntityType) {
            return 0;
        }
        if (helper != null || callsHelper) {
            throw new IllegalStateException("Partially patched SolarPanelBlockEntity");
        }
        // Match: entityType(), builtInRegistryHolder(), GETSTATIC SOLAR_SOUL, getData(DataMapType), checkcast SolarSoul
        AbstractInsnNode m0 = null;
        for (AbstractInsnNode n = firstReal(gen); n != null; n = nextReal(n)) {
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, EIO_SOUL, "entityType", "()L" + ENTITY_TYPE + ";")) {
                AbstractInsnNode m1 = nextReal(n);
                AbstractInsnNode m2 = m1 == null ? null : nextReal(m1);
                AbstractInsnNode m3 = m2 == null ? null : nextReal(m2);
                AbstractInsnNode m4 = m3 == null ? null : nextReal(m3);
                if (isMethod(m1, Opcodes.INVOKEVIRTUAL, ENTITY_TYPE, "builtInRegistryHolder", "()L" + HOLDER_REF + ";")
                    && isField(m2, Opcodes.GETSTATIC, EIO_DATAMAPS, "SOLAR_SOUL", "L" + EIO_DATAMAP_TYPE + ";")
                    && isMethod(m3, Opcodes.INVOKEVIRTUAL, HOLDER_REF, "getData", "(L" + EIO_DATAMAP_TYPE + ";)Ljava/lang/Object;")
                    && m4 instanceof TypeInsnNode && m4.getOpcode() == Opcodes.CHECKCAST
                    && EIO_SOLAR_SOUL.equals(((TypeInsnNode) m4).desc)) {
                    m0 = n;
                    gen.instructions.insertBefore(m0, new MethodInsnNode(Opcodes.INVOKESTATIC, EIO_SOLAR, helperName, helperDesc, false));
                    gen.instructions.remove(m0);
                    gen.instructions.remove(m1);
                    gen.instructions.remove(m2);
                    gen.instructions.remove(m3);
                    gen.instructions.remove(m4);
                    break;
                }
            }
        }
        if (m0 == null) {
            throw new IllegalStateException("Could not match boundSoul.entityType() sequence in SolarPanelBlockEntity.getGenerationRate");
        }
        gen.maxStack = 0;
        gen.maxLocals = 0;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
        InsnList il = h.instructions;
        LabelNode lNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EIO_SOUL, "entityType", "()L" + ENTITY_TYPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TYPE, "builtInRegistryHolder", "()L" + HOLDER_REF + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EIO_DATAMAPS, "SOLAR_SOUL", "L" + EIO_DATAMAP_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "getData", "(L" + EIO_DATAMAP_TYPE + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, EIO_SOLAR_SOUL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { EIO_SOUL }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 0;
        h.maxLocals = 0;
        cn.methods.add(h);
        return 1;
    }

    // --- Shared: buf.writeBlockPos(this.getBlockPos()) ---
    private static int addWriteBlockPos(ClassNode cn, String owner) {
        expectClass(cn, owner);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing, owner, "getBlockPos", "()" + BLOCKPOS_DESC, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC)) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + owner);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // --- Shared Titanium: if (menu instanceof BasicAddonContainer bac && bac.getLocatorInstance() != null) LocatorFactory.writePacketBuffer(buf, loc) ---
    private static int addWriteLocator(ClassNode cn, String owner) {
        expectClass(cn, owner);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing,
                TIT_BAC, "getLocatorInstance", "()L" + TIT_LOC_INST + ";",
                TIT_LOC_FAC, "writePacketBuffer", "(L" + RFBB + ";L" + TIT_LOC_INST + ";)V")) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + owner);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TIT_BAC));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TIT_BAC));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIT_BAC, "getLocatorInstance", "()L" + TIT_LOC_INST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TIT_LOC_FAC, "writePacketBuffer", "(L" + RFBB + ";L" + TIT_LOC_INST + ";)V", false));
        il.add(lRet);
        Object[] loc = wcsdLocals(owner);
        il.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // --- 2a. MycelialDataManager (#371) ---
    private static boolean startsWithNullGuardOnVar0(MethodNode mn) {
        AbstractInsnNode r0 = firstReal(mn);
        AbstractInsnNode r1 = r0 == null ? null : nextReal(r0);
        return r0 instanceof VarInsnNode && r0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) r0).var == 0
            && r1 instanceof JumpInsnNode && r1.getOpcode() == Opcodes.IFNONNULL;
    }

    private static int patchMycelial(ClassNode cn) {
        expectClass(cn, TIT_MYCELIAL);
        String setDesc = "(" + STRING_DESC + LEVEL_DESC + BLOCKPOS_DESC + "L" + TIT_IMGT + ";)V";
        String getDesc = "(" + STRING_DESC + LEVEL_DESC + "Z)Ljava/util/List;";
        String saveDesc = "(" + COMPOUND_DESC + HG_PROVIDER_DESC + ")" + COMPOUND_DESC;

        MethodNode setM = requireMethod(cn, "setGeneratorInfo", setDesc);
        MethodNode remM = requireMethod(cn, "removeGeneratorInfo", setDesc);
        MethodNode getM = requireMethod(cn, "getReactorAvailable", getDesc);
        MethodNode saveM = requireMethod(cn, "save", saveDesc);

        int changed = 0;
        if (!startsWithNullGuardOnVar0(setM)) {
            AbstractInsnNode target = firstReal(setM);
            LabelNode lCont = new LabelNode();
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.add(new JumpInsnNode(Opcodes.IFNONNULL, lCont));
            p.add(new InsnNode(Opcodes.RETURN));
            p.add(lCont);
            p.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] { STRING, LEVEL, BLOCKPOS, TIT_IMGT }, 0, new Object[0]));
            setM.instructions.insertBefore(target, p);
            setM.maxStack = 0;
            setM.maxLocals = 0;
            changed++;
        }
        if (!startsWithNullGuardOnVar0(remM)) {
            AbstractInsnNode target = firstReal(remM);
            LabelNode lCont = new LabelNode();
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.add(new JumpInsnNode(Opcodes.IFNONNULL, lCont));
            p.add(new InsnNode(Opcodes.RETURN));
            p.add(lCont);
            p.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] { STRING, LEVEL, BLOCKPOS, TIT_IMGT }, 0, new Object[0]));
            remM.instructions.insertBefore(target, p);
            remM.maxStack = 0;
            remM.maxLocals = 0;
            changed++;
        }
        if (!startsWithNullGuardOnVar0(getM)) {
            AbstractInsnNode target = firstReal(getM);
            LabelNode lCont = new LabelNode();
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.add(new JumpInsnNode(Opcodes.IFNONNULL, lCont));
            p.add(new TypeInsnNode(Opcodes.NEW, ARRAYLIST));
            p.add(new InsnNode(Opcodes.DUP));
            p.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "()V", false));
            p.add(new InsnNode(Opcodes.ARETURN));
            p.add(lCont);
            p.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { STRING, LEVEL, Opcodes.INTEGER }, 0, new Object[0]));
            getM.instructions.insertBefore(target, p);
            getM.maxStack = 0;
            getM.maxLocals = 0;
            changed++;
        }

        // save(): find outer loop header (aload 4; hasNext) and astore 5 (String owner)
        LabelNode outerLoop = null;
        VarInsnNode astore5 = null;
        for (AbstractInsnNode n = saveM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (outerLoop == null && n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 4) {
                AbstractInsnNode nr = nextReal(n);
                if (isMethod(nr, Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z")) {
                    for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                        if (b instanceof LabelNode) {
                            outerLoop = (LabelNode) b;
                            break;
                        }
                        if (b.getOpcode() >= 0) {
                            break;
                        }
                    }
                }
            }
            if (astore5 == null && n instanceof TypeInsnNode && n.getOpcode() == Opcodes.CHECKCAST && STRING.equals(((TypeInsnNode) n).desc)) {
                AbstractInsnNode nr = nextReal(n);
                if (nr instanceof VarInsnNode && nr.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) nr).var == 5) {
                    astore5 = (VarInsnNode) nr;
                }
            }
        }
        if (outerLoop == null || astore5 == null) {
            throw new IllegalStateException("Could not match outer owner loop in MycelialDataManager.save");
        }
        AbstractInsnNode after5 = nextReal(astore5);
        AbstractInsnNode after5b = after5 == null ? null : nextReal(after5);
        boolean saveGuarded = after5 instanceof VarInsnNode && after5.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) after5).var == 5
            && after5b instanceof JumpInsnNode && after5b.getOpcode() == Opcodes.IFNULL && ((JumpInsnNode) after5b).label == outerLoop;
        if (!saveGuarded) {
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 5));
            p.add(new JumpInsnNode(Opcodes.IFNULL, outerLoop));
            saveM.instructions.insert(astore5, p);
            saveM.maxStack = 0;
            saveM.maxLocals = 0;
            changed++;
        }
        return changed;
    }

    // --- 2b. InfinityBackpackTile ---
    private static int patchInfinityBackpackTile(ClassNode cn) {
        expectClass(cn, TIT_INFBP);
        int changed = 0;
        String tickDesc = "(" + LEVEL_DESC + BLOCKPOS_DESC + BLOCKSTATE_DESC + "L" + TIT_INFBP + ";)V";
        MethodNode tick = requireMethod(cn, "serverTick", tickDesc);
        AbstractInsnNode r0 = firstReal(tick);
        AbstractInsnNode r1 = r0 == null ? null : nextReal(r0);
        boolean tickGuarded = r0 instanceof VarInsnNode && r0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) r0).var == 0
            && isField(r1, Opcodes.GETFIELD, TIT_INFBP, "backpack", ITEMSTACK_DESC);
        if (!tickGuarded) {
            LabelNode lRet = new LabelNode();
            LabelNode lCont = new LabelNode();
            Object[] loc = new Object[] { TIT_INFBP, LEVEL, BLOCKPOS, BLOCKSTATE, TIT_INFBP };
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.add(new FieldInsnNode(Opcodes.GETFIELD, TIT_INFBP, "backpack", ITEMSTACK_DESC));
            p.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            p.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.add(new FieldInsnNode(Opcodes.GETFIELD, TIT_INFBP, "backpack", ITEMSTACK_DESC));
            p.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
            p.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            p.add(lRet);
            p.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[0]));
            p.add(new InsnNode(Opcodes.RETURN));
            p.add(lCont);
            p.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[0]));
            tick.instructions.insertBefore(r0, p);
            tick.maxStack = 0;
            tick.maxLocals = 0;
            changed++;
        }
        changed += addWriteLocator(cn, TIT_INFBP);
        return changed;
    }

    // --- 2e. ArmoryCabinetTile ---
    private static int addArmoryWriter(ClassNode cn) {
        expectClass(cn, TIT_ARMORY);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing,
                TIT_ARMORY, "getStorage", "()L" + TIT_ARMORY_H + ";",
                TIT_ARMORY_H, "serializeNBT", "(" + HG_PROVIDER_DESC + ")" + COMPOUND_DESC,
                FBB, "writeNbt", "(" + TAG_DESC + ")" + FBB_DESC)) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + TIT_ARMORY);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIT_ARMORY, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIT_ARMORY, "getStorage", "()L" + TIT_ARMORY_H + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RFBB, "registries", "()" + HG_PROVIDER_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIT_ARMORY_H, "serializeNBT", "(" + HG_PROVIDER_DESC + ")" + COMPOUND_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeNbt", "(" + TAG_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // --- 2f. ConveyorTile & TransporterTile ---
    private static int addPosAndDirWriter(ClassNode cn, String owner, String menuCls) {
        expectClass(cn, owner);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing,
                menuCls, "getFacing", "()" + DIRECTION_DESC,
                FBB, "writeEnum", "(Ljava/lang/Enum;)" + FBB_DESC)) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + owner);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lDef = new LabelNode();
        LabelNode lWrite = new LabelNode();
        Object[] loc4 = wcsdLocals(owner);
        Object[] loc5 = new Object[] { owner, SERVER_PLAYER, MENU, RFBB, DIRECTION };

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, menuCls));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDef));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, menuCls));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, menuCls, "getFacing", "()" + DIRECTION_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lWrite));

        il.add(lDef);
        il.add(new FrameNode(Opcodes.F_NEW, loc4.length, loc4, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIRECTION, "NORTH", DIRECTION_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lWrite);
        il.add(new FrameNode(Opcodes.F_NEW, loc5.length, loc5, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeEnum", "(Ljava/lang/Enum;)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // Helpers for null-safe UUID (with optional fallback to player.getUUID()) and String (max 64)
    private static void emitWriteUuid(InsnList il, Object[] baseLocals, int tmpSlot, boolean fallbackPlayer) {
        // Expects UUID on top of stack; stores into tmpSlot, writes via ALOAD 3 (buf).
        // baseLocals covers slots [0..tmpSlot-1].
        Object[] withTmp = Arrays.copyOf(baseLocals, baseLocals.length + 1);
        withTmp[baseLocals.length] = UUID;
        LabelNode lZero = new LabelNode();
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        if (fallbackPlayer) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getUUID", "()" + UUID_DESC, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOk));
            il.add(lZero);
            il.add(new FrameNode(Opcodes.F_NEW, withTmp.length, withTmp, 0, new Object[0]));
        }
        il.add(new TypeInsnNode(Opcodes.NEW, UUID));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, UUID, "<init>", "(JJ)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, withTmp.length, withTmp, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeUUID", "(" + UUID_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
    }

    private static void emitWriteUtf64(InsnList il, Object[] baseLocals, int tmpSlot) {
        Object[] withTmp = Arrays.copyOf(baseLocals, baseLocals.length + 1);
        withTmp[baseLocals.length] = STRING;
        LabelNode lOk = new LabelNode();
        LabelNode lWrite = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        il.add(new LdcInsnNode(""));
        il.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
        il.add(new JumpInsnNode(Opcodes.GOTO, lWrite));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, withTmp.length, withTmp, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRING, "length", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lWrite));
        il.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRING, "substring", "(II)" + STRING_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
        il.add(lWrite);
        il.add(new FrameNode(Opcodes.F_NEW, withTmp.length, withTmp, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeUtf", "(" + STRING_DESC + "I)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
    }

    private static void emitWriteTesseractFields(InsnList il, Object[] baseLocals, int tileSlot, int tmpSlot, boolean fullAlways) {
        // tile is already in tileSlot (0 for TesseractTile, 4 for record providers).
        // baseLocals covers slots [0..tmpSlot-1].
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getTerminalOwner", "()" + UUID_DESC, false));
        emitWriteUuid(il, baseLocals, tmpSlot, true);

        LabelNode lRet = new LabelNode();
        if (!fullAlways) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, AVA_TES_MENU));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        }
        // locked, craftingMode, filter, sortType, viewType
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "isLocked", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBoolean", "(Z)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "isCraftingMode", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBoolean", "(Z)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getFilter", "()" + STRING_DESC, false));
        emitWriteUtf64(il, baseLocals, tmpSlot);

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getSortType", "()B", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeByte", "(I)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, tileSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getViewType", "()B", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeByte", "(I)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));

        if (!fullAlways) {
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[0]));
        }
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // --- 3c. ChannelSelectMenuProvider ---
    private static int addChannelSelectWriter(ClassNode cn) {
        expectClass(cn, AVA_CSMP);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing,
                AVA_TES_TILE, "getTerminalOwner", "()" + UUID_DESC,
                FBB, "writeUUID", "(" + UUID_DESC + ")" + FBB_DESC)) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + AVA_CSMP);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AVA_CSMP, "tile", "L" + AVA_TES_TILE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_TES_TILE, "getTerminalOwner", "()" + UUID_DESC, false));
        emitWriteUuid(il, new Object[] { AVA_CSMP, SERVER_PLAYER, MENU, RFBB, AVA_TES_TILE }, 5, true);
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // --- 3d. ChannelMenuProvider ---
    private static int addChannelMenuWriter(ClassNode cn) {
        expectClass(cn, AVA_CMP);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing,
                AVA_TES_TILE, "getViewType", "()B",
                FBB, "writeByte", "(I)" + FBB_DESC)) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + AVA_CMP);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AVA_CMP, "tile", "L" + AVA_TES_TILE + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        emitWriteTesseractFields(mn.instructions, new Object[] { AVA_CMP, SERVER_PLAYER, MENU, RFBB, AVA_TES_TILE }, 4, 5, true);
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // --- 3e. TesseractTile ---
    private static int addTesseractTileWriter(ClassNode cn) {
        expectClass(cn, AVA_TES_TILE);
        MethodNode existing = findMethod(cn, WCSD, WCSD_DESC);
        if (existing != null) {
            if (isPatchedWcsd(existing, AVA_TES_TILE, "getViewType", "()B") && hasType(existing, Opcodes.INSTANCEOF, AVA_TES_MENU)) {
                return 0;
            }
            throw new IllegalStateException("Unexpected existing writeClientSideData in " + AVA_TES_TILE);
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        emitWriteTesseractFields(mn.instructions, wcsdLocals(AVA_TES_TILE), 0, 4, false);
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
        return 1;
    }

    // --- 3f. InfinityChestBlock + OalgoInfinityChestMenuProvider ---
    private static int patchInfinityChestBlock(ClassNode cn) {
        expectClass(cn, AVA_IC_BLK);
        String desc = "(" + BLOCKSTATE_DESC + LEVEL_DESC + BLOCKPOS_DESC + "L" + PLAYER + ";Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;";
        MethodNode mn = requireMethod(cn, "useWithoutItem", desc);
        String newCtorDesc = "(" + MENU_CTOR_DESC + COMPONENT_DESC + "L" + AVA_IC_TILE + ";)V";
        if (hasCall(mn, AVA_IC_MP, "<init>", newCtorDesc)) {
            return 0;
        }
        String oldCtorDesc = "(" + MENU_CTOR_DESC + COMPONENT_DESC + ")V";
        int replaced = 0;
        for (AbstractInsnNode n = firstReal(mn); n != null; n = nextReal(n)) {
            if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.NEW && SIMPLE_MP.equals(((TypeInsnNode) n).desc)) {
                // Find matching INVOKESPECIAL SimpleMenuProvider.<init> shortly after
                AbstractInsnNode dup = nextReal(n);
                AbstractInsnNode al7 = dup == null ? null : nextReal(dup);
                AbstractInsnNode indy = al7 == null ? null : nextReal(al7);
                AbstractInsnNode title = indy == null ? null : nextReal(indy);
                AbstractInsnNode init = title == null ? null : nextReal(title);
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                    && al7 instanceof VarInsnNode && al7.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) al7).var == 7
                    && isMethod(init, Opcodes.INVOKESPECIAL, SIMPLE_MP, "<init>", oldCtorDesc)) {
                    ((TypeInsnNode) n).desc = AVA_IC_MP;
                    mn.instructions.insertBefore(init, new VarInsnNode(Opcodes.ALOAD, 7));
                    MethodInsnNode mi = (MethodInsnNode) init;
                    mi.owner = AVA_IC_MP;
                    mi.desc = newCtorDesc;
                    replaced++;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 SimpleMenuProvider in InfinityChestBlock.useWithoutItem, replaced=" + replaced);
        }
        mn.maxStack = 0;
        mn.maxLocals = 0;
        return 1;
    }

    private static byte[] buildInfinityChestMenuProvider() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER | Opcodes.ACC_SYNTHETIC;
        cn.name = AVA_IC_MP;
        cn.superName = SIMPLE_MP;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "tile", "L" + AVA_IC_TILE + ";", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(" + MENU_CTOR_DESC + COMPONENT_DESC + "L" + AVA_IC_TILE + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SIMPLE_MP, "<init>", "(" + MENU_CTOR_DESC + COMPONENT_DESC + ")V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, AVA_IC_MP, "tile", "L" + AVA_IC_TILE + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode w = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        InsnList il = w.instructions;
        Object[] base = new Object[] { AVA_IC_MP, SERVER_PLAYER, MENU, RFBB, AVA_IC_TILE };
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, AVA_IC_MP, "tile", "L" + AVA_IC_TILE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // pos
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_IC_TILE, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        // owner
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_IC_TILE, "getOwner", "()" + UUID_DESC, false));
        emitWriteUuid(il, base, 5, true);
        // locked
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_IC_TILE, "isLocked", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeBoolean", "(Z)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        // filter (max 64)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_IC_TILE, "getFilter", "()" + STRING_DESC, false));
        emitWriteUtf64(il, base, 5);
        // sortType
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_IC_TILE, "getSortType", "()B", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FBB, "writeByte", "(I)" + FBB_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        // channelId
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AVA_IC_TILE, "getChannelID", "()" + UUID_DESC, false));
        emitWriteUuid(il, base, 5, false);
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 4. CC:Tweaked PlatformHelperImpl + OalgoContainerDataMenuProvider ---
    private static int patchCcPlatformHelper(ClassNode cn) {
        expectClass(cn, CC_PHI);
        String desc = "(L" + PLAYER + ";" + COMPONENT_DESC + MENU_CTOR_DESC + "L" + CC_CD + ";)V";
        MethodNode mn = requireMethod(cn, "openMenu", desc);
        String newCtorDesc = "(" + MENU_CTOR_DESC + COMPONENT_DESC + "L" + CC_CD + ";)V";
        if (hasCall(mn, CC_CD_MP, "<init>", newCtorDesc)) {
            return 0;
        }
        List<AbstractInsnNode> insns = new ArrayList<>();
        for (AbstractInsnNode n = firstReal(mn); n != null; n = nextReal(n)) {
            insns.add(n);
        }
        boolean orig = insns.size() == 9
            && insns.get(0) instanceof VarInsnNode && insns.get(0).getOpcode() == Opcodes.ALOAD && ((VarInsnNode) insns.get(0)).var == 1
            && insns.get(1) instanceof TypeInsnNode && insns.get(1).getOpcode() == Opcodes.NEW && SIMPLE_MP.equals(((TypeInsnNode) insns.get(1)).desc)
            && insns.get(2).getOpcode() == Opcodes.DUP
            && insns.get(3) instanceof VarInsnNode && insns.get(3).getOpcode() == Opcodes.ALOAD && ((VarInsnNode) insns.get(3)).var == 3
            && insns.get(4) instanceof VarInsnNode && insns.get(4).getOpcode() == Opcodes.ALOAD && ((VarInsnNode) insns.get(4)).var == 2
            && isMethod(insns.get(5), Opcodes.INVOKESPECIAL, SIMPLE_MP, "<init>", "(" + MENU_CTOR_DESC + COMPONENT_DESC + ")V")
            && isMethod(insns.get(6), Opcodes.INVOKEVIRTUAL, PLAYER, "openMenu", "(" + MENU_PROVIDER_DESC + ")Ljava/util/OptionalInt;")
            && insns.get(7).getOpcode() == Opcodes.POP
            && insns.get(8).getOpcode() == Opcodes.RETURN;
        if (!orig) {
            throw new IllegalStateException("Unexpected PlatformHelperImpl.openMenu bytecode (insns=" + insns.size() + ")");
        }
        ((TypeInsnNode) insns.get(1)).desc = CC_CD_MP;
        mn.instructions.insertBefore(insns.get(5), new VarInsnNode(Opcodes.ALOAD, 4));
        MethodInsnNode mi = (MethodInsnNode) insns.get(5);
        mi.owner = CC_CD_MP;
        mi.desc = newCtorDesc;
        mn.maxStack = 0;
        mn.maxLocals = 0;
        return 1;
    }

    private static byte[] buildCcContainerDataMenuProvider() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER | Opcodes.ACC_SYNTHETIC;
        cn.name = CC_CD_MP;
        cn.superName = SIMPLE_MP;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "data", "L" + CC_CD + ";", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(" + MENU_CTOR_DESC + COMPONENT_DESC + "L" + CC_CD + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SIMPLE_MP, "<init>", "(" + MENU_CTOR_DESC + COMPONENT_DESC + ")V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CC_CD_MP, "data", "L" + CC_CD + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode w = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_DESC, null, null);
        LabelNode lRet = new LabelNode();
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CC_CD_MP, "data", "L" + CC_CD + ";"));
        w.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CC_CD_MP, "data", "L" + CC_CD + ";"));
        w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        w.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CC_CD, "toBytes", "(L" + RFBB + ";)V", true));
        w.instructions.add(lRet);
        Object[] loc = wcsdLocals(CC_CD_MP);
        w.instructions.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[0]));
        w.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def _default_java() -> Path:
    env = os.environ.get("OALGO_JAVA_EXE")
    if env:
        return Path(env)
    exe = "java.exe" if os.name == "nt" else "java"
    bundled = CLIENT_DIR / "runtime" / "java-25" / "bin" / exe
    if bundled.is_file():
        return bundled
    found = shutil.which("java")
    return Path(found) if found else bundled


def _default_javac() -> Path:
    env = os.environ.get("OALGO_JAVAC_EXE")
    if env:
        return Path(env)
    exe = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2*"), reverse=True))
    for home in homes:
        cand = home / "bin" / exe
        if cand.is_file():
            return cand
    found = shutil.which("javac")
    return Path(found) if found else Path(exe)


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2fBlocksBAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, payload: bytes, modified: bool) -> None:
    zinfo = zipfile.ZipInfo(
        filename=zi.filename,
        date_time=FIXED_ZIP_TIME if modified else zi.date_time,
    )
    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
    zinfo.compress_type = ctype
    zinfo.external_attr = zi.external_attr
    if not modified:
        zinfo.comment = zi.comment
        zinfo.extra = zi.extra
    if ctype == zipfile.ZIP_STORED:
        zinfo.file_size = len(payload)
        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
        zout.writestr(zinfo, payload)
    else:
        zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)


def rewrite_outer_jar(jar_path: Path, updates: dict[str, bytes], additions: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen_upd: set[str] = set()
        seen_add: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    seen_upd.add(name)
                    _write_entry(zout, zi, updates[name], modified=True)
                elif name in additions:
                    seen_add.add(name)
                    _write_entry(zout, zi, additions[name], modified=True)
                else:
                    _write_entry(zout, zi, zin.read(name), modified=False)
            for name in sorted(set(additions) - seen_add):
                zi = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, additions[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        missing = set(updates) - seen_upd
        if missing:
            raise RuntimeError(f"{jar_path.name}: missing updated entries {sorted(missing)}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    unique_jars = sorted(OWNED_JARS)
    missing_jars = [j for j in unique_jars if not (mods_dir / j).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="swarm_p2f_b_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_meta: dict[str, tuple[str, str, bool]] = {}

        by_jar: dict[str, list[tuple[str, str, str, bool]]] = {}
        for k, j, e in TARGETS:
            by_jar.setdefault(j, []).append((k, j, e, False))
        for k, j, e in GENERATED:
            by_jar.setdefault(j, []).append((k, j, e, True))

        for jar_name, items in by_jar.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for k, _, cls_entry, is_gen in items:
                    tmp_cls = work_dir / f"{k}.class"
                    if is_gen:
                        if cls_entry in names:
                            tmp_cls.write_bytes(zf.read(cls_entry))
                    else:
                        if cls_entry not in names:
                            raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                        tmp_cls.write_bytes(zf.read(cls_entry))
                    key_to_file[k] = tmp_cls
                    key_to_meta[k] = (jar_name, cls_entry, is_gen)
                    cli_args.extend([k, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2fBlocksBAsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        upd_by_jar: dict[str, dict[str, bytes]] = {}
        add_by_jar: dict[str, dict[str, bytes]] = {}
        problems = 0
        patched_sites = 0

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            jar_name, cls_entry, is_gen = key_to_meta[key]
            loc = f"{jar_name} :: {cls_entry}"
            if status == "OK":
                print(f"[{'SKIP' if apply else 'OK':5s}] {loc}")
            elif status == "PENDING":
                cnt = int(parts[2])
                print(f"[FAIL ] {loc} ({cnt} site(s) pending)")
                problems += cnt
            elif status == "PATCHED":
                cnt = int(parts[2])
                patched_sites += cnt
                payload = key_to_file[key].read_bytes()
                if is_gen:
                    add_by_jar.setdefault(jar_name, {})[cls_entry] = payload
                else:
                    upd_by_jar.setdefault(jar_name, {})[cls_entry] = payload
                print(f"[PATCH] {loc} ({cnt} site(s))")
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

        if apply:
            jars_to_write = sorted(set(upd_by_jar) | set(add_by_jar))
            for jar_name in jars_to_write:
                rewrite_outer_jar(
                    mods_dir / jar_name,
                    upd_by_jar.get(jar_name, {}),
                    add_by_jar.get(jar_name, {}),
                )
            print(
                f"SUMMARY: applied {patched_sites} site(s) across "
                f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
            )
            return 0

        total_cls = len(TARGETS) + len(GENERATED)
        print(f"Checked {len(unique_jars)} jar(s) ({total_cls} class(es)): {problems} problem(s).")
        return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2f-B (#367/#371) Playtest B5 ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(_default_java()), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(_default_javac()), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return run_patcher(
        mods_dir=mods_dir,
        apply=args.apply,
        asm_dir=Path(args.asm_dir),
        java_exe=Path(args.java),
        javac_exe=Path(args.javac),
    )


if __name__ == "__main__":
    raise SystemExit(main())
