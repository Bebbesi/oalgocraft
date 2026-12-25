#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ExtremeReactors-Suite-26.4.jar.

Wave 3 Slice 04 deep line-by-line audit fixes (zerocore + bigreactors):
  A. SDL3 mouse button fixes (MC 26.4 SDL3: 1=Left, 2=Middle, 3=Right; NOT 0/1/2):
     1. AbstractWindowsManager.onGuiContainerMouseClicked (1->3 cancel drag)
     2. AbstractWindowsManager.onGuiContainerMouseReleased (1->3 debug frame)
     3. DragSource.onMouseClicked (0->1 start drag)
     4. DropTarget.onMouseClicked (case 0->1 start drag, case 1->3 clear draggable)

  B. GUI / layout / rendering / text bugs:
     5. PanelGroup.onMouseReleased (calls p.onMouseReleased instead of p.onMouseClicked)
     6. TabularLayoutEngine$CellLayout.placeControl (Math.min(0, ...) -> Math.max(1, ...) x2; avoids infinite loop)
     7. UpDown.onMouseClicked (captureMouse only when _pressed != null; prevents GUI mouse deadlock)
     8. WindowsManagerMultiWindow.resetState (clears _interactiveModalWindow = null)
     9. RichText$Builder.splitFormattedText (guards trailing '@' SIOOBE + clears sb after trailing chunk)
    10. ModRenderHelper.{paintLeftToRightTiledSprite,paintRightToLeftTiledSprite} (tileY1=baseY, tileY2=baseY+height)
    11. TurbineModelBuilder$Reinforced.build (active fluidport uses fluidport_forge_active_* models)
    12. ReactorSolidAccessPortEntity & ReactorFluidAccessPortEntity (swap inverted IN/OUT model variant indices)
    13. ReactorFuelRodModel.buildQuads (horizontal UV 2+level -> 3+level)

  C. Networking / security / multiblock logic / fluid / crash / hang fixes:
    14. PayloadSplitter$AbstractSplitter.encodeToArray (readable bytes instead of full backing array)
        + split (flush final non-empty batch; restores client Fluidizer/Reprocessor recipe sync)
    15. AbstractMultiblockController.forBoundingBoxCoordinates (use maxRemapper for max coord)
    16. TileCommandMessage.handlePacket (SERVERBOUND validation: player has open ModTileContainer for target pos)
    17. MultiblockReactor.getControlRodByIndex (index < count instead of <=)
        + ejectWaste(boolean, BlockPos) (output ports instead of input ports)
    18. MultiblockTurbine.onAssimilate (merge _fluidContainer and getEnergyBuffer())
    19. FluidContainer.resetCoolantCache (clear _cachedVaporization instead of _cachedCondensation)
        + vaporize (use vaporization.getSourceAmount x2; reset _liquidVaporizedLastTick = 0 when < 1)
        + lambda$getTransitionResult$0 (guard empty list -> null)
    20. TurbineLogic.update (reset fluidConsumed/energyGenerated/rotorEfficiency each tick + guard div-by-zero)
    21. AbstractModBlockEntity.requestClientRenderUpdate (client -> markForRenderUpdate; server -> blockEvent)
    22. CodeHelper.formatAsHumanReadableNumber (double & long: guard non-finite, negative, Long.MIN_VALUE)

  D. Thread-safety / lock leak / TOCTOU fixes:
    23. ChunkCache (remove premature LevelChunk cast before instanceof + synchronized Reference2ObjectOpenHashMap)
    24. MultiblockRegistry (_registries -> synchronized Reference2ObjectOpenHashMap)
    25. ClientProxy (_apiTooltipCache volatile + local snapshot in getApiTooltipCache + keep HashMap)
    26. GuiErrorData.apply (re-read _errorMessages on write-lock fallback + try/finally unlock)
    27. ComputerPeripheral.s_methods (ConcurrentHashMap)

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES),
CheckClassAdapter, BasicVerifier, and deterministic ZIP rewriting.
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

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path("C:/oalgocraft/_build/merged-suites-v2/ExtremeReactors-Suite-26.4.jar")

TARGET_CLASSES = [
    "it/zerono/mods/zerocore/lib/client/gui/AbstractWindowsManager.class",
    "it/zerono/mods/zerocore/lib/client/gui/control/DragSource.class",
    "it/zerono/mods/zerocore/lib/client/gui/control/DropTarget.class",
    "it/zerono/mods/zerocore/lib/client/gui/control/PanelGroup.class",
    "it/zerono/mods/zerocore/lib/client/gui/layout/TabularLayoutEngine$CellLayout.class",
    "it/zerono/mods/zerocore/lib/client/gui/control/UpDown.class",
    "it/zerono/mods/zerocore/lib/client/gui/WindowsManagerMultiWindow.class",
    "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder.class",
    "it/zerono/mods/zerocore/lib/client/render/ModRenderHelper.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/client/model/TurbineModelBuilder$Reinforced.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorSolidAccessPortEntity.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorFluidAccessPortEntity.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/client/model/ReactorFuelRodModel.class",
    "it/zerono/mods/zerocore/lib/network/payload/splitter/PayloadSplitter$AbstractSplitter.class",
    "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController.class",
    "it/zerono/mods/zerocore/internal/network/TileCommandMessage.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/MultiblockReactor.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/MultiblockTurbine.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer.class",
    "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineLogic.class",
    "it/zerono/mods/zerocore/lib/block/AbstractModBlockEntity.class",
    "it/zerono/mods/zerocore/lib/CodeHelper.class",
    "it/zerono/mods/zerocore/lib/world/ChunkCache.class",
    "it/zerono/mods/zerocore/lib/multiblock/registry/MultiblockRegistry.class",
    "it/zerono/mods/extremereactors/proxy/ClientProxy.class",
    "it/zerono/mods/zerocore/internal/proxy/GuiErrorData.class",
    "it/zerono/mods/zerocore/lib/compat/computer/ComputerPeripheral.class",
]

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchS04ER implements Opcodes {
    static final String MARKER = "oalgo$s04_patched";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchS04ER <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int total = 0;
        int already = 0;
        int modified = 0;
        List<String> unpatched = new ArrayList<>();

        try (var stream = Files.walk(inDir)) {
            List<Path> files = stream.filter(p -> p.toString().endsWith(".class")).sorted().toList();
            for (Path f : files) {
                total++;
                String rel = inDir.relativize(f).toString().replace('\\', '/');
                byte[] raw = Files.readAllBytes(f);
                ClassNode cn = new ClassNode();
                new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

                boolean isPatched = isClassPatched(cn);
                if ("check".equals(mode)) {
                    if (isPatched) {
                        already++;
                    } else {
                        unpatched.add(rel);
                    }
                    continue;
                }

                byte[] outBytes;
                if (isPatched) {
                    already++;
                    outBytes = raw;
                } else {
                    boolean changed = patchClass(cn);
                    if (!changed) {
                        throw new IllegalStateException("No transform applied to " + cn.name);
                    }
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    outBytes = cw.toByteArray();
                    try {
                        verifyClass(outBytes, cn.name);
                    } catch (Throwable t) {
                        throw new IllegalStateException("verifyClass failed on " + cn.name + ": " + t, t);
                    }
                    modified++;
                }

                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, outBytes);
            }
        }

        if ("check".equals(mode)) {
            System.out.printf("CHECK total=%d patched=%d unpatched=%d%n", total, already, unpatched.size());
            if (!unpatched.isEmpty()) {
                for (String u : unpatched) System.out.println("  UNPATCHED: " + u);
                System.exit(1);
            }
            System.exit(0);
        }
        System.out.printf("APPLY total=%d already=%d modified=%d%n", total, already, modified);
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name)) return true;
        }
        return false;
    }

    static boolean hasMethodExact(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static boolean isIntConst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        int op = n.getOpcode();
        if (val == 0) return op == ICONST_0;
        if (val == 1) return op == ICONST_1;
        if (val == 2) return op == ICONST_2;
        if (val == 3) return op == ICONST_3;
        if (n instanceof IntInsnNode ii) return ii.operand == val;
        return false;
    }

    static boolean isClassPatched(ClassNode cn) {
        return switch (cn.name) {
            case "it/zerono/mods/zerocore/lib/client/gui/AbstractWindowsManager" -> {
                MethodNode mc = findMethod(cn, "onGuiContainerMouseClicked", "(DDI)Z");
                MethodNode mr = findMethod(cn, "onGuiContainerMouseReleased", "(DDI)Z");
                yield hasBtnCheck(mc, 3, "cancelDragging") && hasBtnCheck(mr, 3, "s_debugFrame");
            }
            case "it/zerono/mods/zerocore/lib/client/gui/control/DragSource" -> {
                MethodNode m = findMethod(cn, "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
                yield hasDragSourceBtn(m, 1);
            }
            case "it/zerono/mods/zerocore/lib/client/gui/control/DropTarget" -> {
                MethodNode m = findMethod(cn, "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
                yield hasDropTargetSwitch(m, 1, 3);
            }
            case "it/zerono/mods/zerocore/lib/client/gui/control/PanelGroup" -> {
                MethodNode m = findMethod(cn, "lambda$onMouseReleased$6", null);
                // Check any lambda or method invoking onMouseReleased inside onMouseReleased target
                yield panelGroupPatched(cn);
            }
            case "it/zerono/mods/zerocore/lib/client/gui/layout/TabularLayoutEngine$CellLayout" -> {
                MethodNode m = findMethod(cn, "placeControl", "(Lit/zerono/mods/zerocore/lib/client/gui/IControl;)Z");
                yield countMathMinZero(m) == 0 && countMathMaxOne(m) >= 2;
            }
            case "it/zerono/mods/zerocore/lib/client/gui/control/UpDown" -> {
                MethodNode m = findMethod(cn, "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
                yield hasCall(m, cn.name, "oalgo$captureIfPressed", null);
            }
            case "it/zerono/mods/zerocore/lib/client/gui/WindowsManagerMultiWindow" -> {
                MethodNode m = findMethod(cn, "resetState", "()V");
                yield hasFieldPut(m, cn.name, "_interactiveModalWindow");
            }
            case "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder" -> {
                yield hasMethod(cn, "oalgo$safeCharAt") && hasCall(findMethod(cn, "splitFormattedText", null), cn.name, "oalgo$clearSb", null);
            }
            case "it/zerono/mods/zerocore/lib/client/render/ModRenderHelper" -> {
                yield isTiledSpritePatched(findMethod(cn, "paintLeftToRightTiledSprite", "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lit/zerono/mods/zerocore/lib/client/gui/sprite/ISprite;Lit/zerono/mods/zerocore/lib/data/gfx/Colour;IIIII)V"))
                    && isTiledSpritePatched(findMethod(cn, "paintRightToLeftTiledSprite", "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lit/zerono/mods/zerocore/lib/client/gui/sprite/ISprite;Lit/zerono/mods/zerocore/lib/data/gfx/Colour;IIIII)V"));
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/client/model/TurbineModelBuilder$Reinforced" -> {
                MethodNode m = findMethod(cn, "build", "()V");
                yield hasLdc(m, "fluidport_forge_active_cold_connected");
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorSolidAccessPortEntity",
                 "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorFluidAccessPortEntity" -> {
                MethodNode m = findMethod(cn, "getUpdatedModelVariantIndex", "()I");
                yield isAccessPortVariantSwapped(m);
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/client/model/ReactorFuelRodModel" -> {
                MethodNode m = findMethod(cn, "buildQuads", "(BBLnet/minecraft/core/Direction$Axis;)Ljava/util/List;");
                yield isFuelRodHorizontalUvPatched(m);
            }
            case "it/zerono/mods/zerocore/lib/network/payload/splitter/PayloadSplitter$AbstractSplitter" -> {
                yield hasMethod(cn, "oalgo$getReadableBytes") && hasMethod(cn, "oalgo$flushFinal");
            }
            case "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController" -> {
                MethodNode m = findMethod(cn, "forBoundingBoxCoordinates", "(Ljava/util/function/BiConsumer;Ljava/util/function/Function;Ljava/util/function/Function;)V");
                yield isForBoundingBoxPatched(m);
            }
            case "it/zerono/mods/zerocore/internal/network/TileCommandMessage" -> {
                yield hasMethodExact(cn, "handlePacket", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/MultiblockReactor" -> {
                yield isGetControlRodPatched(findMethod(cn, "getControlRodByIndex", "(I)Ljava/util/Optional;"))
                    && isEjectWastePatched(findMethod(cn, "ejectWaste", "(ZLnet/minecraft/core/BlockPos;)V"));
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/MultiblockTurbine" -> {
                yield hasCall(findMethod(cn, "onAssimilate", "(Lit/zerono/mods/zerocore/lib/multiblock/IMultiblockController;)V"), cn.name, "oalgo$assimilateResources", null)
                    && hasCall(findMethod(cn, "oalgo$assimilateResources", null),
                        "it/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer",
                        "syncDataFrom", "(Lit/zerono/mods/zerocore/lib/data/nbt/IMergeableEntity;)V");
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer" -> {
                yield hasFieldPut(findMethod(cn, "resetCoolantCache", "()V"), cn.name, "_cachedVaporization")
                    && isVaporizePatched(findMethod(cn, "vaporize", null))
                    && hasMethod(cn, "oalgo$firstOrNull");
            }
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineLogic" -> {
                yield hasCall(findMethod(cn, "update", "()V"), cn.name, "oalgo$resetTickStats", null);
            }
            case "it/zerono/mods/zerocore/lib/block/AbstractModBlockEntity" -> {
                yield hasCall(findMethod(cn, "requestClientRenderUpdate", "()V"), cn.name, "oalgo$requestClientRenderUpdate", null);
            }
            case "it/zerono/mods/zerocore/lib/CodeHelper" -> {
                yield hasMethod(cn, "oalgo$formatHumanDouble") && hasMethod(cn, "oalgo$formatHumanLong");
            }
            case "it/zerono/mods/zerocore/lib/world/ChunkCache" -> {
                yield isChunkCachePatched(cn);
            }
            case "it/zerono/mods/zerocore/lib/multiblock/registry/MultiblockRegistry" -> {
                yield hasCall(findMethod(cn, "<init>", "()V"), "java/util/Collections", "synchronizedMap", null);
            }
            case "it/zerono/mods/extremereactors/proxy/ClientProxy" -> {
                FieldNode f = findField(cn, "_apiTooltipCache");
                yield f != null && (f.access & ACC_VOLATILE) != 0 && hasCall(findMethod(cn, "getApiTooltipCache", null), cn.name, "oalgo$getApiTooltipCache", null);
            }
            case "it/zerono/mods/zerocore/internal/proxy/GuiErrorData" -> {
                MethodNode ap = findMethod(cn, "oalgo$applySafe", null);
                yield hasCall(findMethod(cn, "apply", "(I)Lit/zerono/mods/zerocore/lib/client/gui/IRichText;"), cn.name, "oalgo$applySafe", null)
                    && ap != null
                    && !hasCall(ap, "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder", "build", "()Lit/zerono/mods/zerocore/lib/client/gui/IRichText;")
                    && !hasCall(ap, "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder", "build", "()Lit/zerono/mods/zerocore/lib/client/gui/IRichText;")
                    && !hasFieldGet(ap, "it/zerono/mods/zerocore/lib/client/gui/RichText", "EMPTY", "Lit/zerono/mods/zerocore/lib/client/gui/IRichText;");
            }
            case "it/zerono/mods/zerocore/lib/compat/computer/ComputerPeripheral" -> {
                yield hasTypeNew(findMethod(cn, "<clinit>", "()V"), "java/util/concurrent/ConcurrentHashMap");
            }
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        };
    }

    static boolean patchClass(ClassNode cn) {
        return switch (cn.name) {
            case "it/zerono/mods/zerocore/lib/client/gui/AbstractWindowsManager" -> patchAbstractWindowsManager(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/control/DragSource" -> patchDragSource(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/control/DropTarget" -> patchDropTarget(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/control/PanelGroup" -> patchPanelGroup(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/layout/TabularLayoutEngine$CellLayout" -> patchTabularLayout(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/control/UpDown" -> patchUpDown(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/WindowsManagerMultiWindow" -> patchWindowsManagerMultiWindow(cn);
            case "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder" -> patchRichTextBuilder(cn);
            case "it/zerono/mods/zerocore/lib/client/render/ModRenderHelper" -> patchModRenderHelper(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/client/model/TurbineModelBuilder$Reinforced" -> patchTurbineModelBuilder(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorSolidAccessPortEntity",
                 "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/part/ReactorFluidAccessPortEntity" -> patchAccessPortVariant(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/client/model/ReactorFuelRodModel" -> patchReactorFuelRodModel(cn);
            case "it/zerono/mods/zerocore/lib/network/payload/splitter/PayloadSplitter$AbstractSplitter" -> patchPayloadSplitter(cn);
            case "it/zerono/mods/zerocore/lib/multiblock/AbstractMultiblockController" -> patchAbstractMultiblockController(cn);
            case "it/zerono/mods/zerocore/internal/network/TileCommandMessage" -> patchTileCommandMessage(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/MultiblockReactor" -> patchMultiblockReactor(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/MultiblockTurbine" -> patchMultiblockTurbine(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer" -> patchFluidContainer(cn);
            case "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineLogic" -> patchTurbineLogic(cn);
            case "it/zerono/mods/zerocore/lib/block/AbstractModBlockEntity" -> patchAbstractModBlockEntity(cn);
            case "it/zerono/mods/zerocore/lib/CodeHelper" -> patchCodeHelper(cn);
            case "it/zerono/mods/zerocore/lib/world/ChunkCache" -> patchChunkCache(cn);
            case "it/zerono/mods/zerocore/lib/multiblock/registry/MultiblockRegistry" -> patchMultiblockRegistry(cn);
            case "it/zerono/mods/extremereactors/proxy/ClientProxy" -> patchClientProxy(cn);
            case "it/zerono/mods/zerocore/internal/proxy/GuiErrorData" -> patchGuiErrorData(cn);
            case "it/zerono/mods/zerocore/lib/compat/computer/ComputerPeripheral" -> patchComputerPeripheral(cn);
            default -> false;
        };
    }

    static MethodNode findMethod(ClassNode cn, String name, String descOrNull) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (descOrNull == null || descOrNull.equals(m.desc))) return m;
        }
        return null;
    }

    static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name) && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldPut(MethodNode m, String owner, String name) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && (fi.getOpcode() == PUTFIELD || fi.getOpcode() == PUTSTATIC) && owner.equals(fi.owner) && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldGet(MethodNode m, String owner, String name, String desc) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && (fi.getOpcode() == GETFIELD || fi.getOpcode() == GETSTATIC)
                && owner.equals(fi.owner) && name.equals(fi.name) && (desc == null || desc.equals(fi.desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean hasLdc(MethodNode m, Object val) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Objects.equals(li.cst, val)) return true;
        }
        return false;
    }

    static boolean hasTypeNew(MethodNode m, String internalName) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && internalName.equals(ti.desc)) return true;
        }
        return false;
    }

    // 1 & 2. AbstractWindowsManager
    static boolean hasBtnCheck(MethodNode m, int btnVal, String anchor) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIntConst(n, btnVal)) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 5 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchAbstractWindowsManager(ClassNode cn) {
        boolean changed = false;
        for (String name : new String[]{"onGuiContainerMouseClicked", "onGuiContainerMouseReleased"}) {
            MethodNode m = findMethod(cn, name, "(DDI)Z");
            if (m == null) throw new IllegalStateException("Missing " + name);
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == ICONST_1) {
                    AbstractInsnNode n1 = nextReal(n);
                    AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                    if (n1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 5 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE) {
                        m.instructions.set(n, new InsnNode(ICONST_3));
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 3. DragSource
    static boolean hasDragSourceBtn(MethodNode m, int btnVal) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIntConst(n, btnVal)) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 4 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchDragSource(ClassNode cn) {
        MethodNode m = findMethod(cn, "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ICONST_0) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 4 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE) {
                    m.instructions.set(n, new InsnNode(ICONST_1));
                    return true;
                }
            }
        }
        return false;
    }

    // 4. DropTarget
    static boolean hasDropTargetSwitch(MethodNode m, int left, int right) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LookupSwitchInsnNode ls) {
                return ls.keys.size() == 2 && ls.keys.get(0) == left && ls.keys.get(1) == right;
            }
            if (n instanceof TableSwitchInsnNode ts) {
                return ts.min == left && ts.max == right;
            }
        }
        return false;
    }

    static boolean patchDropTarget(ClassNode cn) {
        MethodNode m = findMethod(cn, "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TableSwitchInsnNode ts && ts.min == 0 && ts.max == 1 && ts.labels.size() == 2) {
                LookupSwitchInsnNode ls = new LookupSwitchInsnNode(
                    ts.dflt,
                    new int[]{1, 3},
                    new LabelNode[]{ts.labels.get(0), ts.labels.get(1)}
                );
                m.instructions.set(n, ls);
                return true;
            }
            if (n instanceof LookupSwitchInsnNode ls && ls.keys.size() == 2 && ls.keys.get(0) == 0 && ls.keys.get(1) == 1) {
                ls.keys.set(0, 1);
                ls.keys.set(1, 3);
                return true;
            }
        }
        return false;
    }

    // 5. PanelGroup
    static MethodNode findPanelGroupReleasedLambda(ClassNode cn) {
        MethodNode rel = findMethod(cn, "onMouseReleased", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
        if (rel == null) return null;
        for (AbstractInsnNode n = rel.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode id && id.bsmArgs.length >= 2 && id.bsmArgs[1] instanceof Handle h) {
                return findMethod(cn, h.getName(), h.getDesc());
            }
        }
        return null;
    }

    static boolean panelGroupPatched(ClassNode cn) {
        MethodNode lam = findPanelGroupReleasedLambda(cn);
        return hasCall(lam, "it/zerono/mods/zerocore/lib/client/gui/control/Panel", "onMouseReleased", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z")
            && !hasCall(lam, "it/zerono/mods/zerocore/lib/client/gui/control/Panel", "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
    }

    static boolean patchPanelGroup(ClassNode cn) {
        MethodNode lam = findPanelGroupReleasedLambda(cn);
        if (lam == null) return false;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "onMouseClicked".equals(mi.name)
                && "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z".equals(mi.desc)) {
                mi.name = "onMouseReleased";
                return true;
            }
        }
        return false;
    }

    // 6. TabularLayoutEngine$CellLayout
    static AbstractInsnNode findMinMaxZeroOne(MethodNode m, MethodInsnNode mi, int targetConst) {
        AbstractInsnNode p = prevReal(mi); // ISUB
        if (p == null || p.getOpcode() != ISUB) return null;
        for (int i = 0; i < 6 && p != null; i++) {
            p = prevReal(p);
            if (p != null && isIntConst(p, targetConst)) return p;
        }
        return null;
    }

    static int countMathMinZero(MethodNode m) {
        if (m == null) return 0;
        int c = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "min".equals(mi.name) && "(II)I".equals(mi.desc)) {
                if (findMinMaxZeroOne(m, mi, 0) != null) c++;
            }
        }
        return c;
    }

    static int countMathMaxOne(MethodNode m) {
        if (m == null) return 0;
        int c = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "max".equals(mi.name) && "(II)I".equals(mi.desc)) {
                if (findMinMaxZeroOne(m, mi, 1) != null) c++;
            }
        }
        return c;
    }

    static boolean patchTabularLayout(ClassNode cn) {
        MethodNode m = findMethod(cn, "placeControl", "(Lit/zerono/mods/zerocore/lib/client/gui/IControl;)Z");
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "min".equals(mi.name) && "(II)I".equals(mi.desc)) {
                AbstractInsnNode cNode = findMinMaxZeroOne(m, mi, 0);
                if (cNode != null) {
                    m.instructions.set(cNode, new InsnNode(ICONST_1));
                    mi.name = "max";
                    count++;
                }
            }
        }
        return count == 2;
    }

    // 7. UpDown
    static boolean patchUpDown(ClassNode cn) {
        MethodNode m = findMethod(cn, "onMouseClicked", "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;III)Z");
        boolean replaced = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/zerono/mods/zerocore/lib/client/gui/IWindow".equals(mi.owner)
                && "captureMouse".equals(mi.name) && "(Lit/zerono/mods/zerocore/lib/client/gui/IControl;)V".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$captureIfPressed";
                mi.desc = "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;Lit/zerono/mods/zerocore/lib/client/gui/control/UpDown;)V";
                mi.itf = false;
                replaced = true;
                break;
            }
        }
        if (!replaced) return false;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$captureIfPressed",
            "(Lit/zerono/mods/zerocore/lib/client/gui/IWindow;Lit/zerono/mods/zerocore/lib/client/gui/control/UpDown;)V", null, null);
        LabelNode end = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_pressed", "Lnet/minecraft/core/Direction$AxisDirection;"));
        h.instructions.add(new JumpInsnNode(IFNULL, end));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "it/zerono/mods/zerocore/lib/client/gui/IWindow", "captureMouse",
            "(Lit/zerono/mods/zerocore/lib/client/gui/IControl;)V", true));
        h.instructions.add(end);
        h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{
            "it/zerono/mods/zerocore/lib/client/gui/IWindow", cn.name
        }, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    // 8. WindowsManagerMultiWindow
    static boolean patchWindowsManagerMultiWindow(ClassNode cn) {
        MethodNode m = findMethod(cn, "resetState", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new InsnNode(ACONST_NULL));
                ins.add(new FieldInsnNode(PUTFIELD, cn.name, "_interactiveModalWindow", "Lit/zerono/mods/zerocore/lib/client/gui/Window;"));
                m.instructions.insertBefore(n, ins);
                return true;
            }
        }
        return false;
    }

    // 9. RichText$Builder
    static boolean patchRichTextBuilder(ClassNode cn) {
        MethodNode m = findMethod(cn, "splitFormattedText", "(Lnet/minecraft/network/chat/Component;)Ljava/util/List;");
        boolean replacedCharAt = false;
        boolean replacedTrail = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!replacedCharAt && n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                && "charAt".equals(mi.name) && "(I)C".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safeCharAt";
                mi.desc = "(Ljava/lang/String;I)C";
                mi.itf = false;
                replacedCharAt = true;
            }
            if (!replacedTrail && n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)
                && "chunk".equals(mi.name) && "(Ljava/lang/StringBuilder;Lnet/minecraft/network/chat/Style;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$ITextChunk;".equals(mi.desc)) {
                // Only replace the trailing call (NOT the one inside the loop where sb is immediately replaced with new StringBuilder())
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n2 != null && n2.getOpcode() != NEW) {
                    // Verify next after n1 (List.add) + POP is NOT NEW StringBuilder
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                    if (n3 == null || n3.getOpcode() != NEW) {
                        mi.setOpcode(INVOKESTATIC);
                        mi.name = "oalgo$clearSb";
                        mi.desc = "(Lit/zerono/mods/zerocore/lib/client/gui/RichText$Builder;Ljava/lang/StringBuilder;Lnet/minecraft/network/chat/Style;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$ITextChunk;";
                        replacedTrail = true;
                    }
                }
            }
        }
        if (!replacedCharAt || !replacedTrail) {
            throw new IllegalStateException("RichText$Builder anchor mismatch: charAt=" + replacedCharAt + " trail=" + replacedTrail);
        }
        // oalgo$safeCharAt: return idx < s.length() ? s.charAt(idx) : '@' (16 + '0' == '@', so appends literal '@')
        MethodNode sc = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeCharAt", "(Ljava/lang/String;I)C", null, null);
        LabelNode oob = new LabelNode();
        sc.instructions.add(new VarInsnNode(ILOAD, 1));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        sc.instructions.add(new JumpInsnNode(IF_ICMPGE, oob));
        sc.instructions.add(new VarInsnNode(ALOAD, 0));
        sc.instructions.add(new VarInsnNode(ILOAD, 1));
        sc.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        sc.instructions.add(new InsnNode(IRETURN));
        sc.instructions.add(oob);
        sc.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"java/lang/String", INTEGER}, 0, new Object[]{}));
        sc.instructions.add(new IntInsnNode(BIPUSH, '@'));
        sc.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(sc);

        // oalgo$clearSb: chunk = self.chunk(sb, style); sb.setLength(0); return chunk;
        MethodNode cs = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$clearSb",
            "(Lit/zerono/mods/zerocore/lib/client/gui/RichText$Builder;Ljava/lang/StringBuilder;Lnet/minecraft/network/chat/Style;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$ITextChunk;",
            null, null);
        cs.instructions.add(new VarInsnNode(ALOAD, 0));
        cs.instructions.add(new VarInsnNode(ALOAD, 1));
        cs.instructions.add(new VarInsnNode(ALOAD, 2));
        cs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "chunk",
            "(Ljava/lang/StringBuilder;Lnet/minecraft/network/chat/Style;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$ITextChunk;", false));
        cs.instructions.add(new VarInsnNode(ASTORE, 3));
        cs.instructions.add(new VarInsnNode(ALOAD, 1));
        cs.instructions.add(new InsnNode(ICONST_0));
        cs.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "setLength", "(I)V", false));
        cs.instructions.add(new VarInsnNode(ALOAD, 3));
        cs.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(cs);
        return true;
    }

    // 10. ModRenderHelper
    static boolean isTiledSpritePatched(MethodNode m) {
        if (m == null) return false;
        // Find paintSpriteAtZ call; check that tileY1 (baseY) and tileY2 (baseY + height) no longer add skippedHeight/spriteHeight
        // Easier: inspect the two IADD->ISTORE pairs right before paintSpriteAtZ
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "paintSpriteAtZ".equals(mi.name)) {
                // Walk backwards for the two ISTORE instructions right before tileY1/tileY2 loading
                // Check whether pattern (ILOAD baseY; ILOAD skippedHeight; IADD; ISTORE y1) still exists
                return !hasSkippedHeightTileY(m);
            }
        }
        return false;
    }

    static boolean hasSkippedHeightTileY(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode lSh && lSh.getOpcode() == ILOAD) {
                AbstractInsnNode lH = nextReal(lSh);
                AbstractInsnNode sub = nextReal(lH);
                AbstractInsnNode stSk = nextReal(sub);
                if (lH instanceof VarInsnNode vlH && vlH.getOpcode() == ILOAD
                    && sub != null && sub.getOpcode() == ISUB
                    && stSk instanceof VarInsnNode vstSk && vstSk.getOpcode() == ISTORE) {
                    int shVar = lSh.var;
                    int skVar = vstSk.var;
                    for (AbstractInsnNode k = stSk.getNext(); k != null; k = k.getNext()) {
                        if (k instanceof VarInsnNode b1 && b1.getOpcode() == ILOAD) {
                            AbstractInsnNode kSk = nextReal(b1);
                            AbstractInsnNode kAdd1 = nextReal(kSk);
                            AbstractInsnNode kSt1 = nextReal(kAdd1);
                            AbstractInsnNode b2 = nextReal(kSt1);
                            AbstractInsnNode kSh = nextReal(b2);
                            AbstractInsnNode kAdd2 = nextReal(kSh);
                            AbstractInsnNode kSt2 = nextReal(kAdd2);
                            if (kSk instanceof VarInsnNode vkSk && vkSk.getOpcode() == ILOAD && vkSk.var == skVar
                                && kAdd1 != null && kAdd1.getOpcode() == IADD
                                && kSt1 instanceof VarInsnNode vkSt1 && vkSt1.getOpcode() == ISTORE
                                && b2 instanceof VarInsnNode vb2 && vb2.getOpcode() == ILOAD && vb2.var == b1.var
                                && kSh instanceof VarInsnNode vkSh && vkSh.getOpcode() == ILOAD && vkSh.var == shVar
                                && kAdd2 != null && kAdd2.getOpcode() == IADD
                                && kSt2 instanceof VarInsnNode vkSt2 && vkSt2.getOpcode() == ISTORE) {
                                return true;
                            }
                        }
                    }
                }
            }
        }
        return false;
    }

    static boolean patchModRenderHelper(ClassNode cn) {
        String desc = "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lit/zerono/mods/zerocore/lib/client/gui/sprite/ISprite;Lit/zerono/mods/zerocore/lib/data/gfx/Colour;IIIII)V";
        int fixed = 0;
        for (String name : new String[]{"paintLeftToRightTiledSprite", "paintRightToLeftTiledSprite"}) {
            MethodNode m = findMethod(cn, name, desc);
            if (m == null) throw new IllegalStateException("Missing " + name);
            // Identify height var via `skippedHeight = spriteHeight - height`: ILOAD spriteHeight; ILOAD height; ISUB; ISTORE skippedHeight
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode lSh && lSh.getOpcode() == ILOAD) {
                    AbstractInsnNode lH = nextReal(lSh);
                    AbstractInsnNode sub = nextReal(lH);
                    AbstractInsnNode stSk = nextReal(sub);
                    if (lH instanceof VarInsnNode vlH && vlH.getOpcode() == ILOAD
                        && sub != null && sub.getOpcode() == ISUB
                        && stSk instanceof VarInsnNode vstSk && vstSk.getOpcode() == ISTORE) {
                        int shVar = lSh.var;
                        int hVar = vlH.var;
                        int skVar = vstSk.var;
                        // Now find: ILOAD base; ILOAD skVar; IADD; ISTORE y1; ILOAD base; ILOAD shVar; IADD; ISTORE y2
                        boolean innerMatched = false;
                        for (AbstractInsnNode k = stSk.getNext(); k != null; k = k.getNext()) {
                            if (k instanceof VarInsnNode b1 && b1.getOpcode() == ILOAD) {
                                AbstractInsnNode kSk = nextReal(b1);
                                AbstractInsnNode kAdd1 = nextReal(kSk);
                                AbstractInsnNode kSt1 = nextReal(kAdd1);
                                AbstractInsnNode b2 = nextReal(kSt1);
                                AbstractInsnNode kSh = nextReal(b2);
                                AbstractInsnNode kAdd2 = nextReal(kSh);
                                AbstractInsnNode kSt2 = nextReal(kAdd2);
                                if (kSk instanceof VarInsnNode vkSk && vkSk.getOpcode() == ILOAD && vkSk.var == skVar
                                    && kAdd1 != null && kAdd1.getOpcode() == IADD
                                    && kSt1 instanceof VarInsnNode vkSt1 && vkSt1.getOpcode() == ISTORE
                                    && b2 instanceof VarInsnNode vb2 && vb2.getOpcode() == ILOAD && vb2.var == b1.var
                                    && kSh instanceof VarInsnNode vkSh && vkSh.getOpcode() == ILOAD && vkSh.var == shVar
                                    && kAdd2 != null && kAdd2.getOpcode() == IADD
                                    && kSt2 instanceof VarInsnNode vkSt2 && vkSt2.getOpcode() == ISTORE) {
                                    // Replace tileY1 = baseY; tileY2 = baseY + height;
                                    m.instructions.remove(kSk);
                                    m.instructions.remove(kAdd1);
                                    vkSh.var = hVar;
                                    fixed++;
                                    innerMatched = true;
                                    break;
                                }
                            }
                        }
                        if (innerMatched) break;
                    }
                }
            }
        }
        return fixed == 2;
    }

    // 11. TurbineModelBuilder$Reinforced
    static boolean patchTurbineModelBuilder(ClassNode cn) {
        MethodNode m = findMethod(cn, "build", "()V");
        boolean inActive = false;
        int fixed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "TURBINE_FLUIDPORT_FORGE_ACTIVE_REINFORCED".equals(fi.name)) {
                inActive = true;
            } else if (inActive && n instanceof LdcInsnNode li && li.cst instanceof String s && s.startsWith("fluidport_forge_passive_")) {
                li.cst = s.replace("fluidport_forge_passive_", "fluidport_forge_active_");
                fixed++;
                if (fixed == 3) return true;
            }
        }
        return false;
    }

    // 12. ReactorSolidAccessPortEntity & ReactorFluidAccessPortEntity
    static boolean isAccessPortVariantSwapped(MethodNode m) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "isInput".equals(mi.name)) {
                AbstractInsnNode br = nextReal(n);
                return br instanceof JumpInsnNode ji && ji.getOpcode() == IFNE;
            }
        }
        return false;
    }

    static boolean patchAccessPortVariant(ClassNode cn) {
        MethodNode m = findMethod(cn, "getUpdatedModelVariantIndex", "()I");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "isInput".equals(mi.name)) {
                AbstractInsnNode br = nextReal(n);
                if (br instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    ji.setOpcode(IFNE);
                    return true;
                }
            }
        }
        return false;
    }

    // 13. ReactorFuelRodModel horizontal UV (2 + level -> 3 + level)
    static boolean isFuelRodHorizontalUvPatched(MethodNode m) {
        if (m == null) return false;
        boolean seenHoriz = false;
        int threes = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && Float.valueOf(12.0F).equals(li.cst)) {
                seenHoriz = true;
            }
            if (seenHoriz && n.getOpcode() == ICONST_3) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && (vi.var == 1 || vi.var == 2)
                    && n2 != null && n2.getOpcode() == IADD
                    && n3 != null && n3.getOpcode() == I2F) {
                    threes++;
                }
            }
        }
        return threes >= 2;
    }

    static boolean patchReactorFuelRodModel(ClassNode cn) {
        MethodNode m = findMethod(cn, "buildQuads", "(BBLnet/minecraft/core/Direction$Axis;)Ljava/util/List;");
        int fixed = 0;
        boolean inHoriz = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof LdcInsnNode li && Float.valueOf(12.0F).equals(li.cst)) {
                // Only HORIZONTAL branch uses baseWidth = 12.0F
                inHoriz = true;
            }
            if (inHoriz && n.getOpcode() == ICONST_2) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && (vi.var == 1 || vi.var == 2)
                    && n2 != null && n2.getOpcode() == IADD
                    && n3 != null && n3.getOpcode() == I2F) {
                    m.instructions.set(n, new InsnNode(ICONST_3));
                    fixed++;
                    if (fixed == 2) return true;
                }
            }
            n = next;
        }
        return false;
    }

    // 14. PayloadSplitter$AbstractSplitter
    static boolean patchPayloadSplitter(ClassNode cn) {
        MethodNode enc = findMethod(cn, "encodeToArray",
            "(Lnet/minecraft/network/RegistryFriendlyByteBuf;Lnet/minecraft/network/codec/StreamCodec;Ljava/lang/Object;)[B");
        MethodNode sp = findMethod(cn, "split", "([BLjava/util/List;)Ljava/util/List;");
        if (enc == null || sp == null) throw new IllegalStateException("Missing PayloadSplitter methods");

        boolean encOk = false;
        for (AbstractInsnNode n = enc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/network/RegistryFriendlyByteBuf".equals(mi.owner)
                && "array".equals(mi.name) && "()[B".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$getReadableBytes";
                mi.desc = "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)[B";
                mi.itf = false;
                encOk = true;
                break;
            }
        }

        boolean spOk = false;
        for (AbstractInsnNode n = sp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ARETURN) {
                InsnList ins = new InsnList();
                // stack at ARETURN is [split]; pass (split, currentList(5), header(0))
                ins.add(new InsnNode(DUP));
                ins.add(new VarInsnNode(ALOAD, 5));
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$flushFinal",
                    "(Ljava/util/List;Ljava/util/List;[B)V", false));
                sp.instructions.insertBefore(n, ins);
                spOk = true;
                break;
            }
        }
        if (!encOk || !spOk) throw new IllegalStateException("PayloadSplitter anchor mismatch: enc=" + encOk + " sp=" + spOk);

        // oalgo$getReadableBytes
        MethodNode grb = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getReadableBytes",
            "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)[B", null, null);
        grb.instructions.add(new VarInsnNode(ALOAD, 0));
        grb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readableBytes", "()I", false));
        grb.instructions.add(new VarInsnNode(ISTORE, 1));
        grb.instructions.add(new VarInsnNode(ILOAD, 1));
        grb.instructions.add(new IntInsnNode(NEWARRAY, T_BYTE));
        grb.instructions.add(new VarInsnNode(ASTORE, 2));
        grb.instructions.add(new VarInsnNode(ALOAD, 0));
        grb.instructions.add(new VarInsnNode(ALOAD, 0));
        grb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readerIndex", "()I", false));
        grb.instructions.add(new VarInsnNode(ALOAD, 2));
        grb.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "getBytes", "(I[B)Lnet/minecraft/network/FriendlyByteBuf;", false));
        grb.instructions.add(new InsnNode(POP));
        grb.instructions.add(new VarInsnNode(ALOAD, 2));
        grb.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(grb);

        // oalgo$flushFinal(split, currentList, header)
        MethodNode ff = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$flushFinal",
            "(Ljava/util/List;Ljava/util/List;[B)V", null, null);
        LabelNode doAdd = new LabelNode();
        LabelNode done = new LabelNode();
        ff.instructions.add(new VarInsnNode(ALOAD, 1));
        ff.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ff.instructions.add(new VarInsnNode(ALOAD, 2));
        ff.instructions.add(new JumpInsnNode(IFNULL, doAdd));
        ff.instructions.add(new InsnNode(ICONST_1));
        LabelNode cmp = new LabelNode();
        ff.instructions.add(new JumpInsnNode(GOTO, cmp));
        ff.instructions.add(doAdd);
        ff.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"java/util/List", "java/util/List", "[B"}, 1, new Object[]{INTEGER}));
        ff.instructions.add(new InsnNode(ICONST_0));
        ff.instructions.add(cmp);
        ff.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"java/util/List", "java/util/List", "[B"}, 2, new Object[]{INTEGER, INTEGER}));
        ff.instructions.add(new JumpInsnNode(IF_ICMPLE, done));
        ff.instructions.add(new VarInsnNode(ALOAD, 0));
        ff.instructions.add(new VarInsnNode(ALOAD, 1));
        ff.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        ff.instructions.add(new InsnNode(POP));
        ff.instructions.add(done);
        ff.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"java/util/List", "java/util/List", "[B"}, 0, new Object[]{}));
        ff.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ff);
        return true;
    }

    // 15. AbstractMultiblockController.forBoundingBoxCoordinates
    static boolean isForBoundingBoxPatched(MethodNode m) {
        if (m == null) return false;
        int aload3 = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 3) aload3++;
        }
        return aload3 == 1;
    }

    static boolean patchAbstractMultiblockController(ClassNode cn) {
        MethodNode m = findMethod(cn, "forBoundingBoxCoordinates",
            "(Ljava/util/function/BiConsumer;Ljava/util/function/Function;Ljava/util/function/Function;)V");
        int seenAload2 = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 2) {
                seenAload2++;
                if (seenAload2 == 2) {
                    vi.var = 3;
                    return true;
                }
            }
        }
        return false;
    }

    // 16. TileCommandMessage.handlePacket
    static boolean patchTileCommandMessage(ClassNode cn) {
        MethodNode hp = new MethodNode(ACC_PUBLIC, "handlePacket",
            "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V", null, null);
        LabelNode allow = new LabelNode();
        LabelNode deny = new LabelNode();

        hp.instructions.add(new VarInsnNode(ALOAD, 1));
        hp.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext",
            "flow", "()Lnet/minecraft/network/protocol/PacketFlow;", true));
        hp.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/network/protocol/PacketFlow",
            "SERVERBOUND", "Lnet/minecraft/network/protocol/PacketFlow;"));
        hp.instructions.add(new JumpInsnNode(IF_ACMPNE, allow));

        // player = context.player()
        hp.instructions.add(new VarInsnNode(ALOAD, 1));
        hp.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext",
            "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        hp.instructions.add(new VarInsnNode(ASTORE, 2));
        hp.instructions.add(new VarInsnNode(ALOAD, 2));
        hp.instructions.add(new JumpInsnNode(IFNULL, deny));

        // check player.containerMenu instanceof ModTileContainer c
        hp.instructions.add(new VarInsnNode(ALOAD, 2));
        hp.instructions.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player",
            "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        hp.instructions.add(new TypeInsnNode(INSTANCEOF, "it/zerono/mods/zerocore/lib/item/inventory/container/ModTileContainer"));
        hp.instructions.add(new JumpInsnNode(IFEQ, deny));

        hp.instructions.add(new VarInsnNode(ALOAD, 2));
        hp.instructions.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player",
            "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        hp.instructions.add(new TypeInsnNode(CHECKCAST, "it/zerono/mods/zerocore/lib/item/inventory/container/ModTileContainer"));
        hp.instructions.add(new VarInsnNode(ASTORE, 3));

        // check tile.getLevel().dimension().equals(this.getDimension()) && tile.getBlockPos().equals(this.getBlockPosition()) && c.stillValid(player)
        hp.instructions.add(new VarInsnNode(ALOAD, 3));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/item/inventory/container/ModTileContainer",
            "getTileEntity", "()Lit/zerono/mods/zerocore/lib/block/AbstractModBlockEntity;", false));
        hp.instructions.add(new VarInsnNode(ASTORE, 4));

        hp.instructions.add(new VarInsnNode(ALOAD, 4));
        hp.instructions.add(new JumpInsnNode(IFNULL, deny));

        hp.instructions.add(new VarInsnNode(ALOAD, 4));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/block/AbstractModBlockEntity",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        hp.instructions.add(new JumpInsnNode(IFNULL, deny));

        hp.instructions.add(new VarInsnNode(ALOAD, 4));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/block/AbstractModBlockEntity",
            "getLevel", "()Lnet/minecraft/world/level/Level;", false));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        hp.instructions.add(new VarInsnNode(ALOAD, 0));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name,
            "getDimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        hp.instructions.add(new JumpInsnNode(IFEQ, deny));

        hp.instructions.add(new VarInsnNode(ALOAD, 4));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/block/AbstractModBlockEntity",
            "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        hp.instructions.add(new VarInsnNode(ALOAD, 0));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name,
            "getBlockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "equals", "(Ljava/lang/Object;)Z", false));
        hp.instructions.add(new JumpInsnNode(IFEQ, deny));

        hp.instructions.add(new VarInsnNode(ALOAD, 3));
        hp.instructions.add(new VarInsnNode(ALOAD, 2));
        hp.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/item/inventory/container/ModTileContainer",
            "stillValid", "(Lnet/minecraft/world/entity/player/Player;)Z", false));
        hp.instructions.add(new JumpInsnNode(IFNE, allow));

        hp.instructions.add(deny);
        hp.instructions.add(new FrameNode(F_NEW, 2, new Object[]{
            cn.name, "net/neoforged/neoforge/network/handling/IPayloadContext"
        }, 0, new Object[]{}));
        hp.instructions.add(new InsnNode(RETURN));

        hp.instructions.add(allow);
        hp.instructions.add(new FrameNode(F_NEW, 2, new Object[]{
            cn.name, "net/neoforged/neoforge/network/handling/IPayloadContext"
        }, 0, new Object[]{}));
        hp.instructions.add(new VarInsnNode(ALOAD, 0));
        hp.instructions.add(new VarInsnNode(ALOAD, 1));
        hp.instructions.add(new MethodInsnNode(INVOKESPECIAL,
            "it/zerono/mods/zerocore/lib/network/payload/AbstractBlockEntityPlayPacket",
            "handlePacket", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V", false));
        hp.instructions.add(new InsnNode(RETURN));

        cn.methods.add(hp);
        return true;
    }

    // 17. MultiblockReactor
    static boolean isGetControlRodPatched(MethodNode m) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getControlRodsCount".equals(mi.name)) {
                AbstractInsnNode br = nextReal(n);
                return br instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPLT;
            }
        }
        return false;
    }

    static boolean isEjectWastePatched(MethodNode m) {
        if (m == null) return false;
        return hasCall(m, "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/MultiblockReactor", "getOutputFluidAccessPorts", null)
            && hasCall(m, "it/zerono/mods/extremereactors/gamecontent/multiblock/reactor/MultiblockReactor", "getOutputSolidAccessPorts", null);
    }

    static boolean patchMultiblockReactor(ClassNode cn) {
        boolean b1 = false;
        MethodNode m1 = findMethod(cn, "getControlRodByIndex", "(I)Ljava/util/Optional;");
        for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getControlRodsCount".equals(mi.name)) {
                AbstractInsnNode br = nextReal(n);
                if (br instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPLE) {
                    ji.setOpcode(IF_ICMPLT);
                    b1 = true;
                    break;
                }
            }
        }

        int b2 = 0;
        MethodNode m2 = findMethod(cn, "ejectWaste", "(ZLnet/minecraft/core/BlockPos;)V");
        for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)) {
                if ("getInputFluidAccessPorts".equals(mi.name)) {
                    mi.name = "getOutputFluidAccessPorts";
                    b2++;
                } else if ("getInputSolidAccessPorts".equals(mi.name)) {
                    mi.name = "getOutputSolidAccessPorts";
                    b2++;
                }
            }
        }
        return b1 && b2 == 2;
    }

    // 18. MultiblockTurbine.onAssimilate (handles both unpatched and v1-patched classes)
    static boolean patchMultiblockTurbine(ClassNode cn) {
        MethodNode existing = findMethod(cn, "oalgo$assimilateResources", null);
        if (existing != null) {
            boolean updated = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "it/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer".equals(mi.owner)
                    && "syncDataFrom".equals(mi.name)
                    && "(Lit/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer;)V".equals(mi.desc)) {
                    mi.desc = "(Lit/zerono/mods/zerocore/lib/data/nbt/IMergeableEntity;)V";
                    updated = true;
                }
            }
            return updated;
        }
        MethodNode m = findMethod(cn, "onAssimilate", "(Lit/zerono/mods/zerocore/lib/multiblock/IMultiblockController;)V");
        boolean inserted = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData".equals(mi.owner)
                && "onAssimilate".equals(mi.name)) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new VarInsnNode(ALOAD, 1));
                ins.add(new TypeInsnNode(CHECKCAST, cn.name));
                ins.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$assimilateResources",
                    "(L" + cn.name + ";L" + cn.name + ";)V", false));
                m.instructions.insert(n, ins);
                inserted = true;
                break;
            }
        }
        if (!inserted) return false;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$assimilateResources",
            "(L" + cn.name + ";L" + cn.name + ";)V", null, null);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_fluidContainer", "Lit/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer;"));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_fluidContainer", "Lit/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/extremereactors/gamecontent/multiblock/common/FluidContainer",
            "syncDataFrom", "(Lit/zerono/mods/zerocore/lib/data/nbt/IMergeableEntity;)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getEnergyBuffer", "()Lit/zerono/mods/zerocore/lib/energy/WideEnergyBuffer;", false));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getEnergyBuffer", "()Lit/zerono/mods/zerocore/lib/energy/WideEnergyBuffer;", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/energy/WideEnergyBuffer",
            "merge", "(Lit/zerono/mods/zerocore/lib/energy/WideEnergyBuffer;)V", false));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    // 19. FluidContainer
    static boolean isVaporizePatched(MethodNode m) {
        if (m == null) return false;
        int vapCalls = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getSourceAmount".equals(mi.name)) {
                AbstractInsnNode p = prevReal(prevReal(n));
                if (p instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 4) vapCalls++;
            }
        }
        return vapCalls == 2;
    }

    static boolean patchFluidContainer(ClassNode cn) {
        // a) resetCoolantCache: _cachedCondensation -> _cachedVaporization
        boolean a = false;
        MethodNode rcc = findMethod(cn, "resetCoolantCache", "()V");
        for (AbstractInsnNode n = rcc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "_cachedCondensation".equals(fi.name)) {
                fi.name = "_cachedVaporization";
                a = true;
                break;
            }
        }
        // b) vaporize: condensation (slot 7) -> vaporization (slot 4) for both getSourceAmount calls + reset _liquidVaporizedLastTick=0 when <1
        int b = 0;
        boolean bReset = false;
        MethodNode vap = findMethod(cn, "vaporize", null);
        for (AbstractInsnNode n = vap.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getSourceAmount".equals(mi.name)) {
                AbstractInsnNode p = prevReal(prevReal(n));
                if (p instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 7) {
                    vi.var = 4;
                    b++;
                }
            }
            if (!bReset && n.getOpcode() == DRETURN) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new InsnNode(ICONST_0));
                ins.add(new FieldInsnNode(PUTFIELD, cn.name, "_liquidVaporizedLastTick", "I"));
                vap.instructions.insertBefore(n, ins);
                bReset = true;
            }
        }
        // c) lambda$getTransitionResult$0: guard empty list
        boolean c = false;
        MethodNode lam = findMethod(cn, "lambda$getTransitionResult$0", "(Ljava/util/List;)Lit/zerono/mods/extremereactors/api/IMapping;");
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "get".equals(mi.name)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$firstOrNull";
                mi.desc = "(Ljava/util/List;I)Ljava/lang/Object;";
                mi.itf = false;
                c = true;
                break;
            }
        }
        if (c) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$firstOrNull", "(Ljava/util/List;I)Ljava/lang/Object;", null, null);
            LabelNode empty = new LabelNode();
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.instructions.add(new JumpInsnNode(IFNE, empty));
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new VarInsnNode(ILOAD, 1));
            h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h.instructions.add(new InsnNode(ARETURN));
            h.instructions.add(empty);
            h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"java/util/List", INTEGER}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(ACONST_NULL));
            h.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return a && b == 2 && bReset && c;
    }

    // 20. TurbineLogic.update
    static boolean patchTurbineLogic(ClassNode cn) {
        MethodNode m = findMethod(cn, "update", "()V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new FieldInsnNode(GETFIELD, cn.name, "_data", "Lit/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData;"));
        pre.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$resetTickStats",
            "(Lit/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData;)V", false));
        m.instructions.insert(pre);

        // Guard setRotorEfficiencyLastTick(f) against NaN/Inf
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setRotorEfficiencyLastTick".equals(mi.name) && "(F)V".equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$setSafeEff";
                mi.desc = "(Lit/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData;F)V";
                mi.itf = false;
                break;
            }
        }

        MethodNode r = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$resetTickStats",
            "(Lit/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData;)V", null, null);
        r.instructions.add(new VarInsnNode(ALOAD, 0));
        r.instructions.add(new InsnNode(DCONST_0));
        r.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData", "setEnergyGeneratedLastTick", "(D)V", false));
        r.instructions.add(new VarInsnNode(ALOAD, 0));
        r.instructions.add(new InsnNode(ICONST_0));
        r.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData", "setFluidConsumedLastTick", "(I)V", false));
        r.instructions.add(new VarInsnNode(ALOAD, 0));
        r.instructions.add(new InsnNode(FCONST_1));
        r.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData", "setRotorEfficiencyLastTick", "(F)V", false));
        r.instructions.add(new InsnNode(RETURN));
        cn.methods.add(r);

        MethodNode se = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$setSafeEff",
            "(Lit/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData;F)V", null, null);
        LabelNode ok = new LabelNode();
        se.instructions.add(new VarInsnNode(FLOAD, 1));
        se.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        se.instructions.add(new JumpInsnNode(IFNE, ok));
        se.instructions.add(new InsnNode(FCONST_0));
        se.instructions.add(new VarInsnNode(FSTORE, 1));
        se.instructions.add(ok);
        se.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData", FLOAT}, 0, new Object[]{}));
        se.instructions.add(new VarInsnNode(ALOAD, 0));
        se.instructions.add(new VarInsnNode(FLOAD, 1));
        se.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/extremereactors/gamecontent/multiblock/turbine/TurbineData", "setRotorEfficiencyLastTick", "(F)V", false));
        se.instructions.add(new InsnNode(RETURN));
        cn.methods.add(se);
        return true;
    }

    // 21. AbstractModBlockEntity.requestClientRenderUpdate
    static boolean patchAbstractModBlockEntity(ClassNode cn) {
        MethodNode m = findMethod(cn, "requestClientRenderUpdate", "()V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$requestClientRenderUpdate", "(L" + cn.name + ";)V", false));
        m.instructions.add(new InsnNode(RETURN));

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$requestClientRenderUpdate", "(L" + cn.name + ";)V", null, null);
        LabelNode server = new LabelNode();
        LabelNode done = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        h.instructions.add(new JumpInsnNode(IFNULL, done));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        h.instructions.add(new JumpInsnNode(IFEQ, server));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "markForRenderUpdate", "()V", false));
        h.instructions.add(new JumpInsnNode(GOTO, done));
        h.instructions.add(server);
        h.instructions.add(new FrameNode(F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getBlockType", "()Lnet/minecraft/world/level/block/Block;", false));
        h.instructions.add(new InsnNode(ICONST_1));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "blockEvent", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/Block;II)V", false));
        h.instructions.add(done);
        h.instructions.add(new FrameNode(F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    // 22. CodeHelper.formatAsHumanReadableNumber (double, String) & (long, String)
    static boolean patchCodeHelper(ClassNode cn) {
        MethodNode md = findMethod(cn, "formatAsHumanReadableNumber", "(DLjava/lang/String;)Ljava/lang/String;");
        MethodNode ml = findMethod(cn, "formatAsHumanReadableNumber", "(JLjava/lang/String;)Ljava/lang/String;");
        if (md == null || ml == null) throw new IllegalStateException("Missing CodeHelper methods");

        md.instructions.clear(); md.tryCatchBlocks.clear(); md.localVariables = null;
        md.instructions.add(new VarInsnNode(DLOAD, 0));
        md.instructions.add(new VarInsnNode(ALOAD, 2));
        md.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$formatHumanDouble", "(DLjava/lang/String;)Ljava/lang/String;", false));
        md.instructions.add(new InsnNode(ARETURN));

        ml.instructions.clear(); ml.tryCatchBlocks.clear(); ml.localVariables = null;
        ml.instructions.add(new VarInsnNode(LLOAD, 0));
        ml.instructions.add(new VarInsnNode(ALOAD, 2));
        ml.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$formatHumanLong", "(JLjava/lang/String;)Ljava/lang/String;", false));
        ml.instructions.add(new InsnNode(ARETURN));

        // oalgo$formatHumanDouble(double val, String unit)
        MethodNode hd = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$formatHumanDouble", "(DLjava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode dFinite = new LabelNode();
        LabelNode dZero = new LabelNode();
        LabelNode dPos = new LabelNode();
        LabelNode dUp = new LabelNode();
        LabelNode dDownCheck = new LabelNode();
        LabelNode dDown = new LabelNode();
        LabelNode dFmt = new LabelNode();
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
        hd.instructions.add(new JumpInsnNode(IFNE, dFinite));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "toString", "(D)Ljava/lang/String;", false));
        hd.instructions.add(new InsnNode(ARETURN));
        hd.instructions.add(dFinite);
        hd.instructions.add(new FrameNode(F_NEW, 2, new Object[]{DOUBLE, "java/lang/String"}, 0, new Object[]{}));
        hd.instructions.add(new InsnNode(ICONST_0));
        hd.instructions.add(new VarInsnNode(ISTORE, 3)); // order
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new InsnNode(DCONST_0));
        hd.instructions.add(new InsnNode(DCMPL));
        hd.instructions.add(new JumpInsnNode(IFEQ, dZero));
        hd.instructions.add(new InsnNode(ICONST_0));
        hd.instructions.add(new VarInsnNode(ISTORE, 4)); // neg
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new InsnNode(DCONST_0));
        hd.instructions.add(new InsnNode(DCMPG));
        hd.instructions.add(new JumpInsnNode(IFGE, dUp));
        hd.instructions.add(new InsnNode(ICONST_1));
        hd.instructions.add(new VarInsnNode(ISTORE, 4));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new InsnNode(DNEG));
        hd.instructions.add(new VarInsnNode(DSTORE, 0));
        hd.instructions.add(dUp);
        hd.instructions.add(new FrameNode(F_NEW, 4, new Object[]{DOUBLE, "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new LdcInsnNode(1000.0));
        hd.instructions.add(new InsnNode(DCMPG));
        hd.instructions.add(new JumpInsnNode(IFLE, dDown));
        hd.instructions.add(new VarInsnNode(ILOAD, 3));
        hd.instructions.add(new IntInsnNode(BIPUSH, 30));
        hd.instructions.add(new JumpInsnNode(IF_ICMPGE, dDown));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new LdcInsnNode(1000.0));
        hd.instructions.add(new InsnNode(DDIV));
        hd.instructions.add(new VarInsnNode(DSTORE, 0));
        hd.instructions.add(new IincInsnNode(3, 3));
        hd.instructions.add(new JumpInsnNode(GOTO, dUp));
        hd.instructions.add(dDown);
        hd.instructions.add(new FrameNode(F_NEW, 4, new Object[]{DOUBLE, "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new InsnNode(DCONST_1));
        hd.instructions.add(new InsnNode(DCMPL));
        hd.instructions.add(new JumpInsnNode(IFGE, dFmt));
        hd.instructions.add(new VarInsnNode(ILOAD, 3));
        hd.instructions.add(new IntInsnNode(BIPUSH, -30));
        hd.instructions.add(new JumpInsnNode(IF_ICMPLE, dFmt));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new LdcInsnNode(1000.0));
        hd.instructions.add(new InsnNode(DMUL));
        hd.instructions.add(new VarInsnNode(DSTORE, 0));
        hd.instructions.add(new IincInsnNode(3, -3));
        hd.instructions.add(new JumpInsnNode(GOTO, dDown));
        hd.instructions.add(dFmt);
        hd.instructions.add(new FrameNode(F_NEW, 4, new Object[]{DOUBLE, "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
        hd.instructions.add(new VarInsnNode(ILOAD, 4));
        hd.instructions.add(new JumpInsnNode(IFEQ, dZero));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new InsnNode(DNEG));
        hd.instructions.add(new VarInsnNode(DSTORE, 0));
        hd.instructions.add(dZero);
        hd.instructions.add(new FrameNode(F_NEW, 3, new Object[]{DOUBLE, "java/lang/String", INTEGER}, 0, new Object[]{}));
        hd.instructions.add(new LdcInsnNode("%.2f %s%s"));
        hd.instructions.add(new InsnNode(ICONST_3));
        hd.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        hd.instructions.add(new InsnNode(DUP));
        hd.instructions.add(new InsnNode(ICONST_0));
        hd.instructions.add(new VarInsnNode(DLOAD, 0));
        hd.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
        hd.instructions.add(new InsnNode(AASTORE));
        hd.instructions.add(new InsnNode(DUP));
        hd.instructions.add(new InsnNode(ICONST_1));
        hd.instructions.add(new VarInsnNode(ILOAD, 3));
        hd.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "getSiPrefix", "(I)Ljava/lang/String;", false));
        hd.instructions.add(new InsnNode(AASTORE));
        hd.instructions.add(new InsnNode(DUP));
        hd.instructions.add(new InsnNode(ICONST_2));
        hd.instructions.add(new VarInsnNode(ALOAD, 2));
        hd.instructions.add(new InsnNode(AASTORE));
        hd.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "format", "(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;", false));
        hd.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(hd);

        // oalgo$formatHumanLong(long val, String unit): delegate Long.MIN_VALUE to double; else handle sign cleanly
        MethodNode hl = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$formatHumanLong", "(JLjava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode lNotMin = new LabelNode();
        LabelNode lPos = new LabelNode();
        LabelNode lUp = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lFmt = new LabelNode();
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new LdcInsnNode(Long.MIN_VALUE));
        hl.instructions.add(new InsnNode(LCMP));
        hl.instructions.add(new JumpInsnNode(IFNE, lNotMin));
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new InsnNode(L2D));
        hl.instructions.add(new VarInsnNode(ALOAD, 2));
        hl.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$formatHumanDouble", "(DLjava/lang/String;)Ljava/lang/String;", false));
        hl.instructions.add(new InsnNode(ARETURN));
        hl.instructions.add(lNotMin);
        hl.instructions.add(new FrameNode(F_NEW, 2, new Object[]{LONG, "java/lang/String"}, 0, new Object[]{}));
        hl.instructions.add(new InsnNode(ICONST_0));
        hl.instructions.add(new VarInsnNode(ISTORE, 3)); // order
        hl.instructions.add(new InsnNode(ICONST_0));
        hl.instructions.add(new VarInsnNode(ISTORE, 4)); // neg
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new InsnNode(LCONST_0));
        hl.instructions.add(new InsnNode(LCMP));
        hl.instructions.add(new JumpInsnNode(IFGE, lUp));
        hl.instructions.add(new InsnNode(ICONST_1));
        hl.instructions.add(new VarInsnNode(ISTORE, 4));
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new InsnNode(LNEG));
        hl.instructions.add(new VarInsnNode(LSTORE, 0));
        hl.instructions.add(lUp);
        hl.instructions.add(new FrameNode(F_NEW, 4, new Object[]{LONG, "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new LdcInsnNode(1000L));
        hl.instructions.add(new InsnNode(LCMP));
        hl.instructions.add(new JumpInsnNode(IFLE, lDone));
        hl.instructions.add(new VarInsnNode(ILOAD, 3));
        hl.instructions.add(new IntInsnNode(BIPUSH, 30));
        hl.instructions.add(new JumpInsnNode(IF_ICMPGE, lDone));
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new LdcInsnNode(1000L));
        hl.instructions.add(new InsnNode(LDIV));
        hl.instructions.add(new VarInsnNode(LSTORE, 0));
        hl.instructions.add(new IincInsnNode(3, 3));
        hl.instructions.add(new JumpInsnNode(GOTO, lUp));
        hl.instructions.add(lDone);
        hl.instructions.add(new FrameNode(F_NEW, 4, new Object[]{LONG, "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
        hl.instructions.add(new VarInsnNode(ILOAD, 4));
        hl.instructions.add(new JumpInsnNode(IFEQ, lFmt));
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new InsnNode(LNEG));
        hl.instructions.add(new VarInsnNode(LSTORE, 0));
        hl.instructions.add(lFmt);
        hl.instructions.add(new FrameNode(F_NEW, 4, new Object[]{LONG, "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
        hl.instructions.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        hl.instructions.add(new InsnNode(DUP));
        hl.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "()V", false));
        hl.instructions.add(new VarInsnNode(LLOAD, 0));
        hl.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;", false));
        hl.instructions.add(new LdcInsnNode(" "));
        hl.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hl.instructions.add(new VarInsnNode(ILOAD, 3));
        hl.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "getSiPrefix", "(I)Ljava/lang/String;", false));
        hl.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hl.instructions.add(new VarInsnNode(ALOAD, 2));
        hl.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        hl.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        hl.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(hl);
        return true;
    }

    // 23. ChunkCache
    static boolean isChunkCachePatched(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        MethodNode un = findMethod(cn, "onChunkUnload", "(Lnet/neoforged/neoforge/event/level/ChunkEvent$Unload;)V");
        boolean noEarlyCast = true;
        for (AbstractInsnNode n = un.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && "net/minecraft/world/level/chunk/LevelChunk".equals(ti.desc)) {
                break;
            }
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "net/minecraft/world/level/chunk/LevelChunk".equals(ti.desc)) {
                noEarlyCast = false;
                break;
            }
        }
        return noEarlyCast && hasCall(cl, "java/util/Collections", "synchronizedMap", null);
    }

    static boolean patchChunkCache(ClassNode cn) {
        boolean a = false;
        MethodNode un = findMethod(cn, "onChunkUnload", "(Lnet/neoforged/neoforge/event/level/ChunkEvent$Unload;)V");
        for (AbstractInsnNode n = un.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "net/minecraft/world/level/chunk/LevelChunk".equals(ti.desc)) {
                un.instructions.remove(ti);
                a = true;
                break;
            }
        }
        boolean b = false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "it/unimi/dsi/fastutil/objects/Reference2ObjectArrayMap".equals(ti.desc)) {
                ti.desc = "it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap";
            } else if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/objects/Reference2ObjectArrayMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                mi.owner = "it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap";
                cl.instructions.insert(mi, new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                b = true;
                break;
            }
        }
        return a && b;
    }

    // 24. MultiblockRegistry
    static boolean patchMultiblockRegistry(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "it/unimi/dsi/fastutil/objects/Reference2ObjectArrayMap".equals(ti.desc)) {
                ti.desc = "it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap";
            } else if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/objects/Reference2ObjectArrayMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                mi.owner = "it/unimi/dsi/fastutil/objects/Reference2ObjectOpenHashMap";
                init.instructions.insert(mi, new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                return true;
            }
        }
        return false;
    }

    // 25. ClientProxy
    static boolean patchClientProxy(ClassNode cn) {
        FieldNode f = findField(cn, "_apiTooltipCache");
        if (f == null) throw new IllegalStateException("Missing _apiTooltipCache");
        f.access |= ACC_VOLATILE;

        MethodNode get = findMethod(cn, "getApiTooltipCache", "()Ljava/util/Map;");
        get.instructions.clear(); get.tryCatchBlocks.clear(); get.localVariables = null;
        get.instructions.add(new VarInsnNode(ALOAD, 0));
        get.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getApiTooltipCache", "(L" + cn.name + ";)Ljava/util/Map;", false));
        get.instructions.add(new InsnNode(ARETURN));

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$getApiTooltipCache", "(L" + cn.name + ";)Ljava/util/Map;", null, null);
        LabelNode cached = new LabelNode();
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_apiTooltipCache", "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(ASTORE, 1));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new JumpInsnNode(IFNONNULL, cached));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "buildApiTooltipCache", "()Ljava/util/Map;", false));
        h.instructions.add(new VarInsnNode(ASTORE, 1));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "_apiTooltipCache", "Ljava/util/Map;"));
        h.instructions.add(cached);
        h.instructions.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, "java/util/Map"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 1));
        h.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        // Keep HashMap in buildApiTooltipCache() instead of wrapping in Object2ObjectArrayMap
        MethodNode build = findMethod(cn, "buildApiTooltipCache", "()Ljava/util/Map;");
        for (AbstractInsnNode n = build.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap".equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode al0 = nextReal(dup);
                AbstractInsnNode inv = nextReal(al0);
                if (dup != null && dup.getOpcode() == DUP && al0 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0
                    && inv instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                    build.instructions.remove(ti);
                    build.instructions.remove(dup);
                    build.instructions.remove(inv);
                    return true;
                }
            }
        }
        return false;
    }

    // 26. GuiErrorData.apply
    static boolean patchGuiErrorData(ClassNode cn) {
        MethodNode orig = findMethod(cn, "apply", "(I)Lit/zerono/mods/zerocore/lib/client/gui/IRichText;");
        if (orig == null) return false;
        // Rename original? Better: replace body with try/finally + re-reading _errorMessages under writeLock
        orig.instructions.clear();
        orig.tryCatchBlocks.clear();
        orig.localVariables = null;
        orig.instructions.add(new VarInsnNode(ALOAD, 0));
        orig.instructions.add(new VarInsnNode(ILOAD, 1));
        orig.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$applySafe",
            "(L" + cn.name + ";I)Lit/zerono/mods/zerocore/lib/client/gui/IRichText;", false));
        orig.instructions.add(new InsnNode(ARETURN));
        cn.methods.removeIf(mn -> "oalgo$applySafe".equals(mn.name));

        // Clean implementation using readLock -> check -> writeLock (re-read!) -> try/finally unlock
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$applySafe",
            "(L" + cn.name + ";I)Lit/zerono/mods/zerocore/lib/client/gui/IRichText;", null, null);
        // local 0=self, 1=maxW, 2-3=stamp, 4=errorMessages, 5=texts, 6=errorPosition, 7=builder, 8=ex
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        LabelNode retEmpty = new LabelNode();
        LabelNode haveTexts = new LabelNode();
        LabelNode buildStart = new LabelNode();
        LabelNode writeTryStart = new LabelNode();
        LabelNode writeTryEnd = new LabelNode();
        LabelNode writeCatch = new LabelNode();
        LabelNode buildMulti = new LabelNode();
        LabelNode afterPos = new LabelNode();

        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "readLock", "()J", false));
        h.instructions.add(new VarInsnNode(LSTORE, 2));

        h.instructions.add(tryStart);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_errorMessages", "Ljava/util/List;"));
        h.instructions.add(new VarInsnNode(ASTORE, 4));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new JumpInsnNode(IFNULL, retEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(IFNE, retEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_timeout", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "get", "()I", false));
        h.instructions.add(new JumpInsnNode(IFLE, retEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_errorText", "Lit/zerono/mods/zerocore/lib/client/gui/IRichText;"));
        h.instructions.add(new VarInsnNode(ASTORE, 5));
        h.instructions.add(new VarInsnNode(ALOAD, 5));
        h.instructions.add(new JumpInsnNode(IFNULL, buildStart));
        h.instructions.add(new JumpInsnNode(GOTO, haveTexts));

        h.instructions.add(haveTexts);
        h.instructions.add(new FrameNode(F_NEW, 5, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockRead", "(J)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 5));
        h.instructions.add(new InsnNode(ARETURN));

        h.instructions.add(retEmpty);
        h.instructions.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, INTEGER, LONG, "java/util/List"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockRead", "(J)V", false));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "it/zerono/mods/zerocore/lib/client/gui/RichText", "EMPTY", "Lit/zerono/mods/zerocore/lib/client/gui/RichText;"));
        h.instructions.add(new InsnNode(ARETURN));

        h.instructions.add(buildStart);
        h.instructions.add(new FrameNode(F_NEW, 5, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText"}, 0, new Object[]{}));
        h.instructions.add(tryEnd);
        // Release read lock and acquire write lock cleanly, re-reading ALL state under write lock
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockRead", "(J)V", false));

        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "writeLock", "()J", false));
        h.instructions.add(new VarInsnNode(LSTORE, 2));

        LabelNode wRetEmpty = new LabelNode();
        LabelNode wHave = new LabelNode();
        h.instructions.add(writeTryStart);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_errorMessages", "Ljava/util/List;"));
        h.instructions.add(new VarInsnNode(ASTORE, 4));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new JumpInsnNode(IFNULL, wRetEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(IFNE, wRetEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_timeout", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "get", "()I", false));
        h.instructions.add(new JumpInsnNode(IFLE, wRetEmpty));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_errorText", "Lit/zerono/mods/zerocore/lib/client/gui/IRichText;"));
        h.instructions.add(new VarInsnNode(ASTORE, 5));
        h.instructions.add(new VarInsnNode(ALOAD, 5));
        h.instructions.add(new JumpInsnNode(IFNONNULL, wHave));

        // Build _errorText under write lock
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_errorPosition", "Lnet/minecraft/core/BlockPos;"));
        h.instructions.add(new VarInsnNode(ASTORE, 6));
        h.instructions.add(new VarInsnNode(ALOAD, 6));
        h.instructions.add(new JumpInsnNode(IFNONNULL, buildMulti));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new InsnNode(ICONST_1));
        h.instructions.add(new JumpInsnNode(IF_ICMPNE, buildMulti));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/network/chat/Component"));
        h.instructions.add(new VarInsnNode(ILOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "textFrom", "(Lnet/minecraft/network/chat/Component;I)Lit/zerono/mods/zerocore/lib/client/gui/IRichText;", false));
        h.instructions.add(new VarInsnNode(ASTORE, 5));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 5));
        h.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "_errorText", "Lit/zerono/mods/zerocore/lib/client/gui/IRichText;"));
        h.instructions.add(new JumpInsnNode(GOTO, wHave));

        h.instructions.add(buildMulti);
        h.instructions.add(new FrameNode(F_NEW, 6, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText", "builder", "()Lit/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder;", false));
        h.instructions.add(new InsnNode(ICONST_5));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder", "interline", "(I)Lit/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder;", false));
        h.instructions.add(new VarInsnNode(ASTORE, 7));
        h.instructions.add(new VarInsnNode(ALOAD, 6));
        h.instructions.add(new JumpInsnNode(IFNULL, afterPos));
        // Add compass pos line
        h.instructions.add(new VarInsnNode(ALOAD, 7));
        h.instructions.add(new VarInsnNode(ILOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "it/zerono/mods/zerocore/lib/client/gui/RichText", "builder", "(I)Lit/zerono/mods/zerocore/lib/client/gui/RichText$Builder;", false));
        h.instructions.add(new InsnNode(ICONST_1));
        h.instructions.add(new TypeInsnNode(ANEWARRAY, "net/minecraft/network/chat/Component"));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new LdcInsnNode("@0 %d, %d, %d"));
        h.instructions.add(new InsnNode(ICONST_3));
        h.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new VarInsnNode(ALOAD, 6));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        h.instructions.add(new InsnNode(AASTORE));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new InsnNode(ICONST_1));
        h.instructions.add(new VarInsnNode(ALOAD, 6));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        h.instructions.add(new InsnNode(AASTORE));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new InsnNode(ICONST_2));
        h.instructions.add(new VarInsnNode(ALOAD, 6));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        h.instructions.add(new InsnNode(AASTORE));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "format", "(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;", false));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
        h.instructions.add(new InsnNode(AASTORE));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/collect/Lists", "newArrayList", "([Ljava/lang/Object;)Ljava/util/ArrayList;", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder", "textLines", "(Ljava/util/List;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$Builder;", false));
        h.instructions.add(new InsnNode(ICONST_1));
        h.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new InsnNode(DUP));
        h.instructions.add(new InsnNode(ICONST_0));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/item/Items", "COMPASS", "Lnet/minecraft/world/item/Item;"));
        h.instructions.add(new InsnNode(AASTORE));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/google/common/collect/Lists", "newArrayList", "([Ljava/lang/Object;)Ljava/util/ArrayList;", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder", "objects", "(Ljava/util/List;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$Builder;", false));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "it/zerono/mods/zerocore/lib/data/gfx/Colour", "WHITE", "Lit/zerono/mods/zerocore/lib/data/gfx/Colour;"));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder", "defaultColour", "(Lit/zerono/mods/zerocore/lib/data/gfx/Colour;)Lit/zerono/mods/zerocore/lib/client/gui/RichText$Builder;", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/RichText$Builder", "build", "()Lit/zerono/mods/zerocore/lib/client/gui/RichText;", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder", "add", "(Lit/zerono/mods/zerocore/lib/client/gui/IRichText;)Lit/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder;", false));
        h.instructions.add(new InsnNode(POP));

        h.instructions.add(afterPos);
        h.instructions.add(new FrameNode(F_NEW, 7, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText", "net/minecraft/core/BlockPos", "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 4));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(ASTORE, 8));
        LabelNode loop = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        h.instructions.add(loop);
        h.instructions.add(new FrameNode(F_NEW, 8, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText", "net/minecraft/core/BlockPos", "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder", "java/util/Iterator"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 8));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(IFEQ, loopEnd));
        h.instructions.add(new VarInsnNode(ALOAD, 7));
        h.instructions.add(new VarInsnNode(ALOAD, 8));
        h.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/network/chat/Component"));
        h.instructions.add(new VarInsnNode(ILOAD, 1));
        h.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "textFrom", "(Lnet/minecraft/network/chat/Component;I)Lit/zerono/mods/zerocore/lib/client/gui/IRichText;", false));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder", "add", "(Lit/zerono/mods/zerocore/lib/client/gui/IRichText;)Lit/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder;", false));
        h.instructions.add(new InsnNode(POP));
        h.instructions.add(new JumpInsnNode(GOTO, loop));
        h.instructions.add(loopEnd);
        h.instructions.add(new FrameNode(F_NEW, 7, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText", "net/minecraft/core/BlockPos", "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 7));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "it/zerono/mods/zerocore/lib/client/gui/CompositeRichText$Builder", "build", "()Lit/zerono/mods/zerocore/lib/client/gui/CompositeRichText;", false));
        h.instructions.add(new VarInsnNode(ASTORE, 5));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new VarInsnNode(ALOAD, 5));
        h.instructions.add(new FieldInsnNode(PUTFIELD, cn.name, "_errorText", "Lit/zerono/mods/zerocore/lib/client/gui/IRichText;"));

        h.instructions.add(wHave);
        h.instructions.add(new FrameNode(F_NEW, 5, new Object[]{cn.name, INTEGER, LONG, "java/util/List", "it/zerono/mods/zerocore/lib/client/gui/IRichText"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockWrite", "(J)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 5));
        h.instructions.add(new InsnNode(ARETURN));

        h.instructions.add(wRetEmpty);
        h.instructions.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, INTEGER, LONG, "java/util/List"}, 0, new Object[]{}));
        h.instructions.add(writeTryEnd);
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockWrite", "(J)V", false));
        h.instructions.add(new FieldInsnNode(GETSTATIC, "it/zerono/mods/zerocore/lib/client/gui/RichText", "EMPTY", "Lit/zerono/mods/zerocore/lib/client/gui/RichText;"));
        h.instructions.add(new InsnNode(ARETURN));

        h.instructions.add(catchAll);
        h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, INTEGER, LONG}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(ASTORE, 9));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockRead", "(J)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 9));
        h.instructions.add(new InsnNode(ATHROW));

        h.instructions.add(writeCatch);
        h.instructions.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, INTEGER, LONG}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(ASTORE, 9));
        h.instructions.add(new VarInsnNode(ALOAD, 0));
        h.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "_lock", "Ljava/util/concurrent/locks/StampedLock;"));
        h.instructions.add(new VarInsnNode(LLOAD, 2));
        h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/locks/StampedLock", "unlockWrite", "(J)V", false));
        h.instructions.add(new VarInsnNode(ALOAD, 9));
        h.instructions.add(new InsnNode(ATHROW));

        h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));
        h.tryCatchBlocks.add(new TryCatchBlockNode(writeTryStart, writeTryEnd, writeCatch, null));
        cn.methods.add(h);
        return true;
    }

    // 27. ComputerPeripheral.s_methods -> ConcurrentHashMap
    static boolean patchComputerPeripheral(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap".equals(ti.desc)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
            } else if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/objects/Object2ObjectArrayMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                return true;
            }
        }
        return false;
    }
}
"""


def _compile_helper(work_dir: Path, javac: str, asm_cp: str) -> None:
    src = work_dir / "PatchS04ER.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def _run_helper(work_dir: Path, java: str, asm_cp: str, mode: str, in_dir: Path, out_dir: Path) -> subprocess.CompletedProcess[str]:
    cp = os.pathsep.join([str(work_dir), asm_cp])
    return subprocess.run(
        [java, "-cp", cp, "PatchS04ER", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def _check_jar(jar_path: Path) -> int:
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="s04er_chk_") as tmp:
        td = Path(tmp)
        in_dir = td / "in"
        out_dir = td / "out"
        _compile_helper(td, javac, asm_cp)
        _extract_targets(jar_path, in_dir)
        res = _run_helper(td, java, asm_cp, "check", in_dir, out_dir)
        print(res.stdout, end="")
        if res.stderr:
            print(res.stderr, end="", file=sys.stderr)
        return res.returncode


def _apply_jar(jar_path: Path) -> tuple[bool, dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="s04er_app_") as tmp:
        td = Path(tmp)
        in_dir = td / "in"
        out_dir = td / "out"
        _compile_helper(td, javac, asm_cp)
        _extract_targets(jar_path, in_dir)
        res = _run_helper(td, java, asm_cp, "apply", in_dir, out_dir)
        print(res.stdout, end="")
        if res.returncode != 0:
            raise RuntimeError(f"PatchS04ER apply failed:\n{res.stderr}")
        replacements: dict[str, bytes] = {}
        changed = False
        for rel in TARGET_CLASSES:
            old_b = (in_dir / rel).read_bytes()
            new_b = (out_dir / rel).read_bytes()
            if new_b != old_b:
                replacements[rel] = new_b
                changed = True
        if changed:
            rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        return changed, replacements


def _check_jij_and_dups(jar_path: Path) -> tuple[int, list[str], str | None]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                info = zf.getinfo(n)
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
        return dups, bad_jij, zf.testzip()


def _self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s04er_st_") as tmp:
        td = Path(tmp)
        j1 = td / "copy1.jar"
        j2 = td / "copy2.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        neg_ok = (_check_jar(j1) == 1)
        _apply_jar(j1)
        h1 = sha256_file(j1)
        chk1 = (_check_jar(j1) == 0)

        # Idempotency: re-applying on already-patched JAR produces exact same SHA
        changed2, _ = _apply_jar(j1)
        h1b = sha256_file(j1)
        idem_ok = (not changed2) and (h1 == h1b) and chk1

        # Determinism: patching a fresh copy produces exact same SHA
        _apply_jar(j2)
        h2 = sha256_file(j2)
        det_ok = (h1 == h2)

        dups, bad_jij, tzip = _check_jij_and_dups(j1)
        print(f"SELF-TEST: IDEM={idem_ok} DET={det_ok} NEG={neg_ok} testzip={tzip} dups={dups} bad_jij={bad_jij} sha256={h1}")
        if not (idem_ok and det_ok and neg_ok and tzip is None and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    jar_path = args.jar.resolve()
    if args.check:
        sys.exit(_check_jar(jar_path))
    if args.self_test:
        _self_test(jar_path)
        return
    before_sha = sha256_file(jar_path)
    changed, repls = _apply_jar(jar_path)
    after_sha = sha256_file(jar_path)
    dups, bad_jij, tzip = _check_jij_and_dups(jar_path)
    print(f"DONE changed={changed} modified_classes={len(repls)} before={before_sha} after={after_sha} size={jar_path.stat().st_size} testzip={tzip} dups={dups} bad_jij={bad_jij}")


if __name__ == "__main__":
    main()
