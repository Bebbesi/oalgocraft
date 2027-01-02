#!/usr/bin/env python3
"""Wave 7 Lithium server allocation & tick hot-path patcher (MC 26.4 / NeoForge 26.4 / Java 25).

Target JAR: lithium-neoforge-0.27.0+mc26.4.jar (3 classes)

Fixes verified live Spark + JFR server baseline hotspots (w01_spark_server.md S1, S7, S8):

1. `net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/RebindableTickingBlockEntityWrapperMixin`
   - S1 (`11,584.1 MiB` = `11.31 GiB` / 168s = `69.0 MiB/s`, `91.80%` of Server thread allocs):
     Replaces `@Inject(method="tick", at=@At("HEAD"), cancellable=true) cancelWhenSleeping(CallbackInfo)`
     with MixinExtras v2 `@WrapWithCondition(method="tick", at=@At(value="INVOKE",
     target="Lnet/minecraft/world/level/block/entity/TickingBlockEntity;tick()V"))`
     `shouldTickWhenAwake(TickingBlockEntity)Z` returning `!this.isSleeping`.
     Eliminates 100% of per-tick `CallbackInfo` allocation (zero `CallbackInfo`, zero `Operation`,
     zero `Object[]`, 100% composable with other mods).
   - S8 (`624 ms` SELF = `2.16%` of active Server thread):
     Adds `@Shadow private TickingBlockEntity ticker;`, `@Unique private BlockPos oalgo$cachedPos;`,
     invalidates `this.oalgo$cachedPos = null` in existing `wakeUp` (`@Inject(method="rebind", at=@At("HEAD"))`),
     and adds `@Overwrite public BlockPos getPos()` returning cached `BlockPos` on hit (eliminating
     per-tick polymorphic `invokeinterface` + 2-hop `wrapper -> BoundTickingBlockEntity -> BlockEntity -> worldPosition`
     pointer chase; verified zero other mods implement `TickingBlockEntity` or mix into
     `RebindableTickingBlockEntityWrapper`).

2. `net/caffeinemc/mods/lithium/mixin/alloc/nbt/CompoundTagMixin$Type`
   - S7 (`6,137 MiB` `Object[]` = `8.42%` of all server game allocs):
     Changes `createEmptyObject2ObjectOpenHashMap` in `CompoundTag$1.loadCompound` from
     `new Object2ObjectOpenHashMap<>()` (`expected=16 -> n=32`, 2x `Object[33]` = `288 B` compact / `304 B` std)
     to `new Object2ObjectOpenHashMap<>(2)` (`expected=2 -> n=4, maxFill=3`, 2x `Object[5]` = `64 B`).
     Empirical histogram over 306,957 real MC/Worldgen/Yungs structure template `CompoundTag`s shows
     98.73% have <= 3 keys -> `-77.1%` `Object[]` allocation and `-77.6%` retained heap (1.58% rehash).

3. `net/caffeinemc/mods/lithium/mixin/alloc/nbt/CompoundTagMixin`
   - S7 + client `steady130` #1 (`SerializableChunkData.write()` `20.61%`):
     * Changes `createEmptyObject2ObjectOpenHashMap` (`<init>()V`) from `new Object2ObjectOpenHashMap<>()`
       to `new Object2ObjectOpenHashMap<>(2)`.
     * Changes `@Overwrite copy()` to pre-size `new Object2ObjectOpenHashMap<>(this.tags.size())` and
       skip `this.tags.forEach(...)` when `size == 0` (eliminating over-allocation on small tags,
       rehashing on >24-key tags, and lambda allocation on empty copies).

Safety invariants:
  - Uses `ClassReader.EXPAND_FRAMES` + `ClassWriter(ClassWriter.COMPUTE_MAXS)` + explicit `F_NEW`
    `FrameNode`s (never `COMPUTE_FRAMES`).
  - Enforces MIXIN RULE: all Mixin member annotations (`@Inject`, `@Shadow`, `@Unique`, `@Overwrite`,
    `@WrapWithCondition`, `@ModifyArg`, `@ModifyVariable`, `@Redirect`, `@At`, `@Final`, `@Mutable`)
    MUST reside in `RuntimeVisibleAnnotations` (never `invisibleAnnotations`).
  - Verifies `CheckClassAdapter`, `BasicVerifier`, major version <= 69, zero duplicate `(name, desc)`
    members, signature stripping, `ZIP_STORED` preservation, atomic write, and `testzip() is None`.
  - Zero overlap with existing Lithium patchers (`patch_swarm_v23_perf_lithium_blockinfo_26_4.py`,
    `patch_swarm_v25_slice23_26_4.py`, `patch_logfix_a_lithium_random_26_4.py`, `patch_s50_jar_21_26_4.py`).

Usage:
  python port/tools/patch_lithium_cbinfo_26_4.py --check --jar <lithium.jar>
  python port/tools/patch_lithium_cbinfo_26_4.py --apply --jar <lithium.jar>
  python port/tools/patch_lithium_cbinfo_26_4.py --check --mods <mods_dir>
  python port/tools/patch_lithium_cbinfo_26_4.py --apply --mods <mods_dir>
  python port/tools/patch_lithium_cbinfo_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_lithium_cbinfo_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_lithium_cbinfo_26_4.py --self-test --jar <lithium.jar>

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error / precondition mismatch / verification failure
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "lithium-neoforge-0.27.0+mc26.4.jar"

REBINDABLE_CLASS = (
    "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/"
    "RebindableTickingBlockEntityWrapperMixin.class"
)
COMPOUND_CLASS = "net/caffeinemc/mods/lithium/mixin/alloc/nbt/CompoundTagMixin.class"
COMPOUND_TYPE_CLASS = "net/caffeinemc/mods/lithium/mixin/alloc/nbt/CompoundTagMixin$Type.class"

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchLithiumCbInfo implements Opcodes {
    static final String REBIND_OWNER =
        "net/caffeinemc/mods/lithium/mixin/world/block_entity_ticking/sleeping/RebindableTickingBlockEntityWrapperMixin";
    static final String COMPOUND_OWNER =
        "net/caffeinemc/mods/lithium/mixin/alloc/nbt/CompoundTagMixin";
    static final String COMPOUND_TYPE_OWNER =
        "net/caffeinemc/mods/lithium/mixin/alloc/nbt/CompoundTagMixin$Type";

    static final String TICKING_BE = "net/minecraft/world/level/block/entity/TickingBlockEntity";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String CB_INFO = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    static final String O2O_MAP = "it/unimi/dsi/fastutil/objects/Object2ObjectOpenHashMap";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String JAVA_MAP = "java/util/Map";

    static final String ANN_INJECT = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    static final String ANN_AT = "Lorg/spongepowered/asm/mixin/injection/At;";
    static final String ANN_SHADOW = "Lorg/spongepowered/asm/mixin/Shadow;";
    static final String ANN_UNIQUE = "Lorg/spongepowered/asm/mixin/Unique;";
    static final String ANN_OVERWRITE = "Lorg/spongepowered/asm/mixin/Overwrite;";
    static final String ANN_WRAP_COND = "Lcom/llamalad7/mixinextras/injector/v2/WrapWithCondition;";

    static final Set<String> MUST_BE_VISIBLE = Set.of(
        ANN_INJECT,
        ANN_AT,
        ANN_SHADOW,
        ANN_UNIQUE,
        ANN_OVERWRITE,
        ANN_WRAP_COND,
        "Lorg/spongepowered/asm/mixin/Final;",
        "Lorg/spongepowered/asm/mixin/Mutable;",
        "Lorg/spongepowered/asm/mixin/injection/Redirect;",
        "Lorg/spongepowered/asm/mixin/injection/ModifyArg;",
        "Lorg/spongepowered/asm/mixin/injection/ModifyVariable;",
        "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;",
        "Lcom/llamalad7/mixinextras/injector/wrapmethod/WrapMethod;"
    );

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && (desc == null || desc.equals(f.desc))) {
                return f;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        return null;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + name + desc);
        }
        return m;
    }

    private static boolean hasVisibleAnn(List<AnnotationNode> anns, String desc) {
        if (anns == null) return false;
        for (AnnotationNode an : anns) {
            if (desc.equals(an.desc)) return true;
        }
        return false;
    }

    private static void verifyMixinAnnotationsVisible(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (fn.invisibleAnnotations != null) {
                for (AnnotationNode an : fn.invisibleAnnotations) {
                    if (MUST_BE_VISIBLE.contains(an.desc)) {
                        throw new IllegalStateException(
                            "MIXIN_RULE_VIOLATION: invisible annotation " + an.desc + " on field " + cn.name + "." + fn.name);
                    }
                }
            }
        }
        for (MethodNode mn : cn.methods) {
            if (mn.invisibleAnnotations != null) {
                for (AnnotationNode an : mn.invisibleAnnotations) {
                    if (MUST_BE_VISIBLE.contains(an.desc)) {
                        throw new IllegalStateException(
                            "MIXIN_RULE_VIOLATION: invisible annotation " + an.desc + " on method " + cn.name + "." + mn.name);
                    }
                }
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        Set<String> fseen = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fseen.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc + " in " + cn.name);
            }
        }
        Set<String> mseen = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mseen.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + m.name + m.desc + " in " + cn.name);
            }
        }
        verifyMixinAnnotationsVisible(cn);

        // HARD INVARIANT: COMPUTE_MAXS ONLY with explicit F_NEW frames (never COMPUTE_FRAMES).
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(cn.name, out);
        return out;
    }

    private static void verifyBytes(String label, byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException(label + " major version " + major + " > 69");
        }
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode chk = new ClassNode(ASM9);
        cr.accept(chk, ClassReader.EXPAND_FRAMES);
        verifyMixinAnnotationsVisible(chk);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : chk.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            analyzer.analyze(chk.name, m);
        }
    }

    // =========================================================================
    // 1. RebindableTickingBlockEntityWrapperMixin (S1 CallbackInfo + S8 getPos)
    // =========================================================================
    private static boolean isRebindablePatched(ClassNode cn) {
        FieldNode fTicker = findField(cn, "ticker", "L" + TICKING_BE + ";");
        FieldNode fCached = findField(cn, "oalgo$cachedPos", "L" + BLOCK_POS + ";");
        MethodNode mOld = findMethod(cn, "cancelWhenSleeping", "(L" + CB_INFO + ";)V");
        MethodNode mNew = findMethod(cn, "shouldTickWhenAwake", "(L" + TICKING_BE + ";)Z");
        MethodNode mGetPos = findMethod(cn, "getPos", "()L" + BLOCK_POS + ";");
        MethodNode mWake = findMethod(cn, "wakeUp", "(L" + TICKING_BE + ";L" + CB_INFO + ";)V");
        if (fTicker == null || !hasVisibleAnn(fTicker.visibleAnnotations, ANN_SHADOW)) return false;
        if (fCached == null || !hasVisibleAnn(fCached.visibleAnnotations, ANN_UNIQUE)) return false;
        if (mOld != null || mNew == null || !hasVisibleAnn(mNew.visibleAnnotations, ANN_WRAP_COND)) return false;
        if (mGetPos == null || !hasVisibleAnn(mGetPos.visibleAnnotations, ANN_OVERWRITE)) return false;
        if (mWake == null) return false;
        boolean wakeClearsCache = false;
        for (AbstractInsnNode n = mWake.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == PUTFIELD
                && REBIND_OWNER.equals(fi.owner)
                && "oalgo$cachedPos".equals(fi.name)) {
                wakeClearsCache = true;
                break;
            }
        }
        return wakeClearsCache;
    }

    private static byte[] patchRebindable(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        if (!REBIND_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (isRebindablePatched(cn)) {
            verifyBytes(cn.name, raw);
            return null;
        }
        // Strict precondition checks before patching
        if (findField(cn, "isSleeping", "Z") == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing field isSleeping:Z");
        }
        MethodNode mCancel = findMethod(cn, "cancelWhenSleeping", "(L" + CB_INFO + ";)V");
        if (mCancel == null || !hasVisibleAnn(mCancel.visibleAnnotations, ANN_INJECT)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing @Inject cancelWhenSleeping(CallbackInfo)");
        }
        MethodNode mWake = reqMethod(cn, "wakeUp", "(L" + TICKING_BE + ";L" + CB_INFO + ";)V");
        if (!hasVisibleAnn(mWake.visibleAnnotations, ANN_INJECT)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: wakeUp missing @Inject");
        }
        if (findField(cn, "ticker", null) != null
            || findField(cn, "oalgo$cachedPos", null) != null
            || findMethod(cn, "getPos", "()L" + BLOCK_POS + ";") != null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: partial state on RebindableTickingBlockEntityWrapperMixin");
        }
        if (checkOnly) {
            return new byte[0];
        }

        // 1a. Add @Shadow private TickingBlockEntity ticker;
        FieldNode fTicker = new FieldNode(ACC_PRIVATE, "ticker", "L" + TICKING_BE + ";", null, null);
        fTicker.visibleAnnotations = new ArrayList<>();
        fTicker.visibleAnnotations.add(new AnnotationNode(ANN_SHADOW));
        cn.fields.add(fTicker);

        // 1b. Add @Unique private BlockPos oalgo$cachedPos;
        FieldNode fCached = new FieldNode(ACC_PRIVATE, "oalgo$cachedPos", "L" + BLOCK_POS + ";", null, null);
        fCached.visibleAnnotations = new ArrayList<>();
        fCached.visibleAnnotations.add(new AnnotationNode(ANN_UNIQUE));
        cn.fields.add(fCached);

        // 1c. Replace cancellable @Inject cancelWhenSleeping(CallbackInfo) with zero-alloc
        //     @WrapWithCondition private boolean shouldTickWhenAwake(TickingBlockEntity)
        int cancelIdx = cn.methods.indexOf(mCancel);
        MethodNode mShouldTick = new MethodNode(
            ACC_PRIVATE,
            "shouldTickWhenAwake",
            "(L" + TICKING_BE + ";)Z",
            null,
            null
        );
        AnnotationNode wrapCond = new AnnotationNode(ANN_WRAP_COND);
        AnnotationNode atInvoke = new AnnotationNode(ANN_AT);
        atInvoke.values = Arrays.asList(
            "value", "INVOKE",
            "target", "L" + TICKING_BE + ";tick()V"
        );
        wrapCond.values = Arrays.asList(
            "method", Collections.singletonList("tick"),
            "at", Collections.singletonList(atInvoke)
        );
        mShouldTick.visibleAnnotations = new ArrayList<>();
        mShouldTick.visibleAnnotations.add(wrapCond);

        LabelNode lSleeping = new LabelNode();
        mShouldTick.instructions.add(new VarInsnNode(ALOAD, 0));
        mShouldTick.instructions.add(new FieldInsnNode(GETFIELD, REBIND_OWNER, "isSleeping", "Z"));
        mShouldTick.instructions.add(new JumpInsnNode(IFNE, lSleeping));
        mShouldTick.instructions.add(new InsnNode(ICONST_1));
        mShouldTick.instructions.add(new InsnNode(IRETURN));
        mShouldTick.instructions.add(lSleeping);
        mShouldTick.instructions.add(new FrameNode(
            F_NEW,
            2, new Object[]{REBIND_OWNER, TICKING_BE},
            0, new Object[]{}
        ));
        mShouldTick.instructions.add(new InsnNode(ICONST_0));
        mShouldTick.instructions.add(new InsnNode(IRETURN));
        cn.methods.set(cancelIdx, mShouldTick);

        // 1d. Update wakeUp (@Inject on rebind HEAD) to clear oalgo$cachedPos = null
        LabelNode lWakeDone = new LabelNode();
        mWake.instructions.clear();
        mWake.tryCatchBlocks.clear();
        mWake.localVariables = null;
        mWake.instructions.add(new VarInsnNode(ALOAD, 0));
        mWake.instructions.add(new InsnNode(ACONST_NULL));
        mWake.instructions.add(new FieldInsnNode(PUTFIELD, REBIND_OWNER, "oalgo$cachedPos", "L" + BLOCK_POS + ";"));
        mWake.instructions.add(new VarInsnNode(ALOAD, 0));
        mWake.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, REBIND_OWNER, "lithium$isSleeping", "()Z", false));
        mWake.instructions.add(new JumpInsnNode(IFEQ, lWakeDone));
        mWake.instructions.add(new VarInsnNode(ALOAD, 0));
        mWake.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, REBIND_OWNER, "lithium$stopSleeping", "()V", false));
        mWake.instructions.add(lWakeDone);
        mWake.instructions.add(new FrameNode(
            F_NEW,
            3, new Object[]{REBIND_OWNER, TICKING_BE, CB_INFO},
            0, new Object[]{}
        ));
        mWake.instructions.add(new InsnNode(RETURN));

        // 1e. Add @Overwrite public BlockPos getPos() with lazy single-field cache
        MethodNode mGetPos = new MethodNode(
            ACC_PUBLIC,
            "getPos",
            "()L" + BLOCK_POS + ";",
            null,
            null
        );
        mGetPos.visibleAnnotations = new ArrayList<>();
        mGetPos.visibleAnnotations.add(new AnnotationNode(ANN_OVERWRITE));
        LabelNode lPosRet = new LabelNode();
        mGetPos.instructions.add(new VarInsnNode(ALOAD, 0));
        mGetPos.instructions.add(new FieldInsnNode(GETFIELD, REBIND_OWNER, "oalgo$cachedPos", "L" + BLOCK_POS + ";"));
        mGetPos.instructions.add(new VarInsnNode(ASTORE, 1));
        mGetPos.instructions.add(new VarInsnNode(ALOAD, 1));
        mGetPos.instructions.add(new JumpInsnNode(IFNONNULL, lPosRet));
        mGetPos.instructions.add(new VarInsnNode(ALOAD, 0));
        mGetPos.instructions.add(new FieldInsnNode(GETFIELD, REBIND_OWNER, "ticker", "L" + TICKING_BE + ";"));
        mGetPos.instructions.add(new MethodInsnNode(INVOKEINTERFACE, TICKING_BE, "getPos", "()L" + BLOCK_POS + ";", true));
        mGetPos.instructions.add(new VarInsnNode(ASTORE, 1));
        mGetPos.instructions.add(new VarInsnNode(ALOAD, 0));
        mGetPos.instructions.add(new VarInsnNode(ALOAD, 1));
        mGetPos.instructions.add(new FieldInsnNode(PUTFIELD, REBIND_OWNER, "oalgo$cachedPos", "L" + BLOCK_POS + ";"));
        mGetPos.instructions.add(lPosRet);
        mGetPos.instructions.add(new FrameNode(
            F_NEW,
            2, new Object[]{REBIND_OWNER, BLOCK_POS},
            0, new Object[]{}
        ));
        mGetPos.instructions.add(new VarInsnNode(ALOAD, 1));
        mGetPos.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mGetPos);

        return writeAndVerify(cn);
    }

    // =========================================================================
    // 2. Helper: patch createEmptyObject2ObjectOpenHashMap() -> expected=2
    // =========================================================================
    private static int checkOrPatchEmptyMapInit(MethodNode mn, boolean apply) {
        // Returns: 0 = already patched, 1 = pending (or patched if apply=true)
        int patchedSites = 0;
        int unpatchedSites = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == NEW && O2O_MAP.equals(t.desc)) {
                AbstractInsnNode n1 = nextReal(t);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 != null && n1.getOpcode() == DUP) {
                    if (n2 instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESPECIAL
                        && O2O_MAP.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                        unpatchedSites++;
                        if (apply) {
                            mn.instructions.insertBefore(mi, new InsnNode(ICONST_2));
                            mi.desc = "(I)V";
                        }
                    } else if (n2 != null && n2.getOpcode() == ICONST_2) {
                        AbstractInsnNode n3 = nextReal(n2);
                        if (n3 instanceof MethodInsnNode mi
                            && mi.getOpcode() == INVOKESPECIAL
                            && O2O_MAP.equals(mi.owner)
                            && "<init>".equals(mi.name)
                            && "(I)V".equals(mi.desc)) {
                            patchedSites++;
                        }
                    }
                }
            }
        }
        if (unpatchedSites == 0 && patchedSites == 1) {
            return 0;
        }
        if (unpatchedSites == 1 && patchedSites == 0) {
            return 1;
        }
        throw new IllegalStateException(
            "PRECONDITION_MISMATCH in " + mn.name + mn.desc
            + ": unpatched=" + unpatchedSites + " patched=" + patchedSites);
    }

    // =========================================================================
    // 3. CompoundTagMixin (S7: expected=2 in <init>()V + exact size in copy())
    // =========================================================================
    private static boolean isCopyPatched(MethodNode copy) {
        boolean hasSizeCall = false;
        boolean hasSizedInit = false;
        for (AbstractInsnNode n = copy.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (JAVA_MAP.equals(mi.owner) && "size".equals(mi.name) && "()I".equals(mi.desc)) {
                    hasSizeCall = true;
                } else if (O2O_MAP.equals(mi.owner) && "<init>".equals(mi.name) && "(I)V".equals(mi.desc)) {
                    hasSizedInit = true;
                }
            }
        }
        return hasSizeCall && hasSizedInit;
    }

    private static byte[] patchCompoundTag(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        if (!COMPOUND_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mCreate = reqMethod(
            cn, "createEmptyObject2ObjectOpenHashMap", "(L" + JAVA_MAP + ";)L" + JAVA_MAP + ";");
        MethodNode mCopy = reqMethod(cn, "copy", "()L" + COMPOUND_TAG + ";");

        int createPending = checkOrPatchEmptyMapInit(mCreate, false);
        boolean copyDone = isCopyPatched(mCopy);

        if (createPending == 0 && copyDone) {
            verifyBytes(cn.name, raw);
            return null;
        }

        // Verify copy() precondition if not yet patched
        InvokeDynamicInsnNode copyIndy = null;
        if (!copyDone) {
            boolean sawNoArgInit = false;
            for (AbstractInsnNode n = mCopy.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode indy) {
                    copyIndy = indy;
                } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && O2O_MAP.equals(mi.owner)
                    && "<init>".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                    sawNoArgInit = true;
                }
            }
            if (!sawNoArgInit || copyIndy == null) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected CompoundTagMixin.copy() bytecode");
            }
        }

        if (checkOnly) {
            return new byte[0];
        }

        if (createPending == 1) {
            checkOrPatchEmptyMapInit(mCreate, true);
        }

        if (!copyDone) {
            LabelNode lRet = new LabelNode();
            mCopy.instructions.clear();
            mCopy.tryCatchBlocks.clear();
            mCopy.localVariables = null;
            // int size = this.tags.size();
            mCopy.instructions.add(new VarInsnNode(ALOAD, 0));
            mCopy.instructions.add(new FieldInsnNode(GETFIELD, COMPOUND_OWNER, "tags", "L" + JAVA_MAP + ";"));
            mCopy.instructions.add(new MethodInsnNode(INVOKEINTERFACE, JAVA_MAP, "size", "()I", true));
            mCopy.instructions.add(new VarInsnNode(ISTORE, 2));
            // Object2ObjectOpenHashMap newTags = new Object2ObjectOpenHashMap(size);
            mCopy.instructions.add(new TypeInsnNode(NEW, O2O_MAP));
            mCopy.instructions.add(new InsnNode(DUP));
            mCopy.instructions.add(new VarInsnNode(ILOAD, 2));
            mCopy.instructions.add(new MethodInsnNode(INVOKESPECIAL, O2O_MAP, "<init>", "(I)V", false));
            mCopy.instructions.add(new VarInsnNode(ASTORE, 1));
            // if (size != 0) this.tags.forEach(lambda$copy$0(newTags));
            mCopy.instructions.add(new VarInsnNode(ILOAD, 2));
            mCopy.instructions.add(new JumpInsnNode(IFEQ, lRet));
            mCopy.instructions.add(new VarInsnNode(ALOAD, 0));
            mCopy.instructions.add(new FieldInsnNode(GETFIELD, COMPOUND_OWNER, "tags", "L" + JAVA_MAP + ";"));
            mCopy.instructions.add(new VarInsnNode(ALOAD, 1));
            mCopy.instructions.add(new InvokeDynamicInsnNode(
                copyIndy.name, copyIndy.desc, copyIndy.bsm, copyIndy.bsmArgs));
            mCopy.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, JAVA_MAP, "forEach", "(Ljava/util/function/BiConsumer;)V", true));
            // return new CompoundTag(newTags);
            mCopy.instructions.add(lRet);
            mCopy.instructions.add(new FrameNode(
                F_NEW,
                3, new Object[]{COMPOUND_OWNER, O2O_MAP, INTEGER},
                0, new Object[]{}
            ));
            mCopy.instructions.add(new TypeInsnNode(NEW, COMPOUND_TAG));
            mCopy.instructions.add(new InsnNode(DUP));
            mCopy.instructions.add(new VarInsnNode(ALOAD, 1));
            mCopy.instructions.add(new MethodInsnNode(
                INVOKESPECIAL, COMPOUND_TAG, "<init>", "(L" + JAVA_MAP + ";)V", false));
            mCopy.instructions.add(new InsnNode(ARETURN));
        }

        return writeAndVerify(cn);
    }

    // =========================================================================
    // 4. CompoundTagMixin$Type (S7: expected=2 in CompoundTag$1.loadCompound)
    // =========================================================================
    private static byte[] patchCompoundTagType(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        if (!COMPOUND_TYPE_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mCreate = reqMethod(
            cn, "createEmptyObject2ObjectOpenHashMap", "(L" + JAVA_MAP + ";)L" + JAVA_MAP + ";");
        int pending = checkOrPatchEmptyMapInit(mCreate, false);
        if (pending == 0) {
            verifyBytes(cn.name, raw);
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }
        checkOrPatchEmptyMapInit(mCreate, true);
        return writeAndVerify(cn);
    }

    public static void main(String[] args) {
        try {
            if (args.length != 7) {
                System.err.println(
                    "Usage: PatchLithiumCbInfo <check|apply> <rebindIn> <rebindOut> <ctIn> <ctOut> <ctTypeIn> <ctTypeOut>");
                System.exit(2);
            }
            String mode = args[0];
            boolean checkOnly = "check".equals(mode);
            if (!checkOnly && !"apply".equals(mode)) {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }

            byte[] rOut = patchRebindable(Files.readAllBytes(Path.of(args[1])), checkOnly);
            byte[] cOut = patchCompoundTag(Files.readAllBytes(Path.of(args[3])), checkOnly);
            byte[] tOut = patchCompoundTagType(Files.readAllBytes(Path.of(args[5])), checkOnly);

            int pending = (rOut != null ? 1 : 0) + (cOut != null ? 1 : 0) + (tOut != null ? 1 : 0);
            if (checkOnly) {
                if (pending == 0) {
                    System.out.println("OK all 3 Lithium classes patched & verified");
                    System.exit(0);
                }
                System.out.println(
                    "UNPATCHED pending=" + pending
                    + " (rebindable=" + (rOut != null)
                    + " compound=" + (cOut != null)
                    + " compoundType=" + (tOut != null) + ")");
                System.exit(1);
            }

            if (pending == 0) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }
            if (rOut != null) {
                Files.write(Path.of(args[2]), rOut);
            }
            if (cOut != null) {
                Files.write(Path.of(args[4]), cOut);
            }
            if (tOut != null) {
                Files.write(Path.of(args[6]), tOut);
            }
            System.out.println(
                "PATCHED count=" + pending
                + " (rebindable=" + (rOut != null ? rOut.length + "B" : "noop")
                + " compound=" + (cOut != null ? cOut.length + "B" : "noop")
                + " compoundType=" + (tOut != null ? tOut.length + "B" : "noop") + ")");
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }
}
"""


def _find_java_tools() -> tuple[str, str]:
    suffix = ".exe" if os.name == "nt" else ""
    for env_var in ("OALGO_JDK25", "JAVA_HOME"):
        val = os.environ.get(env_var)
        if val:
            b = Path(val) / "bin"
            javac = b / f"javac{suffix}"
            java = b / f"java{suffix}"
            if javac.is_file() and java.is_file():
                return str(javac), str(java)
    return find_java_tools()


def rewrite_jar_atomic_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".w07tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                nm = info.filename
                if is_signature_entry(nm):
                    continue
                if nm in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {nm}")
                seen.add(nm)
                replaced = nm in replacements
                data = replacements[nm] if replaced else zin.read(nm)
                out_info = zipfile.ZipInfo(nm, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if replaced else info.extra
                is_stored = (
                    info.is_dir()
                    or info.compress_type == zipfile.ZIP_STORED
                    or (nm.startswith("META-INF/jarjar/") and nm.endswith(".jar"))
                )
                if is_stored:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"DUPLICATE_ENTRIES: {jar_path.name}")
        verify_zip_integrity(tmp_path)
        last_err: Exception | None = None
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                import time

                time.sleep(0.3)
        if last_err is not None:
            raise last_err
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _run_java_helper(
    mode: str,
    jar_path: Path,
    wd: Path,
    asm_dir: str | None,
) -> tuple[int, str, dict[str, bytes]]:
    targets = (
        (REBINDABLE_CLASS, "rebind_in.class", "rebind_out.class"),
        (COMPOUND_CLASS, "ct_in.class", "ct_out.class"),
        (COMPOUND_TYPE_CLASS, "ct_type_in.class", "ct_type_out.class"),
    )
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry, in_name, _ in targets:
            if entry not in names:
                raise RuntimeError(f"Missing expected class {entry} in {jar_path.name}")
            (wd / in_name).write_bytes(zf.read(entry))

    javac, java = _find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchLithiumCbInfo.java"
    cls = wd / "PatchLithiumCbInfo.class"
    if not cls.exists():
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed (rc={comp.returncode}):\n{comp.stdout}{comp.stderr}")

    cmd = [
        java,
        "-cp",
        str(wd) + os.pathsep + asm_cp,
        "PatchLithiumCbInfo",
        mode,
        str(wd / "rebind_in.class"),
        str(wd / "rebind_out.class"),
        str(wd / "ct_in.class"),
        str(wd / "ct_out.class"),
        str(wd / "ct_type_in.class"),
        str(wd / "ct_type_out.class"),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (res.stdout + res.stderr).strip()
    replacements: dict[str, bytes] = {}
    if mode == "apply" and res.returncode == 0:
        for entry, _, out_name in targets:
            out_p = wd / out_name
            if out_p.is_file():
                replacements[entry] = out_p.read_bytes()
    return res.returncode, msg, replacements


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="w07_lithium_chk_") as td:
        rc, msg, _ = _run_java_helper("check", jar_path, Path(td), asm_dir)
        return rc, msg


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="w07_lithium_app_") as td:
        rc, msg, replacements = _run_java_helper("apply", jar_path, Path(td), asm_dir)
        if rc != 0:
            raise RuntimeError(f"ASM patch failed (rc={rc}): {msg}")
        if not replacements:
            return "ALREADY_PATCHED", msg
        rewrite_jar_atomic_deterministic(jar_path, replacements)
        return "PATCHED", msg


def self_test(jar_path: Path, asm_dir: str | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="w07_lithium_st_") as td:
        wd = Path(td)
        a = wd / TARGET_JAR_NAME
        b = wd / ("b_" + TARGET_JAR_NAME)
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        pre_rc, pre_msg = check_jar(a, asm_dir)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        post_rc, post_msg = check_jar(a, asm_dir)
        r2, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h1_idem)

        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        verify_zip_integrity(a)

        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True

        print(
            f"SELF_TEST {TARGET_JAR_NAME}: pre_rc={pre_rc} ({pre_msg}) r1={r1} ({m1}) "
            f"post_rc={post_rc} ({post_msg}) IDEM={idem} DET={det} NEG={neg_ok} sha256={h1}"
        )
        return 0 if (post_rc == 0 and idem and det and neg_ok) else 1


def resolve_jar(jar_arg: Path | None, mods_arg: Path | None, target_pos: Path | None) -> Path:
    if jar_arg is not None:
        p = jar_arg / TARGET_JAR_NAME if jar_arg.is_dir() else jar_arg
    elif mods_arg is not None:
        p = mods_arg / TARGET_JAR_NAME if mods_arg.is_dir() else mods_arg
    elif target_pos is not None:
        p = target_pos / TARGET_JAR_NAME if target_pos.is_dir() else target_pos
    else:
        raise RuntimeError(
            f"Specify --jar <path>, --mods <dir>, or positional path to {TARGET_JAR_NAME}"
        )
    if not p.is_file():
        raise RuntimeError(f"Target JAR not found: {p}")
    return p


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=None, help=f"Path to {TARGET_JAR_NAME}")
    ap.add_argument("--mods", type=Path, default=None, help=f"Mods directory containing {TARGET_JAR_NAME}")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Positional JAR or mods directory")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Check whether patches are applied (rc=0 ok, rc=1 pending)")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically & deterministically")
    g.add_argument("--self-test", action="store_true", help="Run temp-copy round-trip idempotency/determinism test")
    args = ap.parse_args()

    try:
        jar = resolve_jar(args.jar, args.mods, args.target)
        if args.self_test:
            return self_test(jar, args.asm_dir)
        if args.check:
            rc, msg = check_jar(jar, args.asm_dir)
            print(f"CHECK {jar.name}: {msg}")
            return rc
        status, msg = apply_jar(jar, args.asm_dir)
        print(f"APPLY {jar.name}: {status} ({msg}) sha256={sha256_file(jar)}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
