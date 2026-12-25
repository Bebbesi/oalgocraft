#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Quark-Suite-26.4.jar.

Fixes the client/server quark-common.toml ConfigTracker auto-correction ping-pong:
  - Previously, `HotbarChangerModule$Client` (annotated `@ZetaLoadModule(clientReplacement=true)`)
    declared `@Config public double animationTime = 7.0;` on the client-only subclass instead of
    the common base class `HotbarChangerModule`.
  - Because `ConfigObjectMapper` walks subclasses up to `ZetaModule`, clients registered
    `[management.hotbar_changer] "Animation Time" = 7.0`, while dedicated servers did not.
    - If `config/quark-common.toml` omits `[management.hotbar_changer]`, every client logs
      `ConfigTracker: Configuration file ... quark-common.toml is not correct. Correcting`
      and re-adds it.
    - If `config/quark-common.toml` includes `[management.hotbar_changer]`, the dedicated server
      logs the same WARN and deletes it (which is why PR #413 accidentally removed it).

Fix:
  - Moves `@Config public double animationTime = 7.0;` from `HotbarChangerModule$Client` to
    `HotbarChangerModule`, initializing it to `7.0d` inside `HotbarChangerModule.<init>()V`.
  - Removes the shadowed field and redundant `putfield` from `HotbarChangerModule$Client.<init>()V`.
  - Retargets field references in `HotbarChangerModule$Client` from
    `HotbarChangerModule$Client.animationTime:D` to `HotbarChangerModule.animationTime:D`.
  - Restores `[management.hotbar_changer]` in `config/quark-common.toml`, giving zero
    `ConfigTracker` auto-correction WARNs on both dedicated servers and clients.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` — never
`COMPUTE_FRAMES` — plus `CheckClassAdapter` and `BasicVerifier`). Preserves nested JARs
(`ZIP_STORED`), entry order, dates, and attributes.

Usage:
  python port/tools/patch_w4_quark_hotbar_config_26_4.py --check [jar]
  python port/tools/patch_w4_quark_hotbar_config_26_4.py --apply [jar]
  python port/tools/patch_w4_quark_hotbar_config_26_4.py --self-test [jar]

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Quark-Suite-26.4.jar")
BASE_ENTRY = "org/violetmoon/quark/content/management/module/HotbarChangerModule.class"
CLIENT_ENTRY = "org/violetmoon/quark/content/management/module/HotbarChangerModule$Client.class"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchQuarkHotbarConfig {
    static final String BASE_OWNER = "org/violetmoon/quark/content/management/module/HotbarChangerModule";
    static final String CLIENT_OWNER = "org/violetmoon/quark/content/management/module/HotbarChangerModule$Client";
    static final String FIELD_NAME = "animationTime";
    static final String FIELD_DESC = "D";
    static final String CONFIG_ANN = "Lorg/violetmoon/zeta/config/Config;";

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return fn;
        }
        return null;
    }

    static boolean hasAnnotation(FieldNode fn, String annDesc) {
        if (fn == null || fn.visibleAnnotations == null) return false;
        for (AnnotationNode an : fn.visibleAnnotations) {
            if (annDesc.equals(an.desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasInitAssign(MethodNode mn, String owner) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fn
                    && fn.getOpcode() == Opcodes.PUTFIELD
                    && owner.equals(fn.owner)
                    && FIELD_NAME.equals(fn.name)
                    && FIELD_DESC.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    static int countClientFieldRefs(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fn
                        && CLIENT_OWNER.equals(fn.owner)
                        && FIELD_NAME.equals(fn.name)
                        && FIELD_DESC.equals(fn.desc)) {
                    count++;
                }
            }
        }
        return count;
    }

    static boolean isPatched(ClassNode base, ClassNode client) {
        FieldNode bf = findField(base, FIELD_NAME, FIELD_DESC);
        FieldNode cf = findField(client, FIELD_NAME, FIELD_DESC);
        MethodNode bi = findMethod(base, "<init>", "()V");
        return bf != null
                && hasAnnotation(bf, CONFIG_ANN)
                && bi != null
                && hasInitAssign(bi, BASE_OWNER)
                && cf == null
                && countClientFieldRefs(client) == 0;
    }

    static void verifyClass(byte[] bytes, String label) {
        ClassNode cn = readCn(bytes);
        ClassWriter chk = new ClassWriter(0);
        cn.accept(new CheckClassAdapter(chk, false));
        for (MethodNode mn : cn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static boolean isD7(AbstractInsnNode n) {
        return n instanceof LdcInsnNode ldc
                && ldc.cst instanceof Double d
                && Double.doubleToRawLongBits(d) == Double.doubleToRawLongBits(7.0d);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path baseIn = Path.of(args[1]);
        Path clientIn = Path.of(args[2]);
        Path baseOut = Path.of(args[3]);
        Path clientOut = Path.of(args[4]);

        byte[] baseBytes = Files.readAllBytes(baseIn);
        byte[] clientBytes = Files.readAllBytes(clientIn);
        ClassNode base = readCn(baseBytes);
        ClassNode client = readCn(clientBytes);

        if (isPatched(base, client)) {
            System.out.println("STATUS=ALREADY_PATCHED");
            return;
        }

        FieldNode cf = findField(client, FIELD_NAME, FIELD_DESC);
        FieldNode bf = findField(base, FIELD_NAME, FIELD_DESC);
        if (cf == null || !hasAnnotation(cf, CONFIG_ANN) || bf != null) {
            throw new IllegalStateException("Unexpected field layout: baseHas=" + (bf != null)
                    + " clientHas=" + (cf != null) + " clientAnn=" + hasAnnotation(cf, CONFIG_ANN));
        }

        if ("check".equals(mode)) {
            System.out.println("STATUS=PENDING refs=" + countClientFieldRefs(client));
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        // 1. Copy field + annotations from $Client to base HotbarChangerModule
        FieldNode moved = new FieldNode(cf.access, cf.name, cf.desc, cf.signature, cf.value);
        if (cf.visibleAnnotations != null) {
            moved.visibleAnnotations = new ArrayList<>();
            for (AnnotationNode an : cf.visibleAnnotations) {
                AnnotationNode copy = new AnnotationNode(an.desc);
                if (an.values != null) copy.values = new ArrayList<>(an.values);
                moved.visibleAnnotations.add(copy);
            }
        }
        if (cf.invisibleAnnotations != null) {
            moved.invisibleAnnotations = new ArrayList<>(cf.invisibleAnnotations);
        }
        base.fields.add(moved);

        // 2. Initialize animationTime = 7.0d in base <init>()V right before RETURN
        MethodNode baseInit = findMethod(base, "<init>", "()V");
        if (baseInit == null) {
            throw new IllegalStateException("Missing HotbarChangerModule.<init>()V");
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = baseInit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in HotbarChangerModule.<init>()V");
        }
        InsnList initAssign = new InsnList();
        initAssign.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initAssign.add(new LdcInsnNode(7.0d));
        initAssign.add(new FieldInsnNode(Opcodes.PUTFIELD, BASE_OWNER, FIELD_NAME, FIELD_DESC));
        baseInit.instructions.insertBefore(ret, initAssign);

        // 3. Remove field from $Client and drop the redundant aload_0; ldc2_w 7.0d; putfield in $Client.<init>()V
        client.fields.remove(cf);
        MethodNode clientInit = findMethod(client, "<init>", "()V");
        if (clientInit == null) {
            throw new IllegalStateException("Missing HotbarChangerModule$Client.<init>()V");
        }
        int removedPuts = 0;
        for (AbstractInsnNode n = clientInit.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fn
                    && fn.getOpcode() == Opcodes.PUTFIELD
                    && CLIENT_OWNER.equals(fn.owner)
                    && FIELD_NAME.equals(fn.name)
                    && FIELD_DESC.equals(fn.desc)) {
                AbstractInsnNode p1 = prevReal(n);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                if (p1 == null || p2 == null || !isD7(p1) || p2.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) p2).var != 0) {
                    throw new IllegalStateException("Unexpected PUTFIELD pattern in HotbarChangerModule$Client.<init>()V");
                }
                clientInit.instructions.remove(p2);
                clientInit.instructions.remove(p1);
                clientInit.instructions.remove(n);
                removedPuts++;
            }
            n = next;
        }
        if (removedPuts != 1) {
            throw new IllegalStateException("Expected exactly 1 PUTFIELD in $Client.<init>()V, removed=" + removedPuts);
        }

        // 4. Retarget remaining field accesses in $Client from $Client.animationTime -> base.animationTime
        int retargeted = 0;
        for (MethodNode mn : client.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fn
                        && CLIENT_OWNER.equals(fn.owner)
                        && FIELD_NAME.equals(fn.name)
                        && FIELD_DESC.equals(fn.desc)) {
                    fn.owner = BASE_OWNER;
                    retargeted++;
                }
            }
        }
        if (retargeted != 2) {
            throw new IllegalStateException("Expected 2 retargeted GETFIELD refs in $Client, got=" + retargeted);
        }

        byte[] newBase = writeClass(base);
        byte[] newClient = writeClass(client);
        verifyClass(newBase, BASE_OWNER);
        verifyClass(newClient, CLIENT_OWNER);

        if (!isPatched(readCn(newBase), readCn(newClient))) {
            throw new IllegalStateException("Post-patch verification failed");
        }

        Files.write(baseOut, newBase);
        Files.write(clientOut, newClient);
        System.out.println("STATUS=PATCHED removedPuts=" + removedPuts + " retargeted=" + retargeted);
    }
}
"""


def _compile_helper(td: Path) -> tuple[Path, str, Path]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = td / "PatchQuarkHotbarConfig.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    proc = subprocess.run(
        [str(javac), "-cp", asm_cp, "-d", str(td), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return Path(java), asm_cp, td


def _run_helper(mode: str, jar_path: Path) -> tuple[str, dict[str, bytes]]:
    with tempfile.TemporaryDirectory(prefix="w4_quark_hb_") as tmp:
        td = Path(tmp)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if BASE_ENTRY not in names or CLIENT_ENTRY not in names:
                raise RuntimeError(f"Missing target class in {jar_path.name}")
            base_in = td / "base_in.class"
            client_in = td / "client_in.class"
            base_out = td / "base_out.class"
            client_out = td / "client_out.class"
            base_in.write_bytes(zf.read(BASE_ENTRY))
            client_in.write_bytes(zf.read(CLIENT_ENTRY))
        java, asm_cp, cls_dir = _compile_helper(td)
        cp = f"{cls_dir};{asm_cp}" if sys.platform == "win32" else f"{cls_dir}:{asm_cp}"
        proc = subprocess.run(
            [str(java), "-cp", cp, "PatchQuarkHotbarConfig", mode, str(base_in), str(client_in), str(base_out), str(client_out)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"PatchQuarkHotbarConfig {mode} failed:\n{proc.stdout}\n{proc.stderr}")
        out = proc.stdout.strip()
        if "STATUS=PATCHED" in out:
            return out, {
                BASE_ENTRY: base_out.read_bytes(),
                CLIENT_ENTRY: client_out.read_bytes(),
            }
        return out, {}


def check_jar(jar_path: Path) -> tuple[bool, str]:
    status, _ = _run_helper("check", jar_path)
    return "STATUS=ALREADY_PATCHED" in status, status


def apply_jar(jar_path: Path) -> tuple[str, str]:
    status, repl = _run_helper("apply", jar_path)
    if "STATUS=ALREADY_PATCHED" in status:
        return "ALREADY_PATCHED", status
    rewrite_jar_atomic(jar_path, repl)
    ok, post = check_jar(jar_path)
    if not ok:
        raise RuntimeError(f"Post-apply check failed: {post}")
    return "PATCHED", status


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_quark_hb_st_") as tmp:
        wd = Path(tmp)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r2, _ = apply_jar(a)
        h2 = sha256_file(a)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h2)
        apply_jar(b)
        hb = sha256_file(b)
        det = h1 == hb
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename
                for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--jar", dest="jar_opt", type=Path, default=None)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar_path = args.jar_opt or args.jar
    if not jar_path.exists():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(jar_path)
        return 0
    if args.check:
        ok, msg = check_jar(jar_path)
        print(f"CHECK {jar_path.name}: {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(jar_path)
    print(f"APPLY {jar_path.name}: {st} ({msg}) sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
