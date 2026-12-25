#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for BOMD-Suite-26.4.jar (Wave 4 Slice 16).

Fixes proven runtime bugs missed in Wave 3:
  1. `SoulStarItem.use(Level, Player, InteractionHand)InteractionResult`:
     - Fixes missing parentheses in pitch calculation:
       `0.4F / level.getRandom().nextFloat() * 0.4F + 0.8F` (div-by-zero -> Infinity pitch,
       screeching > 2.0F pitch on ~13.3% of uses) ->
       `0.4F / (level.getRandom().nextFloat() * 0.4F + 0.8F)` (matches vanilla `EnderEyeItem`).
     - Checks the boolean returned by `level.addFreshEntity(soulStar)`: if `false`, returns
       `InteractionResult.FAIL` before playing sound, shrinking the item, awarding stat, or swinging
       the hand (prevents item loss if entity spawn is canceled).
  2. `SoulStarItem.useOn(UseOnContext)InteractionResult`:
     - Returns `InteractionResult.SUCCESS` instead of `InteractionResult.PASS` after
       `serverSoulStarPlace` succeeds on the server (matching the client branch and preventing
       offhand/block fall-through after consuming the Soul Star).
  3. `NeoForgeNetworkHandler.sendToServer(Object, boolean)V` (`cerbons_api`):
     - Null-guards `Minecraft.getInstance().getConnection()` before calling `.hasChannel(...)` and
       `.send(...)`, preventing `NullPointerException` during disconnect/world unload.

No ClassWriter.COMPUTE_FRAMES is used anywhere: uses ClassReader.EXPAND_FRAMES +
ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes.

Usage:
  python port/tools/patch_swarm_w4_bomd_26_4.py --check [--jar PATH]
  python port/tools/patch_swarm_w4_bomd_26_4.py --apply [--jar PATH]
  python port/tools/patch_swarm_w4_bomd_26_4.py --self-test [--jar PATH]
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\BOMD-Suite-26.4.jar")

SOUL_STAR_CLS = "com/cerbon/bosses_of_mass_destruction/item/custom/SoulStarItem.class"
NET_HANDLER_CLS = "com/cerbon/cerbons_api/neoforge/network/NeoForgeNetworkHandler.class"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Bomd {
    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static boolean isLdcFloat(AbstractInsnNode n, float val) {
        return n instanceof LdcInsnNode l && l.cst instanceof Float f && Float.compare(f, val) == 0;
    }

    static String patchSoulStar(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean pitchFixed = false, pitchAlready = false;
        boolean spawnFixed = false, spawnAlready = false;
        boolean useOnFixed = false, useOnAlready = false;

        for (MethodNode m : cn.methods) {
            if (m.name.equals("use") && m.desc.equals("(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;")) {
                java.util.List<AbstractInsnNode> real = new java.util.ArrayList<>();
                for (AbstractInsnNode n : m.instructions.toArray()) {
                    if (n.getOpcode() >= 0) real.add(n);
                }
                AbstractInsnNode[] insns = real.toArray(new AbstractInsnNode[0]);
                // 1a. Pitch bug: ldc 0.4f, aload 1, getRandom, nextFloat, fdiv, ldc 0.4f, fmul, ldc 0.8f, fadd
                for (int i = 0; i + 8 < insns.length; i++) {
                    if (isLdcFloat(insns[i], 0.4f)
                        && insns[i + 1] instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                        && insns[i + 2] instanceof MethodInsnNode m2 && m2.name.equals("getRandom")
                        && insns[i + 3] instanceof MethodInsnNode m3 && m3.name.equals("nextFloat")
                        && insns[i + 4].getOpcode() == Opcodes.FDIV
                        && isLdcFloat(insns[i + 5], 0.4f)
                        && insns[i + 6].getOpcode() == Opcodes.FMUL
                        && isLdcFloat(insns[i + 7], 0.8f)
                        && insns[i + 8].getOpcode() == Opcodes.FADD) {
                        pitchFixed = true;
                        if (!checkOnly) {
                            m.instructions.remove(insns[i + 4]); // remove early fdiv
                            m.instructions.insert(insns[i + 8], new InsnNode(Opcodes.FDIV)); // place fdiv after (rand * 0.4f + 0.8f)
                        }
                    } else if (isLdcFloat(insns[i], 0.4f)
                        && insns[i + 1] instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                        && insns[i + 2] instanceof MethodInsnNode m2 && m2.name.equals("getRandom")
                        && insns[i + 3] instanceof MethodInsnNode m3 && m3.name.equals("nextFloat")
                        && isLdcFloat(insns[i + 4], 0.4f)
                        && insns[i + 5].getOpcode() == Opcodes.FMUL
                        && isLdcFloat(insns[i + 6], 0.8f)
                        && insns[i + 7].getOpcode() == Opcodes.FADD
                        && insns[i + 8].getOpcode() == Opcodes.FDIV) {
                        pitchAlready = true;
                    }
                }
                // 1b. addFreshEntity(...)Z followed by POP -> if (!added) return InteractionResult.FAIL
                for (int i = 0; i + 1 < insns.length; i++) {
                    if (insns[i] instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/world/level/Level")
                        && mi.name.equals("addFreshEntity")
                        && mi.desc.equals("(Lnet/minecraft/world/entity/Entity;)Z")) {
                        if (insns[i + 1].getOpcode() == Opcodes.POP) {
                            spawnFixed = true;
                            if (!checkOnly) {
                                LabelNode okLbl = new LabelNode();
                                InsnList guard = new InsnList();
                                guard.add(new JumpInsnNode(Opcodes.IFNE, okLbl));
                                guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult", "FAIL", "Lnet/minecraft/world/InteractionResult$Fail;"));
                                guard.add(new InsnNode(Opcodes.ARETURN));
                                guard.add(okLbl);
                                guard.add(new FrameNode(
                                    Opcodes.F_NEW,
                                    9,
                                    new Object[]{
                                        "com/cerbon/bosses_of_mass_destruction/item/custom/SoulStarItem",
                                        "net/minecraft/world/level/Level",
                                        "net/minecraft/world/entity/player/Player",
                                        "net/minecraft/world/InteractionHand",
                                        "net/minecraft/world/item/ItemStack",
                                        "net/minecraft/world/phys/BlockHitResult",
                                        "net/minecraft/server/level/ServerLevel",
                                        "net/minecraft/core/BlockPos",
                                        "com/cerbon/bosses_of_mass_destruction/item/custom/SoulStarEntity"
                                    },
                                    0,
                                    new Object[]{}
                                ));
                                m.instructions.insert(insns[i], guard);
                                m.instructions.remove(insns[i + 1]);
                            }
                        } else if (insns[i + 1] instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                            spawnAlready = true;
                        }
                    }
                }
            } else if (m.name.equals("useOn") && m.desc.equals("(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;")) {
                java.util.List<AbstractInsnNode> real = new java.util.ArrayList<>();
                for (AbstractInsnNode n : m.instructions.toArray()) {
                    if (n.getOpcode() >= 0) real.add(n);
                }
                AbstractInsnNode[] insns = real.toArray(new AbstractInsnNode[0]);
                for (int i = 0; i + 2 < insns.length; i++) {
                    if (insns[i] instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/world/level/Level")
                        && mi.name.equals("playSound")
                        && insns[i + 1] instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("net/minecraft/world/InteractionResult")
                        && insns[i + 2].getOpcode() == Opcodes.ARETURN) {
                        if (fi.name.equals("PASS")) {
                            useOnFixed = true;
                            if (!checkOnly) {
                                fi.name = "SUCCESS";
                                fi.desc = "Lnet/minecraft/world/InteractionResult$Success;";
                            }
                        } else if (fi.name.equals("SUCCESS")) {
                            useOnAlready = true;
                        }
                    }
                }
            }
        }

        if (!pitchFixed && !pitchAlready) throw new IllegalStateException("Pitch pattern not found in SoulStarItem.use");
        if (!spawnFixed && !spawnAlready) throw new IllegalStateException("addFreshEntity pattern not found in SoulStarItem.use");
        if (!useOnFixed && !useOnAlready) throw new IllegalStateException("playSound/PASS pattern not found in SoulStarItem.useOn");
        if (!pitchFixed && !spawnFixed && !useOnFixed) return "ALREADY_PATCHED";
        if (checkOnly) return "PENDING";
        Files.write(out, writeClass(cn));
        return "PATCHED";
    }

    static String patchNetHandler(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("sendToServer") || !m.desc.equals("(Ljava/lang/Object;Z)V")) continue;
            // Already patched? Check for oalgo$safeSendToServer or IFNULL right after getConnection
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i + 1 < insns.length; i++) {
                if (insns[i] instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/client/Minecraft")
                    && mi.name.equals("getConnection")
                    && insns[i + 1].getOpcode() == Opcodes.ASTORE) {
                    return "ALREADY_PATCHED";
                }
            }
            if (checkOnly) return "PENDING";
            // Rebuild sendToServer cleanly with explicit F_NEW frames (method is only 89 bytes)
            m.instructions.clear();
            m.localVariables.clear();
            m.tryCatchBlocks.clear();
            LabelNode missingLbl = new LabelNode();
            LabelNode sendLbl = new LabelNode();
            LabelNode retLbl = new LabelNode();

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/cerbon/cerbons_api/neoforge/network/NeoForgeNetworkHandler", "PACKET_MAP", "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/cerbon/cerbons_api/api/network/data/PacketContainer"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, missingLbl));

            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getConnection", "()Lnet/minecraft/client/multiplayer/ClientPacketListener;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));

            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, sendLbl));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/cerbon/cerbons_api/api/network/data/PacketContainer", "getType", "()Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientPacketListener", "hasChannel", "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));

            m.instructions.add(sendLbl);
            m.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                5,
                new Object[]{
                    "com/cerbon/cerbons_api/neoforge/network/NeoForgeNetworkHandler",
                    "java/lang/Object",
                    Opcodes.INTEGER,
                    "com/cerbon/cerbons_api/api/network/data/PacketContainer",
                    "net/minecraft/client/multiplayer/ClientPacketListener"
                },
                0,
                new Object[]{}
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/network/protocol/common/ServerboundCustomPayloadPacket"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/cerbon/cerbons_api/api/network/data/CommonPacketWrapper"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/cerbon/cerbons_api/api/network/data/CommonPacketWrapper", "<init>", "(Lcom/cerbon/cerbons_api/api/network/data/PacketContainer;Ljava/lang/Object;)V", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/network/protocol/common/ServerboundCustomPayloadPacket", "<init>", "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientPacketListener", "send", "(Lnet/minecraft/network/protocol/Packet;)V", false));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

            m.instructions.add(missingLbl);
            m.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                4,
                new Object[]{
                    "com/cerbon/cerbons_api/neoforge/network/NeoForgeNetworkHandler",
                    "java/lang/Object",
                    Opcodes.INTEGER,
                    "com/cerbon/cerbons_api/api/network/data/PacketContainer"
                },
                0,
                new Object[]{}
            ));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/cerbon/cerbons_api/api/network/exceptions/RegistrationException"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
            m.instructions.add(new InvokeDynamicInsnNode(
                "makeConcatWithConstants",
                "(Ljava/lang/String;)Ljava/lang/String;",
                new Handle(
                    Opcodes.H_INVOKESTATIC,
                    "java/lang/invoke/StringConcatFactory",
                    "makeConcatWithConstants",
                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;",
                    false
                ),
                "Unregistered packet: \u0001"
            ));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/cerbon/cerbons_api/api/network/exceptions/RegistrationException", "<init>", "(Ljava/lang/String;)V", false));
            m.instructions.add(new InsnNode(Opcodes.ATHROW));

            m.instructions.add(retLbl);
            m.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                4,
                new Object[]{
                    "com/cerbon/cerbons_api/neoforge/network/NeoForgeNetworkHandler",
                    "java/lang/Object",
                    Opcodes.INTEGER,
                    "com/cerbon/cerbons_api/api/network/data/PacketContainer"
                },
                0,
                new Object[]{}
            ));
            m.instructions.add(new InsnNode(Opcodes.RETURN));

            Files.write(out, writeClass(cn));
            return "PATCHED";
        }
        throw new IllegalStateException("NeoForgeNetworkHandler.sendToServer not found");
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path dir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        String r1 = patchSoulStar(dir.resolve("soulstar.class"), outDir.resolve("soulstar.class"), checkOnly);
        String r2 = patchNetHandler(dir.resolve("nethandler.class"), outDir.resolve("nethandler.class"), checkOnly);
        System.out.println("  SoulStarItem: " + r1);
        System.out.println("  NeoForgeNetworkHandler: " + r2);
        if (checkOnly && (r1.equals("PENDING") || r2.equals("PENDING"))) {
            System.exit(1);
        }
    }
}
"""

FILE_MAP = {
    "soulstar.class": SOUL_STAR_CLS,
    "nethandler.class": NET_HANDLER_CLS,
}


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
    with tempfile.TemporaryDirectory(prefix="w4_bomd_") as td:
        tmp = Path(td)
        src = tmp / "PatchW4Bomd.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as z:
            for fname, entry in FILE_MAP.items():
                (in_dir / fname).write_bytes(z.read(entry))
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        mode = "--check" if check_only else "--apply"
        r = subprocess.run([java, "-cp", f"{tmp}{sep}{asm_cp}", "PatchW4Bomd", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
        updates: dict[str, bytes] = {}
        if not check_only:
            for fname, entry in FILE_MAP.items():
                p = out_dir / fname
                if p.exists():
                    updates[entry] = p.read_bytes()
        return r.returncode, (r.stdout + r.stderr).strip(), updates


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
    with tempfile.TemporaryDirectory(prefix="w4_bomd_st_") as td:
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
                    orig_ss = zorig.read(SOUL_STAR_CLS)
                for zi in zin.infolist():
                    data = orig_ss if zi.filename == SOUL_STAR_CLS else zin.read(zi.filename)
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
