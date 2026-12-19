#!/usr/bin/env python3
"""Swarm Phase 2g-1 (#379) Playtest B6 bug-fix ASM patcher for MC 26.4.

Fixes the verified Playtest B6 runtime crashes and missing NeoForge 26.4
IMenuProviderExtension.writeClientSideData payloads across 3 owned jars
(21 classes, 24 sites; McJty-Suite-26.4.jar is intentionally untouched because
all 16 Run B6 rftoolsutility/xnet rows were confirmed stale-client-BE arena
race failures fixed in playtest-mod #387):

  1. Titanium-Suite-26.4.jar (1 class, 2 sites)
     - com/buuz135/industrial/module/ModuleTool:
       lambda$generateFeatures$26 (fluid capability) and
       lambda$generateFeatures$27 (energy capability) pass tile.getBackpack()
       directly to ItemAccess.forStack(...), which throws
       IllegalArgumentException("Expected stack to be non-empty.") when empty.
       Guard (stack == null || stack.isEmpty()) -> return null before forStack.

  2. oritech-2.0.0-exp18.jar (19 classes, 21 sites)
     - rearth/oritech/block/entity/addons/InventoryProxyAddonBlockEntity (3 sites):
       * getCachedController(): check level != null, controllerPos != null, and
         use instanceof MachineAddonController (returning null instead of
         blindly casting, which threw ClassCastException when unlinked because
         controllerOffset defaults to BlockPos.ZERO -> self).
       * createMenu(...): guard getCachedController() == null and
         getScreenProvider() == null -> return null (ServerPlayer.openMenu
         returns OptionalInt.empty() cleanly).
       * getTargetItemStorage(): guard getCachedController() == null -> return
         null before calling getInventoryForAddon().
     - 16 BlockEntity classes with empty-buffer writeClientSideData(menu, buf)
       (ExpandableEnergyStorageBlockEntity, ItemEnergyFrameInteractionBlockEntity,
       MachineBlockEntity, ParticleAcceleratorBlockEntity,
       ArcaneCatalystBlockEntity, StabilizedEnchanterBlockEntity,
       CyberneticAugmentationCenterEntity, AddonSplicerBlockEntity,
       DronePortEntity, EndericLaserBlockEntity, EnergyTransmissionPoleEntity,
       EquipmentChargerBlockEntity, TreeCutterBlockEntity,
       ItemFilterBlockEntity, PortableTankEntity, SchrodingersSafeBlockEntity):
       all 16 only call sendUpdate(SyncType.GUI_OPEN) or return without writing
       to buf, causing NeoForge 26.4 ServerPlayer.openMenu to send a vanilla
       ClientboundOpenScreenPacket (buf == null) and NPE on buf.readBlockPos().
       Insert buf.writeBlockPos(this.getBlockPos()) before return (matching
       RedstoneAddonBlockEntity).
     - 2 reactor port MenuProvider BlockEntities missing writeClientSideData
       (ReactorFuelPortEntity, ReactorCoolantAbsorberPortEntity):
       both open OritechScreenHandler (which calls buf.readBlockPos()). Add
       public void writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)
       writing buf.writeBlockPos(this.getBlockPos()).

  3. refinedstorage-neoforge-3.2.1-26.4.jar (1 class, 1 site)
     - com/refinedmods/refinedstorage/common/support/containermenu/ExtendedMenuProvider:
       MenuOpenerImpl.openExtendedMenu calls player.openMenu(provider) without
       encoding getMenuData() via getMenuCodec() after NeoForge 26.4 removed the
       2-arg openMenu overload, so all ExtendedMenuProvider screens received
       buf == null (NPE in ModInitializer$12.lambda$create$0:507). Add default
       writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf) on
       ExtendedMenuProvider (subinterface of MenuProvider -> IMenuProviderExtension)
       invoking codec.encode(buf, getMenuData()) when buf != null && codec != null.

Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames), full zip CRC/stream
verification (testzip), atomic replacement with retry, and ZIP_DEFLATED level 6
while preserving ZIP_STORED entries with exact file_size and CRC32.

Usage:
  python port/tools/patch_swarm_p2g_blocks_c_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_p2g_blocks_c_26_4.py --apply [mods_dir] [--asm-dir <dir>]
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

TIT_JAR = "Titanium-Suite-26.4.jar"
ORI_JAR = "oritech-2.0.0-exp18.jar"
RS_JAR = "refinedstorage-neoforge-3.2.1-26.4.jar"

ORI_WCSD_EXISTING: tuple[tuple[str, str], ...] = (
    ("ori_wcsd_exp_energy", "rearth/oritech/block/base/entity/ExpandableEnergyStorageBlockEntity.class"),
    ("ori_wcsd_frame", "rearth/oritech/block/base/entity/ItemEnergyFrameInteractionBlockEntity.class"),
    ("ori_wcsd_machine", "rearth/oritech/block/base/entity/MachineBlockEntity.class"),
    ("ori_wcsd_accel", "rearth/oritech/block/entity/accelerator/ParticleAcceleratorBlockEntity.class"),
    ("ori_wcsd_catalyst", "rearth/oritech/block/entity/arcane/ArcaneCatalystBlockEntity.class"),
    ("ori_wcsd_enchanter", "rearth/oritech/block/entity/arcane/StabilizedEnchanterBlockEntity.class"),
    ("ori_wcsd_augmenter", "rearth/oritech/block/entity/augmenter/CyberneticAugmentationCenterEntity.class"),
    ("ori_wcsd_splicer", "rearth/oritech/block/entity/interaction/AddonSplicerBlockEntity.class"),
    ("ori_wcsd_drone", "rearth/oritech/block/entity/interaction/DronePortEntity.class"),
    ("ori_wcsd_laser", "rearth/oritech/block/entity/interaction/EndericLaserBlockEntity.class"),
    ("ori_wcsd_pole", "rearth/oritech/block/entity/interaction/EnergyTransmissionPoleEntity.class"),
    ("ori_wcsd_charger", "rearth/oritech/block/entity/interaction/EquipmentChargerBlockEntity.class"),
    ("ori_wcsd_treecutter", "rearth/oritech/block/entity/interaction/TreeCutterBlockEntity.class"),
    ("ori_wcsd_filter", "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity.class"),
    ("ori_wcsd_tank", "rearth/oritech/block/entity/storage/PortableTankEntity.class"),
    ("ori_wcsd_safe", "rearth/oritech/block/entity/storage/SchrodingersSafeBlockEntity.class"),
)

ORI_WCSD_MISSING: tuple[tuple[str, str], ...] = (
    ("ori_add_wcsd_fuel", "rearth/oritech/block/entity/reactor/ReactorFuelPortEntity.class"),
    ("ori_add_wcsd_coolant", "rearth/oritech/block/entity/reactor/ReactorCoolantAbsorberPortEntity.class"),
)

# Existing classes to patch: (key, jar_name, class_entry)
TARGETS: tuple[tuple[str, str, str], ...] = (
    ("tit_modtool", TIT_JAR, "com/buuz135/industrial/module/ModuleTool.class"),
    ("ori_invproxy", ORI_JAR, "rearth/oritech/block/entity/addons/InventoryProxyAddonBlockEntity.class"),
    *((k, ORI_JAR, e) for k, e in ORI_WCSD_EXISTING),
    *((k, ORI_JAR, e) for k, e in ORI_WCSD_MISSING),
    ("rs_ext_mp", RS_JAR, "com/refinedmods/refinedstorage/common/support/containermenu/ExtendedMenuProvider.class"),
)

OWNED_JARS = frozenset({TIT_JAR, ORI_JAR, RS_JAR})
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SwarmP2gBlocksCAsmPatcher {
    private static final String OBJECT = "java/lang/Object";
    private static final String BOOLEAN = "java/lang/Boolean";
    private static final String BLOCKPOS = "net/minecraft/core/BlockPos";
    private static final String BLOCKPOS_DESC = "Lnet/minecraft/core/BlockPos;";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "Lnet/minecraft/world/level/Level;";
    private static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BE_DESC = "Lnet/minecraft/world/level/block/entity/BlockEntity;";
    private static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String FBB = "net/minecraft/network/FriendlyByteBuf";
    private static final String RFBB = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String ITEMSTACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEMSTACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String STREAM_ENCODER = "net/minecraft/network/codec/StreamEncoder";
    private static final String STREAM_ENCODER_DESC = "Lnet/minecraft/network/codec/StreamEncoder;";

    private static final String WCSD = "writeClientSideData";
    private static final String WCSD_2ARG_DESC = "(L" + MENU + ";L" + RFBB + ";)V";

    // Titanium-Suite
    private static final String TIT_INFBP = "com/buuz135/industrial/block/tool/tile/InfinityBackpackTile";

    // Oritech
    private static final String ORI_IPABE = "rearth/oritech/block/entity/addons/InventoryProxyAddonBlockEntity";
    private static final String ORI_IPSH = "rearth/oritech/client/ui/InventoryProxyScreenHandler";
    private static final String ORI_MAC = "rearth/oritech/util/MachineAddonController";
    private static final String ORI_MAC_DESC = "Lrearth/oritech/util/MachineAddonController;";
    private static final String ORI_SP = "rearth/oritech/util/ScreenProvider";
    private static final String ORI_SP_DESC = "Lrearth/oritech/util/ScreenProvider;";

    // Refined Storage
    private static final String RS_EMP = "com/refinedmods/refinedstorage/common/support/containermenu/ExtendedMenuProvider";

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2gBlocksCAsmPatcher (--check|--apply) (<key> <classFile>)...");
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
            byte[] raw = Files.readAllBytes(clsPath);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            int pending;
            if ("tit_modtool".equals(key)) {
                pending = patchModuleTool(cn);
            } else if ("ori_invproxy".equals(key)) {
                pending = patchInventoryProxy(cn);
            } else if (key.startsWith("ori_wcsd_")) {
                pending = patchOritechExistingWcsd(cn);
            } else if (key.startsWith("ori_add_wcsd_")) {
                pending = patchOritechAddWcsd(cn);
            } else if ("rs_ext_mp".equals(key)) {
                pending = patchRefinedStorageExtMp(cn);
            } else {
                throw new IllegalArgumentException("Unknown patch key: " + key);
            }

            if (pending == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + pending);
            } else {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(clsPath, cw.toByteArray());
                System.out.println("PATCHED|" + key + "|" + pending);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ((owner == null || owner.equals(mi.owner))
                        && name.equals(mi.name)
                        && (desc == null || desc.equals(mi.desc))) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasTypeInsn(MethodNode mn, int opcode, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == opcode && n instanceof TypeInsnNode ti && desc.equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasOpcode(MethodNode mn, int opcode) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == opcode) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFrameWithLocals(MethodNode mn, Object[] expected) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() == expected.length) {
                boolean match = true;
                for (int i = 0; i < expected.length; i++) {
                    if (!java.util.Objects.equals(fn.local.get(i), expected[i])) {
                        match = false;
                        break;
                    }
                }
                if (match && (fn.stack == null || fn.stack.isEmpty())) {
                    return true;
                }
            }
        }
        return false;
    }

    // ------------------------------------------------------------------
    // 1. Titanium-Suite: ModuleTool.lambda$generateFeatures$26 & $27
    // ------------------------------------------------------------------
    private static int patchModuleTool(ClassNode cn) {
        String[] targets = {
            "lambda$generateFeatures$26",
            "(L" + BE + ";L" + DIRECTION + ";)Lnet/neoforged/neoforge/transfer/ResourceHandler;",
            "lambda$generateFeatures$27",
            "(L" + BE + ";L" + DIRECTION + ";)Lnet/neoforged/neoforge/transfer/energy/EnergyHandler;"
        };
        int changed = 0;
        for (int i = 0; i < targets.length; i += 2) {
            String name = targets[i];
            String desc = targets[i + 1];
            MethodNode mn = findMethod(cn, name, desc);
            if (mn == null) {
                throw new IllegalStateException("ModuleTool missing " + name + desc);
            }
            if (callsMethod(mn, ITEMSTACK, "isEmpty", "()Z")) {
                continue;
            }
            MethodInsnNode getBp = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && TIT_INFBP.equals(mi.owner)
                        && "getBackpack".equals(mi.name)
                        && ("()" + ITEMSTACK_DESC).equals(mi.desc)) {
                    getBp = mi;
                    break;
                }
            }
            if (getBp == null) {
                throw new IllegalStateException("ModuleTool." + name + " missing getBackpack()");
            }
            AbstractInsnNode after = nextReal(getBp);
            if (!(after instanceof MethodInsnNode forStack)
                    || forStack.getOpcode() != Opcodes.INVOKESTATIC
                    || !ITEM_ACCESS.equals(forStack.owner)
                    || !"forStack".equals(forStack.name)) {
                throw new IllegalStateException("ModuleTool." + name + " unexpected insn after getBackpack()");
            }
            // Stack at getBp exit: [ItemStack]; locals: [BlockEntity, Direction, InfinityBackpackTile]
            LabelNode lblEmpty = new LabelNode();
            LabelNode lblNonEmpty = new LabelNode();
            Object[] locals = new Object[] {BE, DIRECTION, TIT_INFBP};
            Object[] stack = new Object[] {ITEMSTACK};
            InsnList guard = new InsnList();
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lblEmpty));
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEMSTACK, "isEmpty", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lblNonEmpty));
            guard.add(lblEmpty);
            guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack));
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lblNonEmpty);
            guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack));
            mn.instructions.insert(getBp, guard);
            changed++;
        }
        return changed;
    }

    // ------------------------------------------------------------------
    // 2a. Oritech: InventoryProxyAddonBlockEntity
    // ------------------------------------------------------------------
    private static int patchInventoryProxy(ClassNode cn) {
        int changed = 0;
        changed += patchIpGetCachedController(cn);
        changed += patchIpCreateMenu(cn);
        changed += patchIpGetTargetItemStorage(cn);
        return changed;
    }

    private static int patchIpGetCachedController(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getCachedController", "()" + ORI_MAC_DESC);
        if (mn == null) {
            throw new IllegalStateException("InventoryProxyAddonBlockEntity missing getCachedController()");
        }
        if (hasTypeInsn(mn, Opcodes.INSTANCEOF, ORI_MAC)
                && !callsMethod(mn, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;")
                && hasFrameWithLocals(mn, new Object[] {ORI_IPABE, ORI_MAC})) {
            return 0;
        }
        if (!hasTypeInsn(mn, Opcodes.CHECKCAST, ORI_MAC)) {
            throw new IllegalStateException("getCachedController() missing expected checkcast MachineAddonController");
        }
        InsnList insns = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lNoCache = new LabelNode();
        LabelNode lHasLevel = new LabelNode();
        LabelNode lHasPos = new LabelNode();
        LabelNode lNotMac = new LabelNode();
        insns.add(lStart);
        // if (this.cachedController != null) return this.cachedController;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, ORI_IPABE, "cachedController", ORI_MAC_DESC));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lNoCache));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ARETURN));
        // Level lvl = this.level; if (lvl == null) return null;
        insns.add(lNoCache);
        insns.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {ORI_IPABE, ORI_MAC}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, ORI_IPABE, "level", LEVEL_DESC));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ARETURN));
        // BlockPos cp = this.getControllerPos(); if (cp == null) return null;
        insns.add(lHasLevel);
        insns.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {ORI_IPABE, ORI_MAC, LEVEL}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORI_IPABE, "getControllerPos", "()" + BLOCKPOS_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasPos));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ARETURN));
        // BlockEntity be = lvl.getBlockEntity(cp);
        insns.add(lHasPos);
        insns.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] {ORI_IPABE, ORI_MAC, LEVEL, BLOCKPOS}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(" + BLOCKPOS_DESC + ")" + BE_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (be instanceof MachineAddonController mac) { this.cachedController = mac; return mac; }
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, ORI_MAC));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNotMac));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, ORI_MAC));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, ORI_IPABE, "cachedController", ORI_MAC_DESC));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new InsnNode(Opcodes.ARETURN));
        // return null;
        insns.add(lNotMac);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {ORI_IPABE}, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = insns;
        mn.localVariables = null;
        return 1;
    }

    private static int patchIpCreateMenu(ClassNode cn) {
        String desc = "(IL" + INVENTORY + ";L" + PLAYER + ";)L" + MENU + ";";
        MethodNode mn = findMethod(cn, "createMenu", desc);
        if (mn == null) {
            throw new IllegalStateException("InventoryProxyAddonBlockEntity missing createMenu");
        }
        if (hasOpcode(mn, Opcodes.IFNONNULL) && hasOpcode(mn, Opcodes.ACONST_NULL)) {
            return 0;
        }
        if (!callsMethod(mn, ORI_MAC, "getScreenProvider", "()" + ORI_SP_DESC)) {
            throw new IllegalStateException("createMenu missing expected getScreenProvider() call");
        }
        InsnList insns = new InsnList();
        LabelNode lHasMac = new LabelNode();
        LabelNode lHasSp = new LabelNode();
        // MachineAddonController mac = this.getCachedController(); if (mac == null) return null;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ORI_IPABE, "getCachedController", "()" + ORI_MAC_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasMac));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ARETURN));
        // ScreenProvider sp = mac.getScreenProvider(); if (sp == null) return null;
        insns.add(lHasMac);
        insns.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[] {ORI_IPABE, Opcodes.INTEGER, INVENTORY, PLAYER, ORI_MAC}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ORI_MAC, "getScreenProvider", "()" + ORI_SP_DESC, true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasSp));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ARETURN));
        // return new InventoryProxyScreenHandler(syncId, inv, this, sp, this.targetSlot);
        insns.add(lHasSp);
        insns.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[] {ORI_IPABE, Opcodes.INTEGER, INVENTORY, PLAYER, ORI_MAC, ORI_SP}, 0, new Object[0]));
        insns.add(new TypeInsnNode(Opcodes.NEW, ORI_IPSH));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, ORI_IPABE, "targetSlot", "I"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ORI_IPSH, "<init>",
            "(IL" + INVENTORY + ";" + BE_DESC + ORI_SP_DESC + "I)V", false));
        insns.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = insns;
        mn.localVariables = null;
        return 1;
    }

    private static int patchIpGetTargetItemStorage(ClassNode cn) {
        String desc = "()Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;";
        MethodNode mn = findMethod(cn, "getTargetItemStorage", desc);
        if (mn == null) {
            throw new IllegalStateException("InventoryProxyAddonBlockEntity missing getTargetItemStorage");
        }
        MethodInsnNode call = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && ORI_IPABE.equals(mi.owner)
                    && "getCachedController".equals(mi.name)
                    && ("()" + ORI_MAC_DESC).equals(mi.desc)) {
                call = mi;
                break;
            }
        }
        if (call == null) {
            throw new IllegalStateException("getTargetItemStorage missing getCachedController() call");
        }
        AbstractInsnNode store = nextReal(call);
        if (!(store instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ASTORE || vi.var != 2) {
            throw new IllegalStateException("getTargetItemStorage unexpected store after getCachedController()");
        }
        AbstractInsnNode load = nextReal(store);
        if (!(load instanceof VarInsnNode vload) || vload.getOpcode() != Opcodes.ALOAD || vload.var != 2) {
            throw new IllegalStateException("getTargetItemStorage unexpected load after astore 2");
        }
        AbstractInsnNode check = nextReal(load);
        if (check != null && check.getOpcode() == Opcodes.IFNONNULL) {
            return 0;
        }
        if (!(check instanceof MethodInsnNode inv)
                || inv.getOpcode() != Opcodes.INVOKEINTERFACE
                || !"getInventoryForAddon".equals(inv.name)) {
            throw new IllegalStateException("getTargetItemStorage unexpected insn after aload 2");
        }
        LabelNode lCtrlOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lCtrlOk));
        guard.add(new InsnNode(Opcodes.ACONST_NULL));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lCtrlOk);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {ORI_IPABE, BOOLEAN, ORI_MAC}, 0, new Object[0]));
        mn.instructions.insert(store, guard);
        return 1;
    }

    // ------------------------------------------------------------------
    // 2b. Oritech: 16 existing empty-buf writeClientSideData + 2 missing
    // ------------------------------------------------------------------
    private static InsnList buildWriteBlockPos() {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE, "getBlockPos", "()" + BLOCKPOS_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RFBB, "writeBlockPos",
            "(" + BLOCKPOS_DESC + ")L" + FBB + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        return il;
    }

    private static int patchOritechExistingWcsd(ClassNode cn) {
        MethodNode mn = findMethod(cn, WCSD, WCSD_2ARG_DESC);
        if (mn == null) {
            throw new IllegalStateException(cn.name + " missing " + WCSD + WCSD_2ARG_DESC);
        }
        if (callsMethod(mn, RFBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")L" + FBB + ";")) {
            return 0;
        }
        AbstractInsnNode ret = null;
        int retCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                retCount++;
            } else if (n instanceof JumpInsnNode) {
                throw new IllegalStateException(cn.name + "." + WCSD + " unexpectedly contains a branch");
            } else if (n instanceof MethodInsnNode mi && (RFBB.equals(mi.owner) || FBB.equals(mi.owner))) {
                throw new IllegalStateException(cn.name + "." + WCSD + " already calls buffer method " + mi.name);
            }
        }
        if (retCount != 1 || ret == null) {
            throw new IllegalStateException(cn.name + "." + WCSD + " expected 1 RETURN, found " + retCount);
        }
        mn.instructions.insertBefore(ret, buildWriteBlockPos());
        return 1;
    }

    private static int patchOritechAddWcsd(ClassNode cn) {
        MethodNode existing = findMethod(cn, WCSD, WCSD_2ARG_DESC);
        if (existing != null) {
            if (callsMethod(existing, RFBB, "writeBlockPos", "(" + BLOCKPOS_DESC + ")L" + FBB + ";")) {
                return 0;
            }
            throw new IllegalStateException(cn.name + " already has " + WCSD + " without writeBlockPos");
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_2ARG_DESC, null, null);
        mn.instructions.add(buildWriteBlockPos());
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return 1;
    }

    // ------------------------------------------------------------------
    // 3. Refined Storage: ExtendedMenuProvider default writeClientSideData
    // ------------------------------------------------------------------
    private static int patchRefinedStorageExtMp(ClassNode cn) {
        if ((cn.access & Opcodes.ACC_INTERFACE) == 0) {
            throw new IllegalStateException(cn.name + " is not an interface");
        }
        MethodNode existing = findMethod(cn, WCSD, WCSD_2ARG_DESC);
        if (existing != null) {
            if (callsMethod(existing, STREAM_ENCODER, "encode", "(L" + OBJECT + ";L" + OBJECT + ";)V")) {
                return 0;
            }
            throw new IllegalStateException(cn.name + " already declares " + WCSD + " without StreamEncoder.encode");
        }
        if (findMethod(cn, "getMenuCodec", "()" + STREAM_ENCODER_DESC) == null
                || findMethod(cn, "getMenuData", "()L" + OBJECT + ";") == null) {
            throw new IllegalStateException(cn.name + " missing getMenuCodec/getMenuData");
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, WCSD, WCSD_2ARG_DESC, null, null);
        LabelNode lEnd = new LabelNode();
        // if (buf == null) return;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        // StreamEncoder encoder = this.getMenuCodec(); if (encoder == null) return;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RS_EMP, "getMenuCodec",
            "()" + STREAM_ENCODER_DESC, true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        // encoder.encode(buf, this.getMenuData());
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RS_EMP, "getMenuData",
            "()L" + OBJECT + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM_ENCODER, "encode",
            "(L" + OBJECT + ";L" + OBJECT + ";)V", true));
        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {RS_EMP, MENU, RFBB}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return 1;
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
    src_path = work_dir / "SwarmP2gBlocksCAsmPatcher.java"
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


def rewrite_outer_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen_upd: set[str] = set()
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
                else:
                    _write_entry(zout, zi, zin.read(name), modified=False)
        missing = set(updates) - seen_upd
        if missing:
            raise RuntimeError(f"{jar_path.name}: missing updated entries {sorted(missing)}")
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"{jar_path.name}: corrupt entry after rewrite: {bad}")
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

    with tempfile.TemporaryDirectory(prefix="swarm_p2g_c_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_meta: dict[str, tuple[str, str]] = {}

        by_jar: dict[str, list[tuple[str, str]]] = {}
        for k, j, e in TARGETS:
            by_jar.setdefault(j, []).append((k, e))

        for jar_name, items in by_jar.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for k, cls_entry in items:
                    if cls_entry not in names:
                        raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                    tmp_cls = work_dir / f"{k}.class"
                    tmp_cls.write_bytes(zf.read(cls_entry))
                    key_to_file[k] = tmp_cls
                    key_to_meta[k] = (jar_name, cls_entry)
                    cli_args.extend([k, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2gBlocksCAsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        upd_by_jar: dict[str, dict[str, bytes]] = {}
        problems = 0
        patched_sites = 0

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            jar_name, cls_entry = key_to_meta[key]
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
                upd_by_jar.setdefault(jar_name, {})[cls_entry] = key_to_file[key].read_bytes()
                print(f"[PATCH] {loc} ({cnt} site(s))")
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

        if apply:
            jars_to_write = sorted(upd_by_jar)
            for jar_name in jars_to_write:
                rewrite_outer_jar(mods_dir / jar_name, upd_by_jar[jar_name])
            print(
                f"SUMMARY: applied {patched_sites} site(s) across "
                f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
            )
            return 0

        print(f"Checked {len(unique_jars)} jar(s) ({len(TARGETS)} class(es)): {problems} problem(s).")
        return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2g-1 (#379) Playtest B6 ASM patcher.")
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
