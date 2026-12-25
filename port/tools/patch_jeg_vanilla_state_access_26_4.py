#!/usr/bin/env python3
"""Dual-layer fix for JEGN AnimatedGunRenderer$VanillaStateAccess <clinit> crash on MC 26.4.

Root cause:
  `AnimatedGunRenderer$VanillaStateAccess.<clinit>` calls
  `MethodHandles.lookup().unreflectVarHandle(Field)` on four private MC 26.4 fields:
    - `net.minecraft.client.renderer.item.ItemStackRenderState.layers`
    - `net.minecraft.client.renderer.item.ItemStackRenderState.activeLayerCount`
    - `net.minecraft.client.renderer.item.ItemStackRenderState$LayerRenderState.specialRenderer`
    - `net.minecraft.client.renderer.item.ItemStackRenderState$LayerRenderState.argumentForSpecialRendering`
  `unreflectVarHandle` ignores `Field.setAccessible(true)` and requires `public` visibility
  or a `PRIVATE` lookup via `MethodHandles.privateLookupIn`. No mod AT-opens
  `argumentForSpecialRendering`, and `jegn-1.8.5+neoforge26.4.jar` ships a
  `META-INF/accesstransformer.cfg` without declaring `[[accessTransformers]]` in
  `META-INF/neoforge.mods.toml`.

Fix (idempotent, deterministic, dual-layer):
  1. Declare `[[accessTransformers]]` (`file = "META-INF/accesstransformer.cfg"`) in
     `META-INF/neoforge.mods.toml` and validate with `tomllib.loads()`.
  2. Idempotently ensure all four `ItemStackRenderState` / `LayerRenderState` `public`
     AccessTransformer entries are present in `META-INF/accesstransformer.cfg`.
  3. Harden `AnimatedGunRenderer$VanillaStateAccess` via OW2 ASM 9.x:
     - Initialize `VH_*` through `unreflectOrNull(Field)`, which tries
       `MethodHandles.lookup().unreflectVarHandle(field)` first (fast path when AT is
       active), then `MethodHandles.privateLookupIn(...).unreflectVarHandle(field)`, and
       returns `null` if neither lookup succeeds.
     - Rewrite all six static accessors to use the `VarHandle` fast path when non-null
       and fall back to `Field.get` / `Field.getInt` / `Field.set` otherwise.

Prerequisite:
  Requires `patch_swarm_v23_perf_jegn_varhandle_26_4.py` to have already added `VH_*`
  fields and static accessors to `AnimatedGunRenderer$VanillaStateAccess`.

Usage:
  python port/tools/patch_jeg_vanilla_state_access_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_jeg_vanilla_state_access_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_jeg_vanilla_state_access_26_4.py --self-test <jar>
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
)

TARGET_JAR_NAME = "jegn-1.8.5+neoforge26.4.jar"
TOML_PATH = "META-INF/neoforge.mods.toml"
AT_PATH = "META-INF/accesstransformer.cfg"
ACCESS_CLASS = "ttv/migami/jeg/client/render/gun/AnimatedGunRenderer$VanillaStateAccess.class"
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

REQUIRED_AT_LINES: tuple[str, ...] = (
    "public net.minecraft.client.renderer.item.ItemStackRenderState layers",
    "public net.minecraft.client.renderer.item.ItemStackRenderState activeLayerCount",
    "public net.minecraft.client.renderer.item.ItemStackRenderState$LayerRenderState specialRenderer",
    "public net.minecraft.client.renderer.item.ItemStackRenderState$LayerRenderState argumentForSpecialRendering",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchJegVanillaStateAccess {
    private static final String ACCESS = "ttv/migami/jeg/client/render/gun/AnimatedGunRenderer$VanillaStateAccess";
    private static final String FIELD_OWNER = "java/lang/reflect/Field";
    private static final String FIELD_DESC = "Ljava/lang/reflect/Field;";
    private static final String VH_OWNER = "java/lang/invoke/VarHandle";
    private static final String VH_DESC = "Ljava/lang/invoke/VarHandle;";
    private static final String MH_OWNER = "java/lang/invoke/MethodHandles";
    private static final String LOOKUP_OWNER = "java/lang/invoke/MethodHandles$Lookup";
    private static final String LOOKUP_DESC = "Ljava/lang/invoke/MethodHandles$Lookup;";
    private static final String HELPER_NAME = "unreflectOrNull";
    private static final String HELPER_DESC = "(" + FIELD_DESC + ")" + VH_DESC;
    private static final String IAE_OWNER = "java/lang/IllegalAccessException";
    private static final String RTE_OWNER = "java/lang/RuntimeException";

    private static final String[] FIELD_NAMES = {
        "LAYERS", "ACTIVE_LAYER_COUNT", "SPECIAL_RENDERER", "SPECIAL_ARGUMENT"
    };

    private static final class AccessorSpec {
        final String methodName;
        final String desc;
        final String fieldName;
        final String vhFieldName;
        final String label;
        final boolean isInt;
        final boolean isSetter;

        AccessorSpec(String methodName, String desc, String fieldName, String vhFieldName,
                     String label, boolean isInt, boolean isSetter) {
            this.methodName = methodName;
            this.desc = desc;
            this.fieldName = fieldName;
            this.vhFieldName = vhFieldName;
            this.label = label;
            this.isInt = isInt;
            this.isSetter = isSetter;
        }
    }

    private static final AccessorSpec[] ACCESSORS = {
        new AccessorSpec("getLayers", "(Ljava/lang/Object;)Ljava/lang/Object;",
                "LAYERS", "VH_LAYERS", "ItemStackRenderState.layers", false, false),
        new AccessorSpec("getActiveLayerCount", "(Ljava/lang/Object;)I",
                "ACTIVE_LAYER_COUNT", "VH_ACTIVE_LAYER_COUNT", "ItemStackRenderState.activeLayerCount", true, false),
        new AccessorSpec("getSpecialRenderer", "(Ljava/lang/Object;)Ljava/lang/Object;",
                "SPECIAL_RENDERER", "VH_SPECIAL_RENDERER", "ItemStackRenderState$LayerRenderState.specialRenderer", false, false),
        new AccessorSpec("setSpecialRenderer", "(Ljava/lang/Object;Ljava/lang/Object;)V",
                "SPECIAL_RENDERER", "VH_SPECIAL_RENDERER", "ItemStackRenderState$LayerRenderState.specialRenderer", false, true),
        new AccessorSpec("getSpecialArgument", "(Ljava/lang/Object;)Ljava/lang/Object;",
                "SPECIAL_ARGUMENT", "VH_SPECIAL_ARGUMENT", "ItemStackRenderState$LayerRenderState.argumentForSpecialRendering", false, false),
        new AccessorSpec("setSpecialArgument", "(Ljava/lang/Object;Ljava/lang/Object;)V",
                "SPECIAL_ARGUMENT", "VH_SPECIAL_ARGUMENT", "ItemStackRenderState$LayerRenderState.argumentForSpecialRendering", false, true),
    };

    private static boolean hasField(ClassNode cn, String name, String desc) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isPatched(ClassNode cn) {
        if (findMethod(cn, HELPER_NAME, HELPER_DESC) == null) return false;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        int helperCalls = 0;
        int rawUnreflectCalls = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min) {
                if (ACCESS.equals(min.owner) && HELPER_NAME.equals(min.name) && HELPER_DESC.equals(min.desc)) {
                    helperCalls++;
                } else if (LOOKUP_OWNER.equals(min.owner) && "unreflectVarHandle".equals(min.name)) {
                    rawUnreflectCalls++;
                }
            }
        }
        if (helperCalls != FIELD_NAMES.length || rawUnreflectCalls != 0) return false;
        for (AccessorSpec spec : ACCESSORS) {
            MethodNode mn = findMethod(cn, spec.methodName, spec.desc);
            if (mn == null) return false;
            boolean hasFieldFallback = false;
            boolean hasVhCall = false;
            String fieldOp = spec.isSetter ? "set" : (spec.isInt ? "getInt" : "get");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min) {
                    if (FIELD_OWNER.equals(min.owner) && fieldOp.equals(min.name)) hasFieldFallback = true;
                    if (VH_OWNER.equals(min.owner)) hasVhCall = true;
                }
            }
            if (!hasFieldFallback || !hasVhCall) return false;
        }
        return true;
    }

    private static MethodNode buildUnreflectOrNull() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode try1Start = new LabelNode();
        LabelNode try1End = new LabelNode();
        LabelNode catch1 = new LabelNode();
        LabelNode try2Start = new LabelNode();
        LabelNode try2End = new LabelNode();
        LabelNode catch2 = new LabelNode();

        il.add(try1Start);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MH_OWNER, "lookup", "()" + LOOKUP_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP_OWNER, "unreflectVarHandle",
                "(" + FIELD_DESC + ")" + VH_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(try1End);

        il.add(catch1);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{FIELD_OWNER}, 1, new Object[]{IAE_OWNER}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(try2Start);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIELD_OWNER, "getDeclaringClass", "()Ljava/lang/Class;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MH_OWNER, "lookup", "()" + LOOKUP_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MH_OWNER, "privateLookupIn",
                "(Ljava/lang/Class;" + LOOKUP_DESC + ")" + LOOKUP_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP_OWNER, "unreflectVarHandle",
                "(" + FIELD_DESC + ")" + VH_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(try2End);

        il.add(catch2);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FIELD_OWNER, IAE_OWNER}, 1, new Object[]{IAE_OWNER}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(try1Start, try1End, catch1, IAE_OWNER));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(try2Start, try2End, catch2, IAE_OWNER));
        return mn;
    }

    private static void rewriteAccessor(MethodNode mn, AccessorSpec spec) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        InsnList il = mn.instructions;
        LabelNode fallback = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchLabel = new LabelNode();

        int vhSlot = spec.isSetter ? 2 : 1;
        int exSlot = spec.isSetter ? 3 : 2;
        Object[] fallbackLocals = spec.isSetter
                ? new Object[]{"java/lang/Object", "java/lang/Object", VH_OWNER}
                : new Object[]{"java/lang/Object", VH_OWNER};

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ACCESS, spec.vhFieldName, VH_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, vhSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, vhSlot));
        il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, vhSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (spec.isSetter) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH_OWNER, "set",
                    "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        } else if (spec.isInt) {
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH_OWNER, "get", "(Ljava/lang/Object;)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        } else {
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH_OWNER, "get",
                    "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        il.add(fallback);
        il.add(new FrameNode(Opcodes.F_FULL, fallbackLocals.length, fallbackLocals, 0, new Object[0]));
        il.add(tryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ACCESS, spec.fieldName, FIELD_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (spec.isSetter) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIELD_OWNER, "set",
                    "(Ljava/lang/Object;Ljava/lang/Object;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        } else if (spec.isInt) {
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIELD_OWNER, "getInt", "(Ljava/lang/Object;)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        } else {
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIELD_OWNER, "get",
                    "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        il.add(tryEnd);

        il.add(catchLabel);
        il.add(new FrameNode(Opcodes.F_FULL, fallbackLocals.length, fallbackLocals, 1, new Object[]{IAE_OWNER}));
        il.add(new VarInsnNode(Opcodes.ASTORE, exSlot));
        il.add(new TypeInsnNode(Opcodes.NEW, RTE_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode((spec.isSetter ? "Failed to write " : "Failed to read ") + spec.label));
        il.add(new VarInsnNode(Opcodes.ALOAD, exSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RTE_OWNER, "<init>",
                "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLabel, IAE_OWNER));
    }

    private static void verifyBytecode(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        CheckClassAdapter.verify(new ClassReader(bytes), false, pw);
        pw.flush();
        String report = sw.toString();
        if (report.contains("Exception") || report.contains("Error")) {
            throw new IllegalStateException("CheckClassAdapter verification failed:\n" + report);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] inBytes = Files.readAllBytes(Paths.get(args[1]));
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!ACCESS.equals(cn.name)) {
            System.err.println("ERROR: unexpected class " + cn.name);
            System.exit(2);
        }

        // Prerequisite: VarHandle fields and accessors from patch_swarm_v23_perf_jegn_varhandle_26_4.py
        for (String f : FIELD_NAMES) {
            if (!hasField(cn, f, FIELD_DESC) || !hasField(cn, "VH_" + f, VH_DESC)) {
                System.err.println("ERROR: missing prerequisite field " + f + " or VH_" + f
                        + " (run patch_swarm_v23_perf_jegn_varhandle_26_4.py first)");
                System.exit(2);
            }
        }
        for (AccessorSpec spec : ACCESSORS) {
            if (findMethod(cn, spec.methodName, spec.desc) == null) {
                System.err.println("ERROR: missing prerequisite accessor " + spec.methodName + spec.desc);
                System.exit(2);
            }
        }

        boolean patched = isPatched(cn);
        if ("check".equals(mode)) {
            System.out.println(patched ? "CLASS=ALREADY_PATCHED" : "CLASS=UNPATCHED");
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            verifyBytecode(inBytes);
            Files.write(outPath, inBytes);
            System.out.println("CLASS=ALREADY_PATCHED");
            System.exit(0);
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("ERROR: missing <clinit>");
            System.exit(2);
        }

        Set<String> expectedFields = new HashSet<>(Arrays.asList(FIELD_NAMES));
        Set<String> replacedFields = new HashSet<>();
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        List<AbstractInsnNode[]> toReplace = new ArrayList<>();

        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode lookup
                    && lookup.getOpcode() == Opcodes.INVOKESTATIC
                    && MH_OWNER.equals(lookup.owner)
                    && "lookup".equals(lookup.name)
                    && ("()" + LOOKUP_DESC).equals(lookup.desc)) {
                AbstractInsnNode n1 = nextReal(lookup.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.GETSTATIC
                        && ACCESS.equals(fin.owner)
                        && FIELD_DESC.equals(fin.desc)
                        && expectedFields.contains(fin.name)
                        && n2 instanceof MethodInsnNode unref
                        && unref.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && LOOKUP_OWNER.equals(unref.owner)
                        && "unreflectVarHandle".equals(unref.name)
                        && ("(" + FIELD_DESC + ")" + VH_DESC).equals(unref.desc)) {
                    toRemove.add(lookup);
                    toReplace.add(new AbstractInsnNode[]{unref,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, ACCESS, HELPER_NAME, HELPER_DESC, false)});
                    replacedFields.add(fin.name);
                }
            }
        }

        if (!replacedFields.equals(expectedFields) || toReplace.size() != FIELD_NAMES.length) {
            System.err.println("ERROR: expected 4 MethodHandles.lookup().unreflectVarHandle triples, got "
                    + replacedFields);
            System.exit(2);
        }

        for (AbstractInsnNode rem : toRemove) {
            clinit.instructions.remove(rem);
        }
        for (AbstractInsnNode[] pair : toReplace) {
            clinit.instructions.set(pair[0], pair[1]);
        }

        MethodNode existingHelper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        if (existingHelper != null) {
            cn.methods.remove(existingHelper);
        }
        cn.methods.add(buildUnreflectOrNull());

        for (AccessorSpec spec : ACCESSORS) {
            rewriteAccessor(findMethod(cn, spec.methodName, spec.desc), spec);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytecode(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("CLASS=PATCHED unreflect_calls=" + toReplace.size() + " accessors=" + ACCESSORS.length);
    }
}
"""


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src = td_path / "PatchJegVanillaStateAccess.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")


def parse_at_decls(toml_text: str) -> list[str]:
    data = tomllib.loads(toml_text)
    return [a["file"] for a in data.get("accessTransformers", []) if isinstance(a, dict) and "file" in a]


def add_at_toml_block(toml_text: str) -> str:
    idx = toml_text.find("[[mods]]")
    if idx < 0:
        raise RuntimeError(f"cannot find [[mods]] anchor in {TOML_PATH}")
    block = f'[[accessTransformers]]\nfile = "{AT_PATH}"\n\n'
    new_toml = toml_text[:idx] + block + toml_text[idx:]
    if AT_PATH not in parse_at_decls(new_toml):
        raise RuntimeError(f"TOML validation failed: {AT_PATH} missing after insertion")
    return new_toml


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".jeg_vsa_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))

            for info in zin.infolist():
                if is_signature_entry(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.filename in replacements:
                    data = replacements[info.filename]
                    dt = FIXED_ZIP_TIME
                    stored = False
                else:
                    data = b"" if info.is_dir() else zin.read(info.filename)
                    dt = info.date_time or FIXED_ZIP_TIME
                    stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, dt, info.external_attr, stored)

            for name in sorted(replacements):
                if name not in seen:
                    put(name, replacements[name], FIXED_ZIP_TIME, 0, False)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def resolve_jar(target: Path) -> Path | None:
    if target.is_file():
        return target
    if target.is_dir():
        cand = target / TARGET_JAR_NAME
        if cand.is_file():
            return cand
        for p in sorted(target.glob("jegn-*.jar")):
            return p
    return None


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (TOML_PATH, ACCESS_CLASS):
                if req not in names:
                    return 2, f"ERROR: missing {req} in {jar_path}"
            toml_raw = zf.read(TOML_PATH).decode("utf-8")
            at_raw = zf.read(AT_PATH).decode("utf-8") if AT_PATH in names else ""
            has_at_file = AT_PATH in names
            cls_raw = zf.read(ACCESS_CLASS)
    except (zipfile.BadZipFile, UnicodeDecodeError) as exc:
        return 2, f"ERROR: {exc}"

    try:
        need_toml = AT_PATH not in parse_at_decls(toml_raw)
    except tomllib.TOMLDecodeError as exc:
        return 2, f"ERROR: invalid {TOML_PATH}: {exc}"

    existing_at = {
        line.split("#", 1)[0].strip()
        for line in at_raw.splitlines()
        if line.split("#", 1)[0].strip()
    }
    missing_at = [line for line in REQUIRED_AT_LINES if line not in existing_at]

    in_f = td_path / "vsa_in.class"
    out_f = td_path / "vsa_out.class"
    in_f.write_bytes(cls_raw)
    if out_f.exists():
        out_f.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchJegVanillaStateAccess", mode, str(in_f)]
    if mode == "apply":
        cmd.append(str(out_f))
    res = subprocess.run(cmd, capture_output=True, text=True)
    cls_msg = (res.stdout or res.stderr).strip()
    if res.returncode == 2:
        return 2, cls_msg
    need_cls = res.returncode == 1 or (mode == "apply" and out_f.is_file() and out_f.read_bytes() != cls_raw)

    msgs = [
        f"TOML={'NEEDS_PATCH' if need_toml else 'ALREADY_PATCHED'}",
        f"AT={'NEEDS_PATCH(missing=' + str(len(missing_at)) + ')' if (missing_at or not has_at_file) else 'ALREADY_PATCHED'}",
        cls_msg,
    ]
    if mode == "check":
        pending = need_toml or bool(missing_at) or not has_at_file or res.returncode == 1
        return (1 if pending else 0), "\n".join(msgs)

    replacements: dict[str, bytes] = {}
    if need_toml:
        replacements[TOML_PATH] = add_at_toml_block(toml_raw).encode("utf-8")
    if missing_at or not has_at_file:
        base = at_raw.replace("\r\n", "\n")
        if base and not base.endswith("\n"):
            base += "\n"
        addition = "# ItemStackRenderState access for AnimatedGunRenderer$VanillaStateAccess\n" + "\n".join(missing_at) + "\n"
        replacements[AT_PATH] = (base + addition).encode("utf-8")
    if need_cls:
        replacements[ACCESS_CLASS] = out_f.read_bytes()

    if replacements:
        rewrite_jar(jar_path, replacements)
        msgs.append(f"WROTE {len(replacements)} entries -> {jar_path}")
    return 0, "\n".join(msgs)


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    w1, w2, bad = td_path / "t1.jar", td_path / "t2.jar", td_path / "neg.jar"
    shutil.copy2(jar_path, w1)
    shutil.copy2(jar_path, w2)
    with zipfile.ZipFile(bad, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"
    rc_before, _ = run_mode(w1, "check", td_path, java, cp)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"
    rc_a1, _ = run_mode(w1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(w1)
    rc_after, msg_after = run_mode(w1, "check", td_path, java, cp)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"
    rc_a2, _ = run_mode(w1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM failed"
    rc_det, _ = run_mode(w2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(w2) == h1, "DET failed"
    with zipfile.ZipFile(w1, "r") as zf:
        assert zf.testzip() is None, "testzip failed"
        assert AT_PATH in parse_at_decls(zf.read(TOML_PATH).decode("utf-8")), "TOML AT missing"
        bad_jij = [
            i.filename for i in zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        assert not bad_jij, f"JIJ not STORED: {bad_jij}"
    print(
        f"SELF_TEST[jeg_vsa] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 sha256={h1}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path)
    args = ap.parse_args()
    jar_path = resolve_jar(args.target)
    if jar_path is None:
        print(f"ERROR: no target jar found at {args.target}", file=sys.stderr)
        return 2
    javac, java, cp = find_java_tool("javac"), find_java_tool("java"), os.pathsep.join(find_asm_paths())
    with tempfile.TemporaryDirectory(prefix="jeg_vsa_") as td:
        td_path = Path(td)
        try:
            compile_helper(td_path, javac, cp)
            if args.self_test:
                return run_self_test(jar_path, td_path, java, cp)
            rc, msg = run_mode(jar_path, "apply" if args.apply else "check", td_path, java, cp)
            if msg:
                print(msg)
            return rc
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main())
