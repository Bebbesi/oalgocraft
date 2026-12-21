#!/usr/bin/env python3
"""p3o fix for Create-Suite hardcoded 24-bit RGB (alpha=0) text() colors (MC 26.4).

Root cause (caught on Schematicannon screenshot + bytecode scan):
  In MC 26.4, `GuiGraphicsExtractor.text(Font, FormattedCharSequence, int, int, int, boolean)`
  silently skips rendering whenever `ARGB.alpha(color) == 0`.
  `Create-Suite-26.4.jar` contains ~81 call sites (including `SchematicannonScreen`
  title `0x00505050`, status/error text `0x00DDEEFF`, and
  `AbstractSimiContainerScreen.renderPlayerInventory` label `0x00404040`) that pass
  hardcoded 24-bit RGB integer constants (`0x00XXXXXX`, alpha == 0) directly to
  `GuiGraphicsExtractor.text(...)` / `centeredText(...)`.

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly preserving nested JiJ entries as ZIP_STORED):
  Replaces any `LdcInsnNode(Integer v)` with `0 < v <= 0x00FFFFFF` that directly
  supplies the `color` argument to `GuiGraphicsExtractor.text(...)` or
  `GuiGraphicsExtractor.centeredText(...)` (with or without a trailing boolean
  `dropShadow` constant `iconst_0`/`iconst_1`) with `v | 0xFF000000`.
  Dynamic/animated alpha values are never touched.

Usage:
  python -B port/tools/patch_swarm_p3o_create_gui_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3o_create_gui_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR_RE = re.compile(r"^Create-Suite.*\.jar$", re.IGNORECASE)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.environ.get("ASM_DIR", ""),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCreateGuiTextAlpha {
    static final String GGE = "net/minecraft/client/gui/GuiGraphicsExtractor";

    static boolean isTargetCall(MethodInsnNode min) {
        if (!GGE.equals(min.owner)) return false;
        if (!"text".equals(min.name) && !"centeredText".equals(min.name)) return false;
        return min.desc.contains("III)") || min.desc.contains("IIIZ)");
    }

    static boolean isDropShadowConst(AbstractInsnNode insn) {
        int op = insn.getOpcode();
        return op == Opcodes.ICONST_0 || op == Opcodes.ICONST_1;
    }

    static AbstractInsnNode prevRealInsn(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static int patchClassBytes(byte[] raw, byte[][] outRef) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        int patches = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode min) || !isTargetCall(min)) continue;
                AbstractInsnNode colorInsn = prevRealInsn(min);
                if (min.desc.endsWith("Z)V")) {
                    if (colorInsn == null || !isDropShadowConst(colorInsn)) continue;
                    colorInsn = prevRealInsn(colorInsn);
                }
                if (colorInsn instanceof LdcInsnNode ldc && ldc.cst instanceof Integer v) {
                    int iv = v.intValue();
                    if (iv > 0 && iv <= 0x00FFFFFF) {
                        ldc.cst = Integer.valueOf(iv | 0xFF000000);
                        patches++;
                    }
                }
            }
        }
        if (patches == 0) {
            outRef[0] = raw;
            return 0;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("ASM verify failed in " + cn.name + "." + m.name + m.desc, e);
            }
        }
        outRef[0] = out;
        return patches;
    }

    public static void main(String[] args) throws Exception {
        Path listFile = Path.of(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        int totalClasses = 0;
        int totalPatches = 0;
        for (String rel : Files.readAllLines(listFile)) {
            if (rel.isEmpty()) continue;
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            byte[][] outRef = new byte[1][];
            int p = patchClassBytes(raw, outRef);
            if (p > 0) {
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, outRef[0]);
                totalClasses++;
                totalPatches += p;
            }
        }
        System.out.println("PATCHED_CLASSES=" + totalClasses + " PATCHED_SITES=" + totalPatches);
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars = sorted(str(p) for p in Path(d).rglob("*.jar"))
        if jars:
            return os.pathsep.join(jars)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars; pass --asm-dir")


def find_jdk_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME", "")
    candidates = []
    if java_home:
        candidates.append(Path(java_home) / "bin" / f"{name}.exe")
        candidates.append(Path(java_home) / "bin" / name)
    candidates.append(Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin") / f"{name}.exe")
    for c in candidates:
        if c.exists():
            return str(c)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not find JDK tool: {name}")


def discover_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            out.append(p)
        elif p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and TARGET_JAR_RE.match(child.name):
                    out.append(child)
    return out


def process_jar(jar: Path, apply: bool, asm_cp: str, javac: str, java: str) -> int:
    with tempfile.TemporaryDirectory(prefix="p3o_create_gui_") as td_str:
        td = Path(td_str)
        src = td / "PatchCreateGuiTextAlpha.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)

        in_dir = td / "in"
        out_dir = td / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        rel_list: list[str] = []

        with zipfile.ZipFile(jar, "r") as zf:
            for info in zf.infolist():
                if not info.filename.endswith(".class"):
                    continue
                if info.filename.startswith("META-INF/"):
                    continue
                raw = zf.read(info.filename)
                if b"GuiGraphicsExtractor" not in raw or b"text" not in raw:
                    continue
                dst = in_dir / info.filename
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw)
                rel_list.append(info.filename)

        list_file = td / "classes.txt"
        list_file.write_text("\n".join(rel_list), encoding="utf-8")

        cp = asm_cp + os.pathsep + str(td)
        res = subprocess.run(
            [java, "-cp", cp, "PatchCreateGuiTextAlpha", str(list_file), str(in_dir), str(out_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
        summary = res.stdout.strip()
        m = re.search(r"PATCHED_CLASSES=(\d+) PATCHED_SITES=(\d+)", summary)
        if not m:
            raise RuntimeError(f"Unexpected output: {summary} / {res.stderr}")
        n_cls, n_sites = int(m.group(1)), int(m.group(2))
        print(f"[p3o-create-gui] {jar.name}: classes={n_cls} sites={n_sites}")

        if n_sites == 0:
            return 0
        if not apply:
            return 1

        patched_map: dict[str, bytes] = {}
        for p in out_dir.rglob("*.class"):
            rel = p.relative_to(out_dir).as_posix()
            patched_map[rel] = p.read_bytes()

        tmp_jar = jar.with_suffix(".jar.tmp")
        try:
            with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    if SIG_RE.match(info.filename):
                        continue
                    data = patched_map.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    zi = zipfile.ZipInfo(info.filename, date_time=ENTRY_TIME)
                    zi.compress_type = (
                        zipfile.ZIP_STORED
                        if info.filename.endswith(".jar")
                        or info.compress_type == zipfile.ZIP_STORED
                        else zipfile.ZIP_DEFLATED
                    )
                    zi.external_attr = info.external_attr
                    if zi.compress_type == zipfile.ZIP_DEFLATED:
                        zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    else:
                        zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
            with zipfile.ZipFile(tmp_jar, "r") as zv:
                bad = zv.testzip()
                if bad is not None:
                    raise RuntimeError(f"ZIP integrity check failed on {bad}")
            os.replace(tmp_jar, jar)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    jars = discover_targets(args.targets)
    if not jars:
        print("[p3o-create-gui] ERROR: no matching Create-Suite JARs found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")

    rc = 0
    for jar in jars:
        r = process_jar(jar, apply=args.apply, asm_cp=asm_cp, javac=javac, java=java)
        if r == 1:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
