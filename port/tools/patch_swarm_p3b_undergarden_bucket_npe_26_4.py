#!/usr/bin/env python3
"""
p3b + v22 null-safety, cache-leak, and bounds fixes for The_Undergarden-26.4-0.9.9.jar:

1. CloggrumBucketModel.bake (p3b, preserved):
   Replaces `fluid.defaultFluidState().createLegacyBlock().getLightEmission()` with a
   null-safe `oalgo$fluidLightEmission(Fluid)` helper so no-block / virtual fluids
   never crash JEI or item rendering with NPE.

2. CloggrumBucketModel.<init> + update (v22 P0 Creative Tab crash):
   - `<init>`: Replaces `new IdentityHashMap()` with `new HashMap()` for `this.cache`
     so freshly constructed `Identifier` keys from `BUCKET_ENTITY_DATA` hit the cache
     by value equality instead of leaking a newly baked `ItemModel` every frame (and
     supports `null` keys cleanly).
   - `update`: Removes the bogus `if (contentId == null)` skip before baking so an
     empty `undergarden:cloggrum_bucket` falls through to `bake(Fluids.EMPTY, null, false)`
     and caches the empty-bucket model under `null`, and adds a defensive
     `if (bakedModel == null) return;` guard immediately before `bakedModel.update(...)`.

3. PullingSlingshotModel.<init> + update (v22 bonus crash + leak fix):
   - `<init>`: Replaces `new IdentityHashMap()` with `new HashMap()` for `this.cache`
     so newly constructed `Material` records hit the cache instead of leaking per frame.
   - `update`: Fixes the off-by-one bounds check `chargeTextures.size() < index`
     (`if_icmplt`) -> `chargeTextures.size() <= index` (`if_icmple`) so
     `chargeTextures.get(index)` cannot throw `IndexOutOfBoundsException`.

All transforms use ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit
FrameNodes only (idempotent, deterministic, BasicVerifier-checked).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "The_Undergarden-26.4-0.9.9.jar"

DEFAULT_ASM_DIRS = [
    r"C:\oalgocraft\_build\gradle-9.4.1\lib",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchUgBucketNpe {
    static final String BUCKET_ENTRY = "quek/undergarden/client/model/item/CloggrumBucketModel.class";
    static final String BUCKET_OWNER = "quek/undergarden/client/model/item/CloggrumBucketModel";
    static final String SLINGSHOT_ENTRY = "quek/undergarden/client/model/item/PullingSlingshotModel.class";
    static final String SLINGSHOT_OWNER = "quek/undergarden/client/model/item/PullingSlingshotModel";
    static final String SLINGSHOT_UNBAKED = "quek/undergarden/client/model/item/PullingSlingshotModel$Unbaked";

    static final String BAKE_NAME = "bake";
    static final String BAKE_DESC =
            "(Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/resources/Identifier;Z)"
            + "Lnet/minecraft/client/renderer/item/ItemModel;";
    static final String UPDATE_NAME = "update";
    static final String UPDATE_DESC =
            "(Lnet/minecraft/client/renderer/item/ItemStackRenderState;"
            + "Lnet/minecraft/world/item/ItemStack;"
            + "Lnet/minecraft/client/renderer/item/ItemModelResolver;"
            + "Lnet/minecraft/world/item/ItemDisplayContext;"
            + "Lnet/minecraft/client/multiplayer/ClientLevel;"
            + "Lnet/minecraft/world/entity/ItemOwner;I)V";
    static final String HELPER_NAME = "oalgo$fluidLightEmission";
    static final String HELPER_DESC = "(Lnet/minecraft/world/level/material/Fluid;)I";

    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String ITEM_MODEL = "net/minecraft/client/renderer/item/ItemModel";
    static final String IDENTITY_HASH_MAP = "java/util/IdentityHashMap";
    static final String HASH_MAP = "java/util/HashMap";

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static MethodNode findInit(ClassNode cn) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("<init>")) {
                if (found != null) return null;
                found = m;
            }
        }
        return found;
    }

    // --- 1. CloggrumBucketModel.bake (p3b) ---

    static boolean isBakeLightSeq(AbstractInsnNode n) {
        if (!(n instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 1) return false;
        AbstractInsnNode n1 = nextReal(v);
        if (!(n1 instanceof MethodInsnNode m1) || m1.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !m1.owner.equals(FLUID) || !m1.name.equals("defaultFluidState")
                || !m1.desc.equals("()L" + FLUID_STATE + ";")) return false;
        AbstractInsnNode n2 = nextReal(m1);
        if (!(n2 instanceof MethodInsnNode m2) || m2.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !m2.owner.equals(FLUID_STATE) || !m2.name.equals("createLegacyBlock")
                || !m2.desc.equals("()L" + BLOCK_STATE + ";")) return false;
        AbstractInsnNode n3 = nextReal(m2);
        return (n3 instanceof MethodInsnNode m3) && m3.getOpcode() == Opcodes.INVOKEVIRTUAL
                && m3.owner.equals(BLOCK_STATE) && m3.name.equals("getLightEmission")
                && m3.desc.equals("()I");
    }

    static boolean hasHelper(ClassNode cn) {
        return findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
    }

    static boolean hasPatchedBakeCall(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(BUCKET_OWNER) && mi.name.equals(HELPER_NAME)
                    && mi.desc.equals(HELPER_DESC)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode buildHelper() {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lZero = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/NullPointerException"));

        InsnList ins = h.instructions;
        ins.add(lStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FLUID_STATE + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "createLegacyBlock", "()L" + BLOCK_STATE + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getLightEmission", "()I", false));
        ins.add(lEnd);
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lZero);
        ins.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{BLOCK_STATE}, 0, null));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{FLUID}, 1, new Object[]{"java/lang/NullPointerException"}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        h.maxStack = 2;
        h.maxLocals = 2;
        return h;
    }

    // --- 2. <init> IdentityHashMap -> HashMap helper (shared by both models) ---

    static TypeInsnNode findCacheNew(MethodNode init, String owner, String mapClass) {
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(mapClass)) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals(mapClass) && mi.name.equals("<init>") && mi.desc.equals("()V")
                        && n3 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && fi.owner.equals(owner) && fi.name.equals("cache") && fi.desc.equals("Ljava/util/Map;")) {
                    return ti;
                }
            }
        }
        return null;
    }

    static boolean patchCacheToHashMap(MethodNode init, String owner) {
        TypeInsnNode idNew = findCacheNew(init, owner, IDENTITY_HASH_MAP);
        if (idNew == null) {
            if (findCacheNew(init, owner, HASH_MAP) != null) return false;
            System.err.println("ERROR: expected cache map init in " + owner + ".<init>");
            System.exit(2);
        }
        AbstractInsnNode dup = nextReal(idNew);
        MethodInsnNode ctor = (MethodInsnNode) nextReal(dup);
        idNew.desc = HASH_MAP;
        ctor.owner = HASH_MAP;
        return true;
    }

    // --- 3. CloggrumBucketModel.update empty-bucket skip removal + null guard ---

    static VarInsnNode findNullContentSkipStart(MethodNode update) {
        // Pattern: aload 11; ifnonnull L_end; aload 9; ifnull L_end; aload 10; ifnonnull L_fluid
        for (AbstractInsnNode n = update.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v11 && v11.getOpcode() == Opcodes.ALOAD && v11.var == 11) {
                AbstractInsnNode j1 = nextReal(v11);
                AbstractInsnNode v9 = nextReal(j1);
                AbstractInsnNode j2 = nextReal(v9);
                AbstractInsnNode v10 = nextReal(j2);
                AbstractInsnNode j3 = nextReal(v10);
                if (j1 instanceof JumpInsnNode jn1 && jn1.getOpcode() == Opcodes.IFNONNULL
                        && v9 instanceof VarInsnNode vn9 && vn9.getOpcode() == Opcodes.ALOAD && vn9.var == 9
                        && j2 instanceof JumpInsnNode jn2 && jn2.getOpcode() == Opcodes.IFNULL
                        && jn1.label == jn2.label
                        && v10 instanceof VarInsnNode vn10 && vn10.getOpcode() == Opcodes.ALOAD && vn10.var == 10
                        && j3 instanceof JumpInsnNode jn3 && jn3.getOpcode() == Opcodes.IFNONNULL) {
                    return vn9;
                }
            }
        }
        return null;
    }

    static boolean hasPatchedBucketCheck(MethodNode update) {
        // Patched pattern: aload 11; ifnonnull L_end; aload 10; ifnonnull L_fluid
        for (AbstractInsnNode n = update.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v11 && v11.getOpcode() == Opcodes.ALOAD && v11.var == 11) {
                AbstractInsnNode j1 = nextReal(v11);
                AbstractInsnNode v10 = nextReal(j1);
                AbstractInsnNode j3 = nextReal(v10);
                if (j1 instanceof JumpInsnNode jn1 && jn1.getOpcode() == Opcodes.IFNONNULL
                        && v10 instanceof VarInsnNode vn10 && vn10.getOpcode() == Opcodes.ALOAD && vn10.var == 10
                        && j3 instanceof JumpInsnNode jn3 && jn3.getOpcode() == Opcodes.IFNONNULL) {
                    return true;
                }
            }
        }
        return false;
    }

    static VarInsnNode findBucketModelUpdateReceiver(MethodNode update) {
        MethodInsnNode call = null;
        for (AbstractInsnNode n = update.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals(ITEM_MODEL) && mi.name.equals(UPDATE_NAME) && mi.desc.equals(UPDATE_DESC)) {
                if (call != null) return null;
                call = mi;
            }
        }
        if (call == null) return null;
        // Walk back 8 args: iload 7, aload 6, aload 5, aload 4, aload 3, aload 2, aload 1, aload 11
        AbstractInsnNode cur = call;
        int[] expectedOps = {
            Opcodes.ILOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD,
            Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD
        };
        int[] expectedVars = {7, 6, 5, 4, 3, 2, 1, 11};
        for (int i = 0; i < 8; i++) {
            cur = prevReal(cur);
            if (!(cur instanceof VarInsnNode vi) || vi.getOpcode() != expectedOps[i] || vi.var != expectedVars[i]) {
                return null;
            }
        }
        return (VarInsnNode) cur;
    }

    static boolean hasBucketNullGuard(VarInsnNode receiverAload11) {
        // Expect immediately preceding real insns: aload 11; ifnonnull L_render; return; [L_render]
        AbstractInsnNode ret = prevReal(receiverAload11);
        if (ret == null || ret.getOpcode() != Opcodes.RETURN) return false;
        AbstractInsnNode j = prevReal(ret);
        if (!(j instanceof JumpInsnNode jn) || jn.getOpcode() != Opcodes.IFNONNULL) return false;
        AbstractInsnNode v = prevReal(jn);
        if (!(v instanceof VarInsnNode vn) || vn.getOpcode() != Opcodes.ALOAD || vn.var != 11) return false;
        // Verify jn.label lies between ret and receiverAload11
        for (AbstractInsnNode cur = ret.getNext(); cur != null && cur != receiverAload11; cur = cur.getNext()) {
            if (cur == jn.label) return true;
        }
        return false;
    }

    // --- 4. PullingSlingshotModel.update bounds check (if_icmplt -> if_icmple) ---

    static JumpInsnNode findSlingshotBoundsJump(MethodNode update) {
        JumpInsnNode found = null;
        for (AbstractInsnNode n = update.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mSize && mSize.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mSize.owner.equals("java/util/List") && mSize.name.equals("size") && mSize.desc.equals("()I")) {
                AbstractInsnNode n1 = nextReal(mSize);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && n2 instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD
                        && f.owner.equals(SLINGSHOT_OWNER) && f.name.equals("unbakedModel")
                        && n3 instanceof MethodInsnNode mIdx && mIdx.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mIdx.owner.equals(SLINGSHOT_UNBAKED) && mIdx.name.equals("index") && mIdx.desc.equals("()I")
                        && n4 instanceof JumpInsnNode jn
                        && (jn.getOpcode() == Opcodes.IF_ICMPLT || jn.getOpcode() == Opcodes.IF_ICMPLE)) {
                    if (found != null) return null;
                    found = jn;
                }
            }
        }
        return found;
    }

    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int r;
        while ((r = in.read(buf)) >= 0) out.write(buf, 0, r);
        return out.toByteArray();
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        ClassNode verifyCn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(verifyCn), 0);
        for (MethodNode vm : verifyCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(verifyCn.name, vm);
        }
        return bytes;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        boolean checkOnly = mode.equals("check");

        byte[] bucketOrig = null;
        byte[] slingOrig = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry eb = zf.getEntry(BUCKET_ENTRY);
            ZipEntry es = zf.getEntry(SLINGSHOT_ENTRY);
            if (eb == null || es == null) {
                System.err.println("ERROR: missing target Undergarden model class(es) in " + jarPath);
                System.exit(2);
            }
            try (InputStream is = zf.getInputStream(eb)) {
                bucketOrig = readAll(is);
            }
            try (InputStream is = zf.getInputStream(es)) {
                slingOrig = readAll(is);
            }
        }

        ClassNode bucketCn = new ClassNode();
        new ClassReader(bucketOrig).accept(bucketCn, 0);
        ClassNode slingCn = new ClassNode();
        new ClassReader(slingOrig).accept(slingCn, 0);

        MethodNode bucketInit = findInit(bucketCn);
        MethodNode bucketBake = findMethod(bucketCn, BAKE_NAME, BAKE_DESC);
        MethodNode bucketUpdate = findMethod(bucketCn, UPDATE_NAME, UPDATE_DESC);
        MethodNode slingInit = findInit(slingCn);
        MethodNode slingUpdate = findMethod(slingCn, UPDATE_NAME, UPDATE_DESC);

        if (bucketInit == null || bucketBake == null || bucketUpdate == null
                || slingInit == null || slingUpdate == null) {
            System.err.println("ERROR: required method(s) not found in Undergarden model classes");
            System.exit(2);
        }

        // Inspect state of all 5 checks
        boolean bakeDone = hasHelper(bucketCn) && hasPatchedBakeCall(bucketBake);
        boolean bucketHashMapDone = findCacheNew(bucketInit, BUCKET_OWNER, HASH_MAP) != null
                && findCacheNew(bucketInit, BUCKET_OWNER, IDENTITY_HASH_MAP) == null;
        VarInsnNode skipStart = findNullContentSkipStart(bucketUpdate);
        boolean skipRemovedDone = (skipStart == null) && hasPatchedBucketCheck(bucketUpdate);
        VarInsnNode bucketReceiver = findBucketModelUpdateReceiver(bucketUpdate);
        if (bucketReceiver == null) {
            System.err.println("ERROR: CloggrumBucketModel.update ItemModel.update call shape unexpected");
            System.exit(2);
        }
        boolean bucketNullGuardDone = hasBucketNullGuard(bucketReceiver);

        boolean slingHashMapDone = findCacheNew(slingInit, SLINGSHOT_OWNER, HASH_MAP) != null
                && findCacheNew(slingInit, SLINGSHOT_OWNER, IDENTITY_HASH_MAP) == null;
        JumpInsnNode slingJump = findSlingshotBoundsJump(slingUpdate);
        if (slingJump == null) {
            System.err.println("ERROR: PullingSlingshotModel.update bounds check not found");
            System.exit(2);
        }
        boolean slingBoundsDone = slingJump.getOpcode() == Opcodes.IF_ICMPLE;

        // Sanity: validate unpatched shapes exist when not yet patched
        if (!bucketHashMapDone && findCacheNew(bucketInit, BUCKET_OWNER, IDENTITY_HASH_MAP) == null) {
            System.err.println("ERROR: unexpected CloggrumBucketModel.<init> cache initializer");
            System.exit(2);
        }
        if (!skipRemovedDone && skipStart == null) {
            System.err.println("ERROR: unexpected CloggrumBucketModel.update contentId branch shape");
            System.exit(2);
        }
        if (!slingHashMapDone && findCacheNew(slingInit, SLINGSHOT_OWNER, IDENTITY_HASH_MAP) == null) {
            System.err.println("ERROR: unexpected PullingSlingshotModel.<init> cache initializer");
            System.exit(2);
        }

        boolean allDone = bakeDone && bucketHashMapDone && skipRemovedDone
                && bucketNullGuardDone && slingHashMapDone && slingBoundsDone;

        if (checkOnly) {
            if (allDone) {
                System.out.println("CHECK OK: " + jarPath.getFileName()
                        + " (bake=ok bucketHashMap=ok emptyBucketBake=ok bucketNullGuard=ok"
                        + " slingHashMap=ok slingBounds=ok, 0 problem(s)).");
                System.exit(0);
            } else {
                System.out.println("CHECK FAILED: " + jarPath.getFileName()
                        + " (bake=" + bakeDone
                        + " bucketHashMap=" + bucketHashMapDone
                        + " emptyBucketBake=" + skipRemovedDone
                        + " bucketNullGuard=" + bucketNullGuardDone
                        + " slingHashMap=" + slingHashMapDone
                        + " slingBounds=" + slingBoundsDone + ").");
                System.exit(1);
            }
        }

        if (allDone) {
            System.out.println("ALREADY_PATCHED: " + jarPath.getFileName() + " (0 changes).");
            System.exit(0);
        }

        boolean bucketChanged = false;
        boolean slingChanged = false;

        // Apply 1: CloggrumBucketModel.bake
        if (!bakeDone) {
            int replaced = 0;
            for (AbstractInsnNode n = bucketBake.instructions.getFirst(); n != null; ) {
                if (isBakeLightSeq(n)) {
                    AbstractInsnNode m1 = nextReal(n);
                    AbstractInsnNode m2 = nextReal(m1);
                    AbstractInsnNode m3 = nextReal(m2);
                    AbstractInsnNode after = m3.getNext();
                    bucketBake.instructions.remove(m1);
                    bucketBake.instructions.remove(m2);
                    bucketBake.instructions.remove(m3);
                    bucketBake.instructions.insert(n, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, BUCKET_OWNER, HELPER_NAME, HELPER_DESC, false));
                    replaced++;
                    n = after;
                } else {
                    n = n.getNext();
                }
            }
            if (replaced != 1) {
                System.err.println("ERROR: expected 1 createLegacyBlock().getLightEmission() site in bake, found " + replaced);
                System.exit(2);
            }
            if (!hasHelper(bucketCn)) {
                bucketCn.methods.add(buildHelper());
            }
            bucketChanged = true;
        }

        // Apply 2: CloggrumBucketModel.<init> IdentityHashMap -> HashMap
        if (!bucketHashMapDone) {
            if (patchCacheToHashMap(bucketInit, BUCKET_OWNER)) {
                bucketChanged = true;
            }
        }

        // Apply 3a: CloggrumBucketModel.update remove bogus `if (contentId == null)` skip
        if (!skipRemovedDone) {
            AbstractInsnNode jNull = nextReal(skipStart);
            bucketUpdate.instructions.remove(skipStart);
            bucketUpdate.instructions.remove(jNull);
            bucketChanged = true;
        }

        // Apply 3b: CloggrumBucketModel.update add defensive `if (bakedModel == null) return;`
        if (!bucketNullGuardDone) {
            LabelNode lRender = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 11));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lRender));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lRender);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            bucketUpdate.instructions.insertBefore(bucketReceiver, guard);
            bucketChanged = true;
        }

        // Apply 4: PullingSlingshotModel.<init> IdentityHashMap -> HashMap
        if (!slingHashMapDone) {
            if (patchCacheToHashMap(slingInit, SLINGSHOT_OWNER)) {
                slingChanged = true;
            }
        }

        // Apply 5: PullingSlingshotModel.update IF_ICMPLT -> IF_ICMPLE
        if (!slingBoundsDone) {
            slingJump.setOpcode(Opcodes.IF_ICMPLE);
            slingChanged = true;
        }

        byte[] bucketPatched = bucketChanged ? emitAndVerify(bucketCn) : bucketOrig;
        byte[] slingPatched = slingChanged ? emitAndVerify(slingCn) : slingOrig;

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    byte[] payload;
                    if (ze.getName().equals(BUCKET_ENTRY)) {
                        payload = bucketPatched;
                    } else if (ze.getName().equals(SLINGSHOT_ENTRY)) {
                        payload = slingPatched;
                    } else {
                        try (InputStream is = zin.getInputStream(ze)) {
                            payload = readAll(is);
                        }
                    }
                    ZipEntry outE = new ZipEntry(ze.getName());
                    outE.setTime(ze.getTime());
                    if (ze.isDirectory() || ze.getName().toLowerCase().endsWith(".jar") || ze.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
        System.out.println("PATCHED: " + jarPath.getFileName()
                + " (CloggrumBucketModel " + bucketOrig.length + " -> " + bucketPatched.length + " B"
                + ", PullingSlingshotModel " + slingOrig.length + " -> " + slingPatched.length + " B).");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Fix CloggrumBucketModel (bake NPE, empty-bucket NPE, cache leak) & PullingSlingshotModel (cache leak, bounds)."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Undergarden jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Undergarden jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2
    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="p3b_ug_bucket_") as td:
        src = Path(td) / "PatchUgBucketNpe.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchUgBucketNpe", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
