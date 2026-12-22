#!/usr/bin/env python3
"""p3t fix: Hexerei client event-bus registration crashes on MC 26.4 / NeoForge 26.4.0.32.

Root cause (v3 client boot test 2026-12-22):
  1. net.joefoxe.hexerei.event.ClientEvents.registerListeners calls
     NeoForge.EVENT_BUS.register(new CrowPerchRenderer()), but both @SubscribeEvent handlers in
     CrowPerchRenderer are static; NeoForge 26.4 rejects instance registration when only static
     listeners are present (requires CrowPerchRenderer.class).
  2. net.joefoxe.hexerei.events.GlassesZoomKeyPressEvent.onRenderLast takes abstract
     RenderLevelStageEvent, which NeoForge 26.4 rejects on event-bus registration (concrete
     subclass RenderLevelStageEvent.AfterLevel is required).

Fix (idempotent, OW2 ASM 9.x):
  1. In ClientEvents.registerListeners, replace `new CrowPerchRenderer()` before IEventBus.register
     with `CrowPerchRenderer.class` (LDC Type).
  2. In GlassesZoomKeyPressEvent.onRenderLast, rewrite parameter descriptor & LVT from
     RenderLevelStageEvent to RenderLevelStageEvent$AfterLevel.

Usage:
  python -B patch_swarm_p3t_hexerei_client_events_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_hexerei_client_events_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchHexereiClientEvents"
MARKERS = {
    "net/joefoxe/hexerei/event/ClientEvents.class",
    "net/joefoxe/hexerei/events/GlassesZoomKeyPressEvent.class",
}
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchHexereiClientEvents {
    static final String CLIENT_EVENTS = "net/joefoxe/hexerei/event/ClientEvents";
    static final String CROW_PERCH = "net/joefoxe/hexerei/client/renderer/CrowPerchRenderer";
    static final String GLASSES_ZOOM = "net/joefoxe/hexerei/events/GlassesZoomKeyPressEvent";
    static final String RLS_OLD = "Lnet/neoforged/neoforge/client/event/RenderLevelStageEvent;";
    static final String RLS_NEW = "Lnet/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterLevel;";

    static boolean patchClientEvents(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("registerListeners")) continue;
            for (AbstractInsnNode insn : m.instructions.toArray()) {
                if (insn instanceof MethodInsnNode init
                        && init.getOpcode() == Opcodes.INVOKESPECIAL
                        && init.owner.equals(CROW_PERCH)
                        && init.name.equals("<init>")
                        && init.desc.equals("()V")) {
                    AbstractInsnNode dup = init.getPrevious();
                    AbstractInsnNode nw = dup != null ? dup.getPrevious() : null;
                    if (dup != null && dup.getOpcode() == Opcodes.DUP
                            && nw instanceof TypeInsnNode tn
                            && tn.getOpcode() == Opcodes.NEW
                            && tn.desc.equals(CROW_PERCH)) {
                        m.instructions.insertBefore(nw, new LdcInsnNode(Type.getObjectType(CROW_PERCH)));
                        m.instructions.remove(nw);
                        m.instructions.remove(dup);
                        m.instructions.remove(init);
                        return true;
                    }
                }
            }
            return false;
        }
        throw new IllegalStateException("registerListeners not found in " + c.name);
    }

    static boolean patchGlassesZoom(ClassNode c) {
        String oldDesc = "(" + RLS_OLD + ")V";
        String newDesc = "(" + RLS_NEW + ")V";
        for (MethodNode m : c.methods) {
            if (!m.name.equals("onRenderLast")) continue;
            if (m.desc.equals(newDesc)) return false;
            if (!m.desc.equals(oldDesc)) throw new IllegalStateException("unexpected onRenderLast desc: " + m.desc);
            m.desc = newDesc;
            m.signature = null;
            if (m.localVariables != null) {
                for (LocalVariableNode lv : m.localVariables) {
                    if (RLS_OLD.equals(lv.desc)) lv.desc = RLS_NEW;
                }
            }
            return true;
        }
        throw new IllegalStateException("onRenderLast not found in " + c.name);
    }

    static boolean patch(ClassNode c) {
        if (c.name.equals(CLIENT_EVENTS)) return patchClientEvents(c);
        if (c.name.equals(GLASSES_ZOOM)) return patchGlassesZoom(c);
        return false;
    }

    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : List.of(CLIENT_EVENTS, GLASSES_ZOOM)) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) continue;
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, 0);
                if (!patch(c)) continue;
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                c.accept(cw);
                new ClassReader(cw.toByteArray()).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                changed.put(en.getName(), cw.toByteArray());
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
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
                    jars[prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([java_tool("javac"), "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return not MARKERS.isdisjoint(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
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


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True, check=True)
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es))")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Hexerei jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_hex_") as td:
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
