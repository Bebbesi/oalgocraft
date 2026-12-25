#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for KotlinAddons-Suite-26.4.jar (Wave 3 Slice 18).

Fixes 4 proven bugs in `KotlinAddons-Suite-26.4.jar` (canonical: `merged-suites-v5`):
  1. `dev/hybridlabs/hapi/item/CreatureNetItem.interactLivingEntity(...)`:
     Missing `!entity.isRemoved()` and `!user.level().isClientSide()` guards — previously
     mutated the ItemStack and discarded the entity on both client and server (or on an
     already-removed entity), causing client desync and dupe risk.
     Returns `InteractionResult.PASS` if `entity.isRemoved()`, and `InteractionResult.SUCCESS`
     without mutating/removing on client side.
  2. `dev/hybridlabs/hapi/item/CreatureNetItem.use(...)`:
     Ignores the boolean return value of `ServerLevel.addFreshEntity(entity)` and
     unconditionally strips `storedEntity`, deleting the captured mob on UUID collision
     or cancelled spawn events. Adds `oalgo$addFreshOrFail(ServerLevel, Entity)` which
     regenerates the entity UUID if an entity with that UUID already exists in the level,
     then only strips `storedEntity` when `addFreshEntity` returns `true` (else returns
     `InteractionResult.FAIL`).
  3. `baunilla/primity/compat/ReliableRemoverCompat.findPrimityConfigFile()`:
     Guards `!Files.isDirectory(reliableRemoverConfigDir)` (returning `null`) and closes the
     `Stream<Path>` returned by `Files.walk(...)` in a proper `try/finally` with suppressed
     exception propagation so directory handles never leak.
  4. `com/possible_triangle/sliceanddice/block/slicer/SlicerBlockEntity`:
     - `consumeDurability()`: calls `this.setChanged(); this.sendData();` after
       `ItemStack.hurtAndBreak(...)` so both durability wear and tool breakage persist across
       chunk unloads and sync to clients (`SyncedBlockEntity.sendData()` alone does not mark
       the block entity dirty, and `tryProcessOnBelt` had no `setChanged()` / `sendData()`).
     - `continueWithPreviousRecipe()`: guards `this.currentRecipe == null` (returning `false`)
       before Kotlin's `Intrinsics.checkNotNullExpressionValue`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_game_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\KotlinAddons-Suite-26.4.jar")

TARGET_CLASSES = (
    "dev/hybridlabs/hapi/item/CreatureNetItem.class",
    "baunilla/primity/compat/ReliableRemoverCompat.class",
    "com/possible_triangle/sliceanddice/block/slicer/SlicerBlockEntity.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS18KotlinAddons {
    static final String NET_CLS = "dev/hybridlabs/hapi/item/CreatureNetItem";
    static final String RR_CLS = "baunilla/primity/compat/ReliableRemoverCompat";
    static final String SLICER_CLS = "com/possible_triangle/sliceanddice/block/slicer/SlicerBlockEntity";

    static final String MARKER_NET = "oalgo$addFreshOrFail";
    static final String MARKER_FIELD = "oalgo$S18_PATCHED";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. dev/hybridlabs/hapi/item/CreatureNetItem
    static byte[] patchCreatureNet(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, MARKER_NET)) return null;
        if (checkOnly) return new byte[0];

        // 1a. interactLivingEntity: guard entity.isRemoved() and user.level().isClientSide()
        MethodNode interact = findMethod(
            cn,
            "interactLivingEntity",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;"
                + "Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/InteractionHand;)"
                + "Lnet/minecraft/world/InteractionResult;"
        );
        AbstractInsnNode writeCall = null;
        for (AbstractInsnNode n = interact.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(NET_CLS)
                && fi.name.equals("Companion")) {
                AbstractInsnNode scan = fi.getNext();
                for (int k = 0; k < 8 && scan != null; k++, scan = scan.getNext()) {
                    if (scan instanceof MethodInsnNode mi
                        && mi.name.equals("writeEntityToNet")) {
                        writeCall = fi;
                        break;
                    }
                }
                if (writeCall != null) break;
            }
        }
        if (writeCall == null) {
            throw new IllegalStateException("Could not locate Companion.writeEntityToNet in interactLivingEntity");
        }
        LabelNode lNotRemoved = new LabelNode();
        LabelNode lServerSide = new LabelNode();
        Object[] interactLocals = new Object[]{
            NET_CLS,
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/entity/LivingEntity",
            "net/minecraft/world/InteractionHand",
            Opcodes.INTEGER
        };
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "isRemoved", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lNotRemoved));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult", "PASS",
            "Lnet/minecraft/world/InteractionResult$Pass;"));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lNotRemoved);
        guard.add(fNew(interactLocals, new Object[]{}));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level",
            "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lServerSide));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult", "SUCCESS",
            "Lnet/minecraft/world/InteractionResult$Success;"));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lServerSide);
        guard.add(fNew(interactLocals, new Object[]{}));
        interact.instructions.insertBefore(writeCall, guard);
        interact.localVariables = null;

        // 1b. use: replace addFreshEntity + POP with oalgo$addFreshOrFail + return FAIL on false
        MethodNode use = findMethod(
            cn,
            "use",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;"
                + "Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;"
        );
        MethodInsnNode addCall = null;
        for (AbstractInsnNode n = use.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("net/minecraft/server/level/ServerLevel")
                && mi.name.equals("addFreshEntity")
                && mi.desc.equals("(Lnet/minecraft/world/entity/Entity;)Z")) {
                addCall = mi;
                break;
            }
        }
        if (addCall == null) {
            throw new IllegalStateException("Could not locate ServerLevel.addFreshEntity in CreatureNetItem.use");
        }
        AbstractInsnNode popNode = addCall.getNext();
        while (popNode instanceof LineNumberNode || popNode instanceof LabelNode) popNode = popNode.getNext();
        if (popNode == null || popNode.getOpcode() != Opcodes.POP) {
            throw new IllegalStateException("Expected POP after ServerLevel.addFreshEntity in CreatureNetItem.use");
        }
        LabelNode lSpawnOk = new LabelNode();
        Object[] useOkLocals = new Object[]{
            NET_CLS,
            "net/minecraft/world/level/Level",
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/InteractionHand",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/component/CustomData",
            "java/util/Optional",
            "net/minecraft/world/phys/BlockHitResult",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/Direction",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/material/FluidState",
            "net/minecraft/world/entity/EntityType",
            "net/minecraft/world/entity/Entity"
        };
        InsnList rep = new InsnList();
        rep.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            NET_CLS,
            MARKER_NET,
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;)Z",
            false
        ));
        rep.add(new JumpInsnNode(Opcodes.IFNE, lSpawnOk));
        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionResult", "FAIL",
            "Lnet/minecraft/world/InteractionResult$Fail;"));
        rep.add(new InsnNode(Opcodes.ARETURN));
        rep.add(lSpawnOk);
        rep.add(fNew(useOkLocals, new Object[]{}));
        use.instructions.insertBefore(addCall, rep);
        use.instructions.remove(addCall);
        use.instructions.remove(popNode);
        use.localVariables = null;

        // Helper: private static boolean oalgo$addFreshOrFail(ServerLevel level, Entity entity)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            MARKER_NET,
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;)Z",
            null,
            null
        );
        InsnList hl = helper.instructions;
        LabelNode lAdd = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getUUID",
            "()Ljava/util/UUID;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntity",
            "(Ljava/util/UUID;)Lnet/minecraft/world/entity/Entity;", false));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lAdd));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getRandom",
            "()Lnet/minecraft/util/RandomSource;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "createInsecureUUID",
            "(Lnet/minecraft/util/RandomSource;)Ljava/util/UUID;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "setUUID",
            "(Ljava/util/UUID;)V", false));
        hl.add(lAdd);
        hl.add(fNew(new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/Entity"}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "addFreshEntity",
            "(Lnet/minecraft/world/entity/Entity;)Z", false));
        hl.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        return emitVerified(cn);
    }

    // 2. baunilla/primity/compat/ReliableRemoverCompat
    static byte[] patchReliableRemover(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_FIELD)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "findPrimityConfigFile", "()Ljava/nio/file/Path;");
        MethodInsnNode walkCall = null;
        MethodInsnNode toListCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (walkCall == null && n instanceof MethodInsnNode mi
                && mi.owner.equals("java/nio/file/Files") && mi.name.equals("walk")) {
                walkCall = mi;
            }
            if (walkCall != null && n instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("toList")) {
                toListCall = mi;
                break;
            }
        }
        if (walkCall == null || toListCall == null) {
            throw new IllegalStateException("Could not locate Files.walk(...).toList() in findPrimityConfigFile");
        }
        AbstractInsnNode storeList = toListCall.getNext();
        while (storeList instanceof LineNumberNode || storeList instanceof LabelNode) storeList = storeList.getNext();
        if (!(storeList instanceof VarInsnNode viStore) || viStore.getOpcode() != Opcodes.ASTORE || viStore.var != 1) {
            throw new IllegalStateException("Expected ASTORE 1 after Stream.toList() in findPrimityConfigFile");
        }

        // Guard: if (!Files.isDirectory(reliableRemoverConfigDir)) return null;
        LabelNode lWalkStart = new LabelNode();
        InsnList head = new InsnList();
        head.add(new FieldInsnNode(Opcodes.GETSTATIC, RR_CLS, "reliableRemoverConfigDir", "Ljava/nio/file/Path;"));
        head.add(new InsnNode(Opcodes.ICONST_0));
        head.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "isDirectory",
            "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
        head.add(new JumpInsnNode(Opcodes.IFNE, lWalkStart));
        head.add(new InsnNode(Opcodes.ACONST_NULL));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(lWalkStart);
        head.add(fNew(new Object[]{RR_CLS}, new Object[]{}));
        mn.instructions.insertBefore(mn.instructions.getFirst(), head);

        // Wrap stream (local 2) in try/finally with close + suppressed exception handling.
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseTryStart = new LabelNode();
        LabelNode lCloseTryEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lAfterClose = new LabelNode();

        mn.instructions.insert(walkCall, new InsnNode(Opcodes.DUP));
        AbstractInsnNode dupNode = walkCall.getNext();
        InsnList saveStream = new InsnList();
        saveStream.add(new VarInsnNode(Opcodes.ASTORE, 2));
        saveStream.add(lTryStart);
        mn.instructions.insert(dupNode, saveStream);

        InsnList closeFlow = new InsnList();
        closeFlow.add(lTryEnd);
        closeFlow.add(new VarInsnNode(Opcodes.ALOAD, 2));
        closeFlow.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        closeFlow.add(new JumpInsnNode(Opcodes.GOTO, lAfterClose));

        closeFlow.add(lCatch);
        closeFlow.add(fNew(new Object[]{RR_CLS, Opcodes.TOP, "java/util/stream/Stream"}, new Object[]{"java/lang/Throwable"}));
        closeFlow.add(new VarInsnNode(Opcodes.ASTORE, 3));
        closeFlow.add(lCloseTryStart);
        closeFlow.add(new VarInsnNode(Opcodes.ALOAD, 2));
        closeFlow.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        closeFlow.add(lCloseTryEnd);
        closeFlow.add(new JumpInsnNode(Opcodes.GOTO, lRethrow));

        closeFlow.add(lCloseCatch);
        closeFlow.add(fNew(new Object[]{RR_CLS, Opcodes.TOP, "java/util/stream/Stream", "java/lang/Throwable"}, new Object[]{"java/lang/Throwable"}));
        closeFlow.add(new VarInsnNode(Opcodes.ASTORE, 4));
        closeFlow.add(new VarInsnNode(Opcodes.ALOAD, 3));
        closeFlow.add(new VarInsnNode(Opcodes.ALOAD, 4));
        closeFlow.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));

        closeFlow.add(lRethrow);
        closeFlow.add(fNew(new Object[]{RR_CLS, Opcodes.TOP, "java/util/stream/Stream", "java/lang/Throwable"}, new Object[]{}));
        closeFlow.add(new VarInsnNode(Opcodes.ALOAD, 3));
        closeFlow.add(new InsnNode(Opcodes.ATHROW));

        closeFlow.add(lAfterClose);
        closeFlow.add(fNew(new Object[]{RR_CLS, "java/util/List", "java/util/stream/Stream"}, new Object[]{}));

        mn.instructions.insert(viStore, closeFlow);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCloseTryStart, lCloseTryEnd, lCloseCatch, null));
        mn.localVariables = null;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER_FIELD, "Z", null, Integer.valueOf(1)));
        return emitVerified(cn);
    }

    // 3. com/possible_triangle/sliceanddice/block/slicer/SlicerBlockEntity
    static byte[] patchSlicer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_FIELD)) return null;
        if (checkOnly) return new byte[0];

        // 3a. consumeDurability: call this.setChanged(); this.sendData(); right after hurtAndBreak
        MethodNode consume = findMethod(cn, "consumeDurability", "()V");
        MethodInsnNode hurtCall = null;
        for (AbstractInsnNode n = consume.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/item/ItemStack")
                && mi.name.equals("hurtAndBreak")) {
                hurtCall = mi;
                break;
            }
        }
        if (hurtCall == null) {
            throw new IllegalStateException("Could not locate ItemStack.hurtAndBreak in SlicerBlockEntity.consumeDurability");
        }
        InsnList dirtySync = new InsnList();
        dirtySync.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dirtySync.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLICER_CLS, "setChanged", "()V", false));
        dirtySync.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dirtySync.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLICER_CLS, "sendData", "()V", false));
        consume.instructions.insert(hurtCall, dirtySync);
        consume.localVariables = null;

        // 3b. continueWithPreviousRecipe: return false if this.currentRecipe == null
        MethodNode cont = findMethod(cn, "continueWithPreviousRecipe", "()Z");
        FieldInsnNode curGet = null;
        for (AbstractInsnNode n = cont.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETFIELD
                && fi.owner.equals(SLICER_CLS)
                && fi.name.equals("currentRecipe")) {
                curGet = fi;
                break;
            }
        }
        if (curGet == null) {
            throw new IllegalStateException("Could not locate GETFIELD currentRecipe in continueWithPreviousRecipe");
        }
        LabelNode lNonNull = new LabelNode();
        InsnList nullGuard = new InsnList();
        nullGuard.add(new InsnNode(Opcodes.DUP));
        nullGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        nullGuard.add(new InsnNode(Opcodes.POP));
        nullGuard.add(new InsnNode(Opcodes.POP));
        nullGuard.add(new InsnNode(Opcodes.ICONST_0));
        nullGuard.add(new InsnNode(Opcodes.IRETURN));
        nullGuard.add(lNonNull);
        nullGuard.add(fNew(new Object[]{SLICER_CLS}, new Object[]{SLICER_CLS, "net/minecraft/world/item/crafting/Recipe"}));
        cont.instructions.insert(curGet, nullGuard);
        cont.localVariables = null;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER_FIELD, "Z", null, Integer.valueOf(1)));
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            throw new IllegalArgumentException("Expected mode apply|check, got: " + mode);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] files = {
            "dev/hybridlabs/hapi/item/CreatureNetItem.class",
            "baunilla/primity/compat/ReliableRemoverCompat.class",
            "com/possible_triangle/sliceanddice/block/slicer/SlicerBlockEntity.class"
        };
        int pending = 0;
        for (int i = 0; i < files.length; i++) {
            String f = files[i];
            byte[] in = Files.readAllBytes(inDir.resolve(f));
            byte[] out = switch (i) {
                case 0 -> patchCreatureNet(in, checkOnly);
                case 1 -> patchReliableRemover(in, checkOnly);
                case 2 -> patchSlicer(in, checkOnly);
                default -> throw new AssertionError();
            };
            if (out != null) {
                pending++;
                if (!checkOnly) {
                    Path target = outDir.resolve(f);
                    Files.createDirectories(target.getParent());
                    Files.write(target, out);
                }
            }
        }
        System.out.println("PENDING=" + pending);
        if (checkOnly && pending > 0) System.exit(2);
    }
}
"""


def _run_asm(mode: str, jar_path: Path, asm_dir: Path | None = None) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s18_kt_") as tmp_s:
        tmp = Path(tmp_s)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        cls_dir = tmp / "cls"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()
        src = tmp / "PatchS18KotlinAddons.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
        subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(src)], check=True)
        res = subprocess.run(
            [java, "-cp", f"{cls_dir};{asm_cp}", "PatchS18KotlinAddons", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.returncode not in (0, 2) or (mode == "apply" and res.returncode != 0):
            raise RuntimeError(f"ASM {mode} failed rc={res.returncode}\n{res.stdout}\n{res.stderr}")
        replacements: dict[str, bytes] = {}
        if mode == "apply":
            for rel in TARGET_CLASSES:
                p = out_dir / rel
                if p.exists():
                    replacements[rel] = p.read_bytes()
        return res.returncode, replacements


def verify_hotspot(jar_path: Path) -> bool:
    import os

    java = find_java_tool("java")
    sep = ";" if sys.platform == "win32" else ":"
    override_cp = os.environ.get("OALGO_VERIFY_CP")
    game_cp = override_cp if override_cp else find_game_classpath()
    cp = f"{jar_path}{sep}{game_cp}"
    probe_src = r"""
public class VerifyS18Kt {
    public static void main(String[] args) throws Throwable {
        ClassLoader cl = VerifyS18Kt.class.getClassLoader();
        for (String name : args) {
            Class<?> c = Class.forName(name, false, cl);
            c.getDeclaredMethods();
            c.getDeclaredConstructors();
            c.getDeclaredFields();
            System.out.println("VERIFIED " + name);
        }
    }
}
"""
    javac = find_java_tool("javac")
    with tempfile.TemporaryDirectory(prefix="s18_kt_ver_") as tmp_s:
        tmp = Path(tmp_s)
        src = tmp / "VerifyS18Kt.java"
        src.write_text(probe_src, encoding="utf-8")
        subprocess.run([javac, "-d", str(tmp), str(src)], check=True)
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        argfile = tmp / "cp.arg"
        full_cp = f"{tmp}{sep}{cp}".replace("\\", "/")
        argfile.write_text(f"-cp\n\"{full_cp}\"\n", encoding="utf-8")
        res = subprocess.run(
            [java, "-Xverify:all", f"@{argfile}", "VerifyS18Kt", *cls_names],
            capture_output=True,
            text=True,
        )
        print(res.stdout.strip())
        if res.returncode != 0:
            print(res.stderr.strip(), file=sys.stderr)
            return False
        return True


def _zip_stats(jar_path: Path) -> tuple[int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij: list[str] = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                import io
                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as nj:
                    if nj.testzip() is not None:
                        bad_jij.append(n)
        return dups, bad_jij


def apply_jar(jar_path: Path, asm_dir: Path | None = None) -> int:
    rc, reps = _run_asm("apply", jar_path, asm_dir)
    if not reps:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, reps)
    verify_zip_integrity(jar_path)
    dups, bad_jij = _zip_stats(jar_path)
    print(f"PATCHED {jar_path.name} ({len(reps)} classes) sha256={sha256_file(jar_path)} dups={dups} bad_jij={bad_jij}")
    return 0 if dups == 0 and not bad_jij else 1


def check_jar(jar_path: Path, asm_dir: Path | None = None) -> int:
    rc, _ = _run_asm("check", jar_path, asm_dir)
    if rc == 0:
        print(f"PATCHED {jar_path.name} (pending=0, already={len(TARGET_CLASSES)})")
        return 0
    print(f"UNPATCHED {jar_path.name}")
    return 1


def self_test(jar_path: Path, asm_dir: Path | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="s18_kt_test_") as tmp_s:
        tmp = Path(tmp_s)
        j1 = tmp / "a.jar"
        j2 = tmp / "b.jar"
        shutil.copy2(jar_path, j1)
        apply_jar(j1, asm_dir)
        h1 = sha256_file(j1)
        shutil.copy2(j1, j2)
        apply_jar(j2, asm_dir)
        h2 = sha256_file(j2)
        idem = h1 == h2 and check_jar(j1, asm_dir) == 0

        j3 = tmp / "c.jar"
        shutil.copy2(jar_path, j3)
        apply_jar(j3, asm_dir)
        det = sha256_file(j3) == h1

        # Negative test: corrupt class signature/check should detect unpatched if stripped or missing
        j4 = tmp / "neg.jar"
        with zipfile.ZipFile(j1, "r") as zin, zipfile.ZipFile(j4, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename == TARGET_CLASSES[0]:
                    continue
                zout.writestr(info, zin.read(info.filename))
        neg = False
        try:
            check_jar(j4, asm_dir)
        except Exception:
            neg = True

        verify_zip_integrity(j1)
        dups, bad_jij = _zip_stats(j1)
        jvm_ok = verify_hotspot(j1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip=None dups={dups} bad_jij={bad_jij} JVM={jvm_ok}")
        return 0 if (idem and det and neg and dups == 0 and not bad_jij and jvm_ok) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    parser.add_argument("--asm-dir", type=Path, default=None)
    args = parser.parse_args()
    if args.apply:
        return apply_jar(args.jar, args.asm_dir)
    if args.check:
        return check_jar(args.jar, args.asm_dir)
    return self_test(args.jar, args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
