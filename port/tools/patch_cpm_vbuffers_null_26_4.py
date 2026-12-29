#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.11 patcher for CPM VBuffers null-RenderType NPE (#6327).

Root cause (CustomPlayerModels-26.4-0.6.28c.jar):
  When a player wearing a CPM skin has a modded entity layer whose RenderType maps to a
  null NativeRenderType (e.g., Supplementaries' SlimedLayer during Iris shadow passes),
  `VBuffers.getBuffer(RenderTypes, E)` passes `null` to `VBuffers.getBuffer(NativeRenderType)`,
  which checks `type == NativeRenderType.DISABLE` and immediately dereferences
  `type.nativeType`, crashing with:
    NullPointerException: Cannot read field "nativeType" because "type" is null
      at com.tom.cpl.render.VBuffers.getBuffer(VBuffers.java:31)
      at com.tom.cpl.render.VBuffers.getBuffer(VBuffers.java:39)

Fix (idempotent, zero COMPUTE_FRAMES, explicit F_NEW frames):
  1. `com/tom/cpl/render/VBuffers.getBuffer(NativeRenderType)`:
     Returns `VertexBuffer.NULL` immediately when `type == null` (without inserting `null`
     into `this.buffers`, preventing downstream NPEs in `finishAll()`).
  2. `com/tom/cpl/render/VBuffers.getBuffer(RenderTypes, Enum)`:
     Returns `VertexBuffer.NULL` immediately when `renderTypes == null || mode == null`.

Usage:
  python port/tools/patch_cpm_vbuffers_null_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_cpm_vbuffers_null_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]
Exit codes: 0 patched/up-to-date, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

TARGET_JAR = "CustomPlayerModels-26.4-0.6.28c.jar"
TARGET_ENTRY = "com/tom/cpl/render/VBuffers.class"

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchCpmVBuffers {
    static final String VBUFFERS = "com/tom/cpl/render/VBuffers";
    static final String NRT = "com/tom/cpl/render/VBuffers$NativeRenderType";
    static final String VB = "com/tom/cpl/render/VertexBuffer";
    static final String RT = "com/tom/cpl/render/RenderTypes";
    static final String MARKER = "oalgo$CPM_VBUF_NULL_V1";

    public static void main(String[] args) {
        try {
            if (args.length != 2) {
                throw new IllegalArgumentException("Usage: PatchCpmVBuffers <check|apply> <jar>");
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            Path jarPath = Path.of(args[1]);
            boolean changed = process(jarPath, apply);
            System.out.printf("JAR=%s mode=%s changed=%s%n", jarPath.getFileName(), args[0], changed);
            if (!apply && changed) System.exit(1);
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static boolean process(Path jarPath, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> data = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (data.containsKey(nm)) continue;
                entries.add(ze);
                data.put(nm, zis.readAllBytes());
            }
        }
        byte[] raw = data.get("com/tom/cpl/render/VBuffers.class");
        if (raw == null) throw new IllegalStateException("PRECONDITION: missing VBuffers.class");

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        for (FieldNode fn : cn.fields) {
            if (MARKER.equals(fn.name)) return false;
        }
        if (!apply) return true;

        MethodNode m1 = findMethod(cn, "getBuffer", "(L" + NRT + ";)L" + VB + ";");
        MethodNode m2 = findMethod(cn, "getBuffer", "(L" + RT + ";Ljava/lang/Enum;)L" + VB + ";");
        if (m1 == null || m2 == null) {
            throw new IllegalStateException("PRECONDITION: missing VBuffers.getBuffer overloads");
        }

        // 1. Prepend: if (type == null) return VertexBuffer.NULL;
        {
            LabelNode lOk = new LabelNode();
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 1));
            p.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            p.add(new FieldInsnNode(Opcodes.GETSTATIC, VB, "NULL", "L" + VB + ";"));
            p.add(new InsnNode(Opcodes.ARETURN));
            p.add(lOk);
            p.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{VBUFFERS, NRT}, 0, new Object[]{}));
            m1.instructions.insert(p);
        }

        // 2. Prepend: if (renderTypes == null || mode == null) return VertexBuffer.NULL;
        {
            LabelNode lNull = new LabelNode();
            LabelNode lOk = new LabelNode();
            InsnList p = new InsnList();
            p.add(new VarInsnNode(Opcodes.ALOAD, 1));
            p.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            p.add(new VarInsnNode(Opcodes.ALOAD, 2));
            p.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            p.add(lNull);
            p.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{VBUFFERS, RT, "java/lang/Enum"}, 0, new Object[]{}));
            p.add(new FieldInsnNode(Opcodes.GETSTATIC, VB, "NULL", "L" + VB + ";"));
            p.add(new InsnNode(Opcodes.ARETURN));
            p.add(lOk);
            p.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{VBUFFERS, RT, "java/lang/Enum"}, 0, new Object[]{}));
            m2.instructions.insert(p);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)));

        // Duplicate field/method check + CheckClassAdapter + BasicVerifier
        Set<String> fkeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fkeys.add(fn.name + ":" + fn.desc)) throw new IllegalStateException("Dup field: " + fn.name + fn.desc);
        }
        Set<String> mkeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!mkeys.add(mn.name + ":" + mn.desc)) throw new IllegalStateException("Dup method: " + mn.name + mn.desc);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(outBytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            an.analyze(chk.name, mn);
        }
        data.put("com/tom/cpl/render/VBuffers.class", outBytes);

        ByteArrayOutputStream baos = new ByteArrayOutputStream(orig.length + 4096);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSig(nm)) continue;
                byte[] b = data.get(nm);
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) out.setLastModifiedTime(ze.getLastModifiedTime());
                int method = (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED || nm.startsWith("META-INF/jarjar/"))
                    ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(b.length);
                    out.setCompressedSize(b.length);
                    CRC32 crc = new CRC32();
                    crc.update(b);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!ze.isDirectory()) zos.write(b);
                zos.closeEntry();
            }
        }
        Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".cpmtmp");
        Files.write(tmp, baos.toByteArray());
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) { is.readAllBytes(); }
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        return true;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean isSig(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }
}
"""


def _resolve(inputs: list[Path]) -> list[Path]:
    found: list[Path] = []
    for inp in inputs:
        if inp.is_dir():
            p = inp / TARGET_JAR
            if p.is_file():
                found.append(p)
        elif inp.is_file() and inp.name == TARGET_JAR:
            found.append(inp)
        elif not inp.exists():
            raise FileNotFoundError(f"Missing input: {inp}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fix CPM VBuffers.getBuffer null NativeRenderType NPE (#6327)")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args(argv)

    targets = _resolve(args.inputs)
    if not targets:
        print(f"No {TARGET_JAR} found in inputs.")
        return 0
    mode = "apply" if args.apply else "check"
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory(prefix="oalgo_cpm_vb_") as td:
        sf = Path(td) / "PatchCpmVBuffers.java"
        sf.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
        sep = ";" if sys.platform == "win32" else ":"
        comp = subprocess.run([javac, "--release", "21", "-cp", asm_cp, str(sf)],
                              cwd=td, capture_output=True, text=True, errors="replace")
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2
        for jar in targets:
            r = subprocess.run([java, "-cp", f"{td}{sep}{asm_cp}", "PatchCpmVBuffers", mode, str(jar)],
                               capture_output=True, text=True, errors="replace")
            sys.stdout.write(r.stdout)
            if r.stderr:
                sys.stderr.write(r.stderr)
            if r.returncode == 2:
                return 2
            if r.returncode == 1:
                pending = True
            elif mode == "apply":
                verify_zip_integrity(jar)
    return 1 if (mode == "check" and pending) else 0


if __name__ == "__main__":
    raise SystemExit(main())
