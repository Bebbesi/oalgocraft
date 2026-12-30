#!/usr/bin/env python3
"""MC 26.4 / Java 25 optimization patcher for ftb-ultimine-neoforge-26.4.0.6.jar (s70-opt-4).

Replaces ShapelessShape.getBlocks(ShapeContext) BFS flood-fill allocations
(HashSet<BlockPos> + ArrayDeque<BlockPos> + List.iterator() + 26x BlockPos.offset(Vec3i)
+ Stream.sorted().limit().toList()) with OalgoShapelessFast:
  - it.unimi.dsi.fastutil.longs.LongOpenHashSet visited set (zero BlockPos allocs for
    already-visited neighbors; falls back to HashSet<BlockPos> if coordinates exceed
    BlockPos.asLong packing range).
  - Primitive int[] FIFO queue (exact same BFS order as ArrayDeque.add / pop; BlockPos
    allocated only when dequeued for ShapeContext.check, reusing origPos directly).
  - Lazily cached flat int[] dx/dy/dz neighbor offsets (zero Iterator allocations).
  - Pre-sized ArrayList + List.sort(EntityDistanceComparator) + Collections.unmodifiableList
    (zero Stream/Spliterator/SortedRef/Slice allocations).

Leaves ShapeRegistry.class untouched (owned by s70-fix-9).
Invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES).
  - Explicit marker field oalgo$s70UltimineFast on ShapelessShape.class.
  - CheckClassAdapter verification, duplicate (name, desc) guard, major <= 69.
  - Strips META-INF/*.SF/.RSA/.DSA/.EC, preserves ZIP_STORED for META-INF/jarjar/*.jar.
  - Atomic temp-file write + strict --check (exit 0 iff patched) / idempotent --apply.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "ftb-ultimine-neoforge-26.4.0.6.jar"
TARGET_CLASS = "dev/ftb/mods/ftbultimine/shape/ShapelessShape.class"
HELPER_CLASS = "dev/ftb/mods/ftbultimine/shape/OalgoShapelessFast.class"
MARKER_NAME = "oalgo$s70UltimineFast"
MARKER_BYTES = MARKER_NAME.encode("ascii")

# Compile-time-only stubs (never packaged into the target JAR).
STUB_SOURCES = {
    "net/minecraft/core/Vec3i.java": """
package net.minecraft.core;
public class Vec3i {
    public int getX() { return 0; }
    public int getY() { return 0; }
    public int getZ() { return 0; }
}
""",
    "net/minecraft/core/BlockPos.java": """
package net.minecraft.core;
public class BlockPos extends Vec3i {
    public BlockPos(int x, int y, int z) {}
    public static long asLong(int x, int y, int z) { return 0L; }
}
""",
    "dev/ftb/mods/ftbultimine/api/shape/ShapeContext.java": """
package dev.ftb.mods.ftbultimine.api.shape;
import net.minecraft.core.BlockPos;
public final class ShapeContext {
    public interface Matcher {}
    public BlockPos origPos() { return null; }
    public Matcher matcher() { return null; }
    public int maxBlocks() { return 0; }
    public boolean check(BlockPos pos) { return false; }
}
""",
    "dev/ftb/mods/ftbultimine/shape/BlockMatchers.java": """
package dev.ftb.mods.ftbultimine.shape;
import dev.ftb.mods.ftbultimine.api.shape.ShapeContext;
public interface BlockMatchers {
    ShapeContext.Matcher MATCH_BY_CROP_TYPE = null;
}
""",
    "dev/ftb/mods/ftbultimine/utils/EntityDistanceComparator.java": """
package dev.ftb.mods.ftbultimine.utils;
import java.util.Comparator;
import net.minecraft.core.BlockPos;
public class EntityDistanceComparator implements Comparator<BlockPos> {
    public EntityDistanceComparator(BlockPos origin) {}
    @Override public int compare(BlockPos a, BlockPos b) { return 0; }
}
""",
    "it/unimi/dsi/fastutil/longs/LongOpenHashSet.java": """
package it.unimi.dsi.fastutil.longs;
public class LongOpenHashSet {
    public LongOpenHashSet(int expected) {}
    public boolean add(long k) { return false; }
}
""",
}

# Packaged helper compiled with javac --release 25.
HELPER_JAVA_SOURCE = r"""
package dev.ftb.mods.ftbultimine.shape;

import dev.ftb.mods.ftbultimine.api.shape.ShapeContext;
import dev.ftb.mods.ftbultimine.utils.EntityDistanceComparator;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import net.minecraft.core.BlockPos;

public final class OalgoShapelessFast {
    private static volatile int[] cachedNeighbors;
    private static volatile int cachedNeighborsSize = -1;
    private static volatile int[] cachedPlantNeighbors;
    private static volatile int cachedPlantNeighborsSize = -1;

    private OalgoShapelessFast() {}

    public static List<BlockPos> getBlocks(
            ShapeContext context,
            List<BlockPos> neighbors,
            List<BlockPos> plantNeighbors
    ) {
        int maxBlocks = context.maxBlocks();
        if (maxBlocks <= 0) {
            return Collections.emptyList();
        }
        boolean plant = context.matcher() == BlockMatchers.MATCH_BY_CROP_TYPE;
        int[] offsets = getOffsets(plant ? plantNeighbors : neighbors, plant);
        int offsetLen = offsets.length;

        BlockPos origPos = context.origPos();
        int ox = origPos.getX();
        int oy = origPos.getY();
        int oz = origPos.getZ();

        int initFound = Math.min(maxBlocks, 128);
        ArrayList<BlockPos> found = new ArrayList<>(initFound);

        if (!inPackRange(ox, oy, oz)) {
            walkFallback(context, origPos, offsets, found, maxBlocks);
        } else {
            int initVisited = Math.min(Math.max(maxBlocks * 8, 64), 4096);
            LongOpenHashSet visited = new LongOpenHashSet(initVisited);
            visited.add(BlockPos.asLong(ox, oy, oz));

            int desiredCap = Math.min(Math.max(maxBlocks * 4, 64), 2048);
            int cap = 64;
            while (cap < desiredCap) {
                cap <<= 1;
            }
            int[] qx = new int[cap];
            int[] qy = new int[cap];
            int[] qz = new int[cap];
            int head = 0;
            int tail = 0;
            int mask = cap - 1;
            int count = 1;
            qx[0] = ox;
            qy[0] = oy;
            qz[0] = oz;

            boolean first = true;
            while (count > 0) {
                int cx = qx[head];
                int cy = qy[head];
                int cz = qz[head];
                head = (head + 1) & mask;
                count--;

                BlockPos cur = first ? origPos : new BlockPos(cx, cy, cz);
                first = false;

                if (!context.check(cur)) {
                    continue;
                }
                found.add(cur);
                if (found.size() >= maxBlocks) {
                    break;
                }

                for (int i = 0; i < offsetLen; i += 3) {
                    int nx = cx + offsets[i];
                    int ny = cy + offsets[i + 1];
                    int nz = cz + offsets[i + 2];
                    if (!inPackRange(nx, ny, nz)) {
                        walkFallbackRemainder(context, origPos, offsets, found, maxBlocks, cur);
                        found.sort(new EntityDistanceComparator(origPos));
                        return Collections.unmodifiableList(found);
                    }
                    if (!visited.add(BlockPos.asLong(nx, ny, nz))) {
                        continue;
                    }
                    if (count == cap) {
                        int newCap = cap << 1;
                        int[] nqx = new int[newCap];
                        int[] nqy = new int[newCap];
                        int[] nqz = new int[newCap];
                        int right = cap - head;
                        System.arraycopy(qx, head, nqx, 0, right);
                        System.arraycopy(qy, head, nqy, 0, right);
                        System.arraycopy(qz, head, nqz, 0, right);
                        if (head > 0) {
                            System.arraycopy(qx, 0, nqx, right, head);
                            System.arraycopy(qy, 0, nqy, right, head);
                            System.arraycopy(qz, 0, nqz, right, head);
                        }
                        qx = nqx;
                        qy = nqy;
                        qz = nqz;
                        head = 0;
                        tail = count - 1;
                        cap = newCap;
                        mask = newCap - 1;
                    }
                    tail = (tail + 1) & mask;
                    qx[tail] = nx;
                    qy[tail] = ny;
                    qz[tail] = nz;
                    count++;
                }
            }
        }

        if (found.size() > 1) {
            found.sort(new EntityDistanceComparator(origPos));
        }
        return Collections.unmodifiableList(found);
    }

    private static boolean inPackRange(int x, int y, int z) {
        return y >= -2048 && y <= 2047
                && x >= -33554432 && x <= 33554431
                && z >= -33554432 && z <= 33554431;
    }

    private static void walkFallback(
            ShapeContext context,
            BlockPos origPos,
            int[] offsets,
            ArrayList<BlockPos> found,
            int maxBlocks
    ) {
        HashSet<BlockPos> visited = new HashSet<>();
        ArrayDeque<BlockPos> queue = new ArrayDeque<>();
        visited.add(origPos);
        queue.add(origPos);
        while (!queue.isEmpty()) {
            BlockPos cur = queue.pop();
            if (!context.check(cur)) {
                continue;
            }
            found.add(cur);
            if (found.size() >= maxBlocks) {
                return;
            }
            int cx = cur.getX();
            int cy = cur.getY();
            int cz = cur.getZ();
            for (int i = 0; i < offsets.length; i += 3) {
                BlockPos np = new BlockPos(cx + offsets[i], cy + offsets[i + 1], cz + offsets[i + 2]);
                if (visited.add(np)) {
                    queue.add(np);
                }
            }
        }
    }

    private static void walkFallbackRemainder(
            ShapeContext context,
            BlockPos origPos,
            int[] offsets,
            ArrayList<BlockPos> found,
            int maxBlocks,
            BlockPos seed
    ) {
        HashSet<BlockPos> seen = new HashSet<>(found);
        ArrayDeque<BlockPos> queue = new ArrayDeque<>();
        seen.add(origPos);
        int sx = seed.getX();
        int sy = seed.getY();
        int sz = seed.getZ();
        for (int i = 0; i < offsets.length; i += 3) {
            BlockPos np = new BlockPos(sx + offsets[i], sy + offsets[i + 1], sz + offsets[i + 2]);
            if (seen.add(np)) {
                queue.add(np);
            }
        }
        while (!queue.isEmpty()) {
            BlockPos cur = queue.pop();
            if (!context.check(cur)) {
                continue;
            }
            found.add(cur);
            if (found.size() >= maxBlocks) {
                return;
            }
            int cx = cur.getX();
            int cy = cur.getY();
            int cz = cur.getZ();
            for (int i = 0; i < offsets.length; i += 3) {
                BlockPos np = new BlockPos(cx + offsets[i], cy + offsets[i + 1], cz + offsets[i + 2]);
                if (seen.add(np)) {
                    queue.add(np);
                }
            }
        }
    }

    private static int[] getOffsets(List<BlockPos> list, boolean plant) {
        int size = list.size();
        int[] arr = plant ? cachedPlantNeighbors : cachedNeighbors;
        int cachedSize = plant ? cachedPlantNeighborsSize : cachedNeighborsSize;
        if (arr != null && cachedSize == size) {
            return arr;
        }
        int[] built = new int[size * 3];
        for (int i = 0; i < size; i++) {
            BlockPos bp = list.get(i);
            int idx = i * 3;
            built[idx] = bp.getX();
            built[idx + 1] = bp.getY();
            built[idx + 2] = bp.getZ();
        }
        if (plant) {
            cachedPlantNeighbors = built;
            cachedPlantNeighborsSize = size;
        } else {
            cachedNeighbors = built;
            cachedNeighborsSize = size;
        }
        return built;
    }
}
"""

PATCHER_JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.HashSet;
import java.util.Set;

public final class PatchShapeless {
    private static final String OWNER = "dev/ftb/mods/ftbultimine/shape/ShapelessShape";
    private static final String HELPER = "dev/ftb/mods/ftbultimine/shape/OalgoShapelessFast";
    private static final String GET_BLOCKS_DESC = "(Ldev/ftb/mods/ftbultimine/api/shape/ShapeContext;)Ljava/util/List;";
    private static final String HELPER_DESC = "(Ldev/ftb/mods/ftbultimine/api/shape/ShapeContext;Ljava/util/List;Ljava/util/List;)Ljava/util/List;";
    private static final String MARKER = "oalgo$s70UltimineFast";

    public static void main(String[] args) throws Exception {
        byte[] input = Files.readAllBytes(Path.of(args[0]));
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean hasMarker = false;
        if (cn.fields != null) {
            for (FieldNode fn : cn.fields) {
                if (MARKER.equals(fn.name)) {
                    hasMarker = true;
                    break;
                }
            }
        }
        if (hasMarker) {
            Files.write(Path.of(args[1]), input);
            return;
        }

        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("getBlocks".equals(mn.name) && GET_BLOCKS_DESC.equals(mn.desc)) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "NEIGHBOR_POSITIONS", "Ljava/util/List;"));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "NEIGHBOR_POSITIONS_PLANT", "Ljava/util/List;"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getBlocks", HELPER_DESC, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                mn.instructions = il;
                if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
                if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
                mn.maxStack = 3;
                mn.maxLocals = 2;
                patched = true;
            }
        }
        if (!patched) {
            throw new IllegalStateException("getBlocks(ShapeContext) not found in " + OWNER);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)
        ));

        // Guard duplicate (name, desc) members before writing.
        Set<String> seenF = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenF.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field: " + f.name + f.desc);
            }
        }
        Set<String> seenM = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!seenM.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method: " + m.name + m.desc);
            }
        }

        // ClassWriter.COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader outCr = new ClassReader(out);
        if ((outCr.readShort(6) & 0xFFFF) > 69) {
            throw new IllegalStateException("Classfile major > 69");
        }
        // Structural check via CheckClassAdapter + off-classpath-safe BasicVerifier.
        outCr.accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}), 0);
        ClassNode outCn = new ClassNode(Opcodes.ASM9);
        outCr.accept(outCn, 0);
        for (MethodNode m : outCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(outCn.name, m);
        }

        Files.write(Path.of(args[1]), out);
    }
}
"""


def _resolve_target(raw: str) -> Path:
    p = Path(raw)
    if p.is_dir():
        return p / TARGET_JAR_NAME
    return p


def is_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if TARGET_CLASS not in names or HELPER_CLASS not in names:
            return False
        return MARKER_BYTES in zf.read(TARGET_CLASS)


def _compile_all(tdir: Path, javac: str, asm_cp: str) -> tuple[bytes, Path]:
    stubs_dir = tdir / "stubs"
    stubs_out = tdir / "stubs_out"
    stubs_dir.mkdir()
    stubs_out.mkdir()
    stub_files: list[str] = []
    for rel, code in STUB_SOURCES.items():
        fp = stubs_dir / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(code.strip() + "\n", encoding="utf-8", newline="\n")
        stub_files.append(str(fp))
    subprocess.run([javac, "--release", "25", "-d", str(stubs_out), *stub_files], check=True)

    helper_src = tdir / "OalgoShapelessFast.java"
    helper_out = tdir / "helper_out"
    helper_out.mkdir()
    helper_src.write_text(HELPER_JAVA_SOURCE.strip() + "\n", encoding="utf-8", newline="\n")
    subprocess.run([javac, "--release", "25", "-cp", str(stubs_out), "-d", str(helper_out), str(helper_src)], check=True)
    helper_bytes = (helper_out / HELPER_CLASS).read_bytes()

    patcher_src = tdir / "PatchShapeless.java"
    patcher_out = tdir / "patcher_out"
    patcher_out.mkdir()
    patcher_src.write_text(PATCHER_JAVA_SOURCE.strip() + "\n", encoding="utf-8", newline="\n")
    subprocess.run([javac, "--release", "25", "-cp", asm_cp, "-d", str(patcher_out), str(patcher_src)], check=True)
    return helper_bytes, patcher_out


def apply_patch(jar_path: Path, asm_dir: str | None = None) -> bool:
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing target jar: {jar_path}")
    if is_patched(jar_path):
        print(f"ALREADY_PATCHED: {jar_path.name}")
        return False

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="s70_ftbu_") as td:
        tdir = Path(td)
        helper_bytes, patcher_out = _compile_all(tdir, javac, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_CLASS not in zin.namelist():
                raise KeyError(f"{TARGET_CLASS} not found in {jar_path.name}")
            in_bytes = zin.read(TARGET_CLASS)

        in_cls = tdir / "in.class"
        out_cls = tdir / "out.class"
        in_cls.write_bytes(in_bytes)
        subprocess.run(
            [java, "-cp", f"{patcher_out}{os.pathsep}{asm_cp}", "PatchShapeless", str(in_cls), str(out_cls)],
            check=True,
        )
        new_target = out_cls.read_bytes()

        tmp_jar = jar_path.with_name(jar_path.name + ".s70tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
                tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                wrote_helper = False
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = zin.read(info.filename)
                    if info.filename == TARGET_CLASS:
                        data = new_target
                    elif info.filename == HELPER_CLASS:
                        data = helper_bytes
                        wrote_helper = True
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    fn_low = info.filename.lower()
                    if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = info.compress_type
                    zout.writestr(out_info, data)
                if not wrote_helper:
                    hinfo = zipfile.ZipInfo(HELPER_CLASS, date_time=(2026, 1, 1, 0, 0, 0))
                    hinfo.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(hinfo, helper_bytes)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        except BaseException:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
            raise
    print(f"PATCHED: {jar_path.name} ({len(in_bytes)} -> {len(new_target)} B + helper {len(helper_bytes)} B)")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimize FTB Ultimine ShapelessShape BFS allocations (MC 26.4 / Java 25).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check; exit 0 iff already patched.")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently.")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory.")
    args = parser.parse_args()

    target = _resolve_target(args.check or args.apply)
    if args.check:
        ok = is_patched(target)
        print(f"{'OK' if ok else 'PENDING'}: {target.name}")
        return 0 if ok else 1
    apply_patch(target, asm_dir=args.asm_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
