#!/usr/bin/env python3
"""p3h: Strip direct Vulkan-unsafe GL11/GL33C calls from FancyMenu (MC 26.4).

Root cause (static_mod_sweep #55):
  ``fancymenu_neoforge_3.11.3_MC_26.4.jar`` ships 7 direct ``org/lwjgl/opengl/GL11`` & ``GL33C``
  calls across 2 classes (``NativeVideoMenuBackground`` and ``RenderingUtils``). Every single one
  already sits in a dead OpenGL-only branch guarded by ``if (RenderingUtils.isVulkanActive()) return;``
  — yet their constant-pool / bytecode references trip the Vulkan ``0/0/0/0/0 GL11=0`` gate and
  would crash under RenderPearl if ever reached without an OpenGL context.

Fix (ASM bytecode rewrite, preserves exact Vulkan-path semantics):
  1. ``NativeVideoMenuBackground.saveCurrentFrameThumbnailOnRenderThread_FancyMenu(String, Identifier, int, int)``
     -> early ``return`` (matching the existing ``isVulkanActive()`` branch; also drops the dead
     ``com/mojang/renderpearl/backend/opengl/FrameBufferAttachment`` reference).
  2. ``RenderingUtils.restoreRawRenderStateDefaults()``
     -> ``RenderSystem.assertOnRenderThread(); return;`` (drops dead ``GL33C.glColorMaski/glDepthMask/glEnable``).
  3. ``RenderingUtils.blendFuncSeparate(SourceFactor, DestFactor, SourceFactor, DestFactor)``
     -> ``RenderSystem.assertOnRenderThread(); Objects.requireNonNull(arg0..3); return;``
     (drops dead ``GL33C.glBlendFuncSeparate``).

Result: ``0/0/0/0/0 GL11=0`` on ``fancymenu_neoforge_3.11.3_MC_26.4.jar``.

Usage:
  python -B patch_swarm_p3h_fancymenu_vulkan_gl_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3h_fancymenu_vulkan_gl_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
TARGET_JAR = "fancymenu_neoforge_3.11.3_MC_26.4.jar"
VIDEO_CLS = "de/keksuccino/fancymenu/customization/background/backgrounds/video/nativevideo/NativeVideoMenuBackground.class"
UTILS_CLS = "de/keksuccino/fancymenu/util/rendering/RenderingUtils.class"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchFancyMenuVulkan implements Opcodes {
    static final String RENDER_SYSTEM = "com/mojang/blaze3d/systems/RenderSystem";
    static final String SRC_FACTOR = "Lde/keksuccino/fancymenu/util/rendering/RenderingUtils$SourceFactor;";
    static final String DST_FACTOR = "Lde/keksuccino/fancymenu/util/rendering/RenderingUtils$DestFactor;";

    public static void main(String[] args) throws Exception {
        Path videoPath = Path.of(args[0]);
        Path utilsPath = Path.of(args[1]);
        byte[] origVideo = Files.readAllBytes(videoPath);
        byte[] origUtils = Files.readAllBytes(utilsPath);

        byte[] newVideo = patchVideo(origVideo);
        byte[] newUtils = patchUtils(origUtils);

        boolean vChanged = !Arrays.equals(origVideo, newVideo);
        boolean uChanged = !Arrays.equals(origUtils, newUtils);
        if (vChanged) Files.write(videoPath, newVideo);
        if (uChanged) Files.write(utilsPath, newUtils);
        System.out.println((vChanged ? "1" : "0") + (uChanged ? "1" : "0"));
    }

    static boolean usesOpenGL(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.startsWith("org/lwjgl/opengl/")) {
                return true;
            }
            if (insn instanceof TypeInsnNode tin && tin.desc.startsWith("com/mojang/renderpearl/backend/opengl/")) {
                return true;
            }
        }
        return false;
    }

    static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    static byte[] patchVideo(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("saveCurrentFrameThumbnailOnRenderThread_FancyMenu".equals(mn.name)
                    && "(Ljava/lang/String;Lnet/minecraft/resources/Identifier;II)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("saveCurrentFrameThumbnailOnRenderThread_FancyMenu not found");
        }
        if (!usesOpenGL(target)) {
            return raw;
        }
        clearBody(target);
        target.instructions.add(new InsnNode(RETURN));
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] patchUtils(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode restore = null;
        MethodNode blend = null;
        for (MethodNode mn : cn.methods) {
            if ("restoreRawRenderStateDefaults".equals(mn.name) && "()V".equals(mn.desc)) {
                restore = mn;
            } else if ("blendFuncSeparate".equals(mn.name)
                    && ("(" + SRC_FACTOR + DST_FACTOR + SRC_FACTOR + DST_FACTOR + ")V").equals(mn.desc)) {
                blend = mn;
            }
        }
        if (restore == null || blend == null) {
            throw new IllegalStateException("RenderingUtils target methods not found");
        }
        if ((restore.access & ACC_STATIC) == 0 || (blend.access & ACC_STATIC) == 0) {
            throw new IllegalStateException("RenderingUtils target methods must be static");
        }
        boolean changed = false;
        if (usesOpenGL(restore)) {
            clearBody(restore);
            restore.instructions.add(new MethodInsnNode(INVOKESTATIC, RENDER_SYSTEM, "assertOnRenderThread", "()V", false));
            restore.instructions.add(new InsnNode(RETURN));
            changed = true;
        }
        if (usesOpenGL(blend)) {
            clearBody(blend);
            blend.instructions.add(new MethodInsnNode(INVOKESTATIC, RENDER_SYSTEM, "assertOnRenderThread", "()V", false));
            for (int i = 0; i < 4; i++) {
                blend.instructions.add(new VarInsnNode(ALOAD, i));
                blend.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "requireNonNull",
                        "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                blend.instructions.add(new InsnNode(POP));
            }
            blend.instructions.add(new InsnNode(RETURN));
            changed = true;
        }
        if (!changed) {
            return raw;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        if any("asm-" in os.path.basename(j) and "tree" not in os.path.basename(j) for j in jars) and any(
            "asm-tree-" in os.path.basename(j) for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm + asm-tree) not found; pass --asm-dir (searched {dirs})")


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    unfolded = re.sub(r"\n ", "", text).strip("\n")
    sections = [s for s in re.split(r"\n{2,}", unfolded) if s.strip()]
    out_sections: list[str] = []
    for idx, sec in enumerate(sections):
        lines = [l for l in sec.split("\n") if l]
        if idx == 0:
            kept = [l for l in lines if "-Digest" not in l.split(":", 1)[0]]
            out_sections.append("\r\n".join(kept))
        elif not any("-Digest" in l.split(":", 1)[0] for l in lines):
            out_sections.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3h_fm_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if had_sig and info.filename == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            with zipfile.ZipFile(p) as z:
                ns = set(z.namelist())
            if VIDEO_CLS in ns and UTILS_CLS in ns:
                out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
            else:
                for j in sorted(p.glob("*fancymenu*.jar")):
                    with zipfile.ZipFile(j) as z:
                        ns = set(z.namelist())
                    if VIDEO_CLS in ns and UTILS_CLS in ns:
                        out.append(j)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or FancyMenu jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No FancyMenu jar found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3h_fm_") as td:
            tmp = Path(td)
            src = tmp / "PatchFancyMenuVulkan.java"
            src.write_text(ASM_HELPER, encoding="utf-8")
            subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
            cp = f"{tmp}{os.pathsep}{asm_cp}"

            for jar in jars:
                with zipfile.ZipFile(jar) as z:
                    v_file = tmp / "video.class"
                    u_file = tmp / "utils.class"
                    v_file.write_bytes(z.read(VIDEO_CLS))
                    u_file.write_bytes(z.read(UTILS_CLS))
                res = subprocess.run(["java", "-cp", cp, "PatchFancyMenuVulkan", str(v_file), str(u_file)],
                                     capture_output=True, text=True, check=True)
                flags = res.stdout.strip()
                changes: dict[str, bytes] = {}
                if flags[0] == "1":
                    changes[VIDEO_CLS] = v_file.read_bytes()
                if flags[1] == "1":
                    changes[UTILS_CLS] = u_file.read_bytes()

                if not changes:
                    print(f"ALREADY_PATCHED: {jar}")
                elif args.check:
                    print(f"UNPATCHED: {jar} ({len(changes)} class(es) pending)")
                    rc = max(rc, 1)
                else:
                    write_jar(jar, changes)
                    print(f"PATCHED: {jar} ({len(changes)} class(es))")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
