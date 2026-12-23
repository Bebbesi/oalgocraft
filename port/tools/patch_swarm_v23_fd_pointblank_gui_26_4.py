#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + asset patcher for MC 26.4 GUI bugs (#2624):

1. FarmersDelight-Suite-26.4.jar (target: fd):
   In MC 1.21.4+ / 26.4, Slot.getNoItemIcon() resolves on the GUI sprite atlas
   (assets/<ns>/textures/gui/sprites/<path>.png), not the item texture folder.
   Copies the existing empty container slot icon PNGs into the exact GUI sprite
   paths referenced by CookingPotMenu, CopperPotMenu, MonsterPotMenu, and
   JuicerMenu so empty bowl/bottle slots render cleanly instead of missingno.

2. pointblank-neoforge-26.4-2.2.0.jar (target: pointblank):
   In MC 26.4 (SDL3), InputConstants.KEY_ESCAPE changed from GLFW 256 to 41.
   CraftingScreen.keyPressed(KeyEvent) still compares event.key() != 256 when
   searchBox is focused, causing ESC (41) to be swallowed and trapping the
   player in the Printer GUI. Replaces `sipush 256` with `bipush 41` via
   OW2 ASM 9.x (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS).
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

DEFAULT_FD_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\FarmersDelight-Suite-26.4.jar")
DEFAULT_PB_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\pointblank-neoforge-26.4-2.2.0.jar")

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

FD_SPRITE_COPIES: list[tuple[str, str]] = [
    (
        "assets/farmersdelight/textures/item/empty_container_slot_bowl.png",
        "assets/farmersdelight/textures/gui/sprites/item/empty_container_slot_bowl.png",
    ),
    (
        "assets/farmersdelight/textures/item/empty_container_slot_bowl.png",
        "assets/farmersdelight/textures/gui/sprites/container/slot/empty_container_slot_bowl.png",
    ),
    (
        "assets/dungeonsdelight/textures/item/empty_container_slot_bowl.png",
        "assets/dungeonsdelight/textures/gui/sprites/container/slot/bowl.png",
    ),
    (
        "assets/expandeddelight/textures/item/empty_container_slot_bottle.png",
        "assets/expandeddelight/textures/gui/sprites/item/empty_container_slot_bottle.png",
    ),
]

PB_CLASS = "com/vicmatskiv/pointblank/client/gui/CraftingScreen.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchPointBlankEsc {
    private static final String TARGET_METHOD = "keyPressed";
    private static final String TARGET_DESC = "(Lnet/minecraft/client/input/KeyEvent;)Z";
    private static final String KEY_EVENT = "net/minecraft/client/input/KeyEvent";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && KEY_EVENT.equals(mi.owner)
                    && "key".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                AbstractInsnNode n1 = mi.getNext();
                AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                if (n1 instanceof IntInsnNode ii && n2 instanceof JumpInsnNode ji
                        && ji.getOpcode() == Opcodes.IF_ICMPEQ) {
                    if (ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 256) {
                        unpatched++;
                        if ("apply".equals(mode)) {
                            target.instructions.set(ii, new IntInsnNode(Opcodes.BIPUSH, 41));
                        }
                    } else if (ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 41) {
                        patched++;
                    }
                }
            }
        }

        if (unpatched == 0 && patched == 0) {
            System.err.println("PATTERN_NOT_FOUND");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (unpatched == 0 && patched > 0) {
                System.out.println("ALREADY_PATCHED sites=" + patched);
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH unpatched=" + unpatched + " patched=" + patched);
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (unpatched == 0 && patched > 0) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED sites=" + patched);
                System.exit(0);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED sites=" + unpatched);
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (
        os.environ.get("JAVA_HOME"),
        r"C:\oalgocraft\_build\jdk25",
    ):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    needed = ("asm", "asm-tree")
    jars: list[str] = []
    for artifact in needed:
        adir = root / artifact
        if not adir.is_dir():
            raise FileNotFoundError(f"Missing OW2 ASM cache dir: {adir}")
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar_with_replacements(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            existing_names: set[str] = set()
            for info in zin.infolist():
                existing_names.add(info.filename)
                if info.filename in replacements:
                    new_info = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, replacements[info.filename])
                else:
                    data = zin.read(info.filename)
                    zout.writestr(info, data)
            for name in sorted(additions):
                if name in existing_names:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def handle_fd(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"[fd] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        replacements: dict[str, bytes] = {}
        additions: dict[str, bytes] = {}
        missing_sources = [src for src, _ in FD_SPRITE_COPIES if src not in names]
        if missing_sources:
            print(f"[fd] ERROR: missing source sprites: {missing_sources}", file=sys.stderr)
            return 2
        for src, dst in FD_SPRITE_COPIES:
            src_bytes = z.read(src)
            if dst not in names:
                additions[dst] = src_bytes
            elif z.read(dst) != src_bytes:
                replacements[dst] = src_bytes

    if not replacements and not additions:
        print(f"[fd] OK: all {len(FD_SPRITE_COPIES)} GUI slot sprites already present")
        return 0

    if not apply_mode:
        print(f"[fd] NEEDS_PATCH: {len(additions)} missing, {len(replacements)} mismatched")
        return 1

    rewrite_jar_with_replacements(jar_path, replacements, additions)
    print(f"[fd] PATCHED: added={len(additions)} updated={len(replacements)} -> {jar_path}")
    return 0


def handle_pointblank(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"[pointblank] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if PB_CLASS not in z.namelist():
            print(f"[pointblank] ERROR: missing class {PB_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(PB_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="pb_esc_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchPointBlankEsc.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run(
            [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if apply_mode else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchPointBlankEsc", mode, str(in_file)]
        if apply_mode:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        out_msg = (r_res.stdout or r_res.stderr).strip()
        print(f"[pointblank] {out_msg}")
        if r_res.returncode != 0:
            return r_res.returncode

        if apply_mode:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar_with_replacements(jar_path, {PB_CLASS: new_bytes}, {})
                print(f"[pointblank] WROTE {PB_CLASS} -> {jar_path}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true", help="Verify patch status (0=patched, 1=needs patch, 2=invalid)")
    mx.add_argument("--apply", action="store_true", help="Apply patch idempotently")
    ap.add_argument("--target", choices=("all", "fd", "pointblank"), default="all")
    ap.add_argument("--fd-jar", type=Path, default=DEFAULT_FD_JAR)
    ap.add_argument("--pointblank-jar", type=Path, default=DEFAULT_PB_JAR)
    args = ap.parse_args()

    rc = 0
    if args.target in ("all", "fd"):
        rc = max(rc, handle_fd(args.fd_jar, args.apply))
    if args.target in ("all", "pointblank"):
        rc = max(rc, handle_pointblank(args.pointblank_jar, args.apply))
    return rc


if __name__ == "__main__":
    sys.exit(main())
