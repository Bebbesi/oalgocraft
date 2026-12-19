#!/usr/bin/env python3
"""Swarm Phase 2g AbstractArrow.isInGround() StackOverflowError patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  irons_spellbooks-26.4-3.16.4.jar

Root cause:
  `io.redspace.ironsspellbooks.mixin.AbstractArrowAccessor` declares:
      @Invoker("isInGround") boolean isInGround();
  In MC 26.4 `net.minecraft.world.entity.projectile.arrow.AbstractArrow` already declares
  `protected boolean isInGround()`. Because the `@Invoker` method name matches the target
  method name, SpongePowered Mixin's `AccessorGeneratorMethodProxy` emits a method named
  `isInGround()Z` that invokes `this.isInGround()Z`, overwriting the vanilla method with
  unconditional infinite recursion (`StackOverflowError` on the first arrow/dart tick).

Fix:
  1. In `io/redspace/ironsspellbooks/mixin/AbstractArrowAccessor.class`:
     Renames `isInGround()Z` -> `callIsInGround()Z` (canonical Mixin `call*` invoker
     prefix, 0 collisions across MC + all 324 jars), keeping `@Invoker("isInGround")` intact.
  2. Across every `.class` entry in `irons_spellbooks-26.4-3.16.4.jar` (exact 1 caller:
     `io/redspace/ironsspellbooks/spells/ender/ShadowSlashSpell.class`):
     Rewrites `AbstractArrowAccessor.isInGround()Z` call sites (and any `InvokeDynamic`
     `Handle` bootstrap args) to `AbstractArrowAccessor.callIsInGround()Z`.

Preserves `ZipEntry.STORED` + CRC32 + size on existing `STORED` entries/dirs, uses
explicit `DEFLATE` level 6 for compressed entries, preserves exact frames/maxs via
`ClassWriter(0)`, validates modified bytecode with `CheckClassAdapter(..., true)`,
verifies full stream/CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2g_arrow_so_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2g_arrow_so_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

TARGET_JAR = "irons_spellbooks-26.4-3.16.4.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2gArrowSoAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    private static final String ACCESSOR = "io/redspace/ironsspellbooks/mixin/AbstractArrowAccessor";
    private static final String ACCESSOR_ENTRY = ACCESSOR + ".class";
    private static final byte[] ACCESSOR_NEEDLE = ACCESSOR.getBytes(StandardCharsets.ISO_8859_1);
    private static final String OLD_NAME = "isInGround";
    private static final String NEW_NAME = "callIsInGround";
    private static final String DESC = "()Z";
    private static final String INVOKER_DESC = "Lorg/spongepowered/asm/mixin/gen/Invoker;";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2gArrowSoAsmPatcher <apply|check> <jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        int issues = processJar(Path.of(args[1]), apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        List<String> issues = new ArrayList<>();
        boolean sawAccessor = false;
        int totalPatchedCallSites = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/versions/")) {
                    continue;
                }
                if (ACCESSOR_ENTRY.equals(name)) {
                    sawAccessor = true;
                    byte[] orig = readAll(zf.getInputStream(e));
                    byte[] updated = inspectAccessor(orig, issues, apply);
                    if (updated != null) {
                        replacements.put(name, updated);
                    }
                    continue;
                }
                byte[] orig = readAll(zf.getInputStream(e));
                if (!containsBytes(orig, ACCESSOR_NEEDLE)) {
                    continue;
                }
                int[] sites = {0};
                byte[] updated = inspectCaller(name, orig, issues, sites, apply);
                totalPatchedCallSites += sites[0];
                if (updated != null) {
                    replacements.put(name, updated);
                }
            }
        }

        if (!sawAccessor) {
            throw new FileNotFoundException("Missing " + ACCESSOR_ENTRY + " in " + jarPath);
        }

        if (!apply) {
            for (String issue : issues) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + issue);
            }
            if (issues.isEmpty()) {
                System.out.println("ASM_OK: " + fname + " (accessor=" + NEW_NAME + ", callSites=" + totalPatchedCallSites + ")");
            }
            return issues.size();
        }
        if (replacements.isEmpty()) {
            System.out.println("ASM already patched " + fname + " (0 changes, callSites=" + totalPatchedCallSites + ")");
            return 0;
        }

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2g.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zf.getInputStream(in));
                    if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println("ASM patched " + fname + " (" + replacements.size() + " classes: " + String.join(", ", issues) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return issues.size();
    }

    private static byte[] inspectAccessor(byte[] orig, List<String> issues, boolean apply) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, 0);
        MethodNode oldM = findMethod(cn, OLD_NAME, DESC);
        MethodNode newM = findMethod(cn, NEW_NAME, DESC);
        if (oldM == null && newM != null && hasInvokerValue(newM, OLD_NAME)) {
            return null;
        }
        if (oldM == null) {
            throw new IllegalStateException("Neither " + OLD_NAME + DESC + " nor " + NEW_NAME + DESC + " found in " + ACCESSOR);
        }
        if (!hasInvokerValue(oldM, OLD_NAME)) {
            throw new IllegalStateException(ACCESSOR + "." + OLD_NAME + DESC + " missing @Invoker(\"" + OLD_NAME + "\")");
        }
        issues.add("RENAME_ACCESSOR(" + OLD_NAME + "->" + NEW_NAME + ")");
        if (!apply) {
            return null;
        }
        oldM.name = NEW_NAME;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    private static byte[] inspectCaller(String entryName, byte[] orig, List<String> issues, int[] patchedSites, boolean apply) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, 0);
        int oldHits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi
                    && ACCESSOR.equals(mi.owner)
                    && DESC.equals(mi.desc)) {
                    if (OLD_NAME.equals(mi.name)) {
                        oldHits++;
                        if (apply) {
                            mi.name = NEW_NAME;
                        }
                        patchedSites[0]++;
                    } else if (NEW_NAME.equals(mi.name)) {
                        patchedSites[0]++;
                    }
                } else if (insn instanceof InvokeDynamicInsnNode indy && indy.bsmArgs != null) {
                    for (int i = 0; i < indy.bsmArgs.length; i++) {
                        if (indy.bsmArgs[i] instanceof Handle h
                            && ACCESSOR.equals(h.getOwner())
                            && DESC.equals(h.getDesc())) {
                            if (OLD_NAME.equals(h.getName())) {
                                oldHits++;
                                if (apply) {
                                    indy.bsmArgs[i] = new Handle(h.getTag(), h.getOwner(), NEW_NAME, h.getDesc(), h.isInterface());
                                }
                                patchedSites[0]++;
                            } else if (NEW_NAME.equals(h.getName())) {
                                patchedSites[0]++;
                            }
                        }
                    }
                }
            }
        }
        if (oldHits == 0) {
            return null;
        }
        issues.add("REWRITE_CALLER(" + entryName + ":" + oldHits + ")");
        if (!apply) {
            return null;
        }
        ClassWriter cw = new ClassWriter(0);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    private static boolean hasInvokerValue(MethodNode mn, String expected) {
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if (INVOKER_DESC.equals(an.desc) && matchesValue(an, expected)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean matchesValue(AnnotationNode an, String expected) {
        if (an.values == null) {
            return false;
        }
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if ("value".equals(an.values.get(i)) && expected.equals(an.values.get(i + 1))) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean containsBytes(byte[] hay, byte[] needle) {
        outer:
        for (int i = 0; i <= hay.length - needle.length; i++) {
            for (int j = 0; j < needle.length; j++) {
                if (hay[i + j] != needle[j]) {
                    continue outer;
                }
            }
            return true;
        }
        return false;
    }

    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[16384];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify stream + CRC
                    }
                }
            }
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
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

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) {
            return false;
        }
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) {
                continue;
            }
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) {
                    continue;
                }
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) {
                    continue;
                }
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable.")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in required:
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in required):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2g_arrow_so_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2gArrowSoAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2gArrowSoAsmPatcher", mode, str(jar_path)],
            check=False,
        )
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / TARGET_JAR
    return p


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2g AbstractArrow.isInGround() StackOverflowError patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or irons_spellbooks jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or irons_spellbooks jar) to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    jar_path = resolve_target(args.apply if args.apply else args.check)
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc != 0:
        return rc
    if mode == "check":
        verify_zip_integrity(jar_path)
        dt = time.monotonic() - t0
        print(f"Checked {jar_path.name}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
