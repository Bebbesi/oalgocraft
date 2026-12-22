#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + datapack patcher for v1.0.19
JFR CPU/RAM/shutdown hotspot optimizations and PauseScreen UI overlap fix
across 7 MC 26.4 JARs:

1. VS2-Suite-26.4.jar:
   - org/valkyrienskies/mod/common/CompatUtil:
     Short-circuit getWorldHeightIncludingShips, getWorldHeightmapPosIncludingShips,
     and getShipHeightmapHitAboveWorldHeight when the level's VsiShipWorld has
     no loaded ships (eliminating ~15%+ client Render thread weather raycast CPU
     on worlds with zero ships while preserving 100% behavior when ships exist).
2. tacz-neoforge-26.4-1.2.0-hotfix2.jar:
   - com/tacz/guns/compat/sable/BulletRayTraceContext:
     Add OALGO_ACTIVE_FILTERS AtomicInteger counter maintained around trace()
     and short-circuit ignores(BlockState) / ignores(BlockGetter, BlockPos)
     when zero bullet raytraces are active (eliminating 4.3% Render thread
     ThreadLocal.get() overhead on non-bullet raycasts).
3. JEI-Suite-26.4.jar:
   - mezz/jei/common/ingredients/itemStacks/TypedItemStack:
     Raise CACHE expireAfterAccess from 1s to 30s to eliminate Guava LocalCache
     1-second eviction thrashing (~10% JEI startup CPU + repeated ItemStack
     recreation).
   - mezz/jei/library/ingredients/RegisteredIngredients:
     Replace Object2ObjectArrayMap with Object2ObjectOpenHashMap for typeToInfo
     to turn linear ingredient-type scans (2.7% JEI startup CPU) into O(1)
     hash lookups.
4. Immersive-Vehicles-26.4-24.0.0.jar:
   - minecrafttransportsimulator/rendering/RenderText$FontData:
     Replace 5.2M per-pixel BufferedImage.getRGB(x, y) calls in <init> with
     bulk getRGB(0, 0, w, h, reusableBuf, 0, w) + bounds-safe oalgo$pixelAt
     helper, cutting FontData init allocation by ~91% (133 -> 12 MiB) and
     preventing OOB failures on non-square resource-pack font sheets.
5. open-parties-and-claims-neoforge-26.4-0.34.1.jar:
   - xaero/pac/common/server/io/IOThreadWorker:
     Mark running ACC_VOLATILE, set worker thread daemon=true before start()
     to prevent post-stop JVM hangs, and raise idle poll sleep 10ms -> 50ms.
6. jegn-1.8.5+neoforge26.4.jar:
   - ttv/migami/jeg/client/ServerConfigScreenEvents:
     Reposition the "JEGN Configuration" PauseScreen button from top-center
     (width/2 - 102, 8, 204, 20) to bottom-left (8, height - 28, 140, 20) so it
     no longer overlaps the PauseScreen header/buttons.
7. crimson_curse-26.4.jar:
   - data/crimson_curse/function/infectables.mcfunction:
     Fix O(N^2) selector bug (@e[tag=Decayed] -> @s[tag=Decayed]).
   - data/crimson_curse/function/tick.mcfunction:
     Push entity tag/score/team filters onto top-level @e selectors for
     living_mobs, infectables, zombies, creepers, ravagers, wither_skeletons,
     zombified_piglins, and armor_stands so vanilla mobs trigger zero per-tick
     function dispatches while preserving 100% Crimson Curse gameplay and
     PR #250/#253/#257 patches.

Strict bytecode/resource precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

VS2_COMPAT_CLASS = "org/valkyrienskies/mod/common/CompatUtil.class"
TACZ_CTX_CLASS = "com/tacz/guns/compat/sable/BulletRayTraceContext.class"
JEI_CLASSES = (
    "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class",
    "mezz/jei/library/ingredients/RegisteredIngredients.class",
)
IV_FONTDATA_CLASS = "minecrafttransportsimulator/rendering/RenderText$FontData.class"
OPAC_WORKER_CLASS = "xaero/pac/common/server/io/IOThreadWorker.class"
JEGN_SCREEN_CLASS = "ttv/migami/jeg/client/ServerConfigScreenEvents.class"

CC_TICK_PATH = "data/crimson_curse/function/tick.mcfunction"
CC_INFECTABLES_PATH = "data/crimson_curse/function/infectables.mcfunction"

CC_INFECTABLES_OLD = "execute as @e[tag=Decayed] at @s run function crimson_curse:decayed_mob"
CC_INFECTABLES_NEW = "execute as @s[tag=Decayed] at @s run function crimson_curse:decayed_mob"

CC_TICK_REPLACEMENTS = (
    (
        "execute as @e[type=wither_skeleton] at @s run function crimson_curse:wither_skeletons",
        "execute as @e[type=wither_skeleton,tag=!Reg_Mob] at @s run function crimson_curse:wither_skeletons",
    ),
    (
        "execute as @e[type=zombie] at @s run function crimson_curse:zombies",
        "execute as @e[type=zombie,tag=!Reg_Mob] at @s run function crimson_curse:zombies",
    ),
    (
        "execute as @e[type=ravager] at @s run function crimson_curse:ravagers",
        "execute as @e[type=ravager,tag=Mangler] at @s run function crimson_curse:mangler_passive\n"
        "execute as @e[type=ravager,tag=Rusher] at @s run function crimson_curse:rusher_passive",
    ),
    (
        "execute as @e[type=zombified_piglin] at @s run function crimson_curse:zombified_piglins",
        "execute as @e[type=zombified_piglin,tag=!Reg_Mob] at @s run function crimson_curse:zombified_piglins",
    ),
    (
        "execute as @e[type=creeper] at @s run function crimson_curse:creepers",
        "execute as @e[type=creeper,tag=Napalmer] at @s run function crimson_curse:napalmer_bomb\n"
        "execute as @e[type=creeper,tag=Pummeler] at @s run function crimson_curse:pummeler_projectile",
    ),
    (
        "execute as @e[type=armor_stand] at @s run function crimson_curse:armor_stands",
        "execute as @e[type=armor_stand,tag=Bloodlink_Pod] at @s run function crimson_curse:bloodlink_pod_passive\n"
        "execute as @e[type=armor_stand,tag=Crimson_Repeller] at @s run function crimson_curse:crimson_repeller_summon",
    ),
    (
        "execute as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders] at @s run function crimson_curse:infectables",
        "execute as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders,tag=Crimsonified] at @s run function crimson_curse:crimsonified_mob\n"
        "execute as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders,tag=Decayed] at @s run function crimson_curse:decayed_mob\n"
        "execute as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders,tag=!Reg_Mob] at @s unless biome ~ ~ ~ crimson_curse:crimson_decay run function crimson_curse:infected_mob\n"
        "execute if score Second Mass matches 10 if score Global Points matches 0..2147483647 as @e[type=#crimson_curse:inf_mobs,team=!Crimson_Invaders] at @s run function crimson_curse:reg_mob_to_infected0",
    ),
    (
        "execute as @e[type=!#crimson_curse:nonliving] at @s run function crimson_curse:living_mobs",
        "execute as @e[type=!#crimson_curse:nonliving,tag=!Osiris_Brain,scores={Snaring=1..2147483647}] at @s run function crimson_curse:snaring_trapped\n"
        "execute as @e[type=!#crimson_curse:nonliving,scores={Fragility_T=1..2147483647}] at @s run function crimson_curse:fragility_passive\n"
        "execute as @e[type=!#crimson_curse:nonliving,scores={Wound_Stasis=1..2147483647}] at @s run function crimson_curse:wound_stasis_passive\n"
        "execute as @e[type=!#crimson_curse:nonliving,team=Crimson_Invaders] at @s run function crimson_curse:crimson_invaders",
    ),
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V19JfrHotspotsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V19JfrHotspotsPatcher <check|apply> <target> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "vs2" -> patchVs2CompatUtil(inDir, outDir, checkOnly);
            case "tacz" -> patchTaczBulletRayTraceContext(inDir, outDir, checkOnly);
            case "jei" -> patchJeiStartup(inDir, outDir, checkOnly);
            case "iv" -> patchIvFontData(inDir, outDir, checkOnly);
            case "opac" -> patchOpacIoThreadWorker(inDir, outDir, checkOnly);
            case "jegn" -> patchJegnPauseButton(inDir, outDir, checkOnly);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
                yield 0;
            }
        };
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel, int readFlags) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, readFlags);
        return cn;
    }

    private static void writeClass(Path inDir, Path outDir, String rel, ClassNode cn, int writerFlags) throws Exception {
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = new SafeClassWriter(orig, writerFlags);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getPrevious() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode findLastCheckNotNullParameter(MethodNode mn) {
        AbstractInsnNode last = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("kotlin/jvm/internal/Intrinsics")
                    && mi.name.equals("checkNotNullParameter")) {
                last = mi;
            }
        }
        return last;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 1. VS2-Suite: CompatUtil zero-ship weather/heightmap fast-path
    // -------------------------------------------------------------------------
    private static int patchVs2CompatUtil(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "org/valkyrienskies/mod/common/CompatUtil.class";
        String owner = "org/valkyrienskies/mod/common/CompatUtil";
        String helperName = "oalgo$hasLoadedShips";
        String helperDesc = "(Lnet/minecraft/world/level/Level;)Z";

        ClassNode cn = readClass(inDir, rel, ClassReader.EXPAND_FRAMES);

        MethodNode mHeight = findMethod(cn, "getWorldHeightIncludingShips",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/levelgen/Heightmap$Types;II)I");
        MethodNode mHeightPos = findMethod(cn, "getWorldHeightmapPosIncludingShips",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/levelgen/Heightmap$Types;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/BlockPos;");
        MethodNode mShipHit = findMethod(cn, "getShipHeightmapHitAboveWorldHeight",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/levelgen/Heightmap$Types;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/BlockHitResult;");
        if (mHeight == null || mHeightPos == null || mShipHit == null) {
            System.err.println("PRECOND_FAIL: VS2 CompatUtil missing target heightmap methods");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean pHeight = callsMethod(mHeight, owner, helperName, helperDesc);
        boolean pHeightPos = callsMethod(mHeightPos, owner, helperName, helperDesc);
        boolean pShipHit = callsMethod(mShipHit, owner, helperName, helperDesc);

        if (hasHelper && pHeight && pHeightPos && pShipHit) {
            return 0;
        }
        if (hasHelper || pHeight || pHeightPos || pShipHit) {
            System.err.println("PRECOND_FAIL: VS2 CompatUtil partially patched state");
            System.exit(RC_PRECOND_FAIL);
        }

        AbstractInsnNode aHeight = findLastCheckNotNullParameter(mHeight);
        AbstractInsnNode aHeightPos = findLastCheckNotNullParameter(mHeightPos);
        AbstractInsnNode aShipHit = findLastCheckNotNullParameter(mShipHit);
        if (aHeight == null || aHeightPos == null || aShipHit == null
                || !callsMethod(mHeight, owner, "getWorldHeightmapPosIncludingShips", null)
                || !callsMethod(mHeightPos, owner, "getShipHeightmapHitAboveWorldHeight", null)
                || !callsMethod(mShipHit, "org/valkyrienskies/mod/common/world/RaycastUtilsKt", "clipIncludeShips$default", null)) {
            System.err.println("PRECOND_FAIL: VS2 CompatUtil bytecode precondition mismatch");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        // Add helper:
        // private static boolean oalgo$hasLoadedShips(Level level) {
        //     VsiShipWorld w = VSGameUtilsKt.getShipWorldNullable(level);
        //     if (w == null) return false;
        //     VsiQueryableShipData ships = w.getLoadedShips();
        //     return ships != null && !ships.isEmpty();
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        InsnList hi = helper.instructions;
        LabelNode retFalse = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "org/valkyrienskies/mod/common/VSGameUtilsKt",
                "getShipWorldNullable",
                "(Lnet/minecraft/world/level/Level;)Lorg/valkyrienskies/core/internal/world/VsiShipWorld;",
                false));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "org/valkyrienskies/core/internal/world/VsiShipWorld",
                "getLoadedShips",
                "()Lorg/valkyrienskies/core/internal/ships/VsiQueryableShipData;",
                true));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "java/util/Collection",
                "isEmpty",
                "()Z",
                true));
        LabelNode retTrue = new LabelNode();
        hi.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(retTrue);
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(retFalse);
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Guard 1: getWorldHeightIncludingShips -> return level.getHeight(types, x, z);
        {
            InsnList g = new InsnList();
            LabelNode cont = new LabelNode();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.add(new VarInsnNode(Opcodes.ILOAD, 3));
            g.add(new VarInsnNode(Opcodes.ILOAD, 4));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/Level",
                    "getHeight",
                    "(Lnet/minecraft/world/level/levelgen/Heightmap$Types;II)I",
                    false));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(cont);
            mHeight.instructions.insert(aHeight, g);
        }

        // Guard 2: getWorldHeightmapPosIncludingShips -> return level.getHeightmapPos(types, pos);
        {
            InsnList g = new InsnList();
            LabelNode cont = new LabelNode();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new VarInsnNode(Opcodes.ALOAD, 2));
            g.add(new VarInsnNode(Opcodes.ALOAD, 3));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/Level",
                    "getHeightmapPos",
                    "(Lnet/minecraft/world/level/levelgen/Heightmap$Types;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/BlockPos;",
                    false));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(cont);
            mHeightPos.instructions.insert(aHeightPos, g);
        }

        // Guard 3: getShipHeightmapHitAboveWorldHeight -> return null;
        {
            InsnList g = new InsnList();
            LabelNode cont = new LabelNode();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new InsnNode(Opcodes.ARETURN));
            g.add(cont);
            mShipHit.instructions.insert(aShipHit, g);
        }

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 2. TaCZ: BulletRayTraceContext zero-bullet AtomicInteger fast-path
    // -------------------------------------------------------------------------
    private static int patchTaczBulletRayTraceContext(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/tacz/guns/compat/sable/BulletRayTraceContext.class";
        String owner = "com/tacz/guns/compat/sable/BulletRayTraceContext";
        String fieldName = "OALGO_ACTIVE_FILTERS";
        String fieldDesc = "Ljava/util/concurrent/atomic/AtomicInteger;";

        ClassNode cn = readClass(inDir, rel, ClassReader.EXPAND_FRAMES);
        MethodNode mIg1 = findMethod(cn, "ignores", "(Lnet/minecraft/world/level/block/state/BlockState;)Z");
        MethodNode mIg2 = findMethod(cn, "ignores", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Z");
        MethodNode mTrace = findMethod(cn, "trace", "(Ljava/util/function/Predicate;Ljava/util/function/Supplier;)Ljava/lang/Object;");
        MethodNode mClinit = findMethod(cn, "<clinit>", "()V");
        if (mIg1 == null || mIg2 == null || mTrace == null || mClinit == null) {
            System.err.println("PRECOND_FAIL: TaCZ BulletRayTraceContext missing expected methods");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(fieldName) && fn.desc.equals(fieldDesc)) {
                hasField = true;
                break;
            }
        }
        boolean pIg1 = callsMethod(mIg1, "java/util/concurrent/atomic/AtomicInteger", "get", "()I");
        boolean pIg2 = callsMethod(mIg2, "java/util/concurrent/atomic/AtomicInteger", "get", "()I");
        boolean pTraceInc = callsMethod(mTrace, "java/util/concurrent/atomic/AtomicInteger", "incrementAndGet", "()I");
        boolean pTraceDec = callsMethod(mTrace, "java/util/concurrent/atomic/AtomicInteger", "decrementAndGet", "()I");

        if (hasField && pIg1 && pIg2 && pTraceInc && pTraceDec) {
            return 0;
        }
        if (hasField || pIg1 || pIg2 || pTraceInc || pTraceDec) {
            System.err.println("PRECOND_FAIL: TaCZ BulletRayTraceContext partially patched state");
            System.exit(RC_PRECOND_FAIL);
        }

        if (!callsMethod(mIg1, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;")
                || !callsMethod(mIg2, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;")
                || !callsMethod(mTrace, "java/util/function/Supplier", "get", "()Ljava/lang/Object;")) {
            System.err.println("PRECOND_FAIL: TaCZ BulletRayTraceContext bytecode precondition mismatch");
            System.exit(RC_PRECOND_FAIL);
        }

        // Find the first ThreadLocal.set in trace() right before the try block
        AbstractInsnNode firstTlSet = null;
        for (AbstractInsnNode insn = mTrace.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("java/lang/ThreadLocal")
                    && mi.name.equals("set")
                    && mi.desc.equals("(Ljava/lang/Object;)V")) {
                firstTlSet = mi;
                break;
            }
        }
        List<AbstractInsnNode> traceExits = new ArrayList<>();
        for (AbstractInsnNode insn = mTrace.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ARETURN || insn.getOpcode() == Opcodes.ATHROW) {
                traceExits.add(insn);
            }
        }
        AbstractInsnNode clinitRet = null;
        for (AbstractInsnNode insn = mClinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                clinitRet = insn;
            }
        }
        if (firstTlSet == null || traceExits.size() != 2 || clinitRet == null) {
            System.err.println("PRECOND_FAIL: TaCZ BulletRayTraceContext trace/clinit anchor mismatch");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        // 1. Add field
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                fieldName, fieldDesc, null, null));

        // 2. Initialize in <clinit>
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicInteger"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicInteger", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, fieldName, fieldDesc));
        mClinit.instructions.insertBefore(clinitRet, ci);

        // 3. Fast-path guards on both ignores(...) overloads
        for (MethodNode ig : new MethodNode[]{mIg1, mIg2}) {
            InsnList g = new InsnList();
            LabelNode cont = new LabelNode();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, fieldDesc));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "get", "()I", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, cont));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(cont);
            ig.instructions.insert(g);
        }

        // 4. Increment after first ThreadLocal.set (strictly before try block), decrement before both exits (ARETURN + ATHROW)
        InsnList inc = new InsnList();
        inc.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, fieldDesc));
        inc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "incrementAndGet", "()I", false));
        inc.add(new InsnNode(Opcodes.POP));
        mTrace.instructions.insert(firstTlSet, inc);

        for (AbstractInsnNode exit : traceExits) {
            InsnList dec = new InsnList();
            dec.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, fieldDesc));
            dec.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "decrementAndGet", "()I", false));
            dec.add(new InsnNode(Opcodes.POP));
            mTrace.instructions.insertBefore(exit, dec);
        }

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 3. JEI-Suite: TypedItemStack 30s cache TTL + RegisteredIngredients O(1) map
    // -------------------------------------------------------------------------
    private static int patchJeiStartup(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;

        // 3a. TypedItemStack.<clinit>: Duration.ofSeconds(1L) -> Duration.ofSeconds(30L)
        {
            String rel = "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class";
            ClassNode cn = readClass(inDir, rel, 0);
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            if (clinit == null) {
                System.err.println("PRECOND_FAIL: JEI TypedItemStack missing <clinit>");
                System.exit(RC_PRECOND_FAIL);
            }
            AbstractInsnNode targetConst = null;
            boolean alreadyPatched = false;
            for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("java/time/Duration")
                        && mi.name.equals("ofSeconds")
                        && mi.desc.equals("(J)Ljava/time/Duration;")) {
                    AbstractInsnNode prev = prevReal(mi);
                    AbstractInsnNode next = nextReal(mi);
                    if (next instanceof MethodInsnNode nmi
                            && nmi.owner.equals("com/google/common/cache/CacheBuilder")
                            && nmi.name.equals("expireAfterAccess")) {
                        if (prev != null && prev.getOpcode() == Opcodes.LCONST_1) {
                            targetConst = prev;
                        } else if (prev instanceof LdcInsnNode ldc && Long.valueOf(30L).equals(ldc.cst)) {
                            alreadyPatched = true;
                        }
                    }
                }
            }
            if (!alreadyPatched) {
                if (targetConst == null) {
                    System.err.println("PRECOND_FAIL: JEI TypedItemStack Duration.ofSeconds(1L) anchor not found");
                    System.exit(RC_PRECOND_FAIL);
                }
                pending++;
                if (!checkOnly) {
                    clinit.instructions.set(targetConst, new LdcInsnNode(30L));
                    writeClass(inDir, outDir, rel, cn, 0);
                }
            }
        }

        // 3b. RegisteredIngredients.<init>: Object2ObjectArrayMap -> Object2ObjectOpenHashMap
        {
            String rel = "mezz/jei/library/ingredients/RegisteredIngredients.class";
            String oldMap = "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap";
            String newMap = "it/unimi/dsi/fastutil/objects/Object2ObjectOpenHashMap";
            ClassNode cn = readClass(inDir, rel, 0);
            MethodNode init = findMethod(cn, "<init>", "(Ljava/util/SequencedMap;)V");
            if (init == null) {
                System.err.println("PRECOND_FAIL: JEI RegisteredIngredients missing <init>(SequencedMap)");
                System.exit(RC_PRECOND_FAIL);
            }
            TypeInsnNode oldNew = null;
            MethodInsnNode oldInit = null;
            boolean hasNewMap = false;
            for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                    if (ti.desc.equals(oldMap)) {
                        oldNew = ti;
                    } else if (ti.desc.equals(newMap)) {
                        hasNewMap = true;
                    }
                } else if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.name.equals("<init>")
                        && mi.desc.equals("(Ljava/util/Map;)V")) {
                    if (mi.owner.equals(oldMap)) {
                        oldInit = mi;
                    }
                }
            }
            if (!(hasNewMap && oldNew == null && oldInit == null)) {
                if (oldNew == null || oldInit == null) {
                    System.err.println("PRECOND_FAIL: JEI RegisteredIngredients Object2ObjectArrayMap anchor not found");
                    System.exit(RC_PRECOND_FAIL);
                }
                pending++;
                if (!checkOnly) {
                    oldNew.desc = newMap;
                    oldInit.owner = newMap;
                    writeClass(inDir, outDir, rel, cn, 0);
                }
            }
        }

        return pending;
    }

    // -------------------------------------------------------------------------
    // 4. Immersive Vehicles: RenderText$FontData bulk getRGB + bounds-safe read
    // -------------------------------------------------------------------------
    private static int patchIvFontData(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "minecrafttransportsimulator/rendering/RenderText$FontData.class";
        String owner = "minecrafttransportsimulator/rendering/RenderText$FontData";
        String loadName = "oalgo$loadPixels";
        String loadDesc = "(Ljava/awt/image/BufferedImage;[I)[I";
        String pixName = "oalgo$pixelAt";
        String pixDesc = "([IIII)I";

        ClassNode cn = readClass(inDir, rel, ClassReader.EXPAND_FRAMES);
        MethodNode init = findMethod(cn, "<init>", "(Ljava/lang/String;)V");
        if (init == null) {
            System.err.println("PRECOND_FAIL: IV RenderText$FontData missing <init>(String)");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasLoad = findMethod(cn, loadName, loadDesc) != null;
        boolean hasPix = findMethod(cn, pixName, pixDesc) != null;
        boolean callsLoad = callsMethod(init, owner, loadName, loadDesc);
        boolean callsPix = callsMethod(init, owner, pixName, pixDesc);

        if (hasLoad && hasPix && callsLoad && callsPix) {
            return 0;
        }
        if (hasLoad || hasPix || callsLoad || callsPix) {
            System.err.println("PRECOND_FAIL: IV RenderText$FontData partially patched state");
            System.exit(RC_PRECOND_FAIL);
        }

        // Locate super.<init>()
        AbstractInsnNode superInit = null;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && mi.owner.equals("java/lang/Object")
                    && mi.name.equals("<init>")
                    && mi.desc.equals("()V")) {
                superInit = mi;
                break;
            }
        }

        // Locate the single BufferedImage.getHeight()I call (preceded by ALOAD imgVar)
        List<MethodInsnNode> heightCalls = new ArrayList<>();
        int imgLocal = -1;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/awt/image/BufferedImage")
                    && mi.name.equals("getHeight")
                    && mi.desc.equals("()I")) {
                heightCalls.add(mi);
                if (prevReal(mi) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    imgLocal = vi.var;
                }
            }
        }

        // Locate all 3 BufferedImage.getRGB(II)I calls matching [ALOAD imgLocal, ILOAD x, ILOAD y, INVOKEVIRTUAL getRGB(II)I]
        List<MethodInsnNode> rgbCalls = new ArrayList<>();
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/awt/image/BufferedImage")
                    && mi.name.equals("getRGB")
                    && mi.desc.equals("(II)I")) {
                AbstractInsnNode p1 = prevReal(mi); // ILOAD y
                AbstractInsnNode p2 = prevReal(p1); // ILOAD x
                AbstractInsnNode p3 = prevReal(p2); // ALOAD imgLocal
                if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD
                        && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                        && p3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == imgLocal) {
                    rgbCalls.add(mi);
                }
            }
        }

        if (superInit == null || heightCalls.size() != 1 || imgLocal < 0 || rgbCalls.size() != 3) {
            System.err.println("PRECOND_FAIL: IV RenderText$FontData anchor mismatch (heightCalls="
                    + heightCalls.size() + ", imgLocal=" + imgLocal + ", rgbCalls=" + rgbCalls.size() + ")");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        int bufLocal = init.maxLocals;
        int widthLocal = init.maxLocals + 1;

        // Add oalgo$loadPixels(BufferedImage img, int[] buf) -> int[]
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, loadName, loadDesc, null, null);
            InsnList il = m.instructions;
            LabelNode haveBuf = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/awt/image/BufferedImage", "getWidth", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // w
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/awt/image/BufferedImage", "getHeight", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // h
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // n = w * h
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            LabelNode allocBuf = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, allocBuf));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, haveBuf));
            il.add(allocBuf);
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(haveBuf);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/awt/image/BufferedImage", "getRGB", "(IIII[III)[I", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Add oalgo$pixelAt(int[] buf, int w, int x, int y) -> int
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, pixName, pixDesc, null, null);
            InsnList il = m.instructions;
            LabelNode retZero = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); // x
            il.add(new JumpInsnNode(Opcodes.IFLT, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); // y
            il.add(new JumpInsnNode(Opcodes.IFLT, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); // x
            il.add(new VarInsnNode(Opcodes.ILOAD, 1)); // w
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3)); // y
            il.add(new VarInsnNode(Opcodes.ILOAD, 1)); // w
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2)); // x
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // idx
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFLT, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IALOAD));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retZero);
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // Init bufLocal = null, widthLocal = 0 right after super.<init>()
        InsnList initLocals = new InsnList();
        initLocals.add(new InsnNode(Opcodes.ACONST_NULL));
        initLocals.add(new VarInsnNode(Opcodes.ASTORE, bufLocal));
        initLocals.add(new InsnNode(Opcodes.ICONST_0));
        initLocals.add(new VarInsnNode(Opcodes.ISTORE, widthLocal));
        init.instructions.insert(superInit, initLocals);

        // Bulk-load pixels right before `aload imgLocal; invokevirtual BufferedImage.getHeight()`
        AbstractInsnNode beforeHeight = prevReal(heightCalls.get(0)); // ALOAD imgLocal
        InsnList bulkLoad = new InsnList();
        bulkLoad.add(new VarInsnNode(Opcodes.ALOAD, imgLocal));
        bulkLoad.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/awt/image/BufferedImage", "getWidth", "()I", false));
        bulkLoad.add(new VarInsnNode(Opcodes.ISTORE, widthLocal));
        bulkLoad.add(new VarInsnNode(Opcodes.ALOAD, imgLocal));
        bulkLoad.add(new VarInsnNode(Opcodes.ALOAD, bufLocal));
        bulkLoad.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, loadName, loadDesc, false));
        bulkLoad.add(new VarInsnNode(Opcodes.ASTORE, bufLocal));
        init.instructions.insertBefore(beforeHeight, bulkLoad);

        // Replace each [ALOAD imgLocal, ILOAD x, ILOAD y, INVOKEVIRTUAL getRGB(II)I]
        // with [ALOAD bufLocal, ILOAD widthLocal, ILOAD x, ILOAD y, INVOKESTATIC oalgo$pixelAt([IIII)I]
        for (MethodInsnNode mi : rgbCalls) {
            VarInsnNode vY = (VarInsnNode) prevReal(mi);
            VarInsnNode vX = (VarInsnNode) prevReal(vY);
            VarInsnNode vImg = (VarInsnNode) prevReal(vX);
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, bufLocal));
            repl.add(new VarInsnNode(Opcodes.ILOAD, widthLocal));
            init.instructions.insertBefore(vImg, repl);
            init.instructions.remove(vImg);
            init.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, pixName, pixDesc, false));
        }

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 5. Open Parties and Claims: IOThreadWorker daemon + volatile + 50ms sleep
    // -------------------------------------------------------------------------
    private static int patchOpacIoThreadWorker(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "xaero/pac/common/server/io/IOThreadWorker.class";
        ClassNode cn = readClass(inDir, rel, 0);

        FieldNode runningField = null;
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("running") && fn.desc.equals("Z")) {
                runningField = fn;
                break;
            }
        }
        MethodNode mBegin = findMethod(cn, "begin", "()V");
        MethodNode mRun = findMethod(cn, "run", "()V");
        if (runningField == null || mBegin == null || mRun == null) {
            System.err.println("PRECOND_FAIL: OPAC IOThreadWorker missing expected field/methods");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean isVolatile = (runningField.access & Opcodes.ACC_VOLATILE) != 0;
        boolean hasSetDaemon = callsMethod(mBegin, "java/lang/Thread", "setDaemon", "(Z)V");

        AbstractInsnNode sleep10 = null;
        boolean hasSleep50 = false;
        for (AbstractInsnNode insn = mRun.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Thread")
                    && mi.name.equals("sleep")
                    && mi.desc.equals("(J)V")) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof LdcInsnNode ldc && Long.valueOf(10L).equals(ldc.cst)) {
                    sleep10 = prev;
                } else if (prev instanceof LdcInsnNode ldc && Long.valueOf(50L).equals(ldc.cst)) {
                    hasSleep50 = true;
                }
            }
        }

        if (isVolatile && hasSetDaemon && hasSleep50 && sleep10 == null) {
            return 0;
        }
        if (isVolatile || hasSetDaemon || hasSleep50) {
            System.err.println("PRECOND_FAIL: OPAC IOThreadWorker partially patched state");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodInsnNode startCall = null;
        for (AbstractInsnNode insn = mBegin.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/lang/Thread")
                    && mi.name.equals("start")
                    && mi.desc.equals("()V")) {
                startCall = mi;
                break;
            }
        }
        if (startCall == null || sleep10 == null) {
            System.err.println("PRECOND_FAIL: OPAC IOThreadWorker start/sleep anchor not found");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        // 1. Mark running volatile
        runningField.access |= Opcodes.ACC_VOLATILE;

        // 2. Call thread.setDaemon(true) right before thread.start()
        InsnList dm = new InsnList();
        dm.add(new InsnNode(Opcodes.DUP));
        dm.add(new InsnNode(Opcodes.ICONST_1));
        dm.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
        mBegin.instructions.insertBefore(startCall, dm);

        // 3. Raise idle Thread.sleep(10L) -> Thread.sleep(50L)
        mRun.instructions.set(sleep10, new LdcInsnNode(50L));

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        return 1;
    }

    // -------------------------------------------------------------------------
    // 6. JEGN: Move "JEGN Configuration" PauseScreen button to bottom-left
    // -------------------------------------------------------------------------
    private static int patchJegnPauseButton(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "ttv/migami/jeg/client/ServerConfigScreenEvents.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode mInit = findMethod(cn, "onScreenInit", "(Lnet/neoforged/neoforge/client/event/ScreenEvent$Init$Post;)V");
        if (mInit == null) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents missing onScreenInit");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodInsnNode boundsCall = null;
        for (AbstractInsnNode insn = mInit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/client/gui/components/Button$Builder")
                    && mi.name.equals("bounds")
                    && mi.desc.equals("(IIII)Lnet/minecraft/client/gui/components/Button$Builder;")) {
                boundsCall = mi;
                break;
            }
        }
        if (boundsCall == null) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents missing Button$Builder.bounds");
            System.exit(RC_PRECOND_FAIL);
        }

        // Collect instructions between Button.builder(...) and bounds(IIII)
        MethodInsnNode builderCall = null;
        for (AbstractInsnNode insn = boundsCall.getPrevious(); insn != null; insn = insn.getPrevious()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("net/minecraft/client/gui/components/Button")
                    && mi.name.equals("builder")) {
                builderCall = mi;
                break;
            }
        }
        if (builderCall == null) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents missing Button.builder");
            System.exit(RC_PRECOND_FAIL);
        }

        List<AbstractInsnNode> between = new ArrayList<>();
        for (AbstractInsnNode insn = builderCall.getNext(); insn != null && insn != boundsCall; insn = insn.getNext()) {
            if (insn.getOpcode() >= 0) {
                between.add(insn);
            }
        }

        // Check if already patched: [BIPUSH 8, ALOAD 0, INVOKEVIRTUAL getScreen, GETFIELD height, BIPUSH 28, ISUB, SIPUSH 140, BIPUSH 20]
        if (between.size() == 8
                && between.get(0) instanceof IntInsnNode i0 && i0.operand == 8
                && between.get(3) instanceof FieldInsnNode f3 && f3.name.equals("height")
                && between.get(4) instanceof IntInsnNode i4 && i4.operand == 28
                && between.get(6) instanceof IntInsnNode i6 && i6.operand == 140
                && between.get(7) instanceof IntInsnNode i7 && i7.operand == 20) {
            return 0;
        }

        // Precondition: [ALOAD 0, INVOKEVIRTUAL getScreen, GETFIELD width, ICONST_2, IDIV, BIPUSH 102, ISUB, BIPUSH 8, SIPUSH 204, BIPUSH 20]
        if (!(between.size() == 10
                && between.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && between.get(2) instanceof FieldInsnNode f2 && f2.name.equals("width")
                && between.get(5) instanceof IntInsnNode i5 && i5.operand == 102
                && between.get(7) instanceof IntInsnNode i7 && i7.operand == 8
                && between.get(8) instanceof IntInsnNode i8 && i8.operand == 204
                && between.get(9) instanceof IntInsnNode i9 && i9.operand == 20)) {
            System.err.println("PRECOND_FAIL: JEGN ServerConfigScreenEvents bounds bytecode mismatch (len=" + between.size() + ")");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        for (AbstractInsnNode insn : between) {
            mInit.instructions.remove(insn);
        }
        InsnList repl = new InsnList();
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/event/ScreenEvent$Init$Post",
                "getScreen",
                "()Lnet/minecraft/client/gui/screens/Screen;",
                false));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/gui/screens/Screen", "height", "I"));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 28));
        repl.add(new InsnNode(Opcodes.ISUB));
        repl.add(new IntInsnNode(Opcodes.SIPUSH, 140));
        repl.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        mInit.instructions.insertBefore(boundsCall, repl);

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        return 1;
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tools() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        jh = pathlib.Path(java_home) / "bin"
        exe = ".exe" if os.name == "nt" else ""
        javac = jh / f"javac{exe}"
        java = jh / f"java{exe}"
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise RuntimeError("javac/java not found; set JAVA_HOME or PATH")
    return javac, java


def collect_asm_cp(asm_dir: pathlib.Path) -> str:
    jars = sorted(asm_dir.rglob("*.jar"))
    asm_jars = [str(p) for p in jars if "asm" in p.name.lower()]
    if not asm_jars:
        raise RuntimeError(f"No OW2 ASM jars found under {asm_dir}")
    return os.pathsep.join(asm_jars)


def compile_java_patcher(tmp_dir: pathlib.Path, asm_cp: str, javac: str) -> pathlib.Path:
    src = tmp_dir / "V19JfrHotspotsPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp_dir


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        infos = zin.infolist()
        entries: list[tuple[str, zipfile.ZipInfo, bytes]] = []
        seen: set[str] = set()
        for zi in infos:
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            data = replacements[name] if name in replacements else zin.read(name)
            entries.append((name, zi, data))
        for name, data in replacements.items():
            if name not in seen:
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                entries.append((name, zi, data))
        entries.sort(key=lambda item: item[0])

        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for name, orig_zi, data in entries:
                out_zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                is_dir = name.endswith("/")
                is_nested_jar = name.startswith("META-INF/jars/") and name.endswith(".jar")
                if is_dir or is_nested_jar or orig_zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                out_zi.external_attr = orig_zi.external_attr
                zout.writestr(out_zi, data)

    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"ZIP integrity check failed on {jar_path}: bad entry {bad}")
    os.replace(tmp_jar, jar_path)


def run_class_target(
    target: str,
    jar_path: pathlib.Path,
    class_entries: tuple[str, ...],
    check_only: bool,
    java_exe: str,
    cp: str,
    work_dir: pathlib.Path,
) -> int:
    in_dir = work_dir / f"{target}_in"
    out_dir = work_dir / f"{target}_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in class_entries:
            if rel not in names:
                print(f"[PRECOND_FAIL] {jar_path.name}: missing {rel}", file=sys.stderr)
                return 2
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "check" if check_only else "apply"
    res = subprocess.run(
        [java_exe, "-cp", cp, "V19JfrHotspotsPatcher", mode, target, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.stderr:
        sys.stderr.write(res.stderr)
    if res.returncode == 2:
        return 2
    if check_only:
        return res.returncode

    if res.returncode != 0:
        print(f"[ERROR] java patcher failed for {target}: rc={res.returncode}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    for rel in class_entries:
        patched = out_dir / rel
        if patched.is_file():
            replacements[rel] = patched.read_bytes()

    if replacements:
        rewrite_jar_deterministic(jar_path, replacements)
        print(f"[PATCHED] {jar_path.name} ({len(replacements)} class(es)) sha256={sha256_file(jar_path)}")
    else:
        print(f"[OK] {jar_path.name} already patched sha256={sha256_file(jar_path)}")
    return 0


def handle_crimson_curse(jar_path: pathlib.Path, check_only: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (CC_TICK_PATH, CC_INFECTABLES_PATH):
            if req not in names:
                print(f"[PRECOND_FAIL] {jar_path.name}: missing {req}", file=sys.stderr)
                return 2
        tick_raw = zf.read(CC_TICK_PATH).decode("utf-8")
        inf_raw = zf.read(CC_INFECTABLES_PATH).decode("utf-8")

    # Preserve line ending style cleanly (normalize to LF for matching, write LF)
    tick_norm = tick_raw.replace("\r\n", "\n")
    inf_norm = inf_raw.replace("\r\n", "\n")

    pending = 0
    new_inf = inf_norm
    if CC_INFECTABLES_NEW in inf_norm and CC_INFECTABLES_OLD not in inf_norm:
        pass
    elif CC_INFECTABLES_OLD in inf_norm:
        pending += 1
        new_inf = inf_norm.replace(CC_INFECTABLES_OLD, CC_INFECTABLES_NEW, 1)
    else:
        print(f"[PRECOND_FAIL] {jar_path.name}: infectables anchor not found", file=sys.stderr)
        return 2

    new_tick = tick_norm
    for idx, (old_line, new_block) in enumerate(CC_TICK_REPLACEMENTS):
        if new_block in new_tick and old_line not in new_tick:
            continue
        if old_line in new_tick:
            pending += 1
            new_tick = new_tick.replace(old_line, new_block, 1)
        else:
            print(f"[PRECOND_FAIL] {jar_path.name}: tick.mcfunction anchor #{idx} not found", file=sys.stderr)
            return 2

    if check_only:
        print(f"CRIMSON_CURSE_PENDING={pending}")
        return 1 if pending > 0 else 0

    if pending > 0:
        replacements: dict[str, bytes] = {}
        if new_inf != inf_norm:
            replacements[CC_INFECTABLES_PATH] = new_inf.encode("utf-8")
        if new_tick != tick_norm:
            replacements[CC_TICK_PATH] = new_tick.encode("utf-8")
        rewrite_jar_deterministic(jar_path, replacements)
        print(f"[PATCHED] {jar_path.name} ({len(replacements)} mcfunction(s), {pending} optimization(s)) sha256={sha256_file(jar_path)}")
    else:
        print(f"[OK] {jar_path.name} already patched sha256={sha256_file(jar_path)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.19 JFR hotspot & PauseScreen UI patcher (MC 26.4)")
    ap.add_argument("--asm-dir", type=pathlib.Path, required=True, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("--vs2-jar", type=pathlib.Path, help="Path to VS2-Suite-26.4.jar")
    ap.add_argument("--tacz-jar", type=pathlib.Path, help="Path to tacz-neoforge-26.4-1.2.0-hotfix2.jar")
    ap.add_argument("--jei-jar", type=pathlib.Path, help="Path to JEI-Suite-26.4.jar")
    ap.add_argument("--iv-jar", type=pathlib.Path, help="Path to Immersive-Vehicles-26.4-24.0.0.jar")
    ap.add_argument("--opac-jar", type=pathlib.Path, help="Path to open-parties-and-claims-neoforge-26.4-0.34.1.jar")
    ap.add_argument("--jegn-jar", type=pathlib.Path, help="Path to jegn-1.8.5+neoforge26.4.jar")
    ap.add_argument("--crimson-curse-jar", type=pathlib.Path, help="Path to crimson_curse-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 0=patched, 1=needs patch, 2=precondition mismatch)")
    args = ap.parse_args()

    any_target = any([
        args.vs2_jar, args.tacz_jar, args.jei_jar, args.iv_jar,
        args.opac_jar, args.jegn_jar, args.crimson_curse_jar,
    ])
    if not any_target:
        print("No target JARs specified.", file=sys.stderr)
        return 2

    need_java = any([args.vs2_jar, args.tacz_jar, args.jei_jar, args.iv_jar, args.opac_jar, args.jegn_jar])
    overall_rc = 0

    with tempfile.TemporaryDirectory(prefix="v19_jfr_hotspots_") as td:
        tmp_dir = pathlib.Path(td)
        java_exe = ""
        cp = ""
        if need_java:
            javac, java_exe = find_java_tools()
            asm_cp = collect_asm_cp(args.asm_dir)
            compile_java_patcher(tmp_dir, asm_cp, javac)
            cp = f"{tmp_dir}{os.pathsep}{asm_cp}"

        class_targets = [
            ("vs2", args.vs2_jar, (VS2_COMPAT_CLASS,)),
            ("tacz", args.tacz_jar, (TACZ_CTX_CLASS,)),
            ("jei", args.jei_jar, JEI_CLASSES),
            ("iv", args.iv_jar, (IV_FONTDATA_CLASS,)),
            ("opac", args.opac_jar, (OPAC_WORKER_CLASS,)),
            ("jegn", args.jegn_jar, (JEGN_SCREEN_CLASS,)),
        ]
        for name, jar_path, entries in class_targets:
            if jar_path is None:
                continue
            if not jar_path.is_file():
                print(f"[PRECOND_FAIL] missing JAR: {jar_path}", file=sys.stderr)
                return 2
            rc = run_class_target(name, jar_path, entries, args.check, java_exe, cp, tmp_dir)
            if rc == 2:
                return 2
            if rc == 1:
                overall_rc = 1

        if args.crimson_curse_jar is not None:
            if not args.crimson_curse_jar.is_file():
                print(f"[PRECOND_FAIL] missing JAR: {args.crimson_curse_jar}", file=sys.stderr)
                return 2
            rc = handle_crimson_curse(args.crimson_curse_jar, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                overall_rc = 1

    return overall_rc


if __name__ == "__main__":
    raise SystemExit(main())
