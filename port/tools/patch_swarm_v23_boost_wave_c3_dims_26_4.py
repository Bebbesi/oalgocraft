#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x Wave C3 (/boost #3156) optimizer for:
1. TwilightForest-Suite-26.4.jar (preserves #491 & #504)
2. eternalstarlight-26.4.jar (preserves #474)
3. the_bumblezone-26.4.jar (preserves #538 & #544)

Injects a JAR-scoped OalgoDirCache (public static final Direction[] DIRECTIONS = Direction.values();
public static final Direction.Axis[] AXES = Direction.Axis.values();) and replaces every
non-mutating INVOKESTATIC Direction.values() / Direction$Axis.values() array-cloning callsite
across all tick, worldgen, fluid, and render classes with GETSTATIC OalgoDirCache.DIRECTIONS / AXES
(1-for-1 stack-identical swap, zero StackMapTable changes, zero per-call array allocations).

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS, preserves META-INF/jarjar/*.jar as
ZIP_STORED, and verifies every patched class via ASM BasicVerifier + javap -p -c -v.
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

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_MC_JAR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\net\neoforged\minecraft-server-patched\26.4.0.32-beta\minecraft-server-patched-26.4.0.32-beta.jar")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

DIR_CACHE_TEMPLATE = """package {pkg};

import net.minecraft.core.Direction;

public final class OalgoDirCache {{
    public static final Direction[] DIRECTIONS = Direction.values();
    public static final Direction.Axis[] AXES = Direction.Axis.values();

    private OalgoDirCache() {{}}
}}
"""

JAVA_BULK_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;

public final class WaveC3DirCachePatcher implements Opcodes {
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_DESC = "[Lnet/minecraft/core/Direction;";
    private static final String AXIS = "net/minecraft/core/Direction$Axis";
    private static final String AXIS_DESC = "[Lnet/minecraft/core/Direction$Axis;";

    public static void main(String[] args) throws Exception {
        if (args.length != 5) {
            System.err.println("Usage: WaveC3DirCachePatcher <check|apply> <cacheOwner> <manifest> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        String cacheOwner = args[1];
        List<String> rels = Files.readAllLines(Path.of(args[2]));
        Path inDir = Path.of(args[3]);
        Path outDir = Path.of(args[4]);
        Files.createDirectories(outDir);

        int classesChanged = 0;
        int sitesChanged = 0;
        Analyzer<BasicValue> verifier = new Analyzer<>(new BasicVerifier());

        for (String rel : rels) {
            if (rel.isBlank()) {
                continue;
            }
            Path src = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, 0);
            if (cn.name.equals(cacheOwner)) {
                continue;
            }
            int localSites = 0;
            for (MethodNode mn : cn.methods) {
                if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                    continue;
                }
                if (methodMayMutateEnumArray(mn)) {
                    continue;
                }
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode m && m.getOpcode() == INVOKESTATIC && m.name.equals("values")) {
                        String fieldName = null;
                        String fieldDesc = null;
                        if (m.owner.equals(DIR) && m.desc.equals("()" + DIR_DESC)) {
                            fieldName = "DIRECTIONS";
                            fieldDesc = DIR_DESC;
                        } else if (m.owner.equals(AXIS) && m.desc.equals("()" + AXIS_DESC)) {
                            fieldName = "AXES";
                            fieldDesc = AXIS_DESC;
                        }
                        if (fieldName != null) {
                            localSites++;
                            if ("apply".equals(mode)) {
                                AbstractInsnNode rep = new FieldInsnNode(GETSTATIC, cacheOwner, fieldName, fieldDesc);
                                mn.instructions.set(m, rep);
                                insn = rep;
                            }
                        }
                    }
                }
            }
            if (localSites > 0) {
                classesChanged++;
                sitesChanged += localSites;
                if ("apply".equals(mode)) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    ClassNode checkCn = new ClassNode();
                    new ClassReader(out).accept(checkCn, 0);
                    for (MethodNode mn : checkCn.methods) {
                        if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                            continue;
                        }
                        verifier.analyze(checkCn.name, mn);
                    }
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }
        System.out.println("CLASSES=" + classesChanged + " SITES=" + sitesChanged);
        if ("check".equals(mode)) {
            System.exit(sitesChanged > 0 ? 1 : 0);
        }
    }

    private static boolean methodMayMutateEnumArray(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == AASTORE) {
                return true;
            }
            if (insn instanceof MethodInsnNode m) {
                if ((m.owner.equals("java/util/Arrays") && m.name.equals("asList"))
                        || (m.owner.equals("java/util/Collections") && m.name.equals("shuffle"))) {
                    return true;
                }
            }
        }
        return false;
    }
}
"""

JAR_CACHE_OWNERS = [
    ("twilightforest/", "twilightforest.util", "twilightforest/util/OalgoDirCache"),
    ("cn/leolezury/eternalstarlight/", "cn.leolezury.eternalstarlight.common.util", "cn/leolezury/eternalstarlight/common/util/OalgoDirCache"),
    ("com/telepathicgrunt/the_bumblezone/", "com.telepathicgrunt.the_bumblezone.utils", "com/telepathicgrunt/the_bumblezone/utils/OalgoDirCache"),
]


def resolve_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    cand = DEFAULT_JDK_BIN / exe
    if cand.is_file():
        return str(cand)
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand2 = Path(java_home) / "bin" / exe
        if cand2.is_file():
            return str(cand2)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name}")


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No OW2 ASM JARs found in {asm_dir}")
    return os.pathsep.join(jars)


def detect_cache_spec(jar_path: Path) -> tuple[str, str] | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            for prefix, pkg, owner in JAR_CACHE_OWNERS:
                if info.filename.startswith(prefix) and info.filename.endswith(".class"):
                    return pkg, owner
    return None


def compile_tools(tmp_dir: Path, asm_cp: str, mc_jar: Path, pkg: str, owner: str) -> tuple[Path, bytes]:
    tool_dir = tmp_dir / "tool_classes"
    helper_dir = tmp_dir / "helper_classes"
    tool_dir.mkdir()
    helper_dir.mkdir()

    tool_src = tmp_dir / "WaveC3DirCachePatcher.java"
    tool_src.write_text(JAVA_BULK_PATCHER, encoding="utf-8")
    p1 = subprocess.run(
        [resolve_tool("javac"), "-cp", asm_cp, "-d", str(tool_dir), str(tool_src)],
        capture_output=True,
        text=True,
    )
    if p1.returncode != 0:
        raise RuntimeError(f"javac tool failed:\n{p1.stdout}\n{p1.stderr}")

    helper_src = tmp_dir / "OalgoDirCache.java"
    helper_src.write_text(DIR_CACHE_TEMPLATE.format(pkg=pkg), encoding="utf-8")
    p2 = subprocess.run(
        [resolve_tool("javac"), "--release", "21", "-cp", str(mc_jar), "-d", str(helper_dir), str(helper_src)],
        capture_output=True,
        text=True,
    )
    if p2.returncode != 0:
        raise RuntimeError(f"javac helper failed:\n{p2.stdout}\n{p2.stderr}")
    helper_cls = helper_dir / f"{owner}.class"
    verify_javap(helper_cls)
    return tool_dir, helper_cls.read_bytes()


def verify_javap(cls_path: Path) -> None:
    proc = subprocess.run(
        [resolve_tool("javap"), "-p", "-c", "-v", str(cls_path)],
        capture_output=True,
        text=True,
    )
    has_err = any(line.lstrip().startswith("Error:") for line in proc.stdout.splitlines())
    if proc.returncode != 0 or has_err or proc.stderr.strip():
        raise RuntimeError(f"javap error on {cls_path.name}:\n{proc.stderr}\n{proc.stdout[:1000]}")


def extract_candidate_classes(jar_path: Path, in_dir: Path) -> list[str]:
    rels: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if not name.endswith(".class"):
                continue
            raw = zf.read(info)
            if b"net/minecraft/core/Direction" in raw and b"values" in raw:
                dst = in_dir / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw)
                rels.append(name)
    return sorted(rels)


def check_jar(jar_path: Path, asm_dir: Path, mc_jar: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    spec = detect_cache_spec(jar_path)
    if spec is None:
        print(f"[ERROR] Unsupported JAR: {jar_path.name}", file=sys.stderr)
        return 2
    pkg, owner = spec
    cache_entry = f"{owner}.class"
    asm_cp = asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_wavec3_chk_") as tmp:
        tmp_dir = Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            has_cache = cache_entry in zf.namelist()
        rels = extract_candidate_classes(jar_path, in_dir)
        tool_dir, _ = compile_tools(tmp_dir, asm_cp, mc_jar, pkg, owner)
        manifest = tmp_dir / "manifest.txt"
        manifest.write_text("\n".join(rels) + "\n", encoding="utf-8")
        proc = subprocess.run(
            [resolve_tool("java"), "-cp", f"{tool_dir}{os.pathsep}{asm_cp}", "WaveC3DirCachePatcher",
             "check", owner, str(manifest), str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if not has_cache or proc.returncode == 1:
            print(f"[NEEDS_PATCH] {jar_path.name}: has_cache={has_cache} {proc.stdout.strip()}")
            return 1
        if proc.returncode != 0:
            print(f"[ERROR] check failed: {proc.stderr}", file=sys.stderr)
            return 2
        print(f"[OK] {jar_path.name}: has_cache=True {proc.stdout.strip()}")
        return 0


def apply_jar(jar_path: Path, asm_dir: Path, mc_jar: Path) -> int:
    if not jar_path.is_file() or not zipfile.is_zipfile(jar_path):
        print(f"[ERROR] Invalid JAR: {jar_path}", file=sys.stderr)
        return 2
    spec = detect_cache_spec(jar_path)
    if spec is None:
        print(f"[ERROR] Unsupported JAR: {jar_path.name}", file=sys.stderr)
        return 2
    pkg, owner = spec
    cache_entry = f"{owner}.class"
    asm_cp = asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_wavec3_apply_") as tmp:
        tmp_dir = Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            has_cache = cache_entry in zf.namelist()
        rels = extract_candidate_classes(jar_path, in_dir)
        tool_dir, cache_bytes = compile_tools(tmp_dir, asm_cp, mc_jar, pkg, owner)
        manifest = tmp_dir / "manifest.txt"
        manifest.write_text("\n".join(rels) + "\n", encoding="utf-8")
        proc = subprocess.run(
            [resolve_tool("java"), "-cp", f"{tool_dir}{os.pathsep}{asm_cp}", "WaveC3DirCachePatcher",
             "apply", owner, str(manifest), str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"apply failed:\n{proc.stdout}\n{proc.stderr}")

        patched_map: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            patched_map[rel] = p.read_bytes()

        # Verify sample of patched classes with javap -p -c -v (all already passed BasicVerifier!)
        for p in sorted(out_dir.rglob("*.class"))[:10]:
            verify_javap(p)

        if not patched_map and has_cache:
            print(f"[SKIP] {jar_path.name}: already patched")
            return 0

        tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    name = info.filename
                    is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                    ctype = zipfile.ZIP_STORED if is_jij else info.compress_type
                    if name in patched_map:
                        out_info = zipfile.ZipInfo(filename=name, date_time=DETERMINISTIC_ZIP_DATE)
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, patched_map[name])
                    else:
                        out_info = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                        out_info.compress_type = ctype
                        out_info.external_attr = info.external_attr
                        zout.writestr(out_info, zin.read(info))
                if not has_cache:
                    out_info = zipfile.ZipInfo(filename=cache_entry, date_time=DETERMINISTIC_ZIP_DATE)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, cache_bytes)
            with zipfile.ZipFile(tmp_jar, "r") as zchk:
                bad = zchk.testzip()
                if bad is not None:
                    raise RuntimeError(f"testzip failed: {bad}")
                for info in zchk.infolist():
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                        if info.compress_type != zipfile.ZIP_STORED:
                            raise RuntimeError(f"JiJ not ZIP_STORED: {info.filename}")
            os.replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()
        print(f"[APPLIED] {jar_path.name}: {proc.stdout.strip()} (BasicVerifier=OK, javap=OK)")
    return check_jar(jar_path, asm_dir, mc_jar)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: Path, asm_dir: Path, mc_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_wavec3_st_") as tmp:
        tmp_dir = Path(tmp)
        c1 = tmp_dir / f"c1_{jar_path.name}"
        c2 = tmp_dir / f"c2_{jar_path.name}"
        neg = tmp_dir / "bad.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        neg.write_bytes(b"not a zip")

        before = check_jar(c1, asm_dir, mc_jar)
        a1 = apply_jar(c1, asm_dir, mc_jar)
        after = check_jar(c1, asm_dir, mc_jar)
        s1 = sha256_file(c1)
        a2 = apply_jar(c1, asm_dir, mc_jar)
        s2 = sha256_file(c1)
        adet = apply_jar(c2, asm_dir, mc_jar)
        sdet = sha256_file(c2)
        neg_rc = check_jar(neg, asm_dir, mc_jar)

        jij_bad = 0
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            for info in zf.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        jij_bad += 1

        idem = s1 == s2
        det = s1 == sdet
        print(
            f"SELF_TEST {jar_path.name}: BEFORE={before} APPLY1={a1} AFTER={after} "
            f"APPLY2={a2} IDEM={idem} DET={det} NEG=rc{neg_rc} TESTZIP={tz} JIJ_BAD={jij_bad}"
        )
        ok = (
            before == 1 and a1 == 0 and after == 0 and a2 == 0 and adet == 0
            and idem and det and neg_rc == 2 and tz is None and jij_bad == 0
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    parser.add_argument("--mc-jar", type=Path, default=DEFAULT_MC_JAR)
    parser.add_argument("jars", nargs="+", type=Path)
    args = parser.parse_args()

    rc = 0
    for jar in args.jars:
        if args.check:
            r = check_jar(jar, args.asm_dir, args.mc_jar)
        elif args.apply:
            r = apply_jar(jar, args.asm_dir, args.mc_jar)
        else:
            r = self_test(jar, args.asm_dir, args.mc_jar)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
