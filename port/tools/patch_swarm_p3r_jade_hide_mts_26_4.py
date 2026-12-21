#!/usr/bin/env python3
"""
p3r Jade MC 26.4 Hide Immersive Vehicles (`mts`) Internal Helper Entities.

Root cause:
- Immersive Vehicles (`mcinterface261.BuilderEntityRenderForwarder`, registry id
  `mts:builder_rendering`) teleports directly along the player's line of sight
  every tick for frustum rendering, and `mcinterface261.BuilderEntityLinkedSeat`
  (`mts:builder_seat`) represents invisible linked seat hitboxes.
- Existing player installations already have a local `config/jade/hide-entities.json`
  that does not list `mts:builder_rendering` / `mts:builder_seat`, so Jade
  constantly locks onto `entity.mts.builder_rendering` (`Immersive Vehicles`)
  instead of the block or vehicle behind the crosshair.

Fix:
- Patches `snownee/jade/impl/config/TargetOperationRepositoryImpl.shouldHide(ResourceKey)`
  in `Jade-mc26.4-NeoForge-26.4.1.jar` so that whenever
  `key != null && key.isFor(Registries.ENTITY_TYPE)` and `key.identifier()` is
  `mts:builder_rendering` or `mts:builder_seat`, `shouldHide` immediately returns
  `true`, while preserving normal `this.operations.get(key) == TargetOperation.HIDE`
  lookups for all other entity types (including real `mts:builder_existing`
  vehicles) and all block/effect registries.
- Dedicated-server safe (zero client-only class references) and works immediately
  on existing clients via R2 JAR sync without deleting local Jade config files.
- Composes cleanly atop `patch_libs_26_4.py` (`WailaCommonRegistration` &
  `META-INF/jade_lang_README.txt`) with disjoint class footprint.

Contract:
- Pure OW2 ASM 9.x bytecode patcher with `CheckClassAdapter` +
  `Analyzer<BasicVerifier>` verification.
- Idempotent & deterministic (`--check` / `--apply`), preserves `ZIP_STORED` on
  directories and nested `*.jar`, strips stale JAR signatures, validates archive
  with `zv.testzip()` before atomic `os.replace`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "Jade-mc26.4-NeoForge-26.4.1.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-jade-hide-mts-26.4.marker"
MARKER_VALUE = b"p3r-jade-hide-mts-v1\n"

REPO_IMPL_CLS = "snownee/jade/impl/config/TargetOperationRepositoryImpl.class"

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(SF|DSA|RSA|EC)$", re.IGNORECASE)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.IOException;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;

public final class PatchP3rJadeHideMts {
    private static final String REPO_IMPL =
        "snownee/jade/impl/config/TargetOperationRepositoryImpl";
    private static final String TARGET_OP =
        "snownee/jade/impl/config/TargetOperation";
    private static final String RESOURCE_KEY =
        "net/minecraft/resources/ResourceKey";
    private static final String REGISTRIES =
        "net/minecraft/core/registries/Registries";
    private static final String IDENTIFIER =
        "net/minecraft/resources/Identifier";
    private static final String SHOULD_HIDE_DESC =
        "(L" + RESOURCE_KEY + ";)Z";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Usage: PatchP3rJadeHideMts <mode:check|apply> <workDir>");
        }
        String mode = args[0];
        Path workDir = Path.of(args[1]);
        Path repoPath = workDir.resolve(REPO_IMPL + ".class");
        byte[] repoBytes = Files.readAllBytes(repoPath);

        boolean patched = isPatched(repoBytes);
        if ("check".equals(mode)) {
            System.out.println("CHECK jade_hide_mts=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] newBytes = patched ? repoBytes : patchShouldHide(repoBytes);
        verifyClass("TargetOperationRepositoryImpl", newBytes);
        Files.createDirectories(repoPath.getParent());
        Files.write(repoPath, newBytes);
        System.out.println("APPLIED changed=" + (!patched) + " verified=1/1");
    }

    private static void verifyClass(String label, byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    private static boolean isPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("shouldHide".equals(mn.name) && SHOULD_HIDE_DESC.equals(mn.desc)) {
                boolean hasRendering = false;
                boolean hasSeat = false;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof LdcInsnNode ldc) {
                        if ("builder_rendering".equals(ldc.cst)) {
                            hasRendering = true;
                        } else if ("builder_seat".equals(ldc.cst)) {
                            hasSeat = true;
                        }
                    }
                }
                return hasRendering && hasSeat;
            }
        }
        throw new IllegalStateException("TargetOperationRepositoryImpl.shouldHide" + SHOULD_HIDE_DESC + " not found");
    }

    private static byte[] patchShouldHide(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("shouldHide".equals(mn.name) && SHOULD_HIDE_DESC.equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks = new ArrayList<>();
                mn.localVariables = null;

                Object[] baseLocals = new Object[] { REPO_IMPL, RESOURCE_KEY };
                LabelNode lFallback = new LabelNode();
                LabelNode lRetTrue = new LabelNode();
                LabelNode lRetFalse = new LabelNode();

                InsnList il = mn.instructions;

                // if (key == null || !key.isFor(Registries.ENTITY_TYPE)) goto lFallback;
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ENTITY_TYPE", "L" + RESOURCE_KEY + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOURCE_KEY, "isFor", "(L" + RESOURCE_KEY + ";)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

                // Identifier id = key.identifier();
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOURCE_KEY, "identifier", "()L" + IDENTIFIER + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));

                // if (!"mts".equals(id.getNamespace())) goto lFallback;
                il.add(new LdcInsnNode("mts"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

                // String path = id.getPath();
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));

                // if ("builder_rendering".equals(path) || "builder_seat".equals(path)) return true;
                il.add(new LdcInsnNode("builder_rendering"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));

                il.add(new LdcInsnNode("builder_seat"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));

                // Fallback: return this.operations.get(key) == TargetOperation.HIDE;
                il.add(lFallback);
                il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, REPO_IMPL, "operations", "Ljava/util/Map;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, TARGET_OP, "HIDE", "L" + TARGET_OP + ";"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetFalse));

                il.add(lRetTrue);
                il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));

                il.add(lRetFalse);
                il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));

                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("Failed to patch TargetOperationRepositoryImpl.shouldHide");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        j = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        jc = Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        if j.is_file() and jc.is_file():
            return str(j), str(jc)
    j = shutil.which("java")
    jc = shutil.which("javac")
    if j and jc:
        return j, jc
    raise RuntimeError("Could not locate java and javac (set JAVA_HOME or PATH)")


def find_asm_jars(extra_dirs: list[Path] | None = None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    candidates: list[Path] = []
    if extra_dirs:
        candidates.extend(extra_dirs)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR")
    if env_dir:
        for part in env_dir.split(os.pathsep):
            if part.strip():
                candidates.append(Path(part.strip()))
    home = Path.home()
    candidates.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            home / ".m2" / "repository" / "org" / "ow2" / "asm",
        ]
    )
    found: dict[str, Path] = {}
    for root in candidates:
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for art in needed:
                if re.match(rf"^{re.escape(art)}-9\.\d+(\.\d+)?\.jar$", name):
                    prev = found.get(art)
                    if prev is None or name > prev.name:
                        found[art] = jar
        if len(found) == len(needed):
            break
    missing = [art for art in needed if art not in found]
    if missing:
        raise RuntimeError(
            f"Missing OW2 ASM 9.x jars: {missing}. Pass --asm-dir <dir> or set OALGOCRAFT_ASM_DIR."
        )
    return [found[art] for art in needed]


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest(-Manifest)?:", ln, re.IGNORECASE)
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        else:
            non_name = [ln for ln in lines if ln.strip() and not ln.startswith("Name:")]
            if non_name:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def run_asm_tool(
    jar_path: Path, mode: str, asm_dirs: list[Path] | None = None
) -> tuple[int, dict[str, bytes], str]:
    java, javac = find_jdk()
    asm_jars = find_asm_jars(asm_dirs)
    sep = ";" if os.name == "nt" else ":"
    asm_cp = sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_p3r_jade_") as td:
        tdir = Path(td)
        src_dir = tdir / "src"
        tool_dir = tdir / "tool"
        work_dir = tdir / "work"
        src_dir.mkdir()
        tool_dir.mkdir()
        work_dir.mkdir()

        java_src = src_dir / "PatchP3rJadeHideMts.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        compile_af = tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            if REPO_IMPL_CLS not in zf.namelist():
                raise RuntimeError(f"Missing expected class {REPO_IMPL_CLS} in {jar_path.name}")
            dst = work_dir / REPO_IMPL_CLS
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(REPO_IMPL_CLS))

        run_af = tdir / "run_cp.txt"
        run_af.write_text(
            '-cp "' + (str(tool_dir) + sep + asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_r = subprocess.run(
            [java, f"@{run_af}", "PatchP3rJadeHideMts", mode, str(work_dir)],
            capture_output=True,
            text=True,
        )
        if mode == "check":
            return rc_r.returncode, {}, (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{rc_r.stdout}\n{rc_r.stderr}")

        out_path = work_dir / REPO_IMPL_CLS
        if not out_path.is_file():
            raise RuntimeError(f"ASM patcher did not emit {REPO_IMPL_CLS}")
        return 0, {REPO_IMPL_CLS: out_path.read_bytes(), MARKER_ENTRY: MARKER_VALUE}, (rc_r.stdout + rc_r.stderr).strip()


def is_jar_patched(jar_path: Path, asm_dirs: list[Path] | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MARKER_ENTRY not in names or zf.read(MARKER_ENTRY) != MARKER_VALUE:
            return False, "marker missing/outdated"
    rc, _, msg = run_asm_tool(jar_path, "check", asm_dirs)
    return rc == 0, msg


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".oalgo_p3r_jade_tmp_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                found.append(p)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r Jade MC 26.4 hide mts:builder_rendering and mts:builder_seat patcher"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Jade jar is patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently to Jade jar")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or Jade-mc26.4-NeoForge-26.4.1.jar path(s)")
    args = parser.parse_args(argv)

    asm_dirs = [Path(d) for d in args.asm_dir]
    jars = collect_target_jars(args.paths)
    if not jars:
        print(f"[p3r-jade-hide-mts] ERROR: no {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        patched, detail = is_jar_patched(jar, asm_dirs)
        if args.check:
            status = "OK" if patched else "PENDING"
            print(f"[p3r-jade-hide-mts] CHECK {status}: {jar.name} ({detail})")
            if not patched:
                pending += 1
        else:
            if patched:
                print(f"[p3r-jade-hide-mts] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = run_asm_tool(jar, "apply", asm_dirs)
            rewrite_jar(jar, updates)
            ok, check_msg = is_jar_patched(jar, asm_dirs)
            if not ok:
                print(
                    f"[p3r-jade-hide-mts] ERROR: post-apply check failed for {jar.name}: {check_msg}",
                    file=sys.stderr,
                )
                return 2
            print(f"[p3r-jade-hide-mts] APPLIED: {jar.name} ({msg}; {check_msg})")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
