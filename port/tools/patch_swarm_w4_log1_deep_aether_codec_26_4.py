#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Aether-Suite-26.4.jar.

Fixes:
  1. io/github/razordevs/deep_aether/networking/attachment/DAPlayerAttachment.lambda$static$0 (CODEC):
     - Add private static helpers oalgo$orElseFalse(MapCodec) and oalgo$orElseZero(MapCodec)
       calling MapCodec.orElse(Boolean.FALSE) / MapCodec.orElse(Integer.valueOf(0)), and invoke
       the matching 1-instruction INVOKESTATIC helper after each of the 6 PrimitiveCodec.fieldOf(...)
       calls:
       - is_slider_slam_activated -> oalgo$orElseFalse
       - has_skyjade_set -> oalgo$orElseFalse
       - is_skyjade_ability_activated -> oalgo$orElseFalse
       - get_blade_of_luck_damage -> oalgo$orElseZero
       - get_wind_shield_cooldown -> oalgo$orElseZero
       - is_floaty_scarf_wrapped_around_neck -> oalgo$orElseFalse
     - Fixes AttachmentHolder deserialization ERROR ("Failed to deserialize data attachment
       deep_aether:player. Skipping. ... No key is_floaty_scarf_wrapped_around_neck") on
       player saves created before patch_swarm_v25_21_aether_26_4.py renamed the duplicate
       6th key from "get_wind_shield_cooldown" to "is_floaty_scarf_wrapped_around_neck".
     - Preserves all 5 existing field values on decode and keeps writing all 6 keys on encode
       via DFU MapCodec.orElse (MapCodec$7.coApply is a no-op).
     - Using a single INVOKESTATIC helper keeps has_skyjade_set's getter InvokeDynamic at node
       offset 5 (< 6) so patch_swarm_v25_21_aether_26_4.py --check stays rc=0 unmodified.
  2. com/aetherteam/aether/world/processor/BorderBoxPosTest.lambda$static$0 (CODEC):
     - Rename duplicate 2nd "width" key (bound to field `length` / lambda$static$12) to "length".

Uses ClassReader.EXPAND_FRAMES + ClassWriter(ClassWriter.COMPUTE_MAXS) and BasicVerifier.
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

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Aether-Suite-26.4.jar")

TARGET_CLASSES = [
    "io/github/razordevs/deep_aether/networking/attachment/DAPlayerAttachment.class",
    "com/aetherteam/aether/world/processor/BorderBoxPosTest.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchW4Log1Aether {
    private static final String PRIMITIVE_CODEC = "com/mojang/serialization/codecs/PrimitiveCodec";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    private static final String FIELD_OF_DESC = "(Ljava/lang/String;)Lcom/mojang/serialization/MapCodec;";
    private static final String OR_ELSE_DESC = "(Ljava/lang/Object;)Lcom/mojang/serialization/MapCodec;";
    private static final String HELPER_DESC = "(Lcom/mojang/serialization/MapCodec;)Lcom/mojang/serialization/MapCodec;";
    private static final String HELPER_FALSE = "oalgo$orElseFalse";
    private static final String HELPER_ZERO = "oalgo$orElseZero";

    private static final Map<String, String> DA_PLAYER_DEFAULTS = Map.of(
        "is_slider_slam_activated", "BOOL",
        "has_skyjade_set", "BOOL",
        "is_skyjade_ability_activated", "BOOL",
        "get_blade_of_luck_damage", "INT",
        "get_wind_shield_cooldown", "INT",
        "is_floaty_scarf_wrapped_around_neck", "BOOL"
    );

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    private static boolean hasHelperMethod(ClassNode cn, String name) {
        return findMethod(cn, name, HELPER_DESC) != null;
    }

    private static void addHelperMethod(ClassNode cn, String name, boolean isBool) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            name, HELPER_DESC, null, null);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (isBool) {
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        } else {
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        }
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MAP_CODEC, "orElse", OR_ELSE_DESC, false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
    }

    private static boolean hasOrElseHelperCall(AbstractInsnNode afterFieldOf, String owner, String helperName) {
        AbstractInsnNode a1 = nextReal(afterFieldOf);
        return a1 instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKESTATIC
            && owner.equals(mi.owner)
            && helperName.equals(mi.name)
            && HELPER_DESC.equals(mi.desc)
            && !mi.itf;
    }

    private static int patchDAPlayerAttachment(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$static$0", null);
        if (mn == null) throw new IllegalStateException("Missing DAPlayerAttachment.lambda$static$0");
        Set<String> seen = new HashSet<>();
        int changes = 0;
        if (!hasHelperMethod(cn, HELPER_FALSE)) {
            changes++;
            if (apply) addHelperMethod(cn, HELPER_FALSE, true);
        }
        if (!hasHelperMethod(cn, HELPER_ZERO)) {
            changes++;
            if (apply) addHelperMethod(cn, HELPER_ZERO, false);
        }
        List<AbstractInsnNode> snapshot = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            snapshot.add(n);
        }
        for (AbstractInsnNode n : snapshot) {
            if (!(n instanceof LdcInsnNode ldc) || !(ldc.cst instanceof String key)) continue;
            String kind = DA_PLAYER_DEFAULTS.get(key);
            if (kind == null) continue;
            AbstractInsnNode nx = nextReal(n);
            if (!(nx instanceof MethodInsnNode mi)
                    || mi.getOpcode() != Opcodes.INVOKEINTERFACE
                    || !PRIMITIVE_CODEC.equals(mi.owner)
                    || !"fieldOf".equals(mi.name)
                    || !FIELD_OF_DESC.equals(mi.desc)) {
                throw new IllegalStateException("Unexpected instruction after key '" + key + "': " + nx);
            }
            if (!seen.add(key)) {
                throw new IllegalStateException("Duplicate DAPlayerAttachment codec key: " + key);
            }
            String helperName = "BOOL".equals(kind) ? HELPER_FALSE : HELPER_ZERO;
            if (hasOrElseHelperCall(nx, cn.name, helperName)) continue;
            changes++;
            if (apply) {
                mn.instructions.insert(nx, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, helperName, HELPER_DESC, false));
            }
        }
        if (seen.size() != DA_PLAYER_DEFAULTS.size()) {
            throw new IllegalStateException("Expected " + DA_PLAYER_DEFAULTS.size() + " DAPlayerAttachment codec keys, found " + seen);
        }
        return changes;
    }

    private static int patchBorderBoxPosTest(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$static$0", null);
        if (mn == null) throw new IllegalStateException("Missing BorderBoxPosTest.lambda$static$0");
        List<LdcInsnNode> widths = new ArrayList<>();
        int lengths = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if ("width".equals(s)) widths.add(ldc);
                else if ("length".equals(s)) lengths++;
            }
        }
        if (widths.size() == 1 && lengths == 1) return 0;
        if (widths.size() == 2 && lengths == 0) {
            if (apply) widths.get(1).cst = "length";
            return 1;
        }
        throw new IllegalStateException("Unexpected BorderBoxPosTest keys: width=" + widths.size() + " length=" + lengths);
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode verify = new ClassNode();
        new ClassReader(out).accept(verify, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verify.methods) {
            if (mn.instructions.size() > 0) {
                analyzer.analyze(verify.name, mn);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = "apply".equals(args[0]);
        Path dir = Path.of(args[1]);
        String[] entries = args[2].split(";");
        int need = 0;
        for (String entry : entries) {
            Path p = dir.resolve(entry);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int r = switch (cn.name) {
                case "io/github/razordevs/deep_aether/networking/attachment/DAPlayerAttachment" -> patchDAPlayerAttachment(cn, apply);
                case "com/aetherteam/aether/world/processor/BorderBoxPosTest" -> patchBorderBoxPosTest(cn, apply);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            };
            if (r > 0) {
                need++;
                if (apply) {
                    Files.write(p, writeAndVerify(cn));
                    System.out.println("PATCHED " + cn.name + " changes=" + r);
                } else {
                    System.out.println("PENDING " + cn.name + " changes=" + r);
                }
            }
        }
        System.out.println("SUMMARY need=" + need + " mode=" + args[0]);
        if (!apply && need > 0) System.exit(1);
    }
}
"""


def check_jar_health(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with zipfile.ZipFile(z.open(n), "r") as jz:
                    if jz.testzip() is not None:
                        bad_jij.append(n)
    return tz, dups, bad_jij


def run_patcher(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for tc in TARGET_CLASSES:
            if tc not in names:
                print(f"ERROR: missing target class {tc}", file=sys.stderr)
                return 2
        extracted = {tc: z.read(tc) for tc in TARGET_CLASSES}

    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w4_log1_aether_") as td:
        td_path = Path(td)
        src = td_path / "PatchW4Log1Aether.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return c_res.returncode

        cls_dir = td_path / "cls"
        for tc, data in extracted.items():
            out = cls_dir / tc
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)

        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchW4Log1Aether", mode, str(cls_dir), ";".join(TARGET_CLASSES)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.stderr.strip():
            print(r_res.stderr.strip(), file=sys.stderr)
        if not apply:
            return r_res.returncode
        if r_res.returncode != 0:
            return r_res.returncode

        replacements: dict[str, bytes] = {}
        for tc, orig in extracted.items():
            new_bytes = (cls_dir / tc).read_bytes()
            if new_bytes != orig:
                replacements[tc] = new_bytes

        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"REWRITTEN {len(replacements)} class(es) in {jar_path}")
        else:
            print(f"NO_CHANGES {jar_path}")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_log1_st_") as td:
        td_path = Path(td)
        a_jar = td_path / "a.jar"
        b_jar = td_path / "b.jar"
        bad_jar = td_path / "bad.jar"
        shutil.copy2(jar_path, a_jar)
        shutil.copy2(jar_path, b_jar)
        with zipfile.ZipFile(bad_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n\r\n")

        rc1 = run_patcher(a_jar, apply=True)
        sha1 = sha256_file(a_jar)
        rc2 = run_patcher(a_jar, apply=True)
        sha2 = sha256_file(a_jar)
        chk = run_patcher(a_jar, apply=False)
        rc3 = run_patcher(b_jar, apply=True)
        sha3 = sha256_file(b_jar)
        neg_rc = run_patcher(bad_jar, apply=False)
        neg_ok = (neg_rc != 0)
        tz, dups, bad_jij = check_jar_health(a_jar)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and sha1 == sha2)
        det = (rc3 == 0 and sha1 == sha3)
        ok = idem and det and neg_ok and tz is None and dups == 0 and not bad_jij
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_patcher(args.jar, apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
