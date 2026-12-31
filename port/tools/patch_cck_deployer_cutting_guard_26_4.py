#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Guard Create Central Kitchen Farmer's Delight CuttingBoard Deployer & Saw recipe conversions.

Root cause:
  Create Central Kitchen's `CuttingBoardRecipeConverters.DEPLOYING` (`lambda$static$1`) and
  `SAWING` (`lambda$static$0`) call `recipe.placementInfo().ingredients().getFirst()`.
  Whenever a `CuttingBoardRecipe` has empty `placementInfo().ingredients()` (e.g., an empty-tag
  compat recipe or `PlacementInfo.NOT_PLACEABLE`), both `lambda$onDeployerRecipeSearch$0`
  (Deployer recipe search on both Dedicated Server and Client) and
  `SawBlockEntityMixin.addCuttingBoardRecipe` (Mechanical Saw recipe search) crash with:
      com.google.common.util.concurrent.UncheckedExecutionException: java.util.NoSuchElementException
        at java.util.List.getFirst(List.java:823)
        at CuttingBoardRecipeConverters.lambda$static$1(CuttingBoardRecipeConverters.java:60)

  Earlier patch `patch_swarm_p3t_create_suite_v17_26_4.py` guarded `canSaw` and
  `CCKJeiPluginMixin` via `CuttingBoardRecipeConverters.oalgo$safeConvert`, but left
  `CuttingBoardRecipeConverters.lambda$onDeployerRecipeSearch$0` and
  `SawBlockEntityMixin.addCuttingBoardRecipe` unguarded.

Bytecode fixes (ClassReader.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) + explicit FrameNodes only):
  1. `CuttingBoardRecipeConverters.lambda$onDeployerRecipeSearch$0(Level, RecipeWrapper)`:
     Replace the unguarded stream pipeline with a short-circuiting loop that skips null holders,
     non-automatable recipes, and recipes with null/empty `placementInfo().ingredients()`, wraps
     `placementInfo()` + `DEPLOYING.apply(holder)` in `try/catch (RuntimeException)`, and tests
     converted recipes via `lambda$onDeployerRecipeSearch$1(inv, level, converted)`.
  2. `SawBlockEntityMixin.addCuttingBoardRecipe(List)`:
     Route the unguarded `List.stream().filter(CAN_BE_AUTOMATED).map(SAWING)` segment through
     `CuttingBoardRecipeConverters.oalgo$safeConvert(list, false, SAWING).stream()`, preserving
     exact stack shape and existing StackMapTable frames.

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar and
existing stored entries kept ZIP_STORED, stale signatures stripped.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import atomic_replace, find_asm_classpath, find_java_tool, is_signature_entry, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

CONVERTERS_CLASS = (
    "plus/dragons/createcentralkitchen/integration/farmersdelight/recipe/CuttingBoardRecipeConverters.class"
)
SAW_MIXIN_CLASS = "plus/dragons/createcentralkitchen/mixin/farmersdelight/SawBlockEntityMixin.class"

JAVA_PATCHER_SRC = r"""
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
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
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CckDeployerCuttingGuardPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CCK_CONV =
            "plus/dragons/createcentralkitchen/integration/farmersdelight/recipe/CuttingBoardRecipeConverters";
    static final String SAW_MIXIN =
            "plus/dragons/createcentralkitchen/mixin/farmersdelight/SawBlockEntityMixin";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String RECIPE_WRAPPER = "com/simibubi/create/foundation/transfer/RecipeWrapper";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    static final String PLACEMENT_INFO = "net/minecraft/world/item/crafting/PlacementInfo";
    static final String MOD_RECIPE_TYPES = "vectorwing/farmersdelight/common/registry/ModRecipeTypes";
    static final String CREATE_RECIPE_ACCESS = "com/simibubi/create/foundation/recipe/CreateRecipeAccess";
    static final String ALL_RECIPE_TYPES = "com/simibubi/create/AllRecipeTypes";
    static final String RECIPE_CONVERTER = "plus/dragons/createdragonsplus/common/recipe/RecipeConverter";

    static final String LAMBDA_SEARCH_DESC =
            "(L" + LEVEL + ";L" + RECIPE_WRAPPER + ";)Ljava/util/Optional;";
    static final String LAMBDA_MATCH_DESC =
            "(L" + RECIPE_WRAPPER + ";L" + LEVEL + ";L" + RECIPE_HOLDER + ";)Z";
    static final String SAFE_CONVERT_DESC =
            "(Ljava/util/Collection;ZLjava/util/function/Function;)Ljava/util/List;";
    static final String SAW_ADD_DESC = "(Ljava/util/List;)Ljava/util/List;";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println(
                    "Usage: CckDeployerCuttingGuardPatcher <check|apply> <CuttingBoardRecipeConverters.class> <SawBlockEntityMixin.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path convPath = Path.of(args[1]);
        Path sawPath = Path.of(args[2]);

        byte[] convRaw = Files.readAllBytes(convPath);
        byte[] sawRaw = Files.readAllBytes(sawPath);

        ClassNode convNode = readClass(convRaw);
        ClassNode sawNode = readClass(sawRaw);

        if (!validatePreconditions(convNode, sawNode)) {
            System.exit(RC_PRECOND_FAIL);
        }

        int convState = classifyConverters(convNode);
        int sawState = classifySawMixin(sawNode);
        if (convState < 0 || sawState < 0) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean convPatched = convState == 1;
        boolean sawPatched = sawState == 1;

        if ("check".equals(mode)) {
            System.exit((convPatched && sawPatched) ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (convPatched && sawPatched) {
                System.exit(RC_OK);
            }
            if (!convPatched) {
                patchConverters(convNode);
                byte[] convOut = writeAndVerify(convRaw, convNode);
                Files.write(convPath, convOut);
            }
            if (!sawPatched) {
                patchSawMixin(sawNode);
                byte[] sawOut = writeAndVerify(sawRaw, sawNode);
                Files.write(sawPath, sawOut);
            }
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == op
                && f.owner.equals(owner)
                && f.name.equals(name)
                && f.desc.equals(desc);
    }

    static boolean validatePreconditions(ClassNode conv, ClassNode saw) {
        if (!CCK_CONV.equals(conv.name) || !SAW_MIXIN.equals(saw.name)) {
            System.err.println("Unexpected class names: " + conv.name + ", " + saw.name);
            return false;
        }
        if (findMethod(conv, "lambda$onDeployerRecipeSearch$0", LAMBDA_SEARCH_DESC) == null
                || findMethod(conv, "lambda$onDeployerRecipeSearch$1", LAMBDA_MATCH_DESC) == null
                || findMethod(conv, "oalgo$safeConvert", SAFE_CONVERT_DESC) == null
                || findField(conv, "DEPLOYING", "L" + RECIPE_CONVERTER + ";") == null
                || findField(conv, "SAWING", "L" + RECIPE_CONVERTER + ";") == null) {
            System.err.println("Missing expected CuttingBoardRecipeConverters members");
            return false;
        }
        if (findMethod(saw, "addCuttingBoardRecipe", SAW_ADD_DESC) == null) {
            System.err.println("Missing expected SawBlockEntityMixin.addCuttingBoardRecipe");
            return false;
        }
        return true;
    }

    // Returns: 1 = already patched, 0 = unpatched (expected layout), -1 = unexpected bytecode
    static int classifyConverters(ClassNode conv) {
        MethodNode mn = findMethod(conv, "lambda$onDeployerRecipeSearch$0", LAMBDA_SEARCH_DESC);
        List<AbstractInsnNode> r = realInsns(mn.instructions);

        boolean hasPlacementInfo = false;
        boolean hasStreamMap = false;
        boolean hasDeploying = false;
        boolean hasMatchCall = false;
        for (AbstractInsnNode n : r) {
            if (isMethod(n, INVOKEVIRTUAL, PLACEMENT_INFO, "ingredients", "()Ljava/util/List;")) {
                hasPlacementInfo = true;
            }
            if (isMethod(n, INVOKEINTERFACE, "java/util/stream/Stream", "map",
                    "(Ljava/util/function/Function;)Ljava/util/stream/Stream;")) {
                hasStreamMap = true;
            }
            if (isField(n, GETSTATIC, CCK_CONV, "DEPLOYING", "L" + RECIPE_CONVERTER + ";")) {
                hasDeploying = true;
            }
            if (isMethod(n, INVOKESTATIC, CCK_CONV, "lambda$onDeployerRecipeSearch$1", LAMBDA_MATCH_DESC)) {
                hasMatchCall = true;
            }
        }
        boolean hasCatchRuntime = false;
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
                if ("java/lang/RuntimeException".equals(tc.type)) {
                    hasCatchRuntime = true;
                    break;
                }
            }
        }

        if (hasPlacementInfo && hasDeploying && hasMatchCall && hasCatchRuntime && !hasStreamMap) {
            return 1;
        }
        if (!hasPlacementInfo && hasStreamMap && hasDeploying) {
            return 0;
        }
        System.err.println("Unexpected CuttingBoardRecipeConverters.lambda$onDeployerRecipeSearch$0 layout");
        return -1;
    }

    static int findSawStreamPattern(List<AbstractInsnNode> r) {
        for (int i = 0; i + 4 < r.size(); i++) {
            if (isMethod(r.get(i), INVOKEINTERFACE, "java/util/List", "stream", "()Ljava/util/stream/Stream;")
                    && isField(r.get(i + 1), GETSTATIC, ALL_RECIPE_TYPES, "CAN_BE_AUTOMATED",
                            "Ljava/util/function/Predicate;")
                    && isMethod(r.get(i + 2), INVOKEINTERFACE, "java/util/stream/Stream", "filter",
                            "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;")
                    && isField(r.get(i + 3), GETSTATIC, CCK_CONV, "SAWING", "L" + RECIPE_CONVERTER + ";")
                    && isMethod(r.get(i + 4), INVOKEINTERFACE, "java/util/stream/Stream", "map",
                            "(Ljava/util/function/Function;)Ljava/util/stream/Stream;")) {
                return i;
            }
        }
        return -1;
    }

    // Returns: 1 = already patched, 0 = unpatched (expected layout), -1 = unexpected bytecode
    static int classifySawMixin(ClassNode saw) {
        MethodNode mn = findMethod(saw, "addCuttingBoardRecipe", SAW_ADD_DESC);
        List<AbstractInsnNode> r = realInsns(mn.instructions);
        for (AbstractInsnNode n : r) {
            if (isMethod(n, INVOKESTATIC, CCK_CONV, "oalgo$safeConvert", SAFE_CONVERT_DESC)) {
                return 1;
            }
        }
        if (findSawStreamPattern(r) >= 0) {
            return 0;
        }
        System.err.println("Unexpected SawBlockEntityMixin.addCuttingBoardRecipe layout");
        return -1;
    }

    static void patchConverters(ClassNode conv) {
        MethodNode mn = findMethod(conv, "lambda$onDeployerRecipeSearch$0", LAMBDA_SEARCH_DESC);
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        } else {
            mn.tryCatchBlocks = new ArrayList<>();
        }
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }

        // args: 0=Level, 1=RecipeWrapper
        // locals: 2=Iterator, 3=RecipeHolder (holder), 4=RecipeHolder (converted)
        Object[] entryLocals = new Object[]{LEVEL, RECIPE_WRAPPER};
        Object[] loopLocals = new Object[]{LEVEL, RECIPE_WRAPPER, "java/util/Iterator"};
        Object[] holderLocals = new Object[]{LEVEL, RECIPE_WRAPPER, "java/util/Iterator", RECIPE_HOLDER};

        LabelNode lHaveList = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lHaveRecipe = new LabelNode();
        LabelNode lHavePi = new LabelNode();
        LabelNode lHaveIngs = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList ins = mn.instructions;

        // List recipes = CreateRecipeAccess.getAllRecipesFor(level, ModRecipeTypes.CUTTING.get());
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETSTATIC, MOD_RECIPE_TYPES, "CUTTING", "Ljava/util/function/Supplier;"));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(CHECKCAST, RECIPE_TYPE));
        ins.add(new MethodInsnNode(INVOKESTATIC, CREATE_RECIPE_ACCESS, "getAllRecipesFor",
                "(L" + LEVEL + ";L" + RECIPE_TYPE + ";)Ljava/util/List;", false));
        ins.add(new InsnNode(DUP));
        ins.add(new JumpInsnNode(IFNONNULL, lHaveList));
        ins.add(new InsnNode(POP));
        ins.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        ins.add(new InsnNode(ARETURN));

        ins.add(lHaveList);
        ins.add(new FrameNode(F_FULL, entryLocals.length, entryLocals, 1, new Object[]{"java/util/List"}));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(ASTORE, 2));

        ins.add(lLoop);
        ins.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(IFEQ, lDone));

        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(CHECKCAST, RECIPE_HOLDER));
        ins.add(new VarInsnNode(ASTORE, 3));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new JumpInsnNode(IFNULL, lLoop));

        // if (!AllRecipeTypes.CAN_BE_AUTOMATED.test(holder)) continue;
        ins.add(new FieldInsnNode(GETSTATIC, ALL_RECIPE_TYPES, "CAN_BE_AUTOMATED", "Ljava/util/function/Predicate;"));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Predicate", "test",
                "(Ljava/lang/Object;)Z", true));
        ins.add(new JumpInsnNode(IFEQ, lLoop));

        // try { check placementInfo().ingredients() non-empty; converted = DEPLOYING.apply(holder); } catch (RuntimeException)
        ins.add(lTryStart);
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
        ins.add(new InsnNode(DUP));
        ins.add(new JumpInsnNode(IFNONNULL, lHaveRecipe));
        ins.add(new InsnNode(POP));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        ins.add(lHaveRecipe);
        ins.add(new FrameNode(F_FULL, holderLocals.length, holderLocals, 1, new Object[]{RECIPE}));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, RECIPE, "placementInfo", "()L" + PLACEMENT_INFO + ";", true));
        ins.add(new InsnNode(DUP));
        ins.add(new JumpInsnNode(IFNONNULL, lHavePi));
        ins.add(new InsnNode(POP));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        ins.add(lHavePi);
        ins.add(new FrameNode(F_FULL, holderLocals.length, holderLocals, 1, new Object[]{PLACEMENT_INFO}));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, PLACEMENT_INFO, "ingredients", "()Ljava/util/List;", false));
        ins.add(new InsnNode(DUP));
        ins.add(new JumpInsnNode(IFNONNULL, lHaveIngs));
        ins.add(new InsnNode(POP));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        ins.add(lHaveIngs);
        ins.add(new FrameNode(F_FULL, holderLocals.length, holderLocals, 1, new Object[]{"java/util/List"}));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        ins.add(new JumpInsnNode(IFNE, lLoop));

        ins.add(new FieldInsnNode(GETSTATIC, CCK_CONV, "DEPLOYING", "L" + RECIPE_CONVERTER + ";"));
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Function", "apply",
                "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(CHECKCAST, RECIPE_HOLDER));
        ins.add(lTryEnd);

        ins.add(new VarInsnNode(ASTORE, 4));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new JumpInsnNode(IFNULL, lLoop));

        // if (lambda$onDeployerRecipeSearch$1(inv, level, converted)) return Optional.of(converted);
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new MethodInsnNode(INVOKESTATIC, CCK_CONV, "lambda$onDeployerRecipeSearch$1",
                LAMBDA_MATCH_DESC, false));
        ins.add(new JumpInsnNode(IFEQ, lLoop));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "of",
                "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        ins.add(new InsnNode(ARETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(F_FULL, holderLocals.length, holderLocals, 1,
                new Object[]{"java/lang/RuntimeException"}));
        ins.add(new InsnNode(POP));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        ins.add(lDone);
        ins.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        ins.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        ins.add(new InsnNode(ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/RuntimeException"));
    }

    static void patchSawMixin(ClassNode saw) {
        MethodNode mn = findMethod(saw, "addCuttingBoardRecipe", SAW_ADD_DESC);
        List<AbstractInsnNode> r = realInsns(mn.instructions);
        int idx = findSawStreamPattern(r);
        if (idx < 0) {
            throw new IllegalStateException("SawBlockEntityMixin stream pattern not found");
        }
        InsnList rep = new InsnList();
        rep.add(new InsnNode(ICONST_0));
        rep.add(new FieldInsnNode(GETSTATIC, CCK_CONV, "SAWING", "L" + RECIPE_CONVERTER + ";"));
        rep.add(new MethodInsnNode(INVOKESTATIC, CCK_CONV, "oalgo$safeConvert", SAFE_CONVERT_DESC, false));
        rep.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "stream", "()Ljava/util/stream/Stream;", true));
        mn.instructions.insertBefore(r.get(idx), rep);
        for (int k = idx; k < idx + 5; k++) {
            mn.instructions.remove(r.get(k));
        }
    }

    static byte[] writeAndVerify(byte[] originalRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(originalRaw);
        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version " + major + " > 69 for " + cn.name);
        }

        String latin1 = new String(out, StandardCharsets.ISO_8859_1);
        if (latin1.contains("net/minecraft/client/")) {
            throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
        }

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode verified = readClass(out);
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : verified.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc + " in " + verified.name);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : verified.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + verified.name);
            }
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verified.name, mn);
        }
        return out;
    }
}
"""


def _compile_patcher(work_dir: pathlib.Path, asm_cp: str) -> str:
    src = work_dir / "CckDeployerCuttingGuardPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    javac = find_java_tool("javac")
    subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, str(src)],
        check=True,
    )
    return f"{work_dir}{os.pathsep}{asm_cp}"


def _rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL) as zout:
                for zi in entries:
                    name = zi.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_zi.external_attr = zi.external_attr
                    if zi.is_dir():
                        out_zi.compress_type = zipfile.ZIP_STORED
                        zout.writestr(out_zi, b"")
                        continue
                    is_jarjar = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                    if name in replacements:
                        data = replacements[name]
                        out_zi.compress_type = zipfile.ZIP_STORED if is_jarjar else zipfile.ZIP_DEFLATED
                    else:
                        data = zin.read(name)
                        keep_stored = is_jarjar or zi.compress_type == zipfile.ZIP_STORED
                        out_zi.compress_type = zipfile.ZIP_STORED if keep_stored else zipfile.ZIP_DEFLATED
                    if out_zi.compress_type == zipfile.ZIP_STORED:
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)

        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def _run_mode(jar_path: pathlib.Path, mode: str, asm_cp: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if CONVERTERS_CLASS not in names or SAW_MIXIN_CLASS not in names:
            print(
                f"ERROR: Missing target classes in {jar_path} ({CONVERTERS_CLASS}, {SAW_MIXIN_CLASS})",
                file=sys.stderr,
            )
            return 2
        conv_bytes = zf.read(CONVERTERS_CLASS)
        saw_bytes = zf.read(SAW_MIXIN_CLASS)

    with tempfile.TemporaryDirectory(prefix="cck_cutting_guard_") as tmp:
        tdir = pathlib.Path(tmp)
        cp = _compile_patcher(tdir, asm_cp)
        conv_file = tdir / "CuttingBoardRecipeConverters.class"
        saw_file = tdir / "SawBlockEntityMixin.class"
        conv_file.write_bytes(conv_bytes)
        saw_file.write_bytes(saw_bytes)

        java_bin = find_java_tool("java")
        proc = subprocess.run(
            [java_bin, "-cp", cp, "CckDeployerCuttingGuardPatcher", mode, str(conv_file), str(saw_file)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            return proc.returncode

        if mode == "apply":
            new_conv = conv_file.read_bytes()
            new_saw = saw_file.read_bytes()
            if new_conv == conv_bytes and new_saw == saw_bytes:
                return 0
            _rewrite_jar_deterministic(
                jar_path,
                {CONVERTERS_CLASS: new_conv, SAW_MIXIN_CLASS: new_saw},
            )
        return 0


def _self_test(asm_cp: str) -> int:
    synth_src = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

public final class SynthCckCutting implements Opcodes {
    static final String CCK_CONV =
            "plus/dragons/createcentralkitchen/integration/farmersdelight/recipe/CuttingBoardRecipeConverters";
    static final String SAW_MIXIN =
            "plus/dragons/createcentralkitchen/mixin/farmersdelight/SawBlockEntityMixin";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String RECIPE_WRAPPER = "com/simibubi/create/foundation/transfer/RecipeWrapper";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    static final String RECIPE_INPUT = "net/minecraft/world/item/crafting/RecipeInput";
    static final String MOD_RECIPE_TYPES = "vectorwing/farmersdelight/common/registry/ModRecipeTypes";
    static final String CREATE_RECIPE_ACCESS = "com/simibubi/create/foundation/recipe/CreateRecipeAccess";
    static final String ALL_RECIPE_TYPES = "com/simibubi/create/AllRecipeTypes";
    static final String RECIPE_CONVERTER = "plus/dragons/createdragonsplus/common/recipe/RecipeConverter";
    static final String CUTTING_INPUT = "vectorwing/farmersdelight/common/crafting/CuttingBoardRecipeInput";

    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);

        // Synthetic CuttingBoardRecipeConverters
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_SUPER, CCK_CONV, null, "java/lang/Object", null);
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "SAWING", "L" + RECIPE_CONVERTER + ";", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "DEPLOYING", "L" + RECIPE_CONVERTER + ";", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "lambda$onDeployerRecipeSearch$0",
                "(L" + LEVEL + ";L" + RECIPE_WRAPPER + ";)Ljava/util/Optional;",
                null,
                null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, MOD_RECIPE_TYPES, "CUTTING", "Ljava/util/function/Supplier;");
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, RECIPE_TYPE);
        mv.visitMethodInsn(INVOKESTATIC, CREATE_RECIPE_ACCESS, "getAllRecipesFor",
                "(L" + LEVEL + ";L" + RECIPE_TYPE + ";)Ljava/util/List;", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "stream", "()Ljava/util/stream/Stream;", true);
        mv.visitFieldInsn(GETSTATIC, ALL_RECIPE_TYPES, "CAN_BE_AUTOMATED", "Ljava/util/function/Predicate;");
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/stream/Stream", "filter",
                "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true);
        mv.visitFieldInsn(GETSTATIC, CCK_CONV, "DEPLOYING", "L" + RECIPE_CONVERTER + ";");
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/stream/Stream", "map",
                "(Ljava/util/function/Function;)Ljava/util/stream/Stream;", true);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/stream/Stream", "findFirst", "()Ljava/util/Optional;", true);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "lambda$onDeployerRecipeSearch$1",
                "(L" + RECIPE_WRAPPER + ";L" + LEVEL + ";L" + RECIPE_HOLDER + ";)Z",
                null,
                null);
        mv.visitCode();
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(
                ACC_PUBLIC | ACC_STATIC,
                "oalgo$safeConvert",
                "(Ljava/util/Collection;ZLjava/util/function/Function;)Ljava/util/List;",
                null,
                null);
        mv.visitCode();
        mv.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(out.resolve("CuttingBoardRecipeConverters.class"), cw.toByteArray());

        // Synthetic SawBlockEntityMixin
        ClassWriter sw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        sw.visit(V25, ACC_PUBLIC | ACC_ABSTRACT | ACC_SUPER, SAW_MIXIN, null, "java/lang/Object", null);
        sw.visitField(ACC_PROTECTED, "level", "L" + LEVEL + ";", null, null).visitEnd();

        mv = sw.visitMethod(ACC_PRIVATE, "addCuttingBoardRecipe", "(Ljava/util/List;)Ljava/util/List;", null, null);
        mv.visitCode();
        Label lSkip = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SAW_MIXIN, "level", "L" + LEVEL + ";");
        mv.visitJumpInsn(IFNULL, lSkip);
        mv.visitInsn(ACONST_NULL);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SAW_MIXIN, "level", "L" + LEVEL + ";");
        mv.visitFieldInsn(GETSTATIC, MOD_RECIPE_TYPES, "CUTTING", "Ljava/util/function/Supplier;");
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, RECIPE_TYPE);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKESTATIC, CREATE_RECIPE_ACCESS, "getRecipesFor",
                "(L" + LEVEL + ";L" + RECIPE_TYPE + ";L" + RECIPE_INPUT + ";)Ljava/util/List;", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "stream", "()Ljava/util/stream/Stream;", true);
        mv.visitFieldInsn(GETSTATIC, ALL_RECIPE_TYPES, "CAN_BE_AUTOMATED", "Ljava/util/function/Predicate;");
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/stream/Stream", "filter",
                "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true);
        mv.visitFieldInsn(GETSTATIC, CCK_CONV, "SAWING", "L" + RECIPE_CONVERTER + ";");
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/stream/Stream", "map",
                "(Ljava/util/function/Function;)Ljava/util/stream/Stream;", true);
        mv.visitInsn(POP);
        mv.visitLabel(lSkip);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        sw.visitEnd();
        Files.write(out.resolve("SawBlockEntityMixin.class"), sw.toByteArray());
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="cck_cutting_selftest_") as tmp:
        tdir = pathlib.Path(tmp)
        sfile = tdir / "SynthCckCutting.java"
        sfile.write_text(synth_src, encoding="utf-8", newline="\n")
        javac = find_java_tool("javac")
        java_bin = find_java_tool("java")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(sfile)], check=True)
        subprocess.run([java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "SynthCckCutting", str(tdir)], check=True)

        def make_jar(p: pathlib.Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL) as zf:
                for rel, fn in (
                    (CONVERTERS_CLASS, "CuttingBoardRecipeConverters.class"),
                    (SAW_MIXIN_CLASS, "SawBlockEntityMixin.class"),
                ):
                    zi = zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME)
                    zf.writestr(zi, (tdir / fn).read_bytes())

        jar1 = tdir / "test1.jar"
        jar2 = tdir / "test2.jar"
        make_jar(jar1)
        make_jar(jar2)

        assert _run_mode(jar1, "check", asm_cp) == 1, "unpatched jar reported patched"
        assert _run_mode(jar1, "apply", asm_cp) == 0, "first apply failed"
        assert _run_mode(jar1, "check", asm_cp) == 0, "patched jar reported unpatched"
        h1 = sha256_file(jar1)
        assert _run_mode(jar1, "apply", asm_cp) == 0, "second apply failed"
        assert sha256_file(jar1) == h1, "idempotency hash mismatch"

        assert _run_mode(jar2, "apply", asm_cp) == 0, "second jar apply failed"
        assert sha256_file(jar2) == h1, "determinism hash mismatch"
        print(f"SELF-TEST PASS (IDEM=True DET=True SHA256={h1[:16]}...)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Guard Create Central Kitchen CuttingBoard Deployer & Saw converters against empty PlacementInfo."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic self-test with CheckClassAdapter")
    parser.add_argument("--asm-cp", default=os.environ.get("ASM_CP", ""), help="Classpath containing ASM 9 jars")
    args = parser.parse_args()

    asm_cp = args.asm_cp or find_asm_classpath()
    if args.self_test:
        return _self_test(asm_cp)

    jar = pathlib.Path(args.check or args.apply)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2

    if args.check:
        rc = _run_mode(jar, "check", asm_cp)
        print(f"CHECK {jar}: {'APPLIED' if rc == 0 else 'MISSING' if rc == 1 else 'PRECOND_FAIL'}")
        return rc

    before = sha256_file(jar)
    rc = _run_mode(jar, "apply", asm_cp)
    if rc != 0:
        return rc
    after = sha256_file(jar)
    print(f"APPLY {jar}: {'PATCHED' if after != before else 'ALREADY_APPLIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
