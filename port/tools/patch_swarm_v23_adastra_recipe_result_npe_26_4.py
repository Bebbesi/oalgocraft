#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for AdAstra-Suite-26.4.jar (#2848).

Fixes P0 server crash on Ad Astra Compressor / Alloying Furnace craft completion:
  java.lang.NullPointerException: Cannot invoke "ItemStack.getItem()" because "b" is null
    at net.minecraft.world.item.ItemStack.isSameItemSameComponents
    at earth.terrarium.adastra.common.utils.ItemUtils.canAddItem
    at earth.terrarium.adastra.common.recipes.machines.CompressingRecipe.matches
    at earth.terrarium.adastra.common.blockentities.machines.CompressorBlockEntity.update

Root cause:
- The MC 26.4 recipe codec bridge (`oalgo$make`) stores `ItemStackTemplate oalgo$tmpl` and
  passes `null` for the record field `this.result`, resolving it lazily in `result()`.
- `CompressingRecipe.matches` and `AlloyingRecipe.matches` read raw `GETFIELD result`
  instead of calling `INVOKEVIRTUAL result()`, passing `null` to `ItemUtils.canAddItem`.
  On craft #1 the output slot is `EMPTY` so `canAddItem` short-circuits; once the first
  output item lands in the slot, `setItem -> update -> matches -> canAddItem(out, null)`
  crashes the server thread immediately.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
1. In `CompressingRecipe` and `AlloyingRecipe`: replaces every raw `GETFIELD result` outside
   `result()`, `oalgo$tmplFrom()`, and `<init>` with `INVOKEVIRTUAL result()Lnet/minecraft/world/item/ItemStack;`.
2. In `ItemUtils.canAddItem(ItemStack, ItemStack)`: adds an explicit null guard
   `if (a == null || b == null) return false;` at entry with explicit `F_SAME` FrameNodes.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
TARGETS = (
    "earth/terrarium/adastra/common/recipes/machines/CompressingRecipe.class",
    "earth/terrarium/adastra/common/recipes/machines/AlloyingRecipe.class",
    "earth/terrarium/adastra/common/utils/ItemUtils.class",
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchAdAstraRecipeResultNpe {
    private static final String STACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    private static final String RESULT_METHOD_DESC = "()Lnet/minecraft/world/item/ItemStack;";
    private static final String CAN_ADD_DESC = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static boolean isRecipeClass(String internalName) {
        return "earth/terrarium/adastra/common/recipes/machines/CompressingRecipe".equals(internalName)
            || "earth/terrarium/adastra/common/recipes/machines/AlloyingRecipe".equals(internalName);
    }

    private static int countRawResultGetfields(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if ("result".equals(mn.name) || "oalgo$tmplFrom".equals(mn.name) || "<init>".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner)
                        && "result".equals(fi.name)
                        && STACK_DESC.equals(fi.desc)) {
                    count++;
                }
            }
        }
        return count;
    }

    private static boolean hasResultCallInMatches(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"matches".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && cn.name.equals(mi.owner)
                        && "result".equals(mi.name)
                        && RESULT_METHOD_DESC.equals(mi.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static MethodNode findCanAddItem(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("canAddItem".equals(mn.name) && CAN_ADD_DESC.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasNullGuard(MethodNode mn) {
        AbstractInsnNode n1 = nextReal(mn.instructions.getFirst());
        if (!(n1 instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != 0) return false;
        AbstractInsnNode n2 = nextReal(n1.getNext());
        if (!(n2 instanceof JumpInsnNode j1) || j1.getOpcode() != Opcodes.IFNULL) return false;
        AbstractInsnNode n3 = nextReal(n2.getNext());
        if (!(n3 instanceof VarInsnNode v2) || v2.getOpcode() != Opcodes.ALOAD || v2.var != 1) return false;
        AbstractInsnNode n4 = nextReal(n3.getNext());
        return (n4 instanceof JumpInsnNode j2) && j2.getOpcode() == Opcodes.IFNONNULL;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (isRecipeClass(cn.name)) {
            int rawGets = countRawResultGetfields(cn);
            boolean patched = rawGets == 0 && hasResultCallInMatches(cn);
            if (!patched && rawGets == 0) {
                System.err.println("PATTERN_NOT_FOUND " + cn.name);
                System.exit(2);
            }
            if ("check".equals(mode)) {
                if (patched) {
                    System.out.println("ALREADY_PATCHED " + cn.name);
                    System.exit(0);
                }
                System.out.println("NEEDS_PATCH " + cn.name + " rawGets=" + rawGets);
                System.exit(1);
            }
            if ("apply".equals(mode)) {
                if (patched) {
                    Files.write(outPath, raw);
                    System.out.println("NOOP_ALREADY_PATCHED " + cn.name);
                    System.exit(0);
                }
                for (MethodNode mn : cn.methods) {
                    if ("result".equals(mn.name) || "oalgo$tmplFrom".equals(mn.name) || "<init>".equals(mn.name)) {
                        continue;
                    }
                    for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                        AbstractInsnNode next = insn.getNext();
                        if (insn instanceof FieldInsnNode fi
                                && fi.getOpcode() == Opcodes.GETFIELD
                                && cn.name.equals(fi.owner)
                                && "result".equals(fi.name)
                                && STACK_DESC.equals(fi.desc)) {
                            mn.instructions.set(
                                fi,
                                new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL,
                                    cn.name,
                                    "result",
                                    RESULT_METHOD_DESC,
                                    false
                                )
                            );
                        }
                        insn = next;
                    }
                }
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outPath, cw.toByteArray());
                System.out.println("PATCHED " + cn.name + " replaced=" + rawGets);
                System.exit(0);
            }
        } else if ("earth/terrarium/adastra/common/utils/ItemUtils".equals(cn.name)) {
            MethodNode mn = findCanAddItem(cn);
            if (mn == null) {
                System.err.println("MISSING_METHOD ItemUtils.canAddItem");
                System.exit(2);
            }
            boolean patched = hasNullGuard(mn);
            if ("check".equals(mode)) {
                if (patched) {
                    System.out.println("ALREADY_PATCHED ItemUtils.canAddItem");
                    System.exit(0);
                }
                System.out.println("NEEDS_PATCH ItemUtils.canAddItem");
                System.exit(1);
            }
            if ("apply".equals(mode)) {
                if (patched) {
                    Files.write(outPath, raw);
                    System.out.println("NOOP_ALREADY_PATCHED ItemUtils.canAddItem");
                    System.exit(0);
                }
                LabelNode retFalse = new LabelNode();
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(retFalse);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new InsnNode(Opcodes.IRETURN));
                guard.add(ok);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

                AbstractInsnNode first = mn.instructions.getFirst();
                mn.instructions.insertBefore(first, guard);

                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outPath, cw.toByteArray());
                System.out.println("PATCHED ItemUtils.canAddItem");
                System.exit(0);
            }
        }
        System.err.println("UNSUPPORTED_CLASS " + cn.name);
        System.exit(2);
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


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, updates[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        names = set(z.namelist())
        for t in TARGETS:
            if t not in names:
                print(f"ERROR: missing {t}", file=sys.stderr)
                return 2
        orig_bytes = {t: z.read(t) for t in TARGETS}

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="adastra_npe_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchAdAstraRecipeResultNpe.java"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        any_needs = False
        updates: dict[str, bytes] = {}

        for idx, entry in enumerate(TARGETS):
            in_file = td_path / f"in_{idx}.class"
            out_file = td_path / f"out_{idx}.class"
            in_file.write_bytes(orig_bytes[entry])
            cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchAdAstraRecipeResultNpe", mode, str(in_file)]
            if args.apply:
                cmd.append(str(out_file))
            r_res = subprocess.run(cmd, capture_output=True, text=True)
            print((r_res.stdout or r_res.stderr).strip())
            if mode == "check":
                if r_res.returncode == 1:
                    any_needs = True
                elif r_res.returncode != 0:
                    return r_res.returncode
            else:
                if r_res.returncode != 0:
                    return r_res.returncode
                new_b = out_file.read_bytes()
                if new_b != orig_bytes[entry]:
                    updates[entry] = new_b

        if mode == "check":
            return 1 if any_needs else 0

        if updates:
            rewrite_jar(args.jar, updates)
            print(f"WROTE {len(updates)} class(es) -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
