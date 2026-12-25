#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 3 Slice 19 (MC 26.4).

Covers all 4 canonical JARs in Slice 19:
1. `pneumaticcraft-repressurized-8.2.25+mc26.4.jar` (5 P0 SDL3 mouse-button fixes):
   - `ProgrammerScreen.mouseClicked(MouseButtonEvent, boolean)`:
     `event.button()` compared against GLFW `0`/`1` -> SDL3 `1` (Left) / `3` (Right);
     keeps `2` (Middle) intact.
   - `ProgrammerWidgetAreaRenderer.mouseDragged(double, double, int, double, double)`:
     `mouseButton == 0` -> `mouseButton == 1` (canvas panning was dead on SDL3).
   - `DroneDebuggerOptions.mouseClicked(double, double, int)`:
     `mouseButton == 0` -> `mouseButton == 1`, `mouseButton == 1` -> `mouseButton == 3`.
   - `WidgetKeybindCheckBox.handleClick()` & `handleClick(double, double, int)`:
     no-arg `handleClick()` passes `1` instead of `0`; `handleClick(DDI)Z` checks
     SDL3 `1` (Left toggle) / `3` (Right keybind listen) instead of GLFW `0`/`1`.
     Keeps `Type.MOUSE.getOrCreate(button)` and `super.onClick` consistent with
     MC 26.4 `InputConstants.MOUSE_BUTTON_LEFT=1, MIDDLE=2, RIGHT=3`.
   - `AmadronScreen$WidgetAmadronOfferAdjustable.mouseClicked(MouseButtonEvent, boolean)`:
     normalizes raw SDL3 `event.button()` (`1->0, 3->1, 2->2`) before sending
     `PacketAmadronOrderUpdate` (`AmadronMenu.clickOffer` expects legacy `0/1/2`).
2. `Super Factory Manager (SFM)-MC26.4-4.34.0.jar` (4 Screen SDL3 boundary fixes):
   - `SFMCommandPaletteScreen.{mouseClicked, mouseReleased, mouseDragged}`
   - `SFMFileExplorerScreen.mouseClicked`
   - `SFMItemPickerScreen.mouseClicked`
   - `SFMScreenMultiplexer.{mouseClicked, mouseReleased, mouseDragged}`
   Each Screen passes normalized `oalgo$sdlToGlfwButton(event.button())` (`1->0, 3->1, 2->2`)
   to `SFMConsoleWidget` / `SFMScreenPanel` (which all compare against legacy `0`),
   leaving the original `MouseButtonEvent` untouched for `super.*`.
3. `oritech-2.0.0-exp18.jar` (1 bytecode logic bug):
   - `ItemFilterBlockEntity$DelegatingFilterInventory.canInsert(ItemResource, int)`:
     fixes `useComponents` mismatch jump from `goto <loop_end>` (`break;`) to
     `goto <loop_head>` (`continue;`) so multiple items of the same type with
     different `DataComponentPatch`es are all checked (matching `useNbt`).
4. `compactmachines-neoforge-7.0.89.jar` (1 server-tick scan bug):
   - `TreeCutterUpgradeComponent.onTick(RoomUpgradeInstance)`:
     sets `data.cooldown = 40` before returning when `inventories.isEmpty()` so a
     room without corner chests stops scanning up to 91,125 blocks every tick.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with
explicit `F_NEW` frames + `CheckClassAdapter` + `BasicVerifier`).
Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and strips JAR signature entries.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, is_signature_entry, sha256_file

DEFAULT_JARS = {
    "pnc": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\pneumaticcraft-repressurized-8.2.25+mc26.4.jar"),
    "sfm": Path(r"C:\oalgocraft\_build\missing-mods-staged\Super Factory Manager (SFM)-MC26.4-4.34.0.jar"),
    "oritech": Path(r"C:\oalgocraft\_build\missing-mods-staged\oritech-2.0.0-exp18.jar"),
    "cm": Path(r"C:\oalgocraft\_build\missing-mods-staged\compactmachines-neoforge-7.0.89.jar"),
}

MOD_TARGETS = {
    "pnc": (
        "me/desht/pneumaticcraft/client/gui/ProgrammerScreen.class",
        "me/desht/pneumaticcraft/client/gui/ProgrammerWidgetAreaRenderer.class",
        "me/desht/pneumaticcraft/client/gui/pneumatic_armor/options/DroneDebuggerOptions.class",
        "me/desht/pneumaticcraft/client/gui/widget/WidgetKeybindCheckBox.class",
        "me/desht/pneumaticcraft/client/gui/AmadronScreen$WidgetAmadronOfferAdjustable.class",
    ),
    "sfm": (
        "ca/teamdman/sfm/client/screen/SFMCommandPaletteScreen.class",
        "ca/teamdman/sfm/client/screen/file_explorer/SFMFileExplorerScreen.class",
        "ca/teamdman/sfm/client/screen/item_picker/SFMItemPickerScreen.class",
        "ca/teamdman/sfm/client/screen/workspace/SFMScreenMultiplexer.class",
    ),
    "oritech": (
        "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$DelegatingFilterInventory.class",
    ),
    "cm": (
        "dev/compactmods/machines/room/upgrade/example/TreeCutterUpgradeComponent.class",
    ),
}

MOD_NEG_PROBES = {
    "pnc": "me/desht/pneumaticcraft/PneumaticCraftRepressurized.class",
    "sfm": "ca/teamdman/sfm/SFM.class",
    "oritech": "rearth/oritech/Oritech.class",
    "cm": "dev/compactmods/machines/LoggingUtil.class",
}

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSlice19 {
    static final String MARKER = "oalgo$v25s19";
    static final String SDL_HELPER = "oalgo$sdlToGlfwButton";
    static final String MOUSE_EVT = "net/minecraft/client/input/MouseButtonEvent";
    static final String CM_DATA = "dev/compactmods/machines/room/upgrade/example/TreeCutterUpgradeComponent$Data";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (hasMethod(cn, MARKER, "()V")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static void addSdlHelper(ClassNode cn) {
        if (hasMethod(cn, SDL_HELPER, "(I)I")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SDL_HELPER, "(I)I", null, null);
        LabelNode lCheckRight = new LabelNode();
        LabelNode lDefault = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCheckRight));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lCheckRight);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDefault));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lDefault);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 1;
        cn.methods.add(mn);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getPrevious();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getPrevious();
        }
        return c;
    }

    static void patchLocalZeroAndOneToOneAndThree(MethodNode mn, int localIdx, int expectZero, int expectOne) {
        int f0 = 0, f1 = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) n).var == localIdx) {
                AbstractInsnNode n1 = nextReal(n);
                if (n1 == null) continue;
                if (n1.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(n1, new InsnNode(Opcodes.ICONST_1));
                    ((JumpInsnNode) n1).setOpcode(Opcodes.IF_ICMPNE);
                    f0++;
                } else if (n1.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                        mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                        f1++;
                    }
                }
            }
        }
        if (f0 != expectZero || f1 != expectOne) {
            throw new IllegalStateException(mn.name + ": expected zero=" + expectZero + " one=" + expectOne
                    + ", got zero=" + f0 + " one=" + f1);
        }
    }

    static void wrapMouseEventButton(ClassNode cn, MethodNode mn, int expectedCalls) {
        addSdlHelper(cn);
        int found = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals(MOUSE_EVT) && mi.name.equals("button") && mi.desc.equals("()I")) {
                    mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, SDL_HELPER, "(I)I", false));
                    found++;
                }
            }
        }
        if (found != expectedCalls) {
            throw new IllegalStateException(cn.name + "." + mn.name + ": expected " + expectedCalls
                    + " MouseButtonEvent.button() calls, got " + found);
        }
    }

    static boolean patchClass(ClassNode cn) {
        if (hasMethod(cn, MARKER, "()V")) return false;
        switch (cn.name) {
            case "me/desht/pneumaticcraft/client/gui/ProgrammerScreen": {
                MethodNode mn = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                // Local 7 holds event.button(); verify it is stored directly from MouseButtonEvent.button()I
                boolean sawButtonStore = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                        MethodInsnNode mi = (MethodInsnNode) n;
                        if (mi.owner.equals(MOUSE_EVT) && mi.name.equals("button") && mi.desc.equals("()I")) {
                            AbstractInsnNode st = nextReal(mi);
                            if (st != null && st.getOpcode() == Opcodes.ISTORE && ((VarInsnNode) st).var == 7) {
                                sawButtonStore = true;
                                break;
                            }
                        }
                    }
                }
                if (!sawButtonStore) throw new IllegalStateException("ProgrammerScreen.mouseClicked: local 7 not button()");
                patchLocalZeroAndOneToOneAndThree(mn, 7, 1, 1);
                addMarker(cn);
                return true;
            }
            case "me/desht/pneumaticcraft/client/gui/ProgrammerWidgetAreaRenderer": {
                MethodNode mn = reqMethod(cn, "mouseDragged", "(DDIDD)Z");
                patchLocalZeroAndOneToOneAndThree(mn, 5, 1, 0);
                addMarker(cn);
                return true;
            }
            case "me/desht/pneumaticcraft/client/gui/pneumatic_armor/options/DroneDebuggerOptions": {
                MethodNode mn = reqMethod(cn, "mouseClicked", "(DDI)Z");
                patchLocalZeroAndOneToOneAndThree(mn, 5, 1, 1);
                addMarker(cn);
                return true;
            }
            case "me/desht/pneumaticcraft/client/gui/widget/WidgetKeybindCheckBox": {
                MethodNode noArg = reqMethod(cn, "handleClick", "()Z");
                int replaced = 0;
                for (AbstractInsnNode n = noArg.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ICONST_0) {
                        AbstractInsnNode nx = nextReal(n);
                        if (nx instanceof MethodInsnNode mi && mi.name.equals("handleClick") && mi.desc.equals("(DDI)Z")) {
                            noArg.instructions.set(n, new InsnNode(Opcodes.ICONST_1));
                            replaced++;
                        }
                    }
                }
                if (replaced != 1) throw new IllegalStateException("WidgetKeybindCheckBox.handleClick(): expected 1 iconst_0, got " + replaced);
                MethodNode mn = reqMethod(cn, "handleClick", "(DDI)Z");
                patchLocalZeroAndOneToOneAndThree(mn, 5, 1, 1);
                addMarker(cn);
                return true;
            }
            case "me/desht/pneumaticcraft/client/gui/AmadronScreen$WidgetAmadronOfferAdjustable": {
                MethodNode mn = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                wrapMouseEventButton(cn, mn, 1);
                addMarker(cn);
                return true;
            }
            case "ca/teamdman/sfm/client/screen/SFMCommandPaletteScreen": {
                wrapMouseEventButton(cn, reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 1);
                wrapMouseEventButton(cn, reqMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"), 1);
                wrapMouseEventButton(cn, reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z"), 1);
                addMarker(cn);
                return true;
            }
            case "ca/teamdman/sfm/client/screen/file_explorer/SFMFileExplorerScreen": {
                wrapMouseEventButton(cn, reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 1);
                addMarker(cn);
                return true;
            }
            case "ca/teamdman/sfm/client/screen/item_picker/SFMItemPickerScreen": {
                wrapMouseEventButton(cn, reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 1);
                addMarker(cn);
                return true;
            }
            case "ca/teamdman/sfm/client/screen/workspace/SFMScreenMultiplexer": {
                wrapMouseEventButton(cn, reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z"), 1);
                wrapMouseEventButton(cn, reqMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z"), 1);
                wrapMouseEventButton(cn, reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z"), 1);
                addMarker(cn);
                return true;
            }
            case "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$DelegatingFilterInventory": {
                MethodNode mn = reqMethod(cn, "canInsert", "(Lnet/neoforged/neoforge/transfer/item/ItemResource;I)Z");
                LabelNode loopHead = null;
                LabelNode loopEnd = null;
                JumpInsnNode badJump = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && mi.owner.equals("java/util/Iterator")
                            && mi.name.equals("hasNext")
                            && mi.desc.equals("()Z")) {
                        AbstractInsnNode prev = n.getPrevious();
                        while (prev != null && !(prev instanceof LabelNode)) {
                            prev = prev.getPrevious();
                        }
                        if (prev instanceof LabelNode ln) loopHead = ln;
                        AbstractInsnNode nx = nextReal(mi);
                        if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                            loopEnd = ji.label;
                        }
                    }
                    if (n instanceof MethodInsnNode mi
                            && mi.owner.equals("net/minecraft/core/component/DataComponentPatch")
                            && mi.name.equals("equals")) {
                        // Pattern: ISTORE k; ILOAD k; IFNE cont; GOTO <loopEnd>
                        AbstractInsnNode c1 = nextReal(mi);
                        AbstractInsnNode c2 = c1 != null ? nextReal(c1) : null;
                        AbstractInsnNode c3 = c2 != null ? nextReal(c2) : null;
                        AbstractInsnNode c4 = c3 != null ? nextReal(c3) : null;
                        if (c1 != null && c1.getOpcode() == Opcodes.ISTORE
                                && c2 != null && c2.getOpcode() == Opcodes.ILOAD
                                && c3 != null && c3.getOpcode() == Opcodes.IFNE
                                && c4 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                            badJump = ji;
                        }
                    }
                }
                if (loopHead == null || loopEnd == null || badJump == null) {
                    throw new IllegalStateException("ItemFilterBlockEntity.canInsert: pattern not found loopHead="
                            + loopHead + " loopEnd=" + loopEnd + " badJump=" + badJump);
                }
                if (badJump.label != loopEnd) {
                    throw new IllegalStateException("ItemFilterBlockEntity.canInsert: GOTO does not target loopEnd");
                }
                badJump.label = loopHead;
                addMarker(cn);
                return true;
            }
            case "dev/compactmods/machines/room/upgrade/example/TreeCutterUpgradeComponent": {
                MethodNode mn = reqMethod(cn, "onTick", "(Ldev/compactmods/machines/api/room/upgrade/RoomUpgradeInstance;)V");
                int patched = 0;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && mi.name.equals("getInventories")
                            && mi.owner.equals(cn.name)) {
                        // Walk forward to List.isEmpty() -> IFEQ -> RETURN
                        AbstractInsnNode cur = n;
                        for (int step = 0; step < 10 && cur != null; step++) {
                            cur = nextReal(cur);
                            if (cur instanceof MethodInsnNode m2
                                    && m2.owner.equals("java/util/List")
                                    && m2.name.equals("isEmpty")) {
                                AbstractInsnNode j = nextReal(m2);
                                AbstractInsnNode ret = j != null ? nextReal(j) : null;
                                if (j instanceof JumpInsnNode && j.getOpcode() == Opcodes.IFEQ
                                        && ret != null && ret.getOpcode() == Opcodes.RETURN) {
                                    InsnList ins = new InsnList();
                                    ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                                    ins.add(new IntInsnNode(Opcodes.BIPUSH, 40));
                                    ins.add(new FieldInsnNode(Opcodes.PUTFIELD, CM_DATA, "cooldown", "I"));
                                    mn.instructions.insertBefore(ret, ins);
                                    patched++;
                                    break;
                                }
                            }
                        }
                    }
                }
                if (patched != 1) {
                    throw new IllegalStateException("TreeCutterUpgradeComponent.onTick: expected 1 empty-inv return, got " + patched);
                }
                addMarker(cn);
                return true;
            }
            default:
                throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
    }

    static void verifyClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cn.accept(cca);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path file = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(file);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        if (mode.equals("check")) {
            if (hasMethod(cn, MARKER, "()V")) {
                System.out.println("PATCHED " + cn.name);
                return;
            }
            // Validate target is still patchable (throws for unexpected/negative probe class)
            boolean ok = patchClass(cn);
            if (!ok) throw new IllegalStateException("Check unexpected false on " + cn.name);
            System.out.println("UNPATCHED " + cn.name);
            return;
        }
        if (mode.equals("apply")) {
            boolean changed = patchClass(cn);
            if (!changed) {
                System.out.println("ALREADY_PATCHED " + cn.name);
                return;
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out);
            Files.write(file, out);
            System.out.println("MODIFIED " + cn.name);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""


def detect_mod_key(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    for key, targets in MOD_TARGETS.items():
        if all(t in names for t in targets):
            return key
    raise RuntimeError(f"Could not detect Slice 19 mod in JAR: {jar_path}")


def compile_helper(wd: Path, asm_cp: str, javac_bin: str) -> None:
    src = wd / "PatchSlice19.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run(
        [javac_bin, "-cp", asm_cp, "-d", str(wd), str(src)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, java_bin: str, mode: str, class_file: Path) -> str:
    cp = f"{wd}{os.pathsep}{asm_cp}"
    res = subprocess.run(
        [java_bin, "-cp", cp, "PatchSlice19", mode, str(class_file)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchSlice19 {mode} failed on {class_file.name}:\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        dups = len(names) - len(set(names))
        bad_jij = [
            i.filename for i in infos
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        bad_crc = zf.testzip()
    return bad_crc, dups, bad_jij


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix="v25s19_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                    dt = FIXED_ZIP_TIME
                else:
                    data = zin.read(info.filename)
                    dt = info.date_time
                out_zi = zipfile.ZipInfo(info.filename, date_time=dt)
                out_zi.external_attr = info.external_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = info.compress_type
                zout.writestr(out_zi, data)
        bad_crc, dups, bad_jij = verify_jar_integrity(tmp_path)
        if bad_crc is not None or dups != 0 or bad_jij:
            raise RuntimeError(f"Corrupt output JAR: crc={bad_crc} dups={dups} bad_jij={bad_jij}")
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def check_jar(jar_path: Path, wd: Path, asm_cp: str, java_bin: str) -> str:
    mod_key = detect_mod_key(jar_path)
    targets = MOD_TARGETS[mod_key]
    states = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for t in targets:
            cf = wd / f"{mod_key}_{t.replace('/', '_')}"
            cf.write_bytes(zf.read(t))
            out = run_helper(wd, asm_cp, java_bin, "check", cf)
            states.append(out.split()[0])
    if all(s == "PATCHED" for s in states):
        return "PATCHED"
    if all(s == "UNPATCHED" for s in states):
        return "UNPATCHED"
    return f"PARTIAL({dict(zip(targets, states))})"


def apply_jar(jar_path: Path, wd: Path, asm_cp: str, java_bin: str) -> str:
    mod_key = detect_mod_key(jar_path)
    targets = MOD_TARGETS[mod_key]
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for t in targets:
            cf = wd / f"{mod_key}_{t.replace('/', '_')}"
            cf.write_bytes(zf.read(t))
            out = run_helper(wd, asm_cp, java_bin, "apply", cf)
            if out.startswith("MODIFIED"):
                replacements[t] = cf.read_bytes()
    if not replacements:
        return "ALREADY_PATCHED"
    rewrite_jar(jar_path, replacements)
    return f"MODIFIED({len(replacements)})"


def self_test(jar_path: Path) -> int:
    asm_cp = find_asm_classpath()
    javac_bin, java_bin = find_java_tools()
    mod_key = detect_mod_key(jar_path)
    with tempfile.TemporaryDirectory(prefix="v25s19_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp, javac_bin)
        j1, j2 = wd / "a.jar", wd / "b.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        r1 = apply_jar(j1, wd, asm_cp, java_bin)
        h1 = sha256_file(j1)
        r2 = apply_jar(j1, wd, asm_cp, java_bin)
        h1b = sha256_file(j1)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h1b)

        apply_jar(j2, wd, asm_cp, java_bin)
        h2 = sha256_file(j2)
        det = (h1 == h2)

        st = check_jar(j1, wd, asm_cp, java_bin)
        bad_crc, dups, bad_jij = verify_jar_integrity(j1)

        neg_probe = MOD_NEG_PROBES[mod_key]
        neg = False
        with zipfile.ZipFile(jar_path, "r") as zf:
            nf = wd / "neg.class"
            nf.write_bytes(zf.read(neg_probe))
        try:
            run_helper(wd, asm_cp, java_bin, "check", nf)
        except RuntimeError:
            neg = True

        ok = idem and det and neg and st == "PATCHED" and bad_crc is None and dups == 0 and not bad_jij
        print(
            f"SELF_TEST [{mod_key}] {jar_path.name}: r1={r1} check={st} "
            f"IDEM={idem} DET={det} NEG={neg} testzip={bad_crc} dups={dups} bad_jij={bad_jij} "
            f"sha256={h1[:12]} ok={ok}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", dest="jars", action="append", type=Path, default=None)
    ap.add_argument("pos_jars", nargs="*", type=Path)
    args = ap.parse_args()

    jars: list[Path] = []
    if args.jars:
        jars.extend(args.jars)
    if args.pos_jars:
        jars.extend(args.pos_jars)
    if not jars:
        jars = list(DEFAULT_JARS.values())

    for jp in jars:
        if not jp.exists():
            print(f"ERROR: JAR not found: {jp}", file=sys.stderr)
            return 2

    if args.self_test:
        rc = 0
        for jp in jars:
            rc |= self_test(jp)
        return rc

    asm_cp = find_asm_classpath()
    javac_bin, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="v25s19_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp, javac_bin)
        rc = 0
        for jp in jars:
            if args.check:
                st = check_jar(jp, wd, asm_cp, java_bin)
                print(f"CHECK {jp.name}: {st}")
                if st != "PATCHED":
                    rc = 1
            else:
                res = apply_jar(jp, wd, asm_cp, java_bin)
                print(f"APPLY {jp.name}: {res} sha256={sha256_file(jp)}")
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
