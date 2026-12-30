#!/usr/bin/env python3
"""Deterministic, idempotent dedicated-server Dist.CLIENT safety patcher (MC 26.4 / Java 25).

Fixes three verified dedicated-server Dist.CLIENT / NoClassDefFoundError hazards across the
server mod roster:

  1. Create-Suite-26.4.jar (`rbasamoyai/ritchiesprojectilelib/neoforge/RPLNeoForgeClient.class`):
     - `@EventBusSubscriber(modid = "ritchiesprojectilelib")` omits `value = {Dist.CLIENT}`,
       so NeoForge 26.4 registers it on BOTH Dist.CLIENT and Dist.DEDICATED_SERVER.
     - Its `onPlayerLogOut(PlayerEvent.PlayerLoggedOutEvent)` handler fires on every dedicated-
       server player disconnect and invokes `RPLClient.onPlayerLogout`, while sibling handlers
       reference client-only `net/minecraft/client/Minecraft` and `net/minecraft/client/Camera`.
     - Fix (OW2 ASM 9.x): set `value = {Dist.CLIENT}` on `@EventBusSubscriber` (preserving
       `modid` and all methods untouched) and add synthetic marker field `oalgo$s70ServerDistSafe`.

  2. AE2-Suite-26.4.jar (`aeinfinitybooster.mixins.json`):
     - Lists client-only `"MixinWirelessAccessPointScreen"` (extends `AEBaseScreen`) in common
       `"mixins"` while `"client": []` and no mixin plugin is configured.
     - Fix (pure JSON, 0 `.class` edits): move `"MixinWirelessAccessPointScreen"` to `"client"`.

  3. GlitchCore-Suite-26.4.jar (`glitchcore.neoforge.mixins.json`):
     - Lists client-only `"impl.MixinRenderHelper"` (references `BuiltInClientRegistries`,
       `EntityRendererProvider`, `BlockEntityRendererProvider`, `ModelLayerLocation`) in common
       `"mixins"` with no mixin plugin.
     - Fix (pure JSON, 0 `.class` edits): move `"impl.MixinRenderHelper"` to `"client"`.

Strict invariants:
  - ClassReader.accept(cn, 0) ONLY (no EXPAND_FRAMES)
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (no COMPUTE_FRAMES)
  - CheckClassAdapter + BasicVerifier + duplicate (name, desc) check
  - Strips .SF/.RSA/.DSA/.EC, preserves ZIP_STORED on META-INF/jarjar/*.jar and META-INF/jars/*.jar
  - Deterministic, idempotent, atomic replace

Usage:
  py -3.14 -B port/tools/patch_s70_server_dist_safety_26_4.py --check <mods_dir_or_jars...> [--asm-dir <path>]
  py -3.14 -B port/tools/patch_s70_server_dist_safety_26_4.py --apply <mods_dir_or_jars...> [--asm-dir <path>]
Exit codes: 0 patched/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

RPL_CLIENT_ENTRY = "rbasamoyai/ritchiesprojectilelib/neoforge/RPLNeoForgeClient.class"
RPL_MARKER = "oalgo$s70ServerDistSafe"
RPL_MARKER_BYTES = RPL_MARKER.encode("ascii")
DIST_DESC_BYTES = b"Lnet/neoforged/api/distmarker/Dist;"

MIXIN_MOVES: dict[str, tuple[str, str, str]] = {
    "AE2-Suite-26.4.jar": (
        "aeinfinitybooster.mixins.json",
        "MixinWirelessAccessPointScreen",
        "AEInfinityBooster",
    ),
    "GlitchCore-Suite-26.4.jar": (
        "glitchcore.neoforge.mixins.json",
        "impl.MixinRenderHelper",
        "GlitchCore",
    ),
}

DEFAULT_SUITE_JARS = (
    "Create-Suite-26.4.jar",
    "AE2-Suite-26.4.jar",
    "GlitchCore-Suite-26.4.jar",
)

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS70ServerDistSafety264 {
    static final String MARKER = "oalgo$s70ServerDistSafe";
    static final String EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;";
    static final String DIST_DESC = "Lnet/neoforged/api/distmarker/Dist;";

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isClientOnlyValue(Object valueObj) {
        if (!(valueObj instanceof List<?> list) || list.size() != 1) {
            return false;
        }
        Object elem = list.get(0);
        if (elem instanceof String[] pair && pair.length == 2) {
            return DIST_DESC.equals(pair[0]) && "CLIENT".equals(pair[1]);
        }
        return false;
    }

    private static void ensureUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
    }

    private static void verifyBytecode(byte[] out) throws Exception {
        ClassReader verifyReader = new ClassReader(out);
        // Structural & annotation verification (no external classpath required)
        verifyReader.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode vcn = new ClassNode(Opcodes.ASM9);
        verifyReader.accept(vcn, 0);
        ensureUniqueMembers(vcn);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            analyzer.analyze(vcn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Expected <in.class> <out.class>");
        }
        byte[] input = Files.readAllBytes(Path.of(args[0]));
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: flags = 0 (never EXPAND_FRAMES)
        cr.accept(cn, 0);

        if (cn.visibleAnnotations == null) {
            throw new IllegalStateException("No visibleAnnotations on " + cn.name);
        }
        AnnotationNode ebs = null;
        for (AnnotationNode an : cn.visibleAnnotations) {
            if (EBS_DESC.equals(an.desc)) {
                ebs = an;
                break;
            }
        }
        if (ebs == null) {
            throw new IllegalStateException("Missing @EventBusSubscriber on " + cn.name);
        }

        List<Object> clientDistArray = new ArrayList<>();
        clientDistArray.add(new String[] { DIST_DESC, "CLIENT" });

        if (ebs.values == null) {
            ebs.values = new ArrayList<>();
        }
        boolean foundValue = false;
        for (int i = 0; i + 1 < ebs.values.size(); i += 2) {
            if ("value".equals(ebs.values.get(i))) {
                if (!isClientOnlyValue(ebs.values.get(i + 1))) {
                    ebs.values.set(i + 1, clientDistArray);
                }
                foundValue = true;
                break;
            }
        }
        if (!foundValue) {
            ebs.values.add("value");
            ebs.values.add(clientDistArray);
        }

        if (!hasMarker(cn)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER,
                "Z",
                null,
                Boolean.TRUE
            ));
        }

        ensureUniqueMembers(cn);

        // HARD INVARIANT: COMPUTE_MAXS only (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] output = cw.toByteArray();
        verifyBytecode(output);
        Files.write(Path.of(args[1]), output);
    }
}
"""


def _is_jarjar_entry(name: str) -> bool:
    low = name.lower()
    return low.endswith(".jar") and (
        low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")
    )


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(
                tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jarjar_entry(info.filename):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = info.compress_type
                    write_zip_entry(zout, out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _check_rpl_class(raw: bytes) -> bool:
    return (
        RPL_MARKER_BYTES in raw
        and DIST_DESC_BYTES in raw
        and b"CLIENT" in raw
    )


def _patch_rpl_class(raw: bytes, asm_cp: str) -> bytes:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="oalgo_s70_srvdist_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70ServerDistSafety264.java"
        in_cls = tdir / "in.class"
        out_cls = tdir / "out.class"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        in_cls.write_bytes(raw)
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        subprocess.run(
            [
                java,
                "-cp",
                f"{tdir}{os.pathsep}{asm_cp}",
                "PatchS70ServerDistSafety264",
                str(in_cls),
                str(out_cls),
            ],
            check=True,
        )
        return out_cls.read_bytes()


def _check_mixin_json(raw: bytes, mixin_name: str) -> bool:
    doc = json.loads(raw.decode("utf-8"))
    common = doc.get("mixins", [])
    client = doc.get("client", [])
    return mixin_name not in common and mixin_name in client


def _patch_mixin_json(raw: bytes, mixin_name: str) -> bytes:
    text = raw.decode("utf-8")
    doc = json.loads(text)
    common = list(doc.get("mixins", []))
    client = list(doc.get("client", []))
    if mixin_name not in common and mixin_name in client:
        return raw
    if mixin_name not in common and mixin_name not in client:
        raise ValueError(f"Mixin {mixin_name!r} not found in 'mixins' or 'client'")
    doc["mixins"] = [m for m in common if m != mixin_name]
    if mixin_name not in client:
        client.append(mixin_name)
    doc["client"] = client
    indent = 2 if "\n" in text else None
    separators = None if indent is not None else (",", ":")
    trailing_nl = "\n" if text.endswith("\n") else ""
    return (json.dumps(doc, indent=indent, separators=separators) + trailing_nl).encode("utf-8")


def _detect_jar_tasks(jar_path: Path) -> list[tuple[str, str, str]]:
    """Return list of (kind, entry_name, detail) applicable to jar_path."""
    tasks: list[tuple[str, str, str]] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if RPL_CLIENT_ENTRY in names:
        tasks.append(("rpl_dist", RPL_CLIENT_ENTRY, "RPLNeoForgeClient"))
    for _suite, (json_entry, mixin_name, label) in MIXIN_MOVES.items():
        if json_entry in names:
            tasks.append(("mixin_client", json_entry, f"{label}:{mixin_name}"))
    return tasks


def check_jar(jar_path: Path) -> tuple[bool, list[str]]:
    tasks = _detect_jar_tasks(jar_path)
    if not tasks:
        raise ValueError(f"No recognized target entries in {jar_path}")
    all_ok = True
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry, detail in tasks:
            raw = zf.read(entry)
            if kind == "rpl_dist":
                ok = _check_rpl_class(raw)
            else:
                mixin_name = detail.split(":", 1)[1]
                ok = _check_mixin_json(raw, mixin_name)
            notes.append(f"{entry}: {'OK' if ok else 'PENDING'}")
            if not ok:
                all_ok = False
    return all_ok, notes


def apply_jar(jar_path: Path, asm_dir: str | None) -> tuple[bool, list[str]]:
    tasks = _detect_jar_tasks(jar_path)
    if not tasks:
        raise ValueError(f"No recognized target entries in {jar_path}")
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    asm_cp: str | None = None
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry, detail in tasks:
            raw = zf.read(entry)
            if kind == "rpl_dist":
                if _check_rpl_class(raw):
                    notes.append(f"{entry}: ALREADY_APPLIED")
                    continue
                if asm_cp is None:
                    asm_cp = find_asm_classpath(asm_dir)
                replacements[entry] = _patch_rpl_class(raw, asm_cp)
                notes.append(f"{entry}: PATCHED")
            else:
                mixin_name = detail.split(":", 1)[1]
                if _check_mixin_json(raw, mixin_name):
                    notes.append(f"{entry}: ALREADY_APPLIED")
                    continue
                replacements[entry] = _patch_mixin_json(raw, mixin_name)
                notes.append(f"{entry}: PATCHED")
    if not replacements:
        return False, notes
    _rewrite_jar(jar_path, replacements)
    ok, _ = check_jar(jar_path)
    if not ok:
        raise RuntimeError(f"Post-apply verification failed for {jar_path}")
    return True, notes


def _expand_targets(raw_paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in raw_paths:
        p = Path(raw)
        if p.is_dir():
            for name in DEFAULT_SUITE_JARS:
                cand = p / name
                if not cand.is_file():
                    raise FileNotFoundError(f"Missing target JAR in directory {p}: {name}")
                jars.append(cand)
        elif p.is_file():
            jars.append(p)
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch dedicated-server Dist.CLIENT safety hazards in Create-Suite, AE2-Suite, and GlitchCore-Suite."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        nargs="+",
        metavar="PATH",
        help="Mods directory or individual JAR(s) to check (exit 0 iff all applied, 1 if pending)",
    )
    mode.add_argument(
        "--apply",
        nargs="+",
        metavar="PATH",
        help="Mods directory or individual JAR(s) to patch in place (idempotent)",
    )
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    args = parser.parse_args()

    try:
        targets = _expand_targets(args.check if args.check else args.apply)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        all_ok = True
        for jar in targets:
            try:
                ok, notes = check_jar(jar)
            except Exception as exc:
                print(f"ERROR {jar}: {exc}", file=sys.stderr)
                return 2
            print(f"CHECK {jar.name}: {'APPLIED' if ok else 'MISSING'} ({', '.join(notes)})")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    for jar in targets:
        try:
            changed, notes = apply_jar(jar, args.asm_dir)
            digest = sha256_file(jar)
        except Exception as exc:
            print(f"ERROR {jar}: {exc}", file=sys.stderr)
            return 2
        status = "PATCHED" if changed else "ALREADY_APPLIED"
        print(f"APPLY {jar.name}: {status} sha256={digest} ({', '.join(notes)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
