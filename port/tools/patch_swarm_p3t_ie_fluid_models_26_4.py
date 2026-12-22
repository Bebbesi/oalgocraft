#!/usr/bin/env python3
"""p3t fix: Deduplicate identical still/flowing RegisterFluidModelsEvent calls in IE and IT.

Root cause (v3 client boot run9 on nerv 2026-12-22):
  In MC 26.4 / NeoForge `26.4.0.32-beta`, `FlowingFluid` unifies still and flowing into a single
  registered `Fluid` instance, and `RegisterFluidModelsEvent.register` throws
  `IllegalStateException: Duplicate FluidModel registration for Fluid ...` if the same `Fluid`
  instance is registered twice.
  Both `ImmersiveEngineering` and `ImmersiveTechnology` (inside `ImmersiveEngineering-Suite-26.4.jar`)
  store a single fluid holder for both `still()` and `flowing()` (`IEFluids$FluidEntry.make` passes
  the same `DeferredHolder` to both fields; `com.immersiveconvergence.api.fluid.FluidEntry.flowing()`
  returns `this.still`), yet their `RegisterFluidModelsEvent` listeners still invoke `ev.register`
  for `entry.still()` followed immediately by `ev.register` for `entry.flowing()`:
    1. `blusunrize/immersiveengineering/client/ClientExtensions.registerFluidModels`
    2. `mctmods/immersivetechnology/core/proxy/ClientProxy.registerFluidModels`

Fix (idempotent, deterministic, OW2 ASM 9.x):
  On both target classes, add a private static helper:
    `oalgo$registerFluidModels(RegisterFluidModelsEvent, Supplier, Supplier, FluidModel$Unbaked)`
  that registers `still.get()` and only registers `flowing.get()` when `flowing.get() != still.get()`,
  and replace the back-to-back `ev.register(entry.still(), model); ev.register(entry.flowing(), model);`
  sequence in `registerFluidModels` with a single call to `oalgo$registerFluidModels`.
  Enforces strict bytecode preconditions (exit code 2 on mismatch), validates patched classes
  with `CheckClassAdapter` + `BasicVerifier`, strips JAR signatures, and preserves all
  `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_ie_fluid_models_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_ie_fluid_models_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchIeFluidModels"
TARGETS = (
    "blusunrize/immersiveengineering/client/ClientExtensions",
    "mctmods/immersivetechnology/core/proxy/ClientProxy",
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

public final class PatchIeFluidModels {
    static final String IE_CLS = "blusunrize/immersiveengineering/client/ClientExtensions";
    static final String IE_ENTRY = "blusunrize/immersiveengineering/common/register/IEFluids$FluidEntry";
    static final String IE_GETTER_DESC = "()Lnet/neoforged/neoforge/registries/DeferredHolder;";

    static final String IT_CLS = "mctmods/immersivetechnology/core/proxy/ClientProxy";
    static final String IT_ENTRY = "com/immersiveconvergence/api/fluid/FluidEntry";
    static final String IT_GETTER_DESC = "()Ljava/util/function/Supplier;";

    static final String EV = "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent";
    static final String SUPPLIER = "java/util/function/Supplier";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String UNBAKED = "net/minecraft/client/renderer/block/FluidModel$Unbaked";

    static final String TARGET_METHOD = "registerFluidModels";
    static final String TARGET_DESC = "(L" + EV + ";)V";
    static final String REG_SUP_DESC = "(L" + SUPPLIER + ";L" + UNBAKED + ";)V";
    static final String REG_FLUID_DESC = "(L" + FLUID + ";L" + UNBAKED + ";)V";

    static final String HELPER_NAME = "oalgo$registerFluidModels";
    static final String HELPER_DESC = "(L" + EV + ";L" + SUPPLIER + ";L" + SUPPLIER + ";L" + UNBAKED + ";)V";

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getNext() : null;
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static boolean isAload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == var;
    }

    static boolean isInvokeVirtual(AbstractInsnNode n, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static boolean isHelperCall(AbstractInsnNode n, String owner) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKESTATIC
                && m.owner.equals(owner)
                && m.name.equals(HELPER_NAME)
                && m.desc.equals(HELPER_DESC);
    }

    static MethodNode buildHelper() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lDone = new LabelNode();
        InsnList ins = m.instructions;

        // Fluid s = (Fluid) still.get();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // ev.register(s, model);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EV, "register", REG_FLUID_DESC, false));

        // Fluid f = (Fluid) flowing.get();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (f != s) ev.register(f, model);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDone));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EV, "register", REG_FLUID_DESC, false));

        ins.add(lDone);
        ins.add(new FrameNode(
                Opcodes.F_FULL,
                6,
                new Object[]{EV, SUPPLIER, SUPPLIER, UNBAKED, FLUID, FLUID},
                0,
                new Object[0]));
        ins.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static boolean hasHelper(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (m.name.equals(HELPER_NAME) && m.desc.equals(HELPER_DESC)) return true;
        }
        return false;
    }

    static boolean patchTarget(ClassNode c, String entryOwner, String getterDesc, int evVar, int entryVar, int modelVar) {
        boolean foundMethod = false;
        int replaced = 0;
        int already = 0;
        for (MethodNode m : c.methods) {
            if (!m.name.equals(TARGET_METHOD) || !m.desc.equals(TARGET_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (isHelperCall(n, c.name)) {
                    already++;
                    continue;
                }
                if (!isAload(n, evVar)) continue;
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                AbstractInsnNode n8 = nextReal(n7);
                AbstractInsnNode n9 = nextReal(n8);
                if (isAload(n1, entryVar)
                        && isInvokeVirtual(n2, entryOwner, "still", getterDesc)
                        && isAload(n3, modelVar)
                        && isInvokeVirtual(n4, EV, "register", REG_SUP_DESC)
                        && isAload(n5, evVar)
                        && isAload(n6, entryVar)
                        && isInvokeVirtual(n7, entryOwner, "flowing", getterDesc)
                        && isAload(n8, modelVar)
                        && isInvokeVirtual(n9, EV, "register", REG_SUP_DESC)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, evVar));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, entryVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryOwner, "still", getterDesc, false));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, entryVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entryOwner, "flowing", getterDesc, false));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, modelVar));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, c.name, HELPER_NAME, HELPER_DESC, false));
                    m.instructions.insertBefore(n, rep);
                    for (AbstractInsnNode dead : new AbstractInsnNode[]{n, n1, n2, n3, n4, n5, n6, n7, n8, n9}) {
                        m.instructions.remove(dead);
                    }
                    replaced++;
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 still+flowing registerFluidModels site in " + c.name
                    + ", foundMethod=" + foundMethod + " replaced=" + replaced + " already=" + already);
        }
        boolean helperPresent = hasHelper(c);
        if (replaced > 0) {
            if (!helperPresent) c.methods.add(buildHelper());
            return true;
        }
        if (!helperPresent) {
            throw new IllegalStateException("patched call found without helper " + HELPER_NAME + " in " + c.name);
        }
        return false;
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
        List<String> targets = List.of(IE_CLS, IT_CLS);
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
                    case IE_CLS -> patchTarget(c, IE_ENTRY, IE_GETTER_DESC, 0, 2, 3);
                    case IT_CLS -> patchTarget(c, IT_ENTRY, IT_GETTER_DESC, 0, 2, 5);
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
        print(f"ERROR: no IE/IT fluid model jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_ie_fluids_") as td:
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
