#!/usr/bin/env python3
"""
v23 P0 empty-stack guard fix for EnderIO-Suite-26.4.jar:
`IllegalArgumentException: Expected stack to be non-empty.` from NeoForge 26.4 `ItemAccess.forStack(ItemStack)`.

Root cause:
  In NeoForge 26.4, `ItemAccess.forStack(ItemStack)` unconditionally throws
  `IllegalArgumentException("Expected stack to be non-empty.")` when passed
  `ItemStack.EMPTY`. Several EnderIO utility, tooltip, and client renderer entrypoints
  call `ItemAccess.forStack(stack)` without checking `stack == null || stack.isEmpty()`:
    1. `com/enderio/enderio/api/soul/SoulBoundUtils` (6 methods):
       - `canBindSoul(ItemStack)` -> `false`
       - `canBindSoul(ItemStack, Soul)` -> `false`
       - `getBoundSoul(ItemStack)` -> `Soul.EMPTY`
       - `isBound(ItemStack)` -> `false`
       - `tryBindSoul(ItemStack, Soul)` -> `false`
       - `getBoundIfCapable(ItemStack, Soul)` -> `Optional.of(ItemStack.EMPTY)`
    2. `com/enderio/enderio/client/foundation/tooltip/TooltipHandler.addSoulBindableTooltips` -> early `return`
    3. `com/enderio/core/client/item/FluidBarDecorator.extractMainDecorations` -> early `return`
    4. `com/enderio/enderio/client/foundation/model/item/HasFluidItemProperty.get` -> `false`
    5. `com/enderio/enderio/client/content/fluid_tank/FluidTankItemRenderer.extractArgument` -> `null`

Fix (idempotent, deterministic, OW2 ASM 9.x — ClassReader.accept(cn, 0) +
ClassWriter.COMPUTE_MAXS + explicit FrameNodes only, never COMPUTE_FRAMES; preserves #397).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "EnderIO-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join("C:\\", "oalgocraft", "_tech_lab_server", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchEnderIoItemAccessEmpty {
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String SOUL = "com/enderio/enderio/api/soul/Soul";

    enum RetKind { VOID, FALSE, NULL, SOUL_EMPTY, OPT_EMPTY_STACK }

    record MethodSpec(String methodName, String methodDesc, int stackSlot, RetKind retKind) {}
    record ClassSpec(String classEntry, List<MethodSpec> methods) {}

    static final List<ClassSpec> SPECS = List.of(
        new ClassSpec(
            "com/enderio/enderio/api/soul/SoulBoundUtils.class",
            List.of(
                new MethodSpec("canBindSoul", "(Lnet/minecraft/world/item/ItemStack;)Z", 0, RetKind.FALSE),
                new MethodSpec("canBindSoul", "(Lnet/minecraft/world/item/ItemStack;Lcom/enderio/enderio/api/soul/Soul;)Z", 0, RetKind.FALSE),
                new MethodSpec("getBoundSoul", "(Lnet/minecraft/world/item/ItemStack;)Lcom/enderio/enderio/api/soul/Soul;", 0, RetKind.SOUL_EMPTY),
                new MethodSpec("isBound", "(Lnet/minecraft/world/item/ItemStack;)Z", 0, RetKind.FALSE),
                new MethodSpec("tryBindSoul", "(Lnet/minecraft/world/item/ItemStack;Lcom/enderio/enderio/api/soul/Soul;)Z", 0, RetKind.FALSE),
                new MethodSpec("getBoundIfCapable", "(Lnet/minecraft/world/item/ItemStack;Lcom/enderio/enderio/api/soul/Soul;)Ljava/util/Optional;", 0, RetKind.OPT_EMPTY_STACK)
            )
        ),
        new ClassSpec(
            "com/enderio/enderio/client/foundation/tooltip/TooltipHandler.class",
            List.of(
                new MethodSpec("addSoulBindableTooltips", "(Lnet/minecraft/world/item/ItemStack;Ljava/util/List;Z)V", 0, RetKind.VOID)
            )
        ),
        new ClassSpec(
            "com/enderio/core/client/item/FluidBarDecorator.class",
            List.of(
                new MethodSpec("extractMainDecorations", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/gui/Font;Lnet/minecraft/world/item/ItemStack;II)V", 3, RetKind.VOID)
            )
        ),
        new ClassSpec(
            "com/enderio/enderio/client/foundation/model/item/HasFluidItemProperty.class",
            List.of(
                new MethodSpec("get", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/world/entity/LivingEntity;ILnet/minecraft/world/item/ItemDisplayContext;)Z", 1, RetKind.FALSE)
            )
        ),
        new ClassSpec(
            "com/enderio/enderio/client/content/fluid_tank/FluidTankItemRenderer.class",
            List.of(
                new MethodSpec("extractArgument", "(Lnet/minecraft/world/item/ItemStack;)Lcom/enderio/enderio/client/content/fluid_tank/FluidTankItemRenderer$FluidTankState;", 1, RetKind.NULL)
            )
        )
    );

    static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode n = list.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    static boolean isAlreadyGuarded(MethodNode mn, int stackSlot) {
        AbstractInsnNode i0 = firstReal(mn.instructions);
        AbstractInsnNode i1 = nextReal(i0);
        AbstractInsnNode i2 = nextReal(i1);
        AbstractInsnNode i3 = nextReal(i2);
        return (i0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == stackSlot)
            && (i1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNULL)
            && (i2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == stackSlot)
            && (i3 instanceof MethodInsnNode m3 && ITEM_STACK.equals(m3.owner) && "isEmpty".equals(m3.name));
    }

    static void emitReturnDefault(InsnList il, RetKind kind) {
        switch (kind) {
            case VOID -> il.add(new InsnNode(Opcodes.RETURN));
            case FALSE -> {
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
            }
            case NULL -> {
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
            case SOUL_EMPTY -> {
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, SOUL, "EMPTY", "L" + SOUL + ";"));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
            case OPT_EMPTY_STACK -> {
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                il.add(new InsnNode(Opcodes.ARETURN));
            }
        }
    }

    static void verifyMethod(String owner, MethodNode mn) throws Exception {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        analyzer.analyze(owner, mn);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchEnderIoItemAccessEmpty <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int patched = 0;
        int unpatched = 0;

        for (ClassSpec cspec : SPECS) {
            Path inFile = inDir.resolve(cspec.classEntry());
            if (!Files.exists(inFile)) {
                System.err.println("MISSING_CLASS: " + cspec.classEntry());
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);
            boolean classModified = false;

            for (MethodSpec mspec : cspec.methods()) {
                MethodNode target = null;
                for (MethodNode mn : cn.methods) {
                    if (mspec.methodName().equals(mn.name) && mspec.methodDesc().equals(mn.desc)) {
                        target = mn;
                        break;
                    }
                }
                if (target == null) {
                    System.err.println("MISSING_METHOD: " + cspec.classEntry() + " " + mspec.methodName() + mspec.methodDesc());
                    System.exit(2);
                }

                if (isAlreadyGuarded(target, mspec.stackSlot())) {
                    patched++;
                } else {
                    unpatched++;
                    if (!checkOnly) {
                        LabelNode lEmpty = new LabelNode();
                        LabelNode lContinue = new LabelNode();
                        InsnList prefix = new InsnList();
                        prefix.add(new VarInsnNode(Opcodes.ALOAD, mspec.stackSlot()));
                        prefix.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
                        prefix.add(new VarInsnNode(Opcodes.ALOAD, mspec.stackSlot()));
                        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
                        prefix.add(lEmpty);
                        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        emitReturnDefault(prefix, mspec.retKind());
                        prefix.add(lContinue);
                        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

                        target.instructions.insert(prefix);
                        verifyMethod(cn.name, target);
                        classModified = true;
                    }
                }
            }

            if (classModified) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path outFile = outDir.resolve(cspec.classEntry());
                Files.createDirectories(outFile.getParent());
                Files.write(outFile, cw.toByteArray());
            }
        }

        if (unpatched == 0) {
            System.out.println("PATCHED sites=" + patched);
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED sites=" + unpatched + " already=" + patched);
            System.exit(1);
        }
        System.out.println("APPLIED sites=" + unpatched + " already=" + patched);
        System.exit(0);
    }
}
"""

TARGET_ENTRIES = [
    "com/enderio/enderio/api/soul/SoulBoundUtils.class",
    "com/enderio/enderio/client/foundation/tooltip/TooltipHandler.class",
    "com/enderio/core/client/item/FluidBarDecorator.class",
    "com/enderio/enderio/client/foundation/model/item/HasFluidItemProperty.class",
    "com/enderio/enderio/client/content/fluid_tank/FluidTankItemRenderer.class",
]


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    search_dirs: list[Path] = []
    if asm_dir:
        search_dirs.append(Path(asm_dir))
    for d in DEFAULT_ASM_DIRS:
        if d:
            search_dirs.append(Path(d))

    needed = ("asm", "asm-tree", "asm-analysis")
    for base in search_dirs:
        if not base.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(base.rglob("*.jar"), reverse=True):
            name = jar.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            for prefix in needed:
                if prefix not in found and name.startswith(prefix + "-9."):
                    found[prefix] = jar
        if len(found) == len(needed):
            return [found[k] for k in needed]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis). Pass --asm-dir."
    )


def rewrite_jar_deterministic(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    zout.writestr(ninfo, updates[info.filename])
                else:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    ninfo.comment = info.comment
                    ninfo.extra = info.extra
                    zout.writestr(ninfo, zin.read(info.filename))

        with zipfile.ZipFile(tmp_path, "r") as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
            names = check.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError("Duplicate ZIP entries detected after rewrite")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patcher(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    cp_sep = ";" if os.name == "nt" else ":"
    asm_cp = cp_sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_eio_empty_") as td:
        tmp = Path(td)
        src_file = tmp / "PatchEnderIoItemAccessEmpty.java"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        src_file.write_text(JAVA_SRC, encoding="utf-8")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in TARGET_ENTRIES:
                if entry not in names:
                    print(f"MISSING_ENTRY: {entry}", file=sys.stderr)
                    return 2
                dest = in_dir / entry
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(entry))

        c_res = subprocess.run(
            ["javac", "-cp", asm_cp, str(src_file)],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "check" if check_only else "apply"
        r_res = subprocess.run(
            ["java", "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchEnderIoItemAccessEmpty", mode, str(in_dir), str(out_dir)],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout.strip())
        if r_res.stderr:
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if not check_only:
            updates: dict[str, bytes] = {}
            for entry in TARGET_ENTRIES:
                out_file = out_dir / entry
                if out_file.is_file():
                    updates[entry] = out_file.read_bytes()
            if updates:
                rewrite_jar_deterministic(jar_path, updates)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Guard EnderIO ItemAccess.forStack() callers against empty ItemStack IllegalArgumentException."
    )
    parser.add_argument("--jar", required=True, type=Path, help=f"Path to {TARGET_JAR}")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=unpatched, 2=mismatch")
    mode_group.add_argument("--apply", action="store_true", help="Apply patch in-place (default)")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"JAR not found: {args.jar}", file=sys.stderr)
        return 2
    return run_patcher(args.jar, check_only=args.check, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
