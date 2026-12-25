#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Slice 11 network timeouts & Zip I/O leaks (MC 26.4).

Targets (auto-detected by JAR entries):
1. TR7ZW-Suite-26.4.jar:
   - dev/tr7zw/skinlayers/SkinTextureLoader.downloadSkin(Path, String):
     * Set HttpURLConnection connect timeout (10s) and read timeout (15s) before connect()
       (previously infinite, capable of stalling ForkJoinPool.commonPool workers indefinitely).
     * Route conn.getInputStream().readAllBytes() through OalgoSkinIoHelper.readAndClose(conn)
       using try-with-resources so the HTTP response InputStream is always closed.
2. FancyMenu-Suite-26.4.jar:
   - de/keksuccino/fancymenu/customization/action/actions/file/DownloadFileAction.downloadFile(...):
     * Set HttpURLConnection connect timeout (10s) and read timeout (30s) before getResponseCode()
       (matching sibling WebUtils / FFMPEGDownloader timeouts).
   - de/keksuccino/konkrete/web/WebUtils.getPlainTextContentOfPage(URL):
     * Route url.openStream() through OalgoKonkreteIoHelper.openWithTimeout(url)
       setting connect timeout (10s) and read timeout (15s) (called by WebTextPlaceholder &
       JaywayJsonPathUtils; sibling isValidUrl was already patched in v25 slice11).
   - de/keksuccino/konkrete/file/FileUtils.unpackZip(String, String):
     * Route body through OalgoKonkreteIoHelper.unpackZipSafe(zipFilePath, destDirectory)
       closing ZipFile, every entry InputStream, and every FileOutputStream via try-with-resources,
       and rejecting Zip Slip entries that escape destDirectory.

Uses OW2 ASM ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES) + javac-compiled helper classes,
verified with CheckClassAdapter + BasicVerifier on every modified/added class.

Usage:
  python -B patch_swarm_v25_slice11_net_io_26_4.py --check <jar>...
  python -B patch_swarm_v25_slice11_net_io_26_4.py --apply <jar>...
  python -B patch_swarm_v25_slice11_net_io_26_4.py --self-test <jar>...
Exit code: 0 ok/applied/up-to-date, 1 unpatched (--check) or test failure, 2 mismatch/error.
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

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

SKIN_TARGET = "dev/tr7zw/skinlayers/SkinTextureLoader.class"
SKIN_HELPER = "dev/tr7zw/skinlayers/OalgoSkinIoHelper.class"

FM_DOWNLOAD_TARGET = "de/keksuccino/fancymenu/customization/action/actions/file/DownloadFileAction.class"
FM_WEBUTILS_TARGET = "de/keksuccino/konkrete/web/WebUtils.class"
FM_FILEUTILS_TARGET = "de/keksuccino/konkrete/file/FileUtils.class"
FM_HELPER = "de/keksuccino/konkrete/file/OalgoKonkreteIoHelper.class"

SKIN_HELPER_JAVA = r"""package dev.tr7zw.skinlayers;

import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;

public final class OalgoSkinIoHelper {
    private OalgoSkinIoHelper() {}

    public static byte[] readAndClose(HttpURLConnection conn) throws IOException {
        try (InputStream in = conn.getInputStream()) {
            return in.readAllBytes();
        }
    }
}
"""

FM_HELPER_JAVA = r"""package de.keksuccino.konkrete.file;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.net.URLConnection;
import java.util.Enumeration;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

public final class OalgoKonkreteIoHelper {
    private OalgoKonkreteIoHelper() {}

    public static InputStream openWithTimeout(URL url) throws IOException {
        URLConnection conn = url.openConnection();
        conn.setConnectTimeout(10000);
        conn.setReadTimeout(15000);
        return conn.getInputStream();
    }

    public static void unpackZipSafe(String zipFilePath, String destDirectory) throws IOException {
        File destDir = new File(destDirectory);
        String destRoot = destDir.getCanonicalPath();
        String destPrefix = destRoot.endsWith(File.separator) ? destRoot : destRoot + File.separator;
        try (ZipFile zipFile = new ZipFile(zipFilePath)) {
            Enumeration<? extends ZipEntry> entries = zipFile.entries();
            byte[] buf = new byte[8192];
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                File outFile = new File(destDir, entry.getName());
                String outCanonical = outFile.getCanonicalPath();
                if (!outCanonical.startsWith(destPrefix) && !outCanonical.equals(destRoot)) {
                    throw new IOException("Blocked Zip Slip entry: " + entry.getName());
                }
                if (entry.isDirectory()) {
                    outFile.mkdirs();
                } else {
                    File parent = outFile.getParentFile();
                    if (parent != null) {
                        parent.mkdirs();
                    }
                    try (InputStream in = zipFile.getInputStream(entry);
                         FileOutputStream out = new FileOutputStream(outFile)) {
                        int n;
                        while ((n = in.read(buf)) >= 0) {
                            out.write(buf, 0, n);
                        }
                    }
                }
            }
        }
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSlice11NetIo {
    static final String SKIN_HELPER_INTERNAL = "dev/tr7zw/skinlayers/OalgoSkinIoHelper";
    static final String FM_HELPER_INTERNAL = "de/keksuccino/konkrete/file/OalgoKonkreteIoHelper";

    static void verifyClass(byte[] bytes, String label) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + m.name + m.desc, ex);
            }
        }
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes, cn.name);
        return bytes;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n : m.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static InsnList makeTimeoutInsns(int localVar, int connectMs, int readMs) {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, localVar));
        il.add(new IntInsnNode(Opcodes.SIPUSH, connectMs));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/HttpURLConnection", "setConnectTimeout", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, localVar));
        il.add(new IntInsnNode(Opcodes.SIPUSH, readMs));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/net/HttpURLConnection", "setReadTimeout", "(I)V", false));
        return il;
    }

    static boolean insertHttpTimeoutsAfterCast(MethodNode m, int connectMs, int readMs) {
        if (hasCall(m, "java/net/HttpURLConnection", "setConnectTimeout", "(I)V")
            && hasCall(m, "java/net/HttpURLConnection", "setReadTimeout", "(I)V")) {
            return false;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/net/HttpURLConnection")) {
                AbstractInsnNode next = n.getNext();
                while (next != null && (next instanceof LineNumberNode || next instanceof LabelNode)) next = next.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    m.instructions.insert(vi, makeTimeoutInsns(vi.var, connectMs, readMs));
                    return true;
                }
            }
        }
        throw new IllegalStateException("Could not find CHECKCAST HttpURLConnection; ASTORE in " + m.name + m.desc);
    }

    static boolean patchSkinTextureLoader(Path inFile, Path outFile, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        MethodNode m = findMethod(cn, "downloadSkin", "(Ljava/nio/file/Path;Ljava/lang/String;)Lcom/mojang/blaze3d/platform/NativeImage;");

        boolean hasCT = hasCall(m, "java/net/HttpURLConnection", "setConnectTimeout", "(I)V");
        boolean hasRT = hasCall(m, "java/net/HttpURLConnection", "setReadTimeout", "(I)V");
        boolean hasHelper = hasCall(m, SKIN_HELPER_INTERNAL, "readAndClose", "(Ljava/net/HttpURLConnection;)[B");
        if (hasCT && hasRT && hasHelper) return false;
        if (checkOnly) return true;

        boolean changed = insertHttpTimeoutsAfterCast(m, 10000, 15000);
        if (!hasHelper) {
            boolean replaced = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/net/HttpURLConnection")
                    && mi.name.equals("getInputStream")
                    && mi.desc.equals("()Ljava/io/InputStream;")) {
                    AbstractInsnNode next = n.getNext();
                    if (next instanceof MethodInsnNode mi2
                        && mi2.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi2.owner.equals("java/io/InputStream")
                        && mi2.name.equals("readAllBytes")
                        && mi2.desc.equals("()[B")) {
                        m.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, SKIN_HELPER_INTERNAL, "readAndClose",
                            "(Ljava/net/HttpURLConnection;)[B", false));
                        m.instructions.remove(mi2);
                        replaced = true;
                        changed = true;
                        break;
                    }
                }
            }
            if (!replaced) {
                throw new IllegalStateException("Could not find getInputStream().readAllBytes() in SkinTextureLoader.downloadSkin");
            }
        }
        if (changed) {
            Files.write(outFile, writeAndVerify(cn));
        }
        return changed;
    }

    static boolean patchDownloadFileAction(Path inFile, Path outFile, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        MethodNode m = findMethod(cn, "downloadFile",
            "(Ljava/lang/String;Lde/keksuccino/fancymenu/util/file/GameDirectoryActionPathResolver$ResolvedPath;Ljava/util/function/Consumer;)Ljava/lang/String;");

        boolean hasCT = hasCall(m, "java/net/HttpURLConnection", "setConnectTimeout", "(I)V");
        boolean hasRT = hasCall(m, "java/net/HttpURLConnection", "setReadTimeout", "(I)V");
        if (hasCT && hasRT) return false;
        if (checkOnly) return true;

        boolean changed = insertHttpTimeoutsAfterCast(m, 10000, 30000);
        if (changed) {
            Files.write(outFile, writeAndVerify(cn));
        }
        return changed;
    }

    static boolean patchKonkreteWebUtils(Path inFile, Path outFile, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        MethodNode m = findMethod(cn, "getPlainTextContentOfPage", "(Ljava/net/URL;)Ljava/util/List;");

        boolean hasHelper = hasCall(m, FM_HELPER_INTERNAL, "openWithTimeout", "(Ljava/net/URL;)Ljava/io/InputStream;");
        if (hasHelper) return false;
        if (checkOnly) return true;

        boolean replaced = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("java/net/URL")
                && mi.name.equals("openStream")
                && mi.desc.equals("()Ljava/io/InputStream;")) {
                m.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, FM_HELPER_INTERNAL, "openWithTimeout",
                    "(Ljava/net/URL;)Ljava/io/InputStream;", false));
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Could not find URL.openStream() in WebUtils.getPlainTextContentOfPage");
        }
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    static boolean patchKonkreteFileUtils(Path inFile, Path outFile, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        MethodNode m = findMethod(cn, "unpackZip", "(Ljava/lang/String;Ljava/lang/String;)V");

        boolean hasHelper = hasCall(m, FM_HELPER_INTERNAL, "unpackZipSafe", "(Ljava/lang/String;Ljava/lang/String;)V");
        if (hasHelper && m.instructions.size() <= 8) return false;
        if (checkOnly) return true;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, FM_HELPER_INTERNAL, "unpackZipSafe",
            "(Ljava/lang/String;Ljava/lang/String;)V", false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 2;
        m.maxLocals = 2;
        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("verify")) {
            for (int i = 1; i < args.length; i++) {
                verifyClass(Files.readAllBytes(Path.of(args[i])), args[i]);
            }
            return;
        }
        boolean checkOnly = mode.equals("check");
        String task = args[1];
        Path inFile = Path.of(args[2]);
        Path outFile = Path.of(args[3]);
        boolean needsChange = switch (task) {
            case "skin" -> patchSkinTextureLoader(inFile, outFile, checkOnly);
            case "download" -> patchDownloadFileAction(inFile, outFile, checkOnly);
            case "webutils" -> patchKonkreteWebUtils(inFile, outFile, checkOnly);
            case "fileutils" -> patchKonkreteFileUtils(inFile, outFile, checkOnly);
            default -> throw new IllegalArgumentException("Unknown task: " + task);
        };
        System.exit(needsChange ? 10 : 0);
    }
}
"""


def compile_tools(tmp: Path, javac: str, asm_cp: str) -> tuple[Path, Path, Path]:
    tool_src = tmp / "PatchSlice11NetIo.java"
    tool_src.write_text(PATCHER_JAVA, encoding="utf-8")
    tool_out = tmp / "tool_classes"
    tool_out.mkdir()
    subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tool_out), str(tool_src)],
        check=True,
    )

    skin_src = tmp / "OalgoSkinIoHelper.java"
    skin_src.write_text(SKIN_HELPER_JAVA, encoding="utf-8")
    helper_out = tmp / "helper_classes"
    helper_out.mkdir()
    subprocess.run(
        [javac, "--release", "21", "-d", str(helper_out), str(skin_src)],
        check=True,
    )

    fm_src = tmp / "OalgoKonkreteIoHelper.java"
    fm_src.write_text(FM_HELPER_JAVA, encoding="utf-8")
    subprocess.run(
        [javac, "--release", "21", "-d", str(helper_out), str(fm_src)],
        check=True,
    )

    skin_cls = helper_out / SKIN_HELPER
    fm_cls = helper_out / FM_HELPER
    return tool_out, skin_cls, fm_cls


def detect_kind(names: set[str]) -> str:
    if SKIN_TARGET in names:
        return "tr7zw"
    if FM_DOWNLOAD_TARGET in names and FM_WEBUTILS_TARGET in names and FM_FILEUTILS_TARGET in names:
        return "fancymenu"
    raise ValueError("Unsupported JAR: missing Slice 11 net/IO target classes")


def write_jar_with_replacements(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".slice11netio.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in written:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    written.add(info.filename)
                    if info.filename in replacements:
                        data = replacements[info.filename]
                    elif info.filename in additions:
                        data = additions[info.filename]
                    else:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b"" if (info.filename in replacements or info.filename in additions) else info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for name in sorted(additions):
                    if name in written:
                        continue
                    data = additions[name]
                    zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = 0o100644 << 16
                    zout.writestr(zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def process_jar(
    jar_path: Path,
    apply: bool,
    tmp: Path,
    java: str,
    asm_cp: str,
    tool_out: Path,
    skin_cls: Path,
    fm_cls: Path,
) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing JAR {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        kind = detect_kind(names)
        if kind == "tr7zw":
            tasks = [("skin", SKIN_TARGET)]
            helper_entry, helper_path = SKIN_HELPER, skin_cls
        else:
            tasks = [
                ("download", FM_DOWNLOAD_TARGET),
                ("webutils", FM_WEBUTILS_TARGET),
                ("fileutils", FM_FILEUTILS_TARGET),
            ]
            helper_entry, helper_path = FM_HELPER, fm_cls

        helper_bytes = helper_path.read_bytes()
        helper_ok = (helper_entry in names) and (zf.read(helper_entry) == helper_bytes)
        replacements: dict[str, bytes] = {}
        needs_patch = not helper_ok
        work_dir = tmp / f"work_{kind}_{os.urandom(4).hex()}"
        work_dir.mkdir()
        cp = f"{tool_out}{os.pathsep}{asm_cp}"
        for task, entry in tasks:
            in_p = work_dir / (task + ".in.class")
            out_p = work_dir / (task + ".out.class")
            in_p.write_bytes(zf.read(entry))
            res = subprocess.run(
                [java, "-cp", cp, "PatchSlice11NetIo", "check" if not apply else "apply", task, str(in_p), str(out_p)],
                check=False,
            )
            if res.returncode == 10:
                needs_patch = True
                if apply:
                    replacements[entry] = out_p.read_bytes()
            elif res.returncode != 0:
                print(f"ERROR: ASM patcher failed on {jar_path.name}:{entry} (rc={res.returncode})", file=sys.stderr)
                return 2

    if not apply:
        if needs_patch:
            print(f"UNPATCHED: {jar_path.name} ({kind})")
            return 1
        print(f"OK: {jar_path.name} ({kind})")
        return 0

    if not needs_patch:
        print(f"UP_TO_DATE: {jar_path.name} ({kind}) sha256={sha256_file(jar_path)}")
        return 0

    # Verify helper class with CheckClassAdapter + BasicVerifier before packing
    subprocess.run(
        [java, "-cp", f"{tool_out}{os.pathsep}{asm_cp}", "PatchSlice11NetIo", "verify", str(helper_path)],
        check=True,
    )
    additions = {} if helper_ok else {helper_entry: helper_bytes}
    write_jar_with_replacements(jar_path, replacements, additions)
    print(f"APPLIED: {jar_path.name} ({kind}) size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(
    jars: list[Path],
    tmp: Path,
    java: str,
    asm_cp: str,
    tool_out: Path,
    skin_cls: Path,
    fm_cls: Path,
) -> int:
    for jar in jars:
        c1 = tmp / f"selftest_1_{jar.name}"
        c2 = tmp / f"selftest_2_{jar.name}"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        neg_rc = process_jar(c1, False, tmp, java, asm_cp, tool_out, skin_cls, fm_cls)
        if neg_rc not in (0, 1):
            return 1
        neg_ok = (neg_rc == 1)
        if process_jar(c1, True, tmp, java, asm_cp, tool_out, skin_cls, fm_cls) != 0:
            return 1
        h1_first = sha256_file(c1)
        if process_jar(c1, False, tmp, java, asm_cp, tool_out, skin_cls, fm_cls) != 0:
            return 1
        if process_jar(c1, True, tmp, java, asm_cp, tool_out, skin_cls, fm_cls) != 0:
            return 1
        h1_second = sha256_file(c1)
        if process_jar(c2, True, tmp, java, asm_cp, tool_out, skin_cls, fm_cls) != 0:
            return 1
        h2_first = sha256_file(c2)
        idem = (h1_first == h1_second)
        det = (h1_first == h2_first)
        # Negative check on already-patched JAR: corrupt helper entry -> check must return 1
        bad = tmp / f"selftest_bad_{jar.name}"
        shutil.copy2(c1, bad)
        with zipfile.ZipFile(bad, "r") as zf:
            kind = detect_kind(set(zf.namelist()))
        helper_entry = SKIN_HELPER if kind == "tr7zw" else FM_HELPER
        write_jar_with_replacements(bad, {helper_entry: b"\x00"}, {})
        corrupt_rc = process_jar(bad, False, tmp, java, asm_cp, tool_out, skin_cls, fm_cls)
        neg_final = (neg_ok or corrupt_rc == 1) and (corrupt_rc == 1)
        print(f"SELF_TEST {jar.name}: IDEM={idem} DET={det} NEG={neg_final} (orig_check={neg_rc}, corrupt_check={corrupt_rc})")
        if not (idem and det and neg_final):
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch Slice 11 network timeouts & Zip I/O leaks (MC 26.4).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jars", nargs="+", type=Path)
    args = parser.parse_args(argv)

    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths(args.asm_dir))
    with tempfile.TemporaryDirectory(prefix="slice11_netio_") as td:
        tmp = Path(td)
        tool_out, skin_cls, fm_cls = compile_tools(tmp, javac, asm_cp)
        if args.self_test:
            return run_self_test(args.jars, tmp, java, asm_cp, tool_out, skin_cls, fm_cls)
        rc = 0
        for jar in args.jars:
            sub_rc = process_jar(jar, args.apply, tmp, java, asm_cp, tool_out, skin_cls, fm_cls)
            if sub_rc == 2:
                return 2
            if sub_rc != 0:
                rc = sub_rc
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
