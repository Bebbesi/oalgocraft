#!/usr/bin/env python3
"""p3q MC 26.4 patcher: fix JustEnoughResources (JER) null-entity MobEntry NPEs.

Root cause:
  During JEI startup (`JEIConfig.registerRecipes`), `MobRegistry.getMobs()` returns
  every registered `MobEntry`, including ~108 modded entities whose lazy
  `entitySupplier.get()` returns `null` (or fails to instantiate on the client).
  `MobCategory.setRecipe` then calls `MobEntry.hasSpawnEgg()` ->
  `MobEntry.getSpawnEgg()` -> `this.getEntity().getPickResult()`, throwing 108
  `NullPointerException`s (`Found a broken recipe, failed to setRecipe with
  RecipeLayoutBuilder`), spamming 3,600+ ERROR lines on every client join.
  Moreover, `EntityPreviewRendering.render` and `MobHelper.getExpandedName` also
  dereference `MobEntry.getEntity()` when viewing a mob recipe in JEI.

Fix (`JEI-Suite-26.4.jar` or standalone JER jar, 2 classes, content-matched):
  1. `jeresources/entry/MobEntry.class`:
     - Guard `getSpawnEgg()`: return `null` when `getEntity() == null` (matching
       `hasSpawnEgg()`'s `getSpawnEgg() != null` contract).
  2. `jeresources/registry/MobRegistry.class`:
     - Filter `getMobs()` to skip any `MobEntry` that is `null`, whose
       `getEntity()` returns `null`, or whose `getEntity()` throws `Throwable`,
       preventing both JEI recipe registration NPEs and preview render crashes.

Usage:
  python port/tools/patch_swarm_p3q_jer_null_mob_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python port/tools/patch_swarm_p3q_jer_null_mob_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

MOB_ENTRY_CLASS = "jeresources/entry/MobEntry.class"
MOB_REGISTRY_CLASS = "jeresources/registry/MobRegistry.class"
ENTRY_TIME = (2026, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchJerNullMob {
    private static final String MOB_ENTRY = "jeresources/entry/MobEntry";
    private static final String MOB_REGISTRY = "jeresources/registry/MobRegistry";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String LIVING_ENTITY_DESC = "L" + LIVING_ENTITY + ";";
    private static final String ITEM_STACK_DESC = "Lnet/minecraft/world/item/ItemStack;";

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    private static boolean patchMobEntry(Path p) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode m = requireMethod(cn, "getSpawnEgg", "()" + ITEM_STACK_DESC);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFNONNULL || n.getOpcode() == Opcodes.IFNULL) {
                return false;
            }
        }

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode();

        // LivingEntity entity = this.getEntity();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB_ENTRY, "getEntity", "()" + LIVING_ENTITY_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (entity == null) return null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // return entity.getPickResult();
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { LIVING_ENTITY }, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getPickResult", "()" + ITEM_STACK_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 1;
        m.maxLocals = 2;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        return true;
    }

    private static boolean patchMobRegistry(Path p) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode m = requireMethod(cn, "getMobs", "()Ljava/util/List;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && MOB_ENTRY.equals(mi.owner)
                    && "getEntity".equals(mi.name)
                    && ("()" + LIVING_ENTITY_DESC).equals(mi.desc)) {
                return false;
            }
        }

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        // locals: 0=this(MobRegistry), 1=out(ArrayList), 2=iter(Iterator), 3=entry(MobEntry)
        // ArrayList out = new ArrayList(this.registry.size());
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MOB_REGISTRY, "registry", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Iterator iter = this.registry.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MOB_REGISTRY, "registry", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                3,
                new Object[] { MOB_REGISTRY, "java/util/ArrayList", "java/util/Iterator" },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, MOB_ENTRY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOB_ENTRY, "getEntity", "()" + LIVING_ENTITY_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                4,
                new Object[] { MOB_REGISTRY, "java/util/ArrayList", "java/util/Iterator", MOB_ENTRY },
                0,
                new Object[] {}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lCatch);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                4,
                new Object[] { MOB_REGISTRY, "java/util/ArrayList", "java/util/Iterator", MOB_ENTRY },
                1,
                new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                3,
                new Object[] { MOB_REGISTRY, "java/util/ArrayList", "java/util/Iterator" },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 3;
        m.maxLocals = 4;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean c1 = patchMobEntry(Path.of(args[0]));
        boolean c2 = patchMobRegistry(Path.of(args[1]));
        System.out.println((c1 || c2) ? "1" : "0");
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        bin_dir = Path(java_home) / "bin"
        for ext in (".exe", ""):
            jc = bin_dir / f"javac{ext}"
            jv = bin_dir / f"java{ext}"
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"),):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found; set JAVA_HOME or OALGO_JAVAC_EXE/OALGO_JAVA_EXE")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchJerNullMob.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(cand, "r") as z:
                        names = set(z.namelist())
                        if MOB_ENTRY_CLASS not in names or MOB_REGISTRY_CLASS not in names:
                            continue
                except zipfile.BadZipFile:
                    continue
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    out.append(rp)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if MOB_ENTRY_CLASS not in names or MOB_REGISTRY_CLASS not in names:
            raise RuntimeError(f"Expected JER MobEntry/MobRegistry classes not found in {jar_path}")
        raw_entry = z.read(MOB_ENTRY_CLASS)
        raw_reg = z.read(MOB_REGISTRY_CLASS)

    f_entry = tmp / "MobEntry.class"
    f_reg = tmp / "MobRegistry.class"
    f_entry.write_bytes(raw_entry)
    f_reg.write_bytes(raw_reg)

    res = subprocess.run(
        [java, "-cp", cp, "PatchJerNullMob", str(f_entry), str(f_reg)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = res.stdout.strip() == "1"
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (JER null-entity MobEntry)")
        return 1

    repl = {
        MOB_ENTRY_CLASS: f_entry.read_bytes(),
        MOB_REGISTRY_CLASS: f_reg.read_bytes(),
    }
    out_fd, out_name = tempfile.mkstemp(prefix=".p3q_jer_mob_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = repl.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED or info.filename.lower().endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(
            f"PATCHED: {jar_path} ("
            f"MobEntry {len(raw_entry)}->{len(repl[MOB_ENTRY_CLASS])}B, "
            f"MobRegistry {len(raw_reg)}->{len(repl[MOB_REGISTRY_CLASS])}B)"
        )
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or JEI-Suite / JER jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No jar containing {MOB_ENTRY_CLASS} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3q_jer_mob_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
