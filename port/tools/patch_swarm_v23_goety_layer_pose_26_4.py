#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for the pose of Goety's model layers (MC 26.4).

Target: goety-3.2.3.jar, com/Polarice3/Goety/client/render/layer/GoetyRenderLayer

Bug: clothes, bands, capes, fur and other layers have a model of their own, drawn over the body with
coloredCutoutModelCopyLayerRender(parentModel, model, ...). In 1.21 that method first copied the pose of the body to the
layer: copyPropertiesTo, prepareMobModel and setupAnim. The port kept only the draw call, so these layers stay in the
default pose over a body that moves, and the mob looks like two models on top of each other.

Fix: remember the render state while a layer draws, and draw the layer's model with vanilla's
RenderLayer.renderColoredCutoutModel(model, ..., state, color, order). It submits the model the same way as the body, so
both get the same pose from setupAnim(state) and the same depth. Posing the model but recording its vertices in Goety's
own buffer is not enough: the two surfaces then flicker into each other, for example on the shields of the Wildfire.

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
    private static final String BASE_MODEL = "net/minecraft/client/model/Model";
    private static final String TEXTURE = "net/minecraft/resources/Identifier";
    private static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LAYER = "net/minecraft/client/renderer/entity/layers/RenderLayer";
    private static final String LIVING_STATE = "net/minecraft/client/renderer/entity/state/LivingEntityRenderState";
    private static final String BUFFERS = "com/Polarice3/Goety/client/render/GoetyBufferSource";
    private static final String COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String FIELD = "oalgo$state";
    private static final String DRAW = "oalgo$drawLikeBody";
    private static final String FIRST_VERSION_POSE = "oalgo$pose";
    private static final int ORDER_AFTER_BODY = 1;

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

    /** submit(): state = state argument, render(...), state = null, so that no entity is kept after drawing */
    private static void rememberState(ClassNode node) {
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
        node.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, FIELD, "L" + STATE + ";", null, null));
    }

    /** The first version of this script only posed the model. Take its call out; the state it remembers stays. */
    private static void removeFirstVersion(ClassNode node) {
        MethodNode copy = method(node, "coloredCutoutModelCopyLayerRender", "(L" + MODEL + ";L" + MODEL + ";");
        MethodInsnNode pose = onlyCall(copy, FIRST_VERSION_POSE);
        copy.instructions.remove(pose.getPrevious());
        copy.instructions.remove(pose);
        node.methods.removeIf(m -> m.name.equals(FIRST_VERSION_POSE));
    }

    private static void patch(ClassNode node) {
        if (node.methods.stream().anyMatch(m -> m.name.equals(FIRST_VERSION_POSE))) removeFirstVersion(node);
        else rememberState(node);

        // coloredCutoutModelCopyLayerRender(parentModel, model, ...): drawLikeBody(...) instead of the own draw call
        MethodNode copy = method(node, "coloredCutoutModelCopyLayerRender", "(L" + MODEL + ";L" + MODEL + ";");
        MethodInsnNode original = onlyCall(copy, "renderColoredCutoutModel");
        String expected = "(L" + BASE_MODEL + ";L" + TEXTURE + ";L" + POSE + ";L" + BUFFERS + ";IL" + ENTITY + ";I)V";
        if (!original.desc.equals(expected)) {
            throw new Mismatch("unexpected call " + original.desc);
        }
        copy.instructions.set(original, new MethodInsnNode(INVOKESTATIC, node.name, DRAW, original.desc, false));
        node.methods.add(drawLikeBody(node, original));
    }

    /**
     * if (state == null) original(model, texture, pose, buffers, light, entity, color);
     * else RenderLayer.renderColoredCutoutModel(model, texture, pose, buffers.getCollector(), light, state, color, 1);
     */
    private static MethodNode drawLikeBody(ClassNode node, MethodInsnNode original) {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, DRAW, original.desc, null, null);
        LabelNode known = new LabelNode();
        InsnList code = m.instructions;
        code.add(state(node, GETSTATIC));
        code.add(new JumpInsnNode(IFNONNULL, known));
        for (int i = 0; i <= 6; i++) code.add(new VarInsnNode(i == 4 || i == 6 ? ILOAD : ALOAD, i));
        code.add(new MethodInsnNode(INVOKESTATIC, original.owner, original.name, original.desc, false));
        code.add(new InsnNode(RETURN));
        code.add(known);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
        for (int i = 0; i <= 3; i++) code.add(new VarInsnNode(ALOAD, i));
        code.add(new MethodInsnNode(INVOKEVIRTUAL, BUFFERS, "getCollector", "()L" + COLLECTOR + ";", false));
        code.add(new VarInsnNode(ILOAD, 4));
        code.add(state(node, GETSTATIC));
        code.add(new VarInsnNode(ILOAD, 6));
        code.add(new LdcInsnNode(ORDER_AFTER_BODY));
        code.add(new MethodInsnNode(INVOKESTATIC, LAYER, "renderColoredCutoutModel", "(L" + BASE_MODEL + ";L" + TEXTURE
                + ";L" + POSE + ";L" + COLLECTOR + ";IL" + LIVING_STATE + ";II)V", false));
        code.add(new InsnNode(RETURN));
        return m;
    }

    public static void main(String[] args) throws Exception {
        ClassNode node = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[1]))).accept(node, 0);
        if (node.methods.stream().anyMatch(m -> m.name.equals(DRAW))) {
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
