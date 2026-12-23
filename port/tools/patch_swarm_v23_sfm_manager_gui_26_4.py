#!/usr/bin/env python3
"""
Deterministic OW2 ASM 9.x patcher for Super Factory Manager (SFM)-MC26.4-4.34.0.jar:
Fixes ManagerScreen left-side button layout so buttons are compact (width 96
instead of 120) and stacked cleanly within the Manager GUI vertical bounds
(topPos + 6..132, bottom 148 <= imageHeight 166) instead of stretching across
the left side and overflowing below the GUI onto the chat (topPos + 176).

Usage:
    python patch_swarm_v23_sfm_manager_gui_26_4.py --check <jar>
    python patch_swarm_v23_sfm_manager_gui_26_4.py --apply <jar>
"""

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile

JAVA_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import java.nio.file.*;
import java.util.*;

public class PatchSfmManagerGui {
    static final String OWNER = "ca/teamdman/sfm/client/screen/ManagerScreen";
    static final String MARKER_NAME = "oalgo$sfmCompactLeftButtons";

    static boolean isPatched(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER_NAME)) return true;
        }
        return false;
    }

    static void verifyClass(ClassNode cn) throws Exception {
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(cn.name, mn);
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getPrevious();
        return n;
    }

    static Integer intValue(AbstractInsnNode n) {
        if (n == null) return null;
        int op = n.getOpcode();
        if (op == Opcodes.ICONST_0) return 0;
        if (op == Opcodes.ICONST_1) return 1;
        if (op == Opcodes.ICONST_2) return 2;
        if (op == Opcodes.ICONST_3) return 3;
        if (op == Opcodes.ICONST_4) return 4;
        if (op == Opcodes.ICONST_5) return 5;
        if (n instanceof IntInsnNode i && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) {
            return i.operand;
        }
        return null;
    }

    static AbstractInsnNode pushInt(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(Opcodes.BIPUSH, v);
        return new IntInsnNode(Opcodes.SIPUSH, v);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] bytes = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean patched = isPatched(cn);
        if ("--check".equals(mode)) {
            System.out.println(cn.name + ": " + (patched ? "PATCHED" : "UNPATCHED"));
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            Files.write(outPath, bytes);
            System.out.println(cn.name + ": ALREADY_PATCHED");
            return;
        }

        MethodNode init = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("init") && mn.desc.equals("()V")) {
                init = mn;
                break;
            }
        }
        if (init == null) throw new IllegalStateException("Missing ManagerScreen.init()V");

        // 1. Replace initial buttonWidth: bipush 120; istore_1 -> bipush 96; istore_1
        boolean widthPatched = false;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            Integer v = intValue(n);
            if (v != null && v == 120) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 1) {
                    init.instructions.set(n, pushInt(96));
                    widthPatched = true;
                    break;
                }
            }
        }
        if (!widthPatched) throw new IllegalStateException("Could not find buttonWidth=120 in ManagerScreen.init()");

        // 2. Patch the 8 left-side button setPosition(x, topPos + offset) calls
        // Expected order in init():
        //   0: clipboardPasteButton (was +16)       -> +6
        //   1: editButton           (was +16 +50)   -> +24
        //   2: examplesButton       (was +32 +50)   -> +42
        //   3: discordButton        (was +112)      -> +60
        //   4: clipboardCopyButton  (was +128)      -> +78
        //   5: logsButton           (was +144)      -> +96
        //   6: rebuildButton        (was +160)      -> +114
        //   7: serverConfigButton   (was +176)      -> +132
        int[] newYOffsets = new int[]{6, 24, 42, 60, 78, 96, 114, 132};
        List<MethodInsnNode> setPosCalls = new ArrayList<>();
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("ca/teamdman/sfm/client/screen/widget/SFMButtonBuilder")
                && mi.name.equals("setPosition")
                && mi.desc.equals("(II)Lca/teamdman/sfm/client/screen/widget/SFMButtonBuilder;")) {
                setPosCalls.add(mi);
            }
        }
        if (setPosCalls.size() < 8) {
            throw new IllegalStateException("Expected >= 8 setPosition calls, found " + setPosCalls.size());
        }

        for (int idx = 0; idx < 8; idx++) {
            MethodInsnNode call = setPosCalls.get(idx);
            AbstractInsnNode p1 = prevReal(call.getPrevious());
            if (p1 == null || p1.getOpcode() != Opcodes.IADD) {
                throw new IllegalStateException("Unexpected Y expr before setPosition #" + idx);
            }
            AbstractInsnNode p2 = prevReal(p1.getPrevious());
            Integer c2 = intValue(p2);
            if (c2 == null) {
                throw new IllegalStateException("Expected int constant before IADD in setPosition #" + idx);
            }
            if (idx == 1 || idx == 2) {
                // Pattern: <topPos> <bipush 16/32> IADD <bipush 50> IADD
                AbstractInsnNode p3 = prevReal(p2.getPrevious());
                if (p3 == null || p3.getOpcode() != Opcodes.IADD) {
                    throw new IllegalStateException("Expected inner IADD for button #" + idx);
                }
                AbstractInsnNode p4 = prevReal(p3.getPrevious());
                Integer c4 = intValue(p4);
                if (c4 == null) {
                    throw new IllegalStateException("Expected inner int constant for button #" + idx);
                }
                // Replace inner constant with newYOffsets[idx] and outer constant with 0
                init.instructions.set(p4, pushInt(newYOffsets[idx]));
                init.instructions.set(p2, pushInt(0));
            } else {
                // Pattern: <topPos> <bipush/sipush offset> IADD
                init.instructions.set(p2, pushInt(newYOffsets[idx]));
            }
        }

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_NAME, "()Z", null, null);
        marker.instructions.add(new InsnNode(Opcodes.ICONST_1));
        marker.instructions.add(new InsnNode(Opcodes.IRETURN));
        marker.maxStack = 1;
        marker.maxLocals = 0;
        cn.methods.add(marker);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(outBytes).accept(vcn, 0);
        verifyClass(vcn);

        Files.write(outPath, outBytes);
        System.out.println(cn.name + ": PATCHED_OK (" + outBytes.length + " bytes)");
    }
}
'''

TARGET_CLASS = "ca/teamdman/sfm/client/screen/ManagerScreen.class"


def find_asm_classpath():
    roots = [
        r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\asm",
    ]
    jars = []
    for root in roots:
        if os.path.isdir(root):
            for dp, _, fns in os.walk(root):
                for fn in sorted(fns):
                    if fn.endswith(".jar"):
                        jars.append(os.path.join(dp, fn))
            if jars:
                break
    if not jars:
        raise RuntimeError("Could not locate OW2 ASM 9.x JARs")
    return os.pathsep.join(jars)


def rewrite_jar_deterministic(jar_path, replacements):
    tmp_jar = jar_path + ".tmp"
    with zipfile.ZipFile(jar_path, "r") as zin:
        infos = sorted(zin.infolist(), key=lambda i: i.filename)
        with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in infos:
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_STORED if info.filename.endswith("/") else zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
    os.replace(tmp_jar, jar_path)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("jar_path")
    args = ap.parse_args()

    if not os.path.isfile(args.jar_path):
        print(f"ERROR: JAR not found: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    try:
        with zipfile.ZipFile(args.jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                print(f"ERROR: Target class not found: {TARGET_CLASS}", file=sys.stderr)
                sys.exit(2)
    except zipfile.BadZipFile:
        print(f"ERROR: Not a valid JAR/ZIP: {args.jar_path}", file=sys.stderr)
        sys.exit(2)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "PatchSfmManagerGui.java")
        with open(src, "w", encoding="utf-8") as f:
            f.write(JAVA_SRC)
        subprocess.run(["javac", "-cp", asm_cp, "-d", tmp, src], check=True)
        cp = tmp + os.pathsep + asm_cp

        in_f = os.path.join(tmp, "in.class")
        out_f = os.path.join(tmp, "out.class")
        with zipfile.ZipFile(args.jar_path, "r") as z:
            with open(in_f, "wb") as f:
                f.write(z.read(TARGET_CLASS))

        if args.check:
            r = subprocess.run(["java", "-cp", cp, "PatchSfmManagerGui", "--check", in_f])
            sys.exit(r.returncode)

        subprocess.run(["java", "-cp", cp, "PatchSfmManagerGui", "--apply", in_f, out_f], check=True)
        with open(out_f, "rb") as f:
            patched_bytes = f.read()
        rewrite_jar_deterministic(args.jar_path, {TARGET_CLASS: patched_bytes})
        print(f"OK: Patched ManagerScreen left-side buttons in {args.jar_path}")


if __name__ == "__main__":
    main()
