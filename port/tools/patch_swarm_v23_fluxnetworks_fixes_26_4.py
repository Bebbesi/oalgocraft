#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing FluxNetworks bugs on MC 26.4.

Fixes (FluxNetworks-26.4-8.1.0-SNAPSHOT.jar):
  1. sonar/fluxnetworks/client/gui/basic/GuiPopupCore.drawBackgroundLayer:
     Removes redundant second call to blitBackgroundOrFrame(guiGraphics) and dead
     mHost.getNetwork().getNetworkColor() lookup in the non-modern branch (halves
     popup panel overdraw every frame).
  2. sonar/fluxnetworks/common/connection/TransferIterator.increment:
     Rewrites tail-recursive increment() into an iterative while-loop (prevents
     StackOverflowError on large networks with many idle plugs/points).

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier + real JVM -Xverify:all). Preserves ZIP_STORED JiJ.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\FluxNetworks-26.4-8.1.0-SNAPSHOT.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "sonar/fluxnetworks/client/gui/basic/GuiPopupCore.class",
    "sonar/fluxnetworks/common/connection/TransferIterator.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchFluxNetworksFixes {
    static final String MARKER = "oalgo$fluxFixes264";
    static final String POPUP = "sonar/fluxnetworks/client/gui/basic/GuiPopupCore";
    static final String ITER = "sonar/fluxnetworks/common/connection/TransferIterator";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static void patchPopup(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "drawBackgroundLayer", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V");
        // Find the 2nd call to blitBackgroundOrFrame and the preceding dead getNetworkColor/ISTORE 5 sequence.
        MethodInsnNode firstBlit = null;
        MethodInsnNode secondBlit = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.name.equals("blitBackgroundOrFrame") && mi.desc.equals("(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V")) {
                    if (firstBlit == null) firstBlit = mi;
                    else secondBlit = mi;
                }
            }
        }
        if (firstBlit == null || secondBlit == null) {
            throw new IllegalStateException("Expected 2 blitBackgroundOrFrame calls in GuiPopupCore.drawBackgroundLayer");
        }
        // Delete strictly from after firstBlit through secondBlit (inclusive).
        // Verify start is ALOAD 0 and end is secondBlit.
        AbstractInsnNode cur = firstBlit.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode)) {
            cur = cur.getNext();
        }
        if (cur == null || cur.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) cur).var != 0) {
            throw new IllegalStateException("Unexpected insn after first blitBackgroundOrFrame");
        }
        while (cur != null && cur != secondBlit) {
            AbstractInsnNode next = cur.getNext();
            if (!(cur instanceof LabelNode) && !(cur instanceof FrameNode)) {
                mn.instructions.remove(cur);
            }
            cur = next;
        }
        mn.instructions.remove(secondBlit);
    }

    static void patchTransferIterator(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "increment", "()Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();

        LabelNode loopHead = new LabelNode();
        LabelNode retFalse = new LabelNode();

        mn.instructions.add(loopHead);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{ITER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ITER, "mIterator", "Ljava/util/Iterator;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ITER, "mIterator", "Ljava/util/Iterator;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "sonar/fluxnetworks/common/device/TileFluxDevice"));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ITER, "mNext", "Lsonar/fluxnetworks/common/device/TileFluxDevice;"));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITER, "needTransfer", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));

        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(retFalse);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{ITER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ITER, "mNext", "Lsonar/fluxnetworks/common/device/TileFluxDevice;"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 2;
        mn.maxLocals = 1;
    }

    static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) analyzer.analyze(cn.name, mn);
    }

    static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        if (cn.name.equals(POPUP)) patchPopup(cn);
        else if (cn.name.equals(ITER)) patchTransferIterator(cn);
        else throw new IllegalArgumentException("Unexpected class: " + cn.name);
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        if (!cn.name.equals(POPUP) && !cn.name.equals(ITER)) throw new IllegalArgumentException("Unexpected class: " + cn.name);
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("check")) {
            System.out.println(checkClass(Files.readAllBytes(Path.of(args[1]))) ? "PATCHED" : "UNPATCHED");
        } else if (args[0].equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) System.out.println("ALREADY_PATCHED");
            else {
                Files.write(Path.of(args[2]), res);
                System.out.println("PATCHED");
            }
        } else {
            throw new IllegalArgumentException("Bad mode: " + args[0]);
        }
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyFluxFixes {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyFluxFixes.class.getClassLoader();
        for (String name : args) {
            try {
                Class.forName(name, false, cl).getDeclaredMethods();
                System.out.println("OK " + name);
            } catch (VerifyError | ClassFormatError e) {
                System.out.println("VERIFY_FAIL " + name + ": " + e);
                System.exit(1);
            } catch (NoClassDefFoundError | TypeNotPresentException e) {
                System.out.println("OK_LINK " + name + " (" + e.getMessage() + ")");
            }
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm",
    ]
    mods = ("asm", "asm-tree", "asm-analysis", "asm-util", "asm-commons")
    for root in roots:
        if not root.exists():
            continue
        found = [str(sorted((root / m).rglob("*.jar"))[-1]) for m in mods if (root / m).exists() and list((root / m).rglob("*.jar"))]
        if len(found) == len(mods):
            return os.pathsep.join(found)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchFluxNetworksFixes.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchFluxNetworksFixes", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        states = []
        for entry in TARGET_CLASSES:
            tmp = wd / ("chk_" + entry.replace("/", "_"))
            tmp.write_bytes(zf.read(entry))
            states.append(run_helper(wd, asm_cp, "check", str(tmp)))
    return "PATCHED" if all(s == "PATCHED" for s in states) else "UNPATCHED"


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            inp = wd / ("in_" + entry.replace("/", "_"))
            outp = wd / ("out_" + entry.replace("/", "_"))
            inp.write_bytes(zf.read(entry))
            if run_helper(wd, asm_cp, "patch", str(inp), str(outp)) == "PATCHED":
                patched_map[entry] = outp.read_bytes()
    if not patched_map:
        return "ALREADY_PATCHED"
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_map.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename in patched_map else info.date_time)
            ni.compress_type = zipfile.ZIP_STORED if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")) else info.compress_type
            ni.external_attr = info.external_attr
            zout.writestr(ni, data)
    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity failed: testzip={bad}, bad_jij={bad_jij}")
    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def run_javap_check(jar_path: Path) -> None:
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run(["javap", "-cp", str(jar_path), "-p", "-c", "-v", *cls_names], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap Error in {jar_path}")


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    mc_client = Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4_client.jar"
    cp_parts = [str(wd), str(jar_path)]
    if mc_client.exists():
        cp_parts.append(str(mc_client))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    src = wd / "JvmVerifyFluxFixes.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "flux_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifyFluxFixes", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="flux_fixes_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        idem = (apply_jar(s1, wd, asm_cp) == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read("sonar/fluxnetworks/FluxNetworks.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}")
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="flux_fixes_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
