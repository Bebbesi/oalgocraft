#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Hexerei BookOfShadowsScreen (#2663).

Fixes P1 visual bug in hexerei-26.4.jar:
Right-clicking a fresh `hexerei:book_of_shadows` opens `BookOfShadowsScreen`
with `BookData.EMPTY` (`opened == false`), leaving `altar.openedPercent == 1.0f`
(closed). In MC 26.4, `BookOfShadowsScreen.extractRenderState` draws only the
flat cover rectangle (`fill(color2)` + `outline(color1)`) and skips
`PageDrawing.drawPagesGui(...)` whenever `openedPercent == 1.0f`, so players
see a blank flat pink rectangle with a thin yellow border.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
In `BookOfShadowsScreen.<init>(Player, InteractionHand)`, right after
`this.altar.fromItem = true;`, inserts:
  this.altar.currentBook = this.altar.currentBook.setOpened(true);
so opening the book from hand always opens directly to its pages.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\hexerei-26.4.jar")
TARGET_CLASS = "net/joefoxe/hexerei/screen/BookOfShadowsScreen.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchHexereiBookOpen {
    private static final String SCREEN = "net/joefoxe/hexerei/screen/BookOfShadowsScreen";
    private static final String ALTAR = "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile";
    private static final String BOOK_DATA = "net/joefoxe/hexerei/item/data_components/BookData";
    private static final String CTOR_DESC = "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)V";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode ctor = null;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && CTOR_DESC.equals(mn.desc)) {
                ctor = mn;
                break;
            }
        }
        if (ctor == null) {
            System.err.println("MISSING_CTOR " + CTOR_DESC);
            System.exit(2);
        }

        boolean alreadyPatched = false;
        FieldInsnNode anchor = null;
        for (AbstractInsnNode insn = ctor.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && BOOK_DATA.equals(mi.owner)
                    && "setOpened".equals(mi.name)
                    && ("(Z)L" + BOOK_DATA + ";").equals(mi.desc)) {
                alreadyPatched = true;
            }
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && ALTAR.equals(fi.owner)
                    && "fromItem".equals(fi.name)
                    && "Z".equals(fi.desc)) {
                anchor = fi;
            }
        }

        if (anchor == null) {
            System.err.println("ANCHOR_NOT_FOUND fromItem");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED BookOfShadowsScreen");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH BookOfShadowsScreen");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED BookOfShadowsScreen");
                System.exit(0);
            }
            InsnList inject = new InsnList();
            inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
            inject.add(new FieldInsnNode(Opcodes.GETFIELD, SCREEN, "altar", "L" + ALTAR + ";"));
            inject.add(new InsnNode(Opcodes.DUP));
            inject.add(new FieldInsnNode(Opcodes.GETFIELD, ALTAR, "currentBook", "L" + BOOK_DATA + ";"));
            inject.add(new InsnNode(Opcodes.ICONST_1));
            inject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOK_DATA, "setOpened", "(Z)L" + BOOK_DATA + ";", false));
            inject.add(new FieldInsnNode(Opcodes.PUTFIELD, ALTAR, "currentBook", "L" + BOOK_DATA + ";"));
            ctor.instructions.insert(anchor, inject);

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED BookOfShadowsScreen");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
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
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="hx_book_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchHexereiBookOpen.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchHexereiBookOpen", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
