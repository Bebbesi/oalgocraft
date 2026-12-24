#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher eliminating the #1 Server-thread CPU hotspot in #2805 / #2809:
  AdAstra-Suite-26.4.jar :: earth/terrarium/adastra/common/planets/AdAstraData
  (`getPlanet` / `isPlanet` / `isSpace`: 23 Server-thread JFR samples in 60s).

Adds a thread-safe, reload-invalidated volatile 2-slot identity cache `OALGO$PLANET_CACHE`
(`Object[] { ResourceKey key, Planet value }`):
  - `getPlanet(ResourceKey)`: O(1) reference-identity hit (`c != null && c[0] == key`) with zero
    allocation on hits; populates immutable `Object[2]` only on dimension switch / cold miss.
  - `isPlanet(ResourceKey)`: delegates to `getPlanet(key) != null`.
  - `isSpace(ResourceKey)`: delegates to `Planet p = getPlanet(key); return p != null && p.isSpace();`
    (eliminating the vanilla double HashMap lookup `containsKey` + `get`).
  - `apply(...)` & `setPlanets(...)`: invalidates `OALGO$PLANET_CACHE = null` on entry and exit.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ADASTRA_DEFAULT = r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchAdAstraPlanetCache {
    private static final String OWNER = "earth/terrarium/adastra/common/planets/AdAstraData";
    private static final String CLASS_ENTRY = OWNER + ".class";
    private static final String CACHE_FIELD = "OALGO$PLANET_CACHE";
    private static final String RK_DESC = "Lnet/minecraft/resources/ResourceKey;";
    private static final String PLANET_INTERNAL = "earth/terrarium/adastra/api/planets/Planet";
    private static final String PLANET_DESC = "L" + PLANET_INTERNAL + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchAdAstraPlanetCache <check|apply> <jarPath>");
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
                System.err.println("Target entry missing: " + CLASS_ENTRY);
                System.exit(2);
            }
            try (InputStream in = zf.getInputStream(ze)) {
                origBytes = in.readAllBytes();
            }
        }

        boolean alreadyPatched = isPatched(origBytes);
        if ("check".equals(mode)) {
            System.out.println("ADASTRA_PLANET_CACHE_CHECK=" + (alreadyPatched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (alreadyPatched) {
            System.out.println("ADASTRA_PLANET_CACHE_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }

        byte[] patchedBytes = patchClass(origBytes);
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
                    zos.write(patchedBytes);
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
        System.out.println("ADASTRA_PLANET_CACHE_APPLY=PATCHED");
    }

    private static boolean isPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
        for (FieldNode f : cn.fields) {
            if (CACHE_FIELD.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                CACHE_FIELD,
                "[Ljava/lang/Object;",
                null,
                null));

        boolean patchedGet = false;
        boolean patchedIsPlanet = false;
        boolean patchedIsSpace = false;
        boolean patchedApply = false;
        boolean patchedSet = false;

        for (MethodNode m : cn.methods) {
            if ("getPlanet".equals(m.name) && ("(" + RK_DESC + ")" + PLANET_DESC).equals(m.desc)) {
                rewriteGetPlanet(m);
                patchedGet = true;
            } else if ("isPlanet".equals(m.name) && ("(" + RK_DESC + ")Z").equals(m.desc)) {
                rewriteIsPlanet(m);
                patchedIsPlanet = true;
            } else if ("isSpace".equals(m.name) && ("(" + RK_DESC + ")Z").equals(m.desc)) {
                rewriteIsSpace(m);
                patchedIsSpace = true;
            } else if ("apply".equals(m.name)
                    && "(Ljava/util/Map;Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)V".equals(m.desc)) {
                insertCacheClear(m);
                patchedApply = true;
            } else if ("setPlanets".equals(m.name) && "(Ljava/util/Map;)V".equals(m.desc)) {
                insertCacheClear(m);
                patchedSet = true;
            }
        }

        if (!patchedGet || !patchedIsPlanet || !patchedIsSpace || !patchedApply || !patchedSet) {
            throw new IllegalStateException(
                    "Unexpected AdAstraData shape: get=" + patchedGet
                            + " isPlanet=" + patchedIsPlanet
                            + " isSpace=" + patchedIsSpace
                            + " apply=" + patchedApply
                            + " set=" + patchedSet);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void rewriteGetPlanet(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        // local 0: ResourceKey key
        // local 1: Object[] c
        // local 2: Planet p
        LabelNode cacheMiss = new LabelNode();

        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, CACHE_FIELD, "[Ljava/lang/Object;"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, cacheMiss));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, cacheMiss));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PLANET_INTERNAL));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));

        m.instructions.add(cacheMiss);
        m.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 1, new Object[] { "[Ljava/lang/Object;" }, 0, null));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "PLANETS", "Ljava/util/Map;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PLANET_INTERNAL));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // OALGO$PLANET_CACHE = new Object[] { key, p };
        m.instructions.add(new InsnNode(Opcodes.ICONST_2));
        m.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.AASTORE));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.AASTORE));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, CACHE_FIELD, "[Ljava/lang/Object;"));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void rewriteIsPlanet(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        LabelNode notFound = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, OWNER, "getPlanet", "(" + RK_DESC + ")" + PLANET_DESC, false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, notFound));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(notFound);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void rewriteIsSpace(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        // local 0: ResourceKey key, local 1: Planet p
        LabelNode retFalse = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, OWNER, "getPlanet", "(" + RK_DESC + ")" + PLANET_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, PLANET_INTERNAL, "isSpace", "()Z", false));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(retFalse);
        m.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 1, new Object[] { PLANET_INTERNAL }, 0, null));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void insertCacheClear(MethodNode m) {
        // Clear at method head
        InsnList headClear = new InsnList();
        headClear.add(new InsnNode(Opcodes.ACONST_NULL));
        headClear.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, CACHE_FIELD, "[Ljava/lang/Object;"));
        m.instructions.insert(headClear);

        // Clear before every RETURN
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                InsnList tailClear = new InsnList();
                tailClear.add(new InsnNode(Opcodes.ACONST_NULL));
                tailClear.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, CACHE_FIELD, "[Ljava/lang/Object;"));
                m.instructions.insertBefore(insn, tailClear);
            }
        }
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
    parser = argparse.ArgumentParser(description="Patch AdAstraData.getPlanet/isPlanet/isSpace with volatile identity cache")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("--jar", default=ADASTRA_DEFAULT)
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    jdk_bin = find_jdk_bin()
    asm_cp = find_asm_cp()

    with tempfile.TemporaryDirectory(prefix="oalgo_adastra_cache_") as td:
        work_dir = Path(td)
        src = work_dir / "PatchAdAstraPlanetCache.java"
        src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
        c = subprocess.run([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stdout + c.stderr, file=sys.stderr)
            return 2
        r = subprocess.run(
            [str(jdk_bin / "java.exe"), "-cp", str(work_dir) + os.pathsep + asm_cp, "PatchAdAstraPlanetCache", mode, args.jar],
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
