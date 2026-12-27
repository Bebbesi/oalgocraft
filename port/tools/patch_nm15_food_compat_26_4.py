#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Create-Suite-26.4.jar (NM-15 Food/Decor/Compat).

Fixes 2 confirmed bugs in Create-Suite-26.4.jar:
  1. bits_n_bobs :: com/kipti/bnb/content/kinetics/flywheel_bearing/FlywheelBearingBlockEntity.class
     Fixes NullPointerException in `remove()V` when `BlockEntity.setRemoved()` -> `SmartBlockEntity.setRemoved()`
     -> `remove()` is invoked with `this.level == null` (e.g., schematic/ponder/contraption/template teardown):
       - Before: `if (!this.level.isClientSide()) this.disassemble(); super.remove();`
       - After:  `if (this.level != null && !this.level.isClientSide()) this.disassemble(); super.remove();`
     Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
     no COMPUTE_MAXS), explicit `Opcodes.F_FULL` stack frame, `CheckClassAdapter`, and
     `BasicVerifier`.

  2. createnewbeg :: data/createnewbeg/worldgen/structure_set/lighthouse.json
     Fixes 32-bit signed integer overflow in `placement.salt`:
       - Before: `"salt": 5746523485` (> `Integer.MAX_VALUE` = 2147483647), which fails MC 26.4
         `AbstractSpreadingStructurePlacement.placementCodec()` decoding via `ExtraCodecs.NON_NEGATIVE_INT`
         on every world/server load.
       - After:  `"salt": 1451556189` (`5746523485 % 2147483647`, valid non-negative 31-bit int).

Usage:
  python port/tools/patch_nm15_food_compat_26_4.py --check <Create-Suite-26.4.jar | mods_dir>...
  python port/tools/patch_nm15_food_compat_26_4.py --apply <Create-Suite-26.4.jar | mods_dir>...
  python port/tools/patch_nm15_food_compat_26_4.py --self-test <Create-Suite-26.4.jar | mods_dir>...

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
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

CREATE_SUITE_JAR = "Create-Suite-26.4.jar"
FLYWHEEL_BE_ENTRY = "com/kipti/bnb/content/kinetics/flywheel_bearing/FlywheelBearingBlockEntity.class"
LIGHTHOUSE_SS_ENTRY = "data/createnewbeg/worldgen/structure_set/lighthouse.json"
OLD_SALT = 5746523485
NEW_SALT = OLD_SALT % 2147483647  # 1451556189
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchNm15FoodCompat {
    private static final String OWNER = "com/kipti/bnb/content/kinetics/flywheel_bearing/FlywheelBearingBlockEntity";
    private static final String SUPER = "com/simibubi/create/content/kinetics/base/GeneratingKineticBlockEntity";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "Lnet/minecraft/world/level/Level;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchNm15FoodCompat <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("remove".equals(mn.name) && "()V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("ERROR: remove()V not found in " + cn.name);
            System.exit(2);
        }

        boolean alreadyPatched = isPatched(target);
        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] outBytes;
        if (alreadyPatched) {
            outBytes = raw;
            System.out.println("ALREADY_PATCHED");
        } else {
            outBytes = patchClass(raw);
            verifyBytecode(outBytes);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    private static boolean isPatched(MethodNode mn) {
        boolean sawLevelField = false;
        boolean sawNullGuard = false;
        boolean sawIsClientSide = false;
        boolean sawDisassemble = false;
        boolean sawSuperRemove = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode f
                    && f.getOpcode() == Opcodes.GETFIELD
                    && "level".equals(f.name)
                    && LEVEL_DESC.equals(f.desc)) {
                sawLevelField = true;
            } else if (sawLevelField && !sawIsClientSide && insn instanceof JumpInsnNode j) {
                int op = j.getOpcode();
                if (op == Opcodes.IFNULL || op == Opcodes.IFNONNULL) {
                    sawNullGuard = true;
                }
            } else if (insn instanceof MethodInsnNode m) {
                if (LEVEL.equals(m.owner) && "isClientSide".equals(m.name) && "()Z".equals(m.desc)) {
                    sawIsClientSide = true;
                } else if (OWNER.equals(m.owner) && "disassemble".equals(m.name) && "()V".equals(m.desc)) {
                    sawDisassemble = true;
                } else if (SUPER.equals(m.owner) && "remove".equals(m.name) && "()V".equals(m.desc)) {
                    sawSuperRemove = true;
                }
            }
        }
        return sawLevelField && sawNullGuard && sawIsClientSide && sawDisassemble && sawSuperRemove;
    }

    private static byte[] patchClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(0);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                final MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if (!"remove".equals(name) || !"()V".equals(desc)) {
                    return outMv;
                }
                return new MethodVisitor(Opcodes.ASM9, null) {
                    @Override
                    public void visitCode() {
                        outMv.visitCode();
                        Label lStart = new Label();
                        Label lDisassemble = new Label();
                        Label lSuper = new Label();
                        Label lEnd = new Label();

                        outMv.visitLabel(lStart);
                        outMv.visitLineNumber(213, lStart);
                        outMv.visitVarInsn(Opcodes.ALOAD, 0);
                        outMv.visitFieldInsn(Opcodes.GETFIELD, OWNER, "level", LEVEL_DESC);
                        outMv.visitJumpInsn(Opcodes.IFNULL, lSuper);
                        outMv.visitVarInsn(Opcodes.ALOAD, 0);
                        outMv.visitFieldInsn(Opcodes.GETFIELD, OWNER, "level", LEVEL_DESC);
                        outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false);
                        outMv.visitJumpInsn(Opcodes.IFNE, lSuper);

                        outMv.visitLabel(lDisassemble);
                        outMv.visitLineNumber(214, lDisassemble);
                        outMv.visitVarInsn(Opcodes.ALOAD, 0);
                        outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, OWNER, "disassemble", "()V", false);

                        outMv.visitLabel(lSuper);
                        outMv.visitFrame(Opcodes.F_FULL, 1, new Object[] { OWNER }, 0, new Object[0]);
                        outMv.visitLineNumber(215, lSuper);
                        outMv.visitVarInsn(Opcodes.ALOAD, 0);
                        outMv.visitMethodInsn(Opcodes.INVOKESPECIAL, SUPER, "remove", "()V", false);

                        outMv.visitLabel(lEnd);
                        outMv.visitLineNumber(216, lEnd);
                        outMv.visitInsn(Opcodes.RETURN);

                        outMv.visitLocalVariable("this", "L" + OWNER + ";", null, lStart, lEnd, 0);
                        outMv.visitMaxs(1, 1);
                        outMv.visitEnd();
                    }
                };
            }
        };
        cr.accept(cv, ClassReader.EXPAND_FRAMES);
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
            if ("remove".equals(mn.name) && "()V".equals(mn.desc) && !isPatched(mn)) {
                throw new IllegalStateException("Post-patch verification returned false");
            }
        }
    }
}
"""


def _resolve_targets(paths: list[Path]) -> list[Path]:
    resolved: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        if p.is_dir():
            cand = p / CREATE_SUITE_JAR
            if not cand.is_file():
                raise FileNotFoundError(f"Missing {CREATE_SUITE_JAR} in directory: {p}")
            rp = cand.resolve()
        elif p.is_file():
            rp = p.resolve()
        else:
            raise FileNotFoundError(f"Target path does not exist: {p}")
        if rp not in seen:
            seen.add(rp)
            resolved.append(rp)
    return resolved


def _find_asm_cp() -> str:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        return env_cp
    return find_asm_classpath()


def _compile_java_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchNm15FoodCompat.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [str(javac), "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp


def _run_class_op(mode: str, raw_class: bytes, tmp: Path, java: Path, asm_cp: str) -> tuple[int, bytes, str]:
    in_f = tmp / "in.class"
    out_f = tmp / "out.class"
    if out_f.exists():
        out_f.unlink()
    in_f.write_bytes(raw_class)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchNm15FoodCompat", mode, str(in_f), str(out_f)],
        capture_output=True,
        text=True,
        check=False,
    )
    out_bytes = out_f.read_bytes() if out_f.exists() else b""
    return res.returncode, out_bytes, (res.stdout + res.stderr).strip()


def _inspect_lighthouse_json(raw: bytes) -> tuple[str, bytes | None]:
    data = json.loads(raw.decode("utf-8"))
    placement = data.get("placement")
    if not isinstance(placement, dict) or "salt" not in placement:
        raise RuntimeError(f"{LIGHTHOUSE_SS_ENTRY}: missing placement.salt")
    salt = placement["salt"]
    if not isinstance(salt, int) or isinstance(salt, bool):
        raise RuntimeError(f"{LIGHTHOUSE_SS_ENTRY}: unexpected salt type: {salt!r}")
    if 0 <= salt <= 2147483647:
        return "PATCHED", None
    if salt != OLD_SALT:
        raise RuntimeError(f"{LIGHTHOUSE_SS_ENTRY}: unexpected out-of-range salt {salt}")
    placement["salt"] = NEW_SALT
    new_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return "UNPATCHED", new_bytes


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".nm15tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    name = zi.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise RuntimeError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    replaced = name in replacements
                    data = replacements[name] if replaced else zin.read(name)
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME if replaced else zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.internal_attr = zi.internal_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.extra = b"" if replaced else zi.extra
                    if zi.is_dir() or zi.compress_type == zipfile.ZIP_STORED or name.endswith(".jar"):
                        out_zi.compress_type = zipfile.ZIP_STORED
                        out_zi.file_size = len(data)
                        out_zi.compress_size = len(data)
                        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def check_jar(jar_path: Path, tmp: Path, java: Path, asm_cp: str) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if FLYWHEEL_BE_ENTRY not in names:
            raise RuntimeError(f"{jar_path.name}: missing {FLYWHEEL_BE_ENTRY}")
        if LIGHTHOUSE_SS_ENTRY not in names:
            raise RuntimeError(f"{jar_path.name}: missing {LIGHTHOUSE_SS_ENTRY}")
        cls_raw = zf.read(FLYWHEEL_BE_ENTRY)
        lh_raw = zf.read(LIGHTHOUSE_SS_ENTRY)

    rc, _, msg = _run_class_op("check", cls_raw, tmp, java, asm_cp)
    if rc not in (0, 1):
        raise RuntimeError(f"{jar_path.name}: ASM check failed (rc={rc}): {msg}")
    be_ok = rc == 0

    lh_state, _ = _inspect_lighthouse_json(lh_raw)
    lh_ok = lh_state == "PATCHED"

    all_ok = be_ok and lh_ok
    summary = (
        f"{jar_path.name}: {'PATCHED' if all_ok else 'UNPATCHED'} "
        f"[flywheel_be_remove={'OK' if be_ok else 'NEEDS_PATCH'}, "
        f"createnewbeg_lighthouse_salt={'OK' if lh_ok else 'NEEDS_PATCH'}]"
    )
    return all_ok, summary


def apply_jar(jar_path: Path, tmp: Path, java: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if FLYWHEEL_BE_ENTRY not in names:
            raise RuntimeError(f"{jar_path.name}: missing {FLYWHEEL_BE_ENTRY}")
        if LIGHTHOUSE_SS_ENTRY not in names:
            raise RuntimeError(f"{jar_path.name}: missing {LIGHTHOUSE_SS_ENTRY}")
        cls_raw = zf.read(FLYWHEEL_BE_ENTRY)
        lh_raw = zf.read(LIGHTHOUSE_SS_ENTRY)

    replacements: dict[str, bytes] = {}
    rc, cls_out, msg = _run_class_op("apply", cls_raw, tmp, java, asm_cp)
    if rc != 0:
        raise RuntimeError(f"{jar_path.name}: ASM apply failed (rc={rc}): {msg}")
    if msg == "PATCHED_OK":
        replacements[FLYWHEEL_BE_ENTRY] = cls_out

    lh_state, lh_out = _inspect_lighthouse_json(lh_raw)
    if lh_state == "UNPATCHED" and lh_out is not None:
        replacements[LIGHTHOUSE_SS_ENTRY] = lh_out

    if not replacements:
        return f"{jar_path.name}: ALREADY_PATCHED sha256={sha256_file(jar_path)}"

    _rewrite_jar(jar_path, replacements)
    ok, _ = check_jar(jar_path, tmp, java, asm_cp)
    if not ok:
        raise RuntimeError(f"{jar_path.name}: post-apply check failed")
    return (
        f"{jar_path.name}: PATCHED_OK "
        f"entries={sorted(replacements.keys())} sha256={sha256_file(jar_path)}"
    )


def self_test(targets: list[Path], tmp: Path, java: Path, asm_cp: str) -> None:
    with tempfile.TemporaryDirectory(prefix="nm15_fc_st_") as td:
        wd = Path(td)
        for src in targets:
            copy_a = wd / ("a_" + src.name)
            copy_b = wd / ("b_" + src.name)
            shutil.copy2(src, copy_a)
            shutil.copy2(src, copy_b)

            pre_ok, pre_msg = check_jar(copy_a, tmp, java, asm_cp)
            apply_a1 = apply_jar(copy_a, tmp, java, asm_cp)
            h_a1 = sha256_file(copy_a)
            apply_a2 = apply_jar(copy_a, tmp, java, asm_cp)
            h_a2 = sha256_file(copy_a)
            apply_jar(copy_b, tmp, java, asm_cp)
            h_b = sha256_file(copy_b)
            post_ok, post_msg = check_jar(copy_a, tmp, java, asm_cp)

            idem = (h_a1 == h_a2) and ("ALREADY_PATCHED" in apply_a2)
            det = h_a1 == h_b

            verify_zip_integrity(copy_a)
            with zipfile.ZipFile(copy_a, "r") as zf:
                dups = len(zf.namelist()) - len(set(zf.namelist()))
                bad_jij = [
                    zi.filename
                    for zi in zf.infolist()
                    if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
                ]
                if dups != 0 or bad_jij:
                    raise RuntimeError(f"ZIP integrity fail: dups={dups}, bad_jij={bad_jij}")

            # Negative test: missing required entries must raise RuntimeError
            neg_jar = wd / "neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as zf:
                zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            neg_ok = False
            try:
                check_jar(neg_jar, tmp, java, asm_cp)
            except RuntimeError:
                neg_ok = True

            print(f"SELF_TEST {src.name}: pre_ok={pre_ok} post_ok={post_ok} IDEM={idem} DET={det} NEG={neg_ok}")
            print(f"  PRE : {pre_msg}")
            print(f"  A1  : {apply_a1}")
            print(f"  A2  : {apply_a2}")
            print(f"  POST: {post_msg}")
            if not (post_ok and idem and det and neg_ok):
                raise SystemExit(1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 iff all target jars are patched")
    g.add_argument("--apply", action="store_true", help="Patch target jars idempotently in place")
    g.add_argument("--self-test", action="store_true", help="Run full temp-copy idempotency/determinism test")
    ap.add_argument("paths", nargs="+", type=Path, help="Create-Suite-26.4.jar path(s) or mods directory")
    args = ap.parse_args(argv)

    try:
        targets = _resolve_targets(args.paths)
        javac, java = find_java_tools()
        asm_cp = _find_asm_cp()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="nm15_fc_asm_") as td:
        tmp = _compile_java_patcher(Path(td), javac, asm_cp)
        if args.self_test:
            self_test(targets, tmp, java, asm_cp)
            return 0
        if args.check:
            all_ok = True
            for t in targets:
                ok, msg = check_jar(t, tmp, java, asm_cp)
                print("CHECK " + msg)
                if not ok:
                    all_ok = False
            return 0 if all_ok else 1
        for t in targets:
            print("APPLY " + apply_jar(t, tmp, java, asm_cp))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
