#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Powah-26.4.0-alpha.jar.

Fixes a server-crashing ClassCastException in
`owmii.powah.lib.block.PowahBaseBlock.lambda$getTicker$0`:

  java.lang.ClassCastException: class owmii.powah.block.reactor.ReactorPartBlockEntity
      cannot be cast to class owmii.powah.lib.block.PowahBaseTickingBlockEntity
    at owmii.powah.lib.block.PowahBaseBlock.lambda$getTicker$0(PowahBaseBlock.java:332)

Root cause:
  `PowahBaseBlock.getTicker(Level, BlockState, BlockEntityType)` checks whether
  `this.newBlockEntity(BlockPos.ZERO, state)` is an instance of
  `PowahBaseTickingBlockEntity`, and returns `lambda$getTicker$0`, which blindly
  casts the live `BlockEntity` at `(pos)` to `PowahBaseTickingBlockEntity` without
  an `instanceof` guard. If a blockstate changes in-place without recreating its
  `BlockEntity` (for example replacing `powah:reactor_nitro[core=false]` directly
  with `powah:reactor_nitro[core=true]`, which reuses the existing
  `ReactorPartBlockEntity` instead of creating `ReactorBlockEntity`), or after
  world corruption / migration desync, the server tick thread crashes every tick.

Fix:
  Guards `lambda$getTicker$0` with `if (be instanceof PowahBaseTickingBlockEntity t) t.tick();`
  (also safely ignores `null`), adds marker `oalgo$tickerCastGuarded()Z`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, explicit `F_NEW` frames,
`ClassWriter.COMPUTE_MAXS` — never `COMPUTE_FRAMES` — plus `CheckClassAdapter`
and `BasicVerifier`). Preserves nested JARs (`ZIP_STORED`), entry order, dates,
and attributes.

Usage:
  python port/tools/patch_w2_powah_ticker_cast_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w2_powah_ticker_cast_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w2_powah_ticker_cast_26_4.py --self-test <jar>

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

JAR_NAME = "Powah-26.4.0-alpha.jar"
TARGET_CLASS = "owmii/powah/lib/block/PowahBaseBlock.class"

JAVA_SRC = r"""
import java.lang.reflect.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchPowahTickerCast {
    static final String OWNER = "owmii/powah/lib/block/PowahBaseBlock";
    static final String TICKING_BE = "owmii/powah/lib/block/PowahBaseTickingBlockEntity";
    static final String LAMBDA_NAME = "lambda$getTicker$0";
    static final String LAMBDA_DESC =
        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
        + "Lnet/minecraft/world/level/block/state/BlockState;"
        + "Lnet/minecraft/world/level/block/entity/BlockEntity;)V";
    static final String MARKER_NAME = "oalgo$tickerCastGuarded";
    static final String MARKER_DESC = "()Z";

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean isPatched(ClassNode cn) {
        return findMethod(cn, MARKER_NAME, MARKER_DESC) != null;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checkCn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkCn, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkCn.methods) {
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

    static void patchClass(ClassNode cn) {
        MethodNode mn = findMethod(cn, LAMBDA_NAME, LAMBDA_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing " + LAMBDA_NAME + LAMBDA_DESC + " in " + cn.name);
        }
        // Verify original body contains the expected unguarded checkcast + tick() call.
        boolean hasCast = false;
        boolean hasTick = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(TICKING_BE)) {
                hasCast = true;
            }
            if (ins instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals(TICKING_BE) && mi.name.equals("tick") && mi.desc.equals("()V")) {
                hasTick = true;
            }
        }
        if (!hasCast || !hasTick) {
            throw new IllegalStateException(
                "PRECONDITION_FAIL in " + cn.name + "#" + LAMBDA_NAME
                + " hasCast=" + hasCast + " hasTick=" + hasTick);
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode lEnd = new LabelNode();

        // if (be instanceof PowahBaseTickingBlockEntity) { ((PowahBaseTickingBlockEntity) be).tick(); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, TICKING_BE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TICKING_BE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TICKING_BE, "tick", "()V", false));
        il.add(lEnd);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{
                "net/minecraft/world/level/Level",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/block/entity/BlockEntity"
            },
            0,
            new Object[]{}
        ));
        il.add(new InsnNode(Opcodes.RETURN));

        MethodNode marker = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_NAME, MARKER_DESC, null, null);
        marker.instructions.add(new InsnNode(Opcodes.ICONST_1));
        marker.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(marker);
    }

    static byte[] makeStubClass(String internalName, String superName, boolean withTick) throws Exception {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, internalName, null, superName, null);
        MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superName, "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);
        if (withTick) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC, "ticked", "I", null, null));
            MethodNode tick = new MethodNode(Opcodes.ACC_PUBLIC, "tick", "()V", null, null);
            tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tick.instructions.add(new InsnNode(Opcodes.DUP));
            tick.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "ticked", "I"));
            tick.instructions.add(new InsnNode(Opcodes.ICONST_1));
            tick.instructions.add(new InsnNode(Opcodes.IADD));
            tick.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, internalName, "ticked", "I"));
            tick.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(tick);
        }
        return writeAndVerify(cn);
    }

    static void runRuntimeTest(byte[] patchedBytes) throws Exception {
        // Extract emitted lambda$getTicker$0 into a minimal standalone class and run it
        // against null, a non-ticking BlockEntity, and a ticking PowahBaseTickingBlockEntity stub.
        ClassNode srcCn = readCn(patchedBytes);
        MethodNode lm = findMethod(srcCn, LAMBDA_NAME, LAMBDA_DESC);
        if (lm == null) throw new IllegalStateException("Missing lambda in patched class");

        ClassNode holder = new ClassNode();
        holder.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "TickerGuardHarness", null, "java/lang/Object", null);
        MethodNode copy = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, LAMBDA_NAME, LAMBDA_DESC, null, null);
        lm.accept(copy);
        copy.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC;
        holder.methods.add(copy);

        Map<String, byte[]> defs = new HashMap<>();
        defs.put("net.minecraft.world.level.Level", makeStubClass("net/minecraft/world/level/Level", "java/lang/Object", false));
        defs.put("net.minecraft.core.BlockPos", makeStubClass("net/minecraft/core/BlockPos", "java/lang/Object", false));
        defs.put("net.minecraft.world.level.block.state.BlockState", makeStubClass("net/minecraft/world/level/block/state/BlockState", "java/lang/Object", false));
        defs.put("net.minecraft.world.level.block.entity.BlockEntity", makeStubClass("net/minecraft/world/level/block/entity/BlockEntity", "java/lang/Object", false));
        defs.put("owmii.powah.lib.block.PowahBaseTickingBlockEntity", makeStubClass(TICKING_BE, "net/minecraft/world/level/block/entity/BlockEntity", true));
        defs.put("TickerGuardHarness", writeAndVerify(holder));

        ClassLoader cl = new ClassLoader(null) {
            @Override
            protected Class<?> findClass(String name) throws ClassNotFoundException {
                byte[] b = defs.get(name);
                if (b == null) throw new ClassNotFoundException(name);
                return defineClass(name, b, 0, b.length);
            }
        };
        Class<?> cLevel = cl.loadClass("net.minecraft.world.level.Level");
        Class<?> cPos = cl.loadClass("net.minecraft.core.BlockPos");
        Class<?> cState = cl.loadClass("net.minecraft.world.level.block.state.BlockState");
        Class<?> cBe = cl.loadClass("net.minecraft.world.level.block.entity.BlockEntity");
        Class<?> cTick = cl.loadClass("owmii.powah.lib.block.PowahBaseTickingBlockEntity");
        Class<?> cH = cl.loadClass("TickerGuardHarness");

        Method m = cH.getMethod(LAMBDA_NAME, cLevel, cPos, cState, cBe);
        Object nonTicking = cBe.getConstructor().newInstance();
        Object ticking = cTick.getConstructor().newInstance();

        m.invoke(null, null, null, null, null);
        m.invoke(null, null, null, null, nonTicking);
        m.invoke(null, null, null, null, ticking);
        m.invoke(null, null, null, null, ticking);
        int ticked = cTick.getField("ticked").getInt(ticking);
        if (ticked != 2) throw new AssertionError("Expected ticked=2, got " + ticked);
        System.out.println("RT_TICKER_TEST=PASS nullOk=true nonTickingOk=true ticked=" + ticked);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("--check".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(args[1])));
            boolean ok = isPatched(cn);
            System.out.println("PowahBaseBlock=" + (ok ? "PATCHED" : "UNPATCHED"));
            System.exit(ok ? 0 : 1);
        }
        if ("--apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] raw = Files.readAllBytes(inPath);
            ClassNode cn = readCn(raw);
            if (isPatched(cn)) {
                Files.write(outPath, raw);
                System.out.println("CHANGED=false");
                return;
            }
            patchClass(cn);
            Files.write(outPath, writeAndVerify(cn));
            System.out.println("CHANGED=true");
            return;
        }
        if ("--rt-test".equals(mode)) {
            runRuntimeTest(Files.readAllBytes(Path.of(args[1])));
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""


def compile_helper(tmp: Path) -> str:
    asm_cp = find_asm_classpath()
    javac, _ = find_java_tools()
    src = tmp / "PatchPowahTickerCast.java"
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
    cls_f = tmp / "chk_base.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls_f.write_bytes(zf.read(TARGET_CLASS))
    return subprocess.run([java_exe, "-cp", cp, "PatchPowahTickerCast", "--check", str(cls_f)]).returncode


def apply_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> bool:
    validate_jar_has_target(jar_path)
    in_f = tmp / "in_base.class"
    out_f = tmp / "out_base.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        in_f.write_bytes(zf.read(TARGET_CLASS))
    res = subprocess.run(
        [java_exe, "-cp", cp, "PatchPowahTickerCast", "--apply", str(in_f), str(out_f)],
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
                    zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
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
        det = (sha1 == sha2)

        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        verify_zip_integrity(copy1)
        bad_jij = verify_nested_jars(copy1)

        rt_f = tmp / "rt_base.class"
        with zipfile.ZipFile(copy1, "r") as zf:
            rt_f.write_bytes(zf.read(TARGET_CLASS))
        rt = subprocess.run(
            [java_exe, "-cp", cp, "PatchPowahTickerCast", "--rt-test", str(rt_f)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        print(rt.stdout.strip())
        print(f"SELF_TEST pre={rc_pre} post={rc_post} IDEM={idem} DET={det} NEG_RC={neg_rc} BAD_JIJ={bad_jij} SHA={sha1}")
        if not (idem and det and neg_rc == 2 and not bad_jij):
            return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", help="Path to Powah-26.4.0-alpha.jar or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    try:
        if args.self_test:
            return self_test(jar_path)
        validate_jar_has_target(jar_path)
        _, java_exe = find_java_tools()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cp = compile_helper(tmp)
            if args.check:
                return check_jar(jar_path, cp, java_exe, tmp)
            apply_jar(jar_path, cp, java_exe, tmp)
            return 0
    except (FileNotFoundError, KeyError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"ERROR: Java tool failed: {exc}", file=sys.stderr)
        if exc.stdout:
            print(exc.stdout, file=sys.stderr)
        if exc.stderr:
            print(exc.stderr, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
