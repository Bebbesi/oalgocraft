#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for /boost Wave D1 (#3164).

Optimizes all 3 Wave D1 JARs with zero StackMapTable changes (`ClassReader.accept(cn, 0)` +
`ClassWriter.COMPUTE_MAXS`), preserving `ZIP_STORED` on nested `META-INF/jarjar/*.jar` entries:
1. `McJty-Suite-26.4.jar`: injects `mcjty/lib/OalgoMcJtyFast` (`Direction.values()` static cache +
   `ConcurrentHashMap<String, Identifier>` for `Identifier.parse` + hoisted `Pattern` regex cache)
   and rewrites non-`<clinit>` callsites across `mcjtylib`/`rftools*`/`xnet`.
2. `Occultism-Suite-26.4.jar`: injects `com/klikli_dev/occultism/OalgoOccultismFast` (`Direction.values()`,
   `Identifier.parse` cache incl. `modonomicon` `BookDataManager`, hoisted `Pattern` regex cache).
3. `Aether-Suite-26.4.jar`: injects `com/aetherteam/aether/OalgoAetherFast` (`Direction.values()`,
   `Identifier.parse` cache, hoisted `Pattern` regex cache).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGETS: dict[str, Path] = {
    "mcjty": Path(r"C:\oalgocraft\_build\merged-suites-v4\McJty-Suite-26.4.jar"),
    "occultism": Path(r"C:\oalgocraft\_build\merged-suites-v5\Occultism-Suite-26.4.jar"),
    "aether": Path(r"C:\oalgocraft\_build\merged-suites-v4\Aether-Suite-26.4.jar"),
}

STUB_DIRECTION = r"""
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST; }
"""

STUB_IDENTIFIER = r"""
package net.minecraft.resources;
public final class Identifier {
    public static Identifier parse(String s) { return null; }
}
"""

HELPER_TEMPLATE = r"""
package {pkg};

import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import net.minecraft.core.Direction;
import net.minecraft.resources.Identifier;

public final class {cls} {
    public static final Direction[] DIRECTIONS = Direction.values();
    private static final ConcurrentHashMap<String, Identifier> ID_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<String, Pattern> PATTERNS = new ConcurrentHashMap<>(32);

    private {cls}() {}

    public static Identifier parseId(String raw) {
        if (raw == null) return Identifier.parse(null);
        Identifier cached = ID_CACHE.get(raw);
        if (cached != null) return cached;
        Identifier parsed = Identifier.parse(raw);
        if (ID_CACHE.size() < 4096) {
            ID_CACHE.putIfAbsent(raw, parsed);
        }
        return parsed;
    }

    private static Pattern pattern(String regex) {
        Pattern p = PATTERNS.get(regex);
        if (p != null) return p;
        p = Pattern.compile(regex);
        if (PATTERNS.size() < 256) {
            PATTERNS.putIfAbsent(regex, p);
        }
        return p;
    }

    public static String replaceAll(String input, String regex, String replacement) {
        return pattern(regex).matcher(input).replaceAll(replacement);
    }

    public static String[] split(String input, String regex) {
        return pattern(regex).split(input, 0);
    }
}
"""

JAVA_DRIVER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchWaveD1 {
    private static final String DIR_OWNER = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String ID_OWNER = "net/minecraft/resources/Identifier";
    private static final String ID_DESC = "Lnet/minecraft/resources/Identifier;";

    private static boolean methodMutatesArray(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min) {
                if (("java/util/Arrays".equals(min.owner) && ("sort".equals(min.name) || "fill".equals(min.name)))
                        || ("java/util/Collections".equals(min.owner) && "shuffle".equals(min.name))) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean isSwitchMapClass(String internalName) {
        int idx = internalName.lastIndexOf('$');
        if (idx < 0 || idx + 1 >= internalName.length()) return false;
        for (int i = idx + 1; i < internalName.length(); i++) {
            if (!Character.isDigit(internalName.charAt(i))) return false;
        }
        return true;
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            an.analyze(cn.name, mn);
        }
    }

    private static int[] transformClass(ClassNode cn, boolean apply, String helperOwner) {
        int unpatched = 0;
        int patched = 0;
        if (helperOwner.equals(cn.name) || isSwitchMapClass(cn.name)) {
            return new int[]{0, 0};
        }
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            boolean canEnum = !methodMutatesArray(mn);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                        && helperOwner.equals(fin.owner)) {
                    patched++;
                } else if (n instanceof MethodInsnNode min) {
                    if (helperOwner.equals(min.owner)) {
                        patched++;
                    } else if (canEnum && min.getOpcode() == Opcodes.INVOKESTATIC
                            && DIR_OWNER.equals(min.owner) && "values".equals(min.name)
                            && ("()" + DIR_ARR).equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new FieldInsnNode(Opcodes.GETSTATIC, helperOwner, "DIRECTIONS", DIR_ARR));
                            patched++;
                        }
                    } else if (min.getOpcode() == Opcodes.INVOKESTATIC
                            && ID_OWNER.equals(min.owner) && "parse".equals(min.name)
                            && ("(Ljava/lang/String;)" + ID_DESC).equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "parseId",
                                "(Ljava/lang/String;)" + ID_DESC, false
                            ));
                            patched++;
                        }
                    } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/String".equals(min.owner) && "replaceAll".equals(min.name)
                            && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "replaceAll",
                                "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false
                            ));
                            patched++;
                        }
                    } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/String".equals(min.owner) && "split".equals(min.name)
                            && "(Ljava/lang/String;)[Ljava/lang/String;".equals(min.desc)) {
                        unpatched++;
                        if (apply) {
                            mn.instructions.set(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, helperOwner, "split",
                                "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", false
                            ));
                            patched++;
                        }
                    }
                }
                n = next;
            }
        }
        return new int[]{unpatched, patched};
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        String mode = args[1];
        Path jarPath = Paths.get(args[2]);
        Path rtDir = Paths.get(args[3]);

        String helperOwner;
        String markerClass;
        if ("mcjty".equals(target)) {
            helperOwner = "mcjty/lib/OalgoMcJtyFast";
            markerClass = "mcjty/lib/ClientEventHandler.class";
        } else if ("occultism".equals(target)) {
            helperOwner = "com/klikli_dev/occultism/OalgoOccultismFast";
            markerClass = "com/klikli_dev/modonomicon/Modonomicon.class";
        } else if ("aether".equals(target)) {
            helperOwner = "com/aetherteam/aether/OalgoAetherFast";
            markerClass = "com/aetherteam/aether/Aether$1.class";
        } else {
            System.err.println("Unknown target: " + target);
            System.exit(2);
            return;
        }

        String helperEntry = helperOwner + ".class";
        boolean apply = "apply".equals(mode);
        boolean hasHelper;
        int totalUnpatched = 0;
        int totalPatched = 0;
        int modifiedClasses = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if (zf.getEntry(markerClass) == null) {
                System.err.println("ERROR: missing marker class " + markerClass + " in " + jarPath);
                System.exit(2);
            }
            hasHelper = zf.getEntry(helperEntry) != null;

            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
                byte[] bytes = zf.getInputStream(ze).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(bytes).accept(cn, 0);
                int[] counts = transformClass(cn, apply, helperOwner);
                totalUnpatched += counts[0];
                totalPatched += counts[1];
                if (apply && counts[0] > 0) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] outBytes = cw.toByteArray();
                    verifyClass(outBytes);
                    replacements.put(name, outBytes);
                    modifiedClasses++;
                }
            }
        }

        if ("check".equals(mode)) {
            if (totalUnpatched == 0 && hasHelper && totalPatched > 0) {
                System.out.println("ALREADY_PATCHED[" + target + "] patchedSites=" + totalPatched);
                System.exit(0);
            }
            if (totalUnpatched > 0) {
                System.out.println("UNPATCHED[" + target + "] unpatchedSites=" + totalUnpatched);
                System.exit(1);
            }
            System.err.println("Unexpected check state for " + target);
            System.exit(2);
        }

        if (replacements.isEmpty() && hasHelper) {
            System.out.println("ALREADY_PATCHED[" + target + "] patchedSites=" + totalPatched);
            System.exit(0);
        }

        byte[] hb = Files.readAllBytes(rtDir.resolve(helperEntry));
        verifyClass(hb);
        replacements.put(helperEntry, hb);

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        Set<String> written = new HashSet<>();
        long fixedTime = 1767225600000L; // 2026-01-01T00:00:00Z
        try (ZipFile zorig = new ZipFile(jarPath.toFile());
             ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> entries = zorig.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (replacements.containsKey(name)) {
                    byte[] data = replacements.get(name);
                    ZipEntry ne = new ZipEntry(name);
                    ne.setTime(fixedTime);
                    ne.setMethod(ZipEntry.DEFLATED);
                    zout.putNextEntry(ne);
                    zout.write(data);
                    zout.closeEntry();
                    written.add(name);
                } else {
                    byte[] data = zorig.getInputStream(ze).readAllBytes();
                    ZipEntry ne = new ZipEntry(name);
                    ne.setTime(ze.getTime());
                    if (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar")) {
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(data.length);
                        ne.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        ne.setCrc(crc.getValue());
                    } else if (ze.isDirectory()) {
                        ne.setMethod(ZipEntry.STORED);
                        ne.setSize(0);
                        ne.setCompressedSize(0);
                        ne.setCrc(0);
                    } else {
                        ne.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(ne);
                    if (!ze.isDirectory()) zout.write(data);
                    zout.closeEntry();
                }
            }
            for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
                if (!written.contains(e.getKey())) {
                    ZipEntry ne = new ZipEntry(e.getKey());
                    ne.setTime(fixedTime);
                    ne.setMethod(ZipEntry.DEFLATED);
                    zout.putNextEntry(ne);
                    zout.write(e.getValue());
                    zout.closeEntry();
                }
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        System.out.println("PATCHED[" + target + "] classes=" + modifiedClasses + " sites=" + totalUnpatched);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        cands = sorted(
            p for p in (root / artifact).rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def compile_all(td_path: Path, javac: str, cp: str) -> Path:
    rt_src = td_path / "rt_src"
    rt_out = td_path / "rt_out"
    rt_out.mkdir()
    files = {
        "net/minecraft/core/Direction.java": STUB_DIRECTION,
        "net/minecraft/resources/Identifier.java": STUB_IDENTIFIER,
        "mcjty/lib/OalgoMcJtyFast.java": HELPER_TEMPLATE.replace("{pkg}", "mcjty.lib").replace("{cls}", "OalgoMcJtyFast"),
        "com/klikli_dev/occultism/OalgoOccultismFast.java": HELPER_TEMPLATE.replace("{pkg}", "com.klikli_dev.occultism").replace("{cls}", "OalgoOccultismFast"),
        "com/aetherteam/aether/OalgoAetherFast.java": HELPER_TEMPLATE.replace("{pkg}", "com.aetherteam.aether").replace("{cls}", "OalgoAetherFast"),
    }
    paths = []
    for rel, content in files.items():
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        paths.append(str(p))
    r1 = subprocess.run([javac, "--release", "21", "-d", str(rt_out), *paths], capture_output=True, text=True)
    if r1.returncode != 0:
        raise RuntimeError(f"javac runtime helpers failed:\n{r1.stderr}")

    drv = td_path / "PatchWaveD1.java"
    drv.write_text(JAVA_DRIVER, encoding="utf-8")
    r2 = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(drv)], capture_output=True, text=True)
    if r2.returncode != 0:
        raise RuntimeError(f"javac driver failed:\n{r2.stderr}")
    return rt_out


def run_driver(target: str, mode: str, jar_path: Path, td_path: Path, rt_out: Path, java: str, cp: str) -> tuple[int, str]:
    res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchWaveD1", target, mode, str(jar_path), str(rt_out)],
        capture_output=True, text=True,
    )
    return res.returncode, (res.stdout or res.stderr).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(target: str, jar_path: Path, td_path: Path, rt_out: Path, java: str, cp: str) -> int:
    sub = td_path / f"st_{target}"
    sub.mkdir(exist_ok=True)
    w1, w2, bad = sub / "t1.jar", sub / "t2.jar", sub / "neg.jar"
    shutil.copy2(jar_path, w1)
    shutil.copy2(jar_path, w2)
    with zipfile.ZipFile(bad, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_driver(target, "check", bad, td_path, rt_out, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"
    rc_before, _ = run_driver(target, "check", w1, td_path, rt_out, java, cp)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"
    rc_a1, msg_a1 = run_driver(target, "apply", w1, td_path, rt_out, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1} {msg_a1}"
    h1 = sha256_file(w1)
    rc_after, msg_after = run_driver(target, "check", w1, td_path, rt_out, java, cp)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"
    rc_a2, _ = run_driver(target, "apply", w1, td_path, rt_out, java, cp)
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM failed"
    rc_det, _ = run_driver(target, "apply", w2, td_path, rt_out, java, cp)
    assert rc_det == 0 and sha256_file(w2) == h1, "DET failed"
    with zipfile.ZipFile(w1, "r") as zf:
        assert zf.testzip() is None, "testzip failed"
        bad_jij = [
            i.filename for i in zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        assert not bad_jij, f"JIJ not STORED: {bad_jij}"
    print(
        f"SELF_TEST[{target}] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 {msg_a1} sha256={h1}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=["all", "mcjty", "occultism", "aether"], default="all")
    ap.add_argument("--jar", type=Path, default=None)
    args = ap.parse_args()

    keys = list(TARGETS.keys()) if args.target == "all" else [args.target]
    if args.jar is not None and len(keys) != 1:
        print("ERROR: --jar requires single --target", file=sys.stderr)
        return 2

    javac, java, cp = find_jdk_tool("javac"), find_jdk_tool("java"), os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="wave_d1_") as td:
        td_path = Path(td)
        rt_out = compile_all(td_path, javac, cp)
        worst = 0
        for key in keys:
            jar_path = args.jar if args.jar is not None else TARGETS[key]
            if not jar_path.is_file():
                print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
                return 2
            if args.self_test:
                rc = run_self_test(key, jar_path, td_path, rt_out, java, cp)
            else:
                rc, msg = run_driver(key, "apply" if args.apply else "check", jar_path, td_path, rt_out, java, cp)
                if msg:
                    print(msg)
            if rc == 2:
                return 2
            if rc > worst:
                worst = rc
        return worst


if __name__ == "__main__":
    sys.exit(main())
