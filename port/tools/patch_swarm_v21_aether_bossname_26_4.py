#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for Aether-Suite boss null-name Netty disconnect (MC 26.4).

Root cause (Shard B Run 4 P0 player disconnect on Aether bosses):
  In MC 26.4, Entity.load(ValueInput) calls setCustomName(null) when a boss entity
  is spawned/loaded without a CustomName NBT tag. Slider, ValkyrieQueen, and
  EOTSController override setCustomName(Component) and forward `name` directly into
  setBossName(name) with no null guard; Slider, ValkyrieQueen, SunSpirit, and
  EOTSController all implement setBossName(Component) by storing `name` directly
  into a non-optional EntityDataSerializers.COMPONENT SynchedEntityData slot and
  calling bossFight.setName(name). When Netty encodes ClientboundSetEntityDataPacket,
  ComponentSerialization throws NPE and immediately disconnects the player.

Fix:
  1. Slider, ValkyrieQueen, SunSpirit, EOTSController -> setBossName(Component):
     prepend `if (name == null) return;` (explicit F_SAME FrameNode) so null never
     overwrites the boss's generated/loaded BossName or poisons SynchedEntityData.
  2. Slider, ValkyrieQueen, EOTSController -> setCustomName(Component):
     guard `this.setBossName(name)` with `if (name != null)` (explicit F_SAME
     FrameNode) after `super.setCustomName(name)`.

Exit codes:
  0: patched (or already patched under --check)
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

TARGET_ENTRIES = (
    "com/aetherteam/aether/entity/monster/dungeon/boss/Slider.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/SunSpirit.class",
    "io/github/razordevs/deep_aether/entity/living/boss/eots/EOTSController.class",
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class PatchAetherBossName {
    private static final String COMP_DESC = "(Lnet/minecraft/network/chat/Component;)V";
    private static final String SYNCHED = "net/minecraft/network/syncher/SynchedEntityData";
    private static final String BOSS_EVENT = "net/minecraft/server/level/ServerBossEvent";

    private static final Map<String, Boolean> EXPECT_CUSTOM_NAME = Map.of(
        "com/aetherteam/aether/entity/monster/dungeon/boss/Slider", Boolean.TRUE,
        "com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen", Boolean.TRUE,
        "com/aetherteam/aether/entity/monster/dungeon/boss/SunSpirit", Boolean.FALSE,
        "io/github/razordevs/deep_aether/entity/living/boss/eots/EOTSController", Boolean.TRUE
    );

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isAlo(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == var;
    }

    // Check setBossName body starting at `start`:
    // ALOAD 0; INVOKEVIRTUAL getEntityData; GETSTATIC DATA_BOSS_NAME*; ALOAD 1;
    // INVOKEVIRTUAL SynchedEntityData.set; ALOAD 0; GETFIELD bossFight; ALOAD 1;
    // INVOKEVIRTUAL ServerBossEvent.setName; RETURN
    private static boolean matchesSetBossNameBody(String owner, AbstractInsnNode start) {
        AbstractInsnNode i0 = start;
        AbstractInsnNode i1 = i0 != null ? nextReal(i0.getNext()) : null;
        AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
        AbstractInsnNode i3 = i2 != null ? nextReal(i2.getNext()) : null;
        AbstractInsnNode i4 = i3 != null ? nextReal(i3.getNext()) : null;
        AbstractInsnNode i5 = i4 != null ? nextReal(i4.getNext()) : null;
        AbstractInsnNode i6 = i5 != null ? nextReal(i5.getNext()) : null;
        AbstractInsnNode i7 = i6 != null ? nextReal(i6.getNext()) : null;
        AbstractInsnNode i8 = i7 != null ? nextReal(i7.getNext()) : null;
        AbstractInsnNode i9 = i8 != null ? nextReal(i8.getNext()) : null;
        if (i9 == null) return false;
        if (!isAlo(i0, 0)) return false;
        if (!(i1 instanceof MethodInsnNode) || !"getEntityData".equals(((MethodInsnNode) i1).name)) return false;
        if (!(i2 instanceof FieldInsnNode) || i2.getOpcode() != Opcodes.GETSTATIC
            || !owner.equals(((FieldInsnNode) i2).owner)
            || !((FieldInsnNode) i2).name.startsWith("DATA_BOSS_NAME")) return false;
        if (!isAlo(i3, 1)) return false;
        if (!(i4 instanceof MethodInsnNode) || !SYNCHED.equals(((MethodInsnNode) i4).owner)
            || !"set".equals(((MethodInsnNode) i4).name)) return false;
        if (!isAlo(i5, 0)) return false;
        if (!(i6 instanceof FieldInsnNode) || i6.getOpcode() != Opcodes.GETFIELD
            || !owner.equals(((FieldInsnNode) i6).owner)
            || !"bossFight".equals(((FieldInsnNode) i6).name)) return false;
        if (!isAlo(i7, 1)) return false;
        if (!(i8 instanceof MethodInsnNode) || !BOSS_EVENT.equals(((MethodInsnNode) i8).owner)
            || !"setName".equals(((MethodInsnNode) i8).name)) return false;
        return i9.getOpcode() == Opcodes.RETURN && nextReal(i9.getNext()) == null;
    }

    // Returns: 0 = already patched, 1 = unpatched (patched if !checkOnly), 2 = mismatch
    private static int processSetBossName(String owner, MethodNode mn, boolean checkOnly) {
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        if (first == null) return 2;

        // Already patched: ALOAD 1; IFNONNULL L; RETURN; <body...>
        if (isAlo(first, 1)) {
            AbstractInsnNode n1 = nextReal(first.getNext());
            AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
            AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
            if (n1 instanceof JumpInsnNode && n1.getOpcode() == Opcodes.IFNONNULL
                && n2 != null && n2.getOpcode() == Opcodes.RETURN
                && matchesSetBossNameBody(owner, n3)) {
                return 0;
            }
            return 2;
        }

        // Unpatched: <body...>
        if (matchesSetBossNameBody(owner, first)) {
            if (!checkOnly) {
                LabelNode nonNullLabel = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullLabel));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(nonNullLabel);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(first, guard);
            }
            return 1;
        }
        return 2;
    }

    // Returns: 0 = already patched, 1 = unpatched (patched if !checkOnly), 2 = mismatch
    private static int processSetCustomName(String owner, MethodNode mn, boolean checkOnly) {
        AbstractInsnNode i0 = nextReal(mn.instructions.getFirst());
        AbstractInsnNode i1 = i0 != null ? nextReal(i0.getNext()) : null;
        AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
        AbstractInsnNode i3 = i2 != null ? nextReal(i2.getNext()) : null;
        if (!isAlo(i0, 0) || !isAlo(i1, 1)) return 2;
        if (!(i2 instanceof MethodInsnNode) || i2.getOpcode() != Opcodes.INVOKESPECIAL
            || !"setCustomName".equals(((MethodInsnNode) i2).name)
            || !COMP_DESC.equals(((MethodInsnNode) i2).desc)) return 2;
        if (i3 == null) return 2;

        // Already patched: ALOAD 1; IFNULL L; ALOAD 0; ALOAD 1; INVOKEVIRTUAL owner.setBossName; L: RETURN
        if (isAlo(i3, 1)) {
            AbstractInsnNode i4 = nextReal(i3.getNext());
            AbstractInsnNode i5 = i4 != null ? nextReal(i4.getNext()) : null;
            AbstractInsnNode i6 = i5 != null ? nextReal(i5.getNext()) : null;
            AbstractInsnNode i7 = i6 != null ? nextReal(i6.getNext()) : null;
            AbstractInsnNode i8 = i7 != null ? nextReal(i7.getNext()) : null;
            if (i4 instanceof JumpInsnNode && i4.getOpcode() == Opcodes.IFNULL
                && isAlo(i5, 0) && isAlo(i6, 1)
                && i7 instanceof MethodInsnNode && i7.getOpcode() == Opcodes.INVOKEVIRTUAL
                && owner.equals(((MethodInsnNode) i7).owner)
                && "setBossName".equals(((MethodInsnNode) i7).name)
                && COMP_DESC.equals(((MethodInsnNode) i7).desc)
                && i8 != null && i8.getOpcode() == Opcodes.RETURN
                && nextReal(i8.getNext()) == null) {
                return 0;
            }
            return 2;
        }

        // Unpatched: ALOAD 0; ALOAD 1; INVOKEVIRTUAL owner.setBossName; RETURN
        AbstractInsnNode i4 = nextReal(i3.getNext());
        AbstractInsnNode i5 = i4 != null ? nextReal(i4.getNext()) : null;
        AbstractInsnNode i6 = i5 != null ? nextReal(i5.getNext()) : null;
        if (isAlo(i3, 0) && isAlo(i4, 1)
            && i5 instanceof MethodInsnNode && i5.getOpcode() == Opcodes.INVOKEVIRTUAL
            && owner.equals(((MethodInsnNode) i5).owner)
            && "setBossName".equals(((MethodInsnNode) i5).name)
            && COMP_DESC.equals(((MethodInsnNode) i5).desc)
            && i6 != null && i6.getOpcode() == Opcodes.RETURN
            && nextReal(i6.getNext()) == null) {
            if (!checkOnly) {
                LabelNode skipLabel = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pre.add(new JumpInsnNode(Opcodes.IFNULL, skipLabel));
                mn.instructions.insertBefore(i3, pre);

                InsnList post = new InsnList();
                post.add(skipLabel);
                post.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(i6, post);
            }
            return 1;
        }
        return 2;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchAetherBossName <check|patch> <inClass> <outClass>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        Boolean expectCustom = EXPECT_CUSTOM_NAME.get(cn.name);
        if (expectCustom == null) {
            System.err.println("Unexpected class name: " + cn.name);
            System.exit(2);
        }

        MethodNode setBossName = null;
        MethodNode setCustomName = null;
        for (MethodNode mn : cn.methods) {
            if ("setBossName".equals(mn.name) && COMP_DESC.equals(mn.desc)) {
                setBossName = mn;
            } else if ("setCustomName".equals(mn.name) && COMP_DESC.equals(mn.desc)) {
                setCustomName = mn;
            }
        }
        if (setBossName == null) {
            System.err.println("Missing setBossName in " + cn.name);
            System.exit(2);
        }
        if (expectCustom && setCustomName == null) {
            System.err.println("Missing setCustomName in " + cn.name);
            System.exit(2);
        }
        if (!expectCustom && setCustomName != null) {
            System.err.println("Unexpected setCustomName in " + cn.name);
            System.exit(2);
        }

        int rBoss = processSetBossName(cn.name, setBossName, checkOnly);
        int rCustom = expectCustom ? processSetCustomName(cn.name, setCustomName, checkOnly) : 0;
        if (rBoss == 2 || rCustom == 2) {
            System.err.println("Bytecode precondition mismatch in " + cn.name + ": setBossName=" + rBoss + " setCustomName=" + rCustom);
            System.exit(2);
        }
        if (rBoss == 0 && rCustom == 0) {
            System.out.println("ALREADY_PATCHED " + cn.name);
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED " + cn.name + " setBossName=" + rBoss + " setCustomName=" + rCustom);
            System.exit(1);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Path.of(args[2]), cw.toByteArray());
        System.out.println("PATCHED " + cn.name);
        System.exit(0);
    }
}
"""


def find_java_bin(tool: str) -> str:
    exe = f"{tool}.exe" if os.name == "nt" else tool
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        for base in (
            Path(r"C:\Program Files\Eclipse Adoptium"),
            Path(r"C:\Program Files\Java"),
            Path(r"C:\Program Files\Microsoft"),
        ):
            if base.is_dir():
                for jdk in sorted(base.iterdir(), reverse=True):
                    cand = jdk / "bin" / exe
                    if cand.is_file():
                        return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME)")


def find_asm_jars(explicit_dir: str | None = None) -> list[Path]:
    search_roots: list[Path] = []
    if explicit_dir:
        search_roots.append(Path(explicit_dir))
    env_asm = os.environ.get("ASM_LIB_DIR")
    if env_asm:
        search_roots.append(Path(env_asm))
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    search_roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    search_roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    asm_core: Path | None = None
    asm_tree: Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            if name.startswith("asm-") and len(name) > 4 and name[4].isdigit():
                if asm_core is None:
                    asm_core = p
            elif name.startswith("asm-tree-") and len(name) > 9 and name[9].isdigit():
                if asm_tree is None:
                    asm_tree = p
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm-9.*.jar and asm-tree-9.*.jar); set --asm-dir or ASM_LIB_DIR")


def rewrite_jar_deterministically(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                out_info.compress_type = info.compress_type
                out_info.external_attr = info.external_attr
                out_info.create_system = info.create_system
                out_info.flag_bits = info.flag_bits & ~0x08
                if info.filename.startswith(("META-INF/jars/", "META-INF/jarjar/")) and info.filename.endswith(".jar"):
                    out_info.compress_type = zipfile.ZIP_STORED
                if info.filename in replacements:
                    seen.add(info.filename)
                    out_info.date_time = FIXED_ZIP_TIME
                    data = replacements[info.filename]
                zout.writestr(out_info, data)
            missing = set(replacements.keys()) - seen
            if missing:
                raise RuntimeError(f"Entries not found in JAR: {sorted(missing)}")
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patcher(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 1

    orig_classes: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_ENTRIES:
            try:
                orig_classes[entry] = zf.read(entry)
            except KeyError:
                print(f"ERROR: {entry} not found in {jar_path}", file=sys.stderr)
                return 2

    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_jars = find_asm_jars(asm_dir)
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="patch_aether_boss_") as tmpdir:
        tmp = Path(tmpdir)
        src_file = tmp / "PatchAetherBossName.java"
        src_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        asm_cp = cp_sep.join(str(p) for p in asm_jars)
        comp = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src_file)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print(comp.stdout, end="")
            print(comp.stderr, end="", file=sys.stderr)
            return 1

        mode = "check" if check_only else "patch"
        replacements: dict[str, bytes] = {}
        any_unpatched = False

        for idx, entry in enumerate(TARGET_ENTRIES):
            in_cls = tmp / f"in_{idx}.class"
            out_cls = tmp / f"out_{idx}.class"
            in_cls.write_bytes(orig_classes[entry])
            run = subprocess.run(
                [java, "-cp", f"{asm_cp}{cp_sep}{tmp}", "PatchAetherBossName", mode, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
            )
            if run.stdout:
                print(run.stdout.strip())
            if run.stderr:
                print(run.stderr.strip(), file=sys.stderr)
            if run.returncode == 2:
                return 2
            if check_only:
                if run.returncode == 1:
                    any_unpatched = True
                elif run.returncode != 0:
                    return run.returncode
            else:
                if run.returncode != 0:
                    return run.returncode
                if out_cls.is_file():
                    replacements[entry] = out_cls.read_bytes()

        if check_only:
            return 1 if any_unpatched else 0

        if not replacements:
            return 0

        rewrite_jar_deterministically(jar_path, replacements)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch Aether-Suite boss null-name Netty disconnect.")
    parser.add_argument("--jar", required=True, type=Path, help="Path to Aether-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Check status only (0=patched, 1=unpatched, 2=mismatch)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args(argv)
    return run_patcher(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
