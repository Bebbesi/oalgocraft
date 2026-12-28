#!/usr/bin/env python3
"""Java 25 bytecode optimizer + MC 26.4 safety patcher for MobOverhaul-R5-Suite-26.4.jar.

CLI contract:
  --check <jar1> [jar2 ...]   Exit 0 if all JARs up-to-date, 1 if any pending, 2 on error.
  --apply <jar1> [jar2 ...]   Apply optimizations atomically across all JARs (idempotent).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

JAVA_TOOL = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;
import java.util.zip.*;

public class J25MobOverhaulOptimizer {
    static final Set<String> KNOWN_EXTERNAL_ENUMS = Set.of(
        "net/minecraft/core/Direction",
        "net/minecraft/core/Direction$Axis",
        "net/minecraft/core/Direction$Plane",
        "net/minecraft/world/InteractionHand",
        "net/minecraft/world/entity/EquipmentSlot",
        "net/minecraft/world/item/DyeColor",
        "net/minecraft/world/level/block/Rotation",
        "net/minecraft/world/level/block/Mirror",
        "net/minecraft/world/level/block/state/properties/AttachFace",
        "net/minecraft/world/level/block/state/properties/RailShape",
        "net/minecraft/world/level/block/state/properties/Half",
        "net/minecraft/world/level/block/state/properties/SlabType",
        "net/minecraft/world/level/block/state/properties/BellAttachType",
        "net/minecraft/world/level/block/state/properties/ChestType",
        "net/minecraft/world/level/block/state/properties/DoubleBlockHalf",
        "net/minecraft/world/level/block/state/properties/StairsShape",
        "net/minecraft/world/level/LightLayer",
        "net/minecraft/world/Difficulty",
        "net/minecraft/world/level/GameType",
        "net/minecraft/world/entity/MobCategory",
        "net/minecraft/ChatFormatting",
        "net/minecraft/world/InteractionResult"
    );

    static final Set<String> SAFE_SB_RETURNS = Set.of("V", "Ljava/lang/String;", "Z", "B", "C", "S", "I", "J", "F", "D");

    static class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }
        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) return type1;
            if ("java/lang/Object".equals(type1) || "java/lang/Object".equals(type2)) return "java/lang/Object";
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    static class Stats {
        int classesScanned;
        int classesPatched;
        int enumValuesCached;
        int patternHoisted;
        int mathRandomReplaced;
        int stringBufferReplaced;
        int verifyErrors;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        Path jarPath = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        if (outDir != null) Files.createDirectories(outDir);

        Stats st = new Stats();

        // Pass 1: discover all non-client enum classes in the JAR
        Set<String> enumClasses = new HashSet<>(KNOWN_EXTERNAL_ENUMS);
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
                try (InputStream is = zf.getInputStream(ze)) {
                    ClassReader cr = new ClassReader(is.readAllBytes());
                    if ((cr.getAccess() & Opcodes.ACC_ENUM) != 0) {
                        String cname = cr.getClassName();
                        if (!cname.startsWith("net/minecraft/client/") && !cname.startsWith("net/neoforged/neoforge/client/")) {
                            enumClasses.add(cname);
                        }
                    }
                } catch (Throwable ignored) {}
            }
        }

        // Pass 2: scan & transform every class
        List<String> patchedEntries = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
                if (name.endsWith("module-info.class") || name.endsWith("package-info.class")) continue;

                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                st.classesScanned++;

                ClassReader cr;
                ClassNode cn = new ClassNode();
                try {
                    cr = new ClassReader(orig);
                    cr.accept(cn, 0);
                } catch (Throwable ignored) {
                    continue;
                }

                if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION | Opcodes.ACC_MODULE)) != 0) {
                    continue;
                }
                if (isMixinClass(cn)) {
                    continue;
                }
                int major = cn.version & 0xFFFF;
                if (major > 69) continue;

                int cEnum = optimizeEnumValues(cn, enumClasses);
                int cPat = optimizePatternCompile(cn);
                int cRand = optimizeMathRandom(cn);
                int cSb = optimizeStringBuffer(cn);

                if (cEnum + cPat + cRand + cSb == 0) continue;

                if ("apply".equals(mode)) {
                    ClassWriter cw = new SafeClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] outBytes = cw.toByteArray();

                    int outMajor = ((outBytes[6] & 0xFF) << 8) | (outBytes[7] & 0xFF);
                    if (outMajor > 69) {
                        throw new IllegalStateException("Major > 69 (" + outMajor + ") in " + name);
                    }

                    ClassReader crChk = new ClassReader(outBytes);
                    ClassNode chkNode = new ClassNode();
                    crChk.accept(new CheckClassAdapter(chkNode, true), 0);

                    Path outFile = outDir.resolve(name);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, outBytes);
                }

                st.classesPatched++;
                st.enumValuesCached += cEnum;
                st.patternHoisted += cPat;
                st.mathRandomReplaced += cRand;
                st.stringBufferReplaced += cSb;
                patchedEntries.add(name);
            }
        }

        if (outDir != null) {
            Files.write(outDir.resolve("_patched_entries.txt"), patchedEntries, StandardCharsets.UTF_8);
        }

        System.out.printf(
            "{\"classes_scanned\":%d,\"classes_patched\":%d,\"enum_values_cached\":%d,\"pattern_hoisted\":%d,\"math_random_replaced\":%d,\"string_buffer_replaced\":%d,\"verify_errors\":%d}%n",
            st.classesScanned, st.classesPatched, st.enumValuesCached, st.patternHoisted,
            st.mathRandomReplaced, st.stringBufferReplaced, st.verifyErrors
        );
    }

    static boolean isMixinClass(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        return false;
    }

    static MethodNode getOrCreateClinit(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) return mn;
        }
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);
        return clinit;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    static int optimizeEnumValues(ClassNode cn, Set<String> enumClasses) {
        int count = 0;
        Map<String, String> cacheFields = new LinkedHashMap<>();
        InsnList clinitPrefix = new InsnList();

        boolean hasSelfValuesField = (cn.access & Opcodes.ACC_ENUM) != 0
            && hasField(cn, "$VALUES", "[L" + cn.name + ";");

        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || mn.instructions == null || mn.instructions.size() == 0) continue;
            boolean hasAastore = false;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == Opcodes.AASTORE) { hasAastore = true; break; }
            }
            if (hasAastore) continue;

            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (!(insn instanceof MethodInsnNode mi)) continue;
                if (mi.getOpcode() != Opcodes.INVOKESTATIC || !"values".equals(mi.name)) continue;
                String expectedDesc = "()[L" + mi.owner + ";";
                if (!expectedDesc.equals(mi.desc)) continue;
                if (!enumClasses.contains(mi.owner)) continue;

                AbstractInsnNode nxt = nextRealInsn(mi);
                if (nxt != null) {
                    int op = nxt.getOpcode();
                    if (op == Opcodes.ARETURN || op == Opcodes.PUTFIELD || op == Opcodes.PUTSTATIC) continue;
                }

                if (mi.owner.equals(cn.name)) {
                    if (!hasSelfValuesField) continue;
                    if ("values".equals(mn.name) && expectedDesc.equals(mn.desc)) continue;
                    FieldInsnNode get = new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$VALUES", "[L" + cn.name + ";");
                    mn.instructions.set(mi, get);
                    insn = get;
                    count++;
                    continue;
                }

                String fieldDesc = "[L" + mi.owner + ";";
                String fieldName = cacheFields.get(mi.owner);
                if (fieldName == null) {
                    fieldName = nextUniqueFieldName(cn, "$oalgo_ev$");
                    cacheFields.put(mi.owner, fieldName);
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                        fieldName, fieldDesc, null, null
                    ));
                    clinitPrefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mi.owner, "values", expectedDesc, false));
                    clinitPrefix.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, fieldDesc));
                }
                FieldInsnNode get = new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, fieldDesc);
                mn.instructions.set(mi, get);
                insn = get;
                count++;
            }
        }

        if (clinitPrefix.size() > 0) {
            MethodNode clinit = getOrCreateClinit(cn);
            clinit.instructions.insert(clinitPrefix);
        }
        return count;
    }

    static int optimizePatternCompile(ClassNode cn) {
        int count = 0;
        Map<String, String> cacheFields = new LinkedHashMap<>();
        InsnList clinitPrefix = new InsnList();

        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || mn.instructions == null || mn.instructions.size() == 0) continue;

            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (!(insn instanceof MethodInsnNode mi)) continue;
                if (mi.getOpcode() != Opcodes.INVOKESTATIC) continue;
                if (!"java/util/regex/Pattern".equals(mi.owner) || !"compile".equals(mi.name)) continue;

                if ("(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                    AbstractInsnNode prev = prevRealInsn(mi);
                    if (!(prev instanceof LdcInsnNode ldc) || !(ldc.cst instanceof String regex)) continue;
                    try { Pattern.compile(regex); } catch (Throwable t) { continue; }

                    String key = "1:" + regex;
                    String fieldName = cacheFields.get(key);
                    if (fieldName == null) {
                        fieldName = nextUniqueFieldName(cn, "$oalgo_pat$");
                        cacheFields.put(key, fieldName);
                        cn.fields.add(new FieldNode(
                            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                            fieldName, "Ljava/util/regex/Pattern;", null, null
                        ));
                        clinitPrefix.add(new LdcInsnNode(regex));
                        clinitPrefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
                        clinitPrefix.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
                    }
                    FieldInsnNode get = new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;");
                    mn.instructions.remove(prev);
                    mn.instructions.set(mi, get);
                    insn = get;
                    count++;
                } else if ("(Ljava/lang/String;I)Ljava/util/regex/Pattern;".equals(mi.desc)) {
                    AbstractInsnNode prevFlags = prevRealInsn(mi);
                    Integer flags = extractIntConst(prevFlags);
                    if (flags == null) continue;
                    AbstractInsnNode prevRegex = prevRealInsn(prevFlags);
                    if (!(prevRegex instanceof LdcInsnNode ldc) || !(ldc.cst instanceof String regex)) continue;
                    try { Pattern.compile(regex, flags); } catch (Throwable t) { continue; }

                    String key = "2:" + flags + ":" + regex;
                    String fieldName = cacheFields.get(key);
                    if (fieldName == null) {
                        fieldName = nextUniqueFieldName(cn, "$oalgo_pat$");
                        cacheFields.put(key, fieldName);
                        cn.fields.add(new FieldNode(
                            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                            fieldName, "Ljava/util/regex/Pattern;", null, null
                        ));
                        clinitPrefix.add(new LdcInsnNode(regex));
                        clinitPrefix.add(pushInt(flags));
                        clinitPrefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;I)Ljava/util/regex/Pattern;", false));
                        clinitPrefix.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
                    }
                    FieldInsnNode get = new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;");
                    mn.instructions.remove(prevRegex);
                    mn.instructions.remove(prevFlags);
                    mn.instructions.set(mi, get);
                    insn = get;
                    count++;
                }
            }
        }

        if (clinitPrefix.size() > 0) {
            MethodNode clinit = getOrCreateClinit(cn);
            clinit.instructions.insert(clinitPrefix);
        }
        return count;
    }

    static int optimizeMathRandom(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/lang/Math".equals(mi.owner)
                    && "random".equals(mi.name)
                    && "()D".equals(mi.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom", "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                    MethodInsnNode nextD = new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom", "nextDouble", "()D", false);
                    rep.add(nextD);
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(mi);
                    insn = nextD;
                    count++;
                }
            }
        }
        return count;
    }

    static int optimizeStringBuffer(ClassNode cn) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            if (mn.desc.contains("StringBuffer")) continue;
            String retDesc = mn.desc.substring(mn.desc.lastIndexOf(')') + 1);
            if (!SAFE_SB_RETURNS.contains(retDesc)) continue;

            boolean hasNewSb = false;
            boolean unsafe = false;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof TypeInsnNode ti) {
                    if ("java/lang/StringBuffer".equals(ti.desc)) {
                        if (ti.getOpcode() == Opcodes.NEW) hasNewSb = true;
                        else { unsafe = true; break; }
                    }
                } else if (insn instanceof FieldInsnNode fi) {
                    if (fi.desc.contains("StringBuffer") || "java/lang/StringBuffer".equals(fi.owner)) {
                        unsafe = true; break;
                    }
                } else if (insn instanceof MethodInsnNode mi) {
                    if ("java/lang/StringBuffer".equals(mi.owner)) {
                        // ok
                    } else if (mi.desc.contains("StringBuffer")) {
                        unsafe = true; break;
                    }
                } else if (insn instanceof InvokeDynamicInsnNode indy) {
                    if (indy.desc.contains("StringBuffer")) { unsafe = true; break; }
                }
            }
            if (!hasNewSb || unsafe) continue;

            int localRewrites = 0;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/lang/StringBuffer".equals(ti.desc)) {
                    ti.desc = "java/lang/StringBuilder";
                    localRewrites++;
                } else if (insn instanceof MethodInsnNode mi && "java/lang/StringBuffer".equals(mi.owner)) {
                    mi.owner = "java/lang/StringBuilder";
                    mi.desc = mi.desc.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
                } else if (insn instanceof FrameNode fn) {
                    replaceSbInFrameList(fn.local);
                    replaceSbInFrameList(fn.stack);
                }
            }
            if (mn.localVariables != null) {
                for (LocalVariableNode lvn : mn.localVariables) {
                    if ("Ljava/lang/StringBuffer;".equals(lvn.desc)) {
                        lvn.desc = "Ljava/lang/StringBuilder;";
                    }
                }
            }
            count += localRewrites;
        }
        return count;
    }

    static void replaceSbInFrameList(List<Object> list) {
        if (list == null) return;
        for (int i = 0; i < list.size(); i++) {
            if ("java/lang/StringBuffer".equals(list.get(i))) {
                list.set(i, "java/lang/StringBuilder");
            }
        }
    }

    static AbstractInsnNode prevRealInsn(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LINE || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextRealInsn(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getNext();
        }
        return n;
    }

    static Integer extractIntConst(AbstractInsnNode insn) {
        if (insn == null) return null;
        int op = insn.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (insn instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return ii.operand;
        if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Integer i) return i;
        return null;
    }

    static AbstractInsnNode pushInt(int v) {
        if (v >= -1 && v <= 5) return new InsnNode(Opcodes.ICONST_0 + v);
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) return new IntInsnNode(Opcodes.BIPUSH, v);
        if (v >= Short.MIN_VALUE && v <= Short.MAX_VALUE) return new IntInsnNode(Opcodes.SIPUSH, v);
        return new LdcInsnNode(v);
    }

    static String nextUniqueFieldName(ClassNode cn, String prefix) {
        int i = 0;
        while (true) {
            String cand = prefix + i;
            boolean exists = false;
            for (FieldNode fn : cn.fields) {
                if (fn.name.equals(cand)) { exists = true; break; }
            }
            if (!exists) return cand;
            i++;
        }
    }
}
'''


def run_batch(mode: str, jar_paths: list[Path], asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="j25_w3_moboverhaul_") as td:
        tdir = Path(td)
        src = tdir / "J25MobOverhaulOptimizer.java"
        src.write_text(JAVA_TOOL, encoding="utf-8")

        comp = subprocess.run(
            [javac, "--release", "25", "-cp", asm_cp, "-d", str(tdir), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stderr}")

        any_pending = False
        for idx, jar_path in enumerate(jar_paths):
            out_dir = tdir / f"out_{idx}"
            cmd = [java, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "J25MobOverhaulOptimizer", mode, str(jar_path)]
            if mode == "apply":
                cmd.append(str(out_dir))

            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(f"Optimizer failed on {jar_path.name}:\n{proc.stderr}\n{proc.stdout}")

            stats_line = [ln for ln in proc.stdout.strip().splitlines() if ln.startswith("{")][-1]
            stats = json.loads(stats_line)
            print(
                f"[{mode.upper()}] {jar_path.name}: scanned={stats['classes_scanned']} "
                f"patched={stats['classes_patched']} "
                f"(enum_values={stats['enum_values_cached']}, "
                f"pattern={stats['pattern_hoisted']}, "
                f"math_random={stats['math_random_replaced']}, "
                f"string_buffer={stats['string_buffer_replaced']})"
            )

            if mode == "check":
                if stats["classes_patched"] > 0:
                    any_pending = True
            else:
                replacements: dict[str, bytes] = {}
                list_file = out_dir / "_patched_entries.txt"
                if list_file.is_file():
                    for entry in list_file.read_text(encoding="utf-8").splitlines():
                        entry = entry.strip()
                        if entry:
                            replacements[entry] = (out_dir / entry).read_bytes()
                if replacements:
                    rewrite_jar_atomic(jar_path, replacements)
                    verify_zip_integrity(jar_path)
                    print(f"[APPLIED] Rewrote {len(replacements)} class entries in {jar_path.name}")
                else:
                    print(f"[NOOP] {jar_path.name} is already up-to-date (0 entries changed)")

        if mode == "check":
            return 1 if any_pending else 0
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Java 25 bytecode optimizer for MobOverhaul-R5-Suite-26.4.jar"
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending")
    g.add_argument("--apply", action="store_true", help="Apply optimizations atomically")
    ap.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9 library directory")
    ap.add_argument("jars", nargs="+", type=Path, help="Paths to suite JAR(s)")
    args = ap.parse_args()

    for jp in args.jars:
        if not jp.is_file():
            print(f"ERROR: JAR not found: {jp}", file=sys.stderr)
            return 2

    try:
        return run_batch("check" if args.check else "apply", args.jars, args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
