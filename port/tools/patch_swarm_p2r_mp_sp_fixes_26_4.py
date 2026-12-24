#!/usr/bin/env python3
"""Swarm Phase 2r MP->SP switch crash & shutdown NPE ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing 4 bugs reproduced
during a multiplayer -> singleplayer transition on Minecraft 26.4 / NeoForge:

1. `JustEnoughResources-NeoForge-26.4-1.10.1.local.jar`
   - `jeresources/jei/JEIConfig.resetCategories()V`:
     Called JEI's `IRecipeManager.unhideRecipeCategory` directly from the
     `ModConfigEvent` handler (`jeresources/config/Settings`), which can run
     on `Server thread` during MP -> SP switches and crashes with
     `IllegalStateException: A JEI API method is being called by another mod
     from the wrong thread`.
   - Moves the loop body to `oalgo$resetCategoriesNow()V` and replaces
     `resetCategories()V` so it returns early when `jeiRuntime == null`
     (keeping headless dedicated servers from loading `Minecraft`), and
     otherwise dispatches onto `Minecraft.getInstance().execute(...)` when
     called off the client thread.
2. `Mekanism-Suite-26.4.jar`
   - `mekanism/common/base/PlayerState.clearPlayer(UUID, Player)`:
     Inverted null check (`if (clientPlayer != null)`) before
     `PacketDistributor.sendToAllPlayers(new PacketResetPlayerClient(uuid))`
     caused clients handling `PacketResetPlayerClient` (`clientPlayer != null`)
     to attempt sending a clientbound payload (`NullPointerException: Cannot
     send clientbound payloads on the client`) and prevented servers
     (`clientPlayer == null`) from broadcasting player resets.
   - Flips the branch opcode from `IFNULL` to `IFNONNULL`.
3. `ftb-quests-neoforge-2604.0.10.jar`
   - `dev/ftb/mods/ftbquests/quest/ServerQuestFile.shutdown()V`:
     Called `getInstance()` (`Objects.requireNonNull(INSTANCE)`) during server
     shutdown even if startup aborted before `ServerQuestFile` initialized.
   - Reads `INSTANCE` directly and returns immediately when `null`.
4. `alternate_current-mc26.4-1.9.0.jar`
   - `alternate/current/mixin/MinecraftServerMixin.alternate_current$save`:
     Dereferenced `((MinecraftServer)(Object)this).overworld()` without a
     null check during aborted `initServer` -> `saveAllChunks`.
   - Returns immediately when `overworld == null`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
explicit `F_NEW` frames, `CheckClassAdapter(..., true)`), `ZIP_DEFLATED`
level 6 preserving `ZipEntry.STORED` + exact CRC32 + size on existing
`STORED` entries and directories, verifies 0 duplicate ZIP entries + full
CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2r_mp_sp_fixes_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2r_mp_sp_fixes_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic

JER_JAR = "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar"
MEK_JAR = "Mekanism-Suite-26.4.jar"
FTBQ_JAR = "ftb-quests-neoforge-2604.0.10.jar"
ALTC_JAR = "alternate_current-mc26.4-1.9.0.jar"

ALL_JARS: tuple[str, ...] = (
    JER_JAR,
    MEK_JAR,
    FTBQ_JAR,
    ALTC_JAR,
)

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class PatchP2rMpSpFixes {
    private static final String JER_CLS = "jeresources/jei/JEIConfig";
    private static final String JER_HELPER = "oalgo$resetCategoriesNow";
    private static final String MEK_CLS = "mekanism/common/base/PlayerState";
    private static final String FTBQ_CLS = "dev/ftb/mods/ftbquests/quest/ServerQuestFile";
    private static final String ALTC_CLS = "alternate/current/mixin/MinecraftServerMixin";

    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String JEI_RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    private static final String LMF = "java/lang/invoke/LambdaMetafactory";
    private static final String LMF_DESC =
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;"
        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;"
        + "Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
        + "Ljava/lang/invoke/CallSite;";
    private static final String PKT_DIST = "net/neoforged/neoforge/network/PacketDistributor";
    private static final String RESET_PKT =
        "mekanism/common/network/to_client/player_data/PacketResetPlayerClient";
    private static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";

    private static ClassNode readClass(byte[] data) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndCheck(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cn.accept(cca);
        byte[] out = cw.toByteArray();
        // Run BasicVerifier structural check on every method without requiring external MC/JEI classes
        ClassNode verifyNode = readClass(out);
        for (MethodNode mn : verifyNode.methods) {
            try {
                new org.objectweb.asm.tree.analysis.Analyzer<>(
                    new org.objectweb.asm.tree.analysis.BasicVerifier()
                ).analyze(verifyNode.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                    "ASM BasicVerifier failed for " + verifyNode.name + "." + mn.name + mn.desc + ": " + ex.getMessage(),
                    ex
                );
            }
        }
        return out;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static void patchJer(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = readClass(raw);
        MethodNode helper = findMethod(cn, JER_HELPER, "()V");
        MethodNode reset = findMethod(cn, "resetCategories", "()V");
        if (reset == null) {
            throw new IllegalStateException("Missing JEIConfig.resetCategories()V");
        }
        if (helper != null) {
            boolean callsExec = false;
            boolean callsHelper = false;
            for (AbstractInsnNode insn = reset.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.owner.equals(MINECRAFT) && mi.name.equals("execute")
                            && mi.desc.equals("(Ljava/lang/Runnable;)V")) {
                        callsExec = true;
                    }
                    if (mi.owner.equals(JER_CLS) && mi.name.equals(JER_HELPER) && mi.desc.equals("()V")) {
                        callsHelper = true;
                    }
                }
            }
            if (!callsExec || !callsHelper) {
                throw new IllegalStateException("JEIConfig partial patch state");
            }
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH JEIConfig.resetCategories()V missing client-thread dispatch");
            System.exit(2);
        }

        // Verify original shape touches jeiRuntime and unhideRecipeCategory
        boolean sawRuntime = false;
        boolean sawUnhide = false;
        for (AbstractInsnNode insn = reset.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(JER_CLS) && fi.name.equals("jeiRuntime")
                    && fi.desc.equals("L" + JEI_RUNTIME + ";")) {
                sawRuntime = true;
            }
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("mezz/jei/api/recipe/IRecipeManager")
                    && mi.name.equals("unhideRecipeCategory")) {
                sawUnhide = true;
            }
        }
        if (!sawRuntime || !sawUnhide) {
            throw new IllegalStateException("Unexpected JEIConfig.resetCategories()V bytecode shape");
        }

        // Move original body into private static oalgo$resetCategoriesNow()V
        MethodNode moved = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            JER_HELPER, "()V", null, null
        );
        moved.instructions = reset.instructions;
        moved.tryCatchBlocks = reset.tryCatchBlocks;
        moved.localVariables = reset.localVariables;
        moved.maxStack = reset.maxStack;
        moved.maxLocals = reset.maxLocals;
        cn.methods.add(moved);

        // Replace resetCategories()V with null-guard + client-thread dispatch
        InsnList il = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lHaveRuntime = new LabelNode();
        LabelNode lRunNow = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JER_CLS, "jeiRuntime", "L" + JEI_RUNTIME + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveRuntime));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lHaveRuntime);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRunNow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRunNow));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, LMF, "metafactory", LMF_DESC, false);
        Handle target = new Handle(Opcodes.H_INVOKESTATIC, JER_CLS, JER_HELPER, "()V", false);
        il.add(new InvokeDynamicInsnNode(
            "run", "()Ljava/lang/Runnable;", bsm,
            Type.getType("()V"), target, Type.getType("()V")
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "execute", "(Ljava/lang/Runnable;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lRunNow);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { MINECRAFT }, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JER_CLS, JER_HELPER, "()V", false));
        il.add(lRet);
        il.add(new InsnNode(Opcodes.RETURN));

        reset.instructions = il;
        reset.tryCatchBlocks = new ArrayList<>();
        reset.localVariables = new ArrayList<>();
        reset.maxStack = 2;
        reset.maxLocals = 1;

        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED JEIConfig.resetCategories()V -> dispatch to Minecraft.execute when off-thread");
    }

    private static void patchMekanism(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = readClass(raw);
        MethodNode m = findMethod(cn, "clearPlayer", "(Ljava/util/UUID;Lnet/minecraft/world/entity/player/Player;)V");
        if (m == null) {
            throw new IllegalStateException("Missing PlayerState.clearPlayer(UUID, Player)V");
        }

        JumpInsnNode targetJump = null;
        int hits = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2) {
                AbstractInsnNode next = nextReal(vi.getNext());
                if (next instanceof JumpInsnNode ji
                        && (ji.getOpcode() == Opcodes.IFNULL || ji.getOpcode() == Opcodes.IFNONNULL)) {
                    AbstractInsnNode after = nextReal(ji.getNext());
                    if (after instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                            && ti.desc.equals(RESET_PKT)) {
                        targetJump = ji;
                        hits++;
                    }
                }
            }
        }
        if (hits != 1 || targetJump == null) {
            throw new IllegalStateException("Expected 1 guard before new PacketResetPlayerClient, found " + hits);
        }

        if (targetJump.getOpcode() == Opcodes.IFNONNULL) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH PlayerState.clearPlayer has inverted IFNULL before sendToAllPlayers");
            System.exit(2);
        }

        // Verify sendToAllPlayers follows this branch
        boolean sawSend = false;
        for (AbstractInsnNode insn = targetJump.getNext(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.owner.equals(PKT_DIST)
                    && mi.name.equals("sendToAllPlayers")) {
                sawSend = true;
                break;
            }
            if (insn == targetJump.label) {
                break;
            }
        }
        if (!sawSend) {
            throw new IllegalStateException("Did not find PacketDistributor.sendToAllPlayers in guarded block");
        }

        m.instructions.set(targetJump, new JumpInsnNode(Opcodes.IFNONNULL, targetJump.label));
        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED PlayerState.clearPlayer: flipped IFNULL -> IFNONNULL before sendToAllPlayers");
    }

    private static void patchFtbQuests(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = readClass(raw);
        MethodNode m = findMethod(cn, "shutdown", "()V");
        if (m == null) {
            throw new IllegalStateException("Missing ServerQuestFile.shutdown()V");
        }

        AbstractInsnNode first = nextReal(m.instructions.getFirst());
        if (first instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(FTBQ_CLS) && fi.name.equals("INSTANCE")
                && fi.desc.equals("L" + FTBQ_CLS + ";")) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH ServerQuestFile.shutdown()V calls getInstance() without null check");
            System.exit(2);
        }

        if (!(first instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals(FTBQ_CLS)
                && mi.name.equals("getInstance")
                && mi.desc.equals("()L" + FTBQ_CLS + ";"))) {
            throw new IllegalStateException("Unexpected ServerQuestFile.shutdown()V preamble: " + first);
        }

        InsnList guard = new InsnList();
        LabelNode lHave = new LabelNode();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, FTBQ_CLS, "INSTANCE", "L" + FTBQ_CLS + ";"));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lHave);
        guard.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 1, new Object[] { FTBQ_CLS }));

        m.instructions.insertBefore(mi, guard);
        m.instructions.remove(mi);

        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED ServerQuestFile.shutdown()V: return early when INSTANCE == null");
    }

    private static void patchAlternateCurrent(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = readClass(raw);
        MethodNode m = findMethod(
            cn,
            "alternate_current$save",
            "(ZZZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V"
        );
        if (m == null) {
            throw new IllegalStateException("Missing MinecraftServerMixin.alternate_current$save");
        }

        VarInsnNode storeNode = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(MC_SERVER) && mi.name.equals("overworld")
                    && mi.desc.equals("()L" + SERVER_LEVEL + ";")) {
                AbstractInsnNode next = insn.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    storeNode = vi;
                    break;
                }
            }
        }
        if (storeNode == null) {
            throw new IllegalStateException("Could not find overworld() ASTORE in alternate_current$save");
        }

        AbstractInsnNode after = nextReal(storeNode.getNext());
        if (after instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == storeNode.var) {
            AbstractInsnNode next2 = vi.getNext();
            if (next2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH alternate_current$save dereferences overworld without null check");
            System.exit(2);
        }

        InsnList guard = new InsnList();
        LabelNode lHave = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, storeNode.var));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lHave);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            6,
            new Object[] {
                ALTC_CLS,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                SERVER_LEVEL
            },
            0,
            new Object[0]
        ));

        m.instructions.insert(storeNode, guard);
        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED MinecraftServerMixin.alternate_current$save: return early when overworld == null");
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: PatchP2rMpSpFixes <check|apply> <jer|mek|ftbq|altc> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        switch (target) {
            case "jer" -> patchJer(checkOnly, inPath, outPath);
            case "mek" -> patchMekanism(checkOnly, inPath, outPath);
            case "ftbq" -> patchFtbQuests(checkOnly, inPath, outPath);
            case "altc" -> patchAlternateCurrent(checkOnly, inPath, outPath);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        }
    }
}
"""


def find_executable(env_var: str, candidates: tuple[str, ...], fallback_name: str) -> str:
    val = os.environ.get(env_var)
    if val and Path(val).is_file():
        return val
    for c in candidates:
        if Path(c).is_file():
            return c
    which = shutil.which(fallback_name)
    if which:
        return which
    raise FileNotFoundError(f"Could not find {fallback_name} (set {env_var})")


def find_asm_jars(asm_dir_arg: str | None) -> list[str]:
    roots: list[str] = []
    if asm_dir_arg:
        roots.append(asm_dir_arg)
    if os.environ.get("ASM_DIR"):
        roots.append(os.environ["ASM_DIR"])
    roots.extend(DEFAULT_ASM_ROOTS)

    wanted = ("asm", "asm-tree", "asm-util", "asm-analysis")
    for root_s in roots:
        root = Path(root_s)
        if not root.is_dir():
            continue
        found: list[str] = []
        for name in wanted:
            matches = sorted(root.glob(f"{name}/*/{name}-*.jar"))
            if not matches:
                matches = sorted(root.glob(f"{name}-*.jar"))
            if matches:
                found.append(str(matches[-1]))
        if len(found) == len(wanted):
            return found
    raise FileNotFoundError(
        "Could not locate OW2 ASM jars (asm, asm-tree, asm-util, asm-analysis). "
        "Pass --asm-dir <path>."
    )


def compile_helper(tmp_dir: Path, asm_jars: list[str]) -> tuple[str, str]:
    javac = find_executable("JAVAC", DEFAULT_JAVAC_CANDIDATES, "javac")
    java = find_executable("JAVA", DEFAULT_JAVA_CANDIDATES, "java")
    src = tmp_dir / "PatchP2rMpSpFixes.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    cls_dir = tmp_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(asm_jars)
    res = subprocess.run(
        [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(cls_dir), str(src)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            "Failed to compile PatchP2rMpSpFixes.java:\n"
            + res.stderr.decode("utf-8", errors="replace")
        )
    return java, os.pathsep.join([str(cls_dir), *asm_jars])


TARGETS: tuple[tuple[str, str, str], ...] = (
    ("jer", JER_JAR, "jeresources/jei/JEIConfig.class"),
    ("mek", MEK_JAR, "mekanism/common/base/PlayerState.class"),
    ("ftbq", FTBQ_JAR, "dev/ftb/mods/ftbquests/quest/ServerQuestFile.class"),
    ("altc", ALTC_JAR, "alternate/current/mixin/MinecraftServerMixin.class"),
)


def run(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    t0 = time.monotonic()
    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 1
    asm_jars = find_asm_jars(asm_dir)
    problems = 0
    with tempfile.TemporaryDirectory(prefix="oalgo_p2r_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        for key, jar_name, entry_name in TARGETS:
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                print(f"MISSING {jar_name}")
                problems += 1
                continue
            with zipfile.ZipFile(jar_path, "r") as zf:
                if entry_name not in zf.namelist():
                    print(f"MISSING_ENTRY {jar_name} :: {entry_name}")
                    problems += 1
                    continue
                raw = zf.read(entry_name)
            in_cls = tmp / f"{key}.in.class"
            out_cls = tmp / f"{key}.out.class"
            in_cls.write_bytes(raw)
            res = subprocess.run(
                [java, "-cp", cp, "PatchP2rMpSpFixes", mode, key, str(in_cls), str(out_cls)],
                capture_output=True,
            )
            stdout = res.stdout.decode("utf-8", errors="replace").strip()
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            if mode == "check":
                if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                    print(f"OK {jar_name} :: {entry_name}")
                else:
                    print(f"FAIL {jar_name} :: {entry_name} ({stdout or stderr or f'rc={res.returncode}'})")
                    problems += 1
            else:
                if res.returncode != 0:
                    print(f"ERROR {jar_name} :: {entry_name} ({stderr or stdout})")
                    return 1
                if stdout == "ALREADY_PATCHED":
                    print(f"ALREADY_PATCHED {jar_name} :: {entry_name}")
                else:
                    patched = out_cls.read_bytes()
                    rewrite_jar_atomic(jar_path, {entry_name: patched})
                    print(f"PATCHED {jar_name} :: {entry_name} ({stdout})")
    dt = time.monotonic() - t0
    if mode == "check":
        print(f"Checked {len(TARGETS)} jars: {problems} problem(s) ({dt:.2f}s).")
        return 0 if problems == 0 else 1
    print(f"Apply complete across {len(TARGETS)} jars ({dt:.2f}s).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2r MP->SP fixes (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patches to jars in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether jars in MODS_DIR are patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
