#!/usr/bin/env python3
"""Batch 7 (39 Food, Farming, Delight, Let's Do & Building/Decor jars) patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta:
1. ASM Bytecode Fixes (validated via OW2 ASM CheckClassAdapter):
   - FramedBlocks-12.0.0.jar: deduplicate FBContent.getBlockEntities() with Stream.distinct()
     in CreateCompat$GuardedAccess.init() to fix duplicate BlockEntityType registration error.
   - rechiseled-1.3.0-neoforge-mc26.4.jar: update ChiselAllWidget.<clinit> CHISEL_TEXTURE
     from "item/chisel" -> "screen/chisel" (paired with gui.json + blocks.json sprite split).
   - supplementaries-26.1.2-4.0.3-neoforge.jar: always register default THROWABLE_SLIMEBALL
     entity renderer during RegisterEvent(ENTITY_RENDERER) (replacing AmendmentsCompat skip
     check in ClientRegistry.registerEntityRenderers with ICONST_0; AmendmentsClient still
     applies 3D override in AddLayers without triggering missing-renderer WARN); suppress
     Lithium SingleBlockViewException ERROR log spam in BlockUtil.getBlockEntitySafely.
   - endersdelight-26.4-1.3.0.jar: scope @EventBusSubscriber on EnderPhasingHandler with
     modid = "endersdelight".
   - barbequesdelight-1.3.0.jar, cuisinedelight-1.2.11.jar, fruitsdelight-1.2.14+2.jar
     (bundled META-INF/jarjar/l2core-3.0.8+16.jar): capture ReloadableServerResources
     getRegistryLookup() in PacketHandlerWithConfig.addReloadListeners and use it (or
     BuiltInRegistries.REGISTRY fallback) in ConfigReloadListener.addJson instead of
     RegistryAccess.EMPTY, fixing 9 l2serial "Can't access registry" ERRORs.

2. Resource, Blockstate, Model, Atlas, Texture, Tag & Packaging Fixes:
   - suppsquared-neoforge-26.4-1.2.18.jar: migrate metal_frame, metal_brace, metal_cross_brace
     blockstates from obsolete model loader "supplementaries:frame_block" (*_loader*.json)
     to MC 26.4 blockstate dispatcher "type": "supplementaries:frame_block", remove the 4
     obsolete metal_*_loader*.json files, and mark supplementaries:item_shelf optional in
     data/suppsquared/tags/block/item_shelves.json.
   - supplementaries-26.1.2-4.0.3-neoforge.jar: fix spring_launcher_head.json parent
     (piston_launcher_head -> spring_launcher_head), add entity.plunderer.cannon_use to
     sounds.json, add missing particle/fallback texture refs on timber_*_overlay,
     jar_boat_ship, plants/simple/bush*, cross_template, tinted_cross_template,
     template_potted_azalea_bush, plants/root, goblet_liquid, and book_dyeable.
   - fruitsdelight-1.2.14+2.jar: migrate durian_helmet from removed neoforge:separate_transforms
     to MC 26.4 minecraft:select (display_context=head -> durian_helmet_base, fallback ->
     durian_helmet), copy durian_top.png -> textures/item/durian_helmet_top.png for single
     items-atlas rendering, and bind all texture vars in durian_helmet_base.json.
   - rechiseled-1.3.0-neoforge-mc26.4.jar: remove rechiseled:item/chisel from
     atlases/blocks.json, copy item/chisel.png -> screen/chisel.png, and update gui.json.
   - amendments-26.1.2-3.1.1-neoforge.jar: fix JSON syntax error in lang/es_mx.json line 33,
     update special_models/bell_chain.json (block/chain -> minecraft:block/iron_chain), and
     add particle/#content defaults to cauldron_level_*.json templates.
   - All 7 [Let's Do] jars (beachparty, bloomingnature, farm_and_charm, herbalbrews, meadow,
     vinery, wildernature):
     * Fix all 32 block-atlas rejections (item/* textures referenced in block models:
       meadow:firewood_pile_chopped, beachparty:palm_sprout/potted_palm_sprout,
       bloomingnature 22 sapling/potted_sapling models, vinery 4 sapling/potted_sapling models)
       by mirroring textures to textures/block/*.png and updating block model refs.
     * Fix minecraft:block/chain -> minecraft:block/iron_chain in farm_and_charm & meadow.
     * Fix beachparty hanging_coconut_age0..2 bogus cube_all parent, sand_seastars item
       parent, pressure_plate_inventory particle, and #missing faces.
     * Fix bloomingnature 11 *_window_inventory particle refs and swamp_cypress_door #missing.
     * Fix farm_and_charm cooking_saucepan missing texture and 21 #missing model faces.
     * Fix herbalbrews 5 tea/coffee #missing model faces.
     * Fix meadow furnace_cobblestone, heart_patterned_window, flower_pot/wooly_cow_spawn_egg,
       bed template texture, window_pane_inventory particle, and 6 #missing model faces.
     * Fix vinery clark_wine/cristel_wine particle, 4 #missing faces, and legacy item models.
     * Fix wildernature bison_trophy #missing faces.
   - Delight & Decor jars (corn_delight, oceansdelight, dungeonsdelight, expandeddelight,
     ubesdelight, veggiesdelight, barbequesdelight, culturaldelights, minersdelight,
     mynethersdelight, nourished, cratedelight, storagedelight, cookingforblockheads,
     ends_delight):
     * Migrate legacy Farmer's Delight paths (tray_top -> tray, tray_pie_leftover ->
       shepherds_pie_leftovers, shepherds_pie_block_leftover -> shepherds_pie_block_leftovers,
       pie/pie_slice1..3 -> template_pie/template_pie_slice1..3, crop_cross -> template_crop_cross).
     * Fix ubesdelight template_rolling_pin_3d / flat_handheld_item_flipped unresolved refs.
     * Fix dungeonsdelight wormroot_stalk atlas/particle and 5 #missing models.
     * Fix veggiesdelight, barbequesdelight, expandeddelight, minersdelight, mynethersdelight
       #missing faces & particle refs.
     * Fix culturaldelights missing smoked_corn/fried_eggplant_pasta/bamboo_mat/silt_brick_counter
       textures + rustic_loaf* block-atlas particle refs.
     * Remove dead refmap in minersdelight.mixins.json.
     * Move nourished's 18 uppercase data/nourished/config/*.md docs -> META-INF/nourished_config_docs/,
       lowercase FD_nutrient_weights.json -> fd_nutrient_weights.json, migrate nourished_guide
       Modonomicon book (7 categories + 61 entries) to 26.4 schema (entry type, BookIcon/ItemStackTemplate
       "id", STRICT_IDENTIFIER category/parents, entry_read -> none), and add
       assets/nourished/items/nourished_book.json.
     * Strip UTF-8 BOM from all JSON/mcmeta files across Batch 7 jars.

Usage:
    python port/tools/patch_food_decor_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
    python port/tools/patch_food_decor_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

from jar_tools import find_java_tool as find_jdk_tool

BATCH7_JARS = (
    "amendments-26.1.2-3.1.1-neoforge.jar",
    "barbequesdelight-1.3.0.jar",
    "chefsdelight-26.4-1.0.6.jar",
    "comforts-neoforge-16.0.0+26.4.jar",
    "connectedglass-1.1.14-neoforge-mc26.4.jar",
    "cookingforblockheads-neoforge-26.4-26.4.0.1.jar",
    "corn_delight-1.1.8-1.21.1.jar",
    "cratedelight-26.09.15-26.4-neoforge.jar",
    "cuisinedelight-1.2.11.jar",
    "culturaldelights-26.4-0.19.8.jar",
    "delightful-neoforge-26.4-3.8.1.jar",
    "dungeonsdelight-neoforge-26.4-1.5.2.jar",
    "Ecologics-NeoFab-26.4-2.8.1.jar",
    "endersdelight-26.4-1.3.0.jar",
    "ends_delight-26.4-2.6.1+neoforge.1.21.1.jar",
    "expandeddelight-0.1.4.jar",
    "FarmersDelight-26.4-1.3.0.jar",
    "farmingforblockheads-neoforge-26.4-26.4.0.1.jar",
    "FramedBlocks-12.0.0.jar",
    "fruitsdelight-1.2.14+2.jar",
    "letsdo-beachparty-neoforge-26.4-2.1.7.jar",
    "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar",
    "letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar",
    "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar",
    "letsdo-meadow-neoforge-26.4-1.4.12.jar",
    "letsdo-vinery-neoforge-26.4-1.5.6.jar",
    "letsdo-wildernature-neoforge-26.4-1.1.8.jar",
    "minersdelight-26.4-1.4.5.jar",
    "moredelight-26.05.20a-26.4-neoforge.jar",
    "MyNethersDelight-26.4-1.10.4.1.jar",
    "nourished-0.2.7-beta.5.jar",
    "oceansdelight-neoforge-26.4-1.0.4.jar",
    "rechiseled-1.3.0-neoforge-mc26.4.jar",
    "rusticdelight-neoforge-26.4-1.7.1.jar",
    "storagedelight-26.10.05-26.4-neoforge.jar",
    "supplementaries-26.1.2-4.0.3-neoforge.jar",
    "suppsquared-neoforge-26.4-1.2.18.jar",
    "ubesdelight-neoforge-26.4-0.4.13.jar",
    "VeggiesDelight-26.4-1.9.3.jar",
)

BATCH7_SET = set(BATCH7_JARS)

JAVA_ASM_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Batch7AsmPatcher {
    private static final String FRAMED_GUARDED = "io/github/xfacthd/framedblocks/common/compat/create/CreateCompat$GuardedAccess.class";
    private static final String RECHISELED_WIDGET = "com/supermartijn642/rechiseled/screen/ChiselAllWidget.class";
    private static final String SUPP_CLIENT_REG = "net/mehvahdjukaar/supplementaries/reg/ClientRegistry.class";
    private static final String SUPP_BLOCK_UTIL = "net/mehvahdjukaar/supplementaries/common/utils/BlockUtil.class";
    private static final String ENDER_PHASING = "com/axedgaming/endersdelight/Common/Effects/EnderPhasingHandler.class";
    private static final String L2CORE_JIJ = "META-INF/jarjar/l2core-3.0.8+16.jar";
    private static final String L2CORE_PHWC = "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig.class";
    private static final String L2CORE_CRL = "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig$ConfigReloadListener.class";
    private static final String EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Batch7AsmPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        int problems = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Paths.get(args[i]);
            String name = jar.getFileName().toString();
            if ("apply".equals(mode)) {
                if ("FramedBlocks-12.0.0.jar".equals(name)
                        || "rechiseled-1.3.0-neoforge-mc26.4.jar".equals(name)
                        || "supplementaries-26.1.2-4.0.3-neoforge.jar".equals(name)
                        || "endersdelight-26.4-1.3.0.jar".equals(name)
                        || "barbequesdelight-1.3.0.jar".equals(name)
                        || "cuisinedelight-1.2.11.jar".equals(name)
                        || "fruitsdelight-1.2.14+2.jar".equals(name)) {
                    applyJar(jar);
                }
            } else if ("check".equals(mode)) {
                problems += checkJar(jar);
            } else {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }
        }
        if ("check".equals(mode) && problems > 0) {
            System.exit(1);
        }
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry e) throws IOException {
        try (InputStream is = zf.getInputStream(e)) {
            return is.readAllBytes();
        }
    }

    private static void verifyClassBytes(byte[] bytes, String entryName) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("ASM BasicVerifier failed on " + entryName + "::" + mn.name + mn.desc, ex);
            }
        }
    }

    private static byte[] patchFramedGuarded(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("init".equals(mn.name) && "()V".equals(mn.desc)) {
                AbstractInsnNode[] insns = mn.instructions.toArray();
                for (int i = 0; i < insns.length; i++) {
                    if (insns[i] instanceof MethodInsnNode min
                            && "io/github/xfacthd/framedblocks/common/FBContent".equals(min.owner)
                            && "getBlockEntities".equals(min.name)
                            && "()Ljava/util/stream/Stream;".equals(min.desc)) {
                        AbstractInsnNode next = min.getNext();
                        while (next != null && (next.getOpcode() < 0)) {
                            next = next.getNext();
                        }
                        boolean alreadyDistinct = next instanceof MethodInsnNode nmin
                                && "java/util/stream/Stream".equals(nmin.owner)
                                && "distinct".equals(nmin.name);
                        if (!alreadyDistinct) {
                            mn.instructions.insert(min, new MethodInsnNode(
                                    Opcodes.INVOKEINTERFACE,
                                    "java/util/stream/Stream",
                                    "distinct",
                                    "()Ljava/util/stream/Stream;",
                                    true));
                            modified = true;
                        }
                    }
                }
            }
        }
        if (!modified) return raw;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, FRAMED_GUARDED);
        return out;
    }

    private static boolean isFramedGuardedPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("init".equals(mn.name) && "()V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode min
                            && "io/github/xfacthd/framedblocks/common/FBContent".equals(min.owner)
                            && "getBlockEntities".equals(min.name)) {
                        AbstractInsnNode next = min.getNext();
                        while (next != null && next.getOpcode() < 0) next = next.getNext();
                        return next instanceof MethodInsnNode nmin
                                && "java/util/stream/Stream".equals(nmin.owner)
                                && "distinct".equals(nmin.name);
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchRechiseledWidget(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof LdcInsnNode ldc && "item/chisel".equals(ldc.cst)) {
                        ldc.cst = "screen/chisel";
                        modified = true;
                    }
                }
            }
        }
        if (!modified) return raw;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, RECHISELED_WIDGET);
        return out;
    }

    private static boolean isRechiseledWidgetPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof LdcInsnNode ldc && "item/chisel".equals(ldc.cst)) {
                        return false;
                    }
                    if (insn instanceof LdcInsnNode ldc && "screen/chisel".equals(ldc.cst)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchSuppClientReg(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("registerEntityRenderers".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode min
                            && "net/mehvahdjukaar/supplementaries/integration/AmendmentsCompat".equals(min.owner)
                            && "has3DSlimeballRenderer".equals(min.name)
                            && "()Z".equals(min.desc)) {
                        mn.instructions.set(min, new InsnNode(Opcodes.ICONST_0));
                        modified = true;
                    }
                }
            }
        }
        if (!modified) return raw;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, SUPP_CLIENT_REG);
        return out;
    }

    private static boolean isSuppClientRegPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("registerEntityRenderers".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode min
                            && "net/mehvahdjukaar/supplementaries/integration/AmendmentsCompat".equals(min.owner)
                            && "has3DSlimeballRenderer".equals(min.name)) {
                        return false;
                    }
                }
                return true;
            }
        }
        return false;
    }

    private static byte[] patchSuppBlockUtil(byte[] raw) {
        if (isSuppBlockUtilPatched(raw)) return raw;
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("getBlockEntitySafely".equals(mn.name)
                    && "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ASTORE && vin.var == 2) {
                        LabelNode logLabel = new LabelNode();
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
                        guard.add(new LdcInsnNode("SingleBlockViewException"));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
                        guard.add(new JumpInsnNode(Opcodes.IFEQ, logLabel));
                        guard.add(new InsnNode(Opcodes.ACONST_NULL));
                        guard.add(new InsnNode(Opcodes.ARETURN));
                        guard.add(logLabel);
                        guard.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/Exception"}, 0, null));
                        mn.instructions.insert(vin, guard);
                        modified = true;
                        break;
                    }
                }
            }
        }
        if (!modified) return raw;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, SUPP_BLOCK_UTIL);
        return out;
    }

    private static boolean isSuppBlockUtilPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("getBlockEntitySafely".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof LdcInsnNode ldc && "SingleBlockViewException".equals(ldc.cst)) {
                        return true;
                    }
                }
                return false;
            }
        }
        return false;
    }

    private static byte[] patchL2CorePWC(byte[] raw) {
        if (isL2CorePWCPatched(raw)) return raw;
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("addReloadListeners".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/event/AddServerReloadListenersEvent;)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof FieldInsnNode fin
                            && fin.getOpcode() == Opcodes.GETFIELD
                            && "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig".equals(fin.owner)
                            && "listener".equals(fin.name)) {
                        AbstractInsnNode next = fin.getNext();
                        while (next != null && next.getOpcode() < 0) next = next.getNext();
                        if (next instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFNULL) {
                            InsnList inject = new InsnList();
                            inject.add(new VarInsnNode(Opcodes.ALOAD, 2));
                            inject.add(new FieldInsnNode(
                                    Opcodes.GETFIELD,
                                    "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig",
                                    "listener",
                                    "Ldev/xkmc/l2core/serial/config/PacketHandlerWithConfig$ConfigReloadListener;"));
                            inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            inject.add(new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL,
                                    "net/neoforged/neoforge/event/AddServerReloadListenersEvent",
                                    "getServerResources",
                                    "()Lnet/minecraft/server/ReloadableServerResources;",
                                    false));
                            inject.add(new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL,
                                    "net/minecraft/server/ReloadableServerResources",
                                    "getRegistryLookup",
                                    "()Lnet/minecraft/core/HolderLookup$Provider;",
                                    false));
                            inject.add(new FieldInsnNode(
                                    Opcodes.PUTFIELD,
                                    "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig$ConfigReloadListener",
                                    "b7Lookup",
                                    "Lnet/minecraft/core/HolderLookup$Provider;"));
                            mn.instructions.insert(jin, inject);
                            modified = true;
                            break;
                        }
                    }
                }
            }
        }
        if (!modified) return raw;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, L2CORE_PHWC);
        return out;
    }

    private static boolean isL2CorePWCPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("addReloadListeners".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof FieldInsnNode fin && "b7Lookup".equals(fin.name)) {
                        return true;
                    }
                }
                return false;
            }
        }
        return false;
    }

    private static byte[] patchL2CoreCRL(byte[] raw) {
        if (isL2CoreCRLPatched(raw)) return raw;
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if ("b7Lookup".equals(fn.name)) {
                hasField = true;
                break;
            }
        }
        if (!hasField) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PUBLIC,
                    "b7Lookup",
                    "Lnet/minecraft/core/HolderLookup$Provider;",
                    null,
                    null));
        }
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("b7ResolveLookup".equals(mn.name)) {
                hasHelper = true;
                break;
            }
        }
        if (!hasHelper) {
            MethodNode hm = new MethodNode(
                    Opcodes.ACC_PRIVATE,
                    "b7ResolveLookup",
                    "(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/core/HolderLookup$Provider;",
                    null,
                    null);
            LabelNode checkServer = new LabelNode();
            LabelNode staticReg = new LabelNode();
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hm.instructions.add(new FieldInsnNode(
                    Opcodes.GETFIELD,
                    "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig$ConfigReloadListener",
                    "b7Lookup",
                    "Lnet/minecraft/core/HolderLookup$Provider;"));
            hm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, checkServer));
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hm.instructions.add(new FieldInsnNode(
                    Opcodes.GETFIELD,
                    "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig$ConfigReloadListener",
                    "b7Lookup",
                    "Lnet/minecraft/core/HolderLookup$Provider;"));
            hm.instructions.add(new InsnNode(Opcodes.ARETURN));
            hm.instructions.add(checkServer);
            hm.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hm.instructions.add(new FieldInsnNode(
                    Opcodes.GETSTATIC,
                    "net/minecraft/core/RegistryAccess",
                    "EMPTY",
                    "Lnet/minecraft/core/RegistryAccess$Frozen;"));
            hm.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, staticReg));
            hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hm.instructions.add(new InsnNode(Opcodes.ARETURN));
            hm.instructions.add(staticReg);
            hm.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            hm.instructions.add(new FieldInsnNode(
                    Opcodes.GETSTATIC,
                    "net/minecraft/core/registries/BuiltInRegistries",
                    "REGISTRY",
                    "Lnet/minecraft/core/Registry;"));
            hm.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    "net/minecraft/core/RegistryAccess",
                    "fromRegistryOfRegistries",
                    "(Lnet/minecraft/core/Registry;)Lnet/minecraft/core/RegistryAccess$Frozen;",
                    true));
            hm.instructions.add(new InsnNode(Opcodes.ARETURN));
            hm.maxStack = 2;
            hm.maxLocals = 2;
            cn.methods.add(hm);
        }
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("addJson".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode min
                            && min.getOpcode() == Opcodes.INVOKESPECIAL
                            && "dev/xkmc/l2serial/serialization/codec/JsonCodec".equals(min.owner)
                            && "<init>".equals(min.name)
                            && "(Lnet/minecraft/core/HolderLookup$Provider;)V".equals(min.desc)) {
                        AbstractInsnNode prev = min.getPrevious();
                        while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                        if (prev instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 5) {
                            InsnList call = new InsnList();
                            call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            call.add(new VarInsnNode(Opcodes.ALOAD, 5));
                            call.add(new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL,
                                    "dev/xkmc/l2core/serial/config/PacketHandlerWithConfig$ConfigReloadListener",
                                    "b7ResolveLookup",
                                    "(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/core/HolderLookup$Provider;",
                                    false));
                            mn.instructions.insert(vin, call);
                            mn.instructions.remove(vin);
                            modified = true;
                            break;
                        }
                    }
                }
            }
        }
        if (!modified && hasField && hasHelper) return raw;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, L2CORE_CRL);
        return out;
    }

    private static boolean isL2CoreCRLPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if ("b7Lookup".equals(fn.name)) {
                hasField = true;
                break;
            }
        }
        if (!hasField) return false;
        for (MethodNode mn : cn.methods) {
            if ("addJson".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode min && "b7ResolveLookup".equals(min.name)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchL2CoreJar(byte[] rawJar) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(rawJar.length);
        boolean changed = false;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(rawJar));
             ZipOutputStream zos = new ZipOutputStream(baos)) {
            ZipEntry e;
            while ((e = zis.getNextEntry()) != null) {
                String enName = e.getName();
                byte[] data = e.isDirectory() ? new byte[0] : zis.readAllBytes();
                if (!e.isDirectory()) {
                    if (L2CORE_PHWC.equals(enName)) {
                        byte[] patched = patchL2CorePWC(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    } else if (L2CORE_CRL.equals(enName)) {
                        byte[] patched = patchL2CoreCRL(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    }
                }
                ZipEntry ne = new ZipEntry(enName);
                ne.setTime(e.getTime());
                if (e.isDirectory()) {
                    ne.setMethod(ZipEntry.STORED);
                    ne.setSize(0);
                    ne.setCrc(0);
                    zos.putNextEntry(ne);
                } else {
                    if (e.getMethod() == ZipEntry.STORED && e.getSize() == data.length) {
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(data.length);
                        ne.setCompressedSize(data.length);
                        ne.setCrc(crc.getValue());
                    } else {
                        ne.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(ne);
                    zos.write(data);
                }
                zos.closeEntry();
                zis.closeEntry();
            }
        }
        return changed ? baos.toByteArray() : rawJar;
    }

    private static boolean isL2CoreJarPatched(byte[] rawJar) throws IOException {
        boolean sawPwc = false;
        boolean sawCrl = false;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(rawJar))) {
            ZipEntry e;
            while ((e = zis.getNextEntry()) != null) {
                if (L2CORE_PHWC.equals(e.getName())) {
                    sawPwc = isL2CorePWCPatched(zis.readAllBytes());
                } else if (L2CORE_CRL.equals(e.getName())) {
                    sawCrl = isL2CoreCRLPatched(zis.readAllBytes());
                }
                zis.closeEntry();
            }
        }
        return sawPwc && sawCrl;
    }

    private static byte[] patchEnderPhasing(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        boolean modified = false;
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if (EBS_DESC.equals(an.desc)) {
                    boolean hasModid = false;
                    if (an.values != null) {
                        for (int i = 0; i < an.values.size(); i += 2) {
                            if ("modid".equals(an.values.get(i))) {
                                hasModid = true;
                            }
                        }
                    } else {
                        an.values = new ArrayList<>();
                    }
                    if (!hasModid) {
                        an.values.add("modid");
                        an.values.add("endersdelight");
                        modified = true;
                    }
                }
            }
        }
        if (!modified) return raw;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, ENDER_PHASING);
        return out;
    }

    private static boolean isEnderPhasingPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (cn.visibleAnnotations == null) return false;
        for (AnnotationNode an : cn.visibleAnnotations) {
            if (EBS_DESC.equals(an.desc) && an.values != null) {
                for (int i = 0; i < an.values.size(); i += 2) {
                    if ("modid".equals(an.values.get(i)) && "endersdelight".equals(an.values.get(i + 1))) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static void applyJar(Path jar) throws Exception {
        String name = jar.getFileName().toString();
        Path tmp = jar.resolveSibling(name + ".b7asm.tmp");
        boolean changed = false;
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String enName = e.getName();
                byte[] data = e.isDirectory() ? new byte[0] : readEntry(zf, e);
                if (!e.isDirectory()) {
                    if ("FramedBlocks-12.0.0.jar".equals(name) && FRAMED_GUARDED.equals(enName)) {
                        byte[] patched = patchFramedGuarded(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    } else if ("rechiseled-1.3.0-neoforge-mc26.4.jar".equals(name) && RECHISELED_WIDGET.equals(enName)) {
                        byte[] patched = patchRechiseledWidget(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    } else if ("supplementaries-26.1.2-4.0.3-neoforge.jar".equals(name) && SUPP_CLIENT_REG.equals(enName)) {
                        byte[] patched = patchSuppClientReg(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    } else if ("supplementaries-26.1.2-4.0.3-neoforge.jar".equals(name) && SUPP_BLOCK_UTIL.equals(enName)) {
                        byte[] patched = patchSuppBlockUtil(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    } else if ("endersdelight-26.4-1.3.0.jar".equals(name) && ENDER_PHASING.equals(enName)) {
                        byte[] patched = patchEnderPhasing(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    } else if (("barbequesdelight-1.3.0.jar".equals(name)
                            || "cuisinedelight-1.2.11.jar".equals(name)
                            || "fruitsdelight-1.2.14+2.jar".equals(name))
                            && L2CORE_JIJ.equals(enName)) {
                        byte[] patched = patchL2CoreJar(data);
                        if (!Arrays.equals(data, patched)) {
                            data = patched;
                            changed = true;
                        }
                    }
                }
                ZipEntry ne = new ZipEntry(enName);
                ne.setTime(e.getTime());
                if (e.isDirectory()) {
                    ne.setMethod(ZipEntry.STORED);
                    ne.setSize(0);
                    ne.setCrc(0);
                    zos.putNextEntry(ne);
                } else {
                    if (e.getMethod() == ZipEntry.STORED && e.getSize() == data.length) {
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(data.length);
                        ne.setCompressedSize(data.length);
                        ne.setCrc(crc.getValue());
                    } else {
                        ne.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(ne);
                    zos.write(data);
                }
                zos.closeEntry();
            }
        }
        if (changed) {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM patched: " + name);
        } else {
            Files.deleteIfExists(tmp);
        }
    }

    private static int checkJar(Path jar) throws Exception {
        String name = jar.getFileName().toString();
        int problems = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            if ("FramedBlocks-12.0.0.jar".equals(name)) {
                ZipEntry e = zf.getEntry(FRAMED_GUARDED);
                if (e == null || !isFramedGuardedPatched(readEntry(zf, e))) {
                    System.err.println("FAIL ASM: " + name + " missing Stream.distinct() in CreateCompat$GuardedAccess.init");
                    problems++;
                }
            } else if ("rechiseled-1.3.0-neoforge-mc26.4.jar".equals(name)) {
                ZipEntry e = zf.getEntry(RECHISELED_WIDGET);
                if (e == null || !isRechiseledWidgetPatched(readEntry(zf, e))) {
                    System.err.println("FAIL ASM: " + name + " ChiselAllWidget still references item/chisel");
                    problems++;
                }
            } else if ("supplementaries-26.1.2-4.0.3-neoforge.jar".equals(name)) {
                ZipEntry e = zf.getEntry(SUPP_CLIENT_REG);
                if (e == null || !isSuppClientRegPatched(readEntry(zf, e))) {
                    System.err.println("FAIL ASM: " + name + " ClientRegistry still skips THROWABLE_SLIMEBALL");
                    problems++;
                }
                ZipEntry bu = zf.getEntry(SUPP_BLOCK_UTIL);
                if (bu == null || !isSuppBlockUtilPatched(readEntry(zf, bu))) {
                    System.err.println("FAIL ASM: " + name + " BlockUtil.getBlockEntitySafely missing SingleBlockViewException guard");
                    problems++;
                }
            } else if ("endersdelight-26.4-1.3.0.jar".equals(name)) {
                ZipEntry e = zf.getEntry(ENDER_PHASING);
                if (e == null || !isEnderPhasingPatched(readEntry(zf, e))) {
                    System.err.println("FAIL ASM: " + name + " EnderPhasingHandler missing modid=endersdelight");
                    problems++;
                }
            } else if ("barbequesdelight-1.3.0.jar".equals(name)
                    || "cuisinedelight-1.2.11.jar".equals(name)
                    || "fruitsdelight-1.2.14+2.jar".equals(name)) {
                ZipEntry e = zf.getEntry(L2CORE_JIJ);
                if (e == null || !isL2CoreJarPatched(readEntry(zf, e))) {
                    System.err.println("FAIL ASM: " + name + " bundled l2core missing ReloadableServerResources lookup fix");
                    problems++;
                }
            }
        }
        return problems;
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if asm_dir:
        candidates.append(Path(asm_dir))
    candidates.extend([
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm",
        Path.home() / "AppData/Local/OalgoCraft/_client/libraries/org/ow2/asm",
    ])
    for cand in candidates:
        if cand.is_dir():
            jars = sorted(str(p) for p in cand.rglob("*.jar"))
            if jars:
                return jars
    return []


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2
    javac_bin = find_jdk_tool("javac")
    java_bin = find_jdk_tool("java")
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="b7asm_") as tmp:
        src = Path(tmp) / "Batch7AsmPatcher.java"
        src.write_text(JAVA_ASM_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "Batch7AsmPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def collect_batch7_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and child.name in BATCH7_SET and child not in seen:
                    jars.append(child)
                    seen.add(child)
        elif p.is_file() and p.name in BATCH7_SET and p not in seen:
            jars.append(p)
            seen.add(p)
    return jars


def dump_json_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def strip_missing_faces(model: dict) -> tuple[dict, bool]:
    changed = False
    elements = model.get("elements")
    if isinstance(elements, list):
        kept = []
        for el in elements:
            if not isinstance(el, dict):
                kept.append(el)
                continue
            faces = el.get("faces")
            if isinstance(faces, dict):
                to_del = [
                    k for k, v in faces.items()
                    if isinstance(v, dict) and v.get("texture") == "#missing"
                ]
                if to_del:
                    for k in to_del:
                        del faces[k]
                    changed = True
                if len(faces) == 0:
                    changed = True
                    continue
            kept.append(el)
        if len(kept) != len(elements):
            changed = True
        if changed:
            if len(kept) == 0:
                del model["elements"]
                if "parent" not in model:
                    model["parent"] = "minecraft:block/air"
            else:
                model["elements"] = kept
    return model, changed


def ensure_particle(model: dict, particle_val: str) -> tuple[dict, bool]:
    tex = model.get("textures")
    if not isinstance(tex, dict):
        model["textures"] = {"particle": particle_val}
        return model, True
    if "particle" not in tex:
        tex["particle"] = particle_val
        return model, True
    return model, False


def fix_amendments_es_mx(data: bytes) -> tuple[bytes, bool]:
    text = data.decode("utf-8-sig")
    fixed = text.replace('"gui.amendments.ink.green": Verde",', '"gui.amendments.ink.green": "Verde",')
    if fixed == text:
        return data, False
    json.loads(fixed)
    return fixed.encode("utf-8"), True


# ---------------------------------------------------------------------------
# Per-jar deterministic resource patching
# ---------------------------------------------------------------------------

SUPPSQUARED_OBSOLETE_MODELS = {
    "assets/suppsquared/models/block/metal_frame_loader.json",
    "assets/suppsquared/models/block/metal_brace_loader.json",
    "assets/suppsquared/models/block/metal_brace_loader_f.json",
    "assets/suppsquared/models/block/metal_cross_brace_loader.json",
}

SUPPSQUARED_FRAME_BLOCKSTATES = {
    "assets/suppsquared/blockstates/metal_frame.json": {
        "variants": {
            "has_block=false": {"model": "suppsquared:block/metal_frame"},
            "has_block=true": {
                "type": "supplementaries:frame_block",
                "fabric:type": "supplementaries:frame_block",
                "overlay": {"model": "suppsquared:block/metal_frame_overlay"},
            },
        }
    },
    "assets/suppsquared/blockstates/metal_brace.json": {
        "variants": {
            "has_block=false,flipped=true": {"model": "suppsquared:block/metal_brace_f"},
            "has_block=true,flipped=true": {
                "type": "supplementaries:frame_block",
                "fabric:type": "supplementaries:frame_block",
                "overlay": {"model": "suppsquared:block/metal_brace_f_overlay"},
            },
            "has_block=false,flipped=false": {"model": "suppsquared:block/metal_brace"},
            "has_block=true,flipped=false": {
                "type": "supplementaries:frame_block",
                "fabric:type": "supplementaries:frame_block",
                "overlay": {"model": "suppsquared:block/metal_brace_overlay"},
            },
        }
    },
    "assets/suppsquared/blockstates/metal_cross_brace.json": {
        "variants": {
            "has_block=false": {"model": "suppsquared:block/metal_cross_brace"},
            "has_block=true": {
                "type": "supplementaries:frame_block",
                "fabric:type": "supplementaries:frame_block",
                "overlay": {"model": "suppsquared:block/metal_cross_brace_overlay"},
            },
        }
    },
}

BLOOMINGNATURE_SAPLING_TEXTURES = (
    "aspen_sapling",
    "baobab_sapling",
    "blooming_oak_sapling",
    "chestnut_sapling",
    "cypress_sapling",
    "ebony_sapling",
    "fan_palm_sprout",
    "fir_sapling",
    "larch_sapling",
    "swamp_cypress_sapling",
    "swamp_oak_sapling",
)

BLOOMINGNATURE_WINDOW_PARTICLES = (
    "aspen_window_inventory",
    "baobab_window_inventory",
    "cactus_window_inventory",
    "chestnut_window_inventory",
    "cypress_window_inventory",
    "ebony_window_inventory",
    "fan_palm_window_inventory",
    "fir_window_inventory",
    "larch_window_inventory",
    "swamp_cypress_window_inventory",
    "swamp_oak_window_inventory",
)

VINERY_LEGACY_ITEMS = {
    "assets/vinery/models/item/crimson_lattice.json": {"parent": "vinery:block/dark_cherry_lattice"},
    "assets/vinery/models/item/warped_lattice.json": {"parent": "vinery:block/oak_lattice"},
    "assets/vinery/models/item/red_vine.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/red_grape"}},
    "assets/vinery/models/item/white_vine.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/white_grape"}},
    "assets/vinery/models/item/flower_box.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/wine_box"}},
    "assets/vinery/models/item/red_grape_bush.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/red_grape_seeds"}},
    "assets/vinery/models/item/basket.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/storage_pot"}},
    "assets/vinery/models/item/big_bottle.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/wine_bottle"}},
    "assets/vinery/models/item/applesauce.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/apple_cider"}},
    "assets/vinery/models/item/flower_pot_big.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "vinery:item/storage_pot"}},
}

MEADOW_ITEM_FIXES = {
    "assets/meadow/models/item/furnace_cobblestone.json": {"parent": "meadow:block/stove_tiles"},
    "assets/meadow/models/item/heart_patterned_window.json": {"parent": "meadow:block/pine_window"},
    "assets/meadow/models/item/big_flower_pot.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "meadow:item/wooden_flower_pot_big"}},
    "assets/meadow/models/item/wooden_flower_pot.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "meadow:item/wooden_flower_pot_small"}},
    "assets/meadow/models/item/wooly_cow_spawn_egg.json": {"parent": "minecraft:item/generated", "textures": {"layer0": "meadow:item/highland_wooly_cow_spawn_egg"}},
}


def patch_json_model_for_jar(fname: str, entry: str, obj: dict) -> tuple[dict, bool]:
    changed = False

    # Global safe cleanup: strip #missing faces on models whose #missing warnings hit latest.log / static check
    if isinstance(obj, dict) and "elements" in obj:
        obj, c = strip_missing_faces(obj)
        changed = changed or c

    # Generic minecraft:block/chain -> minecraft:block/iron_chain for active Batch 7 models
    if fname in (
        "amendments-26.1.2-3.1.1-neoforge.jar",
        "letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar",
        "letsdo-meadow-neoforge-26.4-1.4.12.jar",
    ):
        tex = obj.get("textures")
        if isinstance(tex, dict):
            for k, v in list(tex.items()):
                if v in ("block/chain", "minecraft:block/chain"):
                    tex[k] = "minecraft:block/iron_chain"
                    changed = True

    if fname == "suppsquared-neoforge-26.4-1.2.18.jar":
        if entry in SUPPSQUARED_FRAME_BLOCKSTATES:
            target = SUPPSQUARED_FRAME_BLOCKSTATES[entry]
            if obj != target:
                return target, True
        if entry == "data/suppsquared/tags/block/item_shelves.json":
            vals = obj.get("values", [])
            if "supplementaries:item_shelf" in vals:
                obj["values"] = [
                    {"id": "supplementaries:item_shelf", "required": False}
                    if v == "supplementaries:item_shelf" else v
                    for v in vals
                ]
                changed = True

    elif fname == "supplementaries-26.1.2-4.0.3-neoforge.jar":
        if entry == "assets/supplementaries/models/item/spring_launcher_head.json":
            if obj.get("parent") == "supplementaries:block/piston_launcher_head":
                obj["parent"] = "supplementaries:block/spring_launcher_head"
                changed = True
        elif entry == "assets/supplementaries/sounds.json":
            if "entity.plunderer.cannon_use" not in obj:
                obj["entity.plunderer.cannon_use"] = {
                    "sounds": [
                        "supplementaries:block/cannon_fire_0",
                        "supplementaries:block/cannon_fire_1",
                        "supplementaries:block/cannon_fire_2",
                        "supplementaries:block/cannon_fire_3",
                    ],
                    "subtitle": "subtitles.supplementaries.cannon.fire",
                }
                changed = True
        elif entry in (
            "assets/supplementaries/models/block/timber_frame_overlay.json",
            "assets/supplementaries/models/block/timber_brace_overlay.json",
            "assets/supplementaries/models/block/timber_brace_f_overlay.json",
            "assets/supplementaries/models/block/timber_cross_brace_overlay.json",
        ):
            obj, c = ensure_particle(obj, "#1")
            changed = changed or c
        elif entry == "assets/supplementaries/models/special_models/block/jar_boat_ship.json":
            obj, c = ensure_particle(obj, "supplementaries:block/jar_boat")
            changed = changed or c
        elif entry == "assets/supplementaries/models/special_models/plants/simple/bush.json":
            obj, c = ensure_particle(obj, "#flower")
            changed = changed or c
        elif entry == "assets/supplementaries/models/special_models/plants/simple/bush_with_vines.json":
            obj, c = ensure_particle(obj, "#flower")
            changed = changed or c
        elif entry in (
            "assets/supplementaries/models/special_models/plants/cross_template.json",
            "assets/supplementaries/models/special_models/plants/tinted_cross_template.json",
        ):
            tex = obj.setdefault("textures", {})
            if "plant" not in tex:
                tex["plant"] = "minecraft:block/flower_pot"
                changed = True
        elif entry == "assets/supplementaries/models/special_models/plants/template_potted_azalea_bush.json":
            tex = obj.setdefault("textures", {})
            for k, v in (("side", "minecraft:block/azalea_side"), ("top", "minecraft:block/azalea_top")):
                if k not in tex:
                    tex[k] = v
                    changed = True
        elif entry == "assets/supplementaries/models/special_models/plants/root.json":
            tex = obj.get("textures", {})
            if tex.get("vines") == "quark:block/root":
                tex["vines"] = "minecraft:block/hanging_roots"
                changed = True
        elif entry == "assets/supplementaries/models/block/goblet_liquid.json":
            tex = obj.setdefault("textures", {})
            if "liquid" not in tex:
                tex["liquid"] = "minecraft:block/water_still"
                changed = True
            if "particle" not in tex:
                tex["particle"] = "#liquid"
                changed = True
        elif entry == "assets/supplementaries/models/special_models/block/books/book_dyeable.json":
            tex = obj.setdefault("textures", {})
            for k in ("cover", "details"):
                if k not in tex:
                    tex[k] = "supplementaries:block/books/book_brown"
                    changed = True

    elif fname == "fruitsdelight-1.2.14+2.jar":
        if entry == "assets/fruitsdelight/models/item/durian_helmet.json":
            target = {
                "parent": "minecraft:item/generated",
                "textures": {"layer0": "fruitsdelight:item/durian_helmet"},
            }
            if obj != target:
                return target, True
        elif entry == "assets/fruitsdelight/models/item/durian_helmet_base.json":
            tex = obj.get("textures", {})
            target_tex = {
                "0": "fruitsdelight:item/durian_helmet_inner",
                "1": "fruitsdelight:item/durian_helmet_side",
                "2": "fruitsdelight:item/durian_helmet_top",
                "particle": "fruitsdelight:item/durian_helmet_inner",
            }
            if tex != target_tex:
                obj["textures"] = target_tex
                changed = True
        elif entry == "assets/fruitsdelight/items/durian_helmet.json":
            target = {
                "model": {
                    "type": "minecraft:select",
                    "property": "minecraft:display_context",
                    "cases": [
                        {
                            "when": ["head"],
                            "model": {
                                "type": "minecraft:model",
                                "model": "fruitsdelight:item/durian_helmet_base",
                            },
                        }
                    ],
                    "fallback": {
                        "type": "minecraft:model",
                        "model": "fruitsdelight:item/durian_helmet",
                    },
                }
            }
            if obj != target:
                return target, True
        elif entry.startswith("data/fruitsdelight/cuisinedelight_config/ingredient/"):
            entries = obj.get("entries")
            if isinstance(entries, list):
                for item_entry in entries:
                    if not isinstance(item_entry, dict):
                        continue
                    ing = item_entry.get("ingredient")
                    if isinstance(ing, dict):
                        if set(ing.keys()) == {"item"} and isinstance(ing["item"], str):
                            item_entry["ingredient"] = ing["item"]
                            changed = True
                        elif set(ing.keys()) == {"tag"} and isinstance(ing["tag"], str):
                            item_entry["ingredient"] = "#" + ing["tag"]
                            changed = True

    elif fname == "rechiseled-1.3.0-neoforge-mc26.4.jar":
        if entry == "assets/minecraft/atlases/blocks.json":
            sources = obj.get("sources", [])
            new_sources = [s for s in sources if not (isinstance(s, dict) and s.get("resource") == "rechiseled:item/chisel")]
            if len(new_sources) != len(sources):
                obj["sources"] = new_sources
                changed = True
        elif entry == "assets/minecraft/atlases/gui.json":
            for s in obj.get("sources", []):
                if isinstance(s, dict) and s.get("resource") == "rechiseled:item/chisel":
                    s["resource"] = "rechiseled:screen/chisel"
                    changed = True

    elif fname == "amendments-26.1.2-3.1.1-neoforge.jar":
        if entry in (
            "assets/amendments/models/block/cauldron_level_9.json",
            "assets/amendments/models/block/cauldron_level_11.json",
            "assets/amendments/models/block/cauldron_level_12.json",
            "assets/amendments/models/block/cauldron_level_13.json",
            "assets/amendments/models/block/cauldron_level_15.json",
        ):
            tex = obj.setdefault("textures", {})
            if "content" not in tex:
                tex["content"] = "minecraft:block/water_still"
                changed = True
            if "particle" not in tex:
                tex["particle"] = "#content"
                changed = True

    elif fname == "letsdo-meadow-neoforge-26.4-1.4.12.jar":
        if entry == "assets/meadow/models/block/firewood_pile_chopped.json":
            tex = obj.get("textures", {})
            if tex.get("2") == "meadow:item/woodcutter_axe":
                tex["2"] = "meadow:block/woodcutter_axe"
                changed = True
        elif entry == "assets/meadow/blockstates/furnace_cobblestone.json":
            variants = obj.get("variants")
            if isinstance(variants, dict):
                for v in variants.values():
                    if isinstance(v, dict) and v.get("model") == "meadow:block/furnace_cobblestone":
                        v["model"] = "meadow:block/stove_tiles"
                        changed = True
        elif entry in MEADOW_ITEM_FIXES:
            target = MEADOW_ITEM_FIXES[entry]
            if obj != target:
                return target, True
        elif entry == "assets/meadow/models/item/bed.json":
            tex = obj.get("textures", {})
            if tex.get("0") == "entity/bed/black":
                tex["0"] = "meadow:entity/bed/rustic"
                changed = True
        elif entry in (
            "assets/meadow/models/block/ornate_glass_window_pane_inventory.json",
            "assets/meadow/models/block/pine_window_pane_inventory.json",
        ):
            obj, c = ensure_particle(obj, "#2")
            changed = changed or c

    elif fname == "letsdo-beachparty-neoforge-26.4-2.1.7.jar":
        if entry == "assets/beachparty/models/block/palm_sprout.json":
            tex = obj.get("textures", {})
            if tex.get("cross") == "beachparty:item/palm_sprout":
                tex["cross"] = "beachparty:block/palm_sprout"
                changed = True
        elif entry == "assets/beachparty/models/block/potted_palm_sprout.json":
            tex = obj.get("textures", {})
            if tex.get("plant") == "beachparty:item/palm_sprout":
                tex["plant"] = "beachparty:block/palm_sprout"
                changed = True
        elif entry in (
            "assets/beachparty/models/block/hanging_coconut_age0.json",
            "assets/beachparty/models/block/hanging_coconut_age1.json",
            "assets/beachparty/models/block/hanging_coconut_age2.json",
        ):
            if obj.get("parent") == "minecraft:block/cube_all":
                del obj["parent"]
                changed = True
        elif entry == "assets/beachparty/models/block/pressure_plate_inventory.json":
            tex = obj.get("textures")
            if not isinstance(tex, dict):
                obj["textures"] = {"particle": "#1"}
                changed = True
            elif tex.get("particle") in (None, "#texture"):
                tex["particle"] = "#1"
                changed = True
        elif entry == "assets/beachparty/models/item/sand_seastars.json":
            target = {"parent": "minecraft:block/sand"}
            if obj != target:
                return target, True

    elif fname == "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar":
        if entry.startswith("assets/bloomingnature/models/block/"):
            tex = obj.get("textures", {})
            if isinstance(tex, dict):
                for key in ("cross", "plant"):
                    val = tex.get(key)
                    if isinstance(val, str) and val.startswith("bloomingnature:item/"):
                        tex[key] = "bloomingnature:block/" + val.split("/", 1)[1]
                        changed = True
            stem = entry.rsplit("/", 1)[-1][:-5]
            if stem in BLOOMINGNATURE_WINDOW_PARTICLES:
                obj, c = ensure_particle(obj, "#2")
                changed = changed or c

    elif fname == "letsdo-vinery-neoforge-26.4-1.5.6.jar":
        if entry in (
            "assets/vinery/models/block/dark_cherry_sapling.json",
            "assets/vinery/models/block/apple_tree_sapling.json",
            "assets/vinery/models/block/potted_cherry_tree_sapling.json",
            "assets/vinery/models/block/potted_apple_tree_sapling.json",
        ):
            tex = obj.get("textures", {})
            for key in ("cross", "plant"):
                val = tex.get(key)
                if isinstance(val, str) and val.startswith("vinery:item/"):
                    tex[key] = "vinery:block/" + val.split("/", 1)[1]
                    changed = True
        elif entry == "assets/vinery/models/block/clark_wine.json":
            obj, c = ensure_particle(obj, "vinery:block/wine/clark_wine")
            changed = changed or c
        elif entry == "assets/vinery/models/block/cristel_wine.json":
            obj, c = ensure_particle(obj, "vinery:block/wine/cristel_wine")
            changed = changed or c
        elif entry in VINERY_LEGACY_ITEMS:
            target = VINERY_LEGACY_ITEMS[entry]
            if obj != target:
                return target, True

    elif fname == "letsdo-farm_and_charm-neoforge-26.4-1.1.31.jar":
        if entry == "assets/farm_and_charm/models/item/cooking_saucepan.json":
            target = {"parent": "minecraft:item/generated", "textures": {"layer0": "farm_and_charm:item/cooking_pot"}}
            if obj != target:
                return target, True

    elif fname == "corn_delight-1.1.8-1.21.1.jar":
        if entry == "assets/corn_delight/blockstates/nachos_block.json":
            variants = obj.get("variants", {})
            for v in variants.values():
                if isinstance(v, dict) and v.get("model") == "farmersdelight:block/shepherds_pie_block_leftover":
                    v["model"] = "farmersdelight:block/shepherds_pie_block_leftovers"
                    changed = True
        elif entry.startswith("assets/corn_delight/models/block/nachos_block_stage"):
            tex = obj.get("textures", {})
            if tex.get("tray_top") == "farmersdelight:block/tray_top":
                tex["tray_top"] = "farmersdelight:block/tray"
                changed = True
            elif tex.get("tray_top") == "farmersdelight:block/tray_pie_leftover":
                tex["tray_top"] = "farmersdelight:block/shepherds_pie_leftovers"
                changed = True

    elif fname == "oceansdelight-neoforge-26.4-1.0.4.jar":
        if entry.startswith("assets/oceansdelight/models/block/guardian_soup_"):
            tex = obj.get("textures", {})
            for k in ("tray_top", "particle"):
                if tex.get(k) == "farmersdelight:block/tray_pie_leftover":
                    tex[k] = "farmersdelight:block/shepherds_pie_leftovers"
                    changed = True

    elif fname == "dungeonsdelight-neoforge-26.4-1.5.2.jar":
        if entry == "assets/dungeonsdelight/models/block/rotten_tomatoes.json":
            if obj.get("parent") == "farmersdelight:block/crop_cross":
                obj["parent"] = "farmersdelight:block/template_crop_cross"
                changed = True
        elif entry == "assets/dungeonsdelight/models/item/wormroot_stalk.json":
            tex = obj.get("textures", {})
            if tex.get("all") == "dungeonsdelight:block/wormroot_stalk":
                tex["all"] = "dungeonsdelight:item/wormroot_stalk"
                changed = True
            obj, c = ensure_particle(obj, "dungeonsdelight:item/wormroot_stalk")
            changed = changed or c

    elif fname == "expandeddelight-0.1.4.jar":
        p = obj.get("parent")
        if p == "farmersdelight:block/pie":
            obj["parent"] = "farmersdelight:block/template_pie"
            changed = True
        elif p in ("farmersdelight:block/pie_slice1", "farmersdelight:block/pie_slice2", "farmersdelight:block/pie_slice3"):
            obj["parent"] = "farmersdelight:block/template_" + p.split("/", 1)[1]
            changed = True

    elif fname == "ubesdelight-neoforge-26.4-0.4.13.jar":
        if entry == "assets/ubesdelight/models/item/template_rolling_pin_3d.json":
            tex = obj.setdefault("textures", {})
            if "content" not in tex:
                tex["content"] = "ubesdelight:item/rolling_pin_iron_3d"
                changed = True
        elif entry == "assets/ubesdelight/models/item/flat_handheld_item_flipped.json":
            tex = obj.setdefault("textures", {})
            if "layer0" not in tex:
                tex["layer0"] = "ubesdelight:item/rolling_pin_wood"
                changed = True

    elif fname == "culturaldelights-26.4-0.19.8.jar":
        if entry == "assets/culturaldelights/models/block/silt_brick_counter.json":
            tex = obj.get("textures", {})
            if tex.get("bottom") == "twigs:block/silt_bricks":
                tex["bottom"] = "minecraft:block/mud_bricks"
                changed = True
        elif entry == "assets/culturaldelights/models/block/bamboo_mat.json":
            tex = obj.get("textures", {})
            if tex.get("0") == "culturaldelights:block/bamboo_mat":
                tex["0"] = "minecraft:block/bamboo_block"
                tex["1"] = "minecraft:block/stripped_bamboo_block"
                tex["particle"] = "minecraft:block/bamboo_block"
                changed = True
        elif entry.startswith("assets/culturaldelights/models/block/rustic_loaf"):
            tex = obj.get("textures", {})
            if isinstance(tex.get("particle"), str) and tex["particle"].startswith("culturaldelights:item/"):
                tex["particle"] = "culturaldelights:block/" + tex["particle"].split("/", 1)[1]
                changed = True

    elif fname == "minersdelight-26.4-1.4.5.jar":
        if entry == "minersdelight.mixins.json" and "refmap" in obj:
            del obj["refmap"]
            changed = True

    elif fname == "MyNethersDelight-26.4-1.10.4.1.jar":
        if entry == "assets/mynethersdelight/models/block/cannon_large_bullet.json":
            obj, c = ensure_particle(obj, "mynethersdelight:block/powdery_cannon_large_leaves_bloomed")
            changed = changed or c
        elif entry == "assets/mynethersdelight/models/block/cannon_small_bullet.json":
            obj, c = ensure_particle(obj, "mynethersdelight:block/powdery_cannon_small_leaves_bloomed")
            changed = changed or c

    elif fname == "nourished-0.2.7-beta.5.jar":
        if entry in NOURISHED_EXTRA_FILES:
            target = NOURISHED_EXTRA_FILES[entry]
            if obj != target:
                return target, True
        elif entry.startswith("data/nourished/modonomicon/books/nourished_guide/categories/"):
            icon = obj.get("icon")
            if isinstance(icon, dict) and "item" in icon and "id" not in icon:
                icon["id"] = icon.pop("item")
                changed = True
        elif entry.startswith("data/nourished/modonomicon/books/nourished_guide/entries/"):
            if "id" not in obj:
                subpath = entry[len("data/nourished/modonomicon/books/nourished_guide/entries/"):-len(".json")]
                obj["id"] = "nourished:" + subpath
                changed = True
            if "type" not in obj:
                obj["type"] = "modonomicon:content"
                changed = True
            cat = obj.get("category")
            if isinstance(cat, str) and ":" not in cat:
                obj["category"] = "nourished:" + cat
                changed = True
            parents = obj.get("parents")
            if isinstance(parents, list):
                for p in parents:
                    if isinstance(p, dict) and isinstance(p.get("entry"), str) and ":" not in p["entry"]:
                        p["entry"] = "nourished:" + p["entry"]
                        changed = True
            icon = obj.get("icon")
            if isinstance(icon, dict) and "item" in icon and "id" not in icon:
                icon["id"] = icon.pop("item")
                changed = True
            cond = obj.get("condition")
            if isinstance(cond, dict) and cond.get("type") == "modonomicon:entry_read":
                obj["condition"] = {"type": "modonomicon:none"}
                changed = True
            pages = obj.get("pages")
            if isinstance(pages, list):
                used_page_ids: set[str] = set()
                for idx, page in enumerate(pages):
                    if not isinstance(page, dict):
                        continue
                    if "id" not in page:
                        anchor = page.get("anchor")
                        pid = anchor if isinstance(anchor, str) and anchor and anchor not in used_page_ids else f"page_{idx}"
                        page["id"] = pid
                        used_page_ids.add(pid)
                        changed = True
                    else:
                        used_page_ids.add(str(page["id"]))
                    item_obj = page.get("item")
                    if isinstance(item_obj, dict) and "item" in item_obj and "id" not in item_obj:
                        item_obj["id"] = item_obj.pop("item")
                        changed = True
                    pcond = page.get("condition")
                    if isinstance(pcond, dict) and pcond.get("type") == "modonomicon:entry_read":
                        page["condition"] = {"type": "modonomicon:none"}
                        changed = True

    return obj, changed


NOURISHED_EXTRA_FILES = {
    "assets/nourished/items/nourished_book.json": {
        "model": {
            "type": "minecraft:model",
            "model": "nourished:item/nourished_book",
        }
    },
}


def compute_texture_mirrors(fname: str, names_set: set[str]) -> list[tuple[str, str]]:
    """Return list of (src_entry, dst_entry) PNG textures to mirror inside a jar."""
    mirrors: list[tuple[str, str]] = []
    if fname == "fruitsdelight-1.2.14+2.jar":
        mirrors.append(("assets/fruitsdelight/textures/block/durian_top.png", "assets/fruitsdelight/textures/item/durian_helmet_top.png"))
    elif fname == "rechiseled-1.3.0-neoforge-mc26.4.jar":
        mirrors.append(("assets/rechiseled/textures/item/chisel.png", "assets/rechiseled/textures/screen/chisel.png"))
    elif fname == "letsdo-meadow-neoforge-26.4-1.4.12.jar":
        mirrors.append(("assets/meadow/textures/item/woodcutter_axe.png", "assets/meadow/textures/block/woodcutter_axe.png"))
    elif fname == "letsdo-beachparty-neoforge-26.4-2.1.7.jar":
        mirrors.append(("assets/beachparty/textures/item/palm_sprout.png", "assets/beachparty/textures/block/palm_sprout.png"))
    elif fname == "letsdo-bloomingnature-neoforge-26.4-1.1.15.jar":
        for tex_name in BLOOMINGNATURE_SAPLING_TEXTURES:
            mirrors.append((f"assets/bloomingnature/textures/item/{tex_name}.png", f"assets/bloomingnature/textures/block/{tex_name}.png"))
    elif fname == "letsdo-vinery-neoforge-26.4-1.5.6.jar":
        for tex_name in ("dark_cherry_sapling", "apple_tree_sapling"):
            mirrors.append((f"assets/vinery/textures/item/{tex_name}.png", f"assets/vinery/textures/block/{tex_name}.png"))
    elif fname == "dungeonsdelight-neoforge-26.4-1.5.2.jar":
        mirrors.append(("assets/dungeonsdelight/textures/block/wormroot_stalk.png", "assets/dungeonsdelight/textures/item/wormroot_stalk.png"))
    elif fname == "culturaldelights-26.4-0.19.8.jar":
        mirrors.append(("assets/culturaldelights/textures/item/unused/fried_eggplant_pasta.png", "assets/culturaldelights/textures/item/fried_eggplant_pasta.png"))
        mirrors.append(("assets/culturaldelights/textures/item/unused/smoked_corn.png", "assets/culturaldelights/textures/item/smoked_corn.png"))
        mirrors.append(("assets/culturaldelights/textures/item/rustic_loaf.png", "assets/culturaldelights/textures/block/rustic_loaf.png"))
        mirrors.append(("assets/culturaldelights/textures/item/rustic_loaf_slice.png", "assets/culturaldelights/textures/block/rustic_loaf_slice.png"))
    return [(s, d) for (s, d) in mirrors if s in names_set]


def apply_resource_and_hygiene_fixes(jars: list[Path]) -> None:
    for jp in jars:
        fname = jp.name
        tmp = jp.with_suffix(".jar.b7res.tmp")
        changed = False
        with zipfile.ZipFile(jp, "r") as zin:
            names_set = set(zin.namelist())
            mirrors = compute_texture_mirrors(fname, names_set)
            mirror_map = {dst: src for src, dst in mirrors}
            seen_entries: set[str] = set()

            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in seen_entries:
                        changed = True
                        continue
                    seen_entries.add(name)

                    if fname == "suppsquared-neoforge-26.4-1.2.18.jar" and name in SUPPSQUARED_OBSOLETE_MODELS:
                        changed = True
                        continue

                    data = zin.read(name)

                    # Move nourished uppercase config README markdowns out of data/ and lowercase FD_nutrient_weights.json
                    out_name = name
                    if fname == "nourished-0.2.7-beta.5.jar" and name.startswith("data/nourished/config/") and name.endswith(".md"):
                        out_name = "META-INF/nourished_config_docs/" + name.rsplit("/", 1)[-1]
                        if out_name != name:
                            changed = True
                    elif fname == "nourished-0.2.7-beta.5.jar" and name == "data/nourished/config/weights/FD_nutrient_weights.json":
                        out_name = "data/nourished/config/weights/fd_nutrient_weights.json"
                        changed = True

                    if fname == "amendments-26.1.2-3.1.1-neoforge.jar" and name == "assets/amendments/lang/es_mx.json":
                        new_data, c = fix_amendments_es_mx(data)
                        if c:
                            data = new_data
                            changed = True

                    # Strip BOM and patch JSON files
                    if not name.endswith("/") and (name.endswith(".json") or name.endswith(".mcmeta")):
                        had_bom = data.startswith(b"\xef\xbb\xbf")
                        text_data = data[3:] if had_bom else data
                        try:
                            parsed = json.loads(text_data.decode("utf-8"))
                        except Exception:
                            if had_bom:
                                data = text_data
                                changed = True
                        else:
                            if isinstance(parsed, dict):
                                new_obj, mod_chg = patch_json_model_for_jar(fname, name, parsed)
                                if mod_chg:
                                    data = dump_json_bytes(new_obj)
                                    changed = True
                                elif had_bom:
                                    data = text_data
                                    changed = True
                            elif had_bom:
                                data = text_data
                                changed = True

                    zi = zipfile.ZipInfo(out_name, date_time=info.date_time)
                    if name.endswith("/"):
                        zi.external_attr = info.external_attr or (0o40755 << 16)
                        zout.writestr(zi, b"", compress_type=zipfile.ZIP_STORED)
                    else:
                        zi.external_attr = info.external_attr or (0o100644 << 16)
                        ct = zipfile.ZIP_STORED if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                        zout.writestr(zi, data, compress_type=ct, compresslevel=6 if ct == zipfile.ZIP_DEFLATED else None)

                for dst, src in mirror_map.items():
                    if dst not in seen_entries:
                        src_info = zin.getinfo(src)
                        zi = zipfile.ZipInfo(dst, date_time=src_info.date_time)
                        zi.external_attr = src_info.external_attr or (0o100644 << 16)
                        zout.writestr(zi, zin.read(src), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                        seen_entries.add(dst)
                        changed = True

                if fname == "nourished-0.2.7-beta.5.jar":
                    for extra_path, extra_obj in NOURISHED_EXTRA_FILES.items():
                        if extra_path not in seen_entries:
                            zi = zipfile.ZipInfo(extra_path, date_time=(2026, 1, 1, 0, 0, 0))
                            zi.external_attr = 0o100644 << 16
                            zout.writestr(zi, dump_json_bytes(extra_obj), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                            seen_entries.add(extra_path)
                            changed = True

        if changed:
            tmp.replace(jp)
            print(f"Resource/hygiene patched: {fname}")
        else:
            tmp.unlink(missing_ok=True)


def check_batch7(mods_dir: Path, asm_dir: str | None) -> int:
    jars = collect_batch7_jars([str(mods_dir)])
    problems = 0
    found_names = {j.name for j in jars}
    missing = sorted(BATCH7_SET - found_names)
    if missing:
        print(f"MISSING_JARS: {missing}")
        problems += len(missing)

    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            names = zf.namelist()
            names_set = set(names)
            if len(names) != len(names_set):
                print(f"DUPLICATE_ZIP_ENTRIES: {fname}")
                problems += 1

            sigs = [n for n in names if n.startswith("META-INF/") and n.upper().endswith((".SF", ".RSA", ".DSA", ".EC"))]
            if sigs:
                print(f"SIGNED_JAR: {fname} -> {sigs}")
                problems += len(sigs)

            for n in names:
                if n.endswith("/"):
                    continue
                if n.startswith(("assets/", "data/")):
                    parts = n.split("/")
                    if len(parts) >= 3:
                        rest = "/".join(parts[2:])
                        if any(c.isupper() or c == " " for c in rest):
                            print(f"INVALID_ASSET_PATH: {fname}::{n}")
                            problems += 1
                if n.endswith(".mixins.json") or (n.startswith("mixins.") and n.endswith(".json")):
                    obj = json.loads(zf.read(n).decode("utf-8"))
                    rm = obj.get("refmap")
                    if isinstance(rm, str) and rm not in names_set:
                        print(f"MISSING_REFMAP: {fname}::{n} -> {rm}")
                        problems += 1
                elif n.endswith(".json") or n.endswith(".mcmeta"):
                    raw = zf.read(n)
                    if raw.startswith(b"\xef\xbb\xbf"):
                        print(f"BOM_JSON: {fname}::{n}")
                        problems += 1
                        raw = raw[3:]
                    try:
                        parsed = json.loads(raw.decode("utf-8"))
                    except Exception as exc:
                        print(f"BAD_JSON: {fname}::{n}: {exc}")
                        problems += 1
                        continue
                    if isinstance(parsed, dict):
                        _, needs_patch = patch_json_model_for_jar(fname, n, json.loads(json.dumps(parsed)))
                        if needs_patch:
                            print(f"UNPATCHED_JSON: {fname}::{n}")
                            problems += 1

            if fname == "suppsquared-neoforge-26.4-1.2.18.jar":
                leftover = sorted(SUPPSQUARED_OBSOLETE_MODELS & names_set)
                if leftover:
                    print(f"OBSOLETE_LOADER_MODELS: {fname} -> {leftover}")
                    problems += len(leftover)

            for src, dst in compute_texture_mirrors(fname, names_set):
                if dst not in names_set:
                    print(f"MISSING_MIRROR_TEX: {fname}::{dst} (from {src})")
                    problems += 1

            if fname == "nourished-0.2.7-beta.5.jar":
                for extra_path, extra_obj in NOURISHED_EXTRA_FILES.items():
                    if extra_path not in names_set:
                        print(f"MISSING_EXTRA_JSON: {fname}::{extra_path}")
                        problems += 1
                    else:
                        try:
                            cur = json.loads(zf.read(extra_path).decode("utf-8"))
                            if cur != extra_obj:
                                print(f"MISMATCH_EXTRA_JSON: {fname}::{extra_path}")
                                problems += 1
                        except Exception as exc:
                            print(f"BAD_EXTRA_JSON: {fname}::{extra_path}: {exc}")
                            problems += 1

    if find_asm_jars(asm_dir):
        rc = run_asm_tool("check", jars, asm_dir)
        if rc != 0:
            problems += 1
    else:
        print("WARN: OW2 ASM jars not found; skipping ASM Batch 7 check.")

    print(f"Checked {len(jars)}/{len(BATCH7_JARS)} Batch 7 jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch 7 Food, Farming, Delight, Let's Do & Building/Decor patcher and verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or Batch 7 jar(s) to patch in place.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify Batch 7 jars in mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_batch7_jars(args.apply)
        if not jars:
            print("No Batch 7 .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc == 0:
            apply_resource_and_hygiene_fixes(jars)
        return rc

    mods_dir = Path(args.check)
    if not mods_dir.is_dir():
        print(f"Directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return check_batch7(mods_dir, args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
