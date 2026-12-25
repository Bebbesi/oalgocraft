#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug/alloc/thread-safety patcher for PerfUtils-Suite-26.4.jar.

Preserves PacketFixer Varint21FrameDecoderMixin fix and fixes:
  1. com/builtbroken/ai/improvements/modifier/ModifierSystem.onEntityJoinWorld: skip client-side entities
     (prevents mutating lookControl and running AI filter chain on client entities).
  2. com/builtbroken/ai/improvements/modifier/ModifierSystem.replaceLookHelper: fast-path check
     filterList().get().isEmpty() before allocating BuiltInRegistries.ENTITY_TYPE.getKey(...).toString()
     on every mob spawn.
  3. com/builtbroken/ai/improvements/modifier/filters/FilterLayer.handle: iterate only `i < this.size`
     instead of filling unused tail slots with NoopNode.INSTANCE and invoking them on every entity join.
  4. bl4ckscor3/mod/sit/SitUtil: use ConcurrentHashMap (keeping Map field descriptor) for thread safety.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames (never COMPUTE_FRAMES),
CheckClassAdapter, deterministic timestamps, preserves ZIP_STORED on META-INF/jarjar/*.jar, and checks testzip().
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

from jar_tools import find_asm_classpath, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\PerfUtils-Suite-26.4.jar")

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class PerfUtilsReworkPatch {
    private static final String MOD_SYS = "com/builtbroken/ai/improvements/modifier/ModifierSystem.class";
    private static final String FILTER_LAYER = "com/builtbroken/ai/improvements/modifier/filters/FilterLayer.class";
    private static final String SIT_UTIL = "bl4ckscor3/mod/sit/SitUtil.class";

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) return true;
        }
        return false;
    }

    private static byte[] patchModifierSystem(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mJoin = findMethod(cn, "onEntityJoinWorld", "(Lnet/neoforged/neoforge/event/entity/EntityJoinLevelEvent;)V");
        MethodNode mLook = findMethod(cn, "replaceLookHelper", "(Lnet/minecraft/world/entity/Mob;)Lcom/builtbroken/ai/improvements/modifier/filters/FilterResult;");
        boolean joinDone = hasCall(mJoin, "net/minecraft/world/level/Level", "isClientSide");
        boolean lookDone = hasCall(mLook, "java/util/List", "isEmpty");
        if (joinDone && lookDone) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        if (!joinDone) {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/entity/EntityJoinLevelEvent", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lCont);
            guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/neoforged/neoforge/event/entity/EntityJoinLevelEvent"}, 0, new Object[0]));
            mJoin.instructions.insert(guard);
        }

        if (!lookDone) {
            // Find `ALOAD 1; GETSTATIC ENTITY_TYPE; ...; INVOKEVIRTUAL isFiltered; IFEQ <after>`
            MethodInsnNode isFilt = null;
            for (AbstractInsnNode n : mLook.instructions) {
                if (n instanceof MethodInsnNode mi && "isFiltered".equals(mi.name)) {
                    isFilt = mi;
                    break;
                }
            }
            if (isFilt == null || !(isFilt.getNext() instanceof JumpInsnNode ifeq) || ifeq.getOpcode() != Opcodes.IFEQ) {
                throw new IllegalStateException("Unexpected isFiltered site in replaceLookHelper");
            }
            AbstractInsnNode start = isFilt;
            while (start != null && !(start instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
                start = start.getPrevious();
            }
            if (start == null) throw new IllegalStateException("ALOAD 1 before isFiltered not found");
            AbstractInsnNode retDidNothing = ifeq.getNext(); // GETSTATIC DID_NOTHING; ARETURN
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lProceed = ifeq.label;
            LabelNode lFiltered = new LabelNode();
            Object[] locals2 = new Object[]{
                "net/minecraft/world/entity/Mob",
                "com/builtbroken/ai/improvements/ConfigMain$FilteredConfigValue"
            };
            InsnList fast = new InsnList();
            fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
            fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "com/builtbroken/ai/improvements/ConfigMain$FilteredConfigValue", "filterList",
                "()Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;", false));
            fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
            fast.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            fast.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            // Empty list -> filtered iff isAllowlist.get() == true (avoids Identifier.toString() alloc!)
            fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
            fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "com/builtbroken/ai/improvements/ConfigMain$FilteredConfigValue", "isAllowlist",
                "()Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;", false));
            fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue", "get", "()Ljava/lang/Object;", false));
            fast.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            fast.add(new JumpInsnNode(Opcodes.IFNE, lFiltered));
            fast.add(new JumpInsnNode(Opcodes.GOTO, lProceed));
            fast.add(lNonEmpty);
            fast.add(new FrameNode(Opcodes.F_NEW, 2, locals2, 0, new Object[0]));
            mLook.instructions.insertBefore(start, fast);

            InsnList filtLbl = new InsnList();
            filtLbl.add(lFiltered);
            filtLbl.add(new FrameNode(Opcodes.F_NEW, 2, locals2, 0, new Object[0]));
            mLook.instructions.insertBefore(retDidNothing, filtLbl);
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchFilterLayer(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "handle", "(Lnet/minecraft/world/entity/Entity;)Lcom/builtbroken/ai/improvements/modifier/filters/FilterResult;");
        // Check if already uses `this.size` inside handle()
        boolean hasSize = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && "com/builtbroken/ai/improvements/modifier/filters/FilterLayer".equals(fi.owner) && "size".equals(fi.name)) {
                hasSize = true;
            }
        }
        if (hasSize) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        // Replace `this.nodes.length` with `this.size` inside handle(), AND skip filling unused tail slots with NoopNode.INSTANCE
        int repLen = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fi && "nodes".equals(fi.name)
                    && next != null && next.getOpcode() == Opcodes.ARRAYLENGTH) {
                AbstractInsnNode after = next.getNext();
                mn.instructions.insertBefore(fi, new FieldInsnNode(Opcodes.GETFIELD, fi.owner, "size", "I"));
                mn.instructions.remove(fi);
                mn.instructions.remove(next);
                repLen++;
                n = after;
                continue;
            }
            n = next;
        }
        if (repLen < 2) throw new IllegalStateException("Expected >=2 nodes.length reads in FilterLayer.handle, got " + repLen);
        return writeAndVerify(cn);
    }

    private static byte[] patchSitUtil(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        MethodNode mAdd = findMethod(cn, "addSitEntity", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lbl4ckscor3/mod/sit/SitEntity;Lnet/minecraft/world/phys/Vec3;)Z");
        boolean done = hasType(cl, "java/util/concurrent/ConcurrentHashMap") && hasType(mAdd, "java/util/concurrent/ConcurrentHashMap");
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        for (MethodNode mn : new MethodNode[]{cl, mAdd}) {
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof TypeInsnNode ti && "java/util/HashMap".equals(ti.desc)) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                } else if (n instanceof MethodInsnNode mi && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                }
            }
        }
        return writeAndVerify(cn);
    }

    private static boolean hasType(MethodNode mn, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof TypeInsnNode ti && desc.equals(ti.desc)) return true;
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "--check".equals(mode);
        Path jar = Path.of(args[1]);
        Path outJar = args.length >= 3 ? Path.of(args[2]) : null;
        int[] status = new int[2];
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> required = Set.of(MOD_SYS, FILTER_LAYER, SIT_UTIL);
        Set<String> found = new HashSet<>();

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!required.contains(name)) continue;
                found.add(name);
                byte[] data;
                try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                byte[] out = switch (name) {
                    case MOD_SYS -> patchModifierSystem(data, checkOnly, status);
                    case FILTER_LAYER -> patchFilterLayer(data, checkOnly, status);
                    case SIT_UTIL -> patchSitUtil(data, checkOnly, status);
                    default -> data;
                };
                if (out != data) replacements.put(name, out);
            }
        }
        if (found.size() != required.size()) {
            throw new IllegalStateException("Missing target classes in " + jar + ": found=" + found.size() + "/" + required.size());
        }
        if (checkOnly) {
            System.out.println((status[0] == 0 ? "PATCHED" : "UNPATCHED") + " (pending=" + status[0] + ", already=" + status[1] + ")");
            System.exit(status[0] == 0 ? 0 : 1);
        }
        if (status[0] == 0) {
            System.out.println("ALREADY_PATCHED (pending=0, already=" + status[1] + ")");
            return;
        }
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(outJar)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (name.startsWith("META-INF/") && (name.endsWith(".SF") || name.endsWith(".RSA") || name.endsWith(".DSA") || name.endsWith(".EC"))) continue;
                byte[] data;
                if (replacements.containsKey(name)) data = replacements.get(name);
                else {
                    try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                }
                ZipEntry oe = new ZipEntry(name);
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                if (ze.getMethod() == ZipEntry.STORED) {
                    oe.setMethod(ZipEntry.STORED);
                    oe.setSize(data.length);
                    oe.setCompressedSize(data.length);
                    java.util.zip.CRC32 crc = new java.util.zip.CRC32();
                    crc.update(data);
                    oe.setCrc(crc.getValue());
                } else {
                    oe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
            }
        }
        System.out.println("PATCHED (updated=" + replacements.size() + ")");
    }
}
"""


def _compile_tool(work: Path) -> Path:
    javac = find_java_tool("javac")
    asm_cp = find_asm_classpath()
    src = work / "PerfUtilsReworkPatch.java"
    cls = work / "tool_classes"
    cls.mkdir()
    src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "--release", "21", "-cp", asm_cp, "-d", str(cls), str(src)], check=True)
    return cls


def _run_tool(mode: str, jar: Path, out_jar: Path | None, tool_cls: Path) -> subprocess.CompletedProcess[str]:
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    cmd = [java, "-cp", os.pathsep.join([str(tool_cls), asm_cp]), "PerfUtilsReworkPatch", mode, str(jar)]
    if out_jar is not None:
        cmd.append(str(out_jar))
    return subprocess.run(cmd, capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar: Path = args.jar
    if not (args.check or args.apply or args.self_test):
        args.check = True

    with tempfile.TemporaryDirectory(prefix="perfutils_rework_") as td:
        work = Path(td)
        tool_cls = _compile_tool(work)
        if args.check:
            r = _run_tool("--check", jar, None, tool_cls)
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            return r.returncode
        if args.self_test:
            c0, c1, c2, c1b = work / "c0.jar", work / "c1.jar", work / "c2.jar", work / "c1b.jar"
            shutil.copy2(jar, c0)
            r0 = _run_tool("--check", c0, None, tool_cls)
            r1 = _run_tool("--apply", c0, c1, tool_cls)
            if r1.returncode != 0:
                print(r1.stdout, r1.stderr)
                return 1
            chk = _run_tool("--check", c1, None, tool_cls)
            r2 = _run_tool("--apply", c1, c2, tool_cls)
            _run_tool("--apply", c0, c1b, tool_cls)
            verify_zip_integrity(c1)
            verify_zip_integrity(c1b)
            idem = chk.returncode == 0 and "ALREADY_PATCHED" in r2.stdout and not c2.exists()
            det = sha256_file(c1) == sha256_file(c1b)
            neg_jar = work / "neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as z:
                z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            neg = _run_tool("--check", neg_jar, None, tool_cls).returncode != 0
            print(f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) r1=({r1.returncode},{r1.stdout.strip()}) "
                  f"chk=({chk.returncode},{chk.stdout.strip()}) r2=({r2.returncode},{r2.stdout.strip()}) "
                  f"IDEM={idem} DET={det} NEG={neg} testzip=None sha={sha256_file(c1)}")
            return 0 if (idem and det and neg) else 1
        out = work / "out.jar"
        r = _run_tool("--apply", jar, out, tool_cls)
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        if r.returncode != 0:
            return r.returncode
        if out.exists():
            verify_zip_integrity(out)
            os.replace(out, jar)
            print(f"SHA256={sha256_file(jar)} SIZE={jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
