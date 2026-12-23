#!/usr/bin/env python3
"""Idempotent ASM patcher for Zero-Warn Track 5 across 4 suites (MC 26.4).

Targets (`--target`):
  1. `create` (`Create-Suite-26.4.jar`, both v5 & v4; preserves #284-#379):
     - `de/mrjulsen/mcdragonlib/network/NetworkPacketType$Receive.class` &
       `de/mrjulsen/mcdragonlib/network/NetworkPacketType$SendAndReceive.class`:
         * Enforce `Math.max(120L, cfgTimeout)` seconds on `CompletableFuture.orTimeout`
           so login packets (`createrailwaysnavigator:network / get_user_settings`)
           do not time out during heavy initial world-join / JEI loading.
         * Fix `lambda$send$0` timeout detection to unwrap `CompletionException` /
           `java.util.concurrent.TimeoutException` (not only Netty's `TimeoutException`)
           and log timeouts at `LOGGER.debug` instead of `LOGGER.error`, while keeping
           `LOGGER.error` for genuine non-timeout network exceptions.
     - `com/simibubi/create/compat/jei/category/SpoutCategory.class`:
         * In `consumeRecipes`, skip `ItemResource.toStack()` + `sameItem()` when
           `TransferHelper.fill(...) == 0`, and break out of the inner fluid loop when
           `filled > 0 && ItemHelper.sameItem(filledStack, stackCopy)` (proving the
           container stores fluid in-place without changing its `Item`, e.g. reusable
           fluid tanks). Cuts `create:jei_plugin` below JEI's 5s ERROR timer with
           identical recipe output.
  2. `quark` (`Quark-Suite-26.4.jar`; preserves #369):
     - `com/terraformersmc/biolith/impl/biome/BiomeCoordinator.class`:
         * Downgrade the 3 expected `"More than one {End,Nether,Overworld} dimension
           world created; cowardly ignoring '{}' in favor of '{}'"` `Logger.warn` calls
           to `Logger.debug` (silencing flat/void helper dimensions like `wcwt:practice`,
           `crimson_curse:drill`, and test levels).
  3. `draconic` (`Draconic-Suite-26.4.jar`; preserves #358):
     - `com/brandon3055/brandonscore/BrandonsCore.class`:
         * Downgrade the 3 startup Easter-egg joke logs (`"Reactor detonation initiated."`,
           `"Calculating explosion ETA"`, `"**Explosion Imminent!!!**"`) from
           `Level.WARN` to `Level.INFO` to match the surrounding `BrandonsCore` joke lines.
  4. `glitchcore` (`GlitchCore-Suite-26.4.jar`, both v5 & v4; preserves #369):
     - `terrablender/util/LevelUtils.class`:
         * Downgrade `"Level stem %s has the biome source %s, not TheEndBiomeSource..."`
           from `Logger.warn` to `Logger.debug` (expected when End datapacks like
           Nullscape replace `TheEndBiomeSource` with `MultiNoiseBiomeSource`).

Uses ASM `ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` with explicit
`FrameNode`s only.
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

FIXED_DT = (1980, 1, 1, 0, 0, 0)
SIG_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")

TARGETS: dict[str, list[str]] = {
    "create": [
        "de/mrjulsen/mcdragonlib/network/NetworkPacketType$Receive.class",
        "de/mrjulsen/mcdragonlib/network/NetworkPacketType$SendAndReceive.class",
        "com/simibubi/create/compat/jei/category/SpoutCategory.class",
    ],
    "quark": [
        "com/terraformersmc/biolith/impl/biome/BiomeCoordinator.class",
    ],
    "draconic": [
        "com/brandon3055/brandonscore/BrandonsCore.class",
    ],
    "glitchcore": [
        "terrablender/util/LevelUtils.class",
    ],
}

ASM_JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class Track5ZeroWarnPatch {
    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    // ---- Target: create (DragonLib NetworkPacketType$Receive & $SendAndReceive) ----
    private static final String H_IS_TIMEOUT = "oalgo$isTimeout";
    private static final String H_IS_TIMEOUT_DESC = "(Ljava/lang/Throwable;)Z";

    private static MethodNode buildIsTimeoutHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, H_IS_TIMEOUT, H_IS_TIMEOUT_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lCheckNetty = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFalse = new LabelNode();

        // int depth = 0; (local 1)
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        // if (t == null || depth >= 8) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));

        // if (t instanceof java.util.concurrent.TimeoutException) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/concurrent/TimeoutException"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckNetty));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // if (t instanceof io.netty.handler.timeout.TimeoutException) return true;
        il.add(lCheckNetty);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "io/netty/handler/timeout/TimeoutException"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // t = t.getCause(); depth++; goto lLoop;
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "getCause", "()Ljava/lang/Throwable;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new IincInsnNode(1, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static int patchDragonLibPacket(ClassNode cn, boolean apply) {
        MethodNode mSend = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("send") && mn.desc.endsWith("Ljava/lang/Runnable;)V")) {
                mSend = mn;
                break;
            }
        }
        MethodNode mLam = findMethod(cn, "lambda$send$0", "(Ljava/lang/Runnable;Ljava/lang/Throwable;)Ljava/lang/Void;");
        if (mSend == null || mLam == null) {
            System.err.println("ERROR: missing send/lambda$send$0 in " + cn.name);
            return 2;
        }

        boolean hasHelper = findMethod(cn, H_IS_TIMEOUT, H_IS_TIMEOUT_DESC) != null;
        boolean hasMinTimeout = false;
        for (AbstractInsnNode n = mSend.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("max") && mi.desc.equals("(JJ)J")) {
                hasMinTimeout = true;
            }
        }
        boolean hasIsTimeoutCall = false;
        boolean hasDebugTimeout = false;
        for (AbstractInsnNode n = mLam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals(H_IS_TIMEOUT) && mi.desc.equals(H_IS_TIMEOUT_DESC)) {
                hasIsTimeoutCall = true;
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("org/slf4j/Logger") && mi.name.equals("debug") && mi.desc.equals("(Ljava/lang/String;)V")) {
                hasDebugTimeout = true;
            }
        }
        if (hasHelper && hasMinTimeout && hasIsTimeoutCall && hasDebugTimeout) return 0;
        if (hasHelper || hasMinTimeout || hasIsTimeoutCall || hasDebugTimeout) {
            System.err.println("ERROR: partial DragonLib patch state in " + cn.name);
            return 2;
        }

        // Verify expected original sites
        AbstractInsnNode i2lNode = null;
        for (AbstractInsnNode n = mSend.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.I2L) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof FieldInsnNode fi && fi.owner.equals("java/util/concurrent/TimeUnit") && fi.name.equals("SECONDS")) {
                    i2lNode = n;
                    break;
                }
            }
        }
        TypeInsnNode instOfNode = null;
        MethodInsnNode timeoutErrNode = null;
        for (AbstractInsnNode n = mLam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                    && ti.desc.equals("io/netty/handler/timeout/TimeoutException")) {
                instOfNode = ti;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("org/slf4j/Logger")
                    && mi.name.equals("error") && mi.desc.equals("(Ljava/lang/String;)V")) {
                timeoutErrNode = mi;
            }
        }
        if (i2lNode == null || instOfNode == null || timeoutErrNode == null) {
            System.err.println("ERROR: expected original DragonLib instructions not found in " + cn.name);
            return 2;
        }
        if (!apply) return 1;

        // 1. After I2L, clamp timeout >= 120s
        InsnList clamp = new InsnList();
        clamp.add(new LdcInsnNode(120L));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(JJ)J", false));
        mSend.instructions.insert(i2lNode, clamp);

        // 2. Replace instanceof io/netty/.../TimeoutException with invokestatic oalgo$isTimeout(Throwable)Z
        mLam.instructions.set(instOfNode, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, H_IS_TIMEOUT, H_IS_TIMEOUT_DESC, false));

        // 3. Downgrade timeout branch Logger.error(String) -> Logger.debug(String)
        timeoutErrNode.name = "debug";

        cn.methods.add(buildIsTimeoutHelper());
        return 3;
    }

    // ---- Target: create (SpoutCategory.consumeRecipes fast-skip filled==0 & break reusable tanks) ----
    private static int patchSpoutCategory(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "consumeRecipes", "(Ljava/util/function/Consumer;Lmezz/jei/api/runtime/IIngredientManager;)V");
        if (mn == null) {
            System.err.println("ERROR: SpoutCategory.consumeRecipes missing");
            return 2;
        }

        // Find TransferHelper.fill(..., false) and ItemHelper.sameItem(...)
        MethodInsnNode fillCall = null;
        MethodInsnNode sameItemCall = null;
        JumpInsnNode fluidLoopHasNextIfeq = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext") && mi.desc.equals("()Z")) {
                // Second Iterator.hasNext is the inner fluid loop (after candidateFluids)
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    fluidLoopHasNextIfeq = ji;
                }
            } else if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/simibubi/create/foundation/transfer/TransferHelper")
                    && mi.name.equals("fill")
                    && mi.desc.equals("(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lnet/neoforged/neoforge/fluids/FluidStack;Z)I")) {
                fillCall = mi;
            } else if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/simibubi/create/foundation/item/ItemHelper")
                    && mi.name.equals("sameItem")
                    && mi.desc.equals("(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z")) {
                sameItemCall = mi;
            }
        }
        if (fillCall == null || sameItemCall == null || fluidLoopHasNextIfeq == null) {
            System.err.println("ERROR: expected SpoutCategory fill/sameItem/loop anchors not found");
            return 2;
        }
        LabelNode lOuterContinue = fluidLoopHasNextIfeq.label;
        AbstractInsnNode afterFill = nextReal(fillCall.getNext());
        AbstractInsnNode afterSameIfeq = nextReal(sameItemCall.getNext());
        if (!(afterSameIfeq instanceof JumpInsnNode) || afterSameIfeq.getOpcode() != Opcodes.IFEQ) {
            System.err.println("ERROR: expected IFEQ after ItemHelper.sameItem");
            return 2;
        }
        AbstractInsnNode sameGoto = nextReal(afterSameIfeq.getNext());
        if (!(sameGoto instanceof JumpInsnNode sameGotoJ) || sameGoto.getOpcode() != Opcodes.GOTO) {
            System.err.println("ERROR: expected GOTO after sameItem IFEQ");
            return 2;
        }

        boolean fillPatched = afterFill instanceof JumpInsnNode && afterFill.getOpcode() == Opcodes.IFEQ;
        boolean samePatched = sameGotoJ.label == lOuterContinue;
        if (fillPatched && samePatched) return 0;
        if (fillPatched || samePatched) {
            System.err.println("ERROR: partial SpoutCategory patch state");
            return 2;
        }
        if (afterFill == null || afterFill.getOpcode() != Opcodes.POP) {
            System.err.println("ERROR: expected POP after TransferHelper.fill");
            return 2;
        }
        LabelNode lLoopContinue = sameGotoJ.label;
        if (!apply) return 1;

        // 1. Replace POP after TransferHelper.fill with IFEQ lLoopContinue
        mn.instructions.set(afterFill, new JumpInsnNode(Opcodes.IFEQ, lLoopContinue));
        // 2. Redirect GOTO lLoopContinue (when filled > 0 && sameItem == true) -> GOTO lOuterContinue (break inner fluid loop!)
        sameGotoJ.label = lOuterContinue;
        return 3;
    }

    // ---- Target: quark (Biolith BiomeCoordinator: 3x cowardly ignoring warn -> debug) ----
    private static int patchBiolith(ClassNode cn, boolean apply) {
        int warnHits = 0, debugHits = 0;
        List<MethodInsnNode> toPatch = new ArrayList<>();
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("cowardly ignoring")) {
                    // Scan forward within 12 real instructions for Logger.warn or Logger.debug
                    AbstractInsnNode cur = n.getNext();
                    int steps = 0;
                    while (cur != null && steps < 15) {
                        if (cur instanceof MethodInsnNode mi
                                && mi.owner.equals("org/slf4j/Logger")
                                && mi.desc.equals("(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V")) {
                            if (mi.name.equals("warn")) {
                                warnHits++;
                                toPatch.add(mi);
                            } else if (mi.name.equals("debug")) {
                                debugHits++;
                            }
                            break;
                        }
                        if (cur.getOpcode() >= 0) steps++;
                        cur = cur.getNext();
                    }
                }
            }
        }
        if (debugHits == 3 && warnHits == 0) return 0;
        if (warnHits != 3 || debugHits != 0) {
            System.err.println("ERROR: unexpected Biolith cowardly-ignoring counts warn=" + warnHits + " debug=" + debugHits);
            return 2;
        }
        if (!apply) return 1;
        for (MethodInsnNode mi : toPatch) mi.name = "debug";
        return 3;
    }

    // ---- Target: draconic (BrandonsCore.<init>: 3x startup joke Level.WARN -> Level.INFO) ----
    private static int patchBrandonsCore(ClassNode cn, boolean apply) {
        MethodNode init = findMethod(cn, "<init>", null);
        if (init == null) {
            System.err.println("ERROR: BrandonsCore.<init> missing");
            return 2;
        }
        Set<String> jokes = Set.of(
            "Reactor detonation initiated.",
            "Calculating explosion ETA",
            "**Explosion Imminent!!!**"
        );
        int warnHits = 0, infoHits = 0;
        List<FieldInsnNode> toPatch = new ArrayList<>();
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("org/apache/logging/log4j/Level")
                    && fi.desc.equals("Lorg/apache/logging/log4j/Level;")) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof LdcInsnNode ldc && ldc.cst instanceof String s && jokes.contains(s)) {
                    if (fi.name.equals("WARN")) {
                        warnHits++;
                        toPatch.add(fi);
                    } else if (fi.name.equals("INFO")) {
                        infoHits++;
                    }
                }
            }
        }
        if (infoHits == 3 && warnHits == 0) return 0;
        if (warnHits != 3 || infoHits != 0) {
            System.err.println("ERROR: unexpected BrandonsCore joke counts warn=" + warnHits + " info=" + infoHits);
            return 2;
        }
        if (!apply) return 1;
        for (FieldInsnNode fi : toPatch) fi.name = "INFO";
        return 3;
    }

    // ---- Target: glitchcore (TerraBlender LevelUtils: not TheEndBiomeSource warn -> debug) ----
    private static int patchTerraBlender(ClassNode cn, boolean apply) {
        int warnHits = 0, debugHits = 0;
        List<MethodInsnNode> toPatch = new ArrayList<>();
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("not TheEndBiomeSource")) {
                    AbstractInsnNode cur = n.getNext();
                    int steps = 0;
                    while (cur != null && steps < 25) {
                        if (cur instanceof MethodInsnNode mi
                                && mi.owner.equals("org/apache/logging/log4j/Logger")
                                && mi.desc.equals("(Ljava/lang/String;)V")) {
                            if (mi.name.equals("warn")) {
                                warnHits++;
                                toPatch.add(mi);
                            } else if (mi.name.equals("debug")) {
                                debugHits++;
                            }
                            break;
                        }
                        if (cur.getOpcode() >= 0) steps++;
                        cur = cur.getNext();
                    }
                }
            }
        }
        if (debugHits == 1 && warnHits == 0) return 0;
        if (warnHits != 1 || debugHits != 0) {
            System.err.println("ERROR: unexpected TerraBlender warn counts warn=" + warnHits + " debug=" + debugHits);
            return 2;
        }
        if (!apply) return 1;
        for (MethodInsnNode mi : toPatch) mi.name = "debug";
        return 3;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: Track5ZeroWarnPatch <target> <check|apply> <inClass> [outClass]");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("ERROR: bad mode " + args[1]);
            System.exit(2);
        }
        byte[] raw = Files.readAllBytes(Paths.get(args[2]));
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, 0);

        int status;
        switch (cn.name) {
            case "de/mrjulsen/mcdragonlib/network/NetworkPacketType$Receive":
            case "de/mrjulsen/mcdragonlib/network/NetworkPacketType$SendAndReceive":
                if (!"create".equals(target)) { System.exit(2); return; }
                status = patchDragonLibPacket(cn, apply);
                break;
            case "com/simibubi/create/compat/jei/category/SpoutCategory":
                if (!"create".equals(target)) { System.exit(2); return; }
                status = patchSpoutCategory(cn, apply);
                break;
            case "com/terraformersmc/biolith/impl/biome/BiomeCoordinator":
                if (!"quark".equals(target)) { System.exit(2); return; }
                status = patchBiolith(cn, apply);
                break;
            case "com/brandon3055/brandonscore/BrandonsCore":
                if (!"draconic".equals(target)) { System.exit(2); return; }
                status = patchBrandonsCore(cn, apply);
                break;
            case "terrablender/util/LevelUtils":
                if (!"glitchcore".equals(target)) { System.exit(2); return; }
                status = patchTerraBlender(cn, apply);
                break;
            default:
                System.err.println("ERROR: unexpected class " + cn.name);
                System.exit(2);
                return;
        }

        if (status == 0) {
            System.out.println("ALREADY_PATCHED:" + cn.name);
            if (apply && args.length >= 4) Files.write(Paths.get(args[3]), raw);
            System.exit(0);
        } else if (status == 1) {
            System.out.println("NEEDS_PATCH:" + cn.name);
            System.exit(1);
        } else if (status == 3) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(Paths.get(args[3]), cw.toByteArray());
            System.out.println("PATCHED:" + cn.name);
            System.exit(0);
        } else {
            System.exit(2);
        }
    }
}
"""


def find_asm_jars() -> list[Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "")
    if env_cp:
        jars = [Path(p) for p in env_cp.split(os.pathsep) if p and Path(p).is_file()]
        if jars:
            return jars

    home = Path.home()
    roots = [
        home / ".gradle" / "caches",
        home / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        Path("C:/oalgocraft/_tools"),
        Path("C:/gradle"),
    ]
    needed = ("asm-9", "asm-tree-9")
    found: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = jar
        if len(found) == len(needed):
            break
    return [found[k] for k in needed] if len(found) == len(needed) else []


def compile_helper(work_dir: Path, asm_jars: list[Path]) -> str:
    src = work_dir / "Track5ZeroWarnPatch.java"
    src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
    cp = os.pathsep.join(str(j) for j in asm_jars)
    res = subprocess.run(
        ["javac", "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return os.pathsep.join([str(work_dir), cp])


def is_signature_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(SIG_SUFFIXES)


def is_jij_jar(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def write_deterministic_jar(src_jar: Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir() or is_signature_entry(info.filename):
                continue
            entries[info.filename] = replacements.get(info.filename, zin.read(info.filename))
    for k, v in replacements.items():
        entries[k] = v

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".track5_", suffix=".jar", dir=str(src_jar.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                zi = zipfile.ZipInfo(filename=name, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_STORED if is_jij_jar(name) else zipfile.ZIP_DEFLATED
                zout.writestr(zi, entries[name])
        shutil.move(str(tmp_path), str(src_jar))
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent Zero-Warn Track 5 patcher for Create, Quark/Biolith, Draconic, and GlitchCore/TerraBlender."
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS.keys()), help="Suite target to check or patch.")
    parser.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if needs patch, 2 on error.")
    parser.add_argument("jar", type=Path, help="Path to target suite JAR.")
    args = parser.parse_args(argv)

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    classes = TARGETS[args.target]
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [c for c in classes if c not in names]
            if missing:
                print(f"ERROR: missing expected classes for target {args.target} in {jar_path.name}: {missing}", file=sys.stderr)
                return 2
            orig_bytes = {c: zf.read(c) for c in classes}
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid JAR {jar_path}: {exc}", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars()
    if len(asm_jars) < 2:
        print("ERROR: ASM 9.x jars (asm, asm-tree) not found (set OALGO_ASM_CP).", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="track5_patch_") as td:
        work = Path(td)
        cp = compile_helper(work, asm_jars)
        mode = "check" if args.check else "apply"
        replacements: dict[str, bytes] = {}
        needs_patch = False

        for idx, rel in enumerate(classes):
            in_cls = work / f"in_{idx}.class"
            out_cls = work / f"out_{idx}.class"
            in_cls.write_bytes(orig_bytes[rel])
            cmd = ["java", "-cp", cp, "Track5ZeroWarnPatch", args.target, mode, str(in_cls)]
            if mode == "apply":
                cmd.append(str(out_cls))
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                if mode == "apply" and "PATCHED:" in res.stdout:
                    replacements[rel] = out_cls.read_bytes()
            elif res.returncode == 1 and args.check:
                needs_patch = True
            else:
                print(res.stderr.strip() or res.stdout.strip(), file=sys.stderr)
                return 2

        if args.check:
            if needs_patch:
                print(f"NEEDS_PATCH[{args.target}]: {jar_path.name}")
                return 1
            print(f"CHECK_OK[{args.target}]: all {len(classes)} class(es) already patched in {jar_path.name}")
            return 0

        if replacements:
            write_deterministic_jar(jar_path, replacements)
            print(f"PATCHED[{args.target}]: updated {len(replacements)} class(es) in {jar_path.name}")
        else:
            print(f"CHECK_OK[{args.target}]: all {len(classes)} class(es) already patched in {jar_path.name}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
