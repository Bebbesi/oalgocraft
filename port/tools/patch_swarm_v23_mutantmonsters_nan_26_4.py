#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for MutantMonsters NaN velocity guards (MC 26.4).

Targets: `Fuzs-Suite-26.4.jar` (`fuzs/mutantmonsters/`)
Fixes:
- Three death/seismic-wave pull/knockback loops divide by `Math.sqrt(distSq)` without guarding
  zero distance, setting target entity velocity to `NaN` when an entity overlaps the mutant's
  `(x, z)` (or `(x, y, z)`):
  1. `MutantEnderman.tickDeath()`: horizontal pull when `distanceToSqr > 64.0` directly above/below.
  2. `MutantCreeper.tickDeath()`: radial pull when entity shares mutant coordinates.
  3. `MutantZombie.updateMeleeGrounds(ServerLevel)`: horizontal knockback when entity shares `(x, z)`.
- Adds `private static double oalgo$safeSqrt(double d)` returning `Double.POSITIVE_INFINITY` when
  `!(d > 1.0E-8)` (so `delta / +Infinity == 0.0` cleanly with zero `NaN` and zero stack-frame churn
  in the target methods), otherwise `Math.sqrt(d)`.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Fuzs-Suite-26.4.jar")
DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm")

CLASS_KEYS = {
    "enderman": "fuzs/mutantmonsters/common/world/entity/mutant/MutantEnderman.class",
    "creeper": "fuzs/mutantmonsters/common/world/entity/mutant/MutantCreeper.class",
    "zombie": "fuzs/mutantmonsters/common/world/entity/mutant/MutantZombie.class",
}

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMutantMonstersNan {
    static final String HELPER = "oalgo$safeSqrt";
    static final String HELPER_DESC = "(D)D";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static void addHelper(ClassNode cn) {
        if (findMethod(cn, HELPER, HELPER_DESC) != null) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER, HELPER_DESC, null, null);
        LabelNode lSqrt = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
        mn.instructions.add(new LdcInsnNode(1.0E-8d));
        mn.instructions.add(new InsnNode(Opcodes.DCMPL));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGT, lSqrt));
        mn.instructions.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        mn.instructions.add(new InsnNode(Opcodes.DRETURN));
        mn.instructions.add(lSqrt);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.DOUBLE}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        mn.instructions.add(new InsnNode(Opcodes.DRETURN));
        cn.methods.add(mn);
    }

    static boolean patchSqrt(ClassNode cn, String mName, String mDesc) {
        MethodNode mn = findMethod(cn, mName, mDesc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "." + mName + mDesc);
        int replaced = 0;
        int already = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC) {
                if ("java/lang/Math".equals(m.owner) && "sqrt".equals(m.name) && "(D)D".equals(m.desc)) {
                    m.owner = cn.name;
                    m.name = HELPER;
                    replaced++;
                } else if (cn.name.equals(m.owner) && HELPER.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                    already++;
                }
            }
        }
        if (replaced == 0 && already > 0 && findMethod(cn, HELPER, HELPER_DESC) != null) return false;
        if (replaced == 0) throw new IllegalStateException("No Math.sqrt found in " + cn.name + "." + mName + mDesc);
        addHelper(cn);
        return true;
    }

    static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() > 0) analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String key = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = switch (key) {
            case "enderman" -> patchSqrt(cn, "tickDeath", "()V");
            case "creeper" -> patchSqrt(cn, "tickDeath", "()V");
            case "zombie" -> patchSqrt(cn, "updateMeleeGrounds", "(Lnet/minecraft/server/level/ServerLevel;)V");
            default -> throw new IllegalArgumentException("Unknown key: " + key);
        };
        if ("check".equals(mode)) {
            verify(raw);
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            verify(raw);
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""


def find_asm_cp(asm_dir: Path) -> str:
    jars = []
    for name in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        matches = sorted(asm_dir.glob(f"{name}/*/*.jar"))
        if not matches:
            raise FileNotFoundError(f"Missing OW2 ASM jar {name} under {asm_dir}")
        jars.append(str(matches[-1]))
    return os.pathsep.join(jars)


def compile_helper(tmp: Path, cp: str) -> Path:
    src = tmp / "PatchMutantMonstersNan.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", cp, str(src)], check=True)
    return tmp


def run_helper(cls_dir: Path, cp: str, mode: str, key: str, in_path: Path, out_path: Path | None = None) -> str:
    cmd = ["java", "-Xverify:all", "-cp", f"{cp}{os.pathsep}{cls_dir}", "PatchMutantMonstersNan", mode, key, str(in_path)]
    if out_path is not None:
        cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def process_jar(jar_path: Path, apply: bool, asm_dir: Path) -> str:
    cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cls_dir = compile_helper(tmp, cp)
        replacements: dict[str, bytes] = {}
        statuses: dict[str, str] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in CLASS_KEYS.items():
                in_file = tmp / f"{key}.in.class"
                out_file = tmp / f"{key}.out.class"
                in_file.write_bytes(zf.read(entry))
                if not apply:
                    statuses[key] = run_helper(cls_dir, cp, "check", key, in_file)
                else:
                    st = run_helper(cls_dir, cp, "apply", key, in_file, out_file)
                    statuses[key] = st
                    if st == "PATCHED":
                        replacements[entry] = out_file.read_bytes()
        if not apply:
            all_patched = all(s == "PATCHED" for s in statuses.values())
            print(f"CHECK {jar_path.name}: {'PATCHED' if all_patched else 'UNPATCHED'} {statuses}")
            return "PATCHED" if all_patched else "UNPATCHED"
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name}: {len(replacements)} classes updated {statuses}")
            return "PATCHED"
        verify_zip_integrity(jar_path)
        print(f"ALREADY_PATCHED {jar_path.name}: {statuses}")
        return "ALREADY_PATCHED"


def self_test(jar_path: Path, asm_dir: Path) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        j1b = tmp / "run1b.jar"
        jneg = tmp / "neg.jar"
        shutil.copy2(jar_path, j1)
        r1 = process_jar(j1, True, asm_dir)
        chk1 = process_jar(j1, False, asm_dir)
        h1 = sha256_file(j1)
        shutil.copy2(j1, j2)
        r2 = process_jar(j2, True, asm_dir)
        h2 = sha256_file(j2)
        idem = (r2 == "ALREADY_PATCHED" and h1 == h2 and chk1 == "PATCHED")

        shutil.copy2(jar_path, j1b)
        process_jar(j1b, True, asm_dir)
        det = (sha256_file(j1b) == h1)

        neg = False
        shutil.copy2(j1, jneg)
        rewrite_jar_atomic(jneg, {CLASS_KEYS["enderman"]: b"\xca\xfe\xba\xbe\x00\x00\x00\x45bad"})
        try:
            process_jar(jneg, False, asm_dir)
        except subprocess.CalledProcessError:
            neg = True

        javap_err = 0
        for entry in CLASS_KEYS.values():
            cls_name = entry[:-6].replace("/", ".")
            p = subprocess.run(["javap", "-cp", str(j1), "-p", "-c", "-v", cls_name], capture_output=True, text=True)
            if p.returncode != 0 or "Error:" in p.stderr or "Error:" in p.stdout:
                javap_err += 1
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg} javap_err={javap_err} sha256={h1}")
        return 0 if (idem and det and neg and javap_err == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar, args.asm_dir)
    st = process_jar(args.jar, args.apply, args.asm_dir)
    return 0 if (args.apply or st == "PATCHED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
