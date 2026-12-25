#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Cataclysm-Suite-26.4.jar (Wave 4 Slice 16).

Fixes proven runtime bugs missed in Wave 3:
  1. `The_Harbinger_Entity.canBeAffected(MobEffectInstance)Z`:
     - Wave 3 patched 9 Cataclysm bosses (`The_Leviathan`, `Cindaria`, `Clawdian`, `Hippocamtus`,
       `Coralssus`, `Aptrgangr`, `Kobolediator`, `The_Prowler`, `Wadjet`) to compare
       `MobEffectInstance.getEffect()` with `Holder.is(Holder)` instead of `==`, and missed
       `The_Harbinger_Entity` (which still uses `if_acmpeq` for `SLOWNESS`, `POISON`, `WITHER`,
       `WEAKNESS`, and `LEVITATION`).
     - Replaces all 5 `IF_ACMPEQ` checks with `InterfaceMethod Holder.is(Holder)Z` + `IFNE`.
  2. `lionfishapi.mixins.json`:
     - Bumps `"compatibilityLevel"` from `"JAVA_21"` to `"JAVA_25"` (matching `cataclysm.mixins.json`
       and eliminating the Mixin class-version 69 warning in `debug.log`).

No ClassWriter.COMPUTE_FRAMES is used anywhere: uses ClassReader.EXPAND_FRAMES +
ClassWriter.COMPUTE_MAXS (stack height and frames in `canBeAffected` are unchanged).

Usage:
  python port/tools/patch_swarm_w4_cataclysm_26_4.py --check [--jar PATH]
  python port/tools/patch_swarm_w4_cataclysm_26_4.py --apply [--jar PATH]
  python port/tools/patch_swarm_w4_cataclysm_26_4.py --self-test [--jar PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, verify_zip_integrity, write_zip_entry

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Cataclysm-Suite-26.4.jar")

HARBINGER_CLS = "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Harbinger_Entity.class"
MIXIN_JSON = "lionfishapi.mixins.json"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Cataclysm {
    static boolean isHarbingerImmuneEffect(AbstractInsnNode n) {
        if (!(n instanceof FieldInsnNode fi)) return false;
        if (fi.getOpcode() != Opcodes.GETSTATIC) return false;
        if (!fi.owner.equals("net/minecraft/world/effect/MobEffects")) return false;
        if (!fi.desc.equals("Lnet/minecraft/core/Holder;")) return false;
        return fi.name.equals("SLOWNESS")
            || fi.name.equals("POISON")
            || fi.name.equals("WITHER")
            || fi.name.equals("WEAKNESS")
            || fi.name.equals("LEVITATION");
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path in = Path.of(args[1]);
        Path out = Path.of(args[2]);
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        int pending = 0;
        int already = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("canBeAffected") || !m.desc.equals("(Lnet/minecraft/world/effect/MobEffectInstance;)Z")) {
                continue;
            }
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i + 2 < insns.length; i++) {
                if (isHarbingerImmuneEffect(insns[i])) {
                    if (insns[i + 1] instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                        pending++;
                        if (!checkOnly) {
                            LabelNode target = ji.label;
                            MethodInsnNode isCall = new MethodInsnNode(
                                Opcodes.INVOKEINTERFACE,
                                "net/minecraft/core/Holder",
                                "is",
                                "(Lnet/minecraft/core/Holder;)Z",
                                true
                            );
                            m.instructions.set(ji, isCall);
                            m.instructions.insert(isCall, new JumpInsnNode(Opcodes.IFNE, target));
                        }
                    } else if (insns[i + 1] instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/core/Holder")
                        && mi.name.equals("is")
                        && mi.desc.equals("(Lnet/minecraft/core/Holder;)Z")
                        && mi.itf
                        && insns[i + 2] instanceof JumpInsnNode j2
                        && j2.getOpcode() == Opcodes.IFNE) {
                        already++;
                    }
                }
            }
        }
        if (pending == 0 && already == 5) {
            System.out.println("  The_Harbinger_Entity.canBeAffected: ALREADY_PATCHED (5/5)");
            return;
        }
        if (pending != 5) {
            throw new IllegalStateException("Expected 5 IF_ACMPEQ sites in The_Harbinger_Entity.canBeAffected, pending=" + pending + " already=" + already);
        }
        if (checkOnly) {
            System.out.println("  The_Harbinger_Entity.canBeAffected: PENDING (5/5)");
            System.exit(1);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        System.out.println("  The_Harbinger_Entity.canBeAffected: PATCHED (5/5)");
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, str, dict[str, bytes]]:
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(find_asm_paths())
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    updates: dict[str, bytes] = {}
    msgs: list[str] = []
    pending = 0
    with tempfile.TemporaryDirectory(prefix="w4_cat_") as td:
        tmp = Path(td)
        src = tmp / "PatchW4Cataclysm.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_cls = tmp / "harb.class"
        out_cls = tmp / "harb_out.class"
        with zipfile.ZipFile(jar_path, "r") as z:
            in_cls.write_bytes(z.read(HARBINGER_CLS))
            mixin_raw = z.read(MIXIN_JSON).decode("utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        mode = "--check" if check_only else "--apply"
        r = subprocess.run([java, "-cp", f"{tmp}{sep}{asm_cp}", "PatchW4Cataclysm", mode, str(in_cls), str(out_cls)], capture_output=True, text=True)
        msgs.append((r.stdout + r.stderr).strip())
        if check_only and r.returncode != 0:
            pending += 1
        elif r.returncode != 0:
            return r.returncode, "\n".join(msgs), {}
        elif not check_only and out_cls.exists():
            updates[HARBINGER_CLS] = out_cls.read_bytes()

    if '"compatibilityLevel": "JAVA_21"' in mixin_raw:
        if check_only:
            msgs.append("  lionfishapi.mixins.json: PENDING (JAVA_21 -> JAVA_25)")
            pending += 1
        else:
            new_mixin = mixin_raw.replace('"compatibilityLevel": "JAVA_21"', '"compatibilityLevel": "JAVA_25"', 1)
            updates[MIXIN_JSON] = new_mixin.encode("utf-8")
            msgs.append("  lionfishapi.mixins.json: PATCHED (JAVA_21 -> JAVA_25)")
    elif '"compatibilityLevel": "JAVA_25"' in mixin_raw:
        msgs.append("  lionfishapi.mixins.json: ALREADY_PATCHED (JAVA_25)")
    else:
        raise RuntimeError(f"Unexpected compatibilityLevel in {MIXIN_JSON}: {mixin_raw}")

    return (1 if (check_only and pending > 0) else 0), "\n".join(msgs), updates


def apply_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".w4tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for zi in zin.infolist():
                if zi.filename.startswith("META-INF/") and zi.filename.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = updates.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()


def check_jar(jar_path: Path) -> int:
    rc, out, _ = run_asm(jar_path, check_only=True)
    print(out)
    return rc


def apply_jar(jar_path: Path) -> int:
    rc, out, updates = run_asm(jar_path, check_only=False)
    if rc != 0:
        print(out, file=sys.stderr)
        return rc
    print(out)
    if updates:
        apply_updates(jar_path, updates)
        verify_zip_integrity(jar_path)
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_cat_st_") as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        rc_pre = check_jar(c1)
        rc1 = apply_jar(c1)
        assert rc1 == 0
        h1 = sha256_file(c1)
        rc_post = check_jar(c1)
        assert rc_post == 0
        rc2 = apply_jar(c1)
        assert rc2 == 0
        h1_idem = sha256_file(c1)
        rc3 = apply_jar(c2)
        assert rc3 == 0
        h2 = sha256_file(c2)
        neg_ok = True
        if rc_pre != 0:
            neg_jar = tmp / "neg.jar"
            with zipfile.ZipFile(c1, "r") as zin, zipfile.ZipFile(neg_jar, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                with zipfile.ZipFile(jar_path, "r") as zorig:
                    orig_json = zorig.read(MIXIN_JSON)
                    orig_harb = zorig.read(HARBINGER_CLS)
                for zi in zin.infolist():
                    if zi.filename == MIXIN_JSON:
                        data = orig_json
                    elif zi.filename == HARBINGER_CLS:
                        data = orig_harb
                    else:
                        data = zin.read(zi.filename)
                    write_zip_entry(zout, zi, data)
            neg_ok = check_jar(neg_jar) != 0
        with zipfile.ZipFile(c1, "r") as z:
            dups = len(z.namelist()) - len(set(z.namelist()))
            tz = z.testzip()
        idem = h1 == h1_idem
        det = h1 == h2
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} sha={h1[:16]}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
