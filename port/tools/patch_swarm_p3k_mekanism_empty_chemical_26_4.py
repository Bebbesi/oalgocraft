#!/usr/bin/env python3
"""p3k fix for Mekanism EmptyChemicalResource.updateEmptyHolder JEI recipe load crash (MC 26.4).

Root cause (caught live on RTX 3070 client during same-JVM MP -> SP -> MP rejoin, #543):
  When JEI's `VanillaClientRecipeLoader.loadVanillaRecipeRegistry` builds a
  temporary client-side `RegistryDataLoader` registry to load vanilla recipes,
  NeoForge freezes the temporary `mekanism:chemical` `MappedRegistry` and invokes
  Mekanism's registered `BakeCallback`:
      `ChemicalResource$EmptyChemicalResource.updateEmptyHolder(Registry<Chemical>)`
  which unconditionally calls:
      `this.emptyHolder = registry.getOrThrow(ChemicalIds.EMPTY);`
  Because JEI's temporary vanilla-only client registry does not contain
  `mekanism:empty`, `HolderGetter.getOrThrow` throws:
      `IllegalStateException: Missing element ResourceKey[mekanism:chemical / mekanism:empty]`
  aborting `VanillaClientRecipeLoader` so JEI fails to load ALL vanilla recipes.

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly commutative with all Mekanism-Suite patchers & suite merges):
  Rewrites `ChemicalResource$EmptyChemicalResource.updateEmptyHolder(Registry)` to
  use `registry.get(ChemicalIds.EMPTY).orElse(null)` and update `this.emptyHolder`
  only when non-null (preserving any already-synced `emptyHolder` on temporary
  client registries while keeping normal server/world registry baking 100% intact).

Usage:
  python -B port/tools/patch_swarm_p3k_mekanism_empty_chemical_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3k_mekanism_empty_chemical_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

TARGET_CLASS = "mekanism/api/chemical/ChemicalResource$EmptyChemicalResource.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchMekanismEmptyChemical {
    static final String OWNER = "mekanism/api/chemical/ChemicalResource$EmptyChemicalResource";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_DESC = "L" + HOLDER + ";";
    static final String CHEMICAL_IDS = "mekanism/api/chemical/ChemicalIds";
    static final String RES_KEY_DESC = "Lnet/minecraft/resources/ResourceKey;";
    static final String METHOD_NAME = "updateEmptyHolder";
    static final String METHOD_DESC = "(Lnet/minecraft/core/Registry;)V";
    static final String GET_OR_THROW_DESC =
            "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Holder$Reference;";
    static final String GET_OPT_DESC =
            "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;";

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + check.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Expected <check|apply> <classFile>");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        Path p = Path.of(args[1]);
        ClassNode cn = readClass(Files.readAllBytes(p));

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (METHOD_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing EmptyChemicalResource.updateEmptyHolder(Registry)V");
        }

        boolean hasGetOrThrow = false;
        boolean hasSafeGet = false;
        boolean hasPutEmptyHolder = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && REGISTRY.equals(mi.owner)) {
                if ("getOrThrow".equals(mi.name) && GET_OR_THROW_DESC.equals(mi.desc)) {
                    hasGetOrThrow = true;
                } else if ("get".equals(mi.name) && GET_OPT_DESC.equals(mi.desc)) {
                    hasSafeGet = true;
                }
            } else if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && OWNER.equals(fi.owner)
                    && "emptyHolder".equals(fi.name)
                    && HOLDER_DESC.equals(fi.desc)) {
                hasPutEmptyHolder = true;
            }
        }

        if (!hasPutEmptyHolder) {
            throw new IllegalStateException("Unexpected updateEmptyHolder: missing putfield emptyHolder");
        }
        if (!hasGetOrThrow && hasSafeGet) {
            System.out.println("0");
            return;
        }
        if (!hasGetOrThrow) {
            throw new IllegalStateException("Unexpected updateEmptyHolder: neither getOrThrow nor safe get found");
        }
        if (!apply) {
            System.out.println("1");
            return;
        }

        LabelNode lStart = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lEnd = new LabelNode();

        InsnList body = new InsnList();
        body.add(lStart);
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new FieldInsnNode(Opcodes.GETSTATIC, CHEMICAL_IDS, "EMPTY", RES_KEY_DESC));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "get", GET_OPT_DESC, true));
        body.add(new InsnNode(Opcodes.ACONST_NULL));
        body.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        body.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        body.add(new VarInsnNode(Opcodes.ASTORE, 2));
        body.add(new VarInsnNode(Opcodes.ALOAD, 2));
        body.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new VarInsnNode(Opcodes.ALOAD, 2));
        body.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "emptyHolder", HOLDER_DESC));
        body.add(lRet);
        body.add(new FrameNode(
                Opcodes.F_NEW,
                3,
                new Object[] { OWNER, REGISTRY, HOLDER },
                0,
                new Object[0]));
        body.add(new InsnNode(Opcodes.RETURN));
        body.add(lEnd);

        target.instructions.clear();
        target.instructions.add(body);
        if (target.tryCatchBlocks != null) {
            target.tryCatchBlocks.clear();
        }
        if (target.localVariables != null) {
            target.localVariables.clear();
            target.localVariables.add(new LocalVariableNode("this", "L" + OWNER + ";", null, lStart, lEnd, 0));
            target.localVariables.add(new LocalVariableNode(
                    "registry",
                    "L" + REGISTRY + ";",
                    "Lnet/minecraft/core/Registry<Lmekanism/api/chemical/Chemical;>;",
                    lStart,
                    lEnd,
                    1));
        }

        Files.write(p, writeAndVerify(cn));
        System.out.println("1");
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs: list[str] = []
    if explicit:
        dirs.append(explicit)
    if os.environ.get("ASM_DIR"):
        dirs.append(os.environ["ASM_DIR"])
    dirs.extend(DEFAULT_ASM_DIRS)
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars: dict[str, Path] = {}
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        needed = ("core", "tree", "util", "analysis")
        if all(k in jars for k in needed):
            return os.pathsep.join(str(jars[k]) for k in needed)
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars (core/tree/util/analysis) in {dirs}")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("JAVAC") or shutil.which("javac")
    java = os.environ.get("JAVA") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    roots = [Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")]
    if os.environ.get("JAVA_HOME"):
        roots.insert(0, Path(os.environ["JAVA_HOME"]))
    for root in roots:
        if not root.is_dir():
            continue
        for bin_dir in [
            root / "bin",
            *sorted(root.glob("jdk-25*/bin"), reverse=True),
            *sorted(root.glob("jdk-21*/bin"), reverse=True),
        ]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchMekanismEmptyChemical.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def is_target_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            return TARGET_CLASS in set(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc not in seen and is_target_jar(c):
                seen.add(rc)
                out.append(c)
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


def process_jar(jar_path: Path, java: str, cp: str, apply: bool, tmp: Path) -> int:
    cls_file = tmp / f"EmptyChemicalResource_{abs(hash(str(jar_path))) % 1000000}.class"
    with zipfile.ZipFile(jar_path, "r") as z:
        cls_file.write_bytes(z.read(TARGET_CLASS))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchMekanismEmptyChemical", mode, str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchMekanismEmptyChemical failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = int(res.stdout.strip()) == 1
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (guard_updateEmptyHolder_missing_key)")
        return 1

    patched_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3k_mekempty_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = patched_bytes if info.filename == TARGET_CLASS else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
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
        print(f"PATCHED: {jar_path} (guard_updateEmptyHolder_missing_key)")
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
    ap.add_argument("targets", nargs="+", help="mods directory or Mekanism jar path(s)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No Mekanism jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3k_mekempty_") as td:
            java, cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
