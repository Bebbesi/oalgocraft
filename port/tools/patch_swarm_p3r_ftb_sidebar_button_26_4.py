#!/usr/bin/env python3
"""p3r fix for FTB Library SidebarGroupGuiButton treating left-click (1) as right-click (3) (MC 26.4).

Root cause (reproduced live on nerv by @tech-qa, #773):
  MC 26.4 switched to SDL3 mouse button constants:
    `InputConstants.MOUSE_BUTTON_LEFT   = 1` (was GLFW `0`)
    `InputConstants.MOUSE_BUTTON_MIDDLE = 2` (was GLFW `2`)
    `InputConstants.MOUSE_BUTTON_RIGHT  = 3` (was GLFW `1`)
  `dev/ftb/mods/ftblibrary/sidebar/SidebarGroupGuiButton` still compares
  `lastMouseClickButton` and `MouseButtonInfo.button()` against `iconst_1` (GLFW right-click),
  so **left-clicking Quests / any sidebar button toggles Edit Mode** instead of opening it!

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly preserving ZIP_STORED on all *.jar entries and dirs):
  Changes `ICONST_1 -> ICONST_3` at the 3 right-click checks in `SidebarGroupGuiButton`:
    - `isValidClickButton(MouseButtonInfo)Z`: `info.button() == 1` -> `== 3`
    - `onPress(InputWithModifiers)V`: `this.lastMouseClickButton == 1` -> `== 3`
    - `playDownSound(SoundManager)V` (any method checking `lastMouseClickButton == 1`): `== 3`

Usage:
  python -B port/tools/patch_swarm_p3r_ftb_sidebar_button_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3r_ftb_sidebar_button_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TARGET_CLASS = "dev/ftb/mods/ftblibrary/sidebar/SidebarGroupGuiButton.class"
TARGET_JAR_RE = re.compile(r"^FTB-Suite.*\.jar$", re.IGNORECASE)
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

public final class PatchFtbSidebarButton {
    static final String OWNER = "dev/ftb/mods/ftblibrary/sidebar/SidebarGroupGuiButton";
    static final String MBI = "net/minecraft/client/input/MouseButtonInfo";

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    public static void main(String[] args) throws Exception {
        Path inFile = Path.of(args[0]);
        Path outFile = Path.of(args[1]);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, ClassReader.EXPAND_FRAMES);

        int patches = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (insn.getOpcode() != Opcodes.ICONST_1) continue;
                AbstractInsnNode next = nextReal(insn);
                if (next == null || next.getOpcode() != Opcodes.IF_ICMPNE) continue;
                AbstractInsnNode prev = prevReal(insn);
                if (prev instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.GETFIELD
                        && OWNER.equals(fin.owner)
                        && "lastMouseClickButton".equals(fin.name)
                        && "I".equals(fin.desc)) {
                    m.instructions.set(insn, new InsnNode(Opcodes.ICONST_3));
                    patches++;
                } else if (prev instanceof MethodInsnNode min
                        && MBI.equals(min.owner)
                        && "button".equals(min.name)
                        && "()I".equals(min.desc)) {
                    m.instructions.set(insn, new InsnNode(Opcodes.ICONST_3));
                    patches++;
                }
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
    with tempfile.TemporaryDirectory(prefix="p3r_ftb_sidebar_") as td_str:
        td = Path(td_str)
        src = td / "PatchFtbSidebarButton.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)

        with zipfile.ZipFile(jar, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"[p3r-ftb-sidebar] {jar.name}: target class not present, skipping")
                return 0
            raw = zf.read(TARGET_CLASS)

        in_file = td / "SidebarGroupGuiButton.class"
        out_file = td / "SidebarGroupGuiButton.patched.class"
        in_file.write_bytes(raw)

        cp = asm_cp + os.pathsep + str(td)
        res = subprocess.run(
            [java, "-cp", cp, "PatchFtbSidebarButton", str(in_file), str(out_file)],
            check=True,
            capture_output=True,
            text=True,
        )
        m = re.search(r"PATCHED=(\d+)", res.stdout.strip())
        if not m:
            raise RuntimeError(f"Unexpected output: {res.stdout} / {res.stderr}")
        n_patches = int(m.group(1))
        print(f"[p3r-ftb-sidebar] {jar.name}: patches={n_patches}")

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
        print("[p3r-ftb-sidebar] ERROR: no matching FTB-Suite JARs found", file=sys.stderr)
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
