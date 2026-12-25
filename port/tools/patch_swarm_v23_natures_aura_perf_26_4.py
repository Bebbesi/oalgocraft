#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for NaturesAura-Suite perf, SDL3 & bug rework (MC 26.4).

Target jar (canonical path from client-v4-modlist.txt):
  merged-suites-v5/NaturesAura-Suite-26.4.jar

Fixes (14 classes):
1. `vazkii/patchouli/client/book/text/Word.click` (CRITICAL MC 26.4 SDL3 FIX):
   - Fixes `event.button() == 0` -> `event.button() == 1` so clickable links/entries inside
     every Patchouli guidebook respond to SDL3 left-click (matching `GuiBook.mouseClickedScaled`).
2. `vazkii/patchouli/client/gui/GuiButtonInventoryBook.extractContents`:
   - Caches `Identifier.fromNamespaceAndPath("patchouli", "textures/gui/inventory_button.png")`
     in `private static final Identifier OALGO$TEX` instead of allocating every frame.
3. `vazkii/patchouli/client/book/gui/GuiBook.drawTooltip`:
   - Replaces both `tooltip.stream().map(Component::getVisualOrderText).map(ClientTooltipComponent::create).toList()`
     calls with a zero-stream indexed helper `oalgo$toTooltipComponents(List)`.
4. `de/ellpeck/naturesaura/chunk/effect/OreSpawnEffect.update` (CRITICAL SERVER-HANG FIX):
   - Guards `if (totalWeight <= 0) return;` after `WeightedRandom.getTotalWeight(...)`.
   - Bounds the `while (true)` ore-selection loop to 16 attempts via `oalgo$oreTries`,
     preventing a permanent server-thread hang when tags are empty or blacklisted.
5. `de/ellpeck/naturesaura/chunk/effect/AnimalEffect.update`:
   - Replaces `animals.stream().filter(...).min(Comparator.comparingDouble(...))` with a
     zero-stream, zero-lambda indexed loop (`oalgo$findNearestMate`).
6. `de/ellpeck/naturesaura/chunk/effect/AngerEffect.update`:
   - Fast-exits when `level.players().isEmpty()` and passes a cached `Predicate`
     (`e instanceof NeutralMob`) to `getEntitiesOfClass` instead of materializing every
     `LivingEntity` inside a 150x150x150 AABB.
7. `de/ellpeck/naturesaura/blocks/tiles/BlockEntityAnimalContainer.tick`:
   - Adds `if (radius <= 0) return;`, replaces the double `getEntitiesOfClass` + `new HashSet<>()`
     with a single `getEntitiesOfClass` + inline inner-box exclusion, and guards
     `distance.lengthSqr() < 1e-6` before `normalize()`.
8. `de/ellpeck/naturesaura/blocks/tiles/BlockEntityTimeChanger.tick`:
   - Fast-returns on server when `this.goalTime == 0L && (this.level.getGameTime() % 20L) != 0L`,
     cutting idle `getAttachedItemFrames` entity scans & `defaultClock().orElseGet(...)` calls 20x.
9. `de/ellpeck/naturesaura/blocks/tiles/BlockEntitySnowCreator.tick`:
   - Guards `level.isLoaded(pos)` before `getHeightmapPos` / `getFluidState` / `setBlockAndUpdate`
     so a redstone-15 Snow Creator (range 30) cannot force-load neighbor chunks.
10. `de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter`:
    - Guards `level.hasChunkAt(offset)` in `extractRenderState`.
    - Moves the center `(0, 0, 0)` glint draw outside the loop in `submit` (once if
      `!state.targets.isEmpty()` instead of stacking it up to 6x per block per frame).
11. `de/ellpeck/naturesaura/events/CommonEvents.onPlayerTick`:
    - Caches `negative_imbalance` and `positive_imbalance` `Identifier`s in static finals.
12. `de/ellpeck/naturesaura/events/ClientEvents.onClientTick`:
    - Fixes `Helper.clientRecipeMap = null;` -> `RecipeMap.EMPTY` (prevents NPE on unload/rejoin).
13. `de/ellpeck/naturesaura/Helper.getClosestAirAboveGround`:
    - Uses a single `BlockPos.MutableBlockPos` and guards `level.hasChunkAt(pos)` to eliminate
      up to 64 `BlockPos` allocs per call (~12,000 allocs/sec from `ClientEvents.onClientTick`).
14. `de/ellpeck/naturesaura/chunk/AuraChunk`:
    - Replaces `makePacket`'s `.stream().map(DrainSpot::serializeNBT).toList()` with an indexed
      `ArrayList` loop.
    - Replaces `getAuraAndSpotAmount` and `getLowestAndHighestSpots` `MutableInt`/`MutableObject`
      + lambda allocations with direct loops over `drainSpots.entrySet()`.
    - Caps `auraAndSpotAmountCache` and `limitSpotCache` at 128 entries to prevent unbounded growth.

Uses OW2 ASM 9.x (`EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `Opcodes.F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`) and verifies patched classes with `java -Xverify:all`.

Usage:
  python -B port/tools/patch_swarm_v23_natures_aura_perf_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v23_natures_aura_perf_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v23_natures_aura_perf_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\NaturesAura-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

TARGET_CLASSES = [
    "vazkii/patchouli/client/book/text/Word.class",
    "vazkii/patchouli/client/gui/GuiButtonInventoryBook.class",
    "vazkii/patchouli/client/book/gui/GuiBook.class",
    "de/ellpeck/naturesaura/chunk/effect/OreSpawnEffect.class",
    "de/ellpeck/naturesaura/chunk/effect/AnimalEffect.class",
    "de/ellpeck/naturesaura/chunk/effect/AngerEffect.class",
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntityAnimalContainer.class",
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntityTimeChanger.class",
    "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySnowCreator.class",
    "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter.class",
    "de/ellpeck/naturesaura/events/CommonEvents.class",
    "de/ellpeck/naturesaura/events/ClientEvents.class",
    "de/ellpeck/naturesaura/Helper.class",
    "de/ellpeck/naturesaura/chunk/AuraChunk.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchNaturesAuraPerf {
    static final String WORD = "vazkii/patchouli/client/book/text/Word";
    static final String INV_BTN = "vazkii/patchouli/client/gui/GuiButtonInventoryBook";
    static final String GUI_BOOK = "vazkii/patchouli/client/book/gui/GuiBook";
    static final String ORE_EFF = "de/ellpeck/naturesaura/chunk/effect/OreSpawnEffect";
    static final String ANIMAL_EFF = "de/ellpeck/naturesaura/chunk/effect/AnimalEffect";
    static final String ANGER_EFF = "de/ellpeck/naturesaura/chunk/effect/AngerEffect";
    static final String BE_ANIMAL_CONT = "de/ellpeck/naturesaura/blocks/tiles/BlockEntityAnimalContainer";
    static final String BE_TIME = "de/ellpeck/naturesaura/blocks/tiles/BlockEntityTimeChanger";
    static final String BE_SNOW = "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySnowCreator";
    static final String RENDER_LL = "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter";
    static final String COMMON_EV = "de/ellpeck/naturesaura/events/CommonEvents";
    static final String CLIENT_EV = "de/ellpeck/naturesaura/events/ClientEvents";
    static final String HELPER = "de/ellpeck/naturesaura/Helper";
    static final String AURA_CHUNK = "de/ellpeck/naturesaura/chunk/AuraChunk";

    static void require(boolean cond, String msg) {
        if (!cond) {
            System.err.println("PRECONDITION_FAIL: " + msg);
            System.exit(2);
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) return true;
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) p = p.getPrevious();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode x = n.getNext();
        while (x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) x = x.getNext();
        return x;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeClass(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode v = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(v, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            try {
                analyzer.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. Word.click: SDL3 left-click is button 1 (was 0 -> IFNE)
    static int patchWord(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "click", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        require(m != null, "Word.click missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent") && mi.name.equals("button")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    if (checkOnly) return 1;
                    m.instructions.insert(n, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPNE);
                    return 1;
                }
                if (nx != null && nx.getOpcode() == Opcodes.ICONST_1 && nextReal(nx) instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IF_ICMPNE) {
                    return 0;
                }
                require(false, "Word.click unexpected button compare opcode");
            }
        }
        require(false, "Word.click missing MouseButtonEvent.button()");
        return 2;
    }

    // 2. GuiButtonInventoryBook: cache Identifier
    static int patchInvBtn(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "extractContents", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        require(m != null, "GuiButtonInventoryBook.extractContents missing");
        if (hasField(cn, "OALGO$TEX")) return 0;
        require(hasCall(m, "net/minecraft/resources/Identifier", "fromNamespaceAndPath"), "GuiButtonInventoryBook missing Identifier.fromNamespaceAndPath");
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO$TEX", "Lnet/minecraft/resources/Identifier;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new LdcInsnNode("patchouli"));
        init.add(new LdcInsnNode("textures/gui/inventory_button.png"));
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
                "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, INV_BTN, "OALGO$TEX", "Lnet/minecraft/resources/Identifier;"));
        cl.instructions.insert(init);

        int rep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/resources/Identifier") && mi.name.equals("fromNamespaceAndPath")) {
                AbstractInsnNode p2 = prevReal(n);
                AbstractInsnNode p1 = p2 != null ? prevReal(p2) : null;
                if (p1 instanceof LdcInsnNode l1 && "patchouli".equals(l1.cst)
                        && p2 instanceof LdcInsnNode l2 && "textures/gui/inventory_button.png".equals(l2.cst)) {
                    m.instructions.insertBefore(p1, new FieldInsnNode(Opcodes.GETSTATIC, INV_BTN, "OALGO$TEX", "Lnet/minecraft/resources/Identifier;"));
                    m.instructions.remove(p1);
                    m.instructions.remove(p2);
                    m.instructions.remove(n);
                    rep++;
                }
            }
            n = next;
        }
        require(rep == 1, "GuiButtonInventoryBook expected 1 replacement, got " + rep);
        return 1;
    }

    // 3. GuiBook.drawTooltip: replace 2x stream().map().map().toList() with helper loop
    static int patchGuiBook(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "drawTooltip", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V");
        require(m != null, "GuiBook.drawTooltip missing");
        if (!hasCall(m, "java/util/List", "stream")) return 0;
        if (checkOnly) return 1;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$toTooltipComponents", "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList hl = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        Object[] loc = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};
        hl.add(lLoop);
        hl.add(fNew(loc, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component", "getVisualOrderText",
                "()Lnet/minecraft/util/FormattedCharSequence;", true));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent",
                "create", "(Lnet/minecraft/util/FormattedCharSequence;)Lnet/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent;", true));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new IincInsnNode(3, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hl.add(lDone);
        hl.add(fNew(loc, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(hl);
        cn.methods.add(helper);

        int rep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(n);
                AbstractInsnNode i2 = i1 != null ? nextReal(i1) : null;
                AbstractInsnNode i3 = i2 != null ? nextReal(i2) : null;
                AbstractInsnNode i4 = i3 != null ? nextReal(i3) : null;
                AbstractInsnNode i5 = i4 != null ? nextReal(i4) : null;
                if (i5 instanceof MethodInsnNode tl && tl.owner.equals("java/util/stream/Stream") && tl.name.equals("toList")) {
                    next = i5.getNext();
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, GUI_BOOK,
                            "oalgo$toTooltipComponents", "(Ljava/util/List;)Ljava/util/List;", false));
                    m.instructions.remove(n);
                    m.instructions.remove(i1);
                    m.instructions.remove(i2);
                    m.instructions.remove(i3);
                    m.instructions.remove(i4);
                    m.instructions.remove(i5);
                    rep++;
                }
            }
            n = next;
        }
        require(rep == 2, "GuiBook.drawTooltip expected 2 stream chains, got " + rep);
        return 1;
    }

    // 4. OreSpawnEffect.update: guard totalWeight <= 0 + bound while(true) loop to 16 tries
    static int patchOreSpawn(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "update",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/chunk/LevelChunk;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;Lnet/minecraft/core/BlockPos;Ljava/lang/Integer;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot;)V");
        require(m != null, "OreSpawnEffect.update missing");
        if (hasField(cn, "oalgo$tries")) return 0;
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tries", "I", null, null));

        // Guard totalWeight <= 0 right after `WeightedRandom.getTotalWeight(...)` + `istore 10`
        boolean guardedWeight = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/random/WeightedRandom") && mi.name.equals("getTotalWeight")) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 10) {
                    LabelNode lOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    g.add(new JumpInsnNode(Opcodes.IFGT, lOk));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lOk);
                    // Preserve frame state at st.getNext() by copying nearest preceding frame
                    FrameNode prevFrame = null;
                    for (AbstractInsnNode pf = st; pf != null; pf = pf.getPrevious()) {
                        if (pf instanceof FrameNode fn) { prevFrame = fn; break; }
                    }
                    if (prevFrame != null) {
                        Object[] loc = Arrays.copyOf(prevFrame.local.toArray(), 11);
                        for (int k = prevFrame.local.size(); k < 10; k++) loc[k] = Opcodes.TOP;
                        loc[10] = Opcodes.INTEGER;
                        g.add(fNew(loc, new Object[0]));
                    }
                    m.instructions.insert(st, g);
                    guardedWeight = true;
                    break;
                }
            }
        }
        require(guardedWeight, "OreSpawnEffect totalWeight site not found");

        // Find `WeightedRandom.getRandomItem` start label & end of `for (i...)` loop (target of `ifgt 656`)
        MethodInsnNode getRandCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/random/WeightedRandom") && mi.name.equals("getRandomItem")) {
                getRandCall = mi;
                break;
            }
        }
        require(getRandCall != null, "OreSpawnEffect getRandomItem missing");
        // Walk backward to the LabelNode right before `aload_1; invokevirtual getRandom()` (start of while(true))
        LabelNode whileHead = null;
        AbstractInsnNode cur = getRandCall;
        for (int step = 0; step < 12 && cur != null; step++) {
            cur = cur.getPrevious();
            if (cur instanceof LabelNode ln) { whileHead = ln; break; }
        }
        require(whileHead != null, "OreSpawnEffect whileHead label missing");
        // Find the FrameNode right after whileHead (exact locals)
        FrameNode whileFrame = null;
        for (AbstractInsnNode n = whileHead.getNext(); n != null && n != getRandCall; n = n.getNext()) {
            if (n instanceof FrameNode fn) { whileFrame = fn; break; }
        }
        require(whileFrame != null, "OreSpawnEffect whileFrame missing");
        // Find loop-continue target: first jump whose target is after getRandCall (i.e. `if_acmpeq ... goto 656`)
        LabelNode outerContinue = null;
        AbstractInsnNode p = prevReal(whileHead);
        if (p instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
            outerContinue = j.label;
        }
        require(outerContinue != null, "OreSpawnEffect outerContinue label missing");

        // Reset oalgo$tries = 0 right before whileHead (actually insert on the branch entering whileHead: after outerContinue's preceding `goto outerContinue`!)
        // Even simpler: reset `this.oalgo$tries = 0` at top of outer `for (i = 0; ...)` loop (right before `aload 11` / `get(i % size)`) AND increment+cap inside whileHead!
        // Find `aload 11` (powders.get) inside outer loop
        LabelNode outerTop = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != whileHead; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("get")) {
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof LabelNode ln) { outerTop = ln; break; }
                }
                break;
            }
        }
        require(outerTop != null, "OreSpawnEffect outerTop label missing");
        InsnList reset = new InsnList();
        reset.add(new VarInsnNode(Opcodes.ALOAD, 0));
        reset.add(new InsnNode(Opcodes.ICONST_0));
        reset.add(new FieldInsnNode(Opcodes.PUTFIELD, ORE_EFF, "oalgo$tries", "I"));
        // Insert right after outerTop's frame (so frame stays intact)
        AbstractInsnNode insertResetAfter = outerTop;
        if (outerTop.getNext() instanceof FrameNode fn) insertResetAfter = fn;
        m.instructions.insert(insertResetAfter, reset);

        // Insert `if (this.oalgo$tries++ >= 16) goto outerContinue;` right after whileFrame
        InsnList guard = new InsnList();
        LabelNode lKeep = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, ORE_EFF, "oalgo$tries", "I"));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lKeep));
        guard.add(new InsnNode(Opcodes.POP2));
        guard.add(new JumpInsnNode(Opcodes.GOTO, outerContinue));
        guard.add(lKeep);
        guard.add(fNew(whileFrame.local.toArray(), new Object[]{ORE_EFF, Opcodes.INTEGER}));
        guard.add(new InsnNode(Opcodes.ICONST_1));
        guard.add(new InsnNode(Opcodes.IADD));
        guard.add(new FieldInsnNode(Opcodes.PUTFIELD, ORE_EFF, "oalgo$tries", "I"));
        m.instructions.insert(whileFrame, guard);
        return 1;
    }

    // 5. AnimalEffect.update: replace stream().filter().min() with zero-alloc helper
    static int patchAnimalEffect(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "update",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/chunk/LevelChunk;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;Lnet/minecraft/core/BlockPos;Ljava/lang/Integer;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot;)V");
        require(m != null, "AnimalEffect.update missing");
        if (!hasCall(m, "java/util/List", "stream")) return 0;
        if (checkOnly) return 1;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$findNearestMate",
                "(Ljava/util/List;Lnet/minecraft/world/entity/animal/Animal;)Ljava/util/Optional;", null, null);
        InsnList hl = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        hl.add(new InsnNode(Opcodes.ACONST_NULL));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Double", "MAX_VALUE", "D"));
        hl.add(new InsnNode(Opcodes.POP));
        hl.add(new LdcInsnNode(Double.MAX_VALUE));
        hl.add(new VarInsnNode(Opcodes.DSTORE, 3));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 5));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] loc = new Object[]{"java/util/List", "net/minecraft/world/entity/animal/Animal",
                "net/minecraft/world/entity/animal/Animal", Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER};
        hl.add(lLoop);
        hl.add(fNew(loc, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/animal/Animal"));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 7));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "isInLove", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "isBaby", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "distanceToSqr",
                "(Lnet/minecraft/world/entity/Entity;)D", false));
        hl.add(new VarInsnNode(Opcodes.DSTORE, 8));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 8));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 3));
        hl.add(new InsnNode(Opcodes.DCMPG));
        hl.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 8));
        hl.add(new VarInsnNode(Opcodes.DSTORE, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(lNext);
        hl.add(fNew(loc, new Object[0]));
        hl.add(new IincInsnNode(5, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hl.add(lDone);
        hl.add(fNew(loc, new Object[0]));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable",
                "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        // Clean dead GETSTATIC MAX_VALUE + POP
        helper.instructions.add(hl);
        helper.instructions.remove(helper.instructions.get(2));
        helper.instructions.remove(helper.instructions.get(2));
        cn.methods.add(helper);

        int rep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode i1 = nextReal(n);
                AbstractInsnNode i2 = i1 != null ? nextReal(i1) : null;
                AbstractInsnNode i3 = i2 != null ? nextReal(i2) : null;
                AbstractInsnNode i4 = i3 != null ? nextReal(i3) : null;
                AbstractInsnNode i5 = i4 != null ? nextReal(i4) : null;
                AbstractInsnNode i6 = i5 != null ? nextReal(i5) : null;
                AbstractInsnNode i7 = i6 != null ? nextReal(i6) : null;
                // Pattern: aload first; indy test; filter; aload first; indy applyAsDouble; comparingDouble; min
                if (i7 instanceof MethodInsnNode mn7 && mn7.owner.equals("java/util/stream/Stream") && mn7.name.equals("min")) {
                    next = i7.getNext();
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(i1.getOpcode(), ((VarInsnNode) i1).var));
                    call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ANIMAL_EFF, "oalgo$findNearestMate",
                            "(Ljava/util/List;Lnet/minecraft/world/entity/animal/Animal;)Ljava/util/Optional;", false));
                    m.instructions.insertBefore(n, call);
                    for (AbstractInsnNode rm : new AbstractInsnNode[]{n, i1, i2, i3, i4, i5, i6, i7}) m.instructions.remove(rm);
                    rep++;
                    break;
                }
            }
            n = next;
        }
        require(rep == 1, "AnimalEffect stream pipeline not matched");
        return 1;
    }

    // 6. AngerEffect.update: fast-exit when no players + predicate filter in getEntitiesOfClass
    static int patchAngerEffect(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "update",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/chunk/LevelChunk;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;Lnet/minecraft/core/BlockPos;Ljava/lang/Integer;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot;)V");
        require(m != null, "AngerEffect.update missing");
        if (hasField(cn, "OALGO$IS_NEUTRAL")) return 0;
        if (checkOnly) return 1;
        cn.interfaces.add("java/util/function/Predicate");
        // Actually put Predicate on static helper method? No, make AngerEffect itself NOT implement Predicate; use lambda or anonymous? Just add static final field via INVOKEDYNAMIC in <clinit> or tiny inner check: wait, AngerEffect is instantiated per chunk, so implementing Predicate directly on AngerEffect with `test(Object o)` is zero-alloc AND zero extra class!
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO$IS_NEUTRAL", "Ljava/util/function/Predicate;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, ANGER_EFF));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ANGER_EFF, "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, ANGER_EFF, "OALGO$IS_NEUTRAL", "Ljava/util/function/Predicate;"));
        cl.instructions.insert(init);

        MethodNode test = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC, "test", "(Ljava/lang/Object;)Z", null, null);
        test.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        test.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/NeutralMob"));
        test.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(test);

        // Prepend `if (level.players().isEmpty()) return;`
        LabelNode lHasPlayers = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "players", "()Ljava/util/List;", false));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lHasPlayers));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lHasPlayers);
        pre.add(fNew(new Object[]{
                ANGER_EFF, "net/minecraft/world/level/Level", "net/minecraft/world/level/chunk/LevelChunk",
                "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk", "net/minecraft/core/BlockPos",
                "java/lang/Integer", "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot"
        }, new Object[0]));
        m.instructions.insert(pre);

        // Upgrade 2-arg getEntitiesOfClass to 3-arg with OALGO$IS_NEUTRAL
        int rep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getEntitiesOfClass") && mi.desc.equals("(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;")) {
                m.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, ANGER_EFF, "OALGO$IS_NEUTRAL", "Ljava/util/function/Predicate;"));
                mi.desc = "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;";
                rep++;
            }
        }
        require(rep == 1, "AngerEffect getEntitiesOfClass not matched");
        return 1;
    }

    // 7. BlockEntityAnimalContainer.tick: radius<=0 fast exit + single scan + zero HashSet + zero-length guard
    static int patchAnimalContainer(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "tick", "()V");
        require(m != null, "BlockEntityAnimalContainer.tick missing");
        boolean hasSet = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals("java/util/HashSet")) { hasSet = true; break; }
        }
        if (!hasSet) return 0;
        if (checkOnly) return 1;

        // Clean full replacement of tick() with identical push semantics
        InsnList il = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BE_ANIMAL_CONT, "getRadius", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(Lnet/minecraft/core/BlockPos;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/animal/Animal;")));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] loopL = new Object[]{
                BE_ANIMAL_CONT, Opcodes.INTEGER, "net/minecraft/world/phys/AABB", "net/minecraft/world/phys/AABB",
                "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lLoop);
        il.add(fNew(loopL, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/animal/Animal"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // Skip if animal bounding box intersects inner box (same exclusion as original animalsInRange.contains)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "getBoundingBox",
                "()Lnet/minecraft/world/phys/AABB;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "intersects",
                "(Lnet/minecraft/world/phys/AABB;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "position",
                "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "subtract",
                "(DDD)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "lengthSqr", "()D", false));
        il.add(new LdcInsnNode(1.0e-6d));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLT, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "normalize",
                "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new LdcInsnNode(-0.15d));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "scale",
                "(D)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "setDeltaMovement",
                "(Lnet/minecraft/world/phys/Vec3;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getRandom",
                "()Lnet/minecraft/util/RandomSource;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextBoolean", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "getEyePosition",
                "(F)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/Animal", "getLookAngle",
                "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "add",
                "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BE_ANIMAL_CONT, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new TypeInsnNode(Opcodes.NEW, "de/ellpeck/naturesaura/packet/PacketParticles"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        il.add(new InsnNode(Opcodes.D2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        il.add(new InsnNode(Opcodes.D2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        il.add(new InsnNode(Opcodes.D2F));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/ellpeck/naturesaura/packet/PacketParticles$Type", "ANIMAL_CONTAINER",
                "Lde/ellpeck/naturesaura/packet/PacketParticles$Type;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "de/ellpeck/naturesaura/packet/PacketParticles", "<init>",
                "(FFFLde/ellpeck/naturesaura/packet/PacketParticles$Type;[I)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/packet/PacketHandler", "sendToAllAround",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ILnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        il.add(lNext);
        il.add(fNew(loopL, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lRet);
        il.add(fNew(new Object[]{BE_ANIMAL_CONT}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    // 8. BlockEntityTimeChanger.tick: idle 20-tick gate before getAttachedItemFrames()
    static int patchTimeChanger(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "tick", "()V");
        require(m != null, "BlockEntityTimeChanger.tick missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && Long.valueOf(20L).equals(l.cst)) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode mi && mi.name.equals("getGameTime")) {
                    // Check if already at top of server branch (before getAttachedItemFrames)
                    boolean seenFrames = false;
                    for (AbstractInsnNode c = m.instructions.getFirst(); c != n; c = c.getNext()) {
                        if (c instanceof MethodInsnNode cm && cm.name.equals("getAttachedItemFrames")) { seenFrames = true; break; }
                    }
                    if (!seenFrames) return 0;
                    break;
                }
            }
        }
        if (checkOnly) return 1;
        // Prepend: if (!this.level.isClientSide() && this.goalTime == 0L && (this.level.getGameTime() % 20L) != 0L) return;
        LabelNode lCont = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, BE_TIME, "level", "Lnet/minecraft/world/level/Level;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, BE_TIME, "goalTime", "J"));
        pre.add(new InsnNode(Opcodes.LCONST_0));
        pre.add(new InsnNode(Opcodes.LCMP));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, BE_TIME, "level", "Lnet/minecraft/world/level/Level;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        pre.add(new LdcInsnNode(20L));
        pre.add(new InsnNode(Opcodes.LREM));
        pre.add(new InsnNode(Opcodes.LCONST_0));
        pre.add(new InsnNode(Opcodes.LCMP));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lCont);
        pre.add(fNew(new Object[]{BE_TIME}, new Object[0]));
        m.instructions.insert(pre);
        return 1;
    }

    // 9. BlockEntitySnowCreator.tick: guard isLoaded(pos) before getHeightmapPos
    static int patchSnowCreator(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "tick", "()V");
        require(m != null, "BlockEntitySnowCreator.tick missing");
        if (hasCall(m, "net/minecraft/world/level/Level", "isLoaded")) return 0;
        if (checkOnly) return 1;
        // Find `invokevirtual Level.getHeightmapPos` and its preceding `astore 6` + loop increment label
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("getHeightmapPos")) {
                // Find start of `this.level.getHeightmapPos` (4 insns back: aload_0, getfield level, getstatic Types, aload_6)
                AbstractInsnNode aload6 = prevReal(n);
                AbstractInsnNode getTypes = prevReal(aload6);
                AbstractInsnNode getLvl = prevReal(getTypes);
                AbstractInsnNode aload0 = prevReal(getLvl);
                // Find `iinc 3, 1` label
                LabelNode lInc = null;
                for (AbstractInsnNode s = n; s != null; s = s.getNext()) {
                    if (s instanceof IincInsnNode inc && inc.var == 3) {
                        AbstractInsnNode prev = inc.getPrevious();
                        while (prev != null && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                        lInc = (LabelNode) prev;
                        break;
                    }
                }
                require(lInc != null && aload0 != null, "BlockEntitySnowCreator loop inc/start not found");
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, BE_SNOW, "level", "Lnet/minecraft/world/level/Level;"));
                g.add(new VarInsnNode(Opcodes.ALOAD, 6));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                g.add(new JumpInsnNode(Opcodes.GOTO, lInc));
                g.add(lOk);
                g.add(fNew(new Object[]{BE_SNOW, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, "net/minecraft/core/BlockPos"}, new Object[0]));
                m.instructions.insertBefore(aload0, g);
                return 1;
            }
        }
        require(false, "BlockEntitySnowCreator.tick getHeightmapPos missing");
        return 2;
    }

    // 10. RenderLowerLimiter: hasChunkAt guard in extractRenderState + draw center glint ONCE in submit
    static int patchRenderLowerLimiter(ClassNode cn, boolean checkOnly) {
        MethodNode ex = findMethod(cn, "extractRenderState",
                "(Lde/ellpeck/naturesaura/blocks/tiles/BlockEntityLowerLimiter;Lde/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        MethodNode sub = findMethod(cn, "submit",
                "(Lde/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V");
        require(ex != null && sub != null, "RenderLowerLimiter methods missing");
        if (hasCall(ex, "net/minecraft/world/level/Level", "hasChunkAt")) {
            // Also repair v1 frame bug where locals[9] (Direction) was set to TOP before getBlockEntity
            boolean needsRepair = false;
            for (AbstractInsnNode n = ex.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("hasChunkAt")) {
                    for (AbstractInsnNode s = n; s != null; s = s.getNext()) {
                        if (s instanceof FrameNode fn) {
                            if (fn.local != null && fn.local.size() > 9 && Integer.valueOf(Opcodes.TOP).equals(fn.local.get(9))) {
                                if (checkOnly) return 1;
                                fn.local.set(9, "net/minecraft/core/Direction");
                                needsRepair = true;
                            }
                            break;
                        }
                    }
                    break;
                }
            }
            return needsRepair ? 1 : 0;
        }
        if (checkOnly) return 1;

        // Guard hasChunkAt(offset) before getBlockEntity(offset) in extractRenderState
        boolean exDone = false;
        for (AbstractInsnNode n = ex.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("getBlockEntity")) {
                AbstractInsnNode aloadOffset = prevReal(n);
                AbstractInsnNode getLvl = prevReal(aloadOffset);
                AbstractInsnNode aloadTe = prevReal(getLvl);
                // Jump to loop continue label (the `iinc` at bottom of for loop)
                LabelNode lNext = null;
                for (AbstractInsnNode s = n; s != null; s = s.getNext()) {
                    if (s instanceof IincInsnNode) {
                        for (AbstractInsnNode b = s.getPrevious(); b != null; b = b.getPrevious()) {
                            if (b instanceof LabelNode ln) { lNext = ln; break; }
                        }
                        break;
                    }
                }
                require(lNext != null && aloadTe != null, "RenderLowerLimiter loop continue missing");
                FrameNode pf = null;
                for (AbstractInsnNode s = aloadTe; s != null; s = s.getPrevious()) {
                    if (s instanceof FrameNode fn) { pf = fn; break; }
                }
                LabelNode lLoaded = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/blocks/tiles/BlockEntityLowerLimiter",
                        "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                g.add(new VarInsnNode(Opcodes.ALOAD, ((VarInsnNode) aloadOffset).var));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "hasChunkAt",
                        "(Lnet/minecraft/core/BlockPos;)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
                g.add(new JumpInsnNode(Opcodes.GOTO, lNext));
                g.add(lLoaded);
                int offVar = ((VarInsnNode) aloadOffset).var;
                if (pf != null) {
                    Object[] loc = Arrays.copyOf(pf.local.toArray(), Math.max(pf.local.size(), offVar + 1));
                    for (int k = pf.local.size(); k < offVar; k++) loc[k] = Opcodes.TOP;
                    if (offVar > 9) loc[9] = "net/minecraft/core/Direction";
                    loc[offVar] = "net/minecraft/core/BlockPos";
                    g.add(fNew(loc, new Object[0]));
                }
                ex.instructions.insertBefore(aloadTe, g);
                exDone = true;
                break;
            }
        }
        require(exDone, "RenderLowerLimiter extractRenderState site not found");

        // Replace submit() cleanly so center (0,0,0) glint renders ONCE if !targets.isEmpty()
        InsnList sl = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] topL = new Object[]{
                RENDER_LL,
                "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State",
                "com/mojang/blaze3d/vertex/PoseStack",
                "net/minecraft/client/renderer/SubmitNodeCollector",
                "net/minecraft/client/renderer/state/level/CameraRenderState"
        };
        Object[] loopL = new Object[]{
                RENDER_LL,
                "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State",
                "com/mojang/blaze3d/vertex/PoseStack",
                "net/minecraft/client/renderer/SubmitNodeCollector",
                "net/minecraft/client/renderer/state/level/CameraRenderState",
                "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };
        sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State",
                "targets", "Ljava/util/List;"));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        sl.add(new VarInsnNode(Opcodes.ISTORE, 7));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        sl.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new VarInsnNode(Opcodes.ISTORE, 6));
        sl.add(lLoop);
        sl.add(fNew(loopL, new Object[0]));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        sl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        sl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        sl.add(new TypeInsnNode(Opcodes.CHECKCAST, "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$GlintTarget"));
        sl.add(new VarInsnNode(Opcodes.ASTORE, 8));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, RENDER_LL, "model",
                "Lde/ellpeck/naturesaura/blocks/tiles/render/RenderGeneratorLimitRemover$ModelLimitRemoverGlint;"));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$GlintTarget", "dx", "()I", false));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$GlintTarget", "dy", "()I", false));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$GlintTarget", "dz", "()I", false));
        sl.add(new FieldInsnNode(Opcodes.GETSTATIC, RENDER_LL, "RES", "Lnet/minecraft/resources/Identifier;"));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$GlintTarget", "alpha", "()F", false));
        sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/blocks/tiles/render/RenderGeneratorLimitRemover",
                "renderGlint", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lde/ellpeck/naturesaura/blocks/tiles/render/RenderGeneratorLimitRemover$ModelLimitRemoverGlint;IIILnet/minecraft/resources/Identifier;F)V", false));
        sl.add(new IincInsnNode(6, 1));
        sl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        sl.add(lDone);
        sl.add(fNew(new Object[]{
                RENDER_LL,
                "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State",
                "com/mojang/blaze3d/vertex/PoseStack",
                "net/minecraft/client/renderer/SubmitNodeCollector",
                "net/minecraft/client/renderer/state/level/CameraRenderState",
                "java/util/List", Opcodes.TOP, Opcodes.INTEGER
        }, new Object[0]));
        LabelNode lRet = new LabelNode();
        sl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        sl.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, RENDER_LL, "model",
                "Lde/ellpeck/naturesaura/blocks/tiles/render/RenderGeneratorLimitRemover$ModelLimitRemoverGlint;"));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new InsnNode(Opcodes.ICONST_0));
        sl.add(new FieldInsnNode(Opcodes.GETSTATIC, RENDER_LL, "RES", "Lnet/minecraft/resources/Identifier;"));
        sl.add(new InsnNode(Opcodes.FCONST_1));
        sl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/blocks/tiles/render/RenderGeneratorLimitRemover",
                "renderGlint", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lde/ellpeck/naturesaura/blocks/tiles/render/RenderGeneratorLimitRemover$ModelLimitRemoverGlint;IIILnet/minecraft/resources/Identifier;F)V", false));
        sl.add(lRet);
        sl.add(fNew(new Object[]{
                RENDER_LL,
                "de/ellpeck/naturesaura/blocks/tiles/render/RenderLowerLimiter$State",
                "com/mojang/blaze3d/vertex/PoseStack",
                "net/minecraft/client/renderer/SubmitNodeCollector",
                "net/minecraft/client/renderer/state/level/CameraRenderState",
                "java/util/List", Opcodes.TOP, Opcodes.INTEGER
        }, new Object[0]));
        sl.add(new InsnNode(Opcodes.RETURN));
        sub.instructions.clear();
        sub.instructions.add(sl);
        sub.tryCatchBlocks.clear();
        sub.localVariables = null;
        return 1;
    }

    // 11. CommonEvents.onPlayerTick: cache negative/positive imbalance Identifiers
    static int patchCommonEvents(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "onPlayerTick", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        require(m != null, "CommonEvents.onPlayerTick missing");
        if (hasField(cn, "OALGO$NEG_IMB")) return 0;
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO$NEG_IMB", "Lnet/minecraft/resources/Identifier;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "OALGO$POS_IMB", "Lnet/minecraft/resources/Identifier;", null, null));
        MethodNode cl = ensureClinit(cn);
        InsnList init = new InsnList();
        init.add(new LdcInsnNode("naturesaura"));
        init.add(new LdcInsnNode("negative_imbalance"));
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
                "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, COMMON_EV, "OALGO$NEG_IMB", "Lnet/minecraft/resources/Identifier;"));
        init.add(new LdcInsnNode("naturesaura"));
        init.add(new LdcInsnNode("positive_imbalance"));
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
                "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, COMMON_EV, "OALGO$POS_IMB", "Lnet/minecraft/resources/Identifier;"));
        cl.instructions.insert(init);

        int rep = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/resources/Identifier") && mi.name.equals("fromNamespaceAndPath")) {
                AbstractInsnNode p2 = prevReal(n);
                AbstractInsnNode p1 = p2 != null ? prevReal(p2) : null;
                if (p1 instanceof LdcInsnNode l1 && "naturesaura".equals(l1.cst) && p2 instanceof LdcInsnNode l2) {
                    String fName = "negative_imbalance".equals(l2.cst) ? "OALGO$NEG_IMB"
                            : "positive_imbalance".equals(l2.cst) ? "OALGO$POS_IMB" : null;
                    if (fName != null) {
                        m.instructions.insertBefore(p1, new FieldInsnNode(Opcodes.GETSTATIC, COMMON_EV, fName, "Lnet/minecraft/resources/Identifier;"));
                        m.instructions.remove(p1);
                        m.instructions.remove(p2);
                        m.instructions.remove(n);
                        rep++;
                    }
                }
            }
            n = next;
        }
        require(rep == 2, "CommonEvents.onPlayerTick expected 2 Identifier caches, got " + rep);
        return 1;
    }

    // 12. ClientEvents.onClientTick: Helper.clientRecipeMap = null -> RecipeMap.EMPTY (NPE fix)
    static int patchClientEvents(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "onClientTick", "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Post;)V");
        require(m != null, "ClientEvents.onClientTick missing");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC
                    && f.owner.equals(HELPER) && f.name.equals("clientRecipeMap")) {
                AbstractInsnNode prev = prevReal(n);
                if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                    if (checkOnly) return 1;
                    m.instructions.insertBefore(prev, new FieldInsnNode(Opcodes.GETSTATIC,
                            "net/minecraft/world/item/crafting/RecipeMap", "EMPTY",
                            "Lnet/minecraft/world/item/crafting/RecipeMap;"));
                    m.instructions.remove(prev);
                    return 1;
                }
                if (prev instanceof FieldInsnNode pf && pf.owner.equals("net/minecraft/world/item/crafting/RecipeMap") && pf.name.equals("EMPTY")) {
                    return 0;
                }
            }
        }
        require(false, "ClientEvents.onClientTick clientRecipeMap assignment missing");
        return 2;
    }

    // 13. Helper.getClosestAirAboveGround: MutableBlockPos + hasChunkAt guard (0 allocs on miss!)
    static int patchHelper(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "getClosestAirAboveGround",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;I)Lnet/minecraft/core/BlockPos;");
        require(m != null, "Helper.getClosestAirAboveGround missing");
        if (hasCall(m, "net/minecraft/world/level/Level", "hasChunkAt")) return 0;
        if (checkOnly) return 1;
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lDown = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "(III)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "hasChunkAt", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        Object[] loc = new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER
        };
        il.add(lLoop);
        il.add(fNew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        // Up check
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isEmptyBlock", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDown));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "setY", "(I)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isEmptyBlock", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDown));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "above", "(I)Lnet/minecraft/core/BlockPos;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // Down check
        il.add(lDown);
        il.add(fNew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "setY", "(I)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isEmptyBlock", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "setY", "(I)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isEmptyBlock", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "below", "(I)Lnet/minecraft/core/BlockPos;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNext);
        il.add(fNew(loc, new Object[0]));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(fNew(new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos"
        }, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.clear();
        m.instructions.add(il);
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        return 1;
    }

    // 14. AuraChunk: zero-stream makePacket + zero-lambda getAuraAndSpotAmount / getLowestAndHighestSpots + cache cap 128
    static int patchAuraChunk(ClassNode cn, boolean checkOnly) {
        MethodNode mk = findMethod(cn, "makePacket", "()Lde/ellpeck/naturesaura/packet/PacketAuraChunk;");
        MethodNode ga = findMethod(cn, "getAuraAndSpotAmount", "(Lnet/minecraft/core/BlockPos;I)Lorg/apache/commons/lang3/tuple/Pair;");
        MethodNode gl = findMethod(cn, "getLowestAndHighestSpots", "(Lnet/minecraft/core/BlockPos;I)[Lorg/apache/commons/lang3/tuple/Pair;");
        require(mk != null && ga != null && gl != null, "AuraChunk methods missing");
        if (!hasCall(mk, "java/util/Collection", "stream")) return 0;
        if (checkOnly) return 1;

        // makePacket()
        InsnList ml = new InsnList();
        LabelNode mLoop = new LabelNode();
        LabelNode mDone = new LabelNode();
        ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ml.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "chunk", "Lnet/minecraft/world/level/chunk/LevelChunk;"));
        ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getPos", "()Lnet/minecraft/world/level/ChunkPos;", false));
        ml.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ml.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "drainSpots", "Ljava/util/Map;"));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        ml.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ml.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ml.add(new InsnNode(Opcodes.DUP));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        ml.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ml.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ml.add(new VarInsnNode(Opcodes.ASTORE, 4));
        Object[] mLoc = new Object[]{AURA_CHUNK, "net/minecraft/world/level/ChunkPos", "java/util/Collection", "java/util/ArrayList", "java/util/Iterator"};
        ml.add(mLoop);
        ml.add(fNew(mLoc, new Object[0]));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ml.add(new JumpInsnNode(Opcodes.IFEQ, mDone));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ml.add(new TypeInsnNode(Opcodes.CHECKCAST, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot"));
        ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot", "serializeNBT",
                "()Lnet/minecraft/nbt/CompoundTag;", false));
        ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ml.add(new InsnNode(Opcodes.POP));
        ml.add(new JumpInsnNode(Opcodes.GOTO, mLoop));
        ml.add(mDone);
        ml.add(fNew(mLoc, new Object[0]));
        ml.add(new TypeInsnNode(Opcodes.NEW, "de/ellpeck/naturesaura/packet/PacketAuraChunk"));
        ml.add(new InsnNode(Opcodes.DUP));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "x", "()I", false));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "z", "()I", false));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ml.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "de/ellpeck/naturesaura/packet/PacketAuraChunk", "<init>", "(IILjava/util/Collection;)V", false));
        ml.add(new InsnNode(Opcodes.ARETURN));
        mk.instructions.clear();
        mk.instructions.add(ml);
        mk.localVariables = null;

        // getAuraAndSpotAmount(BlockPos, int)
        InsnList al = new InsnList();
        LabelNode aLoop = new LabelNode();
        LabelNode aNext = new LabelNode();
        LabelNode aPut = new LabelNode();
        LabelNode aRet = new LabelNode();
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "auraAndSpotAmountCache", "Lcom/google/common/collect/Table;"));
        al.add(new VarInsnNode(Opcodes.ALOAD, 1));
        al.add(new VarInsnNode(Opcodes.ILOAD, 2));
        al.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "get",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        al.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/apache/commons/lang3/tuple/Pair"));
        al.add(new VarInsnNode(Opcodes.ASTORE, 3));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new JumpInsnNode(Opcodes.IFNONNULL, aRet));
        al.add(new InsnNode(Opcodes.ICONST_0));
        al.add(new VarInsnNode(Opcodes.ISTORE, 4));
        al.add(new InsnNode(Opcodes.ICONST_0));
        al.add(new VarInsnNode(Opcodes.ISTORE, 5));
        al.add(new VarInsnNode(Opcodes.ILOAD, 2));
        al.add(new VarInsnNode(Opcodes.ILOAD, 2));
        al.add(new InsnNode(Opcodes.IMUL));
        al.add(new InsnNode(Opcodes.I2D));
        al.add(new VarInsnNode(Opcodes.DSTORE, 6));
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "drainSpots", "Ljava/util/Map;"));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        al.add(new VarInsnNode(Opcodes.ASTORE, 8));
        Object[] aLoc = new Object[]{AURA_CHUNK, "net/minecraft/core/BlockPos", Opcodes.INTEGER, "org/apache/commons/lang3/tuple/Pair",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, "java/util/Iterator"};
        al.add(aLoop);
        al.add(fNew(aLoc, new Object[0]));
        al.add(new VarInsnNode(Opcodes.ALOAD, 8));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        al.add(new JumpInsnNode(Opcodes.IFEQ, aPut));
        al.add(new VarInsnNode(Opcodes.ALOAD, 8));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        al.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        al.add(new VarInsnNode(Opcodes.ASTORE, 9));
        al.add(new VarInsnNode(Opcodes.ALOAD, 9));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        al.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        al.add(new VarInsnNode(Opcodes.ALOAD, 1));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        al.add(new VarInsnNode(Opcodes.DLOAD, 6));
        al.add(new InsnNode(Opcodes.DCMPG));
        al.add(new JumpInsnNode(Opcodes.IFGT, aNext));
        al.add(new VarInsnNode(Opcodes.ILOAD, 4));
        al.add(new VarInsnNode(Opcodes.ALOAD, 9));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        al.add(new TypeInsnNode(Opcodes.CHECKCAST, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot"));
        al.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot", "intValue", "()I", false));
        al.add(new InsnNode(Opcodes.IADD));
        al.add(new VarInsnNode(Opcodes.ISTORE, 4));
        al.add(new IincInsnNode(5, 1));
        al.add(aNext);
        al.add(fNew(aLoc, new Object[0]));
        al.add(new JumpInsnNode(Opcodes.GOTO, aLoop));
        al.add(aPut);
        al.add(fNew(aLoc, new Object[0]));
        al.add(new VarInsnNode(Opcodes.ILOAD, 4));
        al.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        al.add(new VarInsnNode(Opcodes.ILOAD, 5));
        al.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        al.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Pair", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Pair;", false));
        al.add(new VarInsnNode(Opcodes.ASTORE, 3));
        LabelNode aDoPut = new LabelNode();
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "auraAndSpotAmountCache", "Lcom/google/common/collect/Table;"));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "size", "()I", true));
        al.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        al.add(new JumpInsnNode(Opcodes.IF_ICMPLE, aDoPut));
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "auraAndSpotAmountCache", "Lcom/google/common/collect/Table;"));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "clear", "()V", true));
        al.add(aDoPut);
        al.add(fNew(aLoc, new Object[0]));
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "auraAndSpotAmountCache", "Lcom/google/common/collect/Table;"));
        al.add(new VarInsnNode(Opcodes.ALOAD, 1));
        al.add(new VarInsnNode(Opcodes.ILOAD, 2));
        al.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        al.add(new InsnNode(Opcodes.POP));
        al.add(aRet);
        al.add(fNew(new Object[]{AURA_CHUNK, "net/minecraft/core/BlockPos", Opcodes.INTEGER, "org/apache/commons/lang3/tuple/Pair"}, new Object[0]));
        al.add(new VarInsnNode(Opcodes.ALOAD, 3));
        al.add(new InsnNode(Opcodes.ARETURN));
        ga.instructions.clear();
        ga.instructions.add(al);
        ga.localVariables = null;

        // getLowestAndHighestSpots(BlockPos, int)
        InsnList ll = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lChkLow = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lPut = new LabelNode();
        LabelNode lDoPut = new LabelNode();
        LabelNode lRet = new LabelNode();
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "limitSpotCache", "Lcom/google/common/collect/Table;"));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "get",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        ll.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Lorg/apache/commons/lang3/tuple/Pair;"));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ll.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        ll.add(new InsnNode(Opcodes.ACONST_NULL));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 4)); // lowestSpot
        ll.add(new InsnNode(Opcodes.ACONST_NULL));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 5)); // highestSpot
        ll.add(new LdcInsnNode(Integer.MAX_VALUE));
        ll.add(new VarInsnNode(Opcodes.ISTORE, 6)); // lowestAmt
        ll.add(new LdcInsnNode(Integer.MIN_VALUE));
        ll.add(new VarInsnNode(Opcodes.ISTORE, 7)); // highestAmt
        ll.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ll.add(new InsnNode(Opcodes.IMUL));
        ll.add(new InsnNode(Opcodes.I2D));
        ll.add(new VarInsnNode(Opcodes.DSTORE, 8)); // r2
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "drainSpots", "Ljava/util/Map;"));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 10));
        Object[] lLoc = new Object[]{AURA_CHUNK, "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                "[Lorg/apache/commons/lang3/tuple/Pair;", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, "java/util/Iterator"};
        Object[] lLoc13 = new Object[]{AURA_CHUNK, "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                "[Lorg/apache/commons/lang3/tuple/Pair;", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, "java/util/Iterator",
                "java/util/Map$Entry", "net/minecraft/core/BlockPos", Opcodes.INTEGER};
        ll.add(lLoop);
        ll.add(fNew(lLoc, new Object[0]));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ll.add(new JumpInsnNode(Opcodes.IFEQ, lPut));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ll.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 11));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ll.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 12));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "distSqr", "(Lnet/minecraft/core/Vec3i;)D", false));
        ll.add(new VarInsnNode(Opcodes.DLOAD, 8));
        ll.add(new InsnNode(Opcodes.DCMPG));
        ll.add(new JumpInsnNode(Opcodes.IFGT, lNext));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ll.add(new TypeInsnNode(Opcodes.CHECKCAST, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot"));
        ll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot", "intValue", "()I", false));
        ll.add(new VarInsnNode(Opcodes.ISTORE, 13));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ll.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lChkLow));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ll.add(new VarInsnNode(Opcodes.ISTORE, 7));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ll.add(lChkLow);
        ll.add(fNew(lLoc13, new Object[0]));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ll.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNext));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ll.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ll.add(lNext);
        ll.add(fNew(lLoc, new Object[0]));
        ll.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        ll.add(lPut);
        ll.add(fNew(lLoc, new Object[0]));
        ll.add(new InsnNode(Opcodes.ICONST_2));
        ll.add(new TypeInsnNode(Opcodes.ANEWARRAY, "org/apache/commons/lang3/tuple/Pair"));
        ll.add(new InsnNode(Opcodes.DUP));
        ll.add(new InsnNode(Opcodes.ICONST_0));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Pair", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Pair;", false));
        ll.add(new InsnNode(Opcodes.AASTORE));
        ll.add(new InsnNode(Opcodes.DUP));
        ll.add(new InsnNode(Opcodes.ICONST_1));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Pair", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Pair;", false));
        ll.add(new InsnNode(Opcodes.AASTORE));
        ll.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "limitSpotCache", "Lcom/google/common/collect/Table;"));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "size", "()I", true));
        ll.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        ll.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lDoPut));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "limitSpotCache", "Lcom/google/common/collect/Table;"));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "clear", "()V", true));
        ll.add(lDoPut);
        ll.add(fNew(lLoc, new Object[0]));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ll.add(new FieldInsnNode(Opcodes.GETFIELD, AURA_CHUNK, "limitSpotCache", "Lcom/google/common/collect/Table;"));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ll.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ll.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        ll.add(new InsnNode(Opcodes.POP));
        ll.add(lRet);
        ll.add(fNew(new Object[]{AURA_CHUNK, "net/minecraft/core/BlockPos", Opcodes.INTEGER, "[Lorg/apache/commons/lang3/tuple/Pair;"}, new Object[0]));
        ll.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ll.add(new InsnNode(Opcodes.ARETURN));
        gl.instructions.clear();
        gl.instructions.add(ll);
        gl.localVariables = null;
        return 1;
    }

    static int patchEntry(String entry, byte[] bytes, boolean checkOnly, Map<String, byte[]> out) throws Exception {
        ClassNode cn = readClass(bytes);
        int rc = switch (cn.name) {
            case WORD -> patchWord(cn, checkOnly);
            case INV_BTN -> patchInvBtn(cn, checkOnly);
            case GUI_BOOK -> patchGuiBook(cn, checkOnly);
            case ORE_EFF -> patchOreSpawn(cn, checkOnly);
            case ANIMAL_EFF -> patchAnimalEffect(cn, checkOnly);
            case ANGER_EFF -> patchAngerEffect(cn, checkOnly);
            case BE_ANIMAL_CONT -> patchAnimalContainer(cn, checkOnly);
            case BE_TIME -> patchTimeChanger(cn, checkOnly);
            case BE_SNOW -> patchSnowCreator(cn, checkOnly);
            case RENDER_LL -> patchRenderLowerLimiter(cn, checkOnly);
            case COMMON_EV -> patchCommonEvents(cn, checkOnly);
            case CLIENT_EV -> patchClientEvents(cn, checkOnly);
            case HELPER -> patchHelper(cn, checkOnly);
            case AURA_CHUNK -> patchAuraChunk(cn, checkOnly);
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        };
        if (rc == 1 && !checkOnly) out.put(entry, writeClass(cn));
        return rc;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int pending = 0, already = 0;
        Map<String, byte[]> out = new LinkedHashMap<>();
        for (Path p : Files.list(inDir).sorted().toList()) {
            if (!p.toString().endsWith(".class")) continue;
            byte[] data = Files.readAllBytes(p);
            String internal = new ClassReader(data).getClassName();
            int rc = patchEntry(internal + ".class", data, checkOnly, out);
            if (rc == 1) pending++;
            else if (rc == 0) already++;
            else require(false, "Unexpected rc=" + rc + " for " + internal);
        }
        if (!checkOnly) {
            Files.createDirectories(outDir);
            for (var e : out.entrySet()) {
                Files.write(outDir.resolve(e.getKey().replace('/', '_')), e.getValue());
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already + " written=" + out.size());
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    src = work / "PatchNaturesAuraPerf.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cls_dir = work / "helper_cls"
    cls_dir.mkdir(exist_ok=True)
    javac = find_java_tool("javac")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return cls_dir


def _run_helper(jar_path: Path, mode: str, work: Path) -> tuple[int, dict[str, bytes], str]:
    asm_jars = find_asm_paths()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    cls_dir = _compile_helper(work, asm_cp)
    in_dir = work / "in_cls"
    out_dir = work / "out_cls"
    in_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_CLASSES:
            if entry not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_FAIL: missing {entry} in {jar_path}")
            (in_dir / entry.replace("/", "_")).write_bytes(zf.read(entry))
    java = find_java_tool("java")
    res = subprocess.run(
        [java, "-cp", os.pathsep.join([str(cls_dir), asm_cp]), "PatchNaturesAuraPerf", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    out_map: dict[str, bytes] = {}
    if mode == "apply" and res.returncode == 0:
        for entry in TARGET_CLASSES:
            fp = out_dir / entry.replace("/", "_")
            if fp.exists():
                out_map[entry] = fp.read_bytes()
    return res.returncode, out_map, (res.stdout + res.stderr).strip()


def check_jar(jar_path: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="na_perf_chk_") as td:
        rc, _, msg = _run_helper(jar_path, "check", Path(td))
    return rc, msg


def apply_jar(jar_path: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="na_perf_app_") as td:
        rc, replacements, msg = _run_helper(jar_path, "apply", Path(td))
    if rc != 0:
        return rc, msg
    if not replacements:
        return 0, f"ALREADY_PATCHED ({msg})"
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    else:
                        zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return 0, f"PATCHED ({msg})"


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="na_perf_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        shutil.copy2(src_jar, t1)
        shutil.copy2(src_jar, t2)
        rc0, m0 = check_jar(t1)
        rc1, m1 = apply_jar(t1)
        sha1 = sha256_file(t1)
        rcc, mc = check_jar(t1)
        rc2, m2 = apply_jar(t1)
        sha2 = sha256_file(t1)
        rcb, mb = apply_jar(t2)
        shab = sha256_file(t2)
        verify_zip_integrity(t1)
        idem = sha1 == sha2
        det = sha1 == shab
        neg = rc0 == 1
        print(f"SELF_TEST r0=({rc0}) {m0}")
        print(f"SELF_TEST r1=({rc1}) {m1}")
        print(f"SELF_TEST chk=({rcc}) {mc}")
        print(f"SELF_TEST r2=({rc2}) {m2}")
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip=None SHA256={sha1}")
        if not (rc1 == 0 and rcc == 0 and rc2 == 0 and rcb == 0 and idem and det):
            return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", type=Path)
    g.add_argument("--apply", type=Path)
    g.add_argument("--self-test", nargs="?", const=DEFAULT_JAR, type=Path)
    args = ap.parse_args()
    if args.check is not None:
        rc, msg = check_jar(args.check)
        print(msg)
        return rc
    if args.apply is not None:
        rc, msg = apply_jar(args.apply)
        print(msg)
        return rc
    return self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
