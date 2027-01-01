#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for iris-neoforge-1.12.5+mc26.4.1.jar.

Fixes client render WARN under Iris + Refined Storage:
  Skipping SHADOW draw: no Iris shader mapping for pipeline refinedstorage:pipeline/disk_leds

Root cause:
  Refined Storage's `RenderTypes.DISK_LEDS_PIPELINE` (`refinedstorage:pipeline/disk_leds`)
  uses `DefaultVertexFormat.POSITION_COLOR`, `PrimitiveTopology.QUADS`, and opaque
  `DepthStencilState.DEFAULT` (`alpha = 255`) to draw Disk Drive / Disk Interface /
  Portable Grid LED cubes. Earlier `IrisPipelines.oalgo$orFallback` mapped it to
  `ShaderKey.BASIC_COLOR` in main passes but returned `null` for `SHADOW` passes,
  causing `MixinWorldUniforms.iris$checkPipeline` to skip the draw and log a warning.

Fix:
  Transplants a javac-compiled helper
  `oalgo$orFallbackRsDiskLeds(ShaderKey, IrisRenderingPipeline, RenderPipeline, boolean)`
  and marker `oalgo$rsDiskLedsPatched()Z` into `net/irisshaders/iris/pipeline/IrisPipelines`,
  and chains it before the two non-Sodium `ARETURN` sites in `IrisPipelines.getPipeline(...)`
  so `refinedstorage:pipeline/disk_leds` (including optional `/<digits>` OIT suffixes)
  resolves to `ShaderKey.SHADOW_BASIC_COLOR` in `SHADOW` passes and `ShaderKey.BASIC_COLOR`
  in main passes.

  Preserves all existing `IrisPipelines` fallback hooks (`oalgo$orFallback`,
  `oalgo$orFallbackRenderVulkan`, `oalgo$orFallbackVeil`) untouched so every prior
  Iris patcher continues to pass `--check == 0`.

ASM / JAR invariants:
  - Uses `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
    (NEVER `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Transplanted methods are compiled by Temurin `javac` so StackMapTable frames are exact.
  - Verified with `CheckClassAdapter`, `BasicVerifier`, `major <= 69`, and binary duplicate
    `(name, desc)` member checks.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` on nested JARs
    (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`) and directories.

Usage:
  python port/tools/patch_iris_rs_disk_leds_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_iris_rs_disk_leds_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_iris_rs_disk_leds_26_4.py --self-test <jar_or_mods_dir>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / precondition mismatch
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "iris-neoforge-1.12.5+mc26.4.1.jar"
TARGET_CLASS = "net/irisshaders/iris/pipeline/IrisPipelines.class"

STUB_SOURCES: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public class Identifier {
    public String getNamespace() { return null; }
    public String getPath() { return null; }
}
""",
    "com/mojang/blaze3d/pipeline/RenderPipeline.java": r"""
package com.mojang.blaze3d.pipeline;
import net.minecraft.resources.Identifier;
public class RenderPipeline {
    public Identifier getLocation() { return null; }
}
""",
    "net/irisshaders/iris/pipeline/IrisRenderingPipeline.java": r"""
package net.irisshaders.iris.pipeline;
public class IrisRenderingPipeline {}
""",
    "net/irisshaders/iris/pipeline/programs/ShaderKey.java": r"""
package net.irisshaders.iris.pipeline.programs;
public final class ShaderKey {
    public static final ShaderKey BASIC_COLOR = null;
    public static final ShaderKey SHADOW_BASIC_COLOR = null;
}
""",
    "net/irisshaders/iris/pipeline/IrisPipelines.java": r"""
package net.irisshaders.iris.pipeline;
import com.mojang.blaze3d.pipeline.RenderPipeline;
import net.irisshaders.iris.pipeline.programs.ShaderKey;
import net.minecraft.resources.Identifier;

public class IrisPipelines {
    private static ShaderKey oalgo$orFallbackRsDiskLeds(
            ShaderKey existing,
            IrisRenderingPipeline iris,
            RenderPipeline pipeline,
            boolean shadow) {
        if (existing != null || pipeline == null) {
            return existing;
        }
        Identifier loc = pipeline.getLocation();
        if (loc == null) {
            return null;
        }
        String ns = loc.getNamespace();
        String rawPath = loc.getPath();
        if (!"refinedstorage".equals(ns) || rawPath == null) {
            return null;
        }
        String path = rawPath;
        int slash = rawPath.lastIndexOf('/');
        if (slash > 0 && slash + 1 < rawPath.length()) {
            boolean allDigits = true;
            for (int i = slash + 1; i < rawPath.length(); i++) {
                char c = rawPath.charAt(i);
                if (c < '0' || c > '9') {
                    allDigits = false;
                    break;
                }
            }
            if (allDigits) {
                path = rawPath.substring(0, slash);
            }
        }
        if ("pipeline/disk_leds".equals(path)) {
            return shadow ? ShaderKey.SHADOW_BASIC_COLOR : ShaderKey.BASIC_COLOR;
        }
        return null;
    }

    public static boolean oalgo$rsDiskLedsPatched() {
        return true;
    }
}
""",
}

PATCHER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchIrisRsDiskLeds {
    static final String OWNER = "net/irisshaders/iris/pipeline/IrisPipelines";
    static final String GET_PIPELINE_DESC =
        "(Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
        + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;"
        + "Lnet/irisshaders/iris/targets/WorldRenderTargets$Phase;)"
        + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;";
    static final String HELPER_NAME = "oalgo$orFallbackRsDiskLeds";
    static final String HELPER_DESC =
        "(Lnet/irisshaders/iris/pipeline/programs/ShaderKey;"
        + "Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
        + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;Z)"
        + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;";
    static final String MARKER_NAME = "oalgo$rsDiskLedsPatched";
    static final String MARKER_DESC = "()Z";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
        }
        return mn;
    }

    static int countHelperCalls(MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(OWNER)
                    && mi.name.equals(HELPER_NAME)
                    && mi.desc.equals(HELPER_DESC)) {
                hits++;
            }
        }
        return hits;
    }

    static void verifyClass(byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inClass = Path.of(args[1]);
        Path stubClass = Path.of(args[2]);
        Path outClass = Path.of(args[3]);

        byte[] origBytes = Files.readAllBytes(inClass);
        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode getPipeline = requireMethod(cn, "getPipeline", GET_PIPELINE_DESC);
        boolean hasMarker = findMethod(cn, MARKER_NAME, MARKER_DESC) != null;
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        int callSites = countHelperCalls(getPipeline);

        if (hasMarker && hasHelper && callSites == 2) {
            verifyClass(origBytes);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            if (hasMarker || hasHelper || callSites != 0) {
                System.err.println("PRECOND_FAIL partial state: marker=" + hasMarker
                    + " helper=" + hasHelper + " sites=" + callSites);
                System.exit(2);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (hasMarker || hasHelper || callSites != 0) {
            throw new IllegalStateException("Partial patch state: marker=" + hasMarker
                + " helper=" + hasHelper + " sites=" + callSites);
        }

        ClassNode stub = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(stubClass)).accept(stub, 0);
        cn.methods.add(requireMethod(stub, HELPER_NAME, HELPER_DESC));
        cn.methods.add(requireMethod(stub, MARKER_NAME, MARKER_DESC));

        List<AbstractInsnNode> anchors = new ArrayList<>();
        String[] chainNames = { "oalgo$orFallbackVeil", "oalgo$orFallbackRenderVulkan", "oalgo$orFallback" };
        for (String prevName : chainNames) {
            anchors.clear();
            for (AbstractInsnNode n = getPipeline.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && OWNER.equals(mi.owner)
                        && prevName.equals(mi.name)
                        && HELPER_DESC.equals(mi.desc)) {
                    anchors.add(mi);
                }
            }
            if (anchors.size() == 2) {
                break;
            }
        }
        if (anchors.size() != 2) {
            throw new IllegalStateException("Expected 2 fallback chain anchors in getPipeline, found " + anchors.size());
        }
        for (AbstractInsnNode anchor : anchors) {
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            getPipeline.instructions.insert(anchor, hook);
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verifyClass(patched);
        Files.write(outClass, patched);
        System.out.println("PATCHED sites=2");
    }
}
"""


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    low = name.lower()
    if (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise RuntimeError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(info.filename, info.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in output JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_tools(tmp: Path, asm_dir: str | None) -> tuple[str, str, Path]:
    asm_cp = find_asm_classpath(asm_dir)
    javac, java_exe = find_java_tools()

    stub_src = tmp / "stub_src"
    stub_out = tmp / "stub_out"
    stub_out.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-d", str(stub_out), *stub_files], check=True)

    patch_src = tmp / "PatchIrisRsDiskLeds.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_class = stub_out / "net/irisshaders/iris/pipeline/IrisPipelines.class"
    return cp, java_exe, stub_class


def resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def run_mode(jar_path: Path, apply: bool, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        in_bytes = zf.read(TARGET_CLASS)
    in_class = tmp / "in.class"
    out_class = tmp / "out.class"
    if out_class.exists():
        out_class.unlink()
    in_class.write_bytes(in_bytes)
    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "PatchIrisRsDiskLeds", mode, str(in_class), str(stub_class), str(out_class)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 0:
        if apply and out_class.exists():
            new_bytes = out_class.read_bytes()
            if new_bytes != in_bytes:
                rewrite_jar_clean(jar_path, {TARGET_CLASS: new_bytes})
                print(f"PATCHED {jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
                return 0
        print(f"OK {jar_path.name}: {msg}")
        return 0
    if not apply and proc.returncode == 1:
        print(f"UNPATCHED {jar_path.name}: {msg}")
        return 1
    print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
    return 2


def run_self_test(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    work1 = tmp / "st1.jar"
    work2 = tmp / "st2.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)

    c0 = run_mode(work1, False, cp, java_exe, stub_class, tmp)
    if c0 != 1:
        print(f"SELF_TEST FAIL: expected unpatched exit 1, got {c0}", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_class, tmp) != 0:
        return 2
    if run_mode(work2, True, cp, java_exe, stub_class, tmp) != 0:
        return 2
    sha1 = sha256_file(work1)
    sha2 = sha256_file(work2)
    if sha1 != sha2:
        print(f"SELF_TEST FAIL: non-deterministic output {sha1} != {sha2}", file=sys.stderr)
        return 2
    if run_mode(work1, False, cp, java_exe, stub_class, tmp) != 0:
        print("SELF_TEST FAIL: check after apply != 0", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_class, tmp) != 0:
        return 2
    if sha256_file(work1) != sha1:
        print("SELF_TEST FAIL: non-idempotent second apply", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as old, zipfile.ZipFile(work1, "r") as new:
        old_names = [n for n in old.namelist() if not is_signature_entry(n)]
        if old_names != new.namelist():
            print("SELF_TEST FAIL: unexpected entry list diff", file=sys.stderr)
            return 2
        for n in old_names:
            if n != TARGET_CLASS and old.read(n) != new.read(n):
                print(f"SELF_TEST FAIL: unrelated entry modified: {n}", file=sys.stderr)
                return 2
        bad_jij = [
            i.filename for i in new.infolist()
            if i.filename.lower().startswith(("meta-inf/jarjar/", "meta-inf/jars/"))
            and i.filename.lower().endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            print(f"SELF_TEST FAIL: deflated nested jars: {bad_jij}", file=sys.stderr)
            return 2
    print(f"SELF_TEST PASS: NEG=True DET=True IDEM=True NESTED_STORED=True sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run NEG/apply/DET/IDEM/check on temp copies")
    parser.add_argument("target", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_iris_rs_leds_") as td:
            tmp = Path(td)
            cp, java_exe, stub_class = compile_tools(tmp, args.asm_dir)
            if args.self_test:
                return run_self_test(jar_path, cp, java_exe, stub_class, tmp)
            return run_mode(jar_path, args.apply, cp, java_exe, stub_class, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
