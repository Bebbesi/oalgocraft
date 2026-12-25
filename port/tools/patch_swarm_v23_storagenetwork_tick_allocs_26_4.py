#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher eliminating StorageNetwork TileMain.tick() allocs on MC 26.4.

Fixes (StorageNetwork-Suite-26.4.jar, merged-suites-v4):
  com/lothrazar/storagenetwork/block/main/TileMain.tick:
    - Guards the two unconditional LOGGER.debug(makeConcatWithConstants(...)) calls
      (including DimPos.getBlockPos() String.valueOf() formatting on every export cable
      every single tick!) behind LOGGER.isDebugEnabled().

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\StorageNetwork-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "com/lothrazar/storagenetwork/block/main/TileMain.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSsnTickAllocs {
    static final String MARKER = "oalgo$ssnTickAllocs264";
    static final String OWNER = "com/lothrazar/storagenetwork/block/main/TileMain";
    static final String LOGGER_DESC = "Lorg/apache/logging/log4j/Logger;";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static void guardDebugCalls(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        // Wrap each `GETSTATIC LOGGER ... INVOKEINTERFACE Logger.debug(String)` with `if (LOGGER.isDebugEnabled()) { ... }`
        // Using exact F_NEW frames captured by re-analyzing the method frame before inserting.
        int patched = 0;
        java.util.List<FieldInsnNode> loggerStarts = new java.util.ArrayList<>();
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.GETSTATIC) {
                FieldInsnNode fi = (FieldInsnNode) insn;
                if (fi.owner.equals(OWNER) && fi.name.equals("LOGGER") && fi.desc.equals(LOGGER_DESC)) {
                    loggerStarts.add(fi);
                }
            }
        }
        if (loggerStarts.size() != 2) {
            throw new IllegalStateException("Expected 2 LOGGER.debug blocks in TileMain.tick, found " + loggerStarts.size());
        }

        Object[] site1Locals = {
            OWNER,
            "com/lothrazar/storagenetwork/api/batch/RequestBatch",
            Opcodes.INTEGER,
            "java/util/Iterator",
            "com/lothrazar/storagenetwork/api/network/ConnectableNode",
            "com/lothrazar/storagenetwork/api/capabilities/CapabilityProcessing",
            "com/lothrazar/storagenetwork/api/capabilities/CapabilityImportExport",
            "com/lothrazar/storagenetwork/api/batch/RequestBatch"
        };
        for (int s = loggerStarts.size() - 1; s >= 0; s--) {
            FieldInsnNode start = loggerStarts.get(s);
            MethodInsnNode endCall = null;
            for (AbstractInsnNode cur = start.getNext(); cur != null; cur = cur.getNext()) {
                if (cur.getOpcode() == Opcodes.INVOKEINTERFACE) {
                    MethodInsnNode mi = (MethodInsnNode) cur;
                    if (mi.owner.equals("org/apache/logging/log4j/Logger") && mi.name.equals("debug") && mi.desc.equals("(Ljava/lang/String;)V")) {
                        endCall = mi;
                        break;
                    }
                }
            }
            if (endCall == null) throw new IllegalStateException("No matching Logger.debug after GETSTATIC LOGGER");
            // If a LabelNode + FrameNode already follows endCall (site 2: target of isEmpty() ifne),
            // reuse that existing LabelNode instead of inserting a duplicate F_NEW FrameNode at the same offset.
            LabelNode existingLabel = null;
            AbstractInsnNode probe = endCall.getNext();
            while (probe instanceof LineNumberNode) probe = probe.getNext();
            if (probe instanceof LabelNode ln) {
                AbstractInsnNode afterLn = ln.getNext();
                while (afterLn instanceof LineNumberNode) afterLn = afterLn.getNext();
                if (afterLn instanceof FrameNode) {
                    existingLabel = ln;
                }
            }
            LabelNode skip = (existingLabel != null) ? existingLabel : new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "LOGGER", LOGGER_DESC));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "isDebugEnabled", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, skip));
            mn.instructions.insertBefore(start, guard);
            if (existingLabel == null) {
                if (s != 0) throw new IllegalStateException("Expected existing FrameNode after site " + s + " Logger.debug");
                InsnList after = new InsnList();
                after.add(skip);
                after.add(new FrameNode(Opcodes.F_NEW, site1Locals.length, site1Locals, 0, new Object[]{}));
                mn.instructions.insert(endCall, after);
            }
            patched++;
        }
        if (patched != 2) throw new IllegalStateException("Expected 2 guarded debug blocks, got " + patched);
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
        if (!cn.name.equals(OWNER)) throw new IllegalArgumentException("Unexpected class: " + cn.name);
        guardDebugCalls(cn);
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        try { verify(out); } catch (Throwable t) { throw new RuntimeException("verify failed for " + cn.name, t); }
        return out;
    }

    static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        if (!cn.name.equals(OWNER)) throw new IllegalArgumentException("Unexpected class: " + cn.name);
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
        } else throw new IllegalArgumentException("Bad mode: " + args[0]);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifySsn {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifySsn.class.getClassLoader();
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
    src = wd / "PatchSsnTickAllocs.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchSsnTickAllocs", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
        tmp = wd / "chk_TileMain.class"
        tmp.write_bytes(zf.read(TARGET_CLASSES[0]))
        return run_helper(wd, asm_cp, "check", str(tmp))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        inp = wd / "in_TileMain.class"
        outp = wd / "out_TileMain.class"
        inp.write_bytes(zf.read(TARGET_CLASSES[0]))
        if run_helper(wd, asm_cp, "patch", str(inp), str(outp)) != "PATCHED":
            return "ALREADY_PATCHED"
        patched_bytes = outp.read_bytes()
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_bytes if info.filename == TARGET_CLASSES[0] else zin.read(info.filename)
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename == TARGET_CLASSES[0] else info.date_time)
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
    src = wd / "JvmVerifySsn.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "ssn_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifySsn", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="ssn_allocs_selftest_") as td:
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
            neg.write_bytes(zf.read("com/lothrazar/storagenetwork/StorageNetworkMod.class"))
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
    with tempfile.TemporaryDirectory(prefix="ssn_allocs_patch_") as td:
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
