#!/usr/bin/env python3
"""Repair the screens of three Mekanism add-ons (Mekanism-Suite-26.4.jar).

Mekanism 10.8 moved its interface pictures to textures/gui/sprites and asks for most of them by sprite name. Mekanism More
Machine still used the old paths, so pink and black squares appeared on the sort tab of every factory and in the
Wireless Charging Station and Wireless Transmission Station. The target buttons of the laser turrets (Mekanism Turrets)
had the same fault. Also:
  - Planting Station: the frame of its two output slots was a single slot drawn over the first one. Use the wide frame of
    the Precision Sawmill, and do not draw the two slots on their own.
  - Compact Fusion Reactor (Compact Mekanism Machines Plus): the inventory starts 5 pixels to the right, but the window
    was not made 10 pixels wider as in Mekanism's own Fusion Reactor, so the last column lay on the border.

Usage: patch_mekmm_screen_textures_26_4.py --check|--apply|--self-test JAR
Exit code of --check: 0 patched, 1 not patched, 2 the jar is not what the script expects.
"""
from __future__ import annotations

import argparse
import base64
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

TARGETS = [
    "com/jerry/mekmm/client/gui/element/tab/MoreMachineGuiSortingTab.class",
    "com/jerry/mekaf/client/gui/element/tab/AdvancedFactoryGuiSortingTab.class",
    "com/jerry/mekmm/client/gui/element/bar/GuiFlexibleHorizontalRateBar.class",
    "com/jerry/mekmm/client/gui/element/GuiWirelessChargingStationSwitch.class",
    "com/jerry/mekmm/client/gui/GuiWirelessTransmissionStation.class",
    "com/jerry/mekmm/client/gui/GuiWirelessTransmissionStationConfig.class",
    "com/jerry/mekmm/client/gui/machine/GuiPlantingStation.class",
    "com/github/x3r/mekanism_turrets/client/gui/LaserTurretScreen.class",
    "com/nanaios/CompactMekanismMachinesPlus/client/gui/GuiFusionReactorController.class",
]
GUI = "assets/mekanism/textures/gui/"
# new file -> file in the jar with the same picture
COPIES = {GUI + "sprites/button/config.png": GUI + "button/config.png"}
TURRETS = "assets/mekanism_turrets/textures/gui/"
COPIES |= {
    f"{TURRETS}sprites/target_{who}_{state}.png": f"{TURRETS}target_{who}_{state}.png"
    for who in ("hostile", "passive", "players", "trusted") for state in ("off", "on")
}
# the on and the off half of Mekanism's digital switch (sprites/switch/selected.png, unselected.png) in one 15x16 picture
SWITCH = GUI + "switch/switch.png"
SWITCH_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAA8AAAAQCAYAAADJViUEAAAAMUlEQVR42mPQX5D2n1zMACKsf88gGY9qJlcz2VHl5ub2n1wM1pyS"
    "kkIyHtVMrmZyMQB52yyB/LBXVwAAAABJRU5ErkJggg=="
)

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchMekanismScreens {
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

    static final String SLOT = "mekanism/client/gui/element/slot/GuiSlot", TYPE = "mekanism/client/gui/element/slot/SlotType";
    static final Map<String, String> PATHS = Map.of(
        "textures/gui/sorting.png", "button/sorting",
        "textures/gui/button/config.png", "button/config",
        "textures/gui/button/back.png", "button/back",
        "textures/gui/bar/horizontal_rate.png", "textures/gui/sprites/bar/horizontal_rate.png");

    static boolean patch(ClassNode c) {
        if (c.name.endsWith("/GuiPlantingStation")) return wideOutput(c);
        if (c.name.endsWith("/GuiFusionReactorController")) return wideWindow(c);
        if (c.name.endsWith("/LaserTurretScreen")) return turretSprites(c);
        if (c.name.endsWith("/GuiWirelessChargingStationSwitch")) return switchOnly(c);
        boolean bar = c.name.endsWith("/GuiFlexibleHorizontalRateBar") && rateBar(c);
        int changed = 0, done = 0;
        for (MethodNode m : c.methods)
            for (AbstractInsnNode i : m.instructions)
                if (i instanceof LdcInsnNode l && l.cst instanceof String s) {
                    if (PATHS.containsKey(s)) { l.cst = PATHS.get(s); changed++; }
                    else if (PATHS.containsValue(s)) done++;
                }
        require(changed + done == 1, c.name + " pictures " + changed + " " + done);
        return changed == 1 || bar;
    }

    /** The frame of a bar is a sprite, and only the filled part is drawn from the picture file. */
    static boolean rateBar(ClassNode c) {
        String bar = "mekanism/client/gui/element/bar/GuiBar", id = "Lnet/minecraft/resources/Identifier;";
        boolean changed = false;
        for (AbstractInsnNode i : method(c, "<init>").instructions)
            if (i instanceof FieldInsnNode f && f.owner.equals(c.name) && f.name.equals("RATE_BAR")) { f.owner = bar; f.name = "BAR"; changed = true; }
        MethodNode m = method(c, "renderBarContents");
        for (AbstractInsnNode i : m.instructions.toArray())
            if (i instanceof MethodInsnNode x && x.name.equals("getResource")) {
                m.instructions.remove(previous(i));
                m.instructions.set(i, new FieldInsnNode(Opcodes.GETSTATIC, c.name, "RATE_BAR", id));
                changed = true;
            }
        return changed;
    }

    /** The switch draws both halves from its picture file; the same name as a sprite gave a pink square under them. */
    static boolean switchOnly(ClassNode c) {
        MethodNode m = method(c, "drawBackground");
        for (AbstractInsnNode i : m.instructions)
            if (calls(i, c.superName, "drawBackground")) {
                m.instructions.remove(previous(i));
                m.instructions.remove(previous(i));
                m.instructions.remove(i);
                return true;
            }
        return false;
    }

    static boolean turretSprites(ClassNode c) {
        int changed = 0, done = 0;
        for (AbstractInsnNode i : method(c, "<clinit>").instructions)
            if (i instanceof LdcInsnNode l && l.cst instanceof String s && s.contains("target_")) {
                if (s.startsWith("textures/gui/")) { l.cst = s.substring(13, s.length() - 4); changed++; } else done++;
            }
        require(changed + done == 8 && (changed == 0 || done == 0), "turret pictures " + changed + " " + done);
        return changed > 0;
    }

    static boolean wideOutput(ClassNode c) {
        for (MethodNode m : c.methods) if (m.name.equals("skipOutputSlotRender")) return false;
        MethodNode m = method(c, "addGuiElements");
        FieldInsnNode type = null;
        for (AbstractInsnNode i : m.instructions)
            if (i instanceof FieldInsnNode f && f.owner.equals(TYPE) && f.name.equals("OUTPUT_2")) { require(type == null, "OUTPUT_2"); type = f; }
        require(type != null, "no OUTPUT_2");
        AbstractInsnNode create = next(next(next(next(type))));
        require(calls(create, SLOT, "<init>") && ((MethodInsnNode) create).desc.endsWith("IGuiWrapper;II)V"), "slot");
        type.name = "OUTPUT";
        InsnList size = new InsnList();
        size.add(new IntInsnNode(Opcodes.BIPUSH, 42));
        size.add(new IntInsnNode(Opcodes.BIPUSH, 26));
        m.instructions.insertBefore(create, size);
        ((MethodInsnNode) create).desc = ((MethodInsnNode) create).desc.replace("II)V", "IIII)V");
        MethodNode skip = new MethodNode(Opcodes.ACC_PROTECTED, "skipOutputSlotRender", "()Z", null, null);
        skip.visitInsn(Opcodes.ICONST_1);
        skip.visitInsn(Opcodes.IRETURN);
        c.methods.add(skip);
        return true;
    }

    static boolean wideWindow(ClassNode c) {
        MethodNode m = method(c, "<init>");
        MethodInsnNode parent = null;
        for (AbstractInsnNode i : m.instructions) if (parent == null && calls(i, c.superName, "<init>")) parent = (MethodInsnNode) i;
        require(parent != null, "super call");
        if (parent.desc.endsWith("II)V")) return false;
        InsnList size = new InsnList();
        size.add(new IntInsnNode(Opcodes.SIPUSH, 186));
        size.add(new IntInsnNode(Opcodes.SIPUSH, 166));
        m.instructions.insertBefore(parent, size);
        parent.desc = parent.desc.replace(")V", "II)V");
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
    with tempfile.TemporaryDirectory(prefix="mekanism_screens_") as td:
        tmp = Path(td)
        source = tmp / "PatchMekanismScreens.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchMekanismScreens", *pairs],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return {name: out.read_bytes() for name, out in results.items() if out.exists()}


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_classes({name: zf.read(name) for name in TARGETS})
            names = set(zf.namelist())
            pictures = {new: zf.read(old) for new, old in COPIES.items()} | {SWITCH: SWITCH_PNG}
            added = {name: data for name, data in pictures.items() if name not in names}
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if not patched and not added:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    with zipfile.ZipFile(jar, "a", zipfile.ZIP_DEFLATED) as zf:
        for name, data in added.items():
            zf.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data)
    rewrite_jar_atomic(jar, patched)
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target classes differ."""
    with tempfile.TemporaryDirectory(prefix="mekanism_screens_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and set(new.namelist()) - set(old.namelist()) <= {*COPIES, SWITCH}
            ok = ok and all(n in TARGETS or old.read(n) == new.read(n) for n in old.namelist())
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
