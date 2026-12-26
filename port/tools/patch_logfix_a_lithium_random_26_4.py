#!/usr/bin/env python3
"""Log Forensics Batch A (NERV-02, P0): Lithium biome_particles LegacyRandomSource race fix.

Target JAR: lithium-neoforge-0.27.0+mc26.4.jar
Target class:
  net/caffeinemc/mods/lithium/mixin/client_tick/particle/biome_particles/ClientLevelMixin.class

Root cause (crash-2026-12-26_11.47.54-client.txt):
  evaluateChanceEarly() reads this.random (Level's non-thread-safe LegacyRandomSource)
  inside ClientLevel.doAnimateTick(), triggering ThreadingDetector IllegalStateException
  when another thread concurrently touches ClientLevel.random.

Fix:
  Replaces `aload_0; getfield ClientLevelMixin.random; invokeinterface RandomSource.nextFloat()F`
  with `invokestatic ThreadLocalRandom.current(); invokevirtual ThreadLocalRandom.nextFloat()F`.
  Does NOT add any synthetic fields to the @Mixin class.

Uses ClassReader.EXPAND_FRAMES + ClassWriter(0) (no COMPUTE_FRAMES), CheckClassAdapter +
BasicVerifier, atomic JAR rewrite, and testzip() verification.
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
import zlib
from pathlib import Path

TARGET_JAR_NAME = "lithium-neoforge-0.27.0+mc26.4.jar"
TARGET_CLASS = (
    "net/caffeinemc/mods/lithium/mixin/client_tick/particle/biome_particles/ClientLevelMixin.class"
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class LogfixALithiumRandomPatcher {
    static final String OWNER =
        "net/caffeinemc/mods/lithium/mixin/client_tick/particle/biome_particles/ClientLevelMixin";
    static final String METHOD = "evaluateChanceEarly";
    static final String DESC =
        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Z";
    static final String RANDOM_SOURCE = "net/minecraft/util/RandomSource";
    static final String TLR = "java/util/concurrent/ThreadLocalRandom";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static MethodNode reqMethod(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (METHOD.equals(m.name) && DESC.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + OWNER + "." + METHOD + DESC);
    }

    private static boolean hasPatchedCall(MethodNode mn) {
        boolean sawCurrent = false;
        boolean sawNextFloat = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m) {
                if (m.getOpcode() == Opcodes.INVOKESTATIC
                    && TLR.equals(m.owner)
                    && "current".equals(m.name)
                    && ("()L" + TLR + ";").equals(m.desc)) {
                    sawCurrent = true;
                } else if (m.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && TLR.equals(m.owner)
                    && "nextFloat".equals(m.name)
                    && "()F".equals(m.desc)) {
                    sawNextFloat = true;
                }
            }
        }
        return sawCurrent && sawNextFloat;
    }

    private static boolean hasLegacyRandomGetfield(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f
                && f.getOpcode() == Opcodes.GETFIELD
                && "random".equals(f.name)
                && ("L" + RANDOM_SOURCE + ";").equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(sw));
        String verOut = sw.toString();
        if (!verOut.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter error:\n" + verOut);
        }
        for (MethodNode m : cn.methods) {
            new Analyzer<BasicValue>(new BasicVerifier()).analyze(cn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = reqMethod(cn);

        boolean patched = hasPatchedCall(mn) && !hasLegacyRandomGetfield(mn);
        if ("check".equals(mode)) {
            if (patched) {
                verify(raw);
                System.out.println("OK evaluateChanceEarly uses ThreadLocalRandom");
                return;
            }
            System.out.println("UNPATCHED evaluateChanceEarly still reads Level.random");
            System.exit(1);
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (patched) {
            verify(raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof FieldInsnNode f
                    && f.getOpcode() == Opcodes.GETFIELD
                    && (OWNER.equals(f.owner) || "net/minecraft/world/level/Level".equals(f.owner))
                    && "random".equals(f.name)
                    && ("L" + RANDOM_SOURCE + ";").equals(f.desc)
                    && n2 instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEINTERFACE
                    && RANDOM_SOURCE.equals(m.owner)
                    && "nextFloat".equals(m.name)
                    && "()F".equals(m.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, TLR, "current", "()L" + TLR + ";", false));
                    rep.add(new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, TLR, "nextFloat", "()F", false));
                    mn.instructions.insertBefore(n, rep);
                    next = n2.getNext();
                    mn.instructions.remove(n);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    replaced++;
                }
            }
            n = next;
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 random.nextFloat() site, replaced=" + replaced);
        }

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, out);
        System.out.println("PATCHED replaced=" + replaced + " bytes=" + out.length);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tool(tool: str) -> str:
    jdk25 = Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin") / f"{tool}.exe"
    if jdk25.is_file():
        return str(jdk25)
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError(f"Java tool not found: {tool}")


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    if asm_dir:
        d = Path(asm_dir)
        jars = [next(d.glob(f"{n}-*.jar")) for n in needed]
        return jars
    gradle_asm = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_asm.is_dir():
        versions = sorted(
            {p.name for p in (gradle_asm / "asm").iterdir() if p.is_dir()},
            key=lambda v: tuple(int(x) for x in v.split(".") if x.isdigit()),
            reverse=True,
        )
        for ver in versions:
            picks: list[Path] = []
            for mod in needed:
                matches = sorted((gradle_asm / mod / ver).glob(f"*/{mod}-{ver}.jar"))
                if matches:
                    picks.append(matches[0])
            if len(picks) == len(needed):
                return picks
    raise RuntimeError("OW2 ASM 9.x jars (asm, asm-tree, asm-analysis, asm-util) not found; pass --asm-dir")


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"DUPLICATE_ENTRIES: {jar_path.name}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if info.filename in replacements else info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _run_java_helper(mode: str, in_file: Path, out_file: Path, wd: Path, asm_dir: str | None) -> subprocess.CompletedProcess[str]:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = wd / "LogfixALithiumRandomPatcher.java"
    cls = wd / "LogfixALithiumRandomPatcher.class"
    if not cls.exists():
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([find_java_tool("javac"), "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}{comp.stderr}")
    return subprocess.run(
        [find_java_tool("java"), "-cp", str(wd) + os.pathsep + cp, "LogfixALithiumRandomPatcher", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
    )


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path.name}")
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="logfix_a_lithium_chk_") as td:
        wd = Path(td)
        in_f = wd / "in.class"
        out_f = wd / "out.class"
        in_f.write_bytes(raw)
        res = _run_java_helper("check", in_f, out_f, wd, asm_dir)
        return res.returncode == 0, (res.stdout + res.stderr).strip()


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path.name}")
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="logfix_a_lithium_app_") as td:
        wd = Path(td)
        in_f = wd / "in.class"
        out_f = wd / "out.class"
        in_f.write_bytes(raw)
        res = _run_java_helper("apply", in_f, out_f, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        if not out_f.exists():
            return "ALREADY_PATCHED", msg
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_f.read_bytes()})
        return "PATCHED", msg


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="logfix_a_lithium_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r2, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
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
            f"SELF_TEST {TARGET_JAR_NAME}: r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok):
            sys.exit(1)


def resolve_jar(jar_arg: Path | None, target_pos: Path | None) -> Path:
    p = jar_arg or target_pos
    if p is None:
        raise RuntimeError(f"Specify --jar <path> or positional path to {TARGET_JAR_NAME}")
    if p.is_dir():
        p = p / TARGET_JAR_NAME
    if not p.is_file():
        raise RuntimeError(f"JAR not found: {p}")
    return p


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("target", nargs="?", type=Path, default=None)
    ap.add_argument("--asm-dir", default=None)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar = resolve_jar(args.jar, args.target)
    if args.self_test:
        self_test(jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(jar, args.asm_dir)
        print(f"CHECK {jar.name}: {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(jar, args.asm_dir)
    print(f"APPLY {jar.name}: {st} ({msg}) sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
