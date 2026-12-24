#!/usr/bin/env python3
"""Swarm Slice C (Create, TinkersConstruct & Create Addons) patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar entries and cleans up temp files.

Jars modified (8; Mantle-26.4-1.11-port.5.jar is intentionally kept untouched):
1. create-26.4-6.0.11.jar:
   - ASM (C4 CRITICAL): adds stateless equals(Object) and hashCode() to
     ItemCopyingRecipe and ToolboxDyeingRecipe so MC 26.4 StreamCodec.unit(...)
     accepts instances produced by MapCodec.unit(...) during neoforge:recipe_content sync.
   - ASM (9 EntityRenderers WARNs): registers a LOWEST-priority RegisterEvent listener
     in CreateClient.onCtorClient (via OalgoEntityRendererRegistrar /
     OalgoEntityRendererFactory) registering all 9 Create entity renderers only if absent
     from ClientRegistries.ENTITY_RENDERER (working around Registrate 1.6.0
     OneTimeEventReceiver consuming the first RegisterEvent before ENTITY_RENDERER).
   - JSON (2 ModelBakery + 2 ModelManager WARNs + 3 proactive Slice-E item models):
     clamps out-of-bounds UVs (>16 or <0) to [0, 16] in creative_motor/block_vertical.json,
     creative_motor/item.json, goggles.json, and item/extendo_grip/item.json.
   - JSON (6 MaterialBaker WARNs): adds "particle": "#side" to
     assets/create/models/block/radial_chassis/side_{x,y,z}.json.
   - JSON (5 LMFTCommon WARNs): removes removed MC 26.4 flowing_* fluid tag entries
     (create:flowing_{tea,honey,chocolate}, minecraft:flowing_{water,lava}).
2. TinkersConstruct-26.4-3.12.1-port.11.jar:
   - ASM (70 ModelBakery NPEs + 70 missing bucket item models): in FluidContainerModel,
     guards ModelManager.getFluidStateModelSet() against "Fluid models not yet initialized"
     NPE during bakeFluidQuads and resolves the stitched fluid still sprite from
     ModelBaker.materials() (SpriteLoader.Preparations) in bake(). Preserves existing
     patch_magic_26_4.py rawFluid/isFluidEmpty/resolveRawFluid patches.
   - JSON (3 ModelDiscovery WARNs): removes 6 orphaned slimy_mud_{blue,green,magma}
     items/*.json and models/item/*.json (zero references in code/blockstates/textures).
   - JSON (1 Mantle WARN): replaces deprecated tconstruct:mob_effect in
     data/tconstruct/tinkering/modifiers/sticky.json with equivalent
     tconstruct:weapon_mob_effect + tconstruct:counter_mob_effect.
3. create-dragons-plus-1.11.9.jar:
   - JSON (6 DataMapLoader WARNs): removes 6 unregistered legacy block data maps
     (air_current_block_interaction/{blasting,freezing,smoking,splashing}.json and
     fragile_fluid_tank/{lava,water}.json).
4. garnished-2.1.9.2+26.4.jar:
   - ASM (9 ModConfigSpec/CORE WARNs): replaces whitespace-only String[]{""} comments
     with empty String[0] in BlockConfig (6 groups) and WorldGenConfig (3 groups).
   - ASM (23 ClientHooks Missing FluidModel WARNs): adds @SubscribeEvent
     oalgo$registerFluidModels(RegisterFluidModelsEvent) to GarnishedClientEvents to
     register FluidModel.Unbaked for all 23 garnished fluids using existing
     assets/garnished/textures/fluid/<name>_{still,flow}.png sprites.
5. Mystical-Suite-26.4.jar:
   - JSON (35 Mantle deprecation WARNs): renames fluid.name -> fluid.fluid in
     data/mysticalagradditions/recipe/tconstruct/**.
6. Create Encased-26.4-1.10.1-fix1.jar:
   - ASM (1 mixin WARN): changes CreateCasingMixinPlugin.getRefMapperConfig() from
     returning "" to returning null.
7. createdeco-2.1.4.jar:
   - JSON (6 TextureSlots$Resolver + 6 MaterialBaker WARNs): adds missing "edge" texture
     ("createdeco:block/palettes/windows/<mat>_window_end") to all 6 *_window_pane item
     models.
8. create_connected-1.3.4-mc1.21.1.jar:
   - JSON (1 mixin CNFE WARN): removes stale 1.20.1 Lithium mixin
     "copycat.fencegate.COMPATPathNodeDefaultsMixin" from create_connected.mixins.json.
   - JSON (2 MaterialBaker WARNs): replaces absent optional-mod textures (createnuclear /
     create_shimmer) in fan_{enriched,glooming}_catalyst/block.json with vanilla
     soul_soil / soul_campfire_fire fallbacks.

Usage:
    python port/tools/patch_swarm_create_tcon_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
    python port/tools/patch_swarm_create_tcon_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

from jar_tools import find_asm_paths as find_asm_jars

TARGET_JARS: tuple[str, ...] = (
    "create-26.4-6.0.11.jar",
    "TinkersConstruct-26.4-3.12.1-port.11.jar",
    "create-dragons-plus-1.11.9.jar",
    "garnished-2.1.9.2+26.4.jar",
    "Mystical-Suite-26.4.jar",
    "Create Encased-26.4-1.10.1-fix1.jar",
    "createdeco-2.1.4.jar",
    "create_connected-1.3.4-mc1.21.1.jar",
)
TARGET_SET: frozenset[str] = frozenset(TARGET_JARS)

SIG_EXTS: tuple[str, ...] = (".sf", ".dsa", ".rsa", ".ec")

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

CREATE_UV_MODELS: tuple[str, ...] = (
    "assets/create/models/block/creative_motor/block_vertical.json",
    "assets/create/models/block/creative_motor/item.json",
    "assets/create/models/block/goggles.json",
    "assets/create/models/item/extendo_grip/item.json",
)

CREATE_RADIAL_CHASSIS_PARENTS: tuple[str, ...] = (
    "assets/create/models/block/radial_chassis/side_x.json",
    "assets/create/models/block/radial_chassis/side_y.json",
    "assets/create/models/block/radial_chassis/side_z.json",
)

CREATE_FLUID_TAG_STRIP: dict[str, frozenset[str]] = {
    "data/c/tags/fluid/tea.json": frozenset({"create:flowing_tea"}),
    "data/c/tags/fluid/honey.json": frozenset({"create:flowing_honey"}),
    "data/c/tags/fluid/chocolate.json": frozenset({"create:flowing_chocolate"}),
    "data/create/tags/fluid/fan_processing_catalysts/splashing.json": frozenset(
        {"minecraft:flowing_water"}
    ),
    "data/create/tags/fluid/fan_processing_catalysts/blasting.json": frozenset(
        {"minecraft:flowing_lava"}
    ),
}

TC_ORPHAN_SLIMY_MUD: tuple[str, ...] = (
    "assets/tconstruct/items/slimy_mud_blue.json",
    "assets/tconstruct/items/slimy_mud_green.json",
    "assets/tconstruct/items/slimy_mud_magma.json",
    "assets/tconstruct/models/item/slimy_mud_blue.json",
    "assets/tconstruct/models/item/slimy_mud_green.json",
    "assets/tconstruct/models/item/slimy_mud_magma.json",
)

TC_STICKY_PATH = "data/tconstruct/tinkering/modifiers/sticky.json"
TC_STICKY_REPLACEMENT: dict[str, Any] = {
    "level_display": "tconstruct:default",
    "modules": [
        {
            "type": "tconstruct:weapon_mob_effect",
            "chance": {
                "each_level": 0.25,
            },
            "effect": "minecraft:slowness",
            "level": {
                "per_level": 0.5,
            },
            "time": {
                "flat": 20.0,
                "random": 10.0,
            },
        },
        {
            "type": "tconstruct:counter_mob_effect",
            "chance": {
                "each_level": 0.25,
            },
            "effect": "minecraft:slowness",
            "level": {
                "per_level": 0.5,
            },
            "time": {
                "flat": 20.0,
                "random": 10.0,
            },
            "tool": {
                "type": "mantle:tag",
                "tag": "tconstruct:modifiable/armor",
            },
        },
    ],
}

CDP_DEAD_DATAMAPS: tuple[str, ...] = (
    "data/create_dragons_plus/data_maps/block/air_current_block_interaction/blasting.json",
    "data/create_dragons_plus/data_maps/block/air_current_block_interaction/freezing.json",
    "data/create_dragons_plus/data_maps/block/air_current_block_interaction/smoking.json",
    "data/create_dragons_plus/data_maps/block/air_current_block_interaction/splashing.json",
    "data/create_dragons_plus/data_maps/block/fragile_fluid_tank/lava.json",
    "data/create_dragons_plus/data_maps/block/fragile_fluid_tank/water.json",
)

CREATEDECO_WINDOW_MATERIALS: tuple[str, ...] = (
    "andesite",
    "brass",
    "copper",
    "industrial_iron",
    "iron",
    "zinc",
)

CC_STALE_MIXIN = "copycat.fencegate.COMPATPathNodeDefaultsMixin"
CC_CATALYST_TEXTURE_FIXES: dict[str, dict[str, tuple[str, str]]] = {
    "assets/create_connected/models/block/fan_enriched_catalyst/block.json": {
        "base": ("createnuclear:block/enriched_soul_soil", "minecraft:block/soul_soil"),
        "fire": (
            "createnuclear:block/enriching/campfire/enriching_flame",
            "minecraft:block/soul_campfire_fire",
        ),
    },
    "assets/create_connected/models/block/fan_glooming_catalyst/block.json": {
        "fire": (
            "create_shimmer:block/ominous_campfire_fire",
            "minecraft:block/soul_campfire_fire",
        ),
    },
}

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmCreateTconAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;

    private static final String CREATE_JAR = "create-26.4-6.0.11.jar";
    private static final String TC_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar";
    private static final String GARN_JAR = "garnished-2.1.9.2+26.4.jar";
    private static final String ENCASED_JAR = "Create Encased-26.4-1.10.1-fix1.jar";

    private static final String ITEM_COPYING = "com/simibubi/create/foundation/recipe/ItemCopyingRecipe";
    private static final String TOOLBOX_DYEING = "com/simibubi/create/content/equipment/toolbox/ToolboxDyeingRecipe";
    private static final String CREATE_CLIENT = "com/simibubi/create/CreateClient";
    private static final String CREATE_REGISTRAR = "com/simibubi/create/OalgoEntityRendererRegistrar";
    private static final String CREATE_FACTORY = "com/simibubi/create/OalgoEntityRendererFactory";

    private static final String[][] CREATE_ENTITY_RENDERERS = new String[][] {
        {"contraption", "com/simibubi/create/content/contraptions/render/OrientedContraptionEntityRenderer"},
        {"stationary_contraption", "com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer"},
        {"gantry_contraption", "com/simibubi/create/content/contraptions/render/ContraptionEntityRenderer"},
        {"carriage_contraption", "com/simibubi/create/content/trains/entity/CarriageContraptionEntityRenderer"},
        {"super_glue", "com/simibubi/create/content/contraptions/glue/SuperGlueRenderer"},
        {"crafting_blueprint", "com/simibubi/create/content/equipment/blueprint/BlueprintRenderer"},
        {"potato_projectile", "com/simibubi/create/content/equipment/potatoCannon/PotatoProjectileRenderer"},
        {"seat", "com/simibubi/create/content/contraptions/actors/seat/SeatEntity$Render"},
        {"package", "com/simibubi/create/content/logistics/box/PackageRenderer"},
    };

    private static final String TC_FCM = "slimeknights/tconstruct/library/client/model/FluidContainerModel";

    private static final String GARN_BLOCK_CFG = "net/dakotapride/garnished/config/BlockConfig";
    private static final String GARN_WORLDGEN_CFG = "net/dakotapride/garnished/config/WorldGenConfig";
    private static final String GARN_CLIENT_EVENTS = "net/dakotapride/garnished/client/GarnishedClientEvents";
    private static final String GARN_FLUID_NAMES = String.join(",",
        "garnish", "apple_cider", "peanut_oil", "cashew_mixture",
        "mastic_resin", "red_mastic_resin", "orange_mastic_resin", "yellow_mastic_resin",
        "green_mastic_resin", "lime_mastic_resin", "blue_mastic_resin", "light_blue_mastic_resin",
        "cyan_mastic_resin", "purple_mastic_resin", "magenta_mastic_resin", "pink_mastic_resin",
        "black_mastic_resin", "gray_mastic_resin", "light_gray_mastic_resin", "white_mastic_resin",
        "brown_mastic_resin", "dragon_breath", "sweet_tea"
    );

    private static final String ENCASED_PLUGIN = "fr/iglee42/createcasing/CreateCasingMixinPlugin";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmCreateTconAsmPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Path.of(args[i]);
            String name = jar.getFileName().toString();
            if (CREATE_JAR.equals(name) || TC_JAR.equals(name) || GARN_JAR.equals(name) || ENCASED_JAR.equals(name)) {
                issues += processJar(jar, apply);
            }
        }
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        Map<String, byte[]> updated = new LinkedHashMap<>();
        Map<String, byte[]> added = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if (CREATE_JAR.equals(fname)) {
                checkAndPatchStatelessRecipe(zf, ITEM_COPYING, updated, notes);
                checkAndPatchStatelessRecipe(zf, TOOLBOX_DYEING, updated, notes);
                checkAndPatchCreateClient(zf, updated, added, notes);
            } else if (TC_JAR.equals(fname)) {
                checkAndPatchFluidContainerModel(zf, updated, notes);
            } else if (GARN_JAR.equals(fname)) {
                checkAndPatchGarnishedConfig(zf, GARN_BLOCK_CFG, 6, updated, notes);
                checkAndPatchGarnishedConfig(zf, GARN_WORLDGEN_CFG, 3, updated, notes);
                checkAndPatchGarnishedClientEvents(zf, updated, notes);
            } else if (ENCASED_JAR.equals(fname)) {
                checkAndPatchEncasedPlugin(zf, updated, notes);
            }
        }

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }

        if (notes.isEmpty()) {
            return 0;
        }

        Path tmp = jarPath.resolveSibling(fname + ".swarmc.asm.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data = updated.containsKey(name) ? updated.get(name) : readAll(zf.getInputStream(in));
                    if ("META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
                for (Map.Entry<String, byte[]> e : added.entrySet()) {
                    writeEntry(zos, e.getKey(), e.getValue(), ZipEntry.DEFLATED, 1767225600000L);
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM patched " + fname + " (" + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        boolean mustStore = origMethod == ZipEntry.STORED || name.endsWith("/");
        if (mustStore) {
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
            if (!first && (block.contains("Digest:") || block.startsWith("Name:"))) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
            }
            if (!first) sb.append("\r\n");
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, String path) throws IOException {
        ZipEntry e = zf.getEntry(path);
        if (e == null) throw new FileNotFoundException("Missing entry: " + path);
        try (InputStream is = zf.getInputStream(e)) {
            return readAll(is);
        }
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

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn == null ? null : insn.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn == null ? null : insn.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    // 1a. Create stateless recipes (ItemCopyingRecipe, ToolboxDyeingRecipe)
    private static void checkAndPatchStatelessRecipe(ZipFile zf, String internalName, Map<String, byte[]> updated, List<String> notes) throws IOException {
        String entry = internalName + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        boolean needEq = !hasMethod(cn, "equals", "(Ljava/lang/Object;)Z");
        boolean needHc = !hasMethod(cn, "hashCode", "()I");
        if (!needEq && !needHc) return;

        if (needEq) {
            MethodNode eq = new MethodNode(Opcodes.ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
            eq.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            eq.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, internalName));
            eq.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(eq);
        }
        if (needHc) {
            MethodNode hc = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", "()I", null, null);
            hc.instructions.add(new LdcInsnNode(internalName.hashCode()));
            hc.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hc);
        }
        updated.put(entry, writeClass(cn));
        notes.add("STATELESS_RECIPE_EQUALS:" + internalName.substring(internalName.lastIndexOf('/') + 1));
    }

    // 1b. CreateClient 9 entity renderers (work around Registrate OneTimeEventReceiver)
    private static void checkAndPatchCreateClient(ZipFile zf, Map<String, byte[]> updated, Map<String, byte[]> added, List<String> notes) throws IOException {
        String ccEntry = CREATE_CLIENT + ".class";
        ClassNode cc = readClass(readEntry(zf, ccEntry));
        MethodNode onCtor = findMethod(cc, "onCtorClient", "(Lnet/neoforged/bus/api/IEventBus;)V");

        boolean hooked = false;
        for (AbstractInsnNode insn : onCtor.instructions.toArray()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && CREATE_REGISTRAR.equals(ti.desc)) {
                hooked = true;
                break;
            }
        }
        byte[] regBytes = buildCreateRegistrarClass();
        byte[] facBytes = buildCreateFactoryClass();
        boolean hasReg = zf.getEntry(CREATE_REGISTRAR + ".class") != null;
        boolean hasFac = zf.getEntry(CREATE_FACTORY + ".class") != null;

        if (!hooked) {
            InsnList inject = new InsnList();
            inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
            inject.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/bus/api/EventPriority", "LOWEST", "Lnet/neoforged/bus/api/EventPriority;"));
            inject.add(new LdcInsnNode(Type.getObjectType("net/neoforged/neoforge/registries/RegisterEvent")));
            inject.add(new TypeInsnNode(Opcodes.NEW, CREATE_REGISTRAR));
            inject.add(new InsnNode(Opcodes.DUP));
            inject.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CREATE_REGISTRAR, "<init>", "()V", false));
            inject.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "addListener",
                "(Lnet/neoforged/bus/api/EventPriority;Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
            onCtor.instructions.insert(inject);
            updated.put(ccEntry, writeClass(cc));
            notes.add("CREATE_CLIENT_ENTITY_RENDERERS_HOOK");
        }
        if (!hasReg) {
            added.put(CREATE_REGISTRAR + ".class", regBytes);
            notes.add("CREATE_ADD_REGISTRAR");
        } else if (!Arrays.equals(readEntry(zf, CREATE_REGISTRAR + ".class"), regBytes)) {
            updated.put(CREATE_REGISTRAR + ".class", regBytes);
            notes.add("CREATE_UPDATE_REGISTRAR");
        }
        if (!hasFac) {
            added.put(CREATE_FACTORY + ".class", facBytes);
            notes.add("CREATE_ADD_FACTORY");
        } else if (!Arrays.equals(readEntry(zf, CREATE_FACTORY + ".class"), facBytes)) {
            updated.put(CREATE_FACTORY + ".class", facBytes);
            notes.add("CREATE_UPDATE_FACTORY");
        }
    }

    private static byte[] buildCreateFactoryClass() {
        ClassNode cn = new ClassNode(ASM_API);
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = CREATE_FACTORY;
        cn.superName = "java/lang/Object";
        cn.interfaces = Arrays.asList(
            "java/util/function/Supplier",
            "net/minecraft/client/renderer/entity/EntityRendererProvider"
        );
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "kind", "I", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(I)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CREATE_FACTORY, "kind", "I"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode get = new MethodNode(Opcodes.ACC_PUBLIC, "get", "()Ljava/lang/Object;", null, null);
        get.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        get.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(get);

        String ctxDesc = "Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;";
        MethodNode create = new MethodNode(Opcodes.ACC_PUBLIC, "create",
            "(" + ctxDesc + ")Lnet/minecraft/client/renderer/entity/EntityRenderer;", null, null);
        int count = CREATE_ENTITY_RENDERERS.length;
        LabelNode[] labels = new LabelNode[count];
        for (int i = 0; i < count; i++) labels[i] = new LabelNode();
        LabelNode dflt = new LabelNode();

        create.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        create.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CREATE_FACTORY, "kind", "I"));
        create.instructions.add(new TableSwitchInsnNode(0, count - 1, dflt, labels));
        Object[] locals = new Object[] {CREATE_FACTORY, "net/minecraft/client/renderer/entity/EntityRendererProvider$Context"};
        for (int i = 0; i < count; i++) {
            String rcls = CREATE_ENTITY_RENDERERS[i][1];
            create.instructions.add(labels[i]);
            create.instructions.add(new FrameNode(Opcodes.F_FULL, 2, locals, 0, new Object[0]));
            create.instructions.add(new TypeInsnNode(Opcodes.NEW, rcls));
            create.instructions.add(new InsnNode(Opcodes.DUP));
            create.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            create.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, rcls, "<init>", "(" + ctxDesc + ")V", false));
            create.instructions.add(new InsnNode(Opcodes.ARETURN));
        }
        create.instructions.add(dflt);
        create.instructions.add(new FrameNode(Opcodes.F_FULL, 2, locals, 0, new Object[0]));
        create.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        create.instructions.add(new InsnNode(Opcodes.DUP));
        create.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "()V", false));
        create.instructions.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(create);

        return writeClass(cn);
    }

    private static byte[] buildCreateRegistrarClass() {
        ClassNode cn = new ClassNode(ASM_API);
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = CREATE_REGISTRAR;
        cn.superName = "java/lang/Object";
        cn.interfaces = Collections.singletonList("java/util/function/Consumer");

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode accept = new MethodNode(Opcodes.ACC_PUBLIC, "accept", "(Ljava/lang/Object;)V", null, null);
        LabelNode skip = new LabelNode();
        accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        accept.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/registries/RegisterEvent"));
        accept.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        accept.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/core/registries/ClientRegistries",
            "ENTITY_RENDERER", "Lnet/minecraft/resources/ResourceKey;"));
        accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        accept.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/RegisterEvent",
            "getRegistryKey", "()Lnet/minecraft/resources/ResourceKey;", false));
        accept.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        accept.instructions.add(new JumpInsnNode(Opcodes.IFEQ, skip));
        accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        accept.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/RegisterEvent",
            "getRegistry", "()Lnet/minecraft/core/Registry;", false));
        accept.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        for (int i = 0; i < CREATE_ENTITY_RENDERERS.length; i++) {
            accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            accept.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            accept.instructions.add(new LdcInsnNode(CREATE_ENTITY_RENDERERS[i][0]));
            accept.instructions.add(new IntInsnNode(Opcodes.BIPUSH, i));
            accept.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CREATE_REGISTRAR, "registerIfAbsent",
                "(Lnet/neoforged/neoforge/registries/RegisterEvent;Lnet/minecraft/core/Registry;Ljava/lang/String;I)V", false));
        }
        accept.instructions.add(skip);
        accept.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[] {CREATE_REGISTRAR, "java/lang/Object", "net/neoforged/neoforge/registries/RegisterEvent"},
            0, new Object[0]));
        accept.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(accept);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "registerIfAbsent",
            "(Lnet/neoforged/neoforge/registries/RegisterEvent;Lnet/minecraft/core/Registry;Ljava/lang/String;I)V", null, null);
        LabelNode end = new LabelNode();
        helper.instructions.add(new LdcInsnNode("create"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
            "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
            "containsKey", "(Lnet/minecraft/resources/Identifier;)Z", true));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, end));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/core/registries/ClientRegistries",
            "ENTITY_RENDERER", "Lnet/minecraft/resources/ResourceKey;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        helper.instructions.add(new TypeInsnNode(Opcodes.NEW, CREATE_FACTORY));
        helper.instructions.add(new InsnNode(Opcodes.DUP));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CREATE_FACTORY, "<init>", "(I)V", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/RegisterEvent",
            "register", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;Ljava/util/function/Supplier;)V", false));
        helper.instructions.add(end);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[] {"net/neoforged/neoforge/registries/RegisterEvent", "net/minecraft/core/Registry",
                "java/lang/String", Opcodes.INTEGER, "net/minecraft/resources/Identifier"},
            0, new Object[0]));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        return writeClass(cn);
    }

    // 2. TinkersConstruct FluidContainerModel
    private static void checkAndPatchFluidContainerModel(ZipFile zf, Map<String, byte[]> updated, List<String> notes) throws IOException {
        String entry = TC_FCM + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        boolean changed = false;

        String safeDesc = "(Lnet/minecraft/client/resources/model/ModelManager;Lnet/minecraft/world/level/material/Fluid;)Lnet/minecraft/client/renderer/block/FluidModel;";
        String resDesc = "(Lnet/minecraft/client/resources/model/ModelBaker;Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/client/resources/model/ModelDebugName;)Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;";
        String bakeQuadsDesc = "(Lnet/minecraft/client/resources/model/ModelBaker$Interner;Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/client/resources/model/sprite/Material$Baked;ZLnet/minecraft/client/renderer/texture/TextureAtlasSprite;)Ljava/util/List;";
        String bakeDesc = "(Lnet/minecraft/client/resources/model/sprite/TextureSlots;Lnet/minecraft/client/resources/model/ModelBaker;Lnet/minecraft/client/renderer/block/dispatch/ModelState;Lnet/minecraft/client/resources/model/ModelDebugName;Lnet/minecraft/util/context/ContextMap;)Lnet/minecraft/client/resources/model/geometry/QuadCollection;";

        if (!hasMethod(cn, "oalgo$safeGetFluidModel", safeDesc)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeGetFluidModel", safeDesc, null, null);
            LabelNode nonNull = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode hasSet = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchNpe = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchNpe, "java/lang/NullPointerException"));

            Object[] baseLocals = new Object[] {
                "net/minecraft/client/resources/model/ModelManager",
                "net/minecraft/world/level/material/Fluid"
            };
            Object[] setLocals = new Object[] {
                "net/minecraft/client/resources/model/ModelManager",
                "net/minecraft/world/level/material/Fluid",
                "net/minecraft/client/renderer/block/FluidStateModelSet"
            };

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(nonNull);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, baseLocals, 0, new Object[0]));
            m.instructions.add(tryStart);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/ModelManager",
                "getFluidStateModelSet", "()Lnet/minecraft/client/renderer/block/FluidStateModelSet;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasSet));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(hasSet);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 3, setLocals, 0, new Object[0]));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/Fluid",
                "defaultFluidState", "()Lnet/minecraft/world/level/material/FluidState;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/block/FluidStateModelSet",
                "get", "(Lnet/minecraft/world/level/material/FluidState;)Lnet/minecraft/client/renderer/block/FluidModel;", false));
            m.instructions.add(tryEnd);
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(catchNpe);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, baseLocals, 1, new Object[] {"java/lang/NullPointerException"}));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
            changed = true;
            notes.add("TC_FCM_ADD_SAFE_GET");
        }

        if (!hasMethod(cn, "oalgo$resolveFluidSprite", resDesc)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$resolveFluidSprite", resDesc, null, null);
            LabelNode retNull = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "slimeknights/mantle/fluid/texture/FluidTextureManager",
                "getIfPresent", "(Lnet/minecraft/world/level/material/Fluid;)Lslimeknights/mantle/fluid/texture/FluidTexture;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "slimeknights/mantle/fluid/texture/FluidTexture",
                "still", "()Lnet/minecraft/resources/Identifier;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/resources/model/ModelBaker",
                "materials", "()Lnet/minecraft/client/resources/model/sprite/MaterialBaker;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/resources/model/sprite/Material"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/resources/model/sprite/Material",
                "<init>", "(Lnet/minecraft/resources/Identifier;)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/sprite/MaterialBaker",
                "get", "(Lnet/minecraft/client/resources/model/sprite/Material;Lnet/minecraft/client/resources/model/ModelDebugName;)Lnet/minecraft/client/resources/model/sprite/Material$Baked;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/sprite/Material$Baked",
                "sprite", "()Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(retNull);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[] {
                    "net/minecraft/client/resources/model/ModelBaker",
                    "net/minecraft/world/level/material/Fluid",
                    "net/minecraft/client/resources/model/ModelDebugName"
                }, 0, new Object[0]));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
            changed = true;
            notes.add("TC_FCM_ADD_RESOLVE_SPRITE");
        }

        MethodNode bakeQuads = findMethod(cn, "bakeFluidQuads", bakeQuadsDesc);
        for (AbstractInsnNode insn : bakeQuads.instructions.toArray()) {
            if (insn instanceof MethodInsnNode m1
                    && m1.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/client/resources/model/ModelManager".equals(m1.owner)
                    && "getFluidStateModelSet".equals(m1.name)) {
                AbstractInsnNode n2 = nextReal(m1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 1
                        && n3 instanceof MethodInsnNode m3 && "defaultFluidState".equals(m3.name)
                        && n4 instanceof MethodInsnNode m4 && "net/minecraft/client/renderer/block/FluidStateModelSet".equals(m4.owner)
                        && "get".equals(m4.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TC_FCM, "oalgo$safeGetFluidModel", safeDesc, false));
                    bakeQuads.instructions.insertBefore(m1, rep);
                    bakeQuads.instructions.remove(m1);
                    bakeQuads.instructions.remove(n2);
                    bakeQuads.instructions.remove(n3);
                    bakeQuads.instructions.remove(n4);
                    changed = true;
                    notes.add("TC_FCM_PATCH_BAKE_FLUID_QUADS");
                }
            }
        }

        MethodNode bake = findMethod(cn, "bake", bakeDesc);
        for (AbstractInsnNode insn : bake.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && TC_FCM.equals(mi.owner)
                    && "bakeFluidQuads".equals(mi.name)
                    && bakeQuadsDesc.equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TC_FCM, "resolveRawFluid", "()Lnet/minecraft/world/level/material/Fluid;", false));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TC_FCM, "oalgo$resolveFluidSprite", resDesc, false));
                    bake.instructions.insertBefore(prev, rep);
                    bake.instructions.remove(prev);
                    changed = true;
                    notes.add("TC_FCM_PATCH_BAKE_SPRITE");
                }
            }
        }

        if (changed) {
            updated.put(entry, writeClass(cn));
        }
    }

    // 3a. Garnished BlockConfig / WorldGenConfig whitespace group comments
    private static void checkAndPatchGarnishedConfig(ZipFile zf, String internalName, int expected, Map<String, byte[]> updated, List<String> notes) throws IOException {
        String entry = internalName + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        MethodNode init = findMethod(cn, "<init>", "()V");
        int count = 0;
        for (AbstractInsnNode insn : init.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && "group".equals(mi.name)
                    && "(ILjava/lang/String;[Ljava/lang/String;)Lcom/simibubi/create/infrastructure/config/ConfigBase$ConfigGroup;".equals(mi.desc)) {
                AbstractInsnNode a6 = prevReal(mi);
                AbstractInsnNode a5 = prevReal(a6);
                AbstractInsnNode a4 = prevReal(a5);
                AbstractInsnNode a3 = prevReal(a4);
                AbstractInsnNode a2 = prevReal(a3);
                AbstractInsnNode a1 = prevReal(a2);
                if (a1 != null && a1.getOpcode() == Opcodes.ICONST_1
                        && a2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.ANEWARRAY && "java/lang/String".equals(t2.desc)
                        && a3 != null && a3.getOpcode() == Opcodes.DUP
                        && a4 != null && a4.getOpcode() == Opcodes.ICONST_0
                        && a5 instanceof LdcInsnNode l5 && l5.cst instanceof String s && s.trim().isEmpty()
                        && a6 != null && a6.getOpcode() == Opcodes.AASTORE) {
                    InsnList rep = new InsnList();
                    rep.add(new InsnNode(Opcodes.ICONST_0));
                    rep.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
                    init.instructions.insertBefore(a1, rep);
                    init.instructions.remove(a1);
                    init.instructions.remove(a2);
                    init.instructions.remove(a3);
                    init.instructions.remove(a4);
                    init.instructions.remove(a5);
                    init.instructions.remove(a6);
                    count++;
                }
            }
        }
        if (count > 0) {
            updated.put(entry, writeClass(cn));
            notes.add("GARN_CFG_EMPTY_COMMENTS:" + internalName.substring(internalName.lastIndexOf('/') + 1) + "=" + count + "(exp " + expected + ")");
        }
    }

    // 3b. GarnishedClientEvents RegisterFluidModelsEvent (23 fluids, LOWEST priority fallback)
    private static boolean hasLowestPriority(MethodNode m) {
        if (m.visibleAnnotations == null) return false;
        for (AnnotationNode an : m.visibleAnnotations) {
            if ("Lnet/neoforged/bus/api/SubscribeEvent;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("priority".equals(an.values.get(i)) && an.values.get(i + 1) instanceof String[] ev
                            && ev.length == 2 && "Lnet/neoforged/bus/api/EventPriority;".equals(ev[0])
                            && "LOWEST".equals(ev[1])) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static AnnotationNode makeLowestSubscribeEvent() {
        AnnotationNode an = new AnnotationNode("Lnet/neoforged/bus/api/SubscribeEvent;");
        an.values = new ArrayList<>();
        an.values.add("priority");
        an.values.add(new String[] {"Lnet/neoforged/bus/api/EventPriority;", "LOWEST"});
        return an;
    }

    private static void checkAndPatchGarnishedClientEvents(ZipFile zf, Map<String, byte[]> updated, List<String> notes) throws IOException {
        String entry = GARN_CLIENT_EVENTS + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        String desc = "(Lnet/neoforged/neoforge/client/event/RegisterFluidModelsEvent;)V";
        if (hasMethod(cn, "oalgo$registerFluidModels", desc)) {
            MethodNode existing = findMethod(cn, "oalgo$registerFluidModels", desc);
            if (!hasLowestPriority(existing)) {
                if (existing.visibleAnnotations == null) existing.visibleAnnotations = new ArrayList<>();
                existing.visibleAnnotations.removeIf(an -> "Lnet/neoforged/bus/api/SubscribeEvent;".equals(an.desc));
                existing.visibleAnnotations.add(makeLowestSubscribeEvent());
                updated.put(entry, writeClass(cn));
                notes.add("GARN_SET_FLUID_MODELS_LOWEST");
            }
            return;
        }

        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$registerFluidModels", desc, null, null);
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(makeLowestSubscribeEvent());

        LabelNode loop = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchIse = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchIse, "java/lang/IllegalStateException"));

        Object[] loopLocals = new Object[] {
            "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent",
            "[Ljava/lang/String;",
            Opcodes.INTEGER
        };
        Object[] catchLocals = new Object[] {
            "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent",
            "[Ljava/lang/String;",
            Opcodes.INTEGER,
            "java/lang/String",
            "net/minecraft/world/level/material/Fluid"
        };

        m.instructions.add(new LdcInsnNode(GARN_FLUID_NAMES));
        m.instructions.add(new LdcInsnNode(","));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "split", "(Ljava/lang/String;)[Ljava/lang/String;", false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));

        m.instructions.add(loop);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 3, loopLocals, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
            "FLUID", "Lnet/minecraft/core/DefaultedRegistry;"));
        m.instructions.add(new LdcInsnNode("garnished"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
            "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
            "getValue", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/Fluid"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, next));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids",
            "EMPTY", "Lnet/minecraft/world/level/material/Fluid;"));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, next));

        m.instructions.add(tryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/renderer/block/FluidModel$Unbaked"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        emitFluidMaterial(m, "_still");
        emitFluidMaterial(m, "_flow");
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/renderer/block/FluidModel$Unbaked",
            "<init>", "(Lnet/minecraft/client/resources/model/sprite/Material;Lnet/minecraft/client/resources/model/sprite/Material;Lnet/minecraft/client/resources/model/sprite/Material;Lnet/neoforged/neoforge/client/fluid/FluidTintSource;)V", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent",
            "register", "(Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/client/renderer/block/FluidModel$Unbaked;)V", false));
        m.instructions.add(tryEnd);
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, next));

        m.instructions.add(catchIse);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 5, catchLocals, 1, new Object[] {"java/lang/IllegalStateException"}));
        m.instructions.add(new InsnNode(Opcodes.POP));

        m.instructions.add(next);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 3, loopLocals, 0, new Object[0]));
        m.instructions.add(new IincInsnNode(2, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

        m.instructions.add(done);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 3, loopLocals, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(m);
        updated.put(entry, writeClass(cn));
        notes.add("GARN_ADD_FLUID_MODELS_LISTENER");
    }

    private static void emitFluidMaterial(MethodNode m, String suffix) {
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/resources/model/sprite/Material"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new LdcInsnNode("garnished"));
        m.instructions.add(new LdcInsnNode("fluid/"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        m.instructions.add(new LdcInsnNode(suffix));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
            "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/resources/model/sprite/Material",
            "<init>", "(Lnet/minecraft/resources/Identifier;)V", false));
    }

    // 4. Create Encased CreateCasingMixinPlugin.getRefMapperConfig() -> null
    private static void checkAndPatchEncasedPlugin(ZipFile zf, Map<String, byte[]> updated, List<String> notes) throws IOException {
        String entry = ENCASED_PLUGIN + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        MethodNode m = findMethod(cn, "getRefMapperConfig", "()Ljava/lang/String;");
        boolean changed = false;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.isEmpty()) {
                m.instructions.set(ldc, new InsnNode(Opcodes.ACONST_NULL));
                changed = true;
            }
        }
        if (changed) {
            updated.put(entry, writeClass(cn));
            notes.add("ENCASED_REFMAP_NULL");
        }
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


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_create_tcon_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmCreateTconAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmCreateTconAsmPatcher", mode, *[str(j) for j in jars]],
            check=False,
        )
        return proc.returncode


def format_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    blocks = text.split("\n\n")
    out_blocks: list[str] = []
    for idx, block in enumerate(blocks):
        if not block.strip():
            continue
        lines = block.split("\n")
        if idx > 0 and any("-Digest:" in ln or "-Digest-Manifest" in ln for ln in lines):
            continue
        if idx == 0:
            lines = [ln for ln in lines if "-Digest-Manifest" not in ln]
        out_blocks.append("\r\n".join(lines) + "\r\n")
    return ("\r\n".join(out_blocks) + "\r\n").encode("utf-8")


def clamp_uv_recursive(obj: Any) -> bool:
    changed = False
    if isinstance(obj, dict):
        uv = obj.get("uv")
        if isinstance(uv, list) and len(uv) == 4:
            new_uv = []
            for v in uv:
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    if v > 16:
                        new_uv.append(16)
                        changed = True
                    elif v < 0:
                        new_uv.append(0)
                        changed = True
                    else:
                        new_uv.append(v)
                else:
                    new_uv.append(v)
            if changed:
                obj["uv"] = new_uv
        for val in obj.values():
            if clamp_uv_recursive(val):
                changed = True
    elif isinstance(obj, list):
        for item in obj:
            if clamp_uv_recursive(item):
                changed = True
    return changed


def write_zip_entry(zout: zipfile.ZipFile, info: zipfile.ZipInfo, data: bytes) -> None:
    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
    zi.compress_type = info.compress_type
    zi.external_attr = info.external_attr
    if zi.compress_type == zipfile.ZIP_STORED:
        zi.file_size = len(data)
        zi.compress_size = len(data)
        zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
    zout.writestr(zi, data, compress_type=zi.compress_type)


def process_jar_resources(jar_path: Path, apply_mode: bool) -> list[str]:
    fname = jar_path.name
    issues: list[str] = []
    updated: dict[str, bytes] = {}
    deleted: set[str] = set()

    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = zin.infolist()
        names = {e.filename for e in entries}

        if fname == "create-26.4-6.0.11.jar":
            for mp in CREATE_UV_MODELS:
                if mp in names:
                    obj = json.loads(zin.read(mp).decode("utf-8-sig"))
                    if clamp_uv_recursive(obj):
                        updated[mp] = format_json(obj)
                        issues.append(f"OOB_UV:{mp}")
            for mp in CREATE_RADIAL_CHASSIS_PARENTS:
                if mp in names:
                    obj = json.loads(zin.read(mp).decode("utf-8-sig"))
                    tex = obj.setdefault("textures", {})
                    if isinstance(tex, dict) and "particle" not in tex:
                        tex["particle"] = "#side"
                        updated[mp] = format_json(obj)
                        issues.append(f"MISSING_PARTICLE:{mp}")
            for tp, bad_vals in CREATE_FLUID_TAG_STRIP.items():
                if tp in names:
                    obj = json.loads(zin.read(tp).decode("utf-8-sig"))
                    vals = obj.get("values")
                    if isinstance(vals, list):
                        new_vals = [v for v in vals if v not in bad_vals]
                        if len(new_vals) != len(vals):
                            obj["values"] = new_vals
                            updated[tp] = format_json(obj)
                            issues.append(f"DEAD_FLUID_TAG:{tp}")

        elif fname == "TinkersConstruct-26.4-3.12.1-port.11.jar":
            for op in TC_ORPHAN_SLIMY_MUD:
                if op in names:
                    deleted.add(op)
                    issues.append(f"ORPHAN_SLIMY_MUD:{op}")
            if TC_STICKY_PATH in names:
                obj = json.loads(zin.read(TC_STICKY_PATH).decode("utf-8-sig"))
                mods = obj.get("modules", [])
                if any(isinstance(m, dict) and m.get("type") == "tconstruct:mob_effect" for m in mods):
                    updated[TC_STICKY_PATH] = format_json(TC_STICKY_REPLACEMENT)
                    issues.append(f"DEPRECATED_MOB_EFFECT:{TC_STICKY_PATH}")

        elif fname == "create-dragons-plus-1.11.9.jar":
            for dp in CDP_DEAD_DATAMAPS:
                if dp in names:
                    deleted.add(dp)
                    issues.append(f"UNREGISTERED_DATAMAP:{dp}")

        elif fname == "Mystical-Suite-26.4.jar":
            for n in sorted(names):
                if n.startswith("data/mysticalagradditions/recipe/tconstruct/") and n.endswith(".json"):
                    raw = zin.read(n)
                    if b'"name"' not in raw:
                        continue
                    obj = json.loads(raw.decode("utf-8-sig"))
                    fluid = obj.get("fluid")
                    if isinstance(fluid, dict) and "name" in fluid and "fluid" not in fluid:
                        new_fluid: dict[str, Any] = {}
                        for k, v in fluid.items():
                            new_fluid["fluid" if k == "name" else k] = v
                        obj["fluid"] = new_fluid
                        updated[n] = format_json(obj)
                        issues.append(f"FLUID_NAME_KEY:{n}")

        elif fname == "createdeco-2.1.4.jar":
            for mat in CREATEDECO_WINDOW_MATERIALS:
                mp = f"assets/createdeco/models/item/{mat}_window_pane.json"
                if mp in names:
                    obj = json.loads(zin.read(mp).decode("utf-8-sig"))
                    tex = obj.setdefault("textures", {})
                    if isinstance(tex, dict) and "edge" not in tex:
                        tex["edge"] = f"createdeco:block/palettes/windows/{mat}_window_end"
                        updated[mp] = format_json(obj)
                        issues.append(f"MISSING_EDGE_TEX:{mp}")

        elif fname == "create_connected-1.3.4-mc1.21.1.jar":
            if "create_connected.mixins.json" in names:
                obj = json.loads(zin.read("create_connected.mixins.json").decode("utf-8-sig"))
                mixins = obj.get("mixins", [])
                if isinstance(mixins, list) and CC_STALE_MIXIN in mixins:
                    obj["mixins"] = [m for m in mixins if m != CC_STALE_MIXIN]
                    updated["create_connected.mixins.json"] = format_json(obj)
                    issues.append(f"STALE_LITHIUM_MIXIN:{CC_STALE_MIXIN}")
            for mp, slot_map in CC_CATALYST_TEXTURE_FIXES.items():
                if mp in names:
                    obj = json.loads(zin.read(mp).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if isinstance(tex, dict):
                        changed = False
                        for slot, (bad, repl) in slot_map.items():
                            if tex.get(slot) == bad:
                                tex[slot] = repl
                                changed = True
                        if changed:
                            updated[mp] = format_json(obj)
                            issues.append(f"OPTIONAL_CATALYST_TEX:{mp}")

        if not apply_mode or not issues:
            return issues

        tmp = jar_path.with_suffix(".jar.swarmc.res.tmp")
        try:
            with zipfile.ZipFile(tmp, "w") as zout:
                for info in entries:
                    n = info.filename
                    if n in deleted:
                        continue
                    if n.upper().startswith("META-INF/") and n.lower().endswith(SIG_EXTS):
                        continue
                    data = updated.get(n, zin.read(n))
                    if n == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                    write_zip_entry(zout, info, data)
        except Exception:
            if tmp.exists():
                tmp.unlink()
            raise

    os.replace(tmp, jar_path)
    print(f"Resources patched {fname} ({len(issues)} item(s))")
    return issues


def collect_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    jars.append(cand)
                    seen.add(cand.resolve())
        elif p.is_file() and p.name in TARGET_SET and p.resolve() not in seen:
            jars.append(p)
            seen.add(p.resolve())
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Slice C (Create, TinkersConstruct & Create Addons) patcher and verifier."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods directory or target jar(s) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify all 8 Slice C jars in mods directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_jars(args.apply)
        if not jars:
            print("No Slice C target jars found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        for jp in jars:
            process_jar_resources(jp, apply_mode=True)
        return 0

    mods_dir = Path(args.check)
    if not mods_dir.is_dir():
        print(f"Directory not found: {mods_dir}", file=sys.stderr)
        return 1

    problems = 0
    jars: list[Path] = []
    for name in TARGET_JARS:
        jp = mods_dir / name
        if not jp.is_file():
            print(f"MISSING_JAR: {name}")
            problems += 1
            continue
        jars.append(jp)
        try:
            with zipfile.ZipFile(jp, "r") as zf:
                bad = zf.testzip()
                if bad is not None:
                    print(f"CORRUPT_ZIP: {name} -> {bad}")
                    problems += 1
        except Exception as exc:
            print(f"ZIP_ERR: {name} -> {exc}")
            problems += 1

    rc = run_asm_tool("check", jars, args.asm_dir)
    if rc != 0:
        problems += 1

    for jp in jars:
        for iss in process_jar_resources(jp, apply_mode=False):
            print(f"RES_ISSUE: {jp.name} :: {iss}")
            problems += 1

    print(f"Checked {len(jars)} Slice C jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
