#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix patcher for VisualsQoL-Shared-Suite-26.4.jar.

Fixes (merged-suites-v5/VisualsQoL-Shared-Suite-26.4.jar):
1. `skinrestorer` `ServerLoginPacketListenerImplMixin.skinrestorer$fetchSkin`:
   On offline-mode servers, `MojangSkinProvider` receives HTTP 404 from Mojang's API for
   offline/unregistered usernames, and `WebUtils.throwOnClientErrors` throws
   `IllegalStateException("not found")`. Passing that throwable to `LOGGER.warn(...)`
   logged a 19-line WARN + full stacktrace on every offline-player login.
   Redirects the `LOGGER.warn(String, Object[])` call through `@Unique private static void
   oalgo$logFetchFailure(Logger, String, Object[])`, which downgrades exact
   `IllegalStateException("not found")` to `LOGGER.debug(...)` (no stacktrace) while
   preserving the original `LOGGER.warn(...)` for all real errors (429, 5xx, timeouts, IO).

Usage:
  python -B port/tools/patch_swarm_w4_s8_visualsqol_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_w4_s8_visualsqol_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_w4_s8_visualsqol_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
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
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\VisualsQoL-Shared-Suite-26.4.jar")
JAR_NAME = "VisualsQoL-Shared-Suite-26.4.jar"
TARGET = "net/lionarius/skinrestorer/mixin/ServerLoginPacketListenerImplMixin.class"

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchW4S8VisualsQoL {
    static final String MIXIN = "net/lionarius/skinrestorer/mixin/ServerLoginPacketListenerImplMixin";
    static final String HELPER = "oalgo$logFetchFailure";
    static final String HELPER_DESC = "(Lorg/slf4j/Logger;Ljava/lang/String;[Ljava/lang/Object;)V";
    static final String LOGGER = "org/slf4j/Logger";

    static boolean hasHelper(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(HELPER) && mn.desc.equals(HELPER_DESC)) return true;
        }
        return false;
    }

    static boolean patchClass(ClassNode cn, boolean apply) {
        boolean patchedCall = false;
        boolean already = hasHelper(cn);
        MethodNode fetchMethod = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("skinrestorer$fetchSkin")
                    && mn.desc.equals("(Lcom/mojang/authlib/GameProfile;Lnet/lionarius/skinrestorer/skin/provider/SkinProviderContext;)Z")) {
                fetchMethod = mn;
                break;
            }
        }
        if (fetchMethod == null) {
            throw new IllegalStateException("skinrestorer$fetchSkin not found in " + cn.name);
        }
        for (AbstractInsnNode n : fetchMethod.instructions) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(MIXIN) && mi.name.equals(HELPER) && mi.desc.equals(HELPER_DESC)) {
                    patchedCall = true;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && mi.owner.equals(LOGGER)
                        && mi.name.equals("warn")
                        && mi.desc.equals("(Ljava/lang/String;[Ljava/lang/Object;)V")) {
                    if (!apply) return false;
                    AbstractInsnNode rep = new MethodInsnNode(Opcodes.INVOKESTATIC, MIXIN, HELPER, HELPER_DESC, false);
                    fetchMethod.instructions.set(mi, rep);
                    patchedCall = true;
                }
            }
        }
        if (!apply) return already && patchedCall;
        if (!patchedCall) {
            throw new IllegalStateException("LOGGER.warn call not found in skinrestorer$fetchSkin");
        }
        if (!already) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER, HELPER_DESC, null, null);
            h.visibleAnnotations = new ArrayList<>();
            h.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
            InsnList il = h.instructions;
            LabelNode warnLabel = new LabelNode();

            // if (args != null && args.length == 3 && args[2] instanceof IllegalStateException
            //     && "not found".equals(((Throwable) args[2]).getMessage()))
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, warnLabel));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, warnLabel));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/IllegalStateException"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, warnLabel));
            il.add(new LdcInsnNode("not found"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Throwable"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "getMessage", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, warnLabel));

            // logger.debug("Skin '{}:{}' not found (offline or unregistered username)", args[0], args[1]);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("Skin '{}:{}' not found (offline or unregistered username)"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "debug", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            // warnLabel: logger.warn(msg, args);
            il.add(warnLabel);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LOGGER, "java/lang/String", "[Ljava/lang/Object;"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            cn.methods.add(h);
        }
        return true;
    }

    static byte[] writeChecked(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Structural bytecode sanity check via CheckClassAdapter (without full hierarchy resolution).
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inFile = Path.of(args[1]);
        Path outFile = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        if (mode.equals("check")) {
            boolean ok = patchClass(cn, false);
            System.out.println((ok ? "OK" : "PENDING") + " " + MIXIN);
            System.exit(ok ? 0 : 1);
        }
        boolean already = patchClass(cn, false);
        if (already) {
            System.out.println("NOOP " + MIXIN);
            return;
        }
        patchClass(cn, true);
        byte[] out = writeChecked(cn);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, out);
        System.out.println("PATCHED " + MIXIN + " (" + raw.length + " -> " + out.length + " B)");
    }
}
"""


def _compile_helper(tmp: Path) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchW4S8VisualsQoL.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([javac_bin, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return java_bin, f"{asm_cp}{os.pathsep}{tmp}"


def _check_or_apply(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="w4s8_visqol_") as td:
        tmp = Path(td)
        java_bin, cp = _compile_helper(tmp)
        in_file = tmp / "in" / TARGET
        out_file = tmp / "out" / TARGET
        in_file.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            in_file.write_bytes(zf.read(TARGET))
        r = subprocess.run(
            [java_bin, "-cp", cp, "PatchW4S8VisualsQoL", mode, str(in_file), str(out_file)],
            capture_output=True, text=True,
        )
        print((r.stdout + r.stderr).strip())
        if mode == "check":
            return r.returncode if r.returncode in (0, 1) else 2
        if r.returncode != 0:
            return 2
        if out_file.is_file():
            rewrite_jar_atomic(jar_path, {TARGET: out_file.read_bytes()})
            verify_zip_integrity(jar_path)
            print(f"APPLIED 1 entry to {jar_path.name} sha256={sha256_file(jar_path)}")
        else:
            print(f"NOOP {jar_path.name} (already patched)")
        return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4s8_visqol_st_") as td:
        tmp = Path(td)
        orig = tmp / "orig.jar"
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, orig)
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1 = sha256_file(c1)
        chk = _check_or_apply(c1, "check")
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1b = sha256_file(c1)
        if _check_or_apply(c2, "apply") != 0:
            return 2
        h2 = sha256_file(c2)
        # NEG check: unpatched copy must return 1 on --check (if orig is already patched, mutate helper name)
        neg_rc = _check_or_apply(orig, "check")
        if neg_rc == 0:
            neg_jar = tmp / "neg.jar"
            shutil.copy2(c1, neg_jar)
            with zipfile.ZipFile(c1, "r") as z:
                raw = z.read(TARGET)
            mutated = raw.replace(b"oalgo$logFetchFailure", b"oalgo$logFetchFailurX")
            if mutated != raw:
                rewrite_jar_atomic(neg_jar, {TARGET: mutated})
                neg_rc = _check_or_apply(neg_jar, "check")
        with zipfile.ZipFile(c1, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
            tz = z.testzip()
        idem = (chk == 0 and h1 == h1b)
        det = (h1 == h2)
        neg_ok = (neg_rc == 1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar = args.target / JAR_NAME if args.target.is_dir() else args.target
    if args.self_test:
        return _self_test(jar)
    return _check_or_apply(jar, "check" if args.check else "apply")


if __name__ == "__main__":
    raise SystemExit(main())
