#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + recipe patcher for Productive Bees 13.13.0 (MC 26.4).

Targets `productivebees-26.4-13.13.0.jar` (without modifying `oalgocraft-core`):

1. Fixes/removes all 12 un-migrated 1.21 compat recipes that abort datapack loading once
   `productivebees:bee_exists` evaluates true (on 1st load, 2nd world load, or `/reload`):
   - `data/iceandfire/recipe/dragonforge/{fire,ice,lightning}_dragonsteel_bee.json` (3):
     `dragonType` -> `dragon_type`, `cookTime` -> `cook_time`, `blood: {"item": X}` -> `X`.
   - `data/productivebees/recipe/centrifuge/iceandfire/honeycomb_{fire,ice,lightning}_dragonsteel.json` (3)
     and `data/productivebees/recipe/centrifuge/honeycomb_{butcher,experience}.json` (2):
     removes `"fluid"` when `fluid.amount == 0` (invalid in NeoForge 26.4 `SizedFluidIngredient`).
   - `data/productivebees/recipe/naturesaura/offering/{sky_ingot,depht_ingot}_bee.json` (2):
     `start_item: {"item": X}` -> `X`.
   - `data/productivebees/recipe/centrifuge/forbidden_arcanus/honeycomb_stellarite.json` (1):
     drops removed output item `forbidden_arcanus:xpetrified_orb`.
   - `data/productivebees/recipe/forbidden_arcanus/clibano_combustion/deorum_bee.json` (1):
     removed (Forbidden & Arcanus replaced `clibano_combustion` with melting/alloying).

2. Fixes MC 26.4 1st-world-load `BeeExistsCondition` race directly inside `productivebees`:
   - In MC 26.4, `ReloadableServerRegistries.reload` parses recipes (evaluating
     `BeeExistsCondition.test`) BEFORE `BeeReloadListener` runs, causing all ~134+
     `productivebees:bee_exists` recipes to silently drop on 1st load while stale state
     persisted onto 2nd load.
   - Patches `cy/jdkdigital/productivebees/setup/BeeReloadListener.class` and adds companion
     `cy/jdkdigital/productivebees/setup/OalgoBeeConditionBootstrap.class` (implementing
     NeoForge 26.4 `JarResourceVisitor`):
     - `BeeReloadListener.getCondition(String)` lazily invokes thread-safe synchronized
       `OalgoBeeConditionBootstrap.bootstrapIfNeeded(this)` if not yet bootstrapped,
       scanning `data/<ns>/productivebees/**/*.json` across all loaded mods via
       `ModList.get().getModFiles()` -> `IModFile.getContents().visitContent("data", ...)`.
     - Populates a thread-safe `ConcurrentHashMap<String, JsonObject>` (storing both
       `fullId` and `shortId`, preferring entries without failing conditions for duplicate
       short names such as `butcher`/`lithium`/`neptunium`/`graphite`).
     - `BeeReloadListener.prepare` resets `BEE_CONDITIONS` to a fresh `ConcurrentHashMap`
       and marks bootstrapped so live world datapacks and `/reload` always take full
       precedence with zero stale entries.

Uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

LISTENER_CLASS = "cy/jdkdigital/productivebees/setup/BeeReloadListener.class"
BOOTSTRAP_CLASS = "cy/jdkdigital/productivebees/setup/OalgoBeeConditionBootstrap.class"

RECIPES_PREFIX = "data/productivebees/recipe/"
DRAGONFORGE = "data/iceandfire/recipe/dragonforge/{}_dragonsteel_bee.json"
DRAGONSTEEL_COMB = RECIPES_PREFIX + "centrifuge/iceandfire/honeycomb_{}_dragonsteel.json"
DRAGONS = ("fire", "ice", "lightning")
MISSING_ITEM = "forbidden_arcanus:xpetrified_orb"


def unwrap_item_id(value):
    return value["item"] if isinstance(value, dict) and set(value) == {"item"} else value


def convert_dragonforge(recipe: dict) -> dict:
    renamed = {"dragonType": "dragon_type", "cookTime": "cook_time"}
    out = {renamed.get(k, k): v for k, v in recipe.items()}
    if "blood" in out:
        out["blood"] = unwrap_item_id(out["blood"])
    return out


def drop_empty_fluid(recipe: dict) -> dict:
    fluid = recipe.get("fluid")
    if isinstance(fluid, dict) and fluid.get("amount") == 0:
        out = dict(recipe)
        del out["fluid"]
        return out
    return recipe


def convert_offering(recipe: dict) -> dict:
    out = dict(recipe)
    if "start_item" in out:
        out["start_item"] = unwrap_item_id(out["start_item"])
    return out


def drop_missing_output(recipe: dict) -> dict:
    out = dict(recipe)
    outputs = out.get("outputs")
    if isinstance(outputs, list):
        out["outputs"] = [
            entry for entry in outputs if not (isinstance(entry, dict) and entry.get("item") == MISSING_ITEM)
        ]
    return out


def remove_recipe(recipe: dict) -> None:
    return None


RECIPE_CONVERSIONS = {
    **{DRAGONFORGE.format(d): convert_dragonforge for d in DRAGONS},
    **{DRAGONSTEEL_COMB.format(d): drop_empty_fluid for d in DRAGONS},
    RECIPES_PREFIX + "centrifuge/honeycomb_butcher.json": drop_empty_fluid,
    RECIPES_PREFIX + "centrifuge/honeycomb_experience.json": drop_empty_fluid,
    RECIPES_PREFIX + "naturesaura/offering/sky_ingot_bee.json": convert_offering,
    RECIPES_PREFIX + "naturesaura/offering/depht_ingot_bee.json": convert_offering,
    RECIPES_PREFIX + "centrifuge/forbidden_arcanus/honeycomb_stellarite.json": drop_missing_output,
    RECIPES_PREFIX + "forbidden_arcanus/clibano_combustion/deorum_bee.json": remove_recipe,
}
REMOVED_RECIPES = {k for k, fn in RECIPE_CONVERSIONS.items() if fn is remove_recipe}

JAVA_PATCHER_SOURCE = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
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
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class PbAsmPatcher implements Opcodes {
    private static final String LISTENER = "cy/jdkdigital/productivebees/setup/BeeReloadListener";
    private static final String BOOTSTRAP = "cy/jdkdigital/productivebees/setup/OalgoBeeConditionBootstrap";
    private static final String FLAG_FIELD = "oalgo$conditionsBootstrapped";

    public static void main(String[] args) {
        if (args.length != 2) {
            System.err.println("Usage: PbAsmPatcher <check|apply> <workDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path dir = Path.of(args[1]);
        boolean apply;
        if ("check".equals(mode)) {
            apply = false;
        } else if ("apply".equals(mode)) {
            apply = true;
        } else {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
            return;
        }
        try {
            boolean pending = run(dir, apply);
            if (!apply && pending) {
                System.exit(1);
            }
            System.exit(0);
        } catch (Throwable t) {
            System.err.println("PB_ASM_ERROR: " + t.getMessage());
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(path.getParent());
        Files.write(path, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    private static boolean run(Path dir, boolean apply) throws IOException {
        Path listenerPath = dir.resolve(LISTENER + ".class");
        Path bootstrapPath = dir.resolve(BOOTSTRAP + ".class");
        ClassNode cn = readClass(listenerPath);

        MethodNode getCond = requireMethod(cn, "getCondition", "(Ljava/lang/String;)Lcom/google/gson/JsonObject;");
        MethodNode prepare = requireMethod(
                cn,
                "prepare",
                "(Lnet/minecraft/server/packs/resources/ResourceManager;"
                        + "Lnet/minecraft/util/profiling/ProfilerFiller;)Ljava/util/Map;");
        if (findField(cn, "BEE_CONDITIONS") == null) {
            throw new IllegalStateException("Precondition failed: BeeReloadListener missing BEE_CONDITIONS");
        }

        boolean hasFlag = findField(cn, FLAG_FIELD) != null;
        boolean hasBootstrapFile = Files.isRegularFile(bootstrapPath);
        if (hasFlag && hasBootstrapFile) {
            return false;
        }
        if (hasFlag != hasBootstrapFile) {
            throw new IllegalStateException("Partially patched BeeReloadListener / OalgoBeeConditionBootstrap");
        }
        if (!apply) {
            return true;
        }

        // 1. Add volatile boolean oalgo$conditionsBootstrapped
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, FLAG_FIELD, "Z", null, null));

        // 2. Add package-private helpers on BeeReloadListener:
        //    boolean oalgo$isBootstrapped()
        MethodNode isBoot = new MethodNode(0, "oalgo$isBootstrapped", "()Z", null, null);
        isBoot.instructions.add(new VarInsnNode(ALOAD, 0));
        isBoot.instructions.add(new FieldInsnNode(GETFIELD, LISTENER, FLAG_FIELD, "Z"));
        isBoot.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(isBoot);

        //    void oalgo$setBootstrappedConditions(Map map)
        MethodNode setBoot = new MethodNode(0, "oalgo$setBootstrappedConditions", "(Ljava/util/Map;)V", null, null);
        setBoot.instructions.add(new VarInsnNode(ALOAD, 0));
        setBoot.instructions.add(new VarInsnNode(ALOAD, 1));
        setBoot.instructions.add(new FieldInsnNode(PUTFIELD, LISTENER, "BEE_CONDITIONS", "Ljava/util/Map;"));
        setBoot.instructions.add(new VarInsnNode(ALOAD, 0));
        setBoot.instructions.add(new InsnNode(ICONST_1));
        setBoot.instructions.add(new FieldInsnNode(PUTFIELD, LISTENER, FLAG_FIELD, "Z"));
        setBoot.instructions.add(new InsnNode(RETURN));
        cn.methods.add(setBoot);

        // 3. In getCondition(String):
        //    if (!this.oalgo$conditionsBootstrapped) { OalgoBeeConditionBootstrap.bootstrapIfNeeded(this); }
        InsnList guard = new InsnList();
        LabelNode lReady = new LabelNode();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, LISTENER, FLAG_FIELD, "Z"));
        guard.add(new JumpInsnNode(IFNE, lReady));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(
                INVOKESTATIC, BOOTSTRAP, "bootstrapIfNeeded", "(L" + LISTENER + ";)V", false));
        guard.add(lReady);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        getCond.instructions.insert(guard);

        // 4. In prepare(ResourceManager, ProfilerFiller):
        //    Reset BEE_CONDITIONS to a fresh ConcurrentHashMap and set oalgo$conditionsBootstrapped = true
        //    right before the loop populates from ResourceManager so live datapacks & /reload win cleanly.
        InsnList prepReset = new InsnList();
        prepReset.add(new VarInsnNode(ALOAD, 0));
        prepReset.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        prepReset.add(new InsnNode(DUP));
        prepReset.add(new MethodInsnNode(
                INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        prepReset.add(new FieldInsnNode(PUTFIELD, LISTENER, "BEE_CONDITIONS", "Ljava/util/Map;"));
        prepReset.add(new VarInsnNode(ALOAD, 0));
        prepReset.add(new InsnNode(ICONST_1));
        prepReset.add(new FieldInsnNode(PUTFIELD, LISTENER, FLAG_FIELD, "Z"));
        prepare.instructions.insert(prepReset);

        writeClass(listenerPath, cn);
        writeClass(bootstrapPath, buildBootstrapClass());
        return true;
    }

    /**
     * Generates cy/jdkdigital/productivebees/setup/OalgoBeeConditionBootstrap implementing
     * net/neoforged/fml/jarcontents/JarResourceVisitor using ClassWriter.COMPUTE_MAXS +
     * explicit FrameNodes only.
     */
    private static ClassNode buildBootstrapClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = BOOTSTRAP;
        cn.superName = "java/lang/Object";
        cn.interfaces.add("net/neoforged/fml/jarcontents/JarResourceVisitor");
        cn.interfaces.add("net/neoforged/neoforge/common/conditions/ICondition$IContext");

        // public boolean isTagLoaded(TagKey tag) { return true; }
        MethodNode mIsTagLoaded = new MethodNode(
                ACC_PUBLIC, "isTagLoaded", "(Lnet/minecraft/tags/TagKey;)Z", null, null);
        mIsTagLoaded.instructions.add(new InsnNode(ICONST_1));
        mIsTagLoaded.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mIsTagLoaded);

        // public Collection getTag(TagKey tag) { return Collections.singletonList(Boolean.TRUE); }
        MethodNode mGetTag = new MethodNode(
                ACC_PUBLIC, "getTag", "(Lnet/minecraft/tags/TagKey;)Ljava/util/Collection;", null, null);
        mGetTag.instructions.add(new FieldInsnNode(
                GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        mGetTag.instructions.add(new MethodInsnNode(
                INVOKESTATIC,
                "java/util/Collections",
                "singletonList",
                "(Ljava/lang/Object;)Ljava/util/List;",
                false));
        mGetTag.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mGetTag);

        // private final Map<String, JsonObject> target;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "target", "Ljava/util/Map;", null, null));

        // private OalgoBeeConditionBootstrap(Map target)
        MethodNode ctor = new MethodNode(ACC_PRIVATE, "<init>", "(Ljava/util/Map;)V", null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(ALOAD, 1));
        ctor.instructions.add(new FieldInsnNode(PUTFIELD, BOOTSTRAP, "target", "Ljava/util/Map;"));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        // public static synchronized void bootstrapIfNeeded(BeeReloadListener listener)
        // locals: 0=listener, 1=map(ConcurrentHashMap), 2=visitor, 3=modList, 4=iter, 5=info, 6=file, 7=contents
        MethodNode boot = new MethodNode(
                ACC_PUBLIC | ACC_STATIC | ACC_SYNCHRONIZED,
                "bootstrapIfNeeded",
                "(L" + LISTENER + ";)V",
                null,
                null);
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        boot.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        boot.instructions.add(new VarInsnNode(ALOAD, 0));
        boot.instructions.add(new JumpInsnNode(IFNULL, lRet));
        boot.instructions.add(new VarInsnNode(ALOAD, 0));
        boot.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LISTENER, "oalgo$isBootstrapped", "()Z", false));
        boot.instructions.add(new JumpInsnNode(IFNE, lRet));

        boot.instructions.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        boot.instructions.add(new InsnNode(DUP));
        boot.instructions.add(new MethodInsnNode(
                INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        boot.instructions.add(new VarInsnNode(ASTORE, 1));

        boot.instructions.add(new TypeInsnNode(NEW, BOOTSTRAP));
        boot.instructions.add(new InsnNode(DUP));
        boot.instructions.add(new VarInsnNode(ALOAD, 1));
        boot.instructions.add(new MethodInsnNode(INVOKESPECIAL, BOOTSTRAP, "<init>", "(Ljava/util/Map;)V", false));
        boot.instructions.add(new VarInsnNode(ASTORE, 2));

        boot.instructions.add(lTryStart);
        boot.instructions.add(new MethodInsnNode(
                INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        boot.instructions.add(new VarInsnNode(ASTORE, 3));
        boot.instructions.add(new VarInsnNode(ALOAD, 3));
        boot.instructions.add(new JumpInsnNode(IFNULL, lRet));
        boot.instructions.add(new VarInsnNode(ALOAD, 3));
        boot.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "net/neoforged/fml/ModList", "getModFiles", "()Ljava/util/List;", false));
        boot.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        boot.instructions.add(new VarInsnNode(ASTORE, 4));

        boot.instructions.add(lLoop);
        boot.instructions.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{
                    LISTENER,
                    "java/util/concurrent/ConcurrentHashMap",
                    BOOTSTRAP,
                    "net/neoforged/fml/ModList",
                    "java/util/Iterator"
                },
                0,
                new Object[]{}));
        boot.instructions.add(new VarInsnNode(ALOAD, 4));
        boot.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        boot.instructions.add(new JumpInsnNode(IFEQ, lTryEnd));
        boot.instructions.add(new VarInsnNode(ALOAD, 4));
        boot.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        boot.instructions.add(new TypeInsnNode(CHECKCAST, "net/neoforged/neoforgespi/language/IModFileInfo"));
        boot.instructions.add(new VarInsnNode(ASTORE, 5));
        boot.instructions.add(new VarInsnNode(ALOAD, 5));
        boot.instructions.add(new JumpInsnNode(IFNULL, lLoop));
        boot.instructions.add(new VarInsnNode(ALOAD, 5));
        boot.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "net/neoforged/neoforgespi/language/IModFileInfo",
                "getFile",
                "()Lnet/neoforged/neoforgespi/locating/IModFile;",
                true));
        boot.instructions.add(new VarInsnNode(ASTORE, 6));
        boot.instructions.add(new VarInsnNode(ALOAD, 6));
        boot.instructions.add(new JumpInsnNode(IFNULL, lLoop));
        boot.instructions.add(new VarInsnNode(ALOAD, 6));
        boot.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "net/neoforged/neoforgespi/locating/IModFile",
                "getContents",
                "()Lnet/neoforged/fml/jarcontents/JarContents;",
                true));
        boot.instructions.add(new VarInsnNode(ASTORE, 7));
        boot.instructions.add(new VarInsnNode(ALOAD, 7));
        boot.instructions.add(new JumpInsnNode(IFNULL, lLoop));
        boot.instructions.add(new VarInsnNode(ALOAD, 7));
        boot.instructions.add(new LdcInsnNode("data"));
        boot.instructions.add(new VarInsnNode(ALOAD, 2));
        boot.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "net/neoforged/fml/jarcontents/JarContents",
                "visitContent",
                "(Ljava/lang/String;Lnet/neoforged/fml/jarcontents/JarResourceVisitor;)V",
                true));
        boot.instructions.add(new JumpInsnNode(GOTO, lLoop));

        boot.instructions.add(lTryEnd);
        boot.instructions.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{LISTENER, "java/util/concurrent/ConcurrentHashMap", BOOTSTRAP},
                0,
                new Object[]{}));
        boot.instructions.add(new JumpInsnNode(GOTO, lAfterLoop));

        boot.instructions.add(lCatch);
        boot.instructions.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{LISTENER, "java/util/concurrent/ConcurrentHashMap", BOOTSTRAP},
                1,
                new Object[]{"java/lang/Throwable"}));
        boot.instructions.add(new InsnNode(POP));

        boot.instructions.add(lAfterLoop);
        boot.instructions.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{LISTENER, "java/util/concurrent/ConcurrentHashMap", BOOTSTRAP},
                0,
                new Object[]{}));
        boot.instructions.add(new VarInsnNode(ALOAD, 1));
        boot.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "isEmpty", "()Z", false));
        boot.instructions.add(new JumpInsnNode(IFNE, lRet));
        boot.instructions.add(new VarInsnNode(ALOAD, 0));
        boot.instructions.add(new VarInsnNode(ALOAD, 1));
        boot.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, LISTENER, "oalgo$setBootstrappedConditions", "(Ljava/util/Map;)V", false));

        boot.instructions.add(lRet);
        boot.instructions.add(new FrameNode(F_FULL, 1, new Object[]{LISTENER}, 0, new Object[]{}));
        boot.instructions.add(new InsnNode(RETURN));
        cn.methods.add(boot);

        // public void visit(String relPath, JarResource resource)
        // Matches strictly data/<ns>/productivebees/<subpath>.json
        // locals: 0=this, 1=relPath, 2=resource, 3=slash1(I), 4=ns, 5=sub, 6=reader, 7=el, 8=obj, 9=fullId, 10=lastSlash(I), 11=shortId
        MethodNode visit = new MethodNode(
                ACC_PUBLIC,
                "visit",
                "(Ljava/lang/String;Lnet/neoforged/fml/jarcontents/JarResource;)V",
                null,
                null);
        LabelNode lVRet = new LabelNode();
        LabelNode lVTryStart = new LabelNode();
        LabelNode lVTryEnd = new LabelNode();
        LabelNode lVCatch = new LabelNode();
        LabelNode lNoSlash = new LabelNode();
        LabelNode lHaveShort = new LabelNode();
        LabelNode lPutShort = new LabelNode();
        LabelNode lClose = new LabelNode();
        visit.tryCatchBlocks.add(new TryCatchBlockNode(lVTryStart, lVTryEnd, lVCatch, "java/lang/Throwable"));

        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new JumpInsnNode(IFNULL, lVRet));
        visit.instructions.add(new VarInsnNode(ALOAD, 2));
        visit.instructions.add(new JumpInsnNode(IFNULL, lVRet));
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new LdcInsnNode("data/"));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        visit.instructions.add(new JumpInsnNode(IFEQ, lVRet));
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new LdcInsnNode(".json"));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        visit.instructions.add(new JumpInsnNode(IFEQ, lVRet));
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new IntInsnNode(BIPUSH, '/'));
        visit.instructions.add(new InsnNode(ICONST_5));
        visit.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false));
        visit.instructions.add(new VarInsnNode(ISTORE, 3));
        visit.instructions.add(new VarInsnNode(ILOAD, 3));
        visit.instructions.add(new InsnNode(ICONST_5));
        visit.instructions.add(new JumpInsnNode(IF_ICMPLE, lVRet));
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new LdcInsnNode("/productivebees/"));
        visit.instructions.add(new VarInsnNode(ILOAD, 3));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;I)Z", false));
        visit.instructions.add(new JumpInsnNode(IFEQ, lVRet));

        // ns = relPath.substring(5, slash1)
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new InsnNode(ICONST_5));
        visit.instructions.add(new VarInsnNode(ILOAD, 3));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        visit.instructions.add(new VarInsnNode(ASTORE, 4));

        // sub = relPath.substring(slash1 + 16, relPath.length() - 5)
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new VarInsnNode(ILOAD, 3));
        visit.instructions.add(new IntInsnNode(BIPUSH, 16));
        visit.instructions.add(new InsnNode(IADD));
        visit.instructions.add(new VarInsnNode(ALOAD, 1));
        visit.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        visit.instructions.add(new InsnNode(ICONST_5));
        visit.instructions.add(new InsnNode(ISUB));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        visit.instructions.add(new VarInsnNode(ASTORE, 5));
        visit.instructions.add(new VarInsnNode(ALOAD, 5));
        visit.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        visit.instructions.add(new JumpInsnNode(IFNE, lVRet));

        visit.instructions.add(lVTryStart);
        visit.instructions.add(new VarInsnNode(ALOAD, 2));
        visit.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "net/neoforged/fml/jarcontents/JarResource",
                "bufferedReader",
                "()Ljava/io/BufferedReader;",
                true));
        visit.instructions.add(new VarInsnNode(ASTORE, 6));
        visit.instructions.add(new VarInsnNode(ALOAD, 6));
        visit.instructions.add(new MethodInsnNode(
                INVOKESTATIC,
                "com/google/gson/JsonParser",
                "parseReader",
                "(Ljava/io/Reader;)Lcom/google/gson/JsonElement;",
                false));
        visit.instructions.add(new VarInsnNode(ASTORE, 7));
        visit.instructions.add(new VarInsnNode(ALOAD, 7));
        visit.instructions.add(new JumpInsnNode(IFNULL, lClose));
        visit.instructions.add(new VarInsnNode(ALOAD, 7));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "com/google/gson/JsonElement", "isJsonObject", "()Z", false));
        visit.instructions.add(new JumpInsnNode(IFEQ, lClose));
        visit.instructions.add(new VarInsnNode(ALOAD, 7));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "com/google/gson/JsonElement",
                "getAsJsonObject",
                "()Lcom/google/gson/JsonObject;",
                false));
        visit.instructions.add(new VarInsnNode(ASTORE, 8));

        // fullId = ns + ":" + sub
        visit.instructions.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        visit.instructions.add(new InsnNode(DUP));
        visit.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        visit.instructions.add(new VarInsnNode(ALOAD, 4));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        visit.instructions.add(new IntInsnNode(BIPUSH, ':'));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        visit.instructions.add(new VarInsnNode(ALOAD, 5));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        visit.instructions.add(new VarInsnNode(ASTORE, 9));

        // target.put(fullId, obj)
        visit.instructions.add(new VarInsnNode(ALOAD, 0));
        visit.instructions.add(new FieldInsnNode(GETFIELD, BOOTSTRAP, "target", "Ljava/util/Map;"));
        visit.instructions.add(new VarInsnNode(ALOAD, 9));
        visit.instructions.add(new VarInsnNode(ALOAD, 8));
        visit.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        visit.instructions.add(new InsnNode(POP));

        // lastSlash = sub.lastIndexOf('/')
        visit.instructions.add(new VarInsnNode(ALOAD, 5));
        visit.instructions.add(new IntInsnNode(BIPUSH, '/'));
        visit.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "lastIndexOf", "(I)I", false));
        visit.instructions.add(new VarInsnNode(ISTORE, 10));
        visit.instructions.add(new VarInsnNode(ILOAD, 10));
        visit.instructions.add(new JumpInsnNode(IFLT, lNoSlash));

        visit.instructions.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        visit.instructions.add(new InsnNode(DUP));
        visit.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        visit.instructions.add(new VarInsnNode(ALOAD, 4));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        visit.instructions.add(new IntInsnNode(BIPUSH, ':'));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        visit.instructions.add(new VarInsnNode(ALOAD, 5));
        visit.instructions.add(new VarInsnNode(ILOAD, 10));
        visit.instructions.add(new InsnNode(ICONST_1));
        visit.instructions.add(new InsnNode(IADD));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        visit.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        visit.instructions.add(new VarInsnNode(ASTORE, 11));
        visit.instructions.add(new JumpInsnNode(GOTO, lHaveShort));

        visit.instructions.add(lNoSlash);
        visit.instructions.add(new FrameNode(
                F_FULL,
                11,
                new Object[]{
                    BOOTSTRAP,
                    "java/lang/String",
                    "net/neoforged/fml/jarcontents/JarResource",
                    INTEGER,
                    "java/lang/String",
                    "java/lang/String",
                    "java/io/BufferedReader",
                    "com/google/gson/JsonElement",
                    "com/google/gson/JsonObject",
                    "java/lang/String",
                    INTEGER
                },
                0,
                new Object[]{}));
        visit.instructions.add(new VarInsnNode(ALOAD, 9));
        visit.instructions.add(new VarInsnNode(ASTORE, 11));

        visit.instructions.add(lHaveShort);
        visit.instructions.add(new FrameNode(
                F_FULL,
                12,
                new Object[]{
                    BOOTSTRAP,
                    "java/lang/String",
                    "net/neoforged/fml/jarcontents/JarResource",
                    INTEGER,
                    "java/lang/String",
                    "java/lang/String",
                    "java/io/BufferedReader",
                    "com/google/gson/JsonElement",
                    "com/google/gson/JsonObject",
                    "java/lang/String",
                    INTEGER,
                    "java/lang/String"
                },
                0,
                new Object[]{}));
        // If target doesn't contain shortId OR conditionsPass(obj), store target.put(shortId, obj)
        visit.instructions.add(new VarInsnNode(ALOAD, 0));
        visit.instructions.add(new FieldInsnNode(GETFIELD, BOOTSTRAP, "target", "Ljava/util/Map;"));
        visit.instructions.add(new VarInsnNode(ALOAD, 11));
        visit.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        visit.instructions.add(new JumpInsnNode(IFEQ, lPutShort));
        visit.instructions.add(new VarInsnNode(ALOAD, 0));
        visit.instructions.add(new VarInsnNode(ALOAD, 8));
        visit.instructions.add(new MethodInsnNode(
                INVOKESPECIAL, BOOTSTRAP, "conditionsPass", "(Lcom/google/gson/JsonObject;)Z", false));
        visit.instructions.add(new JumpInsnNode(IFEQ, lClose));

        visit.instructions.add(lPutShort);
        visit.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        visit.instructions.add(new VarInsnNode(ALOAD, 0));
        visit.instructions.add(new FieldInsnNode(GETFIELD, BOOTSTRAP, "target", "Ljava/util/Map;"));
        visit.instructions.add(new VarInsnNode(ALOAD, 11));
        visit.instructions.add(new VarInsnNode(ALOAD, 8));
        visit.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        visit.instructions.add(new InsnNode(POP));

        visit.instructions.add(lClose);
        visit.instructions.add(new FrameNode(
                F_FULL,
                7,
                new Object[]{
                    BOOTSTRAP,
                    "java/lang/String",
                    "net/neoforged/fml/jarcontents/JarResource",
                    INTEGER,
                    "java/lang/String",
                    "java/lang/String",
                    "java/io/BufferedReader"
                },
                0,
                new Object[]{}));
        visit.instructions.add(new VarInsnNode(ALOAD, 6));
        visit.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/BufferedReader", "close", "()V", false));
        visit.instructions.add(lVTryEnd);
        visit.instructions.add(new JumpInsnNode(GOTO, lVRet));

        visit.instructions.add(lVCatch);
        visit.instructions.add(new FrameNode(
                F_FULL,
                6,
                new Object[]{
                    BOOTSTRAP,
                    "java/lang/String",
                    "net/neoforged/fml/jarcontents/JarResource",
                    INTEGER,
                    "java/lang/String",
                    "java/lang/String"
                },
                1,
                new Object[]{"java/lang/Throwable"}));
        visit.instructions.add(new InsnNode(POP));

        visit.instructions.add(lVRet);
        visit.instructions.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{BOOTSTRAP, "java/lang/String", "net/neoforged/fml/jarcontents/JarResource"},
                0,
                new Object[]{}));
        visit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(visit);

        // private boolean conditionsPass(JsonObject obj)
        // Returns true if !obj.has("conditions") or all decoded ICondition entries pass against this
        // optimistic-tag IContext (so mod_loaded/not(mod_loaded) disambiguates duplicate short names
        // while tag_empty doesn't falsely reject tag-gated variants before tags load).
        // locals: 0=this, 1=obj, 2=res(DataResult), 3=iter
        MethodNode cpass = new MethodNode(
                ACC_PRIVATE, "conditionsPass", "(Lcom/google/gson/JsonObject;)Z", null, null);
        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lCLoop = new LabelNode();
        LabelNode lCTryStart = new LabelNode();
        LabelNode lCTryEnd = new LabelNode();
        LabelNode lCCatch = new LabelNode();
        cpass.tryCatchBlocks.add(new TryCatchBlockNode(lCTryStart, lCTryEnd, lCCatch, "java/lang/Throwable"));

        cpass.instructions.add(new VarInsnNode(ALOAD, 1));
        cpass.instructions.add(new LdcInsnNode("conditions"));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "com/google/gson/JsonObject", "has", "(Ljava/lang/String;)Z", false));
        cpass.instructions.add(new JumpInsnNode(IFEQ, lTrue));

        cpass.instructions.add(lCTryStart);
        cpass.instructions.add(new FieldInsnNode(
                GETSTATIC,
                "net/neoforged/neoforge/common/conditions/ICondition",
                "LIST_CODEC",
                "Lcom/mojang/serialization/Codec;"));
        cpass.instructions.add(new FieldInsnNode(
                GETSTATIC, "com/mojang/serialization/JsonOps", "INSTANCE", "Lcom/mojang/serialization/JsonOps;"));
        cpass.instructions.add(new VarInsnNode(ALOAD, 1));
        cpass.instructions.add(new LdcInsnNode("conditions"));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "com/google/gson/JsonObject",
                "getAsJsonArray",
                "(Ljava/lang/String;)Lcom/google/gson/JsonArray;",
                false));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "com/mojang/serialization/Codec",
                "decode",
                "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lcom/mojang/serialization/DataResult;",
                true));
        cpass.instructions.add(new VarInsnNode(ASTORE, 2));
        cpass.instructions.add(new VarInsnNode(ALOAD, 2));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "com/mojang/serialization/DataResult", "isSuccess", "()Z", true));
        cpass.instructions.add(new JumpInsnNode(IFEQ, lFalse));
        cpass.instructions.add(new VarInsnNode(ALOAD, 2));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        cpass.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        cpass.instructions.add(new TypeInsnNode(CHECKCAST, "com/mojang/datafixers/util/Pair"));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        cpass.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/List"));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        cpass.instructions.add(new VarInsnNode(ASTORE, 3));

        cpass.instructions.add(lCLoop);
        cpass.instructions.add(new FrameNode(
                F_FULL,
                4,
                new Object[]{
                    BOOTSTRAP,
                    "com/google/gson/JsonObject",
                    "com/mojang/serialization/DataResult",
                    "java/util/Iterator"
                },
                0,
                new Object[]{}));
        cpass.instructions.add(new VarInsnNode(ALOAD, 3));
        cpass.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        cpass.instructions.add(new JumpInsnNode(IFEQ, lTrue));
        cpass.instructions.add(new VarInsnNode(ALOAD, 3));
        cpass.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cpass.instructions.add(new TypeInsnNode(CHECKCAST, "net/neoforged/neoforge/common/conditions/ICondition"));
        cpass.instructions.add(new VarInsnNode(ALOAD, 0));
        cpass.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "net/neoforged/neoforge/common/conditions/ICondition",
                "test",
                "(Lnet/neoforged/neoforge/common/conditions/ICondition$IContext;)Z",
                true));
        cpass.instructions.add(new JumpInsnNode(IFEQ, lFalse));
        cpass.instructions.add(new JumpInsnNode(GOTO, lCLoop));

        cpass.instructions.add(lCTryEnd);
        cpass.instructions.add(lCCatch);
        cpass.instructions.add(new FrameNode(
                F_FULL,
                2,
                new Object[]{BOOTSTRAP, "com/google/gson/JsonObject"},
                1,
                new Object[]{"java/lang/Throwable"}));
        cpass.instructions.add(new InsnNode(POP));

        cpass.instructions.add(lFalse);
        cpass.instructions.add(new FrameNode(
                F_FULL, 2, new Object[]{BOOTSTRAP, "com/google/gson/JsonObject"}, 0, new Object[]{}));
        cpass.instructions.add(new InsnNode(ICONST_0));
        cpass.instructions.add(new InsnNode(IRETURN));

        cpass.instructions.add(lTrue);
        cpass.instructions.add(new FrameNode(
                F_FULL, 2, new Object[]{BOOTSTRAP, "com/google/gson/JsonObject"}, 0, new Object[]{}));
        cpass.instructions.add(new InsnNode(ICONST_1));
        cpass.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(cpass);

        return cn;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build" / "gradle-9.4.1" / "lib",
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    needed = ("asm-9.", "asm-tree-9.")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = p
        if len(found) == len(needed):
            break
    if len(found) != len(needed):
        raise RuntimeError("OW2 ASM 9.x jars (asm, asm-tree) not found. Set OALGO_ASM_CP.")
    return [found[k] for k in needed]


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for env_key in ("OALGO_JDK25", "JAVA_HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            cand = pathlib.Path(val) / "bin" / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"JDK tool '{name}' not found on PATH / JAVA_HOME / OALGO_JDK25.")


def compute_recipe_changes(zf: zipfile.ZipFile) -> dict[str, bytes | None]:
    names = set(zf.namelist())
    required = set(RECIPE_CONVERSIONS) - REMOVED_RECIPES
    missing = sorted(required - names)
    if missing:
        raise ValueError(f"Not the expected Productive Bees JAR; missing recipes: {missing[:5]}")
    changes: dict[str, bytes | None] = {}
    for entry_name in sorted(names & set(RECIPE_CONVERSIONS)):
        raw_bytes = zf.read(entry_name)
        original = json.loads(raw_bytes.decode("utf-8-sig"))
        converted = RECIPE_CONVERSIONS[entry_name](json.loads(raw_bytes.decode("utf-8-sig")))
        if converted is None:
            changes[entry_name] = None
        elif converted != original:
            changes[entry_name] = (json.dumps(converted, indent=2) + "\n").encode("utf-8")
    return changes


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes | None],
    additions: dict[str, bytes],
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            info_by_name: dict[str, tuple[zipfile.ZipInfo | None, bytes]] = {}
            for zi in zin.infolist():
                if zi.filename in replacements:
                    val = replacements[zi.filename]
                    if val is None:
                        continue
                    info_by_name[zi.filename] = (zi, val)
                else:
                    info_by_name[zi.filename] = (zi, zin.read(zi.filename))
            for add_name, add_bytes in additions.items():
                info_by_name[add_name] = (None, add_bytes)

            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for fname in sorted(info_by_name.keys()):
                    orig_zi, data = info_by_name[fname]
                    out_zi = zipfile.ZipInfo(fname, date_time=ZIP_DT)
                    if fname.startswith("META-INF/jarjar/") and fname.endswith(".jar"):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    if orig_zi is not None:
                        out_zi.external_attr = orig_zi.external_attr
                    zout.writestr(out_zi, data)
        os.replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)


def run_patch(mode: str, jar_path: pathlib.Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if LISTENER_CLASS not in names:
            print(f"ERROR: {jar_path.name} missing {LISTENER_CLASS}", file=sys.stderr)
            return 2
        recipe_changes = compute_recipe_changes(zf)
        listener_bytes = zf.read(LISTENER_CLASS)
        bootstrap_bytes = zf.read(BOOTSTRAP_CLASS) if BOOTSTRAP_CLASS in names else None

    asm_jars = find_asm_jars()
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp_asm = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_pb_asm_") as td:
        work = pathlib.Path(td)
        src_dir = work / "src"
        bin_dir = work / "bin"
        cls_dir = work / "classes"
        src_dir.mkdir()
        bin_dir.mkdir()
        cls_dir.mkdir()

        java_file = src_dir / "PbAsmPatcher.java"
        java_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        lp = cls_dir / LISTENER_CLASS
        lp.parent.mkdir(parents=True, exist_ok=True)
        lp.write_bytes(listener_bytes)
        if bootstrap_bytes is not None:
            (cls_dir / BOOTSTRAP_CLASS).write_bytes(bootstrap_bytes)

        c_res = subprocess.run(
            [javac, "-cp", cp_asm, "-d", str(bin_dir), str(java_file)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stdout, file=sys.stderr)
            print(c_res.stderr, file=sys.stderr)
            return 2

        r_res = subprocess.run(
            [java, "-cp", cp_asm + os.pathsep + str(bin_dir), "PbAsmPatcher", mode, str(cls_dir)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout, end="")
        if r_res.stderr:
            print(r_res.stderr, end="", file=sys.stderr)
        if r_res.returncode not in (0, 1):
            return 2

        asm_pending = r_res.returncode == 1
        if mode == "check":
            any_pending = bool(recipe_changes) or asm_pending
            print(
                f"{jar_path.name}: recipes_pending={len(recipe_changes)} asm_pending={asm_pending} "
                f"({'pending' if any_pending else 'up-to-date'})"
            )
            return 1 if any_pending else 0

        replacements: dict[str, bytes | None] = dict(recipe_changes)
        additions: dict[str, bytes] = {}
        new_listener = (cls_dir / LISTENER_CLASS).read_bytes()
        if new_listener != listener_bytes:
            replacements[LISTENER_CLASS] = new_listener
        bp = cls_dir / BOOTSTRAP_CLASS
        if bp.is_file():
            new_boot = bp.read_bytes()
            if bootstrap_bytes is None or new_boot != bootstrap_bytes:
                additions[BOOTSTRAP_CLASS] = new_boot

        if replacements or additions:
            rewrite_jar_deterministic(jar_path, replacements, additions)
            print(
                f"{jar_path.name}: patched recipes={len(recipe_changes)} "
                f"listener={LISTENER_CLASS in replacements} bootstrap={BOOTSTRAP_CLASS in additions}"
            )
        else:
            print(f"{jar_path.name}: already up-to-date")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch Productive Bees 26.4 compat recipes and 1st-load BeeReloadListener bootstrap."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 up-to-date, 1 pending, 2 error.")
    mode.add_argument("--apply", action="store_true", help="Apply patches deterministically in-place.")
    parser.add_argument("jar", type=pathlib.Path, help="Path to productivebees JAR.")
    args = parser.parse_args()
    try:
        return run_patch("apply" if args.apply else "check", args.jar)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
