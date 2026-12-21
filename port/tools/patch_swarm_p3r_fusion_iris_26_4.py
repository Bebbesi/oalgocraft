#!/usr/bin/env python3
"""
p3r Fusion + Iris 1.12.5+ (MC 26.4) PBR Compat Patcher (`SuperMartijn642-Suite-26.4.jar` / `fusion-*.jar`).

Root cause (measured live on RTX 3070 Vulkan with Iris 1.12.5+mc26.4.1 + OalgoCraft-Bliss-Vulkan):
  When shaders are enabled, `AtlasPBRLoader.load` invokes Fusion's
  `AtlasPBRLoaderMixinIris`, triggering `IrisPBRTextureCreationHandler.<clinit>`.
  Fusion 1.3.17 reflects against two pre-26.4 Iris internal signatures that changed in
  Iris 1.12.5+mc26.4.1:
  1. `AtlasPBRLoader$PBRSpriteContents.<init>` changed from 5 args
     `(Identifier, FrameSize, NativeImage, ResourceMetadata, PBRType)` to 6 args
     `(Identifier, FrameSize, NativeImage, Optional<AnimationMetadataSection>,
     Optional<TextureMetadataSection>, PBRType)`, matching MC 26.4 `SpriteContents.<init>`,
     causing `ExceptionInInitializerError -> NoSuchMethodException` on the very first
     in-world frame with shaders enabled.
  2. `AtlasPBRLoader$PBRTextureAtlasSprite` removed the redundant `pbrContents` shadow
     field (storing contents solely in `TextureAtlasSprite.contents`, which Fusion already
     sets via its own AccessTransformer), which would otherwise fail immediately afterward
     with `NoSuchFieldException: pbrContents`.

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, explicit StackMapTables with COMPUTE_MAXS, preserving ZIP_STORED on
directories and nested *.jar entries):
  Patches `com/supermartijn642/fusion/integration/iris/IrisPBRTextureCreationHandler.class`:
  1. Adds `oalgo$findPbrSpriteContentsCtor(Class)` that resolves Iris 1.12.5+'s 6-arg
     `PBRSpriteContents.<init>(Identifier, FrameSize, NativeImage, Optional, Optional, PBRType)`
     with fallback to the legacy 5-arg constructor, and updates `<clinit>` to use it.
  2. Adds `oalgo$newPbrSpriteContents(Constructor, Identifier, FrameSize, NativeImage,
     ResourceMetadata, PBRType)` that unpacks `AnimationMetadataSection.TYPE` and
     `TextureMetadataSection.TYPE` `Optional`s for the 6-arg constructor (with null-safe
     `ResourceMetadata.EMPTY` guard and 5-arg fallback), and updates
     `instantiatePBRTextureAtlasSprite` to use it.
  3. Adds `oalgo$findOptionalField(Class, String)` and `oalgo$setOptionalField(Field,
     Object, Object)` so `pbrContents` is gracefully `null` on Iris 1.12.5+ (where
     `TextureAtlasSprite.contents` is the sole contents field) instead of throwing
     `NoSuchFieldException` / `NullPointerException`.

Usage:
  python -B port/tools/patch_swarm_p3r_fusion_iris_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3r_fusion_iris_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

FUSION_CLS = "com/supermartijn642/fusion/integration/iris/IrisPBRTextureCreationHandler.class"
FUSION_MARKER = "META-INF/oalgo-p3r-fusion-iris-pbr-26.4.marker"
FUSION_MARKER_VAL = b"p3r-fusion-iris-pbr-v1\n"

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(SF|DSA|RSA|EC)$", re.IGNORECASE)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

public final class PatchP3rFusionIris264 {

    private static final String HANDLER =
        "com/supermartijn642/fusion/integration/iris/IrisPBRTextureCreationHandler";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String FRAME_SIZE =
        "net/minecraft/client/resources/metadata/animation/FrameSize";
    private static final String NATIVE_IMAGE = "com/mojang/blaze3d/platform/NativeImage";
    private static final String RESOURCE_METADATA =
        "net/minecraft/server/packs/resources/ResourceMetadata";
    private static final String ANIM_META =
        "net/minecraft/client/resources/metadata/animation/AnimationMetadataSection";
    private static final String TEX_META =
        "net/minecraft/client/resources/metadata/texture/TextureMetadataSection";
    private static final String META_TYPE =
        "net/minecraft/server/packs/metadata/MetadataSectionType";
    private static final String PBR_TYPE = "net/irisshaders/iris/pbr/texture/PBRType";

    private static final String FIND_CTOR_NAME = "oalgo$findPbrSpriteContentsCtor";
    private static final String FIND_CTOR_DESC =
        "(Ljava/lang/Class;)Ljava/lang/reflect/Constructor;";

    private static final String NEW_CONTENTS_NAME = "oalgo$newPbrSpriteContents";
    private static final String NEW_CONTENTS_DESC =
        "(Ljava/lang/reflect/Constructor;"
        + "L" + IDENTIFIER + ";"
        + "L" + FRAME_SIZE + ";"
        + "L" + NATIVE_IMAGE + ";"
        + "L" + RESOURCE_METADATA + ";"
        + "L" + PBR_TYPE + ";)Ljava/lang/Object;";

    private static final String FIND_FIELD_NAME = "oalgo$findOptionalField";
    private static final String FIND_FIELD_DESC =
        "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;";

    private static final String SET_FIELD_NAME = "oalgo$setOptionalField";
    private static final String SET_FIELD_DESC =
        "(Ljava/lang/reflect/Field;Ljava/lang/Object;Ljava/lang/Object;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchP3rFusionIris264 <check|apply> <classfile>");
            System.exit(2);
        }
        String mode = args[0];
        Path path = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(path);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        if (!HANDLER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        boolean hasFindCtor = hasMethod(cn, FIND_CTOR_NAME, FIND_CTOR_DESC);
        boolean hasNewContents = hasMethod(cn, NEW_CONTENTS_NAME, NEW_CONTENTS_DESC);
        boolean hasFindField = hasMethod(cn, FIND_FIELD_NAME, FIND_FIELD_DESC);
        boolean hasSetField = hasMethod(cn, SET_FIELD_NAME, SET_FIELD_DESC);

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode inst = findMethod(cn, "instantiatePBRTextureAtlasSprite", null);
        if (clinit == null || inst == null) {
            System.err.println("Missing expected methods in " + HANDLER);
            System.exit(2);
        }

        boolean clinitUsesFindCtor = callsStatic(clinit, HANDLER, FIND_CTOR_NAME, FIND_CTOR_DESC);
        boolean clinitUsesFindField = callsStatic(clinit, HANDLER, FIND_FIELD_NAME, FIND_FIELD_DESC);
        boolean instUsesNewContents = callsStatic(inst, HANDLER, NEW_CONTENTS_NAME, NEW_CONTENTS_DESC);
        boolean instUsesSetField = callsStatic(inst, HANDLER, SET_FIELD_NAME, SET_FIELD_DESC);

        boolean fullyPatched = hasFindCtor && hasNewContents && hasFindField && hasSetField
            && clinitUsesFindCtor && clinitUsesFindField && instUsesNewContents && instUsesSetField;

        if ("check".equals(mode)) {
            if (fullyPatched) {
                System.out.println("OK:fusion_iris_pbr");
                System.exit(0);
            }
            System.out.println(
                "PENDING:fusion_iris_pbr(helpers="
                + hasFindCtor + "/" + hasNewContents + "/" + hasFindField + "/" + hasSetField
                + ",sites="
                + clinitUsesFindCtor + "/" + clinitUsesFindField + "/"
                + instUsesNewContents + "/" + instUsesSetField + ")"
            );
            System.exit(1);
        }

        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        if (fullyPatched) {
            System.out.println("ALREADY_PATCHED:fusion_iris_pbr");
            System.exit(0);
        }

        if (!clinitUsesFindCtor) {
            patchClinitCtorLookup(clinit);
        }
        if (!clinitUsesFindField) {
            patchClinitFieldLookup(clinit);
        }
        if (!instUsesNewContents) {
            patchInstantiateCtorCall(inst);
        }
        if (!instUsesSetField) {
            patchInstantiateFieldSet(inst);
        }

        if (!hasFindCtor) {
            cn.methods.add(buildFindCtorMethod());
        }
        if (!hasNewContents) {
            cn.methods.add(buildNewContentsMethod());
        }
        if (!hasFindField) {
            cn.methods.add(buildFindOptionalFieldMethod());
        }
        if (!hasSetField) {
            cn.methods.add(buildSetOptionalFieldMethod());
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(path, out);
        System.out.println("PATCHED:fusion_iris_pbr");
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        return null;
    }

    private static boolean callsStatic(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static void removeRange(InsnList insns, AbstractInsnNode start, AbstractInsnNode endInclusive) {
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) {
                insns.remove(cur);
            }
            if (cur == endInclusive) {
                break;
            }
            cur = nxt;
        }
    }

    private static void patchClinitCtorLookup(MethodNode clinit) {
        // Match:
        //   iconst_5; anewarray java/lang/Class; ... ldc LResourceMetadata; ...
        //   invokevirtual java/lang/Class.getDeclaredConstructor([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() != Opcodes.ICONST_5) {
                continue;
            }
            AbstractInsnNode arr = nextReal(n.getNext());
            if (!(arr instanceof TypeInsnNode ti)
                || ti.getOpcode() != Opcodes.ANEWARRAY
                || !"java/lang/Class".equals(ti.desc)) {
                continue;
            }
            boolean sawResourceMetadata = false;
            AbstractInsnNode cur = arr.getNext();
            MethodInsnNode call = null;
            int steps = 0;
            while (cur != null && steps < 40) {
                if (cur instanceof LdcInsnNode ldc
                    && ldc.cst instanceof Type t
                    && ("L" + RESOURCE_METADATA + ";").equals(t.getDescriptor())) {
                    sawResourceMetadata = true;
                }
                if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/Class".equals(mi.owner)
                    && "getDeclaredConstructor".equals(mi.name)
                    && "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;".equals(mi.desc)) {
                    call = mi;
                    break;
                }
                cur = cur.getNext();
                steps++;
            }
            if (sawResourceMetadata && call != null) {
                clinit.instructions.insertBefore(
                    n,
                    new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLER, FIND_CTOR_NAME, FIND_CTOR_DESC, false)
                );
                removeRange(clinit.instructions, n, call);
                return;
            }
        }
        throw new IllegalStateException("Could not find 5-arg PBRSpriteContents constructor lookup in <clinit>");
    }

    private static void patchClinitFieldLookup(MethodNode clinit) {
        // Match:
        //   ldc "pbrContents"
        //   invokevirtual java/lang/Class.getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;
        //   putstatic HANDLER.pbrSpriteContentsField:Ljava/lang/reflect/Field;
        //   getstatic HANDLER.pbrSpriteContentsField:Ljava/lang/reflect/Field;
        //   iconst_1
        //   invokevirtual java/lang/reflect/Field.setAccessible(Z)V
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof LdcInsnNode ldc) || !"pbrContents".equals(ldc.cst)) {
                continue;
            }
            AbstractInsnNode a1 = nextReal(n.getNext());
            AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext());
            AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext());
            AbstractInsnNode a4 = a3 == null ? null : nextReal(a3.getNext());
            AbstractInsnNode a5 = a4 == null ? null : nextReal(a4.getNext());
            if (a1 instanceof MethodInsnNode m1
                && m1.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "java/lang/Class".equals(m1.owner)
                && "getDeclaredField".equals(m1.name)
                && a2 instanceof FieldInsnNode f2
                && f2.getOpcode() == Opcodes.PUTSTATIC
                && HANDLER.equals(f2.owner)
                && "pbrSpriteContentsField".equals(f2.name)
                && a3 instanceof FieldInsnNode f3
                && f3.getOpcode() == Opcodes.GETSTATIC
                && HANDLER.equals(f3.owner)
                && "pbrSpriteContentsField".equals(f3.name)
                && a4 != null && a4.getOpcode() == Opcodes.ICONST_1
                && a5 instanceof MethodInsnNode m5
                && m5.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "java/lang/reflect/Field".equals(m5.owner)
                && "setAccessible".equals(m5.name)) {
                InsnList repl = new InsnList();
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLER, FIND_FIELD_NAME, FIND_FIELD_DESC, false));
                repl.add(new FieldInsnNode(Opcodes.PUTSTATIC, HANDLER, "pbrSpriteContentsField", "Ljava/lang/reflect/Field;"));
                clinit.instructions.insertBefore(a1, repl);
                removeRange(clinit.instructions, a1, a5);
                return;
            }
        }
        throw new IllegalStateException("Could not find pbrContents field lookup in <clinit>");
    }

    private static void patchInstantiateCtorCall(MethodNode inst) {
        // Match:
        //   getstatic HANDLER.pbrSpriteContentsConstructor
        //   iconst_5; anewarray java/lang/Object; ... (aload 0..4) ...
        //   invokevirtual java/lang/reflect/Constructor.newInstance([Ljava/lang/Object;)Ljava/lang/Object;
        for (AbstractInsnNode n = inst.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof FieldInsnNode fi)
                || fi.getOpcode() != Opcodes.GETSTATIC
                || !HANDLER.equals(fi.owner)
                || !"pbrSpriteContentsConstructor".equals(fi.name)) {
                continue;
            }
            AbstractInsnNode c5 = nextReal(fi.getNext());
            AbstractInsnNode arr = c5 == null ? null : nextReal(c5.getNext());
            if (c5 == null || c5.getOpcode() != Opcodes.ICONST_5
                || !(arr instanceof TypeInsnNode ti)
                || ti.getOpcode() != Opcodes.ANEWARRAY
                || !"java/lang/Object".equals(ti.desc)) {
                continue;
            }
            AbstractInsnNode cur = arr.getNext();
            MethodInsnNode call = null;
            int steps = 0;
            while (cur != null && steps < 40) {
                if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/reflect/Constructor".equals(mi.owner)
                    && "newInstance".equals(mi.name)
                    && "([Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    call = mi;
                    break;
                }
                cur = cur.getNext();
                steps++;
            }
            if (call != null) {
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLER, NEW_CONTENTS_NAME, NEW_CONTENTS_DESC, false));
                inst.instructions.insertBefore(c5, repl);
                removeRange(inst.instructions, c5, call);
                return;
            }
        }
        throw new IllegalStateException("Could not find 5-arg pbrSpriteContentsConstructor.newInstance call");
    }

    private static void patchInstantiateFieldSet(MethodNode inst) {
        // Match:
        //   getstatic HANDLER.pbrSpriteContentsField
        //   aload ...
        //   aload ...
        //   invokevirtual java/lang/reflect/Field.set(Ljava/lang/Object;Ljava/lang/Object;)V
        for (AbstractInsnNode n = inst.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof FieldInsnNode fi)
                || fi.getOpcode() != Opcodes.GETSTATIC
                || !HANDLER.equals(fi.owner)
                || !"pbrSpriteContentsField".equals(fi.name)) {
                continue;
            }
            AbstractInsnNode cur = fi.getNext();
            int steps = 0;
            while (cur != null && steps < 10) {
                if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/reflect/Field".equals(mi.owner)
                    && "set".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc)) {
                    inst.instructions.set(
                        mi,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLER, SET_FIELD_NAME, SET_FIELD_DESC, false)
                    );
                    return;
                }
                cur = cur.getNext();
                steps++;
            }
        }
        throw new IllegalStateException("Could not find pbrSpriteContentsField.set call");
    }

    private static MethodNode buildFindCtorMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            FIND_CTOR_NAME,
            FIND_CTOR_DESC,
            null,
            new String[] { "java/lang/NoSuchMethodException" }
        );
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/NoSuchMethodException"));

        InsnList il = mn.instructions;
        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        putClassElem(il, 0, "L" + IDENTIFIER + ";");
        putClassElem(il, 1, "L" + FRAME_SIZE + ";");
        putClassElem(il, 2, "L" + NATIVE_IMAGE + ";");
        putClassElem(il, 3, "Ljava/util/Optional;");
        putClassElem(il, 4, "Ljava/util/Optional;");
        putClassElem(il, 5, "L" + PBR_TYPE + ";");
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredConstructor",
            "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
        il.add(tryEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(catchHandler);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { "java/lang/NoSuchMethodException" }));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        putClassElem(il, 0, "L" + IDENTIFIER + ";");
        putClassElem(il, 1, "L" + FRAME_SIZE + ";");
        putClassElem(il, 2, "L" + NATIVE_IMAGE + ";");
        putClassElem(il, 3, "L" + RESOURCE_METADATA + ";");
        putClassElem(il, 4, "L" + PBR_TYPE + ";");
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredConstructor",
            "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static void putClassElem(InsnList il, int index, String typeDesc) {
        il.add(new InsnNode(Opcodes.DUP));
        il.add(iconst(index));
        il.add(new LdcInsnNode(Type.getType(typeDesc)));
        il.add(new InsnNode(Opcodes.AASTORE));
    }

    private static MethodNode buildNewContentsMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            NEW_CONTENTS_NAME,
            NEW_CONTENTS_DESC,
            null,
            new String[] {
                "java/lang/reflect/InvocationTargetException",
                "java/lang/InstantiationException",
                "java/lang/IllegalAccessException"
            }
        );
        LabelNode hasMeta = new LabelNode();
        LabelNode legacy5 = new LabelNode();

        InsnList il = mn.instructions;
        // if (metadata == null) metadata = ResourceMetadata.EMPTY;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasMeta));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RESOURCE_METADATA, "EMPTY", "L" + RESOURCE_METADATA + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(hasMeta);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "getParameterCount", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, legacy5));

        // 6-arg Iris 1.12.5+ (MC 26.4) constructor
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        putVarElem(il, 0, 1);
        putVarElem(il, 1, 2);
        putVarElem(il, 2, 3);
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ANIM_META, "TYPE", "L" + META_TYPE + ";"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, RESOURCE_METADATA, "getSection",
            "(L" + META_TYPE + ";)Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, TEX_META, "TYPE", "L" + META_TYPE + ";"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, RESOURCE_METADATA, "getSection",
            "(L" + META_TYPE + ";)Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.AASTORE));
        putVarElem(il, 5, 5);
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance",
            "([Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // 5-arg legacy fallback
        il.add(legacy5);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        putVarElem(il, 0, 1);
        putVarElem(il, 1, 2);
        putVarElem(il, 2, 3);
        putVarElem(il, 3, 4);
        putVarElem(il, 4, 5);
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance",
            "([Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static void putVarElem(InsnList il, int arrayIndex, int localSlot) {
        il.add(new InsnNode(Opcodes.DUP));
        il.add(iconst(arrayIndex));
        il.add(new VarInsnNode(Opcodes.ALOAD, localSlot));
        il.add(new InsnNode(Opcodes.AASTORE));
    }

    private static AbstractInsnNode iconst(int value) {
        return switch (value) {
            case 0 -> new InsnNode(Opcodes.ICONST_0);
            case 1 -> new InsnNode(Opcodes.ICONST_1);
            case 2 -> new InsnNode(Opcodes.ICONST_2);
            case 3 -> new InsnNode(Opcodes.ICONST_3);
            case 4 -> new InsnNode(Opcodes.ICONST_4);
            case 5 -> new InsnNode(Opcodes.ICONST_5);
            default -> new IntInsnNode(Opcodes.BIPUSH, value);
        };
    }

    private static MethodNode buildFindOptionalFieldMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            FIND_FIELD_NAME,
            FIND_FIELD_DESC,
            null,
            null
        );
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/NoSuchFieldException"));

        InsnList il = mn.instructions;
        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField",
            "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(tryEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(catchHandler);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { "java/lang/NoSuchFieldException" }));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildSetOptionalFieldMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            SET_FIELD_NAME,
            SET_FIELD_DESC,
            null,
            new String[] { "java/lang/IllegalAccessException" }
        );
        LabelNode done = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "set",
            "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode vcn = new ClassNode();
        cr.accept(new CheckClassAdapter(vcn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def find_java_tools() -> tuple[str, str]:
    candidates: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        candidates.append(Path(os.environ["JAVA_HOME"]) / "bin")
    candidates.extend(
        [
            Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
            Path(r"C:\oalgocraft\_build\jdk25\bin"),
        ]
    )
    for bdir in candidates:
        java = bdir / ("java.exe" if os.name == "nt" else "java")
        javac = bdir / ("javac.exe" if os.name == "nt" else "javac")
        if java.is_file() and javac.is_file():
            return str(java), str(javac)
    java_p = shutil.which("java")
    javac_p = shutil.which("javac")
    if java_p and javac_p:
        return java_p, javac_p
    raise RuntimeError("Could not locate JDK java/javac executables")


def find_asm_jars(extra_dirs: list[Path]) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util", "asm-commons")
    search_roots = list(extra_dirs)
    env_asm = os.environ.get("OALGO_ASM_DIR")
    if env_asm:
        search_roots.append(Path(env_asm))
    search_roots.extend(
        [
            Path(r"C:\oalgocraft\v1.0.15\libraries\org\ow2\asm"),
            Path(r"C:\oalgocraft\_release_staging\v1.0.15\libraries\org\ow2\asm"),
            Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        ]
    )
    found: dict[str, Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for art in needed:
            if art in found:
                continue
            matches = sorted(root.rglob(f"{art}-9.*.jar"))
            matches = [
                m
                for m in matches
                if not m.name.endswith(("-sources.jar", "-javadoc.jar"))
            ]
            if matches:
                found[art] = matches[-1]
        if len(found) == len(needed):
            break
    missing = [a for a in needed if a not in found]
    if missing:
        raise RuntimeError(
            f"Missing OW2 ASM 9.x JARs ({', '.join(missing)}); pass --asm-dir <path>"
        )
    return [found[a] for a in needed]


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest(-Manifest)?:", ln, re.IGNORECASE)
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        else:
            non_name = [ln for ln in lines if ln.strip() and not ln.startswith("Name:")]
            if non_name:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


class AsmRunner:
    def __init__(self, extra_asm_dirs: list[Path]) -> None:
        self.java, self.javac = find_java_tools()
        self.asm_jars = find_asm_jars(extra_asm_dirs)
        self.sep = ";" if os.name == "nt" else ":"
        self.asm_cp = self.sep.join(str(p) for p in self.asm_jars)
        self._td = tempfile.TemporaryDirectory(prefix="oalgo_p3r_fusion_iris_")
        self.tdir = Path(self._td.name)
        self.tool_dir = self.tdir / "classes"
        self.tool_dir.mkdir(parents=True, exist_ok=True)

        java_src = self.tdir / "PatchP3rFusionIris264.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        compile_af = self.tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + self.asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [self.javac, f"@{compile_af}", "-d", str(self.tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            self.close()
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        self.run_af = self.tdir / "run_cp.txt"
        self.run_af.write_text(
            '-cp "' + (str(self.tool_dir) + self.sep + self.asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )

    def run(self, mode: str, class_bytes: bytes) -> tuple[int, bytes, str]:
        work_file = self.tdir / f"fusion_{mode}.class"
        work_file.write_bytes(class_bytes)
        rc_r = subprocess.run(
            [self.java, f"@{self.run_af}", "PatchP3rFusionIris264", mode, str(work_file)],
            capture_output=True,
            text=True,
        )
        msg = (rc_r.stdout + rc_r.stderr).strip()
        if mode == "check":
            return rc_r.returncode, class_bytes, msg
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{msg}")
        return 0, work_file.read_bytes(), msg

    def close(self) -> None:
        self._td.cleanup()


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".oalgo_p3r_fusion_iris_tmp_", suffix=".jar", dir=str(jar_path.parent)
    )
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def discover_targets(paths: list[str]) -> list[Path]:
    jar_candidates: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    jar_candidates.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar":
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                jar_candidates.append(p)

    matched: list[Path] = []
    for jar in jar_candidates:
        try:
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            continue
        if FUSION_CLS in names:
            matched.append(jar)
    return matched


def check_jar(runner: AsmRunner, jar: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        marker_ok = FUSION_MARKER in names and zf.read(FUSION_MARKER) == FUSION_MARKER_VAL
        rc, _, msg = runner.run("check", zf.read(FUSION_CLS))
        ok = marker_ok and (rc == 0)
        return ok, f"marker={marker_ok},{msg}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r Fusion + Iris 1.12.5+ (MC 26.4) PBR compatibility patcher"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Fusion/SuperMartijn642 JARs are patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently to Fusion/SuperMartijn642 JARs")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target JAR path(s)")
    args = parser.parse_args(argv)

    matched = discover_targets(args.paths)
    if not matched:
        print(
            f"[p3r-fusion-iris] ERROR: no Fusion/SuperMartijn642 JARs found in {args.paths}",
            file=sys.stderr,
        )
        return 2

    runner = AsmRunner([Path(d) for d in args.asm_dir])
    pending = 0
    try:
        for jar in matched:
            ok, detail = check_jar(runner, jar)
            if args.check:
                status = "OK" if ok else "PENDING"
                print(f"[p3r-fusion-iris] CHECK {status}: {jar.name} ({detail})")
                if not ok:
                    pending += 1
            else:
                if ok:
                    print(f"[p3r-fusion-iris] UP-TO-DATE: {jar.name} ({detail})")
                    continue
                with zipfile.ZipFile(jar, "r") as zf:
                    _, new_bytes, msg = runner.run("apply", zf.read(FUSION_CLS))
                rewrite_jar(jar, {FUSION_CLS: new_bytes, FUSION_MARKER: FUSION_MARKER_VAL})
                post_ok, post_detail = check_jar(runner, jar)
                if not post_ok:
                    print(
                        f"[p3r-fusion-iris] ERROR: post-apply check failed for {jar.name}: {post_detail}",
                        file=sys.stderr,
                    )
                    return 2
                print(f"[p3r-fusion-iris] APPLIED: {jar.name} ({msg} | {post_detail})")
    finally:
        runner.close()

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
