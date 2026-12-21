#!/usr/bin/env python3
"""p3q fix for Create legacy GLFW Esc (256->41) & filter screen getTitleColor() alpha=0 (MC 26.4).

Root causes (caught live on nerv, #697 and #707):
  1. MC 26.4 switched to SDL3 scancodes: `InputConstants.KEY_ESCAPE = 41` (not GLFW `256`).
     `KeyEvent.key()` and `KeyEvent.input()` both return `this.key` (41 for Escape).
     Three Create screens still compare `iload_1` against `sipush 256` inside `keyPressed(III)Z`:
       - `ClipboardScreen.keyPressed(III)Z` (swallows Esc whenever `editingIndex != -1`!)
       - `ElevatorContactScreen.keyPressed(III)Z`
       - `StockKeeperRequestScreen.keyPressed(III)Z`
     (Also updates `ClipboardScreen` legacy `PageUp` `266 -> 75` and `PageDown` `267 -> 78`.)
  2. MC 26.4 `GuiGraphicsExtractor.text(...)` skips drawing whenever `ARGB.alpha(color) == 0`.
     `AbstractFilterScreen.getTitleColor()` (`0x00592424`), `AttributeFilterScreen.getTitleColor()`
     (`0x00303030`), and `PackageFilterScreen.getTitleColor()` (`0x003D3C48`) return hardcoded
     24-bit RGB without alpha, leaving the top filter title bar blank.

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly preserving ZIP_STORED on all *.jar entries and dirs):
  - Replaces `SIPUSH 256` -> `BIPUSH 41` (and `ClipboardScreen` `266 -> 75`, `267 -> 78`)
    immediately following `ILOAD 1` inside `keyPressed(III)Z` of the 3 affected screens.
  - ORs `0xFF000000` into hardcoded `LdcInsnNode(Integer v)` (`0 < v <= 0x00FFFFFF`)
    returned by `getTitleColor()I` in the 3 filter screen classes.

Usage:
  python -B port/tools/patch_swarm_p3q_create_esc_and_filter_title_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3q_create_esc_and_filter_title_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

KEY_CLASSES = {
    "com/simibubi/create/content/equipment/clipboard/ClipboardScreen.class",
    "com/simibubi/create/content/contraptions/elevator/ElevatorContactScreen.class",
    "com/simibubi/create/content/logistics/stockTicker/StockKeeperRequestScreen.class",
}
TITLE_CLASSES = {
    "com/simibubi/create/content/logistics/filter/AbstractFilterScreen.class",
    "com/simibubi/create/content/logistics/filter/FilterScreen.class",
    "com/simibubi/create/content/logistics/filter/AttributeFilterScreen.class",
    "com/simibubi/create/content/logistics/filter/PackageFilterScreen.class",
}
ALL_TARGET_CLASSES = KEY_CLASSES | TITLE_CLASSES

DEFAULT_ASM_DIRS = [
    os.environ.get("ASM_DIR", ""),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCreateEscAndTitle {
    static final String CLIPBOARD = "com/simibubi/create/content/equipment/clipboard/ClipboardScreen";
    static final Set<String> KEY_CLASSES = Set.of(
        CLIPBOARD,
        "com/simibubi/create/content/contraptions/elevator/ElevatorContactScreen",
        "com/simibubi/create/content/logistics/stockTicker/StockKeeperRequestScreen"
    );
    static final Set<String> TITLE_CLASSES = Set.of(
        "com/simibubi/create/content/logistics/filter/AbstractFilterScreen",
        "com/simibubi/create/content/logistics/filter/FilterScreen",
        "com/simibubi/create/content/logistics/filter/AttributeFilterScreen",
        "com/simibubi/create/content/logistics/filter/PackageFilterScreen"
    );
    static final Map<Integer, Integer> GLFW_TO_SDL = Map.of(
        257, 40,  // RETURN
        259, 42,  // BACKSPACE
        261, 76,  // DELETE
        262, 79,  // RIGHT
        263, 80,  // LEFT
        264, 81,  // DOWN
        265, 82,  // UP
        268, 74,  // HOME
        269, 77,  // END
        335, 88   // NUMPADENTER
    );

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static int patchClass(byte[] raw, byte[][] outRef) throws Exception {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        int patches = 0;

        if (KEY_CLASSES.contains(cn.name)) {
            for (MethodNode m : cn.methods) {
                if ("keyPressed".equals(m.name) && "(III)Z".equals(m.desc)) {
                    for (AbstractInsnNode insn : m.instructions.toArray()) {
                        if (!(insn instanceof IntInsnNode ii) || ii.getOpcode() != Opcodes.SIPUSH) continue;
                        AbstractInsnNode prev = prevReal(ii);
                        if (!(prev instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ILOAD || vi.var != 1) continue;
                        int newKey = -1;
                        if (ii.operand == 256) newKey = 41;
                        else if (CLIPBOARD.equals(cn.name) && ii.operand == 266) newKey = 75;
                        else if (CLIPBOARD.equals(cn.name) && ii.operand == 267) newKey = 78;
                        if (newKey != -1) {
                            m.instructions.set(ii, new IntInsnNode(Opcodes.BIPUSH, newKey));
                            patches++;
                        }
                    }
                } else if (CLIPBOARD.equals(cn.name) && "keyPressedWhileEditing".equals(m.name) && "(III)Z".equals(m.desc)) {
                    for (AbstractInsnNode insn : m.instructions.toArray()) {
                        if (!(insn instanceof LookupSwitchInsnNode lsi)) continue;
                        boolean changed = false;
                        List<int[]> pairs = new ArrayList<>();
                        for (int i = 0; i < lsi.keys.size(); i++) {
                            int oldKey = lsi.keys.get(i);
                            Integer mapped = GLFW_TO_SDL.get(oldKey);
                            if (mapped != null) {
                                pairs.add(new int[] { mapped, i });
                                changed = true;
                            } else {
                                pairs.add(new int[] { oldKey, i });
                            }
                        }
                        if (changed) {
                            pairs.sort(Comparator.comparingInt(a -> a[0]));
                            List<Integer> newKeys = new ArrayList<>(pairs.size());
                            List<LabelNode> newLabels = new ArrayList<>(pairs.size());
                            for (int[] pair : pairs) {
                                newKeys.add(pair[0]);
                                newLabels.add(lsi.labels.get(pair[1]));
                            }
                            lsi.keys = newKeys;
                            lsi.labels = newLabels;
                            patches++;
                        }
                    }
                }
            }
        }

        if (TITLE_CLASSES.contains(cn.name)) {
            for (MethodNode m : cn.methods) {
                if (!"getTitleColor".equals(m.name) || !"()I".equals(m.desc)) continue;
                for (AbstractInsnNode insn : m.instructions.toArray()) {
                    if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Integer v) {
                        int iv = v.intValue();
                        if (iv > 0 && iv <= 0x00FFFFFF) {
                            ldc.cst = Integer.valueOf(iv | 0xFF000000);
                            patches++;
                        }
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
        int clsCount = 0;
        int siteCount = 0;
        for (String rel : Files.readAllLines(listFile)) {
            if (rel.isEmpty()) continue;
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            byte[][] outRef = new byte[1][];
            int p = patchClass(raw, outRef);
            if (p > 0) {
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, outRef[0]);
                clsCount++;
                siteCount += p;
            }
        }
        System.out.println("PATCHED_CLASSES=" + clsCount + " PATCHED_SITES=" + siteCount);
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
    with tempfile.TemporaryDirectory(prefix="p3q_create_esc_") as td_str:
        td = Path(td_str)
        src = td / "PatchCreateEscAndTitle.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)

        in_dir = td / "in"
        out_dir = td / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        rel_list: list[str] = []

        with zipfile.ZipFile(jar, "r") as zf:
            names = set(zf.namelist())
            for cls in sorted(ALL_TARGET_CLASSES):
                if cls not in names:
                    continue
                dst = in_dir / cls
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(cls))
                rel_list.append(cls)

        if not rel_list:
            print(f"[p3q-create-esc] {jar.name}: classes=0 sites=0")
            return 0

        list_file = td / "classes.txt"
        list_file.write_text("\n".join(rel_list), encoding="utf-8")
        cp = asm_cp + os.pathsep + str(td)
        res = subprocess.run(
            [java, "-cp", cp, "PatchCreateEscAndTitle", str(list_file), str(in_dir), str(out_dir)],
            check=True,
            capture_output=True,
            text=True,
        )
        m = re.search(r"PATCHED_CLASSES=(\d+) PATCHED_SITES=(\d+)", res.stdout.strip())
        if not m:
            raise RuntimeError(f"Unexpected output: {res.stdout} / {res.stderr}")
        n_cls, n_sites = int(m.group(1)), int(m.group(2))
        print(f"[p3q-create-esc] {jar.name}: classes={n_cls} sites={n_sites}")

        if n_sites == 0:
            return 0
        if not apply:
            return 1

        patched_map = {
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
        print("[p3q-create-esc] ERROR: no matching Create-Suite JARs found", file=sys.stderr)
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
