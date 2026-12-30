#!/usr/bin/env python3
"""Stop two crashes of Create: Bits 'n' Bobs (Create-Suite-26.4.jar).

Chain Pulley: `ChainPulleyRenderer.extractSafe` fills a `PulleyRenderState`, but the pack's `AbstractPulleyRenderer`
still creates the plain `SafeRenderState`, so drawing the block threw a ClassCastException. It also has no `submitSafe`,
so nothing would have been drawn. The patch adds `createRenderState` and a `submitSafe` that draws the shaft and the
collected parts. The chain itself stayed invisible, because `BnbSpriteShifts.CHAIN_ROPE` still named the texture
`minecraft:block/chain`, which is `iron_chain` in MC 26.4.

Headlamp: with ComputerCraft installed, `ComputerCraftProxy.behaviour` only knows Create's own blocks and throws
"No peripheral available" for the headlamp, so placing one failed. The port has no headlamp peripheral
(`registerCapabilities` is empty), so the patch uses `FallbackComputerBehaviour`, the same as without ComputerCraft.

--check JAR      exit code 0 only if the patch is in the jar; never writes
--apply JAR      patch the jar in place; a second run changes nothing
--self-test JAR  apply to copies and check that the patch is idempotent and deterministic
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

from jar_tools import find_asm_jars, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGETS = [
    "com/kipti/bnb/content/kinetics/chain_pulley/ChainPulleyRenderer.class",
    "com/kipti/bnb/content/trinkets/light/headlamp/HeadlampBlockEntity.class",
    "com/kipti/bnb/registry/client/BnbSpriteShifts.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchClasses implements Opcodes {
    static final String CREATE = "com/simibubi/create/";
    static final String SAFE_STATE = CREATE + "foundation/blockEntity/renderer/SafeBlockEntityRenderer$SafeRenderState";
    static final String KINETIC_STATE = CREATE + "content/kinetics/base/KineticBlockEntityRenderer$KineticRenderState";
    static final String PULLEY_STATE = CREATE + "content/contraptions/pulley/AbstractPulleyRenderer$PulleyRenderState";
    static final String PART = "net/createmod/catnip/api/client/render/SuperByteBufferRenderState";
    static final String RENDER_TYPE = "Lnet/minecraft/client/renderer/rendertype/RenderType;";
    static final String POSE = "Lcom/mojang/blaze3d/vertex/PoseStack;";
    static final String CREATE_STATE = "()L" + SAFE_STATE + ";";
    static final String SUBMIT = "(L" + SAFE_STATE + ";" + POSE + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
        + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";
    static final String COMPUTER = CREATE + "compat/computercraft/";
    static final String FALLBACK = COMPUTER + "FallbackComputerBehaviour";
    static final String SMART_BE = "Lcom/simibubi/create/foundation/blockEntity/SmartBlockEntity;";

    static boolean patch(ClassNode node) {
        if (node.name.endsWith("/BnbSpriteShifts")) return texture(node);
        return node.name.endsWith("/ChainPulleyRenderer") ? pulley(node) : headlamp(node);
    }

    static boolean texture(ClassNode node) {
        for (AbstractInsnNode insn : method(node, "<clinit>", "()V").instructions) {
            if (!(insn instanceof LdcInsnNode text)) continue;
            if (text.cst.equals("block/iron_chain")) return false;
            if (!text.cst.equals("block/chain")) continue;
            text.cst = "block/iron_chain";
            return true;
        }
        throw unexpected(node, "chain texture");
    }

    static boolean pulley(ClassNode node) {
        boolean changed = false;
        if (method(node, "createRenderState", CREATE_STATE) == null) {
            MethodNode code = new MethodNode(ACC_PUBLIC, "createRenderState", CREATE_STATE, null, null);
            code.visitTypeInsn(NEW, PULLEY_STATE);
            code.visitInsn(DUP);
            code.visitMethodInsn(INVOKESPECIAL, PULLEY_STATE, "<init>", "()V", false);
            code.visitInsn(ARETURN);
            node.methods.add(code);
            changed = true;
        }
        if (method(node, "submitSafe", SUBMIT) == null) {
            node.methods.add(submit());
            changed = true;
        }
        return changed;
    }

    static void submitPart(MethodNode code) {
        code.visitMethodInsn(INVOKEINTERFACE, PART, "submit", "(" + POSE + RENDER_TYPE
            + "Lnet/minecraft/client/renderer/OrderedSubmitNodeCollector;)V", true);
    }

    /** state.model.submit(pose, state.renderType, collector); for (part : state.parts) part.submit(pose, cutout, collector) */
    static MethodNode submit() {
        MethodNode code = new MethodNode(ACC_PROTECTED, "submitSafe", SUBMIT, null, null);
        Label next = new Label(), end = new Label();
        code.visitVarInsn(ALOAD, 1);
        code.visitTypeInsn(CHECKCAST, PULLEY_STATE);
        code.visitVarInsn(ASTORE, 5);
        code.visitVarInsn(ALOAD, 5);
        code.visitFieldInsn(GETFIELD, KINETIC_STATE, "model", "L" + PART + ";");
        code.visitVarInsn(ALOAD, 2);
        code.visitVarInsn(ALOAD, 5);
        code.visitFieldInsn(GETFIELD, KINETIC_STATE, "renderType", RENDER_TYPE);
        code.visitVarInsn(ALOAD, 3);
        submitPart(code);
        code.visitVarInsn(ALOAD, 5);
        code.visitFieldInsn(GETFIELD, PULLEY_STATE, "parts", "Ljava/util/List;");
        code.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        code.visitVarInsn(ASTORE, 6);
        code.visitLabel(next);
        code.visitFrame(F_APPEND, 2, new Object[]{PULLEY_STATE, "java/util/Iterator"}, 0, null);
        code.visitVarInsn(ALOAD, 6);
        code.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        code.visitJumpInsn(IFEQ, end);
        code.visitVarInsn(ALOAD, 6);
        code.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        code.visitTypeInsn(CHECKCAST, PART);
        code.visitVarInsn(ALOAD, 2);
        code.visitMethodInsn(INVOKESTATIC, "net/minecraft/client/renderer/rendertype/RenderTypes", "cutoutMovingBlock",
            "()" + RENDER_TYPE, false);
        code.visitVarInsn(ALOAD, 3);
        submitPart(code);
        code.visitJumpInsn(GOTO, next);
        code.visitLabel(end);
        code.visitFrame(F_SAME, 0, null, 0, null);
        code.visitInsn(RETURN);
        return code;
    }

    static boolean headlamp(ClassNode node) {
        MethodNode add = method(node, "addBehaviours", "(Ljava/util/List;)V");
        if (add == null) throw unexpected(node, "addBehaviours");
        for (AbstractInsnNode insn : add.instructions.toArray()) {
            if (insn instanceof TypeInsnNode type && type.desc.equals(FALLBACK)) return false;
            if (!(insn instanceof MethodInsnNode call) || !call.owner.equals(COMPUTER + "ComputerCraftProxy")) continue;
            AbstractInsnNode self = call.getPrevious(); // aload_0, the argument of the call
            if (self.getOpcode() != ALOAD || !call.name.equals("behaviour")) throw unexpected(node, "computer behaviour");
            add.instructions.insertBefore(self, new TypeInsnNode(NEW, FALLBACK));
            add.instructions.insertBefore(self, new InsnNode(DUP));
            add.instructions.set(call, new MethodInsnNode(INVOKESPECIAL, FALLBACK, "<init>", "(" + SMART_BE + ")V", false));
            return true;
        }
        throw unexpected(node, "addBehaviours body");
    }

    static MethodNode method(ClassNode node, String name, String desc) {
        for (MethodNode method : node.methods) if (method.name.equals(name) && method.desc.equals(desc)) return method;
        return null;
    }

    static IllegalStateException unexpected(ClassNode node, String what) {
        return new IllegalStateException(node.name + ": unexpected " + what);
    }

    /** Patches the class files in place and prints the ones that changed. */
    public static void main(String[] args) throws Exception {
        for (String name : args) {
            Path file = Path.of(name);
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(file)).accept(node, 0);
            if (!patch(node)) continue;
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            byte[] out = writer.toByteArray();
            ClassNode again = new ClassNode();
            new ClassReader(out).accept(again, 0);
            for (MethodNode method : again.methods) new Analyzer<>(new BasicVerifier()).analyze(again.name, method);
            Files.write(file, out);
            System.out.println("PENDING=" + file.getFileName());
        }
    }
}
"""


def patched_classes(jar: Path, asm_cp: str) -> dict[str, bytes]:
    """The classes that still need the patch, with it applied. Empty if the jar already has it."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        files = {f"{number}.class": target for number, target in enumerate(TARGETS)}
        with zipfile.ZipFile(jar) as archive:
            for name, target in files.items():
                (tmp / name).write_bytes(archive.read(target))
        (tmp / "PatchClasses.java").write_text(JAVA_SOURCE, encoding="utf-8")
        for command in ([javac, "-cp", asm_cp, "-d", str(tmp), str(tmp / "PatchClasses.java")],
                        [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchClasses", *(str(tmp / n) for n in files)]):
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(f"{Path(command[0]).name} failed:\n{result.stdout}\n{result.stderr}")
        changed = [line.removeprefix("PENDING=") for line in result.stdout.split() if line.startswith("PENDING=")]
        return {files[name]: (tmp / name).read_bytes() for name in changed}


def apply(jar: Path, asm_cp: str) -> bool:
    new = patched_classes(jar, asm_cp)
    if new:
        rewrite_jar_atomic(jar, new)
        verify_zip_integrity(jar)
    return bool(new)


def self_test(jar: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        first, second = Path(folder) / "first.jar", Path(folder) / "second.jar"
        shutil.copy2(jar, first)
        shutil.copy2(jar, second)
        changed = apply(first, asm_cp)
        digest = sha256_file(first)
        idempotent = not apply(first, asm_cp) and sha256_file(first) == digest
        apply(second, asm_cp)
        deterministic = sha256_file(second) == digest
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(first) as new:
            other = [n for n in old.namelist() if n not in TARGETS and old.read(n) != new.read(n)]
            same_names = old.namelist() == new.namelist()
        print(f"SELF_TEST: changed={changed} IDEM={idempotent} DET={deterministic} names={same_names} other={other}")
        return 0 if idempotent and deterministic and same_names and not other else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("--check", "--apply", "--self-test"):
        mode.add_argument(name, action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()
    if not args.jar.is_file():
        print(f"{args.jar}: no such jar", file=sys.stderr)
        return 2
    asm_cp = os.pathsep.join(str(path) for path in find_asm_jars(args.asm_dir))
    if args.self_test:
        return self_test(args.jar, asm_cp)
    if args.check:
        pending = bool(patched_classes(args.jar, asm_cp))
        print(f"{'PENDING' if pending else 'OK'}: {args.jar.name}")
        return 1 if pending else 0
    print(f"{'PATCHED' if apply(args.jar, asm_cp) else 'UNCHANGED'}: {args.jar.name} sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
