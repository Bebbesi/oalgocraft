#!/usr/bin/env python3
"""Log Forensics Batch A (DRK-04, P2): DistantHorizons disconnect NPE & queue timeout fix.

Target JAR: DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
Target classes (4 classes; preserves all patch_w6_dh_shutdown_26_4.py invariants):
  1. com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayloadReceiver.class
     decodeDataSource(FullDataPayload): replaces Objects.requireNonNull(...) NPE with a
     debug log + `return null` when the buffer is absent (e.g., cleared by close() on
     disconnect or expired from the 30s cache).
  2. com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue.class
     - handleNetResponse(...): if decodeDataSource() returns null, quietly cancels
       `requestTask.future.cancel(false)` and returns (prevents follow-up NPE ERROR).
     - lambda$startClosingAsync$0(boolean): also treats `networkState.oalgo$closed` as closed
       (in addition to `networkState.getSession().isClosed()`), because NetworkSession.close()
       does not populate closeReason on client disconnect. Caps drain at 50ms and logs DEBUG
       instead of the false 205-211ms timeout WARN.
  3. com/seibel/distanthorizons/core/level/DhClientLevel.class
     lambda$registerNetworkHandlers$0(FullDataPartialUpdateMessage): returns early if
     decodeDataSource() returns null.
  4. com/seibel/distanthorizons/core/multiplayer/client/ClientNetworkState.class
     Adds `public volatile boolean oalgo$closed` and sets it to `true` at the start of close()
     (before clearing FullDataPayloadReceiver.buffersById).

Uses ClassReader.EXPAND_FRAMES + ClassWriter(0) (no COMPUTE_FRAMES), explicit F_FULL frames,
CheckClassAdapter + BasicVerifier, atomic JAR rewrite, and testzip() verification.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

TARGET_JAR_NAME = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"
CLS_RECEIVER = "com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayloadReceiver.class"
CLS_QUEUE = "com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue.class"
CLS_LEVEL = "com/seibel/distanthorizons/core/level/DhClientLevel.class"
CLS_CNS = "com/seibel/distanthorizons/core/multiplayer/client/ClientNetworkState.class"
TARGET_CLASSES = (CLS_RECEIVER, CLS_QUEUE, CLS_LEVEL, CLS_CNS)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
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
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class LogfixADhDisconnectPatcher {
    static final String RECEIVER = "com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayloadReceiver";
    static final String QUEUE = "com/seibel/distanthorizons/core/multiplayer/client/AbstractFullDataNetworkRequestQueue";
    static final String TASK = QUEUE + "$NetRequestTask";
    static final String LEVEL = "com/seibel/distanthorizons/core/level/DhClientLevel";
    static final String CNS = "com/seibel/distanthorizons/core/multiplayer/client/ClientNetworkState";
    static final String PAYLOAD = "com/seibel/distanthorizons/core/multiplayer/fullData/FullDataPayload";
    static final String DTO = "com/seibel/distanthorizons/core/sql/dto/FullDataSourceV2DTO";
    static final String RESP = "com/seibel/distanthorizons/core/network/messages/fullData/FullDataSourceResponseMessage";
    static final String PARTIAL = "com/seibel/distanthorizons/core/network/messages/fullData/FullDataPartialUpdateMessage";
    static final String LOGGER = "com/seibel/distanthorizons/core/logging/DhLogger";
    static final String NET_SESSION = "com/seibel/distanthorizons/core/network/session/NetworkSession";
    static final String CF = "java/util/concurrent/CompletableFuture";
    static final String STOPWATCH = "com/google/common/base/Stopwatch";
    static final String CLOSED_FIELD = "oalgo$closed";
    static final String MARKER_RECV = "oalgo$logfixNullBufferGuard";
    static final String MARKER_Q = "oalgo$logfixDhDisconnectQueue";
    static final String MARKER_LVL = "oalgo$logfixNullDtoGuard";

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : cn.methods) {
            new Analyzer<BasicValue>(new BasicVerifier()).analyze(cn.name, m);
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    private static byte[] patchReceiver(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_RECV, "Z")) return null;

        MethodNode mn = reqMethod(cn, "decodeDataSource", "(L" + PAYLOAD + ";)L" + DTO + ";");
        VarInsnNode a2 = null;
        LdcInsnNode ldc = null;
        MethodInsnNode reqNonNull = null;
        InsnNode pop = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof LdcInsnNode l && l.cst instanceof String s
                    && s.contains("Unable to get a complete buffer")
                    && n2 instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/Objects".equals(m.owner)
                    && "requireNonNull".equals(m.name)
                    && "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;".equals(m.desc)
                    && n3 instanceof InsnNode p && p.getOpcode() == Opcodes.POP) {
                    a2 = v;
                    ldc = l;
                    reqNonNull = m;
                    pop = p;
                    break;
                }
            }
        }
        if (a2 == null) {
            throw new IllegalStateException("Objects.requireNonNull anchor not found in decodeDataSource");
        }

        LabelNode lPresent = new LabelNode();
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new JumpInsnNode(Opcodes.IFNONNULL, lPresent));
        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, RECEIVER, "LOGGER", "L" + LOGGER + ";"));
        rep.add(new LdcInsnNode("Unable to get a complete buffer for a received payload (likely closing). Skipping."));
        rep.add(new InsnNode(Opcodes.ICONST_0));
        rep.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        rep.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, LOGGER, "debug",
            "(Ljava/lang/String;[Ljava/lang/Object;)V", false
        ));
        rep.add(new InsnNode(Opcodes.ACONST_NULL));
        rep.add(new InsnNode(Opcodes.ARETURN));
        rep.add(lPresent);
        rep.add(new FrameNode(
            Opcodes.F_NEW, 3,
            new Object[] { RECEIVER, PAYLOAD, "io/netty/buffer/CompositeByteBuf" },
            0, new Object[0]
        ));
        mn.instructions.insertBefore(a2, rep);
        mn.instructions.remove(a2);
        mn.instructions.remove(ldc);
        mn.instructions.remove(reqNonNull);
        mn.instructions.remove(pop);
        if (mn.maxStack < 4) mn.maxStack = 4;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER_RECV, "Z", null, Boolean.TRUE
        ));
        return writeAndVerify(cn);
    }

    private static byte[] patchCns(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, CLOSED_FIELD, "Z")) return null;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_VOLATILE,
            CLOSED_FIELD, "Z", null, null
        ));
        MethodNode close = reqMethod(cn, "close", "()V");
        InsnList setClosed = new InsnList();
        setClosed.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setClosed.add(new InsnNode(Opcodes.ICONST_1));
        setClosed.add(new FieldInsnNode(Opcodes.PUTFIELD, CNS, CLOSED_FIELD, "Z"));
        close.instructions.insert(setClosed);
        if (close.maxStack < 2) close.maxStack = 2;
        return writeAndVerify(cn);
    }

    private static byte[] patchQueue(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_Q, "Z")) return null;

        // 1. handleNetResponse: null-check decodeDataSource() result
        MethodNode handle = reqMethod(
            cn, "handleNetResponse",
            "(L" + TASK + ";L" + RESP + ";Ljava/lang/Throwable;)V"
        );
        VarInsnNode dtoStore = null;
        for (AbstractInsnNode n = handle.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && RECEIVER.equals(m.owner)
                && "decodeDataSource".equals(m.name)
                && ("(L" + PAYLOAD + ";)L" + DTO + ";").equals(m.desc)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 4) {
                    dtoStore = v;
                    break;
                }
            }
        }
        if (dtoStore == null) {
            throw new IllegalStateException("decodeDataSource astore_4 anchor not found in handleNetResponse");
        }
        LabelNode lDtoOk = new LabelNode();
        InsnList nullGuard = new InsnList();
        nullGuard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        nullGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, lDtoOk));
        nullGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nullGuard.add(new FieldInsnNode(Opcodes.GETFIELD, TASK, "future", "L" + CF + ";"));
        nullGuard.add(new InsnNode(Opcodes.ICONST_0));
        nullGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CF, "cancel", "(Z)Z", false));
        nullGuard.add(new InsnNode(Opcodes.POP));
        nullGuard.add(new InsnNode(Opcodes.RETURN));
        nullGuard.add(lDtoOk);
        nullGuard.add(new FrameNode(
            Opcodes.F_NEW, 5,
            new Object[] { QUEUE, TASK, RESP, "java/lang/Throwable", DTO },
            0, new Object[0]
        ));
        handle.instructions.insert(dtoStore, nullGuard);
        if (handle.maxStack < 3) handle.maxStack = 3;

        // 2. lambda$startClosingAsync$0(boolean): also treat networkState.oalgo$closed as closed.
        // Preserves existing NetworkSession.isClosed() call (w6 DH shutdown check invariant).
        MethodNode closeLam = reqMethod(cn, "lambda$startClosingAsync$0", "(Z)V");
        VarInsnNode closedStore = null;
        JumpInsnNode recheckIfne = null;
        for (AbstractInsnNode n = closeLam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (closedStore == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && v.var == 3) {
                closedStore = v;
            }
            if (n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && NET_SESSION.equals(m.owner)
                && "isClosed".equals(m.name)
                && "()Z".equals(m.desc)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    recheckIfne = j;
                }
            }
        }
        if (closedStore == null || recheckIfne == null) {
            throw new IllegalStateException("Anchors not found in lambda$startClosingAsync$0 (closedStore=" + closedStore + ", recheckIfne=" + recheckIfne + ")");
        }

        // Right after istore_3 (initial sessionClosed):
        // if (this.networkState != null && this.networkState.oalgo$closed) sessionClosed = true;
        LabelNode lAfterInit = new LabelNode();
        InsnList initCheck = new InsnList();
        initCheck.add(new VarInsnNode(Opcodes.ILOAD, 3));
        initCheck.add(new JumpInsnNode(Opcodes.IFNE, lAfterInit));
        initCheck.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initCheck.add(new FieldInsnNode(Opcodes.GETFIELD, QUEUE, "networkState", "L" + CNS + ";"));
        initCheck.add(new JumpInsnNode(Opcodes.IFNULL, lAfterInit));
        initCheck.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initCheck.add(new FieldInsnNode(Opcodes.GETFIELD, QUEUE, "networkState", "L" + CNS + ";"));
        initCheck.add(new FieldInsnNode(Opcodes.GETFIELD, CNS, CLOSED_FIELD, "Z"));
        initCheck.add(new JumpInsnNode(Opcodes.IFEQ, lAfterInit));
        initCheck.add(new InsnNode(Opcodes.ICONST_1));
        initCheck.add(new VarInsnNode(Opcodes.ISTORE, 3));
        initCheck.add(lAfterInit);
        initCheck.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] { QUEUE, Opcodes.INTEGER, STOPWATCH, Opcodes.INTEGER },
            0, new Object[0]
        ));
        closeLam.instructions.insert(closedStore, initCheck);

        // Also at recheck right after `isClosed() -> ifne lLogDebug`:
        // if (this.networkState.oalgo$closed) goto lLogDebug;
        // (No extra FrameNode needed — falls straight into existing lRecheckDone frame.)
        InsnList recheckAdd = new InsnList();
        recheckAdd.add(new VarInsnNode(Opcodes.ALOAD, 0));
        recheckAdd.add(new FieldInsnNode(Opcodes.GETFIELD, QUEUE, "networkState", "L" + CNS + ";"));
        recheckAdd.add(new FieldInsnNode(Opcodes.GETFIELD, CNS, CLOSED_FIELD, "Z"));
        recheckAdd.add(new JumpInsnNode(Opcodes.IFNE, recheckIfne.label));
        closeLam.instructions.insert(recheckIfne, recheckAdd);
        if (closeLam.maxStack < 3) closeLam.maxStack = 3;

        // Sanity-check w6 DH shutdown invariants remain intact
        reqMethod(cn, "oalgo$sleepBrief", "()V");
        reqMethod(cn, "oalgo$shouldApplyToChildren", "(L" + QUEUE + ";J)Z");

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER_Q, "Z", null, Boolean.TRUE
        ));
        return writeAndVerify(cn);
    }

    private static byte[] patchLevel(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_LVL, "Z")) return null;

        MethodNode mn = reqMethod(cn, "lambda$registerNetworkHandlers$0", "(L" + PARTIAL + ";)V");
        VarInsnNode dtoStore = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && RECEIVER.equals(m.owner)
                && "decodeDataSource".equals(m.name)
                && ("(L" + PAYLOAD + ";)L" + DTO + ";").equals(m.desc)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 3) {
                    dtoStore = v;
                    break;
                }
            }
        }
        if (dtoStore == null) {
            throw new IllegalStateException("decodeDataSource astore_3 anchor not found in DhClientLevel");
        }
        LabelNode lDtoOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lDtoOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lDtoOk);
        guard.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] { LEVEL, PARTIAL, Opcodes.INTEGER, DTO },
            0, new Object[0]
        ));
        mn.instructions.insert(dtoStore, guard);

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER_LVL, "Z", null, Boolean.TRUE
        ));
        return writeAndVerify(cn);
    }

    private static boolean isPatched(Path inDir) throws Exception {
        ClassNode r = new ClassNode();
        new ClassReader(Files.readAllBytes(inDir.resolve("recv.class"))).accept(r, ClassReader.SKIP_CODE);
        ClassNode c = new ClassNode();
        new ClassReader(Files.readAllBytes(inDir.resolve("cns.class"))).accept(c, ClassReader.SKIP_CODE);
        ClassNode q = new ClassNode();
        new ClassReader(Files.readAllBytes(inDir.resolve("queue.class"))).accept(q, ClassReader.SKIP_CODE);
        ClassNode l = new ClassNode();
        new ClassReader(Files.readAllBytes(inDir.resolve("level.class"))).accept(l, ClassReader.SKIP_CODE);
        return hasField(r, MARKER_RECV, "Z")
            && hasField(c, CLOSED_FIELD, "Z")
            && hasField(q, MARKER_Q, "Z")
            && hasField(l, MARKER_LVL, "Z");
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        byte[] rRaw = Files.readAllBytes(inDir.resolve("recv.class"));
        byte[] cRaw = Files.readAllBytes(inDir.resolve("cns.class"));
        byte[] qRaw = Files.readAllBytes(inDir.resolve("queue.class"));
        byte[] lRaw = Files.readAllBytes(inDir.resolve("level.class"));

        if ("check".equals(mode)) {
            if (isPatched(inDir)) {
                verify(rRaw);
                verify(cRaw);
                verify(qRaw);
                verify(lRaw);
                System.out.println("OK DH disconnect null-buffer & closed-state guards present (4/4)");
                return;
            }
            System.out.println("UNPATCHED DH disconnect guards missing");
            System.exit(1);
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        int changed = 0;
        byte[] rOut = patchReceiver(rRaw);
        if (rOut != null) { Files.write(outDir.resolve("recv.class"), rOut); changed++; }
        byte[] cOut = patchCns(cRaw);
        if (cOut != null) { Files.write(outDir.resolve("cns.class"), cOut); changed++; }
        byte[] qOut = patchQueue(qRaw);
        if (qOut != null) { Files.write(outDir.resolve("queue.class"), qOut); changed++; }
        byte[] lOut = patchLevel(lRaw);
        if (lOut != null) { Files.write(outDir.resolve("level.class"), lOut); changed++; }
        System.out.println(changed == 0 ? "ALREADY_PATCHED" : ("PATCHED classes=" + changed));
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tool(tool: str) -> str:
    jdk25 = Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin") / f"{tool}.exe"
    if jdk25.is_file():
        return str(jdk25)
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError(f"Java tool not found: {tool}")


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    if asm_dir:
        d = Path(asm_dir)
        return [next(d.glob(f"{n}-*.jar")) for n in needed]
    gradle_asm = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_asm.is_dir():
        versions = sorted(
            {p.name for p in (gradle_asm / "asm").iterdir() if p.is_dir()},
            key=lambda v: tuple(int(x) for x in v.split(".") if x.isdigit()),
            reverse=True,
        )
        for ver in versions:
            picks = []
            for mod in needed:
                matches = sorted((gradle_asm / mod / ver).glob(f"*/{mod}-{ver}.jar"))
                if matches:
                    picks.append(matches[0])
            if len(picks) == len(needed):
                return picks
    raise RuntimeError("OW2 ASM 9.x jars not found; pass --asm-dir")


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"DUPLICATE_ENTRIES: {jar_path.name}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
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
                out_info.extra = b"" if info.filename in replacements else info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


MAPPING = {
    "recv.class": CLS_RECEIVER,
    "cns.class": CLS_CNS,
    "queue.class": CLS_QUEUE,
    "level.class": CLS_LEVEL,
}


def _run_java_helper(mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None) -> subprocess.CompletedProcess[str]:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = wd / "LogfixADhDisconnectPatcher.java"
    cls = wd / "LogfixADhDisconnectPatcher.class"
    if not cls.exists():
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([find_java_tool("javac"), "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}{comp.stderr}")
    return subprocess.run(
        [find_java_tool("java"), "-cp", str(wd) + os.pathsep + cp, "LogfixADhDisconnectPatcher", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    in_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for short, entry in MAPPING.items():
            if entry not in names:
                raise RuntimeError(f"Missing {entry} in {jar_path.name}")
            (in_dir / short).write_bytes(zf.read(entry))


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="logfix_a_dh_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        return res.returncode == 0, (res.stdout + res.stderr).strip()


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="logfix_a_dh_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements = {
            entry: (out_dir / short).read_bytes()
            for short, entry in MAPPING.items()
            if (out_dir / short).exists()
        }
        if not replacements:
            return "ALREADY_PATCHED", msg
        rewrite_jar_atomic(jar_path, replacements)
        return "PATCHED", msg


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="logfix_a_dh_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r2, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST {TARGET_JAR_NAME}: r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok):
            sys.exit(1)


def resolve_jar(jar_arg: Path | None, target_pos: Path | None) -> Path:
    p = jar_arg or target_pos
    if p is None:
        raise RuntimeError(f"Specify --jar <path> or positional path to {TARGET_JAR_NAME}")
    if p.is_dir():
        p = p / TARGET_JAR_NAME
    if not p.is_file():
        raise RuntimeError(f"JAR not found: {p}")
    return p


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("target", nargs="?", type=Path, default=None)
    ap.add_argument("--asm-dir", default=None)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar = resolve_jar(args.jar, args.target)
    if args.self_test:
        self_test(jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(jar, args.asm_dir)
        print(f"CHECK {jar.name}: {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(jar, args.asm_dir)
    print(f"APPLY {jar.name}: {st} ({msg}) sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
