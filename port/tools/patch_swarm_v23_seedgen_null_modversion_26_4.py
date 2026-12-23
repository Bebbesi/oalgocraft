#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizonsSeedGen SeedSharing.onClientMods (#2719).

Fixes P1 live multiplayer bug:
  "SeedGen is off for this server: Install crimson_curse, kaisyn, nova_structures, trek"

Root cause in mobius.seedrenderer.net.SeedSharing.onClientMods:
- Modrinth datapack-mods whose worldgen namespace differs from their NeoForge modId
  (e.g. crimson_curse, kaisyn, nova_structures, trek) produce `version == null` from
  NeoForgePlatform.modVersion(ns) on both server and client.
- `clientModsMap.put(id, null)` stores the key with a null value, then the `missing`
  loop checks:
      String clientVer = clientModsMap.get(serverMod.id());
      if (clientVer == null || !clientVer.equals(serverMod.version())) {
          missing.add(serverMod);
      }
  which falsely treats `clientVer == null` as "mod missing" even when BOTH server and
  client have `id -> null`.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
Replaces the `clientVer == null || !clientVer.equals(serverMod.version())` check with:
      if (!clientModsMap.containsKey(serverMod.id())
              || !Objects.equals(clientVer, serverMod.version())) {
          missing.add(serverMod);
      }
Reuses the existing branch target labels so no new stackmap frames are needed.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar")
TARGET_CLASS = "mobius/seedrenderer/net/SeedSharing.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchSeedGenNullModVersion {
    private static final String TARGET_NAME = "onClientMods";
    private static final String TARGET_DESC =
        "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/server/MinecraftServer;Lmobius/seedrenderer/net/SeedShare$ClientMods;)V";
    private static final String MOD_OWNER = "mobius/seedrenderer/net/SeedShare$Mod";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        // Check if already patched: Objects.equals(Object, Object)Z inside onClientMods
        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/Objects".equals(mi.owner)
                    && "equals".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/lang/Object;)Z".equals(mi.desc)) {
                alreadyPatched = true;
                break;
            }
        }

        // Locate original sequence:
        //   aload 9
        //   ifnull L_add
        //   aload 9
        //   aload 8
        //   invokevirtual SeedShare$Mod.version()Ljava/lang/String;
        //   invokevirtual java/lang/String.equals(Ljava/lang/Object;)Z
        //   ifne L_cont
        AbstractInsnNode seqStart = null;
        AbstractInsnNode seqEnd = null;
        LabelNode lblAdd = null;
        LabelNode lblCont = null;
        int mapVar = 5;
        int modVar = 8;
        int verVar = 9;

        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD) {
                AbstractInsnNode n2 = nextReal(v1.getNext());
                if (!(n2 instanceof JumpInsnNode jNull) || jNull.getOpcode() != Opcodes.IFNULL) continue;
                AbstractInsnNode n3 = nextReal(n2.getNext());
                if (!(n3 instanceof VarInsnNode v3) || v3.getOpcode() != Opcodes.ALOAD || v3.var != v1.var) continue;
                AbstractInsnNode n4 = nextReal(n3.getNext());
                if (!(n4 instanceof VarInsnNode v4) || v4.getOpcode() != Opcodes.ALOAD) continue;
                AbstractInsnNode n5 = nextReal(n4.getNext());
                if (!(n5 instanceof MethodInsnNode mVer)
                        || mVer.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !MOD_OWNER.equals(mVer.owner)
                        || !"version".equals(mVer.name)
                        || !"()Ljava/lang/String;".equals(mVer.desc)) continue;
                AbstractInsnNode n6 = nextReal(n5.getNext());
                if (!(n6 instanceof MethodInsnNode mEq)
                        || mEq.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !"java/lang/String".equals(mEq.owner)
                        || !"equals".equals(mEq.name)
                        || !"(Ljava/lang/Object;)Z".equals(mEq.desc)) continue;
                AbstractInsnNode n7 = nextReal(n6.getNext());
                if (!(n7 instanceof JumpInsnNode jNe) || jNe.getOpcode() != Opcodes.IFNE) continue;

                seqStart = v1;
                seqEnd = jNe;
                lblAdd = jNull.label;
                lblCont = jNe.label;
                verVar = v1.var;
                modVar = v4.var;
                break;
            }
        }

        if (!alreadyPatched && seqStart == null) {
            System.err.println("PATTERN_NOT_FOUND");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched && seqStart == null) {
                System.out.println("ALREADY_PATCHED SeedSharing.onClientMods");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH SeedSharing.onClientMods");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched && seqStart == null) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED SeedSharing.onClientMods");
                System.exit(0);
            }

            InsnList repl = new InsnList();
            // if (!clientModsMap.containsKey(serverMod.id())) goto lblAdd;
            repl.add(new VarInsnNode(Opcodes.ALOAD, mapVar));
            repl.add(new VarInsnNode(Opcodes.ALOAD, modVar));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_OWNER, "id", "()Ljava/lang/String;", false));
            repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            repl.add(new JumpInsnNode(Opcodes.IFEQ, lblAdd));
            // if (Objects.equals(clientVer, serverMod.version())) goto lblCont;
            repl.add(new VarInsnNode(Opcodes.ALOAD, verVar));
            repl.add(new VarInsnNode(Opcodes.ALOAD, modVar));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_OWNER, "version", "()Ljava/lang/String;", false));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            repl.add(new JumpInsnNode(Opcodes.IFNE, lblCont));

            target.instructions.insertBefore(seqStart, repl);
            AbstractInsnNode cur = seqStart;
            while (cur != null) {
                AbstractInsnNode nxt = cur.getNext();
                if (cur.getOpcode() >= 0) {
                    target.instructions.remove(cur);
                }
                if (cur == seqEnd) break;
                cur = nxt;
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED SeedSharing.onClientMods");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="sg_nullver_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchSeedGenNullModVersion.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSeedGenNullModVersion", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
