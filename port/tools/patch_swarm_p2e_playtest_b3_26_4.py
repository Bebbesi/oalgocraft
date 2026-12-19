#!/usr/bin/env python3
"""Swarm Phase 2e (#354) Playtest B3 bug-fix ASM patcher for MC 26.4.

Fixes the 2 verified runtime bugs caught in Playtest B3 across 2 owned jars:

  1. ars_nouveau-26.4-5.14.0.jar
     - com/hollingsworth/arsnouveau/api/recipe/CraftingManager::read
       (HolderLookup$Provider, CompoundTag):
       CraftingManager.write omits "output_stack" whenever outputStack.isEmpty()
       (every newly placed idle WixieCauldronTile and every PotionCraftingManager),
       while read unconditionally called ANCodecs.decode(provider, ItemStack.CODEC,
       tag.getCompoundOrEmpty("output_stack")), crashing on MapLike[{}] with
       IllegalStateException: No key id in MapLike[{}] and disconnecting clients
       in ClientPacketListener.handleBlockEntityData.
       Fix: read outTag = tag.getCompoundOrEmpty("output_stack"); if outTag.isEmpty()
       or !outTag.contains("id"), assign ItemStack.EMPTY; otherwise decode via
       ANCodecs.decode(provider, ItemStack.OPTIONAL_CODEC, outTag).
       Preserves all 3 STORED nested JiJ jars byte-for-byte.

  2. Immersive-Suite-26.4.jar
     - net/conczin/immersive_optimization/NeoForgeForcedChunkLookup::getForcedChunks
       (ServerLevel):
       TickScheduler$Worker invokes getForcedChunks off-thread, calling
       TicketStorage.getAllChunksWithTicketThat over an unsynchronized fastutil
       Long2ObjectOpenHashMap mutated by Server thread, throwing NPE ("this.wrapped"
       is null) (and risking CME / IndexOutOfBoundsException / NoSuchElementException)
       which TickScheduler$Worker does not suppress for NPE.
       Fix: add private final synthetic Map oalgo$lastGood initialized in <init> to
       Collections.synchronizedMap(new WeakHashMap<>()) (no dimension-unload leak),
       move original body to private synthetic oalgo$getForcedChunksRaw(ServerLevel),
       and wrap getForcedChunks in a 3-attempt retry catching
       NullPointerException | ConcurrentModificationException |
       IndexOutOfBoundsException | NoSuchElementException; return null level as
       LongSets.EMPTY_SET, cache immutable snapshots (LongSets.EMPTY_SET when empty,
       else LongSets.unmodifiable(result)) per ServerLevel on success, and fall back
       to the last-known-good cached set (or LongSets.EMPTY_SET) if all retries race.

Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames), atomic replacement with
retry, and ZIP_DEFLATED level 6 while preserving ZIP_STORED entries (nested jars,
.ogg files, etc.) with exact file_size and CRC32.

Usage:
  python port/tools/patch_swarm_p2e_playtest_b3_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_p2e_playtest_b3_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
IMM_JAR = "Immersive-Suite-26.4.jar"

# (key, outer_jar, class_entry)
TARGETS: tuple[tuple[str, str, str], ...] = (
    ("ars_crafting_mgr", ARS_JAR, "com/hollingsworth/arsnouveau/api/recipe/CraftingManager.class"),
    ("imm_forced_chunks", IMM_JAR, "net/conczin/immersive_optimization/NeoForgeForcedChunkLookup.class"),
)
OWNED_JARS = frozenset(jar for _, jar, _ in TARGETS)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SwarmP2ePlaytestB3AsmPatcher {
    // --- ars_nouveau CraftingManager ---
    private static final String CM_OWNER = "com/hollingsworth/arsnouveau/api/recipe/CraftingManager";
    private static final String PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    private static final String PROVIDER_DESC = "L" + PROVIDER + ";";
    private static final String COMPOUND = "net/minecraft/nbt/CompoundTag";
    private static final String COMPOUND_DESC = "L" + COMPOUND + ";";
    private static final String TAG_DESC = "Lnet/minecraft/nbt/Tag;";
    private static final String ITEMSTACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEMSTACK_DESC = "L" + ITEMSTACK + ";";
    private static final String CODEC_DESC = "Lcom/mojang/serialization/Codec;";
    private static final String ANCODECS = "com/hollingsworth/arsnouveau/common/util/ANCodecs";
    private static final String NBTUTIL = "com/hollingsworth/arsnouveau/api/util/NBTUtil";
    private static final String CM_READ_DESC = "(" + PROVIDER_DESC + COMPOUND_DESC + ")V";
    private static final String AN_DECODE_DESC = "(" + PROVIDER_DESC + CODEC_DESC + TAG_DESC + ")Ljava/lang/Object;";
    private static final String NBT_READ_ITEMS_DESC = "(" + PROVIDER_DESC + COMPOUND_DESC + "Ljava/lang/String;)Ljava/util/List;";

    // --- immersive_optimization NeoForgeForcedChunkLookup ---
    private static final String FCL_OWNER = "net/conczin/immersive_optimization/NeoForgeForcedChunkLookup";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String SERVER_LEVEL_DESC = "L" + SERVER_LEVEL + ";";
    private static final String LONGSET = "it/unimi/dsi/fastutil/longs/LongSet";
    private static final String LONGSET_DESC = "L" + LONGSET + ";";
    private static final String LONGSETS = "it/unimi/dsi/fastutil/longs/LongSets";
    private static final String EMPTY_SET_DESC = "Lit/unimi/dsi/fastutil/longs/LongSets$EmptySet;";
    private static final String TICKET_ACCESSOR = "net/conczin/immersive_optimization/mixin/TicketStorageAccessor";
    private static final String FCL_DESC = "(" + SERVER_LEVEL_DESC + ")" + LONGSET_DESC;
    private static final String FCL_RAW = "oalgo$getForcedChunksRaw";
    private static final String FCL_CACHE_FIELD = "oalgo$lastGood";
    private static final String MAP_OWNER = "java/util/Map";
    private static final String MAP_DESC = "Ljava/util/Map;";
    private static final String WEAK_MAP = "java/util/WeakHashMap";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String RUNTIME_EX = "java/lang/RuntimeException";
    private static final String[] CAUGHT_EXCEPTIONS = {
        "java/lang/NullPointerException",
        "java/util/ConcurrentModificationException",
        "java/lang/IndexOutOfBoundsException",
        "java/util/NoSuchElementException",
    };

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2ePlaytestB3AsmPatcher (--check|--apply) (<key> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        for (int i = 1; i < args.length; i += 2) {
            String key = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            int changed;
            try {
                changed = dispatch(key, cn);
            } catch (RuntimeException ex) {
                System.err.println("ERROR|" + key + "|" + ex.getMessage());
                System.exit(2);
                return;
            }

            if (changed == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + changed);
            } else {
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(clsPath, cw.toByteArray());
                System.out.println("PATCHED|" + key + "|" + changed);
            }
        }
    }

    private static int dispatch(String key, ClassNode cn) {
        switch (key) {
            case "ars_crafting_mgr":
                return patchCraftingManager(cn);
            case "imm_forced_chunks":
                return patchForcedChunkLookup(cn);
            default:
                throw new IllegalArgumentException("Unknown target key: " + key);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode && n.getOpcode() == op && ((VarInsnNode) n).var == var;
    }

    private static boolean isLdc(AbstractInsnNode n, String val) {
        return n instanceof LdcInsnNode && val.equals(((LdcInsnNode) n).cst);
    }

    private static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof FieldInsnNode) || n.getOpcode() != op) {
            return false;
        }
        FieldInsnNode f = (FieldInsnNode) n;
        return owner.equals(f.owner) && name.equals(f.name) && desc.equals(f.desc);
    }

    private static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode) || n.getOpcode() != op) {
            return false;
        }
        MethodInsnNode m = (MethodInsnNode) n;
        return owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc);
    }

    private static boolean isType(AbstractInsnNode n, int op, String desc) {
        return n instanceof TypeInsnNode && n.getOpcode() == op && desc.equals(((TypeInsnNode) n).desc);
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode m = (MethodInsnNode) n;
                if (owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasFieldOp(MethodNode mn, int op, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isField(n, op, owner, name, desc)) {
                return true;
            }
        }
        return false;
    }

    private static int patchCraftingManager(ClassNode cn) {
        if (!CM_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "read", CM_READ_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing CraftingManager.read" + CM_READ_DESC);
        }
        boolean hasCodec = hasFieldOp(mn, Opcodes.GETSTATIC, ITEMSTACK, "CODEC", CODEC_DESC);
        boolean hasOptCodec = hasFieldOp(mn, Opcodes.GETSTATIC, ITEMSTACK, "OPTIONAL_CODEC", CODEC_DESC);
        boolean hasEmpty = hasFieldOp(mn, Opcodes.GETSTATIC, ITEMSTACK, "EMPTY", ITEMSTACK_DESC);
        boolean hasIsEmpty = hasMethodCall(mn, COMPOUND, "isEmpty", "()Z");
        boolean hasContains = hasMethodCall(mn, COMPOUND, "contains", "(Ljava/lang/String;)Z");
        boolean hasGetCompound = hasMethodCall(mn, COMPOUND, "getCompoundOrEmpty", "(Ljava/lang/String;)" + COMPOUND_DESC);
        boolean hasDecode = hasMethodCall(mn, ANCODECS, "decode", AN_DECODE_DESC);

        if (!hasCodec && hasOptCodec && hasEmpty && hasIsEmpty && hasContains && hasGetCompound && hasDecode) {
            return 0;
        }

        List<AbstractInsnNode> insns = realInsns(mn);
        boolean origShape = insns.size() == 22
            && isVar(insns.get(0), Opcodes.ALOAD, 0)
            && isVar(insns.get(1), Opcodes.ALOAD, 1)
            && isField(insns.get(2), Opcodes.GETSTATIC, ITEMSTACK, "CODEC", CODEC_DESC)
            && isVar(insns.get(3), Opcodes.ALOAD, 2)
            && isLdc(insns.get(4), "output_stack")
            && isMethod(insns.get(5), Opcodes.INVOKEVIRTUAL, COMPOUND, "getCompoundOrEmpty", "(Ljava/lang/String;)" + COMPOUND_DESC)
            && isMethod(insns.get(6), Opcodes.INVOKESTATIC, ANCODECS, "decode", AN_DECODE_DESC)
            && isType(insns.get(7), Opcodes.CHECKCAST, ITEMSTACK)
            && isField(insns.get(8), Opcodes.PUTFIELD, CM_OWNER, "outputStack", ITEMSTACK_DESC)
            && isVar(insns.get(9), Opcodes.ALOAD, 0)
            && isVar(insns.get(10), Opcodes.ALOAD, 1)
            && isVar(insns.get(11), Opcodes.ALOAD, 2)
            && isLdc(insns.get(12), "progress")
            && isMethod(insns.get(13), Opcodes.INVOKESTATIC, NBTUTIL, "readItems", NBT_READ_ITEMS_DESC)
            && isField(insns.get(14), Opcodes.PUTFIELD, CM_OWNER, "neededItems", "Ljava/util/List;")
            && isVar(insns.get(15), Opcodes.ALOAD, 0)
            && isVar(insns.get(16), Opcodes.ALOAD, 1)
            && isVar(insns.get(17), Opcodes.ALOAD, 2)
            && isLdc(insns.get(18), "refund")
            && isMethod(insns.get(19), Opcodes.INVOKESTATIC, NBTUTIL, "readItems", NBT_READ_ITEMS_DESC)
            && isField(insns.get(20), Opcodes.PUTFIELD, CM_OWNER, "remainingItems", "Ljava/util/List;")
            && insns.get(21).getOpcode() == Opcodes.RETURN;

        if (!origShape || (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty())) {
            throw new IllegalStateException("Unexpected CraftingManager.read bytecode (insns=" + insns.size() + ")");
        }

        InsnList il = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        LabelNode lAfter = new LabelNode();
        LabelNode lRefund = new LabelNode();
        LabelNode lEnd = new LabelNode();
        Object[] locals4 = new Object[] { CM_OWNER, PROVIDER, COMPOUND, COMPOUND };

        il.add(lStart);
        il.add(new LineNumberNode(108, lStart));
        // CompoundTag outTag = tag.getCompoundOrEmpty("output_stack");
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("output_stack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "getCompoundOrEmpty", "(Ljava/lang/String;)" + COMPOUND_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // if (outTag.isEmpty() || !outTag.contains("id")) goto lEmpty;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("id"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND, "contains", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        // this.outputStack = (ItemStack) ANCodecs.decode(provider, ItemStack.OPTIONAL_CODEC, outTag);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMSTACK, "OPTIONAL_CODEC", CODEC_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ANCODECS, "decode", AN_DECODE_DESC, false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEMSTACK));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CM_OWNER, "outputStack", ITEMSTACK_DESC));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfter));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, locals4.length, locals4, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMSTACK, "EMPTY", ITEMSTACK_DESC));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CM_OWNER, "outputStack", ITEMSTACK_DESC));

        il.add(lAfter);
        il.add(new FrameNode(Opcodes.F_NEW, locals4.length, locals4, 0, new Object[0]));
        il.add(new LineNumberNode(109, lAfter));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("progress"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NBTUTIL, "readItems", NBT_READ_ITEMS_DESC, false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CM_OWNER, "neededItems", "Ljava/util/List;"));

        il.add(lRefund);
        il.add(new LineNumberNode(110, lRefund));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("refund"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NBTUTIL, "readItems", NBT_READ_ITEMS_DESC, false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CM_OWNER, "remainingItems", "Ljava/util/List;"));

        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lEnd);

        mn.instructions.clear();
        mn.instructions.add(il);
        mn.localVariables = new ArrayList<>();
        mn.localVariables.add(new LocalVariableNode("this", "L" + CM_OWNER + ";", null, lStart, lEnd, 0));
        mn.localVariables.add(new LocalVariableNode("provider", PROVIDER_DESC, null, lStart, lEnd, 1));
        mn.localVariables.add(new LocalVariableNode("tag", COMPOUND_DESC, null, lStart, lEnd, 2));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        return 1;
    }

    private static int patchForcedChunkLookup(ClassNode cn) {
        if (!FCL_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode init = findMethod(cn, "<init>", "()V");
        MethodNode getFc = findMethod(cn, "getForcedChunks", FCL_DESC);
        MethodNode rawFc = findMethod(cn, FCL_RAW, FCL_DESC);
        if (init == null || getFc == null) {
            throw new IllegalStateException("Missing <init> or getForcedChunks in " + cn.name);
        }
        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (FCL_CACHE_FIELD.equals(fn.name) && MAP_DESC.equals(fn.desc)) {
                hasField = true;
                break;
            }
        }
        boolean initPuts = hasFieldOp(init, Opcodes.PUTFIELD, FCL_OWNER, FCL_CACHE_FIELD, MAP_DESC);
        boolean callsRaw = hasMethodCall(getFc, FCL_OWNER, FCL_RAW, FCL_DESC);

        if (hasField && rawFc != null && initPuts && callsRaw) {
            Set<String> caught = new HashSet<>();
            if (getFc.tryCatchBlocks != null) {
                for (TryCatchBlockNode tcb : getFc.tryCatchBlocks) {
                    if (tcb.type != null) {
                        caught.add(tcb.type);
                    }
                }
            }
            for (String ex : CAUGHT_EXCEPTIONS) {
                if (!caught.contains(ex)) {
                    throw new IllegalStateException("Patched getForcedChunks missing catch for " + ex);
                }
            }
            if (!hasMethodCall(rawFc, TICKET_ACCESSOR, "immersiveOptimization$getChunksWithTicketThat",
                    "(Ljava/util/function/Predicate;)" + LONGSET_DESC)) {
                throw new IllegalStateException("Patched " + FCL_RAW + " missing TicketStorageAccessor call");
            }
            return 0;
        }

        if (hasField || rawFc != null || initPuts || callsRaw) {
            throw new IllegalStateException("Partially patched NeoForgeForcedChunkLookup state");
        }

        List<AbstractInsnNode> initInsns = realInsns(init);
        boolean origInit = initInsns.size() == 3
            && isVar(initInsns.get(0), Opcodes.ALOAD, 0)
            && isMethod(initInsns.get(1), Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V")
            && initInsns.get(2).getOpcode() == Opcodes.RETURN;
        if (!origInit) {
            throw new IllegalStateException("Unexpected NeoForgeForcedChunkLookup.<init> bytecode (insns=" + initInsns.size() + ")");
        }

        boolean origGet = hasMethodCall(getFc, SERVER_LEVEL, "getForceLoadedChunks", "()" + LONGSET_DESC)
            && hasMethodCall(getFc, TICKET_ACCESSOR, "immersiveOptimization$getChunksWithTicketThat",
                "(Ljava/util/function/Predicate;)" + LONGSET_DESC)
            && (getFc.tryCatchBlocks == null || getFc.tryCatchBlocks.isEmpty());
        if (!origGet) {
            throw new IllegalStateException("Unexpected NeoForgeForcedChunkLookup.getForcedChunks bytecode");
        }

        // 1. Add private final synthetic Map oalgo$lastGood;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            FCL_CACHE_FIELD,
            MAP_DESC,
            null,
            null
        ));

        // 2. Initialize oalgo$lastGood = Collections.synchronizedMap(new WeakHashMap<>()) in <init>.
        InsnList initPatch = new InsnList();
        initPatch.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initPatch.add(new TypeInsnNode(Opcodes.NEW, WEAK_MAP));
        initPatch.add(new InsnNode(Opcodes.DUP));
        initPatch.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_MAP, "<init>", "()V", false));
        initPatch.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTIONS, "synchronizedMap", "(" + MAP_DESC + ")" + MAP_DESC, false));
        initPatch.add(new FieldInsnNode(Opcodes.PUTFIELD, FCL_OWNER, FCL_CACHE_FIELD, MAP_DESC));
        init.instructions.insertBefore(initInsns.get(2), initPatch);
        init.maxStack = 0;
        init.maxLocals = 0;

        // 3. Rename original getForcedChunks to private synthetic oalgo$getForcedChunksRaw.
        int origIdx = cn.methods.indexOf(getFc);
        getFc.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        getFc.name = FCL_RAW;

        // 4. Add guarded public getForcedChunks wrapper with retry + WeakHashMap last-known-good cache.
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC, "getForcedChunks", FCL_DESC, null, null);
        InsnList il = wrapper.instructions;
        LabelNode lStart = new LabelNode();
        LabelNode lInit = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lWrap = new LabelNode();
        LabelNode lCache = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lRetEmpty = new LabelNode();
        LabelNode lEnd = new LabelNode();

        Object[] loc2 = new Object[] { FCL_OWNER, SERVER_LEVEL };
        Object[] loc3 = new Object[] { FCL_OWNER, SERVER_LEVEL, Opcodes.INTEGER };
        Object[] loc4 = new Object[] { FCL_OWNER, SERVER_LEVEL, Opcodes.INTEGER, LONGSET };

        il.add(lStart);
        // if (level == null) return LongSets.EMPTY_SET;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInit));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LONGSETS, "EMPTY_SET", EMPTY_SET_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));

        // int attempt = 0;
        il.add(lInit);
        il.add(new FrameNode(Opcodes.F_NEW, loc2.length, loc2, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));

        // while (attempt < 3)
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, loc3.length, loc3, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));

        // try { result = this.oalgo$getForcedChunksRaw(level); }
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FCL_OWNER, FCL_RAW, FCL_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lTryEnd);

        // if (result == null) goto lNext;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        // result = result.isEmpty() ? LongSets.EMPTY_SET : LongSets.unmodifiable(result);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LONGSET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lWrap));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LONGSETS, "EMPTY_SET", EMPTY_SET_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCache));

        il.add(lWrap);
        il.add(new FrameNode(Opcodes.F_NEW, loc4.length, loc4, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LONGSETS, "unmodifiable", "(" + LONGSET_DESC + ")" + LONGSET_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // this.oalgo$lastGood.put(level, result); return result;
        il.add(lCache);
        il.add(new FrameNode(Opcodes.F_NEW, loc4.length, loc4, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FCL_OWNER, FCL_CACHE_FIELD, MAP_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_OWNER, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        // catch (NPE | CME | IOOBE | NSEE ignored) {}
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, loc3.length, loc3, 1, new Object[] { RUNTIME_EX }));
        il.add(new InsnNode(Opcodes.POP));

        // attempt++; goto lLoop;
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, loc3.length, loc3, 0, new Object[0]));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // LongSet cached = (LongSet) this.oalgo$lastGood.get(level);
        // return cached != null ? cached : LongSets.EMPTY_SET;
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_NEW, loc3.length, loc3, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FCL_OWNER, FCL_CACHE_FIELD, MAP_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_OWNER, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LONGSET));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, loc4.length, loc4, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LONGSETS, "EMPTY_SET", EMPTY_SET_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEnd);

        for (String ex : CAUGHT_EXCEPTIONS) {
            wrapper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ex));
        }
        wrapper.localVariables = new ArrayList<>();
        wrapper.localVariables.add(new LocalVariableNode("this", "L" + FCL_OWNER + ";", null, lStart, lEnd, 0));
        wrapper.localVariables.add(new LocalVariableNode("level", SERVER_LEVEL_DESC, null, lStart, lEnd, 1));
        wrapper.maxStack = 0;
        wrapper.maxLocals = 0;

        cn.methods.add(origIdx, wrapper);
        return 1;
    }
}
"""


def _default_java() -> Path:
    env = os.environ.get("OALGO_JAVA_EXE")
    if env:
        return Path(env)
    exe = "java.exe" if os.name == "nt" else "java"
    bundled = CLIENT_DIR / "runtime" / "java-25" / "bin" / exe
    if bundled.is_file():
        return bundled
    found = shutil.which("java")
    return Path(found) if found else bundled


def _default_javac() -> Path:
    env = os.environ.get("OALGO_JAVAC_EXE")
    if env:
        return Path(env)
    exe = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2*"), reverse=True))
    for home in homes:
        cand = home / "bin" / exe
        if cand.is_file():
            return cand
    found = shutil.which("javac")
    return Path(found) if found else Path(exe)


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2ePlaytestB3AsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _write_entry(
    zout: zipfile.ZipFile,
    zi: zipfile.ZipInfo,
    payload: bytes,
    modified: bool,
) -> None:
    zinfo = zipfile.ZipInfo(
        filename=zi.filename,
        date_time=FIXED_ZIP_TIME if modified else zi.date_time,
    )
    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
    zinfo.compress_type = ctype
    zinfo.external_attr = zi.external_attr
    if not modified:
        zinfo.comment = zi.comment
        zinfo.extra = zi.extra
    if ctype == zipfile.ZIP_STORED:
        zinfo.file_size = len(payload)
        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
        zout.writestr(zinfo, payload)
    else:
        zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)


def rewrite_outer_jar(jar_path: Path, direct_updates: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in direct_updates:
                    seen.add(name)
                    _write_entry(zout, zi, direct_updates[name], modified=True)
                else:
                    _write_entry(zout, zi, zin.read(name), modified=False)
        missing = set(direct_updates) - seen
        if missing:
            raise RuntimeError(f"{jar_path.name}: missing entries {sorted(missing)}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    unique_jars = sorted(OWNED_JARS)
    missing_jars = [j for j in unique_jars if not (mods_dir / j).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="swarm_p2e_b3_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_target: dict[str, tuple[str, str, str]] = {}

        for key, jar_name, cls_entry in TARGETS:
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                if cls_entry not in set(zf.namelist()):
                    raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                orig = zf.read(cls_entry)
            tmp_cls = work_dir / f"{key}.class"
            tmp_cls.write_bytes(orig)
            key_to_file[key] = tmp_cls
            key_to_target[key] = (key, jar_name, cls_entry)
            cli_args.extend([key, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2ePlaytestB3AsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        direct_by_jar: dict[str, dict[str, bytes]] = {}
        problems = 0
        patched_sites = 0

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            _, jar_name, cls_entry = key_to_target[key]
            loc = f"{jar_name} :: {cls_entry}"
            if status == "OK":
                print(f"[{'SKIP' if apply else 'OK':5s}] {loc}")
            elif status == "PENDING":
                cnt = int(parts[2])
                print(f"[FAIL ] {loc} ({cnt} site(s) pending)")
                problems += cnt
            elif status == "PATCHED":
                cnt = int(parts[2])
                patched_sites += cnt
                direct_by_jar.setdefault(jar_name, {})[cls_entry] = key_to_file[key].read_bytes()
                print(f"[PATCH] {loc} ({cnt} site(s))")
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

        if apply:
            jars_to_write = sorted(direct_by_jar)
            for jar_name in jars_to_write:
                rewrite_outer_jar(mods_dir / jar_name, direct_by_jar[jar_name])
            print(
                f"SUMMARY: applied {patched_sites} site(s) across "
                f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
            )
            return 0

        print(f"Checked {len(unique_jars)} jar(s) ({len(TARGETS)} class(es)): {problems} problem(s).")
        return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2e (#354) Playtest B3 ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(_default_java()), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(_default_javac()), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return run_patcher(
        mods_dir=mods_dir,
        apply=args.apply,
        asm_dir=Path(args.asm_dir),
        java_exe=Path(args.java),
        javac_exe=Path(args.javac),
    )


if __name__ == "__main__":
    raise SystemExit(main())
