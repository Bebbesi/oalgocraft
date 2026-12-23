#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for Malum activator NPE and IE barrel AIOOBE (MC 26.4).

Fixes two bugs caught live on Shard B Run 5 (entity_batch_016):
  1. --target malum (malum-26.4-1.8.2.jar) — P0 fatal server crash:
     - com/sammy/malum/common/entity/activator/BlockRiteEffectActivatorEntity#triggerRiteEffect:
       When spawned/loaded without a RiteEffect NBT tag, `this.effect` is null and
       `tick() -> triggerRiteEffect(...)` immediately crashes the server with NPE on
       `this.effect.applyEffect(...)`. Prepend `if (this.effect == null) { this.discard(); return false; }`
       with an explicit F_SAME FrameNode (ClassWriter.COMPUTE_MAXS only).
     - com/sammy/malum/common/entity/activator/EntityRiteEffectActivatorEntity#lambda$collect$0:
       Defensive mirror guard `if (this.effect == null) { this.discard(); return; }`
       before `this.effect.tryApplyEffect(...)` / `getImpactSound()`.
  2. --target ie (ImmersiveEngineering-Suite-26.4.jar, preserves PR #325) — P1 NBT load crash:
     - blusunrize/immersiveengineering/common/blocks/wooden/WoodenBarrelBlockEntity#readCustomNBT:
       When an IE barrel / barrel minecart loads without `sideConfig` NBT, the fallback
       allocated `new int[]{-1, 0}` and immediately indexed `IOSideConfig.VALUES[-1]`
       (ArrayIndexOutOfBoundsException: Index -1 out of bounds for length 3).
       Replace the fallback constants `{-1, 0}` with `{2, 1}` (`IOSideConfig.OUTPUT.ordinal()`,
       `IOSideConfig.INPUT.ordinal()`), matching `WoodenBarrelBlockEntity.<init>`
       (`Direction.DOWN -> OUTPUT`, `Direction.UP -> INPUT`).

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

MALUM_BLOCK_ENTRY = "com/sammy/malum/common/entity/activator/BlockRiteEffectActivatorEntity.class"
MALUM_ENTITY_ENTRY = "com/sammy/malum/common/entity/activator/EntityRiteEffectActivatorEntity.class"
IE_BARREL_ENTRY = "blusunrize/immersiveengineering/common/blocks/wooden/WoodenBarrelBlockEntity.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class PatchMalumAndIe {
    private static final String MALUM_BLOCK_OWNER = "com/sammy/malum/common/entity/activator/BlockRiteEffectActivatorEntity";
    private static final String MALUM_BLOCK_EFFECT_DESC = "Lcom/sammy/malum/core/systems/rite/effect/SpiritRiteBlockEffect;";
    private static final String MALUM_ENTITY_OWNER = "com/sammy/malum/common/entity/activator/EntityRiteEffectActivatorEntity";
    private static final String MALUM_ENTITY_EFFECT_DESC = "Lcom/sammy/malum/core/systems/rite/effect/SpiritRiteEntityEffect;";
    private static final String IE_BARREL_OWNER = "blusunrize/immersiveengineering/common/blocks/wooden/WoodenBarrelBlockEntity";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isAlo(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == var;
    }

    private static boolean isGetEffect(AbstractInsnNode n, String owner, String desc) {
        if (!(n instanceof FieldInsnNode)) return false;
        FieldInsnNode fi = (FieldInsnNode) n;
        return fi.getOpcode() == Opcodes.GETFIELD
            && owner.equals(fi.owner)
            && "effect".equals(fi.name)
            && desc.equals(fi.desc);
    }

    private static boolean isDiscard(AbstractInsnNode n, String owner) {
        if (!(n instanceof MethodInsnNode)) return false;
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && owner.equals(mi.owner)
            && "discard".equals(mi.name)
            && "()V".equals(mi.desc);
    }

    // Patch BlockRiteEffectActivatorEntity.triggerRiteEffect(ServerLevel, BlockPos)Z
    // Returns: 0 = already patched, 1 = unpatched (patched if !checkOnly), 2 = mismatch
    private static int processMalumBlock(ClassNode cn, boolean checkOnly) {
        if (!MALUM_BLOCK_OWNER.equals(cn.name)) return 2;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("triggerRiteEffect".equals(m.name)
                && "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z".equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) return 2;

        AbstractInsnNode i0 = nextReal(mn.instructions.getFirst());
        if (i0 == null) return 2;

        // Already patched:
        // ALOAD 0; GETFIELD effect; IFNONNULL L; ALOAD 0; INVOKEVIRTUAL discard; ICONST_0; IRETURN
        if (isAlo(i0, 0)) {
            AbstractInsnNode i1 = nextReal(i0.getNext());
            AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
            AbstractInsnNode i3 = i2 != null ? nextReal(i2.getNext()) : null;
            AbstractInsnNode i4 = i3 != null ? nextReal(i3.getNext()) : null;
            AbstractInsnNode i5 = i4 != null ? nextReal(i4.getNext()) : null;
            AbstractInsnNode i6 = i5 != null ? nextReal(i5.getNext()) : null;
            if (isGetEffect(i1, MALUM_BLOCK_OWNER, MALUM_BLOCK_EFFECT_DESC)
                && i2 instanceof JumpInsnNode && i2.getOpcode() == Opcodes.IFNONNULL
                && isAlo(i3, 0)
                && isDiscard(i4, MALUM_BLOCK_OWNER)
                && i5 != null && i5.getOpcode() == Opcodes.ICONST_0
                && i6 != null && i6.getOpcode() == Opcodes.IRETURN) {
                return 0;
            }
            return 2;
        }

        // Unpatched entry:
        // ALOAD 1; ALOAD 2; INVOKEVIRTUAL ServerLevel.getBlockState; ASTORE 3; ALOAD 0; GETFIELD effect
        AbstractInsnNode i1 = nextReal(i0.getNext());
        AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
        AbstractInsnNode i3 = i2 != null ? nextReal(i2.getNext()) : null;
        AbstractInsnNode i4 = i3 != null ? nextReal(i3.getNext()) : null;
        AbstractInsnNode i5 = i4 != null ? nextReal(i4.getNext()) : null;
        if (isAlo(i0, 1) && isAlo(i1, 2)
            && i2 instanceof MethodInsnNode && "getBlockState".equals(((MethodInsnNode) i2).name)
            && i3 instanceof VarInsnNode && i3.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) i3).var == 3
            && isAlo(i4, 0)
            && isGetEffect(i5, MALUM_BLOCK_OWNER, MALUM_BLOCK_EFFECT_DESC)) {
            if (!checkOnly) {
                LabelNode nonNullLabel = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, MALUM_BLOCK_OWNER, "effect", MALUM_BLOCK_EFFECT_DESC));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullLabel));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MALUM_BLOCK_OWNER, "discard", "()V", false));
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new InsnNode(Opcodes.IRETURN));
                guard.add(nonNullLabel);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(i0, guard);
            }
            return 1;
        }
        return 2;
    }

    // Patch EntityRiteEffectActivatorEntity.lambda$collect$0(ServerLevel, LivingEntity)V
    // Returns: 0 = already patched, 1 = unpatched (patched if !checkOnly), 2 = mismatch
    private static int processMalumEntity(ClassNode cn, boolean checkOnly) {
        if (!MALUM_ENTITY_OWNER.equals(cn.name)) return 2;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("lambda$collect$0".equals(m.name)
                && "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/LivingEntity;)V".equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) return 2;

        AbstractInsnNode i0 = nextReal(mn.instructions.getFirst());
        AbstractInsnNode i1 = i0 != null ? nextReal(i0.getNext()) : null;
        AbstractInsnNode i2 = i1 != null ? nextReal(i1.getNext()) : null;
        AbstractInsnNode i3 = i2 != null ? nextReal(i2.getNext()) : null;
        AbstractInsnNode i4 = i3 != null ? nextReal(i3.getNext()) : null;
        AbstractInsnNode i5 = i4 != null ? nextReal(i4.getNext()) : null;
        if (!isAlo(i0, 0) || !isGetEffect(i1, MALUM_ENTITY_OWNER, MALUM_ENTITY_EFFECT_DESC)) return 2;

        // Already patched:
        // ALOAD 0; GETFIELD effect; IFNONNULL L; ALOAD 0; INVOKEVIRTUAL discard; RETURN
        if (i2 instanceof JumpInsnNode && i2.getOpcode() == Opcodes.IFNONNULL
            && isAlo(i3, 0)
            && isDiscard(i4, MALUM_ENTITY_OWNER)
            && i5 != null && i5.getOpcode() == Opcodes.RETURN) {
            return 0;
        }

        // Unpatched:
        // ALOAD 0; GETFIELD effect; ALOAD 1; ALOAD 2; INVOKEVIRTUAL SpiritRiteEntityEffect.tryApplyEffect
        if (isAlo(i2, 1) && isAlo(i3, 2)
            && i4 instanceof MethodInsnNode
            && "tryApplyEffect".equals(((MethodInsnNode) i4).name)) {
            if (!checkOnly) {
                LabelNode nonNullLabel = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, MALUM_ENTITY_OWNER, "effect", MALUM_ENTITY_EFFECT_DESC));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullLabel));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MALUM_ENTITY_OWNER, "discard", "()V", false));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(nonNullLabel);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(i0, guard);
            }
            return 1;
        }
        return 2;
    }

    // Patch WoodenBarrelBlockEntity.readCustomNBT(CompoundTag, boolean, HolderLookup$Provider)V
    // Fallback array: new int[]{-1, 0} -> new int[]{2, 1} (OUTPUT, INPUT)
    // Returns: 0 = already patched, 1 = unpatched (patched if !checkOnly), 2 = mismatch
    private static int processIeBarrel(ClassNode cn, boolean checkOnly) {
        if (!IE_BARREL_OWNER.equals(cn.name)) return 2;
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("readCustomNBT".equals(m.name)
                && "(Lnet/minecraft/nbt/CompoundTag;ZLnet/minecraft/core/HolderLookup$Provider;)V".equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) return 2;

        int unpatchedHits = 0;
        int patchedHits = 0;
        AbstractInsnNode targetVal0 = null;
        AbstractInsnNode targetVal1 = null;

        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            // Pattern:
            // ICONST_2; NEWARRAY T_INT; DUP; ICONST_0; <val0>; IASTORE; DUP; ICONST_1; <val1>; IASTORE; ASTORE 4
            if (cur.getOpcode() != Opcodes.ICONST_2) continue;
            AbstractInsnNode n1 = nextReal(cur.getNext());
            if (!(n1 instanceof IntInsnNode) || n1.getOpcode() != Opcodes.NEWARRAY || ((IntInsnNode) n1).operand != Opcodes.T_INT) continue;
            AbstractInsnNode n2 = nextReal(n1.getNext());
            AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null;
            AbstractInsnNode n4 = n3 != null ? nextReal(n3.getNext()) : null;
            AbstractInsnNode n5 = n4 != null ? nextReal(n4.getNext()) : null;
            AbstractInsnNode n6 = n5 != null ? nextReal(n5.getNext()) : null;
            AbstractInsnNode n7 = n6 != null ? nextReal(n6.getNext()) : null;
            AbstractInsnNode n8 = n7 != null ? nextReal(n7.getNext()) : null;
            AbstractInsnNode n9 = n8 != null ? nextReal(n8.getNext()) : null;
            AbstractInsnNode n10 = n9 != null ? nextReal(n9.getNext()) : null;
            if (n10 == null) continue;
            if (n2.getOpcode() == Opcodes.DUP
                && n3.getOpcode() == Opcodes.ICONST_0
                && n5.getOpcode() == Opcodes.IASTORE
                && n6.getOpcode() == Opcodes.DUP
                && n7.getOpcode() == Opcodes.ICONST_1
                && n9.getOpcode() == Opcodes.IASTORE
                && n10 instanceof VarInsnNode && n10.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) n10).var == 4) {
                if (n4.getOpcode() == Opcodes.ICONST_M1 && n8.getOpcode() == Opcodes.ICONST_0) {
                    unpatchedHits++;
                    targetVal0 = n4;
                    targetVal1 = n8;
                } else if (n4.getOpcode() == Opcodes.ICONST_2 && n8.getOpcode() == Opcodes.ICONST_1) {
                    patchedHits++;
                }
            }
        }

        if (patchedHits == 1 && unpatchedHits == 0) {
            return 0;
        }
        if (unpatchedHits == 1 && patchedHits == 0 && targetVal0 != null && targetVal1 != null) {
            if (!checkOnly) {
                mn.instructions.set(targetVal0, new InsnNode(Opcodes.ICONST_2));
                mn.instructions.set(targetVal1, new InsnNode(Opcodes.ICONST_1));
            }
            return 1;
        }
        return 2;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: PatchMalumAndIe <malum-block|malum-entity|ie-barrel> <check|patch> <inClass> <outClass>");
            System.exit(2);
        }
        String kind = args[0];
        boolean checkOnly = "check".equals(args[1]);
        byte[] raw = Files.readAllBytes(Path.of(args[2]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int rc;
        switch (kind) {
            case "malum-block" -> rc = processMalumBlock(cn, checkOnly);
            case "malum-entity" -> rc = processMalumEntity(cn, checkOnly);
            case "ie-barrel" -> rc = processIeBarrel(cn, checkOnly);
            default -> {
                System.err.println("Unknown kind: " + kind);
                System.exit(2);
                return;
            }
        }
        if (rc == 2) {
            System.err.println("Bytecode precondition mismatch for " + kind + " (" + cn.name + ")");
            System.exit(2);
        }
        if (rc == 0) {
            System.out.println("ALREADY_PATCHED " + kind);
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED " + kind);
            System.exit(1);
        }
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Path.of(args[3]), cw.toByteArray());
        System.out.println("PATCHED " + kind);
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


def rewrite_jar_deterministically(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                out_info.compress_type = info.compress_type
                out_info.external_attr = info.external_attr
                out_info.create_system = info.create_system
                out_info.flag_bits = info.flag_bits & ~0x08
                if info.filename.startswith(("META-INF/jars/", "META-INF/jarjar/")) and info.filename.endswith(".jar"):
                    out_info.compress_type = zipfile.ZIP_STORED
                if info.filename in replacements:
                    seen.add(info.filename)
                    out_info.date_time = FIXED_ZIP_TIME
                    data = replacements[info.filename]
                zout.writestr(out_info, data)
            missing = set(replacements.keys()) - seen
            if missing:
                raise RuntimeError(f"Entries not found in JAR: {sorted(missing)}")
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_target(target: str, jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 1

    if target == "malum":
        jobs = [
            ("malum-block", MALUM_BLOCK_ENTRY),
            ("malum-entity", MALUM_ENTITY_ENTRY),
        ]
    elif target == "ie":
        jobs = [
            ("ie-barrel", IE_BARREL_ENTRY),
        ]
    else:
        print(f"ERROR: unknown target: {target}", file=sys.stderr)
        return 2

    orig_classes: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for _, entry in jobs:
            try:
                orig_classes[entry] = zf.read(entry)
            except KeyError:
                print(f"ERROR: {entry} not found in {jar_path}", file=sys.stderr)
                return 2

    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_jars = find_asm_jars(asm_dir)
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="patch_malum_ie_") as tmpdir:
        tmp = Path(tmpdir)
        src_file = tmp / "PatchMalumAndIe.java"
        src_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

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
        replacements: dict[str, bytes] = {}
        any_unpatched = False

        for idx, (kind, entry) in enumerate(jobs):
            in_cls = tmp / f"in_{idx}.class"
            out_cls = tmp / f"out_{idx}.class"
            in_cls.write_bytes(orig_classes[entry])
            run = subprocess.run(
                [java, "-cp", f"{asm_cp}{cp_sep}{tmp}", "PatchMalumAndIe", kind, mode, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
            )
            if run.stdout:
                print(run.stdout.strip())
            if run.stderr:
                print(run.stderr.strip(), file=sys.stderr)
            if run.returncode == 2:
                return 2
            if check_only:
                if run.returncode == 1:
                    any_unpatched = True
                elif run.returncode != 0:
                    return run.returncode
            else:
                if run.returncode != 0:
                    return run.returncode
                if out_cls.is_file():
                    replacements[entry] = out_cls.read_bytes()

        if check_only:
            return 1 if any_unpatched else 0
        if not replacements:
            return 0
        rewrite_jar_deterministically(jar_path, replacements)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch Malum activator NPE and IE WoodenBarrel AIOOBE (MC 26.4).")
    parser.add_argument("--target", required=True, choices=("malum", "ie"), help="Target mod suite")
    parser.add_argument("--jar", required=True, type=Path, help="Path to target JAR")
    parser.add_argument("--check", action="store_true", help="Check status only (0=patched, 1=unpatched, 2=mismatch)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args(argv)
    return run_target(args.target, args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
