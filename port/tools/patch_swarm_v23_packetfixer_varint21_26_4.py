#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for PacketFixer Varint21FrameDecoderMixin (#2662).

Fixes P0 multiplayer disconnect:
  io.netty.handler.codec.CorruptedFrameException: length wider than 21-bit
    at net.minecraft.network.Varint21FrameDecoder.copyVarint(...)

Root cause in PerfUtils-Suite-26.4.jar (dev.tonimatas.packetfixer.mixins.Varint21FrameDecoderMixin):
- packetfixer$newSize() returned `VarInt.getByteSize(in.readableBytes()) + 2`.
  When a >2 MiB play packet (4-byte VarInt length header) arrives fragmented across
  TCP segments where the initial readable chunk is <= 127 bytes, getByteSize() + 2
  evaluates to 3, causing copyVarint() to reject the 4-byte VarInt header.
- packetfixer$checkSize() also allocated a brand-new Unpooled.directBuffer(...) on
  every single decode() call without releasing the previous helperBuf, leaking direct
  memory on every packet.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL):
- packetfixer$newSize() -> returns 5 (VarInt.MAX_VARINT_SIZE, supports full 32-bit VarInt).
- packetfixer$checkSize() -> ensures helperBuf != null && helperBuf.capacity() >= 5,
  releasing any undersized buffer once and allocating Unpooled.directBuffer(5).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\PerfUtils-Suite-26.4.jar")
TARGET_CLASS = "dev/tonimatas/packetfixer/mixins/Varint21FrameDecoderMixin.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchPacketFixerVarint21 {
    private static final String OWNER = "dev/tonimatas/packetfixer/mixins/Varint21FrameDecoderMixin";
    private static final String CHECK_NAME = "packetfixer$checkSize";
    private static final String CHECK_DESC =
        "(Lio/netty/channel/ChannelHandlerContext;Lio/netty/buffer/ByteBuf;Ljava/util/List;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
    private static final String NEW_SIZE_NAME = "packetfixer$newSize";
    private static final String NEW_SIZE_DESC =
        "(ILio/netty/buffer/ByteBuf;Lio/netty/buffer/ByteBuf;)I";

    private static boolean isPatchedNewSize(MethodNode mn) {
        int realCount = 0;
        AbstractInsnNode first = null;
        AbstractInsnNode second = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i.getOpcode() < 0) continue;
            realCount++;
            if (realCount == 1) first = i;
            else if (realCount == 2) second = i;
        }
        return realCount == 2
            && first != null && first.getOpcode() == Opcodes.ICONST_5
            && second != null && second.getOpcode() == Opcodes.IRETURN;
    }

    private static boolean isPatchedCheckSize(MethodNode mn) {
        boolean hasCapacity = false;
        boolean hasRelease = false;
        boolean hasDirect5 = false;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi) {
                if ("io/netty/buffer/ByteBuf".equals(mi.owner) && "capacity".equals(mi.name) && "()I".equals(mi.desc)) {
                    hasCapacity = true;
                }
                if ("io/netty/buffer/ByteBuf".equals(mi.owner) && "release".equals(mi.name) && "()Z".equals(mi.desc)) {
                    hasRelease = true;
                }
                if ("io/netty/buffer/Unpooled".equals(mi.owner) && "directBuffer".equals(mi.name) && "(I)Lio/netty/buffer/ByteBuf;".equals(mi.desc)) {
                    AbstractInsnNode prev = i.getPrevious();
                    if (prev != null && prev.getOpcode() == Opcodes.ICONST_5) {
                        hasDirect5 = true;
                    }
                }
            }
        }
        return hasCapacity && hasRelease && hasDirect5;
    }

    private static boolean isOriginalVarIntPattern(MethodNode mn) {
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi
                    && "net/minecraft/network/VarInt".equals(mi.owner)
                    && "getByteSize".equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode checkMn = null;
        MethodNode sizeMn = null;
        for (MethodNode mn : cn.methods) {
            if (CHECK_NAME.equals(mn.name) && CHECK_DESC.equals(mn.desc)) checkMn = mn;
            if (NEW_SIZE_NAME.equals(mn.name) && NEW_SIZE_DESC.equals(mn.desc)) sizeMn = mn;
        }
        if (checkMn == null || sizeMn == null) {
            System.err.println("MISSING_METHODS check=" + (checkMn != null) + " size=" + (sizeMn != null));
            System.exit(2);
        }

        boolean pCheck = isPatchedCheckSize(checkMn);
        boolean pSize = isPatchedNewSize(sizeMn);
        boolean oCheck = isOriginalVarIntPattern(checkMn);
        boolean oSize = isOriginalVarIntPattern(sizeMn);

        if (!pCheck && !oCheck) {
            System.err.println("UNRECOGNIZED_CHECK_METHOD");
            System.exit(2);
        }
        if (!pSize && !oSize) {
            System.err.println("UNRECOGNIZED_SIZE_METHOD");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (pCheck && pSize) {
                System.out.println("ALREADY_PATCHED Varint21FrameDecoderMixin");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH check=" + (!pCheck) + " size=" + (!pSize));
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (pCheck && pSize) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED Varint21FrameDecoderMixin");
                System.exit(0);
            }

            // 1. Rewrite packetfixer$newSize -> return 5;
            sizeMn.instructions.clear();
            if (sizeMn.tryCatchBlocks != null) sizeMn.tryCatchBlocks.clear();
            if (sizeMn.localVariables != null) sizeMn.localVariables.clear();
            sizeMn.instructions.add(new InsnNode(Opcodes.ICONST_5));
            sizeMn.instructions.add(new InsnNode(Opcodes.IRETURN));

            // 2. Rewrite packetfixer$checkSize -> ensure helperBuf != null && helperBuf.capacity() >= 5
            checkMn.instructions.clear();
            if (checkMn.tryCatchBlocks != null) checkMn.tryCatchBlocks.clear();
            if (checkMn.localVariables != null) checkMn.localVariables.clear();

            LabelNode lblAlloc = new LabelNode();
            LabelNode lblDone = new LabelNode();
            Object[] locals6 = new Object[] {
                OWNER,
                "io/netty/channel/ChannelHandlerContext",
                "io/netty/buffer/ByteBuf",
                "java/util/List",
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
                "io/netty/buffer/ByteBuf"
            };

            InsnList il = checkMn.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "helperBuf", "Lio/netty/buffer/ByteBuf;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lblAlloc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/netty/buffer/ByteBuf", "capacity", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lblDone));
            // buf != null && buf.capacity() < 5 -> release old buf
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/netty/buffer/ByteBuf", "release", "()Z", false));
            il.add(new InsnNode(Opcodes.POP));
            // lblAlloc: allocate Unpooled.directBuffer(5)
            il.add(lblAlloc);
            il.add(new FrameNode(Opcodes.F_FULL, locals6.length, locals6, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/netty/buffer/Unpooled", "directBuffer", "(I)Lio/netty/buffer/ByteBuf;", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "helperBuf", "Lio/netty/buffer/ByteBuf;"));
            // lblDone: return
            il.add(lblDone);
            il.add(new FrameNode(Opcodes.F_FULL, locals6.length, locals6, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED Varint21FrameDecoderMixin");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="pf_varint21_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchPacketFixerVarint21.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchPacketFixerVarint21", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
