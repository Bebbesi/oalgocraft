#!/usr/bin/env python3
"""Batch 3 (82 Core Libraries, APIs, Configs & Performance jars) patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta:
1. architectury-neoforge-23.2.3.jar:
   - Adds MappedRegistryAccessor Mixin (@Accessor("frozen") on MappedRegistry)
   - Synchronizes ClientRegistryEntries.register/event and adds registerLate(...)
     so late BlockEntityRendererRegistry / MenuScreenRegistry registrations during
     FMLClientSetupEvent (e.g. [Let's Do] mods & letsdo-foundation WoodClient) succeed
     cleanly without dropping renderers/screens or spamming 52 WARNs.
2. blueprint-26.4-8.2.6.jar:
   - Patches CreativeModeTabContentsPopulator$Entry (lambda$ofID$0, lambda$ofID$1,
     lambda$modLoaded$0) via ASM to guard Items.AIR/null and match stack.getItem()
     directly without throwing UnsupportedOperationException("Ingredient can't contain air").
3. redirected-2.0.1+26.4-neoforge.jar:
   - Updates MixinPlugin.shouldApplyMixin to skip PistonBaseBlockMixin &
     PistonStructureResolverMixin when lithium is loaded (eliminates 3 @Redirect WARNs).
3. lithium-neoforge-0.27.0+mc26.4.jar:
   - Fixes FlowingFluidMixin.canPassThrough visibility from private -> protected
     (eliminates static binding violation WARN).
4. moonlight-26.1.2-4.4.3-neoforge.jar:
   - Guards null Item / null bucket ResourceKey in SoftFluid.afterInit(),
     FluidContainerList.add(...), FluidContainerList$Category.addItem(...), and
     FoodProvider.create(...) so bucketless fluids (e.g. deep_aether:poison_fluid)
     never insert null into FluidContainerList$Category.filled and crash
     RegistrySynchronization with "Unregistered holder ... Direct{null}".
5. ferritecore-9.0.0-neoforge.jar (+ any signed Batch 3 jar):
   - Strips stale JAR signature files (META-INF/*.SF, *.RSA, *.DSA, *.EC) and
     per-entry digest blocks from META-INF/MANIFEST.MF.
5. ZeroCore2-26.4-2.4.21.jar:
   - Resolves Git merge conflict in assets/zerocore/lang/it_it.json
   - Moves assets/zerocore/GUI Theme file.md -> META-INF/GUI_Theme_file.md
   - Removes 3 dangling META-INF/services/* definitions referencing absent compat classes.
6. Mantle-26.4-1.11-port.5.jar:
   - Quotes unquoted hex literal in assets/mantle/books/test/appearance.json (0x228b22 -> "0x228b22").
7. mysterious_mountain_lib-1.3.16-1.21.1.jar:
   - Fixes sounds.json namespace mmlib:presented_by_zaia -> mysterious_mountain_lib:presented_by_zaia.
8. Jade-mc26.4-NeoForge-26.4.1.jar:
   - Moves assets/jade/lang/README.txt -> META-INF/jade_lang_README.txt.
9. rhino-2101.2.8-local.1797283071.jar:
   - Removes deprecated modLoader="lowcodefml" and loaderVersion="[2,)" from META-INF/neoforge.mods.toml.
10. Dead refmap cleanup across Batch 3 jars:
   - Removes "refmap" from *.mixins.json when the referenced *.refmap.json does not exist in the jar.

Usage:
    python port/tools/patch_libs_26_4.py --apply <mods_dir_or_jar>... [--store-classes]
    python port/tools/patch_libs_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths as find_asm_jars

BATCH3_JARS = (
    "AI-Improvements-26.4-0.5.5.jar",
    "almostunified-neoforge-26.4-0.0.0.jar",
    "alternate_current-mc26.4-1.9.0.jar",
    "apollib-1.1.6-neoforge-26.4.jar",
    "architectury-neoforge-23.2.3.jar",
    "athena-4.9.0.jar",
    "azurelib-neo-26.4-4.1.12.jar",
    "BadOptimizations-3.0.2-26.1-4.jar",
    "baguettelib-26.4-NeoForge-2.0.8.jar",
    "balm-neoforge-26.4-26.4.0.3.jar",
    "blueprint-26.4-8.2.6.jar",
    "catnip-neoforge-1.0.99999+mc26.4.jar",
    "CerbonsAPI-NeoForge-26.4-1.5.0+mc26.4-neoforge.jar",
    "citadel-26.4-2.7.1.jar",
    "cloth-config-neoforge-26.4.173.jar",
    "codecui-26.4-1.4.12-neoforge.jar",
    "codxlib-1.6.1-neoforge+26.4.jar",
    "collective-26.4.0-8.98.jar",
    "CreativeCore_NEOFORGE_v2.14.26_mc26.4.jar",
    "curios-neoforge-18.0.0-beta.2+26.4.jar",
    "delightlib-26.05.01-26.4-neoforge.jar",
    "deuf-26.1-1.0.jar",
    "endercore-1.0.0.0-port-26.4+51b5c4ad37.jar",
    "entityculling-neoforge-1.12.3-mc26.4.jar",
    "ferritecore-9.0.0-neoforge.jar",
    "flywheel-neoforge-1.0.7-mc26.4.jar",
    "forgeendertech-26.4.0.0-neoforge-build.0094.jar",
    "fusion-1.3.17-neoforge-mc26.4.jar",
    "fzzy_config-0.7.7+26.4+neoforge.jar",
    "geckolib-neoforge-26.4-5.6-alpha-1.jar",
    "GlitchCore-neoforge-26.4-26.3.0.0.6.jar",
    "guideme-26.4.1-alpha.jar",
    "hapi-neoforge-26.4-1.2.1.jar",
    "ImmediatelyFast-NeoForge-1.18.0+26.4.jar",
    "irons_lib-26.4-2.4.0.jar",
    "Jade-mc26.4-NeoForge-26.4.1.jar",
    "jamlib-neoforge-2.3.3-26.4.x.jar",
    "jei-26.4-neoforge-32.4.0.8.jar",
    "khazodacore-neoforge-1.0.4+26.4.jar",
    "konkrete_neoforge_1.11.2_MC_26.4.jar",
    "kotlinforforge-6.6.0-all.jar",
    "kubejs-neoforge-26.4-8.0.6.jar",
    "letsdo-foundation-neoforge-26.4-1.1.0.jar",
    "lionfishapi-26.4-3.1.jar",
    "lithium-neoforge-0.27.0+mc26.4.jar",
    "lmft-1.1.2+26.1.2.jar",
    "Mantle-26.4-1.11-port.5.jar",
    "marieslib-0.1.2-beta.3.jar",
    "melody_neoforge_1.0.18_MC_26.4.jar",
    "mezz_config-26.4-neoforge-0.7.4-standalone.jar",
    "modonomicon-26.4-neoforge-2.28.1.jar",
    "moonlight-26.1.2-4.4.3-neoforge.jar",
    "mysterious_mountain_lib-1.3.16-1.21.1.jar",
    "nanite-library-neoforge-26.4.0.1.jar",
    "noisium-neoforge-26.4-2.8.5+mc26.4-neoforge.jar",
    "PacketFixer-neoforge-3.3.7.jar",
    "particle_core-0.3.3+26.4+neoforge.jar",
    "Patchouli-26.4-94-NEOFORGE.jar",
    "Platform-neoforge-26.4-1.4.0.2640.1.jar",
    "player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar",
    "PlayerAnimationLib-1.3.1+mc.26.x-26.4-neoforge.jar",
    "ponder-neoforge-1.0.99999+mc26.4.jar",
    "redirected-2.0.1+26.4-neoforge.jar",
    "reeses-sodium-options-neoforge-2.2.9+mc26.4.jar",
    "Registrate-MC26.4-1.6.0+nknown.jar",
    "ResourcefulConfig-7.0.0.jar",
    "ResourcefulLib-7.0.0.jar",
    "rhino-2101.2.8-local.1797283071.jar",
    "Searchables-neoforge-26.4-1.0.1.jar",
    "servercore-neoforge-1.6.0+26.4.jar",
    "smartbrainlib-neoforge-26.4-2.0.3.jar",
    "sodium-extra-neoforge-0.9.9+mc26.4.jar",
    "sodium-neoforge-0.9.4+mc26.4.jar",
    "spark-1.10.201-neoforge.jar",
    "supermartijn642configlib-1.1.8-neoforge-mc26.4.jar",
    "supermartijn642corelib-1.1.28.1-neoforge-mc26.4.jar",
    "trimmed-neoforge-26.4-4.0.1+mc26.4-neoforge.jar",
    "txnilib-2.1.0+26.4-neoforge.jar",
    "valhelsia_core-neoforge-26.4-1.1.7.jar",
    "yet_another_config_lib_v3-3.9.12+26.4-neoforge.jar",
    "ZeroCore2-26.4-2.4.21.jar",
    "Zeta-26.4-1.1-41.jar",
)

BATCH3_SET = set(BATCH3_JARS)

JAVA_ASM_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Batch3AsmPatcher {
    private static final String ARCH_CRE = "dev/architectury/registry/client/neoforge/ClientRegistryEntries.class";
    private static final String ARCH_CRE_ENTRY = "dev/architectury/registry/client/neoforge/ClientRegistryEntries$Entry.class";
    private static final String ARCH_CRE_INTERNAL = "dev/architectury/registry/client/neoforge/ClientRegistryEntries";
    private static final String ARCH_ACCESSOR = "dev/architectury/mixin/neoforge/client/MappedRegistryAccessor.class";
    private static final String ARCH_ACCESSOR_INTERNAL = "dev/architectury/mixin/neoforge/client/MappedRegistryAccessor";
    private static final String DEL_BER = "dev/architectury/registry/client/neoforge/ClientRegistryEntries$DelegatingBerProvider";
    private static final String DEL_SCREEN = "dev/architectury/registry/client/neoforge/ClientRegistryEntries$DelegatingScreenConstructor";
    private static final String DEL_ENTITY = "dev/architectury/registry/client/neoforge/ClientRegistryEntries$DelegatingEntityProvider";
    private static final String DEL_PARTICLE = "dev/architectury/registry/client/neoforge/ClientRegistryEntries$DelegatingParticleProvider";
    private static final String BLUEPRINT_POPULATOR_ENTRY = "com/teamabnormals/blueprint/core/util/item/CreativeModeTabContentsPopulator$Entry.class";
    private static final String BLUEPRINT_POPULATOR_INTERNAL = "com/teamabnormals/blueprint/core/util/item/CreativeModeTabContentsPopulator$Entry";
    private static final String REDIRECTED_PLUGIN = "toni/redirected/mixin/MixinPlugin.class";
    private static final String LITHIUM_FLUID_MIXIN = "net/caffeinemc/mods/lithium/mixin/block/fluid/flow/FlowingFluidMixin.class";
    private static final String ML_SOFT_FLUID = "net/mehvahdjukaar/moonlight/api/fluids/SoftFluid.class";
    private static final String ML_CONTAINER_LIST = "net/mehvahdjukaar/moonlight/api/fluids/FluidContainerList.class";
    private static final String ML_CONTAINER_CAT = "net/mehvahdjukaar/moonlight/api/fluids/FluidContainerList$Category.class";
    private static final String ML_FOOD_PROVIDER = "net/mehvahdjukaar/moonlight/api/fluids/FoodProvider.class";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Batch3AsmPatcher <apply|check> <jar>...");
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

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if ("architectury-neoforge-23.2.3.jar".equals(fname)) {
                for (String req : new String[]{
                        ARCH_ACCESSOR,
                        DEL_BER + ".class",
                        DEL_SCREEN + ".class",
                        DEL_ENTITY + ".class",
                        DEL_PARTICLE + ".class"
                }) {
                    if (zf.getEntry(req) == null) {
                        System.out.println("MISSING_ARCH_CLASS: " + fname + " :: " + req);
                        issues++;
                    }
                }
                ZipEntry cre = zf.getEntry(ARCH_CRE);
                if (cre == null) {
                    System.out.println("MISSING_ARCH_CRE: " + fname);
                    issues++;
                } else {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(cre).readAllBytes()).accept(cn, 0);
                    boolean hasRegisterLate = false;
                    boolean hasWrapUnique = false;
                    boolean registerSync = false;
                    boolean lateCallsWrap = false;
                    for (MethodNode mn : cn.methods) {
                        if ("registerLate".equals(mn.name)) {
                            hasRegisterLate = true;
                            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                if (insn instanceof MethodInsnNode mi && "wrapUnique".equals(mi.name)) {
                                    lateCallsWrap = true;
                                }
                            }
                        }
                        if ("wrapUnique".equals(mn.name)) hasWrapUnique = true;
                        if ("register".equals(mn.name)) registerSync = (mn.access & Opcodes.ACC_SYNCHRONIZED) != 0;
                    }
                    if (!hasRegisterLate || !hasWrapUnique || !registerSync || !lateCallsWrap) {
                        System.out.println("UNPATCHED_ARCH_CRE: " + fname + " hasRegisterLate=" + hasRegisterLate
                                + " hasWrapUnique=" + hasWrapUnique + " sync=" + registerSync + " lateCallsWrap=" + lateCallsWrap);
                        issues++;
                    }
                }
                ZipEntry creEntry = zf.getEntry(ARCH_CRE_ENTRY);
                if (creEntry != null) {
                    byte[] eb = zf.getInputStream(creEntry).readAllBytes();
                    if (!new String(eb, StandardCharsets.ISO_8859_1).contains("wrapUnique")) {
                        System.out.println("UNPATCHED_ARCH_CRE_ENTRY: " + fname);
                        issues++;
                    }
                }
            } else if ("blueprint-26.4-8.2.6.jar".equals(fname)) {
                ZipEntry e = zf.getEntry(BLUEPRINT_POPULATOR_ENTRY);
                if (e == null) {
                    System.out.println("MISSING_BLUEPRINT_ENTRY: " + fname);
                    issues++;
                } else {
                    byte[] b = zf.getInputStream(e).readAllBytes();
                    if (!new String(b, StandardCharsets.ISO_8859_1).contains("safeMatchesItemLike")) {
                        System.out.println("UNPATCHED_BLUEPRINT_POPULATOR: " + fname);
                        issues++;
                    }
                }
            } else if ("redirected-2.0.1+26.4-neoforge.jar".equals(fname)) {
                ZipEntry e = zf.getEntry(REDIRECTED_PLUGIN);
                if (e != null) {
                    byte[] b = zf.getInputStream(e).readAllBytes();
                    if (!new String(b, StandardCharsets.ISO_8859_1).contains("LoadingModList")) {
                        System.out.println("UNPATCHED_REDIRECTED_PLUGIN: " + fname);
                        issues++;
                    }
                }
            } else if ("lithium-neoforge-0.27.0+mc26.4.jar".equals(fname)) {
                ZipEntry e = zf.getEntry(LITHIUM_FLUID_MIXIN);
                if (e != null) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, ClassReader.SKIP_CODE);
                    for (MethodNode mn : cn.methods) {
                        if ("canPassThrough".equals(mn.name) && (mn.access & Opcodes.ACC_PRIVATE) != 0) {
                            System.out.println("LITHIUM_PRIVATE_CAN_PASS_THROUGH: " + fname);
                            issues++;
                        }
                    }
                }
            } else if ("moonlight-26.1.2-4.4.3-neoforge.jar".equals(fname)) {
                if (!hasInsnOpcode(zf, ML_SOFT_FLUID, "afterInit", Opcodes.IFNULL)) {
                    System.out.println("UNPATCHED_MOONLIGHT_SOFT_FLUID: " + fname);
                    issues++;
                }
                if (!hasInsnOpcode(zf, ML_CONTAINER_LIST, "add", Opcodes.IFNULL)) {
                    System.out.println("UNPATCHED_MOONLIGHT_CONTAINER_LIST: " + fname);
                    issues++;
                }
                if (!hasInsnOpcode(zf, ML_CONTAINER_CAT, "addItem", Opcodes.IFNULL)) {
                    System.out.println("UNPATCHED_MOONLIGHT_CONTAINER_CAT: " + fname);
                    issues++;
                }
                if (!hasInsnOpcode(zf, ML_FOOD_PROVIDER, "create", Opcodes.IFNONNULL)) {
                    System.out.println("UNPATCHED_MOONLIGHT_FOOD_PROVIDER: " + fname);
                    issues++;
                }
            }
        }
        return issues;
    }

    private static boolean hasInsnOpcode(ZipFile zf, String entryName, String methodName, int opcode) throws IOException {
        ZipEntry e = zf.getEntry(entryName);
        if (e == null) return false;
        ClassNode cn = new ClassNode();
        new ClassReader(zf.getInputStream(e).readAllBytes()).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (methodName.equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn.getOpcode() == opcode) return true;
                }
            }
        }
        return false;
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!"architectury-neoforge-23.2.3.jar".equals(fname)
                && !"blueprint-26.4-8.2.6.jar".equals(fname)
                && !"moonlight-26.1.2-4.4.3-neoforge.jar".equals(fname)
                && !"redirected-2.0.1+26.4-neoforge.jar".equals(fname)
                && !"lithium-neoforge-0.27.0+mc26.4.jar".equals(fname)) {
            return;
        }
        boolean changed = false;
        Path tmp = jarPath.resolveSibling(fname + ".b3asm.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            boolean hasArchAccessor = zf.getEntry(ARCH_ACCESSOR) != null;
            boolean hasDelBer = zf.getEntry(DEL_BER + ".class") != null;
            boolean hasDelScreen = zf.getEntry(DEL_SCREEN + ".class") != null;
            boolean hasDelEntity = zf.getEntry(DEL_ENTITY + ".class") != null;
            boolean hasDelParticle = zf.getEntry(DEL_PARTICLE + ".class") != null;

            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                byte[] bytes = zf.getInputStream(e).readAllBytes();

                if ("architectury-neoforge-23.2.3.jar".equals(fname) && ARCH_CRE.equals(name)) {
                    byte[] patched = patchArchitecturyClientRegistryEntries(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("architectury-neoforge-23.2.3.jar".equals(fname) && ARCH_CRE_ENTRY.equals(name)) {
                    byte[] patched = patchArchitecturyEntry(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("blueprint-26.4-8.2.6.jar".equals(fname) && BLUEPRINT_POPULATOR_ENTRY.equals(name)) {
                    byte[] patched = patchBlueprintTabPopulator(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("redirected-2.0.1+26.4-neoforge.jar".equals(fname) && REDIRECTED_PLUGIN.equals(name)) {
                    byte[] patched = patchRedirectedPlugin(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("lithium-neoforge-0.27.0+mc26.4.jar".equals(fname) && LITHIUM_FLUID_MIXIN.equals(name)) {
                    byte[] patched = patchLithiumFlowingFluidMixin(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("moonlight-26.1.2-4.4.3-neoforge.jar".equals(fname) && ML_SOFT_FLUID.equals(name)) {
                    byte[] patched = patchMoonlightSoftFluid(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("moonlight-26.1.2-4.4.3-neoforge.jar".equals(fname) && ML_CONTAINER_LIST.equals(name)) {
                    byte[] patched = patchMoonlightContainerList(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("moonlight-26.1.2-4.4.3-neoforge.jar".equals(fname) && ML_CONTAINER_CAT.equals(name)) {
                    byte[] patched = patchMoonlightContainerCat(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                } else if ("moonlight-26.1.2-4.4.3-neoforge.jar".equals(fname) && ML_FOOD_PROVIDER.equals(name)) {
                    byte[] patched = patchMoonlightFoodProvider(bytes);
                    if (patched != null) {
                        bytes = patched;
                        changed = true;
                    }
                }

                ZipEntry outE = new ZipEntry(name);
                if (e.getMethod() == ZipEntry.STORED) {
                    outE.setMethod(ZipEntry.STORED);
                    outE.setSize(bytes.length);
                    outE.setCompressedSize(bytes.length);
                    CRC32 crc = new CRC32();
                    crc.update(bytes);
                    outE.setCrc(crc.getValue());
                }
                zos.putNextEntry(outE);
                zos.write(bytes);
                zos.closeEntry();
            }
            if ("architectury-neoforge-23.2.3.jar".equals(fname)) {
                if (!hasArchAccessor) {
                    writeClassEntry(zos, ARCH_ACCESSOR, buildMappedRegistryAccessor());
                    changed = true;
                }
                if (!hasDelBer) {
                    writeClassEntry(zos, DEL_BER + ".class", buildSimpleDelegatingProvider(
                            DEL_BER,
                            "net/minecraft/client/renderer/blockentity/BlockEntityRendererProvider",
                            "create",
                            "(Lnet/minecraft/client/renderer/blockentity/BlockEntityRendererProvider$Context;)Lnet/minecraft/client/renderer/blockentity/BlockEntityRenderer;",
                            1));
                    changed = true;
                }
                if (!hasDelScreen) {
                    writeClassEntry(zos, DEL_SCREEN + ".class", buildDelegatingScreenConstructor());
                    changed = true;
                }
                if (!hasDelEntity) {
                    writeClassEntry(zos, DEL_ENTITY + ".class", buildSimpleDelegatingProvider(
                            DEL_ENTITY,
                            "net/minecraft/client/renderer/entity/EntityRendererProvider",
                            "create",
                            "(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)Lnet/minecraft/client/renderer/entity/EntityRenderer;",
                            1));
                    changed = true;
                }
                if (!hasDelParticle) {
                    writeClassEntry(zos, DEL_PARTICLE + ".class", buildDelegatingParticleProvider());
                    changed = true;
                }
            }
        }
        if (changed) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM patched " + fname);
        } else {
            Files.deleteIfExists(tmp);
        }
    }

    private static void writeClassEntry(ZipOutputStream zos, String name, byte[] bytes) throws IOException {
        zos.putNextEntry(new ZipEntry(name));
        zos.write(bytes);
        zos.closeEntry();
    }

    private static byte[] buildSimpleDelegatingProvider(String internalName, String ifaceName, String methodName, String methodDesc, int argCount) {
        String ifaceDesc = "L" + ifaceName + ";";
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                internalName, null, "java/lang/Object", new String[]{ifaceName});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "delegate", ifaceDesc, null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(" + ifaceDesc + ")V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, internalName, "delegate", ifaceDesc);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, methodName, methodDesc, null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, internalName, "delegate", ifaceDesc);
        for (int i = 1; i <= argCount; i++) {
            mv.visitVarInsn(Opcodes.ALOAD, i);
        }
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, ifaceName, methodName, methodDesc, true);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildDelegatingScreenConstructor() {
        String iface = "net/minecraft/client/gui/screens/MenuScreens$ScreenConstructor";
        String ifaceDesc = "L" + iface + ";";
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                DEL_SCREEN, null, "java/lang/Object", new String[]{iface});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "delegate", ifaceDesc, null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(" + ifaceDesc + ")V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, DEL_SCREEN, "delegate", ifaceDesc);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        String createDesc = "(Lnet/minecraft/world/inventory/AbstractContainerMenu;Lnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/network/chat/Component;)Lnet/minecraft/client/gui/screens/Screen;";
        MethodVisitor createMv = cw.visitMethod(Opcodes.ACC_PUBLIC, "create", createDesc, null, null);
        createMv.visitCode();
        createMv.visitVarInsn(Opcodes.ALOAD, 0);
        createMv.visitFieldInsn(Opcodes.GETFIELD, DEL_SCREEN, "delegate", ifaceDesc);
        createMv.visitVarInsn(Opcodes.ALOAD, 1);
        createMv.visitVarInsn(Opcodes.ALOAD, 2);
        createMv.visitVarInsn(Opcodes.ALOAD, 3);
        createMv.visitMethodInsn(Opcodes.INVOKEINTERFACE, iface, "create", createDesc, true);
        createMv.visitInsn(Opcodes.ARETURN);
        createMv.visitMaxs(0, 0);
        createMv.visitEnd();

        String fpDesc = "(Lnet/minecraft/network/chat/Component;Lnet/minecraft/world/inventory/MenuType;Lnet/minecraft/client/Minecraft;I)V";
        MethodVisitor fpMv = cw.visitMethod(Opcodes.ACC_PUBLIC, "fromPacket", fpDesc, null, null);
        fpMv.visitCode();
        fpMv.visitVarInsn(Opcodes.ALOAD, 0);
        fpMv.visitFieldInsn(Opcodes.GETFIELD, DEL_SCREEN, "delegate", ifaceDesc);
        fpMv.visitVarInsn(Opcodes.ALOAD, 1);
        fpMv.visitVarInsn(Opcodes.ALOAD, 2);
        fpMv.visitVarInsn(Opcodes.ALOAD, 3);
        fpMv.visitVarInsn(Opcodes.ILOAD, 4);
        fpMv.visitMethodInsn(Opcodes.INVOKEINTERFACE, iface, "fromPacket", fpDesc, true);
        fpMv.visitInsn(Opcodes.RETURN);
        fpMv.visitMaxs(0, 0);
        fpMv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildDelegatingParticleProvider() {
        String iface = "net/minecraft/client/particle/ParticleProvider";
        String ifaceDesc = "L" + iface + ";";
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                DEL_PARTICLE, null, "java/lang/Object", new String[]{iface});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "delegate", ifaceDesc, null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(" + ifaceDesc + ")V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitVarInsn(Opcodes.ALOAD, 1);
        init.visitFieldInsn(Opcodes.PUTFIELD, DEL_PARTICLE, "delegate", ifaceDesc);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        String desc = "(Lnet/minecraft/core/particles/ParticleOptions;Lnet/minecraft/client/multiplayer/ClientLevel;DDDDDDLnet/minecraft/util/RandomSource;)Lnet/minecraft/client/particle/Particle;";
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "createParticle", desc, null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, DEL_PARTICLE, "delegate", ifaceDesc);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.DLOAD, 3);
        mv.visitVarInsn(Opcodes.DLOAD, 5);
        mv.visitVarInsn(Opcodes.DLOAD, 7);
        mv.visitVarInsn(Opcodes.DLOAD, 9);
        mv.visitVarInsn(Opcodes.DLOAD, 11);
        mv.visitVarInsn(Opcodes.DLOAD, 13);
        mv.visitVarInsn(Opcodes.ALOAD, 15);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, iface, "createParticle", desc, true);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildMappedRegistryAccessor() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_INTERFACE | Opcodes.ACC_ABSTRACT,
                ARCH_ACCESSOR_INTERNAL, null, "java/lang/Object", null);
        cw.visitSource("MappedRegistryAccessor.java", null);

        AnnotationVisitor mixinAnn = cw.visitAnnotation("Lorg/spongepowered/asm/mixin/Mixin;", false);
        AnnotationVisitor valArr = mixinAnn.visitArray("value");
        valArr.visit(null, Type.getObjectType("net/minecraft/core/MappedRegistry"));
        valArr.visitEnd();
        mixinAnn.visitEnd();

        MethodVisitor mvGet = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_ABSTRACT,
                "architectury$isFrozen", "()Z", null, null);
        AnnotationVisitor accGet = mvGet.visitAnnotation("Lorg/spongepowered/asm/mixin/gen/Accessor;", true);
        accGet.visit("value", "frozen");
        accGet.visitEnd();
        mvGet.visitEnd();

        MethodVisitor mvSet = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_ABSTRACT,
                "architectury$setFrozen", "(Z)V", null, null);
        AnnotationVisitor accSet = mvSet.visitAnnotation("Lorg/spongepowered/asm/mixin/gen/Accessor;", true);
        accSet.visit("value", "frozen");
        accSet.visitEnd();
        mvSet.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] patchArchitecturyEntry(byte[] bytes) {
        if (new String(bytes, StandardCharsets.ISO_8859_1).contains("wrapUnique")) {
            return null;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("lambda$register$0".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && "net/neoforged/neoforge/registries/RegisterEvent$RegisterHelper".equals(mi.owner)
                            && "register".equals(mi.name)) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                ARCH_CRE_INTERNAL,
                                "wrapUnique",
                                "(Ljava/lang/Object;)Ljava/lang/Object;",
                                false));
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (!changed) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchArchitecturyClientRegistryEntries(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean hasRegisterLate = false;
        boolean hasWrapUnique = false;
        boolean lateCallsWrap = false;
        MethodNode registerMethod = null;
        MethodNode eventMethod = null;
        MethodNode registerLateMethod = null;
        for (MethodNode mn : cn.methods) {
            if ("registerLate".equals(mn.name)) {
                hasRegisterLate = true;
                registerLateMethod = mn;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi && "wrapUnique".equals(mi.name)) {
                        lateCallsWrap = true;
                    }
                }
            }
            if ("wrapUnique".equals(mn.name)) hasWrapUnique = true;
            if ("register".equals(mn.name)) registerMethod = mn;
            if ("event".equals(mn.name)) eventMethod = mn;
        }
        if (hasRegisterLate && hasWrapUnique && lateCallsWrap) {
            return null;
        }
        if (registerMethod == null) {
            throw new IllegalStateException("ClientRegistryEntries.register not found");
        }

        registerMethod.access |= Opcodes.ACC_SYNCHRONIZED;
        if (eventMethod != null) {
            eventMethod.access |= Opcodes.ACC_SYNCHRONIZED;
        }

        if (!hasRegisterLate) {
            AbstractInsnNode warnLdc = null;
            for (AbstractInsnNode insn : registerMethod.instructions.toArray()) {
                if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("too late")) {
                    warnLdc = insn;
                    break;
                }
            }
            if (warnLdc == null) {
                throw new IllegalStateException("Warn LDC not found in ClientRegistryEntries.register");
            }
            AbstractInsnNode getLogger = warnLdc.getPrevious();
            if (!(getLogger instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "LOGGER".equals(fi.name))) {
                throw new IllegalStateException("Unexpected instructions before warn LDC in ClientRegistryEntries.register");
            }
            InsnList hook = new InsnList();
            LabelNode warnLabel = new LabelNode();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    ARCH_CRE_INTERNAL,
                    "registerLate",
                    "(Lnet/minecraft/resources/ResourceKey;Ljava/util/function/Supplier;Ljava/util/function/Supplier;)Z",
                    false));
            hook.add(new JumpInsnNode(Opcodes.IFEQ, warnLabel));
            hook.add(new InsnNode(Opcodes.RETURN));
            hook.add(warnLabel);
            registerMethod.instructions.insertBefore(getLogger, hook);
        } else if (registerLateMethod != null) {
            cn.methods.remove(registerLateMethod);
        }

        if (!hasWrapUnique) {
            cn.methods.add(buildWrapUniqueMethod());
        }

        MethodNode rl = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                "registerLate",
                "(Lnet/minecraft/resources/ResourceKey;Ljava/util/function/Supplier;Ljava/util/function/Supplier;)Z",
                null,
                null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterTry = new LabelNode();
        LabelNode lNotNullAcc1 = new LabelNode();
        LabelNode lSkipUnfreeze = new LabelNode();
        LabelNode lSkipRefreezeOk = new LabelNode();
        LabelNode lSkipRefreezeCatch = new LabelNode();

        rl.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        rl.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/minecraft/client/core/registries/BuiltInClientRegistries",
                "REGISTRY",
                "Lnet/minecraft/core/Registry;"));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/resources/ResourceKey",
                "identifier",
                "()Lnet/minecraft/resources/Identifier;",
                false));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/Registry",
                "getValue",
                "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;",
                true));
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rl.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/core/WritableRegistry"));
        LabelNode lIsWritable = new LabelNode();
        rl.instructions.add(new JumpInsnNode(Opcodes.IFNE, lIsWritable));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rl.instructions.add(new InsnNode(Opcodes.IRETURN));
        rl.instructions.add(lIsWritable);

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/WritableRegistry"));
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        rl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        LabelNode lIdOk = new LabelNode();
        rl.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lIdOk));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rl.instructions.add(new InsnNode(Opcodes.IRETURN));
        rl.instructions.add(lIdOk);

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/WritableRegistry",
                "containsKey",
                "(Lnet/minecraft/resources/Identifier;)Z",
                true));
        LabelNode lNotContained = new LabelNode();
        rl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotContained));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_1));
        rl.instructions.add(new InsnNode(Opcodes.IRETURN));
        rl.instructions.add(lNotContained);

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        LabelNode lValOk = new LabelNode();
        rl.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lValOk));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rl.instructions.add(new InsnNode(Opcodes.IRETURN));
        rl.instructions.add(lValOk);

        // Wrap stateless lambda singletons into unique delegating instances
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                ARCH_CRE_INTERNAL,
                "wrapUnique",
                "(Ljava/lang/Object;)Ljava/lang/Object;",
                false));
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        rl.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rl.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rl.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, ARCH_ACCESSOR_INTERNAL));
        LabelNode lAccNull = new LabelNode();
        rl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAccNull));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ARCH_ACCESSOR_INTERNAL));
        rl.instructions.add(new JumpInsnNode(Opcodes.GOTO, lNotNullAcc1));
        rl.instructions.add(lAccNull);
        rl.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        rl.instructions.add(lNotNullAcc1);
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkipUnfreeze));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                ARCH_ACCESSOR_INTERNAL, "architectury$isFrozen", "()Z", true));
        rl.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        rl.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        rl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkipUnfreeze));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                ARCH_ACCESSOR_INTERNAL, "architectury$setFrozen", "(Z)V", true));
        rl.instructions.add(lSkipUnfreeze);

        rl.instructions.add(lTryStart);
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/minecraft/resources/ResourceKey",
                "create",
                "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;",
                false));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        rl.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/minecraft/core/RegistrationInfo",
                "BUILT_IN",
                "Lnet/minecraft/core/RegistrationInfo;"));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/WritableRegistry",
                "register",
                "(Lnet/minecraft/resources/ResourceKey;Ljava/lang/Object;Lnet/minecraft/core/RegistrationInfo;)Lnet/minecraft/core/Holder$Reference;",
                true));
        rl.instructions.add(new InsnNode(Opcodes.POP));
        rl.instructions.add(lTryEnd);

        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkipRefreezeOk));
        rl.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        rl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkipRefreezeOk));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_1));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                ARCH_ACCESSOR_INTERNAL, "architectury$setFrozen", "(Z)V", true));
        rl.instructions.add(lSkipRefreezeOk);
        rl.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAfterTry));

        rl.instructions.add(lCatch);
        rl.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkipRefreezeCatch));
        rl.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        rl.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkipRefreezeCatch));
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        rl.instructions.add(new InsnNode(Opcodes.ICONST_1));
        rl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                ARCH_ACCESSOR_INTERNAL, "architectury$setFrozen", "(Z)V", true));
        rl.instructions.add(lSkipRefreezeCatch);
        rl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        rl.instructions.add(new InsnNode(Opcodes.ATHROW));

        rl.instructions.add(lAfterTry);
        rl.instructions.add(new InsnNode(Opcodes.ICONST_1));
        rl.instructions.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(rl);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildWrapUniqueMethod() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "wrapUnique",
                "(Ljava/lang/Object;)Ljava/lang/Object;",
                null,
                null);
        String[][] cases = new String[][]{
                {"net/minecraft/client/renderer/blockentity/BlockEntityRendererProvider", DEL_BER},
                {"net/minecraft/client/gui/screens/MenuScreens$ScreenConstructor", DEL_SCREEN},
                {"net/minecraft/client/renderer/entity/EntityRendererProvider", DEL_ENTITY},
                {"net/minecraft/client/particle/ParticleProvider", DEL_PARTICLE},
        };
        for (String[] c : cases) {
            String iface = c[0];
            String del = c[1];
            LabelNode next = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, iface));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, next));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, del));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, iface));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, del, "<init>", "(L" + iface + ";)V", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(next);
        }
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    private static byte[] patchBlueprintTabPopulator(byte[] bytes) {
        if (new String(bytes, StandardCharsets.ISO_8859_1).contains("safeMatchesItemLike")) {
            return null;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode safeMatch = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "safeMatchesItemLike",
                "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z",
                null,
                null);
        LabelNode smRetFalse = new LabelNode();
        LabelNode smRetTrue = new LabelNode();
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        safeMatch.instructions.add(new JumpInsnNode(Opcodes.IFNULL, smRetFalse));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        safeMatch.instructions.add(new JumpInsnNode(Opcodes.IFNULL, smRetFalse));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        safeMatch.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        safeMatch.instructions.add(new JumpInsnNode(Opcodes.IFNE, smRetFalse));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        safeMatch.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ItemLike", "asItem", "()Lnet/minecraft/world/item/Item;", true));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        safeMatch.instructions.add(new JumpInsnNode(Opcodes.IFNULL, smRetFalse));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        safeMatch.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "AIR", "Lnet/minecraft/world/item/Item;"));
        safeMatch.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, smRetFalse));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        safeMatch.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        safeMatch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        safeMatch.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, smRetTrue));
        safeMatch.instructions.add(smRetFalse);
        safeMatch.instructions.add(new InsnNode(Opcodes.ICONST_0));
        safeMatch.instructions.add(new InsnNode(Opcodes.IRETURN));
        safeMatch.instructions.add(smRetTrue);
        safeMatch.instructions.add(new InsnNode(Opcodes.ICONST_1));
        safeMatch.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(safeMatch);

        for (MethodNode mn : cn.methods) {
            if ("lambda$ofID$0".equals(mn.name) && "([Ljava/lang/String;Lnet/minecraft/resources/Identifier;Lnet/minecraft/world/item/ItemStack;)Z".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lFalse = new LabelNode();
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "com/teamabnormals/blueprint/core/util/registry/BlockSubRegistryHelper",
                        "areModsLoaded", "([Ljava/lang/String;)Z", false));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/minecraft/core/DefaultedRegistry", "getValue",
                        "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;", true));
                mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/ItemLike"));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        BLUEPRINT_POPULATOR_INTERNAL, "safeMatchesItemLike",
                        "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z", false));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                mn.instructions.add(lFalse);
                mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            } else if ("lambda$ofID$1".equals(mn.name) && "([Ljava/lang/String;Lnet/minecraft/resources/Identifier;Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lFallback = new LabelNode();
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "com/teamabnormals/blueprint/core/util/registry/BlockSubRegistryHelper",
                        "areModsLoaded", "([Ljava/lang/String;)Z", false));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
                mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/minecraft/core/DefaultedRegistry", "getValue",
                        "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;", true));
                mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/ItemLike"));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/minecraft/world/level/ItemLike", "asItem", "()Lnet/minecraft/world/item/Item;", true));
                mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "AIR", "Lnet/minecraft/world/item/Item;"));
                mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lFallback));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        BLUEPRINT_POPULATOR_INTERNAL, "safeMatchesItemLike",
                        "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z", false));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                mn.instructions.add(lFallback);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        BLUEPRINT_POPULATOR_INTERNAL, "safeMatchesItemLike",
                        "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z", false));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            } else if ("lambda$modLoaded$0".equals(mn.name) && "(Lnet/minecraft/world/level/ItemLike;[Ljava/lang/String;Lnet/minecraft/world/item/ItemStack;)Z".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lFalse = new LabelNode();
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        BLUEPRINT_POPULATOR_INTERNAL, "safeMatchesItemLike",
                        "(Lnet/minecraft/world/level/ItemLike;Lnet/minecraft/world/item/ItemStack;)Z", false));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "com/teamabnormals/blueprint/core/util/registry/BlockSubRegistryHelper",
                        "areModsLoaded", "([Ljava/lang/String;)Z", false));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                mn.instructions.add(lFalse);
                mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchMoonlightSoftFluid(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("afterInit".equals(mn.name) && "()V".equals(mn.desc)) {
                boolean hasNullCheck = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn.getOpcode() == Opcodes.IFNULL) {
                        hasNullCheck = true;
                        break;
                    }
                }
                if (hasNullCheck) continue;

                AbstractInsnNode astore3 = null;
                JumpInsnNode loopSkipTarget = null;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                        astore3 = insn;
                    } else if (astore3 != null && insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                        loopSkipTarget = ji;
                        break;
                    }
                }
                if (astore3 == null || loopSkipTarget == null) {
                    throw new IllegalStateException("Unexpected SoftFluid.afterInit bytecode structure");
                }
                MethodInsnNode getValueCall = null;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi && "getValue".equals(mi.name)
                            && "(Lnet/minecraft/resources/ResourceKey;)Ljava/lang/Object;".equals(mi.desc)) {
                        getValueCall = mi;
                        break;
                    }
                }
                if (getValueCall != null) {
                    LabelNode keyNonNull = new LabelNode();
                    InsnList pre = new InsnList();
                    pre.add(new InsnNode(Opcodes.DUP));
                    pre.add(new JumpInsnNode(Opcodes.IFNONNULL, keyNonNull));
                    pre.add(new InsnNode(Opcodes.POP2));
                    pre.add(new JumpInsnNode(Opcodes.GOTO, loopSkipTarget.label));
                    pre.add(keyNonNull);
                    mn.instructions.insertBefore(getValueCall, pre);
                }

                InsnList post = new InsnList();
                post.add(new VarInsnNode(Opcodes.ALOAD, 3));
                post.add(new JumpInsnNode(Opcodes.IFNULL, loopSkipTarget.label));
                mn.instructions.insert(astore3, post);
                changed = true;
            }
        }
        if (!changed) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchMoonlightContainerList(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("add".equals(mn.name) && mn.desc.startsWith("(Lnet/minecraft/world/item/Item;Lnet/minecraft/world/item/Item;I")) {
                boolean hasNullCheck = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn.getOpcode() == Opcodes.IFNULL) {
                        hasNullCheck = true;
                        break;
                    }
                }
                if (hasNullCheck) continue;
                LabelNode ok = new LabelNode();
                LabelNode ret = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, ret));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, ret));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "AIR", "Lnet/minecraft/world/item/Item;"));
                guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, ok));
                guard.add(ret);
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(ok);
                mn.instructions.insert(guard);
                changed = true;
            }
        }
        if (!changed) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchMoonlightContainerCat(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("addItem".equals(mn.name) && "(Lnet/minecraft/world/item/Item;)V".equals(mn.desc)) {
                boolean hasNullCheck = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn.getOpcode() == Opcodes.IFNULL) {
                        hasNullCheck = true;
                        break;
                    }
                }
                if (hasNullCheck) continue;
                LabelNode isNull = new LabelNode();
                LabelNode proceed = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, isNull));
                guard.add(new JumpInsnNode(Opcodes.GOTO, proceed));
                guard.add(isNull);
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(proceed);
                mn.instructions.insert(guard);
                changed = true;
            }
        }
        if (!changed) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchMoonlightFoodProvider(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("create".equals(mn.name) && "(Lnet/minecraft/world/item/Item;I)Lnet/mehvahdjukaar/moonlight/api/fluids/FoodProvider;".equals(mn.desc)) {
                boolean hasNullCheck = false;
                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                    if (insn.getOpcode() == Opcodes.IFNONNULL) {
                        hasNullCheck = true;
                        break;
                    }
                }
                if (hasNullCheck) continue;
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "net/mehvahdjukaar/moonlight/api/fluids/FoodProvider",
                        "EMPTY",
                        "Lnet/mehvahdjukaar/moonlight/api/fluids/FoodProvider;"));
                guard.add(new InsnNode(Opcodes.ARETURN));
                guard.add(ok);
                mn.instructions.insert(guard);
                changed = true;
            }
        }
        if (!changed) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchRedirectedPlugin(byte[] bytes) {
        if (new String(bytes, StandardCharsets.ISO_8859_1).contains("LoadingModList")) {
            return null;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("shouldApplyMixin".equals(mn.name) && "(Ljava/lang/String;Ljava/lang/String;)Z".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;

                LabelNode lTrue = new LabelNode();
                LabelNode lCheckLithium = new LabelNode();

                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));

                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new LdcInsnNode("PistonBaseBlockMixin"));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCheckLithium));

                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new LdcInsnNode("PistonStructureResolverMixin"));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));

                mn.instructions.add(lCheckLithium);
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                        "net/neoforged/fml/loading/LoadingModList",
                        "get",
                        "()Lnet/neoforged/fml/loading/LoadingModList;",
                        false));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new LdcInsnNode("lithium"));
                mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/neoforged/fml/loading/LoadingModList",
                        "getModFileById",
                        "(Ljava/lang/String;)Lnet/neoforged/fml/loading/moddiscovery/ModFileInfo;",
                        false));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
                mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));

                mn.instructions.add(lTrue);
                mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchLithiumFlowingFluidMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if ("canPassThrough".equals(mn.name) && (mn.access & Opcodes.ACC_PRIVATE) != 0) {
                mn.access = (mn.access & ~Opcodes.ACC_PRIVATE) | Opcodes.ACC_PROTECTED;
                changed = true;
            }
        }
        if (!changed) return null;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""

DANGLING_ZEROCORE_SERVICES = {
    "META-INF/services/it.zerono.mods.zerocore.lib.compat.computer.IComputerCraftService",
    "META-INF/services/it.zerono.mods.zerocore.lib.compat.patchouli.IPatchouliClientService",
    "META-INF/services/it.zerono.mods.zerocore.lib.compat.patchouli.IPatchouliService",
}


def collect_batch3_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in BATCH3_JARS:
                jp = p / name
                if jp.is_file() and jp not in seen:
                    jars.append(jp)
                    seen.add(jp)
        elif p.is_file() and p.suffix.lower() == ".jar":
            if p.name in BATCH3_SET and p not in seen:
                jars.append(p)
                seen.add(p)
    return jars


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="b3asm_") as tmp:
        src = Path(tmp) / "Batch3AsmPatcher.java"
        src.write_text(JAVA_ASM_SOURCE, encoding="utf-8")
        res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = ["java", "-cp", run_cp, "Batch3AsmPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def clean_manifest(data: bytes) -> tuple[bytes, bool]:
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    out_lines: list[str] = []
    in_main = True
    changed = False
    for line in lines:
        if in_main:
            if line.strip() == "":
                in_main = False
            else:
                out_lines.append(line)
        else:
            if line.startswith("Name:") or "-Digest:" in line or line.strip() == "":
                changed = True
                continue
            if line.startswith(" "):
                changed = True
                continue
            out_lines.append(line)
    if not changed:
        return data, False
    new_bytes = ("\r\n".join(out_lines) + "\r\n").encode("utf-8")
    return new_bytes, True


def resolve_zerocore_it_it(data: bytes) -> tuple[bytes, bool]:
    text = data.decode("utf-8", errors="replace")
    if "<<<<<<< HEAD" not in text:
        return data, False
    lines = text.splitlines()
    out: list[str] = []
    state = "normal"
    for line in lines:
        if line.startswith("<<<<<<< "):
            state = "ours"
            continue
        if line.startswith("=======") and state == "ours":
            state = "theirs"
            continue
        if line.startswith(">>>>>>> ") and state == "theirs":
            state = "normal"
            continue
        if state in ("normal", "ours"):
            out.append(line)
    resolved = "\r\n".join(out) + "\r\n"
    json.loads(resolved)
    return resolved.encode("utf-8"), True


def patch_rhino_toml(data: bytes) -> tuple[bytes, bool]:
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    kept = [
        l for l in lines
        if not re.match(r'^\s*(modLoader|loaderVersion)\s*=\s*', l)
    ]
    if len(kept) == len(lines):
        return data, False
    new_text = "\n".join(kept).lstrip("\n") + "\n"
    tomllib.loads(new_text)
    return new_text.encode("utf-8"), True


def apply_resource_and_hygiene_fixes(jars: list[Path], store_classes: bool) -> None:
    for jp in jars:
        fname = jp.name
        tmp = jp.with_suffix(".jar.b3res.tmp")
        changed = False
        with zipfile.ZipFile(jp, "r") as zin:
            names_set = set(zin.namelist())
            seen_entries: set[str] = set()
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in seen_entries:
                        changed = True
                        continue
                    seen_entries.add(name)
                    data = zin.read(name)

                    # Strip JAR signatures across all Batch 3 jars
                    if name.startswith("META-INF/") and name.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                        changed = True
                        continue
                    if name == "META-INF/MANIFEST.MF":
                        new_mf, mf_chg = clean_manifest(data)
                        if mf_chg:
                            data = new_mf
                            changed = True

                    # Architectury: add client.MappedRegistryAccessor to architectury.mixins.json
                    if fname == "architectury-neoforge-23.2.3.jar" and name == "architectury.mixins.json":
                        obj = json.loads(data.decode("utf-8"))
                        client_list = obj.get("client", [])
                        if "client.MappedRegistryAccessor" not in client_list:
                            client_list.append("client.MappedRegistryAccessor")
                            obj["client"] = client_list
                            data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                            changed = True

                    # ZeroCore2 fixes
                    if fname == "ZeroCore2-26.4-2.4.21.jar":
                        if name in DANGLING_ZEROCORE_SERVICES:
                            changed = True
                            continue
                        if name == "assets/zerocore/GUI Theme file.md":
                            name = "META-INF/GUI_Theme_file.md"
                            changed = True
                        elif name == "assets/zerocore/lang/it_it.json":
                            new_it, it_chg = resolve_zerocore_it_it(data)
                            if it_chg:
                                data = new_it
                                changed = True

                    # Mantle test book appearance.json hex fix
                    if fname == "Mantle-26.4-1.11-port.5.jar" and name == "assets/mantle/books/test/appearance.json":
                        txt = data.decode("utf-8")
                        if '"coverColor": 0x228b22' in txt:
                            txt = txt.replace('"coverColor": 0x228b22', '"coverColor": "0x228b22"')
                            json.loads(txt)
                            data = txt.encode("utf-8")
                            changed = True

                    # mmlib sounds.json namespace fix
                    if fname == "mysterious_mountain_lib-1.3.16-1.21.1.jar" and name == "assets/mysterious_mountain_lib/sounds.json":
                        txt = data.decode("utf-8")
                        if '"mmlib:presented_by_zaia"' in txt:
                            txt = txt.replace('"mmlib:presented_by_zaia"', '"mysterious_mountain_lib:presented_by_zaia"')
                            json.loads(txt)
                            data = txt.encode("utf-8")
                            changed = True

                    # Jade invalid asset path
                    if fname == "Jade-mc26.4-NeoForge-26.4.1.jar" and name == "assets/jade/lang/README.txt":
                        name = "META-INF/jade_lang_README.txt"
                        changed = True

                    # Rhino deprecated lowcodefml removal
                    if fname == "rhino-2101.2.8-local.1797283071.jar" and name == "META-INF/neoforge.mods.toml":
                        new_toml, toml_chg = patch_rhino_toml(data)
                        if toml_chg:
                            data = new_toml
                            changed = True

                    # Dead refmap key cleanup in *.mixins.json / mixins.*.json
                    if name.endswith(".mixins.json") or (name.startswith("mixins.") and name.endswith(".json")):
                        try:
                            mobj = json.loads(data.decode("utf-8"))
                            rm = mobj.get("refmap")
                            if isinstance(rm, str) and rm not in names_set:
                                del mobj["refmap"]
                                data = (json.dumps(mobj, indent=2) + "\n").encode("utf-8")
                                changed = True
                        except Exception:
                            pass

                    zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    zi.external_attr = info.external_attr
                    if name.endswith(".jar"):
                        zi.compress_type = zipfile.ZIP_STORED
                    elif store_classes and name.endswith(".class"):
                        if info.compress_type != zipfile.ZIP_STORED:
                            changed = True
                        zi.compress_type = zipfile.ZIP_STORED
                    else:
                        zi.compress_type = zipfile.ZIP_DEFLATED if name.endswith(".class") else info.compress_type
                    zout.writestr(zi, data)
        if changed:
            os.replace(tmp, jp)
            print(f"Patched resources/hygiene in {fname}")
        else:
            tmp.unlink(missing_ok=True)


def check_batch3(mods_dir: Path, asm_dir: str | None) -> int:
    jars = collect_batch3_jars([str(mods_dir)])
    problems = 0
    if len(jars) != len(BATCH3_JARS):
        found = {j.name for j in jars}
        missing = sorted(BATCH3_SET - found)
        print(f"MISSING_BATCH3_JARS: {missing}")
        problems += len(missing)

    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp) as z:
            infolist = z.infolist()
            names = set(z.namelist())
            if len(infolist) != len(names):
                print(f"DUPLICATE_ZIP_ENTRIES: {fname} ({len(infolist)} entries vs {len(names)} unique)")
                problems += len(infolist) - len(names)
            sigs = [n for n in names if n.startswith("META-INF/") and n.upper().endswith((".SF", ".RSA", ".DSA", ".EC"))]
            if sigs:
                print(f"SIGNATURE_FILES: {fname} -> {sigs}")
                problems += len(sigs)

            for n in names:
                if n.endswith(".mixins.json") or (n.startswith("mixins.") and n.endswith(".json")):
                    obj = json.loads(z.read(n).decode("utf-8"))
                    rm = obj.get("refmap")
                    if isinstance(rm, str) and rm not in names:
                        print(f"MISSING_REFMAP: {fname}::{n} -> {rm}")
                        problems += 1
                    if fname == "architectury-neoforge-23.2.3.jar" and n == "architectury.mixins.json":
                        if "client.MappedRegistryAccessor" not in obj.get("client", []):
                            print(f"MISSING_MIXIN_ENTRY: {fname}::{n} -> client.MappedRegistryAccessor")
                            problems += 1
                elif (n.endswith(".json") or n.endswith(".mcmeta")) and not n.endswith("/"):
                    try:
                        json.loads(z.read(n).decode("utf-8-sig"))
                    except Exception as exc:
                        print(f"BAD_JSON: {fname}::{n}: {exc}")
                        problems += 1

                if (n.startswith("assets/") or n.startswith("data/")) and not n.endswith("/"):
                    parts = n.split("/")
                    if len(parts) >= 3:
                        rest = "/".join(parts[2:])
                        if any(c.isupper() or c == " " for c in rest):
                            print(f"INVALID_ASSET_PATH: {fname}::{n}")
                            problems += 1

            if fname == "ZeroCore2-26.4-2.4.21.jar":
                dangling = sorted(DANGLING_ZEROCORE_SERVICES & names)
                if dangling:
                    print(f"DANGLING_SERVICES: {fname} -> {dangling}")
                    problems += len(dangling)

            if fname == "mysterious_mountain_lib-1.3.16-1.21.1.jar":
                s = z.read("assets/mysterious_mountain_lib/sounds.json").decode("utf-8")
                if '"mmlib:presented_by_zaia"' in s:
                    print(f"BAD_SOUND_NS: {fname}::sounds.json")
                    problems += 1

            if fname == "rhino-2101.2.8-local.1797283071.jar":
                toml_txt = z.read("META-INF/neoforge.mods.toml").decode("utf-8")
                if "lowcodefml" in toml_txt:
                    print(f"DEPRECATED_LOWCODEFML: {fname}::neoforge.mods.toml")
                    problems += 1

    if find_asm_jars(asm_dir):
        rc = run_asm_tool("check", jars, asm_dir)
        if rc != 0:
            problems += 1
    else:
        print("WARN: OW2 ASM jars not found; skipping ASM Batch 3 check.")

    print(f"Checked {len(jars)}/{len(BATCH3_JARS)} Batch 3 jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch 3 Core Libraries, APIs, Configs & Performance patcher and verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or Batch 3 jar(s) to patch in place.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify Batch 3 jars in mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    parser.add_argument("--store-classes", action="store_true", help="Write .class entries with ZIP_STORED instead of ZIP_DEFLATED.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_batch3_jars(args.apply)
        if not jars:
            print("No Batch 3 .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc == 0:
            apply_resource_and_hygiene_fixes(jars, args.store_classes)
        return rc

    mods_dir = Path(args.check)
    if not mods_dir.is_dir():
        print(f"Directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return check_batch3(mods_dir, args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
