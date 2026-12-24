#!/usr/bin/env python3
"""Cache per-frame Enum.values() arrays in GuiBestiary and replace hot new Random() in IceAndFire-Suite-26.4.jar.

Targets (Wave C1):
  1. GuiBestiary#drawPerPage (17x Enum.values() per render frame!) + GuiBestiary#imageFromTxt:
     - Caches static final arrays for EnumBestiaryPages, EnumTroll, EnumTroll$Weapon, and EnumSeaSerpent
       in GuiBestiary.<clinit> (private static final fields) and replaces all 18 Enum.values() callsites
       with GETSTATIC (zero per-frame array clone allocations).
  2. WorldGenCyclopsCave (6x new Random()) & WorldGenHydraCave (1x new Random()):
     - Replaces `new java/util/Random; dup; invokespecial Random.<init>()V` with
       `invokestatic java/util/concurrent/ThreadLocalRandom.current()Ljava/util/concurrent/ThreadLocalRandom;`
       (ThreadLocalRandom extends Random, zero per-block Random allocation & zero AtomicLong CAS contention).

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS (zero StackMapTable changes).
Deterministic, idempotent, preserves ZIP_STORED on META-INF/jarjar/*.jar entries.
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

TARGET_BESTIARY = "com/github/alexthe666/iceandfire/client/gui/bestiary/GuiBestiary.class"
TARGET_CYCLOPS = "com/github/alexthe666/iceandfire/world/gen/WorldGenCyclopsCave.class"
TARGET_HYDRA = "com/github/alexthe666/iceandfire/world/gen/WorldGenHydraCave.class"

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class IceAndFireWaveC1Patcher {
    private static final String BESTIARY = "com/github/alexthe666/iceandfire/client/gui/bestiary/GuiBestiary";
    private static final String MARKER_BESTIARY = "oalgo$cachedEnumValues";
    private static final String MARKER_RANDOM = "oalgo$threadLocalRandom";

    private static final Map<String, String> ENUM_FIELD_NAMES = new LinkedHashMap<>();
    static {
        ENUM_FIELD_NAMES.put("com/github/alexthe666/iceandfire/enums/EnumBestiaryPages", "oalgo$ENUM_BESTIARY_PAGES");
        ENUM_FIELD_NAMES.put("com/github/alexthe666/iceandfire/enums/EnumTroll", "oalgo$ENUM_TROLL");
        ENUM_FIELD_NAMES.put("com/github/alexthe666/iceandfire/enums/EnumTroll$Weapon", "oalgo$ENUM_TROLL_WEAPON");
        ENUM_FIELD_NAMES.put("com/github/alexthe666/iceandfire/enums/EnumSeaSerpent", "oalgo$ENUM_SEA_SERPENT");
    }

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String marker) {
        if (!hasField(cn, marker)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                marker, "Z", null, 1));
        }
    }

    private static boolean isBestiaryPatched(ClassNode cn) {
        if (!hasField(cn, MARKER_BESTIARY)) return false;
        for (String fieldName : ENUM_FIELD_NAMES.values()) {
            if (!hasField(cn, fieldName)) return false;
        }
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || mn.instructions == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "values".equals(mi.name)
                        && ENUM_FIELD_NAMES.containsKey(mi.owner)) {
                    return false;
                }
            }
        }
        return true;
    }

    private static boolean patchBestiary(ClassNode cn) {
        if (isBestiaryPatched(cn)) return false;
        // 1. Add static final cached enum array fields
        for (Map.Entry<String, String> e : ENUM_FIELD_NAMES.entrySet()) {
            String enumOwner = e.getKey();
            String fieldName = e.getValue();
            String fieldDesc = "[L" + enumOwner + ";";
            if (!hasField(cn, fieldName)) {
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    fieldName, fieldDesc, null, null));
            }
        }

        // 2. Initialize them at the head of <clinit> (creating <clinit> if absent)
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        InsnList initPrefix = new InsnList();
        for (Map.Entry<String, String> e : ENUM_FIELD_NAMES.entrySet()) {
            String enumOwner = e.getKey();
            String fieldName = e.getValue();
            String arrDesc = "[L" + enumOwner + ";";
            initPrefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumOwner, "values", "()" + arrDesc, false));
            initPrefix.add(new FieldInsnNode(Opcodes.PUTSTATIC, BESTIARY, fieldName, arrDesc));
        }
        clinit.instructions.insert(initPrefix);

        // 3. Replace Enum.values() calls in all non-<clinit> methods with GETSTATIC
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || mn.instructions == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; ) {
                AbstractInsnNode next = in.getNext();
                if (in instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "values".equals(mi.name)
                        && ENUM_FIELD_NAMES.containsKey(mi.owner)) {
                    String fieldName = ENUM_FIELD_NAMES.get(mi.owner);
                    String arrDesc = "[L" + mi.owner + ";";
                    mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, BESTIARY, fieldName, arrDesc));
                    replaced++;
                }
                in = next;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No Enum.values() callsites found in GuiBestiary");
        }
        addMarker(cn, MARKER_BESTIARY);
        return true;
    }

    private static int countNewRandom(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.NEW
                        && "java/util/Random".equals(ti.desc)) {
                    AbstractInsnNode n1 = ti.getNext();
                    AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/util/Random".equals(mi.owner)
                            && "<init>".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        count++;
                    }
                }
            }
        }
        return count;
    }

    private static boolean patchNewRandom(ClassNode cn) {
        if (hasField(cn, MARKER_RANDOM) && countNewRandom(cn) == 0) return false;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; ) {
                AbstractInsnNode next = in.getNext();
                if (in instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.NEW
                        && "java/util/Random".equals(ti.desc)) {
                    AbstractInsnNode n1 = ti.getNext();
                    AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/util/Random".equals(mi.owner)
                            && "<init>".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        next = n2.getNext();
                        mn.instructions.set(ti, new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            "java/util/concurrent/ThreadLocalRandom",
                            "current",
                            "()Ljava/util/concurrent/ThreadLocalRandom;",
                            false));
                        mn.instructions.remove(n1);
                        mn.instructions.remove(n2);
                        replaced++;
                    }
                }
                in = next;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No new Random() callsites found in " + cn.name);
        }
        addMarker(cn, MARKER_RANDOM);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1]; // bestiary | random
        Path inPath = Path.of(args[2]);
        Path outPath = args.length > 3 ? Path.of(args[3]) : inPath;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("check".equals(mode)) {
            boolean ok = "bestiary".equals(kind)
                ? isBestiaryPatched(cn)
                : (hasField(cn, MARKER_RANDOM) && countNewRandom(cn) == 0);
            System.exit(ok ? 0 : 1);
            return;
        }

        boolean changed = "bestiary".equals(kind) ? patchBestiary(cn) : patchNewRandom(cn);
        if (!changed) {
            if (!inPath.equals(outPath)) Files.write(outPath, raw);
            System.exit(0);
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }
}
"""


def find_jdk_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        for cand in (Path(java_home) / "bin" / name, Path(java_home) / "bin" / f"{name}.exe"):
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate JDK tool: {name}")


def find_asm_classpath() -> str:
    root = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle")) / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    asm = next((p for p in sorted(root.rglob("asm-9.*.jar"), reverse=True)
                if not any(k in p.name for k in ("sources", "javadoc", "tree", "util", "analysis", "commons"))), None)
    tree = next((p for p in sorted(root.rglob("asm-tree-9.*.jar"), reverse=True)
                 if not any(k in p.name for k in ("sources", "javadoc"))), None)
    if not asm or not tree:
        raise FileNotFoundError("Could not locate OW2 ASM 9.x jars in Gradle cache")
    return f"{asm}{os.pathsep}{tree}"


def check_or_apply(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    targets = [
        ("bestiary", TARGET_BESTIARY),
        ("random", TARGET_CYCLOPS),
        ("random", TARGET_HYDRA),
    ]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [e for _, e in targets if e not in names]
        if missing:
            print(f"ERROR: Not an IceAndFire-Suite JAR; missing: {missing}", file=sys.stderr)
            return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="oalgo_iaf_c1_") as td:
        work = Path(td)
        p_java = work / "IceAndFireWaveC1Patcher.java"
        p_java.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(p_java)], check=True)
        cp = f"{work}{os.pathsep}{asm_cp}"

        extracted: list[tuple[str, str, Path]] = []
        with zipfile.ZipFile(jar_path, "r") as zf:
            for idx, (kind, entry) in enumerate(targets):
                p = work / f"in_{idx}.class"
                p.write_bytes(zf.read(entry))
                extracted.append((kind, entry, p))

        all_ok = True
        for kind, _, p in extracted:
            r = subprocess.run([java, "-cp", cp, "IceAndFireWaveC1Patcher", "check", kind, str(p)], capture_output=True, text=True)
            if r.returncode != 0:
                all_ok = False

        if not apply_mode:
            print("PATCHED" if all_ok else "UNPATCHED")
            return 0 if all_ok else 1

        if all_ok:
            print("ALREADY_PATCHED")
            return 0

        patched: dict[str, bytes] = {}
        for idx, (kind, entry, p) in enumerate(extracted):
            out_p = work / f"out_{idx}.class"
            r = subprocess.run([java, "-cp", cp, "IceAndFireWaveC1Patcher", "apply", kind, str(p), str(out_p)], capture_output=True, text=True)
            if r.returncode != 0:
                sys.stderr.write(r.stdout + r.stderr)
                return 2
            patched[entry] = out_p.read_bytes()

        tmp_jar = jar_path.with_suffix(".jar.tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            for info in zin.infolist():
                data = patched.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                new_info.compress_type = zipfile.ZIP_STORED if (is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
        os.replace(tmp_jar, jar_path)
        print("APPLIED")
        return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    p.add_argument("jar", type=Path)
    ns = p.parse_args(argv)
    return check_or_apply(ns.jar, apply_mode=ns.apply)


if __name__ == "__main__":
    sys.exit(main())
