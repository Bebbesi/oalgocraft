#!/usr/bin/env python3
"""
p3r Log Cleanup Wave C Patcher (`InventoryProfilesNext` & `IronsLib`).

Eliminates two noisy startup/runtime log defects across MC 26.4 / NeoForge 26.4:

1. `InventoryProfilesNext-neoforge-26.4-2.3.9.jar` (`mixins.ipnext.json`):
   - Removes `"refmap": "ipnext.refmap.json"` (non-existent refmap in the
     unobfuscated MC 26.4 JAR) -> eliminates:
     `Reference map 'ipnext.refmap.json' could not be read`.
   - Removes `"MixinVirtualMouseHandler"` from `"client"` (targets optional mod
     `dev.isxander.controlify.virtualmouse.VirtualMouseHandler` which is not
     installed, and `IPNMixinPlugin.shouldApplyMixin` does not gate it) ->
     eliminates:
     `@Mixin target dev.isxander.controlify.virtualmouse.VirtualMouseHandler was not found`.

2. `IronsSpellbooks-Suite-26.4.jar` (or standalone `irons_lib-26.4-2.4.0.jar`)
   (`io/redspace/ironslib/patreon/PatreonHandler.class`):
   - `PatreonHandler.doDataFetch()` periodically fetches optional Patreon
     supporter metadata from `https://code.redspace.io/cache/game-data?...` and
     falls back to local cache via `attemptLoadCache()` on failure, but logs
     transient network/firewall failures (`java.net.ConnectException`) at
     `ERROR` level via `logFetchError(String, Object[])`.
   - Fix: downgrades `org/slf4j/Logger.error(Ljava/lang/String;[Ljava/lang/Object;)V`
     to `org/slf4j/Logger.debug(Ljava/lang/String;[Ljava/lang/Object;)V` inside
     `PatreonHandler.logFetchError`, preserving full online Patreon behavior and
     offline cache fallback with zero `[ERROR]` log spam.

Contract:
- Pure OW2 ASM 9.x bytecode patcher with `CheckClassAdapter` +
  `Analyzer<BasicVerifier>` verification for `PatreonHandler.class`, and strict
  JSON round-trip for `mixins.ipnext.json`.
- Idempotent & deterministic (`--check` / `--apply`), preserves `ZIP_STORED` on
  directories and nested `*.jar`, strips stale JAR signatures, validates archive
  with `zv.testzip()` before atomic `os.replace`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

IPN_JAR = "InventoryProfilesNext-neoforge-26.4-2.3.9.jar"
IPN_MIXIN_JSON = "mixins.ipnext.json"
IPN_MARKER_ENTRY = "META-INF/oalgo-p3r-ipn-mixins-26.4.marker"
IPN_MARKER_VALUE = b"p3r-ipn-mixins-v1\n"
IPN_DROP_MIXIN = "MixinVirtualMouseHandler"

IRONS_JARS = ("IronsSpellbooks-Suite-26.4.jar", "irons_lib-26.4-2.4.0.jar")
PATREON_CLS = "io/redspace/ironslib/patreon/PatreonHandler.class"
IRONS_MARKER_ENTRY = "META-INF/oalgo-p3r-ironslib-patreon-log-26.4.marker"
IRONS_MARKER_VALUE = b"p3r-ironslib-patreon-log-v1\n"

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(SF|DSA|RSA|EC)$", re.IGNORECASE)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;

public final class PatchP3rIronsLibPatreonLog {
    private static final String PATREON_HANDLER =
        "io/redspace/ironslib/patreon/PatreonHandler";
    private static final String LOG_FETCH_ERROR_DESC =
        "(Ljava/lang/String;[Ljava/lang/Object;)V";
    private static final String SLF4J_LOGGER = "org/slf4j/Logger";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Usage: PatchP3rIronsLibPatreonLog <mode:check|apply> <workDir>");
        }
        String mode = args[0];
        Path workDir = Path.of(args[1]);
        Path clsPath = workDir.resolve(PATREON_HANDLER + ".class");
        byte[] raw = Files.readAllBytes(clsPath);

        boolean patched = isPatched(raw);
        if ("check".equals(mode)) {
            System.out.println("CHECK ironslib_patreon_debug=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] out = patched ? raw : patchLogFetchError(raw);
        verifyClass("PatreonHandler", out);
        Files.createDirectories(clsPath.getParent());
        Files.write(clsPath, out);
        System.out.println("APPLIED changed=" + (!patched) + " verified=1/1");
    }

    private static void verifyClass(String label, byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    private static boolean isPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("logFetchError".equals(mn.name) && LOG_FETCH_ERROR_DESC.equals(mn.desc)) {
                boolean hasError = false;
                boolean hasDebug = false;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && SLF4J_LOGGER.equals(mi.owner)
                            && LOG_FETCH_ERROR_DESC.equals(mi.desc)) {
                        if ("error".equals(mi.name)) {
                            hasError = true;
                        } else if ("debug".equals(mi.name)) {
                            hasDebug = true;
                        }
                    }
                }
                return !hasError && hasDebug;
            }
        }
        throw new IllegalStateException("PatreonHandler.logFetchError" + LOG_FETCH_ERROR_DESC + " not found");
    }

    private static byte[] patchLogFetchError(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if ("logFetchError".equals(mn.name) && LOG_FETCH_ERROR_DESC.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && SLF4J_LOGGER.equals(mi.owner)
                            && "error".equals(mi.name)
                            && LOG_FETCH_ERROR_DESC.equals(mi.desc)) {
                        mi.name = "debug";
                        replaced++;
                    }
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 Logger.error call in PatreonHandler.logFetchError, found " + replaced);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        j = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        jc = Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        if j.is_file() and jc.is_file():
            return str(j), str(jc)
    j = shutil.which("java")
    jc = shutil.which("javac")
    if j and jc:
        return j, jc
    raise RuntimeError("Could not locate java and javac (set JAVA_HOME or PATH)")


def find_asm_jars(extra_dirs: list[Path] | None = None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    candidates: list[Path] = []
    if extra_dirs:
        candidates.extend(extra_dirs)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR")
    if env_dir:
        for part in env_dir.split(os.pathsep):
            if part.strip():
                candidates.append(Path(part.strip()))
    home = Path.home()
    candidates.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            home / ".m2" / "repository" / "org" / "ow2" / "asm",
        ]
    )
    found: dict[str, Path] = {}
    for root in candidates:
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for art in needed:
                if re.match(rf"^{re.escape(art)}-9\.\d+(\.\d+)?\.jar$", name):
                    prev = found.get(art)
                    if prev is None or name > prev.name:
                        found[art] = jar
        if len(found) == len(needed):
            break
    missing = [art for art in needed if art not in found]
    if missing:
        raise RuntimeError(
            f"Missing OW2 ASM 9.x jars: {missing}. Pass --asm-dir <dir> or set OALGOCRAFT_ASM_DIR."
        )
    return [found[art] for art in needed]


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest(-Manifest)?:", ln, re.IGNORECASE)
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        else:
            non_name = [ln for ln in lines if ln.strip() and not ln.startswith("Name:")]
            if non_name:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".oalgo_p3r_wc_tmp_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def is_ipn_patched(jar_path: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if IPN_MARKER_ENTRY not in names or zf.read(IPN_MARKER_ENTRY) != IPN_MARKER_VALUE:
            return False, "marker missing/outdated"
        if IPN_MIXIN_JSON not in names:
            raise RuntimeError(f"Missing {IPN_MIXIN_JSON} in {jar_path.name}")
        cfg = json.loads(zf.read(IPN_MIXIN_JSON).decode("utf-8"))
        has_refmap = "refmap" in cfg
        client = cfg.get("client", [])
        has_vmh = IPN_DROP_MIXIN in client
        ok = (not has_refmap) and (not has_vmh)
        return ok, f"refmap_removed={not has_refmap} vmh_removed={not has_vmh}"


def patch_ipn_updates(jar_path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if IPN_MIXIN_JSON not in zf.namelist():
            raise RuntimeError(f"Missing {IPN_MIXIN_JSON} in {jar_path.name}")
        cfg = json.loads(zf.read(IPN_MIXIN_JSON).decode("utf-8"))
    cfg.pop("refmap", None)
    if isinstance(cfg.get("client"), list):
        cfg["client"] = [m for m in cfg["client"] if m != IPN_DROP_MIXIN]
    raw = (json.dumps(cfg, indent=4) + "\n").encode("utf-8")
    return {IPN_MIXIN_JSON: raw, IPN_MARKER_ENTRY: IPN_MARKER_VALUE}


def run_irons_asm(
    jar_path: Path, mode: str, asm_dirs: list[Path] | None = None
) -> tuple[int, dict[str, bytes], str]:
    java, javac = find_jdk()
    asm_jars = find_asm_jars(asm_dirs)
    sep = ";" if os.name == "nt" else ":"
    asm_cp = sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_p3r_irons_") as td:
        tdir = Path(td)
        src_dir = tdir / "src"
        tool_dir = tdir / "tool"
        work_dir = tdir / "work"
        src_dir.mkdir()
        tool_dir.mkdir()
        work_dir.mkdir()

        java_src = src_dir / "PatchP3rIronsLibPatreonLog.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        compile_af = tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            if PATREON_CLS not in zf.namelist():
                raise RuntimeError(f"Missing expected class {PATREON_CLS} in {jar_path.name}")
            dst = work_dir / PATREON_CLS
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(PATREON_CLS))

        run_af = tdir / "run_cp.txt"
        run_af.write_text(
            '-cp "' + (str(tool_dir) + sep + asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_r = subprocess.run(
            [java, f"@{run_af}", "PatchP3rIronsLibPatreonLog", mode, str(work_dir)],
            capture_output=True,
            text=True,
        )
        if mode == "check":
            return rc_r.returncode, {}, (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{rc_r.stdout}\n{rc_r.stderr}")

        out_path = work_dir / PATREON_CLS
        if not out_path.is_file():
            raise RuntimeError(f"ASM patcher did not emit {PATREON_CLS}")
        return 0, {PATREON_CLS: out_path.read_bytes(), IRONS_MARKER_ENTRY: IRONS_MARKER_VALUE}, (rc_r.stdout + rc_r.stderr).strip()


def is_irons_patched(jar_path: Path, asm_dirs: list[Path] | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if IRONS_MARKER_ENTRY not in names or zf.read(IRONS_MARKER_ENTRY) != IRONS_MARKER_VALUE:
            return False, "marker missing/outdated"
    rc, _, msg = run_irons_asm(jar_path, "check", asm_dirs)
    return rc == 0, msg


def collect_targets(paths: list[str]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand_ipn = p / IPN_JAR
            if cand_ipn.is_file():
                r = cand_ipn.resolve()
                if r not in seen:
                    seen.add(r)
                    found.append(("ipn", cand_ipn))
            for name in IRONS_JARS:
                cand_ir = p / name
                if cand_ir.is_file():
                    r = cand_ir.resolve()
                    if r not in seen:
                        seen.add(r)
                        found.append(("irons", cand_ir))
        elif p.is_file():
            r = p.resolve()
            if r in seen:
                continue
            if p.name == IPN_JAR:
                seen.add(r)
                found.append(("ipn", p))
            elif p.name in IRONS_JARS:
                seen.add(r)
                found.append(("irons", p))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r Wave C log cleanup patcher (InventoryProfilesNext mixins + IronsLib Patreon log)"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target JAR(s) are patched")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently to target JAR(s)")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target JAR path(s)")
    args = parser.parse_args(argv)

    asm_dirs = [Path(d) for d in args.asm_dir]
    targets = collect_targets(args.paths)
    if not targets:
        print(f"[p3r-wave-c] ERROR: no target JARs ({IPN_JAR} / {IRONS_JARS}) found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    for kind, jar in targets:
        if kind == "ipn":
            patched, detail = is_ipn_patched(jar)
            if args.check:
                status = "OK" if patched else "PENDING"
                print(f"[p3r-wave-c] CHECK {status}: {jar.name} ({detail})")
                if not patched:
                    pending += 1
            else:
                if patched:
                    print(f"[p3r-wave-c] UP-TO-DATE: {jar.name} ({detail})")
                    continue
                updates = patch_ipn_updates(jar)
                rewrite_jar(jar, updates)
                ok, check_msg = is_ipn_patched(jar)
                if not ok:
                    print(f"[p3r-wave-c] ERROR: post-apply check failed for {jar.name}: {check_msg}", file=sys.stderr)
                    return 2
                print(f"[p3r-wave-c] APPLIED: {jar.name} ({check_msg})")
        else:
            patched, detail = is_irons_patched(jar, asm_dirs)
            if args.check:
                status = "OK" if patched else "PENDING"
                print(f"[p3r-wave-c] CHECK {status}: {jar.name} ({detail})")
                if not patched:
                    pending += 1
            else:
                if patched:
                    print(f"[p3r-wave-c] UP-TO-DATE: {jar.name} ({detail})")
                    continue
                _, updates, msg = run_irons_asm(jar, "apply", asm_dirs)
                rewrite_jar(jar, updates)
                ok, check_msg = is_irons_patched(jar, asm_dirs)
                if not ok:
                    print(f"[p3r-wave-c] ERROR: post-apply check failed for {jar.name}: {check_msg}", file=sys.stderr)
                    return 2
                print(f"[p3r-wave-c] APPLIED: {jar.name} ({msg}; {check_msg})")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
