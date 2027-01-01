#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for EnderIO-Suite-26.4.jar.

Fixes runtime missing-model warnings and broken conduit rendering on MC 26.4:
  [Render thread/WARN]: Requested a model that was not discovered previously: enderio:block/conduit_item

Root cause:
  Both `ConduitItemModel$Unbaked.resolveDependencies` and
  `ConduitBlockStateModel$Unbaked.resolveDependencies` mark their conduit model
  dependencies during `ModelManager.reload()` -> `ModelDiscovery`, so all 10
  conduit template models (`enderio:block/conduit_item`, `conduit_connection`,
  `conduit_connector`, `conduit_core`, `box/1x1x1`, `conduit_connection_box`,
  `io/input`, `io/in_out`, `io/output`, `io/redstone`, plus any registered
  `ConduitModelModifiers` dependencies) ARE discovered and present in
  `ModelBakery.resolvedModels` during `ModelBakery.bakeModels()`.

  However, both `ConduitItemModel` and `ConduitBlockStateModel` retain the
  `ModelBaker` (`ItemModel$BakingContext.blockModelBaker()` / `this.baker`) and
  defer calling `ModelBaker.getModel(Identifier)` until runtime rendering
  (`ConduitItemModel.update` on every inventory/JEI frame and
  `ConduitBlockStateModel.collectParts` on every chunk mesh build) -- AFTER
  `ModelManager.apply()` completes and FerriteCore's `OalgoModelPruner` prunes
  `ModelBakery.resolvedModels`. Every runtime lookup therefore misses, logs the
  warning, and falls back to `missingModel`.

Fix (100% client-only, server-safe, preserves FerriteCore RAM pruning):
  1. Inject client-only helper
     `com.enderio.enderio.client.content.conduits.model.bundle.port.OalgoConduitModelCache`
     (implementing `net.minecraft.client.resources.model.ModelBaker`) into
     `EnderIO-Suite-26.4.jar`.
  2. Patch `ConduitItemModel`:
     - Add `private final synthetic ResolvedModel oalgo$conduitItemModel`.
     - In `<init>(ItemModel$BakingContext)`, eagerly capture and warm
       `ConduitAdditionalModels.CONDUIT_ITEM` via
       `OalgoConduitModelCache.captureItemModel(context)` during baking (before
       `ModelManager.apply()`).
     - In `update(...)`, read the captured `ResolvedModel` via
       `OalgoConduitModelCache.resolveItemModel(this.oalgo$conduitItemModel, this.context)`
       instead of querying `ModelBakery.resolvedModels` at render time.
  3. Patch `ConduitBlockStateModel`:
     - In `<init>(ModelBaker)`, wrap `baker` with
       `OalgoConduitModelCache.wrapBlockBaker(baker)` so all 9 sibling conduit
       block template models plus `ConduitModelModifiers.getAllModelDependencies()`
       are eagerly captured during baking and served from a tiny local map on
       `getModel(Identifier)` (including through `ConduitBaker`,
       `SimpleModelWrapper.bake`, `oalgo$bakeCached`, and `ConduitModelModifier`).

ASM & JAR invariants:
  - `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
    (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Java 25 (`--release 25`, classfile major <= 69).
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` on all
    `META-INF/jarjar/*.jar` entries.
  - Verifies output with `CheckClassAdapter`, `BasicVerifier`, and raw binary
    duplicate `(name, desc)` member check.
"""

from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR_NAME = "EnderIO-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
MAX_CLASS_MAJOR = 69

PKG_PREFIX = "com/enderio/enderio/client/content/conduits/model/bundle/port/"
ITEM_MODEL_ENTRY = PKG_PREFIX + "ConduitItemModel.class"
BLOCK_MODEL_ENTRY = PKG_PREFIX + "ConduitBlockStateModel.class"
HELPER_ENTRY = PKG_PREFIX + "OalgoConduitModelCache.class"

HELPER_JAVA = r"""
package com.enderio.enderio.client.content.conduits.model.bundle.port;

import com.enderio.enderio.client.content.conduits.model.ConduitAdditionalModels;
import com.enderio.enderio.client.content.conduits.model.modifier.ConduitModelModifiers;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.item.ItemModel;
import net.minecraft.client.resources.model.ModelBaker;
import net.minecraft.client.resources.model.ResolvedModel;
import net.minecraft.client.resources.model.sprite.MaterialBaker;
import net.minecraft.resources.Identifier;

public final class OalgoConduitModelCache implements ModelBaker {
    private final ModelBaker delegate;
    private final Map<Identifier, ResolvedModel> captured;

    private OalgoConduitModelCache(ModelBaker delegate, Map<Identifier, ResolvedModel> captured) {
        this.delegate = delegate;
        this.captured = captured;
    }

    private static ResolvedModel captureOne(ModelBaker baker, Identifier id, boolean warmItemProps) {
        if (baker == null || id == null) {
            return null;
        }
        ResolvedModel model = baker.getModel(id);
        if (model != null) {
            try {
                model.getTopTextureSlots();
                model.getTopGeometry();
                model.getTopAmbientOcclusion();
                if (warmItemProps) {
                    model.getTopGuiLight();
                    model.getTopTransforms();
                }
            } catch (Throwable ignored) {
                // Keep captured model even if an optional slot cannot be pre-warmed.
            }
        }
        return model;
    }

    public static ResolvedModel captureItemModel(ItemModel.BakingContext context) {
        if (context == null) {
            return null;
        }
        return captureOne(context.blockModelBaker(), ConduitAdditionalModels.CONDUIT_ITEM, true);
    }

    public static ResolvedModel resolveItemModel(ResolvedModel cached, ItemModel.BakingContext context) {
        if (cached != null) {
            return cached;
        }
        return context.blockModelBaker().getModel(ConduitAdditionalModels.CONDUIT_ITEM);
    }

    private static void putIfPresent(Map<Identifier, ResolvedModel> out, ModelBaker baker, Identifier id) {
        ResolvedModel model = captureOne(baker, id, false);
        if (model != null) {
            out.put(id, model);
        }
    }

    public static ModelBaker wrapBlockBaker(ModelBaker delegate) {
        if (delegate == null || delegate instanceof OalgoConduitModelCache) {
            return delegate;
        }
        HashMap<Identifier, ResolvedModel> map = new HashMap<>(16);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_CONNECTION);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_CONNECTOR);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_CORE);
        putIfPresent(map, delegate, ConduitAdditionalModels.BOX);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_IO_IN);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_IO_IN_OUT);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_IO_OUT);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_IO_REDSTONE);
        putIfPresent(map, delegate, ConduitAdditionalModels.CONDUIT_CONNECTION_BOX);
        try {
            Set<Identifier> modDeps = ConduitModelModifiers.getAllModelDependencies();
            if (modDeps != null) {
                for (Identifier dep : modDeps) {
                    if (dep != null && !map.containsKey(dep)) {
                        putIfPresent(map, delegate, dep);
                    }
                }
            }
        } catch (Throwable ignored) {
            // ConduitModelModifiers may not be initialized in isolated/synthetic tests.
        }
        return new OalgoConduitModelCache(delegate, map);
    }

    @Override
    public ResolvedModel getModel(Identifier location) {
        ResolvedModel model = this.captured.get(location);
        if (model != null) {
            return model;
        }
        return this.delegate.getModel(location);
    }

    @Override
    public BlockStateModelPart missingBlockModelPart() {
        return this.delegate.missingBlockModelPart();
    }

    @Override
    public MaterialBaker materials() {
        return this.delegate.materials();
    }

    @Override
    public ModelBaker.Interner interner() {
        return this.delegate.interner();
    }

    @Override
    public <T> T compute(ModelBaker.SharedOperationKey<T> key) {
        return this.delegate.compute(key);
    }
}
"""

STUB_FILES: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": (
        "package net.minecraft.resources;\n"
        "public final class Identifier {\n"
        "    private final String value;\n"
        "    public Identifier(String value) { this.value = value; }\n"
        "    @Override public String toString() { return value; }\n"
        "    @Override public int hashCode() { return value.hashCode(); }\n"
        "    @Override public boolean equals(Object o) {\n"
        "        return o instanceof Identifier other && value.equals(other.value);\n"
        "    }\n"
        "}\n"
    ),
    "net/minecraft/client/renderer/block/dispatch/BlockStateModelPart.java": (
        "package net.minecraft.client.renderer.block.dispatch;\n"
        "public interface BlockStateModelPart {}\n"
    ),
    "net/minecraft/client/resources/model/sprite/MaterialBaker.java": (
        "package net.minecraft.client.resources.model.sprite;\n"
        "public class MaterialBaker {}\n"
    ),
    "net/minecraft/client/resources/model/sprite/TextureSlots.java": (
        "package net.minecraft.client.resources.model.sprite;\n"
        "public class TextureSlots {}\n"
    ),
    "net/minecraft/client/resources/model/geometry/UnbakedGeometry.java": (
        "package net.minecraft.client.resources.model.geometry;\n"
        "public interface UnbakedGeometry {}\n"
    ),
    "net/minecraft/client/resources/model/UnbakedModel.java": (
        "package net.minecraft.client.resources.model;\n"
        "public interface UnbakedModel {\n"
        "    enum GuiLight { FRONT, SIDE }\n"
        "}\n"
    ),
    "net/minecraft/client/resources/model/cuboid/ItemTransforms.java": (
        "package net.minecraft.client.resources.model.cuboid;\n"
        "public final class ItemTransforms {}\n"
    ),
    "net/minecraft/client/resources/model/ResolvedModel.java": (
        "package net.minecraft.client.resources.model;\n"
        "import net.minecraft.client.resources.model.cuboid.ItemTransforms;\n"
        "import net.minecraft.client.resources.model.geometry.UnbakedGeometry;\n"
        "import net.minecraft.client.resources.model.sprite.TextureSlots;\n"
        "public interface ResolvedModel {\n"
        "    TextureSlots getTopTextureSlots();\n"
        "    boolean getTopAmbientOcclusion();\n"
        "    UnbakedModel.GuiLight getTopGuiLight();\n"
        "    UnbakedGeometry getTopGeometry();\n"
        "    ItemTransforms getTopTransforms();\n"
        "}\n"
    ),
    "net/minecraft/client/resources/model/ModelBaker.java": (
        "package net.minecraft.client.resources.model;\n"
        "import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;\n"
        "import net.minecraft.client.resources.model.sprite.MaterialBaker;\n"
        "import net.minecraft.resources.Identifier;\n"
        "public interface ModelBaker {\n"
        "    ResolvedModel getModel(Identifier location);\n"
        "    BlockStateModelPart missingBlockModelPart();\n"
        "    MaterialBaker materials();\n"
        "    Interner interner();\n"
        "    <T> T compute(SharedOperationKey<T> key);\n"
        "    interface Interner {}\n"
        "    interface SharedOperationKey<T> {}\n"
        "}\n"
    ),
    "net/minecraft/client/renderer/item/ItemModel.java": (
        "package net.minecraft.client.renderer.item;\n"
        "import net.minecraft.client.resources.model.ModelBaker;\n"
        "public interface ItemModel {\n"
        "    final class BakingContext {\n"
        "        private final ModelBaker baker;\n"
        "        public BakingContext(ModelBaker baker) { this.baker = baker; }\n"
        "        public ModelBaker blockModelBaker() { return this.baker; }\n"
        "    }\n"
        "}\n"
    ),
    "com/enderio/enderio/client/content/conduits/model/ConduitAdditionalModels.java": (
        "package com.enderio.enderio.client.content.conduits.model;\n"
        "import net.minecraft.resources.Identifier;\n"
        "public class ConduitAdditionalModels {\n"
        "    public static final Identifier CONDUIT_CONNECTOR = new Identifier(\"enderio:block/conduit_connector\");\n"
        "    public static final Identifier CONDUIT_CONNECTION = new Identifier(\"enderio:block/conduit_connection\");\n"
        "    public static final Identifier CONDUIT_CORE = new Identifier(\"enderio:block/conduit_core\");\n"
        "    public static final Identifier CONDUIT_ITEM = new Identifier(\"enderio:block/conduit_item\");\n"
        "    public static final Identifier BOX = new Identifier(\"enderio:block/box/1x1x1\");\n"
        "    public static final Identifier CONDUIT_CONNECTION_BOX = new Identifier(\"enderio:block/conduit_connection_box\");\n"
        "    public static final Identifier CONDUIT_IO_IN = new Identifier(\"enderio:block/io/input\");\n"
        "    public static final Identifier CONDUIT_IO_IN_OUT = new Identifier(\"enderio:block/io/in_out\");\n"
        "    public static final Identifier CONDUIT_IO_OUT = new Identifier(\"enderio:block/io/output\");\n"
        "    public static final Identifier CONDUIT_IO_REDSTONE = new Identifier(\"enderio:block/io/redstone\");\n"
        "}\n"
    ),
    "com/enderio/enderio/client/content/conduits/model/modifier/ConduitModelModifiers.java": (
        "package com.enderio.enderio.client.content.conduits.model.modifier;\n"
        "import java.util.Collections;\n"
        "import java.util.Set;\n"
        "import net.minecraft.resources.Identifier;\n"
        "public class ConduitModelModifiers {\n"
        "    public static Set<Identifier> TEST_DEPS = Collections.emptySet();\n"
        "    public static Set<Identifier> getAllModelDependencies() { return TEST_DEPS; }\n"
        "}\n"
    ),
}

PATCHER_JAVA = r"""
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
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchEnderIoConduitModel implements Opcodes {
    private static final String PKG =
            "com/enderio/enderio/client/content/conduits/model/bundle/port/";
    private static final String ITEM_MODEL = PKG + "ConduitItemModel";
    private static final String BLOCK_MODEL = PKG + "ConduitBlockStateModel";
    private static final String CACHE_HELPER = PKG + "OalgoConduitModelCache";
    private static final String ADD_MODELS =
            "com/enderio/enderio/client/content/conduits/model/ConduitAdditionalModels";

    private static final String BAKING_CTX = "net/minecraft/client/renderer/item/ItemModel$BakingContext";
    private static final String BAKING_CTX_DESC = "L" + BAKING_CTX + ";";
    private static final String MODEL_BAKER = "net/minecraft/client/resources/model/ModelBaker";
    private static final String MODEL_BAKER_DESC = "L" + MODEL_BAKER + ";";
    private static final String RESOLVED_MODEL = "net/minecraft/client/resources/model/ResolvedModel";
    private static final String RESOLVED_MODEL_DESC = "L" + RESOLVED_MODEL + ";";
    private static final String ID_DESC = "Lnet/minecraft/resources/Identifier;";

    private static final String ITEM_CACHE_FIELD = "oalgo$conduitItemModel";
    private static final String CAPTURE_ITEM_DESC = "(" + BAKING_CTX_DESC + ")" + RESOLVED_MODEL_DESC;
    private static final String RESOLVE_ITEM_DESC =
            "(" + RESOLVED_MODEL_DESC + BAKING_CTX_DESC + ")" + RESOLVED_MODEL_DESC;
    private static final String WRAP_BAKER_DESC = "(" + MODEL_BAKER_DESC + ")" + MODEL_BAKER_DESC;

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println(
                    "Usage: PatchEnderIoConduitModel <check|apply> <inDir> <outDir> <helperClass>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Path helperSrc = Path.of(args[3]);

        byte[] helperExpected = Files.readAllBytes(helperSrc);
        verifyBytecode(helperExpected, CACHE_HELPER);

        Path itemIn = inDir.resolve(ITEM_MODEL + ".class");
        Path blockIn = inDir.resolve(BLOCK_MODEL + ".class");
        Path helperIn = inDir.resolve(CACHE_HELPER + ".class");

        byte[] itemRaw = Files.readAllBytes(itemIn);
        byte[] blockRaw = Files.readAllBytes(blockIn);
        boolean helperPresent = Files.isRegularFile(helperIn)
                && java.util.Arrays.equals(Files.readAllBytes(helperIn), helperExpected);

        boolean itemPatched = isItemModelPatched(itemRaw);
        boolean blockPatched = isBlockModelPatched(blockRaw);

        if (!apply) {
            boolean allPatched = helperPresent && itemPatched && blockPatched;
            System.out.println("CHECK helper=" + helperPresent
                    + " item=" + itemPatched + " block=" + blockPatched);
            System.exit(allPatched ? 0 : 1);
        }

        int written = 0;
        if (!helperPresent) {
            writeBytes(outDir.resolve(CACHE_HELPER + ".class"), helperExpected);
            written++;
        }
        if (!itemPatched) {
            byte[] patched = patchItemModel(itemRaw);
            verifyBytecode(patched, ITEM_MODEL);
            if (!isItemModelPatched(patched)) {
                throw new IllegalStateException("Post-patch verification failed for " + ITEM_MODEL);
            }
            writeBytes(outDir.resolve(ITEM_MODEL + ".class"), patched);
            written++;
        }
        if (!blockPatched) {
            byte[] patched = patchBlockModel(blockRaw);
            verifyBytecode(patched, BLOCK_MODEL);
            if (!isBlockModelPatched(patched)) {
                throw new IllegalStateException("Post-patch verification failed for " + BLOCK_MODEL);
            }
            writeBytes(outDir.resolve(BLOCK_MODEL + ".class"), patched);
            written++;
        }
        System.out.println("APPLY written=" + written
                + " helper=" + !helperPresent
                + " item=" + !itemPatched
                + " block=" + !blockPatched);
    }

    private static void writeBytes(Path dst, byte[] data) throws IOException {
        Files.createDirectories(dst.getParent());
        Files.write(dst, data);
    }

    private static ClassNode readClassNode(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: flags = 0 (NEVER EXPAND_FRAMES)
        cr.accept(cn, 0);
        return cn;
    }

    private static byte[] writeClassNode(byte[] originalRaw, ClassNode cn) {
        ClassReader cr = new ClassReader(originalRaw);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name
                + (desc == null ? "" : desc));
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean callsStatic(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode[] findUnpatchedItemLookup(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0)) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(v0.getNext());
            if (!(n1 instanceof FieldInsnNode f1
                    && f1.getOpcode() == GETFIELD
                    && ITEM_MODEL.equals(f1.owner)
                    && "context".equals(f1.name)
                    && BAKING_CTX_DESC.equals(f1.desc))) {
                continue;
            }
            AbstractInsnNode n2 = nextReal(f1.getNext());
            if (!(n2 instanceof MethodInsnNode m2
                    && m2.getOpcode() == INVOKEVIRTUAL
                    && BAKING_CTX.equals(m2.owner)
                    && "blockModelBaker".equals(m2.name)
                    && ("()" + MODEL_BAKER_DESC).equals(m2.desc))) {
                continue;
            }
            AbstractInsnNode n3 = nextReal(m2.getNext());
            if (!(n3 instanceof FieldInsnNode f3
                    && f3.getOpcode() == GETSTATIC
                    && ADD_MODELS.equals(f3.owner)
                    && "CONDUIT_ITEM".equals(f3.name)
                    && ID_DESC.equals(f3.desc))) {
                continue;
            }
            AbstractInsnNode n4 = nextReal(f3.getNext());
            if (!(n4 instanceof MethodInsnNode m4
                    && m4.getOpcode() == INVOKEINTERFACE
                    && MODEL_BAKER.equals(m4.owner)
                    && "getModel".equals(m4.name)
                    && ("(" + ID_DESC + ")" + RESOLVED_MODEL_DESC).equals(m4.desc))) {
                continue;
            }
            return new AbstractInsnNode[] { v0, f1, m2, f3, m4 };
        }
        return null;
    }

    private static boolean isItemModelPatched(byte[] raw) {
        ClassNode cn = readClassNode(raw);
        if (!hasField(cn, ITEM_CACHE_FIELD, RESOLVED_MODEL_DESC)) {
            return false;
        }
        MethodNode ctor = requireMethod(cn, "<init>", "(" + BAKING_CTX_DESC + ")V");
        if (!callsStatic(ctor, CACHE_HELPER, "captureItemModel", CAPTURE_ITEM_DESC)) {
            return false;
        }
        MethodNode update = requireMethod(cn, "update", null);
        return callsStatic(update, CACHE_HELPER, "resolveItemModel", RESOLVE_ITEM_DESC)
                && findUnpatchedItemLookup(update) == null;
    }

    private static byte[] patchItemModel(byte[] raw) {
        ClassNode cn = readClassNode(raw);
        if (!hasField(cn, ITEM_CACHE_FIELD, RESOLVED_MODEL_DESC)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC,
                    ITEM_CACHE_FIELD,
                    RESOLVED_MODEL_DESC,
                    null,
                    null));
        }

        MethodNode ctor = requireMethod(cn, "<init>", "(" + BAKING_CTX_DESC + ")V");
        if (!callsStatic(ctor, CACHE_HELPER, "captureItemModel", CAPTURE_ITEM_DESC)) {
            int returns = 0;
            for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == RETURN) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(ALOAD, 0));
                    ins.add(new VarInsnNode(ALOAD, 1));
                    ins.add(new MethodInsnNode(
                            INVOKESTATIC, CACHE_HELPER, "captureItemModel", CAPTURE_ITEM_DESC, false));
                    ins.add(new FieldInsnNode(PUTFIELD, ITEM_MODEL, ITEM_CACHE_FIELD, RESOLVED_MODEL_DESC));
                    ctor.instructions.insertBefore(n, ins);
                    returns++;
                }
            }
            if (returns != 1) {
                throw new IllegalStateException(
                        "Expected exactly 1 RETURN in ConduitItemModel.<init>, found " + returns);
            }
        }

        MethodNode update = requireMethod(cn, "update", null);
        if (!callsStatic(update, CACHE_HELPER, "resolveItemModel", RESOLVE_ITEM_DESC)) {
            AbstractInsnNode[] seq = findUnpatchedItemLookup(update);
            if (seq == null) {
                throw new IllegalStateException(
                        "Could not locate CONDUIT_ITEM ModelBaker.getModel lookup in ConduitItemModel.update");
            }
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(ALOAD, 0));
            repl.add(new FieldInsnNode(GETFIELD, ITEM_MODEL, ITEM_CACHE_FIELD, RESOLVED_MODEL_DESC));
            repl.add(new VarInsnNode(ALOAD, 0));
            repl.add(new FieldInsnNode(GETFIELD, ITEM_MODEL, "context", BAKING_CTX_DESC));
            repl.add(new MethodInsnNode(
                    INVOKESTATIC, CACHE_HELPER, "resolveItemModel", RESOLVE_ITEM_DESC, false));
            update.instructions.insertBefore(seq[0], repl);
            for (AbstractInsnNode old : seq) {
                update.instructions.remove(old);
            }
            if (findUnpatchedItemLookup(update) != null) {
                throw new IllegalStateException(
                        "Unexpected duplicate CONDUIT_ITEM lookup in ConduitItemModel.update");
            }
        }

        return writeClassNode(raw, cn);
    }

    private static boolean isBlockModelPatched(byte[] raw) {
        ClassNode cn = readClassNode(raw);
        MethodNode ctor = requireMethod(cn, "<init>", "(" + MODEL_BAKER_DESC + ")V");
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTFIELD
                    && BLOCK_MODEL.equals(fi.owner)
                    && "baker".equals(fi.name)
                    && MODEL_BAKER_DESC.equals(fi.desc)) {
                AbstractInsnNode prev = prevReal(fi.getPrevious());
                if (prev instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESTATIC
                        && CACHE_HELPER.equals(mi.owner)
                        && "wrapBlockBaker".equals(mi.name)
                        && WRAP_BAKER_DESC.equals(mi.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static byte[] patchBlockModel(byte[] raw) {
        ClassNode cn = readClassNode(raw);
        MethodNode ctor = requireMethod(cn, "<init>", "(" + MODEL_BAKER_DESC + ")V");
        int patched = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTFIELD
                    && BLOCK_MODEL.equals(fi.owner)
                    && "baker".equals(fi.name)
                    && MODEL_BAKER_DESC.equals(fi.desc)) {
                AbstractInsnNode prev = prevReal(fi.getPrevious());
                if (!(prev instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESTATIC
                        && CACHE_HELPER.equals(mi.owner)
                        && "wrapBlockBaker".equals(mi.name)
                        && WRAP_BAKER_DESC.equals(mi.desc))) {
                    ctor.instructions.insertBefore(
                            fi,
                            new MethodInsnNode(
                                    INVOKESTATIC, CACHE_HELPER, "wrapBlockBaker", WRAP_BAKER_DESC, false));
                    patched++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException(
                    "Expected 1 baker PUTFIELD in ConduitBlockStateModel.<init>, patched " + patched);
        }
        return writeClassNode(raw, cn);
    }

    private static void verifyBytecode(byte[] bytecode, String expectedInternalName) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!expectedInternalName.equals(cn.name)) {
            throw new IllegalStateException(
                    "Unexpected class name: " + cn.name + " != " + expectedInternalName);
        }
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Classfile major > 69: " + cn.name + " major=" + major);
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }
}
"""


def parse_class_binary_check(data: bytes, label: str) -> None:
    """Verify major <= 69 and zero duplicate (name, desc) fields or methods."""
    if len(data) < 24 or data[:4] != b"\xca\xfe\xba\xbe":
        raise RuntimeError(f"{label}: invalid class magic")
    _minor, major, cp_count = struct.unpack_from(">HHH", data, 4)
    if major > MAX_CLASS_MAJOR:
        raise RuntimeError(f"{label}: classfile major {major} > {MAX_CLASS_MAJOR}")

    pos = 10
    utf8_pool: dict[int, str] = {}
    idx = 1
    while idx < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:
            ln = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            utf8_pool[idx] = data[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif tag in (3, 4):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            idx += 1
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag == 15:
            pos += 3
        else:
            raise RuntimeError(f"{label}: unknown constant pool tag {tag}")
        idx += 1

    pos += 6  # access, this, super
    iface_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2 + iface_count * 2

    for section in ("field", "method"):
        count = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        seen: set[tuple[str, str]] = set()
        for _ in range(count):
            _acc, name_idx, desc_idx, attr_count = struct.unpack_from(">HHHH", data, pos)
            pos += 8
            key = (utf8_pool.get(name_idx, f"#{name_idx}"), utf8_pool.get(desc_idx, f"#{desc_idx}"))
            if key in seen:
                raise RuntimeError(f"{label}: duplicate {section} {key[0]}{key[1]}")
            seen.add(key)
            for _ in range(attr_count):
                _aname, alen = struct.unpack_from(">HI", data, pos)
                pos += 6 + alen


def resolve_jar_path(target: Path) -> Path:
    if target.is_dir():
        candidate = target / DEFAULT_JAR_NAME
        if not candidate.is_file():
            raise FileNotFoundError(f"Missing {DEFAULT_JAR_NAME} in {target}")
        return candidate
    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")
    return target


def compile_helper_and_patcher(tmp: Path, javac: str, asm_cp: str) -> tuple[Path, Path]:
    stub_dir = tmp / "stubs"
    helper_src_dir = tmp / "helper_src"
    helper_cls_dir = tmp / "helper_cls"
    patcher_cls_dir = tmp / "patcher_cls"
    for d in (stub_dir, helper_src_dir, helper_cls_dir, patcher_cls_dir):
        d.mkdir(parents=True, exist_ok=True)

    stub_paths: list[str] = []
    for rel, body in STUB_FILES.items():
        p = stub_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
        stub_paths.append(str(p))

    helper_src = helper_src_dir / (PKG_PREFIX + "OalgoConduitModelCache.java")
    helper_src.parent.mkdir(parents=True, exist_ok=True)
    helper_src.write_text(HELPER_JAVA, encoding="utf-8")

    c_helper = subprocess.run(
        [javac, "--release", "25", "-encoding", "UTF-8", "-d", str(helper_cls_dir), *stub_paths, str(helper_src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if c_helper.returncode != 0:
        raise RuntimeError(f"Helper compile failed:\n{c_helper.stdout}\n{c_helper.stderr}")

    helper_class = helper_cls_dir / HELPER_ENTRY
    parse_class_binary_check(helper_class.read_bytes(), HELPER_ENTRY)

    patcher_src = tmp / "PatchEnderIoConduitModel.java"
    patcher_src.write_text(PATCHER_JAVA, encoding="utf-8")
    c_patcher = subprocess.run(
        [javac, "--release", "25", "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(patcher_cls_dir), str(patcher_src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if c_patcher.returncode != 0:
        raise RuntimeError(f"Patcher compile failed:\n{c_patcher.stdout}\n{c_patcher.stderr}")

    return helper_class, patcher_cls_dir


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in seen:
                        raise RuntimeError(f"Duplicate entry in source JAR: {name}")
                    if is_signature_entry(name):
                        continue
                    seen.add(name)
                    data = updates.get(name)
                    if data is None:
                        data = zin.read(name)

                    name_low = name.lower()
                    is_jij = name_low.startswith("meta-inf/jarjar/") and name_low.endswith(".jar")
                    compress = (
                        zipfile.ZIP_STORED
                        if (is_jij or info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                        else zipfile.ZIP_DEFLATED
                    )
                    out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_zi.compress_type = compress
                    out_zi.external_attr = info.external_attr
                    out_zi.internal_attr = info.internal_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.extra = b""
                    if compress == zipfile.ZIP_STORED:
                        out_zi.file_size = len(data)
                        out_zi.compress_size = len(data)
                        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=compress)

                for name in sorted(updates):
                    if name in seen:
                        continue
                    seen.add(name)
                    data = updates[name]
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    out_zi.external_attr = 0o100644 << 16
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)

        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in patched JAR: {jar_path.name}")
            for zi in zchk.infolist():
                low = zi.filename.lower()
                if is_signature_entry(zi.filename):
                    raise RuntimeError(f"Signature entry leaked into output JAR: {zi.filename}")
                if low.startswith("meta-inf/jarjar/") and low.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"JiJ entry not ZIP_STORED: {zi.filename}")

        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def run_jar_op(jar_path: Path, apply_mode: bool, asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_eio_conduit_model_") as td:
        tmp = Path(td)
        helper_class, patcher_cls_dir = compile_helper_and_patcher(tmp, javac, asm_cp)

        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        has_sigs = False
        has_bad_jij = False
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (ITEM_MODEL_ENTRY, BLOCK_MODEL_ENTRY):
                if req not in names:
                    print(f"ERROR: missing {req} in {jar_path}", file=sys.stderr)
                    return 2
                dest = in_dir / req
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(req))
            if HELPER_ENTRY in names:
                dest = in_dir / HELPER_ENTRY
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(HELPER_ENTRY))
            for zi in zf.infolist():
                if is_signature_entry(zi.filename):
                    has_sigs = True
                low = zi.filename.lower()
                if low.startswith("meta-inf/jarjar/") and low.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                    has_bad_jij = True

        mode = "apply" if apply_mode else "check"
        cp = f"{patcher_cls_dir}{os.pathsep}{asm_cp}"
        res = subprocess.run(
            [java, "-cp", cp, "PatchEnderIoConduitModel", mode, str(in_dir), str(out_dir), str(helper_class)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.stdout.strip():
            print(res.stdout.strip())
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)

        if not apply_mode:
            if res.returncode == 0 and not has_sigs and not has_bad_jij:
                print(f"[OK] {jar_path.name}")
                return 0
            if res.returncode == 1 or has_sigs or has_bad_jij:
                print(f"[NEEDS_PATCH] {jar_path.name} (rc={res.returncode}, sigs={has_sigs}, bad_jij={has_bad_jij})")
                return 1
            return res.returncode

        if res.returncode != 0:
            return res.returncode

        updates: dict[str, bytes] = {}
        for rel in (HELPER_ENTRY, ITEM_MODEL_ENTRY, BLOCK_MODEL_ENTRY):
            out_file = out_dir / rel
            if out_file.is_file():
                raw = out_file.read_bytes()
                parse_class_binary_check(raw, rel)
                updates[rel] = raw

        if not updates and not has_sigs and not has_bad_jij:
            print(f"[ALREADY_PATCHED] {jar_path.name}")
            return 0

        rewrite_jar(jar_path, updates)
        print(f"[PATCHED] {jar_path.name} (updated={len(updates)} classes)")
        return 0


SYNTHETIC_ITEM_MODEL_JAVA = r"""
package com.enderio.enderio.client.content.conduits.model.bundle.port;

import com.enderio.enderio.client.content.conduits.model.ConduitAdditionalModels;
import net.minecraft.client.renderer.item.ItemModel;
import net.minecraft.client.resources.model.ResolvedModel;

public class ConduitItemModel implements ItemModel {
    private final ItemModel.BakingContext context;
    public ResolvedModel lastResolved;

    public ConduitItemModel(ItemModel.BakingContext context) {
        this.context = context;
    }

    public void update() {
        ResolvedModel model = this.context.blockModelBaker().getModel(ConduitAdditionalModels.CONDUIT_ITEM);
        this.lastResolved = model;
    }
}
"""

SYNTHETIC_BLOCK_MODEL_JAVA = r"""
package com.enderio.enderio.client.content.conduits.model.bundle.port;

import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.resources.model.ModelBaker;
import net.minecraft.client.resources.model.ResolvedModel;
import net.minecraft.resources.Identifier;

public class ConduitBlockStateModel {
    private final ModelBaker baker;
    private final ConcurrentHashMap<Object, Object> oalgo$partCache;

    public ConduitBlockStateModel(ModelBaker baker) {
        this.baker = baker;
        this.oalgo$partCache = new ConcurrentHashMap<>();
    }

    public ResolvedModel query(Identifier id) {
        return this.baker.getModel(id);
    }

    public ModelBaker getBaker() {
        return this.baker;
    }
}
"""

SELF_TEST_HARNESS_JAVA = r"""
import com.enderio.enderio.client.content.conduits.model.ConduitAdditionalModels;
import com.enderio.enderio.client.content.conduits.model.bundle.port.ConduitBlockStateModel;
import com.enderio.enderio.client.content.conduits.model.bundle.port.ConduitItemModel;
import com.enderio.enderio.client.content.conduits.model.bundle.port.OalgoConduitModelCache;
import com.enderio.enderio.client.content.conduits.model.modifier.ConduitModelModifiers;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.item.ItemModel;
import net.minecraft.client.resources.model.ModelBaker;
import net.minecraft.client.resources.model.ResolvedModel;
import net.minecraft.client.resources.model.UnbakedModel;
import net.minecraft.client.resources.model.cuboid.ItemTransforms;
import net.minecraft.client.resources.model.geometry.UnbakedGeometry;
import net.minecraft.client.resources.model.sprite.MaterialBaker;
import net.minecraft.client.resources.model.sprite.TextureSlots;
import net.minecraft.resources.Identifier;

public final class SelfTestHarness {
    static final class StubResolvedModel implements ResolvedModel {
        final Identifier id;
        int warmCount = 0;

        StubResolvedModel(Identifier id) { this.id = id; }
        @Override public TextureSlots getTopTextureSlots() { warmCount++; return new TextureSlots(); }
        @Override public boolean getTopAmbientOcclusion() { warmCount++; return true; }
        @Override public UnbakedModel.GuiLight getTopGuiLight() { warmCount++; return UnbakedModel.GuiLight.SIDE; }
        @Override public UnbakedGeometry getTopGeometry() { warmCount++; return new UnbakedGeometry() {}; }
        @Override public ItemTransforms getTopTransforms() { warmCount++; return new ItemTransforms(); }
    }

    static final class PrunableMockBaker implements ModelBaker {
        final Map<Identifier, ResolvedModel> resolved = new HashMap<>();
        final AtomicInteger missCount = new AtomicInteger();
        final MaterialBaker materialBaker = new MaterialBaker();
        final BlockStateModelPart missingPart = new BlockStateModelPart() {};
        final Interner interner = new Interner() {};

        @Override
        public ResolvedModel getModel(Identifier location) {
            ResolvedModel m = resolved.get(location);
            if (m == null) {
                missCount.incrementAndGet();
                throw new AssertionError("Requested model after prune: " + location);
            }
            return m;
        }

        @Override public BlockStateModelPart missingBlockModelPart() { return missingPart; }
        @Override public MaterialBaker materials() { return materialBaker; }
        @Override public Interner interner() { return interner; }
        @Override public <T> T compute(SharedOperationKey<T> key) { return null; }
    }

    public static void main(String[] args) {
        Identifier extraModDep = new Identifier("enderio:block/conduit_extra_modifier");
        ConduitModelModifiers.TEST_DEPS = Set.of(extraModDep);

        Identifier[] allIds = new Identifier[] {
            ConduitAdditionalModels.CONDUIT_ITEM,
            ConduitAdditionalModels.CONDUIT_CONNECTION,
            ConduitAdditionalModels.CONDUIT_CONNECTOR,
            ConduitAdditionalModels.CONDUIT_CORE,
            ConduitAdditionalModels.BOX,
            ConduitAdditionalModels.CONDUIT_IO_IN,
            ConduitAdditionalModels.CONDUIT_IO_IN_OUT,
            ConduitAdditionalModels.CONDUIT_IO_OUT,
            ConduitAdditionalModels.CONDUIT_IO_REDSTONE,
            ConduitAdditionalModels.CONDUIT_CONNECTION_BOX,
            extraModDep,
        };

        PrunableMockBaker baker = new PrunableMockBaker();
        Map<Identifier, StubResolvedModel> expected = new HashMap<>();
        for (Identifier id : allIds) {
            StubResolvedModel rm = new StubResolvedModel(id);
            baker.resolved.put(id, rm);
            expected.put(id, rm);
        }

        // Phase 1: Bake models while ModelBakery.resolvedModels is populated
        ItemModel.BakingContext ctx = new ItemModel.BakingContext(baker);
        ConduitItemModel itemModel = new ConduitItemModel(ctx);
        ConduitBlockStateModel blockModel = new ConduitBlockStateModel(baker);

        // Phase 2: Simulate FerriteCore OalgoModelPruner clearing ModelBakery.resolvedModels
        baker.resolved.clear();

        // Phase 3: Runtime render queries MUST succeed with 0 delegate misses
        itemModel.update();
        if (itemModel.lastResolved != expected.get(ConduitAdditionalModels.CONDUIT_ITEM)) {
            throw new AssertionError("ConduitItemModel did not return captured CONDUIT_ITEM model");
        }
        if (expected.get(ConduitAdditionalModels.CONDUIT_ITEM).warmCount < 5) {
            throw new AssertionError("CONDUIT_ITEM properties were not warmed during capture");
        }

        for (Identifier id : allIds) {
            if (id.equals(ConduitAdditionalModels.CONDUIT_ITEM)) {
                continue;
            }
            ResolvedModel got = blockModel.query(id);
            if (got != expected.get(id)) {
                throw new AssertionError("ConduitBlockStateModel mismatch for " + id);
            }
        }

        // Delegation & null-safety checks
        if (blockModel.getBaker().materials() != baker.materialBaker) {
            throw new AssertionError("materials() delegation mismatch");
        }
        if (blockModel.getBaker().missingBlockModelPart() != baker.missingPart) {
            throw new AssertionError("missingBlockModelPart() delegation mismatch");
        }
        if (blockModel.getBaker().interner() != baker.interner) {
            throw new AssertionError("interner() delegation mismatch");
        }
        if (OalgoConduitModelCache.wrapBlockBaker(null) != null) {
            throw new AssertionError("wrapBlockBaker(null) must return null");
        }
        if (OalgoConduitModelCache.wrapBlockBaker(blockModel.getBaker()) != blockModel.getBaker()) {
            throw new AssertionError("wrapBlockBaker must not double-wrap");
        }
        if (OalgoConduitModelCache.captureItemModel(null) != null) {
            throw new AssertionError("captureItemModel(null) must return null");
        }
        if (baker.missCount.get() != 0) {
            throw new AssertionError("Unexpected delegate misses: " + baker.missCount.get());
        }
        System.out.println("SELF_TEST_RUNTIME_OK models=" + allIds.length + " misses=0");
    }
}
"""


def run_self_test(asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="oalgo_eio_conduit_selftest_") as td:
        tmp = Path(td)
        src_dir = tmp / "src"
        cls_dir = tmp / "cls"
        src_dir.mkdir(parents=True, exist_ok=True)
        cls_dir.mkdir(parents=True, exist_ok=True)

        src_files: list[str] = []
        for rel, body in STUB_FILES.items():
            p = src_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
            src_files.append(str(p))

        for rel, body in (
            (PKG_PREFIX + "ConduitItemModel.java", SYNTHETIC_ITEM_MODEL_JAVA),
            (PKG_PREFIX + "ConduitBlockStateModel.java", SYNTHETIC_BLOCK_MODEL_JAVA),
        ):
            p = src_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
            src_files.append(str(p))

        comp = subprocess.run(
            [javac, "--release", "25", "-encoding", "UTF-8", "-d", str(cls_dir), *src_files],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"Self-test synthetic compile failed:\n{comp.stdout}\n{comp.stderr}")

        syn_jar = tmp / DEFAULT_JAR_NAME
        with zipfile.ZipFile(syn_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(cls_dir.rglob("*.class")):
                rel = p.relative_to(cls_dir).as_posix()
                zf.writestr(rel, p.read_bytes())
            # Add a stored JiJ entry and a stale signature entry to test packaging invariants
            jij_zi = zipfile.ZipInfo("META-INF/jarjar/dummy-nested.jar", date_time=FIXED_ZIP_TIME)
            jij_zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(jij_zi, b"PK\x05\x06" + b"\x00" * 18, compress_type=zipfile.ZIP_STORED)
            zf.writestr("META-INF/TEST.SF", b"Signature-Version: 1.0\n")

        # 1. Pre-patch check must return 1
        rc_pre = run_jar_op(syn_jar, apply_mode=False, asm_dir=asm_dir)
        if rc_pre != 1:
            raise RuntimeError(f"Expected pre-patch --check rc=1, got {rc_pre}")

        # 2. Apply must return 0
        rc_apply1 = run_jar_op(syn_jar, apply_mode=True, asm_dir=asm_dir)
        if rc_apply1 != 0:
            raise RuntimeError(f"Expected --apply rc=0, got {rc_apply1}")
        sha_after_1 = sha256_file(syn_jar)

        # 3. Post-patch check must return 0
        rc_post = run_jar_op(syn_jar, apply_mode=False, asm_dir=asm_dir)
        if rc_post != 0:
            raise RuntimeError(f"Expected post-patch --check rc=0, got {rc_post}")

        # 4. Second apply must be idempotent (exact same SHA-256)
        rc_apply2 = run_jar_op(syn_jar, apply_mode=True, asm_dir=asm_dir)
        if rc_apply2 != 0:
            raise RuntimeError(f"Expected second --apply rc=0, got {rc_apply2}")
        sha_after_2 = sha256_file(syn_jar)
        if sha_after_1 != sha_after_2:
            raise RuntimeError(f"Non-idempotent apply: {sha_after_1} != {sha_after_2}")

        # 5. Verify ZIP packaging invariants (signature stripped, JiJ ZIP_STORED)
        with zipfile.ZipFile(syn_jar, "r") as zf:
            names = zf.namelist()
            if "META-INF/TEST.SF" in names:
                raise RuntimeError("Self-test failed: META-INF/TEST.SF was not stripped")
            jij = zf.getinfo("META-INF/jarjar/dummy-nested.jar")
            if jij.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError("Self-test failed: JiJ entry not ZIP_STORED")

        # 6. Execute runtime verification under `java -Xverify:all`
        harness_src = tmp / "SelfTestHarness.java"
        harness_cls = tmp / "harness_cls"
        harness_cls.mkdir(parents=True, exist_ok=True)
        harness_src.write_text(SELF_TEST_HARNESS_JAVA, encoding="utf-8")
        c_h = subprocess.run(
            [javac, "--release", "25", "-encoding", "UTF-8", "-cp", str(syn_jar), "-d", str(harness_cls), str(harness_src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if c_h.returncode != 0:
            raise RuntimeError(f"Self-test harness compile failed:\n{c_h.stdout}\n{c_h.stderr}")

        r_h = subprocess.run(
            [java, "-Xverify:all", "-cp", f"{harness_cls}{os.pathsep}{syn_jar}", "SelfTestHarness"],
            capture_output=True,
            text=True,
            check=False,
        )
        if r_h.stdout.strip():
            print(r_h.stdout.strip())
        if r_h.stderr.strip():
            print(r_h.stderr.strip(), file=sys.stderr)
        if r_h.returncode != 0:
            raise RuntimeError(f"Self-test runtime harness failed with rc={r_h.returncode}")

    print("[SELF-TEST PASS]")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Capture EnderIO conduit item & block ResolvedModels at bake time (MC 26.4)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check; exit 0 iff patched")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    mode.add_argument("--self-test", action="store_true", help="Run full synthetic + -Xverify:all self-test")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test(asm_dir=args.asm_dir)

    target = resolve_jar_path(Path(args.check or args.apply))
    return run_jar_op(target, apply_mode=bool(args.apply), asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
