#!/usr/bin/env python3
"""Swarm Run 12 (MC 26.4 / NeoForge 26.4.0.32-beta) SubtleEffects N22 patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/SubtleEffects-neoforge-26.4-1.15.3.jar

Root cause (N22):
  Java 21+ Math.clamp(value, min, max) throws IllegalArgumentException whenever
  min > max (unlike MC's legacy Mth.clamp). In SubtleEffects, 12 Math.clamp call
  sites exist across 11 classes (0 StrictMath.clamp, 0 in nested jar
  mixinconstraints-1.1.0.jar): 10 use strictly ordered compile-time constants,
  and 2 use dynamic bounds:
  1. einstein/subtle_effects/particle/emitter/SplashEmitter.<init> (pc 153):
     Math.clamp(absVelocity * minScale * 1.5f, minScale, widthModifier * 2.5f)
     where minScale = widthModifier + 0.5f. For small entities with width < 1/3
     (e.g. ItemEntity width = 0.25f -> min = 0.75f > max = 0.625f), splashing
     into water throws IllegalArgumentException: 0.75 > 0.625.
  2. einstein/subtle_effects/util/ParticleSpawnUtil.spawnHeatedWaterParticles
     (pc 142):
     Math.clamp(random.nextDouble(), pos.getY(), pos.getY() + heightOffset),
     which throws if heightOffset < 0.0 or NaN.

Changes (2 classes; all prior SubtleEffects dispenser/fluid patches preserved):
- einstein/subtle_effects/particle/emitter/SplashEmitter.class:
  Replace Math.clamp(FFF)F in <init> with private static oalgo$safeClamp(FFF)F
  implementing legacy Mth.clamp semantics: `value < min ? min : Math.min(value, max)`.
- einstein/subtle_effects/util/ParticleSpawnUtil.class:
  Replace Math.clamp(DDD)D in spawnHeatedWaterParticles with private static
  oalgo$safeClamp(DDD)D implementing `value < min ? min : Math.min(value, max)`.

Usage:
  python port/tools/patch_swarm_run12_subtleeffects_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run12_subtleeffects_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import is_signature_entry

SE_JAR = "SubtleEffects-neoforge-26.4-1.15.3.jar"
TARGET_JARS = (SE_JAR,)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun12SubtleEffectsPatcher {
    private static final String SE_JAR = "SubtleEffects-neoforge-26.4-1.15.3.jar";

    private static final String SPLASH_OWNER = "einstein/subtle_effects/particle/emitter/SplashEmitter";
    private static final String SPLASH_INIT_DESC =
        "(Lnet/minecraft/client/multiplayer/ClientLevel;DDD"
            + "Leinstein/subtle_effects/particle/option/SplashEmitterParticleOptions;)V";

    private static final String PSU_OWNER = "einstein/subtle_effects/util/ParticleSpawnUtil";
    private static final String PSU_HEATED_DESC =
        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
            + "Lnet/minecraft/util/RandomSource;ZDZZI)V";

    private static final String HELPER_NAME = "oalgo$safeClamp";
    private static final String FLOAT_DESC = "(FFF)F";
    private static final String DOUBLE_DESC = "(DDD)D";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun12SubtleEffectsPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (SE_JAR.equals(jarName)) {
                problems += processJar(jarPath, jarName, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            problems += handleEntry(
                zf, jarName, SPLASH_OWNER + ".class", apply, replacements,
                b -> patchClampCall(b, SPLASH_OWNER, "<init>", SPLASH_INIT_DESC, FLOAT_DESC, false));
            problems += handleEntry(
                zf, jarName, PSU_OWNER + ".class", apply, replacements,
                b -> patchClampCall(b, PSU_OWNER, "spawnHeatedWaterParticles", PSU_HEATED_DESC, DOUBLE_DESC, true));
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun12se.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return 1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                } else {
                    System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                    return 1;
                }
            } else if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 1;
        }
    }

    private static byte[] patchClampCall(
        byte[] bytes,
        String owner,
        String methodName,
        String methodDesc,
        String clampDesc,
        boolean isDouble
    ) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode target = findMethod(cn, methodName, methodDesc);
        if (target == null) {
            throw new IllegalStateException("Missing " + owner + "." + methodName + methodDesc);
        }

        boolean changed = false;
        int matched = 0;
        for (AbstractInsnNode n : realInsns(target.instructions)) {
            if (isMethod(n, Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", clampDesc)
                    || isMethod(n, Opcodes.INVOKESTATIC, "java/lang/StrictMath", "clamp", clampDesc)) {
                target.instructions.set(
                    n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, HELPER_NAME, clampDesc, false));
                changed = true;
                matched++;
            } else if (isMethod(n, Opcodes.INVOKESTATIC, owner, HELPER_NAME, clampDesc)) {
                matched++;
            }
        }
        if (matched != 1) {
            throw new IllegalStateException(
                "Expected 1 Math.clamp" + clampDesc + " in " + owner + "." + methodName + ", found " + matched);
        }

        if (findMethod(cn, HELPER_NAME, clampDesc) == null) {
            cn.methods.add(buildSafeClampHelper(clampDesc, isDouble));
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildSafeClampHelper(String desc, boolean isDouble) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, desc, null, null);
        LabelNode lCheckMax = new LabelNode();
        if (isDouble) {
            h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            h.instructions.add(new InsnNode(Opcodes.DCMPG));
            h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lCheckMax));
            h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
            h.instructions.add(new InsnNode(Opcodes.DRETURN));
            h.instructions.add(lCheckMax);
            h.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3, new Object[] {Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            h.instructions.add(new InsnNode(Opcodes.DRETURN));
            h.maxStack = 4;
            h.maxLocals = 6;
        } else {
            h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.FCMPG));
            h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lCheckMax));
            h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.FRETURN));
            h.instructions.add(lCheckMax);
            h.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3, new Object[] {Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT}, 0, new Object[0]));
            h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
            h.instructions.add(new InsnNode(Opcodes.FRETURN));
            h.maxStack = 2;
            h.maxLocals = 3;
        }
        return h;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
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
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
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


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    client_root = default_client_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    javac_bin = find_jdk_executable(
        "javac",
        [client_root / "runtime" / "java-25" / "bin" / f"javac{exe_suffix}"],
    )
    java_bin = find_jdk_executable(
        "java",
        [client_root / "runtime" / "java-25" / "bin" / f"java{exe_suffix}"],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_run12_se_") as tmp:
        src = Path(tmp) / "SwarmRun12SubtleEffectsPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun12SubtleEffectsPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {info.filename} :: {nbad}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {info.filename} -> {exc}", file=sys.stderr)
                        issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 12 (MC 26.4) SubtleEffects N22 patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Run 12 SubtleEffects --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
