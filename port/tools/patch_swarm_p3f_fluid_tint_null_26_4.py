#!/usr/bin/env python3
"""p3f fix: null FluidModel.fluidTintSource() crashes fluid renderers (Tinkers' tanks with lava, and 30 other jars).

Root cause (creative-mode client test 2026-12-20, JEI catchRenderErrors log):
  NPE "Cannot invoke FluidTintSource.color(FluidState) because the return value of FluidModel.fluidTintSource()
  is null" in slimeknights.tconstruct...TankModel.bakeWithFluid (seared/scorched fuel tank filled with lava).
  In NeoForge 26.4 FluidModel.fluidTintSource() is null for untinted fluids (lava, most modded fluids without a
  tint). Ports call `model.fluidTintSource().color(state)` without a null check, so rendering any tank, can, GUI
  gauge or JEI entry holding such a fluid throws. With JEI catchRenderErrorsEnabled=false (shipped before #103)
  this crashed the game ("Tinkers tank crashes the game").

Fix (idempotent, OW2 ASM 9.x): after every `invokevirtual FluidModel.fluidTintSource()` in every class of the
  target jars, insert `invokestatic <pkg>/OalgoFluidTintFallback.orWhite(FluidTintSource)FluidTintSource`, which
  returns its argument or a constant white tint (color = -1, i.e. no tint). Same stack effect and type, so no
  frame changes. The helper class is added to each jar in the package of one of its own patched classes (no split
  packages between mod modules). Jars are found by content: every jar in the given folder calling that method.

Usage:
  python -B patch_swarm_p3f_fluid_tint_null_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3f_fluid_tint_null_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchFluidTintNull"
NEEDLE = b"fluidTintSource"
OWNER = b"net/minecraft/client/renderer/block/FluidModel"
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
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchFluidTintNull {
    static final String FM = "net/minecraft/client/renderer/block/FluidModel";
    static final String FTS = "net/neoforged/neoforge/client/fluid/FluidTintSource";
    static final String FTS_D = "L" + FTS + ";";
    static final String SIMPLE = "OalgoFluidTintFallback";

    static boolean isSite(AbstractInsnNode i) {
        return i instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL && m.owner.equals(FM)
            && m.name.equals("fluidTintSource") && m.desc.equals("()" + FTS_D);
    }
    static AbstractInsnNode nextReal(AbstractInsnNode i) {
        for (i = i.getNext(); i != null && i.getOpcode() < 0; i = i.getNext()) {}
        return i;
    }
    static boolean isGuard(AbstractInsnNode i) {
        return i instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC && m.owner.endsWith("/" + SIMPLE) && m.name.equals("orWhite");
    }

    static byte[] helper(String name) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) {
            @Override protected String getCommonSuperClass(String a, String b) { return "java/lang/Object"; }
        };
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, name, null, "java/lang/Object", new String[]{FTS});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "WHITE", FTS_D, null, null).visitEnd();
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        mv.visitCode(); mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(Opcodes.RETURN); mv.visitMaxs(0, 0); mv.visitEnd();
        mv = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode(); mv.visitTypeInsn(Opcodes.NEW, name); mv.visitInsn(Opcodes.DUP);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, name, "<init>", "()V", false);
        mv.visitFieldInsn(Opcodes.PUTSTATIC, name, "WHITE", FTS_D);
        mv.visitInsn(Opcodes.RETURN); mv.visitMaxs(0, 0); mv.visitEnd();
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "color", "(Lnet/minecraft/world/level/material/FluidState;)I", null, null);
        mv.visitCode(); mv.visitInsn(Opcodes.ICONST_M1); mv.visitInsn(Opcodes.IRETURN); mv.visitMaxs(0, 0); mv.visitEnd();
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "orWhite", "(" + FTS_D + ")" + FTS_D, null, null);
        mv.visitCode(); Label l = new Label();
        mv.visitVarInsn(Opcodes.ALOAD, 0); mv.visitJumpInsn(Opcodes.IFNONNULL, l);
        mv.visitFieldInsn(Opcodes.GETSTATIC, name, "WHITE", FTS_D); mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(l); mv.visitVarInsn(Opcodes.ALOAD, 0); mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0); mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    // args: jar outDir   prints: "SITES n", "M entry", "H entry"
    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[1]);
        TreeMap<String, byte[]> classes = new TreeMap<>();
        String existingHelper = null;
        try (ZipFile z = new ZipFile(args[0])) {
            for (Enumeration<? extends ZipEntry> e = z.entries(); e.hasMoreElements();) {
                ZipEntry en = e.nextElement();
                if (!en.getName().endsWith(".class")) continue;
                if (en.getName().endsWith("/" + SIMPLE + ".class")) existingHelper = en.getName().substring(0, en.getName().length() - 6);
                byte[] b = z.getInputStream(en).readAllBytes();
                if (new String(b, java.nio.charset.StandardCharsets.ISO_8859_1).contains("fluidTintSource")) classes.put(en.getName(), b);
            }
        }
        TreeMap<String, ClassNode> changed = new TreeMap<>();
        Map<String, ClassReader> readers = new HashMap<>();
        int sites = 0;
        for (var en : classes.entrySet()) {
            ClassReader cr = new ClassReader(en.getValue());
            ClassNode cn = new ClassNode(); cr.accept(cn, 0);
            int here = 0;
            for (MethodNode m : cn.methods)
                for (AbstractInsnNode i : m.instructions.toArray())
                    if (isSite(i) && !isGuard(nextReal(i))) here++;
            if (here > 0) { changed.put(en.getKey(), cn); readers.put(en.getKey(), cr); sites += here; }
        }
        System.out.println("SITES " + sites);
        if (sites == 0 || args.length < 3 || !args[2].equals("apply")) return;
        String helperName = existingHelper;
        if (helperName == null) {
            String first = changed.firstKey();
            int slash = first.lastIndexOf('/');
            helperName = (slash < 0 ? "" : first.substring(0, slash + 1)) + SIMPLE;
            byte[] h = helper(helperName);
            new ClassReader(h).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Path hp = out.resolve(helperName + ".class"); Files.createDirectories(hp.getParent()); Files.write(hp, h);
            System.out.println("H " + helperName + ".class");
        }
        for (var en : changed.entrySet()) {
            ClassNode cn = en.getValue();
            for (MethodNode m : cn.methods)
                for (AbstractInsnNode i : m.instructions.toArray())
                    if (isSite(i) && !isGuard(nextReal(i)))
                        m.instructions.insert(i, new MethodInsnNode(Opcodes.INVOKESTATIC, helperName, "orWhite", "(" + FTS_D + ")" + FTS_D, false));
            ClassWriter cw = new ClassWriter(readers.get(en.getKey()), ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] b = cw.toByteArray();
            new ClassReader(b).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Path p = out.resolve(en.getKey()); Files.createDirectories(p.getParent()); Files.write(p, b);
            System.out.println("M " + en.getKey());
        }
    }
}
"""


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
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def jar_calls_site(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            for n in z.namelist():
                if n.endswith(".class"):
                    d = z.read(n)
                    if NEEDLE in d and OWNER in d:
                        return True
    except zipfile.BadZipFile:
        return False
    return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if jar_calls_site(c)]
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


def rewrite_jar(jar_path: Path, replace: dict[str, bytes], add: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name, data, date_time, attr, stored):
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr,
                    info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
            for name in sorted(add):
                if name not in seen:
                    put(name, add[name], ENTRY_TIME, 0o644 << 16, False)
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
    res = subprocess.run(["java", "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True, check=True)
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} site(s))")
        return 1
    replace, add = {}, {}
    for ln in res.stdout.splitlines():
        kind, _, name = ln.partition(" ")
        if kind in ("M", "H"):
            (replace if kind == "M" else add)[name] = (outd / name).read_bytes()
    rewrite_jar(jar, replace, add)
    print(f"PATCHED: {jar} ({sites} site(s), {len(replace)} class(es){', +helper' if add else ''})")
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
        print(f"ERROR: no jar calling FluidModel.fluidTintSource() in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_tint_") as td:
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
