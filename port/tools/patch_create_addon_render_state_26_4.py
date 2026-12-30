#!/usr/bin/env python3
"""Let Minecraft draw the models of Create addons (Create-Suite-26.4.jar).

`patch_create_addons_abi_26_4.py` added the classes that Create addons for MC 26.4 use to draw their moving parts.
Two things were wrong with them:

1. The caches `PARTIAL` and `DIRECTIONAL_PARTIAL` of `CachedBufferer` were never registered.
   `SuperByteBufferCache.get` threw "Trying to access Buffer Cache for not registered Compartment", and the client
   crashed as soon as it drew a block of Electro Energetics, More Propulsion, Creating Space, Bits 'n' Bobs, Create
   Atomic, Simulated Thrusters, Aeroworks or More Power that uses them. The patch registers both in
   `CreateClient.clientInit`, next to Create's own caches.
2. `extractRenderState` kept a reference to the model from the cache. Minecraft draws later, when another block or
   part has already changed the position, light and texture of the same model or reset them, so parts were black, in the
   wrong place or missing. The patch takes a copy (`oalgo$snapshot`) that keeps these values and resets the model.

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
    "com/simibubi/create/CreateClient.class",
    "com/simibubi/create/foundation/compat/oalgo/OalgoAbiBridge.class",
    "com/simibubi/create/foundation/render/CreateSuperByteBuffer.class",
    "net/createmod/catnip/api/client/render/SuperByteBuffer.class",
    "net/createmod/catnip/api/client/render/ShadeSeparatingSuperByteBuffer.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchClasses implements Opcodes {
    static final String RENDER = "net/createmod/catnip/api/client/render/";
    static final String CACHE = RENDER + "SuperByteBufferCache";
    static final String COMPARTMENT = "L" + CACHE + "$Compartment;";
    static final String BUFFERER = "com/simibubi/create/foundation/render/CachedBufferer";
    static final String BUFFER = RENDER + "SuperByteBuffer";
    static final String ADAPTER = "com/simibubi/create/foundation/compat/oalgo/OalgoAbiBridge$SbbRenderStateAdapter";
    static final String POSES = "com/mojang/blaze3d/vertex/PoseStack";
    static final String SNAPSHOT = "oalgo$snapshot", TO_BUFFER = "()L" + BUFFER + ";";
    /** True in a copy: drawing it does not reset it. */
    static final String KEEP = "oalgo$keep";

    static boolean patch(ClassNode node) {
        if (node.name.endsWith("/CreateClient")) return register(node);
        if (node.name.endsWith("/OalgoAbiBridge")) return extract(node);
        if (method(node, SNAPSHOT, TO_BUFFER) != null) return false;
        MethodNode code = new MethodNode(ACC_PUBLIC, SNAPSHOT, TO_BUFFER, null, null);
        if (node.name.equals(BUFFER)) { // return this
            code.visitVarInsn(ALOAD, 0);
        } else if (node.name.endsWith("/CreateSuperByteBuffer")) { // return delegate.oalgo$snapshot()
            code.visitVarInsn(ALOAD, 0);
            code.visitFieldInsn(GETFIELD, node.name, "delegate", "L" + BUFFER + ";");
            code.visitMethodInsn(INVOKEINTERFACE, BUFFER, SNAPSHOT, TO_BUFFER, true);
        } else {
            copy(node, code);
            keepWhenDrawn(node);
        }
        code.visitInsn(ARETURN);
        node.methods.add(code);
        return true;
    }

    static boolean register(ClassNode node) {
        MethodNode init = method(node, "clientInit", "(Lnet/neoforged/fml/event/lifecycle/FMLClientSetupEvent;)V");
        if (init == null) throw unexpected(node, "clientInit");
        Set<String> missing = new LinkedHashSet<>(List.of("PARTIAL", "DIRECTIONAL_PARTIAL"));
        for (AbstractInsnNode insn : init.instructions)
            if (insn instanceof FieldInsnNode field && field.owner.equals(BUFFERER)) missing.remove(field.name);
        InsnList add = new InsnList();
        for (String name : missing) {
            add.add(new MethodInsnNode(INVOKESTATIC, CACHE, "getInstance", "()L" + CACHE + ";", false));
            add.add(new FieldInsnNode(GETSTATIC, BUFFERER, name, COMPARTMENT));
            add.add(new MethodInsnNode(INVOKEVIRTUAL, CACHE, "registerCompartment", "(" + COMPARTMENT + ")V", false));
        }
        init.instructions.insert(add);
        return !missing.isEmpty();
    }

    /** new SbbRenderStateAdapter(buffer) becomes new SbbRenderStateAdapter(buffer.oalgo$snapshot()). */
    static boolean extract(ClassNode node) {
        MethodNode method = method(node, "extractSbbState", "(L" + BUFFER + ";)L" + BUFFER + "RenderState;");
        if (method == null) throw unexpected(node, "extractSbbState");
        for (AbstractInsnNode insn : method.instructions) {
            if (!(insn instanceof MethodInsnNode call) || !call.owner.equals(ADAPTER)) continue;
            if (call.getPrevious() instanceof MethodInsnNode before && before.name.equals(SNAPSHOT)) return false;
            method.instructions.insertBefore(call, new MethodInsnNode(INVOKEINTERFACE, BUFFER, SNAPSHOT, TO_BUFFER, true));
            return true;
        }
        throw unexpected(node, "extractSbbState body");
    }

    /** Copies everything that reset() clears, then resets this buffer. Leaves the copy on the stack. */
    static void copy(ClassNode node, MethodNode code) {
        code.visitTypeInsn(NEW, node.name);
        code.visitInsn(DUP);
        for (String[] field : new String[][]{{"template", "L" + RENDER + "TemplateMesh;"}, {"shadeSwapVertices", "[I"},
                {"invertFakeDiffuseNormal", "Z"}}) {
            code.visitVarInsn(ALOAD, 0);
            code.visitFieldInsn(GETFIELD, node.name, field[0], field[1]);
        }
        code.visitMethodInsn(INVOKESPECIAL, node.name, "<init>", "(L" + RENDER + "TemplateMesh;[IZ)V", false);
        code.visitVarInsn(ASTORE, 1);
        for (int from : new int[]{1, 0}) { // copy.transforms.last().set(this.transforms.last())
            code.visitVarInsn(ALOAD, from);
            code.visitFieldInsn(GETFIELD, node.name, "transforms", "L" + POSES + ";");
            code.visitMethodInsn(INVOKEVIRTUAL, POSES, "last", "()L" + POSES + "$Pose;", false);
        }
        code.visitMethodInsn(INVOKEVIRTUAL, POSES + "$Pose", "set", "(L" + POSES + "$Pose;)V", false);
        int copied = 0;
        for (FieldNode field : node.fields) {
            if ((field.access & (ACC_STATIC | ACC_FINAL)) != 0 || field.name.startsWith("oalgo$")) continue;
            code.visitVarInsn(ALOAD, 1);
            code.visitVarInsn(ALOAD, 0);
            code.visitFieldInsn(GETFIELD, node.name, field.name, field.desc);
            code.visitFieldInsn(PUTFIELD, node.name, field.name, field.desc);
            copied++;
        }
        if (copied != 13) throw unexpected(node, "number of fields " + copied);
        code.visitVarInsn(ALOAD, 1);
        code.visitInsn(ICONST_1);
        code.visitFieldInsn(PUTFIELD, node.name, KEEP, "Z");
        code.visitVarInsn(ALOAD, 0);
        code.visitMethodInsn(INVOKEVIRTUAL, node.name, "reset", TO_BUFFER, false);
        code.visitInsn(POP);
        code.visitVarInsn(ALOAD, 1);
    }

    /** renderInto ends with "if (!oalgo$keep) reset();" */
    static void keepWhenDrawn(ClassNode node) {
        node.fields.add(new FieldNode(ACC_PRIVATE, KEEP, "Z", null, null));
        MethodNode render = method(node, "renderInto", "(L" + POSES + "$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V");
        MethodInsnNode reset = null;
        for (AbstractInsnNode insn : render.instructions)
            if (insn instanceof MethodInsnNode call && call.name.equals("reset")) reset = call;
        if (reset == null || !(reset.getPrevious() instanceof VarInsnNode self) || reset.getNext().getOpcode() != POP)
            throw unexpected(node, "end of renderInto");
        LabelNode end = new LabelNode();
        InsnList test = new InsnList();
        test.add(new VarInsnNode(ALOAD, 0));
        test.add(new FieldInsnNode(GETFIELD, node.name, KEEP, "Z"));
        test.add(new JumpInsnNode(IFNE, end));
        render.instructions.insertBefore(self, test);
        InsnList after = new InsnList();
        after.add(end);
        after.add(new FrameNode(F_SAME, 0, null, 0, null));
        render.instructions.insert(reset.getNext(), after);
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
