#!/usr/bin/env python3
"""Deterministic, idempotent C4-style StreamCodec.unit patcher for OalgoCraft (MC 26.4).

MC 26.4 `StreamCodec.unit(expected)` (`StreamCodec$3.encode`) throws `IllegalStateException`
unless `value.equals(expected)`. When a recipe serializer pairs `MapCodec.unit(Supplier -> new T())`
with `StreamCodec.unit(new T() / INSTANCE)` and `T` lacks `equals()`, syncing recipes on player
join kicks the player.

Strictly scoped to the 5 C4 jars:
  1. `Zeta-26.4-1.1-41.jar` — `org.violetmoon.zeta.recipe.ZetaDyeRecipe` (stateful: `category`,
     `dyeablesRegistry`, `serializer`). Rewrites the 2-arg constructor to pass `this` to both
     `MapCodec.unit(this)` and `StreamCodec.unit(this)` before assigning `this.serializer` (also
     eliminating the latent `serializer == null` bug on the previously constructed eager instance
     passed to `StreamCodec.unit(new ZetaDyeRecipe(cat, reg, this::getSerializer))`). Drops the
     now-unused synthetic `lambda$new$0` and rebuilds the constant pool without dead BootstrapMethods.
  2. `deep_aether-26.4-1.1.5.1.jar` — `io.github.razordevs.deep_aether.recipe.FloatyScarfColoring`
     (verified stateless, 0 instance fields). Rewrites `<clinit>` to allocate one
     `FloatyScarfColoring` local and pass it to both `MapCodec.unit(inst)` and `StreamCodec.unit(inst)`.
  3. `dungeonsdelight-neoforge-26.4-1.5.2.jar` —
     `net.yirmiri.dungeonsdelight.common.block.monster_pot.MonsterFoodServingRecipe`
     (verified stateless, 0 instance fields). Rewrites `<clinit>` so `MAP_CODEC` uses
     `MapCodec.unit(INSTANCE)` matching `STREAM_CODEC = StreamCodec.unit(INSTANCE)`.
  4. `Quark-26.4-4.1-490.jar`:
     - `org.violetmoon.quark.content.tweaks.recipe.ElytraDuplicationRecipe` (verified stateless,
       0 instance fields). Rewrites `<clinit>` to share one local instance across `MapCodec.unit`
       (`CODEC`) and `StreamCodec.unit` (`STREAM_CODEC`).
     - `org.violetmoon.quark.content.tweaks.recipe.SlabToBlockRecipe` (has non-volatile mutable
       re-entrancy guard `private boolean locked` read outside `synchronized` in `matches()`).
       Keeps separate server/client instances to avoid singleplayer thread-sharing race on `locked`,
       and adds `equals(Object)` (`o != null && o.getClass() == this.getClass()`) and `hashCode()`
       (`this.getClass().hashCode()`).
  5. `tacz-neoforge-26.4-1.2.0-hotfix2.jar` — `com.tacz.guns.init.ModRecipe.lambda$static$2()`
     for `GunPegboardDyeRecipe` (verified stateless, 0 instance fields). Rewrites `lambda$static$2`
     to share one local `GunPegboardDyeRecipe` instance across `MapCodec.unit` and `StreamCodec.unit`.

Usage:
    python port/tools/patch_swarm_c4_26_4.py --check [mods_dir] [--asm-dir <dir>]
    python port/tools/patch_swarm_c4_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

DETERMINISTIC_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

# Strictly scoped to the 5 C4 jars.
OWNED_JARS = {
    "Zeta-26.4-1.1-41.jar",
    "deep_aether-26.4-1.1.5.1.jar",
    "dungeonsdelight-neoforge-26.4-1.5.2.jar",
    "Quark-26.4-4.1-490.jar",
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
}

ASM_SPECS = (
    ("zeta_dye", "Zeta-26.4-1.1-41.jar", "org/violetmoon/zeta/recipe/ZetaDyeRecipe.class"),
    (
        "floaty_scarf",
        "deep_aether-26.4-1.1.5.1.jar",
        "io/github/razordevs/deep_aether/recipe/FloatyScarfColoring.class",
    ),
    (
        "monster_food",
        "dungeonsdelight-neoforge-26.4-1.5.2.jar",
        "net/yirmiri/dungeonsdelight/common/block/monster_pot/MonsterFoodServingRecipe.class",
    ),
    (
        "quark_elytra",
        "Quark-26.4-4.1-490.jar",
        "org/violetmoon/quark/content/tweaks/recipe/ElytraDuplicationRecipe.class",
    ),
    (
        "quark_slab",
        "Quark-26.4-4.1-490.jar",
        "org/violetmoon/quark/content/tweaks/recipe/SlabToBlockRecipe.class",
    ),
    (
        "tacz_pegboard_recipe_check",
        "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
        "com/tacz/guns/crafting/GunPegboardDyeRecipe.class",
    ),
    (
        "tacz_mod_recipe",
        "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
        "com/tacz/guns/init/ModRecipe.class",
    ),
)

JAVA_ASM_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public class SwarmC4AsmPatcher {
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    private static final String MAP_CODEC_UNIT_SUP =
            "(Ljava/util/function/Supplier;)Lcom/mojang/serialization/MapCodec;";
    private static final String MAP_CODEC_UNIT_OBJ =
            "(Ljava/lang/Object;)Lcom/mojang/serialization/MapCodec;";
    private static final String STREAM_CODEC = "net/minecraft/network/codec/StreamCodec";
    private static final String STREAM_CODEC_UNIT_OBJ =
            "(Ljava/lang/Object;)Lnet/minecraft/network/codec/StreamCodec;";
    private static final String RECIPE_SERIALIZER = "net/minecraft/world/item/crafting/RecipeSerializer";
    private static final String RECIPE_SERIALIZER_INIT =
            "(Lcom/mojang/serialization/MapCodec;Lnet/minecraft/network/codec/StreamCodec;)V";
    private static final String CUSTOM_RECIPE = "net/minecraft/world/item/crafting/CustomRecipe";

    public static void main(String[] args) throws Exception {
        if (args.length < 3 || args.length % 2 == 0) {
            System.err.println("Usage: SwarmC4AsmPatcher <--check|--apply> <kind> <classFile> [...]");
            System.exit(2);
        }
        boolean checkOnly = "--check".equals(args[0]);
        int needed = 0;
        for (int i = 1; i < args.length; i += 2) {
            String kind = args[i];
            Path clsPath = Paths.get(args[i + 1]);
            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, 0);

            String detail;
            switch (kind) {
                case "zeta_dye":
                    detail = patchZetaDye(cn);
                    break;
                case "floaty_scarf":
                    detail = patchFloatyScarf(cn);
                    break;
                case "monster_food":
                    detail = patchMonsterFood(cn);
                    break;
                case "quark_elytra":
                    detail = patchQuarkElytra(cn);
                    break;
                case "quark_slab":
                    detail = patchQuarkSlab(cn);
                    break;
                case "tacz_pegboard_recipe_check":
                    assertStateless(cn);
                    detail = null;
                    break;
                case "tacz_mod_recipe":
                    detail = patchTaczModRecipe(cn);
                    break;
                default:
                    throw new IllegalArgumentException("Unknown kind: " + kind);
            }

            if (detail == null) {
                System.out.println("ASM_OK " + kind);
                continue;
            }
            needed++;
            if (checkOnly) {
                System.out.println("ASM_NEEDED " + kind + ": " + detail);
                continue;
            }

            // Fresh ClassWriter drops dead BootstrapMethods / constant pool entries from removed INDYs.
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();

            // Structural bytecode validation (no external classpath required).
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

            Files.write(clsPath, out);
            System.out.println("ASM_PATCHED " + kind + ": " + detail);
        }
        if (checkOnly && needed > 0) {
            System.exit(10);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasNew(MethodNode mn, String internalName) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && internalName.equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void assertStateless(ClassNode cn) {
        List<String> instFields = new ArrayList<>();
        for (FieldNode fn : cn.fields) {
            if ((fn.access & Opcodes.ACC_STATIC) == 0) {
                instFields.add(fn.name + ":" + fn.desc);
            }
        }
        if (!instFields.isEmpty()) {
            throw new IllegalStateException(cn.name + " is not stateless: " + instFields);
        }
    }

    private static void resetBody(MethodNode mn) {
        if (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty()) {
            throw new IllegalStateException("Unexpected try-catch in " + mn.name + mn.desc);
        }
        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    private static String patchZetaDye(ClassNode cn) {
        String owner = "org/violetmoon/zeta/recipe/ZetaDyeRecipe";
        String ctorDesc = "(Lnet/minecraft/world/item/crafting/CraftingBookCategory;"
                + "Lorg/violetmoon/zeta/registry/DyeablesRegistry;)V";
        MethodNode ctor = findMethod(cn, "<init>", ctorDesc);
        boolean hasUnitObj = hasCall(ctor, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ);
        boolean hasUnitSup = hasCall(ctor, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_SUP);
        boolean hasNestedNew = hasNew(ctor, owner);
        boolean hasDeadLambda = cn.methods.stream().anyMatch(m -> "lambda$new$0".equals(m.name));
        if (hasUnitObj && !hasUnitSup && !hasNestedNew && !hasDeadLambda) {
            return null;
        }
        if (!hasUnitSup || !hasNestedNew) {
            throw new IllegalStateException("Unexpected ZetaDyeRecipe.<init> shape");
        }
        resetBody(ctor);
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, CUSTOM_RECIPE, "<init>", "()V", false);
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitVarInsn(Opcodes.ALOAD, 1);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, owner, "category",
                "Lnet/minecraft/world/item/crafting/CraftingBookCategory;");
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitVarInsn(Opcodes.ALOAD, 2);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, owner, "dyeablesRegistry",
                "Lorg/violetmoon/zeta/registry/DyeablesRegistry;");
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitTypeInsn(Opcodes.NEW, RECIPE_SERIALIZER);
        ctor.visitInsn(Opcodes.DUP);
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ, false);
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", STREAM_CODEC_UNIT_OBJ, true);
        ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, RECIPE_SERIALIZER, "<init>", RECIPE_SERIALIZER_INIT, false);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, owner, "serializer",
                "Lnet/minecraft/world/item/crafting/RecipeSerializer;");
        ctor.visitInsn(Opcodes.RETURN);
        cn.methods.removeIf(m -> "lambda$new$0".equals(m.name));
        return "shared `this` across MapCodec.unit(this) & StreamCodec.unit(this) (also fixes null serializer); removed dead lambda$new$0";
    }

    private static String patchFloatyScarf(ClassNode cn) {
        assertStateless(cn);
        String owner = "io/github/razordevs/deep_aether/recipe/FloatyScarfColoring";
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean hasUnitObj = hasCall(clinit, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ);
        boolean hasUnitSup = hasCall(clinit, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_SUP);
        if (hasUnitObj && !hasUnitSup) {
            return null;
        }
        if (!hasUnitSup) {
            throw new IllegalStateException("Unexpected FloatyScarfColoring.<clinit> shape");
        }
        resetBody(clinit);
        clinit.visitTypeInsn(Opcodes.NEW, owner);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, owner, "<init>", "()V", false);
        clinit.visitVarInsn(Opcodes.ASTORE, 0);
        clinit.visitTypeInsn(Opcodes.NEW, RECIPE_SERIALIZER);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitVarInsn(Opcodes.ALOAD, 0);
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ, false);
        clinit.visitVarInsn(Opcodes.ALOAD, 0);
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", STREAM_CODEC_UNIT_OBJ, true);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, RECIPE_SERIALIZER, "<init>", RECIPE_SERIALIZER_INIT, false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "SERIALIZER",
                "Lnet/minecraft/world/item/crafting/RecipeSerializer;");
        clinit.visitInsn(Opcodes.RETURN);
        return "shared single local instance across MapCodec.unit & StreamCodec.unit in <clinit>";
    }

    private static String patchMonsterFood(ClassNode cn) {
        assertStateless(cn);
        String owner = "net/yirmiri/dungeonsdelight/common/block/monster_pot/MonsterFoodServingRecipe";
        String ownerDesc = "L" + owner + ";";
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean hasUnitObj = hasCall(clinit, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ);
        boolean hasUnitSup = hasCall(clinit, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_SUP);
        if (hasUnitObj && !hasUnitSup) {
            return null;
        }
        if (!hasUnitSup) {
            throw new IllegalStateException("Unexpected MonsterFoodServingRecipe.<clinit> shape");
        }
        resetBody(clinit);
        clinit.visitTypeInsn(Opcodes.NEW, owner);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, owner, "<init>", "()V", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "INSTANCE", ownerDesc);

        clinit.visitFieldInsn(Opcodes.GETSTATIC, owner, "INSTANCE", ownerDesc);
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ, false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "MAP_CODEC", "Lcom/mojang/serialization/MapCodec;");

        clinit.visitFieldInsn(Opcodes.GETSTATIC, owner, "INSTANCE", ownerDesc);
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", STREAM_CODEC_UNIT_OBJ, true);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;");

        clinit.visitTypeInsn(Opcodes.NEW, RECIPE_SERIALIZER);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitFieldInsn(Opcodes.GETSTATIC, owner, "MAP_CODEC", "Lcom/mojang/serialization/MapCodec;");
        clinit.visitFieldInsn(Opcodes.GETSTATIC, owner, "STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;");
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, RECIPE_SERIALIZER, "<init>", RECIPE_SERIALIZER_INIT, false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "SERIALIZER",
                "Lnet/minecraft/world/item/crafting/RecipeSerializer;");
        clinit.visitInsn(Opcodes.RETURN);
        return "reused existing INSTANCE in MapCodec.unit(INSTANCE) matching StreamCodec.unit(INSTANCE)";
    }

    private static String patchQuarkElytra(ClassNode cn) {
        assertStateless(cn);
        String owner = "org/violetmoon/quark/content/tweaks/recipe/ElytraDuplicationRecipe";
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean hasUnitObj = hasCall(clinit, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ);
        boolean hasUnitSup = hasCall(clinit, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_SUP);
        if (hasUnitObj && !hasUnitSup) {
            return null;
        }
        if (!hasUnitSup) {
            throw new IllegalStateException("Unexpected ElytraDuplicationRecipe.<clinit> shape");
        }
        resetBody(clinit);
        clinit.visitTypeInsn(Opcodes.NEW, owner);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, owner, "<init>", "()V", false);
        clinit.visitVarInsn(Opcodes.ASTORE, 0);

        clinit.visitVarInsn(Opcodes.ALOAD, 0);
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ, false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "CODEC", "Lcom/mojang/serialization/MapCodec;");

        clinit.visitVarInsn(Opcodes.ALOAD, 0);
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", STREAM_CODEC_UNIT_OBJ, true);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;");

        clinit.visitTypeInsn(Opcodes.NEW, RECIPE_SERIALIZER);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitFieldInsn(Opcodes.GETSTATIC, owner, "CODEC", "Lcom/mojang/serialization/MapCodec;");
        clinit.visitFieldInsn(Opcodes.GETSTATIC, owner, "STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;");
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, RECIPE_SERIALIZER, "<init>", RECIPE_SERIALIZER_INIT, false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, owner, "SERIALIZER",
                "Lnet/minecraft/world/item/crafting/RecipeSerializer;");
        clinit.visitInsn(Opcodes.RETURN);
        return "shared single local instance across MapCodec.unit (CODEC) & StreamCodec.unit (STREAM_CODEC)";
    }

    private static String patchQuarkSlab(ClassNode cn) {
        // Verify expected instance fields: only `private boolean locked` (mutable re-entrancy guard).
        List<String> instFields = new ArrayList<>();
        for (FieldNode fn : cn.fields) {
            if ((fn.access & Opcodes.ACC_STATIC) == 0) {
                instFields.add(fn.name + ":" + fn.desc);
            }
        }
        if (!instFields.equals(List.of("locked:Z"))) {
            throw new IllegalStateException("Unexpected SlabToBlockRecipe instance fields: " + instFields);
        }
        boolean hasEquals = cn.methods.stream()
                .anyMatch(m -> "equals".equals(m.name) && "(Ljava/lang/Object;)Z".equals(m.desc));
        boolean hasHash = cn.methods.stream()
                .anyMatch(m -> "hashCode".equals(m.name) && "()I".equals(m.desc));
        if (hasEquals && hasHash) {
            return null;
        }
        if (!hasEquals) {
            MethodNode eq = new MethodNode(Opcodes.ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
            Label notEq = new Label();
            eq.visitCode();
            eq.visitVarInsn(Opcodes.ALOAD, 1);
            eq.visitJumpInsn(Opcodes.IFNULL, notEq);
            eq.visitVarInsn(Opcodes.ALOAD, 1);
            eq.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false);
            eq.visitVarInsn(Opcodes.ALOAD, 0);
            eq.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false);
            eq.visitJumpInsn(Opcodes.IF_ACMPNE, notEq);
            eq.visitInsn(Opcodes.ICONST_1);
            eq.visitInsn(Opcodes.IRETURN);
            eq.visitLabel(notEq);
            eq.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
            eq.visitInsn(Opcodes.ICONST_0);
            eq.visitInsn(Opcodes.IRETURN);
            eq.visitMaxs(0, 0);
            eq.visitEnd();
            cn.methods.add(eq);
        }
        if (!hasHash) {
            MethodNode hc = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", "()I", null, null);
            hc.visitCode();
            hc.visitVarInsn(Opcodes.ALOAD, 0);
            hc.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false);
            hc.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "hashCode", "()I", false);
            hc.visitInsn(Opcodes.IRETURN);
            hc.visitMaxs(0, 0);
            hc.visitEnd();
            cn.methods.add(hc);
        }
        return "added exact-class equals/hashCode (keeps separate server/client instances to avoid `locked` race)";
    }

    private static String patchTaczModRecipe(ClassNode cn) {
        String recipeOwner = "com/tacz/guns/crafting/GunPegboardDyeRecipe";
        MethodNode m = findMethod(cn, "lambda$static$2",
                "()Lnet/minecraft/world/item/crafting/RecipeSerializer;");
        if (!hasNew(m, recipeOwner)) {
            throw new IllegalStateException("ModRecipe.lambda$static$2 does not construct " + recipeOwner);
        }
        boolean hasUnitObj = hasCall(m, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ);
        boolean hasUnitSup = hasCall(m, Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_SUP);
        if (hasUnitObj && !hasUnitSup) {
            return null;
        }
        if (!hasUnitSup) {
            throw new IllegalStateException("Unexpected ModRecipe.lambda$static$2 shape");
        }
        resetBody(m);
        m.visitTypeInsn(Opcodes.NEW, recipeOwner);
        m.visitInsn(Opcodes.DUP);
        m.visitMethodInsn(Opcodes.INVOKESPECIAL, recipeOwner, "<init>", "()V", false);
        m.visitVarInsn(Opcodes.ASTORE, 0);
        m.visitTypeInsn(Opcodes.NEW, RECIPE_SERIALIZER);
        m.visitInsn(Opcodes.DUP);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MAP_CODEC_UNIT_OBJ, false);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", STREAM_CODEC_UNIT_OBJ, true);
        m.visitMethodInsn(Opcodes.INVOKESPECIAL, RECIPE_SERIALIZER, "<init>", RECIPE_SERIALIZER_INIT, false);
        m.visitInsn(Opcodes.ARETURN);
        return "shared single local GunPegboardDyeRecipe across MapCodec.unit & StreamCodec.unit in lambda$static$2";
    }
}
"""


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    if not replacements:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".swarm_c4.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in seen:
                    continue
                seen.add(name)
                if name in replacements:
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, replacements[name])
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def find_asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    names = {Path(j).name for j in jars}
    for pref in ("asm-", "asm-tree-", "asm-util-"):
        if not any(n.startswith(pref) for n in names):
            raise FileNotFoundError(f"Missing {pref}*.jar under {asm_dir}")
    return os.pathsep.join(jars)


def run_asm(
    *,
    mods_dir: Path,
    apply: bool,
    asm_dir: Path,
    java_exe: Path,
    javac_exe: Path,
) -> tuple[list[str], list[str]]:
    cp = find_asm_classpath(asm_dir)
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac not found: {javac_exe}")
    if not java_exe.is_file():
        raise FileNotFoundError(f"java not found: {java_exe}")

    with tempfile.TemporaryDirectory(prefix="swarm_c4_") as td:
        td_path = Path(td)
        src = td_path / "SwarmC4AsmPatcher.java"
        src.write_text(JAVA_ASM_SRC, encoding="utf-8")
        comp = subprocess.run(
            [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        cmd = [str(java_exe), "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmC4AsmPatcher"]
        cmd.append("--apply" if apply else "--check")
        cls_files: dict[str, Path] = {}
        for kind, jar_name, entry in ASM_SPECS:
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                raise FileNotFoundError(f"Missing target jar: {jar_path}")
            with zipfile.ZipFile(jar_path, "r") as zf:
                data = zf.read(entry)
            p = td_path / f"{kind}.class"
            p.write_bytes(data)
            cls_files[kind] = p
            cmd.extend([kind, str(p)])

        run = subprocess.run(cmd, capture_output=True, text=True)
        if run.returncode not in (0, 10):
            raise RuntimeError(f"ASM patcher failed (rc={run.returncode}):\n{run.stdout}\n{run.stderr}")

        needed: list[str] = []
        patched: list[str] = []
        pending_writes: dict[str, dict[str, bytes]] = {}
        for line in run.stdout.splitlines():
            if line.startswith("ASM_NEEDED "):
                msg = line[len("ASM_NEEDED "):]
                kind = msg.split(":", 1)[0].strip()
                jar_name = next(j for k, j, _ in ASM_SPECS if k == kind)
                needed.append(f"{jar_name}: {msg}")
            elif line.startswith("ASM_PATCHED "):
                msg = line[len("ASM_PATCHED "):]
                kind = msg.split(":", 1)[0].strip()
                jar_name, entry = next((j, e) for k, j, e in ASM_SPECS if k == kind)
                pending_writes.setdefault(jar_name, {})[entry] = cls_files[kind].read_bytes()
                patched.append(f"{jar_name}: {msg}")
        for jar_name, repls in pending_writes.items():
            rewrite_jar_atomic(mods_dir / jar_name, repls)
        return needed, patched


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 C4 StreamCodec.unit patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify all C4 fixes are applied.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply all C4 fixes idempotently.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR, help="OW2 ASM 9.x library root.")
    parser.add_argument("--java", type=Path, default=DEFAULT_JAVA, help="Path to java executable.")
    parser.add_argument("--javac", type=Path, default=DEFAULT_JAVAC, help="Path to javac executable.")
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    needed, patched = run_asm(
        mods_dir=mods_dir,
        apply=is_apply,
        asm_dir=args.asm_dir,
        java_exe=args.java,
        javac_exe=args.javac,
    )

    if is_apply:
        if patched:
            for line in patched:
                print(f"[PATCHED] {line}")
            print(f"SUMMARY: applied {len(patched)} change(s) in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0
    if needed:
        for line in needed:
            print(f"[NEEDED] {line}")
        print(f"SUMMARY: {len(needed)} pending change(s) in {mods_dir}")
        return 1
    print(f"SUMMARY: OK (all {len(OWNED_JARS)} C4 jars verified clean) in {mods_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
