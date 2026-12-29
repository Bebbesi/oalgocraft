#!/usr/bin/env python3
"""K30 Runtime & Multi-Mod Suite Bytecode/Resource Patcher (MC 26.4 / Java 25).

Encodes all 7 verified K30 live-QA runtime fixes across the 20 K30 suites:

  1. Mekanism-Suite-26.4.jar:
     - Splits `MEKMM_*` entries out of `META-INF/enumextensions.json` into
       `META-INF/enumextensions_mekmm.json` (6 entries) leaving `mekanism`'s
       27 entries in `META-INF/enumextensions.json`, and binds
       `enumExtensions = "META-INF/enumextensions_mekmm.json"` on `[[mods]]`
       `modId = "mekmm"` in `META-INF/neoforge.mods.toml`.
     - Strips the 112 dead `data/mekanism_extras/` `mekmm`-compat factory
       recipes (56) and block loot tables (56) referencing unregistered blocks.
  2. Explicit `@EventBusSubscriber(modid=...)` stamping across K30 suites
     (`TaCZ-Suite-26.4.jar`, `SecurityCraft-26.4.jar`) via stdlib JVMS
     classfile annotation editor so FML 13 never registers listeners N times.
  3. CC-Suite-26.4.jar:
     - Rewrites legacy `"recipe": "<id>"` in `data/dysoncubeproject/advancement/**/*.json`
       (`minecraft:recipe_unlocked` criterion conditions and rewards) to MC 26.4
       `"recipes": ["<id>"]`.
  4. AE2-Suite-26.4.jar:
     - Migrates `data/megacells/recipe/cells/mega_soul_cell_housing.json`
       `inputFluid.fluid` -> MC 26.4 `SizedFluidIngredient` `inputFluid.ingredient`.
  5. ImmersiveEngineering-Suite-26.4.jar:
     - Verifies `immersivecooking` carries the lazy `ItemStackTemplate` codec
       (`ICDualCodecs`) and deferred `RecipeReloadListener.flushPending()` on
       `ServerStartedEvent` (`ImmersiveCooking`); full source patch documented
       in `port/patches/immersivecooking/README.md`.
  6. JustDireThings-Suite-26.4.jar (ASM `COMPUTE_MAXS` ONLY):
     - Adds `oalgo$safeGet(ModConfigSpec$ConfigValue)` fallback (`getDefault()`
       on `IllegalStateException`) and rewrites `ModConfigSpec$*Value.get()` in
       `FuelCanister` and `LargeFuelCanisterItem`.
     - Rewrites `JDTECommands.register` `.requires(...)` lambdas to
       `Commands.hasPermission(new PermissionCheck$Require(Permissions.COMMANDS_*))`.
  7. All 20 K30 Suites (ASM `COMPUTE_MAXS` ONLY):
     - Rewrites direct Brigadier argument factory calls
       (`Integer/Long/Float/Double/Bool/StringArgumentType.*`) feeding
       `ArgumentType` command builders into MC 26.4 `SerializableArgument`
       wrappers (`net/minecraft/commands/arguments/{Integer,Long,Float,Double,Boolean,String}Argument`).
  8. K30 Loot Table Schema Migration (delegated to `patch_swarm_loot_26_4`):
     - Migrates legacy 1.21.1 `data/*/loot_table/**/*.json` (`conditions`/`functions`
       -> MC 26.4 `condition`/`modifier`) across newly added K30 mods (`AE2-Suite`
       [304], `KotlinAddons-Suite` [6], `SuperMartijn642-Suite` [1]; resolves
       `VanillaRegistries` `appgen` loot WARNs).
  9. JustDireThings-Suite-26.4.jar GUI Text Alpha (delegated to `patch_swarm_v24_gui_text_alpha_26_4`):
     - Fixes 24-bit RGB (alpha=0) GUI text calls in `JustDireThings-Suite-26.4.jar`
       (23 calls across 10 classes) that otherwise render invisible in MC 26.4.
  10. SecurityCraft-26.4.jar (ASM `COMPUTE_MAXS` ONLY):
     - Patches `net/geforcemods/securitycraft/misc/Tips.isOutdated()Z` to
       `ICONST_0; IRETURN` (`return false;`), fixing the fatal login NPE when
       `VersionChecker.getResult(IModInfo)` returns `null`.
  11. AE2-Suite-26.4.jar (`rechiseledae` animated Fusion textures):
     - Adds explicit `"width"`/`"height"` inside `"animation"` for the 4 non-square
       animated Fusion `fluix_block_{bricks,connecting,crushed,enchanted}.png.mcmeta`
       files (`64x16`, `80x16`, `80x16`, `128x96`) so `SpriteResourceLoader` loads
       them cleanly without errors.
  12. ImmersiveEngineering-Suite-26.4.jar & JustDireThings-Suite-26.4.jar (client models/blockstates):
     - Self-maps `map_Kd` `.mtl` textures inside all 9 `immersivecooking`
       `neoforge:obj` models (`cookpot*`/`food_fermenter*`/`slicer*`) and adds
       10 `assets/immersivecooking/blockstates/*_fluid_block.json` blockstates.
     - Maps `"missing"` texture in `justdirethings` `models/block/{energytransmitter,experienceholder,itemcollector}.json`.

Invariants enforced:
  - Strict `--check` (read-only, exit 0 iff all fixes present) and idempotent `--apply`.
  - ASM `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Explicit `FrameNode` (`F_SAME1`) on `oalgo$safeGet` catch block; guards against duplicate `(name, desc)`.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and strips `.SF/.RSA/.DSA/.EC` signatures.
  - Atomic temp-file write + `testzip()` verification.

Usage:
  python -B port/tools/patch_k30_runtime_26_4.py --check <mods_dir_or_jar>...
  python -B port/tools/patch_k30_runtime_26_4.py --apply <mods_dir_or_jar>...
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fuse_k30_tech_suites_26_4 as fk30  # noqa: E402
import fuse_v5_suites_26_4 as fv5  # noqa: E402
import patch_swarm_loot_26_4 as psl  # noqa: E402
import patch_swarm_v24_gui_text_alpha_26_4 as pgta  # noqa: E402
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

K30_SUITE_JARS: tuple[str, ...] = tuple(spec.output for spec in fk30.K30_SUITE_SPECS)

# Package-prefix -> explicit modId mapping for K30 unscoped @EventBusSubscriber stamping.
K30_EBS_PACKAGE_MAP: dict[str, tuple[tuple[str, str], ...]] = {
    "TaCZ-Suite-26.4.jar": (
        ("com/tacz/guns/", "tacz"),
        ("me/xjqsh/lrtactical/", "lrtactical"),
        ("com/mafuyu404/taczaddon/", "taczaddon"),
        ("com/victoriomods/taczballisticbreaching/", "tacz_tactical_breaching"),
    ),
    "SecurityCraft-26.4.jar": (
        ("net/geforcemods/securitycraft/", "securitycraft"),
    ),
}

JDT_SAFEGET_CLASSES: frozenset[str] = frozenset(
    {
        "com/direwolf20/justdirethings/common/items/FuelCanister.class",
        "com/jdte/common/items/LargeFuelCanisterItem.class",
    }
)
JDTE_COMMANDS_CLASS = "com/jdte/common/commands/JDTECommands.class"
SC_TIPS_CLASS = "net/geforcemods/securitycraft/misc/Tips.class"
AE2_SOUL_HOUSING_RECIPE = "data/megacells/recipe/cells/mega_soul_cell_housing.json"

# AE2-Suite rechiseledae non-square 2-frame Fusion animated sprites requiring explicit frame dims.
RECHISELEDAE_ANIM_DIMS: dict[str, tuple[int, int]] = {
    "assets/rechiseledae/textures/block/fluix_block_bricks.png.mcmeta": (64, 16),
    "assets/rechiseledae/textures/block/fluix_block_connecting.png.mcmeta": (80, 16),
    "assets/rechiseledae/textures/block/fluix_block_crushed.png.mcmeta": (80, 16),
    "assets/rechiseledae/textures/block/fluix_block_enchanted.png.mcmeta": (128, 96),
}

# ImmersiveEngineering-Suite immersivecooking fluid blocks missing blockstate JSONs.
IMMERSIVECOOKING_FLUID_BLOCKS: tuple[str, ...] = (
    "apple_juice_fluid_block",
    "honey_fluid_block",
    "red_grapejuice_fluid_block",
    "red_jungle_grapejuice_fluid_block",
    "red_savanna_grapejuice_fluid_block",
    "red_taiga_grapejuice_fluid_block",
    "white_grapejuice_fluid_block",
    "white_jungle_grapejuice_fluid_block",
    "white_savanna_grapejuice_fluid_block",
    "white_taiga_grapejuice_fluid_block",
)

# JustDireThings-Suite block models referencing #missing.
JDT_MISSING_TEXTURE_MODELS: dict[str, str] = {
    "assets/justdirethings/models/block/energytransmitter.json": "justdirethings:block/energytransmitter",
    "assets/justdirethings/models/block/experienceholder.json": "justdirethings:block/experienceholder",
    "assets/justdirethings/models/block/itemcollector.json": "justdirethings:block/itemcollector",
}

BRIGADIER_MARKER = b"com/mojang/brigadier/arguments/"

# Batched Java ASM 9 checker & transformer (COMPUTE_MAXS ONLY, zero COMPUTE_FRAMES).
ASM_HELPER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public final class K30RuntimeAsmPatcher {
    private static final String MOD_CONFIG_PREFIX = "net/neoforged/neoforge/common/ModConfigSpec$";
    private static final String CONFIG_VALUE_OWNER = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
    private static final String SAFE_GET_NAME = "oalgo$safeGet";
    private static final String SAFE_GET_DESC =
        "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;";
    private static final String ARG_TYPE_DESC = "Lcom/mojang/brigadier/arguments/ArgumentType;";

    private static final class BrigTarget {
        final String newOwner;
        final String newName;
        final String newDesc;
        BrigTarget(String o, String n, String d) { newOwner = o; newName = n; newDesc = d; }
    }

    private static final Map<String, BrigTarget> BRIG_MAP = new HashMap<>();
    static {
        // IntegerArgumentType -> net/minecraft/commands/arguments/IntegerArgument
        BRIG_MAP.put("com/mojang/brigadier/arguments/IntegerArgumentType.integer()Lcom/mojang/brigadier/arguments/IntegerArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/IntegerArgument", "integer", "()" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/IntegerArgumentType.integer(I)Lcom/mojang/brigadier/arguments/IntegerArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/IntegerArgument", "integer", "(I)" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/IntegerArgumentType.integer(II)Lcom/mojang/brigadier/arguments/IntegerArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/IntegerArgument", "integer", "(II)" + ARG_TYPE_DESC));
        // LongArgumentType -> net/minecraft/commands/arguments/LongArgument
        BRIG_MAP.put("com/mojang/brigadier/arguments/LongArgumentType.longArg()Lcom/mojang/brigadier/arguments/LongArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/LongArgument", "longArg", "()" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/LongArgumentType.longArg(J)Lcom/mojang/brigadier/arguments/LongArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/LongArgument", "longArg", "(J)" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/LongArgumentType.longArg(JJ)Lcom/mojang/brigadier/arguments/LongArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/LongArgument", "longArg", "(JJ)" + ARG_TYPE_DESC));
        // FloatArgumentType -> net/minecraft/commands/arguments/FloatArgument
        BRIG_MAP.put("com/mojang/brigadier/arguments/FloatArgumentType.floatArg()Lcom/mojang/brigadier/arguments/FloatArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/FloatArgument", "floatArg", "()" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/FloatArgumentType.floatArg(F)Lcom/mojang/brigadier/arguments/FloatArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/FloatArgument", "floatArg", "(F)" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/FloatArgumentType.floatArg(FF)Lcom/mojang/brigadier/arguments/FloatArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/FloatArgument", "floatArg", "(FF)" + ARG_TYPE_DESC));
        // DoubleArgumentType -> net/minecraft/commands/arguments/DoubleArgument
        BRIG_MAP.put("com/mojang/brigadier/arguments/DoubleArgumentType.doubleArg()Lcom/mojang/brigadier/arguments/DoubleArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/DoubleArgument", "doubleArg", "()" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/DoubleArgumentType.doubleArg(D)Lcom/mojang/brigadier/arguments/DoubleArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/DoubleArgument", "doubleArg", "(D)" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/DoubleArgumentType.doubleArg(DD)Lcom/mojang/brigadier/arguments/DoubleArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/DoubleArgument", "doubleArg", "(DD)" + ARG_TYPE_DESC));
        // BoolArgumentType -> net/minecraft/commands/arguments/BooleanArgument
        BRIG_MAP.put("com/mojang/brigadier/arguments/BoolArgumentType.bool()Lcom/mojang/brigadier/arguments/BoolArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/BooleanArgument", "bool", "()" + ARG_TYPE_DESC));
        // StringArgumentType -> net/minecraft/commands/arguments/StringArgument
        BRIG_MAP.put("com/mojang/brigadier/arguments/StringArgumentType.word()Lcom/mojang/brigadier/arguments/StringArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/StringArgument", "word", "()" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/StringArgumentType.string()Lcom/mojang/brigadier/arguments/StringArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/StringArgument", "string", "()" + ARG_TYPE_DESC));
        BRIG_MAP.put("com/mojang/brigadier/arguments/StringArgumentType.greedyString()Lcom/mojang/brigadier/arguments/StringArgumentType;",
            new BrigTarget("net/minecraft/commands/arguments/StringArgument", "greedyString", "()" + ARG_TYPE_DESC));
    }

    private static boolean isMixinClass(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextRealInsn(AbstractInsnNode node) {
        AbstractInsnNode cur = node.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static boolean isSafeArgumentConsumer(AbstractInsnNode callNode) {
        AbstractInsnNode next = nextRealInsn(callNode);
        if (next instanceof MethodInsnNode mn) {
            // Direct feed to Commands.argument(String, ArgumentType) or any method taking ArgumentType
            return mn.desc.contains(ARG_TYPE_DESC);
        }
        return false;
    }

    private static boolean isConfigValueGet(AbstractInsnNode insn) {
        if (insn.getOpcode() != Opcodes.INVOKEVIRTUAL || !(insn instanceof MethodInsnNode mn)) {
            return false;
        }
        return "get".equals(mn.name)
            && "()Ljava/lang/Object;".equals(mn.desc)
            && (CONFIG_VALUE_OWNER.equals(mn.owner) || mn.owner.startsWith(MOD_CONFIG_PREFIX));
    }

    private static String detectLambdaPermissionField(ClassNode cn, String lambdaName, String lambdaDesc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(lambdaName) && m.desc.equals(lambdaDesc)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode fn) {
                        if ("net/minecraft/server/permissions/Permissions".equals(fn.owner)) {
                            return fn.name;
                        }
                    }
                }
            }
        }
        return null;
    }

    private static MethodNode buildSafeGetMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SAFE_GET_NAME,
            SAFE_GET_DESC,
            null,
            null
        );
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/IllegalStateException"));
        mn.instructions.add(tryStart);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONFIG_VALUE_OWNER, "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(tryEnd);
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(catchHandler);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONFIG_VALUE_OWNER, "getDefault", "()Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: K30RuntimeAsmPatcher <check|apply> <manifest.tsv>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        List<String> lines = Files.readAllLines(Path.of(args[1]), StandardCharsets.UTF_8);

        for (String line : lines) {
            if (line.isBlank()) continue;
            String[] parts = line.split("\t");
            String modeFlags = parts[0]; // comma-separated: safeget,jdte_requires,brigadier
            Path inPath = Path.of(parts[1]);
            Path outPath = Path.of(parts[2]);

            byte[] raw = Files.readAllBytes(inPath);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            // HARD INVARIANT: flags=0 (never EXPAND_FRAMES)
            cr.accept(cn, 0);

            if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION | Opcodes.ACC_MODULE)) != 0 || isMixinClass(cn)) {
                System.out.println("SKIP\t" + inPath);
                continue;
            }

            Set<String> flags = new HashSet<>(Arrays.asList(modeFlags.split(",")));
            List<String> changes = new ArrayList<>();

            // 1. FuelCanister / LargeFuelCanisterItem oalgo$safeGet
            if (flags.contains("safeget")) {
                boolean hasSafeGet = false;
                for (MethodNode m : cn.methods) {
                    if (SAFE_GET_NAME.equals(m.name) && SAFE_GET_DESC.equals(m.desc)) {
                        hasSafeGet = true;
                        break;
                    }
                }
                int rewritten = 0;
                for (MethodNode m : cn.methods) {
                    if (SAFE_GET_NAME.equals(m.name) && SAFE_GET_DESC.equals(m.desc)) continue;
                    for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (isConfigValueGet(insn)) {
                            MethodInsnNode rep = new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, SAFE_GET_NAME, SAFE_GET_DESC, false
                            );
                            m.instructions.set(insn, rep);
                            insn = rep;
                            rewritten++;
                        }
                    }
                }
                if (rewritten > 0 || !hasSafeGet) {
                    if (!hasSafeGet) {
                        cn.methods.add(buildSafeGetMethod());
                    }
                    changes.add("safeget:" + rewritten);
                }
            }

            // 2. JDTECommands.register .requires(lambda) -> Commands.hasPermission(new PermissionCheck$Require(...))
            if (flags.contains("jdte_requires")) {
                int reqFixed = 0;
                for (MethodNode m : cn.methods) {
                    if (!"register".equals(m.name)
                        || !"(Lnet/neoforged/neoforge/event/RegisterCommandsEvent;)V".equals(m.desc)) {
                        continue;
                    }
                    for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn instanceof InvokeDynamicInsnNode indy
                            && "test".equals(indy.name)
                            && "()Ljava/util/function/Predicate;".equals(indy.desc)) {
                            AbstractInsnNode next = nextRealInsn(indy);
                            if (!(next instanceof MethodInsnNode rmn) || !"requires".equals(rmn.name)) {
                                continue;
                            }
                            if (indy.bsmArgs != null && indy.bsmArgs.length >= 2 && indy.bsmArgs[1] instanceof Handle h) {
                                String permField = detectLambdaPermissionField(cn, h.getName(), h.getDesc());
                                if (permField != null) {
                                    InsnList seq = new InsnList();
                                    seq.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/server/permissions/PermissionCheck$Require"));
                                    seq.add(new InsnNode(Opcodes.DUP));
                                    seq.add(new FieldInsnNode(
                                        Opcodes.GETSTATIC,
                                        "net/minecraft/server/permissions/Permissions",
                                        permField,
                                        "Lnet/minecraft/server/permissions/Permission;"
                                    ));
                                    seq.add(new MethodInsnNode(
                                        Opcodes.INVOKESPECIAL,
                                        "net/minecraft/server/permissions/PermissionCheck$Require",
                                        "<init>",
                                        "(Lnet/minecraft/server/permissions/Permission;)V",
                                        false
                                    ));
                                    seq.add(new MethodInsnNode(
                                        Opcodes.INVOKESTATIC,
                                        "net/minecraft/commands/Commands",
                                        "hasPermission",
                                        "(Lnet/minecraft/server/permissions/PermissionCheck;)Lnet/minecraft/server/permissions/PermissionProviderCheck;",
                                        false
                                    ));
                                    AbstractInsnNode prev = indy.getPrevious();
                                    m.instructions.insertBefore(indy, seq);
                                    m.instructions.remove(indy);
                                    insn = prev != null ? prev : m.instructions.getFirst();
                                    reqFixed++;
                                }
                            }
                        }
                    }
                }
                if (reqFixed > 0) {
                    changes.add("jdte_requires:" + reqFixed);
                }
            }

            // 3. SecurityCraft Tips.isOutdated()Z -> return false;
            if (flags.contains("sc_tips_isoutdated")) {
                for (MethodNode m : cn.methods) {
                    if (!"isOutdated".equals(m.name) || !"()Z".equals(m.desc)) continue;
                    List<AbstractInsnNode> real = new ArrayList<>();
                    for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (!(insn instanceof LabelNode || insn instanceof LineNumberNode || insn instanceof FrameNode)) {
                            real.add(insn);
                        }
                    }
                    boolean alreadyPatched = real.size() == 2
                        && real.get(0).getOpcode() == Opcodes.ICONST_0
                        && real.get(1).getOpcode() == Opcodes.IRETURN;
                    if (!alreadyPatched) {
                        m.instructions.clear();
                        if (m.tryCatchBlocks != null) m.tryCatchBlocks.clear();
                        if (m.localVariables != null) m.localVariables.clear();
                        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        m.instructions.add(new InsnNode(Opcodes.IRETURN));
                        changes.add("sc_tips_isoutdated:1");
                    }
                }
            }

            // 4. 6-Factory Brigadier -> MC 26.4 SerializableArgument rewrite
            if (flags.contains("brigadier")) {
                int brigFixed = 0;
                for (MethodNode m : cn.methods) {
                    for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode mn) {
                            String key = mn.owner + "." + mn.name + mn.desc;
                            BrigTarget target = BRIG_MAP.get(key);
                            if (target != null && isSafeArgumentConsumer(mn)) {
                                mn.owner = target.newOwner;
                                mn.name = target.newName;
                                mn.desc = target.newDesc;
                                brigFixed++;
                            }
                        }
                    }
                }
                if (brigFixed > 0) {
                    changes.add("brigadier:" + brigFixed);
                }
            }

            if (changes.isEmpty()) {
                System.out.println("OK\t" + inPath);
            } else {
                if (apply) {
                    // HARD INVARIANT: COMPUTE_MAXS ONLY — NEVER COMPUTE_FRAMES!
                    ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    Files.write(outPath, cw.toByteArray());
                }
                System.out.println("PENDING\t" + inPath + "\t" + String.join(",", changes));
            }
        }
    }
}
"""


def _check_or_patch_mekanism_resources(
    zf: zipfile.ZipFile,
) -> tuple[dict[str, bytes], set[str], list[str]]:
    """Return (replacements, removals, pending_notes) for Mekanism-Suite JSON/TOML fixes."""
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    notes: list[str] = []
    names = set(zf.namelist())

    # 1a. Split META-INF/enumextensions.json -> META-INF/enumextensions_mekmm.json
    if "META-INF/enumextensions.json" in names:
        ee = json.loads(zf.read("META-INF/enumextensions.json").decode("utf-8-sig"))
        entries = ee.get("entries", [])
        mekmm_entries = [e for e in entries if str(e.get("name", "")).startswith("MEKMM_")]
        other_entries = [e for e in entries if not str(e.get("name", "")).startswith("MEKMM_")]
        if mekmm_entries:
            notes.append(f"mekanism_enumextensions_split({len(mekmm_entries)})")
            replacements["META-INF/enumextensions.json"] = (
                json.dumps({"entries": other_entries}, indent=2, ensure_ascii=False) + "\n"
            ).encode("utf-8")
            existing_mekmm: list[dict] = []
            if "META-INF/enumextensions_mekmm.json" in names:
                existing_mekmm = json.loads(
                    zf.read("META-INF/enumextensions_mekmm.json").decode("utf-8-sig")
                ).get("entries", [])
            seen_keys = {fv5.canonical_json_key(e) for e in existing_mekmm}
            merged_mekmm = list(existing_mekmm)
            for e in mekmm_entries:
                ck = fv5.canonical_json_key(e)
                if ck not in seen_keys:
                    seen_keys.add(ck)
                    merged_mekmm.append(e)
            replacements["META-INF/enumextensions_mekmm.json"] = (
                json.dumps({"entries": merged_mekmm}, indent=2, ensure_ascii=False) + "\n"
            ).encode("utf-8")

    # Verify neoforge.mods.toml binds enumExtensions on mekmm when enumextensions_mekmm.json exists
    if "META-INF/neoforge.mods.toml" in names and (
        "META-INF/enumextensions_mekmm.json" in names
        or "META-INF/enumextensions_mekmm.json" in replacements
    ):
        raw_toml = zf.read("META-INF/neoforge.mods.toml")
        doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
        toml_dirty = False
        for m in doc.get("mods", []):
            if m.get("modId") == "mekmm" and m.get("enumExtensions") != "META-INF/enumextensions_mekmm.json":
                m["enumExtensions"] = "META-INF/enumextensions_mekmm.json"
                toml_dirty = True
        if toml_dirty:
            notes.append("mekanism_toml_enumextensions_mekmm")
            txt = fv5.serialize_toml(doc)
            tomllib.loads(txt)
            replacements["META-INF/neoforge.mods.toml"] = txt.encode("utf-8")

    # 1b. Strip 112 dead data/mekanism_extras/ mekmm factory recipes & block loot tables
    dead = [n for n in sorted(names) if fk30.is_dead_mekanism_extras_mekmm_entry(n)]
    if dead:
        notes.append(f"mekanism_extras_dead_mekmm({len(dead)})")
        removals.update(dead)

    return replacements, removals, notes


def _check_or_patch_cc_dyson_advancements(
    zf: zipfile.ZipFile,
) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    for name in sorted(zf.namelist()):
        if not (name.startswith("data/dysoncubeproject/advancement/") and name.endswith(".json")):
            continue
        raw = zf.read(name)
        obj = json.loads(raw.decode("utf-8-sig"))
        dirty = False
        criteria = obj.get("criteria")
        if isinstance(criteria, dict):
            for crit in criteria.values():
                if not isinstance(crit, dict):
                    continue
                if crit.get("trigger") != "minecraft:recipe_unlocked":
                    continue
                cond = crit.get("conditions")
                if isinstance(cond, dict) and "recipe" in cond:
                    rec = cond.pop("recipe")
                    existing = cond.get("recipes")
                    if isinstance(existing, list):
                        if rec not in existing:
                            existing.append(rec)
                    else:
                        cond["recipes"] = [rec] if isinstance(rec, str) else list(rec)
                    dirty = True
        rewards = obj.get("rewards")
        if isinstance(rewards, dict) and "recipe" in rewards:
            rec = rewards.pop("recipe")
            existing = rewards.get("recipes")
            if isinstance(existing, list):
                if rec not in existing:
                    existing.append(rec)
            else:
                rewards["recipes"] = [rec] if isinstance(rec, str) else list(rec)
            dirty = True
        if dirty:
            replacements[name] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            notes.append(f"dyson_adv({Path(name).name})")
    return replacements, notes


def _check_or_patch_ae2_soul_housing(
    zf: zipfile.ZipFile,
) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    names = set(zf.namelist())
    if AE2_SOUL_HOUSING_RECIPE in names:
        obj = json.loads(zf.read(AE2_SOUL_HOUSING_RECIPE).decode("utf-8-sig"))
        inp = obj.get("inputFluid")
        if isinstance(inp, dict) and "fluid" in inp and "ingredient" not in inp:
            val = inp.pop("fluid")
            inp["ingredient"] = val
            replacements[AE2_SOUL_HOUSING_RECIPE] = (
                json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
            ).encode("utf-8")
            notes.append("ae2_mega_soul_cell_housing_ingredient")
    # Fix rechiseledae non-square animated Fusion .png.mcmeta frame dimensions
    anim_fixed = 0
    for mcmeta_path, (width, height) in RECHISELEDAE_ANIM_DIMS.items():
        if mcmeta_path not in names:
            continue
        obj = json.loads(zf.read(mcmeta_path).decode("utf-8-sig"))
        anim = obj.get("animation")
        if isinstance(anim, dict) and (anim.get("width") != width or anim.get("height") != height):
            anim["width"] = width
            anim["height"] = height
            replacements[mcmeta_path] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            anim_fixed += 1
    if anim_fixed:
        notes.append(f"rechiseledae_anim_dims({anim_fixed})")
    return replacements, notes


def _parse_obj_mtl_textures(zf: zipfile.ZipFile, names: set[str], obj_ref: str) -> list[str]:
    """Resolve an OBJ resource reference (ns:models/...) to its non-variable map_Kd textures."""
    if ":" in obj_ref:
        ns, rel = obj_ref.split(":", 1)
    else:
        ns, rel = "minecraft", obj_ref
    obj_path = f"assets/{ns}/{rel}"
    if obj_path not in names:
        return []
    obj_txt = zf.read(obj_path).decode("utf-8-sig", errors="replace")
    obj_dir = obj_path.rsplit("/", 1)[0]
    textures: list[str] = []
    seen: set[str] = set()
    for mtl_name in re.findall(r"^\s*mtllib\s+(\S+)", obj_txt, re.M):
        mtl_path = f"{obj_dir}/{mtl_name.strip()}"
        if mtl_path not in names:
            continue
        mtl_txt = zf.read(mtl_path).decode("utf-8-sig", errors="replace")
        for tex in re.findall(r"^\s*map_Kd\s+(\S+)", mtl_txt, re.M):
            t = tex.strip()
            if not t or t.startswith("#"):
                continue
            if t not in seen:
                seen.add(t)
                textures.append(t)
    return textures


def _patch_obj_model_node(node: object, zf: zipfile.ZipFile, names: set[str]) -> bool:
    """Recursively self-map map_Kd textures on every neoforge:obj node in a model JSON."""
    if not isinstance(node, dict):
        return False
    dirty = False
    if node.get("loader") == "neoforge:obj" and isinstance(node.get("model"), str):
        model_ref = node["model"]
        if model_ref.startswith("immersivecooking:"):
            mtl_textures = _parse_obj_mtl_textures(zf, names, model_ref)
            if mtl_textures:
                tex_dict = node.get("textures")
                if not isinstance(tex_dict, dict):
                    tex_dict = {}
                    node["textures"] = tex_dict
                    dirty = True
                for tex in mtl_textures:
                    if tex_dict.get(tex) != tex:
                        tex_dict[tex] = tex
                        dirty = True
                if "particle" not in tex_dict:
                    tex_dict["particle"] = mtl_textures[0]
                    dirty = True
    for val in node.values():
        if isinstance(val, dict):
            if _patch_obj_model_node(val, zf, names):
                dirty = True
        elif isinstance(val, list):
            for item in val:
                if _patch_obj_model_node(item, zf, names):
                    dirty = True
    return dirty


def _check_or_patch_ie_immersivecooking_assets(
    zf: zipfile.ZipFile,
) -> tuple[dict[str, bytes], list[str]]:
    """Fix immersivecooking neoforge:obj MTL texture mappings & missing fluid blockstates."""
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    names = set(zf.namelist())
    if "uk/akkiserver/immersivecooking/ImmersiveCooking.class" not in names:
        return replacements, notes

    obj_models_fixed = 0
    for name in sorted(names):
        if not (name.startswith("assets/immersivecooking/models/") and name.endswith(".json")):
            continue
        obj = json.loads(zf.read(name).decode("utf-8-sig"))
        if _patch_obj_model_node(obj, zf, names):
            replacements[name] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            obj_models_fixed += 1
    if obj_models_fixed:
        notes.append(f"immersivecooking_obj_textures({obj_models_fixed})")

    fluid_bs_added = 0
    water_bs = (json.dumps({"variants": {"": {"model": "minecraft:block/water"}}}, indent=2) + "\n").encode("utf-8")
    for block_name in IMMERSIVECOOKING_FLUID_BLOCKS:
        bs_path = f"assets/immersivecooking/blockstates/{block_name}.json"
        if bs_path not in names:
            replacements[bs_path] = water_bs
            fluid_bs_added += 1
    if fluid_bs_added:
        notes.append(f"immersivecooking_fluid_blockstates({fluid_bs_added})")
    return replacements, notes


def _check_or_patch_jdt_missing_textures(
    zf: zipfile.ZipFile,
) -> tuple[dict[str, bytes], list[str]]:
    """Map #missing texture in 3 JustDireThings block models to eliminate ModelManager WARNs."""
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    names = set(zf.namelist())
    fixed = 0
    for model_path, tex_ref in JDT_MISSING_TEXTURE_MODELS.items():
        if model_path not in names:
            continue
        obj = json.loads(zf.read(model_path).decode("utf-8-sig"))
        tex = obj.get("textures")
        if isinstance(tex, dict) and tex.get("missing") != tex_ref:
            tex["missing"] = tex_ref
            replacements[model_path] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            fixed += 1
    if fixed:
        notes.append(f"jdt_missing_textures({fixed})")
    return replacements, notes


def _check_immersivecooking_runtime(zf: zipfile.ZipFile) -> list[str]:
    """Verify immersivecooking includes the lazy ItemStackTemplate & ServerStartedEvent fixes."""
    issues: list[str] = []
    names = set(zf.namelist())
    ic_main = "uk/akkiserver/immersivecooking/ImmersiveCooking.class"
    ic_codecs = "uk/akkiserver/immersivecooking/common/codec/ICDualCodecs.class"
    ic_reload = "uk/akkiserver/immersivecooking/common/crafting/RecipeReloadListener.class"
    if ic_main not in names:
        return issues
    main_raw = zf.read(ic_main)
    if b"ServerStartedEvent" not in main_raw or b"flushPending" not in main_raw:
        issues.append("immersivecooking_missing_server_started_flushPending (see port/patches/immersivecooking/README.md)")
    if ic_codecs in names:
        codecs_raw = zf.read(ic_codecs)
        if b"ItemStackTemplate" not in codecs_raw or b"LAZY_RESULT_CODEC" not in codecs_raw:
            issues.append("immersivecooking_missing_lazy_ItemStackTemplate (see port/patches/immersivecooking/README.md)")
    if ic_reload in names:
        reload_raw = zf.read(ic_reload)
        if b"flushPending" not in reload_raw:
            issues.append("immersivecooking_missing_RecipeReloadListener_flushPending (see port/patches/immersivecooking/README.md)")
    return issues


def _check_or_patch_k30_loot_tables(
    zf: zipfile.ZipFile,
    removals: set[str],
    apply_mode: bool,
) -> tuple[dict[str, bytes], list[str]]:
    """Migrate legacy 1.21.1 loot_table JSONs using patch_swarm_loot_26_4."""
    replacements: dict[str, bytes] = {}
    changed_count = 0
    for name in sorted(zf.namelist()):
        if name in removals:
            continue
        if not name.startswith("data/") or not name.endswith(".json"):
            continue
        parts = name.split("/")
        if len(parts) < 4 or parts[2] != "loot_table" or name in psl.SKIP_ENTRIES:
            continue
        try:
            obj = json.loads(zf.read(name).decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        local_stats: Counter[str] = Counter()
        migrated = psl.migrate_loot_table(obj, local_stats)
        if migrated != obj:
            changed_count += 1
            if apply_mode:
                serialized = (json.dumps(migrated, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                json.loads(serialized.decode("utf-8"))
                replacements[name] = serialized
    notes = [f"k30_loot_tables({changed_count})"] if changed_count else []
    return replacements, notes


def _check_or_patch_jdt_gui_text_alpha(
    jars: list[Path],
    apply_mode: bool,
) -> tuple[dict[Path, dict[str, bytes]], dict[Path, list[str]]]:
    """Check/patch 24-bit RGB (alpha=0) GUI text in JustDireThings-Suite-26.4.jar."""
    jdt_jars = [j for j in jars if j.name == "JustDireThings-Suite-26.4.jar"]
    if not jdt_jars:
        return {}, {}
    jdt_jar = jdt_jars[0]
    replacements: dict[Path, dict[str, bytes]] = {}
    notes: dict[Path, list[str]] = {}
    with tempfile.TemporaryDirectory(prefix="oalgo_k30_gta_") as td:
        pending_lines, out_dir = pgta.find_pending(jars, Path(td))
        for line in pending_lines:
            jar_name, cls_cnt, call_cnt = line.split("\t")
            if jar_name != jdt_jar.name:
                continue
            notes[jdt_jar] = [f"jdt_gui_text_alpha({call_cnt}_calls/{cls_cnt}_cls)"]
            if apply_mode:
                changed = pgta.read_tree(out_dir / jdt_jar.name)
                if changed:
                    replacements[jdt_jar] = changed
    return replacements, notes


def _check_or_patch_ebs_classes(
    jar_name: str,
    zf: zipfile.ZipFile,
) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    pkg_rules = K30_EBS_PACKAGE_MAP.get(jar_name, ())
    if not pkg_rules:
        return replacements, notes
    count = 0
    for name in sorted(zf.namelist()):
        if not name.endswith(".class"):
            continue
        target_modid: str | None = None
        for prefix, mid in pkg_rules:
            if name.startswith(prefix):
                target_modid = mid
                break
        if target_modid is None:
            continue
        raw = zf.read(name)
        if b"EventBusSubscriber" not in raw:
            continue
        patched, changed = fv5.scope_event_bus_subscriber(raw, target_modid)
        if changed:
            replacements[name] = patched
            count += 1
    if count:
        notes.append(f"ebs_scoped({count})")
    return replacements, notes


def _run_batched_asm(
    candidates: list[tuple[Path, str, str, bytes]],
    apply_mode: bool,
    asm_dir: str | None = None,
) -> tuple[dict[tuple[Path, str], bytes], dict[tuple[Path, str], str]]:
    """Run ASM helper once across all candidate classes.

    candidates: list of (jar_path, entry_name, comma_flags, class_bytes)
    Returns: (patched_bytes_by_key, pending_reason_by_key)
    """
    if not candidates:
        return {}, {}

    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_k30_asm_") as td:
        tdir = Path(td)
        src = tdir / "K30RuntimeAsmPatcher.java"
        src.write_text(ASM_HELPER_JAVA, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "--release", "25", "-cp", asm_cp, str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        manifest_lines: list[str] = []
        idx_to_key: dict[str, tuple[Path, str]] = {}
        idx_to_out: dict[str, Path] = {}
        for i, (jar_path, entry_name, flags, raw) in enumerate(candidates):
            in_p = tdir / f"in_{i}.class"
            out_p = tdir / f"out_{i}.class"
            in_p.write_bytes(raw)
            key_str = str(in_p)
            idx_to_key[key_str] = (jar_path, entry_name)
            idx_to_out[key_str] = out_p
            manifest_lines.append(f"{flags}\t{in_p}\t{out_p}")

        manifest_p = tdir / "manifest.tsv"
        manifest_p.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

        run = subprocess.run(
            [
                java_exe,
                "-XX:AOTMode=off",
                "-cp",
                f"{tdir}{os.pathsep}{asm_cp}",
                "K30RuntimeAsmPatcher",
                "apply" if apply_mode else "check",
                str(manifest_p),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.returncode != 0:
            raise RuntimeError(f"K30RuntimeAsmPatcher failed:\n{run.stdout}\n{run.stderr}")

        patched: dict[tuple[Path, str], bytes] = {}
        pending: dict[tuple[Path, str], str] = {}
        for line in run.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[0] == "PENDING":
                in_key = parts[1]
                reason = parts[2]
                key = idx_to_key[in_key]
                pending[key] = reason
                if apply_mode:
                    out_p = idx_to_out[in_key]
                    if out_p.is_file():
                        patched[key] = out_p.read_bytes()
        return patched, pending


def _rewrite_jar_with_changes(
    jar_path: Path,
    replacements: dict[str, bytes],
    removals: set[str],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".k30_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in removals:
                    continue
                if name in written:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                written.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    out_zi.compress_type = zipfile.ZIP_STORED
                elif info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)

            # Append any brand-new entries (e.g. META-INF/enumextensions_mekmm.json)
            for name in sorted(replacements):
                if name in written or name in removals:
                    continue
                zi = zipfile.ZipInfo(name, date_time=(2026, 4, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, zi, replacements[name])
                written.add(name)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _resolve_target_jars(paths: list[Path]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        rp = p.resolve()
        if rp.is_dir():
            for name in K30_SUITE_JARS:
                cand = rp / name
                if cand.is_file() and cand not in seen:
                    seen.add(cand)
                    jars.append(cand)
        elif rp.is_file() and rp.suffix.lower() == ".jar":
            if rp not in seen:
                seen.add(rp)
                jars.append(rp)
        else:
            raise FileNotFoundError(f"Target path not found: {p}")
    return jars


def process_targets(targets: list[Path], apply_mode: bool, asm_dir: str | None = None) -> int:
    jars = _resolve_target_jars(targets)
    if not jars:
        print("ERROR: no K30 suite JARs found in target path(s).", file=sys.stderr)
        return 2

    per_jar_replacements: dict[Path, dict[str, bytes]] = {j: {} for j in jars}
    per_jar_removals: dict[Path, set[str]] = {j: set() for j in jars}
    per_jar_notes: dict[Path, list[str]] = {j: [] for j in jars}
    hard_errors: list[str] = []
    asm_candidates: list[tuple[Path, str, str, bytes]] = []

    for jar_path in jars:
        jname = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            if jname == "Mekanism-Suite-26.4.jar":
                rep, rem, notes = _check_or_patch_mekanism_resources(zf)
                per_jar_replacements[jar_path].update(rep)
                per_jar_removals[jar_path].update(rem)
                per_jar_notes[jar_path].extend(notes)

            if jname == "CC-Suite-26.4.jar":
                rep, notes = _check_or_patch_cc_dyson_advancements(zf)
                per_jar_replacements[jar_path].update(rep)
                per_jar_notes[jar_path].extend(notes)

            if jname == "AE2-Suite-26.4.jar":
                rep, notes = _check_or_patch_ae2_soul_housing(zf)
                per_jar_replacements[jar_path].update(rep)
                per_jar_notes[jar_path].extend(notes)

            if jname == "ImmersiveEngineering-Suite-26.4.jar":
                ic_issues = _check_immersivecooking_runtime(zf)
                for iss in ic_issues:
                    hard_errors.append(f"{jname}: {iss}")
                rep, notes = _check_or_patch_ie_immersivecooking_assets(zf)
                per_jar_replacements[jar_path].update(rep)
                per_jar_notes[jar_path].extend(notes)

            if jname == "JustDireThings-Suite-26.4.jar":
                rep, notes = _check_or_patch_jdt_missing_textures(zf)
                per_jar_replacements[jar_path].update(rep)
                per_jar_notes[jar_path].extend(notes)

            ebs_rep, ebs_notes = _check_or_patch_ebs_classes(jname, zf)
            per_jar_replacements[jar_path].update(ebs_rep)
            per_jar_notes[jar_path].extend(ebs_notes)

            loot_rep, loot_notes = _check_or_patch_k30_loot_tables(
                zf, per_jar_removals[jar_path], apply_mode=apply_mode
            )
            per_jar_replacements[jar_path].update(loot_rep)
            per_jar_notes[jar_path].extend(loot_notes)

            # Collect ASM bytecode candidates (fast pre-filter)
            for name in sorted(zf.namelist()):
                if not name.endswith(".class"):
                    continue
                flags: list[str] = []
                raw: bytes | None = None

                if jname == "JustDireThings-Suite-26.4.jar" and name in JDT_SAFEGET_CLASSES:
                    flags.append("safeget")
                if jname == "JustDireThings-Suite-26.4.jar" and name == JDTE_COMMANDS_CLASS:
                    flags.append("jdte_requires")
                if jname == "SecurityCraft-26.4.jar" and name == SC_TIPS_CLASS:
                    flags.append("sc_tips_isoutdated")

                if flags:
                    raw = per_jar_replacements[jar_path].get(name) or zf.read(name)
                    if BRIGADIER_MARKER in raw:
                        flags.append("brigadier")
                else:
                    cand_raw = per_jar_replacements[jar_path].get(name) or zf.read(name)
                    if BRIGADIER_MARKER in cand_raw:
                        raw = cand_raw
                        flags.append("brigadier")

                if flags and raw is not None:
                    asm_candidates.append((jar_path, name, ",".join(flags), raw))

    asm_patched, asm_pending = _run_batched_asm(asm_candidates, apply_mode=apply_mode, asm_dir=asm_dir)
    for (jar_path, entry_name), reason in sorted(asm_pending.items()):
        per_jar_notes[jar_path].append(f"asm:{Path(entry_name).stem}({reason})")
    if apply_mode:
        for (jar_path, entry_name), new_bytes in asm_patched.items():
            per_jar_replacements[jar_path][entry_name] = new_bytes

    gta_rep, gta_notes = _check_or_patch_jdt_gui_text_alpha(jars, apply_mode=apply_mode)
    for j, nlist in gta_notes.items():
        per_jar_notes[j].extend(nlist)
    if apply_mode:
        for j, cmap in gta_rep.items():
            # Never clobber earlier ASM edits on the same class; GuiTextAlpha targets GUI screens only.
            for ename, ebytes in cmap.items():
                if ename not in per_jar_replacements[j]:
                    per_jar_replacements[j][ename] = ebytes

    if hard_errors:
        for e in hard_errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    pending_jars = [j for j in jars if per_jar_notes[j]]
    if not apply_mode:
        for j in jars:
            if per_jar_notes[j]:
                print(f"PENDING  {j.name}: {', '.join(per_jar_notes[j])}")
            else:
                print(f"OK       {j.name}")
        print(f"CHECK SUMMARY: {len(jars)} jar(s) checked, {len(pending_jars)} pending")
        return 1 if pending_jars else 0

    # --apply mode
    applied = 0
    for j in jars:
        rep = per_jar_replacements[j]
        rem = per_jar_removals[j]
        if not rep and not rem:
            print(f"CLEAN    {j.name}")
            continue
        _rewrite_jar_with_changes(j, rep, rem)
        applied += 1
        print(f"APPLIED  {j.name}: {', '.join(per_jar_notes[j])}")
    print(f"APPLY SUMMARY: {len(jars)} jar(s) scanned, {applied} modified")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 K30 Runtime Suite Patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether all K30 runtime fixes are applied")
    mode.add_argument("--apply", action="store_true", help="Apply missing K30 runtime fixes in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    parser.add_argument("targets", nargs="+", type=Path, help="Mods directory or individual suite JAR path(s)")
    args = parser.parse_args()
    try:
        return process_targets(args.targets, apply_mode=args.apply, asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
