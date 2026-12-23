#!/usr/bin/env python3
"""
Deterministic OW2 ASM 9.x patcher for Powah-26.4.0-alpha.jar:
Fixes PowahBaseContainerScreen.drawTitle() clipping the container title
(e.g. "Furnator (Nitro)") off the top of the screen when topPos < 14
(such as 720p at GUI Scale 4 where topPos = 7 and y - 14 = -7).

When topPos >= 14, draws at y - 12 (color 0xFF999999 / -6710887) cleanly above
the top border; when topPos < 14, draws inside the top panel at y + 5
(color 0xFF404040 / -12566464) so the title is never cut off vertically.

Usage:
    python patch_swarm_v23_powah_gui_title_26_4.py --check <jar>
    python patch_swarm_v23_powah_gui_title_26_4.py --apply <jar>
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

public class PatchPowahGuiTitle {
    static final String OWNER = "owmii/powah/lib/client/screen/container/PowahBaseContainerScreen";
    static final String METHOD_NAME = "drawTitle";
    static final String METHOD_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V";
    static final String MARKER_DESC = "()Z";
    static final String MARKER_NAME = "oalgo$powahTitleClampedV2";
    static final String OLD_MARKER_NAME = "oalgo$powahTitleClamped";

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

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(METHOD_NAME) && mn.desc.equals(METHOD_DESC)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing " + METHOD_NAME + METHOD_DESC + " in " + cn.name);
        }

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        target.localVariables = null;

        InsnList il = target.instructions;
        LabelNode lInside = new LabelNode();
        LabelNode lDraw = new LabelNode();

        // String titleStr = this.title.getString(); (local 4)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "title", "Lnet/minecraft/network/chat/Component;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // int width = this.font.width(titleStr); (local 5)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "font", "Lnet/minecraft/client/gui/Font;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Font", "width", "(Ljava/lang/String;)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        cn.methods.removeIf(mn -> mn.name.equals(OLD_MARKER_NAME));
        // if (this.topPos < 20) goto lInside;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "topPos", "I"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lInside));

        // Above-panel branch: drawY = y - 18 (local 6, clears dark top border bar), color = -1 (white) (local 7)
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDraw));

        // Inside-panel branch: drawY = y + 5 (local 6), color = -12566464 (local 7)
        il.add(lInside);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new LdcInsnNode(-12566464));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        // Draw centered title: gui.text(this.font, titleStr, x + this.imageWidth / 2 - width / 2, drawY, color)
        il.add(lDraw);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "font", "Lnet/minecraft/client/gui/Font;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "imageWidth", "I"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "text", "(Lnet/minecraft/client/gui/Font;Ljava/lang/String;III)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        target.maxStack = 6;
        target.maxLocals = 8;

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_NAME, MARKER_DESC, null, null);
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

TARGET_CLASS = "owmii/powah/lib/client/screen/container/PowahBaseContainerScreen.class"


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
        src = os.path.join(tmp, "PatchPowahGuiTitle.java")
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
            r = subprocess.run(["java", "-cp", cp, "PatchPowahGuiTitle", "--check", in_f])
            sys.exit(r.returncode)

        subprocess.run(["java", "-cp", cp, "PatchPowahGuiTitle", "--apply", in_f, out_f], check=True)
        with open(out_f, "rb") as f:
            patched_bytes = f.read()
        rewrite_jar_deterministic(args.jar_path, {TARGET_CLASS: patched_bytes})
        print(f"OK: Patched PowahBaseContainerScreen.drawTitle in {args.jar_path}")


if __name__ == "__main__":
    main()
