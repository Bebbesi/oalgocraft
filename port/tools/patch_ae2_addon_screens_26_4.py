#!/usr/bin/env python3
"""Repair the screens of three Applied Energistics add-ons (in AE2-Suite-26.4.jar).

AE2 Extras: opening a Mono Item Cell threw the player out of the world. The packet with the item name returned null as its
type: NullPointerException ... CustomPacketPayload$Type.id() in NetworkRegistry.checkPacket
Its window was pink and black: AE2 renamed the background picture guis/chest.png to guis/me_chest.png.
AE2 Growth Tiers: title, status and speed of the growth accelerators were missing and "Inventory" lay over the first
button. Since 26.x extractLabels has one argument, and the screen still overrode the version with the mouse position.
AE2 Lightning Tech: the Tianshu pattern terminal closed the game. setVisible of its three panels called itself, so drawing
the screen ended in a StackOverflowError. It now stores the value, as the panel of AE2 does.
AE2 Lightning Tech: the wireless receiver and controllers had no window background. The call that draws its nine pieces had
size and texture position in each other's place.

Usage: patch_ae2_addon_screens_26_4.py --check|--apply|--self-test JAR
Exit code of --check: 0 patched, 1 not patched, 2 the jar is not what the script expects.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

TARGETS = [
    "tfar/ae2extras/network/C2SInputPacket.class",
    "com/ae2growthtiers/gui/GrowthAcceleratorScreen.class",
    "com/moakiee/ae2lt/client/gui/FrequencyScreen.class",
    "com/moakiee/ae2lt/client/tianshu/TianshuClosedLoopEncodingPanel.class",
    "com/moakiee/ae2lt/client/tianshu/TianshuEncodingModePanel.class",
    "com/moakiee/ae2lt/client/tianshu/TianshuOmniversalEncodingPanel.class",
]
MONO = "assets/ae2/screens/mono_cell.json"
OLD_PICTURE, NEW_PICTURE = b'"guis/chest.png"', b'"guis/me_chest.png"'

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchAe2AddonScreens {
    static void require(boolean ok, String what) { if (!ok) throw new IllegalStateException("unknown code: " + what); }

    static MethodNode method(ClassNode c, String name) {
        MethodNode found = null;
        for (MethodNode m : c.methods) if (m.name.equals(name) && (m.access & Opcodes.ACC_BRIDGE) == 0) { require(found == null, name + " exists twice"); found = m; }
        require(found != null, c.name + "." + name);
        return found;
    }

    static AbstractInsnNode next(AbstractInsnNode i) { do i = i.getNext(); while (i != null && i.getOpcode() < 0); return i; }

    static AbstractInsnNode previous(AbstractInsnNode i) { do i = i.getPrevious(); while (i != null && i.getOpcode() < 0); return i; }

    static boolean calls(AbstractInsnNode i, String owner, String name) {
        return i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name);
    }

    static final String GRAPHICS = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String TYPE = "Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;", HELPER = "oalgocraft$blitPiece";

    static boolean patch(ClassNode c) {
        if (c.name.endsWith("/C2SInputPacket")) return packetType(c);
        if (c.name.contains("/client/tianshu/")) return panel(c);
        return c.name.endsWith("/GrowthAcceleratorScreen") ? labels(c) : background(c);
    }

    static boolean panel(ClassNode c) {
        for (AbstractInsnNode i : method(c, "setVisible").instructions) {
            if (i instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTFIELD && f.name.equals("visible")) return false;
            if (calls(i, c.name, "setVisible")) {
                method(c, "setVisible").instructions.set(i, new FieldInsnNode(Opcodes.PUTFIELD, c.name, "visible", "Z"));
                return true;
            }
        }
        throw new IllegalStateException("setVisible");
    }

    static boolean packetType(ClassNode c) {
        MethodNode m = method(c, "type");
        for (AbstractInsnNode i : m.instructions) {
            if (i instanceof FieldInsnNode f && f.name.equals("TYPE")) return false;
            if (i.getOpcode() == Opcodes.ACONST_NULL) {
                m.instructions.set(i, new FieldInsnNode(Opcodes.GETSTATIC, c.name, "TYPE", TYPE));
                return true;
            }
        }
        throw new IllegalStateException("type()");
    }

    static boolean labels(ClassNode c) {
        String now = "(L" + GRAPHICS + ";)V", old = "(L" + GRAPHICS + ";II)V";
        boolean found = false;
        for (MethodNode m : c.methods)
            if (m.name.equals("extractLabels")) { if (m.desc.equals(now)) return false; found |= m.desc.equals(old); }
        require(found, "extractLabels");
        MethodNode b = new MethodNode(Opcodes.ACC_PROTECTED, "extractLabels", now, null, null);
        b.visitVarInsn(Opcodes.ALOAD, 0);
        b.visitVarInsn(Opcodes.ALOAD, 1);
        for (String axis : new String[]{"mouseX", "mouseY"}) {
            b.visitVarInsn(Opcodes.ALOAD, 1);
            b.visitMethodInsn(Opcodes.INVOKEVIRTUAL, GRAPHICS, axis, "()I", false);
        }
        b.visitMethodInsn(Opcodes.INVOKEVIRTUAL, c.name, "extractLabels", old, false);
        b.visitInsn(Opcodes.RETURN);
        c.methods.add(b);
        return true;
    }

    static boolean background(ClassNode c) {
        for (MethodNode m : c.methods) if (m.name.equals(HELPER)) return false;
        MethodInsnNode draw = null;
        MethodNode m = method(c, "drawHomeBackground");
        for (AbstractInsnNode i : m.instructions) if (calls(i, GRAPHICS, "blit")) { require(draw == null, "blit"); draw = (MethodInsnNode) i; }
        require(draw != null && draw.desc.endsWith("Identifier;IIFFIIIIII)V"), "blit");
        String desc = "(L" + GRAPHICS + ";" + draw.desc.substring(1);
        m.instructions.set(draw, new MethodInsnNode(Opcodes.INVOKESTATIC, c.name, HELPER, desc, false));
        // in:  graphics, pipeline, texture, x, y, width, height, u, v, source width, source height, texture width and height
        // out: graphics, pipeline, texture, x, y, u, v, width, height, source width, source height, texture width and height
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, HELPER, desc, null, null);
        for (int a = 0; a < 3; a++) h.visitVarInsn(Opcodes.ALOAD, a);
        h.visitVarInsn(Opcodes.ILOAD, 3);
        h.visitVarInsn(Opcodes.ILOAD, 4);
        for (int a = 7; a < 9; a++) { h.visitVarInsn(Opcodes.ILOAD, a); h.visitInsn(Opcodes.I2F); }
        for (int a = 5; a < 7; a++) { h.visitVarInsn(Opcodes.FLOAD, a); h.visitInsn(Opcodes.F2I); }
        for (int a = 9; a < 13; a++) h.visitVarInsn(Opcodes.ILOAD, a);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, GRAPHICS, "blit", draw.desc, false);
        h.visitInsn(Opcodes.RETURN);
        c.methods.add(h);
        return true;
    }

    public static void main(String[] args) throws Exception {
        for (int a = 0; a < args.length; a += 2) {
            ClassNode c = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[a]))).accept(c, ClassReader.EXPAND_FRAMES);
            if (!patch(c)) continue;
            ClassWriter w = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            c.accept(w);
            ClassNode out = new ClassNode();
            new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
            for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
            Files.write(Path.of(args[a + 1]), w.toByteArray());
        }
    }
}
"""


def patch_classes(classes: dict[str, bytes]) -> dict[str, bytes]:
    """Return the classes that still need the change, patched."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="ae2_addon_screens_") as td:
        tmp = Path(td)
        source = tmp / "PatchAe2AddonScreens.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchAe2AddonScreens", *pairs],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return {name: out.read_bytes() for name, out in results.items() if out.exists()}


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_classes({name: zf.read(name) for name in TARGETS})
            layout = zf.read(MONO)
            if OLD_PICTURE in layout:
                patched[MONO] = layout.replace(OLD_PICTURE, NEW_PICTURE)
            elif NEW_PICTURE not in layout:
                raise RuntimeError(f"{MONO} has unknown content")
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if not patched:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    rewrite_jar_atomic(jar, patched)
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target classes differ."""
    with tempfile.TemporaryDirectory(prefix="ae2_addon_screens_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and old.namelist() == new.namelist()
            ok = ok and all(n in (*TARGETS, MONO) or old.read(n) == new.read(n) for n in old.namelist())
    print("SELF_TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()
    return self_test(args.jar) if args.self_test else run(args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
