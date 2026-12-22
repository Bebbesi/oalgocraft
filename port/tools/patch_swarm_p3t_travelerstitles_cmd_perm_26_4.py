#!/usr/bin/env python3
"""p3t fix: Replace raw lambda `.requires(...)` with MC 26.4 `PermissionProviderCheck` in TravelersTitles.

Root cause (v3 client boot run11 on nerv 2026-12-22):
  In MC 26.4, `Commands.<init>` -> `SuggestionBox.fromFullTree` -> `CommandBox.convertNodePermissionCheck`
  rejects arbitrary `Predicate<CommandSourceStack>` lambdas with:
    `UnsupportedOperationException: Unsupported predicate: ...ReloadConfigCommand$$Lambda..., use PermissionProviderCheck instead`
  While `BiomeTitleCommand` and `DimensionTitleCommand` in `TravelersTitles-26.4-NeoForge-6.1.0.jar`
  already pass `Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER))`,
  `ReloadConfigCommand.register` still passes a raw lambda `source -> source.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER)`,
  crashing Singleplayer world creation.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  In `com/yungnickyoung/minecraft/travelerstitles/command/ReloadConfigCommand.register`, replace
  the `InvokeDynamic` `test()Ljava/util/function/Predicate;` (bound to `lambda$register$0`)
  immediately before `LiteralArgumentBuilder.requires(Predicate)` with:
    `Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER))`
  and ensure the `PermissionCheck$Require` `InnerClassNode` entry is present.
  Enforces strict bytecode preconditions (exit code 2 on mismatch), validates patched classes
  with `CheckClassAdapter` + `BasicVerifier`, strips JAR signatures, and preserves all
  `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_travelerstitles_cmd_perm_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_travelerstitles_cmd_perm_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchTravelersTitlesCmdPerm"
TARGET = "com/yungnickyoung/minecraft/travelerstitles/command/ReloadConfigCommand"
MARKERS = {TARGET + ".class"}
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

public final class PatchTravelersTitlesCmdPerm {
    static final String CLS = "com/yungnickyoung/minecraft/travelerstitles/command/ReloadConfigCommand";
    static final String REG_NAME = "register";
    static final String REG_DESC = "(Lcom/mojang/brigadier/CommandDispatcher;Lnet/minecraft/commands/CommandBuildContext;Lnet/minecraft/commands/Commands$CommandSelection;)V";

    static final String LIT_BUILDER = "com/mojang/brigadier/builder/LiteralArgumentBuilder";
    static final String REQ_DESC = "(Ljava/util/function/Predicate;)Lcom/mojang/brigadier/builder/ArgumentBuilder;";
    static final String LMF_OWNER = "java/lang/invoke/LambdaMetafactory";
    static final String LAMBDA_DESC = "(Lnet/minecraft/commands/CommandSourceStack;)Z";

    static final String COMMANDS = "net/minecraft/commands/Commands";
    static final String PERM = "net/minecraft/server/permissions/Permission";
    static final String PERMS = "net/minecraft/server/permissions/Permissions";
    static final String PERM_CHECK = "net/minecraft/server/permissions/PermissionCheck";
    static final String PERM_REQUIRE = "net/minecraft/server/permissions/PermissionCheck$Require";
    static final String PERM_PROV = "net/minecraft/server/permissions/PermissionProviderCheck";
    static final String HAS_PERM_DESC = "(L" + PERM_CHECK + ";)L" + PERM_PROV + ";";

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getPrevious() : null;
        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
        return p;
    }

    static boolean isExpectedLambda(AbstractInsnNode n) {
        if (!(n instanceof InvokeDynamicInsnNode indy)) return false;
        if (!indy.name.equals("test") || !indy.desc.equals("()Ljava/util/function/Predicate;")) return false;
        if (indy.bsm == null || indy.bsm.getTag() != Opcodes.H_INVOKESTATIC
                || !indy.bsm.getOwner().equals(LMF_OWNER) || !indy.bsm.getName().equals("metafactory")) {
            return false;
        }
        if (indy.bsmArgs == null || indy.bsmArgs.length != 3) return false;
        if (!(indy.bsmArgs[1] instanceof Handle h)) return false;
        return h.getTag() == Opcodes.H_INVOKESTATIC
                && h.getOwner().equals(CLS)
                && h.getName().equals("lambda$register$0")
                && h.getDesc().equals(LAMBDA_DESC)
                && !h.isInterface();
    }

    static boolean isAlreadyPatched(AbstractInsnNode reqNode) {
        AbstractInsnNode p1 = prevReal(reqNode);
        AbstractInsnNode p2 = prevReal(p1);
        AbstractInsnNode p3 = prevReal(p2);
        AbstractInsnNode p4 = prevReal(p3);
        AbstractInsnNode p5 = prevReal(p4);
        return p1 instanceof MethodInsnNode m1
                && m1.getOpcode() == Opcodes.INVOKESTATIC && m1.owner.equals(COMMANDS)
                && m1.name.equals("hasPermission") && m1.desc.equals(HAS_PERM_DESC)
                && p2 instanceof MethodInsnNode m2
                && m2.getOpcode() == Opcodes.INVOKESPECIAL && m2.owner.equals(PERM_REQUIRE)
                && m2.name.equals("<init>") && m2.desc.equals("(L" + PERM + ";)V")
                && p3 instanceof FieldInsnNode f3
                && f3.getOpcode() == Opcodes.GETSTATIC && f3.owner.equals(PERMS)
                && f3.name.equals("COMMANDS_GAMEMASTER") && f3.desc.equals("L" + PERM + ";")
                && p4 != null && p4.getOpcode() == Opcodes.DUP
                && p5 instanceof TypeInsnNode t5
                && t5.getOpcode() == Opcodes.NEW && t5.desc.equals(PERM_REQUIRE);
    }

    static void ensureInnerClass(ClassNode c) {
        if (c.innerClasses == null) c.innerClasses = new ArrayList<>();
        for (InnerClassNode ic : c.innerClasses) {
            if (PERM_REQUIRE.equals(ic.name)) return;
        }
        c.innerClasses.add(new InnerClassNode(
                PERM_REQUIRE,
                PERM_CHECK,
                "Require",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL));
    }

    static boolean patchClass(ClassNode c) {
        boolean foundMethod = false;
        int replaced = 0;
        int already = 0;
        for (MethodNode m : c.methods) {
            if (!m.name.equals(REG_NAME) || !m.desc.equals(REG_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (!(n instanceof MethodInsnNode x)
                        || x.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !x.owner.equals(LIT_BUILDER)
                        || !x.name.equals("requires")
                        || !x.desc.equals(REQ_DESC)) {
                    continue;
                }
                AbstractInsnNode prev = prevReal(x);
                if (isExpectedLambda(prev)) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, PERM_REQUIRE));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, PERMS, "COMMANDS_GAMEMASTER", "L" + PERM + ";"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PERM_REQUIRE, "<init>", "(L" + PERM + ";)V", false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COMMANDS, "hasPermission", HAS_PERM_DESC, false));
                    m.instructions.insertBefore(prev, rep);
                    m.instructions.remove(prev);
                    ensureInnerClass(c);
                    replaced++;
                } else if (isAlreadyPatched(x)) {
                    already++;
                } else {
                    throw new IllegalStateException("unexpected predicate before requires() in " + c.name + "." + m.name);
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 requires() call in " + c.name + ".register, foundMethod="
                    + foundMethod + " replaced=" + replaced + " already=" + already);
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
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            ZipEntry en = z.getEntry(CLS + ".class");
            if (en == null) {
                throw new IllegalStateException("missing expected target class " + CLS + ".class in " + args[0]);
            }
            ClassNode c = new ClassNode();
            new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
            if (patchClass(c)) {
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
        print(f"ERROR: no TravelersTitles ReloadConfigCommand jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_tt_cmd_") as td:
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
