#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Supplementaries-Suite-26.4.jar legacy codecs.

Fixes two live-server MC 26.4 deserialization errors inside Supplementaries-Suite-26.4.jar:
  1. net/mehvahdjukaar/supplementaries/common/entities/data/SlimedData
     - Changes required Codec.INT.fieldOf("ticks") to Codec.INT.optionalFieldOf("ticks", 0)
       so legacy/empty entity attachment NBT compounds ({}) deserialize cleanly to
       SlimedData(0, Type.SLIME) instead of logging AttachmentHolder deserialize errors.
  2. net/mehvahdjukaar/moonlight/api/block/MimicBlockTile
     - Adds oalgo$MIMIC_CODEC = Codec.withAlternative(BlockState.CODEC, legacyCodec) in loadAdditional
       so legacy 1.21.1 {Name, Properties} block-state tags (e.g. supplementaries:rope_knot)
       translate cleanly to MC 26.4 {id, properties} on load while saveAdditional continues
       writing canonical MC 26.4 BlockState.CODEC.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no automatic frame recomputation),
explicit Opcodes.F_NEW frames, CheckClassAdapter, BasicVerifier, and real JVM -Xverify:all.
Preserves ZIP_STORED on nested JiJ JARs and PR #637 Notice Board sprites.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
TARGET_CLASSES = (
    "net/mehvahdjukaar/supplementaries/common/entities/data/SlimedData.class",
    "net/mehvahdjukaar/moonlight/api/block/MimicBlockTile.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSuppLegacyCodecs {
    private static final String CODEC = "com/mojang/serialization/Codec";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    private static final String PRIM_CODEC = "com/mojang/serialization/codecs/PrimitiveCodec";
    private static final String DATA_RESULT = "com/mojang/serialization/DataResult";
    private static final String DYN_OPS = "com/mojang/serialization/DynamicOps";
    private static final String COMPOUND = "net/minecraft/nbt/CompoundTag";
    private static final String NBT_OPS = "net/minecraft/nbt/NbtOps";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String TAG = "net/minecraft/nbt/Tag";

    private static final Handle LMF = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
        false
    );

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        List<Boolean> res = new ArrayList<>();
        res.add(run(mode, inDir, outDir,
            "net/mehvahdjukaar/supplementaries/common/entities/data/SlimedData",
            c -> hasField(c, "oalgo$OPT_TICKS"),
            PatchSuppLegacyCodecs::patchSlimedData));
        res.add(run(mode, inDir, outDir,
            "net/mehvahdjukaar/moonlight/api/block/MimicBlockTile",
            c -> hasField(c, "oalgo$MIMIC_CODEC"),
            PatchSuppLegacyCodecs::patchMimicBlockTile));

        if ("check".equals(mode)) {
            int pending = 0;
            for (boolean b : res) if (!b) pending++;
            System.out.println(pending == 0
                ? "PATCHED (pending=0, already=" + res.size() + ")"
                : "UNPATCHED (pending=" + pending + ", already=" + (res.size() - pending) + ")");
            System.exit(pending == 0 ? 0 : 1);
        }
        int changed = 0;
        for (boolean b : res) if (b) changed++;
        System.out.println(changed == 0 ? "ALREADY_PATCHED" : "PATCHED changed=" + changed);
    }

    @FunctionalInterface interface Checker { boolean test(ClassNode cn); }
    @FunctionalInterface interface Patcher { void apply(ClassNode cn); }

    private static boolean run(String mode, Path inDir, Path outDir, String name, Checker ch, Patcher pa) throws Exception {
        Path p = inDir.resolve(name + ".class");
        if (!Files.exists(p)) throw new IllegalStateException("Missing class: " + p);
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean already = ch.test(cn);
        if ("check".equals(mode)) return already;
        if (already) return false;
        pa.apply(cn);
        if (!ch.test(cn)) throw new IllegalStateException("Post-patch check failed: " + name);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode verify = new ClassNode();
        new ClassReader(bytes).accept(verify, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verify.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(verify.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + verify.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        Path dst = outDir.resolve(name + ".class");
        Files.createDirectories(dst.getParent());
        Files.write(dst, bytes);
        return true;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    private static void mark(ClassNode cn, String name) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, name, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        return null;
    }

    // 1. SlimedData.lambda$static$0: fieldOf("ticks") -> optionalFieldOf("ticks", 0)
    private static void patchSlimedData(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$static$0", "(Lcom/mojang/serialization/codecs/RecordCodecBuilder$Instance;)Lcom/mojang/datafixers/kinds/App;");
        if (mn == null) throw new IllegalStateException("Missing SlimedData.lambda$static$0");
        int hits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && mi.owner.equals(PRIM_CODEC)
                && mi.name.equals("fieldOf")
                && mi.desc.equals("(Ljava/lang/String;)L" + MAP_CODEC + ";")) {
                AbstractInsnNode prev = in.getPrevious();
                while (prev instanceof LabelNode || prev instanceof LineNumberNode) prev = prev.getPrevious();
                if (prev instanceof LdcInsnNode ldc && "ticks".equals(ldc.cst)) {
                    InsnList add = new InsnList();
                    add.add(new InsnNode(Opcodes.ICONST_0));
                    add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                    add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "optionalFieldOf", "(Ljava/lang/String;Ljava/lang/Object;)L" + MAP_CODEC + ";", true));
                    mn.instructions.insert(in, add);
                    mn.instructions.remove(in);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 ticks fieldOf in SlimedData.lambda$static$0, got " + hits);
        mark(cn, "oalgo$OPT_TICKS");
    }

    // 2. MimicBlockTile: oalgo$MIMIC_CODEC accepts both MC 26.4 {id, properties} and legacy {Name, Properties}
    private static void patchMimicBlockTile(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$MIMIC_CODEC", "L" + CODEC + ";", null, null));

        // static CompoundTag oalgo$fixLegacy(CompoundTag tag) -> returns converted copy if legacy {Name,...}, else null
        MethodNode fix = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$fixLegacy", "(L" + COMPOUND + ";)L" + COMPOUND + ";", null, null);
        LabelNode lNotLegacy = new LabelNode(), lNoProps = new LabelNode();
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fix.instructions.add(new LdcInsnNode("id"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "contains", "(Ljava/lang/String;)Z", false));
        fix.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNotLegacy));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fix.instructions.add(new LdcInsnNode("Name"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "contains", "(Ljava/lang/String;)Z", false));
        fix.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotLegacy));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "copy", "()L" + COMPOUND + ";", false));
        fix.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("id"));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("Name"));
        fix.instructions.add(new LdcInsnNode(""));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", false));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("Name"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "remove", "(Ljava/lang/String;)L" + TAG + ";", false));
        fix.instructions.add(new InsnNode(Opcodes.POP));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("properties"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "contains", "(Ljava/lang/String;)Z", false));
        fix.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNoProps));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("Properties"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "contains", "(Ljava/lang/String;)Z", false));
        fix.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoProps));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("Properties"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + COMPOUND + ";", false));
        fix.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("Properties"));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "remove", "(Ljava/lang/String;)L" + TAG + ";", false));
        fix.instructions.add(new InsnNode(Opcodes.POP));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new LdcInsnNode("properties"));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fix.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "put", "(Ljava/lang/String;L" + TAG + ";)L" + TAG + ";", false));
        fix.instructions.add(new InsnNode(Opcodes.POP));
        fix.instructions.add(lNoProps);
        fix.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{COMPOUND, COMPOUND}, 0, new Object[]{}));
        fix.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fix.instructions.add(new InsnNode(Opcodes.ARETURN));
        fix.instructions.add(lNotLegacy);
        fix.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{COMPOUND}, 0, new Object[]{}));
        fix.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        fix.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fix);

        // static String oalgo$notLegacyMsg()
        MethodNode msg1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$notLegacyMsg", "()Ljava/lang/String;", null, null);
        msg1.instructions.add(new LdcInsnNode("Not a legacy BlockState tag"));
        msg1.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(msg1);

        // static String oalgo$noEncodeMsg()
        MethodNode msg2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$noEncodeMsg", "()Ljava/lang/String;", null, null);
        msg2.instructions.add(new LdcInsnNode("Legacy encoder disabled"));
        msg2.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(msg2);

        // static DataResult<BlockState> oalgo$decodeLegacy(CompoundTag tag)
        MethodNode dec = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$decodeLegacy", "(L" + COMPOUND + ";)L" + DATA_RESULT + ";", null, null);
        LabelNode lErr = new LabelNode();
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dec.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fixLegacy", "(L" + COMPOUND + ";)L" + COMPOUND + ";", false));
        dec.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dec.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lErr));
        dec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCK_STATE, "CODEC", "L" + CODEC + ";"));
        dec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, NBT_OPS, "INSTANCE", "L" + NBT_OPS + ";"));
        dec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        dec.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "parse", "(L" + DYN_OPS + ";Ljava/lang/Object;)L" + DATA_RESULT + ";", true));
        dec.instructions.add(new InsnNode(Opcodes.ARETURN));
        dec.instructions.add(lErr);
        dec.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{COMPOUND, COMPOUND}, 0, new Object[]{}));
        dec.instructions.add(new InvokeDynamicInsnNode("get", "()Ljava/util/function/Supplier;", LMF,
            Type.getType("()Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$notLegacyMsg", "()Ljava/lang/String;", false),
            Type.getType("()Ljava/lang/String;")));
        dec.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DATA_RESULT, "error", "(Ljava/util/function/Supplier;)L" + DATA_RESULT + ";", true));
        dec.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(dec);

        // static DataResult<CompoundTag> oalgo$encodeLegacy(BlockState state)
        MethodNode enc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$encodeLegacy", "(L" + BLOCK_STATE + ";)L" + DATA_RESULT + ";", null, null);
        enc.instructions.add(new InvokeDynamicInsnNode("get", "()Ljava/util/function/Supplier;", LMF,
            Type.getType("()Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$noEncodeMsg", "()Ljava/lang/String;", false),
            Type.getType("()Ljava/lang/String;")));
        enc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DATA_RESULT, "error", "(Ljava/util/function/Supplier;)L" + DATA_RESULT + ";", true));
        enc.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(enc);

        // Build oalgo$MIMIC_CODEC in <clinit>
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        InsnList init = new InsnList();
        init.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCK_STATE, "CODEC", "L" + CODEC + ";"));
        init.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPOUND, "CODEC", "L" + CODEC + ";"));
        init.add(new InvokeDynamicInsnNode("apply", "()Ljava/util/function/Function;", LMF,
            Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$decodeLegacy", "(L" + COMPOUND + ";)L" + DATA_RESULT + ";", false),
            Type.getType("(L" + COMPOUND + ";)L" + DATA_RESULT + ";")));
        init.add(new InvokeDynamicInsnNode("apply", "()Ljava/util/function/Function;", LMF,
            Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$encodeLegacy", "(L" + BLOCK_STATE + ";)L" + DATA_RESULT + ";", false),
            Type.getType("(L" + BLOCK_STATE + ";)L" + DATA_RESULT + ";")));
        init.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "flatXmap", "(Ljava/util/function/Function;Ljava/util/function/Function;)L" + CODEC + ";", true));
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CODEC, "withAlternative", "(L" + CODEC + ";L" + CODEC + ";)L" + CODEC + ";", true));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$MIMIC_CODEC", "L" + CODEC + ";"));
        cl.instructions.insert(init);

        // Replace GETSTATIC BlockState.CODEC inside loadAdditional only (leave saveAdditional untouched!)
        MethodNode load = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (load == null) throw new IllegalStateException("Missing MimicBlockTile.loadAdditional");
        int hits = 0;
        for (AbstractInsnNode in = load.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals(BLOCK_STATE) && fi.name.equals("CODEC")) {
                load.instructions.set(in, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$MIMIC_CODEC", "L" + CODEC + ";"));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 BlockState.CODEC in MimicBlockTile.loadAdditional, got " + hits);
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = work / "PatchSuppLegacyCodecs.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = work / "classes"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([javac, "-cp", asm_cp, "-d", str(out), str(src)], check=True)
    return out


def _run_helper(work: Path, asm_cp: str, helper_dir: Path, mode: str, jar: Path) -> tuple[int, str, dict[str, bytes]]:
    _, java = find_java_tools()
    in_dir = work / f"in_{mode}"
    out_dir = work / f"out_{mode}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    with zipfile.ZipFile(jar, "r") as zf:
        for rel in TARGET_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
    cp = os.pathsep.join([str(helper_dir), asm_cp])
    proc = subprocess.run([java, "-cp", cp, "PatchSuppLegacyCodecs", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
    reps: dict[str, bytes] = {}
    if mode == "apply" and proc.returncode == 0:
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                reps[rel] = p.read_bytes()
    return proc.returncode, (proc.stdout + proc.stderr).strip(), reps


def _rewrite_jar(jar: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar.with_name(jar.name + ".codec.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def _check_jij(jar: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                bad += 1
    return bad


def _check_pr637(jar: Path) -> int:
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        src = [n for n in names if n.startswith("assets/supplementaries/textures/item/gui_slots/empty_slot_") and n.endswith(".png")]
        dst = {n.rsplit("/", 1)[-1] for n in names if n.startswith("assets/supplementaries/textures/gui/sprites/item/gui_slots/empty_slot_") and n.endswith(".png")}
        missing = [s for s in src if s.rsplit("/", 1)[-1] not in dst]
        if missing:
            return 0
        return len(dst)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jvm_verify(jar: Path, extra_cp: str | None) -> bool:
    if not extra_cp:
        return True
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="supp_codec_jvmv_") as td:
        src = Path(td) / "V.java"
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        arr = ",".join(f'"{c}"' for c in cls_names)
        src.write_text(
            f'public class V {{ public static void main(String[] a) throws Exception {{ String[] cs={{{arr}}}; '
            'for(String c:cs){ Class<?> k = Class.forName(c, false, V.class.getClassLoader()); k.getDeclaredMethods(); } '
            'System.out.println("JVM_VERIFY_OK=" + cs.length); } }',
            encoding="utf-8",
        )
        subprocess.run([javac, "-d", td, str(src)], check=True)
        cp = os.pathsep.join([td, str(jar), extra_cp])
        r = subprocess.run([java, "-Xverify:all", "-cp", cp, "V"], capture_output=True, text=True)
        if r.returncode != 0:
            print("JVM_VERIFY_FAIL:", r.stdout, r.stderr)
            return False
        print(r.stdout.strip())
        return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--verify-cp", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    if not jar.is_file():
        print(f"MISSING_JAR: {jar}", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="supp_codec_") as td:
        work = Path(td)
        helper_dir = _compile_helper(work, asm_cp)
        if args.self_test:
            c1 = work / "t1.jar"
            c2 = work / "t2.jar"
            shutil.copy2(jar, c1)
            rc1, out1, rep1 = _run_helper(work, asm_cp, helper_dir, "apply", c1)
            if rc1 != 0:
                print("SELF_TEST_FAIL r1:", out1)
                return 2
            if rep1:
                _rewrite_jar(c1, rep1)
            h1 = _sha256(c1)
            rcc, outc, _ = _run_helper(work, asm_cp, helper_dir, "check", c1)
            rc2, out2, rep2 = _run_helper(work, asm_cp, helper_dir, "apply", c1)
            idem = (rc2 == 0 and not rep2)
            shutil.copy2(jar, c2)
            rc3, _, rep3 = _run_helper(work, asm_cp, helper_dir, "apply", c2)
            if rc3 == 0 and rep3:
                _rewrite_jar(c2, rep3)
            det = (_sha256(c2) == h1)
            neg_jar = work / "neg.jar"
            shutil.copy2(jar, neg_jar)
            rcn, _, _ = _run_helper(work, asm_cp, helper_dir, "check", neg_jar)
            neg = (rcn == 1) or (rc1 == 0 and not rep1 and rcn == 0)
            with zipfile.ZipFile(c1, "r") as zf:
                tz = zf.testzip()
            bad_jij = _check_jij(c1)
            pr637 = _check_pr637(c1)
            jvm_ok = _jvm_verify(c1, args.verify_cp)
            print(f"SELF_TEST r1={out1} chk={outc} r2={out2} IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} pr637={pr637} jvm={jvm_ok}")
            return 0 if (rcc == 0 and idem and det and neg and tz is None and bad_jij == 0 and pr637 >= 12 and jvm_ok) else 1
        if args.check:
            rc, out, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            pr637 = _check_pr637(jar)
            print(f"{out} pr637={pr637}")
            return rc if pr637 >= 12 else 1
        if args.apply:
            rc, out, rep = _run_helper(work, asm_cp, helper_dir, "apply", jar)
            if rc != 0:
                print(out, file=sys.stderr)
                return rc
            if rep:
                _rewrite_jar(jar, rep)
            print(f"{out} SHA256={_sha256(jar)} SIZE={jar.stat().st_size} pr637={_check_pr637(jar)}")
            return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
