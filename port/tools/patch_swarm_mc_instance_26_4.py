#!/usr/bin/env python3
"""Swarm Run 10 N16 (MC 26.4) systemic `static Minecraft.getInstance()` patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Scans all outer jars (and nested `.jar` entries, including `META-INF/jarjar/*.jar`) in a
mods directory, preserves `ZipEntry.STORED` + CRC32 + size on nested `.jar` and
originally-`STORED` entries, and atomically replaces only jars that actually change.

Root cause (N16):
  In MC 26.4 / NeoForge 26.4.0.32-beta, several client classes (e.g. `upgrade_aquatic`
  `RenderOverlays.MC`, HUD/overlay layers, tick handlers, wrappers, and mixins) run
  `<clinit>` before `Minecraft.<init>` assigns `Minecraft.instance`, permanently caching
  `null` in `static [final] Minecraft` fields initialized via `Minecraft.getInstance()`.
  Reading those fields later (e.g. on the first in-world HUD frame) throws NPE.

Transformation:
  1. Pass 1 collects every `static` field of type `Lnet/minecraft/client/Minecraft;`
     (excluding `net/minecraft/client/Minecraft` itself), the class superclass map
     (`superMap`), and every `PUTSTATIC` of type `Lnet/minecraft/client/Minecraft;` across
     all scanned outer and nested jars (scoped per container so duplicate JiJ copies of
     libraries like `catnip` or `TRansition` are each validated independently).
  2. A field is eligible strictly when, in every container that writes it (resolving
     `PUTSTATIC` owners up `superMap`), it has **exactly 1** `PUTSTATIC`, located in the
     declaring class's `<clinit>` and directly preceded (ignoring debug/frame nodes) by
     `INVOKESTATIC net/minecraft/client/Minecraft.getInstance()Lnet/minecraft/client/Minecraft;`.
     Both `static final` and effectively-final `static` fields qualify; lazily-reassigned
     or multi-write fields are left untouched.
  3. Pass 2 rewrites every `GETSTATIC` targeting an eligible field — including cross-class
     reads, cross-jar reads, and subclass-owner `GETSTATIC Sub.mc` resolved via `superMap`
     — to `INVOKESTATIC net/minecraft/client/Minecraft.getInstance()Lnet/minecraft/client/Minecraft;`
     using `new ClassWriter(cr, 0)` (exact same stack/local/frame effect: 0 popped, 1
     `Minecraft` pushed) and validates every modified class with `CheckClassAdapter`.
     The original field and `<clinit>` `PUTSTATIC` are kept intact (preserving binary
     compatibility and compatibility with `patch_neoforge_26_4_32.py`'s `KeyHandler` check).

Usage:
    python port/tools/patch_swarm_mc_instance_26_4.py --apply <mods_dir> [--exclude a.jar,b.jar] [--asm-dir <path>]
    python port/tools/patch_swarm_mc_instance_26_4.py --check <mods_dir> [--exclude a.jar,b.jar] [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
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

public final class SwarmMcInstancePatcher {
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String MC_DESC = "Lnet/minecraft/client/Minecraft;";
    private static final String MC_GET_DESC = "()Lnet/minecraft/client/Minecraft;";
    private static final byte[] MC_DESC_BYTES = MC_DESC.getBytes(StandardCharsets.UTF_8);

    private record FieldRef(String owner, String name) {}
    private record ScopedField(String container, String owner, String name) {}
    private record RawPut(String container, String callerClass, String callerMethod, String owner, String name, boolean isPrevGetInst) {}

    private static final Map<String, String> superMap = new HashMap<>();
    private static final Set<FieldRef> allDeclared = new HashSet<>();
    private static final Map<FieldRef, Set<String>> declaredIn = new LinkedHashMap<>();
    private static final List<RawPut> rawPuts = new ArrayList<>();
    private static final Set<FieldRef> eligible = new HashSet<>();

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: SwarmMcInstancePatcher <apply|check> <modsDir> <excludeCsv>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path modsDir = Paths.get(args[1]);
        if (!Files.isDirectory(modsDir)) {
            System.err.println("Not a directory: " + modsDir);
            System.exit(2);
        }
        Set<String> excludes = new HashSet<>();
        if (!args[2].isEmpty()) {
            for (String s : args[2].split(",")) {
                String t = s.trim();
                if (!t.isEmpty()) excludes.add(t);
            }
        }

        List<Path> outerJars = new ArrayList<>();
        int skippedExcluded = 0;
        try (var stream = Files.list(modsDir)) {
            for (Path p : stream.sorted().toList()) {
                if (!Files.isRegularFile(p) || !p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".jar")) {
                    continue;
                }
                if (excludes.contains(p.getFileName().toString())) {
                    skippedExcluded++;
                    continue;
                }
                outerJars.add(p);
            }
        }

        // Pass 1: collect superclass hierarchy, declared static Minecraft fields, and all PUTSTATICs.
        int nestedScanned = 0;
        for (Path jar : outerJars) {
            String jn = jar.getFileName().toString();
            try (ZipFile zf = new ZipFile(jar.toFile())) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    if (ze.isDirectory()) continue;
                    String name = ze.getName();
                    if (name.endsWith(".class")) {
                        byte[] raw;
                        try (InputStream is = zf.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        scanClassPass1(jn, raw);
                    } else if (name.toLowerCase(Locale.ROOT).endsWith(".jar")) {
                        nestedScanned++;
                        String sub = jn + "!" + name;
                        byte[] jarBytes;
                        try (InputStream is = zf.getInputStream(ze)) {
                            jarBytes = is.readAllBytes();
                        }
                        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
                            ZipEntry nze;
                            while ((nze = zis.getNextEntry()) != null) {
                                if (!nze.isDirectory() && nze.getName().endsWith(".class")) {
                                    scanClassPass1(sub, zis.readAllBytes());
                                }
                            }
                        } catch (ZipException ignored) {
                            // Non-zip resource ending in .jar
                        }
                    }
                }
            }
        }

        // Resolve eligibility per (container, declaringOwner, name), then intersect across containers.
        Map<ScopedField, Integer> totalPuts = new HashMap<>();
        Map<ScopedField, Integer> validClinitPuts = new HashMap<>();
        for (RawPut rp : rawPuts) {
            FieldRef decl = resolveDeclared(rp.owner(), rp.name());
            if (decl == null) continue;
            ScopedField sf = new ScopedField(rp.container(), decl.owner(), decl.name());
            totalPuts.merge(sf, 1, Integer::sum);
            boolean valid = "<clinit>".equals(rp.callerMethod())
                    && decl.owner().equals(rp.callerClass())
                    && rp.isPrevGetInst();
            if (valid) {
                validClinitPuts.merge(sf, 1, Integer::sum);
            }
        }
        Set<FieldRef> disqualified = new HashSet<>();
        for (var e : totalPuts.entrySet()) {
            ScopedField sf = e.getKey();
            int tot = e.getValue();
            int ok = validClinitPuts.getOrDefault(sf, 0);
            FieldRef fr = new FieldRef(sf.owner(), sf.name());
            if (tot == 1 && ok == 1) {
                eligible.add(fr);
            } else {
                disqualified.add(fr);
            }
        }
        eligible.removeAll(disqualified);

        // Pass 2: check or rewrite every GETSTATIC referencing an eligible field.
        int modifiedOuterJars = 0;
        int modifiedNestedJars = 0;
        int modifiedClasses = 0;
        int totalGetsRewritten = 0;
        int subclassGetsRewritten = 0;
        int crossClassGetsRewritten = 0;
        Set<String> modifiedJarNames = new TreeSet<>();
        Map<String, Integer> perOuterGets = new LinkedHashMap<>();

        for (Path jar : outerJars) {
            String jn = jar.getFileName().toString();
            Map<String, byte[]> outerUpdates = new LinkedHashMap<>();
            int jarClasses = 0;
            int jarNested = 0;
            int jarGets = 0;

            try (ZipFile zf = new ZipFile(jar.toFile())) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    if (ze.isDirectory()) continue;
                    String name = ze.getName();
                    if (name.endsWith(".class")) {
                        byte[] raw;
                        try (InputStream is = zf.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        if (!containsBytes(raw, MC_DESC_BYTES)) continue;
                        RewriteResult rr = rewriteClass(raw, apply);
                        if (rr.totalGets > 0) {
                            jarClasses++;
                            jarGets += rr.totalGets;
                            subclassGetsRewritten += rr.subclassGets;
                            crossClassGetsRewritten += rr.crossClassGets;
                            if (apply) {
                                outerUpdates.put(name, rr.bytes);
                            } else {
                                outerUpdates.put(name, new byte[0]);
                            }
                            System.out.println((apply ? "[ASM PATCHED] " : "[ASM PENDING] ")
                                    + jn + " :: " + name + " (gets=" + rr.totalGets
                                    + (rr.subclassGets > 0 ? ", sub=" + rr.subclassGets : "")
                                    + (rr.crossClassGets > 0 ? ", cross=" + rr.crossClassGets : "") + ")");
                        }
                    } else if (name.toLowerCase(Locale.ROOT).endsWith(".jar")) {
                        byte[] jarBytes;
                        try (InputStream is = zf.getInputStream(ze)) {
                            jarBytes = is.readAllBytes();
                        }
                        if (!containsBytes(jarBytes, new byte[]{'P', 'K'})) continue;
                        NestedResult nr = processNestedJar(jn + "!" + name, jarBytes, apply);
                        if (nr.gets > 0) {
                            jarNested++;
                            jarClasses += nr.classes;
                            jarGets += nr.gets;
                            subclassGetsRewritten += nr.subclassGets;
                            crossClassGetsRewritten += nr.crossClassGets;
                            outerUpdates.put(name, apply ? nr.rebuiltJar : new byte[0]);
                        }
                    }
                }
            }

            if (jarGets > 0) {
                modifiedOuterJars++;
                modifiedNestedJars += jarNested;
                modifiedClasses += jarClasses;
                totalGetsRewritten += jarGets;
                modifiedJarNames.add(jn);
                perOuterGets.put(jn, jarGets);
                if (apply) {
                    rewriteOuterJar(jar, outerUpdates);
                }
            }
        }

        System.out.println("SUMMARY: scanned_outer=" + outerJars.size()
                + ", excluded=" + skippedExcluded
                + ", scanned_nested=" + nestedScanned
                + ", eligible_fields=" + eligible.size()
                + ", disqualified_fields=" + disqualified.size()
                + ", outer_jars=" + modifiedOuterJars
                + ", nested_jars=" + modifiedNestedJars
                + ", classes=" + modifiedClasses
                + ", getstatics=" + totalGetsRewritten
                + ", subclass_getstatics=" + subclassGetsRewritten
                + ", cross_class_getstatics=" + crossClassGetsRewritten);
        if (!perOuterGets.isEmpty()) {
            System.out.println("JARS: " + perOuterGets);
        }
        if (!apply && totalGetsRewritten > 0) {
            System.exit(1);
        }
    }

    private record RewriteResult(byte[] bytes, int totalGets, int subclassGets, int crossClassGets) {}
    private record NestedResult(byte[] rebuiltJar, int classes, int gets, int subclassGets, int crossClassGets) {}

    private static NestedResult processNestedJar(String label, byte[] jarBytes, boolean apply) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        List<byte[]> payloads = new ArrayList<>();
        int classes = 0;
        int gets = 0;
        int subGets = 0;
        int crossGets = 0;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry nze;
            while ((nze = zis.getNextEntry()) != null) {
                byte[] raw = nze.isDirectory() ? new byte[0] : zis.readAllBytes();
                byte[] finalBytes = raw;
                if (!nze.isDirectory() && nze.getName().endsWith(".class") && containsBytes(raw, MC_DESC_BYTES)) {
                    RewriteResult rr = rewriteClass(raw, apply);
                    if (rr.totalGets > 0) {
                        classes++;
                        gets += rr.totalGets;
                        subGets += rr.subclassGets;
                        crossGets += rr.crossClassGets;
                        if (apply) finalBytes = rr.bytes;
                        System.out.println((apply ? "[ASM PATCHED] " : "[ASM PENDING] ")
                                + label + " :: " + nze.getName() + " (gets=" + rr.totalGets
                                + (rr.subclassGets > 0 ? ", sub=" + rr.subclassGets : "")
                                + (rr.crossClassGets > 0 ? ", cross=" + rr.crossClassGets : "") + ")");
                    }
                }
                if (apply) {
                    entries.add(nze);
                    payloads.add(finalBytes);
                }
            }
        } catch (ZipException e) {
            return new NestedResult(null, 0, 0, 0, 0);
        }
        if (gets == 0 || !apply) {
            return new NestedResult(null, classes, gets, subGets, crossGets);
        }
        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length + 1024);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            for (int i = 0; i < entries.size(); i++) {
                ZipEntry src = entries.get(i);
                byte[] data = payloads.get(i);
                ZipEntry dst = new ZipEntry(src.getName());
                if (src.getTime() > 0) dst.setTime(src.getTime());
                boolean keepStored = src.isDirectory()
                        || src.getMethod() == ZipEntry.STORED
                        || src.getName().toLowerCase(Locale.ROOT).endsWith(".jar");
                writeEntry(zos, dst, data, keepStored);
            }
        }
        return new NestedResult(baos.toByteArray(), classes, gets, subGets, crossGets);
    }

    private static void scanClassPass1(String container, byte[] bytes) {
        ClassReader cr;
        try {
            cr = new ClassReader(bytes);
        } catch (Throwable t) {
            return;
        }
        String className = cr.getClassName();
        if (MC.equals(className)) return;
        String superName = cr.getSuperName();
        if (superName != null) {
            superMap.putIfAbsent(className, superName);
        }
        if (!containsBytes(bytes, MC_DESC_BYTES)) return;

        ClassNode cn = new ClassNode();
        try {
            cr.accept(cn, ClassReader.SKIP_DEBUG);
        } catch (Throwable t) {
            return;
        }
        for (FieldNode fn : cn.fields) {
            if ((fn.access & Opcodes.ACC_STATIC) != 0 && MC_DESC.equals(fn.desc)) {
                FieldRef fr = new FieldRef(className, fn.name);
                allDeclared.add(fr);
                declaredIn.computeIfAbsent(fr, k -> new TreeSet<>()).add(container);
            }
        }
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.PUTSTATIC
                        && MC_DESC.equals(fi.desc)
                        && !MC.equals(fi.owner)) {
                    AbstractInsnNode prev = prevReal(fi);
                    boolean isGetInst = prev instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && MC.equals(mi.owner)
                            && "getInstance".equals(mi.name)
                            && MC_GET_DESC.equals(mi.desc);
                    rawPuts.add(new RawPut(container, className, mn.name, fi.owner, fi.name, isGetInst));
                }
            }
        }
    }

    private static FieldRef resolveDeclared(String owner, String name) {
        String cur = owner;
        int depth = 0;
        while (cur != null && depth < 64) {
            FieldRef fr = new FieldRef(cur, name);
            if (allDeclared.contains(fr)) return fr;
            cur = superMap.get(cur);
            depth++;
        }
        return null;
    }

    private static RewriteResult rewriteClass(byte[] bytes, boolean apply) {
        ClassReader cr;
        try {
            cr = new ClassReader(bytes);
        } catch (Throwable t) {
            return new RewriteResult(null, 0, 0, 0);
        }
        String className = cr.getClassName();
        if (MC.equals(className)) return new RewriteResult(null, 0, 0, 0);

        final int[] counts = new int[3]; // total, subclass, crossClass
        ClassWriter cw = apply ? new ClassWriter(cr, 0) : null;
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                MethodVisitor mv = super.visitMethod(access, name, descriptor, signature, exceptions);
                return new MethodVisitor(Opcodes.ASM9, mv) {
                    @Override
                    public void visitFieldInsn(int opcode, String owner, String fname, String fdesc) {
                        if (opcode == Opcodes.GETSTATIC && MC_DESC.equals(fdesc) && !MC.equals(owner)) {
                            FieldRef decl = resolveDeclared(owner, fname);
                            if (decl != null && eligible.contains(decl)) {
                                counts[0]++;
                                if (!decl.owner().equals(owner)) counts[1]++;
                                if (!decl.owner().equals(className)) counts[2]++;
                                if (apply && this.mv != null) {
                                    this.mv.visitMethodInsn(Opcodes.INVOKESTATIC, MC, "getInstance", MC_GET_DESC, false);
                                }
                                return;
                            }
                        }
                        super.visitFieldInsn(opcode, owner, fname, fdesc);
                    }
                };
            }
        };
        cr.accept(cv, apply ? 0 : ClassReader.SKIP_DEBUG);
        if (counts[0] == 0 || !apply) {
            return new RewriteResult(null, counts[0], counts[1], counts[2]);
        }
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);
        return new RewriteResult(out, counts[0], counts[1], counts[2]);
    }

    private static void rewriteOuterJar(Path jarPath, Map<String, byte[]> updates) throws Exception {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmmcinst.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    ZipEntry outEntry = new ZipEntry(name);
                    if (ze.getTime() > 0) outEntry.setTime(ze.getTime());
                    byte[] replaced = updates.get(name);
                    byte[] data;
                    boolean isNestedJar = name.toLowerCase(Locale.ROOT).endsWith(".jar");
                    if (replaced != null) {
                        data = replaced;
                    } else if (ze.isDirectory()) {
                        data = new byte[0];
                    } else {
                        try (InputStream is = inZip.getInputStream(ze)) {
                            data = is.readAllBytes();
                        }
                    }
                    boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || isNestedJar;
                    writeEntry(outZip, outEntry, data, keepStored);
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry entry, byte[] data, boolean stored) throws IOException {
        if (stored) {
            CRC32 crc = new CRC32();
            crc.update(data);
            entry.setMethod(ZipEntry.STORED);
            entry.setSize(data.length);
            entry.setCompressedSize(data.length);
            entry.setCrc(crc.getValue());
        } else {
            entry.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(entry);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getPrevious();
        while (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode) {
            c = c.getPrevious();
        }
        return c;
    }

    private static boolean containsBytes(byte[] haystack, byte[] needle) {
        int n = needle.length;
        int limit = haystack.length - n;
        if (limit < 0) return false;
        byte first = needle[0];
        for (int i = 0; i <= limit; i++) {
            if (haystack[i] != first) continue;
            int j = 1;
            while (j < n && haystack[i + j] == needle[j]) j++;
            if (j == n) return true;
        }
        return false;
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def run_asm(mods_dir: Path, apply: bool, excludes: list[str], asm_dir: str | None) -> int:
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")
    excl_csv = ",".join(sorted({x.strip() for part in excludes for x in part.split(",") if x.strip()}))
    with tempfile.TemporaryDirectory(prefix="swarm_mc_inst_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmMcInstancePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(f"ERROR: javac failed:\n{c_res.stdout}{c_res.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmMcInstancePatcher", mode, str(mods_dir), excl_csv],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.stderr.strip():
            print(r_res.stderr.strip(), file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Systemically replace GETSTATIC on <clinit>-cached Minecraft.getInstance() fields with INVOKESTATIC Minecraft.getInstance()."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply fixes across MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check MODS_DIR (exit 1 if pending).")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="JAR[,JAR...]",
        help="Comma-separated outer jar filename(s) to skip (repeatable).",
    )
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    rc = run_asm(mods_dir, apply=apply, excludes=args.exclude, asm_dir=args.asm_dir)
    if rc == 0:
        print(f"McInstance {'apply' if apply else 'check'}: OK")
    elif rc == 1 and not apply:
        print("McInstance check: pending GETSTATIC(s) found")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
