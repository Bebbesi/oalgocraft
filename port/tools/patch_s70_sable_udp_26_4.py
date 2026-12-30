#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bugfix patcher for Sable UDP keep-alive
starvation and dead-channel cleanup (MC 26.4 / Java 25).

Target:
  sable-neoforge-26.4-2.0.7.jar
    - dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerClient.class:
      1. Root cause of `UDP connection with <addr> failed to respond to any keep-alive
         packets after ~25000ms, kicking them to TCP`:
         `channelRead0` previously queued ALL incoming UDP packets (including
         `SableUDPClientboundKeepAlivePacket`) onto `SableClient.NETWORK_EVENT_LOOP`,
         which is drained ONLY on the Minecraft client main/render thread inside
         `MinecraftMixin.sable$tickPlotContainer()`. Any >25s client main-thread stall
         (world join chunk storm, shader compile, resource reload, alt-tab freeze)
         starved keep-alive replies even though the client Netty UDP socket remained
         healthy, permanently downgrading the session to TCP.
         Fix: intercept `SableUDPClientboundKeepAlivePacket` inside `channelRead0`
         via `oalgo$tryHandleKeepAlive(Connection, ChannelHandlerContext,
         AddressedSableUDPPacket)` and send `SableUDPServerboundAlivePacket` directly
         on the Netty I/O event loop (with null/isConnected/isOpen/InetSocketAddress/
         non-null InetAddress guards and `ChannelFutureListener.FIRE_EXCEPTION_ON_FAILURE`).
         All other UDP packets continue through `SableClient.NETWORK_EVENT_LOOP`.
      2. `channelInactive(ChannelHandlerContext)`:
         Calls `oalgo$clearDeadChannel(this.connection, ctx.channel())` so a dropped
         or closed UDP DatagramChannel is cleared from `ConnectionExtension` instead of
         leaving a stale dead channel reference while TCP remains connected.

Uses a dedicated marker field (`oalgo$s70SableUdp`) and leaves `channelActive` and
existing `channelInactive` logging untouched so it is 100% commutative with
`patch_opt_sable_26_4.py` (`oalgo$optSable264`).

Bytecode rules: ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) ONLY (never
COMPUTE_FRAMES), explicit F_NEW stack-map frames, CheckClassAdapter + BasicVerifier,
binary duplicate (name, desc) member check, ZIP_STORED preserved on directories and
META-INF/jarjar/*.jar, JAR signatures stripped, atomic replace.

Usage:
  py -3.14 -B port/tools/patch_s70_sable_udp_26_4.py --check [--mods <dir> | <jar_or_dir>...] [--asm-dir <path>]
  py -3.14 -B port/tools/patch_s70_sable_udp_26_4.py --apply [--mods <dir> | <jar_or_dir>...] [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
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
    sha256_file,
    verify_zip_integrity,
)

SABLE_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
TARGET_CLASS = "dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerClient.class"

JAVA_PATCHER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS70SableUdp264 {
    static final String MARKER = "oalgo$s70SableUdp";
    static final String OWNER = "dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerClient";
    static final String CONN = "net/minecraft/network/Connection";
    static final String CONN_EXT = "dev/ryanhcode/sable/mixinterface/udp/ConnectionExtension";
    static final String CTX = "io/netty/channel/ChannelHandlerContext";
    static final String CH = "io/netty/channel/Channel";
    static final String CH_FUTURE = "io/netty/channel/ChannelFuture";
    static final String CH_FUTURE_LISTENER = "io/netty/channel/ChannelFutureListener";
    static final String GEN_LISTENER = "io/netty/util/concurrent/GenericFutureListener";
    static final String ADDR_PKT = "dev/ryanhcode/sable/network/udp/AddressedSableUDPPacket";
    static final String PKT_IF = "dev/ryanhcode/sable/network/udp/SableUDPPacket";
    static final String KA_PKT = "dev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket";
    static final String ALIVE_PKT = "dev/ryanhcode/sable/network/packets/udp/SableUDPServerboundAlivePacket";
    static final String SOCK_ADDR = "java/net/SocketAddress";
    static final String INET_SOCK_ADDR = "java/net/InetSocketAddress";
    static final String INET_ADDR = "java/net/InetAddress";

    static final String TRY_KA_NAME = "oalgo$tryHandleKeepAlive";
    static final String TRY_KA_DESC = "(L" + CONN + ";L" + CTX + ";L" + ADDR_PKT + ";)Z";
    static final String CLEAR_CH_NAME = "oalgo$clearDeadChannel";
    static final String CLEAR_CH_DESC = "(L" + CONN + ";L" + CH + ";)V";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + name + desc);
    }

    static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode buildTryHandleKeepAlive() {
        // private static boolean oalgo$tryHandleKeepAlive(Connection conn, ChannelHandlerContext ctx, AddressedSableUDPPacket msg)
        // locals: 0=conn, 1=ctx, 2=msg, 3=ch, 4=raw, 5=isa, 6=addr, 7=target
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            TRY_KA_NAME, TRY_KA_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode lNotKa = new LabelNode();
        LabelNode lKa = new LabelNode();
        LabelNode lHandled = new LabelNode();

        // if (msg == null || !(msg.packet() instanceof SableUDPClientboundKeepAlivePacket)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNotKa));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADDR_PKT, "packet", "()L" + PKT_IF + ";", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, KA_PKT));
        il.add(new JumpInsnNode(Opcodes.IFNE, lKa));

        il.add(lNotKa);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CONN, CTX, ADDR_PKT}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Channel ch = ctx.channel();
        // if (conn != null && conn.isConnected() && ch != null && ch.isOpen()) {
        il.add(lKa);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CONN, CTX, ADDR_PKT}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHandled));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN, "isConnected", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lHandled));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHandled));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CTX, "channel", "()L" + CH + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHandled));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CH, "isOpen", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lHandled));

        // SocketAddress raw = conn.getRemoteAddress();
        // if (raw instanceof InetSocketAddress isa) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN, "getRemoteAddress", "()L" + SOCK_ADDR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, INET_SOCK_ADDR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lHandled));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INET_SOCK_ADDR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // InetAddress addr = isa.getAddress();
        // if (addr != null) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INET_SOCK_ADDR, "getAddress", "()L" + INET_ADDR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHandled));

        // InetSocketAddress target = new InetSocketAddress(addr, isa.getPort());
        il.add(new TypeInsnNode(Opcodes.NEW, INET_SOCK_ADDR));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INET_SOCK_ADDR, "getPort", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, INET_SOCK_ADDR, "<init>", "(L" + INET_ADDR + ";I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // ch.writeAndFlush(new AddressedSableUDPPacket(new SableUDPServerboundAlivePacket(), target))
        //   .addListener(ChannelFutureListener.FIRE_EXCEPTION_ON_FAILURE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, ADDR_PKT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.NEW, ALIVE_PKT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ALIVE_PKT, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ADDR_PKT, "<init>", "(L" + PKT_IF + ";L" + INET_SOCK_ADDR + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CH, "writeAndFlush", "(Ljava/lang/Object;)L" + CH_FUTURE + ";", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CH_FUTURE_LISTENER, "FIRE_EXCEPTION_ON_FAILURE", "L" + CH_FUTURE_LISTENER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CH_FUTURE, "addListener", "(L" + GEN_LISTENER + ";)L" + CH_FUTURE + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        // return true; (prefix of 3 locals valid for all branches targeting lHandled)
        il.add(lHandled);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CONN, CTX, ADDR_PKT}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildClearDeadChannel() {
        // private static void oalgo$clearDeadChannel(Connection conn, Channel ch)
        // if (conn instanceof ConnectionExtension ext && ext.sable$getUDPChannel() == ch) ext.sable$setUDPChannel(null);
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            CLEAR_CH_NAME, CLEAR_CH_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONN_EXT));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CONN_EXT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONN_EXT, "sable$getUDPChannel", "()L" + CH + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONN_EXT, "sable$setUDPChannel", "(L" + CH + ";)V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CONN, CH}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + cn.name);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + cn.name);
            }
        }
    }

    static void verify(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        checkUniqueMembers(cn);
        for (MethodNode m : cn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<BasicValue>(new BasicVerifier()).analyze(cn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String action = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = args.length > 2 ? Path.of(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected class " + cn.name);
        }

        MethodNode cr0 = requireMethod(cn, "channelRead0", "(L" + CTX + ";L" + ADDR_PKT + ";)V");
        MethodNode cin = requireMethod(cn, "channelInactive", "(L" + CTX + ";)V");

        boolean hasMarker = hasField(cn, MARKER);
        boolean hasTryHelper = hasMethod(cn, TRY_KA_NAME, TRY_KA_DESC);
        boolean hasClearHelper = hasMethod(cn, CLEAR_CH_NAME, CLEAR_CH_DESC);
        boolean hasReadCall = hasCall(cr0, OWNER, TRY_KA_NAME, TRY_KA_DESC);
        boolean hasInactiveCall = hasCall(cin, OWNER, CLEAR_CH_NAME, CLEAR_CH_DESC);

        boolean allDone = hasMarker && hasTryHelper && hasClearHelper && hasReadCall && hasInactiveCall;
        if ("check".equals(action)) {
            if (allDone) {
                System.out.println("CHECK_OK");
                return;
            }
            System.out.println("PENDING marker=" + hasMarker + " tryHelper=" + hasTryHelper
                + " clearHelper=" + hasClearHelper + " readCall=" + hasReadCall + " inactiveCall=" + hasInactiveCall);
            System.exit(1);
        }

        if (!"apply".equals(action)) {
            throw new IllegalArgumentException("Unknown action: " + action);
        }
        if (allDone) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (hasMarker || hasTryHelper || hasClearHelper || hasReadCall || hasInactiveCall) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: partial patch state detected");
        }

        // Verify expected single RETURN in channelInactive (after existing body/log)
        AbstractInsnNode cinReturn = null;
        int cinReturns = 0;
        for (AbstractInsnNode n = cin.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                cinReturn = n;
                cinReturns++;
            }
        }
        if (cinReturns != 1 || cinReturn == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected 1 RETURN in channelInactive, got " + cinReturns);
        }

        // 1. Add helper methods
        cn.methods.add(buildTryHandleKeepAlive());
        cn.methods.add(buildClearDeadChannel());

        // 2. Prepend direct keep-alive handling to channelRead0
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "connection", "L" + CONN + ";"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, TRY_KA_NAME, TRY_KA_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{OWNER, CTX, ADDR_PKT}, 0, new Object[0]));
        cr0.instructions.insertBefore(cr0.instructions.getFirst(), guard);

        // 3. Append dead-channel clear before channelInactive's trailing RETURN
        InsnList cleanup = new InsnList();
        cleanup.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cleanup.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "connection", "L" + CONN + ";"));
        cleanup.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cleanup.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CTX, "channel", "()L" + CH + ";", true));
        cleanup.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, CLEAR_CH_NAME, CLEAR_CH_DESC, false));
        cin.instructions.insertBefore(cinReturn, cleanup);

        // 4. Add dedicated idempotency marker field
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(outPath, out);
        System.out.println("PATCHED " + OWNER + " (" + raw.length + " -> " + out.length + " B)");
    }
}
"""


def resolve_jars(targets: list[Path]) -> list[Path]:
    jars: list[Path] = []
    for t in targets:
        if t.is_file():
            jars.append(t)
        elif t.is_dir():
            cand = t / SABLE_JAR_NAME
            if cand.is_file():
                jars.append(cand)
            else:
                jars.extend(sorted(t.glob("sable-neoforge-*.jar")))
        else:
            raise FileNotFoundError(f"Target not found: {t}")
    if not jars:
        raise FileNotFoundError(f"No {SABLE_JAR_NAME} found in {[str(t) for t in targets]}")
    return jars


def rewrite_jar_strip_sigs(jar_path: Path, replacements: dict[str, bytes]) -> int:
    """Atomically rewrite jar stripping signatures and preserving ZIP_STORED on dirs & JiJ JARs."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        stripped += 1
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=out_info.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return stripped


def compile_java_patcher(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "PatchS70SableUdp264.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    classes = work_dir / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{classes}{os.pathsep}{asm_cp}"


def process_jar(jar_path: Path, apply_mode: bool, java: str, cp: str, work_dir: Path) -> int:
    in_p = work_dir / "handler_in.class"
    out_p = work_dir / "handler_out.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS} in {jar_path.name}")
        in_p.write_bytes(zf.read(TARGET_CLASS))
    if out_p.exists():
        out_p.unlink()

    action = "apply" if apply_mode else "check"
    cmd = [java, "-cp", cp, "PatchS70SableUdp264", action, str(in_p)]
    if apply_mode:
        cmd.append(str(out_p))
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.stdout:
        print(res.stdout, end="")
    if res.stderr:
        print(res.stderr, end="", file=sys.stderr)

    if not apply_mode:
        return res.returncode
    if res.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={res.returncode})")
    if not out_p.exists():
        return 0

    before = sha256_file(jar_path)
    stripped = rewrite_jar_strip_sigs(jar_path, {TARGET_CLASS: out_p.read_bytes()})
    after = sha256_file(jar_path)
    print(f"REWRITTEN {jar_path.name} sha256 {before[:16]} -> {after[:16]} stripped_sigs={stripped}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    grp.add_argument("--apply", action="store_true", help="Apply patch atomically (idempotent)")
    ap.add_argument("--mods", type=Path, help="Mods directory containing sable-neoforge-26.4-2.0.7.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("targets", nargs="*", type=Path, help="Optional jar file(s) or mods dir(s)")
    args = ap.parse_args()

    target_list = list(args.targets)
    if args.mods is not None:
        target_list.insert(0, args.mods)
    if not target_list:
        ap.error("Specify --mods <dir> or at least one target jar/directory.")

    try:
        jars = resolve_jars(target_list)
        with tempfile.TemporaryDirectory(prefix="patch_s70_sable_udp_") as td:
            work_dir = Path(td)
            java, cp = compile_java_patcher(work_dir, args.asm_dir)
            worst_rc = 0
            for idx, jar in enumerate(jars):
                sub = work_dir / f"job_{idx}"
                sub.mkdir(parents=True, exist_ok=True)
                rc = process_jar(jar, args.apply, java, cp, sub)
                if rc == 1 and worst_rc == 0:
                    worst_rc = 1
                elif rc not in (0, 1):
                    return 2
            return worst_rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
