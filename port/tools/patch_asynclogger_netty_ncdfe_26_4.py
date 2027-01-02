#!/usr/bin/env python3
"""Idempotent ASM patcher guarding Log4j2 DebugFile against Netty kqueue/epoll NoClassDefFoundError.

Target: `asynclogger-2.2.3+26.3-neoforge.jar`

Root cause:
  When `asynclogger` switches Log4j2 to `BasicAsyncLoggerContextSelector`, the `DebugFile` appender
  formats `DEBUG` events with `Throwable`s (such as MC 26.4 `EventLoopGroupHolder.remote` probing
  Netty `io.netty.channel.kqueue.Native` / `io.netty.channel.epoll.Native` on Windows) on the
  background `AsyncLogger` thread. Because that thread's stack has no game/Netty frames,
  `ThrowableExtendedStackTraceRenderer$ExtendedContext.loadClass(null, className)` skips strategy[0]
  and calls strategy[1] (`LoaderUtil.loadClass(className)` -> `Class.forName(name, true, cl)`).
  For any class whose `<clinit>` already threw `ExceptionInInitializerError`, JVM §5.5 requires
  `Class.forName(..., true, ...)` to throw `NoClassDefFoundError` (a `LinkageError`, NOT caught by
  `ExtendedContext.loadClass`'s `catch (Exception)`), crashing `DebugFile` with
  `AppenderLoggingException` and dumping ~96 stderr lines per Windows multiplayer connect.

Fix (ASM 9, COMPUTE_MAXS, javac-compiled helper methods with exact StackMapTable frames):
  1. Adds `public static Class<?> oalgo$safeLoadClass(ClassLoader, String)` and
     `public static Class<?> oalgo$noopLoadClass(ClassLoader, String)` to
     `me.decce.asynclogger.core.LoggerConfigurator` (which `Bootstrapper` defines directly into
     Log4j2's `ClassLoader` after expanding `org.apache.logging.log4j.core` module reads to
     `ALL-UNNAMED`). `oalgo$safeLoadClass` loads classes with `Class.forName(name, false, cl)`
     (`initialize = false`) across `loader`, TCCL, and Log4j2's classloader while catching
     `Throwable` (including `LinkageError` / `NoClassDefFoundError`).
  2. Adds `private static void oalgo$guardExtendedStackTraceRenderer()` to
     `me.decce.asynclogger.service.Bootstrapper` and invokes it right after
     `LoggerConfigurator.configure()` in `Bootstrapper.bootstrap()`. Using `ImplLookupAccessor.LOOKUP`
     and `LambdaMetafactory`, it replaces `ThrowableExtendedStackTraceRenderer.CLASS_LOADING_STRATEGIES`
     entries in place so extended stacktrace formatting never triggers class initialization or throws
     `NoClassDefFoundError` on async logger threads.

Preserves `ZIP_STORED` on `META-INF/jarjar/asynclogger-2.2.3+26.3-neoforge-mod.jar` and strips JAR signatures.

Usage:
  python port/tools/patch_asynclogger_netty_ncdfe_26_4.py --check <jar-or-mods-dir>
  python port/tools/patch_asynclogger_netty_ncdfe_26_4.py --apply <jar-or-mods-dir>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR_NAME = "asynclogger-2.2.3+26.3-neoforge.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

LOGGER_CONFIGURATOR_CLS = "me/decce/asynclogger/core/LoggerConfigurator.class"
BOOTSTRAPPER_CLS = "me/decce/asynclogger/service/Bootstrapper.class"

STUB_LOG4J_CORE_LOGGER = r"""
package org.apache.logging.log4j.core;
public class Logger {}
"""

STUB_LOG4J_LOADER_UTIL = r"""
package org.apache.logging.log4j.util;
public final class LoaderUtil {
    public static ClassLoader getThreadContextClassLoader() { return null; }
}
"""

STUB_IMPL_LOOKUP = r"""
package me.decce.asynclogger.util;
import java.lang.invoke.MethodHandles;
public class ImplLookupAccessor {
    public static MethodHandles.Lookup LOOKUP;
}
"""

HELPER_LOGGER_CONFIGURATOR = r"""
package me.decce.asynclogger.core;
import org.apache.logging.log4j.core.Logger;
import org.apache.logging.log4j.util.LoaderUtil;

public class LoggerConfigurator {
    public static Class<?> oalgo$safeLoadClass(ClassLoader loader, String className) {
        if (className == null) {
            return null;
        }
        if (loader != null) {
            try {
                return Class.forName(className, false, loader);
            } catch (Throwable ignored) {
            }
        }
        try {
            ClassLoader tccl = LoaderUtil.getThreadContextClassLoader();
            if (tccl != null && tccl != loader) {
                return Class.forName(className, false, tccl);
            }
        } catch (Throwable ignored) {
        }
        try {
            ClassLoader log4jCl = Logger.class.getClassLoader();
            if (log4jCl != null && log4jCl != loader) {
                return Class.forName(className, false, log4jCl);
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    public static Class<?> oalgo$noopLoadClass(ClassLoader loader, String className) {
        return null;
    }
}
"""

HELPER_BOOTSTRAPPER = r"""
package me.decce.asynclogger.service;
import java.lang.invoke.LambdaMetafactory;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import me.decce.asynclogger.util.ImplLookupAccessor;
import org.apache.logging.log4j.core.Logger;

public class Bootstrapper {
    private static void oalgo$guardExtendedStackTraceRenderer() {
        try {
            ClassLoader log4jCl = Logger.class.getClassLoader();
            Class<?> rendererCls = Class.forName(
                "org.apache.logging.log4j.core.pattern.ThrowableExtendedStackTraceRenderer",
                true,
                log4jCl
            );
            Class<?> strategyIface = Class.forName(
                "org.apache.logging.log4j.core.pattern.ThrowableExtendedStackTraceRenderer$ClassLoadingStrategy",
                true,
                log4jCl
            );
            Field field = rendererCls.getDeclaredField("CLASS_LOADING_STRATEGIES");
            MethodHandles.Lookup implLookup = ImplLookupAccessor.LOOKUP;
            if (implLookup == null) {
                return;
            }
            Object[] strategies = (Object[]) implLookup.unreflectGetter(field).invoke();
            if (strategies == null || strategies.length == 0) {
                return;
            }
            Class<?> helperCls = Class.forName("me.decce.asynclogger.core.LoggerConfigurator", true, log4jCl);
            MethodType samType = MethodType.methodType(Class.class, ClassLoader.class, String.class);
            MethodHandle safeMh = implLookup.findStatic(helperCls, "oalgo$safeLoadClass", samType);
            MethodHandle noopMh = implLookup.findStatic(helperCls, "oalgo$noopLoadClass", samType);
            MethodHandles.Lookup rendererLookup = implLookup.in(rendererCls);
            MethodType invokedType = MethodType.methodType(strategyIface);
            Object safeStrategy = LambdaMetafactory.metafactory(
                rendererLookup, "run", invokedType, samType, safeMh, samType
            ).getTarget().invoke();
            Object noopStrategy = LambdaMetafactory.metafactory(
                rendererLookup, "run", invokedType, samType, noopMh, samType
            ).getTarget().invoke();
            strategies[0] = safeStrategy;
            for (int i = 1; i < strategies.length; i++) {
                strategies[i] = noopStrategy;
            }
        } catch (Throwable ignored) {
        }
    }
}
"""

JAVA_ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAsyncLoggerNettyNcdfe26_4 {
    static final String LC_OWNER = "me/decce/asynclogger/core/LoggerConfigurator";
    static final String BS_OWNER = "me/decce/asynclogger/service/Bootstrapper";
    static final String SAFE_METHOD = "oalgo$safeLoadClass";
    static final String NOOP_METHOD = "oalgo$noopLoadClass";
    static final String LOAD_DESC = "(Ljava/lang/ClassLoader;Ljava/lang/String;)Ljava/lang/Class;";
    static final String GUARD_METHOD = "oalgo$guardExtendedStackTraceRenderer";
    static final String GUARD_DESC = "()V";

    static void verifyClass(byte[] bytes, String label) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        if (vn.version > Opcodes.V25) {
            throw new IllegalStateException("Class major > JAVA_25 in " + label + ": " + vn.version);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "BasicVerifier failed in " + label + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode extractCompiledMethod(Path classPath, String name, String desc) throws Exception {
        ClassNode src = new ClassNode();
        new ClassReader(Files.readAllBytes(classPath)).accept(src, 0);
        for (MethodNode m : src.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof InvokeDynamicInsnNode) {
                        throw new IllegalStateException("Unexpected InvokeDynamic in helper " + name + desc);
                    }
                }
                return m;
            }
        }
        throw new IllegalStateException("Missing compiled helper " + name + desc + " in " + classPath);
    }

    static boolean isLoggerConfiguratorPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return hasMethod(cn, SAFE_METHOD, LOAD_DESC) && hasMethod(cn, NOOP_METHOD, LOAD_DESC);
    }

    static boolean isBootstrapperPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (!hasMethod(cn, GUARD_METHOD, GUARD_DESC)) {
            return false;
        }
        for (MethodNode m : cn.methods) {
            if ("bootstrap".equals(m.name) && "()V".equals(m.desc)) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && BS_OWNER.equals(mi.owner)
                        && GUARD_METHOD.equals(mi.name)
                        && GUARD_DESC.equals(mi.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    static byte[] patchLoggerConfigurator(byte[] raw, Path helperClassPath) throws Exception {
        if (isLoggerConfiguratorPatched(raw)) {
            return null;
        }
        MethodNode safeMn = extractCompiledMethod(helperClassPath, SAFE_METHOD, LOAD_DESC);
        MethodNode noopMn = extractCompiledMethod(helperClassPath, NOOP_METHOD, LOAD_DESC);

        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            private boolean hasSafe = false;
            private boolean hasNoop = false;

            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                if (SAFE_METHOD.equals(name) && LOAD_DESC.equals(desc)) hasSafe = true;
                if (NOOP_METHOD.equals(name) && LOAD_DESC.equals(desc)) hasNoop = true;
                return super.visitMethod(access, name, desc, sig, ex);
            }

            @Override
            public void visitEnd() {
                if (!hasSafe) {
                    safeMn.accept(cv);
                }
                if (!hasNoop) {
                    noopMn.accept(cv);
                }
                super.visitEnd();
            }
        };
        cr.accept(cv, 0);
        byte[] out = cw.toByteArray();
        verifyClass(out, LC_OWNER);
        if (!isLoggerConfiguratorPatched(out)) {
            throw new IllegalStateException("Post-check failed for " + LC_OWNER);
        }
        return out;
    }

    static byte[] patchBootstrapper(byte[] raw, Path helperClassPath) throws Exception {
        if (isBootstrapperPatched(raw)) {
            return null;
        }
        MethodNode guardMn = extractCompiledMethod(helperClassPath, GUARD_METHOD, GUARD_DESC);
        final int[] injectedCalls = { 0 };

        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            private boolean hasGuard = false;

            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                if (GUARD_METHOD.equals(name) && GUARD_DESC.equals(desc)) {
                    hasGuard = true;
                }
                MethodVisitor mv = super.visitMethod(access, name, desc, sig, ex);
                if (!"bootstrap".equals(name) || !"()V".equals(desc)) {
                    return mv;
                }
                return new MethodVisitor(Opcodes.ASM9, mv) {
                    @Override
                    public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isItf) {
                        super.visitMethodInsn(opcode, owner, mName, mDesc, isItf);
                        if (opcode == Opcodes.INVOKESTATIC
                            && LC_OWNER.equals(owner)
                            && "configure".equals(mName)
                            && "()V".equals(mDesc)) {
                            super.visitMethodInsn(Opcodes.INVOKESTATIC, BS_OWNER, GUARD_METHOD, GUARD_DESC, false);
                            injectedCalls[0]++;
                        }
                    }
                };
            }

            @Override
            public void visitEnd() {
                if (!hasGuard) {
                    guardMn.accept(cv);
                }
                super.visitEnd();
            }
        };
        cr.accept(cv, 0);
        if (injectedCalls[0] != 1) {
            throw new IllegalStateException(
                "Expected 1 guard call injection after LoggerConfigurator.configure() in "
                    + BS_OWNER + ".bootstrap(), got " + injectedCalls[0]);
        }
        byte[] out = cw.toByteArray();
        verifyClass(out, BS_OWNER);
        if (!isBootstrapperPatched(out)) {
            throw new IllegalStateException("Post-check failed for " + BS_OWNER);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String op = args[0];
        Path lcIn = Path.of(args[1]);
        Path bsIn = Path.of(args[2]);
        byte[] lcRaw = Files.readAllBytes(lcIn);
        byte[] bsRaw = Files.readAllBytes(bsIn);

        if ("check".equals(op)) {
            boolean lcOk = isLoggerConfiguratorPatched(lcRaw);
            boolean bsOk = isBootstrapperPatched(bsRaw);
            if (lcOk && bsOk) {
                System.out.println("CHECK_OK logger_configurator=true bootstrapper=true");
                System.exit(0);
            } else {
                System.out.println("CHECK_PENDING logger_configurator=" + lcOk + " bootstrapper=" + bsOk);
                System.exit(1);
            }
            return;
        }
        if ("apply".equals(op)) {
            Path lcHelper = Path.of(args[3]);
            Path bsHelper = Path.of(args[4]);
            Path lcOut = Path.of(args[5]);
            Path bsOut = Path.of(args[6]);
            byte[] lcNew = patchLoggerConfigurator(lcRaw, lcHelper);
            byte[] bsNew = patchBootstrapper(bsRaw, bsHelper);
            int changed = 0;
            if (lcNew != null) {
                Files.createDirectories(lcOut.getParent());
                Files.write(lcOut, lcNew);
                changed++;
            }
            if (bsNew != null) {
                Files.createDirectories(bsOut.getParent());
                Files.write(bsOut, bsNew);
                changed++;
            }
            System.out.println("APPLY_DONE changed=" + changed);
            return;
        }
        throw new IllegalArgumentException("Unknown op: " + op);
    }
}
"""


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        return path / DEFAULT_JAR_NAME
    return path


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, data: bytes) -> None:
    low = zi.filename.lower()
    is_jij = low.endswith(".jar") or (low.startswith("meta-inf/jarjar/") and low.endswith(".jar"))
    comp = (
        zipfile.ZIP_STORED
        if (zi.is_dir() or is_jij or zi.compress_type == zipfile.ZIP_STORED)
        else zipfile.ZIP_DEFLATED
    )
    out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
    out_zi.compress_type = comp
    out_zi.external_attr = zi.external_attr
    out_zi.create_system = zi.create_system
    out_zi.comment = zi.comment
    out_zi.extra = b""
    if comp == zipfile.ZIP_STORED:
        out_zi.file_size = len(data)
        out_zi.compress_size = len(data)
        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
    else:
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                if zi.filename in seen:
                    raise RuntimeError(f"Duplicate entry in source JAR {jar_path.name}: {zi.filename}")
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                _write_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
            bad_jij = [
                i.filename
                for i in zchk.infolist()
                if i.filename.lower().startswith("meta-inf/jarjar/")
                and i.filename.lower().endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"Non-ZIP_STORED JiJ entries in {jar_path.name}: {bad_jij}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_asm(jar_path: Path, op: str, asm_dir: str | None) -> tuple[int, dict[str, bytes], str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    with tempfile.TemporaryDirectory(prefix="asynclogger_ncdfe_") as td:
        wd = Path(td)
        asm_src = wd / "PatchAsyncLoggerNettyNcdfe26_4.java"
        asm_src.write_text(JAVA_ASM_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(asm_src)], check=True)

        lc_in = wd / "in" / LOGGER_CONFIGURATOR_CLS
        bs_in = wd / "in" / BOOTSTRAPPER_CLS
        lc_in.parent.mkdir(parents=True, exist_ok=True)
        bs_in.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (LOGGER_CONFIGURATOR_CLS, BOOTSTRAPPER_CLS):
                if req not in names:
                    raise RuntimeError(f"{jar_path.name}: missing {req}")
            lc_in.write_bytes(zf.read(LOGGER_CONFIGURATOR_CLS))
            bs_in.write_bytes(zf.read(BOOTSTRAPPER_CLS))

        if op == "check":
            res = subprocess.run(
                [java, "-cp", f"{wd}{sep}{asm_cp}", "PatchAsyncLoggerNettyNcdfe26_4", "check", str(lc_in), str(bs_in)],
                capture_output=True,
                text=True,
            )
            return res.returncode, {}, (res.stdout + res.stderr).strip()

        # Compile helper methods with javac --release 21 to guarantee exact StackMapTable frames
        stubs_src = wd / "helpers_src"
        helpers_out = wd / "helpers_bin"
        helpers_out.mkdir(parents=True, exist_ok=True)
        files = {
            "org/apache/logging/log4j/core/Logger.java": STUB_LOG4J_CORE_LOGGER,
            "org/apache/logging/log4j/util/LoaderUtil.java": STUB_LOG4J_LOADER_UTIL,
            "me/decce/asynclogger/util/ImplLookupAccessor.java": STUB_IMPL_LOOKUP,
            "me/decce/asynclogger/core/LoggerConfigurator.java": HELPER_LOGGER_CONFIGURATOR,
            "me/decce/asynclogger/service/Bootstrapper.java": HELPER_BOOTSTRAPPER,
        }
        src_paths: list[str] = []
        for rel, content in files.items():
            p = stubs_src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            src_paths.append(str(p))
        subprocess.run([javac, "--release", "21", "-d", str(helpers_out), *src_paths], check=True)

        lc_helper = helpers_out / LOGGER_CONFIGURATOR_CLS
        bs_helper = helpers_out / BOOTSTRAPPER_CLS
        lc_out = wd / "out" / LOGGER_CONFIGURATOR_CLS
        bs_out = wd / "out" / BOOTSTRAPPER_CLS

        res = subprocess.run(
            [
                java,
                "-cp",
                f"{wd}{sep}{asm_cp}",
                "PatchAsyncLoggerNettyNcdfe26_4",
                "apply",
                str(lc_in),
                str(bs_in),
                str(lc_helper),
                str(bs_helper),
                str(lc_out),
                str(bs_out),
            ],
            capture_output=True,
            text=True,
        )
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM apply failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        if lc_out.is_file():
            replacements[LOGGER_CONFIGURATOR_CLS] = lc_out.read_bytes()
        if bs_out.is_file():
            replacements[BOOTSTRAPPER_CLS] = bs_out.read_bytes()
        return 0, replacements, msg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff AsyncLogger Log4j2 guard is applied")
    mode.add_argument("--apply", action="store_true", help="Apply AsyncLogger Log4j2 guard in place")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    ap.add_argument("target", type=Path, help="Path to asynclogger-2.2.3+26.3-neoforge.jar or mods directory")
    ns = ap.parse_args()

    jar_path = resolve_jar(ns.target)
    if not jar_path.is_file():
        print(f"MISSING {jar_path}", file=sys.stderr)
        return 1

    if ns.check:
        rc, _, msg = run_asm(jar_path, "check", ns.asm_dir)
        print(f"CHECK {jar_path.name}: {msg}")
        return 0 if rc == 0 else 1

    _, replacements, msg = run_asm(jar_path, "apply", ns.asm_dir)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}: {msg}")
        return 0
    _rewrite_jar(jar_path, replacements)
    print(f"PATCHED {jar_path.name}: {len(replacements)} classes updated ({msg})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
