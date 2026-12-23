#!/usr/bin/env python3
"""
v23 P0 Client Render Frame CTD fix for pneumaticcraft-repressurized-8.2.25+mc26.4.jar:
`NullPointerException: Cannot invoke "com.mojang.blaze3d.vertex.VertexFormat.contains(String)" because "f" is null`
at `me.desht.pneumaticcraft.client.util.GuiVertexRenderState.lambda$buildVertices$0(GuiVertexRenderState.java:48)`.

Root cause (caught live on `kay` opening `AirCompressorScreen`, #2565):
  In MC 26.4, `RenderPipeline.getVertexFormatBindings()` can contain `null` slots.
  `GuiVertexRenderState.buildVertices` streams `getVertexFormatBindings().stream().anyMatch(f -> f.contains("UV0"))`,
  so `lambda$buildVertices$0(VertexFormat f)` throws NPE on the first `null` binding
  and crashes the Render Frame immediately upon opening any PneumaticCraft machine GUI
  that renders custom 2D GUI vertices (pressure gauges, etc.).

Fix (idempotent, deterministic, OW2 ASM 9.x — ClassReader.accept(cn, 0) +
ClassWriter.COMPUTE_MAXS + explicit FrameNode(F_SAME) + BasicVerifier;
never COMPUTE_FRAMES; preserves #408):
  Prepends `if (f == null) return false;` to
  `me/desht/pneumaticcraft/client/util/GuiVertexRenderState.lambda$buildVertices$0(Lcom/mojang/blaze3d/vertex/VertexFormat;)Z`.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
TARGET_ENTRY = "me/desht/pneumaticcraft/client/util/GuiVertexRenderState.class"
FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join("C:\\", "oalgocraft", "_tech_lab_server", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchPncGuiVertexNpe {
    static final String CLASS_ENTRY =
        "me/desht/pneumaticcraft/client/util/GuiVertexRenderState.class";
    static final String METHOD_NAME = "lambda$buildVertices$0";
    static final String METHOD_DESC = "(Lcom/mojang/blaze3d/vertex/VertexFormat;)Z";

    static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode n = list.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    static boolean isAlreadyGuarded(MethodNode mn) {
        AbstractInsnNode i0 = firstReal(mn.instructions);
        AbstractInsnNode i1 = nextReal(i0);
        AbstractInsnNode i2 = nextReal(i1);
        AbstractInsnNode i3 = nextReal(i2);
        return (i0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)
            && (i1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNONNULL)
            && (i2 != null && i2.getOpcode() == Opcodes.ICONST_0)
            && (i3 != null && i3.getOpcode() == Opcodes.IRETURN);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchPncGuiVertexNpe <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inFile = Paths.get(args[1]).resolve(CLASS_ENTRY);
        Path outFile = Paths.get(args[2]).resolve(CLASS_ENTRY);

        if (!Files.exists(inFile)) {
            System.err.println("MISSING_CLASS: " + CLASS_ENTRY);
            System.exit(2);
        }
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (METHOD_NAME.equals(mn.name) && METHOD_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD: " + CLASS_ENTRY + " " + METHOD_NAME + METHOD_DESC);
            System.exit(2);
        }

        if (isAlreadyGuarded(target)) {
            System.out.println("PATCHED sites=1");
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED sites=1");
            System.exit(1);
        }

        LabelNode lNonNull = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        prefix.add(new InsnNode(Opcodes.ICONST_0));
        prefix.add(new InsnNode(Opcodes.IRETURN));
        prefix.add(lNonNull);
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        target.instructions.insert(prefix);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        analyzer.analyze(cn.name, target);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("APPLIED sites=1");
        System.exit(0);
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    search_dirs: list[Path] = []
    if asm_dir:
        search_dirs.append(Path(asm_dir))
    for d in DEFAULT_ASM_DIRS:
        if d:
            search_dirs.append(Path(d))

    needed = ("asm", "asm-tree", "asm-analysis")
    for base in search_dirs:
        if not base.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(base.rglob("*.jar"), reverse=True):
            name = jar.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            for prefix in needed:
                if prefix not in found and name.startswith(prefix + "-9."):
                    found[prefix] = jar
        if len(found) == len(needed):
            return [found[k] for k in needed]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis). Pass --asm-dir."
    )


def rewrite_jar_deterministic(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    zout.writestr(ninfo, updates[info.filename])
                else:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    ninfo.comment = info.comment
                    ninfo.extra = info.extra
                    zout.writestr(ninfo, zin.read(info.filename))

        with zipfile.ZipFile(tmp_path, "r") as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
            names = check.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError("Duplicate ZIP entries detected after rewrite")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patcher(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    cp_sep = ";" if os.name == "nt" else ":"
    asm_cp = cp_sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_pnc_gui_") as td:
        tmp = Path(td)
        src_file = tmp / "PatchPncGuiVertexNpe.java"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        src_file.write_text(JAVA_SRC, encoding="utf-8")

        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                print(f"MISSING_ENTRY: {TARGET_ENTRY}", file=sys.stderr)
                return 2
            dest = in_dir / TARGET_ENTRY
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(TARGET_ENTRY))

        c_res = subprocess.run(
            ["javac", "-cp", asm_cp, str(src_file)],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "check" if check_only else "apply"
        r_res = subprocess.run(
            ["java", "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchPncGuiVertexNpe", mode, str(in_dir), str(out_dir)],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout.strip())
        if r_res.stderr:
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if not check_only:
            out_file = out_dir / TARGET_ENTRY
            if out_file.is_file():
                rewrite_jar_deterministic(jar_path, {TARGET_ENTRY: out_file.read_bytes()})
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fix P0 PneumaticCraft GuiVertexRenderState.buildVertices NPE on null VertexFormat binding."
    )
    parser.add_argument("--jar", required=True, type=Path, help=f"Path to {TARGET_JAR}")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=unpatched, 2=mismatch")
    mode_group.add_argument("--apply", action="store_true", help="Apply patch in-place (default)")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"JAR not found: {args.jar}", file=sys.stderr)
        return 2
    return run_patcher(args.jar, check_only=args.check, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
