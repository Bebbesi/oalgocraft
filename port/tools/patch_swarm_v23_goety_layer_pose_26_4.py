#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for the pose of Goety's model layers (MC 26.4).

Target: goety-3.2.3.jar, com/Polarice3/Goety/client/render/layer/GoetyRenderLayer

Bug: clothes, bands, capes, fur and other layers have a model of their own, drawn over the body with
coloredCutoutModelCopyLayerRender(parentModel, model, ...). In 1.21 that method first copied the pose of the body to the
layer: copyPropertiesTo, prepareMobModel and setupAnim. The port kept only the draw call, so these layers stay in the
default pose over a body that moves, and the mob looks like two models on top of each other.

Fix: remember the render state while a layer draws, and run setupAnim(state) on the layer's model before drawing it. The
body goes through the same call with the same state, so both get the same pose.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: bytecode precondition mismatch (refuses to mutate unexpected bytecode)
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

ENTRY = "com/Polarice3/Goety/client/render/layer/GoetyRenderLayer.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchGoetyLayerPose implements Opcodes {
    private static final String STATE = "com/Polarice3/Goety/client/render/GoetyRenderState";
    private static final String MODEL = "net/minecraft/client/model/EntityModel";
    private static final String FIELD = "oalgo$state";
    private static final String POSE = "oalgo$pose";

    private static final class Mismatch extends RuntimeException {
        Mismatch(String message) { super(message); }
    }

    private static MethodNode method(ClassNode node, String name, String descPrefix) {
        List<MethodNode> found = node.methods.stream()
                .filter(m -> m.name.equals(name) && m.desc.startsWith(descPrefix)).toList();
        if (found.size() != 1) throw new Mismatch(found.size() + " methods " + name + descPrefix);
        return found.get(0);
    }

    private static MethodInsnNode onlyCall(MethodNode method, String name) {
        List<MethodInsnNode> found = new ArrayList<>();
        for (AbstractInsnNode n : method.instructions) {
            if (n instanceof MethodInsnNode m && m.name.equals(name)) found.add(m);
        }
        if (found.size() != 1) throw new Mismatch(found.size() + " calls to " + name + " in " + method.name);
        return found.get(0);
    }

    private static FieldInsnNode state(ClassNode node, int opcode) {
        return new FieldInsnNode(opcode, node.name, FIELD, "L" + STATE + ";");
    }

    private static void patch(ClassNode node) {
        // submit(): state = state argument, render(...), state = null, so that no entity is kept after drawing
        MethodNode submit = method(node, "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;"
                + "Lnet/minecraft/client/renderer/SubmitNodeCollector;IL" + STATE + ";FF)V");
        MethodInsnNode created = null;
        for (AbstractInsnNode n : submit.instructions) {
            if (n instanceof MethodInsnNode m && m.name.equals("<init>")) created = m;
        }
        if (created == null || !(created.getNext() instanceof VarInsnNode store) || store.getOpcode() != ASTORE) {
            throw new Mismatch("unexpected code in submit");
        }
        InsnList remember = new InsnList();
        remember.add(new VarInsnNode(ALOAD, 4));
        remember.add(state(node, PUTSTATIC));
        submit.instructions.insert(store, remember);
        InsnList forget = new InsnList();
        forget.add(new InsnNode(ACONST_NULL));
        forget.add(state(node, PUTSTATIC));
        submit.instructions.insert(onlyCall(submit, "render"), forget);

        // coloredCutoutModelCopyLayerRender(parentModel, model, ...): pose(model) before the draw call
        MethodNode copy = method(node, "coloredCutoutModelCopyLayerRender", "(L" + MODEL + ";L" + MODEL + ";");
        onlyCall(copy, "renderColoredCutoutModel");
        MethodInsnNode invisible = onlyCall(copy, "isInvisible");
        if (!(invisible.getNext() instanceof JumpInsnNode skip) || skip.getOpcode() != IFNE) {
            throw new Mismatch("unexpected code in " + copy.name);
        }
        InsnList pose = new InsnList();
        pose.add(new VarInsnNode(ALOAD, 1));
        pose.add(new MethodInsnNode(INVOKESTATIC, node.name, POSE, "(L" + MODEL + ";)V", false));
        copy.instructions.insert(skip, pose);

        node.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, FIELD, "L" + STATE + ";", null, null));

        // if (state != null) model.setupAnim(state);
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, POSE, "(L" + MODEL + ";)V",
                null, null);
        LabelNode end = new LabelNode();
        helper.instructions.add(state(node, GETSTATIC));
        helper.instructions.add(new JumpInsnNode(IFNULL, end));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(state(node, GETSTATIC));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL, "setupAnim", "(Ljava/lang/Object;)V", false));
        helper.instructions.add(end);
        helper.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(RETURN));
        node.methods.add(helper);
    }

    public static void main(String[] args) throws Exception {
        ClassNode node = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[1]))).accept(node, 0);
        if (node.fields.stream().anyMatch(f -> f.name.equals(FIELD))) {
            System.out.println("ALREADY_PATCHED " + node.name);
            return;
        }
        try {
            patch(node);
        } catch (Mismatch e) {
            System.err.println("MISMATCH " + node.name + ": " + e.getMessage());
            System.exit(2);
        }
        if (args[0].equals("check")) {
            System.out.println("UNPATCHED " + node.name);
            System.exit(1);
        }
        ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        node.accept(writer);
        Files.write(Path.of(args[2]), writer.toByteArray());
        System.out.println("PATCHED " + node.name);
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 21 or newer)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots = [Path(d) for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")) if d]
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        # Both jars from one root and one version: mixing ASM versions fails at runtime.
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace the given entries and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                out = zipfile.ZipInfo(info.filename, info.date_time if data is None else FIXED_ZIP_TIME)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, zin.read(info) if data is None else data)
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    try:
        with zipfile.ZipFile(jar_path) as jar:
            original = jar.read(ENTRY)
    except KeyError as error:
        print(f"ERROR: {jar_path}: {error}", file=sys.stderr)
        return 2
    javac, java = find_java_bin("javac"), find_java_bin("java")
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_goety_layer_pose_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchGoetyLayerPose.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([javac, "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        before, after = tmp / "before.class", tmp / "after.class"
        before.write_bytes(original)
        code = subprocess.run([java, "-cp", os.pathsep.join((asm, str(tmp))), "PatchGoetyLayerPose",
                               "check" if check_only else "patch", str(before), str(after)]).returncode
        if code == 0 and after.is_file():
            rewrite_jar(jar_path, {ENTRY: after.read_bytes()})
        return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Give Goety model layers the pose of the mob.")
    parser.add_argument("--jar", required=True, type=Path, help="Path to the Goety jar")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1
    return run(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
