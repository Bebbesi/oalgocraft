#!/usr/bin/env python3
"""p3k: Fix MC 26.4 LootParams$Builder.create(ContextKeySet) server crashes (Batch 2).

Root cause:
  MC 26.4 ``ContextMap$Builder.buildAndValidate(ContextKeySet)`` strictly enforces
  both ``allowed()`` and ``required()`` keys on ``LootParams$Builder.create(...)``
  and throws ``IllegalArgumentException`` on any disallowed or missing required
  parameter, crashing the server tick loop.

Fixes (OW2 ASM 9.x + CheckClassAdapter + Analyzer<BasicVerifier>, content-matched,
deterministic, idempotent, zero overlap with existing patchers):

  1. ``dungeonsdelight-neoforge-26.4-1.5.2.jar``:
     - ``RotbulbCropBlock#spawnMonsterYam(ServerLevel, BlockPos)V``:
       Removes disallowed ``.withParameter(LootContextParams.BLOCK_STATE, level.getBlockState(pos))``
       on ``LootContextParamSets.EMPTY`` (``dungeonsdelight:entities/monster_yam`` never reads ``BLOCK_STATE``).
     - ``WormouthBlock#useItemOn(...)InteractionResult``:
       Switches ``LootContextParamSets.EMPTY`` -> ``LootContextParamSets.GIFT`` (exact match
       ``required=[ORIGIN, THIS_ENTITY]`` for the provided ``ORIGIN`` + ``THIS_ENTITY``).

  2. ``supplementaries-26.1.2-4.0.3-neoforge.jar``:
     - ``DataDefinedCatchableMob$LootParam#tryDropping(ServerLevel, BlockPos, Entity)V``:
       Removes disallowed ``.withParameter(LootContextParams.BLOCK_STATE, level.getBlockState(pos))``
       on ``LootContextParamSets.GIFT`` and adds an entry ``if (entity == null) return;`` guard so
       ``GIFT``'s required ``THIS_ENTITY`` (and ``entity.spawnAtLocation``) can never fail on null.

  3. ``easy-villagers-neoforge-1.1.49+26.4.jar``,
     ``gravestone-neoforge-1.0.42+26.4.jar``,
     ``pipez-neoforge-1.2.33+26.4.jar``:
     - ``de/maxhenkel/{easyvillagers,gravestone,pipez}/corelib/inventory/ShulkerBoxInventory#fillWithLoot``:
       Chains ``.withParameter(LootContextParams.ORIGIN, player.position())`` after
       ``.withParameter(LootContextParams.THIS_ENTITY, player)`` (``player`` already null-checked
       at method entry) so ``LootContextParamSets.CHEST``'s required ``ORIGIN`` parameter is provided.

Usage:
  python -B patch_swarm_p3k_loot_params_batch2_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3k_loot_params_batch2_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DD_ROTBULB = "net/yirmiri/dungeonsdelight/common/block/RotbulbCropBlock.class"
DD_WORMOUTH = "net/yirmiri/dungeonsdelight/common/block/WormouthBlock.class"
SUPP_LOOT = "net/mehvahdjukaar/supplementaries/common/misc/mob_container/DataDefinedCatchableMob$LootParam.class"
MAXHENKEL_SHULKER_RE = re.compile(
    r"^de/maxhenkel/[^/]+/corelib/inventory/ShulkerBoxInventory\.class$"
)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchLootParamsBatch2 implements Opcodes {
    private static final String LOOT_BUILDER = "net/minecraft/world/level/storage/loot/LootParams$Builder";
    private static final String LOOT_PARAMS = "net/minecraft/world/level/storage/loot/parameters/LootContextParams";
    private static final String LOOT_SETS = "net/minecraft/world/level/storage/loot/parameters/LootContextParamSets";
    private static final String CONTEXT_KEY = "Lnet/minecraft/util/context/ContextKey;";
    private static final String CONTEXT_KEY_SET = "Lnet/minecraft/util/context/ContextKeySet;";
    private static final String WITH_PARAM_DESC = "(" + CONTEXT_KEY + "Ljava/lang/Object;)L" + LOOT_BUILDER + ";";
    private static final String CREATE_DESC = "(" + CONTEXT_KEY_SET + ")Lnet/minecraft/world/level/storage/loot/LootParams;";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String GET_BLOCK_STATE_DESC = "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";

    public static void main(String[] args) throws Exception {
        String mode = args[0];       // --check or --apply
        String kind = args[1];       // dd_rotbulb | dd_wormouth | supp_loot | maxhenkel_shulker
        Path clsPath = Path.of(args[2]);
        boolean checkOnly = "--check".equals(mode);

        byte[] orig = Files.readAllBytes(clsPath);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        int status; // 0 = already patched, 1 = needs patch / patched
        switch (kind) {
            case "dd_rotbulb" -> status = patchRotbulb(cn, checkOnly);
            case "dd_wormouth" -> status = patchWormouth(cn, checkOnly);
            case "supp_loot" -> status = patchSuppLoot(cn, checkOnly);
            case "maxhenkel_shulker" -> status = patchMaxHenkelShulker(cn, checkOnly);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if (status == 0) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH:" + status);
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(clsPath, out);
        System.out.println("PATCHED:" + status);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == op
                && owner.equals(f.owner)
                && name.equals(f.name)
                && desc.equals(f.desc);
    }

    private static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && owner.equals(m.owner)
                && name.equals(m.name)
                && desc.equals(m.desc);
    }

    private static boolean isVar(AbstractInsnNode n, int op, int varIdx) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == varIdx;
    }

    // Remove pattern:
    //   getstatic LootContextParams.BLOCK_STATE
    //   aload 1
    //   aload 2
    //   invokevirtual ServerLevel.getBlockState(BlockPos)BlockState
    //   invokevirtual LootParams$Builder.withParameter(ContextKey, Object)LootParams$Builder
    private static List<AbstractInsnNode> findBlockStateWithParam(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (!isField(insn, GETSTATIC, LOOT_PARAMS, "BLOCK_STATE", CONTEXT_KEY)) {
                continue;
            }
            AbstractInsnNode i1 = nextReal(insn.getNext());
            AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
            AbstractInsnNode i3 = i2 != null ? nextReal(i2.getNext()) : null;
            AbstractInsnNode i4 = i3 != null ? nextReal(i3.getNext()) : null;
            if (isVar(i1, ALOAD, 1)
                    && isVar(i2, ALOAD, 2)
                    && isMethod(i3, INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState", GET_BLOCK_STATE_DESC)
                    && isMethod(i4, INVOKEVIRTUAL, LOOT_BUILDER, "withParameter", WITH_PARAM_DESC)) {
                return List.of(insn, i1, i2, i3, i4);
            }
        }
        return null;
    }

    private static int patchRotbulb(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "spawnMonsterYam", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)V");
        boolean hasCreateEmpty = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isField(insn, GETSTATIC, LOOT_SETS, "EMPTY", CONTEXT_KEY_SET)) {
                AbstractInsnNode nx = nextReal(insn.getNext());
                if (isMethod(nx, INVOKEVIRTUAL, LOOT_BUILDER, "create", CREATE_DESC)) {
                    hasCreateEmpty = true;
                }
            }
        }
        if (!hasCreateEmpty) {
            throw new IllegalStateException("RotbulbCropBlock.spawnMonsterYam missing LootParams$Builder.create(EMPTY)");
        }
        List<AbstractInsnNode> seq = findBlockStateWithParam(mn);
        if (seq == null) {
            return 0;
        }
        if (!checkOnly) {
            for (AbstractInsnNode n : seq) {
                mn.instructions.remove(n);
            }
        }
        return 1;
    }

    private static int patchWormouth(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(
                cn,
                "useItemOn",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;"
                        + "Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
                        + "Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;"
                        + "Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;");
        FieldInsnNode emptyField = null;
        boolean hasGift = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isField(insn, GETSTATIC, LOOT_SETS, "EMPTY", CONTEXT_KEY_SET)) {
                AbstractInsnNode nx = nextReal(insn.getNext());
                if (isMethod(nx, INVOKEVIRTUAL, LOOT_BUILDER, "create", CREATE_DESC)) {
                    emptyField = (FieldInsnNode) insn;
                }
            } else if (isField(insn, GETSTATIC, LOOT_SETS, "GIFT", CONTEXT_KEY_SET)) {
                AbstractInsnNode nx = nextReal(insn.getNext());
                if (isMethod(nx, INVOKEVIRTUAL, LOOT_BUILDER, "create", CREATE_DESC)) {
                    hasGift = true;
                }
            }
        }
        if (emptyField == null && hasGift) {
            return 0;
        }
        if (emptyField == null) {
            throw new IllegalStateException("WormouthBlock.useItemOn missing LootParams$Builder.create(EMPTY)");
        }
        if (!checkOnly) {
            emptyField.name = "GIFT";
        }
        return 1;
    }

    private static boolean hasEntityNullGuard(MethodNode mn) {
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        if (!isVar(first, ALOAD, 3)) {
            return false;
        }
        AbstractInsnNode second = nextReal(first.getNext());
        if (!(second instanceof JumpInsnNode j) || j.getOpcode() != IFNONNULL) {
            return false;
        }
        AbstractInsnNode third = nextReal(second.getNext());
        return third != null && third.getOpcode() == RETURN;
    }

    private static int patchSuppLoot(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(
                cn,
                "tryDropping",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/Entity;)V");
        boolean hasCreateGift = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isField(insn, GETSTATIC, LOOT_SETS, "GIFT", CONTEXT_KEY_SET)) {
                AbstractInsnNode nx = nextReal(insn.getNext());
                if (isMethod(nx, INVOKEVIRTUAL, LOOT_BUILDER, "create", CREATE_DESC)) {
                    hasCreateGift = true;
                }
            }
        }
        if (!hasCreateGift) {
            throw new IllegalStateException("DataDefinedCatchableMob$LootParam.tryDropping missing create(GIFT)");
        }

        List<AbstractInsnNode> bsSeq = findBlockStateWithParam(mn);
        boolean hasGuard = hasEntityNullGuard(mn);
        int changes = (bsSeq != null ? 1 : 0) + (!hasGuard ? 1 : 0);
        if (changes == 0) {
            return 0;
        }
        if (!checkOnly) {
            if (bsSeq != null) {
                for (AbstractInsnNode n : bsSeq) {
                    mn.instructions.remove(n);
                }
            }
            if (!hasGuard) {
                AbstractInsnNode firstOp = nextReal(mn.instructions.getFirst());
                if (firstOp == null) {
                    throw new IllegalStateException("tryDropping has empty instructions");
                }
                InsnList guard = new InsnList();
                LabelNode lNonNull = new LabelNode();
                guard.add(new VarInsnNode(ALOAD, 3));
                guard.add(new JumpInsnNode(IFNONNULL, lNonNull));
                guard.add(new InsnNode(RETURN));
                guard.add(lNonNull);
                guard.add(new FrameNode(F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(firstOp, guard);
            }
        }
        return changes;
    }

    private static int patchMaxHenkelShulker(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(
                cn,
                "fillWithLoot",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/component/SeededContainerLoot;)V");
        boolean hasOrigin = false;
        boolean hasCreateChest = false;
        AbstractInsnNode afterThisEntityCall = null;

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isField(insn, GETSTATIC, LOOT_PARAMS, "ORIGIN", CONTEXT_KEY)) {
                hasOrigin = true;
            }
            if (isField(insn, GETSTATIC, LOOT_SETS, "CHEST", CONTEXT_KEY_SET)) {
                AbstractInsnNode nx = nextReal(insn.getNext());
                if (isMethod(nx, INVOKEVIRTUAL, LOOT_BUILDER, "create", CREATE_DESC)) {
                    hasCreateChest = true;
                }
            }
            if (isField(insn, GETSTATIC, LOOT_PARAMS, "THIS_ENTITY", CONTEXT_KEY)) {
                AbstractInsnNode i1 = nextReal(insn.getNext());
                AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
                if (isVar(i1, ALOAD, 1)
                        && isMethod(i2, INVOKEVIRTUAL, LOOT_BUILDER, "withParameter", WITH_PARAM_DESC)) {
                    afterThisEntityCall = i2;
                }
            }
        }

        if (!hasCreateChest) {
            throw new IllegalStateException(cn.name + ".fillWithLoot missing create(CHEST)");
        }
        if (hasOrigin) {
            return 0;
        }
        if (afterThisEntityCall == null) {
            throw new IllegalStateException(cn.name + ".fillWithLoot missing withParameter(THIS_ENTITY, player)");
        }
        if (!checkOnly) {
            InsnList addOrigin = new InsnList();
            addOrigin.add(new FieldInsnNode(GETSTATIC, LOOT_PARAMS, "ORIGIN", CONTEXT_KEY));
            addOrigin.add(new VarInsnNode(ALOAD, 1));
            addOrigin.add(new MethodInsnNode(INVOKEVIRTUAL, PLAYER, "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            addOrigin.add(new MethodInsnNode(INVOKEVIRTUAL, LOOT_BUILDER, "withParameter", WITH_PARAM_DESC, false));
            mn.instructions.insert(afterThisEntityCall, addOrigin);
        }
        return 1;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vcn = new ClassNode();
        cr.accept(vcn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def find_asm_classpath(explicit_dir: str | None) -> str:
    dirs: list[Path] = []
    if explicit_dir:
        dirs.append(Path(explicit_dir))
    for d in DEFAULT_ASM_DIRS:
        if d:
            dirs.append(Path(d))

    needed = ("asm-", "asm-tree-", "asm-analysis-", "asm-util-", "asm-commons-")
    for base in dirs:
        if not base.is_dir():
            continue
        jars: list[Path] = []
        for jar in sorted(base.rglob("*.jar")):
            name = jar.name.lower()
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            if any(name.startswith(pref) for pref in needed):
                jars.append(jar)
        if len(jars) >= 4:
            return os.pathsep.join(str(j) for j in jars)
    raise RuntimeError(
        "Could not locate OW2 ASM jars (asm, asm-tree, asm-analysis, asm-util). Pass --asm-dir."
    )


def compile_patcher(asm_cp: str, tmp: Path) -> str:
    src = tmp / "PatchLootParamsBatch2.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        ["javac", "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return f"{tmp}{os.pathsep}{asm_cp}"


def jar_targets(path: Path) -> list[tuple[str, str]]:
    """Return list of (kind, class_entry) matched in jar by content."""
    targets: list[tuple[str, str]] = []
    try:
        with zipfile.ZipFile(path, "r") as z:
            names = z.namelist()
            name_set = set(names)
            if DD_ROTBULB in name_set:
                targets.append(("dd_rotbulb", DD_ROTBULB))
            if DD_WORMOUTH in name_set:
                targets.append(("dd_wormouth", DD_WORMOUTH))
            if SUPP_LOOT in name_set:
                targets.append(("supp_loot", SUPP_LOOT))
            for n in sorted(names):
                if MAXHENKEL_SHULKER_RE.match(n):
                    targets.append(("maxhenkel_shulker", n))
    except zipfile.BadZipFile:
        return []
    return targets


def discover_jars(inputs: list[str]) -> list[tuple[Path, list[tuple[str, str]]]]:
    found: list[tuple[Path, list[tuple[str, str]]]] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            candidates = sorted(p.glob("*.jar"))
        elif p.is_file():
            candidates = [p]
        else:
            raise FileNotFoundError(f"Path not found: {raw}")
        for c in candidates:
            rc = c.resolve()
            if rc in seen:
                continue
            t = jar_targets(rc)
            if t:
                seen.add(rc)
                found.append((rc, t))
    return found


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".p3k_lp2_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                else:
                    data = zin.read(name)
                    zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    zi.compress_type = info.compress_type
                    zi.external_attr = info.external_attr
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="p3k LootParams$Builder.create(ContextKeySet) batch 2 patcher (DungeonsDelight, Supplementaries, Max Henkel corelib)"
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target jars need patching")
    mode.add_argument("--apply", action="store_true", help="Apply bytecode fixes in place")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    ap.add_argument("paths", nargs="+", help="Mods directory or jar path(s)")
    args = ap.parse_args(argv)

    try:
        discovered = discover_jars(args.paths)
        if not discovered:
            print("ERROR: No matching target jars found in provided path(s)", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    pending = 0
    with tempfile.TemporaryDirectory(prefix="p3k_lp2_") as td:
        tmp = Path(td)
        try:
            cp = compile_patcher(asm_cp, tmp)
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2

        for jar, targets in discovered:
            updates: dict[str, bytes] = {}
            needs_sites = 0
            try:
                with zipfile.ZipFile(jar, "r") as z:
                    for idx, (kind, entry) in enumerate(targets):
                        cls_file = tmp / f"cls_{idx}_{kind}.class"
                        cls_file.write_bytes(z.read(entry))
                        flag = "--check" if args.check else "--apply"
                        res = subprocess.run(
                            ["java", "-cp", cp, "PatchLootParamsBatch2", flag, kind, str(cls_file)],
                            capture_output=True,
                            text=True,
                        )
                        if res.returncode != 0:
                            raise RuntimeError(f"{entry}: {res.stderr.strip() or res.stdout.strip()}")
                        out = res.stdout.strip()
                        if out == "ALREADY_PATCHED":
                            continue
                        if out.startswith("NEEDS_PATCH:"):
                            needs_sites += int(out.split(":", 1)[1])
                        elif out.startswith("PATCHED:"):
                            needs_sites += int(out.split(":", 1)[1])
                            updates[entry] = cls_file.read_bytes()
                        else:
                            raise RuntimeError(f"Unexpected output for {entry}: {out}")
            except Exception as e:
                print(f"ERROR: {jar.name}: {e}", file=sys.stderr)
                return 2

            if args.check:
                if needs_sites > 0:
                    print(f"NEEDS_PATCH: {jar} (sites={needs_sites})")
                    pending += 1
                else:
                    print(f"ALREADY_PATCHED: {jar}")
            else:
                if updates:
                    try:
                        rewrite_jar(jar, updates)
                    except Exception as e:
                        print(f"ERROR: failed rewriting {jar}: {e}", file=sys.stderr)
                        return 2
                    print(f"PATCHED: {jar} (classes={len(updates)}, sites={needs_sites})")
                else:
                    print(f"ALREADY_PATCHED: {jar}")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
