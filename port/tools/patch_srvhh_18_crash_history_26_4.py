#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for historical server crash/error bugs.

Forensic audit of all 32 historical crash-reports and 75 server logs (2026-12-19 to 2026-12-28)
identified 3 unfixed bytecode defects still present in v1.0.42:

1. IceAndFire-Suite-26.4.jar — dev/vladeezyy/iceandfire/neoforge/NeoForgeTransfer:
   - Live crash (JadeErrorOutput.txt + 2026-12-26-8.log.gz 20:54:19):
     ClassCastException: NeoForgeTransfer$Items cannot be cast to java.lang.ref.WeakReference
     at NeoForgeTransfer.oalgo$getAdapter -> NeoForgeTransfer.toNeo:32
   - Root cause: patch_swarm_v25_30_26_4.py mutated InsnList via set(in, ...) during an
     in.getNext() loop, terminating the loop after replacing Map.get and leaving the raw
     ADAPTERS.put(h, items) unpatched.
   - Fix: replace Map.put in toNeo with INVOKESTATIC oalgo$putAdapter and harden
     oalgo$getAdapter with an instanceof WeakReference check so non-WeakReference entries
     never throw ClassCastException.

2. IceAndFire-Suite-26.4.jar — com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforgeInput:
   - Same InsnList.set(in, ...) loop-truncation bug in patch_swarm_v25_30_26_4.py left 5
     GETFIELD core reads unguarded across onHitWithFlame, tick, isAssembled, and getItemHandler.
   - Fix: collect all remaining GETFIELD core reads in the 5 target methods and replace each
     with INVOKESTATIC oalgo$liveCore(TileEntityDragonforgeInput)TileEntityDragonforge.

3. BetterCombat-Suite-26.4.jar — net/bettercombat/network/ServerNetwork:
   - Recurring ERROR spam on player death (2026-12-26-1.log.gz 22:06:26, 23:10:14):
     late C2S_AttackRequest arriving while player is dead/respawning (empty hand or
     gravestone:obituary) logs 5 ERROR lines in handleAttackRequest.
   - Fix: replace CombatFlags.isAttackDisabled(Player) in handleAttackRequest with
     oalgo$isAttackDisabledOrDead(Player), returning true when player == null || !isAlive()
     || isDeadOrDying().

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS, CheckClassAdapter,
BasicVerifier, deterministic JAR rewriting (preserving ZIP_STORED), and atomic replacement.

Usage:
    python port/tools/patch_srvhh_18_crash_history_26_4.py --check <mods_dir_or_jar>...
    python port/tools/patch_srvhh_18_crash_history_26_4.py --apply <mods_dir_or_jar>...
"""
from __future__ import annotations

import argparse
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

ICE_JAR = "IceAndFire-Suite-26.4.jar"
BC_JAR = "BetterCombat-Suite-26.4.jar"

ICE_NFT_CLASS = "dev/vladeezyy/iceandfire/neoforge/NeoForgeTransfer.class"
ICE_DFIN_CLASS = "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforgeInput.class"
BC_NET_CLASS = "net/bettercombat/network/ServerNetwork.class"

TARGETS = {
    ICE_JAR: (ICE_NFT_CLASS, ICE_DFIN_CLASS),
    BC_JAR: (BC_NET_CLASS,),
}

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSrvhh18CrashHistory {
    private static final String MARKER = "oalgo$srvhh18";

    private static final String ICE_NFT = "dev/vladeezyy/iceandfire/neoforge/NeoForgeTransfer";
    private static final String ICE_DFIN = "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforgeInput";
    private static final String ICE_DF = "com/github/alexthe666/iceandfire/entity/tile/TileEntityDragonforge";
    private static final String BC_NET = "net/bettercombat/network/ServerNetwork";

    private static final String TO_NEO_DESC =
        "(Ldev/vladeezyy/iceandfire/platform/transfer/ItemHandler;)Lnet/neoforged/neoforge/transfer/ResourceHandler;";
    private static final String LIVE_CORE_DESC = "(L" + ICE_DFIN + ";)L" + ICE_DF + ";";
    private static final String BC_ATTACK_DESC =
        "(Lnet/bettercombat/network/Packets$C2S_AttackRequest;"
        + "Lnet/minecraft/server/MinecraftServer;"
        + "Lnet/minecraft/server/level/ServerPlayer;"
        + "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;)V";
    private static final String PLAYER_BOOL_DESC = "(Lnet/minecraft/world/entity/player/Player;)Z";

    private static final Set<String> DFIN_TARGETS = Set.of(
        "onHitWithFlame", "isAssembled", "getItemHandler", "getCore", "tick"
    );

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException("Usage: <mode> <entry> <inClass> <outClass>");
        }
        String mode = args[0];
        String entry = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        if (hasMarker(cn)) {
            System.out.println("ALREADY_PATCHED " + entry);
            if ("apply".equals(mode)) {
                Files.write(outPath, raw);
            }
            System.exit(0);
        }

        if ("check".equals(mode)) {
            System.out.println("NEEDS_PATCH " + entry);
            System.exit(10);
        }

        int changes;
        if ((ICE_NFT + ".class").equals(entry)) {
            changes = patchNeoForgeTransfer(cn);
        } else if ((ICE_DFIN + ".class").equals(entry)) {
            changes = patchDragonforgeInput(cn);
        } else if ((BC_NET + ".class").equals(entry)) {
            changes = patchBetterCombatServerNetwork(cn);
        } else {
            throw new IllegalArgumentException("Unsupported entry: " + entry);
        }

        if (changes <= 0) {
            throw new IllegalStateException("Expected patch sites not found in " + entry);
        }
        addMarker(cn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] outBytes = cw.toByteArray();

        verifyBytecode(outBytes, entry);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + entry + " sites=" + changes);
    }

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static int patchNeoForgeTransfer(ClassNode cn) {
        MethodNode toNeo = findMethod(cn, "toNeo", TO_NEO_DESC);
        if (toNeo == null) throw new IllegalStateException("NeoForgeTransfer.toNeo not found");

        List<MethodInsnNode> toReplaceGet = new ArrayList<>();
        List<MethodInsnNode> toReplacePut = new ArrayList<>();
        for (AbstractInsnNode in = toNeo.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/Map".equals(mi.owner)) {
                if ("get".equals(mi.name) && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    toReplaceGet.add(mi);
                } else if ("put".equals(mi.name)
                        && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    toReplacePut.add(mi);
                }
            }
        }
        int changes = 0;
        for (MethodInsnNode mi : toReplaceGet) {
            toNeo.instructions.set(mi, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$getAdapter",
                "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;", false));
            changes++;
        }
        for (MethodInsnNode mi : toReplacePut) {
            toNeo.instructions.set(mi, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, "oalgo$putAdapter",
                "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            changes++;
        }

        // Ensure oalgo$putAdapter exists.
        if (findMethod(cn, "oalgo$putAdapter",
                "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;") == null) {
            MethodNode p = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$putAdapter",
                "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                null, null);
            p.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            p.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            p.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
            p.instructions.add(new InsnNode(Opcodes.DUP));
            p.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            p.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
            p.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            p.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(p);
            changes++;
        }

        // Harden oalgo$getAdapter with instanceof WeakReference guard so raw entries never throw CCE.
        MethodNode g = findMethod(cn, "oalgo$getAdapter",
            "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;");
        if (g == null) {
            g = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getAdapter",
                "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;",
                null, null);
            cn.methods.add(g);
        } else {
            g.instructions.clear();
            g.tryCatchBlocks.clear();
            if (g.localVariables != null) g.localVariables.clear();
        }
        LabelNode notRef = new LabelNode();
        g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        g.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/ref/WeakReference"));
        g.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notRef));
        g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
        g.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        g.instructions.add(new InsnNode(Opcodes.ARETURN));
        g.instructions.add(notRef);
        g.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
        g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        g.instructions.add(new InsnNode(Opcodes.ARETURN));
        changes++;

        if (toReplacePut.isEmpty()) {
            // Confirm oalgo$putAdapter is already called in toNeo if nothing replaced.
            boolean hasPutAdapterCall = false;
            for (AbstractInsnNode in = toNeo.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && cn.name.equals(mi.owner)
                        && "oalgo$putAdapter".equals(mi.name)) {
                    hasPutAdapterCall = true;
                    break;
                }
            }
            if (!hasPutAdapterCall) {
                throw new IllegalStateException("Neither Map.put nor oalgo$putAdapter call found in NeoForgeTransfer.toNeo");
            }
        }
        return changes;
    }

    private static int patchDragonforgeInput(ClassNode cn) {
        if (findMethod(cn, "oalgo$liveCore", LIVE_CORE_DESC) == null) {
            throw new IllegalStateException("TileEntityDragonforgeInput.oalgo$liveCore not found");
        }
        String dfDesc = "L" + ICE_DF + ";";
        int changes = 0;
        for (MethodNode mn : cn.methods) {
            if (!DFIN_TARGETS.contains(mn.name) || mn.instructions == null) continue;
            List<FieldInsnNode> toReplace = new ArrayList<>();
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner)
                        && "core".equals(fi.name)
                        && dfDesc.equals(fi.desc)) {
                    toReplace.add(fi);
                }
            }
            for (FieldInsnNode fi : toReplace) {
                mn.instructions.set(fi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$liveCore", LIVE_CORE_DESC, false));
                changes++;
            }
        }
        return changes;
    }

    private static int patchBetterCombatServerNetwork(ClassNode cn) {
        MethodNode mn = findMethod(cn, "handleAttackRequest", BC_ATTACK_DESC);
        if (mn == null) throw new IllegalStateException("ServerNetwork.handleAttackRequest not found");

        List<MethodInsnNode> toReplace = new ArrayList<>();
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "net/bettercombat/api/CombatFlags".equals(mi.owner)
                    && "isAttackDisabled".equals(mi.name)
                    && PLAYER_BOOL_DESC.equals(mi.desc)) {
                toReplace.add(mi);
            }
        }
        if (toReplace.size() != 1) {
            throw new IllegalStateException(
                "Expected 1 CombatFlags.isAttackDisabled call in handleAttackRequest, found " + toReplace.size());
        }
        mn.instructions.set(toReplace.get(0), new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$isAttackDisabledOrDead", PLAYER_BOOL_DESC, false));

        if (findMethod(cn, "oalgo$isAttackDisabledOrDead", PLAYER_BOOL_DESC) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isAttackDisabledOrDead", PLAYER_BOOL_DESC, null, null);
            LabelNode retTrue = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isAlive", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isDeadOrDying", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/bettercombat/api/CombatFlags",
                "isAttackDisabled", PLAYER_BOOL_DESC, false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(retTrue);
            h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        return 1;
    }

    private static void verifyBytecode(byte[] classBytes, String entry) throws Exception {
        ClassNode verifyNode = new ClassNode();
        new ClassReader(classBytes).accept(new CheckClassAdapter(verifyNode, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : verifyNode.methods) {
            if (m.instructions != null && m.instructions.size() > 0) {
                analyzer.analyze(verifyNode.name, m);
            }
        }
        if (verifyNode.methods.isEmpty()) {
            throw new IllegalStateException("Empty methods after patch: " + entry);
        }
    }
}
"""


def _resolve_targets(paths: list[str]) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGETS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file() and p.name in TARGETS:
            found[p.name] = p
    return found


def _compile_patcher(tmp_dir: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    src = tmp_dir / "PatchSrvhh18CrashHistory.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-cp", cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{tmp_dir};{cp}" if sys.platform == "win32" else f"{tmp_dir}:{cp}"


def process_jar(jar_path: Path, apply_mode: bool, java: str, cp: str, tmp_dir: Path) -> int:
    entries = TARGETS[jar_path.name]
    replacements: dict[str, bytes] = {}
    needs_patch = False

    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for entry in entries:
            if entry not in names:
                print(f"[ERROR] {jar_path.name}: missing expected entry {entry}", file=sys.stderr)
                return 2
            in_cls = tmp_dir / (entry.replace("/", "_") + ".in")
            out_cls = tmp_dir / (entry.replace("/", "_") + ".out")
            in_cls.write_bytes(zin.read(entry))
            mode = "apply" if apply_mode else "check"
            proc = subprocess.run(
                [java, "-Xverify:all", "-cp", cp, "PatchSrvhh18CrashHistory", mode, entry, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
                check=False,
            )
            msg = (proc.stdout + proc.stderr).strip()
            if proc.returncode == 10:
                needs_patch = True
                print(f"[{jar_path.name}] {msg}")
            elif proc.returncode != 0:
                print(f"[ERROR] {jar_path.name} ({entry}): rc={proc.returncode} {msg}", file=sys.stderr)
                return 2
            else:
                print(f"[{jar_path.name}] {msg}")
                if apply_mode and msg.startswith("PATCHED "):
                    replacements[entry] = out_cls.read_bytes()

    if not apply_mode:
        return 1 if needs_patch else 0

    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"[{jar_path.name}] WROTE {len(replacements)} class(es); testzip()=OK")
    else:
        print(f"[{jar_path.name}] NO-OP (already patched)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OW2 ASM patcher for historical server crash/error bugs")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Check whether target JARs need patching")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically to target JARs")
    ap.add_argument("paths", nargs="+", help="Mods directory or explicit target JAR path(s)")
    args = ap.parse_args(argv)

    targets = _resolve_targets(args.paths)
    if not targets:
        print(f"[ERROR] No target JARs found in: {args.paths} (expected any of {sorted(TARGETS)})", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="srvhh18_") as td:
        tmp_dir = Path(td)
        java, cp = _compile_patcher(tmp_dir)
        rc = 0
        for name in sorted(targets):
            sub_rc = process_jar(targets[name], args.apply, java, cp, tmp_dir)
            if sub_rc == 2:
                return 2
            if sub_rc > rc:
                rc = sub_rc
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
