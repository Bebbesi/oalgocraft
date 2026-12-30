#!/usr/bin/env python3
"""Repair the Rocket Engineer Table, rocket assembly and two fluid blocks of Creating Space (Create-Suite-26.4.jar).

Packets: `EngineerTableCraft`, `RocketEngineerTableSync` and `RocketAssemblePacket` are registered as packets that handle
themselves, but do not implement `SelfHandlingPayload`. The server threw a ClassCastException for each of them, so the
table forgot its settings, no engine blueprint was made and rockets were not assembled. The method `handle` is there
already, in `BlockEntityConfigurationPacket`; the patch adds the interface. The client also chooses the item that
`EngineerTableCraft` puts into the table, so the server now takes only a single engine blueprint.

Fluids: `AirLiquefierBlockEntity` and `RoomPressuriserBlockEntity` (Oxygen Sealer) threw a NullPointerException when a mod
asked for their tank without a side. They return the tank now.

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
    "com/rae/creatingspace/content/rocket/engine/table/EngineerTableCraft.class",
    "com/rae/creatingspace/content/rocket/network/RocketEngineerTableSync.class",
    "com/rae/creatingspace/legacy/utilities/packet/RocketAssemblePacket.class",
    "com/rae/creatingspace/content/recipes/air_liquefying/AirLiquefierBlockEntity.class",
    "com/rae/creatingspace/content/life_support/sealer/RoomPressuriserBlockEntity.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchClasses implements Opcodes {
    static final String SELF_HANDLING = "net/createmod/catnip/api/network/SelfHandlingPayload";
    static final String PACKET = "com/rae/creatingspace/content/rocket/engine/table/EngineerTableCraft";
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String BLUEPRINT = "com/rae/creatingspace/content/rocket/engine/table/EngineFabricationBlueprint";
    static final String TANK = "(Lnet/minecraft/core/Direction;)Lnet/neoforged/neoforge/transfer/ResourceHandler;";

    static boolean patch(ClassNode node) {
        if (node.name.endsWith("BlockEntity")) return tank(node);
        if (node.interfaces.contains(SELF_HANDLING)) return false;
        if (!node.superName.endsWith("/BlockEntityConfigurationPacket")) throw unexpected(node, "parent " + node.superName);
        node.interfaces.add(SELF_HANDLING);
        if (node.name.equals(PACKET)) onlyBlueprints(node);
        return true;
    }

    /** if (!(engineBlueprint.getItem() instanceof EngineFabricationBlueprint) || engineBlueprint.getCount() != 1) return; */
    static void onlyBlueprints(ClassNode node) {
        MethodNode apply = method(node, "applySettings", "(Lnet/minecraft/server/level/ServerPlayer;"
            + "Lcom/rae/creatingspace/content/rocket/engine/table/RocketEngineerTableBlockEntity;)V");
        if (apply == null) throw unexpected(node, "applySettings");
        LabelNode refuse = new LabelNode(), accept = new LabelNode();
        InsnList test = new InsnList();
        test.add(new VarInsnNode(ALOAD, 0));
        test.add(new FieldInsnNode(GETFIELD, PACKET, "engineBlueprint", "L" + STACK + ";"));
        test.add(new MethodInsnNode(INVOKEVIRTUAL, STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
        test.add(new TypeInsnNode(INSTANCEOF, BLUEPRINT));
        test.add(new JumpInsnNode(IFEQ, refuse));
        test.add(new VarInsnNode(ALOAD, 0));
        test.add(new FieldInsnNode(GETFIELD, PACKET, "engineBlueprint", "L" + STACK + ";"));
        test.add(new MethodInsnNode(INVOKEVIRTUAL, STACK, "getCount", "()I", false));
        test.add(new InsnNode(ICONST_1));
        test.add(new JumpInsnNode(IF_ICMPEQ, accept));
        test.add(refuse);
        test.add(new FrameNode(F_SAME, 0, null, 0, null));
        test.add(new InsnNode(RETURN));
        test.add(accept);
        test.add(new FrameNode(F_SAME, 0, null, 0, null));
        apply.instructions.insert(test);
    }

    /** if (side == null) return tank; */
    static boolean tank(ClassNode node) {
        MethodNode get = method(node, "getFluidInvCapability", TANK);
        if (get == null) throw unexpected(node, "getFluidInvCapability");
        FieldInsnNode tank = null;
        for (AbstractInsnNode insn : get.instructions) {
            if (insn instanceof JumpInsnNode jump && jump.getOpcode() == IFNONNULL) return false;
            if (insn.getOpcode() == ARETURN && insn.getPrevious() instanceof FieldInsnNode field) tank = field;
        }
        if (tank == null) throw unexpected(node, "getFluidInvCapability body");
        LabelNode side = new LabelNode();
        InsnList test = new InsnList();
        test.add(new VarInsnNode(ALOAD, 1));
        test.add(new JumpInsnNode(IFNONNULL, side));
        test.add(new VarInsnNode(ALOAD, 0));
        test.add(new FieldInsnNode(GETFIELD, tank.owner, tank.name, tank.desc));
        test.add(new InsnNode(ARETURN));
        test.add(side);
        test.add(new FrameNode(F_SAME, 0, null, 0, null));
        get.instructions.insert(test);
        return true;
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
