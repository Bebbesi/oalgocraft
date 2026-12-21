#!/usr/bin/env python3
"""p3p fix for remaining hardcoded 24-bit RGB (alpha=0) text() colors across tech/GUI mods (MC 26.4).

Root cause (discovered during p3o Schematicannon audit):
  In MC 26.4, `GuiGraphicsExtractor.text(Font, FormattedCharSequence, int, int, int, boolean)`
  silently skips rendering whenever `ARGB.alpha(color) == 0`.
  After PR #162 fixed Create-Suite's 80 sites, static bytecode scanning identified 178
  additional hardcoded `0x00RRGGBB` literals across 34 JARs. This patcher targets the
  12 highest-impact tech/GUI JARs (125 sites) without touching Create-Suite, Mantle,
  LetsDo-Suite, ArsNouveau-Suite, or Ad Astra:
    - FluxNetworks-26.4-8.1.0-SNAPSHOT.jar (30)
    - nourished-0.2.7-beta.5.jar (24)
    - Quark-26.4-4.1-490.jar (18)
    - entity_texture_features-7.2.9-26.4-neoforge.jar (11)
    - Patchouli-26.4-94-NEOFORGE.jar (11)
    - Titanium-Suite-26.4.jar (10)
    - marieslib-0.1.2-beta.3.jar (8)
    - pneumaticcraft-repressurized-8.2.25+mc26.4.jar (5)
    - AE2-Suite-26.4.jar (3)
    - EnderIO-Suite-26.4.jar (2)
    - modular-routers-26.4.0.1.jar (2)
    - TinkersConstruct-26.4-3.12.1-port.11.jar (1)

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly preserving ZIP_STORED on all *.jar entries and dirs):
  Replaces any `LdcInsnNode(Integer v)` with `0 < v <= 0x00FFFFFF` that directly
  supplies the `color` argument to `GuiGraphicsExtractor.text(...)` or
  `GuiGraphicsExtractor.centeredText(...)` (`III)V` or `IIIZ)V` with constant
  `iconst_0`/`iconst_1` dropShadow) with `v | 0xFF000000`.

Usage:
  python -B port/tools/patch_swarm_p3p_gui_text_alpha_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3p_gui_text_alpha_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TARGET_JARS = {
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
    "nourished-0.2.7-beta.5.jar",
    "Quark-26.4-4.1-490.jar",
    "entity_texture_features-7.2.9-26.4-neoforge.jar",
    "Patchouli-26.4-94-NEOFORGE.jar",
    "Titanium-Suite-26.4.jar",
    "marieslib-0.1.2-beta.3.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
    "AE2-Suite-26.4.jar",
    "EnderIO-Suite-26.4.jar",
    "modular-routers-26.4.0.1.jar",
    "TinkersConstruct-26.4-3.12.1-port.11.jar",
}

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.environ.get("ASM_DIR", ""),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchGuiTextAlphaPack {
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
    raise RuntimeError("Could not locate OW2 ASM 9.x jars; pass --asm-dir or set ASM_DIR")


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
                if child.is_file() and child.name in TARGET_JARS:
                    out.append(child)
    return out


def compile_helper(td: Path, asm_cp: str, javac: str) -> Path:
    src = td / "PatchGuiTextAlphaPack.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
    return td


def process_jar(jar: Path, apply: bool, asm_cp: str, helper_dir: Path, java: str) -> tuple[int, int, int]:
    with tempfile.TemporaryDirectory(prefix="p3p_text_alpha_") as td_str:
        td = Path(td_str)
        in_dir = td / "in"
        out_dir = td / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        rel_list: list[str] = []

        with zipfile.ZipFile(jar, "r") as zf:
            for info in zf.infolist():
                if not info.filename.endswith(".class") or info.filename.startswith("META-INF/"):
                    continue
                raw = zf.read(info.filename)
                if b"GuiGraphicsExtractor" not in raw or b"text" not in raw:
                    continue
                dst = in_dir / info.filename
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw)
                rel_list.append(info.filename)

        if not rel_list:
            print(f"[p3p-text-alpha] {jar.name}: classes=0 sites=0")
            return 0, 0, 0

        list_file = td / "classes.txt"
        list_file.write_text("\n".join(rel_list), encoding="utf-8")

        cp = asm_cp + os.pathsep + str(helper_dir)
        res = subprocess.run(
            [java, "-cp", cp, "PatchGuiTextAlphaPack", str(list_file), str(in_dir), str(out_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
        m = re.search(r"PATCHED_CLASSES=(\d+) PATCHED_SITES=(\d+)", res.stdout.strip())
        if not m:
            raise RuntimeError(f"Unexpected output for {jar.name}: {res.stdout} / {res.stderr}")
        n_cls, n_sites = int(m.group(1)), int(m.group(2))
        print(f"[p3p-text-alpha] {jar.name}: classes={n_cls} sites={n_sites}")

        if n_sites == 0:
            return 0, 0, 0
        if not apply:
            return 1, n_cls, n_sites

        patched_map: dict[str, bytes] = {
            p.relative_to(out_dir).as_posix(): p.read_bytes()
            for p in out_dir.rglob("*.class")
        }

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
                        if info.is_dir()
                        or info.filename.endswith(".jar")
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
                    raise RuntimeError(f"ZIP integrity check failed on {jar.name}: {bad}")
            os.replace(tmp_jar, jar)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
        return 0, n_cls, n_sites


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
        print("[p3p-text-alpha] ERROR: no matching JARs found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")

    rc = 0
    total_cls = 0
    total_sites = 0
    with tempfile.TemporaryDirectory(prefix="p3p_text_alpha_helper_") as hdir_str:
        hdir = compile_helper(Path(hdir_str), asm_cp, javac)
        for jar in jars:
            r, nc, ns = process_jar(jar, apply=args.apply, asm_cp=asm_cp, helper_dir=hdir, java=java)
            total_cls += nc
            total_sites += ns
            if r == 1:
                rc = 1
    print(f"[p3p-text-alpha] TOTAL: jars={len(jars)} classes={total_cls} sites={total_sites}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
