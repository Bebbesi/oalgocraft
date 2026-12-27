#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for PerfUtils-Suite-26.4.jar (SRV-1 & SRV-2).

Fixes two P1 SimpleBackups issues observed on 2026-12-27:
  SRV-1 (Missing chain directory NoSuchFileException):
    - de/melanx/simplebackups/BackupChain.writeMetadata:
      ensure parent directory exists (Files.createDirectories) before Files.writeString.
      (BackupChain.createChild invokes writeMetadata before returning the child path.)
    - de/melanx/simplebackups/compression/ZipCompression.makeBackup:
      ensure parent directory exists before Files.newOutputStream.
    - de/melanx/simplebackups/compression/ZstdCompression.makeBackup:
      ensure parent directory exists before Files.newOutputStream.

  SRV-2 (Windows AccessDeniedException during pre-copy vs NeoForge IOUtilities.atomicWrite):
    - de/melanx/simplebackups/compression/CompressionBase$CompressionFileVisitor:
      * visitFile: unconditionally skip *.neoforge-tmp and *.tmp alongside session.lock.
      * visitFileFailed: treat AccessDeniedException as transient alongside
        NoSuchFileException / FileNotFoundException (log debug and CONTINUE).
    - de/melanx/simplebackups/compression/CompressionBase$PreCopyFileVisitor:
      * visitFile_: replace Files.copy(Path, Path, CopyOption...) with oalgo$copyWithRetry:
        skips *.neoforge-tmp / *.tmp, reads via Files.newInputStream (which opens with
        FILE_SHARE_DELETE on Windows so atomic renames succeed), preserves lastModifiedTime
        best-effort, skips NoSuchFileException/FileNotFoundException, and retries
        AccessDeniedException up to 3 times before logging WARN and skipping.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) with explicit
F_NEW frames (no COMPUTE_FRAMES), CheckClassAdapter + BasicVerifier, fixed ZIP timestamps
(2025, 1, 1, 0, 0, 0), ZIP_STORED preserved for META-INF/jarjar/*.jar, and atomic replacement.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\log27-staged\PerfUtils-Suite-26.4.jar")
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "de/melanx/simplebackups/BackupChain.class",
    "de/melanx/simplebackups/compression/ZipCompression.class",
    "de/melanx/simplebackups/compression/ZstdCompression.class",
    "de/melanx/simplebackups/compression/CompressionBase$CompressionFileVisitor.class",
    "de/melanx/simplebackups/compression/CompressionBase$PreCopyFileVisitor.class",
)

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchLog27SimpleBackups {
    private static final String BACKUP_CHAIN = "de/melanx/simplebackups/BackupChain";
    private static final String ZIP_COMP = "de/melanx/simplebackups/compression/ZipCompression";
    private static final String ZSTD_COMP = "de/melanx/simplebackups/compression/ZstdCompression";
    private static final String FILE_VISITOR = "de/melanx/simplebackups/compression/CompressionBase$CompressionFileVisitor";
    private static final String PRECOPY_VISITOR = "de/melanx/simplebackups/compression/CompressionBase$PreCopyFileVisitor";

    private static final String HELPER_WRITE_STRING = "oalgo$writeStringEnsureParent";
    private static final String DESC_WRITE_STRING =
            "(Ljava/nio/file/Path;Ljava/lang/CharSequence;[Ljava/nio/file/OpenOption;)Ljava/nio/file/Path;";

    private static final String HELPER_NEW_OUT = "oalgo$newOutputStreamEnsureParent";
    private static final String DESC_NEW_OUT =
            "(Ljava/nio/file/Path;[Ljava/nio/file/OpenOption;)Ljava/io/OutputStream;";

    private static final String HELPER_SKIP_TRANSIENT = "oalgo$shouldSkipTransient";
    private static final String DESC_SKIP_TRANSIENT = "(Ljava/nio/file/Path;Ljava/lang/String;)Z";

    private static final String HELPER_TRANSIENT_FAIL = "oalgo$isTransientFailure";
    private static final String DESC_TRANSIENT_FAIL = "(Ljava/io/IOException;)Z";

    private static final String HELPER_IS_TEMP = "oalgo$isTempFile";
    private static final String DESC_IS_TEMP = "(Ljava/nio/file/Path;)Z";

    private static final String HELPER_COPY_RETRY = "oalgo$copyWithRetry";
    private static final String DESC_COPY_RETRY =
            "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchLog27SimpleBackups <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        int pending = 0;
        int already = 0;

        String[] relPaths = new String[] {
                BACKUP_CHAIN + ".class",
                ZIP_COMP + ".class",
                ZSTD_COMP + ".class",
                FILE_VISITOR + ".class",
                PRECOPY_VISITOR + ".class"
        };

        for (String rel : relPaths) {
            Path inPath = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(inPath);
            Result r;
            if (rel.equals(BACKUP_CHAIN + ".class")) {
                r = patchBackupChain(raw, checkOnly);
            } else if (rel.equals(ZIP_COMP + ".class")) {
                r = patchOutputStreamEnsureParent(raw, ZIP_COMP, checkOnly);
            } else if (rel.equals(ZSTD_COMP + ".class")) {
                r = patchOutputStreamEnsureParent(raw, ZSTD_COMP, checkOnly);
            } else if (rel.equals(FILE_VISITOR + ".class")) {
                r = patchFileVisitor(raw, checkOnly);
            } else {
                r = patchPreCopyVisitor(raw, checkOnly);
            }
            pending += r.pending;
            already += r.already;
            if (!checkOnly && r.modified) {
                Path outPath = outDir.resolve(rel);
                Files.createDirectories(outPath.getParent());
                Files.write(outPath, r.bytes);
            }
        }

        if (checkOnly) {
            if (pending == 0 && already == 6) {
                System.out.println("PATCHED");
                System.exit(0);
            } else {
                System.out.println("UNPATCHED pending=" + pending + " already=" + already);
                System.exit(1);
            }
        } else {
            if (pending == 0 && already == 6) {
                System.out.println("ALREADY_PATCHED");
            } else {
                System.out.println("PATCHED_OK patched=" + pending + " already=" + already);
            }
        }
    }

    private static final class Result {
        final byte[] bytes;
        final int pending;
        final int already;
        final boolean modified;

        Result(byte[] bytes, int pending, int already, boolean modified) {
            this.bytes = bytes;
            this.pending = pending;
            this.already = already;
            this.modified = modified;
        }
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode verified = new ClassNode();
        cr.accept(verified, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verified.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            analyzer.analyze(verified.name, mn);
        }
        return out;
    }

    // 1. BackupChain.writeMetadata -> ensure parent dirs before Files.writeString
    private static Result patchBackupChain(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        MethodNode mn = findMethod(cn, "writeMetadata", "()V");
        MethodInsnNode target = null;
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                if ("java/nio/file/Files".equals(mi.owner)
                        && "writeString".equals(mi.name)
                        && DESC_WRITE_STRING.equals(mi.desc)) {
                    target = mi;
                } else if (BACKUP_CHAIN.equals(mi.owner)
                        && HELPER_WRITE_STRING.equals(mi.name)
                        && DESC_WRITE_STRING.equals(mi.desc)) {
                    alreadyPatched = true;
                }
            }
        }
        if (alreadyPatched && target == null && hasMethod(cn, HELPER_WRITE_STRING, DESC_WRITE_STRING)) {
            return new Result(raw, 0, 1, false);
        }
        if (target == null) {
            throw new IllegalStateException("Files.writeString not found in BackupChain.writeMetadata");
        }
        if (checkOnly) {
            return new Result(raw, 1, 0, false);
        }
        target.owner = BACKUP_CHAIN;
        target.name = HELPER_WRITE_STRING;
        if (!hasMethod(cn, HELPER_WRITE_STRING, DESC_WRITE_STRING)) {
            addWriteStringEnsureParentHelper(cn);
        }
        return new Result(writeAndVerify(cn), 1, 0, true);
    }

    private static void addWriteStringEnsureParentHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_WRITE_STRING,
                DESC_WRITE_STRING,
                null,
                new String[] { "java/io/IOException" });
        Label lWrite = new Label();
        m.visitCode();
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getParent", "()Ljava/nio/file/Path;", true);
        m.visitVarInsn(Opcodes.ASTORE, 3);
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitJumpInsn(Opcodes.IFNULL, lWrite);
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitTypeInsn(Opcodes.ANEWARRAY, "java/nio/file/attribute/FileAttribute");
        m.visitMethodInsn(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "createDirectories",
                "(Ljava/nio/file/Path;[Ljava/nio/file/attribute/FileAttribute;)Ljava/nio/file/Path;",
                false);
        m.visitInsn(Opcodes.POP);
        m.visitLabel(lWrite);
        m.visitFrame(
                Opcodes.F_NEW,
                4,
                new Object[] {
                        "java/nio/file/Path",
                        "java/lang/CharSequence",
                        "[Ljava/nio/file/OpenOption;",
                        "java/nio/file/Path"
                },
                0,
                new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/nio/file/Files", "writeString", DESC_WRITE_STRING, false);
        m.visitInsn(Opcodes.ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    // 2 & 3. ZipCompression / ZstdCompression.makeBackup -> ensure parent dirs before Files.newOutputStream
    private static Result patchOutputStreamEnsureParent(byte[] raw, String owner, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        MethodNode mn = findMethod(
                cn,
                "makeBackup",
                "(Ljava/nio/file/Path;Ljava/nio/file/Path;Ljava/nio/file/Path;)V");
        MethodInsnNode target = null;
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                if ("java/nio/file/Files".equals(mi.owner)
                        && "newOutputStream".equals(mi.name)
                        && DESC_NEW_OUT.equals(mi.desc)) {
                    target = mi;
                } else if (owner.equals(mi.owner)
                        && HELPER_NEW_OUT.equals(mi.name)
                        && DESC_NEW_OUT.equals(mi.desc)) {
                    alreadyPatched = true;
                }
            }
        }
        if (alreadyPatched && target == null && hasMethod(cn, HELPER_NEW_OUT, DESC_NEW_OUT)) {
            return new Result(raw, 0, 1, false);
        }
        if (target == null) {
            throw new IllegalStateException("Files.newOutputStream not found in " + owner + ".makeBackup");
        }
        if (checkOnly) {
            return new Result(raw, 1, 0, false);
        }
        target.owner = owner;
        target.name = HELPER_NEW_OUT;
        if (!hasMethod(cn, HELPER_NEW_OUT, DESC_NEW_OUT)) {
            addNewOutputStreamEnsureParentHelper(cn);
        }
        return new Result(writeAndVerify(cn), 1, 0, true);
    }

    private static void addNewOutputStreamEnsureParentHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_NEW_OUT,
                DESC_NEW_OUT,
                null,
                new String[] { "java/io/IOException" });
        Label lOpen = new Label();
        m.visitCode();
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getParent", "()Ljava/nio/file/Path;", true);
        m.visitVarInsn(Opcodes.ASTORE, 2);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitJumpInsn(Opcodes.IFNULL, lOpen);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitTypeInsn(Opcodes.ANEWARRAY, "java/nio/file/attribute/FileAttribute");
        m.visitMethodInsn(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "createDirectories",
                "(Ljava/nio/file/Path;[Ljava/nio/file/attribute/FileAttribute;)Ljava/nio/file/Path;",
                false);
        m.visitInsn(Opcodes.POP);
        m.visitLabel(lOpen);
        m.visitFrame(
                Opcodes.F_NEW,
                3,
                new Object[] {
                        "java/nio/file/Path",
                        "[Ljava/nio/file/OpenOption;",
                        "java/nio/file/Path"
                },
                0,
                new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/nio/file/Files", "newOutputStream", DESC_NEW_OUT, false);
        m.visitInsn(Opcodes.ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    // 4. CompressionBase$CompressionFileVisitor:
    //    (a) visitFile: skip *.neoforge-tmp / *.tmp alongside session.lock
    //    (b) visitFileFailed: treat AccessDeniedException as transient alongside FileNotFoundException
    private static Result patchFileVisitor(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        int pending = 0;
        int already = 0;
        boolean modified = false;

        // (a) visitFile
        MethodNode visitFile = findMethod(
                cn,
                "visitFile",
                "(Ljava/nio/file/Path;Ljava/nio/file/attribute/BasicFileAttributes;)Ljava/nio/file/FileVisitResult;");
        MethodInsnNode lockTarget = null;
        boolean lockAlready = false;
        for (AbstractInsnNode insn = visitFile.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof LdcInsnNode ldc && "session.lock".equals(ldc.cst)) {
                    if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && "java/nio/file/Path".equals(mi.owner)
                            && "endsWith".equals(mi.name)
                            && "(Ljava/lang/String;)Z".equals(mi.desc)) {
                        lockTarget = mi;
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && FILE_VISITOR.equals(mi.owner)
                            && HELPER_SKIP_TRANSIENT.equals(mi.name)
                            && DESC_SKIP_TRANSIENT.equals(mi.desc)) {
                        lockAlready = true;
                    }
                }
            }
        }
        if (lockAlready && lockTarget == null && hasMethod(cn, HELPER_SKIP_TRANSIENT, DESC_SKIP_TRANSIENT)) {
            already++;
        } else if (lockTarget != null) {
            pending++;
            if (!checkOnly) {
                lockTarget.setOpcode(Opcodes.INVOKESTATIC);
                lockTarget.owner = FILE_VISITOR;
                lockTarget.name = HELPER_SKIP_TRANSIENT;
                lockTarget.desc = DESC_SKIP_TRANSIENT;
                lockTarget.itf = false;
                if (!hasMethod(cn, HELPER_SKIP_TRANSIENT, DESC_SKIP_TRANSIENT)) {
                    addShouldSkipTransientHelper(cn);
                }
                modified = true;
            }
        } else {
            throw new IllegalStateException("session.lock endsWith check not found in CompressionFileVisitor.visitFile");
        }

        // (b) visitFileFailed
        MethodNode visitFailed = findMethod(
                cn,
                "visitFileFailed",
                "(Ljava/nio/file/Path;Ljava/io/IOException;)Ljava/nio/file/FileVisitResult;");
        TypeInsnNode fnfTarget = null;
        boolean fnfAlready = false;
        for (AbstractInsnNode insn = visitFailed.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && "java/io/FileNotFoundException".equals(ti.desc)) {
                fnfTarget = ti;
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && FILE_VISITOR.equals(mi.owner)
                    && HELPER_TRANSIENT_FAIL.equals(mi.name)
                    && DESC_TRANSIENT_FAIL.equals(mi.desc)) {
                fnfAlready = true;
            }
        }
        if (fnfAlready && fnfTarget == null && hasMethod(cn, HELPER_TRANSIENT_FAIL, DESC_TRANSIENT_FAIL)) {
            already++;
        } else if (fnfTarget != null) {
            pending++;
            if (!checkOnly) {
                visitFailed.instructions.set(
                        fnfTarget,
                        new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                FILE_VISITOR,
                                HELPER_TRANSIENT_FAIL,
                                DESC_TRANSIENT_FAIL,
                                false));
                if (!hasMethod(cn, HELPER_TRANSIENT_FAIL, DESC_TRANSIENT_FAIL)) {
                    addIsTransientFailureHelper(cn);
                }
                modified = true;
            }
        } else {
            throw new IllegalStateException("FileNotFoundException instanceof not found in CompressionFileVisitor.visitFileFailed");
        }

        byte[] out = modified ? writeAndVerify(cn) : raw;
        return new Result(out, pending, already, modified);
    }

    private static void addShouldSkipTransientHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_SKIP_TRANSIENT,
                DESC_SKIP_TRANSIENT,
                null,
                null);
        Label lCheckName = new Label();
        Label lTrue = new Label();
        Label lFalse = new Label();
        m.visitCode();
        // if (path.endsWith(lockName)) return true;
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "endsWith", "(Ljava/lang/String;)Z", true);
        m.visitJumpInsn(Opcodes.IFEQ, lCheckName);
        m.visitInsn(Opcodes.ICONST_1);
        m.visitInsn(Opcodes.IRETURN);

        m.visitLabel(lCheckName);
        m.visitFrame(
                Opcodes.F_NEW,
                2,
                new Object[] { "java/nio/file/Path", "java/lang/String" },
                0,
                new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getFileName", "()Ljava/nio/file/Path;", true);
        m.visitVarInsn(Opcodes.ASTORE, 2);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitJumpInsn(Opcodes.IFNULL, lFalse);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toString", "()Ljava/lang/String;", true);
        m.visitFieldInsn(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false);
        m.visitVarInsn(Opcodes.ASTORE, 3);
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitLdcInsn(".neoforge-tmp");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false);
        m.visitJumpInsn(Opcodes.IFNE, lTrue);
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitLdcInsn(".tmp");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false);
        m.visitJumpInsn(Opcodes.IFEQ, lFalse);

        m.visitLabel(lTrue);
        m.visitFrame(
                Opcodes.F_NEW,
                4,
                new Object[] { "java/nio/file/Path", "java/lang/String", "java/nio/file/Path", "java/lang/String" },
                0,
                new Object[0]);
        m.visitInsn(Opcodes.ICONST_1);
        m.visitInsn(Opcodes.IRETURN);

        m.visitLabel(lFalse);
        m.visitFrame(
                Opcodes.F_NEW,
                3,
                new Object[] { "java/nio/file/Path", "java/lang/String", "java/nio/file/Path" },
                0,
                new Object[0]);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitInsn(Opcodes.IRETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    private static void addIsTransientFailureHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_TRANSIENT_FAIL,
                DESC_TRANSIENT_FAIL,
                null,
                null);
        Label lCheckAccess = new Label();
        Label lTrue = new Label();
        m.visitCode();
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitTypeInsn(Opcodes.INSTANCEOF, "java/io/FileNotFoundException");
        m.visitJumpInsn(Opcodes.IFNE, lTrue);
        m.visitLabel(lCheckAccess);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitTypeInsn(Opcodes.INSTANCEOF, "java/nio/file/AccessDeniedException");
        m.visitJumpInsn(Opcodes.IFNE, lTrue);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitInsn(Opcodes.IRETURN);
        m.visitLabel(lTrue);
        m.visitFrame(
                Opcodes.F_NEW,
                1,
                new Object[] { "java/io/IOException" },
                0,
                new Object[0]);
        m.visitInsn(Opcodes.ICONST_1);
        m.visitInsn(Opcodes.IRETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    // 5. CompressionBase$PreCopyFileVisitor.visitFile_:
    //    replace Files.copy(Path, Path, CopyOption...) with oalgo$copyWithRetry
    private static Result patchPreCopyVisitor(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(raw);
        MethodNode mn = findMethod(
                cn,
                "visitFile_",
                "(Ljava/nio/file/Path;Ljava/nio/file/attribute/BasicFileAttributes;)Ljava/nio/file/FileVisitResult;");
        MethodInsnNode target = null;
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                if ("java/nio/file/Files".equals(mi.owner)
                        && "copy".equals(mi.name)
                        && DESC_COPY_RETRY.equals(mi.desc)) {
                    target = mi;
                } else if (PRECOPY_VISITOR.equals(mi.owner)
                        && HELPER_COPY_RETRY.equals(mi.name)
                        && DESC_COPY_RETRY.equals(mi.desc)) {
                    alreadyPatched = true;
                }
            }
        }
        if (alreadyPatched && target == null
                && hasMethod(cn, HELPER_COPY_RETRY, DESC_COPY_RETRY)
                && hasMethod(cn, HELPER_IS_TEMP, DESC_IS_TEMP)) {
            return new Result(raw, 0, 1, false);
        }
        if (target == null) {
            throw new IllegalStateException("Files.copy not found in PreCopyFileVisitor.visitFile_");
        }
        if (checkOnly) {
            return new Result(raw, 1, 0, false);
        }
        target.owner = PRECOPY_VISITOR;
        target.name = HELPER_COPY_RETRY;
        if (!hasMethod(cn, HELPER_IS_TEMP, DESC_IS_TEMP)) {
            addIsTempFileHelper(cn);
        }
        if (!hasMethod(cn, HELPER_COPY_RETRY, DESC_COPY_RETRY)) {
            addCopyWithRetryHelper(cn);
        }
        return new Result(writeAndVerify(cn), 1, 0, true);
    }

    private static void addIsTempFileHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_IS_TEMP,
                DESC_IS_TEMP,
                null,
                null);
        Label lTrue = new Label();
        Label lFalse = new Label();
        m.visitCode();
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getFileName", "()Ljava/nio/file/Path;", true);
        m.visitVarInsn(Opcodes.ASTORE, 1);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitJumpInsn(Opcodes.IFNULL, lFalse);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toString", "()Ljava/lang/String;", true);
        m.visitFieldInsn(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false);
        m.visitVarInsn(Opcodes.ASTORE, 2);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitLdcInsn(".neoforge-tmp");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false);
        m.visitJumpInsn(Opcodes.IFNE, lTrue);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitLdcInsn(".tmp");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false);
        m.visitJumpInsn(Opcodes.IFEQ, lFalse);

        m.visitLabel(lTrue);
        m.visitFrame(
                Opcodes.F_NEW,
                3,
                new Object[] { "java/nio/file/Path", "java/nio/file/Path", "java/lang/String" },
                0,
                new Object[0]);
        m.visitInsn(Opcodes.ICONST_1);
        m.visitInsn(Opcodes.IRETURN);

        m.visitLabel(lFalse);
        m.visitFrame(
                Opcodes.F_NEW,
                2,
                new Object[] { "java/nio/file/Path", "java/nio/file/Path" },
                0,
                new Object[0]);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitInsn(Opcodes.IRETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    private static void addCopyWithRetryHelper(ClassNode cn) {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_COPY_RETRY,
                DESC_COPY_RETRY,
                null,
                new String[] { "java/io/IOException" });

        Label lNotTemp = new Label();
        Label lLoop = new Label();
        Label lTryStart = new Label();
        Label lInStart = new Label();
        Label lInEnd = new Label();
        Label lInCatch = new Label();
        Label lMtimeStart = new Label();
        Label lMtimeEnd = new Label();
        Label lMtimeCatch = new Label();
        Label lAfterMtime = new Label();
        Label lTryEnd = new Label();
        Label lCatchVanished = new Label();
        Label lCatchAccess = new Label();
        Label lSleepStart = new Label();
        Label lSleepEnd = new Label();
        Label lSleepCatch = new Label();

        m.visitTryCatchBlock(lInStart, lInEnd, lInCatch, null);
        m.visitTryCatchBlock(lMtimeStart, lMtimeEnd, lMtimeCatch, "java/io/IOException");
        m.visitTryCatchBlock(lTryStart, lTryEnd, lCatchVanished, "java/nio/file/NoSuchFileException");
        m.visitTryCatchBlock(lTryStart, lTryEnd, lCatchVanished, "java/io/FileNotFoundException");
        m.visitTryCatchBlock(lTryStart, lTryEnd, lCatchAccess, "java/nio/file/AccessDeniedException");
        m.visitTryCatchBlock(lSleepStart, lSleepEnd, lSleepCatch, "java/lang/InterruptedException");

        Object[] baseLocals = new Object[] {
                "java/nio/file/Path",
                "java/nio/file/Path",
                "[Ljava/nio/file/CopyOption;",
                Opcodes.INTEGER
        };

        m.visitCode();
        // if (oalgo$isTempFile(src)) return dst;
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, PRECOPY_VISITOR, HELPER_IS_TEMP, DESC_IS_TEMP, false);
        m.visitJumpInsn(Opcodes.IFEQ, lNotTemp);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitInsn(Opcodes.ARETURN);

        m.visitLabel(lNotTemp);
        m.visitFrame(
                Opcodes.F_NEW,
                3,
                new Object[] { "java/nio/file/Path", "java/nio/file/Path", "[Ljava/nio/file/CopyOption;" },
                0,
                new Object[0]);
        // int attempt = 0;
        m.visitInsn(Opcodes.ICONST_0);
        m.visitVarInsn(Opcodes.ISTORE, 3);

        m.visitLabel(lLoop);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 0, new Object[0]);

        m.visitLabel(lTryStart);
        // InputStream in = Files.newInputStream(src, new OpenOption[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitTypeInsn(Opcodes.ANEWARRAY, "java/nio/file/OpenOption");
        m.visitMethodInsn(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "newInputStream",
                "(Ljava/nio/file/Path;[Ljava/nio/file/OpenOption;)Ljava/io/InputStream;",
                false);
        m.visitVarInsn(Opcodes.ASTORE, 4);

        m.visitLabel(lInStart);
        // Files.copy(in, dst, new CopyOption[]{ StandardCopyOption.REPLACE_EXISTING });
        m.visitVarInsn(Opcodes.ALOAD, 4);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitInsn(Opcodes.ICONST_1);
        m.visitTypeInsn(Opcodes.ANEWARRAY, "java/nio/file/CopyOption");
        m.visitInsn(Opcodes.DUP);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitFieldInsn(
                Opcodes.GETSTATIC,
                "java/nio/file/StandardCopyOption",
                "REPLACE_EXISTING",
                "Ljava/nio/file/StandardCopyOption;");
        m.visitInsn(Opcodes.AASTORE);
        m.visitMethodInsn(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "copy",
                "(Ljava/io/InputStream;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)J",
                false);
        m.visitInsn(Opcodes.POP2);
        m.visitLabel(lInEnd);

        // in.close();
        m.visitVarInsn(Opcodes.ALOAD, 4);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false);
        m.visitJumpInsn(Opcodes.GOTO, lMtimeStart);

        // catch (Throwable t) { in.close(); throw t; }
        m.visitLabel(lInCatch);
        m.visitFrame(
                Opcodes.F_NEW,
                5,
                new Object[] {
                        "java/nio/file/Path",
                        "java/nio/file/Path",
                        "[Ljava/nio/file/CopyOption;",
                        Opcodes.INTEGER,
                        "java/io/InputStream"
                },
                1,
                new Object[] { "java/lang/Throwable" });
        m.visitVarInsn(Opcodes.ASTORE, 5);
        m.visitVarInsn(Opcodes.ALOAD, 4);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false);
        m.visitVarInsn(Opcodes.ALOAD, 5);
        m.visitInsn(Opcodes.ATHROW);

        // Best-effort preserve lastModifiedTime
        m.visitLabel(lMtimeStart);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 0, new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitTypeInsn(Opcodes.ANEWARRAY, "java/nio/file/LinkOption");
        m.visitMethodInsn(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "getLastModifiedTime",
                "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Ljava/nio/file/attribute/FileTime;",
                false);
        m.visitMethodInsn(
                Opcodes.INVOKESTATIC,
                "java/nio/file/Files",
                "setLastModifiedTime",
                "(Ljava/nio/file/Path;Ljava/nio/file/attribute/FileTime;)Ljava/nio/file/Path;",
                false);
        m.visitInsn(Opcodes.POP);
        m.visitLabel(lMtimeEnd);
        m.visitJumpInsn(Opcodes.GOTO, lAfterMtime);

        m.visitLabel(lMtimeCatch);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 1, new Object[] { "java/io/IOException" });
        m.visitInsn(Opcodes.POP);

        m.visitLabel(lAfterMtime);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 0, new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitLabel(lTryEnd);
        m.visitInsn(Opcodes.ARETURN);

        // catch (NoSuchFileException | FileNotFoundException) -> return dst;
        m.visitLabel(lCatchVanished);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 1, new Object[] { "java/io/IOException" });
        m.visitInsn(Opcodes.POP);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitInsn(Opcodes.ARETURN);

        // catch (AccessDeniedException) -> retry up to 3 times, then warn & skip
        m.visitLabel(lCatchAccess);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 1, new Object[] { "java/nio/file/AccessDeniedException" });
        m.visitInsn(Opcodes.POP);
        m.visitIincInsn(3, 1);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitInsn(Opcodes.ICONST_3);
        m.visitJumpInsn(Opcodes.IF_ICMPLT, lSleepStart);
        m.visitFieldInsn(
                Opcodes.GETSTATIC,
                "de/melanx/simplebackups/SimpleBackups",
                "LOGGER",
                "Lorg/slf4j/Logger;");
        m.visitLdcInsn("Skipped locked file during pre-copy: {}");
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(
                Opcodes.INVOKEINTERFACE,
                "org/slf4j/Logger",
                "warn",
                "(Ljava/lang/String;Ljava/lang/Object;)V",
                true);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitInsn(Opcodes.ARETURN);

        // Thread.sleep(50L * attempt); goto lLoop;
        m.visitLabel(lSleepStart);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 0, new Object[0]);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitInsn(Opcodes.I2L);
        m.visitLdcInsn(50L);
        m.visitInsn(Opcodes.LMUL);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false);
        m.visitLabel(lSleepEnd);
        m.visitJumpInsn(Opcodes.GOTO, lLoop);

        m.visitLabel(lSleepCatch);
        m.visitFrame(Opcodes.F_NEW, 4, baseLocals, 1, new Object[] { "java/lang/InterruptedException" });
        m.visitInsn(Opcodes.POP);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitInsn(Opcodes.ARETURN);

        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }
}
"""


def compile_patcher(tmp: Path, javac: str, asm_cp: str) -> None:
    src = tmp / "PatchLog27SimpleBackups.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_op(mode: str, in_dir: Path, out_dir: Path, tmp: Path, java: str, asm_cp: str) -> tuple[int, str]:
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [java, "-cp", cp, "PatchLog27SimpleBackups", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode, (res.stdout + res.stderr).strip()


def extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise FileNotFoundError(f"MISSING_CLASS: {rel} in {jar_path}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="sb_log27_chk_") as td:
        tmp = Path(td)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        extract_targets(jar_path, in_dir)
        compile_patcher(tmp, javac, asm_cp)
        rc, msg = run_op("check", in_dir, out_dir, tmp, java, asm_cp)
        print(f"{jar_path.name}: {msg}")
        return rc


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="sb_log27_apply_") as td:
        tmp = Path(td)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        extract_targets(jar_path, in_dir)
        compile_patcher(tmp, javac, asm_cp)
        rc, msg = run_op("apply", in_dir, out_dir, tmp, java, asm_cp)
        if rc != 0:
            print(f"ERROR patching {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        if msg == "ALREADY_PATCHED":
            print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
            return 0

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            patched_file = out_dir / rel
            if patched_file.is_file():
                replacements[rel] = patched_file.read_bytes()

        out_jar = tmp / jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    is_stored = (
                        name.endswith("/")
                        or info.compress_type == zipfile.ZIP_STORED
                        or (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                    )
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = zipfile.ZIP_STORED if is_stored else zipfile.ZIP_DEFLATED
                    new_info.external_attr = info.external_attr
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


def self_test() -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="sb_log27_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)

        synth_dir = tmp / "synth_src"
        synth_cls = tmp / "synth_cls"
        synth_dir.mkdir()
        synth_cls.mkdir()

        # Minimal synthetic classes mirroring the exact SimpleBackups methods
        (synth_dir / "BackupChain.java").write_text(
            r"""
package de.melanx.simplebackups;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
public class BackupChain {
    private final Path parentFolder;
    public BackupChain(Path parentFolder) { this.parentFolder = parentFolder; }
    public void writeMetadata() {
        Path p = this.parentFolder.resolve("metadata.json");
        try {
            Files.writeString(p, "{}");
        } catch (IOException e) {
            throw new RuntimeException(e);
        }
    }
}
""",
            encoding="utf-8",
        )
        (synth_dir / "ZipCompression.java").write_text(
            r"""
package de.melanx.simplebackups.compression;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
public class ZipCompression {
    public void makeBackup(Path a, Path b, Path out) throws IOException {
        try (OutputStream os = Files.newOutputStream(out)) {
            os.write(42);
        }
    }
}
""",
            encoding="utf-8",
        )
        (synth_dir / "ZstdCompression.java").write_text(
            r"""
package de.melanx.simplebackups.compression;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
public class ZstdCompression {
    public void makeBackup(Path a, Path b, Path out) throws IOException {
        try (OutputStream os = Files.newOutputStream(out)) {
            os.write(43);
        }
    }
}
""",
            encoding="utf-8",
        )
        (synth_dir / "CompressionBase.java").write_text(
            r"""
package de.melanx.simplebackups.compression;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.BasicFileAttributes;
public abstract class CompressionBase {
    public abstract static class CompressionFileVisitor extends SimpleFileVisitor<Path> {
        public final FileVisitResult visitFile(Path file, BasicFileAttributes attrs) throws IOException {
            if (file.endsWith("session.lock")) {
                return FileVisitResult.CONTINUE;
            }
            return visitFile_(file, attrs);
        }
        protected abstract FileVisitResult visitFile_(Path file, BasicFileAttributes attrs) throws IOException;
        @Override
        public FileVisitResult visitFileFailed(Path file, IOException exc) throws IOException {
            if (exc instanceof NoSuchFileException || exc instanceof FileNotFoundException) {
                return FileVisitResult.CONTINUE;
            }
            throw new IOException("Failed " + file, exc);
        }
    }
    public static class PreCopyFileVisitor extends CompressionFileVisitor {
        private final Path source;
        private final Path dest;
        public PreCopyFileVisitor(Path source, Path dest) {
            this.source = source;
            this.dest = dest;
        }
        @Override
        protected FileVisitResult visitFile_(Path file, BasicFileAttributes attrs) throws IOException {
            Path target = this.dest.resolve(this.source.relativize(file));
            try {
                Files.createDirectories(target.getParent());
                Files.copy(file, target, StandardCopyOption.COPY_ATTRIBUTES);
            } catch (IOException e) {
                this.visitFileFailed(file, e);
            }
            return FileVisitResult.CONTINUE;
        }
    }
}
""",
            encoding="utf-8",
        )

        res = subprocess.run(
            [
                javac,
                "-d",
                str(synth_cls),
                str(synth_dir / "BackupChain.java"),
                str(synth_dir / "ZipCompression.java"),
                str(synth_dir / "ZstdCompression.java"),
                str(synth_dir / "CompressionBase.java"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"synth javac failed:\n{res.stdout}\n{res.stderr}"

        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        nested_payload = b"PK\x05\x06" + b"\x00" * 18
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel in TARGET_CLASSES:
                    zf.writestr(zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME), (synth_cls / rel).read_bytes())
                outer_rel = "de/melanx/simplebackups/compression/CompressionBase.class"
                zf.writestr(zipfile.ZipInfo(outer_rel, date_time=FIXED_ZIP_TIME), (synth_cls / outer_rel).read_bytes())
                ji = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=FIXED_ZIP_TIME)
                ji.compress_type = zipfile.ZIP_STORED
                zf.writestr(ji, nested_payload)

        assert check_jar(jar1) == 1, "unpatched jar must fail check (rc=1)"
        assert apply_jar(jar1) == 0, "apply1 failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must pass check (rc=0)"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        h1_idem = sha256_file(jar1)
        assert h1 == h1_idem, "not idempotent"
        assert apply_jar(jar2) == 0, "apply2 failed"
        h2 = sha256_file(jar2)
        assert h1 == h2, "not deterministic"

        # Verify ZIP_STORED preserved for META-INF/jarjar/*.jar and FIXED_ZIP_TIME applied
        with zipfile.ZipFile(jar1, "r") as zf:
            ji = zf.getinfo("META-INF/jarjar/dummy.jar")
            assert ji.compress_type == zipfile.ZIP_STORED, "META-INF/jarjar/*.jar must stay ZIP_STORED"
            assert ji.date_time == FIXED_ZIP_TIME, f"Unexpected date_time: {ji.date_time}"

        # Runtime behavioral test on patched synthetic JAR
        runner = tmp / "RuntimeTest.java"
        runner.write_text(
            r"""
import de.melanx.simplebackups.BackupChain;
import de.melanx.simplebackups.compression.CompressionBase;
import de.melanx.simplebackups.compression.ZipCompression;
import de.melanx.simplebackups.compression.ZstdCompression;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
public final class RuntimeTest {
    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        // SRV-1: BackupChain.writeMetadata creates missing parent dir
        Path chainDir = root.resolve("missing_chain/sub");
        new BackupChain(chainDir).writeMetadata();
        if (!Files.isRegularFile(chainDir.resolve("metadata.json"))) {
            throw new AssertionError("metadata.json not created");
        }
        // SRV-1: ZipCompression & ZstdCompression create missing parent dir
        Path zipOut = root.resolve("missing_zip/child-0001.zip");
        new ZipCompression().makeBackup(root, root, zipOut);
        if (!Files.isRegularFile(zipOut)) throw new AssertionError("zipOut not created");
        Path zstdOut = root.resolve("missing_zstd/child-0001.tar.zst");
        new ZstdCompression().makeBackup(root, root, zstdOut);
        if (!Files.isRegularFile(zstdOut)) throw new AssertionError("zstdOut not created");

        // SRV-2: PreCopyFileVisitor skips *.neoforge-tmp / *.tmp, copies normal file, tolerates AccessDeniedException
        Path src = root.resolve("world");
        Path dst = root.resolve("precopy");
        Files.createDirectories(src);
        Path normal = src.resolve("36.dat");
        Path nfTmp = src.resolve("36.dat.1234567890.neoforge-tmp");
        Path dotTmp = src.resolve("foo.tmp");
        Files.writeString(normal, "hello");
        Files.writeString(nfTmp, "temp1");
        Files.writeString(dotTmp, "temp2");
        CompressionBase.PreCopyFileVisitor visitor = new CompressionBase.PreCopyFileVisitor(src, dst);
        BasicFileAttributes attrs = Files.readAttributes(normal, BasicFileAttributes.class);
        visitor.visitFile(normal, attrs);
        visitor.visitFile(nfTmp, attrs);
        visitor.visitFile(dotTmp, attrs);
        if (!Files.isRegularFile(dst.resolve("36.dat"))) throw new AssertionError("normal file not copied");
        if (Files.exists(dst.resolve("36.dat.1234567890.neoforge-tmp"))) throw new AssertionError("neoforge-tmp was not skipped");
        if (Files.exists(dst.resolve("foo.tmp"))) throw new AssertionError(".tmp was not skipped");
        FileVisitResult res = visitor.visitFileFailed(normal, new AccessDeniedException("locked"));
        if (res != FileVisitResult.CONTINUE) throw new AssertionError("AccessDeniedException did not CONTINUE");
        System.out.println("RUNTIME_TEST_OK");
    }
}
""",
            encoding="utf-8",
        )
        cp = f"{jar1};{tmp}" if sys.platform == "win32" else f"{jar1}:{tmp}"
        res = subprocess.run([javac, "-cp", str(jar1), "-d", str(tmp), str(runner)], capture_output=True, text=True)
        assert res.returncode == 0, f"runner javac failed:\n{res.stdout}\n{res.stderr}"
        rt_dir = tmp / "rt"
        rt_dir.mkdir()
        res = subprocess.run([java, "-cp", cp, "RuntimeTest", str(rt_dir)], capture_output=True, text=True)
        assert res.returncode == 0 and "RUNTIME_TEST_OK" in res.stdout, f"RuntimeTest failed:\n{res.stdout}\n{res.stderr}"

        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True RUNTIME=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check:
        return check_jar(args.jar)
    return apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
