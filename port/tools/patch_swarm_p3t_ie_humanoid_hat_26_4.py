#!/usr/bin/env python3
"""p3t fix: Attach `hat` under `head` in IE `ModelEarmuffs` and `ModelGlider` for MC 26.4 `HumanoidModel`.

Root cause (v3 client boot run10 on nerv 2026-12-22):
  In MC 26.4, `HumanoidModel.<init>(ModelPart, Function)` looks up `this.hat` as a child of
  `this.head` (`this.head.getChild("hat")` at `HumanoidModel.java:87`) rather than as a direct
  child of `root`.
  Both `ModelEarmuffs.createLayers()` and `ModelGlider.createLayers()` (inside
  `ImmersiveEngineering-Suite-26.4.jar`) still register `"hat"` as a child of `root` (`local 1`),
  causing `IEBipedLayerRenderer.<init>` (triggered by `FusilierRenderer.<init>` during
  `EntityRenderDispatcher.onResourceManagerReload`) to crash with:
    `java.util.NoSuchElementException: Can't find part hat`

Fix (idempotent, deterministic, OW2 ASM 9.x):
  1. In `blusunrize/immersiveengineering/client/models/ModelEarmuffs.createLayers()`:
     change the receiver of `addOrReplaceChild("hat", ...)` from `ALOAD 1` (`root`) to
     `ALOAD 2` (`head`, already stored immediately after `root.addOrReplaceChild("head", ...)`).
  2. In `blusunrize/immersiveengineering/client/models/ModelGlider.createLayers()`:
     remove the `POP; ALOAD 1` between `root.addOrReplaceChild("head", ...)` and
     `LDC "hat"; ...; addOrReplaceChild(...)` so `"hat"` is added directly to the returned `head`
     `PartDefinition`.
  Enforces strict bytecode preconditions (exit code 2 on mismatch), validates every patched class
  with `CheckClassAdapter` + `BasicVerifier`, strips JAR signatures, and preserves all
  `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_ie_humanoid_hat_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_ie_humanoid_hat_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchIeHumanoidHat"
TARGETS = (
    "blusunrize/immersiveengineering/client/models/ModelEarmuffs",
    "blusunrize/immersiveengineering/client/models/ModelGlider",
)
MARKERS = {t + ".class" for t in TARGETS}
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

public final class PatchIeHumanoidHat {
    static final String EARMUFFS = "blusunrize/immersiveengineering/client/models/ModelEarmuffs";
    static final String GLIDER = "blusunrize/immersiveengineering/client/models/ModelGlider";

    static final String METHOD_NAME = "createLayers";
    static final String METHOD_DESC = "()Lnet/minecraft/client/model/geom/builders/LayerDefinition;";

    static final String PART_DEF = "net/minecraft/client/model/geom/builders/PartDefinition";
    static final String CUBE_BUILDER = "net/minecraft/client/model/geom/builders/CubeListBuilder";
    static final String PART_POSE = "net/minecraft/client/model/geom/PartPose";
    static final String ADD_CHILD_DESC = "(Ljava/lang/String;L" + CUBE_BUILDER + ";L" + PART_POSE + ";)L" + PART_DEF + ";";

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getNext() : null;
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    static boolean isLdcStr(AbstractInsnNode n, String val) {
        return n instanceof LdcInsnNode l && val.equals(l.cst);
    }

    static boolean isCubeCreate(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKESTATIC
                && m.owner.equals(CUBE_BUILDER)
                && m.name.equals("create")
                && m.desc.equals("()L" + CUBE_BUILDER + ";");
    }

    static boolean isPoseZero(AbstractInsnNode n) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == Opcodes.GETSTATIC
                && f.owner.equals(PART_POSE)
                && f.name.equals("ZERO")
                && f.desc.equals("L" + PART_POSE + ";");
    }

    static boolean isAddChild(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && m.owner.equals(PART_DEF)
                && m.name.equals("addOrReplaceChild")
                && m.desc.equals(ADD_CHILD_DESC);
    }

    static boolean patchEarmuffs(ClassNode c) {
        boolean foundMethod = false;
        int replaced = 0;
        int already = 0;
        for (MethodNode m : c.methods) {
            if (!m.name.equals(METHOD_NAME) || !m.desc.equals(METHOD_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (!isVar(n, Opcodes.ALOAD, 1)) continue;
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                AbstractInsnNode n8 = nextReal(n7);
                AbstractInsnNode n9 = nextReal(n8);
                AbstractInsnNode n10 = nextReal(n9);
                AbstractInsnNode n11 = nextReal(n10);
                if (!isLdcStr(n1, "head")
                        || !isCubeCreate(n2)
                        || !isPoseZero(n3)
                        || !isAddChild(n4)
                        || !isVar(n5, Opcodes.ASTORE, 2)
                        || !isLdcStr(n7, "hat")
                        || !isCubeCreate(n8)
                        || !isPoseZero(n9)
                        || !isAddChild(n10)
                        || n11 == null || n11.getOpcode() != Opcodes.POP) {
                    continue;
                }
                if (isVar(n6, Opcodes.ALOAD, 1)) {
                    ((VarInsnNode) n6).var = 2;
                    replaced++;
                } else if (isVar(n6, Opcodes.ALOAD, 2)) {
                    already++;
                } else {
                    throw new IllegalStateException("unexpected hat receiver in " + c.name + "." + m.name);
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 head+hat site in " + c.name
                    + ".createLayers, foundMethod=" + foundMethod + " replaced=" + replaced + " already=" + already);
        }
        return replaced > 0;
    }

    static boolean patchGlider(ClassNode c) {
        boolean foundMethod = false;
        int replaced = 0;
        int already = 0;
        for (MethodNode m : c.methods) {
            if (!m.name.equals(METHOD_NAME) || !m.desc.equals(METHOD_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (!isVar(n, Opcodes.ALOAD, 1)) continue;
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (!isLdcStr(n1, "head")
                        || !isCubeCreate(n2)
                        || !isPoseZero(n3)
                        || !isAddChild(n4)) {
                    continue;
                }
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                AbstractInsnNode n8 = nextReal(n7);
                AbstractInsnNode n9 = nextReal(n8);
                AbstractInsnNode n10 = nextReal(n9);
                AbstractInsnNode n11 = nextReal(n10);
                if (n5 != null && n5.getOpcode() == Opcodes.POP
                        && isVar(n6, Opcodes.ALOAD, 1)
                        && isLdcStr(n7, "hat")
                        && isCubeCreate(n8)
                        && isPoseZero(n9)
                        && isAddChild(n10)
                        && n11 != null && n11.getOpcode() == Opcodes.POP) {
                    m.instructions.remove(n5);
                    m.instructions.remove(n6);
                    replaced++;
                } else if (isLdcStr(n5, "hat")
                        && isCubeCreate(n6)
                        && isPoseZero(n7)
                        && isAddChild(n8)
                        && n9 != null && n9.getOpcode() == Opcodes.POP) {
                    already++;
                } else {
                    throw new IllegalStateException("unexpected bytecode after head addOrReplaceChild in " + c.name + "." + m.name);
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 head+hat site in " + c.name
                    + ".createLayers, foundMethod=" + foundMethod + " replaced=" + replaced + " already=" + already);
        }
        return replaced > 0;
    }

    static byte[] verifyAndWrite(ClassNode c) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        c.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checked = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checked, true), 0);
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(checked.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        List<String> targets = List.of(EARMUFFS, GLIDER);
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : targets) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) {
                    throw new IllegalStateException("missing expected target class " + cn + ".class in " + args[0]);
                }
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
                boolean mod = switch (cn) {
                    case EARMUFFS -> patchEarmuffs(c);
                    case GLIDER -> patchGlider(c);
                    default -> throw new IllegalStateException("unexpected target " + cn);
                };
                if (!mod) continue;
                changed.put(en.getName(), verifyAndWrite(c));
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
            return not MARKERS.isdisjoint(z.namelist())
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
        print(f"ERROR: no IE ModelEarmuffs/ModelGlider jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_ie_hat_") as td:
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
