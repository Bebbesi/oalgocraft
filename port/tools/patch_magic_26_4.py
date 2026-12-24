#!/usr/bin/env python3
"""Batch 6 (39 Magic, Bosses, Mobs, Biomes & RPG jars) patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta:
1. TinkersConstruct-26.4-3.12.1-port.11.jar:
   - ASM (FluidContainerModel): avoids constructing FluidStack(fluid, 1000) during
     early model deserialization before DefaultDataComponentsBoundEvent (fixes all 70
     Holder$Reference.components() bucket model ERRORs + 70 downstream missing models).
   - Adds "particle" texture ref to item models defining "textures" without "particle"
     (fixes 225 missing particle warnings).
   - Moves assets/tconstruct/Credits.txt -> META-INF/tconstruct_Credits.txt.
   - Fixes unquoted hex / comma errors in assets/tconstruct/book/**/*.json.
2. irons_spellbooks-26.4-3.16.4.jar:
   - ASM (LecternBlockEntityMixin + LecternBlockEntityUpdateMixin + MixinPlugin):
     splits getUpdatePacket/getUpdateTag into LecternBlockEntityUpdateMixin disabled
     when amendments is loaded (fixes 2 overwrite conflict WARNs).
   - ASM (ClientSetup): registers ZombieRenderer::new for CATACOMBS_ZOMBIE and
     VindicatorRenderer::new for MAGEHUNTER_VINDICATOR (fixes 2 missing renderer WARNs).
   - Migrates all 30 neoforge:separate_transforms models to MC 26.4
     minecraft:select (display_context) in items/*.json + clean base models.
   - Removes dead "refmap" key from irons_spellbooks.mixins.json.
3. cataclysm_spellbooks-26.4-1.1.11.jar:
   - Migrates all 9 neoforge:separate_transforms models.
   - Moves player_animation/casting_animations.json -> player_animations/casting_animations.json.
   - Fixes hellfire_forge.json (#missing -> #2, adds particle) and coral_staff.json (adds particle).
   - Fixes abyssal_upgrade_orb.png.mcmeta unused frame 4 ([0,1,2,3] -> [0,1,2,3,4]).
   - Adds items/affinity_ring_technomancy.json & models/item/affinity_ring_technomancy.json.
4. goety-3.2.3.jar:
   - Migrates all 8 neoforge:separate_transforms models.
   - Fixes 7 dark_altar*_activated.json composite models (#altar unresolved texture).
   - Moves invalid data/goety/structure/wind_shrine/big_tower_floor_4 (2).nbt ->
     big_tower_floor_4_alt.nbt.
   - Removes dead "refmap" keys from goety/vivideru mixin JSONs.
5. malum-26.4-1.8.2.jar:
   - Migrates 6 neoforge:separate_transforms + 2 neoforge:item_layers models.
   - Clamps out-of-range UVs (> 16) in repair_pylon.json & repair_pylon_component_middle.json.
   - Removes C++-style comment in assets/malum/lang/ru_ru.json.
   - Removes dead "refmap" key from malum.mixins.json.
6. aces_spell_utils-26.4-1.2.7.5.jar:
   - Migrates all 5 neoforge:separate_transforms models.
   - Removes cyclic self-parent in example_gun.json; fixes scroll_ritual.json texture ref.
   - Moves player_animation/casting_animations.json -> player_animations/casting_animations.json.
   - Removes dead "refmap" key from aces_spell_utils.mixins.json.
7. Quark-26.4-4.1-490.jar:
   - ASM: returns null from getItemColorProviderName() in the 7 Quark block classes
     (items/*.json already use 26.4 tints; fixes Item color providers ERROR).
   - Removes redundant flower_amount: "1|2|3|4" from water_pink_petals.json.
   - Updates wolf sounds in sounds.json to MC 26.4 mob/wolf/classic/* paths.
   - Copies resourcepacks/quark_programmer_art/assets/quark/textures/block/root.png ->
     assets/quark/textures/block/root.png.
   - Removes dead "refmap" keys from quark*.mixins.json.
8. aether-26.4-1.5.10-neoforge.jar & deep_aether-26.4-1.1.5.1.jar:
   - aether: removes duplicate slot/ directory source from assets/minecraft/atlases/blocks.json
     (fixes all curios:slot/*, aether:slot/*, artifacts:slot/*, malum:slot/* duplicate sprites).
   - aether & deep_aether: adds particle textures to doorway/wall/locked models; removes
     redundant flower_amount: "1|2|3|4" from deep_aether:glowing_spores.json; removes
     aether dead refmap.
9. productivebees-26.4-13.13.0.jar:
   - Migrates honey_bucket to NeoForge 26.4 DynamicFluidContainerModel (neoforge:fluid_container
     in items/honey_bucket.json) and removes broken legacy models/item/honey_bucket.json.
   - Adds missing blockstates, block models, item models, and items/*.json for all 6 missing
     beehive/expansion blocks (environmental_wisteria, quark_blossom, quark_azalea -> 576 variants).
10. alexscaves-2.0.4.jar:
    - ASM (SwampHutPieceMixin): removes redundant second constructor (eliminates ctor WARN).
    - Clamps out-of-range UVs (> 16) in abyssal_altar.json & uranium_rod.json.
    - Fixes invalid UTF-8 bytes in ru_ru.json / uk_ua.json; removes dead refmap.
11. alexsmobs, atmospheric, autumnity, environmental, upgrade_aquatic, buzzier_bees,
    neapolitan, ars_nouveau (+ nuggets JiJ), ars_additions, L_Enders_Cataclysm,
    Aquaculture, incantation, mowziesmobs, lodestone, occultism, ToughAsNails:
    - Fixes separate_transforms (autumnity 2, atmospheric 1), atlas duplicate sprites
      (neapolitan 60), missing milkshake cauldron blockstates/models (neapolitan 9),
      horse eat sound paths (environmental 15), potted_water_hyacinth block atlas sprite
      (atmospheric), chiseled bookshelf missing particle refs (atmospheric/environmental/
      upgrade_aquatic), elder_chiseled_coralstone typo (upgrade_aquatic), block/cube_all
      with custom elements (ars_nouveau/ars_additions), undying_charm.png.mcmeta
      (ars_additions), maledictus_Idle3.ogg uppercase path (cataclysm), pack.mcmeta
      min_format/max_format (incantation), mowziesmobs missing particle refs, invalid
      asset paths (alexsmobs), malformed lang JSONs (autumnity/aquaculture/cataclysm),
      and dead mixin refmaps across all Batch 6 outer + JiJ jars.

Usage:
    python port/tools/patch_magic_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
    python port/tools/patch_magic_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_java_tool as find_jdk_tool

BATCH6_JARS = (
    "aces_spell_utils-26.4-1.2.7.5.jar",
    "advancednetherite-neoforge-2.4.5-26.4.jar",
    "aether-26.4-1.5.10-neoforge.jar",
    "alexscaves-2.0.4.jar",
    "alexsmobs-2.2.3-neoforge+26.4.jar",
    "Aquaculture-26.4-2.10.2.jar",
    "aquaculturedelight-26.4-1.2.0.jar",
    "armoroftheages-neoforge-26.4-1.8.0.jar",
    "ars_additions-26.4-21.3.0.jar",
    "ars_nouveau-26.4-5.14.0.jar",
    "ars_ocultas-26.4-2.6.2.jar",
    "artifacts-neoforge-15.1.3.jar",
    "atmospheric-26.4-7.1.1.jar",
    "autumnity-26.4-6.1.1.jar",
    "bettercombat-neoforge-3.2.2+26.4.jar",
    "buzzier_bees-26.4-7.0.1.jar",
    "cataclysm_spellbooks-26.4-1.1.11.jar",
    "deep_aether-26.4-1.1.5.1.jar",
    "easy-villagers-neoforge-1.1.49+26.4.jar",
    "environmental-26.4-5.1.0.jar",
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar",
    "goety-3.2.3.jar",
    "guardvillagers-5.0.2-26.4.jar",
    "incantation-0.10.6+26.4-neoforge.jar",
    "irons_spellbooks-26.4-3.16.4.jar",
    "L_Enders_Cataclysm-26.4-3.33.jar",
    "lodestone-26.4-1.8.2.jar",
    "malum-26.4-1.8.2.jar",
    "mowziesmobs-26.4-1.8.2.jar",
    "naturalist-neoforge-26.4-2.0.7.jar",
    "neapolitan-26.4-6.1.0.jar",
    "occultism-26.4-neoforge-1.272.1.jar",
    "productivebees-26.4-13.13.0.jar",
    "Quark-26.4-4.1-490.jar",
    "simplemagnets-1.1.12.2-neoforge-mc26.4.jar",
    "TinkersConstruct-26.4-3.12.1-port.11.jar",
    "ToughAsNails-neoforge-26.4-21.11.0.13.jar",
    "twilightforest-26.4.0-4.12-universal.jar",
    "upgrade_aquatic-26.4-7.0.4.jar",
)

BATCH6_SET = set(BATCH6_JARS)
SIG_EXTS = (".sf", ".rsa", ".dsa", ".ec")

JAVA_ASM_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Batch6AsmPatcher {
    private static final String TC_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar";
    private static final String TC_FCM = "slimeknights/tconstruct/library/client/model/FluidContainerModel.class";
    private static final String TC_FCM_INTERNAL = "slimeknights/tconstruct/library/client/model/FluidContainerModel";

    private static final String ISS_JAR = "irons_spellbooks-26.4-3.16.4.jar";
    private static final String ISS_LECTERN = "io/redspace/ironsspellbooks/mixin/LecternBlockEntityMixin.class";
    private static final String ISS_LECTERN_UPDATE = "io/redspace/ironsspellbooks/mixin/LecternBlockEntityUpdateMixin.class";
    private static final String ISS_PLUGIN = "io/redspace/ironsspellbooks/mixin/MixinPlugin.class";
    private static final String ISS_CLIENT_SETUP = "io/redspace/ironsspellbooks/setup/ClientSetup.class";

    private static final String QUARK_JAR = "Quark-26.4-4.1-490.jar";
    private static final Set<String> QUARK_COLOR_CLASSES = Set.of(
        "org/violetmoon/quark/content/building/block/CutVineBlock.class",
        "org/violetmoon/quark/content/building/block/HedgeBlock.class",
        "org/violetmoon/quark/content/building/block/LeafCarpetBlock.class",
        "org/violetmoon/quark/content/building/block/MyalitePillarBlock.class",
        "org/violetmoon/quark/content/building/block/VerticalSlabBlock.class",
        "org/violetmoon/quark/content/world/block/MyaliteBlock.class",
        "org/violetmoon/quark/content/world/block/MyaliteCrystalBlock.class"
    );

    private static final String AC_JAR = "alexscaves-2.0.4.jar";
    private static final String AC_SWAMP = "com/github/alexmodguy/alexscaves/mixin/SwampHutPieceMixin.class";

    private static final String CAT_JAR = "L_Enders_Cataclysm-26.4-3.33.jar";
    private static final String CAT_MOD_ITEMS = "com/github/L_Ender/cataclysm/init/ModItems.class";
    private static final String CAT_ATTR_UTILS = "com/github/L_Ender/cataclysm/util/AttributeUtils.class";

    private static final String CS_JAR = "cataclysm_spellbooks-26.4-1.1.11.jar";
    private static final String CS_CONFIG = "net/acetheeldritchking/cataclysm_spellbooks/util/CSConfig.class";
    private static final String CS_SERVER_EVENTS = "net/acetheeldritchking/cataclysm_spellbooks/events/ServerEvents.class";

    private static final Map<String, String> ABNORMALS_TAB_PREDICATE_CLASSES = Map.of(
        "neapolitan-26.4-6.1.0.jar", "com/teamabnormals/neapolitan/core/registry/NeapolitanBlocks.class",
        "atmospheric-26.4-7.1.1.jar", "com/teamabnormals/atmospheric/core/registry/AtmosphericItems.class",
        "buzzier_bees-26.4-7.0.1.jar", "com/teamabnormals/buzzier_bees/core/registry/BBBlocks.class",
        "environmental-26.4-5.1.0.jar", "com/teamabnormals/environmental/core/registry/EnvironmentalItems.class"
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Batch6AsmPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Paths.get(args[i]);
            if ("apply".equals(mode)) {
                applyJar(jar);
            } else if ("check".equals(mode)) {
                issues += checkJar(jar);
            } else {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }
        }
        if ("check".equals(mode) && issues > 0) {
            System.exit(1);
        }
    }

    private static void verifyClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
    }

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if (TC_JAR.equals(fname)) {
                ZipEntry e = zf.getEntry(TC_FCM);
                if (e == null) {
                    System.out.println("MISSING_CLASS: " + TC_FCM);
                    issues++;
                } else {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
                    boolean hasRawField = false;
                    boolean deserConstructsFluidStack = false;
                    for (FieldNode fn : cn.fields) {
                        if ("rawFluid".equals(fn.name)) hasRawField = true;
                    }
                    for (MethodNode mn : cn.methods) {
                        if ("deserialize".equals(mn.name)) {
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi
                                        && "net/neoforged/neoforge/fluids/FluidStack".equals(mi.owner)
                                        && "<init>".equals(mi.name)) {
                                    deserConstructsFluidStack = true;
                                }
                            }
                        }
                    }
                    if (!hasRawField || deserConstructsFluidStack) {
                        System.out.println("UNPATCHED_TC_FCM: hasRawField=" + hasRawField + " deserConstructsFluidStack=" + deserConstructsFluidStack);
                        issues++;
                    }
                }
            } else if (ISS_JAR.equals(fname)) {
                if (zf.getEntry(ISS_LECTERN_UPDATE) == null) {
                    System.out.println("MISSING_ISS_LECTERN_UPDATE: " + fname);
                    issues++;
                }
                ZipEntry le = zf.getEntry(ISS_LECTERN);
                if (le != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(le).readAllBytes()).accept(cn, ClassReader.SKIP_CODE);
                    for (MethodNode mn : cn.methods) {
                        if ("getUpdatePacket".equals(mn.name) || "getUpdateTag".equals(mn.name)) {
                            System.out.println("ISS_LECTERN_STILL_HAS: " + mn.name);
                            issues++;
                        }
                    }
                }
                ZipEntry pe = zf.getEntry(ISS_PLUGIN);
                if (pe != null) {
                    String s = new String(zf.getInputStream(pe).readAllBytes(), StandardCharsets.ISO_8859_1);
                    if (!s.contains("LecternBlockEntityUpdateMixin") || !s.contains("amendments")) {
                        System.out.println("UNPATCHED_ISS_PLUGIN: " + fname);
                        issues++;
                    }
                }
                ZipEntry ce = zf.getEntry(ISS_CLIENT_SETUP);
                if (ce != null) {
                    String s = new String(zf.getInputStream(ce).readAllBytes(), StandardCharsets.ISO_8859_1);
                    if (!s.contains("CATACOMBS_ZOMBIE") || !s.contains("MAGEHUNTER_VINDICATOR")) {
                        System.out.println("UNPATCHED_ISS_CLIENT_SETUP_RENDERERS: " + fname);
                        issues++;
                    }
                }
            } else if (QUARK_JAR.equals(fname)) {
                for (String cls : QUARK_COLOR_CLASSES) {
                    ZipEntry e = zf.getEntry(cls);
                    if (e != null) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
                        for (MethodNode mn : cn.methods) {
                            if ("getItemColorProviderName".equals(mn.name)) {
                                int nonMeta = 0;
                                boolean firstAconstNull = false;
                                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                    if (insn.getOpcode() >= 0) {
                                        if (nonMeta == 0 && insn.getOpcode() == Opcodes.ACONST_NULL) {
                                            firstAconstNull = true;
                                        }
                                        nonMeta++;
                                    }
                                }
                                if (!firstAconstNull || nonMeta != 2) {
                                    System.out.println("UNPATCHED_QUARK_COLOR: " + cls);
                                    issues++;
                                }
                            }
                        }
                    }
                }
            } else if (AC_JAR.equals(fname)) {
                ZipEntry e = zf.getEntry(AC_SWAMP);
                if (e != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, ClassReader.SKIP_CODE);
                    int ctors = 0;
                    for (MethodNode mn : cn.methods) {
                        if ("<init>".equals(mn.name)) ctors++;
                    }
                    if (ctors > 1) {
                        System.out.println("UNPATCHED_AC_SWAMP_CTORS: " + ctors);
                        issues++;
                    }
                }
            } else if (CAT_JAR.equals(fname)) {
                ZipEntry e = zf.getEntry(CAT_MOD_ITEMS);
                if (e != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
                    for (MethodNode mn : cn.methods) {
                        if ("modifyComponents".equals(mn.name)) {
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi && "isLoaded".equals(mi.name)) {
                                    System.out.println("UNPATCHED_CAT_MOD_ITEMS_CONFIG_GUARD");
                                    issues++;
                                }
                            }
                        }
                        if ("modifyComponents".equals(mn.name) || mn.name.startsWith("lambda$modifyComponents$")) {
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi
                                        && "net/minecraft/world/item/Item".equals(mi.owner)
                                        && "components".equals(mi.name)) {
                                    System.out.println("UNPATCHED_CAT_MOD_ITEMS_COMPONENTS: " + mn.name);
                                    issues++;
                                }
                            }
                        }
                    }
                }
                ZipEntry ae = zf.getEntry(CAT_ATTR_UTILS);
                if (ae != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(ae).readAllBytes()).accept(cn, 0);
                    for (MethodNode mn : cn.methods) {
                        if ("mergeAttributes".equals(mn.name)) {
                            boolean hasItemComp = false;
                            boolean hasBuilderBuild = false;
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi) {
                                    if ("net/minecraft/world/item/Item".equals(mi.owner) && "components".equals(mi.name)) {
                                        hasItemComp = true;
                                    }
                                    if ("net/minecraft/core/component/DataComponentMap$Builder".equals(mi.owner) && "build".equals(mi.name)) {
                                        hasBuilderBuild = true;
                                    }
                                }
                            }
                            if (hasItemComp || !hasBuilderBuild) {
                                System.out.println("UNPATCHED_CAT_ATTR_UTILS: hasItemComp=" + hasItemComp + " hasBuilderBuild=" + hasBuilderBuild);
                                issues++;
                            }
                        }
                    }
                }
            } else if (CS_JAR.equals(fname)) {
                ZipEntry e = zf.getEntry(CS_CONFIG);
                if (e != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
                    for (MethodNode mn : cn.methods) {
                        if ("<clinit>".equals(mn.name)) {
                            int firstBuild = -1, lastDefine = -1, idx = 0;
                            boolean hasPush = false;
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi && "net/neoforged/neoforge/common/ModConfigSpec$Builder".equals(mi.owner)) {
                                    if ("build".equals(mi.name) && firstBuild < 0) firstBuild = idx;
                                    if (mi.name.startsWith("define")) lastDefine = idx;
                                    if ("push".equals(mi.name)) hasPush = true;
                                }
                                idx++;
                            }
                            if (firstBuild < 0 || lastDefine > firstBuild || hasPush) {
                                System.out.println("UNPATCHED_CS_CONFIG_BUILD_ORDER: firstBuild=" + firstBuild + " lastDefine=" + lastDefine + " hasPush=" + hasPush);
                                issues++;
                            }
                        }
                    }
                }
                ZipEntry se = zf.getEntry(CS_SERVER_EVENTS);
                if (se != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(se).readAllBytes()).accept(cn, ClassReader.SKIP_CODE);
                    boolean hasSafeHelper = false;
                    for (MethodNode mn : cn.methods) {
                        if ("safeGetBossesResistances".equals(mn.name)) hasSafeHelper = true;
                    }
                    if (!hasSafeHelper) {
                        System.out.println("UNPATCHED_CS_SERVER_EVENTS_GUARD");
                        issues++;
                    }
                }
            } else if (ABNORMALS_TAB_PREDICATE_CLASSES.containsKey(fname)) {
                String cls = ABNORMALS_TAB_PREDICATE_CLASSES.get(fname);
                ZipEntry e = zf.getEntry(cls);
                if (e != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
                    for (MethodNode mn : cn.methods) {
                        if (mn.name.startsWith("lambda$ofID$") || mn.name.startsWith("lambda$modLoaded$")) {
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi
                                        && "net/minecraft/world/item/crafting/Ingredient".equals(mi.owner)
                                        && "of".equals(mi.name)) {
                                    System.out.println("UNPATCHED_ABNORMALS_TAB_PREDICATE: " + fname + " :: " + cls + " :: " + mn.name);
                                    issues++;
                                }
                            }
                        }
                    }
                }
            }
        }
        return issues;
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!TC_JAR.equals(fname) && !ISS_JAR.equals(fname)
                && !QUARK_JAR.equals(fname) && !AC_JAR.equals(fname)
                && !CAT_JAR.equals(fname) && !CS_JAR.equals(fname)
                && !ABNORMALS_TAB_PREDICATE_CLASSES.containsKey(fname)) {
            return;
        }
        boolean changed = false;
        Path tmp = jarPath.resolveSibling(fname + ".b6asm.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            boolean hasIssUpdate = zf.getEntry(ISS_LECTERN_UPDATE) != null;
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] bytes = zf.getInputStream(e).readAllBytes();

                if (TC_JAR.equals(fname) && TC_FCM.equals(name)) {
                    byte[] patched = patchTcFluidContainerModel(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (ISS_JAR.equals(fname) && ISS_LECTERN.equals(name)) {
                    byte[] patched = patchIssLecternMixin(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (ISS_JAR.equals(fname) && ISS_PLUGIN.equals(name)) {
                    byte[] patched = patchIssMixinPlugin(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (ISS_JAR.equals(fname) && ISS_CLIENT_SETUP.equals(name)) {
                    byte[] patched = patchIssClientSetup(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (QUARK_JAR.equals(fname) && QUARK_COLOR_CLASSES.contains(name)) {
                    byte[] patched = patchQuarkColorProvider(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (AC_JAR.equals(fname) && AC_SWAMP.equals(name)) {
                    byte[] patched = patchAcSwampHutMixin(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (CAT_JAR.equals(fname) && CAT_MOD_ITEMS.equals(name)) {
                    byte[] patched = patchCatModItems(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (CAT_JAR.equals(fname) && CAT_ATTR_UTILS.equals(name)) {
                    byte[] patched = patchCatAttributeUtils(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (CS_JAR.equals(fname) && CS_CONFIG.equals(name)) {
                    byte[] patched = patchCsConfig(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (CS_JAR.equals(fname) && CS_SERVER_EVENTS.equals(name)) {
                    byte[] patched = patchCsServerEvents(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                } else if (name.equals(ABNORMALS_TAB_PREDICATE_CLASSES.get(fname))) {
                    byte[] patched = patchAbnormalsTabPredicates(bytes);
                    if (!Arrays.equals(bytes, patched)) {
                        verifyClass(patched);
                        bytes = patched;
                        changed = true;
                        System.out.println("ASM patched " + fname + " :: " + name);
                    }
                }

                ZipEntry out = new ZipEntry(name);
                out.setMethod(e.getMethod());
                if (e.getTimeLocal() != null) out.setTimeLocal(e.getTimeLocal());
                if (e.getMethod() == ZipEntry.STORED) {
                    out.setSize(bytes.length);
                    out.setCompressedSize(bytes.length);
                    CRC32 crc = new CRC32();
                    crc.update(bytes);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                zos.write(bytes);
                zos.closeEntry();
            }

            if (ISS_JAR.equals(fname) && !hasIssUpdate) {
                byte[] gen = buildIssLecternUpdateMixin();
                verifyClass(gen);
                ZipEntry out = new ZipEntry(ISS_LECTERN_UPDATE);
                zos.putNextEntry(out);
                zos.write(gen);
                zos.closeEntry();
                changed = true;
                System.out.println("ASM added " + fname + " :: " + ISS_LECTERN_UPDATE);
            }
        }
        if (changed) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } else {
            Files.deleteIfExists(tmp);
        }
    }

    private static byte[] patchTcFluidContainerModel(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean hasRawField = false;
        for (FieldNode fn : cn.fields) {
            if ("rawFluid".equals(fn.name)) hasRawField = true;
        }
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("isFluidEmpty".equals(mn.name)) hasHelper = true;
        }
        if (hasRawField && hasHelper) {
            boolean stillConstructs = false;
            for (MethodNode mn : cn.methods) {
                if ("deserialize".equals(mn.name)) {
                    for (AbstractInsnNode insn : mn.instructions.toArray()) {
                        if (insn instanceof MethodInsnNode mi
                                && "net/neoforged/neoforge/fluids/FluidStack".equals(mi.owner)
                                && "<init>".equals(mi.name)) {
                            stillConstructs = true;
                        }
                    }
                }
            }
            if (!stillConstructs) return bytes;
        }

        if (!hasRawField) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "rawFluid", "Lnet/minecraft/world/level/material/Fluid;", null, null));
        }

        if (!hasHelper) {
            MethodNode isEmpty = new MethodNode(Opcodes.ACC_PRIVATE, "isFluidEmpty", "()Z", null, null);
            LabelNode notEmpty = new LabelNode();
            LabelNode done = new LabelNode();
            isEmpty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            isEmpty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TC_FCM_INTERNAL, "rawFluid", "Lnet/minecraft/world/level/material/Fluid;"));
            isEmpty.instructions.add(new InsnNode(Opcodes.DUP));
            LabelNode checkEmpty = new LabelNode();
            isEmpty.instructions.add(new JumpInsnNode(Opcodes.IFNULL, checkEmpty));
            isEmpty.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids", "EMPTY", "Lnet/minecraft/world/level/material/Fluid;"));
            isEmpty.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notEmpty));
            LabelNode checkStack = new LabelNode();
            isEmpty.instructions.add(new JumpInsnNode(Opcodes.GOTO, checkStack));
            isEmpty.instructions.add(checkEmpty);
            isEmpty.instructions.add(new InsnNode(Opcodes.POP));
            isEmpty.instructions.add(checkStack);
            isEmpty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            isEmpty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TC_FCM_INTERNAL, "fluid", "Lnet/neoforged/neoforge/fluids/FluidStack;"));
            isEmpty.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack", "isEmpty", "()Z", false));
            isEmpty.instructions.add(new JumpInsnNode(Opcodes.GOTO, done));
            isEmpty.instructions.add(notEmpty);
            isEmpty.instructions.add(new InsnNode(Opcodes.ICONST_0));
            isEmpty.instructions.add(done);
            isEmpty.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(isEmpty);

            MethodNode resolve = new MethodNode(Opcodes.ACC_PRIVATE, "resolveRawFluid", "()Lnet/minecraft/world/level/material/Fluid;", null, null);
            LabelNode useStack = new LabelNode();
            resolve.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            resolve.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TC_FCM_INTERNAL, "rawFluid", "Lnet/minecraft/world/level/material/Fluid;"));
            resolve.instructions.add(new InsnNode(Opcodes.DUP));
            resolve.instructions.add(new JumpInsnNode(Opcodes.IFNULL, useStack));
            resolve.instructions.add(new InsnNode(Opcodes.DUP));
            resolve.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids", "EMPTY", "Lnet/minecraft/world/level/material/Fluid;"));
            resolve.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, useStack));
            resolve.instructions.add(new InsnNode(Opcodes.ARETURN));
            resolve.instructions.add(useStack);
            resolve.instructions.add(new InsnNode(Opcodes.POP));
            resolve.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            resolve.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, TC_FCM_INTERNAL, "fluid", "Lnet/neoforged/neoforge/fluids/FluidStack;"));
            resolve.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack", "getFluid", "()Lnet/minecraft/world/level/material/Fluid;", false));
            resolve.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(resolve);
        }

        for (MethodNode mn : cn.methods) {
            if ("deserialize".equals(mn.name)) {
                int rawVar = mn.maxLocals;
                mn.maxLocals++;
                InsnList init = new InsnList();
                init.add(new InsnNode(Opcodes.ACONST_NULL));
                init.add(new VarInsnNode(Opcodes.ASTORE, rawVar));
                mn.instructions.insert(init);

                AbstractInsnNode[] insns = mn.instructions.toArray();
                AbstractInsnNode newFsNode = null;
                AbstractInsnNode flipGasLdc = null;
                AbstractInsnNode areturnNode = null;
                for (AbstractInsnNode insn : insns) {
                    if (newFsNode == null && insn instanceof TypeInsnNode ti
                            && insn.getOpcode() == Opcodes.NEW
                            && "net/neoforged/neoforge/fluids/FluidStack".equals(ti.desc)) {
                        newFsNode = insn;
                    }
                    if (flipGasLdc == null && insn instanceof LdcInsnNode li && "flip_gas".equals(li.cst)) {
                        // walk back to ALOAD 0 before LDC "flip_gas"
                        AbstractInsnNode prev = insn.getPrevious();
                        while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                        flipGasLdc = prev;
                    }
                    if (insn.getOpcode() == Opcodes.ARETURN) {
                        areturnNode = insn;
                    }
                }
                if (newFsNode != null && flipGasLdc != null && areturnNode != null) {
                    // Find fluid local variable loaded right after NEW FluidStack; DUP
                    int fluidLocal = 5;
                    AbstractInsnNode scan = newFsNode.getNext();
                    while (scan != null && scan != flipGasLdc) {
                        if (scan instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                            fluidLocal = vi.var;
                            break;
                        }
                        scan = scan.getNext();
                    }
                    // Replace from newFsNode up to (before) flipGasLdc with: ALOAD fluidLocal; ASTORE rawVar
                    List<AbstractInsnNode> toRemove = new ArrayList<>();
                    AbstractInsnNode cur = newFsNode;
                    while (cur != null && cur != flipGasLdc) {
                        // Keep FrameNodes/LabelNodes untouched by only deleting instructions, or replace via jump!
                        if (cur.getOpcode() >= 0) {
                            toRemove.add(cur);
                        }
                        cur = cur.getNext();
                    }
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, fluidLocal));
                    rep.add(new VarInsnNode(Opcodes.ASTORE, rawVar));
                    mn.instructions.insertBefore(newFsNode, rep);
                    for (AbstractInsnNode r : toRemove) {
                        mn.instructions.remove(r);
                    }
                    InsnList setField = new InsnList();
                    setField.add(new InsnNode(Opcodes.DUP));
                    setField.add(new VarInsnNode(Opcodes.ALOAD, rawVar));
                    setField.add(new FieldInsnNode(Opcodes.PUTFIELD, TC_FCM_INTERNAL, "rawFluid", "Lnet/minecraft/world/level/material/Fluid;"));
                    mn.instructions.insertBefore(areturnNode, setField);
                }
            } else if ("bake".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETFIELD
                            && TC_FCM_INTERNAL.equals(fi.owner)
                            && "fluid".equals(fi.name)) {
                        AbstractInsnNode next = fi.getNext();
                        while (next != null && next.getOpcode() < 0) next = next.getNext();
                        if (next instanceof MethodInsnNode mi && "net/neoforged/neoforge/fluids/FluidStack".equals(mi.owner)) {
                            if ("isEmpty".equals(mi.name)) {
                                mn.instructions.remove(fi);
                                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TC_FCM_INTERNAL, "isFluidEmpty", "()Z", false));
                            } else if ("getFluid".equals(mi.name)) {
                                mn.instructions.remove(fi);
                                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TC_FCM_INTERNAL, "resolveRawFluid", "()Lnet/minecraft/world/level/material/Fluid;", false));
                            }
                        }
                    }
                }
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchIssLecternMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean removed = cn.methods.removeIf(mn -> "getUpdatePacket".equals(mn.name) || "getUpdateTag".equals(mn.name));
        if (!removed) return bytes;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] buildIssLecternUpdateMixin() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER | Opcodes.ACC_ABSTRACT,
            "io/redspace/ironsspellbooks/mixin/LecternBlockEntityUpdateMixin", null,
            "net/minecraft/world/level/block/entity/BlockEntity", null);

        AnnotationVisitor av = cw.visitAnnotation("Lorg/spongepowered/asm/mixin/Mixin;", false);
        AnnotationVisitor arr = av.visitArray("value");
        arr.visit(null, Type.getObjectType("net/minecraft/world/level/block/entity/LecternBlockEntity"));
        arr.visitEnd();
        av.visitEnd();

        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>",
            "(Lnet/minecraft/world/level/block/entity/BlockEntityType;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V",
            null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/entity/BlockEntity", "<init>",
            "(Lnet/minecraft/world/level/block/entity/BlockEntityType;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(4, 4);
        mv.visitEnd();

        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "getUpdatePacket",
            "()Lnet/minecraft/network/protocol/Packet;",
            "()Lnet/minecraft/network/protocol/Packet<Lnet/minecraft/network/protocol/game/ClientGamePacketListener;>;", null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket",
            "create", "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Lnet/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket;", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(1, 1);
        mv.visitEnd();

        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "getUpdateTag",
            "(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "io/redspace/ironsspellbooks/mixin/LecternBlockEntityUpdateMixin",
            "saveWithoutMetadata", "(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(2, 2);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] patchIssMixinPlugin(byte[] bytes) {
        if (new String(bytes, StandardCharsets.ISO_8859_1).contains("LecternBlockEntityUpdateMixin")) {
            return bytes;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("shouldApplyMixin".equals(mn.name)) {
                InsnList pre = new InsnList();
                LabelNode cont = new LabelNode();
                LabelNode retZero = new LabelNode();
                LabelNode retOne = new LabelNode();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                pre.add(new LdcInsnNode("LecternBlockEntityUpdateMixin"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/FMLLoader", "getCurrent", "()Lnet/neoforged/fml/loading/FMLLoader;", false));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/loading/FMLLoader", "getLoadingModList", "()Lnet/neoforged/fml/loading/LoadingModList;", false));
                pre.add(new LdcInsnNode("amendments"));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/loading/LoadingModList", "getModFileById", "(Ljava/lang/String;)Lnet/neoforged/fml/loading/moddiscovery/ModFileInfo;", false));
                pre.add(new JumpInsnNode(Opcodes.IFNULL, retOne));
                pre.add(retZero);
                pre.add(new InsnNode(Opcodes.ICONST_0));
                pre.add(new InsnNode(Opcodes.IRETURN));
                pre.add(retOne);
                pre.add(new InsnNode(Opcodes.ICONST_1));
                pre.add(new InsnNode(Opcodes.IRETURN));
                pre.add(cont);
                mn.instructions.insert(pre);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchIssClientSetup(byte[] bytes) {
        if (new String(bytes, StandardCharsets.ISO_8859_1).contains("CATACOMBS_ZOMBIE")) {
            return bytes;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) return bytes;

        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn : clinit.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                ret = insn;
            }
        }
        if (ret == null) return bytes;

        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Type erpMethodType = Type.getMethodType("(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)Lnet/minecraft/client/renderer/entity/EntityRenderer;");

        InsnList add = new InsnList();
        // CATACOMBS_ZOMBIE -> ZombieRenderer::new
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "io/redspace/ironsspellbooks/setup/ClientSetup", "ENTITY_RENDERERS", "Lnet/neoforged/neoforge/client/registries/DependentDeferredRegister$EntityRenderers;"));
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "io/redspace/ironsspellbooks/registries/EntityRegistry", "CATACOMBS_ZOMBIE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        add.add(new InvokeDynamicInsnNode(
            "create",
            "()Lnet/minecraft/client/renderer/entity/EntityRendererProvider;",
            bsm,
            erpMethodType,
            new Handle(Opcodes.H_NEWINVOKESPECIAL, "net/minecraft/client/renderer/entity/ZombieRenderer", "<init>", "(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)V", false),
            erpMethodType
        ));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister$EntityRenderers",
            "registerRenderer",
            "(Lnet/neoforged/neoforge/registries/DeferredHolder;Lnet/minecraft/client/renderer/entity/EntityRendererProvider;)Lnet/neoforged/neoforge/registries/DeferredHolder;",
            false));
        add.add(new InsnNode(Opcodes.POP));

        // MAGEHUNTER_VINDICATOR -> VindicatorRenderer::new
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "io/redspace/ironsspellbooks/setup/ClientSetup", "ENTITY_RENDERERS", "Lnet/neoforged/neoforge/client/registries/DependentDeferredRegister$EntityRenderers;"));
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "io/redspace/ironsspellbooks/registries/EntityRegistry", "MAGEHUNTER_VINDICATOR", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        add.add(new InvokeDynamicInsnNode(
            "create",
            "()Lnet/minecraft/client/renderer/entity/EntityRendererProvider;",
            bsm,
            erpMethodType,
            new Handle(Opcodes.H_NEWINVOKESPECIAL, "net/minecraft/client/renderer/entity/VindicatorRenderer", "<init>", "(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)V", false),
            erpMethodType
        ));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister$EntityRenderers",
            "registerRenderer",
            "(Lnet/neoforged/neoforge/registries/DeferredHolder;Lnet/minecraft/client/renderer/entity/EntityRendererProvider;)Lnet/neoforged/neoforge/registries/DeferredHolder;",
            false));
        add.add(new InsnNode(Opcodes.POP));

        clinit.instructions.insertBefore(ret, add);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchQuarkColorProvider(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("getItemColorProviderName".equals(mn.name) && "()Ljava/lang/String;".equals(mn.desc)) {
                int nonMeta = 0;
                boolean firstNull = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn.getOpcode() >= 0) {
                        if (nonMeta == 0 && insn.getOpcode() == Opcodes.ACONST_NULL) firstNull = true;
                        nonMeta++;
                    }
                }
                if (firstNull && nonMeta == 2) continue;
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                mn.maxStack = 1;
                mn.maxLocals = 1;
                modified = true;
            }
        }
        if (!modified) return bytes;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchAcSwampHutMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        int ctors = 0;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) ctors++;
        }
        if (ctors <= 1) return bytes;
        boolean removed = cn.methods.removeIf(mn ->
            "<init>".equals(mn.name)
            && "(Lnet/minecraft/world/level/levelgen/structure/pieces/StructurePieceType;Lnet/minecraft/nbt/CompoundTag;)V".equals(mn.desc));
        if (!removed) return bytes;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchCatModItems(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("modifyComponents".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/neoforged/neoforge/common/ModConfigSpec".equals(mi.owner)
                            && "isLoaded".equals(mi.name)) {
                        InsnList rep = new InsnList();
                        rep.add(new InsnNode(Opcodes.POP));
                        rep.add(new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.insertBefore(mi, rep);
                        mn.instructions.remove(mi);
                        modified = true;
                    }
                }
            } else if (mn.name.startsWith("lambda$modifyComponents$")
                    && mn.desc.startsWith("(Lnet/minecraft/core/component/DataComponentMap$Builder;Lnet/minecraft/core/HolderLookup$Provider;")) {
                boolean readsShield = false;
                boolean readsItemComponents = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof FieldInsnNode fi
                            && "net/minecraft/world/item/Items".equals(fi.owner)
                            && "SHIELD".equals(fi.name)) {
                        readsShield = true;
                    } else if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/world/item/Item".equals(mi.owner)
                            && "components".equals(mi.name)) {
                        readsItemComponents = true;
                    }
                }
                if (readsShield && readsItemComponents) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/core/component/DataComponents", "BLOCKS_ATTACKS",
                        "Lnet/minecraft/core/component/DataComponentType;"));
                    rep.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/component/BlocksAttacks"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new LdcInsnNode(0.25f));
                    rep.add(new InsnNode(Opcodes.FCONST_1));
                    rep.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/component/BlocksAttacks$DamageReduction"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new LdcInsnNode(90.0f));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                    rep.add(new InsnNode(Opcodes.FCONST_0));
                    rep.add(new InsnNode(Opcodes.FCONST_1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                        "net/minecraft/world/item/component/BlocksAttacks$DamageReduction", "<init>",
                        "(FLjava/util/Optional;FF)V", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
                    rep.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/component/BlocksAttacks$ItemDamageFunction"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new LdcInsnNode(3.0f));
                    rep.add(new InsnNode(Opcodes.FCONST_1));
                    rep.add(new InsnNode(Opcodes.FCONST_1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                        "net/minecraft/world/item/component/BlocksAttacks$ItemDamageFunction", "<init>",
                        "(FFF)V", false));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/tags/DamageTypeTags", "BYPASSES_SHIELD",
                        "Lnet/minecraft/tags/TagKey;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/minecraft/core/HolderLookup$Provider", "getOrThrow",
                        "(Lnet/minecraft/tags/TagKey;)Lnet/minecraft/core/HolderSet$Named;", true));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/sounds/SoundEvents", "SHIELD_BLOCK",
                        "Lnet/minecraft/core/Holder;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/sounds/SoundEvents", "SHIELD_BREAK",
                        "Lnet/minecraft/core/Holder;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                        "net/minecraft/world/item/component/BlocksAttacks", "<init>",
                        "(FFLjava/util/List;Lnet/minecraft/world/item/component/BlocksAttacks$ItemDamageFunction;Ljava/util/Optional;Ljava/util/Optional;Ljava/util/Optional;)V",
                        false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/core/component/DataComponentMap$Builder", "set",
                        "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Lnet/minecraft/core/component/DataComponentMap$Builder;",
                        false));
                    rep.add(new InsnNode(Opcodes.POP));
                    rep.add(new InsnNode(Opcodes.RETURN));
                    mn.instructions.clear();
                    if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                    if (mn.localVariables != null) mn.localVariables.clear();
                    mn.instructions.add(rep);
                    modified = true;
                }
            }
        }
        if (!modified) return bytes;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchCatAttributeUtils(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean modified = false;
        for (MethodNode mn : cn.methods) {
            if ("mergeAttributes".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/world/item/Item".equals(mi.owner)
                            && "components".equals(mi.name)
                            && "()Lnet/minecraft/core/component/DataComponentMap;".equals(mi.desc)) {
                        AbstractInsnNode prev = mi.getPrevious();
                        while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                            vi.var = 0;
                            mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL,
                                "net/minecraft/core/component/DataComponentMap$Builder",
                                "build",
                                "()Lnet/minecraft/core/component/DataComponentMap;",
                                false));
                            modified = true;
                        }
                    }
                }
            }
        }
        if (!modified) return bytes;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchCsConfig(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean modified = false;
        String csOwner = "net/acetheeldritchking/cataclysm_spellbooks/util/CSConfig";
        String builderOwner = "net/neoforged/neoforge/common/ModConfigSpec$Builder";
        String builderDesc = "Lnet/neoforged/neoforge/common/ModConfigSpec$Builder;";
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                int firstBuild = -1, lastDefine = -1, idx = 0;
                boolean hasPush = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi && builderOwner.equals(mi.owner)) {
                        if ("build".equals(mi.name) && firstBuild < 0) firstBuild = idx;
                        if (mi.name.startsWith("define")) lastDefine = idx;
                        if ("push".equals(mi.name)) hasPush = true;
                    }
                    idx++;
                }
                if (firstBuild < 0 || lastDefine > firstBuild || hasPush) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, builderOwner));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, builderOwner, "<init>", "()V", false));
                    rep.add(new FieldInsnNode(Opcodes.PUTSTATIC, csOwner, "BUILDER", builderDesc));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, csOwner, "BUILDER", builderDesc));
                    rep.add(new LdcInsnNode("Makes Cataclysm bosses weak/resistant to certain schools"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builderOwner, "comment", "(Ljava/lang/String;)" + builderDesc, false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builderOwner, "worldRestart", "()" + builderDesc, false));
                    rep.add(new LdcInsnNode("Add resistances to bosses"));
                    rep.add(new InsnNode(Opcodes.ICONST_1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builderOwner, "define", "(Ljava/lang/String;Z)Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;", false));
                    rep.add(new FieldInsnNode(Opcodes.PUTSTATIC, csOwner, "BOSSES_RESISTANCES", "Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;"));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, csOwner, "BUILDER", builderDesc));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builderOwner, "build", "()Lnet/neoforged/neoforge/common/ModConfigSpec;", false));
                    rep.add(new FieldInsnNode(Opcodes.PUTSTATIC, csOwner, "BUILDING", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
                    rep.add(new InsnNode(Opcodes.RETURN));
                    mn.instructions.clear();
                    if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                    if (mn.localVariables != null) mn.localVariables.clear();
                    mn.instructions.add(rep);
                    modified = true;
                }
            }
        }
        if (!modified) return bytes;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchCsServerEvents(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("safeGetBossesResistances".equals(mn.name)) {
                return bytes;
            }
        }
        boolean modified = false;
        String seOwner = "net/acetheeldritchking/cataclysm_spellbooks/events/ServerEvents";
        for (MethodNode mn : cn.methods) {
            if ("handleResistanceAttributeSpawn".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue".equals(mi.owner)
                            && "get".equals(mi.name)
                            && "()Ljava/lang/Object;".equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, seOwner, "safeGetBossesResistances",
                            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                        modified = true;
                    }
                }
            }
        }
        if (!modified) return bytes;

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "safeGetBossesResistances",
            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;",
            null,
            null
        );
        LabelNode notLoaded = new LabelNode();
        helper.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC, "net/acetheeldritchking/cataclysm_spellbooks/util/CSConfig",
            "BUILDING", "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
        helper.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec",
            "isLoaded", "()Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notLoaded));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
            "get", "()Ljava/lang/Object;", false));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(notLoaded);
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
            "getDefault", "()Ljava/lang/Object;", false));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchAbnormalsTabPredicates(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean modified = false;
        boolean hasSafeHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("safeMatchesItemLike".equals(mn.name)) {
                hasSafeHelper = true;
            }
        }
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$ofID$") || mn.name.startsWith("lambda$modLoaded$")) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/world/item/crafting/Ingredient".equals(mi.owner)
                            && "of".equals(mi.name)
                            && "(Lnet/minecraft/world/level/ItemLike;)Lnet/minecraft/world/item/crafting/Ingredient;".equals(mi.desc)) {
                        AbstractInsnNode n1 = mi.getNext();
                        while (n1 != null && n1.getOpcode() < 0) n1 = n1.getNext();
                        AbstractInsnNode n2 = (n1 != null) ? n1.getNext() : null;
                        while (n2 != null && n2.getOpcode() < 0) n2 = n2.getNext();
                        if (n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                                && n2 instanceof MethodInsnNode testMi
                                && "net/minecraft/world/item/crafting/Ingredient".equals(testMi.owner)
                                && "test".equals(testMi.name)
                                && "(Lnet/minecraft/world/item/ItemStack;)Z".equals(testMi.desc)) {
                            mn.instructions.remove(mi);
                            mn.instructions.set(testMi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "safeMatchesItemLike",
                                "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z", false));
                            modified = true;
                        }
                    }
                }
            }
        }
        if (!modified) return bytes;
        if (!hasSafeHelper) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "safeMatchesItemLike",
                "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z",
                null,
                null
            );
            LabelNode fail = new LabelNode();
            LabelNode hasItem = new LabelNode();
            LabelNode notAir = new LabelNode();
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, fail));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, fail));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, fail));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ItemLike", "asItem",
                "()Lnet/minecraft/world/item/Item;", true));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasItem));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(new JumpInsnNode(Opcodes.GOTO, fail));
            helper.instructions.add(hasItem);
            helper.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"net/minecraft/world/item/Item"}));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "AIR", "Lnet/minecraft/world/item/Item;"));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notAir));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(new JumpInsnNode(Opcodes.GOTO, fail));
            helper.instructions.add(notAir);
            helper.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"net/minecraft/world/item/Item"}));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem",
                "()Lnet/minecraft/world/item/Item;", false));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, fail));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
            helper.instructions.add(new InsnNode(Opcodes.IRETURN));
            helper.instructions.add(fail);
            helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
            helper.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_asm_jars(asm_dir: str | None, hint_path: Path | None = None) -> list[str]:
    candidates = []
    if asm_dir:
        candidates.append(Path(asm_dir))
    if hint_path is not None:
        # e.g. mods_dir -> _client/libraries/org/ow2/asm
        base = hint_path if hint_path.is_dir() else hint_path.parent
        candidates.append(base.parent.parent / "libraries" / "org" / "ow2" / "asm")
        candidates.append(base.parent / "libraries" / "org" / "ow2" / "asm")
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for root in candidates:
        if root.is_dir():
            jars = sorted(str(p) for p in root.rglob("*.jar"))
            if jars:
                return jars
    return []


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir, jars[0] if jars else None)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir.", file=sys.stderr)
        return 2
    cp = os.pathsep.join(asm_jars)
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    with tempfile.TemporaryDirectory(prefix="b6asm_") as tmp:
        src = Path(tmp) / "Batch6AsmPatcher.java"
        src.write_text(JAVA_ASM_SOURCE, encoding="utf-8")
        res = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java, "-cp", run_cp, "Batch6AsmPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


BLUEPRINT_MODIFIER_JARS = {
    "atmospheric-26.4-7.1.1.jar",
    "autumnity-26.4-6.1.1.jar",
    "buzzier_bees-26.4-7.0.1.jar",
    "environmental-26.4-5.1.0.jar",
    "neapolitan-26.4-6.1.0.jar",
    "upgrade_aquatic-26.4-7.0.4.jar",
}


def migrate_blueprint_advancement_modifier(obj: dict, names: set[str]) -> bool:
    """Upgrade Blueprint 1.20/1.21 advancement criteria modifiers to MC 26.4 Criterion.CODEC."""
    mods = obj.get("modifiers")
    if not isinstance(mods, list):
        return False
    changed = False
    for mod in mods:
        if not isinstance(mod, dict) or mod.get("type") != "criteria":
            continue
        cfg = mod.get("config")
        if not isinstance(cfg, dict):
            continue
        crit = cfg.get("criteria")
        if not isinstance(crit, dict):
            continue
        for cval in crit.values():
            if not isinstance(cval, dict):
                continue
            conds = cval.get("conditions")
            if not isinstance(conds, dict):
                continue
            if "loot_table" in conds and "loot_tables" not in conds:
                conds["loot_tables"] = conds.pop("loot_table")
                changed = True
            if "recipe_id" in conds and "recipes" not in conds:
                rid = conds.pop("recipe_id")
                if isinstance(rid, str) and ":" in rid:
                    rns, rpath = rid.split(":", 1)
                    trim_recipe = f"data/{rns}/recipe/{rpath}_smithing_trim.json"
                    if trim_recipe in names and not rid.endswith("_smithing_trim"):
                        rid = f"{rid}_smithing_trim"
                conds["recipes"] = rid
                changed = True
            for ck in list(conds.keys()):
                cv = conds[ck]
                if isinstance(cv, list) and len(cv) == 1 and isinstance(cv[0], dict):
                    cond_obj = dict(cv[0])
                    if "condition" in cond_obj and "type" not in cond_obj:
                        ctype = cond_obj.pop("condition")
                        cond_obj["type"] = "minecraft:match_block" if ctype == "minecraft:block_state_property" else ctype
                    if cond_obj.get("type") == "minecraft:match_block" and "block" in cond_obj and "blocks" not in cond_obj:
                        cond_obj["blocks"] = cond_obj.pop("block")
                    pred = cond_obj.get("predicate")
                    if cond_obj.get("type") == "minecraft:entity_properties" and isinstance(pred, dict):
                        new_pred = {}
                        for pk, pv in pred.items():
                            if pk == "type":
                                new_pred["minecraft:entity_type"] = pv
                            elif pk == "location":
                                new_pred["minecraft:location"] = pv
                            elif pk == "type_specific" and isinstance(pv, dict) and pv.get("type") == "minecraft:wolf" and "variant" in pv:
                                new_pred["minecraft:components"] = {"minecraft:wolf/variant": pv["variant"]}
                            else:
                                new_pred[pk] = pv
                        cond_obj["predicate"] = new_pred
                    conds[ck] = cond_obj
                    changed = True
    return changed


def _pb_to_26_4_ingredient(node: object) -> object:
    if isinstance(node, dict):
        if set(node.keys()) == {"item"}:
            return node["item"]
        if set(node.keys()) == {"tag"}:
            return f"#{node['tag']}"
    return node


def _pb_to_26_4_sized_ingredient(node: object) -> object:
    if isinstance(node, dict):
        if "ingredient" in node:
            node["ingredient"] = _pb_to_26_4_ingredient(node["ingredient"])
            return node
        if "id" in node and "count" in node and set(node.keys()) <= {"id", "count"}:
            return {"count": node["count"], "ingredient": node["id"]}
        cnt = node.get("count", 1)
        inner = {k: v for k, v in node.items() if k != "count"}
        return {"count": cnt if isinstance(cnt, int) and cnt > 0 else 1, "ingredient": _pb_to_26_4_ingredient(inner)}
    return node


def migrate_productivebees_recipe(entry_name: str, obj: dict) -> bool:
    """Upgrade ProductiveBees 1.21.1 compat & block_conversion recipes to MC/NeoForge 26.4."""
    rtype = obj.get("type")
    changed = False

    if rtype == "productivebees:block_conversion":
        for k in ("from", "to", "from_display", "to_display"):
            val = obj.get(k)
            if isinstance(val, dict) and "Name" in val:
                if "Properties" in val and isinstance(val["Properties"], dict):
                    obj[k] = {"id": val["Name"], "properties": val["Properties"]}
                else:
                    obj[k] = val["Name"]
                changed = True

    elif rtype == "productivebees:item_conversion":
        ings = obj.get("ingredients")
        if isinstance(ings, list) and len(ings) == 1:
            obj["ingredients"] = _pb_to_26_4_ingredient(ings[0])
            changed = True
        elif isinstance(ings, dict):
            nval = _pb_to_26_4_ingredient(ings)
            if nval != ings:
                obj["ingredients"] = nval
                changed = True

    elif rtype == "productivebees:centrifuge":
        for out in obj.get("outputs", []):
            if isinstance(out, dict):
                if out.get("item") == "enderio:copper_alloy_nugget":
                    out["item"] = "minecraft:copper_nugget"
                    changed = True
                elif out.get("item") == "oritech:uranium_crystal":
                    out["item"] = "oritech:uranite_crystal"
                    changed = True

    elif rtype in ("ae2:transform", "powah:energizing"):
        ings = obj.get("ingredients")
        if isinstance(ings, list):
            new_ings = [_pb_to_26_4_ingredient(x) for x in ings]
            if new_ings != ings:
                obj["ingredients"] = new_ings
                changed = True

    elif rtype == "ars_nouveau:enchanting_apparatus":
        peds = obj.get("pedestalItems")
        if isinstance(peds, list):
            new_peds = [_pb_to_26_4_ingredient(x) for x in peds]
            if new_peds != peds:
                obj["pedestalItems"] = new_peds
                changed = True
        reag = obj.get("reagent")
        if isinstance(reag, dict):
            n_reag = _pb_to_26_4_ingredient(reag)
            if n_reag != reag:
                obj["reagent"] = n_reag
                changed = True

    elif rtype == "draconicevolution:fusion_crafting":
        cat = obj.get("catalyst")
        if isinstance(cat, dict):
            n_cat = _pb_to_26_4_ingredient(cat)
            if n_cat != cat:
                obj["catalyst"] = n_cat
                changed = True
        for ing in obj.get("ingredients", []):
            if isinstance(ing, dict) and "ingredient" in ing:
                n_sub = _pb_to_26_4_ingredient(ing["ingredient"])
                if n_sub != ing["ingredient"]:
                    ing["ingredient"] = n_sub
                    changed = True

    elif rtype == "mysticalagriculture:infusion":
        inp = obj.get("input")
        if isinstance(inp, dict):
            n_inp = _pb_to_26_4_ingredient(inp)
            if n_inp != inp:
                obj["input"] = n_inp
                changed = True
        ings = obj.get("ingredients")
        if isinstance(ings, list):
            new_ings = [_pb_to_26_4_ingredient(x) for x in ings]
            if new_ings != ings:
                obj["ingredients"] = new_ings
                changed = True

    elif rtype == "mysticalagriculture:awakening":
        ess = obj.get("essences")
        if isinstance(ess, list):
            new_ess = [_pb_to_26_4_sized_ingredient(dict(x)) if isinstance(x, dict) else x for x in ess]
            if new_ess != ess:
                obj["essences"] = new_ess
                changed = True
        inp = obj.get("input")
        if isinstance(inp, dict):
            n_inp = _pb_to_26_4_ingredient(inp)
            if n_inp != inp:
                obj["input"] = n_inp
                changed = True
        ings = obj.get("ingredients")
        if isinstance(ings, list):
            new_ings = [_pb_to_26_4_ingredient(x) for x in ings]
            if new_ings != ings:
                obj["ingredients"] = new_ings
                changed = True

    elif rtype in ("enderio:alloy_smelting", "pneumaticcraft:pressure_chamber"):
        inps = obj.get("inputs")
        if isinstance(inps, list):
            new_inps = [_pb_to_26_4_sized_ingredient(dict(x)) if isinstance(x, dict) else x for x in inps]
            if new_inps != inps:
                obj["inputs"] = new_inps
                changed = True

    elif rtype == "mekanism:oxidizing":
        inp = obj.get("input")
        if isinstance(inp, dict) and "ingredient" not in inp:
            obj["input"] = _pb_to_26_4_sized_ingredient(dict(inp))
            changed = True

    elif rtype == "bigreactors:reprocessor":
        fl = obj.get("fluid")
        if isinstance(fl, dict) and "id" in fl and "ingredient" not in fl:
            fl["ingredient"] = fl.pop("id")
            changed = True

    elif rtype == "occultism:spirit_fire":
        ing = obj.get("ingredient")
        if isinstance(ing, list) and len(ing) == 1:
            obj["ingredient"] = _pb_to_26_4_ingredient(ing[0])
            changed = True

    elif rtype in ("oritech:atomic_forge", "oritech:foundry", "oritech:grinder"):
        if rtype == "oritech:grinder":
            obj["type"] = "oritech:pulverizer"
            changed = True
        if "ingredients" in obj and "itemInputs" not in obj:
            ings = obj.pop("ingredients")
            obj["itemInputs"] = [_pb_to_26_4_ingredient(x) for x in ings] if isinstance(ings, list) else ings
            changed = True
        if "results" in obj and "itemResults" not in obj:
            obj["itemResults"] = obj.pop("results")
            changed = True
        fi = obj.get("fluidInput")
        if isinstance(fi, dict) and fi.get("amount", 0) <= 0:
            del obj["fluidInput"]
            changed = True
        fo = obj.get("fluidOutputs")
        if fo == []:
            del obj["fluidOutputs"]
            changed = True

    return changed


def format_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def clamp_uv_list(uv: list) -> bool:
    changed = False
    for i, val in enumerate(uv):
        if isinstance(val, (int, float)):
            if val > 16:
                uv[i] = 16
                changed = True
            elif val < 0:
                uv[i] = 0
                changed = True
    return changed


def clamp_model_uvs(model: dict) -> bool:
    changed = False
    for el in model.get("elements", []):
        if isinstance(el, dict):
            faces = el.get("faces", {})
            if isinstance(faces, dict):
                for face in faces.values():
                    if isinstance(face, dict) and isinstance(face.get("uv"), list):
                        if clamp_uv_list(face["uv"]):
                            changed = True
    return changed


def fix_tconstruct_json_bytes(name: str, data: bytes) -> bytes:
    s = data.decode("utf-8-sig", errors="replace")
    try:
        json.loads(s)
        return data
    except json.JSONDecodeError:
        pass
    fixed = s
    # Remove stray 40-char git commit hash pasted after '}'
    fixed = re.sub(r'(\})\s*[0-9a-f]{40}(\s*[\r\n])', r'\1\2', fixed)
    # Fix missing '}' before ']' in single-object text array (tr_tr tconstruct_stripping.json)
    fixed = fixed.replace('"Bekle bu o türden bir soyma değil mi? BU BİR DÜŞ KIRIKLIĞI."',
                          '"Bekle bu o türden bir soyma değil mi? BU BİR DÜŞ KIRIKLIĞI." }')
    # Quote unquoted hex literals like 0xFDF500
    fixed = re.sub(r'(:\s*)(0x[0-9a-fA-F]+)(\s*[,}\]])', r'\1"\2"\3', fixed)
    # Remove trailing commas before ] or }
    fixed = re.sub(r',(\s*[}\]])', r'\1', fixed)
    # Insert missing commas between array objects `}\r?\n{` or string array elements `"\r?\n"`
    fixed = re.sub(r'(\})\s*\r?\n(\s*\{)', r'\1,\n\2', fixed)
    fixed = re.sub(r'(")\s*\r?\n(\s*")', r'\1,\n\2', fixed)
    json.loads(fixed)
    return fixed.encode("utf-8")


def fix_lang_json_bytes(jar_name: str, entry_name: str, data: bytes) -> bytes:
    if jar_name == "alexscaves-2.0.4.jar" and entry_name in (
        "assets/alexscaves/lang/ru_ru.json",
        "assets/alexscaves/lang/uk_ua.json",
    ):
        fixed_b = data.replace(b"\xe2\x80?", b"\xe2\x80\x94").replace(b"\xe2\x84?", b"\xe2\x84\x96")
        json.loads(fixed_b.decode("utf-8-sig"))
        return fixed_b
    if jar_name == "autumnity-26.4-6.1.1.jar" and entry_name == "assets/autumnity/lang/cz_cs.json":
        try:
            data.decode("utf-8-sig")
            return data
        except UnicodeDecodeError:
            s = data.decode("cp1250")
            json.loads(s)
            return s.encode("utf-8")
    if jar_name in ("Aquaculture-26.4-2.10.2.jar", "L_Enders_Cataclysm-26.4-3.33.jar"):
        s = data.decode("utf-8-sig")
        try:
            json.loads(s)
            return data
        except json.JSONDecodeError:
            fixed = s.replace(':" "', '": "').replace("': \"", "\": \"").replace('": %s', '": "%s')
            fixed = re.sub(r'(")\s*\r?\n(\s*(?:\r?\n\s*)*")', r'\1,\n\2', fixed)
            json.loads(fixed)
            return fixed.encode("utf-8")
    if jar_name == "malum-26.4-1.8.2.jar" and entry_name == "assets/malum/lang/ru_ru.json":
        s = data.decode("utf-8-sig")
        try:
            json.loads(s)
            return data
        except json.JSONDecodeError:
            lines = [ln for ln in s.splitlines() if not ln.lstrip().startswith("//")]
            fixed = "\n".join(lines) + "\n"
            json.loads(fixed)
            return fixed.encode("utf-8")
    return data


def rewrite_separate_transforms_in_items(node: object, conversions: dict[str, tuple[str, list[tuple[list[str], str]]]]) -> tuple[object, bool]:
    """Recursively rewrite MC 26.4 items/*.json references to converted separate_transforms models."""
    if isinstance(node, list):
        changed = False
        out = []
        for x in node:
            nx, ch = rewrite_separate_transforms_in_items(x, conversions)
            out.append(nx)
            changed = changed or ch
        return out, changed
    if not isinstance(node, dict):
        return node, False

    if node.get("type") == "minecraft:model" and isinstance(node.get("model"), str):
        target = node["model"]
        if target in conversions:
            base_ref, cases = conversions[target]
            tints = node.get("tints")
            def make_leaf(ref: str) -> dict:
                leaf = {"type": "minecraft:model", "model": ref}
                if tints is not None:
                    leaf["tints"] = tints
                return leaf

            if not cases:
                return make_leaf(base_ref), True
            sel = {
                "type": "minecraft:select",
                "property": "minecraft:display_context",
                "cases": [
                    {
                        "when": when_list[0] if len(when_list) == 1 else when_list,
                        "model": make_leaf(p_ref),
                    }
                    for when_list, p_ref in cases
                ],
                "fallback": make_leaf(base_ref),
            }
            return sel, True

    changed = False
    out_d = {}
    for k, v in node.items():
        nv, ch = rewrite_separate_transforms_in_items(v, conversions)
        out_d[k] = nv
        changed = changed or ch
    return out_d, changed


def build_productivebees_wood_assets() -> dict[str, bytes]:
    """Generate blockstates, block models, item models, and items/*.json for the 6 missing PB wood variants."""
    # (block_prefix_hive, block_prefix_exp, wood_folder, texture_source_wood)
    specs = [
        ("advanced_environmental_wisteria_beehive", "expansion_box_environmental_wisteria", "environmental_wisteria", "wisteria"),
        ("advanced_quark_blossom_beehive", "expansion_box_quark_blossom", "quark_blossom", "cherry"),
        ("advanced_quark_azalea_beehive", "expansion_box_quark_azalea", "quark_azalea", "oak"),
    ]
    files: dict[str, bytes] = {}
    rot_y = {"north": None, "east": 90, "south": 180, "west": 270}
    expanded_vals = ["none", "up", "down", "left", "right", "back"]

    for hive_name, exp_name, mdir, tex_wood in specs:
        # 1. Block models for tinted_hive/<mdir> and tinted_expansion_box/<mdir> (reuse wisteria/cherry/oak textures)
        base_tex = {
            "bottom": f"productivebees:block/advanced_beehive/tinted/{tex_wood}/end",
            "top": f"productivebees:block/advanced_beehive/tinted/{tex_wood}/end",
            "front": f"productivebees:block/advanced_beehive/tinted/{tex_wood}/front",
            "back": f"productivebees:block/advanced_beehive/tinted/{tex_wood}/side",
            "east": f"productivebees:block/advanced_beehive/tinted/{tex_wood}/side",
            "west": f"productivebees:block/advanced_beehive/tinted/{tex_wood}/side",
        }
        exp_tex = dict(base_tex)
        exp_tex["front"] = f"productivebees:block/advanced_beehive/tinted/{tex_wood}/side"

        for exp_val in expanded_vals:
            sub = "small" if exp_val == "none" else exp_val
            files[f"assets/productivebees/models/block/tinted_hive/{mdir}/{sub}.json"] = format_json({
                "parent": "productivebees:block/tinted_hive/base",
                "textures": base_tex,
            })
            honey_tex = dict(base_tex)
            honey_tex["front"] = f"productivebees:block/advanced_beehive/tinted/{tex_wood}/front"
            honey_tex["honey"] = f"productivebees:block/advanced_beehive/tinted/{tex_wood}/honey"
            files[f"assets/productivebees/models/block/tinted_hive/{mdir}/{sub}_honey.json"] = format_json({
                "parent": "productivebees:block/tinted_hive/base_honey",
                "textures": honey_tex,
            })
            files[f"assets/productivebees/models/block/tinted_expansion_box/{mdir}/{sub}.json"] = format_json({
                "parent": "productivebees:block/tinted_expansion_box/base",
                "textures": exp_tex,
            })

        # 2. Blockstates
        hive_variants = {}
        exp_variants = {}
        for exp_val in expanded_vals:
            sub = "small" if exp_val == "none" else exp_val
            for facing, y in rot_y.items():
                exp_entry: dict[str, object] = {"model": f"productivebees:block/tinted_expansion_box/{mdir}/{sub}"}
                if y is not None:
                    exp_entry["y"] = y
                exp_variants[f"expanded={exp_val},facing={facing}"] = exp_entry

                for hl in range(6):
                    suffix = "_honey" if hl == 5 else ""
                    h_entry: dict[str, object] = {"model": f"productivebees:block/tinted_hive/{mdir}/{sub}{suffix}"}
                    if y is not None:
                        h_entry["y"] = y
                    hive_variants[f"expanded={exp_val},facing={facing},honey_level={hl}"] = h_entry

        files[f"assets/productivebees/blockstates/{hive_name}.json"] = format_json({"variants": hive_variants})
        files[f"assets/productivebees/blockstates/{exp_name}.json"] = format_json({"variants": exp_variants})

        # 3. Item models & items/*.json
        files[f"assets/productivebees/models/item/{hive_name}.json"] = format_json({
            "parent": f"productivebees:block/tinted_hive/{mdir}/small"
        })
        files[f"assets/productivebees/models/item/{exp_name}.json"] = format_json({
            "parent": f"productivebees:block/tinted_expansion_box/{mdir}/small"
        })
        files[f"assets/productivebees/items/{hive_name}.json"] = format_json({
            "model": {
                "type": "minecraft:model",
                "model": f"productivebees:item/{hive_name}",
                "tints": [{"type": "productivebees:item_tint", "layer": 0}],
            }
        })
        files[f"assets/productivebees/items/{exp_name}.json"] = format_json({
            "model": {
                "type": "minecraft:model",
                "model": f"productivebees:item/{exp_name}",
                "tints": [{"type": "productivebees:item_tint", "layer": 0}],
            }
        })
    return files


def strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept = []
    for sec in sections:
        if not sec.strip():
            continue
        lines = [ln for ln in sec.splitlines() if not re.match(r"^(SHA-?1|SHA-?256|SHA-?384|SHA-?512|MD5)-Digest:", ln, re.I)]
        if kept and all(ln.startswith("Name:") or not ln.strip() for ln in lines):
            continue
        kept.append("\n".join(lines))
    return ("\n\n".join(kept) + "\n").encode("utf-8")


def patch_jij_bytes(raw_bytes: bytes) -> tuple[bytes, bool]:
    """Strip signatures and dead refmaps inside nested Jar-in-Jar archives."""
    buf = io.BytesIO(raw_bytes)
    changed = False
    out_buf = io.BytesIO()
    with zipfile.ZipFile(buf, "r") as zin:
        names = set(zin.namelist())
        with zipfile.ZipFile(out_buf, "w") as zout:
            for info in zin.infolist():
                n = info.filename
                if n.upper().startswith("META-INF/") and n.lower().endswith(SIG_EXTS):
                    changed = True
                    continue
                data = zin.read(n)
                if n == "META-INF/MANIFEST.MF":
                    nd = strip_manifest_digests(data)
                    if nd != data:
                        data = nd
                        changed = True
                elif "mixin" in n.lower() and n.endswith(".json"):
                    try:
                        obj = json.loads(data.decode("utf-8-sig"))
                        rm = obj.get("refmap")
                        if isinstance(rm, str) and rm not in names:
                            del obj["refmap"]
                            data = format_json(obj)
                            changed = True
                    except Exception:
                        pass
                zi = zipfile.ZipInfo(n, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
    return (out_buf.getvalue(), True) if changed else (raw_bytes, False)


def process_jar_resources(jar_path: Path, apply_mode: bool) -> list[str]:
    """Check or apply all Batch 6 resource, JSON, model, sound, atlas, path & refmap fixes for one jar."""
    fname = jar_path.name
    issues: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        raw_map: dict[str, bytes] = {}
        # Preload entries we need to inspect across files
        entries_list = zin.infolist()

        def get_bytes(entry_name: str) -> bytes:
            if entry_name not in raw_map:
                raw_map[entry_name] = zin.read(entry_name)
            return raw_map[entry_name]

        # 1. Signatures & nested JiJ jars
        sigs = [n for n in names if n.upper().startswith("META-INF/") and n.lower().endswith(SIG_EXTS)]
        if sigs:
            issues.append(f"JAR_SIGS:{sigs}")

        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                _, jij_chg = patch_jij_bytes(get_bytes(n))
                if jij_chg:
                    issues.append(f"JIJ_DIRTY:{n}")

        # 2. Dead mixin refmaps
        for n in names:
            if "mixin" in n.lower() and n.endswith(".json"):
                try:
                    obj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    rm = obj.get("refmap")
                    if isinstance(rm, str) and rm not in names:
                        issues.append(f"DEAD_REFMAP:{n}->{rm}")
                except Exception as ex:
                    issues.append(f"BAD_MIXIN_JSON:{n}:{ex}")

        # 3. irons_spellbooks.mixins.json LecternBlockEntityUpdateMixin entry
        if fname == "irons_spellbooks-26.4-3.16.4.jar":
            obj = json.loads(get_bytes("irons_spellbooks.mixins.json").decode("utf-8-sig"))
            if "LecternBlockEntityUpdateMixin" not in obj.get("mixins", []):
                issues.append("MISSING_ISS_MIXIN_ENTRY:LecternBlockEntityUpdateMixin")

        # 4. neoforge:separate_transforms & neoforge:item_layers models
        sep_models: dict[str, dict] = {}
        layer_models: dict[str, dict] = {}
        for n in sorted(names):
            if n.startswith("assets/") and "/models/" in n and n.endswith(".json"):
                txt = get_bytes(n).decode("utf-8-sig", errors="replace")
                if '"neoforge:separate_transforms"' in txt:
                    sep_models[n] = json.loads(txt)
                    issues.append(f"SEPARATE_TRANSFORMS:{n}")
                elif '"neoforge:item_layers"' in txt:
                    layer_models[n] = json.loads(txt)
                    issues.append(f"ITEM_LAYERS:{n}")

        # Prepare separate_transforms conversions
        conversions: dict[str, tuple[str, list[tuple[list[str], str]]]] = {}
        extra_files: dict[str, bytes] = {}
        updated_files: dict[str, bytes] = {}
        delete_files: set[str] = set()

        for mpath, mobj in sep_models.items():
            # e.g. assets/<ns>/models/item/<subpath>.json
            parts = mpath.split("/")
            ns = parts[1]
            rel_after_models = "/".join(parts[3:])  # item/foo.json
            model_id = f"{ns}:{rel_after_models[:-5]}"
            stem = rel_after_models[:-5]

            base_obj = mobj.get("base", {})
            if isinstance(base_obj, dict) and set(base_obj.keys()) == {"parent"}:
                base_ref = base_obj["parent"]
                updated_files[mpath] = format_json({"parent": base_ref})
            elif isinstance(base_obj, dict):
                new_base = dict(base_obj)
                if "gui_light" in mobj and "gui_light" not in new_base:
                    new_base["gui_light"] = mobj["gui_light"]
                updated_files[mpath] = format_json(new_base)
                base_ref = model_id
            else:
                base_ref = "minecraft:item/generated"
                updated_files[mpath] = format_json({"parent": base_ref})

            persp_groups: dict[str, list[str]] = {}
            for ctx, pobj in mobj.get("perspectives", {}).items():
                if isinstance(pobj, dict) and set(pobj.keys()) == {"parent"}:
                    p_ref = pobj["parent"]
                elif isinstance(pobj, dict):
                    sub_path = f"assets/{ns}/models/{stem}__{ctx}.json"
                    new_p = dict(pobj)
                    if "gui_light" in mobj and "gui_light" not in new_p:
                        new_p["gui_light"] = mobj["gui_light"]
                    extra_files[sub_path] = format_json(new_p)
                    p_ref = f"{ns}:{stem}__{ctx}"
                else:
                    continue
                persp_groups.setdefault(p_ref, []).append(ctx)

            cases = [(ctxs, p_ref) for p_ref, ctxs in persp_groups.items()]
            conversions[model_id] = (base_ref, cases)

        for mpath, mobj in layer_models.items():
            new_obj = {k: v for k, v in mobj.items() if k != "loader"}
            if "parent" not in new_obj:
                new_obj["parent"] = "minecraft:item/handheld"
            updated_files[mpath] = format_json(new_obj)

        if conversions:
            for n in sorted(names):
                if n.startswith("assets/") and "/items/" in n and n.endswith(".json"):
                    iobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    new_iobj, ch = rewrite_separate_transforms_in_items(iobj, conversions)
                    if ch:
                        updated_files[n] = format_json(new_iobj)
                        issues.append(f"ITEMS_NEEDS_SELECT:{n}")

        # 5. Per-jar targeted checks & fixes
        if fname in BLUEPRINT_MODIFIER_JARS:
            for n in sorted(names):
                if "/modifiers/advancements/" in n and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    if isinstance(mobj, dict) and migrate_blueprint_advancement_modifier(mobj, names):
                        updated_files[n] = format_json(mobj)
                        issues.append(f"LEGACY_ADV_MODIFIER:{n}")

        if fname == "TinkersConstruct-26.4-3.12.1-port.11.jar":
            if "assets/tconstruct/Credits.txt" in names:
                issues.append("BAD_PATH:assets/tconstruct/Credits.txt")
                extra_files["META-INF/tconstruct_Credits.txt"] = get_bytes("assets/tconstruct/Credits.txt")
                delete_files.add("assets/tconstruct/Credits.txt")
            for n in sorted(names):
                if n.startswith("assets/tconstruct/book/") and n.endswith(".json"):
                    orig = get_bytes(n)
                    try:
                        json.loads(orig.decode("utf-8-sig"))
                    except Exception:
                        issues.append(f"BAD_JSON:{n}")
                        updated_files[n] = fix_tconstruct_json_bytes(n, orig)
                elif n.startswith("assets/tconstruct/models/item/") and n.endswith(".json"):
                    d = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tex = d.get("textures")
                    if isinstance(tex, dict) and tex and "particle" not in tex:
                        first_key = next(iter(tex.keys()))
                        tex["particle"] = f"#{first_key}"
                        updated_files[n] = format_json(d)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "productivebees-26.4-13.13.0.jar":
            hb_item = "assets/productivebees/items/honey_bucket.json"
            hb_model = "assets/productivebees/models/item/honey_bucket.json"
            hb_obj = json.loads(get_bytes(hb_item).decode("utf-8-sig"))
            if hb_obj.get("model", {}).get("type") != "neoforge:fluid_container":
                issues.append("UNMIGRATED_PB_HONEY_BUCKET")
                updated_files[hb_item] = format_json({
                    "model": {
                        "type": "neoforge:fluid_container",
                        "textures": {
                            "base": "minecraft:item/bucket",
                            "fluid": "neoforge:item/mask/bucket_fluid_drip",
                        },
                        "fluid": "productivebees:honey",
                        "flip_gas": False,
                    }
                })
            if hb_model in names:
                issues.append(f"LEGACY_FLUID_CONTAINER_MODEL:{hb_model}")
                delete_files.add(hb_model)
            pb_extra = build_productivebees_wood_assets()
            for ep, eb in pb_extra.items():
                if ep not in names:
                    issues.append(f"MISSING_PB_WOOD_ASSET:{ep}")
                    extra_files[ep] = eb
            for n in sorted(names):
                if n.startswith("data/productivebees/recipe/") and n.endswith(".json"):
                    robj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    if isinstance(robj, dict) and migrate_productivebees_recipe(n, robj):
                        updated_files[n] = format_json(robj)
                        issues.append(f"LEGACY_PB_RECIPE:{n}")

        elif fname == "Quark-26.4-4.1-490.jar":
            wpp = "assets/quark/blockstates/water_pink_petals.json"
            wpp_obj = json.loads(get_bytes(wpp).decode("utf-8-sig"))
            wpp_chg = False
            for part in wpp_obj.get("multipart", []):
                when = part.get("when", {})
                if isinstance(when, dict) and when.get("flower_amount") == "1|2|3|4":
                    del when["flower_amount"]
                    wpp_chg = True
            if wpp_chg:
                issues.append(f"ALWAYS_TRUE_COND:{wpp}")
                updated_files[wpp] = format_json(wpp_obj)

            sj_path = "assets/quark/sounds.json"
            sj_obj = json.loads(get_bytes(sj_path).decode("utf-8-sig"))
            sj_chg = False
            for k, v in sj_obj.items():
                if isinstance(v, dict) and isinstance(v.get("sounds"), list):
                    new_sounds = []
                    for s in v["sounds"]:
                        if isinstance(s, str):
                            ns = re.sub(
                                r"^(minecraft:)?mob/wolf/(bark[123]|death|growl[123]|hurt[123]|panting|whine)$",
                                r"\1mob/wolf/classic/\2",
                                s,
                            )
                            if ns != s:
                                sj_chg = True
                            new_sounds.append(ns)
                        else:
                            new_sounds.append(s)
                    v["sounds"] = new_sounds
            if sj_chg:
                issues.append(f"OLD_WOLF_SOUNDS:{sj_path}")
                updated_files[sj_path] = format_json(sj_obj)

            root_png = "assets/quark/textures/block/root.png"
            prog_root = "resourcepacks/quark_programmer_art/assets/quark/textures/block/root.png"
            if root_png not in names and prog_root in names:
                issues.append(f"MISSING_TEX:{root_png}")
                extra_files[root_png] = get_bytes(prog_root)

        elif fname == "aether-26.4-1.5.10-neoforge.jar":
            atlas = "assets/minecraft/atlases/blocks.json"
            if atlas in names:
                aobj = json.loads(get_bytes(atlas).decode("utf-8-sig"))
                sources = aobj.get("sources", [])
                filtered = [s for s in sources if not (isinstance(s, dict) and s.get("source") == "slot")]
                if len(filtered) != len(sources):
                    issues.append(f"DUPLICATE_SLOT_ATLAS:{atlas}")
                    aobj["sources"] = filtered
                    updated_files[atlas] = format_json(aobj)
            doorway_tex = {
                "boss_doorway_sentry_stone": "aether:block/dungeon/sentry_stone",
                "boss_doorway_carved_stone": "aether:block/dungeon/carved_stone",
                "boss_doorway_angelic_stone": "aether:block/dungeon/angelic_stone",
                "boss_doorway_hellfire_stone": "aether:block/dungeon/hellfire_stone",
                "boss_doorway_light_hellfire_stone": "aether:block/dungeon/light_hellfire_stone",
                "treasure_doorway_sentry_stone": "aether:block/dungeon/sentry_stone",
                "treasure_doorway_carved_stone": "aether:block/dungeon/carved_stone",
                "treasure_doorway_angelic_stone": "aether:block/dungeon/angelic_stone",
                "treasure_doorway_hellfire_stone": "aether:block/dungeon/hellfire_stone",
                "treasure_doorway_light_hellfire_stone": "aether:block/dungeon/light_hellfire_stone",
            }
            for mname, tex in doorway_tex.items():
                for kind in ("block", "item"):
                    mp = f"assets/aether/models/{kind}/{mname}.json"
                    if mp in names:
                        mobj = json.loads(get_bytes(mp).decode("utf-8-sig"))
                        tmap = mobj.setdefault("textures", {})
                        if "particle" not in tmap:
                            tmap["particle"] = tex
                            updated_files[mp] = format_json(mobj)
                            issues.append(f"MISSING_PARTICLE:{mp}")
            for n in sorted(names):
                if n.startswith("assets/aether/models/item/") and n.endswith(".json"):
                    bname = n.rsplit("/", 1)[-1][:-5]
                    if bname.startswith(("trapped_", "locked_")):
                        mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                        if mobj.get("parent") == "minecraft:block/cube" and "textures" not in mobj:
                            stone = bname.split("_", 1)[1]
                            mobj["textures"] = {"particle": f"aether:block/dungeon/{stone}"}
                            updated_files[n] = format_json(mobj)
                            issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "deep_aether-26.4-1.1.5.1.jar":
            gs = "assets/deep_aether/blockstates/glowing_spores.json"
            gs_obj = json.loads(get_bytes(gs).decode("utf-8-sig"))
            gs_chg = False
            for part in gs_obj.get("multipart", []):
                when = part.get("when", {})
                if isinstance(when, dict) and when.get("flower_amount") == "1|2|3|4":
                    del when["flower_amount"]
                    gs_chg = True
            if gs_chg:
                issues.append(f"ALWAYS_TRUE_COND:{gs}")
                updated_files[gs] = format_json(gs_obj)

            for n in sorted(names):
                if n.startswith("assets/deep_aether/models/") and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tmap = mobj.get("textures")
                    parent = mobj.get("parent", "")
                    needs_particle = isinstance(mobj.get("elements"), list) or parent in ("minecraft:block/cube", "minecraft:block/block", "block/cube", "block/block")
                    if needs_particle and isinstance(tmap, dict) and tmap and "particle" not in tmap:
                        first_key = next(iter(tmap.keys()))
                        tmap["particle"] = f"#{first_key}"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")
                    elif mobj == {} or (mobj.get("parent") == "minecraft:block/cube" and "textures" not in mobj):
                        base = n.rsplit("/", 1)[-1][:-5]
                        tex = "deep_aether:block/skyroot_planks" if "skyroot" in base else (
                            "deep_aether:block/light_nimbus_pillar" if "light_nimbus_pillar" in base else (
                                "deep_aether:block/light_nimbus_stone" if "light_nimbus" in base else "deep_aether:block/nimbus_stone"
                            )
                        )
                        if "skyroot" in base:
                            tex = "aether:block/construction/skyroot_planks"
                        mobj["textures"] = {"particle": tex}
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "aces_spell_utils-26.4-1.2.7.5.jar":
            old_anim = "assets/aces_spell_utils/player_animation/casting_animations.json"
            new_anim = "assets/aces_spell_utils/player_animations/casting_animations.json"
            if old_anim in names:
                issues.append(f"OLD_ANIM_DIR:{old_anim}")
                extra_files[new_anim] = get_bytes(old_anim)
                delete_files.add(old_anim)
            eg = "assets/aces_spell_utils/models/item/example_gun.json"
            if eg in names:
                eg_obj = json.loads(get_bytes(eg).decode("utf-8-sig"))
                if eg_obj.get("parent") == "aces_spell_utils:item/example_gun":
                    del eg_obj["parent"]
                    updated_files[eg] = format_json(eg_obj)
                    issues.append(f"CYCLIC_PARENT:{eg}")
            sr = "assets/aces_spell_utils/models/item/scroll_ritual.json"
            if sr in names:
                sr_obj = json.loads(get_bytes(sr).decode("utf-8-sig"))
                if sr_obj.get("textures", {}).get("layer0") == "aces_spell_utils:item/scroll_ritual":
                    sr_obj["textures"]["layer0"] = "aces_spell_utils:item/ritual_scroll"
                    updated_files[sr] = format_json(sr_obj)
                    issues.append(f"BAD_TEX_REF:{sr}")
            for ring in ("affinity_ring_hydro", "affinity_ring_ritual"):
                rp = f"assets/aces_spell_utils/models/item/{ring}.json"
                if rp in names:
                    robj = json.loads(get_bytes(rp).decode("utf-8-sig"))
                    l0 = robj.get("textures", {}).get("layer0", "")
                    if l0.startswith("discerning_the_eldritch:"):
                        robj["textures"]["layer0"] = l0.replace("discerning_the_eldritch:", "aces_spell_utils:")
                        updated_files[rp] = format_json(robj)
                        issues.append(f"BAD_TEX_NS:{rp}")

        elif fname == "cataclysm_spellbooks-26.4-1.1.11.jar":
            old_anim = "assets/cataclysm_spellbooks/player_animation/casting_animations.json"
            new_anim = "assets/cataclysm_spellbooks/player_animations/casting_animations.json"
            if old_anim in names:
                issues.append(f"OLD_ANIM_DIR:{old_anim}")
                extra_files[new_anim] = get_bytes(old_anim)
                delete_files.add(old_anim)
            hf = "assets/cataclysm_spellbooks/models/item/hellfire_forge.json"
            if hf in names:
                hf_obj = json.loads(get_bytes(hf).decode("utf-8-sig"))
                hf_chg = False
                for el in hf_obj.get("elements", []):
                    for face in el.get("faces", {}).values():
                        if face.get("texture") == "#missing":
                            face["texture"] = "#2"
                            hf_chg = True
                if "particle" not in hf_obj.get("textures", {}):
                    hf_obj.setdefault("textures", {})["particle"] = "#2"
                    hf_chg = True
                if hf_chg:
                    issues.append(f"BAD_TEX:{hf}")
                    updated_files[hf] = format_json(hf_obj)
            cs = "assets/cataclysm_spellbooks/models/item/coral_staff.json"
            if cs in names:
                cs_obj = json.loads(get_bytes(cs).decode("utf-8-sig"))
                if "particle" not in cs_obj.get("textures", {}):
                    cs_obj.setdefault("textures", {})["particle"] = "#2"
                    issues.append(f"MISSING_PARTICLE:{cs}")
                    updated_files[cs] = format_json(cs_obj)
            orb = "assets/cataclysm_spellbooks/textures/item/abyssal_upgrade_orb.png.mcmeta"
            if orb in names:
                orb_obj = json.loads(get_bytes(orb).decode("utf-8-sig"))
                frames = orb_obj.get("animation", {}).get("frames")
                if frames == [0, 1, 2, 3]:
                    orb_obj["animation"]["frames"] = [0, 1, 2, 3, 4]
                    issues.append(f"UNUSED_FRAME:{orb}")
                    updated_files[orb] = format_json(orb_obj)
            tech_item = "assets/cataclysm_spellbooks/items/affinity_ring_technomancy.json"
            tech_model = "assets/cataclysm_spellbooks/models/item/affinity_ring_technomancy.json"
            if tech_model not in names and "assets/cataclysm_spellbooks/textures/item/affinity_ring_technomancy.png" in names:
                issues.append(f"MISSING_MODEL:{tech_model}")
                extra_files[tech_model] = format_json({
                    "parent": "minecraft:item/generated",
                    "textures": {"layer0": "cataclysm_spellbooks:item/affinity_ring_technomancy"},
                })
                if tech_item not in names:
                    extra_files[tech_item] = format_json({
                        "model": {"type": "minecraft:model", "model": "cataclysm_spellbooks:item/affinity_ring_technomancy"}
                    })

        elif fname == "goety-3.2.3.jar":
            bad_nbt = "data/goety/structure/wind_shrine/big_tower_floor_4 (2).nbt"
            if bad_nbt in names:
                issues.append(f"BAD_PATH:{bad_nbt}")
                extra_files["data/goety/structure/wind_shrine/big_tower_floor_4_alt.nbt"] = get_bytes(bad_nbt)
                delete_files.add(bad_nbt)
            for n in sorted(names):
                if n.startswith("assets/goety/models/block/dark_altar") and n.endswith("_activated.json"):
                    obj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    if obj.get("loader") == "neoforge:composite" and "parent" in obj:
                        del obj["parent"]
                        updated_files[n] = format_json(obj)
                        issues.append(f"COMPOSITE_UNRESOLVED_PARENT:{n}")

        elif fname == "malum-26.4-1.8.2.jar":
            for n in sorted(names):
                if n.startswith("data/malum/malignant_conversion_data/") and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    m_chg = False
                    src_attr = mobj.get("source_attribute")
                    if isinstance(src_attr, str) and src_attr.startswith("minecraft:generic."):
                        mobj["source_attribute"] = src_attr.replace("minecraft:generic.", "minecraft:", 1)
                        m_chg = True
                    for ta in mobj.get("target_attributes", []):
                        if isinstance(ta, dict):
                            attr = ta.get("attribute")
                            if isinstance(attr, str) and attr.startswith("minecraft:generic."):
                                ta["attribute"] = attr.replace("minecraft:generic.", "minecraft:", 1)
                                m_chg = True
                    if m_chg:
                        updated_files[n] = format_json(mobj)
                        issues.append(f"OLD_GENERIC_ATTR:{n}")
            for mp in (
                "assets/malum/models/block/repair_pylon.json",
                "assets/malum/models/block/repair_pylon_component_middle.json",
            ):
                if mp in names:
                    obj = json.loads(get_bytes(mp).decode("utf-8-sig"))
                    if clamp_model_uvs(obj):
                        updated_files[mp] = format_json(obj)
                        issues.append(f"OOB_UV:{mp}")
            ru = "assets/malum/lang/ru_ru.json"
            if ru in names:
                orig = get_bytes(ru)
                try:
                    json.loads(orig.decode("utf-8-sig"))
                except Exception:
                    issues.append(f"BAD_JSON:{ru}")
                    updated_files[ru] = fix_lang_json_bytes(fname, ru, orig)

        elif fname == "alexscaves-2.0.4.jar":
            for mp in sorted(names):
                if mp.startswith("assets/alexscaves/models/block/") and mp.endswith(".json"):
                    obj = json.loads(get_bytes(mp).decode("utf-8-sig"))
                    if clamp_model_uvs(obj):
                        updated_files[mp] = format_json(obj)
                        issues.append(f"OOB_UV:{mp}")
            for lp in ("assets/alexscaves/lang/ru_ru.json", "assets/alexscaves/lang/uk_ua.json"):
                if lp in names:
                    orig = get_bytes(lp)
                    try:
                        orig.decode("utf-8-sig")
                    except UnicodeDecodeError:
                        issues.append(f"BAD_UTF8:{lp}")
                        updated_files[lp] = fix_lang_json_bytes(fname, lp, orig)

        elif fname == "artifacts-neoforge-15.1.3.jar":
            atlas = "assets/minecraft/atlases/blocks.json"
            if atlas in names:
                aobj = json.loads(get_bytes(atlas).decode("utf-8-sig"))
                sources = aobj.get("sources", [])
                filtered = [
                    s for s in sources
                    if not (isinstance(s, dict) and s.get("resource") == "minecraft:entity/chest/normal")
                ]
                if len(filtered) != len(sources):
                    aobj["sources"] = filtered
                    updated_files[atlas] = format_json(aobj)
                    issues.append(f"DUPLICATE_VANILLA_CHEST_ATLAS:{atlas}")

        elif fname == "alexsmobs-2.2.3-neoforge+26.4.jar":
            for bad, dst in (
                ("assets/icon.png", "META-INF/alexsmobs_icon.png"),
                ("assets/pepe.jpg", "META-INF/alexsmobs_pepe.jpg"),
                ("assets/alexsmobs/book/animal_dictionary/pl_pl/devil's_hole_pupfish.txt",
                 "assets/alexsmobs/book/animal_dictionary/pl_pl/devils_hole_pupfish.txt"),
            ):
                if bad in names:
                    issues.append(f"BAD_PATH:{bad}")
                    extra_files[dst] = get_bytes(bad)
                    delete_files.add(bad)
            for n in sorted(names):
                if n.startswith("assets/alexsmobs/models/item/") and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tex = mobj.get("textures")
                    if isinstance(tex, dict) and tex and "particle" not in tex:
                        first_key = next(iter(tex.keys()))
                        tex["particle"] = f"#{first_key}"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "atmospheric-26.4-7.1.1.jar":
            pwh = "assets/atmospheric/models/block/potted_water_hyacinth.json"
            item_wh = "assets/atmospheric/textures/item/water_hyacinth.png"
            blk_wh = "assets/atmospheric/textures/block/water_hyacinth_plant.png"
            if pwh in names and item_wh in names:
                pobj = json.loads(get_bytes(pwh).decode("utf-8-sig"))
                if pobj.get("textures", {}).get("plant") == "atmospheric:item/water_hyacinth":
                    pobj["textures"]["plant"] = "atmospheric:block/water_hyacinth_plant"
                    updated_files[pwh] = format_json(pobj)
                    issues.append(f"WRONG_ATLAS_SPRITE:{pwh}")
                if blk_wh not in names:
                    extra_files[blk_wh] = get_bytes(item_wh)
                    issues.append(f"MISSING_BLOCK_TEX:{blk_wh}")
            for n in sorted(names):
                if n.startswith("assets/atmospheric/models/block/chiseled_") and "bookshelf_slot_" in n and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tex = mobj.get("textures")
                    if isinstance(tex, dict) and "particle" not in tex:
                        tex["particle"] = "#texture"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "autumnity-26.4-6.1.1.jar":
            cz = "assets/autumnity/lang/cz_cs.json"
            if cz in names:
                orig = get_bytes(cz)
                try:
                    orig.decode("utf-8-sig")
                except UnicodeDecodeError:
                    issues.append(f"BAD_UTF8:{cz}")
                    updated_files[cz] = fix_lang_json_bytes(fname, cz, orig)
            for n in sorted(names):
                if n.startswith("assets/autumnity/models/block/chiseled_") and "bookshelf_slot_" in n and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tex = mobj.get("textures")
                    if isinstance(tex, dict) and "particle" not in tex:
                        tex["particle"] = "#texture"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "environmental-26.4-5.1.0.jar":
            sj_path = "assets/environmental/sounds.json"
            sj_obj = json.loads(get_bytes(sj_path).decode("utf-8-sig"))
            sj_chg = False
            for k in ("entity.zebra.eat", "entity.zorse.eat", "entity.zonkey.eat"):
                entry = sj_obj.get(k)
                if isinstance(entry, dict) and isinstance(entry.get("sounds"), list):
                    ns = [s.replace("entity/horse/eat", "mob/horse/eat") if isinstance(s, str) else s for s in entry["sounds"]]
                    if ns != entry["sounds"]:
                        entry["sounds"] = ns
                        sj_chg = True
            if sj_chg:
                issues.append(f"OLD_HORSE_SOUNDS:{sj_path}")
                updated_files[sj_path] = format_json(sj_obj)
            for n in sorted(names):
                if n.startswith("assets/environmental/models/block/chiseled_") and "bookshelf_slot_" in n and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tex = mobj.get("textures")
                    if isinstance(tex, dict) and "particle" not in tex:
                        tex["particle"] = "#texture"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "upgrade_aquatic-26.4-7.0.4.jar":
            bs_p = "assets/upgrade_aquatic/blockstates/chiseled_elder_coralstone.json"
            md_p = "assets/upgrade_aquatic/models/block/chiseled_elder_coralstone.json"
            if bs_p in names:
                bs_obj = json.loads(get_bytes(bs_p).decode("utf-8-sig"))
                if bs_obj.get("variants", {}).get("", {}).get("model") == "upgrade_aquatic:block/elder_chiseled_coralstone":
                    bs_obj["variants"][""]["model"] = "upgrade_aquatic:block/chiseled_elder_coralstone"
                    updated_files[bs_p] = format_json(bs_obj)
                    issues.append(f"TYPO_MODEL_REF:{bs_p}")
            if md_p in names:
                md_obj = json.loads(get_bytes(md_p).decode("utf-8-sig"))
                if md_obj.get("textures", {}).get("all") == "upgrade_aquatic:block/elder_chiseled_coralstone":
                    md_obj["textures"]["all"] = "upgrade_aquatic:block/chiseled_elder_prismarine_coralstone"
                    updated_files[md_p] = format_json(md_obj)
                    issues.append(f"TYPO_TEX_REF:{md_p}")
            for n in sorted(names):
                if n.startswith("assets/upgrade_aquatic/models/block/chiseled_") and "bookshelf_slot_" in n and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    tex = mobj.get("textures")
                    if isinstance(tex, dict) and "particle" not in tex:
                        tex["particle"] = "#texture"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{n}")

        elif fname == "neapolitan-26.4-6.1.0.jar":
            blk_atlas = "assets/minecraft/atlases/blocks.json"
            if blk_atlas in names:
                issues.append(f"DUPLICATE_ICE_CREAM_ATLAS:{blk_atlas}")
                delete_files.add(blk_atlas)
            for flavor in ("mango", "cinnamon", "bubblegum"):
                bs_p = f"assets/neapolitan/blockstates/{flavor}_milkshake_cauldron.json"
                if bs_p not in names:
                    issues.append(f"MISSING_CAULDRON_BS:{bs_p}")
                    extra_files[bs_p] = format_json({
                        "variants": {
                            "level=1": {"model": f"neapolitan:block/{flavor}_milkshake_cauldron_level1"},
                            "level=2": {"model": f"neapolitan:block/{flavor}_milkshake_cauldron_level2"},
                            "level=3": {"model": f"neapolitan:block/{flavor}_milkshake_cauldron_full"},
                        }
                    })
                for lvl, parent in (
                    ("level1", "minecraft:block/template_cauldron_level1"),
                    ("level2", "minecraft:block/template_cauldron_level2"),
                    ("full", "minecraft:block/template_cauldron_full"),
                ):
                    mp = f"assets/neapolitan/models/block/{flavor}_milkshake_cauldron_{lvl}.json"
                    if mp not in names:
                        issues.append(f"MISSING_CAULDRON_MODEL:{mp}")
                        extra_files[mp] = format_json({
                            "parent": parent,
                            "textures": {
                                "bottom": "minecraft:block/cauldron_bottom",
                                "content": f"neapolitan:block/{flavor}_milkshake",
                                "inside": "minecraft:block/cauldron_inner",
                                "particle": "minecraft:block/cauldron_side",
                                "side": "minecraft:block/cauldron_side",
                                "top": "minecraft:block/cauldron_top",
                            },
                        })

        elif fname in ("ars_nouveau-26.4-5.14.0.jar", "ars_additions-26.4-21.3.0.jar"):
            ns = "ars_nouveau" if fname.startswith("ars_nouveau") else "ars_additions"
            for n in sorted(names):
                if n.startswith(f"assets/{ns}/models/") and n.endswith(".json"):
                    mobj = json.loads(get_bytes(n).decode("utf-8-sig"))
                    if (
                        mobj.get("parent") in ("block/cube_all", "minecraft:block/cube_all")
                        and isinstance(mobj.get("elements"), list)
                        and "all" not in mobj.get("textures", {})
                    ):
                        mobj["parent"] = "block/block"
                        updated_files[n] = format_json(mobj)
                        issues.append(f"CUBE_ALL_WITH_ELEMENTS:{n}")
            if fname == "ars_additions-26.4-21.3.0.jar":
                ucm = "assets/ars_additions/textures/item/undying_charm.png.mcmeta"
                if ucm in names:
                    issues.append(f"INVALID_1FRAME_MCMETA:{ucm}")
                    delete_files.add(ucm)
                wn_bs = "assets/ars_additions/blockstates/warp_nexus.json"
                if wn_bs not in names:
                    wn_variants = {}
                    for half in ("lower", "upper"):
                        for req in ("false", "true"):
                            for wl in ("false", "true"):
                                wn_variants[f"half={half},requires_source={req},waterlogged={wl}"] = {
                                    "model": "ars_additions:block/warp_nexus"
                                }
                    extra_files[wn_bs] = format_json({"variants": wn_variants})
                    issues.append(f"MISSING_BS:{wn_bs}")
            else:
                pb_bs = "assets/ars_nouveau/blockstates/particle_block.json"
                if pb_bs not in names:
                    extra_files[pb_bs] = format_json({
                        "variants": {
                            "waterlogged=false": {"model": "minecraft:block/air"},
                            "waterlogged=true": {"model": "minecraft:block/air"},
                        }
                    })
                    issues.append(f"MISSING_BS:{pb_bs}")
                pp_bs = "assets/ars_nouveau/blockstates/planarium_projector.json"
                if pp_bs not in names:
                    extra_files[pp_bs] = format_json({
                        "variants": {"": {"model": "ars_nouveau:block/planarium_block"}}
                    })
                    issues.append(f"MISSING_BS:{pp_bs}")

        elif fname == "L_Enders_Cataclysm-26.4-3.33.jar":
            old_ogg = "assets/cataclysm/sounds/entity/maledictus_Idle3.ogg"
            new_ogg = "assets/cataclysm/sounds/entity/maledictus_idle3.ogg"
            if old_ogg in names:
                issues.append(f"BAD_PATH:{old_ogg}")
                extra_files[new_ogg] = get_bytes(old_ogg)
                delete_files.add(old_ogg)
            sj_p = "assets/cataclysm/sounds.json"
            if sj_p in names:
                sj_obj = json.loads(get_bytes(sj_p).decode("utf-8-sig"))
                if "ignisshieldbreak" not in sj_obj and "ignis_shield_break" in sj_obj:
                    sj_obj["ignisshieldbreak"] = sj_obj["ignis_shield_break"]
                    updated_files[sj_p] = format_json(sj_obj)
                    issues.append(f"MISSING_SOUND_ALIAS:ignisshieldbreak")
            for lp in ("assets/cataclysm/lang/fr_fr.json", "assets/cataclysm/lang/pl_pl.json"):
                if lp in names:
                    orig = get_bytes(lp)
                    try:
                        json.loads(orig.decode("utf-8-sig"))
                    except Exception:
                        issues.append(f"BAD_JSON:{lp}")
                        updated_files[lp] = fix_lang_json_bytes(fname, lp, orig)

        elif fname == "Aquaculture-26.4-2.10.2.jar":
            lp = "assets/aquaculture/lang/ko_kr.json"
            if lp in names:
                orig = get_bytes(lp)
                try:
                    json.loads(orig.decode("utf-8-sig"))
                except Exception:
                    issues.append(f"BAD_JSON:{lp}")
                    updated_files[lp] = fix_lang_json_bytes(fname, lp, orig)

        elif fname == "incantation-0.10.6+26.4-neoforge.jar":
            pm = "pack.mcmeta"
            if pm in names:
                pm_obj = json.loads(get_bytes(pm).decode("utf-8-sig"))
                pack = pm_obj.get("pack", {})
                if pack.get("pack_format", 0) > 64 and ("min_format" not in pack or "max_format" not in pack):
                    pack["min_format"] = pack["pack_format"]
                    pack["max_format"] = pack["pack_format"]
                    updated_files[pm] = format_json(pm_obj)
                    issues.append("MISSING_PACK_MIN_MAX_FORMAT:incantation")

        elif fname == "mowziesmobs-26.4-1.8.2.jar":
            for mp in (
                "assets/mowziesmobs/models/item/spear_in_hand.json",
                "assets/mowziesmobs/models/item/wrought_axe_in_hand.json",
            ):
                if mp in names:
                    mobj = json.loads(get_bytes(mp).decode("utf-8-sig"))
                    tex = mobj.get("textures")
                    if isinstance(tex, dict) and tex and "particle" not in tex:
                        first_key = next(iter(tex.keys()))
                        tex["particle"] = f"#{first_key}"
                        updated_files[mp] = format_json(mobj)
                        issues.append(f"MISSING_PARTICLE:{mp}")

        elif fname == "aquaculturedelight-26.4-1.2.0.jar":
            for suffix in ("", "_1", "_2", "_3", "_4", "_5", "_6", "_7"):
                ip = f"assets/aquaculturedelight/items/fish_roll_medley{suffix}.json"
                mp = f"assets/aquaculturedelight/models/item/fish_roll_medley{suffix}.json"
                if ip not in names and mp in names:
                    issues.append(f"MISSING_ITEM_DEF:{ip}")
                    extra_files[ip] = format_json({
                        "model": {
                            "type": "minecraft:model",
                            "model": f"aquaculturedelight:item/fish_roll_medley{suffix}",
                        }
                    })

        if not apply_mode:
            return issues

        # Apply mode: rewrite jar only if something needs changing
        if not issues:
            return []

        tmp = jar_path.with_suffix(".jar.b6res.tmp")
        with zipfile.ZipFile(tmp, "w") as zout:
            for info in entries_list:
                n = info.filename
                if n in delete_files:
                    continue
                if n.upper().startswith("META-INF/") and n.lower().endswith(SIG_EXTS):
                    continue
                data = updated_files.get(n, zin.read(n))
                if n == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                elif n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    data, _ = patch_jij_bytes(data)
                elif "mixin" in n.lower() and n.endswith(".json"):
                    obj = json.loads(data.decode("utf-8-sig"))
                    rm = obj.get("refmap")
                    if isinstance(rm, str) and rm not in names:
                        del obj["refmap"]
                    if fname == "irons_spellbooks-26.4-3.16.4.jar" and n == "irons_spellbooks.mixins.json":
                        mixins = obj.setdefault("mixins", [])
                        if "LecternBlockEntityUpdateMixin" not in mixins:
                            mixins.append("LecternBlockEntityUpdateMixin")
                    data = format_json(obj)
                zi = zipfile.ZipInfo(n, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

            for ep, eb in sorted(extra_files.items()):
                if ep not in names:
                    zi = zipfile.ZipInfo(ep, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, eb)

    os.replace(tmp, jar_path)
    print(f"Patched resources in {fname} ({len(issues)} item(s))")
    return issues


def collect_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            jars.extend(p / name for name in BATCH6_JARS if (p / name).is_file())
        elif p.is_file() and p.name in BATCH6_SET:
            jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch 6 (39 Magic, Bosses, Mobs, Biomes & RPG jars) patcher and verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods directory or Batch 6 jar(s) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify all 39 Batch 6 jars in mods directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_jars(args.apply)
        if not jars:
            print("No Batch 6 jars found.", file=sys.stderr)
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
    for name in BATCH6_JARS:
        jp = mods_dir / name
        if not jp.is_file():
            print(f"MISSING_BATCH6_JAR: {name}")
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
        res_issues = process_jar_resources(jp, apply_mode=False)
        for iss in res_issues:
            print(f"RES_ISSUE: {jp.name} :: {iss}")
        problems += len(res_issues)

    print(f"Checked {len(jars)} Batch 6 jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
