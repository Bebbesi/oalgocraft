#!/usr/bin/env python3
"""
p3b null-safety fix for productivebees-26.4-13.13.0.jar BlockConversionRecipeCategory.setRecipe.

Root cause (found in client latest.log during JEI startup load):
  `cy.jdkdigital.productivebees.compat.jei.BlockConversionRecipeCategory.setRecipe`
  checks `if (!recipe.input.isEmpty())` without checking `recipe.input != null` first.
  When a `productivebees:block_conversion` recipe defines `stateFrom` instead of `input`
  (leaving `recipe.input == null`), JEI logs:
    NullPointerException: Cannot invoke "net.minecraft.world.item.crafting.Ingredient.isEmpty()"
      because "recipe.input" is null

Fix (idempotent, 1 class, OW2 ASM 9.x):
  Guard the `recipe.input.isEmpty()` check with `if (recipe.input != null && !recipe.input.isEmpty())`
  by inserting `ALOAD 2; GETFIELD input; IFNULL <elseLabel>` immediately before the existing
  `ALOAD 2; GETFIELD input; INVOKEVIRTUAL isEmpty; IFNE <elseLabel>` sequence.
  Stack at entry and at `<elseLabel>` is empty, so existing StackMapTable frames remain valid.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "productivebees-26.4-13.13.0.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchPbJeiNpe {
    static final String TARGET_ENTRY = "cy/jdkdigital/productivebees/compat/jei/BlockConversionRecipeCategory.class";
    static final String METHOD_NAME = "setRecipe";
    static final String METHOD_DESC = "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;Lcy/jdkdigital/productivebees/common/recipe/BlockConversionRecipe;Lmezz/jei/api/recipe/IFocusGroup;)V";
    static final String RECIPE_OWNER = "cy/jdkdigital/productivebees/common/recipe/BlockConversionRecipe";
    static final String INPUT_FIELD = "input";
    static final String INPUT_DESC = "Lnet/minecraft/world/item/crafting/Ingredient;";
    static final String INGREDIENT_OWNER = "net/minecraft/world/item/crafting/Ingredient";

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static boolean isInputFieldLoad(AbstractInsnNode n) {
        if (!(n instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 2) return false;
        AbstractInsnNode n1 = nextReal(v);
        return (n1 instanceof FieldInsnNode f)
                && f.getOpcode() == Opcodes.GETFIELD
                && f.owner.equals(RECIPE_OWNER)
                && f.name.equals(INPUT_FIELD)
                && f.desc.equals(INPUT_DESC);
    }

    static JumpInsnNode findIsEmptyCheckJump(AbstractInsnNode aload) {
        if (!isInputFieldLoad(aload)) return null;
        AbstractInsnNode f = nextReal(aload);
        AbstractInsnNode m = nextReal(f);
        if (!(m instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !mi.owner.equals(INGREDIENT_OWNER)
                || !mi.name.equals("isEmpty")
                || !mi.desc.equals("()Z")) return null;
        AbstractInsnNode j = nextReal(m);
        if (!(j instanceof JumpInsnNode ji) || ji.getOpcode() != Opcodes.IFNE) return null;
        return ji;
    }

    static boolean hasPrecedingNullGuard(AbstractInsnNode aload, LabelNode target) {
        AbstractInsnNode pJump = prevReal(aload);
        if (!(pJump instanceof JumpInsnNode ji) || ji.getOpcode() != Opcodes.IFNULL || ji.label != target) return false;
        AbstractInsnNode pField = prevReal(pJump);
        if (!(pField instanceof FieldInsnNode f)
                || f.getOpcode() != Opcodes.GETFIELD
                || !f.owner.equals(RECIPE_OWNER)
                || !f.name.equals(INPUT_FIELD)
                || !f.desc.equals(INPUT_DESC)) return false;
        AbstractInsnNode pAload = prevReal(pField);
        return (pAload instanceof VarInsnNode v) && v.getOpcode() == Opcodes.ALOAD && v.var == 2;
    }

    static MethodNode findSetRecipe(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(METHOD_NAME) && m.desc.equals(METHOD_DESC)) return m;
        }
        return null;
    }

    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int r;
        while ((r = in.read(buf)) >= 0) out.write(buf, 0, r);
        return out.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        boolean checkOnly = mode.equals("check");

        byte[] origBytes = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(TARGET_ENTRY);
            if (e == null) {
                System.err.println("ERROR: missing " + TARGET_ENTRY + " in " + jarPath);
                System.exit(2);
            }
            try (InputStream is = zf.getInputStream(e)) {
                origBytes = readAll(is);
            }
        }

        ClassNode cn = new ClassNode();
        new ClassReader(origBytes).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode m = findSetRecipe(cn);
        if (m == null) {
            System.err.println("ERROR: setRecipe method not found in " + TARGET_ENTRY);
            System.exit(2);
        }

        List<AbstractInsnNode> targets = new ArrayList<>();
        List<JumpInsnNode> jumps = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            JumpInsnNode ji = findIsEmptyCheckJump(n);
            if (ji != null) {
                targets.add(n);
                jumps.add(ji);
            }
        }
        if (targets.size() != 1) {
            System.err.println("ERROR: expected 1 recipe.input.isEmpty() check in setRecipe, found " + targets.size());
            System.exit(2);
        }

        AbstractInsnNode site = targets.get(0);
        JumpInsnNode ifne = jumps.get(0);
        boolean already = hasPrecedingNullGuard(site, ifne.label);

        if (checkOnly) {
            if (already) {
                System.out.println("CHECK OK: " + jarPath.getFileName() + " (recipe.input null guard present, 0 problem(s)).");
                System.exit(0);
            } else {
                System.out.println("CHECK FAILED: " + jarPath.getFileName() + " (unguarded recipe.input.isEmpty() in setRecipe).");
                System.exit(1);
            }
        }

        if (already) {
            System.out.println("ALREADY_PATCHED: " + jarPath.getFileName() + " (0 changes).");
            System.exit(0);
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPE_OWNER, INPUT_FIELD, INPUT_DESC));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, ifne.label));
        m.instructions.insertBefore(site, guard);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patchedBytes = cw.toByteArray();

        ClassNode verifyCn = new ClassNode();
        new ClassReader(patchedBytes).accept(new CheckClassAdapter(verifyCn), 0);
        for (MethodNode vm : verifyCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(verifyCn.name, vm);
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    byte[] payload;
                    if (ze.getName().equals(TARGET_ENTRY)) {
                        payload = patchedBytes;
                    } else {
                        try (InputStream is = zin.getInputStream(ze)) {
                            payload = readAll(is);
                        }
                    }
                    ZipEntry outE = new ZipEntry(ze.getName());
                    outE.setTime(ze.getTime());
                    if (ze.isDirectory() || ze.getName().toLowerCase().endsWith(".jar") || ze.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
        System.out.println("PATCHED: " + jarPath.getFileName() + " (BlockConversionRecipeCategory " + origBytes.length + " -> " + patchedBytes.length + " B).");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            needed = [j for j in jars if any(k in j.name for k in ("asm-", "asm-tree-", "asm-commons-", "asm-util-", "asm-analysis-"))]
            if needed:
                return needed
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fix Productive Bees BlockConversionRecipeCategory.setRecipe NPE when recipe.input is null.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or productivebees jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or productivebees jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    jar_path = resolve_jar(args.apply or args.check)
    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="p3b_pb_jei_") as td:
        src = Path(td) / "PatchPbJeiNpe.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchPbJeiNpe", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
