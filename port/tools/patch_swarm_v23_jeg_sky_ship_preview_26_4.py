#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for JEG's sky ships and Seed Renderer (MC 26.4).

Target: jegn-1.8.5+neoforge26.4.jar, SkyShipArmadaStructure$SkyShipPiece and $GuardianSpawnPiece

Bug: Seed Renderer draws distant structures by placing them in a stand-in world, on Distant Horizons' worker threads.
The sky ship asks that world for getLevel(), gets the real ServerLevel and writes to it: ServerLevel.setBlockEntity
waits for the server thread to load, or generate, a real chunk. Once the server has stopped nobody answers, the worker
waits for ever, and as it is not a daemon thread the game process stays alive after "Quit Game" with all its memory.
The preview also schedules the spawners, the guardian and the elytra of the ship in the real world.

Fix:
  - ServerLevel.setBlockEntity is only called on the server thread. Real world generation never needs it: its region
    already returns the block entity that belongs to the block.
  - Spawners, the guardian and the elytra are only scheduled for a real world (WorldGenRegion or ServerLevel),
    not for a stand-in.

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

STRUCTURE = "ttv/migami/jeg/worldgen/structure/SkyShipArmadaStructure"
ENTRIES = (f"{STRUCTURE}$SkyShipPiece.class", f"{STRUCTURE}$GuardianSpawnPiece.class")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchJegSkyShipPreview implements Opcodes {
    private static final String LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String REGION = "net/minecraft/server/level/WorldGenRegion";
    private static final String SERVER = "net/minecraft/server/MinecraftServer";
    private static final String ACCESSOR = "net/minecraft/world/level/ServerLevelAccessor";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String SCHEDULER = "ttv/migami/jeg/event/MainThreadLevelActionScheduler";
    private static final String SET_BLOCK_ENTITY = "oalgo$setBlockEntity";
    private static final String SCHEDULE = "oalgo$schedule";
    private static final String IS_REAL = "oalgo$isRealWorld";
    private static final int HELPER = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;

    private static final class Mismatch extends RuntimeException {
        Mismatch(String message) { super(message); }
    }

    private static MethodNode method(ClassNode node, String name, String firstParameter) {
        List<MethodNode> found = node.methods.stream()
                .filter(m -> m.name.equals(name) && m.desc.startsWith("(L" + firstParameter + ";")).toList();
        if (found.size() != 1) throw new Mismatch(found.size() + " methods " + name);
        return found.get(0);
    }

    private static MethodInsnNode onlyCall(MethodNode method, String owner, String name) {
        List<MethodInsnNode> found = new ArrayList<>();
        for (AbstractInsnNode n : method.instructions) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) found.add(m);
        }
        if (found.size() != 1) throw new Mismatch(found.size() + " calls to " + name + " in " + method.name);
        return found.get(0);
    }

    private static MethodInsnNode call(int opcode, String owner, String name, String desc) {
        return new MethodInsnNode(opcode, owner, name, desc, false);
    }

    private static void sameFrame(InsnList code, LabelNode label) {
        code.add(label);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
    }

    /** return world instanceof WorldGenRegion || world instanceof ServerLevel; */
    private static MethodNode isRealWorld() {
        MethodNode m = new MethodNode(HELPER, IS_REAL, "(Ljava/lang/Object;)Z", null, null);
        LabelNode region = new LabelNode();
        InsnList code = m.instructions;
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new TypeInsnNode(INSTANCEOF, REGION));
        code.add(new JumpInsnNode(IFNE, region));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new TypeInsnNode(INSTANCEOF, LEVEL));
        code.add(new InsnNode(IRETURN));
        sameFrame(code, region);
        code.add(new InsnNode(ICONST_1));
        code.add(new InsnNode(IRETURN));
        return m;
    }

    /** if (level.getServer().isSameThread()) level.setBlockEntity(blockEntity); */
    private static MethodNode setBlockEntity() {
        MethodNode m = new MethodNode(HELPER, SET_BLOCK_ENTITY, "(L" + LEVEL + ";L" + BLOCK_ENTITY + ";)V", null, null);
        LabelNode end = new LabelNode();
        InsnList code = m.instructions;
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(call(INVOKEVIRTUAL, LEVEL, "getServer", "()L" + SERVER + ";"));
        code.add(call(INVOKEVIRTUAL, SERVER, "isSameThread", "()Z"));
        code.add(new JumpInsnNode(IFEQ, end));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(call(INVOKEVIRTUAL, LEVEL, "setBlockEntity", "(L" + BLOCK_ENTITY + ";)V"));
        sameFrame(code, end);
        code.add(new InsnNode(RETURN));
        return m;
    }

    /** if (isRealWorld(world)) MainThreadLevelActionScheduler.scheduleNextTick(level, action); */
    private static MethodNode schedule(ClassNode node) {
        MethodNode m = new MethodNode(HELPER, SCHEDULE, "(L" + LEVEL + ";Ljava/lang/Runnable;L" + ACCESSOR + ";)V",
                null, null);
        LabelNode end = new LabelNode();
        InsnList code = m.instructions;
        code.add(new VarInsnNode(ALOAD, 2));
        code.add(call(INVOKESTATIC, node.name, IS_REAL, "(Ljava/lang/Object;)Z"));
        code.add(new JumpInsnNode(IFEQ, end));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(call(INVOKESTATIC, SCHEDULER, "scheduleNextTick", "(L" + LEVEL + ";Ljava/lang/Runnable;)V"));
        sameFrame(code, end);
        code.add(new InsnNode(RETURN));
        return m;
    }

    private static void skyShip(ClassNode node) {
        MethodNode marker = method(node, "handleDataMarker", "java/lang/String");
        MethodNode spawner = method(node, "placeGunnerSpawner", ACCESSOR);
        MethodNode set = setBlockEntity();
        for (MethodNode m : List.of(marker, spawner)) {
            m.instructions.set(onlyCall(m, LEVEL, "setBlockEntity"), call(INVOKESTATIC, node.name, set.name, set.desc));
        }
        MethodNode schedule = schedule(node);
        MethodInsnNode original = onlyCall(spawner, SCHEDULER, "scheduleNextTick");
        spawner.instructions.insertBefore(original, new VarInsnNode(ALOAD, 1));
        spawner.instructions.set(original, call(INVOKESTATIC, node.name, schedule.name, schedule.desc));
        onlyInRealWorld(node, method(node, "placeDamagedElytra", ACCESSOR));
        node.methods.addAll(List.of(isRealWorld(), set, schedule));
    }

    /** if (!isRealWorld(world)) return; where world is the first parameter of the method */
    private static void onlyInRealWorld(ClassNode node, MethodNode method) {
        LabelNode real = new LabelNode();
        InsnList code = new InsnList();
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(call(INVOKESTATIC, node.name, IS_REAL, "(Ljava/lang/Object;)Z"));
        code.add(new JumpInsnNode(IFNE, real));
        code.add(new InsnNode(RETURN));
        sameFrame(code, real);
        method.instructions.insert(code);
    }

    private static void guardian(ClassNode node) {
        onlyInRealWorld(node, method(node, "postProcess", "net/minecraft/world/level/WorldGenLevel"));
        node.methods.add(isRealWorld());
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        int patched = 0;
        int pending = 0;
        for (int i = 1; i < args.length; i++) {
            Path file = Path.of(args[i]);
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(file)).accept(node, 0);
            if (node.methods.stream().anyMatch(m -> m.name.equals(IS_REAL))) {
                System.out.println("ALREADY_PATCHED " + node.name);
                continue;
            }
            try {
                if (node.name.endsWith("$SkyShipPiece")) skyShip(node);
                else guardian(node);
            } catch (Mismatch e) {
                System.err.println("MISMATCH " + node.name + ": " + e.getMessage());
                System.exit(2);
            }
            if (checkOnly) {
                System.out.println("UNPATCHED " + node.name);
                pending++;
                continue;
            }
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(file, writer.toByteArray());
            System.out.println("PATCHED " + node.name);
            patched++;
        }
        if (pending > 0) System.exit(1);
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
            originals = {entry: jar.read(entry) for entry in ENTRIES}
    except KeyError as error:
        print(f"ERROR: {jar_path}: {error}", file=sys.stderr)
        return 2
    javac, java = find_java_bin("javac"), find_java_bin("java")
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_jeg_sky_ship_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchJegSkyShipPreview.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([javac, "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        files = {entry: tmp / f"{index}.bin" for index, entry in enumerate(ENTRIES)}
        for entry, file in files.items():
            file.write_bytes(originals[entry])
        code = subprocess.run([java, "-cp", os.pathsep.join((asm, str(tmp))), "PatchJegSkyShipPreview",
                               "check" if check_only else "patch", *map(str, files.values())]).returncode
        changed = {entry: file.read_bytes() for entry, file in files.items() if file.read_bytes() != originals[entry]}
        if code == 0 and changed:
            rewrite_jar(jar_path, changed)
        return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Keep JEG sky ship previews out of the real world.")
    parser.add_argument("--jar", required=True, type=Path, help="Path to the JEG jar")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1
    return run(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
