#!/usr/bin/env python3
"""Deterministic ASM patcher for Goety 3.2.3 on MC 26.4 (NeoForge).

Fixes incomplete vertex crashes in GoetyBufferSource:
  java.lang.IllegalStateException: Missing elements in vertex: UV2, UV3, Normal, LineWidth
  at com.mojang.blaze3d.vertex.BufferBuilder.endLastVertex(...)

Root cause:
  1. GoetyBufferSource$RecordingConsumer records calls to addVertex/setColor/setUv/...
     into GoetyBufferSource$VertexRecord, drops setUv3(float, float) as a no-op, and
     GoetyBufferSource.lambda$endBatch$0 only replays elements whose has* flag was set.
  2. In MC 26.4, BufferBuilder.endLastVertex() throws IllegalStateException if ANY
     element required by the RenderType's VertexFormat (Color, UV0, UV1, UV2, UV3,
     Normal, LineWidth) was omitted, while BufferBuilder.beginElement(id) silently
     no-ops for elements absent from the format.
  3. GoetyBufferSource.line(...) omits setLineWidth(1.0F) required by MC 26.4's
     POSITION_COLOR_NORMAL_LINE_WIDTH format for RenderTypes.lines().

Fix (zero mixins, ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  - GoetyBufferSource$VertexRecord: add hasUv3/u3/v3 fields and initialize safe
    defaults in <init>() (white opaque color, NO_OVERLAY u1=0/v1=10, FULL_BRIGHT
    u2=240/v2=240, u=v=u3=v3=0f, unit up normal (0, 1, 0), lineWidth=1.0f).
  - GoetyBufferSource$RecordingConsumer.setUv3(FF): record u3/v3 on current record.
  - GoetyBufferSource.lambda$endBatch$0: emit all 8 vertex elements for every
    recorded vertex so BufferBuilder.elementsToFill is always 0 for any MC 26.4
    VertexFormat while preserving caller-supplied values.
  - GoetyBufferSource.line(...): chain setLineWidth(1.0F) onto both line endpoints.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

TARGET_CLASSES = (
    "com/Polarice3/Goety/client/render/GoetyBufferSource.class",
    "com/Polarice3/Goety/client/render/GoetyBufferSource$RecordingConsumer.class",
    "com/Polarice3/Goety/client/render/GoetyBufferSource$VertexRecord.class",
)

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class GoetyVertexPatcher implements Opcodes {
    private static final String OWNER = "com/Polarice3/Goety/client/render/GoetyBufferSource";
    private static final String REC_CONSUMER = OWNER + "$RecordingConsumer";
    private static final String VERTEX_RECORD = OWNER + "$VertexRecord";
    private static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String VERTEX_CONSUMER_DESC = "L" + VERTEX_CONSUMER + ";";
    private static final String POSE_DESC = "Lcom/mojang/blaze3d/vertex/PoseStack$Pose;";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: GoetyVertexPatcher <check|apply> <dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        boolean pending = run(dir, apply);
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(path, cw.toByteArray());
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFieldPut(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTFIELD
                    && owner.equals(fi.owner)
                    && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean run(Path dir, boolean apply) throws IOException {
        Path pMain = dir.resolve(OWNER + ".class");
        Path pRec = dir.resolve(REC_CONSUMER + ".class");
        Path pVert = dir.resolve(VERTEX_RECORD + ".class");

        ClassNode cnMain = readClass(pMain);
        ClassNode cnRec = readClass(pRec);
        ClassNode cnVert = readClass(pVert);

        // Precondition checks on expected fields and methods
        String[] requiredVertFields = {
            "x", "y", "z", "r", "g", "b", "a", "u", "v", "u1", "v1", "u2", "v2", "nx", "ny", "nz", "lineWidth"
        };
        for (String fname : requiredVertFields) {
            if (findField(cnVert, fname) == null) {
                throw new IllegalStateException("VertexRecord missing field: " + fname);
            }
        }
        if (findField(cnRec, "current") == null) {
            throw new IllegalStateException("RecordingConsumer missing field: current");
        }

        MethodNode vertInit = requireMethod(cnVert, "<init>", "()V");
        MethodNode recSetUv3 = requireMethod(cnRec, "setUv3", "(FF)" + VERTEX_CONSUMER_DESC);
        MethodNode endBatchLambda = requireMethod(
                cnMain,
                "lambda$endBatch$0",
                "(Ljava/util/List;" + POSE_DESC + VERTEX_CONSUMER_DESC + ")V");
        MethodNode lineMethod = requireMethod(
                cnMain,
                "line",
                "(" + VERTEX_CONSUMER_DESC + POSE_DESC + "FFFFFFFFFF)V");

        boolean vertDone = findField(cnVert, "hasUv3") != null
                && findField(cnVert, "u3") != null
                && findField(cnVert, "v3") != null
                && hasFieldPut(vertInit, VERTEX_RECORD, "lineWidth");
        boolean recDone = hasFieldPut(recSetUv3, VERTEX_RECORD, "hasUv3")
                && hasFieldPut(recSetUv3, VERTEX_RECORD, "u3")
                && hasFieldPut(recSetUv3, VERTEX_RECORD, "v3");
        boolean lambdaDone = hasMethodCall(endBatchLambda, VERTEX_CONSUMER, "setUv3", "(FF)" + VERTEX_CONSUMER_DESC);
        boolean lineDone = hasMethodCall(lineMethod, VERTEX_CONSUMER, "setLineWidth", "(F)" + VERTEX_CONSUMER_DESC);

        if (vertDone && recDone && lambdaDone && lineDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // 1. Patch VertexRecord: add hasUv3/u3/v3 fields & initialize safe defaults in <init>()
        if (!vertDone) {
            if (findField(cnVert, "hasUv3") == null) {
                cnVert.fields.add(new FieldNode(0, "hasUv3", "Z", null, null));
            }
            if (findField(cnVert, "u3") == null) {
                cnVert.fields.add(new FieldNode(0, "u3", "F", null, null));
            }
            if (findField(cnVert, "v3") == null) {
                cnVert.fields.add(new FieldNode(0, "v3", "F", null, null));
            }

            vertInit.instructions.clear();
            vertInit.tryCatchBlocks.clear();
            if (vertInit.localVariables != null) {
                vertInit.localVariables.clear();
            }
            InsnList il = vertInit.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            // Default opaque white color (255, 255, 255, 255)
            for (String ch : new String[]{"r", "g", "b", "a"}) {
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new IntInsnNode(SIPUSH, 255));
                il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, ch, "I"));
            }
            // Default OverlayTexture.NO_OVERLAY: u1=0, v1=10
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "u1", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 10));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "v1", "I"));
            // Default LightTexture.FULL_BRIGHT: u2=240, v2=240
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(SIPUSH, 240));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "u2", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(SIPUSH, 240));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "v2", "I"));
            // Default unit up normal (0f, 1f, 0f)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(FCONST_1));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "ny", "F"));
            // Default line width 1.0f
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(FCONST_1));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "lineWidth", "F"));
            il.add(new InsnNode(RETURN));
            writeClass(pVert, cnVert);
        }

        // 2. Patch RecordingConsumer.setUv3(FF) to record u3/v3 instead of no-oping
        if (!recDone) {
            recSetUv3.instructions.clear();
            recSetUv3.tryCatchBlocks.clear();
            if (recSetUv3.localVariables != null) {
                recSetUv3.localVariables.clear();
            }
            LabelNode lRet = new LabelNode();
            InsnList il = recSetUv3.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REC_CONSUMER, "current", "L" + VERTEX_RECORD + ";"));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REC_CONSUMER, "current", "L" + VERTEX_RECORD + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "hasUv3", "Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REC_CONSUMER, "current", "L" + VERTEX_RECORD + ";"));
            il.add(new VarInsnNode(FLOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "u3", "F"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REC_CONSUMER, "current", "L" + VERTEX_RECORD + ";"));
            il.add(new VarInsnNode(FLOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, VERTEX_RECORD, "v3", "F"));
            il.add(lRet);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            writeClass(pRec, cnRec);
        }

        // 3. Patch GoetyBufferSource.lambda$endBatch$0 and line(...)
        boolean mainDirty = false;
        if (!lambdaDone) {
            endBatchLambda.instructions.clear();
            endBatchLambda.tryCatchBlocks.clear();
            if (endBatchLambda.localVariables != null) {
                endBatchLambda.localVariables.clear();
            }
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            Object[] loopLocals = new Object[]{
                "java/util/List",
                "com/mojang/blaze3d/vertex/PoseStack$Pose",
                VERTEX_CONSUMER,
                "java/util/Iterator"
            };
            InsnList il = endBatchLambda.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, VERTEX_RECORD));
            il.add(new VarInsnNode(ASTORE, 4));

            // vc.addVertex(rec.x, rec.y, rec.z)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "x", "F"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "y", "F"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "z", "F"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFF)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setColor(rec.r, rec.g, rec.b, rec.a)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "r", "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "g", "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "b", "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "a", "I"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setColor", "(IIII)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setUv(rec.u, rec.v)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "u", "F"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "v", "F"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setUv", "(FF)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setUv1(rec.u1, rec.v1)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "u1", "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "v1", "I"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setUv1", "(II)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setUv2(rec.u2, rec.v2)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "u2", "I"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "v2", "I"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setUv2", "(II)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setUv3(rec.u3, rec.v3)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "u3", "F"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "v3", "F"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setUv3", "(FF)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setNormal(rec.nx, rec.ny, rec.nz)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "nx", "F"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "ny", "F"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "nz", "F"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setNormal", "(FFF)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            // vc.setLineWidth(rec.lineWidth)
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, VERTEX_RECORD, "lineWidth", "F"));
            il.add(new MethodInsnNode(
                    INVOKEINTERFACE, VERTEX_CONSUMER, "setLineWidth", "(F)" + VERTEX_CONSUMER_DESC, true));
            il.add(new InsnNode(POP));

            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
            mainDirty = true;
        }

        if (!lineDone) {
            List<MethodInsnNode> targets = new ArrayList<>();
            String setNormalDesc = "(" + POSE_DESC + "FFF)" + VERTEX_CONSUMER_DESC;
            for (AbstractInsnNode n = lineMethod.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && VERTEX_CONSUMER.equals(mi.owner)
                        && "setNormal".equals(mi.name)
                        && setNormalDesc.equals(mi.desc)) {
                    targets.add(mi);
                }
            }
            if (targets.size() != 2) {
                throw new IllegalStateException(
                        "Expected 2 setNormal calls in GoetyBufferSource.line, found " + targets.size());
            }
            for (MethodInsnNode mi : targets) {
                InsnList add = new InsnList();
                add.add(new InsnNode(FCONST_1));
                add.add(new MethodInsnNode(
                        INVOKEINTERFACE, VERTEX_CONSUMER, "setLineWidth", "(F)" + VERTEX_CONSUMER_DESC, true));
                lineMethod.instructions.insert(mi, add);
            }
            mainDirty = true;
        }

        if (mainDirty) {
            writeClass(pMain, cnMain);
        }
        return true;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]

    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "GoetyVertexPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run([java, "-cp", run_cp, "GoetyVertexPatcher", mode, str(work_dir)], capture_output=True, text=True)
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".goety_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Patch GoetyBufferSource incomplete vertex crash on MC 26.4")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch in-place deterministically")
    parser.add_argument("jar", type=pathlib.Path, help="Path to goety-3.2.3.jar")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in TARGET_CLASSES:
            if entry not in names:
                print(f"ERROR: {jar_path.name} missing {entry}", file=sys.stderr)
                return 2
        extracted = {entry: zf.read(entry) for entry in TARGET_CLASSES}

    with tempfile.TemporaryDirectory(prefix="goety_vtx_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        if args.check:
            rc = run_asm("check", work_dir)
            if rc == 0:
                print(f"{jar_path.name}: up-to-date")
            elif rc == 1:
                print(f"{jar_path.name}: pending")
            return rc

        rc_check = run_asm("check", work_dir)
        if rc_check == 0:
            print(f"{jar_path.name}: already up-to-date")
            return 0
        if rc_check != 1:
            return 2

        rc_apply = run_asm("apply", work_dir)
        if rc_apply != 0:
            return 2

        replacements = {entry: (work_dir / entry).read_bytes() for entry in TARGET_CLASSES}
        rewrite_jar_deterministic(jar_path, replacements)
        print(f"{jar_path.name}: patched GoetyBufferSource (VertexRecord + RecordingConsumer + lambda$endBatch$0 + line)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
