#!/usr/bin/env python3
"""Stop three mods from crashing the game when they draw in the world, for MC 26.4.

Bug: Goety, Immersive Engineering and Immersive Petroleum draw some things in RenderLevelStageEvent. For that they call
FeatureRenderDispatcher.prepareFrame, but at this moment the dispatcher holds the frame of the level itself. The game
crashes with "PreparedFrame already in use" as soon as one of these is visible:

- Goety: the beam between a mob and the one that enchants it.
- Immersive Engineering: the red line of a wire that cannot be connected, and the lightning of tesla coils.
- Immersive Petroleum: the hologram of the projector and the preview of the automatic lubricator.

Fix: use SubmitCustomGeometryEvent, which comes before the level prepares its frame, and submit to the storage of the
level. Minecraft then draws it together with everything else.

Usage:
  patch_swarm_v24_frame_in_use_26_4.py --jar mods/goety-3.2.3.jar
  patch_swarm_v24_frame_in_use_26_4.py --jar mods/goety-3.2.3.jar --check

--jar can be repeated. Each jar must hold at least one of the classes in SITES.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: a class does not look as expected, the jar was not changed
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

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SITES = (
    "com/Polarice3/Goety/client/events/EnchantBeamEvent",
    "blusunrize/immersiveengineering/client/LevelStageRenders",
    "flaxbeard/immersivepetroleum/client/ClientEventHandler",
    "flaxbeard/immersivepetroleum/client/LubricatorGhostRenderer",
    "flaxbeard/immersivepetroleum/client/render/RenderUtils",
    "flaxbeard/immersivepetroleum/client/render/debugging/DebugRenderHandler",
    "flaxbeard/immersivepetroleum/client/render/debugging/DebugReservoirRender",
    "flaxbeard/immersivepetroleum/common/items/ProjectorItem$ClientRenderHandler",
)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import static org.objectweb.asm.Opcodes.*;

public final class PatchFrameInUse {
    private static final String RENDERER = "net/minecraft/client/renderer/", STORAGE = RENDERER + "SubmitNodeStorage";
    private static final String COLLECTOR = RENDERER + "SubmitNodeCollector";
    private static final String PASS = "com/mojang/renderpearl/api/commands/RenderPass";
    private static final String OLD_EVENT = "net/neoforged/neoforge/client/event/RenderLevelStageEvent";
    private static final String EVENT = "net/neoforged/neoforge/client/event/SubmitCustomGeometryEvent";
    private static final String GOETY = "com/Polarice3/Goety/client/render/GoetyBufferSource";

    /** The render pass is only handed on to the flush methods, so its place is free for the storage of the level. */
    private static String map(String text) {
        return text == null ? null : text.replaceAll("\\Q" + OLD_EVENT + "\\E(\\$\\w+)?", EVENT).replace(PASS, STORAGE);
    }

    private static void mapFrame(List<Object> types) {
        if (types != null) types.replaceAll(t -> t instanceof String s ? map(s) : t);
    }

    private static InsnList storage(MethodNode method, String owner) {
        InsnList code = new InsnList();
        int slot = (method.access & ACC_STATIC) != 0 ? 0 : 1, event = -1;
        for (Type type : Type.getArgumentTypes(method.desc)) {
            if (type.getInternalName().equals(STORAGE)) {
                code.add(new VarInsnNode(ALOAD, slot));
                return code;
            }
            if (type.getInternalName().equals(EVENT)) event = slot;
            slot += type.getSize();
        }
        if (event < 0) fail(owner + "." + method.name + ": no event");
        code.add(new VarInsnNode(ALOAD, event));
        code.add(new MethodInsnNode(INVOKEVIRTUAL, EVENT, "getSubmitNodeCollector", "()L" + COLLECTOR + ";", false));
        code.add(new TypeInsnNode(CHECKCAST, STORAGE));
        return code;
    }

    private static void fail(String message) {
        System.err.println("MISMATCH " + message);
        System.exit(2);
    }

    private static boolean patch(ClassNode node) {
        boolean found = false;
        for (MethodNode method : node.methods) {
            boolean changed = !method.desc.equals(map(method.desc));
            found |= changed;
            method.desc = map(method.desc);
            method.signature = map(method.signature);
            if (method.localVariables != null) for (LocalVariableNode v : method.localVariables) v.desc = map(v.desc);
            for (AbstractInsnNode insn : method.instructions.toArray()) {
                if (insn instanceof FrameNode frame) {
                    mapFrame(frame.local);
                    mapFrame(frame.stack);
                } else if (insn instanceof InvokeDynamicInsnNode call) {
                    call.desc = map(call.desc);
                } else if (insn instanceof TypeInsnNode create && create.getOpcode() == NEW
                        && create.desc.equals(STORAGE)) {
                    AbstractInsnNode dup = create.getNext(), init = dup.getNext();
                    if (dup.getOpcode() != DUP || init.getOpcode() != INVOKESPECIAL) fail(node.name + ": new storage");
                    method.instructions.insertBefore(create, storage(method, node.name));
                    for (AbstractInsnNode old : List.of(create, dup, init)) method.instructions.remove(old);
                } else if (insn instanceof MethodInsnNode call) {
                    call.owner = map(call.owner);
                    call.desc = map(call.desc);
                    if (call.name.equals("getRenderPass")) {
                        call.name = "getSubmitNodeCollector";
                        call.desc = "()L" + COLLECTOR + ";";
                        method.instructions.insert(call, new TypeInsnNode(CHECKCAST, STORAGE));
                    } else if (call.owner.equals(GOETY) && call.name.equals("bufferSource")) {
                        String source = GOETY + "$BufferSource"; // new BufferSource(storage)
                        InsnList code = new InsnList();
                        code.add(new TypeInsnNode(NEW, source));
                        code.add(new InsnNode(DUP));
                        code.add(storage(method, node.name));
                        code.add(new MethodInsnNode(INVOKESPECIAL, source, "<init>", "(L" + COLLECTOR + ";)V", false));
                        method.instructions.insert(call, code);
                        method.instructions.remove(call);
                    } else if (call.name.equals("endBatchToPass")) { // endBatch()
                        method.instructions.insertBefore(call, new InsnNode(POP));
                        call.name = "endBatch";
                        call.desc = "()V";
                    }
                }
            }
            if (changed && method.name.startsWith("flush")) removeDrawing(node, method);
        }
        node.innerClasses.removeIf(c -> c.name.startsWith(OLD_EVENT));
        return found;
    }

    /** Minecraft draws the storage of the level itself. Only what comes after the drawing stays, such as popPose. */
    private static void removeDrawing(ClassNode node, MethodNode method) {
        AbstractInsnNode draw = null;
        for (AbstractInsnNode insn : method.instructions) {
            if (insn instanceof MethodInsnNode call && call.name.equals("renderAllFeatures")) draw = insn;
        }
        if (draw == null) fail(node.name + "." + method.name + ": no drawing");
        while (draw != null) {
            AbstractInsnNode previous = draw.getPrevious();
            if (draw.getOpcode() >= 0) method.instructions.remove(draw);
            draw = previous;
        }
        method.localVariables = null;
    }

    /** Arguments: before.class after.class, repeated. */
    public static void main(String[] args) throws Exception {
        for (int i = 0; i < args.length; i += 2) {
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[i]))).accept(node, 0);
            if (!patch(node)) continue;
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(Path.of(args[i + 1]), writer.toByteArray());
        }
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
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 25)")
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
    with zipfile.ZipFile(jar_path) as jar:
        names = set(jar.namelist())
        classes = {name: jar.read(name + ".class") for name in SITES if name + ".class" in names}
    if not classes:
        print(f"MISMATCH {jar_path.name}: none of the classes to patch", file=sys.stderr)
        return 2
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_frame_in_use_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchFrameInUse.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([find_java_bin("javac"), "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        arguments, results = [], {}
        for number, (name, data) in enumerate(classes.items()):
            before, results[name] = tmp / f"{number}-before.class", tmp / f"{number}-after.class"
            before.write_bytes(data)
            arguments += [str(before), str(results[name])]
        code = subprocess.run([find_java_bin("java"), "-cp", os.pathsep.join((asm, str(tmp))), "PatchFrameInUse",
                               *arguments]).returncode
        if code != 0:
            return code
        patched = {name: path.read_bytes() for name, path in results.items() if path.is_file()}
    for name in classes:
        state = "ALREADY_PATCHED" if name not in patched else "UNPATCHED" if check_only else "PATCHED"
        print(f"{state} {jar_path.name}: {name}")
    if patched and not check_only:
        rewrite_jar(jar_path, {name + ".class": data for name, data in patched.items()})
    return 1 if patched and check_only else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit world geometry of ported mods before the frame is prepared.")
    parser.add_argument("--jar", required=True, action="append", type=Path, help="Path to a mod jar, can be repeated")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    status = 0
    for jar_path in args.jar:
        if not jar_path.is_file():
            print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
            return 1
        status = max(status, run(jar_path, args.check, args.asm_dir))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
