#!/usr/bin/env python3
"""p3t fix: Guard ArPhEx @SubscribeEvent procedures against unloaded ModConfigSpec in MC 26.4.

Root cause (v3 client boot run13 on nerv 2026-12-22):
  ArPhEx registers `ConfigurationSettingsConfiguration.SPEC` as `ModConfig.Type.SYNCED`.
  During `ClientPacketListener.handleLogin` -> `ClientLevel.addEntity` (or during client tick/render
  events when the `SYNCED` config has not yet synced or has been unloaded on disconnect), ArPhEx's
  `@SubscribeEvent` procedures read `ConfigurationSettingsConfiguration.<VALUE>.get()` without
  checking `ConfigurationSettingsConfiguration.SPEC.isLoaded()`, crashing packet handling with:
    `java.lang.IllegalStateException: Cannot get config value before config is loaded.`
    `at net.neoforged.neoforge.common.ModConfigSpec$ConfigValue.get(ModConfigSpec.java:1231)`
    `at net.arphex.procedures.EntityJoinsWorldProcedure.execute(EntityJoinsWorldProcedure.java:72)`
    `at net.arphex.procedures.EntityJoinsWorldProcedure.onEntityJoin(EntityJoinsWorldProcedure.java:42)`

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Prepend `if (!ConfigurationSettingsConfiguration.SPEC.isLoaded()) return;` to all 22
  `@SubscribeEvent` handler methods across all 16 ArPhEx procedure classes in `arphex-26.4.jar` that
  read `ConfigurationSettingsConfiguration`. When `SPEC` is loaded (normal gameplay), behavior is
  100% unchanged; when `SPEC` is unloaded, handlers exit cleanly instead of throwing
  `IllegalStateException`. Enforces strict bytecode preconditions (all 16 classes and 22 annotated
  `public static void` handlers present, exit code 2 on mismatch), validates patched classes with
  `CheckClassAdapter` + `BasicVerifier`, strips JAR signatures, and preserves archive determinism.

Usage:
  python -B patch_swarm_p3t_arphex_config_guard_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_arphex_config_guard_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchArphexConfigGuard"
MARKER = "net/arphex/procedures/EntityJoinsWorldProcedure.class"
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

public final class PatchArphexConfigGuard {
    static final String CFG_CLS = "net/arphex/configuration/ConfigurationSettingsConfiguration";
    static final String SPEC_CLS = "net/neoforged/neoforge/common/ModConfigSpec";
    static final String SPEC_DESC = "L" + SPEC_CLS + ";";
    static final String SUB_ANN = "Lnet/neoforged/bus/api/SubscribeEvent;";

    static final Map<String, List<String>> TARGETS = new LinkedHashMap<>();
    static {
        TARGETS.put("net/arphex/procedures/EntityJoinsWorldProcedure", List.of("onEntityJoin"));
        TARGETS.put("net/arphex/procedures/EntitySpawnsProcedure", List.of("onEntitySpawned"));
        TARGETS.put("net/arphex/procedures/EntitiesTickProcedure", List.of("onEntityTick"));
        TARGETS.put("net/arphex/procedures/WorldTickProcedure", List.of("onWorldTick"));
        TARGETS.put("net/arphex/procedures/GameModeDetectorProcedure", List.of("onPlayerTick"));
        TARGETS.put("net/arphex/procedures/RightClickBlockProcedure", List.of("onRightClickBlock"));
        TARGETS.put("net/arphex/procedures/DwellerLifestealProcedure", List.of("onEntityAttacked"));
        TARGETS.put("net/arphex/procedures/DwellerTargetProcedure", List.of("onEntitySetsAttackTarget"));
        TARGETS.put("net/arphex/procedures/EntityDiesProcedure", List.of("onEntityDeath"));
        TARGETS.put("net/arphex/procedures/EntitySpawnReasonProcedure", List.of("onExtraSpawn"));
        TARGETS.put("net/arphex/procedures/PlayerChatTormentorProcedure", List.of("onChat"));
        TARGETS.put("net/arphex/procedures/RenderTest5Procedure", List.of("computeCameraAngles"));
        TARGETS.put("net/arphex/procedures/RenderTest6Procedure", List.of(
            "extractShapes", "prepareShapes", "drawSky", "drawWorld", "drawAfterLevel"
        ));
        TARGETS.put("net/arphex/procedures/WorldRenderTestProcedure", List.of(
            "drawStaticMeshes", "extractWorld", "submitWorld"
        ));
        TARGETS.put("net/arphex/procedures/WorldRenderTest2Procedure", List.of("renderFog"));
        TARGETS.put("net/arphex/procedures/WorldRenderTest3Procedure", List.of("computeFogColor"));
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean hasSubscribeEvent(MethodNode m) {
        if (m.visibleAnnotations == null) return false;
        for (AnnotationNode a : m.visibleAnnotations) {
            if (SUB_ANN.equals(a.desc)) return true;
        }
        return false;
    }

    static boolean isGuarded(MethodNode m) {
        List<AbstractInsnNode> r = realInsns(m.instructions);
        return r.size() >= 4
                && r.get(0) instanceof FieldInsnNode f
                && f.getOpcode() == Opcodes.GETSTATIC
                && f.owner.equals(CFG_CLS)
                && f.name.equals("SPEC")
                && f.desc.equals(SPEC_DESC)
                && r.get(1) instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals(SPEC_CLS)
                && mi.name.equals("isLoaded")
                && mi.desc.equals("()Z")
                && r.get(2).getOpcode() == Opcodes.IFNE
                && r.get(3).getOpcode() == Opcodes.RETURN;
    }

    static boolean patchClass(ClassNode c, List<String> expectedMethods) {
        boolean modified = false;
        for (String mname : expectedMethods) {
            MethodNode target = null;
            for (MethodNode m : c.methods) {
                if (m.name.equals(mname) && hasSubscribeEvent(m)) {
                    if (target != null) {
                        throw new IllegalStateException("duplicate @SubscribeEvent " + c.name + "." + mname);
                    }
                    target = m;
                }
            }
            if (target == null) {
                throw new IllegalStateException("missing @SubscribeEvent " + c.name + "." + mname);
            }
            if ((target.access & Opcodes.ACC_PUBLIC) == 0
                    || (target.access & Opcodes.ACC_STATIC) == 0
                    || !target.desc.endsWith(")V")) {
                throw new IllegalStateException("unexpected signature for " + c.name + "." + mname + target.desc);
            }
            if (realInsns(target.instructions).isEmpty()) {
                throw new IllegalStateException("empty method body for " + c.name + "." + mname);
            }
            if (isGuarded(target)) continue;

            InsnList guard = new InsnList();
            LabelNode cont = new LabelNode();
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, CFG_CLS, "SPEC", SPEC_DESC));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPEC_CLS, "isLoaded", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            target.instructions.insertBefore(target.instructions.getFirst(), guard);
            target.maxStack = Math.max(target.maxStack, 1);
            modified = true;
        }
        return modified;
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
            if (zf.getEntry(CFG_CLS + ".class") == null) {
                throw new IllegalStateException("missing " + CFG_CLS + ".class in " + args[0]);
            }
            for (var entry : TARGETS.entrySet()) {
                String entryName = entry.getKey() + ".class";
                ZipEntry e = zf.getEntry(entryName);
                if (e == null) {
                    throw new IllegalStateException("missing target class " + entryName + " in " + args[0]);
                }
                byte[] raw = zf.getInputStream(e).readAllBytes();
                ClassNode c = new ClassNode();
                new ClassReader(raw).accept(c, 0);
                if (patchClass(c, entry.getValue())) {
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
        print(f"ERROR: no target arphex jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_arphex_cfg_") as td:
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
