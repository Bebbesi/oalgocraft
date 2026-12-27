#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlexsCaves-Suite-26.4.jar.

Fixes client-side NoSuchMethodError in PlayerRainbowParticle.calculatePlayerPos:
  java.lang.NoSuchMethodError: 'net.minecraft.world.phys.Vec3
    com.github.alexmodguy.alexscaves.client.particle.PlayerRainbowParticle.getPos()'
  at PlayerRainbowParticle.calculatePlayerPos(PlayerRainbowParticle.java)

Root cause:
  `net.minecraft.client.particle.Particle` in MC 26.4 has no `getPos()Vec3` method
  (only `protected double x, y, z;`). Neither `RainbowParticle` nor
  `PlayerRainbowParticle` defines `getPos()`. When `entityId == -1` or
  `level.getEntity(entityId) == null`, `calculatePlayerPos(float)` invokes
  `this.getPos()` and crashes.

Fix (1 class, 1 method):
  In `PlayerRainbowParticle.calculatePlayerPos(F)Lnet/minecraft/world/phys/Vec3;`,
  replace `aload_0; invokevirtual PlayerRainbowParticle.getPos()Lnet/minecraft/world/phys/Vec3;`
  with `new Vec3(this.x, this.y, this.z)`.

Usage:
  python port/tools/patch_bh_alexscaves_rainbow_particle_26_4.py --check <jar_or_dir>
  python port/tools/patch_bh_alexscaves_rainbow_particle_26_4.py --apply <jar_or_dir>
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR = "AlexsCaves-Suite-26.4.jar"
TARGET_ENTRY = "com/github/alexmodguy/alexscaves/client/particle/PlayerRainbowParticle.class"

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAcRainbowParticle {
    static final String CLS = "com/github/alexmodguy/alexscaves/client/particle/PlayerRainbowParticle";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String METHOD = "calculatePlayerPos";
    static final String DESC = "(F)L" + VEC3 + ";";

    static void verify(byte[] bytes) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean isAlreadyPatched(MethodNode m) {
        boolean hasNewVec3 = false;
        boolean hasFieldX = false, hasFieldY = false, hasFieldZ = false;
        boolean hasBadCall = false;
        for (AbstractInsnNode n : m.instructions) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CLS) && mi.name.equals("getPos") && mi.desc.equals("()L" + VEC3 + ";")) {
                hasBadCall = true;
            }
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(VEC3)) {
                hasNewVec3 = true;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.owner.equals(CLS) && fi.desc.equals("D")) {
                if ("x".equals(fi.name)) hasFieldX = true;
                if ("y".equals(fi.name)) hasFieldY = true;
                if ("z".equals(fi.name)) hasFieldZ = true;
            }
        }
        return !hasBadCall && hasNewVec3 && hasFieldX && hasFieldY && hasFieldZ;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (METHOD.equals(m.name) && DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + CLS + "." + METHOD + DESC);
        }

        if (isAlreadyPatched(target)) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        int replaced = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CLS) && mi.name.equals("getPos") && mi.desc.equals("()L" + VEC3 + ";")) {
                AbstractInsnNode prev = mi.getPrevious();
                if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
                    throw new IllegalStateException("Unexpected instruction before getPos(): " + prev);
                }
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, VEC3));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "x", "D"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "y", "D"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "z", "D"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
                target.instructions.insertBefore(prev, rep);
                target.instructions.remove(prev);
                target.instructions.remove(mi);
                replaced++;
            }
            n = next;
        }

        if (replaced != 1) {
            throw new IllegalStateException("Expected exactly 1 getPos() site in " + METHOD + ", found " + replaced);
        }

        if ("check".equals(mode)) {
            System.out.println("UNPATCHED");
            System.exit(1);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verify(patched);
        Files.write(Path.of(args[2]), patched);
        System.out.println("PATCHED:" + replaced);
    }
}
"""


def resolve_jar(arg: Path) -> Path | None:
    if arg.is_file():
        return arg
    if arg.is_dir():
        cand = arg / TARGET_JAR
        return cand if cand.is_file() else None
    return None


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = new_bytes if info.filename == entry_name else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def run_patch(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        src = tdp / "PatchAcRainbowParticle.java"
        cls_in = tdp / "in.class"
        cls_out = tdp / "out.class"
        src.write_text(JAVA_SRC, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                print(f"ERROR: missing {TARGET_ENTRY} in {jar_path}", file=sys.stderr)
                return 2
            cls_in.write_bytes(zf.read(TARGET_ENTRY))
        c = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(f"ERROR: javac failed:\n{c.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        cp = f"{asm_cp};{tdp}" if sys.platform == "win32" else f"{asm_cp}:{tdp}"
        r = subprocess.run([java, "-cp", cp, "PatchAcRainbowParticle", mode, str(cls_in), str(cls_out)], capture_output=True, text=True)
        out = r.stdout.strip()
        if r.returncode == 0:
            if apply and out.startswith("PATCHED:"):
                rewrite_jar(jar_path, TARGET_ENTRY, cls_out.read_bytes())
                print(f"APPLIED: {jar_path.name} ({out})")
            else:
                print(f"OK: {jar_path.name} ({out})")
            return 0
        if not apply and r.returncode == 1 and out == "UNPATCHED":
            print(f"UNPATCHED: {jar_path.name}")
            return 1
        print(f"ERROR: patcher exit {r.returncode}: {out} {r.stderr.strip()}", file=sys.stderr)
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("target", type=Path)
    parser.add_argument("--asm-dir", default=None)
    args = parser.parse_args()
    jar = resolve_jar(args.target)
    if jar is None:
        print(f"ERROR: target JAR not found: {args.target}", file=sys.stderr)
        return 2
    return run_patch(jar, args.apply, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
