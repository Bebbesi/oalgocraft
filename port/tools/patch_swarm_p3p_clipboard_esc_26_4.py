#!/usr/bin/env python3
"""p3p fix for Create ClipboardScreen swallowing Esc key (MC 26.4).

Root cause (caught live on nerv by @tech-qa):
  `com/simibubi/create/content/equipment/clipboard/ClipboardScreen.keyPressed(III)Z`
  calls `CreateAbstractSimiScreen.keyPressed(III)Z` (which returns `false`), pops the
  result, and unconditionally returns `true` (`pop; iconst_1; ireturn`).
  `CreateAbstractSimiScreen.keyPressed(KeyEvent)` therefore never delegates to
  `super.keyPressed(KeyEvent)`, making it impossible to close the Clipboard with Esc.

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly preserving ZIP_STORED on all *.jar entries):
  Removes the `POP; ICONST_1` sequence immediately following
  `INVOKESPECIAL CreateAbstractSimiScreen.keyPressed(III)Z` before `IRETURN` in
  `ClipboardScreen.keyPressed(III)Z`, so the superclass return value propagates.

Usage:
  python -B port/tools/patch_swarm_p3p_clipboard_esc_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3p_clipboard_esc_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TARGET_CLASS = "com/simibubi/create/content/equipment/clipboard/ClipboardScreen.class"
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
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchClipboardEsc {
    static final String SUPER_CLS = "com/simibubi/create/foundation/gui/CreateAbstractSimiScreen";
    static final String KP_NAME = "keyPressed";
    static final String KP_DESC = "(III)Z";

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    public static void main(String[] args) throws Exception {
        Path inFile = Path.of(args[0]);
        Path outFile = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int patches = 0;
        for (MethodNode m : cn.methods) {
            if (!KP_NAME.equals(m.name) || !KP_DESC.equals(m.desc)) continue;
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode min)) continue;
                if (min.getOpcode() != Opcodes.INVOKESPECIAL) continue;
                if (!SUPER_CLS.equals(min.owner) || !KP_NAME.equals(min.name) || !KP_DESC.equals(min.desc)) continue;
                AbstractInsnNode n1 = nextReal(min);
                if (n1 == null || n1.getOpcode() != Opcodes.POP) continue;
                AbstractInsnNode n2 = nextReal(n1);
                if (n2 == null || n2.getOpcode() != Opcodes.ICONST_1) continue;
                AbstractInsnNode n3 = nextReal(n2);
                if (n3 == null || n3.getOpcode() != Opcodes.IRETURN) continue;
                m.instructions.remove(n1);
                m.instructions.remove(n2);
                patches++;
            }
        }
        if (patches == 0) {
            System.out.println("PATCHED=0");
            return;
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
        Files.write(outFile, out);
        System.out.println("PATCHED=" + patches);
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
                if child.is_file() and TARGET_JAR_RE.match(child.name):
                    out.append(child)
    return out


def process_jar(jar: Path, apply: bool, asm_cp: str, javac: str, java: str) -> int:
    with tempfile.TemporaryDirectory(prefix="p3p_clipboard_esc_") as td_str:
        td = Path(td_str)
        src = td / "PatchClipboardEsc.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)

        with zipfile.ZipFile(jar, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"[p3p-clipboard-esc] {jar.name}: target class not present, skipping")
                return 0
            raw = zf.read(TARGET_CLASS)

        in_file = td / "ClipboardScreen.class"
        out_file = td / "ClipboardScreen.patched.class"
        in_file.write_bytes(raw)

        cp = asm_cp + os.pathsep + str(td)
        res = subprocess.run(
            [java, "-cp", cp, "PatchClipboardEsc", str(in_file), str(out_file)],
            check=True,
            capture_output=True,
            text=True,
        )
        m = re.search(r"PATCHED=(\d+)", res.stdout.strip())
        if not m:
            raise RuntimeError(f"Unexpected output: {res.stdout} / {res.stderr}")
        n_patches = int(m.group(1))
        print(f"[p3p-clipboard-esc] {jar.name}: patches={n_patches}")

        if n_patches == 0:
            return 0
        if not apply:
            return 1

        patched = out_file.read_bytes()
        tmp_jar = jar.with_suffix(".jar.tmp")
        try:
            with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    if SIG_RE.match(info.filename):
                        continue
                    data = patched if info.filename == TARGET_CLASS else zin.read(info.filename)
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
        print("[p3p-clipboard-esc] ERROR: no matching Create-Suite JARs found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")

    rc = 0
    for jar in jars:
        if process_jar(jar, apply=args.apply, asm_cp=asm_cp, javac=javac, java=java) == 1:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
