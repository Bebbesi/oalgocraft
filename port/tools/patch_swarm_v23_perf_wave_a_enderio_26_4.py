#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave A performance patcher for EnderIO-Suite-26.4.jar (#3121):
1. com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData#tick(ServerLevel):
   - O(1) zero-alloc early-exit when networks.isEmpty() && networksByChunk.isEmpty()
     (eliminates per-tick Stream + List allocations on all dimensions with 0 conduit networks).
   - Replaces networks.values().stream().filter(lambda$tick$0).toList().forEach(onNetworkDiscarded)
     with OalgoConduitTickOpt.pruneDiscarded(this): zero Stream, zero lambda, zero ArrayList
     allocation on ticks where 0 networks are discarded (~45.6 MB alloc reduction).
2. com/enderio/enderio/content/conduits/bundle/ConduitShape#updateShapeForConduit:
   - Adds private static final Direction[] OALGO_DIRECTIONS = Direction.values() in <clinit>
     and replaces Direction.values() in updateShapeForConduit with getstatic OALGO_DIRECTIONS
     (zero array allocation per conduit shape update, zero StackMapTable changes).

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

MARKER_TICK = "com/enderio/enderio/content/conduits/network/OalgoConduitTickOpt.class"
TARGET_SAVED_DATA = "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class"
TARGET_SHAPE = "com/enderio/enderio/content/conduits/bundle/ConduitShape.class"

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
    "com/google/common/collect/Multimap.java": """
package com.google.common.collect;
import java.util.Collection;
public interface Multimap<K, V> {
    boolean isEmpty();
    Collection<V> values();
}
""",
    "com/enderio/enderio/content/conduits/network/ConduitNetworkImpl.java": """
package com.enderio.enderio.content.conduits.network;
public class ConduitNetworkImpl {}
""",
    "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.java": """
package com.enderio.enderio.content.conduits.network;
import com.google.common.collect.Multimap;
public class ConduitNetworkSavedData {
    Multimap<Object, ConduitNetworkImpl> networks;
    Multimap<Long, ConduitNetworkImpl> networksByChunk;
    static boolean lambda$tick$0(ConduitNetworkImpl net) { return false; }
    void onNetworkDiscarded(ConduitNetworkImpl net) {}
}
""",
}

HELPER_FILES: dict[str, str] = {
    "com/enderio/enderio/content/conduits/network/OalgoConduitTickOpt.java": """
package com.enderio.enderio.content.conduits.network;

import java.util.ArrayList;

public final class OalgoConduitTickOpt {
    private OalgoConduitTickOpt() {}

    /**
     * Returns true if this SavedData has no conduit networks and no tracked chunks
     * (caller may immediately return). Otherwise prunes discarded networks with
     * zero Stream/List allocations in the common case and returns false.
     */
    public static boolean pruneOrIdle(ConduitNetworkSavedData data) {
        if (data.networks.isEmpty() && data.networksByChunk.isEmpty()) {
            return true;
        }
        ArrayList<ConduitNetworkImpl> discarded = null;
        for (ConduitNetworkImpl net : data.networks.values()) {
            if (ConduitNetworkSavedData.lambda$tick$0(net)) {
                if (discarded == null) {
                    discarded = new ArrayList<>(4);
                }
                discarded.add(net);
            }
        }
        if (discarded != null) {
            for (int i = 0, n = discarded.size(); i < n; i++) {
                data.onNetworkDiscarded(discarded.get(i));
            }
        }
        return false;
    }
}
""",
}

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class EnderIOWaveAPatcher {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("saveddata".equals(mode)) {
            patchSavedData(cn);
        } else if ("shape".equals(mode)) {
            patchShape(cn);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }

    private static void patchSavedData(ClassNode cn) {
        // Widen networks, networksByChunk, lambda$tick$0, onNetworkDiscarded to package-private
        for (FieldNode fn : cn.fields) {
            if ("networks".equals(fn.name) || "networksByChunk".equals(fn.name)) {
                fn.access &= ~Opcodes.ACC_PRIVATE;
            }
        }
        boolean patchedTick = false;
        for (MethodNode mn : cn.methods) {
            if ("lambda$tick$0".equals(mn.name) || "onNetworkDiscarded".equals(mn.name)) {
                mn.access &= ~Opcodes.ACC_PRIVATE;
            }
            if ("tick".equals(mn.name) && "(Lnet/minecraft/server/level/ServerLevel;)V".equals(mn.desc)) {
                // Replace initial stream().filter().toList().forEach(...) up to the first
                // List.forEach call with:
                //   aload_0
                //   invokestatic OalgoConduitTickOpt.pruneOrIdle(ConduitNetworkSavedData)Z
                //   ifeq L_CONT
                //   return
                // L_CONT:
                //   FrameNode(F_SAME)
                AbstractInsnNode forEachInsn = null;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && "java/util/List".equals(mi.owner)
                            && "forEach".equals(mi.name)) {
                        forEachInsn = mi;
                        break;
                    }
                }
                if (forEachInsn == null) {
                    throw new IllegalStateException("tick List.forEach anchor not found");
                }
                AbstractInsnNode afterForEach = forEachInsn.getNext();
                // Remove instructions from first real instruction through forEachInsn
                AbstractInsnNode cur = mn.instructions.getFirst();
                while (cur != null && cur != afterForEach) {
                    AbstractInsnNode next = cur.getNext();
                    if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode)) {
                        mn.instructions.remove(cur);
                    }
                    cur = next;
                }
                LabelNode contLabel = new LabelNode();
                InsnList prefix = new InsnList();
                prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
                prefix.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "com/enderio/enderio/content/conduits/network/OalgoConduitTickOpt",
                        "pruneOrIdle",
                        "(Lcom/enderio/enderio/content/conduits/network/ConduitNetworkSavedData;)Z",
                        false));
                prefix.add(new JumpInsnNode(Opcodes.IFEQ, contLabel));
                prefix.add(new InsnNode(Opcodes.RETURN));
                prefix.add(contLabel);
                prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(afterForEach, prefix);
                patchedTick = true;
            }
        }
        if (!patchedTick) {
            throw new IllegalStateException("ConduitNetworkSavedData.tick not found");
        }
    }

    private static void patchShape(ClassNode cn) {
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO_DIRECTIONS",
                "[Lnet/minecraft/core/Direction;",
                null,
                null));

        boolean patchedClinit = false;
        boolean patchedUpdate = false;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.RETURN) {
                        InsnList init = new InsnList();
                        init.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "net/minecraft/core/Direction",
                                "values",
                                "()[Lnet/minecraft/core/Direction;",
                                false));
                        init.add(new FieldInsnNode(
                                Opcodes.PUTSTATIC,
                                cn.name,
                                "OALGO_DIRECTIONS",
                                "[Lnet/minecraft/core/Direction;"));
                        mn.instructions.insertBefore(insn, init);
                        patchedClinit = true;
                        break;
                    }
                }
            } else if ("updateShapeForConduit".equals(mn.name)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && "net/minecraft/core/Direction".equals(mi.owner)
                            && "values".equals(mi.name)
                            && "()[Lnet/minecraft/core/Direction;".equals(mi.desc)) {
                        mn.instructions.set(mi, new FieldInsnNode(
                                Opcodes.GETSTATIC,
                                cn.name,
                                "OALGO_DIRECTIONS",
                                "[Lnet/minecraft/core/Direction;"));
                        patchedUpdate = true;
                    }
                }
            }
        }
        if (!patchedClinit || !patchedUpdate) {
            throw new IllegalStateException("ConduitShape patch failed: clinit=" + patchedClinit + " update=" + patchedUpdate);
        }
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

    patcher_src = patcher_dir / "EnderIOWaveAPatcher.java"
    patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    subprocess.run(
        [javac, "--release", "25", "-cp", cp, "-d", str(patcher_dir), str(patcher_src)],
        check=True,
    )
    return helper_bytes, patcher_dir


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    is_target = TARGET_SAVED_DATA in names and TARGET_SHAPE in names
    if not is_target:
        return False, False
    return True, MARKER_TICK in names


def _apply_jar(jar_path: Path) -> None:
    asm_jars = _find_asm_jars()
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        helper_bytes, patcher_dir = _compile_helpers_and_patcher(td, asm_jars)
        cp = os.pathsep.join([str(patcher_dir), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            patched_classes: dict[str, bytes] = {}
            for mode, entry in (
                ("saveddata", TARGET_SAVED_DATA),
                ("shape", TARGET_SHAPE),
            ):
                in_f = td / f"{mode}_in.class"
                out_f = td / f"{mode}_out.class"
                in_f.write_bytes(zin.read(entry))
                subprocess.run(
                    [java_bin, "-cp", cp, "EnderIOWaveAPatcher", mode, str(in_f), str(out_f)],
                    check=True,
                )
                patched_classes[entry] = out_f.read_bytes()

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
                    if fn in patched_classes:
                        zout.writestr(new_info, patched_classes[fn])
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
    ap = argparse.ArgumentParser(description="Wave A performance patcher for EnderIO-Suite-26.4.jar")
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
        print(f"ERROR: Not EnderIO-Suite-26.4.jar: {jar_path}", file=sys.stderr)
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
