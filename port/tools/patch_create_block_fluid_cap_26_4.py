#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Allow Create Fluid Pipes and Mechanical Pumps to connect to and transfer fluid with
blocks that expose NeoForge `Capabilities.Fluid.BLOCK` without a `BlockEntity`
(such as formed XenoFlux multiblock casings and glass).

Root cause:
  In Create 26.4:
  - `FluidPropagator.hasFluidCapability(BlockGetter, BlockPos, Direction)` returns `false`
    whenever `world.getBlockEntity(pos) == null`, skipping NeoForge block-level capabilities.
  - `FlowSource$FluidHandler.manageSource(Level, BlockEntity)` skips creating a fluid
    capability provider whenever `level.getBlockEntity(targetPos) == null`.

Bytecode fix (ClassWriter(COMPUTE_MAXS) + explicit FrameNodes + CheckClassAdapter/BasicVerifier):
  - Synthesize `com/simibubi/create/content/fluids/OalgoCreateBlockFluidCap` implementing
    `java/util/function/Supplier` with `create(Level, BlockFace)` returning an
    `ICapabilityProvider` when `level.getCapability(Capabilities.Fluid.BLOCK, pos, side) != null`.
  - Patch `FluidPropagator.hasFluidCapability` to fall back to `((Level) world).getCapability(...)`
    when `getBlockEntity(pos) == null` and `world instanceof Level`.
  - Patch `FlowSource$FluidHandler.manageSource` to fall back to
    `OalgoCreateBlockFluidCap.create(level, this.location)` when `this.fluidHandlerCache == null`
    right before `RETURN` (preserving `oalgo$isPonderLevel` guard).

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

PROP_CLS = "com/simibubi/create/content/fluids/FluidPropagator.class"
FLOW_CLS = "com/simibubi/create/content/fluids/FlowSource$FluidHandler.class"
HELPER_CLS = "com/simibubi/create/content/fluids/OalgoCreateBlockFluidCap.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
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
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CreateBlockFluidCapPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String PROP = "com/simibubi/create/content/fluids/FluidPropagator";
    static final String FLOW = "com/simibubi/create/content/fluids/FlowSource$FluidHandler";
    static final String HELPER = "com/simibubi/create/content/fluids/OalgoCreateBlockFluidCap";
    static final String ICAP_PROV = "com/simibubi/create/foundation/ICapabilityProvider";
    static final String BLOCK_FACE = "net/createmod/catnip/api/math/BlockFace";

    static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String CAP_FLUID = "net/neoforged/neoforge/capabilities/Capabilities$Fluid";
    static final String BLOCK_CAP = "net/neoforged/neoforge/capabilities/BlockCapability";
    static final String SUPPLIER = "java/util/function/Supplier";

    static final String MARKER = "oalgo$createBlockFluidCap26";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: CreateBlockFluidCapPatcher <check|apply> <FluidPropagator.class> <FlowSource$FluidHandler.class> <OalgoCreateBlockFluidCap.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path pProp = Path.of(args[1]);
        Path pFlow = Path.of(args[2]);
        Path pHelper = Path.of(args[3]);

        byte[] bProp = Files.readAllBytes(pProp);
        byte[] bFlow = Files.readAllBytes(pFlow);
        ClassNode cProp = readClass(bProp);
        ClassNode cFlow = readClass(bFlow);

        if (!validatePreconditions(cProp, cFlow)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean patched =
                findField(cProp, MARKER, "Z") != null
                && findField(cFlow, MARKER, "Z") != null
                && Files.exists(pHelper);

        if ("check".equals(mode)) {
            System.exit(patched ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (patched) {
                System.exit(RC_OK);
            }
            patchPropagator(cProp);
            patchFlowSource(cFlow);
            byte[] outHelper = buildHelperClass();
            verifyClassBytes(outHelper);

            Files.write(pProp, writeAndVerify(bProp, cProp));
            Files.write(pFlow, writeAndVerify(bFlow, cFlow));
            Files.write(pHelper, outHelper);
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

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean validatePreconditions(ClassNode cProp, ClassNode cFlow) {
        if (!PROP.equals(cProp.name)
                || findMethod(cProp, "hasFluidCapability", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)Z") == null) {
            System.err.println("Precondition failed on FluidPropagator");
            return false;
        }
        if (!FLOW.equals(cFlow.name)
                || findMethod(cFlow, "manageSource", "(L" + LEVEL + ";L" + BLOCK_ENTITY + ";)V") == null
                || findField(cFlow, "fluidHandlerCache", "L" + ICAP_PROV + ";") == null) {
            System.err.println("Precondition failed on FlowSource$FluidHandler");
            return false;
        }
        return true;
    }

    static void patchPropagator(ClassNode cn) {
        if (findField(cn, MARKER, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
        }
        MethodNode mn = findMethod(cn, "hasFluidCapability", "(L" + BLOCK_GETTER + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lFallbackLevel = new LabelNode();
        LabelNode lBeFalse = new LabelNode();
        LabelNode lLevelFalse = new LabelNode();

        // BlockEntity be = world.getBlockEntity(pos);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, BLOCK_GETTER, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lFallbackLevel));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_ENTITY, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new JumpInsnNode(IFNULL, lFallbackLevel));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_ENTITY, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, CAP_FLUID, "BLOCK", "L" + BLOCK_CAP + ";"));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockPos", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getCapability", "(L" + BLOCK_CAP + ";L" + BLOCK_POS + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(IFNULL, lBeFalse));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lBeFalse);
        il.add(new FrameNode(F_FULL, 4, new Object[] { BLOCK_GETTER, BLOCK_POS, DIRECTION, BLOCK_ENTITY }, 0, new Object[] {}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lFallbackLevel);
        il.add(new FrameNode(F_FULL, 3, new Object[] { BLOCK_GETTER, BLOCK_POS, DIRECTION }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, LEVEL));
        il.add(new JumpInsnNode(IFEQ, lLevelFalse));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, LEVEL));
        il.add(new FieldInsnNode(GETSTATIC, CAP_FLUID, "BLOCK", "L" + BLOCK_CAP + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getCapability", "(L" + BLOCK_CAP + ";L" + BLOCK_POS + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(IFNULL, lLevelFalse));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lLevelFalse);
        il.add(new FrameNode(F_FULL, 3, new Object[] { BLOCK_GETTER, BLOCK_POS, DIRECTION }, 0, new Object[] {}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
    }

    static void patchFlowSource(ClassNode cn) {
        if (findField(cn, MARKER, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
        }
        MethodNode mn = findMethod(cn, "manageSource", "(L" + LEVEL + ";L" + BLOCK_ENTITY + ";)V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in FlowSource$FluidHandler.manageSource");
        }
        LabelNode lSkip = new LabelNode();
        InsnList tail = new InsnList();
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new FieldInsnNode(GETFIELD, FLOW, "fluidHandlerCache", "L" + ICAP_PROV + ";"));
        tail.add(new JumpInsnNode(IFNONNULL, lSkip));
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new VarInsnNode(ALOAD, 1));
        tail.add(new VarInsnNode(ALOAD, 0));
        tail.add(new FieldInsnNode(GETFIELD, FLOW, "location", "L" + BLOCK_FACE + ";"));
        tail.add(new MethodInsnNode(INVOKESTATIC, HELPER, "create", "(L" + LEVEL + ";L" + BLOCK_FACE + ";)L" + ICAP_PROV + ";", false));
        tail.add(new FieldInsnNode(PUTFIELD, FLOW, "fluidHandlerCache", "L" + ICAP_PROV + ";"));
        tail.add(lSkip);
        tail.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(ret, tail);
    }

    static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(SUPPLIER);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "level", "L" + LEVEL + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "pos", "L" + BLOCK_POS + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "side", "L" + DIRECTION + ";", null, null));

        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, HELPER, "level", "L" + LEVEL + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 2));
        init.instructions.add(new FieldInsnNode(PUTFIELD, HELPER, "pos", "L" + BLOCK_POS + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 3));
        init.instructions.add(new FieldInsnNode(PUTFIELD, HELPER, "side", "L" + DIRECTION + ";"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // public Object get()
        MethodNode get = new MethodNode(ACC_PUBLIC, "get", "()Ljava/lang/Object;", null, null);
        {
            InsnList il = get.instructions;
            LabelNode lRetNull = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HELPER, "level", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HELPER, "pos", "L" + BLOCK_POS + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HELPER, "level", "L" + LEVEL + ";"));
            il.add(new FieldInsnNode(GETSTATIC, CAP_FLUID, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HELPER, "pos", "L" + BLOCK_POS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HELPER, "side", "L" + DIRECTION + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getCapability", "(L" + BLOCK_CAP + ";L" + BLOCK_POS + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(ARETURN));
            il.add(lRetNull);
            il.add(new FrameNode(F_NEW, 1, new Object[] { HELPER }, 0, new Object[] {}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(get);

        // public static ICapabilityProvider create(Level level, BlockFace location)
        // locals: 0=level, 1=location, 2=pos, 3=side
        MethodNode create = new MethodNode(ACC_PUBLIC | ACC_STATIC, "create", "(L" + LEVEL + ";L" + BLOCK_FACE + ";)L" + ICAP_PROV + ";", null, null);
        {
            InsnList il = create.instructions;
            LabelNode lRetNull = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_FACE, "getConnectedPos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetNull));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_FACE, "getOppositeFace", "()L" + DIRECTION + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, CAP_FLUID, "BLOCK", "L" + BLOCK_CAP + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getCapability", "(L" + BLOCK_CAP + ";L" + BLOCK_POS + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new JumpInsnNode(IFNULL, lRetNull));
            il.add(new TypeInsnNode(NEW, HELPER));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, HELPER, "<init>", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)V", false));
            il.add(new MethodInsnNode(INVOKESTATIC, ICAP_PROV, "of", "(L" + SUPPLIER + ";)L" + ICAP_PROV + ";", true));
            il.add(new InsnNode(ARETURN));
            il.add(lRetNull);
            il.add(new FrameNode(F_NEW, 2, new Object[] { LEVEL, BLOCK_FACE }, 0, new Object[] {}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(create);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out);
        return out;
    }

    static void verifyClassBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + vcn.name);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            String key = mn.name + mn.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + vcn.name);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    javac = find_java_tool("javac")
    src = work_dir / "CreateBlockFluidCapPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    cmd = [javac, "--release", "21", "-cp", asm_cp, str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(f"[ERROR] javac failed:\n{res.stdout}\n{res.stderr}\n")
        sys.exit(2)
    return work_dir


def resolve_jar(path_arg: str) -> pathlib.Path:
    p = pathlib.Path(path_arg)
    if p.is_dir():
        cand = p / "Create-Suite-26.4.jar"
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"Create-Suite-26.4.jar not found in {p}")
    if not p.is_file():
        raise FileNotFoundError(f"JAR not found: {p}")
    return p


def rewrite_jar(jar_path: pathlib.Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[bytes, int]] = {}
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in updates:
                entries[name] = (updates[name], zipfile.ZIP_DEFLATED)
                continue
            data = zin.read(name)
            compress = (
                zipfile.ZIP_STORED
                if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                or info.compress_type == zipfile.ZIP_STORED
                else zipfile.ZIP_DEFLATED
            )
            entries[name] = (data, compress)
        for name, data in updates.items():
            if name not in entries:
                entries[name] = (data, zipfile.ZIP_DEFLATED)

    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                data, compress = entries[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = compress
                zi.external_attr = 0o100644 << 16
                if compress == zipfile.ZIP_DEFLATED:
                    zout.writestr(zi, data, compress_type=compress, compresslevel=DEFLATE_LEVEL)
                else:
                    zout.writestr(zi, data, compress_type=compress)
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied")
    group.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    args = ap.parse_args()

    mode = "check" if args.check else "apply"
    jar_path = resolve_jar(args.check or args.apply)
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="create_block_fluid_cap_") as td:
        work = pathlib.Path(td)
        compile_java_patcher(work, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (PROP_CLS, FLOW_CLS):
                if req not in names:
                    sys.stderr.write(f"[ERROR] Missing {req} in {jar_path}\n")
                    return 2
            p_prop = work / "FluidPropagator.class"
            p_flow = work / "FlowSource_FluidHandler.class"
            p_helper = work / "OalgoCreateBlockFluidCap.class"
            p_prop.write_bytes(zf.read(PROP_CLS))
            p_flow.write_bytes(zf.read(FLOW_CLS))
            if HELPER_CLS in names:
                p_helper.write_bytes(zf.read(HELPER_CLS))

        java = find_java_tool("java")
        cp = f"{work}{os.pathsep}{asm_cp}"
        cmd = [java, "-cp", cp, "CreateBlockFluidCapPatcher", mode, str(p_prop), str(p_flow), str(p_helper)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if mode == "check":
            return res.returncode
        if res.returncode != 0:
            return res.returncode

        before_sha = sha256_file(jar_path)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            old_prop = zf.read(PROP_CLS)
            old_flow = zf.read(FLOW_CLS)
            old_helper = zf.read(HELPER_CLS) if HELPER_CLS in names else None
        new_prop = p_prop.read_bytes()
        new_flow = p_flow.read_bytes()
        new_helper = p_helper.read_bytes()
        if old_prop == new_prop and old_flow == new_flow and old_helper == new_helper:
            print(f"[OK] {jar_path.name} already patched (sha256={before_sha[:12]})")
            return 0

        rewrite_jar(jar_path, {
            PROP_CLS: new_prop,
            FLOW_CLS: new_flow,
            HELPER_CLS: new_helper,
        })
        after_sha = sha256_file(jar_path)
        print(f"[PATCHED] {jar_path.name} (sha256={before_sha[:12]} -> {after_sha[:12]})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
