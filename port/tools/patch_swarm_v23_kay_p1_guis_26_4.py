#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + asset patcher for #2808 P1 GUI bugs caught on kay:

1. Draconic-Suite-26.4.jar (--target draconic):
   `codechicken.lib.gui.modular.elements.GuiSlots.<clinit>` still loads vanilla empty
   armor/offhand slot icons from `AtlasIds.BLOCKS` (`item/empty_armor_slot_*`), which
   were moved to `AtlasIds.GUI` (`container/slot/{helmet,chestplate,leggings,boots,shield}`)
   in MC 26.4, causing 5 `missingno` squares in `FusionCraftingCoreGui$Screen`.

2. Darkhax-Suite-26.4.jar (--target botanypots):
   - `BotanyPotMenu.<clinit>` references `minecraft:item/empty_slot_hoe` -> updated to
     MC 26.4's `minecraft:container/slot/hoe`.
   - Copies `assets/botanypots/textures/item/empty_slot_{soil,seed}.png` into
     `assets/botanypots/textures/gui/sprites/item/empty_slot_{soil,seed}.png` so
     `Slot.getNoItemIcon()` resolves on the MC 26.4 GUI sprite atlas.

3. AdAstra-Suite-26.4.jar (--target adastra):
   `AbstractContainerScreenMixin` targeted 1.21's removed `renderSlot` (`require = 0`),
   so `MachineScreen.adastra$renderPreSlot` never ran and player inventory + machine
   slot backgrounds were completely missing (flat grey). Adds
   `MachineScreen.oalgo$renderSlotBackgrounds(GuiGraphicsExtractor)` and invokes it at
   the end of `MachineScreen.renderBg(...)` to draw all active `InventorySlot` and
   `ImageSlot` boxes at `(leftPos + slot.x - 1, topPos + slot.y - 1)`.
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

DEFAULT_DRACONIC_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Draconic-Suite-26.4.jar")
DEFAULT_DARKHAX_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v3\Darkhax-Suite-26.4.jar")
DEFAULT_ADASTRA_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")

DR_CLASS = "codechicken/lib/gui/modular/elements/GuiSlots.class"
BP_CLASS = "net/darkhax/botanypots/common/impl/block/menu/BotanyPotMenu.class"
AA_CLASS = "earth/terrarium/adastra/client/screens/base/MachineScreen.class"

BP_SPRITE_COPIES: list[tuple[str, str]] = [
    (
        "assets/botanypots/textures/item/empty_slot_soil.png",
        "assets/botanypots/textures/gui/sprites/item/empty_slot_soil.png",
    ),
    (
        "assets/botanypots/textures/item/empty_slot_seed.png",
        "assets/botanypots/textures/gui/sprites/item/empty_slot_seed.png",
    ),
]

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchKayP1Guis {
    private static final Map<String, String> DR_MAP = Map.of(
        "item/empty_armor_slot_helmet", "container/slot/helmet",
        "item/empty_armor_slot_chestplate", "container/slot/chestplate",
        "item/empty_armor_slot_leggings", "container/slot/leggings",
        "item/empty_armor_slot_boots", "container/slot/boots",
        "item/empty_armor_slot_shield", "container/slot/shield"
    );

    private static int handleDraconic(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            System.err.println("DR_MISSING_CLINIT");
            return 2;
        }

        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if (DR_MAP.containsKey(s)) {
                    unpatched++;
                    if ("apply".equals(mode)) {
                        ldc.cst = DR_MAP.get(s);
                        AbstractInsnNode prev = n.getPrevious();
                        if (prev instanceof FieldInsnNode fi
                                && fi.getOpcode() == Opcodes.GETSTATIC
                                && "net/minecraft/data/AtlasIds".equals(fi.owner)
                                && "BLOCKS".equals(fi.name)) {
                            fi.name = "GUI";
                        }
                    }
                } else if (DR_MAP.containsValue(s)) {
                    AbstractInsnNode prev = n.getPrevious();
                    if (prev instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && "net/minecraft/data/AtlasIds".equals(fi.owner)
                            && "GUI".equals(fi.name)) {
                        patched++;
                    }
                }
            }
        }

        if (unpatched == 0 && patched == 0) {
            System.err.println("DR_PATTERN_NOT_FOUND");
            return 2;
        }
        if ("check".equals(mode)) {
            if (unpatched == 0 && patched == 5) {
                System.out.println("ALREADY_PATCHED GuiSlots (5/5)");
                return 0;
            }
            System.out.println("NEEDS_PATCH GuiSlots unpatched=" + unpatched + " patched=" + patched);
            return 1;
        }
        if (unpatched == 0 && patched == 5) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED GuiSlots");
            return 0;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED GuiSlots sites=" + unpatched);
        return 0;
    }

    private static int handleBotanyPots(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            System.err.println("BP_MISSING_CLINIT");
            return 2;
        }

        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if ("item/empty_slot_hoe".equals(s)) {
                    unpatched++;
                    if ("apply".equals(mode)) {
                        ldc.cst = "container/slot/hoe";
                    }
                } else if ("container/slot/hoe".equals(s)) {
                    patched++;
                }
            }
        }

        if (unpatched == 0 && patched == 0) {
            System.err.println("BP_PATTERN_NOT_FOUND");
            return 2;
        }
        if ("check".equals(mode)) {
            if (unpatched == 0 && patched > 0) {
                System.out.println("ALREADY_PATCHED BotanyPotMenu");
                return 0;
            }
            System.out.println("NEEDS_PATCH BotanyPotMenu");
            return 1;
        }
        if (unpatched == 0 && patched > 0) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED BotanyPotMenu");
            return 0;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED BotanyPotMenu");
        return 0;
    }

    private static int handleAdAstra(String mode, Path inPath, Path outPath) throws Exception {
        final String OWNER = "earth/terrarium/adastra/client/screens/base/MachineScreen";
        final String HELPER = "oalgo$renderSlotBackgrounds";
        final String HELPER_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";
        final String RENDER_BG_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;FII)V";

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode renderBg = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("renderBg".equals(mn.name) && RENDER_BG_DESC.equals(mn.desc)) {
                renderBg = mn;
            }
            if (HELPER.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            }
        }
        if (renderBg == null) {
            System.err.println("AA_MISSING_RENDER_BG");
            return 2;
        }

        boolean callsHelper = false;
        for (AbstractInsnNode n = renderBg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && OWNER.equals(mi.owner) && HELPER.equals(mi.name)) {
                callsHelper = true;
                break;
            }
        }

        if ("check".equals(mode)) {
            if (hasHelper && callsHelper) {
                System.out.println("ALREADY_PATCHED MachineScreen.renderBg");
                return 0;
            }
            System.out.println("NEEDS_PATCH MachineScreen.renderBg");
            return 1;
        }

        if (hasHelper && callsHelper) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED MachineScreen.renderBg");
            return 0;
        }

        // Inject `this.oalgo$renderSlotBackgrounds(graphics);` before every RETURN in renderBg
        if (!callsHelper) {
            List<AbstractInsnNode> returns = new ArrayList<>();
            for (AbstractInsnNode n = renderBg.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    returns.add(n);
                }
            }
            for (AbstractInsnNode ret : returns) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, HELPER, HELPER_DESC, false));
                renderBg.instructions.insertBefore(ret, call);
            }
        }

        // Add private void oalgo$renderSlotBackgrounds(GuiGraphicsExtractor graphics)
        if (!hasHelper) {
            MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE, HELPER, HELPER_DESC, null, null);
            InsnList il = hm.instructions;

            LabelNode lblLoop = new LabelNode();
            LabelNode lblEnd = new LabelNode();
            LabelNode lblCheckImage = new LabelNode();
            LabelNode lblBlit = new LabelNode();

            Object[] localsLoop = new Object[] {
                OWNER,
                "net/minecraft/client/gui/GuiGraphicsExtractor",
                "java/util/Iterator"
            };
            Object[] localsSlot = new Object[] {
                OWNER,
                "net/minecraft/client/gui/GuiGraphicsExtractor",
                "java/util/Iterator",
                "net/minecraft/world/inventory/Slot",
                "net/minecraft/resources/Identifier"
            };

            // Iterator it = this.menu.slots.iterator();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "menu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/AbstractContainerMenu", "slots", "Lnet/minecraft/core/NonNullList;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // lblLoop:
            il.add(lblLoop);
            il.add(new FrameNode(Opcodes.F_FULL, localsLoop.length, localsLoop, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblEnd));

            // Slot slot = (Slot) it.next();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/inventory/Slot"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            // Identifier tex = null;
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            // if (slot.isActive() && slot instanceof InventorySlot) tex = this.slotTexture;
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "isActive", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblCheckImage));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "earth/terrarium/adastra/common/menus/slots/InventorySlot"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblCheckImage));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "slotTexture", "Lnet/minecraft/resources/Identifier;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new JumpInsnNode(Opcodes.GOTO, lblBlit));

            // lblCheckImage: else if (slot.isActive() && slot instanceof ImageSlot is) tex = is.getSlotTexture();
            il.add(lblCheckImage);
            il.add(new FrameNode(Opcodes.F_FULL, localsSlot.length, localsSlot, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "isActive", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblBlit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "earth/terrarium/adastra/common/menus/slots/ImageSlot"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblBlit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "earth/terrarium/adastra/common/menus/slots/ImageSlot"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/common/menus/slots/ImageSlot", "getSlotTexture", "()Lnet/minecraft/resources/Identifier;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            // lblBlit: if (tex != null) Pass37ClientCompat.blit(graphics, tex, leftPos + slot.x - 1, topPos + slot.y - 1, 0f, 0f, 18, 18, 18, 18);
            il.add(lblBlit);
            il.add(new FrameNode(Opcodes.F_FULL, localsSlot.length, localsSlot, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lblLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "leftPos", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/Slot", "x", "I"));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "topPos", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/Slot", "y", "I"));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "earth/terrarium/adastra/client/compat264/Pass37ClientCompat",
                "blit",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/resources/Identifier;IIFFIIII)V",
                false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lblLoop));

            // lblEnd: return;
            il.add(lblEnd);
            il.add(new FrameNode(Opcodes.F_FULL, localsLoop.length, localsLoop, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            cn.methods.add(hm);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED MachineScreen.renderBg");
        return 0;
    }

    public static void main(String[] args) throws Exception {
        String which = args[0];
        String mode = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        int rc = switch (which) {
            case "draconic" -> handleDraconic(mode, inPath, outPath);
            case "botanypots" -> handleBotanyPots(mode, inPath, outPath);
            case "adastra" -> handleAdAstra(mode, inPath, outPath);
            default -> 2;
        };
        System.exit(rc);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            existing: set[str] = set()
            for info in zin.infolist():
                existing.add(info.filename)
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
            for name in sorted(additions):
                if name in existing:
                    continue
                ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, cp: str) -> None:
    javac = find_jdk_tool("javac")
    src = td_path / "PatchKayP1Guis.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr)


def run_asm(td_path: Path, cp: str, which: str, mode: str, raw: bytes) -> tuple[int, bytes]:
    java = find_jdk_tool("java")
    in_file = td_path / f"{which}_in.class"
    out_file = td_path / f"{which}_out.class"
    in_file.write_bytes(raw)
    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchKayP1Guis", which, mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (res.stdout or res.stderr).strip()
    if msg:
        print(f"[{which}] {msg}")
    if res.returncode != 0:
        return res.returncode, raw
    return 0, out_file.read_bytes() if mode == "apply" else raw


def handle_draconic(jar_path: Path, apply_mode: bool, td_path: Path, cp: str) -> int:
    if not jar_path.is_file():
        print(f"[draconic] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if DR_CLASS not in z.namelist():
            print(f"[draconic] ERROR: missing {DR_CLASS}", file=sys.stderr)
            return 2
        raw = z.read(DR_CLASS)
    rc, new_bytes = run_asm(td_path, cp, "draconic", "apply" if apply_mode else "check", raw)
    if rc == 0 and apply_mode and new_bytes != raw:
        rewrite_jar(jar_path, {DR_CLASS: new_bytes}, {})
        print(f"[draconic] WROTE {DR_CLASS} -> {jar_path}")
    return rc


def handle_botanypots(jar_path: Path, apply_mode: bool, td_path: Path, cp: str) -> int:
    if not jar_path.is_file():
        print(f"[botanypots] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if BP_CLASS not in names:
            print(f"[botanypots] ERROR: missing {BP_CLASS}", file=sys.stderr)
            return 2
        for src, _ in BP_SPRITE_COPIES:
            if src not in names:
                print(f"[botanypots] ERROR: missing source sprite {src}", file=sys.stderr)
                return 2
        raw = z.read(BP_CLASS)
        additions: dict[str, bytes] = {}
        replacements: dict[str, bytes] = {}
        for src, dst in BP_SPRITE_COPIES:
            src_bytes = z.read(src)
            if dst not in names:
                additions[dst] = src_bytes
            elif z.read(dst) != src_bytes:
                replacements[dst] = src_bytes

    rc, new_bytes = run_asm(td_path, cp, "botanypots", "apply" if apply_mode else "check", raw)
    if rc == 2:
        return 2

    if not apply_mode:
        if rc == 0 and not additions and not replacements:
            print("[botanypots] OK: menu + 2 GUI slot sprites already patched")
            return 0
        print(f"[botanypots] NEEDS_PATCH: class_rc={rc} sprites_missing={len(additions)} sprites_mismatch={len(replacements)}")
        return 1

    if new_bytes != raw:
        replacements[BP_CLASS] = new_bytes
    if replacements or additions:
        rewrite_jar(jar_path, replacements, additions)
        print(f"[botanypots] WROTE repl={len(replacements)} add={len(additions)} -> {jar_path}")
    return 0


def handle_adastra(jar_path: Path, apply_mode: bool, td_path: Path, cp: str) -> int:
    if not jar_path.is_file():
        print(f"[adastra] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if AA_CLASS not in z.namelist():
            print(f"[adastra] ERROR: missing {AA_CLASS}", file=sys.stderr)
            return 2
        raw = z.read(AA_CLASS)
    rc, new_bytes = run_asm(td_path, cp, "adastra", "apply" if apply_mode else "check", raw)
    if rc == 0 and apply_mode and new_bytes != raw:
        rewrite_jar(jar_path, {AA_CLASS: new_bytes}, {})
        print(f"[adastra] WROTE {AA_CLASS} -> {jar_path}")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--target", choices=("all", "draconic", "botanypots", "adastra"), default="all")
    ap.add_argument("--draconic-jar", type=Path, default=DEFAULT_DRACONIC_JAR)
    ap.add_argument("--darkhax-jar", type=Path, default=DEFAULT_DARKHAX_JAR)
    ap.add_argument("--adastra-jar", type=Path, default=DEFAULT_ADASTRA_JAR)
    args = ap.parse_args()

    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="kay_p1_guis_") as td:
        td_path = Path(td)
        compile_helper(td_path, cp)
        rc = 0
        if args.target in ("all", "draconic"):
            rc = max(rc, handle_draconic(args.draconic_jar, args.apply, td_path, cp))
        if args.target in ("all", "botanypots"):
            rc = max(rc, handle_botanypots(args.darkhax_jar, args.apply, td_path, cp))
        if args.target in ("all", "adastra"):
            rc = max(rc, handle_adastra(args.adastra_jar, args.apply, td_path, cp))
        return rc


if __name__ == "__main__":
    sys.exit(main())
