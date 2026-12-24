#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher eliminating the P0 37,461.3 MiB / 60s (~624 MiB/s)
CallbackInfoReturnable allocation storm on Identifier.validPathChar(C)Z (#2867 / #2868):

  iris-neoforge-1.12.5+mc26.4.1.jar :: net/irisshaders/iris/mixin/texture/MixinIdentifier
  - Converts `iris$allowInvalidPaths(C, CallbackInfoReturnable)` from
    `@Inject(method="validPathChar", at=@At("HEAD"), cancellable=true)` to zero-alloc
    `@ModifyReturnValue(method="validPathChar", at=@At("RETURN"))`:
      `private static boolean iris$allowInvalidPaths(boolean original, char c)`
      `{ return original || (c >= 'A' && c <= 'Z'); }`
  - Converts `iris$blockDUMMY(String, CallbackInfoReturnable)` from
    `@Inject(method="isValidPath", at=@At("HEAD"), cancellable=true)` to zero-alloc
    `@ModifyReturnValue(method="isValidPath", at=@At("RETURN"))`:
      `private static boolean iris$blockDUMMY(boolean original, String s)`
      `{ return original && !"DUMMY".equals(s); }`

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

IRIS_DEFAULT = r"C:\oalgocraft\_build\iris-staged\iris-neoforge-1.12.5+mc26.4.1.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchIrisValidPathChar {
    private static final String OWNER = "net/irisshaders/iris/mixin/texture/MixinIdentifier";
    private static final String CLASS_ENTRY = OWNER + ".class";
    private static final String MRV_DESC = "Lcom/llamalad7/mixinextras/injector/ModifyReturnValue;";
    private static final String AT_DESC = "Lorg/spongepowered/asm/mixin/injection/At;";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchIrisValidPathChar <check|apply> <jarPath>");
            System.exit(2);
        }
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        byte[] origBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(CLASS_ENTRY);
            if (ze == null) {
                System.err.println("Missing " + CLASS_ENTRY);
                System.exit(2);
            }
            try (InputStream in = zf.getInputStream(ze)) {
                origBytes = in.readAllBytes();
            }
        }

        boolean patched = isPatched(origBytes);
        if ("check".equals(mode)) {
            System.out.println("IRIS_VALIDPATHCHAR_CHECK=" + (patched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(patched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (patched) {
            System.out.println("IRIS_VALIDPATHCHAR_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }

        byte[] newBytes = patchClass(origBytes);
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                ZipEntry outE = new ZipEntry(e.getName());
                outE.setTime(e.getTime());
                if (e.getName().equals(CLASS_ENTRY)) {
                    zos.putNextEntry(outE);
                    zos.write(newBytes);
                    zos.closeEntry();
                } else {
                    if (e.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(e.getSize());
                        outE.setCompressedSize(e.getCompressedSize());
                        outE.setCrc(e.getCrc());
                    }
                    zos.putNextEntry(outE);
                    try (InputStream in = zf.getInputStream(e)) {
                        in.transferTo(zos);
                    }
                    zos.closeEntry();
                }
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        System.out.println("IRIS_VALIDPATHCHAR_APPLY=PATCHED");
    }

    private static boolean isPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
        boolean okAllow = false;
        boolean okDummy = false;
        for (MethodNode m : cn.methods) {
            if ("iris$allowInvalidPaths".equals(m.name) && "(ZC)Z".equals(m.desc)) {
                okAllow = true;
            }
            if ("iris$blockDUMMY".equals(m.name) && "(ZLjava/lang/String;)Z".equals(m.desc)) {
                okDummy = true;
            }
        }
        return okAllow && okDummy;
    }

    private static AnnotationNode makeModifyReturnValue(String targetMethod) {
        AnnotationNode at = new AnnotationNode(AT_DESC);
        at.values = new ArrayList<>(List.of("value", "RETURN"));
        AnnotationNode mrv = new AnnotationNode(MRV_DESC);
        mrv.values = new ArrayList<>(List.of(
                "method", new ArrayList<>(List.of(targetMethod)),
                "at", new ArrayList<>(List.of(at))));
        return mrv;
    }

    private static byte[] patchClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean patchedAllow = false;
        boolean patchedDummy = false;

        for (MethodNode m : cn.methods) {
            if ("iris$allowInvalidPaths".equals(m.name)
                    && "(CLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V".equals(m.desc)) {
                m.desc = "(ZC)Z";
                m.signature = null;
                m.localVariables = null;
                m.tryCatchBlocks.clear();
                m.instructions.clear();
                m.visibleAnnotations = new ArrayList<>(List.of(makeModifyReturnValue("validPathChar")));

                // local 0: boolean original, local 1: char c
                // return original || (c >= 65 && c <= 90);
                LabelNode retTrue = new LabelNode();
                LabelNode retFalse = new LabelNode();
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 65));
                m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, retFalse));
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 90));
                m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, retFalse));

                m.instructions.add(retTrue);
                m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.add(new InsnNode(Opcodes.ICONST_1));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));

                m.instructions.add(retFalse);
                m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));
                patchedAllow = true;
            } else if ("iris$blockDUMMY".equals(m.name)
                    && "(Ljava/lang/String;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V".equals(m.desc)) {
                m.desc = "(ZLjava/lang/String;)Z";
                m.signature = null;
                m.localVariables = null;
                m.tryCatchBlocks.clear();
                m.instructions.clear();
                m.visibleAnnotations = new ArrayList<>(List.of(makeModifyReturnValue("isValidPath")));

                // local 0: boolean original, local 1: String s
                // return original && !"DUMMY".equals(s);
                LabelNode retFalse = new LabelNode();
                m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                m.instructions.add(new LdcInsnNode("DUMMY"));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
                m.instructions.add(new InsnNode(Opcodes.ICONST_1));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));

                m.instructions.add(retFalse);
                m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));
                patchedDummy = true;
            }
        }

        if (!patchedAllow || !patchedDummy) {
            throw new IllegalStateException("Unexpected MixinIdentifier shape: allow=" + patchedAllow + " dummy=" + patchedDummy);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk_bin() -> Path:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) / "bin",
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ]
    for c in candidates:
        if (c / "javac.exe").is_file() and (c / "java.exe").is_file():
            return c
    raise FileNotFoundError("JDK 25 javac/java not found")


def find_asm_cp() -> str:
    asm_dirs = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    jars: list[str] = []
    for root in asm_dirs:
        if root.is_dir():
            for name in ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9."):
                for p in sorted(root.rglob(f"{name}*.jar")):
                    if not p.name.endswith(("-sources.jar", "-javadoc.jar")):
                        jars.append(str(p))
                        break
        if len(jars) >= 2:
            break
    if len(jars) < 2:
        raise FileNotFoundError(f"OW2 ASM 9.x jars not found (found: {jars})")
    return os.pathsep.join(jars)


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert Iris MixinIdentifier to zero-alloc @ModifyReturnValue")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("--jar", default=IRIS_DEFAULT)
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    jdk_bin = find_jdk_bin()
    asm_cp = find_asm_cp()

    with tempfile.TemporaryDirectory(prefix="oalgo_iris_vpc_") as td:
        work_dir = Path(td)
        src = work_dir / "PatchIrisValidPathChar.java"
        src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
        c = subprocess.run([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stdout + c.stderr, file=sys.stderr)
            return 2
        r = subprocess.run(
            [str(jdk_bin / "java.exe"), "-cp", str(work_dir) + os.pathsep + asm_cp, "PatchIrisValidPathChar", mode, args.jar],
            capture_output=True,
            text=True,
        )
        if r.stdout.strip():
            print(r.stdout.strip())
        if r.stderr.strip():
            print(r.stderr.strip(), file=sys.stderr)
        return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
