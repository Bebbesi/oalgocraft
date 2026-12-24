#!/usr/bin/env python3
"""Swarm Run 8 (MC 26.4 / NeoForge 26.4.0.32-beta) N12 & N13 JEI patcher.

Deterministic, idempotent --apply / --check script covering ONLY these 7 jars
(Applied-Mekanistics-1.6.0+26.4.jar is NOT edited; the missing P2P tag is guarded
generally in AE2-Suite's JEIPlugin):

1. marieslib-0.1.2-beta.3.jar [N12, 7x ConcurrentModificationException]:
   - dev/marie/framework/tooltips/TooltipColorRegistry.<clinit>:
     Swap CONFIG_CACHE and DATAPACK_CACHE (both typed java/util/Map) from
     HashMap to ConcurrentHashMap. (Verified loadConfigTier/parse always returns
     non-null OverrideTiers.normalized() or OverrideTiers.empty().)

2. supplementaries-26.1.2-4.0.3-neoforge.jar [N13a]:
   - net/mehvahdjukaar/supplementaries/common/items/components/ConfettiColors
     :: of(DyeColor...):
     Replace IntList.of() (immutable empty list) with new IntArrayList().
     Preserves #14 CompatSodiumFluidRendererMixin and mixinsquared nested jar.

3. tacz-neoforge-26.4-1.2.0-hotfix2.jar [N13a x2]:
   - com/tacz/guns/compat/jei/category/{AmmoQuery,AttachmentQuery,GunAmmoQuery,
     GunAttachmentQuery,GunSmithTable}Category.<init>:
     Route IGuiHelper.createDrawableIngredient(type, obj) through a private static
     oalgocraft$safeDrawableIngredient helper that returns
     guiHelper.createBlankDrawable(16, 16) when obj is null or an empty ItemStack
     (0 minecraft:air when no gunpack is loaded), eliminating both the category
     init failure and the cascading missing-category error in GunModPlugin.
     Preserves all prior tacz patches and all 6 STORED nested jars verbatim.

4. JustEnoughResources-NeoForge-26.4-1.10.1.local.jar [N13a]:
   - jeresources/util/VillagersHelper.initRegistry(VillagerRegistry):
     Prepend a private static oalgocraft$hasTradeRegistries() check verifying
     Minecraft.getInstance().level != null and both Registries.TRADE_SET and
     Registries.VILLAGER_TRADE are present in client RegistryAccess (neither is
     synced to clients in MC 26.4); return cleanly when absent.

5. AE2-Suite-26.4.jar [N13a]:
   - appeng/client/integrations/jei/JEIPlugin.registerP2PAttunement:
     Replace the getTagTunnels() loop body's BuiltInRegistries.ITEM.getOrThrow(tag)
     with a private static oalgocraft$addTagAttunement(List, Map.Entry) helper
     using DefaultedRegistry.get(tag) and skipping absent or empty tags (fixes
     missing appmek:p2p_attunements/chemical_p2p_tunnel and any similar addon tag).
     Preserves the STORED nested ae2wtlib_api jar verbatim.

6. letsdo-herbalbrews-neoforge-26.4-1.1.4.jar [N13b x8]:
   - net/satisfy/herbalbrews/core/compat/jei/category/TeaKettleCategory:
     In private filterOutTag(Ingredient), replace Ingredient.of(Stream.empty())
     (throws "Ingredients can't be empty" in MC 26.4) with null, and in
     setRecipe replace filtered.isEmpty() with private static
     oalgocraft$isNullOrEmpty(Ingredient).

7. culturaldelights-26.4-0.19.8.jar [N13b x7]:
   - com/baisylia/culturaldelights/integration/jei/VatRecipeCategory.setRecipe:
     Replace recipe.getContainer().isEmpty() with private static
     oalgocraft$isNullOrEmpty(Ingredient) (VatRecipe.getContainer() returns
     Optional.orElse(null)).

Usage:
  python port/tools/patch_swarm_run8_jei_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run8_jei_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import is_signature_entry

MARIESLIB_JAR = "marieslib-0.1.2-beta.3.jar"
SUPPLEMENTARIES_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar"
TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
JER_JAR = "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar"
AE2_JAR = "AE2-Suite-26.4.jar"
HERBALBREWS_JAR = "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar"
CULTURALDELIGHTS_JAR = "culturaldelights-26.4-0.19.8.jar"

STORED_NESTED_JARS = {TACZ_JAR, AE2_JAR}

TARGET_JARS = (
    MARIESLIB_JAR,
    SUPPLEMENTARIES_JAR,
    TACZ_JAR,
    JER_JAR,
    AE2_JAR,
    HERBALBREWS_JAR,
    CULTURALDELIGHTS_JAR,
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun8JeiPatcher {
    private static final String MARIESLIB_JAR = "marieslib-0.1.2-beta.3.jar";
    private static final String SUPPLEMENTARIES_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar";
    private static final String TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar";
    private static final String JER_JAR = "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar";
    private static final String AE2_JAR = "AE2-Suite-26.4.jar";
    private static final String HERBALBREWS_JAR = "letsdo-herbalbrews-neoforge-26.4-1.1.4.jar";
    private static final String CULTURALDELIGHTS_JAR = "culturaldelights-26.4-0.19.8.jar";

    private static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    private static final String INGREDIENT_DESC = "L" + INGREDIENT + ";";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    private static final String[] TACZ_CATEGORIES = new String[] {
        "com/tacz/guns/compat/jei/category/AmmoQueryCategory",
        "com/tacz/guns/compat/jei/category/AttachmentQueryCategory",
        "com/tacz/guns/compat/jei/category/GunAmmoQueryCategory",
        "com/tacz/guns/compat/jei/category/GunAttachmentQueryCategory",
        "com/tacz/guns/compat/jei/category/GunSmithTableCategory",
    };

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun8JeiPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            problems += processJar(jarPath, jarName, apply);
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            if (MARIESLIB_JAR.equals(jarName)) {
                problems += handleEntry(
                    zf, jarName, "dev/marie/framework/tooltips/TooltipColorRegistry.class",
                    apply, replacements, SwarmRun8JeiPatcher::patchTooltipColorRegistry);
            } else if (SUPPLEMENTARIES_JAR.equals(jarName)) {
                problems += handleEntry(
                    zf, jarName, "net/mehvahdjukaar/supplementaries/common/items/components/ConfettiColors.class",
                    apply, replacements, SwarmRun8JeiPatcher::patchConfettiColors);
            } else if (TACZ_JAR.equals(jarName)) {
                for (String owner : TACZ_CATEGORIES) {
                    problems += handleEntry(
                        zf, jarName, owner + ".class",
                        apply, replacements, bytes -> patchTaczCategory(bytes, owner));
                }
            } else if (JER_JAR.equals(jarName)) {
                problems += handleEntry(
                    zf, jarName, "jeresources/util/VillagersHelper.class",
                    apply, replacements, SwarmRun8JeiPatcher::patchVillagersHelper);
            } else if (AE2_JAR.equals(jarName)) {
                problems += handleEntry(
                    zf, jarName, "appeng/client/integrations/jei/JEIPlugin.class",
                    apply, replacements, SwarmRun8JeiPatcher::patchAe2JeiPlugin);
            } else if (HERBALBREWS_JAR.equals(jarName)) {
                problems += handleEntry(
                    zf, jarName, "net/satisfy/herbalbrews/core/compat/jei/category/TeaKettleCategory.class",
                    apply, replacements, SwarmRun8JeiPatcher::patchTeaKettleCategory);
            } else if (CULTURALDELIGHTS_JAR.equals(jarName)) {
                problems += handleEntry(
                    zf, jarName, "com/baisylia/culturaldelights/integration/jei/VatRecipeCategory.class",
                    apply, replacements, SwarmRun8JeiPatcher::patchVatRecipeCategory);
            } else {
                return 0;
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun8jei.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return 1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                } else {
                    System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                    return 1;
                }
            } else if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 1;
        }
    }

    // --- 1. marieslib TooltipColorRegistry.<clinit>: HashMap -> ConcurrentHashMap ---

    private static byte[] patchTooltipColorRegistry(byte[] bytes) {
        String owner = "dev/marie/framework/tooltips/TooltipColorRegistry";
        Set<String> fields = Set.of("CONFIG_CACHE", "DATAPACK_CACHE");
        ClassNode cn = readClass(bytes);
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        List<AbstractInsnNode> ops = realInsns(clinit.instructions);

        boolean changed = false;
        int matched = 0;
        for (int i = 0; i + 3 < ops.size(); i++) {
            AbstractInsnNode n0 = ops.get(i);
            AbstractInsnNode n1 = ops.get(i + 1);
            AbstractInsnNode n2 = ops.get(i + 2);
            AbstractInsnNode n3 = ops.get(i + 3);
            if (!(n3 instanceof FieldInsnNode fi)
                    || fi.getOpcode() != Opcodes.PUTSTATIC
                    || !owner.equals(fi.owner)
                    || !fields.contains(fi.name)
                    || !"Ljava/util/Map;".equals(fi.desc)) {
                continue;
            }
            if (!(n0 instanceof TypeInsnNode ti)
                    || ti.getOpcode() != Opcodes.NEW
                    || n1.getOpcode() != Opcodes.DUP
                    || !(n2 instanceof MethodInsnNode mi)
                    || mi.getOpcode() != Opcodes.INVOKESPECIAL
                    || !"<init>".equals(mi.name)
                    || !"()V".equals(mi.desc)) {
                throw new IllegalStateException("Unexpected init for " + owner + "." + fi.name);
            }
            if ("java/util/concurrent/ConcurrentHashMap".equals(ti.desc)
                    && "java/util/concurrent/ConcurrentHashMap".equals(mi.owner)) {
                matched++;
            } else if ("java/util/HashMap".equals(ti.desc) && "java/util/HashMap".equals(mi.owner)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
                matched++;
            } else {
                throw new IllegalStateException("Unexpected map type " + ti.desc + " for " + fi.name);
            }
        }
        if (matched != fields.size()) {
            throw new IllegalStateException("Expected 2 cache maps in TooltipColorRegistry, matched " + matched);
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 2. supplementaries ConfettiColors.of(DyeColor...): IntList.of() -> new IntArrayList() ---

    private static byte[] patchConfettiColors(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = requireMethod(
            cn,
            "of",
            "([Lnet/minecraft/world/item/DyeColor;)"
                + "Lnet/mehvahdjukaar/supplementaries/common/items/components/ConfettiColors;");
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        if (ops.size() >= 4
                && ops.get(0) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && "it/unimi/dsi/fastutil/ints/IntArrayList".equals(ti.desc)
                && ops.get(1).getOpcode() == Opcodes.DUP
                && isMethod(ops.get(2), Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/ints/IntArrayList", "<init>", "()V")
                && isVar(ops.get(3), Opcodes.ASTORE, 1)) {
            return null;
        }
        if (ops.size() >= 2
                && isMethod(ops.get(0), Opcodes.INVOKESTATIC, "it/unimi/dsi/fastutil/ints/IntList", "of", "()Lit/unimi/dsi/fastutil/ints/IntList;")
                && isVar(ops.get(1), Opcodes.ASTORE, 1)) {
            InsnList rep = new InsnList();
            rep.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/ints/IntArrayList"));
            rep.add(new InsnNode(Opcodes.DUP));
            rep.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/ints/IntArrayList", "<init>", "()V", false));
            mn.instructions.insertBefore(ops.get(0), rep);
            mn.instructions.remove(ops.get(0));
            return writeClass(cn);
        }
        throw new IllegalStateException("Unexpected ConfettiColors.of(DyeColor...) prologue");
    }

    // --- 3. tacz JEI categories: guard empty ItemStack in createDrawableIngredient ---

    private static byte[] patchTaczCategory(byte[] bytes, String owner) {
        String helperName = "oalgocraft$safeDrawableIngredient";
        String helperDesc =
            "(Lmezz/jei/api/helpers/IGuiHelper;"
                + "Lmezz/jei/api/ingredients/IIngredientType;"
                + "Ljava/lang/Object;)"
                + "Lmezz/jei/api/gui/drawable/IDrawable;";
        String origDesc =
            "(Lmezz/jei/api/ingredients/IIngredientType;Ljava/lang/Object;)"
                + "Lmezz/jei/api/gui/drawable/IDrawable;";

        ClassNode cn = readClass(bytes);
        boolean changed = false;
        int sites = 0;

        for (MethodNode mn : cn.methods) {
            if (!"<init>".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode n : realInsns(mn.instructions)) {
                if (isMethod(n, Opcodes.INVOKEINTERFACE, "mezz/jei/api/helpers/IGuiHelper", "createDrawableIngredient", origDesc)) {
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
                    changed = true;
                    sites++;
                } else if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                    sites++;
                }
            }
        }
        if (sites != 1) {
            throw new IllegalStateException("Expected 1 createDrawableIngredient site in " + owner + ", found " + sites);
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode lBlank = new LabelNode();
            LabelNode lNormal = new LabelNode();
            Object[] locals = new Object[] {
                "mezz/jei/api/helpers/IGuiHelper",
                "mezz/jei/api/ingredients/IIngredientType",
                "java/lang/Object",
            };
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lBlank));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
            h.instructions.add(lBlank);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, locals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "mezz/jei/api/helpers/IGuiHelper",
                "createBlankDrawable",
                "(II)Lmezz/jei/api/gui/drawable/IDrawableStatic;",
                true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lNormal);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, locals, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "mezz/jei/api/helpers/IGuiHelper", "createDrawableIngredient", origDesc, true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 3;
            h.maxLocals = 3;
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 4. JER VillagersHelper.initRegistry: guard missing client TRADE_SET / VILLAGER_TRADE ---

    private static byte[] patchVillagersHelper(byte[] bytes) {
        String owner = "jeresources/util/VillagersHelper";
        String helperName = "oalgocraft$hasTradeRegistries";
        String helperDesc = "()Z";

        ClassNode cn = readClass(bytes);
        MethodNode mn = requireMethod(cn, "initRegistry", "(Ljeresources/registry/VillagerRegistry;)V");
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean changed = false;

        boolean guarded = ops.size() >= 3
            && isMethod(ops.get(0), Opcodes.INVOKESTATIC, owner, helperName, helperDesc)
            && ops.get(1).getOpcode() == Opcodes.IFNE
            && ops.get(2).getOpcode() == Opcodes.RETURN;

        if (!guarded) {
            if (ops.size() < 4
                    || !isMethod(ops.get(0), Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;")
                    || !isField(ops.get(1), Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;")) {
                throw new IllegalStateException("Unexpected VillagersHelper.initRegistry prologue");
            }
            InsnList pre = new InsnList();
            LabelNode lCont = new LabelNode();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
            pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(lCont);
            pre.add(new FrameNode(
                Opcodes.F_FULL, 1, new Object[] {"jeresources/registry/VillagerRegistry"}, 0, new Object[0]));
            mn.instructions.insertBefore(mn.instructions.getFirst(), pre);
            changed = true;
        }

        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode lFalse = new LabelNode();
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            h.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "TRADE_SET", "Lnet/minecraft/resources/ResourceKey;"));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookup", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "VILLAGER_TRADE", "Lnet/minecraft/resources/ResourceKey;"));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookup", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lFalse);
            h.instructions.add(new FrameNode(
                Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 5. AE2 JEIPlugin.registerP2PAttunement: skip missing/empty tag tunnels ---

    private static byte[] patchAe2JeiPlugin(byte[] bytes) {
        String owner = "appeng/client/integrations/jei/JEIPlugin";
        String helperName = "oalgocraft$addTagAttunement";
        String helperDesc = "(Ljava/util/List;Ljava/util/Map$Entry;)V";

        ClassNode cn = readClass(bytes);
        MethodNode mn = requireMethod(
            cn, "registerP2PAttunement", "(Lmezz/jei/api/registration/IRecipeRegistration;)V");
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean changed = false;

        boolean alreadyPatched = false;
        for (AbstractInsnNode n : ops) {
            if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                alreadyPatched = true;
                break;
            }
        }

        if (!alreadyPatched) {
            int getOrThrowIdx = -1;
            for (int i = 0; i < ops.size(); i++) {
                if (isMethod(
                        ops.get(i),
                        Opcodes.INVOKEINTERFACE,
                        "net/minecraft/core/DefaultedRegistry",
                        "getOrThrow",
                        "(Lnet/minecraft/tags/TagKey;)Lnet/minecraft/core/HolderSet$Named;")) {
                    getOrThrowIdx = i;
                    break;
                }
            }
            if (getOrThrowIdx < 7 || getOrThrowIdx + 14 >= ops.size()) {
                throw new IllegalStateException("Unexpected JEIPlugin.registerP2PAttunement getOrThrow location");
            }
            int start = getOrThrowIdx - 7;
            int end = getOrThrowIdx + 14;
            boolean match = isVar(ops.get(start), Opcodes.ALOAD, 2)
                && ops.get(start + 1) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && "appeng/client/integrations/jei/AttunementDisplay".equals(ti.desc)
                && ops.get(start + 2).getOpcode() == Opcodes.DUP
                && isField(ops.get(start + 3), Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;")
                && isVar(ops.get(start + 4), Opcodes.ALOAD, 4)
                && isMethod(ops.get(end - 1), Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z")
                && ops.get(end).getOpcode() == Opcodes.POP;
            if (!match) {
                throw new IllegalStateException("Unexpected JEIPlugin.registerP2PAttunement tag loop body");
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
            mn.instructions.insertBefore(ops.get(start), rep);
            for (int k = start; k <= end; k++) {
                mn.instructions.remove(ops.get(k));
            }
            changed = true;
        }

        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode lRet = new LabelNode();
            h.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/tags/TagKey"));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "get", "(Lnet/minecraft/tags/TagKey;)Ljava/util/Optional;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/HolderSet$Named"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "size", "()I", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRet));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new TypeInsnNode(Opcodes.NEW, "appeng/client/integrations/jei/AttunementDisplay"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, INGREDIENT, "of", "(Lnet/minecraft/core/HolderSet;)" + INGREDIENT_DESC, false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/chat/Component"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "appeng/core/localization/ItemModText", "P2P_TAG_ATTUNEMENT", "Lappeng/core/localization/ItemModText;"));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "appeng/core/localization/ItemModText", "text", "()Lnet/minecraft/network/chat/MutableComponent;", false));
            h.instructions.add(new InsnNode(Opcodes.AASTORE));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL,
                "appeng/client/integrations/jei/AttunementDisplay",
                "<init>",
                "(" + INGREDIENT_DESC + "Lnet/minecraft/world/item/Item;[Lnet/minecraft/network/chat/Component;)V",
                false));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(lRet);
            h.instructions.add(new FrameNode(
                Opcodes.F_FULL, 2, new Object[] {"java/util/List", "java/util/Map$Entry"}, 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 9;
            h.maxLocals = 4;
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // --- 6. herbalbrews TeaKettleCategory: filterOutTag returns null instead of empty Ingredient ---

    private static byte[] patchTeaKettleCategory(byte[] bytes) {
        String owner = "net/satisfy/herbalbrews/core/compat/jei/category/TeaKettleCategory";
        ClassNode cn = readClass(bytes);
        boolean changed = false;

        MethodNode filter = requireMethod(cn, "filterOutTag", "(" + INGREDIENT_DESC + ")" + INGREDIENT_DESC);
        List<AbstractInsnNode> fops = realInsns(filter.instructions);
        boolean filterMatched = false;
        for (int i = 0; i + 2 < fops.size(); i++) {
            if (fops.get(i).getOpcode() == Opcodes.IFEQ) {
                if (fops.get(i + 1).getOpcode() == Opcodes.ACONST_NULL
                        && fops.get(i + 2).getOpcode() == Opcodes.GOTO) {
                    filterMatched = true;
                    break;
                }
                if (i + 3 < fops.size()
                        && isMethod(fops.get(i + 1), Opcodes.INVOKESTATIC, "java/util/stream/Stream", "empty", "()Ljava/util/stream/Stream;")
                        && isMethod(fops.get(i + 2), Opcodes.INVOKESTATIC, INGREDIENT, "of", "(Ljava/util/stream/Stream;)" + INGREDIENT_DESC)
                        && fops.get(i + 3).getOpcode() == Opcodes.GOTO) {
                    filter.instructions.insertBefore(fops.get(i + 1), new InsnNode(Opcodes.ACONST_NULL));
                    filter.instructions.remove(fops.get(i + 1));
                    filter.instructions.remove(fops.get(i + 2));
                    changed = true;
                    filterMatched = true;
                    break;
                }
            }
        }
        if (!filterMatched) {
            throw new IllegalStateException("Unexpected TeaKettleCategory.filterOutTag empty branch");
        }

        MethodNode setRec = requireMethod(
            cn,
            "setRecipe",
            "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;"
                + "Lnet/satisfy/herbalbrews/core/recipe/TeaKettleRecipe;"
                + "Lmezz/jei/api/recipe/IFocusGroup;)V");
        changed |= swapIngredientIsEmptyWithHelper(cn, owner, setRec, 11);
        return changed ? writeClass(cn) : null;
    }

    // --- 7. culturaldelights VatRecipeCategory: null-guard VatRecipe.getContainer().isEmpty() ---

    private static byte[] patchVatRecipeCategory(byte[] bytes) {
        String owner = "com/baisylia/culturaldelights/integration/jei/VatRecipeCategory";
        ClassNode cn = readClass(bytes);
        MethodNode setRec = requireMethod(
            cn,
            "setRecipe",
            "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;"
                + "Lnet/minecraft/world/item/crafting/RecipeHolder;"
                + "Lmezz/jei/api/recipe/IFocusGroup;)V");
        boolean changed = swapGetContainerIsEmptyWithHelper(cn, owner, setRec);
        return changed ? writeClass(cn) : null;
    }

    private static boolean swapIngredientIsEmptyWithHelper(ClassNode cn, String owner, MethodNode mn, int varIdx) {
        String helperName = "oalgocraft$isNullOrEmpty";
        String helperDesc = "(" + INGREDIENT_DESC + ")Z";
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean changed = false;
        int matched = 0;
        for (int i = 1; i < ops.size(); i++) {
            if (!isVar(ops.get(i - 1), Opcodes.ALOAD, varIdx)) {
                continue;
            }
            AbstractInsnNode cur = ops.get(i);
            if (isMethod(cur, Opcodes.INVOKEVIRTUAL, INGREDIENT, "isEmpty", "()Z")) {
                mn.instructions.set(cur, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
                changed = true;
                matched++;
            } else if (isMethod(cur, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                matched++;
            }
        }
        if (matched != 1) {
            throw new IllegalStateException("Expected 1 Ingredient.isEmpty() in " + owner + ", matched " + matched);
        }
        if (ensureIsNullOrEmptyHelper(cn, helperName, helperDesc)) {
            changed = true;
        }
        return changed;
    }

    private static boolean swapGetContainerIsEmptyWithHelper(ClassNode cn, String owner, MethodNode mn) {
        String helperName = "oalgocraft$isNullOrEmpty";
        String helperDesc = "(" + INGREDIENT_DESC + ")Z";
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean changed = false;
        int matched = 0;
        for (int i = 1; i < ops.size(); i++) {
            if (!isMethod(ops.get(i - 1), Opcodes.INVOKEVIRTUAL, "com/baisylia/culturaldelights/recipes/VatRecipe", "getContainer", "()" + INGREDIENT_DESC)) {
                continue;
            }
            AbstractInsnNode cur = ops.get(i);
            if (isMethod(cur, Opcodes.INVOKEVIRTUAL, INGREDIENT, "isEmpty", "()Z")) {
                mn.instructions.set(cur, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
                changed = true;
                matched++;
            } else if (isMethod(cur, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                matched++;
            }
        }
        if (matched != 1) {
            throw new IllegalStateException("Expected 1 getContainer().isEmpty() in " + owner + ", matched " + matched);
        }
        if (ensureIsNullOrEmptyHelper(cn, helperName, helperDesc)) {
            changed = true;
        }
        return changed;
    }

    private static boolean ensureIsNullOrEmptyHelper(ClassNode cn, String name, String desc) {
        if (findMethod(cn, name, desc) != null) {
            return false;
        }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        LabelNode lTrue = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "isEmpty", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lTrue);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {INGREDIENT}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 1;
        h.maxLocals = 1;
        cn.methods.add(h);
        return true;
    }

    // --- Helpers ---

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == opcode
            && owner.equals(f.owner)
            && name.equals(f.name)
            && desc.equals(f.desc);
    }

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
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

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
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


def find_executable(name: str, fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for cand in fallbacks:
        if cand.is_file():
            return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    javac_bin = find_executable(
        "javac",
        [Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe")],
    )
    java_bin = find_executable(
        "java",
        [
            Path(local_app_data) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe",
            Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe"),
        ],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_run8_jei_") as tmp:
        src = Path(tmp) / "SwarmRun8JeiPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun8JeiPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_nested_jar_bytes(label: str, raw: bytes) -> int:
    issues = 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as nzf:
            bad = nzf.testzip()
            if bad is not None:
                print(f"CORRUPT_NESTED_JAR: {label} :: {bad}", file=sys.stderr)
                return 1
            for info in nzf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {label} :: {info.filename}", file=sys.stderr)
                    issues += 1
    except zipfile.BadZipFile as exc:
        print(f"BAD_NESTED_JAR: {label} -> {exc}", file=sys.stderr)
        issues += 1
    return issues


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    if fname in STORED_NESTED_JARS and (
                        info.compress_type != zipfile.ZIP_STORED or info.file_size != info.compress_size
                    ):
                        print(
                            f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename} "
                            f"(method={info.compress_type}, size={info.file_size}, csize={info.compress_size})",
                            file=sys.stderr,
                        )
                        issues += 1
                    issues += check_nested_jar_bytes(f"{fname} :: {info.filename}", zf.read(info.filename))
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 8 (MC 26.4) N12 & N13 JEI patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Run 8 JEI --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
