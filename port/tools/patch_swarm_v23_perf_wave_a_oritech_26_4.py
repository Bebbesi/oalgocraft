#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave A performance patcher for oritech-2.0.0-exp18.jar (#3121):
- Replaces per-packet Field reflection (Field.get / Field.set / isAssignableFrom / getAutoCodec)
  in rearth/oritech/api/networking/NetworkManager#encodeFields & #decodeFields with a per-class,
  per-SyncType cached VarHandle plan (OalgoNetworkFieldCache):
  * ConcurrentHashMap<Class<?>, FieldPlan[][]> indexed by SyncType.ordinal() (thread-safe,
    zero hashCode collision risk, zero Iterator allocation).
  * Pre-computes VarHandle via MethodHandles.privateLookupIn(declaringClass, LOOKUP).unreflectVarHandle(f)
    (with safe Field fallback for inaccessible or final fields where VarHandle.AccessMode.SET is
    unsupported), isUpdatable, autoCodec, isLevelCodec, and field name.
  * Direct indexed array loop in encodeFields & decodeFields.

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + CheckClassAdapter/BasicVerifier;
preserves ZIP_STORED on META-INF/jarjar/*.jar entries; deterministic timestamps; atomic rewrite.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths as _find_asm_jars, find_java_tool as _find_jdk_bin

MARKER_CACHE = "rearth/oritech/api/networking/OalgoNetworkFieldCache.class"
MARKER_FIELD_PLAN = "rearth/oritech/api/networking/OalgoNetworkFieldCache$FieldPlan.class"
TARGET_NM = "rearth/oritech/api/networking/NetworkManager.class"
V2_FIELD_PLAN_MARKERS = (b"canSetVh", b"isAccessModeSupported")

FIXED_DT = (2026, 1, 1, 0, 0, 0)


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
import java.lang.reflect.Modifier;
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
import java.lang.reflect.Modifier;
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
        final boolean canSetVh;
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
            boolean setSupported = false;
            if (resolved != null && !Modifier.isFinal(f.getModifiers())) {
                try {
                    setSupported = resolved.isAccessModeSupported(VarHandle.AccessMode.SET);
                } catch (Throwable ignored) {
                    setSupported = false;
                }
            }
            this.canSetVh = setSupported;
            this.isUpdatable = UpdatableField.class.isAssignableFrom(f.getType());
            if (!this.isUpdatable && !this.canSetVh) {
                try {
                    f.setAccessible(true);
                } catch (Throwable ignored) {
                    // Match NetworkManager behavior if inaccessible
                }
            }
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
            if (canSetVh) {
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
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.nio.file.*;

public final class OritechWaveAPatcher {
    private static final String CACHE_OWNER = "rearth/oritech/api/networking/OalgoNetworkFieldCache";
    private static final String ENCODE_DESC =
            "(Ljava/lang/Object;Lrearth/oritech/api/networking/SyncType;Lio/netty/buffer/ByteBuf;Lnet/minecraft/world/level/Level;)I";
    private static final String DECODE_DESC =
            "(Ljava/lang/Object;Lrearth/oritech/api/networking/SyncType;Lio/netty/buffer/ByteBuf;Lnet/minecraft/world/level/Level;)V";
    private static final String CACHED_FIELDS_DESC =
            "(Ljava/lang/Object;Lrearth/oritech/api/networking/SyncType;)Ljava/util/List;";

    private static void verifyClassBytes(byte[] bytes, String label) throws Exception {
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("VERIFY_FAIL " + label + " " + chk.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    private static boolean isAlreadyDelegating(MethodNode mn, String targetName, String desc, int retOpcode) {
        if (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty()) return false;
        AbstractInsnNode[] real = java.util.Arrays.stream(mn.instructions.toArray())
                .filter(i -> !(i instanceof LabelNode) && !(i instanceof LineNumberNode) && !(i instanceof FrameNode))
                .toArray(AbstractInsnNode[]::new);
        if (real.length != 6) return false;
        for (int i = 0; i < 4; i++) {
            if (!(real[i] instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ALOAD || vi.var != i) return false;
        }
        if (!(real[4] instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKESTATIC
                || !CACHE_OWNER.equals(mi.owner)
                || !targetName.equals(mi.name)
                || !desc.equals(mi.desc)) {
            return false;
        }
        return real[5].getOpcode() == retOpcode;
    }

    public static void main(String[] args) throws Exception {
        if (args.length >= 1 && "--verify".equals(args[0])) {
            int count = 0;
            for (int i = 1; i < args.length; i++) {
                Path p = Path.of(args[i]);
                verifyClassBytes(Files.readAllBytes(p), p.getFileName().toString());
                count++;
            }
            System.out.println("VERIFIED=" + count + " fail=0");
            return;
        }

        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean widenedCached = false;
        boolean patchedEncode = false;
        boolean patchedDecode = false;
        boolean modified = false;

        for (MethodNode mn : cn.methods) {
            if ("getCachedFields".equals(mn.name) && CACHED_FIELDS_DESC.equals(mn.desc)) {
                if ((mn.access & Opcodes.ACC_PRIVATE) != 0) {
                    mn.access &= ~Opcodes.ACC_PRIVATE;
                    modified = true;
                }
                widenedCached = true;
            } else if ("encodeFields".equals(mn.name) && ENCODE_DESC.equals(mn.desc)) {
                if (!isAlreadyDelegating(mn, "encodeFields", ENCODE_DESC, Opcodes.IRETURN)) {
                    mn.instructions.clear();
                    mn.tryCatchBlocks.clear();
                    mn.localVariables = null;
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    mn.instructions.add(new MethodInsnNode(
                            Opcodes.INVOKESTATIC, CACHE_OWNER, "encodeFields", mn.desc, false));
                    mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                    modified = true;
                }
                patchedEncode = true;
            } else if ("decodeFields".equals(mn.name) && DECODE_DESC.equals(mn.desc)) {
                if (!isAlreadyDelegating(mn, "decodeFields", DECODE_DESC, Opcodes.RETURN)) {
                    mn.instructions.clear();
                    mn.tryCatchBlocks.clear();
                    mn.localVariables = null;
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    mn.instructions.add(new MethodInsnNode(
                            Opcodes.INVOKESTATIC, CACHE_OWNER, "decodeFields", mn.desc, false));
                    mn.instructions.add(new InsnNode(Opcodes.RETURN));
                    modified = true;
                }
                patchedDecode = true;
            }
        }

        if (!widenedCached || !patchedEncode || !patchedDecode) {
            throw new IllegalStateException("Oritech patch failed: widened=" + widenedCached
                    + " encode=" + patchedEncode + " decode=" + patchedDecode);
        }

        byte[] outBytes;
        if (modified) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            outBytes = cw.toByteArray();
        } else {
            outBytes = bytes;
        }
        verifyClassBytes(outBytes, "NetworkManager.class");
        Files.write(outPath, outBytes);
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
    helper_paths: list[str] = []
    for cls_file in sorted(helpers_out.rglob("*.class")):
        rel_name = cls_file.relative_to(helpers_out).as_posix()
        helper_bytes[rel_name] = cls_file.read_bytes()
        helper_paths.append(str(cls_file))

    patcher_src = patcher_dir / "OritechWaveAPatcher.java"
    patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    subprocess.run(
        [javac, "--release", "25", "-cp", cp, "-d", str(patcher_dir), str(patcher_src)],
        check=True,
    )
    java_bin = _find_jdk_bin("java")
    verify_cp = os.pathsep.join([str(patcher_dir), *asm_jars])
    subprocess.run(
        [java_bin, "-cp", verify_cp, "OritechWaveAPatcher", "--verify", *helper_paths],
        check=True,
    )
    return helper_bytes, patcher_dir


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    if TARGET_NM not in names:
        return False, False
    if MARKER_CACHE not in names or MARKER_FIELD_PLAN not in names:
        return True, False
    nm_bytes = zf.read(TARGET_NM)
    if b"OalgoNetworkFieldCache" not in nm_bytes:
        return True, False
    fp_bytes = zf.read(MARKER_FIELD_PLAN)
    return True, all(marker in fp_bytes for marker in V2_FIELD_PLAN_MARKERS)


def _run_self_test() -> int:
    import hashlib

    asm_jars = _find_asm_jars()
    java_bin = _find_jdk_bin("java")
    javac_bin = _find_jdk_bin("javac")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        helper_bytes, _patcher_dir = _compile_helpers_and_patcher(td, asm_jars)

        # 1. Runtime test against final, private final List, primitive, String, and UpdatableField targets.
        rt_dir = td / "rt"
        rt_out = td / "rt_out"
        rt_dir.mkdir()
        rt_out.mkdir()
        test_stubs = {
            "io/netty/buffer/ByteBuf.java": """
package io.netty.buffer;
import java.util.ArrayDeque;
import java.util.Deque;
public class ByteBuf {
    public final Deque<Object> queue = new ArrayDeque<>();
}
""",
            "net/minecraft/network/codec/StreamCodec.java": """
package net.minecraft.network.codec;
import io.netty.buffer.ByteBuf;
public interface StreamCodec<B, V> {
    V decode(B buf);
    void encode(B buf, V value);
    static StreamCodec<ByteBuf, Object> queueCodec(Object nextDecoded) {
        return new StreamCodec<>() {
            @Override public Object decode(ByteBuf buf) { return buf.queue.isEmpty() ? nextDecoded : buf.queue.removeFirst(); }
            @Override public void encode(ByteBuf buf, Object value) { buf.queue.addLast(value); }
        };
    }
}
""",
            "rearth/oritech/api/networking/NetworkManager.java": """
package rearth.oritech.api.networking;
import io.netty.buffer.ByteBuf;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.network.codec.StreamCodec;
public class NetworkManager {
    public static List<Field> FIELDS = new ArrayList<>();
    public static Map<String, StreamCodec> CODECS;
    private static List<Field> getCachedFields(Object target, SyncType type) { return FIELDS; }
    public static StreamCodec getAutoCodec(Field field) { return CODECS.get(field.getName()); }
    public static int encodeFields(Object target, SyncType type, ByteBuf buf, net.minecraft.world.level.Level level) {
        return -1;
    }
    public static void decodeFields(Object target, SyncType type, ByteBuf buf, net.minecraft.world.level.Level level) {
        throw new IllegalStateException("unpatched");
    }
}
""",
            "SelfTest.java": """
import io.netty.buffer.ByteBuf;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import net.minecraft.network.codec.StreamCodec;
import org.slf4j.Logger;
import rearth.oritech.Oritech;
import rearth.oritech.api.networking.NetworkManager;
import rearth.oritech.api.networking.SyncType;
import rearth.oritech.api.networking.UpdatableField;

public class SelfTest {
    static final class ProgressBox {
        final int value;
        ProgressBox(int value) { this.value = value; }
    }
    static final class TestUpdatable implements UpdatableField<TestUpdatable, Integer> {
        int value = 1;
        @Override public Integer getDeltaData() { return value; }
        @Override public TestUpdatable getFullData() { return this; }
        @Override public StreamCodec<ByteBuf, Integer> getDeltaCodec() {
            return new StreamCodec<>() {
                @Override public Integer decode(ByteBuf buf) { return (Integer) buf.queue.removeFirst(); }
                @Override public void encode(ByteBuf buf, Integer v) { buf.queue.addLast(v); }
            };
        }
        @Override public StreamCodec<ByteBuf, TestUpdatable> getFullCodec() {
            return new StreamCodec<>() {
                @Override public TestUpdatable decode(ByteBuf buf) {
                    TestUpdatable copy = new TestUpdatable();
                    copy.value = (Integer) buf.queue.removeFirst();
                    return copy;
                }
                @Override public void encode(ByteBuf buf, TestUpdatable v) { buf.queue.addLast(v.value); }
            };
        }
        @Override public boolean useDeltaOnly(SyncType type) { return false; }
        @Override public void handleFullUpdate(TestUpdatable data) { value = data.value; }
        @Override public void handleDeltaUpdate(Integer data) { value = data; }
    }
    static final class Target {
        public final ProgressBox progress = new ProgressBox(1);
        private final List<String> connectedAddons = new ArrayList<>(List.of("a"));
        private final List<String> openSlots = new ArrayList<>(List.of("s1"));
        private int intField = 3;
        private boolean boolField = false;
        private float floatField = 1.5f;
        private double doubleField = 2.5d;
        private long longField = 7L;
        private byte byteField = 1;
        private short shortField = 2;
        public String strField = "old";
        public final TestUpdatable updatable = new TestUpdatable();
    }
    public static void main(String[] args) throws Exception {
        List<String> warns = new ArrayList<>();
        Oritech.LOGGER = new Logger() {
            @Override public void warn(String format, Object arg1, Object arg2) {
                warns.add(format + " arg1=" + arg1 + " arg2=" + arg2);
            }
        };
        Target src = new Target();
        Target dst = new Target();
        List<Field> fields = new ArrayList<>();
        HashMap<String, StreamCodec> codecs = new HashMap<>();
        for (String name : new String[]{
                "progress", "connectedAddons", "openSlots",
                "intField", "boolField", "floatField", "doubleField",
                "longField", "byteField", "shortField", "strField", "updatable"}) {
            Field f = Target.class.getDeclaredField(name);
            f.setAccessible(true);
            fields.add(f);
            codecs.put(name, StreamCodec.queueCodec(null));
        }
        // Mutate src values to distinguish encoded vs initial dst values
        Field pField = Target.class.getDeclaredField("progress");
        pField.setAccessible(true);
        pField.set(src, new ProgressBox(99));
        Field ca = Target.class.getDeclaredField("connectedAddons");
        ca.setAccessible(true);
        ca.set(src, List.of("x", "y"));
        Field os = Target.class.getDeclaredField("openSlots");
        os.setAccessible(true);
        os.set(src, List.of("s9"));
        for (String[] kv : new String[][]{
                {"intField", "42"}, {"boolField", "true"}, {"floatField", "3.25"},
                {"doubleField", "6.5"}, {"longField", "123456"}, {"byteField", "9"},
                {"shortField", "321"}}) {
            Field f = Target.class.getDeclaredField(kv[0]);
            f.setAccessible(true);
            switch (kv[0]) {
                case "intField" -> f.setInt(src, 42);
                case "boolField" -> f.setBoolean(src, true);
                case "floatField" -> f.setFloat(src, 3.25f);
                case "doubleField" -> f.setDouble(src, 6.5d);
                case "longField" -> f.setLong(src, 123456L);
                case "byteField" -> f.setByte(src, (byte) 9);
                case "shortField" -> f.setShort(src, (short) 321);
            }
        }
        src.strField = "new";
        src.updatable.value = 77;
        // Also test final fields without pre-calling setAccessible(true)
        Field caFresh = Target.class.getDeclaredField("connectedAddons");
        fields.set(1, caFresh);
        NetworkManager.FIELDS = fields;
        NetworkManager.CODECS = codecs;

        ByteBuf buf = new ByteBuf();
        int encoded = NetworkManager.encodeFields(src, SyncType.GUI_TICK, buf, null);
        if (encoded != fields.size() || !warns.isEmpty()) {
            throw new AssertionError("encoded=" + encoded + " expected=" + fields.size() + " warns=" + warns);
        }
        NetworkManager.decodeFields(dst, SyncType.GUI_TICK, buf, null);
        if (!warns.isEmpty()) throw new AssertionError("decode warns=" + warns);

        if (dst.progress.value != 99) throw new AssertionError("progress=" + dst.progress.value);
        if (!List.of("x", "y").equals(ca.get(dst))) throw new AssertionError("connectedAddons=" + ca.get(dst));
        if (!List.of("s9").equals(os.get(dst))) throw new AssertionError("openSlots=" + os.get(dst));
        if (dst.intField != 42 || !dst.boolField || dst.floatField != 3.25f || dst.doubleField != 6.5d
                || dst.longField != 123456L || dst.byteField != 9 || dst.shortField != 321) {
            throw new AssertionError("primitive mismatch");
        }
        if (!"new".equals(dst.strField)) throw new AssertionError("strField=" + dst.strField);
        if (dst.updatable.value != 77) throw new AssertionError("updatable=" + dst.updatable.value);
        System.out.println("SELF_TEST_RUNTIME=PASS encoded=" + encoded + " warns=0");
    }
}
""",
        }
        rt_srcs: list[str] = []
        for rel, src in test_stubs.items():
            p = rt_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(src.strip() + "\n", encoding="utf-8")
            rt_srcs.append(str(p))

        # Copy base stubs that weren't overridden by test_stubs
        base_stubs = td / "stubs_out"
        helpers_out = td / "helpers_out"
        subprocess.run(
            [
                javac_bin,
                "--release",
                "25",
                "-cp",
                os.pathsep.join([str(helpers_out), str(base_stubs)]),
                "-d",
                str(rt_out),
                *rt_srcs,
            ],
            check=True,
        )

        # 2. Synthetic JAR checks: unpatched -> apply -> check -> idempotent apply, plus v1 upgrade -> check -> apply -> check
        synth = td / "synth.jar"
        nm_unpatched = (rt_out / TARGET_NM).read_bytes()
        with zipfile.ZipFile(synth, "w") as zf:
            zf.writestr(TARGET_NM, nm_unpatched)
        with zipfile.ZipFile(synth, "r") as zf:
            assert _is_patched(zf) == (True, False), "expected unpatched"
        _apply_jar(synth)
        h1 = hashlib.sha256(synth.read_bytes()).hexdigest()
        with zipfile.ZipFile(synth, "r") as zf:
            assert _is_patched(zf) == (True, True), "expected patched after apply"
            assert helper_bytes.keys() <= set(zf.namelist()), "missing helper classes"
        _apply_jar(synth)
        h2 = hashlib.sha256(synth.read_bytes()).hexdigest()
        assert h1 == h2, f"not deterministic/idempotent: {h1} != {h2}"

        # Run SelfTest through the ASM-patched synth.jar (widened NetworkManager.getCachedFields + delegating encode/decode)
        subprocess.run(
            [java_bin, "-cp", os.pathsep.join([str(synth), str(rt_out), str(base_stubs)]), "SelfTest"],
            check=True,
        )

        v1 = td / "v1.jar"
        with zipfile.ZipFile(synth, "r") as zin, zipfile.ZipFile(v1, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == MARKER_FIELD_PLAN:
                    data = data.replace(b"canSetVh", b"oldField").replace(b"isAccessModeSupported", b"oldMethodNamePadding0")
                zout.writestr(info, data)
        with zipfile.ZipFile(v1, "r") as zf:
            assert _is_patched(zf) == (True, False), "expected v1 detected as outdated"
        _apply_jar(v1)
        with zipfile.ZipFile(v1, "r") as zf:
            assert _is_patched(zf) == (True, True), "expected v1 upgraded to v2"

        print("SELF_TEST=PASS (check/apply/idempotent/v1-upgrade)")
    return 0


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
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    if args.self_test:
        return _run_self_test()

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
