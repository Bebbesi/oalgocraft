#!/usr/bin/env python3
"""
Patch JEI-Suite-26.4.jar (mezz/jei/library/gui/helpers/ScreenHelper.class)
so JEI's ScreenHelper.getGuiExclusionAreas(Screen) excludes the right-side
Save/Load/Copy/Paste/Render button panel of Building Gadgets 2's
TemplateManagerGUI (which extends 51px past leftPos + imageWidth).

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS with
explicit FrameNodes (never COMPUTE_FRAMES). Deterministic & idempotent.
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

TARGET_CLASS = "mezz/jei/library/gui/helpers/ScreenHelper.class"
HELPER_NAME = "oalgo$appendCompatExclusionAreas"
HELPER_DESC = (
    "(Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;"
    "Ljava/util/stream/Stream;)Ljava/util/stream/Stream;"
)

ASM_PATCHER_JAVA = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class JeiBg2ExclusionAsm {
    private static final String OWNER = "mezz/jei/library/gui/helpers/ScreenHelper";
    private static final String ACS = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    private static final String RECT2I = "net/minecraft/client/renderer/Rect2i";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String HELPER_NAME = "oalgo$appendCompatExclusionAreas";
    private static final String HELPER_DESC = "(L" + ACS + ";L" + STREAM + ";)L" + STREAM + ";";
    private static final String BG2_SCREEN = "com.direwolf20.buildinggadgets2.client.screen.TemplateManagerGUI";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        boolean alreadyPatched = false;
        for (MethodNode m : cn.methods) {
            if (HELPER_NAME.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                alreadyPatched = true;
                break;
            }
        }

        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (alreadyPatched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("getGuiExclusionAreas".equals(m.name)
                    && "(Lnet/minecraft/client/gui/screens/Screen;)Ljava/util/stream/Stream;".equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("getGuiExclusionAreas not found in " + OWNER);
        }

        int patchedCalls = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode mi) {
                if (STREAM.equals(mi.owner) && "concat".equals(mi.name)
                        && "(Ljava/util/stream/Stream;Ljava/util/stream/Stream;)Ljava/util/stream/Stream;".equals(mi.desc)) {
                    AbstractInsnNode next = mi.getNext();
                    while (next != null && (next.getType() == AbstractInsnNode.LINE || next.getType() == AbstractInsnNode.LABEL)) {
                        next = next.getNext();
                    }
                    if (next != null && next.getOpcode() == Opcodes.ARETURN) {
                        InsnList inject = new InsnList();
                        inject.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        inject.add(new InsnNode(Opcodes.SWAP));
                        inject.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                OWNER,
                                HELPER_NAME,
                                HELPER_DESC,
                                false
                        ));
                        target.instructions.insert(mi, inject);
                        patchedCalls++;
                        break;
                    }
                }
            }
        }
        if (patchedCalls != 1) {
            throw new IllegalStateException("Expected 1 Stream.concat+ARETURN site in getGuiExclusionAreas, found " + patchedCalls);
        }

        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null
        );
        LabelNode notBg2 = new LabelNode();
        InsnList hi = helper.instructions;

        hi.add(new LdcInsnNode(BG2_SCREEN));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, notBg2));

        // Stream.concat(base, Stream.of(new Rect2i(leftPos - 20 + imageWidth, topPos + 8, 72, imageHeight)))
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new TypeInsnNode(Opcodes.NEW, RECT2I));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACS, "getLeftPos", "()I", false));
        hi.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACS, "getImageWidth", "()I", false));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACS, "getTopPos", "()I", false));
        hi.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new IntInsnNode(Opcodes.BIPUSH, 72));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACS, "getImageHeight", "()I", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RECT2I, "<init>", "(IIII)V", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "of", "(Ljava/lang/Object;)Ljava/util/stream/Stream;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "concat", "(Ljava/util/stream/Stream;Ljava/util/stream/Stream;)Ljava/util/stream/Stream;", true));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(notBg2);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(helper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Path.of(args[2]), cw.toByteArray());
        System.out.println("PATCHED_OK");
    }
}
'''


def _find_jdk() -> tuple[str, str]:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) if os.environ.get("JAVA_HOME") else None,
        Path(r"C:\oalgocraft\_build\jdk25"),
    ]
    for base in candidates:
        if base and (base / "bin" / "javac.exe").exists():
            return str(base / "bin" / "javac.exe"), str(base / "bin" / "java.exe")
        if base and (base / "bin" / "javac").exists():
            return str(base / "bin" / "javac"), str(base / "bin" / "java")
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    raise RuntimeError("JDK not found (set JAVA_HOME or install JDK 25)")


def _find_asm_cp() -> str:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        return env_cp
    roots = [
        Path(r"C:\oalgocraft\_build\asm-libs"),
        Path(r"C:\oalgocraft\_build\asm"),
        Path(r"C:\oalgocraft\_tools\asm"),
    ]
    for root in roots:
        if root.exists():
            jars = sorted(str(p) for p in root.glob("asm*.jar"))
            if len(jars) >= 2:
                return os.pathsep.join(jars)
    gradle_cache = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_cache.exists():
        needed = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            matches = sorted((gradle_cache / art).rglob(f"{art}-9.*.jar"))
            if matches:
                needed.append(str(matches[-1]))
        if len(needed) >= 2:
            return os.pathsep.join(needed)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def _compile_helper(tmp: Path, javac: str, asm_cp: str) -> Path:
    src = tmp / "JeiBg2ExclusionAsm.java"
    src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")
    return tmp


def _rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.create_system = info.create_system
            if info.filename in replacements:
                zout.writestr(new_info, replacements[info.filename])
            else:
                zout.writestr(new_info, zin.read(info.filename))
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch JEI ScreenHelper for Building Gadgets 2 TemplateManagerGUI exclusion.")
    mode_grp = ap.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Check if JAR is already patched (0=patched, 1=unpatched, 2=invalid)")
    mode_grp.add_argument("--apply", action="store_true", help="Apply patch idempotently to JAR")
    ap.add_argument("jar", type=Path, help="Path to JEI-Suite-26.4.jar")
    args = ap.parse_args()

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        orig_bytes = zf.read(TARGET_CLASS)

    javac, java = _find_jdk()
    asm_cp = _find_asm_cp()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, javac, asm_cp)
        in_cls = tmp / "ScreenHelper.class"
        out_cls = tmp / "ScreenHelper.out.class"
        in_cls.write_bytes(orig_bytes)

        cp = f"{tmp}{os.pathsep}{asm_cp}"
        sub_mode = "check" if args.check else "apply"
        res = subprocess.run(
            [java, "-cp", cp, "JeiBg2ExclusionAsm", sub_mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(f"ERROR: ASM tool failed:\n{res.stderr}\n{res.stdout}", file=sys.stderr)
            return 2

        status = res.stdout.strip()
        if args.check:
            if status == "PATCHED":
                print(f"OK (already patched): {jar_path.name}")
                return 0
            print(f"UNPATCHED: {jar_path.name}")
            return 1

        if status == "ALREADY_PATCHED":
            print(f"NOOP (already patched): {jar_path.name}")
            return 0
        if status != "PATCHED_OK":
            print(f"ERROR: Unexpected ASM output: {status}", file=sys.stderr)
            return 2

        _rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        print(f"PATCHED: {jar_path.name} (1 class)")
        return 0


if __name__ == "__main__":
    sys.exit(main())
