#!/usr/bin/env python3
"""Fix Amendments SignEditScreen PiP vertical centering on MC 26.4 (Supplementaries-Suite-26.4.jar).

Root cause:
  In MC 26.4, AbstractSignEditScreen vertically centers both the sign background and the
  four editable SignLineEditBox rows relative to `height / 2` (extractBackground pushes
  `graphics.pose().translate(width / 2f, height / 2f)` before invoking
  `extractSignBackground(GuiGraphicsExtractor)`, and `repositionElements()` places text
  starting at `height / 2 - content.getHeight() / 2 - 26`).

  Amendments' `SignEditScreenMixin` cancels `SignEditScreen.extractSignBackground` and
  delegates to `SignRendererExtension.renderSignBlockModelInGui(...)`, which still uses
  MC 1.21.1's fixed `y0 = 56, y1 = 168` (`y = 90` anchor), and `GuiSignBlockRenderer`
  translates by `90 - state.y1()` (`-78.0f` when `y1 == 168`). At any non-1.21.1 window
  height the sign plaque floats far above the editable text lines.

Fix:
  1. `GuiSignBlockRenderer.renderToTexture(State, PoseStack, SubmitNodeCollector)`:
     Replace `BIPUSH 90; ALOAD 1; INVOKEVIRTUAL State.y1()I; ISUB; I2F` with `LDC -78.0f`
     so the internal plaque offset inside the PiP texture stays constant regardless of
     the dynamic screen-space `y1`.
  2. `SignRendererExtension.renderSignBlockModelInGui(GuiGraphicsExtractor, boolean, BlockState, int)`:
     Read `centerY = Math.round(graphics.pose().m21()) - 27` (where `graphics.pose().m21()`
     is `height / 2.0f` from `AbstractSignEditScreen.extractBackground`), then pass
     `y0 = centerY - 34` and `y1 = centerY + 78` to `GuiSignBlockRenderer$State`.

Verified with CheckClassAdapter, BasicVerifier, testzip() is None, IDEM=True, DET=True.

Usage:
  python -B patch_amendments_sign_gui_center_26_4.py --check <jar_or_mods_dir>...
  python -B patch_amendments_sign_gui_center_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_amendments_sign_gui_center_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "Supplementaries-Suite-26.4.jar"
GUI_RENDERER_ENTRY = "net/mehvahdjukaar/amendments/client/gui/GuiSignBlockRenderer.class"
SIGN_EXT_ENTRY = "net/mehvahdjukaar/amendments/client/renderers/SignRendererExtension.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAmendmentsSignGui {
    private static final String GUI_DESC =
        "(Lnet/mehvahdjukaar/amendments/client/gui/GuiSignBlockRenderer$State;"
        + "Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeCollector;)V";
    private static final String EXT_DESC =
        "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;"
        + "ZLnet/minecraft/world/level/block/state/BlockState;I)V";
    private static final String STATE_OWNER =
        "net/mehvahdjukaar/amendments/client/gui/GuiSignBlockRenderer$State";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path clsPath = Path.of(args[2]);
        byte[] orig = Files.readAllBytes(clsPath);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean already;
        boolean changed = false;
        if ("gui".equals(kind)) {
            MethodNode mn = findMethod(cn, "renderToTexture", GUI_DESC);
            already = isGuiPatched(mn);
            if ("apply".equals(mode) && !already) {
                patchGui(mn);
                changed = true;
            }
        } else if ("ext".equals(kind)) {
            MethodNode mn = findMethod(cn, "renderSignBlockModelInGui", EXT_DESC);
            already = isExtPatched(mn);
            if ("apply".equals(mode) && !already) {
                patchExt(mn);
                changed = true;
            }
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if ("check".equals(mode)) {
            if (already) {
                verify(orig);
                System.out.println("ALREADY_PATCHED");
                return;
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }

        if (!changed) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(clsPath, out);
        System.out.println("PATCHED");
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c.getOpcode() == -1)) c = c.getNext();
        return c;
    }

    private static boolean isGuiPatched(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Float f && f == -78.0f) {
                return true;
            }
        }
        return false;
    }

    private static void patchGui(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.BIPUSH && ((IntInsnNode) n).operand == 90) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null;
                if (n1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                        && n2 instanceof MethodInsnNode m && m.owner.equals(STATE_OWNER) && "y1".equals(m.name) && "()I".equals(m.desc)
                        && n3 != null && n3.getOpcode() == Opcodes.ISUB
                        && n4 != null && n4.getOpcode() == Opcodes.I2F) {
                    mn.instructions.insertBefore(n, new LdcInsnNode(Float.valueOf(-78.0f)));
                    mn.instructions.remove(n);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    return;
                }
            }
        }
        throw new IllegalStateException("Could not find BIPUSH 90 - state.y1() pattern in GuiSignBlockRenderer.renderToTexture");
    }

    private static boolean isExtPatched(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && "org/joml/Matrix3x2f".equals(m.owner)
                    && "m21".equals(m.name)
                    && "()F".equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void patchExt(MethodNode mn) {
        VarInsnNode istore4 = null;
        IntInsnNode y0Node = null;
        IntInsnNode y1Node = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (istore4 == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && v.var == 4) {
                istore4 = v;
            } else if (istore4 != null && y0Node == null && n.getOpcode() == Opcodes.BIPUSH && ((IntInsnNode) n).operand == 56) {
                y0Node = (IntInsnNode) n;
            } else if (y0Node != null && y1Node == null && n.getOpcode() == Opcodes.SIPUSH && ((IntInsnNode) n).operand == 168) {
                y1Node = (IntInsnNode) n;
            }
        }
        if (istore4 == null || y0Node == null || y1Node == null) {
            throw new IllegalStateException("Could not locate istore4 / y0=56 / y1=168 in SignRendererExtension.renderSignBlockModelInGui");
        }

        InsnList calc = new InsnList();
        calc.add(new VarInsnNode(Opcodes.ALOAD, 0));
        calc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/gui/GuiGraphicsExtractor", "pose", "()Lorg/joml/Matrix3x2fStack;", false));
        calc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "org/joml/Matrix3x2f", "m21", "()F", false));
        calc.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "java/lang/Math", "round", "(F)I", false));
        calc.add(new IntInsnNode(Opcodes.BIPUSH, 27));
        calc.add(new InsnNode(Opcodes.ISUB));
        calc.add(new VarInsnNode(Opcodes.ISTORE, 5));
        mn.instructions.insert(istore4, calc);

        InsnList y0Insns = new InsnList();
        y0Insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        y0Insns.add(new IntInsnNode(Opcodes.BIPUSH, 34));
        y0Insns.add(new InsnNode(Opcodes.ISUB));
        mn.instructions.insertBefore(y0Node, y0Insns);
        mn.instructions.remove(y0Node);

        InsnList y1Insns = new InsnList();
        y1Insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        y1Insns.add(new IntInsnNode(Opcodes.BIPUSH, 78));
        y1Insns.add(new InsnNode(Opcodes.IADD));
        mn.instructions.insertBefore(y1Node, y1Insns);
        mn.instructions.remove(y1Node);

        mn.maxLocals = Math.max(mn.maxLocals, 6);
        mn.maxStack = Math.max(mn.maxStack, 12);
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(cw, true), 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
        }
    }
}
"""


def strip_manifest_digests(data: bytes) -> bytes:
    out_lines: list[bytes] = []
    skip_section = False
    for line in data.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            skip_section = False
            out_lines.append(line)
            continue
        if stripped.startswith(b"Name:"):
            skip_section = True
            continue
        if skip_section:
            continue
        if any(stripped.lower().startswith(p) for p in (b"sha-256-digest:", b"sha1-digest:", b"md5-digest:")):
            continue
        out_lines.append(line)
    return b"".join(out_lines)


def resolve_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            found.append(p)
    return found


def compile_patcher(td: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = td / "PatchAmendmentsSignGui.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = td / "out"
    out.mkdir()
    r = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(out), str(src)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return out


def rewrite_jar(jar: Path, new_gui: bytes | None, new_ext: bytes | None) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".sign_gui_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename == GUI_RENDERER_ENTRY and new_gui is not None:
                    data = new_gui
                elif info.filename == SIGN_EXT_ENTRY and new_ext is not None:
                    data = new_ext
                elif info.filename.upper() == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
        atomic_replace(tmp_path, jar)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def process_jar(jar: Path, apply: bool, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    _, java = find_java_tools()
    with zipfile.ZipFile(jar, "r") as zf:
        raw_gui = zf.read(GUI_RENDERER_ENTRY)
        raw_ext = zf.read(SIGN_EXT_ENTRY)

    with tempfile.TemporaryDirectory(prefix="sign_gui_") as td_str:
        td = Path(td_str)
        patcher_out = compile_patcher(td, asm_cp)
        mode = "apply" if apply else "check"
        results: dict[str, tuple[bool, bytes]] = {}
        for kind, raw in (("gui", raw_gui), ("ext", raw_ext)):
            cls_file = td / f"{kind}.class"
            cls_file.write_bytes(raw)
            r = subprocess.run(
                [java, "-cp", f"{patcher_out}{os.pathsep}{asm_cp}", "PatchAmendmentsSignGui", mode, kind, str(cls_file)],
                capture_output=True, text=True,
            )
            status = (r.stdout or "").strip()
            if r.returncode not in (0, 1):
                raise RuntimeError(f"PatchAmendmentsSignGui({kind}) failed ({r.returncode}): {status}\n{r.stderr}")
            changed = status in ("UNPATCHED", "PATCHED")
            results[kind] = (changed, cls_file.read_bytes())

        gui_changed, new_gui = results["gui"]
        ext_changed, new_ext = results["ext"]
        if not apply:
            if gui_changed or ext_changed:
                print(f"PENDING {jar.name}: gui_pending={gui_changed} ext_pending={ext_changed}")
                return 1
            print(f"OK {jar.name}: ALREADY_PATCHED")
            return 0
        if not gui_changed and not ext_changed:
            print(f"OK {jar.name}: ALREADY_PATCHED")
            return 0
        pre = sha256_file(jar)
        rewrite_jar(
            jar,
            new_gui if gui_changed else None,
            new_ext if ext_changed else None,
        )
        post = sha256_file(jar)
        verify_zip_integrity(jar)
        print(f"PATCHED {jar.name}: gui={gui_changed} ext={ext_changed} pre={pre} post={post}")
        return 0


def self_test(jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_sign_gui_") as td:
        c1 = Path(td) / "run1.jar"
        c2 = Path(td) / "run2.jar"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert process_jar(c1, True, asm_dir) == 0
        h1 = sha256_file(c1)
        assert process_jar(c1, False, asm_dir) == 0
        assert process_jar(c1, True, asm_dir) == 0
        assert sha256_file(c1) == h1, "Not idempotent!"
        assert process_jar(c2, True, asm_dir) == 0
        assert sha256_file(c2) == h1, "Not deterministic!"
        print(f"SELF_TEST PASS: IDEM=True DET=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.paths)
    if not jars:
        print(f"No {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jars[0], args.asm_dir)
    rc = 0
    for jar in jars:
        if process_jar(jar, args.apply, args.asm_dir) != 0:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
