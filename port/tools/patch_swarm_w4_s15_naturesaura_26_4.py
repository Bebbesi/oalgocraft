#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for NaturesAura-Suite-26.4.jar
(Wave 4 Slice 15 — deep audit follow-up to v25_s15).

Fixes proven runtime bugs verified in bytecode & MC 26.4 APIs:
  1. `de/ellpeck/naturesaura/recipes/AnimalSpawnerRecipe.makeEntity`:
     Null-checks `this.entity` before calling `EntityType.create(...)` (returns `null` instead of
     NPE when a recipe references an unknown/unloaded entity id).
  2. `de/ellpeck/naturesaura/blocks/tiles/BlockEntityAnimalSpawner.tick`:
     - Server path: null-checks spawned `Entity` before `level.addFreshEntity(entity)`.
     - Client path: null-checks `this.entityClient` before `.setPos(...)` and `.getBoundingBox()`.
  3. `de/ellpeck/naturesaura/items/ItemPetReviver$Events.onLivingDeath`:
     Removes the premature `tameable.remove(RemovalReason.DISCARDED)` before
     `tameable.getType().create(spawnLevel, EntitySpawnReason.EVENT)` so a failed cross-dimension
     entity creation does not permanently delete the pet before `if (spawnedPet == null) return;`
     (lines after `oalgo$safeRestore` already remove `tameable` once `spawnedPet` is added).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\NaturesAura-Suite-26.4.jar")

TARGET_CLASSES = (
    "de/ellpeck/naturesaura/recipes/AnimalSpawnerRecipe.class",
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntityAnimalSpawner.class",
    "de/ellpeck/naturesaura/items/ItemPetReviver$Events.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4S15NaturesAura {
    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] bytes = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(vcn.name, m);
        }
        return bytes;
    }

    static ClassNode read(Path p) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] patchAnimalSpawnerRecipe(ClassNode cn) throws Exception {
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("makeEntity")) continue;
            AbstractInsnNode first = m.instructions.getFirst();
            while (first != null && (first instanceof LineNumberNode || first instanceof LabelNode || first instanceof FrameNode)) {
                first = first.getNext();
            }
            if (first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                AbstractInsnNode nx = vi.getNext();
                if (nx instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("entity")) {
                    // Already guarded?
                    AbstractInsnNode n2 = nx.getNext();
                    if (n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                        return null;
                    }
                }
            }
            InsnList pre = new InsnList();
            LabelNode ok = new LabelNode();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/EntityType;"));
            pre.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            pre.add(new InsnNode(Opcodes.ACONST_NULL));
            pre.add(new InsnNode(Opcodes.ARETURN));
            pre.add(ok);
            pre.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[0]));
            m.instructions.insert(pre);
            return writeAndVerify(cn);
        }
        throw new IllegalStateException("makeEntity not found in AnimalSpawnerRecipe");
    }

    static byte[] patchBlockEntityAnimalSpawner(ClassNode cn) throws Exception {
        String sName = "oalgo$addFreshSafe";
        String sDesc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;)Z";
        String pName = "oalgo$setPosSafe";
        String pDesc = "(Lnet/minecraft/world/entity/Entity;DDD)V";
        String bName = "oalgo$getBoundingBoxSafe";
        String bDesc = "(Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/phys/AABB;";
        if (hasMethod(cn, sName, sDesc)) return null;

        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, sName, sDesc, null, null);
            InsnList il = h.instructions;
            LabelNode skip = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, skip));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "addFreshEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(skip);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/world/entity/Entity"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, pName, pDesc, null, null);
            InsnList il = h.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "setPos", "(DDD)V", false));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/entity/Entity", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 7;
            h.maxLocals = 7;
            cn.methods.add(h);
        }
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, bName, bDesc, null, null);
            InsnList il = h.instructions;
            LabelNode ok = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(ok);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/Entity"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 1;
            h.maxLocals = 1;
            cn.methods.add(h);
        }

        int addHits = 0, posHits = 0, bbHits = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("tick")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi) {
                    if (mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("addFreshEntity")
                            && mi.desc.equals("(Lnet/minecraft/world/entity/Entity;)Z")) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, sName, sDesc, false));
                        addHits++;
                    } else if (mi.owner.equals("net/minecraft/world/entity/Entity") && mi.name.equals("setPos")
                            && mi.desc.equals("(DDD)V")) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, pName, pDesc, false));
                        posHits++;
                    } else if (mi.owner.equals("net/minecraft/world/entity/Entity") && mi.name.equals("getBoundingBox")
                            && mi.desc.equals("()Lnet/minecraft/world/phys/AABB;")) {
                        LabelNode bbOk = new LabelNode();
                        InsnList rep = new InsnList();
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, bName, bDesc, false));
                        rep.add(new InsnNode(Opcodes.DUP));
                        rep.add(new JumpInsnNode(Opcodes.IFNONNULL, bbOk));
                        rep.add(new InsnNode(Opcodes.POP));
                        rep.add(new InsnNode(Opcodes.RETURN));
                        rep.add(bbOk);
                        rep.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 1, new Object[]{"net/minecraft/world/phys/AABB"}));
                        m.instructions.insertBefore(mi, rep);
                        m.instructions.remove(mi);
                        bbHits++;
                    }
                }
                n = next;
            }
        }
        if (addHits != 1 || posHits != 1 || bbHits != 1) {
            throw new IllegalStateException("BlockEntityAnimalSpawner mismatch: add=" + addHits + " pos=" + posHits + " bb=" + bbHits);
        }
        return writeAndVerify(cn);
    }

    static byte[] patchItemPetReviverEvents(ClassNode cn) throws Exception {
        boolean removed = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("onLivingDeath")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/TamableAnimal")
                        && mi.name.equals("remove")
                        && mi.desc.equals("(Lnet/minecraft/world/entity/Entity$RemovalReason;)V")) {
                    // Check if followed soon by getType() -> EntityType.create()
                    boolean beforeCreate = false;
                    AbstractInsnNode p = mi.getNext();
                    for (int k = 0; k < 8 && p != null; k++, p = p.getNext()) {
                        if (p instanceof MethodInsnNode m2 && m2.owner.equals("net/minecraft/world/entity/EntityType") && m2.name.equals("create")) {
                            beforeCreate = true;
                            break;
                        }
                    }
                    if (beforeCreate) {
                        AbstractInsnNode gfs = mi.getPrevious();
                        AbstractInsnNode ld = gfs != null ? gfs.getPrevious() : null;
                        if (ld instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                                && gfs instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("DISCARDED")) {
                            m.instructions.remove(ld);
                            m.instructions.remove(gfs);
                            m.instructions.remove(mi);
                            removed = true;
                            break;
                        }
                    }
                }
            }
        }
        return removed ? writeAndVerify(cn) : null;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path work = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path p = work.resolve(rel);
            ClassNode cn = read(p);
            byte[] out = switch (rel) {
                case "de/ellpeck/naturesaura/recipes/AnimalSpawnerRecipe.class" -> patchAnimalSpawnerRecipe(cn);
                case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityAnimalSpawner.class" -> patchBlockEntityAnimalSpawner(cn);
                case "de/ellpeck/naturesaura/items/ItemPetReviver$Events.class" -> patchItemPetReviverEvents(cn);
                default -> throw new IllegalArgumentException("Unexpected class: " + rel);
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_java(jar_path: Path, check_only: bool) -> dict[str, bytes] | int:
    with tempfile.TemporaryDirectory(prefix="w4s15_na_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchW4S15NaturesAura.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")
        asm_cp = ";".join(str(p) for p in find_asm_jars())
        rc = subprocess.run(
            [find_java_tool("javac"), "-cp", asm_cp, "-d", str(tdir), str(java_file)],
            capture_output=True,
            text=True,
        )
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stdout}\n{rc.stderr}")
        work = tdir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        cmd = [
            find_java_tool("java"),
            "-cp",
            f"{tdir};{asm_cp}",
            "PatchW4S15NaturesAura",
            "--check" if check_only else "--apply",
            str(work),
            *TARGET_CLASSES,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchW4S15NaturesAura failed rc={res.returncode}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        if check_only:
            for line in res.stdout.splitlines():
                if line.startswith("PENDING="):
                    return int(line.split("=", 1)[1])
            raise RuntimeError(f"No PENDING= in output: {res.stdout}")
        return {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def check_jar(jar_path: Path) -> bool:
    return _run_java(jar_path, True) == 0


def apply_jar(jar_path: Path) -> int:
    repl = _run_java(jar_path, False)
    assert isinstance(repl, dict)
    with zipfile.ZipFile(jar_path, "r") as zf:
        changed = sum(1 for k, v in repl.items() if zf.read(k) != v)
    if changed == 0:
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    return changed


def self_test(src_jar: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4s15_na_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg = not check_jar(a)
        n1 = apply_jar(a)
        h1 = sha256_file(a)
        n2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [
                n
                for n in names
                if n.startswith("META-INF/jarjar/")
                and n.endswith(".jar")
                and zf.getinfo(n).compress_type != zipfile.ZIP_STORED
            ]
        ok = neg and check_jar(a) and n1 > 0 and n2 == 0 and h1 == h2 == hb and tz is None and not bad_jij and dups == 0
        print(
            f"SELF_TEST {'OK' if ok else 'FAIL'}: patched={n1} IDEM={n2==0 and h1==h2} "
            f"DET={h1==hb} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}"
        )
        if not ok:
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok = check_jar(args.jar)
        print("OK" if ok else "NEEDS_PATCH")
        return 0 if ok else 1
    if args.apply:
        n = apply_jar(args.jar)
        print(f"APPLIED={n} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
