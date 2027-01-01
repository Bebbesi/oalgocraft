#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for kaira-fractal-vulkan-26.4-1.0.0.jar.

Task: perf/kairavk-shadow-sort-skip

Root cause:
  During Iris shadow passes (`ShadowRenderer.renderShadowPass`), translucent draws
  uploaded via `StagedVertexBuffer.upload` still invoke KairaVK's
  `StagedVertexBufferMixin.kaira$tryWriteStagedSortedIndices`, which delegates to
  `KairaCoreSortPool.writeStagedSortedIndices` (`nativeDecodeQuadCentroids` +
  `nativeRadixSortIndirect32`). Shadow depth passes do not require back-to-front
  translucent quad sorting, wasting ~2.47% of Render thread time.

Fix:
  1. Transplants cached `MethodHandle` Iris shadow-pass detection
     (`IrisApi.getInstance().isRenderingShadowPass()`, safe `false` fallback when
     Iris is absent) and a direct sequential/identity quad index writer
     (`oalgo$tryWriteShadowSequentialIndices`) into
     `com/kaira/vk/bootstrap/KairaIrisState`, plus marker
     `oalgo$shadowSortSkipPatched()Z`.
  2. Hooks `com/kaira/vk/mixin/StagedVertexBufferMixin.kaira$tryWriteStagedSortedIndices`
     immediately before `KairaBootstrap.engine()` to call
     `KairaIrisState.oalgo$tryWriteShadowSequentialIndices(draw, indexBuffer, baseIndexOffset)`
     and return `true` when it writes the sequential quad indices (`0,1,2,2,3,0` per quad),
     skipping both native centroid decode/radix sort and vanilla Java fallback while
     rendering every shadow translucent quad with zero missing geometry.

Safety invariants:
  - Uses `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` or
    `EXPAND_FRAMES`), explicit `FrameNode(F_SAME)`, and verifies every modified class
    with OW2 ASM `CheckClassAdapter` + `BasicVerifier` and classfile major <= 69.
  - Preserves `ZIP_STORED` for nested JARs (`META-INF/jarjar/*.jar`), strips `.SF/.RSA/.DSA/.EC`
    signatures, and performs atomic temp-file replacement.
  - Leaves `indexBuffer.position()` untouched on any fallback (`false` return).

Usage:
  python port/tools/patch_kairavk_shadow_sort_skip_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_kairavk_shadow_sort_skip_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_kairavk_shadow_sort_skip_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "kaira-fractal-vulkan-26.4-1.0.0.jar"
IRIS_STATE_CLASS = "com/kaira/vk/bootstrap/KairaIrisState.class"
STAGED_MIXIN_CLASS = "com/kaira/vk/mixin/StagedVertexBufferMixin.class"

STUB_SOURCES: dict[str, str] = {
    "com/mojang/renderpearl/api/pipeline/IndexType.java": r"""
package com.mojang.renderpearl.api.pipeline;
public enum IndexType {
    SHORT,
    INT
}
""",
    "com/kaira/vk/mixin/StagedVertexBufferDrawAccessor.java": r"""
package com.kaira.vk.mixin;
import com.mojang.renderpearl.api.pipeline.IndexType;
public interface StagedVertexBufferDrawAccessor {
    int kaira$getVertexCount();
    int kaira$getIndexOffset();
    IndexType kaira$invokeIndexType();
}
""",
    "com/kaira/vk/bootstrap/KairaIrisState.java": r"""
package com.kaira.vk.bootstrap;

import com.kaira.vk.mixin.StagedVertexBufferDrawAccessor;
import com.mojang.renderpearl.api.pipeline.IndexType;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.nio.ByteBuffer;

public final class KairaIrisState {
    private static volatile int oalgo$irisState;
    private static MethodHandle oalgo$irisGetInstance;
    private static MethodHandle oalgo$irisIsShadowPass;

    private KairaIrisState() {}

    public static boolean oalgo$shadowSortSkipPatched() {
        return true;
    }

    private static boolean oalgo$isIrisShadowPass() {
        int state = oalgo$irisState;
        if (state == 0) {
            try {
                Class<?> apiCls = Class.forName(
                    "net.irisshaders.iris.api.v0.IrisApi",
                    false,
                    KairaIrisState.class.getClassLoader()
                );
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                MethodHandle getInst = lookup
                    .findStatic(apiCls, "getInstance", MethodType.methodType(apiCls))
                    .asType(MethodType.methodType(Object.class));
                MethodHandle isShadow = lookup
                    .findVirtual(apiCls, "isRenderingShadowPass", MethodType.methodType(boolean.class))
                    .asType(MethodType.methodType(boolean.class, Object.class));
                oalgo$irisGetInstance = getInst;
                oalgo$irisIsShadowPass = isShadow;
                oalgo$irisState = 1;
                state = 1;
            } catch (Throwable t) {
                oalgo$irisState = 2;
                return false;
            }
        }
        if (state != 1) {
            return false;
        }
        try {
            Object api = oalgo$irisGetInstance.invokeExact();
            if (api == null) {
                return false;
            }
            return (boolean) oalgo$irisIsShadowPass.invokeExact(api);
        } catch (Throwable t) {
            return false;
        }
    }

    public static boolean oalgo$tryWriteShadowSequentialIndices(
            StagedVertexBufferDrawAccessor draw,
            ByteBuffer indexBuffer,
            int baseIndexOffset) {
        if (!oalgo$isIrisShadowPass()) {
            return false;
        }
        if (draw == null || indexBuffer == null) {
            return false;
        }
        int vertexCount = draw.kaira$getVertexCount();
        if (vertexCount < 0 || (vertexCount & 3) != 0) {
            return false;
        }
        IndexType indexType = draw.kaira$invokeIndexType();
        if (indexType != IndexType.SHORT && indexType != IndexType.INT) {
            return false;
        }
        int quadCount = vertexCount >>> 2;
        int startPos = baseIndexOffset + draw.kaira$getIndexOffset();
        int bytesPerQuad = (indexType == IndexType.SHORT) ? 12 : 24;
        long totalBytes = (long) quadCount * (long) bytesPerQuad;
        if (startPos < 0 || totalBytes > (long) indexBuffer.limit() - (long) startPos) {
            return false;
        }
        indexBuffer.position(startPos);
        if (indexType == IndexType.SHORT) {
            for (int v = 0; v < vertexCount; v += 4) {
                indexBuffer.putShort((short) v);
                indexBuffer.putShort((short) (v + 1));
                indexBuffer.putShort((short) (v + 2));
                indexBuffer.putShort((short) (v + 2));
                indexBuffer.putShort((short) (v + 3));
                indexBuffer.putShort((short) v);
            }
        } else {
            for (int v = 0; v < vertexCount; v += 4) {
                indexBuffer.putInt(v);
                indexBuffer.putInt(v + 1);
                indexBuffer.putInt(v + 2);
                indexBuffer.putInt(v + 2);
                indexBuffer.putInt(v + 3);
                indexBuffer.putInt(v);
            }
        }
        return true;
    }
}
""",
}

PATCHER_JAVA = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchKairaVkShadowSortSkip {
    private static final String IRIS_STATE_OWNER = "com/kaira/vk/bootstrap/KairaIrisState";
    private static final String MARKER_METHOD = "oalgo$shadowSortSkipPatched";
    private static final String MARKER_DESC = "()Z";
    private static final String HELPER_METHOD = "oalgo$tryWriteShadowSequentialIndices";
    private static final String HELPER_DESC =
        "(Lcom/kaira/vk/mixin/StagedVertexBufferDrawAccessor;Ljava/nio/ByteBuffer;I)Z";
    private static final String SHADOW_CHECK_METHOD = "oalgo$isIrisShadowPass";
    private static final String SHADOW_CHECK_DESC = "()Z";
    private static final String TARGET_METHOD = "kaira$tryWriteStagedSortedIndices";
    private static final String TARGET_DESC = "(Ljava/lang/Object;Ljava/nio/ByteBuffer;I)Z";
    private static final int MAX_CLASS_MAJOR = 69;

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) {
                return f;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return m;
    }

    private static FieldNode requireField(ClassNode cn, String name, String desc) {
        FieldNode f = findField(cn, name, desc);
        if (f == null) {
            throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
        }
        return f;
    }

    private static boolean hasShadowHook(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && IRIS_STATE_OWNER.equals(mi.owner)
                    && HELPER_METHOD.equals(mi.name)
                    && HELPER_DESC.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyClass(byte[] bytecode, String label) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int major = cn.version & 0xFFFF;
        if (major > MAX_CLASS_MAJOR) {
            throw new IllegalStateException(label + " classfile major " + major + " > " + MAX_CLASS_MAJOR);
        }

        // CheckClassAdapter structural verification (labels, descriptors, frames, stack map integrity)
        new ClassReader(bytecode).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        // BasicVerifier dataflow verification on every method
        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, m);
        }
    }

    private static byte[] patchIrisState(byte[] inBytes, byte[] stubBytes) throws Exception {
        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (findMethod(cn, MARKER_METHOD, MARKER_DESC) != null) {
            return null;
        }

        ClassNode stub = new ClassNode();
        new ClassReader(stubBytes).accept(stub, 0);

        String[][] fields = {
            {"oalgo$irisState", "I"},
            {"oalgo$irisGetInstance", "Ljava/lang/invoke/MethodHandle;"},
            {"oalgo$irisIsShadowPass", "Ljava/lang/invoke/MethodHandle;"},
        };
        for (String[] fd : fields) {
            if (findField(cn, fd[0], fd[1]) == null) {
                cn.fields.add(requireField(stub, fd[0], fd[1]));
            }
        }

        String[][] methods = {
            {MARKER_METHOD, MARKER_DESC},
            {SHADOW_CHECK_METHOD, SHADOW_CHECK_DESC},
            {HELPER_METHOD, HELPER_DESC},
        };
        for (String[] md : methods) {
            if (findMethod(cn, md[0], md[1]) == null) {
                cn.methods.add(requireMethod(stub, md[0], md[1]));
            }
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, IRIS_STATE_OWNER);
        return out;
    }

    private static byte[] patchStagedMixin(byte[] inBytes) throws Exception {
        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = requireMethod(cn, TARGET_METHOD, TARGET_DESC);
        if (hasShadowHook(target)) {
            return null;
        }

        List<MethodInsnNode> anchors = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/kaira/vk/bootstrap/KairaBootstrap".equals(mi.owner)
                    && "engine".equals(mi.name)
                    && "()Lcom/kaira/vk/bootstrap/KairaEngineSPI;".equals(mi.desc)) {
                anchors.add(mi);
            }
        }
        if (anchors.size() != 1) {
            throw new IllegalStateException(
                "Expected exactly 1 KairaBootstrap.engine() call in " + TARGET_METHOD + ", found " + anchors.size());
        }

        MethodInsnNode anchor = anchors.get(0);
        LabelNode afterShadow = new LabelNode();
        InsnList hook = new InsnList();
        hook.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hook.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRIS_STATE_OWNER, HELPER_METHOD, HELPER_DESC, false));
        hook.add(new JumpInsnNode(Opcodes.IFEQ, afterShadow));
        hook.add(new InsnNode(Opcodes.ICONST_1));
        hook.add(new InsnNode(Opcodes.IRETURN));
        hook.add(afterShadow);
        hook.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        target.instructions.insertBefore(anchor, hook);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path irisIn = Path.of(args[1]);
        Path mixinIn = Path.of(args[2]);
        Path stubClass = Path.of(args[3]);
        Path irisOut = Path.of(args[4]);
        Path mixinOut = Path.of(args[5]);

        byte[] irisBytes = Files.readAllBytes(irisIn);
        byte[] mixinBytes = Files.readAllBytes(mixinIn);

        ClassNode irisCn = new ClassNode();
        new ClassReader(irisBytes).accept(irisCn, 0);
        boolean irisPatched = findMethod(irisCn, MARKER_METHOD, MARKER_DESC) != null
            && findMethod(irisCn, HELPER_METHOD, HELPER_DESC) != null
            && findMethod(irisCn, SHADOW_CHECK_METHOD, SHADOW_CHECK_DESC) != null;

        ClassNode mixinCn = new ClassNode();
        new ClassReader(mixinBytes).accept(mixinCn, 0);
        MethodNode target = requireMethod(mixinCn, TARGET_METHOD, TARGET_DESC);
        boolean mixinPatched = hasShadowHook(target);

        if ("check".equals(mode)) {
            if (irisPatched && mixinPatched) {
                verifyClass(irisBytes, IRIS_STATE_OWNER);
                verifyClass(mixinBytes, mixinCn.name);
                System.out.println("PATCHED irisState=true stagedMixin=true");
                System.exit(0);
            }
            System.out.println("UNPATCHED irisState=" + irisPatched + " stagedMixin=" + mixinPatched);
            System.exit(1);
        }

        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        if (irisPatched && mixinPatched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        byte[] stubBytes = Files.readAllBytes(stubClass);
        byte[] newIris = patchIrisState(irisBytes, stubBytes);
        byte[] newMixin = patchStagedMixin(mixinBytes);

        Files.write(irisOut, newIris != null ? newIris : irisBytes);
        Files.write(mixinOut, newMixin != null ? newMixin : mixinBytes);
        System.out.println("PATCHED irisState=" + (newIris != null) + " stagedMixin=" + (newMixin != null));
    }
}
"""


def compile_tools(tmp: Path) -> tuple[str, str, Path]:
    asm_cp = find_asm_classpath()
    javac, java_exe = find_java_tools()

    stub_src_dir = tmp / "stub_src"
    stub_out_dir = tmp / "stub_out"
    stub_out_dir.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-d", str(stub_out_dir), *stub_files], check=True)

    patch_src = tmp / "PatchKairaVkShadowSortSkip.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_class = stub_out_dir / IRIS_STATE_CLASS
    return cp, java_exe, stub_class


def resolve_jar(target: str) -> Path:
    p = Path(target)
    return p / JAR_NAME if p.is_dir() else p


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                fn_low = info.filename.lower()
                if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                    stored_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    stored_info.compress_type = zipfile.ZIP_STORED
                    stored_info.external_attr = info.external_attr
                    stored_info.create_system = info.create_system
                    stored_info.comment = info.comment
                    write_zip_entry(zout, stored_info, data)
                else:
                    write_zip_entry(zout, info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            fn_low = info.filename.lower()
            if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(info.filename)
    return bad


def run_check(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (IRIS_STATE_CLASS, STAGED_MIXIN_CLASS):
            if req not in names:
                print(f"ERROR: Missing {req} in {jar_path}", file=sys.stderr)
                return 2
        iris_in = tmp / "iris_in.class"
        mixin_in = tmp / "mixin_in.class"
        iris_out = tmp / "iris_out.class"
        mixin_out = tmp / "mixin_out.class"
        iris_in.write_bytes(zf.read(IRIS_STATE_CLASS))
        mixin_in.write_bytes(zf.read(STAGED_MIXIN_CLASS))
    proc = subprocess.run(
        [
            java_exe,
            "-cp",
            cp,
            "PatchKairaVkShadowSortSkip",
            "check",
            str(iris_in),
            str(mixin_in),
            str(stub_class),
            str(iris_out),
            str(mixin_out),
        ],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 0:
        print(f"OK {jar_path.name}: {msg}")
        return 0
    if proc.returncode == 1:
        print(f"UNPATCHED {jar_path.name}: {msg}")
        return 1
    print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
    return 2


def run_apply(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (IRIS_STATE_CLASS, STAGED_MIXIN_CLASS):
            if req not in names:
                print(f"ERROR: Missing {req} in {jar_path}", file=sys.stderr)
                return 2
        iris_bytes = zf.read(IRIS_STATE_CLASS)
        mixin_bytes = zf.read(STAGED_MIXIN_CLASS)
    iris_in = tmp / "iris_in.class"
    mixin_in = tmp / "mixin_in.class"
    iris_out = tmp / "iris_out.class"
    mixin_out = tmp / "mixin_out.class"
    iris_in.write_bytes(iris_bytes)
    mixin_in.write_bytes(mixin_bytes)
    proc = subprocess.run(
        [
            java_exe,
            "-cp",
            cp,
            "PatchKairaVkShadowSortSkip",
            "apply",
            str(iris_in),
            str(mixin_in),
            str(stub_class),
            str(iris_out),
            str(mixin_out),
        ],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2
    if "ALREADY_PATCHED" in proc.stdout:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    new_iris = iris_out.read_bytes()
    new_mixin = mixin_out.read_bytes()
    if new_iris == iris_bytes and new_mixin == mixin_bytes:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_clean(
        jar_path,
        {
            IRIS_STATE_CLASS: new_iris,
            STAGED_MIXIN_CLASS: new_mixin,
        },
    )
    bad_nested = verify_nested_jars(jar_path)
    if bad_nested:
        print(f"ERROR: nested JARs not ZIP_STORED in {jar_path.name}: {bad_nested}", file=sys.stderr)
        return 2
    print(f"PATCHED {jar_path.name}: {msg}")
    return 0


def run_self_test(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    work = tmp / "selftest.jar"
    shutil.copy2(jar_path, work)
    c0 = run_check(work, cp, java_exe, stub_class, tmp)
    if c0 != 1:
        print(f"SELF-TEST FAIL: expected unpatched exit 1, got {c0}", file=sys.stderr)
        return 2
    a1 = run_apply(work, cp, java_exe, stub_class, tmp)
    if a1 != 0:
        print(f"SELF-TEST FAIL: first apply returned {a1}", file=sys.stderr)
        return 2
    sha1 = sha256_file(work)
    c1 = run_check(work, cp, java_exe, stub_class, tmp)
    if c1 != 0:
        print(f"SELF-TEST FAIL: check after apply returned {c1}", file=sys.stderr)
        return 2
    a2 = run_apply(work, cp, java_exe, stub_class, tmp)
    if a2 != 0:
        print(f"SELF-TEST FAIL: second apply returned {a2}", file=sys.stderr)
        return 2
    sha2 = sha256_file(work)
    if sha1 != sha2:
        print(f"SELF-TEST FAIL: non-idempotent apply {sha1} != {sha2}", file=sys.stderr)
        return 2
    bad_nested = verify_nested_jars(work)
    if bad_nested:
        print(f"SELF-TEST FAIL: deflated nested jars {bad_nested}", file=sys.stderr)
        return 2
    print(f"SELF-TEST PASS: NEG=True IDEM=True NESTED_STORED=True sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="apply patch in place")
    mode.add_argument("--self-test", action="store_true", help="run NEG/apply/IDEM/check on temp copy")
    parser.add_argument("target", help="KairaVK JAR path or mods directory")
    args = parser.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_kairavk_shadow_sort_") as td:
            tmp = Path(td)
            cp, java_exe, stub_class = compile_tools(tmp)
            if args.check:
                return run_check(jar_path, cp, java_exe, stub_class, tmp)
            if args.apply:
                return run_apply(jar_path, cp, java_exe, stub_class, tmp)
            return run_self_test(jar_path, cp, java_exe, stub_class, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
