#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for #2802 Render-thread FPS hotspots (#2799 JFR #01 leaf):

1. AE2-Suite-26.4.jar (--target ae2):
   `com.lhy.wcwt.helpers.WcwtToolkitHand.isOverrideActive(Player)` previously called
   `isUnreadyOrSpectator(player)` -> `player.isSpectator()` (PlayerInfo map lookup)
   on EVERY `Inventory.getSelectedItem()` call even when the player has no WCWT toolkit
   active. Reorders the check to short-circuit immediately on `player == null`,
   `!player.hasData(ModAttachments.TOOLKIT_STATE)`, and `!isToolkitSelected(player)`
   before ever calling `isUnreadyOrSpectator(player)`.

2. BetterCombat-Suite-26.4.jar (--target bettercombat):
   - `net.bettercombat.mixin.player.LivingEntityMixin.getEquippedStack_Pre(EquipmentSlot, CIR)`:
     Previously fetched mainhand (`getSelectedItem()` -> triggering WCWT!), offhand, and
     ran TWO `WeaponRegistry.getAttributes(...)` lookups BEFORE checking
     `slot == EquipmentSlot.OFFHAND` at offset 89. Inserts an immediate
     `if (slot != EquipmentSlot.OFFHAND) return;` guard at offset 0 (~85% call reduction).
   - `net.bettercombat.logic.WeaponRegistry.getAttributes(ItemStack)`:
     Adds an immediate `if (stack.isEmpty()) return null;` fast-path so empty hands never
     touch `DataComponents`, `BuiltInRegistries.ITEM.getKey`, or `HashMap.get`.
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

DEFAULT_AE2_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AE2-Suite-26.4.jar")
DEFAULT_BC_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\BetterCombat-Suite-26.4.jar")

AE2_CLASS = "com/lhy/wcwt/helpers/WcwtToolkitHand.class"
BC_MIXIN_CLASS = "net/bettercombat/mixin/player/LivingEntityMixin.class"
BC_REG_CLASS = "net/bettercombat/logic/WeaponRegistry.class"

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchWcwtBetterCombat {
    private static AbstractInsnNode firstReal(InsnList il) {
        for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static int handleAe2(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("isOverrideActive".equals(mn.name)
                    && "(Lnet/minecraft/world/entity/player/Player;)Z".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("AE2_MISSING_METHOD isOverrideActive");
            return 2;
        }

        boolean hasHasData = false;
        boolean hasUnready = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ("hasData".equals(mi.name) && "(Ljava/util/function/Supplier;)Z".equals(mi.desc)) {
                    hasHasData = true;
                }
                if ("isUnreadyOrSpectator".equals(mi.name)) {
                    hasUnready = true;
                }
            }
        }
        if (!hasUnready) {
            System.err.println("AE2_PATTERN_NOT_FOUND");
            return 2;
        }

        if ("check".equals(mode)) {
            if (hasHasData) {
                System.out.println("ALREADY_PATCHED WcwtToolkitHand.isOverrideActive");
                return 0;
            }
            System.out.println("NEEDS_PATCH WcwtToolkitHand.isOverrideActive");
            return 1;
        }

        if (hasHasData) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED WcwtToolkitHand.isOverrideActive");
            return 0;
        }

        target.instructions.clear();
        if (target.tryCatchBlocks != null) target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();

        LabelNode lblFalse = new LabelNode();
        Object[] locals1 = new Object[] { "net/minecraft/world/entity/player/Player" };
        InsnList il = target.instructions;

        // if (player == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        // if (!player.hasData(ModAttachments.TOOLKIT_STATE)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/lhy/wcwt/init/ModAttachments", "TOOLKIT_STATE", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "hasData", "(Ljava/util/function/Supplier;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
        // if (!WcwtToolkitHotbarState.isToolkitSelected(player)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/lhy/wcwt/helpers/WcwtToolkitHotbarState", "isToolkitSelected", "(Lnet/minecraft/world/entity/player/Player;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lblFalse));
        // if (player.containerMenu == null || player.containerMenu != player.inventoryMenu) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lblFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player", "inventoryMenu", "Lnet/minecraft/world/inventory/InventoryMenu;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lblFalse));
        // if (isUnreadyOrSpectator(player)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/lhy/wcwt/helpers/WcwtToolkitHand", "isUnreadyOrSpectator", "(Lnet/minecraft/world/entity/player/Player;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lblFalse));
        // return true;
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        // lblFalse: return false;
        il.add(lblFalse);
        il.add(new FrameNode(Opcodes.F_FULL, locals1.length, locals1, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED WcwtToolkitHand.isOverrideActive");
        return 0;
    }

    private static int handleBcMixin(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("getEquippedStack_Pre".equals(mn.name)
                    && "(Lnet/minecraft/world/entity/EquipmentSlot;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("BC_MIXIN_MISSING_METHOD getEquippedStack_Pre");
            return 2;
        }

        AbstractInsnNode first = firstReal(target.instructions);
        if (first == null) {
            System.err.println("BC_MIXIN_EMPTY");
            return 2;
        }

        // Patched pattern at entry: aload 1; getstatic EquipmentSlot.OFFHAND; if_acmpeq ...; return
        boolean alreadyPatched = false;
        if (first instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
            AbstractInsnNode n2 = nextReal(v.getNext());
            AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
            AbstractInsnNode n4 = n3 != null ? nextReal(n3.getNext()) : null;
            if (n2 instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/entity/EquipmentSlot".equals(fi.owner)
                    && "OFFHAND".equals(fi.name)
                    && n3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ
                    && n4 != null && n4.getOpcode() == Opcodes.RETURN) {
                alreadyPatched = true;
            }
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED LivingEntityMixin.getEquippedStack_Pre");
                return 0;
            }
            System.out.println("NEEDS_PATCH LivingEntityMixin.getEquippedStack_Pre");
            return 1;
        }

        if (alreadyPatched) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED LivingEntityMixin.getEquippedStack_Pre");
            return 0;
        }

        LabelNode lblCont = new LabelNode();
        Object[] locals3 = new Object[] {
            "net/bettercombat/mixin/player/LivingEntityMixin",
            "net/minecraft/world/entity/EquipmentSlot",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        };
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
        prefix.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "OFFHAND", "Lnet/minecraft/world/entity/EquipmentSlot;"));
        prefix.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lblCont));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lblCont);
        prefix.add(new FrameNode(Opcodes.F_FULL, locals3.length, locals3, 0, new Object[0]));

        target.instructions.insertBefore(target.instructions.getFirst(), prefix);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED LivingEntityMixin.getEquippedStack_Pre");
        return 0;
    }

    private static int handleBcReg(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("getAttributes".equals(mn.name)
                    && "(Lnet/minecraft/world/item/ItemStack;)Lnet/bettercombat/api/WeaponAttributes;".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("BC_REG_MISSING_METHOD getAttributes");
            return 2;
        }

        boolean alreadyPatched = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "isEmpty".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                alreadyPatched = true;
                break;
            }
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED WeaponRegistry.getAttributes");
                return 0;
            }
            System.out.println("NEEDS_PATCH WeaponRegistry.getAttributes");
            return 1;
        }

        if (alreadyPatched) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED WeaponRegistry.getAttributes");
            return 0;
        }

        // Insert at entry: if (stack == null || stack.isEmpty()) return null;
        LabelNode lblNull = new LabelNode();
        LabelNode lblCont = new LabelNode();
        Object[] locals1 = new Object[] { "net/minecraft/world/item/ItemStack" };
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new JumpInsnNode(Opcodes.IFNULL, lblNull));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lblCont));
        prefix.add(lblNull);
        prefix.add(new FrameNode(Opcodes.F_FULL, locals1.length, locals1, 0, new Object[0]));
        prefix.add(new InsnNode(Opcodes.ACONST_NULL));
        prefix.add(new InsnNode(Opcodes.ARETURN));
        prefix.add(lblCont);
        prefix.add(new FrameNode(Opcodes.F_FULL, locals1.length, locals1, 0, new Object[0]));

        target.instructions.insertBefore(target.instructions.getFirst(), prefix);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED WeaponRegistry.getAttributes");
        return 0;
    }

    public static void main(String[] args) throws Exception {
        String which = args[0];
        String mode = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;

        int rc = switch (which) {
            case "ae2" -> handleAe2(mode, inPath, outPath);
            case "bc_mixin" -> handleBcMixin(mode, inPath, outPath);
            case "bc_reg" -> handleBcReg(mode, inPath, outPath);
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


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, cp: str) -> None:
    javac = find_jdk_tool("javac")
    src_file = td_path / "PatchWcwtBetterCombat.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
    if c_res.returncode != 0:
        raise RuntimeError(c_res.stderr)


def run_class_patch(td_path: Path, cp: str, which: str, mode: str, raw: bytes) -> tuple[int, bytes]:
    java = find_jdk_tool("java")
    in_file = td_path / f"{which}_in.class"
    out_file = td_path / f"{which}_out.class"
    in_file.write_bytes(raw)
    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchWcwtBetterCombat", which, mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (res.stdout or res.stderr).strip()
    if msg:
        print(f"[{which}] {msg}")
    if res.returncode != 0:
        return res.returncode, raw
    return 0, out_file.read_bytes() if mode == "apply" else raw


def handle_ae2(jar_path: Path, apply_mode: bool, td_path: Path, cp: str) -> int:
    if not jar_path.is_file():
        print(f"[ae2] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if AE2_CLASS not in z.namelist():
            print(f"[ae2] ERROR: missing {AE2_CLASS}", file=sys.stderr)
            return 2
        raw = z.read(AE2_CLASS)
    rc, new_bytes = run_class_patch(td_path, cp, "ae2", "apply" if apply_mode else "check", raw)
    if rc == 0 and apply_mode and new_bytes != raw:
        rewrite_jar(jar_path, {AE2_CLASS: new_bytes})
        print(f"[ae2] WROTE {AE2_CLASS} -> {jar_path}")
    return rc


def handle_bettercombat(jar_path: Path, apply_mode: bool, td_path: Path, cp: str) -> int:
    if not jar_path.is_file():
        print(f"[bettercombat] ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if BC_MIXIN_CLASS not in names or BC_REG_CLASS not in names:
            print(f"[bettercombat] ERROR: missing target classes in {jar_path}", file=sys.stderr)
            return 2
        raw_mixin = z.read(BC_MIXIN_CLASS)
        raw_reg = z.read(BC_REG_CLASS)

    mode = "apply" if apply_mode else "check"
    rc1, new_mixin = run_class_patch(td_path, cp, "bc_mixin", mode, raw_mixin)
    rc2, new_reg = run_class_patch(td_path, cp, "bc_reg", mode, raw_reg)
    rc = max(rc1, rc2)
    if rc == 0 and apply_mode:
        repl: dict[str, bytes] = {}
        if new_mixin != raw_mixin:
            repl[BC_MIXIN_CLASS] = new_mixin
        if new_reg != raw_reg:
            repl[BC_REG_CLASS] = new_reg
        if repl:
            rewrite_jar(jar_path, repl)
            print(f"[bettercombat] WROTE {len(repl)} classes -> {jar_path}")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--target", choices=("all", "ae2", "bettercombat"), default="all")
    ap.add_argument("--ae2-jar", type=Path, default=DEFAULT_AE2_JAR)
    ap.add_argument("--bettercombat-jar", type=Path, default=DEFAULT_BC_JAR)
    args = ap.parse_args()

    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="wcwt_bc_") as td:
        td_path = Path(td)
        compile_helper(td_path, cp)
        rc = 0
        if args.target in ("all", "ae2"):
            rc = max(rc, handle_ae2(args.ae2_jar, args.apply, td_path, cp))
        if args.target in ("all", "bettercombat"):
            rc = max(rc, handle_bettercombat(args.bettercombat_jar, args.apply, td_path, cp))
        return rc


if __name__ == "__main__":
    sys.exit(main())
