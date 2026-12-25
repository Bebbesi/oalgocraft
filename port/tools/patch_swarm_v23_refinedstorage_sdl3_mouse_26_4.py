#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing Refined Storage SDL3 mouse buttons on MC 26.4.

MC 26.4 uses SDL3 button codes in MouseButtonEvent/MouseButtonInfo (verified on
net.minecraft.client.input.MouseButtonInfo: isLeftMouse()==1, isMiddleMouse()==2,
isRightMouse()==3). Several Refined Storage handlers still used GLFW 0-based codes
(0=Left, 1=Right), causing:
  1. AbstractGridScreen.canInsert: rejected right-click (3) and accepted 0.
  2. AbstractGridScreen.mouseClickedInGrid(int): inverted single vs entire insert.
  3. AbstractGridScreen.getExtractMode(int): inverted half vs entire extract.
  4. AbstractGridScreen.mouseDragged: pin dragging checked button == 0 (dead).
  5. AbstractBaseScreen.mouseClicked: resource slot right-click checked button == 1.
  6. ScrollbarWidget.mouseClicked: scrollbar drag checked button == 0 (dead).
  7. SearchFieldWidget.mouseClicked: search-clear checked button == 1 (left-click
     wiped the search query instead of right-click).

Uses OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + CheckClassAdapter
+ BasicVerifier + real JVM -Xverify:all). Preserves ZIP_STORED on nested JiJ JARs.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\RefinedStorage-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "com/refinedmods/refinedstorage/common/grid/screen/AbstractGridScreen.class",
    "com/refinedmods/refinedstorage/common/support/AbstractBaseScreen.class",
    "com/refinedmods/refinedstorage/common/support/widget/ScrollbarWidget.class",
    "com/refinedmods/refinedstorage/common/support/widget/SearchFieldWidget.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchRsSdl3Mouse {
    static final String MARKER = "oalgo$rsSdl3Mouse264";
    static final String GRID = "com/refinedmods/refinedstorage/common/grid/screen/AbstractGridScreen";
    static final String BASE = "com/refinedmods/refinedstorage/common/support/AbstractBaseScreen";
    static final String SCROLL = "com/refinedmods/refinedstorage/common/support/widget/ScrollbarWidget";
    static final String SEARCH = "com/refinedmods/refinedstorage/common/support/widget/SearchFieldWidget";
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

    static boolean patchButtonEq(MethodNode mn, int oldBtn, int newBtn, int expectedCount, boolean viaEvent) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (viaEvent) {
                if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                    MethodInsnNode mi = (MethodInsnNode) insn;
                    if (mi.owner.equals(MOUSE_EVT) && mi.name.equals("button") && mi.desc.equals("()I")) {
                        AbstractInsnNode n1 = nextReal(mi);
                        if (oldBtn == 0 && n1 != null && n1.getOpcode() == Opcodes.IFNE) {
                            mn.instructions.insertBefore(n1, new InsnNode(newBtn == 1 ? Opcodes.ICONST_1 : Opcodes.ICONST_3));
                            ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                            found++;
                        } else if (oldBtn == 1 && n1 != null && n1.getOpcode() == Opcodes.ICONST_1) {
                            AbstractInsnNode n2 = nextReal(n1);
                            if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                                mn.instructions.set(n1, new InsnNode(newBtn == 3 ? Opcodes.ICONST_3 : Opcodes.ICONST_1));
                                found++;
                            }
                        }
                    }
                }
            }
        }
        if (found != expectedCount) {
            throw new IllegalStateException(mn.name + mn.desc + ": expected " + expectedCount + " sites, patched " + found);
        }
        return found > 0;
    }

    static void patchIntParamEq(MethodNode mn, int localIdx, int oldBtn, int newBtn, int expectedCount) {
        int found = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) insn).var == localIdx) {
                AbstractInsnNode n1 = nextReal(insn);
                if (oldBtn == 0 && n1 != null && n1.getOpcode() == Opcodes.IFEQ) {
                    mn.instructions.insertBefore(n1, new InsnNode(newBtn == 1 ? Opcodes.ICONST_1 : Opcodes.ICONST_3));
                    ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPEQ);
                    found++;
                } else if (oldBtn == 0 && n1 != null && n1.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(n1, new InsnNode(newBtn == 1 ? Opcodes.ICONST_1 : Opcodes.ICONST_3));
                    ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                    found++;
                } else if (oldBtn == 1 && n1 != null && n1.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n2 != null && (n2.getOpcode() == Opcodes.IF_ICMPNE || n2.getOpcode() == Opcodes.IF_ICMPEQ)) {
                        mn.instructions.set(n1, new InsnNode(newBtn == 3 ? Opcodes.ICONST_3 : Opcodes.ICONST_1));
                        found++;
                    }
                }
            }
        }
        if (found != expectedCount) {
            throw new IllegalStateException(mn.name + mn.desc + " var=" + localIdx + " old=" + oldBtn
                    + ": expected " + expectedCount + ", got " + found);
        }
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    static byte[] patchClass(String entry, byte[] in) throws Exception {
        ClassReader cr = new ClassReader(in);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        switch (cn.name) {
            case GRID -> {
                MethodNode canInsert = reqMethod(cn, "canInsert", "(IIILnet/minecraft/world/item/ItemStack;)Z");
                patchIntParamEq(canInsert, 3, 1, 3, 1);
                patchIntParamEq(canInsert, 3, 0, 1, 1);

                MethodNode clickedInGrid = reqMethod(cn, "mouseClickedInGrid", "(I)V");
                patchIntParamEq(clickedInGrid, 1, 1, 3, 2);

                MethodNode getExtractMode = reqMethod(cn, "getExtractMode", "(I)Lcom/refinedmods/refinedstorage/api/network/node/grid/GridExtractMode;");
                patchIntParamEq(getExtractMode, 0, 1, 3, 1);

                MethodNode dragged = reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
                patchButtonEq(dragged, 0, 1, 1, true);
            }
            case BASE -> {
                MethodNode clicked = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                patchButtonEq(clicked, 1, 3, 1, true);
            }
            case SCROLL -> {
                MethodNode clicked = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                patchIntParamEq(clicked, 3, 0, 1, 1);
            }
            case SEARCH -> {
                MethodNode clicked = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                patchButtonEq(clicked, 1, 3, 1, true);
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
        if (!cn.name.equals(GRID) && !cn.name.equals(BASE) && !cn.name.equals(SCROLL) && !cn.name.equals(SEARCH)) {
            throw new IllegalArgumentException("Unexpected target class: " + cn.name);
        }
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("check")) {
            byte[] b = Files.readAllBytes(Path.of(args[1]));
            System.out.println(checkClass(b) ? "PATCHED" : "UNPATCHED");
        } else if (mode.equals("patch")) {
            String entry = args[1];
            Path inPath = Path.of(args[2]);
            Path outPath = Path.of(args[3]);
            byte[] res = patchClass(entry, Files.readAllBytes(inPath));
            if (res == null) {
                System.out.println("ALREADY_PATCHED");
            } else {
                Files.write(outPath, res);
                System.out.println("PATCHED");
            }
        } else {
            throw new IllegalArgumentException("Bad mode: " + mode);
        }
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyRsSdl3 {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyRsSdl3.class.getClassLoader();
        for (String name : args) {
            try {
                Class<?> c = Class.forName(name, false, cl);
                // Force bytecode verification via getDeclaredMethods
                c.getDeclaredMethods();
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
        found = []
        for m in mods:
            jars = sorted((root / m).rglob("*.jar")) if (root / m).exists() else []
            if jars:
                found.append(str(jars[-1]))
        if len(found) == len(mods):
            return os.pathsep.join(found)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchRsSdl3Mouse.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(
        ["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchRsSdl3Mouse", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
    return bad, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    states = []
    with zipfile.ZipFile(jar_path, "r") as zf:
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
            st = run_helper(wd, asm_cp, "patch", entry, str(inp), str(outp))
            if st == "PATCHED":
                patched_map[entry] = outp.read_bytes()
    if not patched_map:
        return "ALREADY_PATCHED"

    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_map.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            new_info = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename in patched_map else info.date_time)
            new_info.compress_type = zipfile.ZIP_STORED if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")) else info.compress_type
            new_info.external_attr = info.external_attr
            zout.writestr(new_info, data)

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
        for p in sorted(lib_dir.rglob("*.jar")):
            cp_parts.append(str(p))
    src = wd / "JvmVerifyRsSdl3.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "rs_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(
        ["java", "-Xverify:all", f"@{argfile}", "JvmVerifyRsSdl3", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed (rc={res.returncode}):\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="rs_sdl3_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1 = wd / "copy1.jar"
        s2 = wd / "copy2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r1_idem = apply_jar(s1, wd, asm_cp)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == sha256_file(s1))

        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)

        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)

        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read("com/refinedmods/refinedstorage/common/Platform.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg_cls))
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
    with tempfile.TemporaryDirectory(prefix="rs_sdl3_patch_") as td:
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
