#!/usr/bin/env python3
"""Swarm Run 9 (MC 26.4 / NeoForge 26.4.0.32-beta) dedicated-server guard patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/ClientQoL-Suite-26.4.jar

Root cause (#112 / #115):
  On a dedicated server with all 324 client jars dropped in verbatim, NeoForge
  loads immediatelyfast-{common,neoforge}.mixins.json and invokes
  ImmediatelyFastMixinPlugin.onLoad(String) unconditionally (NeoForge 26.4's
  ModFileParser$MixinConfig has only config/requiredMods/behaviorVersion — no
  `side` key on [[mixins]]). onLoad calls ImmediatelyFast.earlyInit() ->
  loadConfig(), throwing NoClassDefFoundError: org/lwjgl/system/MathUtil.

Changes (1 class; zero behavioral change on Dist.CLIENT):
- net/raphimc/immediatelyfast/injection/ImmediatelyFastMixinPlugin.class:
  * onLoad(String): prepend `if (!FMLEnvironment.getDist().isClient()) return;`
    so ImmediatelyFast.earlyInit() and LWJGL/config/PlatformService are never
    touched on a dedicated server.
  * shouldApplyMixin(String, String): prepend
    `if (!FMLEnvironment.getDist().isClient()) return false;`.
  (Verified getRefMapperConfig/acceptTargets/getMixins/preApply/postApply are
  pure no-ops returning null/void, and META-INF/services only declares
  ImmediatelyFast's own PlatformService.)

Usage:
  python port/tools/patch_swarm_run9_server_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run9_server_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

IF_JAR = "ClientQoL-Suite-26.4.jar"
TARGET_JARS = (IF_JAR,)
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
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun9ServerPatcher {
    private static final String IF_JAR = "ClientQoL-Suite-26.4.jar";
    private static final String PLUGIN_OWNER = "net/raphimc/immediatelyfast/injection/ImmediatelyFastMixinPlugin";
    private static final String PLUGIN_ENTRY = PLUGIN_OWNER + ".class";

    private static final String FML_ENV = "net/neoforged/fml/loading/FMLEnvironment";
    private static final String DIST = "net/neoforged/api/distmarker/Dist";
    private static final String GET_DIST_DESC = "()L" + DIST + ";";
    private static final String STRING = "java/lang/String";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun9ServerPatcher <apply|check> <jar>...");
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
            if (IF_JAR.equals(jarName)) {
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
            ZipEntry ze = zf.getEntry(PLUGIN_ENTRY);
            if (ze == null) {
                System.err.println("MISSING_CLASS: " + jarName + " :: " + PLUGIN_ENTRY);
                return 1;
            }
            byte[] orig = readEntry(zf, ze);
            try {
                byte[] updated = patchMixinPlugin(orig);
                if (updated != null) {
                    if (apply) {
                        verifyClassStructure(updated, jarName + " :: " + PLUGIN_ENTRY);
                        replacements.put(PLUGIN_ENTRY, updated);
                    } else {
                        System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + PLUGIN_ENTRY);
                        problems++;
                    }
                } else if (!apply) {
                    verifyClassStructure(orig, jarName + " :: " + PLUGIN_ENTRY);
                }
            } catch (RuntimeException ex) {
                System.err.println("PATCH_ERROR: " + jarName + " :: " + PLUGIN_ENTRY + " -> " + ex.getMessage());
                problems++;
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun9srv.tmp");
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

    private static byte[] patchMixinPlugin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;

        MethodNode onLoad = requireMethod(cn, "onLoad", "(Ljava/lang/String;)V");
        if (!hasClientGuardVoid(realInsns(onLoad.instructions))) {
            InsnList pre = new InsnList();
            LabelNode lCont = new LabelNode();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist", GET_DIST_DESC, false));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(lCont);
            pre.add(new FrameNode(
                Opcodes.F_FULL, 2, new Object[] {PLUGIN_OWNER, STRING}, 0, new Object[0]));
            onLoad.instructions.insertBefore(onLoad.instructions.getFirst(), pre);
            changed = true;
        }

        MethodNode shouldApply = requireMethod(cn, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z");
        if (!hasClientGuardFalse(realInsns(shouldApply.instructions))) {
            InsnList pre = new InsnList();
            LabelNode lCont = new LabelNode();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist", GET_DIST_DESC, false));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
            pre.add(new InsnNode(Opcodes.ICONST_0));
            pre.add(new InsnNode(Opcodes.IRETURN));
            pre.add(lCont);
            pre.add(new FrameNode(
                Opcodes.F_FULL, 3, new Object[] {PLUGIN_OWNER, STRING, STRING}, 0, new Object[0]));
            shouldApply.instructions.insertBefore(shouldApply.instructions.getFirst(), pre);
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasClientGuardVoid(List<AbstractInsnNode> ops) {
        return ops.size() >= 4
            && isMethod(ops.get(0), Opcodes.INVOKESTATIC, FML_ENV, "getDist", GET_DIST_DESC)
            && isMethod(ops.get(1), Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z")
            && ops.get(2).getOpcode() == Opcodes.IFNE
            && ops.get(3).getOpcode() == Opcodes.RETURN;
    }

    private static boolean hasClientGuardFalse(List<AbstractInsnNode> ops) {
        return ops.size() >= 5
            && isMethod(ops.get(0), Opcodes.INVOKESTATIC, FML_ENV, "getDist", GET_DIST_DESC)
            && isMethod(ops.get(1), Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z")
            && ops.get(2).getOpcode() == Opcodes.IFNE
            && ops.get(3).getOpcode() == Opcodes.ICONST_0
            && ops.get(4).getOpcode() == Opcodes.IRETURN;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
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


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_executable(name: str, fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for cand in fallbacks:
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

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    javac_bin = find_executable(
        "javac",
        [Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe")],
    )
    java_bin = find_executable(
        "java",
        [
            Path(local_app_data) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe",
            Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe"),
        ],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_run9_srv_") as tmp:
        src = Path(tmp) / "SwarmRun9ServerPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun9ServerPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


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
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    print(f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename}", file=sys.stderr)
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
    parser = argparse.ArgumentParser(description="Swarm Run 9 (MC 26.4) dedicated-server ImmediatelyFast patcher.")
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
        print(f"Run 9 server --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
