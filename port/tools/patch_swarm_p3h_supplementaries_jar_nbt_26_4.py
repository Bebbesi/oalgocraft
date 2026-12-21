#!/usr/bin/env python3
"""Swarm Phase 3h Supplementaries MobContainer.load(ValueInput) patcher (MC 26.4 / NeoForge 26.4.0.32-beta).

Root cause (#166 / #182):
  net/mehvahdjukaar/supplementaries/common/misc/mob_container/MobContainer.load(ValueInput)
  unconditionally invokes `input.read(MobContainer$MobData.CODEC).ifPresent(...)` on every
  loaded Supplementaries JarBlockTile, including empty/cookie/fluid jars that contain neither
  "MobHolder" nor "BucketHolder" (e.g. supplementaries:galleon/hull_room01). Because MC 26.4
  ValueInput.read(MapCodec) reports decode failures to ProblemReporter, every non-mob jar emits:
    [Warning] Failed to decode from map: No key BucketHolder

Fix (1 class, 1 method, strictly content-matched on MobContainer.class):
  Inject an early return at the head of MobContainer.load(ValueInput):
    if (input.child("MobHolder").isEmpty() && input.child("BucketHolder").isEmpty()) {
        return;
    }
  Both MobContainer$MobData$Bucket.CODEC and MobContainer$MobData$Entity.CODEC are
  RecordCodecBuilder (CompoundTag) codecs stored under "MobHolder" / "BucketHolder", so
  ValueInput.child(String) checks key presence silently with 100% identical runtime behavior
  for every jar (mob, bucket, fluid, cookie, or empty).

Idempotent, deterministic, strictly byte-for-byte commutative ZIP rewrite (DEFLATE level 6,
preserves original entry date_time, external_attr, and STORED/DEFLATED compress_type, RFC 822
folded MANIFEST.MF digest stripping, CheckClassAdapter + testzip() + exact entry check, 8x500ms
atomic replace).

Usage:
    python -B port/tools/patch_swarm_p3h_supplementaries_jar_nbt_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
    python -B port/tools/patch_swarm_p3h_supplementaries_jar_nbt_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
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
TARGET_CLASS = "net/mehvahdjukaar/supplementaries/common/misc/mob_container/MobContainer.class"
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3hSupplementariesJarPatcher {
    private static final String OWNER = "net/mehvahdjukaar/supplementaries/common/misc/mob_container/MobContainer";
    private static final String MOB_DATA = OWNER + "$MobData";
    private static final String VALUE_INPUT = "net/minecraft/world/level/storage/ValueInput";
    private static final String LOAD_DESC = "(L" + VALUE_INPUT + ";)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP3hSupplementariesJarPatcher <apply|check> <class_file>");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        Path clsPath = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(clsPath);
        byte[] updated = patchMobContainer(orig);
        if (updated == null) {
            verifyClassStructure(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        verifyClassStructure(updated);
        if (apply) {
            Files.write(clsPath, updated);
            System.out.println("PATCHED");
        } else {
            System.out.println("UNPATCHED");
        }
    }

    private static byte[] patchMobContainer(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("load".equals(m.name) && LOAD_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("MobContainer.load(ValueInput)V not found");
        }

        boolean hasMobHolderLdc = false;
        boolean hasBucketHolderLdc = false;
        boolean hasChildCall = false;
        boolean hasCodecGet = false;
        boolean hasReadCall = false;

        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc) {
                if ("MobHolder".equals(ldc.cst)) {
                    hasMobHolderLdc = true;
                } else if ("BucketHolder".equals(ldc.cst)) {
                    hasBucketHolderLdc = true;
                }
            } else if (insn instanceof MethodInsnNode mi) {
                if (VALUE_INPUT.equals(mi.owner) && "child".equals(mi.name)
                        && "(Ljava/lang/String;)Ljava/util/Optional;".equals(mi.desc)) {
                    hasChildCall = true;
                } else if (VALUE_INPUT.equals(mi.owner) && "read".equals(mi.name)
                        && "(Lcom/mojang/serialization/MapCodec;)Ljava/util/Optional;".equals(mi.desc)) {
                    hasReadCall = true;
                }
            } else if (insn instanceof FieldInsnNode fi) {
                if (fi.getOpcode() == Opcodes.GETSTATIC && MOB_DATA.equals(fi.owner) && "CODEC".equals(fi.name)) {
                    hasCodecGet = true;
                }
            }
        }

        if (hasMobHolderLdc && hasBucketHolderLdc && hasChildCall) {
            return null;
        }
        if (!hasCodecGet || !hasReadCall) {
            throw new IllegalStateException("Unexpected MobContainer.load(ValueInput)V body");
        }

        // Preserve leading LabelNode(s) (LocalVariableTable start anchor) before injecting guard.
        AbstractInsnNode anchor = target.instructions.getFirst();
        while (anchor != null && anchor.getOpcode() < 0) {
            anchor = anchor.getNext();
        }
        if (anchor == null) {
            throw new IllegalStateException("Empty MobContainer.load(ValueInput)V instructions");
        }

        LabelNode continueLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new LdcInsnNode("MobHolder"));
        guard.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, VALUE_INPUT, "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, continueLabel));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new LdcInsnNode("BucketHolder"));
        guard.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, VALUE_INPUT, "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, continueLabel));

        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(continueLabel);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        target.instructions.insertBefore(anchor, guard);
        target.maxStack = Math.max(target.maxStack, 2);
        target.maxLocals = Math.max(target.maxLocals, 2);

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClassStructure(byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        ClassWriter cw = new ClassWriter(0);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cr.accept(cca, 0);
    }
}
"""


def default_client_root() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local_app_data / "OalgoCraft" / "_client"


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    env_dir = os.environ.get("OALGO_ASM_DIR") or os.environ.get("ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_jdk_executable(name: str, extra_fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    for cand in extra_fallbacks:
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        prog = Path(os.environ.get("ProgramFiles") or "C:/Program Files")
        for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu"):
            vdir = prog / vendor
            if vdir.is_dir():
                for cand in sorted(vdir.glob(f"jdk-*/bin/{exe}"), reverse=True):
                    if cand.is_file():
                        return str(cand)
    return name


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="surrogateescape")
    sections = re.split(r"(?:\r?\n){2,}", text.strip("\r\n"))
    if not sections:
        return raw
    kept: list[str] = [sections[0]]
    for sec in sections[1:]:
        unfolded = re.sub(r"\r?\n ", "", sec)
        lines = [ln for ln in unfolded.splitlines() if ln.strip()]
        has_digest = any(
            re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            for ln in lines
        )
        if not has_digest:
            kept.append(sec)
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8", errors="surrogateescape")


def atomic_replace(src: Path, dst: Path) -> None:
    last_err: OSError | None = None
    for _ in range(8):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last_err = exc
            time.sleep(0.5)
    assert last_err is not None
    raise last_err


def jar_contains_target(jar: Path) -> bool:
    try:
        with zipfile.ZipFile(jar, "r") as zf:
            return TARGET_CLASS in zf.namelist()
    except zipfile.BadZipFile:
        return False


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            res = p.resolve()
            if res not in seen and jar_contains_target(p):
                seen.add(res)
                jars.append(p)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar"), key=lambda x: x.name.lower()):
                res = cand.resolve()
                if res not in seen and jar_contains_target(cand):
                    seen.add(res)
                    jars.append(cand)
        else:
            raise RuntimeError(f"no such file or directory: {p}")
    return jars


def rewrite_jar(jar: Path, replacement_bytes: bytes) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3h_supp_", suffix=".jar", dir=str(jar.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                fname = info.filename
                if SIG_RE.match(fname) or fname in seen:
                    continue
                seen.add(fname)
                data = replacement_bytes if fname == TARGET_CLASS else zin.read(fname)
                if had_sig and fname == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(fname, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    expected.append((fname, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((fname, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(out_path, jar)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def verify_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {jp.name} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if SIG_RE.match(info.filename):
                    print(f"SIGNATURE_PRESENT: {jp.name} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nzf:
                            if nzf.testzip() is not None:
                                print(f"CORRUPT_NESTED_JAR: {jp.name} :: {info.filename}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {jp.name} :: {info.filename} -> {exc}", file=sys.stderr)
                        issues += 1
    return issues


def process_jars(apply: bool, jars: list[Path], asm_dir: str | None) -> int:
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir or set OALGO_ASM_DIR.", file=sys.stderr)
        return 2

    client_root = default_client_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    javac_bin = find_jdk_executable("javac", [client_root / "runtime" / "java-25" / "bin" / f"javac{exe_suffix}"])
    java_bin = find_jdk_executable("java", [client_root / "runtime" / "java-25" / "bin" / f"java{exe_suffix}"])

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="p3h_supp_") as tmp:
        tmp_path = Path(tmp)
        src = tmp_path / "SwarmP3hSupplementariesJarPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return 2

        run_cp = cp + os.pathsep + tmp
        pending = 0
        for idx, jar in enumerate(jars):
            cls_file = tmp_path / f"MobContainer_{idx}.class"
            with zipfile.ZipFile(jar, "r") as zf:
                cls_file.write_bytes(zf.read(TARGET_CLASS))
            run_res = subprocess.run(
                [java_bin, "-cp", run_cp, "SwarmP3hSupplementariesJarPatcher", "apply" if apply else "check", str(cls_file)],
                capture_output=True,
                text=True,
            )
            if run_res.returncode != 0:
                print(f"ERROR on {jar.name}: {run_res.stderr or run_res.stdout}", file=sys.stderr)
                return 2
            status = run_res.stdout.strip()
            if status == "ALREADY_PATCHED":
                if not apply:
                    print(f"ALREADY_PATCHED: {jar.name} :: {TARGET_CLASS}")
            elif status == "UNPATCHED":
                print(f"UNPATCHED: {jar.name} :: {TARGET_CLASS}", file=sys.stderr)
                pending += 1
            elif status == "PATCHED":
                rewrite_jar(jar, cls_file.read_bytes())
                print(f"PATCHED: {jar.name} ({TARGET_CLASS})")
            else:
                print(f"ERROR unexpected ASM output on {jar.name}: {status!r}", file=sys.stderr)
                return 2

        if not apply and pending:
            return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    args = ap.parse_args()

    try:
        jars = collect_target_jars(args.targets)
        if not jars:
            print("No Supplementaries jar containing MobContainer.class found.", file=sys.stderr)
            return 0

        rc = process_jars(args.apply, jars, args.asm_dir)
        if rc != 0:
            return rc
        if verify_archives(jars) != 0:
            return 2
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
