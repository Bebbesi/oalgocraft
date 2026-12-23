#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for Amendments CandleSkullBlockTile NPE (MC 26.4).

Root cause (Shard B Run 3 P0 worldgen crash in dungeons_arise:heavenly_challenger):
  StructureTemplate.placeInWorld -> BlockEntity.loadWithComponents ->
  CandleSkullBlockTile.loadAdditional(ValueInput) executes:
    this.setCandle(input.read("Candle", BlockState.CODEC).orElse(null));
  When a structure NBT places an amendments:skull_candle without a "Candle" tag,
  loadAdditional passes null to setCandle(BlockState), which immediately crashes on
  the client (and leaves this.candle == null for tryAddingCandle) at:
    Block block = candle.getBlock(); // NPE right after `if (this.candle != null)`

Fix (matching CarpetedBlockTile.loadAdditional and CandleSkullBlockTile.<init>):
  1. CandleSkullBlockTile.loadAdditional(ValueInput): replace `aconst_null` before
     `Optional.orElse` with `Blocks.AIR.defaultBlockState()`.
  2. CandleSkullBlockTile.setCandle(BlockState): prepend null-normalization guard
     `if (candle == null) candle = Blocks.AIR.defaultBlockState();` using an
     explicit F_SAME FrameNode (ClassWriter.COMPUTE_MAXS only).

Exit codes:
  0: patched (or already patched under --check)
  1: unpatched (under --check) or runtime error
  2: bytecode precondition mismatch (refuses to mutate unexpected bytecode)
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

TARGET_ENTRY = "net/mehvahdjukaar/amendments/common/tile/CandleSkullBlockTile.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class PatchCandleSkull {
    private static final String OWNER = "net/mehvahdjukaar/amendments/common/tile/CandleSkullBlockTile";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_DESC = "Lnet/minecraft/world/level/block/Block;";
    private static final String BLOCKSTATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCKSTATE_DESC = "Lnet/minecraft/world/level/block/state/BlockState;";
    private static final String VALUE_INPUT = "net/minecraft/world/level/storage/ValueInput";
    private static final String OPTIONAL = "java/util/Optional";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isGetAir(AbstractInsnNode n) {
        if (!(n instanceof FieldInsnNode)) return false;
        FieldInsnNode fi = (FieldInsnNode) n;
        return fi.getOpcode() == Opcodes.GETSTATIC
            && BLOCKS.equals(fi.owner)
            && "AIR".equals(fi.name)
            && BLOCK_DESC.equals(fi.desc);
    }

    private static boolean isDefaultBlockState(AbstractInsnNode n) {
        if (!(n instanceof MethodInsnNode)) return false;
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && BLOCK.equals(mi.owner)
            && "defaultBlockState".equals(mi.name)
            && ("()" + BLOCKSTATE_DESC).equals(mi.desc);
    }

    private static boolean isCandleRead(AbstractInsnNode n) {
        if (!(n instanceof MethodInsnNode)) return false;
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.getOpcode() == Opcodes.INVOKEINTERFACE
            && VALUE_INPUT.equals(mi.owner)
            && "read".equals(mi.name)
            && "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;".equals(mi.desc);
    }

    private static boolean isOptionalOrElse(AbstractInsnNode n) {
        if (!(n instanceof MethodInsnNode)) return false;
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && OPTIONAL.equals(mi.owner)
            && "orElse".equals(mi.name)
            && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc);
    }

    private static boolean isSetCandleCall(AbstractInsnNode n) {
        if (!(n instanceof MethodInsnNode)) return false;
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && OWNER.equals(mi.owner)
            && "setCandle".equals(mi.name)
            && ("(" + BLOCKSTATE_DESC + ")V").equals(mi.desc);
    }

    // Returns: 0 = already patched, 1 = unpatched (and patched if !checkOnly), 2 = mismatch
    private static int processLoadAdditional(MethodNode mn, boolean checkOnly) {
        int unpatchedHits = 0;
        int patchedHits = 0;
        AbstractInsnNode targetNull = null;

        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (!(cur instanceof LdcInsnNode) || !"Candle".equals(((LdcInsnNode) cur).cst)) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(cur.getNext());
            if (!(n1 instanceof FieldInsnNode)) continue;
            FieldInsnNode codecFi = (FieldInsnNode) n1;
            if (codecFi.getOpcode() != Opcodes.GETSTATIC
                || !BLOCKSTATE.equals(codecFi.owner)
                || !"CODEC".equals(codecFi.name)) {
                continue;
            }
            AbstractInsnNode n2 = nextReal(n1.getNext());
            if (!isCandleRead(n2)) continue;
            AbstractInsnNode n3 = nextReal(n2.getNext());
            if (n3 == null) continue;

            if (n3.getOpcode() == Opcodes.ACONST_NULL) {
                AbstractInsnNode n4 = nextReal(n3.getNext());
                AbstractInsnNode n5 = n4 != null ? nextReal(n4.getNext()) : null;
                AbstractInsnNode n6 = n5 != null ? nextReal(n5.getNext()) : null;
                if (isOptionalOrElse(n4)
                    && n5 instanceof TypeInsnNode && n5.getOpcode() == Opcodes.CHECKCAST && BLOCKSTATE.equals(((TypeInsnNode) n5).desc)
                    && isSetCandleCall(n6)) {
                    unpatchedHits++;
                    targetNull = n3;
                }
            } else if (isGetAir(n3)) {
                AbstractInsnNode n4 = nextReal(n3.getNext());
                AbstractInsnNode n5 = n4 != null ? nextReal(n4.getNext()) : null;
                AbstractInsnNode n6 = n5 != null ? nextReal(n5.getNext()) : null;
                AbstractInsnNode n7 = n6 != null ? nextReal(n6.getNext()) : null;
                if (isDefaultBlockState(n4)
                    && isOptionalOrElse(n5)
                    && n6 instanceof TypeInsnNode && n6.getOpcode() == Opcodes.CHECKCAST && BLOCKSTATE.equals(((TypeInsnNode) n6).desc)
                    && isSetCandleCall(n7)) {
                    patchedHits++;
                }
            }
        }

        if (patchedHits == 1 && unpatchedHits == 0) {
            return 0;
        }
        if (unpatchedHits == 1 && patchedHits == 0 && targetNull != null) {
            if (!checkOnly) {
                InsnList rep = new InsnList();
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", BLOCK_DESC));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()" + BLOCKSTATE_DESC, false));
                mn.instructions.insertBefore(targetNull, rep);
                mn.instructions.remove(targetNull);
            }
            return 1;
        }
        return 2;
    }

    // Returns: 0 = already patched, 1 = unpatched (and patched if !checkOnly), 2 = mismatch
    private static int processSetCandle(MethodNode mn, boolean checkOnly) {
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        if (first == null) return 2;

        // Check already patched:
        // ALOAD 1; IFNONNULL L; GETSTATIC Blocks.AIR; INVOKEVIRTUAL defaultBlockState; ASTORE 1
        if (first instanceof VarInsnNode && first.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) first).var == 1) {
            AbstractInsnNode n2 = nextReal(first.getNext());
            AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
            AbstractInsnNode n4 = n3 != null ? nextReal(n3.getNext()) : null;
            AbstractInsnNode n5 = n4 != null ? nextReal(n4.getNext()) : null;
            if (n2 instanceof JumpInsnNode && n2.getOpcode() == Opcodes.IFNONNULL
                && isGetAir(n3)
                && isDefaultBlockState(n4)
                && n5 instanceof VarInsnNode && n5.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) n5).var == 1) {
                return 0;
            }
            return 2;
        }

        // Check unpatched entry:
        // ALOAD 0; ALOAD 1; PUTFIELD OWNER.candle
        if (first instanceof VarInsnNode && first.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) first).var == 0) {
            AbstractInsnNode n2 = nextReal(first.getNext());
            AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
            if (n2 instanceof VarInsnNode && n2.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n2).var == 1
                && n3 instanceof FieldInsnNode && n3.getOpcode() == Opcodes.PUTFIELD
                && OWNER.equals(((FieldInsnNode) n3).owner)
                && "candle".equals(((FieldInsnNode) n3).name)
                && BLOCKSTATE_DESC.equals(((FieldInsnNode) n3).desc)) {
                if (!checkOnly) {
                    LabelNode nonNullLabel = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullLabel));
                    guard.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", BLOCK_DESC));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()" + BLOCKSTATE_DESC, false));
                    guard.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    guard.add(nonNullLabel);
                    guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    mn.instructions.insertBefore(first, guard);
                }
                return 1;
            }
        }
        return 2;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchCandleSkull <check|patch> <inClass> <outClass>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("Unexpected class name: " + cn.name);
            System.exit(2);
        }

        MethodNode loadMethod = null;
        MethodNode setCandleMethod = null;
        for (MethodNode mn : cn.methods) {
            if ("loadAdditional".equals(mn.name) && "(Lnet/minecraft/world/level/storage/ValueInput;)V".equals(mn.desc)) {
                loadMethod = mn;
            } else if ("setCandle".equals(mn.name) && ("(" + BLOCKSTATE_DESC + ")V").equals(mn.desc)) {
                setCandleMethod = mn;
            }
        }
        if (loadMethod == null || setCandleMethod == null) {
            System.err.println("Missing expected methods in " + cn.name);
            System.exit(2);
        }

        int rLoad = processLoadAdditional(loadMethod, checkOnly);
        int rSet = processSetCandle(setCandleMethod, checkOnly);
        if (rLoad == 2 || rSet == 2) {
            System.err.println("Bytecode precondition mismatch: loadAdditional=" + rLoad + " setCandle=" + rSet);
            System.exit(2);
        }
        if (rLoad == 0 && rSet == 0) {
            System.out.println("ALREADY_PATCHED");
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED loadAdditional=" + rLoad + " setCandle=" + rSet);
            System.exit(1);
        }
        if (rLoad != 1 || rSet != 1) {
            // Partial state is unexpected; still allow completing cleanly if one was already patched
            System.out.println("COMPLETING_PARTIAL loadAdditional=" + rLoad + " setCandle=" + rSet);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Path.of(args[2]), cw.toByteArray());
        System.out.println("PATCHED");
        System.exit(0);
    }
}
"""


def find_java_bin(tool: str) -> str:
    exe = f"{tool}.exe" if os.name == "nt" else tool
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        for base in (
            Path(r"C:\Program Files\Eclipse Adoptium"),
            Path(r"C:\Program Files\Java"),
            Path(r"C:\Program Files\Microsoft"),
        ):
            if base.is_dir():
                for jdk in sorted(base.iterdir(), reverse=True):
                    cand = jdk / "bin" / exe
                    if cand.is_file():
                        return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME)")


def find_asm_jars(explicit_dir: str | None = None) -> list[Path]:
    search_roots: list[Path] = []
    if explicit_dir:
        search_roots.append(Path(explicit_dir))
    env_asm = os.environ.get("ASM_LIB_DIR")
    if env_asm:
        search_roots.append(Path(env_asm))
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    search_roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    search_roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    asm_core: Path | None = None
    asm_tree: Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            if name.startswith("asm-") and len(name) > 4 and name[4].isdigit():
                if asm_core is None:
                    asm_core = p
            elif name.startswith("asm-tree-") and len(name) > 9 and name[9].isdigit():
                if asm_tree is None:
                    asm_tree = p
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm-9.*.jar and asm-tree-9.*.jar); set --asm-dir or ASM_LIB_DIR")


def rewrite_jar_deterministically(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            found = False
            for info in zin.infolist():
                data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                out_info.compress_type = info.compress_type
                out_info.external_attr = info.external_attr
                out_info.create_system = info.create_system
                out_info.flag_bits = info.flag_bits & ~0x08
                if info.filename.startswith(("META-INF/jars/", "META-INF/jarjar/")) and info.filename.endswith(".jar"):
                    out_info.compress_type = zipfile.ZIP_STORED
                if info.filename == entry_name:
                    found = True
                    out_info.date_time = FIXED_ZIP_TIME
                    data = new_bytes
                zout.writestr(out_info, data)
            if not found:
                raise RuntimeError(f"Entry not found in JAR: {entry_name}")
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patcher(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 1

    with zipfile.ZipFile(jar_path, "r") as zf:
        try:
            class_bytes = zf.read(TARGET_ENTRY)
        except KeyError:
            print(f"ERROR: {TARGET_ENTRY} not found in {jar_path}", file=sys.stderr)
            return 2

    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_jars = find_asm_jars(asm_dir)
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="patch_candleskull_") as tmpdir:
        tmp = Path(tmpdir)
        src_file = tmp / "PatchCandleSkull.java"
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        src_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        in_cls.write_bytes(class_bytes)

        asm_cp = cp_sep.join(str(p) for p in asm_jars)
        comp = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src_file)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print(comp.stdout, end="")
            print(comp.stderr, end="", file=sys.stderr)
            return 1

        mode = "check" if check_only else "patch"
        run = subprocess.run(
            [java, "-cp", f"{asm_cp}{cp_sep}{tmp}", "PatchCandleSkull", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            print(run.stdout.strip())
        if run.stderr:
            print(run.stderr.strip(), file=sys.stderr)

        if check_only or run.returncode != 0:
            return run.returncode

        if not out_cls.is_file():
            # Already patched (exit 0 without writing out.class)
            return 0

        rewrite_jar_deterministically(jar_path, TARGET_ENTRY, out_cls.read_bytes())
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch Amendments CandleSkullBlockTile NPE in Supplementaries-Suite.")
    parser.add_argument("--jar", required=True, type=Path, help="Path to Supplementaries-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Check status only (0=patched, 1=unpatched, 2=mismatch)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args(argv)
    return run_patcher(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
