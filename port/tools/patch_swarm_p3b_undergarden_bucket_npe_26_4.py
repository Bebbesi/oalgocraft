#!/usr/bin/env python3
"""
p3b null-safety fix for The_Undergarden-26.4-0.9.9.jar CloggrumBucketModel.bake.

Root cause (found during full 1018-page JEI sweep, page 822/1018):
  When rendering a Cloggrum Bucket filled with a modded fluid whose
  BaseFlowingFluid `block` Supplier returns null (e.g. a no-block / virtual fluid),
  NeoForge's `BaseFlowingFluid.createLegacyBlock` checks `this.block != null`
  but not `this.block.get() != null`, throwing:
    NullPointerException: Cannot invoke "LiquidBlock.defaultBlockState()"
      because the return value of "Supplier.get()" is null

  `quek.undergarden.client.model.item.CloggrumBucketModel.bake` calls
  `fluid.defaultFluidState().createLegacyBlock().getLightEmission() > 0` solely
  to decide whether the rendered bucket overlay should be emissive, crashing the
  entire client whenever JEI renders that filled Cloggrum Bucket.

Fix (idempotent, 1 class, OW2 ASM 9.x):
  Replace the `fluid.defaultFluidState().createLegacyBlock().getLightEmission()`
  call sequence in `CloggrumBucketModel.bake` with a private static helper:
    private static int oalgo$fluidLightEmission(Fluid fluid) {
        try {
            BlockState state = fluid.defaultFluidState().createLegacyBlock();
            return state != null ? state.getLightEmission() : 0;
        } catch (NullPointerException ignored) {
            return 0;
        }
    }
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "The_Undergarden-26.4-0.9.9.jar"
TARGET_CLASS = "quek/undergarden/client/model/item/CloggrumBucketModel.class"
HELPER_NAME = "oalgo$fluidLightEmission"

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

public class PatchUgBucketNpe {
    static final String TARGET_ENTRY = "quek/undergarden/client/model/item/CloggrumBucketModel.class";
    static final String TARGET_OWNER = "quek/undergarden/client/model/item/CloggrumBucketModel";
    static final String BAKE_NAME = "bake";
    static final String BAKE_DESC = "(Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/resources/Identifier;Z)Lnet/minecraft/client/renderer/item/ItemModel;";
    static final String HELPER_NAME = "oalgo$fluidLightEmission";
    static final String HELPER_DESC = "(Lnet/minecraft/world/level/material/Fluid;)I";

    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";

    static boolean isTargetSeq(AbstractInsnNode n) {
        if (!(n instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 1) return false;
        AbstractInsnNode n1 = nextReal(v);
        if (!(n1 instanceof MethodInsnNode m1) || m1.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !m1.owner.equals(FLUID) || !m1.name.equals("defaultFluidState")
                || !m1.desc.equals("()L" + FLUID_STATE + ";")) return false;
        AbstractInsnNode n2 = nextReal(m1);
        if (!(n2 instanceof MethodInsnNode m2) || m2.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !m2.owner.equals(FLUID_STATE) || !m2.name.equals("createLegacyBlock")
                || !m2.desc.equals("()L" + BLOCK_STATE + ";")) return false;
        AbstractInsnNode n3 = nextReal(m2);
        return (n3 instanceof MethodInsnNode m3) && m3.getOpcode() == Opcodes.INVOKEVIRTUAL
                && m3.owner.equals(BLOCK_STATE) && m3.name.equals("getLightEmission")
                && m3.desc.equals("()I");
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static boolean hasHelper(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(HELPER_NAME) && m.desc.equals(HELPER_DESC)) return true;
        }
        return false;
    }

    static boolean hasPatchedCall(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(TARGET_OWNER) && mi.name.equals(HELPER_NAME)
                    && mi.desc.equals(HELPER_DESC)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode findBake(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(BAKE_NAME) && m.desc.equals(BAKE_DESC)) return m;
        }
        return null;
    }

    static MethodNode buildHelper() {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lZero = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/NullPointerException"));

        InsnList ins = h.instructions;
        ins.add(lStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FLUID_STATE + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "createLegacyBlock", "()L" + BLOCK_STATE + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getLightEmission", "()I", false));
        ins.add(lEnd);
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lZero);
        ins.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{BLOCK_STATE}, 0, null));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{FLUID}, 1, new Object[]{"java/lang/NullPointerException"}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        h.maxStack = 2;
        h.maxLocals = 2;
        return h;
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
        MethodNode bake = findBake(cn);
        if (bake == null) {
            System.err.println("ERROR: bake method not found in " + TARGET_ENTRY);
            System.exit(2);
        }

        boolean already = hasHelper(cn) && hasPatchedCall(bake);
        if (checkOnly) {
            if (already) {
                System.out.println("CHECK OK: " + jarPath.getFileName() + " (oalgo$fluidLightEmission present and wired, 0 problem(s)).");
                System.exit(0);
            } else {
                System.out.println("CHECK FAILED: " + jarPath.getFileName() + " (unpatched CloggrumBucketModel.bake).");
                System.exit(1);
            }
        }

        if (already) {
            System.out.println("ALREADY_PATCHED: " + jarPath.getFileName() + " (0 changes).");
            System.exit(0);
        }

        int replaced = 0;
        for (AbstractInsnNode n = bake.instructions.getFirst(); n != null; ) {
            if (isTargetSeq(n)) {
                AbstractInsnNode m1 = nextReal(n);
                AbstractInsnNode m2 = nextReal(m1);
                AbstractInsnNode m3 = nextReal(m2);
                AbstractInsnNode after = m3.getNext();
                bake.instructions.remove(m1);
                bake.instructions.remove(m2);
                bake.instructions.remove(m3);
                bake.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, TARGET_OWNER, HELPER_NAME, HELPER_DESC, false));
                replaced++;
                n = after;
            } else {
                n = n.getNext();
            }
        }
        if (replaced != 1) {
            System.err.println("ERROR: expected 1 createLegacyBlock().getLightEmission() call site in bake, found " + replaced);
            System.exit(2);
        }
        if (!hasHelper(cn)) {
            cn.methods.add(buildHelper());
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patchedBytes = cw.toByteArray();

        // Verify bytecode structure, stack discipline, and frames with BasicVerifier (no MC classpath required)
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
        System.out.println("PATCHED: " + jarPath.getFileName() + " (CloggrumBucketModel.bake " + origBytes.length + " -> " + patchedBytes.length + " B).");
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
    ap = argparse.ArgumentParser(description="Fix CloggrumBucketModel.bake NPE on fluids with null block Supplier.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Undergarden jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Undergarden jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    jar_path = resolve_jar(args.apply or args.check)
    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="p3b_ug_bucket_") as td:
        src = Path(td) / "PatchUgBucketNpe.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchUgBucketNpe", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
