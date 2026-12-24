#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher eliminating DistantHorizons idle Render-thread (3.9%) and
background client-tick/LOD-queue (8.2% JVM CPU) overhead when DH rendering is disabled (#2834):

  DistantHorizons-3.4.1-26.4-fabric-neoforge.jar:
  1. com/seibel/distanthorizons/core/api/internal/ClientApi:
     - Adds `public static boolean oalgo$isRenderingDisabled()` checking
       `Config.Client.Advanced.Debugging.rendererMode.get() == EDhApiRendererMode.DISABLED`
       or `!Boolean.TRUE.equals(Config.Client.quickEnableRendering.get())`.
     - Inserts immediate return at entry of `renderLodLayer(boolean)` when
       `!this.rendererDisabledBecauseOfExceptions && oalgo$isRenderingDisabled()`, skipping
       profiler push/pop, RenderThreadTaskHandler, and RENDER_PARAMS.update() every frame.
     - Inserts immediate return at entry of `renderFadePass(EDhApiMcRenderingFadeMode)` when
       `oalgo$isRenderingDisabled()`.
  2. com/seibel/distanthorizons/core/level/ClientLevelModule:
     - Inserts immediate return at entry of `clientTick()` when
       `ClientApi.oalgo$isRenderingDisabled()`, halting background LodQuadTree / LOD rebuild
       queueing while DH rendering is OFF.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DH_DEFAULT = r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchDhIdleFastpath {
    private static final String CLIENT_API = "com/seibel/distanthorizons/core/api/internal/ClientApi";
    private static final String CLIENT_API_ENTRY = CLIENT_API + ".class";
    private static final String CLIENT_LEVEL_MOD = "com/seibel/distanthorizons/core/level/ClientLevelModule";
    private static final String CLIENT_LEVEL_MOD_ENTRY = CLIENT_LEVEL_MOD + ".class";
    private static final String HELPER_NAME = "oalgo$isRenderingDisabled";
    private static final String HELPER_DESC = "()Z";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchDhIdleFastpath <check|apply> <jarPath>");
            System.exit(2);
        }
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        byte[] apiBytes;
        byte[] clmBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e1 = zf.getEntry(CLIENT_API_ENTRY);
            ZipEntry e2 = zf.getEntry(CLIENT_LEVEL_MOD_ENTRY);
            if (e1 == null || e2 == null) {
                System.err.println("Target entry missing in JAR");
                System.exit(2);
            }
            try (InputStream in = zf.getInputStream(e1)) { apiBytes = in.readAllBytes(); }
            try (InputStream in = zf.getInputStream(e2)) { clmBytes = in.readAllBytes(); }
        }

        boolean alreadyPatched = isApiPatched(apiBytes) && isClmPatched(clmBytes);
        if ("check".equals(mode)) {
            System.out.println("DH_IDLE_FASTPATH_CHECK=" + (alreadyPatched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (alreadyPatched) {
            System.out.println("DH_IDLE_FASTPATH_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }

        byte[] newApi = isApiPatched(apiBytes) ? apiBytes : patchApi(apiBytes);
        byte[] newClm = isClmPatched(clmBytes) ? clmBytes : patchClm(clmBytes);

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                ZipEntry outE = new ZipEntry(e.getName());
                outE.setTime(e.getTime());
                if (e.getName().equals(CLIENT_API_ENTRY)) {
                    zos.putNextEntry(outE);
                    zos.write(newApi);
                    zos.closeEntry();
                } else if (e.getName().equals(CLIENT_LEVEL_MOD_ENTRY)) {
                    zos.putNextEntry(outE);
                    zos.write(newClm);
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
        System.out.println("DH_IDLE_FASTPATH_APPLY=PATCHED");
    }

    private static boolean isApiPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
        for (MethodNode m : cn.methods) {
            if (HELPER_NAME.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isClmPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        for (MethodNode m : cn.methods) {
            if ("clientTick".equals(m.name) && "()V".equals(m.desc)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && CLIENT_API.equals(mi.owner)
                            && HELPER_NAME.equals(mi.name)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchApi(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        // 1. Add public static boolean oalgo$isRenderingDisabled()
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode checkQuick = new LabelNode();
        LabelNode retTrue = new LabelNode();

        // if (Config.Client.Advanced.Debugging.rendererMode.get() == EDhApiRendererMode.DISABLED) return true;
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "com/seibel/distanthorizons/core/config/Config$Client$Advanced$Debugging",
                "rendererMode",
                "Lcom/seibel/distanthorizons/core/config/types/ConfigEntry;"));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "com/seibel/distanthorizons/core/config/types/ConfigEntry",
                "get",
                "()Ljava/lang/Object;",
                false));
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "com/seibel/distanthorizons/api/enums/rendering/EDhApiRendererMode",
                "DISABLED",
                "Lcom/seibel/distanthorizons/api/enums/rendering/EDhApiRendererMode;"));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, checkQuick));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));

        // return !Boolean.TRUE.equals(Config.Client.quickEnableRendering.get());
        helper.instructions.add(checkQuick);
        helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "com/seibel/distanthorizons/core/config/Config$Client",
                "quickEnableRendering",
                "Lcom/seibel/distanthorizons/core/config/types/ConfigEntry;"));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "com/seibel/distanthorizons/core/config/types/ConfigEntry",
                "get",
                "()Ljava/lang/Object;",
                false));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));

        helper.instructions.add(retTrue);
        helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        boolean patchedLod = false;
        boolean patchedFade = false;
        for (MethodNode m : cn.methods) {
            if ("renderLodLayer".equals(m.name) && "(Z)V".equals(m.desc)) {
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, CLIENT_API, "rendererDisabledBecauseOfExceptions", "Z"));
                guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_API, HELPER_NAME, HELPER_DESC, false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.insert(guard);
                patchedLod = true;
            } else if ("renderFadePass".equals(m.name)
                    && "(Lcom/seibel/distanthorizons/api/enums/config/EDhApiMcRenderingFadeMode;)V".equals(m.desc)) {
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_API, HELPER_NAME, HELPER_DESC, false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.insert(guard);
                patchedFade = true;
            }
        }
        if (!patchedLod || !patchedFade) {
            throw new IllegalStateException("Unexpected ClientApi shape: lod=" + patchedLod + " fade=" + patchedFade);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchClm(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean patchedTick = false;
        for (MethodNode m : cn.methods) {
            if ("clientTick".equals(m.name) && "()V".equals(m.desc)) {
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_API, HELPER_NAME, HELPER_DESC, false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.insert(guard);
                patchedTick = true;
                break;
            }
        }
        if (!patchedTick) {
            throw new IllegalStateException("clientTick()V not found in ClientLevelModule");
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
    parser = argparse.ArgumentParser(description="Patch DistantHorizons idle fast-path when rendering is disabled")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("--jar", default=DH_DEFAULT)
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    jdk_bin = find_jdk_bin()
    asm_cp = find_asm_cp()

    with tempfile.TemporaryDirectory(prefix="oalgo_dh_idle_") as td:
        work_dir = Path(td)
        src = work_dir / "PatchDhIdleFastpath.java"
        src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
        c = subprocess.run([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stdout + c.stderr, file=sys.stderr)
            return 2
        r = subprocess.run(
            [str(jdk_bin / "java.exe"), "-cp", str(work_dir) + os.pathsep + asm_cp, "PatchDhIdleFastpath", mode, args.jar],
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
