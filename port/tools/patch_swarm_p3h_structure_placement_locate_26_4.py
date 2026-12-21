#!/usr/bin/env python3
"""p3h fix for MC 26.4 custom StructurePlacement locate/Eye-of-Ender failure.

Root cause (discovered during live P0 verification of #193 / #197):
  In MC 26.4, `ChunkGenerator.findNearestMapStructure` only searches structure
  placements matching `instanceof ConcentricRingsStructurePlacement` or
  `instanceof RandomSpreadStructurePlacement` (bytecode offset 314).
  However, 6 custom random-spread placement classes across 3 mods were ported
  to extend `AbstractSpreadingStructurePlacement` directly instead of its
  non-final subclass `RandomSpreadStructurePlacement`:
    1. `Yungs-Suite-26.4.jar`:
       - `com/yungnickyoung/minecraft/yungsapi/world/structure/placement/EnhancedRandomSpread`
         (breaks `/locate` for YUNG's Better Nether Fortresses!)
       - `com/yungnickyoung/minecraft/betterstrongholds/world/placement/BetterStrongholdsPlacement`
         (breaks Eyes of Ender & `/locate` for YUNG's Better Strongholds!)
       - `com/yungnickyoung/minecraft/betterdeserttemples/world/placement/BetterDesertTemplePlacement`
       - `com/yungnickyoung/minecraft/betterjungletemples/world/placement/BetterJungleTemplePlacement`
    2. `L_Enders_Cataclysm-26.4-3.33.jar`:
       - `com/github/L_Ender/cataclysm/world/structures/placements/CataclysmRandomSpread`
         (breaks all 9 Cataclysm Boss Eyes & `/locate` for all Cataclysm dungeons!)
    3. `supplementaries-26.1.2-4.0.3-neoforge.jar`:
       - `net/mehvahdjukaar/supplementaries/common/worldgen/RandomSpreadStructurePlacementWithExclusion`
         (breaks Supplementaries explorer maps & `/locate`!)

Fix (idempotent, deterministic, content-matched, OW2 ASM + CheckClassAdapter + BasicVerifier):
  Retargets each of the 6 placement classes from extending
  `AbstractSpreadingStructurePlacement` to extending `RandomSpreadStructurePlacement`,
  forwarding `(spacing, separation, spreadType)` to `RandomSpreadStructurePlacement.<init>`
  and updating any `invokespecial AbstractSpreadingStructurePlacement.*` `super.` calls
  to `RandomSpreadStructurePlacement`.
  Strictly commutative with `patch_swarm_p3h_yungs_fortress_incendium_26_4.py` and
  all `.nbt` structure patchers (only touches the listed `.class` entries).

Usage:
  python -B port/tools/patch_swarm_p3h_structure_placement_locate_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3h_structure_placement_locate_26_4.py --check <mods_dir_or_jar>...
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

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

YUNGS_CLASSES = (
    "com/yungnickyoung/minecraft/yungsapi/world/structure/placement/EnhancedRandomSpread.class",
    "com/yungnickyoung/minecraft/betterstrongholds/world/placement/BetterStrongholdsPlacement.class",
    "com/yungnickyoung/minecraft/betterdeserttemples/world/placement/BetterDesertTemplePlacement.class",
    "com/yungnickyoung/minecraft/betterjungletemples/world/placement/BetterJungleTemplePlacement.class",
)
CATACLYSM_CLASSES = (
    "com/github/L_Ender/cataclysm/world/structures/placements/CataclysmRandomSpread.class",
)
SUPP_CLASSES = (
    "net/mehvahdjukaar/supplementaries/common/worldgen/RandomSpreadStructurePlacementWithExclusion.class",
)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchPlacementSuperclass {
    static final String ABS_SPREAD =
            "net/minecraft/world/level/levelgen/structure/placement/AbstractSpreadingStructurePlacement";
    static final String RAND_SPREAD =
            "net/minecraft/world/level/levelgen/structure/placement/RandomSpreadStructurePlacement";
    static final String OLD_CTOR_DESC =
            "(Lnet/minecraft/core/Vec3i;"
            + "Lnet/minecraft/world/level/levelgen/structure/placement/AbstractSpreadingStructurePlacement$FrequencyReductionMethod;"
            + "FILjava/util/Optional;)V";
    static final String NEW_CTOR_DESC =
            "(Lnet/minecraft/core/Vec3i;"
            + "Lnet/minecraft/world/level/levelgen/structure/placement/AbstractSpreadingStructurePlacement$FrequencyReductionMethod;"
            + "FILjava/util/Optional;II"
            + "Lnet/minecraft/world/level/levelgen/structure/placement/RandomSpreadType;)V";

    record Spec(String internalName, int spacingSlot, int sepSlot, int spreadSlot, boolean boxedInt) {}

    static final Map<String, Spec> SPECS = Map.of(
        "com/yungnickyoung/minecraft/yungsapi/world/structure/placement/EnhancedRandomSpread",
            new Spec("com/yungnickyoung/minecraft/yungsapi/world/structure/placement/EnhancedRandomSpread", 7, 8, 9, true),
        "com/yungnickyoung/minecraft/betterstrongholds/world/placement/BetterStrongholdsPlacement",
            new Spec("com/yungnickyoung/minecraft/betterstrongholds/world/placement/BetterStrongholdsPlacement", 6, 7, 8, true),
        "com/yungnickyoung/minecraft/betterdeserttemples/world/placement/BetterDesertTemplePlacement",
            new Spec("com/yungnickyoung/minecraft/betterdeserttemples/world/placement/BetterDesertTemplePlacement", 6, 7, 8, true),
        "com/yungnickyoung/minecraft/betterjungletemples/world/placement/BetterJungleTemplePlacement",
            new Spec("com/yungnickyoung/minecraft/betterjungletemples/world/placement/BetterJungleTemplePlacement", 7, 8, 9, true),
        "com/github/L_Ender/cataclysm/world/structures/placements/CataclysmRandomSpread",
            new Spec("com/github/L_Ender/cataclysm/world/structures/placements/CataclysmRandomSpread", 7, 8, 9, false),
        "net/mehvahdjukaar/supplementaries/common/worldgen/RandomSpreadStructurePlacementWithExclusion",
            new Spec("net/mehvahdjukaar/supplementaries/common/worldgen/RandomSpreadStructurePlacementWithExclusion", 6, 7, 8, false)
    );

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : check.methods) {
            analyzer.analyze(check.name, m);
        }
        return out;
    }

    static boolean patchClass(Path clsPath, boolean apply) throws Exception {
        byte[] raw = Files.readAllBytes(clsPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        Spec spec = SPECS.get(cn.name);
        if (spec == null) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (RAND_SPREAD.equals(cn.superName)) {
            return false;
        }
        if (!ABS_SPREAD.equals(cn.superName)) {
            throw new IllegalStateException("Unexpected superclass for " + cn.name + ": " + cn.superName);
        }

        // Validate expected <init> invokespecial before mutating
        MethodNode targetCtor = null;
        MethodInsnNode targetSuperCall = null;
        for (MethodNode m : cn.methods) {
            if (!"<init>".equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && ABS_SPREAD.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && OLD_CTOR_DESC.equals(mi.desc)) {
                    targetCtor = m;
                    targetSuperCall = mi;
                    break;
                }
            }
            if (targetSuperCall != null) break;
        }
        if (targetCtor == null || targetSuperCall == null) {
            throw new IllegalStateException("Missing expected super.<init> call in " + cn.name);
        }

        if (!apply) {
            return true;
        }

        cn.superName = RAND_SPREAD;

        // Inject (spacing, separation, spreadType) before super.<init>
        InsnList extra = new InsnList();
        if (spec.boxedInt()) {
            extra.add(new VarInsnNode(Opcodes.ALOAD, spec.spacingSlot()));
            extra.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            extra.add(new VarInsnNode(Opcodes.ALOAD, spec.sepSlot()));
            extra.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        } else {
            extra.add(new VarInsnNode(Opcodes.ILOAD, spec.spacingSlot()));
            extra.add(new VarInsnNode(Opcodes.ILOAD, spec.sepSlot()));
        }
        extra.add(new VarInsnNode(Opcodes.ALOAD, spec.spreadSlot()));
        targetCtor.instructions.insertBefore(targetSuperCall, extra);
        targetSuperCall.owner = RAND_SPREAD;
        targetSuperCall.desc = NEW_CTOR_DESC;

        // Retarget any remaining super.<method> calls from ABS_SPREAD -> RAND_SPREAD
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && ABS_SPREAD.equals(mi.owner)) {
                    mi.owner = RAND_SPREAD;
                }
            }
        }

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            throw new IllegalArgumentException("Expected <check|apply> <class_path>...");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 1; i < args.length; i++) {
            if (i > 1) sb.append(',');
            sb.append(patchClass(Path.of(args[i]), apply) ? '1' : '0');
        }
        System.out.println(sb.toString());
    }
}
"""


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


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
    src = tmp / "PatchPlacementSuperclass.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def classify_jar(jar_path: Path) -> tuple[str, tuple[str, ...]] | None:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return None
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            if all(c in names for c in YUNGS_CLASSES):
                return ("yungs", YUNGS_CLASSES)
            if all(c in names for c in CATACLYSM_CLASSES):
                return ("cataclysm", CATACLYSM_CLASSES)
            if all(c in names for c in SUPP_CLASSES):
                return ("supplementaries", SUPP_CLASSES)
            return None
    except zipfile.BadZipFile:
        return None


def collect_targets(paths: list[str]) -> list[tuple[Path, str, tuple[str, ...]]]:
    out: list[tuple[Path, str, tuple[str, ...]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            info = classify_jar(c)
            if info is not None:
                seen.add(rc)
                out.append((c, info[0], info[1]))
    return out


def process_jar(
    jar_path: Path,
    kind: str,
    classes: tuple[str, ...],
    apply: bool,
    java: str,
    helper_cp: str,
    work_dir: Path,
) -> int:
    extracted: list[tuple[str, Path]] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        for idx, cls_entry in enumerate(classes):
            p = work_dir / f"{kind}_{idx}.class"
            p.write_bytes(z.read(cls_entry))
            extracted.append((cls_entry, p))

    mode = "apply" if apply else "check"
    cmd = [java, "-cp", helper_cp, "PatchPlacementSuperclass", mode, *(str(p) for _, p in extracted)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed on {jar_path}:\n{res.stderr or res.stdout}")
    flags = res.stdout.strip().split(",")
    if len(flags) != len(classes):
        raise RuntimeError(f"Unexpected ASM helper output: {res.stdout!r}")

    changed_entries = [cls_entry for (cls_entry, _), f in zip(extracted, flags) if f == "1"]
    if not changed_entries:
        print(f"ALREADY_PATCHED: {jar_path} (kind={kind}, classes={len(classes)})")
        return 0
    if not apply:
        names = [Path(e).stem for e in changed_entries]
        print(f"UNPATCHED: {jar_path} (kind={kind}, classes={len(names)}: {', '.join(names)})")
        return 1

    replacements = {cls_entry: p.read_bytes() for (cls_entry, p), f in zip(extracted, flags) if f == "1"}
    out_fd, out_name = tempfile.mkstemp(prefix=f".p3h_spl_{kind[:4]}_", suffix=".jar", dir=str(jar_path.parent))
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
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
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
        print(f"PATCHED: {jar_path} (kind={kind}, classes={len(replacements)})")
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
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("targets", nargs="+", help="mods directory or Yungs-Suite / Cataclysm / Supplementaries jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No target placement jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3h_spl_") as tmp_str:
            tmp = Path(tmp_str)
            java, helper_cp = compile_helper(tmp, asm_cp)
            rc = 0
            for jar_path, kind, classes in targets:
                r = process_jar(jar_path, kind, classes, args.apply, java, helper_cp, tmp)
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
