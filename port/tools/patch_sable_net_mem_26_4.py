#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave 6 patcher for Sable + nested Veil 4.4.1
unload leaks, UDP networking optimization, crash-safe external storage, and daemon/shutdown
hygiene (MC 26.4 / Java 25).

Target:
  sable-neoforge-26.4-2.0.7.jar (12 outer Sable classes + 7 nested Veil JiJ classes = 19 total;
  preserves ZIP_STORED on META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar and
  META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar; strips JAR signatures).

Outer Sable JAR (12 classes — strictly disjoint from w06-sable-fix-core/perf/render):
  1. dev/ryanhcode/sable/neoforge/mixin/compatibility/create/big_outlines_interaction/BigOutlinesMixin:
     - sable$useSubLevelInclusiveCast: wraps SableRaycastHelper.rayCastUntilWithSublevels(...)
       in try/finally resetting static sable$predicateSubLevel = null (fixes P0 ClientLevel leak).
  2. dev/ryanhcode/sable/neoforge/SableNeoForgeClient:
     - Adds public static oalgo$unloadClientSubLevels(ClientLevel) + private static oalgo$onClientDisconnect().
     - lambda$new$4 (ClientPlayerNetworkEvent.LoggingOut): clears SableClient.NETWORK_EVENT_LOOP,
       stops GIZMO_HANDLER (when mc.gui != null), clears Flywheel RENDER_POSES (when loaded),
       and unloads all ClientSubLevels on Minecraft.getInstance().level (preserves <init> anchor).
  3. dev/ryanhcode/sable/mixin/plot/MinecraftMixin:
     - Adds @Unique WeakReference<ClientLevel> oalgo$lastLevel + @Unique oalgo$checkLevelChange().
     - Detects dimension switch / disconnect transitions in sable$tickPlotContainer, unloads
       previous ClientLevel's sub-levels, clears NETWORK_EVENT_LOOP & Flywheel RENDER_POSES,
       and calls VeilLevelPerspectiveRenderer.free() (without clearing NETWORK_EVENT_LOOP on initial join).
  4. dev/ryanhcode/sable/network/client/SableClientNetworkEventLoop:
     - Adds AtomicInteger oalgo$queued (cap 4096) and fixes pollTask() peek()+remove()
       NoSuchElementException race using atomic Queue.poll().
  5. dev/ryanhcode/sable/network/udp/SableUDPPacketDecoder:
     - Demotes unknown UDP packet IDs from IOException ERROR floods to DEBUG + return,
       and guards msg.sender() instanceof InetSocketAddress before casting.
  6. dev/ryanhcode/sable/network/packets/udp/SableUDPAuthenticationPacket:
     - Wraps UUID.fromString(token) in try/catch(IllegalArgumentException) -> DEBUG + return;
       bounds lambda$static$1 readUtf() -> readUtf(64).
  7. dev/ryanhcode/sable/network/udp/SableUDPAuthenticationState:
     - Marks state, activeAddress, and lastAlivePingIndex ACC_VOLATILE for lock-free JMM safety.
  8. dev/ryanhcode/sable/network/udp/SableUDPServer:
     - Marks pingIndex ACC_VOLATILE; adds ConcurrentHashMap<InetSocketAddress, SableUDPAuthenticationState>
       oalgo$byAddress for lock-free O(1) receiveAlivePacket; maintains index on auth/re-auth/eviction;
       guards channel != null && channel.isOpen() in sendUDPPacket/sendPings/lambdas while
       preserving patch_opt_sable & patch_s70_sable_opt anchors.
  9. dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerServer:
     - Removes double-logging super.exceptionCaught(ctx, cause) and demotes transient
       PortUnreachableException / ClosedChannelException to DEBUG.
 10. dev/ryanhcode/sable/mixin/udp/ConnectionMixin:
     - Fixes dead-wrapper bug from patch_opt_sable by migrating @Inject from oalgo$connectImpl
       to sable$connect (marking oalgo$connectImpl @Unique non-synthetic).
     - sable$connectToLocalServer: honors SableConfig.DISABLE_UDP_PIPELINE and removes
       duplicate ChannelFuture.syncUninterruptibly() call.
 11. dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem:
     - oalgo$sendMovementUpdatesImpl: adds null-player guard, skips sending empty UDP
       SnapshotInfo packets when entries is empty, and batches UDP flush to final chunk only
       (flush=false on SnapshotInfo & non-final chunks, flush=!it.hasNext() on chunks).
 12. dev/ryanhcode/sable/sublevel/storage/region/SubLevelStorageFile:
     - <init>(Path, Path, int): closes FileChannel on post-open exception (fixes Windows FD leak).
     - writeToExternalFile: calls Files.createDirectories(externalFileDir) before createTempFile
       and channel.force(true) before close().
     - write(int, ByteBuffer): moves temp external file into place BEFORE sectorSpans/writeHeader()
       (with temp cleanup + sector rollback on failure) and guards inline deleteIfExists with
       Files.isDirectory(externalFileDir).
     - createExternalSubLevelInputStream: adds read-only legacy r.<x>.<z>.r/<idx>.slvlo fallback
       for pre-fix worlds migrated to r.<x>.<z>.<i>.s/.

Nested Veil JiJ JAR (`META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`, ZIP_STORED) — 7 classes:
 13. foundry/veil/forge/VeilForgeClientEvents:
     - clientDisconnected: calls VeilLevelPerspectiveRenderer.free() (fixes P0 ClientLevel+GPU leak;
       intentionally does NOT clear QuasarParticles/FlareManager.registryAccess on LoggingOut).
 14. foundry/veil/api/quasar/data/QuasarParticles:
     - Adds public static void oalgo$clearRegistryAccess() resetting registryAccess = RegistryAccess.EMPTY.
 15. foundry/veil/impl/flare/FlareManager:
     - Adds public static void oalgo$clearRegistryAccess() resetting registryAccess = RegistryAccess.EMPTY.
 16. foundry/veil/VeilClient:
     - lambda$init$0 (FreeNativeResourcesEvent shutdown): calls QuasarParticles.oalgo$clearRegistryAccess()
       and FlareManager.oalgo$clearRegistryAccess() (safe L-10 fix without 2nd-join crash).
 17. foundry/veil/api/flare/FlareEffectManager:
     - getTemplate & getModule: null-safe RegistryAccess/Optional lookup instead of .orElseThrow().
 18. foundry/veil/impl/ThreadTaskScheduler:
     - <init>: sets worker threads daemon (setDaemon(true)) before start().
 19. foundry/veil/impl/resource/VeilResourceManagerImpl$PackResourceListener:
     - <init>: sets watchThread daemon (setDaemon(true)) before start().
     - close(): interrupts watchThread and uses bounded join(2000L) instead of unbounded join().

Strict OW2 ASM 9.x invariants:
  - ClassReader.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES)
  - Explicit F_FULL FrameNodes on every added branch target / exception handler
  - CheckClassAdapter + BasicVerifier + unique (name, desc) check on every class
  - Preserves ZIP_STORED on nested JiJ JARs, strips signatures, deterministic & idempotent

Usage:
  py -3 -B port/tools/patch_sable_net_mem_26_4.py --check [--mods <dir> | --jar <jar> | <jar_or_dir>...]
  py -3 -B port/tools/patch_sable_net_mem_26_4.py --apply [--mods <dir> | --jar <jar> | <jar_or_dir>...]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

SABLE_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
VEIL_JIJ_ENTRY = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar"
RAPIER_JIJ_ENTRY = "META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar"

# (mode, jij_entry_or_empty, class_entry)
TARGETS: list[tuple[str, str, str]] = [
    ("big_outlines", "", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/big_outlines_interaction/BigOutlinesMixin.class"),
    ("neoforge_client", "", "dev/ryanhcode/sable/neoforge/SableNeoForgeClient.class"),
    ("mc_mixin", "", "dev/ryanhcode/sable/mixin/plot/MinecraftMixin.class"),
    ("net_loop", "", "dev/ryanhcode/sable/network/client/SableClientNetworkEventLoop.class"),
    ("udp_decoder", "", "dev/ryanhcode/sable/network/udp/SableUDPPacketDecoder.class"),
    ("udp_auth_pkt", "", "dev/ryanhcode/sable/network/packets/udp/SableUDPAuthenticationPacket.class"),
    ("udp_auth_state", "", "dev/ryanhcode/sable/network/udp/SableUDPAuthenticationState.class"),
    ("udp_server", "", "dev/ryanhcode/sable/network/udp/SableUDPServer.class"),
    ("udp_srv_handler", "", "dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerServer.class"),
    ("conn_mixin", "", "dev/ryanhcode/sable/mixin/udp/ConnectionMixin.class"),
    ("tracking_sys", "", "dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem.class"),
    ("storage_file", "", "dev/ryanhcode/sable/sublevel/storage/region/SubLevelStorageFile.class"),
    ("veil_events", VEIL_JIJ_ENTRY, "foundry/veil/forge/VeilForgeClientEvents.class"),
    ("veil_quasar", VEIL_JIJ_ENTRY, "foundry/veil/api/quasar/data/QuasarParticles.class"),
    ("veil_flare_mgr", VEIL_JIJ_ENTRY, "foundry/veil/impl/flare/FlareManager.class"),
    ("veil_client", VEIL_JIJ_ENTRY, "foundry/veil/VeilClient.class"),
    ("veil_flare_fx", VEIL_JIJ_ENTRY, "foundry/veil/api/flare/FlareEffectManager.class"),
    ("veil_scheduler", VEIL_JIJ_ENTRY, "foundry/veil/impl/ThreadTaskScheduler.class"),
    ("veil_watcher", VEIL_JIJ_ENTRY, "foundry/veil/impl/resource/VeilResourceManagerImpl$PackResourceListener.class"),
]

JAVA_PATCHER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSableNetMem264 {
    static final String MARKER = "oalgo$w6SableNetMem";
    static final String UNIQUE_ANN = "Lorg/spongepowered/asm/mixin/Unique;";

    static final String SABLE = "dev/ryanhcode/sable/Sable";
    static final String SABLE_CLIENT = "dev/ryanhcode/sable/SableClient";
    static final String SABLE_CONFIG = "dev/ryanhcode/sable/SableConfig";
    static final String SABLE_NF_CLIENT = "dev/ryanhcode/sable/neoforge/SableNeoForgeClient";
    static final String FLYWHEEL_COMPAT = "dev/ryanhcode/sable/neoforge/compatibility/flywheel/FlywheelCompatNeoForge";
    static final String GIZMO_HANDLER = "dev/ryanhcode/sable/debug/SableClientGizmoHandler";
    static final String NET_LOOP = "dev/ryanhcode/sable/network/client/SableClientNetworkEventLoop";
    static final String CONTAINER = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    static final String CLIENT_CONTAINER = "dev/ryanhcode/sable/api/sublevel/ClientSubLevelContainer";
    static final String SUBLEVEL = "dev/ryanhcode/sable/sublevel/SubLevel";
    static final String CLIENT_SUBLEVEL = "dev/ryanhcode/sable/sublevel/ClientSubLevel";
    static final String REMOVAL_REASON = "dev/ryanhcode/sable/sublevel/storage/SubLevelRemovalReason";
    static final String UDP_SERVER = "dev/ryanhcode/sable/network/udp/SableUDPServer";
    static final String UDP_AUTH_STATE = "dev/ryanhcode/sable/network/udp/SableUDPAuthenticationState";
    static final String UDP_AUTH_STATE_ENUM = UDP_AUTH_STATE + "$State";
    static final String UDP_PKT_TYPE = "dev/ryanhcode/sable/network/udp/SableUDPPacketType";
    static final String UDP_PKT = "dev/ryanhcode/sable/network/udp/SableUDPPacket";
    static final String ADDR_UDP_PKT = "dev/ryanhcode/sable/network/udp/AddressedSableUDPPacket";
    static final String SNAPSHOT_INFO_PKT = "dev/ryanhcode/sable/network/packets/ClientboundSableSnapshotInfoDualPacket";
    static final String SNAPSHOT_PKT = "dev/ryanhcode/sable/network/packets/ClientboundSableSnapshotDualPacket";
    static final String STORAGE_FILE = "dev/ryanhcode/sable/sublevel/storage/region/SubLevelStorageFile";

    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String GUI = "net/minecraft/client/gui/Gui";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    static final String CONNECTION = "net/minecraft/network/Connection";
    static final String REG_FRIENDLY_BUF = "net/minecraft/network/RegistryFriendlyByteBuf";
    static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String REG_ACCESS_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String MOD_CONFIG_SPEC = "net/neoforged/neoforge/common/ModConfigSpec";
    static final String BOOL_VALUE = MOD_CONFIG_SPEC + "$BooleanValue";

    static final String VEIL_PERSP = "foundry/veil/api/client/render/VeilLevelPerspectiveRenderer";
    static final String VEIL_QUASAR = "foundry/veil/api/quasar/data/QuasarParticles";
    static final String VEIL_FLARE_MGR = "foundry/veil/impl/flare/FlareManager";
    static final String FLARE_TEMPLATE = "foundry/veil/api/flare/data/effect/FlareEffectTemplate";
    static final String FLARE_MODULE = "foundry/veil/api/flare/data/effect/FlareModule";

    static final String LOGGER = "org/slf4j/Logger";
    static final String CTX = "io/netty/channel/ChannelHandlerContext";
    static final String CHANNEL = "io/netty/channel/Channel";
    static final String CHANNEL_FUTURE = "io/netty/channel/ChannelFuture";
    static final String DATAGRAM_PKT = "io/netty/channel/socket/DatagramPacket";
    static final String BYTEBUF = "io/netty/buffer/ByteBuf";
    static final String SOCK_ADDR = "java/net/SocketAddress";
    static final String INET_SOCK_ADDR = "java/net/InetSocketAddress";
    static final String PORT_UNREACH = "java/net/PortUnreachableException";
    static final String CLOSED_CH = "java/nio/channels/ClosedChannelException";
    static final String FILE_CH = "java/nio/channels/FileChannel";
    static final String NIO_PATH = "java/nio/file/Path";
    static final String NIO_FILES = "java/nio/file/Files";
    static final String COPY_OPT = "java/nio/file/CopyOption";
    static final String STD_COPY_OPT = "java/nio/file/StandardCopyOption";
    static final String LINK_OPT = "java/nio/file/LinkOption";
    static final String OPEN_OPT = "java/nio/file/OpenOption";
    static final String FILE_ATTR = "java/nio/file/attribute/FileAttribute";
    static final String BITSET = "java/util/BitSet";
    static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String WEAK_REF = "java/lang/ref/WeakReference";

    static final int PRIV_STAT_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    static final int PRIV_STAT_FIN_SYN = PRIV_STAT_SYN | Opcodes.ACC_FINAL;
    static final int PRIV_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

    static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static FieldNode requireField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name);
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addUnique(FieldNode fn) {
        if (fn.visibleAnnotations == null) fn.visibleAnnotations = new ArrayList<>();
        for (AnnotationNode an : fn.visibleAnnotations) {
            if (UNIQUE_ANN.equals(an.desc)) return;
        }
        fn.visibleAnnotations.add(new AnnotationNode(UNIQUE_ANN));
    }

    static void addUnique(MethodNode mn) {
        if (mn.visibleAnnotations == null) mn.visibleAnnotations = new ArrayList<>();
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (UNIQUE_ANN.equals(an.desc)) return;
        }
        mn.visibleAnnotations.add(new AnnotationNode(UNIQUE_ANN));
    }

    static void addMarker(ClassNode cn, boolean isMixin) {
        if (!hasField(cn, MARKER)) {
            FieldNode fn = new FieldNode(PRIV_STAT_FIN_SYN, MARKER, "Z", null, Boolean.TRUE);
            if (isMixin) addUnique(fn);
            cn.fields.add(fn);
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static Object asmTypeToFrame(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            default -> t.getInternalName();
        };
    }

    static Object[] entryLocals(ClassNode cn, MethodNode m) {
        boolean isStatic = (m.access & Opcodes.ACC_STATIC) != 0;
        Type[] args = Type.getArgumentTypes(m.desc);
        Object[] out = new Object[args.length + (isStatic ? 0 : 1)];
        int idx = 0;
        if (!isStatic) out[idx++] = "<init>".equals(m.name) ? Opcodes.UNINITIALIZED_THIS : cn.name;
        for (Type t : args) out[idx++] = asmTypeToFrame(t);
        return out;
    }

    static void convertFramesToFull(ClassNode cn, MethodNode m) {
        List<Object> cur = new ArrayList<>();
        for (Object o : entryLocals(cn, m)) cur.add(o);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                List<Object> stack;
                switch (fn.type) {
                    case Opcodes.F_NEW, Opcodes.F_FULL -> {
                        cur = new ArrayList<>(fn.local != null ? fn.local : List.of());
                        stack = new ArrayList<>(fn.stack != null ? fn.stack : List.of());
                    }
                    case Opcodes.F_APPEND -> {
                        if (fn.local != null) cur.addAll(fn.local);
                        stack = new ArrayList<>();
                    }
                    case Opcodes.F_CHOP -> {
                        int chop = fn.local != null ? fn.local.size() : 0;
                        for (int i = 0; i < chop && !cur.isEmpty(); i++) cur.remove(cur.size() - 1);
                        stack = new ArrayList<>();
                    }
                    case Opcodes.F_SAME -> stack = new ArrayList<>();
                    case Opcodes.F_SAME1 -> stack = new ArrayList<>(fn.stack != null ? fn.stack : List.of());
                    default -> throw new IllegalStateException("Unexpected frame type: " + fn.type);
                }
                fn.type = Opcodes.F_FULL;
                fn.local = new ArrayList<>(cur);
                fn.stack = stack;
            }
        }
    }

    static InsnNode requireSingleReturn(MethodNode m, int retOpcode) {
        InsnNode found = null;
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode in && in.getOpcode() == retOpcode) {
                found = in;
                count++;
            }
        }
        if (count != 1 || found == null) {
            throw new IllegalStateException("Expected 1 return op=" + retOpcode + " in " + m.name + m.desc + ", got " + count);
        }
        return found;
    }

    // =========================================================================
    // 1. BigOutlinesMixin: try/finally null sable$predicateSubLevel
    // =========================================================================
    static boolean patchBigOutlines(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(L" + VEC3 + ";L" + VEC3 + ";Ljava/util/function/Predicate;L" + MINECRAFT
            + ";)Lcom/simibubi/create/foundation/utility/RaycastHelper$PredicateTraceResult;";
        MethodNode m = requireMethod(cn, "sable$useSubLevelInclusiveCast", desc);
        InsnNode ret = requireSingleReturn(m, Opcodes.ARETURN);

        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        m.instructions.insertBefore(m.instructions.getFirst(), lStart);

        InsnList epilogue = new InsnList();
        epilogue.add(new VarInsnNode(Opcodes.ASTORE, 4));
        epilogue.add(lEnd);
        epilogue.add(new InsnNode(Opcodes.ACONST_NULL));
        epilogue.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "sable$predicateSubLevel", "L" + CLIENT_SUBLEVEL + ";"));
        epilogue.add(new VarInsnNode(Opcodes.ALOAD, 4));
        epilogue.add(new InsnNode(Opcodes.ARETURN));

        epilogue.add(lCatch);
        epilogue.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[] { VEC3, VEC3, "java/util/function/Predicate", MINECRAFT },
            1, new Object[] { "java/lang/Throwable" }));
        epilogue.add(new VarInsnNode(Opcodes.ASTORE, 5));
        epilogue.add(new InsnNode(Opcodes.ACONST_NULL));
        epilogue.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "sable$predicateSubLevel", "L" + CLIENT_SUBLEVEL + ";"));
        epilogue.add(new VarInsnNode(Opcodes.ALOAD, 5));
        epilogue.add(new InsnNode(Opcodes.ATHROW));

        m.instructions.insertBefore(ret, epilogue);
        m.instructions.remove(ret);
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
        m.localVariables = null;

        addMarker(cn, true);
        return true;
    }

    // =========================================================================
    // 2. SableNeoForgeClient: disconnect cleanup + ClientSubLevel unload helper
    // =========================================================================
    static boolean patchNeoForgeClient(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // public static void oalgo$unloadClientSubLevels(ClientLevel lvl)
        // locals: 0=lvl, 1=c, 2=all, 3=copy, 4=i, 5=n, 6=sl, 7=ex
        MethodNode unload = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$unloadClientSubLevels", "(L" + CLIENT_LEVEL + ";)V", null, null);
        {
            InsnList il = unload.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lNext = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "getContainer",
                "(L" + CLIENT_LEVEL + ";)L" + CLIENT_CONTAINER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getAllSubLevels", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            Object[] loopLocals = new Object[] {
                CLIENT_LEVEL, CLIENT_CONTAINER, "java/util/List", "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER
            };

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SUBLEVEL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REMOVAL_REASON, "UNLOADED", "L" + REMOVAL_REASON + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "removeSubLevel",
                "(L" + SUBLEVEL + ";L" + REMOVAL_REASON + ";)V", false));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lNext));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Failed to unload client sub-level on disconnect/dimension switch"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "debug", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));

            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CLIENT_LEVEL }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            unload.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(unload);
        }

        // private static void oalgo$onClientDisconnect()
        MethodNode disc = new MethodNode(PRIV_STAT_SYN, "oalgo$onClientDisconnect", "()V", null, null);
        {
            InsnList il = disc.instructions;
            LabelNode lAfterNet = new LabelNode();
            LabelNode lAfterGizmo = new LabelNode();
            LabelNode lAfterFlw = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "NETWORK_EVENT_LOOP", "L" + NET_LOOP + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterNet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "NETWORK_EVENT_LOOP", "L" + NET_LOOP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NET_LOOP, "clear", "()V", false));

            il.add(lAfterNet);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterGizmo));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "gui", "L" + GUI + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterGizmo));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "GIZMO_HANDLER", "L" + GIZMO_HANDLER + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterGizmo));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "GIZMO_HANDLER", "L" + GIZMO_HANDLER + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GIZMO_HANDLER, "stop", "()V", false));

            il.add(lAfterGizmo);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { MINECRAFT }, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLYWHEEL_COMPAT, "FLYWHEEL_LOADED", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterFlw));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLYWHEEL_COMPAT, "preVisualizationFrame", "(L" + LEVEL + ";F)V", false));

            il.add(lAfterFlw);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { MINECRAFT }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$unloadClientSubLevels", "(L" + CLIENT_LEVEL + ";)V", false));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { MINECRAFT }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(disc);
        }

        MethodNode logout = requireMethod(cn, "lambda$new$4",
            "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
        InsnNode ret = requireSingleReturn(logout, Opcodes.RETURN);
        logout.instructions.insertBefore(ret,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$onClientDisconnect", "()V", false));

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 3. MinecraftMixin: WeakReference<ClientLevel> dim-switch / disconnect cleanup
    // =========================================================================
    static boolean patchMinecraftMixin(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        FieldNode lastLvl = new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastLevel", "L" + WEAK_REF + ";", null, null);
        addUnique(lastLvl);
        cn.fields.add(lastLvl);

        // @Unique private void oalgo$checkLevelChange()
        // locals: 0=this, 1=ref, 2=cur, 3=prev
        MethodNode chk = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$checkLevelChange", "()V", null, null);
        addUnique(chk);
        {
            InsnList il = chk.instructions;
            LabelNode lRefNull = new LabelNode();
            LabelNode lHavePrev = new LabelNode();
            LabelNode lTransition = new LabelNode();
            LabelNode lAfterUnload = new LabelNode();
            LabelNode lAfterNet = new LabelNode();
            LabelNode lAfterFlw = new LabelNode();
            LabelNode lUpdateRef = new LabelNode();
            LabelNode lCurNull = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRefNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CLIENT_LEVEL));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHavePrev));

            il.add(lRefNull);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { cn.name, WEAK_REF, CLIENT_LEVEL }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));

            il.add(lHavePrev);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { cn.name, WEAK_REF, CLIENT_LEVEL }, 1, new Object[] { CLIENT_LEVEL }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            Object[] loc4 = new Object[] { cn.name, WEAK_REF, CLIENT_LEVEL, CLIENT_LEVEL };

            // if (prev == cur && (ref == null || cur != null)) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lTransition));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCurNull)); // returns early when ref==null && prev==cur (title screen)
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCurNull)); // returns early when prev==cur && cur!=null (steady in world)

            il.add(lTransition);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            // Only clear previous world's state if ref != null (skip on null -> first world join!)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lUpdateRef));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterUnload));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SABLE_NF_CLIENT, "oalgo$unloadClientSubLevels",
                "(L" + CLIENT_LEVEL + ";)V", false));

            il.add(lAfterUnload);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "NETWORK_EVENT_LOOP", "L" + NET_LOOP + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterNet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "NETWORK_EVENT_LOOP", "L" + NET_LOOP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NET_LOOP, "clear", "()V", false));

            il.add(lAfterNet);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLYWHEEL_COMPAT, "FLYWHEEL_LOADED", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterFlw));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLYWHEEL_COMPAT, "preVisualizationFrame",
                "(L" + LEVEL + ";F)V", false));

            il.add(lAfterFlw);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEIL_PERSP, "free", "()V", false));

            il.add(lUpdateRef);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            LabelNode lSetNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lSetNull);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastLevel", "L" + WEAK_REF + ";"));

            il.add(lCurNull);
            il.add(new FrameNode(Opcodes.F_FULL, 4, loc4, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(chk);
        }

        MethodNode tick = requireMethod(cn, "sable$tickPlotContainer",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$checkLevelChange", "()V", false));
        tick.instructions.insertBefore(tick.instructions.getFirst(), call);

        addMarker(cn, true);
        return true;
    }

    // =========================================================================
    // 4. SableClientNetworkEventLoop: atomic poll() + 4096 queue cap
    // =========================================================================
    static boolean patchNetLoop(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$queued", "L" + ATOMIC_INT + ";", null, null));

        // <init>: initialize oalgo$queued
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        InsnNode ctorRet = requireSingleReturn(ctor, Opcodes.RETURN);
        InsnList initQ = new InsnList();
        initQ.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initQ.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_INT));
        initQ.add(new InsnNode(Opcodes.DUP));
        initQ.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_INT, "<init>", "()V", false));
        initQ.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$queued", "L" + ATOMIC_INT + ";"));
        ctor.instructions.insertBefore(ctorRet, initQ);

        // tell(Runnable): drop if null or queued >= 4096
        MethodNode tell = requireMethod(cn, "tell", "(Ljava/lang/Runnable;)V");
        tell.instructions.clear();
        tell.tryCatchBlocks.clear();
        tell.localVariables = null;
        {
            InsnList il = tell.instructions;
            LabelNode lDrop = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDrop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$queued", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "get", "()I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDrop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$queued", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "incrementAndGet", "()I", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pendingRunnables", "Ljava/util/Queue;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lDrop);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { cn.name, "java/lang/Runnable" }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // pollTask(): atomic Queue.poll() + clamp counter >= 0
        MethodNode poll = requireMethod(cn, "pollTask", "()Z");
        poll.instructions.clear();
        poll.tryCatchBlocks.clear();
        poll.localVariables = null;
        {
            InsnList il = poll.instructions;
            LabelNode lRun = new LabelNode();
            LabelNode lDoRun = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pendingRunnables", "Ljava/util/Queue;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "poll", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Runnable"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRun));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lRun);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { cn.name, "java/lang/Runnable" }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$queued", "L" + ATOMIC_INT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "decrementAndGet", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IFGE, lDoRun));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$queued", "L" + ATOMIC_INT + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));

            il.add(lDoRun);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { cn.name, "java/lang/Runnable" }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "doRunTask", "(Ljava/lang/Runnable;)V", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // clear(): clear queue + reset counter to 0
        MethodNode clr = requireMethod(cn, "clear", "()V");
        InsnNode clrRet = requireSingleReturn(clr, Opcodes.RETURN);
        InsnList resetQ = new InsnList();
        resetQ.add(new VarInsnNode(Opcodes.ALOAD, 0));
        resetQ.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$queued", "L" + ATOMIC_INT + ";"));
        resetQ.add(new InsnNode(Opcodes.ICONST_0));
        resetQ.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "set", "(I)V", false));
        clr.instructions.insertBefore(clrRet, resetQ);

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 5. SableUDPPacketDecoder: DEBUG-drop unknown ID + InetSocketAddress guard
    // =========================================================================
    static boolean patchUdpDecoder(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = requireMethod(cn, "decode",
            "(L" + CTX + ";L" + DATAGRAM_PKT + ";Ljava/util/List;)V");
        convertFramesToFull(cn, m);

        // 5a. Replace `new IOException(...) ... athrow` for unknown packet ID with DEBUG + return
        AbstractInsnNode newIo = null;
        AbstractInsnNode athrow = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/io/IOException".equals(ti.desc)) {
                newIo = ti;
                for (AbstractInsnNode c = ti.getNext(); c != null; c = c.getNext()) {
                    if (c.getOpcode() == Opcodes.ATHROW) {
                        athrow = c;
                        break;
                    }
                }
                break;
            }
        }
        if (newIo == null || athrow == null) {
            throw new IllegalStateException("Missing unknown-packet IOException/athrow in SableUDPPacketDecoder.decode");
        }
        InsnList dropUnknown = new InsnList();
        dropUnknown.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "LOGGER", "L" + LOGGER + ";"));
        dropUnknown.add(new LdcInsnNode("Ignoring unknown UDP packet type {} from {}"));
        dropUnknown.add(new VarInsnNode(Opcodes.ILOAD, 6));
        dropUnknown.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        dropUnknown.add(new VarInsnNode(Opcodes.ALOAD, 2));
        dropUnknown.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DATAGRAM_PKT, "sender", "()L" + SOCK_ADDR + ";", false));
        dropUnknown.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "debug",
            "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
        dropUnknown.add(new InsnNode(Opcodes.RETURN));
        m.instructions.insertBefore(newIo, dropUnknown);
        for (AbstractInsnNode cur = newIo; ; ) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            if (cur == athrow) break;
            cur = nxt;
        }

        // 5b. Guard `msg.sender() instanceof InetSocketAddress` before AddressedSableUDPPacket creation
        AbstractInsnNode newAddr = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ADDR_UDP_PKT.equals(ti.desc)) {
                newAddr = ti;
                break;
            }
        }
        if (newAddr == null) {
            throw new IllegalStateException("Missing new AddressedSableUDPPacket in SableUDPPacketDecoder.decode");
        }
        AbstractInsnNode aloadOut = prevReal(newAddr.getPrevious());
        if (!(aloadOut instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3)) {
            throw new IllegalStateException("Expected aload_3 before new AddressedSableUDPPacket");
        }
        // Locate `aload_2; invokevirtual DatagramPacket.sender()` inside the AddressedSableUDPPacket args
        MethodInsnNode senderCall = null;
        for (AbstractInsnNode c = newAddr.getNext(); c != null; c = c.getNext()) {
            if (c instanceof MethodInsnNode mi && DATAGRAM_PKT.equals(mi.owner) && "sender".equals(mi.name)) {
                senderCall = mi;
                break;
            }
        }
        if (senderCall == null) {
            throw new IllegalStateException("Missing DatagramPacket.sender() call in AddressedSableUDPPacket construction");
        }
        AbstractInsnNode aloadMsg = prevReal(senderCall.getPrevious());
        if (!(aloadMsg instanceof VarInsnNode vm && vm.getOpcode() == Opcodes.ALOAD && vm.var == 2)) {
            throw new IllegalStateException("Expected aload_2 before DatagramPacket.sender()");
        }

        LabelNode lSenderOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DATAGRAM_PKT, "sender", "()L" + SOCK_ADDR + ";", false));
        guard.add(new VarInsnNode(Opcodes.ASTORE, 9));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, INET_SOCK_ADDR));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lSenderOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lSenderOk);
        guard.add(new FrameNode(Opcodes.F_FULL, 10, new Object[] {
            cn.name, CTX, DATAGRAM_PKT, "java/util/List", BYTEBUF,
            Opcodes.INTEGER, Opcodes.INTEGER, UDP_PKT_TYPE, UDP_PKT, SOCK_ADDR
        }, 0, new Object[0]));
        m.instructions.insertBefore(aloadOut, guard);

        // Reuse stored local 9 instead of calling msg.sender() twice
        m.instructions.insertBefore(aloadMsg, new VarInsnNode(Opcodes.ALOAD, 9));
        m.instructions.remove(aloadMsg);
        m.instructions.remove(senderCall);
        m.localVariables = null;

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 6. SableUDPAuthenticationPacket: safe UUID parse + readUtf(64)
    // =========================================================================
    static boolean patchUdpAuthPkt(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        MethodNode hs = requireMethod(cn, "handleServer", "(L" + MC_SERVER + ";L" + INET_SOCK_ADDR + ";)V");
        hs.instructions.clear();
        hs.tryCatchBlocks.clear();
        hs.localVariables = null;
        {
            InsnList il = hs.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, UDP_SERVER, "getServer",
                "(L" + MC_SERVER + ";)L" + UDP_SERVER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "token", "Ljava/lang/String;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "token", "Ljava/lang/String;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "fromString",
                "(Ljava/lang/String;)Ljava/util/UUID;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lTryEnd);

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UDP_SERVER, "receiveAuthenticationPacket",
                "(Ljava/util/UUID;L" + INET_SOCK_ADDR + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { cn.name, MC_SERVER, INET_SOCK_ADDR, UDP_SERVER },
                1, new Object[] { "java/lang/IllegalArgumentException" }));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Ignoring malformed UDP auth token from {}"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "debug", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { cn.name, MC_SERVER, INET_SOCK_ADDR, UDP_SERVER }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            hs.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/IllegalArgumentException"));
        }

        // lambda$static$1: readUtf() -> readUtf(64)
        MethodNode dec = requireMethod(cn, "lambda$static$1", "(L" + REG_FRIENDLY_BUF + ";)L" + cn.name + ";");
        int replaced = 0;
        for (AbstractInsnNode n : dec.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && REG_FRIENDLY_BUF.equals(mi.owner)
                    && "readUtf".equals(mi.name)
                    && "()Ljava/lang/String;".equals(mi.desc)) {
                dec.instructions.insertBefore(mi, new IntInsnNode(Opcodes.BIPUSH, 64));
                mi.desc = "(I)Ljava/lang/String;";
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 readUtf() in SableUDPAuthenticationPacket.lambda$static$1, got " + replaced);
        }

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 7. SableUDPAuthenticationState: volatile state, activeAddress, lastAlivePingIndex
    // =========================================================================
    static boolean patchUdpAuthState(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        requireField(cn, "state").access |= Opcodes.ACC_VOLATILE;
        requireField(cn, "activeAddress").access |= Opcodes.ACC_VOLATILE;
        requireField(cn, "lastAlivePingIndex").access |= Opcodes.ACC_VOLATILE;
        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 8. SableUDPServer: volatile pingIndex, lock-free O(1) receiveAlivePacket,
    //    channel.isOpen() guards (preserves patch_opt_sable & patch_s70_sable_opt)
    // =========================================================================
    static boolean patchUdpServer(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        requireField(cn, "pingIndex").access |= Opcodes.ACC_VOLATILE;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$byAddress", "L" + CHM + ";", null, null));

        // <init>: initialize oalgo$byAddress
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + MC_SERVER + ";L" + CHANNEL + ";)V");
        InsnNode ctorRet = requireSingleReturn(ctor, Opcodes.RETURN);
        InsnList initMap = new InsnList();
        initMap.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initMap.add(new TypeInsnNode(Opcodes.NEW, CHM));
        initMap.add(new InsnNode(Opcodes.DUP));
        initMap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        initMap.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$byAddress", "L" + CHM + ";"));
        ctor.instructions.insertBefore(ctorRet, initMap);

        // Helper: private boolean oalgo$isChannelOpen()
        MethodNode isOpenFn = new MethodNode(PRIV_SYN, "oalgo$isChannelOpen", "()Z", null, null);
        {
            InsnList il = isOpenFn.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "channel", "L" + CHANNEL + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "channel", "L" + CHANNEL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CHANNEL, "isOpen", "()Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(isOpenFn);
        }

        // Helper: private void oalgo$unindexState(Object obj)
        MethodNode unindexFn = new MethodNode(PRIV_SYN, "oalgo$unindexState", "(Ljava/lang/Object;)V", null, null);
        {
            InsnList il = unindexFn.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, UDP_AUTH_STATE));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, UDP_AUTH_STATE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UDP_AUTH_STATE, "getActiveAddress",
                "()L" + INET_SOCK_ADDR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byAddress", "L" + CHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "remove",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { cn.name, "java/lang/Object" }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(unindexFn);
        }

        // Helper: private void oalgo$assignAndIndex(SableUDPAuthenticationState state, InetSocketAddress addr)
        MethodNode assignFn = new MethodNode(PRIV_SYN, "oalgo$assignAndIndex",
            "(L" + UDP_AUTH_STATE + ";L" + INET_SOCK_ADDR + ";)V", null, null);
        {
            InsnList il = assignFn.instructions;
            LabelNode lAfterRm = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UDP_AUTH_STATE, "getActiveAddress",
                "()L" + INET_SOCK_ADDR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterRm));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INET_SOCK_ADDR, "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterRm));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byAddress", "L" + CHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "remove",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lAfterRm);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { cn.name, UDP_AUTH_STATE, INET_SOCK_ADDR, INET_SOCK_ADDR }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UDP_AUTH_STATE, "assignAddress",
                "(L" + INET_SOCK_ADDR + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byAddress", "L" + CHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { cn.name, UDP_AUTH_STATE, INET_SOCK_ADDR, INET_SOCK_ADDR }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(assignFn);
        }

        // beginAuthentication: unindex replaced old state if udpAuthStates.put returned non-null
        {
            MethodNode ba = requireMethod(cn, "beginAuthentication", "(L" + SERVER_PLAYER + ";)V");
            int found = 0;
            for (AbstractInsnNode n : ba.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "put".equals(mi.name)) {
                    AbstractInsnNode pop = nextReal(mi.getNext());
                    if (pop != null && pop.getOpcode() == Opcodes.POP) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new InsnNode(Opcodes.SWAP));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$unindexState",
                            "(Ljava/lang/Object;)V", false));
                        ba.instructions.insertBefore(pop, rep);
                        ba.instructions.remove(pop);
                        found++;
                    }
                }
            }
            if (found != 1) {
                throw new IllegalStateException("Expected 1 Map.put+POP in beginAuthentication, got " + found);
            }
        }

        // receiveAuthenticationPacket: hook assignAddress -> oalgo$assignAndIndex
        {
            MethodNode rap = requireMethod(cn, "receiveAuthenticationPacket",
                "(Ljava/util/UUID;L" + INET_SOCK_ADDR + ";)V");
            int found = 0;
            for (AbstractInsnNode n : rap.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                        && UDP_AUTH_STATE.equals(mi.owner)
                        && "assignAddress".equals(mi.name)) {
                    AbstractInsnNode loadAddr = prevReal(mi.getPrevious());
                    AbstractInsnNode loadState = loadAddr != null ? prevReal(loadAddr.getPrevious()) : null;
                    if (loadAddr instanceof VarInsnNode && loadState instanceof VarInsnNode) {
                        rap.instructions.insertBefore(loadState, new VarInsnNode(Opcodes.ALOAD, 0));
                        rap.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name,
                            "oalgo$assignAndIndex", "(L" + UDP_AUTH_STATE + ";L" + INET_SOCK_ADDR + ";)V", false));
                        found++;
                    }
                }
            }
            if (found != 1) {
                throw new IllegalStateException("Expected 1 assignAddress in receiveAuthenticationPacket, got " + found);
            }
        }

        // sendPings: unindex at both iterator.remove() sites + guard channel.isOpen() before eventLoop.execute()
        {
            MethodNode sp = requireMethod(cn, "sendPings", "()V");
            int rmCount = 0;
            LabelNode loopHead = null;
            MethodInsnNode evLoopCall = null;
            for (AbstractInsnNode n : sp.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                        && "java/util/Iterator".equals(mi.owner)
                        && "remove".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    InsnList un = new InsnList();
                    un.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    un.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    un.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$unindexState",
                        "(Ljava/lang/Object;)V", false));
                    sp.instructions.insert(mi, un);
                    rmCount++;
                } else if (n instanceof MethodInsnNode mi
                        && CHANNEL.equals(mi.owner)
                        && "eventLoop".equals(mi.name)) {
                    evLoopCall = mi;
                }
            }
            if (rmCount != 2 || evLoopCall == null) {
                throw new IllegalStateException("sendPings precondition failed: rmCount=" + rmCount + " evLoop=" + (evLoopCall != null));
            }
            // Find the trailing `goto loopHead` immediately after `eventLoop.execute`
            for (AbstractInsnNode c = evLoopCall.getNext(); c != null; c = c.getNext()) {
                if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                    loopHead = ji.label;
                    break;
                }
            }
            AbstractInsnNode getCh = prevReal(evLoopCall.getPrevious());
            AbstractInsnNode aloadThis = getCh != null ? prevReal(getCh.getPrevious()) : null;
            if (loopHead == null || !(aloadThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0)) {
                throw new IllegalStateException("Could not anchor channel.eventLoop() guard in sendPings");
            }
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$isChannelOpen", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
            sp.instructions.insertBefore(aloadThis, guard);
        }

        // receiveAlivePacket: lock-free O(1) lookup via oalgo$byAddress
        {
            MethodNode ra = requireMethod(cn, "receiveAlivePacket", "(L" + INET_SOCK_ADDR + ";)V");
            ra.instructions.clear();
            ra.tryCatchBlocks.clear();
            ra.localVariables = null;
            InsnList il = ra.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$byAddress", "L" + CHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, UDP_AUTH_STATE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UDP_AUTH_STATE, "getState",
                "()L" + UDP_AUTH_STATE_ENUM + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, UDP_AUTH_STATE_ENUM, "AUTHENTICATED",
                "L" + UDP_AUTH_STATE_ENUM + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pingIndex", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UDP_AUTH_STATE, "setLastAlivePingIndex", "(I)V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { cn.name, INET_SOCK_ADDR }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // sendUDPPacket: null-guard channel at entry + isChannelOpen() guard on remote branch
        {
            MethodNode su = requireMethod(cn, "sendUDPPacket",
                "(L" + SERVER_PLAYER + ";L" + UDP_PKT + ";Z)Z");
            convertFramesToFull(cn, su);
            // Entry: skip inEventLoop check if this.channel == null (jumps to the existing `ifeq 27` target!)
            JumpInsnNode firstIfeq = null;
            for (AbstractInsnNode n = su.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    firstIfeq = ji;
                    break;
                }
            }
            if (firstIfeq == null) {
                throw new IllegalStateException("Missing inEventLoop ifeq in sendUDPPacket");
            }
            InsnList nullGuard = new InsnList();
            nullGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            nullGuard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "channel", "L" + CHANNEL + ";"));
            nullGuard.add(new JumpInsnNode(Opcodes.IFNULL, firstIfeq.label));
            su.instructions.insertBefore(su.instructions.getFirst(), nullGuard);

            // Remote branch (right before `aload_0; getfield udpAuthStates`): if (!oalgo$isChannelOpen()) return false;
            FieldInsnNode getAuthMap = null;
            for (AbstractInsnNode n = su.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && "udpAuthStates".equals(fi.name)) {
                    getAuthMap = fi;
                    break;
                }
            }
            AbstractInsnNode aloadThis = getAuthMap != null ? prevReal(getAuthMap.getPrevious()) : null;
            if (!(aloadThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0)) {
                throw new IllegalStateException("Missing udpAuthStates load in sendUDPPacket");
            }
            LabelNode lOpen = new LabelNode();
            InsnList openGuard = new InsnList();
            openGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            openGuard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$isChannelOpen", "()Z", false));
            openGuard.add(new JumpInsnNode(Opcodes.IFNE, lOpen));
            openGuard.add(new InsnNode(Opcodes.ICONST_0));
            openGuard.add(new InsnNode(Opcodes.IRETURN));
            openGuard.add(lOpen);
            openGuard.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[] { cn.name, SERVER_PLAYER, UDP_PKT, Opcodes.INTEGER, CONNECTION }, 0, new Object[0]));
            su.instructions.insertBefore(aloadThis, openGuard);
        }

        // lambda$sendUDPPacket$0 & lambda$sendPings$0: guard oalgo$isChannelOpen() at entry
        for (String[] lamSpec : new String[][] {
            { "lambda$sendUDPPacket$0", "(L" + UDP_PKT + ";L" + INET_SOCK_ADDR + ";Z)V" },
            { "lambda$sendPings$0", "(Ldev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket;L" + INET_SOCK_ADDR + ";)V" }
        }) {
            MethodNode lm = requireMethod(cn, lamSpec[0], lamSpec[1]);
            Object[] locals = entryLocals(cn, lm);
            LabelNode lGo = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$isChannelOpen", "()Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lGo));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lGo);
            g.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
            lm.instructions.insertBefore(lm.instructions.getFirst(), g);
        }

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 9. SableUDPChannelHandlerServer: remove double-logging + DEBUG transient ICMP/closed
    // =========================================================================
    static boolean patchUdpSrvHandler(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = requireMethod(cn, "exceptionCaught", "(L" + CTX + ";Ljava/lang/Throwable;)V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lDebug = new LabelNode();
        LabelNode lError = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PORT_UNREACH));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDebug));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CLOSED_CH));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lError));

        il.add(lDebug);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { cn.name, CTX, "java/lang/Throwable" }, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "LOGGER", "L" + LOGGER + ";"));
        il.add(new LdcInsnNode("Server UDP channel transient exception"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "debug", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lError);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { cn.name, CTX, "java/lang/Throwable" }, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "LOGGER", "L" + LOGGER + ";"));
        il.add(new LdcInsnNode("Server UDP channel caught exception"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 10. ConnectionMixin: fix dead @Inject wrapper on sable$connect,
    //     DISABLE_UDP_PIPELINE guard + drop duplicate syncUninterruptibly on local
    // =========================================================================
    static boolean patchConnMixin(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // 10a. Migrate @Inject annotations from oalgo$connectImpl -> sable$connect
        String connDesc = "(L" + INET_SOCK_ADDR + ";Lnet/minecraft/server/network/EventLoopGroupHolder;L"
            + CONNECTION + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
        MethodNode wrapper = requireMethod(cn, "sable$connect", connDesc);
        MethodNode impl = requireMethod(cn, "oalgo$connectImpl", connDesc);
        if (impl.visibleAnnotations != null && !impl.visibleAnnotations.isEmpty()) {
            if (wrapper.visibleAnnotations == null) wrapper.visibleAnnotations = new ArrayList<>();
            wrapper.visibleAnnotations.addAll(impl.visibleAnnotations);
            impl.visibleAnnotations = null;
        }
        if (impl.invisibleAnnotations != null && !impl.invisibleAnnotations.isEmpty()) {
            if (wrapper.invisibleAnnotations == null) wrapper.invisibleAnnotations = new ArrayList<>();
            wrapper.invisibleAnnotations.addAll(impl.invisibleAnnotations);
            impl.invisibleAnnotations = null;
        }
        if (impl.visibleParameterAnnotations != null) {
            wrapper.visibleParameterAnnotations = impl.visibleParameterAnnotations;
            wrapper.visibleAnnotableParameterCount = impl.visibleAnnotableParameterCount;
            impl.visibleParameterAnnotations = null;
            impl.visibleAnnotableParameterCount = 0;
        }
        if (impl.invisibleParameterAnnotations != null) {
            wrapper.invisibleParameterAnnotations = impl.invisibleParameterAnnotations;
            wrapper.invisibleAnnotableParameterCount = impl.invisibleAnnotableParameterCount;
            impl.invisibleParameterAnnotations = null;
            impl.invisibleAnnotableParameterCount = 0;
        }
        impl.access &= ~Opcodes.ACC_SYNTHETIC;
        addUnique(impl);

        // 10b. sable$connectToLocalServer: DISABLE_UDP_PIPELINE guard + drop duplicate syncUninterruptibly()
        String localDesc = "(L" + SOCK_ADDR + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;L"
            + CONNECTION + ";)V";
        MethodNode loc = requireMethod(cn, "sable$connectToLocalServer", localDesc);
        Object[] locEntry = entryLocals(cn, loc);
        LabelNode lRun = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CONFIG, "SPEC", "L" + MOD_CONFIG_SPEC + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_CONFIG_SPEC, "isLoaded", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CONFIG, "DISABLE_UDP_PIPELINE", "L" + BOOL_VALUE + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL_VALUE, "get", "()Ljava/lang/Object;", false));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lRun);
        guard.add(new FrameNode(Opcodes.F_FULL, locEntry.length, locEntry, 0, new Object[0]));
        loc.instructions.insertBefore(loc.instructions.getFirst(), guard);

        List<MethodInsnNode> syncCalls = new ArrayList<>();
        for (AbstractInsnNode n : loc.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && CHANNEL_FUTURE.equals(mi.owner)
                    && "syncUninterruptibly".equals(mi.name)
                    && ("()L" + CHANNEL_FUTURE + ";").equals(mi.desc)) {
                syncCalls.add(mi);
            }
        }
        if (syncCalls.size() != 2) {
            throw new IllegalStateException("Expected 2 syncUninterruptibly() in sable$connectToLocalServer, got " + syncCalls.size());
        }
        MethodInsnNode second = syncCalls.get(1);
        AbstractInsnNode load3 = prevReal(second.getPrevious());
        AbstractInsnNode pop = nextReal(second.getNext());
        if (!(load3 instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD && vl.var == 3)
                || pop == null || pop.getOpcode() != Opcodes.POP) {
            throw new IllegalStateException("Unexpected instruction shape around 2nd syncUninterruptibly()");
        }
        loc.instructions.remove(load3);
        loc.instructions.remove(second);
        loc.instructions.remove(pop);

        addMarker(cn, true);
        return true;
    }

    // =========================================================================
    // 11. SubLevelTrackingSystem: null-player guard, skip empty UDP SnapshotInfo,
    //     single UDP flush per player per tick (preserves opt_sable & s70_sable_opt)
    // =========================================================================
    static boolean patchTrackingSys(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // Helper: private static boolean oalgo$isLastChunk(Iterator it) { return !it.hasNext(); }
        MethodNode lastFn = new MethodNode(PRIV_STAT_SYN, "oalgo$isLastChunk", "(Ljava/util/Iterator;)Z", null, null);
        {
            InsnList il = lastFn.instructions;
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { "java/util/Iterator" }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(lastFn);
        }

        MethodNode m = requireMethod(cn, "oalgo$sendMovementUpdatesImpl", "(L" + CONTAINER + ";)V");

        // 11a. Find final map-entry loop head (target of the last GOTO before interpolationTick++)
        //      and the `astore 10` of `ServerPlayer player = (ServerPlayer) level.getPlayerByUUID(uuid)`.
        VarInsnNode playerStore = null;
        LabelNode mapLoopHead = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && "java/util/Map".equals(mi.owner)
                    && "entrySet".equals(mi.name)) {
                // Find the loop head label right after `astore 7`
                for (AbstractInsnNode c = mi.getNext(); c != null; c = c.getNext()) {
                    if (c instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE && vs.var == 7) {
                        for (AbstractInsnNode d = vs.getNext(); d != null; d = d.getNext()) {
                            if (d instanceof LabelNode ln) {
                                mapLoopHead = ln;
                                break;
                            }
                        }
                        break;
                    }
                }
                // Find `getPlayerByUUID -> checkcast ServerPlayer -> astore 10` inside this loop
                for (AbstractInsnNode c = mi.getNext(); c != null; c = c.getNext()) {
                    if (c instanceof MethodInsnNode gm && "getPlayerByUUID".equals(gm.name)) {
                        AbstractInsnNode cc = nextReal(gm.getNext());
                        AbstractInsnNode st = cc != null ? nextReal(cc.getNext()) : null;
                        if (cc instanceof TypeInsnNode ti && SERVER_PLAYER.equals(ti.desc)
                                && st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE && vs.var == 10) {
                            playerStore = vs;
                            break;
                        }
                    }
                }
                break;
            }
        }
        if (mapLoopHead == null || playerStore == null) {
            throw new IllegalStateException("Could not anchor map-entry loop / playerStore in oalgo$sendMovementUpdatesImpl");
        }
        InsnList nullGuard = new InsnList();
        nullGuard.add(new VarInsnNode(Opcodes.ALOAD, 10));
        nullGuard.add(new JumpInsnNode(Opcodes.IFNULL, mapLoopHead));
        m.instructions.insert(playerStore, nullGuard);

        // 11b. Find the 2 sendUDPPacket calls in oalgo$sendMovementUpdatesImpl:
        //      call #1: ClientboundSableSnapshotInfoDualPacket (preceded by iconst_1 -> change to iconst_0,
        //               and insert `if (!it.hasNext()) goto lAfterUdp` right after `astore 15` before it)
        //      call #2: ClientboundSableSnapshotDualPacket (preceded by iconst_1 -> change to oalgo$isLastChunk(it))
        List<MethodInsnNode> udpSends = new ArrayList<>();
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && UDP_SERVER.equals(mi.owner)
                    && "sendUDPPacket".equals(mi.name)
                    && ("(L" + SERVER_PLAYER + ";L" + UDP_PKT + ";Z)Z").equals(mi.desc)) {
                udpSends.add(mi);
            }
        }
        if (udpSends.size() != 2) {
            throw new IllegalStateException("Expected 2 sendUDPPacket calls in oalgo$sendMovementUpdatesImpl, got " + udpSends.size());
        }

        MethodInsnNode infoSend = udpSends.get(0);
        MethodInsnNode snapSend = udpSends.get(1);

        // Verify `astore 15` precedes infoSend and `aload 15; hasNext; ifeq lAfterUdp` follows infoSend
        VarInsnNode iterStore = null;
        for (AbstractInsnNode c = infoSend.getPrevious(); c != null; c = c.getPrevious()) {
            if (c instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE && vs.var == 15) {
                iterStore = vs;
                break;
            }
        }
        LabelNode lAfterUdp = null;
        for (AbstractInsnNode c = infoSend.getNext(); c != null; c = c.getNext()) {
            if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                lAfterUdp = ji.label;
                break;
            }
        }
        AbstractInsnNode infoFlush = prevReal(infoSend.getPrevious());
        AbstractInsnNode snapFlush = prevReal(snapSend.getPrevious());
        if (iterStore == null || lAfterUdp == null
                || infoFlush == null || infoFlush.getOpcode() != Opcodes.ICONST_1
                || snapFlush == null || snapFlush.getOpcode() != Opcodes.ICONST_1) {
            throw new IllegalStateException("Unexpected UDP snapshot send shape in oalgo$sendMovementUpdatesImpl");
        }

        // Skip SnapshotInfo when entries iterator is empty
        InsnList skipEmpty = new InsnList();
        skipEmpty.add(new VarInsnNode(Opcodes.ALOAD, 15));
        skipEmpty.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        skipEmpty.add(new JumpInsnNode(Opcodes.IFEQ, lAfterUdp));
        m.instructions.insert(iterStore, skipEmpty);

        // SnapshotInfo: flush = false (guaranteed at least 1 SnapshotDualPacket follows)
        m.instructions.set(infoFlush, new InsnNode(Opcodes.ICONST_0));

        // SnapshotDualPacket: flush = oalgo$isLastChunk(iterator)
        InsnList lastFlush = new InsnList();
        lastFlush.add(new VarInsnNode(Opcodes.ALOAD, 15));
        lastFlush.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isLastChunk",
            "(Ljava/util/Iterator;)Z", false));
        m.instructions.insertBefore(snapFlush, lastFlush);
        m.instructions.remove(snapFlush);

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 12. SubLevelStorageFile: FD leak fix in <init>, mkdir+force in writeToExternalFile,
    //     crash-safe move-before-writeHeader in write(), legacy .r fallback on read
    // =========================================================================
    static boolean patchStorageFile(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // Helper 1: private static void oalgo$closeQuietly(FileChannel ch, Throwable primary)
        MethodNode closeQ = new MethodNode(PRIV_STAT_SYN, "oalgo$closeQuietly",
            "(L" + FILE_CH + ";Ljava/lang/Throwable;)V", null, null);
        {
            InsnList il = closeQ.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILE_CH, "close", "()V", false));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { FILE_CH, "java/lang/Throwable" },
                1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed",
                "(Ljava/lang/Throwable;)V", false));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { FILE_CH, "java/lang/Throwable" }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            closeQ.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
            cn.methods.add(closeQ);
        }

        // Helper 2: private static void oalgo$moveExternal(Path tmp, Path target, BitSet usedSectors, int start, int len) throws IOException
        MethodNode moveExt = new MethodNode(PRIV_STAT_SYN, "oalgo$moveExternal",
            "(L" + NIO_PATH + ";L" + NIO_PATH + ";L" + BITSET + ";II)V", null,
            new String[] { "java/io/IOException" });
        {
            InsnList il = moveExt.instructions;
            LabelNode lMoveStart = new LabelNode();
            LabelNode lMoveEnd = new LabelNode();
            LabelNode lMoveCatch = new LabelNode();
            LabelNode lDelStart = new LabelNode();
            LabelNode lDelEnd = new LabelNode();
            LabelNode lDelCatch = new LabelNode();
            LabelNode lAfterDel = new LabelNode();

            il.add(lMoveStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, COPY_OPT));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STD_COPY_OPT, "REPLACE_EXISTING", "L" + STD_COPY_OPT + ";"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "move",
                "(L" + NIO_PATH + ";L" + NIO_PATH + ";[L" + COPY_OPT + ";)L" + NIO_PATH + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lMoveEnd);
            il.add(new InsnNode(Opcodes.RETURN));

            Object[] baseLocals = new Object[] { NIO_PATH, NIO_PATH, BITSET, Opcodes.INTEGER, Opcodes.INTEGER };
            Object[] catchLocals = new Object[] { NIO_PATH, NIO_PATH, BITSET, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Throwable" };

            il.add(lMoveCatch);
            il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lDelStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "deleteIfExists", "(L" + NIO_PATH + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lDelEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterDel));

            il.add(lDelCatch);
            il.add(new FrameNode(Opcodes.F_FULL, catchLocals.length, catchLocals, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed",
                "(Ljava/lang/Throwable;)V", false));

            il.add(lAfterDel);
            il.add(new FrameNode(Opcodes.F_FULL, catchLocals.length, catchLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BITSET, "clear", "(II)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ATHROW));

            moveExt.tryCatchBlocks.add(new TryCatchBlockNode(lMoveStart, lMoveEnd, lMoveCatch, "java/lang/Throwable"));
            moveExt.tryCatchBlocks.add(new TryCatchBlockNode(lDelStart, lDelEnd, lDelCatch, "java/lang/Throwable"));
            cn.methods.add(moveExt);
        }

        // Helper 3: private static void oalgo$deleteExternalIfDirExists(Path dir, Path target) throws IOException
        MethodNode delExt = new MethodNode(PRIV_STAT_SYN, "oalgo$deleteExternalIfDirExists",
            "(L" + NIO_PATH + ";L" + NIO_PATH + ";)V", null, new String[] { "java/io/IOException" });
        {
            InsnList il = delExt.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, LINK_OPT));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "isDirectory",
                "(L" + NIO_PATH + ";[L" + LINK_OPT + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "deleteIfExists", "(L" + NIO_PATH + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { NIO_PATH, NIO_PATH }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(delExt);
        }

        // Helper 4: private static Path oalgo$resolveLegacyExternalFile(Path externalFileDir, Path primary)
        // Maps .../r.<x>.<z>.<i>.s/<n>.slvlo -> .../r.<x>.<z>.r/<n>.slvlo
        MethodNode legacyFn = new MethodNode(PRIV_STAT_SYN, "oalgo$resolveLegacyExternalFile",
            "(L" + NIO_PATH + ";L" + NIO_PATH + ";)L" + NIO_PATH + ";", null, null);
        {
            InsnList il = legacyFn.instructions;
            LabelNode lNull = new LabelNode();
            // locals: 0=extDir, 1=primary, 2=dirNamePath, 3=parent, 4=fileName, 5=dirName, 6=dotIdx
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NIO_PATH, "getFileName", "()L" + NIO_PATH + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NIO_PATH, "getParent", "()L" + NIO_PATH + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NIO_PATH, "getFileName", "()L" + NIO_PATH + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NIO_PATH, "toString", "()Ljava/lang/String;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new LdcInsnNode(".s"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNull));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new IntInsnNode(Opcodes.BIPUSH, '.'));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "lastIndexOf", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFLE, lNull));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
            il.add(new LdcInsnNode(".r"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NIO_PATH, "resolve", "(Ljava/lang/String;)L" + NIO_PATH + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, NIO_PATH, "resolve", "(L" + NIO_PATH + ";)L" + NIO_PATH + ";", true));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { NIO_PATH, NIO_PATH }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(legacyFn);
        }

        // 12a. <init>(Path, Path, int): close this.file if post-open initialization throws
        {
            MethodNode ctor = requireMethod(cn, "<init>", "(L" + NIO_PATH + ";L" + NIO_PATH + ";I)V");
            FieldInsnNode putFile = null;
            for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "file".equals(fi.name)) {
                    putFile = fi;
                    break;
                }
            }
            if (putFile == null) {
                throw new IllegalStateException("Missing putfield file in SubLevelStorageFile.<init>");
            }
            InsnNode ret = requireSingleReturn(ctor, Opcodes.RETURN);
            LabelNode lStart = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            ctor.instructions.insert(putFile, lStart);
            ctor.instructions.insertBefore(ret, lEnd);

            InsnList handler = new InsnList();
            handler.add(lCatch);
            handler.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { cn.name, NIO_PATH, NIO_PATH, Opcodes.INTEGER },
                1, new Object[] { "java/lang/Throwable" }));
            handler.add(new VarInsnNode(Opcodes.ASTORE, 13));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 0));
            handler.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "file", "L" + FILE_CH + ";"));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 13));
            handler.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$closeQuietly",
                "(L" + FILE_CH + ";Ljava/lang/Throwable;)V", false));
            handler.add(new VarInsnNode(Opcodes.ALOAD, 13));
            handler.add(new InsnNode(Opcodes.ATHROW));
            ctor.instructions.insert(ret, handler);

            ctor.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
            ctor.localVariables = null;
        }

        // 12b. writeToExternalFile(ByteBuffer): createDirectories(externalFileDir) + channel.force(true)
        {
            MethodNode wte = requireMethod(cn, "writeToExternalFile", "(Ljava/nio/ByteBuffer;)L" + NIO_PATH + ";");
            InsnList mk = new InsnList();
            mk.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "externalFileDir", "L" + NIO_PATH + ";"));
            mk.add(new InsnNode(Opcodes.ICONST_0));
            mk.add(new TypeInsnNode(Opcodes.ANEWARRAY, FILE_ATTR));
            mk.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "createDirectories",
                "(L" + NIO_PATH + ";[L" + FILE_ATTR + ";)L" + NIO_PATH + ";", false));
            mk.add(new InsnNode(Opcodes.POP));
            wte.instructions.insertBefore(wte.instructions.getFirst(), mk);

            // Insert `channel.force(true)` right after tryEnd (which is also the while-loop exit label+frame),
            // and extend tryCatchBlocks.get(0).end to a new label after force(true) so force() is still inside try!
            if (wte.tryCatchBlocks.isEmpty()) {
                throw new IllegalStateException("Expected try-with-resources in writeToExternalFile");
            }
            TryCatchBlockNode tcb = wte.tryCatchBlocks.get(0);
            AbstractInsnNode insertAt = nextReal(tcb.end);
            if (insertAt == null) {
                throw new IllegalStateException("Unexpected end of writeToExternalFile after tryEnd");
            }
            LabelNode lForceEnd = new LabelNode();
            InsnList force = new InsnList();
            force.add(new VarInsnNode(Opcodes.ALOAD, 3));
            force.add(new InsnNode(Opcodes.ICONST_1));
            force.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILE_CH, "force", "(Z)V", false));
            force.add(lForceEnd);
            wte.instructions.insertBefore(insertAt, force);
            tcb.end = lForceEnd;
        }

        // 12c. write(int, ByteBuffer): move external file BEFORE sectorSpans/writeHeader,
        //      guard inline deleteIfExists with Files.isDirectory(externalFileDir)
        {
            MethodNode wr = requireMethod(cn, "write", "(ILjava/nio/ByteBuffer;)V");
            convertFramesToFull(cn, wr);
            // Anchor 1: `aload_0; getfield sectorSpans` after the inline/external write merge (offset 123)
            FieldInsnNode putSpanField = null;
            int seenSectorSpans = 0;
            for (AbstractInsnNode n = wr.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && "sectorSpans".equals(fi.name)) {
                    seenSectorSpans++;
                    if (seenSectorSpans == 2) {
                        putSpanField = fi;
                        break;
                    }
                }
            }
            // Anchor 2: `invokevirtual writeHeader()V` (offset 150)
            MethodInsnNode writeHdr = null;
            // Anchor 3: `invokestatic Files.deleteIfExists(Path)Z` (offset 188) + POP
            MethodInsnNode delCall = null;
            for (AbstractInsnNode n = wr.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "writeHeader".equals(mi.name) && "()V".equals(mi.desc)) {
                    writeHdr = mi;
                } else if (n instanceof MethodInsnNode mi && NIO_FILES.equals(mi.owner) && "deleteIfExists".equals(mi.name)) {
                    delCall = mi;
                }
            }
            AbstractInsnNode aloadThisSpan = putSpanField != null ? prevReal(putSpanField.getPrevious()) : null;
            AbstractInsnNode delPop = delCall != null ? nextReal(delCall.getNext()) : null;
            if (!(aloadThisSpan instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0)
                    || writeHdr == null || delCall == null || delPop == null || delPop.getOpcode() != Opcodes.POP) {
                throw new IllegalStateException("Unexpected instruction layout in SubLevelStorageFile.write");
            }

            Object[] locals12 = new Object[] {
                cn.name, Opcodes.INTEGER, "java/nio/ByteBuffer",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                NIO_PATH, Opcodes.INTEGER, NIO_PATH
            };

            // Before `sectorSpans.put(...)`: compute extTarget (local 11) and if (isExternal) moveExternal(...)
            LabelNode lSkipMove = new LabelNode();
            InsnList preHeader = new InsnList();
            preHeader.add(new VarInsnNode(Opcodes.ALOAD, 0));
            preHeader.add(new VarInsnNode(Opcodes.ILOAD, 1));
            preHeader.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getExternalFilePath",
                "(I)L" + NIO_PATH + ";", false));
            preHeader.add(new VarInsnNode(Opcodes.ASTORE, 11));
            preHeader.add(new VarInsnNode(Opcodes.ILOAD, 8));
            preHeader.add(new JumpInsnNode(Opcodes.IFEQ, lSkipMove));
            preHeader.add(new VarInsnNode(Opcodes.ALOAD, 9));
            preHeader.add(new VarInsnNode(Opcodes.ALOAD, 11));
            preHeader.add(new VarInsnNode(Opcodes.ALOAD, 0));
            preHeader.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "usedSectors", "L" + BITSET + ";"));
            preHeader.add(new VarInsnNode(Opcodes.ILOAD, 10));
            preHeader.add(new VarInsnNode(Opcodes.ILOAD, 7));
            preHeader.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$moveExternal",
                "(L" + NIO_PATH + ";L" + NIO_PATH + ";L" + BITSET + ";II)V", false));
            preHeader.add(lSkipMove);
            preHeader.add(new FrameNode(Opcodes.F_FULL, locals12.length, locals12, 0, new Object[0]));
            wr.instructions.insertBefore(aloadThisSpan, preHeader);

            // Replace everything strictly between `writeHeader()` and the instruction after `delPop`
            // (original 153..191) with: `if (!isExternal) oalgo$deleteExternalIfDirExists(this.externalFileDir, extTarget);`
            // First find the jump target right after `delPop` (should be the label before `iload 4; ifeq 211`)
            AbstractInsnNode afterDel = delPop.getNext();
            LabelNode lPostExt = null;
            for (AbstractInsnNode c = afterDel; c != null && c.getOpcode() < 0; c = c.getNext()) {
                if (c instanceof LabelNode ln) {
                    lPostExt = ln;
                    break;
                }
            }
            if (lPostExt == null) {
                lPostExt = new LabelNode();
                wr.instructions.insertBefore(afterDel, lPostExt);
            }
            // Remove nodes from writeHdr.getNext() through delPop inclusive
            for (AbstractInsnNode cur = writeHdr.getNext(); ; ) {
                AbstractInsnNode nxt = cur.getNext();
                wr.instructions.remove(cur);
                if (cur == delPop) break;
                cur = nxt;
            }
            InsnList postHeader = new InsnList();
            postHeader.add(new VarInsnNode(Opcodes.ILOAD, 8));
            postHeader.add(new JumpInsnNode(Opcodes.IFNE, lPostExt));
            postHeader.add(new VarInsnNode(Opcodes.ALOAD, 0));
            postHeader.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "externalFileDir", "L" + NIO_PATH + ";"));
            postHeader.add(new VarInsnNode(Opcodes.ALOAD, 11));
            postHeader.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$deleteExternalIfDirExists",
                "(L" + NIO_PATH + ";L" + NIO_PATH + ";)V", false));
            wr.instructions.insert(writeHdr, postHeader);
            wr.localVariables = null;
        }

        // 12d. createExternalSubLevelInputStream(int): fallback to legacy r.<x>.<z>.r/<idx>.slvlo
        {
            MethodNode ce = requireMethod(cn, "createExternalSubLevelInputStream", "(I)Ljava/io/InputStream;");
            convertFramesToFull(cn, ce);
            TypeInsnNode newIo = null;
            for (AbstractInsnNode n = ce.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/io/IOException".equals(ti.desc)) {
                    newIo = ti;
                    break;
                }
            }
            if (newIo == null) {
                throw new IllegalStateException("Missing new IOException in createExternalSubLevelInputStream");
            }
            LabelNode lNotFound = new LabelNode();
            InsnList fb = new InsnList();
            fb.add(new VarInsnNode(Opcodes.ALOAD, 0));
            fb.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "externalFileDir", "L" + NIO_PATH + ";"));
            fb.add(new VarInsnNode(Opcodes.ALOAD, 2));
            fb.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$resolveLegacyExternalFile",
                "(L" + NIO_PATH + ";L" + NIO_PATH + ";)L" + NIO_PATH + ";", false));
            fb.add(new VarInsnNode(Opcodes.ASTORE, 3));
            fb.add(new VarInsnNode(Opcodes.ALOAD, 3));
            fb.add(new JumpInsnNode(Opcodes.IFNULL, lNotFound));
            fb.add(new VarInsnNode(Opcodes.ALOAD, 3));
            fb.add(new InsnNode(Opcodes.ICONST_0));
            fb.add(new TypeInsnNode(Opcodes.ANEWARRAY, LINK_OPT));
            fb.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "isRegularFile",
                "(L" + NIO_PATH + ";[L" + LINK_OPT + ";)Z", false));
            fb.add(new JumpInsnNode(Opcodes.IFEQ, lNotFound));
            fb.add(new VarInsnNode(Opcodes.ALOAD, 3));
            fb.add(new InsnNode(Opcodes.ICONST_0));
            fb.add(new TypeInsnNode(Opcodes.ANEWARRAY, OPEN_OPT));
            fb.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NIO_FILES, "newInputStream",
                "(L" + NIO_PATH + ";[L" + OPEN_OPT + ";)Ljava/io/InputStream;", false));
            fb.add(new InsnNode(Opcodes.ARETURN));
            fb.add(lNotFound);
            fb.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { cn.name, Opcodes.INTEGER, NIO_PATH, NIO_PATH }, 0, new Object[0]));
            ce.instructions.insertBefore(newIo, fb);
            ce.localVariables = null;
        }

        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 13. VeilForgeClientEvents: free VeilLevelPerspectiveRenderer on LoggingOut
    // =========================================================================
    static boolean patchVeilEvents(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = requireMethod(cn, "clientDisconnected",
            "(Lnet/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingOut;)V");
        InsnNode ret = requireSingleReturn(m, Opcodes.RETURN);
        m.instructions.insertBefore(ret,
            new MethodInsnNode(Opcodes.INVOKESTATIC, VEIL_PERSP, "free", "()V", false));
        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 14 & 15. QuasarParticles & FlareManager: add oalgo$clearRegistryAccess()
    // =========================================================================
    static boolean patchRegistryHolder(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        requireField(cn, "registryAccess");
        MethodNode clr = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$clearRegistryAccess", "()V", null, null);
        clr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, REG_ACCESS, "EMPTY", "L" + REG_ACCESS_FROZEN + ";"));
        clr.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "registryAccess", "L" + REG_ACCESS + ";"));
        clr.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clr);
        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 16. VeilClient: clear QuasarParticles & FlareManager registries on shutdown
    // =========================================================================
    static boolean patchVeilClient(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = requireMethod(cn, "lambda$init$0", "()V");
        InsnNode ret = requireSingleReturn(m, Opcodes.RETURN);
        InsnList clr = new InsnList();
        clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEIL_QUASAR, "oalgo$clearRegistryAccess", "()V", false));
        clr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEIL_FLARE_MGR, "oalgo$clearRegistryAccess", "()V", false));
        m.instructions.insertBefore(ret, clr);
        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 17. FlareEffectManager: null-safe getTemplate & getModule (no .orElseThrow())
    // =========================================================================
    static void rewriteFlareLookup(MethodNode m, String keyField, String retInternal) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lNull = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEIL_FLARE_MGR, "registryAccess", "()L" + REG_ACCESS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VEIL_FLARE_MGR, keyField, "L" + RESOURCE_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG_ACCESS, "lookup",
            "(L" + RESOURCE_KEY + ";)Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, REGISTRY));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "getValue",
            "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, retInternal));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { IDENTIFIER }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static boolean patchVeilFlareFx(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        rewriteFlareLookup(
            requireMethod(cn, "getTemplate", "(L" + IDENTIFIER + ";)L" + FLARE_TEMPLATE + ";"),
            "EFFECT_TEMPLATES", FLARE_TEMPLATE);
        rewriteFlareLookup(
            requireMethod(cn, "getModule", "(L" + IDENTIFIER + ";)L" + FLARE_MODULE + ";"),
            "EFFECT_MODULES", FLARE_MODULE);
        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 18. ThreadTaskScheduler: setDaemon(true) on worker threads before start()
    // =========================================================================
    static boolean patchVeilScheduler(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode ctor = requireMethod(cn, "<init>", "(Ljava/lang/String;ILjava/util/function/Supplier;)V");
        int patched = 0;
        for (AbstractInsnNode n : ctor.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && "java/lang/Thread".equals(mi.owner)
                    && "start".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                AbstractInsnNode loadT = prevReal(mi.getPrevious());
                if (loadT instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD) {
                    InsnList daemon = new InsnList();
                    daemon.add(new VarInsnNode(Opcodes.ALOAD, vt.var));
                    daemon.add(new InsnNode(Opcodes.ICONST_1));
                    daemon.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
                    ctor.instructions.insertBefore(loadT, daemon);
                    patched++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 Thread.start() in ThreadTaskScheduler.<init>, got " + patched);
        }
        addMarker(cn, false);
        return true;
    }

    // =========================================================================
    // 19. VeilResourceManagerImpl$PackResourceListener: daemon watchThread + bounded join(2000L)
    // =========================================================================
    static boolean patchVeilWatcher(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        MethodNode ctor = requireMethod(cn, "<init>",
            "(Lfoundry/veil/api/resource/VeilResourceManager;L" + NIO_PATH + ";)V");
        int starts = 0;
        for (AbstractInsnNode n : ctor.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && "java/lang/Thread".equals(mi.owner)
                    && "start".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                AbstractInsnNode getT = prevReal(mi.getPrevious());
                AbstractInsnNode loadThis = getT != null ? prevReal(getT.getPrevious()) : null;
                if (getT instanceof FieldInsnNode fi && "watchThread".equals(fi.name)
                        && loadThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0) {
                    InsnList daemon = new InsnList();
                    daemon.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    daemon.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "watchThread", "Ljava/lang/Thread;"));
                    daemon.add(new InsnNode(Opcodes.ICONST_1));
                    daemon.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
                    ctor.instructions.insertBefore(loadThis, daemon);
                    starts++;
                }
            }
        }
        if (starts != 1) {
            throw new IllegalStateException("Expected 1 watchThread.start() in PackResourceListener.<init>, got " + starts);
        }

        MethodNode cls = requireMethod(cn, "close", "()V");
        int joins = 0;
        for (AbstractInsnNode n : cls.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && "java/lang/Thread".equals(mi.owner)
                    && "join".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                AbstractInsnNode getT = prevReal(mi.getPrevious());
                AbstractInsnNode loadThis = getT != null ? prevReal(getT.getPrevious()) : null;
                if (getT instanceof FieldInsnNode fi && "watchThread".equals(fi.name)
                        && loadThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0) {
                    InsnList intr = new InsnList();
                    intr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    intr.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "watchThread", "Ljava/lang/Thread;"));
                    intr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
                    cls.instructions.insertBefore(loadThis, intr);
                    cls.instructions.insertBefore(mi, new LdcInsnNode(2000L));
                    mi.desc = "(J)V";
                    joins++;
                }
            }
        }
        if (joins != 1) {
            throw new IllegalStateException("Expected 1 watchThread.join() in PackResourceListener.close, got " + joins);
        }

        addMarker(cn, false);
        return true;
    }

    static boolean applyOne(String mode, ClassNode cn) {
        return switch (mode) {
            case "big_outlines" -> patchBigOutlines(cn);
            case "neoforge_client" -> patchNeoForgeClient(cn);
            case "mc_mixin" -> patchMinecraftMixin(cn);
            case "net_loop" -> patchNetLoop(cn);
            case "udp_decoder" -> patchUdpDecoder(cn);
            case "udp_auth_pkt" -> patchUdpAuthPkt(cn);
            case "udp_auth_state" -> patchUdpAuthState(cn);
            case "udp_server" -> patchUdpServer(cn);
            case "udp_srv_handler" -> patchUdpSrvHandler(cn);
            case "conn_mixin" -> patchConnMixin(cn);
            case "tracking_sys" -> patchTrackingSys(cn);
            case "storage_file" -> patchStorageFile(cn);
            case "veil_events" -> patchVeilEvents(cn);
            case "veil_quasar" -> patchRegistryHolder(cn);
            case "veil_flare_mgr" -> patchRegistryHolder(cn);
            case "veil_client" -> patchVeilClient(cn);
            case "veil_flare_fx" -> patchVeilFlareFx(cn);
            case "veil_scheduler" -> patchVeilScheduler(cn);
            case "veil_watcher" -> patchVeilWatcher(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> seenF = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!seenF.add(k)) {
                throw new IllegalStateException("Duplicate field " + cn.name + "." + k);
            }
        }
        Set<String> seenM = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!seenM.add(k)) {
                throw new IllegalStateException("Duplicate method " + cn.name + "." + k);
            }
        }
    }

    static void verifyAndWrite(ClassReader origCr, ClassNode cn, Path outPath) throws Exception {
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + cn.name + " major=" + major);
        }
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(vcn, 0);
        checkUniqueMembers(vcn);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, bytes);
    }

    public static void main(String[] args) throws Exception {
        String action = args[0];
        Path specFile = Path.of(args[1]);
        List<String> lines = Files.readAllLines(specFile);
        int pending = 0;
        int patched = 0;
        for (String line : lines) {
            if (line.isBlank()) continue;
            String[] p = line.split("\t");
            String mode = p[0];
            Path inPath = Path.of(p[1]);
            Path outPath = p.length > 2 ? Path.of(p[2]) : null;
            byte[] rawBytes = Files.readAllBytes(inPath);
            ClassReader origCr = new ClassReader(rawBytes);
            ClassNode cn = new ClassNode();
            origCr.accept(cn, 0);
            if ("check".equals(action)) {
                if (!hasField(cn, MARKER)) {
                    System.out.println("PENDING " + mode + " " + cn.name);
                    pending++;
                }
            } else if ("apply".equals(action)) {
                if (applyOne(mode, cn)) {
                    verifyAndWrite(origCr, cn, outPath);
                    System.out.println("PATCHED " + mode + " " + cn.name);
                    patched++;
                }
            } else {
                throw new IllegalArgumentException("Unknown action: " + action);
            }
        }
        if ("check".equals(action)) {
            if (pending > 0) {
                System.out.println("CHECK_PENDING=" + pending);
                System.exit(1);
            }
            System.out.println("CHECK_OK");
        } else {
            System.out.println("PATCHED_COUNT=" + patched);
        }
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


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> int:
    """Atomically rewrite jar stripping signatures and preserving ZIP_STORED on dirs & JiJ JARs."""
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if is_signature_entry(fn):
                        stripped += 1
                        continue
                    if fn in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                    seen.add(fn)
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    fn_low = fn.lower()
                    is_jij = fn_low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and fn_low.endswith(".jar")
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.extra = b""
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        out_info.extra = b""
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
    src = work_dir / "PatchSableNetMem264.java"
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
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec_lines: list[str] = []
    veil_tmp = work_dir / "veil_inner.jar"
    veil_out_map: dict[str, bytes] = {}
    outer_out_map: dict[str, bytes] = {}
    extracted: list[tuple[str, str, str, Path, Path]] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        for jij_entry in (VEIL_JIJ_ENTRY, RAPIER_JIJ_ENTRY):
            ji = zf.getinfo(jij_entry)
            if ji.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Expected ZIP_STORED for {jij_entry}, got {ji.compress_type}")
        veil_tmp.write_bytes(zf.read(VEIL_JIJ_ENTRY))

        with zipfile.ZipFile(veil_tmp, "r") as vzf:
            for mode, jij, cls_entry in TARGETS:
                src_zip = vzf if jij else zf
                data = src_zip.read(cls_entry)
                safe = cls_entry.replace("/", "_").replace("$", "_D_")
                in_p = in_dir / safe
                out_p = out_dir / safe
                in_p.write_bytes(data)
                spec_lines.append(f"{mode}\t{in_p}\t{out_p}")
                extracted.append((mode, jij, cls_entry, in_p, out_p))

    spec_file = work_dir / "spec.tsv"
    spec_file.write_text("\n".join(spec_lines) + "\n", encoding="utf-8")

    action = "apply" if apply_mode else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchSableNetMem264", action, str(spec_file)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        print(res.stdout, end="")
    if res.stderr:
        print(res.stderr, end="", file=sys.stderr)

    if not apply_mode:
        return res.returncode

    if res.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={res.returncode})")

    for _mode, jij, cls_entry, _in_p, out_p in extracted:
        if out_p.exists():
            data = out_p.read_bytes()
            if jij:
                veil_out_map[cls_entry] = data
            else:
                outer_out_map[cls_entry] = data

    if not veil_out_map and not outer_out_map:
        print(f"ALREADY_UP_TO_DATE {jar_path.name}")
        return 0

    if veil_out_map:
        rewrite_jar_clean(veil_tmp, veil_out_map)
        outer_out_map[VEIL_JIJ_ENTRY] = veil_tmp.read_bytes()

    before = sha256_file(jar_path)
    stripped = rewrite_jar_clean(jar_path, outer_out_map)
    with zipfile.ZipFile(jar_path, "r") as zchk:
        for jij_entry in (VEIL_JIJ_ENTRY, RAPIER_JIJ_ENTRY):
            ji = zchk.getinfo(jij_entry)
            if ji.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Lost ZIP_STORED on {jij_entry}!")
    after = sha256_file(jar_path)
    print(
        f"REWRITTEN {jar_path.name} sha256 {before[:16]} -> {after[:16]} "
        f"(outer={len(outer_out_map) - (1 if veil_out_map else 0)}, veil={len(veil_out_map)}, stripped_sigs={stripped})"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    grp.add_argument("--apply", action="store_true", help="Apply patches atomically (idempotent)")
    ap.add_argument("--mods", type=Path, help="Mods directory containing sable-neoforge-26.4-2.0.7.jar")
    ap.add_argument("--jar", type=Path, help="Direct path to sable-neoforge-26.4-2.0.7.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("targets", nargs="*", type=Path, help="Optional jar file(s) or mods dir(s)")
    args = ap.parse_args()

    target_list = list(args.targets)
    if args.jar is not None:
        target_list.insert(0, args.jar)
    if args.mods is not None:
        target_list.insert(0, args.mods)
    if not target_list:
        ap.error("Specify --mods <dir>, --jar <file>, or at least one target jar/directory.")

    try:
        jars = resolve_jars(target_list)
        with tempfile.TemporaryDirectory(prefix="patch_sable_net_mem_") as td:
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
