#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for NaturesAura-Suite-26.4.jar (Wave 3 Slice 15).

Fixes proven P0/P1 bugs verified in bytecode & MC 26.4 APIs:
  1. `BlockEntityOfferingTable.tick`: calls `items.extractItem(0, recipeCount * amount, false)` instead
     of `stack.shrink(...)` on a detached `ItemResource.toStack` copy (fixes infinite item dupe).
  2. `BlockEntityBlastFurnaceBooster.tick`:
     - Requires `data.get(0) > 0 && data.get(3) > 0 && doneDiff <= 1` (stops unlit/idle ore-to-ingot dupe).
     - Verifies `ItemStack.isSameItemSameComponents(output, recipe.assemble(input))` before `output.grow(1)`
       (returns before draining aura on mismatched output stacks).
  3. `BlockEntityPowderPlacer.onRedstonePowerChange`: updates `drop = remain` after partial insert so
     remaining slots do not receive the full original stack (fixes partial-insert dupe).
  4. `CommonEvents`:
     - `onChunkUnload`: drops unconditional `checkcast LevelChunk` before `instanceof LevelChunk`
       (fixes ClassCastException on ProtoChunk unload) and removes ALL players' entries for that chunk.
     - Synchronizes `PENDING_AURA_CHUNKS` access in `onPlayerTick`, `onPlayerDisconnect`, and `onChunkWatch`.
  5. `ItemColorChanger.changeOrCopyColor`: replaces unbounded recursive fill-mode flood-fill with a
     bounded iterative BFS (`ArrayDeque` + `HashSet`, `level.isLoaded` check, cap 512 blocks).
  6. `ExplosionEffect.update`: checks `level.isLoaded(BlockPos(x, pos.getY(), z))` before calling
     `level.getHeight(WORLD_SURFACE, x, z)` (stops far-chunk force-load up to 100 blocks away).
  7. `ItemPetReviver$Events.onLivingDeath`:
     - Passes `useCharge=false` to `findRespawnPositionAndUseSpawnBlock` (stops draining player respawn anchor).
     - Null-checks `spawnedPet` and skips self-`restoreFrom(tameable)`.
     - Bounds the `noCollision` lift loop to 64 steps / `< spawnLevel.getMaxY()`.
  8. `PacketParticles$Type` (`FIREWORK_GEN`): returns early when `data.size() <= 3` (stops `nextInt(0)` crash).
  9. `PersistentData$BookData.serialize` (Patchouli): persists `"history"` list across restarts.
 10. `GuiAdvancementsExt.keyPressed` (Patchouli): checks `event.key() != 41` (SDL3 Escape) instead of `keycode() != 1`.
 11. `PageSpotlight.extractRenderState` (Patchouli): guards empty `this.stacks` before `this.stacks[0].getHoverName()`.
 12. Zero-alpha `0x00RRGGBB` -> `0xFFRRGGBB` text colors missed by `v24_gui_text_alpha`:
     `GuiBookEntryList`, `GuiBookLanding`, `PageQuest`, `BookEntry`, `ComponentHeader`.
 13. Asset fix: `assets/naturesaura/patchouli_books/book/en_us/entries/items/aura_cache.json`
     `$(l:collecting/altar)` -> `$(l:using/altar)`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\NaturesAura-Suite-26.4.jar")

TARGET_CLASSES = (
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntityOfferingTable.class",
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntityBlastFurnaceBooster.class",
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntityPowderPlacer.class",
    "de/ellpeck/naturesaura/events/CommonEvents.class",
    "de/ellpeck/naturesaura/items/ItemColorChanger.class",
    "de/ellpeck/naturesaura/chunk/effect/ExplosionEffect.class",
    "de/ellpeck/naturesaura/items/ItemPetReviver$Events.class",
    "de/ellpeck/naturesaura/packet/PacketParticles$Type.class",
    "vazkii/patchouli/client/base/PersistentData$BookData.class",
    "vazkii/patchouli/client/gui/GuiAdvancementsExt.class",
    "vazkii/patchouli/client/book/page/PageSpotlight.class",
    "vazkii/patchouli/client/book/gui/GuiBookEntryList.class",
    "vazkii/patchouli/client/book/gui/GuiBookLanding.class",
    "vazkii/patchouli/client/book/page/PageQuest.class",
    "vazkii/patchouli/client/book/BookEntry.class",
    "vazkii/patchouli/client/book/template/component/ComponentHeader.class",
)

AURA_CACHE_ENTRY = "assets/naturesaura/patchouli_books/book/en_us/entries/items/aura_cache.json"

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS15NaturesAura {
    static final String F_S15 = "oalgo$s15Patched";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, F_S15)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_S15, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static boolean isIconst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        if (val >= -1 && val <= 5) return n.getOpcode() == Opcodes.ICONST_0 + val;
        if (n instanceof IntInsnNode ii) return ii.operand == val;
        return false;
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
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. BlockEntityOfferingTable.tick: extractItem(0, recipeCount * amount, false) instead of stack.shrink(...)
    static byte[] patchOfferingTable(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "tick", "()V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack")
                && mi.name.equals("shrink") && mi.desc.equals("(I)V")) {
                // Pattern: aload 1; iload 8; iload 7; imul; invokevirtual shrink
                AbstractInsnNode imul = prevReal(mi);
                AbstractInsnNode il7 = prevReal(imul);
                AbstractInsnNode il8 = prevReal(il7);
                AbstractInsnNode al1 = prevReal(il8);
                if (imul.getOpcode() == Opcodes.IMUL && al1 instanceof VarInsnNode va && va.var == 1) {
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Lde/ellpeck/naturesaura/blocks/tiles/ItemStackHandlerNA;"));
                    pre.add(new InsnNode(Opcodes.ICONST_0));
                    mn.instructions.insertBefore(al1, pre);
                    mn.instructions.remove(al1);
                    InsnList post = new InsnList();
                    post.add(new InsnNode(Opcodes.ICONST_0));
                    post.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/blocks/tiles/ItemStackHandlerNA",
                        "extractItem", "(IIZ)Lnet/minecraft/world/item/ItemStack;", false));
                    post.add(new InsnNode(Opcodes.POP));
                    mn.instructions.insertBefore(mi, post);
                    mn.instructions.remove(mi);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 stack.shrink in BlockEntityOfferingTable.tick");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 2. BlockEntityBlastFurnaceBooster.tick: lit/total > 0 + match output before grow(1)
    static byte[] patchBlastBooster(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$canBoost")) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "tick", "()V");
        int condFixed = 0, growFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLE
                && isIconst(prevReal(ji), 1)
                && prevReal(prevReal(ji)) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 8) {
                AbstractInsnNode a8 = prevReal(prevReal(ji));
                AbstractInsnNode a1 = prevReal(ji);
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canBoost",
                    "(Lnet/minecraft/world/inventory/ContainerData;)Z", false));
                mn.instructions.insertBefore(a8, rep);
                mn.instructions.remove(a8);
                mn.instructions.remove(a1);
                ji.setOpcode(Opcodes.IFNE);
                condFixed++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack")
                && mi.name.equals("grow") && mi.desc.equals("(I)V")
                && isIconst(prevReal(mi), 1)
                && prevReal(prevReal(mi)) instanceof VarInsnNode vo && vo.var == 9) {
                // Reuse the existing LabelNode at bci 298 (right after grow(1)) — no new FrameNode needed!
                LabelNode l298 = null;
                for (AbstractInsnNode f = mi.getNext(); f != null; f = f.getNext()) {
                    if (f instanceof LabelNode ln) { l298 = ln; break; }
                    if (!(f instanceof LineNumberNode)) break;
                }
                if (l298 == null) throw new IllegalStateException("No label after grow(1) in BlastFurnaceBooster");
                AbstractInsnNode ic1 = prevReal(mi);
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 6));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$tryGrowOutput",
                    "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/crafting/RecipeHolder;Lnet/minecraft/world/item/crafting/SingleRecipeInput;)Z", false));
                rep.add(new JumpInsnNode(Opcodes.IFNE, l298));
                rep.add(new InsnNode(Opcodes.RETURN));
                mn.instructions.insertBefore(ic1, rep);
                mn.instructions.remove(ic1);
                mn.instructions.remove(mi);
                growFixed++;
            }
        }
        if (condFixed != 1 || growFixed != 1) {
            throw new IllegalStateException("BlastFurnaceBooster mismatch: cond=" + condFixed + " grow=" + growFixed);
        }

        // Adjust local 3 type safely by reusing the frame at the existing jump target if available
        MethodNode mCan = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$canBoost", "(Lnet/minecraft/world/inventory/ContainerData;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        mCan.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCan.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mCan.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/inventory/ContainerData", "get", "(I)I", true));
        mCan.instructions.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        mCan.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCan.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mCan.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/inventory/ContainerData", "get", "(I)I", true));
        mCan.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        mCan.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mCan.instructions.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        mCan.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mCan.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCan.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mCan.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/inventory/ContainerData", "get", "(I)I", true));
        mCan.instructions.add(new InsnNode(Opcodes.ISUB));
        mCan.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mCan.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lFalse));
        mCan.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mCan.instructions.add(new InsnNode(Opcodes.IRETURN));
        mCan.instructions.add(lFalse);
        mCan.instructions.add(fNew(new Object[]{"net/minecraft/world/inventory/ContainerData"}, new Object[]{}));
        mCan.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mCan.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mCan);

        MethodNode mGrow = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$tryGrowOutput",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/crafting/RecipeHolder;Lnet/minecraft/world/item/crafting/SingleRecipeInput;)Z",
            null, null);
        LabelNode lNo = new LabelNode();
        mGrow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mGrow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        mGrow.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/AbstractCookingRecipe"));
        mGrow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mGrow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/AbstractCookingRecipe", "assemble", "(Lnet/minecraft/world/item/crafting/SingleRecipeInput;)Lnet/minecraft/world/item/ItemStack;", false));
        mGrow.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mGrow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mGrow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mGrow.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack", "isSameItemSameComponents", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
        mGrow.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNo));
        mGrow.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mGrow.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mGrow.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "grow", "(I)V", false));
        mGrow.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mGrow.instructions.add(new InsnNode(Opcodes.IRETURN));
        mGrow.instructions.add(lNo);
        mGrow.instructions.add(fNew(new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/crafting/RecipeHolder",
            "net/minecraft/world/item/crafting/SingleRecipeInput",
            "net/minecraft/world/item/ItemStack"
        }, new Object[]{}));
        mGrow.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mGrow.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mGrow);
        return emitVerified(cn);
    }

    // 3. BlockEntityPowderPlacer.onRedstonePowerChange: drop = remain after setAmount
    static byte[] patchPowderPlacer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "onRedstonePowerChange", "(I)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("de/ellpeck/naturesaura/entities/EntityEffectInhibitor")
                && mi.name.equals("setAmount") && mi.desc.equals("(I)V")) {
                InsnList assign = new InsnList();
                assign.add(new VarInsnNode(Opcodes.ALOAD, 13));
                assign.add(new VarInsnNode(Opcodes.ASTORE, 11));
                mn.instructions.insert(mi, assign);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 setAmount in BlockEntityPowderPlacer.onRedstonePowerChange");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 4. CommonEvents: fix ProtoChunk CCE, remove ALL players' pending chunk entries, sync PENDING_AURA_CHUNKS
    static byte[] patchCommonEvents(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode unload = findMethod(cn, "onChunkUnload", "(Lnet/neoforged/neoforge/event/level/ChunkEvent$Unload;)V");
        if (hasMethod(cn, "oalgo$removePendingChunk")) {
            // Upgrade prior v25 output that emitted INVOKEINTERFACE on abstract class ChunkAccess.getPos().
            int upgraded = 0;
            for (AbstractInsnNode n = unload.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("net/minecraft/world/level/chunk/ChunkAccess")
                    && mi.name.equals("getPos") && mi.desc.equals("()Lnet/minecraft/world/level/ChunkPos;")) {
                    mi.itf = false;
                    mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                    upgraded++;
                }
            }
            if (upgraded == 0) return null;
            if (checkOnly) return new byte[0];
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];

        int ccRemoved = 0, posFixed = 0, remFixed = 0;
        for (AbstractInsnNode n = unload.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (ccRemoved == 0 && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                && ti.desc.equals("net/minecraft/world/level/chunk/LevelChunk")
                && prevReal(n) instanceof MethodInsnNode mGet && mGet.name.equals("getChunk")) {
                unload.instructions.remove(ti);
                ccRemoved++;
            } else if (n instanceof VarInsnNode va && va.getOpcode() == Opcodes.ASTORE && va.var == 3
                && prevReal(n) instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD && vl.var == 2) {
                // Re-cast after the `instanceof LevelChunk` guard so local 3 is typed LevelChunk.
                unload.instructions.insertBefore(va, new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/chunk/LevelChunk"));
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/chunk/LevelChunk")
                && mi.name.equals("getPos") && prevReal(n) instanceof VarInsnNode vi && vi.var == 2) {
                mi.owner = "net/minecraft/world/level/chunk/ChunkAccess";
                mi.itf = false;
                mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                posFixed++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection")
                && mi.name.equals("remove") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                mi.owner = cn.name;
                mi.name = "oalgo$removePendingChunk";
                mi.desc = "(Ljava/util/Collection;Lnet/minecraft/world/level/ChunkPos;)Z";
                mi.itf = false;
                mi.setOpcode(Opcodes.INVOKESTATIC);
                remFixed++;
            }
            n = nx;
        }
        if (ccRemoved != 1 || posFixed != 1 || remFixed != 1) {
            throw new IllegalStateException("CommonEvents.onChunkUnload mismatch: cc=" + ccRemoved + " pos=" + posFixed + " rem=" + remFixed);
        }
        // Update FrameNode local[2] in onChunkUnload from LevelChunk -> ChunkAccess
        for (AbstractInsnNode n = unload.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() >= 3) {
                if ("net/minecraft/world/level/chunk/LevelChunk".equals(fn.local.get(2))) {
                    fn.local.set(2, "net/minecraft/world/level/chunk/ChunkAccess");
                }
            }
        }
        unload.tryCatchBlocks.forEach(t -> {});

        // Add helper: oalgo$removePendingChunk(Collection, ChunkPos)Z
        MethodNode mRem = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$removePendingChunk", "(Ljava/util/Collection;Lnet/minecraft/world/level/ChunkPos;)Z", null, null);
        mRem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRem.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/function/Predicate", "isEqual",
            "(Ljava/lang/Object;)Ljava/util/function/Predicate;", true));
        mRem.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "removeIf",
            "(Ljava/util/function/Predicate;)Z", true));
        mRem.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mRem);

        // Synchronize onPlayerTick pending set removeIf
        MethodNode tick = findMethod(cn, "onPlayerTick", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        int tickFixed = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Set") && mi.name.equals("removeIf")) {
                // Replace `aload 2; aload 0; aload 1; invokedynamic test; invokeinterface Set.removeIf; pop`
                AbstractInsnNode idyn = prevReal(mi);
                AbstractInsnNode a1 = prevReal(idyn);
                AbstractInsnNode a0 = prevReal(a1);
                AbstractInsnNode a2 = prevReal(a0);
                if (idyn instanceof InvokeDynamicInsnNode && a2 instanceof VarInsnNode v2 && v2.var == 2) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$prunePending",
                        "(L" + cn.name + ";Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;Ljava/util/Set;)Z", false));
                    tick.instructions.insertBefore(a2, rep);
                    // Wait: we want the predicate to run inside synchronized (PENDING_AURA_CHUNKS)
                    // Build snapshot inside lock, evaluate outside lock, then remove done entries inside lock!
                    tick.instructions.remove(a2);
                    tick.instructions.remove(a0);
                    tick.instructions.remove(a1);
                    tick.instructions.remove(idyn);
                    tick.instructions.remove(mi);
                    tickFixed++;
                    break;
                }
            }
        }
        if (tickFixed != 1) throw new IllegalStateException("Expected 1 Set.removeIf in CommonEvents.onPlayerTick");

        // Helper: oalgo$prunePending(CommonEvents self, PlayerTickEvent$Post ev, Set pending)Z
        MethodNode mPrune = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$prunePending",
            "(L" + cn.name + ";Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;Ljava/util/Set;)Z",
            null, null);
        LabelNode t0 = new LabelNode(), t1 = new LabelNode(), th = new LabelNode(), tDone = new LabelNode();
        LabelNode tLoop = new LabelNode(), tNext = new LabelNode(), tOut = new LabelNode();
        LabelNode t2 = new LabelNode(), t3 = new LabelNode(), th2 = new LabelNode(), tEnd = new LabelNode();
        // synchronized (PENDING_AURA_CHUNKS) { snap = new ArrayList(pending); }
        mPrune.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PENDING_AURA_CHUNKS", "Lcom/google/common/collect/SetMultimap;"));
        mPrune.instructions.add(new InsnNode(Opcodes.DUP));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mPrune.instructions.add(new InsnNode(Opcodes.MONITORENTER));
        mPrune.instructions.add(t0);
        mPrune.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mPrune.instructions.add(new InsnNode(Opcodes.DUP));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mPrune.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mPrune.instructions.add(t1);
        mPrune.instructions.add(new JumpInsnNode(Opcodes.GOTO, tDone));
        mPrune.instructions.add(th);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mPrune.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mPrune.instructions.add(new InsnNode(Opcodes.ATHROW));
        mPrune.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, th, null));
        mPrune.tryCatchBlocks.add(new TryCatchBlockNode(th, tDone, th, null));
        mPrune.instructions.add(tDone);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object", "java/util/ArrayList"}, new Object[]{}));
        mPrune.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mPrune.instructions.add(new InsnNode(Opcodes.DUP));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mPrune.instructions.add(tLoop);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object", "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"}, new Object[]{}));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mPrune.instructions.add(new JumpInsnNode(Opcodes.IFEQ, tOut));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mPrune.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/ChunkPos"));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "getEntity", "()Lnet/minecraft/world/entity/player/Player;", false));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "handleChunkWatchDeferred", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/ChunkPos;)Z", false));
        mPrune.instructions.add(new JumpInsnNode(Opcodes.IFEQ, tNext));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mPrune.instructions.add(new InsnNode(Opcodes.POP));
        mPrune.instructions.add(tNext);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object", "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator", "net/minecraft/world/level/ChunkPos"}, new Object[]{}));
        mPrune.instructions.add(new JumpInsnNode(Opcodes.GOTO, tLoop));
        mPrune.instructions.add(tOut);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object", "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"}, new Object[]{}));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        mPrune.instructions.add(new JumpInsnNode(Opcodes.IFNE, tEnd));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mPrune.instructions.add(new InsnNode(Opcodes.MONITORENTER));
        mPrune.instructions.add(t2);
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mPrune.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "removeAll", "(Ljava/util/Collection;)Z", true));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mPrune.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mPrune.instructions.add(t3);
        mPrune.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mPrune.instructions.add(new InsnNode(Opcodes.IRETURN));
        mPrune.instructions.add(th2);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object", "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"}, new Object[]{"java/lang/Throwable"}));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mPrune.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mPrune.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mPrune.instructions.add(new InsnNode(Opcodes.ATHROW));
        mPrune.tryCatchBlocks.add(new TryCatchBlockNode(t2, t3, th2, null));
        mPrune.tryCatchBlocks.add(new TryCatchBlockNode(th2, tEnd, th2, null));
        mPrune.instructions.add(tEnd);
        mPrune.instructions.add(fNew(new Object[]{cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post", "java/util/Set", "java/lang/Object", "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"}, new Object[]{}));
        mPrune.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mPrune.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mPrune);

        // Synchronize onPlayerDisconnect.removeAll and onChunkWatch.put via tiny helpers
        MethodNode disc = findMethod(cn, "onPlayerDisconnect", "(Lnet/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerLoggedOutEvent;)V");
        wrapSyncCall(cn, disc, "com/google/common/collect/SetMultimap", "removeAll", "(Ljava/lang/Object;)Ljava/util/Set;",
            "oalgo$removeAllSync", "(Lcom/google/common/collect/SetMultimap;Ljava/lang/Object;)Ljava/util/Set;", false);
        MethodNode watch = findMethod(cn, "onChunkWatch", "(Lnet/neoforged/neoforge/event/level/ChunkWatchEvent$Watch;)V");
        wrapSyncCall(cn, watch, "com/google/common/collect/SetMultimap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Z",
            "oalgo$putSync", "(Lcom/google/common/collect/SetMultimap;Ljava/lang/Object;Ljava/lang/Object;)Z", true);

        return emitVerified(cn);
    }

    static void wrapSyncCall(ClassNode cn, MethodNode target, String owner, String name, String desc,
                             String helperName, String helperDesc, boolean isPut) {
        int hit = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                hit++;
                break;
            }
        }
        if (hit != 1) throw new IllegalStateException("Expected 1 " + owner + "." + name + " in " + target.name);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName, helperDesc, null, null);
        LabelNode t0 = new LabelNode(), t1 = new LabelNode(), th = new LabelNode(), tEnd = new LabelNode();
        int lockSlot = isPut ? 3 : 2;
        int retSlot = isPut ? 4 : 3;
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, lockSlot));
        h.instructions.add(new InsnNode(Opcodes.MONITORENTER));
        h.instructions.add(t0);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        if (isPut) h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, owner, name, desc, true));
        h.instructions.add(new VarInsnNode(isPut ? Opcodes.ISTORE : Opcodes.ASTORE, retSlot));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, lockSlot));
        h.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        h.instructions.add(t1);
        h.instructions.add(new VarInsnNode(isPut ? Opcodes.ILOAD : Opcodes.ALOAD, retSlot));
        h.instructions.add(new InsnNode(isPut ? Opcodes.IRETURN : Opcodes.ARETURN));
        h.instructions.add(th);
        Object[] locals = isPut
            ? new Object[]{owner, "java/lang/Object", "java/lang/Object", "java/lang/Object"}
            : new Object[]{owner, "java/lang/Object", "java/lang/Object"};
        h.instructions.add(fNew(locals, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, retSlot));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, lockSlot));
        h.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, retSlot));
        h.instructions.add(new InsnNode(Opcodes.ATHROW));
        h.instructions.add(tEnd);
        h.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, th, null));
        h.tryCatchBlocks.add(new TryCatchBlockNode(th, tEnd, th, null));
        cn.methods.add(h);
    }

    // 5. ItemColorChanger: replace recursive fill-mode loop with bounded iterative BFS + isLoaded
    static byte[] patchColorChanger(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$fillColor")) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "changeOrCopyColor",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/DyeColor;)Z");
        // Find `invokestatic isFillMode; ifeq L_retTrue` and replace the for-loop before `iconst_1; ireturn`
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isFillMode")
                && nextReal(mi) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                AbstractInsnNode cur = ji.getNext();
                while (cur != null && cur != ji.label) {
                    AbstractInsnNode nx = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nx;
                }
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new VarInsnNode(Opcodes.ALOAD, 2));
                call.add(new VarInsnNode(Opcodes.ALOAD, 3));
                call.add(new VarInsnNode(Opcodes.ALOAD, 7)); // color
                call.add(new VarInsnNode(Opcodes.ALOAD, 8)); // stored
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fillColor",
                    "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/DyeColor;Lnet/minecraft/world/item/DyeColor;)V",
                    false));
                mn.instructions.insertBefore(ji.label, call);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 isFillMode loop in ItemColorChanger.changeOrCopyColor");

        // Bounded iterative BFS (cap 512 blocks, checks level.isLoaded before getBlockState)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$fillColor",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/DyeColor;Lnet/minecraft/world/item/DyeColor;)V",
            null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lDirLoop = new LabelNode(), lDirNext = new LabelNode();
        // Locals: 0=player, 1=level, 2=start, 3=targetColor, 4=stored, 5=queue, 6=visited, 7=replaced
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayDeque"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayDeque", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        // Seed queue with 6 neighbors of start
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/ellpeck/naturesaura/OalgoNaturesAuraOpt", "DIRECTIONS", "[Lnet/minecraft/core/Direction;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
        LabelNode lSeed = new LabelNode(), lSeedDone = new LabelNode();
        h.instructions.add(lSeed);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "net/minecraft/world/item/DyeColor", "net/minecraft/world/item/DyeColor",
            "java/util/ArrayDeque", "java/util/HashSet", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER
        }, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSeedDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "relative", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        LabelNode lSeedSkip = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSeedSkip));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lSeedSkip);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "net/minecraft/world/item/DyeColor", "net/minecraft/world/item/DyeColor",
            "java/util/ArrayDeque", "java/util/HashSet", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, "net/minecraft/core/BlockPos"
        }, new Object[]{}));
        h.instructions.add(new IincInsnNode(9, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lSeed));
        h.instructions.add(lSeedDone);
        // Main BFS loop
        h.instructions.add(lLoop);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "net/minecraft/world/item/DyeColor", "net/minecraft/world/item/DyeColor",
            "java/util/ArrayDeque", "java/util/HashSet", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;"
        }, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "isEmpty", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "poll", "()Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/misc/ColoredBlockHelper", "getBlocksContaining", "(Lnet/minecraft/world/level/block/Block;)Ljava/util/List;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "indexOf", "(Ljava/lang/Object;)I", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/DyeColor", "byId", "(I)Lnet/minecraft/world/item/DyeColor;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLoop));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/api/NaturesAuraAPI", "instance", "()Lde/ellpeck/naturesaura/api/NaturesAuraAPI$IInternalHooks;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "de/ellpeck/naturesaura/api/NaturesAuraAPI$IInternalHooks", "extractAuraFromPlayer", "(Lnet/minecraft/world/entity/player/Player;IZ)Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/DyeColor", "getId", "()I", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "setBlockAndUpdate", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new IincInsnNode(7, 1));
        // Enqueue 6 neighbors
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 12));
        h.instructions.add(lDirLoop);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "net/minecraft/world/item/DyeColor", "net/minecraft/world/item/DyeColor",
            "java/util/ArrayDeque", "java/util/HashSet", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
            "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block", "java/util/List", Opcodes.INTEGER
        }, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "relative", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 13));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDirNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lDirNext);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "net/minecraft/world/item/DyeColor", "net/minecraft/world/item/DyeColor",
            "java/util/ArrayDeque", "java/util/HashSet", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
            "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block", "java/util/List", Opcodes.INTEGER, "net/minecraft/core/BlockPos"
        }, new Object[]{}));
        h.instructions.add(new IincInsnNode(12, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lDirLoop));
        h.instructions.add(lDone);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "net/minecraft/world/item/DyeColor", "net/minecraft/world/item/DyeColor",
            "java/util/ArrayDeque", "java/util/HashSet", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;"
        }, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 6. ExplosionEffect.update: check level.isLoaded(x, pos.getY(), z) before level.getHeight(...)
    static byte[] patchExplosionEffect(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$isColLoaded")) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "update",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/chunk/LevelChunk;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;Lnet/minecraft/core/BlockPos;Ljava/lang/Integer;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot;)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getHeight") && mi.owner.equals("net/minecraft/world/level/Level")) {
                // Find the `new BlockPos` right before it and the `return` label at end
                AbstractInsnNode newBp = null;
                for (AbstractInsnNode b = prevReal(mi); b != null; b = prevReal(b)) {
                    if (b instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("net/minecraft/core/BlockPos")) {
                        newBp = b;
                        break;
                    }
                }
                LabelNode lEnd = null;
                for (AbstractInsnNode f = mi.getNext(); f != null; f = f.getNext()) {
                    if (f instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) { lEnd = ji.label; break; }
                }
                if (newBp != null && lEnd != null) {
                    LabelNode lCont = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 8));
                    guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isColLoaded",
                        "(Lnet/minecraft/world/level/Level;III)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
                    guard.add(new InsnNode(Opcodes.RETURN));
                    guard.add(lCont);
                    guard.add(fNew(new Object[]{
                        cn.name,
                        "net/minecraft/world/level/Level",
                        "net/minecraft/world/level/chunk/LevelChunk",
                        "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk",
                        "net/minecraft/core/BlockPos",
                        "java/lang/Integer",
                        "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot",
                        Opcodes.INTEGER,
                        Opcodes.INTEGER
                    }, new Object[]{}));
                    mn.instructions.insertBefore(newBp, guard);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 getHeight in ExplosionEffect.update");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isColLoaded", "(Lnet/minecraft/world/level/Level;III)Z", null, null);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 7. ItemPetReviver$Events.onLivingDeath: useCharge=false, null-check spawnedPet, skip self restoreFrom, bounded lift
    static byte[] patchPetReviver(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$safeRestore")) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "onLivingDeath", "(Lnet/neoforged/neoforge/event/entity/living/LivingDeathEvent;)V");
        int useCharge = 0, restore = 0, lift = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("findRespawnPositionAndUseSpawnBlock")) {
                AbstractInsnNode c = prevReal(prevReal(mi));
                if (isIconst(c, 1)) { mn.instructions.set(c, new InsnNode(Opcodes.ICONST_0)); useCharge++; }
            } else if (n instanceof MethodInsnNode mi && mi.name.equals("restoreFrom")) {
                // Guard `if (spawnedPet == null) return;` + skip self-restoreFrom via helper
                LabelNode lOk = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 7));
                pre.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(lOk);
                // Frame matches locals at restoreFrom — grab previous frame!
                Object[] prevLoc = null;
                for (AbstractInsnNode b = mi.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof FrameNode fn && fn.local != null) { prevLoc = fn.local.toArray(); break; }
                }
                List<Object> fl = new ArrayList<>();
                if (prevLoc != null) fl.addAll(Arrays.asList(prevLoc));
                // Ensure local 7 is TamableAnimal
                while (fl.size() < 8) fl.add(Opcodes.TOP);
                fl.set(7, "net/minecraft/world/entity/TamableAnimal");
                pre.add(fNew(fl.toArray(), new Object[]{}));
                mn.instructions.insertBefore(prevReal(prevReal(mi)), pre);
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safeRestore";
                mi.desc = "(Lnet/minecraft/world/entity/TamableAnimal;Lnet/minecraft/world/entity/Entity;)V";
                restore++;
            } else if (n instanceof MethodInsnNode mi && mi.name.equals("noCollision")
                && nextReal(mi) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                // Replace `while (!spawnLevel.noCollision(spawnedPet)) { ... }` with helper call
                AbstractInsnNode a7 = prevReal(mi);
                AbstractInsnNode a4 = prevReal(a7);
                AbstractInsnNode cur = ji.getNext();
                while (cur != null && cur != ji.label) {
                    AbstractInsnNode next = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = next;
                }
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 4));
                call.add(new VarInsnNode(Opcodes.ALOAD, 7));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$liftSafe",
                    "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/TamableAnimal;)V", false));
                mn.instructions.insertBefore(a4, call);
                mn.instructions.remove(a4);
                mn.instructions.remove(a7);
                mn.instructions.remove(mi);
                mn.instructions.remove(ji);
                lift++;
            }
            n = nx;
        }
        if (useCharge != 1 || restore != 1 || lift != 1) {
            throw new IllegalStateException("ItemPetReviver mismatch: uc=" + useCharge + " res=" + restore + " lift=" + lift);
        }

        MethodNode mRes = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeRestore", "(Lnet/minecraft/world/entity/TamableAnimal;Lnet/minecraft/world/entity/Entity;)V", null, null);
        LabelNode lSkip = new LabelNode();
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRes.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSkip));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRes.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "restoreFrom", "(Lnet/minecraft/world/entity/Entity;)V", false));
        mRes.instructions.add(lSkip);
        mRes.instructions.add(fNew(new Object[]{"net/minecraft/world/entity/TamableAnimal", "net/minecraft/world/entity/Entity"}, new Object[]{}));
        mRes.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mRes);

        MethodNode mLift = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$liftSafe", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/TamableAnimal;)V", null, null);
        LabelNode lL = new LabelNode(), lE = new LabelNode();
        mLift.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mLift.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        mLift.instructions.add(lL);
        mLift.instructions.add(fNew(new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/TamableAnimal", Opcodes.INTEGER}, new Object[]{}));
        mLift.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mLift.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        mLift.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lE));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "noCollision", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        mLift.instructions.add(new JumpInsnNode(Opcodes.IFNE, lE));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "getY", "()D", false));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getMaxY", "()I", false));
        mLift.instructions.add(new InsnNode(Opcodes.I2D));
        mLift.instructions.add(new JumpInsnNode(Opcodes.DCMPG, lE)); // wait: replaced below with dcmpl+ifge
        mLift.instructions.remove(mLift.instructions.getLast());
        mLift.instructions.add(new InsnNode(Opcodes.DCMPL));
        mLift.instructions.add(new JumpInsnNode(Opcodes.IFGE, lE));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "getX", "()D", false));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "getY", "()D", false));
        mLift.instructions.add(new InsnNode(Opcodes.DCONST_1));
        mLift.instructions.add(new InsnNode(Opcodes.DADD));
        mLift.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "getZ", "()D", false));
        mLift.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/TamableAnimal", "setPos", "(DDD)V", false));
        mLift.instructions.add(new IincInsnNode(2, 1));
        mLift.instructions.add(new JumpInsnNode(Opcodes.GOTO, lL));
        mLift.instructions.add(lE);
        mLift.instructions.add(fNew(new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/TamableAnimal", Opcodes.INTEGER}, new Object[]{}));
        mLift.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mLift);
        return emitVerified(cn);
    }

    // 8. PacketParticles$Type FIREWORK_GEN: guard data.size() <= 3
    static byte[] patchPacketParticles(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$static$")) continue;
            boolean hasSizeMinus3 = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size")
                    && isIconst(nextReal(mi), 3) && nextReal(nextReal(mi)).getOpcode() == Opcodes.ISUB) {
                    hasSizeMinus3 = true;
                    break;
                }
            }
            if (!hasSizeMinus3) continue;
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, "de/ellpeck/naturesaura/packet/PacketParticles", "data", "Ljava/util/List;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            guard.add(new InsnNode(Opcodes.ICONST_3));
            guard.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lOk));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lOk);
            guard.add(fNew(new Object[]{"de/ellpeck/naturesaura/packet/PacketParticles", "net/minecraft/world/level/Level"}, new Object[]{}));
            mn.instructions.insert(guard);
            fixed++;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 FIREWORK_GEN lambda in PacketParticles$Type, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 9. PersistentData$BookData.serialize: persist "history"
    static byte[] patchPersistentData(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$addHistory")) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "serialize", "()Lcom/google/gson/JsonObject;");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN && prevReal(n) instanceof VarInsnNode vi && vi.var == 1) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$addHistory",
                    "(L" + cn.name + ";Lcom/google/gson/JsonObject;)V", false));
                mn.instructions.insertBefore(prevReal(n), call);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected return ret in BookData.serialize");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$addHistory", "(L" + cn.name + ";Lcom/google/gson/JsonObject;)V", null, null);
        LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/google/gson/JsonArray"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/google/gson/JsonArray", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "history", "Ljava/util/List;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(lLoop);
        h.instructions.add(fNew(new Object[]{cn.name, "com/google/gson/JsonObject", "com/google/gson/JsonArray", "java/util/Iterator"}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/gson/JsonArray", "add", "(Ljava/lang/String;)V", false));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lEnd);
        h.instructions.add(fNew(new Object[]{cn.name, "com/google/gson/JsonObject", "com/google/gson/JsonArray", "java/util/Iterator"}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new LdcInsnNode("history"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/gson/JsonObject", "add", "(Ljava/lang/String;Lcom/google/gson/JsonElement;)V", false));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 10. GuiAdvancementsExt.keyPressed: event.keycode() != 1 -> event.key() != 41
    static byte[] patchGuiAdvancementsExt(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/KeyEvent")
                && mi.name.equals("keycode") && isIconst(nextReal(mi), 1)) {
                mi.name = "key";
                mn.instructions.set(nextReal(mi), new IntInsnNode(Opcodes.BIPUSH, 41));
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected event.keycode() == 1 in GuiAdvancementsExt.keyPressed");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 11. PageSpotlight.extractRenderState: safe empty stacks[0].getHoverName()
    static byte[] patchPageSpotlight(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$safeFirstName")) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack")
                && mi.name.equals("getHoverName")) {
                AbstractInsnNode aaload = prevReal(mi);
                AbstractInsnNode ic0 = prevReal(aaload);
                if (aaload.getOpcode() == Opcodes.AALOAD && isIconst(ic0, 0)) {
                    mn.instructions.remove(ic0);
                    mn.instructions.remove(aaload);
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$safeFirstName";
                    mi.desc = "([Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/network/chat/Component;";
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected stacks[0].getHoverName() in PageSpotlight");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeFirstName", "([Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/network/chat/Component;", null, null);
        LabelNode lEmpty = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getHoverName", "()Lnet/minecraft/network/chat/Component;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lEmpty);
        h.instructions.add(fNew(new Object[]{"[Lnet/minecraft/world/item/ItemStack;"}, new Object[]{}));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "empty", "()Lnet/minecraft/network/chat/MutableComponent;", true));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 12a. Replace exact RGB LDC constants with ARGB (| 0xFF000000)
    static byte[] patchRgbLdcs(byte[] data, int[] from, int expected, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        Set<Integer> targets = new HashSet<>();
        for (int v : from) targets.add(v);
        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv && targets.contains(iv)) {
                    ldc.cst = iv | 0xFF000000;
                    fixed++;
                }
            }
        }
        if (fixed != expected) throw new IllegalStateException("Expected " + expected + " RGB LDCs in " + cn.name + ", got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 12b. OR 0xFF000000 onto Integer.parseInt(str, 16) before putfield entryColor / color
    static byte[] patchParseIntColor(byte[] data, String fieldName, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals(fieldName)
                    && prevReal(fi) instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Integer") && mi.name.equals("parseInt")) {
                    InsnList alpha = new InsnList();
                    alpha.add(new LdcInsnNode(0xFF000000));
                    alpha.add(new InsnNode(Opcodes.IOR));
                    mn.instructions.insertBefore(fi, alpha);
                    fixed++;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 parseInt color write in " + cn.name + "." + fieldName);
        addMarker(cn);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path workDir = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path in = workDir.resolve(rel);
            byte[] data = Files.readAllBytes(in);
            byte[] out = switch (rel) {
                case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityOfferingTable.class" -> patchOfferingTable(data, checkOnly);
                case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityBlastFurnaceBooster.class" -> patchBlastBooster(data, checkOnly);
                case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityPowderPlacer.class" -> patchPowderPlacer(data, checkOnly);
                case "de/ellpeck/naturesaura/events/CommonEvents.class" -> patchCommonEvents(data, checkOnly);
                case "de/ellpeck/naturesaura/items/ItemColorChanger.class" -> patchColorChanger(data, checkOnly);
                case "de/ellpeck/naturesaura/chunk/effect/ExplosionEffect.class" -> patchExplosionEffect(data, checkOnly);
                case "de/ellpeck/naturesaura/items/ItemPetReviver$Events.class" -> patchPetReviver(data, checkOnly);
                case "de/ellpeck/naturesaura/packet/PacketParticles$Type.class" -> patchPacketParticles(data, checkOnly);
                case "vazkii/patchouli/client/base/PersistentData$BookData.class" -> patchPersistentData(data, checkOnly);
                case "vazkii/patchouli/client/gui/GuiAdvancementsExt.class" -> patchGuiAdvancementsExt(data, checkOnly);
                case "vazkii/patchouli/client/book/page/PageSpotlight.class" -> patchPageSpotlight(data, checkOnly);
                case "vazkii/patchouli/client/book/gui/GuiBookEntryList.class" -> patchRgbLdcs(data, new int[]{3355443, 10066329}, 3, checkOnly);
                case "vazkii/patchouli/client/book/gui/GuiBookLanding.class" -> patchRgbLdcs(data, new int[]{16711680, 7829367}, 2, checkOnly);
                case "vazkii/patchouli/client/book/page/PageQuest.class" -> patchRgbLdcs(data, new int[]{35610}, 1, checkOnly);
                case "vazkii/patchouli/client/book/BookEntry.class" -> patchParseIntColor(data, "entryColor", checkOnly);
                case "vazkii/patchouli/client/book/template/component/ComponentHeader.class" -> patchParseIntColor(data, "color", checkOnly);
                default -> throw new IllegalArgumentException("Unexpected class: " + rel);
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(in, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_java(jar_path: Path, check_only: bool) -> dict[str, bytes] | int:
    with tempfile.TemporaryDirectory(prefix="s15_na_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchS15NaturesAura.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")
        asm_cp = ";".join(str(p) for p in find_asm_jars())
        rc = subprocess.run([find_java_tool("javac"), "-cp", asm_cp, "-d", str(tdir), str(java_file)],
                            capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stdout}\n{rc.stderr}")
        work = tdir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        cmd = [find_java_tool("java"), "-cp", f"{tdir};{asm_cp}", "PatchS15NaturesAura",
               "--check" if check_only else "--apply", str(work), *TARGET_CLASSES]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchS15NaturesAura failed rc={res.returncode}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        if check_only:
            for line in res.stdout.splitlines():
                if line.startswith("PENDING="):
                    return int(line.split("=", 1)[1])
            raise RuntimeError(f"No PENDING= in output: {res.stdout}")
        return {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def _patch_aura_cache(raw: bytes) -> bytes | None:
    text = raw.decode("utf-8")
    if "$(l:collecting/altar)" not in text:
        return None
    return text.replace("$(l:collecting/altar)", "$(l:using/altar)").encode("utf-8")


def check_jar(jar_path: Path) -> bool:
    pending = _run_java(jar_path, True)
    asset_pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        if AURA_CACHE_ENTRY in zf.namelist():
            if _patch_aura_cache(zf.read(AURA_CACHE_ENTRY)) is not None:
                asset_pending = 1
    return (pending == 0) and (asset_pending == 0)


def apply_jar(jar_path: Path) -> int:
    repl = _run_java(jar_path, False)
    assert isinstance(repl, dict)
    with zipfile.ZipFile(jar_path, "r") as zf:
        if AURA_CACHE_ENTRY in zf.namelist():
            upd = _patch_aura_cache(zf.read(AURA_CACHE_ENTRY))
            if upd is not None:
                repl[AURA_CACHE_ENTRY] = upd
    changed = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for k, v in repl.items():
            if zf.read(k) != v:
                changed += 1
    if changed == 0:
        return 0
    rewrite_jar_atomic(jar_path, repl)
    return changed


def self_test(src_jar: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s15_na_test_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg = not check_jar(a)
        n1 = apply_jar(a)
        h1 = sha256_file(a)
        n2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        ok = neg and check_jar(a) and n1 > 0 and n2 == 0 and h1 == h2 == hb and tz is None and not bad_jij and dups == 0
        print(f"SELF_TEST {'OK' if ok else 'FAIL'}: patched={n1} IDEM={n2==0 and h1==h2} DET={h1==hb} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}")
        if not ok:
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok = check_jar(args.jar)
        print("OK" if ok else "NEEDS_PATCH")
        return 0 if ok else 1
    if args.apply:
        n = apply_jar(args.jar)
        print(f"APPLIED={n} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
