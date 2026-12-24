#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizons DhDataOutputStream ByteArrayOutputStream sizing (#3459 Wave 2B).

Root cause:
- `com.seibel.distanthorizons.core.util.objects.dataStreams.DhDataOutputStream.create(...)`
  constructs `new ByteArrayOutputStream()` with the JDK default 32-byte capacity.
- Every DH LOD blob serialization (`FullDataSourceV2DTO` / `VarintUtil`) grows the buffer
  via repeated doubling (`32 -> 64 -> ... -> 16384`), causing ~3.96 GiB/60s of short-lived
  `byte[]` resize churn during LOD generation.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
- Presizes `new ByteArrayOutputStream(16384)` (`SIPUSH 16384` + `INVOKESPECIAL <init>(I)V`)
  in `DhDataOutputStream.create` (straight-line bytecode, zero branches/frames).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizons-3.4.1-26.4-fabric-neoforge.jar")
TARGET_CLASS = "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataOutputStream.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchDhOutputStreamCap {
    private static final String OWNER = "com/seibel/distanthorizons/core/util/objects/dataStreams/DhDataOutputStream";
    private static final String CREATE_NAME = "create";
    private static final String BAOS = "java/io/ByteArrayOutputStream";
    private static final int INITIAL_CAP = 16384;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (CREATE_NAME.equals(mn.name) && (mn.access & Opcodes.ACC_STATIC) != 0) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + OWNER + "." + CREATE_NAME);
            System.exit(2);
        }

        MethodInsnNode oldInit = null;
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && BAOS.equals(mi.owner) && "<init>".equals(mi.name)) {
                if ("()V".equals(mi.desc)) {
                    oldInit = mi;
                    break;
                } else if ("(I)V".equals(mi.desc)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == INITIAL_CAP) {
                        alreadyPatched = true;
                        break;
                    }
                }
            }
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED " + OWNER + "." + CREATE_NAME + " (cap=" + INITIAL_CAP + ")");
                System.exit(0);
            }
            if (oldInit == null) {
                System.err.println("PATTERN_NOT_FOUND ByteArrayOutputStream.<init>()V");
                System.exit(2);
            }
            System.out.println("NEEDS_PATCH " + OWNER + "." + CREATE_NAME);
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED " + OWNER);
                System.exit(0);
            }
            if (oldInit == null) {
                System.err.println("PATTERN_NOT_FOUND ByteArrayOutputStream.<init>()V");
                System.exit(2);
            }
            target.instructions.insertBefore(oldInit, new IntInsnNode(Opcodes.SIPUSH, INITIAL_CAP));
            oldInit.desc = "(I)V";

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED " + OWNER + "." + CREATE_NAME + " (ByteArrayOutputStream cap=" + INITIAL_CAP + ")");
            System.exit(0);
        }
        System.exit(2);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchDhOutputStreamCap.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr)


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchDhOutputStreamCap", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout or r.stderr:
        print((r.stdout or r.stderr).strip())
    if r.returncode != 0:
        return r.returncode
    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
            print(f"WROTE {TARGET_CLASS} -> {jar_path}")
    return 0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    c1, c2 = td_path / "c1.jar", td_path / "c2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)
    if run_mode(c1, "apply", td_path, java, cp) != 0:
        return 2
    h1 = sha256_file(c1)
    if run_mode(c1, "check", td_path, java, cp) != 0:
        return 2
    if run_mode(c1, "apply", td_path, java, cp) != 0 or sha256_file(c1) != h1:
        print("SELF_TEST FAIL: IDEM", file=sys.stderr)
        return 2
    if run_mode(c2, "apply", td_path, java, cp) != 0 or sha256_file(c2) != h1:
        print("SELF_TEST FAIL: DET", file=sys.stderr)
        return 2
    bad_jij = 0
    with zipfile.ZipFile(c1, "r") as z:
        if z.testzip() is not None:
            print("SELF_TEST FAIL: testzip", file=sys.stderr)
            return 2
        for info in z.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
    if bad_jij != 0:
        print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
        return 2
    neg = td_path / "neg.jar"
    with zipfile.ZipFile(neg, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    if run_mode(neg, "check", td_path, java, cp) != 2:
        print("SELF_TEST FAIL: NEG", file=sys.stderr)
        return 2
    print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None BAD_JIJ=0 sha256={h1[:16]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    javac, java = find_jdk_tool("javac"), find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="dh_baos_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        return run_mode(args.jar, "apply" if args.apply else "check", td_path, java, cp)


if __name__ == "__main__":
    raise SystemExit(main())
