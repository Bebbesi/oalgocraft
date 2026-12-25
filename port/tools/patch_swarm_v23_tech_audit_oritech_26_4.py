#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for oritech-2.0.0-exp18.jar (Slice 7).

Fixes real MC 26.4 SDL3 UI, railgun, thread-safety, pipe reflection, and tick/render hotspots:
1. P0 MC 26.4 SDL3 mouse buttons (`1=Left, 2=Middle, 3=Right` -> legacy GLFW `0/2/1`):
   - `rearth/oritech/client/ui/OritechWidgetScreen`: `mouseClicked`, `mouseDragged`, `mouseReleased`
     * Normalizes ONLY the `int button` passed to Oritech `UIComponent` handlers; passes the
       original `MouseButtonEvent` untouched to `super.*`. Fixes ButtonWidget, ToggleWidget,
       SliderWidget, ScrollWidget, BlockPreviewWidget, FluidDisplayWidget, AugmentNodeWidget.
   - `rearth/oritech/OritechClient`: `onMouseClicked(InputEvent$MouseButton$Pre)`
     * Changes Enderic Railgun left-click check `getButton() == 0` -> `getButton() == 1`.
2. P0 Off-thread world mutation / crash fix — `rearth/oritech/item/tools/WeedKiller`:
   - `useOn`: replaces unsynchronized `new Thread(() -> doWeedKilling(...)).start()` (unsafe
     off-thread `Level.setBlockAndUpdate` + `ParticleContent.WeedKiller`) with direct
     server-thread execution.
   - `doWeedKilling`: removes `Thread.sleep(50L)` so the server thread never stalls.
3. P0 Pipe reflection-in-loop fix — `rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$DelegatingFilterInventory`:
   - Caches `FTBFilterSystemAPI.api()`, `isFilterItem(ItemStack)`, and
     `doesFilterMatch(ItemStack, ItemStack, HolderLookup$Provider)` once in static fields
     instead of calling `ModList.get().isLoaded` + `Class.forName` + `getMethod` + `invoke`
     on every filter slot on every pipe insertion! Also guards `getLevel() == null` and adds
     an empty-filter fast-path before allocating `ItemResource.toStack(count)`.
4. `rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity` & `ItemPipeInterfaceEntity`:
   - Replaces per-tick `System.err.println` + `StringConcat` on missing network with a clean
     silent return (zero stdout/GC spam).
5. `rearth/oritech/block/entity/interaction/EnergyTransmissionPoleEntity$EnergyTransmissionPoleEnergyStorage`:
   - Replaces 2x `List.stream().mapToLong(Long::longValue).sum()` in `tick(long)` with zero-alloc `oalgo$sumLongs`.
6. `rearth/oritech/block/fluid/StrangeMatterFluidBlock`:
   - Replaces `BlockPos.betweenClosedStream(AABB).allMatch(isAir)` inside `teleportNearby` loop
     with zero-alloc `MutableBlockPos` check (`oalgo$allAir`).
7. `rearth/oritech/client/ui/EnergyHistoryWidget`:
   - Replaces per-frame `samples.stream().filter(s -> s.tick() > cutoff).toList()` in
     `renderContent` with zero-alloc loop `oalgo$filterSince`.
8. `rearth/oritech/client/ui/ReactorScreen`:
   - Replaces 3x `componentStats.values().stream()` calls in `containerTick()` with a single
     zero-alloc pass (`oalgo$computeStats`).
9. Caches `private static final Direction[] OALGO$DIRS = Direction.values();`:
   - `rearth/oritech/client/renderers/blocks/PortableTankRenderer`
   - `rearth/oritech/block/blocks/pipes/ExtractablePipeConnectionBlock`
   - `rearth/oritech/block/blocks/pipes/GenericPipeBlock`
   - `rearth/oritech/block/blocks/pipes/GenericPipeDuctBlock`

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on nested `.jar`s.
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

from jar_tools import find_asm_classpath, find_java_tools, is_signature_entry, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\oritech-2.0.0-exp18.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = [
    "rearth/oritech/client/ui/OritechWidgetScreen.class",
    "rearth/oritech/OritechClient.class",
    "rearth/oritech/item/tools/WeedKiller.class",
    "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$DelegatingFilterInventory.class",
    "rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity.class",
    "rearth/oritech/block/entity/pipes/ItemPipeInterfaceEntity.class",
    "rearth/oritech/block/entity/interaction/EnergyTransmissionPoleEntity$EnergyTransmissionPoleEnergyStorage.class",
    "rearth/oritech/block/fluid/StrangeMatterFluidBlock.class",
    "rearth/oritech/client/ui/EnergyHistoryWidget.class",
    "rearth/oritech/client/ui/ReactorScreen.class",
    "rearth/oritech/client/renderers/blocks/PortableTankRenderer.class",
    "rearth/oritech/block/blocks/pipes/ExtractablePipeConnectionBlock.class",
    "rearth/oritech/block/blocks/pipes/GenericPipeBlock.class",
    "rearth/oritech/block/blocks/pipes/GenericPipeDuctBlock.class",
]
NEG_CLASS = "rearth/oritech/Oritech.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTechAuditOritech {
    static final String WSCREEN = "rearth/oritech/client/ui/OritechWidgetScreen";
    static final String OCLIENT = "rearth/oritech/OritechClient";
    static final String WEED = "rearth/oritech/item/tools/WeedKiller";
    static final String FILTER = "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$DelegatingFilterInventory";
    static final String FILTER_BE = "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity";
    static final String FILTER_DATA = "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$FilterData";
    static final String FPIPE = "rearth/oritech/block/entity/pipes/FluidPipeInterfaceEntity";
    static final String IPIPE = "rearth/oritech/block/entity/pipes/ItemPipeInterfaceEntity";
    static final String EPOLE_ES = "rearth/oritech/block/entity/interaction/EnergyTransmissionPoleEntity$EnergyTransmissionPoleEnergyStorage";
    static final String STRANGE = "rearth/oritech/block/fluid/StrangeMatterFluidBlock";
    static final String EHIST = "rearth/oritech/client/ui/EnergyHistoryWidget";
    static final String EHIST_SAMPLE = "rearth/oritech/api/transfer/energy/EnergyHistory$Sample";
    static final String RSCR = "rearth/oritech/client/ui/ReactorScreen";
    static final String RSCR_H = "rearth/oritech/client/ui/ReactorScreenHandler";
    static final String RBE = "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity";
    static final String RSTAT = "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity$ComponentStatistics";

    static final String[] DIR_CLASSES = {
        "rearth/oritech/client/renderers/blocks/PortableTankRenderer",
        "rearth/oritech/block/blocks/pipes/ExtractablePipeConnectionBlock",
        "rearth/oritech/block/blocks/pipes/GenericPipeBlock",
        "rearth/oritech/block/blocks/pipes/GenericPipeDuctBlock"
    };

    static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    static final String MB_PRE = "net/neoforged/neoforge/client/event/InputEvent$MouseButton$Pre";
    static final String UOC = "net/minecraft/world/item/context/UseOnContext";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SLEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MBPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String ISTACK = "net/minecraft/world/item/ItemStack";
    static final String IRES = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String DIR = "net/minecraft/core/Direction";
    static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    static final String DIRS_FIELD = "OALGO$DIRS";
    static final String SDL_HELPER = "oalgo$sdlToGlfwButton";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String inDir = args[1];
        String outDir = args.length > 2 ? args[2] : inDir;
        if ("check".equals(mode)) {
            int patched = 0, total = 0;
            for (String rel : args[3].split(",")) {
                total++;
                ClassNode cn = readCn(Files.readAllBytes(Path.of(inDir, rel)));
                if (isAlreadyPatched(cn)) patched++;
            }
            if (patched == total) System.out.println("PATCHED");
            else if (patched == 0) System.out.println("UNPATCHED");
            else System.out.println("PARTIAL:" + patched + "/" + total);
            return;
        }
        if ("negcheck".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(inDir)));
            if (!patchOne(cn)) throw new IllegalStateException("NEG_PRECONDITION_FAIL");
            System.out.println("UNEXPECTED_MATCH");
            return;
        }
        int changed = 0;
        for (String rel : args[3].split(",")) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(inDir, rel)));
            if (isAlreadyPatched(cn)) continue;
            if (!patchOne(cn)) throw new IllegalStateException("PRECONDITION_FAIL: " + cn.name);
            byte[] out = writeAndVerify(cn);
            Path op = Path.of(outDir, rel);
            Files.createDirectories(op.getParent());
            Files.write(op, out);
            changed++;
        }
        System.out.println("CHANGED=" + changed);
    }

    static ClassNode readCn(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("VERIFY_FAIL " + chk.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        return null;
    }

    static boolean isAlreadyPatched(ClassNode cn) {
        return switch (cn.name) {
            case WSCREEN -> findMethod(cn, SDL_HELPER, "(I)I") != null;
            case OCLIENT -> {
                MethodNode m = findMethod(cn, "onMouseClicked", "(L" + MB_PRE + ";)V");
                if (m == null) yield false;
                for (AbstractInsnNode i = m.instructions.getFirst(); i != null; i = i.getNext()) {
                    if (i instanceof MethodInsnNode mi && mi.name.equals("getButton")) {
                        AbstractInsnNode n = nextReal(mi);
                        yield n != null && n.getOpcode() == Opcodes.ICONST_1;
                    }
                }
                yield false;
            }
            case WEED -> {
                MethodNode m = findMethod(cn, "useOn", "(L" + UOC + ";)Lnet/minecraft/world/InteractionResult;");
                if (m == null) yield false;
                for (AbstractInsnNode i = m.instructions.getFirst(); i != null; i = i.getNext()) {
                    if (i instanceof TypeInsnNode ti && ti.desc.equals("java/lang/Thread")) yield false;
                }
                yield true;
            }
            case FILTER -> hasField(cn, "oalgo$ftbState");
            case FPIPE, IPIPE -> {
                MethodNode m = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";Lrearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity;)V");
                if (m == null) yield false;
                for (AbstractInsnNode i = m.instructions.getFirst(); i != null; i = i.getNext()) {
                    if (i instanceof FieldInsnNode fi && fi.owner.equals("java/lang/System") && fi.name.equals("err")) yield false;
                }
                yield true;
            }
            case EPOLE_ES -> findMethod(cn, "oalgo$sumLongs", "(Ljava/util/List;)J") != null;
            case STRANGE -> findMethod(cn, "oalgo$allAir", "(L" + SLEVEL + ";L" + AABB + ";)Z") != null;
            case EHIST -> findMethod(cn, "oalgo$filterSince", "(Ljava/util/List;J)Ljava/util/List;") != null;
            case RSCR -> findMethod(cn, "oalgo$computeStats", "(Ljava/util/Collection;I[I)V") != null;
            default -> {
                for (String dc : DIR_CLASSES) if (dc.equals(cn.name)) yield hasField(cn, DIRS_FIELD);
                yield false;
            }
        };
    }

    static boolean patchOne(ClassNode cn) {
        return switch (cn.name) {
            case WSCREEN -> patchWidgetScreenSdl3(cn);
            case OCLIENT -> patchClientRailgunSdl3(cn);
            case WEED -> patchWeedKiller(cn);
            case FILTER -> patchItemFilter(cn);
            case FPIPE, IPIPE -> patchPipeSysErr(cn);
            case EPOLE_ES -> patchEnergyPoleSum(cn);
            case STRANGE -> patchStrangeMatter(cn);
            case EHIST -> patchEnergyHistory(cn);
            case RSCR -> patchReactorScreen(cn);
            default -> {
                for (String dc : DIR_CLASSES) if (dc.equals(cn.name)) yield patchDirCache(cn);
                yield false;
            }
        };
    }

    static boolean patchWidgetScreenSdl3(ClassNode cn) {
        int sites = 0;
        for (MethodNode mn : cn.methods) {
            if ((mn.name.equals("mouseClicked") && mn.desc.equals("(L" + MBE + ";Z)Z"))
                || (mn.name.equals("mouseDragged") && mn.desc.equals("(L" + MBE + ";DD)Z"))
                || (mn.name.equals("mouseReleased") && mn.desc.equals("(L" + MBE + ";)Z"))) {
                for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
                    if (ins instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(MBE) && mi.name.equals("button") && mi.desc.equals("()I")) {
                        mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, SDL_HELPER, "(I)I", false));
                        sites++;
                    }
                }
            }
        }
        if (sites != 3) throw new IllegalStateException("OritechWidgetScreen: expected 3 button sites, got " + sites);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, SDL_HELPER, "(I)I", null, null);
        InsnList il = h.instructions;
        LabelNode notLeft = new LabelNode(), notRight = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notLeft));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(notLeft);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notRight));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(notRight);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchClientRailgunSdl3(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onMouseClicked", "(L" + MB_PRE + ";)V");
        if (mn == null) return false;
        int fixed = 0;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals(MB_PRE) && mi.name.equals("getButton") && mi.desc.equals("()I")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insert(mi, new InsnNode(Opcodes.ICONST_1));
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                    fixed++;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("OritechClient.onMouseClicked: expected 1 IFNE fix, got " + fixed);
        return true;
    }

    static boolean patchWeedKiller(ClassNode cn) {
        MethodNode useOn = findMethod(cn, "useOn", "(L" + UOC + ";)Lnet/minecraft/world/InteractionResult;");
        MethodNode dwk = findMethod(cn, "doWeedKilling", "(L" + LEVEL + ";L" + BPOS + ";)V");
        if (useOn == null || dwk == null) return false;

        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = useOn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/lang/Thread")) {
                start = i;
            } else if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Thread") && mi.name.equals("start")) {
                end = i; break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("WeedKiller.useOn: Thread.start not found");
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UOC, "getLevel", "()L" + LEVEL + ";", false));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEED, "doWeedKilling", "(L" + LEVEL + ";L" + BPOS + ";)V", false));
        AbstractInsnNode cur = start;
        while (cur != end) { AbstractInsnNode nxt = cur.getNext(); useOn.instructions.remove(cur); cur = nxt; }
        useOn.instructions.insertBefore(end, repl);
        useOn.instructions.remove(end);

        // Replace Thread.sleep(50L) with POP2 so the server thread never sleeps!
        int sleeps = 0;
        for (AbstractInsnNode i = dwk.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Thread") && mi.name.equals("sleep") && mi.desc.equals("(J)V")) {
                dwk.instructions.set(mi, new InsnNode(Opcodes.POP2));
                sleeps++;
            }
        }
        if (sleeps != 1) throw new IllegalStateException("WeedKiller.doWeedKilling: expected 1 Thread.sleep, got " + sleeps);
        return true;
    }

    static boolean patchItemFilter(ClassNode cn) {
        MethodNode mn = findMethod(cn, "canInsert", "(L" + IRES + ";I)Z");
        if (mn == null) return false;
        // 1. Add static cache fields + oalgo$checkFtb(ItemStack filter, ItemStack candidate, ItemFilterBlockEntity be)I
        //    Returns: 1 = filter matched, 0 = FTB filter did not match (continue), -1 = not FTB filter (vanilla compare)
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "oalgo$ftbState", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$ftbApi", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$ftbIsFilter", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$ftbDoesMatch", "Ljava/lang/reflect/Method;", null, null));

        // 2. Empty-filter fast path at entry of canInsert (before toStack allocation!)
        InsnList fast = new InsnList();
        LabelNode notEmpty = new LabelNode();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER, "this$0", "L" + FILTER_BE + ";"));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_BE, "filterSettings", "L" + FILTER_DATA + ";"));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_DATA, "items", "Ljava/util/Map;"));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER, "this$0", "L" + FILTER_BE + ";"));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_BE, "filterSettings", "L" + FILTER_DATA + ";"));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER_DATA, "useWhitelist", "Z"));
        LabelNode retTrue = new LabelNode();
        fast.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        fast.add(new InsnNode(Opcodes.ICONST_0));
        fast.add(new InsnNode(Opcodes.IRETURN));
        fast.add(retTrue);
        fast.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FILTER, IRES, Opcodes.INTEGER}, 0, new Object[]{}));
        fast.add(new InsnNode(Opcodes.ICONST_1));
        fast.add(new InsnNode(Opcodes.IRETURN));
        fast.add(notEmpty);
        fast.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{FILTER, IRES, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.insert(fast);

        // 3. Replace the try { ModList...Class.forName...getMethod...invoke... } catch block inside loop
        //    with `int r = oalgo$checkFtb(filterStack[8], candidate[3], this.this$0); if (r == 1) { found=true; goto 397; } if (r == 0) goto 55;`
        // Find the `INVOKESTATIC ModList.get()` inside the loop and the `aload_3; invokevirtual ItemStack.getItem()` right after catch (offset 249).
        AbstractInsnNode modListCall = null, vanillaLabelInsn = null, loopHead = null, matchExit = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/fml/ModList") && mi.name.equals("get")) {
                modListCall = i;
            }
            if (modListCall != null && vanillaLabelInsn == null && i instanceof MethodInsnNode mi
                && mi.owner.equals(ISTACK) && mi.name.equals("getItem")) {
                // walk back to `ALOAD 3`
                AbstractInsnNode p = i.getPrevious();
                while (p != null && !(p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3)) p = p.getPrevious();
                vanillaLabelInsn = p;
                break;
            }
        }
        // Find loopHead (the label right before `aload 7; invokeinterface hasNext`) and matchExit (label before `aload 0; getfield this$0` after loop)
        LabelNode lblLoop = null, lblExit = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext")) {
                AbstractInsnNode p = i.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                lblLoop = (LabelNode) p;
                AbstractInsnNode n = nextReal(i);
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) lblExit = ji.label;
                break;
            }
        }
        if (modListCall == null || vanillaLabelInsn == null || lblLoop == null || lblExit == null) {
            throw new IllegalStateException("ItemFilterBlockEntity.canInsert: anchor missing");
        }
        // Remove try/catch entries whose start..end sit strictly inside [modListCall, vanillaLabelInsn)
        // Collect all nodes strictly between modListCall (inclusive) and vanillaLabelInsn (exclusive)
        Set<AbstractInsnNode> toRemove = new HashSet<>();
        AbstractInsnNode scan = modListCall;
        while (scan != null && scan != vanillaLabelInsn) {
            toRemove.add(scan);
            scan = scan.getNext();
        }
        mn.tryCatchBlocks.removeIf(tcb -> toRemove.contains(tcb.handler) || toRemove.contains(tcb.start));

        // Capture loop frame from original bytecode (locals: 0=FILTER, 1=IRES, 2=I, 3=ISTACK, 4=I, 5=I, 6=I, 7=Iterator, 8=ISTACK)
        Object[] loopLoc = {FILTER, IRES, Opcodes.INTEGER, ISTACK, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator", ISTACK};
        InsnList call = new InsnList();
        LabelNode notMatched = new LabelNode(), fallThrough = new LabelNode();
        call.add(new VarInsnNode(Opcodes.ALOAD, 8));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new FieldInsnNode(Opcodes.GETFIELD, FILTER, "this$0", "L" + FILTER_BE + ";"));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FILTER, "oalgo$checkFtb",
            "(L" + ISTACK + ";L" + ISTACK + ";L" + FILTER_BE + ";)I", false));
        call.add(new InsnNode(Opcodes.DUP));
        call.add(new InsnNode(Opcodes.ICONST_1));
        call.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notMatched));
        call.add(new InsnNode(Opcodes.POP));
        call.add(new InsnNode(Opcodes.ICONST_1));
        call.add(new VarInsnNode(Opcodes.ISTORE, 6));
        call.add(new JumpInsnNode(Opcodes.GOTO, lblExit));
        call.add(notMatched);
        call.add(new FrameNode(Opcodes.F_NEW, 9, loopLoc, 1, new Object[]{Opcodes.INTEGER}));
        call.add(new JumpInsnNode(Opcodes.IFNE, fallThrough));
        call.add(new JumpInsnNode(Opcodes.GOTO, lblLoop));
        call.add(fallThrough);
        call.add(new FrameNode(Opcodes.F_NEW, 9, loopLoc, 0, new Object[]{}));

        AbstractInsnNode insertPt = vanillaLabelInsn;
        mn.instructions.insertBefore(insertPt, call);
        for (AbstractInsnNode r : toRemove) {
            if (r instanceof LabelNode) continue; // keep labels so no dangling FrameNode/LocalVariableNode refs
            if (r instanceof FrameNode) { mn.instructions.remove(r); continue; }
            mn.instructions.remove(r);
        }

        // Remove stale LocalVariableNodes pointing at slots 9..12 inside removed region (simplest: clear optional LVT)
        mn.localVariables.clear();

        // Emit oalgo$checkFtb(ItemStack filter, ItemStack candidate, ItemFilterBlockEntity be)I
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$checkFtb",
            "(L" + ISTACK + ";L" + ISTACK + ";L" + FILTER_BE + ";)I", null, null);
        InsnList il = h.instructions;
        // locals: 0=filter, 1=candidate, 2=be, 3=state, 4=apiClass/level, 5=api, 6=res
        LabelNode tryStart = new LabelNode(), tryEnd = new LabelNode(), catchLbl = new LabelNode();
        LabelNode checkInit = new LabelNode(), initDone = new LabelNode(), retNeg = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FILTER, "oalgo$ftbState", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNE, checkInit));
        // Resolve once!
        il.add(tryStart);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        il.add(new LdcInsnNode("ftbfiltersystem"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "isLoaded", "(Ljava/lang/String;)Z", false));
        LabelNode notLoaded = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, notLoaded));
        il.add(new LdcInsnNode("dev.ftb.mods.ftbfiltersystem.api.FTBFilterSystemAPI"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("api"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FILTER, "oalgo$ftbApi", "Ljava/lang/Object;"));
        // api.getClass().getMethod("isFilterItem", ItemStack.class)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("isFilterItem"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType(ISTACK)));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FILTER, "oalgo$ftbIsFilter", "Ljava/lang/reflect/Method;"));
        // api.getClass().getMethod("doesFilterMatch", ItemStack.class, ItemStack.class, HolderLookup$Provider.class)
        il.add(new LdcInsnNode("doesFilterMatch"));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new LdcInsnNode(Type.getObjectType(ISTACK))); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new LdcInsnNode(Type.getObjectType(ISTACK))); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new LdcInsnNode(Type.getObjectType("net/minecraft/core/HolderLookup$Provider"))); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FILTER, "oalgo$ftbDoesMatch", "Ljava/lang/reflect/Method;"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FILTER, "oalgo$ftbState", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, initDone));
        il.add(notLoaded);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FILTER, "oalgo$ftbState", "I"));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(tryEnd);
        il.add(catchLbl);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, FILTER, "oalgo$ftbState", "I"));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(checkInit);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retNeg));

        il.add(initDone);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER}, 0, new Object[]{}));
        LabelNode runStart = new LabelNode(), runEnd = new LabelNode(), runCatch = new LabelNode();
        il.add(runStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_BE, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNeg));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FILTER, "oalgo$ftbApi", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FILTER, "oalgo$ftbIsFilter", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retNeg));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FILTER, "oalgo$ftbDoesMatch", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP)); il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        LabelNode retZero = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, retZero));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER, LEVEL, "java/lang/Object"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(runEnd);
        il.add(runCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(retNeg);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ISTACK, ISTACK, FILTER_BE, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));
        h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/Throwable"));
        h.tryCatchBlocks.add(new TryCatchBlockNode(runStart, runEnd, runCatch, "java/lang/Throwable"));
        cn.methods.add(h);
        return true;
    }

    static boolean patchPipeSysErr(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BPOS + ";L" + BSTATE + ";Lrearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity;)V");
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.equals("java/lang/System") && fi.name.equals("err")) {
                start = i;
            } else if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/io/PrintStream") && mi.name.equals("println")) {
                end = i; break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException(cn.name + ": System.err.println not found");
        AbstractInsnNode cur = start;
        while (cur != end) { AbstractInsnNode nxt = cur.getNext(); mn.instructions.remove(cur); cur = nxt; }
        mn.instructions.remove(end);
        return true;
    }

    static boolean patchEnergyPoleSum(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(J)V");
        if (mn == null) return false;
        int rep = 0;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; ) {
            AbstractInsnNode nxt = i.getNext();
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                AbstractInsnNode s1 = nextReal(mi);
                AbstractInsnNode s2 = s1 == null ? null : nextReal(s1);
                AbstractInsnNode s3 = s2 == null ? null : nextReal(s2);
                if (s1 instanceof InvokeDynamicInsnNode && s2 instanceof MethodInsnNode m2 && m2.name.equals("mapToLong")
                    && s3 instanceof MethodInsnNode m3 && m3.name.equals("sum")) {
                    mn.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, EPOLE_ES, "oalgo$sumLongs", "(Ljava/util/List;)J", false));
                    nxt = s3.getNext();
                    mn.instructions.remove(mi); mn.instructions.remove(s1); mn.instructions.remove(s2); mn.instructions.remove(s3);
                    rep++;
                }
            }
            i = nxt;
        }
        if (rep != 2) throw new IllegalStateException("EnergyTransmissionPoleEnergyStorage.tick: expected 2 sums, got " + rep);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sumLongs", "(Ljava/util/List;)J", null, null);
        InsnList il = h.instructions;
        LabelNode loop = new LabelNode(), skip = new LabelNode(), end = new LabelNode();
        il.add(new InsnNode(Opcodes.LCONST_0)); il.add(new VarInsnNode(Opcodes.LSTORE, 1));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, skip));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1)); il.add(new InsnNode(Opcodes.LADD)); il.add(new VarInsnNode(Opcodes.LSTORE, 1));
        LabelNode inc = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.GOTO, inc));
        il.add(skip);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 1, new Object[]{"java/lang/Long"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(inc);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(end);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1)); il.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchStrangeMatter(ClassNode cn) {
        MethodNode mn = findMethod(cn, "teleportNearby", "(L" + SLEVEL + ";Lnet/minecraft/server/level/ServerPlayer;)V");
        if (mn == null) return false;
        AbstractInsnNode bcs = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(BPOS) && mi.name.equals("betweenClosedStream")) bcs = i;
            if (bcs != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("allMatch")) { end = i; break; }
        }
        if (bcs == null || end == null) throw new IllegalStateException("StrangeMatterFluidBlock: betweenClosedStream not found");
        // Stack right before bcs has [AABB]; replace [bcs .. end] with ALOAD 0; SWAP; INVOKESTATIC oalgo$allAir(ServerLevel, AABB)Z!
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new InsnNode(Opcodes.SWAP));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STRANGE, "oalgo$allAir", "(L" + SLEVEL + ";L" + AABB + ";)Z", false));
        AbstractInsnNode cur = bcs;
        while (cur != end) { AbstractInsnNode nxt = cur.getNext(); mn.instructions.remove(cur); cur = nxt; }
        mn.instructions.insertBefore(end, repl);
        mn.instructions.remove(end);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$allAir", "(L" + SLEVEL + ";L" + AABB + ";)Z", null, null);
        InsnList il = h.instructions;
        // BlockPos.betweenClosedStream(AABB) uses Mth.floor(min) .. Mth.floor(max)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "minZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxX", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxY", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, "maxZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, MBPOS)); il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBPOS, "<init>", "()V", false)); il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        Object[] fl = {SLEVEL, AABB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        LabelNode xC = new LabelNode(), xE = new LabelNode(), yC = new LabelNode(), yE = new LabelNode(), zC = new LabelNode(), zE = new LabelNode();
        il.add(xC); il.add(new FrameNode(Opcodes.F_NEW, 10, Arrays.copyOf(fl, 10), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, xE));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(yC); il.add(new FrameNode(Opcodes.F_NEW, 11, Arrays.copyOf(fl, 11), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, yE));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(zC); il.add(new FrameNode(Opcodes.F_NEW, 12, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11)); il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, zE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 10)); il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "set", "(III)L" + MBPOS + ";", false)); il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "isAir", "()Z", false));
        LabelNode ok = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, ok));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new InsnNode(Opcodes.IRETURN));
        il.add(ok); il.add(new FrameNode(Opcodes.F_NEW, 12, fl, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, zC));
        il.add(zE); il.add(new FrameNode(Opcodes.F_NEW, 11, Arrays.copyOf(fl, 11), 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, yC));
        il.add(yE); il.add(new FrameNode(Opcodes.F_NEW, 10, Arrays.copyOf(fl, 10), 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, xC));
        il.add(xE); il.add(new FrameNode(Opcodes.F_NEW, 9, Arrays.copyOf(fl, 9), 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchEnergyHistory(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderContent", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V");
        if (mn == null) return false;
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) start = i;
            if (start != null && i instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("toList")) { end = i; break; }
        }
        if (start == null || end == null) throw new IllegalStateException("EnergyHistoryWidget: stream not found");
        // Stack before `start` has [samples(List)], local 8 has cutoff(J)!
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.LLOAD, 8));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EHIST, "oalgo$filterSince", "(Ljava/util/List;J)Ljava/util/List;", false));
        AbstractInsnNode cur = start;
        while (cur != end) { AbstractInsnNode nxt = cur.getNext(); mn.instructions.remove(cur); cur = nxt; }
        mn.instructions.insertBefore(end, repl);
        mn.instructions.remove(end);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$filterSince", "(Ljava/util/List;J)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList")); il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false)); il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        LabelNode loop = new LabelNode(), next = new LabelNode(), done = new LabelNode();
        Object[] fl = {"java/util/List", Opcodes.LONG, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loop); il.add(new FrameNode(Opcodes.F_NEW, 5, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, EHIST_SAMPLE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EHIST_SAMPLE, "tick", "()J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LCMP));
        LabelNode skipPop = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFLE, skipPop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new InsnNode(Opcodes.SWAP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false)); il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, next));
        il.add(skipPop); il.add(new FrameNode(Opcodes.F_NEW, 5, fl, 1, new Object[]{EHIST_SAMPLE}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(next); il.add(new FrameNode(Opcodes.F_NEW, 5, fl, 0, new Object[]{}));
        il.add(new IincInsnNode(4, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done); il.add(new FrameNode(Opcodes.F_NEW, 5, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchReactorScreen(ClassNode cn) {
        MethodNode mn = findMethod(cn, "containerTick", "()V");
        if (mn == null) return false;
        // Replace offset 60..185 (all 3 streams computing local 2=rf, 3=heatSum, 4=maxHeat) with single-pass oalgo$computeStats!
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 1) start = i.getNext();
            if (start != null && i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 4) { end = i; break; }
        }
        if (start == null || end == null) throw new IllegalStateException("ReactorScreen.containerTick: anchors missing");
        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.ICONST_3));
        repl.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        repl.add(new VarInsnNode(Opcodes.ASTORE, 2)); // wait: don't clobber local 2..4 prematurely; use new slot? Compute max local!
        int arrSlot = Math.max(mn.maxLocals, 10);
        repl.clear();
        repl.add(new InsnNode(Opcodes.ICONST_3));
        repl.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        repl.add(new VarInsnNode(Opcodes.ASTORE, arrSlot));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, RSCR, "menu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, RSCR_H));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, RSCR_H, "reactorEntity", "L" + RBE + ";"));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, RBE, "componentStats", "Ljava/util/HashMap;"));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "values", "()Ljava/util/Collection;", false));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RSCR, "oalgo$computeStats", "(Ljava/util/Collection;I[I)V", false));
        repl.add(new VarInsnNode(Opcodes.ALOAD, arrSlot)); repl.add(new InsnNode(Opcodes.ICONST_0)); repl.add(new InsnNode(Opcodes.IALOAD)); repl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        repl.add(new VarInsnNode(Opcodes.ALOAD, arrSlot)); repl.add(new InsnNode(Opcodes.ICONST_1)); repl.add(new InsnNode(Opcodes.IALOAD)); repl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        repl.add(new VarInsnNode(Opcodes.ALOAD, arrSlot)); repl.add(new InsnNode(Opcodes.ICONST_2)); repl.add(new InsnNode(Opcodes.IALOAD)); repl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        AbstractInsnNode cur = start;
        while (cur != end) { AbstractInsnNode nxt = cur.getNext(); mn.instructions.remove(cur); cur = nxt; }
        mn.instructions.insertBefore(end, repl);
        mn.instructions.remove(end);
        mn.localVariables.clear();

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$computeStats", "(Ljava/util/Collection;I[I)V", null, null);
        InsnList il = h.instructions;
        // params: 0=vals, 1=height, 2=out[3] -> out[0]=rfSum, out[1]=heatSum(if pulses>0), out[2]=maxStoredHeat
        // locals: 3=rfSum, 4=heatSum, 5=maxHeat, 6=it, 7=stat, 8=pulses, 9=sh
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true)); il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        LabelNode loop = new LabelNode(), endL = new LabelNode(), noHeat = new LabelNode(), notMax = new LabelNode();
        Object[] fl = {"java/util/Collection", Opcodes.INTEGER, "[I", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator", RSTAT, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loop); il.add(new FrameNode(Opcodes.F_NEW, 7, Arrays.copyOf(fl, 7), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true)); il.add(new JumpInsnNode(Opcodes.IFEQ, endL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6)); il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RSTAT)); il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSTAT, "receivedPulses", "()S", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RBE, "RF_PER_PULSE", "I")); il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1)); il.add(new InsnNode(Opcodes.IMUL)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new JumpInsnNode(Opcodes.IFLE, noHeat));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSTAT, "heatChanged", "()S", false)); il.add(new InsnNode(Opcodes.IADD)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(noHeat); il.add(new FrameNode(Opcodes.F_NEW, 9, Arrays.copyOf(fl, 9), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSTAT, "storedHeat", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, notMax));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(notMax); il.add(new FrameNode(Opcodes.F_NEW, 10, fl, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(endL); il.add(new FrameNode(Opcodes.F_NEW, 7, Arrays.copyOf(fl, 7), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); il.add(new InsnNode(Opcodes.ICONST_2)); il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchDirCache(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ) {
                AbstractInsnNode nxt = ins.getNext();
                if (ins instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(DIR) && mi.name.equals("values") && mi.desc.equals("()" + DIR_ARR)) {
                    mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, DIRS_FIELD, DIR_ARR));
                    replaced++;
                }
                ins = nxt;
            }
        }
        if (replaced == 0) throw new IllegalStateException(cn.name + ": no Direction.values() found");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, DIRS_FIELD, DIR_ARR, null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, DIRS_FIELD, DIR_ARR));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, DIRS_FIELD, DIR_ARR));
            clinit.instructions.insert(pre);
        }
        return true;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode ins) {
        AbstractInsnNode n = ins.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }
}
"""


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac, _ = find_java_tools()
    src = wd / "PatchTechAuditOritech.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    _, java = find_java_tools()
    r = subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{wd}", "PatchTechAuditOritech", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"helper failed ({args[0]}):\n{r.stderr}\n{r.stdout}")
    return r.stdout.strip()


def extract_targets(jar_path: Path, dst: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(rel))


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.filename in seen or is_signature_entry(info.filename):
                continue
            seen.add(info.filename)
            data = replacements.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            zi.external_attr = info.external_attr
            zi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
    os.replace(tmp, jar_path)


def verify_jar(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for n in zf.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
    return bad, bad_jij


def run_javap(jar_path: Path) -> None:
    _, java = find_java_tools()
    javap = str(Path(java).with_name("javap.exe" if os.name == "nt" else "javap"))
    names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    r = subprocess.run([javap, "-cp", str(jar_path), "-p", "-c", "-v", *names], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or "Error:" in r.stderr:
        raise RuntimeError(f"javap failed rc={r.returncode}:\n{r.stderr[:2000]}")


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    in_dir = wd / "chk_in"
    shutil.rmtree(in_dir, ignore_errors=True)
    extract_targets(jar_path, in_dir)
    return run_helper(wd, asm_cp, "check", str(in_dir), str(in_dir), ",".join(TARGET_CLASSES))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    in_dir, out_dir = wd / "in", wd / "out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    extract_targets(jar_path, in_dir)
    res = run_helper(wd, asm_cp, "apply", str(in_dir), str(out_dir), ",".join(TARGET_CLASSES))
    repl = {rel: (out_dir / rel).read_bytes() for rel in TARGET_CLASSES if (out_dir / rel).exists()}
    if not repl:
        return "ALREADY_PATCHED"
    rewrite_jar(jar_path, repl)
    return f"PATCHED({len(repl)}) {res}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="ta7_ori_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "s1.jar", wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        chk = check_jar(s1, wd, asm_cp)
        bad, bad_jij = verify_jar(s1)
        run_javap(s1)
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        try:
            run_helper(wd, asm_cp, "negcheck", str(neg_cls))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} check={chk} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 sha256={h1[:12]}")
        if not (chk == "PATCHED" and idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="ta7_ori_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
