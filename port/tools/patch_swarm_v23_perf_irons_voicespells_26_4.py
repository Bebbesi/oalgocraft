#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for IronsSpellbooks-Suite VoiceSpells reflection & SpellRarity (#3129 Wave B1).

1. `com/niko/voicespells/spells/SpellCaster`: replaces repeated `Class.forName`, `Class.getMethod`,
   and `Method.invoke` calls (incl. `findEquippedSpellbook` RF:13, `findHeldSpellbook` RF:5,
   `findImbued`, `cast`) with `OalgoReflectCache` (`ConcurrentHashMap`-cached `Class`, `Method`,
   and pre-adapted `MethodHandle` `invokeExact` dispatch).
2. `io/redspace/ironsspellbooks/api/spells/SpellRarity`: caches `private static final SpellRarity[] OALGO$VALUES`
   and replaces repeated `SpellRarity.values()` array-cloning calls (incl. `lambda$rarityTest$0`).

Preserves prior `#539` `ClientPlayerEvents` `ServerConfigs.SPEC.isLoaded()` guard.
OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero StackMapTable changes).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\IronsSpellbooks-Suite-26.4.jar")
SPELL_CASTER_CLASS = "com/niko/voicespells/spells/SpellCaster.class"
SPELL_RARITY_CLASS = "io/redspace/ironsspellbooks/api/spells/SpellRarity.class"
HELPER_CLASS = "com/niko/voicespells/spells/OalgoReflectCache.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

HELPER_RUNTIME_SRC = r"""
package com.niko.voicespells.spells;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.concurrent.ConcurrentHashMap;

public final class OalgoReflectCache {
    private static final ConcurrentHashMap<String, Class<?>> CLASS_CACHE = new ConcurrentHashMap<>(32);
    private static final ConcurrentHashMap<String, Method> METHOD_CACHE = new ConcurrentHashMap<>(64);
    private static final ConcurrentHashMap<Method, MethodHandle> HANDLE_CACHE = new ConcurrentHashMap<>(64);
    private static final MethodType DISPATCH_TYPE = MethodType.methodType(Object.class, Object.class, Object[].class);

    private OalgoReflectCache() {}

    public static Class<?> forName(String name) throws ClassNotFoundException {
        Class<?> c = CLASS_CACHE.get(name);
        if (c != null) return c;
        c = Class.forName(name);
        CLASS_CACHE.putIfAbsent(name, c);
        return c;
    }

    public static Method getMethod(Class<?> cls, String name, Class<?>... params) throws NoSuchMethodException {
        StringBuilder sb = new StringBuilder(64);
        sb.append(cls.getName()).append('#').append(name);
        if (params != null) {
            for (Class<?> p : params) {
                sb.append(';').append(p != null ? p.getName() : "null");
            }
        }
        String key = sb.toString();
        Method m = METHOD_CACHE.get(key);
        if (m != null) return m;
        m = cls.getMethod(name, params);
        METHOD_CACHE.putIfAbsent(key, m);
        return m;
    }

    private static MethodHandle resolveHandle(Method m) throws IllegalAccessException {
        MethodHandle mh = HANDLE_CACHE.get(m);
        if (mh != null) return mh;
        m.setAccessible(true);
        MethodHandle raw = MethodHandles.lookup().unreflect(m);
        boolean isStatic = Modifier.isStatic(m.getModifiers());
        int paramCount = m.getParameterCount();
        MethodHandle adapted;
        if (isStatic) {
            MethodHandle spread = raw.asSpreader(Object[].class, paramCount);
            MethodHandle dropTarget = MethodHandles.dropArguments(spread, 0, Object.class);
            adapted = dropTarget.asType(DISPATCH_TYPE);
        } else {
            MethodHandle spread = raw.asSpreader(Object[].class, paramCount);
            adapted = spread.asType(DISPATCH_TYPE);
        }
        HANDLE_CACHE.putIfAbsent(m, adapted);
        return adapted;
    }

    public static Object invoke(Method m, Object target, Object... args)
            throws IllegalAccessException, InvocationTargetException {
        MethodHandle mh = resolveHandle(m);
        try {
            return mh.invokeExact(target, args != null ? args : new Object[0]);
        } catch (Throwable t) {
            throw new InvocationTargetException(t);
        }
    }
}
"""

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchIronsWaveB1 {
    private static final String CASTER = "com/niko/voicespells/spells/SpellCaster";
    private static final String HELPER = "com/niko/voicespells/spells/OalgoReflectCache";
    private static final String RARITY = "io/redspace/ironsspellbooks/api/spells/SpellRarity";
    private static final String RARITY_ARR = "[Lio/redspace/ironsspellbooks/api/spells/SpellRarity;";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            an.analyze(cn.name, mn);
        }
    }

    private static int patchCaster(String mode, byte[] inBytes, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!CASTER.equals(cn.name)) return 2;

        int helperCalls = 0;
        int rawCalls = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min) {
                    if (HELPER.equals(min.owner)) {
                        helperCalls++;
                    } else if ("java/lang/Class".equals(min.owner) && "forName".equals(min.name)
                            && "(Ljava/lang/String;)Ljava/lang/Class;".equals(min.desc)) {
                        rawCalls++;
                    } else if ("java/lang/Class".equals(min.owner) && "getMethod".equals(min.name)
                            && "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;".equals(min.desc)) {
                        rawCalls++;
                    } else if ("java/lang/reflect/Method".equals(min.owner) && "invoke".equals(min.name)
                            && "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;".equals(min.desc)) {
                        rawCalls++;
                    }
                }
            }
        }

        if ("check".equals(mode)) {
            if (rawCalls == 0 && helperCalls >= 20) {
                System.out.println("CASTER=ALREADY_PATCHED calls=" + helperCalls);
                return 0;
            }
            if (helperCalls == 0 && rawCalls >= 20) {
                System.out.println("CASTER=UNPATCHED rawCalls=" + rawCalls);
                return 1;
            }
            System.err.println("Unexpected CASTER state raw=" + rawCalls + " helper=" + helperCalls);
            return 2;
        }

        if (rawCalls == 0 && helperCalls >= 20) {
            Files.write(outPath, inBytes);
            System.out.println("CASTER=ALREADY_PATCHED calls=" + helperCalls);
            return 0;
        }

        int rewritten = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode min) {
                    if (min.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/lang/Class".equals(min.owner) && "forName".equals(min.name)
                            && "(Ljava/lang/String;)Ljava/lang/Class;".equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, "forName",
                            "(Ljava/lang/String;)Ljava/lang/Class;", false
                        ));
                        rewritten++;
                    } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/Class".equals(min.owner) && "getMethod".equals(min.name)
                            && "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;".equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, "getMethod",
                            "(Ljava/lang/Class;Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false
                        ));
                        rewritten++;
                    } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/lang/reflect/Method".equals(min.owner) && "invoke".equals(min.name)
                            && "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;".equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, "invoke",
                            "(Ljava/lang/reflect/Method;Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false
                        ));
                        rewritten++;
                    }
                }
                n = next;
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("CASTER=PATCHED rewritten=" + rewritten);
        return 0;
    }

    private static int patchRarity(String mode, byte[] inBytes, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!RARITY.equals(cn.name)) return 2;

        boolean hasField = false;
        if (cn.fields != null) {
            for (FieldNode fn : cn.fields) {
                if ("OALGO$VALUES".equals(fn.name)) hasField = true;
            }
        }
        int valuesCalls = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || "values".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                        && RARITY.equals(min.owner) && "values".equals(min.name)
                        && ("()" + RARITY_ARR).equals(min.desc)) {
                    valuesCalls++;
                }
            }
        }

        if ("check".equals(mode)) {
            if (hasField && valuesCalls == 0) {
                System.out.println("RARITY=ALREADY_PATCHED");
                return 0;
            }
            if (!hasField && valuesCalls >= 1) {
                System.out.println("RARITY=UNPATCHED valuesCalls=" + valuesCalls);
                return 1;
            }
            return 2;
        }
        if (hasField && valuesCalls == 0) {
            Files.write(outPath, inBytes);
            System.out.println("RARITY=ALREADY_PATCHED");
            return 0;
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "OALGO$VALUES", RARITY_ARR, null, null
        ));
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) {
                        InsnList init = new InsnList();
                        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RARITY, "values", "()" + RARITY_ARR, false));
                        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, RARITY, "OALGO$VALUES", RARITY_ARR));
                        mn.instructions.insertBefore(n, init);
                        break;
                    }
                }
            } else if (!"values".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                            && RARITY.equals(min.owner) && "values".equals(min.name)
                            && ("()" + RARITY_ARR).equals(min.desc)) {
                        mn.instructions.set(min, new FieldInsnNode(Opcodes.GETSTATIC, RARITY, "OALGO$VALUES", RARITY_ARR));
                    }
                    n = next;
                }
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("RARITY=PATCHED replaced=" + valuesCalls);
        return 0;
    }

    public static void main(String[] args) throws Exception {
        String which = args[0];
        String mode = args[1];
        byte[] inBytes = Files.readAllBytes(Paths.get(args[2]));
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        int rc = "caster".equals(which)
                ? patchCaster(mode, inBytes, outPath)
                : patchRarity(mode, inBytes, outPath);
        System.exit(rc);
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


def compile_tools(td_path: Path, javac: str, cp: str) -> bytes:
    rt_src = td_path / "rt_src/com/niko/voicespells/spells"
    rt_out = td_path / "rt_out"
    rt_src.mkdir(parents=True)
    rt_out.mkdir()
    helper_java = rt_src / "OalgoReflectCache.java"
    helper_java.write_text(HELPER_RUNTIME_SRC, encoding="utf-8")
    r1 = subprocess.run([javac, "--release", "21", "-d", str(rt_out), str(helper_java)], capture_output=True, text=True)
    if r1.returncode != 0:
        raise RuntimeError(f"javac runtime helper failed:\n{r1.stderr}")
    helper_bytes = (rt_out / HELPER_CLASS).read_bytes()

    p_src = td_path / "PatchIronsWaveB1.java"
    p_src.write_text(JAVA_PATCHER, encoding="utf-8")
    r2 = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(p_src)], capture_output=True, text=True)
    if r2.returncode != 0:
        raise RuntimeError(f"javac patcher failed:\n{r2.stderr}")
    return helper_bytes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                    written.add(info.filename)
                else:
                    data = zorig.read(info.filename)
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                        ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                        ni.compress_type = zipfile.ZIP_STORED
                        zout.writestr(ni, data)
                    else:
                        zout.writestr(info, data)
            for name, data in replacements.items():
                if name not in written:
                    ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str, helper_bytes: bytes) -> tuple[int, str]:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if SPELL_CASTER_CLASS not in names or SPELL_RARITY_CLASS not in names:
                return 2, f"ERROR: missing IronsSpellbooks target classes in {jar_path}"
            caster_in = zf.read(SPELL_CASTER_CLASS)
            rarity_in = zf.read(SPELL_RARITY_CLASS)
            has_helper = HELPER_CLASS in names
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    msgs: list[str] = []
    replacements: dict[str, bytes] = {}
    worst = 0
    for which, entry, raw in (("caster", SPELL_CASTER_CLASS, caster_in), ("rarity", SPELL_RARITY_CLASS, rarity_in)):
        in_f = td_path / f"{which}_in.class"
        out_f = td_path / f"{which}_out.class"
        in_f.write_bytes(raw)
        if out_f.exists():
            out_f.unlink()
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchIronsWaveB1", which, mode, str(in_f)]
        if mode == "apply":
            cmd.append(str(out_f))
        res = subprocess.run(cmd, capture_output=True, text=True)
        msgs.append((res.stdout or res.stderr).strip())
        if res.returncode == 2:
            return 2, "\n".join(msgs)
        if res.returncode > worst:
            worst = res.returncode
        if mode == "apply":
            new_b = out_f.read_bytes()
            if new_b != raw:
                replacements[entry] = new_b

    if mode == "check":
        if worst == 0 and not has_helper:
            return 1, "UNPATCHED missing helper class"
        return worst, "\n".join(msgs)

    if replacements or not has_helper:
        replacements[HELPER_CLASS] = helper_bytes
        rewrite_jar(jar_path, replacements)
        msgs.append(f"WROTE {len(replacements)} classes -> {jar_path}")
    return 0, "\n".join(msgs)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str, helper_bytes: bytes) -> int:
    w1, w2, bad = td_path / "t1.jar", td_path / "t2.jar", td_path / "neg.jar"
    shutil.copy2(jar_path, w1)
    shutil.copy2(jar_path, w2)
    with zipfile.ZipFile(bad, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad, "check", td_path, java, cp, helper_bytes)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"
    rc_before, _ = run_mode(w1, "check", td_path, java, cp, helper_bytes)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"
    rc_a1, _ = run_mode(w1, "apply", td_path, java, cp, helper_bytes)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(w1)
    rc_after, msg_after = run_mode(w1, "check", td_path, java, cp, helper_bytes)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"
    rc_a2, _ = run_mode(w1, "apply", td_path, java, cp, helper_bytes)
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM failed"
    rc_det, _ = run_mode(w2, "apply", td_path, java, cp, helper_bytes)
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
        f"SELF_TEST[irons] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 sha256={h1}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2
    javac, java, cp = find_jdk_tool("javac"), find_jdk_tool("java"), os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="irons_b1_") as td:
        td_path = Path(td)
        helper_bytes = compile_tools(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp, helper_bytes)
        rc, msg = run_mode(args.jar, "apply" if args.apply else "check", td_path, java, cp, helper_bytes)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
