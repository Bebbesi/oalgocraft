#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for pack-wide IncompatibleClassChangeError fixes (MC 26.4).

Eliminates every class<->interface invocation mismatch discovered across all 215+ pack JARs:
1. arphex-26.4.jar (4 call sites — P0 live dedicated server crash):
   - SpiderBroodEntity$RangedAttackGoal.tick
   - SpiderMothLarvaeEntity$RangedAttackGoal.tick
   - SpiderMothSummonLarvaeEntity$RangedAttackGoal.tick
   - SpacedFollowOwnerGoal.tick
   Rewrites INVOKEVIRTUAL -> INVOKEINTERFACE on net/minecraft/world/entity/ai/control/LookControl.setLookAt(Entity, float, float)V.
2. AdAstra-Suite-26.4.jar (5 call sites):
   - OverlayRenderer.render: INVOKEVIRTUAL -> INVOKEINTERFACE on ClientCompat$MultiBufferSource$BufferSource.{getBuffer,endBatch}.
   - FlagContent.fromTag (2x): INVOKESTATIC(itf=true) -> INVOKESTATIC(itf=false) on Pass32Compat.tagAsString.
   - GlacianRam.mobInteract: INVOKEVIRTUAL -> INVOKEINTERFACE on net/minecraft/world/InteractionResult.consumesAction()Z.
3. VS2-Suite-26.4.jar (3 call sites):
   - MixinClientPacketListener.afterHandleTeleportEntity: INVOKEVIRTUAL -> INVOKEINTERFACE on InterpolationHandler.cancel()V.
   - VSGamePackets.registerHandlers$lambda$0$2:
     * Removes removed InterpolationHandler.setInterpolationLength(I)V via POP; POP.
     * Routes InterpolationHandler.interpolateTo(Vec3, float, float)V through static helper
       oalgo$interpolateTo(InterpolationHandler, Vec3, float, float)V calling
       InterpolationHandler.interpolateTo(PositionPath.of(Vec3), float, float, true).
4. pipez-neoforge-1.2.33+26.4.jar (1 call site):
   - ChemicalTag.contains(Chemical)Z: replaces removed INVOKEVIRTUAL mekanism/api/chemical/Chemical.is(TagKey)Z
     with an explicit bound-check + contents() iteration over this.tag (HolderSet$Named<Chemical>).

Strict bytecode precondition guards return exit code 2 on mismatch.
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

ARPHEX_CLASSES = (
    "net/arphex/entity/SpiderBroodEntity$RangedAttackGoal.class",
    "net/arphex/entity/SpiderMothLarvaeEntity$RangedAttackGoal.class",
    "net/arphex/entity/SpiderMothSummonLarvaeEntity$RangedAttackGoal.class",
    "net/arphex/entity/ai/SpacedFollowOwnerGoal.class",
)

ADASTRA_CLASSES = (
    "earth/terrarium/adastra/client/renderers/world/OverlayRenderer.class",
    "earth/terrarium/adastra/common/blockentities/flag/content/FlagContent.class",
    "earth/terrarium/adastra/common/entities/mob/GlacianRam.class",
)

VS2_CLASSES = (
    "org/valkyrienskies/mod/mixin/client/multiplayer/MixinClientPacketListener.class",
    "org/valkyrienskies/mod/common/networking/VSGamePackets.class",
)

PIPEZ_CLASSES = (
    "de/maxhenkel/pipez/utils/ChemicalTag.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class IccePatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String LOOK_CONTROL = "net/minecraft/world/entity/ai/control/LookControl";
    static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";
    static final String INTERP_HANDLER = "net/minecraft/world/entity/InterpolationHandler";
    static final String POSITION_PATH = "net/minecraft/world/entity/PositionPath";
    static final String PASS32_COMPAT = "earth/terrarium/adastra/compat264/Pass32Compat";
    static final String BUFFER_SOURCE = "earth/terrarium/adastra/compat264/ClientCompat$MultiBufferSource$BufferSource";
    static final String CHEMICAL = "mekanism/api/chemical/Chemical";
    static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    static final String HOLDER = "net/minecraft/core/Holder";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: IccePatcher <check|apply> <arphex|adastra|vs2|pipez> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = 0;
        switch (target) {
            case "arphex" -> {
                String[] cls = {
                    "net/arphex/entity/SpiderBroodEntity$RangedAttackGoal.class",
                    "net/arphex/entity/SpiderMothLarvaeEntity$RangedAttackGoal.class",
                    "net/arphex/entity/SpiderMothSummonLarvaeEntity$RangedAttackGoal.class",
                    "net/arphex/entity/ai/SpacedFollowOwnerGoal.class"
                };
                for (String c : cls) {
                    pending += processClass(inDir, outDir, c, checkOnly, IccePatcher::patchArphex);
                }
            }
            case "adastra" -> {
                pending += processClass(inDir, outDir,
                    "earth/terrarium/adastra/client/renderers/world/OverlayRenderer.class",
                    checkOnly, IccePatcher::patchAdAstraOverlay);
                pending += processClass(inDir, outDir,
                    "earth/terrarium/adastra/common/blockentities/flag/content/FlagContent.class",
                    checkOnly, IccePatcher::patchAdAstraFlag);
                pending += processClass(inDir, outDir,
                    "earth/terrarium/adastra/common/entities/mob/GlacianRam.class",
                    checkOnly, IccePatcher::patchAdAstraRam);
            }
            case "vs2" -> {
                pending += processClass(inDir, outDir,
                    "org/valkyrienskies/mod/mixin/client/multiplayer/MixinClientPacketListener.class",
                    checkOnly, IccePatcher::patchVs2Mixin);
                pending += processClass(inDir, outDir,
                    "org/valkyrienskies/mod/common/networking/VSGamePackets.class",
                    checkOnly, IccePatcher::patchVs2Packets);
            }
            case "pipez" -> {
                pending += processClass(inDir, outDir,
                    "de/maxhenkel/pipez/utils/ChemicalTag.class",
                    checkOnly, IccePatcher::patchPipezChemicalTag);
            }
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
            }
        }
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    @FunctionalInterface
    interface PatchFn {
        // returns 0 = already patched, 1 = patched (mutated cn), throws IllegalStateException on precondition failure
        int apply(ClassNode cn);
    }

    static int processClass(Path inDir, Path outDir, String rel, boolean checkOnly, PatchFn fn) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        byte[] raw = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, 0);
        int status;
        try {
            status = fn.apply(cn);
        } catch (IllegalStateException ex) {
            System.err.println("PRECOND_FAIL [" + rel + "]: " + ex.getMessage());
            System.exit(RC_PRECOND_FAIL);
            return 0;
        }
        if (status == 0) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        // Verify idempotency on resulting bytes immediately
        ClassNode verify = new ClassNode(Opcodes.ASM9);
        new ClassReader(outBytes).accept(verify, 0);
        if (fn.apply(verify) != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "]: post-patch verify did not report already patched");
            System.exit(RC_PRECOND_FAIL);
        }
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, outBytes);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + name + desc);
    }

    static int patchArphex(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LOOK_CONTROL.equals(mi.owner)
                && "setLookAt".equals(mi.name) && "(Lnet/minecraft/world/entity/Entity;FF)V".equals(mi.desc)) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && !mi.itf) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.itf = true;
                    orig++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && mi.itf) {
                    fixed++;
                }
            }
        }
        if (orig == 1 && fixed == 0) return 1;
        if (orig == 0 && fixed == 1) return 0;
        throw new IllegalStateException("Expected 1 LookControl.setLookAt call, found orig=" + orig + " fixed=" + fixed);
    }

    static int patchAdAstraOverlay(ClassNode cn) {
        MethodNode mn = findMethod(cn, "render", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/Camera;)V");
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && BUFFER_SOURCE.equals(mi.owner)
                && ("getBuffer".equals(mi.name) || "endBatch".equals(mi.name))) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && !mi.itf) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.itf = true;
                    orig++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && mi.itf) {
                    fixed++;
                }
            }
        }
        if (orig == 2 && fixed == 0) return 1;
        if (orig == 0 && fixed == 2) return 0;
        throw new IllegalStateException("Expected 2 BufferSource calls, found orig=" + orig + " fixed=" + fixed);
    }

    static int patchAdAstraFlag(ClassNode cn) {
        MethodNode mn = findMethod(cn, "fromTag", "(Lnet/minecraft/nbt/CompoundTag;)Learth/terrarium/adastra/common/blockentities/flag/content/FlagContent;");
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && PASS32_COMPAT.equals(mi.owner)
                && "tagAsString".equals(mi.name) && "(Lnet/minecraft/nbt/Tag;)Ljava/lang/String;".equals(mi.desc)
                && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                if (mi.itf) {
                    mi.itf = false;
                    orig++;
                } else {
                    fixed++;
                }
            }
        }
        if (orig == 2 && fixed == 0) return 1;
        if (orig == 0 && fixed == 2) return 0;
        throw new IllegalStateException("Expected 2 Pass32Compat.tagAsString calls, found orig=" + orig + " fixed=" + fixed);
    }

    static int patchAdAstraRam(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mobInteract", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && INTERACTION_RESULT.equals(mi.owner)
                && "consumesAction".equals(mi.name) && "()Z".equals(mi.desc)) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && !mi.itf) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.itf = true;
                    orig++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && mi.itf) {
                    fixed++;
                }
            }
        }
        if (orig == 1 && fixed == 0) return 1;
        if (orig == 0 && fixed == 1) return 0;
        throw new IllegalStateException("Expected 1 InteractionResult.consumesAction call, found orig=" + orig + " fixed=" + fixed);
    }

    static int patchVs2Mixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "afterHandleTeleportEntity", "(Lnet/minecraft/network/protocol/game/ClientboundTeleportEntityPacket;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        int orig = 0, fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && INTERP_HANDLER.equals(mi.owner)
                && "cancel".equals(mi.name) && "()V".equals(mi.desc)) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && !mi.itf) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.itf = true;
                    orig++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && mi.itf) {
                    fixed++;
                }
            }
        }
        if (orig == 1 && fixed == 0) return 1;
        if (orig == 0 && fixed == 1) return 0;
        throw new IllegalStateException("Expected 1 InterpolationHandler.cancel call, found orig=" + orig + " fixed=" + fixed);
    }

    static int patchVs2Packets(ClassNode cn) {
        MethodNode mn = findMethod(cn, "registerHandlers$lambda$0$2", "(Lorg/valkyrienskies/mod/common/networking/PacketEntityShipMotion;)Lkotlin/Unit;");
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if ("oalgo$interpolateTo".equals(m.name)
                && "(Lnet/minecraft/world/entity/InterpolationHandler;Lnet/minecraft/world/phys/Vec3;FF)V".equals(m.desc)) {
                hasHelper = true;
            }
        }
        MethodInsnNode setLenInsn = null;
        MethodInsnNode interpInsn = null;
        int helperCalls = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (INTERP_HANDLER.equals(mi.owner) && "setInterpolationLength".equals(mi.name)
                    && "(I)V".equals(mi.desc) && mi.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                    if (setLenInsn != null) throw new IllegalStateException("Multiple setInterpolationLength calls");
                    setLenInsn = mi;
                } else if (INTERP_HANDLER.equals(mi.owner) && "interpolateTo".equals(mi.name)
                    && "(Lnet/minecraft/world/phys/Vec3;FF)V".equals(mi.desc) && mi.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                    if (interpInsn != null) throw new IllegalStateException("Multiple interpolateTo calls");
                    interpInsn = mi;
                } else if (cn.name.equals(mi.owner) && "oalgo$interpolateTo".equals(mi.name)
                    && "(Lnet/minecraft/world/entity/InterpolationHandler;Lnet/minecraft/world/phys/Vec3;FF)V".equals(mi.desc)
                    && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                    helperCalls++;
                }
            }
        }
        if (hasHelper && helperCalls == 1 && setLenInsn == null && interpInsn == null) {
            return 0;
        }
        if (hasHelper || helperCalls != 0 || setLenInsn == null || interpInsn == null) {
            throw new IllegalStateException("Unexpected VSGamePackets state: hasHelper=" + hasHelper
                + " helperCalls=" + helperCalls + " setLen=" + (setLenInsn != null) + " interp=" + (interpInsn != null));
        }

        // Replace setInterpolationLength(I)V with POP; POP (consumes int, InterpolationHandler)
        InsnList dropLen = new InsnList();
        dropLen.add(new InsnNode(Opcodes.POP));
        dropLen.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(setLenInsn, dropLen);
        mn.instructions.remove(setLenInsn);

        // Replace interpolateTo(Vec3, float, float)V with INVOKESTATIC oalgo$interpolateTo
        MethodInsnNode callHelper = new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$interpolateTo",
            "(Lnet/minecraft/world/entity/InterpolationHandler;Lnet/minecraft/world/phys/Vec3;FF)V", false);
        mn.instructions.set(interpInsn, callHelper);

        // Add private static helper: h.interpolateTo(PositionPath.of(pos), yRot, xRot, true);
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$interpolateTo",
            "(Lnet/minecraft/world/entity/InterpolationHandler;Lnet/minecraft/world/phys/Vec3;FF)V",
            null, null);
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, POSITION_PATH, "of",
            "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/entity/PositionPath;", true));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 3));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, INTERP_HANDLER, "interpolateTo",
            "(Lnet/minecraft/world/entity/PositionPath;FFZ)Z", true));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 5;
        helper.maxLocals = 4;
        cn.methods.add(helper);
        return 1;
    }

    static int patchPipezChemicalTag(ClassNode cn) {
        MethodNode mn = findMethod(cn, "contains", "(Lmekanism/api/chemical/Chemical;)Z");
        boolean hasOldCall = false;
        boolean hasNewLoop = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (CHEMICAL.equals(mi.owner) && "is".equals(mi.name)
                    && "(Lnet/minecraft/tags/TagKey;)Z".equals(mi.desc)) {
                    hasOldCall = true;
                } else if (HOLDER_SET_NAMED.equals(mi.owner) && "contents".equals(mi.name)
                    && "()Ljava/util/List;".equals(mi.desc)) {
                    hasNewLoop = true;
                }
            }
        }
        if (!hasOldCall && hasNewLoop) return 0;
        if (!hasOldCall || hasNewLoop) {
            throw new IllegalStateException("Unexpected ChemicalTag.contains state: hasOld=" + hasOldCall + " hasNew=" + hasNewLoop);
        }

        // Rebuild contains(Chemical c):
        //   if (c == null || this.tag == null || !this.tag.isBound()) return false;
        //   Iterator<Holder<Chemical>> it = this.tag.contents().iterator();
        //   while (it.hasNext()) {
        //       Holder<Chemical> h = it.next();
        //       if (h != null && Objects.equals(h.value(), c)) return true;
        //   }
        //   return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lFalse = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        InsnList il = mn.instructions;

        // if (c == null) goto lFalse
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        // if (this.tag == null) goto lFalse
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tag", "Lnet/minecraft/core/HolderSet$Named;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        // if (!this.tag.isBound()) goto lFalse
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tag", "Lnet/minecraft/core/HolderSet$Named;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "isBound", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        // Iterator it = this.tag.contents().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tag", "Lnet/minecraft/core/HolderSet$Named;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "contents", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // loop header
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // lLoopEnd -> fall through to lFalse
        il.add(lLoopEnd);
        il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 2;
        mn.maxLocals = 4;
        return 1;
    }
}
'''


def find_jdk_bin() -> pathlib.Path:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        p = pathlib.Path(java_home) / "bin"
        if (p / "javac.exe").exists() or (p / "javac").exists():
            return p
    for root in [
        pathlib.Path(r"C:\Program Files\Eclipse Adoptium"),
        pathlib.Path(r"C:\Program Files\Java"),
    ]:
        if root.is_dir():
            for d in sorted(root.iterdir(), reverse=True):
                b = d / "bin"
                if (b / "javac.exe").exists():
                    return b
    javac = shutil.which("javac")
    if javac:
        return pathlib.Path(javac).parent
    raise RuntimeError("No JDK found (set JAVA_HOME)")


def find_asm_cp(asm_dir: str | None) -> str:
    dirs: list[pathlib.Path] = []
    if asm_dir:
        dirs.append(pathlib.Path(asm_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    user_home = pathlib.Path.home()
    dirs.append(user_home / ".gradle" / "caches")
    for d in dirs:
        if not d.is_dir():
            continue
        jars = sorted(
            {
                str(p)
                for p in d.rglob("asm*-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            }
        )
        if any("asm-tree-9." in j for j in jars) and any(
            os.path.basename(j).startswith("asm-9.") for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"No OW2 ASM 9.x jars found; pass --asm-dir (searched {dirs[:2]})")


def detect_target(jar_path: pathlib.Path) -> tuple[str, tuple[str, ...]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if all(c in names for c in ARPHEX_CLASSES):
        return "arphex", ARPHEX_CLASSES
    if all(c in names for c in ADASTRA_CLASSES):
        return "adastra", ADASTRA_CLASSES
    if all(c in names for c in VS2_CLASSES):
        return "vs2", VS2_CLASSES
    if all(c in names for c in PIPEZ_CLASSES):
        return "pipez", PIPEZ_CLASSES
    raise RuntimeError(f"Unrecognized target JAR (missing expected ICCE classes): {jar_path}")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda i: i.filename)
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for info in entries:
                    if info.is_dir():
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    zi = zipfile.ZipInfo(info.filename, date_time=ZIP_DT)
                    zi.compress_type = info.compress_type
                    zi.external_attr = 0o644 << 16
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Pack-wide MC 26.4 IncompatibleClassChangeError patcher")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches in-place deterministically")
    mode.add_argument("--check", action="store_true", help="Check whether patches are already applied (rc=0 clean, rc=1 pending, rc=2 precondition error)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("paths", nargs="+", help="Target JAR paths (arphex, AdAstra-Suite, VS2-Suite, pipez)")
    args = ap.parse_args()

    jdk = find_jdk_bin()
    javac = str(jdk / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_cp(args.asm_dir)

    overall_pending = 0
    with tempfile.TemporaryDirectory(prefix="icce_patch_") as td:
        td_path = pathlib.Path(td)
        src = td_path / "IccePatcher.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        build_dir = td_path / "build"
        build_dir.mkdir()
        subprocess.run([javac, "-cp", asm_cp, "-d", str(build_dir), str(src)], check=True)
        run_cp = f"{build_dir}{os.pathsep}{asm_cp}"

        for raw_p in args.paths:
            jar_path = pathlib.Path(raw_p)
            if not jar_path.is_file():
                print(f"ERROR: missing JAR {jar_path}", file=sys.stderr)
                return 2
            try:
                target, classes = detect_target(jar_path)
            except RuntimeError as ex:
                print(f"PRECOND_FAIL: {ex}", file=sys.stderr)
                return 2

            in_dir = td_path / f"in_{target}_{jar_path.stem}"
            out_dir = td_path / f"out_{target}_{jar_path.stem}"
            in_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(jar_path, "r") as zf:
                for cls in classes:
                    dst = in_dir / cls
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(cls))

            sub_mode = "check" if args.check else "apply"
            res = subprocess.run(
                [java, "-cp", run_cp, "IccePatcher", sub_mode, target, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if res.stdout:
                print(res.stdout.rstrip())
            if res.stderr:
                print(res.stderr.rstrip(), file=sys.stderr)
            if res.returncode == 2:
                return 2
            if res.returncode not in (0, 1):
                return res.returncode

            if args.check:
                if res.returncode == 1:
                    overall_pending += 1
            else:
                replacements: dict[str, bytes] = {}
                for cls in classes:
                    p = out_dir / cls
                    if p.exists():
                        replacements[cls] = p.read_bytes()
                if replacements:
                    rewrite_jar_deterministic(jar_path, replacements)
                    print(f"APPLIED {jar_path.name} ({target}): {len(replacements)} classes updated | sha256={sha256_file(jar_path)}")
                else:
                    print(f"NOOP {jar_path.name} ({target}): already patched | sha256={sha256_file(jar_path)}")

    if args.check and overall_pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
