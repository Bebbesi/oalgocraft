#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimizer & bugfix patcher for
sable-neoforge-26.4-2.0.7.jar (incl. nested JiJ sable_rapier).

Fixes & optimizations (20 classes total, 1 nested JiJ JAR kept ZIP_STORED):

1. Nested JiJ `META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar`:
   - `dev/ryanhcode/sable/physics/impl/rapier/RapierPhysicsPipeline`:
     * Lazy native `Rapier3D.initialize(...)` via `oalgo$gravity`, `oalgo$drag`,
       and `oalgo$ensureScene()` (eliminates ~45+ eager Rust Rapier3D physics
       worlds created for idle/empty dimensions at server start).
     * Initializes lazily on first `getSceneHandle()`, `add(ServerSubLevel, Pose3dc)`,
       `add(KinematicContraption)`, `addRope(...)`, `addBox(...)`, or
       `handleChunkSectionAddition(...)` (preserving original `init(...)` body
       and `UnsatisfiedLinkError` CrashReport untouched as `oalgo$initSceneImpl`).
     * Early-returns when `this.scene == null` in `dispose()`, `prePhysicsTicks()`,
       `physicsTick(double)`, `postPhysicsTicks()`, `remove(ServerSubLevel)`,
       `remove(KinematicContraption)`, `handleChunkSectionRemoval(int,int,int)`,
       `handleBlockChange(...)`, `onStatsChanged(ServerSubLevel)`,
       `processCollisionEffects()`, and `updateContraptionPose(...)`.
     * Caches latest `PhysicsConfigData` in `oalgo$pendingConfig` inside
       `updateConfigFrom(...)` when `this.scene == null` (prevents Rust panic
       `rapier/src/lib.rs:277:10: No physics state!` before first `Rapier3D.initialize`)
       and replays it inside `oalgo$ensureScene()` right after `oalgo$initSceneImpl(...)`.
     * Caches `Direction.values()` in `handleBlockChange(...)` via lazy
       `oalgo$directions()` helper (zero per-change array clone).

2. Sable sub-level networking & UDP pipeline:
   - `dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem`:
     * `sendMovementUpdates(SubLevelContainer)`: lowers snapshot batch cap from
       `bipush 16` (1,570 B IPv4 / 1,590 B IPv6 — fragments over 1,500 B Ethernet
       and 1,280 B VPN MTUs) to `bipush 12` (1,186 B IPv4 / 1,206 B IPv6).
   - `dev/ryanhcode/sable/mixin/udp/ConnectionMixin`:
     * `sable$connect(...)`: skips opening a UDP DatagramChannel when
       `SableConfig.DISABLE_UDP_PIPELINE` is true (if loaded),
       `SableClientConfig.ATTEMPT_UDP_NETWORKING` is false (if loaded), or on
       `"Server Pinger"` threads (stops server-list pings spawning UDP sockets).
     * `sable$onDisconnect(...)`: removes blocking `ChannelFuture.awaitUninterruptibly()`
       (keeps async completion listener).
     * Demotes UDP lifecycle `INFO` log calls (`Starting ... UDP channel future`,
       `Closed UDP channel!`) to `DEBUG`.
   - `dev/ryanhcode/sable/mixin/udp/ConnectionMixin$1`:
     * `initChannel(Channel)`: removes invalid TCP-only `ChannelOption.SO_KEEPALIVE`
       `setOption(...)` call on `DatagramChannel`.
   - `dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerClient`:
     * Demotes `Client UDP channel active` / `Client UDP channel inactive` from
       `INFO` to `DEBUG`.
   - `dev/ryanhcode/sable/network/packets/tcp/ClientboundSableUDPActivationPacket`:
     * `handle(PacketContext)`: null-guards `Minecraft.getInstance().getConnection()`,
       `sable$getUDPChannel()` (`!= null && isOpen()`), and `remoteAddress instanceof
       InetSocketAddress` before delegating to `oalgo$handleImpl`.
   - `dev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket`:
     * `handleClient(Level)`: same null/open/type guards before delegating to
       `oalgo$handleClientImpl`.
   - `dev/ryanhcode/sable/network/udp/SableUDPPacketEncoder`:
     * `encode(...)`: tracks allocated `ioBuffer()` outside `try` and releases it
       (`if (buf != null && buf.refCnt() > 0) buf.release()`) on encode exception
       before throwing `EncoderException` (eliminates direct Netty buffer leak).
   - `dev/ryanhcode/sable/network/udp/SableUDPServer`:
     * `sendUDPPacketLocal(SableUDPPacket)`: fast-paths immutable
       `ClientboundSableSnapshotInfoDualPacket` directly onto
       `SableClient.NETWORK_EVENT_LOOP` (skips `Unpooled.buffer()` serialize +
       deserialize round-trip on singleplayer / integrated-server host).

3. Zero-alloc plot chunk lookups (`ChunkPos.unpack` / `new ChunkPos(x, z)`):
   - `dev/ryanhcode/sable/sublevel/plot/LevelPlot`:
     * Adds `public LevelChunk oalgo$getChunk(int worldX, int worldZ)`.
   - `dev/ryanhcode/sable/api/sublevel/SubLevelContainer`:
     * Adds `public LevelChunk oalgo$getChunk(int x, int z)` (checks
       `allSubLevels.isEmpty()`, `inBounds(x, z)`, `getPlot(x, z)`).
     * Adds `public boolean oalgo$isEmptySelf()` (avoids `getContainer(Level)`
       `instanceof` + interface dispatch on cached containers).
   - `dev/ryanhcode/sable/util/SubLevelInclusiveLevelEntityGetter`:
     * Wave-2 Spark fix: caches non-null `SubLevelContainer` lazily in
       `oalgo$container` and checks `oalgo$isEmptySelf()` inside both `get(AABB, Consumer)`
       and `get(EntityTypeTest, AABB, AbortableIterationConsumer)` (cuts repeated
       `instanceof SubLevelContainerHolder` + interface calls on every `Level.getEntities`).
       Note: live Spark profile `sHkhBqqsyk` showed `SubLevelInclusiveLevelEntityGetter.get`
       already hits `oalgo$isEmpty` (`0.0 ms` self; `968 ms` / `0.73%` is inside
       `delegate.get`, dominated `532 ms` by `farm_and_charm` entity extract).
     * Defers `new Matrix4d()` allocation in `oalgo$getConsumerImpl` until a non-containing
       intersecting sub-level is actually visited (keeps `new BoundingBox3d(bb)` safe
       against lazy `queryIntersecting` iterables).
   - `dev/ryanhcode/sable/mixin/plot/ServerChunkCacheMixin`:
     * Rewrites `getChunkNow`, `getChunkFutureMainThread`, `hasChunk`,
       `getChunkForLighting`, `isPositionTicking`, and `getFullChunk` to call
       `oalgo$getChunk(x, z)` instead of `new ChunkPos(x, z)` / `ChunkPos.unpack(long)`.

4. Outline & ServerEntity `oalgo$isEmpty` guards & alloc/dead-code fixes:
   - `dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/LineOutlineMixin`:
     * `bufferCuboidLine`: skips both `getContainingClient(Vector3dc)` lookups when
       `SubLevelContainer.oalgo$isEmpty(Minecraft.getInstance().level)`.
   - `dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/AABBOutlineMixin`:
     * `sable$moveBB(AABB)`: returns input `AABB` unchanged when
       `!this.sable$renderWithTransform || SubLevelContainer.oalgo$isEmpty(mc.level)`.
   - `dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/BlockClusterOutlineMixin`:
     * `sable$projectFromSublevel`: skips scanning `sable$collection` when
       `SubLevelContainer.oalgo$isEmpty(mc.level)` (still pushes pose).
     * `sable$modifyCamera`: early-returns input `Vec3` when
       `this.sable$center == Vec3.ZERO || SubLevelContainer.oalgo$isEmpty(mc.level)`
       (fixes dead `this.sable$center == null` guard).
   - `dev/ryanhcode/sable/neoforge/mixin/compatibility/create/big_outlines_interaction/BigOutlinesMixin`:
     * `sable$clipUsingLocalSubLevel`: caches `renderPose(partialTicks)` in a local
       instead of calling it twice.
   - `dev/ryanhcode/sable/neoforge/mixin/compatibility/create/tracks/TrackBlockOutlineMixin`:
     * `sable$getLocalTarget`: caches `renderPose(partialTicks)` in a local instead
       of calling it twice.
   - `dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/ServerEntityMixin`:
     * `sable$pre`: early-returns when `SubLevelContainer.oalgo$isEmpty(this.level)`
       and replaces redundant `new Vec3(pos.x, pos.y, pos.z)` copy with `pos`.
   - `dev/ryanhcode/sable/mixin/entity/entity_rotations_and_riding/ServerEntityMixin`:
     * `sable$beforeSendChanges`: early-returns when
       `SubLevelContainer.oalgo$isEmpty(this.entity.level())`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(COMPUTE_MAXS)` (no
`COMPUTE_FRAMES`), explicit `F_NEW` stack-map frames, `CheckClassAdapter` +
`BasicVerifier`, and atomic JAR replacement preserving `ZIP_STORED` on nested JiJ.

Usage:
  py -3.14 -B port/tools/patch_opt_sable_26_4.py --check [--mods <dir> | <jar_or_dir>...] [--asm-dir <path>]
  py -3.14 -B port/tools/patch_opt_sable_26_4.py --apply [--mods <dir> | <jar_or_dir>...] [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

SABLE_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
RAPIER_JIJ_ENTRY = "META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar"

# (mode, jij_entry_or_empty, class_entry)
TARGETS: list[tuple[str, str, str]] = [
    ("rapier_pipeline", RAPIER_JIJ_ENTRY, "dev/ryanhcode/sable/physics/impl/rapier/RapierPhysicsPipeline.class"),
    ("tracking_mtu", "", "dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem.class"),
    ("conn_mixin", "", "dev/ryanhcode/sable/mixin/udp/ConnectionMixin.class"),
    ("conn_init1", "", "dev/ryanhcode/sable/mixin/udp/ConnectionMixin$1.class"),
    ("udp_client_handler", "", "dev/ryanhcode/sable/network/udp/handler/SableUDPChannelHandlerClient.class"),
    ("udp_activation", "", "dev/ryanhcode/sable/network/packets/tcp/ClientboundSableUDPActivationPacket.class"),
    ("udp_keepalive", "", "dev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket.class"),
    ("udp_encoder", "", "dev/ryanhcode/sable/network/udp/SableUDPPacketEncoder.class"),
    ("udp_server", "", "dev/ryanhcode/sable/network/udp/SableUDPServer.class"),
    ("level_plot", "", "dev/ryanhcode/sable/sublevel/plot/LevelPlot.class"),
    ("sublevel_container", "", "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class"),
    ("entity_getter", "", "dev/ryanhcode/sable/util/SubLevelInclusiveLevelEntityGetter.class"),
    ("plot_scc", "", "dev/ryanhcode/sable/mixin/plot/ServerChunkCacheMixin.class"),
    ("line_outline", "", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/LineOutlineMixin.class"),
    ("aabb_outline", "", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/AABBOutlineMixin.class"),
    ("cluster_outline", "", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/render_fixes/BlockClusterOutlineMixin.class"),
    ("big_outlines", "", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/big_outlines_interaction/BigOutlinesMixin.class"),
    ("track_outline", "", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/tracks/TrackBlockOutlineMixin.class"),
    ("server_ent_stick", "", "dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/ServerEntityMixin.class"),
    ("server_ent_ride", "", "dev/ryanhcode/sable/mixin/entity/entity_rotations_and_riding/ServerEntityMixin.class"),
]

JAVA_PATCHER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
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

public final class PatchOptSable264 {
    static final String MARKER = "oalgo$optSable264";
    static final String CONTAINER = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String LEVEL_PLOT = "dev/ryanhcode/sable/sublevel/plot/LevelPlot";
    static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String PLOT_HOLDER = "dev/ryanhcode/sable/sublevel/plot/PlotChunkHolder";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String CLIENT_LISTENER = "net/minecraft/client/multiplayer/ClientPacketListener";
    static final String CONNECTION = "net/minecraft/network/Connection";
    static final String CONN_EXT = "dev/ryanhcode/sable/mixinterface/udp/ConnectionExtension";
    static final String CHANNEL = "io/netty/channel/Channel";
    static final String CHANNEL_FUTURE = "io/netty/channel/ChannelFuture";
    static final String CHANNEL_CONFIG = "io/netty/channel/ChannelConfig";
    static final String CHANNEL_OPTION = "io/netty/channel/ChannelOption";
    static final String INET_ADDR = "java/net/InetSocketAddress";
    static final String SABLE_CONFIG = "dev/ryanhcode/sable/SableConfig";
    static final String SABLE_CLIENT_CONFIG = "dev/ryanhcode/sable/SableClientConfig";
    static final String MOD_CONFIG_SPEC = "net/neoforged/neoforge/common/ModConfigSpec";
    static final String BOOL_VALUE = MOD_CONFIG_SPEC + "$BooleanValue";
    static final String LOGGER = "org/slf4j/Logger";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String POSE3DC = "dev/ryanhcode/sable/companion/math/Pose3dc";
    static final String CLIENT_SUBLEVEL = "dev/ryanhcode/sable/sublevel/ClientSubLevel";
    static final String SNAPSHOT_INFO = "dev/ryanhcode/sable/network/packets/ClientboundSableSnapshotInfoDualPacket";
    static final String SABLE_CLIENT = "dev/ryanhcode/sable/SableClient";
    static final String NET_LOOP = "dev/ryanhcode/sable/network/client/SableClientNetworkEventLoop";
    static final String RAPIER_PIPE = "dev/ryanhcode/sable/physics/impl/rapier/RapierPhysicsPipeline";
    static final String RAPIER_SCENE = "dev/ryanhcode/sable/physics/impl/rapier/RapierPhysicsScene";
    static final String PHYS_CFG = "dev/ryanhcode/sable/physics/config/PhysicsConfigData";
    static final String VECTOR3D = "org/joml/Vector3d";
    static final String VECTOR3DC = "org/joml/Vector3dc";

    static final int IMPL_INST = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
    static final int IMPL_STATIC = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return false;
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return true;
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                MARKER, "Z", null, Boolean.TRUE));
        }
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
        if (!isStatic) out[idx++] = cn.name;
        for (Type t : args) out[idx++] = asmTypeToFrame(t);
        return out;
    }

    static void emitLoadArgs(InsnList il, MethodNode m) {
        boolean isStatic = (m.access & Opcodes.ACC_STATIC) != 0;
        int slot = 0;
        if (!isStatic) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            slot = 1;
        }
        for (Type t : Type.getArgumentTypes(m.desc)) {
            il.add(new VarInsnNode(t.getOpcode(Opcodes.ILOAD), slot));
            slot += t.getSize();
        }
    }

    static void emitCallImpl(InsnList il, String owner, MethodNode impl, boolean isStatic) {
        il.add(new MethodInsnNode(
            isStatic ? Opcodes.INVOKESTATIC : Opcodes.INVOKESPECIAL,
            owner, impl.name, impl.desc, false));
    }

    static MethodNode renameToImpl(ClassNode cn, String name, String desc, String implName) {
        MethodNode orig = requireMethod(cn, name, desc);
        boolean isStatic = (orig.access & Opcodes.ACC_STATIC) != 0;
        int wrapperAccess = orig.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC);
        orig.access = isStatic ? IMPL_STATIC : IMPL_INST;
        orig.name = implName;
        MethodNode wrapper = new MethodNode(wrapperAccess, name, desc, orig.signature,
            orig.exceptions == null ? null : orig.exceptions.toArray(new String[0]));
        cn.methods.add(cn.methods.indexOf(orig), wrapper);
        return wrapper;
    }

    static MethodNode wrapSkipWhenNullField(ClassNode cn, String name, String desc, String implName, String field, String fieldDesc) {
        MethodNode w = renameToImpl(cn, name, desc, implName);
        Type ret = Type.getReturnType(desc);
        if (ret.getSort() != Type.VOID) {
            throw new IllegalStateException("Expected void return on " + cn.name + "." + name + desc);
        }
        InsnList il = w.instructions;
        LabelNode go = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, field, fieldDesc));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, go));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(go);
        il.add(new FrameNode(Opcodes.F_NEW, entryLocals(cn, w).length, entryLocals(cn, w), 0, new Object[0]));
        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return w;
    }

    static MethodNode wrapEnsureSceneBefore(ClassNode cn, String name, String desc, String implName) {
        MethodNode w = renameToImpl(cn, name, desc, implName);
        Type ret = Type.getReturnType(desc);
        InsnList il = w.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$ensureScene", "()J", false));
        il.add(new InsnNode(Opcodes.POP2));
        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, desc, false));
        il.add(new InsnNode(ret.getOpcode(Opcodes.IRETURN)));
        return w;
    }

    static void demoteInfoToDebug(MethodNode m, String needle) {
        boolean changed = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof String s && s.contains(needle)) {
                AbstractInsnNode cur = n.getNext();
                for (int steps = 0; cur != null && steps < 12; steps++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi && LOGGER.equals(mi.owner) && "info".equals(mi.name)) {
                        mi.name = "debug";
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (!changed) {
            throw new IllegalStateException("Expected INFO log containing '" + needle + "' in " + m.name + m.desc);
        }
    }

    static int verifyAndGetBytesLen(ClassNode cn, Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(check.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + check.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        if (out != null) {
            Files.createDirectories(out.getParent());
            Files.write(out, bytes);
        }
        return bytes.length;
    }

    // ------------------------------------------------------------------
    // 1. RapierPhysicsPipeline: lazy scene init + pendingConfig + Direction cache
    // ------------------------------------------------------------------
    static boolean patchRapierPendingConfig(ClassNode cn) {
        if (hasField(cn, "oalgo$pendingConfig")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$pendingConfig", "L" + PHYS_CFG + ";", null, null));

        // Wrap updateConfigFrom(PhysicsConfigData)V -> save pendingConfig, skip native calls while scene == null
        String cfgDesc = "(L" + PHYS_CFG + ";)V";
        MethodNode uw = renameToImpl(cn, "updateConfigFrom", cfgDesc, "oalgo$updateConfigFromImpl");
        {
            InsnList il = uw.instructions;
            LabelNode hasScene = new LabelNode();
            Object[] locals = entryLocals(cn, uw);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$pendingConfig", "L" + PHYS_CFG + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scene", "L" + RAPIER_SCENE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasScene));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(hasScene);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$updateConfigFromImpl", cfgDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Rebuild oalgo$ensureScene() to replay oalgo$pendingConfig right after oalgo$initSceneImpl
        MethodNode ensure = requireMethod(cn, "oalgo$ensureScene", "()J");
        ensure.instructions.clear();
        ensure.tryCatchBlocks.clear();
        ensure.localVariables = null;
        {
            InsnList il = ensure.instructions;
            LabelNode hasScene = new LabelNode();
            LabelNode hasGrav = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scene", "L" + RAPIER_SCENE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasScene));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$gravity", "L" + VECTOR3D + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasGrav));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Physics scene is not initialized"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(hasGrav);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$gravity", "L" + VECTOR3D + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$drag", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$initSceneImpl", "(L" + VECTOR3DC + ";D)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$pendingConfig", "L" + PHYS_CFG + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, hasScene));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$pendingConfig", "L" + PHYS_CFG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$updateConfigFromImpl", cfgDesc, false));
            il.add(hasScene);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scene", "L" + RAPIER_SCENE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RAPIER_SCENE, "handle", "()J", false));
            il.add(new InsnNode(Opcodes.LRETURN));
        }
        return true;
    }

    static boolean patchRapierPipeline(ClassNode cn) {
        if (hasField(cn, MARKER)) {
            return patchRapierPendingConfig(cn);
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$gravity", "L" + VECTOR3D + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$drag", "D", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$dirs", "[L" + DIRECTION + ";", null, null));

        // Lazy Direction[] helper (zero <clinit> side effects)
        MethodNode dirsFn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$directions", "()[L" + DIRECTION + ";", null, null);
        {
            InsnList il = dirsFn.instructions;
            LabelNode ok = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$dirs", "[L" + DIRECTION + ";"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIRECTION, "values", "()[L" + DIRECTION + ";", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$dirs", "[L" + DIRECTION + ";"));
            il.add(ok);
            il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 1, new Object[] { "[L" + DIRECTION + ";" }));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(dirsFn);
        }

        // Rename init(Vector3dc, D)V -> oalgo$initSceneImpl(Vector3dc, D)V (preserves CrashReport untouched)
        MethodNode initW = renameToImpl(cn, "init", "(L" + VECTOR3DC + ";D)V", "oalgo$initSceneImpl");
        {
            InsnList il = initW.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, VECTOR3D));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VECTOR3D, "<init>", "(L" + VECTOR3DC + ";)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$gravity", "L" + VECTOR3D + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.DLOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$drag", "D"));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Add private long oalgo$ensureScene()
        MethodNode ensure = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$ensureScene", "()J", null, null);
        {
            InsnList il = ensure.instructions;
            LabelNode hasScene = new LabelNode();
            LabelNode hasGrav = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scene", "L" + RAPIER_SCENE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasScene));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$gravity", "L" + VECTOR3D + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasGrav));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Physics scene is not initialized"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(hasGrav);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$gravity", "L" + VECTOR3D + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$drag", "D"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$initSceneImpl", "(L" + VECTOR3DC + ";D)V", false));
            il.add(hasScene);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scene", "L" + RAPIER_SCENE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RAPIER_SCENE, "handle", "()J", false));
            il.add(new InsnNode(Opcodes.LRETURN));
            cn.methods.add(ensure);
        }

        // getSceneHandle() -> delegate to oalgo$ensureScene()
        MethodNode gsh = requireMethod(cn, "getSceneHandle", "()J");
        gsh.instructions.clear();
        gsh.tryCatchBlocks.clear();
        gsh.localVariables = null;
        gsh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gsh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$ensureScene", "()J", false));
        gsh.instructions.add(new InsnNode(Opcodes.LRETURN));

        // Eager-trigger entry points (only called when a dimension actually gains physics state)
        wrapEnsureSceneBefore(cn, "add",
            "(Ldev/ryanhcode/sable/sublevel/ServerSubLevel;Ldev/ryanhcode/sable/companion/math/Pose3dc;)V",
            "oalgo$addSubLevelImpl");
        wrapEnsureSceneBefore(cn, "add",
            "(Ldev/ryanhcode/sable/api/sublevel/KinematicContraption;)V",
            "oalgo$addContraptionImpl");
        wrapEnsureSceneBefore(cn, "addRope",
            "(Ldev/ryanhcode/sable/api/physics/object/rope/RopePhysicsObject;)Ldev/ryanhcode/sable/api/physics/object/rope/RopeHandle;",
            "oalgo$addRopeImpl");
        wrapEnsureSceneBefore(cn, "addBox",
            "(Ldev/ryanhcode/sable/api/physics/object/box/BoxPhysicsObject;)Ldev/ryanhcode/sable/api/physics/object/box/BoxHandle;",
            "oalgo$addBoxImpl");
        wrapEnsureSceneBefore(cn, "handleChunkSectionAddition",
            "(Lnet/minecraft/world/level/chunk/LevelChunkSection;IIIZ)V",
            "oalgo$handleChunkSectionAdditionImpl");

        // Cache Direction.values() in handleBlockChange before wrapping
        MethodNode hbc = requireMethod(cn, "handleBlockChange",
            "(Lnet/minecraft/core/SectionPos;Lnet/minecraft/world/level/chunk/LevelChunkSection;IIILnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;)V");
        int replacedDirs = 0;
        for (AbstractInsnNode n : hbc.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && DIRECTION.equals(mi.owner)
                    && "values".equals(mi.name)
                    && ("()[L" + DIRECTION + ";").equals(mi.desc)) {
                mi.owner = cn.name;
                mi.name = "oalgo$directions";
                replacedDirs++;
            }
        }
        if (replacedDirs != 1) {
            throw new IllegalStateException("Expected 1 Direction.values() in RapierPhysicsPipeline.handleBlockChange, got " + replacedDirs);
        }

        // Skip when scene == null (no physics bodies in this dimension yet)
        String[][] skipSpecs = {
            {"dispose", "()V", "oalgo$disposeImpl"},
            {"prePhysicsTicks", "()V", "oalgo$prePhysicsTicksImpl"},
            {"physicsTick", "(D)V", "oalgo$physicsTickImpl"},
            {"postPhysicsTicks", "()V", "oalgo$postPhysicsTicksImpl"},
            {"remove", "(Ldev/ryanhcode/sable/sublevel/ServerSubLevel;)V", "oalgo$removeSubLevelImpl"},
            {"remove", "(Ldev/ryanhcode/sable/api/sublevel/KinematicContraption;)V", "oalgo$removeContraptionImpl"},
            {"handleChunkSectionRemoval", "(III)V", "oalgo$handleChunkSectionRemovalImpl"},
            {"handleBlockChange", "(Lnet/minecraft/core/SectionPos;Lnet/minecraft/world/level/chunk/LevelChunkSection;IIILnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;)V", "oalgo$handleBlockChangeImpl"},
            {"onStatsChanged", "(Ldev/ryanhcode/sable/sublevel/ServerSubLevel;)V", "oalgo$onStatsChangedImpl"},
            {"updateContraptionPose", "(Ldev/ryanhcode/sable/api/sublevel/KinematicContraption;D)V", "oalgo$updateContraptionPoseImpl"},
        };
        for (String[] spec : skipSpecs) {
            wrapSkipWhenNullField(cn, spec[0], spec[1], spec[2], "scene", "L" + RAPIER_SCENE + ";");
        }

        // Keep processCollisionEffects compatible with patch_srvhh_03_create_sable_26_4.py --check
        // (checks Int2ObjectMap.isEmpty() in processCollisionEffects)
        {
            MethodNode w = renameToImpl(cn, "processCollisionEffects", "()V", "oalgo$processCollisionEffectsImpl");
            InsnList il = w.instructions;
            LabelNode chkEmpty = new LabelNode();
            LabelNode runImpl = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scene", "L" + RAPIER_SCENE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, chkEmpty));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(chkEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "activeSubLevels", "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, runImpl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recentCollisions", "Lit/unimi/dsi/fastutil/longs/Long2LongOpenHashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/longs/Long2LongOpenHashMap", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, runImpl));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(runImpl);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$processCollisionEffectsImpl", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        patchRapierPendingConfig(cn);
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 2. SubLevelTrackingSystem: UDP/TCP snapshot batch cap 16 -> 12
    // ------------------------------------------------------------------
    static boolean patchTrackingMtu(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = requireMethod(cn, "sendMovementUpdates", "(L" + CONTAINER + ";)V");
        int changed = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 16) {
                AbstractInsnNode nxt = ii.getNext();
                while (nxt != null && nxt.getOpcode() < 0) nxt = nxt.getNext();
                if (nxt != null && (nxt.getOpcode() == Opcodes.ISTORE || nxt.getOpcode() == Opcodes.IF_ICMPGE)) {
                    ii.operand = 12;
                    changed++;
                }
            }
        }
        if (changed != 3) {
            throw new IllegalStateException("Expected 3 bipush 16 batch caps in sendMovementUpdates, got " + changed);
        }
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 3. ConnectionMixin: skip ping/disabled UDP, async close, DEBUG log
    // ------------------------------------------------------------------
    static boolean patchConnMixin(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // Wrap sable$connect
        String connDesc = "(Ljava/net/InetSocketAddress;Lnet/minecraft/server/network/EventLoopGroupHolder;L" + CONNECTION + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
        MethodNode w = renameToImpl(cn, "sable$connect", connDesc, "oalgo$connectImpl");
        {
            InsnList il = w.instructions;
            LabelNode chkClient = new LabelNode();
            LabelNode chkThread = new LabelNode();
            LabelNode doImpl = new LabelNode();
            Object[] locals = entryLocals(cn, w);

            // if (SableConfig.SPEC.isLoaded() && SableConfig.DISABLE_UDP_PIPELINE.get()) return;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CONFIG, "SPEC", "L" + MOD_CONFIG_SPEC + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_CONFIG_SPEC, "isLoaded", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, chkClient));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CONFIG, "DISABLE_UDP_PIPELINE", "L" + BOOL_VALUE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL_VALUE, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, chkClient));
            il.add(new InsnNode(Opcodes.RETURN));

            // if (SableClientConfig.SPEC.isLoaded() && !SableClientConfig.ATTEMPT_UDP_NETWORKING.get()) return;
            il.add(chkClient);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT_CONFIG, "SPEC", "L" + MOD_CONFIG_SPEC + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_CONFIG_SPEC, "isLoaded", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, chkThread));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT_CONFIG, "ATTEMPT_UDP_NETWORKING", "L" + BOOL_VALUE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL_VALUE, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, chkThread));
            il.add(new InsnNode(Opcodes.RETURN));

            // if (Thread.currentThread().getName().startsWith("Server Pinger")) return;
            il.add(chkThread);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "getName", "()Ljava/lang/String;", false));
            il.add(new LdcInsnNode("Server Pinger"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, doImpl));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(doImpl);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            emitLoadArgs(il, w);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$connectImpl", connDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Demote INFO logs
        demoteInfoToDebug(requireMethod(cn, "oalgo$connectImpl", connDesc), "Starting remote client UDP channel future");
        demoteInfoToDebug(requireMethod(cn, "sable$connectToLocalServer",
            "(Ljava/net/SocketAddress;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;L" + CONNECTION + ";)V"),
            "Starting local client UDP channel future");
        demoteInfoToDebug(requireMethod(cn, "lambda$sable$onDisconnect$0", "(Lio/netty/util/concurrent/Future;)V"),
            "Closed UDP channel!");

        // Remove blocking awaitUninterruptibly() in sable$onDisconnect
        MethodNode disc = requireMethod(cn, "sable$onDisconnect",
            "(Lnet/minecraft/network/DisconnectionDetails;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        int removed = 0;
        for (AbstractInsnNode n : disc.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && CHANNEL_FUTURE.equals(mi.owner)
                    && "awaitUninterruptibly".equals(mi.name)
                    && ("()L" + CHANNEL_FUTURE + ";").equals(mi.desc)) {
                disc.instructions.remove(mi);
                removed++;
            }
        }
        if (removed != 1) {
            throw new IllegalStateException("Expected 1 awaitUninterruptibly() in sable$onDisconnect, got " + removed);
        }

        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 4. ConnectionMixin$1: remove invalid SO_KEEPALIVE on DatagramChannel
    // ------------------------------------------------------------------
    static boolean patchConnInit1(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = requireMethod(cn, "initChannel", "(L" + CHANNEL + ";)V");
        AbstractInsnNode keepAlive = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && CHANNEL_OPTION.equals(fi.owner) && "SO_KEEPALIVE".equals(fi.name)) {
                keepAlive = n;
                break;
            }
        }
        if (keepAlive == null) {
            throw new IllegalStateException("Missing SO_KEEPALIVE in ConnectionMixin$1.initChannel");
        }
        // Pattern: aload_1; invokeinterface config; getstatic SO_KEEPALIVE; iconst_1; valueOf; setOption; pop
        AbstractInsnNode p1 = keepAlive.getPrevious();
        AbstractInsnNode p0 = p1 != null ? p1.getPrevious() : null;
        AbstractInsnNode n1 = keepAlive.getNext();
        AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
        AbstractInsnNode n3 = n2 != null ? n2.getNext() : null;
        AbstractInsnNode n4 = n3 != null ? n3.getNext() : null;
        if (!(p0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)
                || !(p1 instanceof MethodInsnNode cfg && "config".equals(cfg.name))
                || !(n1 instanceof InsnNode ic && ic.getOpcode() == Opcodes.ICONST_1)
                || !(n2 instanceof MethodInsnNode bo && "valueOf".equals(bo.name))
                || !(n3 instanceof MethodInsnNode so && "setOption".equals(so.name))
                || !(n4 instanceof InsnNode pop && pop.getOpcode() == Opcodes.POP)) {
            throw new IllegalStateException("Unexpected SO_KEEPALIVE sequence in ConnectionMixin$1.initChannel");
        }
        for (AbstractInsnNode rm : new AbstractInsnNode[] { p0, p1, keepAlive, n1, n2, n3, n4 }) {
            m.instructions.remove(rm);
        }
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 5. SableUDPChannelHandlerClient: demote active/inactive INFO -> DEBUG
    // ------------------------------------------------------------------
    static boolean patchUdpClientHandler(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        demoteInfoToDebug(requireMethod(cn, "channelActive", "(Lio/netty/channel/ChannelHandlerContext;)V"),
            "Client UDP channel active");
        demoteInfoToDebug(requireMethod(cn, "channelInactive", "(Lio/netty/channel/ChannelHandlerContext;)V"),
            "Client UDP channel inactive");
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 6. ClientboundSableUDPActivationPacket & KeepAlivePacket: null guards
    // ------------------------------------------------------------------
    static boolean patchUdpNullGuardedClient(ClassNode cn, String methodName, String desc, String implName) {
        if (hasField(cn, MARKER)) return false;
        MethodNode w = renameToImpl(cn, methodName, desc, implName);
        InsnList il = w.instructions;
        LabelNode ret = new LabelNode();
        Object[] locals = entryLocals(cn, w);
        int baseSlot = locals.length;
        Object[] lWithListener = new Object[baseSlot + 1];
        System.arraycopy(locals, 0, lWithListener, 0, baseSlot);
        lWithListener[baseSlot] = CLIENT_LISTENER;
        Object[] lWithConn = new Object[baseSlot + 2];
        System.arraycopy(lWithListener, 0, lWithConn, 0, lWithListener.length);
        lWithConn[baseSlot + 1] = CONNECTION;
        Object[] lWithChan = new Object[baseSlot + 3];
        System.arraycopy(lWithConn, 0, lWithChan, 0, lWithConn.length);
        lWithChan[baseSlot + 2] = CHANNEL;

        // ClientPacketListener l = Minecraft.getInstance().getConnection(); if (l == null) return;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "getConnection", "()L" + CLIENT_LISTENER + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, baseSlot));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));

        // Connection c = l.getConnection(); if (c == null || !(c.getRemoteAddress() instanceof InetSocketAddress)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, baseSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LISTENER, "getConnection", "()L" + CONNECTION + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, baseSlot + 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, baseSlot + 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONNECTION, "getRemoteAddress", "()Ljava/net/SocketAddress;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, INET_ADDR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        // Channel ch = ((ConnectionExtension) c).sable$getUDPChannel(); if (ch == null || !ch.isOpen()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, baseSlot + 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CONN_EXT));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONN_EXT, "sable$getUDPChannel", "()L" + CHANNEL + ";", true));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, baseSlot + 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, baseSlot + 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CHANNEL, "isOpen", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, desc, false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(ret);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        // Note: unify frame at ret by dropping extra locals isn't valid across live paths with different sizes unless F_CHOP/F_NEW with common prefix!
        // Because all jumps to `ret` share prefix `locals`, F_NEW(locals) IS valid in JVM bytecode verification!
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 7. SableUDPPacketEncoder: release ByteBuf on encode failure
    // ------------------------------------------------------------------
    static boolean patchUdpEncoder(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(Lio/netty/channel/ChannelHandlerContext;Ldev/ryanhcode/sable/network/udp/AddressedSableUDPPacket;Ljava/util/List;)V";
        MethodNode m = requireMethod(cn, "encode", desc);
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        String pktIf = "dev/ryanhcode/sable/network/udp/SableUDPPacket";
        String pktType = "dev/ryanhcode/sable/network/udp/SableUDPPacketType";
        String addrPkt = "dev/ryanhcode/sable/network/udp/AddressedSableUDPPacket";
        String byteBuf = "io/netty/buffer/ByteBuf";
        String regBuf = "net/minecraft/network/RegistryFriendlyByteBuf";
        String dgram = "io/netty/channel/socket/DatagramPacket";
        String encEx = "io/netty/handler/codec/EncoderException";

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNoRelease = new LabelNode();
        LabelNode lDone = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));

        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, addrPkt, "packet", "()L" + pktIf + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, pktIf, "getType", "()L" + pktType + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/netty/channel/ChannelHandlerContext", "alloc", "()Lio/netty/buffer/ByteBufAllocator;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/netty/buffer/ByteBufAllocator", "ioBuffer", "()L" + byteBuf + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pktType, "ordinal", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, byteBuf, "writeByte", "(I)L" + byteBuf + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.NEW, regBuf));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, regBuf, "<init>", "(L" + byteBuf + ";Lnet/minecraft/core/RegistryAccess;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pktType, "write", "(L" + regBuf + ";L" + pktIf + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, dgram));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, addrPkt, "address", "()Ljava/net/InetSocketAddress;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, dgram, "<init>", "(L" + byteBuf + ";L" + INET_ADDR + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lDone));

        Object[] catchLocals = new Object[] { cn.name, "io/netty/channel/ChannelHandlerContext", addrPkt, "java/util/List", pktIf, pktType, byteBuf };
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, catchLocals.length, catchLocals, 1, new Object[] { "java/lang/Exception" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoRelease));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, byteBuf, "refCnt", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFLE, lNoRelease));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, byteBuf, "release", "()Z", false));
        il.add(new InsnNode(Opcodes.POP));

        Object[] afterRelLocals = new Object[] { cn.name, "io/netty/channel/ChannelHandlerContext", addrPkt, "java/util/List", pktIf, pktType, byteBuf, "java/lang/Exception" };
        il.add(lNoRelease);
        il.add(new FrameNode(Opcodes.F_NEW, afterRelLocals.length, afterRelLocals, 0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, encEx));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Failed to encode %s packet of type %s"));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getSimpleName", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "formatted", "([Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, encEx, "<init>", "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, catchLocals.length, catchLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 8. SableUDPServer: skip serialize/deserialize roundtrip for SnapshotInfo
    // ------------------------------------------------------------------
    static boolean patchUdpServer(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(Ldev/ryanhcode/sable/network/udp/SableUDPPacket;)V";
        MethodNode orig = requireMethod(cn, "sendUDPPacketLocal", desc);
        InvokeDynamicInsnNode runLambda = null;
        for (AbstractInsnNode n : orig.instructions.toArray()) {
            if (n instanceof InvokeDynamicInsnNode indy && "run".equals(indy.name)) {
                runLambda = indy;
                break;
            }
        }
        if (runLambda == null) {
            throw new IllegalStateException("Could not find lambda InvokeDynamic in sendUDPPacketLocal");
        }
        MethodNode w = renameToImpl(cn, "sendUDPPacketLocal", desc, "oalgo$sendUDPPacketLocalImpl");
        InsnList il = w.instructions;
        LabelNode fallback = new LabelNode();
        Object[] locals = entryLocals(cn, w);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SNAPSHOT_INFO));
        il.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE_CLIENT, "NETWORK_EVENT_LOOP", "L" + NET_LOOP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InvokeDynamicInsnNode(runLambda.name, runLambda.desc, runLambda.bsm, runLambda.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NET_LOOP, "tell", "(Ljava/lang/Runnable;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(fallback);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$sendUDPPacketLocalImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 9. LevelPlot.oalgo$getChunk(int, int) (zero ChunkPos alloc)
    // ------------------------------------------------------------------
    static boolean patchLevelPlot(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", null, null);
        InsnList il = m.instructions;
        LabelNode retNull = new LabelNode();
        LabelNode hasHolder = new LabelNode();
        // int lx = worldX - (plotPos.x() << logSize);
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "plotPos", "L" + CHUNK_POS + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "logSize", "I"));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // int lz = worldZ - (plotPos.z() << logSize);
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "plotPos", "L" + CHUNK_POS + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "logSize", "I"));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        // int side = 1 << logSize;
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "logSize", "I"));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // bounds check
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLT, retNull));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retNull));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLT, retNull));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retNull));
        // PlotChunkHolder h = chunks[(lz << logSize) | lx];
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "chunks", "[L" + PLOT_HOLDER + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LEVEL_PLOT, "logSize", "I"));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasHolder));
        il.add(new InsnNode(Opcodes.POP));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[] { LEVEL_PLOT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER },
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(hasHolder);
        il.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[] { LEVEL_PLOT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER },
            1, new Object[] { PLOT_HOLDER }));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLOT_HOLDER, "getChunk", "()L" + LEVEL_CHUNK + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 10. SubLevelContainer.oalgo$getChunk(int, int) + oalgo$isEmptySelf()
    // ------------------------------------------------------------------
    static boolean patchSubLevelContainer(ClassNode cn) {
        boolean changed = false;
        if (!hasMethod(cn, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", null, null);
            InsnList il = m.instructions;
            LabelNode retNull = new LabelNode();
            LabelNode hasPlot = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CONTAINER, "allSubLevels", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "inBounds", "(II)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getPlot", "(II)L" + LEVEL_PLOT + ";", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasPlot));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retNull);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { CONTAINER, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(hasPlot);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { CONTAINER, Opcodes.INTEGER, Opcodes.INTEGER }, 1, new Object[] { LEVEL_PLOT }));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_PLOT, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$isEmptySelf", "()Z")) {
            MethodNode em = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isEmptySelf", "()Z", null, null);
            InsnList il = em.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CONTAINER, "allSubLevels", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(em);
            changed = true;
        }
        if (changed) {
            addMarker(cn);
        }
        return changed;
    }

    // ------------------------------------------------------------------
    // 10b. SubLevelInclusiveLevelEntityGetter: cached container + lazy Matrix4d
    // ------------------------------------------------------------------
    static boolean patchEntityGetter(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$container", "L" + CONTAINER + ";", null, null));

        // private boolean oalgo$levelEmpty()
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$levelEmpty", "()Z", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode hasC = new LabelNode();
            LabelNode nonNull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$container", "L" + CONTAINER + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "getContainer", "(L" + LEVEL + ";)L" + CONTAINER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(nonNull);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, CONTAINER }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$container", "L" + CONTAINER + ";"));
            il.add(hasC);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, CONTAINER }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
        }

        // Replace `aload_0; getfield level; invokestatic SubLevelContainer.oalgo$isEmpty` with `aload_0; invokevirtual oalgo$levelEmpty`
        int replacedEmpty = 0;
        for (String[] sig : new String[][] {
                { "get", "(L" + AABB + ";Ljava/util/function/Consumer;)V" },
                { "get", "(Lnet/minecraft/world/level/entity/EntityTypeTest;L" + AABB + ";Lnet/minecraft/util/AbortableIterationConsumer;)V" },
        }) {
            MethodNode m = requireMethod(cn, sig[0], sig[1]);
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                        && CONTAINER.equals(mi.owner)
                        && "oalgo$isEmpty".equals(mi.name)
                        && ("(L" + LEVEL + ";)Z").equals(mi.desc)) {
                    AbstractInsnNode gf = mi.getPrevious();
                    if (!(gf instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "level".equals(fi.name))) {
                        throw new IllegalStateException("Unexpected oalgo$isEmpty pattern in " + m.name + m.desc);
                    }
                    m.instructions.remove(gf);
                    mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                    mi.owner = cn.name;
                    mi.name = "oalgo$levelEmpty";
                    mi.desc = "()Z";
                    mi.itf = false;
                    replacedEmpty++;
                }
            }
        }
        if (replacedEmpty != 2) {
            throw new IllegalStateException("Expected 2 oalgo$isEmpty sites in SubLevelInclusiveLevelEntityGetter, got " + replacedEmpty);
        }

        // In oalgo$getConsumerImpl, lazily allocate Matrix4d only when a non-containing intersecting sublevel is visited
        MethodNode impl = requireMethod(cn, "oalgo$getConsumerImpl", "(L" + AABB + ";Ljava/util/function/Consumer;)V");
        AbstractInsnNode newMat = null;
        AbstractInsnNode dupMat = null;
        AbstractInsnNode initMat = null;
        AbstractInsnNode storeMat = null;
        for (AbstractInsnNode n : impl.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "org/joml/Matrix4d".equals(ti.desc)) {
                newMat = ti;
                dupMat = ti.getNext();
                initMat = dupMat != null ? dupMat.getNext() : null;
                storeMat = initMat != null ? initMat.getNext() : null;
                break;
            }
        }
        if (newMat == null || !(storeMat instanceof VarInsnNode sm && sm.getOpcode() == Opcodes.ASTORE)) {
            throw new IllegalStateException("Expected new Matrix4d() in oalgo$getConsumerImpl");
        }
        int matSlot = sm.var;
        impl.instructions.insertBefore(newMat, new InsnNode(Opcodes.ACONST_NULL));
        impl.instructions.remove(newMat);
        impl.instructions.remove(dupMat);
        impl.instructions.remove(initMat);

        // Find `aload matSlot` inside the loop (before transformInverse) and lazy-init if null
        int uses = 0;
        for (AbstractInsnNode n : impl.instructions.toArray()) {
            if (n instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD && vl.var == matSlot) {
                LabelNode matOk = new LabelNode();
                InsnList lazy = new InsnList();
                lazy.add(new VarInsnNode(Opcodes.ALOAD, matSlot));
                lazy.add(new JumpInsnNode(Opcodes.IFNONNULL, matOk));
                lazy.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Matrix4d"));
                lazy.add(new InsnNode(Opcodes.DUP));
                lazy.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Matrix4d", "<init>", "()V", false));
                lazy.add(new VarInsnNode(Opcodes.ASTORE, matSlot));
                lazy.add(matOk);
                // Frame at matOk inherits exact stack/locals right before `aload matSlot`:
                // stack = [BoundingBox3d, Pose3dc], locals = [this, aabb, consumer, sub, bb, mat, iterParent, iter, curSub]
                lazy.add(new FrameNode(Opcodes.F_NEW, 9,
                    new Object[] {
                        cn.name, AABB, "java/util/function/Consumer",
                        "dev/ryanhcode/sable/sublevel/SubLevel",
                        "dev/ryanhcode/sable/companion/math/BoundingBox3d",
                        "org/joml/Matrix4d",
                        "java/lang/Iterable", "java/util/Iterator",
                        "dev/ryanhcode/sable/sublevel/SubLevel"
                    },
                    2,
                    new Object[] {
                        "dev/ryanhcode/sable/companion/math/BoundingBox3d",
                        "dev/ryanhcode/sable/companion/math/Pose3dc"
                    }));
                impl.instructions.insertBefore(vl, lazy);
                uses++;
            }
        }
        if (uses != 1) {
            throw new IllegalStateException("Expected 1 Matrix4d load in oalgo$getConsumerImpl, got " + uses);
        }

        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 11. plot.ServerChunkCacheMixin: replace new ChunkPos / ChunkPos.unpack
    // ------------------------------------------------------------------
    static void clearDeadFrameLocal(MethodNode m, int deadSlot) {
        for (AbstractInsnNode fnNode : m.instructions.toArray()) {
            if (fnNode instanceof FrameNode fn && fn.local != null) {
                int slot = 0;
                for (int i = 0; i < fn.local.size(); i++) {
                    Object t = fn.local.get(i);
                    if (slot == deadSlot && CHUNK_POS.equals(t)) {
                        fn.local.set(i, Opcodes.TOP);
                        break;
                    }
                    slot += (t == Opcodes.LONG || t == Opcodes.DOUBLE) ? 2 : 1;
                }
            }
        }
        if (m.localVariables != null) {
            m.localVariables.removeIf(lv -> lv.index == deadSlot && ("L" + CHUNK_POS + ";").equals(lv.desc));
        }
    }

    static boolean patchPlotScc(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // Pattern A (int x, int z): new ChunkPos; dup; iload x; iload z; <init>(II); invokevirtual getChunk(ChunkPos)
        // Pattern B (long pos):     lload pos; invokestatic ChunkPos.unpack(J); invokevirtual getChunk(ChunkPos)
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (!List.of("getChunkNow", "getChunkFutureMainThread", "hasChunk", "getChunkForLighting",
                         "isPositionTicking", "getFullChunk").contains(m.name)) {
                continue;
            }
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                        && CONTAINER.equals(mi.owner)
                        && "getChunk".equals(mi.name)
                        && ("(L" + CHUNK_POS + ";)L" + LEVEL_CHUNK + ";").equals(mi.desc)) {
                    AbstractInsnNode prev = mi.getPrevious();
                    if (prev instanceof MethodInsnNode unp
                            && CHUNK_POS.equals(unp.owner)
                            && "unpack".equals(unp.name)
                            && ("(J)L" + CHUNK_POS + ";").equals(unp.desc)) {
                        AbstractInsnNode lload = unp.getPrevious();
                        if (!(lload instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.LLOAD)) {
                            throw new IllegalStateException("Expected LLOAD before ChunkPos.unpack in " + m.name);
                        }
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.LLOAD, vl.var));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getX", "(J)I", false));
                        rep.add(new VarInsnNode(Opcodes.LLOAD, vl.var));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getZ", "(J)I", false));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", false));
                        m.instructions.insertBefore(lload, rep);
                        m.instructions.remove(lload);
                        m.instructions.remove(unp);
                        m.instructions.remove(mi);
                        replaced++;
                    } else if (prev instanceof MethodInsnNode ctor
                            && CHUNK_POS.equals(ctor.owner)
                            && "<init>".equals(ctor.name)
                            && "(II)V".equals(ctor.desc)) {
                        // Look for new ChunkPos; dup; iload X; iload Z; <init>
                        AbstractInsnNode lz = ctor.getPrevious();
                        AbstractInsnNode lx = lz != null ? lz.getPrevious() : null;
                        AbstractInsnNode dup = lx != null ? lx.getPrevious() : null;
                        AbstractInsnNode nw = dup != null ? dup.getPrevious() : null;
                        if (nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && CHUNK_POS.equals(ti.desc)
                                && dup instanceof InsnNode dn && dn.getOpcode() == Opcodes.DUP) {
                            m.instructions.remove(nw);
                            m.instructions.remove(dup);
                            m.instructions.remove(ctor);
                            mi.name = "oalgo$getChunk";
                            mi.desc = "(II)L" + LEVEL_CHUNK + ";";
                            replaced++;
                        } else {
                            // e.g. getChunkFutureMainThread stores `new ChunkPos(x,z)` in local 7 then loads aload_7!
                            throw new IllegalStateException("Non-inline new ChunkPos in " + m.name + m.desc);
                        }
                    } else if (prev instanceof VarInsnNode vload && vload.getOpcode() == Opcodes.ALOAD) {
                        // getChunkFutureMainThread: astore 7 earlier
                        int cpSlot = vload.var;
                        AbstractInsnNode store = null;
                        int uses = 0;
                        for (AbstractInsnNode s : m.instructions.toArray()) {
                            if (s instanceof VarInsnNode vs && vs.var == cpSlot) {
                                uses++;
                                if (vs.getOpcode() == Opcodes.ASTORE) store = vs;
                            }
                        }
                        if (uses != 2 || store == null) {
                            throw new IllegalStateException("Unexpected ChunkPos local uses=" + uses + " in " + m.name);
                        }
                        AbstractInsnNode c2 = store.getPrevious();
                        if (c2 instanceof MethodInsnNode unp2
                                && CHUNK_POS.equals(unp2.owner)
                                && "unpack".equals(unp2.name)
                                && ("(J)L" + CHUNK_POS + ";").equals(unp2.desc)) {
                            AbstractInsnNode ll2 = unp2.getPrevious();
                            if (!(ll2 instanceof VarInsnNode vl2 && vl2.getOpcode() == Opcodes.LLOAD)) {
                                throw new IllegalStateException("Expected LLOAD before local ChunkPos.unpack in " + m.name);
                            }
                            int posVar = vl2.var;
                            m.instructions.remove(ll2);
                            m.instructions.remove(unp2);
                            m.instructions.remove(store);
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(Opcodes.LLOAD, posVar));
                            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getX", "(J)I", false));
                            rep.add(new VarInsnNode(Opcodes.LLOAD, posVar));
                            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getZ", "(J)I", false));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", false));
                            m.instructions.insertBefore(vload, rep);
                            m.instructions.remove(vload);
                            m.instructions.remove(mi);
                            clearDeadFrameLocal(m, cpSlot);
                            replaced++;
                            continue;
                        }
                        AbstractInsnNode lz = c2 != null ? c2.getPrevious() : null;
                        AbstractInsnNode lx = lz != null ? lz.getPrevious() : null;
                        AbstractInsnNode dup = lx != null ? lx.getPrevious() : null;
                        AbstractInsnNode nw = dup != null ? dup.getPrevious() : null;
                        if (!(c2 instanceof MethodInsnNode ct && CHUNK_POS.equals(ct.owner) && "<init>".equals(ct.name))
                                || !(lx instanceof VarInsnNode vx && vx.getOpcode() == Opcodes.ILOAD)
                                || !(lz instanceof VarInsnNode vz && vz.getOpcode() == Opcodes.ILOAD)
                                || !(dup instanceof InsnNode dn && dn.getOpcode() == Opcodes.DUP)
                                || !(nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && CHUNK_POS.equals(ti.desc))) {
                            throw new IllegalStateException("Unexpected local ChunkPos init pattern in " + m.name);
                        }
                        int xVar = vx.var, zVar = vz.var;
                        for (AbstractInsnNode rm : new AbstractInsnNode[] { nw, dup, lx, lz, c2, store }) {
                            m.instructions.remove(rm);
                        }
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ILOAD, xVar));
                        rep.add(new VarInsnNode(Opcodes.ILOAD, zVar));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", false));
                        m.instructions.insertBefore(vload, rep);
                        m.instructions.remove(vload);
                        m.instructions.remove(mi);
                        clearDeadFrameLocal(m, cpSlot);
                        replaced++;
                    }
                }
            }
        }
        if (replaced != 6) {
            throw new IllegalStateException("Expected 6 ChunkPos replacements in plot.ServerChunkCacheMixin, got " + replaced);
        }
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 12. LineOutlineMixin: guard both getContainingClient calls when empty
    // ------------------------------------------------------------------
    static boolean patchLineOutline(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/mojang/blaze3d/vertex/VertexConsumer;L" + VEC3 + ";Lorg/joml/Vector3d;Lorg/joml/Vector3d;FLorg/joml/Vector4f;IZ)V";
        MethodNode m = requireMethod(cn, "bufferCuboidLine", desc);
        // Find instruction loading this.diffPosTemp (offset 59 = aload_0 right before getfield diffPosTemp)
        AbstractInsnNode afterTransform = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "diffPosTemp".equals(fi.name)) {
                AbstractInsnNode prev = fi.getPrevious();
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    afterTransform = prev;
                    break;
                }
            }
        }
        if (afterTransform == null) {
            throw new IllegalStateException("Could not find diffPosTemp anchor in LineOutlineMixin.bufferCuboidLine");
        }
        // Check if a FrameNode already exists immediately before afterTransform (join target of offset 25/43)
        LabelNode skip = null;
        FrameNode existingFrame = null;
        for (AbstractInsnNode prev = afterTransform.getPrevious(); prev != null; prev = prev.getPrevious()) {
            if (prev instanceof FrameNode fn) {
                existingFrame = fn;
            } else if (prev instanceof LabelNode ln) {
                skip = ln;
            } else if (prev instanceof org.objectweb.asm.tree.LineNumberNode) {
                continue;
            } else {
                break;
            }
        }
        Object[] locals = entryLocals(cn, m);
        if (existingFrame != null) {
            // Reuse existing join target; narrow locals to entry prefix so jump from entry is valid
            // (locals 10..12 are never read at or after diffPosTemp)
            existingFrame.type = Opcodes.F_NEW;
            existingFrame.local = new ArrayList<>(List.of(locals));
            existingFrame.stack = new ArrayList<>();
            if (skip == null) {
                skip = new LabelNode();
                m.instructions.insertBefore(existingFrame, skip);
            }
        } else {
            skip = new LabelNode();
            InsnList target = new InsnList();
            target.add(skip);
            target.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            m.instructions.insertBefore(afterTransform, target);
        }
        InsnList head = new InsnList();
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        head.add(new JumpInsnNode(Opcodes.IFNE, skip));
        m.instructions.insertBefore(m.instructions.getFirst(), head);
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 13. AABBOutlineMixin.sable$moveBB: gate on renderWithTransform + oalgo$isEmpty
    // ------------------------------------------------------------------
    static boolean patchAabbOutline(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(L" + AABB + ";)L" + AABB + ";";
        MethodNode w = renameToImpl(cn, "sable$moveBB", desc, "oalgo$moveBBImpl");
        InsnList il = w.instructions;
        LabelNode retOrig = new LabelNode();
        Object[] locals = entryLocals(cn, w);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$renderWithTransform", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retOrig));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retOrig));
        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$moveBBImpl", desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(retOrig);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 14. BlockClusterOutlineMixin: oalgo$isEmpty + fix dead sable$center == null
    // ------------------------------------------------------------------
    static boolean patchClusterOutline(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;

        // sable$projectFromSublevel: pushPose() MUST still run so popPose() matches!
        String pDesc = "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;L" + VEC3 + ";FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        MethodNode wp = renameToImpl(cn, "sable$projectFromSublevel", pDesc, "oalgo$projectFromSublevelImpl");
        {
            InsnList il = wp.instructions;
            LabelNode runImpl = new LabelNode();
            Object[] locals = entryLocals(cn, wp);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, runImpl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "pushPose", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(runImpl);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            emitLoadArgs(il, wp);
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$projectFromSublevelImpl", pDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // sable$modifyCamera: return cam unchanged when sable$center == Vec3.ZERO || oalgo$isEmpty(mc.level)
        String cDesc = "(L" + VEC3 + ";)L" + VEC3 + ";";
        MethodNode wc = renameToImpl(cn, "sable$modifyCamera", cDesc, "oalgo$modifyCameraImpl");
        {
            InsnList il = wc.instructions;
            LabelNode retCam = new LabelNode();
            Object[] locals = entryLocals(cn, wc);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$center", "L" + VEC3 + ";"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retCam));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retCam));
            emitLoadArgs(il, wc);
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$modifyCameraImpl", cDesc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retCam);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 15. BigOutlinesMixin: cache renderPose(partialTicks) in local
    // ------------------------------------------------------------------
    static boolean patchBigOutlines(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(Lnet/minecraft/world/phys/shapes/VoxelShape;L" + VEC3 + ";L" + VEC3 + ";Lnet/minecraft/core/BlockPos;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/world/phys/BlockHitResult;";
        MethodNode m = requireMethod(cn, "sable$clipUsingLocalSubLevel", desc);
        // Replace the two getstatic sable$predicateSubLevel; fload 5; invokevirtual renderPose(F) calls with a single cached local (slot 8)
        int found = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && CLIENT_SUBLEVEL.equals(mi.owner) && "renderPose".equals(mi.name) && ("(F)L" + POSE3DC + ";").equals(mi.desc)) {
                AbstractInsnNode fl = mi.getPrevious();
                AbstractInsnNode gs = fl != null ? fl.getPrevious() : null;
                if (!(fl instanceof VarInsnNode vfl && vfl.getOpcode() == Opcodes.FLOAD)
                        || !(gs instanceof FieldInsnNode fg && fg.getOpcode() == Opcodes.GETSTATIC && "sable$predicateSubLevel".equals(fg.name))) {
                    throw new IllegalStateException("Unexpected renderPose pattern in BigOutlinesMixin");
                }
                if (found == 0) {
                    InsnList cache = new InsnList();
                    cache.add(new InsnNode(Opcodes.DUP));
                    cache.add(new VarInsnNode(Opcodes.ASTORE, 8));
                    m.instructions.insert(mi, cache);
                } else if (found == 1) {
                    m.instructions.insertBefore(gs, new VarInsnNode(Opcodes.ALOAD, 8));
                    m.instructions.remove(gs);
                    m.instructions.remove(fl);
                    m.instructions.remove(mi);
                }
                found++;
            }
        }
        if (found != 2) {
            throw new IllegalStateException("Expected 2 renderPose calls in BigOutlinesMixin, got " + found);
        }
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 16. TrackBlockOutlineMixin: cache renderPose(partialTicks) in local
    // ------------------------------------------------------------------
    static boolean patchTrackOutline(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(L" + VEC3 + ";L" + VEC3 + ";Lcom/llamalad7/mixinextras/sugar/ref/LocalRef;Lcom/simibubi/create/content/trains/track/BezierConnection;)L" + VEC3 + ";";
        MethodNode m = requireMethod(cn, "sable$getLocalTarget", desc);
        int found = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && CLIENT_SUBLEVEL.equals(mi.owner) && "renderPose".equals(mi.name) && ("(F)L" + POSE3DC + ";").equals(mi.desc)) {
                AbstractInsnNode fl = mi.getPrevious();
                AbstractInsnNode cc = fl != null ? fl.getPrevious() : null;
                AbstractInsnNode ig = cc != null ? cc.getPrevious() : null;
                AbstractInsnNode al = ig != null ? ig.getPrevious() : null;
                if (!(fl instanceof VarInsnNode) || !(cc instanceof TypeInsnNode) || !(ig instanceof MethodInsnNode) || !(al instanceof VarInsnNode)) {
                    throw new IllegalStateException("Unexpected renderPose pattern in TrackBlockOutlineMixin.sable$getLocalTarget");
                }
                if (found == 0) {
                    InsnList cache = new InsnList();
                    cache.add(new InsnNode(Opcodes.DUP));
                    cache.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    m.instructions.insert(mi, cache);
                } else if (found == 1) {
                    m.instructions.insertBefore(al, new VarInsnNode(Opcodes.ALOAD, 7));
                    m.instructions.remove(al);
                    m.instructions.remove(ig);
                    m.instructions.remove(cc);
                    m.instructions.remove(fl);
                    m.instructions.remove(mi);
                }
                found++;
            }
        }
        if (found != 2) {
            throw new IllegalStateException("Expected 2 renderPose calls in TrackBlockOutlineMixin, got " + found);
        }
        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 17. entities_stick_sublevels.ServerEntityMixin: oalgo$isEmpty + drop new Vec3 copy
    // ------------------------------------------------------------------
    static boolean patchServerEntStick(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;Lcom/llamalad7/mixinextras/sugar/ref/LocalBooleanRef;)V";
        MethodNode orig = requireMethod(cn, "sable$pre", desc);

        // Replace `new Vec3; dup; aload 5; getfield x; aload 5; getfield y; aload 5; getfield z; <init>(DDD)` with `aload 5`
        int dropped = 0;
        for (AbstractInsnNode n : orig.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && VEC3.equals(mi.owner) && "<init>".equals(mi.name) && "(DDD)V".equals(mi.desc)) {
                AbstractInsnNode[] back = new AbstractInsnNode[8];
                AbstractInsnNode cur = mi;
                boolean ok = true;
                for (int i = 7; i >= 0; i--) {
                    cur = cur != null ? cur.getPrevious() : null;
                    if (cur == null) { ok = false; break; }
                    back[i] = cur;
                }
                if (ok && back[0] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && VEC3.equals(ti.desc)
                        && back[1] instanceof InsnNode dup && dup.getOpcode() == Opcodes.DUP
                        && back[2] instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD) {
                    int posVar = va.var;
                    orig.instructions.insertBefore(back[0], new VarInsnNode(Opcodes.ALOAD, posVar));
                    for (AbstractInsnNode rm : back) orig.instructions.remove(rm);
                    orig.instructions.remove(mi);
                    dropped++;
                }
            }
        }
        if (dropped != 1) {
            throw new IllegalStateException("Expected 1 redundant new Vec3 copy in entities_stick_sublevels.ServerEntityMixin.sable$pre, got " + dropped);
        }

        MethodNode w = renameToImpl(cn, "sable$pre", desc, "oalgo$preImpl");
        InsnList il = w.instructions;
        LabelNode runImpl = new LabelNode();
        Object[] locals = entryLocals(cn, w);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/server/level/ServerLevel;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, runImpl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$oldPos", "L" + VEC3 + ";"));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(runImpl);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$preImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    // ------------------------------------------------------------------
    // 18. entity_rotations_and_riding.ServerEntityMixin: oalgo$isEmpty guard
    // ------------------------------------------------------------------
    static boolean patchServerEntRide(ClassNode cn) {
        if (hasField(cn, MARKER)) return false;
        String desc = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
        MethodNode w = renameToImpl(cn, "sable$beforeSendChanges", desc, "oalgo$beforeSendChangesImpl");
        InsnList il = w.instructions;
        LabelNode runImpl = new LabelNode();
        Object[] locals = entryLocals(cn, w);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/Entity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, runImpl));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(runImpl);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        emitLoadArgs(il, w);
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$beforeSendChangesImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean applyOne(String mode, ClassNode cn) {
        return switch (mode) {
            case "rapier_pipeline" -> patchRapierPipeline(cn);
            case "tracking_mtu" -> patchTrackingMtu(cn);
            case "conn_mixin" -> patchConnMixin(cn);
            case "conn_init1" -> patchConnInit1(cn);
            case "udp_client_handler" -> patchUdpClientHandler(cn);
            case "udp_activation" -> patchUdpNullGuardedClient(cn, "handle",
                "(Lfoundry/veil/api/network/handler/PacketContext;)V", "oalgo$handleImpl");
            case "udp_keepalive" -> patchUdpNullGuardedClient(cn, "handleClient",
                "(L" + LEVEL + ";)V", "oalgo$handleClientImpl");
            case "udp_encoder" -> patchUdpEncoder(cn);
            case "udp_server" -> patchUdpServer(cn);
            case "level_plot" -> patchLevelPlot(cn);
            case "sublevel_container" -> patchSubLevelContainer(cn);
            case "entity_getter" -> patchEntityGetter(cn);
            case "plot_scc" -> patchPlotScc(cn);
            case "line_outline" -> patchLineOutline(cn);
            case "aabb_outline" -> patchAabbOutline(cn);
            case "cluster_outline" -> patchClusterOutline(cn);
            case "big_outlines" -> patchBigOutlines(cn);
            case "track_outline" -> patchTrackOutline(cn);
            case "server_ent_stick" -> patchServerEntStick(cn);
            case "server_ent_ride" -> patchServerEntRide(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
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
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inPath)).accept(cn, ClassReader.EXPAND_FRAMES);
            if ("check".equals(action)) {
                boolean isPatched = "sublevel_container".equals(mode)
                    ? hasField(cn, MARKER) && hasMethod(cn, "oalgo$isEmptySelf", "()Z")
                    : "rapier_pipeline".equals(mode)
                    ? hasField(cn, MARKER) && hasField(cn, "oalgo$pendingConfig")
                    : hasField(cn, MARKER);
                if (!isPatched) {
                    System.out.println("PENDING " + mode + " " + cn.name);
                    pending++;
                }
            } else if ("apply".equals(action)) {
                if (applyOne(mode, cn)) {
                    verifyAndGetBytesLen(cn, outPath);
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


def compile_java_patcher(work_dir: Path, asm_dir: str | None) -> tuple[str, str, Path]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "PatchOptSable264.java"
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
    return java, f"{classes}{os.pathsep}{asm_cp}", classes


def process_jar(jar_path: Path, apply_mode: bool, java: str, cp: str, work_dir: Path) -> int:
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec_lines: list[str] = []
    rapier_tmp = work_dir / "sable_rapier.jar"
    rapier_out_map: dict[str, bytes] = {}
    outer_out_map: dict[str, bytes] = {}
    extracted_paths: list[tuple[str, str, str, Path, Path]] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        rapier_info = zf.getinfo(RAPIER_JIJ_ENTRY)
        if rapier_info.compress_type != zipfile.ZIP_STORED:
            raise RuntimeError(f"Expected ZIP_STORED for {RAPIER_JIJ_ENTRY}, got {rapier_info.compress_type}")
        rapier_tmp.write_bytes(zf.read(RAPIER_JIJ_ENTRY))

        with zipfile.ZipFile(rapier_tmp, "r") as rzf:
            for mode, jij, cls_entry in TARGETS:
                src_zip = rzf if jij else zf
                data = src_zip.read(cls_entry)
                safe = cls_entry.replace("/", "_").replace("$", "_D_")
                in_p = in_dir / safe
                out_p = out_dir / safe
                in_p.write_bytes(data)
                spec_lines.append(f"{mode}\t{in_p}\t{out_p}")
                extracted_paths.append((mode, jij, cls_entry, in_p, out_p))

    spec_file = work_dir / "spec.tsv"
    spec_file.write_text("\n".join(spec_lines) + "\n", encoding="utf-8")

    action = "apply" if apply_mode else "check"
    res = subprocess.run([java, "-cp", cp, "PatchOptSable264", action, str(spec_file)], capture_output=True, text=True)
    if res.stdout:
        print(res.stdout, end="")
    if res.stderr:
        print(res.stderr, end="", file=sys.stderr)

    if not apply_mode:
        return res.returncode

    if res.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={res.returncode})")

    for _mode, jij, cls_entry, _in_p, out_p in extracted_paths:
        if out_p.exists():
            data = out_p.read_bytes()
            if jij:
                rapier_out_map[cls_entry] = data
            else:
                outer_out_map[cls_entry] = data

    if not rapier_out_map and not outer_out_map:
        print(f"ALREADY_UP_TO_DATE {jar_path.name}")
        return 0

    if rapier_out_map:
        rewrite_jar_atomic(rapier_tmp, rapier_out_map)
        verify_zip_integrity(rapier_tmp)
        outer_out_map[RAPIER_JIJ_ENTRY] = rapier_tmp.read_bytes()

    before = sha256_file(jar_path)
    rewrite_jar_atomic(jar_path, outer_out_map)
    verify_zip_integrity(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zchk:
        ri = zchk.getinfo(RAPIER_JIJ_ENTRY)
        if ri.compress_type != zipfile.ZIP_STORED:
            raise RuntimeError(f"Lost ZIP_STORED on {RAPIER_JIJ_ENTRY}!")
    after = sha256_file(jar_path)
    print(f"REWRITTEN {jar_path.name} sha256 {before[:16]} -> {after[:16]} (entries={len(outer_out_map)}, rapier={len(rapier_out_map)})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="OW2 ASM optimizer/bugfix patcher for sable-neoforge-26.4-2.0.7.jar")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    grp.add_argument("--apply", action="store_true", help="Apply patches atomically")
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
        with tempfile.TemporaryDirectory(prefix="patch_opt_sable_") as td:
            work_dir = Path(td)
            java, cp, _ = compile_java_patcher(work_dir, args.asm_dir)
            worst_rc = 0
            for j in jars:
                sub = work_dir / f"job_{jars.index(j)}"
                sub.mkdir(parents=True, exist_ok=True)
                rc = process_jar(j, args.apply, java, cp, sub)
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
