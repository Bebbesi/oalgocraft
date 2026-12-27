#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for journeymap-neoforge-26.4-6.0.12.jar.

Fixes KAY-9 (P2) JourneyMap client log spam without affecting actual error handling or
any #1130 map-persistence patches (patch_jm_map_persistence_26_4.py):

  1. TextureCache.resolveImage(Identifier):
     - Downgrades `JMLogger.logOnce("Image is null: " + id)` (WARN) to
       `Journeymap.getLogger().debug("Image is null: " + id)`.
     - Silences expected WARN spam for not-yet-loaded player skins (`journeymap:skin_*`,
       `journeymap:skin/default`) and missing modded entity_icon PNGs (`alexsmobs`,
       `productivebees`, `mowziesmobs`, etc.).
     - Does NOT touch `TextureCache.flush()` (owned by #1130).

  2. EntityHelper.getIconData(Entity):
     - Downgrades `JMLogger.logOnce("Can't get entityTexture for ... via ...")` (WARN) to
       `Journeymap.getLogger().debug(...)`.
     - Downgrades `JMLogger.throwLogOnce("Can't get entityTexture for ...", t)` (ERROR) to
       a private static helper `oalgo$debugEntityTextureError(String, Throwable)` calling
       `Journeymap.getLogger().debug(msg, t)` (for custom/GeoLib renderers like Ars Nouveau
       Whirlisprig and Starbuncle).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\log27-staged\journeymap-neoforge-26.4-6.0.12.jar")
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)

TARGETS = [
    "journeymap/client/texture/TextureCache.class",
    "journeymap/client/model/entity/EntityHelper.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchLog27JmLogspam {
    static int pending = 0;
    static int already = 0;

    static final String JM_CLASS = "journeymap/common/Journeymap";
    static final String JM_LOGGER = "journeymap/client/log/JMLogger";
    static final String LOG4J_LOGGER = "org/apache/logging/log4j/Logger";
    static final String ENTITY_HELPER = "journeymap/client/model/entity/EntityHelper";
    static final String DEBUG_THROW_HELPER = "oalgo$debugEntityTextureError";

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean isStringConcatPrefix(AbstractInsnNode n, String prefix) {
        if (!(n instanceof InvokeDynamicInsnNode indy)) return false;
        if (!"makeConcatWithConstants".equals(indy.name)) return false;
        if (indy.bsmArgs == null || indy.bsmArgs.length == 0) return false;
        return indy.bsmArgs[0] instanceof String s && s.startsWith(prefix);
    }

    static boolean isLoggerDebugString(AbstractInsnNode first) {
        if (!(first instanceof MethodInsnNode m1 && m1.getOpcode() == Opcodes.INVOKESTATIC
                && JM_CLASS.equals(m1.owner) && "getLogger".equals(m1.name)
                && ("()L" + LOG4J_LOGGER + ";").equals(m1.desc))) {
            return false;
        }
        AbstractInsnNode second = nextReal(m1);
        if (second == null || second.getOpcode() != Opcodes.SWAP) return false;
        AbstractInsnNode third = nextReal(second);
        return third instanceof MethodInsnNode m3 && m3.getOpcode() == Opcodes.INVOKEINTERFACE
                && LOG4J_LOGGER.equals(m3.owner) && "debug".equals(m3.name)
                && "(Ljava/lang/String;)V".equals(m3.desc);
    }

    static InsnList makeLoggerDebugString() {
        InsnList ins = new InsnList();
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JM_CLASS, "getLogger", "()L" + LOG4J_LOGGER + ";", false));
        ins.add(new InsnNode(Opcodes.SWAP));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOG4J_LOGGER, "debug", "(Ljava/lang/String;)V", true));
        return ins;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. TextureCache.resolveImage(Identifier) -> downgrade "Image is null: " logOnce to debug
    static boolean patchTextureCache(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "resolveImage",
                "(Lnet/minecraft/resources/Identifier;)Lcom/mojang/blaze3d/platform/NativeImage;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isStringConcatPrefix(n, "Image is null: ")) {
                AbstractInsnNode nxt = nextReal(n);
                if (isLoggerDebugString(nxt)) {
                    already++;
                    return false;
                }
                if (nxt instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && JM_LOGGER.equals(mi.owner) && "logOnce".equals(mi.name)
                        && "(Ljava/lang/String;)V".equals(mi.desc)) {
                    pending++;
                    if (checkOnly) return false;
                    m.instructions.insert(mi, makeLoggerDebugString());
                    m.instructions.remove(mi);
                    return true;
                }
                throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected call after Image is null concat in TextureCache.resolveImage");
            }
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing 'Image is null: ' in TextureCache.resolveImage");
    }

    // 2. EntityHelper.getIconData(Entity) -> downgrade both "Can't get entityTexture for " log sites to debug
    static boolean patchEntityHelper(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "getIconData",
                "(Lnet/minecraft/world/entity/Entity;)Ljourneymap/client/model/entity/EntityHelper$IconData;");
        boolean foundWarn = false;
        boolean foundThrow = false;
        boolean changed = false;
        boolean needHelper = false;

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isStringConcatPrefix(n, "Can't get entityTexture for ")) continue;
            AbstractInsnNode nxt = nextReal(n);

            // Site 2a: "Can't get entityTexture for X via Y" -> logOnce(String)
            if (isLoggerDebugString(nxt)) {
                foundWarn = true;
                already++;
                continue;
            }
            if (nxt instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && JM_LOGGER.equals(mi.owner) && "logOnce".equals(mi.name)
                    && "(Ljava/lang/String;)V".equals(mi.desc)) {
                foundWarn = true;
                pending++;
                if (!checkOnly) {
                    m.instructions.insert(mi, makeLoggerDebugString());
                    m.instructions.remove(mi);
                    changed = true;
                }
                continue;
            }

            // Site 2b: "Can't get entityTexture for X" + ALOAD t -> throwLogOnce(String, Throwable)
            if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                AbstractInsnNode call = nextReal(vi);
                if (call instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && ENTITY_HELPER.equals(mi.owner) && DEBUG_THROW_HELPER.equals(mi.name)
                        && "(Ljava/lang/String;Ljava/lang/Throwable;)V".equals(mi.desc)
                        && hasMethod(cn, DEBUG_THROW_HELPER, "(Ljava/lang/String;Ljava/lang/Throwable;)V")) {
                    foundThrow = true;
                    already++;
                    continue;
                }
                if (call instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && JM_LOGGER.equals(mi.owner) && "throwLogOnce".equals(mi.name)
                        && "(Ljava/lang/String;Ljava/lang/Throwable;)V".equals(mi.desc)) {
                    foundThrow = true;
                    pending++;
                    if (!checkOnly) {
                        mi.owner = ENTITY_HELPER;
                        mi.name = DEBUG_THROW_HELPER;
                        needHelper = true;
                        changed = true;
                    }
                    continue;
                }
            }
        }

        if (!foundWarn || !foundThrow) {
            throw new IllegalStateException(
                    "PRECONDITION_MISMATCH: EntityHelper.getIconData missing expected sites (foundWarn="
                    + foundWarn + ", foundThrow=" + foundThrow + ")");
        }

        if (needHelper && !hasMethod(cn, DEBUG_THROW_HELPER, "(Ljava/lang/String;Ljava/lang/Throwable;)V")) {
            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    DEBUG_THROW_HELPER,
                    "(Ljava/lang/String;Ljava/lang/Throwable;)V",
                    null,
                    null);
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, JM_CLASS, "getLogger", "()L" + LOG4J_LOGGER + ";", false));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, LOG4J_LOGGER, "debug",
                    "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
            helper.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(helper);
        }

        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int count = Integer.parseInt(args[2]);

        for (int i = 0; i < count; i++) {
            byte[] data = Files.readAllBytes(work.resolve("in_" + i + ".class"));
            ClassNode cn = readClass(data);
            boolean modified;
            switch (cn.name) {
                case "journeymap/client/texture/TextureCache" -> modified = patchTextureCache(cn, checkOnly);
                case "journeymap/client/model/entity/EntityHelper" -> modified = patchEntityHelper(cn, checkOnly);
                default -> throw new IllegalStateException("Unexpected target class: " + cn.name);
            }
            if (!checkOnly && modified) {
                Files.write(work.resolve("out_" + i + ".class"), writeAndVerify(cn));
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar with fixed timestamps on replaced entries and ZIP_STORED preserved for JiJ."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    replaced = info.filename in replacements
                    data = replacements[info.filename] if replaced else zin.read(info.filename)
                    out_info = zipfile.ZipInfo(
                        info.filename,
                        date_time=FIXED_ZIP_TIME if replaced else info.date_time,
                    )
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b"" if replaced else info.extra
                    is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or is_jij:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        for attempt in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.5)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="jm_logspam_") as td:
        work = Path(td)
        src = work / "PatchLog27JmLogspam.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [t for t in TARGETS if t not in names]
            if missing:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {missing} in {jar_path}")
            for i, target in enumerate(TARGETS):
                (work / f"in_{i}.class").write_bytes(zf.read(target))
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [str(java), "-cp", f"{work}{os.pathsep}{asm_cp}", "PatchLog27JmLogspam", mode, str(work), str(len(TARGETS))],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchLog27JmLogspam failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, target in enumerate(TARGETS):
                out_f = work / f"out_{i}.class"
                if out_f.exists():
                    replacements[target] = out_f.read_bytes()
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path) -> int:
    _, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_deterministic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="jm_logspam_st_") as td:
        tdir = Path(td)
        a, b, c = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1, chk, h1 = apply_jar(a), check_jar(a), sha256_file(a)
        rc2, h2 = apply_jar(a), sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(c, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = [
                i.filename for i in zf.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
