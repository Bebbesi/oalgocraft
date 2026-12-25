#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for pointblank-neoforge-26.4-2.2.0.jar.

Fixes a client crash when holding PointBlank weapons (e.g. `pointblank:ak12`)
under GeckoLib 5.6-alpha-1:

  java.lang.UnsupportedOperationException
    at it.unimi.dsi.fastutil.objects.Reference2DoubleFunction.put(Reference2DoubleFunction.java:73)
    at com.vicmatskiv.pointblank.client.controller.BlendingAnimationController.extractControllerState(BlendingAnimationController.java:506)

Root cause:
  In GeckoLib 5.6-alpha-1, `AnimationController.extractControllerState(...)`
  passes `Reference2DoubleMaps.EMPTY_MAP` (an immutable map whose `put` throws
  `UnsupportedOperationException`) as `ControllerState.queryValues` whenever
  `this.getUsedVariables().isEmpty()`.

  `GunStateAnimationController` already copies `state.queryValues()` into a
  mutable `Reference2DoubleOpenHashMap` before calling `put(...)`, whereas
  `BlendingAnimationController.extractControllerState(...)` mutates
  `controllerState.queryValues()` in place at two sites:
    - line 487 (offset 29..43): `DUAL_WIELD_ARM_SUPPRESSION_QUERY -> 1.0`
    - line 506 (offset 119..133): `LEGACY_TRANSITION_TARGET_SAMPLING_QUERY -> 1.0`

Fix:
  Injects a private static synthetic helper
  `oalgo$withQueryValue(ControllerState, Variable, double) -> ControllerState`
  into `BlendingAnimationController`:
    - When `state.queryValues()` is already an exact
      `Reference2DoubleOpenHashMap`, updates it in place (zero allocation) and
      returns `state`.
    - Otherwise (`EMPTY_MAP`, `singleton`, `unmodifiable`, `null`, etc.),
      copies entries into a new mutable `Reference2DoubleOpenHashMap`, sets
      `(key, value)`, and returns a new `ControllerState` carrying that map.

  Replaces both 6-instruction `queryValues().put(FIELD, 1.0); pop2` sites in
  `BlendingAnimationController.extractControllerState(...)` with 5-instruction
  `controllerState = oalgo$withQueryValue(controllerState, FIELD, 1.0)` calls.
  Both replacements have identical net stack delta (0), identical peak stack
  depth (4 slots), and no labels or `FrameNode`s inside the replaced spans, so
  existing `StackMapTable` frames in `extractControllerState` remain untouched.
  Because `controllerState` (local 6) is updated in place, early returns
  (`transitionTime < 0.0`), `suppressExitTransition`, and the final return all
  preserve both query flags.

  Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, explicit `F_NEW` frames on the
  injected helper, `ClassWriter.COMPUTE_MAXS` -- never `COMPUTE_FRAMES` -- plus
  `CheckClassAdapter` and `BasicVerifier`). Preserves nested JARs (`ZIP_STORED`),
  entry order, dates, and attributes.

Usage:
  python port/tools/patch_w3_pointblank_geckolib_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_pointblank_geckolib_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_pointblank_geckolib_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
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

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "pointblank-neoforge-26.4-2.2.0.jar"
TARGET_CLASS = "com/vicmatskiv/pointblank/client/controller/BlendingAnimationController.class"

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchPointBlankGeckoLib {
    static final String OWNER =
        "com/vicmatskiv/pointblank/client/controller/BlendingAnimationController";
    static final String CTRL_STATE = "com/geckolib/animation/state/ControllerState";
    static final String CTRL_STATE_DESC = "L" + CTRL_STATE + ";";
    static final String ANIM_POINT_DESC = "Lcom/geckolib/animation/state/AnimationPoint;";
    static final String STAGE_DESC = "Lcom/geckolib/animation/state/AnimationTimeline$Stage;";
    static final String EASING_DESC = "Lcom/geckolib/animation/object/EasingType;";
    static final String RENDER_STATE_DESC = "Lcom/geckolib/renderer/base/GeoRenderState;";
    static final String VAR = "com/geckolib/loading/math/value/Variable";
    static final String VAR_DESC = "L" + VAR + ";";
    static final String MAP_IFACE = "it/unimi/dsi/fastutil/objects/Reference2DoubleMap";
    static final String MAP_IFACE_DESC = "L" + MAP_IFACE + ";";
    static final String OPEN_MAP = "it/unimi/dsi/fastutil/objects/Reference2DoubleOpenHashMap";
    static final String OPEN_MAP_DESC = "L" + OPEN_MAP + ";";

    static final String CTRL_STATE_CTOR_DESC =
        "(" + ANIM_POINT_DESC + ANIM_POINT_DESC + "DI" + STAGE_DESC + "Z"
        + EASING_DESC + RENDER_STATE_DESC + MAP_IFACE_DESC + ")V";

    static final String TARGET_METHOD = "extractControllerState";
    static final String TARGET_DESC =
        "(Lcom/geckolib/animatable/GeoAnimatable;"
        + RENDER_STATE_DESC
        + "Lcom/geckolib/animatable/manager/AnimatableManager;"
        + "Lcom/geckolib/loading/math/MolangQueries$Actor;"
        + "Lcom/geckolib/model/GeoModel;)"
        + CTRL_STATE_DESC;

    static final String HELPER_NAME = "oalgo$withQueryValue";
    static final String HELPER_DESC = "(" + CTRL_STATE_DESC + VAR_DESC + "D)" + CTRL_STATE_DESC;
    static final int HELPER_ACCESS =
        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    static final String[] EXPECTED_FIELDS = {
        "DUAL_WIELD_ARM_SUPPRESSION_QUERY",
        "LEGACY_TRANSITION_TARGET_SAMPLING_QUERY"
    };

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean isVar(AbstractInsnNode n, int opcode, int idx) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == idx;
    }

    static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
            && fi.getOpcode() == opcode
            && owner.equals(fi.owner)
            && name.equals(fi.name)
            && desc.equals(fi.desc);
    }

    static boolean isCall(
        AbstractInsnNode n, int opcode, String owner, String name, String desc, boolean itf
    ) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc)
            && mi.itf == itf;
    }

    static boolean isMetadata(AbstractInsnNode n) {
        return n instanceof LabelNode
            || n instanceof LineNumberNode
            || n instanceof FrameNode;
    }

    static List<AbstractInsnNode> findRealSpan(AbstractInsnNode start, int count) {
        List<AbstractInsnNode> out = new ArrayList<>(count);
        AbstractInsnNode cur = start;
        while (cur != null && out.size() < count) {
            if (cur.getOpcode() >= 0) {
                out.add(cur);
            } else if (!out.isEmpty() && isMetadata(cur)) {
                // Reject spans that cross a label/frame boundary.
                if (cur instanceof LabelNode || cur instanceof FrameNode) return null;
            }
            cur = cur.getNext();
        }
        return out.size() == count ? out : null;
    }

    static String matchUnpatchedPutSite(AbstractInsnNode start) {
        List<AbstractInsnNode> s = findRealSpan(start, 6);
        if (s == null) return null;
        if (!isVar(s.get(0), Opcodes.ALOAD, 6)) return null;
        if (!isCall(s.get(1), Opcodes.INVOKEVIRTUAL, CTRL_STATE, "queryValues", "()" + MAP_IFACE_DESC, false)) {
            return null;
        }
        if (!(s.get(2) instanceof FieldInsnNode fi)
            || fi.getOpcode() != Opcodes.GETSTATIC
            || !OWNER.equals(fi.owner)
            || !VAR_DESC.equals(fi.desc)) {
            return null;
        }
        if (s.get(3).getOpcode() != Opcodes.DCONST_1) return null;
        if (!isCall(s.get(4), Opcodes.INVOKEINTERFACE, MAP_IFACE, "put", "(Ljava/lang/Object;D)D", true)) {
            return null;
        }
        if (s.get(5).getOpcode() != Opcodes.POP2) return null;
        return fi.name;
    }

    static String matchPatchedSite(AbstractInsnNode start) {
        List<AbstractInsnNode> s = findRealSpan(start, 5);
        if (s == null) return null;
        if (!isVar(s.get(0), Opcodes.ALOAD, 6)) return null;
        if (!(s.get(1) instanceof FieldInsnNode fi)
            || fi.getOpcode() != Opcodes.GETSTATIC
            || !OWNER.equals(fi.owner)
            || !VAR_DESC.equals(fi.desc)) {
            return null;
        }
        if (s.get(2).getOpcode() != Opcodes.DCONST_1) return null;
        if (!isCall(s.get(3), Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false)) {
            return null;
        }
        if (!isVar(s.get(4), Opcodes.ASTORE, 6)) return null;
        return fi.name;
    }

    static boolean isValidHelper(MethodNode mn) {
        if (mn == null || mn.access != HELPER_ACCESS) return false;
        if (!HELPER_NAME.equals(mn.name) || !HELPER_DESC.equals(mn.desc)) return false;
        boolean hasGetClass = false;
        boolean hasOpenMapCtorCap = false;
        boolean hasOpenMapCtorCopy = false;
        boolean hasOpenMapPut = false;
        boolean hasCtrlCtor = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false)) {
                hasGetClass = true;
            }
            if (isCall(n, Opcodes.INVOKESPECIAL, OPEN_MAP, "<init>", "(I)V", false)) {
                hasOpenMapCtorCap = true;
            }
            if (isCall(n, Opcodes.INVOKESPECIAL, OPEN_MAP, "<init>", "(" + MAP_IFACE_DESC + ")V", false)) {
                hasOpenMapCtorCopy = true;
            }
            if (isCall(n, Opcodes.INVOKEVIRTUAL, OPEN_MAP, "put", "(Ljava/lang/Object;D)D", false)) {
                hasOpenMapPut = true;
            }
            if (isCall(n, Opcodes.INVOKESPECIAL, CTRL_STATE, "<init>", CTRL_STATE_CTOR_DESC, false)) {
                hasCtrlCtor = true;
            }
            if (isCall(n, Opcodes.INVOKEINTERFACE, MAP_IFACE, "put", "(Ljava/lang/Object;D)D", true)) {
                return false;
            }
        }
        return hasGetClass && hasOpenMapCtorCap && hasOpenMapCtorCopy && hasOpenMapPut && hasCtrlCtor;
    }

    static int countRawMapPuts(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEINTERFACE, MAP_IFACE, "put", "(Ljava/lang/Object;D)D", true)) {
                count++;
            }
        }
        return count;
    }

    static String inspect(ClassNode cn) {
        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS expected=" + OWNER + " actual=" + cn.name);
        }
        MethodNode mn = findMethod(cn, TARGET_METHOD, TARGET_DESC);
        if (mn == null) {
            throw new IllegalStateException("MISSING_METHOD " + OWNER + "#" + TARGET_METHOD + TARGET_DESC);
        }
        MethodNode helper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        List<String> unpatchedFields = new ArrayList<>();
        List<String> patchedFields = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() != Opcodes.ALOAD) continue;
            String u = matchUnpatchedPutSite(n);
            if (u != null) unpatchedFields.add(u);
            String p = matchPatchedSite(n);
            if (p != null) patchedFields.add(p);
        }
        int rawPuts = countRawMapPuts(mn);
        List<String> expected = Arrays.asList(EXPECTED_FIELDS);

        if (helper == null && unpatchedFields.equals(expected) && patchedFields.isEmpty() && rawPuts == 2) {
            return "UNPATCHED";
        }
        if (isValidHelper(helper) && patchedFields.equals(expected) && unpatchedFields.isEmpty() && rawPuts == 0) {
            return "PATCHED";
        }
        return "UNKNOWN(helper=" + (helper != null)
            + ",unpatched=" + unpatchedFields
            + ",patched=" + patchedFields
            + ",rawPuts=" + rawPuts + ")";
    }

    static MethodNode buildHelper() {
        MethodNode hm = new MethodNode(HELPER_ACCESS, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = hm.instructions;

        LabelNode lCopy = new LabelNode();
        LabelNode lNewEmpty = new LabelNode();
        LabelNode lNewCopy = new LabelNode();
        LabelNode lHaveMutable = new LabelNode();

        Object[] frameLocals = new Object[]{CTRL_STATE, VAR, Opcodes.DOUBLE, MAP_IFACE};

        // Reference2DoubleMap<Variable> qv = state.queryValues();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "queryValues", "()" + MAP_IFACE_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (qv != null && qv.getClass() == Reference2DoubleOpenHashMap.class) {
        //     ((Reference2DoubleOpenHashMap<Variable>) qv).put(key, value);
        //     return state;
        // }
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCopy));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode(Type.getObjectType(OPEN_MAP)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCopy));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, OPEN_MAP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPEN_MAP, "put", "(Ljava/lang/Object;D)D", false));
        il.add(new InsnNode(Opcodes.POP2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));

        // lCopy:
        // Reference2DoubleOpenHashMap<Variable> mutable =
        //     (qv == null || qv.isEmpty()) ? new Reference2DoubleOpenHashMap<>(1)
        //                                  : new Reference2DoubleOpenHashMap<>(qv);
        il.add(lCopy);
        il.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNewEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_IFACE, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNewCopy));

        il.add(lNewEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, OPEN_MAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OPEN_MAP, "<init>", "(I)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveMutable));

        il.add(lNewCopy);
        il.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, OPEN_MAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OPEN_MAP, "<init>", "(" + MAP_IFACE_DESC + ")V", false));

        il.add(lHaveMutable);
        il.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 1, new Object[]{OPEN_MAP}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // mutable.put(key, value);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPEN_MAP, "put", "(Ljava/lang/Object;D)D", false));
        il.add(new InsnNode(Opcodes.POP2));

        // return new ControllerState(animationPoint, prevAnimationPoint, transitionTime,
        //     transitionTicks, stage, additive, easingOverride, renderState, mutable);
        il.add(new TypeInsnNode(Opcodes.NEW, CTRL_STATE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "animationPoint", "()" + ANIM_POINT_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "prevAnimationPoint", "()" + ANIM_POINT_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "transitionTime", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "transitionTicks", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "stage", "()" + STAGE_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "additive", "()Z", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "easingOverride", "()" + EASING_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTRL_STATE, "renderState", "()" + RENDER_STATE_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CTRL_STATE, "<init>", CTRL_STATE_CTOR_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return hm;
    }

    static void patchClass(ClassNode cn) {
        MethodNode mn = findMethod(cn, TARGET_METHOD, TARGET_DESC);
        List<List<AbstractInsnNode>> spans = new ArrayList<>();
        List<String> fields = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() != Opcodes.ALOAD) continue;
            String field = matchUnpatchedPutSite(n);
            if (field != null) {
                spans.add(findRealSpan(n, 6));
                fields.add(field);
            }
        }
        if (!fields.equals(Arrays.asList(EXPECTED_FIELDS))) {
            throw new IllegalStateException("UNEXPECTED_SITES " + fields);
        }
        for (int i = 0; i < spans.size(); i++) {
            List<AbstractInsnNode> span = spans.get(i);
            String field = fields.get(i);
            AbstractInsnNode anchor = span.get(0);
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 6));
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, field, VAR_DESC));
            repl.add(new InsnNode(Opcodes.DCONST_1));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            repl.add(new VarInsnNode(Opcodes.ASTORE, 6));
            mn.instructions.insertBefore(anchor, repl);
            for (AbstractInsnNode old : span) {
                mn.instructions.remove(old);
            }
        }
        cn.methods.add(buildHelper());
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checkCn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkCn, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkCn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(checkCn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "VERIFY_FAIL " + checkCn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("--check".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(args[1])));
            String state = inspect(cn);
            System.out.println("BlendingAnimationController=" + state);
            if ("PATCHED".equals(state)) System.exit(0);
            if ("UNPATCHED".equals(state)) System.exit(1);
            System.exit(2);
        }
        if ("--apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] raw = Files.readAllBytes(inPath);
            ClassNode cn = readCn(raw);
            String state = inspect(cn);
            if ("PATCHED".equals(state)) {
                Files.write(outPath, raw);
                System.out.println("CHANGED=false");
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + state);
            }
            patchClass(cn);
            byte[] out = writeAndVerify(cn);
            String after = inspect(readCn(out));
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + after);
            }
            Files.write(outPath, out);
            System.out.println("CHANGED=true");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""


def compile_helper(tmp: Path) -> str:
    asm_cp = find_asm_classpath()
    javac, _ = find_java_tools()
    src = tmp / "PatchPointBlankGeckoLib.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return str(tmp) + os.pathsep + asm_cp


def resolve_jar(target: str) -> Path:
    p = Path(target)
    return p / JAR_NAME if p.is_dir() else p


def validate_jar_has_target(jar_path: Path) -> None:
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise KeyError(f"Missing target class {TARGET_CLASS} in {jar_path.name}")


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:not_stored")
                    continue
                data = zf.read(info.filename)
                try:
                    with zipfile.ZipFile(io.BytesIO(data), "r") as nzf:
                        if nzf.testzip() is not None:
                            bad.append(f"{info.filename}:corrupt")
                except zipfile.BadZipFile:
                    bad.append(f"{info.filename}:bad_zip")
    return bad


def check_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> int:
    validate_jar_has_target(jar_path)
    cls_f = tmp / "chk_blending.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls_f.write_bytes(zf.read(TARGET_CLASS))
    return subprocess.run(
        [java_exe, "-cp", cp, "PatchPointBlankGeckoLib", "--check", str(cls_f)]
    ).returncode


def apply_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> bool:
    validate_jar_has_target(jar_path)
    in_f = tmp / "in_blending.class"
    out_f = tmp / "out_blending.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        in_f.write_bytes(zf.read(TARGET_CLASS))
    res = subprocess.run(
        [java_exe, "-cp", cp, "PatchPointBlankGeckoLib", "--apply", str(in_f), str(out_f)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    print(res.stdout.strip())
    if "CHANGED=false" in res.stdout:
        return False
    replacements = {TARGET_CLASS: out_f.read_bytes()}
    with zipfile.ZipFile(jar_path, "r") as zf:
        sigs = [n for n in zf.namelist() if is_signature_entry(n)]
    if sigs:
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        os.replace(tmp_jar, jar_path)
    else:
        rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    return True


def self_test(src_jar: Path) -> int:
    if not src_jar.is_file():
        print(f"ERROR: JAR not found: {src_jar}", file=sys.stderr)
        return 2
    _, java_exe = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cp = compile_helper(tmp)
        copy1 = tmp / "copy1.jar"
        copy2 = tmp / "copy2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(src_jar, copy1)
        shutil.copy2(src_jar, copy2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = check_jar(copy1, cp, java_exe, tmp)
        if rc_pre not in (0, 1):
            return 2
        apply_jar(copy1, cp, java_exe, tmp)
        sha1 = sha256_file(copy1)
        rc_post = check_jar(copy1, cp, java_exe, tmp)
        if rc_post != 0:
            return 2
        changed_again = apply_jar(copy1, cp, java_exe, tmp)
        sha_idem = sha256_file(copy1)
        idem = (not changed_again) and (sha1 == sha_idem)

        apply_jar(copy2, cp, java_exe, tmp)
        sha2 = sha256_file(copy2)
        det = sha1 == sha2

        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        verify_zip_integrity(copy1)
        bad_jij = verify_nested_jars(copy1)
        print(
            f"SELF_TEST pre={rc_pre} post={rc_post} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} BAD_JIJ={bad_jij} SHA={sha1}"
        )
        if not (idem and det and neg_rc == 2 and not bad_jij):
            return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument(
        "target",
        help="Path to pointblank-neoforge-26.4-2.2.0.jar or mods directory",
    )
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    try:
        if args.self_test:
            return self_test(jar_path)
        _, java_exe = find_java_tools()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cp = compile_helper(tmp)
            if args.check:
                return check_jar(jar_path, cp, java_exe, tmp)
            apply_jar(jar_path, cp, java_exe, tmp)
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
