#!/usr/bin/env python3
"""p3t fix: Null-guard StructureManager.getStructureWithPieceAt() results in The Bumblezone for MC 26.4.

Root cause (v3 client boot run14 on nerv 2026-12-22):
  In MC 26.4, `StructureManager.getStructureWithPieceAt(BlockPos, TagKey<Structure>)` returns
  `@Nullable StructureStart` (`null` when the position is not inside a matching structure, rather
  than `StructureStart.INVALID_START`). Three methods in `the_bumblezone-26.4.jar` immediately
  dereference `structureStart.getPieces().isEmpty()` without checking `structureStart != null`,
  crashing on the very first `ServerPlayer.doTick()` in any dimension:
    `java.lang.NullPointerException: Cannot invoke "StructureStart.getPieces()" because "structureStart" is null`
    `at com.telepathicgrunt.the_bumblezone.worldgen.structures.ThronePillarBehavior.applyFatigueAndSpawningBeeQueen`
  Full pack scan across all 221 unique v3 JARs confirmed these 3 sites in `the_bumblezone-26.4.jar`
  are the only unguarded `StructureManager.getStructure* -> StructureStart` dereferences:
    1. `com/telepathicgrunt/the_bumblezone/worldgen/structures/ThronePillarBehavior.applyFatigueAndSpawningBeeQueen`
    2. `com/telepathicgrunt/the_bumblezone/worldgen/structures/SempiternalSanctumBehavior.runStructureMessagesAndFatigue`
    3. `com/telepathicgrunt/the_bumblezone/modcompat/neoforge/CorailTombstoneCompat$CorailCompatEvents.onDrops`

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Insert `if (structureStart == null) goto <emptyTarget>;` (`ALOAD v; IFNULL <emptyTarget>`)
  immediately before `ALOAD v; INVOKEVIRTUAL StructureStart.getPieces(); INVOKEINTERFACE List.isEmpty(); IFNE <emptyTarget>`
  at all 3 sites, matching Bumblezone's own null-guard pattern in `SentryWatcherEntity`.
  Enforces strict bytecode preconditions (all 3 classes and exact instruction sequences required,
  exit code 2 on mismatch), validates patched classes with `CheckClassAdapter` + `BasicVerifier`,
  strips JAR signatures, and preserves archive determinism.

Usage:
  python -B patch_swarm_p3t_bumblezone_structure_null_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_bumblezone_structure_null_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

HELPER = "PatchBumblezoneStructureNull"
MARKER = "com/telepathicgrunt/the_bumblezone/worldgen/structures/ThronePillarBehavior.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchBumblezoneStructureNull {
    static final String SM_CLS = "net/minecraft/world/level/StructureManager";
    static final String SS_CLS = "net/minecraft/world/level/levelgen/structure/StructureStart";
    static final String GET_SWP_DESC = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/tags/TagKey;)L" + SS_CLS + ";";

    record Target(String cls, String method, String desc) {}

    static final List<Target> TARGETS = List.of(
        new Target(
            "com/telepathicgrunt/the_bumblezone/worldgen/structures/ThronePillarBehavior",
            "applyFatigueAndSpawningBeeQueen",
            "(Lnet/minecraft/server/level/ServerPlayer;)V"
        ),
        new Target(
            "com/telepathicgrunt/the_bumblezone/worldgen/structures/SempiternalSanctumBehavior",
            "runStructureMessagesAndFatigue",
            "(Lnet/minecraft/server/level/ServerPlayer;)V"
        ),
        new Target(
            "com/telepathicgrunt/the_bumblezone/modcompat/neoforge/CorailTombstoneCompat$CorailCompatEvents",
            "onDrops",
            "(Lnet/neoforged/neoforge/event/entity/living/LivingDropsEvent;)V"
        )
    );

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static boolean patchTarget(ClassNode c, Target t) {
        MethodNode m = null;
        for (MethodNode cand : c.methods) {
            if (cand.name.equals(t.method) && cand.desc.equals(t.desc)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("missing method " + t.cls + "." + t.method + t.desc);
        }
        List<AbstractInsnNode> r = realInsns(m.instructions);
        int patchedSites = 0;
        int alreadySites = 0;
        for (int i = 0; i + 5 < r.size(); i++) {
            if (!isMethod(r.get(i), Opcodes.INVOKEVIRTUAL, SM_CLS, "getStructureWithPieceAt", GET_SWP_DESC)) {
                continue;
            }
            if (!(r.get(i + 1) instanceof VarInsnNode store) || store.getOpcode() != Opcodes.ASTORE) {
                throw new IllegalStateException("unexpected insn after getStructureWithPieceAt in " + t.cls + "." + t.method);
            }
            int slot = store.var;
            // Check already patched: ASTORE slot; ALOAD slot; IFNULL lbl; ALOAD slot; getPieces; isEmpty; IFNE lbl
            if (i + 7 < r.size()
                    && r.get(i + 2) instanceof VarInsnNode ld0 && ld0.getOpcode() == Opcodes.ALOAD && ld0.var == slot
                    && r.get(i + 3) instanceof JumpInsnNode jn && jn.getOpcode() == Opcodes.IFNULL
                    && r.get(i + 4) instanceof VarInsnNode ld1 && ld1.getOpcode() == Opcodes.ALOAD && ld1.var == slot
                    && isMethod(r.get(i + 5), Opcodes.INVOKEVIRTUAL, SS_CLS, "getPieces", "()Ljava/util/List;")
                    && isMethod(r.get(i + 6), Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z")
                    && r.get(i + 7) instanceof JumpInsnNode jne && jne.getOpcode() == Opcodes.IFNE
                    && jn.label == jne.label) {
                alreadySites++;
                continue;
            }
            // Check unpatched: ASTORE slot; ALOAD slot; getPieces; isEmpty; IFNE lbl
            if (r.get(i + 2) instanceof VarInsnNode ld && ld.getOpcode() == Opcodes.ALOAD && ld.var == slot
                    && isMethod(r.get(i + 3), Opcodes.INVOKEVIRTUAL, SS_CLS, "getPieces", "()Ljava/util/List;")
                    && isMethod(r.get(i + 4), Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z")
                    && r.get(i + 5) instanceof JumpInsnNode jne && jne.getOpcode() == Opcodes.IFNE) {
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, slot));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, jne.label));
                m.instructions.insertBefore(ld, guard);
                m.maxStack = Math.max(m.maxStack, 1);
                patchedSites++;
                continue;
            }
            throw new IllegalStateException("unexpected StructureStart sequence in " + t.cls + "." + t.method);
        }
        if (patchedSites == 0 && alreadySites == 1) return false;
        if (patchedSites == 1 && alreadySites == 0) return true;
        throw new IllegalStateException(
            "expected exactly 1 getStructureWithPieceAt site in " + t.cls + "." + t.method
            + ", got patched=" + patchedSites + " already=" + alreadySites
        );
    }

    static byte[] emitAndVerify(ClassNode c) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        c.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vn, true), 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vn.methods) {
            an.analyze(vn.name, m);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        Map<String, byte[]> changed = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(args[0])) {
            for (Target t : TARGETS) {
                String entryName = t.cls + ".class";
                ZipEntry e = zf.getEntry(entryName);
                if (e == null) {
                    throw new IllegalStateException("missing target class " + entryName + " in " + args[0]);
                }
                byte[] raw = zf.getInputStream(e).readAllBytes();
                ClassNode c = new ClassNode();
                new ClassReader(raw).accept(c, 0);
                if (patchTarget(c, t)) {
                    changed.put(entryName, emitAndVerify(c));
                }
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
    }
}
"""


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    jars[prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([java_tool("javac"), "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return MARKER in z.namelist()
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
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


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True)
    if res.returncode != 0:
        detail = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
        raise RuntimeError(f"{HELPER} failed on {jar}: {detail}")
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es))")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no target bumblezone jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_bz_struct_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
