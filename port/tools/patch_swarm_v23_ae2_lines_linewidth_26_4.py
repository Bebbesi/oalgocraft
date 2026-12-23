#!/usr/bin/env python3
"""
v23 P0 Render Frame CTD fix for AE2-Suite-26.4.jar:
`IllegalStateException: Missing elements in vertex` on MC 26.4 LINES_TRANSLUCENT renderer.

Root cause:
  MC 26.4's `RenderTypes.linesTranslucent()` uses vertex format
  `DefaultVertexFormat.POSITION_COLOR_NORMAL_LINE_WIDTH`, which requires
  `VertexConsumer.setLineWidth(float)` on every line vertex.
  `com/moakiee/ae2lt/client/render/WirelessConnectorRenderer.renderLine(...)`
  submits `RenderTypes.linesTranslucent()` geometry whose lambda
  `lambda$renderLine$0` emits 2 line vertices via `addVertex -> setColor -> setNormal`
  without calling `setLineWidth(float)`.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Appends `FCONST_2` + `INVOKEINTERFACE VertexConsumer.setLineWidth(F)LVertexConsumer;`
  immediately after both `VertexConsumer.setNormal(...)` calls in
  `WirelessConnectorRenderer.lambda$renderLine$0`
  (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + BasicVerifier check;
  never COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "AE2-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join("C:\\", "oalgocraft", "_tech_lab_server", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchAe2LinesWidth {
    static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String SET_LINE_WIDTH_DESC = "(F)L" + VERTEX_CONSUMER + ";";

    static final String CLASS_ENTRY =
        "com/moakiee/ae2lt/client/render/WirelessConnectorRenderer.class";
    static final String METHOD_NAME = "lambda$renderLine$0";
    static final String METHOD_DESC =
        "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;[ILcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V";
    static final int EXPECTED_SITES = 2;

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    static boolean hasFollowingSetLineWidth(AbstractInsnNode setNormalCall) {
        AbstractInsnNode n1 = nextReal(setNormalCall);
        AbstractInsnNode n2 = nextReal(n1);
        if (n1 == null || !(n2 instanceof MethodInsnNode m)) return false;
        boolean loadsFloat = (n1.getOpcode() == Opcodes.FCONST_2
            || n1.getOpcode() == Opcodes.FCONST_1
            || (n1 instanceof LdcInsnNode ldc && ldc.cst instanceof Float));
        return loadsFloat
            && VERTEX_CONSUMER.equals(m.owner)
            && "setLineWidth".equals(m.name)
            && SET_LINE_WIDTH_DESC.equals(m.desc);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchAe2LinesWidth <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inFile = Paths.get(args[1]).resolve(CLASS_ENTRY);
        Path outFile = Paths.get(args[2]).resolve(CLASS_ENTRY);

        if (!Files.exists(inFile)) {
            System.err.println("MISSING_CLASS: " + CLASS_ENTRY);
            System.exit(2);
        }
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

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

        List<MethodInsnNode> normalCalls = new ArrayList<>();
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && VERTEX_CONSUMER.equals(min.owner)
                    && "setNormal".equals(min.name)) {
                normalCalls.add(min);
            }
        }
        if (normalCalls.size() != EXPECTED_SITES) {
            System.err.println("UNEXPECTED_SITE_COUNT: expected=" + EXPECTED_SITES + " found=" + normalCalls.size());
            System.exit(2);
        }

        int already = 0;
        for (MethodInsnNode call : normalCalls) {
            if (hasFollowingSetLineWidth(call)) already++;
        }

        if (already == normalCalls.size()) {
            System.out.println("PATCHED sites=" + already);
            System.exit(0);
        }
        if (already != 0) {
            System.err.println("PARTIAL_PATCH_STATE: already=" + already + "/" + normalCalls.size());
            System.exit(2);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED sites=" + normalCalls.size());
            System.exit(1);
        }

        for (MethodInsnNode call : normalCalls) {
            InsnList add = new InsnList();
            add.add(new InsnNode(Opcodes.FCONST_2));
            add.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                VERTEX_CONSUMER,
                "setLineWidth",
                SET_LINE_WIDTH_DESC,
                true
            ));
            target.instructions.insert(call, add);
        }

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        analyzer.analyze(cn.name, target);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("APPLIED sites=" + normalCalls.size());
        System.exit(0);
    }
}
"""

TARGET_ENTRY = "com/moakiee/ae2lt/client/render/WirelessConnectorRenderer.class"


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

    with tempfile.TemporaryDirectory(prefix="oalgo_ae2_lines_") as td:
        tmp = Path(td)
        src_file = tmp / "PatchAe2LinesWidth.java"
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
            ["java", "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchAe2LinesWidth", mode, str(in_dir), str(out_dir)],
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
        description="Fix MC 26.4 LINES_TRANSLUCENT setLineWidth CTD in AE2-Suite-26.4.jar."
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
