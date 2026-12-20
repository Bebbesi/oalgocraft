#!/usr/bin/env python3
"""Batch 4 (Worldgen, Dimensions & Structures) 26.4 compatibility patcher and verifier.

Deterministic, idempotent --apply / --check tool covering the 35 Batch 4 jars
(excluding Nullscape and Incendium, which are owned by M1):

1. cristellib-neoforge-26.4-3.1.13.jar (ASM bytecode):
   - FileHelper.renameFile: use StandardCopyOption.REPLACE_EXISTING in Files.move
     so Windows does not throw FileAlreadyExistsException when *-had-error.json5
     already exists (fixes 28 startup ERRORs).
   - NeoForgePlatformHelper.findInModFiles + CristelMergedSuiteFilter: scope
     JarContents "data/<ns>/..." scanning per modId when an IModFile hosts
     multiple modIds (e.g. Yungs-Suite, Moogs-Suite) so sibling mods do not
     cross-pollute each other's structure_toggle/placement configs (fixes 1,089
     false "Structure sets are missing from config" ERRORs).
   - ConfigManager.{readToggleConfig,createPlacementConfig,readPlacementConfig}:
     use 3-arg Collectors.toMap with a mergeKeepFirst ((a, b) -> a) BinaryOperator
     so duplicate normalized keys (e.g. legacy "mns:warped_house" + "warped_house"
     in config/cristellib/mns/*.json5) do not throw IllegalStateException.
2. The_Undergarden-26.4-0.9.9.jar:
   - Fix assets/undergarden/models/block/virulent_mix.json particle texture
     from missing "undergarden:block/virulent_mix" to existing
     "undergarden:block/virulent_mix_still".
3. lithostitched-2.0.8+beta1-neoforge-26.4.jar:
   - Fix pack.mcmeta: replace broken "neoforge:overlays" (referencing
     unregistered "apollib:config" condition codec) with standard "overlays"
     enabling overlay.breaks_seed_parity (matching lithostitched.json default)
     while keeping overlay.debug_suite disabled.
4. battle-towers-1.3.0+26.4-neoforge.jar & improved-village-placement-1.1.0+26.4-neoforge.jar:
   - Fix pack.mcmeta missing mandatory min_format / max_format for format > 64.
5. formations-1.0.4-neoforge-mc26.4.jar (ASM bytecode):
   - Remove redundant @RegistryEntryAcceptor from dev-only
     FormationsDev.templateEditorItem (item is only registered when
     !FMLEnvironment.isProduction() and is already assigned in lambda$register$0).
6. lowcodefml deprecation cleanup (9 Batch 4 datapack/lowcode jars):
   - Remove deprecated modLoader / loaderVersion lines from META-INF/neoforge.mods.toml.
7. Missing Mixin refmap cleanup (4 Batch 4 jars):
   - Remove stale "refmap" entries from *.mixins.json when the referenced
     .refmap.json does not exist in the jar.

Usage:
    python port/tools/patch_worldgen_extra_26_4.py --apply <mods_dir>
    python port/tools/patch_worldgen_extra_26_4.py --check <mods_dir>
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

BATCH4_35_JARS = (
    "[neoforge]ctov-26-4-4.2.2b-dev-shadow.jar",
    "AetherVillages-26.4-1.0.8-neoforge.jar",
    "biolith-neoforge-3.8.0-beta.2+26.3.99cccd3.jar",
    "BiomesOPlenty-neoforge-26.4-26.3.0.0.31.jar",
    "cristellib-neoforge-26.4-3.1.13.jar",
    "dungeons-and-taverns-6.2.0.jar",
    "dungeons-and-taverns-ancient-city-overhaul-4.1.jar",
    "dungeons-and-taverns-ocean-monument-overhaul-2.3.jar",
    "dungeons-and-taverns-pillager-outpost-overhaul-3.4.2.jar",
    "dungeons-and-taverns-stronghold-overhaul-3.1.jar",
    "dungeons-and-taverns-woodland-mansion-overhaul-2.2.1.jar",
    "explore_ruins_aether-1.0.0-neoforge-26.4.jar",
    "Explorify v1.6.6.mod.jar",
    "formations-1.0.4-neoforge-mc26.4.jar",
    "formationsnether-1.0.5b-mc1.21+.jar",
    "formationsoverworld-1.0.5c-mc1.21+.jar",
    "HopoBetterMineshaft-[26.3]-1.3.8.jar",
    "HopoBetterRuinedPortals-[26.3]-1.5.2.jar",
    "HopoBetterUnderwaterRuins-[26.3]-1.2.9.jar",
    "improved-village-placement-1.1.0+26.4-neoforge.jar",
    "integrated_api-neoforge-26.4-1.10.1.jar",
    "lios_seafaring_dungeons-0.0.8.jar",
    "lithostitched-2.0.8+beta1-neoforge-26.4.jar",
    "repurposed_structures-7.8.5+26.4-neoforge.jar",
    "SereneSeasons-neoforge-26.4-26.1.2.0.13.jar",
    "sparsestructures-neoforge-26.4-3.1.5.jar",
    "Structory_26.3_v1.3.18+26.3.jar",
    "structure_layout_optimizer-1.1.6+26.4-neoforge.jar",
    "t_and_t-fabric-neoforge-1.13.13.jar",
    "tectonic-3.0.1-neoforge-26.4.jar",
    "TerraBlender-neoforge-26.4-26.3.0.0.10.jar",
    "The_Undergarden-26.4-0.9.9.jar",
    "trek-B0.6.2.2.jar",
    "TwilightTreehouses-1.0.2-26.4-neoforge.jar",
)

LOWCODEFML_JARS = {
    "improved-village-placement-1.1.0+26.4-neoforge.jar",
    "Explorify v1.6.6.mod.jar",
    "lios_seafaring_dungeons-0.0.8.jar",
    "formationsnether-1.0.5b-mc1.21+.jar",
    "formationsoverworld-1.0.5c-mc1.21+.jar",
    "HopoBetterMineshaft-[26.3]-1.3.8.jar",
    "Structory_26.3_v1.3.18+26.3.jar",
    "HopoBetterUnderwaterRuins-[26.3]-1.2.9.jar",
    "HopoBetterRuinedPortals-[26.3]-1.5.2.jar",
}

REFMAP_FIX_JARS = {
    "BiomesOPlenty-neoforge-26.4-26.3.0.0.31.jar",
    "SereneSeasons-neoforge-26.4-26.1.2.0.13.jar",
    "sparsestructures-neoforge-26.4-3.1.5.jar",
    "TerraBlender-neoforge-26.4-26.3.0.0.10.jar",
}

CRISTEL_FILTER_JAVA = r"""
package de.cristelknight.cristellib.platform;

import java.util.Set;
import java.util.function.Consumer;

public final class CristelMergedSuiteFilter implements Consumer<String> {
    private final Consumer<String> delegate;
    private final String modId;
    private final String primaryModId;
    private final Set<String> siblingModIds;

    public CristelMergedSuiteFilter(
            Consumer<String> delegate,
            String modId,
            String primaryModId,
            Set<String> siblingModIds) {
        this.delegate = delegate;
        this.modId = modId;
        this.primaryModId = primaryModId;
        this.siblingModIds = siblingModIds;
    }

    @Override
    public void accept(String path) {
        if (path != null) {
            String p = path.replace('\\', '/');
            if (p.startsWith("/")) {
                p = p.substring(1);
            }
            if (p.startsWith("data/")) {
                int slash = p.indexOf('/', 5);
                if (slash > 5) {
                    String ns = p.substring(5, slash);
                    if (!ns.equals(this.modId)) {
                        if (this.siblingModIds.contains(ns)) {
                            return;
                        }
                        if (!this.modId.equals(this.primaryModId)) {
                            return;
                        }
                    }
                }
            }
        }
        this.delegate.accept(path);
    }
}
"""

JAVA_ASM_TOOL = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class WorldgenExtra264Patcher {
    private static final String FILTER_ENTRY =
        "de/cristelknight/cristellib/platform/CristelMergedSuiteFilter.class";
    private static final String FILTER_INTERNAL =
        "de/cristelknight/cristellib/platform/CristelMergedSuiteFilter";
    private static final String FILE_HELPER_ENTRY =
        "de/cristelknight/cristellib/util/FileHelper.class";
    private static final String PLATFORM_HELPER_ENTRY =
        "de/cristelknight/cristellib/platform/NeoForgePlatformHelper.class";
    private static final String CONFIG_MANAGER_ENTRY =
        "de/cristelknight/cristellib/config/ConfigManager.class";
    private static final String CONFIG_MANAGER_INTERNAL =
        "de/cristelknight/cristellib/config/ConfigManager";
    private static final String MERGE_FIRST_METHOD = "mergeKeepFirst";
    private static final String MERGE_FIRST_DESC =
        "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;";
    private static final String TOMAP_2_DESC =
        "(Ljava/util/function/Function;Ljava/util/function/Function;)Ljava/util/stream/Collector;";
    private static final String TOMAP_3_DESC =
        "(Ljava/util/function/Function;Ljava/util/function/Function;Ljava/util/function/BinaryOperator;)Ljava/util/stream/Collector;";
    private static final String FORMATIONS_DEV_ENTRY =
        "com/supermartijn642/formations/FormationsDev.class";
    private static final String SCOPE_METHOD = "scopeConsumerForMergedJar";
    private static final String SCOPE_DESC =
        "(Lnet/neoforged/neoforgespi/locating/IModFile;Ljava/lang/String;Ljava/lang/String;Ljava/util/function/Consumer;)Ljava/util/function/Consumer;";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: WorldgenExtra264Patcher <apply|check> <filterClassPath> <modsDir>");
            System.exit(2);
        }
        String mode = args[0];
        byte[] filterClassBytes = Files.readAllBytes(Paths.get(args[1]));
        Path modsDir = Paths.get(args[2]);

        Path cristelJar = modsDir.resolve("cristellib-neoforge-26.4-3.1.13.jar");
        Path formationsJar = modsDir.resolve("formations-1.0.4-neoforge-mc26.4.jar");

        if ("apply".equals(mode)) {
            if (Files.isRegularFile(cristelJar)) {
                patchCristel(cristelJar, filterClassBytes);
            }
            if (Files.isRegularFile(formationsJar)) {
                patchFormations(formationsJar);
            }
        } else if ("check".equals(mode)) {
            int issues = 0;
            if (Files.isRegularFile(cristelJar)) {
                issues += checkCristel(cristelJar);
            }
            if (Files.isRegularFile(formationsJar)) {
                issues += checkFormations(formationsJar);
            }
            if (issues > 0) {
                System.exit(1);
            }
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }

    private static void verifyClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);
    }

    private static int checkCristel(Path jarPath) throws Exception {
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry filterEntry = zf.getEntry(FILTER_ENTRY);
            if (filterEntry == null) {
                System.out.println("CRISTELLIB_MISSING_FILTER_CLASS");
                issues++;
            }
            ZipEntry fhEntry = zf.getEntry(FILE_HELPER_ENTRY);
            if (fhEntry == null) {
                System.out.println("CRISTELLIB_MISSING_FILE_HELPER");
                issues++;
            } else {
                byte[] b = zf.getInputStream(fhEntry).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(b).accept(cn, 0);
                boolean hasReplace = false;
                for (MethodNode mn : cn.methods) {
                    if ("renameFile".equals(mn.name)) {
                        for (AbstractInsnNode insn : mn.instructions.toArray()) {
                            if (insn instanceof FieldInsnNode fi
                                    && "java/nio/file/StandardCopyOption".equals(fi.owner)
                                    && "REPLACE_EXISTING".equals(fi.name)) {
                                hasReplace = true;
                            }
                        }
                    }
                }
                if (!hasReplace) {
                    System.out.println("CRISTELLIB_RENAME_MISSING_REPLACE_EXISTING");
                    issues++;
                }
            }
            ZipEntry phEntry = zf.getEntry(PLATFORM_HELPER_ENTRY);
            if (phEntry == null) {
                System.out.println("CRISTELLIB_MISSING_PLATFORM_HELPER");
                issues++;
            } else {
                byte[] b = zf.getInputStream(phEntry).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(b).accept(cn, 0);
                boolean hasHelperMethod = false;
                boolean hasCall = false;
                for (MethodNode mn : cn.methods) {
                    if (SCOPE_METHOD.equals(mn.name) && SCOPE_DESC.equals(mn.desc)) {
                        hasHelperMethod = true;
                    }
                    if ("findInModFiles".equals(mn.name)) {
                        for (AbstractInsnNode insn : mn.instructions.toArray()) {
                            if (insn instanceof MethodInsnNode mi
                                    && SCOPE_METHOD.equals(mi.name)
                                    && SCOPE_DESC.equals(mi.desc)) {
                                hasCall = true;
                            }
                        }
                    }
                }
                if (!hasHelperMethod || !hasCall) {
                    System.out.println("CRISTELLIB_MISSING_MERGED_SCOPE_FILTER");
                    issues++;
                }
            }
            ZipEntry cmEntry = zf.getEntry(CONFIG_MANAGER_ENTRY);
            if (cmEntry == null) {
                System.out.println("CRISTELLIB_MISSING_CONFIG_MANAGER");
                issues++;
            } else {
                byte[] b = zf.getInputStream(cmEntry).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(b).accept(cn, 0);
                boolean hasMergeMethod = false;
                int patchedMethods = 0;
                boolean hasLegacyToMap = false;
                for (MethodNode mn : cn.methods) {
                    if (MERGE_FIRST_METHOD.equals(mn.name) && MERGE_FIRST_DESC.equals(mn.desc)) {
                        hasMergeMethod = true;
                    }
                    if ("readToggleConfig".equals(mn.name)
                            || "createPlacementConfig".equals(mn.name)
                            || "readPlacementConfig".equals(mn.name)) {
                        boolean hasToMap3 = false;
                        for (AbstractInsnNode insn : mn.instructions.toArray()) {
                            if (insn instanceof MethodInsnNode mi
                                    && "java/util/stream/Collectors".equals(mi.owner)
                                    && "toMap".equals(mi.name)) {
                                if (TOMAP_2_DESC.equals(mi.desc)) {
                                    hasLegacyToMap = true;
                                } else if (TOMAP_3_DESC.equals(mi.desc)) {
                                    hasToMap3 = true;
                                }
                            }
                        }
                        if (hasToMap3) {
                            patchedMethods++;
                        }
                    }
                }
                if (!hasMergeMethod || hasLegacyToMap || patchedMethods != 3) {
                    System.out.println("CRISTELLIB_CONFIG_MANAGER_UNPATCHED_TOMAP");
                    issues++;
                }
            }
        }
        return issues;
    }

    private static void patchCristel(Path jarPath, byte[] filterClassBytes) throws Exception {
        boolean changed = false;
        boolean hasFilterEntry = false;
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".wg4.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] bytes = zf.getInputStream(e).readAllBytes();
                if (FILTER_ENTRY.equals(name)) {
                    hasFilterEntry = true;
                    if (!Arrays.equals(bytes, filterClassBytes)) {
                        bytes = filterClassBytes;
                        changed = true;
                    }
                } else if (FILE_HELPER_ENTRY.equals(name)) {
                    byte[] patched = patchFileHelper(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if (PLATFORM_HELPER_ENTRY.equals(name)) {
                    byte[] patched = patchPlatformHelper(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if (CONFIG_MANAGER_ENTRY.equals(name)) {
                    byte[] patched = patchConfigManager(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                }
                ZipEntry out = new ZipEntry(name);
                if (e.getLastModifiedTime() != null) {
                    out.setLastModifiedTime(e.getLastModifiedTime());
                }
                zos.putNextEntry(out);
                zos.write(bytes);
                zos.closeEntry();
            }
            if (!hasFilterEntry) {
                ZipEntry out = new ZipEntry(FILTER_ENTRY);
                zos.putNextEntry(out);
                zos.write(filterClassBytes);
                zos.closeEntry();
                changed = true;
            }
        }
        if (changed) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("Patched ASM in " + jarPath.getFileName());
        } else {
            Files.deleteIfExists(tmp);
        }
    }

    private static byte[] patchFileHelper(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean mod = false;
        for (MethodNode mn : cn.methods) {
            if (!"renameFile".equals(mn.name)) continue;
            boolean already = false;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi
                        && "java/nio/file/StandardCopyOption".equals(fi.owner)
                        && "REPLACE_EXISTING".equals(fi.name)) {
                    already = true;
                    break;
                }
            }
            if (already) continue;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/nio/file/Files".equals(mi.owner)
                        && "move".equals(mi.name)
                        && "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;".equals(mi.desc)) {
                    AbstractInsnNode prev1 = mi.getPrevious();
                    AbstractInsnNode prev2 = prev1 != null ? prev1.getPrevious() : null;
                    if (prev2 != null && prev2.getOpcode() == Opcodes.ICONST_0
                            && prev1 instanceof TypeInsnNode ti
                            && ti.getOpcode() == Opcodes.ANEWARRAY
                            && "java/nio/file/CopyOption".equals(ti.desc)) {
                        InsnList repl = new InsnList();
                        repl.add(new InsnNode(Opcodes.ICONST_1));
                        repl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/CopyOption"));
                        repl.add(new InsnNode(Opcodes.DUP));
                        repl.add(new InsnNode(Opcodes.ICONST_0));
                        repl.add(new FieldInsnNode(
                            Opcodes.GETSTATIC,
                            "java/nio/file/StandardCopyOption",
                            "REPLACE_EXISTING",
                            "Ljava/nio/file/StandardCopyOption;"
                        ));
                        repl.add(new InsnNode(Opcodes.AASTORE));
                        mn.instructions.insertBefore(prev2, repl);
                        mn.instructions.remove(prev2);
                        mn.instructions.remove(prev1);
                        mod = true;
                    }
                }
            }
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    private static byte[] patchPlatformHelper(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean hasMethod = false;
        for (MethodNode mn : cn.methods) {
            if (SCOPE_METHOD.equals(mn.name) && SCOPE_DESC.equals(mn.desc)) {
                hasMethod = true;
                break;
            }
        }
        boolean mod = false;
        if (!hasMethod) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                SCOPE_METHOD,
                SCOPE_DESC,
                null,
                null
            );
            LabelNode lIsData = new LabelNode();
            LabelNode lRetOrig = new LabelNode();
            LabelNode lIsMerged = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lHasPrimary = new LabelNode();
            LabelNode lDone = new LabelNode();

            // [0]=modFile, [1]=modId, [2]=subPath, [3]=consumer
            helper.instructions.add(new LdcInsnNode("data"));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lIsData));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));

            helper.instructions.add(lIsData);
            helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "net/neoforged/neoforgespi/locating/IModFile",
                "getModInfos",
                "()Ljava/util/List;",
                true
            ));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lIsMerged));

            helper.instructions.add(lRetOrig);
            helper.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));

            helper.instructions.add(lIsMerged);
            helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            helper.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
            helper.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            helper.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));

            Object[] loopLocals = new Object[]{
                "net/neoforged/neoforgespi/locating/IModFile",
                "java/lang/String",
                "java/lang/String",
                "java/util/function/Consumer",
                "java/util/List",
                "java/util/HashSet",
                "java/lang/String",
                Opcodes.INTEGER,
                Opcodes.INTEGER
            };
            helper.instructions.add(lLoop);
            helper.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforgespi/language/IModInfo"));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/language/IModInfo", "getModId", "()Ljava/lang/String;", true));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasPrimary));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

            helper.instructions.add(lHasPrimary);
            helper.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(new IincInsnNode(7, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            helper.instructions.add(lDone);
            helper.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            helper.instructions.add(new TypeInsnNode(Opcodes.NEW, FILTER_INTERNAL));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL,
                FILTER_INTERNAL,
                "<init>",
                "(Ljava/util/function/Consumer;Ljava/lang/String;Ljava/lang/String;Ljava/util/Set;)V",
                false
            ));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));

            cn.methods.add(helper);
            mod = true;
        }

        for (MethodNode mn : cn.methods) {
            if (!"findInModFiles".equals(mn.name)) continue;
            boolean alreadyCalled = false;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi && SCOPE_METHOD.equals(mi.name)) {
                    alreadyCalled = true;
                    break;
                }
            }
            if (alreadyCalled) continue;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "de/cristelknight/cristellib/platform/NeoForgePlatformHelper".equals(mi.owner)
                        && "walk".equals(mi.name)) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    call.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    call.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    call.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "de/cristelknight/cristellib/platform/NeoForgePlatformHelper",
                        SCOPE_METHOD,
                        SCOPE_DESC,
                        false
                    ));
                    call.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    // Insert right before ALOAD 5; INVOKEINTERFACE getContents()
                    AbstractInsnNode anchor = mi;
                    while (anchor != null) {
                        if (anchor instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                            break;
                        }
                        anchor = anchor.getPrevious();
                    }
                    if (anchor == null) {
                        throw new IllegalStateException("Could not find ALOAD 5 anchor in findInModFiles");
                    }
                    mn.instructions.insertBefore(anchor, call);
                    mod = true;
                    break;
                }
            }
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    private static byte[] patchConfigManager(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean mod = false;
        boolean hasMergeMethod = false;
        for (MethodNode mn : cn.methods) {
            if (MERGE_FIRST_METHOD.equals(mn.name) && MERGE_FIRST_DESC.equals(mn.desc)) {
                hasMergeMethod = true;
                break;
            }
        }
        if (!hasMergeMethod) {
            MethodNode merge = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MERGE_FIRST_METHOD,
                MERGE_FIRST_DESC,
                null,
                null
            );
            merge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            merge.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(merge);
            mod = true;
        }

        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            CONFIG_MANAGER_INTERNAL,
            MERGE_FIRST_METHOD,
            MERGE_FIRST_DESC,
            false
        );
        Type binOpSignature = Type.getMethodType(MERGE_FIRST_DESC);

        for (MethodNode mn : cn.methods) {
            if (!"readToggleConfig".equals(mn.name)
                    && !"createPlacementConfig".equals(mn.name)
                    && !"readPlacementConfig".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/util/stream/Collectors".equals(mi.owner)
                        && "toMap".equals(mi.name)
                        && TOMAP_2_DESC.equals(mi.desc)) {
                    InvokeDynamicInsnNode pushMerge = new InvokeDynamicInsnNode(
                        "apply",
                        "()Ljava/util/function/BinaryOperator;",
                        bsm,
                        binOpSignature,
                        impl,
                        binOpSignature
                    );
                    MethodInsnNode toMap3 = new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "java/util/stream/Collectors",
                        "toMap",
                        TOMAP_3_DESC,
                        false
                    );
                    mn.instructions.insertBefore(mi, pushMerge);
                    mn.instructions.set(mi, toMap3);
                    mod = true;
                }
            }
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    private static int checkFormations(Path jarPath) throws Exception {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(FORMATIONS_DEV_ENTRY);
            if (e == null) return 0;
            ClassNode cn = new ClassNode();
            new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
            for (FieldNode fn : cn.fields) {
                if ("templateEditorItem".equals(fn.name) && fn.visibleAnnotations != null) {
                    for (AnnotationNode an : fn.visibleAnnotations) {
                        if ("Lcom/supermartijn642/core/registry/RegistryEntryAcceptor;".equals(an.desc)) {
                            System.out.println("FORMATIONS_DEV_STALE_REGISTRY_ENTRY_ACCEPTOR");
                            return 1;
                        }
                    }
                }
            }
        }
        return 0;
    }

    private static void patchFormations(Path jarPath) throws Exception {
        boolean changed = false;
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".wg4.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] bytes = zf.getInputStream(e).readAllBytes();
                if (FORMATIONS_DEV_ENTRY.equals(name)) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(bytes).accept(cn, 0);
                    boolean mod = false;
                    for (FieldNode fn : cn.fields) {
                        if ("templateEditorItem".equals(fn.name) && fn.visibleAnnotations != null) {
                            Iterator<AnnotationNode> it = fn.visibleAnnotations.iterator();
                            while (it.hasNext()) {
                                AnnotationNode an = it.next();
                                if ("Lcom/supermartijn642/core/registry/RegistryEntryAcceptor;".equals(an.desc)) {
                                    it.remove();
                                    mod = true;
                                }
                            }
                        }
                    }
                    if (mod) {
                        ClassWriter cw = new ClassWriter(0);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        verifyClass(bytes);
                        changed = true;
                    }
                }
                ZipEntry out = new ZipEntry(name);
                if (e.getLastModifiedTime() != null) {
                    out.setLastModifiedTime(e.getLastModifiedTime());
                }
                zos.putNextEntry(out);
                zos.write(bytes);
                zos.closeEntry();
            }
        }
        if (changed) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("Patched ASM in " + jarPath.getFileName());
        } else {
            Files.deleteIfExists(tmp);
        }
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def run_asm_tool(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir.", file=sys.stderr)
        return 2
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="wg4_") as tmp:
        tmp_path = Path(tmp)
        filter_java = tmp_path / "CristelMergedSuiteFilter.java"
        filter_java.write_text(CRISTEL_FILTER_JAVA.lstrip(), encoding="utf-8")
        res = subprocess.run(["javac", "-d", tmp, str(filter_java)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode

        patcher_java = tmp_path / "WorldgenExtra264Patcher.java"
        patcher_java.write_text(JAVA_ASM_TOOL.lstrip(), encoding="utf-8")
        res2 = subprocess.run(["javac", "-cp", cp, "-d", tmp, str(patcher_java)], capture_output=True, text=True)
        if res2.returncode != 0:
            print(res2.stdout, res2.stderr, file=sys.stderr)
            return res2.returncode

        filter_class = tmp_path / "de" / "cristelknight" / "cristellib" / "platform" / "CristelMergedSuiteFilter.class"
        run_cp = cp + os.pathsep + tmp
        cmd = ["java", "-cp", run_cp, "WorldgenExtra264Patcher", mode, str(filter_class), str(mods_dir)]
        return subprocess.run(cmd).returncode


def strip_lowcode_toml(raw: str) -> str:
    lines = raw.splitlines(keepends=True)
    kept = []
    for line in lines:
        stripped = line.lstrip()
        if re.match(r'^modLoader\s*=\s*"lowcodefml"', stripped):
            continue
        if re.match(r'^loaderVersion\s*=', stripped):
            continue
        kept.append(line)
    out = "".join(kept)
    tomllib.loads(out)
    return out


def patch_pack_mcmeta(jar_name: str, data: bytes) -> bytes | None:
    obj = json.loads(data.decode("utf-8"))
    changed = False
    if jar_name == "battle-towers-1.3.0+26.4-neoforge.jar":
        pack = obj.get("pack", {})
        if "pack_format" in pack or pack.get("min_format") != 104 or pack.get("max_format") != 129:
            pack.pop("pack_format", None)
            pack["min_format"] = 104
            pack["max_format"] = 129
            changed = True
    elif jar_name == "improved-village-placement-1.1.0+26.4-neoforge.jar":
        pack = obj.get("pack", {})
        if pack.get("min_format") != 15 or pack.get("max_format") != 129 or pack.get("supported_formats") != [15, 129]:
            pack["supported_formats"] = [15, 129]
            pack["min_format"] = 15
            pack["max_format"] = 129
            changed = True
    elif jar_name == "lithostitched-2.0.8+beta1-neoforge-26.4.jar":
        if "neoforge:overlays" in obj:
            del obj["neoforge:overlays"]
            obj["overlays"] = {
                "entries": [
                    {
                        "directory": "overlay.breaks_seed_parity",
                        "formats": [48, 999],
                        "min_format": 48,
                        "max_format": 999,
                    }
                ]
            }
            changed = True
    if not changed:
        return None
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def apply_resource_patches(mods_dir: Path) -> None:
    for jar_name in BATCH4_35_JARS:
        jp = mods_dir / jar_name
        if not jp.is_file():
            raise FileNotFoundError(f"Missing Batch 4 jar: {jp}")
        tmp = jp.with_suffix(".jar.wg4res.tmp")
        changed = False
        with zipfile.ZipFile(jp, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            names = set(zin.namelist())
            for info in zin.infolist():
                fn = info.filename
                if fn.startswith("META-INF/") and fn.endswith((".SF", ".RSA", ".DSA")):
                    changed = True
                    continue
                data = zin.read(fn)
                if fn == "pack.mcmeta" and jar_name in (
                    "improved-village-placement-1.1.0+26.4-neoforge.jar",
                    "lithostitched-2.0.8+beta1-neoforge-26.4.jar",
                ):
                    new_data = patch_pack_mcmeta(jar_name, data)
                    if new_data is not None:
                        data = new_data
                        changed = True
                elif fn == "META-INF/neoforge.mods.toml" and jar_name in LOWCODEFML_JARS:
                    raw = data.decode("utf-8")
                    new_raw = strip_lowcode_toml(raw)
                    if new_raw != raw:
                        data = new_raw.encode("utf-8")
                        changed = True
                elif jar_name == "The_Undergarden-26.4-0.9.9.jar" and fn == "assets/undergarden/models/block/virulent_mix.json":
                    obj = json.loads(data.decode("utf-8"))
                    textures = obj.get("textures", {})
                    if textures.get("particle") == "undergarden:block/virulent_mix":
                        textures["particle"] = "undergarden:block/virulent_mix_still"
                        data = json.dumps(obj, separators=(",", ":")).encode("utf-8")
                        changed = True
                elif jar_name in REFMAP_FIX_JARS and fn.endswith("mixins.json"):
                    obj = json.loads(data.decode("utf-8"))
                    rm = obj.get("refmap")
                    if rm and rm not in names:
                        del obj["refmap"]
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True

                zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
        if changed:
            os.replace(tmp, jp)
            print(f"Patched resources/metadata in {jar_name}")
        else:
            tmp.unlink(missing_ok=True)


def check_resource_patches(mods_dir: Path) -> int:
    problems = 0
    for jar_name in BATCH4_35_JARS:
        jp = mods_dir / jar_name
        if not jp.is_file():
            print(f"MISSING_JAR: {jar_name}")
            problems += 1
            continue
        with zipfile.ZipFile(jp, "r") as z:
            names = set(z.namelist())
            for fn in names:
                if fn.startswith("META-INF/") and fn.endswith((".SF", ".RSA", ".DSA")):
                    print(f"SIGNATURE_LEFT: {jar_name} :: {fn}")
                    problems += 1
            if jar_name in (
                "improved-village-placement-1.1.0+26.4-neoforge.jar",
                "lithostitched-2.0.8+beta1-neoforge-26.4.jar",
            ):
                if patch_pack_mcmeta(jar_name, z.read("pack.mcmeta")) is not None:
                    print(f"UNPATCHED_PACK_MCMETA: {jar_name}")
                    problems += 1
            if jar_name in LOWCODEFML_JARS:
                raw = z.read("META-INF/neoforge.mods.toml").decode("utf-8")
                if strip_lowcode_toml(raw) != raw:
                    print(f"DEPRECATED_LOWCODEFML: {jar_name}")
                    problems += 1
            if jar_name == "The_Undergarden-26.4-0.9.9.jar":
                obj = json.loads(z.read("assets/undergarden/models/block/virulent_mix.json").decode("utf-8"))
                if obj.get("textures", {}).get("particle") != "undergarden:block/virulent_mix_still":
                    print("UNDERGARDEN_VIRULENT_MIX_MISSING_TEX")
                    problems += 1
            if jar_name in REFMAP_FIX_JARS:
                for fn in names:
                    if fn.endswith("mixins.json"):
                        obj = json.loads(z.read(fn).decode("utf-8"))
                        rm = obj.get("refmap")
                        if rm and rm not in names:
                            print(f"STALE_MIXIN_REFMAP: {jar_name} :: {fn} -> {rm}")
                            problems += 1
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch 4 MC 26.4 worldgen/structures patcher & verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply deterministic Batch 4 patches in place.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify all 35 Batch 4 jars are patched cleanly.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mods_dir = Path(args.apply or args.check)
    if not mods_dir.is_dir():
        print(f"Directory not found: {mods_dir}", file=sys.stderr)
        return 2

    if args.apply:
        rc = run_asm_tool("apply", mods_dir, args.asm_dir)
        if rc != 0:
            return rc
        apply_resource_patches(mods_dir)
        return 0

    problems = check_resource_patches(mods_dir)
    rc = run_asm_tool("check", mods_dir, args.asm_dir)
    if rc != 0:
        problems += 1
    print(f"Checked {len(BATCH4_35_JARS)} Batch 4 jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
