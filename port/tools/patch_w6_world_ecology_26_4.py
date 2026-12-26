#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Abnormals-Suite-26.4.jar (Wave 6).

Fixes live client NullPointerException when queued Blueprint play payloads drain
after disconnect clears Minecraft.player (6x ERROR in client latest.log):
  - com/teamabnormals/blueprint/client/ClientInfo.getClientPlayerLevel():
      Guard getClientPlayer() for null and return null instead of calling null.level().
  - Guard all 4 callers of ClientInfo.getClientPlayerLevel() to return cleanly when null:
      - com/teamabnormals/blueprint/common/network/entity/UpdateEntityDataPayload.lambda$handle$0
      - com/teamabnormals/blueprint/common/network/entity/TeleportEntityPayload.lambda$handle$0
      - com/teamabnormals/blueprint/common/network/entity/UpdateEndimationPayload.lambda$handle$0
      - com/teamabnormals/blueprint/common/network/particle/SpawnParticlesPayload.lambda$handle$0

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW frames
(never COMPUTE_FRAMES), CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

JAR_NAME = "Abnormals-Suite-26.4.jar"

TARGETS = [
    "com/teamabnormals/blueprint/client/ClientInfo.class",
    "com/teamabnormals/blueprint/common/network/entity/UpdateEntityDataPayload.class",
    "com/teamabnormals/blueprint/common/network/entity/TeleportEntityPayload.class",
    "com/teamabnormals/blueprint/common/network/entity/UpdateEndimationPayload.class",
    "com/teamabnormals/blueprint/common/network/particle/SpawnParticlesPayload.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW6WorldEcology {
    static final String CLIENT_INFO = "com/teamabnormals/blueprint/client/ClientInfo";
    static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    static final String LEVEL = "net/minecraft/world/level/Level";

    static final String[] PAYLOADS = new String[] {
        "com/teamabnormals/blueprint/common/network/entity/UpdateEntityDataPayload",
        "com/teamabnormals/blueprint/common/network/entity/TeleportEntityPayload",
        "com/teamabnormals/blueprint/common/network/entity/UpdateEndimationPayload",
        "com/teamabnormals/blueprint/common/network/particle/SpawnParticlesPayload",
    };

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
            n = n.getNext();
        }
        return n;
    }

    static byte[] verify(byte[] data) throws Exception {
        ClassNode vcn = new ClassNode();
        new ClassReader(data).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
        }
        return data;
    }

    static int patchClientInfo(Path work, int idx, boolean checkOnly) throws Exception {
        byte[] data = Files.readAllBytes(work.resolve("in_" + idx + ".class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getClientPlayerLevel") && m.desc.equals("()L" + LEVEL + ";")) {
                target = m;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("Missing ClientInfo.getClientPlayerLevel");

        AbstractInsnNode i0 = nextReal(target.instructions.getFirst());
        if (!(i0 instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKESTATIC
                || !mi.owner.equals(CLIENT_INFO)
                || !mi.name.equals("getClientPlayer")
                || !mi.desc.equals("()L" + LOCAL_PLAYER + ";")) {
            throw new IllegalStateException("Unexpected head insn in ClientInfo.getClientPlayerLevel");
        }
        AbstractInsnNode i1 = nextReal(i0.getNext());
        if (i1 != null && i1.getOpcode() == Opcodes.DUP) {
            AbstractInsnNode i2 = nextReal(i1.getNext());
            AbstractInsnNode i3 = i2 == null ? null : nextReal(i2.getNext());
            AbstractInsnNode i4 = i3 == null ? null : nextReal(i3.getNext());
            AbstractInsnNode i5 = i4 == null ? null : nextReal(i4.getNext());
            if (i2 instanceof JumpInsnNode && i2.getOpcode() == Opcodes.IFNONNULL
                    && i3 != null && i3.getOpcode() == Opcodes.POP
                    && i4 != null && i4.getOpcode() == Opcodes.ACONST_NULL
                    && i5 != null && i5.getOpcode() == Opcodes.ARETURN) {
                return 0;
            }
        }
        if (i1 instanceof MethodInsnNode m2
                && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                && m2.owner.equals(LOCAL_PLAYER)
                && m2.name.equals("level")
                && m2.desc.equals("()L" + LEVEL + ";")) {
            if (!checkOnly) {
                InsnList ins = new InsnList();
                LabelNode ok = new LabelNode();
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                ins.add(new InsnNode(Opcodes.POP));
                ins.add(new InsnNode(Opcodes.ACONST_NULL));
                ins.add(new InsnNode(Opcodes.ARETURN));
                ins.add(ok);
                ins.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 1, new Object[] { LOCAL_PLAYER }));
                target.instructions.insert(i0, ins);

                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(work.resolve("out_" + idx + ".class"), verify(cw.toByteArray()));
            }
            return 1;
        }
        throw new IllegalStateException("Unexpected body in ClientInfo.getClientPlayerLevel");
    }

    static int patchPayload(Path work, int idx, String owner, boolean checkOnly) throws Exception {
        byte[] data = Files.readAllBytes(work.resolve("in_" + idx + ".class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String expectedDesc = "(L" + owner + ";)V";
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("lambda$handle$0") && m.desc.equals(expectedDesc)) {
                target = m;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("Missing lambda$handle$0 in " + owner);

        AbstractInsnNode i0 = nextReal(target.instructions.getFirst());
        if (!(i0 instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKESTATIC
                || !mi.owner.equals(CLIENT_INFO)
                || !mi.name.equals("getClientPlayerLevel")
                || !mi.desc.equals("()L" + LEVEL + ";")) {
            throw new IllegalStateException("Unexpected head insn in " + owner + ".lambda$handle$0");
        }
        AbstractInsnNode i1 = nextReal(i0.getNext());
        if (i1 != null && i1.getOpcode() == Opcodes.DUP) {
            AbstractInsnNode i2 = nextReal(i1.getNext());
            AbstractInsnNode i3 = i2 == null ? null : nextReal(i2.getNext());
            AbstractInsnNode i4 = i3 == null ? null : nextReal(i3.getNext());
            if (i2 instanceof JumpInsnNode && i2.getOpcode() == Opcodes.IFNONNULL
                    && i3 != null && i3.getOpcode() == Opcodes.POP
                    && i4 != null && i4.getOpcode() == Opcodes.RETURN) {
                return 0;
            }
        }
        if (!checkOnly) {
            InsnList ins = new InsnList();
            LabelNode ok = new LabelNode();
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            ins.add(new InsnNode(Opcodes.POP));
            ins.add(new InsnNode(Opcodes.RETURN));
            ins.add(ok);
            ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { owner }, 1, new Object[] { LEVEL }));
            target.instructions.insert(i0, ins);

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(work.resolve("out_" + idx + ".class"), verify(cw.toByteArray()));
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int pending = 0;
        pending += patchClientInfo(work, 0, checkOnly);
        for (int i = 0; i < PAYLOADS.length; i++) {
            pending += patchPayload(work, i + 1, PAYLOADS[i], checkOnly);
        }
        System.out.println("RESULT pending=" + pending + " total=5");
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w6_eco_") as td:
        work = Path(td)
        src = work / "PatchW6WorldEcology.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for i, target in enumerate(TARGETS):
                if target not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {target} in {jar_path}")
                (work / f"in_{i}.class").write_bytes(zf.read(target))
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [str(java), "-cp", f"{work};{asm_cp}", "PatchW6WorldEcology", mode, str(work)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchW6WorldEcology failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, target in enumerate(TARGETS):
                out_file = work / f"out_{i}.class"
                if out_file.exists():
                    replacements[target] = out_file.read_bytes()
        return pending, replacements


def resolve_jar(arg: str | None) -> Path:
    if not arg:
        raise SystemExit("Pass path to Abnormals-Suite-26.4.jar or mods directory")
    p = Path(arg)
    if p.is_dir():
        p = p / JAR_NAME
    if not p.is_file():
        raise FileNotFoundError(f"JAR not found: {p}")
    return p


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched.")
    group.add_argument("--apply", action="store_true", help="Apply patch idempotently in place.")
    parser.add_argument("--jar", type=str, help="Explicit JAR path.")
    parser.add_argument("target", nargs="?", help="Path to Abnormals-Suite-26.4.jar or mods directory.")
    args = parser.parse_args()

    jar_path = resolve_jar(args.jar or args.target)
    if args.check:
        pending, _ = run_asm(jar_path, check_only=True)
        print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
        return 0 if pending == 0 else 1

    pending, replacements = run_asm(jar_path, check_only=False)
    if pending == 0:
        print(f"ALREADY_PATCHED {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0
    if not replacements:
        raise RuntimeError("pending > 0 but no class replacements generated")
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    after, _ = run_asm(jar_path, check_only=True)
    if after != 0:
        raise RuntimeError(f"Post-apply check still has pending={after}")
    print(f"PATCHED {jar_path.name} classes={len(replacements)} sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
