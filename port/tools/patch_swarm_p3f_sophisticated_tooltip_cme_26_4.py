#!/usr/bin/env python3
"""p3f fix for Sophisticated-Suite-26.4.jar (sophisticatedcore ClientEventHandler.onItemTooltip CME).

Root cause (client latest.log 2026-12-20 15:35:48, 2x "Exception caught during firing event", listener 17):
  Opening the Creative inventory makes `SessionSearchTrees.updateCreativeTooltips` build every
  item tooltip on a ForkJoinPool `Worker-Main-*` thread, firing `ItemTooltipEvent` off-thread.
  `net.p3pp3rf1y.sophisticatedcore.client.ClientEventHandler.onItemTooltip(ItemTooltipEvent)` then
  calls `AbstractContainerScreen.getRawHoveredSlot()` -> `getHoveredSlot()`, iterating the creative
  menu's `slots` ArrayList while the Render thread rebuilds it -> ConcurrentModificationException.
  Same bug class as PR #86 (Iceberg Highlighter.onItemTooltip).

Sweep: every ItemTooltipEvent listener / framework tooltip callback / appendHoverText across all
323 jars (+jarjar) was call-graph scanned (depth 6) for getHoveredSlot/getRawHoveredSlot/hoveredSlot/
menu.slots/getItems. Hits: Highlighter (already PR #86), this method, and two appendHoverText paths
gated on their own fixed-slot screens (Modular Routers ModularRouterScreen, PneumaticCraft
SecurityStationHackingScreen) that cannot CME against the creative menu -> left untouched.

Fix (idempotent, 1 class, OW2 ASM 9.x), same shape as PR #86:
  Rename the original method untouched to `oalgo$onItemTooltipImpl` (private static synthetic,
  original frames preserved) and add a wrapper with the original name/descriptor/access:
      if (!Minecraft.getInstance().isSameThread()) return;  oalgo$onItemTooltipImpl(event);
  The listener's REF_invokeStatic method handle resolves by name+descriptor to the wrapper.

Usage:
  python -B patch_swarm_p3f_sophisticated_tooltip_cme_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3f_sophisticated_tooltip_cme_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "Sophisticated-Suite-26.4.jar"
TARGET_CLASS = "net/p3pp3rf1y/sophisticatedcore/client/ClientEventHandler.class"
HELPER = "PatchSophTooltipCme"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSophTooltipCme {
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String EVENT = "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent";
    static final String METHOD_NAME = "onItemTooltip";
    static final String METHOD_DESC = "(L" + EVENT + ";)V";
    static final String IMPL_NAME = "oalgo$onItemTooltipImpl";

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (IMPL_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) { System.out.println("0"); return; }
            if (METHOD_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) target = m;
        }
        if (target == null) throw new IllegalStateException("Missing method " + cn.name + "." + METHOD_NAME + METHOD_DESC);
        if ((target.access & Opcodes.ACC_STATIC) == 0) throw new IllegalStateException("Expected static " + METHOD_NAME);

        int wrapperAccess = target.access & ~Opcodes.ACC_SYNTHETIC;
        target.name = IMPL_NAME;
        target.access = (target.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode w = new MethodNode(wrapperAccess, METHOD_NAME, METHOD_DESC, null, null);
        LabelNode cont = new LabelNode();
        InsnList il = w.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, cont));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(cont);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {EVENT}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IMPL_NAME, METHOD_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println("1");
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    key = prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
    needed = ("core", "tree", "util", "analysis")
    missing = [k for k in needed if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in needed)


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == TARGET_JAR:
            out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, target: str, new_bytes: bytes) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes if info.filename == target else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))
        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar_path: Path, cp: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            raise RuntimeError(f"{TARGET_CLASS} not found in {jar_path}")
        raw = z.read(TARGET_CLASS)
    cls_file = tmp / "ClientEventHandler.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(["java", "-cp", cp, HELPER, str(cls_file)], capture_output=True, text=True, check=True)
    changed = int(res.stdout.strip())
    if changed == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path}")
        return 1
    new_bytes = cls_file.read_bytes()
    rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
    print(f"PATCHED: {jar_path} (ClientEventHandler.class, {len(raw)} -> {len(new_bytes)} B)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_cme_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
