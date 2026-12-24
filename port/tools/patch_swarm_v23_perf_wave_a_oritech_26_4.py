#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave A performance patcher for oritech-2.0.0-exp18.jar (#3121):
- Replaces per-packet Field reflection (Field.get / Field.set / isAssignableFrom / getAutoCodec)
  in rearth/oritech/api/networking/NetworkManager#encodeFields & #decodeFields with a per-class,
  per-SyncType cached VarHandle plan (OalgoNetworkFieldCache):
  * ConcurrentHashMap<Class<?>, FieldPlan[][]> indexed by SyncType.ordinal() (thread-safe,
    zero hashCode collision risk, zero Iterator allocation).
  * Pre-computes VarHandle via MethodHandles.privateLookupIn(declaringClass, LOOKUP).unreflectVarHandle(f)
    (with safe Field fallback if inaccessible), isUpdatable, autoCodec, isLevelCodec, and field name.
  * Direct indexed array loop in encodeFields & decodeFields.

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS; preserves ZIP_STORED on
META-INF/jarjar/*.jar entries; deterministic timestamps; atomic rewrite.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MARKER_CACHE = "rearth/oritech/api/networking/OalgoNetworkFieldCache.class"
TARGET_NM = "rearth/oritech/api/networking/NetworkManager.class"

FIXED_DT = (2026, 1, 1, 0, 0, 0)


def _find_jdk_bin(tool: str) -> str:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{tool}.exe",
        Path(os.environ.get("JAVA_HOME", "")) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return tool


def _find_asm_jars() -> list[str]:
    roots = [
        r"C:\oalgocraft\_build\porter-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\_worldgen_bench\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gradle-9.4.1\lib",
    ]
    for r in roots:
        if not os.path.isdir(r):
            continue
        asm = sorted(glob.glob(os.path.join(r, "**", "asm-9.*.jar"), recursive=True))
        tree = sorted(glob.glob(os.path.join(r, "**", "asm-tree-9.*.jar"), recursive=True))
        if asm and tree:
            return [asm[-1], tree[-1]]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm + asm-tree) JARs")


STUB_FILES: dict[str, str] = {
    "io/netty/buffer/ByteBuf.java": """
package io.netty.buffer;
public abstract class ByteBuf {}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
public abstract class Level {}
""",
    "net/minecraft/network/codec/StreamCodec.java": """
package net.minecraft.network.codec;
public interface StreamCodec<B, V> {
    V decode(B buf);
    void encode(B buf, V value);
}
""",
    "org/slf4j/Logger.java": """
package org.slf4j;
public interface Logger {
    void warn(String format, Object arg1, Object arg2);
}
""",
    "rearth/oritech/Oritech.java": """
package rearth.oritech;
import org.slf4j.Logger;
public class Oritech {
    public static Logger LOGGER;
}
""",
    "rearth/oritech/api/networking/SyncType.java": """
package rearth.oritech.api.networking;
public enum SyncType {
    INITIAL, TICK, SPARSE_TICK, GUI_TICK, GUI_OPEN, CUSTOM
}
""",
    "rearth/oritech/api/networking/UpdatableField.java": """
package rearth.oritech.api.networking;
import io.netty.buffer.ByteBuf;
import net.minecraft.network.codec.StreamCodec;
public interface UpdatableField<T, R> {
    R getDeltaData();
    T getFullData();
    StreamCodec<? extends ByteBuf, R> getDeltaCodec();
    StreamCodec<? extends ByteBuf, T> getFullCodec();
    boolean useDeltaOnly(SyncType type);
    void handleFullUpdate(T data);
    void handleDeltaUpdate(R data);
}
""",
    "rearth/oritech/api/networking/LevelPacketCodec.java": """
package rearth.oritech.api.networking;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.level.Level;
public interface LevelPacketCodec<I, T> extends StreamCodec<I, T> {
    T decode(I buf, Level level);
    void encode(I buf, T value, Level level);
}
""",
    "rearth/oritech/api/networking/NetworkManager.java": """
package rearth.oritech.api.networking;
import java.lang.reflect.Field;
import java.util.List;
import net.minecraft.network.codec.StreamCodec;
public class NetworkManager {
    static List<Field> getCachedFields(Object target, SyncType type) { return null; }
    public static StreamCodec getAutoCodec(Field field) { return null; }
}
""",
}

HELPER_FILES: dict[str, str] = {
    "rearth/oritech/api/networking/OalgoNetworkFieldCache.java": """
package rearth.oritech.api.networking;

import io.netty.buffer.ByteBuf;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.reflect.Field;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.level.Level;
import rearth.oritech.Oritech;

@SuppressWarnings({"unchecked", "rawtypes"})
public final class OalgoNetworkFieldCache {
    private static final MethodHandles.Lookup LOOKUP = MethodHandles.lookup();
    private static final int SYNC_TYPE_COUNT = SyncType.values().length;
    private static final ConcurrentHashMap<Class<?>, FieldPlan[][]> PLAN_CACHE = new ConcurrentHashMap<>();

    private static final class FieldPlan {
        final String name;
        final VarHandle vh;
        final Field fallbackField;
        final boolean isUpdatable;
        final StreamCodec autoCodec;
        final boolean isLevelCodec;

        FieldPlan(Field f) {
            this.name = f.getName();
            this.fallbackField = f;
            VarHandle resolved = null;
            try {
                MethodHandles.Lookup priv = MethodHandles.privateLookupIn(f.getDeclaringClass(), LOOKUP);
                resolved = priv.unreflectVarHandle(f);
            } catch (Throwable ignored) {
                resolved = null;
            }
            this.vh = resolved;
            this.isUpdatable = UpdatableField.class.isAssignableFrom(f.getType());
            if (!this.isUpdatable) {
                StreamCodec codec = null;
                try {
                    codec = NetworkManager.getAutoCodec(f);
                } catch (Throwable ignored) {
                    codec = null;
                }
                this.autoCodec = codec;
                this.isLevelCodec = codec instanceof LevelPacketCodec;
            } else {
                this.autoCodec = null;
                this.isLevelCodec = false;
            }
        }

        Object get(Object target) throws IllegalAccessException {
            return vh != null ? vh.get(target) : fallbackField.get(target);
        }

        void set(Object target, Object value) throws IllegalAccessException {
            if (vh != null) {
                vh.set(target, value);
            } else {
                fallbackField.set(target, value);
            }
        }
    }

    private OalgoNetworkFieldCache() {}

    private static FieldPlan[] getPlans(Object target, SyncType type) {
        Class<?> cls = target.getClass();
        FieldPlan[][] byType = PLAN_CACHE.get(cls);
        if (byType == null) {
            FieldPlan[][] fresh = new FieldPlan[SYNC_TYPE_COUNT][];
            FieldPlan[][] existing = PLAN_CACHE.putIfAbsent(cls, fresh);
            byType = existing != null ? existing : fresh;
        }
        int ord = type.ordinal();
        FieldPlan[] plans = byType[ord];
        if (plans != null) {
            return plans;
        }
        List<Field> fields = NetworkManager.getCachedFields(target, type);
        int n = fields.size();
        FieldPlan[] built = new FieldPlan[n];
        for (int i = 0; i < n; i++) {
            built[i] = new FieldPlan(fields.get(i));
        }
        byType[ord] = built;
        return built;
    }

    public static int encodeFields(Object target, SyncType type, ByteBuf buf, Level level) {
        FieldPlan[] plans = getPlans(target, type);
        int count = 0;
        for (int i = 0, n = plans.length; i < n; i++) {
            FieldPlan plan = plans[i];
            try {
                if (plan.isUpdatable) {
                    UpdatableField uf = (UpdatableField) plan.get(target);
                    boolean delta = uf.useDeltaOnly(type);
                    Object data = delta ? uf.getDeltaData() : uf;
                    StreamCodec codec = delta ? uf.getDeltaCodec() : uf.getFullCodec();
                    if (codec instanceof LevelPacketCodec lpc) {
                        lpc.encode(buf, data, level);
                    } else {
                        codec.encode(buf, data);
                    }
                } else {
                    StreamCodec codec = plan.autoCodec != null ? plan.autoCodec : NetworkManager.getAutoCodec(plan.fallbackField);
                    Object val = plan.get(target);
                    if (plan.isLevelCodec || codec instanceof LevelPacketCodec) {
                        ((LevelPacketCodec) codec).encode(buf, val, level);
                    } else {
                        codec.encode(buf, val);
                    }
                }
                count++;
            } catch (Exception e) {
                Oritech.LOGGER.warn("failed to encode field: {}", plan.name, e);
            }
        }
        return count;
    }

    public static void decodeFields(Object target, SyncType type, ByteBuf buf, Level level) {
        FieldPlan[] plans = getPlans(target, type);
        for (int i = 0, n = plans.length; i < n; i++) {
            FieldPlan plan = plans[i];
            try {
                if (plan.isUpdatable) {
                    UpdatableField uf = (UpdatableField) plan.get(target);
                    boolean delta = uf.useDeltaOnly(type);
                    StreamCodec codec = delta ? uf.getDeltaCodec() : uf.getFullCodec();
                    Object decoded;
                    if (codec instanceof LevelPacketCodec lpc) {
                        decoded = lpc.decode(buf, level);
                    } else {
                        decoded = codec.decode(buf);
                    }
                    if (delta) {
                        uf.handleDeltaUpdate(decoded);
                    } else {
                        uf.handleFullUpdate(decoded);
                    }
                } else {
                    StreamCodec codec = plan.autoCodec != null ? plan.autoCodec : NetworkManager.getAutoCodec(plan.fallbackField);
                    Object decoded;
                    if (plan.isLevelCodec || codec instanceof LevelPacketCodec) {
                        decoded = ((LevelPacketCodec) codec).decode(buf, level);
                    } else {
                        decoded = codec.decode(buf);
                    }
                    plan.set(target, decoded);
                }
            } catch (Exception e) {
                Oritech.LOGGER.warn("failed to decode field: {}", plan.name, e);
            }
        }
    }
}
""",
}

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class OritechWaveAPatcher {
    public static void main(String[] args) throws Exception {
        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean widenedCached = false;
        boolean patchedEncode = false;
        boolean patchedDecode = false;

        for (MethodNode mn : cn.methods) {
            if ("getCachedFields".equals(mn.name)
                    && "(Ljava/lang/Object;Lrearth/oritech/api/networking/SyncType;)Ljava/util/List;".equals(mn.desc)) {
                mn.access &= ~Opcodes.ACC_PRIVATE;
                widenedCached = true;
            } else if ("encodeFields".equals(mn.name)
                    && "(Ljava/lang/Object;Lrearth/oritech/api/networking/SyncType;Lio/netty/buffer/ByteBuf;Lnet/minecraft/world/level/Level;)I".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "rearth/oritech/api/networking/OalgoNetworkFieldCache",
                        "encodeFields",
                        mn.desc,
                        false));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                patchedEncode = true;
            } else if ("decodeFields".equals(mn.name)
                    && "(Ljava/lang/Object;Lrearth/oritech/api/networking/SyncType;Lio/netty/buffer/ByteBuf;Lnet/minecraft/world/level/Level;)V".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "rearth/oritech/api/networking/OalgoNetworkFieldCache",
                        "decodeFields",
                        mn.desc,
                        false));
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                patchedDecode = true;
            }
        }

        if (!widenedCached || !patchedEncode || !patchedDecode) {
            throw new IllegalStateException("Oritech patch failed: widened=" + widenedCached
                    + " encode=" + patchedEncode + " decode=" + patchedDecode);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }
}
"""


def _compile_helpers_and_patcher(td: Path, asm_jars: list[str]) -> tuple[dict[str, bytes], Path]:
    javac = _find_jdk_bin("javac")
    stubs_dir = td / "stubs"
    helpers_dir = td / "helpers"
    stubs_out = td / "stubs_out"
    helpers_out = td / "helpers_out"
    patcher_dir = td / "patcher"
    for d in (stubs_dir, helpers_dir, stubs_out, helpers_out, patcher_dir):
        d.mkdir(parents=True, exist_ok=True)

    stub_srcs: list[str] = []
    for rel, src in STUB_FILES.items():
        p = stubs_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.strip() + "\n", encoding="utf-8")
        stub_srcs.append(str(p))

    subprocess.run(
        [javac, "--release", "25", "-g:none", "-d", str(stubs_out), *stub_srcs],
        check=True,
    )

    helper_srcs: list[str] = []
    for rel, src in HELPER_FILES.items():
        p = helpers_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.strip() + "\n", encoding="utf-8")
        helper_srcs.append(str(p))

    subprocess.run(
        [javac, "--release", "25", "-g:none", "-cp", str(stubs_out), "-d", str(helpers_out), *helper_srcs],
        check=True,
    )

    helper_bytes: dict[str, bytes] = {}
    for cls_file in sorted(helpers_out.rglob("*.class")):
        rel_name = cls_file.relative_to(helpers_out).as_posix()
        helper_bytes[rel_name] = cls_file.read_bytes()

    patcher_src = patcher_dir / "OritechWaveAPatcher.java"
    patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    subprocess.run(
        [javac, "--release", "25", "-cp", cp, "-d", str(patcher_dir), str(patcher_src)],
        check=True,
    )
    return helper_bytes, patcher_dir


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    if TARGET_NM not in names:
        return False, False
    return True, MARKER_CACHE in names


def _apply_jar(jar_path: Path) -> None:
    asm_jars = _find_asm_jars()
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        helper_bytes, patcher_dir = _compile_helpers_and_patcher(td, asm_jars)
        cp = os.pathsep.join([str(patcher_dir), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            in_f = td / "nm_in.class"
            out_f = td / "nm_out.class"
            in_f.write_bytes(zin.read(TARGET_NM))
            subprocess.run(
                [java_bin, "-cp", cp, "OritechWaveAPatcher", str(in_f), str(out_f)],
                check=True,
            )
            patched_nm = out_f.read_bytes()

            tmp_jar = jar_path.with_suffix(".jar.tmp")
            written: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    fn = info.filename
                    new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    new_info.comment = info.comment
                    new_info.extra = info.extra
                    new_info.create_system = info.create_system
                    if fn == TARGET_NM:
                        zout.writestr(new_info, patched_nm)
                    elif fn in helper_bytes:
                        zout.writestr(new_info, helper_bytes[fn])
                    else:
                        zout.writestr(new_info, zin.read(fn))
                    written.add(fn)
                for fn in sorted(helper_bytes.keys()):
                    if fn in written:
                        continue
                    new_info = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, helper_bytes[fn])
        os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave A performance patcher for oritech-2.0.0-exp18.jar")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        is_target, already = _is_patched(zf)

    if not is_target:
        print(f"ERROR: Not oritech-2.0.0-exp18.jar: {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if already:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        print(f"UNPATCHED: {jar_path.name}")
        return 1

    if already:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    _apply_jar(jar_path)
    print(f"PATCHED: {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
