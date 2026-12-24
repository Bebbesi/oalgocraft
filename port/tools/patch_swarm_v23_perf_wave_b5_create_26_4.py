#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave B5 performance patcher for Create-Suite-26.4.jar (#3148):
1. FactoryPanelScreen & FactoryPanelScreenMixin:
   - Replaces both List.parallelStream() callsites with List.stream() (eliminates ForkJoinPool
     contention on client GUI recipe lookups; zero StackMapTable changes).
2. net/pinkcats/createlazytick/Channel/ClockSyncPacket &
   net/pinkcats/createlazytick/helper/NetworkSyncHelper#createLazyTick$syncPacketData (~17.8 MB):
   - Widens ClockSyncPacket.PENDING_REQUESTS to public static final.
   - Adds O(1) empty-map fast-path at start of ClockSyncPacket.takePendingRequest(String, BlockPos)
     before allocating RequestTarget + BlockPos.immutable().
   - Adds O(1) empty-map fast-path in NetworkSyncHelper.createLazyTick$syncPacketData(...) right
     after the null/isClientSide check, skipping level.dimension().identifier().toString() String
     allocations on every ticking Create smart block entity when 0 clock-sync requests are pending.

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + exact FrameNodes;
preserves ZIP_STORED on META-INF/jarjar/*.jar entries; atomic rewrite.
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

TARGET_FPS = "com/simibubi/create/content/logistics/factoryBoard/FactoryPanelScreen.class"
TARGET_FPS_MIXIN = "net/liukrast/eg/mixin/FactoryPanelScreenMixin.class"
TARGET_CLOCK = "net/pinkcats/createlazytick/Channel/ClockSyncPacket.class"
TARGET_SYNC = "net/pinkcats/createlazytick/helper/NetworkSyncHelper.class"

MARKER_BYTES = b"PENDING_REQUESTS"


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


PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class CreateWaveB5Patcher {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("ps".equals(mode)) {
            patchParallelStream(cn);
        } else if ("clock".equals(mode)) {
            patchClock(cn);
        } else if ("sync".equals(mode)) {
            patchSync(cn);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }

    private static void patchParallelStream(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && "parallelStream".equals(mi.name)
                        && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                    mi.name = "stream";
                    replaced++;
                }
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No parallelStream found in " + cn.name);
        }
    }

    private static void patchClock(ClassNode cn) {
        boolean widened = false;
        for (FieldNode fn : cn.fields) {
            if ("PENDING_REQUESTS".equals(fn.name)) {
                fn.access = (fn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                widened = true;
            }
        }
        boolean patchedTake = false;
        for (MethodNode mn : cn.methods) {
            if ("takePendingRequest".equals(mn.name)
                    && "(Ljava/lang/String;Lnet/minecraft/core/BlockPos;)Lnet/pinkcats/createlazytick/Channel/ClientData;".equals(mn.desc)) {
                AbstractInsnNode first = mn.instructions.getFirst();
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new FieldInsnNode(
                        Opcodes.GETSTATIC,
                        "net/pinkcats/createlazytick/Channel/ClockSyncPacket",
                        "PENDING_REQUESTS",
                        "Ljava/util/Map;"));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.ACONST_NULL));
                guard.add(new InsnNode(Opcodes.ARETURN));
                guard.add(cont);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(first, guard);
                patchedTake = true;
            }
        }
        if (!widened || !patchedTake) {
            throw new IllegalStateException("ClockSyncPacket patch failed: widened=" + widened + " take=" + patchedTake);
        }
    }

    private static void patchSync(ClassNode cn) {
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("createLazyTick$syncPacketData".equals(mn.name)
                    && mn.desc.endsWith("Lnet/minecraft/world/level/block/entity/BlockEntity;)V")) {
                // Find level.dimension() call (right after isClientSide check)
                MethodInsnNode dimCall = null;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/world/level/Level".equals(mi.owner)
                            && "dimension".equals(mi.name)) {
                        dimCall = mi;
                        break;
                    }
                }
                if (dimCall == null || !(dimCall.getPrevious() instanceof VarInsnNode aload1)) {
                    throw new IllegalStateException("NetworkSyncHelper dimension() anchor not found");
                }
                LabelNode cont = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new FieldInsnNode(
                        Opcodes.GETSTATIC,
                        "net/pinkcats/createlazytick/Channel/ClockSyncPacket",
                        "PENDING_REQUESTS",
                        "Ljava/util/Map;"));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(cont);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(aload1, guard);
                patched = true;
            }
        }
        if (!patched) {
            throw new IllegalStateException("NetworkSyncHelper.createLazyTick$syncPacketData not found");
        }
    }
}
"""


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    if not (TARGET_FPS in names and TARGET_FPS_MIXIN in names and TARGET_CLOCK in names and TARGET_SYNC in names):
        return False, False
    fps_ok = b"parallelStream" not in zf.read(TARGET_FPS)
    mixin_ok = b"parallelStream" not in zf.read(TARGET_FPS_MIXIN)
    sync_ok = MARKER_BYTES in zf.read(TARGET_SYNC)
    return True, (fps_ok and mixin_ok and sync_ok)


def _apply_jar(jar_path: Path) -> None:
    asm_jars = _find_asm_jars()
    javac = _find_jdk_bin("javac")
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        src = td / "CreateWaveB5Patcher.java"
        src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
        cp_compile = os.pathsep.join(asm_jars)
        subprocess.run([javac, "--release", "25", "-cp", cp_compile, "-d", str(td), str(src)], check=True)
        cp_run = os.pathsep.join([str(td), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            patched: dict[str, bytes] = {}
            for tag, mode, entry in (
                ("fps", "ps", TARGET_FPS),
                ("fpsm", "ps", TARGET_FPS_MIXIN),
                ("clock", "clock", TARGET_CLOCK),
                ("sync", "sync", TARGET_SYNC),
            ):
                in_f = td / f"{tag}_in.class"
                out_f = td / f"{tag}_out.class"
                in_f.write_bytes(zin.read(entry))
                subprocess.run([java_bin, "-cp", cp_run, "CreateWaveB5Patcher", mode, str(in_f), str(out_f)], check=True)
                patched[entry] = out_f.read_bytes()

            tmp_jar = jar_path.with_suffix(".jar.tmp")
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
                    zout.writestr(new_info, patched[fn] if fn in patched else zin.read(fn))
        os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave B5 performance patcher for Create-Suite-26.4.jar")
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
        print(f"ERROR: Not Create-Suite-26.4.jar: {jar_path}", file=sys.stderr)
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
