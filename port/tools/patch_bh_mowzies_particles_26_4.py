#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for mowziesmobs-26.4-1.8.2.jar.

Fixes 3 client-side NoSuchMethodError crashes in Mowzie's Mobs particles on MC 26.4:
  1. `ClientProxy.minecartParticles` invokes removed
     `ClientProxy$1.updateSprite(BlockState, BlockPos)TerrainParticle`.
     In MC 26.4, `TerrainParticle.updateSprite` was removed and the 9-arg
     `TerrainParticle(ClientLevel, double, double, double, double, double, double, BlockState, BlockPos)`
     constructor resolves the sprite and tint using `BlockPos`.
     Fix: add trailing `BlockPos` param to `ClientProxy$1.<init>` delegating to the
     9-arg `TerrainParticle.<init>`, pass `pos` at the call site in
     `ClientProxy.minecartParticles`, and remove the stale `updateSprite` call.
  2. `ParticleComponent$CurlNoise.preUpdate` and `ParticleComponent$Vortex.preUpdate`
     both invoke missing `AdvancedParticleBase.getPos()Lnet/minecraft/world/phys/Vec3;`.
     `AdvancedParticleBase` defines `getPosX/Y/Z()` and `getPrevPos()`, but not `getPos()`.
     Fix: add `public Vec3 getPos()` to `AdvancedParticleBase` returning
     `new Vec3(this.x, this.y, this.z)`.

Usage:
  python port/tools/patch_bh_mowzies_particles_26_4.py --check <jar_or_dir>
  python port/tools/patch_bh_mowzies_particles_26_4.py --apply <jar_or_dir>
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

TARGET_JAR = "mowziesmobs-26.4-1.8.2.jar"
ENTRY_CP = "com/bobmowzie/mowziesmobs/client/ClientProxy.class"
ENTRY_CP1 = "com/bobmowzie/mowziesmobs/client/ClientProxy$1.class"
ENTRY_APB = "com/bobmowzie/mowziesmobs/client/particle/util/AdvancedParticleBase.class"

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMowziesParticles {
    static final String CP = "com/bobmowzie/mowziesmobs/client/ClientProxy";
    static final String CP1 = "com/bobmowzie/mowziesmobs/client/ClientProxy$1";
    static final String TP = "net/minecraft/client/particle/TerrainParticle";
    static final String APB = "com/bobmowzie/mowziesmobs/client/particle/util/AdvancedParticleBase";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String BS = "Lnet/minecraft/world/level/block/state/BlockState;";
    static final String BP = "Lnet/minecraft/core/BlockPos;";
    static final String CL = "Lnet/minecraft/client/multiplayer/ClientLevel;";
    static final String OLD_CP1_INIT = "(L" + CP + ";" + CL + "DDDDDD" + BS + ")V";
    static final String NEW_CP1_INIT = "(L" + CP + ";" + CL + "DDDDDD" + BS + BP + ")V";
    static final String OLD_TP_INIT = "(" + CL + "DDDDDD" + BS + ")V";
    static final String NEW_TP_INIT = "(" + CL + "DDDDDD" + BS + BP + ")V";
    static final String UPDATE_SPRITE_DESC = "(" + BS + BP + ")L" + TP + ";";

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

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static boolean patchClientProxy1(ClassNode cn) {
        if (hasMethod(cn, "<init>", NEW_CP1_INIT) && !hasMethod(cn, "<init>", OLD_CP1_INIT)) {
            return false;
        }
        MethodNode init = null;
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name) && OLD_CP1_INIT.equals(m.desc)) {
                init = m;
                break;
            }
        }
        if (init == null) {
            throw new IllegalStateException("Unexpected ClientProxy$1 constructors");
        }
        int replaced = 0;
        for (AbstractInsnNode n : init.instructions) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && TP.equals(mi.owner) && "<init>".equals(mi.name) && OLD_TP_INIT.equals(mi.desc)) {
                init.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 16));
                mi.desc = NEW_TP_INIT;
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 super TerrainParticle.<init> in ClientProxy$1, got " + replaced);
        }
        init.desc = NEW_CP1_INIT;
        return true;
    }

    static boolean patchClientProxy(ClassNode cn) {
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("minecartParticles".equals(m.name)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing ClientProxy.minecartParticles");
        }
        boolean hasNew = false, hasOld = false, hasUpdate = false;
        for (AbstractInsnNode n : target.instructions) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESPECIAL && CP1.equals(mi.owner) && "<init>".equals(mi.name)) {
                    if (NEW_CP1_INIT.equals(mi.desc)) hasNew = true;
                    if (OLD_CP1_INIT.equals(mi.desc)) hasOld = true;
                }
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && CP1.equals(mi.owner) && "updateSprite".equals(mi.name)
                        && UPDATE_SPRITE_DESC.equals(mi.desc)) {
                    hasUpdate = true;
                }
            }
        }
        if (hasNew && !hasOld && !hasUpdate) return false;
        if (!hasOld || !hasUpdate) {
            throw new IllegalStateException("Unexpected minecartParticles state: hasNew=" + hasNew + " hasOld=" + hasOld + " hasUpdate=" + hasUpdate);
        }

        int initFixed = 0, callRemoved = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && CP1.equals(mi.owner) && "<init>".equals(mi.name) && OLD_CP1_INIT.equals(mi.desc)) {
                target.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 11));
                mi.desc = NEW_CP1_INIT;
                initFixed++;
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && CP1.equals(mi.owner) && "updateSprite".equals(mi.name) && UPDATE_SPRITE_DESC.equals(mi.desc)) {
                AbstractInsnNode p2 = mi.getPrevious();
                while (p2 != null && p2.getOpcode() < 0) p2 = p2.getPrevious();
                AbstractInsnNode p1 = (p2 != null) ? p2.getPrevious() : null;
                while (p1 != null && p1.getOpcode() < 0) p1 = p1.getPrevious();
                if (!(p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 10)
                        || !(p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 11)) {
                    throw new IllegalStateException("Unexpected args before updateSprite(): " + p1 + ", " + p2);
                }
                target.instructions.remove(p1);
                target.instructions.remove(p2);
                target.instructions.remove(mi);
                callRemoved++;
            }
            n = next;
        }
        if (initFixed != 1 || callRemoved != 1) {
            throw new IllegalStateException("Expected 1 init + 1 updateSprite, got " + initFixed + " / " + callRemoved);
        }
        return true;
    }

    static boolean patchAdvancedParticleBase(ClassNode cn) {
        if (hasMethod(cn, "getPos", "()L" + VEC3 + ";")) {
            return false;
        }
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "getPos", "()L" + VEC3 + ";", null, null);
        InsnList ins = m.instructions;
        ins.add(new TypeInsnNode(Opcodes.NEW, VEC3));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, APB, "x", "D"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, APB, "y", "D"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, APB, "z", "D"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
        return true;
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path dir = Path.of(args[1]);
        byte[] cpBytes = Files.readAllBytes(dir.resolve("cp.class"));
        byte[] cp1Bytes = Files.readAllBytes(dir.resolve("cp1.class"));
        byte[] apbBytes = Files.readAllBytes(dir.resolve("apb.class"));

        ClassNode cp = new ClassNode();
        new ClassReader(cpBytes).accept(cp, ClassReader.EXPAND_FRAMES);
        ClassNode cp1 = new ClassNode();
        new ClassReader(cp1Bytes).accept(cp1, ClassReader.EXPAND_FRAMES);
        ClassNode apb = new ClassNode();
        new ClassReader(apbBytes).accept(apb, ClassReader.EXPAND_FRAMES);

        boolean c1 = patchClientProxy1(cp1);
        boolean c2 = patchClientProxy(cp);
        boolean c3 = patchAdvancedParticleBase(apb);

        if (!c1 && !c2 && !c3) {
            verify(cpBytes);
            verify(cp1Bytes);
            verify(apbBytes);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            System.out.println("UNPATCHED:cp1=" + c1 + ",cp=" + c2 + ",apb=" + c3);
            System.exit(1);
        }
        if (c1) Files.write(dir.resolve("cp1.out"), writeClass(cp1));
        if (c2) Files.write(dir.resolve("cp.out"), writeClass(cp));
        if (c3) Files.write(dir.resolve("apb.out"), writeClass(apb));
        System.out.println("PATCHED:cp1=" + c1 + ",cp=" + c2 + ",apb=" + c3);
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


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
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
        src = tdp / "PatchMowziesParticles.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (ENTRY_CP, ENTRY_CP1, ENTRY_APB):
                if req not in names:
                    print(f"ERROR: missing {req} in {jar_path}", file=sys.stderr)
                    return 2
            (tdp / "cp.class").write_bytes(zf.read(ENTRY_CP))
            (tdp / "cp1.class").write_bytes(zf.read(ENTRY_CP1))
            (tdp / "apb.class").write_bytes(zf.read(ENTRY_APB))
        c = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(f"ERROR: javac failed:\n{c.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        cp = f"{asm_cp};{tdp}" if sys.platform == "win32" else f"{asm_cp}:{tdp}"
        r = subprocess.run([java, "-cp", cp, "PatchMowziesParticles", mode, str(tdp)], capture_output=True, text=True)
        out = r.stdout.strip()
        if r.returncode == 0:
            if apply and out.startswith("PATCHED:"):
                reps: dict[str, bytes] = {}
                if (tdp / "cp1.out").is_file():
                    reps[ENTRY_CP1] = (tdp / "cp1.out").read_bytes()
                if (tdp / "cp.out").is_file():
                    reps[ENTRY_CP] = (tdp / "cp.out").read_bytes()
                if (tdp / "apb.out").is_file():
                    reps[ENTRY_APB] = (tdp / "apb.out").read_bytes()
                rewrite_jar(jar_path, reps)
                print(f"APPLIED: {jar_path.name} ({out})")
            else:
                print(f"OK: {jar_path.name} ({out})")
            return 0
        if not apply and r.returncode == 1 and out.startswith("UNPATCHED"):
            print(f"{out}: {jar_path.name}")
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
