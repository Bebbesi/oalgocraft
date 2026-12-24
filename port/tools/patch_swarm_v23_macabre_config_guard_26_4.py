#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for MacabreFixConfig unloaded-config guard (#3038/#3039).

Fixes live client crash when hovering an item tooltip (e.g. via Quark ImprovedTooltipsModule ->
IItemStackExtension.getAttributeModifiers -> MacabreGearRebalance.onItemAttributes ->
MacabreFixConfig.gearRebalance:125) before NeoForge ModConfigSpec is loaded:
  java.lang.IllegalStateException: Cannot get config value before config is loaded.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Guards all 26 static ModConfigSpec$*Value.get() getters in
  `com/curseforge/macabrefix/MacabreFixConfig` so when `SPEC == null || !SPEC.isLoaded()`,
  they cleanly return the config value's default (`getDefault()`) instead of throwing
  `IllegalStateException`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\macabre-26.4.jar")
TARGET_CLASS = "com/curseforge/macabrefix/MacabreFixConfig.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchMacabreConfigGuard {
    private static final String OWNER = "com/curseforge/macabrefix/MacabreFixConfig";
    private static final String SPEC_OWNER = "net/neoforged/neoforge/common/ModConfigSpec";
    private static final String SPEC_DESC = "Lnet/neoforged/neoforge/common/ModConfigSpec;";
    private static final String VALUE_PREFIX = "net/neoforged/neoforge/common/ModConfigSpec$";
    private static final int EXPECTED_GETTERS = 26;

    private static boolean isCandidateGetter(MethodNode mn) {
        if ((mn.access & Opcodes.ACC_STATIC) == 0) return false;
        if ("<clinit>".equals(mn.name)) return false;
        return "()D".equals(mn.desc) || "()I".equals(mn.desc) || "()Z".equals(mn.desc);
    }

    private static boolean isGetterPatched(MethodNode mn) {
        boolean hasIsLoaded = false;
        boolean hasGetDefault = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                if (SPEC_OWNER.equals(min.owner) && "isLoaded".equals(min.name) && "()Z".equals(min.desc)) {
                    hasIsLoaded = true;
                } else if (min.owner.startsWith(VALUE_PREFIX)
                        && "getDefault".equals(min.name)
                        && "()Ljava/lang/Object;".equals(min.desc)) {
                    hasGetDefault = true;
                }
            }
        }
        return hasIsLoaded && hasGetDefault;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            int t = n.getType();
            if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) {
                continue;
            }
            out.add(n);
        }
        return out;
    }

    private static boolean patchGetter(MethodNode mn) {
        List<AbstractInsnNode> insns = realInsns(mn);
        if (insns.size() != 5) {
            return false;
        }
        if (!(insns.get(0) instanceof FieldInsnNode getField)
                || getField.getOpcode() != Opcodes.GETSTATIC
                || !OWNER.equals(getField.owner)
                || !getField.desc.startsWith("L" + VALUE_PREFIX)
                || !getField.desc.endsWith(";")) {
            return false;
        }
        String valOwner = getField.desc.substring(1, getField.desc.length() - 1);
        if (!(insns.get(1) instanceof MethodInsnNode getCall)
                || getCall.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !valOwner.equals(getCall.owner)
                || !"get".equals(getCall.name)
                || !"()Ljava/lang/Object;".equals(getCall.desc)) {
            return false;
        }
        if (!(insns.get(2) instanceof TypeInsnNode castInsn)
                || castInsn.getOpcode() != Opcodes.CHECKCAST) {
            return false;
        }
        if (!(insns.get(3) instanceof MethodInsnNode unboxCall)
                || unboxCall.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !castInsn.desc.equals(unboxCall.owner)) {
            return false;
        }
        if (!(insns.get(4) instanceof InsnNode retInsn)
                || (retInsn.getOpcode() != Opcodes.DRETURN && retInsn.getOpcode() != Opcodes.IRETURN)) {
            return false;
        }

        InsnList nl = new InsnList();
        LabelNode lDefault = new LabelNode();
        LabelNode lUnbox = new LabelNode();

        // if (SPEC == null || !SPEC.isLoaded()) goto lDefault;
        nl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "SPEC", SPEC_DESC));
        nl.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
        nl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "SPEC", SPEC_DESC));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPEC_OWNER, "isLoaded", "()Z", false));
        nl.add(new JumpInsnNode(Opcodes.IFEQ, lDefault));

        // Loaded path: FIELD.get()
        nl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, getField.name, getField.desc));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, valOwner, "get", "()Ljava/lang/Object;", false));
        nl.add(new JumpInsnNode(Opcodes.GOTO, lUnbox));

        // Unloaded fallback path: FIELD.getDefault()
        nl.add(lDefault);
        nl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        nl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, getField.name, getField.desc));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, valOwner, "getDefault", "()Ljava/lang/Object;", false));

        // Unbox & return
        nl.add(lUnbox);
        nl.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        nl.add(new TypeInsnNode(Opcodes.CHECKCAST, castInsn.desc));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, unboxCall.owner, unboxCall.name, unboxCall.desc, false));
        nl.add(new InsnNode(retInsn.getOpcode()));

        mn.instructions = nl;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return true;
    }

    private static void verifyClass(ClassNode cn) throws Exception {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] inBytes = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        if ("verify".equals(mode)) {
            verifyClass(cn);
            System.out.println("VERIFY_OK methods=" + cn.methods.size());
            return;
        }

        int total = 0;
        int alreadyPatched = 0;
        int patchedNow = 0;

        for (MethodNode mn : cn.methods) {
            if (!isCandidateGetter(mn)) continue;
            total++;
            if (isGetterPatched(mn)) {
                alreadyPatched++;
            } else if ("apply".equals(mode)) {
                if (!patchGetter(mn)) {
                    System.err.println("Unexpected getter bytecode in " + mn.name + mn.desc);
                    System.exit(2);
                }
                patchedNow++;
            }
        }

        if (total != EXPECTED_GETTERS) {
            System.err.println("Expected " + EXPECTED_GETTERS + " getters, found " + total);
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched == EXPECTED_GETTERS) {
                System.out.println("ALREADY_PATCHED getters=" + alreadyPatched + "/" + total);
                System.exit(0);
            } else if (alreadyPatched == 0) {
                System.out.println("UNPATCHED getters=0/" + total);
                System.exit(1);
            } else {
                System.err.println("PARTIAL_PATCH getters=" + alreadyPatched + "/" + total);
                System.exit(2);
            }
        }

        if ("apply".equals(mode)) {
            Path outPath = Paths.get(args[2]);
            if (alreadyPatched == EXPECTED_GETTERS) {
                Files.write(outPath, inBytes);
                System.out.println("ALREADY_PATCHED getters=" + alreadyPatched + "/" + total);
                System.exit(0);
            }
            if (patchedNow != EXPECTED_GETTERS) {
                System.err.println("Partial apply: patched=" + patchedNow + " already=" + alreadyPatched);
                System.exit(2);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();

            ClassNode verifyNode = new ClassNode();
            new ClassReader(outBytes).accept(verifyNode, 0);
            verifyClass(verifyNode);

            Files.write(outPath, outBytes);
            System.out.println("PATCHED getters=" + patchedNow + "/" + total);
            System.exit(0);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{name}{ext}",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.insert(0, Path(java_home) / "bin" / f"{name}{ext}")
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate JDK tool: {name}")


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


def rewrite_jar_entry(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zorig.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchMacabreConfigGuard.java"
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
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                return 2, f"ERROR: Missing {TARGET_CLASS} in {jar_path}"
            cls_bytes = zf.read(TARGET_CLASS)
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    if out_file.exists():
        out_file.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchMacabreConfigGuard", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_jar_entry(jar_path, TARGET_CLASS, new_bytes)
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

    rc_before, _ = run_mode(work1, "check", td_path, java, cp)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"

    rc_a1, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(work1)

    rc_after, msg_after = run_mode(work1, "check", td_path, java, cp)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER check failed: {rc_after} {msg_after}"

    rc_a2, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(work1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(work2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(work2) == h1, "DET mismatch across independent applies"

    with zipfile.ZipFile(work1, "r") as zf:
        assert zf.testzip() is None, "JAR testzip failed"
        patched_cls = zf.read(TARGET_CLASS)

    v_file = td_path / "verify.class"
    v_file.write_bytes(patched_cls)
    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchMacabreConfigGuard", "verify", str(v_file)],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(
        f"SELF_TEST PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None VERIFY=OK sha256={h1}"
    )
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

    with tempfile.TemporaryDirectory(prefix="macabre_cfg_guard_") as td:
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
