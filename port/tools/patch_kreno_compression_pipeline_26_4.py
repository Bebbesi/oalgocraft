#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for kreno-neoforge-26.4-26.3.2.jar.

Fixes multiplayer join disconnects during MC 26.4 Login -> Configuration transition:
  1. `IllegalStateException: Uncompressed size 27 is less than threshold 256`
     at `one.pkg.kreno.shared.network.compression.MinecraftCompressDecoder.decode`
  2. `IOException: Packet configuration/serverbound/minecraft:client_information was larger
     than I expected, found 15 bytes extra`

Root cause:
  In MC 26.4 (`ServerLoginPacketListenerImpl.handleLoginAcknowledgement`), the server calls
  `Connection.setupCompression(threshold, validate)` right after the terminal packet
  `ServerboundLoginAcknowledgedPacket` replaces Netty handler `"decoder"` with
  `"inbound_config"` and `"encoder"` with `"outbound_config"`.
  Vanilla MC 26.4 (`Connection.setupInboundCompression` / `setupOutboundCompression`)
  inserts `"decompress"` via `addAfter("splitter", "decompress", ...)` and `"compress"`
  via `addAfter("prepender", "compress", ...)`.
  KryptonReno's `one.pkg.kreno.mixin.network.pipeline.compression.ConnectionMixin` still
  checks `pipeline.get("decoder") != null` / `pipeline.get("encoder") != null` (both null
  in MC 26.4) and falls back to `addFirst("decompress", ...)` (BEFORE `splitter`!) and
  `addLast("compress", ...)` (AFTER `packet_handler`!), corrupting packet framing.

  Additionally, `MinecraftCompressDecoder.decode` throws `IllegalStateException` when
  `claimedUncompressedSize == 0` and `actualUncompressedSize >= threshold`, which is stricter
  than vanilla MC 26.4 `CompressionDecoder`.

Fix:
  - `ConnectionMixin.setCompressionThreshold`: replaces `"decoder"` -> `"splitter"`,
    `"encoder"` -> `"prepender"`, and `ChannelPipeline.addBefore` -> `addAfter` (matching
    vanilla MC 26.4 `Connection.setupInboundCompression` / `setupOutboundCompression`).
  - `MinecraftCompressDecoder.decode`: bypasses the overly strict `Preconditions.checkState`
    on `claimedUncompressedSize == 0` (pops the 4 arguments instead of throwing) while
    preserving validation for compressed packets (`claimedUncompressedSize > 0`).

Usage:
  python port/tools/patch_kreno_compression_pipeline_26_4.py --check <jar_path>
  python port/tools/patch_kreno_compression_pipeline_26_4.py --apply <jar_path>
  python port/tools/patch_kreno_compression_pipeline_26_4.py --self-test <jar_path>
"""
from __future__ import annotations

import argparse
import shutil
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

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "one/pkg/kreno/mixin/network/pipeline/compression/ConnectionMixin.class",
    "one/pkg/kreno/shared/network/compression/MinecraftCompressDecoder.class",
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchKrenoCompressionPipeline26_4 {
    static final String MARKER_CONN = "oalgo$KrenoCompressionPipeline26_4";
    static final String MARKER_DEC = "oalgo$KrenoCompressDecoder26_4";

    static final String CONN_CLS = "one/pkg/kreno/mixin/network/pipeline/compression/ConnectionMixin";
    static final String CONN_METHOD = "setCompressionThreshold";
    static final String CONN_DESC = "(IZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    static final String DEC_CLS = "one/pkg/kreno/shared/network/compression/MinecraftCompressDecoder";
    static final String DEC_METHOD = "decode";
    static final String DEC_DESC = "(Lio/netty/channel/ChannelHandlerContext;Lio/netty/buffer/ByteBuf;Ljava/util/List;)V";

    static final String PIPELINE_CLS = "io/netty/channel/ChannelPipeline";
    static final String ADD_DESC = "(Ljava/lang/String;Ljava/lang/String;Lio/netty/channel/ChannelHandler;)Lio/netty/channel/ChannelPipeline;";
    static final String UNCOMP_MSG = "Actual uncompressed size %s is greater than threshold %s";

    static final String[] TARGETS = {
        CONN_CLS + ".class",
        DEC_CLS + ".class"
    };

    static void addMarker(ClassNode cn, String name) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            name, "Z", null, Boolean.TRUE));
    }

    static boolean hasMarker(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean isAddMethod(AbstractInsnNode n, String methodName) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEINTERFACE
            && PIPELINE_CLS.equals(m.owner)
            && methodName.equals(m.name)
            && ADD_DESC.equals(m.desc);
    }

    static boolean isCheckState(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKESTATIC
            && "com/google/common/base/Preconditions".equals(m.owner)
            && "checkState".equals(m.name)
            && "(ZLjava/lang/String;II)V".equals(m.desc);
    }

    static AbstractInsnNode findUncompZeroCheckState(MethodNode mn) {
        int found = 0;
        AbstractInsnNode target = null;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof LdcInsnNode ldc && UNCOMP_MSG.equals(ldc.cst)) {
                for (int j = i + 1; j < Math.min(arr.length, i + 8); j++) {
                    if (isCheckState(arr[j])) {
                        found++;
                        target = arr[j];
                        break;
                    }
                }
            }
        }
        if (found > 1) {
            throw new IllegalStateException("Expected <=1 zero-size checkState in decode, got " + found);
        }
        return target;
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(vn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean checkConn(ClassNode cn) {
        if (!hasMarker(cn, MARKER_CONN)) return false;
        MethodNode mn = reqMethod(cn, CONN_METHOD, CONN_DESC);
        int splitter = 0, prepender = 0, addAfter = 0, addBefore = 0, decoder = 0, encoder = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("splitter".equals(ldc.cst)) splitter++;
                else if ("prepender".equals(ldc.cst)) prepender++;
                else if ("decoder".equals(ldc.cst)) decoder++;
                else if ("encoder".equals(ldc.cst)) encoder++;
            } else if (isAddMethod(n, "addAfter")) {
                addAfter++;
            } else if (isAddMethod(n, "addBefore")) {
                addBefore++;
            }
        }
        return splitter == 2 && prepender == 2 && addAfter == 2 && addBefore == 0 && decoder == 0 && encoder == 0;
    }

    static byte[] patchConn(String rel, byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn, MARKER_CONN)) {
            if (checkConn(cn)) return null;
            throw new IllegalStateException("Marker present in " + rel + " but bytecode state unexpected");
        }
        MethodNode mn = reqMethod(cn, CONN_METHOD, CONN_DESC);
        int decCount = 0, encCount = 0, addBeforeCount = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("decoder".equals(ldc.cst)) {
                    ldc.cst = "splitter";
                    decCount++;
                } else if ("encoder".equals(ldc.cst)) {
                    ldc.cst = "prepender";
                    encCount++;
                }
            } else if (isAddMethod(n, "addBefore")) {
                ((MethodInsnNode) n).name = "addAfter";
                addBeforeCount++;
            }
        }
        if (decCount != 2 || encCount != 2 || addBeforeCount != 2) {
            throw new IllegalStateException(
                "Unexpected instruction counts in ConnectionMixin: decoder=" + decCount
                + " encoder=" + encCount + " addBefore=" + addBeforeCount);
        }
        addMarker(cn, MARKER_CONN);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, rel);
        return out;
    }

    static boolean checkDec(ClassNode cn) {
        if (!hasMarker(cn, MARKER_DEC)) return false;
        MethodNode mn = reqMethod(cn, DEC_METHOD, DEC_DESC);
        return findUncompZeroCheckState(mn) == null;
    }

    static byte[] patchDec(String rel, byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn, MARKER_DEC)) {
            if (checkDec(cn)) return null;
            throw new IllegalStateException("Marker present in " + rel + " but bytecode state unexpected");
        }
        MethodNode mn = reqMethod(cn, DEC_METHOD, DEC_DESC);
        AbstractInsnNode target = findUncompZeroCheckState(mn);
        if (target == null) {
            throw new IllegalStateException("Expected 1 zero-size Preconditions.checkState in " + rel);
        }
        // checkState(boolean, String, int, int) consumes 4 single-slot values
        InsnList pops = new InsnList();
        pops.add(new InsnNode(Opcodes.POP));
        pops.add(new InsnNode(Opcodes.POP));
        pops.add(new InsnNode(Opcodes.POP));
        pops.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(target, pops);
        mn.instructions.remove(target);

        addMarker(cn, MARKER_DEC);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, rel);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        if ("check".equals(mode)) {
            int ok = 0;
            for (String rel : TARGETS) {
                Path p = inDir.resolve(rel);
                if (!Files.exists(p)) {
                    throw new IllegalStateException("Missing class entry: " + rel);
                }
                ClassNode cn = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
                boolean passed = rel.equals(CONN_CLS + ".class") ? checkConn(cn) : checkDec(cn);
                if (passed) ok++;
            }
            if (ok == TARGETS.length) {
                System.out.println("CHECK_OK " + ok + "/" + TARGETS.length);
            } else {
                System.out.println("CHECK_PENDING " + ok + "/" + TARGETS.length);
                System.exit(1);
            }
            return;
        }
        int modified = 0;
        for (String rel : TARGETS) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing class entry: " + rel);
            }
            byte[] raw = Files.readAllBytes(p);
            byte[] out = rel.equals(CONN_CLS + ".class") ? patchConn(rel, raw) : patchDec(rel, raw);
            if (out != null) {
                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, out);
                modified++;
            }
        }
        System.out.println("PATCHED=" + modified);
    }
}
"""


def _run_java_helper(
    mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None = None
) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchKrenoCompressionPipeline26_4.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchKrenoCompressionPipeline26_4", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class in {jar_path.name}: {rel}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="kreno_comp_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode == 0 and "CHECK_OK" in msg:
            return True, msg
        if res.returncode == 1 and "CHECK_PENDING" in msg:
            return False, msg
        raise RuntimeError(f"Check failed (rc={res.returncode}): {msg}")


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nio = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nio.compress_type = (
                    zipfile.ZIP_STORED if zi.filename.endswith(".jar") else zi.compress_type
                )
                nio.external_attr = zi.external_attr
                zout.writestr(nio, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="kreno_comp_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        if not replacements:
            return "ALREADY_PATCHED", msg
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"classes={len(replacements)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="kreno_comp_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=Path, help="Path to kreno-neoforge-26.4-26.3.2.jar")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM jars")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar, args.asm_dir)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar, args.asm_dir)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
