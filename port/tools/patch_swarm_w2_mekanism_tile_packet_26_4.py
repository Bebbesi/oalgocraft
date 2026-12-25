#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for Mekanism PacketUpdateTile missing-tile WARN spam.

Root cause:
  During bulk placement (e.g. StructureTemplate with flags=2) or tile removal in a loaded
  chunk, Mekanism transmitters (Transmitter.refreshConnections) invoke
  TileEntityTransmitter.sendUpdatePacket() -> PacketUtils.sendToAllTracking(new
  PacketUpdateTile(pos, tag), this) immediately over Netty, while
  ChunkHolder.broadcastChanges() batches ClientboundSectionBlocksUpdatePacket until the
  end of the server tick. On the client, WorldUtils.isBlockLoaded(world, pos) is already
  true, so WorldUtils.getTileEntity(TileEntityUpdateable.class, world, pos, true)
  returns null (without logging an Unexpected BlockEntity class mismatch), and
  PacketUpdateTile.handle logs a WARN for each racing packet before MC's end-of-tick
  block/block-entity update (TileEntityUpdateable.getUpdatePacket / writeReducedUpdatedTag)
  catches up.

Fix (Mekanism-Suite-26.4.jar):
  mekanism/common/network/to_client/PacketUpdateTile.class
  - In handle(IPayloadContext), demote the "Update tile packet received for position: {}
    in world: {}, but no valid tile was found." log call from Logger.warn to Logger.debug.
  - Leaves WorldUtils.isBlockLoaded, WorldUtils.getTileEntity(..., true) (preserving
    unexpected BlockEntity class warnings), all control flow, and all StackMapTable frames
    untouched.

Usage:
  python port/tools/patch_swarm_w2_mekanism_tile_packet_26_4.py --check <jar_or_dir>...
  python port/tools/patch_swarm_w2_mekanism_tile_packet_26_4.py --apply <jar_or_dir>...
  python port/tools/patch_swarm_w2_mekanism_tile_packet_26_4.py --self-test <jar_or_dir>
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

_DIGEST_LINE = re.compile(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", re.IGNORECASE)


def strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    """Remove per-entry digest sections from MANIFEST.MF after stripping JAR signatures."""
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    blocks = text.split("\n\n")
    kept: list[str] = []
    for idx, block in enumerate(blocks):
        if idx == 0:
            kept.append(block.strip("\n"))
            continue
        lines = [line for line in block.splitlines() if not _DIGEST_LINE.match(line)]
        if any(line.strip() and not line.startswith("Name:") for line in lines):
            kept.append("\n".join(lines).strip("\n"))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")

TARGET_JAR = "Mekanism-Suite-26.4.jar"
TARGET_CLASS = "mekanism/common/network/to_client/PacketUpdateTile.class"
NEGATIVE_CLASS = "mekanism/common/network/PacketUtils.class"

JAVA_HELPER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMekanismTilePacket {
    private static final String OWNER = "mekanism/common/network/to_client/PacketUpdateTile";
    private static final String HANDLE_NAME = "handle";
    private static final String HANDLE_DESC =
        "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V";
    private static final String LOGGER_OWNER = "org/slf4j/Logger";
    private static final String LOGGER_DESC =
        "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V";
    private static final String LOG_MSG =
        "Update tile packet received for position: {} in world: {}, but no valid tile was found.";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchMekanismTilePacket <check|apply> <in.class> [out.class]");
            System.exit(2);
        }
        String mode = args[0];
        if (!"check".equals(mode) && !"apply".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        if ("apply".equals(mode) && outPath == null) {
            System.err.println("Missing output path for apply mode");
            System.exit(2);
        }

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!OWNER.equals(cn.name)) {
            System.err.println("UNEXPECTED_CLASS: " + cn.name);
            System.exit(1);
        }

        MethodNode handle = null;
        for (MethodNode m : cn.methods) {
            if (HANDLE_NAME.equals(m.name) && HANDLE_DESC.equals(m.desc)) {
                handle = m;
                break;
            }
        }
        if (handle == null) {
            throw new IllegalStateException("Missing " + OWNER + "." + HANDLE_NAME + HANDLE_DESC);
        }

        MethodInsnNode warnCall = null;
        MethodInsnNode debugCall = null;
        int warnCount = 0;
        int debugCount = 0;

        for (AbstractInsnNode insn = handle.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (!(insn instanceof LdcInsnNode ldc) || !LOG_MSG.equals(ldc.cst)) {
                continue;
            }
            for (AbstractInsnNode cur = insn.getNext(); cur != null; cur = cur.getNext()) {
                if (cur instanceof LdcInsnNode) {
                    break;
                }
                if (cur instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && LOGGER_OWNER.equals(mi.owner)
                        && LOGGER_DESC.equals(mi.desc)) {
                    if ("warn".equals(mi.name)) {
                        warnCall = mi;
                        warnCount++;
                    } else if ("debug".equals(mi.name)) {
                        debugCall = mi;
                        debugCount++;
                    }
                    break;
                }
            }
        }

        if (warnCount == 0 && debugCount == 0) {
            throw new IllegalStateException("Could not locate target logger call in " + OWNER + "." + HANDLE_NAME);
        }
        if (warnCount > 1 || debugCount > 1 || (warnCount > 0 && debugCount > 0)) {
            throw new IllegalStateException(
                "Ambiguous logger calls in " + OWNER + "." + HANDLE_NAME
                    + ": warn=" + warnCount + " debug=" + debugCount);
        }

        boolean patched = (debugCount == 1 && debugCall != null);
        if ("check".equals(mode)) {
            verifyBytes(raw);
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            System.exit(patched ? 0 : 1);
        }

        if (patched) {
            verifyBytes(raw);
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        warnCall.name = "debug";
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED");
    }

    private static void verifyBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, false), ClassReader.EXPAND_FRAMES);
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        try {
            ClassReader vcr = new ClassReader(bytes);
            ClassNode vcn = new ClassNode();
            vcr.accept(vcn, ClassReader.EXPAND_FRAMES);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : vcn.methods) {
                if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                    continue;
                }
                analyzer.analyze(vcn.name, mn);
            }
        } catch (Exception ex) {
            ex.printStackTrace(pw);
            throw new IllegalStateException("BasicVerifier failed: " + sw, ex);
        }
        System.out.println("BASIC_VERIFIER_OK methods=" + checked.methods.size());
    }
}
"""


def resolve_target_jars(inputs: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for item in inputs:
        if item.is_dir():
            cand = item / TARGET_JAR
            if cand.is_file() and cand.resolve() not in seen:
                found.append(cand)
                seen.add(cand.resolve())
        elif item.is_file() and item.name == TARGET_JAR:
            if item.resolve() not in seen:
                found.append(item)
                seen.add(item.resolve())
        else:
            raise FileNotFoundError(f"Missing target jar {TARGET_JAR} at {item}")
    if not found:
        raise FileNotFoundError(f"No {TARGET_JAR} found in inputs: {inputs}")
    return found


def compile_helper(tmp: Path, asm_cp: str) -> None:
    javac, _ = find_java_tools()
    src = tmp / "PatchMekanismTilePacket.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_helper(
    tmp: Path, asm_cp: str, mode: str, in_cls: Path, out_cls: Path | None = None
) -> subprocess.CompletedProcess[str]:
    _, java = find_java_tools()
    cmd = [java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchMekanismTilePacket", mode, str(in_cls)]
    if out_cls is not None:
        cmd.append(str(out_cls))
    return subprocess.run(cmd, capture_output=True, text=True)


def check_nested_jij_stored(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad.append(info.filename)
    return bad


def strip_signatures_and_rewrite(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        sig_entries = [n for n in names if is_signature_entry(n)]
        manifest_bytes = zf.read("META-INF/MANIFEST.MF") if "META-INF/MANIFEST.MF" in names else None
    if not sig_entries:
        rewrite_jar_atomic(jar_path, replacements)
        return

    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        sig_set = set(sig_entries)
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if info.filename in sig_set:
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                elif info.filename == "META-INF/MANIFEST.MF" and manifest_bytes is not None:
                    data = strip_manifest_digests(manifest_bytes)
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path, asm_dir: str | None) -> tuple[bool, str]:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        inp = tmp / "in.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                return False, f"MISSING_CLASS: {TARGET_CLASS}"
            inp.write_bytes(zf.read(TARGET_CLASS))
        res = run_helper(tmp, asm_cp, "check", inp)
        out = " | ".join(line.strip() for line in (res.stdout + "\n" + res.stderr).splitlines() if line.strip())
        return res.returncode == 0, out


def apply_jar(jar_path: Path, asm_dir: str | None) -> tuple[str, str]:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        inp = tmp / "in.class"
        outp = tmp / "out.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path}")
            inp.write_bytes(zf.read(TARGET_CLASS))
        res = run_helper(tmp, asm_cp, "apply", inp, outp)
        if res.returncode != 0:
            raise RuntimeError(f"Patch failed:\n{res.stdout}\n{res.stderr}")
        lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
        status = lines[-1] if lines else "UNKNOWN"
        verifier = next((line for line in lines if line.startswith("BASIC_VERIFIER_OK")), "")
        if status == "PATCHED":
            strip_signatures_and_rewrite(jar_path, {TARGET_CLASS: outp.read_bytes()})
        verify_zip_integrity(jar_path)
        bad_jij = check_nested_jij_stored(jar_path)
        if bad_jij:
            raise RuntimeError(f"Compressed nested jars detected: {bad_jij}")
        return status, verifier


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        pre_ok, pre_msg = check_jar(c1, asm_dir)
        s1, v1 = apply_jar(c1, asm_dir)
        h1 = sha256_file(c1)
        post_ok, post_msg = check_jar(c1, asm_dir)
        s1b, v1b = apply_jar(c1, asm_dir)
        h1b = sha256_file(c1)

        s2, _ = apply_jar(c2, asm_dir)
        h2 = sha256_file(c2)

        verify_zip_integrity(c1)
        bad_jij = check_nested_jij_stored(c1)

        # Negative test: running --check against an unrelated class must fail.
        compile_helper(tmp, asm_cp)
        neg = tmp / "neg.class"
        with zipfile.ZipFile(c1, "r") as zf:
            neg.write_bytes(zf.read(NEGATIVE_CLASS))
        neg_res = run_helper(tmp, asm_cp, "check", neg)
        neg_ok = neg_res.returncode != 0

        idem = (h1 == h1b) and (s1b == "ALREADY_PATCHED")
        det = h1 == h2
        all_ok = (
            post_ok
            and idem
            and det
            and neg_ok
            and not bad_jij
            and "BASIC_VERIFIER_OK" in v1
            and "BASIC_VERIFIER_OK" in v1b
            and (s1 in ("PATCHED", "ALREADY_PATCHED"))
            and (s2 in ("PATCHED", "ALREADY_PATCHED"))
        )
        print(
            f"pre_ok={pre_ok} s1={s1} post_ok={post_ok} s1b={s1b} s2={s2} "
            f"IDEM={idem} DET={det} NEG={neg_ok} bad_jij={len(bad_jij)} "
            f"{v1} sha256={h1}"
        )
        if pre_msg:
            print(f"pre_check: {pre_msg}")
        if post_msg:
            print(f"post_check: {post_msg}")
        return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", action="append", type=Path, default=[], help="Target jar or mods directory")
    ap.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    ap.add_argument("targets", nargs="*", type=Path, help="Target jar(s) or mods directory")
    args = ap.parse_args()

    inputs = [*args.jar, *args.targets]
    if not inputs:
        ap.error("Specify at least one jar or mods directory")
    jars = resolve_target_jars(inputs)

    if args.self_test:
        rc = 0
        for jar in jars:
            rc |= self_test(jar, args.asm_dir)
        return rc

    if args.check:
        rc = 0
        for jar in jars:
            ok, msg = check_jar(jar, args.asm_dir)
            print(f"{jar.name}: {msg}")
            if not ok:
                rc = 1
        return rc

    for jar in jars:
        before = sha256_file(jar)
        status, verifier = apply_jar(jar, args.asm_dir)
        after = sha256_file(jar)
        print(f"{jar.name}: {status} {verifier} size={jar.stat().st_size} before={before} after={after}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
