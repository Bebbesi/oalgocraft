#!/usr/bin/env python3
"""Java 25 bytecode optimizer for Wave 3 Biomes-R5-Suite JAR (MC 26.4 / NeoForge 26.4).

Applies safe, idempotent, verifier-checked bytecode optimizations using OW2 ASM 9:
  1. Cache provably read-only Enum.values() calls in non-<clinit> methods into
     private static final fields (eliminates per-tick/per-frame array cloning).
  2. Hoist constant-literal Pattern.compile(String[, int]) calls in non-<clinit>
     methods into private static final Pattern fields.
  3. Replace java.lang.Math.random() with ThreadLocalRandom.current().nextDouble()
     (eliminates cross-thread AtomicLong CAS contention in physics/tick/render paths).
  4. Replace strictly local, non-escaping java.lang.StringBuffer with StringBuilder.

CLI contract:
  --check <jar1> [jar2 ...]  Exit 0 if all JARs are already optimized, 1 if pending, 2 on error.
  --apply <jar1> [jar2 ...]  Optimize JARs atomically (idempotent), verify ZIP + ASM integrity.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class J25BiomesOptimizer {
    static final class Stats {
        int classesScanned;
        int classesPatched;
        int enumValuesCached;
        int patternsHoisted;
        int mathRandomReplaced;
        int stringBufferReplaced;
    }

    static final class PatternSpec {
        final String fieldName;
        final String regex;
        final Integer flags; // null for 1-arg compile

        PatternSpec(String fieldName, String regex, Integer flags) {
            this.fieldName = fieldName;
            this.regex = regex;
            this.flags = flags;
        }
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

    static boolean canAddStaticFields(ClassNode cn) {
        int forbidden = Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION | Opcodes.ACC_MODULE;
        return (cn.access & forbidden) == 0 && !isMixinClass(cn);
    }

    static Integer extractIntConst(AbstractInsnNode insn) {
        if (insn == null) return null;
        int op = insn.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (insn instanceof IntInsnNode iin && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return iin.operand;
        if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv;
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() == -1)) n = n.getPrevious();
        return n;
    }

    /**
     * Checks if an INVOKESTATIC Enum.values() result is provably read-only and non-escaping:
     *  - Pattern A: immediately followed by ARRAYLENGTH
     *  - Pattern B: immediately followed by simple index push + AALOAD
     *  - Pattern C: immediately followed by ASTORE v where v is ONLY read via ALOAD v -> (ARRAYLENGTH | <simple idx> AALOAD)
     *               and never overwritten before its last use, never mutated (AASTORE), never passed/returned/stored.
     */
    static boolean isSafeReadOnlyEnumValues(MethodNode mn, MethodInsnNode call) {
        AbstractInsnNode n1 = nextReal(call.getNext());
        if (n1 == null) return false;
        int op1 = n1.getOpcode();
        if (op1 == Opcodes.ARRAYLENGTH) return true;
        // Direct constant or local-int index AALOAD: values()[i]
        if (extractIntConst(n1) != null || (n1 instanceof VarInsnNode && op1 == Opcodes.ILOAD)) {
            AbstractInsnNode n2 = nextReal(n1.getNext());
            if (n2 != null && n2.getOpcode() == Opcodes.AALOAD) return true;
        }
        // Pattern C: stored into local variable v (typical javac for-each loop: var arr = Enum.values(); int len = arr.length; ...)
        if (n1 instanceof VarInsnNode vStore && op1 == Opcodes.ASTORE) {
            int varIdx = vStore.var;
            int stores = 0;
            int reads = 0;
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                if (cur instanceof VarInsnNode v && v.var == varIdx) {
                    if (v.getOpcode() == Opcodes.ASTORE) {
                        stores++;
                        if (stores > 1) return false; // local slot reused for something else
                    } else if (v.getOpcode() == Opcodes.ALOAD) {
                        reads++;
                        AbstractInsnNode u1 = nextReal(v.getNext());
                        if (u1 == null) return false;
                        int uop1 = u1.getOpcode();
                        if (uop1 == Opcodes.ARRAYLENGTH) continue;
                        if (extractIntConst(u1) != null || (u1 instanceof VarInsnNode && uop1 == Opcodes.ILOAD)) {
                            AbstractInsnNode u2 = nextReal(u1.getNext());
                            if (u2 != null && u2.getOpcode() == Opcodes.AALOAD) continue;
                        }
                        return false; // escapes or mutated
                    } else {
                        return false; // slot reused as primitive
                    }
                }
            }
            return stores == 1 && reads > 0;
        }
        return false;
    }

    static boolean isSafeStringBufferMethod(MethodNode mn) {
        if (mn.desc.contains("Ljava/lang/StringBuffer;")) return false;
        boolean hasNewSb = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && "java/lang/StringBuffer".equals(t.desc)) {
                if (t.getOpcode() == Opcodes.NEW) hasNewSb = true;
                else return false; // CHECKCAST/INSTANCEOF/ANEWARRAY on StringBuffer -> skip
            }
            if (n instanceof FieldInsnNode f && f.desc.contains("StringBuffer")) return false;
            if (n instanceof MethodInsnNode m) {
                if ("java/util/regex/Matcher".equals(m.owner)) return false;
                if (!"java/lang/StringBuffer".equals(m.owner) && m.desc.contains("Ljava/lang/StringBuffer;")) {
                    return false; // passed to external method expecting StringBuffer
                }
                if ("java/lang/StringBuffer".equals(m.owner)) {
                    // Reject methods returning StringBuffer if followed by ARETURN or unknown escape
                    if (!"<init>".equals(m.name) && !"append".equals(m.name) && !"toString".equals(m.name)
                            && !"length".equals(m.name) && !"setLength".equals(m.name) && !"delete".equals(m.name)
                            && !"deleteCharAt".equals(m.name) && !"insert".equals(m.name) && !"replace".equals(m.name)
                            && !"reverse".equals(m.name) && !"charAt".equals(m.name) && !"setCharAt".equals(m.name)
                            && !"indexOf".equals(m.name) && !"lastIndexOf".equals(m.name) && !"substring".equals(m.name)) {
                        return false;
                    }
                }
            }
            if (n instanceof InvokeDynamicInsnNode indy && indy.desc.contains("StringBuffer")) return false;
        }
        if (!hasNewSb) return false;
        // Also ensure method does not return Object/CharSequence/Appendable/Serializable with a StringBuffer on stack
        String ret = Type.getReturnType(mn.desc).getDescriptor();
        if ("Ljava/lang/Object;".equals(ret) || "Ljava/lang/CharSequence;".equals(ret)
                || "Ljava/lang/Appendable;".equals(ret) || "Ljava/io/Serializable;".equals(ret)) {
            return false;
        }
        return true;
    }

    static byte[] optimizeClass(byte[] raw, Set<String> jarClasses, Stats stats, boolean applyVerify) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            return null;
        }

        boolean allowFields = canAddStaticFields(cn);
        Set<String> existingFields = new HashSet<>();
        for (FieldNode fn : cn.fields) existingFields.add(fn.name);

        Map<String, String> enumFieldMap = new LinkedHashMap<>(); // enumOwner -> fieldName
        Map<String, PatternSpec> patternFieldMap = new LinkedHashMap<>(); // key -> PatternSpec

        int localEnum = 0;
        int localPat = 0;
        int localRand = 0;
        int localSb = 0;

        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            boolean isClinit = "<clinit>".equals(mn.name);

            // Pass 1, 2, 3
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; ) {
                AbstractInsnNode next = cur.getNext();
                if (cur instanceof MethodInsnNode min) {
                    // Pass 1: Enum.values() — only Minecraft/NeoForge non-client enums or enums present in this JAR
                    if (allowFields && !isClinit
                            && min.getOpcode() == Opcodes.INVOKESTATIC
                            && "values".equals(min.name)
                            && min.desc.equals("()[L" + min.owner + ";")
                            && !min.owner.equals(cn.name)
                            && !min.owner.startsWith("java/")
                            && (jarClasses.contains(min.owner + ".class")
                                || (min.owner.startsWith("net/minecraft/") && !min.owner.startsWith("net/minecraft/client/"))
                                || (min.owner.startsWith("net/neoforged/") && !min.owner.startsWith("net/neoforged/neoforge/client/")))
                            && isSafeReadOnlyEnumValues(mn, min)) {
                        String fname = enumFieldMap.get(min.owner);
                        if (fname == null) {
                            int idx = enumFieldMap.size();
                            do {
                                fname = "$j25$ev$" + idx++;
                            } while (existingFields.contains(fname));
                            existingFields.add(fname);
                            enumFieldMap.put(min.owner, fname);
                        }
                        mn.instructions.set(min, new FieldInsnNode(
                                Opcodes.GETSTATIC, cn.name, fname, "[L" + min.owner + ";"));
                        localEnum++;
                    }
                    // Pass 2: Pattern.compile(const) / Pattern.compile(const, intConst)
                    else if (allowFields && !isClinit
                            && min.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/util/regex/Pattern".equals(min.owner)
                            && "compile".equals(min.name)) {
                        if ("(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(min.desc)) {
                            AbstractInsnNode p1 = prevReal(min.getPrevious());
                            if (p1 instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                boolean valid = false;
                                try {
                                    Pattern.compile(regex);
                                    valid = true;
                                } catch (Exception ignored) {
                                }
                                if (valid) {
                                    String key = "1:" + regex;
                                    PatternSpec spec = patternFieldMap.get(key);
                                    if (spec == null) {
                                        int idx = patternFieldMap.size();
                                        String fname;
                                        do {
                                            fname = "$j25$pat$" + idx++;
                                        } while (existingFields.contains(fname));
                                        existingFields.add(fname);
                                        spec = new PatternSpec(fname, regex, null);
                                        patternFieldMap.put(key, spec);
                                    }
                                    mn.instructions.remove(ldc);
                                    mn.instructions.set(min, new FieldInsnNode(
                                            Opcodes.GETSTATIC, cn.name, spec.fieldName, "Ljava/util/regex/Pattern;"));
                                    localPat++;
                                }
                            }
                        } else if ("(Ljava/lang/String;I)Ljava/util/regex/Pattern;".equals(min.desc)) {
                            AbstractInsnNode p2 = prevReal(min.getPrevious());
                            Integer flags = extractIntConst(p2);
                            if (flags != null) {
                                AbstractInsnNode p1 = prevReal(p2.getPrevious());
                                if (p1 instanceof LdcInsnNode ldc && ldc.cst instanceof String regex) {
                                    boolean valid = false;
                                    try {
                                        Pattern.compile(regex, flags);
                                        valid = true;
                                    } catch (Exception ignored) {
                                    }
                                    if (valid) {
                                        String key = "2:" + flags + ":" + regex;
                                        PatternSpec spec = patternFieldMap.get(key);
                                        if (spec == null) {
                                            int idx = patternFieldMap.size();
                                            String fname;
                                            do {
                                                fname = "$j25$pat$" + idx++;
                                            } while (existingFields.contains(fname));
                                            existingFields.add(fname);
                                            spec = new PatternSpec(fname, regex, flags);
                                            patternFieldMap.put(key, spec);
                                        }
                                        mn.instructions.remove(ldc);
                                        mn.instructions.remove(p2);
                                        mn.instructions.set(min, new FieldInsnNode(
                                                Opcodes.GETSTATIC, cn.name, spec.fieldName, "Ljava/util/regex/Pattern;"));
                                        localPat++;
                                    }
                                }
                            }
                        }
                    }
                    // Pass 3: Math.random() -> ThreadLocalRandom.current().nextDouble()
                    else if (min.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/lang/Math".equals(min.owner)
                            && "random".equals(min.name)
                            && "()D".equals(min.desc)) {
                        InsnList repl = new InsnList();
                        repl.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "java/util/concurrent/ThreadLocalRandom",
                                "current",
                                "()Ljava/util/concurrent/ThreadLocalRandom;",
                                false));
                        repl.add(new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL,
                                "java/util/concurrent/ThreadLocalRandom",
                                "nextDouble",
                                "()D",
                                false));
                        mn.instructions.insertBefore(min, repl);
                        mn.instructions.remove(min);
                        localRand++;
                    }
                }
                cur = next;
            }

            // Pass 4: Local non-escaping StringBuffer -> StringBuilder
            if (isSafeStringBufferMethod(mn)) {
                boolean changedSb = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode t && "java/lang/StringBuffer".equals(t.desc)) {
                        t.desc = "java/lang/StringBuilder";
                        changedSb = true;
                    } else if (n instanceof MethodInsnNode m && "java/lang/StringBuffer".equals(m.owner)) {
                        m.owner = "java/lang/StringBuilder";
                        m.desc = m.desc.replace("Ljava/lang/StringBuffer;", "Ljava/lang/StringBuilder;");
                        changedSb = true;
                    } else if (n instanceof FrameNode fn) {
                        if (fn.local != null) {
                            for (int i = 0; i < fn.local.size(); i++) {
                                if ("java/lang/StringBuffer".equals(fn.local.get(i))) {
                                    fn.local.set(i, "java/lang/StringBuilder");
                                }
                            }
                        }
                        if (fn.stack != null) {
                            for (int i = 0; i < fn.stack.size(); i++) {
                                if ("java/lang/StringBuffer".equals(fn.stack.get(i))) {
                                    fn.stack.set(i, "java/lang/StringBuilder");
                                }
                            }
                        }
                    }
                }
                if (mn.localVariables != null) {
                    for (LocalVariableNode lvn : mn.localVariables) {
                        if ("Ljava/lang/StringBuffer;".equals(lvn.desc)) {
                            lvn.desc = "Ljava/lang/StringBuilder;";
                        }
                    }
                }
                if (changedSb) localSb++;
            }
        }

        if (localEnum == 0 && localPat == 0 && localRand == 0 && localSb == 0) {
            return null;
        }

        // Emit static fields & initialize them in <clinit>
        if (!enumFieldMap.isEmpty() || !patternFieldMap.isEmpty()) {
            for (Map.Entry<String, String> e : enumFieldMap.entrySet()) {
                cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                        e.getValue(), "[L" + e.getKey() + ";", null, null));
            }
            for (PatternSpec spec : patternFieldMap.values()) {
                cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                        spec.fieldName, "Ljava/util/regex/Pattern;", null, null));
            }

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

            List<AbstractInsnNode> returns = new ArrayList<>();
            for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) returns.add(n);
            }
            for (AbstractInsnNode ret : returns) {
                InsnList initCode = new InsnList();
                for (Map.Entry<String, String> e : enumFieldMap.entrySet()) {
                    initCode.add(new MethodInsnNode(
                            Opcodes.INVOKESTATIC, e.getKey(), "values", "()[L" + e.getKey() + ";", false));
                    initCode.add(new FieldInsnNode(
                            Opcodes.PUTSTATIC, cn.name, e.getValue(), "[L" + e.getKey() + ";"));
                }
                for (PatternSpec spec : patternFieldMap.values()) {
                    initCode.add(new LdcInsnNode(spec.regex));
                    if (spec.flags == null) {
                        initCode.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile",
                                "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
                    } else {
                        initCode.add(new LdcInsnNode(spec.flags));
                        initCode.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile",
                                "(Ljava/lang/String;I)Ljava/util/regex/Pattern;", false));
                    }
                    initCode.add(new FieldInsnNode(
                            Opcodes.PUTSTATIC, cn.name, spec.fieldName, "Ljava/util/regex/Pattern;"));
                }
                clinit.instructions.insertBefore(ret, initCode);
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                return "java/lang/Object";
            }
        };
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        if (applyVerify) {
            ClassReader vcr = new ClassReader(outBytes);
            vcr.accept(new CheckClassAdapter(null, true), 0);
            ClassNode vcn = new ClassNode();
            vcr.accept(vcn, 0);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : vcn.methods) {
                analyzer.analyze(vcn.name, mn);
            }
        }

        stats.classesPatched++;
        stats.enumValuesCached += localEnum;
        stats.patternsHoisted += localPat;
        stats.mathRandomReplaced += localRand;
        stats.stringBufferReplaced += localSb;
        return outBytes;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        Path jarPath = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        boolean apply = "apply".equals(mode);

        Stats stats = new Stats();
        List<String> modified = new ArrayList<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Set<String> jarClasses = new HashSet<>();
            Enumeration<? extends ZipEntry> scan = zf.entries();
            while (scan.hasMoreElements()) {
                String n = scan.nextElement().getName();
                if (n.endsWith(".class")) jarClasses.add(n);
            }
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.endsWith("module-info.class") || name.endsWith("package-info.class")) {
                    continue;
                }
                stats.classesScanned++;
                byte[] raw;
                try (InputStream is = zf.getInputStream(ze)) {
                    raw = is.readAllBytes();
                }
                byte[] patched = optimizeClass(raw, jarClasses, stats, apply);
                if (patched != null) {
                    modified.add(name);
                    if (apply && outDir != null) {
                        Path dst = outDir.resolve(name);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, patched);
                    }
                }
            }
        }

        System.out.println("{\"jar\":\"" + jarPath.getFileName().toString().replace("\"", "\\\"")
                + "\",\"classes_scanned\":" + stats.classesScanned
                + ",\"classes_patched\":" + stats.classesPatched
                + ",\"enum_values_cached\":" + stats.enumValuesCached
                + ",\"patterns_hoisted\":" + stats.patternsHoisted
                + ",\"math_random_replaced\":" + stats.mathRandomReplaced
                + ",\"string_buffer_replaced\":" + stats.stringBufferReplaced
                + "}");
    }
}
"""


def _compile_optimizer(tmp_dir: Path, asm_cp: str) -> None:
    javac, _ = find_java_tools()
    src = tmp_dir / "J25BiomesOptimizer.java"
    src.write_text(JAVA_SRC.lstrip(), encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def _run_on_jar(
    mode: str,
    jar_path: Path,
    tmp_dir: Path,
    asm_cp: str,
    java_exe: str,
) -> tuple[dict, dict[str, bytes]]:
    out_dir = tmp_dir / f"out_{jar_path.stem}"
    if out_dir.exists():
        for p in sorted(out_dir.rglob("*"), reverse=True):
            if p.is_file():
                p.unlink()
            else:
                p.rmdir()
    if mode == "apply":
        out_dir.mkdir(parents=True, exist_ok=True)
    cp = f"{tmp_dir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    cmd = [java_exe, "-cp", cp, "J25BiomesOptimizer", mode, str(jar_path)]
    if mode == "apply":
        cmd.append(str(out_dir))
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Optimizer failed on {jar_path.name}:\n{res.stdout}\n{res.stderr}")
    line = res.stdout.strip().splitlines()[-1]
    stats = json.loads(line)
    replacements: dict[str, bytes] = {}
    if mode == "apply" and out_dir.is_dir():
        for p in out_dir.rglob("*.class"):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()
    return stats, replacements


def _process_jar_with_jij(
    mode: str,
    jar_path: Path,
    tmp_dir: Path,
    asm_cp: str,
    java_exe: str,
) -> tuple[dict, dict[str, bytes]]:
    stats, replacements = _run_on_jar(mode, jar_path, tmp_dir, asm_cp, java_exe)
    nested_names: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        nested_names = [n for n in zf.namelist() if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
        for idx, inner_name in enumerate(nested_names):
            inner_tmp = tmp_dir / f"jij_{jar_path.stem}_{idx}_{Path(inner_name).name}"
            inner_tmp.write_bytes(zf.read(inner_name))
            istats, irepls = _run_on_jar(mode, inner_tmp, tmp_dir, asm_cp, java_exe)
            for k in ("classes_scanned", "classes_patched", "enum_values_cached", "patterns_hoisted", "math_random_replaced", "string_buffer_replaced"):
                stats[k] += istats[k]
            if mode == "apply" and irepls:
                rewrite_jar_atomic(inner_tmp, irepls)
                verify_zip_integrity(inner_tmp)
                replacements[inner_name] = inner_tmp.read_bytes()
    return stats, replacements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Java 25 bytecode optimizer for Wave 3 Biomes-R5-Suite JAR."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if any JAR has pending optimizations.")
    group.add_argument("--apply", action="store_true", help="Apply optimizations atomically to JARs.")
    parser.add_argument("--asm-dir", type=str, default=None, help="Optional directory containing OW2 ASM 9 JARs.")
    parser.add_argument("jars", nargs="+", type=Path, help="Target JAR files.")
    args = parser.parse_args(argv)

    for jp in args.jars:
        if not jp.is_file():
            print(f"ERROR: JAR not found: {jp}", file=sys.stderr)
            return 2

    try:
        _, java_exe = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    total_pending = 0
    try:
        with tempfile.TemporaryDirectory(prefix="j25_biomes_") as td:
            tmp_dir = Path(td)
            _compile_optimizer(tmp_dir, asm_cp)
            for jp in args.jars:
                stats, replacements = _process_jar_with_jij(mode, jp, tmp_dir, asm_cp, java_exe)
                print(
                    f"[{mode.upper()}] {stats['jar']}: scanned={stats['classes_scanned']} "
                    f"patched={stats['classes_patched']} enum_values={stats['enum_values_cached']} "
                    f"patterns={stats['patterns_hoisted']} math_random={stats['math_random_replaced']} "
                    f"string_buffer={stats['string_buffer_replaced']}"
                )
                if args.check:
                    total_pending += stats["classes_patched"]
                elif replacements:
                    rewrite_jar_atomic(jp, replacements)
                    verify_zip_integrity(jp)
                    print(f"  -> rewrote {len(replacements)} entry/entries atomically and verified ZIP")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        return 1 if total_pending > 0 else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
