#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave-6 patcher for core library suites (MC 26.4).

Fixes two confirmed off-thread ItemTooltipEvent / UI-race defects:

1. `Titanium-Suite-26.4.jar` :: `com/buuz135/functionalstorage/client/FunctionalStorageClient`:
   - `lambda$init$20(ItemTooltipEvent)Z` (filter predicate),
     `lambda$init$21(ItemTooltipEvent)V` (direction-upgrade tooltip consumer), and
     `lambda$init$22(ItemTooltipEvent)V` (creative-vending denylist consumer) read
     `Minecraft.getInstance().gui.screen()` with no `isSameThread()` guard. During
     creative search typing, `SessionSearchTrees.updateCreativeTooltips` dispatches
     `ItemTooltipEvent` on `ForkJoinPool` (`Worker-Main-*`), racing against screen
     open/close/menu state.
   - `lambda$init$20` and `lambda$init$22` double-read `mc.gui.screen()` and perform
     unchecked `(BasicAddonContainer) screen.getMenu()` casts.
   - `lambda$init$21` performs unconditional `BasicAddonScreen`, `BasicAddonContainer`,
     and `ControllableDrawerTile` casts (throwing NPE/CCE if screen state changes
     between predicate and consumer or off-thread) and calls `List.add(3, ...)` in all
     three facing branches without bounds checks (IOOBE if tooltip has < 3 lines).
   - Fix (StackMapFrame-safe): add `oalgo$isDrawerScreen(boolean)` (single-snapshot
     `isSameThread()` + `mc.gui != null` + safe `instanceof` checks) and
     `oalgo$safeAddAt(List, int, Object)`; route `lambda$init$20` through
     `oalgo$isDrawerScreen(true)`; rename `lambda$init$21` and `lambda$init$22`
     untouched to `private static synthetic oalgo$<name>Impl` with guarded thin wrappers
     (and rewrite the 3 `List.add(ILjava/lang/Object;)V` calls inside
     `oalgo$lambda$init$21Impl` to `oalgo$safeAddAt`).

2. `KubeJS-Suite-26.4.jar` :: `dev/latvian/mods/betteradvancedtooltips/BATClientEventHandler`:
   - `onItemTooltip(ItemTooltipEvent)V` reads `Minecraft.getInstance().level` twice
     (null check at bytecode 5, then `mc.level.registryAccess()` at bytecode 41) with
     no `isSameThread()` guard, and dispatches `ItemTagIconsEvent` on `NeoForge.EVENT_BUS`.
     Both `BATConfig.componentTooltip` and `BATConfig.tagTooltip` default to `true`.
     During disconnect/unload while `SessionSearchTrees.updateCreativeTooltips` runs
     off-thread with advanced tooltips enabled (F3+H), `mc.level` can become `null`
     between the check and dereference, throwing `NullPointerException`.
   - Fix (StackMapFrame-safe): rename `onItemTooltip` untouched to
     `private static synthetic oalgo$onItemTooltipImpl` and emit a thin wrapper that
     returns immediately when `mc == null || !mc.isSameThread()`.
     (`SessionSearchTrees` passes `TooltipFlag` without Alt/Shift held, so gating on
     the render thread preserves 100% of search indexing behavior.)

Usage:
  py -B port/tools/patch_w6_core_libs_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_w6_core_libs_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, is_signature_entry, verify_zip_integrity

TITANIUM_JAR = "Titanium-Suite-26.4.jar"
TITANIUM_CLASS = "com/buuz135/functionalstorage/client/FunctionalStorageClient.class"

KUBEJS_JAR = "KubeJS-Suite-26.4.jar"
KUBEJS_CLASS = "dev/latvian/mods/betteradvancedtooltips/BATClientEventHandler.class"

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchW6CoreLibs {
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String GUI = "net/minecraft/client/gui/Gui";
    static final String SCREEN = "net/minecraft/client/gui/screens/Screen";
    static final String MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    static final String EVENT = "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent";
    static final String EVENT_VOID = "(L" + EVENT + ";)V";
    static final String EVENT_BOOL = "(L" + EVENT + ";)Z";

    static final String FS_CLIENT = "com/buuz135/functionalstorage/client/FunctionalStorageClient";
    static final String BASIC_SCREEN = "com/hrznstudio/titanium/client/screen/container/BasicAddonScreen";
    static final String BASIC_CONTAINER = "com/hrznstudio/titanium/container/BasicAddonContainer";
    static final String ITEM_DRAWER = "com/buuz135/functionalstorage/block/tile/ItemControllableDrawerTile";
    static final String FLUID_DRAWER = "com/buuz135/functionalstorage/block/tile/FluidDrawerTile";

    static final String HELPER_DRAWER = "oalgo$isDrawerScreen";
    static final String HELPER_SAFE_ADD = "oalgo$safeAddAt";
    static final String IMPL_21 = "oalgo$lambda$init$21Impl";
    static final String IMPL_22 = "oalgo$lambda$init$22Impl";
    static final String IMPL_BAT = "oalgo$onItemTooltipImpl";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : check.methods) {
            analyzer.analyze(check.name, m);
        }
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    static MethodNode buildIsDrawerScreen() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_DRAWER, "(Z)Z", null, null);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lCheckFluid = new LabelNode();

        // Minecraft mc = Minecraft.getInstance();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // if (mc == null || !mc.isSameThread() || mc.gui == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "gui", "L" + GUI + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        // Screen s = mc.gui.screen();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "gui", "L" + GUI + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "screen", "()L" + SCREEN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // if (!(s instanceof BasicAddonScreen)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BASIC_SCREEN));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        // AbstractContainerMenu menu = ((BasicAddonScreen) s).getMenu();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BASIC_SCREEN));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BASIC_SCREEN, "getMenu", "()L" + MENU + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // if (!(menu instanceof BasicAddonContainer)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BASIC_CONTAINER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        // Object obj = ((BasicAddonContainer) menu).getObject();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BASIC_CONTAINER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BASIC_CONTAINER, "getObject", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (obj instanceof ItemControllableDrawerTile) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_DRAWER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckFluid));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        // lCheckFluid: return acceptFluid && (obj instanceof FluidDrawerTile);
        il.add(lCheckFluid);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                5,
                new Object[] { Opcodes.INTEGER, MINECRAFT, SCREEN, MENU, "java/lang/Object" },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FLUID_DRAWER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        // lFalse: return false;
        il.add(lFalse);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                1,
                new Object[] { Opcodes.INTEGER },
                0,
                new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildSafeAddAt() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_SAFE_ADD, "(Ljava/util/List;ILjava/lang/Object;)V", null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(ILjava/lang/Object;)V", true));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static MethodNode buildDrawerWrapper(String name, String implName, boolean acceptFluid) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                name, EVENT_VOID, null, null);
        InsnList il = m.instructions;
        LabelNode lCont = new LabelNode();
        il.add(new InsnNode(acceptFluid ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CLIENT, HELPER_DRAWER, "(Z)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lCont);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { EVENT }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CLIENT, implName, EVENT_VOID, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static int patchTitanium(Path inPath, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(inPath)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!FS_CLIENT.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        boolean hasHelper = findMethod(cn, HELPER_DRAWER, "(Z)Z") != null;
        boolean hasSafeAdd = findMethod(cn, HELPER_SAFE_ADD, "(Ljava/util/List;ILjava/lang/Object;)V") != null;
        boolean has21Impl = findMethod(cn, IMPL_21, EVENT_VOID) != null;
        boolean has22Impl = findMethod(cn, IMPL_22, EVENT_VOID) != null;
        if (hasHelper && hasSafeAdd && has21Impl && has22Impl) {
            return 0;
        }
        if (hasHelper || hasSafeAdd || has21Impl || has22Impl) {
            throw new IllegalStateException("Partial FunctionalStorageClient patch state detected");
        }
        MethodNode m20 = findMethod(cn, "lambda$init$20", EVENT_BOOL);
        MethodNode m21 = findMethod(cn, "lambda$init$21", EVENT_VOID);
        MethodNode m22 = findMethod(cn, "lambda$init$22", EVENT_VOID);
        if (m20 == null || m21 == null || m22 == null) {
            throw new IllegalStateException("Missing expected FunctionalStorageClient tooltip lambdas");
        }

        // Replace lambda$init$20 body with single-snapshot helper call (no frames needed).
        m20.instructions.clear();
        m20.tryCatchBlocks.clear();
        m20.localVariables = null;
        m20.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m20.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FS_CLIENT, HELPER_DRAWER, "(Z)Z", false));
        m20.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Rename lambda$init$21 untouched (preserving all existing frames) and bounds-check List.add(int, Object).
        int addRewrites = 0;
        for (AbstractInsnNode insn : m21.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(mi.owner)
                    && "add".equals(mi.name)
                    && "(ILjava/lang/Object;)V".equals(mi.desc)) {
                m21.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, FS_CLIENT, HELPER_SAFE_ADD,
                        "(Ljava/util/List;ILjava/lang/Object;)V", false));
                addRewrites++;
            }
        }
        if (addRewrites != 3) {
            throw new IllegalStateException("Expected 3 List.add(int, Object) calls in lambda$init$21, found " + addRewrites);
        }
        m21.name = IMPL_21;
        m21.access = (m21.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED))
                | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        // Rename lambda$init$22 untouched.
        m22.name = IMPL_22;
        m22.access = (m22.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED))
                | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        cn.methods.add(buildIsDrawerScreen());
        cn.methods.add(buildSafeAddAt());
        cn.methods.add(buildDrawerWrapper("lambda$init$21", IMPL_21, true));
        cn.methods.add(buildDrawerWrapper("lambda$init$22", IMPL_22, false));

        Files.write(outPath, writeAndVerify(cn));
        return 1;
    }

    static int patchKubeJsBat(Path inPath, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(inPath)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!"dev/latvian/mods/betteradvancedtooltips/BATClientEventHandler".equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (findMethod(cn, IMPL_BAT, EVENT_VOID) != null) {
            return 0;
        }
        MethodNode target = findMethod(cn, "onItemTooltip", EVENT_VOID);
        if (target == null) {
            throw new IllegalStateException("Missing BATClientEventHandler.onItemTooltip");
        }
        target.name = IMPL_BAT;
        target.access = (target.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED))
                | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrapper = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "onItemTooltip", EVENT_VOID, null, null);
        InsnList il = wrapper.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lRun = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRun));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { EVENT }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { EVENT, MINECRAFT }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IMPL_BAT, EVENT_VOID, false));
        il.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(wrapper);
        Files.write(outPath, writeAndVerify(cn));
        return 1;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected <mode:titanium|kubejs> <inClass> <outClass>");
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        int changed;
        if ("titanium".equals(mode)) {
            changed = patchTitanium(inPath, outPath);
        } else if ("kubejs".equals(mode)) {
            changed = patchKubeJsBat(inPath, outPath);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        System.out.println(changed);
    }
}
"""


def resolve_targets(paths: list[str]) -> list[tuple[Path, str, str]]:
    found: list[tuple[Path, str, str]] = []
    seen: set[Path] = set()
    spec = {
        TITANIUM_JAR: ("titanium", TITANIUM_CLASS),
        KUBEJS_JAR: ("kubejs", KUBEJS_CLASS),
    }
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_dir():
            for name, (mode, cls) in spec.items():
                jar = (p / name).resolve()
                if jar.is_file() and jar not in seen:
                    seen.add(jar)
                    found.append((jar, mode, cls))
        elif p.is_file() and p.name in spec:
            jar = p.resolve()
            if jar not in seen:
                seen.add(jar)
                mode, cls = spec[p.name]
                found.append((jar, mode, cls))
    return found


def rewrite_jar_drop_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave-6 core-libs OW2 ASM 9.x patcher (Titanium & KubeJS).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if patches are pending, 0 if up to date.")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically and verify.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9 jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or target JAR path(s).")
    args = parser.parse_args()

    targets = resolve_targets(args.targets)
    if not targets:
        print("No target jars found (Titanium-Suite-26.4.jar / KubeJS-Suite-26.4.jar).", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    pending = 0
    with tempfile.TemporaryDirectory(prefix="patch_w6_core_libs_") as td:
        tmp = Path(td)
        java_file = tmp / "PatchW6CoreLibs.java"
        java_file.write_text(JAVA_SRC, encoding="utf-8")
        compile_res = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp), str(java_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if compile_res.returncode != 0:
            print(compile_res.stdout + compile_res.stderr, file=sys.stderr)
            return 2

        full_cp = str(tmp) + os.pathsep + asm_cp
        for jar, mode, cls_entry in targets:
            with zipfile.ZipFile(jar, "r") as zf:
                if cls_entry not in zf.namelist():
                    print(f"Missing {cls_entry} in {jar}", file=sys.stderr)
                    return 2
                raw = zf.read(cls_entry)
            in_cls = tmp / f"{mode}.in.class"
            out_cls = tmp / f"{mode}.out.class"
            in_cls.write_bytes(raw)
            if out_cls.exists():
                out_cls.unlink()
            res = subprocess.run(
                [java, "-cp", full_cp, "PatchW6CoreLibs", mode, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if res.returncode != 0:
                print(f"[{jar.name}] FAILED:\n{res.stdout}{res.stderr}", file=sys.stderr)
                return 2
            changed = res.stdout.strip() == "1"
            if args.check:
                state = "PENDING" if changed else "OK"
                print(f"[{jar.name}] {state}")
                if changed:
                    pending += 1
            else:
                if changed:
                    patched = out_cls.read_bytes()
                    rewrite_jar_drop_sigs(jar, {cls_entry: patched})
                    print(f"[{jar.name}] PATCHED ({len(raw)} -> {len(patched)} B)")
                else:
                    print(f"[{jar.name}] ALREADY_PATCHED")

    if args.check:
        return 1 if pending > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
