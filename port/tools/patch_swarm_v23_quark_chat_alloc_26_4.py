#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Quark ItemSharingModule$Client chat-render alloc storm (#2807).

Eliminates P0 Render-thread allocation storm measured in 60s active JFR (#2805):
- `org.violetmoon.quark.content.management.module.ItemSharingModule$Client.lambda$renderItemForMessage$0`
  called `String s = sb.toString(); if (s.endsWith("  ")) ...` on EVERY SINGLE CHARACTER of EVERY
  visible chat message EVERY SINGLE FRAME — allocating 36,618.1 MiB (~610 MiB/s) of `byte[]` in 60s
  and triggering multi-second G1Old Full GC freezes.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Rewrites `lambda$renderItemForMessage$0` to check the last two chars directly on the
  `StringBuilder` with ZERO per-character allocations:
      int len = sb.length();
      if (len >= 2 && sb.charAt(len - 1) == ' ' && sb.charAt(len - 2) == ' ') {
          if (style != null && style.getHoverEvent() instanceof HoverEvent.ShowItem) {
              render(mc, gfx, sb.substring(0, len - 2), codePoint == 32 ? 0.0f : (float)(-xOff), x, y, style, alpha);
          }
          return false;
      }
      sb.append((char) codePoint);
      return true;
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Quark-Suite-26.4.jar")
TARGET_CLASS = "org/violetmoon/quark/content/management/module/ItemSharingModule$Client.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchQuarkChatAlloc {
    private static final String OWNER = "org/violetmoon/quark/content/management/module/ItemSharingModule$Client";
    private static final String TARGET_NAME = "lambda$renderItemForMessage$0";
    private static final String TARGET_DESC =
        "(Ljava/lang/StringBuilder;Lnet/minecraft/client/Minecraft;Lnet/minecraft/client/gui/GuiGraphicsExtractor;"
        + "IFFIILnet/minecraft/network/chat/Style;I)Z";
    private static final String RENDER_DESC =
        "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/client/gui/GuiGraphicsExtractor;"
        + "Ljava/lang/String;FFFLnet/minecraft/network/chat/Style;I)V";
    private static final String SB = "java/lang/StringBuilder";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String GFX = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String STYLE = "net/minecraft/network/chat/Style";
    private static final String HOVER = "net/minecraft/network/chat/HoverEvent";
    private static final String SHOW_ITEM = "net/minecraft/network/chat/HoverEvent$ShowItem";

    private static boolean isPatched(MethodNode mn) {
        boolean hasCharAt = false;
        boolean hasToString = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && SB.equals(min.owner)) {
                if ("charAt".equals(min.name) && "(I)C".equals(min.desc)) hasCharAt = true;
                if ("toString".equals(min.name) && "()Ljava/lang/String;".equals(min.desc)) hasToString = true;
            }
        }
        return hasCharAt && !hasToString;
    }

    private static InsnList buildOptimizedBody() {
        InsnList insns = new InsnList();

        LabelNode lNegXOff = new LabelNode();
        LabelNode lCallRender = new LabelNode();
        LabelNode lReturnFalse = new LabelNode();
        LabelNode lAppend = new LabelNode();

        Object[] fullLocals = new Object[]{
            SB, MC, GFX,
            Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER,
            STYLE, Opcodes.INTEGER, Opcodes.INTEGER
        };

        // int len = sb.length();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "length", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // if (len < 2 || sb.charAt(len - 1) != ' ' || sb.charAt(len - 2) != ' ') goto lAppend;
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lAppend));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "charAt", "(I)C", false));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAppend));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "charAt", "(I)C", false));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAppend));

        // if (style == null || !(style.getHoverEvent() instanceof HoverEvent.ShowItem)) return false;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STYLE, "getHoverEvent", "()L" + HOVER + ";", false));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, SHOW_ITEM));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));

        // render(mc, gfx, sb.substring(0, len - 2), codePoint == 32 ? 0.0f : (float)(-xOff), x, y, style, alpha);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new InsnNode(Opcodes.ISUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "substring", "(II)Ljava/lang/String;", false));

        insns.add(new VarInsnNode(Opcodes.ILOAD, 9));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNegXOff));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lCallRender));

        insns.add(lNegXOff);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            fullLocals.length,
            fullLocals,
            3,
            new Object[]{MC, GFX, "java/lang/String"}
        ));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new InsnNode(Opcodes.INEG));
        insns.add(new InsnNode(Opcodes.I2F));

        insns.add(lCallRender);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            fullLocals.length,
            fullLocals,
            4,
            new Object[]{MC, GFX, "java/lang/String", Opcodes.FLOAT}
        ));
        insns.add(new VarInsnNode(Opcodes.FLOAD, 4));
        insns.add(new VarInsnNode(Opcodes.FLOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "render", RENDER_DESC, false));

        insns.add(lReturnFalse);
        insns.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals, 0, new Object[]{}));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        // sb.append((char) codePoint); return true;
        insns.add(lAppend);
        insns.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 9));
        insns.add(new InsnNode(Opcodes.I2C));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(C)Ljava/lang/StringBuilder;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IRETURN));

        return insns;
    }

    private static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        if ("verify".equals(mode)) {
            verifyClassBytes(raw);
            System.out.println("VERIFY_OK");
            System.exit(0);
        }

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("Target method not found: " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        boolean alreadyPatched = isPatched(target);
        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            } else {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
        }

        if ("apply".equals(mode)) {
            Path outPath = Paths.get(args[2]);
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }

            target.instructions = buildOptimizedBody();
            target.tryCatchBlocks = new ArrayList<>();
            target.localVariables = null;

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            verifyClassBytes(outBytes);
            Files.write(outPath, outBytes);
            System.out.println("PATCHED ItemSharingModule$Client.lambda$renderItemForMessage$0 (zero-alloc charAt)");
            System.exit(0);
        }

        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchQuarkChatAlloc.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                return 2, f"ERROR: missing {TARGET_CLASS}"
            cls_bytes = z.read(TARGET_CLASS)
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    if out_file.exists():
        out_file.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchQuarkChatAlloc", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
            msg = f"{msg}\nWROTE {TARGET_CLASS} -> {jar_path}"
    return 0, msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    work1 = td_path / "test1.jar"
    work2 = td_path / "test2.jar"
    bad_jar = td_path / "neg.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)
    with zipfile.ZipFile(bad_jar, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad_jar, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

    rc_a1, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(work1)

    rc_chk, msg_chk = run_mode(work1, "check", td_path, java, cp)
    assert rc_chk == 0 and "ALREADY_PATCHED" in msg_chk, f"IDEM check failed: {rc_chk} {msg_chk}"

    rc_a2, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(work1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(work2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(work2) == h1, "DET mismatch across independent applies"

    with zipfile.ZipFile(work1, "r") as zout:
        assert zout.testzip() is None, "JAR testzip failed"
        patched_cls = zout.read(TARGET_CLASS)

    v_file = td_path / "verify.class"
    v_file.write_bytes(patched_cls)
    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchQuarkChatAlloc", "verify", str(v_file)],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK ZIP=OK(testzip=None) VERIFY=OK sha256={h1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="quark_chat_alloc_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        mode = "apply" if args.apply else "check"
        rc, msg = run_mode(args.jar, mode, td_path, java, cp)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
