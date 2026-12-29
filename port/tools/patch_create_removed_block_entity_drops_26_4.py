#!/usr/bin/env python3
"""Make Create and addon blocks drop their content again when they are broken (item vault, silo, engines, copycats...).

Root cause (Create-Suite-26.4.jar):
  Up to 1.21.1 a block cleaned up in `onRemove`, while its block entity was still in the level. The port moved that code
  to `affectNeighborsAfterRemoval`, but in 26.4 `LevelChunk.setBlockState` removes the block entity first:
      blockEntity.preRemoveSideEffects(pos, oldState);  // the block entity is still there
      this.removeBlockEntity(pos);
      oldState.affectNeighborsAfterRemoval(level, pos, movedByPiston);
  So `level.getBlockEntity(pos)` and Create's `withBlockEntityDo` find nothing, without an error: the content of a broken
  block is destroyed, and a multiblock (vault, tank...) is not split.

Fix:
  1. A new class `RemovedBlockEntities` remembers a block entity in `SmartBlockEntity.preRemoveSideEffects`.
  2. In `affectNeighborsAfterRemoval` of the classes in TARGETS, the lookups of the block's own position ask that class,
     which returns the block entity in the level or else the one just removed. Every return forgets it again.
  3. `MultiStateCopycatBlockEntity.invalidate` no longer clears its materials: it runs before they are dropped.

  No duplication: a block that is moved, not broken, takes its content along. Create's contraptions remove the block
  entity themselves, so it is never remembered. Sable (Aeronautics) does not, but both set `movedByPiston`, and then
  the block entity is forgotten at once and nothing drops, as before.
  Blocks whose block entity is a vanilla `Container` are not in the list: Minecraft drops their content already.

Usage:
  python port/tools/patch_create_removed_block_entity_drops_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_removed_block_entity_drops_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
HELPER = "com/simibubi/create/foundation/block/RemovedBlockEntities"
SMART_BE = "com/simibubi/create/foundation/blockEntity/SmartBlockEntity"
MULTI_STATE_BE = "com/copycatsplus/copycats/foundation/copycat/multistate/MultiStateCopycatBlockEntity"

# Blocks that look up their own block entity in affectNeighborsAfterRemoval, and how many lookups each one has.
TARGETS: dict[str, int] = {
    # Create
    "com/simibubi/create/content/logistics/vault/ItemVaultBlock": 1,
    "com/simibubi/create/content/fluids/tank/FluidTankBlock": 1,
    "com/simibubi/create/content/fluids/drain/ItemDrainBlock": 1,
    "com/simibubi/create/content/schematics/table/SchematicTableBlock": 1,
    "com/simibubi/create/content/schematics/cannon/SchematicannonBlock": 1,
    "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlock": 1,
    "com/simibubi/create/content/decoration/placard/PlacardBlock": 1,
    "com/simibubi/create/content/decoration/copycat/CopycatBlock": 1,
    "com/simibubi/create/content/redstone/link/controller/LecternControllerBlock": 1,
    # Create: Connected
    "com/hlysine/create_connected/content/itemsilo/ItemSiloBlock": 1,
    "com/hlysine/create_connected/content/fluidvessel/FluidVesselBlock": 1,
    "com/hlysine/create_connected/content/linkedtransmitter/LinkedAnalogLeverBlock": 1,
    "com/hlysine/create_connected/content/linkedtransmitter/LinkedButtonBlock": 2,
    "com/hlysine/create_connected/content/linkedtransmitter/LinkedLeverBlock": 2,
    # Create: Diesel Generators
    "com/jesz/createdieselgenerators/content/bulk_fermenter/BulkFermenterBlock": 1,
    "com/jesz/createdieselgenerators/content/distillation/DistillationTankBlock": 1,
    "com/jesz/createdieselgenerators/content/oil_barrel/OilBarrelBlock": 1,
    "com/jesz/createdieselgenerators/content/turret/ChemicalTurretBlock": 1,
    "com/jesz/createdieselgenerators/content/diesel_engine/normal/DieselEngineBlock": 1,
    "com/jesz/createdieselgenerators/content/diesel_engine/modular/ModularDieselEngineBlock": 2,
    "com/jesz/createdieselgenerators/content/diesel_engine/huge/HugeDieselEngineBlock": 1,
    # Other addons
    "com/copycatsplus/copycats/foundation/copycat/ICopycatBlock": 1,
    "com/copycatsplus/copycats/foundation/copycat/multistate/IMultiStateCopycatBlock": 1,
    "com/mrh0/createaddition/blocks/modular_accumulator/ModularAccumulatorBlock": 1,
    "com/railwayteam/railways/content/fuel/tank/FuelTankBlock": 1,
    "com/railwayteam/railways/content/custom_tracks/generic_crossing/GenericCrossingBlock": 1,
    "com/tom/createores/block/MultiblockController": 1,
    "de/mrjulsen/crn/block/NavigatorLecternBlock": 1,
}

HELPER_SOURCE = r"""
package com.simibubi.create.foundation.block;

import java.lang.ref.SoftReference;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;

/** Added by patch_create_removed_block_entity_drops_26_4.py. Server thread only. */
public final class RemovedBlockEntities {
    // Soft: does not keep a closed world in memory. A map: removing one block can remove others before it is done.
    private static final Map<Long, SoftReference<BlockEntity>> REMOVED = new HashMap<>();
    private static long tick;

    private RemovedBlockEntities() {
    }

    public static void remember(BlockEntity blockEntity) {
        Level level = blockEntity.getLevel();
        if (level == null || level.isClientSide()) {
            return;
        }
        long now = level.getGameTime();
        if (now != tick) {
            REMOVED.clear();
            tick = now;
        }
        REMOVED.put(blockEntity.getBlockPos().asLong(), new SoftReference<>(blockEntity));
    }

    /** Start of affectNeighborsAfterRemoval: a contraption or sub-level that takes the block keeps its content. */
    public static void begin(BlockPos pos, boolean moving) {
        if (moving) {
            forget(pos);
        }
    }

    public static void forget(BlockPos pos) {
        REMOVED.remove(pos.asLong());
    }

    public static BlockEntity getBlockEntity(BlockGetter level, BlockPos pos) {
        BlockEntity present = level.getBlockEntity(pos);
        if (present != null) {
            return present;
        }
        SoftReference<BlockEntity> reference = REMOVED.get(pos.asLong());
        BlockEntity removed = reference == null ? null : reference.get();
        return removed != null && removed.getLevel() == level ? removed : null;
    }

    public static Object getBlockEntity(Object block, BlockGetter level, BlockPos pos, Class<?> type) {
        BlockEntity blockEntity = getBlockEntity(level, pos);
        return type.isInstance(blockEntity) ? blockEntity : null;
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    public static Optional getBlockEntityOptional(IBE block, BlockGetter level, BlockPos pos) {
        return Optional.ofNullable(getBlockEntity(block, level, pos, block.getBlockEntityClass()));
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    public static void withBlockEntityDo(IBE block, BlockGetter level, BlockPos pos, Consumer action) {
        getBlockEntityOptional(block, level, pos).ifPresent(action);
    }
}
"""

# Just enough of the game to compile the class above; none of this goes into the jar.
STUBS = {
    "net/minecraft/core/BlockPos": "public class BlockPos { public long asLong() { return 0; } }",
    "net/minecraft/world/level/BlockGetter": (
        "public interface BlockGetter { net.minecraft.world.level.block.entity.BlockEntity getBlockEntity("
        "net.minecraft.core.BlockPos pos); }"),
    "net/minecraft/world/level/Level": (
        "public abstract class Level implements BlockGetter { public boolean isClientSide() { return false; } "
        "public long getGameTime() { return 0; } }"),
    "net/minecraft/world/level/block/entity/BlockEntity": (
        "public abstract class BlockEntity { public net.minecraft.world.level.Level getLevel() { return null; } "
        "public net.minecraft.core.BlockPos getBlockPos() { return null; } }"),
    "com/simibubi/create/foundation/block/IBE": "public interface IBE<T> { Class<T> getBlockEntityClass(); }",
}

PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

/** args: check|apply, folder with the classes, output folder, helper, SmartBlockEntity, MultiState BE, then class=lookups... */
public class RemovedBlockEntityPatcher {
    static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String GETTER_POS = "Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;";
    static final String POS = "Lnet/minecraft/core/BlockPos;";
    static final String IBE = "Lcom/simibubi/create/foundation/block/IBE;";
    static String helper;

    public static void main(String[] a) throws Exception {
        boolean apply = a[0].equals("apply");
        Path in = Path.of(a[1]), out = Path.of(a[2]);
        helper = a[3];
        int patched = 0, unpatched = 0;
        List<String> classes = new ArrayList<>(List.of(a[4], a[5]));
        Map<String, Integer> lookups = new LinkedHashMap<>();
        for (String s : Arrays.asList(a).subList(6, a.length)) {
            String[] p = s.split("=");
            lookups.put(p[0], Integer.parseInt(p[1]));
            classes.add(p[0]);
        }
        for (String name : classes) {
            ClassNode cn = read(Files.readAllBytes(in.resolve(name + ".class")));
            if (!cn.name.equals(name)) throw new IllegalStateException("WRONG_CLASS " + cn.name);
            int state = name.equals(a[4]) ? smart(cn, false) : name.equals(a[5]) ? multiState(cn, false) : block(cn, lookups.get(name), false);
            if (state == 1) { patched++; continue; }
            unpatched++;
            if (!apply) { System.out.println("UNPATCHED " + name); continue; }
            int edits = name.equals(a[4]) ? smart(cn, true) : name.equals(a[5]) ? multiState(cn, true) : block(cn, lookups.get(name), true);
            byte[] bytes = write(cn);
            ClassNode again = read(bytes);
            int after = name.equals(a[4]) ? smart(again, false) : name.equals(a[5]) ? multiState(again, false) : block(again, lookups.get(name), false);
            if (after != 1) throw new IllegalStateException("POSTCONDITION " + name);
            Path target = out.resolve(name + ".class");
            Files.createDirectories(target.getParent());
            Files.write(target, bytes);
        }
        System.out.println("classes patched=" + patched + (apply ? " changed=" : " unpatched=") + unpatched);
        if (!apply && unpatched > 0) System.exit(1);
    }

    static ClassNode read(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] write(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] b = cw.toByteArray();
        ClassNode check = read(b);
        for (MethodNode m : check.methods) new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
        return b;
    }

    static MethodNode method(ClassNode cn, String name, String descStart) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.startsWith(descStart) && (m.access & Opcodes.ACC_BRIDGE) == 0) {
                if (found != null) throw new IllegalStateException("TWO_METHODS " + cn.name + "." + name);
                found = m;
            }
        }
        if (found == null) throw new IllegalStateException("MISSING_METHOD " + cn.name + "." + name);
        return found;
    }

    static boolean calls(AbstractInsnNode n, String name) {
        return n instanceof MethodInsnNode m && m.owner.equals(helper) && m.name.equals(name);
    }

    static MethodInsnNode call(String name, String desc) {
        return new MethodInsnNode(Opcodes.INVOKESTATIC, helper, name, desc, false);
    }

    /** All three return 1 for patched and 0 for unpatched, and throw on anything else. */
    static int smart(ClassNode cn, boolean edit) {
        MethodNode m = method(cn, "preRemoveSideEffects", "(");
        int done = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (calls(n, "remember")) done++;
            if (edit && n.getOpcode() == Opcodes.RETURN) {
                m.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.insertBefore(n, call("remember", "(L" + BE + ";)V"));
            }
        }
        return done > 0 ? 1 : 0;
    }

    static int multiState(ClassNode cn, boolean edit) {
        MethodNode m = method(cn, "invalidate", "()V");
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode c && c.name.equals("clear") && c.owner.endsWith("/MaterialItemStorage")) {
                if (edit) {
                    AbstractInsnNode get = c.getPrevious(), self = get.getPrevious();
                    if (!(get instanceof MethodInsnNode g && g.name.equals("getMaterialItemStorage")) || self.getOpcode() != Opcodes.ALOAD)
                        throw new IllegalStateException("UNEXPECTED_CLEAR " + cn.name);
                    m.instructions.remove(self);
                    m.instructions.remove(get);
                    m.instructions.remove(c);
                }
                return 0;
            }
        }
        return 1;
    }

    static int block(ClassNode cn, int expected, boolean edit) {
        // (BlockState, ServerLevel, BlockPos, boolean[, handler])V: the position is local variable 3.
        MethodNode m = method(cn, "affectNeighborsAfterRemoval", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;" + POS + "Z");
        int raw = 0, done = 0, begins = 0, forgets = 0, returns = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 3) throw new IllegalStateException("POS_CHANGED " + cn.name);
            if (n.getOpcode() == Opcodes.RETURN) {
                returns++;
                if (edit) {
                    m.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                    m.instructions.insertBefore(n, call("forget", "(" + POS + ")V"));
                }
            }
            if (!(n instanceof MethodInsnNode c)) continue;
            if (c.owner.equals(helper)) {
                if (c.name.equals("forget")) forgets++; else if (c.name.equals("begin")) begins++; else done++;
                continue;
            }
            InsnList with = new InsnList();
            AbstractInsnNode posArg = c.getPrevious();
            if (c.name.equals("getBlockEntity") && c.desc.equals("(" + POS + ")L" + BE + ";")) {
                with.add(call("getBlockEntity", "(" + GETTER_POS + ")L" + BE + ";"));
            } else if (c.name.equals("getBlockEntityOptional") && c.desc.equals("(" + GETTER_POS + ")Ljava/util/Optional;")) {
                with.add(call("getBlockEntityOptional", "(" + IBE + GETTER_POS + ")Ljava/util/Optional;"));
            } else if (c.name.equals("withBlockEntityDo") && c.desc.equals("(" + GETTER_POS + "Ljava/util/function/Consumer;)V")) {
                with.add(call("withBlockEntityDo", "(" + IBE + GETTER_POS + "Ljava/util/function/Consumer;)V"));
                // Before the call: the position, what the lambda captured, the lambda.
                int captured = posArg instanceof InvokeDynamicInsnNode d ? Type.getArgumentTypes(d.desc).length : 0;
                for (int i = 0; i <= captured; i++) posArg = posArg.getPrevious();
            } else if (c.name.equals("getCopycatBlockEntity") && c.desc.startsWith("(" + GETTER_POS + ")")) {
                Type type = Type.getReturnType(c.desc);
                with.add(new LdcInsnNode(type));
                with.add(call("getBlockEntity", "(Ljava/lang/Object;" + GETTER_POS + "Ljava/lang/Class;)Ljava/lang/Object;"));
                with.add(new TypeInsnNode(Opcodes.CHECKCAST, type.getInternalName()));
            } else {
                continue;
            }
            if (!(posArg instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3))
                throw new IllegalStateException("NOT_OWN_POSITION " + cn.name + " " + c.name);
            raw++;
            if (edit) {
                m.instructions.insertBefore(c, with);
                m.instructions.remove(c);
            }
        }
        if (edit) {
            InsnList start = new InsnList();
            start.add(new VarInsnNode(Opcodes.ALOAD, 3));
            start.add(new VarInsnNode(Opcodes.ILOAD, 4));
            start.add(call("begin", "(" + POS + "Z)V"));
            m.instructions.insert(start);
        }
        if (raw == expected && done == 0 && begins == 0 && forgets == 0) return 0;
        if (raw == 0 && done == expected && begins == 1 && forgets == returns) return 1;
        throw new IllegalStateException("UNEXPECTED_CODE " + cn.name + " raw=" + raw + " done=" + done + " begins=" + begins + " forgets=" + forgets + " returns=" + returns);
    }
}
"""


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def compile_java(javac: str, sources: dict[str, str], out: Path, *options: str) -> None:
    files = []
    for name, text in sources.items():
        path = out.parent / (out.name + "_src") / f"{name}.java"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.lstrip(), encoding="utf-8")
        files.append(str(path))
    out.mkdir(parents=True, exist_ok=True)
    res = run([javac, "-encoding", "UTF-8", "-proc:none", *options, "-d", str(out), *files])
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def build_helper(javac: str, wd: Path) -> bytes:
    sources = {name: f"package {name.rsplit('/', 1)[0].replace('/', '.')};\n{body}\n" for name, body in STUBS.items()}
    sources[HELPER] = HELPER_SOURCE
    out = wd / "helper"
    compile_java(javac, sources, out, "--release", "25", "-g:none")
    return (out / f"{HELPER}.class").read_bytes()


def write_jar(jar: Path, replacements: dict[str, bytes], helper: bytes) -> None:
    """Change a copy and move it over the jar at the end, so a failure leaves the old jar."""
    tmp = jar.with_name(jar.name + ".patching")
    try:
        shutil.copyfile(jar, tmp)
        entry = f"{HELPER}.class"
        with zipfile.ZipFile(tmp) as zf:
            has_helper = entry in zf.namelist()
        if has_helper:
            replacements = {**replacements, entry: helper}
        rewrite_jar_atomic(tmp, replacements)
        if not has_helper:
            info = zipfile.ZipInfo(entry, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            with zipfile.ZipFile(tmp, "a", compresslevel=6) as zf:
                zf.writestr(info, helper)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar)
    finally:
        tmp.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()
    jar = args.target / TARGET_JAR_NAME if args.target.is_dir() else args.target
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_removed_be_") as td:
        wd = Path(td)
        with zipfile.ZipFile(jar) as zf:
            names = set(zf.namelist())
            if any(is_signature_entry(name) for name in names):
                print(f"ERROR: {jar.name} is signed", file=sys.stderr)
                return 2
            has_helper = f"{HELPER}.class" in names
            for name in (SMART_BE, MULTI_STATE_BE, *TARGETS):
                if f"{name}.class" not in names:
                    print(f"ERROR: missing class {name}", file=sys.stderr)
                    return 2
                path = wd / "in" / f"{name}.class"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(zf.read(f"{name}.class"))
        compile_java(javac, {"RemovedBlockEntityPatcher": PATCHER_SOURCE}, wd / "patcher", "-cp", asm)
        res = run([java, "-cp", os.pathsep.join([str(wd / "patcher"), asm]), "RemovedBlockEntityPatcher",
                   "check" if args.check else "apply", str(wd / "in"), str(wd / "out"), HELPER, SMART_BE, MULTI_STATE_BE,
                   *(f"{name}={count}" for name, count in TARGETS.items())])
        print(f"{'CHECK' if args.check else 'APPLY'} {jar.name}: {res.stdout.strip()}")
        if res.returncode not in (0, 1) or res.stderr.strip():
            print(f"ERROR: {res.stderr.strip()}", file=sys.stderr)
            return 2
        if args.check:
            if not has_helper:
                print(f"UNPATCHED: no {HELPER}")
            return 0 if res.returncode == 0 and has_helper else 1
        out = wd / "out"
        changed = {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*.class"))} if out.is_dir() else {}
        if changed or not has_helper:
            write_jar(jar, changed, build_helper(javac, wd))
        print(f"OK {jar.name} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
