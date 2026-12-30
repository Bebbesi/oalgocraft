#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x leak-fix patcher for SuperMartijn642-Suite-26.4.jar.

Fixes:
  - `com/supermartijn642/fusion/model/OalgoFusionBakeCache`:
    `clear()` is never called anywhere across the pack (0 callers in SuperMartijn642-Suite,
    oalgocraft-core, or oalgocraft-client), so `private static volatile ModelBaker activeBaker`
    strongly pins the entire last `ModelBaker` object graph + its `ConcurrentHashMap` cache in
    heap forever after model baking completes.
    This patch stores `activeBaker` behind a `WeakReference<ModelBaker>` (preserving the exact
    lock-free fast path `ref != null && ref.get() == baker`), and in `mapForSlow(ModelBaker)`
    replaces both `activeBaker` and `activeMap` cleanly when stale/cleared — allowing dead
    `ModelBaker` instances and their Fusion bake maps to be reclaimed by GC automatically.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` ONLY (never `COMPUTE_FRAMES`),
explicit `F_NEW` frames, `CheckClassAdapter`, `BasicVerifier`, `ZIP_STORED` JiJ, stripped sigs,
and atomic ZIP rewrite.

CLI:
  py -3.14 port/tools/patch_s70_fusion_bakecache_leak_26_4.py --check <jar-or-dir>
  py -3.14 port/tools/patch_s70_fusion_bakecache_leak_26_4.py --apply <jar-or-dir> [--output-dir <dir>]
  py -3.14 port/tools/patch_s70_fusion_bakecache_leak_26_4.py --self-test <jar>
Exit codes: 0 ok/patched/already_applied, 1 pending (--check), 2 error.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "SuperMartijn642-Suite-26.4.jar"
TARGET_CLASS = "com/supermartijn642/fusion/model/OalgoFusionBakeCache.class"
MARKER_BYTES = b"oalgo$weakBakerRefV1"
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchFusionBakeCacheLeak implements Opcodes {
    static final String OWNER = "com/supermartijn642/fusion/model/OalgoFusionBakeCache";
    static final String BAKER = "net/minecraft/client/resources/model/ModelBaker";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String WREF = "java/lang/ref/WeakReference";
    static final String MARKER = "oalgo$weakBakerRefV1";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + name + desc);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode(ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        if (hasField(cn, MARKER)) {
            System.out.println("RESULT pending=0");
            return;
        }

        // Verify original shape strictly before modifying
        boolean foundBakerField = false;
        boolean foundMapField = false;
        for (FieldNode f : cn.fields) {
            if ("activeBaker".equals(f.name) && ("L" + BAKER + ";").equals(f.desc)) foundBakerField = true;
            if ("activeMap".equals(f.name) && ("L" + CHM + ";").equals(f.desc)) foundMapField = true;
        }
        if (!foundBakerField || !foundMapField) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected fields on " + OWNER);
        }
        reqMethod(cn, "clear", "()V");
        MethodNode mapFor = reqMethod(cn, "mapFor", "(L" + BAKER + ";)L" + CHM + ";");
        MethodNode mapForSlow = reqMethod(cn, "mapForSlow", "(L" + BAKER + ";)L" + CHM + ";");

        if ("check".equals(mode)) {
            System.out.println("RESULT pending=1");
            return;
        }

        // Replace `activeBaker` field descriptor in-place -> WeakReference (keeps `activeMap` volatile).
        // Add marker field.
        for (FieldNode f : cn.fields) {
            if ("activeBaker".equals(f.name)) {
                f.desc = "L" + WREF + ";";
                f.signature = "Ljava/lang/ref/WeakReference<L" + BAKER + ";>;";
            }
        }
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, Boolean.TRUE));

        // Rewrite clear(): activeBaker = null; activeMap = null; (unchanged logic, null ref)
        MethodNode clearM = reqMethod(cn, "clear", "()V");
        clearM.instructions.clear();
        clearM.tryCatchBlocks.clear();
        clearM.localVariables = null;
        clearM.instructions.add(new InsnNode(ACONST_NULL));
        clearM.instructions.add(new FieldInsnNode(PUTSTATIC, OWNER, "activeBaker", "L" + WREF + ";"));
        clearM.instructions.add(new InsnNode(ACONST_NULL));
        clearM.instructions.add(new FieldInsnNode(PUTSTATIC, OWNER, "activeMap", "L" + CHM + ";"));
        clearM.instructions.add(new InsnNode(RETURN));

        // Rewrite mapFor(ModelBaker):
        //   WeakReference ref = activeBaker;
        //   if (ref != null && ref.get() == baker) {
        //       ConcurrentHashMap m = activeMap;
        //       if (m != null) return m;
        //   }
        //   return mapForSlow(baker);
        mapFor.instructions.clear();
        mapFor.tryCatchBlocks.clear();
        mapFor.localVariables = null;
        {
            InsnList il = mapFor.instructions;
            LabelNode lSlow = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, OWNER, "activeBaker", "L" + WREF + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lSlow));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lSlow));
            il.add(new FieldInsnNode(GETSTATIC, OWNER, "activeMap", "L" + CHM + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lSlow));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            il.add(lSlow);
            il.add(new FrameNode(F_NEW, 2, new Object[]{BAKER, WREF}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OWNER, "mapForSlow", "(L" + BAKER + ";)L" + CHM + ";", false));
            il.add(new InsnNode(ARETURN));
        }

        // Rewrite mapForSlow(ModelBaker):
        //   WeakReference ref = activeBaker;
        //   if (ref != null && ref.get() == baker) {
        //       ConcurrentHashMap m = activeMap;
        //       if (m != null) return m;
        //   }
        //   ConcurrentHashMap created = new ConcurrentHashMap(4096);
        //   activeMap = created;
        //   activeBaker = new WeakReference<>(baker);
        //   return created;
        mapForSlow.instructions.clear();
        mapForSlow.tryCatchBlocks.clear();
        mapForSlow.localVariables = null;
        {
            InsnList il = mapForSlow.instructions;
            LabelNode lNew = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, OWNER, "activeBaker", "L" + WREF + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lNew));
            il.add(new FieldInsnNode(GETSTATIC, OWNER, "activeMap", "L" + CHM + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
            il.add(lNew);
            il.add(new FrameNode(F_NEW, 2, new Object[]{BAKER, WREF}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, CHM));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 4096));
            il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTSTATIC, OWNER, "activeMap", "L" + CHM + ";"));
            il.add(new TypeInsnNode(NEW, WREF));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
            il.add(new FieldInsnNode(PUTSTATIC, OWNER, "activeBaker", "L" + WREF + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Structural + BasicVerifier validation
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode vcn = new ClassNode(ASM9);
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }

        Files.write(outPath, out);
        System.out.println("RESULT pending=1");
    }
}
"""


def _resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    cand = target / TARGET_JAR_NAME
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Missing {TARGET_JAR_NAME} at {target}")


def _run_asm(jar_path: Path, check_only: bool, asm_dir: str | None) -> tuple[int, bytes | None]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    sep = ";" if sys.platform == "win32" else ":"
    with tempfile.TemporaryDirectory(prefix="s70_fusion_leak_") as td:
        wd = Path(td)
        src = wd / "PatchFusionBakeCacheLeak.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_cls = wd / "in.class"
        out_cls = wd / "out.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS} in {jar_path.name}")
            in_cls.write_bytes(zf.read(TARGET_CLASS))
        r = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [java, "-cp", f"{wd}{sep}{asm_cp}", "PatchFusionBakeCacheLeak", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchFusionBakeCacheLeak failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(line.split("=")[1])
        out_bytes = out_cls.read_bytes() if (not check_only and out_cls.exists()) else None
        return pending, out_bytes


def _rewrite_jar(jar_path: Path, new_class: bytes) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    tmp_path.unlink(missing_ok=True)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen or is_signature_entry(fn):
                    continue
                seen.add(fn)
                if fn == TARGET_CLASS:
                    data = new_class
                    dt = FIXED_ZIP_TIME
                    extra = b""
                else:
                    data = b"" if info.is_dir() else zin.read(fn)
                    dt = info.date_time
                    extra = info.extra
                fn_low = fn.lower()
                must_store = (
                    info.is_dir()
                    or info.compress_type == zipfile.ZIP_STORED
                    or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                )
                ctype = zipfile.ZIP_STORED if must_store else zipfile.ZIP_DEFLATED
                zi = zipfile.ZipInfo(fn, date_time=dt)
                zi.compress_type = ctype
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = extra
                if ctype == zipfile.ZIP_STORED:
                    zi.file_size = len(data)
                    zi.compress_size = len(data)
                    zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def check_jar(jar_path: Path, asm_dir: str | None) -> int:
    pending, _ = _run_asm(jar_path, check_only=True, asm_dir=asm_dir)
    print(f"CHECK {'PATCHED' if pending == 0 else 'UNPATCHED'}: {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path, output_dir: Path | None, asm_dir: str | None) -> int:
    pending, out_bytes = _run_asm(jar_path, check_only=False, asm_dir=asm_dir)
    if pending == 0 or out_bytes is None:
        print(f"ALREADY_PATCHED: {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0
    dst = jar_path
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        dst = output_dir / jar_path.name
        shutil.copy2(jar_path, dst)
    _rewrite_jar(dst, out_bytes)
    print(f"PATCHED: {dst.name} sha256={sha256_file(dst)}")
    return 0


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="s70_fb_st_") as td:
        tdir = Path(td)
        a, b, neg = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc_pre = check_jar(a, asm_dir)
        rc1 = apply_jar(a, None, asm_dir)
        h1 = sha256_file(a)
        rc_chk = check_jar(a, asm_dir)
        rc2 = apply_jar(a, None, asm_dir)
        h2 = sha256_file(a)
        apply_jar(b, None, asm_dir)
        hb = sha256_file(b)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError as exc:
            neg_ok = "PRECONDITION_MISMATCH" in str(exc)
        ok = (rc_pre == 1 and rc1 == 0 and rc_chk == 0 and rc2 == 0 and h1 == h2 and h1 == hb and neg_ok)
        print(f"SELF_TEST {'PASS' if ok else 'FAIL'} pre={rc_pre} chk={rc_chk} idem={h1==h2} det={h1==hb} neg={neg_ok} sha={h1[:16]}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", metavar="JAR_OR_DIR")
    g.add_argument("--apply", metavar="JAR_OR_DIR")
    g.add_argument("--self-test", metavar="JAR_OR_DIR")
    ap.add_argument("--output-dir", type=Path, default=None)
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    try:
        if args.check:
            return check_jar(_resolve_jar(Path(args.check)), args.asm_dir)
        if args.apply:
            return apply_jar(_resolve_jar(Path(args.apply)), args.output_dir, args.asm_dir)
        return self_test(_resolve_jar(Path(args.self_test)), args.asm_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
