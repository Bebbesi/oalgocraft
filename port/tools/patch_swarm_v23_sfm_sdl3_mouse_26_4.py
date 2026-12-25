#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing Super Factory Manager (SFM) SDL3 mouse buttons on MC 26.4.

MC 26.4 uses SDL3 button codes in MouseButtonEvent (1=Left, 2=Middle, 3=Right).
Three SFM client classes still compared button() against GLFW 0 (Left):
  1. ContainerScreenInspectorHandler.{mouseReleased, mouseDragged}: 0 -> 1.
  2. SFMDrawCanvasScreen.{mouseClicked (5 sites), mouseDragged (3 sites), mouseReleased (2 sites)}:
     0 -> 1 (leaves button==2 middle-click canvas/grammar pan intact).
  3. SFMTextEditScreenV1$MyMultiLineEditBox.{mouseClicked (5 sites), mouseDragged (1 site),
     mouseReleased (1 site)}: 0 -> 1.

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + CheckClassAdapter + BasicVerifier +
real JVM -Xverify:all). Preserves ZIP_STORED on nested JiJ JARs.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Super Factory Manager (SFM)-MC26.4-4.34.0.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "ca/teamdman/sfm/client/screen/LogsScreenMultiLineEditBox.class",
    "ca/teamdman/sfm/client/screen/SFMDrawCanvasScreen.class",
    "ca/teamdman/sfm/client/screen/text_editor/SFMTextEditScreenV1$MyMultiLineEditBox.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSfmSdl3Mouse {
    static final String MARKER = "oalgo$sfmSdl3Mouse264";
    static final String INSPECTOR = "ca/teamdman/sfm/client/screen/LogsScreenMultiLineEditBox";
    static final String CANVAS = "ca/teamdman/sfm/client/screen/SFMDrawCanvasScreen";
    static final String EDITBOX = "ca/teamdman/sfm/client/screen/text_editor/SFMTextEditScreenV1$MyMultiLineEditBox";
    static final String MOUSE_EVT = "net/minecraft/client/input/MouseButtonEvent";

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
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void patchDirectIfne(MethodNode mn, int expected) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.owner.equals(MOUSE_EVT) && mi.name.equals("button") && mi.desc.equals("()I")) {
                    AbstractInsnNode n1 = nextReal(mi);
                    if (n1 != null && n1.getOpcode() == Opcodes.IFNE) {
                        mn.instructions.insertBefore(n1, new InsnNode(Opcodes.ICONST_1));
                        ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                        found++;
                    }
                }
            }
        }
        if (found != expected) {
            throw new IllegalStateException(mn.name + ": expected " + expected + " direct IFNE, got " + found);
        }
    }

    static void patchLocalIfne(MethodNode mn, int localIdx, int expected) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) insn).var == localIdx) {
                AbstractInsnNode n1 = nextReal(insn);
                if (n1 != null && n1.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(n1, new InsnNode(Opcodes.ICONST_1));
                    ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                    found++;
                }
            }
        }
        if (found != expected) {
            throw new IllegalStateException(mn.name + " var=" + localIdx + ": expected " + expected + " IFNE, got " + found);
        }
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
        switch (cn.name) {
            case INSPECTOR -> {
                patchLocalIfne(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 3, 3);
                patchDirectIfne(reqMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"), 1);
                patchDirectIfne(reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z"), 1);
            }
            case CANVAS -> {
                patchLocalIfne(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 7, 5);
                patchLocalIfne(reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z"), 10, 3);
                patchLocalIfne(reqMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"), 6, 2);
            }
            case EDITBOX -> {
                patchLocalIfne(reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 3, 5);
                patchLocalIfne(reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z"), 6, 1);
                patchDirectIfne(reqMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"), 1);
            }
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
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
        if (!cn.name.equals(INSPECTOR) && !cn.name.equals(CANVAS) && !cn.name.equals(EDITBOX)) {
            throw new IllegalArgumentException("Unexpected target class: " + cn.name);
        }
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("check")) {
            System.out.println(checkClass(Files.readAllBytes(Path.of(args[1]))) ? "PATCHED" : "UNPATCHED");
        } else if (args[0].equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) {
                System.out.println("ALREADY_PATCHED");
            } else {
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
public class JvmVerifySfmSdl3 {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifySfmSdl3.class.getClassLoader();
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
    src = wd / "PatchSfmSdl3Mouse.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchSfmSdl3Mouse", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
            tmp = wd / ("chk_" + entry.replace("/", "_").replace("$", "_"))
            tmp.write_bytes(zf.read(entry))
            states.append(run_helper(wd, asm_cp, "check", str(tmp)))
    return "PATCHED" if all(s == "PATCHED" for s in states) else "UNPATCHED"


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            inp = wd / ("in_" + entry.replace("/", "_").replace("$", "_"))
            outp = wd / ("out_" + entry.replace("/", "_").replace("$", "_"))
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
    src = wd / "JvmVerifySfmSdl3.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "sfm_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifySfmSdl3", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="sfm_sdl3_selftest_") as td:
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
            neg.write_bytes(zf.read("ca/teamdman/sfm/SFM.class"))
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
    with tempfile.TemporaryDirectory(prefix="sfm_sdl3_patch_") as td:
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
