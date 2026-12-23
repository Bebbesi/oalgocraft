#!/usr/bin/env python3
"""
v23 P1 Visual Bug fix for FluxNetworks-26.4-8.1.0-SNAPSHOT.jar:
Giant blown-up white over-scaled texture quad covering the left half of all FluxNetworks GUIs.

Root cause (caught live opening `fluxnetworks:flux_controller`, #2573):
  MC 26.4's `GuiGraphicsExtractor.blit(Identifier, int, int, int, int, float, float, float, float)`
  takes `(texture, x0, y0, x1, y1, u0, v0, u1, v1)`.
  `sonar/fluxnetworks/client/gui/basic/GuiFocusable` passed legacy 1.21 `innerBlit`
  argument order `(x0, x1, y0, y1, u0, u1, v0, v1)` in BOTH helper methods:
    1. `blitBackgroundOrFrame(GuiGraphicsExtractor)`: passed `(cx-86, cx+86, cy-86, cy+86, 0f, 1f, 0f, 1f)`
       instead of `(cx-86, cy-86, cx+86, cy+86, 0f, 0f, 1f, 1f)`.
    2. `blitF(GuiGraphicsExtractor, float x, float y, float w, float h, float u, float v, float uw, float vh)`:
       passed `((int)x, (int)(x+w), (int)y, (int)(y+h), u0, u1, v0, v1)`
       instead of `((int)x, (int)y, (int)(x+w), (int)(y+h), u0, v0, u1, v1)`.
  Swapping `(x1, y0)` and `(u1, v0)` stretched `gui_background.png` (`688x688`, `blur: true`)
  and all `gui_icon.png` buttons into giant white quads across the left half of the screen.

Fix (idempotent, deterministic, OW2 ASM 9.x — ClassReader.accept(cn, 0) +
ClassWriter.COMPUTE_MAXS + BasicVerifier; never COMPUTE_FRAMES):
  Rewrites both `GuiFocusable.blitBackgroundOrFrame` and `GuiFocusable.blitF` to pass
  `(x0, y0, x1, y1, u0, v0, u1, v1)` to `GuiGraphicsExtractor.blit`.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"
TARGET_ENTRY = "sonar/fluxnetworks/client/gui/basic/GuiFocusable.class"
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

public class PatchFluxGuiBlit {
    static final String CLASS_ENTRY = "sonar/fluxnetworks/client/gui/basic/GuiFocusable.class";
    static final String OWNER = "sonar/fluxnetworks/client/gui/basic/GuiFocusable";
    static final String GUI_GFX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String ID_DESC = "Lnet/minecraft/resources/Identifier;";
    static final String BLIT_DESC = "(" + ID_DESC + "IIIIFFFF)V";

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static int checkBgState(MethodNode mn) {
        List<AbstractInsnNode> insns = realInsns(mn.instructions);
        for (int i = 4; i < insns.size(); i++) {
            if (insns.get(i) instanceof MethodInsnNode m
                    && GUI_GFX.equals(m.owner) && "blit".equals(m.name) && BLIT_DESC.equals(m.desc)) {
                int o1 = insns.get(i - 4).getOpcode();
                int o2 = insns.get(i - 3).getOpcode();
                int o3 = insns.get(i - 2).getOpcode();
                int o4 = insns.get(i - 1).getOpcode();
                if (o1 == Opcodes.FCONST_0 && o2 == Opcodes.FCONST_0 && o3 == Opcodes.FCONST_1 && o4 == Opcodes.FCONST_1) {
                    return 0; // patched
                }
                if (o1 == Opcodes.FCONST_0 && o2 == Opcodes.FCONST_1 && o3 == Opcodes.FCONST_0 && o4 == Opcodes.FCONST_1) {
                    return 1; // unpatched
                }
            }
        }
        return 2; // mismatch
    }

    static int checkBlitFState(MethodNode mn) {
        List<AbstractInsnNode> insns = realInsns(mn.instructions);
        for (int i = 4; i < insns.size(); i++) {
            if (insns.get(i) instanceof MethodInsnNode m
                    && GUI_GFX.equals(m.owner) && "blit".equals(m.name) && BLIT_DESC.equals(m.desc)) {
                if (insns.get(i - 4) instanceof VarInsnNode v1
                        && insns.get(i - 3) instanceof VarInsnNode v2
                        && insns.get(i - 2) instanceof VarInsnNode v3
                        && insns.get(i - 1) instanceof VarInsnNode v4
                        && v1.getOpcode() == Opcodes.FLOAD && v2.getOpcode() == Opcodes.FLOAD
                        && v3.getOpcode() == Opcodes.FLOAD && v4.getOpcode() == Opcodes.FLOAD) {
                    if (v1.var == 9 && v2.var == 10 && v3.var == 11 && v4.var == 12) return 0; // patched
                    if (v1.var == 9 && v2.var == 11 && v3.var == 10 && v4.var == 12) return 1; // unpatched
                }
            }
        }
        return 2; // mismatch
    }

    static void rewriteBg(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        // int cx = this.width / 2;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "width", "I"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // int cy = this.height / 2 + 5;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "height", "I"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // guiGraphics.blit(BACKGROUND, cx - 86, cy - 86, cx + 86, cy + 86, 0f, 0f, 1f, 1f);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "BACKGROUND", ID_DESC));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 86));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 86));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 86));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 86));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GFX, "blit", BLIT_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    static void rewriteBlitF(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        // float u0 = u / 512f; (slot 9)
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new LdcInsnNode(512.0f));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new VarInsnNode(Opcodes.FSTORE, 9));
        // float v0 = v / 512f; (slot 10)
        il.add(new VarInsnNode(Opcodes.FLOAD, 6));
        il.add(new LdcInsnNode(512.0f));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new VarInsnNode(Opcodes.FSTORE, 10));
        // float u1 = (u + uw) / 512f; (slot 11)
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new VarInsnNode(Opcodes.FLOAD, 7));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new LdcInsnNode(512.0f));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new VarInsnNode(Opcodes.FSTORE, 11));
        // float v1 = (v + vh) / 512f; (slot 12)
        il.add(new VarInsnNode(Opcodes.FLOAD, 6));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new LdcInsnNode(512.0f));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new VarInsnNode(Opcodes.FSTORE, 12));
        // guiGraphics.blit(ICON, (int)x, (int)y, (int)(x + w), (int)(y + h), u0, v0, u1, v1);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "ICON", ID_DESC));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new VarInsnNode(Opcodes.FLOAD, 10));
        il.add(new VarInsnNode(Opcodes.FLOAD, 11));
        il.add(new VarInsnNode(Opcodes.FLOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GFX, "blit", BLIT_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchFluxGuiBlit <check|apply> <inDir> <outDir>");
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

        MethodNode bgMethod = null;
        MethodNode blitFMethod = null;
        for (MethodNode mn : cn.methods) {
            if ("blitBackgroundOrFrame".equals(mn.name) && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V".equals(mn.desc)) {
                bgMethod = mn;
            } else if ("blitF".equals(mn.name) && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;FFFFFFFF)V".equals(mn.desc)) {
                blitFMethod = mn;
            }
        }
        if (bgMethod == null || blitFMethod == null) {
            System.err.println("MISSING_METHOD in GuiFocusable");
            System.exit(2);
        }

        int sBg = checkBgState(bgMethod);
        int sBf = checkBlitFState(blitFMethod);
        if (sBg == 2 || sBf == 2) {
            System.err.println("MISMATCH sBg=" + sBg + " sBf=" + sBf);
            System.exit(2);
        }
        if (sBg == 0 && sBf == 0) {
            System.out.println("PATCHED sites=2");
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED sBg=" + sBg + " sBf=" + sBf);
            System.exit(1);
        }

        if (sBg == 1) rewriteBg(bgMethod);
        if (sBf == 1) rewriteBlitF(blitFMethod);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        analyzer.analyze(cn.name, bgMethod);
        analyzer.analyze(cn.name, blitFMethod);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("APPLIED sites=2");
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

    with tempfile.TemporaryDirectory(prefix="oalgo_flux_blit_") as td:
        tmp = Path(td)
        src_file = tmp / "PatchFluxGuiBlit.java"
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
            ["java", "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchFluxGuiBlit", mode, str(in_dir), str(out_dir)],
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
        description="Fix FluxNetworks GuiFocusable swapped GuiGraphicsExtractor.blit(x0,y0,x1,y1,u0,v0,u1,v1) arguments."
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
